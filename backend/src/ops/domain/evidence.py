"""Evidence records and run scope (D22, docs/architecture/contracts.md). Stdlib only.

Every stored record has a run-scoped ID `run:<run_id>:<source>:<original id or fingerprint>`. The model only ever
sees short aliases (`E12` for evidence, `C3` for candidates); the registry maps them back server-side. A token that
does not resolve in *this* run is rejected by the output guard; a run-scoped ID from another run is "foreign".
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field, replace
from typing import Any

SIGNALS = ("metric", "log", "trace", "change")
EVIDENCE_ALIAS_PREFIX = "E"  # aliases the model sees: E1, E2, ...
CANDIDATE_ALIAS_PREFIX = "C"  # C1, C2, ...
_RUN_SCOPED = re.compile(r"^run:([^:]+):([^:]+):(.+)$")


def fingerprint(payload: Any) -> str:
    """Stable content fingerprint for records that carry no source ID (dedupe key, never a decision input)."""
    return hashlib.sha256(json.dumps(payload, sort_keys=True, default=str).encode()).hexdigest()[:16]


def scoped_id(run_id: str, source: str, original: str) -> str:
    return f"run:{run_id}:{source}:{original}"


@dataclass(frozen=True, eq=False)
class EvidenceRecord:
    id: str  # run-scoped (D22)
    source_id: str  # the record's original ID in its source, or a content fingerprint
    signal: str  # metric | log | trace | change
    adapter: str  # fixture | prometheus | loki | tempo | git ...
    query: str  # the bounded query or locator that reproduces this record
    range: tuple[str, str] | None  # ISO bounds of the query, if any
    summary: str  # one compact digest line for the prompt and the UI
    normalized: Mapping[str, Any]  # canonical fields after the Anti-Corruption Layer
    raw: Any  # original payload, untouched
    provenance: str  # fixture | live | simulated
    gaps: tuple[str, ...] = ()
    untrusted_text: str | None = None  # free text (log body, commit message) the input guard must scan
    alias: str = ""

    def __post_init__(self) -> None:
        if self.signal not in SIGNALS:
            raise ValueError(f"unknown signal {self.signal!r}")

    def public(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "alias": self.alias,
            "source_id": self.source_id,
            "signal": self.signal,
            "adapter": self.adapter,
            "query": self.query,
            "range": list(self.range) if self.range else None,
            "summary": self.summary,
            "normalized": dict(self.normalized),
            "provenance": self.provenance,
            "gaps": list(self.gaps),
            "raw": self.raw,
        }


class Registry:
    """Alias registry for one run. Aliases are assigned in insertion order and never reused."""

    def __init__(self, run_id: str, prefix: str) -> None:
        self.run_id, self.prefix = run_id, prefix
        self._by_alias: dict[str, Any] = {}
        self._alias_of: dict[str, str] = {}  # run-scoped id -> alias
        self._by_source: dict[str, str] = {}  # original id -> alias

    def _register(self, rid: str, source_id: str, item: Any) -> str:
        if rid in self._alias_of:
            return self._alias_of[rid]
        alias = f"{self.prefix}{len(self._by_alias) + 1}"
        self._by_alias[alias] = item
        self._alias_of[rid] = alias
        self._by_source.setdefault(source_id, alias)
        return alias

    def resolve(self, token: str) -> Any | None:
        if token in self._by_alias:
            return self._by_alias[token]
        if token in self._alias_of:
            return self._by_alias[self._alias_of[token]]
        if token in self._by_source:
            return self._by_alias[self._by_source[token]]
        return None

    def is_foreign(self, token: str) -> bool:
        m = _RUN_SCOPED.match(token)
        return bool(m and m.group(1) != self.run_id)

    def alias_for(self, token: str) -> str | None:
        if token in self._by_alias:
            return token
        return self._alias_of.get(token) or self._by_source.get(token)

    def items(self) -> list[Any]:
        return list(self._by_alias.values())

    def __len__(self) -> int:
        return len(self._by_alias)


class EvidenceRegistry(Registry):
    def __init__(self, run_id: str) -> None:
        super().__init__(run_id, EVIDENCE_ALIAS_PREFIX)

    def add(self, rec: EvidenceRecord) -> EvidenceRecord:
        existing = self.resolve(rec.id)
        if existing is not None:
            return existing
        alias = f"{self.prefix}{len(self._by_alias) + 1}"
        rec = replace(rec, alias=alias)
        self._register(rec.id, rec.source_id, rec)
        return rec

    def extend(self, recs: Iterable[EvidenceRecord]) -> list[EvidenceRecord]:
        return [self.add(r) for r in recs]

    def records(self) -> list[EvidenceRecord]:
        return self.items()


class CandidateRegistry(Registry):
    def __init__(self, run_id: str) -> None:
        super().__init__(run_id, CANDIDATE_ALIAS_PREFIX)
        self._payload: dict[str, Mapping[str, Any]] = {}

    def add_candidate(self, key: str, payload: Mapping[str, Any]) -> str:
        rid = scoped_id(self.run_id, "candidate", key)
        alias = self._register(rid, key, {"key": key, **payload})
        self._payload[alias] = self._by_alias[alias]
        return alias


@dataclass
class RunScope:
    """What a model output may legitimately refer to in this run (output and tool guards)."""

    run_id: str
    incident_id: str | None = None
    targets: frozenset[str] = frozenset()  # exact Kind/name objects a plan may touch
    window: tuple[str, str] | None = None  # ISO bounds of the data in this run
    evidence: EvidenceRegistry = field(init=False)
    candidates: CandidateRegistry = field(init=False)

    def __post_init__(self) -> None:
        self.evidence = EvidenceRegistry(self.run_id)
        self.candidates = CandidateRegistry(self.run_id)
