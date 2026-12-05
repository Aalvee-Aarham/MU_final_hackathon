# Simulated remediation target and recovery

The plant is a synthetic local model, not an Envoy emulator or evidence of production recovery. It exists because supplied incident fixtures end at the decision window and cannot demonstrate post-action health. This page preserves the useful design from the old build plan while distinguishing current code from proposed behavior.

## Implementation and persisted state

- [Model](../../backend/src/ops/adapters/remediation/plant/model.py): deterministic calibration, pool/replica state, ticks, controllers and bounded window history.
- [Adapter](../../backend/src/ops/adapters/remediation/plant/__init__.py): dry-run, apply, inspect, persisted state and operation receipts.
- [Exporter](../../backend/src/ops/adapters/remediation/plant/exporter.py): local `:9464` Prometheus metrics scraped by the real Collector.
- [Executor](../../backend/src/ops/application/execution.py) and [verification](../../backend/src/ops/domain/verification.py): durable dispatch and cause/symptom/hold evaluation.

Live fields, desired state, out-of-band overrides, controller schedule, calibrated demand and recent windows are JSON-serializable shared-store state. Receipts are keyed durably; a restarted worker inspects before apply rather than repeating an effect.

## What the current model computes

The pool model uses `maxConnections + http1MaxPendingRequests`, with configured/default pending capacity. A nonpositive connection limit means no healthy upstream and UH rejection. It solves offered demand from retained run statistics and current fields; it does not select outcomes by scenario ID. Retry feedback uses the prior rejection fraction across observed attempt count, so restoring configuration need not immediately remove overload.

The replica-failure model handles a named crashing Pod; quarantine changes that replica's serving status rather than claiming an entire-service restart. Missing statistics or unidentifiable calibration means unknown/pending recovery, not fabricated healthy telemetry. Other protocols/mechanisms are not a claim of full network/proxy fidelity.

## Controllers and Git

Argo-style self-heal/backoff and Flux-style intervals model drift/reconciliation. Sync deny windows defer synchronization rather than proving active conflict. Git desired state uses the isolated local Git adapter; later emergency fields are preserved by structured patching. PR/CI/controller stages remain explicitly simulated even though the Git operations are real.

## Verification contract

- Only fresh post-action windows count toward recovery.
- `cause_removed`, `symptom_resolved` and the required hold remain separate true/false/unknown facts.
- A hold covers the applicable controller horizon plus policy margin; replay acceleration must not be presented as elapsed wall time.
- Persistent overload can trigger a bounded held follow-up action, while UH/unrecoverable failure escalates; there is no blind repeated rollback.
- A receipt or successful request never closes an incident. Current verified evidence plus an authorized human closure is required.

See [R6](../requirements/R06.md), [R11](../requirements/R11.md), [R12](../requirements/R12.md), [ADR 004](adr/004-gitops-safe-remediation.md) and [testing](../development/testing.md). Real infrastructure queries can measure the model's exporter, but that does not make the modeled target a real cluster.
