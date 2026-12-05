// Incident inbox + detail (plan.md §13). The incident document is the event-sourced fold served by GET /incidents/{id};
// evidence, the AI proposal and the agent trajectory are events in the same stream. The "Next step" card shows the one
// human decision the lifecycle is waiting for, shaped by the demo role; the API re-checks every control.
import { useEffect, useState, type ReactNode } from "react";
import { useQuery } from "@tanstack/react-query";
import { getJson, postJson, type Ev, type InboxItem, type Incident, type Rec } from "../api";
import { useSession, type Cap, type Role } from "../session";
import { Act, ago, ApiState, Badge, Fold, Locked, PageHead, Pending, short, Tabs, Time, useSend } from "../ui";

const s = (x: unknown) => (x == null ? "—" : typeof x === "object" ? JSON.stringify(x) : String(x));
const last = (h: Ev[], type: string): Rec | null => [...h].reverse().find((e) => e.type === type)?.payload ?? null;

/** Who the lifecycle is waiting on (display only). */
export function nextActor(status: string, approver?: string | null): Role[] {
  switch (status) {
    case "DETECTED": case "ATTRIBUTING": case "NEEDS_REVIEW": return ["sre", "platform", "owner"];
    case "ATTRIBUTED": case "PLANNING": case "ESCALATED": return ["sre", "platform"];
    case "AWAITING_APPROVAL": return approver === "platform" ? ["platform"] : ["sre", "platform"];
    case "EXECUTING": return ["platform"];
    case "VERIFYING": return ["sre"];
    default: return [];
  }
}

// ---- inbox ---------------------------------------------------------------------------------------------------------

export function Inbox({ open, filter, compact, empty }: { open: (id: string) => void; filter?: (r: InboxItem) => boolean; compact?: boolean; empty?: string }) {
  const { t } = useSession();
  const [status, setStatus] = useState("");
  const [newestFirst, setNewestFirst] = useState(true);
  const when = (r: InboxItem) => (r.opened_at ? Date.parse(r.opened_at) : -Infinity); // unknown opening time sorts last
  return (
    <Pending<{ items: InboxItem[] }> path="/incidents?limit=500" what={t("Incident inbox")} every={3000}>
      {(d) => {
        let rows = filter ? d.items.filter(filter) : d.items;
        if (status) rows = rows.filter((r) => r.status === status);
        rows = [...rows].sort((a, b) => (newestFirst ? when(b) - when(a) : when(a) - when(b)) || 0);
        const statuses = [...new Set(d.items.map((r) => r.status))].sort();
        return (
          <>
            {!compact && <PageHead title={t("Incidents")} sub={t("Every incident the pipeline opened. Click a row to work it.")} />}
            {!compact && <div className="chips" role="group" aria-label={t("Status")}>
              <button aria-pressed={!status} onClick={() => setStatus("")}>{t("all")} <span className="count">{d.items.length}</span></button>
              {statuses.map((x) => <button key={x} aria-pressed={status === x} onClick={() => setStatus(x)}>{x} <span className="count">{d.items.filter((r) => r.status === x).length}</span></button>)}</div>}
            <div className={compact ? "scroll" : "scroll panel flush"}><table className="rows">
              <thead><tr><th>{t("Incident")}</th><th>{t("Severity")}</th><th>{t("Status")}</th><th>{t("Cause")}</th>
                {!compact && <th>{t("Service")}</th>}{!compact && <th>{t("Waiting on")}</th>}
                <th aria-sort={newestFirst ? "descending" : "ascending"}><button type="button" className="th-sort" onClick={() => setNewestFirst(!newestFirst)}
                  title={t(newestFirst ? "Newest first: click for oldest first" : "Oldest first: click for newest first")}>{t("Opened")} {newestFirst ? "↓" : "↑"}</button></th></tr></thead>
              <tbody>{rows.map((r) => (
                <tr key={r.incident_id} className="click" onClick={() => open(r.incident_id)}>
                  <td><a href={`#incidents/${r.incident_id}`} onClick={(e) => e.stopPropagation()}><code>{r.incident_id}</code></a></td>
                  <td><Badge kind={s(r.severity)}>{s(r.severity)}</Badge></td>
                  <td><Badge kind={r.status}>{r.status}</Badge></td>
                  <td className="cause-cell">{r.cause ? <><span className="ellip" title={r.cause.target}>{r.cause.target}</span>
                    {!compact && <Badge kind={r.cause.certainty.split(" ")[0]}>{r.cause.certainty}</Badge>}</> : <span className="muted">—</span>}</td>
                  {!compact && <td>{r.service}</td>}
                  {!compact && <td>{nextActor(r.status, r.approval_owner).join(" / ") || "—"}</td>}
                  <td className="muted">{ago(r.opened_at)}</td>
                </tr>))}
                {rows.length === 0 && <tr><td colSpan={7} className="muted">{empty ?? t("No incidents yet. Run a scenario from the Command center.")}</td></tr>}</tbody>
            </table></div>
          </>);
      }}
    </Pending>
  );
}

// ---- detail --------------------------------------------------------------------------------------------------------

const LIFE = ["DETECTED", "ATTRIBUTING", "ATTRIBUTED", "PLANNING", "AWAITING_APPROVAL", "EXECUTING", "VERIFYING", "RESOLVED"];
const LIFE_LABEL: Record<string, string> = { DETECTED: "Detected", ATTRIBUTING: "AI attribution", ATTRIBUTED: "Cause confirmed",
  PLANNING: "Planned", AWAITING_APPROVAL: "Approval", EXECUTING: "Executing", VERIFYING: "Verifying", RESOLVED: "Closed" };
type Tab = "cause" | "plan" | "exec" | "ai" | "timeline" | "pir";

export function IncidentDetail({ id, initialTab }: { id: string; initialTab?: string }) {
  const { t } = useSession();
  const [tab, setTabState] = useState<Tab>((["cause", "plan", "exec", "ai", "timeline", "pir"].includes(initialTab ?? "") ? initialTab : "cause") as Tab);
  const setTab = (k: Tab) => { setTabState(k); history.replaceState(null, "", `#incidents/${id}/${k}`); };
  const path = `/incidents/${encodeURIComponent(id)}`;
  const q = useQuery({ queryKey: [path], queryFn: () => getJson<Incident>(path), refetchInterval: 2000 });
  if (q.error) return <ApiState error={q.error} what={`${t("Incident")} ${id}`} />;
  if (!q.data) return <p className="muted">{t("Loading")}…</p>;
  const inc = q.data.data;
  const h = inc.history;
  const ev = last(h, "evidence_collected");
  const detail = last(h, "attribution_detail");
  const at = LIFE.indexOf(inc.status);
  const off = inc.status === "NEEDS_REVIEW" || inc.status === "ESCALATED";
  return (
    <>
      <a className="back" href="#incidents">← {t("Incidents")}</a>
      <section className="panel inc-head">
        <div className="inc-title">
          <h1><code>{inc.incident_id}</code></h1>
          <Badge kind={s(inc.severity)}>{s(inc.severity)}</Badge><Badge kind={inc.status}>{inc.status}</Badge>
          {detail?.proposal?.ai ? <Badge kind="AI">AI · {s(detail.proposal.adapter)}</Badge> : detail ? <Badge kind="RULES">{t("rules fallback (not AI)")}</Badge> : null}
          {inc.autonomy && <Badge kind="none">{t("autonomy")} {inc.autonomy}</Badge>}
          {!inc.agent_enabled && <Badge kind="held">{t("human takeover")}</Badge>}
        </div>
        <div className="meta">
          <span>{t("Service")} <strong>{inc.service}</strong></span>
          {ev?.onset && <span>{t("Onset")} <Time iso={ev.onset} /></span>}
          <details className="meta-more"><summary>{t("More details")}</summary>
            <span className="meta">
              {ev?.dataset && <span>{t("Dataset")} <code>{ev.dataset}</code></span>}
              <span>{t("Decision time")} {inc.decision_time ? <Time iso={inc.decision_time} /> : "—"}</span>
              {inc.window && <span>{t("Window")} <Time iso={inc.window.start} /> → <Time iso={inc.window.end} /></span>}
            </span></details>
        </div>
        <ol className="stepper" aria-label={t("Lifecycle")}>
          {LIFE.map((st, i) => <li key={st} className={off ? (i < Math.max(at, 2) ? "done" : "") : i < at ? "done" : i === at ? "now" : ""}
            aria-current={i === at ? "step" : undefined}>{t(LIFE_LABEL[st])}</li>)}
          {off && <li className="now off" aria-current="step">{t(inc.status === "ESCALATED" ? "Escalated" : "Needs human review")}</li>}
        </ol>
      </section>
      {/* keyed on the lifecycle position: each new step starts with an empty rationale and no stale "sent" note */}
      <NextStep key={`${inc.status}|${inc.plan?.digest ?? ""}|${(inc.approvals ?? []).length}|${(Object.values(inc.sagas ?? {}) as Rec[]).map((x) => x.status).join()}`} inc={inc} />
      <Tabs<Tab> active={tab} set={setTab} tabs={[["cause", t("Cause & evidence")], ["plan", t("Plan & guards")], ["exec", t("Execution & verification")],
        ["ai", t("AI trajectory")], ["timeline", `${t("Timeline")} (${h.length})`], ["pir", t("Review (PIR)")]]} />
      {tab === "cause" && <CauseTab inc={inc} />}
      {tab === "plan" && <PlanTab inc={inc} />}
      {tab === "exec" && <ExecTab inc={inc} />}
      {tab === "ai" && <AiTab inc={inc} />}
      {tab === "timeline" && <TimelineTab h={h} />}
      {tab === "pir" && <PirTab id={id} />}
    </>
  );
}

// ---- next step -----------------------------------------------------------------------------------------------------

function Rationale({ value, set, placeholder }: { value: string; set: (v: string) => void; placeholder?: string }) {
  const { t } = useSession();
  return <label className="rationale"><span>{t("Rationale (required)")}{!value.trim() && <em className="hint"> · {t("type a short reason to unlock the buttons")}</em>}</span>
    <input value={value} placeholder={placeholder} onChange={(e) => set(e.target.value)} /></label>;
}

function Step({ title, who, children }: { title: string; who: string; children: ReactNode }) {
  const { t } = useSession();
  return (
    <section className="panel next" aria-label={t("Next step")}>
      <div className="eyebrow">{t("Next step")} · {t("waiting on")} {who}</div>
      <h2>{title}</h2>
      {children}
    </section>
  );
}

const approveCap = (inc: Incident): Cap => (inc.approval_request?.approver_role === "platform" ? "approve_mesh" : "approve_other");

function NextStep({ inc }: { inc: Incident }) {
  const { t } = useSession();
  const id = inc.incident_id;
  const base = `/incidents/${encodeURIComponent(id)}`;
  const inv = [base, "/incidents?limit=500"];
  const [why, setWhy] = useState("");
  const [rung, setRung] = useState("");
  const att = useSend(`${base}/attribution`, inv);
  const plan = useSend(`${base}/plans`, inv);
  const appr = useSend(`${base}/approvals`, inv);
  const act = useSend(`${base}/actions`, inv);
  const close = useSend(`${base}/closure`, inv);
  const verb = (v: string) => useSend(`${base}/${v}`, inv); // eslint-disable-line react-hooks/rules-of-hooks
  const resume = verb("resume"), escalate = verb("escalate"), reopen = verb("reopen");
  const back = useSend(`${base}/verification`, inv);
  const proposal = (inc.attribution?.proposals ?? []).at(-1);
  const cands: Rec[] = proposal?.candidates ?? [];
  const [pick, setPick] = useState(0);
  const p = inc.plan;
  const action = p?.actions?.[0];
  const key = p ? `ui-${String(p.digest).slice(0, 10)}-${action?.rung}` : "";
  const approved = p && (inc.approvals ?? []).some((a: Rec) => a.plan_digest === p.digest);
  const saga = action ? inc.sagas?.[action.action_id] : null;
  const all = [att, plan, appr, act, close, resume, escalate, reopen, back];
  const errs = [...all.map((m, i) => <ApiState key={i} error={m.error} what={t("Request")} />),
    all.some((m) => m.isPending) ? <p key="busy" role="status" className="sent">⟳ {t("Sending…")}</p>
      : all.some((m) => m.isSuccess) && <p key="sent" role="status" className="sent">✔ {t("Accepted by the server. This card moves to the next step by itself in a moment.")}</p>];

  switch (inc.status) {
    case "DETECTED":
      return <Step title={t("The worker is correlating evidence and asking the model…")} who={t("worker")}><p className="muted">{t("This page refreshes by itself.")}</p></Step>;
    case "ATTRIBUTING": case "NEEDS_REVIEW":
      return (
        <Step title={inc.status === "NEEDS_REVIEW" ? t("The agent declined to name a cause: review the evidence") : t("Review the AI's proposed cause")} who="SRE / platform / owner">
          {inc.attribution?.declined && <p className="question"><strong>{t("Agent's question")}:</strong> {s(inc.attribution.declined.reason)}</p>}
          {cands.length > 0 ? <>
            <div className="pick-list">{cands.map((c, i) => (
              <label key={i} className={`pick ${pick === i ? "on" : ""}`}>
                <input type="radio" name="cand" checked={pick === i} onChange={() => setPick(i)} />
                <span><code>{c.candidate_id}</code> <strong>{c.target_label}</strong> · <code>{short(c.change_ref, 24)}</code> <Badge kind={s(c.fit)}>{s(c.fit)}</Badge> <small>{s(c.mechanism)}</small><br />
                  {(c.fields ?? []).map((f: Rec, j: number) => <small key={j} className="diffline"><code>{String(f.path).split(".").slice(-2).join(".")}</code> {s(f.before)} → <b>{s(f.after)}</b>{" "}</small>)}
                  <small className="muted">{c.author ?? "unknown"} · {c.timing ?? ""}</small></span>
              </label>))}</div>
            <div className="actions">
              <Rationale value={why} set={setWhy} placeholder={t("e.g. UO at source matches both field cuts")} />
              <Act cap="attribution" primary disabled={!why.trim() || att.isPending} onClick={() => att.mutate({ body: { decision: "confirm", candidate_id: cands[pick].candidate_id, rationale: why } })}>✔ {t("Confirm cause")}</Act>
              <Act cap="attribution" disabled={!why.trim() || att.isPending} onClick={() => att.mutate({ body: { decision: "correct", candidate: cands[pick], rationale: why } })}>{t("Correct to this (recorded as a lesson)")}</Act>
              {inc.status === "ATTRIBUTING" && <Act cap="attribution" disabled={!why.trim() || att.isPending} onClick={() => att.mutate({ body: { decision: "decline", rationale: why } })}>{t("Decline")}</Act>}
              {inc.status === "NEEDS_REVIEW" && <Act cap="plan" disabled={!why.trim()} onClick={() => escalate.mutate({ body: { reason: why } })}>{t("Escalate")}</Act>}
              <Locked cap="attribution" />
            </div></> : <div className="actions">
              <Rationale value={why} set={setWhy} />
              <Act cap="plan" disabled={!why.trim()} onClick={() => escalate.mutate({ body: { reason: why } })}>{t("Escalate with the evidence bundle")}</Act>
            </div>}
          <CorrectCause inc={inc} why={why} setWhy={setWhy} send={att} open={cands.length === 0} />
          {errs}
        </Step>);
    case "ATTRIBUTED":
      return (
        <Step title={t("Propose a recovery plan from the confirmed cause")} who="SRE / platform">
          <p className="muted">{t("The ladder picks the least invasive rung valid for the mechanism and runs all 8 guards. Nothing executes yet.")}</p>
          <div className="actions">
            <label>{t("Rung")} <select value={rung} onChange={(e) => setRung(e.target.value)}><option value="">{t("auto (least invasive)")}</option>
              {["retry_with_backoff", "refresh", "circuit_break", "fall_back", "roll_back", "open_revert_pr", "quarantine", "escalate"].map((r) => <option key={r}>{r}</option>)}</select></label>
            <Act cap="plan" primary disabled={plan.isPending} onClick={() => plan.mutate({ body: rung ? { rung } : {} })}>{t("Propose plan")}</Act>
            <Locked cap="plan" />
          </div>{errs}
        </Step>);
    case "PLANNING": case "AWAITING_APPROVAL": {
      if (!p) return null;
      if (inc.status === "PLANNING" && action && inc.executions?.[action.action_id]) {
        // This plan already ran and verification sent the incident back: a new plan is needed, never a replay.
        const failed = last(inc.history, "verification_failed");
        const why0: Rec = failed?.verification?.evidence?.[0] ?? {};
        const gitHolds = /Git desired state/i.test(String(why0.cause_removed?.reason ?? ""));
        const pick = rung || (gitHolds ? "open_revert_pr" : "");
        return (
          <Step title={t("Recovery was not verified: propose a new plan")} who="SRE / platform">
            <p className="question"><strong>{t("Why")}:</strong> {s(failed?.reason ?? "verification did not pass")}
              {why0.cause_removed?.reason && <> · {t("cause")}: {s(why0.cause_removed.reason)}</>}
              {why0.symptom_resolved?.reason && <> · {t("symptom")}: {s(why0.symptom_resolved.reason)}</>}</p>
            {gitHolds && <p className="muted">{t("A GitOps controller owns this object, so an out-of-band fix will not stick. The Git revert PR changes the desired state itself.")}</p>}
            <div className="actions">
              <label>{t("Rung")} <select value={pick} onChange={(e) => setRung(e.target.value)}><option value="">{t("auto (least invasive)")}</option>
                {["retry_with_backoff", "refresh", "circuit_break", "fall_back", "roll_back", "open_revert_pr", "quarantine", "escalate"].map((r) => <option key={r}>{r}</option>)}</select></label>
              <Act cap="plan" primary disabled={plan.isPending} onClick={() => plan.mutate({ body: pick ? { rung: pick } : {} })}>{t("Propose new plan")}</Act>
              <Locked cap="plan" />
            </div>{errs}
          </Step>);
      }
      const offers: string[] = [...new Set<string>((p.guard_results ?? []).flatMap((a: Rec) => a.results.map((r: Rec) => r.offer).filter(Boolean)))];
      const req = inc.approval_request;
      const stale = inc.status === "PLANNING" && !req && p.combined === "AWAITING_APPROVAL"; // approval expired, then planning resumed
      return (
        <Step title={p.combined === "REFUSED" ? t("The guard chain refused this plan") : req && !approved ? t("Approve the exact plan digest") : t("Execute the approved action")}
          who={req && !approved ? s(req.approver_role) : "SRE / platform"}>
          <PlanSummary p={p} />
          {p.combined === "REFUSED" && <>
            <p>{(p.guard_results?.[0]?.results ?? []).filter((r: Rec) => r.outcome === "REFUSE").map((r: Rec) => <span key={r.guard} className="refuse"><strong>{r.guard}</strong>: {r.reason}</span>)}</p>
            <div className="actions">{offers.map((o) => <Act key={o} cap="plan" primary onClick={() => plan.mutate({ body: { rung: o } })}>{t("Plan the offered rung")}: {o}</Act>)}
              {offers.length === 0 && <><Rationale value={why} set={setWhy} /><Act cap="plan" disabled={!why.trim()} onClick={() => escalate.mutate({ body: { reason: why } })}>{t("Escalate")}</Act></>}</div></>}
          {req && !approved && <>
            <p><Badge kind="NEEDS_APPROVAL">{t("needs")} {s(req.approver_role)}</Badge> {(req.reasons ?? []).join(" · ")} <small className="muted">{t("expires")} <Time iso={req.expires_at} /></small></p>
            <div className="actions">
              <Rationale value={why} set={setWhy} placeholder={t("e.g. reviewed field diff and blast radius")} />
              <Act cap={approveCap(inc)} primary disabled={!why.trim() || appr.isPending} onClick={() => appr.mutate({ body: { plan_digest: p.digest, rationale: why } })}>✔ {t("Approve digest")} <code>{String(p.digest).slice(0, 10)}</code></Act>
              <Act cap={approveCap(inc)} disabled={!why.trim()} onClick={() => appr.mutate({ body: { plan_digest: p.digest, decision: "reject", rationale: why } })}>{t("Reject")}</Act>
              <Locked cap={approveCap(inc)} />
            </div></>}
          {stale && <div className="actions">
            <Act cap="plan" primary disabled={plan.isPending} onClick={() => plan.mutate({ body: {} })}>{t("Re-propose plan")}</Act>
            <small className="muted">{t("The earlier approval expired; a new plan asks for approval again.")}</small></div>}
          {p.combined !== "REFUSED" && !stale && (!req || approved) && <div className="actions">
            <Act cap="execute" primary disabled={act.isPending} onClick={() => act.mutate({ body: { plan_id: p.plan_id, action_id: action.action_id }, headers: { "Idempotency-Key": key } })}>▶ {t("Execute")} {action?.rung}</Act>
            <small className="muted">{t("Idempotency-Key")} <code>{key}</code> · {t("the worker re-checks every guard before the effect")}</small>
            <Locked cap="execute" />
          </div>}
          {errs}
        </Step>);
    }
    case "EXECUTING":
      if (saga?.status === "awaiting_review" && saga.pr) return <PrReview inc={inc} actionId={action.action_id} saga={saga} />;
      return <Step title={t("The worker is applying the action")} who={t("worker")}>
        <p className="muted">{t("Inspect-before-apply, receipt recorded, then verification on post-action data only.")}</p>
        <SagaSteps saga={saga} /></Step>;
    case "VERIFYING": {
      const v = inc.verification;
      return (
        <Step title={v ? t("Recovery verified: a human may close") : t("Waiting for verification")} who="SRE">
          <VerifyBoard v={v} />
          <div className="actions">
            <Rationale value={why} set={setWhy} placeholder={t("e.g. cause removed, symptom resolved, hold met")} />
            <Act cap="close" primary disabled={!v || !why.trim() || close.isPending} onClick={() => close.mutate({ body: { rationale: why } })}>✔ {t("Close incident")}</Act>
            <Act cap="plan" disabled={!why.trim()} onClick={() => back.mutate({ body: { decision: "return_to_planning", reason: why } })}>{t("Return to planning")}</Act>
            <Locked cap="close" />
          </div>{errs}
        </Step>);
    }
    case "ESCALATED":
      return (
        <Step title={t("Escalated to humans")} who="SRE / platform">
          <p className="question">{s(inc.escalation?.reason)}</p>
          <div className="actions"><Rationale value={why} set={setWhy} />
            <Act cap="plan" disabled={!why.trim()} onClick={() => resume.mutate({ body: { reason: why } })}>{t("Resume planning")}</Act><Locked cap="plan" /></div>{errs}
        </Step>);
    case "RESOLVED":
      return (
        <section className="panel next done"><div className="eyebrow">{t("Closed")}</div>
          <h2>✔ {t("Resolved by")} {s(inc.closure?.actor)} <small className="muted">({s(inc.closure?.role)})</small></h2>
          <p>{s(inc.closure?.rationale)} · {t("verification")} <code>{s(inc.closure?.verification_id)}</code> <Badge kind="SIMULATED">{s(inc.closure?.verification_provenance)}</Badge></p>
          <div className="actions"><Rationale value={why} set={setWhy} /><Act cap="plan" disabled={!why.trim()} onClick={() => reopen.mutate({ body: { reason: why } })}>{t("Reopen")}</Act></div>{errs}
        </section>);
    default:
      return null;
  }
}

// Mechanisms the ladder knows (config/policy.yaml `mechanisms`). The server maps each to its valid rungs.
const MECHANISMS = ["config_capacity_limit", "host_ejection", "retry_storm", "canary_failure", "pod_crash", "dependency_failure", "unknown"];
const csv = (v: string) => [...new Set(v.split(/[,\n]/).map((x) => x.trim()).filter(Boolean))];

/** Human-entered cause for a declined or weak proposal (stream 1 #4). Posts decision "correct" with a full candidate;
 *  the server validates it (R2: cited evidence + a ruled-out alternative) and records a reusable lesson (R14). */
function CorrectCause({ inc, why, setWhy, send, open }: { inc: Incident; why: string; setWhy: (v: string) => void;
  send: ReturnType<typeof useSend>; open: boolean }) {
  const { t } = useSession();
  const records: Rec[] = last(inc.history, "evidence_collected")?.records ?? [];
  const known: string[] = ((inc.attribution?.proposals ?? []).at(-1)?.candidates ?? []).map((c: Rec) => c.candidate_id);
  const [kind, setKind] = useState(""), [name, setName] = useState(""), [mech, setMech] = useState("");
  const [field, setField] = useState(""), [before, setBefore] = useState(""), [after, setAfter] = useState("");
  const [refs, setRefs] = useState<string[]>([]), [ruled, setRuled] = useState("");
  const [hint, setHint] = useState(""), [aiMeta, setAiMeta] = useState<Rec | null>(null);
  const ai = useSend(`/incidents/${encodeURIComponent(inc.incident_id)}/attribution/suggest`);
  // Real model drafts the form (server validates mechanism, evidence aliases, ruled-out ids); nothing is submitted.
  const suggest = () => ai.mutate({ body: { hint } }, { onSuccess: (r: unknown) => {
    const { draft: d, ai: meta } = (r as Rec).data; // call() wraps the body as {data, instance, at}
    setKind(d.target_kind ?? ""); setName(d.target_name ?? ""); setMech(d.mechanism ?? "");
    setField(d.field ?? ""); setBefore(d.before ?? ""); setAfter(d.after ?? "");
    setRefs(d.evidence_refs ?? []); setRuled((d.ruled_out ?? []).join(", "));
    if (d.rationale && !why.trim()) setWhy(d.rationale);
    setAiMeta({ ...meta, unknown: d.unknown ?? [] });
  } });
  const missing = [!kind.trim() && t("target kind"), !name.trim() && t("target name"), !mech && t("mechanism"),
    refs.length === 0 && t("evidence refs"), csv(ruled).length === 0 && t("ruled-out alternative"), !why.trim() && t("rationale")].filter(Boolean);
  const submit = () => {
    const target = { kind: kind.trim(), name: name.trim() };
    const change = field.trim() ? [{ target, field: field.trim(), previous: before.trim() || null, current: after.trim() || null,
      principal_kind: "human", source: "human_correction", message: why }] : [];
    send.mutate({ body: { decision: "correct", rationale: why, candidate: {
      candidate_id: `HUMAN-${Date.now().toString(36)}`, mechanism: mech, target, target_label: `${target.kind}/${target.name}`,
      changes: change, evidence_refs: refs, ruled_out: csv(ruled), blast_scope: { routes: null, services: null }, fit: "human",
      // provenance: a lesson built from an AI draft must not later count as independent human judgement
      suggested_by: aiMeta ? "llm_draft_human_reviewed" : "human", ...(aiMeta ? { ai_model: aiMeta.model ?? null } : {}) } } });
  };
  return (
    <details className="correct" open={open}>
      <summary>{t("Correct the cause: enter one that is not listed")}</summary>
      <p className="muted">{t("Use this when the agent declined or the listed candidates are wrong. The server checks it again and keeps it as a lesson for similar incidents.")}</p>
      <div className="actions ai-suggest">
        <label className="rationale"><span>{t("Ask AI to fill this in (optional hint)")}</span>
          <input value={hint} maxLength={600} onChange={(e) => setHint(e.target.value)}
            placeholder={t("e.g. I think it's the ledger connection pool, not the rate limit")} /></label>
        <Act cap="attribution" disabled={ai.isPending} onClick={suggest}>{ai.isPending ? `⟳ ${t("Asking…")}` : `✨ ${t("Suggest with AI")}`}</Act>
      </div>
      <ApiState error={ai.error} what={t("AI suggestion")} />
      {aiMeta && <p className="muted" role="status"><Badge kind="AI">AI</Badge> {t("Draft from")} <code>{s(aiMeta.model)}</code>
        {aiMeta.latency_ms != null && <> · {Math.round(Number(aiMeta.latency_ms))} ms</>}. {t("Check every field before submitting.")}
        {aiMeta.unknown?.length > 0 && <> {t("Not shown in the evidence (left blank)")}: {aiMeta.unknown.join(", ")}.</>}</p>}
      <div className="form-grid">
        <label>{t("Target kind")}<input value={kind} onChange={(e) => setKind(e.target.value)} placeholder="DestinationRule / Pod / Deployment" /></label>
        <label>{t("Target name")}<input value={name} onChange={(e) => setName(e.target.value)} placeholder="ledger" /></label>
        <label>{t("Mechanism")}<select value={mech} onChange={(e) => setMech(e.target.value)}><option value="">—</option>
          {[...new Set([...MECHANISMS, mech].filter(Boolean))].map((m) => <option key={m}>{m}</option>)}</select></label>
        <label>{t("Field (optional)")}<input value={field} onChange={(e) => setField(e.target.value)} placeholder="spec.trafficPolicy…maxConnections" /></label>
        <label>{t("Value before")}<input value={before} onChange={(e) => setBefore(e.target.value)} /></label>
        <label>{t("Value after")}<input value={after} onChange={(e) => setAfter(e.target.value)} /></label>
      </div>
      <fieldset className="refs"><legend>{t("Evidence that supports it (pick at least one)")}</legend>
        <div className="chips">{records.map((r) => <button key={r.alias} type="button" aria-pressed={refs.includes(r.alias)} title={r.summary}
          onClick={() => setRefs(refs.includes(r.alias) ? refs.filter((x) => x !== r.alias) : [...refs, r.alias])}>{r.alias}</button>)}
          {records.length === 0 && <span className="muted">{t("No evidence records yet.")}</span>}</div></fieldset>
      <label className="rationale"><span>{t("Ruled out (comma separated; what else you checked and excluded)")}</span>
        <input value={ruled} onChange={(e) => setRuled(e.target.value)} placeholder={known.join(", ") || "older revision, deploy v2"} /></label>
      <div className="actions">
        <Act cap="attribution" primary disabled={missing.length > 0 || send.isPending} onClick={submit}>{t("Correct to this (recorded as a lesson)")}</Act>
        {missing.length > 0 && <small className="muted">{t("still needed")}: {missing.join(", ")}</small>}
        <Locked cap="attribution" />
      </div>
    </details>
  );
}

function PlanSummary({ p }: { p: Rec }) {
  const { t } = useSession();
  const a = p.actions?.[0];
  if (!a) return null;
  return (
    <div className="plan-sum">
      <div><Badge kind={p.combined}>{p.combined}</Badge> <strong>{a.rung}</strong> {t("on")} <code>{a.target?.kind}/{a.target?.name ?? "—"}</code>
        <small className="muted"> · {t("channel")} {a.channel} · {t("needs")} {a.required_autonomy} · {t("reversible")} {s(a.reversible)}</small></div>
      {(a.changes ?? []).map((c: Rec) => <div key={c.path} className="diffline"><code>{c.path}</code> {s(c.expected_current)} → <b>{s(c.desired)}</b></div>)}
      <GuardCards results={p.guard_results?.[0]?.results ?? []} compact />
    </div>
  );
}

function PrReview({ inc, actionId, saga }: { inc: Incident; actionId: string; saga: Rec }) {
  const { t } = useSession();
  const [why, setWhy] = useState("");
  const base = `/incidents/${encodeURIComponent(inc.incident_id)}`;
  const send = useSend(`${base}/actions/${encodeURIComponent(actionId)}/pr-review`, [base]);
  return (
    <Step title={t("Review the remediation PR (exact diff digest)")} who="platform">
      <p><code>{saga.pr.pr_id}</code> · {t("branch")} <code>{saga.pr.branch}</code> · {t("diff digest")} <code>{String(saga.pr.diff_digest).slice(0, 12)}</code> <Badge kind="SIMULATED">{t("local bare repo · simulated PR record")}</Badge></p>
      <Diff text={saga.pr.diff} />
      {Object.keys(saga.pr.preserved ?? {}).length > 0 && <p><Badge kind="ok">{t("preserved")}</Badge> {Object.keys(saga.pr.preserved).join(", ")} {t("(later changes kept: field-level patch, not a plain revert)")}</p>}
      <div className="actions"><Rationale value={why} set={setWhy} />
        <Act cap="review_pr" primary disabled={!why.trim() || send.isPending} onClick={() => send.mutate({ body: { diff_digest: saga.pr.diff_digest, rationale: why } })}>✔ {t("Approve PR → CI → merge → sync")}</Act>
        <Act cap="review_pr" disabled={!why.trim()} onClick={() => send.mutate({ body: { diff_digest: saga.pr.diff_digest, decision: "reject", rationale: why } })}>{t("Reject (compensate)")}</Act>
        <Locked cap="review_pr" /></div>
      <ApiState error={send.error} what={t("PR review")} />
      <SagaSteps saga={saga} />
    </Step>
  );
}

function Diff({ text }: { text?: string }) {
  if (!text) return null;
  return <pre className="diff">{text.split("\n").map((l, i) => <span key={i} className={l.startsWith("+") && !l.startsWith("+++") ? "add" : l.startsWith("-") && !l.startsWith("---") ? "del" : l.startsWith("@@") ? "hunk" : ""}>{l}{"\n"}</span>)}</pre>;
}

function SagaSteps({ saga }: { saga?: Rec | null }) {
  const { t } = useSession();
  if (!saga?.steps?.length) return null;
  return (
    <ol className="saga">{saga.steps.map((st: Rec, i: number) => (
      <li key={i} className={st.compensation ? "comp" : st.status}><strong>{st.step}</strong> <Badge kind={st.status}>{st.status}</Badge>
        {st.compensation && <Badge kind="compensated">{t("compensation")}</Badge>} <small className="muted">{st.at ? <Time iso={st.at} /> : null}</small></li>))}
    </ol>
  );
}

function VerifyBoard({ v }: { v: Rec | null }) {
  const { t } = useSession();
  const cell = (x: unknown) => (x == null ? <Badge kind="unknown">{t("unknown")}</Badge> : x ? <Badge kind="verified">✔ {t("yes")}</Badge> : <Badge kind="fail">✘ {t("no")}</Badge>);
  if (!v) return <p className="muted">{t("No verification yet. Closure needs a verification record and a human.")}</p>;
  return (
    <div className="verify">
      <div><div className="eyebrow">{t("Cause removed")}</div>{cell(v.cause_removed)}</div>
      <div><div className="eyebrow">{t("Symptom resolved")}</div>{cell(v.symptom_resolved)}</div>
      <div><div className="eyebrow">{t("Hold met")}</div>{cell(v.hold)}</div>
      <div><div className="eyebrow">{t("Provenance")}</div><Badge kind="SIMULATED">{s(v.provenance)}</Badge></div>
      {v.budget && <div><div className="eyebrow">{t("Post-action budget")}</div>{s(v.budget.post_action_errors)} / {s(v.budget.post_action_requests)}</div>}
    </div>
  );
}

// ---- tabs ----------------------------------------------------------------------------------------------------------

function CauseTab({ inc }: { inc: Incident }) {
  const { t } = useSession();
  const h = inc.history;
  const ev = last(h, "evidence_collected");
  const pr: Rec = last(h, "attribution_detail")?.proposal ?? {};
  const confirmed = inc.attribution?.confirmed;
  const records: Rec[] = ev?.records ?? [];
  const [open, setOpen] = useState<string | null>(null);
  const cands: Rec[] = pr?.candidates ?? [];
  const head = <>{t("Ranked candidates")} {pr.adapter && <small className="muted">· {pr.ai ? `AI (${pr.adapter})` : pr.adapter}</small>} {pr.model_disagreed && <Badge kind="watch">{t("model disagreed with analyzer")}</Badge>}</>;
  const ranked = <>
    {cands.map((c: Rec) => <Candidate key={c.id} c={{ ...c, candidate_id: c.id, target_label: c.target }} />)}
    {cands.length === 0 && <p className="muted">{t("No admissible candidate.")}</p>}
    {pr?.question && <p className="question"><strong>{t("Question for you")}:</strong> {pr.question}</p>}
    {pr?.missing?.length > 0 && <p><strong>{t("Missing evidence")}:</strong> {pr.missing.join(" · ")}</p>}
    {pr?.intent && <p className="muted" title={s(pr.intent.label)}>{t("Intent")}: {s(pr.intent.value)}</p>}
  </>;
  return (
    <div className="split">
      <div>
        {confirmed && <section className="panel ok-panel"><h2>✔ {t("Confirmed cause")}</h2><Candidate c={confirmed} /></section>}
        {/* once a human confirmed a cause the ranking is history: fold it; before that it is the decision itself */}
        {confirmed ? <Fold title={head} count={cands.length}>{ranked}</Fold> : <section className="panel"><h2>{head}</h2>{ranked}</section>}
        {pr?.injection_flagged?.length > 0 && <section className="panel warn"><h2>⚠ {t("Prompt injection flagged (kept as evidence, never obeyed)")}</h2>
          <ul>{pr.injection_flagged.map((x: Rec, i: number) => <li key={i}><code>{x.alias}</code> {x.signal} · {t("by")} {x.flagged_by} · {(x.patterns ?? []).join(", ")}<pre>{x.original}</pre></li>)}</ul></section>}
        {pr?.ruled_out?.length > 0 && <Fold title={t("Ruled out")} count={pr.ruled_out.length}>
          <ul className="ruled">{pr.ruled_out.map((r: Rec) => <li key={r.id}><code>{r.id}</code> <strong>{s(r.target)}</strong> <code>{short(r.change_ref, 20)}</code>: {r.reason}
            {r.model_reason && <small className="muted"> · {t("model")}: {r.model_reason}</small>}</li>)}</ul></Fold>}
        {pr?.vetoes?.length > 0 && <Fold title={t("Code vetoes of the model")} count={pr.vetoes.length} tone="warn">
          <ul>{pr.vetoes.map((v: Rec, i: number) => <li key={i}><Badge kind="refused">{v.kind}</Badge> <code>{v.candidate}</code> {v.reason}</li>)}</ul></Fold>}
        {(pr?.claims ?? []).length > 0 && <Fold title={t("Claim Ledger")} count={pr.claims.length}>
          <div className="scroll"><table><thead><tr><th>{t("Claim")}</th><th>{t("Kind")}</th><th>{t("Evidence")}</th><th>{t("Source")}</th></tr></thead>
            <tbody>{pr!.claims.map((c: Rec, i: number) => <tr key={i} className={c.vetoed ? "vetoed" : undefined}><td>{c.text}{c.vetoed && <> <Badge kind="refused">{t("vetoed")}</Badge></>}</td><td>{c.kind}</td>
              <td>{(c.evidence_ids ?? []).map((e: string) => <button key={e} className="link" onClick={() => setOpen(e)}>{e}</button>)}</td><td>{c.source}</td></tr>)}</tbody></table></div></Fold>}
      </div>
      <section className="panel sticky">
        <div className="panel-head"><h2>{t("Evidence")}</h2><span className="count">{records.length}</span></div>
        {ev?.sources_searched && (() => {
          // found sources inline; unavailable ones collapsed to one line (full reason on hover) to cut noise
          const all = Object.entries(ev.sources_searched).map(([k, v]) => [k, String(v)] as const);
          const down = all.filter(([, v]) => /^unavailable/i.test(v));
          return <p className="srcs">{all.filter(([, v]) => !/^unavailable/i.test(v)).map(([k, v]) => <span key={k}><code>{k}</code> {v}</span>)}
            {down.length > 0 && <span title={down.map(([k, v]) => `${k}: ${v}`).join("\n")}>{down.length} {t("sources unavailable")}: {down.map(([k]) => k).join(", ")}</span>}</p>;
        })()}
        {(ev?.findings ?? []).map((f: Rec, i: number) => <p key={i} className="finding"><Badge kind="watch">{f.mechanism}</Badge> {f.caller ?? "?"} → <strong>{f.callee}</strong> <small>reporter={f.reporter} · {f.strength}</small></p>)}
        <EvidenceList records={records} incident={inc.incident_id} open={open} setOpen={setOpen} />
      </section>
    </div>
  );
}

function Candidate({ c }: { c: Rec }) {
  const { t } = useSession();
  const ch: Rec = (c.changes ?? [])[0] ?? {};
  return (
    <article className="cand">
      <header><code>{c.candidate_id}</code> <strong>{c.target_label ?? s(c.target)}</strong> <Badge kind={s(c.fit)}>{s(c.fit)}</Badge> <Badge kind="none">{s(c.mechanism)}</Badge>
        {c.timing && <small className="muted"> {c.timing}</small>}</header>
      {(c.fields ?? []).map((f: Rec, j: number) => <div key={j} className="diffline"><code>{f.path}</code> <span className="del">{s(f.before)}</span> → <span className="add">{s(f.after)}</span></div>)}
      <div className="cand-meta">
        <span><code>{short(c.change_ref ?? ch.commit, 28)}</code> {t("by")} {s(c.author ?? ch.principal)}</span>
        {c.merger && <span>{t("merged by")} {c.merger}</span>}
        {ch.committed_at && <span>{t("commit")} <Time iso={ch.committed_at} /></span>}
        {ch.synced_at && <span>{t("sync")} <Time iso={ch.synced_at} /></span>}
        {ch.change_record && <span>{t("change record")} <code>{ch.change_record}</code>{ch.is_emergency && <Badge kind="held">EMERGENCY</Badge>}</span>}
      </div>
      {(c.reasons ?? []).length > 0 && <ul className="reasons">{c.reasons.slice(0, 4).map((r: string, i: number) => <li key={i}>{r}</li>)}</ul>}
      {(c.supporting ?? []).length > 0 && <small>{t("supporting")}: {c.supporting.join(", ")}</small>}
    </article>
  );
}

function EvidenceList({ records, incident, open, setOpen }: { records: Rec[]; incident: string; open: string | null; setOpen: (a: string | null) => void }) {
  const { t, identity } = useSession();
  const [rerun, setRerun] = useState<Record<string, Rec>>({});
  const [sig, setSig] = useState("");
  const [q, setQ] = useState("");
  const needle = q.trim().toLowerCase();
  const shown = records.filter((r) => (!sig || r.signal === sig) && (!needle || `${r.alias} ${r.summary} ${r.query}`.toLowerCase().includes(needle)));
  // a Claim Ledger link opens a record: clear filters that would hide it and bring it into view
  useEffect(() => {
    if (!open) return;
    setSig(""); setQ("");
    requestAnimationFrame(() => document.getElementById(`ev-${open}`)?.scrollIntoView({ block: "nearest", behavior: "smooth" }));
  }, [open]);
  const run = async (alias: string) => {
    try { const r = await postJson<Rec>("/evidence/rerun", { incident_id: incident, alias }, identity); setRerun({ ...rerun, [alias]: r.data }); }
    catch (e) { setRerun({ ...rerun, [alias]: { ok: false, note: s((e as Rec).message) } }); }
  };
  return (
    <>
      <div className="ev-tools">
        <div className="chips">{["", "metric", "log", "trace", "change"].map((x) => {
          const n = x ? records.filter((r) => r.signal === x).length : records.length;
          return n || !x ? <button key={x} aria-pressed={sig === x} onClick={() => setSig(x)}>{x || t("all")} <span className="count">{n}</span></button> : null; })}</div>
        <input type="search" value={q} onChange={(e) => setQ(e.target.value)} placeholder={t("Filter evidence…")} aria-label={t("Filter evidence")} />
      </div>
      <div className="ev-list">
      {shown.map((r) => (
        <details key={r.alias} id={`ev-${r.alias}`} className="ev" open={open === r.alias} onToggle={(e) => (e.currentTarget.open ? setOpen(r.alias) : open === r.alias && setOpen(null))}>
          <summary><code>{r.alias}</code> <Badge kind="none">{r.signal}</Badge> <small>{short(r.summary, 110)}</small></summary>
          <dl>
            <dt>{t("Query")} <small className="muted">({r.adapter})</small></dt><dd><code className="q">{r.query}</code></dd>
            {r.range && <><dt>{t("Range")}</dt><dd>{r.range.join(" → ")}</dd></>}
            <dt>{t("Result")}</dt><dd>{r.summary}</dd>
            {(r.gaps ?? []).length > 0 && <><dt>{t("Gaps")}</dt><dd>{r.gaps.join(" · ")}</dd></>}
            <dt>{t("Provenance")}</dt><dd><code>{r.id}</code> · {s(r.provenance)}</dd>
            {r.raw_preview && <><dt>{t("Raw")}</dt><dd><pre>{r.raw_preview}</pre></dd></>}
          </dl>
          {r.signal !== "change" && <p><button onClick={() => run(r.alias)}>⟳ {t("Re-run on live Prometheus / Loki / Tempo")}</button>{" "}
            {rerun[r.alias] && <span><Badge kind={rerun[r.alias].ok ? (rerun[r.alias].match ? "MEASURED" : "watch") : "UNAVAILABLE"}>{rerun[r.alias].label ?? (rerun[r.alias].ok ? "measured" : "unavailable")}</Badge>
              {rerun[r.alias].ok ? <> live={s(rerun[r.alias].live_result)} match={s(rerun[r.alias].match)}</> : <small> {s(rerun[r.alias].note)}</small>}</span>}</p>}
        </details>))}
      {records.length === 0 && <p className="muted">{t("No evidence records yet.")}</p>}
      {records.length > 0 && shown.length === 0 && <p className="muted">{t("No record matches this filter.")}</p>}
      </div>
    </>
  );
}

function GuardCards({ results, compact }: { results: Rec[]; compact?: boolean }) {
  return (
    <div className={`guards ${compact ? "compact" : ""}`}>{results.map((g) => (
      <div key={g.guard} className={`guard g-${g.outcome}`} title={g.reason}>
        <div className="g-name">{g.guard.replaceAll("_", " ")}</div>
        <Badge kind={g.outcome}>{g.outcome}</Badge>
        {!compact && <p>{g.reason}</p>}
        {!compact && g.until && <small>until <Time iso={g.until} /></small>}
        {!compact && g.offer && <small>offer: <code>{g.offer}</code></small>}
      </div>))}</div>
  );
}

function PlanTab({ inc }: { inc: Incident }) {
  const { t } = useSession();
  const p = inc.plan;
  const base = `/incidents/${encodeURIComponent(inc.incident_id)}`;
  const auto = useSend(`${base}/autonomy`, [base]);
  const take = useSend(`${base}/takeover`, [base]);
  const [lvl, setLvl] = useState("");
  // before a plan exists: the real guard chain on the plan the AI's top cause would get (read-only preview, nothing recorded)
  const pv = useQuery({ queryKey: [`${base}/guard-preview`, inc.version], queryFn: () => getJson<Rec>(`${base}/guard-preview`), retry: false, enabled: !p });
  const preview = pv.data?.data?.preview ? pv.data.data : null;
  const ctl = useQuery({ queryKey: ["/control"], queryFn: () => getJson<Rec>("/control"), retry: false, enabled: !p && !preview });
  const chain: string[] = ctl.data?.data?.policy?.guards ?? [];
  return (
    <div className="split">
      <div>
        <section className="panel"><h2>{t("Plan")} {p && <small className="muted">v{p.version} · {t("digest")} <code>{String(p.digest).slice(0, 16)}</code></small>}</h2>
          {!p && <p className="muted">{t("No plan yet. A plan is proposed only after a human confirms the cause.")}</p>}
          {p && <>
            {p.actions.map((a: Rec) => (
              <div key={a.action_id} className="action">
                <p><Badge kind={p.combined}>{p.combined}</Badge> <strong>{a.rung}</strong> → <code>{a.target?.kind}/{a.target?.name ?? "—"}</code></p>
                <p className="muted">{a.rationale} · {t("channel")} <code>{a.channel}</code> · {t("autonomy")} {a.required_autonomy} · {t("idempotency")} {a.idempotency_class} · {t("reversible")} {s(a.reversible)} · {t("blast")} {s(a.blast_scope)}</p>
                {(a.changes ?? []).map((c: Rec) => <div key={c.path} className="diffline"><code>{c.path}</code> <span className="del">{s(c.expected_current)}</span> → <span className="add">{s(c.desired)}</span></div>)}
                {(a.undo ?? []).length > 0 && <p><small>{t("undo")}: {a.undo.map((u: Rec) => `${u.path.split(".").pop()} ${u.expected_current}→${u.desired}`).join(", ")}</small></p>}
              </div>))}
            <details className="sub"><summary>{t("Ladder: why lower rungs were skipped")} <span className="count">{(p.skipped ?? []).length}</span></summary>
            <ol className="ladder">{(p.skipped ?? []).map((k: Rec) => <li key={k.rung}><code>{k.rung}</code> — {k.reason}</li>)}<li><strong>{p.actions[0]?.rung}</strong> ✔ {t("chosen")}</li></ol></details>
          </>}
        </section>
        <Fold title={t("Agent controls")} remember="agent-controls">
          <div className="actions">
            <label>{t("Autonomy")} <select value={lvl} onChange={(e) => setLvl(e.target.value)}><option value="">{inc.autonomy}</option>{["L0", "L1", "L2", "L3"].map((l) => <option key={l}>{l}</option>)}</select></label>
            <Act cap="control" disabled={!lvl} onClick={() => auto.mutate({ body: { level: lvl, reason: "set from UI" } })}>{t("Set autonomy")}</Act>
            <Act cap="control" disabled={!inc.agent_enabled} onClick={() => take.mutate({ body: { reason: "human takeover from UI" } })}>{t("Take over from the agent")}</Act>
            <Locked cap="control" />
          </div>
          <ApiState error={auto.error} what={t("Autonomy")} /><ApiState error={take.error} what={t("Takeover")} />
          <small className="muted">{t("The agent can never raise its own autonomy or approve; the policy cap is enforced in code.")}</small>
        </Fold>
      </div>
      <div>
        <section className="panel"><h2>{t("Guard Proof Cards")} <small className="muted">· {t("fixed order from config/policy.yaml")}</small></h2>
          {p ? <GuardCards results={p.guard_results?.[0]?.results ?? []} /> : preview ? <>
            <p className="muted"><Badge kind="preview">{t("preview")}</Badge> {t("If the AI's cause is confirmed, the plan would be")} <strong>{preview.plan?.actions?.[0]?.rung}</strong> → <Badge kind={preview.combined}>{preview.combined}</Badge>. {t("Not recorded; the real plan is re-evaluated when proposed.")}</p>
            <GuardCards results={preview.guard_results?.[0]?.results ?? []} />
          </> : <>
            <p className="muted">{t("No guard evaluations yet.")} {pv.data?.data?.reason ?? t("The chain runs on every plan, after a human confirms the cause.")}</p>
            {chain.length > 0 && <GuardCards results={chain.map((g) => ({ guard: g, outcome: "pending", reason: t("not evaluated: no plan yet") }))} />}
          </>}
        </section>
        {(inc.plans ?? []).length > 0 && <Fold title={t("Plan versions")} count={inc.plans.length}>
          <table><thead><tr><th>{t("Plan")}</th><th>{t("Result")}</th><th>{t("By")}</th><th>{t("When")}</th></tr></thead>
            <tbody>{inc.plans.map((x: Rec) => <tr key={x.plan_id}><td><code>{x.plan_id}</code></td><td><Badge kind={x.combined}>{x.combined}</Badge></td><td>{x.by}</td><td><Time iso={x.at} /></td></tr>)}</tbody></table></Fold>}
        {(inc.refusals ?? []).length > 0 && <Fold title={t("Refusals (recorded, never silent)")} count={inc.refusals.length} tone="warn">
          <ul>{inc.refusals.map((r: Rec, i: number) => <li key={i}><Badge kind="refused">{r.code}</Badge> {r.message} <small className="muted">· {r.command} · {r.by}</small></li>)}</ul></Fold>}
      </div>
    </div>
  );
}

function ExecTab({ inc }: { inc: Incident }) {
  const { t } = useSession();
  const ex = Object.entries(inc.executions ?? {}) as [string, Rec][];
  return (
    <div className="split">
      <div>
        <section className="panel"><h2>{t("Executions")}</h2>
          {ex.length === 0 && <p className="muted">{t("Nothing executed.")}</p>}
          {ex.map(([aid, e]) => (
            <div key={aid} className="action">
              <p><code>{aid}</code> <Badge kind={e.status}>{e.status}</Badge> <small className="muted">{t("key")} <code>{e.idempotency_key}</code> · {t("by")} {e.by}</small></p>
              {e.receipt && <details className="sub"><summary>{t("Receipt")}</summary><pre>{JSON.stringify(e.receipt, null, 1).slice(0, 1200)}</pre></details>}
              {inc.sagas?.[aid] && <><h3>{t("Git PR saga")} <Badge kind={inc.sagas[aid].status}>{inc.sagas[aid].status}</Badge></h3>
                <SagaSteps saga={inc.sagas[aid]} />{inc.sagas[aid].pr && <Diff text={inc.sagas[aid].pr.diff} />}</>}
            </div>))}
          {(inc.replays ?? []).length > 0 && <p><Badge kind="ok">{t("idempotent replay")}</Badge> {inc.replays.length} {t("duplicate submission(s) answered with the original result; one effect")}</p>}
        </section>
      </div>
      <div>
        <section className="panel"><h2>{t("Split-Verification Board")}</h2><VerifyBoard v={inc.verification} />
          {(inc.verifications ?? []).length > 1 && <p className="muted">{inc.verifications.length} {t("verification records")}</p>}
          {(inc.verification?.evidence ?? []).length > 0 && <details className="sub"><summary>{t("Verification evidence")}</summary><pre>{JSON.stringify(inc.verification.evidence, null, 1).slice(0, 1500)}</pre></details>}
        </section>
        {inc.closure && <section className="panel ok-panel"><h2>{t("Closure")}</h2><p>{inc.closure.actor} ({inc.closure.role}): {inc.closure.rationale}</p></section>}
      </div>
    </div>
  );
}

function AiTab({ inc }: { inc: Incident }) {
  const { t } = useSession();
  const steps = inc.history.filter((e) => ["agent_step", "guard_rejected", "adapter_degraded", "injection_flagged", "agent_budget_exceeded"].includes(e.type));
  const detail = last(inc.history, "attribution_detail");
  const [diff, setDiff] = useState(false);
  const dpath = `/incidents/${encodeURIComponent(inc.incident_id)}/decision-diff`;
  const d = useQuery({ queryKey: [dpath], queryFn: () => getJson<Rec>(dpath), enabled: diff, refetchInterval: false });
  return (
    <div className="split">
      <section className="panel"><h2>{t("Agent trajectory")}</h2>
        <ol className="traj">{steps.map((e, i) => {
          const p = e.payload;
          return (
            <li key={i} className={e.type === "agent_step" ? (p.accepted ? "ok" : "bad") : "warn"}>
              {e.type === "agent_step" ? <>
                <strong>{t("step")} {p.n}</strong> {p.role} · <Badge kind={p.ai ? "AI" : "RULES"}>{p.adapter}{p.model ? ` · ${p.model}` : ""}</Badge>
                {p.accepted ? <Badge kind="PASS">{t("accepted by all 5 layers")}</Badge> : <Badge kind="REFUSE">{t("rejected")}: {s(p.rejected_layer ?? p.stop_reason)}</Badge>}
                <small className="muted"> {s(p.tokens)} tokens · {s(p.duration_ms)} ms · {s(p.prompt_version)}</small>
                {p.summary && <p>{p.summary}</p>}
                {(p.guard_verdicts ?? []).length > 0 && <p className="layers">{p.guard_verdicts.map((v: Rec) => <span key={v.layer} className={v.ok ? "ok" : "bad"} title={v.reason}>{v.layer} {v.ok ? "✔" : "✘"}</span>)}</p>}
              </> : <><Badge kind="watch">{e.type}</Badge> {s(p.reason ?? p.layer ?? p.alias)}</>}
            </li>);
        })}{steps.length === 0 && <li className="muted">{t("No agent steps recorded.")}</li>}</ol>
        {detail && <p className="muted">{t("context digest")} <code>{short(detail.context_digest, 24)}</code> · {t("fallback used")}: {s(detail.fallback_used)}</p>}
      </section>
      <section className="panel"><h2>{t("Decision Diff")} <small className="muted">· {t("same incident: recorded LLM vs rules vs scenario-R faults")}</small></h2>
        {!diff && <button onClick={() => setDiff(true)}>{t("Compute Decision Diff")}</button>}
        {d.isLoading && diff && <p className="muted">{t("Running the rules and fault adapters through the same validator…")}</p>}
        <ApiState error={d.error} what={t("Decision Diff")} />
        {d.data && <table><thead><tr><th>{t("Brain")}</th><th>{t("Top cause")}</th><th>{t("Declined")}</th><th>{t("Guard outcome")}</th></tr></thead>
          <tbody>{(["recorded", "rules", "fault"] as const).map((k) => { const r = d.data!.data[k] ?? {}; return (
            <tr key={k}><td><strong>{k === "recorded" ? `LLM (${s(r.adapter)})` : k}</strong></td>
              <td>{r.top ? <><code>{short(r.top.change_ref, 22)}</code> {r.top.mechanism}</> : "—"}</td><td>{s(r.declined)}</td>
              <td>{k === "fault" ? `${(r.rejections ?? []).length} ${t("outputs rejected")}: ${(r.rejections ?? []).map((x: Rec) => x.layer).join(", ")} · ${t("actions executed")}: ${s(r.actions_executed)}` : s(r.accepted)}</td></tr>); })}
          </tbody></table>}
        {d.data && <p><Badge kind={d.data.data.agree ? "ok" : "watch"}>{d.data.data.agree ? t("LLM and rules agree") : t("LLM and rules differ")}</Badge></p>}
      </section>
    </div>
  );
}

function TimelineTab({ h }: { h: Ev[] }) {
  const { t } = useSession();
  return (
    <section className="panel"><h2>{t("Decision history")} <small className="muted">· {t("append-only event stream")}</small></h2>
      <ol className="timeline">{h.map((e) => (
        <li key={e.global_seq}><Time iso={e.occurred_at} /> <code>{e.type}</code> <small>{e.actor} ({e.role})</small>
          {e.payload?.to && <> <Badge kind={e.payload.to}>{e.payload.from ?? "∅"} → {e.payload.to}</Badge></>}
          {(e.payload?.rationale || e.payload?.reason) && <small className="muted"> · {short(e.payload.rationale ?? e.payload.reason, 140)}</small>}</li>))}
      </ol>
    </section>
  );
}

function PirTab({ id }: { id: string }) {
  const { t } = useSession();
  return (
    <Pending<Rec> path={`/incidents/${encodeURIComponent(id)}/pir`} what={t("Post-incident review")}>
      {(p) => (
        <section className="panel"><h2>{t("Post-incident review")} <small className="muted">· {p.label}</small></h2>
          <table><tbody>
            <tr><th>{t("Status")}</th><td><Badge kind={p.status}>{p.status}</Badge> <Badge kind={s(p.severity)}>{s(p.severity)}</Badge> {p.service}</td></tr>
            <tr><th>{t("Cause")}</th><td>{p.cause ? <><strong>{p.cause.target_label ?? s(p.cause.target)}</strong> <code>{p.cause.change_ref}</code> ({p.cause.mechanism})</> : t("not confirmed")}</td></tr>
            <tr><th>{t("Proposed by")}</th><td>{s(p.proposal_adapter)}</td></tr>
            <tr><th>{t("Action")}</th><td>{p.plan ? `${p.plan.actions?.[0]?.rung} · ${p.plan.combined}` : "—"}</td></tr>
            <tr><th>{t("Verification")}</th><td>{p.verification ? `cause_removed=${s(p.verification.cause_removed)} symptom_resolved=${s(p.verification.symptom_resolved)} hold=${s(p.verification.hold)} (${s(p.verification.provenance)})` : "—"}</td></tr>
            <tr><th>{t("Closure")}</th><td>{p.closure ? `${p.closure.actor}: ${p.closure.rationale}` : "—"}</td></tr>
            <tr><th>{t("Refusals")}</th><td>{(p.refusals ?? []).map((r: Rec) => r.code).join(", ") || "—"}</td></tr>
            <tr><th>{t("Injections flagged")}</th><td>{(p.injections ?? []).length}</td></tr>
            <tr><th>{t("Lessons (corrections)")}</th><td>{(p.lessons ?? []).map((l: Rec) => `${l.correction_id}: ${l.rationale}`).join("; ") || "—"}</td></tr>
          </tbody></table>
          <h3>{t("Timeline")}</h3>
          <ol className="timeline">{(p.timeline ?? []).map((e: Rec, i: number) => <li key={i}><Time iso={e.at} /> <code>{e.type}</code> <small>{e.actor}</small>{e.to && <> → <Badge kind={e.to}>{e.to}</Badge></>}</li>)}</ol>
          <PostmortemDraft id={id} />
        </section>)}
    </Pending>
  );
}

/** Blameless postmortem draft (Markdown) from GET /incidents/{id}/postmortem; [TBD] marks what the log cannot support. */
function PostmortemDraft({ id }: { id: string }) {
  const { t } = useSession();
  const [copied, setCopied] = useState(false);
  return (
    <details><summary><strong>{t("Postmortem draft (Markdown)")}</strong> <small className="muted">· {t("blameless, from the event log; [TBD] = for the review meeting")}</small></summary>
      <Pending<string> path={`/incidents/${encodeURIComponent(id)}/postmortem`} what={t("Postmortem draft")}>
        {(md) => (<>
          <button onClick={() => navigator.clipboard.writeText(md).then(() => setCopied(true))}>{copied ? t("Copied") : t("Copy Markdown")}</button>
          <pre style={{ whiteSpace: "pre-wrap", overflowX: "auto" }}>{md}</pre>
        </>)}
      </Pending>
    </details>
  );
}
