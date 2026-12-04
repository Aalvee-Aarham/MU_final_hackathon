// Demo session (plan.md D21, §7.4): role + language. The capability matrix here only shapes the UI (hide, disable,
// explain); the API enforces the same matrix server-side and stays the authority.
import { createContext, useContext } from "react";
import { bn } from "./i18n";

export const PAGES = ["home", "incidents", "overview", "agent", "replay", "slo", "platform", "learn"] as const;
export type Page = (typeof PAGES)[number];
export type Role = "sre" | "platform" | "owner" | "manager";
export type Lang = "en" | "bn";

export const PAGE_LABEL: Record<Page, string> = {
  home: "My desk", incidents: "Incidents", overview: "Overview", agent: "Agent", replay: "Replay lab",
  slo: "SLO config", platform: "Platform health", learn: "Learn",
};

export const CAPS = {
  attribution: { label: "Confirm or correct attribution", roles: ["sre", "platform", "owner"] },
  plan: { label: "Create or edit plans", roles: ["sre", "platform"] },
  approve_mesh: { label: "Approve mesh / GitOps actions", roles: ["platform"] },
  approve_other: { label: "Approve other L2 actions", roles: ["sre", "platform"] },
  control: { label: "Autonomy, kill switch, takeover", roles: ["sre", "platform"] },
  close: { label: "Close incidents", roles: ["sre"] },
  edit_slo: { label: "Edit SLO config", roles: ["sre", "platform"] },
  replay: { label: "Start replays", roles: ["sre", "platform"] },
} satisfies Record<string, { label: string; roles: Role[] }>;
export type Cap = keyof typeof CAPS;

export const ROLES: Record<Role, { name: string; mission: string; nav: Page[] }> = {
  sre: { name: "SRE (on-call)", mission: "Triage incidents, confirm the cause, approve recovery and close only after verification.",
    nav: ["home", "incidents", "overview", "agent", "replay", "slo", "platform", "learn"] },
  platform: { name: "Platform engineer", mission: "Review and approve mesh and GitOps plans, and keep the platform healthy.",
    nav: ["home", "incidents", "platform", "slo", "agent", "overview"] },
  owner: { name: "Service owner", mission: "See how your services are affected and review or correct the proposed cause.",
    nav: ["home", "incidents", "overview"] },
  manager: { name: "Manager", mission: "Read-only view of error budget, severity and post-incident review.",
    nav: ["home", "overview", "learn"] },
};

export type Session = {
  role: Role; lang: Lang; identity: Record<string, string>;
  can: (c: Cap) => boolean; why: (c: Cap) => string; t: (en: string) => string;
};

export function makeSession(role: Role, lang: Lang): Session {
  const t = (en: string) => (lang === "bn" ? bn[en] ?? en : en);
  return {
    role, lang, t,
    identity: { "X-Demo-User": `demo-${role}`, "X-Demo-Role": role },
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
