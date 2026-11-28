/**
 * PCM 16kHz 16-bit mono downsampling and Energy RMS + hangover VAD utilities (FR-301).
 */

export const TARGET_SAMPLE_RATE = 16000;
export const FRAME_DURATION_MS = 100;
export const SAMPLES_PER_FRAME = (TARGET_SAMPLE_RATE * FRAME_DURATION_MS) / 1000; // 1600 samples
export const PCM_BYTES_PER_FRAME = SAMPLES_PER_FRAME * 2; // 3200 bytes (16-bit LE)

export const DEFAULT_VAD_RMS_THRESHOLD = 0.015;
export const DEFAULT_VAD_HANGOVER_FRAMES = 5;

/**
 * Downsample mono Float32 audio (-1.0..1.0) from `inputSampleRate` to 16kHz Int16 PCM.
 */
export function downsampleToPcm16k(
  input: Float32Array,
  inputSampleRate: number,
  targetSampleRate = TARGET_SAMPLE_RATE
): Int16Array {
  if (input.length === 0) {
    return new Int16Array(0);
  }
  if (inputSampleRate <= 0 || targetSampleRate <= 0) {
    throw new RangeError("Sample rates must be positive");
  }

  if (inputSampleRate === targetSampleRate) {
    const out = new Int16Array(input.length);
    for (let i = 0; i < input.length; i += 1) {
      out[i] = floatToInt16(input[i]);
    }
    return out;
  }

  const ratio = inputSampleRate / targetSampleRate;
  const outputLength = Math.floor(input.length / ratio);
  const out = new Int16Array(outputLength);

  for (let i = 0; i < outputLength; i += 1) {
    const start = Math.floor(i * ratio);
    const end = Math.min(input.length, Math.floor((i + 1) * ratio));
    let sum = 0;
    let count = 0;
    for (let j = start; j < end; j += 1) {
      sum += input[j];
      count += 1;
    }
    const avg = count > 0 ? sum / count : input[start] ?? 0;
    out[i] = floatToInt16(avg);
  }
  return out;
}

export function floatToInt16(sample: number): number {
  const clamped = Math.max(-1, Math.min(1, sample));
  return clamped < 0 ? Math.round(clamped * 0x8000) : Math.round(clamped * 0x7fff);
}

/**
 * Compute normalized RMS energy (0.0..1.0) for Float32 or Int16 audio samples.
 */
export function computeRmsLevel(samples: Float32Array | Int16Array): number {
  if (samples.length === 0) {
    return 0;
  }
  const scale = samples instanceof Int16Array ? 32768 : 1;
  let sumSquares = 0;
  for (let i = 0; i < samples.length; i += 1) {
    const normalized = samples[i] / scale;
    sumSquares += normalized * normalized;
  }
  return Math.min(1, Math.sqrt(sumSquares / samples.length));
}

export interface VadDecision {
  isSpeech: boolean;
  rmsLevel: number;
}

/**
 * Lightweight zero-dependency Voice Activity Detector with hangover smoothing
 * so trailing syllables are not clipped between 100ms frames.
 */
export class EnergyVadDetector {
  private readonly threshold: number;
  private readonly hangoverFrames: number;
  private remainingHangover = 0;

  constructor(
    threshold = DEFAULT_VAD_RMS_THRESHOLD,
    hangoverFrames = DEFAULT_VAD_HANGOVER_FRAMES
  ) {
    this.threshold = threshold;
    this.hangoverFrames = Math.max(0, hangoverFrames);
  }

  evaluate(samples: Float32Array | Int16Array): VadDecision {
    const rmsLevel = computeRmsLevel(samples);
    if (rmsLevel >= this.threshold) {
      this.remainingHangover = this.hangoverFrames;
      return { isSpeech: true, rmsLevel };
    }
    if (this.remainingHangover > 0) {
      this.remainingHangover -= 1;
      return { isSpeech: true, rmsLevel };
    }
    return { isSpeech: false, rmsLevel };
  }

  reset(): void {
    this.remainingHangover = 0;
  }
}
