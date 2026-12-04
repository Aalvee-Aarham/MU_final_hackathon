"""Mechanism vocabulary (plan.md §8.3). The classifier and field semantics arrive with the mechanism table."""
from __future__ import annotations

from enum import StrEnum


class Mechanism(StrEnum):
    HTTP1_POOL_OVERFLOW = "http1_pool_overflow"
    HTTP2_STREAM_LIMIT = "http2_stream_limit"
    OUTLIER_FULL_EJECTION = "outlier_full_ejection"
    OUTLIER_PARTIAL_EJECTION = "outlier_partial_ejection"
    DEADLINE = "deadline"
    UPSTREAM_ERROR = "upstream_error"
    LOCAL_RATE_LIMIT = "local_rate_limit"
    RETRY_EXHAUSTION = "retry_exhaustion"
    CONNECTION_TERMINATION = "connection_termination"
    UNKNOWN = "unknown"


MECHANISM_NAMES = tuple(m.value for m in Mechanism)
