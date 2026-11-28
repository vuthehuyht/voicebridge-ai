import { describe, expect, it } from "vitest";
import {
  EnergyVadDetector,
  SAMPLES_PER_FRAME,
  computeRmsLevel,
  downsampleToPcm16k,
} from "./audio-resampler";

describe("audio-resampler & EnergyVadDetector", () => {
  it("downsamples 48kHz mono audio to 16kHz PCM16 with exact 100ms frame length", () => {
    // 100ms at 48kHz = 4800 samples -> 1600 samples at 16kHz
    const input = new Float32Array(4800);
    for (let i = 0; i < input.length; i += 1) {
      input[i] = Math.sin((2 * Math.PI * 440 * i) / 48000) * 0.5;
    }

    const pcm = downsampleToPcm16k(input, 48000);
    expect(pcm.length).toBe(SAMPLES_PER_FRAME);
    expect(pcm.byteLength).toBe(3200);
  });

  it("clamps out-of-range float samples safely to Int16 bounds", () => {
    const pcm = downsampleToPcm16k(new Float32Array([-2.0, 0, 2.0]), 16000);
    expect(Array.from(pcm)).toEqual([-32768, 0, 32767]);
  });

  it("detects speech with hangover smoothing and returns to silence afterwards", () => {
    const vad = new EnergyVadDetector(0.02, 2);
    const silence = new Int16Array(1600);
    const speech = new Int16Array(1600).fill(5000);

    expect(computeRmsLevel(silence)).toBe(0);
    expect(vad.evaluate(silence).isSpeech).toBe(false);

    const speechResult = vad.evaluate(speech);
    expect(speechResult.isSpeech).toBe(true);
    expect(speechResult.rmsLevel).toBeGreaterThan(0.1);

    // Hangover keeps speech active for 2 trailing frames
    expect(vad.evaluate(silence).isSpeech).toBe(true);
    expect(vad.evaluate(silence).isSpeech).toBe(true);
    expect(vad.evaluate(silence).isSpeech).toBe(false);
  });
});
