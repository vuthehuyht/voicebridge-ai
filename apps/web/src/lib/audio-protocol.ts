/**
 * Binary WebSocket audio frame protocol (16-byte big-endian header `>IQBBH`).
 *
 * Byte layout (big-endian, matching `apps/backend/app/schemas/ws_protocol.py`):
 * - Bytes 0..3:  seq_id       (uint32)
 * - Bytes 4..11: timestamp_ms (uint64)
 * - Byte  12:    codec        (uint8: 0x01 = PCM 16kHz, 0x02 = Opus)
 * - Byte  13:    flags        (uint8: bit 0 = VAD speech, bit 1 = End of turn)
 * - Bytes 14..15: reserved    (uint16)
 * - Bytes 16..N: audioPayload (raw PCM / Opus bytes)
 */

export const AUDIO_HEADER_SIZE_BYTES = 16;

export const AUDIO_CODEC_PCM_16KHZ = 0x01;
export const AUDIO_CODEC_OPUS = 0x02;

export const AUDIO_FLAG_VAD_SPEECH = 0b01;
export const AUDIO_FLAG_END_OF_TURN = 0b10;
export const AUDIO_FLAG_BACKFILL = 0b100;

const MAX_UINT32 = 0xffffffff;
const MAX_UINT8 = 0xff;
const MAX_UINT16 = 0xffff;

export interface BinaryAudioFrameInput {
  seqId: number;
  timestampMs: number | bigint;
  codec?: number;
  isSpeech?: boolean;
  endOfTurn?: boolean;
  isBackfill?: boolean;
  flags?: number;
  reserved?: number;
  audioPayload: Uint8Array;
}

export interface DecodedBinaryAudioFrame {
  seqId: number;
  timestampMs: bigint;
  codec: number;
  flags: number;
  reserved: number;
  isSpeech: boolean;
  endOfTurn: boolean;
  isBackfill: boolean;
  audioPayload: Uint8Array;
}

export function buildAudioFlags(
  isSpeech: boolean,
  endOfTurn = false,
  isBackfill = false
): number {
  return (
    (isSpeech ? AUDIO_FLAG_VAD_SPEECH : 0) |
    (endOfTurn ? AUDIO_FLAG_END_OF_TURN : 0) |
    (isBackfill ? AUDIO_FLAG_BACKFILL : 0)
  );
}

/**
 * Pack a single audio frame into a 16-byte big-endian header + raw audio payload.
 */
export function packAudioFrame(input: BinaryAudioFrameInput): Uint8Array<ArrayBuffer> {
  const {
    seqId,
    timestampMs,
    codec = AUDIO_CODEC_PCM_16KHZ,
    isSpeech = false,
    endOfTurn = false,
    isBackfill = false,
    flags = buildAudioFlags(isSpeech, endOfTurn, isBackfill),
    reserved = 0,
    audioPayload,
  } = input;

  if (!Number.isInteger(seqId) || seqId < 0 || seqId > MAX_UINT32) {
    throw new RangeError(`seqId must be a uint32 integer, got ${seqId}`);
  }
  const tsBigInt = typeof timestampMs === "bigint" ? timestampMs : BigInt(Math.trunc(timestampMs));
  if (tsBigInt < 0n) {
    throw new RangeError(`timestampMs must be non-negative, got ${tsBigInt.toString()}`);
  }
  if (!Number.isInteger(codec) || codec < 0 || codec > MAX_UINT8) {
    throw new RangeError(`codec must be a uint8 integer, got ${codec}`);
  }
  if (!Number.isInteger(flags) || flags < 0 || flags > MAX_UINT8) {
    throw new RangeError(`flags must be a uint8 integer, got ${flags}`);
  }
  if (!Number.isInteger(reserved) || reserved < 0 || reserved > MAX_UINT16) {
    throw new RangeError(`reserved must be a uint16 integer, got ${reserved}`);
  }

  const buffer = new ArrayBuffer(AUDIO_HEADER_SIZE_BYTES + audioPayload.byteLength);
  const view = new DataView(buffer);
  view.setUint32(0, seqId, false);
  view.setBigUint64(4, tsBigInt, false);
  view.setUint8(12, codec);
  view.setUint8(13, flags);
  view.setUint16(14, reserved, false);

  const output = new Uint8Array(buffer);
  output.set(audioPayload, AUDIO_HEADER_SIZE_BYTES);
  return output;
}

/**
 * Unpack a 16-byte big-endian binary audio frame received from or prepared for WebSocket.
 */
export function unpackAudioFrame(raw: Uint8Array | ArrayBuffer): DecodedBinaryAudioFrame {
  const bytes = raw instanceof Uint8Array ? raw : new Uint8Array(raw);
  if (bytes.byteLength < AUDIO_HEADER_SIZE_BYTES) {
    throw new RangeError(
      `Binary audio frame must be at least ${AUDIO_HEADER_SIZE_BYTES} bytes, got ${bytes.byteLength}`
    );
  }
  const view = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
  const seqId = view.getUint32(0, false);
  const timestampMs = view.getBigUint64(4, false);
  const codec = view.getUint8(12);
  const flags = view.getUint8(13);
  const reserved = view.getUint16(14, false);

  return {
    seqId,
    timestampMs,
    codec,
    flags,
    reserved,
    isSpeech: Boolean(flags & AUDIO_FLAG_VAD_SPEECH),
    endOfTurn: Boolean(flags & AUDIO_FLAG_END_OF_TURN),
    isBackfill: Boolean(flags & AUDIO_FLAG_BACKFILL),
    audioPayload: bytes.slice(AUDIO_HEADER_SIZE_BYTES),
  };
}
