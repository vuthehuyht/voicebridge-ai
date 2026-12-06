"""S3 Transcript Archive writer and reader (EP08-S2 / EP08-S1)."""

from __future__ import annotations

import json
from collections.abc import Sequence
from dataclasses import dataclass

from app.core.exceptions import TranscriptArchiveMissingException
from app.integrations.s3 import S3Client
from app.services.transcript_formats import (
    TranscriptMeta,
    build_master,
    render_csv,
    render_md,
    render_srt,
    render_txt,
    render_vtt,
)
from app.services.transcript_log import TranscriptRecord


def transcript_export_key(room_id: str, fmt: str, lang: str | None = None) -> str:
    """Return the deterministic S3 key (or prefix) for a room transcript artifact."""
    if fmt == "master":
        return f"transcripts/{room_id}/master.json"
    if fmt in ("txt", "md", "csv"):
        return f"transcripts/{room_id}/transcript.{fmt}"
    if fmt in ("srt", "vtt"):
        if lang:
            return f"transcripts/{room_id}/{fmt}/{lang}.{fmt}"
        return f"transcripts/{room_id}/{fmt}/"
    raise ValueError(f"Unsupported transcript export format: {fmt}")


@dataclass(frozen=True)
class ArchiveKeys:
    """S3 keys/prefixes persisted on `room_transcripts` once export completes."""

    master: str
    txt: str
    srt_prefix: str
    vtt_prefix: str
    csv: str


class TranscriptArchive:
    """Reads and writes permanent multi-format transcript packages on S3."""

    def __init__(self, s3_client: S3Client) -> None:
        self._s3 = s3_client

    async def write(
        self,
        meta: TranscriptMeta,
        records: Sequence[TranscriptRecord],
    ) -> ArchiveKeys:
        """Render and upload all transcript formats; upload `master.json` last."""
        txt_key = transcript_export_key(meta.room_id, "txt")
        md_key = transcript_export_key(meta.room_id, "md")
        csv_key = transcript_export_key(meta.room_id, "csv")
        srt_prefix = transcript_export_key(meta.room_id, "srt")
        vtt_prefix = transcript_export_key(meta.room_id, "vtt")
        master_key = transcript_export_key(meta.room_id, "master")

        await self._s3.upload_bytes(
            txt_key,
            render_txt(meta, records).encode("utf-8"),
            content_type="text/plain; charset=utf-8",
        )
        await self._s3.upload_bytes(
            md_key,
            render_md(meta, records).encode("utf-8"),
            content_type="text/markdown; charset=utf-8",
        )
        await self._s3.upload_bytes(
            csv_key,
            render_csv(meta, records),
            content_type="text/csv; charset=utf-8",
        )

        languages = list(dict.fromkeys([meta.source_lang, *meta.target_langs]))
        for lang in languages:
            await self._s3.upload_bytes(
                transcript_export_key(meta.room_id, "srt", lang),
                render_srt(records, lang).encode("utf-8"),
                content_type="application/x-subrip",
            )
            await self._s3.upload_bytes(
                transcript_export_key(meta.room_id, "vtt", lang),
                render_vtt(records, lang).encode("utf-8"),
                content_type="text/vtt; charset=utf-8",
            )

        # Upload master.json last so `s3_key_master` implies all sibling artifacts exist.
        master_bytes = json.dumps(build_master(meta, records), ensure_ascii=False).encode("utf-8")
        await self._s3.upload_bytes(
            master_key,
            master_bytes,
            content_type="application/json",
        )
        return ArchiveKeys(
            master=master_key,
            txt=txt_key,
            srt_prefix=srt_prefix,
            vtt_prefix=vtt_prefix,
            csv=csv_key,
        )

    async def read_segments(
        self,
        master_key: str,
        *,
        room_id: str,
        lang: str,
        after_seq: int,
        limit: int,
    ) -> list[dict[str, object]]:
        """Download `master.json` from S3 and return segments matching Redis shape."""
        raw = await self._s3.download_bytes(master_key)
        if raw is None:
            raise TranscriptArchiveMissingException()
        if limit <= 0:
            return []

        try:
            data = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise TranscriptArchiveMissingException(
                "Transcript archive is unreadable or corrupted"
            ) from exc
        if not isinstance(data, dict):
            raise TranscriptArchiveMissingException()

        source_lang = str(data.get("sourceLang") or "")
        raw_segments = data.get("segments")
        if raw_segments is None:
            raw_segments = []
        if not isinstance(raw_segments, list):
            raise TranscriptArchiveMissingException(
                "Transcript archive is unreadable or corrupted"
            )

        matched: list[TranscriptRecord] = []
        for item in raw_segments:
            if not isinstance(item, dict):
                continue
            record = TranscriptRecord.from_dict(item, default_source_lang=source_lang)
            if record is None or record.seq_start <= after_seq:
                continue
            matched.append(record)
            if len(matched) >= limit:
                break

        return [rec.to_segment(room_id, lang, replay=False) for rec in matched]
