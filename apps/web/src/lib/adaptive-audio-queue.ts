import type { SubtitleSegmentPayload } from "./audio-ingest-client";

export interface TtsSegmentOptions {
  ttsEnabled: boolean;
  preferredLang: string;
}

/** Decide whether a SUBTITLE_SEGMENT carries audio this listener should play now (FR-405). */
export function resolveTtsSegmentAudioUrl(
  payload: SubtitleSegmentPayload,
  opts: TtsSegmentOptions
): string | null {
  if (!payload.isFinal || payload.replay || !opts.ttsEnabled) {
    return null;
  }
  if (payload.targetLang !== opts.preferredLang) {
    return null;
  }
  return payload.ttsAudioUrl ?? null;
}

const SPEED_UP_PLAYBACK_RATE = 1.2;
const NORMAL_PLAYBACK_RATE = 1.0;
// Bounds memory for long-running rooms while still catching realistic redeliveries
// (hub replay, reconnect), which happen close together, not thousands of segments apart.
const MAX_REMEMBERED_URLS = 50;
// Beyond this backlog the listener is so far behind live speech that old clips are noise:
// drop the oldest unplayed ones instead of letting latency grow without bound.
const DEFAULT_MAX_QUEUE_SIZE = 5;
// 0.05s of 8kHz mono silence; played muted inside a user gesture to unlock iOS Safari audio.
const SILENT_WAV_DATA_URI =
  "data:audio/wav;base64,UklGRjQAAABXQVZFZm10IBAAAAABAAEAQB8AAEAfAAABAAgAZGF0YRAAAACAgICAgICAgICAgICAgICA";

/** Download a clip ahead of time (FR-405); null means "fall back to streaming the URL". */
export async function prefetchAudioAsObjectUrl(url: string): Promise<string | null> {
  if (
    typeof fetch !== "function" ||
    typeof URL === "undefined" ||
    typeof URL.createObjectURL !== "function"
  ) {
    return null;
  }
  try {
    const response = await fetch(url);
    if (!response.ok) {
      return null;
    }
    return URL.createObjectURL(await response.blob());
  } catch {
    return null;
  }
}

function revokeObjectUrl(objectUrl: string | null): void {
  if (objectUrl !== null && typeof URL !== "undefined" && typeof URL.revokeObjectURL === "function") {
    URL.revokeObjectURL(objectUrl);
  }
}

interface QueueEntry {
  url: string;
  objectUrl: string | null;
  // null = no prefetch configured; otherwise resolves once the prefetch attempt finished.
  ready: Promise<void> | null;
  settled: boolean;
  dropped: boolean;
}

export interface AdaptiveAudioQueueOptions {
  maxQueueSize?: number;
  prefetch?: (url: string) => Promise<string | null>;
}

/** Sequential TTS audio playback queue that speeds up when a backlog builds (FR-405). */
export class AdaptiveAudioQueue {
  private readonly audioFactory: () => HTMLAudioElement;
  private readonly maxQueueSize: number;
  private readonly prefetch: ((url: string) => Promise<string | null>) | null;
  private audio: HTMLAudioElement | null = null;
  private queue: QueueEntry[] = [];
  private playing = false;
  private currentObjectUrl: string | null = null;
  // Bumped by clear() so a prefetch that resolves afterwards never starts stale playback.
  private generation = 0;
  // Dedupe by URL (unique per room/segment/lang) rather than a caller-supplied id, so the
  // same underlying segment redelivered for a DIFFERENT language is never wrongly skipped.
  private readonly seenUrls: string[] = [];
  private readonly seenUrlSet = new Set<string>();
  private readonly onEnded = (): void => {
    this.playing = false;
    this.playNext();
  };
  // A load/decode error (e.g. CDN 403/404) also means this clip will never fire "ended".
  private readonly onError = (): void => {
    this.playing = false;
    this.playNext();
  };

  constructor(
    audioFactory: () => HTMLAudioElement = () => new Audio(),
    options: AdaptiveAudioQueueOptions = {}
  ) {
    this.audioFactory = audioFactory;
    this.maxQueueSize = Math.max(1, options.maxQueueSize ?? DEFAULT_MAX_QUEUE_SIZE);
    this.prefetch = options.prefetch ?? null;
  }

  private getAudio(): HTMLAudioElement {
    if (this.audio === null) {
      this.audio = this.audioFactory();
      this.audio.addEventListener("ended", this.onEnded);
      this.audio.addEventListener("error", this.onError);
    }
    return this.audio;
  }

  /**
   * Must be called synchronously inside a user gesture (click/submit). iOS Safari only lets an
   * HTMLAudioElement play later from async code (WebSocket messages) if it was started once
   * during a gesture; otherwise every TTS clip is rejected with NotAllowedError.
   */
  unlock(): void {
    const audio = this.getAudio();
    if (this.playing) {
      return;
    }
    audio.muted = true;
    audio.src = SILENT_WAV_DATA_URI;
    const restore = (): void => {
      if (!this.playing) {
        audio.pause();
      }
      audio.muted = false;
    };
    // Very old engines return undefined from play(); nothing to wait for in that case.
    const started: Promise<void> | undefined = audio.play();
    if (started && typeof started.then === "function") {
      started.then(restore, restore);
    } else {
      restore();
    }
  }

  private updatePlaybackRate(): void {
    const audio = this.getAudio();
    const backlog = this.queue.length + (this.playing ? 1 : 0);
    audio.playbackRate = backlog >= 2 ? SPEED_UP_PLAYBACK_RATE : NORMAL_PLAYBACK_RATE;
  }

  private releaseCurrentObjectUrl(): void {
    revokeObjectUrl(this.currentObjectUrl);
    this.currentObjectUrl = null;
  }

  private startEntry(entry: QueueEntry): void {
    const audio = this.getAudio();
    this.playing = true;
    this.currentObjectUrl = entry.objectUrl;
    audio.src = entry.objectUrl ?? entry.url;
    // Apply playbackRate AFTER assigning src, since browsers reset playbackRate on src change.
    this.updatePlaybackRate();
    audio.play().catch(() => {
      // Autoplay-policy rejection (or similar): this clip never fires "ended" either,
      // so move on instead of leaving the queue stuck forever.
      this.playing = false;
      this.playNext();
    });
  }

  private playNext(): void {
    this.releaseCurrentObjectUrl();
    const entry = this.queue.shift();
    if (entry === undefined) {
      this.updatePlaybackRate();
      return;
    }
    if (entry.ready === null || entry.settled) {
      this.startEntry(entry);
      return;
    }
    // The clip is still downloading: hold the "playing" slot so enqueue() does not start another.
    this.playing = true;
    const generation = this.generation;
    void entry.ready.then(() => {
      if (generation !== this.generation) {
        revokeObjectUrl(entry.objectUrl);
        return;
      }
      this.startEntry(entry);
    });
  }

  private discardEntry(entry: QueueEntry): void {
    entry.dropped = true;
    revokeObjectUrl(entry.objectUrl);
    entry.objectUrl = null;
  }

  enqueue(url: string): void {
    if (this.seenUrlSet.has(url)) {
      return;
    }
    this.seenUrlSet.add(url);
    this.seenUrls.push(url);
    if (this.seenUrls.length > MAX_REMEMBERED_URLS) {
      const oldest = this.seenUrls.shift();
      if (oldest !== undefined) {
        this.seenUrlSet.delete(oldest);
      }
    }

    while (this.queue.length >= this.maxQueueSize) {
      const evicted = this.queue.shift();
      if (evicted !== undefined) {
        this.discardEntry(evicted);
      }
    }

    const entry: QueueEntry = { url, objectUrl: null, ready: null, settled: false, dropped: false };
    if (this.prefetch !== null) {
      // Start downloading now so the clip is already buffered when its turn comes (FR-405).
      entry.ready = this.prefetch(url)
        .catch(() => null)
        .then((objectUrl) => {
          entry.settled = true;
          if (entry.dropped) {
            revokeObjectUrl(objectUrl);
          } else {
            entry.objectUrl = objectUrl;
          }
        });
    }
    this.queue.push(entry);
    this.updatePlaybackRate();
    if (!this.playing) {
      this.playNext();
    }
  }

  clear(): void {
    this.generation += 1;
    for (const entry of this.queue) {
      this.discardEntry(entry);
    }
    this.queue = [];
    this.playing = false;
    this.releaseCurrentObjectUrl();
    if (this.audio) {
      this.audio.pause();
    }
  }

  destroy(): void {
    this.clear();
    if (this.audio) {
      this.audio.removeEventListener("ended", this.onEnded);
      this.audio.removeEventListener("error", this.onError);
      this.audio = null;
    }
  }
}
