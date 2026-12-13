"""Unit tests for audio ingest endpoint helpers (app.ws.v1.ingest)."""

from datetime import UTC, datetime
from decimal import Decimal
from types import SimpleNamespace
from typing import Any

import fakeredis.aioredis
import pytest

from app.ws.v1.ingest import _prior_duration_seconds, _start_billing_session


def _room(
    *,
    total_duration_sec: int | None = 0,
    started_at: datetime | None = None,
) -> Any:
    return SimpleNamespace(
        id="room-1",
        total_duration_sec=total_duration_sec,
        started_at=started_at,
    )


async def test_prior_duration_adds_live_segment_from_redis_marker() -> None:
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    await redis.hset("room:{room-1}:state", "segmentStartedAt", "1000.0")

    result = await _prior_duration_seconds(redis, _room(total_duration_sec=60), now=1030.9)

    assert result == 90


async def test_prior_duration_falls_back_to_room_started_at_without_marker() -> None:
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    started = datetime(2026, 1, 1, 0, 0, 0)  # naive values are treated as UTC

    result = await _prior_duration_seconds(
        redis,
        _room(total_duration_sec=None, started_at=started),
        now=datetime(2026, 1, 1, 0, 2, 0, tzinfo=UTC).timestamp(),
    )

    assert result == 120


async def test_prior_duration_ignores_unparseable_marker_and_never_goes_negative() -> None:
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    await redis.hset("room:{room-1}:state", "segmentStartedAt", "not-a-number")
    started = datetime(2026, 1, 1, tzinfo=UTC)

    result = await _prior_duration_seconds(
        redis,
        _room(total_duration_sec=15, started_at=started),
        now=started.timestamp() - 5,
    )

    assert result == 15


async def test_prior_duration_without_any_segment_start_returns_stored_total() -> None:
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)

    assert await _prior_duration_seconds(redis, _room(total_duration_sec=42), now=1e9) == 42


async def test_start_billing_session_releases_billing_on_initialize_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from unittest.mock import AsyncMock

    from app.services.billing_engine import RoomBillingSession
    from app.services.entitlement_guard import PlanEntitlements
    from app.services.wallet_service import wallet_active_rooms_key, wallet_seed_floor_key

    async def _failing_seed(self: RoomBillingSession) -> None:
        raise RuntimeError("DB failure during wallet seed")

    monkeypatch.setattr(RoomBillingSession, "_seed_redis_wallet_from_db", _failing_seed)
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    # Seed floor > 0 so ensure_initialized returns False (after SADD to active_rooms)
    # and triggers _seed_redis_wallet_from_db().
    await redis.set(wallet_seed_floor_key("host-1"), "5")

    ctx = SimpleNamespace(
        room=SimpleNamespace(id="rm-init-fail", mode="BROADCAST", target_languages=["en-US"]),
        entitlements=PlanEntitlements(
            max_concurrent_rooms=1,
            max_listeners=10,
            max_target_languages=1,
            max_room_duration_minutes=15,
            allow_tts=False,
            allow_duplex=False,
            allow_auto_topup=False,
            allow_auto_degrade_tts=False,
            allow_listener_download=False,
            allow_ai_summary=False,
            allow_vat_invoice=False,
        ),
        wallet=None,
        prior_duration_seconds=0,
    )
    with pytest.raises(RuntimeError, match="DB failure during wallet seed"):
        await _start_billing_session(
            ctx,  # type: ignore[arg-type]
            "host-1",
            redis,
            AsyncMock(),
        )
    assert await redis.sismember(wallet_active_rooms_key("host-1"), "rm-init-fail") == 0
    await redis.aclose()


@pytest.mark.asyncio
async def test_ws_finally_cleans_redis_when_rest_end_room_races_with_release() -> None:
    """Fix 7A: WS release() sees ACTIVE while holding owner lock, REST END_ROOM sees lock and skips.

    After the WS finally block releases ingest_owner_lock, calling release_redis_if_inactive()
    must remove the room from wallet:{hostId}:active_rooms so Redis does not leak for 24h.
    """
    from tests.conftest import TestSessionFactory

    from app.integrations.appsync import MockAppSyncClient
    from app.models.room import Room
    from app.models.user import User
    from app.models.wallet import Wallet
    from app.repositories.plan_repository import PlanRepository
    from app.repositories.room_repository import RoomRepository
    from app.repositories.wallet_repository import WalletRepository
    from app.schemas.requests.room import RoomStateActionRequest
    from app.services.billing_engine import RoomBillingSession
    from app.services.entitlement_guard import EntitlementGuard
    from app.services.room_service import RoomService
    from app.services.wallet_service import wallet_active_rooms_key, wallet_redis_key
    from app.ws.audio_ingest import AudioIngestService, ingest_owner_lock_key

    host_id = "host-race-7a"
    room_id = "rm-race-7a"
    async with TestSessionFactory() as db:
        await PlanRepository(db).seed_default_catalog()
        user = User(id=host_id, email="race7a@example.com", role="HOST", status="ACTIVE")
        wallet = Wallet(
            host_id=host_id,
            promo_credits=Decimal("5.00"),
            plan_credits=Decimal("10.00"),
            topup_credits=Decimal("0.00"),
        )
        room = Room(
            id=room_id,
            host_id=host_id,
            room_code="771-772",
            title="Race 7A Room",
            mode="BROADCAST",
            source_language="en-US",
            target_languages=["vi-VN"],
            host_token_hash="test_hash_7a",
            max_listeners=100,
            status="ACTIVE",
        )
        db.add_all([user, wallet, room])
        await db.commit()

    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    binary_redis = fakeredis.aioredis.FakeRedis(decode_responses=False)
    ingest_service = AudioIngestService(redis_client=redis, binary_redis_client=binary_redis)
    owner_id = "owner-7a"
    await ingest_service.claim_owner_lock(room_id, owner_id)

    billing_session = RoomBillingSession(
        room_id=room_id,
        host_id=host_id,
        redis_client=redis,
        session_factory=TestSessionFactory,
        baseline_burn_rate_per_min=Decimal("1.00"),
    )
    await billing_session.initialize(
        promo_credits=Decimal("5.00"),
        plan_credits=Decimal("10.00"),
        topup_credits=Decimal("0.00"),
        version=0,
    )

    # Step 1: WS release() runs while PG room is still ACTIVE -> skips release_room().
    await billing_session.release()
    assert await redis.sismember(wallet_active_rooms_key(host_id), room_id) == 1

    # Step 2: REST END_ROOM commits ENDED while lock is held -> skips release_room().
    async with TestSessionFactory() as db:
        plan_repo = PlanRepository(db)
        room_svc = RoomService(
            room_repo=RoomRepository(db),
            wallet_repo=WalletRepository(db),
            entitlement_guard=EntitlementGuard(plan_repo=plan_repo, redis_client=redis),
            redis_client=redis,
            appsync_client=MockAppSyncClient(),
        )
        host_user = await db.get(User, host_id)
        assert host_user is not None
        await room_svc.transition_state(
            host_user, room_id, RoomStateActionRequest(action="END_ROOM")
        )

    # Lock is still held, so REST END_ROOM left active_rooms intact.
    assert await redis.exists(ingest_owner_lock_key(room_id)) == 1
    assert await redis.sismember(wallet_active_rooms_key(host_id), room_id) == 1

    # Step 3: ws/v1/ingest.py finally releases lock then calls release_redis_if_inactive().
    await ingest_service.release_owner_lock(room_id, owner_id)
    await billing_session.release_redis_if_inactive()

    assert await redis.sismember(wallet_active_rooms_key(host_id), room_id) == 0
    assert await redis.exists(wallet_redis_key(host_id)) == 0
    await binary_redis.aclose()
    await redis.aclose()


@pytest.mark.asyncio
async def test_websocket_audio_ingest_finally_releases_lock_before_cleanup(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Exercise websocket_audio_ingest() directly to lock finally ordering."""
    from unittest.mock import AsyncMock

    from tests.conftest import TestSessionFactory

    import app.ws.v1.ingest as ingest_mod
    from app.models.room import Room
    from app.models.user import User
    from app.models.wallet import Wallet
    from app.repositories.plan_repository import PlanRepository
    from app.services.billing_engine import RoomBillingSession
    from app.services.entitlement_guard import PlanEntitlements
    from app.services.wallet_service import wallet_active_rooms_key, wallet_redis_key
    from app.ws.audio_ingest import AudioIngestService

    host_id = "host-ws-fin-7a"
    room_id = "rm-ws-fin-7a"
    async with TestSessionFactory() as db:
        await PlanRepository(db).seed_default_catalog()
        user = User(id=host_id, email="wsfin7a@example.com", role="HOST", status="ACTIVE")
        wallet = Wallet(
            host_id=host_id,
            promo_credits=Decimal("5.00"),
            plan_credits=Decimal("10.00"),
            topup_credits=Decimal("0.00"),
        )
        room = Room(
            id=room_id,
            host_id=host_id,
            room_code="773-774",
            title="WS Finally 7A",
            mode="BROADCAST",
            source_language="en-US",
            target_languages=["vi-VN"],
            host_token_hash="test_hash_ws_fin",
            max_listeners=100,
            status="ACTIVE",
        )
        db.add_all([user, wallet, room])
        await db.commit()

    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    binary_redis = fakeredis.aioredis.FakeRedis(decode_responses=False)

    monkeypatch.setattr(ingest_mod, "extract_bearer_token", lambda _ws, _tok: "tok")
    monkeypatch.setattr(
        ingest_mod,
        "authenticate_host_or_reject",
        AsyncMock(return_value=SimpleNamespace(id=host_id)),
    )
    monkeypatch.setattr(
        ingest_mod,
        "load_room_or_reject",
        AsyncMock(return_value=SimpleNamespace(id=room_id, status="ACTIVE")),
    )
    ctx = SimpleNamespace(
        room=SimpleNamespace(id=room_id, mode="BROADCAST", target_languages=["vi-VN"]),
        entitlements=PlanEntitlements(
            max_concurrent_rooms=1,
            max_listeners_per_room=100,
            max_target_languages=1,
            max_room_duration_minutes=60,
            allow_tts=False,
            allow_duplex=False,
            allow_auto_topup=False,
            allow_auto_degrade_tts=False,
            allow_listener_download=False,
            allow_ai_summary=False,
            allow_vat_invoice=False,
        ),
        wallet=SimpleNamespace(
            promo_credits=Decimal("5.00"),
            plan_credits=Decimal("10.00"),
            topup_credits=Decimal("0.00"),
            version=0,
            auto_topup_enabled=False,
            auto_topup_threshold_credits=None,
            auto_degrade_tts=True,
        ),
        prior_duration_seconds=0,
    )
    monkeypatch.setattr(ingest_mod, "_load_ingest_context", AsyncMock(return_value=ctx))

    captured_billing: list[RoomBillingSession] = []

    class _FakeSession:
        frames_ingested = 0
        last_received_seq = 0

        async def run(self, _ws: object) -> None:
            # Simulate release() seeing ACTIVE, then REST END_ROOM committing ENDED while lock held.
            await captured_billing[0].release()
            async with TestSessionFactory() as db:
                r = await db.get(Room, room_id)
                assert r is not None
                r.status = "ENDED"
                await db.commit()

    def _fake_build_session(
        *_args: object, billing_session: RoomBillingSession, **_kw: object
    ) -> Any:
        captured_billing.append(billing_session)
        return _FakeSession()

    monkeypatch.setattr(ingest_mod, "_build_ingest_session", _fake_build_session)

    call_order: list[str] = []
    orig_release_lock = AudioIngestService.release_owner_lock
    orig_release_if_inactive = RoomBillingSession.release_redis_if_inactive

    async def _spy_release_lock(self: AudioIngestService, rid: str, oid: str) -> None:
        call_order.append("release_owner_lock")
        await orig_release_lock(self, rid, oid)

    async def _spy_release_if_inactive(self: RoomBillingSession) -> None:
        call_order.append("release_redis_if_inactive")
        await orig_release_if_inactive(self)

    monkeypatch.setattr(AudioIngestService, "release_owner_lock", _spy_release_lock)
    monkeypatch.setattr(RoomBillingSession, "release_redis_if_inactive", _spy_release_if_inactive)

    ws = SimpleNamespace(accept=AsyncMock())
    await ingest_mod.websocket_audio_ingest(
        ws,  # type: ignore[arg-type]
        room_id,
        redis,
        binary_redis,
        TestSessionFactory,
    )

    assert call_order == ["release_owner_lock", "release_redis_if_inactive"]
    assert await redis.sismember(wallet_active_rooms_key(host_id), room_id) == 0
    assert await redis.exists(wallet_redis_key(host_id)) == 0
    await binary_redis.aclose()
    await redis.aclose()


@pytest.mark.asyncio
async def test_ingest_rejects_with_1012_when_draining() -> None:
    from unittest.mock import AsyncMock

    from app.core.lifecycle import (
        WS_CLOSE_SERVICE_RESTART,
        get_drain_coordinator,
        reset_drain_coordinator,
    )
    from app.ws.v1 import ingest as ingest_mod

    reset_drain_coordinator()
    ws = SimpleNamespace(accept=AsyncMock(), close=AsyncMock())
    try:
        get_drain_coordinator().begin_drain("TASK_DRAINING")
        await ingest_mod.websocket_audio_ingest(
            ws,  # type: ignore[arg-type]
            "rm_drain_unit",
            AsyncMock(),
            AsyncMock(),
            AsyncMock(),
        )
        ws.accept.assert_awaited_once()
        ws.close.assert_awaited_once_with(
            code=WS_CLOSE_SERVICE_RESTART, reason="Server shutting down"
        )
    finally:
        reset_drain_coordinator()


def test_build_ingest_session_forwards_drain_timeouts(monkeypatch: pytest.MonkeyPatch) -> None:
    from unittest.mock import MagicMock

    from app.core.config import Settings
    from app.services.entitlement_guard import PlanEntitlements
    from app.ws.audio_ingest import IngestStateSnapshot
    from app.ws.v1 import ingest as ingest_mod

    settings = Settings(
        audio_ingest_drain_utterance_timeout_seconds=11.0,
        audio_ingest_handover_close_grace_seconds=6.5,
    )
    monkeypatch.setattr(ingest_mod, "get_settings", lambda: settings)
    monkeypatch.setattr(ingest_mod, "get_transcribe_client", lambda: None)
    monkeypatch.setattr(ingest_mod, "get_translate_client", lambda: None)
    monkeypatch.setattr(ingest_mod, "get_appsync_client", lambda: None)
    monkeypatch.setattr(ingest_mod, "build_subtitle_publisher", lambda *_a: None)

    ctx = SimpleNamespace(
        room=SimpleNamespace(
            id="rm_cfg",
            source_language="vi-VN",
            target_languages=[],
            started_at=None,
        ),
        entitlements=PlanEntitlements(
            max_concurrent_rooms=1,
            max_listeners=10,
            max_target_languages=1,
            max_room_duration_minutes=15,
            allow_tts=False,
            allow_duplex=False,
            allow_auto_topup=False,
            allow_auto_degrade_tts=False,
            allow_listener_download=False,
            allow_ai_summary=False,
            allow_vat_invoice=False,
        ),
        wallet=None,
        prior_duration_seconds=0,
    )
    session = ingest_mod._build_ingest_session(
        ctx,  # type: ignore[arg-type]
        ingest_service=MagicMock(),
        owner_id="owner-cfg",
        initial_state=IngestStateSnapshot(
            last_received_seq=0, last_committed_seq=0, last_frame_at_ms=None
        ),
        redis_client=MagicMock(),
        billing_session=None,
        on_silence_timeout=MagicMock(),
        on_quota_exhausted=MagicMock(),
    )
    assert session._drain_utterance_timeout_seconds == 11.0
    assert session._handover_close_grace_seconds == 6.5


@pytest.mark.asyncio
async def test_start_billing_session_uses_target_lang_count_and_active_pricing(
    db_session: Any,
) -> None:
    import json
    from decimal import Decimal
    from types import SimpleNamespace

    from tests.conftest import TestSessionFactory

    from app.core.config import get_settings
    from app.schemas.entitlements import PlanEntitlements
    from app.ws.v1.ingest import _IngestContext, _start_billing_session

    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    await redis.set(
        "pricing:active",
        json.dumps({"baseCreditsPerMin": 5.0, "extraLangCreditsPerMin": 2.0}),
    )
    room = SimpleNamespace(
        id="rm-ingest-rate",
        mode="BROADCAST",
        target_languages=["en-US", "ja-JP", "ko-KR"],
    )
    ctx = _IngestContext(
        room=room,  # type: ignore[arg-type]
        entitlements=PlanEntitlements(),
        wallet=None,
        prior_duration_seconds=0,
        active_pricing=get_settings().billing,
    )
    session = await _start_billing_session(
        ctx,
        "host-ingest-rate",
        redis,
        TestSessionFactory,
    )
    try:
        assert session._accumulator._rate_per_min == Decimal("9.00")
    finally:
        await session.release(check_room_lifecycle=False, force_release_room=True)
        await redis.aclose()
