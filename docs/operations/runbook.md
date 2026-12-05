# Local operations and troubleshooting

All actions target owned local synthetic processes. Inspect current PID files, endpoint configuration and database ownership before starting/stopping/resetting anything. Do not run chaos or resets to investigate a documentation change.

## Health checklist

1. Query `/healthz` for API process liveness and `/readyz` for shared-store/migration readiness through the LB.
2. Inspect `/platform/status` for instance identity, store, worker heartbeat/queue, adapter/Collector state, own SLO and alert history. Missing model/telemetry is degraded, not automatically an API readiness failure.
3. Confirm both API processes, a separate worker and active LB configuration. A working direct API URL proves neither replica independence nor failover.
4. Inspect real Prometheus/Loki/Tempo readiness and queries for the loaded replay. Never substitute file results for a live gate.
5. Check the latest run/incident/history and the worker's recorded receipt; request acceptance is not completion.

Use `runtime/logs/` and the scoped evidence directory privately. Redact connection strings/keys and never publish environment files or private model reasoning.

## Common failures

| Symptom | Check / safe next step |
| --- | --- |
| Startup reports BLOCKED but exits | `scripts/stack-up.sh` can skip missing binaries. Install/verify the pinned binary and inspect component readiness; do not call the whole stack healthy. |
| UI cannot reach API | Confirm `VITE_API_TARGET`, LB readiness and configured API ports. Manual frontend startup defaults to API 1; demo startup sets LB target. |
| `/readyz` is 503 | Confirm owned PostgreSQL and applied migrations. Schema changes belong to the coordinator; use the CLI migration command only against the intended database. |
| Worker queue not draining | Inspect heartbeat, leases and pending/dead rows through supported views; do not manually mark effects successful. Restart only the owned worker and verify inspected receipt/recovery. |
| Real-model run returns rules | Inspect nonsecret `/agent/config`, offline overrides, provider attempt/error evidence and available server-side configuration. Label fallback as non-AI; never fabricate a response. |
| Live contract skips | Check that `advanced/I` is loaded, each backend is ready and Tempo traces are searchable. Record BLOCKED coverage until the contract actually runs. |
| Plan cannot execute | Read every guard, exact digest, actor capability, quota, kill switch and target precondition. A hold is not an implementation defect to bypass. |
| Cause removed but incident not closable | Inspect fresh symptom samples and required hold, including controller reconciliation horizon. No data is pending; only authorized SRE closure after current verification resolves it. |
| Action quota exhausted | Preserve the refusal/history. Rehearse on an explicitly disposable environment; do not weaken checked-in policy to make a demo appear successful. |

## Replay projections after an upgrade

Read-only verification against the intended shared database:

    (cd backend && uv run python -m ops.entrypoints.cli rebuild --verify)

`--write` replaces stored projections from retained events. Use it only after inspecting a mismatch and confirming the target/ownership, then rerun verification:

    (cd backend && uv run python -m ops.entrypoints.cli rebuild --write --verify)

Never reset events to conceal a replay failure. See [event-store ADR](../architecture/adr/003-event-store-outbox-idempotency.md).

## Drills and recovery

`kill-api.sh`, `collector-outage.sh`, `restart_persistence.py` and stack-chaos tests stop processes or modify synthetic state. Inspect each script and its prerequisites first; use an isolated owned setup and a disposable database where required. Measure active-LB removal time and inspect the surviving API/history, one logical effect and durable receipt after recovery. Exact commands and limitations belong in [test evidence](../development/testing.md#evidence-and-reporting).
