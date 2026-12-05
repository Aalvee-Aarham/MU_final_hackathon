---
name: chabagan-runtime
description: "Use when changing durability. Prove restart and failover."
---

# CHA-BAGAN durable runtime workflow

## When to Use
Use for R5/R13/R17: events, projections, PostgreSQL, outbox/leases, worker, replicas, load balancer, self-observability and alerts.

## Procedure
1. Follow `chabagan-project`; read R05/R13/R17, current store/worker/API wiring, infrastructure and catalog tests. Inspect the live host instead of assuming historical Windows or Docker instructions apply.
2. Preserve event-stream authority and transactional event/outbox/projection consistency. Use expected versions and durable scoped idempotency; coordinate schema/migrations with the owner before editing.
3. Keep approvals, control state, budgets and incident truth shared in PostgreSQL. A memory test adapter is not an acceptable runtime substitute or database durability proof.
4. Claim work with durable leases; dispatch outside the transaction, then persist receipt/outcome. Test crashes before effect, after effect and before receipt recording; inspect external effects before retrying.
5. Run two independently startable API processes and a separate worker behind active readiness checks. Preserve idempotency headers; do not blindly replay unsafe POSTs. Distinguish liveness, critical readiness and noncritical degraded mode.
6. Instrument real stage/tool/model calls and worker/queue state. Persist required alert fire/clear history, keep dead-man detection independent of the missing producer and distinguish platform health from monitored-target health.
7. Run scoped failure drills only against local synthetic/demo processes after inspecting scripts and confirming the database can be discarded. Read back shared events and external receipts after recovery.

## Pitfalls
- PostgreSQL tests truncate tables: never reuse the demo/history database or an unknown exported `DATABASE_URL`.
- Two threads do not establish independent API replicas. A passive LB config does not prove timed active failure removal.
- Queue acceptance or an HTTP success does not prove an external effect. Unavailable audit/shared truth must fail closed for writes.

## Verification
Run store/worker/alerts/rebuild tests and architecture checks from the catalog. Use the gated PostgreSQL and stack-chaos commands in `docs/development/testing.md`. Measure actual failover removal time, one logical effect under concurrent replay, lease recovery and persistent history. A skipped drill or in-memory failure injection is not a live infrastructure PASS.
