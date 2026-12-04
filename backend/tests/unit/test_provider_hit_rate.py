"""Per-provider hit rate for the LLM chain (issue #5 task 5): every attempt is recorded with its outcome, the chain
keeps cumulative counts, and the agent writes the attempts into the trajectory so a fallback is never silent."""

from __future__ import annotations

import json

import httpx

from ops.adapters.reasoning.llm import ChainReasoning, LlmReasoning, LlmSettings

JVF = '{"error":{"message":"Failed to generate JSON.","code":"json_validate_failed","failed_generation":"{\\"claims\\": [ breathing"}}'


def _ok(content: str = '{"step":"stop"}') -> dict:
    return {"choices": [{"message": {"content": content}}], "usage": {"prompt_tokens": 10, "completion_tokens": 5}}


def _llm(model: str, handler) -> LlmReasoning:
    return LlmReasoning(
        LlmSettings(base_url=f"http://{model}.test/v1", model=model, api_key="k"),
        transport=httpx.MockTransport(handler),
        retries=1,
    )


def test_chain_records_every_provider_attempt_and_counts_hits():
    primary = _llm("primary", lambda r: httpx.Response(400, text=JVF))
    backup = _llm("backup", lambda r: httpx.Response(200, json=_ok()))
    chain = ChainReasoning([primary, backup])
    chain.step({"role": "attributor"})
    attempts = chain.last_meta["provider_attempts"]
    assert [(a["model"], a["outcome"]) for a in attempts] == [
        ("primary", "json_validate_failed"),
        ("backup", "answered"),
    ]
    assert attempts[0]["calls"] == 2  # one retry on the same provider (sampling varies), then the next provider
    stats = chain.stats()
    assert stats["primary"] == {"steps": 1, "answered": 0, "json_validate_failed": 1, "unavailable": 0, "hit_rate": 0.0}
    assert stats["backup"] == {"steps": 1, "answered": 1, "json_validate_failed": 0, "unavailable": 0, "hit_rate": 1.0}
    assert chain.status()["hit_rate"] == stats


def test_failed_generation_text_is_kept_for_diagnosis_but_never_a_key():
    primary = _llm("primary", lambda r: httpx.Response(400, text=JVF))
    backup = _llm("backup", lambda r: httpx.Response(200, json=_ok()))
    chain = ChainReasoning([primary, backup])
    chain.step({"role": "attributor"})
    a = chain.last_meta["provider_attempts"][0]
    assert "breathing" in a["detail"] and "Bearer" not in json.dumps(chain.last_meta)


def test_hit_rate_is_unknown_before_any_step():
    chain = ChainReasoning([_llm("primary", lambda r: httpx.Response(200, json=_ok()))])
    assert chain.stats()["primary"]["hit_rate"] is None


def test_agent_writes_provider_attempts_into_the_trajectory(fixtures_present):
    from ops.application.agent import attribute
    from ops.entrypoints import composition

    def ranking(r: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=_ok('{"step":"ask_operator","question":"which change?","summary":"s"}'))

    chain = ChainReasoning([_llm("primary", lambda r: httpx.Response(400, text=JVF)), _llm("backup", ranking)])
    case = composition.build_case("corrected/A", "R-hit", "INC-hit", source="fixture")
    run = attribute(
        case,
        chain,
        policy=composition.guardrail_policy(),
        budget=composition.budget_ledger(),
        fallback=composition.reasoning_adapter("rules"),
    )
    step = run.trajectory[0]
    assert [a["outcome"] for a in step["provider_attempts"]] == ["json_validate_failed", "answered"]
    assert step["model"] == "backup"
    assert any(
        e["type"] == "provider_fallback" and e["from_model"] == "primary" and e["to_model"] == "backup"
        for e in run.events
    )
    # "to" is reserved for lifecycle transitions; a model name there corrupted the incident status
    assert not any(e["type"] == "provider_fallback" and "to" in e for e in run.events)


def test_the_role_schema_is_stated_in_the_system_prompt_for_json_mode():
    seen = {}

    def handler(r: httpx.Request) -> httpx.Response:
        seen["body"] = json.loads(r.content)
        return httpx.Response(200, json=_ok())

    llm = LlmReasoning(
        LlmSettings(base_url="http://p.test/v1", model="m", api_key="k", response_format="json_object"),
        transport=httpx.MockTransport(handler),
    )
    llm.step({"role": "attributor"})
    system = seen["body"]["messages"][0]["content"]
    assert seen["body"]["response_format"] == {"type": "json_object"}
    assert '"required":["step","ranking","intent","claims","question","summary","injection"]' in system


def test_schema_in_prompt_can_be_turned_off_per_provider():
    s = LlmSettings.from_env({"LLM_BASE_URL": "http://p.test/v1", "LLM_MODEL": "m", "LLM_SCHEMA_IN_PROMPT": "0"})
    assert s.schema_in_prompt is False
