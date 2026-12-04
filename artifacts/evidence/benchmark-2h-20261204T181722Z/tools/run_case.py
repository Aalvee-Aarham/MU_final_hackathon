#!/usr/bin/env python3
"""Experiment tooling for the two-hour local vs Gemini pilot (not an application feature).

Runs ONE existing CLI command (`llm-smoke` or `attribute`) for one model under an isolated child environment, with a
90 s outer limit, archives the exact manifest it printed into <experiment>/<model>/<case>/, and appends one row to
<experiment>/index.jsonl. It never implements attribution itself; every number comes from the archived manifest.

usage: run_case.py <local|gemini|rules> <smoke|attribute> [dataset] [--tag primary|warmup|repeat] [--order N] [--loop]

Secrets: the Gemini key is read from the repository's root .env file into the child environment only; it is never
printed, written, or placed in recorded command text, and captured output is scrubbed for it.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

EXP = Path(__file__).resolve().parents[1]
REPO = EXP.parents[2]
BACKEND = REPO / "backend"
RUNTIME = REPO / "runtime" / "benchmark-2h" / EXP.name.removeprefix("benchmark-2h-")
OUTER_LIMIT_S = int(os.environ.get("BENCH_OUTER_S", "90"))  # plan: 90 s; a ledgered ruling may raise it for both
COMMON = {  # identical for both models (plan Task 2/3); response format may be switched for BOTH by a ledgered ruling
    "LLM_RESPONSE_FORMAT": os.environ.get("BENCH_RESPONSE_FORMAT", "json_schema"),
    "LLM_SCHEMA_IN_PROMPT": "1",
    "LLM_MAX_TOKENS": "768",
    "LLM_TIMEOUT_SECONDS": os.environ.get("BENCH_TIMEOUT_S", "45"),
    "LLM_REASONING_EFFORT": os.environ.get("BENCH_REASONING_EFFORT", ""),
}


def _dotenv_value(name: str) -> str:
    for line in (REPO / ".env").read_text(encoding="utf-8").splitlines():
        if line.strip().startswith(f"{name}="):
            return line.split("=", 1)[1].strip().strip('"').strip("'")
    return ""


def child_env(model: str) -> tuple[dict[str, str], list[str]]:
    env = {k: v for k, v in os.environ.items() if not re.match(r"^(LLM_|GROQ_|GEMINI_|OPENAI_|CHABAGAN_)", k)}
    env.update({"CHABAGAN_NO_DOTENV": "1", "CHABAGAN_CONFIG": str(RUNTIME / "config"), "PYTHONUNBUFFERED": "1"})
    secrets: list[str] = []
    if model == "rules":
        env["CHABAGAN_REASONING"] = "rules"
        return env, secrets
    env["CHABAGAN_REASONING"] = "llm"
    env.update(COMMON)
    for p in ("LLM_FALLBACK_", "LLM_FALLBACK2_", "LLM_FALLBACK3_"):  # no alternate provider in either run
        env[f"{p}BASE_URL"] = ""
    if model == "local":
        env.update({"LLM_BASE_URL": "http://127.0.0.1:8081/v1", "LLM_MODEL": "smollm-local", "LLM_API_KEY": "",
                    "LLM_API_KEYS": ""})
    elif model == "gemini":
        key = _dotenv_value("GEMINI_API_KEY")
        if not key:
            raise SystemExit("GEMINI_API_KEY is not set in .env")
        secrets.append(key)
        env.update({"LLM_BASE_URL": "https://generativelanguage.googleapis.com/v1beta/openai",
                    "LLM_MODEL": os.environ.get("BENCH_GEMINI_MODEL", "gemini-3.5-flash"),
                    "LLM_API_KEY": key, "LLM_API_KEYS": ""})
    else:
        raise SystemExit(f"unknown model {model}")
    return env, secrets


def scrub(text: str, secrets: list[str]) -> str:
    for s in secrets:
        if s:
            text = text.replace(s, "[REDACTED]")
    return re.sub(r"(gsk_|AIza)[A-Za-z0-9_\-]{8,}", "[REDACTED]", text)


def sha256(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def summarize(m: dict, command: str) -> dict:
    if command == "smoke":
        meta = m.get("meta") or {}
        return {"ok": m.get("ok"), "ai": meta.get("ai"), "adapter": meta.get("adapter"), "model": meta.get("model"),
                "tokens": meta.get("tokens"), "latency_ms": meta.get("latency_ms"),
                "rejected_layer": (m.get("verdict") or {}).get("layer"),
                "reason": str((m.get("verdict") or {}).get("reason") or "")[:300]}
    p = m.get("proposal") or {}
    traj = m.get("trajectory") or []
    steps = [{"role": t.get("role"), "adapter": t.get("adapter"), "ai": t.get("ai"), "accepted": t.get("accepted"),
              "rejected_layer": t.get("rejected_layer"), "stop_reason": t.get("stop_reason"),
              "duration_ms": t.get("duration_ms"), "tokens": t.get("tokens"), "model": t.get("model"),
              "attempts": [{k: a.get(k) for k in ("model", "provider_host", "outcome", "calls", "latency_ms")}
                           for a in t.get("provider_attempts") or []]} for t in traj]
    first = None
    for r in m.get("raw_outputs") or []:
        if r.get("adapter") != "llm":
            continue
        try:
            j = json.loads(r.get("text") or "")
        except (TypeError, ValueError):
            continue
        if isinstance(j, dict) and j.get("ranking"):
            first = j["ranking"][0].get("candidate_id")
    alias = {r.get("id"): r.get("change_ref") for r in [*(p.get("candidates") or []), *(p.get("ruled_out") or [])]}
    top = (p.get("candidates") or [{}])[0] if not p.get("declined") else {}
    return {"accepted": m.get("accepted"), "fallback_used": m.get("fallback_used"), "proposal_ai": p.get("ai"),
            "proposal_adapter": p.get("adapter"), "declined": p.get("declined"), "top_ref": top.get("change_ref"),
            "mechanism": top.get("mechanism"), "question": p.get("question"), "actions": m.get("actions"),
            "rejection": m.get("rejection"), "context_digest": m.get("context_digest"),
            "raw_first_choice_alias": first, "raw_first_choice_ref": alias.get(first) if first else None,
            "raw_outputs_n": len(m.get("raw_outputs") or []), "steps": steps}


def main() -> int:
    args = sys.argv[1:]
    model, command = args[0], args[1]
    dataset = args[2] if len(args) > 2 and not args[2].startswith("--") else "corrected/A"
    tag = args[args.index("--tag") + 1] if "--tag" in args else "primary"
    order = int(args[args.index("--order") + 1]) if "--order" in args else None
    loop = "--loop" in args
    env, secrets = child_env(model)
    if command == "smoke":
        cli = ["uv", "run", "python", "-m", "ops.entrypoints.cli", "llm-smoke", "--adapter", "llm"]
    else:
        cli = ["uv", "run", "python", "-m", "ops.entrypoints.cli", "attribute", dataset, "--adapter",
               "rules" if model == "rules" else "llm", "--source", "fixture", "--brief"] + (["--loop"] if loop else [])
    started_utc = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ")
    t0 = time.monotonic()
    proc = subprocess.Popen(cli, cwd=BACKEND, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                            start_new_session=True)
    timed_out = False
    try:
        out, _ = proc.communicate(timeout=OUTER_LIMIT_S)
    except subprocess.TimeoutExpired:
        timed_out = True
        os.killpg(proc.pid, signal.SIGTERM)  # only the experiment-owned CLI process group
        try:
            out, _ = proc.communicate(timeout=10)
        except subprocess.TimeoutExpired:
            os.killpg(proc.pid, signal.SIGKILL)
            out, _ = proc.communicate()
    wall_s = round(time.monotonic() - t0, 3)
    out = scrub(out or "", secrets)
    case_key = ("smoke" if command == "smoke" else dataset.replace("/", "__")) + ("" if tag == "primary" else f"--{tag}")
    if loop:
        case_key += "--loop"
    dest = EXP / model / case_key
    dest.mkdir(parents=True, exist_ok=True)
    (dest / "cli-output.txt").write_text(out, encoding="utf-8")
    m = re.findall(r"(?:evidence: |\"evidence_path\": \")(artifacts/evidence/[^\s\"]+/manifest\.json)", out)
    row = {"utc_start": started_utc, "model": model, "command": command, "dataset": dataset, "tag": tag,
           "order": order, "loop": loop, "cli": " ".join(cli), "exit": proc.returncode, "timed_out": timed_out,
           "wall_s": wall_s, "outer_limit_s": OUTER_LIMIT_S, "settings": {k: env.get(k) for k in ("LLM_BASE_URL", "LLM_MODEL", *COMMON)}
           if model != "rules" else {"CHABAGAN_REASONING": "rules"}}
    if m:
        src = REPO / m[-1]
        text = scrub(src.read_text(encoding="utf-8"), secrets)
        (dest / "manifest.json").write_text(text, encoding="utf-8")
        row.update({"manifest_original": m[-1], "manifest_archived": str((dest / "manifest.json").relative_to(REPO)),
                    "manifest_sha256": sha256(dest / "manifest.json")})
        row["result"] = summarize(json.loads(text), command)
    else:
        row["result"] = None
        row["note"] = "no manifest printed"
    with (EXP / "index.jsonl").open("a", encoding="utf-8") as f:
        f.write(json.dumps(row, default=str) + "\n")
    r = row.get("result") or {}
    print(json.dumps({k: row[k] for k in ("model", "dataset", "tag", "exit", "timed_out", "wall_s")}
                     | {k: r.get(k) for k in ("ok", "accepted", "fallback_used", "proposal_ai", "declined", "top_ref",
                                              "raw_first_choice_ref", "rejected_layer", "reason") if k in r}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
