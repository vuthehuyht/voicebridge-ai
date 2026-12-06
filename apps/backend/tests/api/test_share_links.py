"""Integration API tests for Transcript Share Links (/rooms/*/share-links & /shared/*)."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import create_access_token
from app.integrations.s3 import get_s3_client
from app.models.plan import Subscription
from app.models.room import Room, RoomTranscript
from app.models.user import User
from app.models.wallet import Wallet
from app.repositories.plan_repository import PlanRepository


async def _seed_ended_room_with_artifacts(
    db_session: AsyncSession,
    *,
    host_id: str,
    room_id: str,
    plan_code: str = "BUSINESS",
) -> dict[str, str]:
    plan_repo = PlanRepository(db_session)
    await plan_repo.seed_default_catalog()
    plan = await plan_repo.get_plan_by_code(plan_code)
    assert plan is not None

    now = datetime.now(UTC)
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
            promo_credits=Decimal("100.00"),
            plan_credits=Decimal("0.00"),
            topup_credits=Decimal("0.00"),
        )
    )
    db_session.add(
        Room(
            id=room_id,
            host_id=host_id,
            room_code=f"CD-{room_id[-5:]}",
            title="Shared API Room",
            source_language="en-US",
            target_languages=["vi-VN"],
            status="ENDED",
            host_token_hash=f"hash-{room_id}",
            started_at=now - timedelta(minutes=15),
            ended_at=now - timedelta(minutes=1),
            total_duration_sec=840,
        )
    )
    master_key = f"transcripts/{room_id}/master.json"
    summary_key = f"transcripts/{room_id}/summary/gen-1.json"
    db_session.add(
        RoomTranscript(
            room_id=room_id,
            export_status="READY",
            s3_key_master=master_key,
            s3_key_txt=f"transcripts/{room_id}/transcript.txt",
            export_formats=["txt", "md", "srt"],
            summary_status="READY",
            summary_s3_key=summary_key,
            expires_at=now + timedelta(days=30),
        )
    )
    await db_session.commit()

    s3 = get_s3_client()
    await s3.upload_bytes(
        master_key,
        json.dumps(
            {
                "roomId": room_id,
                "segments": [
                    {
                        "segmentId": "seg-1",
                        "seqStart": 1,
                        "seqEnd": 1,
                        "isFinal": True,
                        "sourceLang": "en-US",
                        "sourceText": "Hello world",
                        "translations": {"vi-VN": "Xin chao the gioi"},
                        "startTimeMs": 1000,
                        "endTimeMs": 2000,
                        "ts": 1000,
                    }
                ],
            }
        ).encode("utf-8"),
    )
    await s3.upload_bytes(
        summary_key,
        json.dumps(
            {
                "roomId": room_id,
                "roomTitle": "Shared API Room",
                "generatedAt": "2026-12-09T10:00:00Z",
                "modelId": "anthropic.claude-haiku",
                "creditsCharged": "15.00",
                "sourceLang": "en-US",
                "summariesByLang": {
                    "en-US": {
                        "overview": "Meeting overview",
                        "keyTakeaways": [
                            {"timestamp": "00:01", "topic": "Intro", "summary": "Point 1"}
                        ],
                        "actionItems": ["Follow up"],
                    }
                },
            }
        ).encode("utf-8"),
    )
    await s3.upload_bytes(f"transcripts/{room_id}/transcript.txt", b"Hello world")

    token = create_access_token(subject=host_id, claims={"role": "HOST"})
    return {"Authorization": f"Bearer {token}"}


async def test_share_link_host_crud_and_public_read_flow(
    async_client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    room_id = "rm-api-sl-1"
    host_id = "host-api-sl-1"
    headers = await _seed_ended_room_with_artifacts(
        db_session, host_id=host_id, room_id=room_id, plan_code="BUSINESS"
    )

    # 1. Host creates link with allowDownload=false
    create_res = await async_client.post(
        f"/api/v1/rooms/{room_id}/share-links",
        headers=headers,
        json={"expiresInDays": 7, "includeSummary": True, "allowDownload": False},
    )
    assert create_res.status_code == 201
    created = create_res.json()
    share_token = created["url"].rsplit("/s/", 1)[-1]
    link_id = created["id"]

    # 2. List never exposes token or url
    list_res = await async_client.get(f"/api/v1/rooms/{room_id}/share-links", headers=headers)
    assert list_res.status_code == 200
    items = list_res.json()["items"]
    assert len(items) == 1
    assert "url" not in items[0]
    assert "token" not in items[0]
    assert items[0]["tokenHint"] == share_token[-4:]

    # 3. Public metadata, transcripts, and summary without auth, wallet unchanged
    meta_res = await async_client.get(f"/api/v1/shared/{share_token}")
    assert meta_res.status_code == 200
    assert meta_res.json()["roomTitle"] == "Shared API Room"
    assert meta_res.json()["exportFormats"] == []
    assert meta_res.json()["summaryAvailable"] is True

    tr_res = await async_client.get(f"/api/v1/shared/{share_token}/transcripts?lang=vi-VN")
    assert tr_res.status_code == 200
    assert len(tr_res.json()["segments"]) == 1
    assert tr_res.json()["segments"][0]["translatedText"] == "Xin chao the gioi"

    sum_res = await async_client.get(f"/api/v1/shared/{share_token}/summary")
    assert sum_res.status_code == 200
    assert sum_res.json()["summariesByLang"]["en-US"]["overview"] == "Meeting overview"

    # Export blocked when allowDownload=false
    exp_res = await async_client.get(f"/api/v1/shared/{share_token}/export?format=txt")
    assert exp_res.status_code == 403

    wallet = (
        await db_session.execute(select(Wallet).where(Wallet.host_id == host_id))
    ).scalar_one()
    assert wallet.promo_credits == Decimal("100.00")

    # 4. Revoke -> public 404 identical to unknown token 404
    rev_res = await async_client.delete(
        f"/api/v1/rooms/{room_id}/share-links/{link_id}", headers=headers
    )
    assert rev_res.status_code == 204

    revoked_404 = await async_client.get(f"/api/v1/shared/{share_token}")
    unknown_404 = await async_client.get("/api/v1/shared/unknown-token-value")
    assert revoked_404.status_code == 404
    assert unknown_404.status_code == 404
    assert revoked_404.json()["error"]["code"] == "SHARE_LINK_NOT_FOUND"
    assert revoked_404.json() == unknown_404.json()


async def test_public_rate_limit_and_delete_transcript_revokes_links(
    async_client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    room_id = "rm-api-sl-2"
    headers = await _seed_ended_room_with_artifacts(
        db_session, host_id="host-api-sl-2", room_id=room_id, plan_code="BUSINESS"
    )
    create_res = await async_client.post(
        f"/api/v1/rooms/{room_id}/share-links",
        headers=headers,
        json={"expiresInDays": 7, "includeSummary": True, "allowDownload": True},
    )
    assert create_res.status_code == 201
    share_token = create_res.json()["url"].rsplit("/s/", 1)[-1]

    # Export works when allowDownload=true
    exp_ok = await async_client.get(f"/api/v1/shared/{share_token}/export?format=txt")
    assert exp_ok.status_code == 200
    assert "downloadUrl" in exp_ok.json()

    # Delete transcript revokes all links
    del_res = await async_client.delete(f"/api/v1/rooms/{room_id}/transcripts", headers=headers)
    assert del_res.status_code == 204
    after_del = await async_client.get(f"/api/v1/shared/{share_token}")
    assert after_del.status_code == 404

    # 60 req/min/IP rate limit -> 61st returns 429
    fresh_headers = {"X-Forwarded-For": "198.51.100.88"}
    for _ in range(60):
        res = await async_client.get("/api/v1/shared/does-not-exist", headers=fresh_headers)
        assert res.status_code == 404
    limited = await async_client.get("/api/v1/shared/does-not-exist", headers=fresh_headers)
    assert limited.status_code == 429
    assert limited.json()["error"]["code"] == "SHARE_LINK_RATE_LIMITED"
    assert "Retry-After" in limited.headers
