// Thin fetch wrapper. Every page reads real endpoints; no mock data paths (AGENTS.md).
export type ApiError = { status: number; error: string; message: string; detail: string };
export type Result<T> = { data: T; instance: string | null; at: Date };

// The demo identity (D21) goes on every request, reads included: the API authorises reads by role too.
let identity: Record<string, string> = {};
export const setIdentity = (h: Record<string, string>) => { identity = h; };

async function call<T>(method: string, path: string, body?: unknown, extra: Record<string, string> = {}): Promise<Result<T>> {
  const headers = { ...identity, ...extra };
  const res = await fetch(path, {
    method, headers: body === undefined ? headers : { "Content-Type": "application/json", ...headers },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  const text = await res.text();
  let parsed: unknown = text;
  try { parsed = text ? JSON.parse(text) : null; } catch { /* plain text body */ }
  if (!res.ok) {
    const b = (parsed ?? {}) as Partial<ApiError> & { detail?: unknown };
    throw { status: res.status, error: b.error ?? `HTTP_${res.status}`, message: b.message ?? res.statusText,
            detail: typeof b.detail === "string" ? b.detail : JSON.stringify(b.detail ?? "") } as ApiError;
  }
  return { data: parsed as T, instance: res.headers.get("X-Instance-Id"), at: new Date() };
}

export const getJson = <T>(path: string) => call<T>("GET", path);
export const postJson = <T>(path: string, body: unknown, headers?: Record<string, string>) => call<T>("POST", path, body, headers);
export const patchJson = <T>(path: string, body: unknown, headers?: Record<string, string>) => call<T>("PATCH", path, body, headers);
export const deleteJson = <T>(path: string, headers?: Record<string, string>) => call<T>("DELETE", path, undefined, headers);

/** 404/405 from a route that does not exist yet (Stream 3 endpoints), as opposed to a real NOT_FOUND body. */
export const notBuilt = (e: unknown) => {
  const x = e as ApiError | null;
  return !!x && (x.status === 405 || (x.status === 404 && x.error === "HTTP_404"));
};

export type Tier = { tier: number; long_min: number; short_min: number; factor: number; state: string; decision: string;
  short_burn: number | null; long_burn: number | null; projected_clean_prior?: number | null; projected_sustained?: number | null;
  burn_minutes_to_page?: number | null; time_to_page_min?: number | null; low_traffic?: { requests: number; failing_slices: number } };
export type RuleReport = { id: string; enabled: boolean; matched: number; removed: number; error_rate_without: number | null;
  burn_without: number | null; explanation: string };
export type Severity = { level: string; impact: string; reason: string; provisional: boolean };
export type Signal = { scope: string; kind: string; decision: string; detail: string };
export type Trigger = { service: string; kind: string; decision: string; slo_result_id: string; [k: string]: unknown };

export type SloPreview = {
  dataset: string; window: { start: string; end: string };
  slo: { objective: number; population: number; raw_errors: number; raw_error_rate: number | null; eligible: number;
    eligible_errors: number; error_rate: number | null; burn: number | null; rules: RuleReport[];
    canary_failure_rate: number | null; shed_rate: number | null };
  slo_metric: { eligible: number | null; eligible_errors: number | null; error_rate: number | null; burn: number | null; series: string[];
    rules: { id: string; applied: boolean; removed_total: number; derived_from_errors: boolean; series: string[] }[] };
  evidence_gaps: { kind: string; [k: string]: unknown }[];
  tiers: Tier[];
  budget: { window_days: number; allowed: number; consumed: number; remaining: number; consumed_fraction: number; estimated: boolean };
  blast: {
    failure_observed_at: string[]; services: string[]; unknown: string[]; evidence: Record<string, string[]>;
    routes: Record<string, { requests: number; errors: number; canary_errors: number; shed: number }>;
    pods: { named: Record<string, { service: string | null; known: boolean; evidence: string[]; metric_confirmed: boolean }>;
      replicas: Record<string, { ready?: number; replicas?: number }> };
    merchants_known: boolean;
    user_visible: { requests: number; errors: number; error_rate: number | null; budget_charged_on: number };
    internal: { attempts: number; failed_attempts: number; attempt_error_rate: number | null; retries: number; retry_fraction: number | null;
      logical_requests: number | null; failed_logical: number | null; attempts_per_failed: number | null; load_amplification: number | null };
    amplification_counters: Record<string, { value: number; id: string }>;
  };
  severity: Severity; signals: Signal[]; triggers: Trigger[];
  config: { objective: number; disabled_exclusions: string[] };
  labels: { provenance: string; persisted: boolean; reading: "corrected" | "legacy"; assumptions: string[] };
};

export type Window = { good: number; total: number; error_rate: number | null; covered_minutes: number; minutes: number };
export type Evaluated = { objective: number; strategy: string; windows: Record<string, Window>; tiers: Tier[]; paging: boolean;
  timeline?: { point: number; error_rate: number | null; total: number; coverage: number }[]; population?: string };
export type CountersPreview = {
  dataset: string; window: { start: string; end: string }; step_seconds: number; service: string; decision_point: number; gap_policy: string;
  availability: Evaluated | null;
  latency: Partial<Evaluated> & { validity: { valid: boolean; threshold_ms?: number; reason?: string; windows?: Record<string, { valid: boolean }> } };
  routes: Record<string, Evaluated>; merchants: Record<string, Evaluated & { aggregate_paging: boolean }>;
  rejections: { labels: Record<string, string>; count_72h: number; recent: number; recent_minutes: number; reason: string }[];
  gaps: { from_point: number; to_point: number; minutes: number; increment_policy: string }[];
  no_data: { alert: string; firing: boolean; history: { fired_at_point: number; cleared_at_point: number }[] };
  severity: Severity; signals: Signal[]; triggers: Trigger[];
  labels: Record<string, unknown>;
};
export type Datasets = { fixtures: string; fixture_sets: string[]; datasets: string[]; titles?: Record<string, string> };

export type Rec = Record<string, any>; // eslint-disable-line @typescript-eslint/no-explicit-any
export type Ev = { global_seq: number; type: string; actor: string; role: string; occurred_at: string; recorded_at?: string; payload: Rec };
export type InboxItem = { incident_id: string; status: string; severity: string | null; service: string; decision_time: string;
  opened_at: string | null; run_id: string | null; approval_owner: string | null; version: number;
  cause: { certainty: string; change_ref?: string; target?: string; mechanism?: string } | null };
export type RunRow = { run_id: string; dataset: string; reading: string; started_at: string; stage: string; incident_id: string | null };
export type Incident = Rec & { incident_id: string; status: string; severity: string | null; service: string; history: Ev[] };

/** One shared react-query key for the incident list: inbox, sidebar badge and command center reuse the same poll. */
export const INCIDENTS = "/incidents?limit=500";
