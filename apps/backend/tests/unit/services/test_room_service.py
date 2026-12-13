"""Unit tests for RoomService (EP04-S2..S4: Entitlements, Balance, Guest Join, Presence, State)."""

import json
import time
from decimal import Decimal

import fakeredis.aioredis
import pytest
from sqlalchemy.ext.asyncio import AsyncSession
from tests.conftest import TestSessionFactory

from app.core.config import BillingConfig
from app.core.exceptions import (
    BadRequestException,
    ConflictException,
    GoneException,
    InvalidRoomStateTransitionException,
    PaymentRequiredException,
    TooManyRequestsException,
    UnauthorizedException,
    UpgradeRequiredException,
)
from app.integrations.appsync import MockAppSyncClient
from app.models.plan import Subscription
from app.models.room import Room
from app.models.user import User
from app.models.wallet import Wallet
from app.repositories.plan_repository import PlanRepository
from app.repositories.room_repository import RoomRepository
from app.repositories.wallet_repository import WalletRepository
from app.schemas.requests.room import (
    CreateRoomRequest,
    HeartbeatRequest,
    JoinRoomRequest,
    RoomStateActionRequest,
    UpdateRoomLanguagesRequest,
    UpdateRoomPermissionsRequest,
)
from app.services.entitlement_guard import EntitlementGuard
from app.services.room_service import (
    LISTENER_PRESENCE_TTL_SECONDS,
    RoomService,
    _require_room_status,
    normalize_room_code,
)
from app.services.wallet_service import WalletService


async def _seed_host(
    db_session: AsyncSession,
    *,
    host_id: str,
    plan_code: str,
    credits: Decimal,
) -> User:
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
            promo_credits=credits,
            plan_credits=Decimal("0.00"),
            topup_credits=Decimal("0.00"),
        )
    )
    await db_session.flush()
    return user


async def test_room_service_preflight_entitlements_and_balance(db_session: AsyncSession) -> None:
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    appsync = MockAppSyncClient()
    plan_repo = PlanRepository(db_session)
    service = RoomService(
        room_repo=RoomRepository(db_session),
        wallet_repo=WalletRepository(db_session),
        entitlement_guard=EntitlementGuard(plan_repo=plan_repo, redis_client=redis),
        redis_client=redis,
        appsync_client=appsync,
    )

    free_host = await _seed_host(
        db_session, host_id="host-free-1", plan_code="FREE", credits=Decimal("200.00")
    )

    # FREE plan blocks BROADCAST mode
    with pytest.raises(UpgradeRequiredException) as exc_mode:
        await service.create_room(
            free_host,
            CreateRoomRequest(
                title="Blocked Broadcast",
                mode="BROADCAST",
                sourceLang="vi-VN",
                targetLangs=["en-US"],
            ),
        )
    assert exc_mode.value.details["requiredPlan"] == "PRO"

    # FREE plan blocks room passcode
    with pytest.raises(UpgradeRequiredException):
        await service.create_room(
            free_host,
            CreateRoomRequest(
                title="Passcode Blocked",
                mode="1_ON_1",
                sourceLang="vi-VN",
                targetLangs=["en-US"],
                passcode="1234",
            ),
        )

    # FREE plan creates 1_ON_1 room in IDLE lobby with flat time-based burn rate (multiplier=1)
    created = await service.create_room(
        free_host,
        CreateRoomRequest(
            title="1-on-1 Free Lobby",
            mode="1_ON_1",
            sourceLang="vi-VN",
            targetLangs=["en-US"],
        ),
    )
    assert created.status == "IDLE"
    assert created.duplex_routing.enabled is True
    assert created.duplex_routing.burn_rate_multiplier == 1
    assert created.estimated_burn_rate_per_min_credits == Decimal("5.00")
    assert created.max_duration_minutes == 15

    # Concurrent room cap (FREE maxConcurrentRooms = 1) blocks opening a second room
    with pytest.raises(UpgradeRequiredException) as exc_conc:
        await service.create_room(
            free_host,
            CreateRoomRequest(
                title="Second Room",
                mode="1_ON_1",
                sourceLang="vi-VN",
                targetLangs=["en-US"],
            ),
        )
    assert exc_conc.value.details["feature"] == "maxConcurrentRooms"

    # Insufficient balance (< 10 minutes estimate) raises 402 PaymentRequiredException
    broke_host = await _seed_host(
        db_session, host_id="host-broke-1", plan_code="PRO", credits=Decimal("10.00")
    )
    with pytest.raises(PaymentRequiredException):
        await service.create_room(
            broke_host,
            CreateRoomRequest(
                title="Not Enough Credits",
                mode="BROADCAST",
                sourceLang="vi-VN",
                targetLangs=["en-US"],
            ),
        )

    await redis.aclose()


async def test_room_service_guest_join_presence_pruning_and_hot_config(
    db_session: AsyncSession,
) -> None:
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    appsync = MockAppSyncClient()
    plan_repo = PlanRepository(db_session)
    service = RoomService(
        room_repo=RoomRepository(db_session),
        wallet_repo=WalletRepository(db_session),
        entitlement_guard=EntitlementGuard(plan_repo=plan_repo, redis_client=redis),
        redis_client=redis,
        appsync_client=appsync,
    )

    pro_host = await _seed_host(
        db_session, host_id="host-pro-1", plan_code="BUSINESS", credits=Decimal("1000.00")
    )
    room = await service.create_room(
        pro_host,
        CreateRoomRequest(
            title="AI Keynote",
            mode="BROADCAST",
            sourceLang="vi-VN",
            targetLangs=["en-US", "ja-JP"],
            passcode="9876",
            allowListenerDownload=True,
        ),
    )

    # QR generation (SVG and PNG)
    svg_bytes, svg_mime = await service.generate_room_qr(pro_host, room.room_id, fmt="svg")
    assert svg_mime == "image/svg+xml"
    assert b"<svg" in svg_bytes
    png_bytes, png_mime = await service.generate_room_qr(pro_host, room.room_id, fmt="png")
    assert png_mime == "image/png"
    assert png_bytes.startswith(b"\x89PNG")

    # Normalize room code works without hyphen
    compact_code = room.room_code.replace("-", "")
    assert normalize_room_code(compact_code) == room.room_code
    checked = await service.check_room_code(compact_code)
    assert checked.requires_passcode is True

    # Wrong passcode rejected
    with pytest.raises(UnauthorizedException):
        await service.join_room(
            JoinRoomRequest(roomCode=compact_code, passcode="0000", displayName="Minh")
        )

    # Valid join + heartbeat enabling TTS
    joined = await service.join_room(
        JoinRoomRequest(
            roomCode=compact_code,
            passcode="9876",
            displayName="Minh",
            preferredLang="ja-JP",
        )
    )
    assert joined.preferred_lang == "ja-JP"
    hb = await service.listener_heartbeat(
        room_id=room.room_id,
        listener_id=joined.listener_id,
        display_name="Minh",
        default_lang="ja-JP",
        payload=HeartbeatRequest(preferredLang="ja-JP", ttsEnabled=True),
    )
    assert hb.active_listeners == 1
    assert await redis.hget(f"room:{{{room.room_id}}}:tts_count", "ja-JP") == "1"

    # Simulate stale listener (> 45s old) -> automatically pruned & tts_count decremented to 0
    stale_ts = time.time() - (LISTENER_PRESENCE_TTL_SECONDS + 10)
    await redis.zadd(f"room:{{{room.room_id}}}:listeners", {joined.listener_id: stale_ts})
    refreshed_detail = await service.get_room_detail(room.room_id, host_id=pro_host.id)
    assert refreshed_detail.active_listeners == 0
    assert await redis.hget(f"room:{{{room.room_id}}}:tts_count", "ja-JP") == "0"

    # Hot-update languages & permissions -> synced to Redis + AppSync CONFIG_UPDATED
    updated_langs = await service.update_languages(
        pro_host,
        room.room_id,
        UpdateRoomLanguagesRequest(targetLangs=["en-US", "ja-JP", "ko-KR"]),
    )
    assert updated_langs.target_langs == ["en-US", "ja-JP", "ko-KR"]
    assert json.loads(await redis.get(f"room:{{{room.room_id}}}:active_target_langs")) == [
        "en-US",
        "ja-JP",
        "ko-KR",
    ]

    updated_perm = await service.update_permissions(
        pro_host,
        room.room_id,
        UpdateRoomPermissionsRequest(allowListenerDownload=False),
    )
    assert updated_perm.allow_listener_download is False
    assert any(ev["eventType"] == "CONFIG_UPDATED" for ev in appsync.published_events)

    # State machine: IDLE -> START -> PAUSE -> RESUME -> END_ROOM
    started = await service.transition_state(
        pro_host, room.room_id, RoomStateActionRequest(action="START")
    )
    assert started.status == "ACTIVE"
    assert started.started_at is not None

    # Config is locked once the session has started (ACTIVE and later PAUSED)
    with pytest.raises(ConflictException, match="locked"):
        await service.update_languages(
            pro_host, room.room_id, UpdateRoomLanguagesRequest(targetLangs=["en-US"])
        )
    with pytest.raises(ConflictException, match="locked"):
        await service.update_permissions(
            pro_host, room.room_id, UpdateRoomPermissionsRequest(allowListenerDownload=True)
        )

    with pytest.raises(BadRequestException):
        await service.transition_state(
            pro_host, room.room_id, RoomStateActionRequest(action="START")
        )

    paused = await service.transition_state(
        pro_host, room.room_id, RoomStateActionRequest(action="PAUSE")
    )
    assert paused.status == "PAUSED"
    with pytest.raises(ConflictException, match="locked"):
        await service.update_languages(
            pro_host, room.room_id, UpdateRoomLanguagesRequest(targetLangs=["en-US"])
        )

    resumed = await service.transition_state(
        pro_host, room.room_id, RoomStateActionRequest(action="RESUME")
    )
    assert resumed.status == "ACTIVE"

    ended = await service.transition_state(
        pro_host, room.room_id, RoomStateActionRequest(action="END_ROOM")
    )
    assert ended.status == "ENDED"
    assert ended.ended_at is not None
    with pytest.raises(ConflictException, match="locked"):
        await service.update_languages(
            pro_host, room.room_id, UpdateRoomLanguagesRequest(targetLangs=["en-US"])
        )
    with pytest.raises(ConflictException, match="locked"):
        await service.update_permissions(
            pro_host, room.room_id, UpdateRoomPermissionsRequest(allowListenerDownload=True)
        )
    assert any(ev["eventType"] == "ROOM_ENDED" for ev in appsync.published_events)

    # Capacity limit test on a fresh FREE room (maxListeners = 2 -> 429 TooManyRequestsException)
    free_host = await _seed_host(
        db_session, host_id="host-free-cap", plan_code="FREE", credits=Decimal("200.00")
    )
    free_room = await service.create_room(
        free_host,
        CreateRoomRequest(
            title="Cap Test",
            mode="1_ON_1",
            sourceLang="vi-VN",
            targetLangs=["en-US"],
        ),
    )
    g1 = await service.join_room(JoinRoomRequest(roomCode=free_room.room_code, displayName="G1"))
    await service.join_room(JoinRoomRequest(roomCode=free_room.room_code, displayName="G2"))
    with pytest.raises(TooManyRequestsException):
        await service.join_room(JoinRoomRequest(roomCode=free_room.room_code, displayName="G3"))

    # FREE room heartbeat must not increment tts_count even if client asks ttsEnabled=True
    await service.listener_heartbeat(
        room_id=free_room.room_id,
        listener_id=g1.listener_id,
        display_name="G1",
        default_lang="en-US",
        payload=HeartbeatRequest(preferredLang="en-US", ttsEnabled=True),
    )
    assert await redis.hget(f"room:{{{free_room.room_id}}}:tts_count", "en-US") is None

    # Invalid preferredLang in heartbeat is rejected with 400
    with pytest.raises(BadRequestException):
        await service.listener_heartbeat(
            room_id=free_room.room_id,
            listener_id=g1.listener_id,
            display_name="G1",
            default_lang="en-US",
            payload=HeartbeatRequest(preferredLang="xx-ZZ"),
        )

    # Check/Join ended room returns 410 GoneException
    with pytest.raises(GoneException):
        await service.check_room_code(room.room_code)
    with pytest.raises(GoneException):
        await service.join_room(JoinRoomRequest(roomCode=room.room_code, displayName="Late"))

    # FREE 15-minute duration cap blocks RESUME once 900s accumulated
    await service.transition_state(
        free_host, free_room.room_id, RoomStateActionRequest(action="START")
    )
    await service.transition_state(
        free_host, free_room.room_id, RoomStateActionRequest(action="PAUSE")
    )
    room_row = await RoomRepository(db_session).get_by_id(free_room.room_id)
    assert room_row is not None
    room_row.total_duration_sec = 900
    await db_session.flush()
    with pytest.raises(BadRequestException, match="15-minute limit"):
        await service.transition_state(
            free_host, free_room.room_id, RoomStateActionRequest(action="RESUME")
        )

    # RESUME also enforces minimum 5-minute balance (402 PaymentRequiredException)
    room_row.total_duration_sec = 60
    wallet_row = await WalletRepository(db_session).get_by_host_id(free_host.id)
    assert wallet_row is not None
    wallet_row.promo_credits = Decimal("10.00")
    await db_session.flush()
    with pytest.raises(PaymentRequiredException):
        await service.transition_state(
            free_host, free_room.room_id, RoomStateActionRequest(action="RESUME")
        )

    await redis.aclose()


async def test_room_state_transitions_keep_live_transcript_alive(db_session: AsyncSession) -> None:
    # A long PAUSE or the gap before the S3 export must not let the only copy of the
    # transcript expire, so every transition (incl. END_ROOM) refreshes it to 12h.
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    service = RoomService(
        room_repo=RoomRepository(db_session),
        wallet_repo=WalletRepository(db_session),
        entitlement_guard=EntitlementGuard(
            plan_repo=PlanRepository(db_session), redis_client=redis
        ),
        redis_client=redis,
        appsync_client=MockAppSyncClient(),
    )
    host = await _seed_host(
        db_session, host_id="host-ttl", plan_code="PRO", credits=Decimal("500.00")
    )
    room = await service.create_room(
        host,
        CreateRoomRequest(
            title="TTL Room", mode="1_ON_1", sourceLang="vi-VN", targetLangs=["en-US"]
        ),
    )
    key = f"room:{{{room.room_id}}}:transcript_log"
    legacy_key = f"room:{{{room.room_id}}}:live_transcripts"
    await redis.zadd(key, {json.dumps({"segmentId": "seg-1", "seqStart": 1}): 1})
    await redis.rpush(legacy_key, json.dumps({"segmentId": "seg-1", "seqStart": 1}))

    for action in ("START", "PAUSE", "RESUME", "END_ROOM"):
        await redis.expire(key, 30)
        await redis.expire(legacy_key, 30)
        await service.transition_state(host, room.room_id, RoomStateActionRequest(action=action))
        assert await redis.ttl(key) > 43000, action
        assert await redis.ttl(legacy_key) > 43000, action
        if action in ("START", "RESUME"):
            assert await redis.exists(f"wallet:{{{host.id}}}:credits") == 1
            assert await redis.sismember(f"wallet:{{{host.id}}}:active_rooms", room.room_id) == 1
        elif action == "END_ROOM":
            assert await redis.hget(f"room:{{{room.room_id}}}:state", "status") == "ENDED"
            assert await redis.ttl(f"room:{{{room.room_id}}}:state") > 0

    assert await redis.zcard(key) == 1
    assert await redis.llen(legacy_key) == 1
    await redis.aclose()


@pytest.mark.parametrize(
    ("status", "expected", "action"),
    [("ACTIVE", "IDLE", "START"), ("IDLE", "ACTIVE", "PAUSE"), ("ACTIVE", "PAUSED", "RESUME")],
)
def test_require_room_status_rejects_unexpected_status(
    status: str, expected: str, action: str
) -> None:
    with pytest.raises(InvalidRoomStateTransitionException) as exc_info:
        _require_room_status(Room(status=status), expected, action)
    assert str(exc_info.value.message) == (
        f"Cannot {action} room from status '{status}'; expected '{expected}'"
    )


def test_require_room_status_accepts_expected_status() -> None:
    _require_room_status(Room(status="PAUSED"), "PAUSED", "RESUME")


async def test_room_start_reseeds_live_wallet_when_its_snapshot_missed_a_grant(
    db_session: AsyncSession,
) -> None:
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    service = RoomService(
        room_repo=RoomRepository(db_session),
        wallet_repo=WalletRepository(db_session),
        entitlement_guard=EntitlementGuard(
            plan_repo=PlanRepository(db_session), redis_client=redis
        ),
        redis_client=redis,
        appsync_client=MockAppSyncClient(),
    )
    host = await _seed_host(
        db_session, host_id="host-seed-race", plan_code="PRO", credits=Decimal("500.00")
    )
    room = await service.create_room(
        host,
        CreateRoomRequest(
            title="Seed Race", mode="1_ON_1", sourceLang="vi-VN", targetLangs=["en-US"]
        ),
    )
    await db_session.commit()
    # This session still caches the pre-grant wallet row.
    cached = await WalletRepository(db_session).get_by_host_id(host.id)
    assert cached is not None

    # A webhook commits a top-up in its own session while no room is live yet, so its
    # Redis delta can only leave a seed floor behind.
    async with TestSessionFactory() as webhook_db:
        webhook_wallets = WalletService(
            wallet_repo=WalletRepository(session=webhook_db), redis_client=redis
        )
        granted = await webhook_wallets.grant_bucket_credits(
            host_id=host.id,
            bucket="TOPUP",
            amount=Decimal("50.00"),
            event_type="GRANT_TOPUP",
            reference_id="seed_race_topup",
            description="Seed race top-up",
        )
        await webhook_db.commit()
        await webhook_wallets.credit_redis_wallet_delta_if_active(
            granted, "TOPUP", Decimal("50.00")
        )

    await service.transition_state(host, room.room_id, RoomStateActionRequest(action="START"))

    live = await redis.hgetall(f"wallet:{{{host.id}}}:credits")
    assert Decimal(live["topup"]) == Decimal(granted.topup_credits)
    assert Decimal(live["total"]) == Decimal(granted.total_credits)
    assert live["version"] == str(granted.version)
    await redis.aclose()


@pytest.mark.asyncio
async def test_system_pause_records_paused_at_and_broadcasts_reason(
    db_session: AsyncSession,
) -> None:
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    appsync = MockAppSyncClient()
    service = RoomService(
        room_repo=RoomRepository(db_session),
        wallet_repo=WalletRepository(db_session),
        entitlement_guard=EntitlementGuard(
            plan_repo=PlanRepository(db_session), redis_client=redis
        ),
        redis_client=redis,
        appsync_client=appsync,
    )
    host = await _seed_host(
        db_session, host_id="host_offline_pause", plan_code="PRO", credits=Decimal("500.00")
    )
    created = await service.create_room(
        host,
        CreateRoomRequest(
            title="Offline Pause Room", mode="1_ON_1", sourceLang="vi-VN", targetLangs=["en-US"]
        ),
    )
    await service.transition_state(host, created.room_id, RoomStateActionRequest(action="START"))

    before_ms = int(time.time() * 1000) - 1
    await service.transition_state(
        host,
        created.room_id,
        RoomStateActionRequest(action="PAUSE"),
        reason="SPEAKER_OFFLINE",
    )

    paused_at = await redis.hget(f"room:{{{created.room_id}}}:state", "pausedAtMs")
    assert paused_at is not None and int(paused_at) >= before_ms
    pause_events = [
        ev["payload"] for ev in appsync.published_events if ev["eventType"] == "ROOM_STATE_CHANGED"
    ]
    assert pause_events[-1]["status"] == "PAUSED"
    assert pause_events[-1]["reason"] == "SPEAKER_OFFLINE"

    # A Host-initiated PAUSE carries no reason.
    await service.transition_state(host, created.room_id, RoomStateActionRequest(action="RESUME"))
    await service.transition_state(host, created.room_id, RoomStateActionRequest(action="PAUSE"))
    pause_events = [
        ev["payload"] for ev in appsync.published_events if ev["eventType"] == "ROOM_STATE_CHANGED"
    ]
    assert "reason" not in pause_events[-1]
    # The speaker never came back in between: the first PAUSE still bounds the backfill.
    state_key = f"room:{{{created.room_id}}}:state"
    assert await redis.hget(state_key, "pausedAtMs") == paused_at

    # Once the speaker is seen online after that PAUSE, the next PAUSE replaces it.
    await redis.hset(state_key, "pausedAtMs", "1000")
    await redis.hset(f"room:{{{created.room_id}}}:ingest_state", "ingest_seen_at_ms", "2000")
    await service.transition_state(host, created.room_id, RoomStateActionRequest(action="RESUME"))
    await service.transition_state(host, created.room_id, RoomStateActionRequest(action="PAUSE"))
    assert int(await redis.hget(state_key, "pausedAtMs")) >= before_ms
    await redis.aclose()


@pytest.mark.asyncio
async def test_transition_state_acquires_row_lock_and_pops_segment_atomically(
    db_session: AsyncSession,
) -> None:
    from datetime import UTC, datetime, timedelta
    from typing import Any
    from unittest.mock import AsyncMock

    from app.core.exceptions import RoomAlreadyEndedActionException
    from app.services.room_service import _LUA_HGET_AND_HDEL

    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    service = RoomService(
        room_repo=RoomRepository(db_session),
        wallet_repo=WalletRepository(db_session),
        entitlement_guard=EntitlementGuard(
            plan_repo=PlanRepository(db_session), redis_client=redis
        ),
        redis_client=redis,
        appsync_client=MockAppSyncClient(),
    )
    host = await _seed_host(
        db_session, host_id="host_row_lock", plan_code="PRO", credits=Decimal("500.00")
    )
    created = await service.create_room(
        host,
        CreateRoomRequest(
            title="Row Lock Room",
            mode="1_ON_1",
            sourceLang="vi-VN",
            targetLangs=["en-US"],
        ),
    )

    for_update_calls: list[str] = []
    real_get_for_update = service.room_repo.get_by_id_for_update

    async def _spy_for_update(room_id: str) -> Room | None:
        for_update_calls.append(room_id)
        return await real_get_for_update(room_id)

    service.room_repo.get_by_id_for_update = _spy_for_update  # type: ignore[method-assign]

    await service.transition_state(host, created.room_id, RoomStateActionRequest(action="START"))
    assert for_update_calls == [created.room_id]

    # Seed segmentStartedAt 120s in the past and verify PAUSE pops it atomically once.
    past = datetime.now(UTC) - timedelta(seconds=120)
    await redis.hset(
        f"room:{{{created.room_id}}}:state",
        "segmentStartedAt",
        str(past.timestamp()),
    )
    paused = await service.transition_state(
        host, created.room_id, RoomStateActionRequest(action="PAUSE")
    )
    assert len(for_update_calls) == 2
    assert 119 <= paused.total_duration_sec <= 122
    assert await redis.hget(f"room:{{{created.room_id}}}:state", "segmentStartedAt") is None

    # Second consume of the same segment must not double-count total_duration_sec.
    second_elapsed = await service._consume_active_segment_seconds(
        created.room_id,
        datetime.now(UTC),
        fallback_start=past,
        already_accumulated_sec=paused.total_duration_sec,
    )
    assert second_elapsed <= 1

    # Ending a PAUSED room preserves total_duration_sec; a second END_ROOM is rejected.
    ended = await service.transition_state(
        host, created.room_id, RoomStateActionRequest(action="END_ROOM")
    )
    assert len(for_update_calls) == 3
    assert ended.status == "ENDED"
    assert ended.total_duration_sec == paused.total_duration_sec
    with pytest.raises(RoomAlreadyEndedActionException):
        await service.transition_state(
            host, created.room_id, RoomStateActionRequest(action="END_ROOM")
        )
    await redis.aclose()

    # Verify Lua eval path (including bytes decode) and error handling
    from redis.exceptions import RedisError, ResponseError

    mock_redis: Any = AsyncMock()
    mock_redis.eval = AsyncMock(return_value=b"1700000000.5")
    lua_service = RoomService(
        room_repo=service.room_repo,
        wallet_repo=service.wallet_repo,
        entitlement_guard=service.entitlement_guard,
        redis_client=mock_redis,
    )
    popped = await lua_service._pop_room_state_field("rm_lua_pop", "segmentStartedAt")
    assert popped == "1700000000.5"
    mock_redis.eval.assert_awaited_once_with(
        _LUA_HGET_AND_HDEL,
        1,
        "room:{rm_lua_pop}:state",
        "segmentStartedAt",
    )

    mock_redis.eval = AsyncMock(side_effect=ResponseError("WRONGTYPE wrong kind"))
    assert await lua_service._pop_room_state_field("rm_lua_pop", "segmentStartedAt") is None

    mock_redis.eval = AsyncMock(side_effect=RedisError("redis down"))
    assert await lua_service._pop_room_state_field("rm_lua_pop", "segmentStartedAt") is None

    no_redis_service = RoomService(
        room_repo=service.room_repo,
        wallet_repo=service.wallet_repo,
        entitlement_guard=service.entitlement_guard,
        redis_client=None,
    )
    assert await no_redis_service._pop_room_state_field("rm_lua_pop", "segmentStartedAt") is None


@pytest.mark.asyncio
async def test_end_room_skips_redis_wallet_release_while_ws_owner_lock_is_held(
    db_session: AsyncSession,
) -> None:
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    service = RoomService(
        room_repo=RoomRepository(db_session),
        wallet_repo=WalletRepository(db_session),
        entitlement_guard=EntitlementGuard(
            plan_repo=PlanRepository(db_session), redis_client=redis
        ),
        redis_client=redis,
        appsync_client=MockAppSyncClient(),
    )
    host = await _seed_host(
        db_session, host_id="host_end_owner", plan_code="PRO", credits=Decimal("500.00")
    )
    room_with_ws = await service.create_room(
        host,
        CreateRoomRequest(
            title="WS Owned Room",
            mode="1_ON_1",
            sourceLang="vi-VN",
            targetLangs=["en-US"],
        ),
    )
    await service.transition_state(
        host, room_with_ws.room_id, RoomStateActionRequest(action="START")
    )
    await redis.set(f"room:{{{room_with_ws.room_id}}}:ingest_owner", "owner-1")

    await service.transition_state(
        host, room_with_ws.room_id, RoomStateActionRequest(action="END_ROOM")
    )
    # WS owner lock present -> live wallet and active_rooms stay until RoomBillingSession.release()
    assert await redis.exists(f"wallet:{{{host.id}}}:credits") == 1
    assert await redis.sismember(f"wallet:{{{host.id}}}:active_rooms", room_with_ws.room_id) == 1

    # Room without WS owner lock -> REST END_ROOM releases wallet immediately
    room_no_ws = await service.create_room(
        host,
        CreateRoomRequest(
            title="No WS Room",
            mode="1_ON_1",
            sourceLang="vi-VN",
            targetLangs=["en-US"],
        ),
    )
    await service.transition_state(host, room_no_ws.room_id, RoomStateActionRequest(action="START"))
    await redis.srem(f"wallet:{{{host.id}}}:active_rooms", room_with_ws.room_id)
    await service.transition_state(
        host, room_no_ws.room_id, RoomStateActionRequest(action="END_ROOM")
    )
    assert await redis.exists(f"wallet:{{{host.id}}}:credits") == 0
    await redis.aclose()


@pytest.mark.asyncio
async def test_free_plan_15min_cap_across_multiple_pause_resume_cycles(
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """FREE 15-min (900s) cap accumulates only active segments across PAUSE -> RESUME cycles."""
    from datetime import UTC, datetime, timedelta

    from tests.conftest import TestSessionFactory

    from app.core.exceptions import RoomDurationLimitReachedException
    from app.services.billing_engine import RoomBillingSession

    host = await _seed_host(
        db_session, host_id="host-free-cap", plan_code="FREE", credits=Decimal("500.00")
    )
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    appsync = MockAppSyncClient()
    plan_repo = PlanRepository(db_session)
    service = RoomService(
        room_repo=RoomRepository(db_session),
        wallet_repo=WalletRepository(db_session),
        entitlement_guard=EntitlementGuard(plan_repo=plan_repo, redis_client=redis),
        redis_client=redis,
        appsync_client=appsync,
    )

    created = await service.create_room(
        host,
        CreateRoomRequest(
            title="Free Cap Test",
            mode="1_ON_1",
            sourceLang="en-US",
            targetLangs=["vi-VN"],
        ),
    )
    assert created.max_duration_minutes == 15

    clock = {"now": datetime(2026, 12, 5, 10, 0, 0, tzinfo=UTC), "mono": 1000.0}

    class _FakeDatetime(datetime):
        @classmethod
        def now(cls, tz: object = None) -> datetime:  # type: ignore[override]
            return clock["now"]

    monkeypatch.setattr("app.services.room_service.datetime", _FakeDatetime)
    monkeypatch.setattr("app.services.billing_engine.time.monotonic", lambda: clock["mono"])

    # Segment 1: 400s active -> PAUSE -> 600s paused gap -> RESUME allowed (400 < 900).
    await service.transition_state(host, created.room_id, RoomStateActionRequest(action="START"))
    clock["now"] += timedelta(seconds=400)
    await service.transition_state(host, created.room_id, RoomStateActionRequest(action="PAUSE"))
    clock["now"] += timedelta(seconds=600)  # Paused time must NOT count toward 900s cap.
    await service.transition_state(host, created.room_id, RoomStateActionRequest(action="RESUME"))

    # Segment 2: +400s active (total 800s) -> PAUSE -> RESUME allowed (800 < 900).
    clock["now"] += timedelta(seconds=400)
    await service.transition_state(host, created.room_id, RoomStateActionRequest(action="PAUSE"))
    clock["now"] += timedelta(seconds=600)
    await service.transition_state(host, created.room_id, RoomStateActionRequest(action="RESUME"))

    # Mid-segment WS billing tick starting at prior=800s hits DURATION_LIMIT at active second 100.
    billing = RoomBillingSession(
        room_id=created.room_id,
        host_id=host.id,
        redis_client=redis,
        session_factory=TestSessionFactory,
        baseline_burn_rate_per_min=Decimal("1.00"),
        max_duration_seconds=15 * 60,
        prior_duration_seconds=800,
    )
    await billing.initialize(
        promo_credits=Decimal("100.00"),
        plan_credits=Decimal("0.00"),
        topup_credits=Decimal("0.00"),
        version=0,
    )
    clock["mono"] += 99.0
    tick_before = await billing.tick_once()
    assert tick_before["warningLevel"] != "QUOTA_EXHAUSTED"

    clock["mono"] += 1.0
    final_tick = await billing.tick_once()
    assert final_tick["warningLevel"] == "QUOTA_EXHAUSTED"
    assert billing.exhausted_reason == "DURATION_LIMIT"

    # Segment 3: +100s active (total 900s) -> PAUSE -> RESUME blocked at 900s.
    clock["now"] += timedelta(seconds=100)
    await service.transition_state(host, created.room_id, RoomStateActionRequest(action="PAUSE"))
    with pytest.raises(RoomDurationLimitReachedException):
        await service.transition_state(
            host, created.room_id, RoomStateActionRequest(action="RESUME")
        )

    await redis.aclose()


class _RecordingSubtitlePublisher:
    """Captures room events RoomService sends over the subtitle bus."""

    def __init__(self, *, fail: bool = False) -> None:
        self.room_events: list[tuple[str, dict[str, object]]] = []
        self._fail = fail

    async def publish_segment(
        self, room_id: str, target_lang: str, payload: dict[str, object]
    ) -> None:
        raise AssertionError("RoomService never publishes subtitle segments")

    async def publish_room_event(self, room_id: str, payload: dict[str, object]) -> None:
        if self._fail:
            raise RuntimeError("bus down")
        self.room_events.append((room_id, payload))


@pytest.mark.parametrize("bus_fails", [False, True])
async def test_room_events_reach_subtitle_bus_and_appsync(
    db_session: AsyncSession, bus_fails: bool
) -> None:
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    appsync = MockAppSyncClient()
    publisher = _RecordingSubtitlePublisher(fail=bus_fails)
    service = RoomService(
        room_repo=RoomRepository(db_session),
        wallet_repo=WalletRepository(db_session),
        entitlement_guard=EntitlementGuard(
            plan_repo=PlanRepository(db_session), redis_client=redis
        ),
        redis_client=redis,
        appsync_client=appsync,
        subtitle_publisher=publisher,  # type: ignore[arg-type]
    )

    await service._broadcast_room_event(
        "rm_bus", event_type="ROOM_ENDED", payload={"status": "ENDED"}
    )

    if bus_fails:
        assert publisher.room_events == []
    else:
        # Listeners on every ECS task get the event, tagged like ingest control events.
        assert publisher.room_events == [
            ("rm_bus", {"event": "ROOM_ENDED", "roomId": "rm_bus", "status": "ENDED"})
        ]
    # A bus failure never blocks the AppSync publish.
    assert len(appsync.published_events) == 1
    assert appsync.published_events[0]["eventType"] == "ROOM_ENDED"
    assert appsync.published_events[0]["channel"].startswith("/rooms/rm_bus/")
    assert appsync.published_events[0]["channel"].endswith("/control")
    assert appsync.published_events[0]["channel"] != "/rooms/rm_bus/control"
    await redis.aclose()


def test_room_service_defaults_to_the_in_process_subtitle_publisher(
    db_session: AsyncSession,
) -> None:
    from app.ws.subtitle_bus import LocalSubtitlePublisher

    service = RoomService(
        room_repo=RoomRepository(db_session),
        wallet_repo=WalletRepository(db_session),
        entitlement_guard=EntitlementGuard(plan_repo=PlanRepository(db_session)),
    )
    assert isinstance(service.subtitle_publisher, LocalSubtitlePublisher)


async def test_room_ended_is_published_only_after_the_end_is_committed(
    db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    # ROOM_ENDED closes listeners with a non-retryable 4409, so it must never go out for
    # an END that could still roll back.
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    order: list[str] = []

    class _OrderPublisher(_RecordingSubtitlePublisher):
        async def publish_room_event(self, room_id: str, payload: dict[str, object]) -> None:
            order.append(f"publish:{payload['event']}")

    service = RoomService(
        room_repo=RoomRepository(db_session),
        wallet_repo=WalletRepository(db_session),
        entitlement_guard=EntitlementGuard(
            plan_repo=PlanRepository(db_session), redis_client=redis
        ),
        redis_client=redis,
        appsync_client=MockAppSyncClient(),
        subtitle_publisher=_OrderPublisher(),  # type: ignore[arg-type]
    )
    host = await _seed_host(
        db_session, host_id="host-end-order", plan_code="PRO", credits=Decimal("500.00")
    )
    room = await service.create_room(
        host,
        CreateRoomRequest(
            title="Order Room", mode="1_ON_1", sourceLang="vi-VN", targetLangs=["en-US"]
        ),
    )
    await service.transition_state(host, room.room_id, RoomStateActionRequest(action="START"))
    real_commit = db_session.commit

    async def recording_commit() -> None:
        await real_commit()
        order.append("commit")

    monkeypatch.setattr(db_session, "commit", recording_commit)
    order.clear()

    await service.transition_state(host, room.room_id, RoomStateActionRequest(action="END_ROOM"))

    assert "commit" in order
    assert order.index("commit") < order.index("publish:ROOM_ENDED")
    await redis.aclose()


async def _room_with_crashed_ingest_journal(
    db_session: AsyncSession, host_id: str
) -> tuple[RoomService, User, str, fakeredis.aioredis.FakeRedis]:
    """A started room whose ingest task died after journaling 0.55 Cr it never flushed."""
    from datetime import UTC, datetime

    from app.services.billing_engine import RedisWalletLedger
    from app.services.usage_journal import JournalBatch

    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    service = RoomService(
        room_repo=RoomRepository(db_session),
        wallet_repo=WalletRepository(db_session),
        entitlement_guard=EntitlementGuard(
            plan_repo=PlanRepository(db_session), redis_client=redis
        ),
        redis_client=redis,
        appsync_client=MockAppSyncClient(),
    )
    host = await _seed_host(db_session, host_id=host_id, plan_code="PRO", credits=Decimal("500.00"))
    room = await service.create_room(
        host,
        CreateRoomRequest(
            title="Crashed Room", mode="1_ON_1", sourceLang="vi-VN", targetLangs=["en-US"]
        ),
    )
    await service.transition_state(host, room.room_id, RoomStateActionRequest(action="START"))
    now = datetime.now(UTC)
    await RedisWalletLedger(redis).deduct_and_journal(
        host.id,
        room.room_id,
        "crashed-session",
        JournalBatch(
            seq=1,
            started_at=now,
            ended_at=now,
            credits=Decimal("0.55"),
            audio_seconds=Decimal("6.0"),
            mt_chars=0,
            mt_partial_chars=0,
            tts_chars=0,
            listener_seconds=0,
            fanout_events=0,
        ),
    )
    # Each REST request commits its own transaction; the recovery uses its own session.
    await db_session.commit()
    return service, host, room.room_id, redis


async def test_end_room_recovers_usage_a_crashed_ingest_session_journaled(
    db_session: AsyncSession,
) -> None:
    from sqlalchemy import select

    from app.models.plan import CreditLedger
    from app.models.room import UsageLedger

    service, host, room_id, redis = await _room_with_crashed_ingest_journal(
        db_session, "host-end-recover"
    )

    await service.transition_state(host, room_id, RoomStateActionRequest(action="END_ROOM"))

    rows = (
        (await db_session.execute(select(UsageLedger).where(UsageLedger.room_id == room_id)))
        .scalars()
        .all()
    )
    assert [row.credits_deducted for row in rows] == [Decimal("0.55")]
    # The session summary includes the recovered usage.
    summary = (
        await db_session.execute(
            select(CreditLedger).where(
                CreditLedger.reference_id == room_id, CreditLedger.event_type == "ROOM_USAGE"
            )
        )
    ).scalar_one()
    assert summary.credits_delta == Decimal("-0.55")
    await redis.aclose()


async def test_recover_usage_journal_uses_active_billing_config(
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from unittest.mock import AsyncMock

    from sqlalchemy import select

    from app.core.config import BillingConfig
    from app.models.room import UsageLedger

    service, host, room_id, redis = await _room_with_crashed_ingest_journal(
        db_session, "host-recover-pricing"
    )
    custom_pricing = BillingConfig(stt_cogs_usd_per_min=Decimal("0.1200"))
    monkeypatch.setattr(service, "_resolve_billing_config", AsyncMock(return_value=custom_pricing))

    await service.transition_state(host, room_id, RoomStateActionRequest(action="END_ROOM"))
    row = (
        await db_session.execute(select(UsageLedger).where(UsageLedger.room_id == room_id))
    ).scalar_one()
    # 6.0 audio_seconds at $0.1200/min = $0.0120
    assert row.stt_cost == Decimal("0.0120")
    await redis.aclose()


async def test_join_room_returns_appsync_realtime_config_when_configured(
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.core.config import get_settings

    host = await _seed_host(
        db_session, host_id="host-join-rt", plan_code="PRO", credits=Decimal("100.00")
    )
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    service = RoomService(
        room_repo=RoomRepository(db_session),
        wallet_repo=WalletRepository(db_session),
        entitlement_guard=EntitlementGuard(
            plan_repo=PlanRepository(db_session), redis_client=redis
        ),
        redis_client=redis,
        appsync_client=MockAppSyncClient(),
    )
    created = await service.create_room(
        host,
        CreateRoomRequest(
            title="Live Broadcast",
            sourceLang="en-US",
            targetLangs=["vi-VN"],
            mode="BROADCAST",
        ),
    )

    monkeypatch.setenv("APPSYNC_REALTIME_URL", "wss://rt.example.com/event/realtime")
    monkeypatch.setenv("APPSYNC_API_KEY", "da2-test-key")
    get_settings.cache_clear()
    try:
        joined = await service.join_room(
            JoinRoomRequest(
                roomCode=created.room_code,
                displayName="Listener A",
                preferredLang="vi-VN",
            )
        )
        assert joined.realtime is not None
        assert joined.realtime.transport == "appsync"
        assert joined.realtime.realtime_url == "wss://rt.example.com/event/realtime"
        assert joined.realtime.api_key == "da2-test-key"
        secret = await redis.hget(f"room:{{{created.room_id}}}:meta", "channel_secret")
        assert isinstance(secret, str) and len(secret) >= 16
        assert joined.realtime.channel_prefix == f"/rooms/{created.room_id}/{secret}"
    finally:
        monkeypatch.delenv("APPSYNC_REALTIME_URL", raising=False)
        monkeypatch.delenv("APPSYNC_API_KEY", raising=False)
        get_settings.cache_clear()
        await redis.aclose()


async def test_join_room_omits_realtime_when_appsync_publisher_is_noop(
    db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.core.config import get_settings
    from app.integrations.appsync import NoOpAppSyncClient

    host = await _seed_host(
        db_session, host_id="host-join-noop", plan_code="PRO", credits=Decimal("100.00")
    )
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    service = RoomService(
        room_repo=RoomRepository(db_session),
        wallet_repo=WalletRepository(db_session),
        entitlement_guard=EntitlementGuard(
            plan_repo=PlanRepository(db_session), redis_client=redis
        ),
        redis_client=redis,
        appsync_client=NoOpAppSyncClient(),
    )
    created = await service.create_room(
        host,
        CreateRoomRequest(
            title="NoOp AppSync Room",
            sourceLang="en-US",
            targetLangs=["vi-VN"],
            mode="BROADCAST",
        ),
    )

    monkeypatch.setenv("APPSYNC_REALTIME_URL", "wss://rt.example.com/event/realtime")
    monkeypatch.setenv("APPSYNC_API_KEY", "da2-test-key")
    get_settings.cache_clear()
    try:
        joined = await service.join_room(
            JoinRoomRequest(
                roomCode=created.room_code,
                displayName="Listener NoOp",
                preferredLang="vi-VN",
            )
        )
        assert joined.realtime is None
    finally:
        monkeypatch.delenv("APPSYNC_REALTIME_URL", raising=False)
        monkeypatch.delenv("APPSYNC_API_KEY", raising=False)
        get_settings.cache_clear()
        await redis.aclose()


async def _usage_rows_for(db_session: AsyncSession, room_id: str) -> list[Decimal]:
    from sqlalchemy import select

    from app.models.room import UsageLedger

    rows = await db_session.execute(
        select(UsageLedger.credits_deducted).where(UsageLedger.room_id == room_id)
    )
    return list(rows.scalars())


async def test_end_room_right_after_a_crash_recovers_despite_the_stale_owner_lock(
    db_session: AsyncSession,
) -> None:
    from app.services.usage_journal import usage_journal_key

    service, host, room_id, redis = await _room_with_crashed_ingest_journal(
        db_session, "host-end-stale-owner"
    )
    # The dead task's ingest_owner lock outlives it by up to 15s.
    await redis.set(f"room:{{{room_id}}}:ingest_owner", "dead-task")

    await service.transition_state(host, room_id, RoomStateActionRequest(action="END_ROOM"))

    assert await _usage_rows_for(db_session, room_id) == [Decimal("0.55")]
    assert not await redis.exists(usage_journal_key(host.id, room_id))
    await redis.aclose()


async def test_end_room_still_ends_when_journal_recovery_fails(
    db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    from redis.exceptions import ConnectionError as RedisConnectionError

    from app.services.usage_journal import UsageJournal

    service, host, room_id, redis = await _room_with_crashed_ingest_journal(
        db_session, "host-end-redis-down"
    )

    async def _redis_down(*_args: object, **_kwargs: object) -> bool:
        raise RedisConnectionError("redis unavailable")

    monkeypatch.setattr(UsageJournal, "has_unflushed", _redis_down)

    # The request session (and the host loaded in it) is untouched by the failed recovery.
    ended = await service.transition_state(host, room_id, RoomStateActionRequest(action="END_ROOM"))

    assert ended.status == "ENDED"
    assert await _usage_rows_for(db_session, room_id) == []
    await redis.aclose()


async def test_end_room_succeeds_when_another_task_committed_the_claim_first(
    db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.services.billing_engine import commit_journal_claim
    from app.services.usage_journal import UsageJournal

    service, host, room_id, redis = await _room_with_crashed_ingest_journal(
        db_session, "host-end-race"
    )
    # The room's new ingest session claimed and committed the journal but has not acked yet.
    journal = UsageJournal(redis)
    claim = await journal.claim(host.id, room_id)
    assert claim is not None
    real_ack = UsageJournal.ack
    monkeypatch.setattr(UsageJournal, "ack", lambda *_args, **_kwargs: _noop())
    await commit_journal_claim(
        journal,
        TestSessionFactory,
        claim,
        host_id=host.id,
        room_id=room_id,
        pricing=BillingConfig(),
        cap_to_balance=True,
    )
    monkeypatch.setattr(UsageJournal, "ack", real_ack)

    ended = await service.transition_state(host, room_id, RoomStateActionRequest(action="END_ROOM"))

    assert ended.status == "ENDED"
    assert await _usage_rows_for(db_session, room_id) == [Decimal("0.55")]
    await redis.aclose()


async def _noop() -> None:
    return None


async def test_end_room_creates_transcript_outbox_and_returns_pending_status(
    db_session: AsyncSession,
) -> None:
    from datetime import UTC, datetime

    from sqlalchemy import select

    from app.models.room import RoomTranscript

    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    service = RoomService(
        room_repo=RoomRepository(db_session),
        wallet_repo=WalletRepository(db_session),
        entitlement_guard=EntitlementGuard(
            plan_repo=PlanRepository(db_session), redis_client=redis
        ),
        redis_client=redis,
        appsync_client=MockAppSyncClient(),
    )
    host = await _seed_host(
        db_session, host_id="host-outbox-end", plan_code="PRO", credits=Decimal("200.00")
    )
    created = await service.create_room(
        host,
        CreateRoomRequest(
            title="Outbox Room",
            mode="BROADCAST",
            sourceLang="en-US",
            targetLangs=["vi-VN"],
        ),
    )
    assert created.transcript_status == "NONE"

    ended = await service.transition_state(
        host, created.room_id, RoomStateActionRequest(action="END_ROOM")
    )
    assert ended.status == "ENDED"
    assert ended.transcript_status == "PENDING"

    row = (
        await db_session.execute(
            select(RoomTranscript).where(RoomTranscript.room_id == created.room_id)
        )
    ).scalar_one()
    assert row.export_status == "PENDING"
    assert row.expires_at is not None
    assert (row.expires_at.replace(tzinfo=UTC) - datetime.now(UTC)).days >= 29
    await redis.aclose()


@pytest.mark.parametrize(
    ("export_status", "attempts", "has_retry", "expected"),
    [
        (None, 0, False, "NONE"),
        ("PENDING", 0, False, "PENDING"),
        ("PROCESSING", 1, False, "PENDING"),
        ("FAILED", 1, True, "PENDING"),
        ("FAILED", 5, True, "FAILED"),
        ("FAILED", 1, False, "FAILED"),
        ("READY", 1, False, "READY"),
        ("DELETED", 1, False, "DELETED"),
    ],
)
def test_transcript_status_for(
    export_status: str | None,
    attempts: int,
    has_retry: bool,
    expected: str,
) -> None:
    from datetime import UTC, datetime

    from app.models.room import RoomTranscript
    from app.services.room_service import transcript_status_for

    row = (
        None
        if export_status is None
        else RoomTranscript(
            room_id="rm-map",
            export_status=export_status,
            export_attempts=attempts,
            next_retry_at=datetime.now(UTC) if has_retry else None,
        )
    )
    assert transcript_status_for(row, max_attempts=5) == expected


def test_to_room_response_maps_transcript_export_statuses() -> None:
    from datetime import UTC, datetime
    from types import SimpleNamespace
    from typing import cast

    from app.models.room import RoomTranscript

    now = datetime.now(UTC)
    for export_status, attempts, next_retry_at, s3_key, expected in [
        ("PENDING", 0, None, None, "PENDING"),
        ("PROCESSING", 1, None, None, "PENDING"),
        ("FAILED", 1, now, None, "PENDING"),
        ("READY", 1, None, "transcripts/rm/master.json", "READY"),
        ("FAILED", 5, None, None, "FAILED"),
        ("DELETED", 1, None, None, "DELETED"),
    ]:
        room = Room(
            id="rm-status-map",
            room_code="rm-status-map",
            host_id="h1",
            title="Status Map",
            mode="BROADCAST",
            status="ENDED",
            source_language="en-US",
            target_languages=["vi-VN"],
            max_listeners=10,
            allow_listener_download=False,
            host_token_hash="hash",
            total_credits_used=Decimal("0.00"),
            total_duration_sec=0,
            created_at=now,
        )
        room.transcripts = [
            RoomTranscript(
                room_id="rm-status-map",
                export_status=export_status,
                export_attempts=attempts,
                next_retry_at=next_retry_at,
                s3_key_master=s3_key,
                summary_status="NONE",
            )
        ]
        res = RoomService._to_room_response(
            cast(
                RoomService, SimpleNamespace(_build_join_url=lambda code: f"https://example/{code}")
            ),
            room,
            active_listeners=0,
            allow_tts=True,
            max_duration_minutes=None,
        )
        assert res.transcript_status == expected


def test_summary_status_for_maps_rows() -> None:
    from datetime import UTC, datetime, timedelta

    from app.models.room import RoomTranscript
    from app.services.room_service import summary_status_for

    now = datetime(2026, 12, 8, 12, 0, tzinfo=UTC)
    assert summary_status_for(None, now=now) == "NONE"
    assert (
        summary_status_for(
            RoomTranscript(
                room_id="rm-s",
                export_status="READY",
                summary_status="READY",
                expires_at=now - timedelta(seconds=1),
            ),
            now=now,
        )
        == "DELETED"
    )
    assert (
        summary_status_for(
            RoomTranscript(room_id="rm-s", export_status="DELETED", summary_status="READY"),
            now=now,
        )
        == "DELETED"
    )
    assert (
        summary_status_for(
            RoomTranscript(room_id="rm-s", export_status="READY", summary_status="PROCESSING"),
            now=now,
        )
        == "PROCESSING"
    )
    assert (
        summary_status_for(
            RoomTranscript(room_id="rm-s", export_status="READY", summary_status="FAILED"),
            now=now,
        )
        == "FAILED"
    )
    assert (
        summary_status_for(
            RoomTranscript(room_id="rm-s", export_status="READY", summary_status="PENDING"),
            now=now,
        )
        == "NONE"
    )


def test_room_response_uses_summary_status_for() -> None:
    from datetime import UTC, datetime
    from types import SimpleNamespace
    from typing import cast

    from app.models.room import RoomTranscript

    now = datetime.now(UTC)
    room = Room(
        id="rm-sum-map",
        room_code="rm-sum-map",
        host_id="h1",
        title="Summary Status Map",
        mode="BROADCAST",
        status="ENDED",
        source_language="en-US",
        target_languages=["vi-VN"],
        max_listeners=10,
        allow_listener_download=False,
        host_token_hash="hash",
        total_credits_used=Decimal("0.00"),
        total_duration_sec=0,
        created_at=now,
    )
    room.transcripts = [
        RoomTranscript(
            room_id="rm-sum-map",
            export_status="READY",
            s3_key_master="transcripts/rm/master.json",
            summary_status="PENDING",
        )
    ]
    res = RoomService._to_room_response(
        cast(RoomService, SimpleNamespace(_build_join_url=lambda code: f"https://example/{code}")),
        room,
        active_listeners=0,
        allow_tts=True,
        max_duration_minutes=None,
    )
    assert res.summary_status == "NONE"


async def test_list_transcript_segments_reads_redis_then_s3_and_respects_deleted(
    db_session: AsyncSession,
) -> None:
    from datetime import UTC, datetime

    from app.core.exceptions import TranscriptArchiveMissingException
    from app.integrations.s3 import MockS3Client
    from app.integrations.ses import MockSesClient
    from app.models.room import RoomTranscript
    from app.services.notification_service import NotificationService
    from app.services.transcript_log import TranscriptLog, TranscriptRecord
    from app.workers.transcript_export_worker import TranscriptExportWorker

    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    s3 = MockS3Client()
    service = RoomService(
        room_repo=RoomRepository(db_session),
        wallet_repo=WalletRepository(db_session),
        entitlement_guard=EntitlementGuard(
            plan_repo=PlanRepository(db_session), redis_client=redis
        ),
        redis_client=redis,
        appsync_client=MockAppSyncClient(),
        s3_client=s3,
    )
    host = await _seed_host(
        db_session, host_id="host-read-path", plan_code="PRO", credits=Decimal("200.00")
    )
    created = await service.create_room(
        host,
        CreateRoomRequest(
            title="Read Path Room",
            mode="BROADCAST",
            sourceLang="en-US",
            targetLangs=["vi-VN", "ja-JP"],
        ),
    )
    log = TranscriptLog(redis)
    for seq in (1, 2, 3):
        await log.upsert(
            created.room_id,
            TranscriptRecord(
                segment_id=f"seg-{seq}",
                seq_start=seq,
                seq_end=seq,
                source_lang="en-US",
                source_text=f"Src {seq}",
                translations=(
                    {"vi-VN": f"Vi {seq}"} if seq != 2 else {"vi-VN": "Vi 2", "ja-JP": "Ja 2"}
                ),
                ts=1000 * seq,
                start_time_ms=100 * seq,
                end_time_ms=100 * seq + 50,
            ),
        )
    await service.transition_state(host, created.room_id, RoomStateActionRequest(action="END_ROOM"))
    await db_session.commit()

    host_id = host.id
    # Before export -> reads Redis
    lang_before, segs_before = await service.list_transcript_segments(
        created.room_id,
        host_id=host_id,
        listener_room_id=None,
        lang="vi-VN",
        after_seq=0,
        limit=10,
    )
    assert lang_before == "vi-VN"
    assert len(segs_before) == 3

    # Export to S3 (deletes Redis log)
    worker = TranscriptExportWorker(
        session_factory=TestSessionFactory,
        redis_client=redis,
        s3_client=s3,
        notification_service=NotificationService(ses_client=MockSesClient(), redis_client=redis),
    )
    await worker.run_once(now=datetime.now(UTC))
    assert await log.exists(created.room_id) is False
    db_session.expire_all()

    # After export -> reads S3 seamlessly with afterSeq & limit & lang filter
    _, segs_after = await service.list_transcript_segments(
        created.room_id,
        host_id=host_id,
        listener_room_id=None,
        lang="vi-VN",
        after_seq=0,
        limit=10,
    )
    assert segs_after == segs_before

    _, segs_paged = await service.list_transcript_segments(
        created.room_id,
        host_id=host_id,
        listener_room_id=None,
        lang="ja-JP",
        after_seq=1,
        limit=1,
    )
    assert len(segs_paged) == 1
    assert segs_paged[0]["seqStart"] == 2
    assert segs_paged[0]["translatedText"] == "Ja 2"

    # READY without s3_key_master raises TranscriptArchiveMissingException
    from sqlalchemy import update

    await db_session.execute(
        update(RoomTranscript)
        .where(RoomTranscript.room_id == created.room_id)
        .values(s3_key_master=None)
    )
    await db_session.flush()
    db_session.expire_all()
    with pytest.raises(TranscriptArchiveMissingException):
        await service.list_transcript_segments(
            created.room_id,
            host_id=host_id,
            listener_room_id=None,
            lang="vi-VN",
            after_seq=0,
            limit=10,
        )

    # DELETED returns [] immediately even if Redis has data
    await log.upsert(
        created.room_id,
        TranscriptRecord(
            segment_id="seg-leak",
            seq_start=99,
            seq_end=99,
            source_lang="en-US",
            source_text="Leak",
            translations={"vi-VN": "Rò rỉ"},
            ts=9999,
        ),
    )
    await service.room_repo.scrub_transcripts_by_room_ids([created.room_id])
    db_session.expire_all()
    _, segs_deleted = await service.list_transcript_segments(
        created.room_id,
        host_id=host_id,
        listener_room_id=None,
        lang="vi-VN",
        after_seq=0,
        limit=10,
    )
    assert segs_deleted == []
    await redis.aclose()


async def test_end_room_rolls_back_outbox_with_the_room(
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from sqlalchemy import select

    from app.models.room import RoomTranscript
    from app.services import billing_engine

    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    service = RoomService(
        room_repo=RoomRepository(db_session),
        wallet_repo=WalletRepository(db_session),
        entitlement_guard=EntitlementGuard(
            plan_repo=PlanRepository(db_session), redis_client=redis
        ),
        redis_client=redis,
        appsync_client=MockAppSyncClient(),
    )
    host = await _seed_host(
        db_session, host_id="host-outbox-rb", plan_code="PRO", credits=Decimal("200.00")
    )
    created = await service.create_room(
        host,
        CreateRoomRequest(
            title="Rollback Room",
            mode="BROADCAST",
            sourceLang="en-US",
            targetLangs=["vi-VN"],
        ),
    )
    await db_session.commit()

    async def _fail_ledger(*_args: object, **_kwargs: object) -> None:
        raise RuntimeError("simulated ledger failure")

    monkeypatch.setattr(billing_engine, "write_room_usage_credit_ledger", _fail_ledger)

    with pytest.raises(RuntimeError, match="simulated ledger failure"):
        await service.transition_state(
            host, created.room_id, RoomStateActionRequest(action="END_ROOM")
        )
    await db_session.rollback()

    room_row = (
        await db_session.execute(
            select(Room).where(Room.id == created.room_id).execution_options(populate_existing=True)
        )
    ).scalar_one()
    outbox_row = (
        await db_session.execute(
            select(RoomTranscript).where(RoomTranscript.room_id == created.room_id)
        )
    ).scalar_one_or_none()
    assert room_row.status == "IDLE"
    assert outbox_row is None
    await redis.aclose()


async def test_end_room_snapshots_plan_export_formats(db_session: AsyncSession) -> None:
    from sqlalchemy import select

    from app.models.room import RoomTranscript

    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    service = RoomService(
        room_repo=RoomRepository(db_session),
        wallet_repo=WalletRepository(db_session),
        entitlement_guard=EntitlementGuard(
            plan_repo=PlanRepository(db_session), redis_client=redis
        ),
        redis_client=redis,
        appsync_client=MockAppSyncClient(),
    )
    pro_host = await _seed_host(
        db_session, host_id="host-snap-pro", plan_code="PRO", credits=Decimal("200.00")
    )
    free_host = await _seed_host(
        db_session, host_id="host-snap-free", plan_code="FREE", credits=Decimal("200.00")
    )
    pro_room = await service.create_room(
        pro_host,
        CreateRoomRequest(
            title="Pro Snap",
            mode="BROADCAST",
            sourceLang="en-US",
            targetLangs=["vi-VN"],
        ),
    )
    free_room = await service.create_room(
        free_host,
        CreateRoomRequest(
            title="Free Snap",
            mode="1_ON_1",
            sourceLang="en-US",
            targetLangs=["vi-VN"],
        ),
    )

    await service.transition_state(
        pro_host, pro_room.room_id, RoomStateActionRequest(action="END_ROOM")
    )
    await service.transition_state(
        free_host, free_room.room_id, RoomStateActionRequest(action="END_ROOM")
    )

    pro_tr = (
        await db_session.execute(
            select(RoomTranscript).where(RoomTranscript.room_id == pro_room.room_id)
        )
    ).scalar_one()
    free_tr = (
        await db_session.execute(
            select(RoomTranscript).where(RoomTranscript.room_id == free_room.room_id)
        )
    ).scalar_one()
    assert pro_tr.export_formats == ["txt", "md"]
    assert free_tr.export_formats == []
    await redis.aclose()


async def test_delete_transcript_enforces_ownership_404_and_idempotency(
    db_session: AsyncSession,
) -> None:
    from app.core.exceptions import RoomNotOwnedByHostException, TranscriptNotFoundException
    from app.integrations.s3 import MockS3Client
    from app.services.transcript_log import TranscriptLog, TranscriptRecord

    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    s3 = MockS3Client()
    service = RoomService(
        room_repo=RoomRepository(db_session),
        wallet_repo=WalletRepository(db_session),
        entitlement_guard=EntitlementGuard(
            plan_repo=PlanRepository(db_session), redis_client=redis
        ),
        redis_client=redis,
        appsync_client=MockAppSyncClient(),
        s3_client=s3,
    )
    host = await _seed_host(
        db_session, host_id="host-del-own", plan_code="PRO", credits=Decimal("200.00")
    )
    other = await _seed_host(
        db_session, host_id="host-del-other", plan_code="PRO", credits=Decimal("200.00")
    )
    created = await service.create_room(
        host,
        CreateRoomRequest(
            title="Delete Room",
            mode="BROADCAST",
            sourceLang="en-US",
            targetLangs=["vi-VN"],
        ),
    )

    # Not owner -> 403
    with pytest.raises(RoomNotOwnedByHostException):
        await service.delete_transcript(other, created.room_id)

    # Active/IDLE room without outbox -> 404 TRANSCRIPT_NOT_FOUND
    with pytest.raises(TranscriptNotFoundException):
        await service.delete_transcript(host, created.room_id)

    await TranscriptLog(redis).upsert(
        created.room_id,
        TranscriptRecord(
            segment_id="seg-1",
            seq_start=1,
            seq_end=1,
            source_lang="en-US",
            source_text="Hello",
            translations={"vi-VN": "Xin chào"},
            ts=1000,
        ),
    )
    await service.transition_state(host, created.room_id, RoomStateActionRequest(action="END_ROOM"))
    await s3.upload_bytes(f"transcripts/{created.room_id}/master.json", b"{}")

    # First delete -> purges S3, Redis, and marks DELETED
    await service.delete_transcript(host, created.room_id)
    assert await s3.object_exists(f"transcripts/{created.room_id}/master.json") is False
    _, segs = await service.list_transcript_segments(
        created.room_id,
        host_id=host.id,
        listener_room_id=None,
        lang="vi-VN",
        after_seq=0,
        limit=10,
    )
    assert segs == []

    # Second delete -> idempotent no-op
    await service.delete_transcript(host, created.room_id)
    await redis.aclose()


async def test_delete_transcript_keeps_row_when_s3_delete_fails(
    db_session: AsyncSession,
) -> None:
    from sqlalchemy import select

    from app.core.exceptions import BadGatewayException
    from app.integrations.s3 import MockS3Client
    from app.models.room import RoomTranscript

    class _FailingDeleteS3(MockS3Client):
        async def delete_prefix(self, prefix: str, *, raise_on_partial_error: bool = False) -> int:
            raise BadGatewayException("S3 delete error")

    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    service = RoomService(
        room_repo=RoomRepository(db_session),
        wallet_repo=WalletRepository(db_session),
        entitlement_guard=EntitlementGuard(
            plan_repo=PlanRepository(db_session), redis_client=redis
        ),
        redis_client=redis,
        appsync_client=MockAppSyncClient(),
        s3_client=_FailingDeleteS3(),
    )
    host = await _seed_host(
        db_session, host_id="host-del-s3fail", plan_code="PRO", credits=Decimal("200.00")
    )
    created = await service.create_room(
        host,
        CreateRoomRequest(
            title="Delete S3 Fail",
            mode="BROADCAST",
            sourceLang="en-US",
            targetLangs=["vi-VN"],
        ),
    )
    await service.transition_state(host, created.room_id, RoomStateActionRequest(action="END_ROOM"))

    # The user is told the deletion failed and can retry; nothing is marked DELETED.
    with pytest.raises(BadGatewayException):
        await service.delete_transcript(host, created.room_id)
    await db_session.rollback()
    row = (
        await db_session.execute(
            select(RoomTranscript)
            .where(RoomTranscript.room_id == created.room_id)
            .execution_options(populate_existing=True)
        )
    ).scalar_one()
    assert row.export_status == "PENDING"
    await redis.aclose()


async def test_create_transcript_download_covers_plan_snapshot_listener_and_states(
    db_session: AsyncSession,
) -> None:
    from datetime import UTC, datetime, timedelta

    from sqlalchemy import update

    from app.core.exceptions import (
        TranscriptDeletedException,
        TranscriptDownloadNotAllowedException,
        TranscriptLanguageNotAvailableException,
        TranscriptNotFoundException,
        TranscriptNotReadyException,
        UpgradeRequiredException,
    )
    from app.integrations.s3 import MockS3Client
    from app.integrations.ses import MockSesClient
    from app.models.plan import Subscription
    from app.services.notification_service import NotificationService
    from app.services.transcript_log import TranscriptLog, TranscriptRecord
    from app.workers.transcript_export_worker import TranscriptExportWorker

    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    s3 = MockS3Client()
    plan_repo = PlanRepository(db_session)
    service = RoomService(
        room_repo=RoomRepository(db_session),
        wallet_repo=WalletRepository(db_session),
        entitlement_guard=EntitlementGuard(plan_repo=plan_repo, redis_client=redis),
        redis_client=redis,
        appsync_client=MockAppSyncClient(),
        s3_client=s3,
    )
    host = await _seed_host(
        db_session, host_id="host-dl-1", plan_code="BUSINESS", credits=Decimal("500.00")
    )
    host_id = host.id
    room = await service.create_room(
        host,
        CreateRoomRequest(
            title="Tiêu đề Tiếng Việt",
            mode="BROADCAST",
            sourceLang="en-US",
            targetLangs=["vi-VN", "ja-JP"],
            allowListenerDownload=False,
        ),
    )

    # 1. Active/IDLE room without outbox -> 404 TRANSCRIPT_NOT_FOUND
    with pytest.raises(TranscriptNotFoundException):
        await service.create_transcript_download(
            room.room_id, host_id=host.id, listener_room_id=None, fmt="txt", lang=None
        )

    await TranscriptLog(redis).upsert(
        room.room_id,
        TranscriptRecord(
            segment_id="s1",
            seq_start=1,
            seq_end=1,
            source_lang="en-US",
            source_text="Hello",
            translations={"vi-VN": "Xin chào"},
            ts=1000,
        ),
    )
    await service.transition_state(host, room.room_id, RoomStateActionRequest(action="END_ROOM"))
    await db_session.commit()

    # 2. Before export READY -> 409 TRANSCRIPT_NOT_READY
    with pytest.raises(TranscriptNotReadyException) as exc_pending:
        await service.create_transcript_download(
            room.room_id, host_id=host.id, listener_room_id=None, fmt="txt", lang=None
        )
    assert exc_pending.value.details["transcriptStatus"] == "PENDING"

    # Run export worker to READY
    worker = TranscriptExportWorker(
        session_factory=TestSessionFactory,
        redis_client=redis,
        s3_client=s3,
        notification_service=NotificationService(ses_client=MockSesClient(), redis_client=redis),
    )
    await worker.run_once(now=datetime.now(UTC))
    db_session.expire_all()

    # 3. Host downloads txt -> uses roomCode.txt (not Vietnamese title)
    dl_txt = await service.create_transcript_download(
        room.room_id, host_id=host_id, listener_room_id=None, fmt="txt", lang="fr-FR"
    )
    assert f"transcripts/{room.room_id}/transcript.txt" in dl_txt.download_url
    assert f"filename={room.room_code}.txt" in dl_txt.download_url
    assert dl_txt.expires_in_sec == 3600

    # 4. SRT defaults empty/whitespace lang to first target lang, rejects unknown lang
    dl_srt = await service.create_transcript_download(
        room.room_id, host_id=host_id, listener_room_id=None, fmt="srt", lang="   "
    )
    assert f"transcripts/{room.room_id}/srt/vi-VN.srt" in dl_srt.download_url
    assert f"filename={room.room_code}-vi-VN.srt" in dl_srt.download_url

    with pytest.raises(TranscriptLanguageNotAvailableException):
        await service.create_transcript_download(
            room.room_id, host_id=host_id, listener_room_id=None, fmt="srt", lang="fr-FR"
        )

    # 5. BUSINESS allows csv; later we test 403 UPGRADE_REQUIRED on a FREE-ended room
    dl_csv = await service.create_transcript_download(
        room.room_id, host_id=host_id, listener_room_id=None, fmt="csv", lang=None
    )
    assert f"transcripts/{room.room_id}/transcript.csv" in dl_csv.download_url

    # 6. Listener blocked when allow_listener_download=False, allowed when True
    with pytest.raises(TranscriptDownloadNotAllowedException):
        await service.create_transcript_download(
            room.room_id, host_id=None, listener_room_id=room.room_id, fmt="txt", lang=None
        )
    await db_session.execute(
        update(Room).where(Room.id == room.room_id).values(allow_listener_download=True)
    )
    await db_session.commit()
    db_session.expire_all()

    # 7. Downgrade host to FREE -> old room keeps BUSINESS snapshot (Host & Listener can download)
    free_plan = await plan_repo.get_plan_by_code("FREE")
    assert free_plan is not None
    await db_session.execute(
        update(Subscription).where(Subscription.host_id == host_id).values(plan_id=free_plan.id)
    )
    await db_session.commit()
    await service.entitlement_guard.invalidate(host_id)

    dl_after_dg = await service.create_transcript_download(
        room.room_id, host_id=None, listener_room_id=room.room_id, fmt="srt", lang="ja-JP"
    )
    assert f"transcripts/{room.room_id}/srt/ja-JP.srt" in dl_after_dg.download_url

    # Room ended AFTER downgrade to FREE has [] snapshot -> 403 UPGRADE_REQUIRED for txt
    host_after_dg = await db_session.get(User, host_id)
    assert host_after_dg is not None
    room_after_dg = await service.create_room(
        host_after_dg,
        CreateRoomRequest(
            title="After Downgrade",
            mode="1_ON_1",
            sourceLang="en-US",
            targetLangs=["vi-VN"],
        ),
    )
    await service.transition_state(
        host_after_dg, room_after_dg.room_id, RoomStateActionRequest(action="END_ROOM")
    )
    await db_session.commit()
    await worker.run_once(now=datetime.now(UTC))
    db_session.expire_all()
    with pytest.raises(UpgradeRequiredException) as exc_upg:
        await service.create_transcript_download(
            room_after_dg.room_id, host_id=host_id, listener_room_id=None, fmt="txt", lang=None
        )
    assert exc_upg.value.details["format"] == "txt"

    # 8. Expired (even before sweep runs) -> 410 TRANSCRIPT_DELETED
    with pytest.raises(TranscriptDeletedException):
        await service.create_transcript_download(
            room.room_id,
            host_id=host_id,
            listener_room_id=None,
            fmt="txt",
            lang=None,
            now=datetime.now(UTC) + timedelta(days=400),
        )

    # 9. After DELETE -> 410 TRANSCRIPT_DELETED
    host_reloaded = await db_session.get(User, host_id)
    assert host_reloaded is not None
    await service.delete_transcript(host_reloaded, room.room_id)
    with pytest.raises(TranscriptDeletedException):
        await service.create_transcript_download(
            room.room_id, host_id=host_id, listener_room_id=None, fmt="txt", lang=None
        )
    await redis.aclose()


async def test_expired_transcript_reads_as_empty_and_reports_deleted_status(
    db_session: AsyncSession,
) -> None:
    from datetime import UTC, datetime, timedelta

    from sqlalchemy import update

    from app.integrations.s3 import MockS3Client
    from app.integrations.ses import MockSesClient
    from app.models.room import RoomTranscript
    from app.services.notification_service import NotificationService
    from app.services.transcript_log import TranscriptLog, TranscriptRecord
    from app.workers.transcript_export_worker import TranscriptExportWorker

    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    s3 = MockS3Client()
    service = RoomService(
        room_repo=RoomRepository(db_session),
        wallet_repo=WalletRepository(db_session),
        entitlement_guard=EntitlementGuard(
            plan_repo=PlanRepository(db_session), redis_client=redis
        ),
        redis_client=redis,
        appsync_client=MockAppSyncClient(),
        s3_client=s3,
    )
    host = await _seed_host(
        db_session, host_id="host-exp-read", plan_code="PRO", credits=Decimal("200.00")
    )
    host_id = host.id
    room = await service.create_room(
        host,
        CreateRoomRequest(
            title="Expired Read Room",
            mode="BROADCAST",
            sourceLang="en-US",
            targetLangs=["vi-VN"],
        ),
    )
    await TranscriptLog(redis).upsert(
        room.room_id,
        TranscriptRecord(
            segment_id="s1",
            seq_start=1,
            seq_end=1,
            source_lang="en-US",
            source_text="Hello",
            translations={"vi-VN": "Xin chào"},
            ts=1000,
        ),
    )
    await service.transition_state(host, room.room_id, RoomStateActionRequest(action="END_ROOM"))
    await db_session.commit()

    worker = TranscriptExportWorker(
        session_factory=TestSessionFactory,
        redis_client=redis,
        s3_client=s3,
        notification_service=NotificationService(ses_client=MockSesClient(), redis_client=redis),
    )
    await worker.run_once(now=datetime.now(UTC))

    # Backdate expires_at without running sweep
    await db_session.execute(
        update(RoomTranscript)
        .where(RoomTranscript.room_id == room.room_id)
        .values(expires_at=datetime.now(UTC) - timedelta(minutes=1))
    )
    await db_session.commit()
    db_session.expire_all()

    _, segs = await service.list_transcript_segments(
        room.room_id,
        host_id=host_id,
        listener_room_id=None,
        lang="vi-VN",
        after_seq=0,
        limit=10,
    )
    assert segs == []
    detail = await service.get_room_detail(room.room_id, host_id=host_id)
    assert detail.transcript_status == "DELETED"
    await redis.aclose()


async def test_room_service_maintains_lang_count_on_join_heartbeat_and_end(
    db_session: AsyncSession,
) -> None:
    from app.services.listener_presence import lang_count_key

    host_id = "host-lang-count-1"
    host = await _seed_host(db_session, host_id=host_id, plan_code="PRO", credits=Decimal("500.00"))
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    service = RoomService(
        room_repo=RoomRepository(db_session),
        wallet_repo=WalletRepository(db_session),
        entitlement_guard=EntitlementGuard(
            plan_repo=PlanRepository(db_session), redis_client=redis
        ),
        redis_client=redis,
        appsync_client=MockAppSyncClient(),
    )

    room = await service.create_room(
        host,
        CreateRoomRequest(
            title="Lang Count Room",
            mode="BROADCAST",
            sourceLang="vi-VN",
            targetLangs=["en-US", "ja-JP"],
        ),
    )
    await service.transition_state(host, room.room_id, RoomStateActionRequest(action="START"))

    joined = await service.join_room(
        JoinRoomRequest(
            room_code=room.room_code,
            display_name="Guest",
            preferred_lang="en-US",
        ),
        client_ip="127.0.0.1",
    )
    assert await redis.hgetall(lang_count_key(room.room_id)) == {"en-US": "1"}

    await service.listener_heartbeat(
        room_id=room.room_id,
        listener_id=joined.listener_id,
        display_name="Guest",
        default_lang="en-US",
        payload=HeartbeatRequest(preferred_lang="ja-JP", tts_enabled=True),
    )
    assert await redis.hgetall(lang_count_key(room.room_id)) == {"ja-JP": "1"}

    await service.transition_state(host, room.room_id, RoomStateActionRequest(action="END_ROOM"))
    assert await redis.hgetall(lang_count_key(room.room_id)) == {}
    await redis.aclose()


async def test_room_service_preflight_respects_active_redis_pricing(
    db_session: AsyncSession,
) -> None:
    import json

    from app.core.exceptions import InsufficientCreditsToOpenRoomException

    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    await redis.set(
        "pricing:active",
        json.dumps({"baseCreditsPerMin": 8.0, "extraLangCreditsPerMin": 3.0}),
    )
    service = RoomService(
        room_repo=RoomRepository(db_session),
        wallet_repo=WalletRepository(db_session),
        entitlement_guard=EntitlementGuard(
            plan_repo=PlanRepository(db_session),
            redis_client=redis,
        ),
        redis_client=redis,
        appsync_client=MockAppSyncClient(),
    )
    host = await _seed_host(
        db_session, host_id="host-dyn-price", plan_code="PRO", credits=Decimal("70.00")
    )
    # 1 target lang at 8.00 Cr/min requires 80.00 Cr (10 min preflight); 70.00 Cr is rejected.
    with pytest.raises(InsufficientCreditsToOpenRoomException):
        await service.create_room(
            host,
            CreateRoomRequest(
                title="Dynamic Pricing Check",
                mode="1_ON_1",
                sourceLang="vi-VN",
                targetLangs=["en-US"],
            ),
        )
    await redis.aclose()
