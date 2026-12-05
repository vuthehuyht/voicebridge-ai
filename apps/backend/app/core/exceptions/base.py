"""Domain Exceptions and Global Exception Handlers.

Defines standardized, RFC 7807 compliant error schemas and FastAPI
middleware exception handlers for consistent API error responses.
"""

import logging
from collections.abc import Sequence
from typing import Any

from fastapi import FastAPI, Request, status
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.core.config import get_settings

logger = logging.getLogger(__name__)


class AppException(Exception):
    """Base application domain exception."""

    def __init__(
        self,
        message: str,
        status_code: int = status.HTTP_500_INTERNAL_SERVER_ERROR,
        error_code: str = "INTERNAL_SERVER_ERROR",
        details: dict[str, Any] | list[Any] | None = None,
        headers: dict[str, str] | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.error_code = error_code
        self.details = details or {}
        self.headers = dict(headers) if headers else None


class NotFoundException(AppException):
    """Resource not found (HTTP 404)."""

    def __init__(
        self,
        message: str = "Resource not found",
        details: dict[str, Any] | None = None,
        error_code: str = "NOT_FOUND",
    ) -> None:
        super().__init__(
            message=message,
            status_code=status.HTTP_404_NOT_FOUND,
            error_code=error_code,
            details=details,
        )


class GoneException(AppException):
    """Resource permanently ended or no longer available (HTTP 410)."""

    def __init__(
        self,
        message: str = "Resource is no longer available",
        details: dict[str, Any] | None = None,
        error_code: str = "GONE",
    ) -> None:
        super().__init__(
            message=message,
            status_code=status.HTTP_410_GONE,
            error_code=error_code,
            details=details,
        )


class ConflictException(AppException):
    """Resource conflict or duplicate key (HTTP 409)."""

    def __init__(
        self,
        message: str = "Resource conflict",
        details: dict[str, Any] | None = None,
        error_code: str = "RESOURCE_CONFLICT",
    ) -> None:
        super().__init__(
            message=message,
            status_code=status.HTTP_409_CONFLICT,
            error_code=error_code,
            details=details,
        )


class UnauthorizedException(AppException):
    """Authentication failed or token invalid (HTTP 401)."""

    def __init__(
        self,
        message: str = "Unauthorized",
        details: dict[str, Any] | None = None,
        error_code: str = "UNAUTHORIZED",
    ) -> None:
        super().__init__(
            message=message,
            status_code=status.HTTP_401_UNAUTHORIZED,
            error_code=error_code,
            details=details,
        )


class ForbiddenException(AppException):
    """Operation forbidden or insufficient permissions (HTTP 403)."""

    def __init__(
        self,
        message: str = "Forbidden",
        details: dict[str, Any] | None = None,
        error_code: str = "FORBIDDEN",
    ) -> None:
        super().__init__(
            message=message,
            status_code=status.HTTP_403_FORBIDDEN,
            error_code=error_code,
            details=details,
        )


class BadRequestException(AppException):
    """Malformed or invalid client request (HTTP 400)."""

    def __init__(
        self,
        message: str = "Bad request",
        details: dict[str, Any] | list[Any] | None = None,
        error_code: str = "BAD_REQUEST",
    ) -> None:
        super().__init__(
            message=message,
            status_code=status.HTTP_400_BAD_REQUEST,
            error_code=error_code,
            details=details,
        )


class ValidationException(AppException):
    """Business rule or input validation error (HTTP 422)."""

    def __init__(
        self,
        message: str = "Validation error",
        details: dict[str, Any] | list[Any] | None = None,
        error_code: str = "VALIDATION_ERROR",
    ) -> None:
        super().__init__(
            message=message,
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            error_code=error_code,
            details=details,
        )


class BadGatewayException(AppException):
    """Downstream cloud service failure (HTTP 502)."""

    def __init__(
        self,
        message: str = "Downstream service error",
        details: dict[str, Any] | None = None,
        error_code: str = "BAD_GATEWAY",
    ) -> None:
        super().__init__(
            message=message,
            status_code=status.HTTP_502_BAD_GATEWAY,
            error_code=error_code,
            details=details,
        )


class ServiceUnavailableException(AppException):
    """A required internal dependency is temporarily unavailable (HTTP 503)."""

    def __init__(
        self,
        message: str = "Service temporarily unavailable",
        details: dict[str, Any] | None = None,
        error_code: str = "SERVICE_UNAVAILABLE",
    ) -> None:
        super().__init__(
            message=message,
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            error_code=error_code,
            details=details,
        )


class TooManyRequestsException(AppException):
    """Rate limit exceeded (HTTP 429)."""

    def __init__(
        self,
        message: str = "Too many requests",
        details: dict[str, Any] | None = None,
        error_code: str = "RATE_LIMIT_EXCEEDED",
    ) -> None:
        super().__init__(
            message=message,
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            error_code=error_code,
            details=details,
        )


def build_app_error_response(exc: AppException) -> JSONResponse:
    """Build a standardized RFC 7807 JSONResponse from an AppException."""
    headers = dict(exc.headers) if exc.headers else {}
    if exc.status_code == status.HTTP_429_TOO_MANY_REQUESTS and "retry-after" not in {
        k.lower() for k in headers
    }:
        retry_after = exc.details.get("retryAfter") if isinstance(exc.details, dict) else None
        if (
            not isinstance(retry_after, bool)
            and isinstance(retry_after, (int, float))
            and retry_after > 0
        ):
            headers["Retry-After"] = str(max(1, int(retry_after)))
        else:
            headers["Retry-After"] = "60"

    return JSONResponse(
        status_code=exc.status_code,
        content={
            "error": {
                "code": exc.error_code,
                "message": exc.message,
                "details": exc.details,
            }
        },
        headers=headers or None,
    )


def _sanitize_validation_errors(errors: Sequence[Any]) -> list[dict[str, Any]]:
    """Strip raw user input and validator ctx so secrets (e.g. passwords) are never echoed."""
    sanitized: list[dict[str, Any]] = []
    for err in errors:
        if isinstance(err, dict):
            sanitized.append(
                {k: v for k, v in err.items() if k not in ("input", "ctx")}
            )
    return sanitized


def register_exception_handlers(app: FastAPI) -> None:
    """Register uniform RFC 7807 JSON error handlers on the FastAPI application."""

    @app.exception_handler(AppException)
    async def app_exception_handler(_request: Request, exc: AppException) -> JSONResponse:
        return build_app_error_response(exc)

    @app.exception_handler(RequestValidationError)
    async def validation_exception_handler(
        _request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            content={
                "error": {
                    "code": "VALIDATION_ERROR",
                    "message": "Invalid request parameters or payload",
                    "details": jsonable_encoder(_sanitize_validation_errors(exc.errors())),
                }
            },
        )

    @app.exception_handler(Exception)
    async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
        logger.exception(
            "Unhandled exception on %s %s: %s",
            request.method,
            request.url.path,
            exc,
        )
        headers: dict[str, str] = {}
        origin = request.headers.get("origin")
        if origin:
            allowed_origins = get_settings().app.cors_origins
            if "*" in allowed_origins or origin in allowed_origins:
                headers["Access-Control-Allow-Origin"] = origin
                headers["Access-Control-Allow-Credentials"] = "true"
                headers["Vary"] = "Origin"
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={
                "error": {
                    "code": "INTERNAL_SERVER_ERROR",
                    "message": "An unexpected error occurred. Please try again later.",
                    "details": {},
                }
            },
            headers=headers or None,
        )
