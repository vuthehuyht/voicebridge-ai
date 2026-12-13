"""Wallet, Billing History, Promo Redemption, Stripe Top-up, and Auto Top-up REST API."""

from __future__ import annotations

import re
from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Response, status

from app.api.deps import (
    get_current_user,
    get_payment_service,
    get_receipt_service,
    get_user_repository,
    get_vietqr_payment_service,
    get_wallet_service,
)
from app.models.user import User
from app.repositories.user_repository import UserRepository
from app.schemas.requests.wallet import (
    ConfirmPaymentMethodRequest,
    PromoPreviewRequest,
    PromoRedeemRequest,
    UpdateAutoTopupRequest,
    UpdateWalletSettingsRequest,
    WalletTopupRequest,
)
from app.schemas.responses.wallet import (
    CancelCheckoutResponse,
    CheckoutSessionResponse,
    PaymentMethodItem,
    PaymentMethodListResponse,
    PromoPreviewResponse,
    PromoRedeemResponse,
    SessionBreakdownResponse,
    SetupIntentResponse,
    TopupHistoryResponse,
    UsageHistoryResponse,
    WalletDetailResponse,
    WalletTransactionStatusResponse,
)
from app.services.payment_service import PaymentService
from app.services.receipt_service import ReceiptService
from app.services.vietqr_payment_service import VietQRPaymentService
from app.services.wallet_service import WalletService

router = APIRouter(prefix="/wallets", tags=["wallets"])


@router.get(
    "/me",
    response_model=WalletDetailResponse,
    status_code=status.HTTP_200_OK,
    summary="Get authenticated host's 3-bucket credit wallet",
)
async def get_my_wallet(
    current_user: Annotated[User, Depends(get_current_user)],
    wallet_service: Annotated[WalletService, Depends(get_wallet_service)],
) -> WalletDetailResponse:
    """Return Promo, Plan, and Top-up credit balances synced with active live sessions."""
    return await wallet_service.get_wallet_detail(current_user.id)


@router.patch(
    "/me/settings",
    response_model=WalletDetailResponse,
    status_code=status.HTTP_200_OK,
    summary="Update wallet cost-protection settings (autoDegradeTts)",
)
async def update_my_wallet_settings(
    payload: UpdateWalletSettingsRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    wallet_service: Annotated[WalletService, Depends(get_wallet_service)],
) -> WalletDetailResponse:
    """Toggle automatic TTS downgrade when balance drops below 1 minute (PRO+ plan)."""
    return await wallet_service.update_settings(
        current_user.id,
        auto_degrade_tts=payload.auto_degrade_tts,
    )


@router.post(
    "/promo-redeem",
    response_model=PromoRedeemResponse,
    status_code=status.HTTP_200_OK,
    summary="Redeem a promotional credit code into the PROMO bucket",
)
async def redeem_promo_code(
    payload: PromoRedeemRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    wallet_service: Annotated[WalletService, Depends(get_wallet_service)],
) -> PromoRedeemResponse:
    """Atomically claim a promo code once per user and credit the PROMO bucket."""
    return await wallet_service.redeem_promo_endpoint(current_user.id, payload.code)


@router.get(
    "/me/topup-history",
    response_model=TopupHistoryResponse,
    status_code=status.HTTP_200_OK,
    summary="List paginated Top-up, Subscription, and Promo credit transactions",
)
async def list_topup_history(
    current_user: Annotated[User, Depends(get_current_user)],
    wallet_service: Annotated[WalletService, Depends(get_wallet_service)],
    tx_type: Annotated[str | None, Query(alias="type")] = None,
    provider: Annotated[str | None, Query()] = None,
    tx_status: Annotated[str | None, Query(alias="status")] = None,
    start_date: Annotated[datetime | None, Query(alias="startDate")] = None,
    end_date: Annotated[datetime | None, Query(alias="endDate")] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
) -> TopupHistoryResponse:
    """Return filtered payment transactions with receipt download URLs."""
    return await wallet_service.list_topup_history(
        current_user.id,
        tx_type=tx_type,
        provider=provider,
        status=tx_status,
        start_date=start_date,
        end_date=end_date,
        page=page,
        limit=limit,
    )


@router.get(
    "/me/usage-history",
    response_model=UsageHistoryResponse,
    status_code=status.HTTP_200_OK,
    summary="List paginated immutable credit ledger history",
)
async def list_usage_history(
    current_user: Annotated[User, Depends(get_current_user)],
    wallet_service: Annotated[WalletService, Depends(get_wallet_service)],
    event_type: Annotated[str | None, Query(alias="eventType")] = None,
    start_date: Annotated[datetime | None, Query(alias="startDate")] = None,
    end_date: Annotated[datetime | None, Query(alias="endDate")] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
) -> UsageHistoryResponse:
    """Return paginated credit_ledger rows showing grants, room deductions, and expirations."""
    return await wallet_service.list_usage_history(
        current_user.id,
        event_type=event_type,
        start_date=start_date,
        end_date=end_date,
        page=page,
        limit=limit,
    )


@router.get(
    "/me/sessions/{room_id}/breakdown",
    response_model=SessionBreakdownResponse,
    status_code=status.HTTP_200_OK,
    summary="Get per-second credit breakdown for one translation room (JSON or CSV)",
)
async def get_session_breakdown(
    room_id: str,
    current_user: Annotated[User, Depends(get_current_user)],
    wallet_service: Annotated[WalletService, Depends(get_wallet_service)],
    output_format: Annotated[Literal["json", "csv"], Query(alias="format")] = "json",
) -> SessionBreakdownResponse | Response:
    """Return 4-component credit breakdown (STT, MT, TTS, Listeners) and per-interval rows."""
    breakdown = await wallet_service.get_session_breakdown(current_user.id, room_id)
    if output_format == "csv":
        csv_content = wallet_service.render_session_breakdown_csv(breakdown)
        safe_room_id = re.sub(r"[^A-Za-z0-9._-]", "_", room_id)
        return Response(
            content=csv_content.encode("utf-8"),
            media_type="text/csv; charset=utf-8",
            headers={
                "Content-Disposition": (
                    f'attachment; filename="session-breakdown-{safe_room_id}.csv"'
                )
            },
        )
    return breakdown


@router.get(
    "/transactions/{transaction_id}/receipt",
    status_code=status.HTTP_200_OK,
    summary="Download PDF payment receipt or Business VAT invoice",
)
async def download_transaction_receipt(
    transaction_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    wallet_service: Annotated[WalletService, Depends(get_wallet_service)],
    user_repo: Annotated[UserRepository, Depends(get_user_repository)],
    receipt_service: Annotated[ReceiptService, Depends(get_receipt_service)],
    vat: Annotated[bool, Query()] = False,
) -> Response:
    """Render a downloadable PDF receipt (includes VAT company/MST info for BUSINESS+)."""
    pdf_bytes, filename = await wallet_service.generate_receipt_pdf(
        current_user.id,
        transaction_id,
        user_repo=user_repo,
        receipt_service=receipt_service,
        require_vat=vat,
    )
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get(
    "/transactions/{transaction_id}",
    response_model=WalletTransactionStatusResponse,
    status_code=status.HTTP_200_OK,
    summary="Poll payment transaction status (used by VietQR modal)",
)
async def get_wallet_transaction_status(
    transaction_id: str,
    current_user: Annotated[User, Depends(get_current_user)],
    vietqr_service: Annotated[VietQRPaymentService, Depends(get_vietqr_payment_service)],
) -> WalletTransactionStatusResponse:
    """Return current status (PENDING/SUCCEEDED/EXPIRED/FAILED) for host's transaction."""
    return await vietqr_service.get_transaction_status(current_user.id, transaction_id)


@router.post(
    "/transactions/{transaction_id}/cancel-checkout",
    response_model=CancelCheckoutResponse,
    status_code=status.HTTP_200_OK,
    summary="Release a Stripe checkout the host cancelled (called from the cancel URL landing)",
)
async def cancel_stripe_checkout(
    transaction_id: str,
    current_user: Annotated[User, Depends(get_current_user)],
    payment_service: Annotated[PaymentService, Depends(get_payment_service)],
) -> CancelCheckoutResponse:
    """Expire the host's open Stripe session and mark its PENDING transaction CANCELLED."""
    return await payment_service.cancel_stripe_checkout(current_user.id, transaction_id)


@router.post(
    "/topup",
    response_model=CheckoutSessionResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a Stripe or VietQR Checkout Session for a fixed top-up Credit Pack",
)
async def create_wallet_topup_checkout(
    payload: WalletTopupRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    payment_service: Annotated[PaymentService, Depends(get_payment_service)],
    vietqr_service: Annotated[VietQRPaymentService, Depends(get_vietqr_payment_service)],
) -> CheckoutSessionResponse:
    """Create a one-time Stripe Checkout or dynamic VietQR session for PACK_S/M/L."""
    if payload.provider == "VIETQR":
        return await vietqr_service.create_topup_checkout(current_user, payload)
    return await payment_service.create_topup_checkout(current_user, payload)


@router.post(
    "/promo-preview",
    response_model=PromoPreviewResponse,
    status_code=status.HTTP_200_OK,
    summary="Preview a STRIPE_DISCOUNT promo code before redirecting to Stripe Checkout",
)
async def preview_stripe_promo(
    payload: PromoPreviewRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    payment_service: Annotated[PaymentService, Depends(get_payment_service)],
) -> PromoPreviewResponse:
    """Validate promo code rules and return original, discount, and final USD amounts."""
    return await payment_service.preview_stripe_promo(current_user, payload)


@router.post(
    "/me/payment-methods/setup-intent",
    response_model=SetupIntentResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a Stripe SetupIntent for saving a card (BUSINESS+)",
)
async def create_payment_method_setup_intent(
    current_user: Annotated[User, Depends(get_current_user)],
    payment_service: Annotated[PaymentService, Depends(get_payment_service)],
) -> SetupIntentResponse:
    """Return a Stripe SetupIntent client_secret for PCI-DSS compliant card vaulting."""
    return await payment_service.create_setup_intent(current_user)


@router.post(
    "/me/payment-methods/confirm",
    response_model=PaymentMethodItem,
    status_code=status.HTTP_200_OK,
    summary="Save a vaulted Stripe PaymentMethod as default card (BUSINESS+)",
)
async def confirm_payment_method(
    payload: ConfirmPaymentMethodRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    payment_service: Annotated[PaymentService, Depends(get_payment_service)],
) -> PaymentMethodItem:
    """Verify the Stripe PaymentMethod and bind it as the host's default Auto Top-up card."""
    return await payment_service.confirm_payment_method(current_user, payload.payment_method_id)


@router.get(
    "/me/payment-methods",
    response_model=PaymentMethodListResponse,
    status_code=status.HTTP_200_OK,
    summary="List saved Stripe payment cards (BUSINESS+)",
)
async def list_payment_methods(
    current_user: Annotated[User, Depends(get_current_user)],
    payment_service: Annotated[PaymentService, Depends(get_payment_service)],
) -> PaymentMethodListResponse:
    """Return non-sensitive card metadata (brand, last4, expiry) for saved Stripe cards."""
    return await payment_service.list_payment_methods(current_user)


@router.delete(
    "/me/payment-methods/{payment_method_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a saved Stripe payment card (BUSINESS+)",
)
async def delete_payment_method(
    payment_method_id: str,
    current_user: Annotated[User, Depends(get_current_user)],
    payment_service: Annotated[PaymentService, Depends(get_payment_service)],
) -> Response:
    """Detach card from Stripe and automatically disable Auto Top-up if it was the default card."""
    await payment_service.delete_payment_method(current_user, payment_method_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.put(
    "/auto-topup",
    response_model=WalletDetailResponse,
    status_code=status.HTTP_200_OK,
    summary="Configure Auto Top-up threshold and credit pack (BUSINESS+)",
)
async def update_auto_topup_settings(
    payload: UpdateAutoTopupRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    payment_service: Annotated[PaymentService, Depends(get_payment_service)],
) -> WalletDetailResponse:
    """Enable/disable automatic off-session credit pack recharge when balance drops."""
    return await payment_service.update_auto_topup(current_user, payload)
