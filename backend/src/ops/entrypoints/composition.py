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


def _llm_chain() -> Any:
    from ops.adapters.reasoning.llm import ChainReasoning, LlmReasoning, LlmSettings

    # provider chain from the environment: LLM_* first, then LLM_FALLBACK_*, LLM_FALLBACK2_*, ... in order
    providers = [LlmReasoning(LlmSettings.from_env())]
    for prefix in ("LLM_FALLBACK_", "LLM_FALLBACK2_", "LLM_FALLBACK3_"):
        if os.environ.get(f"{prefix}BASE_URL"):
            providers.append(LlmReasoning(LlmSettings.from_env(prefix=prefix)))
    return providers[0] if len(providers) == 1 else ChainReasoning(providers)


LOCAL_DEFAULTS = {
    "SMOL_BASE_URL": "http://127.0.0.1:8081/v1",
    "SMOL_MODEL": "smollm-local",
    "SMOL_RESPONSE_FORMAT": "json_schema",
    "SMOL_SCHEMA_IN_PROMPT": "1",
    "SMOL_MAX_TOKENS": "512",
    "SMOL_TIMEOUT_SECONDS": "120",
}


def local_smol() -> Any:
    """SmolLM2 through a loopback llama.cpp server (SMOL_* settings). Local only: a non-loopback URL is refused, no
    hosted key is read and no hosted fallback provider is ever added, whatever else the environment holds."""
    from urllib.parse import urlparse

    from ops.adapters.reasoning.llm import LlmReasoning, LlmSettings

    env = {**LOCAL_DEFAULTS, **{k: v for k, v in os.environ.items() if k.startswith("SMOL_")}}
    env["SMOL_API_KEY"], env["SMOL_API_KEYS"] = "", ""
    s = LlmSettings.from_env(env, prefix="SMOL_")
    host = urlparse(s.base_url).hostname
    if host not in ("127.0.0.1", "localhost", "::1"):
        raise ReasoningUnavailable(f"local profile refuses a non-loopback model URL ({host!r})")
    return LlmReasoning(s)


def reasoning_adapter(name: str | None = None) -> Any:
    """Build the configured Reasoning adapter (config/adapters.yaml `reasoning`):
    `llm` | `rules` | `fault` | `laya_smol` (Laya + local SmolLM2, offline) | `laya_qwen` (Laya + hosted chain)."""
    load_dotenv()
    choice = name or str(config_yaml.load("adapters").get("reasoning", "rules"))
    if choice == "llm":
        return _llm_chain()
    if choice in ("laya_smol", "laya_qwen"):
        from ops.adapters.reasoning.hybrid import HybridReasoning
        from ops.adapters.reasoning.laya import LayaTriage

        router = LayaTriage(os.environ.get("LAYA_BASE_URL", "http://127.0.0.1:8092"))
        model = local_smol() if choice == "laya_smol" else _llm_chain()
        return HybridReasoning(router, model, name=choice)
    if choice == "rules":
        from ops.adapters.reasoning.rules import RulesReasoning

        return RulesReasoning()
    if choice == "fault":
        from ops.adapters.reasoning.fault import FaultReasoning

        return FaultReasoning(FIXTURES_DIR / "agentic" / "llm-faults.json")
    raise ReasoningUnavailable(f"unknown reasoning adapter {choice!r} (llm | rules | fault | laya_smol | laya_qwen)")


def guardrail_policy() -> GuardrailPolicy:
    return GuardrailPolicy.from_config(config_yaml.load("policy"))


def budget_ledger(started_at: float | None = None) -> BudgetLedger:
    return BudgetLedger(
        BudgetLimits.from_config(config_yaml.load("policy")["budgets"]),
        started_at=time.monotonic() if started_at is None else started_at,
    )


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


def build_case(
    dataset: str, run_id: str, incident_id: str | None = None, source: str | None = None, live: Any = None
) -> Case:
    """Dataset -> Correlate-stage case (evidence, findings, candidates, fits) from the fixture file or the live
    Prometheus/Loki/Tempo stack (`source`, default from config/adapters.yaml)."""
    from ops.adapters.fixture import datasets

    src = source or telemetry_source()
    bundle = (live or live_telemetry()).load(dataset) if src == "live" else datasets.load(dataset)
    return assemble_case(bundle, run_id=run_id, directory=directory(), tuning=tuning(), incident_id=incident_id)


def llm_chain() -> list[dict[str, Any]]:
    """The configured provider chain: model, host and key-pool size per provider. Never a key."""
    load_dotenv()
    from ops.adapters.reasoning.llm import LlmSettings

    out: list[dict[str, Any]] = []
    for prefix in ("LLM_", "LLM_FALLBACK_", "LLM_FALLBACK2_", "LLM_FALLBACK3_"):
        if not os.environ.get(f"{prefix}BASE_URL"):
            continue
        try:
            s = LlmSettings.from_env(prefix=prefix)
            out.append(
                {
                    "model": s.model,
                    "provider": s.base_url.split("//")[-1].split("/")[0],
                    "keys": len(s.keys),
                    "response_format": s.response_format,
                }
            )
        except ReasoningUnavailable as exc:
            out.append({"prefix": prefix, "error": str(exc)[:120]})
    return out


def llm_configured() -> bool:
    load_dotenv()
    return bool(os.environ.get("LLM_BASE_URL") and os.environ.get("LLM_MODEL"))
