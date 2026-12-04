"""Metamorphic check for "no hard-coding" (plan.md §20, D20): rename every record ID, commit SHA, trace and span ID and
shift every timestamp by three days; the verdict must be the same up to the renaming."""

from __future__ import annotations

import copy
import hashlib
import re
from datetime import datetime, timedelta

import pytest

from ops.adapters.fixture import datasets
from ops.application.evidence import TelemetryBundle, assemble_case
from ops.domain.attribution import propose
from ops.entrypoints import composition

pytestmark = pytest.mark.usefixtures("fixtures_present")
SHIFT = timedelta(days=3)
_HEX = re.compile(r"^[0-9a-f]{7,40}$")
_REC = re.compile(r"^(MET|LOG|SPN|CFG)-([A-Z])(\w*)$")


def new_hex(old: str) -> str:
    return hashlib.sha256(("reseed:" + old).encode()).hexdigest()[: len(old)]


def new_rec(old: str) -> str:
    m = _REC.match(old)
    return f"{m.group(1)}-Z{m.group(3)}x" if m else old


def shift_iso(v):
    return (datetime.fromisoformat(v) + SHIFT).isoformat() if isinstance(v, str) and "T" in v else v


def reseed(b: TelemetryBundle) -> tuple[TelemetryBundle, dict[str, str]]:
    b = copy.deepcopy(b)
    sha_map: dict[str, str] = {}
    b.window_start, b.window_end, b.decision_time = (
        b.window_start + SHIFT,
        b.window_end + SHIFT,
        b.decision_time + SHIFT,
    )
    for c in b.changes:
        for k in ("at", "committed_at", "merged_at", "synced_at"):
            c[k] = shift_iso(c.get(k))
        for k in ("sha", "revision"):
            if isinstance(c.get(k), str) and _HEX.match(c[k]):
                sha_map[c[k]] = c[k] = sha_map.get(c[k]) or new_hex(c[k])
        if c.get("id"):
            c["id"] = new_rec(c["id"])
    for m in b.window_metrics:
        m["id"] = new_rec(m["id"])
        m["window_start"], m["window_end"] = shift_iso(m.get("window_start")), shift_iso(m.get("window_end"))
    for lg in b.logs:
        lg["time"] = lg["time"] + SHIFT if lg.get("time") else None
        lg["trace_id"] = new_hex(lg["trace_id"]) if lg.get("trace_id") else None
        if lg.get("id"):
            lg["id"] = new_rec(lg["id"])
    for sp in b.spans:
        for k in ("start", "end"):
            sp[k] = sp[k] + SHIFT if sp.get(k) else None
        for k in ("trace_id", "span_id", "parent_span_id"):
            sp[k] = new_hex(sp[k]) if sp.get(k) else sp.get(k)
        if sp.get("id"):
            sp["id"] = new_rec(sp["id"])
    return b, sha_map


@pytest.mark.parametrize(
    "dataset",
    ["corrected/A", "advanced/I", "advanced/K", "advanced/P", "variant/http2", "variant/authorship-ambiguity"],
)
def test_same_verdict_after_reseeding_ids_and_time(dataset):
    original = datasets.load(dataset)
    seeded, sha_map = reseed(original)
    kw = {"directory": composition.directory(), "tuning": composition.tuning()}
    a = assemble_case(original, run_id="orig", **kw)
    b = assemble_case(seeded, run_id="seed", **kw)
    assert (b.onset - SHIFT if b.onset else None) == a.onset
    assert [(f.mechanism, f.caller, f.callee, f.reporter) for f in b.findings] == [
        (f.mechanism, f.caller, f.callee, f.reporter) for f in a.findings
    ]
    pa, pb = propose(a, None, adapter="analyzer", ai=False), propose(b, None, adapter="analyzer", ai=False)

    def ref(r: str) -> str:  # audit/flag/image refs embed their event time (`what@<iso>`), which was shifted
        head, sep, tail = r.partition("@")
        return f"{head}@{shift_iso(tail)}" if sep else sha_map.get(r, r)

    assert pb.declined == pa.declined
    assert [c["change_ref"] for c in pb.candidates] == [ref(c["change_ref"]) for c in pa.candidates]
    assert sorted(str(r["change_ref"]) for r in pb.ruled_out) == sorted(ref(str(r["change_ref"])) for r in pa.ruled_out)
