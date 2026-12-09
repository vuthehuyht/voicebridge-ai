"""Unit tests for FastAPI Route Dependencies (app.api.deps)."""

from collections.abc import Generator
from unittest import mock

import pytest

import app.api.deps as deps
from app.core.exceptions import (
    AccountNotActiveOrSuspendedException,
    ListenerTokenNotAllowedException,
    MissingBearerTokenException,
    TokenMissingSubjectException,
    TokenRevokedException,
    UnauthorizedException,
    UserAccountMissingException,
)
from app.core.security import EPHEMERAL_LISTENER_TOKEN_TYPE
from app.repositories.plan_repository import PlanRepository
from app.repositories.room_repository import RoomRepository
from app.repositories.user_repository import UserRepository
from app.repositories.wallet_repository import WalletRepository
from app.services.analytics_pdf_service import AnalyticsPdfService
from app.services.anti_abuse_service import AntiAbuseService
from app.services.auth_service import AuthService
from app.services.entitlement_guard import EntitlementGuard
from app.services.notification_service import NotificationService
from app.services.payment_service import PaymentService
from app.services.plan_service import PlanService
from app.services.receipt_service import ReceiptService
from app.services.room_analytics_service import RoomAnalyticsService
from app.services.room_service import RoomService
from app.services.user_service import UserService
from app.services.wallet_service import WalletService


@pytest.fixture(autouse=True)
def _reset_redis_singletons() -> Generator[None, None, None]:
    deps._redis_client = None
    deps._binary_redis_client = None
    yield
    deps._redis_client = None
    deps._binary_redis_client = None


# ---------------------------------------------------------------------------
# (a) Repository / service DI factories
# ---------------------------------------------------------------------------


def test_get_user_repository_binds_session() -> None:
    db = mock.Mock()
    repo = deps.get_user_repository(db)
    assert isinstance(repo, UserRepository)
    assert repo.session is db


def test_get_wallet_repository_binds_session() -> None:
    db = mock.Mock()
    repo = deps.get_wallet_repository(db)
    assert isinstance(repo, WalletRepository)
    assert repo.session is db


def test_get_room_repository_binds_session() -> None:
    db = mock.Mock()
    repo = deps.get_room_repository(db)
    assert isinstance(repo, RoomRepository)
    assert repo.session is db


def test_get_plan_repository_binds_session() -> None:
    db = mock.Mock()
    repo = deps.get_plan_repository(db)
    assert isinstance(repo, PlanRepository)
    assert repo.session is db


def test_get_entitlement_guard_wires_plan_repo_and_redis() -> None:
    plan_repo = mock.Mock(spec=PlanRepository)
    redis_client = mock.Mock()
    guard = deps.get_entitlement_guard(plan_repo, redis_client)
    assert isinstance(guard, EntitlementGuard)
    assert guard.plan_repo is plan_repo
    assert guard.redis is redis_client


def test_get_anti_abuse_service_wires_redis() -> None:
    redis_client = mock.Mock()
    service = deps.get_anti_abuse_service(redis_client)
    assert isinstance(service, AntiAbuseService)
    assert service.redis is redis_client


def test_get_notification_service_wires_redis() -> None:
    redis_client = mock.Mock()
    service = deps.get_notification_service(redis_client)
    assert isinstance(service, NotificationService)
    assert service.redis is redis_client


def test_get_plan_service_wires_plan_repo() -> None:
    plan_repo = mock.Mock(spec=PlanRepository)
    service = deps.get_plan_service(plan_repo)
    assert isinstance(service, PlanService)
    assert service.plan_repo is plan_repo


def test_get_analytics_pdf_service_returns_instance() -> None:
    service = deps.get_analytics_pdf_service()
    assert isinstance(service, AnalyticsPdfService)


def test_get_room_analytics_service_wires_dependencies() -> None:
    wallet_repo = mock.Mock(spec=WalletRepository)
    guard = mock.Mock(spec=EntitlementGuard)
    service = deps.get_room_analytics_service(wallet_repo, guard)
    assert isinstance(service, RoomAnalyticsService)
    assert service.wallet_repo is wallet_repo
    assert service.entitlement_guard is guard


def test_get_auth_service_wires_all_dependencies() -> None:
    user_repo = mock.Mock(spec=UserRepository)
    wallet_repo = mock.Mock(spec=WalletRepository)
    plan_repo = mock.Mock(spec=PlanRepository)
    anti_abuse = mock.Mock(spec=AntiAbuseService)
    redis_client = mock.Mock()

    service = deps.get_auth_service(user_repo, wallet_repo, plan_repo, anti_abuse, redis_client)

    assert isinstance(service, AuthService)
    assert service.user_repo is user_repo
    assert service.wallet_repo is wallet_repo


def test_get_wallet_service_wires_all_dependencies() -> None:
    wallet_repo = mock.Mock(spec=WalletRepository)
    plan_repo = mock.Mock(spec=PlanRepository)
    entitlement_guard = mock.Mock(spec=EntitlementGuard)
    redis_client = mock.Mock()

    service = deps.get_wallet_service(wallet_repo, plan_repo, entitlement_guard, redis_client)

    assert isinstance(service, WalletService)
    assert service.wallet_repo is wallet_repo
    assert service.entitlement_guard is entitlement_guard
    assert service.redis is redis_client


def test_get_receipt_service_returns_stateless_instance() -> None:
    service = deps.get_receipt_service()
    assert isinstance(service, ReceiptService)


def test_get_payment_service_wires_all_dependencies() -> None:
    wallet_repo = mock.Mock(spec=WalletRepository)
    plan_repo = mock.Mock(spec=PlanRepository)
    user_repo = mock.Mock(spec=UserRepository)
    entitlement_guard = mock.Mock(spec=EntitlementGuard)
    wallet_service = mock.Mock(spec=WalletService)
    notification_service = mock.Mock(spec=NotificationService)
    redis_client = mock.Mock()

    service = deps.get_payment_service(
        wallet_repo,
        plan_repo,
        user_repo,
        entitlement_guard,
        wallet_service,
        notification_service,
        redis_client,
    )

    assert isinstance(service, PaymentService)
    assert service.wallet_repo is wallet_repo
    assert service.user_repo is user_repo


def test_get_user_service_wires_all_dependencies() -> None:
    user_repo = mock.Mock(spec=UserRepository)
    room_repo = mock.Mock(spec=RoomRepository)
    plan_repo = mock.Mock(spec=PlanRepository)
    entitlement_guard = mock.Mock(spec=EntitlementGuard)
    redis_client = mock.Mock()

    service = deps.get_user_service(
        user_repo, room_repo, plan_repo, entitlement_guard, redis_client
    )

    assert isinstance(service, UserService)
    assert service.user_repo is user_repo
    assert service.room_repo is room_repo
    assert service.redis is redis_client


def test_get_room_service_wires_all_dependencies() -> None:
    room_repo = mock.Mock(spec=RoomRepository)
    wallet_repo = mock.Mock(spec=WalletRepository)
    entitlement_guard = mock.Mock(spec=EntitlementGuard)
    redis_client = mock.Mock()

    service = deps.get_room_service(room_repo, wallet_repo, entitlement_guard, redis_client)

    assert isinstance(service, RoomService)
    assert service.room_repo is room_repo
    assert service.wallet_repo is wallet_repo


def test_get_ai_summary_service_wires_dependencies() -> None:
    from app.services.ai_summary_service import AiSummaryService

    session = mock.Mock()
    entitlement_guard = mock.Mock(spec=EntitlementGuard)
    redis_client = mock.Mock()

    service = deps.get_ai_summary_service(session, entitlement_guard, redis_client)

    assert isinstance(service, AiSummaryService)
    assert service.session is session
    assert service.entitlement_guard is entitlement_guard
    assert service.redis is redis_client


# ---------------------------------------------------------------------------
# (c) Redis connection helpers
# ---------------------------------------------------------------------------


async def test_get_redis_creates_and_caches_singleton(monkeypatch: pytest.MonkeyPatch) -> None:
    fake_client = mock.Mock()
    from_url_mock = mock.Mock(return_value=fake_client)
    monkeypatch.setattr("app.api.deps.aioredis.from_url", from_url_mock)

    first = await deps.get_redis()
    second = await deps.get_redis()

    assert first is fake_client
    assert first is second
    from_url_mock.assert_called_once()
    _, kwargs = from_url_mock.call_args
    assert kwargs["decode_responses"] is True


async def test_get_binary_redis_creates_and_caches_singleton(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake_client = mock.Mock()
    from_url_mock = mock.Mock(return_value=fake_client)
    monkeypatch.setattr("app.api.deps.aioredis.from_url", from_url_mock)

    first = await deps.get_binary_redis()
    second = await deps.get_binary_redis()

    assert first is fake_client
    assert first is second
    from_url_mock.assert_called_once()
    _, kwargs = from_url_mock.call_args
    assert kwargs["decode_responses"] is False


async def test_close_redis_connection_closes_and_resets_both_clients() -> None:
    fake_redis = mock.AsyncMock()
    fake_binary_redis = mock.AsyncMock()
    deps._redis_client = fake_redis
    deps._binary_redis_client = fake_binary_redis

    await deps.close_redis_connection()

    fake_redis.aclose.assert_awaited_once()
    fake_binary_redis.aclose.assert_awaited_once()
    assert deps._redis_client is None
    assert deps._binary_redis_client is None


async def test_close_redis_connection_is_idempotent_when_no_clients() -> None:
    assert deps._redis_client is None
    assert deps._binary_redis_client is None

    await deps.close_redis_connection()

    assert deps._redis_client is None
    assert deps._binary_redis_client is None


# ---------------------------------------------------------------------------
# (b) Token / auth-context helpers
# ---------------------------------------------------------------------------


def _fake_cognito_client(
    payload: dict[str, object] | None = None, error: Exception | None = None
) -> mock.Mock:
    client = mock.Mock()
    if error is not None:
        client.verify_access_token = mock.AsyncMock(side_effect=error)
    else:
        client.verify_access_token = mock.AsyncMock(return_value=payload or {})
    return client


async def test_build_token_context_missing_bearer_header_raises() -> None:
    with pytest.raises(MissingBearerTokenException):
        await deps._build_token_context(mock.Mock(), None, verify_exp=True)

    with pytest.raises(MissingBearerTokenException):
        await deps._build_token_context(mock.Mock(), "NotBearer abc", verify_exp=True)


async def test_build_token_context_invalid_signature_raises_unauthorized(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        deps, "get_cognito_client", lambda: _fake_cognito_client(error=ValueError("bad token"))
    )

    with pytest.raises(UnauthorizedException):
        await deps._build_token_context(mock.Mock(), "Bearer bad.token", verify_exp=True)


async def test_build_token_context_rejects_ephemeral_listener_token_type(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        deps,
        "get_cognito_client",
        lambda: _fake_cognito_client(
            payload={"sub": "u-1", "token_type": EPHEMERAL_LISTENER_TOKEN_TYPE}
        ),
    )

    with pytest.raises(ListenerTokenNotAllowedException):
        await deps._build_token_context(mock.Mock(), "Bearer listener.token", verify_exp=True)


async def test_build_token_context_missing_subject_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(deps, "get_cognito_client", lambda: _fake_cognito_client(payload={}))

    with pytest.raises(TokenMissingSubjectException):
        await deps._build_token_context(mock.Mock(), "Bearer no.subject", verify_exp=True)


async def test_build_token_context_revoked_token_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        deps, "get_cognito_client", lambda: _fake_cognito_client(payload={"sub": "u-1"})
    )
    monkeypatch.setattr(
        "app.api.deps.token_blocklist.is_revoked", mock.AsyncMock(return_value=True)
    )

    with pytest.raises(TokenRevokedException):
        await deps._build_token_context(mock.Mock(), "Bearer revoked.token", verify_exp=True)


async def test_build_token_context_returns_context_for_valid_token(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        deps,
        "get_cognito_client",
        lambda: _fake_cognito_client(
            payload={"sub": "u-1", "iat": 100, "exp": 200, "origin_jti": "sess-1"}
        ),
    )
    monkeypatch.setattr(
        "app.api.deps.token_blocklist.is_revoked", mock.AsyncMock(return_value=False)
    )

    context = await deps._build_token_context(mock.Mock(), "Bearer valid.token", verify_exp=True)

    assert context.subject == "u-1"
    assert context.issued_at == 100
    assert context.expires_at == 200
    assert context.session_id == "sess-1"
    assert context.token == "valid.token"


async def test_get_access_token_context_verifies_expiry(monkeypatch: pytest.MonkeyPatch) -> None:
    captured: dict[str, bool] = {}
    sentinel_context = deps.AccessTokenContext(
        token="t", subject="sentinel", issued_at=None, expires_at=None
    )

    async def fake_build(
        redis_client: object, authorization: object, *, verify_exp: bool
    ) -> deps.AccessTokenContext:
        captured["verify_exp"] = verify_exp
        return sentinel_context

    monkeypatch.setattr(deps, "_build_token_context", fake_build)

    result = await deps.get_access_token_context(mock.Mock(), "Bearer t")

    assert result is sentinel_context
    assert captured["verify_exp"] is True


async def test_get_logout_token_context_tolerates_expired_token(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: dict[str, bool] = {}
    sentinel_context = deps.AccessTokenContext(
        token="t", subject="sentinel", issued_at=None, expires_at=None
    )

    async def fake_build(
        redis_client: object, authorization: object, *, verify_exp: bool
    ) -> deps.AccessTokenContext:
        captured["verify_exp"] = verify_exp
        return sentinel_context

    monkeypatch.setattr(deps, "_build_token_context", fake_build)

    result = await deps.get_logout_token_context(mock.Mock(), "Bearer t")

    assert result is sentinel_context
    assert captured["verify_exp"] is False


async def test_get_current_user_id_returns_subject() -> None:
    context = deps.AccessTokenContext(token="t", subject="u-42", issued_at=None, expires_at=None)
    assert await deps.get_current_user_id(context) == "u-42"


async def test_get_current_user_returns_user_when_active_found() -> None:
    fake_user = mock.Mock(id="u-1", status="ACTIVE")
    user_repo = mock.Mock()
    user_repo.get_by_id = mock.AsyncMock(return_value=fake_user)

    result = await deps.get_current_user("u-1", user_repo)

    assert result is fake_user
    user_repo.get_by_id.assert_awaited_once_with("u-1")


async def test_get_current_user_raises_when_not_found() -> None:
    user_repo = mock.Mock()
    user_repo.get_by_id = mock.AsyncMock(return_value=None)

    with pytest.raises(UserAccountMissingException):
        await deps.get_current_user("missing", user_repo)


async def test_get_current_user_raises_when_not_active() -> None:
    fake_user = mock.Mock(id="u-1", status="SUSPENDED")
    user_repo = mock.Mock()
    user_repo.get_by_id = mock.AsyncMock(return_value=fake_user)

    with pytest.raises(AccountNotActiveOrSuspendedException):
        await deps.get_current_user("u-1", user_repo)


async def test_get_current_listener_missing_bearer_header_raises() -> None:
    with pytest.raises(MissingBearerTokenException):
        await deps.get_current_listener(None)


async def test_get_current_listener_invalid_token_raises_unauthorized(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        deps, "decode_ephemeral_listener_token", mock.Mock(side_effect=ValueError("bad"))
    )

    with pytest.raises(UnauthorizedException):
        await deps.get_current_listener("Bearer bad.token")


async def test_get_current_listener_returns_context_for_valid_token(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        deps,
        "decode_ephemeral_listener_token",
        mock.Mock(
            return_value={
                "sub": "listener-1",
                "room_id": "room-1",
                "display_name": "Guest Name",
                "preferred_lang": "vi-VN",
            }
        ),
    )

    context = await deps.get_current_listener("Bearer valid.listener")

    assert context.listener_id == "listener-1"
    assert context.room_id == "room-1"
    assert context.display_name == "Guest Name"
    assert context.preferred_lang == "vi-VN"


async def test_get_current_listener_defaults_display_name_and_lang(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        deps,
        "decode_ephemeral_listener_token",
        mock.Mock(return_value={"sub": "listener-1", "room_id": "room-1"}),
    )

    context = await deps.get_current_listener("Bearer valid.listener")

    assert context.display_name == "Guest"
    assert context.preferred_lang == "en-US"


async def test_get_room_actor_missing_bearer_header_raises() -> None:
    with pytest.raises(MissingBearerTokenException):
        await deps.get_room_actor(mock.Mock(), mock.Mock(), None)


async def test_get_room_actor_resolves_listener_token(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        deps,
        "decode_ephemeral_listener_token",
        mock.Mock(return_value={"room_id": "room-1"}),
    )

    context = await deps.get_room_actor(mock.Mock(), mock.Mock(), "Bearer listener.token")

    assert context.listener_room_id == "room-1"
    assert context.host_id is None


async def test_get_room_actor_resolves_host_token(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        deps,
        "decode_ephemeral_listener_token",
        mock.Mock(side_effect=ValueError("not a listener token")),
    )
    fake_user = mock.Mock(id="host-1", status="ACTIVE")

    async def fake_build(
        redis_client: object, authorization: object, *, verify_exp: bool
    ) -> deps.AccessTokenContext:
        return deps.AccessTokenContext(token="t", subject="host-1", issued_at=None, expires_at=None)

    monkeypatch.setattr(deps, "_build_token_context", fake_build)
    user_repo = mock.Mock()
    user_repo.get_by_id = mock.AsyncMock(return_value=fake_user)

    context = await deps.get_room_actor(mock.Mock(), user_repo, "Bearer host.token")

    assert context.host_id == "host-1"
    assert context.listener_room_id is None


async def test_get_room_actor_raises_when_host_account_missing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        deps,
        "decode_ephemeral_listener_token",
        mock.Mock(side_effect=ValueError("not a listener token")),
    )

    async def fake_build(
        redis_client: object, authorization: object, *, verify_exp: bool
    ) -> deps.AccessTokenContext:
        return deps.AccessTokenContext(token="t", subject="host-1", issued_at=None, expires_at=None)

    monkeypatch.setattr(deps, "_build_token_context", fake_build)
    user_repo = mock.Mock()
    user_repo.get_by_id = mock.AsyncMock(return_value=None)

    with pytest.raises(UserAccountMissingException):
        await deps.get_room_actor(mock.Mock(), user_repo, "Bearer host.token")


async def test_authenticate_ws_host_returns_active_user(monkeypatch: pytest.MonkeyPatch) -> None:
    fake_user = mock.Mock(id="host-1", status="ACTIVE")

    async def fake_build(
        redis_client: object, authorization: object, *, verify_exp: bool
    ) -> deps.AccessTokenContext:
        assert authorization == "Bearer ws-token"
        return deps.AccessTokenContext(token="t", subject="host-1", issued_at=None, expires_at=None)

    monkeypatch.setattr(deps, "_build_token_context", fake_build)
    user_repo = mock.Mock()
    user_repo.get_by_id = mock.AsyncMock(return_value=fake_user)

    result = await deps.authenticate_ws_host("ws-token", mock.Mock(), user_repo)

    assert result is fake_user


async def test_authenticate_ws_host_raises_when_account_missing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def fake_build(
        redis_client: object, authorization: object, *, verify_exp: bool
    ) -> deps.AccessTokenContext:
        return deps.AccessTokenContext(token="t", subject="host-1", issued_at=None, expires_at=None)

    monkeypatch.setattr(deps, "_build_token_context", fake_build)
    user_repo = mock.Mock()
    user_repo.get_by_id = mock.AsyncMock(return_value=None)

    with pytest.raises(UserAccountMissingException):
        await deps.authenticate_ws_host("ws-token", mock.Mock(), user_repo)


def test_get_share_link_service_wires_dependencies() -> None:
    from app.services.share_link_service import ShareLinkService

    db = mock.Mock()
    room_repo = mock.Mock(spec=RoomRepository)
    guard = mock.Mock(spec=EntitlementGuard)
    redis_client = mock.Mock()
    room_service = mock.Mock(spec=RoomService)
    summary_service = mock.Mock()

    svc = deps.get_share_link_service(
        session=db,
        room_repo=room_repo,
        entitlement_guard=guard,
        redis_client=redis_client,
        room_service=room_service,
        summary_service=summary_service,
    )
    assert isinstance(svc, ShareLinkService)
    assert svc.session is db
    assert svc.room_repo is room_repo
    assert svc.entitlement_guard is guard
    assert svc.redis is redis_client
    assert svc.room_service is room_service
    assert svc.summary_service is summary_service
