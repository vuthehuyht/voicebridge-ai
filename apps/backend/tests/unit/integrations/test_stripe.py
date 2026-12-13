"""Unit tests for Stripe integration client and webhook HMAC-SHA256 verification."""

from __future__ import annotations

import hashlib
import hmac
import time
from datetime import UTC, datetime

import httpx
import pytest

from app.core.exceptions import BadRequestException, ServiceUnavailableException
from app.integrations.stripe import (
    STRIPE_NOT_CONFIGURED_MESSAGE,
    MockStripeClient,
    StripeClient,
    StripeResourceMissingError,
    UnconfiguredStripeClient,
    invoice_billing_period,
    invoice_cycle_price_id,
    verify_stripe_webhook_signature,
)


def _sign(payload: bytes, secret: str, timestamp: int | None = None) -> str:
    ts = int(time.time()) if timestamp is None else timestamp
    digest = hmac.new(secret.encode(), f"{ts}.".encode() + payload, hashlib.sha256).hexdigest()
    return f"t={ts},v1={digest}"


def test_verify_stripe_webhook_signature_valid() -> None:
    payload = b'{"id":"evt_1","type":"checkout.session.completed"}'
    secret = "whsec_test_secret_12345"
    now = 1_700_000_000
    header = _sign(payload, secret, timestamp=now)
    verify_stripe_webhook_signature(payload, header, secret, now_timestamp=now)


def test_verify_stripe_webhook_signature_rejects_missing_or_malformed() -> None:
    payload = b"{}"
    with pytest.raises(BadRequestException, match="Missing"):
        verify_stripe_webhook_signature(payload, None, "whsec_test")
    with pytest.raises(BadRequestException, match="Malformed"):
        verify_stripe_webhook_signature(payload, "invalid-header", "whsec_test")


def test_verify_stripe_webhook_signature_rejects_expired_or_tampered() -> None:
    payload = b'{"type":"invoice.paid"}'
    secret = "whsec_test_secret"
    now = 1_700_000_500

    stale_header = _sign(payload, secret, timestamp=now - 600)
    with pytest.raises(BadRequestException, match="tolerance"):
        verify_stripe_webhook_signature(
            payload, stale_header, secret, tolerance_seconds=300, now_timestamp=now
        )

    bad_sig_header = _sign(b'{"type":"tampered"}', secret, timestamp=now)
    with pytest.raises(BadRequestException, match="Invalid"):
        verify_stripe_webhook_signature(payload, bad_sig_header, secret, now_timestamp=now)


async def test_mock_stripe_client_lifecycle() -> None:
    client = MockStripeClient()
    customer_id = await client.create_customer(
        email="host@example.com", name="Host User", host_id="host_1"
    )
    assert customer_id.startswith("cus_mock_")

    session = await client.create_checkout_session(
        customer_id=customer_id,
        mode="payment",
        price_id="price_test",
        unit_amount_cents=1000,
        product_name="Starter Pack",
        success_url="http://localhost:3000/dashboard/billing?checkout=success",
        cancel_url="http://localhost:3000/dashboard/billing?checkout=cancel",
        metadata={"item_type": "pack"},
        client_reference_id="topup_1",
    )
    assert session.id.startswith("cs_test_mock_")
    assert "mock_stripe=1" in session.url

    setup_intent = await client.create_setup_intent(
        customer_id=customer_id, metadata={"host_id": "host_1"}
    )
    assert setup_intent.client_secret.startswith(setup_intent.id)

    pm = client.register_mock_card(customer_id, brand="mastercard", last4="5555")
    listed = await client.list_payment_methods(customer_id=customer_id)
    assert len(listed) == 1
    assert listed[0].last4 == "5555"

    pi = await client.create_off_session_payment_intent(
        customer_id=customer_id,
        payment_method_id=pm.id,
        amount_cents=1000,
        currency="usd",
        metadata={"host_id": "host_1"},
        idempotency_key="auto_1",
    )
    assert pi.status == "succeeded"

    client.set_fail_next_off_session(True)
    with pytest.raises(BadRequestException, match="declined"):
        await client.create_off_session_payment_intent(
            customer_id=customer_id,
            payment_method_id=pm.id,
            amount_cents=1000,
            currency="usd",
            metadata={"host_id": "host_1"},
            idempotency_key="auto_2",
        )

    await client.detach_payment_method(pm.id)
    assert await client.list_payment_methods(customer_id=customer_id) == []

    # Standard Stripe test payment method handles (pm_card_*) are accepted in offline mock mode
    visa_pm = await client.retrieve_payment_method("pm_card_visa")
    assert visa_pm.brand == "visa"
    assert visa_pm.last4 == "4242"

    mc_pm = await client.retrieve_payment_method("pm_card_mastercard")
    assert mc_pm.brand == "mastercard"

    with pytest.raises(BadRequestException, match="Invalid Stripe payment method"):
        await client.retrieve_payment_method("pm_unknown_123")


async def test_live_stripe_client_handles_success_4xx_5xx_and_transport_errors() -> None:
    def _handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/v1/customers":
            return httpx.Response(200, json={"id": "cus_live_123"})
        if request.url.path == "/v1/setup_intents":
            body = request.content.decode("utf-8")
            assert "payment_method_types" not in body
            assert "automatic_payment_methods%5Benabled%5D=true" in body
            return httpx.Response(
                200,
                json={
                    "id": "seti_live_1",
                    "client_secret": "seti_live_1_secret_abc",
                    "status": "requires_payment_method",
                },
            )
        if request.url.path == "/v1/payment_methods/pm_live_1":
            return httpx.Response(
                200,
                json={
                    "id": "pm_live_1",
                    "customer": "cus_live_123",
                    "card": {"brand": "visa", "last4": "4242", "exp_month": 10, "exp_year": 2031},
                },
            )
        if request.url.path == "/v1/payment_methods/pm_bad":
            return httpx.Response(400, json={"error": {"message": "No such payment_method"}})
        if request.url.path == "/v1/subscriptions/sub_ok":
            return httpx.Response(200, json={"id": "sub_ok", "cancel_at_period_end": True})
        if request.url.path == "/v1/subscriptions/sub_err":
            return httpx.Response(502, json={"error": {"message": "Upstream error"}})
        raise httpx.ConnectError("Network down", request=request)

    client = StripeClient(
        secret_key="sk_test_dummy",
        transport=httpx.MockTransport(_handler),
    )
    try:
        cid = await client.create_customer(email="a@b.com", name="A", host_id="h1")
        assert cid == "cus_live_123"

        si = await client.create_setup_intent(customer_id=cid, metadata={"host_id": "h1"})
        assert si.id == "seti_live_1"
        assert si.client_secret == "seti_live_1_secret_abc"

        pm = await client.retrieve_payment_method("pm_live_1")
        assert pm.customer_id == "cus_live_123"
        assert pm.last4 == "4242"

        with pytest.raises(BadRequestException, match="No such payment_method"):
            await client.retrieve_payment_method("pm_bad")

        await client.set_subscription_cancel_at_period_end("sub_ok", cancel_at_period_end=True)

        with pytest.raises(ServiceUnavailableException):
            await client.cancel_subscription("sub_err")

        with pytest.raises(ServiceUnavailableException):
            await client.detach_payment_method("pm_network_fail")
    finally:
        await client.aclose()


async def test_get_stripe_client_selects_live_sandbox_in_local_when_configured(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.core.config import Settings
    from app.integrations import stripe as stripe_mod

    stripe_mod.reset_stripe_client()
    try:
        # ENV=local without key -> MockStripeClient
        monkeypatch.setattr(
            stripe_mod,
            "get_settings",
            lambda: Settings(env="local", stripe_secret_key=None),
        )
        assert isinstance(stripe_mod.get_stripe_client(), MockStripeClient)
        stripe_mod.reset_stripe_client()

        # ENV=local with sandbox key -> live StripeClient
        monkeypatch.setattr(
            stripe_mod,
            "get_settings",
            lambda: Settings(env="local", stripe_secret_key="sk_test_sandbox_123"),
        )
        live_client = stripe_mod.get_stripe_client()
        assert isinstance(live_client, StripeClient)
        await stripe_mod.close_stripe_client()

        # ENV=test with key -> still MockStripeClient to keep pytest offline
        monkeypatch.setattr(
            stripe_mod,
            "get_settings",
            lambda: Settings(env="test", stripe_secret_key="sk_test_sandbox_123"),
        )
        assert isinstance(stripe_mod.get_stripe_client(), MockStripeClient)
    finally:
        await stripe_mod.close_stripe_client()


@pytest.mark.parametrize("env", ["dev", "staging", "production"])
async def test_get_stripe_client_never_mocks_in_deployed_envs(
    monkeypatch: pytest.MonkeyPatch, env: str
) -> None:
    """Deployed envs without a key must fail loudly instead of returning fake checkouts."""
    from app.core.config import Settings
    from app.integrations import stripe as stripe_mod

    # Deployed envs enforce real security settings, so build a valid non-local Settings.
    deployed = {
        "env": env,
        "jwt_secret_key": "x" * 48,
        "email_hash_pepper": "p" * 48,
        "cognito_user_pool_id": "ap-southeast-1_Abc123",
        "cognito_client_id": "abc123clientid",
        "cors_origins": ["https://app.example.com"],
        "cookie_secure": True,
    }

    stripe_mod.reset_stripe_client()
    try:
        monkeypatch.setattr(
            stripe_mod, "get_settings", lambda: Settings(**deployed, stripe_secret_key="  ")
        )
        assert isinstance(stripe_mod.get_stripe_client(), UnconfiguredStripeClient)
        stripe_mod.reset_stripe_client()

        monkeypatch.setattr(
            stripe_mod,
            "get_settings",
            lambda: Settings(**deployed, stripe_secret_key="sk_test_deployed_123"),
        )
        assert isinstance(stripe_mod.get_stripe_client(), StripeClient)
    finally:
        await stripe_mod.close_stripe_client()


async def test_unconfigured_stripe_client_fails_every_call_with_503() -> None:
    client = UnconfiguredStripeClient()
    calls = [
        client.create_customer(email="h@example.com", name=None, host_id="h1"),
        client.customer_exists("cus_1"),
        client.create_checkout_session(
            customer_id="cus_1",
            mode="payment",
            price_id=None,
            unit_amount_cents=1000,
            product_name="PACK_S",
            success_url="https://app.example.com/ok",
            cancel_url="https://app.example.com/cancel",
            metadata={},
            client_reference_id="ref",
        ),
        client.create_setup_intent(customer_id="cus_1", metadata={}),
        client.retrieve_payment_method("pm_1"),
        client.list_payment_methods(customer_id="cus_1"),
        client.detach_payment_method("pm_1"),
        client.cancel_subscription("sub_1"),
        client.set_subscription_cancel_at_period_end("sub_1"),
        client.create_off_session_payment_intent(
            customer_id="cus_1",
            payment_method_id="pm_1",
            amount_cents=1000,
            currency="usd",
            metadata={},
            idempotency_key="idem",
        ),
    ]
    for call in calls:
        with pytest.raises(ServiceUnavailableException, match=STRIPE_NOT_CONFIGURED_MESSAGE):
            await call


async def test_live_stripe_client_customer_exists_handles_missing_and_deleted() -> None:
    def _handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == "/v1/customers/cus_ok":
            return httpx.Response(200, json={"id": "cus_ok", "object": "customer"})
        if path == "/v1/customers/cus_deleted":
            return httpx.Response(200, json={"id": "cus_deleted", "deleted": True})
        if path == "/v1/customers/cus_mock_abc":
            return httpx.Response(
                404,
                json={
                    "error": {
                        "code": "resource_missing",
                        "param": "id",
                        "message": "No such customer: 'cus_mock_abc'",
                    }
                },
            )
        if path == "/v1/customers/cus_bad":
            return httpx.Response(400, json={"error": {"message": "Invalid request"}})
        raise AssertionError(f"unexpected path {path}")

    client = StripeClient(secret_key="sk_test_dummy", transport=httpx.MockTransport(_handler))
    try:
        assert await client.customer_exists("cus_ok") is True
        assert await client.customer_exists("cus_deleted") is False
        assert await client.customer_exists("cus_mock_abc") is False
        # Other 4xx errors are not masked as "missing"
        with pytest.raises(BadRequestException, match="Invalid request"):
            await client.customer_exists("cus_bad")
        # resource_missing stays a BadRequestException subclass for existing callers
        assert issubclass(StripeResourceMissingError, BadRequestException)
    finally:
        await client.aclose()


async def test_live_stripe_checkout_session_expires_after_minimum_window(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.integrations import stripe as stripe_mod

    captured: dict[str, str] = {}

    def _handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/v1/checkout/sessions"
        captured.update(dict(httpx.QueryParams(request.content.decode())))
        return httpx.Response(200, json={"id": "cs_1", "url": "https://checkout.stripe.test/cs_1"})

    monkeypatch.setattr(stripe_mod.time, "time", lambda: 1_800_000_000.4)
    client = StripeClient(secret_key="sk_test_dummy", transport=httpx.MockTransport(_handler))
    try:
        await client.create_checkout_session(
            customer_id="cus_1",
            mode="payment",
            price_id="price_1",
            unit_amount_cents=1000,
            product_name="PACK_S",
            success_url="https://app.example.com/ok",
            cancel_url="https://app.example.com/cancel",
            metadata={},
            client_reference_id="ref",
        )
    finally:
        await client.aclose()

    # Stripe rejects expires_at under 30 minutes after its own creation time, so the
    # window is that floor plus a margin for request latency and clock skew.
    assert stripe_mod.CHECKOUT_SESSION_TTL_SECONDS == 32 * 60
    assert captured["expires_at"] == str(1_800_000_000 + 32 * 60)


async def test_mock_stripe_customer_exists_respects_deleted_marker() -> None:
    client = MockStripeClient()
    cid = await client.create_customer(email="a@b.com", name=None, host_id="h1")
    assert await client.customer_exists(cid) is True
    client.mark_customer_deleted(cid)
    assert await client.customer_exists(cid) is False
    client.reset()
    assert await client.customer_exists(cid) is True


def test_basestripeclient_is_abstract_and_implemented_by_every_client() -> None:
    # The ABC contract makes a missing method fail at instantiation instead of mid-request.
    import inspect

    from app.integrations.stripe import (
        BaseStripeClient,
        MockStripeClient,
        StripeClient,
        UnconfiguredStripeClient,
    )

    with pytest.raises(TypeError):
        BaseStripeClient()  # type: ignore[abstract]
    for impl in (StripeClient, MockStripeClient, UnconfiguredStripeClient):
        assert issubclass(impl, BaseStripeClient)
        assert not inspect.isabstract(impl)


async def _mock_off_session_charge(client: MockStripeClient, key: str) -> str:
    intent = await client.create_off_session_payment_intent(
        customer_id="cus_idem",
        payment_method_id="pm_idem",
        amount_cents=1000,
        currency="usd",
        metadata={"transaction_id": key},
        idempotency_key=key,
    )
    return intent.status


async def test_mock_off_session_charge_replays_same_idempotency_key_without_recharging() -> None:
    client = MockStripeClient()

    first = await client.create_off_session_payment_intent(
        customer_id="cus_idem",
        payment_method_id="pm_idem",
        amount_cents=1000,
        currency="usd",
        metadata={},
        idempotency_key="autotopup_same",
    )
    replay = await client.create_off_session_payment_intent(
        customer_id="cus_idem",
        payment_method_id="pm_idem",
        amount_cents=1000,
        currency="usd",
        metadata={},
        idempotency_key="autotopup_same",
    )

    assert replay == first
    assert list(client.off_session_intents) == ["autotopup_same"]


async def test_mock_off_session_timeout_after_charge_is_settled_by_replay() -> None:
    client = MockStripeClient()
    client.set_timeout_after_next_off_session_charge()

    # Stripe charged the card but the response never reached us.
    with pytest.raises(ServiceUnavailableException):
        await _mock_off_session_charge(client, "autotopup_lost")
    assert client.off_session_intents["autotopup_lost"].status == "succeeded"

    assert await _mock_off_session_charge(client, "autotopup_lost") == "succeeded"
    assert len(client.off_session_intents) == 1


async def test_mock_off_session_next_status_and_declines_replay_like_stripe() -> None:
    client = MockStripeClient()
    client.set_next_off_session_status("processing")
    assert await _mock_off_session_charge(client, "autotopup_slow") == "processing"
    assert await _mock_off_session_charge(client, "autotopup_next") == "succeeded"

    client.set_fail_next_off_session(True)
    with pytest.raises(BadRequestException, match="declined"):
        await _mock_off_session_charge(client, "autotopup_declined")
    # Stripe replays the stored error for a reused key instead of charging again.
    with pytest.raises(BadRequestException, match="declined"):
        await _mock_off_session_charge(client, "autotopup_declined")
    assert "autotopup_declined" not in client.off_session_intents

    client.reset()
    assert client.off_session_intents == {}


@pytest.mark.parametrize(
    ("status_code", "error"),
    [
        (429, {"type": "invalid_request_error", "code": "rate_limit", "message": "Too many"}),
        (409, {"type": "idempotency_error", "message": "Request in progress"}),
        (400, {"type": "idempotency_error", "message": "Keys must use the same parameters"}),
    ],
)
async def test_live_stripe_charge_with_unknown_outcome_is_retryable_not_a_decline(
    status_code: int, error: dict[str, str]
) -> None:
    # The original request under this key may already have charged the card, so these
    # must never look like a card decline (which settles the top-up as FAILED).
    client = StripeClient(
        secret_key="sk_test_dummy",
        transport=httpx.MockTransport(
            lambda _req: httpx.Response(status_code, json={"error": error})
        ),
    )
    try:
        with pytest.raises(ServiceUnavailableException):
            await client.create_off_session_payment_intent(
                customer_id="cus_live",
                payment_method_id="pm_live",
                amount_cents=1000,
                currency="usd",
                metadata={},
                idempotency_key="autotopup_live",
            )
    finally:
        await client.aclose()


async def test_live_stripe_card_decline_stays_a_bad_request() -> None:
    error = {"type": "card_error", "code": "card_declined", "message": "Your card was declined."}
    client = StripeClient(
        secret_key="sk_test_dummy",
        transport=httpx.MockTransport(lambda _req: httpx.Response(402, json={"error": error})),
    )
    try:
        with pytest.raises(BadRequestException, match="declined") as raised:
            await client.create_off_session_payment_intent(
                customer_id="cus_live",
                payment_method_id="pm_live",
                amount_cents=1000,
                currency="usd",
                metadata={},
                idempotency_key="autotopup_decline",
            )
        assert not isinstance(raised.value, ServiceUnavailableException)
    finally:
        await client.aclose()


async def test_live_stripe_payment_intent_without_status_is_not_treated_as_succeeded() -> None:
    client = StripeClient(
        secret_key="sk_test_dummy",
        transport=httpx.MockTransport(lambda _req: httpx.Response(200, json={"id": "pi_live"})),
    )
    try:
        intent = await client.create_off_session_payment_intent(
            customer_id="cus_live",
            payment_method_id="pm_live",
            amount_cents=1000,
            currency="usd",
            metadata={},
            idempotency_key="autotopup_nostatus",
        )
        assert intent.status == "unknown"
    finally:
        await client.aclose()


def test_invoice_billing_period_reads_the_subscription_line_period() -> None:
    invoice = {
        "lines": {
            "data": [
                # A proration line for the old period comes before the new cycle's line.
                {"period": {"start": 1_764_547_200, "end": 1_765_000_000}},
                {"period": {"start": 1_767_225_600, "end": 1_769_904_000}},
            ]
        }
    }

    assert invoice_billing_period(invoice) == (
        datetime(2026, 1, 1, tzinfo=UTC),
        datetime(2026, 2, 1, tzinfo=UTC),
    )


@pytest.mark.parametrize(
    "invoice",
    [{}, {"lines": {"data": []}}, {"lines": {"data": [{"period": {"start": None}}]}}],
)
def test_invoice_billing_period_is_none_without_a_line_period(invoice: dict[str, object]) -> None:
    assert invoice_billing_period(invoice) is None


@pytest.mark.parametrize(
    "cycle_line",
    [
        # Before Stripe API 2025-03-31 the line carries `price`, after it `pricing.price_details`.
        {"price": {"id": "price_pro"}},
        {"pricing": {"price_details": {"price": "price_pro"}}},
    ],
)
def test_invoice_cycle_price_id_reads_the_cycle_line_in_both_api_shapes(
    cycle_line: dict[str, object],
) -> None:
    invoice = {
        "lines": {
            "data": [
                {"period": {"start": 1_764_547_200, "end": 1_765_000_000}, "price": {"id": "old"}},
                {"period": {"start": 1_767_225_600, "end": 1_769_904_000}, **cycle_line},
            ]
        }
    }

    assert invoice_cycle_price_id(invoice) == "price_pro"


@pytest.mark.parametrize(
    "invoice",
    [{}, {"lines": {"data": [{"period": {"start": 1, "end": 2}}]}}],
)
def test_invoice_cycle_price_id_is_none_without_a_priced_cycle_line(
    invoice: dict[str, object],
) -> None:
    assert invoice_cycle_price_id(invoice) is None


async def test_live_stripe_subscription_period_reads_both_api_shapes() -> None:
    # Before Stripe API 2025-03-31 the period sits on the subscription, after it on its items.
    bodies = {
        "/v1/subscriptions/sub_legacy": {
            "id": "sub_legacy",
            "current_period_start": 1_767_225_600,
            "current_period_end": 1_769_904_000,
        },
        "/v1/subscriptions/sub_items": {
            "id": "sub_items",
            "items": {
                "data": [
                    {"current_period_start": 1_767_225_600, "current_period_end": 1_769_904_000}
                ]
            },
        },
        "/v1/subscriptions/sub_none": {"id": "sub_none"},
    }
    client = StripeClient(
        secret_key="sk_test_dummy",
        transport=httpx.MockTransport(
            lambda request: httpx.Response(200, json=bodies[request.url.path])
        ),
    )
    expected = (datetime(2026, 1, 1, tzinfo=UTC), datetime(2026, 2, 1, tzinfo=UTC))
    try:
        assert await client.retrieve_subscription_period("sub_legacy") == expected
        assert await client.retrieve_subscription_period("sub_items") == expected
        assert await client.retrieve_subscription_period("sub_none") is None
    finally:
        await client.aclose()


async def test_mock_and_unconfigured_stripe_subscription_period() -> None:
    mock = MockStripeClient()
    period = (datetime(2026, 1, 1, tzinfo=UTC), datetime(2026, 2, 1, tzinfo=UTC))
    assert await mock.retrieve_subscription_period("sub_unknown") is None
    mock.subscription_periods["sub_known"] = period
    assert await mock.retrieve_subscription_period("sub_known") == period

    with pytest.raises(ServiceUnavailableException):
        await UnconfiguredStripeClient().retrieve_subscription_period("sub_x")


async def test_live_stripe_price_change_swaps_the_item_price_without_proration() -> None:
    posted: list[dict[str, str]] = []

    def _handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/v1/subscriptions/sub_down"
        if request.method == "GET":
            return httpx.Response(200, json={"id": "sub_down", "items": {"data": [{"id": "si_1"}]}})
        posted.append(dict(httpx.QueryParams(request.content.decode("utf-8"))))
        return httpx.Response(200, json={"id": "sub_down"})

    client = StripeClient(secret_key="sk_test_dummy", transport=httpx.MockTransport(_handler))
    try:
        await client.schedule_subscription_price_change("sub_down", "price_pro")
    finally:
        await client.aclose()

    # No proration: nothing is charged or credited now; the next renewal bills the new price.
    assert posted == [
        {
            "items[0][id]": "si_1",
            "items[0][price]": "price_pro",
            "proration_behavior": "none",
            "cancel_at_period_end": "false",
        }
    ]


async def test_mock_and_unconfigured_stripe_price_change() -> None:
    mock = MockStripeClient()
    await mock.schedule_subscription_price_change("sub_m", "price_pro")
    assert mock.price_changes == [("sub_m", "price_pro")]

    with pytest.raises(ServiceUnavailableException):
        await UnconfiguredStripeClient().schedule_subscription_price_change("sub_x", "price_y")


async def test_stripe_create_refund_live_mock_and_unconfigured() -> None:
    posted: list[tuple[str, dict[str, str]]] = []

    def _handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/v1/refunds"
        posted.append(
            (
                request.headers.get("Idempotency-Key", ""),
                dict(httpx.QueryParams(request.content.decode("utf-8"))),
            )
        )
        return httpx.Response(
            200,
            json={
                "id": "re_live_123",
                "status": "succeeded",
                "amount": 1900,
                "currency": "usd",
                "payment_intent": "pi_live_123",
            },
        )

    client = StripeClient(secret_key="sk_test_dummy", transport=httpx.MockTransport(_handler))
    try:
        res = await client.create_refund(
            payment_intent_id="pi_live_123",
            amount_cents=1900,
            reason="Customer requested refund",
            idempotency_key="adm_refund_1",
        )
    finally:
        await client.aclose()

    assert res.id == "re_live_123"
    assert res.status == "succeeded"
    assert res.amount_cents == 1900
    assert posted[0][0] == "adm_refund_1"
    assert posted[0][1]["payment_intent"] == "pi_live_123"
    assert posted[0][1]["amount"] == "1900"

    mock = MockStripeClient()
    r1 = await mock.create_refund(
        payment_intent_id="pi_mock_1",
        amount_cents=1000,
        reason="Duplicate check",
        idempotency_key="idem_1",
    )
    r2 = await mock.create_refund(
        payment_intent_id="pi_mock_1",
        amount_cents=1000,
        reason="Duplicate check",
        idempotency_key="idem_1",
    )
    assert r1 == r2
    assert r1.id.startswith("re_mock_")

    with pytest.raises(BadRequestException):
        await mock.create_refund(idempotency_key="missing_ref")

    with pytest.raises(ServiceUnavailableException):
        await UnconfiguredStripeClient().create_refund(
            payment_intent_id="pi_x",
            idempotency_key="unconf_1",
        )


async def test_stripe_coupon_promotion_code_and_locked_checkout_discount() -> None:
    from decimal import Decimal

    mock = MockStripeClient()
    coupon = await mock.create_coupon(
        percent_off=Decimal("20"),
        duration="once",
        name="VB SAVE20",
        idempotency_key="cpn_idem_1",
    )
    assert coupon.id.startswith("cpn_mock_")
    assert await mock.create_coupon(
        percent_off=Decimal("20"),
        duration="once",
        name="VB SAVE20",
        idempotency_key="cpn_idem_1",
    ) == coupon

    pcode = await mock.create_promotion_code(
        coupon_id=coupon.id,
        code="SAVE20",
        max_redemptions=10,
        idempotency_key="pcode_idem_1",
    )
    assert pcode.id.startswith("promo_mock_")
    assert pcode.active is True

    await mock.set_promotion_code_active(pcode.id, active=False)
    assert mock.promotion_codes["pcode_idem_1"].active is False

    session = await mock.create_checkout_session(
        customer_id="cus_1",
        mode="payment",
        price_id=None,
        unit_amount_cents=1000,
        product_name="Pack S",
        success_url="https://app.example.com/ok",
        cancel_url="https://app.example.com/cancel",
        metadata={"transaction_id": "tx_1"},
        client_reference_id="tx_1",
        promotion_code_id=pcode.id,
    )
    assert session.id.startswith("cs_test_mock_")
    assert mock.checkout_sessions[-1]["promotion_code_id"] == pcode.id

    with pytest.raises(ServiceUnavailableException):
        await UnconfiguredStripeClient().create_coupon(
            percent_off=Decimal("10"), idempotency_key="u1"
        )


async def test_live_stripe_client_coupon_promotion_code_and_locked_checkout() -> None:
    import json
    from decimal import Decimal
    from urllib.parse import parse_qs

    import httpx

    calls: list[tuple[str, str, dict[str, list[str]]]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = parse_qs(request.content.decode("utf-8"))
        calls.append((request.method, request.url.path, body))
        if request.url.path == "/v1/coupons":
            return httpx.Response(200, json={"id": "cpn_live_1"})
        if request.url.path == "/v1/promotion_codes":
            return httpx.Response(
                200,
                json={
                    "id": "promo_live_1",
                    "promotion": {"type": "coupon", "coupon": "cpn_live_1"},
                    "code": "SAVE20",
                    "active": True,
                },
            )
        if request.url.path == "/v1/promotion_codes/promo_live_1":
            return httpx.Response(200, json={"id": "promo_live_1", "active": False})
        if request.url.path == "/v1/checkout/sessions/cs_live_promo_1/expire":
            return httpx.Response(200, json={"id": "cs_live_promo_1", "status": "expired"})
        if request.url.path == "/v1/checkout/sessions/cs_live_paid_1/expire":
            return httpx.Response(
                400,
                json={"error": {"message": "Only Checkout Sessions with status open"}},
            )
        if request.url.path == "/v1/checkout/sessions/cs_live_paid_1":
            return httpx.Response(200, json={"id": "cs_live_paid_1", "status": "complete"})
        if request.url.path == "/v1/checkout/sessions":
            return httpx.Response(
                200,
                json={
                    "id": "cs_live_promo_1",
                    "url": "https://checkout.stripe.com/pay/cs_live_promo_1",
                    "customer": "cus_live_1",
                    "payment_status": "unpaid",
                },
            )
        return httpx.Response(404, json={"error": {"message": "Not found"}})

    client = StripeClient(secret_key="sk_test_live", transport=httpx.MockTransport(handler))
    try:
        coupon = await client.create_coupon(
            percent_off=Decimal("20"),
            duration="repeating",
            duration_in_months=3,
            name="VB SAVE20",
            idempotency_key="cpn_live_idem",
        )
        assert coupon.id == "cpn_live_1"
        assert calls[-1][2]["percent_off"] == ["20"]
        assert calls[-1][2]["duration"] == ["repeating"]
        assert calls[-1][2]["duration_in_months"] == ["3"]

        pcode = await client.create_promotion_code(
            coupon_id=coupon.id,
            code="save20",
            max_redemptions=50,
            expires_at=datetime(2030, 1, 1, tzinfo=UTC),
            active=True,
            idempotency_key="pcode_live_idem",
        )
        assert pcode.id == "promo_live_1"
        # Stripe 2025-09-30.clover removed the top-level `coupon` param on promotion codes.
        assert calls[-1][2]["promotion[type]"] == ["coupon"]
        assert calls[-1][2]["promotion[coupon]"] == ["cpn_live_1"]
        assert "coupon" not in calls[-1][2]
        assert calls[-1][2]["code"] == ["SAVE20"]
        assert calls[-1][2]["max_redemptions"] == ["50"]

        await client.set_promotion_code_active(pcode.id, active=False)
        assert calls[-1][1] == "/v1/promotion_codes/promo_live_1"
        assert calls[-1][2]["active"] == ["false"]

        session = await client.create_checkout_session(
            customer_id="cus_live_1",
            mode="payment",
            price_id=None,
            unit_amount_cents=1000,
            product_name="Pack S",
            success_url="https://app.example.com/ok",
            cancel_url="https://app.example.com/cancel",
            metadata={"transaction_id": "tx_live_1"},
            client_reference_id="tx_live_1",
            promotion_code_id=pcode.id,
        )
        assert session.id == "cs_live_promo_1"
        assert calls[-1][2]["discounts[0][promotion_code]"] == ["promo_live_1"]
        assert "allow_promotion_codes" not in calls[-1][2]

        await client.expire_checkout_session(session.id)
        assert calls[-1][:2] == ("POST", "/v1/checkout/sessions/cs_live_promo_1/expire")
        with pytest.raises(BadRequestException):
            await client.expire_checkout_session("cs_live_paid_1")
        assert await client.retrieve_checkout_session_status("cs_live_paid_1") == "complete"
        assert calls[-1][:2] == ("GET", "/v1/checkout/sessions/cs_live_paid_1")
    finally:
        await client.aclose()
    del json


async def test_mock_stripe_checkout_session_expire_lifecycle() -> None:
    client = MockStripeClient()
    session = await client.create_checkout_session(
        customer_id="cus_mock_exp",
        mode="payment",
        price_id=None,
        unit_amount_cents=1000,
        product_name="Pack",
        success_url="https://app.example.com/ok",
        cancel_url="https://app.example.com/cancel",
        metadata={},
        client_reference_id="tx_mock_exp",
    )
    assert await client.retrieve_checkout_session_status(session.id) == "open"
    await client.expire_checkout_session(session.id)
    assert await client.retrieve_checkout_session_status(session.id) == "expired"
    # Like Stripe, only an open session can be expired.
    with pytest.raises(BadRequestException):
        await client.expire_checkout_session(session.id)

    paid = await client.create_checkout_session(
        customer_id="cus_mock_exp",
        mode="payment",
        price_id=None,
        unit_amount_cents=1000,
        product_name="Pack",
        success_url="https://app.example.com/ok",
        cancel_url="https://app.example.com/cancel",
        metadata={},
        client_reference_id="tx_mock_paid",
    )
    client.mark_checkout_session_complete(paid.id)
    with pytest.raises(BadRequestException):
        await client.expire_checkout_session(paid.id)
    with pytest.raises(StripeResourceMissingError):
        await client.retrieve_checkout_session_status("cs_unknown")


async def test_unconfigured_stripe_client_rejects_checkout_session_expiry() -> None:
    client = UnconfiguredStripeClient()
    with pytest.raises(ServiceUnavailableException):
        await client.expire_checkout_session("cs_x")
    with pytest.raises(ServiceUnavailableException):
        await client.retrieve_checkout_session_status("cs_x")
