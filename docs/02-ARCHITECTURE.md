# 02 — Architecture, technology and design patterns

Source: statement §§14, 18–20; figures 8–11; stack/README.md. Everything below is a proposed implementation unless marked mandatory.

## Stack decision (proposed)
**Locked in `09-BUILD-PLAN.md` §3 (audit 2026-12-04):**
- Python 3.14 via uv (installed on the host; bare `python` is the Store stub).
- PostgreSQL 17 (installed natively).
- LB: **Traefik native** (Path B, no Docker on this host; HAProxy has no native Windows build) or HAProxy in Docker (Path A).
- Docker Compose only on a Docker-capable machine. The native Windows binaries of the same pinned telemetry versions run otherwise.

The rest of this section stands. Original text: Python 3.12 or installed 3.11, standard-library dataclasses/Protocol/Decimal in domain, FastAPI + Pydantic at driving boundary, psycopg + PostgreSQL shared durable store, separate Python worker polling outbox with leases, HAProxy active readiness checks, React + TypeScript + Vite + simple component library/CSS, TanStack Query or polling. Use Docker Compose; pinned official images (Collector contrib 0.111.0, Prometheus 2.54.1, Loki 3.2.0, Tempo 2.6.0, Grafana 11.2.2) initially, test compatibility and pin verified versions. Grafana optional for operator UI but three backends + real Collector mandatory. Choose hosted/free accessible LLM via server-side OpenAI-compatible or provider adapter if team has access; no paid dependency required. Avoid large local models on CPU if latency unacceptable. Do not assume credits or exact endpoint compatibility. No Redis/Celery/Kafka/real Kubernetes unless needed; shared DB enough. Pin actual tested dependency versions and lockfiles. Reference stack estimates 6–8 GB free RAM with app; inspect local limits.

## Target repository (planning paths included)
```text
AGENTS.md  MASTER_PROMPT.md  PROGRESS.md  README.md
reference/official/          # immutable source snapshots
config/                      # slo.yaml, agent.yaml, adapters.yaml, policy.yaml
backend/
  pyproject.toml
  src/ops/
    domain/                  # entities, value objects, events, lifecycle, policies, ports
    application/             # commands, queries, eight typed stages, saga, agent orchestration
    adapters/
      telemetry/{fixture,prometheus,loki,tempo}/
      changes/                # Git, GitOps, audit, feature flags
      reasoning/              # llm, rules, fault
      remediation/            # simulated cluster and Git PR
      persistence/           # event store, outbox, projections, repositories
      notification/ clock/ observability/
    entrypoints/              # HTTP API, worker, CLI, dependency assembly
  migrations/
  tests/{unit,contracts,integration,architecture,chaos,acceptance}/
frontend/src/{api,components,features,pages,styles}/
infra/{compose,otel,prometheus,loki,tempo,lb}/
scripts/                     # seed, replay, smoke, test-all, demo, evidence export
runtime/                     # gitignored local demo state, synthetic git repo
artifacts/evidence/          # sanitized test evidence, not secrets
 docs/requirements/ docs/adrs/ docs/c4/  # planning and final documentation
```

## C4 sketches to implement (required documentation)
```mermaid
flowchart LR
 Operator[Human operator] --> UI[Operator web UI]
 UI --> LB[HAProxy]
 LB --> A[API A]
 LB --> B[API B]
 A --> DB[(Postgres events, projections, outbox)]
 B --> DB
 W[Independent worker] <--> DB
 W --> Reason[Reasoning adapters]
 W --> Git[Local Git PR and simulated controller]
 Source[Fixture replay / metric endpoint] --> C[Real OTel Collector]
 C --> P[Prometheus]
 C --> L[Loki]
 C --> T[Tempo]
 W --> P
 W --> L
 W --> T
 A --> C
 B --> C
 W --> C
```
Context diagram: operator, service owner, platform engineer, manager interact with one platform; fictional telemetry/change sources are external inputs; runtime model and Git PR target are adapters; no real payments. Container diagram must show both API processes, worker, shared store, load balancer, collector, per-signal backend, UI, fixture and live adapters, notification. Make final C4 docs match actual running system.

## Required ports (§19)
| Port | Contract and adapters |
|---|---|
| MetricsQuery | query typed selectors/time range/budget → canonical series + provenance/gaps; fixture and Prometheus |
| LogQuery | query by ids/selectors/time → normalized logs + original payload; fixture and Loki |
| TraceQuery | trace ID/search → canonical spans and join gaps; fixture and Tempo |
| ChangeEvent | list/resolve by time/object/source; fixture and local Git plus simulated GitOps/audit/flag sources |
| Remediation | dry_run, execute, inspect, compensate typed commands; simulated cluster and Git PR |
| Reasoning | structured proposal/tool request from evidence; LLM, rules, fault replay |
| Notification | publish domain event idempotently; local inbox/log adapter |
| AuditStore | append/load event stream, transaction with outbox and projections, replay |
| Clock | now; wall UTC and fixture replay implementations |
| IncidentCommand (driving) | dispatch commands and query views from API/UI; never direct DB mutations |

No domain imports FastAPI, Pydantic, psycopg, requests/httpx, SDK, OTel, Git/Kubernetes or adapter. Application may depend only on domain ports; composition root wires concrete adapters. Add import-boundary test, contract tests shared across adapters, runtime config switch with same incident/input. All outbound adapters have independent timeout, circuit breaker (closed/open/half-open), bounded concurrency bulkhead and retry budget; no retries for permanent errors or ambiguous non-idempotent side effects. Record circuit state and errors.

## Required patterns and observable implementation (§19)
| Pattern | Concrete proof |
|---|---|
| Pipes and Filters | eight typed stage envelopes; immutable evidence references, terminal stop reason; each stage test |
| Strategy + Specification | configurable exclusion predicates, budgeting strategies, recovery/autonomy policies, per-rule explanations |
| Chain of Responsibility | ordered guards: recent human → emergency → controller ownership → sync window → idempotency → blast radius → autonomy → approval; no model override; recheck before execution |
| State | explicit transition graph, commands enforce state & actor, invalid transition tests |
| Command + Saga | command precondition, dry run, idempotency, execute/inspect/compensate; reverse compensation audit |
| Transactional Outbox | event and dispatch/notification in same DB transaction, leases + recovery |
| Event Sourcing + CQRS | append-only events as authority; rebuild read projections from ordered stream; replay trajectory |
| Anti-Corruption Layer | normalize provider formats/labels/semconv/model output only at boundary, preserve raw |
| Circuit Breaker/Bulkhead/Retry Budget | independent adapter isolation, bounded retry, fault test |
| Observer/Domain Events | stage completion, human decisions, state changes publish to projections/audit/notifier; stages don't call UI |

Five ADRs minimum: 001 hexagonal stack/port choices; 002 SLO math, data coverage and errata; 003 durable state/outbox/idempotency; 004 GitOps-safe remediation and saga compensation; 005 runtime model guardrails outside model. Include decision, alternatives, consequences, test proof. Separate sixth ADR for operational tradeoffs if time permits. No claim of implemented patterns based on diagram alone.
