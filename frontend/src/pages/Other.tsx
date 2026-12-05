// SLO config, Platform health, Learn (plan.md §13). Real endpoints only.
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { getJson, patchJson, type ApiError, type Rec, type SloPreview } from "../api";
import { useSession } from "../session";
import { Act, ago, ApiState, Badge, Fold, Kpi, Locked, num, PageHead, Pending, pct, Time, times } from "../ui";

const s = (x: unknown) => (x == null ? "unknown" : typeof x === "object" ? JSON.stringify(x) : String(x));

// ---- SLO config --------------------------------------------------------------------------------

type Version = { source: string; version: number | null; label: string | null; reason?: string; created_by?: string; created_at?: string };

export function SloConfig({ dataset, fixtures }: { dataset: string; fixtures: string }) {
  const { t, identity } = useSession();
  const qc = useQueryClient();
  const cfg = useQuery({ queryKey: ["/slo"], queryFn: () => getJson<Rec & { version: Version }>("/slo"), refetchInterval: false });
  const rules = (cfg.data?.data.exclusions ?? []) as { id: string; enabled?: boolean }[];
  const svc = Object.values((cfg.data?.data.services ?? {}) as Record<string, { objective: number }>)[0];
  const ver = cfg.data?.data.version;
  const [objective, setObjective] = useState<string>("");
  const [edits, setEdits] = useState<Record<string, boolean>>({});
  const [rationale, setRationale] = useState("");
  const isOn = (r: { id: string; enabled?: boolean }) => edits[r.id] ?? r.enabled !== false;
  const changed = Object.entries(edits).filter(([id, on]) => rules.find((r) => r.id === id)?.enabled !== false ? !on : on);
  const r1 = !dataset.startsWith("advanced/") ? dataset : "corrected/A";
  const base = `/preview/slo?dataset=${encodeURIComponent(r1)}&fixtures=${fixtures}`;
  const editedQ = base + (objective ? `&objective=${objective}` : "") + changed.map(([id, on]) => `&${on ? "enable" : "disable"}=${id}`).join("");
  const before = useQuery({ queryKey: [base, ver?.version], queryFn: () => getJson<SloPreview>(base), refetchInterval: false });
  const after = useQuery({ queryKey: [editedQ, ver?.version], queryFn: () => getJson<SloPreview>(editedQ), refetchInterval: false });
  const save = useMutation({
    mutationFn: () => patchJson<{ version: number }>("/slo/config", {
      objective: objective ? Number(objective) : undefined, exclusions: Object.fromEntries(changed), rationale,
      expected_version: ver?.version ?? undefined }, identity),
    onSuccess: () => { setEdits({}); setObjective(""); setRationale(""); qc.invalidateQueries(); },
  });
  const row = (label: string, f: (p: SloPreview) => string) => (
    <tr><th scope="row">{label}</th><td>{before.data ? f(before.data.data) : "…"}</td><td>{after.data ? f(after.data.data) : "…"}</td></tr>);
  return (
    <>
    <PageHead title={t("SLO config")} sub={t("Validate → preview → save. Every saved change is a new, attributable version.")} />
    <section className="panel">
      <ApiState error={cfg.error} what="SLO config" />
      {ver && <p>Effective config: {ver.source === "store" ? <>version <strong>{ver.version}</strong> by {ver.created_by}{ver.created_at && <> at <Time iso={ver.created_at} /></>}</>
        : <>file baseline <small>({ver.reason})</small></>} {ver.label && <Badge kind={ver.label}>{ver.label}</Badge>}</p>}
      <p><label>Objective <input inputMode="decimal" placeholder={String(svc?.objective ?? "")} value={objective} onChange={(e) => setObjective(e.target.value)} /></label></p>
      <fieldset><legend>Exclusions</legend>{rules.map((r) => (
        <label key={r.id} className="inline"><input type="checkbox" checked={isOn(r)} onChange={(e) => setEdits({ ...edits, [r.id]: e.target.checked })} /> {r.id}</label>))}</fieldset>
      <ApiState error={after.error} what="Preview" />
      <table><caption>Before / after on {r1} (the edited column is a preview until saved)</caption><thead><tr><th></th><th>Current config</th><th>Edited</th></tr></thead>
        <tbody>
          {row("Eligible errors / total", (p) => `${num(p.slo.eligible_errors)} / ${num(p.slo.eligible)}`)}
          {row("Error rate", (p) => pct(p.slo.error_rate))}
          {row("Burn", (p) => times(p.slo.burn))}
          {row("Tier 1 decision", (p) => p.tiers[0]?.decision ?? "?")}
          {row("Severity", (p) => p.severity.level)}
        </tbody></table>
      <p><label>Rationale (required) <input value={rationale} onChange={(e) => setRationale(e.target.value)} size={50} /></label>{" "}
        <Act cap="edit_slo" primary onClick={() => save.mutate()} disabled={save.isPending || !rationale.trim() || (!objective && changed.length === 0)}>{t("Save as new config version")}</Act></p>
      <Locked cap="edit_slo" />
      <ApiState error={save.error} what="Config versioning (PATCH /slo/config)" />
      {save.isSuccess && <p role="status">Saved version {save.data?.data.version}. Previews now recompute from it.</p>}
    </section>
      <Fold title={t("Version history")}>
      <Pending<{ versions: { version: number; created_by: string; created_at: string; rationale: string; changes: { path: string; before: unknown; after: unknown }[] }[] }>
        path="/slo/versions" what="Config history">
        {(h) => (
          <table><thead><tr><th>Version</th><th>By</th><th>When</th><th>Changes</th><th>Rationale</th></tr></thead>
            <tbody>{h.versions.map((v) => (
              <tr key={v.version}><td>{v.version}</td><td>{v.created_by}</td><td><Time iso={v.created_at} /></td>
                <td>{v.changes.map((c) => <div key={c.path}><code>{c.path}</code>: {String(c.before)} → {String(c.after)}</div>)}</td><td>{v.rationale}</td></tr>))}
              {h.versions.length === 0 && <tr><td colSpan={5}>No stored versions; the file baseline is in effect.</td></tr>}</tbody></table>)}
      </Pending>
      </Fold>
      <Fold title={t("Exported rules (OpenSLO / Prometheus)")}>
        <Pending<string> path="/export/rules?kind=openslo" what="OpenSLO export">{(t) => <pre className="scroll">{t}</pre>}</Pending>
        <Pending<string> path="/export/rules?kind=prometheus" what="Prometheus rules">{(t) => <pre className="scroll">{t}</pre>}</Pending>
      </Fold>
    </>
  );
}

// ---- Platform health ---------------------------------------------------------------------------

export function Platform() {
  const { t } = useSession();
  const ready = useQuery({ queryKey: ["/readyz"], queryFn: () => getJson<Rec>("/readyz"), retry: false, refetchInterval: 3000 });
  return (
    <>
      <PageHead title={t("Platform health")} sub={t("Self-observability (R13) and failover (R17) of this platform.")} />
      <Pending<Rec> path="/platform/status" what={t("Platform status")} every={3000}>
        {(p) => (
          <>
            {(p.degraded ?? []).length > 0 && <div className="panel warn" role="status"><strong>{t("Degraded")}:</strong><ul>{p.degraded.map((d: string) => <li key={d}>{d}</li>)}</ul></div>}
            <div className="kpis">
              <Kpi label={t("Serving instance")} value={p.instance} sub={ready.data ? `${t("ready")} · ${(ready.data.data.migrations ?? []).length} ${t("migrations")}` : t("not ready")} kind={ready.data ? "ok" : "fail"} />
              <Kpi label={t("Worker")} value={p.worker?.alive ? t("alive") : t("STALLED")} sub={p.worker?.heartbeat ? `${p.worker.heartbeat.instance} · ${Math.round(p.worker.age_s)}s` : t("no heartbeat")} kind={p.worker?.alive ? "ok" : "fail"} />
              <Kpi label={t("Outbox queue")} value={`${p.queue?.pending ?? "?"} / ${p.queue?.leased ?? "?"}`} sub={`${t("pending / leased")} · ${p.queue?.dead ?? 0} ${t("dead")}`} kind={(p.queue?.dead ?? 0) > 0 ? "watch" : undefined} />
              <Kpi label={t("Own SLO (this instance)")} value={p.own_slo?.sli == null ? "—" : pct(p.own_slo.sli, 2)} sub={`${p.own_slo?.requests ?? 0} req · ${p.own_slo?.errors_5xx ?? 0} 5xx`} />
              <Kpi label={t("Kill switch")} value={p.kill_switch ? t("ON") : t("off")} kind={p.kill_switch ? "fail" : undefined} sub={p.kill_switch_detail?.by ? `${t("by")} ${p.kill_switch_detail.by}` : ""} />
            </div>
            <div className="split even">
              <section className="panel"><h2>{t("Alerts (fire and clear history)")}</h2>
                <table><thead><tr><th>{t("Alert")}</th><th>{t("State")}</th><th>{t("Fired")}</th><th>{t("Cleared")}</th></tr></thead>
                  <tbody>{(p.alerts ?? []).map((a: Rec, i: number) => <tr key={i}><td><code>{a.name}</code></td><td><Badge kind={a.cleared_at ? "ok" : "fail"}>{a.cleared_at ? t("cleared") : t("firing")}</Badge></td>
                    <td>{a.fired_at ? <Time iso={a.fired_at} /> : "—"}</td><td>{a.cleared_at ? <Time iso={a.cleared_at} /> : "—"}</td></tr>)}
                    {(p.alerts ?? []).length === 0 && <tr><td colSpan={4} className="muted">{t("No alerts have fired: slo_page_burn, worker_stall (dead-man) and controller_reverted_action are armed.")}</td></tr>}</tbody></table>
              </section>
              <section className="panel"><h2>{t("Dependencies")}</h2>
                <table><tbody>
                  <tr><th>{t("Shared store")}</th><td><Badge kind={p.store?.ready ? "ok" : "fail"}>{p.store?.ready ? "PostgreSQL ok" : s(p.store?.reason)}</Badge></td></tr>
                  <tr><th>{t("Telemetry export")}</th><td><Badge kind={p.telemetry?.degraded ? "DEGRADED" : "ok"}>{p.telemetry?.exporter}</Badge> <small>{p.telemetry?.label ?? p.telemetry?.endpoint}</small></td></tr>
                  <tr><th>{t("LLM chain")}</th><td>{(p.llm?.chain ?? []).map((c: Rec) => <div key={c.model}><code>{c.model}</code> <small className="muted">{c.provider} · {c.keys} keys</small></div>)}<small className="muted">{p.llm?.label}</small></td></tr>
                </tbody></table>
              </section>
            </div>
            {(p.plants ?? []).length > 0 && <Fold title={<>{t("Simulated plant (D16)")} <Badge kind="SIMULATED">SIMULATED</Badge></>} count={p.plants.length}>
              <table><thead><tr><th>{t("Incident")}</th><th>{t("Model")}</th><th>{t("Live state")}</th><th>{t("Desired (Git)")}</th><th>{t("Reverts")}</th></tr></thead>
                <tbody>{p.plants.map((x: Rec) => <tr key={x.incident_id}><td><a href={`#incidents/${x.incident_id}`}><code>{x.incident_id}</code></a></td><td>{x.model}</td>
                  <td>{Object.entries(x.live ?? {}).map(([k, v]) => <div key={k}><small>{k.split(".").pop()}={String(v)}</small></div>)}</td>
                  <td>{Object.entries(x.desired ?? {}).map(([k, v]) => <div key={k}><small>{k.split(".").pop()}={String(v)}</small></div>)}</td><td>{x.reverts}</td></tr>)}</tbody></table>
            </Fold>}
            <Fold title={t("High availability")}>
              <p>{t("Two stateless API processes share one PostgreSQL event store behind an actively health-checked load balancer; a separate worker drains the transactional outbox. The serving instance is shown in the header (X-Instance-Id). Kill one API and the UI keeps working through the other.")}</p>
              <p className="muted"><small>{t("Readiness")}: {ready.error ? <Badge kind="DEGRADED">NOT READY</Badge> : t("ready")} {s((ready.error as ApiError | null)?.detail ?? "")} · {t("updated")} {ago(p.at)}</small></p>
            </Fold>
          </>)}
      </Pending>
    </>
  );
}

// ---- Learn -------------------------------------------------------------------------------------

const Ratio = ({ r }: { r?: Rec }) => <>{r?.value == null ? "—" : pct(r.value, 1)} <small className="muted">({r?.numerator ?? 0}/{r?.denominator ?? 0})</small></>;

export function Learn() {
  const { t } = useSession();
  return (
    <>
      <PageHead title={t("Learn & evidence")} sub={t("How often humans agree with the AI, and the recorded proof behind every claim.")} />
      <Fold title={t("How it works")} remember="intro">
        <ol className="start-here">
          <li><strong>{t("Run")}</strong> {t("a scenario from the Command center (try corrected/A first).")}</li>
          <li><strong>{t("Open")}</strong> {t("the incident when it is ready, or its war room in Chat.")}</li>
          <li><strong>{t("Follow the Next step card")}</strong>: {t("it says what to decide and which role decides; a locked button offers to switch role.")}</li>
        </ol>
        <ol className="flow" aria-label={t("Pipeline")}>{["Observe", "Correlate", "Attribute (LLM)", "Human confirm", "Plan + guards", "Approve", "Act", "Verify", "Close"].map((x) => <li key={x}>{t(x)}</li>)}</ol>
        <p className="muted small">{t("The worker replays telemetry, measures the user-visible SLO, correlates metrics, logs, traces and changes, asks a real LLM for a fenced attribution, and opens an incident that waits for a human. Every action passes the guard chain in code. In Chat, Cha answers questions and suggests next steps as cards; a human with the right role must click them.")}</p>
      </Fold>
      <Pending<Rec> path="/calibration" what={t("Calibration")} every={10000}>{(c) => (
        <section className="panel"><h2>{t("Calibration")} <small className="muted">· {c.label}</small></h2>
          <div className="kpis">
            <Kpi label={t("Attribution precision")} value={<Ratio r={c.attribution_precision} />} sub={t("top candidate confirmed by a human")} />
            <Kpi label={t("Correction rate")} value={<Ratio r={c.correction_rate} />} sub={t("human corrected the proposal")} />
            <Kpi label={t("Abstentions overturned")} value={<Ratio r={c.abstention_overturned} />} sub={t("declined, then a human confirmed a candidate")} />
            <Kpi label={t("Evidence-path validity")} value={<Ratio r={c.evidence_path_validity} />} sub={t("cited aliases that resolve to records")} />
            <Kpi label={t("Correction reuse")} value={<Ratio r={c.correction_reuse} />} sub={t("proposals citing an earlier lesson")} />
          </div>
          <p className="muted">{t("Proposals")}: {c.proposals} · {t("declines")}: {c.declines} · {t("awaiting review")}: {c.awaiting_review} · {t("by adapter")}: {Object.entries(c.by_adapter ?? {}).map(([k, v]) => `${k} ${v}`).join(", ")}</p>
          {(c.corrections ?? []).length > 0 && <details className="sub"><summary>{t("Lessons recorded (D17 key)")} <span className="count">{c.corrections.length}</span></summary><ul>{c.corrections.map((x: Rec) => <li key={x.correction_id}><code>{x.correction_id}</code> <a href={`#incidents/${x.incident_id}`}>{x.incident_id}</a> {s(x.key)} — {x.rationale}</li>)}</ul></details>}
        </section>)}
      </Pending>
      <section className="panel"><h2>{t("Evidence matrix")}</h2>
        <Pending<{ runs: Rec[]; directory: string }> path="/evidence-matrix" what={t("Evidence matrix")} every={false}>
          {(m) => (
            <div className="scroll tall"><table>
              <caption>{t("Manifests in")} {m.directory} ({t("a diagram or screenshot is not proof")})</caption>
              <thead><tr><th>{t("Run")}</th><th>{t("When")}</th><th>{t("Label")}</th><th>{t("Command")}</th><th>{t("Exit")}</th><th>{t("Result")}</th></tr></thead>
              <tbody>{m.runs.slice(0, 60).map((r, i) => (
                <tr key={i}><td><code>{s(r.run_id ?? r.command)}</code></td><td>{r.utc ? <Time iso={s(r.utc)} /> : r.at ? <Time iso={s(r.at)} /> : "—"}</td><td><Badge kind={String(r.label ?? "").startsWith("measured") ? "MEASURED" : String(r.label ?? "").includes("simulated") ? "SIMULATED" : "none"}>{s(r.label)}</Badge></td>
                  <td><code>{s(r.command)}</code> {r.dataset ? <small>{s(r.dataset)}</small> : null}</td><td>{s(r.exit_code ?? (r.ok === undefined ? "—" : r.ok ? 0 : 1))}</td>
                  <td><small>{s(r.summary ?? r.limitations ?? (r.rows ? `${r.rows.length} rows` : ""))}</small></td></tr>))}
                {m.runs.length === 0 && <tr><td colSpan={6}>{t("No evidence yet.")}</td></tr>}</tbody>
            </table></div>)}
        </Pending>
      </section>
    </>
  );
}
