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

/** Sequential TTS audio playback queue that speeds up when a backlog builds (FR-405). */
export class AdaptiveAudioQueue {
  private readonly audioFactory: () => HTMLAudioElement;
  private audio: HTMLAudioElement | null = null;
  private queue: string[] = [];
  private playing = false;
  private readonly onEnded = (): void => {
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
      // Ignore autoplay-policy rejections; playback simply doesn't start.
    });
  }

  enqueue(url: string): void {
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
      this.audio = null;
    }
  }
}
