// Command center: the one screen an on-call person opens first. Three things only: what needs you now, a line to ask
// Cha, and a compact replay launcher with your tasks. Every number is from a real endpoint (/incidents, /runs, /tasks).
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { getJson, INCIDENTS, type Datasets, type InboxItem, type Rec, type RunRow } from "../api";
import { ROLES, store, useSession } from "../session";
import { Act, ago, ApiState, Badge, Locked, useSend } from "../ui";
import { TaskRow } from "./Chat";
import { nextActor } from "./Incident";

const GROUPS: [string, (d: string) => boolean][] = [
  ["Corrected (default)", (d) => d.startsWith("corrected/")],
  ["Advanced", (d) => /^advanced\/[I-Q]$/.test(d)],
  ["Variants", (d) => d.startsWith("advanced/variants/")],
  ["Legacy (labelled)", (d) => /^[A-H]$/.test(d)],
  ["Your scenarios", (d) => d.startsWith("custom/")],
];

function greeting() {
  const h = Number(new Intl.DateTimeFormat("en-GB", { timeZone: "Asia/Dhaka", hour: "numeric", hour12: false }).format(new Date()));
  return h < 5 ? "Working late" : h < 12 ? "Good morning" : h < 17 ? "Good afternoon" : "Good evening";
}

export function Command({ datasets, open }: { datasets?: Datasets; open: (id: string) => void }) {
  const { t, role } = useSession();
  const inc = useQuery({ queryKey: [INCIDENTS], queryFn: () => getJson<{ items: InboxItem[] }>(INCIDENTS), refetchInterval: 3000 });
  const items = inc.data?.data.items ?? [];
  const mine = items.filter((i) => nextActor(i.status, i.approval_owner).includes(role));
  const openN = items.filter((i) => i.status !== "RESOLVED").length;
  const esc = items.filter((i) => i.status === "ESCALATED").length;
  const first = ROLES[role].user.split(".")[0].replace(/^./, (c) => c.toUpperCase());
  return (
    <div className="home">
      <header className="home-head">
        <h1>{t(greeting())}, {first}</h1>
        <p className="muted">{t(ROLES[role].name)}{inc.data && <> · {openN} {t("open")} · {esc} {t("escalated")} · {mine.length} {t("waiting on you")}</>}</p>
      </header>
      <div className="home-grid">
        <section className="panel needs">
          <div className="panel-head"><h2>{t("Needs you")}</h2>{mine.length > 0 && <a href="#incidents">{t("All incidents")} →</a>}</div>
          <ApiState error={inc.error} what={t("Incidents")} />
          {inc.data && mine.length === 0 && <p className="all-clear">✓ {t("All clear. Nothing is waiting on your role.")}</p>}
          <ul className="needs-list">
            {mine.slice(0, 7).map((i) => (
              <li key={i.incident_id}>
                <button onClick={() => open(i.incident_id)}>
                  <span className={`sevdot s-${(i.severity ?? "").replace("SEV-", "")}`} aria-hidden="true" />
                  <span className="n-id">{i.incident_id}</span>
                  <Badge kind={i.status}>{i.status.replace(/_/g, " ")}</Badge>
                  <span className="n-what">{i.cause?.target ?? i.service}</span>
                  <span className="n-age">{ago(i.opened_at)}</span>
                </button>
              </li>))}
          </ul>
          {mine.length > 7 && <p className="muted small">+{mine.length - 7} {t("more")} · <a href="#incidents">{t("see all")}</a></p>}
        </section>
        <div className="home-side">
          <AskCha />
          <Launcher datasets={datasets} open={open} />
          <MyTasks />
        </div>
      </div>
    </div>
  );
}

/** One line to Cha: opens the DM and sends the question there (the chat page posts it). */
function AskCha() {
  const { t, identity } = useSession();
  const [q, setQ] = useState("");
  const me = identity["X-Demo-User"];
  const key = `dm:${[me, "cha"].sort().join("+")}`;
  const go = (text: string) => { if (!text.trim()) return; store.set(`chat:queue:${key}`, text.trim()); window.location.hash = `chat/${key}`; };
  return (
    <section className="panel ask">
      <label className="ask-label" htmlFor="ask-cha">✦ {t("Ask Cha")}</label>
      <form onSubmit={(e) => { e.preventDefault(); go(q); }} className="ask-row">
        <input id="ask-cha" value={q} onChange={(e) => setQ(e.target.value)} placeholder={t("What is burning and what do I do first?")} />
        <button className="primary" disabled={!q.trim()}>{t("Ask")}</button>
      </form>
      <div className="ask-chips">{["/brief", "/mine", "/status"].map((c) => <button key={c} type="button" className="chip-s" onClick={() => go(c)}>{c}</button>)}</div>
    </section>
  );
}

function Launcher({ datasets, open }: { datasets?: Datasets; open: (id: string) => void }) {
  const { t } = useSession();
  const all = datasets?.datasets ?? [];
  const [pick, setPick] = useState("");
  const runs = useQuery({ queryKey: ["/runs"], queryFn: () => getJson<{ runs: RunRow[] }>("/runs?limit=5"), refetchInterval: 3000 });
  const start = useSend("/runs", ["/runs", INCIDENTS]);
  const chosen = pick || all.find((d) => d.startsWith("corrected/")) || all[0] || "";
  const mineId = (start.data?.data as Rec | undefined)?.run_id as string | undefined;
  const recent = runs.data?.data.runs ?? [];
  const mine = mineId ? recent.find((r) => r.run_id === mineId) : undefined;
  return (
    <section className="panel">
      <div className="panel-head"><h2>{t("Start a replay")}</h2><a href="#scenarios">+ {t("New scenario")}</a></div>
      <div className="launch-row">
        <select value={chosen} onChange={(e) => setPick(e.target.value)} aria-label={t("Scenario")}>
          {GROUPS.map(([label, f]) => {
            const ds = all.filter(f);
            return ds.length ? <optgroup key={label} label={t(label)}>{ds.map((d) => <option key={d} value={d}>{d.replace("advanced/variants/", "variant/")}{datasets?.titles?.[d] ? ` — ${datasets.titles[d]}` : ""}</option>)}</optgroup> : null;
          })}
        </select>
        <Act cap="replay" primary disabled={!chosen || start.isPending} onClick={() => start.mutate({ body: { source: "fixture", dataset: chosen } })}>▶ {t("Run")}</Act>
      </div>
      <Locked cap="replay" />
      <ApiState error={start.error} what={t("Start run")} />
      {mineId && <div className={`run-banner ${mine?.stage === "done" ? "ready" : mine?.stage === "failed" ? "failed" : ""}`} role="status">
        {mine?.stage === "done" && mine.incident_id
          ? <><span>✔ {t("Ready")}</span><button className="primary small" onClick={() => open(mine.incident_id!)}>{mine.incident_id} →</button></>
          : mine?.stage === "failed" ? <span>✘ {t("Run failed")}</span>
          : <span><span className="spin" aria-hidden="true" /> {t("Replaying and asking the model (10–40 s)…")}</span>}
      </div>}
      {!mineId && recent[0] && <p className="muted small last-run">{t("Last run")}: <code>{recent[0].dataset}</code> · {t(recent[0].stage)} · {ago(recent[0].started_at)}
        {recent[0].incident_id && recent[0].stage === "done" && <> · <button className="link" onClick={() => open(recent[0].incident_id!)}>{recent[0].incident_id}</button></>}</p>}
    </section>
  );
}

function MyTasks() {
  const { t, identity } = useSession();
  const me = identity["X-Demo-User"];
  const q = useQuery({ queryKey: ["/tasks"], queryFn: () => getJson<{ tasks: Rec[]; users: Rec[] }>("/tasks"), refetchInterval: 5000 });
  const mine = (q.data?.data.tasks ?? []).filter((x) => x.assignee === me && x.status !== "done");
  return (
    <section className="panel">
      <div className="panel-head"><h2>{t("My tasks")}</h2><a href="#board">{t("Board")} →</a></div>
      <ApiState error={q.error} what={t("Tasks")} />
      <ul className="side-tasks">{mine.slice(0, 4).map((x) => <TaskRow key={x.task_id} task={x} users={(q.data?.data.users ?? []) as never} />)}</ul>
      {q.data && mine.length === 0 && <p className="muted small">{t("Nothing assigned to you.")}</p>}
    </section>
  );
}
