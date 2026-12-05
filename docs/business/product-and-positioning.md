# Product and positioning

Status: plan, December 2026. This page describes what we would sell and how we would describe it. It does not change the product. Claims about the product are grounded in this repository; outside facts are in [market research](market-research.md).

## 1. One-line positioning

**CHA-BAGAN is a governed AI SRE for regulated payment platforms: it explains incidents with cited evidence, proposes the least risky fix, and executes only what an authorized human approved, with a complete audit trail. It runs inside the customer's own infrastructure with the customer's choice of model, including a local one.**

Short tagline options to test with design partners:

- "The agent proposes. Humans approve. Code enforces."
- "AI incident response your regulator can audit."
- "Evidence first, or it abstains."

## 2. Who buys and who uses it

| Persona | Role in the deal | What they care about |
| --- | --- | --- |
| Head of SRE / platform engineering | Champion and main user | Faster triage, less toil, no unsafe automation |
| CTO / CIO | Economic buyer | Downtime cost, team capacity, vendor risk |
| CISO / risk and compliance | Veto holder | Data residency, audit trail, approvals, model access to data |
| On-call engineers | Daily users | Less noise, trustworthy evidence, one-click approvals |
| Regulator / internal audit | Indirect stakeholder | Timely incident reports, human oversight, reproducible decisions |

Ideal first customer profile: a payments company, mobile-money operator, bank or payment switch that runs its own production platform, has an on-call team, already collects metrics/logs/traces, and is under regulatory incident-reporting duties.

## 3. What already exists (sellable strengths)

Each item below is implemented in this repository; see the README and handbook for details.

| Capability | Why a buyer cares | Where it lives |
| --- | --- | --- |
| Honest SLO and error-budget math, `unknown` instead of zero | Numbers that survive an audit | `backend/src/ops/domain/slo.py` |
| Evidence-cited attribution that abstains when evidence is missing | Explainability, the top trust driver in surveys | `backend/src/ops/domain/evidence.py` |
| Five guardrail layers and a nine-guard chain in code | Safety that does not depend on a prompt | `backend/src/ops/domain/guards.py`, `config/policy.yaml` |
| Role-based approvals of an exact plan digest | Human oversight and separation of duties | `backend/src/ops/domain/capabilities.py` |
| Full guard re-check before the effect, exactly-once execution, verification, human-only closure | No stale approvals, no duplicate or unverified "fixes" | `backend/src/ops/application/execution.py`, `backend/src/ops/domain/lifecycle.py` |
| Append-only event log, post-incident review and postmortem draft | Regulatory reports and audits | `backend/src/ops/adapters/store/postgres.py`, `backend/src/ops/application/postmortem.py` |
| Kill switch and shadow mode with a scorecard | Stop button; zero-risk pilots | `GET /shadow/report`, `POST /control/kill-switch` |
| Live telemetry adapter with bounded Prometheus, Loki and Tempo queries; missing backends become labelled gaps | Works on standard open-source telemetry | `backend/src/ops/adapters/telemetry/live.py` |
| OpenAI-compatible provider chain with labelled fallback | Bring your own model, including local | `backend/src/ops/adapters/reasoning/llm/` |
| Two APIs behind a health-checked LB, shared PostgreSQL | High availability by design | `scripts/stack-up.sh` |

Shadow mode is the most important sales asset: a customer can run CHA-BAGAN beside their human responders, with every effect refused even after approval. The shadow report returns the agent's agreement with recorded human verdicts, the correction rate, how many abstentions humans upheld, evidence-path validity, and every action the platform would have run but did not. It is labelled as a local evaluation, not an official accuracy figure. That is a pilot with no production risk, provided responders record their verdicts in the tool.

## 4. What is not sellable yet (honest gaps)

From [limitations](../project/limitations.md) and our own measurements:

| Gap | Consequence for sales |
| --- | --- |
| Live queries exist, but incident window, context and change events still come from dataset files, and alerts map to recorded replays | Cannot yet start and analyse a real incident end to end on customer data |
| Remediation targets are a simulated plant and a local Git repo; GitHub/Argo CD adapters exist but are tested only against fakes | No real Kubernetes, service-mesh or cloud actions yet |
| API identity defaults to demo role headers; OIDC is API-only and the browser has a demo role selector, not sign-in | Not acceptable to an enterprise security review |
| Application runs from native binaries and scripts; Compose covers the telemetry stack only, and there is no Helm chart | Hard to install in a customer environment |
| Single tenant | Fine for self-hosted; blocks a SaaS offer |
| Model quality not measured at a useful scale: in a 12-case pilot, a 360M-parameter local model (SmolLM2-360M) produced no accepted proposal (0 of 12), and the hosted model (Gemini Flash) returned 1 correct proposal while the other 11 calls were rejected by quota limits (HTTP 429) | We cannot sell "AI accuracy" today. We can sell the governed workflow, and must measure accuracy in each pilot |

The last row is the most important. The 12-case pilot report is `artifacts/evidence/benchmark-2h-20261204T181722Z/report.md`. The guarded system made the correct decision in all 12 cases with both models, but the labelled rules fallback supplied 12 of 12 answers in the local run and 11 of 12 in the hosted run. The output guard rejected all 24 malformed local generations, and no run executed an action. That shows the safety layer and fallback work. It says almost nothing about how accurate a capable model would be, because the local model was tiny and the hosted model was mostly unavailable. Sales material must not claim accuracy until a pilot measures it on the customer's own incidents.

## 5. Differentiation

The middle column is the team's reading of the offers reviewed in [market research](market-research.md#4-competitive-landscape), not a verified feature audit of each vendor. Check a named competitor's current product before using a comparison externally.

| Dimension | Common pattern in reviewed offers | CHA-BAGAN |
| --- | --- | --- |
| Deployment | Mostly vendor-hosted SaaS; open-source agents are self-hostable | Self-hosted in the customer's perimeter (local data centre or local cloud) |
| Model | Vendor's choice | Customer's choice: hosted API, private endpoint or local model |
| Action safety | Varies; often configured in product settings | Guards enforced in code and re-checked immediately before the effect |
| When evidence is weak | Best-guess answer | Explicit decline, then human correction that is reused later |
| Audit | Chat transcript | Append-only event log with actor, time, before/after and causation |
| Pricing | Per seat, platform fee or vendor credits | Per protected service, investigations included (see [business model](business-model.md)) |

Where we will lose: breadth of integrations, investigation accuracy at scale, brand. We should not compete on those in the first year.

## 6. Packaging

| Package | Contents | Target |
| --- | --- | --- |
| Community (open source) | Core domain, guard chain, evidence model, fixture replay, CLI | Developers, researchers, credibility |
| Team (self-hosted, licensed) | Community plus UI, live telemetry connectors, Git PR saga, shadow report, postmortems, standard support | Mid-size platform teams |
| Regulated (self-hosted, licensed) | Team plus SSO, compliance report packs, local-model bundle, longer audit retention, priority support, deployment assistance | Banks, MFS, payment switches |
| Services | Pilot setup, SLO and policy design, runbook onboarding, model tuning on the customer's incidents | All paid tiers |

What exactly goes into the open-source core is a decision for the team (see [risks and open questions](risks-and-open-questions.md)). Our recommendation: open the parts that create trust (guards, evidence model, policy engine), and keep the parts that create operational value at scale (connectors, UI, compliance packs) commercial.

## 7. Messages by persona

| Persona | Message | Proof we can show today |
| --- | --- | --- |
| SRE lead | "Every claim cites evidence; when there is none it says so." | Scenario P abstention with missing evidence listed, human correction flow |
| CISO | "With a local or private model, your telemetry never leaves your perimeter; nothing executes without an approved digest." | Self-hosted stack, approvals, guard chain, kill switch |
| CTO | "Pilot in shadow mode for 30 days and see the scored report before you buy." | `GET /shadow/report` |
| Compliance | "Each incident has a timestamped event log and a draft postmortem." | Incident history, `GET /incidents/{incident_id}/pir` and `GET /incidents/{incident_id}/postmortem` |

The [3-minute demo](../operations/demo.md) already shows most of these points and can be reused as the first sales demo.
