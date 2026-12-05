"""Paired Cloud-OpsBench experiment (LOCAL EVALUATION, not an official leaderboard submission).

baseline : the benchmark's own skill-free ReAct agent (agents/cloudops_agent), unchanged.
gate     : the same agent, same model, same prompt, plus a code-enforced evidence gate on Submit: the Rank-1
           fault object must appear in an earlier tool observation and, for app/node objects, must have been
           inspected by a targeted tool call. Otherwise Submit is rejected with the reason (max 2 rejections).
           The gate reads only the agent's own history; it never reads labels or case metadata.

Both variants share one infrastructure wrapper: provider errors (429/5xx/timeouts) rotate to another API key and
retry instead of burning an agent step. Scoring uses the benchmark's evaluation.evaluate_case unchanged.

  run:   runtime/bench/.venv/Scripts/python -I tools/cloudopsbench/bench.py run --variant baseline \
             --model gemini-3.1-flash-lite --per-cat 5 --take 3 --workers 12
  score: runtime/bench/.venv/Scripts/python -I tools/cloudopsbench/bench.py score \
             --model gemini-3.1-flash-lite --per-cat 5 --take 3
"""

from __future__ import annotations

import argparse
import ast
import json
import random
import re
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
BENCH = REPO / "runtime" / "bench" / "Cloud-OpsBench"  # gitignored clone, see README "Public benchmark"
AGENT = BENCH / "agents" / "cloudops_agent"
RESULTS = REPO / "runtime" / "bench" / "results"
sys.path.insert(0, str(AGENT))

import evaluation as ev
import run as base_run
from harness import harness as hmod
from harness.hooks import HarnessHooks
from openai import OpenAI
from runtime.llm import ModelRunner

ENDPOINTS = {
    "gemini": ("https://generativelanguage.googleapis.com/v1beta/openai/", "GEMINI_API_KEYS"),
    "groq": ("https://api.groq.com/openai/v1", "GROQ_API_KEYS"),
}
SYSTEMS = ("boutique", "trainticket")
SEED = 20261205


# ---------------------------------------------------------------- keys + retrying runner (both variants)
def load_keys(var: str) -> list[str]:
    for line in (REPO / ".env").read_text(encoding="utf-8").splitlines():
        if line.startswith(f"{var}="):
            raw = line.split("=", 1)[1].strip().strip('"').strip("'")
            return [k.strip() for k in re.split(r"[,;\s]+", raw) if k.strip()]
    raise SystemExit(f"{var} not set in .env")


class KeyPool:
    def __init__(self, keys: list[str]):
        self.keys, self.i, self.cool, self.lock = keys, 0, {}, threading.Lock()

    def take(self) -> tuple[int, str]:
        with self.lock:
            for _ in range(len(self.keys) * 2):
                self.i = (self.i + 1) % len(self.keys)
                if self.cool.get(self.i, 0) <= time.time():
                    return self.i, self.keys[self.i]
            idx = min(self.cool, key=self.cool.get)
        time.sleep(max(0.0, self.cool[idx] - time.time()))
        return idx, self.keys[idx]

    def cooldown(self, idx: int, seconds: float) -> None:
        with self.lock:
            self.cool[idx] = time.time() + seconds


def scrub(text: str, keys: list[str]) -> str:
    for k in keys:
        text = text.replace(k, "[REDACTED]")
    return text


class RotatingRunner(ModelRunner):
    RETRYABLE = re.compile(r"429|rate|quota|exhausted|503|502|500|overloaded|timeout|timed out|unavailable|connection|failed to extract", re.IGNORECASE)

    FENCE = re.compile(r"\s*```[A-Za-z]*[ \t]*\n(.*?)\n?```\s*", re.DOTALL)

    def __init__(self, pool: KeyPool, stats: dict, **kw):
        super().__init__(api_key="unused", **kw)
        self.pool, self.stats = pool, stats

    def _extract_text(self, response) -> str:
        # Gemini's OpenAI-compatible endpoint sometimes turns the agent's plain-text "Action: X / Action Input: {...}"
        # into a native tool call with empty content. Rebuild the exact text protocol the harness parser expects.
        msg = response.choices[0].message if getattr(response, "choices", None) else None
        calls = getattr(msg, "tool_calls", None) if msg is not None else None
        if msg is not None and not msg.content and calls:
            self.stats["tool_call_rebuilt"] = self.stats.get("tool_call_rebuilt", 0) + 1
            name, args = calls[0].function.name.strip(), calls[0].function.arguments or "{}"
            return f"Action: {name} {args}" if "Action Input" in name else f"Action: {name}\nAction Input: {args}"
        return super()._extract_text(response)

    def _json_action_input(self, text: str) -> str:
        # format plumbing only: a Python-literal dict ({'k': 'v'}) as Action Input becomes the equivalent JSON
        m = re.search(r"(Action Input:\s*)(\{.*\})\s*$", text, re.DOTALL)
        if not m:
            return text
        try:
            json.loads(m.group(2))
            return text
        except ValueError:
            pass
        try:
            value = ast.literal_eval(m.group(2))
        except (ValueError, SyntaxError):
            return text
        if not isinstance(value, dict):
            return text
        self.stats["pydict_normalized"] = self.stats.get("pydict_normalized", 0) + 1
        return text[: m.start(2)] + json.dumps(value) + text[m.end(2):]

    def generate(self, prompt: str) -> dict:
        last = None
        for attempt in range(12):
            idx, key = self.pool.take()
            self.client = OpenAI(base_url=self.api_base, api_key=key, timeout=self.timeout, max_retries=0)
            try:
                out = super().generate(prompt)
                if not out.get("text"):
                    raise RuntimeError("empty model text")
                fenced = self.FENCE.fullmatch(out["text"])  # format plumbing only: one outer ``` fence
                if fenced:
                    self.stats["fence_stripped"] = self.stats.get("fence_stripped", 0) + 1
                    out["text"] = fenced.group(1).strip()
                out["text"] = self._json_action_input(out["text"])
                return out
            except Exception as exc:  # noqa: BLE001 - classified below, never swallowed silently
                msg = scrub(str(exc), self.pool.keys)
                last = msg
                self.stats["provider_errors"] = self.stats.get("provider_errors", 0) + 1
                if "404" in msg or "NotFound" in type(exc.__cause__ or exc).__name__:  # key lacks this model
                    self.pool.cooldown(idx, 10**9)
                    continue
                if not self.RETRYABLE.search(msg) and "empty model text" not in msg:
                    raise RuntimeError(msg) from None
                self.pool.cooldown(idx, 65 if re.search(r"429|quota|rate|exhausted", msg, re.IGNORECASE) else 10)
                time.sleep(min(2 + attempt, 8))
        raise RuntimeError(f"provider retries exhausted: {last}")


# ---------------------------------------------------------------- the method under test
class EvidenceGate(HarnessHooks):
    MAX_REJECTS = 2

    def after_action(self, state, step):
        if step.action_type != "submit" or step.error:
            return step
        rejects = int(state.metadata.get("gate_rejects", 0))
        if rejects >= self.MAX_REJECTS:
            return step
        problem = self.check(state, step.action_input or {})
        if not problem:
            return step
        state.metadata["gate_rejects"] = rejects + 1
        err = f"Evidence gate rejected Submit: {problem}"
        return replace(step, error=err, final_answer=None, observation=json.dumps({"error": err}))

    @staticmethod
    def check(state, payload: dict) -> str | None:
        preds = payload.get("top_3_predictions") or []
        top = preds[0] if preds and isinstance(preds[0], dict) else {}
        obj = str(top.get("fault_object", ""))
        kind, _, name = obj.partition("/")
        name = name.strip().lower()
        if not name:
            return "Rank-1 fault_object has no resource name."
        tools = [s for s in state.history if s.action_type == "tool" and not s.error]
        if not any(name in str(s.observation or "").lower() for s in tools):
            return f"no tool output collected so far mentions '{name}'. Gather direct evidence about {obj} first."
        if kind.strip().lower() in {"app", "node"} and not any(
            name in json.dumps(s.action_input or {}).lower() for s in tools
        ):
            return (
                f"{obj} was only seen in broad listings. Inspect it with a targeted tool call (its logs, events, YAML "
                f"or metrics) and confirm or rule out '{top.get('root_cause')}' before submitting."
            )
        return None


# ---------------------------------------------------------------- case selection, run, score
def sample_cases(per_cat: int, take: int = 0) -> list[tuple[str, str, Path]]:
    """Seeded sample of per_cat cases per category; take>0 keeps the first `take` of each (a fixed subset)."""
    rng = random.Random(SEED)
    picked = []
    for system in SYSTEMS:
        for cat_dir in sorted((BENCH / "benchmark" / system).iterdir()):
            cases = sorted((p for p in cat_dir.iterdir() if p.is_dir()), key=base_run.numeric_case_key)
            chosen = sorted(rng.sample(cases, min(per_cat, len(cases))), key=base_run.numeric_case_key)
            picked += [(system, cat_dir.name, c) for c in chosen[: take or None]]
    return picked


def cmd_run(a) -> None:
    base, var = ENDPOINTS[a.provider]
    keys = load_keys(var)
    pool = KeyPool([keys[int(i)] for i in a.keys.split(",")] if a.keys else keys)
    if a.variant == "gate":
        hmod.HarnessHooks = EvidenceGate  # CloudOpsHarness resolves this name at construction time
    save_root = RESULTS / a.variant
    cases = sample_cases(a.per_cat, a.take)
    stats: dict = {}
    print(f"[PLAN] variant={a.variant} model={a.model} cases={len(cases)} keys={len(pool.keys)} workers={a.workers}", flush=True)

    def one(item):
        system, cat, path = item
        cfg = {
            "model": {"model": a.model},
            "diagnosis": {"system": system, "fault_category": cat, "max_iterations": 20, "save_root": str(save_root)},
        }
        runner = RotatingRunner(pool, stats, model_name=a.model, provider="openai_compatible", api_base=base,
                                temperature=0.0, max_tokens=a.max_tokens, timeout=120)
        t0 = time.time()
        try:
            base_run.run_case(cfg, path, runner)
            status = "ok"
        except Exception as exc:  # noqa: BLE001 - recorded per case
            status = f"error: {scrub(str(exc), pool.keys)[:200]}"
        row = {"variant": a.variant, "model": a.model, "case": f"{system}/{cat}/{path.name}", "status": status,
               "wall_s": round(time.time() - t0, 1)}
        with (RESULTS / "runlog.jsonl").open("a", encoding="utf-8") as f:
            f.write(json.dumps(row) + "\n")
        print(json.dumps(row), flush=True)

    RESULTS.mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(a.workers) as ex:
        list(ex.map(one, cases[: a.limit] if a.limit else cases))
    print(f"[STATS] {stats}", flush=True)


def trace_cost(path: Path) -> tuple[int, int, int]:
    if not path.is_file():
        return 0, 0, 0
    d = json.loads(path.read_text(encoding="utf-8"))
    hist = d.get("steps") or []
    tin = sum(int(s.get("input_tokens") or 0) for s in hist)
    tout = sum(int(s.get("output_tokens") or 0) for s in hist)
    gate = sum(1 for s in hist if str(s.get("error") or "").startswith("Evidence gate"))
    return tin, tout, gate


def cmd_score(a) -> None:
    metrics = ["CA", "FA", "JRA", "MC", "EOC", "ECR", "EE", "steps", "RAR"]
    cases = sample_cases(a.per_cat, a.take)
    report = {"model": a.model, "per_cat": a.per_cat, "take": a.take, "seed": SEED, "n_cases": len(cases),
              "variants": {}}
    paired = {}
    for variant in a.variants:
        rows = []
        for system, cat, path in cases:
            label_root = BENCH / "process-label" / system / cat
            agent_root = RESULTS / variant / system / a.model / cat
            d = ev.evaluate_case(path.name, label_root, agent_root)
            tin, tout, gate = trace_cost(agent_root / path.name / f"{path.name}.json")
            rows.append({"case": f"{system}/{cat}/{path.name}", "ran": d.get("agent_case_exists"),
                         "error": d.get("error"), **{m: d["metrics"].get(m, 0.0) for m in metrics},
                         "tokens_in": tin, "tokens_out": tout, "gate_rejects": gate})
        ran = [r for r in rows if r["ran"]]
        summ = {"ran": len(ran), "selected": len(rows),
                **{m: round(sum(r[m] for r in ran) / len(ran), 4) if ran else None for m in metrics},
                "tokens_per_case": round(sum(r["tokens_in"] + r["tokens_out"] for r in ran) / len(ran)) if ran else None,
                "gate_rejects": sum(r["gate_rejects"] for r in ran)}
        for system in SYSTEMS:
            sr = [r for r in ran if r["case"].startswith(system + "/")]
            summ[system] = {"n": len(sr), **{m: round(sum(r[m] for r in sr) / len(sr), 4) if sr else None
                                             for m in ("CA", "FA", "JRA", "ECR")}}
        report["variants"][variant] = {"summary": summ, "cases": rows}
        paired[variant] = {r["case"]: r for r in ran}
    if len(a.variants) == 2:
        x, y = a.variants
        both = sorted(set(paired[x]) & set(paired[y]))
        report["paired"] = {
            "n_both_ran": len(both),
            **{m: {x: round(sum(paired[x][c][m] for c in both) / len(both), 4) if both else None,
                   y: round(sum(paired[y][c][m] for c in both) / len(both), 4) if both else None}
               for m in ("CA", "FA", "JRA", "ECR", "steps")},
            "JRA_wins_losses": [sum(paired[y][c]["JRA"] > paired[x][c]["JRA"] for c in both),
                                sum(paired[y][c]["JRA"] < paired[x][c]["JRA"] for c in both)],
        }
    out = RESULTS / f"score-{a.model}-k{a.per_cat}-t{a.take}.json"
    out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    for v, body in report["variants"].items():
        print(v, json.dumps(body["summary"]))
    if "paired" in report:
        print("paired", json.dumps(report["paired"]))
    print(f"report: {out}")


def main() -> None:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--variant", choices=["baseline", "gate"], required=True)
    r.add_argument("--provider", choices=list(ENDPOINTS), default="gemini")
    r.add_argument("--model", default="gemini-2.5-flash")
    r.add_argument("--per-cat", type=int, default=3)
    r.add_argument("--workers", type=int, default=4)
    r.add_argument("--limit", type=int, default=0)
    r.add_argument("--max-tokens", type=int, default=4096)
    r.add_argument("--keys", default="", help="comma-separated key indexes to use (default: all)")
    r.add_argument("--take", type=int, default=0, help="keep the first N of each category's sample")
    s = sub.add_parser("score")
    s.add_argument("--model", default="gemini-2.5-flash")
    s.add_argument("--per-cat", type=int, default=3)
    s.add_argument("--variants", nargs="+", default=["baseline", "gate"])
    s.add_argument("--take", type=int, default=0)
    a = ap.parse_args()
    cmd_run(a) if a.cmd == "run" else cmd_score(a)


if __name__ == "__main__":
    main()
