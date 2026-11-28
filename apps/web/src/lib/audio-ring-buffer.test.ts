import { describe, expect, it } from "vitest";
import { ClientAudioRingBuffer, DEFAULT_RING_BUFFER_MAX_FRAMES } from "./audio-ring-buffer";

function makeFrame(seqId: number) {
  return {
    seqId,
    timestampMs: 1764325200000 + seqId * 100,
    isSpeech: true,
    packet: new Uint8Array(3216), // 16B header + 3200B PCM
  };
}

describe("ClientAudioRingBuffer", () => {
  it("caps stored frames at 50 (5 seconds) and stays well below 2MB RAM", () => {
    const buffer = new ClientAudioRingBuffer();
    expect(buffer.capacity).toBe(DEFAULT_RING_BUFFER_MAX_FRAMES);

    for (let seq = 1; seq <= 65; seq += 1) {
      buffer.push(makeFrame(seq));
    }

    expect(buffer.size).toBe(50);
    expect(buffer.totalBytes).toBe(50 * 3216);
    expect(buffer.totalBytes).toBeLessThan(2 * 1024 * 1024);

    const remaining = buffer.getUnacknowledged();
    expect(remaining[0].seqId).toBe(16);
    expect(remaining[remaining.length - 1].seqId).toBe(65);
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
  });
});
