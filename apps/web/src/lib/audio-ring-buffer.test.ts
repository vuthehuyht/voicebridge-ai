import { describe, expect, it } from "vitest";
import { ClientAudioRingBuffer, DEFAULT_RING_BUFFER_MAX_FRAMES } from "./audio-ring-buffer";

function makeFrame(seqId: number, isSpeech = true) {
  return {
    seqId,
    timestampMs: 1764325200000 + seqId * 100,
    isSpeech,
    packet: new Uint8Array(3216), // 16B header + 3200B PCM
  };
}

describe("ClientAudioRingBuffer", () => {
  it("defaults to 1,800 frames (3 minutes) and caps memory under 6 MB", () => {
    const buffer = new ClientAudioRingBuffer();
    expect(buffer.capacity).toBe(DEFAULT_RING_BUFFER_MAX_FRAMES);
    expect(DEFAULT_RING_BUFFER_MAX_FRAMES).toBe(1800);
    expect(buffer.capacityDurationMs).toBe(180_000);

    for (let seq = 1; seq <= 1820; seq += 1) {
      buffer.push(makeFrame(seq));
    }

    expect(buffer.size).toBe(1800);
    expect(buffer.totalBytes).toBe(1800 * 3216);
    expect(buffer.totalBytes).toBeLessThan(6 * 1024 * 1024);

    const remaining = buffer.getUnacknowledged();
    expect(remaining[0].seqId).toBe(21);
    expect(remaining[remaining.length - 1].seqId).toBe(1820);
    expect(buffer.lostAudioRange).toEqual({
      fromTs: 1764325200000 + 100,
      toTs: 1764325200000 + 2000,
    });
  });

  it("prunes frames up to lastCommittedSeq on STREAM_ACK", () => {
    const buffer = new ClientAudioRingBuffer(10);
    for (let seq = 1; seq <= 6; seq += 1) {
      buffer.push(makeFrame(seq));
    }

    const removed = buffer.acknowledge(4);
    expect(removed).toBe(4);
    expect(buffer.size).toBe(2);
    expect(buffer.getUnacknowledged().map((f) => f.seqId)).toEqual([5, 6]);
  });

  it("returns only frames strictly greater than afterSeq for reconnect replay", () => {
    const buffer = new ClientAudioRingBuffer(10);
    for (let seq = 10; seq <= 14; seq += 1) {
      buffer.push(makeFrame(seq));
    }

    expect(buffer.getUnacknowledged(12).map((f) => f.seqId)).toEqual([13, 14]);
    buffer.clear();
    expect(buffer.size).toBe(0);
    expect(buffer.lostAudioRange).toBeNull();
  });

  it("keeps 300ms pre-roll and 300ms post-roll around speech while dropping long silence", () => {
    const buffer = new ClientAudioRingBuffer({
      maxFrames: 50,
      speechGated: true,
      preRollFrames: 3,
      postRollFrames: 3,
    });

    // 5 silent frames -> only last 3 stay in pre-roll
    for (let seq = 1; seq <= 5; seq += 1) {
      buffer.push(makeFrame(seq, false));
    }
    expect(buffer.size).toBe(0);

    // 2 speech frames -> flushes 3 pre-roll (3,4,5) + 6,7
    buffer.push(makeFrame(6, true));
    buffer.push(makeFrame(7, true));

    // 5 silent frames -> keeps 3 post-roll (8,9,10), drops 11,12
    for (let seq = 8; seq <= 12; seq += 1) {
      buffer.push(makeFrame(seq, false));
    }

    expect(buffer.getUnacknowledged().map((f) => f.seqId)).toEqual([3, 4, 5, 6, 7, 8, 9, 10]);
  });

  it("prunes only committed backfill range without removing live frames", () => {
    const buffer = new ClientAudioRingBuffer(20);
    for (let seq = 10; seq <= 25; seq += 1) {
      buffer.push(makeFrame(seq));
    }

    expect(buffer.getRange(10, 20).map((f) => f.seqId)).toEqual([
      10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20,
    ]);
    const pruned = buffer.acknowledgeRange(10, 16);
    expect(pruned).toBe(7);
    expect(buffer.getUnacknowledged().map((f) => f.seqId)).toEqual([
      17, 18, 19, 20, 21, 22, 23, 24, 25,
    ]);
  });

  it("discardRange removes undeliverable frames and reports them as lost audio", () => {
    const buffer = new ClientAudioRingBuffer({ maxFrames: 10 });
    for (let seq = 1; seq <= 5; seq += 1) {
      buffer.push({
        seqId: seq,
        timestampMs: 1_000 + seq * 100,
        isSpeech: true,
        packet: new Uint8Array([seq]),
      });
    }

    expect(buffer.discardRange(2, 3)).toBe(2);
    expect(buffer.getUnacknowledged().map((f) => f.seqId)).toEqual([1, 4, 5]);
    expect(buffer.lostAudioRange).toEqual({ fromTs: 1_200, toTs: 1_300 });
    expect(buffer.discardRange(7, 9)).toBe(0);
  });
});
