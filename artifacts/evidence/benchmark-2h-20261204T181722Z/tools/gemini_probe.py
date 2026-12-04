#!/usr/bin/env python3
"""Experiment tooling: latency probe for the Gemini OpenAI-compatible endpoint (tiny prompt, no app code).
usage: gemini_probe.py <model> <reasoning_effort|-> ; key read from root .env into memory only; output sanitized."""
import json
import sys
import time
import urllib.request
from pathlib import Path

EXP = Path(__file__).resolve().parents[1]
REPO = EXP.parents[2]
model, effort = sys.argv[1], sys.argv[2]
key = next(line.split("=", 1)[1].strip().strip("\"'") for line in (REPO / ".env").read_text().splitlines()
           if line.startswith("GEMINI_API_KEY="))
body = {"model": model, "messages": [{"role": "user", "content": "Reply with the single word: ok"}], "max_tokens": 64}
if effort != "-":
    body["reasoning_effort"] = effort
req = urllib.request.Request("https://generativelanguage.googleapis.com/v1beta/openai/chat/completions",
                             data=json.dumps(body).encode(),
                             headers={"Content-Type": "application/json", "Authorization": "Bearer " + key})
t0 = time.monotonic()
try:
    with urllib.request.urlopen(req, timeout=120) as r:
        status, text = r.status, r.read().decode()
except urllib.error.HTTPError as e:
    status, text = e.code, e.read().decode()
except (TimeoutError, OSError) as e:
    status, text = None, f"{type(e).__name__}: {e}"
ms = round((time.monotonic() - t0) * 1000)
text = text.replace(key, "[REDACTED]")
doc = {"model": model, "reasoning_effort": effort, "status": status, "latency_ms": ms,
       "response": json.loads(text) if text.strip().startswith("{") else text[:1000]}
(EXP / "identity" / f"gemini-probe-{model}-{effort}-{time.strftime('%H%M%S', time.gmtime())}.json").write_text(
    json.dumps(doc, indent=2))
r = doc["response"] if isinstance(doc["response"], dict) else {}
ch = (r.get("choices") or [{}])[0]
print(json.dumps({"model": model, "effort": effort, "status": status, "latency_ms": ms, "resp_model": r.get("model"),
                  "finish": ch.get("finish_reason"), "content": (ch.get("message") or {}).get("content"),
                  "usage": r.get("usage"), "error": (r.get("error") or {}).get("message") if r else str(text)[:200]}))
