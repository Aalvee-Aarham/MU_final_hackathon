// Agent, Replay lab, SLO config, Platform health, Learn (plan.md §13). Real endpoints only.
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { getJson, patchJson, postJson, type ApiError, type Datasets, type SloPreview } from "../api";
import { useSession } from "../session";
import { Act, ApiState, Badge, Locked, num, Pending, pct, Time, times } from "../ui";

type Rec = Record<string, unknown>;
const s = (x: unknown) => (x == null ? "unknown" : typeof x === "object" ? JSON.stringify(x) : String(x));

// ---- Agent -------------------------------------------------------------------------------------

export function Agent({ incident }: { incident: string | null }) {
  const { t } = useSession();
  const [step, setStep] = useState(0);
  if (!incident) return <section className="panel"><h2>{t("Agent")}</h2><p className="muted">{t("Open an incident from the inbox to see its agent trajectory.")}</p></section>;
  return (
    <>
      <Pending<{ steps?: Rec[]; autonomy?: Rec; budgets?: Rec }> path={`/incidents/${encodeURIComponent(incident)}/trajectory`} what="Agent trajectory">
        {(tr) => {
          const steps = tr.steps ?? [];
          const cur = steps[Math.min(step, steps.length - 1)];
          return (
            <section className="panel">
              <h2>{t("Trajectory scrubber")}</h2>
              <p>Autonomy: {s(tr.autonomy)} · budgets remaining: {s(tr.budgets)}</p>
              <input type="range" min={0} max={Math.max(0, steps.length - 1)} value={step} onChange={(e) => setStep(Number(e.target.value))} aria-label="Step" />
              {cur ? <dl><dt>Step</dt><dd>{step + 1} / {steps.length} · role {s(cur.role)}</dd><dt>Tool</dt><dd><code>{s(cur.tool)}</code></dd>
                <dt>Guard result</dt><dd>{s(cur.guard)}</dd><dt>Tokens / duration</dt><dd>{s(cur.tokens)} / {s(cur.duration_ms)} ms</dd>
                <dt>Output</dt><dd><pre>{s(cur.output)}</pre></dd></dl> : <p>No steps.</p>}
            </section>);
        }}
      </Pending>
      <section className="panel"><h2>{t("Decision Diff (llm vs rules vs fault)")}</h2>
        <Pending<Rec> path={`/incidents/${encodeURIComponent(incident)}/decision-diff`} what="Decision Diff">{(d) => <pre>{s(d)}</pre>}</Pending>
      </section>
    </>
  );
}

// ---- Replay lab --------------------------------------------------------------------------------

export function Replay({ fixtures, setFixtures, dataset, setDataset }: {
  fixtures: string; setFixtures: (f: string) => void; dataset: string; setDataset: (d: string) => void }) {
  const { t, identity } = useSession();
  const ds = useQuery({ queryKey: ["/datasets", fixtures], queryFn: () => getJson<Datasets>(`/datasets?fixtures=${fixtures}`), refetchInterval: false });
  const [seed, setSeed] = useState(7);
  const run = useMutation({ mutationFn: () => postJson<{ run_id: string }>("/runs", {
    source: "fixture", dataset, reading: dataset.startsWith("corrected/") ? "corrected" : dataset.startsWith("advanced/") ? "advanced" : "legacy",
    fixtures, seed: fixtures === "official" ? undefined : Number(fixtures.slice(4)) }, identity) });
  return (
    <section className="panel">
      <h2>{t("Replay lab")}</h2>
      <ApiState error={ds.error} what="Datasets" />
      <p><label>Fixture set <select value={fixtures} onChange={(e) => setFixtures(e.target.value)}>
        {(ds.data?.data.fixture_sets ?? ["official"]).map((f) => <option key={f}>{f}</option>)}</select></label>{" "}
        <label>Dataset <select value={dataset} onChange={(e) => setDataset(e.target.value)}>
          {(ds.data?.data.datasets ?? [dataset]).map((d) => <option key={d}>{d}</option>)}</select></label></p>
      <p><Act cap="replay" primary onClick={() => run.mutate()} disabled={run.isPending}>{t("Start replay (new run; old incidents kept)")}</Act></p>
      <Locked cap="replay" />
      {run.data && <p>Run started: <code>{run.data.data.run_id}</code></p>}
      <ApiState error={run.error} what="Replay runs" />
      <h3>Re-seed</h3>
      <p>Generates a fresh fixture set with renamed IDs, so nothing can depend on the published files. Run on the API host:</p>
      <p><label>Seed <input type="number" value={seed} onChange={(e) => setSeed(Number(e.target.value))} /></label></p>
      <pre>uv run python ../scripts/reseed.py --seed {seed}</pre>
      <p>Then pick <code>seed{seed}</code> in "Fixture set" above (the list refreshes from <code>/datasets</code>).</p>
    </section>
  );
}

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
    <section className="panel">
      <h2>{t("SLO config (validate → preview → save)")}</h2>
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
      <h3>{t("Version history")}</h3>
      <Pending<{ versions: { version: number; created_by: string; created_at: string; rationale: string; changes: { path: string; before: unknown; after: unknown }[] }[] }>
        path="/slo/versions" what="Config history">
        {(h) => (
          <table><thead><tr><th>Version</th><th>By</th><th>When</th><th>Changes</th><th>Rationale</th></tr></thead>
            <tbody>{h.versions.map((v) => (
              <tr key={v.version}><td>{v.version}</td><td>{v.created_by}</td><td><Time iso={v.created_at} /></td>
                <td>{v.changes.map((c) => <div key={c.path}><code>{c.path}</code>: {String(c.before)} → {String(c.after)}</div>)}</td><td>{v.rationale}</td></tr>))}
              {h.versions.length === 0 && <tr><td colSpan={5}>No stored versions; the file baseline is in effect.</td></tr>}</tbody></table>)}
      </Pending>
      <details><summary>Exported rules (OpenSLO / Prometheus)</summary>
        <Pending<string> path="/export/rules?kind=openslo" what="OpenSLO export">{(t) => <pre className="scroll">{t}</pre>}</Pending>
        <Pending<string> path="/export/rules?kind=prometheus" what="Prometheus rules">{(t) => <pre className="scroll">{t}</pre>}</Pending>
      </details>
    </section>
  );
}

// ---- Platform health ---------------------------------------------------------------------------

export function Platform() {
  const { t } = useSession();
  const ready = useQuery({ queryKey: ["/readyz"], queryFn: () => getJson<Rec>("/readyz"), retry: false });
  return (
    <>
      <section className="panel"><h2>{t("This API instance")}</h2>
        <p>Readiness: {ready.data ? "ready" : ready.error ? <Badge kind="DEGRADED">NOT READY</Badge> : "…"} <small>{s((ready.error as ApiError | null)?.detail ?? "")}</small></p>
      </section>
      <section className="panel"><h2>{t("Platform status")}</h2>
        <Pending<Rec> path="/platform/status" what="Platform status (instances, worker, queue, Collector, LLM breaker, alerts, own SLO)">
          {(p) => <pre>{s(p)}</pre>}
        </Pending>
      </section>
    </>
  );
}

// ---- Learn -------------------------------------------------------------------------------------

export function Learn() {
  const { t } = useSession();
  return (
    <>
      <section className="panel"><h2>{t("Calibration")} <small className="muted">({t("local evaluation, not official")})</small></h2>
        <Pending<Rec> path="/calibration" what="Calibration">{(c) => <pre>{s(c)}</pre>}</Pending></section>
      <section className="panel"><h2>{t("Evidence matrix")}</h2>
        <Pending<{ runs: Rec[]; directory: string }> path="/evidence-matrix" what="Evidence matrix">
          {(m) => (
            <div className="scroll"><table>
              <caption>Manifests in {m.directory} (a diagram or screenshot is not proof)</caption>
              <thead><tr><th>Run</th><th>When</th><th>Label</th><th>Command</th><th>Exit</th><th>Code SHA</th><th>Limitations</th></tr></thead>
              <tbody>{m.runs.map((r) => (
                <tr key={s(r.run_id)}><td>{s(r.run_id)}</td><td>{r.utc ? <Time iso={s(r.utc)} /> : "?"}</td><td><Badge>{s(r.label)}</Badge></td>
                  <td><code>{s(r.command)}</code></td><td>{s(r.exit_code)}</td><td><code>{s(r.code_sha).slice(0, 10)}</code></td><td>{s(r.limitations)}</td></tr>))}
                {m.runs.length === 0 && <tr><td colSpan={7}>No evidence yet. Run: uv run python ../scripts/evidence.py</td></tr>}</tbody>
            </table></div>)}
        </Pending>
      </section>
    </>
  );
}
