// Thin fetch wrapper. Every page reads real endpoints; no mock data paths (AGENTS.md).
export type ApiError = { error: string; message: string; detail: string };

export async function getJson<T>(path: string): Promise<{ data: T; instance: string | null }> {
  const res = await fetch(path);
  const body = await res.json();
  if (!res.ok) throw body as ApiError;
  return { data: body as T, instance: res.headers.get("X-Instance-Id") };
}

export type RuleReport = { id: string; enabled: boolean; matched: number; removed: number; error_rate_without: number | null; burn_without: number | null; explanation: string };
export type TierResult = { tier: number; long_min: number; short_min: number; factor: number; state: string; decision: string; projected_clean_prior: number | null; projected_sustained: number | null; burn_minutes_to_page: number | null };
export type SloPreview = {
  dataset: string;
  slo: { population: number; raw_errors: number; raw_error_rate: number | null; eligible: number; eligible_errors: number; error_rate: number | null; burn: number | null; rules: RuleReport[]; canary_failure_rate: number | null; shed_rate: number | null };
  tiers: TierResult[];
  budget: { allowed: number; consumed: number; remaining: number; consumed_fraction: number; estimated: boolean };
  labels: { provenance: string; persisted: boolean; assumptions: string[] };
};
