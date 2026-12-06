"""Verify Redis Cluster hash-tag alignment for multi-key room and wallet operations."""

import binascii
import re

from app.services.listener_presence import listener_meta_key, listeners_key, tts_count_key
from app.services.room_service import RoomService
from app.services.transcript_log import legacy_live_transcripts_key, transcript_log_key
from app.services.tts_pipeline import RealtimeTtsPipeline
from app.services.wallet_service import (
    wallet_active_rooms_key,
    wallet_redis_key,
    wallet_seed_floor_key,
)
from app.ws.audio_ingest import (
    audio_buffer_stream_key,
    ingest_owner_lock_key,
    ingest_state_hash_key,
    room_config_hash_key,
)

_HASH_TAG_RE = re.compile(r"\{([^}]+)\}")


def _redis_cluster_slot(key: str) -> int:
    """Compute the Redis Cluster CRC16-XMODEM hash slot (0..16383) for a key."""
    match = _HASH_TAG_RE.search(key)
    subject = match.group(1) if match and match.group(1) else key
    return binascii.crc_hqx(subject.encode("utf-8"), 0) % 16384


def test_all_room_keys_share_one_hash_slot() -> None:
    """Every key belonging to a single room must hash to the same Cluster slot."""
    room_id = "rm-cluster-slot-check-01"
    keys = [
        listeners_key(room_id),
        listener_meta_key(room_id),
        tts_count_key(room_id),
        transcript_log_key(room_id),
        legacy_live_transcripts_key(room_id),
        RoomService._active_langs_key(room_id),
        RoomService._room_state_key(room_id),
        RealtimeTtsPipeline._tts_count_key(room_id),
        RealtimeTtsPipeline._room_state_key(room_id),
        audio_buffer_stream_key(room_id),
        ingest_state_hash_key(room_id),
        ingest_owner_lock_key(room_id),
        room_config_hash_key(room_id),
    ]
    slots = {_redis_cluster_slot(k) for k in keys}
    assert len(slots) == 1
    assert all(f"{{{room_id}}}" in k for k in keys)


def test_all_wallet_keys_share_one_hash_slot() -> None:
    """Every key belonging to a host's live wallet must hash to the same Cluster slot."""
    host_id = "usr-cluster-slot-check-01"
    keys = [
        wallet_redis_key(host_id),
        wallet_seed_floor_key(host_id),
        wallet_active_rooms_key(host_id),
    ]
    slots = {_redis_cluster_slot(k) for k in keys}
    assert len(slots) == 1
    assert all(f"{{{host_id}}}" in k for k in keys)
