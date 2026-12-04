"""Unit tests for Domain Exceptions & RFC 7807 Exception Handlers (app.core.exceptions)."""

from fastapi import APIRouter
from httpx import AsyncClient

from app.core.exceptions import (
    BadGatewayException,
    ConflictException,
    ForbiddenException,
    NotFoundException,
    PaymentRequiredException,
    TooManyRequestsException,
    UnauthorizedException,
)
from app.main import app

# Dummy test router to trigger each exception
dummy_router = APIRouter(prefix="/test-exceptions")


@dummy_router.get("/not-found")
async def trigger_not_found() -> None:
    raise NotFoundException("User not found", details={"userId": "123"})


@dummy_router.get("/conflict")
async def trigger_conflict() -> None:
    raise ConflictException("Email already registered")


@dummy_router.get("/unauthorized")
async def trigger_unauthorized() -> None:
    raise UnauthorizedException("Token expired")


@dummy_router.get("/forbidden")
async def trigger_forbidden() -> None:
    raise ForbiddenException("Account suspended")


@dummy_router.get("/forbidden-custom-code")
async def trigger_forbidden_custom_code() -> None:
    raise ForbiddenException(
        "Cooldown active",
        error_code="ACCOUNT_RE_REGISTRATION_COOLDOWN",
        details={"retryAfterSeconds": 604800},
    )


@dummy_router.get("/payment-required")
async def trigger_payment_required() -> None:
    raise PaymentRequiredException("Wallet balance depleted")


@dummy_router.get("/bad-gateway")
async def trigger_bad_gateway() -> None:
    raise BadGatewayException("Amazon Polly unavailable")


@dummy_router.get("/too-many-requests")
async def trigger_too_many_requests() -> None:
    raise TooManyRequestsException("Rate limit exceeded", details={"retryAfter": 60})


app.include_router(dummy_router)


async def test_not_found_exception_response(async_client: AsyncClient) -> None:
    response = await async_client.get("/test-exceptions/not-found")
    assert response.status_code == 404
    payload = response.json()
    assert payload["error"]["code"] == "NOT_FOUND"
    assert payload["error"]["message"] == "User not found"
    assert payload["error"]["details"] == {"userId": "123"}


async def test_conflict_exception_response(async_client: AsyncClient) -> None:
    response = await async_client.get("/test-exceptions/conflict")
    assert response.status_code == 409
    payload = response.json()
    assert payload["error"]["code"] == "RESOURCE_CONFLICT"
    assert payload["error"]["message"] == "Email already registered"


async def test_unauthorized_exception_response(async_client: AsyncClient) -> None:
    response = await async_client.get("/test-exceptions/unauthorized")
    assert response.status_code == 401
    payload = response.json()
    assert payload["error"]["code"] == "UNAUTHORIZED"


async def test_forbidden_exception_response(async_client: AsyncClient) -> None:
    response = await async_client.get("/test-exceptions/forbidden")
    assert response.status_code == 403
    payload = response.json()
    assert payload["error"]["code"] == "FORBIDDEN"


async def test_forbidden_exception_custom_error_code_response(async_client: AsyncClient) -> None:
    response = await async_client.get("/test-exceptions/forbidden-custom-code")
    assert response.status_code == 403
    payload = response.json()
    assert payload["error"]["code"] == "ACCOUNT_RE_REGISTRATION_COOLDOWN"
    assert payload["error"]["details"] == {"retryAfterSeconds": 604800}


async def test_payment_required_exception_response(async_client: AsyncClient) -> None:
    response = await async_client.get("/test-exceptions/payment-required")
    assert response.status_code == 402
    payload = response.json()
    assert payload["error"]["code"] == "INSUFFICIENT_FUNDS"


async def test_bad_gateway_exception_response(async_client: AsyncClient) -> None:
    response = await async_client.get("/test-exceptions/bad-gateway")
    assert response.status_code == 502
    payload = response.json()
    assert payload["error"]["code"] == "BAD_GATEWAY"


async def test_too_many_requests_exception_response(async_client: AsyncClient) -> None:
    response = await async_client.get("/test-exceptions/too-many-requests")
    assert response.status_code == 429
    payload = response.json()
    assert payload["error"]["code"] == "RATE_LIMIT_EXCEEDED"
    assert payload["error"]["details"] == {"retryAfter": 60}


def test_upgrade_required_and_custom_validation_error_code_responses() -> None:
    from app.core.exceptions import (
        UpgradeRequiredException,
        ValidationException,
        build_app_error_response,
    )

    upgrade_exc = UpgradeRequiredException(
        message="Upgrade to BUSINESS required",
        feature="allowAutoTopup",
        required_plan="BUSINESS",
        current_plan="PRO",
    )
    upgrade_resp = build_app_error_response(upgrade_exc)
    assert upgrade_resp.status_code == 403
    assert b"UPGRADE_REQUIRED" in upgrade_resp.body
    assert b"BUSINESS" in upgrade_resp.body

    val_exc = ValidationException(
        "Disposable email blocked",
        error_code="DISPOSABLE_EMAIL_BLOCKED",
        details={"domain": "mailinator.com"},
    )
    val_resp = build_app_error_response(val_exc)
    assert val_resp.status_code == 422
    assert b"DISPOSABLE_EMAIL_BLOCKED" in val_resp.body


def test_sanitize_validation_errors_strips_input_and_ctx() -> None:
    from app.core.exceptions.base import _sanitize_validation_errors

    raw = [
        {
            "type": "value_error",
            "loc": ("body", "password"),
            "msg": "Password is too weak",
            "input": "weakpassword1",
            "ctx": {"error": ValueError("weakpassword1")},
        }
    ]
    sanitized = _sanitize_validation_errors(raw)
    assert sanitized == [
        {
            "type": "value_error",
            "loc": ("body", "password"),
            "msg": "Password is too weak",
        }
    ]
