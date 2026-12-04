"""Attribution (plan.md §8.4; R2/R10): the analysed case, the closed candidate table the model sees, and the final
proposal after the Mechanism Signature Check. Stdlib only.

The model may reorder candidates *within* the closed set and writes claims, intent and a question. Code decides what
is admissible: a candidate whose exact object/field cannot produce the observed signature, or whose effective time is
after the onset, is vetoed whatever the model says; a mechanism the model names that contradicts the signature is
replaced by the measured one and the veto is recorded. A proposal is never a confirmed cause.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from . import facts
from .candidates import Candidate
from .evidence import RunScope
from .mechanisms import TABLE, Finding, Fit
from .plan import Target
from .signals import Observations
from .topology import Directory

FIT_RANK = {"strong": 4, "weak": 3, "unknown": 2, "none": 1, "contradicted": 0}
INTENT_LABEL = "LLM-assisted intent reading; informs the plan, never overrides a guard"
LOCAL_EVAL = "local evaluation, not official"


@dataclass
class Case:
    """Output of the Correlate stage for one incident window (built by `application.evidence.assemble_case`)."""

    scope: RunScope
    directory: Directory
    observations: Observations
    findings: list[Finding]
    candidates: list[Candidate]
    fits: dict[str, Fit]
    onset: datetime | None
    window: tuple[datetime, datetime]
    decision_time: datetime
    sources_searched: dict[str, str]
    evidence_gaps: list[str]
    join_gaps: list[str]
    context: dict[str, Any]
    candidate_alias: dict[str, str] = field(default_factory=dict)  # candidate key -> C#

    def by_alias(self, alias: str) -> Candidate | None:
        for c in self.candidates:
            if self.candidate_alias.get(c.key) == alias:
                return c
        return None


def admissible(c: Candidate, fx: Fit) -> tuple[bool, str]:
    """Can this candidate stay in the ranking? (Mechanism Signature Check + timing + no-op.)"""
    if c.no_op:
        return False, "no effective change: " + "; ".join(fx.reasons or c.notes)
    if fx.fit == "contradicted":
        return False, "Mechanism Signature Check: " + "; ".join(fx.reasons)
    if fx.fit == "none":
        return False, "no mechanism fit: " + "; ".join(fx.reasons)
    if fx.timing == "after_onset":
        return False, (
            f"effective at {c.effective_at.isoformat() if c.effective_at else '?'}, after the onset: it "
            "cannot have started the failure"
        )
    return True, "; ".join(fx.reasons)


def analyzer_order(case: Case) -> list[Candidate]:
    """Deterministic order: mechanism fit, causal position, timing, contradictions; recency only breaks ties."""

    def key(c: Candidate) -> tuple:
        fx = case.fits[c.key]
        ok, _ = admissible(c, fx)
        rank = FIT_RANK.get(fx.fit, 0) if ok else -1
        return (
            -rank,
            fx.causal != "on_path",
            fx.timing != "feasible",
            len(fx.contradicting),
            -(c.effective_at.timestamp() if c.effective_at else 0.0),
            c.key,
        )

    return sorted(case.candidates, key=key)


def analyzer_score(case: Case, c: Candidate) -> int:
    fx = case.fits[c.key]
    ok, _ = admissible(c, fx)
    if not ok:
        return 0
    return FIT_RANK.get(fx.fit, 0) * 10 + (3 if fx.causal == "on_path" else 0) + (2 if fx.timing == "feasible" else 0)


# ---- the context the Reasoning adapter receives ---------------------------------------------------------------------


def _ownership(case: Case, c: Candidate) -> str:
    kind, _, name = (c.target or "").partition("/")
    t = Target(kind or None, name or None, c.repo, c.path)
    return "gitops" if any(ctl.owns(t) for ctl in facts.controllers(case.context or {})) else "direct"


def matching_corrections(
    case: Case, corrections: Sequence[Mapping[str, Any]]
) -> list[tuple[Mapping[str, Any], list[Candidate]]]:
    """Human corrections whose D17 context key (mechanism, protocol, reporter, ownership, field_path) matches this
    case (R14): a candidate here changes the same field path on the same kind of object, for the same mechanism
    (its fit or a finding), under the same protocol, reporter and ownership. A key part the correction did not record
    (None) does not constrain. Commit IDs differ between incidents, so they are never the match; unmatched
    corrections are not cited and change nothing."""
    finding_mechs = {f.mechanism.value for f in case.findings}
    reporters = {f.reporter for f in case.findings if f.reporter}
    protocol = case.observations.protocol
    out: list[tuple[Mapping[str, Any], list[Candidate]]] = []
    for cor in corrections:
        key = cor.get("key") or {}
        path = key.get("field_path")
        if not path:
            continue
        if key.get("protocol") and protocol and str(key["protocol"]).upper() != str(protocol).upper():
            continue
        if key.get("reporter") and reporters and key["reporter"] not in reporters:
            continue
        kind = str(cor.get("after_target") or "").split("/")[0] or None
        hits = []
        for c in case.candidates:
            fx = case.fits[c.key]
            mechs = finding_mechs | ({fx.mechanism.value} if fx.mechanism else set())
            if (
                any(f.path == path for f in c.fields)
                and (not kind or (c.target or "").split("/")[0] == kind)
                and (not key.get("mechanism") or key["mechanism"] in mechs)
                and (not key.get("ownership") or key["ownership"] == _ownership(case, c))
            ):
                hits.append(c)
        if hits:
            out.append((cor, hits))
    return out


def candidate_table(case: Case, corrections: Sequence[Mapping[str, Any]] = ()) -> list[dict[str, Any]]:
    rows = []
    matched = matching_corrections(case, corrections)
    for c in analyzer_order(case):
        fx = case.fits[c.key]
        ok, why = admissible(c, fx)
        alias = case.candidate_alias[c.key]
        notes = [x for x in c.notes if x]
        for cor, hits in matched:
            if c in hits:
                notes.append(f"correction {cor['id']} by {cor.get('actor') or '?'}: {cor.get('text')}")
        rows.append(
            {
                "id": alias,
                "source": c.source,
                "target": c.target,
                "fields": [{"path": f.path, "before": f.before, "after": f.after} for f in c.fields],
                "change_ref": c.change_ref,
                "effective_at": _iso(c.effective_at),
                "committed_at": _iso(c.committed_at),
                "merged_at": _iso(c.merged_at),
                "synced_at": _iso(c.synced_at),
                "author": c.author,
                "merger": c.merger,
                "principal_kind": c.principal_kind,
                "signed": c.signed,
                "squash": c.squash,
                "change_record": c.change_record,
                "is_emergency": c.is_emergency,
                "no_op": c.no_op,
                "change_evidence": list(c.evidence),
                "notes": notes,
                "analyzer": {
                    "fit": fx.fit,
                    "admissible": ok,
                    "mechanism": fx.mechanism.value if fx.mechanism else None,
                    "supporting": list(fx.supporting)[:8],
                    "contradicting": list(fx.contradicting)[:6],
                    "reason": why[:300],
                    "timing": fx.timing,
                    "causal": fx.causal,
                    "field_fits": [{"path": p, "verdict": v} for p, v, _ in fx.field_fits],
                    "score": analyzer_score(case, c),
                },
            }
        )
    return rows


def _iso(t: datetime | None) -> str | None:
    return t.isoformat() if t else None


def evidence_digest(case: Case, limit: int = 40) -> list[dict[str, Any]]:
    """Compact evidence list for the prompt (<= `limit` records): everything a finding or candidate cites first, then
    the remaining logs and spans. Each record is one summary line; the raw stays server-side."""
    wanted: list[str] = []
    for f in case.findings:
        wanted += list(f.supporting) + list(f.contradicting)
    for c in analyzer_order(case):
        fx = case.fits[c.key]
        wanted += list(c.evidence) + list(fx.supporting) + list(fx.contradicting)
    recs = case.scope.evidence.records()
    by_alias = {r.alias: r for r in recs}
    order: list[str] = []
    for a in wanted:
        if a in by_alias and a not in order:
            order.append(a)
    for r in recs:
        if r.signal in ("log", "trace") and r.alias not in order:
            order.append(r.alias)
    out = []
    for a in order[:limit]:
        r = by_alias[a]
        summary = r.summary
        if r.untrusted_text and r.signal == "log":
            # the log body is untrusted: it reaches the model only inside its <untrusted> block, never as context
            summary = summary.split(": ", 1)[0] + f": <log body in untrusted block {a}>"
        out.append({"alias": a, "signal": r.signal, "summary": summary[:220]})
    return out


def untrusted_blocks(
    case: Case, digest: Sequence[Mapping[str, Any]], flagged: Mapping[str, Sequence[str]]
) -> list[dict[str, Any]]:
    aliases = {d["alias"] for d in digest}
    out = []
    for r in case.scope.evidence.records():
        if r.untrusted_text and (r.alias in aliases or r.signal == "change" or r.alias in flagged):
            out.append({"alias": r.alias, "text": r.untrusted_text[:500], "flagged": r.alias in flagged})
    return out


_FALSE_IS_A_FACT = frozenset({"signed", "admissible"})  # "unsigned" and "inadmissible" must reach the model


def _compact(row: Mapping[str, Any]) -> dict[str, Any]:
    """Drop empty values (None, [], {}, "") and default-off flags so the prompt carries facts only. False stays where
    it is information (`signed: false` is an unsigned commit, not an absent field)."""
    out: dict[str, Any] = {}
    for k, v in row.items():
        if isinstance(v, Mapping):
            v = _compact(v)
        if v is None or v == "" or v == [] or v == {} or (v is False and k not in _FALSE_IS_A_FACT):
            continue
        out[k] = v
    return out


def build_context(
    case: Case,
    *,
    role: str = "attributor",
    flagged: Mapping[str, Sequence[str]] | None = None,
    corrections: Sequence[Mapping[str, Any]] = (),
    budget: Mapping[str, Any] | None = None,
    evidence_limit: int = 30,
) -> dict[str, Any]:
    flagged = flagged or {}
    digest = evidence_digest(case, evidence_limit)
    return {
        "role": role,
        "incident": {
            "onset": _iso(case.onset),
            "window": [_iso(case.window[0]), _iso(case.window[1])],
            "decision_time": _iso(case.decision_time),
            "protocol": case.observations.protocol,
            "mesh_mode": case.observations.mesh_mode,
        },
        "findings": [f.public() for f in case.findings],
        "mechanism_table": [
            {"mechanism": m, "must_see": s, "contradicted_by": x, "cause_fields": fld} for m, s, x, fld in TABLE
        ],
        "evidence": digest,
        "candidates": [_compact(c) for c in candidate_table(case, corrections)],
        "sources_searched": case.sources_searched,
        "gaps": case.evidence_gaps + case.join_gaps,
        "corrections": [
            {"id": c.get("id"), "text": c.get("text"), "key": c.get("key")}
            for c, _ in matching_corrections(case, corrections)
        ],
        "budget_remaining": dict(budget or {}),
        "untrusted": untrusted_blocks(case, digest, flagged),
        "allowed_steps": ["propose_attribution", "ask_operator"],
    }


# ---- proposal ----------------------------------------------------------------------------------------------------------


@dataclass
class AttributionProposal:
    candidates: list[dict[str, Any]]
    claims: list[dict[str, Any]]
    ruled_out: list[dict[str, Any]]
    missing: list[str]
    question: str | None
    declined: bool
    intent: dict[str, Any] | None = None
    vetoes: list[dict[str, Any]] = field(default_factory=list)
    findings: list[dict[str, Any]] = field(default_factory=list)
    sources_searched: dict[str, str] = field(default_factory=dict)
    injection_flagged: list[dict[str, Any]] = field(default_factory=list)
    corrections_applied: list[dict[str, Any]] = field(default_factory=list)
    adapter: str = "rules"
    ai: bool = False
    model_disagreed: bool = False
    model_question: str | None = None  # the model's own question, kept and labelled; `question` is code-grounded
    critic: dict[str, Any] | None = None  # verifier-as-critic verdict (R15), labelled; never changes the status
    status: str = "proposed"  # a proposal is never a confirmed cause

    def to_dict(self) -> dict[str, Any]:
        return {
            k: getattr(self, k)
            for k in (
                "candidates",
                "claims",
                "ruled_out",
                "missing",
                "question",
                "declined",
                "intent",
                "vetoes",
                "findings",
                "sources_searched",
                "injection_flagged",
                "corrections_applied",
                "adapter",
                "ai",
                "model_disagreed",
                "model_question",
                "critic",
                "status",
            )
        }

    @property
    def top(self) -> dict[str, Any] | None:
        return self.candidates[0] if self.candidates and not self.declined else None


def _cand_row(
    case: Case,
    c: Candidate,
    fx: Fit,
    *,
    model_supporting: Sequence[str] = (),
    model_rank: int | None,
    model_mechanism: str | None,
) -> dict[str, Any]:
    return {
        "id": case.candidate_alias[c.key],
        "target": c.target,
        "fields": [{"path": f.path, "before": f.before, "after": f.after} for f in c.fields],
        "change_ref": c.change_ref,
        "source": c.source,
        "effective_at": _iso(c.effective_at),
        "author": c.author,
        "merger": c.merger,
        "principal_kind": c.principal_kind,
        "mechanism": fx.mechanism.value if fx.mechanism else None,
        "fit": fx.fit,
        "timing": fx.timing,
        "supporting": list(fx.supporting),
        "contradicting": list(fx.contradicting),
        "model_supporting": list(model_supporting),
        "model_rank": model_rank,
        "model_mechanism": model_mechanism,
        "change_evidence": list(c.evidence),
        "reasons": list(fx.reasons),
        "field_fits": [{"path": p, "verdict": v, "reason": r} for p, v, r in fx.field_fits],
    }


def _signals(case: Case, aliases: Sequence[str]) -> set[str]:
    out = set()
    for a in aliases:
        r = case.scope.evidence.resolve(a)
        if r is not None:
            out.add(r.signal)
    return out


def _missing(case: Case) -> list[str]:
    missing = list(case.evidence_gaps)
    if not any(r.signal == "trace" for r in case.scope.evidence.records()) and not any(
        m.startswith("traces:") for m in missing
    ):
        missing.append("traces: no span for the failing edge")
    for f in case.findings:
        missing += [f"metric unavailable: {u}" for u in f.unavailable]
    return list(dict.fromkeys(missing))


def _question(case: Case, top: Candidate | None, declined: bool, why: str, *, code_declined: bool = True) -> str | None:
    if declined and not code_declined and top is not None and case.findings:
        # the model declined although code admits a candidate: ask the human to confirm that candidate (saying
        # "no change fits" would contradict the ranked candidate shown next to the question)
        f = case.findings[0]
        return (
            f"Confirm before proposing: can {top.target} ({top.change_ref}) by {top.author or 'unknown'} make "
            f"{f.callee} fail as observed? The link is {('; '.join(case.fits[top.key].reasons))[:160]}"
        )
    if not case.findings:
        unknown = [
            c
            for c in analyzer_order(case)
            if case.fits[c.key].fit == "unknown" and case.fits[c.key].causal == "on_path"
        ]
        if unknown:
            u = unknown[0]
            f0 = u.fields[0] if u.fields else None
            return (
                f"No failure signal in {_iso(case.window[0])}..{_iso(case.window[1])}. "
                f"{case.candidate_alias[u.key]} ({u.target} {f0.path if f0 else ''} "
                f"{f0.before if f0 else ''}->{f0.after if f0 else ''}) is on the causal path and could bind at "
                "peak load: which window holds the reported symptom?"
            )
        return "No failure signal was found in the analysis window: which symptom and time should be investigated?"
    f = case.findings[0]
    if declined and f.mechanism.value == "upstream_error":
        dep = next((n for n in f.notes if n.startswith("dependency named")), None)
        return (
            f"No change in {', '.join(case.sources_searched)} fits a failure of {f.callee} itself"
            + (f" ({dep})" if dep else "")
            + ". Was there a change to that dependency outside these sources?"
        )
    if declined and f.invalid:
        k, v = f.invalid[0]
        hazards = [
            r
            for r in (case.fits[c.key].reasons[0] for c in case.candidates if case.fits[c.key].reasons)
            if r.startswith("rollback hazard")
        ]
        return (
            f"{f.callee} rejects its configuration ({k}={v}; {f.notes[-1] if len(f.notes) > 1 else f.notes[0]})."
            f" No change in {', '.join(case.sources_searched)} sets {k}={v}"
            + (
                ", and rolling back the change that moved it away from that value would restore the crash"
                if hazards
                else ""
            )
            + f". Which actor or controller applied {k}={v} to the live object? Escalate: no automated rollback "
            "is safe."
        )
    if declined and f.pod:
        return (
            f"One replica, {f.pod}, of {f.callee} is failing ({f.notes[0][:160]}). No change in "
            f"{', '.join(case.sources_searched)} fits. Quarantine or restart that replica?"
        )
    if declined:
        return (
            f"{why} Observed {f.mechanism.value} on {f.caller or '?'} -> {f.callee}. Which change touched "
            f"{f.callee} before {_iso(case.onset)}?"
        )
    if top is not None and case.fits[top.key].fit == "weak":
        return (
            f"Confirm: can {top.target} ({top.change_ref}) by {top.author or 'unknown'} make {f.callee} fail as "
            f"observed? The link is {('; '.join(case.fits[top.key].reasons))[:160]}"
        )
    return None


def propose(
    case: Case,
    step: Mapping[str, Any] | None,
    *,
    adapter: str,
    ai: bool,
    injection_flagged: Sequence[Mapping[str, Any]] = (),
    corrections: Sequence[Mapping[str, Any]] = (),
) -> AttributionProposal:
    """Merge one validated attributor step (or none: rules-only) with the analyzer under code-enforced vetoes."""
    order = analyzer_order(case)
    alias_of = case.candidate_alias
    model_rank: dict[str, int] = {}
    model_mech: dict[str, str] = {}
    model_sup: dict[str, list[str]] = {}
    model_claims: list[dict[str, Any]] = []
    model_ruled: dict[str, str] = {}
    model_question, model_declined, intent = None, False, None
    if step is not None:
        for i, r in enumerate(step.get("ranking") or []):
            model_rank.setdefault(r["candidate_id"], i + 1)
            model_mech[r["candidate_id"]] = r.get("mechanism")
            model_sup[r["candidate_id"]] = list(r.get("supporting") or [])
        for cl in step.get("claims") or []:
            if cl.get("kind") == "ruled_out" and cl.get("candidate_id"):
                model_ruled[cl["candidate_id"]] = cl.get("text", "")
            model_claims.append({**cl, "source": adapter})
        model_question = ((step.get("question") or "").strip() or None) if ai else None  # rules: no model
        model_declined = step.get("step") == "ask_operator" and ai  # a rules mirror's ask is the code's own call
        if step.get("intent") and ai:
            intent = {"value": step["intent"], "label": INTENT_LABEL, "adapter": adapter}
        elif step.get("intent"):
            intent = {"value": step["intent"], "label": "not read by a model (rules fallback)", "adapter": adapter}

    vetoes: list[dict[str, Any]] = []
    kept: list[tuple[Candidate, Fit]] = []
    ruled: list[dict[str, Any]] = []
    for c in order:
        fx = case.fits[c.key]
        a = alias_of[c.key]
        ok, why = admissible(c, fx)
        if not ok:
            if a in model_rank:
                vetoes.append({"candidate": a, "kind": "signature", "reason": why})
            ruled.append(
                {
                    "id": a,
                    "target": c.target,
                    "change_ref": c.change_ref,
                    "reason": why,
                    "model_reason": model_ruled.get(a),
                    "evidence": list(c.evidence) + list(fx.contradicting),
                }
            )
            continue
        if a in model_mech and fx.mechanism and model_mech[a] != fx.mechanism.value:
            vetoes.append(
                {
                    "candidate": a,
                    "kind": "mechanism",
                    "reason": f"model named {model_mech[a]}; the measured signature is {fx.mechanism.value}",
                }
            )
        kept.append((c, fx))
    # the model may reorder within the admissible set; candidates it did not rank follow in analyzer order. A
    # matching human correction (R14, D17) ranks its candidate first among the admissible ones. Corrections never touch
    # guards: they cannot revive a vetoed candidate (the Signature Check wins), cannot lift an evidence decline and
    # never confirm anything; the result stays a proposal for a human.
    matched = matching_corrections(case, corrections)
    favoured: dict[str, Mapping[str, Any]] = {}
    for cor, hits in matched:
        for hc in hits:
            favoured.setdefault(hc.key, cor)
    kept.sort(key=lambda cf: (model_rank.get(alias_of[cf[0].key], 10_000), order.index(cf[0])))
    top_without = kept[0][0].key if kept else None
    kept.sort(key=lambda cf: 0 if cf[0].key in favoured else 1)
    rows = [
        _cand_row(
            case,
            c,
            fx,
            model_supporting=model_sup.get(alias_of[c.key], ()),
            model_rank=model_rank.get(alias_of[c.key]),
            model_mechanism=model_mech.get(alias_of[c.key]),
        )
        for c, fx in kept
    ]

    top = kept[0] if kept else None
    reason = ""
    code_declined = False
    if not case.findings:
        code_declined, reason = True, "No failure signal in the analysis window."
    elif top is None and any(r["reason"].startswith("no mechanism fit: amplifier") for r in ruled):
        code_declined, reason = (
            True,
            (
                "The only matching change amplifies the failure (retries); the change that "
                "made the callee fail is not in the evidence."
            ),
        )
    elif top is None:
        code_declined, reason = True, "No candidate's object and field can produce the observed signature."
    else:
        c, fx = top
        sig = _signals(case, fx.supporting)
        if fx.fit not in ("strong", "weak"):
            code_declined, reason = True, "The best candidate is unconfirmed (history or field unknown)."
        elif not c.fields or c.target is None or not c.evidence:
            code_declined, reason = True, "The best candidate lacks an exact object, field, value or change event."
        elif "metric" not in sig or not ({"trace", "log"} & sig):
            code_declined, reason = True, "The best candidate lacks a supporting metric and a span or log."
    declined = code_declined or model_declined
    claims = [
        {
            "text": f"{f.mechanism.value} on {f.caller or '?'} -> {f.callee} (reporter={f.reporter}): "
            + "; ".join(f.notes)[:300],
            "kind": "mechanism",
            "evidence_ids": list(f.supporting)[:8],
            "candidate_id": None,
            "source": "analyzer",
        }
        for f in case.findings
    ]
    vetoed_ids = {v["candidate"] for v in vetoes if v["kind"] == "signature"}
    for cl in model_claims:
        cl["vetoed"] = bool(cl.get("candidate_id") in vetoed_ids and cl.get("kind") != "ruled_out")
    claims += model_claims
    # The question shown to the operator is built from the evidence (specific object, edge, time); a model question
    # is often generic, so it is kept beside it, labelled, never in its place.
    question = _question(case, top[0] if top else None, declined, reason, code_declined=code_declined)
    if declined:
        intent = None  # no cause is proposed, so there is no change whose intent could be read
    applied: list[dict[str, Any]] = []
    for cor, hits in matched:
        live = [hc for hc in hits if any(hc.key == k.key for k, _ in kept)]
        changed = bool(top and top[0].key in {hc.key for hc in live} and top[0].key != top_without)
        effect = (
            "not applied: its candidate is ruled out by the Mechanism Signature Check"
            if not live
            else f"cited; the evidence gate still declines: {reason}"
            if declined and code_declined
            else "ranking changed"
            if changed
            else "consistent with the ranking"
        )
        target = (live or hits)[0]
        applied.append(
            {
                "id": cor.get("id"),
                "actor": cor.get("actor"),
                "rationale": cor.get("rationale"),
                "key": cor.get("key"),
                "effect": effect,
                "candidate": alias_of[target.key],
                "change_ref": target.change_ref,
            }
        )
        if live:
            verb = (
                "cited (no proposal)"
                if declined and code_declined
                else "ranking changed because of"
                if changed
                else "consistent with"
            )
            claims.append(
                {
                    "text": f"{verb} correction {cor.get('id')} by {cor.get('actor') or '?'}: "
                    f"{str(cor.get('rationale') or cor.get('text') or '')[:200]}",
                    "kind": "correction",
                    "evidence_ids": [],
                    "candidate_id": alias_of[target.key],
                    "source": "human correction",
                }
            )
    return AttributionProposal(
        candidates=rows,
        claims=claims,
        ruled_out=ruled,
        missing=_missing(case) if declined else [g for g in _missing(case) if g.startswith("metric unavailable")],
        question=question,
        declined=declined,
        intent=intent,
        vetoes=vetoes,
        findings=[f.public() for f in case.findings],
        sources_searched=dict(case.sources_searched),
        injection_flagged=[dict(x) for x in injection_flagged],
        corrections_applied=applied,
        adapter=adapter,
        ai=ai,
        model_question=model_question,
        model_disagreed=bool(
            step is not None and (model_declined != code_declined or (rows and rows[0]["model_rank"] not in (None, 1)))
        ),
    )
