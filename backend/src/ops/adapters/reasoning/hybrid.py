"""Hybrid reasoning (the 18-step pipeline's model layer): Laya routes the read-only investigation (step 8) and a
generative model (local SmolLM2 through llama.cpp, or the hosted Qwen chain) serves predictions, the permuted
attribution vote and the explanation (steps 9-12). Both are real models; every output still goes through code.

If Laya is unavailable, triage falls back to the generative model, and that is recorded in the step's metadata
(`router_error`); it never falls through to another provider. A local profile is local only (see composition).
"""

from __future__ import annotations

from typing import Any

from . import ReasoningUnavailable


class HybridReasoning:
    roles = ("triage", "predictor", "proposer", "explainer")
    uses_read_options = True
    max_tool_steps = 3  # Laya reads at most three records; budget is left for steps 9-12 (12 steps in all)

    def __init__(self, router: Any, model: Any, *, name: str) -> None:
        self.router, self.model, self.name = router, model, name
        self.last_meta: dict[str, Any] = {}
        self.router_errors = 0

    def step(self, context: dict[str, Any]) -> str:
        note = None
        if context.get("role") == "triage" and self.router is not None:
            try:
                out = self.router.step(context)
                self.last_meta = {**self.router.last_meta, "component": "router"}
                return out
            except ReasoningUnavailable as exc:
                self.router_errors += 1
                note = str(exc)[:200]
        out = self.model.step(context)
        self.last_meta = {
            **(getattr(self.model, "last_meta", {}) or {}),
            "component": "model",
            **({"router_error": note} if note else {}),
        }
        return out

    def cancel(self) -> str:
        parts = []
        for c in (self.router, self.model):
            cancel = getattr(c, "cancel", None)
            if callable(cancel):
                parts.append(str(cancel()))
        return "; ".join(parts)

    def status(self) -> dict[str, Any]:
        def st(c: Any) -> Any:
            f = getattr(c, "status", None)
            return f() if callable(f) else None

        return {
            "profile": self.name,
            "router": st(self.router),
            "model": st(self.model),
            "router_errors": self.router_errors,
        }
