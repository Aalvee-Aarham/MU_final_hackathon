"""Mechanism table and Mechanism Signature Check (plan.md §8.3; statement §17 errata; R2/R10). Stdlib only.

`classify` reads the response_flags x reporter signature (plus Envoy counters, ejections, latency, logs and spans) and
names the mechanism on a specific caller -> callee edge. `fit_candidate` asks whether a change to an exact object and
field can produce that mechanism on that edge, in the direction it changed, before the onset. Recency is never a
feature here; it is only a tie-break later.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field, replace
from datetime import datetime
from enum import StrEnum

from .signals import EdgeErrors, Observations


class Mechanism(StrEnum):
    HTTP1_POOL_OVERFLOW = "http1_pool_overflow"
    HTTP2_STREAM_LIMIT = "http2_stream_limit"
    OUTLIER_FULL_EJECTION = "outlier_full_ejection"
    OUTLIER_PARTIAL_EJECTION = "outlier_partial_ejection"
    DEADLINE = "deadline"
    UPSTREAM_ERROR = "upstream_error"
    UPSTREAM_LATENCY = "upstream_latency"
    LOCAL_RATE_LIMIT = "local_rate_limit"
    RETRY_EXHAUSTION = "retry_exhaustion"
    CONNECTION_TERMINATION = "connection_termination"
    CANARY_FAILURE = "canary_failure"
    POD_CRASH = "pod_crash"
    CONFIG_REJECTED = "config_rejected"
    UNKNOWN = "unknown"


MECHANISM_NAMES = tuple(m.value for m in Mechanism)
M = Mechanism

# Human-readable table (the prompt and the UI show this; the code below implements it).
TABLE = (
    (
        "http1_pool_overflow",
        "503 UO at reporter=source/waypoint; rq_pending_overflow rises; cx_overflow rises first",
        "503 at reporter=destination with flag '-'",
        "http1MaxPendingRequests, tcp.maxConnections (HTTP/1.1)",
    ),
    (
        "http2_stream_limit",
        "503 UO; rq_active_overflow rises",
        "cx_overflow as the main signal",
        "http2MaxRequests (a same-commit maxConnections change is a red herring)",
    ),
    ("outlier_full_ejection", "503 UH; ejections_active = all hosts", "-", "outlierDetection.*"),
    ("outlier_partial_ejection", "latency up; ejections < hosts; no UH 503", "mass UH", "outlierDetection.*"),
    ("deadline", "504 UT", "-", "VirtualService timeout"),
    (
        "upstream_error",
        "5xx at BOTH reporters, flag '-'; app/DB logs",
        "UO/UH",
        "non-mesh dependency, app deploy, flag or configmap of the callee (no invented mesh field)",
    ),
    ("upstream_latency", "slow SERVER spans at the callee; latency SLI up; no 5xx", "-", "callee or its dependency"),
    ("local_rate_limit", "429 RL", "-", "local rate limiter config"),
    ("retry_exhaustion", "URX with the underlying flag", "-", "retry policy"),
    ("connection_termination", "UC (connection termination)", "-", "upstream crash"),
    (
        "canary_failure",
        (
            "errors concentrated in one routed subset (rollout/subset label) at a much higher rate than "
            "the other subsets; spans/logs of the failing edge name that subset"
        ),
        "the same error rate in every subset",
        "DestinationRule subsets[<that subset>] (labels/version) or the route weight to it",
    ),
    (
        "pod_crash",
        "the failing records name one pod; it crash-loops (restarts, not ready, CrashLoopBackOff)",
        "errors spread over many replicas",
        "none: a runtime fault of one replica, not a configuration change",
    ),
    (
        "config_rejected",
        "the callee logs that it rejects a configuration value (key=value) and stops serving",
        "-",
        "the field set to exactly that value (a change that only restores it on rollback is a hazard, not a cause)",
    ),
)

_LOG_HINTS = (
    (re.compile(r"overflow", re.IGNORECASE), "overflow"),
    (re.compile(r"no healthy upstream", re.IGNORECASE), "no_healthy_upstream"),
    (re.compile(r"upstream returned 5\d\d|returned 503", re.IGNORECASE), "upstream_5xx"),
    (
        re.compile(r"db pool exhausted|connection pool exhausted|too many connections|database", re.IGNORECASE),
        "database",
    ),
    (re.compile(r"invalid pool configuration|panic", re.IGNORECASE), "panic"),
    (re.compile(r"connection termination", re.IGNORECASE), "connection_termination"),
)


def log_hints(text: str) -> set[str]:
    return {name for rx, name in _LOG_HINTS if rx.search(text or "")}


@dataclass(frozen=True)
class Finding:
    mechanism: Mechanism
    caller: str | None  # one caller (the first); see `callers` for all
    callee: str | None
    reporter: str | None
    strength: str  # strong | weak
    supporting: tuple[str, ...] = ()
    contradicting: tuple[str, ...] = ()
    unavailable: tuple[str, ...] = ()
    notes: tuple[str, ...] = ()
    callers: tuple[str, ...] = ()
    onset: datetime | None = None
    subset: str | None = None  # the routed subset the failures concentrate in (canary_failure)
    pod: str | None = None  # the one replica the failures come from (pod_crash)
    invalid: tuple[tuple[str, str], ...] = ()  # (field key, value) the callee rejects (config_rejected)

    def public(self) -> dict:
        return {
            "mechanism": self.mechanism.value,
            "caller": self.caller,
            "callers": list(self.callers),
            "callee": self.callee,
            "reporter": self.reporter,
            "strength": self.strength,
            "supporting": list(self.supporting),
            "contradicting": list(self.contradicting),
            "unavailable": list(self.unavailable),
            "notes": list(self.notes),
            "onset": self.onset.isoformat() if self.onset else None,
            "subset": self.subset,
            "pod": self.pod,
            "invalid": [f"{k}={v}" for k, v in self.invalid],
        }


def _uniq(xs: Iterable[str]) -> tuple[str, ...]:
    out: list[str] = []
    for x in xs:
        if x and x not in out:
            out.append(x)
    return tuple(out)


def _earliest(*ts: datetime | None) -> datetime | None:
    vals = [t for t in ts if t is not None]
    return min(vals) if vals else None


def classify(obs: Observations) -> list[Finding]:
    return _refine(obs, _classify(obs))


def _classify(obs: Observations) -> list[Finding]:
    floor, ratio = obs.floor, obs.ratio
    sig = [e for e in obs.edge_errors if e.significant(floor, ratio)]
    by_dest: dict[str, list[EdgeErrors]] = {}
    for e in sig:
        by_dest.setdefault(e.destination, []).append(e)
    findings: list[Finding] = []

    def envoy(name: str, dest: str):
        c = obs.envoy.get(name)
        return c if c is not None and (c.upstream in (None, dest)) else None

    for dest, errs in by_dest.items():
        uo = [e for e in errs if e.flags == "UO" and e.reporter in ("source", "waypoint")]
        uh = [e for e in errs if e.flags == "UH"]
        dash_src = [e for e in errs if e.flags in ("-", "") and e.reporter == "source" and e.code.startswith("5")]
        dash_dst = [e for e in errs if e.flags in ("-", "") and e.reporter == "destination" and e.code.startswith("5")]
        by_flag = {f: [e for e in errs if e.flags == f] for f in ("UT", "RL", "URX", "UC")}
        callers = _uniq(e.source or "" for e in errs if e.reporter in ("source", "waypoint"))
        caller_logs = [lg for lg in obs.logs if lg.service in callers or lg.service is None]
        client_spans = [s for s in obs.spans if s.kind == "CLIENT" and s.peer == dest]

        if uo:
            pend, act, cx = (
                envoy("envoy_cluster_upstream_rq_pending_overflow", dest),
                envoy("envoy_cluster_upstream_rq_active_overflow", dest),
                envoy("envoy_cluster_upstream_cx_overflow", dest),
            )
            act_up = bool(act and act.rising(floor, ratio))
            pend_up = bool(pend and pend.rising(floor, ratio))
            cx_up = bool(cx and cx.rising(floor, ratio))
            h2 = (obs.protocol or "").upper().startswith("HTTP/2") or (act_up and not pend_up)
            mech = M.HTTP2_STREAM_LIMIT if h2 else M.HTTP1_POOL_OVERFLOW
            support = [e.evidence for e in uo]
            support += [c.evidence for c, up in ((pend, pend_up), (act, act_up), (cx, cx_up)) if c and up]
            support += [lg.evidence for lg in caller_logs if "overflow" in log_hints(lg.text)][:3]
            support += [s.evidence for s in client_spans if s.flags == "UO"][:3]
            relevant = (
                ("envoy_cluster_upstream_rq_active_overflow",)
                if h2
                else ("envoy_cluster_upstream_rq_pending_overflow", "envoy_cluster_upstream_cx_overflow")
            )
            unavailable = tuple(f"{n}: {obs.unavailable[n]}" for n in relevant if n in obs.unavailable)
            notes: list[str] = []
            first_uo = _earliest(*(e.first_rise for e in uo))
            if cx_up and cx and cx.first_rise and first_uo and cx.first_rise < first_uo:
                notes.append(
                    f"cx_overflow rose at {cx.first_rise.isoformat()} before the first 503 UO at "
                    f"{first_uo.isoformat()} (queueing before rejection)"
                )
            if h2 and cx is not None and not cx_up:
                notes.append("cx_overflow did not rise: the connection limit is not what is binding")
            reporters = {e.reporter for e in uo}
            if "waypoint" in reporters:
                wp = next((w for w in obs.waypoints if w.get("for") == dest), {})
                notes.append(
                    f"limit sits at the shared waypoint {wp.get('name', dest + ' waypoint')} in front of "
                    f"{dest}; callers {', '.join(callers)} share one pool, so scaling a caller will not "
                    "raise it"
                )
            else:
                notes.append("sidecar mode: the pool is per caller pod, so scaling the caller adds capacity")
            if unavailable:
                notes.append(
                    "a confirming Envoy counter is unavailable; the inference rests on the 503 UO flag, "
                    "overflow logs and client spans"
                )
            contra = [e.evidence for e in dash_dst]
            if not dash_dst:
                notes.append(
                    f"no rise of 5xx at reporter=destination for {dest}: the callee did not fail the "
                    "requests itself; the caller's proxy rejected them"
                )
            findings.append(
                Finding(
                    mech,
                    callers[0] if callers else None,
                    dest,
                    "waypoint" if "waypoint" in reporters else "source",
                    "strong",
                    _uniq(support),
                    _uniq(contra),
                    unavailable,
                    tuple(notes),
                    callers,
                    first_uo,
                )
            )
        if uh:
            ej = obs.ejections
            support = [e.evidence for e in uh] + ([ej.evidence] if ej and ej.window else [])
            support += [lg.evidence for lg in obs.logs if "no_healthy_upstream" in log_hints(lg.text)][:3]
            notes = []
            hosts = obs.hosts
            if ej and ej.window is not None and hosts:
                notes.append(f"outlier ejections active {int(ej.window)} of {hosts} hosts")
            findings.append(
                Finding(
                    M.OUTLIER_FULL_EJECTION,
                    callers[0] if callers else None,
                    dest,
                    uh[0].reporter,
                    "strong",
                    _uniq(support),
                    (),
                    (),
                    tuple(notes),
                    callers,
                    _earliest(*(e.first_rise for e in uh)),
                )
            )
        if dash_dst and (dash_src or not uo):
            dest_logs = [lg for lg in obs.logs if lg.service == dest]
            support = [e.evidence for e in dash_src + dash_dst]
            support += [lg.evidence for lg in dest_logs if lg.level.upper() in ("ERROR", "FATAL")][:3]
            support += [lg.evidence for lg in caller_logs if "upstream_5xx" in log_hints(lg.text)][:2]
            support += [
                s.evidence for s in obs.spans if s.kind == "SERVER" and s.service == dest and (s.status or 0) >= 500
            ][:3]
            notes = []
            if dash_src:
                notes.append(
                    f"5xx with flag '-' at BOTH reporters for {dest}: the callee itself failed; mesh "
                    "configuration is exonerated"
                )
            else:
                notes.append(f"5xx with flag '-' at reporter=destination for {dest} only")
            for lg in dest_logs:
                hints = log_hints(lg.text)
                dep = lg.attrs.get("db.system") or lg.attrs.get("peer.service")
                if dep or "database" in hints:
                    notes.append(f"dependency named in evidence {lg.evidence}: {dep or 'database'} ({lg.text[:80]})")
            findings.append(
                Finding(
                    M.UPSTREAM_ERROR,
                    callers[0] if callers else None,
                    dest,
                    "both" if dash_src else "destination",
                    "strong" if dash_src else "weak",
                    _uniq(support),
                    (),
                    (),
                    tuple(notes),
                    callers,
                    _earliest(*(e.first_rise for e in dash_src + dash_dst)),
                )
            )
        for flag, mech in (
            ("UT", M.DEADLINE),
            ("RL", M.LOCAL_RATE_LIMIT),
            ("URX", M.RETRY_EXHAUSTION),
            ("UC", M.CONNECTION_TERMINATION),
        ):
            if by_flag[flag]:
                findings.append(
                    Finding(
                        mech,
                        callers[0] if callers else None,
                        dest,
                        by_flag[flag][0].reporter,
                        "strong",
                        _uniq(e.evidence for e in by_flag[flag]),
                        callers=callers,
                        onset=_earliest(*(e.first_rise for e in by_flag[flag])),
                    )
                )

    if not findings and not obs.edge_errors:
        findings.extend(_record_signatures(obs))
    if not findings:
        ej = obs.ejections
        lat = [
            x
            for x in obs.latency
            if x.slow_share is not None
            and x.baseline_share is not None
            and x.slow_share >= obs.latency_ratio * max(x.baseline_share, 1e-9)
            and x.slow_share > 0.02
        ]
        ej_up = bool(ej and ej.window and ej.window > (ej.baseline or 0))
        hosts = obs.hosts
        if ej_up and ej and (hosts is None or (ej.window or 0) < hosts):
            # the remaining hosts' slow SERVER spans are the trace side of the same signature
            slow_up = [
                s
                for s in obs.spans
                if s.kind == "SERVER" and s.service == ej.upstream and (s.duration_ms or 0) >= SLOW_SPAN_MS
            ]
            partial_notes = (
                (
                    f"outlier ejections active {int(ej.window or 0)} of {hosts if hosts else 'unknown'} "
                    "hosts; no 503 UH: the remaining hosts absorb the load at higher latency"
                ),
            )
            findings.append(
                Finding(
                    M.OUTLIER_PARTIAL_EJECTION,
                    ej.workload,
                    ej.upstream,
                    "source",
                    "strong" if lat else "weak",
                    _uniq([ej.evidence] + [x.evidence for x in lat] + [s.evidence for s in slow_up][:3]),
                    notes=partial_notes,
                    callers=_uniq([ej.workload or ""]),
                    onset=_earliest(ej.first_rise, *(x.first_rise for x in lat)),
                )
            )
        elif lat:
            slow = [s for s in obs.spans if s.kind == "SERVER" and (s.duration_ms or 0) >= SLOW_SPAN_MS]
            callee = slow[0].service if slow else None
            findings.append(
                Finding(
                    M.UPSTREAM_LATENCY,
                    None,
                    callee,
                    "destination",
                    "weak",
                    _uniq([x.evidence for x in lat] + [s.evidence for s in slow][:3]),
                    notes=(
                        f"latency SLI degraded without errors; slow SERVER spans at {callee}"
                        if callee
                        else "latency SLI degraded without errors",
                    ),
                    onset=_earliest(*(x.first_rise for x in lat)),
                )
            )
    return findings


SLOW_SPAN_MS = 300  # a SERVER span at or above this is "slow" evidence for a latency signature

_CONFIRM = {
    "UH": ("envoy_cluster_outlier_detection_ejections_active",),
    "RL": ("envoy_http_local_rate_limited", "envoy_http_local_rate_limit_enforced"),
    "URX": ("envoy_cluster_upstream_rq_retry_limit_exceeded",),
    "UT": ("envoy_cluster_upstream_rq_timeout",),
}
_FLAG_MECH = {
    "UO": None,
    "UH": M.OUTLIER_FULL_EJECTION,
    "UT": M.DEADLINE,
    "RL": M.LOCAL_RATE_LIMIT,
    "URX": M.RETRY_EXHAUSTION,
    "UC": M.CONNECTION_TERMINATION,
}


def _record_signatures(obs: Observations) -> list[Finding]:
    """No labelled error series (Part I window totals): read the flag signature from sampled log lines and spans.
    Sampled records are weaker than series, so a finding is `strong` only when an Envoy counter confirms it."""
    groups: dict[tuple[str, str | None, str | None], list[str]] = {}
    for lg in obs.logs:
        flags = lg.response_flags or ("UO" if "overflow" in log_hints(lg.text) else None)
        if flags in _FLAG_MECH:
            upstream = lg.attrs.get("upstream") or None  # no upstream: the proxy answered locally (e.g. RL at edge)
            groups.setdefault((flags, lg.service if upstream else None, upstream or lg.service), []).append(lg.evidence)
    for sp in obs.spans:
        if sp.flags in _FLAG_MECH:
            caller = sp.service if sp.kind == "CLIENT" else None
            callee = sp.peer if sp.kind == "CLIENT" else sp.service
            groups.setdefault((sp.flags, caller, callee), []).append(sp.evidence)
    out: list[Finding] = []
    for (flags, caller, callee), evs in groups.items():
        if flags == "UO":
            h2 = (obs.protocol or "").upper().startswith("HTTP/2")
            mech = M.HTTP2_STREAM_LIMIT if h2 else M.HTTP1_POOL_OVERFLOW
            names = (
                ("envoy_cluster_upstream_rq_active_overflow",)
                if h2
                else ("envoy_cluster_upstream_rq_pending_overflow", "envoy_cluster_upstream_cx_overflow")
            )
        else:
            mech = _FLAG_MECH[flags]
            names = _CONFIRM.get(flags, ())
        assert mech is not None
        confirm = [
            c
            for n in names
            if (c := obs.envoy.get(n) if n != "envoy_cluster_outlier_detection_ejections_active" else obs.ejections)
            is not None
            and (c.window or 0) > 0
            and c.upstream in (None, callee)
        ]
        notes = [f"signature {flags} read from sampled records (no labelled error series in this source)"]
        if mech is M.OUTLIER_FULL_EJECTION and obs.ejections is not None and obs.hosts:
            notes.append(f"outlier ejections active {int(obs.ejections.window or 0)} of {obs.hosts} hosts")
        same = [prior for prior in out if prior.mechanism is mech and prior.callee in (callee, None)]
        if same:
            prior = same[0]
            out[out.index(prior)] = Finding(
                mech,
                prior.caller or caller,
                prior.callee or callee,
                prior.reporter,
                prior.strength,
                _uniq(prior.supporting + tuple(evs)),
                prior.contradicting,
                prior.unavailable,
                prior.notes,
                _uniq(prior.callers + (caller or "",)),
            )
            continue
        out.append(
            Finding(
                mech,
                caller,
                callee,
                "source" if caller else "destination",
                "strong" if confirm else "weak",
                _uniq(evs + [c.evidence for c in confirm]),
                notes=tuple(notes),
                callers=_uniq([caller or ""]),
            )
        )
    dest_errs = [s for s in obs.spans if s.kind == "SERVER" and (s.status or 0) >= 500 and s.flags in (None, "-")]
    for s in dest_errs:
        if any(f.callee == s.service for f in out):
            continue
        clients = [c for c in obs.spans if c.kind == "CLIENT" and c.trace_id == s.trace_id and (c.status or 0) >= 500]
        if clients:
            out.append(
                Finding(
                    M.UPSTREAM_ERROR,
                    clients[0].service,
                    s.service,
                    "both",
                    "weak",
                    _uniq([s.evidence, clients[0].evidence]),
                    notes=(
                        (
                            f"5xx with flag '-' on both the CLIENT and the {s.service} SERVER span of one "
                            "trace: the callee answered the error itself"
                        ),
                    ),
                    callers=(clients[0].service or "",),
                )
            )
    return out


# ---- refinements: scope and amplification read from the same observations ------------------------------------

_SUBSET_KEYS = ("subset", "rollout")
_POD_KEYS = ("k8s.pod.name", "pod")
_INVALID_CFG = re.compile(
    r"invalid [\w ]*config(?:uration)?\b[^=]*?\b([A-Za-z_][\w.]*)\s*=\s*([\w.\-]+)", re.IGNORECASE
)
_SEVERE = ("ERROR", "FATAL", "PANIC", "CRITICAL")


def _refine(obs: Observations, findings: list[Finding]) -> list[Finding]:
    """Make a finding more specific only when the evidence shows it: an invalid configuration the callee rejects,
    a failure concentrated in one routed subset, a failure from one crashing replica, and how much retries amplify."""
    out = _config_rejections(obs) + list(findings)
    out = [_retry_amplification(obs, _pod_crash(obs, _subset(obs, f))) for f in out]
    return [_symptom(obs, f) for f in out] if not obs.edge_errors else out


def _symptom(obs: Observations, f: Finding) -> Finding:
    """Part I (window totals): a finding read only from sampled records cites the failing caller's user-visible
    error series, so a claim rests on a metric. It shows that requests fail, not why: strength is unchanged."""
    if f.strength != "weak":
        return f
    svc = next((s for s in (f.caller, f.callee) if s and s in obs.symptoms), None)
    if svc is None:
        return f
    errs, total, evs = obs.symptoms[svc]
    if not errs:
        return f
    rate = f" ({errs / total:.1%})" if total else ""
    note = (
        f"user-visible errors of {svc}: {int(errs)}/{int(total) if total else '?'}{rate} in the window; the "
        "series shows that requests fail, not the mechanism"
    )
    return replace(f, supporting=_uniq(f.supporting + evs), notes=(*f.notes, note))


def _config_rejections(obs: Observations) -> list[Finding]:
    out: list[Finding] = []
    for lg in obs.logs:
        m = _INVALID_CFG.search(lg.text or "")
        if not m or not lg.service or lg.level.upper() not in _SEVERE:
            continue
        key, value = m.group(1).split(".")[-1], m.group(2)
        ready, spec, devs = obs.deployments.get(lg.service, (None, None, ()))
        notes = [f"{lg.service} rejects its configuration: {key}={value} ({lg.evidence})"]
        if ready is not None:
            notes.append(f"{int(ready)}" + (f" of {int(spec)}" if spec else "") + f" replicas of {lg.service} ready")
        prior = next((f for f in out if f.callee == lg.service), None)
        if prior is not None:
            out[out.index(prior)] = replace(
                prior,
                supporting=_uniq(prior.supporting + (lg.evidence,)),
                invalid=_uniq(prior.invalid + ((key, value),)),
            )  # type: ignore[arg-type]
            continue
        out.append(
            Finding(
                M.CONFIG_REJECTED,
                None,
                lg.service,
                "destination",
                "strong" if ready == 0 else "weak",
                _uniq((lg.evidence, *devs)),
                notes=tuple(notes),
                invalid=((key, value),),
            )
        )
    return out


def _attr(attrs: dict, keys: tuple[str, ...]) -> str | None:
    return next((str(attrs[k]) for k in keys if attrs.get(k)), None)


def _subset(obs: Observations, f: Finding) -> Finding:
    if f.mechanism is not M.UPSTREAM_ERROR or not f.callee or len(obs.subsets) < 2:
        return f
    named: dict[str, list[str]] = {}
    for sp in obs.spans:
        on_edge = (sp.kind == "CLIENT" and sp.peer == f.callee) or (sp.kind == "SERVER" and sp.service == f.callee)
        if on_edge and (sp.status or 0) >= 500 and (v := _attr(sp.attrs, _SUBSET_KEYS)):
            named.setdefault(v, []).append(sp.evidence)
    for lg in obs.logs:
        if (lg.attrs.get("upstream") == f.callee or lg.service == f.callee) and (v := _attr(lg.attrs, _SUBSET_KEYS)):
            named.setdefault(v, []).append(lg.evidence)
    if len(named) != 1:
        return f
    sub, evs = next(iter(named.items()))
    mine = next((x for x in obs.subsets if x.value == sub), None)
    others = [x for x in obs.subsets if mine is not None and x.label == mine.label and x.value != sub]
    if mine is None or not others or mine.rate is None:
        return f
    o_err, o_tot = sum(x.errors for x in others), sum(x.total for x in others)
    o_rate = o_err / o_tot if o_tot else 0.0
    if mine.errors < obs.floor or mine.rate < 0.5 or mine.rate < obs.ratio * max(o_rate, 1e-9):
        return f
    rest = ", ".join(x.value for x in others)
    note = (
        f"errors concentrated in subset {sub}: {int(mine.errors)}/{int(mine.total)} ({mine.rate:.1%}) vs {rest} "
        f"{int(o_err)}/{int(o_tot)} ({o_rate:.2%}); the {sub} subset of {f.callee} fails, not the service"
    )
    return replace(
        f,
        mechanism=M.CANARY_FAILURE,
        strength="strong",
        subset=sub,
        notes=(note, *f.notes),
        supporting=_uniq(f.supporting + mine.evidence + tuple(e for x in others for e in x.evidence) + tuple(evs)),
    )


def _pod_crash(obs: Observations, f: Finding) -> Finding:
    if f.mechanism not in (M.CONNECTION_TERMINATION, M.UPSTREAM_ERROR) or not f.callee:
        return f
    named: dict[str, list[str]] = {}
    for sp in obs.spans:
        if sp.service == f.callee and (sp.status or 0) >= 500 and (v := _attr(sp.attrs, _POD_KEYS)):
            named.setdefault(v, []).append(sp.evidence)
    for name, pod in obs.pods.items():
        if pod.crash_logs and any(lg.evidence in pod.crash_logs and lg.service == f.callee for lg in obs.logs):
            named.setdefault(name, []).extend(pod.crash_logs)
    crashing = [
        n
        for n in named
        if (p := obs.pods.get(n)) is not None and (p.crash_logs or (p.restarts or 0) > 0 or p.ready == 0)
    ]
    if len(crashing) != 1 or len(named) != 1:
        return f
    pod = obs.pods[crashing[0]]
    detail = (
        (["CrashLoopBackOff"] if pod.crash_logs else [])
        + ([f"{int(pod.restarts)} restarts"] if pod.restarts else [])
        + (["not ready"] if pod.ready == 0 else [])
    )
    ready, spec, devs = obs.deployments.get(f.callee, (None, None, ()))
    scope = f"; {int(ready)} of {int(spec)} replicas of {f.callee} ready" if ready is not None and spec else ""
    note = f"errors come from one replica {pod.pod} ({', '.join(detail)}){scope}: one replica, not the service"
    return replace(
        f,
        mechanism=M.POD_CRASH,
        strength="strong",
        pod=pod.pod,
        notes=(note, *f.notes),
        supporting=_uniq(f.supporting + pod.evidence + pod.crash_logs + devs + tuple(named[pod.pod])),
    )


def _retry_amplification(obs: Observations, f: Finding) -> Finding:
    if f.mechanism is not M.RETRY_EXHAUSTION:
        return f

    def ctr(name: str):
        c = obs.envoy.get(name)
        return c if c is not None and c.window is not None and c.upstream in (None, f.callee) else None

    tot, rt = ctr("envoy_cluster_upstream_rq_total"), ctr("envoy_cluster_upstream_rq_retry")
    ok, lim = ctr("envoy_cluster_upstream_rq_retry_success"), ctr("envoy_cluster_upstream_rq_retry_limit_exceeded")
    if tot is None or rt is None or not tot.window or tot.window <= (rt.window or 0):
        return f
    parts = [
        (
            f"retries: {int(rt.window or 0)} of {int(tot.window)} upstream attempts are retries "
            f"(load x{tot.window / (tot.window - (rt.window or 0)):.2f})"
        )
    ]
    if ok is not None:
        parts.append(f"{int(ok.window or 0)} retry successes")
    if lim is not None and lim.window:
        parts.append(f"{int(lim.window)} requests exhausted their retries")
        if ok is not None and not ok.window:
            parts.append(f"{1 + (rt.window or 0) / lim.window:g} attempts per failed request")
    note = "; ".join(parts) + ": retries amplify the failure of " + str(f.callee) + ", they do not cause it"
    return replace(
        f,
        notes=(note, *f.notes),
        supporting=_uniq(f.supporting + tuple(c.evidence for c in (tot, rt, ok, lim) if c is not None)),
    )


# ---- field semantics and the Mechanism Signature Check ------------------------------------------------------------


@dataclass(frozen=True)
class FieldRule:
    kind: str
    pattern: re.Pattern
    mechanisms: frozenset[Mechanism]
    harmful: str  # decrease | increase | any
    protocols: tuple[str, ...] = ()  # empty = any protocol
    role: str = "cause"  # cause | amplifier (changes how often a failure is retried; cannot start one)


_RULES = (
    FieldRule(
        "DestinationRule",
        re.compile(r"^trafficPolicy\.connectionPool\.http\.http1MaxPendingRequests$"),
        frozenset({M.HTTP1_POOL_OVERFLOW}),
        "decrease",
        ("HTTP/1.1",),
    ),
    FieldRule(
        "DestinationRule",
        re.compile(r"^trafficPolicy\.connectionPool\.tcp\.maxConnections$"),
        frozenset({M.HTTP1_POOL_OVERFLOW}),
        "decrease",
        ("HTTP/1.1",),
    ),
    FieldRule(
        "DestinationRule",
        re.compile(r"^trafficPolicy\.connectionPool\.http\.http2MaxRequests$"),
        frozenset({M.HTTP2_STREAM_LIMIT}),
        "decrease",
        ("HTTP/2",),
    ),
    FieldRule(
        "DestinationRule",
        re.compile(r"^trafficPolicy\.connectionPool\.http\.maxRequestsPerConnection$"),
        frozenset({M.HTTP1_POOL_OVERFLOW}),
        "decrease",
        ("HTTP/1.1",),
    ),
    FieldRule(
        "DestinationRule",
        re.compile(r"^trafficPolicy\.outlierDetection\.maxEjectionPercent$"),
        frozenset({M.OUTLIER_FULL_EJECTION, M.OUTLIER_PARTIAL_EJECTION}),
        "increase",
    ),
    FieldRule(
        "DestinationRule",
        re.compile(
            r"^trafficPolicy\.outlierDetection\.(consecutive5xxErrors|"
            r"consecutiveGatewayErrors|consecutiveErrors)$"
        ),
        frozenset({M.OUTLIER_FULL_EJECTION, M.OUTLIER_PARTIAL_EJECTION}),
        "decrease",
    ),
    FieldRule(
        "DestinationRule",
        re.compile(r"^trafficPolicy\.outlierDetection\.baseEjectionTime$"),
        frozenset({M.OUTLIER_FULL_EJECTION, M.OUTLIER_PARTIAL_EJECTION}),
        "increase",
    ),
    FieldRule("VirtualService", re.compile(r"^http\[\d+\]\.timeout$"), frozenset({M.DEADLINE}), "decrease"),
    FieldRule(
        "VirtualService",
        re.compile(r"^http\[\d+\]\.retries(\..*)?$"),
        frozenset({M.RETRY_EXHAUSTION}),
        "any",
        role="amplifier",
    ),
    FieldRule("DestinationRule", re.compile(r"^subsets\[(?P<subset>[^\]]+)\]\."), frozenset({M.CANARY_FAILURE}), "any"),
    FieldRule("EnvoyFilter", re.compile(r"local_rate_limit|token_bucket"), frozenset({M.LOCAL_RATE_LIMIT}), "decrease"),
)
_APP_SOURCES_MECH = frozenset({M.UPSTREAM_ERROR, M.UPSTREAM_LATENCY})


def field_rule(kind: str | None, path: str) -> FieldRule | None:
    for r in _RULES:
        if r.kind == kind and r.pattern.search(path):
            return r
    return None


def _num(v: str | None) -> float | None:
    if v is None:
        return None
    m = re.fullmatch(r"\s*(-?\d+(?:\.\d+)?)\s*(ms|s|m)?\s*", str(v))
    if not m:
        return None
    n = float(m.group(1))
    return n * {"ms": 0.001, "s": 1, "m": 60}.get(m.group(2) or "", 1)


def _direction(before: str | None, after: str | None) -> str | None:
    b, a = _num(before), _num(after)
    if b is None or a is None:
        return None
    return "increase" if a > b else "decrease" if a < b else "same"


@dataclass(frozen=True)
class Fit:
    fit: str  # strong | weak | unknown | none | contradicted
    mechanism: Mechanism | None
    supporting: tuple[str, ...] = ()
    contradicting: tuple[str, ...] = ()
    reasons: tuple[str, ...] = ()
    field_fits: tuple[tuple[str, str, str], ...] = ()  # (path, verdict, reason)
    timing: str = "unknown"  # feasible | after_onset | unknown
    causal: str = "unknown"  # on_path | off_path | unknown

    def public(self) -> dict:
        return {
            "fit": self.fit,
            "mechanism": self.mechanism.value if self.mechanism else None,
            "supporting": list(self.supporting),
            "contradicting": list(self.contradicting),
            "reasons": list(self.reasons),
            "timing": self.timing,
            "causal": self.causal,
            "field_fits": [{"path": p, "verdict": v, "reason": r} for p, v, r in self.field_fits],
        }


def _target(candidate) -> tuple[str | None, str | None]:
    if not candidate.target or "/" not in candidate.target:
        return None, None
    kind, _, name = candidate.target.partition("/")
    return kind, name


def fit_candidate(
    candidate,
    findings: Sequence[Finding],
    directory,
    *,
    protocol: str | None,
    onset: datetime | None,
    destination_series: dict[str, tuple[str, bool]] | None = None,
) -> Fit:
    """Can this exact change produce the observed mechanism on the observed edge, before the onset?

    `destination_series` maps a service to (evidence alias, rose?) for its 5xx at reporter=destination, so an app
    deploy of a service whose own errors did not rise is contradicted by measurement, not by opinion."""
    kind, name = _target(candidate)
    ev = tuple(candidate.evidence)
    if candidate.no_op:
        return Fit(
            "none",
            None,
            ev,
            (),
            ("no effective change (read-only verb, skipped sync or same value)",),
            timing=_timing(candidate, onset),
            causal="unknown",
        )
    if kind is None:
        return Fit(
            "unknown",
            None,
            ev,
            (),
            ("the changed object and field are unknown (history unavailable)",),
            timing=_timing(candidate, onset),
        )
    timing = _timing(candidate, onset)
    failing = {f.callee for f in findings if f.callee}
    svc = candidate.service
    edge_services = {s for s in directory.services if directory.on_edge_path(s)}
    if findings:
        causal = (
            "on_path"
            if svc in failing
            else "off_path"
            if (svc and not directory.affects(svc, failing)) or (not svc and kind == "DestinationRule")
            else "unknown"
        )
    else:
        causal = (
            "on_path"
            if svc and directory.affects(svc, edge_services)
            else "off_path"
            if svc or kind in ("DestinationRule", "Deployment")
            else "unknown"
        )

    field_fits: list[tuple[str, str, str]] = []
    mesh_rules = [(f, field_rule(kind, f.path)) for f in candidate.fields]
    if not findings:
        possible = [r for _, r in mesh_rules if r]
        if causal == "off_path":
            return Fit(
                "none",
                None,
                ev,
                (),
                (f"{candidate.target} is off the causal path to the edge",),
                timing=timing,
                causal=causal,
            )
        reasons = ["no failure signal was observed in the analysis window; the change is unconfirmed"]
        if possible:
            reasons.append(
                f"field semantics allow {sorted(m.value for r in possible for m in r.mechanisms)} if load "
                "reaches the new limit (for example at peak)"
            )
        return Fit(
            "unknown",
            next(iter(possible[0].mechanisms)) if possible else None,
            ev,
            (),
            tuple(reasons),
            timing=timing,
            causal=causal,
        )

    best: tuple[int, Fit] | None = None
    for f in findings:
        if f.callee is None:
            continue
        reasons: list[str] = []
        ffits: list[tuple[str, str, str]] = []
        if f.mechanism is M.CONFIG_REJECTED:
            got = _config_rejected_fit(candidate, f, name, svc, ev, timing)
            if got is not None and (best is None or got[0] > best[0]):
                best = got
            continue
        if any(r for _, r in mesh_rules):
            unbound = kind in ("VirtualService", "EnvoyFilter") and not directory.exists(name)
            # exact identity: the callee's own object, or the callee's object for the failing subset
            # ("<callee>-<subset>", both tokens taken verbatim from the evidence); no fuzzy match
            subset_object = bool(f.subset) and name == f"{f.callee}-{f.subset}"
            if name != f.callee and not unbound and not subset_object:
                continue  # a mesh object for another service: not this edge
            if unbound and not any(r and f.mechanism in r.mechanisms for _, r in mesh_rules):
                continue
            score = 0
            for fc, rule in mesh_rules:
                if rule is None:
                    ffits.append((fc.path, "unrelated", "field has no known effect on this mechanism"))
                    continue
                proto_ok = not rule.protocols or (protocol or "HTTP/1.1") in rule.protocols
                sm = rule.pattern.search(fc.path)
                if sm and "subset" in rule.pattern.groupindex and sm.group("subset") != f.subset:
                    ffits.append(
                        (
                            fc.path,
                            "unrelated",
                            (
                                f"defines subset {sm.group('subset')}, not the failing "
                                f"subset {f.subset or '(none observed)'}"
                            ),
                        )
                    )
                    continue
                if f.mechanism not in rule.mechanisms or not proto_ok:
                    verdict = (
                        "red_herring"
                        if not proto_ok or rule.mechanisms & {M.HTTP1_POOL_OVERFLOW, M.HTTP2_STREAM_LIMIT}
                        else "unrelated"
                    )
                    why = (
                        f"under {protocol} this field cannot produce {f.mechanism.value}"
                        if not proto_ok
                        else f"this field produces {sorted(m.value for m in rule.mechanisms)}, not {f.mechanism.value}"
                    )
                    ffits.append((fc.path, verdict, why))
                    continue
                d = _direction(fc.before, fc.after)
                if rule.harmful == "any" or d == rule.harmful:
                    if rule.role == "amplifier":
                        ffits.append(
                            (
                                fc.path,
                                "amplifier",
                                (f"{fc.before}->{fc.after} changes how often a failed request is retried"),
                            )
                        )
                        continue
                    ffits.append(
                        (fc.path, "fits", (f"{fc.before}->{fc.after} ({rule.harmful}) produces {f.mechanism.value}"))
                    )
                    score = max(score, 2)
                elif d in ("increase", "decrease"):
                    ffits.append(
                        (
                            fc.path,
                            "contradicts",
                            (f"{fc.before}->{fc.after} is an {d}; only a {rule.harmful} produces {f.mechanism.value}"),
                        )
                    )
                else:
                    ffits.append((fc.path, "fits", "value is not numeric; direction unknown"))
                    score = max(score, 1)
            verdicts = {v for _, v, _ in ffits}
            if score == 0 and "amplifier" in verdicts:
                amp = (
                    next(n for n in f.notes if n.startswith("retries:"))
                    if any(n.startswith("retries:") for n in f.notes)
                    else "no retry counters in the evidence"
                )
                fx = Fit(
                    "none",
                    f.mechanism,
                    ev,
                    (),
                    (
                        (
                            f"amplifier, not a cause: {candidate.target} "
                            + "; ".join(r for _, v, r in ffits if v == "amplifier")
                            + f"; {amp}"
                        ),
                    ),
                    tuple(ffits),
                    timing,
                    "on_path",
                )
                rank = 0.5
            elif score == 2 and unbound:
                fx = Fit(
                    "weak",
                    f.mechanism,
                    _uniq(f.supporting + ev),
                    f.contradicting,
                    (
                        (
                            f"{candidate.target} changes a field that produces {f.mechanism.value}; which workloads it "
                            "binds to (route host / workload selector) is not in the evidence"
                        ),
                    ),
                    tuple(ffits),
                    timing,
                    "on_path",
                )
                rank = 2
            elif score == 2:
                fx = Fit(
                    "strong" if f.strength == "strong" else "weak",
                    f.mechanism,
                    _uniq(f.supporting + ev),
                    f.contradicting,
                    ((f"{candidate.target} is the callee on the failing edge {f.caller or '?'} -> {f.callee}"),),
                    tuple(ffits),
                    timing,
                    "on_path",
                )
                rank = 3
            elif score == 1:
                fx = Fit(
                    "weak",
                    f.mechanism,
                    _uniq(f.supporting + ev),
                    f.contradicting,
                    ("field direction unknown",),
                    tuple(ffits),
                    timing,
                    "on_path",
                )
                rank = 2
            elif "contradicts" in verdicts:
                fx = Fit(
                    "contradicted",
                    f.mechanism,
                    ev,
                    f.supporting[:3],
                    tuple(r for _, v, r in ffits if v == "contradicts"),
                    tuple(ffits),
                    timing,
                    "on_path",
                )
                rank = 1
            else:
                fx = Fit("none", f.mechanism, ev, (), tuple(r for _, _, r in ffits), tuple(ffits), timing, "on_path")
                rank = 0
        else:
            # Non-mesh change (flag, configmap, image, app config): can only cause the callee's own failure.
            if f.mechanism in _APP_SOURCES_MECH and svc and svc == f.callee:
                fx = Fit(
                    "weak",
                    f.mechanism,
                    _uniq(f.supporting + ev),
                    (),
                    (
                        (
                            f"{candidate.target} is owned by {svc}, the failing callee; the link is semantic "
                            "(service catalog), so a human or the model must read the change"
                        ),
                    ),
                    (),
                    timing,
                    "on_path",
                )
                rank = 2
            elif kind == "Deployment" and svc and destination_series and svc in destination_series:
                alias, rose = destination_series[svc]
                if rose:
                    fx = Fit(
                        "weak",
                        M.UPSTREAM_ERROR,
                        _uniq((alias,) + ev),
                        (),
                        (f"{svc}'s own 5xx at reporter=destination rose after the deploy",),
                        (),
                        timing,
                        "on_path",
                    )
                    rank = 2
                else:
                    reasons.append(
                        f"an application deploy of {svc} would show 5xx at reporter=destination for {svc}; "
                        f"{alias} shows no rise, while the observed signature is {f.mechanism.value} "
                        f"on {f.caller or '?'} -> {f.callee}"
                    )
                    fx = Fit(
                        "contradicted",
                        f.mechanism,
                        ev,
                        (alias,) + f.supporting[:2],
                        tuple(reasons),
                        (),
                        timing,
                        "on_path" if svc in {x.caller for x in findings} else causal,
                    )
                    rank = 1
            else:
                why = (
                    f"{candidate.target} acts on {svc}, which is not the failing callee {f.callee}"
                    if svc
                    else f"{candidate.target} has no known owner on the failing edge"
                )
                fx = Fit("none", f.mechanism, ev, (), (why,), (), timing, causal)
                rank = 0
        if best is None or rank > best[0]:
            best = (rank, fx)
    if best is None:
        return Fit(
            "none",
            None,
            ev,
            (),
            ((f"{candidate.target} is not the callee of any failing edge ({', '.join(sorted(failing)) or 'none'})"),),
            tuple(field_fits),
            timing,
            "off_path" if causal != "on_path" else causal,
        )
    return best[1]


def _config_rejected_fit(
    candidate, f: Finding, name: str | None, svc: str | None, ev: tuple[str, ...], timing: str
) -> tuple[float, Fit] | None:
    """A change that sets exactly the value the callee rejects is a cause; one whose *previous* value is that value
    is a rollback hazard (rolling it back restores the crash), never a cause."""
    if f.callee not in (name, svc):
        return None
    log_ev = f.supporting[0] if f.supporting else "?"
    for fc in candidate.fields:
        key = fc.path.split(".")[-1]
        for k, v in f.invalid:
            if k != key:
                continue
            if str(fc.after) == v:
                return 3, Fit(
                    "strong" if f.strength == "strong" else "weak",
                    M.CONFIG_REJECTED,
                    _uniq(f.supporting + ev),
                    (),
                    (f"{candidate.target} sets {fc.path} to {v}, the value {f.callee} rejects ({log_ev})",),
                    ((fc.path, "fits", f"{fc.before}->{fc.after} sets the rejected value"),),
                    timing,
                    "on_path",
                )
            if str(fc.before) == v:
                why = (
                    f"rollback hazard: the previous value {v} of {fc.path} is the value {f.callee} rejects "
                    f"({log_ev}); rolling back this change would restore the crash. The running value {v} differs "
                    f"from this revision's {fc.after}: the live object does not match it"
                )
                return 0.5, Fit(
                    "none", M.CONFIG_REJECTED, ev, (), (why,), ((fc.path, "rollback_hazard", why),), timing, "on_path"
                )
    return None


def _timing(candidate, onset: datetime | None) -> str:
    if onset is None or candidate.effective_at is None:
        return "unknown"
    return "feasible" if candidate.effective_at <= onset else "after_onset"


@dataclass(frozen=True)
class SignatureVerdict:
    candidate_key: str
    vetoed: bool
    reason: str
    extra: tuple[str, ...] = field(default_factory=tuple)
