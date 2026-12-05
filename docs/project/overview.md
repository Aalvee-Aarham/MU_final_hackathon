# Product, domain and lifecycle

CHA-BAGAN OPS AI is an evidence-first incident commander for fictional Kolapata Pay. It analyzes synthetic telemetry, proposes a grounded cause, records human review, plans guarded remediation, executes against local synthetic targets, verifies recovery and permits human closure. It is not a general chatbot, a static dashboard or a production cluster operator.

## Service identity and impact

| Service | Responsibility |
| --- | --- |
| gateway-edge | Authoritative user edge |
| payments-api | Caller on the payment path; baseline replica population comes from input |
| ledger-service | Ledger dependency |
| kyc-service | Risk dependency |
| fx-rates-service | Edge FX dependency |
| fx-rates-cache | Distinct internal dependency; never fuzzy-match with the FX service |
| settlement-service | Internal batch |
| notification-service | Best-effort internal |

The baseline path is gateway-edge → payments-api → ledger/kyc/fx-rates-service. Identity includes the exact source object, namespace, kind, route and subset. Impact follows observed directed edges toward callers; shared ownership or a similar name does not establish impact. The actual directory and labels come from input and [topology configuration](../../config/topology.yaml).

## Workflow

Collect → Observe → Correlate → Attribute → Decide → Remediate → Verify → Learn is the target typed chain. The current worker's pipeline and durable human commands implement these responsibilities across multiple boundaries; a diagram is not proof that every stage ran.

- Observe exposes raw/eligible SLI populations, exclusions, coverage, burns, budget, latency and impacted slices.
- Correlate preserves metric/log/span/change provenance; attribution ranks mechanism-compatible candidates and can abstain.
- Humans confirm/correct/decline a proposal, review guards and approve an exact digest where required.
- Execution is queued durably; a separate worker rechecks policy and inspects receipts before effects.
- Cause removed, symptoms resolved and hold are independent facts. Only current verified recovery plus an authorized human closure resolves the incident.
- Corrections are retained and can inform later compatible evidence; they do not override safety policy.

## Demo identity, not production authentication

The UI sends `X-Demo-User` and `X-Demo-Role`; owner-scoped reviews also use `X-Demo-Service`. The server accepts only human demo roles over HTTP and checks the capability matrix in [capabilities.py](../../backend/src/ops/domain/capabilities.py). Optional API-side OIDC is described in [integrations](../operations/integrations.md).

| Role | Main capabilities |
| --- | --- |
| SRE | Start runs, review causes, propose/edit plans, approve non-mesh actions, execute, change controls, close verified incidents (the only closing role) |
| Platform engineer | Start runs, review causes, propose/edit plans, approve mesh and other actions, review exact Git PR diffs, execute, change controls, reopen |
| Service owner | Read and review attribution for its own service; not general execution/approval |
| Manager | Read-only review |
| Agent/system | Internal identities, never trusted from browser headers. The agent proposes attribution/plans and may execute only the L3 allowlist the command checks; it can never approve, review or close |

## Lifecycle

The allowed graph is defined in [lifecycle.py](../../backend/src/ops/domain/lifecycle.py). Main progression:

    DETECTED → ATTRIBUTING → ATTRIBUTED → PLANNING
    PLANNING → AWAITING_APPROVAL or EXECUTING
    EXECUTING → VERIFYING → RESOLVED

Branches include NEEDS_REVIEW, bounded verification return to PLANNING, ESCALATED and recorded reopening. A proposal is not confirmation; request acceptance is not an effect; effect success is not recovery. Reopening preserves earlier closure/history. Exact command semantics are in [contracts](../architecture/contracts.md).

## Severity and uncertainty

SEV-1 is an edge page/provisional-page decision under the explicit coverage policy. SEV-2 is scoped degradation without that page; SEV-3 is an anomaly without measured impact. A declined cause can be UNATTRIBUTED while measured impact is retained separately. Missing/unknown/no-data is not healthy and never rendered as zero. See [SLO ADR](../architecture/adr/002-slo-math-and-errata.md), [requirements](../requirements/README.md) and [known limits](limitations.md).
