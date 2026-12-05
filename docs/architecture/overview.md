# Architecture and implementation map

This describes current source boundaries, not the original proposed repository skeleton. Acceptance targets remain in [requirements](../requirements/README.md); verification comes from executed evidence.

## Processes and data flow

    Operator → Vite/React UI → Traefik → API 1 / API 2
                                       ↘ shared PostgreSQL ↙
                                             ↑
                                      separate worker
                                       ↙           ↘
                           reasoning adapters    plant / local Git PR

    Fixture replay + plant exporter → OTel Collector → Prometheus / Loki / Tempo
    API + worker telemetry          → OTel Collector

The native [startup script](../../scripts/stack-up.sh) starts two independent API processes and the worker. [demo-up.sh](../../scripts/demo-up.sh) also starts user-owned PostgreSQL and the frontend. Traefik uses active `/readyz` checks; [Compose](../../infra/compose.telemetry.yml) is an alternative telemetry-only path, not a complete application deployment.

## Source layout

| Location | Responsibility |
| --- | --- |
| `backend/src/ops/domain/` | Framework-free values, SLO/counter arithmetic, evidence/mechanisms, lifecycle, capabilities, policy, guards and typed ports |
| `backend/src/ops/application/` | Command/query use cases, event folding/projections, staged analysis, investigation loop, execution, Saga, alerts and calibration |
| `backend/src/ops/adapters/` | Fixture/live telemetry, provider reasoning, PostgreSQL, clocks, synthetic plant, Git PR, notifications, config and instrumentation |
| `backend/src/ops/entrypoints/` | HTTP/CLI/worker, composition and dependency assembly |
| `backend/migrations/` | Coordinator-owned ordered schema changes |
| `frontend/src/` | `api.ts`, session, common UI and page modules; not the old proposed features/components tree |
| `config/` | File baselines for SLO, safety, topology and adapter selection |
| `infra/`, `scripts/` | Telemetry/LB configuration, startup, replay, scoped drills and evidence export |
| `runtime/` | Ignored local database, PIDs/logs, synthetic Git repository and replay state |
| `artifacts/evidence/` | Sanitized executed outputs and historical measurements |

Read the actual [backend manifest](../../backend/pyproject.toml), lockfile and [frontend manifest](../../frontend/package.json) before choosing dependency or tool commands. Python >=3.12 is the declared floor; old Windows interpreter advice is not a host requirement. Service binaries and pinned downloads are documented in [infra/BINARIES.md](../../infra/BINARIES.md).

## Core boundaries and ports

The domain imports only the standard library and its own modules. It does not import FastAPI, Pydantic, psycopg, HTTP clients, SDKs or adapters. Application code depends on domain/port shapes; entrypoints wire concrete adapters. [Architecture tests](../../backend/tests/architecture/) check the actual implemented boundaries, not every aspirational rule in old plans.

The required concerns are metrics/log/trace query, change events, remediation, reasoning, notification, audit/store, clock and driving incident commands. Actual protocol names/shapes are in [ports.py](../../backend/src/ops/domain/ports.py). Do not invent a new interface from an old diagram; trace its current definition and callers.

## Durable execution

An append-only event stream is authoritative. Commands load/fold state, enforce capabilities/guards, append with expected version and update projections/outbox transactionally. Durable idempotency and shared control/quota state are PostgreSQL-backed. The worker claims a lease, dispatches outside the transaction, inspects external receipt and records outcome; an interrupted effect is never blindly repeated.

Transactions use a bounded per-process psycopg pool; public file-config parsing is mtime-keyed, while safety decisions remain uncached shared truth. See [concurrency](concurrency.md), [caching](caching.md), [contracts](contracts.md), [event/outbox ADR](adr/003-event-store-outbox-idempotency.md) and [remediation ADR](adr/004-gitops-safe-remediation.md).

## Clocks, models and safety

Persist UTC and display Asia/Dhaka. Replay decision time, per-signal backend offsets and operational lease/budget time are distinct; see [D6](decisions.md#d6).

Real LLM calls can select bounded reads, influence admissible attribution and provide validated critique. The deterministic ladder plans remediation. The model does not set policy/state, approve, close or access a shell. All structured output is validated in code; missing provider access yields explicit non-AI fallback, not a fabricated model result. See [model ADR](adr/005-runtime-model-guardrails.md).

Plant/controller recovery is synthetic and must remain labelled; Git branch/commit/diff operations are real local Git, while PR hosting, CI checks and controller sync have explicit simulation boundaries. See [simulated plant](simulated-plant.md) and [limits](../project/limitations.md).

## Mandatory pattern map

| Pattern | Implementation entry point |
| --- | --- |
| Pipes/filters | `application/stages.py`, `entrypoints/pipeline.py` |
| Strategy/specification | `domain/slo.py`, `domain/counters.py`, policy and verification values |
| Guard chain/state | `domain/guards.py`, `domain/lifecycle.py`, `application/commands.py` |
| Command/Saga | `application/commands.py`, `execution.py`, `saga.py` |
| Event sourcing/CQRS/outbox | `domain/incident.py`, `application/projections.py`, `adapters/store/postgres.py` |
| Anti-corruption layer | Fixture/live/provider adapters; raw source and canonical scoped IDs |
| Circuit/bulkhead/retry budget | `adapters/_resilience.py` and individual client settings |
| Observer/events | `application/bus.py`, persisted domain events and notifier |

Paths indicate where to inspect; they do not establish pattern completeness or passing behavior. The [C4 context](c4/context.md), [container view](c4/container.md), [decision register](decisions.md) and [five ADRs](adr/README.md) provide the complementary views.
Optional [integrations/auth/chat](../operations/integrations.md) add guarded webhook, human collaboration, custom synthetic scenarios and API OIDC boundaries. Their local-fake tests are not live external-service verification.

