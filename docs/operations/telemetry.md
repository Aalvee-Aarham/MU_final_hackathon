# Telemetry, replay and evidence

Requirements R7/R9/R10 distinguish file fixtures, real collection and real backend queries. They are separate gates. See [source semantics](../project/sources.md) and [scenario acceptance](../requirements/scenarios.md).

## Actual paths

- Fixture adapters normalize immutable organizer records into scoped evidence while retaining original payload/provenance.
- [Collector configuration](../../infra/otel/collector.yaml) receives OTLP and includes a Prometheus receiver scraping the local plant exporter. Metrics export to a Prometheus endpoint; logs/traces go to real Loki/Tempo.
- [Dataset loader](../../infra/otel/load-dataset.sh) backfills historical counter blocks with their original timestamps and replays OTLP logs/traces with a recorded offset. Historical backfill is not proof that the receiver collected metrics.
- [Live adapter](../../backend/src/ops/adapters/telemetry/live.py) issues bounded backend queries; [re-run adapter](../../backend/src/ops/adapters/telemetry/rerun.py) executes retained evidence queries again instead of echoing a stored result.

## Load a dataset safely

Destructive to prior local demo telemetry: the loader deletes previous fixture series and restarts Prometheus. First confirm current endpoint configuration and ownership of the local services; never aim this at a shared/production backend.

    bash infra/otel/load-dataset.sh I

Use a supported advanced letter or variant name from the input catalog. The loader records `runtime/telemetry/loaded.json`; the live contract expects `advanced/I`. Tempo may need time to join its ring and make sampled traces searchable; inspect actual readiness/query results rather than declaring success after a fixed sleep.

## Clocks and normalization

Counters stay on their historical evaluation clock; replayed OTLP uses the recorded per-signal ingest offset. Store original timestamp, query bounds, source IDs and run identity. Never join all signals by wall time without the offsets. Normalize old/new status attributes, reporter and exact service identity without collapsing similarly named services.

Counter gaps/resets, overlapping aggregates/subgroups, source/destination reporter differences and invalid histogram buckets remain explicit quality information. A missing span can be sampling, not proof that the callee never ran. Query budgets, time ranges, limits, timeout and independent client isolation protect the backends.

## Evidence and degradation

`POST /evidence/rerun` is the actual evidence refresh route; do not document the old proposed `/evidence/{id}` as implemented. The UI also shows retained scoped records and their provenance. Live refresh requires the correct loaded dataset and available backend; fallback must be explicit and labelled.

The live contract compares covered observations/findings and allows documented sampled/unsupported differences. Loki/Tempo loss can be partial/degraded; unavailable required metrics cannot become healthy empty data. File-only tests, Collector debug logs and historical block loading do not establish the full live query/receiver path.

See [testing](../development/testing.md) for the contract gate and [runbook](runbook.md) for outage diagnosis. Receiver/backend query outputs, trace IDs, query bounds and negative-path degradation belong in evidence, not in a screenshot-only report.
