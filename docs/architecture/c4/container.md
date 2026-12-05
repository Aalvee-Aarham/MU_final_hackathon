# C4 level 2: containers

The native `scripts/stack-up.sh` starts the APIs, worker, LB and telemetry; `scripts/demo-up.sh` also starts local PostgreSQL and the UI. PIDs go to `runtime/pids.json`. State, approvals, leases, alerts and heartbeats live in shared PostgreSQL, not process-local authority. The failure-test references below are gates to run, not current PASS claims.

```mermaid
C4Container
  title Cha-Bagan Ops AI: containers
  Person(user, "SRE / platform engineer")
  System_Boundary(ops, "Cha-Bagan Ops AI") {
    Container(ui, "Operator UI", "Vite/React", "Calls real endpoints only")
    Container(lb, "Load balancer", "Traefik :8080", "Active /readyz check every 2 s; no retry middleware")
    Container(api1, "api-1", "FastAPI/uvicorn :8001", "Commands, queries, PR review, /platform/status, worker watchdog")
    Container(api2, "api-2", "FastAPI/uvicorn :8002", "Identical, independently startable")
    Container(worker, "worker", "Python process", "Claims outbox rows (lease), applies via adapters, verifies, runs the PR saga; plant exporter :9464")
    ContainerDb(pg, "PostgreSQL", "events, outbox, idempotency, incident_view, control, alerts, heartbeats, notifications")
    Container(col, "OTel Collector", "otelcol-contrib :4318 / :13133", "Receives OTLP; scrapes plant exporter")
  }
  System_Ext(git, "Local bare git repo")
  System_Ext(backends, "Prometheus / Tempo / Loki")
  Rel(user, ui, "Uses")
  Rel(ui, lb, "HTTP")
  Rel(lb, api1, "HTTP, health-checked")
  Rel(lb, api2, "HTTP, health-checked")
  Rel(api1, pg, "Transactions (events + outbox atomically)")
  Rel(api2, pg, "Transactions")
  Rel(worker, pg, "Claim / finish outbox, heartbeat, record via CommandService")
  Rel(worker, git, "patch, branch, merge --no-ff")
  Rel(api1, col, "OTLP/HTTP")
  Rel(worker, col, "OTLP/HTTP")
  Rel(col, backends, "Export")
```

| Container | Code | Start command | Failure behaviour (tested in) |
|---|---|---|---|
| api-1 / api-2 | `ops.entrypoints.api` | `INSTANCE_ID=api-N uvicorn ops.entrypoints.api:app --port 800N` | store down: 503 `/readyz`, read-only `/platform/status`, writes fail closed (`tests/chaos/test_drills.py::test_db_down`). A killed instance leaves the LB rotation (`tests/chaos/test_stack.py::test_kill_api2`; skipped unless `CHAOS_STACK=1` with the owned stack running) |
| worker | `ops.entrypoints.worker` | `python -m ops.entrypoints.worker` | a crash before or after the effect still produces one effect (`test_worker_before_dispatch`, `test_worker_after_dispatch`); a stalled worker fires `worker_stall` |
| PostgreSQL | `ops.adapters.store.postgres` | external | the only source of truth; migrations `backend/migrations/00N_*.sql` |
| Collector | `infra/otel/collector.yaml` | `otelcol-contrib --config=…` | an outage is labelled degraded and never blocks an action (`test_collector_outage`; skipped unless `CHAOS_STACK=1` with the owned stack running) |
| LB | `infra/lb/traefik.yml`, `dynamic.yml` | `traefik --configFile=infra/lb/traefik.yml` | 2 s active check; the measured removal time goes to `artifacts/evidence/lb-kill-api2/manifest.json` |
