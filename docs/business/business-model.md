# Business model

Status: plan with hypotheses, December 2026. Numbers marked **[assumption]** are team estimates to be tested in pilots, not research findings. Outside facts are cited; see [market research](market-research.md) for context.

## 1. Business model canvas

| Block | Our answer |
| --- | --- |
| Customer segments | 1) Regulated payment platforms in Bangladesh (MFS, banks, payment switches, fintechs). 2) Similar platforms in South Asia. 3) Global mid-size platform teams via open source |
| Value proposition | Faster, evidence-backed incident triage and safe, approved remediation, self-hosted, with an audit trail built for regulatory reporting |
| Channels | Design-partner pilots, founder-led sales, local partners (data centres, cloud providers, system integrators), open-source community |
| Customer relationships | Pilot in shadow mode, then annual licence with named support engineer; community support for open source |
| Revenue streams | Annual self-hosted licence, implementation services, premium support, later a managed offering |
| Key resources | The governed incident engine, the evidence and policy model, team SRE know-how, pilot data and evaluation results |
| Key activities | Productization (live telemetry, real targets, packaging), pilots, model evaluation on customer incidents, compliance mapping |
| Key partners | Local Tier-IV cloud and data-centre operators, observability vendors and integrators, model providers, legal/compliance advisors |
| Cost structure | Engineering salaries (largest), pilot support, security certification, legal, cloud/test infrastructure, model inference during evaluation |

## 2. Revenue streams

| Stream | Description | When |
| --- | --- | --- |
| Self-hosted licence | Annual subscription per protected production service, with investigations included | From the first paid pilot |
| Implementation services | Fixed-fee onboarding: telemetry connectors, SLOs, policy and runbook design | From the first paid pilot |
| Premium support | Faster response targets, named engineer, quarterly reliability review | With Regulated tier |
| Model tuning | Evaluate and tune a model on the customer's own incident history, delivered as an artifact they own | After we can measure accuracy reliably |
| Managed service | We host a single-tenant instance in a local cloud for customers without platform staff | Later, after security certification and an on-call rota of our own; a shared multi-tenant SaaS needs multi-tenancy first |

Services revenue matters early because it pays for pilots, but it does not scale. The goal is for licence revenue to exceed services revenue by the end of year two **[assumption]**.

## 3. Pricing: what the market shows

Pricing unit: a **protected service** is one production service with at least one SLO configured in CHA-BAGAN (an entry under `services:` in `config/slo.yaml`). It is easy for a buyer to count, grows with the value delivered, and does not depend on how often the agent acts.

| Model | Market example | Fit for us |
| --- | --- | --- |
| Per seat | Rootly and incident.io charge per user per month[8][10] | Poor. Value grows with the number of services protected, not people; per-seat pricing discourages adding approvers |
| Platform tier | PagerDuty annual platform fees of $2,800, $12,000 and $48,000, with seats counted separately[9] | Good for predictability, which regulated buyers prefer **[assumption]** |
| Usage credits | Datadog bills AI work in AI Credits[12]; average investigation about $6.50[11] | Good as an overage mechanism |
| Per outcome | Intercom Fin charges $0.99 per outcome and nothing when it cannot help[13] | Poor for remediation (see below); acceptable only for read-only outcomes such as a delivered evidence bundle |

**Why we will not charge per executed action.** Charging per remediation would reward the product for acting, while our core promise is to act only when evidence and approvals justify it. Abstaining is a correct outcome. Pricing must never create an incentive to act.

## 4. Proposed pricing (hypothesis to validate)

Hybrid model: an annual platform fee by tier, sized by the number of protected production services, with an investigation allowance and a per-investigation overage.

| Tier | Includes | Indicative annual price |
| --- | --- | --- |
| Community | Open-source core, self-supported | Free |
| Team | Up to 10 protected services, investigation allowance, standard support | **[assumption]** USD 6,000–12,000 |
| Regulated | Up to 30 services, SSO, compliance packs, local-model bundle, priority support | **[assumption]** USD 25,000–48,000 |
| Enterprise | Custom service count, on-site deployment assistance | Quoted |

Notes:

- The Team and Regulated ranges sit inside the span of PagerDuty's public platform fees, which exclude seats,[9] so a buyer can compare them with something they already know. Our price includes all users, because approvers must never be rationed.
- Bangladesh pricing will need a local-currency list price and probably a lower entry point. We do not have data on local willingness to pay; the design-partner interviews must establish it.
- Overage per investigation should stay below the roughly $6.50 average cost Datadog reports for its own investigations[11], because a buyer will compare the two **[assumption]**.
- Pilot pricing: the 30-day shadow-mode pilot is free. Optional paid onboarding (connectors, SLOs, policy) during or after the pilot is credited against the first annual licence.

## 5. Unit economics (first estimate)

Model inference is not the main cost. In our own 12-case pilot, one successful hosted-model attribution used 3,476 input and output tokens, and the local model used a median of 5,221 tokens per generation, two generations per case (`artifacts/evidence/benchmark-2h-20261204T181722Z/report.md`). Even at 10 calls of 10,000 tokens per investigation and USD 5 per million tokens **[assumption]**, that is USD 0.50 per investigation. In a self-hosted deployment the customer pays for inference directly, through their own provider contract or hardware.

The real costs are people:

| Cost per customer | Driver | Estimate |
| --- | --- | --- |
| Onboarding | Connectors, SLOs, policy, training | **[assumption]** 10–20 engineer-days |
| Ongoing support | Upgrades, questions, tuning | **[assumption]** 1–2 engineer-days per month |
| Security reviews | Questionnaires, audits | **[assumption]** 3–10 engineer-days per new customer |

At the Team price, onboarding alone can consume most of the first year's licence **[assumption]**, so onboarding is charged separately and must shrink with every customer.

Implication: we need repeatable installation (containers, Helm, documented connectors) before we can serve more than a handful of customers. That is why packaging is an early item in the [commercialization roadmap](commercialization-roadmap.md).

## 6. Simple scenarios for the first 24 months

All inputs are **[assumption]** and exist only to show which levers matter.

| Scenario | Paying customers at month 24 | Average annual licence | Licence ARR | Comment |
| --- | --- | --- | --- | --- |
| Conservative | 3 | USD 10,000 | USD 30,000 | Local design partners only; covers part of one salary |
| Base | 8 | USD 18,000 | USD 144,000 | Mix of local and regional customers; supports a small team |
| Upside | 15 | USD 30,000 | USD 450,000 | Includes a few export customers via open source |

What the scenarios show:

- Customer count, not price, is the main lever in the first two years. Repeatable installation and a short pilot cycle matter more than the exact price.
- Even the base case is small. Reaching a venture-scale business requires selling outside Bangladesh, which is why the open-source channel exists in the plan.
- These numbers must be replaced with data from the first ten discovery interviews and the first pilots.
- Services revenue is excluded from the table; it helps cash flow but should not be counted as recurring revenue.

## 7. Funding path options

| Option | Fits when | Trade-off |
| --- | --- | --- |
| Bootstrap with services | Design partners pay for pilots and onboarding | Slower product work; low dilution |
| Grants, accelerators, competitions | Early validation, no revenue yet | Small amounts; time spent on applications |
| Angel / pre-seed round | Two or more paying pilots and a working live-telemetry version | Dilution; needs company and IP structure settled first |

The open question that blocks any external money is ownership of the code written during the hackathon; see [risks and open questions](risks-and-open-questions.md).

## Sources

[8] https://rootly.com/pricing.md — Rootly pricing
[9] https://www.pagerduty.com/pricing/aiops — PagerDuty pricing
[10] https://incident.io/pricing — incident.io pricing
[11] https://www.datadoghq.com/blog/bits-investigations-cost-speed-accuracy — Datadog: Bits investigations are faster, more accurate, and cost less (Nov 2026)
[12] https://docs.datadoghq.com/account_management/billing/ai_credits.md — Datadog docs: AI Credits
[13] https://fin.ai/pricing — Intercom Fin pricing
