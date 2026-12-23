"""Standard API error type and helpers.

Every error response has the shape {code, message, field_errors, request_id}.
"""

from __future__ import annotations

from typing import Any


class AppError(Exception):
    status_code = 400
    code = "bad_request"

    def __init__(
        self,
        message: str,
        *,
        code: str | None = None,
        field_errors: dict[str, str] | None = None,
        details: dict[str, Any] | None = None,
        status_code: int | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        if code:
            self.code = code
        if status_code:
            self.status_code = status_code
        self.field_errors = field_errors or {}
        self.details = details or {}


class Unauthorized(AppError):
    status_code = 401
    code = "unauthorized"


class Forbidden(AppError):
    status_code = 403
    code = "forbidden"


class NotFound(AppError):
    status_code = 404
    code = "not_found"


class Conflict(AppError):
    """Version conflict or invalid workflow transition."""

    status_code = 409
    code = "conflict"


class ValidationFailed(AppError):
    status_code = 422
    code = "validation_error"


class RateLimited(AppError):
    status_code = 429
    code = "rate_limited"


def invalid_transition(current: str, transition: str) -> Conflict:
    return Conflict(
        f"Transition '{transition}' is not allowed from status '{current}'.",
        code="invalid_transition",
    )


def version_conflict(expected: int, actual: int) -> Conflict:
    return Conflict(
        "This record was changed by someone else. Reload to see the latest version before retrying.",
        code="version_conflict",
        details={"expected_version": expected, "current_version": actual},
    )
