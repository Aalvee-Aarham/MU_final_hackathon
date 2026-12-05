# Stable decision register (D1–D24)

These IDs preserve references from the historical root build plan and code comments. They are design decisions, not completion claims. Current source/configuration and the linked ADRs explain implementation; official requirements take precedence. Host inventory, provider picks and completed task assignments are intentionally not copied into this register.

## D1

Python with `uv`; the backend declares Python >=3.12 and checks in `.python-version`/`uv.lock`. Use the compatible project interpreter. The original Windows Store-stub advice was host-specific, not a general ban on a working `python` command.

## D2

FastAPI/Pydantic belong at the boundary. The domain is standard-library-only Python with typed ports; numerical and safety/lifecycle decisions remain code. [ADR 001](adr/001-hexagonal-core.md).

## D3

A shared PostgreSQL store via psycopg/raw SQL owns events, outbox, idempotency, projections, corrections, control and quotas. The original native version choice was PostgreSQL 17; inspect actual setup rather than assuming it is installed. No process-local runtime substitute.

## D4

Use the project-pinned telemetry versions/configs, with changes recorded and verified. Binary provenance/checksums live in [infra/BINARIES.md](../../infra/BINARIES.md); do not advertise those as the latest upstream releases.

## D5

Active readiness checks are mandatory. The implemented native LB is Traefik with `/readyz` every 2 seconds; no unsafe POST retry middleware. HAProxy was the Docker alternative in the original design, not the current default. Passive failure handling alone is not timed active failover proof.

## D6

Initial replay decision time is `context.decision_time` when supplied, otherwise `window.end`. Subsequent incident decisions use the injected progression relative to open time. Persistence is UTC; display Asia/Dhaka with UTC accessible. Operational duration/leases and per-signal backend ingest offsets remain separate from replay timestamps.

## D7

Each burn tier independently reports FIRING, NOT_FIRING or INSUFFICIENT_DATA from long AND short windows. Five-minute fixtures cannot measure long history: show labelled clean-prior/sustained projections. Tier 1 may raise a labelled provisional page when its short burn reaches the configured threshold while long coverage is insufficient; lower tiers record watch. Time-to-page is an assumption-based projection, never measured future behavior. Full-length input still needs valid coverage; 72 hours of timestamps alone does not eliminate gaps. [ADR 002](adr/002-slo-math-and-errata.md).

## D8

SEV-1 follows an edge page/provisional-page decision; SEV-2 is degradation without a page or a scoped subset failure; SEV-3 is an anomaly without measured impact. Declined attribution retains independent impact severity. Log volume and similar names never establish severity/blast radius.

## D9

Human recency is inclusive: age <= 30:00 on the decision clock holds, as do unknown/ambiguous principals. Test 29:59, 30:00 and 30:01. Approval cannot override a hard refusal or invalid target.

## D10

Real runtime reasoning uses the configured provider adapter; deterministic rules are explicitly non-AI fallback and the fault adapter goes through the production validator. No training on fixture/generator ground truth. Provider/model choice is environment configuration, not a durable skill invariant. [ADR 005](adr/005-runtime-model-guardrails.md).

## D11

One structured step per provider call, with tool intent inside validated output rather than unvalidated native dispatch. The original plan preferred strict provider `json_schema`; later integration added `json_object` modes and role-scoped completion. The local schema/guard validator remains authoritative in every mode.

## D12

React/TypeScript/Vite with TanStack Query polling; no SSR or streaming dependency. Native demo startup points the dev proxy at the LB. Manual Vite startup defaults to one API unless `VITE_API_TARGET` is set; there is no claim of a production static-host deployment.

## D13

Events are authoritative; append, projection update and outbox decision commit atomically. Projections can be rebuilt/compared. Worker dispatch uses durable leases and `FOR UPDATE SKIP LOCKED`. [ADR 003](adr/003-event-store-outbox-idempotency.md).

## D14

Unique scoped key plus canonical payload digest. Same key/digest returns original or pending result with replay audit; different digest conflicts. Resolve fields/IDs before business idempotency and apply it before state preconditions, while establishing the HTTP actor first. Shared uniqueness and receipt inspection, not an in-process lock, protect effects.

## D15

Use a real isolated local Git repository for branch/commit/diff/merge and structured field patches, never a blanket revert that discards later emergency changes. PR hosting, CI scope/YAML checks and synthetic controller sync are labelled simulations. Named human exact-diff review precedes merge; no runtime model approval. [ADR 004](adr/004-gitops-safe-remediation.md).

## D16

The [simulated plant](simulated-plant.md) supplies synthetic fresh post-action windows from persisted calibration/configuration and controller state. Fixture-end data and HTTP success cannot prove recovery. Label model provenance and separate measured infrastructure from synthetic target behavior.

## D17

Corrections persist by mechanism/protocol/reporter/ownership/field context, not fixture IDs or embeddings. Reuse can influence admissible ranking with provenance; current evidence, vetoes and safety guards still apply.

## D18

Preserve the five [ADRs](adr/README.md) covering hexagonal boundaries, SLO/errata, durable state/idempotency, GitOps-safe remediation and model guardrails. C4 [context](c4/context.md) and [containers](c4/container.md) must describe the actual process topology. Acceptance is not proof of current test status.

## D19

Persist required SLO/controller/worker-stall alerts and fire/clear history. An API watchdog evaluates worker heartbeat/queue age independently of the worker. Inspect [alerts.py](../../backend/src/ops/application/alerts.py) and actual telemetry sources; do not claim every self-alert is based on a live Prometheus query merely because the original plan proposed that.

## D20

Pinned official fixtures are immutable. Adapter/file selection may know dataset names; domain/application decisions must not depend on scenario labels, descriptions, expected outputs or generator branches. Architecture/metamorphic checks are distinct from official fixture validation.

## D21

Seeded demo identity uses `X-Demo-User`, `X-Demo-Role` and owner scope, enforced by the server's capability matrix. Agent/system identities do not come from browser headers. SRE human closure and platform mesh/PR approvals remain separate. This is not production authentication.

## D22

Stable run-scoped records preserve raw source identity/fingerprint and provenance. Short evidence/candidate aliases resolve server-side within that scope; unknown/foreign IDs are not substitute evidence. See [contracts](contracts.md).

## D23

Use explicit evidence labels: implemented, simulated, measured, proposed, not tested. Preserve command, revision, source/configuration, actual output and limitations. No invented scores, model usage, elapsed holds or recovery claims.

## D24

File baselines in `config/` remain declarative and boundary-validated. The implemented `PATCH /slo/config` versions merged SLO config in shared `config_versions`; previews/exports read the effective version with degraded/fail-closed semantics. The original plan's blanket assertion that every policy/adapter file is automatically versioned at startup is not an implemented guarantee. [Configuration](../operations/configuration.md), [limitations](../project/limitations.md).
