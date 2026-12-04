// Shared display helpers. Rules (plan.md §13): BST with UTC on hover; unknown is never 0 and never green;
// severity and state are always text, colour is only a secondary cue.
import type { ReactNode } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { getJson, notBuilt, patchJson, postJson, type ApiError, type Tier } from "./api";
import { CAPS, ROLES, useSession, type Cap, type Role } from "./session";

export const pct = (x: number | null | undefined, d = 3) => (x == null ? "unknown" : `${(x * 100).toFixed(d)}%`);
export const times = (x: number | null | undefined) => (x == null ? "unknown" : `${x.toFixed(2)}×`);
export const num = (x: number | null | undefined) => (x == null ? "unknown" : x.toLocaleString());
export const mins = (m: number) => (m % 1440 === 0 ? `${m / 1440}d` : m % 60 === 0 ? `${m / 60}h` : `${m}m`);
export const fmtMin = (m: number | null | undefined) => (m == null ? "—" : `${m.toFixed(1)} min`);

const bst = new Intl.DateTimeFormat("en-GB", { timeZone: "Asia/Dhaka", dateStyle: "medium", timeStyle: "medium" });
export function Time({ iso }: { iso: string | Date }) {
  const d = typeof iso === "string" ? new Date(iso) : iso;
  if (Number.isNaN(d.getTime())) return <span>unknown</span>;
  return <time dateTime={d.toISOString()} title={`UTC ${d.toISOString()}`}>{bst.format(d)} BST</time>;
}

// Palette per docs/05: red failure, amber held, green verified, cyan active, neutral unknown. Never green for missing.
const TONE: Record<string, string> = {
  "SEV-1": "red", page: "red", provisional_page: "red", ON: "red", fail: "red", failed: "red", refused: "red", deny: "red",
  "SEV-2": "amber", watch: "amber", DEGRADED: "amber", PROVISIONAL: "amber", hold: "amber", held: "amber",
  "SEV-3": "olive", LEGACY: "olive", UNATTRIBUTED: "olive",
  SIMULATED: "violet", ESTIMATED: "violet",
  pass: "green", ok: "green", verified: "green", allow: "green", READ_ONLY: "grey",
  active: "cyan", EXECUTING: "cyan", ATTRIBUTING: "cyan", VERIFYING: "cyan",
  // lifecycle
  DETECTED: "cyan", ATTRIBUTED: "cyan", PLANNING: "cyan", AWAITING_APPROVAL: "amber", NEEDS_REVIEW: "amber",
  ESCALATED: "red", RESOLVED: "green",
  // guards and plans
  PASS: "green", NEEDS_APPROVAL: "amber", HOLD_UNTIL: "amber", REFUSE: "red",
  ALLOWED: "green", HELD: "amber", REFUSED: "red",
  // attribution
  strong: "green", weak: "amber", none: "grey", contradicted: "red", confirmed: "green", proposed: "cyan", declined: "amber",
  AI: "violet", RULES: "grey", running: "cyan", done: "green", awaiting_review: "amber", merged: "cyan", compensated: "red",
  applied: "green", queued: "cyan", uncertain: "red", "no incident": "grey", MEASURED: "green", LIVE: "green",
};
export const tone = (k: string) => TONE[k] ?? "grey";
export function Badge({ children, kind }: { children: ReactNode; kind?: string }) {
  const k = kind ?? String(children);
  return <span className={`badge tone-${TONE[k] ?? "grey"}`}>{children}</span>;
}

/** A mutating control gated by the demo role. Disabled controls say which role holds the capability. */
export function Act({ cap, onClick, disabled, children, primary }: {
  cap: Cap; onClick: () => void; disabled?: boolean; children: ReactNode; primary?: boolean }) {
  const { can, why } = useSession();
  const allowed = can(cap);
  return (
    <span className="act">
      <button className={primary ? "primary" : undefined} onClick={onClick} disabled={!allowed || disabled} title={allowed ? undefined : why(cap)}>{children}</button>
      {!allowed && <small className="why" aria-hidden="true">🔒</small>}
    </span>
  );
}

/** Read-only note shown once per section instead of hiding controls, so a viewer knows the action exists, plus a
 *  one-click switch to the demo role that holds it (the API still re-checks the role on every request). */
export function Locked({ cap }: { cap: Cap }) {
  const { can, why, t, setRole } = useSession();
  if (can(cap)) return null;
  const to = CAPS[cap].roles[0] as Role;
  return (
    <p className="locked" role="note">🔒 {why(cap)}
      {setRole && <> <button type="button" className="switch" onClick={() => setRole(to)}>{t("Switch to")} {t(ROLES[to].name)} →</button></>}</p>);
}

export function Kpi({ label, value, sub, kind }: { label: string; value: ReactNode; sub?: ReactNode; kind?: string }) {
  return (
    <div className={`kpi tone-${kind ? TONE[kind] ?? "grey" : "none"}`}>
      <div className="kpi-label">{label}</div>
      <div className="kpi-value">{value}</div>
      {sub && <div className="kpi-sub">{sub}</div>}
    </div>
  );
}

export function TierTable({ tiers, caption }: { tiers: Tier[]; caption: string }) {
  const { t } = useSession();
  return (
    <div className="scroll">
      <table>
        <caption>{caption}</caption>
        <thead><tr><th>{t("Tier")}</th><th>{t("Long / short")}</th><th>{t("Factor")}</th><th>{t("State")}</th><th>{t("Decision")}</th>
          <th>{t("Short burn")}</th><th>{t("Long burn")}</th><th>{t("Projections (clean prior / sustained)")}</th><th>{t("Time to page")}</th></tr></thead>
        <tbody>{tiers.map((x) => (
          <tr key={x.tier}>
            <td>{x.tier}</td><td>{mins(x.long_min)} / {mins(x.short_min)}</td><td>{x.factor}×</td><td>{x.state}</td>
            <td><Badge kind={x.decision}>{x.decision}</Badge>{x.low_traffic && <small> ({x.low_traffic.requests} req, {x.low_traffic.failing_slices} failing min)</small>}</td>
            <td className="n">{times(x.short_burn)}</td><td className="n">{times(x.long_burn)}</td>
            <td>{x.projected_clean_prior == null && x.projected_sustained == null ? "—" : `${times(x.projected_clean_prior)} / ${times(x.projected_sustained)}`}</td>
            <td>{fmtMin(x.burn_minutes_to_page ?? x.time_to_page_min)}</td>
          </tr>))}
        </tbody>
      </table>
    </div>
  );
}

/** Error / not-built state for any endpoint. Stream 3 endpoints show "not available yet", never fake data. */
export function ApiState({ error, what }: { error: unknown; what: string }) {
  const { t } = useSession();
  if (!error) return null;
  if (notBuilt(error)) return <p className="na" role="status"><Badge kind="UNAVAILABLE">{t("NOT AVAILABLE YET")}</Badge> {what}: {t("the endpoint is not built yet. Nothing is shown rather than invented data.")}</p>;
  const e = error as ApiError;
  return <p role="alert" className="err"><strong>{e.error}</strong>: {e.message} {e.detail && <small>{e.detail}</small>}</p>;
}

/** Tab strip; the active tab is plain state, panels render below it. */
export function Tabs<K extends string>({ tabs, active, set }: { tabs: [K, ReactNode][]; active: K; set: (k: K) => void }) {
  return (
    <div className="tabs" role="tablist">
      {tabs.map(([k, label]) => (
        <button key={k} role="tab" aria-selected={active === k} className={active === k ? "on" : undefined} onClick={() => set(k)}>{label}</button>))}
    </div>
  );
}

/** One POST/PATCH as the demo identity; invalidates the given query keys on success. */
export function useSend(path: string, invalidate: string[] = [], method: "POST" | "PATCH" = "POST") {
  const { identity } = useSession();
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ body, headers }: { body: unknown; headers?: Record<string, string> }) =>
      (method === "POST" ? postJson : patchJson)(path, body, { ...identity, ...(headers ?? {}) }),
    onSuccess: () => { for (const k of invalidate) qc.invalidateQueries({ queryKey: [k] }); },
  });
}

export const short = (x: unknown, n = 12) => (x == null ? "—" : String(x).length > n ? `${String(x).slice(0, n)}…` : String(x));
export const ago = (iso?: string | null) => {
  if (!iso) return "—";
  const s = Math.round((Date.now() - new Date(iso).getTime()) / 1000);
  return s < 60 ? `${s}s ago` : s < 3600 ? `${Math.round(s / 60)}m ago` : s < 86400 ? `${Math.round(s / 3600)}h ago` : `${Math.round(s / 86400)}d ago`;
};

/** A page section backed by an endpoint that may not exist yet. */
export function Pending<T>({ path, what, children, every }: { path: string; what: string; children: (data: T) => ReactNode; every?: number | false }) {
  const { t } = useSession();
  const q = useQuery({ queryKey: [path], queryFn: () => getJson<T>(path), retry: false, ...(every !== undefined ? { refetchInterval: every } : {}) });
  if (q.isLoading) return <p className="muted">{t("Loading")} {what}…</p>;
  if (q.error) return <ApiState error={q.error} what={what} />;
  return <>{q.data && children(q.data.data)}</>;
}

/** Sparkline of a rate timeline; gaps (coverage < 1) are drawn as hollow markers, missing points are breaks. */
export function Timeline({ points, label, objective }: { points: { error_rate: number | null; coverage: number }[]; label: string; objective: number }) {
  const w = 720, h = 120, max = Math.max(1 - objective, ...points.map((p) => p.error_rate ?? 0)) * 1.1 || 1;
  const x = (i: number) => (i / Math.max(1, points.length - 1)) * w;
  const y = (v: number) => h - (v / max) * h;
  const segs: string[] = []; let cur = "";
  points.forEach((p, i) => {
    if (p.error_rate == null) { if (cur) segs.push(cur); cur = ""; return; }
    cur += `${cur ? "L" : "M"}${x(i).toFixed(1)},${y(p.error_rate).toFixed(1)}`;
  });
  if (cur) segs.push(cur);
  const gaps = points.map((p, i) => ({ p, i })).filter(({ p }) => p.coverage < 1);
  return (
    <figure className="scroll chart">
      <svg viewBox={`0 0 ${w} ${h + 14}`} width="100%" role="img" aria-label={`${label} over the data window; dashed line is the error budget rate`}>
        <line x1={0} x2={w} y1={y(1 - objective)} y2={y(1 - objective)} stroke="var(--muted)" strokeDasharray="4 3" />
        {segs.map((d, i) => <path key={i} d={d} fill="none" stroke="var(--accent)" strokeWidth={1.5} />)}
        {gaps.map(({ i }) => <circle key={i} cx={x(i)} cy={h + 7} r={4} fill="none" stroke="var(--amber)"><title>scrape gap (partial coverage)</title></circle>)}
      </svg>
      <figcaption>{label}. Dashed line: budget rate {pct(1 - objective, 2)}. Hollow markers: scrape gaps (no data, not zero).</figcaption>
    </figure>
  );
}
