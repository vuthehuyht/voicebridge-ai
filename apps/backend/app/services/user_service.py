"""User Profile, Preferences, Billing Info, Avatar, and Security Service."""

import contextlib
import logging
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import redis.asyncio as aioredis
from redis.exceptions import RedisError

from app.core.exceptions import (
    AccountDeletionSubscriptionCancelFailedException,
    AccountHasActiveRoomsException,
    AppException,
    AvatarFileSizeInvalidException,
    AvatarFileTypeInvalidException,
    AvatarKeyNotOwnedException,
    AvatarObjectMissingException,
    IncorrectCurrentPasswordException,
    InvalidCredentialsException,
    ServiceUnavailableException,
    UserNotFoundException,
    UserProfileNotFoundException,
)
from app.integrations.cognito import get_cognito_client
from app.integrations.s3 import get_s3_client
from app.integrations.stripe import (
    BaseStripeClient,
    StripeResourceMissingError,
    get_stripe_client,
)
from app.models.user import User
from app.repositories.plan_repository import PlanRepository
from app.repositories.room_repository import RoomRepository
from app.repositories.user_repository import UserRepository, hash_email
from app.schemas.entitlements import PlanEntitlements
from app.schemas.requests.avatar import (
    MAX_AVATAR_SIZE_BYTES,
    AvatarConfirmRequest,
    AvatarUploadUrlRequest,
)
from app.schemas.requests.billing_info import UpdateBillingInfoRequest
from app.schemas.requests.preferences import UpdatePreferencesRequest
from app.schemas.requests.profile import UpdateProfileRequest
from app.schemas.requests.security import ChangePasswordRequest
from app.schemas.responses.plan import SubscriptionSummaryResponse
from app.schemas.responses.user import (
    AvatarConfirmResponse,
    AvatarUploadUrlResponse,
    ChangePasswordResponse,
    UserMeResponse,
    WalletSummaryResponse,
)
from app.services import token_blocklist
from app.services.entitlement_guard import EntitlementGuard

logger = logging.getLogger(__name__)

MIME_TO_EXTENSION: dict[str, str] = {
    "image/jpeg": "jpg",
    "image/png": "png",
    "image/webp": "webp",
}

AVATAR_UPLOAD_TTL_SECONDS = 900  # 15 minutes
RE_REGISTRATION_COOLDOWN_DAYS = 7


class UserService:
    """Business logic for authenticated user profile management and password changes."""

    def __init__(
        self,
        user_repo: UserRepository,
        room_repo: RoomRepository | None = None,
        redis_client: aioredis.Redis | None = None,
        plan_repo: PlanRepository | None = None,
        entitlement_guard: EntitlementGuard | None = None,
        stripe_client: BaseStripeClient | None = None,
    ) -> None:
        self.user_repo = user_repo
        self.room_repo = room_repo
        self.redis = redis_client
        self.plan_repo = plan_repo or PlanRepository(session=user_repo.session)
        self.entitlement_guard = entitlement_guard or EntitlementGuard(
            plan_repo=self.plan_repo, redis_client=redis_client
        )
        self.stripe_client = stripe_client or get_stripe_client()

    @staticmethod
    def _build_user_me_response(
        user: User,
        *,
        subscription_summary: SubscriptionSummaryResponse | None = None,
        entitlements: PlanEntitlements | None = None,
    ) -> UserMeResponse:
        """Map eager-loaded User, UserProfile, Wallet, and Subscription into UserMeResponse."""
        profile = user.profile
        if profile is None:
            raise UserProfileNotFoundException()

        wallet_summary = (
            WalletSummaryResponse(
                balance=user.wallet.total_credits,
                total_credits=user.wallet.total_credits,
                promo_credits=user.wallet.promo_credits,
                promo_expires_at=user.wallet.promo_expires_at,
                plan_credits=user.wallet.plan_credits,
                plan_credits_expires_at=user.wallet.plan_credits_expires_at,
                topup_credits=user.wallet.topup_credits,
                auto_degrade_tts=user.wallet.auto_degrade_tts,
                auto_topup_enabled=user.wallet.auto_topup_enabled,
            )
            if user.wallet is not None
            else None
        )

        return UserMeResponse(
            id=user.id,
            email=user.email,
            role=user.role,
            status=user.status,
            full_name=profile.full_name,
            phone_number=profile.phone_number,
            bio=profile.bio,
            avatar_url=profile.avatar_url,
            timezone=profile.timezone,
            default_source_lang=profile.default_source_lang,
            default_target_langs=list(profile.default_target_langs or []),
            company_name=profile.company_name,
            tax_code=profile.tax_code,
            company_address=profile.company_address,
            preferences=dict(profile.preferences or {}),
            wallet=wallet_summary,
            subscription=subscription_summary,
            entitlements=entitlements,
        )

    async def get_me(self, user_id: str) -> UserMeResponse:
        """Return authenticated user profile, 3-bucket wallet, subscription, and entitlements."""
        user = await self.user_repo.get_by_id(
            user_id,
            include_profile=True,
            include_wallet=True,
            include_subscription=True,
        )
        if not user:
            raise UserNotFoundException()

        # Derive subscription and entitlements from the same DB snapshot to prevent split-brain
        # between DB subscription status and potentially stale Redis entitlement cache.
        sub = user.subscription
        if sub is not None and sub.plan is not None and sub.status in ("ACTIVE", "PAST_DUE"):
            subscription_summary = SubscriptionSummaryResponse(
                plan_code=sub.plan.code,
                plan_name=sub.plan.name,
                status=sub.status,
                payment_provider=sub.payment_provider,
                current_period_end=sub.current_period_end,
                cancel_at_period_end=sub.cancel_at_period_end,
            )
            entitlements = PlanEntitlements.model_validate(sub.plan.entitlements)
        else:
            free_plan = await self.plan_repo.get_plan_by_code("FREE")
            subscription_summary = SubscriptionSummaryResponse(
                plan_code=free_plan.code if free_plan is not None else "FREE",
                plan_name=free_plan.name if free_plan is not None else "Free",
                status="ACTIVE",
                payment_provider="SYSTEM",
                current_period_end=None,
                cancel_at_period_end=False,
            )
            entitlements = (
                PlanEntitlements.model_validate(free_plan.entitlements)
                if free_plan is not None
                else PlanEntitlements()
            )

        return self._build_user_me_response(
            user,
            subscription_summary=subscription_summary,
            entitlements=entitlements,
        )

    async def update_profile(
        self,
        user_id: str,
        payload: UpdateProfileRequest,
    ) -> UserMeResponse:
        """Partially update basic user profile attributes."""
        updates: dict[str, Any] = {}
        if "full_name" in payload.model_fields_set and payload.full_name is not None:
            updates["full_name"] = payload.full_name
        if "phone_number" in payload.model_fields_set:
            updates["phone_number"] = payload.phone_number
        if "timezone" in payload.model_fields_set and payload.timezone is not None:
            updates["timezone"] = payload.timezone
        if "bio" in payload.model_fields_set:
            updates["bio"] = payload.bio

        if updates:
            updated = await self.user_repo.update_profile(user_id, **updates)
            if not updated:
                raise UserProfileNotFoundException()
            await self.user_repo.session.commit()

        return await self.get_me(user_id)

    async def update_preferences(
        self,
        user_id: str,
        payload: UpdatePreferencesRequest,
    ) -> UserMeResponse:
        """Update default translation languages and merged UI/VAD preferences."""
        user = await self.user_repo.get_by_id(user_id, include_profile=True, include_wallet=True)
        if not user or not user.profile:
            raise UserProfileNotFoundException()

        updates: dict[str, Any] = {}
        if (
            "default_source_lang" in payload.model_fields_set
            and payload.default_source_lang is not None
        ):
            updates["default_source_lang"] = payload.default_source_lang
        if (
            "default_target_langs" in payload.model_fields_set
            and payload.default_target_langs is not None
        ):
            updates["default_target_langs"] = payload.default_target_langs
        if "preferences" in payload.model_fields_set and payload.preferences is not None:
            merged_preferences = {**(user.profile.preferences or {}), **payload.preferences}
            updates["preferences"] = merged_preferences

        if updates:
            await self.user_repo.update_profile(user_id, **updates)
            await self.user_repo.session.commit()

        return await self.get_me(user_id)

    async def update_billing_info(
        self,
        user_id: str,
        payload: UpdateBillingInfoRequest,
    ) -> UserMeResponse:
        """Replace company and VAT billing information on the user's profile."""
        updated = await self.user_repo.update_profile(
            user_id,
            company_name=payload.company_name,
            tax_code=payload.tax_code,
            company_address=payload.company_address,
        )
        if not updated:
            raise UserProfileNotFoundException()
        await self.user_repo.session.commit()
        return await self.get_me(user_id)

    async def create_avatar_upload_url(
        self,
        user_id: str,
        payload: AvatarUploadUrlRequest,
    ) -> AvatarUploadUrlResponse:
        """Generate a scoped S3 presigned POST policy for direct avatar upload."""
        ext = MIME_TO_EXTENSION[payload.file_type]
        s3_key = f"avatars/{user_id}/{uuid.uuid4()}.{ext}"
        presigned = await get_s3_client().generate_presigned_upload_url(
            s3_key=s3_key,
            content_type=payload.file_type,
            max_size_bytes=MAX_AVATAR_SIZE_BYTES,
            expires_in=AVATAR_UPLOAD_TTL_SECONDS,
        )
        return AvatarUploadUrlResponse(**presigned)

    async def confirm_avatar(
        self,
        user_id: str,
        payload: AvatarConfirmRequest,
    ) -> AvatarConfirmResponse:
        """Verify the uploaded avatar exists in S3 under the user's prefix and save CDN URL."""
        expected_prefix = f"avatars/{user_id}/"
        s3_key = payload.s3_key.strip()
        # Prevent cross-user key binding (IDOR) and path traversal segments.
        if (
            not s3_key.startswith(expected_prefix)
            or ".." in s3_key
            or "\\" in s3_key
            or len(s3_key) <= len(expected_prefix)
        ):
            raise AvatarKeyNotOwnedException()

        s3_client = get_s3_client()
        meta = await s3_client.head_object(s3_key)
        if meta is None:
            raise AvatarObjectMissingException()
        content_length = int(meta.get("content_length", 0))
        if content_length <= 0 or content_length > MAX_AVATAR_SIZE_BYTES:
            raise AvatarFileSizeInvalidException()
        content_type = str(meta.get("content_type") or "").split(";")[0].strip().lower()
        if content_type not in MIME_TO_EXTENSION:
            raise AvatarFileTypeInvalidException()
        expected_ext = MIME_TO_EXTENSION[content_type]
        allowed_exts = (".jpg", ".jpeg") if expected_ext == "jpg" else (f".{expected_ext}",)
        if not s3_key.lower().endswith(allowed_exts):
            raise AvatarFileTypeInvalidException()

        cdn_url = s3_client.build_cdn_url(s3_key)
        updated = await self.user_repo.update_profile(user_id, avatar_url=cdn_url)
        if not updated:
            raise UserProfileNotFoundException()
        await self.user_repo.session.commit()

        return AvatarConfirmResponse(avatar_url=cdn_url, s3_key=s3_key)

    async def change_password(
        self,
        *,
        user_id: str,
        access_token: str,
        expires_at: int | None,
        payload: ChangePasswordRequest,
    ) -> ChangePasswordResponse:
        """Change password in Cognito and revoke all active sessions for the user."""
        await get_cognito_client().change_password(
            access_token=access_token,
            previous_password=payload.old_password,
            proposed_password=payload.new_password,
        )

        # Password is now updated in Cognito; revoke old sessions best-effort so a transient
        # revocation failure never misleads the caller into thinking the change failed.
        try:
            await get_cognito_client().global_sign_out(access_token=access_token)
        except AppException as exc:
            logger.error(
                "Post-change-password Cognito global sign-out failed for user %s: %s",
                user_id,
                exc,
            )

        if self.redis is not None:
            try:
                await token_blocklist.revoke_all_for_subject(self.redis, user_id)
                await token_blocklist.revoke_access_token(self.redis, access_token, expires_at)
            except (ServiceUnavailableException, RedisError) as exc:
                logger.error(
                    "Post-change-password Redis token revocation failed for user %s: %s",
                    user_id,
                    exc,
                )

        return ChangePasswordResponse()

    async def _reauthenticate_for_deletion(self, *, email: str, password: str) -> None:
        """Verify current password before locking rows or staging irreversible deletion."""
        cognito = get_cognito_client()
        try:
            auth_tokens = await cognito.authenticate(email=email, password=password)
        except InvalidCredentialsException as exc:
            raise IncorrectCurrentPasswordException() from exc
        if isinstance(auth_tokens, dict):
            minted_refresh = auth_tokens.get("refreshToken")
            if isinstance(minted_refresh, str) and minted_refresh:
                with contextlib.suppress(Exception):
                    await cognito.revoke_token(minted_refresh)

    async def delete_account(
        self,
        *,
        user_id: str,
        password: str,
        access_token: str,
        expires_at: int | None,
    ) -> None:
        """Permanently delete Cognito identity, anonymize PII, and record 7-day cooldown.

        Financial ledgers (payment_transactions, usage_ledger) remain intact under the
        anonymized user row for tax/accounting compliance (FR-107).
        """
        # Fail closed if the room repository dependency was not wired; irreversible deletion
        # must never bypass active-session protection.
        if self.room_repo is None:
            raise ServiceUnavailableException("Room state store is temporarily unavailable")

        existing_user = await self.user_repo.get_by_id(user_id)
        if not existing_user:
            raise UserNotFoundException()

        await self._reauthenticate_for_deletion(email=existing_user.email, password=password)

        user = await self.user_repo.get_by_id(
            user_id,
            include_profile=True,
            include_wallet=True,
            for_update=True,
        )
        if not user:
            raise UserNotFoundException()

        if await self.room_repo.has_active_rooms(user_id):
            raise AccountHasActiveRoomsException()

        email_hash = hash_email(user.email)
        now = datetime.now(UTC)
        re_register_allowed_at = now + timedelta(days=RE_REGISTRATION_COOLDOWN_DAYS)

        # Stage and flush PostgreSQL changes BEFORE the irreversible Cognito deletion so any
        # DB error or constraint violation aborts cleanly without touching Cognito.
        # Lock the subscription before anonymize touches the wallet: webhooks lock
        # subscription -> wallet, so the same order here rules out a deadlock.
        stripe_subscription_id = await self._stage_subscription_cancellation(user_id)
        room_ids = await self.room_repo.list_all_room_ids_by_host(user_id)
        await self.room_repo.scrub_and_close_rooms_by_host(user_id, now)
        await self.room_repo.scrub_transcripts_by_room_ids(room_ids)
        # Anonymize before the upsert so an explicit write transaction is active for its savepoint.
        await self.user_repo.anonymize_user_account(user)
        await self.user_repo.upsert_deleted_account_record(
            email_hash=email_hash,
            deleted_at=now,
            re_register_allowed_at=re_register_allowed_at,
        )

        # Cancel recurring Stripe billing BEFORE the irreversible Cognito deletion: once the
        # identity is gone the host can no longer log in to stop the charges themselves.
        if stripe_subscription_id is not None:
            await self._cancel_stripe_subscription(user_id, stripe_subscription_id)

        try:
            await get_cognito_client().delete_user(access_token=access_token)
        except Exception:
            await self.user_repo.session.rollback()
            raise

        try:
            await self.user_repo.session.commit()
        except Exception:
            logger.critical(
                "PostgreSQL commit failed AFTER Cognito delete_user succeeded for user %s; "
                "manual PII anonymization reconciliation required",
                user_id,
            )
            raise

        # Immediately revoke existing JWTs in Redis. If Redis is briefly unreachable after DB
        # commit, get_current_user still rejects the DELETED account on PostgreSQL.
        if self.redis is not None:
            try:
                await token_blocklist.revoke_all_for_subject(self.redis, user_id)
                await token_blocklist.revoke_access_token(self.redis, access_token, expires_at)
            except ServiceUnavailableException as exc:
                logger.error(
                    "Failed to revoke tokens in Redis after deleting user %s: %s",
                    user_id,
                    exc,
                )

        # Best-effort cleanup of uploaded avatars, room transcripts/TTS in S3, and Redis room state.
        await self._cleanup_deleted_user_artifacts(user_id, room_ids)

    async def _cleanup_deleted_user_artifacts(self, user_id: str, room_ids: list[str]) -> None:
        """Best-effort removal of S3 media/transcripts and Redis room buffers after deletion."""
        s3_client = get_s3_client()
        prefixes = [f"avatars/{user_id}/"]
        for room_id in room_ids:
            prefixes.append(f"transcripts/{room_id}/")
            prefixes.append(f"tts/{room_id}/")
        for prefix in prefixes:
            try:
                await s3_client.delete_prefix(prefix)
            except Exception as exc:
                logger.warning(
                    "Failed to delete S3 prefix %s for deleted user %s: %s",
                    prefix,
                    user_id,
                    exc,
                )

        if self.redis is not None:
            # Group multi-key DEL calls by hash-tag slot so Cluster Mode (Valkey Serverless)
            # never raises CROSSSLOT across different rooms or user-level keys.
            key_batches: list[tuple[str, ...]] = [
                (f"host:{user_id}:entitlements",),
                (
                    f"wallet:{{{user_id}}}:credits",
                    f"wallet:{{{user_id}}}:seed_floor",
                    f"wallet:{{{user_id}}}:active_rooms",
                    *(
                        key
                        for room_id in room_ids
                        for key in (
                            f"wallet:{{{user_id}}}:journal:{room_id}",
                            f"wallet:{{{user_id}}}:journal_inflight:{room_id}",
                            f"wallet:{{{user_id}}}:journal_seq:{room_id}",
                        )
                    ),
                ),
                *(
                    (
                        f"room:{{{room_id}}}:transcript_log",
                        f"room:{{{room_id}}}:live_transcripts",
                        f"room:{{{room_id}}}:state",
                        f"room:{{{room_id}}}:active_target_langs",
                        f"room:{{{room_id}}}:ingest_state",
                        f"room:{{{room_id}}}:audio_buffer",
                        f"room:{{{room_id}}}:listeners",
                        f"room:{{{room_id}}}:listener_meta",
                        f"room:{{{room_id}}}:tts_count",
                        f"room:{{{room_id}}}:lang_count",
                        f"room:{{{room_id}}}:ingest_owner",
                        f"room:{{{room_id}}}:backfill_gaps",
                        f"room:{{{room_id}}}:meta",
                        f"room:{{{room_id}}}:ingest_online",
                    )
                    for room_id in room_ids
                ),
            ]
            try:
                for batch in key_batches:
                    await self.redis.delete(*batch)
            except RedisError as exc:
                logger.warning(
                    "Failed to delete Redis keys for deleted user %s: %s",
                    user_id,
                    exc,
                )

    async def _stage_subscription_cancellation(self, user_id: str) -> str | None:
        """Mark the host's subscription CANCELLED; return the Stripe id that must be cancelled.

        The Stripe id is kept on the row so late webhooks for it can still be matched to a
        deleted host and ignored instead of crediting (or re-activating) an anonymized account.
        """
        subscription = await self.plan_repo.get_subscription_by_host_id(
            user_id, include_plan=False, for_update=True
        )
        if subscription is None or subscription.status == "CANCELLED":
            return None

        stripe_subscription_id = (
            subscription.external_subscription_id
            if subscription.payment_provider == "STRIPE"
            else None
        )
        await self.plan_repo.mark_subscription_cancelled(subscription)
        return stripe_subscription_id or None

    async def _cancel_stripe_subscription(self, user_id: str, subscription_id: str) -> None:
        """Cancel the Stripe subscription now, failing closed so deletion never orphans billing."""
        try:
            await self.stripe_client.cancel_subscription(subscription_id)
        except StripeResourceMissingError:
            # Already gone on Stripe (cancelled in the Dashboard or another account): nothing
            # left to charge, so deletion can proceed.
            logger.info(
                "Stripe subscription %s for user %s no longer exists; treating as cancelled",
                subscription_id,
                user_id,
            )
        except AppException as exc:
            await self.user_repo.session.rollback()
            logger.error(
                "Aborting deletion of user %s: Stripe subscription %s cancel failed: %s",
                user_id,
                subscription_id,
                exc,
            )
            raise AccountDeletionSubscriptionCancelFailedException() from exc
