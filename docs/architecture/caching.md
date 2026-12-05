# Caching in CHA-BAGAN Ops

Where, why and how every cache in this repository works, and what is deliberately never cached.
References are file paths and function names only; they stay valid as lines move.

Scope note: this document covers application caching. The fictional mesh object
`DestinationRule/fx-rates-cache` (service `fx-rates-cache`) is incident-domain data, not a cache;
it appears throughout `docs/project/overview.md` and the fixtures and is never conflated with
this infrastructure.

---

## 1. Inventory

| # | Cache | Where | Library used | Lifetime | Required by |
|---|-------|-------|--------------|----------|-------------|
| 1 | Per-run exact-query cache (live telemetry) | `backend/src/ops/adapters/_http.py` (`LiveBackend.get_json`) | none (plain dict) | one `LiveTelemetry` instance = one analysis/re-run | R09 — "cache exact query per run, record counters" (`docs/requirements/R09.md`) |
| 2 | Scenario-title cache | `backend/src/ops/entrypoints/api.py` (`_titles`, decorated `functools.lru_cache(maxsize=8)`) | Python stdlib `functools.lru_cache` | API process | none (display-only convenience) |
| 4 | Parsed public config files | `backend/src/ops/adapters/config_yaml.py` (`_parsed`) | stdlib LRU | path + mtime_ns, deep-copied per read | performance, not safety authority |
| 5 | Public OIDC signing keys | `backend/src/ops/entrypoints/auth.py` (`_jwks`) | PyJWT JWK client + stdlib LRU | client/key cache; signature/claims still verified | optional API identity |
| 3 | Operator-UI query cache | `frontend/src/main.tsx` (`QueryClient`), `frontend/src/ui.tsx` (`useQuery`, `useSend`) | `@tanstack/react-query` | browser tab | none (UX) |

No Redis, no memcached, no HTTP response cache, no service worker/Cache API, no persisted
client cache. The infra stack (`infra/compose.telemetry.yml`) runs only the collector,
Prometheus, Loki and Tempo; the shared state layer is PostgreSQL (`backend/src/ops/adapters/store/postgres.py`).

---

## 2. Per-run exact-query cache (live telemetry)

**Why.** R09 (`docs/requirements/R09.md`) requires live evidence collection to bound query load:
"max calls/time/records, cache exact query per run, record counters". The `QueryBudget`
(`backend/src/ops/adapters/_resilience.py`) already bounds the number of live calls; the cache
removes *duplicate* calls so a repeated identical bounded query inside one run costs one network
round-trip, one budget charge and one circuit-breaker passage instead of several. It is
amplification control, not a freshness mechanism.

**Where.** Entirely inside the adapter layer: `backend/src/ops/adapters/_http.py`,
`LiveBackend.get_json`. The domain and application layers never see it; `ops.domain` stays
framework-free (architecture test `backend/tests/architecture/test_domain_imports.py`).

**How.**
- *Key*: `get_json` freezes the GET into `(path, sorted frozen params)` via the module function
  `_key` in `backend/src/ops/adapters/_http.py` — same endpoint path and the same parameter
  values (query text, start, end, step, limit). Parameter order does not matter; different
  values always miss.
- *Scope/lifetime*: the dict lives on the `LiveBackend` instance. `LiveTelemetry`
  (`backend/src/ops/adapters/telemetry/live.py`) builds one backend set per instance, and the
  composition root (`backend/src/ops/entrypoints/composition.py`, `live_telemetry`) builds one
  `LiveTelemetry` per analysis run — so the cache is exactly "per run", as R09 scopes it. When
  the run ends the instance is dropped and the cache with it; nothing is shared across runs or
  processes.
- *What is cached*: only successful responses. Any failure (HTTP 4xx `PermanentError`,
  transport error, circuit open, `QueryBudgetExceeded`) raises before the store step, so
  failures are never cached and a later retry can succeed.
- *Hit path*: a hit is served without network, without a `QueryBudget.take` charge and without
  breaker/bulkhead involvement, and increments `cache_hits`.
- *Bypass*: `refresh=True`. The evidence re-run path (`backend/src/ops/adapters/telemetry/rerun.py`)
  passes `refresh=True` on every call (`PrometheusQuery.instant`, `LokiQuery.search`,
  `TempoQuery.search`, `TempoQuery.get`), because the evidence re-run contract ([telemetry](../operations/telemetry.md#evidence-and-degradation)) defines a re-run as a live
  refresh that must return the live result next to the stored snapshot — serving the run's own
  cached copy would silently echo the snapshot and fake a measurement. This matters in the CLI
  flow (`backend/src/ops/entrypoints/cli.py`, `cmd_rerun_evidence`), where `load()` and the
  re-runs share one `LiveTelemetry` instance and would otherwise collide.
- *Counters*: `LiveBackend.cache_status()` returns `{"hits", "entries"}`; it is included in
  `LiveBackend.status()` and rolled up per backend by `LiveTelemetry.cache_status()`
  (`backend/src/ops/adapters/telemetry/live.py`). The CLI evidence document records it next to
  the budget (`backend/src/ops/entrypoints/cli.py`, `cmd_rerun_evidence`: `"cache": live.cache_status()`),
  so every measured evidence artifact carries the counters R09 asks to record.
- *Honesty rules kept*: the `queries` audit list in `LiveBackend` still contains only queries
  actually issued to a backend (query provenance for the evidence drawer, R09); a cache hit adds
  no entry, so the drawer can never show a network query that did not happen.

**What it is not.** It is not a TTL cache (no expiry needed: a run's bounded queries are
time-fixed, and the instance dies with the run), not a shared cache across the two API
instances (AGENTS.md forbids process-local truth; a cross-instance query ledger would need the
shared store), and not an authoritative cache of shared safety state. Model context may consume a cached successful query within that run; evidence refresh deliberately bypasses it.

**Tests.** `backend/tests/unit/test_live_adapters.py`:
`test_exact_query_is_cached_per_run_with_counters`, `test_query_cache_distinguishes_parameters`,
`test_refresh_bypasses_the_cache_for_live_re_runs`, `test_failed_queries_are_never_cached`.

---

## 3. Scenario-title cache

**Why.** `/datasets` (`backend/src/ops/entrypoints/api.py`) lists every fixture file and its
organizer-supplied title for the launcher dropdown. The titles are display text only; the
docstring records the invariant that decision code never reads them (AGENTS.md: the domain must
not know scenario names or IDs).

**How.** `functools.lru_cache(maxsize=8)` on the module function `_titles(root)` in
`backend/src/ops/entrypoints/api.py`. Key = fixture root path; eviction = LRU over 8 roots;
invalidation = none (a process restart re-reads; acceptable because fixture titles are
immutable during a demo and the fixture adapter validates content separately on every load).
The heavy part — reading and parsing each scenario JSON — happens once per root per process.

---

## 4. Operator-UI query cache

**Why.** Pages poll real endpoints (incident status, platform status, inbox). Without a client
cache every mount and every poll would be an independent request and concurrent components
would duplicate fetches.

**How.** One `QueryClient` in `frontend/src/main.tsx` with `refetchInterval: 5000, retry: 1`;
in-memory only, no persister. Keys are `queryKey` arrays (`frontend/src/pages/*.tsx`); the same
key shares one in-flight request (dedup) and one cached entry. `staleTime` stays at the default
0 — this is a polling cache, not a TTL cache: live pages override the interval (2–4 s),
slow-changing endpoints use 15 s, and static-ish reads set `refetchInterval: false`
(`frontend/src/pages/Overview.tsx`, `frontend/src/pages/Other.tsx`). Writes go through the
`useSend` hook (`frontend/src/ui.tsx`), which calls `queryClient.invalidateQueries` for the
keys the caller lists, so a mutation forces the affected reads to refetch instead of waiting
for the interval. A failed fetch renders as an explicit error (`Pending` in `frontend/src/ui.tsx`),
never silently stale data.

**What it is not.** Not persistence: a reload starts empty, and the UI always re-asks the real
API (AGENTS.md: the UI must call real endpoints, never fabricate results). The API sends no
`Cache-Control`/`ETag` headers; every poll is a full response.

---

## 5. Deliberately not cached

| Not cached | Why | Authority |
|------------|-----|-----------|
| LLM responses | Runtime model reasoning must be real per run; a cached answer would fake the model call | AGENTS.md ("never fake model calls") |
| Idempotency keys, approvals, saga state | Two API instances behind the LB: any in-process cache would be process-local truth; the transactional store is the single source | `docs/architecture/adr/003-event-store-outbox-idempotency.md`, AGENTS.md |
| Persisted SLO versions and shared safety decisions | `config_yaml.load` caches only parsed file baselines by path/mtime and returns a deep copy. Effective persisted config, kill/shadow flags, approvals and quotas must be resolved from their current shared authority; file parsing is not permission to cache those decisions | `docs/architecture/contracts.md` |
| Fixture payloads | Re-parsed per request by `backend/src/ops/adapters/fixture/compact.py` / `advanced.py` / `datasets.py`; correctness (fresh bytes, explicit validation) is valued over the milliseconds saved; the OS page cache already absorbs the disk cost | plan.md fixture discipline |
| Evidence re-runs | A re-run is a live refresh by definition; it bypasses the per-run cache via `refresh=True` | [telemetry](../operations/telemetry.md#evidence-and-degradation), `backend/src/ops/adapters/telemetry/rerun.py` |

---

## 6. Known limitations

- The per-run cache has a low hit rate in current flows: `LiveTelemetry.load()` issues each
  bounded query once by construction, so the cache is protective (guards amplification if a
  stage or re-run batch re-issues an identical query within one run) rather than a
  performance win today. R09 mandates it regardless.
- `/evidence/rerun` (`backend/src/ops/entrypoints/insights.py`, `evidence_rerun`) builds a fresh
  `LiveTelemetry` per request, so each click gets a fresh cache *and* a fresh `QueryBudget`;
  query load is bounded per run/click, not globally. Sharing a budget across requests would be
  process-local truth across the two API instances, which AGENTS.md forbids; a cross-instance
  bound would have to live in the shared store and is intentionally out of scope.
- `STRATEGY.md` describes an offline browser model whose weights would be cached with the
  browser Cache API. That model path is not implemented anywhere in `frontend/` (no
  `onnxruntime-web`, no service worker, no `caches` usage in `frontend/src/`). Until it exists
  there is nothing to cache; the strategy text should not be cited as delivered behaviour.

---

## 7. Verification

Historical verification recipes from `backend/`; run them again for a fresh claim (the old implementation run is not repeated by this page):

```
uv run pytest tests/unit/test_live_adapters.py tests/unit/test_live_degradation.py tests/unit/test_resilience.py -q -p no:cacheprovider
uv run pytest tests/unit tests/architecture -q -p no:cacheprovider
uv run ruff format <changed files>
uv run ruff check <changed files>
```

Live-stack coverage of the cache (`backend/tests/contract/test_live_contract.py`) runs only with
the telemetry stack up and a dataset loaded; when absent it is recorded as blocked live
coverage, per the evidence skill's verification rules.
