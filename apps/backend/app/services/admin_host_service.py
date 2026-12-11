"""Business logic for System Admin Host 360°, Wallets, B2B Subscriptions & Room Rescue (FR-605)."""

from __future__ import annotations

import logging
import uuid
from datetime import UTC, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import TYPE_CHECKING

import redis.asyncio as aioredis

from app.core.exceptions import (
    AdminInvalidStatusTransitionException,
    AdminSelfActionForbiddenException,
    AdminTranscriptNotFailedException,
    PlanNotFoundException,
    ShareLinkNotFoundException,
    TranscriptNotFoundException,
    UserNotFoundException,
    WalletNotFoundException,
)
from app.integrations.cognito import get_cognito_client
from app.models.plan import CreditLedger, Subscription
from app.models.user import User
from app.repositories.admin_host_repository import AdminHostRepository
from app.repositories.plan_repository import PlanRepository
from app.repositories.room_repository import RoomRepository
from app.repositories.wallet_repository import WalletRepository
from app.schemas.requests.admin_hosts import (
    AdminHostStatusRequest,
    AdminHostSubscriptionRequest,
    AdminWalletAdjustRequest,
)
from app.schemas.requests.room import RoomStateActionRequest
from app.schemas.responses.admin_hosts import (
    AdminHostDetailResponse,
    AdminHostListItem,
    AdminHostListResponse,
    AdminHostProfileSummary,
    AdminHostRoomItem,
    AdminHostShareLinkItem,
    AdminHostStatusResponse,
    AdminHostSubscriptionResponse,
    AdminHostSubscriptionSummary,
    AdminHostTransactionItem,
    AdminHostWalletSummary,
    AdminPromoGrantItem,
    AdminRetryExportResponse,
    AdminRevokeShareLinkResponse,
    AdminWalletAdjustResponse,
)
from app.services import token_blocklist
from app.services.admin_audit_service import AdminAuditService
from app.services.entitlement_guard import EntitlementGuard
from app.services.wallet_service import WalletService
from app.utils.credits import TWO_DP, ZERO_CREDITS, ledger_bucket_breakdown

if TYPE_CHECKING:
    from app.services.room_service import RoomService

logger = logging.getLogger(__name__)


class AdminHostService:
    """System Admin operations for Host 360°, status, B2B subscriptions, wallets & room rescue."""

    def __init__(
        self,
        *,
        host_repo: AdminHostRepository,
        plan_repo: PlanRepository,
        wallet_repo: WalletRepository,
        room_repo: RoomRepository,
        wallet_service: WalletService,
        entitlement_guard: EntitlementGuard,
        room_service: RoomService,
        audit_service: AdminAuditService,
        redis_client: aioredis.Redis,
    ) -> None:
        self._host_repo = host_repo
        self._plan_repo = plan_repo
        self._wallet_repo = wallet_repo
        self._room_repo = room_repo
        self._wallet_service = wallet_service
        self._entitlement_guard = entitlement_guard
        self._room_service = room_service
        self._audit = audit_service
        self._redis = redis_client

    async def list_hosts(
        self,
        *,
        search: str | None = None,
        plan_code: str | None = None,
        status: str | None = None,
        page: int = 1,
        page_size: int = 20,
    ) -> AdminHostListResponse:
        """Return paginated host accounts matching filters."""
        skip = (page - 1) * page_size
        users, total = await self._host_repo.list_hosts(
            search=search,
            plan_code=plan_code,
            status=status,
            skip=skip,
            limit=page_size,
        )
        items = [
            AdminHostListItem(
                id=user.id,
                email=user.email,
                full_name=user.profile.full_name if user.profile else "",
                role=user.role,
                status=user.status,
                plan_code=(
                    user.subscription.plan.code
                    if user.subscription and user.subscription.plan
                    else None
                ),
                total_credits=float(user.wallet.total_credits) if user.wallet else 0.0,
                created_at=user.created_at,
            )
            for user in users
        ]
        return AdminHostListResponse(items=items, total=total, page=page, page_size=page_size)

    async def get_host_360(self, host_id: str) -> AdminHostDetailResponse:
        """Return 360° profile, subscription, 3-bucket wallet, transactions, and rooms."""
        user = await self._host_repo.get_host_360(host_id)
        if user is None:
            raise UserNotFoundException("Host account not found.")

        promo_grants = await self._host_repo.list_host_promo_grants(host_id)
        transactions = await self._host_repo.list_host_recent_transactions(host_id)
        rooms = await self._host_repo.list_host_recent_rooms_with_details(host_id)

        return AdminHostDetailResponse(
            id=user.id,
            email=user.email,
            role=user.role,
            status=user.status,
            created_at=user.created_at,
            profile=self._map_profile(user),
            subscription=self._map_subscription(user),
            wallet=self._map_wallet(user),
            promo_grants=[
                AdminPromoGrantItem(
                    id=str(g.id),
                    initial_credits=float(g.initial_credits),
                    remaining_credits=float(g.remaining_credits),
                    expires_at=g.expires_at,
                    source_reference=g.source_reference,
                    created_at=g.created_at,
                )
                for g in promo_grants
            ],
            recent_transactions=[
                AdminHostTransactionItem(
                    id=str(tx.id),
                    transaction_id=tx.transaction_id,
                    type=tx.type,
                    provider=tx.provider,
                    amount=float(tx.amount),
                    credits_granted=float(tx.credits_granted),
                    bonus_credits=float(tx.bonus_credits),
                    status=tx.status,
                    created_at=tx.created_at,
                )
                for tx in transactions
            ],
            recent_rooms=[self._map_room(room) for room in rooms],
        )

    async def update_host_status(
        self,
        *,
        admin: User,
        host_id: str,
        payload: AdminHostStatusRequest,
        ip_address: str | None,
    ) -> AdminHostStatusResponse:
        """Suspend or activate a host account; on SUSPEND revoke tokens & end active rooms."""
        if admin.id == host_id:
            raise AdminSelfActionForbiddenException()

        user = await self._host_repo.get_host_360(host_id)
        if user is None:
            raise UserNotFoundException("Host account not found.")
        if user.status == "DELETED":
            raise AdminInvalidStatusTransitionException(
                "Deleted accounts cannot change status via admin status update."
            )

        before_state = {"status": user.status}
        user.status = payload.status
        await self._audit.record(
            admin_id=admin.id,
            action="HOST_STATUS_UPDATE",
            target_type="USER",
            target_id=host_id,
            reason=payload.reason,
            before_state=before_state,
            after_state={"status": payload.status},
            ip_address=ip_address,
        )
        await self._host_repo.session.commit()

        ended_room_ids: list[str] = []
        if payload.status == "SUSPENDED":
            await self._revoke_suspended_sessions(user)
            ended_room_ids = await self._end_open_rooms_for_suspended_host(user)

        return AdminHostStatusResponse(
            host_id=host_id,
            status=user.status,
            ended_room_ids=ended_room_ids,
        )

    async def assign_subscription(
        self,
        *,
        admin: User,
        host_id: str,
        payload: AdminHostSubscriptionRequest,
        ip_address: str | None,
    ) -> AdminHostSubscriptionResponse:
        """Assign or extend a manual B2B subscription and optionally grant monthly credits."""
        user = await self._host_repo.get_host_360(host_id)
        if user is None:
            raise UserNotFoundException("Host account not found.")
        if user.status == "DELETED":
            raise AdminInvalidStatusTransitionException(
                "Deleted accounts cannot be assigned a subscription."
            )

        plan = await self._plan_repo.get_plan_by_code(payload.plan_code.strip().upper())
        if plan is None:
            raise PlanNotFoundException(f"Plan '{payload.plan_code}' not found.")

        now = datetime.now(UTC)
        period_end = now + timedelta(days=payload.duration_days)
        existing_sub = await self._plan_repo.get_subscription_by_host_id(host_id, for_update=True)
        before_state = self._snapshot_subscription(existing_sub)

        if existing_sub is None:
            sub = Subscription(
                host_id=host_id,
                plan_id=plan.id,
                status="ACTIVE",
                payment_provider="MANUAL_B2B",
                current_period_start=now,
                current_period_end=period_end,
            )
            await self._plan_repo.create_subscription(sub)
        else:
            existing_sub.plan_id = plan.id
            existing_sub.status = "ACTIVE"
            existing_sub.payment_provider = "MANUAL_B2B"
            existing_sub.external_subscription_id = None
            existing_sub.current_period_start = now
            existing_sub.current_period_end = period_end
            existing_sub.past_due_since = None
            existing_sub.cancel_at_period_end = False
            existing_sub.scheduled_plan_id = None

        credits_granted = ZERO_CREDITS
        wallet = None
        if payload.grant_monthly_credits and Decimal(plan.monthly_credits) > ZERO_CREDITS:
            credits_granted = Decimal(plan.monthly_credits).quantize(TWO_DP)
            wallet = await self._wallet_service.grant_bucket_credits(
                host_id=host_id,
                bucket="PLAN",
                amount=credits_granted,
                event_type="ADMIN_ADJUSTMENT",
                reference_id=f"b2b-plan:{plan.code}:{int(now.timestamp())}",
                description=f"Admin B2B plan grant ({plan.code}): {payload.reason[:120]}",
                expires_at=period_end,
            )

        await self._audit.record(
            admin_id=admin.id,
            action="HOST_SUBSCRIPTION_ASSIGN",
            target_type="SUBSCRIPTION",
            target_id=host_id,
            reason=payload.reason,
            before_state=before_state,
            after_state={
                "planCode": plan.code,
                "status": "ACTIVE",
                "paymentProvider": "MANUAL_B2B",
                "durationDays": payload.duration_days,
                "creditsGranted": str(credits_granted),
            },
            ip_address=ip_address,
        )
        await self._host_repo.session.commit()

        await self._entitlement_guard.invalidate(host_id)
        if wallet is not None and credits_granted > ZERO_CREDITS:
            await self._wallet_service.apply_bucket_deltas_to_redis(wallet, plan=credits_granted)

        return AdminHostSubscriptionResponse(
            host_id=host_id,
            plan_code=plan.code,
            status="ACTIVE",
            payment_provider="MANUAL_B2B",
            current_period_start=now,
            current_period_end=period_end,
            credits_granted=float(credits_granted),
        )

    async def adjust_wallet(
        self,
        *,
        admin: User,
        host_id: str,
        payload: AdminWalletAdjustRequest,
        ip_address: str | None,
    ) -> AdminWalletAdjustResponse:
        """Credit or debit one wallet bucket (PROMO, PLAN, TOPUP) and sync Redis post-commit."""
        user = await self._host_repo.get_host_360(host_id)
        if user is None:
            raise UserNotFoundException("Host account not found.")
        if user.status == "DELETED":
            raise AdminInvalidStatusTransitionException(
                "Deleted accounts cannot receive manual wallet adjustments."
            )

        existing_wallet = await self._wallet_repo.get_by_host_id(host_id, for_update=True)
        if existing_wallet is None:
            raise WalletNotFoundException("Host wallet not found.")

        before_state = {
            "promoCredits": str(existing_wallet.promo_credits),
            "planCredits": str(existing_wallet.plan_credits),
            "topupCredits": str(existing_wallet.topup_credits),
        }

        now = datetime.now(UTC)
        delta = payload.credits_delta.quantize(TWO_DP, rounding=ROUND_HALF_UP)
        reference_id = f"admin-adjust:{admin.id}:{int(now.timestamp() * 1000)}"

        if delta > ZERO_CREDITS:
            expires_at = self._compute_grant_expiry(payload, now)
            wallet = await self._wallet_repo.credit_bucket_atomic(
                host_id=host_id,
                bucket=payload.bucket,
                amount=delta,
                expires_at=expires_at,
                source_reference=reference_id if payload.bucket == "PROMO" else None,
            )
            bucket_delta = {payload.bucket.lower(): delta}
            ledger = await self._plan_repo.record_credit_ledger(
                CreditLedger(
                    host_id=host_id,
                    event_type="ADMIN_ADJUSTMENT",
                    reference_id=reference_id,
                    description=(
                        f"Admin adjust (+{delta} {payload.bucket}): {payload.reason[:120]}"
                    ),
                    credits_delta=delta,
                    bucket_breakdown=ledger_bucket_breakdown(**bucket_delta),
                    balance_after=wallet.total_credits,
                )
            )
            ledger_id = str(ledger.id)
        else:
            abs_amount = abs(delta)
            wallet = await self._wallet_repo.debit_bucket_atomic(
                host_id=host_id,
                bucket=payload.bucket,
                amount=abs_amount,
            )
            bucket_delta = {payload.bucket.lower(): -abs_amount}
            ledger = await self._plan_repo.record_credit_ledger(
                CreditLedger(
                    host_id=host_id,
                    event_type="ADMIN_ADJUSTMENT",
                    reference_id=reference_id,
                    description=(
                        f"Admin adjust (-{abs_amount} {payload.bucket}): {payload.reason[:120]}"
                    ),
                    credits_delta=delta,
                    bucket_breakdown=ledger_bucket_breakdown(**bucket_delta),
                    balance_after=wallet.total_credits,
                )
            )
            ledger_id = str(ledger.id)

        await self._audit.record(
            admin_id=admin.id,
            action="WALLET_ADJUST",
            target_type="WALLET",
            target_id=host_id,
            reason=payload.reason,
            before_state=before_state,
            after_state={
                "bucket": payload.bucket,
                "creditsDelta": str(delta),
                "promoCredits": str(wallet.promo_credits),
                "planCredits": str(wallet.plan_credits),
                "topupCredits": str(wallet.topup_credits),
            },
            ip_address=ip_address,
        )
        await self._host_repo.session.commit()

        redis_deltas = {payload.bucket.lower(): delta}
        await self._wallet_service.apply_bucket_deltas_to_redis(wallet, **redis_deltas)

        return AdminWalletAdjustResponse(
            host_id=host_id,
            bucket=payload.bucket,
            credits_delta=float(delta),
            promo_credits=float(wallet.promo_credits),
            plan_credits=float(wallet.plan_credits),
            topup_credits=float(wallet.topup_credits),
            total_credits=float(wallet.total_credits),
            ledger_id=ledger_id,
        )

    async def retry_room_export(
        self,
        *,
        admin: User,
        room_id: str,
        reason: str,
        ip_address: str | None,
    ) -> AdminRetryExportResponse:
        """Reset a FAILED RoomTranscript export outbox row back to PENDING."""
        transcript = await self._room_repo.lock_transcript_for_update(room_id)
        if transcript is None:
            raise TranscriptNotFoundException("Transcript record not found for room.")
        if transcript.export_status != "FAILED":
            raise AdminTranscriptNotFailedException()

        before_state = {
            "exportStatus": transcript.export_status,
            "exportAttempts": transcript.export_attempts,
            "exportError": transcript.export_error,
        }
        transcript.export_status = "PENDING"
        transcript.export_attempts = 0
        transcript.next_retry_at = None
        transcript.export_error = None

        await self._audit.record(
            admin_id=admin.id,
            action="ROOM_RETRY_EXPORT",
            target_type="ROOM",
            target_id=room_id,
            reason=reason,
            before_state=before_state,
            after_state={"exportStatus": "PENDING", "exportAttempts": 0},
            ip_address=ip_address,
        )
        await self._host_repo.session.commit()

        return AdminRetryExportResponse(room_id=room_id, export_status="PENDING")

    async def revoke_share_link(
        self,
        *,
        admin: User,
        link_id: str,
        reason: str,
        ip_address: str | None,
    ) -> AdminRevokeShareLinkResponse:
        """Emergency revoke a transcript share link (`FR-409`) from Host 360°."""
        try:
            parsed_id = uuid.UUID(link_id)
        except ValueError as exc:
            raise ShareLinkNotFoundException() from exc

        link = await self._host_repo.get_share_link_by_id(parsed_id)
        if link is None:
            raise ShareLinkNotFoundException()

        now = datetime.now(UTC)
        before_revoked = link.revoked_at.isoformat() if link.revoked_at else None
        if link.revoked_at is None:
            link.revoked_at = now

        await self._audit.record(
            admin_id=admin.id,
            action="SHARE_LINK_REVOKE",
            target_type="SHARE_LINK",
            target_id=str(link.id),
            reason=reason,
            before_state={"revokedAt": before_revoked},
            after_state={"revokedAt": link.revoked_at.isoformat()},
            ip_address=ip_address,
        )
        await self._host_repo.session.commit()

        return AdminRevokeShareLinkResponse(
            link_id=str(link.id),
            room_id=link.room_id,
            revoked_at=link.revoked_at,
        )

    @staticmethod
    def _compute_grant_expiry(
        payload: AdminWalletAdjustRequest,
        now: datetime,
    ) -> datetime | None:
        if payload.bucket == "PROMO":
            return now + timedelta(days=payload.expires_days or 30)
        if payload.bucket == "PLAN" and payload.expires_days is not None:
            return now + timedelta(days=payload.expires_days)
        return None

    @staticmethod
    def _snapshot_subscription(sub: Subscription | None) -> dict[str, str | None] | None:
        if sub is None:
            return None
        return {
            "planCode": sub.plan.code if sub.plan else None,
            "status": sub.status,
            "paymentProvider": sub.payment_provider,
        }

    async def _revoke_suspended_sessions(self, user: User) -> None:
        try:
            await get_cognito_client().admin_global_sign_out(user.email)
        except Exception as exc:  # noqa: BLE001 - best-effort external sign-out after DB commit
            logger.warning("Failed Cognito global sign-out for suspended host %s: %s", user.id, exc)
        await token_blocklist.revoke_all_for_subject(self._redis, subject=user.id)

    async def _end_open_rooms_for_suspended_host(self, user: User) -> list[str]:
        open_rooms = await self._host_repo.list_host_open_rooms(user.id)
        ended_ids: list[str] = []
        for room in open_rooms:
            try:
                await self._room_service.transition_state(
                    user,
                    room.id,
                    RoomStateActionRequest(action="END_ROOM"),
                    reason="ADMIN_SUSPENDED",
                )
                ended_ids.append(room.id)
            except Exception as exc:  # noqa: BLE001
                await self._host_repo.session.rollback()
                logger.warning(
                    "Failed to end room %s on host %s suspend: %s",
                    room.id,
                    user.id,
                    exc,
                )
        return ended_ids

    @staticmethod
    def _map_profile(user: User) -> AdminHostProfileSummary | None:
        if user.profile is None:
            return None
        p = user.profile
        return AdminHostProfileSummary(
            full_name=p.full_name,
            phone_number=p.phone_number,
            timezone=p.timezone,
            company_name=p.company_name,
            tax_code=p.tax_code,
            company_address=p.company_address,
            stripe_customer_id=p.stripe_customer_id,
        )

    @staticmethod
    def _map_subscription(user: User) -> AdminHostSubscriptionSummary | None:
        sub = user.subscription
        if sub is None or sub.plan is None:
            return None
        return AdminHostSubscriptionSummary(
            plan_code=sub.plan.code,
            plan_name=sub.plan.name,
            status=sub.status,
            payment_provider=sub.payment_provider,
            current_period_start=sub.current_period_start,
            current_period_end=sub.current_period_end,
            cancel_at_period_end=sub.cancel_at_period_end,
        )

    @staticmethod
    def _map_wallet(user: User) -> AdminHostWalletSummary | None:
        w = user.wallet
        if w is None:
            return None
        return AdminHostWalletSummary(
            promo_credits=float(w.promo_credits),
            promo_expires_at=w.promo_expires_at,
            plan_credits=float(w.plan_credits),
            plan_credits_expires_at=w.plan_credits_expires_at,
            topup_credits=float(w.topup_credits),
            total_credits=float(w.total_credits),
            auto_degrade_tts=w.auto_degrade_tts,
            auto_topup_enabled=w.auto_topup_enabled,
        )

    @staticmethod
    def _map_room(room: object) -> AdminHostRoomItem:
        from app.models.room import Room

        assert isinstance(room, Room)
        latest_transcript = room.transcripts[0] if room.transcripts else None
        return AdminHostRoomItem(
            id=room.id,
            room_code=room.room_code,
            title=room.title,
            mode=room.mode,
            status=room.status,
            total_credits_used=float(room.total_credits_used),
            total_duration_sec=room.total_duration_sec,
            export_status=latest_transcript.export_status if latest_transcript else None,
            export_error=latest_transcript.export_error if latest_transcript else None,
            created_at=room.created_at,
            share_links=[
                AdminHostShareLinkItem(
                    id=str(link.id),
                    token_hint=link.token_hint,
                    expires_at=link.expires_at,
                    revoked_at=link.revoked_at,
                    access_count=link.access_count,
                )
                for link in room.share_links
            ],
        )
