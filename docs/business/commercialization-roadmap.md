# Commercialization roadmap

Status: plan, December 2026. This lists the product work needed before CHA-BAGAN can be sold. Nothing here is implemented or scheduled yet; each item needs its own requirement, design and tests under the normal [development workflow](../development/contributing.md) before work starts. Gaps are taken from [limitations](../project/limitations.md) and the [product and positioning](product-and-positioning.md) review.

## Guiding rules

- Keep every existing safety property: guards in code, human approval, exactly-once execution, verified human closure, explicit `unknown` values. Commercial pressure is not a reason to weaken them.
- Sell only what is measured. Each milestone ends with executed evidence, not a demo claim.
- Prefer the smallest change that unblocks a real pilot.

## Milestone A: before the first shadow-mode pilot

Goal: run read-only on one customer's real telemetry, inside their perimeter.

| Item | Why | Starting point in code |
| --- | --- | --- |
| Incident window, context and change events from customer systems (deploy log, Git, CD controller); live metric/log/trace queries already exist, but these inputs still come from dataset files | Pilots need real incidents | `backend/src/ops/adapters/telemetry/live.py`, `backend/src/ops/entrypoints/pipeline.py` |
| Alert-started runs on live data (today alerts map to a recorded replay) | Incidents must start from the customer's alerts | `config/alerts.yaml`, `POST /integrations/alertmanager` |
| Container images and a Helm chart or Compose file for the whole application (Compose covers only the telemetry stack today) | Repeatable install in a customer environment | `scripts/stack-up.sh`, `infra/compose.telemetry.yml` |
| Browser sign-in with a real identity provider, and OIDC as the default instead of demo role headers | Required by any security review | `backend/src/ops/entrypoints/auth.py`, `frontend/src/session.tsx`, `config/auth.yaml` |
| Shadow mode on by default for pilot installs, with a scheduled shadow report export | The pilot's measurable output | `GET /shadow/report` |
| Data-handling controls: redaction of personal data before model calls, configurable retention (today only the postmortem redacts e-mail addresses and telemetry export redacts secret-looking keys) | Customer data and privacy duties | `backend/src/ops/application/postmortem.py`, `backend/src/ops/adapters/otel/__init__.py` |
| Pilot evaluation kit: extend the shadow report with per-incident agent vs human verdicts, decline reasons, time to evidence and fallback rate | Proves or disproves value | `GET /shadow/report`, `backend/tests/eval/` |
| Benchmark at least one capable hosted model and one capable local model on our synthetic scenarios (the last pilot used a 360M-parameter model and a quota-limited hosted model) | Know which model to recommend before a customer asks | `artifacts/evidence/benchmark-2h-20261204T181722Z/` |

Exit criteria: installs on a clean environment from the published artifacts; runs read-only against a live telemetry stack; produces a shadow report; passes our own security checklist.

## Milestone B: before the first paid licence

Goal: a customer can trust the product to act on low-risk rungs.

| Item | Why |
| --- | --- |
| Real remediation adapters for the lowest-risk rungs (for example Kubernetes restart/scale), and the existing GitHub adapter proven on a real repository | The simulated plant cannot be sold; the GitHub/Argo CD adapters are tested only against fakes |
| Argo CD or Flux sync verification against a real controller | Recovery must be verified on the real system |
| Per-customer policy authoring and review in the UI | Customers must own their guard and ladder settings |
| Measured model quality on the customer's incidents, with a recommended model per deployment (hosted, private or local) | The 12-case pilot did not show useful model accuracy yet |
| Upgrade and backup procedures, versioned migrations, support runbook | Operability for paying customers |
| Licence key or entitlement check that never blocks safety functions | Commercial control without risk |

Exit criteria: at least one approved, executed and verified remediation on a customer's non-production environment; documented upgrade path; model accuracy reported per pilot.

## Milestone C: scale to several customers

| Item | Why |
| --- | --- |
| Connector library for common stacks (Datadog, Elastic, CloudWatch, Grafana Cloud) | Most customers will not run our exact stack |
| Compliance report packs: incident timeline exports aligned with regulatory templates | Shortens reporting under DORA-style or central-bank deadlines |
| Multi-tenancy and per-tenant encryption | Prerequisite for a shared SaaS offering (a single-tenant managed instance does not need it) |
| Security certification (ISO 27001 or SOC 2) | Expected by banks and export customers |
| Usage metering for investigations | Needed for the overage pricing in the [business model](business-model.md) |

Exit criteria: three customers on the same release; certification audit scheduled; metering matches invoices.

## Milestone D: open-source core and ecosystem

| Item | Why |
| --- | --- |
| Separate the open-source core (domain, guards, evidence, policy) from commercial modules | Clear licence boundary |
| Public docs site, examples with synthetic data, contribution guide | Community adoption |
| Replace organizer fixtures with our own synthetic datasets in public examples | Organizer material cannot be redistributed without permission |
| Public evaluation on an open benchmark following the protocol in the [Cloud-OpsBench report](../development/benchmarks/cloud-opsbench.md) | Credible accuracy claims |

Exit criteria: core builds and tests independently; licence and contribution terms published; first external contributors.

## Dependencies and order

```mermaid
flowchart LR
    own["Ownership and licence<br/>decided"] --> A["Milestone A<br/>read-only pilot"]
    A --> B["Milestone B<br/>first paid licence"]
    B --> C["Milestone C<br/>several customers"]
    own --> D["Milestone D<br/>open-source core"]
    A --> D
```

Milestone D can start in parallel with B once ownership and the open-source scope are decided, but it should not delay Milestone A.
