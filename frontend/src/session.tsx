// Demo session (plan.md D21, §7.4): role + language. The capability matrix here only shapes the UI (hide, disable,
// explain); the API enforces the same matrix server-side and stays the authority.
import { createContext, useContext } from "react";
import { bn } from "./i18n";

export const PAGES = ["home", "incidents", "chat", "board", "overview", "agent", "platform", "learn", "slo", "scenarios"] as const;
export type Page = (typeof PAGES)[number];
export type Role = "sre" | "platform" | "owner" | "manager";
export type Lang = "en" | "bn";

export const PAGE_LABEL: Record<Page, string> = {
  home: "Command center", incidents: "Incidents", overview: "SLO & impact", agent: "AI agent",
  platform: "Platform health", learn: "Learn & evidence", slo: "SLO config", chat: "Chat", board: "Board", scenarios: "Scenarios",
};
/** Sidebar groups: daily work first, analysis second, configuration last. Each role's nav list filters these. */
export const NAV_GROUPS: [string, Page[]][] = [
  ["Operate", ["home", "incidents", "chat", "board"]],
  ["Insight", ["overview", "agent", "learn"]],
  ["Admin", ["scenarios", "platform", "slo"]],
];

export const CAPS = {
  replay: { label: "Start replays", roles: ["sre", "platform"] },
  attribution: { label: "Confirm or correct attribution", roles: ["sre", "platform", "owner"] },
  plan: { label: "Create or edit plans", roles: ["sre", "platform"] },
  approve_mesh: { label: "Approve mesh / GitOps actions", roles: ["platform"] },
  approve_other: { label: "Approve other L2 actions", roles: ["sre", "platform"] },
  execute: { label: "Execute an approved action", roles: ["sre", "platform"] },
  review_pr: { label: "Review a remediation PR diff", roles: ["platform"] },
  control: { label: "Autonomy, kill switch, takeover", roles: ["sre", "platform"] },
  close: { label: "Close incidents", roles: ["sre"] },
  edit_slo: { label: "Edit SLO config", roles: ["sre", "platform"] },
} satisfies Record<string, { label: string; roles: Role[] }>;
export type Cap = keyof typeof CAPS;

export const ROLES: Record<Role, { name: string; user: string; mission: string; nav: Page[] }> = {
  sre: { name: "SRE (on-call)", user: "alice.sre", mission: "Triage incidents, confirm the cause, approve recovery and close only after verification.",
    nav: ["home", "incidents", "chat", "board", "overview", "agent", "platform", "learn", "slo", "scenarios"] },
  platform: { name: "Platform engineer", user: "rahim.platform", mission: "Review and approve mesh and GitOps plans and PR diffs, and keep the platform healthy.",
    nav: ["home", "incidents", "chat", "board", "platform", "agent", "overview", "learn", "slo", "scenarios"] },
  owner: { name: "Service owner", user: "nadia.owner", mission: "See how your services are affected and review or correct the proposed cause.",
    nav: ["home", "incidents", "chat", "board", "overview", "learn"] },
  manager: { name: "Manager", user: "farid.manager", mission: "Read-only view of error budget, severity and post-incident review.",
    nav: ["home", "incidents", "chat", "board", "overview", "learn"] },
};

export type Session = {
  role: Role; lang: Lang; identity: Record<string, string>;
  can: (c: Cap) => boolean; why: (c: Cap) => string; t: (en: string) => string;
  setRole?: (r: Role) => void; // demo only: lets a locked control offer "switch to the role that can do this"
};

export function makeSession(role: Role, lang: Lang): Session {
  const t = (en: string) => (lang === "bn" ? bn[en] ?? en : en);
  return {
    role, lang, t,
    identity: { "X-Demo-User": ROLES[role].user, "X-Demo-Role": role },
    can: (c) => (CAPS[c].roles as Role[]).includes(role),
    why: (c) => `${t("Needs role")}: ${CAPS[c].roles.map((r) => t(ROLES[r].name)).join(" / ")}`,
  };
}

export const SessionCtx = createContext<Session>(makeSession("sre", "en"));
export const useSession = () => useContext(SessionCtx);

/** localStorage can throw (private mode, blocked storage); the session still works without it. */
export const store = {
  get: (k: string) => { try { return localStorage.getItem(k); } catch { return null; } },
  set: (k: string, v: string) => { try { localStorage.setItem(k, v); } catch { /* not persisted */ } },
};
