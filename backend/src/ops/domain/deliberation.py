"""Steps 9-12 of the investigation, as code: typed model predictions checked against measured facts, a permuted
attribution vote, validation of what the vote cites, and an English explanation whose numbers come from code.

The model fills small, closed JSON shapes (candidate, evidence and prediction IDs are enums of exactly what the model
was shown). Everything here decides *admissibility* of those answers; nothing here calls a model, writes state or acts:

- step 9  `check_prediction`: a prediction ("if C2 is the cause, the failure is http1_pool_overflow at ledger-service,
  and C2 took effect before the onset") is marked confirmed, contradicted or no_data from the case's own fits/findings.
- step 10 `combine_votes`: the same question is asked with the candidates in different orders; any disagreement, or too
  few valid answers, becomes request_review.
- step 11 the cited candidate and evidence must exist in what the model saw, and every cited prediction must belong to
  that candidate and be confirmed; at least one confirmed prediction must be cited. Otherwise request_review.
- step 12 `compile_explanation`: sentences may use {slot} placeholders that code fills with computed values; a sentence
  with a digit outside a slot, an unknown slot or no resolvable citation is dropped. Unknowns are listed by code.

Stdlib only (domain core). Labels, dataset names and expected answers are never read here.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from ops.domain.attribution import Case, admissible, analyzer_order, evidence_digest
from ops.domain.guardrails import _find_control_keys, schema_errors
from ops.domain.mechanisms import MECHANISM_NAMES

PREDICTION_ALIAS_PREFIX = "P"  # prediction aliases P1..Pn (like E1.. for evidence and C1.. for candidates)
PREDICTION_KINDS = ("mechanism", "failing_service", "timing")
TIMINGS = ("before_onset", "after_onset")
DECISIONS = ("propose", "request_review", "abstain")
NO_CANDIDATE = "none"
VERDICTS = ("confirmed", "contradicted", "no_data")
SLOTS = (
    "target",
    "field_change",
    "change_ref",
    "mechanism",
    "onset",
    "effective_at",
    "caller",
    "callee",
    "author",
    "protocol",
)
_SLOT = re.compile(r"\{([a-z_]+)\}")
_DIGIT = re.compile(r"\d")


# ---- what the model is shown ---------------------------------------------------------------------------------------


def _change_text(c: Any) -> str:
    return "; ".join(f"{f.path} {f.before}->{f.after}" for f in c.fields)[:200] or "no field recorded"


def candidate_rows(case: Case) -> list[dict[str, Any]]:
    """Every candidate as the model sees it: identity and the exact change, in analyzer order. No analyzer score,
    rank, fit or admissibility: those are what the predictions are checked against."""
    return [
        {
            "id": case.candidate_alias[c.key],
            "source": c.source,
            "target": c.target,
            "change": _change_text(c),
            "change_ref": c.change_ref,
            "effective_at": c.effective_at.isoformat() if c.effective_at else None,
        }
        for c in analyzer_order(case)
    ]


def observed(case: Case) -> list[dict[str, Any]]:
    return [
        {"mechanism": f.mechanism.value, "caller": f.caller, "callee": f.callee, "reporter": f.reporter}
        for f in case.findings
    ]


def services(case: Case) -> list[str]:
    """Closed set of service names a failing_service prediction may use: failing edges and candidate targets."""
    names: set[str] = set()
    for f in case.findings:
        names |= {n for n in (f.caller, f.callee, *f.callers) if n}
    for c in case.candidates:
        if c.target and "/" in c.target:
            names.add(c.target.split("/", 1)[1])
    return sorted(names) or [NO_CANDIDATE]


def permutations(ids: Sequence[str], k: int) -> list[list[str]]:
    """Deterministic, distinct candidate orders: as given, reversed, then rotations. Never more than k orders."""
    ids = list(ids)
    out: list[list[str]] = []
    for p in (ids, ids[::-1], *(ids[i:] + ids[:i] for i in range(1, len(ids)))):
        if p not in out:
            out.append(p)
        if len(out) >= k:
            break
    return out


# ---- closed output shapes (decoder constraint and validator, one source) -------------------------------------------


def _enum(values: Sequence[str]) -> dict[str, Any]:
    return {"type": "string", "enum": list(dict.fromkeys(values)) or [NO_CANDIDATE]}


def predictor_schema(case: Case, max_candidates: int = 8) -> dict[str, Any]:
    """One entry per candidate with all three predictions (a small model otherwise stops after one item)."""
    cands = [case.candidate_alias[c.key] for c in analyzer_order(case)][:max_candidates] or [NO_CANDIDATE]
    return {
        "type": "object",
        "additionalProperties": False,
        "required": ["predictions"],
        "properties": {
            "predictions": {
                "type": "array",
                "minItems": len(cands),
                "maxItems": len(cands),
                "items": {
                    "type": "object",
                    "additionalProperties": False,
                    "required": ["candidate_id", *PREDICTION_KINDS],
                    "properties": {
                        "candidate_id": _enum(cands),
                        "mechanism": _enum(MECHANISM_NAMES),
                        "failing_service": _enum(services(case)),
                        "timing": _enum(TIMINGS),
                    },
                },
            }
        },
    }


def proposer_schema(candidate_ids: Sequence[str], evidence_ids: Sequence[str], prediction_ids: Sequence[str]):
    """The candidate comes first, so the decision is generated knowing which candidate it is about."""
    return {
        "type": "object",
        "additionalProperties": False,
        "required": ["candidate_id", "decision", "prediction_ids", "evidence_ids", "summary"],
        "properties": {
            "candidate_id": _enum([*candidate_ids, NO_CANDIDATE]),
            "decision": _enum(DECISIONS),
            # at least one citation whenever there is something to cite (decoder-enforced; small models omit it)
            "prediction_ids": {
                "type": "array",
                "minItems": 1 if prediction_ids else 0,
                "maxItems": 4,
                "items": _enum(prediction_ids),
            },
            "evidence_ids": {"type": "array", "maxItems": 6, "items": _enum(evidence_ids)},
            "summary": {"type": "string", "maxLength": 200},
        },
    }


def explainer_schema(ids: Sequence[str]) -> dict[str, Any]:
    return {
        "type": "object",
        "additionalProperties": False,
        "required": ["sentences"],
        "properties": {
            "sentences": {
                "type": "array",
                "maxItems": 4,
                "items": {
                    "type": "object",
                    "additionalProperties": False,
                    "required": ["text", "cites"],
                    "properties": {
                        "text": {"type": "string", "maxLength": 240},
                        "cites": {"type": "array", "minItems": 1, "maxItems": 3, "items": _enum(ids)},
                    },
                },
            }
        },
    }


# ---- parsing (shared output guard for the three roles) -------------------------------------------------------------


@dataclass(frozen=True)
class Parsed:
    ok: bool
    value: dict[str, Any] | None = None
    layer: str | None = None  # output | policy
    reason: str = ""


def parse(raw: Any, schema: Mapping[str, Any]) -> Parsed:
    """Parse one raw output against its closed shape. Never raises on model content."""
    try:
        doc = json.loads(raw) if isinstance(raw, str) else None
    except ValueError as exc:
        return Parsed(False, None, "output", f"malformed JSON: {exc}")
    if not isinstance(doc, dict):
        return Parsed(False, None, "output", "output must be a JSON object")
    control = _find_control_keys(doc)
    if control:
        return Parsed(False, None, "policy", "control keys in output: " + ", ".join(control[:3]))
    errs = schema_errors(doc, schema)
    if errs:
        return Parsed(False, None, "output", "; ".join(errs[:4]))
    return Parsed(True, doc)


# ---- step 9: predictions checked against measured facts ------------------------------------------------------------


@dataclass(frozen=True)
class Prediction:
    id: str
    candidate_id: str
    kind: str
    value: str
    verdict: str
    reason: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "candidate_id": self.candidate_id,
            "kind": self.kind,
            "value": self.value,
            "verdict": self.verdict,
            "reason": self.reason,
        }


def check_prediction(case: Case, candidate_id: str, kind: str, value: str) -> tuple[str, str]:
    """Code verdict for one prediction. `no_data` when the case cannot decide it (never guessed)."""
    c = case.by_alias(candidate_id)
    if c is None:
        return "no_data", f"{candidate_id} is not a candidate in this run"
    fx = case.fits[c.key]
    if kind == "mechanism":
        seen = {f.mechanism.value for f in case.findings}
        if not seen:
            return "no_data", "no failure signal in the window"
        if value not in seen:
            return "contradicted", f"{value} is not observed (observed: {', '.join(sorted(seen))})"
        ok, why = admissible(c, fx)
        if fx.fit in ("none", "contradicted") or (not ok and fx.timing != "after_onset"):
            return "contradicted", f"{candidate_id}'s change cannot produce it: {why[:160]}"
        if fx.mechanism is not None and fx.mechanism.value != value:
            return "contradicted", f"{candidate_id}'s changed field produces {fx.mechanism.value}, not {value}"
        if fx.fit == "unknown":
            return "no_data", f"{candidate_id}'s field history is unknown"
        return "confirmed", f"{value} is observed and {candidate_id}'s field can produce it ({fx.fit} fit)"
    if kind == "failing_service":
        callees = {f.callee for f in case.findings if f.callee}
        if not callees:
            return "no_data", "no failing service observed"
        if value in callees:
            return "confirmed", f"{value} is the failing callee"
        return "contradicted", f"the failing callee is {', '.join(sorted(callees))}, not {value}"
    if kind == "timing":
        fact = {"feasible": "before_onset", "after_onset": "after_onset"}.get(fx.timing)
        if fact is None:
            return "no_data", "effective time or onset unknown"
        if value == fact:
            return "confirmed", f"{candidate_id} took effect {fact.replace('_', ' ')}"
        return "contradicted", f"{candidate_id} took effect {fact.replace('_', ' ')}"
    return "no_data", f"unknown prediction kind {kind}"


def check_predictions(case: Case, doc: Mapping[str, Any]) -> list[Prediction]:
    """Number and check the model's predictions (one entry per candidate, one prediction per kind). Repeated
    candidates and values outside a kind's closed set are dropped, not repaired."""
    allowed = {"mechanism": set(MECHANISM_NAMES), "failing_service": set(services(case)), "timing": set(TIMINGS)}
    out: list[Prediction] = []
    seen: set[str] = set()
    for entry in doc.get("predictions") or []:
        cid = str(entry.get("candidate_id"))
        if cid in seen or cid == NO_CANDIDATE:
            continue
        seen.add(cid)
        for kind in PREDICTION_KINDS:
            value = str(entry.get(kind))
            if value not in allowed[kind]:
                continue
            verdict, reason = check_prediction(case, cid, kind, value)
            out.append(Prediction(f"{PREDICTION_ALIAS_PREFIX}{len(out) + 1}", cid, kind, value, verdict, reason))
    return out


# ---- steps 10-11: permuted vote and validation ---------------------------------------------------------------------


@dataclass
class Decision:
    decision: str  # propose | request_review | abstain
    candidate_id: str | None
    evidence_ids: list[str]
    prediction_ids: list[str]
    reason: str
    votes: list[dict[str, Any] | None] = field(default_factory=list)
    agreement: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "decision": self.decision,
            "candidate_id": self.candidate_id,
            "evidence_ids": self.evidence_ids,
            "prediction_ids": self.prediction_ids,
            "reason": self.reason,
            "votes": self.votes,
            "agreement": self.agreement,
        }


def combine_votes(
    votes: Sequence[Mapping[str, Any] | None],
    predictions: Sequence[Prediction],
    candidate_ids: Sequence[str],
    evidence_ids: Sequence[str],
    *,
    min_valid: int = 2,
) -> Decision:
    """Unanimity over the valid votes (at least `min_valid`), then validation of what the vote cites."""
    shown = [dict(v) if v is not None else None for v in votes]
    valid = [v for v in shown if v is not None]
    if len(valid) < min_valid:
        return Decision(
            "request_review",
            None,
            [],
            [],
            f"only {len(valid)} of {len(votes)} attribution runs gave a valid answer",
            shown,
            f"{len(valid)}/{len(votes)} valid",
        )
    keys = {(v["decision"], v["candidate_id"] if v["decision"] == "propose" else None) for v in valid}
    agreement = f"{len(valid)}/{len(votes)} valid, {'unanimous' if len(keys) == 1 else 'split'}"
    if len(keys) > 1:
        seen = ", ".join(sorted(f"{d}{'/' + c if c else ''}" for d, c in keys))
        return Decision("request_review", None, [], [], f"the runs disagree ({seen})", shown, agreement)
    decision, cand = next(iter(keys))
    if decision != "propose":
        return Decision(decision, None, [], [], f"every run chose {decision}", shown, agreement)
    if cand not in candidate_ids:
        return Decision("request_review", None, [], [], f"{cand} is not a candidate shown", shown, agreement)
    ev = [e for e in dict.fromkeys(x for v in valid for x in v.get("evidence_ids") or []) if e in evidence_ids]
    cited = list(dict.fromkeys(x for v in valid for x in v.get("prediction_ids") or []))
    by_id = {p.id: p for p in predictions}

    def holds(pid: str) -> bool:
        """A cited prediction of the proposed candidate must be confirmed; one of another candidate must be
        contradicted (it is counter-evidence ruling that alternative out). Anything else supports a different
        answer or cannot be checked."""
        p = by_id.get(pid)
        if p is None:
            return False
        return p.verdict == ("confirmed" if p.candidate_id == cand else "contradicted")

    bad = [pid for pid in cited if not holds(pid)]
    if bad:
        why = "; ".join(
            f"{pid}: {by_id[pid].candidate_id} {by_id[pid].kind}={by_id[pid].value} is {by_id[pid].verdict}"
            if pid in by_id
            else f"{pid}: unknown"
            for pid in bad[:3]
        )
        return Decision("request_review", cand, ev, cited, f"cited predictions do not hold: {why}", shown, agreement)
    if not any(by_id[pid].candidate_id == cand for pid in cited):
        return Decision(
            "request_review",
            cand,
            ev,
            cited,
            "no confirmed prediction of the proposed candidate was cited",
            shown,
            agreement,
        )
    return Decision("propose", cand, ev, cited, "unanimous; cited predictions confirmed", shown, agreement)


def to_attribution_step(case: Case, d: Decision, predictions: Sequence[Prediction]) -> dict[str, Any]:
    """The canonical attributor step for `attribution.propose`, which still applies every code gate and veto."""
    if d.decision != "propose" or d.candidate_id is None:
        return {
            "step": "ask_operator",
            "ranking": [],
            "intent": None,
            "claims": [],
            "question": d.reason[:400],
            "summary": f"{d.decision}: {d.reason}"[:280],
            "injection": [],
        }
    c = case.by_alias(d.candidate_id)
    fx = case.fits[c.key] if c is not None else None
    mech = next(
        (p.value for p in predictions if p.id in d.prediction_ids and p.kind == "mechanism"),
        fx.mechanism.value if fx is not None and fx.mechanism is not None else None,
    )
    claims = [
        {
            "text": f"predicted and confirmed: {p.kind}={p.value} ({p.reason})"[:400],
            "kind": {"mechanism": "mechanism", "timing": "timing"}.get(p.kind, "scope"),
            "evidence_ids": [],
            "candidate_id": p.candidate_id,
        }
        for p in predictions
        if p.id in d.prediction_ids
    ]
    return {
        "step": "propose_attribution",
        "ranking": [
            {
                "candidate_id": d.candidate_id,
                "mechanism": mech or MECHANISM_NAMES[0],
                "supporting": list(d.evidence_ids),
                "contradicting": [],
            }
        ],
        "intent": None,
        "claims": claims,
        "question": "",
        "summary": d.reason[:280],
        "injection": [],
    }


# ---- step 12: explanation with code-filled slots -------------------------------------------------------------------


def slot_values(case: Case, candidate_id: str | None) -> dict[str, str]:
    f = case.findings[0] if case.findings else None
    c = case.by_alias(candidate_id) if candidate_id else None
    fx = case.fits[c.key] if c is not None else None
    vals = {
        "onset": case.onset.isoformat() if case.onset else None,
        "protocol": case.observations.protocol,
        "caller": f.caller if f else None,
        "callee": f.callee if f else None,
        "mechanism": (fx.mechanism.value if fx is not None and fx.mechanism else None)
        or (f.mechanism.value if f else None),
        "target": c.target if c else None,
        "field_change": _change_text(c) if c else None,
        "change_ref": c.change_ref if c else None,
        "effective_at": c.effective_at.isoformat() if c and c.effective_at else None,
        "author": c.author if c else None,
    }
    return {k: str(v) for k, v in vals.items() if v}


def compile_explanation(
    doc: Mapping[str, Any] | None, slots: Mapping[str, str], known_ids: Sequence[str]
) -> tuple[list[dict[str, Any]], list[str]]:
    """Fill slots in the model's sentences; keep a sentence only if it cites a known ID, uses known slots and states
    no number of its own. Returns (kept sentences, reasons for dropped ones)."""
    kept: list[dict[str, Any]] = []
    dropped: list[str] = []
    ids = set(known_ids)
    id_token = (
        re.compile(r"\b(" + "|".join(re.escape(i) for i in sorted(ids, key=len, reverse=True)) + r")\b")
        if ids
        else None
    )
    for i, s in enumerate((doc or {}).get("sentences") or []):
        text, cites = str(s.get("text") or ""), [c for c in s.get("cites") or [] if c in ids]
        names = _SLOT.findall(text)
        unknown = [n for n in names if n not in slots]
        bare = _SLOT.sub("", text)
        if id_token is not None:
            bare = id_token.sub("", bare)
        if not cites:
            dropped.append(f"sentence {i + 1}: no resolvable citation")
        elif unknown:
            dropped.append(f"sentence {i + 1}: unknown slot(s) {unknown}")
        elif _DIGIT.search(bare):
            dropped.append(f"sentence {i + 1}: states a number of its own (numbers come only from slots)")
        else:
            kept.append({"text": _SLOT.sub(lambda m: slots[m.group(1)], text), "cites": cites, "source": "model"})
    return kept, dropped


def unknowns(case: Case, predictions: Sequence[Prediction]) -> list[str]:
    """'What we don't know', from code: evidence gaps, join gaps, unavailable metrics and undecidable predictions."""
    out = list(case.evidence_gaps) + list(case.join_gaps)
    for f in case.findings:
        out += [f"metric unavailable: {u}" for u in f.unavailable]
    if not any(r.signal == "trace" for r in case.scope.evidence.records()):
        out.append("traces: no span for the failing edge")
    out += [f"{p.id} ({p.candidate_id} {p.kind}={p.value}): {p.reason}" for p in predictions if p.verdict == "no_data"]
    return list(dict.fromkeys(out))


def template_explanation(case: Case, d: Decision) -> list[dict[str, Any]]:
    """Code-built fallback narrative (labelled; not a model output)."""
    s = slot_values(case, d.candidate_id)
    if d.decision == "propose" and d.candidate_id:
        text = (
            f"{s.get('target', '?')} ({s.get('change_ref', '?')}: {s.get('field_change', '?')}) is proposed as the "
            f"cause of {s.get('mechanism', '?')} at {s.get('callee', '?')}."
        )
        cites = list(d.prediction_ids[:2]) + list(d.evidence_ids[:2])
    else:
        text = f"No cause is proposed ({d.decision}): {d.reason}."
        cites = []
    return [{"text": text, "cites": cites, "source": "template"}]


def visible_evidence(case: Case, limit: int = 12) -> list[dict[str, Any]]:
    """Evidence lines for the local roles: summaries only. Free text (log bodies, commit messages) never reaches
    these roles, so there is no injected text for them to follow; the record alias still resolves server-side."""
    out = []
    for d in evidence_digest(case, limit):
        r = case.scope.evidence.resolve(d["alias"])
        summary = d["summary"]
        if r is not None and r.untrusted_text and r.signal in ("log", "change"):
            summary = summary.split(": ", 1)[0] + ": <free text withheld>"
        out.append({"alias": d["alias"], "signal": d["signal"], "summary": summary[:160]})
    return out
