"""HTTP stand-in for the local Laya decision server (labelled: not the model). Returns the library's answer shape for
the `next_read` choice question; used by tests that exercise what code does with a Laya choice."""

from __future__ import annotations

import json

import httpx


def laya_stub(choice: str, seen: list | None = None) -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        if seen is not None:
            seen.append(body)
        opts = body["questions"]["next_read"]["criteria"]
        probs = {k: (0.9 if k == choice else 0.1 / max(1, len(opts) - 1)) for k in opts}
        return httpx.Response(
            200,
            json={
                "answers": {"next_read": {"choice": choice, "probabilities": probs}},
                "usage": {"input_tokens": 120, "output_tokens": 0, "truncated": False},
                "model": {"repo": "convaiinnovations/laya", "revision": "stub-revision", "library": "stub"},
            },
        )

    return httpx.MockTransport(handler)
