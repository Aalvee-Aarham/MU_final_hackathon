"""Reasoning port adapters: llm (OpenAI-compatible, strict json_schema), rules (deterministic), fault (scenario R)."""

from __future__ import annotations

import json
import time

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
    "candidates": [
        {
            "id": "C1",
            "target": "DestinationRule/ledger-service",
            "analyzer": {"score": 5, "mechanism": "http1_pool_overflow", "supporting": ["E1"], "contradicting": []},
        }
    ],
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

    llm = LlmReasoning(
        LlmSettings(base_url="http://llm.test/v1", model="m", api_key="k", timeout_s=5),
        transport=httpx.MockTransport(handler),
    )
    raw = llm.step(CONTEXT)
    assert raw == '{"step":"stop"}'
    rf = seen["body"]["response_format"]
    assert rf["type"] == "json_schema" and rf["json_schema"]["strict"] is True
    assert rf["json_schema"]["schema"] == provider_schema("attributor")  # role-scoped, strict
    assert seen["url"].endswith("/chat/completions") and seen["auth"] == "Bearer k"
    assert '<untrusted id="E2">' in seen["body"]["messages"][1]["content"]
    assert llm.last_meta["tokens"] == 15 and llm.last_meta["adapter"] == "llm"


def test_llm_reports_unknown_tokens_when_provider_omits_usage():
    llm = LlmReasoning(
        LlmSettings(base_url="http://llm.test/v1", model="m", api_key="k", timeout_s=5),
        transport=httpx.MockTransport(lambda r: httpx.Response(200, json=_ok_body("{}"))),
    )
    llm.step(CONTEXT)
    assert llm.last_meta["tokens"] is None


def test_llm_outage_opens_breaker_and_raises_unavailable():
    llm = LlmReasoning(
        LlmSettings(base_url="http://llm.test/v1", model="m", api_key="k", timeout_s=5),
        transport=httpx.MockTransport(lambda r: httpx.Response(503, text="down")),
        breaker=CircuitBreaker("llm", failure_threshold=2, reset_after_s=60),
    )
    for _ in range(2):
        with pytest.raises(ReasoningUnavailable):
            llm.step(CONTEXT)
    with pytest.raises(ReasoningUnavailable, match="circuit open"):
        llm.step(CONTEXT)
    assert llm.status()["breaker"] == "open"


def test_llm_timeout_is_unavailable_not_a_crash():
    def handler(request):
        raise httpx.ReadTimeout("slow", request=request)

    llm = LlmReasoning(
        LlmSettings(base_url="http://llm.test/v1", model="m", api_key="k", timeout_s=1),
        transport=httpx.MockTransport(handler),
    )
    with pytest.raises(ReasoningUnavailable, match="timeout"):
        llm.step(CONTEXT)


def test_hedged_step_takes_the_first_answer_and_a_slow_key_does_not_block_it():
    def handler(request):
        if request.headers["authorization"] == "Bearer k1":
            time.sleep(1.5)  # a slow / queued key
            return httpx.Response(200, json=_ok_body('{"from":"k1"}'))
        return httpx.Response(200, json=_ok_body('{"from":"' + request.headers["authorization"][7:] + '"}'))

    llm = LlmReasoning(
        LlmSettings(base_url="http://llm.test/v1", model="m", api_key="", api_keys=("k1", "k2", "k3", "k4"), hedge=2),
        transport=httpx.MockTransport(handler),
    )
    t = time.perf_counter()
    assert llm.step(CONTEXT) == '{"from":"k3"}'  # second hedge starts half-way through the pool
    assert time.perf_counter() - t < 1.0 and llm.last_meta["hedge"] == 2


def test_hedged_step_fails_closed_when_every_key_fails():
    llm = LlmReasoning(
        LlmSettings(base_url="http://llm.test/v1", model="m", api_key="", api_keys=("k1", "k2", "k3"), hedge=3),
        transport=httpx.MockTransport(lambda r: httpx.Response(503, text="down")),
    )
    with pytest.raises(ReasoningUnavailable):
        llm.step(CONTEXT)


def test_hedge_setting_from_env_defaults_to_one():
    env = {"LLM_BASE_URL": "http://x/v1", "LLM_MODEL": "m"}
    assert LlmSettings.from_env(env).hedge == 1
    assert LlmSettings.from_env({**env, "LLM_HEDGE": "3"}).hedge == 3


def test_api_key_never_appears_in_meta():
    llm = LlmReasoning(
        LlmSettings(base_url="http://llm.test/v1", model="m", api_key="sk-secret", timeout_s=5),
        transport=httpx.MockTransport(lambda r: httpx.Response(200, json=_ok_body("{}"))),
    )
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

    llm = LlmReasoning(
        LlmSettings(base_url="http://llm.test/v1", model="m", api_key="", timeout_s=1),
        transport=httpx.MockTransport(handler),
        retries=2,
    )
    with pytest.raises(ReasoningUnavailable, match="timeout"):
        llm.step(CONTEXT)
    assert len(calls) == 1


def test_key_pool_rotates_and_skips_a_rate_limited_key():
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        key = request.headers["authorization"]
        seen.append(key)
        if key == "Bearer k1":
            return httpx.Response(429, text="rate limited")
        return httpx.Response(200, json=_ok_body('<think>hmm</think>{"step":"stop"}'))

    llm = LlmReasoning(
        LlmSettings(base_url="http://llm.test/v1", model="m", api_key="", api_keys=("k1", "k2", "k3"), timeout_s=5),
        transport=httpx.MockTransport(handler),
    )
    assert llm.step(CONTEXT) == '{"step":"stop"}'  # k1 refused -> k2 answers; <think> stripped
    assert seen == ["Bearer k1", "Bearer k2"]
    llm.step(CONTEXT)
    assert seen[-1] == "Bearer k2"  # next call starts on k2 (round robin)
    assert "k2" not in json.dumps(llm.last_meta) and llm.last_meta["key_slot"] == "2/3"


def test_chain_falls_back_to_the_next_provider_and_records_why():
    from ops.adapters.reasoning.llm import ChainReasoning

    down = LlmReasoning(
        LlmSettings(base_url="http://a.test/v1", model="primary", api_key="k", timeout_s=1),
        transport=httpx.MockTransport(lambda r: httpx.Response(401, text="no")),
    )
    up = LlmReasoning(
        LlmSettings(base_url="http://b.test/v1", model="backup", api_key="k", timeout_s=1),
        transport=httpx.MockTransport(lambda r: httpx.Response(200, json=_ok_body("{}"))),
    )
    chain = ChainReasoning([down, up])
    assert chain.step(CONTEXT) == "{}"
    assert chain.last_meta["model"] == "backup" and "primary" in chain.last_meta["fallback_errors"][0]
    with pytest.raises(ReasoningUnavailable):
        ChainReasoning([down]).step(CONTEXT)


def test_llm_transient_5xx_is_retried_within_the_budget():
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(1)
        if len(calls) == 1:
            return httpx.Response(503, text="busy")
        return httpx.Response(200, json=_ok_body('{"step":"stop"}'))

    llm = LlmReasoning(
        LlmSettings(base_url="http://llm.test/v1", model="m", api_key="", timeout_s=1),
        transport=httpx.MockTransport(handler),
        retries=1,
    )
    assert llm.step(CONTEXT) == '{"step":"stop"}' and len(calls) == 2
