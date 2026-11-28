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
    this.frameBuffer = new Int16Array(SAMPLES_PER_FRAME);
    this.frameOffset = 0;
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

    let pos = this.resampleCarry;
    while (pos < channelData.length) {
      const idx = Math.floor(pos);
      const frac = pos - idx;
      const s0 = idx < 0 ? this.prevSample : channelData[idx];
      const s1 = idx + 1 < channelData.length ? channelData[idx + 1] : channelData[channelData.length - 1];
      const interpolated = s0 * (1 - frac) + s1 * frac;
      this.frameBuffer[this.frameOffset] = this._floatToInt16(interpolated);
      this.frameOffset += 1;
      if (this.frameOffset >= SAMPLES_PER_FRAME) {
        this._flushFrame();
      }
      pos += ratio;
    }
    this.prevSample = channelData[channelData.length - 1];
    this.resampleCarry = pos - channelData.length;
    return true;
  }
}

registerProcessor("pcm-capture-processor", PcmCaptureProcessor);
