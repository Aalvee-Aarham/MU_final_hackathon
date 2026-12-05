# Data, HTTP and event contracts

This page describes implemented interfaces, not the old suggested endpoint list. Check [routes.py](../../backend/src/ops/entrypoints/routes.py), [api.py](../../backend/src/ops/entrypoints/api.py), [insights.py](../../backend/src/ops/entrypoints/insights.py) and the running `/openapi.json` before changing a client. Coordinate schema/DTO changes; do not silently change requirement semantics.

## Identity and records

Records preserve stable scoped identity, raw payload/source reference, original/effective timestamps, normalized object/service identity, provenance and explicit gaps. Evidence uses short aliases backed by a run-scoped registry; an alias is not a global ID. Model context is not allowed to invent evidence or use public scenario labels as features.

| Record | Important contents |
| --- | --- |
| Observation/evidence | Signal, adapter/source, bounded query/parameters/time, source IDs, raw reference, quality/gaps and scoped alias |
| SLO result | Objective/config version, population, raw/eligible successes/failures, exclusions/counterfactuals, tier coverage/burn, measured/estimated budget, latency/slices |
| Attribution | Mechanism-compatible candidates, exact target/fields/change refs, supporting/contradictory evidence, alternatives and abstention; proposed and human-confirmed are distinct |
| Plan/action | Stable IDs and digest, typed target/change/preconditions, reversibility, blast scope, autonomy, guards, approval and idempotency class |
| Approval | Named actor/capability, exact plan/action digest, decision/rationale and validity; edits invalidate old approval |
| Execution/verification | Attempt/receipt/effect, cause removed, symptom resolved, fresh samples/hold and evidence; not an automatic closure |
| Trajectory/correction | Summary, tool/validated result, guards, adapter/provider provenance, usage or unknown, duration/budgets, previous decision and human rationale |

Canonical shapes are in the domain and ports; boundary Pydantic request bodies forbid extra fields on the durable routes. Preserve null/unknown/no-data rather than replacing them with zero.

### Canonical record fields (design contract)

Every record has a stable scoped ID (run/dataset identity + source + original id or canonical fingerprint), schema version, provenance, observed_at UTC, ingestion time, raw payload reference. Store original timestamp/offset; render Asia/Dhaka. Distinguish immutable observation and mutable projection. Same source/entity/window/event deduped; different source or entity separate until explicitly correlated. Source file hash, seed, reading and replay time are metadata not features for decision logic.
- Request: route/service, outcome, attempt_number, is_canary, mesh_rejected, latency_ms, request_id if supplied. Derive compact original ID from row index; scope to run. No fabricated logical ID if absent. Metric: name, full normalized labels, kind counter/gauge/histogram, window/time and sample value or null, original series ID. Log: service, level, raw message, normalized attrs, trace/request IDs. Span: trace_id/span_id/parent, kind, service, times, status, attrs, orphan/missing flag. Change: source, repo/path/resource/field, prior/current values, author/merger/principal/actor, signed, commit/merge/sync times, change-record ID, emergency evidence. Keep missing values null.
- EvidenceRef: id, signal, adapter, query string + parameters/time bounds, source record IDs, normalized identity, quality/gaps, original raw reference. IDs must resolve within same run/incident scope. Live links reissue real bounded query and expose result. No invented evidence.
- SloResult: objective, population, eligible/success/fail counts, SLI/error rate, per-rule matched/removed counts, counterfactual without each rule, coverage, source path, four long+short tier results (burn, threshold, status), budget consumed/remaining + measured/estimated tag, latency, merchant/route slices, reset/gap, config version. `unknown` != zero; `no_data` != healthy.
- AttributionProposal: candidate list {target, fields[{path,before,after}], change refs, mechanism, evidence refs, supporting/contradictory findings, ruled-out alternatives}, evidence gaps, suggested cause or abstention question, no invented probability. Human decision with actor/rationale/version. BlastRadius: exact graph edges, impacted routes/pods/merchants, user vs internal counts, severity/reason, retry amplification.
- Plan: ordered action list with ladder level, typed target/field, expected current value/version, desired value, idempotency class, reversible/undo, blast scope, preconditions, dry-run, guard results, autonomy required, approval digest and expiry. Approval: exact plan hash + action arguments, actor/role/time/rationale, state. Edit invalidates previous approval. Action: stable key + canonical payload digest, result, attempts, external receipt, saga step, compensation, actor/time/evidence. Verification: cause_removed, symptom_resolved, hold start/end, samples/evidence, SLO config, budget. Closure: human actor, rationale, verified record, measured/estimated budget. Trajectory: step number, input digest, short reasoning summary, tool+args/result, guards, duration, tokens (unknown if provider doesn't report), remaining budgets. Store summaries, not private model chain of thought or credentials.

Field names above are the design contract; inspect the domain dataclasses for exact attribute names before writing a client.

## HTTP identity and error behavior

Default demo mode uses `X-Demo-User` and `X-Demo-Role`; owner-scoped operations also use `X-Demo-Service`. In `AUTH_MODE=oidc`, the server verifies the bearer JWT and human role mapping instead, ignoring demo headers; the browser does not yet implement that sign-in flow. Only sre/platform/owner/manager are accepted from HTTP. Internal agent/system principals are not browser roles. Some previews/status endpoints intentionally have no demo identity requirement; this is a local demonstration, not a production authorization scheme.

After establishing the actor, business commands validate fields, resolve IDs, gate idempotency, check capability/approval and enforce lifecycle/preconditions. Refused operations are audited where defined by the command service. Domain errors use `{error, message, detail}` and [the actual map](../../backend/src/ops/domain/errors.py): 422 validation, 404 unknown ID, 403 capability refusal, 409 state/approval/policy/digest/idempotency conflict, 503 unavailable critical dependency; authentication can return 401 and admission control can return 429/503.

`X-Instance-Id` identifies the serving API; `X-Request-Id` is echoed when supplied. A replayed command may return `X-Idempotent-Replay: true`. Only the action execution route explicitly reconciles an `Idempotency-Key` header with its optional body key; do not assume all request models consume that header.

## Implemented HTTP inventory

Routes below have no `/api` prefix. Placeholder names match the source (including the allowed lifecycle `verb`).

| Method | Path | Purpose |
| --- | --- | --- |
| DELETE | `/scenarios/custom/{slug}` | Current synthetic scenario endpoint; see source and integration guide |
| GET | `/agent/config` | Nonsecret reasoning-chain/config summary |
| GET | `/auth/me` | Current identity endpoint; see source and integration guide |
| GET | `/calibration` | Explicit local-label metrics/denominators |
| GET | `/chat/directory` | Current collaboration endpoint; see source and integration guide |
| GET | `/chat/{key}/messages` | Current collaboration endpoint; see source and integration guide |
| GET | `/control` | Effective shared controls/policy view |
| GET | `/datasets` | Input/fixture-set launcher catalog, not decision features |
| GET | `/evidence-matrix` | Stored manifest index, not fabricated readiness |
| GET | `/export/rules` | Effective OpenSLO/Prometheus representation |
| GET | `/healthz` | Process liveness |
| GET | `/history/{entity_id:path}` | Append-only entity history |
| GET | `/incidents` | Filtered/paginated incident views |
| GET | `/incidents/{incident_id}` | Folded incident detail |
| GET | `/incidents/{incident_id}/coverage` | Current incident review/control endpoint; see source and integration guide |
| GET | `/incidents/{incident_id}/decision-diff` | Recorded adapter proposal comparison |
| GET | `/incidents/{incident_id}/guard-preview` | Read-only guard chain on the plan the top proposed cause would get; records nothing |
| GET | `/incidents/{incident_id}/pir` | Post-incident review |
| GET | `/incidents/{incident_id}/postmortem` | Current incident review/control endpoint; see source and integration guide |
| GET | `/incidents/{incident_id}/trajectory` | Persisted trajectory |
| GET | `/integrations/slack/demo/channel` | Current integration endpoint; see source and integration guide |
| GET | `/platform/status` | Public local health/degraded report |
| GET | `/preview/counters` | Stateless 72-hour counter preview |
| GET | `/preview/slo` | Stateless compact-fixture SLI/impact preview |
| GET | `/readyz` | Shared DB/migration readiness |
| GET | `/runs` | Recent durable runs |
| GET | `/runs/{run_id}` | Run progress |
| GET | `/scenarios` | Current synthetic scenario endpoint; see source and integration guide |
| GET | `/scenarios/template` | Current synthetic scenario endpoint; see source and integration guide |
| GET | `/services` | Fixture service directory |
| GET | `/shadow/report` | Current incident review/control endpoint; see source and integration guide |
| GET | `/slo` | Effective SLO config and metadata |
| GET | `/slo/versions` | SLO configuration history |
| GET | `/tasks` | Current collaboration endpoint; see source and integration guide |
| PATCH | `/incidents/{incident_id}` | Authorized severity change |
| PATCH | `/slo/config` | Authorized merged/versioned SLO config edit |
| PATCH | `/tasks/{task_id}` | Current collaboration endpoint; see source and integration guide |
| POST | `/chat/{key}/cards/{card_id}` | Current collaboration endpoint; see source and integration guide |
| POST | `/chat/{key}/clear` | Current collaboration endpoint; see source and integration guide |
| POST | `/chat/{key}/messages` | Current collaboration endpoint; see source and integration guide |
| POST | `/control/flags` | Synthetic fault flags, not arbitrary execution |
| POST | `/control/kill-switch` | Authorized shared kill-switch change |
| POST | `/evidence/rerun` | Bounded live refresh of retained evidence queries |
| POST | `/incidents/{incident_id}/actions` | Idempotently queue execution |
| POST | `/incidents/{incident_id}/actions/{action_id}/pr-review` | Named platform review of an exact diff |
| POST | `/incidents/{incident_id}/approvals` | Exact digest approve/reject/escalate |
| POST | `/incidents/{incident_id}/attribution` | Confirm/correct/decline a cause |
| POST | `/incidents/{incident_id}/attribution/suggest` | Current incident review/control endpoint; see source and integration guide |
| POST | `/incidents/{incident_id}/autonomy` | Authorized autonomy change |
| POST | `/incidents/{incident_id}/closure` | Authorized human closure after verification |
| POST | `/incidents/{incident_id}/plans` | Propose/edit a typed ladder plan |
| POST | `/incidents/{incident_id}/verification` | Human return-to-planning request, not a client-supplied recovery result |
| POST | `/incidents/{incident_id}/{verb}` | `reopen`, `escalate`, `resume` or `takeover` |
| POST | `/integrations/alertmanager` | Current integration endpoint; see source and integration guide |
| POST | `/integrations/slack/demo/click` | Current integration endpoint; see source and integration guide |
| POST | `/integrations/slack/interactions` | Current integration endpoint; see source and integration guide |
| POST | `/runs` | Queue a recorded fixture run; live source is not wired end to end |
| POST | `/scenarios` | Current synthetic scenario endpoint; see source and integration guide |
| POST | `/tasks` | Current collaboration endpoint; see source and integration guide |

The older proposed `/evidence/{id}`, `/observations`, `/revisions` and `/postmortems/{id}` are not the implemented routes above. Do not create clients from the historical list. `scripts/check_docs.py` compares this inventory to the actual decorated application routes.

## Representative write semantics

Start a recorded run with `source=fixture`, `dataset`, optional `reading`/`seed`; dataset selection remains in the fixture adapter. Cause confirmation names `candidate_id`; correction supplies a structured `candidate` and nonempty rationale, cited evidence and ruled-out alternative. Capability/scope applies to owner review too. A declined zero-candidate proposal can be corrected; previous decline/proposal history is retained.

A plan is a typed ladder proposal, not arbitrary shell/YAML input. Approval names the exact `plan_digest`; action execution names `plan_id`, `action_id` and a required idempotency key. Same key/digest replays; changed payload conflicts. A successful accepted action queues work rather than proving application. The worker records execution/verification internally; the HTTP verification route only requests return to planning. Closure supplies human rationale and must use current valid recovery evidence.

## Human correction of a cause

`POST /incidents/{incident_id}/attribution` with `decision: "correct"` (command `review_attribution`). Allowed for `sre`, `platform`, and an `owner` of the affected service; the agent cannot review (403).

```json
{"decision": "correct", "rationale": "why the human disagrees",
 "candidate": {"candidate_id": "H1", "mechanism": "pod_crash",
               "target": {"kind": "Pod", "name": "payments-api-7d9f8c6b5-x4k2p"},
               "evidence_refs": ["E1"], "ruled_out": ["no config or deploy change explains the signature"]}}
```

- Allowed on a proposal or on a decline with zero candidates. `mechanism` must be a key of `config/policy.yaml: mechanisms` (else 422 listing known keys); every `evidence_refs` alias must be one this incident collected (else 422). `evidence_refs` and `ruled_out` must be non-empty (R2), and `rationale` is required.
- Effect: a `human_corrected` event, status `ATTRIBUTED`, the candidate becomes the confirmed cause; the analyzer's decline/proposal stays in history (never deleted) and the correction is stored for bounded R14 reuse.
- Plan consequences: `pod_crash` with `target.kind = Pod` and a name quarantines only that replica (non-idempotent, so a named human approves). Without a named Pod the action has no changes and unknown reversibility, so it never runs automatically. `dependency_failure`/`unknown` route to escalation with an evidence bundle and no target effect.

## Persistence and events

[PostgreSQL migrations](../../backend/migrations/) and [store](../../backend/src/ops/adapters/store/postgres.py) define actual columns/constraints. The current event stream uses versioned append, not the old proposed column list as an API. Events, outbox and incident projections update transactionally; scoped key/digest records and controls/quota are durable. External dispatch runs after leasing, with deterministic receipt inspection on restart.

[events.py](../../backend/src/ops/domain/events.py) defines the implemented event vocabulary. The official history types are `incident_detected`, `indicator_computed`, `cause_attributed`, `cause_declined`, `severity_changed`, `plan_proposed`, `approval_requested`, `action_executed`, `action_replayed`, `action_refused`, `recovery_verified`, `incident_resolved` and `incident_escalated`; the project adds stage, evidence-gap, guard, injection, correction, approval, autonomy/kill-switch, takeover, Saga, verification, reopen, adapter-health, budget and correction-reuse events. Each event carries entity, actor, UTC time, before/after or note and causation; this covers including proposals/confirmation/correction, holds/refusals/replays, execution/verification, closure/reopening, Saga/control/alert/trajectory and provider-fallback events. Events are append-only; never overwrite prior decisions or treat a mutable projection as independent truth. See [ADR 003](adr/003-event-store-outbox-idempotency.md), [ADR 004](adr/004-gitops-safe-remediation.md) and [testing](../development/testing.md).

See [integrations, chat/tasks, custom scenarios and OIDC](../operations/integrations.md) for their target/auth/simulation boundaries. The static inventory check rejects new router-prefix syntax until its path composition is supported; it does not import the app or claim runtime endpoint correctness.

