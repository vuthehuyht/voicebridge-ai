"""Executive Dashboard aggregation service (ADM-01 / FR-604)."""

from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Literal

import redis.asyncio as aioredis

from app.core.exceptions import InvalidAdminDateRangeException
from app.models.wallet import PaymentTransaction
from app.repositories.admin_repository import AdminRepository
from app.repositories.room_repository import RoomRepository
from app.schemas.responses.admin import (
    AdminCogsOverviewResponse,
    AdminCreditOverviewResponse,
    AdminMarginOverviewResponse,
    AdminOperationsOverviewResponse,
    AdminOverviewResponse,
    AdminRevenueByProviderResponse,
    AdminRevenueOverviewResponse,
)
from app.services.listener_presence import (
    LISTENER_PRESENCE_TTL_SECONDS,
    count_online_listeners,
)
from app.utils.credits import HUNDRED, TWO_DP, ZERO_CREDITS
from app.utils.time import ensure_utc

logger = logging.getLogger(__name__)

GROSS_MARGIN_WARNING_THRESHOLD_PCT = Decimal("55.00")
MAX_CUSTOM_RANGE_DAYS = 366
_COGS_SIX_DP = Decimal("0.000001")
_USAGE_CREDIT_EVENT_TYPES = frozenset({"ROOM_USAGE", "AI_SUMMARY"})

AdminPeriod = Literal["day", "week", "month", "custom"]


def resolve_period_window(
    period: AdminPeriod,
    start_date: datetime | None,
    end_date: datetime | None,
    *,
    now: datetime | None = None,
) -> tuple[datetime, datetime]:
    """Resolve `[start, end)` UTC reporting bounds for `day`/`week`/`month`/`custom`."""
    current = ensure_utc(now) if now is not None else datetime.now(UTC)
    if period == "day":
        return current - timedelta(days=1), current
    if period == "week":
        return current - timedelta(days=7), current
    if period == "month":
        return current - timedelta(days=30), current

    if start_date is None or end_date is None:
        raise InvalidAdminDateRangeException(
            "Both startDate and endDate are required when period is 'custom'."
        )
    start_utc = ensure_utc(start_date)
    end_utc = ensure_utc(end_date)
    if start_utc >= end_utc:
        raise InvalidAdminDateRangeException("startDate must be strictly earlier than endDate.")
    if end_utc - start_utc > timedelta(days=MAX_CUSTOM_RANGE_DAYS):
        raise InvalidAdminDateRangeException(
            f"Custom date range cannot exceed {MAX_CUSTOM_RANGE_DAYS} days."
        )
    return start_utc, end_utc


def _parse_amount_usd(tx: PaymentTransaction) -> Decimal:
    raw = (tx.metadata_json or {}).get("amountUsd")
    if raw is None:
        logger.warning("Missing metadata_json.amountUsd for transaction %s", tx.transaction_id)
        return ZERO_CREDITS
    try:
        parsed = Decimal(str(raw))
    except (InvalidOperation, ValueError):
        logger.warning(
            "Invalid metadata_json.amountUsd=%r for transaction %s",
            raw,
            tx.transaction_id,
        )
        return ZERO_CREDITS
    if not parsed.is_finite():
        logger.warning(
            "Non-finite metadata_json.amountUsd=%r for transaction %s",
            raw,
            tx.transaction_id,
        )
        return ZERO_CREDITS
    return parsed


def _round_usd(value: Decimal) -> float:
    return float(value.quantize(TWO_DP, rounding=ROUND_HALF_UP))


def _round_cogs(value: Decimal) -> float:
    return float(value.quantize(_COGS_SIX_DP, rounding=ROUND_HALF_UP))


def _compute_revenue(
    transactions: list[PaymentTransaction],
) -> tuple[AdminRevenueOverviewResponse, Decimal]:
    sub_usd = ZERO_CREDITS
    topup_usd = ZERO_CREDITS
    refund_usd = ZERO_CREDITS
    stripe_usd = ZERO_CREDITS
    vietqr_usd = ZERO_CREDITS

    for tx in transactions:
        amount_usd = abs(_parse_amount_usd(tx))
        signed_amount = -amount_usd if tx.type == "REFUND" else amount_usd
        if tx.type == "SUBSCRIPTION":
            sub_usd += amount_usd
        elif tx.type in ("TOP_UP", "AUTO_TOP_UP"):
            topup_usd += amount_usd
        elif tx.type == "REFUND":
            refund_usd += amount_usd

        provider = (tx.provider or "").upper()
        if provider == "STRIPE":
            stripe_usd += signed_amount
        elif provider == "VIETQR":
            vietqr_usd += signed_amount

    total_usd = sub_usd + topup_usd - refund_usd
    response = AdminRevenueOverviewResponse(
        total_usd=_round_usd(total_usd),
        subscription_usd=_round_usd(sub_usd),
        topup_usd=_round_usd(topup_usd),
        refund_usd=_round_usd(refund_usd),
        by_provider=AdminRevenueByProviderResponse(
            stripe_usd=_round_usd(stripe_usd),
            vietqr_usd=_round_usd(vietqr_usd),
        ),
        transaction_count=len(transactions),
    )
    return response, total_usd


def _compute_credits(rows: list[tuple[str, bool, Decimal]]) -> AdminCreditOverviewResponse:
    granted = ZERO_CREDITS
    consumed = ZERO_CREDITS
    expired = ZERO_CREDITS
    net_delta = ZERO_CREDITS

    for event_type, _is_positive, total in rows:
        net_delta += total
        if event_type == "CREDIT_EXPIRED":
            expired += abs(total)
        elif event_type in _USAGE_CREDIT_EVENT_TYPES:
            consumed += abs(total)
        else:
            # Includes positive grants and negative clawbacks (REFUND / negative ADMIN_ADJUSTMENT)
            # so `granted - consumed - expired == net_delta` holds accurately.
            granted += total

    return AdminCreditOverviewResponse(
        granted=_round_usd(granted),
        consumed=_round_usd(consumed),
        expired=_round_usd(expired),
        net_delta=_round_usd(net_delta),
    )


def _compute_margin(revenue_usd: Decimal, cogs_usd: Decimal) -> AdminMarginOverviewResponse:
    gross_profit = revenue_usd - cogs_usd
    if revenue_usd > ZERO_CREDITS:
        margin_pct_dec = ((gross_profit / revenue_usd) * HUNDRED).quantize(
            TWO_DP, rounding=ROUND_HALF_UP
        )
        margin_pct: float | None = float(margin_pct_dec)
        is_low_alert = margin_pct_dec < GROSS_MARGIN_WARNING_THRESHOLD_PCT
    else:
        margin_pct = None
        is_low_alert = cogs_usd > ZERO_CREDITS

    return AdminMarginOverviewResponse(
        gross_profit_usd=_round_usd(gross_profit),
        gross_margin_pct=margin_pct,
        warning_threshold_pct=float(GROSS_MARGIN_WARNING_THRESHOLD_PCT),
        is_low_margin_alert=is_low_alert,
    )


class AdminStatsService:
    """Computes platform revenue, credit breakage, AI COGS, gross margin, and live ops KPIs."""

    def __init__(
        self,
        admin_repo: AdminRepository,
        room_repo: RoomRepository,
        redis_client: aioredis.Redis,
    ) -> None:
        self._admin_repo = admin_repo
        self._room_repo = room_repo
        self._redis = redis_client

    async def get_overview(
        self,
        *,
        period: AdminPeriod = "month",
        start_date: datetime | None = None,
        end_date: datetime | None = None,
        now: datetime | None = None,
    ) -> AdminOverviewResponse:
        """Aggregate executive KPIs for the requested reporting window."""
        current = ensure_utc(now) if now is not None else datetime.now(UTC)
        start, end = resolve_period_window(period, start_date, end_date, now=current)

        transactions = await self._admin_repo.list_succeeded_payment_transactions(start, end)
        revenue_resp, revenue_usd = _compute_revenue(transactions)

        credit_rows = await self._admin_repo.aggregate_credit_ledger(start, end)
        credits_resp = _compute_credits(credit_rows)

        usage_cogs = await self._admin_repo.aggregate_usage_cogs(start, end)
        summary_cogs = await self._admin_repo.sum_summary_cogs(start, end)
        total_cogs_usd = (
            usage_cogs["stt"]
            + usage_cogs["mt"]
            + usage_cogs["tts"]
            + usage_cogs["fanout"]
            + summary_cogs
        )
        cogs_resp = AdminCogsOverviewResponse(
            stt_usd=_round_cogs(usage_cogs["stt"]),
            mt_usd=_round_cogs(usage_cogs["mt"]),
            tts_usd=_round_cogs(usage_cogs["tts"]),
            fanout_usd=_round_cogs(usage_cogs["fanout"]),
            summary_usd=_round_cogs(summary_cogs),
            total_usd=_round_cogs(total_cogs_usd),
        )

        margin_resp = _compute_margin(revenue_usd, total_cogs_usd)

        active_rooms = await self._room_repo.list_active_room_hosts()
        room_ids = [str(room_id) for room_id, _host_id in active_rooms]
        total_listeners = await count_online_listeners(
            self._redis,
            room_ids,
            cutoff=current.timestamp() - LISTENER_PRESENCE_TTL_SECONDS,
        )
        dau = await self._admin_repo.count_active_hosts_since(
            current - timedelta(days=1), current
        )
        mau = await self._admin_repo.count_active_hosts_since(
            current - timedelta(days=30), current
        )
        total_active_hosts = await self._admin_repo.count_total_active_hosts()

        return AdminOverviewResponse(
            period=period,
            start_date=start,
            end_date=end,
            revenue=revenue_resp,
            credits=credits_resp,
            cogs=cogs_resp,
            margin=margin_resp,
            operations=AdminOperationsOverviewResponse(
                active_rooms_count=len(room_ids),
                total_listeners_online=total_listeners,
                dau=dau,
                mau=mau,
                total_active_hosts=total_active_hosts,
            ),
        )
