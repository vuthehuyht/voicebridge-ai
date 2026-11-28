"""Payment Gateway Webhook Endpoints (Stripe IPN)."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Header, Request, status

from app.api.deps import get_payment_service
from app.schemas.responses.wallet import StripeWebhookResponse
from app.services.payment_service import PaymentService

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
