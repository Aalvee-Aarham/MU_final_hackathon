import { useQuery } from "@tanstack/react-query";
import { getJson, type CountersPreview, type Evaluated, type SloPreview } from "../api";
import { useSession } from "../session";
import { ApiState, Badge, num, pct, TierTable, times, Timeline } from "../ui";

export function Overview({ dataset, fixtures }: { dataset: string; fixtures: string }) {
  return dataset.startsWith("advanced/") ? <CountersView dataset={dataset} fixtures={fixtures} /> : <R1View dataset={dataset} fixtures={fixtures} />;
}

// ---- 5-minute fixtures: R1 + R3 ----------------------------------------------------------------

function R1View({ dataset, fixtures }: { dataset: string; fixtures: string }) {
  const { t } = useSession();
  const path = `/preview/slo?dataset=${encodeURIComponent(dataset)}&fixtures=${encodeURIComponent(fixtures)}`;
  const q = useQuery({ queryKey: [path], queryFn: () => getJson<SloPreview>(path), refetchInterval: false });
  if (q.error) return <ApiState error={q.error} what="SLO preview" />;
  if (!q.data) return <p>Loading…</p>;
  const p = q.data.data;
  return (
    <>
      <Header sev={p.severity} labels={[p.labels.provenance, p.labels.persisted ? "persisted" : "not persisted"]} legacy={p.labels.reading === "legacy"} />
      {p.evidence_gaps.length > 0 && (
        <div role="alert" className="panel warn"><strong>Evidence gaps (paths not averaged):</strong>
          <ul>{p.evidence_gaps.map((g, i) => <li key={i}><code>{g.kind}</code> {JSON.stringify(g)}</li>)}</ul></div>)}
      <div className="grid">
        <section className="panel">
          <h2>{t("Indicator (edge, exclusions applied)")}</h2>
          <table><tbody>
            <tr><th scope="row">Raw (dashboard) error rate</th><td>{pct(p.slo.raw_error_rate)} ({num(p.slo.raw_errors)} / {num(p.slo.population)})</td></tr>
            <tr><th scope="row">User-visible error rate</th><td><strong>{pct(p.slo.error_rate)}</strong> ({num(p.slo.eligible_errors)} / {num(p.slo.eligible)})</td></tr>
            <tr><th scope="row">SLI</th><td>{p.slo.error_rate == null ? "unknown" : pct(1 - p.slo.error_rate)} vs objective {pct(p.slo.objective, 2)}</td></tr>
            <tr><th scope="row">Burn (data window)</th><td><strong>{times(p.slo.burn)}</strong></td></tr>
            <tr><th scope="row">Metric-series path</th><td>{p.slo_metric.eligible == null ? <Badge kind="UNAVAILABLE">UNAVAILABLE</Badge>
              : <>{pct(p.slo_metric.error_rate)} ({num(p.slo_metric.eligible_errors)} / {num(p.slo_metric.eligible)}), burn {times(p.slo_metric.burn)} <small>from {p.slo_metric.series.join(", ")}</small></>}</td></tr>
            <tr><th scope="row">Canary health (erratum 9)</th><td>{p.slo.canary_failure_rate == null ? "no canary traffic" : `${pct(p.slo.canary_failure_rate, 1)} failing`}</td></tr>
            <tr><th scope="row">Shed rate (erratum 9)</th><td>{pct(p.slo.shed_rate, 1)}</td></tr>
            <tr><th scope="row">30-day budget consumed</th><td>{pct(p.budget.consumed_fraction, 2)} of {num(Math.round(p.budget.allowed))} allowed {p.budget.estimated && <Badge kind="ESTIMATED">ESTIMATED</Badge>}</td></tr>
          </tbody></table>
        </section>
        <Waterfall p={p} />
      </div>
      <section className="panel"><TierTable tiers={p.tiers} caption="Burn-rate tiers (D7: long windows beyond the data are projected, never silent)" /></section>
      <Blast p={p} />
      <details className="panel fold"><summary>Assumptions</summary><ul>{p.labels.assumptions.map((a) => <li key={a}>{a}</li>)}</ul></details>
    </>
  );
}

function Waterfall({ p }: { p: SloPreview }) {
  const { t } = useSession();
  const rows = [{ label: "Edge population", n: p.slo.population, kind: "base" },
    ...p.slo.rules.map((r) => ({ label: `− ${r.id}${r.enabled ? "" : " (off)"}`, n: -r.removed, kind: "rule", r })),
    { label: "Eligible", n: p.slo.eligible, kind: "base" }];
  const max = p.slo.population || 1;
  return (
    <section className="panel">
      <h2>{t("Exclusion waterfall")}</h2>
      <table>
        <thead><tr><th>Step</th><th>Requests</th><th aria-hidden="true"></th><th>Error rate without this rule</th></tr></thead>
        <tbody>{rows.map((x) => (
          <tr key={x.label}>
            <td>{x.label}</td><td>{num(Math.abs(x.n))}</td>
            <td aria-hidden="true"><div className="bar" style={{ width: `${(Math.abs(x.n) / max) * 160}px`, background: x.kind === "rule" ? "var(--amber)" : "var(--accent)" }} /></td>
            <td>{"r" in x && x.r ? <span title={x.r.explanation}>{pct(x.r.error_rate_without)} ({times(x.r.burn_without)})</span> : ""}</td>
          </tr>))}
        </tbody>
      </table>
      <small>Each rule's counterfactual keeps every other enabled rule. Overlaps are removed once, in configured order.</small>
    </section>
  );
}

function Blast({ p }: { p: SloPreview }) {
  const { t } = useSession();
  const b = p.blast, i = b.internal;
  return (
    <section className="panel">
      <h2>{t("Blast radius")} (R3)</h2>
      <p>Failure observed at: {b.failure_observed_at.join(", ") || "none"} · impact toward the edge: <strong>{b.services.join(" → ") || "none"}</strong>
        {b.unknown.length > 0 && <> · unknown IDs (not expanded): {b.unknown.join(", ")}</>}</p>
      <div className="grid">
        <table><caption>User-visible vs internal</caption><tbody>
          <tr><th scope="row">User-visible errors (budget charged)</th><td>{num(b.user_visible.errors)} / {num(b.user_visible.requests)} = {pct(b.user_visible.error_rate)}</td></tr>
          <tr><th scope="row">Internal attempt error rate</th><td>{num(i.failed_attempts)} / {num(i.attempts)} = {pct(i.attempt_error_rate, 2)}</td></tr>
          <tr><th scope="row">Attempts per failed request</th><td>{i.attempts_per_failed == null ? "unknown (logical failures not known)" : i.attempts_per_failed.toFixed(2)}</td></tr>
          <tr><th scope="row">Retry fraction</th><td>{pct(i.retry_fraction, 2)} ({num(i.retries)} retries)</td></tr>
          <tr><th scope="row">Load amplification</th><td>{times(i.load_amplification)}</td></tr>
          {Object.entries(b.amplification_counters).map(([k, v]) => <tr key={k}><th scope="row"><code>{k}</code></th><td>{num(v.value)} <small>{v.id}</small></td></tr>)}
        </tbody></table>
        <div>
          <table><caption>Routes with failures</caption><thead><tr><th>Route</th><th>Requests</th><th>Eligible errors</th><th>Canary errors</th><th>Shed</th></tr></thead>
            <tbody>{Object.entries(b.routes).map(([r, v]) => <tr key={r}><td>{r}</td><td>{num(v.requests)}</td><td>{num(v.errors)}</td><td>{num(v.canary_errors)}</td><td>{num(v.shed)}</td></tr>)}</tbody></table>
          <table><caption>Pods named in evidence</caption><thead><tr><th>Pod</th><th>Service</th><th>Metric-confirmed</th><th>Evidence</th></tr></thead>
            <tbody>{Object.entries(b.pods.named).map(([pod, v]) => <tr key={pod}><td>{pod}</td><td>{v.service ?? "unknown"}</td><td>{v.metric_confirmed ? "yes" : "no (logs alone never set severity)"}</td><td>{v.evidence.join(", ")}</td></tr>)}
              {Object.keys(b.pods.named).length === 0 && <tr><td colSpan={4}>none</td></tr>}</tbody></table>
          <p>Merchants: {b.merchants_known ? "" : "unknown (no merchant dimension in this data)"}</p>
        </div>
      </div>
    </section>
  );
}

function Header({ sev, labels, legacy }: { sev: SloPreview["severity"]; labels: string[]; legacy?: boolean }) {
  return (
    <section className="panel" aria-label="Severity">
      <p><Badge kind={sev.level}>{sev.level}</Badge>{sev.provisional && <Badge kind="watch">PROVISIONAL</Badge>}{sev.level === "UNATTRIBUTED" && <> impact {sev.impact}</>}
        {" "}{sev.reason}</p>
      <p><small>Labels: {labels.join(" · ")}</small>{legacy && <> <Badge kind="LEGACY">LEGACY (Part I reading, not the corrected default)</Badge></>}</p>
    </section>
  );
}

// ---- 72 h counters: R8 -------------------------------------------------------------------------

function CountersView({ dataset, fixtures }: { dataset: string; fixtures: string }) {
  const path = `/preview/counters?dataset=${encodeURIComponent(dataset)}&fixtures=${encodeURIComponent(fixtures)}`;
  const q = useQuery({ queryKey: [path], queryFn: () => getJson<CountersPreview>(path), refetchInterval: false });
  if (q.error) return <ApiState error={q.error} what="72 h evaluator" />;
  if (!q.data) return <p>Loading 72 h counters…</p>;
  const c = q.data.data;
  return (
    <>
      <Header sev={c.severity} labels={[String(c.labels.provenance), String(c.labels.reading), `increment policy: ${c.gap_policy}`]} />
      {c.no_data.firing && <p role="alert" className="panel warn"><Badge kind="UNAVAILABLE">NO DATA</Badge> the latest point is missing: the no-data alert is firing.</p>}
      <section className="panel">
        <h2>Availability</h2>
        {c.availability ? <>
          <p><small>{c.availability.population}</small></p>
          {c.availability.timeline && <Timeline points={c.availability.timeline} label="Availability error rate (15 min buckets)" objective={c.availability.objective} />}
          <TierTable tiers={c.availability.tiers} caption={`Availability tiers (objective ${pct(c.availability.objective, 2)}, ${c.availability.strategy})`} />
        </> : <Badge kind="UNAVAILABLE">UNAVAILABLE</Badge>}
      </section>
      <section className="panel">
        <h2>Latency (≤ {c.latency.validity.threshold_ms ?? "?"} ms)</h2>
        {!c.latency.validity.valid && <p role="alert"><Badge kind="DEGRADED">INVALID DATA</Badge> {c.latency.validity.reason ?? "bucket consistency failed in: " +
          Object.entries(c.latency.validity.windows ?? {}).filter(([, v]) => !v.valid).map(([w]) => w).join(", ")}</p>}
        {c.latency.timeline && <Timeline points={c.latency.timeline} label="Share of requests slower than the threshold" objective={c.latency.objective ?? 0.99} />}
        {c.latency.tiers && <TierTable tiers={c.latency.tiers} caption={`Latency tiers (objective ${pct(c.latency.objective, 2)})`} />}
      </section>
      <div className="grid">
        <Slices title="Merchants" slices={c.merchants} />
        <Slices title="Routes (low-traffic guard)" slices={c.routes} />
      </div>
      <div className="grid">
        <section className="panel">
          <h2>Client-side rejections</h2>
          <table><thead><tr><th>Series</th><th>72 h</th><th>Last {c.rejections[0]?.recent_minutes ?? 5} min</th></tr></thead>
            <tbody>{c.rejections.map((r, i) => <tr key={i}><td><code>{Object.entries(r.labels).map(([k, v]) => `${k}=${v}`).join(" ")}</code></td><td>{num(r.count_72h)}</td><td>{num(r.recent)}</td></tr>)}</tbody></table>
          <small>{c.rejections[0]?.reason}</small>
        </section>
        <section className="panel">
          <h2>Gaps and no-data alert</h2>
          <ul>{c.gaps.map((g) => <li key={g.from_point}>points {g.from_point}–{g.to_point} ({g.minutes} min missing; {g.increment_policy})</li>)}
            {c.gaps.length === 0 && <li>no gaps</li>}</ul>
          <p>No-data alert history: {c.no_data.history.map((h) => `fired at ${h.fired_at_point}, cleared at ${h.cleared_at_point}`).join("; ") || "none"}</p>
        </section>
      </div>
      <Triggers triggers={c.triggers} />
    </>
  );
}

function Slices({ title, slices }: { title: string; slices: Record<string, Evaluated> }) {
  return (
    <section className="panel">
      <h2>{title}</h2>
      <table><thead><tr><th>Slice</th><th>Error rate 1h</th><th>Error rate 3d</th><th>Decisions (T1–T4)</th></tr></thead>
        <tbody>{Object.entries(slices).map(([k, s]) => (
          <tr key={k}><td>{k}</td><td>{pct(s.windows["1h"]?.error_rate, 2)}</td><td>{pct(s.windows["3d"]?.error_rate, 3)}</td>
            <td>{s.tiers.map((t) => <Badge key={t.tier} kind={t.decision}>{t.decision}</Badge>)}</td></tr>))}
          {Object.keys(slices).length === 0 && <tr><td colSpan={4}>none in this data</td></tr>}</tbody></table>
    </section>
  );
}

function Triggers({ triggers }: { triggers: CountersPreview["triggers"] }) {
  return (
    <section className="panel">
      <h2>Observe triggers (handed to the incident pipeline)</h2>
      <ul>{triggers.map((t, i) => <li key={i}><Badge kind={t.decision}>{t.decision}</Badge> {t.kind} on {t.service} <small>{t.slo_result_id}</small></li>)}
        {triggers.length === 0 && <li>none</li>}</ul>
    </section>
  );
}
