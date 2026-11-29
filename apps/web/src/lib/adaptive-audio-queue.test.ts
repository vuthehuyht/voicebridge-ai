import { afterEach, describe, expect, it, vi } from "vitest";
import { AdaptiveAudioQueue, resolveTtsSegmentAudioUrl } from "./adaptive-audio-queue";
import type { SubtitleSegmentPayload } from "./audio-ingest-client";

function makePayload(overrides: Partial<SubtitleSegmentPayload> = {}): SubtitleSegmentPayload {
  return {
    roomId: "rm_1",
    segmentId: "seg-1",
    seqStart: 1,
    seqEnd: 2,
    isFinal: true,
    sourceLang: "vi-VN",
    sourceText: "Xin chao",
    targetLang: "en-US",
    translatedText: "Hello",
    ttsAudioUrl: "https://cdn.example.com/tts/rm_1/seg-1_en-US.mp3",
    startTimeMs: 0,
    endTimeMs: 200,
    ts: 1700000000000,
    ...overrides,
  };
}

describe("resolveTtsSegmentAudioUrl", () => {
  it("returns the URL when final, enabled, matching language and non-null", () => {
    const url = resolveTtsSegmentAudioUrl(makePayload(), {
      ttsEnabled: true,
      preferredLang: "en-US",
    });
    expect(url).toBe("https://cdn.example.com/tts/rm_1/seg-1_en-US.mp3");
  });

  it("returns null when TTS is disabled", () => {
    const url = resolveTtsSegmentAudioUrl(makePayload(), {
      ttsEnabled: false,
      preferredLang: "en-US",
    });
    expect(url).toBeNull();
  });

  it("returns null when the segment is a partial (not final)", () => {
    const url = resolveTtsSegmentAudioUrl(makePayload({ isFinal: false }), {
      ttsEnabled: true,
      preferredLang: "en-US",
    });
    expect(url).toBeNull();
  });

  it("returns null when the segment's language doesn't match the current channel", () => {
    const url = resolveTtsSegmentAudioUrl(makePayload({ targetLang: "ja-JP" }), {
      ttsEnabled: true,
      preferredLang: "en-US",
    });
    expect(url).toBeNull();
  });

  it("returns null when the backend sent no audio for this segment", () => {
    const url = resolveTtsSegmentAudioUrl(makePayload({ ttsAudioUrl: null }), {
      ttsEnabled: true,
      preferredLang: "en-US",
    });
    expect(url).toBeNull();
  });
});

function makeFakeAudio() {
  const listeners: Record<string, Array<() => void>> = {};
  const audio = {
    src: "",
    playbackRate: 1,
    play: vi.fn().mockResolvedValue(undefined),
    pause: vi.fn(),
    addEventListener: vi.fn((event: string, cb: () => void) => {
      listeners[event] = [...(listeners[event] ?? []), cb];
    }),
    removeEventListener: vi.fn(),
    emit(event: string) {
      for (const cb of listeners[event] ?? []) cb();
    },
  };
  return audio as unknown as HTMLAudioElement & { emit: (e: string) => void };
}

describe("AdaptiveAudioQueue", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("plays enqueued URLs in order, one at a time", () => {
    const audio = makeFakeAudio();
    const queue = new AdaptiveAudioQueue(() => audio);

    queue.enqueue("https://cdn.example.com/a.mp3");
    expect(audio.src).toBe("https://cdn.example.com/a.mp3");
    expect(audio.play).toHaveBeenCalledTimes(1);

    queue.enqueue("https://cdn.example.com/b.mp3");
    // Second URL is queued, not played yet (first still "playing").
    expect(audio.src).toBe("https://cdn.example.com/a.mp3");

    audio.emit("ended");
    expect(audio.src).toBe("https://cdn.example.com/b.mp3");
    expect(audio.play).toHaveBeenCalledTimes(2);
  });

  it("speeds up playback when a backlog builds and resets when it drains", () => {
    const audio = makeFakeAudio();
    const queue = new AdaptiveAudioQueue(() => audio);

    queue.enqueue("https://cdn.example.com/a.mp3");
    queue.enqueue("https://cdn.example.com/b.mp3");
    queue.enqueue("https://cdn.example.com/c.mp3");
    expect(audio.playbackRate).toBeGreaterThan(1);

    audio.emit("ended"); // -> b, still 1 queued behind -> stays sped up
    audio.emit("ended"); // -> c, queue now empty -> back to normal
    expect(audio.playbackRate).toBe(1);
  });

  it("clear() stops playback and drops anything queued", () => {
    const audio = makeFakeAudio();
    const queue = new AdaptiveAudioQueue(() => audio);
    queue.enqueue("https://cdn.example.com/a.mp3");
    queue.enqueue("https://cdn.example.com/b.mp3");

    queue.clear();
    expect(audio.pause).toHaveBeenCalled();

    audio.emit("ended");
    // Nothing left to play; src should not have advanced to b.
    expect(audio.src).toBe("https://cdn.example.com/a.mp3");
  });

  it("moves on to the next item when play() is rejected (e.g. autoplay policy)", async () => {
    const audio = makeFakeAudio();
    audio.play = vi.fn().mockResolvedValue(undefined).mockRejectedValueOnce(new Error("NotAllowedError"));
    const queue = new AdaptiveAudioQueue(() => audio);

    queue.enqueue("https://cdn.example.com/a.mp3");
    queue.enqueue("https://cdn.example.com/b.mp3");
    // Let the rejected play() promise's .catch() handler run.
    await Promise.resolve();
    await Promise.resolve();

    expect(audio.src).toBe("https://cdn.example.com/b.mp3");
  });

  it("moves on to the next item when the audio element emits an error", () => {
    const audio = makeFakeAudio();
    const queue = new AdaptiveAudioQueue(() => audio);

    queue.enqueue("https://cdn.example.com/a.mp3");
    queue.enqueue("https://cdn.example.com/b.mp3");
    expect(audio.src).toBe("https://cdn.example.com/a.mp3");

    audio.emit("error");
    expect(audio.src).toBe("https://cdn.example.com/b.mp3");
  });

  it("ignores a redelivered segmentId instead of playing its audio twice", () => {
    const audio = makeFakeAudio();
    const queue = new AdaptiveAudioQueue(() => audio);

    queue.enqueue("https://cdn.example.com/a.mp3");
    queue.enqueue("https://cdn.example.com/a.mp3"); // redelivered (hub/reconnect replay)
    queue.enqueue("https://cdn.example.com/b.mp3");

    audio.emit("ended");
    // Only "b" should follow "a" - the duplicate "seg-a" must not have been queued.
    expect(audio.src).toBe("https://cdn.example.com/b.mp3");
    expect(audio.play).toHaveBeenCalledTimes(2);
  });
});
