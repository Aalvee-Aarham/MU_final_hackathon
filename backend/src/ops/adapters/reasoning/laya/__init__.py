"""Laya adapter (step 8: Laya chooses the next read-only step; code validates and runs it).

Laya (`convaiinnovations/laya`, the pretrained classic English encoder; no fine-tuning) is a non-generative decision
model: one forward pass scores a fixed set of options. It runs in its own process (`scripts/laya_server.py`, loopback
only); this adapter only speaks HTTP to it, so the backend never imports torch.

Laya never writes a tool name, selector, ID or time. The application builds `read_options` (semantic key -> tool +
arguments) from the full case; Laya picks one key, or `ready` (stop reading) or `review` (ask a human). This adapter
copies the server-built call into the canonical triage step, which still goes through `guardrails.validate_step`.
Laya sees no free text (log bodies, commit messages): its state is a few sentences of counts and code facts.
"""

from __future__ import annotations

import hashlib
import json
import time
from typing import Any
from urllib.parse import urlparse

import httpx

from ops.domain.guardrails import TOOL_ARG_KEYS

from .. import ReasoningUnavailable

PROMPT_VERSION = "laya_triage_v1"
LOOPBACK = ("127.0.0.1", "localhost", "::1")
QUESTION = "Which single read-only evidence source should the investigator read next, before attributing a cause?"
STOP_OPTIONS = {
    "ready": "the evidence already collected decides the cause; stop reading",
    "review": "the evidence is contradictory or missing; ask a human before attributing",
}


def _sig(tool: Any, args: Any) -> str:
    clean = {k: v for k, v in (args or {}).items() if v is not None}
    return hashlib.sha256(json.dumps([tool, clean], sort_keys=True, default=str).encode()).hexdigest()[:16]


def render_state(context: dict[str, Any], done: list[str]) -> str:
    """A few sentences of counts and code facts (no free text): fits Laya's 512-token window with the options."""
    lines = []
    for f in (context.get("findings") or [])[:2]:
        lines.append(
            f"Failure: {f.get('mechanism')} on {f.get('caller') or '?'} -> {f.get('callee') or '?'} "
            f"(reporter={f.get('reporter')}, {f.get('strength')} signal)."
        )
    if not lines:
        lines.append("Failure: no failure signal found in the analysis window.")
    counts: dict[str, int] = {}
    for e in context.get("evidence") or []:
        counts[e.get("signal", "?")] = counts.get(e.get("signal", "?"), 0) + 1
    lines.append(
        "Evidence collected: " + (", ".join(f"{n} {s} records" for s, n in sorted(counts.items())) or "none") + "."
    )
    cands = context.get("candidates") or []
    fits = [c for c in cands if (c.get("analyzer") or {}).get("admissible")]
    best = max(((c.get("analyzer") or {}).get("fit") or "none" for c in fits), default="none", key=_fit_rank)
    lines.append(f"Change candidates: {len(cands)}, of which {len(fits)} can produce the failure (best fit: {best}).")
    gaps = [str(g)[:80] for g in (context.get("gaps") or [])[:3]]
    if gaps:
        lines.append("Gaps: " + "; ".join(gaps) + ".")
    lines.append("Already read: " + (", ".join(done) if done else "nothing") + ".")
    return " ".join(lines)


def _fit_rank(fit: str) -> int:
    return {"strong": 4, "weak": 3, "unknown": 2, "none": 1}.get(fit, 0)


class LayaTriage:
    """Reasoning port, triage role only. `last_meta` reports Laya's identity, choice and probabilities."""

    name = "laya"
    roles = ("triage",)
    uses_read_options = True

    def __init__(self, base_url: str, *, timeout_s: float = 20.0, transport: httpx.BaseTransport | None = None):
        host = urlparse(base_url).hostname
        if host not in LOOPBACK:
            raise ReasoningUnavailable(f"Laya must run on loopback, not {host!r}")
        self.base_url = base_url.rstrip("/")
        self._transport = transport
        self._client = httpx.Client(timeout=timeout_s, transport=transport)
        self.timeout_s = timeout_s
        self.last_meta: dict[str, Any] = {}
        self.identity: dict[str, Any] = {}

    def step(self, context: dict[str, Any]) -> str:
        if context.get("role") != "triage":
            raise ReasoningUnavailable(f"Laya serves the triage role only, not {context.get('role')!r}")
        options: dict[str, dict[str, Any]] = dict(context.get("read_options") or {})
        read = {_sig(t.get("tool"), t.get("args")) for t in context.get("tool_results") or []}
        done = [k for k, o in options.items() if _sig(o["tool"], o["args"]) in read]
        remaining = {k: o for k, o in options.items() if k not in done}
        criteria = {k: str(o.get("about") or k)[:120] for k, o in remaining.items()} | STOP_OPTIONS
        state = render_state(context, done)
        started = time.perf_counter()
        try:
            r = self._client.post(
                f"{self.base_url}/v1/decide",
                json={
                    "state": state,
                    "questions": {"next_read": {"type": "choice", "instructions": QUESTION, "criteria": criteria}},
                },
            )
            r.raise_for_status()
            doc = r.json()
            ans = doc["answers"]["next_read"]
            choice = str(ans["choice"])
        except (httpx.HTTPError, KeyError, TypeError, ValueError) as exc:
            self.last_meta = {"adapter": "laya", "ai": False, "error": f"{type(exc).__name__}: {str(exc)[:160]}"}
            raise ReasoningUnavailable(f"laya unavailable: {type(exc).__name__}: {str(exc)[:160]}") from exc
        self.identity = dict(doc.get("model") or {})
        probs = {k: round(float(v), 4) for k, v in (ans.get("probabilities") or {}).items()}
        args = dict.fromkeys(TOOL_ARG_KEYS)
        if choice in remaining:
            opt = remaining[choice]
            args.update(opt["args"])
            step = {"step": "tool_call", "tool": opt["tool"], "args": args, "question": ""}
        elif choice == "review":
            step = {
                "step": "ask_operator",
                "tool": None,
                "args": args,
                "question": "Laya routed triage to review: the evidence may be contradictory or missing.",
            }
        else:  # "ready", or a key that is no longer on offer
            step = {"step": "stop", "tool": None, "args": args, "question": ""}
        step["summary"] = f"Laya chose {choice} (p={probs.get(choice, 0):.2f}) from {sorted(criteria)}"[:280]
        usage = doc.get("usage") or {}
        self.last_meta = {
            "adapter": "laya",
            "ai": True,  # a real pretrained model made this choice (non-generative: no tokens generated)
            "model": f"{self.identity.get('repo', 'laya')}@{str(self.identity.get('revision', '?'))[:12]}",
            "runtime": self.identity.get("library"),
            "provider_host": urlparse(self.base_url).netloc,
            "prompt_version": PROMPT_VERSION,
            "latency_ms": round((time.perf_counter() - started) * 1000),
            "tokens": None,  # an encoder reads tokens but generates none; generative usage stays unknown, not zero
            "encoder_tokens": usage.get("input_tokens"),
            "state_truncated": bool(usage.get("truncated")),
            "laya": {"choice": choice, "probabilities": probs, "options": sorted(criteria)},
        }
        return json.dumps(step)

    def cancel(self) -> str:
        old, self._client = self._client, httpx.Client(timeout=self.timeout_s, transport=self._transport)
        old.close()
        return "laya: client closed (one forward pass, under a second)"

    def status(self) -> dict[str, Any]:
        try:
            r = self._client.get(f"{self.base_url}/health", timeout=3.0)
            return {"ok": r.status_code == 200, **(r.json().get("model") or {})}
        except (httpx.HTTPError, ValueError) as exc:
            return {"ok": False, "error": f"{type(exc).__name__}"}
