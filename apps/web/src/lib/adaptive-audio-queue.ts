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
  if (!payload.isFinal || !opts.ttsEnabled) {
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

/** Sequential TTS audio playback queue that speeds up when a backlog builds (FR-405). */
export class AdaptiveAudioQueue {
  private readonly audioFactory: () => HTMLAudioElement;
  private audio: HTMLAudioElement | null = null;
  private queue: string[] = [];
  private playing = false;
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

  constructor(audioFactory: () => HTMLAudioElement = () => new Audio()) {
    this.audioFactory = audioFactory;
  }

  private getAudio(): HTMLAudioElement {
    if (this.audio === null) {
      this.audio = this.audioFactory();
      this.audio.addEventListener("ended", this.onEnded);
      this.audio.addEventListener("error", this.onError);
    }
    return this.audio;
  }

  private updatePlaybackRate(): void {
    const audio = this.getAudio();
    const backlog = this.queue.length + (this.playing ? 1 : 0);
    audio.playbackRate = backlog >= 2 ? SPEED_UP_PLAYBACK_RATE : NORMAL_PLAYBACK_RATE;
  }

  private playNext(): void {
    const nextUrl = this.queue.shift();
    this.updatePlaybackRate();
    if (nextUrl === undefined) {
      return;
    }
    const audio = this.getAudio();
    this.playing = true;
    audio.src = nextUrl;
    audio.play().catch(() => {
      // Autoplay-policy rejection (or similar): this clip never fires "ended" either,
      // so move on instead of leaving the queue stuck forever.
      this.playing = false;
      this.playNext();
    });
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

    this.queue.push(url);
    this.updatePlaybackRate();
    if (!this.playing) {
      this.playNext();
    }
  }

  clear(): void {
    this.queue = [];
    this.playing = false;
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
