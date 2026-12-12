"""Authentication and Identity Business Service.

Orchestrates Cognito integration with PostgreSQL User and Wallet repositories.
"""

import logging
import math
import time
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import jwt
import redis.asyncio as aioredis
from redis.exceptions import RedisError
from sqlalchemy.exc import IntegrityError

from app.core.exceptions import (
    AccountNotActiveException,
    AccountReRegistrationCooldownException,
    AccountSuspendedException,
    AdminAccessRequiredException,
    AppException,
    BadGatewayException,
    ConflictException,
    EmailAlreadyRegisteredException,
    ForbiddenException,
    InvalidCredentialsException,
    InvalidResetCodeException,
    NotFoundException,
    ServiceUnavailableException,
    SessionInvalidException,
    TooManyRequestsException,
    UnauthorizedException,
    ValidationException,
)
from app.integrations.cognito import CognitoClient, get_cognito_client
from app.models.plan import CreditLedger, Subscription
from app.models.user import User, UserProfile
from app.models.wallet import PaymentTransaction, Wallet, WalletPromoGrant
from app.repositories.plan_repository import PlanRepository
from app.repositories.user_repository import UserRepository, hash_email
from app.repositories.wallet_repository import WalletRepository
from app.schemas.requests.auth import (
    ConfirmRequest,
    ForgotPasswordRequest,
    LoginRequest,
    RegisterRequest,
    ResendOtpRequest,
    ResetPasswordRequest,
)
from app.schemas.responses.auth import (
    ConfirmResponse,
    ForgotPasswordResponse,
    LoginResponse,
    RefreshResponse,
    RegisterResponse,
    ResendOtpResponse,
    ResetPasswordResponse,
    TokenResponse,
    UserProfileResponse,
)
from app.services import token_blocklist
from app.services.anti_abuse_service import AntiAbuseService
from app.utils.credits import ledger_bucket_breakdown
from app.utils.time import ensure_utc

WELCOME_BONUS_AMOUNT = Decimal("200.00")  # Promo Credits (30-day expiry)
WELCOME_BONUS_EXPIRY_DAYS = 30
RESEND_OTP_COOLDOWN_SECONDS = 60
FORGOT_PASSWORD_MAX_ATTEMPTS = 3
FORGOT_PASSWORD_WINDOW_SECONDS = 900
RESET_PASSWORD_MAX_FAILED_ATTEMPTS = 5
RESET_PASSWORD_WINDOW_SECONDS = 900
CONFIRM_OTP_MAX_FAILED_ATTEMPTS = 5
CONFIRM_OTP_WINDOW_SECONDS = 900
LOGIN_EMAIL_MAX_FAILED_ATTEMPTS = 10
LOGIN_IP_MAX_FAILED_ATTEMPTS = 20
LOGIN_WINDOW_SECONDS = 900
logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class LoginResult:
    """Public login payload plus the refresh token that must only be set as an HttpOnly cookie."""

    response: LoginResponse
    refresh_token: str


@dataclass(frozen=True, slots=True)
class RefreshResult:
    """Public refresh payload plus the rotated refresh token (None if Cognito did not rotate)."""

    response: RefreshResponse
    refresh_token: str | None


class AuthService:
    """Service encapsulating user registration, confirmation, and login workflows."""

    def __init__(
        self,
        user_repo: UserRepository,
        wallet_repo: WalletRepository,
        cognito_client: CognitoClient | None = None,
        redis_client: aioredis.Redis | None = None,
        plan_repo: PlanRepository | None = None,
        anti_abuse: AntiAbuseService | None = None,
    ) -> None:
        self.user_repo = user_repo
        self.wallet_repo = wallet_repo
        self.cognito = cognito_client or get_cognito_client()
        self.redis = redis_client
        self.plan_repo = plan_repo or PlanRepository(session=user_repo.session)
        self.anti_abuse = anti_abuse or AntiAbuseService(redis_client=redis_client)

    async def register(
        self,
        request: RegisterRequest,
        *,
        client_ip: str | None = None,
    ) -> RegisterResponse:
        """Register a new user in Cognito with anti-abuse checks and duplicate/cooldown guards."""
        normalized_email = request.email.strip().lower()

        await self.anti_abuse.check_email_allowed(normalized_email)

        # Acquire IP rate-limit slot before DB account/cooldown checks so probing cannot bypass it.
        ip_slot = await self.anti_abuse.acquire_register_ip_slot(client_ip)
        try:
            existing_user = await self.user_repo.get_by_email(normalized_email)
            if existing_user and existing_user.status == "ACTIVE":
                raise EmailAlreadyRegisteredException("An account with this email already exists")

            deleted_record = await self.user_repo.get_deleted_account_by_email_hash(
                hash_email(normalized_email)
            )
            if deleted_record is not None:
                now = datetime.now(UTC)
                re_register_at = ensure_utc(deleted_record.re_register_allowed_at)
                if now < re_register_at:
                    raise AccountReRegistrationCooldownException()

            await self.cognito.sign_up(
                email=normalized_email,
                password=request.password,
                full_name=request.full_name,
            )
        except (
            TooManyRequestsException,
            ConflictException,
            ValidationException,
            ForbiddenException,
        ):
            # Preserve the consumed IP slot when anti-abuse, cooldown, or Cognito rejects sign-up.
            raise
        except Exception:
            await self.anti_abuse.release_register_ip_slot(client_ip, ip_slot)
            raise

        # Note: Per TASK-AUTH-01 / FR-101.1, PostgreSQL persistence of users and wallets
        # is deferred until OTP is successfully confirmed in TASK-AUTH-02.
        return RegisterResponse(
            status="CONFIRMATION_REQUIRED",
            email=normalized_email,
        )

    async def _ensure_host_account_initialized(
        self,
        *,
        user_sub: str,
        normalized_email: str,
        full_name: str,
    ) -> User:
        """Idempotently initialize user, profile, FREE subscription, and 3-bucket wallet.

        Each step runs in its own savepoint and treats an IntegrityError as "a concurrent
        duplicate request already created it", which keeps the flow safe under READ COMMITTED.
        """
        user = await self._ensure_active_user(user_sub, normalized_email, full_name)

        # Re-registered emails that previously deleted their account do not receive
        # new-account welcome benefits (200 Cr Promo Welcome Bonus).
        prior_deleted_record = await self.user_repo.get_deleted_account_by_email_hash(
            hash_email(normalized_email)
        )
        eligible_for_welcome_bonus = prior_deleted_record is None
        now = datetime.now(UTC)

        await self._ensure_free_subscription(user_sub)
        wallet = await self._ensure_wallet(
            user_sub,
            initial_promo=WELCOME_BONUS_AMOUNT if eligible_for_welcome_bonus else Decimal("0.00"),
            promo_expires_at=(
                now + timedelta(days=WELCOME_BONUS_EXPIRY_DAYS)
                if eligible_for_welcome_bonus
                else None
            ),
        )
        if eligible_for_welcome_bonus:
            await self._record_welcome_bonus(user_sub, wallet, now)

        refreshed = await self.user_repo.get_by_email(normalized_email, include_profile=True)
        return refreshed or user

    async def _ensure_active_user(
        self, user_sub: str, normalized_email: str, full_name: str
    ) -> User:
        """Create the HOST user + default profile, or activate an existing PENDING row."""
        user = await self.user_repo.get_by_id(user_sub)
        if not user:
            try:
                async with self.user_repo.session.begin_nested():
                    user = User(
                        id=user_sub,
                        email=normalized_email,
                        role="HOST",
                        status="ACTIVE",
                    )
                    profile = UserProfile(
                        user_id=user_sub,
                        full_name=full_name,
                        timezone="Asia/Ho_Chi_Minh",
                        default_source_lang="vi-VN",
                        default_target_langs=["en-US"],
                    )
                    await self.user_repo.create_user_with_profile(user=user, profile=profile)
            except IntegrityError:
                user = await self.user_repo.get_by_id(user_sub)
        elif user.status in ("PENDING", "PENDING_VERIFICATION"):
            user.status = "ACTIVE"
            await self.user_repo.update(user)
        elif user.status != "ACTIVE":
            self._ensure_active(user)

        if user is None:
            raise RuntimeError(f"Failed to initialize or retrieve user {user_sub}")
        return user

    async def _ensure_free_subscription(self, user_sub: str) -> None:
        """Give the host the default FREE subscription, seeding the plan catalog if empty."""
        free_plan = await self.plan_repo.get_plan_by_code("FREE")
        if free_plan is None:
            await self.plan_repo.seed_default_catalog()
            free_plan = await self.plan_repo.get_plan_by_code("FREE")
        if free_plan is None:
            return
        existing_sub = await self.plan_repo.get_subscription_by_host_id(
            user_sub, include_plan=False
        )
        if existing_sub is not None:
            return
        try:
            async with self.user_repo.session.begin_nested():
                await self.plan_repo.create_subscription(
                    Subscription(
                        host_id=user_sub,
                        plan_id=free_plan.id,
                        status="ACTIVE",
                        payment_provider="SYSTEM",
                        cancel_at_period_end=False,
                    )
                )
        except IntegrityError:
            pass

    async def _ensure_wallet(
        self,
        user_sub: str,
        *,
        initial_promo: Decimal,
        promo_expires_at: datetime | None,
    ) -> Wallet:
        """Create the 3-bucket wallet (seeded with the welcome promo) unless it already exists."""
        wallet = await self.wallet_repo.get_by_host_id(user_sub)
        if not wallet:
            try:
                async with self.user_repo.session.begin_nested():
                    wallet = Wallet(
                        host_id=user_sub,
                        promo_credits=initial_promo,
                        promo_expires_at=promo_expires_at,
                        plan_credits=Decimal("0.00"),
                        topup_credits=Decimal("0.00"),
                        auto_degrade_tts=True,
                        auto_topup_enabled=False,
                    )
                    await self.wallet_repo.create(wallet)
                    if initial_promo > Decimal("0.00") and promo_expires_at is not None:
                        self.user_repo.session.add(
                            WalletPromoGrant(
                                host_id=user_sub,
                                initial_credits=initial_promo,
                                remaining_credits=initial_promo,
                                expires_at=promo_expires_at,
                                source_reference="welcome_bonus",
                            )
                        )
                        await self.user_repo.session.flush()
            except IntegrityError:
                wallet = await self.wallet_repo.get_by_host_id(user_sub)

        if wallet is None:
            raise RuntimeError(f"Failed to initialize or retrieve wallet for user {user_sub}")
        return wallet

    async def _record_welcome_bonus(self, user_sub: str, wallet: Wallet, now: datetime) -> None:
        """Record the welcome promo transaction + ledger row once (keyed by welcome_{sub})."""
        welcome_tx_id = f"welcome_{user_sub}"
        if await self.wallet_repo.get_transaction_by_provider_id(welcome_tx_id):
            return
        try:
            async with self.user_repo.session.begin_nested():
                await self.wallet_repo.create_transaction(
                    PaymentTransaction(
                        host_id=user_sub,
                        transaction_id=welcome_tx_id,
                        type="PROMO_CREDIT",
                        provider="SYSTEM",
                        amount=WELCOME_BONUS_AMOUNT,
                        credits_granted=WELCOME_BONUS_AMOUNT,
                        bonus_credits=Decimal("0.00"),
                        bucket="PROMO",
                        status="SUCCEEDED",
                        metadata_json={"reason": "welcome_bonus"},
                        completed_at=now,
                    )
                )
                await self.plan_repo.record_credit_ledger(
                    CreditLedger(
                        host_id=user_sub,
                        event_type="GRANT_PROMO",
                        reference_id=welcome_tx_id,
                        description="Welcome Bonus (200 Cr, valid for 30 days)",
                        credits_delta=WELCOME_BONUS_AMOUNT,
                        bucket_breakdown=ledger_bucket_breakdown(promo=WELCOME_BONUS_AMOUNT),
                        balance_after=wallet.total_credits,
                    )
                )
        except IntegrityError:
            pass

    async def confirm_sign_up(self, request: ConfirmRequest) -> ConfirmResponse:
        """Confirm user registration with verification code and initialize PostgreSQL records."""
        normalized_email = request.email.strip().lower()
        failure_key = f"email:{normalized_email}:confirm_otp_failures"
        await self._check_failure_rate_limit(
            failure_key,
            max_attempts=CONFIRM_OTP_MAX_FAILED_ATTEMPTS,
            window_seconds=CONFIRM_OTP_WINDOW_SECONDS,
            message="Too many failed confirmation attempts.",
        )
        try:
            result = await self.cognito.confirm_sign_up(
                email=normalized_email,
                confirmation_code=request.confirmation_code,
            )
        except ValidationException:
            # Cognito rejects re-confirming an already CONFIRMED user with the same uniform
            # 422. If a previous confirm succeeded in Cognito but failed before PostgreSQL was
            # initialized, the user would be stuck forever, so heal that one case. Accounts that
            # are fully initialized keep the uniform error (no account-status probing).
            healed = await self._get_confirmed_user_without_local_account(normalized_email)
            if healed is None:
                await self._record_failure_attempt(
                    failure_key, window_seconds=CONFIRM_OTP_WINDOW_SECONDS
                )
                raise
            result = {"status": "CONFIRMED", "sub": healed["sub"], "name": healed["name"]}

        await self._clear_failure_attempts(failure_key)
        user_sub = result.get("sub")
        full_name = result.get("name")
        if not user_sub or full_name is None:
            user_info = await self.cognito.get_user_info(normalized_email)
            user_sub = user_sub or user_info["sub"]
            full_name = user_info.get("name") or normalized_email.split("@")[0]
        else:
            full_name = full_name or normalized_email.split("@")[0]

        await self._ensure_host_account_initialized(
            user_sub=user_sub,
            normalized_email=normalized_email,
            full_name=full_name,
        )

        return ConfirmResponse(
            status=result.get("status", "CONFIRMED"),
        )

    async def _get_confirmed_user_without_local_account(
        self, normalized_email: str
    ) -> dict[str, str] | None:
        """Return Cognito user info when the user is CONFIRMED there but missing in PostgreSQL."""
        try:
            user_info = await self.cognito.get_user_info(normalized_email)
        except AppException:
            # Lookup failures must not change the original 422 into a different signal.
            return None
        if user_info.get("status") != "CONFIRMED" or not user_info.get("sub"):
            return None
        if await self.user_repo.get_by_email(normalized_email) is not None:
            return None
        logger.warning(
            "Healing confirm for Cognito-CONFIRMED user missing in PostgreSQL (sub=%s)",
            user_info["sub"],
        )
        return user_info

    async def resend_otp(self, request: ResendOtpRequest) -> ResendOtpResponse:
        """Resend confirmation OTP with a 60-second Redis rate limit per email."""
        normalized_email = request.email.strip().lower()
        rate_key = f"email:{normalized_email}:resend_limit"

        if self.redis is not None:
            try:
                acquired = await self.redis.set(
                    rate_key, "1", ex=RESEND_OTP_COOLDOWN_SECONDS, nx=True
                )
                if not acquired:
                    ttl = await self.redis.ttl(rate_key)
                    retry_after = ttl if ttl > 0 else RESEND_OTP_COOLDOWN_SECONDS
                    raise TooManyRequestsException(
                        f"Please wait {retry_after} seconds before requesting another OTP",
                        details={"retryAfter": retry_after},
                    )
            except RedisError as exc:
                raise ServiceUnavailableException(
                    "Rate limit store is temporarily unavailable"
                ) from exc

        try:
            await self.cognito.resend_confirmation_code(normalized_email)
        except (NotFoundException, ConflictException):
            # Return the same 200 response for unknown or already-confirmed emails to block
            # account enumeration while preserving the 60s cooldown against abuse.
            return ResendOtpResponse(
                status="OTP_SENT",
                email=normalized_email,
                retry_after=RESEND_OTP_COOLDOWN_SECONDS,
            )
        except TooManyRequestsException:
            # Preserve the 60s Redis cooldown when Cognito itself throttles the request
            raise
        except Exception:
            if self.redis is not None:
                try:
                    await self.redis.delete(rate_key)
                except RedisError as redis_exc:
                    # Never mask the original Cognito error when Redis cleanup also fails.
                    logger.warning("Failed to roll back resend_otp cooldown key: %s", redis_exc)
            raise

        return ResendOtpResponse(
            status="OTP_SENT",
            email=normalized_email,
            retry_after=RESEND_OTP_COOLDOWN_SECONDS,
        )

    async def forgot_password(self, request: ForgotPasswordRequest) -> ForgotPasswordResponse:
        """Initiate password reset OTP with a 3-per-15-minute sliding-window Redis rate limit."""
        normalized_email = request.email.strip().lower()
        if self.redis is None:
            raise ServiceUnavailableException("Rate limit store is temporarily unavailable")

        rate_key = f"email:{normalized_email}:forgot_password_attempts"
        now = time.time()
        window_start = now - FORGOT_PASSWORD_WINDOW_SECONDS
        member = f"{now:.6f}:{uuid.uuid4().hex}"

        try:
            async with self.redis.pipeline(transaction=True) as pipe:
                pipe.zremrangebyscore(rate_key, "-inf", window_start)
                pipe.zadd(rate_key, {member: now})
                pipe.zcard(rate_key)
                pipe.zrange(rate_key, 0, 0, withscores=True)
                pipe.expire(rate_key, FORGOT_PASSWORD_WINDOW_SECONDS)
                _, _, attempt_count, oldest_entries, _ = await pipe.execute()

            if int(attempt_count) > FORGOT_PASSWORD_MAX_ATTEMPTS:
                # Remove the rejected request so spam does not pollute the sliding window.
                await self.redis.zrem(rate_key, member)
                if oldest_entries:
                    oldest_ts = float(oldest_entries[0][1])
                    retry_after = min(
                        FORGOT_PASSWORD_WINDOW_SECONDS,
                        max(1, math.ceil(oldest_ts + FORGOT_PASSWORD_WINDOW_SECONDS - now)),
                    )
                else:
                    retry_after = FORGOT_PASSWORD_WINDOW_SECONDS
                raise TooManyRequestsException(
                    "Too many password reset requests. "
                    f"Please wait {retry_after} seconds before trying again.",
                    details={"retryAfter": retry_after},
                )
        except RedisError as exc:
            raise ServiceUnavailableException(
                "Rate limit store is temporarily unavailable"
            ) from exc

        try:
            # Block suspended or non-active accounts from triggering reset emails while keeping
            # the response identical to active accounts to prevent account enumeration.
            user = await self.user_repo.get_by_email(normalized_email)
            if user is not None and user.status != "ACTIVE":
                return ForgotPasswordResponse(email=normalized_email)

            await self.cognito.forgot_password(normalized_email)
        except (NotFoundException, ConflictException):
            return ForgotPasswordResponse(email=normalized_email)
        except TooManyRequestsException:
            # Preserve the consumed Redis slot when Cognito itself throttles the request.
            raise
        except Exception:
            try:
                await self.redis.zrem(rate_key, member)
            except RedisError as redis_exc:
                # Never mask the original provider/DB error when Redis cleanup also fails.
                logger.warning(
                    "Failed to roll back forgot_password rate-limit entry: %s", redis_exc
                )
            raise

        return ForgotPasswordResponse(email=normalized_email)

    async def reset_password(self, request: ResetPasswordRequest) -> ResetPasswordResponse:
        """Confirm password reset with OTP and revoke all existing sessions across devices."""
        normalized_email = request.email.strip().lower()
        if self.redis is None:
            raise ServiceUnavailableException("Rate limit store is temporarily unavailable")

        # A 6-digit OTP has only 10^6 possibilities, so cap wrong guesses per email on top of
        # Cognito's own throttling.
        failure_key = f"email:{normalized_email}:reset_password_failures"
        await self._ensure_reset_attempts_allowed(failure_key)

        # Block suspended or non-active accounts with the same error as an invalid OTP
        # to avoid revealing account status.
        user = await self.user_repo.get_by_email(normalized_email)
        if user is not None and user.status != "ACTIVE":
            raise InvalidResetCodeException()

        try:
            await self.cognito.confirm_forgot_password(
                email=normalized_email,
                confirmation_code=request.otp_code,
                new_password=request.new_password,
            )
        except ValidationException:
            await self._record_reset_failure(failure_key)
            raise

        await self._clear_failure_attempts(failure_key)

        # Password is now updated in Cognito; revoke old sessions best-effort so a transient
        # revocation failure never misleads the caller into thinking the reset failed.
        # Only swallow the known provider error, and log at error level because old sessions
        # may still be alive.
        try:
            await self.cognito.admin_global_sign_out(normalized_email)
        except BadGatewayException as exc:
            logger.error(
                "Post-reset Cognito global sign-out failed; refresh tokens may remain valid: %s",
                exc,
            )

        if user is not None:
            try:
                await token_blocklist.revoke_all_for_subject(self.redis, user.id)
            except RedisError as exc:
                logger.error("Post-reset Redis token revocation failed: %s", exc)

        return ResetPasswordResponse()

    async def _check_failure_rate_limit(
        self,
        failure_key: str,
        *,
        max_attempts: int,
        window_seconds: int,
        message: str,
    ) -> None:
        """Reject requests once the Redis failure budget for `failure_key` is exhausted."""
        if self.redis is None:
            return
        try:
            raw_count = await self.redis.get(failure_key)
            if raw_count is not None and int(raw_count) >= max_attempts:
                ttl = await self.redis.ttl(failure_key)
                if ttl == -1:
                    # Self-heal keys missing a TTL (e.g. crash between INCR and EXPIRE).
                    await self.redis.expire(failure_key, window_seconds)
                retry_after = ttl if ttl > 0 else window_seconds
                raise TooManyRequestsException(
                    f"{message} Please wait {retry_after} seconds before trying again.",
                    details={"retryAfter": retry_after},
                )
        except RedisError as exc:
            raise ServiceUnavailableException(
                "Rate limit store is temporarily unavailable"
            ) from exc

    async def _record_failure_attempt(
        self, failure_key: str, *, window_seconds: int
    ) -> None:
        """Increment a Redis failure counter; window starts at the first failure."""
        if self.redis is None:
            return
        try:
            count = await self.redis.incr(failure_key)
            if int(count) == 1 or await self.redis.ttl(failure_key) == -1:
                await self.redis.expire(failure_key, window_seconds)
        except RedisError as exc:
            # Never mask the original validation/auth error when Redis is down; log only.
            logger.warning("Failed to record rate-limit failure: %s", exc)

    async def _clear_failure_attempts(self, *failure_keys: str) -> None:
        """Best-effort clear of failure counters after a successful attempt."""
        if self.redis is None or not failure_keys:
            return
        try:
            # Delete one key at a time to avoid Valkey Cluster CROSSSLOT errors.
            for key in failure_keys:
                await self.redis.delete(key)
        except RedisError as exc:
            logger.warning("Failed to clear failure counters: %s", exc)

    async def _ensure_reset_attempts_allowed(self, failure_key: str) -> None:
        """Reject further OTP guesses once the per-email failure budget is exhausted."""
        await self._check_failure_rate_limit(
            failure_key,
            max_attempts=RESET_PASSWORD_MAX_FAILED_ATTEMPTS,
            window_seconds=RESET_PASSWORD_WINDOW_SECONDS,
            message="Too many failed password reset attempts.",
        )

    async def _record_reset_failure(self, failure_key: str) -> None:
        """Count a failed OTP confirmation; window starts at the first failure."""
        await self._record_failure_attempt(
            failure_key, window_seconds=RESET_PASSWORD_WINDOW_SECONDS
        )

    @staticmethod
    def _ensure_active(user: User) -> None:
        """Default-deny: only ACTIVE accounts may obtain or renew a session."""
        if user.status == "SUSPENDED":
            raise AccountSuspendedException()
        if user.status != "ACTIVE":
            raise AccountNotActiveException()

    async def _check_login_rate_limits(
        self, *, normalized_email: str, client_ip: str | None
    ) -> tuple[str, str | None]:
        email_key = f"email:{normalized_email}:login_failures"
        ip_key = f"ip:{client_ip}:login_failures" if client_ip else None
        await self._check_failure_rate_limit(
            email_key,
            max_attempts=LOGIN_EMAIL_MAX_FAILED_ATTEMPTS,
            window_seconds=LOGIN_WINDOW_SECONDS,
            message="Too many failed login attempts.",
        )
        if ip_key is not None:
            await self._check_failure_rate_limit(
                ip_key,
                max_attempts=LOGIN_IP_MAX_FAILED_ATTEMPTS,
                window_seconds=LOGIN_WINDOW_SECONDS,
                message="Too many failed login attempts from this IP.",
            )
        return email_key, ip_key

    async def login(
        self, request: LoginRequest, *, client_ip: str | None = None
    ) -> LoginResult:
        """Authenticate user against Cognito and retrieve profile details from database."""
        normalized_email = request.email.strip().lower()
        email_key, ip_key = await self._check_login_rate_limits(
            normalized_email=normalized_email, client_ip=client_ip
        )

        # Authenticate via Cognito
        try:
            auth_tokens = await self.cognito.authenticate(
                email=normalized_email,
                password=request.password,
            )
        except InvalidCredentialsException:
            await self._record_failure_attempt(email_key, window_seconds=LOGIN_WINDOW_SECONDS)
            if ip_key is not None:
                await self._record_failure_attempt(ip_key, window_seconds=LOGIN_WINDOW_SECONDS)
            raise

        await self._clear_failure_attempts(email_key)

        # Retrieve user and profile from database; self-heal if the user was confirmed
        # in Cognito out-of-band (e.g., admin confirmation or crash after Cognito confirm).
        user = await self.user_repo.get_by_email(normalized_email, include_profile=True)
        if not user:
            user_info = await self.cognito.get_user_info(normalized_email)
            user_sub = user_info.get("sub")
            if not user_sub:
                raise InvalidCredentialsException()
            full_name = user_info.get("name") or normalized_email.split("@")[0]
            user = await self._ensure_host_account_initialized(
                user_sub=user_sub,
                normalized_email=normalized_email,
                full_name=full_name,
            )
        self._ensure_active(user)

        return LoginResult(
            response=LoginResponse(
                tokens=TokenResponse(
                    access_token=auth_tokens["accessToken"],
                    id_token=auth_tokens["idToken"],
                    expires_in=auth_tokens.get("expiresIn", 3600),
                ),
                user=self._build_user_profile(user),
            ),
            refresh_token=auth_tokens["refreshToken"],
        )

    async def login_admin(
        self, request: LoginRequest, *, client_ip: str | None = None
    ) -> LoginResult:
        """Authenticate against Cognito and enforce active ADMIN role before issuing session."""
        result = await self.login(request, client_ip=client_ip)
        user_profile = result.response.user
        if user_profile.role != "ADMIN" or user_profile.status != "ACTIVE":
            if result.refresh_token:
                try:
                    await self.cognito.revoke_token(result.refresh_token)
                except Exception:
                    logger.debug("Best-effort refresh token revoke failed for non-admin login")
            raise AdminAccessRequiredException()
        return result

    @staticmethod
    def _build_user_profile(user: User) -> UserProfileResponse:
        """Map User ORM entity and optional profile relation into UserProfileResponse."""
        profile_data = user.profile
        return UserProfileResponse(
            id=user.id,
            email=user.email,
            role=user.role,
            status=user.status,
            full_name=profile_data.full_name if profile_data else None,
            avatar_url=profile_data.avatar_url if profile_data else None,
            default_source_lang=profile_data.default_source_lang if profile_data else "vi-VN",
            default_target_langs=profile_data.default_target_langs if profile_data else [],
            timezone=profile_data.timezone if profile_data else "Asia/Ho_Chi_Minh",
        )

    async def logout(
        self,
        *,
        access_token: str,
        subject: str,
        expires_at: int | None,
        refresh_token: str | None,
        global_sign_out: bool,
        session_id: str | None = None,
    ) -> None:
        """Revoke the session at Cognito, then block the access token locally.

        Cognito goes first so a Cognito outage leaves the session intact and the client can
        retry. An UnauthorizedException from Cognito means the token is already dead, which is
        the desired end state, so the call stays idempotent.
        """
        if self.redis is None:
            # Without the blocklist a 204 would claim a revocation that is not enforced.
            raise ServiceUnavailableException("Session store is not configured")

        if global_sign_out and expires_at is not None and expires_at <= int(time.time()):
            # GlobalSignOut needs a live access token; the client must refresh and retry
            # instead of us silently skipping the Cognito half of a global sign-out.
            raise SessionInvalidException("Access token expired; refresh and retry global sign-out")

        try:
            if global_sign_out:
                await self.cognito.global_sign_out(access_token)
            elif refresh_token:
                await self.cognito.revoke_token(refresh_token)
        except UnauthorizedException:
            pass

        # Access tokens are validated locally, so Cognito revocation alone would not stop them.
        if global_sign_out:
            await token_blocklist.revoke_all_for_subject(self.redis, subject)
        else:
            await token_blocklist.revoke_access_token(self.redis, access_token, expires_at)
            if session_id:
                # Earlier unexpired access tokens of the same session must die with it.
                await token_blocklist.revoke_session(self.redis, session_id)

    async def refresh_session(self, refresh_token: str) -> RefreshResult:
        """Refresh access and ID tokens via Cognito while enforcing account status."""
        normalized_token = refresh_token.strip()
        if not normalized_token:
            raise SessionInvalidException("Missing refresh token")

        refreshed = await self.cognito.refresh_tokens(normalized_token)

        # Decode unverified claims solely to read sub because the token was just
        # received directly over TLS from Cognito InitiateAuth.
        sub: str | None = None
        for token_key in ("idToken", "accessToken"):
            raw_jwt = refreshed.get(token_key)
            if not raw_jwt:
                continue
            try:
                claims = jwt.decode(raw_jwt, options={"verify_signature": False})
                candidate = claims.get("sub")
                if isinstance(candidate, str) and candidate:
                    sub = candidate
                    break
            except jwt.PyJWTError:
                continue

        if not sub:
            raise SessionInvalidException("Refreshed token missing subject identifier")

        user = await self.user_repo.get_by_id(sub, include_profile=True)
        if not user:
            raise SessionInvalidException()
        self._ensure_active(user)

        return RefreshResult(
            response=RefreshResponse(
                tokens=TokenResponse(
                    access_token=refreshed["accessToken"],
                    id_token=refreshed["idToken"],
                    expires_in=refreshed.get("expiresIn", 3600),
                ),
                user=self._build_user_profile(user),
            ),
            refresh_token=refreshed.get("refreshToken"),
        )
