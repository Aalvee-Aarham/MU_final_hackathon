import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { getJson, type ApiError, type SloPreview } from "./api";

const pct = (x: number | null) => (x === null ? "unknown" : `${(x * 100).toFixed(3)}%`);
const times = (x: number | null) => (x === null ? "unknown" : `${x.toFixed(2)}×`);
const DATASETS = ["corrected/A", "corrected/B", "corrected/C", "corrected/D", "corrected/E", "A", "B"];

// Base Overview page (plan.md §13). Stream 1 grows this into the full Overview + Incident pages.
export function App() {
  const [dataset, setDataset] = useState("corrected/B");
  const health = useQuery({ queryKey: ["healthz"], queryFn: () => getJson<{ status: string }>("/healthz") });
  const slo = useQuery({ queryKey: ["slo", dataset], queryFn: () => getJson<SloPreview>(`/preview/slo?dataset=${encodeURIComponent(dataset)}`) });
  const err = slo.error as ApiError | null;

  return (
    <main style={{ fontFamily: "system-ui, sans-serif", maxWidth: 1100, margin: "0 auto", padding: "1rem" }}>
      <header style={{ display: "flex", gap: "1rem", alignItems: "baseline", flexWrap: "wrap" }}>
        <h1 style={{ margin: 0 }}>CHA-BAGAN OPS AI</h1>
        <span>API: {health.isError ? "unreachable" : health.data?.data.status ?? "…"} · instance {health.data?.instance ?? "?"}</span>
      </header>

      <label>
        Dataset{" "}
        <select value={dataset} onChange={(e) => setDataset(e.target.value)}>
          {DATASETS.map((d) => <option key={d}>{d}</option>)}
        </select>
      </label>

      {err && <p role="alert">{err.error}: {err.message}</p>}
      {slo.data && (() => {
        const p = slo.data.data;
        return (
          <section>
            <p><strong>Label:</strong> {p.labels.provenance}, persisted: {String(p.labels.persisted)}</p>
            <table>
              <caption>Indicator (edge, exclusions applied)</caption>
              <tbody>
                <tr><th scope="row">Raw (dashboard) error rate</th><td>{pct(p.slo.raw_error_rate)} ({p.slo.raw_errors.toLocaleString()} / {p.slo.population.toLocaleString()})</td></tr>
                <tr><th scope="row">User-visible error rate</th><td>{pct(p.slo.error_rate)} ({p.slo.eligible_errors.toLocaleString()} / {p.slo.eligible.toLocaleString()})</td></tr>
                <tr><th scope="row">Burn (data window)</th><td>{times(p.slo.burn)}</td></tr>
                <tr><th scope="row">Canary failure rate</th><td>{pct(p.slo.canary_failure_rate)}</td></tr>
                <tr><th scope="row">Shed rate</th><td>{pct(p.slo.shed_rate)}</td></tr>
                <tr><th scope="row">30-day budget consumed</th><td>{pct(p.budget.consumed_fraction)} {p.budget.estimated && "(estimated)"}</td></tr>
              </tbody>
            </table>
            <table>
              <caption>Exclusions: removed, and the rate without each rule</caption>
              <thead><tr><th>Rule</th><th>Removed</th><th>Error rate without it</th><th>Explanation</th></tr></thead>
              <tbody>{p.slo.rules.map((r) => <tr key={r.id}><td>{r.id}</td><td>{r.removed.toLocaleString()}</td><td>{pct(r.error_rate_without)}</td><td>{r.explanation}</td></tr>)}</tbody>
            </table>
            <table>
              <caption>Burn-rate tiers (D7)</caption>
              <thead><tr><th>Tier</th><th>Windows</th><th>Factor</th><th>State</th><th>Decision</th><th>Clean prior</th><th>Sustained</th><th>Minutes to page</th></tr></thead>
              <tbody>{p.tiers.map((t) => (
                <tr key={t.tier}>
                  <td>{t.tier}</td><td>{t.long_min}m / {t.short_min}m</td><td>{t.factor}×</td><td>{t.state}</td><td>{t.decision}</td>
                  <td>{times(t.projected_clean_prior)}</td><td>{times(t.projected_sustained)}</td>
                  <td>{t.burn_minutes_to_page === null ? "—" : t.burn_minutes_to_page.toFixed(1)}</td>
                </tr>))}
              </tbody>
            </table>
          </section>
        );
      })()}
    </main>
  );
}
