"""Scratch experiment: Groq qwen refusal rate, json_schema (strict, provider-validated) vs json_object (JSON mode,
our validator checks the schema). One call per key in rotation, paced under the per-key minute limit. 429s are
skipped, not counted. Output: per mode OK / json_validate_failed / our-guard rejections."""
import collections
import json
import sys
import time

from ops.application.agent import build_context, flag_injections
from ops.domain.attribution import propose
from ops.domain.guardrails import validate_step
from ops.entrypoints import composition

N = int(sys.argv[1])
modes = sys.argv[2].split(",")
dss = sys.argv[3:]
chain = composition.reasoning_adapter()
p = chain.providers[0]
keys = p.settings.keys
cases = {}
for ds in dss:
    case = composition.build_case(ds, "R-exp", "INC-exp", source="fixture")
    ctx = build_context(case, flagged=flag_injections(case), corrections=(), budget={})
    ctx["question_hint"] = propose(case, None, adapter="analyzer", ai=False).question
    cases[ds] = (case, ctx)
k = 0
stats = {m: collections.Counter() for m in modes}
samples = collections.defaultdict(list)
for mode in modes:
    object.__setattr__(p.settings, "response_format", mode)
    done = 0
    while done < N:
        ds = dss[done % len(dss)]
        case, ctx = cases[ds]
        body = p.request_body(ctx)
        key = keys[k % len(keys)]
        k += 1
        r = p._client.post(f"{p.settings.base_url}/chat/completions", json=body, headers=p._headers(key))
        time.sleep(3.6)
        if r.status_code == 429:
            stats[mode]["429_skipped"] += 1
            continue
        done += 1
        if r.status_code == 200:
            text = r.json()["choices"][0]["message"]["content"]
            res = validate_step(text, case.scope, composition.guardrail_policy(), composition.budget_ledger(),
                                now=0.0, role="attributor")
            stats[mode]["ok_guard_pass" if res.ok else f"ok_guard_reject_{res.layer}"] += 1
            if not res.ok:
                samples[mode].append(f"{ds}: {res.reason[:160]}")
        elif r.status_code == 400 and "json_validate_failed" in r.text:
            stats[mode]["json_validate_failed"] += 1
            gen = (r.json().get("error") or {}).get("failed_generation")
            samples[mode].append(f"{ds}: JVF {str((r.json().get('error') or {}).get('message'))[:100]} GEN {str(gen)[:160]}")
        else:
            stats[mode][f"http_{r.status_code}"] += 1
print(json.dumps({m: dict(c) for m, c in stats.items()}, indent=1))
for m, xs in samples.items():
    print("--", m)
    for x in xs[:8]:
        print("  ", x.replace("\n", " "))
