/**
 * Client-side 3-minute speech-gated audio ring buffer (FR-301, spec 03 §2.6.3).
 *
 * Retains up to 1,800 packed 100ms frames (~5.8 MB PCM 16kHz Mono) in RAM until
 * pruned by `STREAM_ACK.lastCommittedSeq` (live) or `BACKFILL_ACK.committedSeq`
 * (backfill). When speechGated is enabled, only speech frames plus a 300ms
 * pre-roll and 300ms post-roll window are kept; long silence is dropped.
 */

export const DEFAULT_RING_BUFFER_MAX_FRAMES = 1800; // 3 minutes at 100ms/frame
export const DEFAULT_PRE_ROLL_FRAMES = 3; // 300ms pre-speech context
export const DEFAULT_POST_ROLL_FRAMES = 3; // 300ms post-speech hangover
export const FRAME_DURATION_MS = 100;

export interface BufferedAudioFrame {
  seqId: number;
  timestampMs: number;
  isSpeech: boolean;
  packet: Uint8Array<ArrayBuffer>;
}

export interface LostAudioRange {
  fromTs: number;
  toTs: number;
}

export interface ClientAudioRingBufferOptions {
  maxFrames?: number;
  speechGated?: boolean;
  preRollFrames?: number;
  postRollFrames?: number;
}

export class ClientAudioRingBuffer {
  private readonly maxFrames: number;
  private readonly speechGated: boolean;
  private readonly preRollLimit: number;
  private readonly postRollLimit: number;
  private frames: BufferedAudioFrame[] = [];
  private preRoll: BufferedAudioFrame[] = [];
  private postRollRemaining = 0;
  private lostRange: LostAudioRange | null = null;

  constructor(maxFramesOrOptions: number | ClientAudioRingBufferOptions = DEFAULT_RING_BUFFER_MAX_FRAMES) {
    const opts: ClientAudioRingBufferOptions =
      typeof maxFramesOrOptions === "number"
        ? { maxFrames: maxFramesOrOptions }
        : maxFramesOrOptions;
    const maxFrames = opts.maxFrames ?? DEFAULT_RING_BUFFER_MAX_FRAMES;
    if (!Number.isInteger(maxFrames) || maxFrames <= 0) {
      throw new RangeError(`maxFrames must be a positive integer, got ${maxFrames}`);
    }
    this.maxFrames = maxFrames;
    this.speechGated = opts.speechGated ?? false;
    this.preRollLimit = Math.max(0, opts.preRollFrames ?? DEFAULT_PRE_ROLL_FRAMES);
    this.postRollLimit = Math.max(0, opts.postRollFrames ?? DEFAULT_POST_ROLL_FRAMES);
  }

  get size(): number {
    return this.frames.length;
  }

  get capacity(): number {
    return this.maxFrames;
  }

  get bufferedDurationMs(): number {
    return this.frames.length * FRAME_DURATION_MS;
  }

  get capacityDurationMs(): number {
    return this.maxFrames * FRAME_DURATION_MS;
  }

  get totalBytes(): number {
    return this.frames.reduce((acc, item) => acc + item.packet.byteLength, 0);
  }

  get lostAudioRange(): LostAudioRange | null {
    return this.lostRange;
  }

  clearLostAudioRange(): void {
    this.lostRange = null;
  }

  push(frame: BufferedAudioFrame): void {
    if (!this.speechGated) {
      this.appendWithOverflowTracking(frame);
      return;
    }
    if (frame.isSpeech) {
      for (const pre of this.preRoll) {
        this.appendWithOverflowTracking(pre);
      }
      this.preRoll = [];
      this.appendWithOverflowTracking(frame);
      this.postRollRemaining = this.postRollLimit;
      return;
    }
    if (this.postRollRemaining > 0) {
      this.appendWithOverflowTracking(frame);
      this.postRollRemaining -= 1;
      return;
    }
    if (this.preRollLimit > 0) {
      this.preRoll.push(frame);
      if (this.preRoll.length > this.preRollLimit) {
        this.preRoll.shift();
      }
    }
  }

  private appendWithOverflowTracking(frame: BufferedAudioFrame): void {
    this.frames.push(frame);
    if (this.frames.length > this.maxFrames) {
      const overflow = this.frames.length - this.maxFrames;
      this.markLost(this.frames.splice(0, overflow));
    }
  }

  private markLost(lost: BufferedAudioFrame[]): void {
    for (const item of lost) {
      if (!this.lostRange) {
        this.lostRange = { fromTs: item.timestampMs, toTs: item.timestampMs };
      } else {
        this.lostRange = {
          fromTs: Math.min(this.lostRange.fromTs, item.timestampMs),
          toTs: Math.max(this.lostRange.toTs, item.timestampMs),
        };
      }
    }
  }

  /**
   * Drop frames within `[fromSeq, toSeq]` that can no longer be delivered (e.g. the server
   * refused their backfill) and report their time span as lost audio.
   */
  discardRange(fromSeq: number, toSeq: number): number {
    const lost = this.getRange(fromSeq, toSeq);
    if (lost.length === 0) {
      return 0;
    }
    this.markLost(lost);
    this.frames = this.frames.filter((frame) => frame.seqId < fromSeq || frame.seqId > toSeq);
    return lost.length;
  }

  /**
   * Prune all buffered frames whose `seqId <= lastCommittedSeq`.
   * Returns the number of frames removed.
   */
  acknowledge(lastCommittedSeq: number): number {
    if (lastCommittedSeq <= 0 || this.frames.length === 0) {
      return 0;
    }
    const before = this.frames.length;
    this.frames = this.frames.filter((frame) => frame.seqId > lastCommittedSeq);
    return before - this.frames.length;
  }

  /**
   * Prune frames within `[fromSeq, committedSeq]` (used by BACKFILL_ACK so live
   * frames with `seqId > toSeq` are never touched).
   */
  acknowledgeRange(fromSeq: number, committedSeq: number): number {
    if (committedSeq < fromSeq || this.frames.length === 0) {
      return 0;
    }
    const before = this.frames.length;
    this.frames = this.frames.filter(
      (frame) => frame.seqId < fromSeq || frame.seqId > committedSeq
    );
    return before - this.frames.length;
  }

  /**
   * Return buffered frames with `seqId > afterSeq` in ascending order for replay.
   */
  getUnacknowledged(afterSeq = 0): BufferedAudioFrame[] {
    return this.frames.filter((frame) => frame.seqId > afterSeq);
  }

  /**
   * Return buffered frames within `[fromSeq, toSeq]` inclusive.
   */
  getRange(fromSeq: number, toSeq: number): BufferedAudioFrame[] {
    return this.frames.filter((frame) => frame.seqId >= fromSeq && frame.seqId <= toSeq);
  }

  clear(): void {
    this.frames = [];
    this.preRoll = [];
    this.postRollRemaining = 0;
    this.lostRange = null;
  }
}
