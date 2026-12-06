"""On-demand AI Meeting Summary service (EP08-S3, FR-407).

Follows a 3-phase flow so no database lock is held during external AI/S3 calls:
1. Claim (short tx): verify ownership/plan/balance and mark `summary_status = PROCESSING`.
2. Generate (no DB lock): read `master.json` from S3, invoke Bedrock Converse once,
   translate into target languages in parallel (`asyncio.gather`), and upload JSON to S3.
3. Settle (short tx): re-lock transcript & wallet, deduct Credits atomically guarded by
   the partial unique `credit_ledger` index, mark `READY`, and mirror delta to Redis.
"""

from __future__ import annotations

import asyncio
import json
import logging
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Any
from uuid import uuid4

import redis.asyncio as aioredis
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import (
    InsufficientWalletBalanceException,
    RoomAccessForbiddenException,
    RoomNotFoundException,
    SummaryGenerationFailedException,
    SummaryInProgressException,
    SummaryLanguageNotAvailableException,
    SummaryNotFoundException,
    SummaryTranscriptEmptyException,
    TranscriptArchiveMissingException,
    TranscriptDeletedException,
    TranscriptDownloadNotAllowedException,
    WalletNotFoundException,
)
from app.integrations.bedrock import (
    GeneratedSummary,
    SummaryModelClient,
    SummaryModelError,
    get_bedrock_client,
)
from app.integrations.s3 import S3Client, get_s3_client
from app.integrations.translate import TranslateClient, get_translate_client
from app.models.plan import CreditLedger
from app.models.user import User
from app.repositories.plan_repository import PlanRepository
from app.repositories.room_repository import RoomRepository
from app.repositories.wallet_repository import WalletRepository
from app.services.entitlement_guard import EntitlementGuard
from app.services.room_service import require_ready_transcript, summary_status_for
from app.services.transcript_formats import format_clock
from app.services.wallet_service import WalletService
from app.utils.credits import ZERO_CREDITS, ledger_bucket_breakdown
from app.utils.time import ensure_utc

logger = logging.getLogger(__name__)

AI_SUMMARY_PRICE_CREDITS: dict[str, Decimal] = {
    "SOURCE_ONLY": Decimal("15.00"),
    "MULTILINGUAL": Decimal("25.00"),
}
SUMMARY_STALE_AFTER = timedelta(minutes=3)
MAX_PROMPT_CHARS = 150_000

_HAIKU_INPUT_USD_PER_TOKEN = Decimal("0.000001")
_HAIKU_OUTPUT_USD_PER_TOKEN = Decimal("0.000005")
_FOUR_DP = Decimal("0.0001")


def build_transcript_prompt(
    master: dict[str, object],
    *,
    max_chars: int = MAX_PROMPT_CHARS,
) -> str:
    """Format master.json segments as `[mm:ss] sourceText` lines, truncated on a line boundary."""
    raw_segments = master.get("segments")
    if not isinstance(raw_segments, list):
        return ""
    lines: list[str] = []
    total_chars = 0
    for seg in raw_segments:
        if not isinstance(seg, dict):
            continue
        text = str(seg.get("sourceText") or "").strip()
        if not text:
            continue
        raw_ms = seg.get("startTimeMs")
        start_ms = (
            int(raw_ms)
            if isinstance(raw_ms, (int, float)) and not isinstance(raw_ms, bool)
            else 0
        )
        line = f"[{format_clock(start_ms)}] {text}"
        sep = 1 if lines else 0
        if total_chars + sep + len(line) > max_chars:
            break
        lines.append(line)
        total_chars += sep + len(line)
    return "\n".join(lines)


def summary_storage_key(room_id: str, generation_id: str) -> str:
    """Build the S3 object key inside the room's transcript prefix."""
    return f"transcripts/{room_id}/summary/{generation_id}.json"


def _compute_cost_usd(generated: GeneratedSummary) -> Decimal:
    raw = (
        Decimal(generated.input_tokens) * _HAIKU_INPUT_USD_PER_TOKEN
        + Decimal(generated.output_tokens) * _HAIKU_OUTPUT_USD_PER_TOKEN
    )
    return raw.quantize(_FOUR_DP, rounding=ROUND_HALF_UP)


@dataclass(frozen=True, slots=True)
class SummaryResult:
    """Return value for `AiSummaryService.generate`."""

    document: dict[str, object]
    cached: bool


@dataclass(frozen=True, slots=True)
class _ClaimOutcome:
    cached_s3_key: str | None
    started_at: datetime
    room_code: str | None
    room_title: str
    source_lang: str
    languages: list[str]
    master_key: str
    price: Decimal


@dataclass(frozen=True, slots=True)
class _GeneratedArtifact:
    s3_key: str
    document: dict[str, object]
    cost_usd: Decimal


class AiSummaryService:
    """Orchestrates on-demand AI meeting summary generation and cached reads."""

    def __init__(
        self,
        *,
        session: AsyncSession,
        entitlement_guard: EntitlementGuard,
        redis_client: aioredis.Redis | None,
        s3: S3Client | None = None,
        model: SummaryModelClient | None = None,
        translator: TranslateClient | None = None,
    ) -> None:
        self.session = session
        self.room_repo = RoomRepository(session=session)
        self.wallet_repo = WalletRepository(session=session)
        self.plan_repo = PlanRepository(session=session)
        self.entitlement_guard = entitlement_guard
        self.redis = redis_client
        self.s3 = s3 or get_s3_client()
        self.model = model or get_bedrock_client()
        self.translator = translator or get_translate_client()

    async def generate(
        self,
        host: User,
        room_id: str,
        *,
        now: datetime | None = None,
    ) -> SummaryResult:
        """Generate an AI summary (charged once) or return the cached READY summary for free."""
        current_time = ensure_utc(now) if now is not None else datetime.now(UTC)
        claim = await self._claim(host, room_id, now=current_time)
        if claim.cached_s3_key is not None:
            cached_doc = await self._read_stored_document(claim.cached_s3_key)
            if cached_doc is None:
                raise SummaryNotFoundException()
            return SummaryResult(document=cached_doc, cached=True)

        artifact = await self._generate_document(room_id, claim, now=current_time)
        settle_time = ensure_utc(now) if now is not None else datetime.now(UTC)
        return await self._settle(host, room_id, claim, artifact, now=settle_time)

    async def read(
        self,
        room_id: str,
        *,
        host_id: str | None,
        listener_room_id: str | None,
        lang: str | None,
        now: datetime | None = None,
    ) -> dict[str, object]:
        """Read an already-generated AI summary (never triggers Bedrock or charges Credits)."""
        room = await self.room_repo.get_by_id(room_id)
        if room is None:
            raise RoomNotFoundException(f"Room '{room_id}' not found")
        if host_id is not None:
            if room.host_id != host_id:
                raise RoomAccessForbiddenException()
        elif listener_room_id != room.id:
            raise RoomAccessForbiddenException()
        elif not room.allow_listener_download:
            raise TranscriptDownloadNotAllowedException()

        current_time = ensure_utc(now) if now is not None else datetime.now(UTC)
        latest = room.transcripts[-1] if room.transcripts else None
        if summary_status_for(latest, now=current_time) != "READY" or latest is None:
            raise SummaryNotFoundException()
        if not latest.summary_s3_key:
            raise SummaryNotFoundException()

        doc = await self._read_stored_document(latest.summary_s3_key)
        if doc is None:
            raise SummaryNotFoundException()

        if lang:
            cleaned = lang.strip()
            summaries = doc.get("summariesByLang")
            if not isinstance(summaries, dict) or cleaned not in summaries:
                raise SummaryLanguageNotAvailableException()
            return {**doc, "summariesByLang": {cleaned: summaries[cleaned]}}
        return doc

    async def _claim(self, host: User, room_id: str, *, now: datetime) -> _ClaimOutcome:
        room = await self.room_repo.get_by_id_for_update(room_id)
        if room is None:
            raise RoomNotFoundException(f"Room '{room_id}' not found")
        if room.host_id != host.id:
            raise RoomAccessForbiddenException()

        latest = require_ready_transcript(room, now)
        locked = await self.room_repo.lock_transcript_for_update(room_id)
        transcript = locked or latest

        if summary_status_for(transcript, now=now) == "READY" and transcript.summary_s3_key:
            cached_key = transcript.summary_s3_key
            await self.session.rollback()
            return _ClaimOutcome(
                cached_s3_key=cached_key,
                started_at=now,
                room_code=None,
                room_title="",
                source_lang="",
                languages=[],
                master_key="",
                price=ZERO_CREDITS,
            )

        if (
            transcript.summary_status == "PROCESSING"
            and transcript.summary_started_at is not None
            and ensure_utc(transcript.summary_started_at) > now - SUMMARY_STALE_AFTER
        ):
            raise SummaryInProgressException()

        resolved = await self.entitlement_guard.require_ai_summary(host.id)
        level = resolved.entitlements.ai_summary_level
        price = AI_SUMMARY_PRICE_CREDITS[level]
        languages = (
            list(dict.fromkeys([room.source_language, *(room.target_languages or [])]))
            if level == "MULTILINGUAL"
            else [room.source_language]
        )

        wallet = await self.wallet_repo.get_by_host_id(host.id)
        if wallet is None:
            raise WalletNotFoundException()
        if wallet.total_credits < price:
            raise InsufficientWalletBalanceException(
                f"Insufficient credits: current balance is {wallet.total_credits} Cr, "
                f"required {price} Cr"
            )

        await self.room_repo.claim_summary(transcript, now=now)
        await self.session.commit()
        return _ClaimOutcome(
            cached_s3_key=None,
            started_at=now,
            room_code=room.room_code,
            room_title=room.title,
            source_lang=room.source_language,
            languages=languages,
            master_key=transcript.s3_key_master or "",
            price=price,
        )

    async def _generate_document(
        self,
        room_id: str,
        claim: _ClaimOutcome,
        *,
        now: datetime,
    ) -> _GeneratedArtifact:
        uploaded_key: str | None = None
        try:
            raw_master = await self.s3.download_bytes(claim.master_key)
            if raw_master is None:
                raise TranscriptArchiveMissingException()
            master = json.loads(raw_master.decode("utf-8"))
            prompt = build_transcript_prompt(master)
            if not prompt.strip():
                raise SummaryTranscriptEmptyException()

            generated = await self.model.summarize(
                transcript=prompt,
                language=claim.source_lang,
                title=claim.room_title,
            )
            summaries_by_lang = await self._build_summaries_by_lang(
                generated,
                source_lang=claim.source_lang,
                languages=claim.languages,
            )
            document: dict[str, object] = {
                "roomId": room_id,
                "generatedAt": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
                "modelId": generated.model_id,
                "creditsCharged": f"{claim.price:.2f}",
                "summariesByLang": summaries_by_lang,
            }
            uploaded_key = summary_storage_key(room_id, uuid4().hex)
            await self.s3.upload_bytes(
                uploaded_key,
                json.dumps(document, ensure_ascii=False).encode("utf-8"),
                content_type="application/json",
            )
            return _GeneratedArtifact(
                s3_key=uploaded_key,
                document=document,
                cost_usd=_compute_cost_usd(generated),
            )
        except SummaryTranscriptEmptyException:
            await self._reset_transcript_status(
                room_id, expected_started_at=claim.started_at, status="NONE"
            )
            raise
        except TranscriptArchiveMissingException:
            await self._reset_transcript_status(
                room_id, expected_started_at=claim.started_at, status="FAILED"
            )
            raise
        except (SummaryModelError, Exception) as exc:
            logger.warning("AI summary generation failed for room %s: %s", room_id, exc)
            if uploaded_key is not None:
                await self._delete_uploaded_quietly(uploaded_key)
            await self._reset_transcript_status(
                room_id, expected_started_at=claim.started_at, status="FAILED"
            )
            raise SummaryGenerationFailedException() from exc

    async def _build_summaries_by_lang(
        self,
        generated: GeneratedSummary,
        *,
        source_lang: str,
        languages: list[str],
    ) -> dict[str, dict[str, object]]:
        source_entry: dict[str, object] = {
            "overview": generated.overview,
            "keyTakeaways": [
                {"timestamp": t.timestamp, "topic": t.topic, "summary": t.summary}
                for t in generated.key_takeaways
            ],
            "actionItems": list(generated.action_items),
        }
        summaries: dict[str, dict[str, object]] = {source_lang: source_entry}
        target_langs = [lang for lang in languages if lang != source_lang]
        if not target_langs:
            return summaries

        translated = await asyncio.gather(
            *(
                self._translate_language_summary(
                    generated, source_lang=source_lang, target_lang=lang
                )
                for lang in target_langs
            )
        )
        for lang, entry in zip(target_langs, translated, strict=True):
            summaries[lang] = entry
        return summaries

    async def _translate_language_summary(
        self,
        generated: GeneratedSummary,
        *,
        source_lang: str,
        target_lang: str,
    ) -> dict[str, object]:
        texts: list[str] = [generated.overview]
        for t in generated.key_takeaways:
            texts.extend([t.topic, t.summary])
        texts.extend(generated.action_items)

        translated_all = await asyncio.gather(
            *(
                self.translator.translate_text(
                    text=item,
                    source_lang=source_lang,
                    target_lang=target_lang,
                )
                for item in texts
            )
        )
        idx = 0
        overview = translated_all[idx]
        idx += 1
        takeaways: list[dict[str, str]] = []
        for t in generated.key_takeaways:
            topic = translated_all[idx]
            summary = translated_all[idx + 1]
            idx += 2
            takeaways.append({"timestamp": t.timestamp, "topic": topic, "summary": summary})
        action_items = list(translated_all[idx:])
        return {
            "overview": overview,
            "keyTakeaways": takeaways,
            "actionItems": action_items,
        }

    async def _settle(
        self,
        host: User,
        room_id: str,
        claim: _ClaimOutcome,
        artifact: _GeneratedArtifact,
        *,
        now: datetime,
    ) -> SummaryResult:
        transcript = await self.room_repo.lock_transcript_for_update(room_id)
        if transcript is None or summary_status_for(transcript, now=now) == "DELETED":
            await self.session.rollback()
            await self._delete_uploaded_quietly(artifact.s3_key)
            raise TranscriptDeletedException()

        if transcript.summary_status == "READY" and transcript.summary_s3_key:
            winner_key = transcript.summary_s3_key
            await self.session.rollback()
            await self._delete_uploaded_quietly(artifact.s3_key)
            cached = await self._read_stored_document(winner_key)
            if cached is not None:
                return SummaryResult(document=cached, cached=True)
            raise SummaryNotFoundException()

        try:
            async with self.session.begin_nested():
                wallet, breakdown = await self.wallet_repo.deduct_credits_atomic(
                    host.id, claim.price
                )
                await self.plan_repo.record_credit_ledger(
                    CreditLedger(
                        host_id=host.id,
                        event_type="AI_SUMMARY",
                        reference_id=room_id,
                        description=f"AI summary for room {claim.room_code or room_id}",
                        credits_delta=-claim.price,
                        bucket_breakdown=ledger_bucket_breakdown(
                            promo=-breakdown["promo"],
                            plan=-breakdown["plan"],
                            topup=-breakdown["topup"],
                        ),
                        balance_after=wallet.total_credits,
                    )
                )
                await self.room_repo.finish_summary(
                    transcript,
                    s3_key=artifact.s3_key,
                    cost_usd=artifact.cost_usd,
                )
        except IntegrityError:
            await self.session.rollback()
            await self._delete_uploaded_quietly(artifact.s3_key)
            refreshed = await self.room_repo.get_transcript_by_room_id(room_id)
            refreshed_key = refreshed.summary_s3_key if refreshed else None
            await self.session.rollback()
            if refreshed_key:
                cached = await self._read_stored_document(refreshed_key)
                if cached is not None:
                    return SummaryResult(document=cached, cached=True)
            raise SummaryGenerationFailedException() from None
        except InsufficientWalletBalanceException:
            if (
                transcript.summary_status == "PROCESSING"
                and transcript.summary_started_at is not None
                and ensure_utc(transcript.summary_started_at) == claim.started_at
            ):
                await self.room_repo.reset_summary(transcript, status="NONE")
                await self.session.commit()
            else:
                await self.session.rollback()
            await self._delete_uploaded_quietly(artifact.s3_key)
            raise

        await self.session.commit()
        try:
            wallet_svc = WalletService(self.wallet_repo, redis_client=self.redis)
            await wallet_svc.apply_bucket_deltas_to_redis(
                wallet,
                promo=-breakdown["promo"],
                plan=-breakdown["plan"],
                topup=-breakdown["topup"],
            )
        except Exception:
            logger.exception(
                "Failed to mirror AI summary deduction onto Redis wallet for %s", host.id
            )
        return SummaryResult(document=artifact.document, cached=False)

    async def _reset_transcript_status(
        self,
        room_id: str,
        *,
        expected_started_at: datetime,
        status: str,
    ) -> None:
        transcript = await self.room_repo.lock_transcript_for_update(room_id)
        if (
            transcript is not None
            and transcript.summary_status == "PROCESSING"
            and transcript.summary_started_at is not None
            and ensure_utc(transcript.summary_started_at) == expected_started_at
        ):
            target: Any = status
            await self.room_repo.reset_summary(transcript, status=target)
            await self.session.commit()
        else:
            await self.session.rollback()

    async def _read_stored_document(self, s3_key: str) -> dict[str, object] | None:
        raw = await self.s3.download_bytes(s3_key)
        if raw is None:
            return None
        loaded = json.loads(raw.decode("utf-8"))
        return loaded if isinstance(loaded, dict) else None

    async def _delete_uploaded_quietly(self, s3_key: str) -> None:
        try:
            await self.s3.delete_object(s3_key)
        except Exception:
            logger.warning("Failed to clean up orphan summary S3 object %s", s3_key, exc_info=True)
