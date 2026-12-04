// Command center: start a scenario replay, watch the pipeline turn it into an incident, and see what needs a human.
// Every number comes from a real endpoint (/runs, /incidents, /calibration, /platform/status); nothing is invented.
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { getJson, type Datasets, type InboxItem, type Rec, type RunRow } from "../api";
import { useSession } from "../session";
import { Act, ago, ApiState, Badge, Kpi, Locked, useSend } from "../ui";
import { Inbox, nextActor } from "./Incident";

const GROUPS: [string, string, (d: string) => boolean][] = [
  ["corrected", "Part I · corrected reading (default)", (d) => d.startsWith("corrected/")],
  ["advanced", "Part II · advanced scenarios", (d) => /^advanced\/[I-Q]$/.test(d)],
  ["variants", "Part II · variants", (d) => d.startsWith("advanced/variants/")],
  ["legacy", "Part I · legacy reading (labelled)", (d) => /^[A-H]$/.test(d)],
];

export function Command({ datasets, open }: { datasets?: Datasets; open: (id: string) => void }) {
  const { t, role } = useSession();
  const inc = useQuery({ queryKey: ["/incidents"], queryFn: () => getJson<{ items: InboxItem[] }>("/incidents?limit=500"), refetchInterval: 3000 });
  const cal = useQuery({ queryKey: ["/calibration"], queryFn: () => getJson<Rec>("/calibration"), refetchInterval: 15000 });
  const items = inc.data?.data.items ?? [];
  const openItems = items.filter((i) => !["RESOLVED"].includes(i.status));
  const mine = items.filter((i) => nextActor(i.status, i.approval_owner).includes(role));
  const prec = cal.data?.data.attribution_precision;
  return (
    <>
      <section className="hero panel">
        <div>
          <h1>{t("Is it really burning, why, and what is safe to do?")}</h1>
          <p className="muted">{t("Run a scenario: the worker replays its telemetry, measures the user-visible SLO, correlates metrics, logs, traces and changes, asks a real LLM for a fenced attribution, and opens an incident that waits for a human. Every action passes the guard chain in code.")}</p>
          <ol className="start-here" aria-label={t("Start here")}>
            <li><strong>{t("Run")}</strong> {t("a scenario below (try corrected/A first).")}</li>
            <li><strong>{t("Open")}</strong> {t("the incident when it is ready.")}</li>
            <li><strong>{t("Follow the Next step card")}</strong>: {t("it says what to decide and which role decides; a locked button offers to switch role.")}</li>
          </ol>
        </div>
        <ol className="flow" aria-label={t("Pipeline")}>
          {["Observe", "Correlate", "Attribute (LLM)", "Human confirm", "Plan + guards", "Approve", "Act", "Verify", "Close"].map((s) => <li key={s}>{t(s)}</li>)}
        </ol>
      </section>
      <div className="kpis">
        <Kpi label={t("Open incidents")} value={inc.data ? openItems.length : "…"} sub={`${items.length} ${t("total")}`} kind={openItems.some((i) => i.severity === "SEV-1") ? "SEV-1" : undefined} />
        <Kpi label={t("Waiting on you")} value={inc.data ? mine.length : "…"} sub={t("for your current role")} kind={mine.length ? "watch" : undefined} />
        <Kpi label={t("Escalated")} value={inc.data ? items.filter((i) => i.status === "ESCALATED").length : "…"} kind={items.some((i) => i.status === "ESCALATED") ? "fail" : undefined} />
        <Kpi label={t("Resolved (verified + human close)")} value={inc.data ? items.filter((i) => i.status === "RESOLVED").length : "…"} kind={items.some((i) => i.status === "RESOLVED") ? "ok" : undefined} />
        <Kpi label={t("AI attribution precision")} value={prec?.value == null ? "—" : `${Math.round(prec.value * 100)}%`}
          sub={prec ? `${prec.numerator}/${prec.denominator} ${t("human-reviewed (local)")}` : ""} />
      </div>
      <div className="grid wide">
        <Launcher datasets={datasets} open={open} />
        <section className="panel">
          <h2>{t("Waiting on you")} <small className="muted">· {t("next human step by role")}</small></h2>
          <ApiState error={inc.error} what={t("Incidents")} />
          <Inbox open={open} compact filter={(i) => nextActor(i.status, i.approval_owner).includes(role)} empty={t("Nothing needs your role right now.")} />
          <p><a href="#incidents">{t("All incidents")} →</a></p>
        </section>
      </div>
    </>
  );
}

function Launcher({ datasets, open }: { datasets?: Datasets; open: (id: string) => void }) {
  const { t } = useSession();
  const [group, setGroup] = useState("corrected");
  const runs = useQuery({ queryKey: ["/runs"], queryFn: () => getJson<{ runs: RunRow[] }>("/runs?limit=8"), refetchInterval: 2000 });
  const start = useSend("/runs", ["/runs", "/incidents"]);
  const all = datasets?.datasets ?? [];
  const pred = GROUPS.find((g) => g[0] === group)?.[2] ?? (() => true);
  const shown = all.filter(pred);
  const mineId = (start.data?.data as Rec | undefined)?.run_id as string | undefined;
  const mine = mineId ? (runs.data?.data.runs ?? []).find((r) => r.run_id === mineId) : undefined;
  return (
    <section className="panel">
      <h2>{t("Run a scenario")} <small className="muted">· {t("replay organizer fixtures")}</small></h2>
      {mineId && (
        <div className={`run-banner ${mine?.stage === "done" ? "ready" : ""}`} role="status">
          {mine?.stage === "done" && mine.incident_id
            ? <><span>✔ <code>{mine.dataset}</code> {t("is ready: an incident is waiting for you.")}</span>
              <button className="primary" onClick={() => open(mine.incident_id!)}>{t("Open incident")} {mine.incident_id} →</button></>
            : mine?.stage === "failed" ? <span>✘ <code>{mine.dataset}</code> {t("failed; see Recent runs.")}</span>
            : <span>⟳ <code>{mine?.dataset ?? "…"}</code> {t("replaying telemetry, correlating evidence and asking the model. This takes about 10–40 s.")}</span>}
        </div>)}
      <div className="chips" role="group" aria-label={t("Scenario group")}>
        {GROUPS.map(([k, label]) => <button key={k} aria-pressed={group === k} onClick={() => setGroup(k)}>{t(label)}</button>)}
      </div>
      <ul className="scenarios">
        {shown.map((d) => (
          <li key={d}>
            <div><code>{d.replace("advanced/variants/", "variant/")}</code> <span className="muted">{datasets?.titles?.[d] ?? ""}</span></div>
            <Act cap="replay" onClick={() => start.mutate({ body: { source: "fixture", dataset: d } })} disabled={start.isPending}>▶ {t("Run")}</Act>
          </li>))}
        {shown.length === 0 && <li className="muted">{t("Loading datasets…")}</li>}
      </ul>
      <Locked cap="replay" />
      <ApiState error={start.error} what={t("Start run")} />
      <h3>{t("Recent runs")}</h3>
      <ApiState error={runs.error} what={t("Runs")} />
      <table className="rows compact"><tbody>
        {(runs.data?.data.runs ?? []).map((r) => (
          <tr key={r.run_id}>
            <td><code>{r.dataset}</code></td>
            <td><Badge kind={r.stage === "failed" ? "fail" : r.stage}>{r.stage === "running" ? `⟳ ${t("running")}` : t(r.stage)}</Badge></td>
            <td className="muted">{ago(r.started_at)}</td>
            <td>{r.incident_id && r.stage === "done" ? <button onClick={() => open(r.incident_id!)}>{r.incident_id} →</button> : null}</td>
          </tr>))}
        {runs.data && runs.data.data.runs.length === 0 && <tr><td className="muted">{t("No runs yet. Pick a scenario above.")}</td></tr>}
      </tbody></table>
    </section>
  );
}
