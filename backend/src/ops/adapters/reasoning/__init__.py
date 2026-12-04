"""Reasoning port adapters (plan.md D10): `llm` (OpenAI-compatible), `rules` (deterministic fallback, not an AI
demonstration) and `fault` (scenario R replay). Every adapter returns raw text; the application validates it with
`ops.domain.guardrails.validate_step` — no adapter is trusted, and no adapter has a bypass."""

from __future__ import annotations


class ReasoningUnavailable(Exception):
    """The adapter could not produce an output (outage, timeout, open breaker, exhausted replay)."""
