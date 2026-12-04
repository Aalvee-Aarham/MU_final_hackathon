"""Reasoning port adapters: llm (OpenAI-compatible, strict json_schema), rules (deterministic), fault (scenario R)."""
from __future__ import annotations

import json

import httpx
import pytest

from ops.adapters._resilience import CircuitBreaker
from ops.adapters.reasoning import ReasoningUnavailable
from ops.adapters.reasoning.fault import FaultReasoning
from ops.adapters.reasoning.llm import LlmReasoning, LlmSettings
from ops.adapters.reasoning.rules import RulesReasoning
from ops.domain.guardrails import provider_schema

CONTEXT = {
    "role": "attributor",
    "incident": {"id": "INC-1", "service": "payments-api"},
    "evidence": [{"alias": "E1", "signal": "metric", "summary": "503 UO at reporter=source"}],
    "untrusted": [{"alias": "E2", "text": "upstream connect error ... overflow"}],
    "candidates": [{"id": "C1", "target": "DestinationRule/ledger-service", "analyzer": {"score": 5,
                    "mechanism": "http1_pool_overflow", "supporting": ["E1"], "contradicting": []}}],
    "allowed_steps": ["propose_attribution"],
}


def _ok_body(content: str, usage: dict | None = None) -> dict:
    body = {"choices": [{"message": {"role": "assistant", "content": content}}]}
    if usage is not None:
        body["usage"] = usage
    return body


def test_llm_sends_strict_json_schema_and_returns_raw_text():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["auth"] = request.headers.get("authorization")
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json=_ok_body('{"step":"stop"}', {"prompt_tokens": 10, "completion_tokens": 5}))

    llm = LlmReasoning(LlmSettings(base_url="http://llm.test/v1", model="m", api_key="k", timeout_s=5),
                       transport=httpx.MockTransport(handler))
    raw = llm.step(CONTEXT)
    assert raw == '{"step":"stop"}'
    rf = seen["body"]["response_format"]
    assert rf["type"] == "json_schema" and rf["json_schema"]["strict"] is True
    assert rf["json_schema"]["schema"] == provider_schema("attributor")  # role-scoped, strict
    assert seen["url"].endswith("/chat/completions") and seen["auth"] == "Bearer k"
    assert "<untrusted id=\"E2\">" in seen["body"]["messages"][1]["content"]
    assert llm.last_meta["tokens"] == 15 and llm.last_meta["adapter"] == "llm"


def test_llm_reports_unknown_tokens_when_provider_omits_usage():
    llm = LlmReasoning(LlmSettings(base_url="http://llm.test/v1", model="m", api_key="k", timeout_s=5),
                       transport=httpx.MockTransport(lambda r: httpx.Response(200, json=_ok_body("{}"))))
    llm.step(CONTEXT)
    assert llm.last_meta["tokens"] is None


def test_llm_outage_opens_breaker_and_raises_unavailable():
    llm = LlmReasoning(LlmSettings(base_url="http://llm.test/v1", model="m", api_key="k", timeout_s=5),
                       transport=httpx.MockTransport(lambda r: httpx.Response(503, text="down")),
                       breaker=CircuitBreaker("llm", failure_threshold=2, reset_after_s=60))
    for _ in range(2):
        with pytest.raises(ReasoningUnavailable):
            llm.step(CONTEXT)
    with pytest.raises(ReasoningUnavailable, match="circuit open"):
        llm.step(CONTEXT)
    assert llm.status()["breaker"] == "open"


def test_llm_timeout_is_unavailable_not_a_crash():
    def handler(request):
        raise httpx.ReadTimeout("slow", request=request)

    llm = LlmReasoning(LlmSettings(base_url="http://llm.test/v1", model="m", api_key="k", timeout_s=1),
                       transport=httpx.MockTransport(handler))
    with pytest.raises(ReasoningUnavailable, match="timeout"):
        llm.step(CONTEXT)


def test_api_key_never_appears_in_meta():
    llm = LlmReasoning(LlmSettings(base_url="http://llm.test/v1", model="m", api_key="sk-secret", timeout_s=5),
                       transport=httpx.MockTransport(lambda r: httpx.Response(200, json=_ok_body("{}"))))
    llm.step(CONTEXT)
    assert "sk-secret" not in json.dumps(llm.last_meta) and "sk-secret" not in json.dumps(llm.status())


def test_rules_adapter_is_deterministic_and_labelled():
    rules = RulesReasoning()
    a, b = rules.step(CONTEXT), rules.step(CONTEXT)
    assert a == b
    out = json.loads(a)
    assert out["step"] == "propose_attribution" and out["ranking"][0]["candidate_id"] == "C1"
    assert "not an AI demonstration" in out["summary"]
    assert rules.last_meta["ai"] is False


def test_fault_adapter_replays_in_order_then_is_exhausted(tmp_path):
    p = tmp_path / "faults.json"
    p.write_text(json.dumps({"outputs": [{"id": "F1", "raw": "{bad"}, {"id": "F2", "raw": "{}"}]}))
    f = FaultReasoning(p)
    assert f.step(CONTEXT) == "{bad" and f.last_meta["fault_id"] == "F1"
    assert f.step(CONTEXT) == "{}"
    with pytest.raises(ReasoningUnavailable, match="exhausted"):
        f.step(CONTEXT)


def test_llm_timeout_is_not_retried_a_slow_model_must_not_double_the_wait():
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(1)
        raise httpx.ReadTimeout("slow", request=request)

    llm = LlmReasoning(LlmSettings(base_url="http://llm.test/v1", model="m", api_key="", timeout_s=1),
                       transport=httpx.MockTransport(handler), retries=2)
    with pytest.raises(ReasoningUnavailable, match="timeout"):
        llm.step(CONTEXT)
    assert len(calls) == 1


def test_llm_transient_5xx_is_retried_within_the_budget():
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(1)
        if len(calls) == 1:
            return httpx.Response(503, text="busy")
        return httpx.Response(200, json=_ok_body('{"step":"stop"}'))

    llm = LlmReasoning(LlmSettings(base_url="http://llm.test/v1", model="m", api_key="", timeout_s=1),
                       transport=httpx.MockTransport(handler), retries=1)
    assert llm.step(CONTEXT) == '{"step":"stop"}' and len(calls) == 2
