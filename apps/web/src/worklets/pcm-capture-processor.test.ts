import fs from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

interface PostedAudioFrame {
  type: string;
  pcmBuffer: ArrayBuffer;
  isSpeech: boolean;
  rmsLevel: number;
  timestampMs: number;
}

interface WorkletInstance {
  process: (inputs: Float32Array[][]) => boolean;
}

function createWorkletProcessor(inputSampleRate: number): {
  processor: WorkletInstance;
  frames: PostedAudioFrame[];
} {
  const workletPath = path.resolve(
    process.cwd(),
    "public/worklets/pcm-capture-processor.js"
  );
  const source = fs.readFileSync(workletPath, "utf8");
  const frames: PostedAudioFrame[] = [];

  class MockAudioWorkletProcessor {
    port = {
      postMessage: (msg: PostedAudioFrame) => {
        frames.push(msg);
      },
    };
  }

  let registeredClass: (new (options?: unknown) => WorkletInstance) | null = null;
  const factory = new Function(
    "AudioWorkletProcessor",
    "registerProcessor",
    "sampleRate",
    `${source}\nreturn;`
  );
  factory(
    MockAudioWorkletProcessor,
    (_name: string, ctor: new (options?: unknown) => WorkletInstance) => {
      registeredClass = ctor;
    },
    inputSampleRate
  );

  if (!registeredClass) {
    throw new Error("Processor was not registered");
  }
  const Ctor = registeredClass as new (options?: unknown) => WorkletInstance;
  return {
    processor: new Ctor({ processorOptions: { targetSampleRate: 16000 } }),
    frames,
  };
}

function measureRms(frames: PostedAudioFrame[]): number {
  let sumSq = 0;
  let count = 0;
  for (const frame of frames) {
    const samples = new Int16Array(frame.pcmBuffer);
    for (let i = 0; i < samples.length; i += 1) {
      const normalized = samples[i] / 32768;
      sumSq += normalized * normalized;
      count += 1;
    }
  }
  return Math.sqrt(sumSq / count);
}

describe("PcmCaptureProcessor worklet", () => {
  it("attenuates frequencies above 8kHz (anti-alias) compared to passband speech", () => {
    const feedSine = (freqHz: number, inputRate = 48000): PostedAudioFrame[] => {
      const { processor, frames } = createWorkletProcessor(inputRate);
      const totalSamples = inputRate; // 1 second = 10 frames @ 16kHz
      const chunkSize = 128;
      for (let start = 0; start < totalSamples; start += chunkSize) {
        const len = Math.min(chunkSize, totalSamples - start);
        const chunk = new Float32Array(len);
        for (let i = 0; i < len; i += 1) {
          chunk[i] = 0.5 * Math.sin((2 * Math.PI * freqHz * (start + i)) / inputRate);
        }
        processor.process([[chunk]]);
      }
      return frames;
    };

    const passbandFrames = feedSine(1000);
    const aliasFrames = feedSine(12000);

    expect(passbandFrames).toHaveLength(10);
    expect(aliasFrames).toHaveLength(10);

    // Skip initial transient frame and compare steady-state attenuation (> 15 dB).
    const passRms = measureRms(passbandFrames.slice(1));
    const aliasRms = measureRms(aliasFrames.slice(1));
    const attenuationDb = 20 * Math.log10(passRms / Math.max(aliasRms, 1e-6));
    expect(attenuationDb).toBeGreaterThan(15);
  });

  it("maintains smooth continuity across 128-sample chunk boundaries at 44.1kHz", () => {
    const inputRate = 44100;
    const { processor, frames } = createWorkletProcessor(inputRate);
    const totalSamples = inputRate; // 1 second -> 10 frames @ 16kHz (16000 samples)
    const chunkSize = 128;

    for (let start = 0; start < totalSamples; start += chunkSize) {
      const len = Math.min(chunkSize, totalSamples - start);
      const chunk = new Float32Array(len);
      for (let i = 0; i < len; i += 1) {
        chunk[i] = 0.4 * Math.sin((2 * Math.PI * 500 * (start + i)) / inputRate);
      }
      processor.process([[chunk]]);
    }

    expect(frames).toHaveLength(10);
    // Check steady-state frames for absence of boundary discontinuities/spikes.
    const samples = new Int16Array(frames[2].pcmBuffer);
    let maxStep = 0;
    for (let i = 1; i < samples.length; i += 1) {
      const step = Math.abs(samples[i] - samples[i - 1]);
      if (step > maxStep) {
        maxStep = step;
      }
    }
    // 500Hz sine at 16kHz has max step ~ 0.4 * 2*pi*500/16000 * 32767 ≈ 2573.
    expect(maxStep).toBeLessThan(3200);
  });

  it("sets isSpeech and hangover flags based on RMS threshold", () => {
    const { processor, frames } = createWorkletProcessor(16000);
    const loud = new Float32Array(1600).fill(0.2);
    const silence = new Float32Array(1600).fill(0);

    processor.process([[loud]]);
    expect(frames[0].isSpeech).toBe(true);

    // Hangover defaults to 5 frames before dropping back to silence.
    for (let i = 0; i < 6; i += 1) {
      processor.process([[silence]]);
    }
    expect(frames[5].isSpeech).toBe(true);
    expect(frames[6].isSpeech).toBe(false);
  });

  it("upsamples 8kHz input to 16kHz frames cleanly", () => {
    const inputRate = 8000;
    const { processor, frames } = createWorkletProcessor(inputRate);
    // Feed 1s + 1 chunk so linear interpolation has enough trailing samples for 10 full 100ms frames.
    const totalSamples = inputRate + 128;
    const chunkSize = 128;

    for (let start = 0; start < totalSamples; start += chunkSize) {
      const len = Math.min(chunkSize, totalSamples - start);
      const chunk = new Float32Array(len);
      for (let i = 0; i < len; i += 1) {
        chunk[i] = 0.4 * Math.sin((2 * Math.PI * 500 * (start + i)) / inputRate);
      }
      processor.process([[chunk]]);
    }

    expect(frames).toHaveLength(10);
    for (const frame of frames) {
      expect(new Int16Array(frame.pcmBuffer)).toHaveLength(1600);
    }
    expect(measureRms(frames.slice(1))).toBeGreaterThan(0.1);
  });

  it("downsamples 96kHz input to 16kHz with anti-alias attenuation", () => {
    const feedSine96k = (freqHz: number): PostedAudioFrame[] => {
      const inputRate = 96000;
      const { processor, frames } = createWorkletProcessor(inputRate);
      const totalSamples = inputRate;
      const chunkSize = 128;
      for (let start = 0; start < totalSamples; start += chunkSize) {
        const len = Math.min(chunkSize, totalSamples - start);
        const chunk = new Float32Array(len);
        for (let i = 0; i < len; i += 1) {
          chunk[i] = 0.5 * Math.sin((2 * Math.PI * freqHz * (start + i)) / inputRate);
        }
        processor.process([[chunk]]);
      }
      return frames;
    };

    const passband = feedSine96k(1000);
    const alias = feedSine96k(12000);
    expect(passband).toHaveLength(10);
    expect(alias).toHaveLength(10);

    const attenuationDb = 20 * Math.log10(measureRms(passband.slice(1)) / Math.max(measureRms(alias.slice(1)), 1e-6));
    expect(attenuationDb).toBeGreaterThan(15);
  });

  it("maintains smooth continuity across 128-sample chunk boundaries at 48kHz", () => {
    const inputRate = 48000;
    const { processor, frames } = createWorkletProcessor(inputRate);
    const totalSamples = inputRate;
    const chunkSize = 128;

    for (let start = 0; start < totalSamples; start += chunkSize) {
      const len = Math.min(chunkSize, totalSamples - start);
      const chunk = new Float32Array(len);
      for (let i = 0; i < len; i += 1) {
        chunk[i] = 0.4 * Math.sin((2 * Math.PI * 500 * (start + i)) / inputRate);
      }
      processor.process([[chunk]]);
    }

    expect(frames).toHaveLength(10);
    const samples = new Int16Array(frames[2].pcmBuffer);
    let maxStep = 0;
    for (let i = 1; i < samples.length; i += 1) {
      const step = Math.abs(samples[i] - samples[i - 1]);
      if (step > maxStep) {
        maxStep = step;
      }
    }
    expect(maxStep).toBeLessThan(3200);
  });
});
