"""R14 correction reuse, end to end on the worker pipeline (issue #5; D17: corrections are matched by the context key
(mechanism, protocol, reporter, ownership, field_path), never by commit ID, and never touch guards).

1. Incident 1 (advanced/J): the 3-hour-old pool cut binds only at peak; this window has no failure signal, so the
   analyzer declines and asks. A human corrects the cause to that pool cut (field maxConnections, mechanism
   http1_pool_overflow, GitOps-owned). The review command stores COR-n with its D17 key.
2. Incident 2 (variant/gitops-revert-conflict): two admissible strong candidates; the model (a scripted stand-in that
   repeats a known mistake) ranks the pending-limit change first. The correction's key matches the maxConnections
   change, so it appears in the prompt context and the ranking changes because of it, cited "COR-n by <actor>".
3. Incident 3 (advanced/J again): the correction is cited, but the evidence gate still declines; corrections never
   lift a guard. Incident 4 (corrected/C, rate limiter): another context, nothing applied.

Evidence: artifacts/evidence/r14-correction-reuse/manifest.json. The scripted model is a test stand-in, labelled so;
the real-model runs are separate evidence.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime

from support.worker_env import SRE, make

from ops.adapters.paths import REPO_ROOT
from ops.entrypoints import composition, pipeline


class RepeatsAKnownMistake:
    """Scripted model (test stand-in): ranks the pending-limit change above the pool cut whenever both are offered."""

    name = "scripted"
    roles = ("attributor",)

    def __init__(self):
        self.contexts: list[dict] = []
        self.last_meta = {"adapter": "scripted", "ai": True, "tokens": 0}

    def step(self, ctx):
        self.contexts.append(ctx)

        def analyzer(r):
            return r.get("analyzer") or {}

        def pending(r):
            return any("Pending" in f["path"] for f in r.get("fields") or [])

        order = sorted(
            (r for r in ctx["candidates"] if analyzer(r).get("admissible") and analyzer(r).get("mechanism")),
            key=lambda r: 0 if pending(r) else 1,
        )
        ranking = [
            {"candidate_id": r["id"], "mechanism": analyzer(r)["mechanism"], "supporting": [], "contradicting": []}
            for r in order
        ]
        return json.dumps(
            {
                "step": "propose_attribution",
                "ranking": ranking,
                "intent": None,
                "claims": [],
                "question": "",
                "summary": "",
                "injection": [],
            }
        )


def _run(env, dataset):
    run = env.svc.runs.start({"source": "fixture", "dataset": dataset}, SRE)
    env.worker().drain()
    return f"INC-{run['run_id'].removeprefix('R-')}"


def _detail(env, iid):
    return next(e["payload"] for e in env.store.events(f"incident:{iid}") if e["type"] == "attribution_detail")


def _events(env, iid, typ):
    return [e["payload"] for e in env.store.events(f"incident:{iid}") if e["type"] == typ]


def test_a_human_correction_is_reused_by_context_key_and_never_lifts_a_guard(tmp_path, fixtures_present, monkeypatch):
    model = RepeatsAKnownMistake()
    monkeypatch.setattr(pipeline, "_reasoners", lambda: (model, composition.reasoning_adapter("rules")))
    env = make(tmp_path)

    # 0. baseline, no correction yet: the model's mistake stands (it may reorder within the admissible set)
    iid0 = _run(env, "variant/gitops-revert-conflict")
    base = _detail(env, iid0)["proposal"]
    assert base["candidates"][0]["change_ref"] == "f3e8d21" and base["corrections_applied"] == []

    # 1. incident 1: declined; the human corrects the cause to the pool cut
    iid1 = _run(env, "advanced/J")
    p1 = _detail(env, iid1)["proposal"]
    assert p1["declined"]
    cand = next(c for c in env.doc(iid1)["attribution"]["proposals"][-1]["candidates"] if c["change_ref"] == "0be7f11")
    out = env.d(
        {
            "type": "review_attribution",
            "incident_id": iid1,
            "decision": "correct",
            "candidate": cand,
            "rationale": "the 200->60 pool cut binds only at the evening peak; the reported symptom is the peak",
            "idempotency_key": "review-1",
        },
        SRE,
    )
    cor_id = out.body["correction_id"]
    key = _events(env, iid1, "human_corrected")[0]["key"]
    assert key["field_path"].endswith("maxConnections") and key["mechanism"] == "http1_pool_overflow"

    # 2. incident 2: same context key on another incident -> in the prompt, and the ranking changes because of it
    iid2 = _run(env, "variant/gitops-revert-conflict")
    d2 = _detail(env, iid2)
    p2 = d2["proposal"]
    assert cor_id in [c["id"] for c in model.contexts[-1]["corrections"]]
    assert cor_id in [c["id"] for c in d2["context_corrections"]]
    assert p2["candidates"][0]["change_ref"] == "a41f9c2" and not p2["declined"] and p2["status"] == "proposed"
    applied = p2["corrections_applied"]
    assert [a["id"] for a in applied] == [cor_id] and applied[0]["effect"] == "ranking changed"
    assert any(
        c["kind"] == "correction" and f"ranking changed because of correction {cor_id} by {SRE.id}" in c["text"]
        for c in p2["claims"]
    )
    reused = _events(env, iid2, "correction_reused")
    assert [r["correction_id"] for r in reused] == [cor_id] and reused[0]["effect"] == "ranking changed"

    # 3. recurrence of incident 1: cited, but the evidence gate still declines (corrections never touch guards)
    iid3 = _run(env, "advanced/J")
    p3 = _detail(env, iid3)["proposal"]
    assert p3["declined"]
    assert [a["id"] for a in p3["corrections_applied"]] == [cor_id]
    assert p3["corrections_applied"][0]["effect"].startswith("cited; the evidence gate still declines")

    # 4. another context (local rate limiter): nothing applied, nothing in the prompt
    iid4 = _run(env, "corrected/C")
    d4 = _detail(env, iid4)
    assert d4["proposal"]["corrections_applied"] == [] and d4["context_corrections"] == []
    assert _events(env, iid4, "correction_reused") == []

    manifest = {
        "label": (
            "measured: in-memory store, worker pipeline; the model is a scripted stand-in (test) that repeats a "
            "known mistake; the real-model runs are separate evidence"
        ),
        "generated_at": datetime.now(UTC).isoformat(),
        "test": "backend/tests/integration/test_correction_reuse.py",
        "baseline_before_correction": {
            "dataset": "variant/gitops-revert-conflict",
            "incident_id": iid0,
            "top": base["candidates"][0]["change_ref"],
        },
        "incident_1": {
            "dataset": "advanced/J",
            "incident_id": iid1,
            "declined": p1["declined"],
            "question": p1["question"],
        },
        "correction": {"id": cor_id, "actor": SRE.id, "candidate": "0be7f11", "key": key},
        "incident_2": {
            "dataset": "variant/gitops-revert-conflict",
            "incident_id": iid2,
            "prompt_context_corrections": model.contexts[-1]["corrections"],
            "top": p2["candidates"][0]["change_ref"],
            "corrections_applied": applied,
            "correction_reused_events": reused,
        },
        "incident_3_guard_holds": {
            "dataset": "advanced/J",
            "incident_id": iid3,
            "declined": p3["declined"],
            "corrections_applied": p3["corrections_applied"],
        },
        "incident_4_other_context": {
            "dataset": "corrected/C",
            "incident_id": iid4,
            "corrections_applied": d4["proposal"]["corrections_applied"],
        },
    }
    out_dir = REPO_ROOT / "artifacts" / "evidence" / "r14-correction-reuse"
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "manifest.json").write_text(json.dumps(manifest, indent=2, default=str) + "\n", encoding="utf-8")
