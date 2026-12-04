#!/usr/bin/env python3
"""Local Laya decision server (step 8 of the investigation: Laya chooses the next read-only step).

Runs in its own virtual environment (torch + laya), never inside the backend process, and binds to loopback only.
Wraps the pretrained classic English checkpoint `convaiinnovations/laya` (no fine-tuning, no `fit`, no calibration
on our data) behind one stdlib HTTP endpoint:

    POST /v1/decide  {"state": str|dict, "questions": {...}}  ->  {"answers": {...}, "usage": {...}, "model": {...}}
    GET  /health     ->  {"status": "ok", "model": {...}}

The response is the library's own answer shape (`choice`, `probabilities`, `prediction_set`, `abstain`, `route`).
The backend adapter (`ops.adapters.reasoning.laya`) maps the choice onto a server-built read-only tool call; Laya
never produces tool names, arguments or state changes.

Setup (once):
    uv venv runtime/laya/.venv --python 3.13
    uv pip install --python runtime/laya/.venv/bin/python torch --index-url https://download.pytorch.org/whl/cpu
    uv pip install --python runtime/laya/.venv/bin/python "laya==0.5.12"
Run:
    runtime/laya/.venv/bin/python scripts/laya_server.py --port 8092 --revision ed6524f5ce8961e6b8dbd25004fa9b8ac8e80ec5
"""

from __future__ import annotations

import argparse
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8092)
    ap.add_argument("--repo", default="convaiinnovations/laya")
    ap.add_argument("--revision", default=None, help="Hub revision (commit) to pin; default: cached/latest")
    ap.add_argument("--threads", type=int, default=4)
    args = ap.parse_args()
    if args.host not in ("127.0.0.1", "localhost", "::1"):
        raise SystemExit("refusing to bind a non-loopback address")

    import torch

    import laya

    torch.set_num_threads(args.threads)
    revision = args.revision or "unpinned"
    t0 = time.monotonic()
    # classic English encoder, at the pinned Hub revision (laya verifies the files it loads from the cache)
    agent = laya.load(args.repo, revision=args.revision, device="cpu", vegaml=False)
    identity = {
        "repo": args.repo,
        "revision": revision,
        "library": f"laya {laya.__version__}",
        "torch": torch.__version__,
        "device": "cpu",
        "threads": args.threads,
        "load_s": round(time.monotonic() - t0, 2),
    }
    lock = threading.Lock()  # one forward pass at a time (CPU)

    class Handler(BaseHTTPRequestHandler):
        def _send(self, code: int, doc: dict) -> None:
            body = json.dumps(doc).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self) -> None:  # noqa: N802 - http.server API
            if self.path == "/health":
                self._send(200, {"status": "ok", "model": identity})
            else:
                self._send(404, {"error": "not found"})

        def do_POST(self) -> None:  # noqa: N802 - http.server API
            if self.path != "/v1/decide":
                self._send(404, {"error": "not found"})
                return
            try:
                n = int(self.headers.get("Content-Length") or 0)
                if n > 64_000:
                    self._send(413, {"error": "request too large"})
                    return
                req = json.loads(self.rfile.read(n) or b"{}")
                state, questions = req.get("state"), req.get("questions")
                if not state or not isinstance(questions, dict) or not questions:
                    self._send(422, {"error": "state and questions are required"})
                    return
                started = time.monotonic()
                with lock:
                    out = agent.predict(state, questions)
                out = json.loads(json.dumps(out, default=str))
                out["model"] = identity
                out["latency_ms"] = round((time.monotonic() - started) * 1000, 1)
                self._send(200, out)
            except Exception as exc:  # noqa: BLE001 - report, never crash the server
                self._send(500, {"error": f"{type(exc).__name__}: {str(exc)[:300]}"})

        def log_message(self, format: str, *a: object) -> None:  # noqa: A002 - http.server API name
            print(f"{self.address_string()} {format % a}", flush=True)

    srv = ThreadingHTTPServer((args.host, args.port), Handler)
    print(json.dumps({"listening": f"http://{args.host}:{args.port}", **identity}), flush=True)
    srv.serve_forever()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
