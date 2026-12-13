"""FastAPI Route Dependencies: Database Sessions, Authentication, and Repositories/Services.

Provides dependency injection for async database transactions, JWT bearer validation,
repositories, domain services, and Redis connection pooling across REST endpoints.
"""

from dataclasses import dataclass
from typing import Annotated

import redis.asyncio as aioredis
from fastapi import Depends, Header
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.db import get_db
from app.core.exceptions import (
    AccountNotActiveOrSuspendedException,
    AdminAccessRequiredException,
    InvalidAccessTokenException,
    InvalidListenerTokenException,
    ListenerTokenNotAllowedException,
    MissingBearerTokenException,
    TokenMissingSubjectException,
    TokenRevokedException,
    UserAccountMissingException,
)
from app.core.security import (
    EPHEMERAL_LISTENER_TOKEN_TYPE,
    decode_ephemeral_listener_token,
    extract_bearer_token,
)
from app.integrations.cognito import get_cognito_client
from app.integrations.stripe import get_stripe_client
from app.models.user import User
from app.repositories.admin_host_repository import AdminHostRepository
from app.repositories.admin_operations_repository import AdminOperationsRepository
from app.repositories.admin_payment_repository import AdminPaymentRepository
from app.repositories.admin_promo_repository import AdminPromoRepository
from app.repositories.admin_repository import AdminRepository
from app.repositories.plan_repository import PlanRepository
from app.repositories.room_repository import RoomRepository
from app.repositories.user_repository import UserRepository
from app.repositories.wallet_repository import WalletRepository
from app.services import token_blocklist
from app.services.admin_anti_abuse_service import AdminAntiAbuseService
from app.services.admin_audit_service import AdminAuditService
from app.services.admin_host_service import AdminHostService
from app.services.admin_operations_service import AdminOperationsService
from app.services.admin_payment_service import AdminPaymentService
from app.services.admin_pricing_service import AdminPricingService
from app.services.admin_promo_service import AdminPromoService
from app.services.admin_stats_service import AdminStatsService
from app.services.ai_summary_service import AiSummaryService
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
from app.services.share_link_service import ShareLinkService
from app.services.user_service import UserService
from app.services.vietqr_payment_service import VietQRPaymentService
from app.services.wallet_service import WalletService

_redis_client: aioredis.Redis | None = None
_binary_redis_client: aioredis.Redis | None = None

REDIS_CONNECT_TIMEOUT_SECONDS = 2.0
REDIS_SOCKET_TIMEOUT_SECONDS = 2.0


async def get_redis() -> aioredis.Redis:
    """Yield or initialize singleton async Redis client (UTF-8 decoded)."""
    global _redis_client
    if _redis_client is None:
        settings = get_settings()
        _redis_client = aioredis.from_url(
            settings.redis.url,
            encoding="utf-8",
            decode_responses=True,
            socket_connect_timeout=REDIS_CONNECT_TIMEOUT_SECONDS,
            socket_timeout=REDIS_SOCKET_TIMEOUT_SECONDS,
            retry_on_timeout=False,
        )
    return _redis_client


async def get_binary_redis() -> aioredis.Redis:
    """Yield or initialize singleton async Redis client storing raw binary payloads."""
    global _binary_redis_client
    if _binary_redis_client is None:
        settings = get_settings()
        _binary_redis_client = aioredis.from_url(
            settings.redis.url,
            decode_responses=False,
            socket_connect_timeout=REDIS_CONNECT_TIMEOUT_SECONDS,
            socket_timeout=REDIS_SOCKET_TIMEOUT_SECONDS,
            retry_on_timeout=False,
        )
    return _binary_redis_client


async def close_redis_connection() -> None:
    """Close singleton async Redis connection pools on application shutdown."""
    global _redis_client, _binary_redis_client
    if _redis_client is not None:
        await _redis_client.aclose()
        _redis_client = None
    if _binary_redis_client is not None:
        await _binary_redis_client.aclose()
        _binary_redis_client = None


# Repository dependencies
def get_user_repository(
    db: Annotated[AsyncSession, Depends(get_db)],
) -> UserRepository:
    """Provide UserRepository instance bound to current AsyncSession."""
    return UserRepository(session=db)


def get_wallet_repository(
    db: Annotated[AsyncSession, Depends(get_db)],
) -> WalletRepository:
    """Provide WalletRepository instance bound to current AsyncSession."""
    return WalletRepository(session=db)


def get_room_repository(
    db: Annotated[AsyncSession, Depends(get_db)],
) -> RoomRepository:
    """Provide RoomRepository instance bound to current AsyncSession."""
    return RoomRepository(session=db)


def get_plan_repository(
    db: Annotated[AsyncSession, Depends(get_db)],
) -> PlanRepository:
    """Provide PlanRepository instance bound to current AsyncSession."""
    return PlanRepository(session=db)


def get_admin_repository(
    db: Annotated[AsyncSession, Depends(get_db)],
) -> AdminRepository:
    """Provide AdminRepository instance bound to current AsyncSession."""
    return AdminRepository(session=db)


def get_admin_host_repository(
    db: Annotated[AsyncSession, Depends(get_db)],
) -> AdminHostRepository:
    """Provide AdminHostRepository instance bound to current AsyncSession."""
    return AdminHostRepository(session=db)


def get_admin_payment_repository(
    db: Annotated[AsyncSession, Depends(get_db)],
) -> AdminPaymentRepository:
    """Provide AdminPaymentRepository instance bound to current AsyncSession."""
    return AdminPaymentRepository(session=db)


def get_admin_promo_repository(
    db: Annotated[AsyncSession, Depends(get_db)],
) -> AdminPromoRepository:
    """Provide AdminPromoRepository instance bound to current AsyncSession."""
    return AdminPromoRepository(session=db)


def get_admin_operations_repository(
    db: Annotated[AsyncSession, Depends(get_db)],
) -> AdminOperationsRepository:
    """Provide AdminOperationsRepository instance bound to current AsyncSession."""
    return AdminOperationsRepository(session=db)


# Service dependencies
def get_entitlement_guard(
    plan_repo: Annotated[PlanRepository, Depends(get_plan_repository)],
    redis_client: Annotated[aioredis.Redis, Depends(get_redis)],
) -> EntitlementGuard:
    """Provide Redis-cached EntitlementGuard bound to current PlanRepository."""
    return EntitlementGuard(plan_repo=plan_repo, redis_client=redis_client)


def get_anti_abuse_service(
    redis_client: Annotated[aioredis.Redis, Depends(get_redis)],
) -> AntiAbuseService:
    """Provide AntiAbuseService wired with Redis."""
    return AntiAbuseService(redis_client=redis_client)


def get_notification_service(
    redis_client: Annotated[aioredis.Redis, Depends(get_redis)],
) -> NotificationService:
    """Provide NotificationService wired with SES client and Redis dedup store."""
    return NotificationService(redis_client=redis_client)


def get_plan_service(
    plan_repo: Annotated[PlanRepository, Depends(get_plan_repository)],
) -> PlanService:
    """Provide PlanService wired with PlanRepository."""
    return PlanService(plan_repo=plan_repo)


def get_admin_audit_service(
    admin_repo: Annotated[AdminRepository, Depends(get_admin_repository)],
) -> AdminAuditService:
    """Provide AdminAuditService wired with AdminRepository."""
    return AdminAuditService(admin_repo=admin_repo)


def get_admin_stats_service(
    admin_repo: Annotated[AdminRepository, Depends(get_admin_repository)],
    room_repo: Annotated[RoomRepository, Depends(get_room_repository)],
    redis_client: Annotated[aioredis.Redis, Depends(get_redis)],
) -> AdminStatsService:
    """Provide AdminStatsService wired with AdminRepository, RoomRepository, and Redis."""
    return AdminStatsService(
        admin_repo=admin_repo,
        room_repo=room_repo,
        redis_client=redis_client,
    )


def get_auth_service(
    user_repo: Annotated[UserRepository, Depends(get_user_repository)],
    wallet_repo: Annotated[WalletRepository, Depends(get_wallet_repository)],
    plan_repo: Annotated[PlanRepository, Depends(get_plan_repository)],
    anti_abuse: Annotated[AntiAbuseService, Depends(get_anti_abuse_service)],
    redis_client: Annotated[aioredis.Redis, Depends(get_redis)],
) -> AuthService:
    """Provide AuthService wired with user, wallet, plan repos, anti-abuse, and Redis."""
    return AuthService(
        user_repo=user_repo,
        wallet_repo=wallet_repo,
        plan_repo=plan_repo,
        anti_abuse=anti_abuse,
        redis_client=redis_client,
    )


def get_wallet_service(
    wallet_repo: Annotated[WalletRepository, Depends(get_wallet_repository)],
    plan_repo: Annotated[PlanRepository, Depends(get_plan_repository)],
    entitlement_guard: Annotated[EntitlementGuard, Depends(get_entitlement_guard)],
    redis_client: Annotated[aioredis.Redis, Depends(get_redis)],
) -> WalletService:
    """Provide WalletService wired with repositories, entitlements, and Redis."""
    return WalletService(
        wallet_repo=wallet_repo,
        plan_repo=plan_repo,
        entitlement_guard=entitlement_guard,
        redis_client=redis_client,
    )


def get_receipt_service() -> ReceiptService:
    """Provide stateless PDF ReceiptService."""
    return ReceiptService()


def get_analytics_pdf_service() -> AnalyticsPdfService:
    """Provide stateless PDF AnalyticsPdfService."""
    return AnalyticsPdfService()


def get_room_analytics_service(
    wallet_repo: Annotated[WalletRepository, Depends(get_wallet_repository)],
    entitlement_guard: Annotated[EntitlementGuard, Depends(get_entitlement_guard)],
) -> RoomAnalyticsService:
    """Provide RoomAnalyticsService wired with WalletRepository and EntitlementGuard."""
    return RoomAnalyticsService(
        wallet_repo=wallet_repo,
        entitlement_guard=entitlement_guard,
    )


def get_payment_service(
    wallet_repo: Annotated[WalletRepository, Depends(get_wallet_repository)],
    plan_repo: Annotated[PlanRepository, Depends(get_plan_repository)],
    user_repo: Annotated[UserRepository, Depends(get_user_repository)],
    entitlement_guard: Annotated[EntitlementGuard, Depends(get_entitlement_guard)],
    wallet_service: Annotated[WalletService, Depends(get_wallet_service)],
    notification_service: Annotated[NotificationService, Depends(get_notification_service)],
    redis_client: Annotated[aioredis.Redis, Depends(get_redis)],
) -> PaymentService:
    """Provide PaymentService wired for Stripe Checkout, Webhooks, and Auto Top-up."""
    return PaymentService(
        wallet_repo=wallet_repo,
        plan_repo=plan_repo,
        user_repo=user_repo,
        entitlement_guard=entitlement_guard,
        wallet_service=wallet_service,
        notification_service=notification_service,
        redis_client=redis_client,
    )


def get_vietqr_payment_service(
    wallet_repo: Annotated[WalletRepository, Depends(get_wallet_repository)],
    plan_repo: Annotated[PlanRepository, Depends(get_plan_repository)],
    user_repo: Annotated[UserRepository, Depends(get_user_repository)],
    admin_repo: Annotated[AdminRepository, Depends(get_admin_repository)],
    entitlement_guard: Annotated[EntitlementGuard, Depends(get_entitlement_guard)],
    wallet_service: Annotated[WalletService, Depends(get_wallet_service)],
    notification_service: Annotated[NotificationService, Depends(get_notification_service)],
    redis_client: Annotated[aioredis.Redis, Depends(get_redis)],
) -> VietQRPaymentService:
    """Provide VietQRPaymentService wired for dynamic VietQR & SePay IPN."""
    return VietQRPaymentService(
        wallet_repo=wallet_repo,
        plan_repo=plan_repo,
        user_repo=user_repo,
        admin_repo=admin_repo,
        entitlement_guard=entitlement_guard,
        wallet_service=wallet_service,
        notification_service=notification_service,
        redis_client=redis_client,
    )


def get_user_service(
    user_repo: Annotated[UserRepository, Depends(get_user_repository)],
    room_repo: Annotated[RoomRepository, Depends(get_room_repository)],
    plan_repo: Annotated[PlanRepository, Depends(get_plan_repository)],
    entitlement_guard: Annotated[EntitlementGuard, Depends(get_entitlement_guard)],
    redis_client: Annotated[aioredis.Redis, Depends(get_redis)],
) -> UserService:
    """Provide UserService wired with user/room/plan repositories, entitlements, and Redis."""
    return UserService(
        user_repo=user_repo,
        room_repo=room_repo,
        plan_repo=plan_repo,
        entitlement_guard=entitlement_guard,
        redis_client=redis_client,
    )


def get_room_service(
    room_repo: Annotated[RoomRepository, Depends(get_room_repository)],
    wallet_repo: Annotated[WalletRepository, Depends(get_wallet_repository)],
    entitlement_guard: Annotated[EntitlementGuard, Depends(get_entitlement_guard)],
    redis_client: Annotated[aioredis.Redis, Depends(get_redis)],
) -> RoomService:
    """Provide RoomService wired with room/wallet repos, entitlements, and Redis."""
    return RoomService(
        room_repo=room_repo,
        wallet_repo=wallet_repo,
        entitlement_guard=entitlement_guard,
        redis_client=redis_client,
    )


def get_admin_host_service(
    host_repo: Annotated[AdminHostRepository, Depends(get_admin_host_repository)],
    plan_repo: Annotated[PlanRepository, Depends(get_plan_repository)],
    wallet_repo: Annotated[WalletRepository, Depends(get_wallet_repository)],
    room_repo: Annotated[RoomRepository, Depends(get_room_repository)],
    wallet_service: Annotated[WalletService, Depends(get_wallet_service)],
    entitlement_guard: Annotated[EntitlementGuard, Depends(get_entitlement_guard)],
    room_service: Annotated[RoomService, Depends(get_room_service)],
    audit_service: Annotated[AdminAuditService, Depends(get_admin_audit_service)],
    redis_client: Annotated[aioredis.Redis, Depends(get_redis)],
) -> AdminHostService:
    """Provide AdminHostService wired with repositories, domain services, and AuditService."""
    return AdminHostService(
        host_repo=host_repo,
        plan_repo=plan_repo,
        wallet_repo=wallet_repo,
        room_repo=room_repo,
        wallet_service=wallet_service,
        entitlement_guard=entitlement_guard,
        room_service=room_service,
        audit_service=audit_service,
        redis_client=redis_client,
    )


def get_admin_anti_abuse_service(
    host_repo: Annotated[AdminHostRepository, Depends(get_admin_host_repository)],
    audit_service: Annotated[AdminAuditService, Depends(get_admin_audit_service)],
    redis_client: Annotated[aioredis.Redis, Depends(get_redis)],
) -> AdminAntiAbuseService:
    """Provide AdminAntiAbuseService wired with AdminHostRepository, AuditService, and Redis."""
    return AdminAntiAbuseService(
        host_repo=host_repo,
        audit_service=audit_service,
        redis_client=redis_client,
    )


def get_admin_pricing_service(
    plan_repo: Annotated[PlanRepository, Depends(get_plan_repository)],
    admin_repo: Annotated[AdminRepository, Depends(get_admin_repository)],
    audit_service: Annotated[AdminAuditService, Depends(get_admin_audit_service)],
    redis_client: Annotated[aioredis.Redis, Depends(get_redis)],
) -> AdminPricingService:
    """Provide AdminPricingService wired with PlanRepository, AdminRepository, Audit, and Redis."""
    return AdminPricingService(
        plan_repo=plan_repo,
        admin_repo=admin_repo,
        audit_service=audit_service,
        redis_client=redis_client,
    )


def get_admin_payment_service(
    payment_repo: Annotated[AdminPaymentRepository, Depends(get_admin_payment_repository)],
    wallet_repo: Annotated[WalletRepository, Depends(get_wallet_repository)],
    plan_repo: Annotated[PlanRepository, Depends(get_plan_repository)],
    wallet_service: Annotated[WalletService, Depends(get_wallet_service)],
    entitlement_guard: Annotated[EntitlementGuard, Depends(get_entitlement_guard)],
    audit_service: Annotated[AdminAuditService, Depends(get_admin_audit_service)],
) -> AdminPaymentService:
    """Provide AdminPaymentService wired with repos, wallet/entitlement services, and Stripe."""
    return AdminPaymentService(
        payment_repo=payment_repo,
        wallet_repo=wallet_repo,
        plan_repo=plan_repo,
        wallet_service=wallet_service,
        entitlement_guard=entitlement_guard,
        audit_service=audit_service,
        stripe_client=get_stripe_client(),
    )


def get_admin_promo_service(
    promo_repo: Annotated[AdminPromoRepository, Depends(get_admin_promo_repository)],
    audit_service: Annotated[AdminAuditService, Depends(get_admin_audit_service)],
) -> AdminPromoService:
    """Provide AdminPromoService wired with repository, audit service, and Stripe client."""
    return AdminPromoService(
        promo_repo=promo_repo,
        audit_service=audit_service,
        stripe_client=get_stripe_client(),
    )


def get_admin_operations_service(
    ops_repo: Annotated[AdminOperationsRepository, Depends(get_admin_operations_repository)],
    room_service: Annotated[RoomService, Depends(get_room_service)],
    audit_service: Annotated[AdminAuditService, Depends(get_admin_audit_service)],
    redis_client: Annotated[aioredis.Redis, Depends(get_redis)],
) -> AdminOperationsService:
    """Provide AdminOperationsService wired with repository, RoomService, Audit, and Redis."""
    return AdminOperationsService(
        ops_repo=ops_repo,
        room_service=room_service,
        audit_service=audit_service,
        redis_client=redis_client,
    )


def get_ai_summary_service(
    session: Annotated[AsyncSession, Depends(get_db)],
    entitlement_guard: Annotated[EntitlementGuard, Depends(get_entitlement_guard)],
    redis_client: Annotated[aioredis.Redis, Depends(get_redis)],
) -> AiSummaryService:
    """Provide AiSummaryService wired with DB session, entitlements, and Redis."""
    return AiSummaryService(
        session=session,
        entitlement_guard=entitlement_guard,
        redis_client=redis_client,
    )


def get_share_link_service(
    session: Annotated[AsyncSession, Depends(get_db)],
    room_repo: Annotated[RoomRepository, Depends(get_room_repository)],
    entitlement_guard: Annotated[EntitlementGuard, Depends(get_entitlement_guard)],
    redis_client: Annotated[aioredis.Redis, Depends(get_redis)],
    room_service: Annotated[RoomService, Depends(get_room_service)],
    summary_service: Annotated[AiSummaryService, Depends(get_ai_summary_service)],
) -> ShareLinkService:
    """Provide ShareLinkService wired with DB, entitlements, Redis, room, and summary services."""
    return ShareLinkService(
        session=session,
        room_repo=room_repo,
        entitlement_guard=entitlement_guard,
        redis_client=redis_client,
        room_service=room_service,
        summary_service=summary_service,
    )


# User authentication dependencies
@dataclass(frozen=True, slots=True)
class AccessTokenContext:
    """Validated, non-revoked access token and the claims endpoints need from it."""

    token: str
    subject: str
    issued_at: int | None
    expires_at: int | None
    # Cognito `origin_jti`: identifies the login session that minted this token.
    session_id: str | None = None


async def _build_token_context(
    redis_client: aioredis.Redis,
    authorization: str | None,
    *,
    verify_exp: bool,
) -> AccessTokenContext:
    """Validate the Bearer JWT signature and reject tokens revoked by logout."""
    token = extract_bearer_token(authorization)
    if token is None:
        raise MissingBearerTokenException()
    try:
        # Real Cognito tokens are RS256 (verified via JWKS); offline mode uses local HS256.
        payload = await get_cognito_client().verify_access_token(token, verify_exp=verify_exp)
    except ValueError as e:
        raise InvalidAccessTokenException(str(e)) from e

    # Prevent token type confusion: subscribe-only guest JWTs share jwt_secret_key in local/test.
    if payload.get("token_type") == EPHEMERAL_LISTENER_TOKEN_TYPE:
        raise ListenerTokenNotAllowedException()

    subject: str | None = payload.get("sub")
    if not subject:
        raise TokenMissingSubjectException()

    issued_at = payload.get("iat")
    expires_at = payload.get("exp")
    origin_jti = payload.get("origin_jti")
    context = AccessTokenContext(
        token=token,
        subject=subject,
        issued_at=issued_at if isinstance(issued_at, int) else None,
        expires_at=expires_at if isinstance(expires_at, int) else None,
        session_id=origin_jti if isinstance(origin_jti, str) and origin_jti else None,
    )
    # Fail-closed: this runs before any Cognito call, so during a Redis outage even logout
    # returns 503 rather than risk honouring a revoked token.
    if await token_blocklist.is_revoked(
        redis_client,
        token=token,
        subject=subject,
        issued_at=context.issued_at,
        session_id=context.session_id,
    ):
        raise TokenRevokedException()
    return context


async def get_access_token_context(
    redis_client: Annotated[aioredis.Redis, Depends(get_redis)],
    authorization: Annotated[str | None, Header()] = None,
) -> AccessTokenContext:
    """Authenticate a request: valid signature, not expired, not revoked."""
    return await _build_token_context(redis_client, authorization, verify_exp=True)


async def get_logout_token_context(
    redis_client: Annotated[aioredis.Redis, Depends(get_redis)],
    authorization: Annotated[str | None, Header()] = None,
) -> AccessTokenContext:
    """Like get_access_token_context but tolerates an expired token.

    A user with a stale tab must still be able to revoke the refresh cookie on logout.
    """
    return await _build_token_context(redis_client, authorization, verify_exp=False)


async def get_current_user_id(
    context: Annotated[AccessTokenContext, Depends(get_access_token_context)],
) -> str:
    """Return the sub identifier of the authenticated, non-revoked access token."""
    return context.subject


async def get_current_user(
    user_id: Annotated[str, Depends(get_current_user_id)],
    user_repo: Annotated[UserRepository, Depends(get_user_repository)],
) -> User:
    """Retrieve the full User ORM model via UserRepository for the authenticated subject."""
    user = await user_repo.get_by_id(user_id)
    if not user:
        raise UserAccountMissingException()
    if user.status != "ACTIVE":
        raise AccountNotActiveOrSuspendedException()
    return user


async def require_admin(
    current_user: Annotated[User, Depends(get_current_user)],
) -> User:
    """Enforce System Admin role (`role == 'ADMIN'`) on `/api/v1/admin/*` endpoints."""
    if current_user.role != "ADMIN":
        raise AdminAccessRequiredException()
    return current_user


@dataclass(frozen=True, slots=True)
class ListenerTokenContext:
    """Validated ephemeral guest listener claims from Bearer JWT (FR-106)."""

    listener_id: str
    room_id: str
    display_name: str
    preferred_lang: str


@dataclass(frozen=True, slots=True)
class RoomActorContext:
    """Authenticated caller for room inspection: either a Host or an Ephemeral Listener."""

    host_id: str | None = None
    listener_room_id: str | None = None


async def get_current_listener(
    authorization: Annotated[str | None, Header()] = None,
) -> ListenerTokenContext:
    """Authenticate a guest listener using a 4-hour subscribe-only Ephemeral JWT."""
    token = extract_bearer_token(authorization)
    if token is None:
        raise MissingBearerTokenException()
    try:
        payload = decode_ephemeral_listener_token(token)
    except ValueError as exc:
        raise InvalidListenerTokenException(str(exc)) from exc
    return ListenerTokenContext(
        listener_id=str(payload["sub"]),
        room_id=str(payload["room_id"]),
        display_name=str(payload.get("display_name") or "Guest"),
        preferred_lang=str(payload.get("preferred_lang") or "en-US"),
    )


async def get_room_actor(
    redis_client: Annotated[aioredis.Redis, Depends(get_redis)],
    user_repo: Annotated[UserRepository, Depends(get_user_repository)],
    authorization: Annotated[str | None, Header()] = None,
) -> RoomActorContext:
    """Accept either an authenticated Host Bearer token or a guest Ephemeral Listener JWT."""
    token = extract_bearer_token(authorization)
    if token is None:
        raise MissingBearerTokenException()
    try:
        listener_payload = decode_ephemeral_listener_token(token)
        return RoomActorContext(listener_room_id=str(listener_payload["room_id"]))
    except ValueError:
        pass

    context = await _build_token_context(redis_client, authorization, verify_exp=True)
    user = await user_repo.get_by_id(context.subject)
    if not user:
        raise UserAccountMissingException()
    if user.status != "ACTIVE":
        raise AccountNotActiveOrSuspendedException()
    return RoomActorContext(host_id=user.id)


async def authenticate_ws_host(
    token: str | None,
    redis_client: aioredis.Redis,
    user_repo: UserRepository,
) -> User:
    """Authenticate a Host WebSocket connection reusing Bearer JWT + blocklist checks."""
    authorization = f"Bearer {token.strip()}" if token and token.strip() else None
    context = await _build_token_context(redis_client, authorization, verify_exp=True)
    user = await user_repo.get_by_id(context.subject)
    if not user:
        raise UserAccountMissingException()
    if user.status != "ACTIVE":
        raise AccountNotActiveOrSuspendedException()
    return user
