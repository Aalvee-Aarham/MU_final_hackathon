// Incident inbox + detail (plan.md §13). Data comes from Stream 3's event-store endpoints (§7.1); until they exist
// each section renders "not available yet". Field names follow plan.md §7.1/§10; unknown fields are shown raw.
// Controls are shaped by the demo role (§7.4); the API re-checks every one of them.
import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { postJson } from "../api";
import { useSession, type Cap } from "../session";
import { Act, ApiState, Badge, Locked, Pending, Time } from "../ui";

export type Rec = Record<string, unknown>;
const s = (x: unknown) => (x == null ? "unknown" : typeof x === "object" ? JSON.stringify(x) : String(x));
const list = (x: unknown): Rec[] => (Array.isArray(x) ? (x as Rec[]) : []);

export function Inbox({ open, filter, compact }: { open: (id: string) => void; filter?: (r: Rec) => boolean; compact?: boolean }) {
  const { t } = useSession();
  return (
    <Pending<{ incidents?: Rec[] } | Rec[]> path="/incidents" what={t("Incident inbox")}>
      {(d) => {
        const all = Array.isArray(d) ? d : d.incidents ?? [];
        const rows = filter ? all.filter(filter) : all;
        return (
          <div className="scroll"><table className="rows">
            {!compact && <caption>{t("Incidents (alert-storm groups collapse into one row; all observations are kept)")}</caption>}
            <thead><tr><th>{t("Severity")}</th><th>{t("Status")}</th><th>{t("Service")}</th>{!compact && <th>{t("Impact")}</th>}
              <th>{t("Cause")}</th><th>{t("Approval owner")}</th><th>{t("Opened")}</th>{!compact && <th>{t("Recurrence")}</th>}<th><span className="sr">{t("Open")}</span></th></tr></thead>
            <tbody>{rows.map((r) => (
              <tr key={s(r.id)}>
                <td><Badge kind={s(r.severity)}>{s(r.severity)}</Badge></td><td><Badge kind={s(r.status)}>{s(r.status)}</Badge></td><td>{s(r.service)}</td>
                {!compact && <td>{s(r.impact)}</td>}
                <td>{s(r.cause_certainty)}</td><td>{s(r.approval_owner)}</td><td>{r.opened_at ? <Time iso={s(r.opened_at)} /> : "unknown"}</td>
                {!compact && <td>{s(r.recurrence ?? "—")}</td>}
                <td><button onClick={() => open(s(r.id))}>{t("Open")} →</button></td>
              </tr>))}
              {rows.length === 0 && <tr><td colSpan={9} className="muted">{all.length ? t("Nothing for you here right now.") : t("No incidents. Start a replay in the Replay lab.")}</td></tr>}</tbody>
          </table></div>);
      }}
    </Pending>
  );
}

const STAGES = ["Collect", "Observe", "Correlate", "Attribute", "Plan", "Act", "Verify", "Learn"];

export function IncidentDetail({ id }: { id: string }) {
  const { t } = useSession();
  const base = `/incidents/${encodeURIComponent(id)}`;
  return (
    <Pending<Rec> path={base} what={`${t("Incident")} ${id}`}>
      {(inc) => {
        const at = STAGES.indexOf(s(inc.stage));
        return (
          <>
            <p><a href="#incidents">← {t("Incidents")}</a></p>
            <section className="panel">
              <h1 className="inc-title">{s(inc.id)} <Badge kind={s(inc.severity)}>{s(inc.severity)}</Badge> <Badge kind={s(inc.status)}>{s(inc.status)}</Badge></h1>
              <ol className="ribbon" aria-label={t("Stage ribbon")}>{STAGES.map((st, i) => (
                <li key={st} className={i < at ? "done" : undefined} aria-current={i === at ? "step" : undefined}>{t(st)}</li>))}</ol>
              <p>{t("Service path")}: <strong>{s(inc.service_path ?? (inc.blast as Rec | undefined)?.services)}</strong></p>
            </section>
            <div className="grid wide">
              <div>
                <ClaimLedger claims={list(inc.claims)} />
                <Candidates id={id} attribution={(inc.attribution ?? {}) as Rec} />
                <EvidenceDrawer evidence={list(inc.evidence)} />
              </div>
              <div>
                <GuardCards guards={list(inc.guards)} />
                <PlanPanel id={id} plan={(inc.plan ?? null) as Rec | null} />
                <SplitVerification id={id} v={(inc.verification ?? null) as Rec | null} />
              </div>
            </div>
            <section className="panel"><h2>{t("History")}</h2>
              <Pending<{ events?: Rec[] }> path={`/history/${encodeURIComponent(id)}`} what={t("Decision history")}>
                {(h) => <ol className="history">{(h.events ?? []).map((e, i) => <li key={i}><code>{s(e.type)}</code> {t("by")} {s(e.actor)} · {e.at ? <Time iso={s(e.at)} /> : "?"} {s(e.reason ?? "")}</li>)}</ol>}
              </Pending>
            </section>
          </>
        );
      }}
    </Pending>
  );
}

/** One POST to an incident sub-resource, with rationale and role identity; refreshes the incident on success. */
function useIncidentPost(id: string, sub: string) {
  const { identity } = useSession();
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: Rec) => postJson(`/incidents/${encodeURIComponent(id)}/${sub}`, body, identity),
    onSuccess: () => qc.invalidateQueries({ queryKey: [`/incidents/${encodeURIComponent(id)}`] }),
  });
}

function Rationale({ value, set }: { value: string; set: (v: string) => void }) {
  const { t } = useSession();
  return <label className="rationale">{t("Rationale (required)")} <input value={value} onChange={(e) => set(e.target.value)} /></label>;
}

function ClaimLedger({ claims }: { claims: Rec[] }) {
  const { t } = useSession();
  return (
    <section className="panel"><h2>{t("Claim Ledger")}</h2>
      <table><thead><tr><th>{t("Claim")}</th><th>{t("Status")}</th><th>{t("Supporting")}</th><th>{t("Contradicting")}</th></tr></thead>
        <tbody>{claims.map((c, i) => <tr key={i}><td>{s(c.text)}</td><td><Badge kind={s(c.status)}>{s(c.status)}</Badge></td><td>{s(c.supporting)}</td><td>{s(c.contradicting)}</td></tr>)}
          {claims.length === 0 && <tr><td colSpan={4} className="muted">{t("No claims recorded yet.")}</td></tr>}</tbody></table>
    </section>);
}

function Candidates({ id, attribution }: { id: string; attribution: Rec }) {
  const { t } = useSession();
  const cands = list(attribution.candidates);
  const [pick, setPick] = useState(0);
  const [why, setWhy] = useState("");
  const post = useIncidentPost(id, "attribution");
  const send = (decision: string) => post.mutate({ decision, candidate_id: cands[pick]?.id, rationale: why });
  return (
    <section className="panel"><h2>{t("Ranked candidates")} <Badge kind={s(attribution.status ?? "proposed")}>{s(attribution.status ?? "proposed")}</Badge></h2>
      <div className="scroll"><table><thead><tr><th>#</th><th>{t("Target")}</th><th>{t("Field diff")}</th><th>{t("Change (commit / merge / sync)")}</th><th>{t("Principal")}</th><th>{t("Mechanism")}</th></tr></thead>
        <tbody>{cands.map((c, i) => (
          <tr key={i}><td><label><input type="radio" name="cand" checked={pick === i} onChange={() => setPick(i)} /> {i + 1}</label></td><td>{s(c.target)}</td>
            <td>{list(c.fields).map((f, j) => <div key={j}><code>{s(f.path)}</code> {s(f.before)} → {s(f.after)}</div>)}</td>
            <td>{s(c.change_ref)}</td><td>{s(c.principal)}</td><td>{s(c.mechanism)}</td></tr>))}
          {cands.length === 0 && <tr><td colSpan={6} className="muted">{t("No candidates.")}</td></tr>}</tbody></table></div>
      {list(attribution.ruled_out).length > 0 && <><h3>{t("Ruled out")}</h3><ul>{list(attribution.ruled_out).map((r, i) => <li key={i}>{s(r.id ?? r.target)}: {s(r.reason)}</li>)}</ul></>}
      {list(attribution.missing).length > 0 && <p><strong>{t("Missing evidence")}:</strong> {list(attribution.missing).map(s).join(", ")}</p>}
      {!!attribution.question && <p className="question"><strong>{t("Question for you")}:</strong> {s(attribution.question)}</p>}
      {cands.length > 0 && (
        <div className="actions">
          <Rationale value={why} set={setWhy} />
          <Act cap="attribution" primary disabled={post.isPending || !why.trim()} onClick={() => send("confirm")}>{t("Confirm selected")}</Act>
          <Act cap="attribution" disabled={post.isPending || !why.trim()} onClick={() => send("correct")}>{t("Correct to selected")}</Act>
          <Act cap="attribution" disabled={post.isPending || !why.trim()} onClick={() => send("decline")}>{t("Decline")}</Act>
          <Locked cap="attribution" />
          <ApiState error={post.error} what={t("Attribution")} />
        </div>)}
    </section>);
}

function EvidenceDrawer({ evidence }: { evidence: Rec[] }) {
  const { t } = useSession();
  return (
    <section className="panel"><h2>{t("Evidence")}</h2>
      {evidence.map((e, i) => (
        <details key={i} className="ev"><summary><code>{s(e.alias)}</code> · {s(e.signal)} · <Badge>{s(e.adapter)}</Badge></summary>
          <dl><dt>{t("Query")}</dt><dd><code>{s(e.query)}</code></dd><dt>{t("Range")}</dt><dd>{s(e.range)}</dd><dt>{t("Result")}</dt><dd>{s(e.result_ref)}</dd>
            <dt>{t("Gaps")}</dt><dd>{s(e.gaps)}</dd><dt>{t("Raw")}</dt><dd><pre>{s(e.raw)}</pre></dd><dt>{t("Provenance")}</dt><dd>{s(e.id)}</dd></dl>
        </details>))}
      {evidence.length === 0 && <p className="muted">{t("No evidence records yet.")}</p>}
    </section>);
}

function GuardCards({ guards }: { guards: Rec[] }) {
  const { t } = useSession();
  return (
    <section className="panel"><h2>{t("Guard Proof Cards")}</h2>
      <div className="cards">{guards.map((g, i) => (
        <article key={i} className="card"><h3>{s(g.guard)}</h3><p><Badge kind={s(g.result)}>{s(g.result)}</Badge></p><p>{s(g.reason)}</p></article>))}
        {guards.length === 0 && <p className="muted">{t("No guard evaluations yet.")}</p>}</div>
    </section>);
}

/** Mesh / GitOps targets need the platform role (§7.4); display-only hint, the API decides. */
const approveCap = (plan: Rec): Cap =>
  plan.approver_role === "platform" || list(plan.actions).some((a) => /DestinationRule|VirtualService|gitops/i.test(s(a.target)))
    ? "approve_mesh" : "approve_other";

function PlanPanel({ id, plan }: { id: string; plan: Rec | null }) {
  const { t } = useSession();
  const [why, setWhy] = useState("");
  const post = useIncidentPost(id, "approvals");
  if (!plan) return <section className="panel"><h2>{t("Plan")}</h2><p className="muted">{t("No plan yet.")}</p></section>;
  const cap = approveCap(plan);
  const send = (decision: string) => post.mutate({ decision, plan_digest: plan.digest, rationale: why });
  return (
    <section className="panel"><h2>{t("Plan")} <small className="muted">{t("digest")} <code>{s(plan.digest)}</code></small></h2>
      <ol className="ladder">{list(plan.actions).map((a, i) => <li key={i}><strong>{s(a.rung)}</strong>: {s(a.description)} <small>{t("dry run")}: {s(a.dry_run)}</small></li>)}</ol>
      <div className="actions">
        <Rationale value={why} set={setWhy} />
        <Act cap={cap} primary disabled={post.isPending || !why.trim()} onClick={() => send("approve")}>{t("Approve this digest")}</Act>
        <Act cap={cap} disabled={post.isPending || !why.trim()} onClick={() => send("reject")}>{t("Reject")}</Act>
        <Act cap="plan" disabled={post.isPending || !why.trim()} onClick={() => send("escalate")}>{t("Escalate")}</Act>
        <Locked cap={cap} />
        <ApiState error={post.error} what={t("Approval")} />
      </div>
    </section>);
}

function SplitVerification({ id, v }: { id: string; v: Rec | null }) {
  const { t } = useSession();
  const [why, setWhy] = useState("");
  const post = useIncidentPost(id, "closure");
  const cell = (x: unknown) => (x == null ? <Badge kind="unknown">{t("unknown")}</Badge> : x ? <Badge kind="verified">✔ {t("yes")}</Badge> : <Badge kind="fail">✘ {t("no")}</Badge>);
  const verified = !!v && v.cause_removed === true && v.symptom_resolved === true;
  return (
    <section className="panel"><h2>{t("Split-Verification Board")}</h2>
      {v ? <table><tbody>
        <tr><th scope="row">{t("Cause removed")}</th><td>{cell(v.cause_removed)}</td></tr>
        <tr><th scope="row">{t("Symptom resolved")}</th><td>{cell(v.symptom_resolved)}</td></tr>
        <tr><th scope="row">{t("Hold")}</th><td>{s(v.hold ?? "none")}</td></tr>
        <tr><th scope="row">{t("Provenance")}</th><td>{v.simulated ? <Badge kind="SIMULATED">SIMULATED</Badge> : t("measured")}</td></tr>
      </tbody></table> : <p className="muted">{t("No verification recorded. Closure needs a verification record and a human.")}</p>}
      <div className="actions">
        <Rationale value={why} set={setWhy} />
        <Act cap="close" primary disabled={post.isPending || !verified || !why.trim()} onClick={() => post.mutate({ rationale: why })}>{t("Close incident")}</Act>
        {!verified && <small className="muted">{t("Close stays disabled until both cause and symptom are verified.")}</small>}
        <Locked cap="close" />
        <ApiState error={post.error} what={t("Closure")} />
      </div>
    </section>);
}
