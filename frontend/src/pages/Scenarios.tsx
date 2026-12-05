// Team-authored scenarios. Clone a scenario (its telemetry is kept) and rewrite its story, or upload a complete file.
// Validate -> preview -> save: the preview is the real pipeline's reading of the document (fixture readers, SLO
// evaluator, Correlate stage), from POST /scenarios with dry_run. Saved scenarios replay like any other (custom/<name>).
import { useEffect, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { getJson, INCIDENTS, postJson, type ApiError, type Rec } from "../api";
import { useSession } from "../session";
import { Act, ago, ApiState, Badge, Locked, PageHead, pct, times, useSend } from "../ui";

const GROUPS: [string, (d: string) => boolean][] = [
  ["Corrected (default)", (d) => d.startsWith("corrected/")],
  ["Advanced", (d) => /^advanced\/[I-Q]$/.test(d)],
  ["Variants", (d) => d.startsWith("advanced/variants/") || d.startsWith("variant/")],
  ["Legacy (labelled)", (d) => /^[A-H]$/.test(d)],
  ["Your scenarios", (d) => d.startsWith("custom/")],
];

export function Scenarios() {
  const { t, identity, can } = useSession();
  const qc = useQueryClient();
  const list = useQuery({ queryKey: ["/scenarios"], queryFn: () => getJson<{ scenarios: Rec[]; bases: string[] }>("/scenarios"), refetchInterval: false });
  const [mode, setMode] = useState<"clone" | "upload">("clone");
  const [base, setBase] = useState("corrected/A");
  const [slug, setSlug] = useState("");
  const [title, setTitle] = useState("");
  const [desc, setDesc] = useState("");
  const [changes, setChanges] = useState("");
  const [baseTitle, setBaseTitle] = useState("");
  const [upload, setUpload] = useState<{ name: string; doc: Rec } | null>(null);
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<Rec | null>(null);
  const [err, setErr] = useState<unknown>(null);

  // the base's editable story: its change records, pretty-printed for editing
  const tpl = useQuery({ queryKey: ["/scenarios/template", base], enabled: mode === "clone" && !!base,
    queryFn: () => getJson<Rec>(`/scenarios/template?dataset=${encodeURIComponent(base)}`), refetchInterval: false });
  useEffect(() => {
    const d = tpl.data?.data;
    if (!d) return;
    setChanges(JSON.stringify(d.changes ?? [], null, 2));
    setBaseTitle(String(d.title ?? ""));
    setResult(null);
  }, [tpl.data]);

  let parsed: Rec[] | null = null, parseErr = "";
  if (mode === "clone") {
    try { const v = JSON.parse(changes || "[]"); if (!Array.isArray(v)) throw new Error("must be a JSON array"); parsed = v; }
    catch (e) { parseErr = (e as Error).message; }
  }
  const ready = slug.trim().length >= 2 && title.trim().length >= 2 && (mode === "upload" ? !!upload : !!parsed);
  const submit = async (dry: boolean) => {
    setBusy(true); setErr(null);
    const payload = { slug: slug.trim().toLowerCase(), title: title.trim(), description: desc.trim() || null, dry_run: dry,
      ...(mode === "upload" ? { doc: upload?.doc } : { base, changes: parsed }) };
    try {
      const r = await postJson<Rec>("/scenarios", payload, identity);
      setResult(r.data);
      if (!dry) { qc.invalidateQueries({ queryKey: ["/scenarios"] }); qc.invalidateQueries({ queryKey: ["/datasets"] }); }
    } catch (e) { setErr(e); setResult(null); }
    setBusy(false);
  };
  const onFile = async (f: File | undefined) => {
    setErr(null); setUpload(null); setResult(null);
    if (!f) return;
    try { const doc = JSON.parse(await f.text()); setUpload({ name: f.name, doc });
      if (!title && doc.title) setTitle(`${doc.title}`); }
    catch { setErr({ status: 0, error: "VALIDATION_ERROR", message: `${f.name} is not valid JSON`, detail: "" } as ApiError); }
  };
  const bases = list.data?.data.bases ?? [];
  const exampleTitle = baseTitle ? `${baseTitle}, but changed by hand` : "Ledger pool shrunk by a hand edit";

  return (
    <>
      <PageHead title={t("Scenarios")} sub={t("Write your own incident on real telemetry, see what the pipeline makes of it, then replay it.")} />
      <div className="split">
        <section className="panel scen-form">
          <div className="seg" role="group" aria-label={t("How to start")}>
            <button aria-pressed={mode === "clone"} onClick={() => { setMode("clone"); setResult(null); }}>{t("Clone a scenario")}</button>
            <button aria-pressed={mode === "upload"} onClick={() => { setMode("upload"); setResult(null); }}>{t("Upload a file")}</button>
          </div>
          <div className="form-grid">
            <label>{t("Name")}<input value={slug} onChange={(e) => setSlug(e.target.value)} placeholder="e.g. ledger-pool-shrink" /></label>
            <label>{t("Title")}<input value={title} onChange={(e) => setTitle(e.target.value)} placeholder={`e.g. ${exampleTitle}`} /></label>
          </div>
          <label className="rationale"><span>{t("Description (optional)")}</span>
            <textarea rows={2} value={desc} onChange={(e) => setDesc(e.target.value)}
              placeholder="e.g. Someone lowered maxConnections on ledger-service outside review, during peak traffic." /></label>
          {mode === "clone" ? <>
            <label className="rationale"><span>{t("Base scenario (its telemetry is kept)")}</span>
              <select value={base} onChange={(e) => setBase(e.target.value)}>
                {GROUPS.map(([g, f]) => { const ds = bases.filter(f); return ds.length ? <optgroup key={g} label={t(g)}>{ds.map((d) => <option key={d} value={d}>{d}</option>)}</optgroup> : null; })}
              </select></label>
            <label className="rationale"><span>{t("Change records")} <small className="muted">· {tpl.data?.data.kind === "part2" ? "change_events" : "config_revisions"} · {t("edit the suspect change: field, previous → current, author, time, message")}</small></span>
              <textarea className="code" rows={14} value={changes} onChange={(e) => { setChanges(e.target.value); setResult(null); }} spellCheck={false} /></label>
            {parseErr && <p className="err small">JSON: {parseErr}</p>}
            <ApiState error={tpl.error} what={t("Base scenario")} />
          </> : <>
            <label className="rationale"><span>{t("Scenario file (Part I compact or Part II counters JSON)")}</span>
              <input type="file" accept=".json,application/json" onChange={(e) => onFile(e.target.files?.[0])} /></label>
            {upload && <p className="small">{upload.name} · <Badge kind="none">{upload.doc.request_observations ? "Part I" : upload.doc.counters ? "Part II" : t("unknown format")}</Badge></p>}
          </>}
          <p className="muted small">{t("Tip: press Tab in an empty field to use its example.")}</p>
          <div className="actions">
            <Act cap="replay" disabled={!ready || busy} onClick={() => submit(true)}>{busy ? t("Checking…") : t("Validate & preview")}</Act>
            <Act cap="replay" primary disabled={!ready || busy} onClick={() => submit(false)}>{t("Save scenario")}</Act>
            <Locked cap="replay" />
          </div>
          <ApiState error={err} what={t("Scenario")} />
        </section>
        <div>
          {result ? <Preview r={result} /> : <section className="panel muted scen-empty">{t("The preview shows what the pipeline reads from your scenario before anything is saved: severity, burn, and the candidate causes it would put in front of the model.")}</section>}
          <section className="panel">
            <div className="panel-head"><h2>{t("Your scenarios")}</h2><span className="count">{list.data?.data.scenarios.length ?? 0}</span></div>
            <ApiState error={list.error} what={t("Scenarios")} />
            <ul className="scen-list">{(list.data?.data.scenarios ?? []).map((s) => <ScenarioRow key={s.name} s={s} canAct={can("replay")} />)}</ul>
            {list.data && list.data.data.scenarios.length === 0 && <p className="muted small">{t("None yet. Clone one on the left.")}</p>}
          </section>
        </div>
      </div>
    </>
  );
}

function Preview({ r }: { r: Rec }) {
  const { t } = useSession();
  const p = r.preview ?? {};
  const run = useSend("/runs", ["/runs", INCIDENTS]);
  const started = (run.data?.data as Rec | undefined)?.run_id;
  return (
    <section className={`panel ${r.saved ? "ok-panel" : ""}`}>
      <div className="panel-head"><h2>{r.saved ? `✔ ${t("Saved")} ${r.name}` : t("Preview (not saved)")}</h2><Badge kind="none">{p.kind === "part2" ? "Part II" : "Part I"}</Badge></div>
      <dl className="kv">
        <dt>{t("Severity")}</dt><dd>{p.severity?.level ? <Badge kind={p.severity.level}>{p.severity.level}</Badge> : "—"} <small className="muted">{p.severity?.reason}</small></dd>
        {p.slo?.requests != null && <><dt>{t("Error rate / burn")}</dt><dd>{pct(p.slo.error_rate)} · {times(p.slo.burn)} <small className="muted">({p.slo.requests} {t("requests")}, {p.slo.reading})</small></dd></>}
        <dt>{t("Signals")}</dt><dd className="small">{p.counts?.metrics} {t("metrics")} · {p.counts?.logs} {t("logs")} · {p.counts?.spans} {t("spans")} · {p.counts?.changes} {t("changes")}</dd>
        <dt>{t("Triggers")}</dt><dd>{p.triggers ?? 0} {t("for the incident pipeline")}</dd>
      </dl>
      <h3>{t("Candidate causes the model will see")}</h3>
      <ul className="ruled">{(p.candidates ?? []).map((c: Rec, i: number) => <li key={i}><Badge kind={c.fit ?? "none"}>{c.fit ?? "?"}</Badge> <strong>{c.target ?? t("unknown target")}</strong> <code>{c.change_ref}</code> {c.mechanism && <small className="muted">{c.mechanism}</small>}</li>)}
        {(p.candidates ?? []).length === 0 && <li className="muted">{t("No candidate change: the agent would have to decline or escalate.")}</li>}</ul>
      {r.saved && <div className="actions">
        <Act cap="replay" primary disabled={run.isPending || !!started} onClick={() => run.mutate({ body: { source: "fixture", dataset: r.name } })}>▶ {t("Replay it now")}</Act>
        {started && <span className="small">{t("Run")} <code>{started}</code> {t("started")} · <a href="#home">{t("watch it on the Command center")}</a></span>}
        <ApiState error={run.error} what={t("Start run")} />
      </div>}
    </section>
  );
}

function ScenarioRow({ s, canAct }: { s: Rec; canAct: boolean }) {
  const { t } = useSession();
  const [arm, setArm] = useState(false);
  const del = useSend(`/scenarios/${s.name}`, ["/scenarios", "/datasets"], "DELETE");
  const run = useSend("/runs", ["/runs", INCIDENTS]);
  const started = (run.data?.data as Rec | undefined)?.run_id;
  return (
    <li>
      <div className="scen-main">
        <strong>{s.title || s.name}</strong> <Badge kind="none">{s.kind === "part2" ? "Part II" : s.kind === "part1" ? "Part I" : s.kind}</Badge>
        <div className="muted small"><code>{s.name}</code>{s.base && <> · {t("from")} {s.base}</>}{s.created_by && <> · {s.created_by}</>}{s.created_at && <> · {ago(s.created_at)}</>}</div>
        {s.description && <div className="small">{s.description}</div>}
        {started && <div className="small">{t("Run")} <code>{started}</code> {t("started")} · <a href="#home">{t("Command center")}</a></div>}
      </div>
      {canAct && <div className="scen-acts">
        <button className="small primary" disabled={run.isPending || s.kind === "invalid"} onClick={() => run.mutate({ body: { source: "fixture", dataset: s.name } })}>▶ {t("Run")}</button>
        {!arm ? <button className="small" onClick={() => setArm(true)}>{t("Delete")}</button>
          : <><button className="small danger" onClick={() => del.mutate({ body: undefined })}>{t("Delete")}</button><button className="small" onClick={() => setArm(false)}>{t("Cancel")}</button></>}
      </div>}
    </li>
  );
}
