"""Domain error codes (plan.md §7.2). The API maps each code to an HTTP status and {error, message, detail}."""

from __future__ import annotations

HTTP_STATUS = {
    "VALIDATION_ERROR": 422,
    "NOT_FOUND": 404,
    "FORBIDDEN_ROLE": 403,
    "APPROVAL_MISSING": 409,
    "INVALID_TRANSITION": 409,
    "RECENT_HUMAN_CHANGE": 409,
    "VERIFICATION_REQUIRED": 409,
    "CONTROLLER_CONFLICT": 409,
    "IDEMPOTENCY_KEY_REUSED": 409,
    "DEGRADED_DEPENDENCY": 503,
}


class DomainError(Exception):
    def __init__(self, code: str, message: str, detail: str = "") -> None:
        if code not in HTTP_STATUS:
            raise ValueError(f"unknown error code {code}")
        super().__init__(message)
        self.code, self.message, self.detail = code, message, detail

    def body(self) -> dict[str, str]:
        return {"error": self.code, "message": self.message, "detail": self.detail}
