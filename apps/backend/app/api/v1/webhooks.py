"""Payment Gateway Webhook Endpoints (Stripe & VietQR/SePay IPN)."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Header, Request, status

from app.api.deps import get_payment_service, get_vietqr_payment_service
from app.schemas.responses.wallet import StripeWebhookResponse, VietQRWebhookResponse
from app.services.payment_service import PaymentService
from app.services.vietqr_payment_service import VietQRPaymentService

router = APIRouter(prefix="/webhooks", tags=["webhooks"])


@router.post(
    "/payment/stripe",
    response_model=StripeWebhookResponse,
    status_code=status.HTTP_200_OK,
    summary="Receive and process signed Stripe webhook events idempotently",
)
async def stripe_payment_webhook(
    request: Request,
    payment_service: Annotated[PaymentService, Depends(get_payment_service)],
    stripe_signature: Annotated[str | None, Header(alias="Stripe-Signature")] = None,
) -> StripeWebhookResponse:
    """Verify HMAC-SHA256 Stripe-Signature and credit subscriptions/top-ups atomically."""
    raw_body = await request.body()
    return await payment_service.handle_stripe_webhook(raw_body, stripe_signature)


@router.post(
    "/payment/vietqr",
    response_model=VietQRWebhookResponse,
    status_code=status.HTTP_200_OK,
    summary="Receive and process SePay / VietQR IPN webhook events idempotently",
)
async def vietqr_payment_webhook(
    request: Request,
    vietqr_service: Annotated[VietQRPaymentService, Depends(get_vietqr_payment_service)],
    authorization: Annotated[str | None, Header(alias="Authorization")] = None,
    sepay_signature: Annotated[str | None, Header(alias="X-Sepay-Signature")] = None,
) -> VietQRWebhookResponse:
    """Verify SePay Apikey/HMAC and fulfill matching TRxxxxxx VietQR transactions atomically."""
    raw_body = await request.body()
    return await vietqr_service.handle_sepay_webhook(
        raw_body,
        authorization=authorization,
        signature=sepay_signature,
    )
