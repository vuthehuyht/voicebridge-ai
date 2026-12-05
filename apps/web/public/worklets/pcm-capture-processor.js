/**
 * AudioWorkletProcessor: captures microphone audio on the audio rendering thread,
 * downsamples to 16kHz 16-bit signed LE Mono PCM in exact 100ms (1600-sample / 3200-byte)
 * frames, and computes lightweight Energy RMS + hangover VAD flags (FR-301).
 */

const TARGET_SAMPLE_RATE = 16000;
const SAMPLES_PER_FRAME = 1600; // 100ms @ 16kHz
const DEFAULT_VAD_THRESHOLD = 0.015;
const DEFAULT_HANGOVER_FRAMES = 5;

class PcmCaptureProcessor extends AudioWorkletProcessor {
  constructor(options) {
    super();
    const processorOptions = (options && options.processorOptions) || {};
    this.targetSampleRate = processorOptions.targetSampleRate || TARGET_SAMPLE_RATE;
    this.vadThreshold = processorOptions.vadThreshold || DEFAULT_VAD_THRESHOLD;
    this.hangoverFrames =
      typeof processorOptions.hangoverFrames === "number"
        ? processorOptions.hangoverFrames
        : DEFAULT_HANGOVER_FRAMES;

    this.remainingHangover = 0;
    this.resampleCarry = 0;
    this.prevSample = 0;
    this.biquadStages = this._designLowPassCascade(sampleRate, this.targetSampleRate);
    this.biquadState = this.biquadStages.map(() => ({ z1: 0, z2: 0 }));
    this.frameBuffer = new Int16Array(SAMPLES_PER_FRAME);
    this.frameOffset = 0;
  }

  // 4th-order Butterworth low-pass as two cascaded biquads (Q values of the 4th-order poles).
  // A single 2nd-order section only gives ~12 dB at 12 kHz, which still aliases into speech.
  _designLowPassCascade(inputRate, targetRate) {
    if (!(inputRate > targetRate * 1.0001)) {
      return [];
    }
    const cutoff = Math.min(7200, targetRate * 0.45, inputRate * 0.45);
    const omega = (2 * Math.PI * cutoff) / inputRate;
    const sinW = Math.sin(omega);
    const cosW = Math.cos(omega);
    return [0.5411961, 1.3065630].map((q) => {
      const alpha = sinW / (2 * q);
      const a0 = 1 + alpha;
      return {
        b0: (1 - cosW) / 2 / a0,
        b1: (1 - cosW) / a0,
        b2: (1 - cosW) / 2 / a0,
        a1: (-2 * cosW) / a0,
        a2: (1 - alpha) / a0,
      };
    });
  }

  _applyAntiAliasFilter(samples) {
    if (this.biquadStages.length === 0) {
      return samples;
    }
    const out = new Float32Array(samples);
    for (let s = 0; s < this.biquadStages.length; s += 1) {
      const { b0, b1, b2, a1, a2 } = this.biquadStages[s];
      const state = this.biquadState[s];
      let z1 = state.z1;
      let z2 = state.z2;
      for (let i = 0; i < out.length; i += 1) {
        const x = out[i];
        const y = b0 * x + z1;
        z1 = b1 * x - a1 * y + z2;
        z2 = b2 * x - a2 * y;
        out[i] = y;
      }
      state.z1 = z1;
      state.z2 = z2;
    }
    return out;
  }

  _floatToInt16(sample) {
    const clamped = Math.max(-1, Math.min(1, sample));
    return clamped < 0 ? Math.round(clamped * 0x8000) : Math.round(clamped * 0x7fff);
  }

  _flushFrame() {
    let sumSquares = 0;
    for (let i = 0; i < SAMPLES_PER_FRAME; i += 1) {
      const normalized = this.frameBuffer[i] / 32768;
      sumSquares += normalized * normalized;
    }
    const rmsLevel = Math.min(1, Math.sqrt(sumSquares / SAMPLES_PER_FRAME));

    let isSpeech = false;
    if (rmsLevel >= this.vadThreshold) {
      this.remainingHangover = this.hangoverFrames;
      isSpeech = true;
    } else if (this.remainingHangover > 0) {
      this.remainingHangover -= 1;
      isSpeech = true;
    }

    const outCopy = new Int16Array(this.frameBuffer);
    this.frameOffset = 0;

    this.port.postMessage(
      {
        type: "AUDIO_FRAME",
        pcmBuffer: outCopy.buffer,
        isSpeech,
        rmsLevel,
        timestampMs: Date.now(),
      },
      [outCopy.buffer]
    );
  }

  process(inputs) {
    const input = inputs[0];
    if (!input || !input[0] || input[0].length === 0) {
      return true;
    }

    const channelData = input[0];
    const ratio = sampleRate / this.targetSampleRate;

    if (ratio <= 1.0001 && ratio >= 0.9999) {
      for (let i = 0; i < channelData.length; i += 1) {
        this.frameBuffer[this.frameOffset] = this._floatToInt16(channelData[i]);
        this.frameOffset += 1;
        if (this.frameOffset >= SAMPLES_PER_FRAME) {
          this._flushFrame();
        }
      }
      return true;
    }

    const filtered = this._applyAntiAliasFilter(channelData);
    let pos = this.resampleCarry;
    // Stop at filtered.length - 1 so idx + 1 is always in bounds; when pos lands in
    // [filtered.length - 1, filtered.length), resampleCarry becomes negative [-1, 0)
    // and the next quantum smoothly interpolates between this.prevSample and filtered[0].
    while (pos < filtered.length - 1) {
      const idx = Math.floor(pos);
      const frac = pos - idx;
      const s0 = idx < 0 ? this.prevSample : filtered[idx];
      const s1 = filtered[idx + 1];
      const interpolated = s0 * (1 - frac) + s1 * frac;
      this.frameBuffer[this.frameOffset] = this._floatToInt16(interpolated);
      this.frameOffset += 1;
      if (this.frameOffset >= SAMPLES_PER_FRAME) {
        this._flushFrame();
      }
      pos += ratio;
    }
    this.prevSample = filtered[filtered.length - 1];
    this.resampleCarry = pos - filtered.length;
    return true;
  }
}

registerProcessor("pcm-capture-processor", PcmCaptureProcessor);
