#!/usr/bin/env python3
"""Experiment tooling: capture the Gemini comparator's resolved identity from raw provider responses.
Reads GEMINI_API_KEY from the root .env into memory only; writes sanitized response bodies (no headers, no key)."""
import json
import sys
import time
import urllib.request
from pathlib import Path

EXP = Path(__file__).resolve().parents[1]
REPO = EXP.parents[2]
MODEL = sys.argv[1] if len(sys.argv) > 1 else "gemini-3.5-flash"
key = next(line.split("=", 1)[1].strip().strip("\"'") for line in (REPO / ".env").read_text().splitlines()
           if line.startswith("GEMINI_API_KEY="))
out = EXP / "identity"
out.mkdir(exist_ok=True)


def call(name, url, body=None, headers=None):
    req = urllib.request.Request(url, data=json.dumps(body).encode() if body else None,
                                 headers={"Content-Type": "application/json", **(headers or {})})
    t0 = time.monotonic()
    try:
        with urllib.request.urlopen(req, timeout=90) as r:
            status, text = r.status, r.read().decode()
    except urllib.error.HTTPError as e:
        status, text = e.code, e.read().decode()
    except (TimeoutError, OSError) as e:
        status, text = None, f"{type(e).__name__}: {e}"
    text = text.replace(key, "[REDACTED]")
    doc = {"request": {"url": url.replace(key, "[REDACTED]"), "model_requested": MODEL,
                       "body": body}, "status": status, "latency_ms": round((time.monotonic() - t0) * 1000),
           "response": json.loads(text) if text.strip().startswith(("{", "[")) else text[:2000]}
    (out / f"gemini-{name}-{time.strftime('%H%M%S', time.gmtime())}.json").write_text(json.dumps(doc, indent=2))
    return doc


base = "https://generativelanguage.googleapis.com/v1beta"
meta = call("model-metadata", f"{base}/models/{MODEL}", headers={"x-goog-api-key": key})
oai = call("openai-compat-chat", f"{base}/openai/chat/completions",
           {"model": MODEL, "messages": [{"role": "user", "content": "Reply with the single word: ok"}],
            "max_tokens": 32}, headers={"Authorization": "Bearer " + key})
nat = call("native-generate", f"{base}/models/{MODEL}:generateContent",
           {"contents": [{"parts": [{"text": "Reply with the single word: ok"}]}]}, headers={"x-goog-api-key": key})
r = meta["response"] if isinstance(meta["response"], dict) else {}
print(json.dumps({"metadata_status": meta["status"], "metadata_name": r.get("name"), "metadata_version": r.get("version"),
                  "display": r.get("displayName"),
                  "oai_status": oai["status"], "oai_model": (oai["response"] or {}).get("model") if isinstance(oai["response"], dict) else None,
                  "native_status": nat["status"],
                  "native_modelVersion": (nat["response"] or {}).get("modelVersion") if isinstance(nat["response"], dict) else None}))
