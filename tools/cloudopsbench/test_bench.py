"""Self-check for the experiment plumbing: fence strip, Python-dict normalization, evidence gate."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from bench import EvidenceGate, KeyPool, RotatingRunner
from runtime.core import CaseState, StepRecord

r = RotatingRunner(KeyPool(["k"]), {}, model_name="m", provider="openai_compatible", api_base="http://x")
m = r.FENCE.fullmatch("```text\nThought: t\nAction: GetAlerts\nAction Input: {}\n```")
assert m and m.group(1).strip().endswith("Action Input: {}")
assert r._json_action_input("Action: X\nAction Input: {'a': 'b'}") == 'Action: X\nAction Input: {"a": "b"}'
assert r._json_action_input('Action: X\nAction Input: {"a": 1}') == 'Action: X\nAction Input: {"a": 1}'

payload = {"key_evidence_summary": "s", "top_3_predictions": [
    {"rank": 1, "fault_object": "app/adservice", "root_cause": "deployment_zero_replicas"},
    {"rank": 2, "fault_object": "app/x", "root_cause": "y"}, {"rank": 3, "fault_object": "app/x", "root_cause": "y"}]}


def state(*tools):
    s = CaseState(case_id="1", system_name="boutique", question="q")
    for i, (args, obs) in enumerate(tools, 1):
        s.history.append(StepRecord(step_id=i, prompt="", raw_model_output="", action_type="tool",
                                    action_name="T", action_input=args, observation=obs))
    return s


def submit():
    return StepRecord(step_id=9, prompt="", raw_model_output="", action_type="submit", action_name="Submit",
                      action_input=payload, observation='{"submitted": true}', final_answer=json.dumps(payload))


g = EvidenceGate()
never_seen = g.after_action(state(({"resource_type": "pods"}, "frontend running")), submit())
assert never_seen.error and "mentions 'adservice'" in never_seen.error and never_seen.final_answer is None
listing_only = g.after_action(state(({"resource_type": "pods"}, "adservice 0/0")), submit())
assert listing_only.error and "broad listings" in listing_only.error
inspected = state(({"resource_type": "pods"}, "adservice 0/0"), ({"name": "adservice"}, "replicas: 0"))
assert g.after_action(inspected, submit()).error is None
capped = state(({"resource_type": "pods"}, "frontend"))
capped.metadata["gate_rejects"] = 2
assert g.after_action(capped, submit()).error is None
print("ok")
