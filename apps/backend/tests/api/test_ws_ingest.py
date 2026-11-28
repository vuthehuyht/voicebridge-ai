"""Integration tests for WS /ws/v1/rooms/{roomId}/ingest (EP05-S3 / TASK-AUD-05..08)."""

from collections.abc import Generator

import fakeredis.aioredis
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from starlette.websockets import WebSocketDisconnect
from tests.conftest import TestSessionFactory

from app.api.deps import get_binary_redis, get_redis
from app.core.security import create_access_token, create_ephemeral_listener_token
from app.main import app
from app.models.room import Room
from app.models.user import User
from app.models.wallet import Wallet
from app.schemas.ws_protocol import CODEC_PCM_16KHZ, FLAG_VAD_SPEECH, BinaryAudioFrame
from app.ws.audio_ingest import audio_buffer_stream_key
from app.ws.router import (
    WS_CLOSE_CONFLICT,
    WS_CLOSE_FORBIDDEN,
    WS_CLOSE_NOT_FOUND,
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
            target_languages=["en-US"],
            host_token_hash="test_hash",
            status=status,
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


async def test_ws_ingest_rejects_duplicate_concurrent_speaker_connection_with_4409(
    ws_test_env: WsTestEnv,
) -> None:
    client, _, _ = ws_test_env
    token = await _seed_host_and_room(
        host_id="host_dup",
        room_id="rm_dup",
        room_code="DUP-001",
        status="ACTIVE",
    )

    with client.websocket_connect(f"/ws/v1/rooms/rm_dup/ingest?token={token}") as ws1:
        ws1.receive_json()  # initial STREAM_ACK
        with pytest.raises(WebSocketDisconnect) as exc_dup:
            with client.websocket_connect(f"/ws/v1/rooms/rm_dup/ingest?token={token}") as ws2:
                ws2.receive_json()
        assert exc_dup.value.code == WS_CLOSE_CONFLICT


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
