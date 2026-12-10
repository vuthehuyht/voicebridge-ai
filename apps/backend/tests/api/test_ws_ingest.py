"""Integration tests for WS /ws/v1/rooms/{roomId}/ingest (EP05-S3 / TASK-AUD-05..08)."""

import asyncio
import time
from collections.abc import Generator
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock

import fakeredis.aioredis
import pytest
from fastapi.testclient import TestClient
from redis.exceptions import RedisError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from starlette.websockets import WebSocketDisconnect
from tests.conftest import TestSessionFactory

from app.api.deps import get_binary_redis, get_redis
from app.core.security import create_access_token, create_ephemeral_listener_token
from app.integrations.transcribe import MockTranscribeClient, set_transcribe_client
from app.main import app
from app.models.plan import Subscription
from app.models.room import Room
from app.models.user import User
from app.models.wallet import Wallet
from app.repositories.plan_repository import PlanRepository
from app.schemas.ws_protocol import CODEC_PCM_16KHZ, FLAG_VAD_SPEECH, BinaryAudioFrame
from app.services.listener_presence import LISTENER_PRESENCE_TTL_SECONDS
from app.ws.audio_ingest import WS_CLOSE_SUPERSEDED, audio_buffer_stream_key
from app.ws.handshake import (
    WS_CLOSE_CONFLICT,
    WS_CLOSE_FORBIDDEN,
    WS_CLOSE_NOT_FOUND,
    WS_CLOSE_SERVICE_UNAVAILABLE,
    WS_CLOSE_UNAUTHORIZED,
    get_ws_session_factory,
)

WsTestEnv = tuple[TestClient, fakeredis.aioredis.FakeRedis, fakeredis.aioredis.FakeRedis]


async def _seed_host_and_room(
    *,
    host_id: str = "host_ws_1",
    user_status: str = "ACTIVE",
    room_id: str = "rm_ws_1",
    room_code: str = "WS1-001",
    status: str = "ACTIVE",
    target_languages: list[str] | None = None,
    started_at: datetime | None = None,
) -> str:
    async with TestSessionFactory() as session:
        user = User(
            id=host_id,
            email=f"{host_id}@example.com",
            role="HOST",
            status=user_status,
        )
        wallet = Wallet(host_id=host_id, promo_credits=200)
        room = Room(
            id=room_id,
            host_id=host_id,
            room_code=room_code,
            title="WS Ingest Room",
            mode="BROADCAST",
            source_language="vi-VN",
            target_languages=target_languages or ["en-US"],
            host_token_hash="test_hash",
            status=status,
            started_at=started_at,
        )
        session.add_all([user, wallet, room])
        await session.commit()

    return create_access_token(subject=host_id)


@pytest.fixture
def ws_test_env() -> Generator[WsTestEnv, None, None]:
    text_redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    bin_redis = fakeredis.aioredis.FakeRedis(decode_responses=False)

    async def override_get_redis() -> fakeredis.aioredis.FakeRedis:
        return text_redis

    async def override_get_binary_redis() -> fakeredis.aioredis.FakeRedis:
        return bin_redis

    def override_ws_session_factory() -> async_sessionmaker[AsyncSession]:
        return TestSessionFactory

    app.dependency_overrides[get_redis] = override_get_redis
    app.dependency_overrides[get_binary_redis] = override_get_binary_redis
    app.dependency_overrides[get_ws_session_factory] = override_ws_session_factory

    with TestClient(app) as client:
        yield client, text_redis, bin_redis

    app.dependency_overrides.clear()


async def test_ws_ingest_accepts_active_host_sends_handshake_ack_and_streams_binary(
    ws_test_env: WsTestEnv,
) -> None:
    client, _text_redis, bin_redis = ws_test_env
    set_transcribe_client(MockTranscribeClient(auto_emit_on_audio=False))
    token = await _seed_host_and_room(status="ACTIVE")

    frame = BinaryAudioFrame(
        seq_id=1,
        timestamp_ms=1764325200100,
        codec=CODEC_PCM_16KHZ,
        flags=FLAG_VAD_SPEECH,
        audio_payload=b"\x0a\x0b" * 1600,
    )

    with client.websocket_connect(f"/ws/v1/rooms/rm_ws_1/ingest?token={token}") as ws:
        # Initial handshake STREAM_ACK synchronizes sequence watermarks.
        initial_ack = ws.receive_json()
        assert initial_ack == {
            "event": "STREAM_ACK",
            "lastReceivedSeq": 0,
            "lastCommittedSeq": 0,
        }

        ws.send_bytes(frame.to_bytes())
        ws.send_json({"type": "PING"})
        pong = ws.receive_json()
        assert pong["event"] == "PONG"

        ws.send_json({"type": "END_OF_SPEECH"})
        ack = ws.receive_json()
        assert ack["event"] == "STREAM_ACK"
        assert ack["lastReceivedSeq"] == 1
        assert ack["lastCommittedSeq"] == 0

    entries = await bin_redis.xrange(audio_buffer_stream_key("rm_ws_1"))
    assert len(entries) == 1
    assert entries[0][1][b"seq"] == b"1"
    assert len(entries[0][1][b"data"]) == 3200


async def test_ws_ingest_newer_connection_takes_over_and_old_one_closes_with_4410(
    ws_test_env: WsTestEnv,
) -> None:
    # A Host reconnecting after a network drop must not be locked out while the server
    # still holds the dead socket: the newest connection wins, the old one is closed.
    client, _, _ = ws_test_env
    token = await _seed_host_and_room(
        host_id="host_dup",
        room_id="rm_dup",
        room_code="DUP-001",
        status="ACTIVE",
    )

    with client.websocket_connect(f"/ws/v1/rooms/rm_dup/ingest?token={token}") as ws1:
        ws1.receive_json()  # initial STREAM_ACK
        with client.websocket_connect(f"/ws/v1/rooms/rm_dup/ingest?token={token}") as ws2:
            assert ws2.receive_json()["event"] == "STREAM_ACK"
            with pytest.raises(WebSocketDisconnect) as exc_old:
                for _ in range(50):  # periodic ACKs until the lock refresh notices
                    ws1.receive_json()
            assert exc_old.value.code == WS_CLOSE_SUPERSEDED
            assert ws2.receive_json()["event"] == "STREAM_ACK"


async def test_ws_ingest_rejects_idle_room_with_4409(
    ws_test_env: WsTestEnv,
) -> None:
    client, _, _ = ws_test_env
    token = await _seed_host_and_room(room_id="rm_idle_1", room_code="IDL-001", status="IDLE")

    with pytest.raises(WebSocketDisconnect) as exc_info:
        with client.websocket_connect(f"/ws/v1/rooms/rm_idle_1/ingest?token={token}") as ws:
            ws.receive_json()
    assert exc_info.value.code == WS_CLOSE_CONFLICT


async def test_ws_ingest_enforces_auth_ownership_suspended_and_not_found_close_codes(
    ws_test_env: WsTestEnv,
) -> None:
    client, _, _ = ws_test_env
    await _seed_host_and_room(host_id="host_owner", room_id="rm_owned", room_code="OWN-001")
    other_token = await _seed_host_and_room(
        host_id="host_other",
        room_id="rm_other",
        room_code="OTH-001",
    )
    suspended_token = await _seed_host_and_room(
        host_id="host_suspended",
        user_status="SUSPENDED",
        room_id="rm_susp",
        room_code="SUS-001",
    )

    # Missing token -> 4401 Unauthorized
    with pytest.raises(WebSocketDisconnect) as exc_missing:
        with client.websocket_connect("/ws/v1/rooms/rm_owned/ingest") as ws:
            ws.receive_json()
    assert exc_missing.value.code == WS_CLOSE_UNAUTHORIZED

    # Suspended host -> 4403 Forbidden
    with pytest.raises(WebSocketDisconnect) as exc_susp:
        with client.websocket_connect(f"/ws/v1/rooms/rm_susp/ingest?token={suspended_token}") as ws:
            ws.receive_json()
    assert exc_susp.value.code == WS_CLOSE_FORBIDDEN

    # Another host trying to ingest into host_owner's room -> 4403 Forbidden
    with pytest.raises(WebSocketDisconnect) as exc_forbidden:
        with client.websocket_connect(f"/ws/v1/rooms/rm_owned/ingest?token={other_token}") as ws:
            ws.receive_json()
    assert exc_forbidden.value.code == WS_CLOSE_FORBIDDEN

    # Guest ephemeral listener JWT must be rejected with 4401 Unauthorized
    guest_token = create_ephemeral_listener_token(
        listener_id="gst_1",
        room_id="rm_owned",
        display_name="Guest",
        preferred_lang="en-US",
    )
    with pytest.raises(WebSocketDisconnect) as exc_guest:
        with client.websocket_connect(f"/ws/v1/rooms/rm_owned/ingest?token={guest_token}") as ws:
            ws.receive_json()
    assert exc_guest.value.code == WS_CLOSE_UNAUTHORIZED

    # Non-existent room -> 4404 Not Found
    with pytest.raises(WebSocketDisconnect) as exc_not_found:
        with client.websocket_connect(f"/ws/v1/rooms/rm_missing/ingest?token={other_token}") as ws:
            ws.receive_json()
    assert exc_not_found.value.code == WS_CLOSE_NOT_FOUND


async def test_ws_ingest_streams_source_transcript_events(ws_test_env: WsTestEnv) -> None:
    client, _text_redis, _bin_redis = ws_test_env
    token = await _seed_host_and_room(
        host_id="host_stt_int",
        room_id="rm_stt_int",
        room_code="STT-INT-1",
    )

    frame = BinaryAudioFrame(
        seq_id=1,
        timestamp_ms=1_700_000_001_000,
        codec=CODEC_PCM_16KHZ,
        flags=FLAG_VAD_SPEECH,
        audio_payload=b"\x01\x02" * 160,
    ).to_bytes()

    received: list[dict[str, object]] = []
    with client.websocket_connect(f"/ws/v1/rooms/rm_stt_int/ingest?token={token}") as ws:
        # Initial STREAM_ACK on connect
        initial_ack = ws.receive_json()
        assert initial_ack["event"] == "STREAM_ACK"

        ws.send_bytes(frame)
        ws.send_json({"type": "END_OF_SPEECH"})

        # Read until we observe final SOURCE_TRANSCRIPT and final SUBTITLE_SEGMENT
        for _ in range(12):
            msg = ws.receive_json()
            received.append(msg)
            final_subtitles = [
                m for m in received if m.get("event") == "SUBTITLE_SEGMENT" and m.get("isFinal")
            ]
            if final_subtitles:
                break

    partials = [
        m for m in received if m.get("event") == "SOURCE_TRANSCRIPT" and m.get("isFinal") is False
    ]
    finals = [
        m for m in received if m.get("event") == "SOURCE_TRANSCRIPT" and m.get("isFinal") is True
    ]
    final_subs = [
        m for m in received if m.get("event") == "SUBTITLE_SEGMENT" and m.get("isFinal") is True
    ]
    assert len(partials) >= 1
    assert len(finals) == 1
    assert finals[0]["sourceLang"] == "vi-VN"
    assert finals[0]["seqEnd"] == 1
    assert len(final_subs) == 1
    assert final_subs[0]["targetLang"] == "en-US"
    assert str(final_subs[0]["translatedText"]).startswith("[en-US] ")
    assert final_subs[0]["ttsAudioUrl"] is None


async def test_ws_subscribe_streams_live_subtitles_and_supports_switch_lang(
    ws_test_env: WsTestEnv,
) -> None:
    client, text_redis, _bin_redis = ws_test_env
    host_token = await _seed_host_and_room(
        host_id="host_sub_1",
        room_id="rm_sub_1",
        room_code="SUB-1",
        target_languages=["en-US", "ja-JP"],
    )
    listener_token = create_ephemeral_listener_token(
        listener_id="lst_sub_1",
        room_id="rm_sub_1",
        display_name="Minh",
        preferred_lang="en-US",
    )
    wrong_room_token = create_ephemeral_listener_token(
        listener_id="lst_wrong",
        room_id="rm_other",
        display_name="Other",
        preferred_lang="en-US",
    )

    with pytest.raises(WebSocketDisconnect) as exc_wrong:
        with client.websocket_connect(
            f"/ws/v1/rooms/rm_sub_1/subscribe?token={wrong_room_token}&lang=en-US"
        ) as ws:
            ws.receive_json()
    assert exc_wrong.value.code == WS_CLOSE_FORBIDDEN

    await text_redis.zadd("room:{rm_sub_1}:listeners", {"lst_sub_1": time.time()})

    with (
        client.websocket_connect(
            f"/ws/v1/rooms/rm_sub_1/subscribe?token={listener_token}&lang=en-US"
        ) as sub_ws,
        client.websocket_connect(f"/ws/v1/rooms/rm_sub_1/ingest?token={host_token}") as host_ws,
    ):
        subscribed = sub_ws.receive_json()
        assert subscribed == {
            "event": "SUBSCRIBED",
            "roomId": "rm_sub_1",
            "lang": "en-US",
            "lastSeq": 0,
            "speakerStatus": "ONLINE",
            "backfillVersion": 0,
        }

        initial_ack = host_ws.receive_json()
        assert initial_ack["event"] == "STREAM_ACK"

        frame = BinaryAudioFrame(
            seq_id=1,
            timestamp_ms=1_700_000_002_000,
            codec=CODEC_PCM_16KHZ,
            flags=FLAG_VAD_SPEECH,
            audio_payload=b"\x01\x02" * 160,
        ).to_bytes()
        host_ws.send_bytes(frame)
        host_ws.send_json({"type": "END_OF_SPEECH"})

        sub_events: list[dict[str, object]] = []
        for _ in range(4):
            ev = sub_ws.receive_json()
            sub_events.append(ev)
            if ev.get("event") == "SUBTITLE_SEGMENT" and ev.get("isFinal") is True:
                break

        assert any(
            e.get("event") == "SUBTITLE_SEGMENT"
            and e.get("targetLang") == "en-US"
            and e.get("isFinal") is True
            for e in sub_events
        )

        sub_ws.send_json({"type": "SWITCH_LANG", "lang": "ja-JP"})
        switched = sub_ws.receive_json()
        assert switched == {"event": "SUBSCRIBED", "roomId": "rm_sub_1", "lang": "ja-JP"}

        sub_ws.send_json({"type": "SWITCH_LANG", "lang": "xx-BAD"})
        err_lang = sub_ws.receive_json()
        assert err_lang["event"] == "ERROR"
        assert err_lang["code"] == "UNSUPPORTED_LANGUAGE"

        sub_ws.send_json({"type": "PING"})
        pong = sub_ws.receive_json()
        assert pong["event"] == "PONG"


async def test_ws_subscribe_ignores_non_object_text_frames(ws_test_env: WsTestEnv) -> None:
    client, text_redis, _bin_redis = ws_test_env
    await _seed_host_and_room(
        host_id="host_sub_junk",
        room_id="rm_sub_junk",
        room_code="SUB-JUNK",
        target_languages=["en-US"],
    )
    listener_token = create_ephemeral_listener_token(
        listener_id="lst_sub_junk",
        room_id="rm_sub_junk",
        display_name="Lan",
        preferred_lang="en-US",
    )
    await text_redis.zadd("room:{rm_sub_junk}:listeners", {"lst_sub_junk": time.time()})

    with client.websocket_connect(
        f"/ws/v1/rooms/rm_sub_junk/subscribe?token={listener_token}"
    ) as sub_ws:
        assert sub_ws.receive_json()["event"] == "SUBSCRIBED"

        sub_ws.send_text("not json")
        sub_ws.send_text("[1, 2]")
        sub_ws.send_text("")
        sub_ws.send_json({"type": "PING"})

        # Only the PING is answered; the malformed frames neither reply nor close the socket.
        assert sub_ws.receive_json()["event"] == "PONG"


async def test_ws_subscribe_enforces_auth_and_ended_room_close_codes(
    ws_test_env: WsTestEnv,
) -> None:
    client, _text_redis, _bin_redis = ws_test_env
    await _seed_host_and_room(
        host_id="host_sub_ended",
        room_id="rm_sub_ended",
        room_code="SUB-END",
        status="ENDED",
    )
    ended_listener = create_ephemeral_listener_token(
        listener_id="lst_end",
        room_id="rm_sub_ended",
        display_name="Late",
        preferred_lang="en-US",
    )
    other_host_token = await _seed_host_and_room(
        host_id="other_host_sub",
        room_id="rm_other_sub",
        room_code="OTH-SUB",
    )

    with pytest.raises(WebSocketDisconnect) as exc_unauth:
        with client.websocket_connect("/ws/v1/rooms/rm_sub_ended/subscribe") as ws:
            ws.receive_json()
    assert exc_unauth.value.code == WS_CLOSE_UNAUTHORIZED

    with pytest.raises(WebSocketDisconnect) as exc_missing:
        with client.websocket_connect(
            f"/ws/v1/rooms/rm_missing/subscribe?token={other_host_token}"
        ) as ws:
            ws.receive_json()
    assert exc_missing.value.code == WS_CLOSE_NOT_FOUND

    with pytest.raises(WebSocketDisconnect) as exc_ended:
        with client.websocket_connect(
            f"/ws/v1/rooms/rm_sub_ended/subscribe?token={ended_listener}"
        ) as ws:
            ws.receive_json()
    assert exc_ended.value.code == WS_CLOSE_CONFLICT


async def test_ws_subscribe_requires_active_listener_and_limits_connections_per_listener(
    ws_test_env: WsTestEnv,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, text_redis, _bin_redis = ws_test_env
    host_token = await _seed_host_and_room(
        host_id="host_sub_cap",
        room_id="rm_sub_cap",
        room_code="SUB-CAP",
        target_languages=["en-US"],
    )
    listener_token = create_ephemeral_listener_token(
        listener_id="lst_cap",
        room_id="rm_sub_cap",
        display_name="Cap",
        preferred_lang="en-US",
    )

    # 1) Listener not active in Redis -> rejected with 4403
    with pytest.raises(WebSocketDisconnect) as exc_inactive:
        with client.websocket_connect(
            f"/ws/v1/rooms/rm_sub_cap/subscribe?token={listener_token}"
        ) as ws:
            ws.receive_json()
    assert exc_inactive.value.code == WS_CLOSE_FORBIDDEN

    # 2) Expired listener (>TTL) -> rejected with 4403
    await text_redis.zadd(
        "room:{rm_sub_cap}:listeners",
        {"lst_cap": time.time() - (LISTENER_PRESENCE_TTL_SECONDS + 15)},
    )
    with pytest.raises(WebSocketDisconnect) as exc_expired:
        with client.websocket_connect(
            f"/ws/v1/rooms/rm_sub_cap/subscribe?token={listener_token}"
        ) as ws:
            ws.receive_json()
    assert exc_expired.value.code == WS_CLOSE_FORBIDDEN

    # 3) Active listener allows 2 concurrent sockets, rejects 3rd with 4409, and releases on close
    await text_redis.zadd("room:{rm_sub_cap}:listeners", {"lst_cap": time.time()})
    with client.websocket_connect(
        f"/ws/v1/rooms/rm_sub_cap/subscribe?token={listener_token}"
    ) as ws1:
        assert ws1.receive_json()["event"] == "SUBSCRIBED"
        with client.websocket_connect(
            f"/ws/v1/rooms/rm_sub_cap/subscribe?token={listener_token}"
        ) as ws2:
            assert ws2.receive_json()["event"] == "SUBSCRIBED"
            with pytest.raises(WebSocketDisconnect) as exc_cap:
                with client.websocket_connect(
                    f"/ws/v1/rooms/rm_sub_cap/subscribe?token={listener_token}"
                ) as ws3:
                    ws3.receive_json()
            assert exc_cap.value.code == WS_CLOSE_CONFLICT

        # ws2 closed -> slot freed, can connect again
        with client.websocket_connect(
            f"/ws/v1/rooms/rm_sub_cap/subscribe?token={listener_token}"
        ) as ws2_retry:
            assert ws2_retry.receive_json()["event"] == "SUBSCRIBED"

    # 4) Host token does not require Redis listener presence
    with client.websocket_connect(
        f"/ws/v1/rooms/rm_sub_cap/subscribe?token={host_token}"
    ) as host_ws:
        assert host_ws.receive_json()["event"] == "SUBSCRIBED"

    # 5) Redis outage during handshake fails closed with 4503
    monkeypatch.setattr(text_redis, "zscore", AsyncMock(side_effect=RedisError("redis down")))
    with pytest.raises(WebSocketDisconnect) as exc_redis:
        with client.websocket_connect(
            f"/ws/v1/rooms/rm_sub_cap/subscribe?token={listener_token}"
        ) as ws:
            ws.receive_json()
    assert exc_redis.value.code == WS_CLOSE_SERVICE_UNAVAILABLE


async def test_ws_subscribe_closes_connection_when_listener_expires_mid_session(
    ws_test_env: WsTestEnv,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import app.ws.v1.subscribe as subscribe_mod

    client, text_redis, _bin_redis = ws_test_env
    await _seed_host_and_room(
        host_id="host_sub_expire",
        room_id="rm_sub_expire",
        room_code="SUB-EXP",
        target_languages=["en-US"],
    )
    listener_token = create_ephemeral_listener_token(
        listener_id="lst_exp",
        room_id="rm_sub_expire",
        display_name="Exp",
        preferred_lang="en-US",
    )
    await text_redis.zadd("room:{rm_sub_expire}:listeners", {"lst_exp": time.time()})
    monkeypatch.setattr(subscribe_mod, "LISTENER_PRESENCE_RECHECK_INTERVAL_SECONDS", 0.05)

    with client.websocket_connect(
        f"/ws/v1/rooms/rm_sub_expire/subscribe?token={listener_token}"
    ) as ws:
        assert ws.receive_json()["event"] == "SUBSCRIBED"
        await text_redis.zrem("room:{rm_sub_expire}:listeners", "lst_exp")
        with pytest.raises(WebSocketDisconnect) as exc_closed:
            ws.receive_json()
        assert exc_closed.value.code == WS_CLOSE_FORBIDDEN


async def test_ws_subscribe_tolerates_transient_redis_error_during_recheck(
    ws_test_env: WsTestEnv,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import app.ws.v1.subscribe as subscribe_mod

    client, text_redis, _bin_redis = ws_test_env
    await _seed_host_and_room(
        host_id="host_sub_flaky",
        room_id="rm_sub_flaky",
        room_code="SUB-FLK",
        target_languages=["en-US"],
    )
    listener_token = create_ephemeral_listener_token(
        listener_id="lst_flaky",
        room_id="rm_sub_flaky",
        display_name="Flaky",
        preferred_lang="en-US",
    )
    await text_redis.zadd("room:{rm_sub_flaky}:listeners", {"lst_flaky": time.time()})
    monkeypatch.setattr(subscribe_mod, "LISTENER_PRESENCE_RECHECK_INTERVAL_SECONDS", 0.05)

    with client.websocket_connect(
        f"/ws/v1/rooms/rm_sub_flaky/subscribe?token={listener_token}"
    ) as ws:
        assert ws.receive_json()["event"] == "SUBSCRIBED"
        monkeypatch.setattr(text_redis, "zscore", AsyncMock(side_effect=RedisError("transient")))
        await asyncio.sleep(0.12)
        ws.send_json({"type": "PING"})
        assert ws.receive_json()["event"] == "PONG"


async def test_ws_ingest_gates_tts_pipeline_on_host_plan_allow_tts_entitlement(
    ws_test_env: WsTestEnv,
) -> None:
    """FREE hosts never get a TTS pipeline attached; PRO+ hosts do (FR-305, EP06-S3)."""
    client, text_redis, _bin_redis = ws_test_env

    async def _seed_host_with_plan(
        *, host_id: str, room_id: str, room_code: str, plan_code: str
    ) -> str:
        async with TestSessionFactory() as session:
            plan_repo = PlanRepository(session)
            await plan_repo.seed_default_catalog()
            plan = await plan_repo.get_plan_by_code(plan_code)
            assert plan is not None
            session.add(
                User(id=host_id, email=f"{host_id}@example.com", role="HOST", status="ACTIVE")
            )
            await session.flush()
            session.add(
                Subscription(
                    host_id=host_id,
                    plan_id=plan.id,
                    status="ACTIVE",
                    payment_provider="SYSTEM",
                    cancel_at_period_end=False,
                )
            )
            session.add(Wallet(host_id=host_id, promo_credits=200))
            session.add(
                Room(
                    id=room_id,
                    host_id=host_id,
                    room_code=room_code,
                    title="TTS Gate Room",
                    mode="BROADCAST",
                    source_language="vi-VN",
                    target_languages=["en-US"],
                    host_token_hash="test_hash",
                    status="ACTIVE",
                )
            )
            await session.commit()
        return create_access_token(subject=host_id)

    free_token = await _seed_host_with_plan(
        host_id="host_tts_free", room_id="rm_tts_free", room_code="TTS-FREE", plan_code="FREE"
    )
    pro_token = await _seed_host_with_plan(
        host_id="host_tts_pro", room_id="rm_tts_pro", room_code="TTS-PRO", plan_code="PRO"
    )

    def _make_frame(ts: int) -> bytes:
        return BinaryAudioFrame(
            seq_id=1,
            timestamp_ms=ts,
            codec=CODEC_PCM_16KHZ,
            flags=FLAG_VAD_SPEECH,
            audio_payload=b"\x01\x02" * 160,
        ).to_bytes()

    # FREE host: no TTS pipeline is attached regardless of tts_count -> ttsAudioUrl stays null.
    await text_redis.hset("room:{rm_tts_free}:tts_count", mapping={"en-US": 1})
    received: list[dict[str, object]] = []
    with client.websocket_connect(f"/ws/v1/rooms/rm_tts_free/ingest?token={free_token}") as ws:
        ws.receive_json()  # initial STREAM_ACK
        ws.send_bytes(_make_frame(1_700_000_003_000))
        ws.send_json({"type": "END_OF_SPEECH"})
        for _ in range(12):
            msg = ws.receive_json()
            received.append(msg)
            if any(m.get("event") == "SUBTITLE_SEGMENT" and m.get("isFinal") for m in received):
                break
    final_subs = [m for m in received if m.get("event") == "SUBTITLE_SEGMENT" and m.get("isFinal")]
    assert len(final_subs) == 1
    assert final_subs[0]["ttsAudioUrl"] is None

    # PRO host with the same tts_count > 0: the TTS pipeline is attached, so a follow-up
    # SUBTITLE_SEGMENT with a real ttsAudioUrl eventually arrives for this segment.
    await text_redis.hset("room:{rm_tts_pro}:tts_count", mapping={"en-US": 1})
    received_pro: list[dict[str, object]] = []
    with client.websocket_connect(f"/ws/v1/rooms/rm_tts_pro/ingest?token={pro_token}") as ws:
        ws.receive_json()  # initial STREAM_ACK
        ws.send_bytes(_make_frame(1_700_000_004_000))
        ws.send_json({"type": "END_OF_SPEECH"})
        for _ in range(12):
            msg = ws.receive_json()
            received_pro.append(msg)
            if any(
                m.get("event") == "SUBTITLE_SEGMENT"
                and m.get("isFinal")
                and m.get("ttsAudioUrl") is not None
                for m in received_pro
            ):
                break
    assert any(
        m.get("event") == "SUBTITLE_SEGMENT"
        and m.get("isFinal")
        and m.get("ttsAudioUrl") is not None
        for m in received_pro
    )


async def test_ws_ingest_stamps_source_transcript_with_time_since_room_start(
    ws_test_env: WsTestEnv,
) -> None:
    client, _, _ = ws_test_env
    set_transcribe_client(MockTranscribeClient(auto_emit_on_audio=True))
    token = await _seed_host_and_room(
        host_id="host_clock",
        room_id="rm_clock_ws",
        room_code="CLK-001",
        started_at=datetime.now(UTC) - timedelta(seconds=60),
    )
    # Host clock deliberately far in the past: the server must not trust it as wall time.
    frame = BinaryAudioFrame(
        seq_id=1,
        timestamp_ms=1_000,
        codec=CODEC_PCM_16KHZ,
        flags=FLAG_VAD_SPEECH,
        audio_payload=b"\x0a\x0b" * 1600,
    )

    with client.websocket_connect(f"/ws/v1/rooms/rm_clock_ws/ingest?token={token}") as ws:
        ws.receive_json()  # handshake STREAM_ACK
        ws.send_bytes(frame.to_bytes())
        message = ws.receive_json()
        while message.get("event") != "SOURCE_TRANSCRIPT":
            message = ws.receive_json()

    assert 59_000 <= message["startTimeMs"] <= 62_000


async def test_prior_duration_seconds_does_not_double_count_when_segment_started_at_missing() -> (
    None
):
    import fakeredis.aioredis

    from app.models.room import Room
    from app.ws.v1.ingest import _prior_duration_seconds

    redis_client = fakeredis.aioredis.FakeRedis(decode_responses=True)
    now = 1_700_000_600.0
    room = Room(
        id="rm_prior_cap",
        host_id="host_prior",
        room_code="PRI-001",
        status="ACTIVE",
        total_duration_sec=300,
        started_at=datetime.fromtimestamp(now - 600, tz=UTC),
    )

    prior = await _prior_duration_seconds(redis_client, room, now)
    assert prior == 600
    await redis_client.aclose()


async def test_ingest_handshake_accept_failure_releases_owner_lock_and_billing_session(
    ws_test_env: WsTestEnv,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from typing import Any
    from unittest.mock import AsyncMock

    from starlette.websockets import WebSocket as StarletteWebSocket

    from app.ws.v1 import ingest as ingest_mod

    client, text_redis, _ = ws_test_env
    token = await _seed_host_and_room(
        host_id="host_hs_fail",
        room_id="rm_hs_fail",
        room_code="HSF-001",
    )
    fake_billing: Any = AsyncMock()
    fake_billing.release = AsyncMock()

    async def fake_start_billing(*_args: object, **_kwargs: object) -> Any:
        return fake_billing

    async def fail_accept(_self: StarletteWebSocket) -> None:
        raise RuntimeError("client aborted mid-handshake")

    monkeypatch.setattr(ingest_mod, "_start_billing_session", fake_start_billing)
    monkeypatch.setattr(StarletteWebSocket, "accept", fail_accept)

    with (
        pytest.raises(RuntimeError, match="client aborted mid-handshake"),
        client.websocket_connect(f"/ws/v1/rooms/rm_hs_fail/ingest?token={token}"),
    ):
        pass

    fake_billing.release.assert_awaited_once()
    assert await text_redis.get("room:{rm_hs_fail}:ingest_owner") is None


async def test_subscribe_send_timeout_unregisters_stalled_subscriber(
    ws_test_env: WsTestEnv,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.ws.subtitle_hub import RoomSubtitleHub
    from app.ws.v1 import subscribe as subscribe_mod

    _, text_redis, _ = ws_test_env
    hub = RoomSubtitleHub()
    subscriber = hub.subscribe("rm_sub_to", "en-US")
    monkeypatch.setattr(subscribe_mod, "SUBSCRIBE_SEND_TIMEOUT_SECONDS", 0.05)

    class _WedgedWs:
        def __init__(self) -> None:
            self.calls = 0

        async def send_json(self, _payload: dict[str, object]) -> None:
            self.calls += 1
            if self.calls >= 2:
                await asyncio.sleep(1.0)

        async def receive(self) -> dict[str, object]:
            await asyncio.Event().wait()
            return {}

        async def close(self, **_kwargs: object) -> None:
            return None

    await subscriber.queue.put({"event": "SUBTITLE_SEGMENT", "text": "hello"})
    await subscribe_mod._serve_subtitle_subscriber(
        _WedgedWs(),  # type: ignore[arg-type]
        hub,
        subscriber,
        "rm_sub_to",
        "en-US",
        {"en-US"},
        redis_client=text_redis,
        listener_id=None,
    )


async def test_ws_subscribe_rejects_expired_listener_and_host_tokens_with_4401(
    ws_test_env: WsTestEnv,
) -> None:
    import jwt

    from app.core.config import get_settings

    client, _text_redis, _bin_redis = ws_test_env
    await _seed_host_and_room(
        host_id="host_sub_exp_tok",
        room_id="rm_sub_exp_tok",
        room_code="SUB-EXP",
        target_languages=["en-US"],
    )
    settings = get_settings().security
    past = int(time.time()) - 120
    expired_listener = jwt.encode(
        {
            "sub": "lst_exp_1",
            "role": "LISTENER",
            "type": "EPHEMERAL_LISTENER",
            "room_id": "rm_sub_exp_tok",
            "permissions": ["SUBSCRIBE"],
            "allowed_channels": ["rooms/rm_sub_exp_tok/lang/*"],
            "iat": past - 300,
            "exp": past,
        },
        settings.jwt_secret_key,
        algorithm=settings.jwt_algorithm,
    )
    expired_host = create_access_token(
        subject="host_sub_exp_tok",
        expires_delta=timedelta(seconds=-60),
    )

    for bad_token in (expired_listener, expired_host):
        with pytest.raises(WebSocketDisconnect) as exc_info:
            with client.websocket_connect(
                f"/ws/v1/rooms/rm_sub_exp_tok/subscribe?token={bad_token}"
            ) as ws:
                ws.receive_json()
        assert exc_info.value.code == WS_CLOSE_UNAUTHORIZED


async def test_ws_ingest_reconnect_with_last_committed_lt_last_received_replays_frames(
    ws_test_env: WsTestEnv,
) -> None:
    client, _text_redis, _bin_redis = ws_test_env
    # Disable auto-emit so seq=1,2 stay uncommitted in the Redis Stream buffer.
    set_transcribe_client(MockTranscribeClient(auto_emit_on_audio=False))
    token = await _seed_host_and_room(
        host_id="host_reconn_1",
        room_id="rm_reconn_1",
        room_code="RCN-001",
    )

    # 1. Connect and send 2 speech frames without any Final segment commit.
    with client.websocket_connect(f"/ws/v1/rooms/rm_reconn_1/ingest?token={token}") as ws:
        ack1 = ws.receive_json()
        assert ack1["event"] == "STREAM_ACK"
        for seq in (1, 2):
            frame = BinaryAudioFrame(
                seq_id=seq,
                timestamp_ms=seq * 100,
                codec=CODEC_PCM_16KHZ,
                flags=FLAG_VAD_SPEECH,
                audio_payload=b"\x01\x02" * 160,
            ).to_bytes()
            ws.send_bytes(frame)
        ws.send_json({"type": "PING"})
        assert ws.receive_json()["event"] == "PONG"

    # 2. Reconnect with lastCommittedSeq=0 < lastReceivedSeq=2 -> server replays buffered frames.
    replayed_seqs: list[int] = []
    replay_client = MockTranscribeClient(auto_emit_on_audio=True)
    orig_start_stream = replay_client.start_stream

    async def _spy_start_stream(*args: object, **kwargs: object) -> object:
        stt_sess = await orig_start_stream(*args, **kwargs)  # type: ignore[arg-type]
        orig_send = stt_sess.send_audio

        async def _spy_send(pcm: bytes, *, seq_id: int, timestamp_ms: int) -> None:
            replayed_seqs.append(seq_id)
            await orig_send(pcm, seq_id=seq_id, timestamp_ms=timestamp_ms)

        stt_sess.send_audio = _spy_send  # type: ignore[method-assign]
        return stt_sess

    replay_client.start_stream = _spy_start_stream  # type: ignore[method-assign]
    set_transcribe_client(replay_client)

    with client.websocket_connect(
        f"/ws/v1/rooms/rm_reconn_1/ingest?token={token}&lastCommittedSeq=0"
    ) as ws2:
        ack2 = ws2.receive_json()
        assert ack2["event"] == "STREAM_ACK"
        assert ack2["lastCommittedSeq"] == 0
        assert ack2["lastReceivedSeq"] == 2
        # Drain events until replay finishes sending both frames and emits SOURCE_TRANSCRIPT.
        seen_events: list[str] = []
        for _ in range(10):
            msg = ws2.receive_json()
            seen_events.append(str(msg.get("event")))
            if len(replayed_seqs) == 2 and "SOURCE_TRANSCRIPT" in seen_events:
                break
        assert "SOURCE_TRANSCRIPT" in seen_events
        assert replayed_seqs == [1, 2]


async def test_ws_subscribe_closes_with_4409_when_host_ends_room_over_rest(
    ws_test_env: WsTestEnv,
) -> None:
    from collections.abc import AsyncGenerator

    from app.core.db import get_db

    client, text_redis, _bin_redis = ws_test_env
    host_token = await _seed_host_and_room(
        host_id="host_sub_end",
        room_id="rm_sub_end",
        room_code="SUB-END",
        target_languages=["en-US"],
        started_at=datetime.now(UTC),
    )

    async def override_get_db() -> AsyncGenerator[AsyncSession, None]:
        async with TestSessionFactory() as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db
    listener_token = create_ephemeral_listener_token(
        listener_id="lst_sub_end",
        room_id="rm_sub_end",
        display_name="End",
        preferred_lang="en-US",
    )
    await text_redis.zadd("room:{rm_sub_end}:listeners", {"lst_sub_end": time.time()})

    with client.websocket_connect(
        f"/ws/v1/rooms/rm_sub_end/subscribe?token={listener_token}"
    ) as sub_ws:
        assert sub_ws.receive_json()["event"] == "SUBSCRIBED"

        end_res = client.post(
            "/api/v1/rooms/rm_sub_end/state",
            json={"action": "END_ROOM"},
            headers={"Authorization": f"Bearer {host_token}"},
        )
        assert end_res.status_code == 200

        # ROOM_ENDED travels over the subtitle bus and closes every subscriber of the room.
        with pytest.raises(WebSocketDisconnect) as exc_closed:
            sub_ws.receive_json()
        assert exc_closed.value.code == WS_CLOSE_CONFLICT


async def test_ws_ingest_and_subscribe_reject_with_1012_when_draining(
    ws_test_env: WsTestEnv,
) -> None:
    from app.core.lifecycle import get_drain_coordinator, reset_drain_coordinator
    from app.ws.handshake import WS_CLOSE_SERVICE_RESTART

    client, _text_redis, _bin_redis = ws_test_env
    reset_drain_coordinator()
    try:
        get_drain_coordinator().begin_drain("TASK_DRAINING")
        with pytest.raises(WebSocketDisconnect) as exc_ingest:
            with client.websocket_connect("/ws/v1/rooms/rm_drain/ingest") as ws:
                ws.receive_json()
        assert exc_ingest.value.code == WS_CLOSE_SERVICE_RESTART

        with pytest.raises(WebSocketDisconnect) as exc_sub:
            with client.websocket_connect("/ws/v1/rooms/rm_drain/subscribe") as ws:
                ws.receive_json()
        assert exc_sub.value.code == WS_CLOSE_SERVICE_RESTART
    finally:
        reset_drain_coordinator()
