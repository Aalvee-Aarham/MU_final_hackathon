// App shell (plan.md §13): hash routes, demo identity (D21) with role-shaped navigation, optional Bangla, and a live
// platform status (serving instance, worker heartbeat, LLM chain, alerts, kill switch, shadow mode) on every page.
// The header stays quiet: one health summary that opens into detail, one always-reachable kill switch, one user menu.
import { useEffect, useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { getJson, INCIDENTS, setIdentity, type Datasets, type InboxItem, type Rec } from "./api";
import { Command } from "./pages/Command";
import { Overview } from "./pages/Overview";
import { IncidentDetail, Inbox, nextActor } from "./pages/Incident";
import { AgentPage } from "./pages/AgentPage";
import { ChatPage, DIR, type Dir } from "./pages/Chat";
import { Board } from "./pages/Board";
import { Scenarios } from "./pages/Scenarios";
import { Learn, Platform, SloConfig } from "./pages/Other";
import { makeSession, NAV_GROUPS, PAGE_LABEL, PAGES, ROLES, SessionCtx, store, useSession, type Lang, type Page, type Role } from "./session";
import { Badge, Icon, Logo, PageHead, useSend } from "./ui";

function useHash(): [string, (h: string) => void] {
  const [h, setH] = useState(() => window.location.hash.slice(1) || "home");
  useEffect(() => {
    const on = () => setH(window.location.hash.slice(1) || "home");
    window.addEventListener("hashchange", on);
    return () => window.removeEventListener("hashchange", on);
  }, []);
  return [h, (x) => { window.location.hash = x; }];
}

/** Header menus are native <details>; close any open one on an outside click, Escape or navigation. */
function useMenuDismiss() {
  useEffect(() => {
    const close = (keep?: EventTarget | null) => document.querySelectorAll<HTMLDetailsElement>("details.menu[open]")
      .forEach((d) => { if (!keep || !d.contains(keep as Node)) d.open = false; });
    const click = (e: MouseEvent) => close(e.target);
    const key = (e: KeyboardEvent) => { if (e.key === "Escape") close(); };
    const nav = () => close();
    document.addEventListener("click", click);
    document.addEventListener("keydown", key);
    window.addEventListener("hashchange", nav);
    return () => { document.removeEventListener("click", click); document.removeEventListener("keydown", key); window.removeEventListener("hashchange", nav); };
  }, []);
}

/** Tab in an empty field whose placeholder is an example ("e.g. …", or a data-example attribute) fills that example;
 *  the next Tab moves on as usual. Other placeholders (search boxes, hints) keep normal Tab behaviour. */
function useTabFill() {
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const el = e.target;
      if (e.key !== "Tab" || e.shiftKey || e.altKey || e.ctrlKey || e.metaKey) return;
      if (!(el instanceof HTMLInputElement || el instanceof HTMLTextAreaElement) || el.value || el.readOnly || el.disabled) return;
      if (el instanceof HTMLInputElement && !["text", "search", ""].includes(el.type)) return;
      const ph = el.placeholder.trim();
      const example = el.dataset.example ?? (/^e\.g\.\s/i.test(ph) ? ph.replace(/^e\.g\.\s+/i, "").replace(/…$/, "") : "");
      if (!example) return;
      e.preventDefault();
      // React tracks the value itself: set it through the native setter and fire input so onChange runs
      const proto = el instanceof HTMLTextAreaElement ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;
      Object.getOwnPropertyDescriptor(proto, "value")?.set?.call(el, example);
      el.dispatchEvent(new Event("input", { bubbles: true }));
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, []);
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
  const [theme, setTheme] = useState(() => (store.get("theme") === "light" ? "light" : "dark"));
  document.documentElement.dataset.theme = theme; // set during render so the first paint is already themed
  const toggleTheme = () => { const n = theme === "dark" ? "light" : "dark"; setTheme(n); store.set("theme", n); };
  useMenuDismiss();
  useTabFill();

  const ds = useQuery({ queryKey: ["/datasets", fixtures], queryFn: () => getJson<Datasets>(`/datasets?fixtures=${fixtures}`), refetchInterval: false });
  const known = (PAGES as readonly string[]).includes(page);

  return (
    <SessionCtx.Provider value={session}>
      <a className="skip" href="#main">{t("Skip to content")}</a>
      <header className="top">
        <a className="brand" href="#home" aria-label="CHA BAGAN Ops AI"><Logo /></a>
        <div className="top-right">
          <button type="button" className="theme-btn" onClick={toggleTheme} aria-label={t(theme === "dark" ? "Switch to light theme" : "Switch to dark theme")}
            title={t(theme === "dark" ? "Switch to light theme" : "Switch to dark theme")}>{theme === "dark" ? "☀" : "☾"}</button>
          <SystemMenu />
          <KillSwitch />
          <UserMenu lang={lang} setLang={setLang} />
        </div>
      </header>
      <KillBanner />
      <div className={`layout ${page === "chat" ? "chat-mode" : ""}`}>
        <SideNav page={page} />
        <main id="main" tabIndex={-1}>
          {page === "home" && <Command datasets={ds.data?.data} open={(id) => go(`incidents/${id}`)} />}
          {page === "incidents" && (param ? <IncidentDetail key={param} id={param} initialTab={sub} /> : <Inbox open={(id) => go(`incidents/${id}`)} />)}
          {page === "overview" && (
            <>
              <PageHead title={t("SLO & impact")} sub={t("Stateless preview of the SLO math on the chosen dataset (nothing is persisted).")} />
              <DatasetPicker ds={ds.data?.data} dataset={dataset} pick={pick} fixtures={fixtures} setFixtures={setFixtures} />
              <Overview dataset={dataset} fixtures={fixtures} />
            </>)}
          {page === "agent" && <AgentPage incident={param ?? null} />}
          {page === "slo" && <SloConfig dataset={dataset} fixtures={fixtures} />}
          {page === "platform" && <Platform />}
          {page === "learn" && <Learn />}
          {page === "chat" && <ChatPage initial={param} />}
          {page === "board" && <Board />}
          {page === "scenarios" && <Scenarios />}
          {!known && <p>{t("Unknown page.")} <a href="#home">{t("Go to Command center")}</a></p>}
        </main>
      </div>
    </SessionCtx.Provider>
  );
}

function SideNav({ page }: { page: Page }) {
  const { t, role } = useSession();
  const inc = useQuery({ queryKey: [INCIDENTS], queryFn: () => getJson<{ items: InboxItem[] }>(INCIDENTS), refetchInterval: 3000 });
  const waiting = (inc.data?.data.items ?? []).filter((i) => nextActor(i.status, i.approval_owner).includes(role)).length;
  const me = ROLES[role].user;
  const dir = useQuery({ queryKey: [DIR, me], queryFn: () => getJson<Dir>(DIR), refetchInterval: 8000, retry: false });
  const dmUnread = (dir.data?.data.dms ?? []).filter((d) => { const v = store.get(`seen:${me}:${d.key}`); return v !== null && d.activity > Number(v); }).length;
  const nav = ROLES[role].nav;
  return (
    <nav aria-label={t("Pages")} className="side">
      {NAV_GROUPS.map(([group, pages]) => {
        const shown = pages.filter((p) => nav.includes(p));
        if (!shown.length) return null;
        return (
          <div key={group} className="nav-sec">
            <div className="nav-group">{t(group)}</div>
            {shown.map((p) => (
              <a key={p} href={`#${p}`} aria-current={page === p ? "page" : undefined}>
                <Icon name={p} />
                <span className="nav-label">{t(PAGE_LABEL[p])}</span>
                {p === "incidents" && waiting > 0 && <span className="count" title={t("Waiting on your role")}>{waiting}</span>}
                {p === "chat" && dmUnread > 0 && <span className="count" title={t("Unread direct messages")}>{dmUnread}</span>}
              </a>))}
          </div>);
      })}
    </nav>
  );
}

function DatasetPicker({ ds, dataset, pick, fixtures, setFixtures }: {
  ds?: Datasets; dataset: string; pick: (d: string) => void; fixtures: string; setFixtures: (f: string) => void }) {
  const { t } = useSession();
  return (
    <div className="pickers">
      <label>{t("Dataset")} <select value={dataset} onChange={(e) => pick(e.target.value)}>
        {(ds?.datasets ?? [dataset]).map((d) => <option key={d} value={d}>{d}{ds?.titles?.[d] ? ` — ${ds.titles[d]}` : ""}</option>)}</select></label>
      <label>{t("Fixture set")} <select value={fixtures} onChange={(e) => setFixtures(e.target.value)}>
        {(ds?.fixture_sets ?? ["official"]).map((f) => <option key={f}>{f}</option>)}</select></label>
    </div>
  );
}

const useStatus = () => useQuery({ queryKey: ["/platform/status"], queryFn: () => getJson<Rec>("/platform/status"), retry: false, refetchInterval: 4000 });

/** One health summary in the header; the detail (instance, worker, LLM, alerts, shadow mode) opens on click. */
function SystemMenu() {
  const { t } = useSession();
  const st = useStatus();
  const p = st.data?.data;
  const worker = p?.worker;
  const chain: Rec[] = p?.llm?.chain ?? [];
  const alerts = (p?.alerts ?? []).filter((a: Rec) => !a.cleared_at).length;
  const level = st.isError || (worker && !worker.alive) ? "bad" : !p ? "" : alerts > 0 || !chain.length ? "warn" : "ok";
  const label = st.isError ? t("API unreachable") : !p ? t("Checking…") : level === "bad" ? t("Worker stalled") : alerts > 0 ? `${alerts} ${alerts === 1 ? t("alert firing") : t("alerts firing")}` : level === "warn" ? t("Rules only (no LLM)") : t("All systems normal");
  return (
    <details className="menu">
      <summary className={`health ${level}`} aria-label={t("Platform status")}><span className="dot" />{label}</summary>
      <div className="menu-pop">
        <div className="eyebrow">{t("Platform status")}</div>
        <dl className="kv">
          <dt>{t("API instance")}</dt><dd>{st.isError ? <Badge kind="fail">{t("UNREACHABLE")}</Badge> : <code>{st.data?.instance ?? p?.instance ?? "…"}</code>}</dd>
          <dt>{t("Worker")}</dt><dd>{worker ? (worker.alive ? <><Badge kind="ok">{t("alive")}</Badge> {Math.round(worker.age_s)}s</> : <Badge kind="fail">{t("STALLED")}</Badge>) : "…"}</dd>
          <dt>{t("LLM")}</dt><dd>{chain.length ? <span title={chain.map((c) => `${c.model} (${c.keys} keys)`).join(" → ")}><code>{String(chain[0].model).split("/").pop()}</code> <small className="muted">+{chain.length - 1} {t("fallback")}</small></span> : <Badge kind="watch">{t("rules only")}</Badge>}</dd>
          <dt>{t("Alerts")}</dt><dd>{alerts ? <Badge kind="fail">{alerts} {t("firing")}</Badge> : <span className="muted">{t("none firing")}</span>}</dd>
          <dt>{t("Shadow mode")}</dt><dd><ShadowToggle /></dd>
        </dl>
        <a href="#platform">{t("Platform health")} →</a>
      </div>
    </details>
  );
}

/** Emergency stop, always one click away in the header. Two-step because it affects every incident. */
function KillSwitch() {
  const { t, can, why } = useSession();
  const st = useStatus();
  const flip = useSend("/control/kill-switch", ["/platform/status"]);
  const killOn = st.data?.data?.kill_switch === true;
  if (killOn) return null; // the banner below the header owns the "resume" control while it is on
  return (
    <details className="menu">
      <summary className="kill-btn" title={can("control") ? t("Stop all agent actions") : why("control")}><Icon name="power" size={16} /><span className="hide-sm">{t("Kill switch")}</span></summary>
      <div className="menu-pop narrow" role="alertdialog" aria-label={t("Confirm kill switch")}>
        <strong>{t("Stop all agent actions?")}</strong>
        <p className="muted">{t("Every incident pauses: no plan executes until the switch is turned off again.")}</p>
        {can("control")
          ? <button className="danger" disabled={flip.isPending} onClick={() => flip.mutate({ body: { on: true, rationale: "operator toggle from UI" } })}>{t("Yes, stop all")}</button>
          : <p className="locked">🔒 {why("control")}</p>}
      </div>
    </details>
  );
}

function KillBanner() {
  const { t, can, why } = useSession();
  const st = useStatus();
  const flip = useSend("/control/kill-switch", ["/platform/status"]);
  const p = st.data?.data;
  if (p?.kill_switch !== true) return null;
  return (
    <div className="kill-banner" role="alert">
      <span><strong>{t("Kill switch is ON")}</strong> · {t("all agent actions are stopped")}{p.kill_switch_detail?.by ? ` · ${t("by")} ${p.kill_switch_detail.by}` : ""}</span>
      {can("control")
        ? <button disabled={flip.isPending} onClick={() => flip.mutate({ body: { on: false, rationale: "operator toggle from UI" } })}>{t("Resume agent actions")}</button>
        : <small>🔒 {why("control")}</small>}
    </div>
  );
}

/** Shadow mode (roadmap #4): the agent proposes and humans decide as usual, but no effect is applied anywhere. */
function ShadowToggle() {
  const { t, can, why } = useSession();
  const ctl = useQuery({ queryKey: ["/control"], queryFn: () => getJson<Rec>("/control"), retry: false, refetchInterval: 4000 });
  const flip = useSend("/control/flags", ["/control", "/platform/status"]);
  const on = ctl.data?.data?.control?.shadow_mode?.value?.value === true;
  return (
    <span className="act" title={t("Shadow mode: investigate and propose, never apply. See GET /shadow/report.")}>
      {on ? <Badge kind="watch">{t("ON")}</Badge> : <span className="muted">{t("off")}</span>}
      {can("control")
        ? <button className="small" onClick={() => flip.mutate({ body: { flag: "shadow_mode", value: !on } })} disabled={flip.isPending || ctl.isError}>{on ? t("turn off") : t("turn on")}</button>
        : <small title={why("control")}>🔒</small>}
    </span>
  );
}

/** Demo identity: who you are, what that role does, switch role and language. */
function UserMenu({ lang, setLang }: { lang: Lang; setLang: (l: Lang) => void }) {
  const { t, role, setRole } = useSession();
  const initials = ROLES[role].user.split(".")[0].slice(0, 1).toUpperCase();
  return (
    <details className="menu">
      <summary className="user"><span className="avatar" aria-hidden="true">{initials}</span><span className="hide-sm">{t(ROLES[role].name)}</span></summary>
      <div className="menu-pop">
        <div className="eyebrow">{t("Signed in as (demo)")}</div>
        <p className="mission"><strong>{ROLES[role].user}</strong><br /><span className="muted">{t(ROLES[role].mission)}</span></p>
        <div className="eyebrow">{t("Role")}</div>
        <div className="role-list" role="radiogroup" aria-label={t("Role")}>
          {(Object.keys(ROLES) as Role[]).map((r) => (
            <button key={r} role="radio" aria-checked={role === r} onClick={() => setRole?.(r)}>{t(ROLES[r].name)}</button>))}
        </div>
        <div className="eyebrow">{t("Language")}</div>
        <div className="seg" role="group" aria-label={t("Language")}>
          <button aria-pressed={lang === "en"} onClick={() => setLang("en")}>English</button>
          <button aria-pressed={lang === "bn"} onClick={() => setLang("bn")} lang="bn">বাংলা</button>
        </div>
      </div>
    </details>
  );
}
