"""Binary WebSocket audio frame protocol (16-byte big-endian header `>IQBBH`).

Shared wire format between the browser AudioWorklet client and FastAPI WebSocket ingest
endpoint (FR-301 / FR-302).
"""

import struct
from dataclasses import dataclass

# Big-endian 16-byte header (>IQBBH):
# seq_id (uint32: 4B), timestamp_ms (uint64: 8B), codec (uint8: 1B),
# flags (uint8: 1B), reserved (uint16: 2B)
HEADER_FORMAT = ">IQBBH"
HEADER_SIZE_BYTES = 16

CODEC_PCM_16KHZ = 0x01
CODEC_OPUS = 0x02
# STT (amazon-transcribe) and per-second audio billing assume 16kHz PCM (32,000 B/s);
# Opus frames must be rejected until a server-side decoder is implemented.
SUPPORTED_CODECS = frozenset({CODEC_PCM_16KHZ})

FLAG_VAD_SPEECH = 0b01
FLAG_END_OF_TURN = 0b10
FLAG_BACKFILL = 0b100

MAX_UINT32 = 0xFFFFFFFF
MAX_UINT64 = 0xFFFFFFFFFFFFFFFF
MAX_UINT8 = 0xFF
MAX_UINT16 = 0xFFFF


@dataclass(frozen=True, slots=True)
class BinaryAudioFrame:
    """Single audio frame decoded from or encoded for WebSocket binary transport."""

    seq_id: int
    timestamp_ms: int
    codec: int
    flags: int
    audio_payload: bytes
    reserved: int = 0

    def __post_init__(self) -> None:
        if not (0 <= self.seq_id <= MAX_UINT32):
            raise ValueError(f"seq_id must be a uint32 (0..{MAX_UINT32}), got {self.seq_id}")
        if not (0 <= self.timestamp_ms <= MAX_UINT64):
            raise ValueError(f"timestamp_ms must be a uint64, got {self.timestamp_ms}")
        if not (0 <= self.codec <= MAX_UINT8):
            raise ValueError(f"codec must be a uint8, got {self.codec}")
        if not (0 <= self.flags <= MAX_UINT8):
            raise ValueError(f"flags must be a uint8, got {self.flags}")
        if not (0 <= self.reserved <= MAX_UINT16):
            raise ValueError(f"reserved must be a uint16, got {self.reserved}")

    @property
    def is_speech(self) -> bool:
        """True when client VAD flagged this frame as active speech (bit 0)."""
        return bool(self.flags & FLAG_VAD_SPEECH)

    @property
    def end_of_turn(self) -> bool:
        """True when client marked end-of-utterance on this frame (bit 1)."""
        return bool(self.flags & FLAG_END_OF_TURN)

    @property
    def is_backfill(self) -> bool:
        """True when this frame is replayed offline backlog audio (bit 2)."""
        return bool(self.flags & FLAG_BACKFILL)

    def to_bytes(self) -> bytes:
        """Pack header and raw audio payload into big-endian wire bytes."""
        header = struct.pack(
            HEADER_FORMAT,
            self.seq_id,
            self.timestamp_ms,
            self.codec,
            self.flags,
            self.reserved,
        )
        return header + self.audio_payload

    @classmethod
    def from_bytes(cls, raw: bytes) -> "BinaryAudioFrame":
        """Unpack big-endian wire bytes into a validated BinaryAudioFrame."""
        if len(raw) < HEADER_SIZE_BYTES:
            raise ValueError(
                f"Binary audio frame must be at least {HEADER_SIZE_BYTES} bytes, got {len(raw)}"
            )
        seq_id, timestamp_ms, codec, flags, reserved = struct.unpack(
            HEADER_FORMAT, raw[:HEADER_SIZE_BYTES]
        )
        return cls(
            seq_id=seq_id,
            timestamp_ms=timestamp_ms,
            codec=codec,
            flags=flags,
            reserved=reserved,
            audio_payload=raw[HEADER_SIZE_BYTES:],
        )
