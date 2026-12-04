// "My desk": a role-shaped landing page. Same real endpoints as Overview / Incidents; the role only decides which
// numbers lead, which queue is shown and which next steps are suggested. No data is derived beyond display.
import { useState, type ReactElement } from "react";
import { useQuery } from "@tanstack/react-query";
import { getJson, type CountersPreview, type SloPreview, type Tier } from "../api";
import { CAPS, ROLES, store, useSession, type Cap, type Page, type Role } from "../session";
import { ApiState, Badge, fmtMin, Kpi, num, pct, times } from "../ui";
import { Inbox, type Rec } from "./Incidents";

const RANK = ["page", "provisional_page", "watch", "low_traffic", "none"];
const rank = (d: string) => { const i = RANK.indexOf(d); return i < 0 ? RANK.length : i; };
const strongest = (tiers: Tier[] = []) => tiers.map((x) => x.decision).sort((a, b) => rank(a) - rank(b))[0] ?? "unknown";
const soonest = (tiers: Tier[] = []) => {
  const m = tiers.map((x) => x.burn_minutes_to_page ?? x.time_to_page_min).filter((v): v is number => v != null);
  return m.length ? Math.min(...m) : null;
};

const STEPS: Record<Role, [string, Page][]> = {
  sre: [["Check whether users are really burning", "overview"], ["Open the incident and read the evidence", "incidents"],
    ["Confirm or correct the proposed cause", "incidents"], ["Approve the recovery plan (non-mesh actions)", "incidents"],
    ["Check split verification, then close", "incidents"]],
  platform: [["Find plans waiting on platform approval", "incidents"], ["Read the field diff, guards and dry run", "incidents"],
    ["Approve or reject the exact plan digest", "incidents"], ["Watch platform health and the kill switch", "platform"]],
  owner: [["See whether your services are on the impact path", "home"], ["Open incidents touching your team", "incidents"],
    ["Confirm or correct the cause for your service", "incidents"]],
  manager: [["Read error budget and severity", "home"], ["See the burn-rate tiers", "overview"], ["Read the post-incident review", "learn"]],
};

export function Home({ dataset, fixtures, open }: { dataset: string; fixtures: string; open: (id: string) => void }) {
  const { role, t } = useSession();
  const advanced = dataset.startsWith("advanced/");
  const path = `/preview/${advanced ? "counters" : "slo"}?dataset=${encodeURIComponent(dataset)}&fixtures=${encodeURIComponent(fixtures)}`;
  const q = useQuery({ queryKey: [path], queryFn: () => getJson<SloPreview | CountersPreview>(path), refetchInterval: false });
  const [team, setTeamState] = useState(() => store.get("team") ?? "");
  const setTeam = (x: string) => { setTeamState(x); store.set("team", x); };
  const svc = useQuery({
    queryKey: ["/services", dataset, fixtures], enabled: role === "owner" && !advanced, refetchInterval: false,
    queryFn: () => getJson<{ services: { id: string; owner: string; edge_path?: boolean }[] }>(`/services?dataset=${encodeURIComponent(dataset)}&fixtures=${encodeURIComponent(fixtures)}`),
  });
  const mine = (svc.data?.data.services ?? []).filter((s) => s.owner === team).map((s) => s.id);

  return (
    <>
      <RoleCard />
      <section className="panel">
        <h2>{t("Right now")} <small className="muted">· {dataset}</small></h2>
        <ApiState error={q.error} what={t("Snapshot")} />
        {!q.data && !q.error && <p className="muted">{t("Loading")}…</p>}
        {q.data && (advanced ? <CountersKpis c={q.data.data as CountersPreview} /> : <SloKpis p={q.data.data as SloPreview} />)}
      </section>
      <div className="grid wide">
        <div>
          {role === "owner" && (
            <TeamImpact team={team} setTeam={setTeam} services={svc.data?.data.services ?? []} error={svc.error}
              blast={advanced ? null : (q.data?.data as SloPreview | undefined)?.blast ?? null} />)}
          {role !== "manager" && (
            <section className="panel">
              <h2>{role === "platform" ? t("Waiting on platform approval") : role === "owner" ? t("Incidents for your team") : t("Your queue")}</h2>
              <Inbox open={open} compact filter={
                role === "platform" ? (r) => String(r.approval_owner ?? "").includes("platform")
                : role === "owner" ? (r: Rec) => mine.includes(String(r.service)) : undefined} />
            </section>)}
          {role === "manager" && (
            <section className="panel">
              <h2>{t("Review and learning")}</h2>
              <p>{t("Post-incident reviews, calibration and the evidence matrix are on the Learn page.")} <a href="#learn">{t("Open Learn")} →</a></p>
            </section>)}
        </div>
        <section className="panel">
          <h2>{t("Your workflow")}</h2>
          <ol className="steps">{STEPS[role].map(([s, p], i) => <li key={i}><a href={`#${p}`}>{t(s)}</a></li>)}</ol>
        </section>
      </div>
    </>
  );
}

function RoleCard() {
  const { role, t, can } = useSession();
  const caps = Object.keys(CAPS) as Cap[];
  const yes = caps.filter(can), no = caps.filter((c) => !can(c));
  return (
    <section className={`panel role-card role-${role}`} aria-label={t("Your role")}>
      <div>
        <div className="eyebrow">{t("Signed in as (demo)")}</div>
        <h1>{t(ROLES[role].name)}</h1>
        <p>{t(ROLES[role].mission)}</p>
      </div>
      <div className="caps">
        {yes.length > 0 && <div><div className="eyebrow">{t("You can")}</div><ul>{yes.map((c) => <li key={c} className="cap yes">✔ {t(CAPS[c].label)}</li>)}</ul></div>}
        <div><div className="eyebrow">{yes.length ? t("Not your call") : t("Read-only")}</div>
          <ul>{no.map((c) => <li key={c} className="cap no">🔒 {t(CAPS[c].label)}</li>)}</ul></div>
      </div>
    </section>
  );
}

const KPIS: Record<Role, string[]> = {
  sre: ["sev", "rate", "burn", "decision", "ttp", "budget"],
  platform: ["sev", "decision", "canary", "shed", "budget"],
  owner: ["sev", "rate", "decision", "path"],
  manager: ["budget", "sev", "decision", "burn"],
};

function SloKpis({ p }: { p: SloPreview }) {
  const { role, t } = useSession();
  const decision = strongest(p.tiers);
  const all: Record<string, ReactElement> = {
    sev: <Kpi key="sev" label={t("Severity")} kind={p.severity.level} value={p.severity.level}
      sub={p.severity.provisional ? <Badge kind="PROVISIONAL">{t("PROVISIONAL")}</Badge> : p.severity.reason} />,
    rate: <Kpi key="rate" label={t("User-visible error rate")} value={pct(p.slo.error_rate, 2)}
      sub={<>{num(p.slo.eligible_errors)} / {num(p.slo.eligible)} · {t("dashboard")} {pct(p.slo.raw_error_rate, 2)}</>} />,
    burn: <Kpi key="burn" label={t("Burn rate")} value={times(p.slo.burn)} sub={`${t("objective")} ${pct(p.slo.objective, 2)}`} />,
    decision: <Kpi key="decision" label={t("Paging decision")} kind={decision} value={decision} sub={t("strongest of 4 tiers")} />,
    ttp: <Kpi key="ttp" label={t("Time to page")} value={fmtMin(soonest(p.tiers))} />,
    budget: <Kpi key="budget" label={t("30-day budget consumed")} kind={p.budget.consumed_fraction >= 1 ? "fail" : p.budget.consumed_fraction >= 0.5 ? "watch" : undefined}
      value={pct(p.budget.consumed_fraction, 1)}
      sub={<><Meter v={p.budget.consumed_fraction} />{p.budget.estimated && <Badge kind="ESTIMATED">{t("ESTIMATED")}</Badge>}</>} />,
    canary: <Kpi key="canary" label={t("Canary failing")} value={p.slo.canary_failure_rate == null ? t("no canary traffic") : pct(p.slo.canary_failure_rate, 1)} />,
    shed: <Kpi key="shed" label={t("Shed rate")} value={pct(p.slo.shed_rate, 1)} />,
    path: <Kpi key="path" label={t("Impact path")} value={p.blast.services.join(" → ") || t("none")} />,
  };
  return <div className="kpis">{KPIS[role].map((k) => all[k])}</div>;
}

function CountersKpis({ c }: { c: CountersPreview }) {
  const { t } = useSession();
  const a = strongest(c.availability?.tiers), l = strongest(c.latency.tiers);
  return (
    <div className="kpis">
      <Kpi label={t("Severity")} kind={c.severity.level} value={c.severity.level} sub={c.severity.reason} />
      <Kpi label={t("Availability decision")} kind={a} value={c.availability ? a : t("unknown")} />
      <Kpi label={t("Latency decision")} kind={l} value={c.latency.validity.valid ? l : t("invalid data")} />
      <Kpi label={t("No-data alert")} kind={c.no_data.firing ? "DEGRADED" : undefined} value={c.no_data.firing ? t("firing") : t("clear")} />
    </div>
  );
}

function Meter({ v }: { v: number }) {
  return <span className="meter" role="img" aria-label={pct(v, 1)}><span style={{ width: `${Math.min(100, v * 100)}%` }} /></span>;
}

function TeamImpact({ team, setTeam, services, error, blast }: {
  team: string; setTeam: (t: string) => void; services: { id: string; owner: string; edge_path?: boolean }[];
  error: unknown; blast: SloPreview["blast"] | null }) {
  const { t } = useSession();
  const teams = [...new Set(services.map((s) => s.owner))].sort();
  const mine = services.filter((s) => s.owner === team);
  return (
    <section className="panel">
      <h2>{t("Your services")}</h2>
      <ApiState error={error} what={t("Service directory")} />
      <label>{t("Team")} <select value={team} onChange={(e) => setTeam(e.target.value)}>
        <option value="">{t("choose…")}</option>{teams.map((x) => <option key={x}>{x}</option>)}</select></label>
      {!blast && <p className="muted">{t("Impact per service is shown for the 5-minute datasets.")}</p>}
      {team && blast && (
        <table><thead><tr><th>{t("Service")}</th><th>{t("On edge path")}</th><th>{t("Failure observed here")}</th><th>{t("User impact flows through")}</th></tr></thead>
          <tbody>{mine.map((s) => (
            <tr key={s.id}><td><code>{s.id}</code></td><td>{s.edge_path ? t("yes") : t("no")}</td>
              <td>{blast.failure_observed_at.includes(s.id) ? <Badge kind="fail">{t("yes")}</Badge> : t("no")}</td>
              <td>{blast.services.includes(s.id) ? <Badge kind="watch">{t("yes")}</Badge> : t("no")}</td></tr>))}
            {mine.length === 0 && <tr><td colSpan={4}>{t("No services for this team in this dataset.")}</td></tr>}</tbody></table>)}
      <p className="muted"><small>{t("Impact follows the service graph toward the edge only; sharing an owner or namespace never widens it.")}</small></p>
    </section>
  );
}
