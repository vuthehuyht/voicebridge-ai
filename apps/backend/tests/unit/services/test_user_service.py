"""Unit Tests for UserService."""

from unittest.mock import AsyncMock

import fakeredis.aioredis
import pytest
from redis.exceptions import ConnectionError as RedisConnectionError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import (
    AccountDeletionSubscriptionCancelFailedException,
    BadGatewayException,
    ConflictException,
    ForbiddenException,
    NotFoundException,
    ServiceUnavailableException,
)
from app.integrations.cognito import get_cognito_client
from app.integrations.s3 import get_s3_client
from app.integrations.stripe import MockStripeClient, StripeResourceMissingError, get_stripe_client
from app.models.plan import Subscription
from app.models.room import Room
from app.models.user import User, UserProfile
from app.repositories.plan_repository import PlanRepository
from app.repositories.room_repository import RoomRepository
from app.repositories.user_repository import UserRepository, hash_email
from app.schemas.requests.avatar import AvatarConfirmRequest
from app.schemas.requests.profile import UpdateProfileRequest
from app.services import token_blocklist
from app.services.user_service import UserService

pytestmark = pytest.mark.asyncio


async def test_get_me_raises_not_found_for_unknown_user(db_session: AsyncSession) -> None:
    service = UserService(user_repo=UserRepository(session=db_session))
    with pytest.raises(NotFoundException):
        await service.get_me("missing-user-id")


async def test_confirm_avatar_blocks_path_traversal(db_session: AsyncSession) -> None:
    repo = UserRepository(session=db_session)
    user = User(id="user-1", email="u1@example.com", role="HOST", status="ACTIVE")
    profile = UserProfile(user_id="user-1", full_name="User One")
    await repo.create_user_with_profile(user, profile)
    await db_session.commit()

    service = UserService(user_repo=repo)
    with pytest.raises(ForbiddenException):
        await service.confirm_avatar(
            "user-1",
            AvatarConfirmRequest(s3_key="avatars/user-1/../user-2/evil.png"),
        )


async def test_update_profile_clears_optional_fields_when_null(
    db_session: AsyncSession,
) -> None:
    repo = UserRepository(session=db_session)
    user = User(id="user-2", email="u2@example.com", role="HOST", status="ACTIVE")
    profile = UserProfile(
        user_id="user-2",
        full_name="User Two",
        phone_number="+84901234567",
        bio="Initial bio",
    )
    await repo.create_user_with_profile(user, profile)
    await db_session.commit()

    service = UserService(user_repo=repo)
    result = await service.update_profile(
        "user-2",
        UpdateProfileRequest(phone_number=None, bio=None),
    )
    assert result.full_name == "User Two"
    assert result.phone_number is None
    assert result.bio is None


async def test_delete_account_raises_not_found_for_unknown_user(
    db_session: AsyncSession,
) -> None:
    service = UserService(
        user_repo=UserRepository(session=db_session),
        room_repo=RoomRepository(session=db_session),
    )
    with pytest.raises(NotFoundException):
        await service.delete_account(
            user_id="missing-user",
            password="ValidPassword123!",
            access_token="token",
            expires_at=None,
        )


async def test_delete_account_blocks_when_user_has_active_room(
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    user_repo = UserRepository(session=db_session)
    room_repo = RoomRepository(session=db_session)
    user = User(id="user-3", email="u3@example.com", role="HOST", status="ACTIVE")
    profile = UserProfile(user_id="user-3", full_name="User Three")
    await user_repo.create_user_with_profile(user, profile)
    db_session.add(
        Room(
            id="room-3",
            host_id="user-3",
            title="Active Session",
            status="ACTIVE",
            host_token_hash="hash",
        )
    )
    await db_session.commit()

    cognito = get_cognito_client()
    monkeypatch.setattr(
        cognito, "authenticate", AsyncMock(return_value={"refreshToken": "rt-ephemeral"})
    )
    revoke_mock = AsyncMock()
    monkeypatch.setattr(cognito, "revoke_token", revoke_mock)
    service = UserService(user_repo=user_repo, room_repo=room_repo)
    with pytest.raises(ConflictException, match="active translation rooms"):
        await service.delete_account(
            user_id="user-3",
            password="ValidPassword123!",
            access_token="token",
            expires_at=None,
        )
    revoke_mock.assert_awaited_once_with("rt-ephemeral")


async def test_delete_account_fails_closed_when_room_repo_missing(
    db_session: AsyncSession,
) -> None:
    service = UserService(user_repo=UserRepository(session=db_session), room_repo=None)
    with pytest.raises(ServiceUnavailableException):
        await service.delete_account(
            user_id="any-user",
            password="ValidPassword123!",
            access_token="token",
            expires_at=None,
        )


async def test_delete_account_rolls_back_db_when_cognito_fails(
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    user_repo = UserRepository(session=db_session)
    room_repo = RoomRepository(session=db_session)
    user = User(id="user-rollback", email="rollback@example.com", role="HOST", status="ACTIVE")
    profile = UserProfile(user_id="user-rollback", full_name="Rollback Host")
    await user_repo.create_user_with_profile(user, profile)
    await db_session.commit()

    cognito = get_cognito_client()
    monkeypatch.setattr(cognito, "authenticate", AsyncMock())
    monkeypatch.setattr(
        cognito,
        "delete_user",
        AsyncMock(side_effect=BadGatewayException("Cognito outage")),
    )

    service = UserService(user_repo=user_repo, room_repo=room_repo)
    with pytest.raises(BadGatewayException, match="Cognito outage"):
        await service.delete_account(
            user_id="user-rollback",
            password="ValidPassword123!",
            access_token="token",
            expires_at=None,
        )

    db_session.expire_all()
    persisted = await user_repo.get_by_id("user-rollback", include_profile=True)
    assert persisted is not None
    assert persisted.status == "ACTIVE"
    assert persisted.email == "rollback@example.com"
    assert persisted.profile.full_name == "Rollback Host"
    deleted_record = await user_repo.get_deleted_account_by_email_hash(
        hash_email("rollback@example.com")
    )
    assert deleted_record is None


async def test_delete_account_happy_path_and_tolerates_redis_and_s3_errors(
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cognito = get_cognito_client()
    email = "svc.delete@example.com"
    password = "ValidPassword123!"  # noqa: S105
    signup = await cognito.sign_up(email=email, password=password, full_name="Svc Delete")
    await cognito.confirm_sign_up(email=email, confirmation_code="123456")
    tokens = await cognito.authenticate(email=email, password=password)
    user_id = signup["userSub"]

    user_repo = UserRepository(session=db_session)
    room_repo = RoomRepository(session=db_session)
    await user_repo.create_user_with_profile(
        User(id=user_id, email=email, role="HOST", status="ACTIVE"),
        UserProfile(user_id=user_id, full_name="Svc Delete", bio="Secret"),
    )
    await db_session.commit()

    fake_redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    s3 = get_s3_client()
    await s3.upload_bytes(f"avatars/{user_id}/pic.png", b"img", content_type="image/png")

    service = UserService(user_repo=user_repo, room_repo=room_repo, redis_client=fake_redis)
    await service.delete_account(
        user_id=user_id,
        password=password,
        access_token=tokens["accessToken"],
        expires_at=None,
    )

    assert await s3.object_exists(f"avatars/{user_id}/pic.png") is False
    assert (
        await token_blocklist.is_revoked(
            fake_redis,
            token=tokens["accessToken"],
            subject=user_id,
            issued_at=None,
        )
        is True
    )
    assert await user_repo.get_deleted_account_by_email_hash(hash_email(email)) is not None
    await fake_redis.aclose()

    # Second user: Redis and S3 post-commit cleanup failures must not turn deletion into 5xx
    email2 = "svc.delete2@example.com"
    signup2 = await cognito.sign_up(email=email2, password=password, full_name="Svc Delete 2")
    await cognito.confirm_sign_up(email=email2, confirmation_code="123456")
    tokens2 = await cognito.authenticate(email=email2, password=password)
    user_id2 = signup2["userSub"]

    await user_repo.create_user_with_profile(
        User(id=user_id2, email=email2, role="HOST", status="ACTIVE"),
        UserProfile(user_id=user_id2, full_name="Svc Delete 2"),
    )
    await db_session.commit()

    broken_redis = AsyncMock()
    broken_redis.set.side_effect = RedisConnectionError("Redis offline")
    monkeypatch.setattr(s3, "delete_prefix", AsyncMock(side_effect=BadGatewayException("S3 down")))

    service2 = UserService(user_repo=user_repo, room_repo=room_repo, redis_client=broken_redis)
    await service2.delete_account(
        user_id=user_id2,
        password=password,
        access_token=tokens2["accessToken"],
        expires_at=None,
    )

    db_session.expire_all()
    user2 = await user_repo.get_by_id(user_id2)
    assert user2 is not None
    assert user2.status == "DELETED"


async def test_user_service_get_me_returns_three_buckets_subscription_and_entitlements(
    db_session: AsyncSession,
) -> None:
    from decimal import Decimal

    from app.models.plan import Subscription
    from app.models.user import User, UserProfile
    from app.models.wallet import Wallet
    from app.repositories.plan_repository import PlanRepository

    user_repo = UserRepository(session=db_session)
    plan_repo = PlanRepository(session=db_session)
    pro_plan = await plan_repo.get_plan_by_code("PRO")
    assert pro_plan is not None

    user = User(id="usr-me-ep03", email="me_ep03@example.com")
    profile = UserProfile(user_id=user.id, full_name="Pro Host")
    await user_repo.create_user_with_profile(user, profile)
    db_session.add(
        Wallet(
            host_id=user.id,
            promo_credits=Decimal("50.00"),
            plan_credits=Decimal("1800.00"),
            topup_credits=Decimal("100.00"),
        )
    )
    await plan_repo.create_subscription(
        Subscription(host_id=user.id, plan_id=pro_plan.id, status="ACTIVE")
    )
    await db_session.flush()

    service = UserService(user_repo=user_repo, plan_repo=plan_repo)
    me = await service.get_me(user.id)
    assert me.wallet is not None
    assert me.wallet.promo_credits == Decimal("50.00")
    assert me.wallet.plan_credits == Decimal("1800.00")
    assert me.wallet.topup_credits == Decimal("100.00")
    assert me.wallet.total_credits == Decimal("1950.00")
    assert me.wallet.balance == Decimal("1950.00")
    assert me.subscription is not None
    assert me.subscription.plan_code == "PRO"
    assert me.entitlements is not None
    assert me.entitlements.allow_tts is True


async def _create_paid_host(
    db_session: AsyncSession,
    *,
    user_id: str,
    external_sub_id: str | None = "sub_paid_1",
    plan_code: str = "PRO",
    status: str = "ACTIVE",
) -> None:
    plan = await PlanRepository(session=db_session).get_plan_by_code(plan_code)
    assert plan is not None
    await UserRepository(session=db_session).create_user_with_profile(
        User(id=user_id, email=f"{user_id}@example.com", role="HOST", status="ACTIVE"),
        UserProfile(user_id=user_id, full_name="Paid Host", stripe_customer_id="cus_paid"),
    )
    db_session.add(
        Subscription(
            host_id=user_id,
            plan_id=plan.id,
            status=status,
            payment_provider="STRIPE" if external_sub_id else "SYSTEM",
            external_subscription_id=external_sub_id,
        )
    )
    await db_session.commit()


async def _load_subscription(db_session: AsyncSession, user_id: str) -> Subscription:
    db_session.expire_all()
    sub = await PlanRepository(session=db_session).get_subscription_by_host_id(user_id)
    assert sub is not None
    return sub


def _delete_service(db_session: AsyncSession) -> UserService:
    return UserService(
        user_repo=UserRepository(session=db_session),
        room_repo=RoomRepository(session=db_session),
    )


async def test_delete_account_cancels_stripe_subscription_before_cognito_delete(
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    await _create_paid_host(db_session, user_id="paid-host", external_sub_id="sub_pro_1")
    stripe = get_stripe_client()
    assert isinstance(stripe, MockStripeClient)
    cancelled_before_cognito: list[list[str]] = []

    async def record_delete_user(*, access_token: str) -> None:
        del access_token
        cancelled_before_cognito.append(list(stripe.cancelled_subscriptions))

    monkeypatch.setattr(get_cognito_client(), "authenticate", AsyncMock())
    monkeypatch.setattr(get_cognito_client(), "delete_user", record_delete_user)

    await _delete_service(db_session).delete_account(
        user_id="paid-host",
        password="ValidPassword123!",
        access_token="token",
        expires_at=None,
    )

    assert cancelled_before_cognito == [["sub_pro_1"]]
    sub = await _load_subscription(db_session, "paid-host")
    assert sub.status == "CANCELLED"
    assert sub.cancel_at_period_end is False
    assert sub.scheduled_plan_id is None
    # The Stripe id stays on the row so late webhooks for it can still be matched and ignored.
    assert sub.external_subscription_id == "sub_pro_1"


async def test_delete_account_cancels_past_due_stripe_subscription(
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    await _create_paid_host(
        db_session, user_id="past-due-host", external_sub_id="sub_past_due", status="PAST_DUE"
    )
    monkeypatch.setattr(get_cognito_client(), "authenticate", AsyncMock())
    monkeypatch.setattr(get_cognito_client(), "delete_user", AsyncMock())

    await _delete_service(db_session).delete_account(
        user_id="past-due-host",
        password="ValidPassword123!",
        access_token="token",
        expires_at=None,
    )

    stripe = get_stripe_client()
    assert isinstance(stripe, MockStripeClient)
    assert stripe.cancelled_subscriptions == ["sub_past_due"]
    assert (await _load_subscription(db_session, "past-due-host")).status == "CANCELLED"


async def test_delete_account_aborts_without_touching_cognito_when_stripe_cancel_fails(
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    await _create_paid_host(db_session, user_id="stripe-down-host", external_sub_id="sub_down")
    monkeypatch.setattr(
        get_stripe_client(),
        "cancel_subscription",
        AsyncMock(side_effect=ServiceUnavailableException("Stripe outage")),
    )
    monkeypatch.setattr(get_cognito_client(), "authenticate", AsyncMock())
    cognito_delete = AsyncMock()
    monkeypatch.setattr(get_cognito_client(), "delete_user", cognito_delete)

    with pytest.raises(AccountDeletionSubscriptionCancelFailedException):
        await _delete_service(db_session).delete_account(
            user_id="stripe-down-host",
            password="ValidPassword123!",
            access_token="token",
            expires_at=None,
        )

    cognito_delete.assert_not_awaited()
    db_session.expire_all()
    user_repo = UserRepository(session=db_session)
    persisted = await user_repo.get_by_id("stripe-down-host")
    assert persisted is not None
    assert persisted.status == "ACTIVE"
    assert persisted.email == "stripe-down-host@example.com"
    assert (await _load_subscription(db_session, "stripe-down-host")).status == "ACTIVE"
    deleted_record = await user_repo.get_deleted_account_by_email_hash(
        hash_email("stripe-down-host@example.com")
    )
    assert deleted_record is None


async def test_delete_account_treats_missing_stripe_subscription_as_already_cancelled(
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    await _create_paid_host(db_session, user_id="gone-sub-host", external_sub_id="sub_gone")
    monkeypatch.setattr(
        get_stripe_client(),
        "cancel_subscription",
        AsyncMock(side_effect=StripeResourceMissingError("No such subscription: sub_gone")),
    )
    monkeypatch.setattr(get_cognito_client(), "authenticate", AsyncMock())
    monkeypatch.setattr(get_cognito_client(), "delete_user", AsyncMock())

    await _delete_service(db_session).delete_account(
        user_id="gone-sub-host",
        password="ValidPassword123!",
        access_token="token",
        expires_at=None,
    )

    db_session.expire_all()
    persisted = await UserRepository(session=db_session).get_by_id("gone-sub-host")
    assert persisted is not None
    assert persisted.status == "DELETED"
    assert (await _load_subscription(db_session, "gone-sub-host")).status == "CANCELLED"


async def test_delete_account_skips_stripe_for_free_system_subscription(
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    await _create_paid_host(db_session, user_id="free-host", external_sub_id=None, plan_code="FREE")
    stripe_cancel = AsyncMock()
    monkeypatch.setattr(get_stripe_client(), "cancel_subscription", stripe_cancel)
    monkeypatch.setattr(get_cognito_client(), "authenticate", AsyncMock())
    monkeypatch.setattr(get_cognito_client(), "delete_user", AsyncMock())

    await _delete_service(db_session).delete_account(
        user_id="free-host",
        password="ValidPassword123!",
        access_token="token",
        expires_at=None,
    )

    stripe_cancel.assert_not_awaited()
    assert (await _load_subscription(db_session, "free-host")).status == "CANCELLED"


async def test_delete_account_does_not_recancel_already_cancelled_subscription(
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    await _create_paid_host(
        db_session, user_id="cancelled-host", external_sub_id="sub_old", status="CANCELLED"
    )
    stripe_cancel = AsyncMock()
    monkeypatch.setattr(get_stripe_client(), "cancel_subscription", stripe_cancel)
    monkeypatch.setattr(get_cognito_client(), "authenticate", AsyncMock())
    monkeypatch.setattr(get_cognito_client(), "delete_user", AsyncMock())

    await _delete_service(db_session).delete_account(
        user_id="cancelled-host",
        password="ValidPassword123!",
        access_token="token",
        expires_at=None,
    )

    stripe_cancel.assert_not_awaited()


async def test_confirm_avatar_validates_existence_size_and_mime_type(
    db_session: AsyncSession,
) -> None:
    from app.core.exceptions.users import (
        AvatarFileSizeInvalidException,
        AvatarFileTypeInvalidException,
        AvatarObjectMissingException,
    )
    from app.integrations.s3 import get_s3_client
    from app.schemas.requests.avatar import MAX_AVATAR_SIZE_BYTES, AvatarConfirmRequest

    user_repo = UserRepository(session=db_session)
    user = User(id="user-av-1", email="av1@example.com", role="HOST", status="ACTIVE")
    profile = UserProfile(user_id="user-av-1", full_name="Avatar Host")
    await user_repo.create_user_with_profile(user, profile)
    await db_session.commit()

    service = UserService(user_repo=user_repo)
    s3 = get_s3_client()

    # 1. Missing object
    with pytest.raises(AvatarObjectMissingException):
        await service.confirm_avatar(
            "user-av-1", AvatarConfirmRequest(s3Key="avatars/user-av-1/missing.png")
        )

    # 2. Zero-byte object
    zero_key = "avatars/user-av-1/empty.png"
    await s3.upload_bytes(zero_key, b"", content_type="image/png")
    with pytest.raises(AvatarFileSizeInvalidException):
        await service.confirm_avatar("user-av-1", AvatarConfirmRequest(s3Key=zero_key))

    # 3. Oversized object (> 2 MB)
    big_key = "avatars/user-av-1/big.png"
    await s3.upload_bytes(big_key, b"x" * (MAX_AVATAR_SIZE_BYTES + 1), content_type="image/png")
    with pytest.raises(AvatarFileSizeInvalidException):
        await service.confirm_avatar("user-av-1", AvatarConfirmRequest(s3Key=big_key))

    # 4. Disallowed MIME type
    bad_mime_key = "avatars/user-av-1/bad.png"
    await s3.upload_bytes(bad_mime_key, b"<svg/>", content_type="image/svg+xml")
    with pytest.raises(AvatarFileTypeInvalidException):
        await service.confirm_avatar("user-av-1", AvatarConfirmRequest(s3Key=bad_mime_key))

    # 5. Valid size and MIME with parameters -> succeeds
    ok_key = "avatars/user-av-1/ok.png"
    await s3.upload_bytes(ok_key, b"\x89PNG\r\n\x1a\n", content_type="image/png; charset=binary")
    res = await service.confirm_avatar("user-av-1", AvatarConfirmRequest(s3Key=ok_key))
    assert res.s3_key == ok_key
    assert res.avatar_url.endswith(ok_key)

    # 6. MIME vs s3_key extension mismatch -> rejected, while .jpg and .jpeg both match image/jpeg
    mismatch_key = "avatars/user-av-1/mismatch.png"
    await s3.upload_bytes(mismatch_key, b"\xff\xd8\xff\xe0", content_type="image/jpeg")
    with pytest.raises(AvatarFileTypeInvalidException):
        await service.confirm_avatar("user-av-1", AvatarConfirmRequest(s3Key=mismatch_key))

    for ext in ("jpg", "jpeg"):
        jpeg_key = f"avatars/user-av-1/valid.{ext}"
        await s3.upload_bytes(jpeg_key, b"\xff\xd8\xff\xe0", content_type="image/jpeg")
        ok_jpeg = await service.confirm_avatar("user-av-1", AvatarConfirmRequest(s3Key=jpeg_key))
        assert ok_jpeg.s3_key == jpeg_key


async def test_change_password_revokes_sessions_in_cognito_and_redis(
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import fakeredis.aioredis

    from app.core.exceptions import TooManyRequestsException
    from app.schemas.requests.security import ChangePasswordRequest
    from app.services import token_blocklist

    fake_redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    cognito = get_cognito_client()
    monkeypatch.setattr(cognito, "change_password", AsyncMock())
    global_sign_out = AsyncMock(side_effect=TooManyRequestsException("Cognito rate limit"))
    monkeypatch.setattr(cognito, "global_sign_out", global_sign_out)

    service = UserService(user_repo=UserRepository(session=db_session), redis_client=fake_redis)
    resp = await service.change_password(
        user_id="user-pw-1",
        access_token="tok-pw-1",
        expires_at=9_999_999_999,
        payload=ChangePasswordRequest(
            oldPassword="OldPassword123!",
            newPassword="NewPassword456@",
        ),
    )
    assert resp.status == "PASSWORD_CHANGED"
    global_sign_out.assert_awaited_once_with(access_token="tok-pw-1")
    assert (
        await token_blocklist.is_revoked(
            fake_redis,
            token="tok-pw-1",
            subject="user-pw-1",
            issued_at=1,
        )
        is True
    )
    await fake_redis.aclose()


async def test_delete_account_cleans_up_idle_rooms_transcripts_and_redis(
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import fakeredis.aioredis

    from app.integrations.s3 import get_s3_client
    from app.models.room import RoomTranscript

    fake_redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    user_repo = UserRepository(session=db_session)
    room_repo = RoomRepository(session=db_session)
    user = User(id="user-gdpr-all", email="gdpr.all@example.com", role="HOST", status="ACTIVE")
    profile = UserProfile(user_id="user-gdpr-all", full_name="GDPR All")
    await user_repo.create_user_with_profile(user, profile)

    idle_room = Room(
        id="rm-gdpr-idle",
        host_id="user-gdpr-all",
        title="Secret Board Meeting",
        listener_passcode="secret-hash",
        host_token_hash="secret-host-token",
        status="IDLE",
    )
    ended_room = Room(
        id="rm-gdpr-ended",
        host_id="user-gdpr-all",
        title="Past Confidential Call",
        host_token_hash="secret-host-token-2",
        status="ENDED",
    )
    db_session.add_all([idle_room, ended_room])
    await db_session.flush()
    db_session.add(
        RoomTranscript(
            room_id="rm-gdpr-ended",
            s3_key_master="transcripts/rm-gdpr-ended/master.json",
            s3_key_txt="transcripts/rm-gdpr-ended/transcript.txt",
            summary_status="READY",
            summary_s3_key="transcripts/rm-gdpr-ended/summary.json",
        )
    )
    await db_session.commit()

    s3 = get_s3_client()
    await s3.upload_bytes(
        "transcripts/rm-gdpr-ended/master.json", b"{}", content_type="application/json"
    )
    await s3.upload_bytes("tts/rm-gdpr-ended/seg1_en-US.mp3", b"mp3", content_type="audio/mpeg")
    await fake_redis.zadd("room:{rm-gdpr-ended}:transcript_log", {'{"text":"secret"}': 1})
    await fake_redis.rpush("room:{rm-gdpr-ended}:live_transcripts", '{"text":"secret"}')
    await fake_redis.rpush("wallet:{user-gdpr-all}:journal:rm-gdpr-ended", "{}")
    await fake_redis.set("wallet:{user-gdpr-all}:journal_inflight:rm-gdpr-ended", "{}")
    await fake_redis.hset("wallet:{user-gdpr-all}:journal_seq:rm-gdpr-ended", "s1", "1")
    await fake_redis.set("room:{rm-gdpr-ended}:backfill_gaps", "[]")
    await fake_redis.hset("room:{rm-gdpr-ended}:meta", "title", "Ended Room")
    await fake_redis.set("room:{rm-gdpr-ended}:ingest_online", "1")

    monkeypatch.setattr(get_cognito_client(), "authenticate", AsyncMock())
    monkeypatch.setattr(get_cognito_client(), "delete_user", AsyncMock())
    service = UserService(
        user_repo=user_repo,
        room_repo=room_repo,
        redis_client=fake_redis,
    )
    await service.delete_account(
        user_id="user-gdpr-all",
        password="ValidPassword123!",
        access_token="tok-gdpr",
        expires_at=None,
    )

    db_session.expire_all()
    closed_idle = await room_repo.get_by_id("rm-gdpr-idle")
    assert closed_idle is not None
    assert closed_idle.status == "CLOSED"
    assert closed_idle.title == "Deleted Room"
    assert closed_idle.listener_passcode is None
    assert closed_idle.host_token_hash == ""

    scrubbed_tr = await room_repo.get_transcript_by_room_id("rm-gdpr-ended")
    assert scrubbed_tr is not None
    assert scrubbed_tr.summary_status == "DELETED"
    assert scrubbed_tr.s3_key_master is None
    assert scrubbed_tr.summary_s3_key is None

    assert await s3.object_exists("transcripts/rm-gdpr-ended/master.json") is False
    assert await s3.object_exists("tts/rm-gdpr-ended/seg1_en-US.mp3") is False
    assert await fake_redis.exists("room:{rm-gdpr-ended}:transcript_log") == 0
    assert await fake_redis.exists("room:{rm-gdpr-ended}:live_transcripts") == 0
    assert await fake_redis.exists("wallet:{user-gdpr-all}:journal:rm-gdpr-ended") == 0
    assert await fake_redis.exists("wallet:{user-gdpr-all}:journal_inflight:rm-gdpr-ended") == 0
    assert await fake_redis.exists("wallet:{user-gdpr-all}:journal_seq:rm-gdpr-ended") == 0
    assert await fake_redis.exists("room:{rm-gdpr-ended}:backfill_gaps") == 0
    assert await fake_redis.exists("room:{rm-gdpr-ended}:meta") == 0
    assert await fake_redis.exists("room:{rm-gdpr-ended}:ingest_online") == 0
    await fake_redis.aclose()


async def test_delete_account_rejects_wrong_password_without_modifying_account(
    db_session: AsyncSession,
) -> None:
    from app.core.exceptions import IncorrectCurrentPasswordException

    cognito = get_cognito_client()
    email = "svc.wrongpw@example.com"
    password = "ValidPassword123!"  # noqa: S105
    signup = await cognito.sign_up(email=email, password=password, full_name="Wrong PW Host")
    await cognito.confirm_sign_up(email=email, confirmation_code="123456")
    tokens = await cognito.authenticate(email=email, password=password)
    user_id = signup["userSub"]

    user_repo = UserRepository(session=db_session)
    room_repo = RoomRepository(session=db_session)
    await user_repo.create_user_with_profile(
        User(id=user_id, email=email, role="HOST", status="ACTIVE"),
        UserProfile(user_id=user_id, full_name="Wrong PW Host"),
    )
    await db_session.commit()

    service = UserService(user_repo=user_repo, room_repo=room_repo)
    with pytest.raises(IncorrectCurrentPasswordException):
        await service.delete_account(
            user_id=user_id,
            password="WrongPassword999!",
            access_token=tokens["accessToken"],
            expires_at=None,
        )

    persisted = await user_repo.get_by_id(user_id)
    assert persisted is not None
    assert persisted.status == "ACTIVE"
    assert persisted.email == email
