"""Integration API tests for Rooms Router (/api/v1/rooms* — EP04-S2..S4)."""

from decimal import Decimal

from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import create_access_token
from app.models.plan import Subscription
from app.models.user import User
from app.models.wallet import Wallet
from app.repositories.plan_repository import PlanRepository


async def _create_authed_host(
    db_session: AsyncSession,
    *,
    host_id: str,
    plan_code: str = "PRO",
    credits: Decimal = Decimal("1000.00"),
) -> dict[str, str]:
    plan_repo = PlanRepository(db_session)
    await plan_repo.seed_default_catalog()
    plan = await plan_repo.get_plan_by_code(plan_code)
    assert plan is not None

    db_session.add(User(id=host_id, email=f"{host_id}@example.com", role="HOST", status="ACTIVE"))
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
    await db_session.commit()

    token = create_access_token(subject=host_id, claims={"role": "HOST"})
    return {"Authorization": f"Bearer {token}"}


async def test_rooms_full_e2e_lifecycle_api(
    async_client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    headers = await _create_authed_host(db_session, host_id="api-room-host-1", plan_code="BUSINESS")

    # 1. Create room (IDLE Mic Check Lobby)
    create_res = await async_client.post(
        "/api/v1/rooms",
        json={
            "title": "Global Townhall",
            "mode": "BROADCAST",
            "sourceLang": "vi-VN",
            "targetLangs": ["en-US", "ja-JP"],
            "passcode": "4321",
            "allowListenerDownload": True,
        },
        headers=headers,
    )
    assert create_res.status_code == 201
    room = create_res.json()
    room_id = room["roomId"]
    room_code = room["roomCode"]
    assert room["status"] == "IDLE"
    assert room["hasPasscode"] is True
    assert room["allowListenerDownload"] is True

    # 2. List host rooms
    list_res = await async_client.get("/api/v1/rooms?status=IDLE", headers=headers)
    assert list_res.status_code == 200
    assert list_res.json()["total"] == 1
    assert list_res.json()["items"][0]["roomId"] == room_id

    # 3. Generate QR code SVG
    qr_res = await async_client.get(f"/api/v1/rooms/{room_id}/qr?format=svg", headers=headers)
    assert qr_res.status_code == 200
    assert "image/svg+xml" in qr_res.headers["content-type"]
    assert b"<svg" in qr_res.content

    # 4. Public check room code
    check_res = await async_client.get(f"/api/v1/rooms/check/{room_code}")
    assert check_res.status_code == 200
    assert check_res.json()["requiresPasscode"] is True

    # 5. Guest join with passcode -> receives Ephemeral JWT
    join_res = await async_client.post(
        "/api/v1/rooms/join",
        json={
            "roomCode": room_code,
            "passcode": "4321",
            "displayName": "Guest Linh",
            "preferredLang": "ja-JP",
        },
    )
    assert join_res.status_code == 200
    join_data = join_res.json()
    assert join_data["realtime"] is None
    listener_headers = {"Authorization": f"Bearer {join_data['ephemeralToken']}"}

    # 6. Listener inspects room detail and sends heartbeat
    detail_listener = await async_client.get(f"/api/v1/rooms/{room_id}", headers=listener_headers)
    assert detail_listener.status_code == 200
    assert detail_listener.json()["activeListeners"] == 1

    hb_res = await async_client.post(
        f"/api/v1/rooms/{room_id}/heartbeat",
        json={"preferredLang": "ja-JP", "ttsEnabled": True},
        headers=listener_headers,
    )
    assert hb_res.status_code == 200
    assert hb_res.json()["activeListeners"] == 1

    # 7. Hot-config languages & permissions
    lang_res = await async_client.patch(
        f"/api/v1/rooms/{room_id}/languages",
        json={"targetLangs": ["en-US", "ja-JP", "ko-KR"]},
        headers=headers,
    )
    assert lang_res.status_code == 200
    assert lang_res.json()["targetLangs"] == ["en-US", "ja-JP", "ko-KR"]

    perm_res = await async_client.patch(
        f"/api/v1/rooms/{room_id}/permissions",
        json={"allowListenerDownload": False},
        headers=headers,
    )
    assert perm_res.status_code == 200
    assert perm_res.json()["allowListenerDownload"] is False

    # 8. State transitions: START -> PAUSE -> RESUME -> END_ROOM
    for action, expected in [
        ("START", "ACTIVE"),
        ("PAUSE", "PAUSED"),
        ("RESUME", "ACTIVE"),
        ("END_ROOM", "ENDED"),
    ]:
        st_res = await async_client.post(
            f"/api/v1/rooms/{room_id}/state",
            json={"action": action},
            headers=headers,
        )
        assert st_res.status_code == 200
        assert st_res.json()["status"] == expected
        if action == "START":
            assert st_res.json()["transcriptStatus"] == "NONE"
        elif action == "END_ROOM":
            assert st_res.json()["transcriptStatus"] == "PENDING"
        if action in ("START", "PAUSE", "END_ROOM"):
            # Config edits return 409 once started (ACTIVE, PAUSED, ENDED)
            locked_langs = await async_client.patch(
                f"/api/v1/rooms/{room_id}/languages",
                json={"targetLangs": ["en-US"]},
                headers=headers,
            )
            assert locked_langs.status_code == 409
            locked_perm = await async_client.patch(
                f"/api/v1/rooms/{room_id}/permissions",
                json={"allowListenerDownload": True},
                headers=headers,
            )
            assert locked_perm.status_code == 409


async def test_rooms_api_entitlement_and_balance_guards(
    async_client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    free_headers = await _create_authed_host(
        db_session, host_id="api-room-free", plan_code="FREE", credits=Decimal("200.00")
    )
    # FREE cannot create BROADCAST -> 403 UPGRADE_REQUIRED
    res_403 = await async_client.post(
        "/api/v1/rooms",
        json={
            "title": "Blocked",
            "mode": "BROADCAST",
            "sourceLang": "vi-VN",
            "targetLangs": ["en-US"],
        },
        headers=free_headers,
    )
    assert res_403.status_code == 403
    assert res_403.json()["error"]["code"] == "UPGRADE_REQUIRED"

    # Low balance host -> 402 INSUFFICIENT_FUNDS
    low_headers = await _create_authed_host(
        db_session, host_id="api-room-low", plan_code="PRO", credits=Decimal("5.00")
    )
    res_402 = await async_client.post(
        "/api/v1/rooms",
        json={
            "title": "Broke Room",
            "mode": "BROADCAST",
            "sourceLang": "vi-VN",
            "targetLangs": ["en-US"],
        },
        headers=low_headers,
    )
    assert res_402.status_code == 402
    assert res_402.json()["error"]["code"] == "INSUFFICIENT_CREDITS_TO_OPEN_ROOM"


async def test_rooms_api_idor_token_isolation_passcode_rate_limit_and_410_gone(
    async_client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    host_a_headers = await _create_authed_host(
        db_session, host_id="api-idor-host-a", plan_code="BUSINESS"
    )
    host_b_headers = await _create_authed_host(
        db_session, host_id="api-idor-host-b", plan_code="BUSINESS"
    )

    create_res = await async_client.post(
        "/api/v1/rooms",
        json={
            "title": "Host A Private Room",
            "mode": "BROADCAST",
            "sourceLang": "vi-VN",
            "targetLangs": ["en-US"],
            "passcode": "5555",
        },
        headers=host_a_headers,
    )
    assert create_res.status_code == 201
    room_id = create_res.json()["roomId"]
    room_code = create_res.json()["roomCode"]

    # Host B cannot inspect, fetch QR, hot-config, or control Host A's room (IDOR -> 403)
    assert (
        await async_client.get(f"/api/v1/rooms/{room_id}", headers=host_b_headers)
    ).status_code == 403
    assert (
        await async_client.get(f"/api/v1/rooms/{room_id}/qr", headers=host_b_headers)
    ).status_code == 403
    assert (
        await async_client.patch(
            f"/api/v1/rooms/{room_id}/languages",
            json={"targetLangs": ["ja-JP"]},
            headers=host_b_headers,
        )
    ).status_code == 403
    assert (
        await async_client.post(
            f"/api/v1/rooms/{room_id}/state",
            json={"action": "START"},
            headers=host_b_headers,
        )
    ).status_code == 403

    # Passcode brute-force rate limiting: 5 wrong attempts -> 6th blocked with 429
    for _ in range(5):
        bad_res = await async_client.post(
            "/api/v1/rooms/join",
            json={"roomCode": room_code, "passcode": "0000", "displayName": "Attacker"},
        )
        assert bad_res.status_code == 401
    throttled = await async_client.post(
        "/api/v1/rooms/join",
        json={"roomCode": room_code, "passcode": "5555", "displayName": "Attacker"},
    )
    assert throttled.status_code == 429

    # Create a second public room to verify Ephemeral JWT isolation from Host endpoints
    pub_res = await async_client.post(
        "/api/v1/rooms",
        json={
            "title": "Public Room",
            "mode": "BROADCAST",
            "sourceLang": "vi-VN",
            "targetLangs": ["en-US"],
        },
        headers=host_a_headers,
    )
    assert pub_res.status_code == 201
    pub_id = pub_res.json()["roomId"]
    pub_code = pub_res.json()["roomCode"]

    join_res = await async_client.post(
        "/api/v1/rooms/join",
        json={"roomCode": pub_code, "displayName": "Guest A"},
    )
    assert join_res.status_code == 200
    eph_headers = {"Authorization": f"Bearer {join_res.json()['ephemeralToken']}"}

    # Ephemeral listener token must be rejected (401) on Host-only endpoints
    assert (await async_client.get("/api/v1/rooms", headers=eph_headers)).status_code == 401
    # Ephemeral listener token for pub_id must be rejected (403) on another room_id
    assert (
        await async_client.get(f"/api/v1/rooms/{room_id}", headers=eph_headers)
    ).status_code == 403
    assert (
        await async_client.post(
            f"/api/v1/rooms/{room_id}/heartbeat",
            json={},
            headers=eph_headers,
        )
    ).status_code == 403

    # Ending the room causes check/join/heartbeat to return 410 Gone
    end_res = await async_client.post(
        f"/api/v1/rooms/{pub_id}/state",
        json={"action": "END_ROOM"},
        headers=host_a_headers,
    )
    assert end_res.status_code == 200
    assert (await async_client.get(f"/api/v1/rooms/check/{pub_code}")).status_code == 410
    assert (
        await async_client.post(
            f"/api/v1/rooms/{pub_id}/heartbeat",
            json={},
            headers=eph_headers,
        )
    ).status_code == 410


async def test_list_room_transcripts_for_host_and_listener(
    async_client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    from app.api.deps import get_redis
    from app.main import app
    from app.services.transcript_log import TranscriptLog, TranscriptRecord

    host_headers = await _create_authed_host(
        db_session,
        host_id="host_transcripts",
        plan_code="PRO",
        credits=Decimal("500.00"),
    )
    create_res = await async_client.post(
        "/api/v1/rooms",
        json={
            "title": "Transcript Sync Room",
            "mode": "BROADCAST",
            "sourceLang": "vi-VN",
            "targetLangs": ["en-US"],
        },
        headers=host_headers,
    )
    assert create_res.status_code == 201
    room_id = create_res.json()["roomId"]
    room_code = create_res.json()["roomCode"]

    start_res = await async_client.post(
        f"/api/v1/rooms/{room_id}/state",
        json={"action": "START"},
        headers=host_headers,
    )
    assert start_res.status_code == 200

    redis_provider = app.dependency_overrides[get_redis]
    redis_client = await redis_provider()
    store = TranscriptLog(redis_client=redis_client)
    await store.upsert(
        room_id,
        TranscriptRecord(
            segment_id="seg-1",
            seq_start=1,
            seq_end=2,
            source_lang="vi-VN",
            source_text="Xin chào",
            translations={"en-US": "Hello"},
            ts=1000,
        ),
    )
    await store.upsert(
        room_id,
        TranscriptRecord(
            segment_id="seg-2",
            seq_start=3,
            seq_end=4,
            source_lang="vi-VN",
            source_text="Hẹn gặp lại",
            translations={"en-US": "See you again"},
            ts=2000,
        ),
    )

    host_sync = await async_client.get(
        f"/api/v1/rooms/{room_id}/transcripts?lang=en-US",
        headers=host_headers,
    )
    assert host_sync.status_code == 200
    assert len(host_sync.json()["segments"]) == 2

    join_res = await async_client.post(
        "/api/v1/rooms/join",
        json={"roomCode": room_code, "displayName": "Guest Sync", "preferredLang": "en-US"},
    )
    assert join_res.status_code == 200
    eph_headers = {"Authorization": f"Bearer {join_res.json()['ephemeralToken']}"}

    listener_sync = await async_client.get(
        f"/api/v1/rooms/{room_id}/transcripts?lang=en-US&afterSeq=1",
        headers=eph_headers,
    )
    assert listener_sync.status_code == 200
    segs = listener_sync.json()["segments"]
    assert len(segs) == 1
    assert segs[0]["segmentId"] == "seg-2"
    assert segs[0]["translatedText"] == "See you again"

    # End room and export via TranscriptExportWorker -> GET /transcripts reads S3 seamlessly
    from datetime import UTC, datetime

    from tests.conftest import TestSessionFactory

    from app.integrations.s3 import get_s3_client
    from app.integrations.ses import MockSesClient
    from app.services.notification_service import NotificationService
    from app.workers.transcript_export_worker import TranscriptExportWorker

    end_res = await async_client.post(
        f"/api/v1/rooms/{room_id}/state",
        json={"action": "END_ROOM"},
        headers=host_headers,
    )
    assert end_res.status_code == 200
    assert end_res.json()["transcriptStatus"] == "PENDING"

    worker = TranscriptExportWorker(
        session_factory=TestSessionFactory,
        redis_client=redis_client,
        s3_client=get_s3_client(),
        notification_service=NotificationService(
            ses_client=MockSesClient(), redis_client=redis_client
        ),
    )
    await worker.run_once(now=datetime.now(UTC))

    after_export = await async_client.get(
        f"/api/v1/rooms/{room_id}/transcripts?lang=en-US&afterSeq=1&limit=1",
        headers=host_headers,
    )
    assert after_export.status_code == 200
    assert len(after_export.json()["segments"]) == 1
    assert after_export.json()["segments"][0]["seqStart"] == 3

    # Export presigned URL: unknown format -> 422, allowed format -> 200, listener -> 403/200
    bad_fmt = await async_client.get(
        f"/api/v1/rooms/{room_id}/transcripts/export?format=pdf", headers=host_headers
    )
    assert bad_fmt.status_code == 422

    dl_host = await async_client.get(
        f"/api/v1/rooms/{room_id}/transcripts/export?format=txt", headers=host_headers
    )
    assert dl_host.status_code == 200
    assert dl_host.json()["expiresInSec"] == 3600
    assert f"transcripts/{room_id}/transcript.txt" in dl_host.json()["downloadUrl"]

    dl_listener = await async_client.get(
        f"/api/v1/rooms/{room_id}/transcripts/export?format=txt", headers=eph_headers
    )
    assert dl_listener.status_code == 403
    assert dl_listener.json()["error"]["code"] == "TRANSCRIPT_DOWNLOAD_NOT_ALLOWED"

    # Listener cannot DELETE transcripts (401/403), Host deletes idempotently (204)
    listener_del = await async_client.delete(
        f"/api/v1/rooms/{room_id}/transcripts", headers=eph_headers
    )
    assert listener_del.status_code in (401, 403)

    host_del_1 = await async_client.delete(
        f"/api/v1/rooms/{room_id}/transcripts", headers=host_headers
    )
    assert host_del_1.status_code == 204
    host_del_2 = await async_client.delete(
        f"/api/v1/rooms/{room_id}/transcripts", headers=host_headers
    )
    assert host_del_2.status_code == 204

    after_del = await async_client.get(
        f"/api/v1/rooms/{room_id}/transcripts?lang=en-US", headers=host_headers
    )
    assert after_del.status_code == 200
    assert after_del.json()["segments"] == []


async def _setup_ended_ready_room(
    async_client: AsyncClient,
    db_session: AsyncSession,
    *,
    host_id: str,
    email: str,
    plan_code: str,
    credits: Decimal,
    allow_listener_download: bool = False,
) -> tuple[dict[str, str], str, dict[str, str]]:
    import json
    from datetime import UTC, datetime, timedelta

    from sqlalchemy import select

    from app.integrations.s3 import MockS3Client, get_s3_client
    from app.models.room import RoomTranscript

    host_headers = await _create_authed_host(
        db_session,
        host_id=host_id,
        plan_code=plan_code,
        credits=credits,
    )
    create_res = await async_client.post(
        "/api/v1/rooms",
        json={
            "title": "Summary API Room",
            "mode": "1_ON_1" if plan_code == "FREE" else "BROADCAST",
            "sourceLang": "vi-VN",
            "targetLangs": ["en-US"],
            "allowListenerDownload": allow_listener_download,
        },
        headers=host_headers,
    )
    assert create_res.status_code == 201
    room_id = create_res.json()["roomId"]
    room_code = create_res.json()["roomCode"]

    join_res = await async_client.post(
        "/api/v1/rooms/join",
        json={"roomCode": room_code, "displayName": "Guest", "preferredLang": "en-US"},
    )
    assert join_res.status_code == 200
    eph_headers = {"Authorization": f"Bearer {join_res.json()['ephemeralToken']}"}

    await async_client.post(
        f"/api/v1/rooms/{room_id}/state",
        json={"action": "START"},
        headers=host_headers,
    )
    await async_client.post(
        f"/api/v1/rooms/{room_id}/state",
        json={"action": "END_ROOM"},
        headers=host_headers,
    )

    master_key = f"transcripts/{room_id}/master.json"
    transcript = (
        await db_session.execute(select(RoomTranscript).where(RoomTranscript.room_id == room_id))
    ).scalar_one()
    transcript.export_status = "READY"
    transcript.s3_key_master = master_key
    transcript.expires_at = datetime.now(UTC) + timedelta(days=30)
    await db_session.commit()

    s3 = get_s3_client()
    assert isinstance(s3, MockS3Client)
    s3.storage[master_key] = json.dumps(
        {
            "roomId": room_id,
            "segments": [{"startTimeMs": 5000, "sourceText": "Noi dung cuoc hop."}],
        }
    ).encode("utf-8")
    return host_headers, room_id, eph_headers


async def test_post_summary_generates_then_serves_cache(
    async_client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    host_headers, room_id, _ = await _setup_ended_ready_room(
        async_client,
        db_session,
        host_id="host-sum-api-1",
        email="sum_api_1@example.com",
        plan_code="PRO",
        credits=Decimal("500.00"),
    )

    first = await async_client.post(f"/api/v1/rooms/{room_id}/summary", headers=host_headers)
    assert first.status_code == 200
    body1 = first.json()
    assert body1["cached"] is False
    assert body1["creditsCharged"] == "15.00"
    assert list(body1["summariesByLang"].keys()) == ["vi-VN"]

    second = await async_client.post(f"/api/v1/rooms/{room_id}/summary", headers=host_headers)
    assert second.status_code == 200
    assert second.json()["cached"] is True

    room_res = await async_client.get(f"/api/v1/rooms/{room_id}", headers=host_headers)
    assert room_res.status_code == 200
    assert room_res.json()["summaryStatus"] == "READY"


async def test_post_summary_requires_host_and_plan(
    async_client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    host_headers, room_id, eph_headers = await _setup_ended_ready_room(
        async_client,
        db_session,
        host_id="host-sum-api-2",
        email="sum_api_2@example.com",
        plan_code="FREE",
        credits=Decimal("200.00"),
    )

    listener_res = await async_client.post(f"/api/v1/rooms/{room_id}/summary", headers=eph_headers)
    assert listener_res.status_code in (401, 403)

    free_res = await async_client.post(f"/api/v1/rooms/{room_id}/summary", headers=host_headers)
    assert free_res.status_code == 403
    assert free_res.json()["error"]["code"] == "UPGRADE_REQUIRED"


async def test_post_summary_while_processing_returns_409(
    async_client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    from datetime import UTC, datetime

    from sqlalchemy import select

    from app.models.room import RoomTranscript

    host_headers, room_id, _ = await _setup_ended_ready_room(
        async_client,
        db_session,
        host_id="host-sum-api-3",
        email="sum_api_3@example.com",
        plan_code="PRO",
        credits=Decimal("500.00"),
    )
    transcript = (
        await db_session.execute(select(RoomTranscript).where(RoomTranscript.room_id == room_id))
    ).scalar_one()
    transcript.summary_status = "PROCESSING"
    transcript.summary_started_at = datetime.now(UTC)
    await db_session.commit()

    res = await async_client.post(f"/api/v1/rooms/{room_id}/summary", headers=host_headers)
    assert res.status_code == 409
    assert res.json()["error"]["code"] == "SUMMARY_IN_PROGRESS"


async def test_get_summary_404_before_generation_and_lang_filter(
    async_client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    host_headers, room_id, _ = await _setup_ended_ready_room(
        async_client,
        db_session,
        host_id="host-sum-api-4",
        email="sum_api_4@example.com",
        plan_code="BUSINESS",
        credits=Decimal("500.00"),
    )

    before = await async_client.get(f"/api/v1/rooms/{room_id}/summary", headers=host_headers)
    assert before.status_code == 404
    assert before.json()["error"]["code"] == "SUMMARY_NOT_FOUND"

    gen = await async_client.post(f"/api/v1/rooms/{room_id}/summary", headers=host_headers)
    assert gen.status_code == 200

    one_lang = await async_client.get(
        f"/api/v1/rooms/{room_id}/summary?lang=vi-VN", headers=host_headers
    )
    assert one_lang.status_code == 200
    assert list(one_lang.json()["summariesByLang"].keys()) == ["vi-VN"]

    bad_lang = await async_client.get(
        f"/api/v1/rooms/{room_id}/summary?lang=xx-XX", headers=host_headers
    )
    assert bad_lang.status_code == 400
    assert bad_lang.json()["error"]["code"] == "SUMMARY_LANGUAGE_NOT_AVAILABLE"


async def test_get_summary_listener_follows_allow_listener_download(
    async_client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    host_headers, room_id, eph_headers = await _setup_ended_ready_room(
        async_client,
        db_session,
        host_id="host-sum-api-5",
        email="sum_api_5@example.com",
        plan_code="PRO",
        credits=Decimal("500.00"),
        allow_listener_download=False,
    )
    await async_client.post(f"/api/v1/rooms/{room_id}/summary", headers=host_headers)

    denied = await async_client.get(f"/api/v1/rooms/{room_id}/summary", headers=eph_headers)
    assert denied.status_code == 403
    assert denied.json()["error"]["code"] == "TRANSCRIPT_DOWNLOAD_NOT_ALLOWED"

    host_headers2, room_id2, eph_headers2 = await _setup_ended_ready_room(
        async_client,
        db_session,
        host_id="host-sum-api-5b",
        email="sum_api_5b@example.com",
        plan_code="BUSINESS",
        credits=Decimal("500.00"),
        allow_listener_download=True,
    )
    await async_client.post(f"/api/v1/rooms/{room_id2}/summary", headers=host_headers2)

    allowed = await async_client.get(f"/api/v1/rooms/{room_id2}/summary", headers=eph_headers2)
    assert allowed.status_code == 200
    assert allowed.json()["cached"] is True


async def test_delete_transcript_removes_summary(
    async_client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    from app.integrations.s3 import MockS3Client, get_s3_client

    host_headers, room_id, _ = await _setup_ended_ready_room(
        async_client,
        db_session,
        host_id="host-sum-api-6",
        email="sum_api_6@example.com",
        plan_code="PRO",
        credits=Decimal("500.00"),
    )
    gen = await async_client.post(f"/api/v1/rooms/{room_id}/summary", headers=host_headers)
    assert gen.status_code == 200

    del_res = await async_client.delete(
        f"/api/v1/rooms/{room_id}/transcripts", headers=host_headers
    )
    assert del_res.status_code == 204

    after = await async_client.get(f"/api/v1/rooms/{room_id}/summary", headers=host_headers)
    assert after.status_code == 404

    s3 = get_s3_client()
    assert isinstance(s3, MockS3Client)
    assert [k for k in s3.storage if k.startswith(f"transcripts/{room_id}/")] == []


async def test_room_analytics_api_json_csv_pdf_and_auth_gates(
    async_client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    from datetime import UTC, datetime, timedelta

    from app.models.room import UsageLedger

    # 1. PRO host gets BASIC analytics: KPIs & breakdown returned, detailed charts hidden, CSV 403.
    pro_headers, pro_room_id, eph_headers = await _setup_ended_ready_room(
        async_client,
        db_session,
        host_id="host-an-api-pro",
        email="an_api_pro@example.com",
        plan_code="PRO",
        credits=Decimal("500.00"),
    )
    t0 = datetime(2026, 12, 11, 10, 0, tzinfo=UTC)
    db_session.add(
        UsageLedger(
            room_id=pro_room_id,
            interval_index=1,
            start_time=t0,
            end_time=t0 + timedelta(seconds=15),
            duration_seconds=Decimal("15.00"),
            listener_seconds=30,
            peak_listeners=3,
            language_listener_seconds={"en-US": 20, "ja-JP": 10},
            audio_seconds=Decimal("10.00"),
            total_cost=Decimal("0.004000"),
            credits_deducted=Decimal("2.50"),
            deducted_breakdown={"promo": "2.50", "plan": "0.00", "topup": "0.00"},
        )
    )
    await db_session.commit()

    unauth = await async_client.get(f"/api/v1/rooms/{pro_room_id}/analytics")
    assert unauth.status_code == 401

    listener_denied = await async_client.get(
        f"/api/v1/rooms/{pro_room_id}/analytics", headers=eph_headers
    )
    assert listener_denied.status_code == 401

    pro_res = await async_client.get(f"/api/v1/rooms/{pro_room_id}/analytics", headers=pro_headers)
    assert pro_res.status_code == 200
    pro_data = pro_res.json()
    assert pro_data["analyticsLevel"] == "BASIC"
    assert pro_data["hasDetailedAnalytics"] is False
    assert pro_data["peakListeners"] == 3
    assert pro_data["timeline"] == []
    assert pro_data["languageDistribution"] == []
    assert pro_data["creditBreakdown"]["totalCredits"] == "2.50"

    pro_csv = await async_client.get(
        f"/api/v1/rooms/{pro_room_id}/analytics?format=csv", headers=pro_headers
    )
    assert pro_csv.status_code == 403
    assert pro_csv.json()["error"]["code"] == "UPGRADE_REQUIRED"

    # 2. BUSINESS host gets detailed JSON + CSV, PDF 403.
    biz_headers, biz_room_id, _ = await _setup_ended_ready_room(
        async_client,
        db_session,
        host_id="host-an-api-biz",
        email="an_api_biz@example.com",
        plan_code="BUSINESS",
        credits=Decimal("500.00"),
    )
    db_session.add(
        UsageLedger(
            room_id=biz_room_id,
            interval_index=1,
            start_time=t0,
            end_time=t0 + timedelta(seconds=15),
            duration_seconds=Decimal("15.00"),
            listener_seconds=45,
            peak_listeners=4,
            language_listener_seconds={"en-US": 45},
            audio_seconds=Decimal("10.00"),
            total_cost=Decimal("0.004000"),
            credits_deducted=Decimal("3.00"),
            deducted_breakdown={"promo": "3.00", "plan": "0.00", "topup": "0.00"},
        )
    )
    await db_session.commit()

    biz_json = await async_client.get(f"/api/v1/rooms/{biz_room_id}/analytics", headers=biz_headers)
    assert biz_json.status_code == 200
    biz_code = biz_json.json()["roomCode"]
    assert biz_json.json()["hasDetailedAnalytics"] is True
    assert len(biz_json.json()["timeline"]) == 1
    assert biz_json.json()["languageDistribution"][0]["languageCode"] == "en-US"

    biz_csv = await async_client.get(
        f"/api/v1/rooms/{biz_room_id}/analytics?format=csv", headers=biz_headers
    )
    assert biz_csv.status_code == 200
    assert "text/csv" in biz_csv.headers["content-type"]
    assert f"session-analytics-{biz_code}.csv" in biz_csv.headers["content-disposition"]

    biz_pdf = await async_client.get(
        f"/api/v1/rooms/{biz_room_id}/analytics?format=pdf", headers=biz_headers
    )
    assert biz_pdf.status_code == 403
    assert biz_pdf.json()["error"]["code"] == "UPGRADE_REQUIRED"

    # 3. ENTERPRISE host gets PDF export; other host gets 404.
    ent_headers, ent_room_id, _ = await _setup_ended_ready_room(
        async_client,
        db_session,
        host_id="host-an-api-ent",
        email="an_api_ent@example.com",
        plan_code="ENTERPRISE",
        credits=Decimal("500.00"),
    )
    ent_pdf = await async_client.get(
        f"/api/v1/rooms/{ent_room_id}/analytics?format=pdf", headers=ent_headers
    )
    assert ent_pdf.status_code == 200
    assert ent_pdf.headers["content-type"] == "application/pdf"
    assert ent_pdf.content.startswith(b"%PDF-")

    not_owner = await async_client.get(
        f"/api/v1/rooms/{ent_room_id}/analytics", headers=biz_headers
    )
    assert not_owner.status_code == 404
