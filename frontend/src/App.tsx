// App shell (plan.md §13): hash routes, shared dataset / fixture set, demo identity (D21) with role-shaped navigation,
// optional Bangla, and the platform strip (API state, serving instance, last refresh, kill switch) on every page.
import { useEffect, useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { getJson, postJson, type Datasets } from "./api";
import { Home } from "./pages/Home";
import { Overview } from "./pages/Overview";
import { IncidentDetail, Inbox } from "./pages/Incidents";
import { Agent, Learn, Platform, Replay, SloConfig } from "./pages/Other";
import { makeSession, PAGE_LABEL, PAGES, ROLES, SessionCtx, store, useSession, type Lang, type Page, type Role } from "./session";
import { ApiState, Badge, Time } from "./ui";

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
  const [page, incident] = hash.split("/") as [Page, string | undefined];
  const [dataset, setDataset] = useState("corrected/A");
  const [fixtures, setFixtures] = useState("official");
  const [role, setRoleState] = useState<Role>(() => { const r = store.get("role"); return isRole(r) ? r : "sre"; });
  const [lang, setLangState] = useState<Lang>(() => (store.get("lang") === "bn" ? "bn" : "en"));
  const session = useMemo(() => makeSession(role, lang), [role, lang]);
  const { t } = session;

  const setRole = (r: Role) => { setRoleState(r); store.set("role", r); go("home"); };
  const setLang = (l: Lang) => { setLangState(l); store.set("lang", l); };
  useEffect(() => { document.documentElement.lang = lang; }, [lang]);

  const health = useQuery({ queryKey: ["/healthz"], queryFn: () => getJson<{ status: string; instance: string }>("/healthz") });
  const ds = useQuery({ queryKey: ["/datasets", fixtures], queryFn: () => getJson<Datasets>(`/datasets?fixtures=${fixtures}`), refetchInterval: false });
  const primary = ROLES[role].nav;
  const more = PAGES.filter((p) => !primary.includes(p));
  const known = (PAGES as readonly string[]).includes(page);
  const showPickers = page === "home" || page === "overview" || page === "slo";

  return (
    <SessionCtx.Provider value={session}>
      <a className="skip" href="#main">{t("Skip to content")}</a>
      <header className="top">
        <a className="brand" href="#home"><span className="leaf" aria-hidden="true">◆</span> CHA-BAGAN <b>OPS AI</b></a>
        <div className="status" aria-label={t("Platform status")}>
          <span className={`pill ${health.isError ? "bad" : health.data ? "ok" : ""}`}>
            API {health.isError ? t("UNREACHABLE") : health.data ? t("ok") : "…"}</span>
          <span className="pill">{t("instance")} <code>{health.data?.instance ?? "?"}</code></span>
          <span className="pill">{t("refreshed")} {health.data ? <Time iso={health.data.at} /> : "—"}</span>
          <KillSwitch />
        </div>
        <div className="who">
          <label>{t("Role")} <select value={role} onChange={(e) => setRole(e.target.value as Role)}>
            {(Object.keys(ROLES) as Role[]).map((r) => <option key={r} value={r}>{t(ROLES[r].name)}</option>)}</select></label>
          <div className="seg" role="group" aria-label={t("Language")}>
            <button aria-pressed={lang === "en"} onClick={() => setLang("en")}>EN</button>
            <button aria-pressed={lang === "bn"} onClick={() => setLang("bn")} lang="bn">বাংলা</button>
          </div>
        </div>
      </header>
      <div className="layout">
        <nav aria-label={t("Pages")} className="side">
          {primary.map((p) => <NavLink key={p} p={p} current={page} />)}
          {more.length > 0 && <><div className="nav-group">{t("More")}</div>{more.map((p) => <NavLink key={p} p={p} current={page} minor />)}</>}
        </nav>
        <main id="main" tabIndex={-1}>
          {showPickers && (
            <div className="pickers">
              <label>{t("Fixture set")} <select value={fixtures} onChange={(e) => setFixtures(e.target.value)}>
                {(ds.data?.data.fixture_sets ?? ["official"]).map((f) => <option key={f}>{f}</option>)}</select></label>
              <label>{t("Dataset")} <select value={dataset} onChange={(e) => setDataset(e.target.value)}>
                {(ds.data?.data.datasets ?? [dataset]).map((d) => <option key={d}>{d}</option>)}</select></label>
            </div>)}
          <ApiState error={ds.error} what={t("Datasets")} />
          {page === "home" && <Home dataset={dataset} fixtures={fixtures} open={(id) => go(`incidents/${id}`)} />}
          {page === "overview" && <Overview dataset={dataset} fixtures={fixtures} />}
          {page === "incidents" && (incident ? <IncidentDetail id={incident} /> : <Inbox open={(id) => go(`incidents/${id}`)} />)}
          {page === "agent" && <Agent incident={incident ?? null} />}
          {page === "replay" && <Replay fixtures={fixtures} setFixtures={setFixtures} dataset={dataset} setDataset={setDataset} />}
          {page === "slo" && <SloConfig dataset={dataset} fixtures={fixtures} />}
          {page === "platform" && <Platform />}
          {page === "learn" && <Learn />}
          {!known && <p>{t("Unknown page.")} <a href="#home">{t("Go to My desk")}</a></p>}
        </main>
      </div>
    </SessionCtx.Provider>
  );
}

function NavLink({ p, current, minor }: { p: Page; current: string; minor?: boolean }) {
  const { t } = useSession();
  return <a href={`#${p}`} className={minor ? "minor" : undefined} aria-current={current === p ? "page" : undefined}>{t(PAGE_LABEL[p])}</a>;
}

function KillSwitch() {
  const { t, can, why, identity } = useSession();
  const qc = useQueryClient();
  const status = useQuery({ queryKey: ["/platform/status"], queryFn: () => getJson<{ kill_switch?: boolean }>("/platform/status"), retry: false });
  const flip = useMutation({
    mutationFn: (on: boolean) => postJson("/control/kill-switch", { on, rationale: "operator toggle from UI" }, identity),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["/platform/status"] }),
  });
  const on = status.data?.data.kill_switch;
  const allowed = can("control");
  return (
    <span className={`pill kill ${on ? "on" : ""}`}>
      {t("Kill switch")}: {on == null ? <Badge kind="UNAVAILABLE">{t("unknown")}</Badge> : on ? <Badge kind="ON">{t("ON")}</Badge> : t("off")}{" "}
      {allowed
        ? <button onClick={() => flip.mutate(!on)} disabled={flip.isPending}>{on ? t("turn off") : t("turn on")}</button>
        : <small title={why("control")}>🔒 {t("read-only")}</small>}
      {flip.error && <ApiState error={flip.error} what={t("Kill switch")} />}
    </span>
  );
}
