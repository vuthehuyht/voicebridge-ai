"""Unit tests for the 16-byte big-endian binary audio frame protocol (>IQBBH)."""

import pytest

from app.schemas.ws_protocol import (
    CODEC_OPUS,
    CODEC_PCM_16KHZ,
    FLAG_BACKFILL,
    FLAG_END_OF_TURN,
    FLAG_VAD_SPEECH,
    HEADER_SIZE_BYTES,
    SUPPORTED_CODECS,
    BinaryAudioFrame,
)

# Canonical cross-protocol golden vector shared with apps/web/src/lib/audio-protocol.test.ts
GOLDEN_HEX = "0102030400000192b3c4d5e60103000011223344"


def test_pack_matches_cross_protocol_golden_vector() -> None:
    frame = BinaryAudioFrame(
        seq_id=0x01020304,
        timestamp_ms=1729592874470,  # 0x00000192b3c4d5e6
        codec=CODEC_PCM_16KHZ,
        flags=FLAG_VAD_SPEECH | FLAG_END_OF_TURN,
        reserved=0,
        audio_payload=bytes([0x11, 0x22, 0x33, 0x44]),
    )
    packed = frame.to_bytes()
    assert len(packed) == HEADER_SIZE_BYTES + 4
    assert packed.hex() == GOLDEN_HEX


def test_unpack_cross_protocol_golden_vector() -> None:
    frame = BinaryAudioFrame.from_bytes(bytes.fromhex(GOLDEN_HEX))
    assert frame.seq_id == 0x01020304
    assert frame.timestamp_ms == 1729592874470
    assert frame.codec == CODEC_PCM_16KHZ
    assert frame.flags == 0x03
    assert frame.reserved == 0
    assert frame.is_speech is True
    assert frame.end_of_turn is True
    assert frame.audio_payload == bytes([0x11, 0x22, 0x33, 0x44])


def test_roundtrip_silence_frame_and_flags() -> None:
    payload = b"\x00" * 3200  # 100ms PCM 16kHz 16-bit mono
    frame = BinaryAudioFrame(
        seq_id=1,
        timestamp_ms=1764325200123,
        codec=CODEC_OPUS,
        flags=0,
        audio_payload=payload,
    )
    decoded = BinaryAudioFrame.from_bytes(frame.to_bytes())
    assert decoded == frame
    assert decoded.is_speech is False
    assert decoded.end_of_turn is False


def test_from_bytes_rejects_short_frames() -> None:
    with pytest.raises(ValueError, match="at least 16 bytes"):
        BinaryAudioFrame.from_bytes(b"\x00" * 15)


def test_field_range_validation() -> None:
    with pytest.raises(ValueError, match="seq_id"):
        BinaryAudioFrame(seq_id=-1, timestamp_ms=0, codec=1, flags=0, audio_payload=b"")
    with pytest.raises(ValueError, match="timestamp_ms"):
        BinaryAudioFrame(seq_id=1, timestamp_ms=-5, codec=1, flags=0, audio_payload=b"")
    with pytest.raises(ValueError, match="codec"):
        BinaryAudioFrame(seq_id=1, timestamp_ms=0, codec=256, flags=0, audio_payload=b"")


def test_supported_codecs_accepts_pcm_only_until_opus_decoding_is_added() -> None:
    assert CODEC_PCM_16KHZ in SUPPORTED_CODECS
    assert CODEC_OPUS not in SUPPORTED_CODECS


def test_backfill_flag_golden_vector_roundtrip() -> None:
    # Bit 0 (VAD) | Bit 2 (BACKFILL) = 0x05
    backfill_hex = "0000000700000192b3c4d5e601050000aabb"
    frame = BinaryAudioFrame(
        seq_id=7,
        timestamp_ms=1729592874470,
        codec=CODEC_PCM_16KHZ,
        flags=FLAG_VAD_SPEECH | FLAG_BACKFILL,
        reserved=0,
        audio_payload=bytes([0xAA, 0xBB]),
    )
    assert frame.to_bytes().hex() == backfill_hex
    decoded = BinaryAudioFrame.from_bytes(bytes.fromhex(backfill_hex))
    assert decoded.is_speech is True
    assert decoded.end_of_turn is False
    assert decoded.is_backfill is True
