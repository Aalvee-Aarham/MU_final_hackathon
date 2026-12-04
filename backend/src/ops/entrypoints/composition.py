"""Composition helpers for stream-2 adapters (reasoning, guardrails). Reads config/*.yaml and the environment; the
domain and application layers only ever see the port shapes."""
from __future__ import annotations

import os
import time
from typing import Any

from ops.adapters import config_yaml
from ops.adapters.paths import FIXTURES_DIR
from ops.adapters.reasoning import ReasoningUnavailable
from ops.adapters.settings import load_dotenv
from ops.application.evidence import Case, Tuning, assemble_case
from ops.domain.guardrails import BudgetLedger, BudgetLimits, GuardrailPolicy
from ops.domain.topology import Directory


def reasoning_adapter(name: str | None = None) -> Any:
    """Build the configured Reasoning adapter: `llm` | `rules` | `fault` (config/adapters.yaml `reasoning`)."""
    load_dotenv()
    choice = name or str(config_yaml.load("adapters").get("reasoning", "rules"))
    if choice == "llm":
        from ops.adapters.reasoning.llm import LlmReasoning, LlmSettings
        return LlmReasoning(LlmSettings.from_env())
    if choice == "rules":
        from ops.adapters.reasoning.rules import RulesReasoning
        return RulesReasoning()
    if choice == "fault":
        from ops.adapters.reasoning.fault import FaultReasoning
        return FaultReasoning(FIXTURES_DIR / "agentic" / "llm-faults.json")
    raise ReasoningUnavailable(f"unknown reasoning adapter {choice!r} (llm | rules | fault)")


def guardrail_policy() -> GuardrailPolicy:
    return GuardrailPolicy.from_config(config_yaml.load("policy"))


def budget_ledger(started_at: float | None = None) -> BudgetLedger:
    return BudgetLedger(BudgetLimits.from_config(config_yaml.load("policy")["budgets"]),
                        started_at=time.monotonic() if started_at is None else started_at)


def max_attempts() -> int:
    """Bounded retry after a guard rejection (config/policy.yaml agent.max_consecutive_rejections)."""
    return int((config_yaml.load("policy").get("agent") or {}).get("max_consecutive_rejections", 2))


def directory() -> Directory:
    return Directory.from_config(config_yaml.load("topology"))


def tuning() -> Tuning:
    return Tuning.from_config(config_yaml.load("topology"))


def telemetry_source() -> str:
    """`live` when config/adapters.yaml routes metrics to prometheus (logs/traces follow), else `fixture`."""
    return "live" if str(config_yaml.load("adapters").get("metrics", "fixture")) == "prometheus" else "fixture"


def live_telemetry() -> Any:
    from ops.adapters.telemetry.live import LiveTelemetry
    return LiveTelemetry(dict(config_yaml.load("adapters").get("endpoints") or {}))


def build_case(dataset: str, run_id: str, incident_id: str | None = None, source: str | None = None,
               live: Any = None) -> Case:
    """Dataset -> Correlate-stage case (evidence, findings, candidates, fits) from the fixture file or the live
    Prometheus/Loki/Tempo stack (`source`, default from config/adapters.yaml)."""
    from ops.adapters.fixture import datasets
    src = source or telemetry_source()
    bundle = (live or live_telemetry()).load(dataset) if src == "live" else datasets.load(dataset)
    return assemble_case(bundle, run_id=run_id, directory=directory(), tuning=tuning(), incident_id=incident_id)


def llm_configured() -> bool:
    load_dotenv()
    return bool(os.environ.get("LLM_BASE_URL") and os.environ.get("LLM_MODEL"))
