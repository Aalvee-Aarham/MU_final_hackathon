"""Would the evidence gate have rejected any baseline Submit? Replays EvidenceGate.check over recorded traces.
Also lists the failure pattern of wrong baseline answers (component vs fault type), from the score report."""
import json
import sys
from pathlib import Path

sys.argv = sys.argv[:1]
sys.path.insert(0, str(Path(__file__).parent))
from bench import RESULTS, EvidenceGate, sample_cases
from runtime.core import CaseState, StepRecord

model = "gemini-3.1-flash-lite"
would_reject, checked = [], 0
for system, cat, path in sample_cases(5, 3):
    trace = RESULTS / "baseline" / system / model / cat / path.name / f"{path.name}.json"
    d = json.loads(trace.read_text(encoding="utf-8"))
    steps = d["steps"]
    sub = next((s for s in steps if s["action_type"] == "submit" and s["error"] in (None, "None")), None)
    if not sub:
        continue
    st = CaseState(case_id=path.name, system_name=system, question="")
    for s in steps:
        if s is sub:
            break
        st.history.append(StepRecord(step_id=int(s["step_id"]), prompt="", raw_model_output="",
                                     action_type=s["action_type"], action_input=s.get("action_input"),
                                     observation=s.get("observation"),
                                     error=None if s.get("error") in (None, "None") else s["error"]))
    checked += 1
    payload = sub["action_input"] if isinstance(sub["action_input"], dict) else json.loads(sub["action_input"])
    problem = EvidenceGate.check(st, payload)
    if problem:
        would_reject.append((f"{system}/{cat}/{path.name}", problem[:80]))
print(f"baseline submits checked: {checked}; gate would reject: {len(would_reject)}")
for w in would_reject:
    print("  ", w)

rep = json.loads((RESULTS / f"score-{model}-k5-t3.json").read_text(encoding="utf-8"))
wrong = [r for r in rep["variants"]["baseline"]["cases"] if r["JRA"] < 1]
print(f"baseline wrong: {len(wrong)}; right component but wrong fault: {sum(r['CA'] == 1 for r in wrong)}; "
      f"wrong component: {sum(r['CA'] < 1 for r in wrong)}")
b = {r["case"]: r["JRA"] for r in rep["variants"]["baseline"]["cases"]}
g = {r["case"]: r["JRA"] for r in rep["variants"]["gate"]["cases"]}
print("JRA flips between two runs of the same policy:", [c for c in b if b[c] != g[c]])
