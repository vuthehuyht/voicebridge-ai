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

  it("returns null for replayed catch-up segments even if ttsAudioUrl is present", () => {
    const url = resolveTtsSegmentAudioUrl(makePayload({ isFinal: true, replay: true }), {
      ttsEnabled: true,
      preferredLang: "en-US",
    });
    expect(url).toBeNull();
  });
});

// Prefetch resolves through a few chained promises; a macrotask tick drains them all.
const flushPromises = (): Promise<void> => new Promise((resolve) => setTimeout(resolve, 0));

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
    vi.unstubAllGlobals();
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

  it("prefetches clips on enqueue, plays the blob URL and revokes it after playback", async () => {
    const audio = makeFakeAudio();
    const revoke = vi.fn();
    vi.stubGlobal("URL", { ...URL, revokeObjectURL: revoke, createObjectURL: vi.fn() });
    const prefetch = vi.fn(async (url: string) => `blob:${url}`);
    const queue = new AdaptiveAudioQueue(() => audio, { prefetch });

    queue.enqueue("https://cdn.example.com/a.mp3");
    queue.enqueue("https://cdn.example.com/b.mp3");
    // Both clips are requested immediately, before either one plays.
    expect(prefetch).toHaveBeenCalledTimes(2);

    await flushPromises();
    expect(audio.src).toBe("blob:https://cdn.example.com/a.mp3");

    audio.emit("ended");
    expect(revoke).toHaveBeenCalledWith("blob:https://cdn.example.com/a.mp3");
    // b was prefetched while a played, so it starts synchronously.
    expect(audio.src).toBe("blob:https://cdn.example.com/b.mp3");

    queue.clear();
    expect(revoke).toHaveBeenCalledWith("blob:https://cdn.example.com/b.mp3");
    vi.unstubAllGlobals();
  });

  it("falls back to the original URL when prefetch fails", async () => {
    const audio = makeFakeAudio();
    const queue = new AdaptiveAudioQueue(() => audio, {
      prefetch: async () => {
        throw new Error("network");
      },
    });

    queue.enqueue("https://cdn.example.com/a.mp3");
    await flushPromises();

    expect(audio.src).toBe("https://cdn.example.com/a.mp3");
  });

  it("caps the backlog and revokes the evicted, still-unplayed clips", async () => {
    const audio = makeFakeAudio();
    const revoke = vi.fn();
    vi.stubGlobal("URL", { ...URL, revokeObjectURL: revoke, createObjectURL: vi.fn() });
    const queue = new AdaptiveAudioQueue(() => audio, {
      maxQueueSize: 2,
      prefetch: async (url) => `blob:${url}`,
    });

    queue.enqueue("https://cdn.example.com/1.mp3"); // starts playing immediately
    queue.enqueue("https://cdn.example.com/2.mp3");
    queue.enqueue("https://cdn.example.com/3.mp3");
    queue.enqueue("https://cdn.example.com/4.mp3"); // evicts 2 (oldest waiting)
    await flushPromises();

    expect(revoke).toHaveBeenCalledWith("blob:https://cdn.example.com/2.mp3");
    audio.emit("ended");
    expect(audio.src).toBe("blob:https://cdn.example.com/3.mp3");
    audio.emit("ended");
    expect(audio.src).toBe("blob:https://cdn.example.com/4.mp3");
    vi.unstubAllGlobals();
  });

  it("unlock() primes the shared audio element synchronously for later async playback", async () => {
    const audio = makeFakeAudio();
    const factory = vi.fn(() => audio);
    const queue = new AdaptiveAudioQueue(factory);

    queue.unlock();
    expect(audio.play).toHaveBeenCalledTimes(1);
    expect(audio.muted).toBe(true);
    expect(audio.src).toContain("data:audio/wav");

    await Promise.resolve();
    await Promise.resolve();
    expect(audio.muted).toBe(false);
    expect(audio.pause).toHaveBeenCalled();

    // The unlocked element is reused for real clips instead of creating a fresh (locked) one.
    queue.enqueue("https://cdn.example.com/a.mp3");
    expect(factory).toHaveBeenCalledTimes(1);
    expect(audio.src).toBe("https://cdn.example.com/a.mp3");
  });

  it("preserves 1.2x playbackRate when browser resets playbackRate on audio.src assignment", async () => {
    const base = makeFakeAudio();
    let currentSrc = "";
    const browserAudio = Object.defineProperties(base, {
      src: {
        get: () => currentSrc,
        set: (value: string) => {
          currentSrc = value;
          // HTMLMediaElement spec resets playbackRate to defaultPlaybackRate on src change.
          base.playbackRate = 1.0;
        },
        configurable: true,
      },
    }) as typeof base;

    const queue = new AdaptiveAudioQueue(() => browserAudio, { prefetch: async () => null });
    queue.enqueue("https://cdn.example.com/1.mp3");
    queue.enqueue("https://cdn.example.com/2.mp3");
    queue.enqueue("https://cdn.example.com/3.mp3");
    await flushPromises();
    expect(browserAudio.playbackRate).toBe(1.2);

    browserAudio.emit("ended"); // now backlog = 2 (clip 2 playing + clip 3 waiting)
    await flushPromises();
    expect(browserAudio.src).toBe("https://cdn.example.com/2.mp3");
    expect(browserAudio.playbackRate).toBe(1.2);
  });

  it("revokes objectUrl when a pending-prefetch entry is evicted or cleared, and destroy() cleans up", async () => {
    const revoke = vi.fn();
    vi.stubGlobal("URL", { revokeObjectURL: revoke });
    const audio = makeFakeAudio();

    let resolvePending!: (value: string | null) => void;
    const pendingPromise = new Promise<string | null>((resolve) => {
      resolvePending = resolve;
    });
    const queue = new AdaptiveAudioQueue(() => audio, {
      maxQueueSize: 1,
      prefetch: (url) => (url.endsWith("2.mp3") ? pendingPromise : Promise.resolve(`blob:${url}`)),
    });

    queue.enqueue("https://cdn.example.com/1.mp3");
    queue.enqueue("https://cdn.example.com/2.mp3"); // pending prefetch
    queue.enqueue("https://cdn.example.com/3.mp3"); // evicts 2 while still pending

    resolvePending("blob:https://cdn.example.com/2.mp3");
    await flushPromises();
    expect(revoke).toHaveBeenCalledWith("blob:https://cdn.example.com/2.mp3");

    // clear() while a prefetch is pending revokes its objectUrl and does not start playback
    let resolveCleared!: (value: string | null) => void;
    const clearedPromise = new Promise<string | null>((resolve) => {
      resolveCleared = resolve;
    });
    const queue2 = new AdaptiveAudioQueue(() => makeFakeAudio(), {
      prefetch: () => clearedPromise,
    });
    queue2.enqueue("https://cdn.example.com/p.mp3");
    queue2.clear();
    resolveCleared("blob:https://cdn.example.com/p.mp3");
    await flushPromises();
    expect(revoke).toHaveBeenCalledWith("blob:https://cdn.example.com/p.mp3");

    queue.destroy();
    expect(audio.removeEventListener).toHaveBeenCalledTimes(2);
    vi.unstubAllGlobals();
  });
});
