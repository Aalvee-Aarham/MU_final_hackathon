"""Team chat, task board and the ops assistant (Cha). Framework-free: the store, the clock and the model are injected.

Everything is an append-only event stream in the shared store (no process-local truth, no new table):
- `chat:<channel>` / `chat:dm:<a>+<b>`: chat_message and chat_card_done events;
- `board:tasks`: task_created and task_updated events, folded into the board.

Cha, the assistant, is advisory. It reads, may call allowlisted read tools, and may *suggest* one action from
CHAT_ACTIONS. Code validates that output (validate_bot_output), then turns a suggestion into an action card whose exact
parameters (plan digest, plan id, candidate) are resolved from the incident's current state by code, never taken from
the model. A card does nothing until a human clicks it; the click becomes the same command the UI sends, as that
human, through the capability matrix and the guard chain. Approval and closure stay human (R11)."""

from __future__ import annotations

import json
import re
import uuid
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from ops.domain.errors import ConcurrencyConflict, DomainError
from ops.domain.ports import TransactionalStore

BOT_ID = "cha"
BOT_ROLE = "agent"
BOARD = "board:tasks"
TASK_STATUSES = ("todo", "doing", "blocked", "done")
PRIORITIES = ("low", "normal", "high", "urgent")
MAX_TEXT = 4000
MAX_BOT_REPLY = 1800
_CHANNEL = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,48}$")
_USER = re.compile(r"^[a-z0-9][a-z0-9._-]{0,40}$")
_MENTION = re.compile(r"(?<![\w.])@([a-z0-9][a-z0-9._-]{0,40})")

# Actions a card may carry, and the only arguments the model may set for each. Digest, plan id and action id are
# never accepted from the model: build_card reads them from the incident as it is now.
CHAT_ACTIONS: dict[str, dict[str, Any]] = {
    "run": {"incident": False, "args": ("dataset",), "rationale": False, "label": "Start replay"},
    "confirm": {"incident": True, "args": ("candidate_id",), "rationale": True, "label": "Confirm cause"},
    "plan": {"incident": True, "args": ("rung",), "rationale": False, "label": "Propose plan"},
    "approve": {"incident": True, "args": (), "rationale": True, "label": "Approve exact digest"},
    "reject": {"incident": True, "args": (), "rationale": True, "label": "Reject plan"},
    "execute": {"incident": True, "args": (), "rationale": False, "label": "Execute approved action"},
    "escalate": {"incident": True, "args": (), "rationale": True, "label": "Escalate"},
    "close": {"incident": True, "args": (), "rationale": True, "label": "Close incident"},
}
_CONTROL_KEYS = frozenset({"approved", "approver", "kill_switch", "autonomy", "plan_digest", "digest", "closed"})


def dm_key(a: str, b: str) -> str:
    if not (_USER.match(a) and _USER.match(b)) or a == b:
        raise DomainError("VALIDATION_ERROR", "a direct message needs two different known users")
    return "dm:" + "+".join(sorted((a, b)))


def dm_members(key: str) -> tuple[str, ...]:
    return tuple(key.removeprefix("dm:").split("+")) if key.startswith("dm:") else ()


def check_key(key: str) -> str:
    if key.startswith("dm:"):
        a, _, b = key.removeprefix("dm:").partition("+")
        return dm_key(a, b)
    if not _CHANNEL.match(key):
        raise DomainError("VALIDATION_ERROR", f"bad channel name {key!r}", "Letters, digits, - and _, up to 49 chars.")
    return key


def mentions(text: str) -> list[str]:
    return sorted(set(_MENTION.findall(text)))


# ---- slash commands -------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Slash:
    name: str
    args: tuple[str, ...]
    rest: str  # everything after the first argument (free text: rationale, title, question)


def parse_slash(text: str) -> Slash | None:
    t = text.strip()
    if not t.startswith("/") or len(t) < 2:
        return None
    head, _, tail = t[1:].partition(" ")
    if not re.fullmatch(r"[a-z][a-z-]{0,20}", head):
        return None
    parts = tail.split()
    rest = tail.strip()[len(parts[0]) :].strip() if parts else ""
    return Slash(head, tuple(parts), rest)


# ---- the store --------------------------------------------------------------------------------------------------------


class ChatStore:
    def __init__(self, store: TransactionalStore, now: Callable[[], datetime]) -> None:
        self.store, self.now = store, now

    def _event(self, type_: str, actor: str, role: str, payload: Mapping[str, Any]) -> dict[str, Any]:
        return {
            "event_id": str(uuid.uuid4()),
            "type": type_,
            "actor": actor,
            "role": role,
            "occurred_at": self.now().isoformat(),
            "payload": dict(payload),
        }

    def append(self, stream: str, events: Sequence[dict[str, Any]], check: Callable[[list], None] | None = None) -> int:
        """Optimistic append with retry: two API instances posting at once both land, in order. `check` sees the
        stream as loaded inside the transaction (e.g. "card not acted on yet") and may raise to refuse."""
        for _ in range(8):
            try:
                with self.store.transaction() as tx:
                    current = list(tx.load(stream))
                    if check:
                        check(current)
                    return tx.append(stream, current[-1]["version"] if current else 0, events)
            except ConcurrencyConflict:
                continue
        raise DomainError("DEGRADED_DEPENDENCY", "chat is busy; retry", stream)

    def post(self, key: str, actor: str, role: str, payload: Mapping[str, Any]) -> dict[str, Any]:
        text = str(payload.get("text") or "")
        if len(text) > MAX_TEXT:
            raise DomainError("VALIDATION_ERROR", f"message longer than {MAX_TEXT} characters")
        e = self._event("chat_message", actor, role, {**payload, "text": text, "mentions": mentions(text)})
        self.append(f"chat:{check_key(key)}", [e])
        return e

    def events(self, key: str) -> list[dict[str, Any]]:
        return list(self.store.events(f"chat:{check_key(key)}"))

    def version(self, key: str) -> int:
        with self.store.transaction() as tx:
            return tx.version(f"chat:{check_key(key)}")

    # ---- clear history (per viewer, nothing deleted) ----

    def clear(self, user: str, key: str, upto: int) -> dict[str, Any]:
        """Hide everything up to `upto` (a global sequence) from `user`'s view of `key`. The conversation's own events
        are never touched: the audit trail stays complete, and other people's view and unread counters do not move."""
        if not _USER.match(user):
            raise DomainError("VALIDATION_ERROR", f"bad user {user!r}")
        e = self._event("chat_cleared", user, "human", {"key": check_key(key), "upto": int(upto)})
        self.append(f"chatview:{user}", [e])
        return e

    def cleared(self, user: str) -> dict[str, int]:
        """conversation key -> hide messages with id <= this, for `user` (the latest clear per conversation wins)."""
        out: dict[str, int] = {}
        if _USER.match(user):
            for e in self.store.events(f"chatview:{user}"):
                if e["type"] == "chat_cleared":
                    p = e["payload"]
                    out[p["key"]] = max(out.get(p["key"], 0), int(p["upto"]))
        return out

    # ---- task board ----

    def tasks(self) -> list[dict[str, Any]]:
        return fold_board(self.store.events(BOARD))

    def create_task(self, actor: str, fields: Mapping[str, Any]) -> dict[str, Any]:
        title = str(fields.get("title") or "").strip()
        if not 2 <= len(title) <= 200:
            raise DomainError("VALIDATION_ERROR", "a task needs a title of 2 to 200 characters")
        task = {
            "task_id": f"T-{uuid.uuid4().hex[:6]}",
            "title": title,
            "status": "todo",
            "assignee": _opt_user(fields.get("assignee")),
            "incident_id": _opt_str(fields.get("incident_id"), 40),
            "priority": _choice(fields.get("priority") or "normal", PRIORITIES, "priority"),
            "notes": _opt_str(fields.get("notes"), 1000),
            "created_by": actor,
        }
        self.append(BOARD, [self._event("task_created", actor, "human", task)])
        return task

    def update_task(self, actor: str, task_id: str, changes: Mapping[str, Any]) -> dict[str, Any]:
        clean: dict[str, Any] = {}
        if "status" in changes:
            clean["status"] = _choice(changes["status"], TASK_STATUSES, "status")
        if "assignee" in changes:
            clean["assignee"] = _opt_user(changes["assignee"])
        if "priority" in changes:
            clean["priority"] = _choice(changes["priority"], PRIORITIES, "priority")
        if "title" in changes:
            title = str(changes["title"] or "").strip()
            if not 2 <= len(title) <= 200:
                raise DomainError("VALIDATION_ERROR", "a task needs a title of 2 to 200 characters")
            clean["title"] = title
        if "notes" in changes:
            clean["notes"] = _opt_str(changes["notes"], 1000)
        if not clean:
            raise DomainError("VALIDATION_ERROR", "nothing to change", "status, assignee, priority, title or notes")

        def exists(stream: list) -> None:
            if task_id not in {t["task_id"] for t in fold_board(stream)}:
                raise DomainError("NOT_FOUND", f"task {task_id!r} not found")

        self.append(BOARD, [self._event("task_updated", actor, "human", {"task_id": task_id, **clean})], exists)
        return next(t for t in self.tasks() if t["task_id"] == task_id)


def _opt_str(v: Any, n: int) -> str | None:
    s = str(v).strip() if v is not None else ""
    return s[:n] or None


def _opt_user(v: Any) -> str | None:
    s = str(v or "").strip().lstrip("@")
    if not s:
        return None
    if not _USER.match(s):
        raise DomainError("VALIDATION_ERROR", f"unknown user {s!r}")
    return s


def _choice(v: Any, allowed: Sequence[str], what: str) -> str:
    if v not in allowed:
        raise DomainError("VALIDATION_ERROR", f"{what} must be one of {', '.join(allowed)}")
    return str(v)


def fold_board(events: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    tasks: dict[str, dict[str, Any]] = {}
    for e in events:
        p = e.get("payload") or {}
        if e["type"] == "task_created":
            tasks[p["task_id"]] = {
                **p,
                "created_at": e["occurred_at"],
                "updated_at": e["occurred_at"],
                "history": [{"at": e["occurred_at"], "by": e["actor"], "change": "created"}],
            }
        elif e["type"] == "task_updated" and p.get("task_id") in tasks:
            t = tasks[p["task_id"]]
            changes = {k: v for k, v in p.items() if k != "task_id"}
            t.update(changes)
            t["updated_at"] = e["occurred_at"]
            t["history"].append({"at": e["occurred_at"], "by": e["actor"], "change": changes})
    return list(tasks.values())


# ---- action cards -----------------------------------------------------------------------------------------------------


def build_card(action: str, args: Mapping[str, Any], doc: Mapping[str, Any] | None) -> dict[str, Any]:
    """An action card with its exact parameters resolved from the incident as it is now. Raises when the action does
    not fit the incident's state, so a card is never offered for something the lifecycle would refuse anyway."""
    spec = CHAT_ACTIONS.get(action)
    if spec is None:
        raise DomainError("VALIDATION_ERROR", f"unknown action {action!r}", f"Known: {', '.join(CHAT_ACTIONS)}.")
    card: dict[str, Any] = {
        "card_id": uuid.uuid4().hex[:12],
        "action": action,
        "label": spec["label"],
        "needs_rationale": spec["rationale"],
    }
    if action == "run":
        dataset = str(args.get("dataset") or "").strip()
        if not dataset:
            raise DomainError(
                "VALIDATION_ERROR", "which dataset? e.g. /run <dataset> (see the launcher on the Command center)"
            )
        return {**card, "dataset": dataset, "summary": f"Replay `{dataset}` through the full pipeline"}
    if doc is None:
        raise DomainError("VALIDATION_ERROR", "this action needs an incident id, e.g. INC-1a2b3c4d")
    iid, status = str(doc["incident_id"]), str(doc.get("status"))
    plan = doc.get("plan") or {}
    act = (plan.get("actions") or [{}])[0]
    card |= {"incident_id": iid, "status": status}
    if action == "confirm":
        if status not in ("ATTRIBUTING", "NEEDS_REVIEW"):
            raise DomainError("INVALID_TRANSITION", f"{iid} is {status}; there is no proposed cause to confirm")
        cands = ((doc.get("attribution") or {}).get("proposals") or [{}])[-1].get("candidates") or []
        want = str(args.get("candidate_id") or "")
        c = next((x for x in cands if x.get("candidate_id") == want), cands[0] if cands and not want else None)
        if c is None:
            raise DomainError("NOT_FOUND", f"no candidate {want!r} on {iid}" if want else f"{iid} has no candidates")
        return {
            **card,
            "candidate_id": c["candidate_id"],
            "summary": f"Confirm {c.get('candidate_id')}: {c.get('mechanism')} on {c.get('target_label')}",
        }
    if action == "plan":
        if status not in ("ATTRIBUTED", "PLANNING"):
            raise DomainError(
                "INVALID_TRANSITION", f"{iid} is {status}; a plan is proposed after the cause is confirmed"
            )
        rung = str(args.get("rung") or "") or None
        return {**card, "rung": rung, "summary": f"Propose a recovery plan ({rung or 'least invasive rung'})"}
    if action in ("approve", "reject"):
        req = doc.get("approval_request") or {}
        if status != "AWAITING_APPROVAL" or not req.get("plan_digest"):
            raise DomainError("INVALID_TRANSITION", f"{iid} is {status}; nothing is waiting for approval")
        return {
            **card,
            "plan_digest": req["plan_digest"],
            "approver_role": req.get("approver_role"),
            "summary": f"{action.title()} {act.get('rung')} on {_target(act.get('target'))}, "
            f"digest {str(req['plan_digest'])[:12]} (needs {req.get('approver_role')})",
        }
    if action == "execute":
        approved = {a.get("plan_digest") for a in doc.get("approvals") or []}
        if (
            not plan
            or plan.get("combined") == "REFUSED"
            or (doc.get("approval_request") and plan.get("digest") not in approved)
        ):
            raise DomainError("INVALID_TRANSITION", f"{iid} has no approved, executable plan")
        if status not in ("PLANNING", "AWAITING_APPROVAL"):
            raise DomainError("INVALID_TRANSITION", f"{iid} is {status}; nothing to execute")
        return {
            **card,
            "plan_id": plan.get("plan_id"),
            "action_id": act.get("action_id"),
            "rung": act.get("rung"),
            "plan_digest": plan.get("digest"),
            "summary": f"Execute {act.get('rung')} on {_target(act.get('target'))} (guards re-checked before effect)",
        }
    if action == "escalate":
        if status in ("RESOLVED", "ESCALATED"):
            raise DomainError("INVALID_TRANSITION", f"{iid} is already {status}")
        return {**card, "summary": f"Escalate {iid} to humans with the evidence bundle"}
    if action == "close":
        if status != "VERIFYING" or not doc.get("verification"):
            raise DomainError("INVALID_TRANSITION", f"{iid} is {status}; closure needs a verification record first")
        return {**card, "summary": f"Close {iid} (verification on record)"}
    raise DomainError("VALIDATION_ERROR", f"unhandled action {action!r}")


def actions_for(doc: Mapping[str, Any]) -> list[str]:
    """The incident actions a card could be offered for right now (the same checks as build_card)."""
    out = []
    for action in CHAT_ACTIONS:
        if action == "run":
            continue
        try:
            build_card(action, {}, doc)
        except DomainError:
            continue
        out.append(action)
    return out


def _target(t: Any) -> str:
    return f"{t.get('kind')}/{t.get('name')}" if isinstance(t, Mapping) else str(t or "?")


def card_command(card: Mapping[str, Any], rationale: str, actor_id: str) -> dict[str, Any]:
    """The command a clicked card sends: exactly what the UI would send, plus an idempotency key per card so a double
    click (or two API instances) produces one effect."""
    a, iid = card["action"], card.get("incident_id")
    if card.get("needs_rationale") and len(rationale.strip()) < 3:
        raise DomainError("VALIDATION_ERROR", "a short rationale is required for this action")
    key = f"chat-card:{card['card_id']}"
    if a in ("approve", "reject"):
        return {
            "type": "approve",
            "incident_id": iid,
            "plan_digest": card["plan_digest"],
            "decision": a,
            "rationale": rationale,
            "idempotency_key": key,
        }
    if a == "confirm":
        return {
            "type": "review_attribution",
            "incident_id": iid,
            "decision": "confirm",
            "candidate_id": card["candidate_id"],
            "rationale": rationale,
            "idempotency_key": key,
        }
    if a == "plan":
        return {
            "type": "propose_plan",
            "incident_id": iid,
            "idempotency_key": key,
            **({"rung": card["rung"]} if card.get("rung") else {}),
        }
    if a == "execute":
        # same key shape as the incident page, so a chat click and a page click converge on one effect
        return {
            "type": "execute",
            "incident_id": iid,
            "plan_id": card["plan_id"],
            "action_id": card["action_id"],
            "idempotency_key": f"ui-{str(card['plan_digest'])[:10]}-{card.get('rung')}",
        }
    if a == "escalate":
        return {"type": "escalate", "incident_id": iid, "reason": rationale}
    if a == "close":
        return {"type": "close", "incident_id": iid, "rationale": rationale, "idempotency_key": key}
    raise DomainError("VALIDATION_ERROR", f"card action {a!r} is not a command")


def find_card(stream: Iterable[Mapping[str, Any]], card_id: str) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    """(card, done) for a card id in a channel stream: the card as posted and the record of it being acted on."""
    card = done = None
    for e in stream:
        p = e.get("payload") or {}
        if e["type"] == "chat_message" and (p.get("card") or {}).get("card_id") == card_id:
            card = p["card"]
        elif e["type"] == "chat_card_done" and p.get("card_id") == card_id:
            done = {**p, "by": e["actor"], "at": e["occurred_at"]}
    return card, done


# ---- the assistant's output ---------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class BotOutput:
    reply: str
    tool: tuple[str, dict[str, str]] | None
    suggest: tuple[str, str | None, dict[str, str]] | None  # (action, incident_id, args)


def validate_bot_output(raw: str, *, incidents: set[str], tools: set[str]) -> BotOutput:
    """Parse -> shape -> allowlists, failing closed. The model may answer, ask for one allowlisted read tool, and
    suggest one allowlisted action with only that action's allowlisted arguments. Anything else is rejected with a
    reason the caller can feed back once."""
    try:
        obj = json.loads(raw)
    except ValueError as exc:
        raise DomainError("VALIDATION_ERROR", f"output is not JSON: {exc.msg}") from exc
    if not isinstance(obj, dict):
        raise DomainError("VALIDATION_ERROR", "output must be a JSON object")
    if extra := set(obj) - {"reply", "tool", "suggest"}:
        raise DomainError("VALIDATION_ERROR", f"unexpected keys {sorted(extra)}")
    reply = obj.get("reply")
    if not isinstance(reply, str) or not reply.strip():
        raise DomainError("VALIDATION_ERROR", "'reply' must be a non-empty string")
    tool = None
    if obj.get("tool") is not None:
        t = obj["tool"]
        if not isinstance(t, dict) or not isinstance(t.get("name"), str):
            raise DomainError("VALIDATION_ERROR", "'tool' must be {name, args}")
        if t["name"] not in tools:
            raise DomainError("VALIDATION_ERROR", f"tool {t['name']!r} is not allowlisted")
        targs = t.get("args") or {}
        if not isinstance(targs, dict) or len(targs) > 8:
            raise DomainError("VALIDATION_ERROR", "tool args must be an object of at most 8 values")
        tool = (t["name"], {str(k)[:40]: str(v)[:200] for k, v in targs.items()})
    suggest = None
    if obj.get("suggest") is not None:
        s = obj["suggest"]
        if not isinstance(s, dict):
            raise DomainError("VALIDATION_ERROR", "'suggest' must be an object")
        action = s.get("action")
        spec = CHAT_ACTIONS.get(str(action))
        if spec is None:
            raise DomainError("VALIDATION_ERROR", f"action {action!r} is not allowlisted")
        sargs = s.get("args") or {}
        if not isinstance(sargs, dict):
            raise DomainError("VALIDATION_ERROR", "suggest.args must be an object")
        if bad := (set(sargs) & _CONTROL_KEYS) | (set(sargs) - set(spec["args"])):
            raise DomainError("VALIDATION_ERROR", f"argument(s) {sorted(bad)} not allowed for {action}")
        iid = s.get("incident_id")
        if spec["incident"] and iid not in incidents:
            raise DomainError("VALIDATION_ERROR", f"incident {iid!r} is not in the context")
        suggest = (str(action), str(iid) if spec["incident"] else None, {k: str(v)[:80] for k, v in sargs.items()})
    return BotOutput(reply.strip()[:MAX_BOT_REPLY], tool, suggest)


CAUSE_DRAFT_KEYS = (
    "target_kind",
    "target_name",
    "mechanism",
    "field",
    "before",
    "after",
    "evidence_refs",
    "ruled_out",
    "rationale",
    "unknown",
)
_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:/-]{0,120}$")


def validate_cause_draft(raw: str, *, aliases: set[str], mechanisms: set[str], ruled: set[str]) -> dict[str, Any]:
    """A model-drafted correction for the human form. Fail closed on shape and allowlists (mechanism, evidence aliases,
    ruled-out ids); free text is bounded. It only pre-fills the form: the review command re-validates on submit."""
    try:
        obj = json.loads(raw)
    except ValueError as exc:
        raise DomainError("VALIDATION_ERROR", f"output is not JSON: {exc.msg}") from exc
    if not isinstance(obj, dict):
        raise DomainError("VALIDATION_ERROR", "output must be a JSON object")
    if extra := set(obj) - set(CAUSE_DRAFT_KEYS):
        raise DomainError("VALIDATION_ERROR", f"unexpected keys {sorted(extra)}")

    def opt(k: str, n: int) -> str | None:
        v = obj.get(k)
        if v is None or (isinstance(v, str) and not v.strip()):
            return None
        if not isinstance(v, str | int | float) or isinstance(v, bool):
            raise DomainError("VALIDATION_ERROR", f"'{k}' must be a string or null")
        return str(v).strip()[:n]

    def names(k: str, allowed: set[str]) -> list[str]:
        v = obj.get(k) or []
        if not isinstance(v, list) or not all(isinstance(x, str) for x in v):
            raise DomainError("VALIDATION_ERROR", f"'{k}' must be a list of strings")
        if bad := sorted(set(v) - allowed):
            raise DomainError("VALIDATION_ERROR", f"'{k}' has unknown ids {bad}; allowed: {sorted(allowed)}")
        return list(dict.fromkeys(v))

    mech = opt("mechanism", 60)
    if mech is not None and mech not in mechanisms:
        raise DomainError("VALIDATION_ERROR", f"mechanism {mech!r} is not one of {sorted(mechanisms)}")
    kind, name = opt("target_kind", 80), opt("target_name", 120)
    for k, v in (("target_kind", kind), ("target_name", name)):
        if v is not None and not _NAME.match(v):
            raise DomainError("VALIDATION_ERROR", f"'{k}' must be a plain resource identifier")
    unknown = obj.get("unknown") or []
    if not isinstance(unknown, list):
        raise DomainError("VALIDATION_ERROR", "'unknown' must be a list")
    return {
        "target_kind": kind,
        "target_name": name,
        "mechanism": mech,
        "field": opt("field", 200),
        "before": opt("before", 120),
        "after": opt("after", 120),
        "evidence_refs": names("evidence_refs", aliases),
        "ruled_out": names("ruled_out", ruled),
        "rationale": opt("rationale", 300),
        "unknown": [k for k in CAUSE_DRAFT_KEYS if k in {str(u) for u in unknown}],
    }


def untrusted(alias: str, text: str) -> str:
    """Quote outside text (other people's messages, tool output) as data. The closing tag cannot be forged."""
    safe = re.sub(r"</?\s*untrusted", lambda m: m.group(0).replace("<", "&lt;"), text, flags=re.IGNORECASE)
    return f'<untrusted id="{alias}">{safe}</untrusted>'
