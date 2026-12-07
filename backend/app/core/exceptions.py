"""RFC 9457 Problem Details Exception Hierarchy & FastAPI Handlers."""

from __future__ import annotations

from typing import Any

from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.core.telemetry import get_correlation_id


class AppError(Exception):
    """Base RFC 9457 domain error."""

    def __init__(
        self,
        *,
        status_code: int,
        error_code: str,
        title: str,
        detail: str,
        extra: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(detail)
        self.status_code = status_code
        self.error_code = error_code
        self.title = title
        self.detail = detail
        self.extra = extra or {}


class AuthenticationError(AppError):
    def __init__(self, detail: str = "Invalid or expired authentication credentials.") -> None:
        super().__init__(
            status_code=status.HTTP_401_UNAUTHORIZED,
            error_code="auth_unauthorized",
            title="Authentication Failed",
            detail=detail,
        )


class AccountLockedError(AppError):
    def __init__(self, detail: str = "Account temporarily locked due to failed login attempts.") -> None:
        super().__init__(
            status_code=status.HTTP_423_LOCKED,
            error_code="auth_account_locked",
            title="Account Temporarily Locked",
            detail=detail,
        )


class PermissionDeniedError(AppError):
    def __init__(self, detail: str = "You do not have permission to perform this operation.") -> None:
        super().__init__(
            status_code=status.HTTP_403_FORBIDDEN,
            error_code="auth_forbidden",
            title="Insufficient Permissions",
            detail=detail,
        )


class ResourceNotFoundError(AppError):
    def __init__(self, detail: str = "The requested resource was not found.") -> None:
        super().__init__(
            status_code=status.HTTP_404_NOT_FOUND,
            error_code="resource_not_found",
            title="Resource Not Found",
            detail=detail,
        )


class ConflictStateError(AppError):
    def __init__(self, detail: str, error_code: str = "resource_conflict") -> None:
        super().__init__(
            status_code=status.HTTP_409_CONFLICT,
            error_code=error_code,
            title="Resource Conflict",
            detail=detail,
        )


class KillSwitchActiveError(AppError):
    def __init__(self, detail: str, human_contact: dict[str, str] | None = None) -> None:
        super().__init__(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            error_code="kill_switch_active",
            title="Assistant Temporarily Paused",
            detail=detail,
            extra={"human_contact": human_contact or {"label": "HR Service Desk"}},
        )


def _problem_response(
    *,
    request: Request,
    status_code: int,
    error_code: str,
    title: str,
    detail: str,
    extra: dict[str, Any] | None = None,
) -> JSONResponse:
    correlation_id = get_correlation_id()
    body: dict[str, Any] = {
        "type": f"https://hr-ai.vanguard.internal/errors/{error_code}",
        "title": title,
        "status": status_code,
        "detail": detail,
        "instance": str(request.url.path),
        "correlation_id": correlation_id,
        "error_code": error_code,
    }
    if extra:
        body.update(extra)
    return JSONResponse(
        status_code=status_code,
        content=body,
        headers={
            "Content-Type": "application/problem+json",
            "X-Correlation-ID": correlation_id,
        },
    )


def register_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    async def handle_app_error(request: Request, exc: AppError) -> JSONResponse:
        return _problem_response(
            request=request,
            status_code=exc.status_code,
            error_code=exc.error_code,
            title=exc.title,
            detail=exc.detail,
            extra=exc.extra,
        )

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        return _problem_response(
            request=request,
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            error_code="request_validation_failed",
            title="Request Validation Failed",
            detail="One or more request parameters failed schema validation.",
            extra={"errors": exc.errors()},
        )

    @app.exception_handler(Exception)
    async def handle_unexpected_error(request: Request, exc: Exception) -> JSONResponse:
        return _problem_response(
            request=request,
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            error_code="internal_server_error",
            title="Internal Server Error",
            detail="An unexpected server error occurred. Reference correlation_id when contacting support.",
        )
