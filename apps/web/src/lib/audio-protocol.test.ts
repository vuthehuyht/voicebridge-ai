import { describe, expect, it } from "vitest";
import {
  AUDIO_CODEC_OPUS,
  AUDIO_CODEC_PCM_16KHZ,
  AUDIO_HEADER_SIZE_BYTES,
  packAudioFrame,
  unpackAudioFrame,
} from "./audio-protocol";

// Canonical cross-protocol golden vector shared with apps/backend/tests/unit/schemas/test_ws_protocol.py
const GOLDEN_HEX = "0102030400000192b3c4d5e60103000011223344";

function toHex(bytes: Uint8Array): string {
  return Array.from(bytes, (b) => b.toString(16).padStart(2, "0")).join("");
}

function fromHex(hex: string): Uint8Array {
  const bytes = new Uint8Array(hex.length / 2);
  for (let i = 0; i < bytes.length; i += 1) {
    bytes[i] = Number.parseInt(hex.slice(i * 2, i * 2 + 2), 16);
  }
  return bytes;
}

describe("audio-protocol (16-byte big-endian >IQBBH)", () => {
  it("packs to the exact cross-protocol golden hex vector matching Python struct.pack", () => {
    const packed = packAudioFrame({
      seqId: 0x01020304,
      timestampMs: 1729592874470, // 0x00000192b3c4d5e6
      codec: AUDIO_CODEC_PCM_16KHZ,
      isSpeech: true,
      endOfTurn: true,
      reserved: 0,
      audioPayload: new Uint8Array([0x11, 0x22, 0x33, 0x44]),
    });

    expect(packed.byteLength).toBe(AUDIO_HEADER_SIZE_BYTES + 4);
    expect(toHex(packed)).toBe(GOLDEN_HEX);
  });

  it("unpacks the cross-protocol golden hex vector accurately", () => {
    const decoded = unpackAudioFrame(fromHex(GOLDEN_HEX));
    expect(decoded.seqId).toBe(0x01020304);
    expect(decoded.timestampMs).toBe(1729592874470n);
    expect(decoded.codec).toBe(AUDIO_CODEC_PCM_16KHZ);
    expect(decoded.flags).toBe(0x03);
    expect(decoded.reserved).toBe(0);
    expect(decoded.isSpeech).toBe(true);
    expect(decoded.endOfTurn).toBe(true);
    expect(Array.from(decoded.audioPayload)).toEqual([0x11, 0x22, 0x33, 0x44]);
  });

  it("round-trips a 100ms 3200-byte silence frame", () => {
    const payload = new Uint8Array(3200);
    const packed = packAudioFrame({
      seqId: 42,
      timestampMs: 1764325200123n,
      codec: AUDIO_CODEC_OPUS,
      isSpeech: false,
      endOfTurn: false,
      audioPayload: payload,
    });

    const decoded = unpackAudioFrame(packed);
    expect(decoded.seqId).toBe(42);
    expect(decoded.timestampMs).toBe(1764325200123n);
    expect(decoded.codec).toBe(AUDIO_CODEC_OPUS);
    expect(decoded.isSpeech).toBe(false);
    expect(decoded.endOfTurn).toBe(false);
    expect(decoded.audioPayload.byteLength).toBe(3200);
  });

  it("throws on truncated frames or out-of-range fields", () => {
    expect(() => unpackAudioFrame(new Uint8Array(15))).toThrow(/at least 16 bytes/i);
    expect(() =>
      packAudioFrame({
        seqId: -1,
        timestampMs: 0,
        audioPayload: new Uint8Array(0),
      })
    ).toThrow(/seqId/);
  });

  it("packs and unpacks AUDIO_FLAG_BACKFILL matching Python golden vector", () => {
    const backfillHex = "0000000700000192b3c4d5e601050000aabb";
    const packed = packAudioFrame({
      seqId: 7,
      timestampMs: 1729592874470,
      codec: AUDIO_CODEC_PCM_16KHZ,
      isSpeech: true,
      endOfTurn: false,
      isBackfill: true,
      audioPayload: new Uint8Array([0xaa, 0xbb]),
    });
    expect(toHex(packed)).toBe(backfillHex);

    const decoded = unpackAudioFrame(fromHex(backfillHex));
    expect(decoded.isSpeech).toBe(true);
    expect(decoded.endOfTurn).toBe(false);
    expect(decoded.isBackfill).toBe(true);
  });
});
