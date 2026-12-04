"""Deterministic Reasoning adapter (plan.md D10): the fallback when the LLM is down, and the `rules` column of the
Decision Diff. It turns the platform's own analyzer facts into the same step schema, so it meets the same validator.
It is labelled "not an AI demonstration" everywhere it appears."""

from __future__ import annotations

import json
from typing import Any

LABEL = "[rules fallback - not an AI demonstration]"


def _args() -> dict[str, Any]:
    return {
        k: None
        for k in (
            "selector",
            "start",
            "end",
            "step_s",
            "limit",
            "trace_id",
            "sources",
            "change_id",
            "candidate_id",
            "target",
            "field",
            "desired",
            "dry_run",
            "idempotency_key",
        )
    }


def _empty(step: str, summary: str) -> dict[str, Any]:
    return {
        "step": step,
        "tool": None,
        "args": _args(),
        "ranking": [],
        "plan": [],
        "intent": None,
        "claims": [],
        "question": "",
        "summary": f"{LABEL} {summary}"[:280],
        "injection": [],
    }


class RulesReasoning:
    name = "rules"
    roles = ("attributor",)  # deterministic attribution only: no tool triage, no self-critique

    def __init__(self) -> None:
        self.last_meta: dict[str, Any] = {}

    def step(self, context: dict[str, Any]) -> str:
        role = context.get("role", "attributor")
        self.last_meta = {
            "adapter": "rules",
            "ai": False,
            "label": "not an AI demonstration",
            "tokens": 0,
            "role": role,
        }
        if role == "planner":
            out = self._plan(context)
        elif role in ("attributor", "triage"):
            out = self._attribute(context)
        else:
            out = _empty("stop", "verifier: analyzer checks already applied in code")
        out["injection"] = [b["alias"] for b in context.get("untrusted") or [] if b.get("flagged")]
        return json.dumps(out, sort_keys=True)

    def _attribute(self, context: dict[str, Any]) -> dict[str, Any]:
        cands = [c for c in context.get("candidates") or [] if isinstance(c, dict)]
        viable = sorted(
            (
                c
                for c in cands
                if (c.get("analyzer") or {}).get("fit") not in ("contradicted", "none")
                and (c.get("analyzer") or {}).get("score", 0) > 0
            ),
            key=lambda c: (-(c["analyzer"].get("score") or 0), c["id"]),
        )
        if not viable:
            out = _empty("ask_operator", "no candidate fits the observed mechanism")
            out["question"] = str(
                context.get("question_hint")
                or "Which change or dependency should be investigated? No candidate fits the evidence."
            )
            return out
        out = _empty("propose_attribution", f"top candidate {viable[0]['id']} by mechanism score")
        for c in viable:
            a = c["analyzer"]
            out["ranking"].append(
                {
                    "candidate_id": c["id"],
                    "mechanism": a.get("mechanism") or "unknown",
                    "supporting": list(a.get("supporting") or []),
                    "contradicting": list(a.get("contradicting") or []),
                }
            )
            if a.get("supporting"):
                out["claims"].append(
                    {
                        "text": f"{c['id']}: {a.get('reason') or a.get('mechanism')}"[:400],
                        "kind": "mechanism",
                        "evidence_ids": list(a["supporting"])[:6],
                        "candidate_id": c["id"],
                    }
                )
        for c in cands:
            if c not in viable:
                a = c.get("analyzer") or {}
                out["claims"].append(
                    {
                        "text": f"{c['id']} ruled out: {a.get('reason') or 'no mechanism fit'}"[:400],
                        "kind": "ruled_out",
                        "evidence_ids": list(a.get("contradicting") or [])[:6],
                        "candidate_id": c["id"],
                    }
                )
        out["intent"] = "unclear"
        return out

    def _plan(self, context: dict[str, Any]) -> dict[str, Any]:
        options = context.get("plan_options") or []
        if not options:
            return _empty("ask_operator", "no plan option available")
        out = _empty("propose_plan", "least invasive ladder option for the confirmed mechanism")
        out["plan"] = [dict(options[0])]
        return out
