"""Domain error codes (plan.md §7.2). The API maps each code to an HTTP status and {error, message, detail}."""

from __future__ import annotations

HTTP_STATUS = {
    "VALIDATION_ERROR": 422,
    "NOT_FOUND": 404,
    "UNAUTHENTICATED": 401,  # an integration (webhook, chat callback) without a valid token or signature
    "FORBIDDEN_ROLE": 403,
    "APPROVAL_MISSING": 409,
    "INVALID_TRANSITION": 409,
    "RECENT_HUMAN_CHANGE": 409,
    "VERIFICATION_REQUIRED": 409,
    "CONTROLLER_CONFLICT": 409,
    "IDEMPOTENCY_KEY_REUSED": 409,
    "PLAN_SUPERSEDED": 409,  # an approval or execution names a plan version that an edit replaced
    "HOLD_ACTIVE": 409,  # a guard returned HOLD_UNTIL (e.g. an active deny sync window)
    "POLICY_REFUSED": 409,  # a hard refusal no approval can satisfy (kill switch, hard blast cap, quota, duplicate)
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


class ConcurrencyConflict(Exception):
    """AuditStore.append found a version other than expected_version: someone else appended first."""

    def __init__(self, stream_id: str, expected: int, actual: int) -> None:
        super().__init__(f"{stream_id}: expected version {expected}, found {actual}")
        self.stream_id, self.expected, self.actual = stream_id, expected, actual
