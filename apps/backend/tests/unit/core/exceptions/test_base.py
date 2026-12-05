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


def test_base_exceptions_accept_custom_error_code() -> None:
    from app.core.exceptions.base import (
        BadRequestException,
        GoneException,
        ServiceUnavailableException,
        ValidationException,
    )

    cases = [
        (NotFoundException("msg", error_code="CUSTOM_NOT_FOUND"), "CUSTOM_NOT_FOUND"),
        (GoneException("msg", error_code="CUSTOM_GONE"), "CUSTOM_GONE"),
        (ConflictException("msg", error_code="CUSTOM_CONFLICT"), "CUSTOM_CONFLICT"),
        (UnauthorizedException("msg", error_code="CUSTOM_UNAUTH"), "CUSTOM_UNAUTH"),
        (ForbiddenException("msg", error_code="CUSTOM_FORBIDDEN"), "CUSTOM_FORBIDDEN"),
        (BadRequestException("msg", error_code="CUSTOM_BAD_REQ"), "CUSTOM_BAD_REQ"),
        (ValidationException("msg", error_code="CUSTOM_VALIDATION"), "CUSTOM_VALIDATION"),
        (BadGatewayException("msg", error_code="CUSTOM_GATEWAY"), "CUSTOM_GATEWAY"),
        (ServiceUnavailableException("msg", error_code="CUSTOM_UNAVAIL"), "CUSTOM_UNAVAIL"),
        (TooManyRequestsException("msg", error_code="CUSTOM_RATE"), "CUSTOM_RATE"),
        (PaymentRequiredException("msg", error_code="CUSTOM_PAY"), "CUSTOM_PAY"),
    ]
    for exc, expected_code in cases:
        assert exc.error_code == expected_code


def test_all_exported_domain_exceptions_define_unique_non_generic_error_codes() -> None:
    import importlib
    import inspect
    import pkgutil
    import re

    import app.core.exceptions as exc_pkg
    from app.core.exceptions.base import (
        AppException,
        BadRequestException,
        GoneException,
        ServiceUnavailableException,
        ValidationException,
    )

    base_classes = {
        AppException,
        BadGatewayException,
        BadRequestException,
        ConflictException,
        ForbiddenException,
        GoneException,
        NotFoundException,
        ServiceUnavailableException,
        TooManyRequestsException,
        UnauthorizedException,
        ValidationException,
        PaymentRequiredException,
    }
    generic_codes = {
        "INTERNAL_SERVER_ERROR",
        "BAD_GATEWAY",
        "BAD_REQUEST",
        "RESOURCE_CONFLICT",
        "FORBIDDEN",
        "GONE",
        "NOT_FOUND",
        "SERVICE_UNAVAILABLE",
        "RATE_LIMIT_EXCEEDED",
        "UNAUTHORIZED",
        "VALIDATION_ERROR",
        "INSUFFICIENT_FUNDS",
    }

    required_kwargs: dict[str, dict[str, object]] = {
        "ChallengeRequiredException": {"challenge_name": "NEW_PASSWORD_REQUIRED"},
        "RoomNotFoundException": {"message": "Room not found"},
        "RoomCapacityExceededException": {"max_listeners": 10},
        "PasscodeRateLimitedException": {"message": "Rate limited"},
        "ListenerLanguageNotEnabledException": {"message": "Language not enabled"},
        "InvalidRoomStateTransitionException": {"message": "Invalid state"},
        "RoomDurationLimitReachedException": {"message": "Duration limit"},
        "InsufficientCreditsToResumeException": {"message": "Insufficient credits"},
        "InsufficientCreditsToOpenRoomException": {"message": "Insufficient credits"},
        "UpgradeRequiredException": {"feature": "tts", "required_plan": "PRO"},
        "DuplicateTransactionException": {"message": "Duplicate tx"},
        "PlanNotFoundException": {"message": "Plan not found"},
        "AlreadySubscribedToPlanException": {"message": "Already subscribed"},
        "PlanDowngradeNotAvailableException": {"message": "Cannot downgrade"},
        "PlanStripePriceNotConfiguredException": {"plan_code": "PRO"},
        "CreditPackNotFoundException": {"message": "Pack not found"},
        "InsufficientWalletBalanceException": {"message": "Insufficient balance"},
    }

    discovered: dict[str, type[AppException]] = {}
    for module_info in pkgutil.iter_modules(exc_pkg.__path__):
        mod = importlib.import_module(f"{exc_pkg.__name__}.{module_info.name}")
        for attr_name, obj in inspect.getmembers(mod, inspect.isclass):
            if (
                issubclass(obj, AppException)
                and obj not in base_classes
                and obj.__module__ == mod.__name__
            ):
                discovered[attr_name] = obj

    assert discovered, "Expected domain exception subclasses across app.core.exceptions"
    exported = set(exc_pkg.__all__)
    missing_exports = set(discovered) - exported
    assert not missing_exports, f"Domain exceptions missing from __all__: {sorted(missing_exports)}"

    seen_codes: dict[str, str] = {}
    for name, obj in sorted(discovered.items()):
        instance = obj(**required_kwargs.get(name, {}))
        assert re.fullmatch(r"[A-Z][A-Z0-9_]*", instance.error_code), (
            f"{name} error_code {instance.error_code!r} must be UPPER_SNAKE_CASE"
        )
        assert instance.error_code not in generic_codes, (
            f"{name} must not inherit generic error_code {instance.error_code!r}"
        )
        assert instance.error_code not in seen_codes, (
            f"Duplicate error_code {instance.error_code!r} "
            f"on {name} and {seen_codes[instance.error_code]}"
        )
        seen_codes[instance.error_code] = name


async def test_429_response_includes_retry_after_header() -> None:
    from httpx import ASGITransport

    from app.core.exceptions.base import build_app_error_response

    resp_with_detail = build_app_error_response(
        TooManyRequestsException("Too fast", details={"retryAfter": 42})
    )
    assert resp_with_detail.status_code == 429
    assert resp_with_detail.headers["Retry-After"] == "42"

    resp_default = build_app_error_response(TooManyRequestsException("Too fast"))
    assert resp_default.status_code == 429
    assert resp_default.headers["Retry-After"] == "60"

    resp_bool = build_app_error_response(
        TooManyRequestsException("Too fast", details={"retryAfter": True})
    )
    assert resp_bool.headers["Retry-After"] == "60"

    # Also verify end-to-end through FastAPI app exception handler
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        api_resp = await client.get("/test-exceptions/too-many-requests")
    assert api_resp.status_code == 429
    assert api_resp.headers["Retry-After"] == "60"


async def test_unhandled_exception_returns_rfc7807_json_500() -> None:
    from fastapi import FastAPI
    from httpx import ASGITransport

    from app.core.exceptions.base import register_exception_handlers

    isolated_app = FastAPI()
    register_exception_handlers(isolated_app)

    @isolated_app.get("/boom")
    async def boom() -> None:
        raise RuntimeError("sensitive internal DB traceback")

    async with AsyncClient(
        transport=ASGITransport(app=isolated_app, raise_app_exceptions=False),
        base_url="http://test",
    ) as client:
        response = await client.get("/boom", headers={"Origin": "http://localhost:3000"})

    assert response.status_code == 500
    assert response.headers["content-type"].startswith("application/json")
    assert response.headers.get("access-control-allow-origin") == "http://localhost:3000"
    body = response.json()
    assert body["error"]["code"] == "INTERNAL_SERVER_ERROR"
    assert "sensitive internal DB traceback" not in body["error"]["message"]
