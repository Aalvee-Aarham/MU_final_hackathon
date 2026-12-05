# ADR-002: SLO math, errata reading and the 72-hour evaluator

**Status:** accepted · **Date:** 2026-12-04 · **Requirements:** R1, R3, R8 · **Decisions:** D6, D7, D8, D20, D24. Verification observations below are historical, not a fresh test run.

## Context

The statement asks "is it really burning?" for an edge payments service. It gives raw edge request rows (5-minute fixtures, corrected A–H and the legacy Part I reading) and 72 hours of cumulative 1-minute counters (advanced I–Q plus variants). Every number must be reproducible from stored data and config (`config/slo.yaml`); nothing may depend on scenario letters or record IDs.

## Decision

### R1: the indicator (`backend/src/ops/domain/slo.py`)

- **Population:** requests whose service is on the edge path in the service directory, never inferred from names.
- **Exclusions:** applied in configured order (`canary-route`, `mesh-local-rate-limit`, `retried-attempt`). Each rule reports:
  - `matched`: what it matches alone;
  - `removed`: what it removed in order, so overlaps count once;
  - a counterfactual: the rate with every *other* enabled rule still applied.
- **Formulas:** `error_rate = eligible_errors / eligible`, `SLI = 1 − error_rate` and `burn = error_rate / (1 − objective)`. The objective must be in (0, 1). Zero eligible traffic is **unknown**, never 100%.
- **Two independent paths.** The request-row path, plus a metric-series path over the edge counters (`sli_metrics` in config).
  - The metric path uses the unlabelled aggregate when it exists, otherwise exactly one label split. It never sums an aggregate and its split together. A split that disagrees with the aggregate is a `split_mismatch` gap.
  - Each exclusion carries a `metric_match` label selector and subtracts its smallest matching split.
  - When the totals are not split on a rule's labels, removed requests = removed errors (`derived_from_errors`). This is exact for status-like labels: a 429-labelled error series consists of whole requests.
  - A rule with no selector is reported "not applied". Edge counters already count user requests, so retried attempts are invisible there.
  - When the two paths disagree, an `sli_path_disagreement` evidence gap is raised. **They are never averaged.**
- **Erratum 9:** canary failure rate and shed rate are reported next to the SLI. Canary users and shed requests are real users, even when the policy excludes them.
- **Legacy reading:** Part I fixtures evaluate with the same code and are labelled `legacy` everywhere (B legacy: 181/25,920 ≈ 6.98× → watch, never a page).

### D7: tiers when the data is shorter than the window

The fixed ladder is 5m/1h ×14.4, 30m/6h ×6, 2h/1d ×3 and 6h/3d ×1. A tier fires when long AND short windows are both ≥ factor. With 5 minutes of data:
- each long window reports `INSUFFICIENT_DATA`, with two labelled projections: *clean prior* (erratum 5: clean history before the data) and *sustained* (App. C);
- tier 1 raises a **provisional page** when its short window is ≥ 14.4× (A: 142× → time-to-page ≈ 6.1 min, clean prior 11.83×);
- lower tiers record **watch**, never silence.

With sufficient valid coverage across the 72-hour input, tiers can be definitive. Timestamp length alone does not remove scrape gaps or invalid data.

### Budget

`allowed = (1 − objective) × eligible requests in the 30-day window`. `consumed = unique eligible failures`, and remaining may go negative. With a 5-minute fixture, the 30-day population is projected from the observed eligible rate and labelled **ESTIMATED**. Overlapping rolling windows are never summed.

### R3: blast radius and severity (`blast.py`, `severity.py`)

- **Graph:** comes from `context.edge_path`, where each level calls the next. Impact flows **toward the edge only** (callee → callers). It is never widened by team, namespace, name similarity (`fx-rates-service` ≠ `fx-rates-cache`) or reverse dependency. Unknown IDs are listed and never expanded.
- **Failure location:** "failure observed at" is where evidence shows failure. It is not the cause; attribution belongs to the evidence/attribution stage.
- **Retry amplification:**
  - internal attempt error rate = failed attempts / attempts (D: 3,600/32,400 = 11.11%);
  - attempts per failed request is computed only when logical requests are known (3);
  - load amplification = attempts / (attempts − retries) = 1.08×, shown separately from the retry fraction (7.4%);
  - the budget is charged on user-visible logical failures only (1,200).
- **D8 severity** is one rule over "signals" produced by both the 5-minute path and the 72-hour path:
  - SEV-1: an edge page or provisional page;
  - SEV-2: degradation without a page, or confined to a subset (canary, pod, route, merchant, latency-only, dependency rejections);
  - SEV-3: an anomaly with no measured impact;
  - UNATTRIBUTED: the cause was declined, and the impact severity is kept alongside it.
- **Logs never set severity:** a pod signal needs metric confirmation (pod not ready, or restarts > 0).

### R8: 72-hour counters (`counters.py`)

- **Increments:** `delta[i] = v[i] − v[j]`, where j is the last non-null point. A negative delta is a counter reset, so `delta = v[i]`. Gauges are read as-is.
- **Scrape gaps:** a null point is a gap. Its minute has no increment (unknown, not zero) and coverage is reported per window. The increment spanning a gap is attributed to the first point after it (`gap_policy: carry_forward`), never spread across the missing minutes. Every gap also appears in the no-data alert history (fired / cleared).
- **Disjoint series only.** Series carrying a subgroup label (`pod`, `route`, `merchant`) are slices and are never summed into the aggregate. The pod series in the advanced data is a subset of the 200s and would otherwise double-count.
- **Availability population:** the destination-reporter served population at the edge service, labelled as a proxy because the advanced data has no gateway series. Source-reporter rejections (`503 UO`, `503 -`) have no matching population, so they are **shown, not added** (R08: "don't add arbitrary source failures to destination aggregate"). They raise a `dependency` Observe trigger on count alone, with no rate claimed.
- **Latency:** good = the `le = threshold` bucket over `_count`, with good clamped to the total. The threshold must be an existing bucket bound; anything else is reported invalid, never interpolated. Bucket consistency (monotonic in `le`, `+Inf ≈ _count`) is checked **per evaluation window** with a 1% tolerance (`bucket_tolerance`). The generator scrapes each bucket with independent noise, so a per-minute check flags about 99% of minutes and says nothing useful.
- **Low-traffic guard:** a slice may page only with ≥ `min_requests` requests in the tier's short window **and** ≥ `min_slices` failing minutes. One failure on `/v1/payments/payout` therefore never pages, while merchant `M-1007` (100% failing for the last two hours) does.
- **Watch decision:** a tier whose short window is ≥ factor while its long window is below it records **watch**, with a linear time-to-page estimate (labelled: assumes the short burn is sustained, ignores diurnal weighting).
- **Timeslices:** a strategy alternative to occurrences (`services.*.budgeting`). A slice is good when its success ratio is ≥ `slice_target`.
- **Export:** `rules_export.py` writes OpenSLO v1 and Prometheus rules:
  - Sloth-style names: `slo:sli_error:ratio_rate<window>` and `slo:objective:ratio`;
  - four AND-tier alerts per SLO, each tagged with the tier's configured `action` as its severity label;
  - `absent()` no-data alerts;
  - the low-traffic guard on merchant alerts.

  A test parses both, and runs `promtool check rules` when promtool is installed.

### Latency objective: 0.98, not 0.99

The fixture generator sets the baseline share of `/v1/payments/charge` requests slower than 300 ms to exactly 1%. With a 0.99 objective, normal traffic consumes the whole budget (burn ≈ 1.0×), so tier 4 fires on scrape noise in almost every scenario and cannot separate the gray failure (N) from healthy data. With 0.98 the baseline burns at 0.5×, and:
- N (22% slow for the last 30 minutes) records watch on latency while availability stays silent;
- the latency-queueing variant pages;
- outlier-partial records watch.

This is a configuration choice: changing `latency.objective` in `config/slo.yaml` recomputes everything.

## Consequences

- One code path serves corrected, legacy, advanced and re-seeded data. `scripts/reseed.py --seed 7` renames every record ID and gives identical corrected A–E numbers.
- An architecture test harvests every record ID, SHA, pod and merchant from the fixtures and fails if any appears in `backend/src`. A second test fails if domain or application code contains a dataset name or scenario letter as a string literal.
- At the 5-minute window end, N is SEV-2 latency watch, not a page. The 1-hour long window has not caught up yet (11× < 14.4×), and the code reports that rather than forcing a page.
- **Known limits:**
  - the metric path assumes exclusions are disjoint, since no series carries two rules' labels;
  - the time-to-page estimate is linear;
  - config versioning: `PATCH /slo/config` (roles sre and platform, rationale required, optional `expected_version`) writes a full merged config to `config_versions` under an advisory lock, so both APIs serialise writes. Previews and the rules export read the latest version. Reads fall back to the file baseline, labelled DEGRADED, when the store is down, and writes fail closed (503). The `indicator_computed` event for each recompute is appended by the durable command path.
