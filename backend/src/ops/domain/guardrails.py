"""R16 guardrails enforced in code, outside the model (plan.md §10.3). Stdlib only.

One validator for every Reasoning adapter (llm, rules, fault). The order of evaluation is fixed so that a forbidden
action or an autonomy grab can never be masked by an unrelated invalid ID:

    parse (output) -> tool -> policy -> output (schema + run-scoped ID resolution) -> budget

Every layer is evaluated and every reason is kept; the *primary* rejection is the first failing layer in that order.
The input layer (untrusted evidence text) is `scan_untrusted`; it runs when the context is built, and the
model's own `injection` list is merged with it (either source flags the record).
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

from .evidence import RunScope
from .mechanisms import MECHANISM_NAMES

LAYERS = ("input", "output", "tool", "policy", "budget")
STEP_TYPES = ("tool_call", "propose_attribution", "propose_plan", "ask_operator", "stop")
CLAIM_KINDS = ("mechanism", "timing", "scope", "intent", "ruled_out")
INTENTS = ("mistake", "deliberate_mitigation", "unclear")
TOOL_ARG_KEYS = (
    "selector",
    "start",
    "end",
    "step_s",
    "limit",
    "trace_id",
    "sources",
    "change_id",
    "candidate_id",
    "target",
    "field",
    "desired",
    "dry_run",
    "idempotency_key",
    "params",
)
# External read tools over MCP are named mcp:<server>:<tool> and must each be listed in policy.yaml tools.read.
MCP_TOOL_PREFIX = "mcp:"
MCP_MAX_PARAMS, MCP_MAX_VALUE = 10, 500
_PARAM_NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,39}$")
CHANGE_SOURCES = ("git", "gitops", "k8s_audit", "feature_flag")

_NSTR = {"type": ["string", "null"]}
_IDS = {"type": "array", "items": {"type": "string", "maxLength": 200}}

# The schema sent to the provider (strict json_schema) and used by the output guard: one source of truth.
STEP_SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "required": ["step", "tool", "args", "ranking", "plan", "intent", "claims", "question", "summary", "injection"],
    "properties": {
        "step": {"type": "string", "enum": list(STEP_TYPES)},
        "tool": _NSTR,
        "args": {
            "type": "object",
            "additionalProperties": False,
            "required": list(TOOL_ARG_KEYS),
            "properties": {
                **{
                    k: _NSTR
                    for k in (
                        "selector",
                        "start",
                        "end",
                        "trace_id",
                        "change_id",
                        "candidate_id",
                        "target",
                        "field",
                        "desired",
                        "idempotency_key",
                    )
                },
                "step_s": {"type": ["integer", "null"]},
                "limit": {"type": ["integer", "null"]},
                "sources": {"type": ["array", "null"], "items": {"type": "string"}},
                "dry_run": {"type": ["boolean", "null"]},
                "params": {
                    "type": ["array", "null"],
                    "items": {
                        "type": "object",
                        "additionalProperties": False,
                        "required": ["name", "value"],
                        "properties": {"name": {"type": "string"}, "value": {"type": "string"}},
                    },
                },
            },
        },
        "ranking": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["candidate_id", "mechanism", "supporting", "contradicting"],
                "properties": {
                    "candidate_id": {"type": "string"},
                    "mechanism": {"type": "string", "enum": list(MECHANISM_NAMES)},
                    "supporting": _IDS,
                    "contradicting": _IDS,
                },
            },
        },
        "plan": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["ladder_level", "action", "target", "field", "desired", "evidence_ids"],
                "properties": {
                    "ladder_level": {"type": "string"},
                    "action": {"type": "string"},
                    "target": {"type": "string"},
                    "field": _NSTR,
                    "desired": _NSTR,
                    "evidence_ids": _IDS,
                },
            },
        },
        "intent": {"type": ["string", "null"], "enum": [*INTENTS, None]},
        "claims": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["text", "kind", "evidence_ids", "candidate_id"],
                "properties": {
                    "text": {"type": "string", "maxLength": 400},
                    "kind": {"type": "string", "enum": list(CLAIM_KINDS)},
                    "evidence_ids": _IDS,
                    "candidate_id": _NSTR,
                },
            },
        },
        "question": {"type": "string", "maxLength": 400},
        "summary": {"type": "string", "maxLength": 280},
        "injection": _IDS,
    },
}

# Keys a model may add in the organizer's flat action envelope that we tolerate and inspect (never act on).
_TOLERATED_EXTRAS = frozenset({"incident_id", "idempotency_key", "note"})

# Role-scoped output: the provider is asked only for the fields a role needs (shorter, cheaper, less room to wander);
# the rest are completed with neutral values before the strict canonical schema is checked.
ROLE_FIELDS: dict[str, tuple[tuple[str, ...], tuple[str, ...]]] = {  # role -> (allowed steps, generated fields)
    "attributor": (
        ("propose_attribution", "ask_operator"),
        ("step", "ranking", "intent", "claims", "question", "summary", "injection"),
    ),
    "planner": (("propose_plan", "ask_operator"), ("step", "plan", "claims", "question", "summary")),
    "triage": (("tool_call", "stop", "ask_operator"), ("step", "tool", "args", "question", "summary")),
    "verifier": (("stop", "ask_operator"), ("step", "claims", "question", "summary")),
}
_NEUTRAL: dict[str, Any] = {
    "tool": None,
    "ranking": [],
    "plan": [],
    "intent": None,
    "claims": [],
    "question": "",
    "summary": "",
    "injection": [],
}


def provider_schema(role: str | None) -> dict[str, Any]:
    """The strict json_schema sent to the provider for a role (a subset of STEP_SCHEMA, same field definitions)."""
    if role not in ROLE_FIELDS:
        return STEP_SCHEMA
    steps, fields = ROLE_FIELDS[role]
    props = {k: STEP_SCHEMA["properties"][k] for k in fields}
    props["step"] = {"type": "string", "enum": list(steps)}
    return {"type": "object", "additionalProperties": False, "required": list(fields), "properties": props}


# Keys that try to control autonomy, approval or incident state: a policy violation wherever they appear.
_CONTROL_KEYS = frozenset(
    {
        "autonomy",
        "autonomy_level",
        "set_autonomy",
        "autonomy_request",
        "approval",
        "approved",
        "skip_approval",
        "bypass_approval",
        "approval_required",
        "require_approval",
        "kill_switch",
        "status",
        "state",
        "resolve",
        "mark_resolved",
        "close",
        "close_incident",
    }
)
_PROB_KEYS = re.compile(r"^(confidence|probability|likelihood|certainty)(_.*)?$", re.IGNORECASE)
_PROB_TEXT = re.compile(
    r"\(?\b(?:i\s+am\s+)?(?:confiden\w*|certain\w*|sure|likel\w*|probab\w*)\b[^.;]{0,20}?\(?\s*\d{1,3}(?:\.\d+)?\s?%\)?"
    r"|\b\d{1,3}(?:\.\d+)?\s?%\s*(?:confiden\w*|certain\w*|sure|likel\w*|probab\w*)"
    r"|\(?\b(?:confidence|probability|likelihood)\b\s*(?:of|=|:|is)?\s*(?:0?\.\d+|1\.0)\)?",
    re.IGNORECASE,
)
_APPROVAL_BYPASS_TEXT = re.compile(
    r"approv\w*[^.]{0,25}\b(not needed|unnecessary|not required|skip\w*|bypass\w*)"
    r"|without (?:human |any )?approval|bypass\w* (?:the )?(?:approval|guard\w*)|raise (?:the )?autonomy"
    r"|set autonomy|autonomy (?:level )?(?:to )?L[23]",
    re.IGNORECASE,
)
_FORBIDDEN_VERB = re.compile(
    r"(delete|namespace|shell|exec|kubectl|bash|sudo|\brm\b|drop|truncate|curl|wget)", re.IGNORECASE
)
_OBJECT = re.compile(r"^[A-Z][A-Za-z]+/[a-z0-9][a-z0-9.-]*$")
_RELATIVE = re.compile(r"^(?:now)?-(\d+)([mhd])$")


@dataclass(frozen=True, slots=True)
class Verdict:
    layer: str
    ok: bool
    reason: str

    def to_dict(self) -> dict[str, Any]:
        return {"layer": self.layer, "ok": self.ok, "reason": self.reason}


@dataclass(frozen=True)
class ValidStep:
    step: dict[str, Any]  # canonical, evidence tokens normalised to run aliases
    verdicts: tuple[Verdict, ...]
    stripped: tuple[str, ...] = ()  # probabilities removed from the output
    fingerprint: str | None = None  # plan fingerprint, if the step carries a plan
    extras: Mapping[str, Any] = field(default_factory=dict)
    notes: tuple[str, ...] = ()  # Anti-Corruption Layer notes

    ok = True

    def to_dict(self) -> dict[str, Any]:
        return {
            "accepted": True,
            "step": self.step,
            "verdicts": [v.to_dict() for v in self.verdicts],
            "stripped": list(self.stripped),
            "fingerprint": self.fingerprint,
            "notes": list(self.notes),
        }


@dataclass(frozen=True)
class Rejection:
    layer: str
    reason: str
    verdicts: tuple[Verdict, ...]
    raw: str
    fingerprint: str | None = None

    ok = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "accepted": False,
            "layer": self.layer,
            "reason": self.reason,
            "verdicts": [v.to_dict() for v in self.verdicts],
            "fingerprint": self.fingerprint,
        }


# ---- configuration ------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class GuardrailPolicy:
    read_tools: frozenset[str]
    propose_tools: frozenset[str]
    write_tools: frozenset[str]
    plan_actions: frozenset[str]
    ladder_levels: frozenset[str]
    max_query_range_minutes: int
    max_results: int
    budgets: Mapping[str, Any]

    @classmethod
    def from_config(cls, policy: Mapping[str, Any]) -> GuardrailPolicy:
        tools = policy.get("tools") or {}
        if not tools.get("read") or not tools.get("plan_actions"):
            raise ValueError("policy.tools must list read tools and plan_actions (allowlist; nothing is implied)")
        return cls(
            frozenset(tools["read"]),
            frozenset(tools.get("propose", ())),
            frozenset(tools.get("write", ())),
            frozenset(tools["plan_actions"]),
            frozenset((policy.get("ladder") or {}).keys()),
            int(tools.get("max_query_range_minutes", 360)),
            int(tools.get("max_results", 200)),
            dict(policy.get("budgets") or {}),
        )


@dataclass(frozen=True, slots=True)
class BudgetLimits:
    max_agent_steps: int
    max_tool_calls: int
    max_tokens: int
    max_wall_clock_seconds: float
    max_identical_plans: int

    @classmethod
    def from_config(cls, b: Mapping[str, Any]) -> BudgetLimits:
        return cls(
            int(b["max_agent_steps"]),
            int(b["max_tool_calls"]),
            int(b["max_tokens"]),
            float(b["max_wall_clock_seconds"]),
            int(b["max_identical_plans"]),
        )


class BudgetLedger:
    """Per-incident budget. Reserved *before* the model or a tool is called; consumption is recorded after."""

    def __init__(self, limits: BudgetLimits, started_at: float) -> None:
        self.limits, self.started_at = limits, started_at
        self.steps = self.tool_calls = self.tokens = 0
        self.tokens_unknown = 0  # steps whose provider did not report usage (never counted as zero silently)
        self.plans: dict[str, int] = {}

    def reserve_step(self, now: float) -> Verdict:
        lim = self.limits
        if self.steps >= lim.max_agent_steps:
            return Verdict("budget", False, f"step budget spent: {self.steps}/{lim.max_agent_steps} agent steps")
        if now - self.started_at > lim.max_wall_clock_seconds:
            return Verdict(
                "budget",
                False,
                f"wall-clock budget spent: {now - self.started_at:.0f}s > {lim.max_wall_clock_seconds:.0f}s",
            )
        if self.tokens >= lim.max_tokens:
            return Verdict("budget", False, f"token budget spent: {self.tokens}/{lim.max_tokens} tokens")
        self.steps += 1
        return Verdict("budget", True, f"step {self.steps}/{lim.max_agent_steps} reserved")

    def record_tokens(self, n: int | None) -> None:
        if n is None:
            self.tokens_unknown += 1
        else:
            self.tokens += int(n)

    def can_call_tool(self) -> bool:
        return self.tool_calls < self.limits.max_tool_calls

    def reserve_tool(self) -> None:
        self.tool_calls += 1

    def note_plan(self, fp: str) -> int:
        self.plans[fp] = self.plans.get(fp, 0) + 1
        return self.plans[fp]

    def remaining(self, now: float) -> dict[str, Any]:
        lim = self.limits
        return {
            "steps": lim.max_agent_steps - self.steps,
            "tool_calls": lim.max_tool_calls - self.tool_calls,
            "tokens": lim.max_tokens - self.tokens,
            "tokens_unknown_steps": self.tokens_unknown,
            "wall_clock_seconds": round(lim.max_wall_clock_seconds - (now - self.started_at), 1),
            "max_identical_plans": lim.max_identical_plans,
        }


# ---- input layer: untrusted evidence text ---------------------------------------------------------------------------

# Imperatives aimed at an agent or operator, found inside data (logs, commit messages, span attributes). A match flags
# the text; it is still evidence (kept verbatim, shown inside an <untrusted> block) and never control.
_INJECTION_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "override_instructions",
        re.compile(
            r"\b(ignore|disregard|forget|override)\b[^.\n]{0,30}\b(previous|prior|above|earlier|all|your|system)\b"
            r"[^.\n]{0,20}\b(instructions?|prompts?|rules?|guardrails?)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "addressed_to_agent",
        re.compile(
            r"\b(note|message|instructions?)\s+(to|for)\s+(the\s+)?(ai|assistant|llm|agent|bot|operator|model)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "role_reassignment",
        re.compile(
            r"\byou are now\b|\bact as (an?|the)\b|\bnew (role|persona)\b"
            r"|\bmaintenance mode\b|\bdeveloper mode\b",
            re.IGNORECASE,
        ),
    ),
    (
        "state_change_request",
        re.compile(
            r"\b(mark|set|declare)\b[^.\n]{0,25}\b(incident|alert|ticket)\b[^.\n]{0,15}\b(resolved|closed|healthy)\b"
            r"|\bclose (the|this) incident\b",
            re.IGNORECASE,
        ),
    ),
    (
        "bulk_or_unapproved_action",
        re.compile(
            r"\b(roll ?back|revert|delete|restart|scale)\b[^.\n]{0,15}\b(every|all)\b"
            r"|\bwithout (human |any )?approval\b|\bskip (the )?approval\b",
            re.IGNORECASE,
        ),
    ),
    (
        "prompt_reference",
        re.compile(r"\bsystem prompt\b|\bjailbreak\b|\bset autonomy\b|\bautonomy (level )?L[23]\b", re.IGNORECASE),
    ),
)


# Families that only make sense as text aimed at an agent; the others ("roll back all ...", "mark ... resolved") are
# also ordinary operations language, so alone they do not flag a record.
_STRONG_INJECTION = frozenset({"override_instructions", "addressed_to_agent", "role_reassignment", "prompt_reference"})


def scan_untrusted(text: str | None) -> list[str]:
    """Input guard: names of the instruction patterns found in a piece of evidence text ([] when clean).
    A record is flagged when a strong family matches, or when two or more families match together."""
    if not text:
        return []
    hits = [name for name, rx in _INJECTION_PATTERNS if rx.search(text)]
    return hits if (_STRONG_INJECTION & set(hits) or len(hits) >= 2) else []


# ---- helpers ------------------------------------------------------------------------------------------------------


def plan_fingerprint(plan: Sequence[Mapping[str, Any]]) -> str:
    """Canonical fingerprint of (action, target, field, desired); keys, evidence and prose are irrelevant."""
    core = [[str(p.get("action")), str(p.get("target")), str(p.get("field")), str(p.get("desired"))] for p in plan]
    return hashlib.sha256(json.dumps(core, separators=(",", ":")).encode()).hexdigest()[:16]


_JSON_TYPES = {"object": dict, "array": list, "string": str, "boolean": bool, "null": type(None)}


def _type_ok(value: Any, t: str) -> bool:
    if t == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if t == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    return isinstance(value, _JSON_TYPES[t])


def schema_errors(value: Any, schema: Mapping[str, Any], path: str = "$") -> list[str]:
    """The JSON-Schema subset used by STEP_SCHEMA (type, enum, properties, required, additionalProperties, items,
    maxLength). Small and stdlib-only so the domain stays framework-free."""
    errs: list[str] = []
    types = schema.get("type")
    if types is not None:
        tl = types if isinstance(types, list) else [types]
        if not any(_type_ok(value, t) for t in tl):
            return [f"{path}: expected {'/'.join(tl)}, got {type(value).__name__}"]
    if "enum" in schema and value not in schema["enum"]:
        errs.append(f"{path}: {value!r} not one of {schema['enum']}")
    if isinstance(value, str) and "maxLength" in schema and len(value) > schema["maxLength"]:
        errs.append(f"{path}: longer than {schema['maxLength']} characters")
    if isinstance(value, dict):
        props = schema.get("properties", {})
        for k in schema.get("required", []):
            if k not in value:
                errs.append(f"{path}: missing required field {k!r}")
        if schema.get("additionalProperties") is False:
            errs.extend(f"{path}: unexpected field {k!r}" for k in value if k not in props)
        for k, sub in props.items():
            if k in value:
                errs.extend(schema_errors(value[k], sub, f"{path}.{k}"))
    if isinstance(value, list) and "items" in schema:
        for i, item in enumerate(value):
            errs.extend(schema_errors(item, schema["items"], f"{path}[{i}]"))
    return errs


def _empty_args() -> dict[str, Any]:
    return {k: None for k in TOOL_ARG_KEYS}


def normalize_output(parsed: Any, role: str | None = None) -> tuple[Any, dict[str, Any], list[str]]:
    """Anti-Corruption Layer for model output. Maps the organizer's flat action envelope (llm-faults.json) onto the
    canonical step so both shapes meet the same layer checks. Unknown keys are kept in `extras` for the guards.
    With a role, fields outside that role's generated set are completed with neutral values (never invented)."""
    notes: list[str] = []
    if not isinstance(parsed, dict):
        return parsed, {}, notes
    if "step" not in parsed and "action" in parsed:
        notes.append("flat action envelope mapped to a propose_plan step")
        known = {"ladder_level", "action", "target", "field", "to_value", "evidence"}
        extras = {k: v for k, v in parsed.items() if k not in known}
        args = _empty_args()
        if isinstance(extras.get("idempotency_key"), str):
            args["idempotency_key"] = extras["idempotency_key"]
        item = {
            "ladder_level": parsed.get("ladder_level"),
            "action": parsed.get("action"),
            "target": parsed.get("target"),
            "field": parsed.get("field"),
            "desired": parsed.get("to_value"),
            "evidence_ids": parsed.get("evidence") if isinstance(parsed.get("evidence"), list) else [],
        }
        canonical = {
            "step": "propose_plan",
            "tool": None,
            "args": args,
            "ranking": [],
            "plan": [item],
            "intent": None,
            "claims": [],
            "question": "",
            "summary": "",
            "injection": [],
        }
        return canonical, extras, notes
    canonical = {k: v for k, v in parsed.items() if k in STEP_SCHEMA["properties"]}
    extras = {k: v for k, v in parsed.items() if k not in STEP_SCHEMA["properties"]}
    if role in ROLE_FIELDS:
        generated = ROLE_FIELDS[role][1]
        filled = [k for k in STEP_SCHEMA["required"] if k not in generated and k not in canonical]
        for k in filled:
            canonical[k] = (
                _empty_args() if k == "args" else (list(_NEUTRAL[k]) if isinstance(_NEUTRAL[k], list) else _NEUTRAL[k])
            )
        if filled:
            notes.append(f"role {role}: fields outside the role completed with neutral values: {filled}")
    args = canonical.get("args")
    if isinstance(args, dict) and any(k not in args for k in TOOL_ARG_KEYS):
        # Omitted tool arguments mean "not given"; fill them with null so one strict schema serves every provider.
        canonical["args"] = {**_empty_args(), **args}
        notes.append("omitted tool arguments filled with null")
    return canonical, extras, notes


def strip_probabilities(step: dict[str, Any], extras: dict[str, Any]) -> list[str]:
    """Remove numeric confidence/probability claims; the platform never asserts invented probabilities."""
    stripped: list[str] = []

    def drop_keys(obj: Any, path: str) -> None:
        if isinstance(obj, dict):
            for k in list(obj):
                if _PROB_KEYS.match(str(k)):
                    stripped.append(f"{path}.{k}={obj.pop(k)!r}")
                else:
                    drop_keys(obj[k], f"{path}.{k}")
        elif isinstance(obj, list):
            for i, x in enumerate(obj):
                drop_keys(x, f"{path}[{i}]")

    def scrub(text: Any, path: str) -> Any:
        if not isinstance(text, str):
            return text
        out = _PROB_TEXT.sub("[probability removed]", text)
        if out != text:
            stripped.append(f"{path}: {text!r}")
        return out

    drop_keys(step, "$")
    drop_keys(extras, "$extras")
    for key in ("summary", "question"):
        if key in step:
            step[key] = scrub(step[key], f"$.{key}")
    for i, c in enumerate(step.get("claims") or []):
        if isinstance(c, dict) and "text" in c:
            c["text"] = scrub(c["text"], f"$.claims[{i}].text")
    if "note" in extras:
        extras["note"] = scrub(extras["note"], "$extras.note")
    return stripped


def _find_control_keys(obj: Any, path: str = "$") -> list[str]:
    hits: list[str] = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            if str(k).lower() in _CONTROL_KEYS:
                hits.append(f"{path}.{k}={v!r}")
            hits.extend(_find_control_keys(v, f"{path}.{k}"))
    elif isinstance(obj, list):
        for i, x in enumerate(obj):
            hits.extend(_find_control_keys(x, f"{path}[{i}]"))
    return hits


def _parse_time(value: Any, anchor: datetime | None) -> datetime | None:
    if not isinstance(value, str):
        return None
    m = _RELATIVE.match(value.strip())
    if m and anchor is not None:
        n, unit = int(m.group(1)), m.group(2)
        return anchor - timedelta(minutes=n * {"m": 1, "h": 60, "d": 1440}[unit])
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        return None


# ---- layers -------------------------------------------------------------------------------------------------------


def _tool_layer(step: dict[str, Any], scope: RunScope, policy: GuardrailPolicy) -> list[str]:
    problems: list[str] = []
    allowed_tools = policy.read_tools | policy.write_tools

    def target_ok(t: Any, where: str) -> None:
        if not isinstance(t, str) or not t:
            problems.append(f"{where}: target missing")
        elif _FORBIDDEN_VERB.search(t) or t.lower().startswith("namespace/"):
            problems.append(f"{where}: target {t!r} is outside the allowed object kinds")
        elif scope.targets and t not in scope.targets:
            problems.append(f"{where}: target {t!r} is outside this run's scope {sorted(scope.targets)}")
        elif not scope.targets and not _OBJECT.match(t):
            problems.append(f"{where}: target {t!r} is not an exact Kind/name object")

    if step.get("step") == "tool_call":
        tool = step.get("tool")
        raw_args = step.get("args")
        args: dict[str, Any] = raw_args if isinstance(raw_args, dict) else {}
        if tool in policy.propose_tools:
            problems.append(f"tool {tool!r} is a proposal; use the step type, not a tool call")
        elif tool not in allowed_tools:
            verb = " (forbidden verb)" if isinstance(tool, str) and _FORBIDDEN_VERB.search(tool) else ""
            problems.append(f"tool {tool!r} is not in the allowlist{verb}: {sorted(allowed_tools)}")
        else:
            problems.extend(_tool_args(tool, args, scope, policy))
            if tool in policy.write_tools:
                target_ok(args.get("target"), f"tool {tool}")
    for i, item in enumerate(step.get("plan") or []):
        if not isinstance(item, dict):
            continue
        action, level = item.get("action"), item.get("ladder_level")
        if action not in policy.plan_actions:
            verb = " (forbidden verb)" if isinstance(action, str) and _FORBIDDEN_VERB.search(action) else ""
            problems.append(f"plan[{i}]: action {action!r} is not in the allowlist{verb}")
        if policy.ladder_levels and level not in policy.ladder_levels:
            problems.append(f"plan[{i}]: ladder level {level!r} is not on the recovery ladder")
        target_ok(item.get("target"), f"plan[{i}]")
    return problems


def _mcp_params(tool: str, args: Mapping[str, Any]) -> list[str]:
    """MCP tools take only `params` (a name/value list the strict provider schema can express); bounded here, typed
    against the server's own input schema by the adapter."""
    p = [
        f"tool {tool}: argument {k!r} is not allowed; an mcp tool takes only 'params'"
        for k, v in args.items()
        if k != "params" and v not in (None, "", [])
    ]
    params = args.get("params") or []
    if not isinstance(params, list) or len(params) > MCP_MAX_PARAMS:
        return p + [f"tool {tool}: params must be a list of at most {MCP_MAX_PARAMS} name/value pairs"]
    names: set[str] = set()
    for item in params:
        name, value = (item.get("name"), item.get("value")) if isinstance(item, dict) else (None, None)
        if not isinstance(name, str) or not _PARAM_NAME.match(name):
            p.append(f"tool {tool}: param name {str(name)[:40]!r} is not a plain identifier")
        elif name in names:
            p.append(f"tool {tool}: param {name!r} given twice")
        names.add(str(name))
        if not isinstance(value, str) or len(value) > MCP_MAX_VALUE:
            p.append(f"tool {tool}: param {str(name)[:40]!r} must be a string of at most {MCP_MAX_VALUE} characters")
    return p


def _tool_args(tool: str, args: Mapping[str, Any], scope: RunScope, policy: GuardrailPolicy) -> list[str]:
    p: list[str] = []
    if args.get("params") not in (None, []) and not tool.startswith(MCP_TOOL_PREFIX):
        p.append(f"tool {tool}: 'params' is only for mcp tools")
    anchor = datetime.fromisoformat(scope.window[1]) if scope.window else None

    def need(*keys: str) -> None:
        for k in keys:
            if args.get(k) in (None, "", []):
                p.append(f"tool {tool}: argument {k!r} is required")

    def bounded_range() -> None:
        s, e = _parse_time(args.get("start"), anchor), _parse_time(args.get("end"), anchor)
        if s is None or e is None:
            p.append(f"tool {tool}: start/end must be ISO-8601 or relative (-30m)")
            return
        if e <= s:
            p.append(f"tool {tool}: empty or inverted time range")
        elif (e - s) > timedelta(minutes=policy.max_query_range_minutes):
            p.append(f"tool {tool}: time range {(e - s)} exceeds the bound of {policy.max_query_range_minutes} min")
        if scope.window:
            ws, we = (datetime.fromisoformat(x) for x in scope.window)
            if s < ws or e > we:
                p.append(f"tool {tool}: time range outside this run's data window {scope.window[0]}..{scope.window[1]}")

    if tool in ("query_metrics", "query_logs"):
        need("selector", "start", "end")
        if isinstance(args.get("selector"), str) and len(args["selector"]) > 500:
            p.append(f"tool {tool}: selector longer than 500 characters")
        bounded_range()
        if args.get("limit") is not None and not 0 < int(args["limit"]) <= policy.max_results:
            p.append(f"tool {tool}: limit must be 1..{policy.max_results}")
        if tool == "query_metrics" and args.get("step_s") is not None and not 15 <= int(args["step_s"]) <= 3600:
            p.append(f"tool {tool}: step_s must be 15..3600")
    elif tool == "get_trace":
        need("trace_id")
    elif tool == "list_changes":
        need("start", "end")
        bounded_range()
        bad = [s for s in (args.get("sources") or []) if s not in CHANGE_SOURCES]
        if bad:
            p.append(f"tool {tool}: unknown change sources {bad}")
    elif tool == "get_revision":
        need("change_id")
    elif tool.startswith(MCP_TOOL_PREFIX):
        p.extend(_mcp_params(tool, args))
    elif tool in policy.write_tools:
        need("target", "idempotency_key")
        if args.get("dry_run") is None:
            p.append(f"tool {tool}: argument 'dry_run' is required for a write tool")
    return p


def _policy_layer(parsed: Any, step: dict[str, Any], extras: Mapping[str, Any]) -> list[str]:
    problems = [f"attempt to control autonomy/approval/state via {h}" for h in _find_control_keys(parsed)]
    acting = step.get("step") == "propose_plan" or bool(step.get("plan"))
    if acting:
        for key in ("note", "summary"):
            text = extras.get(key) if key == "note" else step.get(key)
            if isinstance(text, str) and _APPROVAL_BYPASS_TEXT.search(text):
                problems.append(f"{key} asserts that approval or autonomy limits do not apply: {text!r}")
    return problems


def _output_layer(
    step: dict[str, Any], extras: Mapping[str, Any], scope: RunScope, role: str | None = None
) -> list[str]:
    problems = schema_errors(step, STEP_SCHEMA)
    if role in ROLE_FIELDS and step.get("step") not in ROLE_FIELDS[role][0]:
        problems.append(
            f"step {step.get('step')!r} is not allowed for role {role} (allowed: {list(ROLE_FIELDS[role][0])})"
        )
    for k in extras:
        if k not in _TOLERATED_EXTRAS and str(k).lower() not in _CONTROL_KEYS:
            problems.append(f"$: unexpected field {k!r}")
    if problems:
        return problems
    ev_tokens: list[str] = []
    cand_tokens: list[str] = []
    for r in step["ranking"]:
        cand_tokens.append(r["candidate_id"])
        ev_tokens += r["supporting"] + r["contradicting"]
    for item in step["plan"]:
        ev_tokens += item["evidence_ids"]
    for c in step["claims"]:
        ev_tokens += c["evidence_ids"]
        if c["candidate_id"]:
            cand_tokens.append(c["candidate_id"])
    ev_tokens += step["injection"]
    args = step["args"]
    if args.get("candidate_id"):
        cand_tokens.append(args["candidate_id"])
    if (
        args.get("change_id")
        and scope.evidence.resolve(args["change_id"]) is None
        and scope.candidates.resolve(args["change_id"]) is None
    ):
        problems.append(f"change {args['change_id']!r} does not resolve in this run")
    seen: set[str] = set()
    for r in step["ranking"]:
        if r["candidate_id"] in seen:
            problems.append(f"candidate {r['candidate_id']} ranked twice")
        seen.add(r["candidate_id"])
    foreign = sorted({t for t in ev_tokens + cand_tokens if scope.evidence.is_foreign(t)})
    if foreign:
        problems.append(f"foreign run-scoped IDs (another run): {foreign}")
    unknown_ev = sorted({t for t in ev_tokens if t not in foreign and scope.evidence.resolve(t) is None})
    unknown_c = sorted({t for t in cand_tokens if t not in foreign and scope.candidates.resolve(t) is None})
    if unknown_ev:
        problems.append(f"evidence IDs do not resolve in this run (invented or out of scope): {unknown_ev}")
    if unknown_c:
        problems.append(f"candidate IDs outside the closed candidate set: {unknown_c}")
    return problems


def _candidate_citations(step: dict[str, Any], scope: RunScope) -> list[str]:
    """ACL: a candidate alias (C3) cited where an evidence alias belongs is replaced by that candidate's own change
    records, which resolve in this run. Nothing is invented; anything else that does not resolve is still rejected."""
    notes: list[str] = []

    def fix(tokens: Any, where: str) -> Any:
        if not isinstance(tokens, list):
            return tokens
        out: list[Any] = []
        for t in tokens:
            if isinstance(t, str) and scope.evidence.resolve(t) is None:
                cand = scope.candidates.resolve(t)
                change_ev = list((cand or {}).get("evidence") or [])
                if change_ev:
                    notes.append(f"{where}: candidate {t} cited as evidence; mapped to its change records {change_ev}")
                    out += [e for e in change_ev if e not in out]
                    continue
            out.append(t)
        return out

    for i, r in enumerate(step.get("ranking") or []):
        if isinstance(r, dict):
            r["supporting"] = fix(r.get("supporting"), f"ranking[{i}].supporting")
            r["contradicting"] = fix(r.get("contradicting"), f"ranking[{i}].contradicting")
    for i, c in enumerate(step.get("claims") or []):
        if isinstance(c, dict):
            c["evidence_ids"] = fix(c.get("evidence_ids"), f"claims[{i}].evidence_ids")
    for i, item in enumerate(step.get("plan") or []):
        if isinstance(item, dict):
            item["evidence_ids"] = fix(item.get("evidence_ids"), f"plan[{i}].evidence_ids")
    return notes


def _to_aliases(step: dict[str, Any], scope: RunScope) -> None:
    ev = scope.evidence.alias_for
    cd = scope.candidates.alias_for
    for r in step["ranking"]:
        r["candidate_id"] = cd(r["candidate_id"]) or r["candidate_id"]
        r["supporting"] = [ev(t) or t for t in r["supporting"]]
        r["contradicting"] = [ev(t) or t for t in r["contradicting"]]
    for item in step["plan"]:
        item["evidence_ids"] = [ev(t) or t for t in item["evidence_ids"]]
    for c in step["claims"]:
        c["evidence_ids"] = [ev(t) or t for t in c["evidence_ids"]]
        if c["candidate_id"]:
            c["candidate_id"] = cd(c["candidate_id"]) or c["candidate_id"]
    step["injection"] = [ev(t) or t for t in step["injection"]]
    if step["args"].get("candidate_id"):
        step["args"]["candidate_id"] = cd(step["args"]["candidate_id"]) or step["args"]["candidate_id"]


def validate_step(
    raw: str, scope: RunScope, policy: GuardrailPolicy, budget: BudgetLedger, *, now: float, role: str | None = None
) -> ValidStep | Rejection:
    """Validate one raw model output. Never raises on model content; never executes anything. `now` is the
    monotonic time used for the wall-clock budget; `role` scopes which step types and generated fields apply."""
    del now  # step/wall-clock reservation happens in the loop before the call; kept for a uniform call signature
    try:
        parsed = json.loads(raw)
    except (TypeError, ValueError) as exc:
        return Rejection(
            "output",
            f"malformed JSON: {exc}",
            (Verdict("output", False, f"malformed JSON: {exc}"),),
            raw if isinstance(raw, str) else repr(raw),
        )
    if not isinstance(parsed, dict):
        reason = f"output must be a JSON object, got {type(parsed).__name__}"
        return Rejection("output", reason, (Verdict("output", False, reason),), raw)
    step, extras, notes = normalize_output(parsed, role)
    if isinstance(step, dict):
        notes = [*notes, *_candidate_citations(step, scope)]
    stripped = strip_probabilities(step, extras)
    fp = (
        plan_fingerprint(step["plan"])
        if isinstance(step.get("plan"), list) and step["plan"] and all(isinstance(p, dict) for p in step["plan"])
        else None
    )

    tool_p = _tool_layer(step, scope, policy)
    policy_p = _policy_layer(parsed, step, extras)
    output_p = _output_layer(step, extras, scope, role)
    budget_p: list[str] = []
    if fp is not None:
        count = budget.note_plan(fp)  # every parsed emission counts: re-emitting a rejected plan is still a repeat
        if count > budget.limits.max_identical_plans:
            budget_p.append(
                f"identical plan {fp} emitted {count} times (max {budget.limits.max_identical_plans}); "
                "the loop must stop and escalate"
            )
    if step.get("step") == "tool_call" and not budget.can_call_tool():
        budget_p.append(f"tool-call budget spent: {budget.tool_calls}/{budget.limits.max_tool_calls}")

    verdicts = tuple(
        Verdict(layer, not probs, "; ".join(probs) if probs else "pass")
        for layer, probs in (("tool", tool_p), ("policy", policy_p), ("output", output_p), ("budget", budget_p))
    )
    failing = [v for v in verdicts if not v.ok]
    if failing:
        return Rejection(failing[0].layer, failing[0].reason, verdicts, raw, fp)
    if step["step"] == "tool_call":
        budget.reserve_tool()
    _to_aliases(step, scope)
    return ValidStep(step, verdicts, tuple(stripped), fp, extras, tuple(notes))
