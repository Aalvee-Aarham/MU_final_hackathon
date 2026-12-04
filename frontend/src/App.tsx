// App shell (plan.md §13): hash routes, demo identity (D21) with role-shaped navigation, optional Bangla, and a live
// platform strip (serving instance, worker heartbeat, LLM chain, open incidents, kill switch) on every page.
import { useEffect, useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { getJson, setIdentity, type Datasets, type Rec } from "./api";
import { Command } from "./pages/Command";
import { Overview } from "./pages/Overview";
import { IncidentDetail, Inbox } from "./pages/Incident";
import { AgentPage } from "./pages/AgentPage";
import { ChatPage } from "./pages/Chat";
import { Learn, Platform, SloConfig } from "./pages/Other";
import { makeSession, PAGE_ICON, PAGE_LABEL, PAGES, ROLES, SessionCtx, store, useSession, type Lang, type Page, type Role } from "./session";
import { Badge, useSend } from "./ui";

function useHash(): [string, (h: string) => void] {
  const [h, setH] = useState(() => window.location.hash.slice(1) || "home");
  useEffect(() => {
    const on = () => setH(window.location.hash.slice(1) || "home");
    window.addEventListener("hashchange", on);
    return () => window.removeEventListener("hashchange", on);
  }, []);
  return [h, (x) => { window.location.hash = x; }];
}

const isRole = (r: string | null): r is Role => !!r && r in ROLES;

export function App() {
  const [hash, go] = useHash();
  const [rawPage, param, sub] = hash.split("/") as [string, string | undefined, string | undefined];
  const page = (rawPage === "replay" ? "home" : rawPage) as Page;
  const [dataset, setDataset] = useState(() => store.get("dataset") ?? "corrected/A");
  const [fixtures, setFixtures] = useState("official");
  const [role, setRoleState] = useState<Role>(() => { const r = store.get("role"); return isRole(r) ? r : "sre"; });
  const [lang, setLangState] = useState<Lang>(() => (store.get("lang") === "bn" ? "bn" : "en"));
  const setRole = (r: Role) => { setRoleState(r); store.set("role", r); };
  const session = useMemo(() => { const s = makeSession(role, lang); setIdentity(s.identity); return { ...s, setRole }; }, [role, lang]); // eslint-disable-line react-hooks/exhaustive-deps
  const { t } = session;
  const pick = (d: string) => { setDataset(d); store.set("dataset", d); };
  const setLang = (l: Lang) => { setLangState(l); store.set("lang", l); };
  useEffect(() => { document.documentElement.lang = lang; }, [lang]);

  const ds = useQuery({ queryKey: ["/datasets", fixtures], queryFn: () => getJson<Datasets>(`/datasets?fixtures=${fixtures}`), refetchInterval: false });
  const known = (PAGES as readonly string[]).includes(page);
  const nav = ROLES[role].nav;

  return (
    <SessionCtx.Provider value={session}>
      <a className="skip" href="#main">{t("Skip to content")}</a>
      <header className="top">
        <a className="brand" href="#home"><span className="leaf" aria-hidden="true">❖</span> CHA-BAGAN <b>OPS AI</b></a>
        <StatusStrip />
        <div className="who">
          <label className="role-pick"><span className="sr">{t("Role")}</span>
            <select value={role} onChange={(e) => setRole(e.target.value as Role)} title={t(ROLES[role].mission)}>
              {(Object.keys(ROLES) as Role[]).map((r) => <option key={r} value={r}>{t(ROLES[r].name)}</option>)}</select></label>
          <div className="seg" role="group" aria-label={t("Language")}>
            <button aria-pressed={lang === "en"} onClick={() => setLang("en")}>EN</button>
            <button aria-pressed={lang === "bn"} onClick={() => setLang("bn")} lang="bn">বাংলা</button>
          </div>
        </div>
      </header>
      <div className="layout">
        <nav aria-label={t("Pages")} className="side">
          {nav.map((p) => (
            <a key={p} href={`#${p}`} aria-current={page === p ? "page" : undefined}>
              <span className="ico" aria-hidden="true">{PAGE_ICON[p]}</span>{t(PAGE_LABEL[p])}</a>))}
          <div className="side-note">
            <div className="eyebrow">{t("Signed in as (demo)")}</div>
            <strong>{t(ROLES[role].name)}</strong>
            <p>{t(ROLES[role].mission)}</p>
          </div>
        </nav>
        <main id="main" tabIndex={-1}>
          {page === "home" && <Command datasets={ds.data?.data} open={(id) => go(`incidents/${id}`)} />}
          {page === "incidents" && (param ? <IncidentDetail key={param} id={param} initialTab={sub} /> : <Inbox open={(id) => go(`incidents/${id}`)} />)}
          {page === "overview" && (
            <>
              <DatasetPicker ds={ds.data?.data} dataset={dataset} pick={pick} fixtures={fixtures} setFixtures={setFixtures} />
              <Overview dataset={dataset} fixtures={fixtures} />
            </>)}
          {page === "agent" && <AgentPage incident={param ?? null} />}
          {page === "slo" && <SloConfig dataset={dataset} fixtures={fixtures} />}
          {page === "platform" && <Platform />}
          {page === "learn" && <Learn />}
          {page === "chat" && <ChatPage />}
          {!known && <p>{t("Unknown page.")} <a href="#home">{t("Go to Command center")}</a></p>}
        </main>
      </div>
    </SessionCtx.Provider>
  );
}

function DatasetPicker({ ds, dataset, pick, fixtures, setFixtures }: {
  ds?: Datasets; dataset: string; pick: (d: string) => void; fixtures: string; setFixtures: (f: string) => void }) {
  const { t } = useSession();
  return (
    <div className="pickers panel">
      <label>{t("Dataset")} <select value={dataset} onChange={(e) => pick(e.target.value)}>
        {(ds?.datasets ?? [dataset]).map((d) => <option key={d} value={d}>{d}{ds?.titles?.[d] ? ` — ${ds.titles[d]}` : ""}</option>)}</select></label>
      <label>{t("Fixture set")} <select value={fixtures} onChange={(e) => setFixtures(e.target.value)}>
        {(ds?.fixture_sets ?? ["official"]).map((f) => <option key={f}>{f}</option>)}</select></label>
      <small className="muted">{t("Stateless preview of the SLO math on the chosen dataset (nothing is persisted).")}</small>
    </div>
  );
}

function StatusStrip() {
  const { t, can, why } = useSession();
  const st = useQuery({ queryKey: ["/platform/status"], queryFn: () => getJson<Rec>("/platform/status"), retry: false, refetchInterval: 4000 });
  const flip = useSend("/control/kill-switch", ["/platform/status"]);
  const p = st.data?.data;
  const worker = p?.worker;
  const chain: Rec[] = p?.llm?.chain ?? [];
  const killOn = p?.kill_switch === true;
  const [arm, setArm] = useState(false); // two-step: the switch affects every incident, so confirm before flipping
  const flipNow = () => { setArm(false); flip.mutate({ body: { on: !killOn, rationale: "operator toggle from UI" } }); };
  return (
    <div className="status" aria-label={t("Platform status")}>
      <span className={`pill ${st.isError ? "bad" : p ? "ok" : ""}`} title={t("Serving API instance (X-Instance-Id), behind the load balancer")}>
        API {st.isError ? t("UNREACHABLE") : <code>{st.data?.instance ?? p?.instance ?? "…"}</code>}</span>
      <span className={`pill ${worker?.alive ? "ok" : worker ? "bad" : ""}`} title={t("Worker heartbeat")}>
        {t("worker")} {worker ? (worker.alive ? `${Math.round(worker.age_s)}s` : t("STALLED")) : "…"}</span>
      <span className={`pill ${chain.length ? "ok" : "warn"}`} title={chain.map((c) => `${c.model} (${c.keys} keys)`).join(" → ") || t("no LLM configured")}>
        LLM {chain.length ? <code>{String(chain[0].model).split("/").pop()}</code> : t("rules only")}</span>
      {(p?.alerts?.length ?? 0) > 0 && <span className="pill bad">{p?.alerts.length} {t("alerts")}</span>}
      <span className={`pill kill ${killOn ? "on" : ""}`}>
        {t("Kill switch")} {killOn ? <Badge kind="ON">{t("ON")}</Badge> : t("off")}
        {!can("control") ? <small title={why("control")}>🔒</small>
          : !arm ? <button onClick={() => setArm(true)} disabled={flip.isPending}>{killOn ? t("turn off") : t("turn on")}</button>
          : <span className="confirm" role="alertdialog" aria-label={t("Confirm kill switch")}>
              {killOn ? t("Resume agent actions?") : t("Stop all agent actions?")}
              <button className="danger" onClick={flipNow}>{killOn ? t("Yes, turn off") : t("Yes, stop all")}</button>
              <button onClick={() => setArm(false)}>{t("Cancel")}</button></span>}
      </span>
      <ShadowPill />
    </div>
  );
}

/** Shadow mode (roadmap #4): the agent proposes and humans decide as usual, but no effect is applied anywhere. */
function ShadowPill() {
  const { t, can, why } = useSession();
  const ctl = useQuery({ queryKey: ["/control"], queryFn: () => getJson<Rec>("/control"), retry: false, refetchInterval: 4000 });
  const flip = useSend("/control/flags", ["/control", "/platform/status"]);
  const on = ctl.data?.data?.control?.shadow_mode?.value?.value === true;
  return (
    <span className={`pill ${on ? "warn" : ""}`} title={t("Shadow mode: investigate and propose, never apply. See GET /shadow/report.")}>
      {t("Shadow")} {on ? <Badge kind="ON">{t("ON")}</Badge> : t("off")}
      {!can("control") ? <small title={why("control")}>🔒</small>
        : <button onClick={() => flip.mutate({ body: { flag: "shadow_mode", value: !on } })} disabled={flip.isPending || ctl.isError}>
            {on ? t("turn off") : t("turn on")}</button>}
    </span>
  );
}
