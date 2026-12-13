"""Async Stripe REST API Client and Offline Mock Implementation.

Uses httpx.AsyncClient directly against Stripe's REST API so all payment calls
remain 100% non-blocking inside FastAPI's asyncio event loop. Falls back to
MockStripeClient only in local/test environments; deployed environments
(dev/staging/production) without a Stripe secret key get UnconfiguredStripeClient,
which fails every call with HTTP 503 instead of silently returning fake checkouts.
"""

from __future__ import annotations

import hashlib
import hmac
import logging
import time
import uuid
from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

import httpx

from app.core.config import get_settings
from app.core.exceptions import (
    BadRequestException,
    ServiceUnavailableException,
    StripeWebhookSignatureException,
)
from app.utils.time import ensure_utc

logger = logging.getLogger(__name__)

# Stripe refuses `expires_at` earlier than 30 minutes after it creates the session, counted
# on its own clock. The margin absorbs request latency and clock skew so the shortest
# window Stripe allows (FR-501) is never rejected as too early.
CHECKOUT_SESSION_MIN_TTL_SECONDS = 30 * 60
CHECKOUT_SESSION_CLOCK_MARGIN_SECONDS = 2 * 60
CHECKOUT_SESSION_TTL_SECONDS = (
    CHECKOUT_SESSION_MIN_TTL_SECONDS + CHECKOUT_SESSION_CLOCK_MARGIN_SECONDS
)


@dataclass(frozen=True, slots=True)
class StripeCheckoutSession:
    """Normalized Stripe Checkout Session returned to callers."""

    id: str
    url: str
    customer_id: str | None = None
    payment_status: str = "unpaid"


@dataclass(frozen=True, slots=True)
class StripeSetupIntent:
    """Normalized Stripe SetupIntent for PCI-DSS card vaulting."""

    id: str
    client_secret: str
    customer_id: str
    status: str = "requires_payment_method"


@dataclass(frozen=True, slots=True)
class StripePaymentMethod:
    """Non-sensitive card metadata returned by Stripe (never stores PAN/CVV)."""

    id: str
    brand: str
    last4: str
    exp_month: int
    exp_year: int
    customer_id: str | None = None


@dataclass(frozen=True, slots=True)
class StripePaymentIntent:
    """Normalized Stripe off-session PaymentIntent result for Auto Top-up."""

    id: str
    status: str
    amount_cents: int
    currency: str = "usd"


@dataclass(frozen=True, slots=True)
class StripeRefundResult:
    """Normalized Stripe Refund result for Admin refund actions."""

    id: str
    status: str
    amount_cents: int
    currency: str = "usd"
    payment_intent_id: str | None = None
    charge_id: str | None = None


@dataclass(frozen=True, slots=True)
class StripeCouponResult:
    """Normalized Stripe Coupon result."""

    id: str


@dataclass(frozen=True, slots=True)
class StripePromotionCodeResult:
    """Normalized Stripe PromotionCode result."""

    id: str
    coupon_id: str
    code: str
    active: bool


class StripeResourceMissingError(BadRequestException):
    """Stripe returned 404 resource_missing (e.g. a stored customer ID that no longer exists)."""


class BaseStripeClient(ABC):
    """Contract shared by live StripeClient and offline MockStripeClient."""

    @abstractmethod
    async def create_customer(
        self,
        *,
        email: str,
        name: str | None,
        host_id: str,
    ) -> str: ...

    @abstractmethod
    async def customer_exists(self, customer_id: str) -> bool:
        """True when the customer exists in the current Stripe account and is not deleted."""
        ...

    @abstractmethod
    async def create_checkout_session(
        self,
        *,
        customer_id: str,
        mode: str,
        price_id: str | None,
        unit_amount_cents: int,
        product_name: str,
        success_url: str,
        cancel_url: str,
        metadata: dict[str, str],
        client_reference_id: str,
        idempotency_key: str | None = None,
        promotion_code_id: str | None = None,
    ) -> StripeCheckoutSession: ...

    @abstractmethod
    async def create_setup_intent(
        self,
        *,
        customer_id: str,
        metadata: dict[str, str],
    ) -> StripeSetupIntent: ...

    @abstractmethod
    async def retrieve_payment_method(self, payment_method_id: str) -> StripePaymentMethod: ...

    @abstractmethod
    async def list_payment_methods(self, *, customer_id: str) -> list[StripePaymentMethod]: ...

    @abstractmethod
    async def detach_payment_method(self, payment_method_id: str) -> None: ...

    @abstractmethod
    async def cancel_subscription(self, subscription_id: str) -> None: ...

    @abstractmethod
    async def schedule_subscription_price_change(
        self, subscription_id: str, price_id: str
    ) -> None:
        """Bill `price_id` from the next renewal on, charging or crediting nothing now."""

    @abstractmethod
    async def retrieve_subscription_period(
        self, subscription_id: str
    ) -> tuple[datetime, datetime] | None:
        """Current billing period of a subscription, or None when Stripe reports none."""

    @abstractmethod
    async def set_subscription_cancel_at_period_end(
        self,
        subscription_id: str,
        *,
        cancel_at_period_end: bool = True,
    ) -> None: ...

    @abstractmethod
    async def create_off_session_payment_intent(
        self,
        *,
        customer_id: str,
        payment_method_id: str,
        amount_cents: int,
        currency: str,
        metadata: dict[str, str],
        idempotency_key: str,
    ) -> StripePaymentIntent: ...

    @abstractmethod
    async def create_refund(
        self,
        *,
        payment_intent_id: str | None = None,
        charge_id: str | None = None,
        amount_cents: int | None = None,
        reason: str | None = None,
        idempotency_key: str,
    ) -> StripeRefundResult: ...

    @abstractmethod
    async def create_coupon(
        self,
        *,
        percent_off: Decimal | None = None,
        amount_off_cents: int | None = None,
        currency: str = "usd",
        duration: str = "once",
        duration_in_months: int | None = None,
        name: str | None = None,
        idempotency_key: str,
    ) -> StripeCouponResult: ...

    @abstractmethod
    async def create_promotion_code(
        self,
        *,
        coupon_id: str,
        code: str,
        max_redemptions: int,
        expires_at: datetime | None = None,
        active: bool = True,
        idempotency_key: str,
    ) -> StripePromotionCodeResult: ...

    @abstractmethod
    async def set_promotion_code_active(
        self,
        promotion_code_id: str,
        *,
        active: bool,
    ) -> None: ...

    @abstractmethod
    async def expire_checkout_session(self, session_id: str) -> None:
        """Expire an `open` Checkout Session; raises BadRequestException for any other status."""

    @abstractmethod
    async def retrieve_checkout_session_status(self, session_id: str) -> str:
        """Return the Checkout Session `status`: `open`, `complete` or `expired`."""


def _invoice_cycle_line(invoice: dict[str, Any]) -> dict[str, Any] | None:
    """Return the invoice line ending last (the subscription cycle; earlier ones are prorations)."""
    best: tuple[int, int, dict[str, Any]] | None = None
    for line in (invoice.get("lines") or {}).get("data") or []:
        period = line.get("period") or {}
        start, end = period.get("start"), period.get("end")
        if isinstance(start, int) and isinstance(end, int) and (
            best is None or (end, start) > (best[0], best[1])
        ):
            best = (end, start, line)
    return best[2] if best is not None else None


def invoice_billing_period(invoice: dict[str, Any]) -> tuple[datetime, datetime] | None:
    """Return the billing period an invoice pays for, read from its line items.

    Line item periods are present in every Stripe API version (the invoice's own
    period_start/period_end describe the previous usage period instead). None when no line
    carries a period.
    """
    line = _invoice_cycle_line(invoice)
    if line is None:
        return None
    period = line["period"]
    return datetime.fromtimestamp(period["start"], UTC), datetime.fromtimestamp(period["end"], UTC)


def invoice_cycle_price_id(invoice: dict[str, Any]) -> str | None:
    """Return the Stripe Price id the invoice's cycle line bills, or None if it is absent.

    API versions before 2025-03-31 expose it as `line.price.id`; newer ones as
    `line.pricing.price_details.price`.
    """
    line = _invoice_cycle_line(invoice)
    if line is None:
        return None
    price = line.get("price")
    if isinstance(price, dict) and isinstance(price.get("id"), str):
        return str(price["id"])
    details = (line.get("pricing") or {}).get("price_details") or {}
    price_id = details.get("price")
    return price_id if isinstance(price_id, str) else None


def verify_stripe_webhook_signature(
    payload: bytes,
    signature_header: str | None,
    webhook_secret: str,
    *,
    tolerance_seconds: int = 300,
    now_timestamp: int | None = None,
) -> None:
    """Verify Stripe's `Stripe-Signature` HMAC-SHA256 header with replay protection."""
    if not signature_header or not signature_header.strip():
        raise StripeWebhookSignatureException("Missing Stripe-Signature header")

    timestamp_str: str | None = None
    signatures: list[str] = []
    for part in signature_header.split(","):
        key, _, value = part.strip().partition("=")
        if key == "t":
            timestamp_str = value
        elif key == "v1" and value:
            signatures.append(value)

    if not timestamp_str or not signatures:
        raise StripeWebhookSignatureException("Malformed Stripe-Signature header")

    try:
        timestamp = int(timestamp_str)
    except ValueError as exc:
        raise StripeWebhookSignatureException(
            "Invalid timestamp in Stripe-Signature header"
        ) from exc

    current_ts = int(time.time()) if now_timestamp is None else now_timestamp
    if tolerance_seconds > 0 and abs(current_ts - timestamp) > tolerance_seconds:
        raise StripeWebhookSignatureException("Stripe webhook timestamp outside allowed tolerance")

    signed_payload = f"{timestamp}.".encode() + payload
    expected_sig = hmac.new(
        webhook_secret.encode(),
        signed_payload,
        hashlib.sha256,
    ).hexdigest()

    if not any(hmac.compare_digest(expected_sig, candidate) for candidate in signatures):
        raise StripeWebhookSignatureException("Invalid Stripe webhook signature")


class StripeClient(BaseStripeClient):
    """Live async Stripe client built on a pooled httpx.AsyncClient."""

    def __init__(
        self,
        *,
        secret_key: str,
        api_base_url: str = "https://api.stripe.com",
        timeout_seconds: float = 15.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._secret_key = secret_key
        self._api_base_url = api_base_url.rstrip("/")
        self._timeout = timeout_seconds
        self._client = httpx.AsyncClient(timeout=self._timeout, transport=transport)

    async def aclose(self) -> None:
        """Close underlying httpx connection pool on application shutdown."""
        await self._client.aclose()

    async def _request(
        self,
        method: str,
        path: str,
        *,
        data: dict[str, str] | None = None,
        params: dict[str, str] | None = None,
        idempotency_key: str | None = None,
    ) -> dict[str, Any]:
        headers = {
            "Authorization": f"Bearer {self._secret_key}",
        }
        if idempotency_key:
            headers["Idempotency-Key"] = idempotency_key

        url = f"{self._api_base_url}{path}"
        try:
            response = await self._client.request(
                method=method,
                url=url,
                data=data,
                params=params,
                headers=headers,
            )
        except httpx.HTTPError as exc:
            logger.error("Stripe HTTP transport error on %s %s: %s", method, path, exc)
            raise ServiceUnavailableException(
                "Payment gateway temporarily unavailable. Please try again."
            ) from exc

        try:
            body: dict[str, Any] = response.json()
        except ValueError as exc:
            raise ServiceUnavailableException("Unexpected response from Stripe API") from exc

        if response.status_code >= 500:
            raise ServiceUnavailableException(
                "Stripe API returned a server error. Please retry shortly."
            )
        if response.status_code >= 400:
            error = body.get("error", {})
            err_msg = error.get("message", "Stripe payment request failed")
            # Rate limits and idempotency conflicts say nothing about the original request
            # under this key (it may have charged), so callers must retry, not treat it as
            # a decline.
            if response.status_code in (409, 429) or error.get("type") == "idempotency_error":
                raise ServiceUnavailableException(
                    "Stripe asked us to retry this request shortly."
                )
            if response.status_code == 404 and error.get("code") == "resource_missing":
                raise StripeResourceMissingError(str(err_msg))
            raise BadRequestException(str(err_msg))
        return body

    async def create_customer(
        self,
        *,
        email: str,
        name: str | None,
        host_id: str,
    ) -> str:
        form: dict[str, str] = {
            "email": email,
            "metadata[host_id]": host_id,
        }
        if name:
            form["name"] = name
        data = await self._request("POST", "/v1/customers", data=form)
        return str(data["id"])

    async def customer_exists(self, customer_id: str) -> bool:
        try:
            data = await self._request("GET", f"/v1/customers/{customer_id}")
        except StripeResourceMissingError:
            return False
        # Deleted customers are still retrievable but return {"deleted": true}
        return not bool(data.get("deleted"))

    async def create_checkout_session(
        self,
        *,
        customer_id: str,
        mode: str,
        price_id: str | None,
        unit_amount_cents: int,
        product_name: str,
        success_url: str,
        cancel_url: str,
        metadata: dict[str, str],
        client_reference_id: str,
        idempotency_key: str | None = None,
        promotion_code_id: str | None = None,
    ) -> StripeCheckoutSession:
        form: dict[str, str] = {
            "mode": mode,
            "customer": customer_id,
            "success_url": success_url,
            "cancel_url": cancel_url,
            "client_reference_id": client_reference_id,
            "line_items[0][quantity]": "1",
            # FR-501 bounds each tx_id's validity; an expired session then settles the
            # PENDING transaction via `checkout.session.expired` instead of lingering 24h.
            "expires_at": str(int(time.time()) + CHECKOUT_SESSION_TTL_SECONDS),
        }
        if price_id:
            form["line_items[0][price]"] = price_id
        else:
            form["line_items[0][price_data][currency]"] = "usd"
            form["line_items[0][price_data][unit_amount]"] = str(unit_amount_cents)
            form["line_items[0][price_data][product_data][name]"] = product_name
            if mode == "subscription":
                form["line_items[0][price_data][recurring][interval]"] = "month"

        for key, value in metadata.items():
            form[f"metadata[{key}]"] = value
            if mode == "subscription":
                form[f"subscription_data[metadata][{key}]"] = value

        if promotion_code_id:
            # Lock the session to the pre-validated Stripe PromotionCode instead of enabling
            # open `allow_promotion_codes`, preventing users from bypassing local limits.
            form["discounts[0][promotion_code]"] = promotion_code_id

        data = await self._request(
            "POST",
            "/v1/checkout/sessions",
            data=form,
            idempotency_key=idempotency_key,
        )
        return StripeCheckoutSession(
            id=str(data["id"]),
            url=str(data["url"]),
            customer_id=str(data.get("customer") or customer_id),
            payment_status=str(data.get("payment_status") or "unpaid"),
        )

    async def create_setup_intent(
        self,
        *,
        customer_id: str,
        metadata: dict[str, str],
    ) -> StripeSetupIntent:
        form: dict[str, str] = {
            "customer": customer_id,
            "automatic_payment_methods[enabled]": "true",
            "automatic_payment_methods[allow_redirects]": "never",
            "usage": "off_session",
        }
        for key, value in metadata.items():
            form[f"metadata[{key}]"] = value

        data = await self._request("POST", "/v1/setup_intents", data=form)
        return StripeSetupIntent(
            id=str(data["id"]),
            client_secret=str(data["client_secret"]),
            customer_id=customer_id,
            status=str(data.get("status") or "requires_payment_method"),
        )

    async def retrieve_payment_method(self, payment_method_id: str) -> StripePaymentMethod:
        data = await self._request("GET", f"/v1/payment_methods/{payment_method_id}")
        card = data.get("card") or {}
        customer_val = data.get("customer")
        return StripePaymentMethod(
            id=str(data["id"]),
            brand=str(card.get("brand") or "card"),
            last4=str(card.get("last4") or "0000"),
            exp_month=int(card.get("exp_month") or 12),
            exp_year=int(card.get("exp_year") or 2030),
            customer_id=str(customer_val) if customer_val else None,
        )

    async def list_payment_methods(self, *, customer_id: str) -> list[StripePaymentMethod]:
        data = await self._request(
            "GET",
            "/v1/payment_methods",
            params={"customer": customer_id, "type": "card"},
        )
        methods: list[StripePaymentMethod] = []
        for item in data.get("data", []):
            card = item.get("card") or {}
            methods.append(
                StripePaymentMethod(
                    id=str(item["id"]),
                    brand=str(card.get("brand") or "card"),
                    last4=str(card.get("last4") or "0000"),
                    exp_month=int(card.get("exp_month") or 12),
                    exp_year=int(card.get("exp_year") or 2030),
                    customer_id=str(item.get("customer") or customer_id),
                )
            )
        return methods

    async def detach_payment_method(self, payment_method_id: str) -> None:
        await self._request("POST", f"/v1/payment_methods/{payment_method_id}/detach")

    async def cancel_subscription(self, subscription_id: str) -> None:
        await self._request("DELETE", f"/v1/subscriptions/{subscription_id}")

    async def schedule_subscription_price_change(
        self, subscription_id: str, price_id: str
    ) -> None:
        path = f"/v1/subscriptions/{subscription_id}"
        subscription = await self._request("GET", path)
        items = (subscription.get("items") or {}).get("data") or []
        if not items:
            raise BadRequestException(f"Stripe subscription {subscription_id} has no items")
        await self._request(
            "POST",
            path,
            data={
                "items[0][id]": str(items[0]["id"]),
                "items[0][price]": price_id,
                # The current period is already paid at the old price; the next invoice uses
                # the new one. A pending cancellation would end the subscription instead.
                "proration_behavior": "none",
                "cancel_at_period_end": "false",
            },
        )

    async def retrieve_subscription_period(
        self, subscription_id: str
    ) -> tuple[datetime, datetime] | None:
        data = await self._request("GET", f"/v1/subscriptions/{subscription_id}")
        # API versions before 2025-03-31 carry the period on the subscription, later ones only
        # on its items.
        holders = [data, *((data.get("items") or {}).get("data") or [])]
        for holder in holders:
            start = holder.get("current_period_start")
            end = holder.get("current_period_end")
            if isinstance(start, int) and isinstance(end, int):
                return datetime.fromtimestamp(start, UTC), datetime.fromtimestamp(end, UTC)
        return None

    async def set_subscription_cancel_at_period_end(
        self,
        subscription_id: str,
        *,
        cancel_at_period_end: bool = True,
    ) -> None:
        await self._request(
            "POST",
            f"/v1/subscriptions/{subscription_id}",
            data={"cancel_at_period_end": "true" if cancel_at_period_end else "false"},
        )

    async def create_off_session_payment_intent(
        self,
        *,
        customer_id: str,
        payment_method_id: str,
        amount_cents: int,
        currency: str,
        metadata: dict[str, str],
        idempotency_key: str,
    ) -> StripePaymentIntent:
        form: dict[str, str] = {
            "amount": str(amount_cents),
            "currency": currency,
            "customer": customer_id,
            "payment_method": payment_method_id,
            "off_session": "true",
            "confirm": "true",
        }
        for key, value in metadata.items():
            form[f"metadata[{key}]"] = value

        data = await self._request(
            "POST",
            "/v1/payment_intents",
            data=form,
            idempotency_key=idempotency_key,
        )
        return StripePaymentIntent(
            id=str(data["id"]),
            # Never assume success: an intent without status must not credit anything.
            status=str(data.get("status") or "unknown"),
            amount_cents=int(data.get("amount") or amount_cents),
            currency=str(data.get("currency") or currency),
        )

    async def create_refund(
        self,
        *,
        payment_intent_id: str | None = None,
        charge_id: str | None = None,
        amount_cents: int | None = None,
        reason: str | None = None,
        idempotency_key: str,
    ) -> StripeRefundResult:
        form: dict[str, str] = {}
        if payment_intent_id:
            form["payment_intent"] = payment_intent_id
        elif charge_id:
            form["charge"] = charge_id
        else:
            raise BadRequestException("Either payment_intent_id or charge_id is required")
        if amount_cents is not None and amount_cents > 0:
            form["amount"] = str(amount_cents)
        if reason:
            form["metadata[admin_reason]"] = reason[:500]

        data = await self._request(
            "POST",
            "/v1/refunds",
            data=form,
            idempotency_key=idempotency_key,
        )
        return StripeRefundResult(
            id=str(data["id"]),
            status=str(data.get("status") or "succeeded"),
            amount_cents=int(data.get("amount") or amount_cents or 0),
            currency=str(data.get("currency") or "usd"),
            payment_intent_id=str(data["payment_intent"]) if data.get("payment_intent") else None,
            charge_id=str(data["charge"]) if data.get("charge") else None,
        )

    async def create_coupon(
        self,
        *,
        percent_off: Decimal | None = None,
        amount_off_cents: int | None = None,
        currency: str = "usd",
        duration: str = "once",
        duration_in_months: int | None = None,
        name: str | None = None,
        idempotency_key: str,
    ) -> StripeCouponResult:
        if duration not in ("once", "repeating"):
            raise BadRequestException("Stripe coupon duration must be 'once' or 'repeating'")
        form: dict[str, str] = {"duration": duration}
        if duration == "repeating":
            if duration_in_months is None or duration_in_months < 1:
                raise BadRequestException("duration_in_months is required for repeating coupons")
            form["duration_in_months"] = str(duration_in_months)
        if percent_off is not None:
            form["percent_off"] = f"{percent_off:.2f}".rstrip("0").rstrip(".")
        elif amount_off_cents is not None and amount_off_cents > 0:
            form["amount_off"] = str(amount_off_cents)
            form["currency"] = currency.lower()
        else:
            raise BadRequestException("Either percent_off or positive amount_off_cents is required")
        if name:
            form["name"] = name[:40]
        data = await self._request(
            "POST",
            "/v1/coupons",
            data=form,
            idempotency_key=idempotency_key,
        )
        return StripeCouponResult(id=str(data["id"]))

    async def create_promotion_code(
        self,
        *,
        coupon_id: str,
        code: str,
        max_redemptions: int,
        expires_at: datetime | None = None,
        active: bool = True,
        idempotency_key: str,
    ) -> StripePromotionCodeResult:
        # Since API version 2025-09-30.clover a promotion code references its coupon through
        # the polymorphic `promotion` hash; the old top-level `coupon` param is rejected.
        form: dict[str, str] = {
            "promotion[type]": "coupon",
            "promotion[coupon]": coupon_id,
            "code": code.strip().upper(),
            "max_redemptions": str(max_redemptions),
            "active": "true" if active else "false",
        }
        if expires_at is not None:
            form["expires_at"] = str(int(ensure_utc(expires_at).timestamp()))
        data = await self._request(
            "POST",
            "/v1/promotion_codes",
            data=form,
            idempotency_key=idempotency_key,
        )
        return StripePromotionCodeResult(
            id=str(data["id"]),
            coupon_id=coupon_id,
            code=str(data.get("code") or code.strip().upper()),
            active=bool(data.get("active", active)),
        )

    async def set_promotion_code_active(
        self,
        promotion_code_id: str,
        *,
        active: bool,
    ) -> None:
        await self._request(
            "POST",
            f"/v1/promotion_codes/{promotion_code_id}",
            data={"active": "true" if active else "false"},
        )

    async def expire_checkout_session(self, session_id: str) -> None:
        await self._request("POST", f"/v1/checkout/sessions/{session_id}/expire")

    async def retrieve_checkout_session_status(self, session_id: str) -> str:
        body = await self._request("GET", f"/v1/checkout/sessions/{session_id}")
        return str(body.get("status") or "")


class MockStripeClient(BaseStripeClient):
    """In-memory Stripe mock for 100% offline local development and pytest execution."""

    def __init__(self) -> None:
        self._customers: dict[str, dict[str, str]] = {}
        self._payment_methods: dict[str, list[StripePaymentMethod]] = {}
        self._pm_owner: dict[str, str] = {}
        self.cancelled_subscriptions: list[str] = []
        # Tests set a subscription's Stripe period here; unknown ids report none.
        self.subscription_periods: dict[str, tuple[datetime, datetime]] = {}
        self.price_changes: list[tuple[str, str]] = []
        self.cancel_at_period_end_updates: list[tuple[str, bool]] = []
        self._fail_next_off_session: bool = False
        self._deleted_customers: set[str] = set()
        # Off-session charges keyed by idempotency key, replayed like Stripe does.
        self.off_session_intents: dict[str, StripePaymentIntent] = {}
        self.refunds: dict[str, StripeRefundResult] = {}
        self.coupons: dict[str, StripeCouponResult] = {}
        self.promotion_codes: dict[str, StripePromotionCodeResult] = {}
        self.checkout_sessions: list[dict[str, Any]] = []
        self._declined_off_session_keys: dict[str, str] = {}
        self._next_off_session_status: str | None = None
        self._timeout_after_next_off_session_charge: bool = False

    def reset(self) -> None:
        """Clear all mock state between unit/integration tests."""
        self._customers.clear()
        self._payment_methods.clear()
        self._pm_owner.clear()
        self.cancelled_subscriptions.clear()
        self.subscription_periods.clear()
        self.price_changes.clear()
        self.cancel_at_period_end_updates.clear()
        self._fail_next_off_session = False
        self._deleted_customers.clear()
        self.off_session_intents.clear()
        self.refunds.clear()
        self.coupons.clear()
        self.promotion_codes.clear()
        self.checkout_sessions.clear()
        self._declined_off_session_keys.clear()
        self._next_off_session_status = None
        self._timeout_after_next_off_session_charge = False

    def set_next_off_session_status(self, status: str) -> None:
        """Make the next new off-session charge end in `status` (e.g. processing)."""
        self._next_off_session_status = status

    def set_timeout_after_next_off_session_charge(self) -> None:
        """Charge the next new off-session intent, then fail as if the response was lost."""
        self._timeout_after_next_off_session_charge = True

    def set_fail_next_off_session(self, should_fail: bool = True) -> None:
        """Force the next off-session charge to fail (for Auto Top-up error path tests)."""
        self._fail_next_off_session = should_fail

    def register_mock_card(
        self,
        customer_id: str,
        *,
        payment_method_id: str | None = None,
        brand: str = "visa",
        last4: str = "4242",
        exp_month: int = 12,
        exp_year: int = 2030,
    ) -> StripePaymentMethod:
        """Seed a saved card for a customer in offline mode."""
        pm = StripePaymentMethod(
            id=payment_method_id or f"pm_mock_{uuid.uuid4().hex[:12]}",
            brand=brand,
            last4=last4,
            exp_month=exp_month,
            exp_year=exp_year,
            customer_id=customer_id,
        )
        existing = self._payment_methods.setdefault(customer_id, [])
        if all(item.id != pm.id for item in existing):
            existing.append(pm)
        self._pm_owner[pm.id] = customer_id
        return pm

    async def create_customer(
        self,
        *,
        email: str,
        name: str | None,
        host_id: str,
    ) -> str:
        customer_id = f"cus_mock_{uuid.uuid4().hex[:12]}"
        self._customers[customer_id] = {
            "email": email,
            "name": name or "",
            "host_id": host_id,
        }
        return customer_id

    def mark_customer_deleted(self, customer_id: str) -> None:
        """Simulate a stored customer ID that no longer exists in Stripe (tests only)."""
        self._deleted_customers.add(customer_id)

    async def customer_exists(self, customer_id: str) -> bool:
        return customer_id not in self._deleted_customers

    async def create_checkout_session(
        self,
        *,
        customer_id: str,
        mode: str,
        price_id: str | None,
        unit_amount_cents: int,
        product_name: str,
        success_url: str,
        cancel_url: str,
        metadata: dict[str, str],
        client_reference_id: str,
        idempotency_key: str | None = None,
        promotion_code_id: str | None = None,
    ) -> StripeCheckoutSession:
        del price_id, unit_amount_cents, product_name, cancel_url, idempotency_key
        session_id = f"cs_test_mock_{uuid.uuid4().hex[:14]}"
        self.checkout_sessions.append(
            {
                "id": session_id,
                "customer_id": customer_id,
                "mode": mode,
                "client_reference_id": client_reference_id,
                "promotion_code_id": promotion_code_id,
                "metadata": dict(metadata),
                "status": "open",
            }
        )
        separator = "&" if "?" in success_url else "?"
        checkout_url = (
            f"{success_url}{separator}mock_stripe=1&session_id={session_id}"
            f"&ref={client_reference_id}&mode={mode}"
        )
        return StripeCheckoutSession(
            id=session_id,
            url=checkout_url,
            customer_id=customer_id,
            payment_status="unpaid",
        )

    async def create_setup_intent(
        self,
        *,
        customer_id: str,
        metadata: dict[str, str],
    ) -> StripeSetupIntent:
        del metadata
        intent_id = f"seti_mock_{uuid.uuid4().hex[:12]}"
        secret = f"{intent_id}_secret_{uuid.uuid4().hex[:16]}"
        return StripeSetupIntent(
            id=intent_id,
            client_secret=secret,
            customer_id=customer_id,
            status="requires_payment_method",
        )

    async def retrieve_payment_method(self, payment_method_id: str) -> StripePaymentMethod:
        owner = self._pm_owner.get(payment_method_id)
        if owner is not None:
            for item in self._payment_methods.get(owner, []):
                if item.id == payment_method_id:
                    return item
        if payment_method_id.startswith(("pm_mock_", "pm_card_")):
            # Allow unseeded pm_mock_* and standard Stripe test pm_card_* handles during
            # offline sandbox SetupIntent confirmation when no customer owns it yet.
            brand = "mastercard" if "mastercard" in payment_method_id.lower() else "visa"
            return StripePaymentMethod(
                id=payment_method_id,
                brand=brand,
                last4="4242",
                exp_month=12,
                exp_year=2030,
                customer_id=None,
            )
        raise BadRequestException(f"Invalid Stripe payment method '{payment_method_id}'")

    async def list_payment_methods(self, *, customer_id: str) -> list[StripePaymentMethod]:
        return list(self._payment_methods.get(customer_id, []))

    async def detach_payment_method(self, payment_method_id: str) -> None:
        owner = self._pm_owner.pop(payment_method_id, None)
        if owner is not None:
            self._payment_methods[owner] = [
                pm for pm in self._payment_methods.get(owner, []) if pm.id != payment_method_id
            ]

    async def cancel_subscription(self, subscription_id: str) -> None:
        self.cancelled_subscriptions.append(subscription_id)

    async def schedule_subscription_price_change(
        self, subscription_id: str, price_id: str
    ) -> None:
        self.price_changes.append((subscription_id, price_id))

    async def retrieve_subscription_period(
        self, subscription_id: str
    ) -> tuple[datetime, datetime] | None:
        return self.subscription_periods.get(subscription_id)

    async def set_subscription_cancel_at_period_end(
        self,
        subscription_id: str,
        *,
        cancel_at_period_end: bool = True,
    ) -> None:
        self.cancel_at_period_end_updates.append((subscription_id, cancel_at_period_end))

    async def create_off_session_payment_intent(
        self,
        *,
        customer_id: str,
        payment_method_id: str,
        amount_cents: int,
        currency: str,
        metadata: dict[str, str],
        idempotency_key: str,
    ) -> StripePaymentIntent:
        del customer_id, payment_method_id, metadata
        # Stripe returns the first outcome again for a reused idempotency key.
        if idempotency_key in self.off_session_intents:
            return self.off_session_intents[idempotency_key]
        if idempotency_key in self._declined_off_session_keys:
            raise BadRequestException(self._declined_off_session_keys[idempotency_key])
        if self._fail_next_off_session:
            self._fail_next_off_session = False
            message = "Your card was declined (mock off-session failure)"
            self._declined_off_session_keys[idempotency_key] = message
            raise BadRequestException(message)
        intent = StripePaymentIntent(
            id=f"pi_mock_{uuid.uuid4().hex[:12]}",
            status=self._next_off_session_status or "succeeded",
            amount_cents=amount_cents,
            currency=currency,
        )
        self._next_off_session_status = None
        self.off_session_intents[idempotency_key] = intent
        if self._timeout_after_next_off_session_charge:
            self._timeout_after_next_off_session_charge = False
            raise ServiceUnavailableException(
                "Payment gateway temporarily unavailable. Please try again."
            )
        return intent

    async def create_refund(
        self,
        *,
        payment_intent_id: str | None = None,
        charge_id: str | None = None,
        amount_cents: int | None = None,
        reason: str | None = None,
        idempotency_key: str,
    ) -> StripeRefundResult:
        del reason
        if not payment_intent_id and not charge_id:
            raise BadRequestException("Either payment_intent_id or charge_id is required")
        if idempotency_key in self.refunds:
            return self.refunds[idempotency_key]
        result = StripeRefundResult(
            id=f"re_mock_{uuid.uuid4().hex[:16]}",
            status="succeeded",
            amount_cents=amount_cents or 0,
            currency="usd",
            payment_intent_id=payment_intent_id,
            charge_id=charge_id,
        )
        self.refunds[idempotency_key] = result
        return result

    async def create_coupon(
        self,
        *,
        percent_off: Decimal | None = None,
        amount_off_cents: int | None = None,
        currency: str = "usd",
        duration: str = "once",
        duration_in_months: int | None = None,
        name: str | None = None,
        idempotency_key: str,
    ) -> StripeCouponResult:
        del currency, name
        if duration not in ("once", "repeating"):
            raise BadRequestException("Stripe coupon duration must be 'once' or 'repeating'")
        if duration == "repeating" and (duration_in_months is None or duration_in_months < 1):
            raise BadRequestException("duration_in_months is required for repeating coupons")
        if percent_off is None and (amount_off_cents is None or amount_off_cents <= 0):
            raise BadRequestException("Either percent_off or positive amount_off_cents is required")
        if idempotency_key in self.coupons:
            return self.coupons[idempotency_key]
        result = StripeCouponResult(id=f"cpn_mock_{uuid.uuid4().hex[:14]}")
        self.coupons[idempotency_key] = result
        return result

    async def create_promotion_code(
        self,
        *,
        coupon_id: str,
        code: str,
        max_redemptions: int,
        expires_at: datetime | None = None,
        active: bool = True,
        idempotency_key: str,
    ) -> StripePromotionCodeResult:
        del max_redemptions, expires_at
        if idempotency_key in self.promotion_codes:
            return self.promotion_codes[idempotency_key]
        result = StripePromotionCodeResult(
            id=f"promo_mock_{uuid.uuid4().hex[:14]}",
            coupon_id=coupon_id,
            code=code.strip().upper(),
            active=active,
        )
        self.promotion_codes[idempotency_key] = result
        return result

    async def set_promotion_code_active(
        self,
        promotion_code_id: str,
        *,
        active: bool,
    ) -> None:
        for key, item in self.promotion_codes.items():
            if item.id == promotion_code_id:
                self.promotion_codes[key] = StripePromotionCodeResult(
                    id=item.id,
                    coupon_id=item.coupon_id,
                    code=item.code,
                    active=active,
                )
                return

    def _find_checkout_session(self, session_id: str) -> dict[str, Any]:
        for session in self.checkout_sessions:
            if session["id"] == session_id:
                return session
        raise StripeResourceMissingError(f"No such checkout.session: '{session_id}'")

    def mark_checkout_session_complete(self, session_id: str) -> None:
        """Simulate the customer paying an open session (tests only)."""
        self._find_checkout_session(session_id)["status"] = "complete"

    async def expire_checkout_session(self, session_id: str) -> None:
        session = self._find_checkout_session(session_id)
        if session["status"] != "open":
            raise BadRequestException(
                f"Only Checkout Sessions with a status in ['open'] can be expired; "
                f"this one is '{session['status']}'"
            )
        session["status"] = "expired"

    async def retrieve_checkout_session_status(self, session_id: str) -> str:
        return str(self._find_checkout_session(session_id)["status"])


STRIPE_NOT_CONFIGURED_MESSAGE = "Payment provider is not configured"

# Environments where a fake Stripe is acceptable; anywhere else a mock would hand real users
# checkout links that never charge or credit anything.
_MOCK_STRIPE_ENVS = frozenset({"local", "test"})


class UnconfiguredStripeClient(BaseStripeClient):
    """Stripe client for deployed environments missing STRIPE_SECRET_KEY: every call fails fast."""

    def _unavailable(self) -> ServiceUnavailableException:
        return ServiceUnavailableException(STRIPE_NOT_CONFIGURED_MESSAGE)

    async def create_customer(self, *, email: str, name: str | None, host_id: str) -> str:
        raise self._unavailable()

    async def customer_exists(self, customer_id: str) -> bool:
        raise self._unavailable()

    async def create_checkout_session(
        self,
        *,
        customer_id: str,
        mode: str,
        price_id: str | None,
        unit_amount_cents: int,
        product_name: str,
        success_url: str,
        cancel_url: str,
        metadata: dict[str, str],
        client_reference_id: str,
        idempotency_key: str | None = None,
        promotion_code_id: str | None = None,
    ) -> StripeCheckoutSession:
        raise self._unavailable()

    async def create_setup_intent(
        self, *, customer_id: str, metadata: dict[str, str]
    ) -> StripeSetupIntent:
        raise self._unavailable()

    async def retrieve_payment_method(self, payment_method_id: str) -> StripePaymentMethod:
        raise self._unavailable()

    async def list_payment_methods(self, *, customer_id: str) -> list[StripePaymentMethod]:
        raise self._unavailable()

    async def detach_payment_method(self, payment_method_id: str) -> None:
        raise self._unavailable()

    async def cancel_subscription(self, subscription_id: str) -> None:
        raise self._unavailable()

    async def schedule_subscription_price_change(
        self, subscription_id: str, price_id: str
    ) -> None:
        raise self._unavailable()

    async def retrieve_subscription_period(
        self, subscription_id: str
    ) -> tuple[datetime, datetime] | None:
        raise self._unavailable()

    async def set_subscription_cancel_at_period_end(
        self, subscription_id: str, *, cancel_at_period_end: bool = True
    ) -> None:
        raise self._unavailable()

    async def create_off_session_payment_intent(
        self,
        *,
        customer_id: str,
        payment_method_id: str,
        amount_cents: int,
        currency: str,
        metadata: dict[str, str],
        idempotency_key: str,
    ) -> StripePaymentIntent:
        raise self._unavailable()

    async def create_refund(
        self,
        *,
        payment_intent_id: str | None = None,
        charge_id: str | None = None,
        amount_cents: int | None = None,
        reason: str | None = None,
        idempotency_key: str,
    ) -> StripeRefundResult:
        raise self._unavailable()

    async def create_coupon(
        self,
        *,
        percent_off: Decimal | None = None,
        amount_off_cents: int | None = None,
        currency: str = "usd",
        duration: str = "once",
        duration_in_months: int | None = None,
        name: str | None = None,
        idempotency_key: str,
    ) -> StripeCouponResult:
        raise self._unavailable()

    async def create_promotion_code(
        self,
        *,
        coupon_id: str,
        code: str,
        max_redemptions: int,
        expires_at: datetime | None = None,
        active: bool = True,
        idempotency_key: str,
    ) -> StripePromotionCodeResult:
        raise self._unavailable()

    async def set_promotion_code_active(
        self,
        promotion_code_id: str,
        *,
        active: bool,
    ) -> None:
        raise self._unavailable()

    async def expire_checkout_session(self, session_id: str) -> None:
        raise self._unavailable()

    async def retrieve_checkout_session_status(self, session_id: str) -> str:
        raise self._unavailable()


_stripe_client: BaseStripeClient | None = None


def get_stripe_client() -> BaseStripeClient:
    """Return the singleton Stripe client for the current environment.

    - ENV=test: always MockStripeClient (pytest stays 100% offline).
    - ENV=local: live StripeClient when STRIPE_SECRET_KEY is set (Sandbox), else mock.
    - Deployed envs: live StripeClient, or UnconfiguredStripeClient (HTTP 503) without a key.
    """
    global _stripe_client
    if _stripe_client is None:
        settings = get_settings()
        if settings.env == "test":
            _stripe_client = MockStripeClient()
        elif not settings.stripe.is_live_configured:
            if settings.env in _MOCK_STRIPE_ENVS:
                _stripe_client = MockStripeClient()
            else:
                logger.error(
                    "STRIPE_SECRET_KEY is not set in ENV=%s; payment endpoints will return 503",
                    settings.env,
                )
                _stripe_client = UnconfiguredStripeClient()
        else:
            assert settings.stripe.secret_key is not None
            _stripe_client = StripeClient(
                secret_key=settings.stripe.secret_key,
                api_base_url=settings.stripe.api_base_url,
                timeout_seconds=settings.stripe.request_timeout_seconds,
            )
    return _stripe_client


def set_stripe_client(client: BaseStripeClient) -> None:
    """Override singleton Stripe client (used by pytest fixtures and offline harnesses)."""
    global _stripe_client
    _stripe_client = client


def reset_stripe_client() -> None:
    """Reset singleton Stripe client (used by tests when toggling settings)."""
    global _stripe_client
    _stripe_client = None


async def close_stripe_client() -> None:
    """Close pooled httpx.AsyncClient on live StripeClient during FastAPI shutdown."""
    global _stripe_client
    if isinstance(_stripe_client, StripeClient):
        await _stripe_client.aclose()
    _stripe_client = None
