"""Change candidates from all four sources (plan.md §8.4 step 1; R10). Stdlib only.

Sources: `git`, `gitops`, `k8s_audit`, `feature_flag`. Authorship is kept separate: author, merger, bot or service
account, signature, squash, change record and emergency flag. Effective time = sync time for Git (when known), event
time otherwise. A GitOps sync of a known commit is merged into that commit's candidate instead of becoming a second
candidate. Read-only audit verbs and value-preserving edits are kept and marked `no_op`, never silently dropped.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta
from typing import Any

from .evidence import fingerprint
from .topology import Directory

SOURCES = ("git", "gitops", "k8s_audit", "feature_flag")
_BOT = re.compile(r"\[bot\]|(^|[-.])bot@|^ci-bot@|-bot@", re.IGNORECASE)
_READ_VERBS = frozenset({"get", "list", "watch"})


@dataclass(frozen=True, slots=True)
class FieldChange:
    path: str
    before: str | None
    after: str | None


@dataclass(frozen=True)
class Candidate:
    key: str  # stable within a run: source + reference
    source: str
    target: str | None  # exact Kind/name, or None when the history does not say (rewritten, unknown)
    service: str | None  # service the change acts on (directory identity), None when unknown
    fields: tuple[FieldChange, ...]
    change_ref: str  # commit SHA, flag name, image, revision or audit reference
    effective_at: datetime | None = None
    committed_at: datetime | None = None
    merged_at: datetime | None = None
    synced_at: datetime | None = None
    author: str | None = None
    merger: str | None = None
    principal_kind: str = "unknown"  # human | bot | service_account | team | unknown
    signed: bool | None = None
    squash: bool = False
    change_record: str | None = None
    is_emergency: bool = False
    message: str | None = None
    repo: str | None = None
    path: str | None = None  # file path inside `repo` (git changes); the PR saga patches this file
    no_op: bool = False
    mesh: bool = False  # lives in a mesh config repo / is a mesh object
    evidence: tuple[str, ...] = ()  # change evidence aliases
    notes: tuple[str, ...] = field(default_factory=tuple)

    def public(self) -> dict[str, Any]:
        iso = lambda t: t.isoformat() if t else None
        return {
            "key": self.key,
            "source": self.source,
            "target": self.target,
            "service": self.service,
            "fields": [{"path": f.path, "before": f.before, "after": f.after} for f in self.fields],
            "change_ref": self.change_ref,
            "effective_at": iso(self.effective_at),
            "committed_at": iso(self.committed_at),
            "merged_at": iso(self.merged_at),
            "synced_at": iso(self.synced_at),
            "author": self.author,
            "merger": self.merger,
            "principal_kind": self.principal_kind,
            "signed": self.signed,
            "squash": self.squash,
            "change_record": self.change_record,
            "is_emergency": self.is_emergency,
            "repo": self.repo,
            "no_op": self.no_op,
            "mesh": self.mesh,
            "evidence": list(self.evidence),
            "notes": list(self.notes),
        }


def principal_kind(who: str | None) -> str:
    if not who or who.strip().lower().startswith("unknown"):
        return "unknown"
    if who.startswith("system:serviceaccount:"):
        return "service_account"
    if _BOT.search(who):
        return "bot"
    if "@" in who:
        return "human"
    if who.upper().startswith("TEAM-"):
        return "team"
    return "unknown"


def _t(value: Any) -> datetime | None:
    if isinstance(value, datetime):
        return value
    if isinstance(value, str) and value:
        try:
            return datetime.fromisoformat(value)
        except ValueError:
            return None
    return None


def _git_target(path: str | None, directory: Directory) -> tuple[str | None, str | None]:
    if not path or path.startswith("("):
        return None, None
    parts = [p for p in path.split("/") if p]
    stem = parts[-1].rsplit(".", 1)[0]
    if len(parts) >= 2 and parts[-2] in directory.kinds:
        kind = directory.kinds[parts[-2]]
        return f"{kind}/{stem}", stem if directory.exists(stem) else None
    if stem == "kustomization":
        return f"Kustomization/{parts[-2] if len(parts) >= 2 else 'root'}", None
    return None, None


def _kind_lookup(directory: Directory) -> dict[str, str]:
    lut = {v.lower(): v for v in directory.kinds.values()}
    lut.update(
        {
            "configmap": "ConfigMap",
            "deployment": "Deployment",
            "destinationrule": "DestinationRule",
            "virtualservice": "VirtualService",
        }
    )
    return lut


def _service_for(kind: str | None, name: str | None, directory: Directory) -> str | None:
    if not kind or not name:
        return None
    if kind == "ConfigMap":
        return directory.owner_of_configmap(name)
    return name if directory.exists(name) else None


def generate(
    changes: Sequence[Mapping[str, Any]],
    directory: Directory,
    *,
    decision_time: datetime,
    lookback: timedelta,
    sources_available: Mapping[str, str] | None = None,
) -> tuple[list[Candidate], dict[str, str]]:
    """Normalise every change event into candidates. Returns (candidates, sources_searched) where
    sources_searched maps each source to `found (n)`, `empty` or `unavailable: <reason>`."""
    start = decision_time - lookback
    kinds = _kind_lookup(directory)
    in_window = [c for c in changes if (t := _t(c.get("at"))) is None or start <= t <= decision_time]
    git: dict[tuple[str | None, str], Candidate] = {}
    others: list[Candidate] = []
    gitops: list[Mapping[str, Any]] = []
    for c in in_window:
        src = c.get("source")
        ev = (c["evidence"],) if c.get("evidence") else ()
        at = _t(c.get("at"))
        if src == "git":
            sha = str(c.get("sha") or "unknown")
            target, service = (c.get("object"), None) if c.get("object") else _git_target(c.get("path"), directory)
            if target and service is None:
                service = _service_for(target.split("/")[0], target.split("/")[1], directory)
            fc = (FieldChange(str(c["field"]), _s(c.get("previous")), _s(c.get("current"))),) if c.get("field") else ()
            key = (c.get("repo"), sha)
            if key in git:
                prev = git[key]
                git[key] = replace(prev, fields=prev.fields + fc, evidence=prev.evidence + ev)
                continue
            committed, merged, synced = _t(c.get("committed_at")) or at, _t(c.get("merged_at")), _t(c.get("synced_at"))
            repo = c.get("repo")
            git[key] = Candidate(
                key=f"git:{sha}" if sha != "unknown" else f"git:unknown:{fingerprint(c)[:8]}",
                source="git",
                target=target,
                service=service,
                fields=fc,
                change_ref=sha,
                committed_at=committed,
                merged_at=merged,
                synced_at=synced,
                effective_at=synced or merged or committed,
                author=c.get("author"),
                merger=c.get("merged_by"),
                principal_kind=principal_kind(c.get("author")),
                signed=c.get("signed"),
                squash=bool(c.get("squash")),
                change_record=c.get("change_record"),
                is_emergency=bool(c.get("is_emergency")),
                message=c.get("message"),
                repo=repo,
                path=c.get("path") if c.get("path") and not str(c["path"]).startswith("(") else None,
                mesh=bool(repo and repo in directory.mesh_repos) or (target or "").startswith("DestinationRule/"),
                evidence=ev,
                notes=(("commit history unavailable (rewritten or force-pushed)",) if target is None else ()),
            )
        elif src == "gitops":
            gitops.append(c)
        elif src == "k8s_audit":
            resource = str(c.get("resource") or "")
            kind_l, _, name = resource.partition("/")
            kind = kinds.get(kind_l.lower(), kind_l)
            verb = str(c.get("verb") or "").lower()
            fc = (FieldChange(str(c["field"]), _s(c.get("previous")), _s(c.get("value"))),) if c.get("field") else ()
            notes = []
            if c.get("user_agent"):
                notes.append(f"user agent {c['user_agent']}")
            if c.get("note"):
                notes.append(str(c["note"]))
            others.append(
                Candidate(
                    key=f"k8s_audit:{fingerprint(c)[:10]}",
                    source="k8s_audit",
                    target=f"{kind}/{name}" if name else None,
                    service=_service_for(kind, name, directory),
                    fields=fc,
                    change_ref=f"{resource}@{c.get('at')}",
                    effective_at=at,
                    author=c.get("user"),
                    principal_kind=principal_kind(c.get("user")),
                    no_op=verb in _READ_VERBS,
                    mesh=kind in ("DestinationRule", "VirtualService", "EnvoyFilter"),
                    evidence=ev,
                    notes=tuple(notes + ([f"read-only verb {verb}"] if verb in _READ_VERBS else [])),
                )
            )
        elif src == "feature_flag":
            flag = str(c.get("flag"))
            others.append(
                Candidate(
                    key=f"feature_flag:{flag}@{c.get('at')}",
                    source="feature_flag",
                    target=f"FeatureFlag/{flag}",
                    service=directory.owner_of_flag(flag),
                    fields=(FieldChange("value", _s(c.get("previous")), _s(c.get("current"))),),
                    change_ref=flag,
                    effective_at=at,
                    author=c.get("actor"),
                    principal_kind=principal_kind(c.get("actor")),
                    no_op=_s(c.get("previous")) == _s(c.get("current")),
                    evidence=ev,
                    notes=(f"provider {c.get('provider')}",) if c.get("provider") else (),
                )
            )
    # GitOps: a sync of a known commit is that commit's sync time; anything else is its own candidate.
    by_sha = {cand.change_ref: k for k, cand in git.items()}
    for c in gitops:
        rev, at = c.get("revision"), _t(c.get("at"))
        ev = (c["evidence"],) if c.get("evidence") else ()
        if rev and rev in by_sha:
            k = by_sha[rev]
            cand = git[k]
            event, result = str(c.get("event")), str(c.get("result"))
            if event == "sync" and result == "Succeeded" and cand.synced_at is None:
                git[k] = replace(
                    cand,
                    synced_at=at,
                    effective_at=at,
                    evidence=cand.evidence + ev,
                    notes=cand.notes + (f"synced by {c.get('controller')} at {c.get('at')}",),
                )
            else:
                git[k] = replace(
                    cand,
                    evidence=cand.evidence + ev,
                    notes=cand.notes
                    + (
                        f"{c.get('controller')} {event} {result} at {c.get('at')}"
                        + (f" ({c['reason']})" if c.get("reason") else ""),
                    ),
                )
            continue
        image = c.get("image")
        if image:
            name = str(image).split(":", 1)[0]
            others.append(
                Candidate(
                    key=f"gitops:{image}@{c.get('at')}",
                    source="gitops",
                    target=f"Deployment/{name}",
                    service=directory.owner_of_image(name),
                    fields=(FieldChange("image", None, str(image)),),
                    change_ref=str(image),
                    effective_at=at,
                    author=c.get("initiated_by"),
                    principal_kind="service_account"
                    if c.get("initiated_by") in ("auto-sync", "self-heal")
                    else "unknown",
                    evidence=ev,
                    notes=(f"{c.get('controller')} app {c.get('app')} {c.get('event')} {c.get('result')}",),
                )
            )
        else:
            app = c.get("app") or c.get("name")
            others.append(
                Candidate(
                    key=f"gitops:{rev or app}@{c.get('at')}",
                    source="gitops",
                    target=f"Application/{app}",
                    service=directory.owner_of_image(str(app)) if app else None,
                    fields=(),
                    change_ref=str(rev or app),
                    effective_at=at,
                    author=c.get("initiated_by"),
                    principal_kind="service_account",
                    no_op=c.get("result") in ("Skipped",),
                    evidence=ev,
                    notes=(
                        f"{c.get('controller')} {c.get('event')} {c.get('result')}"
                        + (f" ({c['reason']})" if c.get("reason") else ""),
                    ),
                )
            )
    cands = list(git.values()) + others
    cands = [
        replace(x, no_op=True, notes=x.notes + ("value unchanged",))
        if x.fields and all(f.before == f.after for f in x.fields) and not x.no_op
        else x
        for x in cands
    ]
    cands.sort(key=lambda x: (x.effective_at or decision_time, x.key))
    searched = _sources_searched(changes, in_window, sources_available)
    return cands, searched


def _s(v: Any) -> str | None:
    return None if v is None else str(v)


def _sources_searched(
    all_changes: Iterable[Mapping[str, Any]],
    in_window: Sequence[Mapping[str, Any]],
    available: Mapping[str, str] | None,
) -> dict[str, str]:
    out: dict[str, str] = {}
    counts: dict[str, int] = {}
    for c in in_window:
        counts[str(c.get("source"))] = counts.get(str(c.get("source")), 0) + 1
    for src in SOURCES:
        status = (available or {}).get(src, "queried")
        if status.startswith("unavailable"):
            out[src] = status
        elif counts.get(src):
            out[src] = f"found ({counts[src]})"
        else:
            out[src] = "empty"
    return out
