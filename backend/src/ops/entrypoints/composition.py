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
        from ops.adapters.reasoning.llm import ChainReasoning, LlmReasoning, LlmSettings

        # provider chain from the environment: LLM_* first, then LLM_FALLBACK_*, LLM_FALLBACK2_*, ... in order
        providers = [LlmReasoning(LlmSettings.from_env())]
        for prefix in ("LLM_FALLBACK_", "LLM_FALLBACK2_", "LLM_FALLBACK3_"):
            if os.environ.get(f"{prefix}BASE_URL"):
                providers.append(LlmReasoning(LlmSettings.from_env(prefix=prefix)))
        return providers[0] if len(providers) == 1 else ChainReasoning(providers)
    if choice == "rules":
        from ops.adapters.reasoning.rules import RulesReasoning

        return RulesReasoning()
    if choice == "fault":
        from ops.adapters.reasoning.fault import FaultReasoning

        return FaultReasoning(FIXTURES_DIR / "agentic" / "llm-faults.json")
    raise ReasoningUnavailable(f"unknown reasoning adapter {choice!r} (llm | rules | fault)")


def guardrail_policy() -> GuardrailPolicy:
    return GuardrailPolicy.from_config(config_yaml.load("policy"))


def mcp_tools() -> Any:
    """External read tools over MCP (config/adapters.yaml `mcp`), or None when no server is configured or
    CHABAGAN_MCP=off. Only tools allowlisted in policy.yaml tools.read are ever exposed."""
    import os

    from ops.adapters.mcp.toolbox import McpToolbox

    cfg = config_yaml.load("adapters").get("mcp") or {}
    if os.environ.get("CHABAGAN_MCP") == "off" or not cfg.get("servers"):
        return None
    allow = (config_yaml.load("policy").get("tools") or {}).get("read") or []
    return McpToolbox(cfg["servers"], allow, timeout=float(cfg.get("timeout_seconds", 15)))


def gitops() -> tuple[Any, Any]:
    """(GitOps, ControllerStatus) from config/adapters.yaml `gitops`; (None, None) = local bare repo per incident and
    simulated controller sync. Tokens come from the environment variables the config names, never from the file."""
    import os

    cfg = config_yaml.load("adapters").get("gitops") or {}
    git = controller = None
    if cfg.get("provider") == "github":
        from ops.adapters.remediation.github import GitHubRepo

        gh = cfg.get("github") or {}
        token = os.environ.get(str(gh.get("token_env") or "GITHUB_TOKEN"), "")
        if not gh.get("repo") or not token:
            raise ValueError("gitops.provider=github needs github.repo and the token in its token_env variable")
        git = GitHubRepo(
            str(gh["repo"]),
            token,
            base=str(gh.get("base") or "main"),
            api=str(gh.get("api") or "https://api.github.com"),
        )
    argo = cfg.get("argocd") or {}
    if argo.get("url"):
        from ops.adapters.remediation.argocd import ArgoCd

        controller = ArgoCd(
            str(argo["url"]),
            str(argo.get("app") or "infra-mesh"),
            os.environ.get(str(argo.get("token_env") or "ARGOCD_TOKEN"), ""),
        )
    return git, controller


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
