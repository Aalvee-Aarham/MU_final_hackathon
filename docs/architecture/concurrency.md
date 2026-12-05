# 10 — Concurrency model

How multiple simultaneous requests, two API instances and the worker interact without corrupting state or applying an effect twice. Thesis: **correctness is enforced by the shared PostgreSQL store, not by Python locks or process memory.** Business truth is shared, so either API can handle a request (R17). Per-process pools/caches/admission counters exist but are not approval, idempotency or incident authority.

Code references are to `backend/src/ops/`.

## Topology

- Two interchangeable API processes (`INSTANCE_ID=api-1`, `api-2`) behind Traefik with an active health check on `/readyz` every 2 s (`infra/lb/dynamic.yml`). The LB has **no retry middleware** on purpose: blindly replaying a POST is exactly the double-apply bug the idempotency layer exists to prevent.
- One separate worker process polling the outbox (`entrypoints/worker.py`), single row at a time.
- An API watchdog checks worker heartbeats; SDK/pool/resource-management threads may also exist. None is a substitute for shared decision state.

## Mechanisms at a glance

| Concurrent event | Guarantee | Enforced by |
|---|---|---|
| Two commands append to the same incident | Optimistic lock; loser retries | `UNIQUE(stream_id, version)` + 3-attempt retry loop — `adapters/store/postgres.py:53`, `application/commands.py:210` |
| Same request sent twice (any instance) | Replayed or rejected, never re-executed | `idempotency` table `PRIMARY KEY(scope, key)` — `application/commands.py:60` (`_Gate`) |
| Two workers claim the same outbox row | Impossible; lease isolates | `FOR UPDATE SKIP LOCKED` + 30 s lease — `adapters/store/postgres.py:193` |
| Worker dies mid-effect | Inspected by idempotency key, never re-applied | Claim commits before the effect; `application/execution.py:239` |
| Action budget under racing approvals | Atomic hourly cap | `INSERT … ON CONFLICT … WHERE executed < limit` — `adapters/store/postgres.py:159` |
| Two watchdogs race to fire `worker_stall` | One alert row | Unique firing index on `alerts` — `adapters/store/postgres.py:250` |
| Outbound dependency floods | Bounded calls, circuit opens | Breaker + bulkhead + retry budget — `adapters/_resilience.py` |

## 1. Concurrent commands: optimistic concurrency + retry

Every incident is an append-only event stream. A command opens a transaction, loads the stream, folds state, computes events, and appends with the version it expected. If another request committed first, the `UNIQUE(stream_id, version)` constraint makes the insert fail as `ConcurrencyConflict`; the command service **retries up to 3 times** with fresh state inside a new transaction, then surfaces a typed error telling the client to retry (`application/commands.py:198-248`). No locks are held while the handler thinks; the database is the arbiter.

Each transaction wraps events + outbox rows + projection + idempotency settlement together (transactional outbox, D3/D13/D14), so there is no window with an event but no dispatch, or a settled key without its events. Transactions borrow a connection from the per-process bounded psycopg pool and **fail closed** if the store is unavailable: no store, no decision recorded, no action taken (R5).

## 2. Duplicate requests: idempotency gate

Handlers call `gate()` after resolving identifiers, before authorisation. `claim_key` does `INSERT … ON CONFLICT (scope, key) DO NOTHING`, and the scope is `incident:<id>:<command-type>`:

- **New key** → proceeds; the key is settled (with the result body) in the same transaction as the events.
- **Same key + same payload digest** → append `action_replayed`, return the original result (200). The replay event itself commits.
- **Same key + different payload** → `409 IDEMPOTENCY_KEY_REUSED` (`application/commands.py:60-109`).

Because the check is a database primary key, this is correct across both API instances and the worker, with no coordination between them.

## 3. Worker concurrency: leases, `SKIP LOCKED`, crash safety

The claim is one atomic statement: `UPDATE outbox SET status='leased', lease_owner=…, attempts=attempts+1 WHERE id = (SELECT … WHERE pending-now OR lease-expired ORDER BY available_at, id FOR UPDATE SKIP LOCKED LIMIT 1)`. So:

- One unexpired lease owner claims a row at a time. After lease expiry a replacement can reclaim it; external idempotency/receipt checks remain necessary when an old worker was merely slow.
- A crashed worker's rows are **reclaimed automatically when the lease expires**; the lease is owner-checked on renew and finish, so a slow old owner cannot stomp a new one.
- The claim **commits on its own transaction before the side effect runs** — the external effect always happens outside a DB transaction.

Crash between effect and receipt is the hard case: on retry, `execute_action` first **inspects the target by idempotency key** (`execution.py:239`). A found prior effect is finalised from the inspection receipt, never re-applied; an ambiguous inspection escalates as `uncertain`. Failures retry with exponential backoff (`2·2^attempts`), dead-letter after 5 attempts. Before any effect: kill switch read, full guard re-check, and current-value precondition (stale → refuse and replan).

## 4. Shared budgets and races elsewhere

- **Action quota**: one atomic upsert per hour bucket; the `WHERE executed < limit` guard makes the cap hold no matter how many approvals race (`postgres.py:159`).
- **Kill switch / control values**: stored in the shared `control` table with optimistic versioning (`write_control`), readable instantly by both APIs and the worker — no process-local copy.
- **Watchdog alert dedup**: both API instances race to fire `worker_stall`; the partial unique index on firing alerts means exactly one row is inserted (`postgres.py:250`).
- **Event-sourced reads**: projections are rebuilt from the ordered stream, so concurrent reads either see the pre- or post-commit state — never a torn write.

## 5. Outbound adapters: bulkhead, breaker, retry budget

Every external dependency (Prometheus, Loki, Tempo, LLM, Git) is wrapped independently (`adapters/_resilience.py`, `_http.py`): circuit breaker (3 failures → open, half-open trial after 30–60 s), a bounded-concurrency bulkhead (default 4 concurrent calls, 1 s acquire timeout), and a retry budget that never retries `PermanentError` or ambiguous non-idempotent effects. One degraded provider cannot exhaust threads or cascade. The LLM adapter additionally rotates a key pool on 429/401/403/404/503 (`adapters/reasoning/llm/adapter.py`).

## 6. Fallback and degradation layers

What happens when a dependency goes down — layered, and always observable:

| Failure | Behaviour | Where |
|---|---|---|
| One API instance dies | Traefik health check pulls it from rotation; traffic flows to the other. No retry middleware (a retried POST is a double-apply risk) | `infra/lb/dynamic.yml` |
| Store unavailable | **Fail closed** — no decision recorded, no action taken; readiness flips false, the LB pulls the instance. No in-memory fallback: that would fake durability | `adapters/store/postgres.py:292` |
| LLM provider fails | Provider chain tries the next (e.g. Groq → Gemini); within one provider, the key pool rotates on 401/403/404/429/503 first | `adapters/reasoning/llm/adapter.py:311` (`ChainReasoning`) |
| Every LLM provider fails | Agent falls back to the deterministic rules adapter — tracked as `fallback_used` + a `provider_fallback` trajectory event, labelled `"[rules fallback - not an AI demonstration]"`, never passed off as model output | `application/agent.py:288` |
| Kill switch flips mid-call | The in-flight call is cancelled and the chain **stops** — no fallback runs after a cancellation | `adapter.py:336` (`cancel`) |

Details worth stating precisely:

- The provider chain is configured by env prefix: `LLM_*` first, then `LLM_FALLBACK_`, `LLM_FALLBACK2_`, `LLM_FALLBACK3_` in order (`entrypoints/composition.py:26`). Every provider is a real model, so output still passes the same validator — fallback never skips validation.
- Fallback is observable, not silent: `provider_attempts` and per-model hit-rate stats are recorded (`adapter.py:367`), and the chain reports `fallback_errors` in its metadata.
- Telemetry fixture-vs-live is a config **selection** (`config/adapters.yaml` `metrics:`), not a runtime fallback.
- Evidence tests: `backend/tests/unit/test_provider_hit_rate.py`, `test_live_degradation.py`, `test_resilience.py`.

One-breath version:

> The load balancer fails over between API instances on failed readiness; the reasoning chain falls back across real LLM providers with rotating key pools; only when all models are down do we degrade to the deterministic rules adapter, explicitly labelled so it is never mistaken for AI output. The one thing that never falls back is the state store — it fails closed, because a fallback there would mean faking durability.

## One-breath summary for Q&A

> Both API instances are stateless, so concurrency is decided by PostgreSQL: version conflicts on the event stream retry, idempotency keys replay or reject duplicates, `FOR UPDATE SKIP LOCKED` plus leases partition the outbox, and budgets are atomic SQL. The worker commits its claim before acting and recovers a crash by inspecting the idempotency key — an effect is never applied twice.
