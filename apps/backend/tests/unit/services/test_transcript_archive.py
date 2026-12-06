"""Unit tests for TranscriptArchive (app.services.transcript_archive)."""

from __future__ import annotations

from datetime import UTC, datetime

import fakeredis.aioredis
import pytest

from app.core.exceptions import TranscriptArchiveMissingException
from app.integrations.s3 import MockS3Client
from app.services.transcript_archive import TranscriptArchive, transcript_export_key
from app.services.transcript_formats import TranscriptMeta
from app.services.transcript_log import TranscriptLog, TranscriptRecord


def _meta() -> TranscriptMeta:
    return TranscriptMeta(
        room_id="rm-arch-1",
        title="Archive Test",
        source_lang="en-US",
        target_langs=["vi-VN"],
        started_at=datetime(2026, 12, 7, 9, 0, 0, tzinfo=UTC),
        ended_at=datetime(2026, 12, 7, 9, 10, 0, tzinfo=UTC),
    )


def _records() -> list[TranscriptRecord]:
    return [
        TranscriptRecord(
            segment_id="seg-0",
            seq_start=0,
            seq_end=1,
            ts=1733562000000,
            start_time_ms=0,
            end_time_ms=2000,
            source_lang="en-US",
            source_text="Hello",
            translations={"vi-VN": "Xin chào"},
        ),
        TranscriptRecord(
            segment_id="seg-1",
            seq_start=2,
            seq_end=3,
            ts=1733562003000,
            start_time_ms=3000,
            end_time_ms=5000,
            source_lang="en-US",
            source_text="World",
            translations={"vi-VN": "Thế giới"},
        ),
    ]


async def test_write_uploads_every_file_with_fixed_keys() -> None:
    s3 = MockS3Client()
    archive = TranscriptArchive(s3)
    keys = await archive.write(_meta(), _records())

    assert keys.master == "transcripts/rm-arch-1/master.json"
    assert keys.txt == "transcripts/rm-arch-1/transcript.txt"
    assert keys.srt_prefix == "transcripts/rm-arch-1/srt/"
    assert keys.vtt_prefix == "transcripts/rm-arch-1/vtt/"
    assert keys.csv == "transcripts/rm-arch-1/transcript.csv"

    expected_keys = {
        "transcripts/rm-arch-1/master.json",
        "transcripts/rm-arch-1/transcript.txt",
        "transcripts/rm-arch-1/transcript.md",
        "transcripts/rm-arch-1/transcript.csv",
        "transcripts/rm-arch-1/srt/en-US.srt",
        "transcripts/rm-arch-1/srt/vi-VN.srt",
        "transcripts/rm-arch-1/vtt/en-US.vtt",
        "transcripts/rm-arch-1/vtt/vi-VN.vtt",
    }
    assert expected_keys.issubset(set(s3.storage))
    assert list(s3.storage)[-1] == keys.master
    assert s3.content_types[keys.master] == "application/json"
    assert s3.content_types[transcript_export_key("rm-arch-1", "srt", "vi-VN")] == (
        "application/x-subrip"
    )
    assert s3.content_types[transcript_export_key("rm-arch-1", "vtt", "en-US")] == (
        "text/vtt; charset=utf-8"
    )


async def test_write_twice_overwrites_the_same_keys() -> None:
    s3 = MockS3Client()
    archive = TranscriptArchive(s3)
    await archive.write(_meta(), _records())
    count_first = len(s3.storage)
    await archive.write(_meta(), _records())
    assert len(s3.storage) == count_first


async def test_read_segments_matches_redis_shape() -> None:
    s3 = MockS3Client()
    archive = TranscriptArchive(s3)
    records = _records()
    keys = await archive.write(_meta(), records)

    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    log = TranscriptLog(redis_client=redis)
    for rec in records:
        await log.upsert("rm-arch-1", rec)

    expected = await log.list_segments("rm-arch-1", lang="vi-VN", after_seq=0, limit=1)
    actual = await archive.read_segments(
        keys.master, room_id="rm-arch-1", lang="vi-VN", after_seq=0, limit=1
    )
    assert actual == expected
    await redis.aclose()


async def test_read_segments_missing_master_raises() -> None:
    archive = TranscriptArchive(MockS3Client())
    with pytest.raises(TranscriptArchiveMissingException):
        await archive.read_segments(
            "transcripts/missing/master.json",
            room_id="missing",
            lang="vi-VN",
            after_seq=-1,
            limit=10,
        )


async def test_read_segments_corrupted_master_raises() -> None:
    s3 = MockS3Client()
    archive = TranscriptArchive(s3)
    await s3.upload_bytes("transcripts/bad/master.json", b"{not-valid-json", "application/json")
    with pytest.raises(TranscriptArchiveMissingException):
        await archive.read_segments(
            "transcripts/bad/master.json",
            room_id="bad",
            lang="vi-VN",
            after_seq=-1,
            limit=10,
        )

    await s3.upload_bytes(
        "transcripts/bad-segs/master.json",
        b'{"sourceLang":"en-US","segments":123}',
        "application/json",
    )
    with pytest.raises(TranscriptArchiveMissingException):
        await archive.read_segments(
            "transcripts/bad-segs/master.json",
            room_id="bad-segs",
            lang="vi-VN",
            after_seq=-1,
            limit=10,
        )
