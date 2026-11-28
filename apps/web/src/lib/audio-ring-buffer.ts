/**
 * Client-side 5-second rolling audio ring buffer (FR-301 / TASK-AUD-04).
 *
 * Retains up to 50 packed 100ms frames (~160 KB, well under the 2 MB ceiling)
 * until pruned by `STREAM_ACK (lastCommittedSeq)` from the server so transient
 * network drops can replay unacknowledged frames seamlessly.
 */

export const DEFAULT_RING_BUFFER_MAX_FRAMES = 50; // 5 seconds at 100ms/frame

export interface BufferedAudioFrame {
  seqId: number;
  timestampMs: number;
  isSpeech: boolean;
  packet: Uint8Array<ArrayBuffer>;
}

export class ClientAudioRingBuffer {
  private readonly maxFrames: number;
  private frames: BufferedAudioFrame[] = [];

  constructor(maxFrames = DEFAULT_RING_BUFFER_MAX_FRAMES) {
    if (!Number.isInteger(maxFrames) || maxFrames <= 0) {
      throw new RangeError(`maxFrames must be a positive integer, got ${maxFrames}`);
    }
    this.maxFrames = maxFrames;
  }

  get size(): number {
    return this.frames.length;
  }

  get capacity(): number {
    return this.maxFrames;
  }

  get totalBytes(): number {
    return this.frames.reduce((acc, item) => acc + item.packet.byteLength, 0);
  }

  push(frame: BufferedAudioFrame): void {
    this.frames.push(frame);
    if (this.frames.length > this.maxFrames) {
      this.frames.splice(0, this.frames.length - this.maxFrames);
    }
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
   * Return buffered frames with `seqId > afterSeq` in ascending order for replay.
   */
  getUnacknowledged(afterSeq = 0): BufferedAudioFrame[] {
    return this.frames.filter((frame) => frame.seqId > afterSeq);
  }

  clear(): void {
    this.frames = [];
  }
}
