"""Unit tests for AiSummaryService (EP08-S3, FR-407)."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

import fakeredis.aioredis
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import (
    InsufficientWalletBalanceException,
    RoomAccessForbiddenException,
    SummaryGenerationFailedException,
    SummaryInProgressException,
    SummaryLanguageNotAvailableException,
    SummaryNotFoundException,
    SummaryTranscriptEmptyException,
    TranscriptDeletedException,
    TranscriptDownloadNotAllowedException,
    TranscriptNotReadyException,
    UpgradeRequiredException,
)
from app.integrations.bedrock import MockBedrockClient, SummaryModelError
from app.integrations.s3 import MockS3Client
from app.integrations.translate import MockTranslateClient
from app.models.plan import CreditLedger, Subscription
from app.models.room import Room, RoomTranscript
from app.models.user import User
from app.models.wallet import Wallet
from app.repositories.plan_repository import PlanRepository
from app.services.ai_summary_service import AiSummaryService, build_transcript_prompt
from app.services.entitlement_guard import EntitlementGuard
from app.services.transcript_retention import TranscriptRetentionService
from app.services.wallet_service import wallet_redis_key
from app.utils.credits import ledger_bucket_breakdown


async def _seed_room_with_transcript(
    db_session: AsyncSession,
    *,
    host_id: str,
    room_id: str,
    plan_code: str = "PRO",
    promo_credits: Decimal = Decimal("60.00"),
    plan_credits: Decimal = Decimal("40.00"),
    topup_credits: Decimal = Decimal("0.00"),
    source_lang: str = "vi-VN",
    target_langs: list[str] | None = None,
    allow_listener_download: bool = False,
    export_status: str = "READY",
    summary_status: str = "NONE",
    summary_started_at: datetime | None = None,
    s3_key_master: str | None = None,
) -> tuple[User, Room, RoomTranscript]:
    plan_repo = PlanRepository(db_session)
    await plan_repo.seed_default_catalog()
    plan = await plan_repo.get_plan_by_code(plan_code)
    assert plan is not None

    user = User(id=host_id, email=f"{host_id}@example.com", role="HOST", status="ACTIVE")
    db_session.add(user)
    await db_session.flush()

    db_session.add(
        Subscription(
            host_id=host_id,
            plan_id=plan.id,
            status="ACTIVE",
            payment_provider="SYSTEM",
            cancel_at_period_end=False,
        )
    )
    db_session.add(
        Wallet(
            host_id=host_id,
            promo_credits=promo_credits,
            plan_credits=plan_credits,
            topup_credits=topup_credits,
        )
    )
    room = Room(
        id=room_id,
        room_code=f"code-{room_id}",
        host_id=host_id,
        title="Product Architecture Review",
        mode="BROADCAST",
        status="ENDED",
        source_language=source_lang,
        target_languages=target_langs if target_langs is not None else ["en-US"],
        allow_listener_download=allow_listener_download,
        host_token_hash=f"hash-{room_id}",
    )
    db_session.add(room)
    await db_session.flush()

    master_key = (
        s3_key_master if s3_key_master is not None else f"transcripts/{room_id}/master.json"
    )
    transcript = RoomTranscript(
        room_id=room_id,
        export_status=export_status,
        s3_key_master=master_key if export_status == "READY" else None,
        summary_status=summary_status,
        summary_started_at=summary_started_at,
        expires_at=datetime.now(UTC) + timedelta(days=30),
    )
    db_session.add(transcript)
    await db_session.commit()
    return user, room, transcript


def _seed_master(
    s3: MockS3Client,
    room_id: str,
    *,
    segments: list[dict[str, Any]] | None = None,
) -> None:
    default_segments = [
        {"startTimeMs": 5000, "sourceText": "Xin chao moi nguoi."},
        {"startTimeMs": 65000, "sourceText": "Hom nay chung ta ban ve vi Credit."},
        {"startTimeMs": 135000, "sourceText": "Muc tieu la giam do tre duoi 500ms."},
    ]
    payload = {
        "roomId": room_id,
        "segments": default_segments if segments is None else segments,
    }
    s3.storage[f"transcripts/{room_id}/master.json"] = json.dumps(payload).encode("utf-8")


def _make_service(
    db_session: AsyncSession,
    *,
    redis_client: fakeredis.aioredis.FakeRedis,
    s3: MockS3Client,
    model: MockBedrockClient | None = None,
    translator: MockTranslateClient | None = None,
) -> AiSummaryService:
    return AiSummaryService(
        session=db_session,
        entitlement_guard=EntitlementGuard(PlanRepository(db_session), redis_client),
        redis_client=redis_client,
        s3=s3,
        model=model or MockBedrockClient(),
        translator=translator or MockTranslateClient(),
    )


async def test_generate_charges_once_and_stores_document(db_session: AsyncSession) -> None:
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    s3 = MockS3Client()
    user, room, _ = await _seed_room_with_transcript(
        db_session,
        host_id="h-sum-1",
        room_id="rm-sum-1",
        plan_code="PRO",
        promo_credits=Decimal("60.00"),
        plan_credits=Decimal("40.00"),
    )
    _seed_master(s3, room.id)
    await redis.hset(
        wallet_redis_key(user.id),
        mapping={"promo": "60.00", "plan": "40.00", "topup": "0.00"},
    )

    service = _make_service(db_session, redis_client=redis, s3=s3)
    res = await service.generate(user, room.id)

    assert res.cached is False
    assert res.document["creditsCharged"] == "15.00"
    assert list(res.document["summariesByLang"].keys()) == ["vi-VN"]

    wallet = (
        await db_session.execute(select(Wallet).where(Wallet.host_id == user.id))
    ).scalar_one()
    assert wallet.promo_credits == Decimal("45.00")
    assert wallet.total_credits == Decimal("85.00")

    ledgers = list(
        (
            await db_session.execute(
                select(CreditLedger).where(
                    CreditLedger.host_id == user.id,
                    CreditLedger.event_type == "AI_SUMMARY",
                )
            )
        ).scalars()
    )
    assert len(ledgers) == 1
    assert ledgers[0].credits_delta == Decimal("-15.00")
    assert ledgers[0].bucket_breakdown == ledger_bucket_breakdown(promo=Decimal("-15.00"))

    transcript = (
        await db_session.execute(select(RoomTranscript).where(RoomTranscript.room_id == room.id))
    ).scalar_one()
    assert transcript.summary_status == "READY"
    assert transcript.summary_s3_key is not None
    assert transcript.summary_s3_key.startswith(f"transcripts/{room.id}/summary/")
    assert transcript.summary_s3_key.endswith(".json")
    assert transcript.summary_s3_key in s3.storage

    redis_promo = await redis.hget(wallet_redis_key(user.id), "promo")
    assert Decimal(str(redis_promo)) == Decimal("45.00")


async def test_generate_multilingual_translates_in_parallel(db_session: AsyncSession) -> None:
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    s3 = MockS3Client()
    translator = MockTranslateClient()
    user, room, _ = await _seed_room_with_transcript(
        db_session,
        host_id="h-sum-2",
        room_id="rm-sum-2",
        plan_code="BUSINESS",
        target_langs=["en-US", "ja-JP"],
    )
    _seed_master(s3, room.id)

    service = _make_service(db_session, redis_client=redis, s3=s3, translator=translator)
    res = await service.generate(user, room.id)

    assert res.document["creditsCharged"] == "25.00"
    summaries = res.document["summariesByLang"]
    assert set(summaries.keys()) == {"vi-VN", "en-US", "ja-JP"}
    assert {call["target_lang"] for call in translator.calls} == {"en-US", "ja-JP"}

    src_ts = [item["timestamp"] for item in summaries["vi-VN"]["keyTakeaways"]]
    for lang in ("en-US", "ja-JP"):
        assert [item["timestamp"] for item in summaries[lang]["keyTakeaways"]] == src_ts


async def test_generate_returns_cached_without_charge(db_session: AsyncSession) -> None:
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    s3 = MockS3Client()
    model = MockBedrockClient()
    user, room, _ = await _seed_room_with_transcript(
        db_session,
        host_id="h-sum-3",
        room_id="rm-sum-3",
        plan_code="PRO",
    )
    host_id = user.id
    _seed_master(s3, room.id)

    service = _make_service(db_session, redis_client=redis, s3=s3, model=model)
    first = await service.generate(user, room.id)
    second = await service.generate(user, room.id)

    assert first.cached is False
    assert second.cached is True
    assert second.document == first.document
    assert len(model.calls) == 1

    wallet = (
        await db_session.execute(select(Wallet).where(Wallet.host_id == host_id))
    ).scalar_one()
    assert wallet.total_credits == Decimal("85.00")


async def test_generate_rejects_concurrent_processing(db_session: AsyncSession) -> None:
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    s3 = MockS3Client()
    now = datetime.now(UTC)
    user, room, transcript = await _seed_room_with_transcript(
        db_session,
        host_id="h-sum-4",
        room_id="rm-sum-4",
        summary_status="PROCESSING",
        summary_started_at=now - timedelta(seconds=30),
    )
    _seed_master(s3, room.id)
    service = _make_service(db_session, redis_client=redis, s3=s3)

    with pytest.raises(SummaryInProgressException):
        await service.generate(user, room.id, now=now)

    transcript.summary_started_at = now - timedelta(minutes=4)
    await db_session.commit()

    res = await service.generate(user, room.id, now=now)
    assert res.cached is False


async def test_generate_second_settle_does_not_double_charge(
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    s3 = MockS3Client()
    user, room, transcript = await _seed_room_with_transcript(
        db_session,
        host_id="h-sum-5",
        room_id="rm-sum-5",
    )
    host_id = user.id
    _seed_master(s3, room.id)
    service = _make_service(db_session, redis_client=redis, s3=s3)

    winning_key = f"transcripts/{room.id}/summary/winner.json"
    winner_doc = {
        "roomId": room.id,
        "generatedAt": "2026-12-08T10:00:00Z",
        "modelId": "mock-bedrock",
        "creditsCharged": "15.00",
        "summariesByLang": {
            "vi-VN": {"overview": "Winner", "keyTakeaways": [], "actionItems": []}
        },
    }
    s3.storage[winning_key] = json.dumps(winner_doc).encode("utf-8")

    orig_generate = service._generate_document
    uploaded_keys: list[str] = []

    async def _racing_generate(*args: Any, **kwargs: Any) -> Any:
        result = await orig_generate(*args, **kwargs)
        uploaded_keys.append(result.s3_key)
        # Simulate another worker winning the settle race first.
        transcript.summary_status = "READY"
        transcript.summary_s3_key = winning_key
        db_session.add(
            CreditLedger(
                host_id=user.id,
                event_type="AI_SUMMARY",
                reference_id=room.id,
                description="Winner charge",
                credits_delta=Decimal("-15.00"),
                bucket_breakdown=ledger_bucket_breakdown(promo=Decimal("-15.00")),
                balance_after=Decimal("85.00"),
            )
        )
        await db_session.commit()
        return result

    monkeypatch.setattr(service, "_generate_document", _racing_generate)

    res = await service.generate(user, room.id)
    assert res.cached is True
    assert res.document == winner_doc
    assert uploaded_keys and uploaded_keys[0] not in s3.storage

    wallet = (
        await db_session.execute(select(Wallet).where(Wallet.host_id == host_id))
    ).scalar_one()
    assert wallet.total_credits == Decimal("100.00")  # Service did not deduct a second time.


async def test_generate_aborts_when_transcript_deleted_meanwhile(
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    s3 = MockS3Client()
    user, room, _ = await _seed_room_with_transcript(
        db_session,
        host_id="h-sum-6",
        room_id="rm-sum-6",
    )
    host_id = user.id
    room_id = room.id
    _seed_master(s3, room_id)
    service = _make_service(db_session, redis_client=redis, s3=s3)

    orig_generate = service._generate_document

    async def _delete_meanwhile(*args: Any, **kwargs: Any) -> Any:
        result = await orig_generate(*args, **kwargs)
        await TranscriptRetentionService(db_session, s3, redis).purge(room_id)
        await db_session.commit()
        return result

    monkeypatch.setattr(service, "_generate_document", _delete_meanwhile)

    with pytest.raises(TranscriptDeletedException):
        await service.generate(user, room_id)

    ledgers = list(
        (
            await db_session.execute(
                select(CreditLedger).where(CreditLedger.host_id == host_id)
            )
        ).scalars()
    )
    assert ledgers == []
    assert [k for k in s3.storage if k.startswith(f"transcripts/{room_id}/")] == []


async def test_generate_insufficient_balance(
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    s3 = MockS3Client()
    model = MockBedrockClient()
    user, room, _ = await _seed_room_with_transcript(
        db_session,
        host_id="h-sum-7",
        room_id="rm-sum-7",
        promo_credits=Decimal("10.00"),
        plan_credits=Decimal("0.00"),
    )
    _seed_master(s3, room.id)
    service = _make_service(db_session, redis_client=redis, s3=s3, model=model)

    with pytest.raises(InsufficientWalletBalanceException):
        await service.generate(user, room.id)
    assert model.calls == []

    # Now give enough at claim time, then drop balance before settle.
    wallet = (
        await db_session.execute(select(Wallet).where(Wallet.host_id == user.id))
    ).scalar_one()
    wallet.promo_credits = Decimal("20.00")
    await db_session.commit()

    orig_generate = service._generate_document
    uploaded_keys: list[str] = []

    async def _drain_wallet(*args: Any, **kwargs: Any) -> Any:
        result = await orig_generate(*args, **kwargs)
        uploaded_keys.append(result.s3_key)
        w = (await db_session.execute(select(Wallet).where(Wallet.host_id == user.id))).scalar_one()
        w.promo_credits = Decimal("5.00")
        await db_session.commit()
        return result

    monkeypatch.setattr(service, "_generate_document", _drain_wallet)

    with pytest.raises(InsufficientWalletBalanceException):
        await service.generate(user, room.id)

    transcript = (
        await db_session.execute(select(RoomTranscript).where(RoomTranscript.room_id == room.id))
    ).scalar_one()
    assert transcript.summary_status == "NONE"
    assert uploaded_keys and uploaded_keys[0] not in s3.storage


async def test_generate_model_failure_marks_failed_without_charge(db_session: AsyncSession) -> None:
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    s3 = MockS3Client()
    failing_model = MockBedrockClient(fail_with=SummaryModelError("boom"))
    user, room, _ = await _seed_room_with_transcript(
        db_session,
        host_id="h-sum-8",
        room_id="rm-sum-8",
    )
    _seed_master(s3, room.id)
    service = _make_service(db_session, redis_client=redis, s3=s3, model=failing_model)

    with pytest.raises(SummaryGenerationFailedException):
        await service.generate(user, room.id)

    transcript = (
        await db_session.execute(select(RoomTranscript).where(RoomTranscript.room_id == room.id))
    ).scalar_one()
    assert transcript.summary_status == "FAILED"
    assert (
        await db_session.execute(select(CreditLedger).where(CreditLedger.host_id == user.id))
    ).scalars().all() == []

    failing_model.fail_with = None
    retried = await service.generate(user, room.id)
    assert retried.cached is False


async def test_generate_empty_transcript(db_session: AsyncSession) -> None:
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    s3 = MockS3Client()
    model = MockBedrockClient()
    user, room, _ = await _seed_room_with_transcript(
        db_session,
        host_id="h-sum-9",
        room_id="rm-sum-9",
    )
    _seed_master(s3, room.id, segments=[])
    service = _make_service(db_session, redis_client=redis, s3=s3, model=model)

    with pytest.raises(SummaryTranscriptEmptyException):
        await service.generate(user, room.id)
    assert model.calls == []
    transcript = (
        await db_session.execute(select(RoomTranscript).where(RoomTranscript.room_id == room.id))
    ).scalar_one()
    assert transcript.summary_status == "NONE"


async def test_generate_requires_plan_and_ready_transcript(db_session: AsyncSession) -> None:
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    s3 = MockS3Client()
    free_user, free_room, _ = await _seed_room_with_transcript(
        db_session,
        host_id="h-sum-free",
        room_id="rm-sum-free",
        plan_code="FREE",
    )
    _seed_master(s3, free_room.id)
    service = _make_service(db_session, redis_client=redis, s3=s3)

    with pytest.raises(UpgradeRequiredException) as exc_info:
        await service.generate(free_user, free_room.id)
    assert exc_info.value.details.get("feature") == "aiSummaryLevel"

    pending_user, pending_room, _ = await _seed_room_with_transcript(
        db_session,
        host_id="h-sum-pend",
        room_id="rm-sum-pend",
        plan_code="PRO",
        export_status="PENDING",
    )
    with pytest.raises(TranscriptNotReadyException):
        await service.generate(pending_user, pending_room.id)

    with pytest.raises(RoomAccessForbiddenException):
        await service.generate(free_user, pending_room.id)


def test_build_transcript_prompt_formats_and_truncates() -> None:
    master = {
        "segments": [
            {"startTimeMs": 5000, "sourceText": "Hello"},
            {"startTimeMs": 12000, "sourceText": "World again"},
        ]
    }
    full = build_transcript_prompt(master)
    assert full == "[00:05] Hello\n[00:12] World again"

    truncated = build_transcript_prompt(master, max_chars=20)
    assert truncated == "[00:05] Hello"
    assert len(truncated) <= 20


async def test_read_filters_language_and_guards_listeners(db_session: AsyncSession) -> None:
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    s3 = MockS3Client()
    user, room, _ = await _seed_room_with_transcript(
        db_session,
        host_id="h-sum-read",
        room_id="rm-sum-read",
        plan_code="BUSINESS",
        target_langs=["en-US"],
        allow_listener_download=False,
    )
    _seed_master(s3, room.id)
    service = _make_service(db_session, redis_client=redis, s3=s3)

    with pytest.raises(SummaryNotFoundException):
        await service.read(room.id, host_id=user.id, listener_room_id=None, lang=None)

    await service.generate(user, room.id)

    host_doc = await service.read(room.id, host_id=user.id, listener_room_id=None, lang=None)
    assert set(host_doc["summariesByLang"].keys()) == {"vi-VN", "en-US"}

    filtered = await service.read(room.id, host_id=user.id, listener_room_id=None, lang="en-US")
    assert list(filtered["summariesByLang"].keys()) == ["en-US"]

    with pytest.raises(SummaryLanguageNotAvailableException):
        await service.read(room.id, host_id=user.id, listener_room_id=None, lang="fr-FR")

    with pytest.raises(TranscriptDownloadNotAllowedException):
        await service.read(room.id, host_id=None, listener_room_id=room.id, lang=None)

    room_row = (await db_session.execute(select(Room).where(Room.id == room.id))).scalar_one()
    room_row.allow_listener_download = True
    await db_session.commit()

    listener_doc = await service.read(room.id, host_id=None, listener_room_id=room.id, lang=None)
    assert set(listener_doc["summariesByLang"].keys()) == {"vi-VN", "en-US"}


async def test_stale_request_failure_does_not_clobber_reclaimed_processing(
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    s3 = MockS3Client()
    failing_model = MockBedrockClient(fail_with=SummaryModelError("stale failure"))
    t0 = datetime(2026, 12, 8, 10, 0, tzinfo=UTC)
    t1 = t0 + timedelta(minutes=4)
    user, room, transcript = await _seed_room_with_transcript(
        db_session,
        host_id="h-sum-stale",
        room_id="rm-sum-stale",
    )
    room_id = room.id
    _seed_master(s3, room_id)
    service = _make_service(db_session, redis_client=redis, s3=s3, model=failing_model)

    orig_summarize = failing_model.summarize

    async def _reclaimed_before_fail(**kwargs: Any) -> Any:
        # Simulate another worker reclaiming the stale PROCESSING lock at T1.
        transcript.summary_status = "PROCESSING"
        transcript.summary_started_at = t1
        await db_session.commit()
        return await orig_summarize(**kwargs)

    monkeypatch.setattr(failing_model, "summarize", _reclaimed_before_fail)

    with pytest.raises(SummaryGenerationFailedException):
        await service.generate(user, room_id, now=t0)

    refreshed = (
        await db_session.execute(select(RoomTranscript).where(RoomTranscript.room_id == room_id))
    ).scalar_one()
    assert refreshed.summary_status == "PROCESSING"
    assert refreshed.summary_started_at is not None
    assert refreshed.summary_started_at.replace(tzinfo=UTC) == t1
