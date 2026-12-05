# Risks and open questions

Status: plan, December 2026. The decisions in section 1 need the whole team; each blocks the steps named next to it. Outside facts are cited; see [market research](market-research.md).

## 1. Decisions the team must make first

| # | Decision | Why it matters | Blocks |
| --- | --- | --- | --- |
| 1 | **Who owns the code?** Check the official hackathon rulebook for IP terms, then agree ownership among all contributors in writing | No company, licence, investment or customer contract is safe without clear ownership | Everything below |
| 2 | **Company and roles.** Who is founder/CEO, who leads engineering, who sells; who is full time | Pilots need a stable point of contact | Pilots |
| 3 | **Open-source scope and licence.** Which modules are open, under which licence (for example Apache-2.0 for the core vs a source-available licence) | Determines community, competitive exposure and pricing | Milestone D, packaging |
| 4 | **Organizer material.** Fixtures and statement in `reference/official/` belong to the organizer | Cannot be shipped or used in marketing without permission | Public demo, open source |
| 5 | **Name and brand.** Keep "CHA-BAGAN OPS AI" or rename; check trademark availability | Marketing, domain names | Phase 0 outreach |
| 6 | **First segment.** Confirm Bangladesh payments first, or pick another | Shapes interviews and pricing | Phase 0 interviews |
| 7 | **Contributor consent.** Every contributor agrees to the commercial use and to their role, or is bought out or credited | Avoids later disputes over the code and the name | Company formation |

## 2. Market and competition risks

| Risk | Evidence | Mitigation |
| --- | --- | --- |
| Large, well-funded competitors | Resolve AI raised over $190 million at a $1.5 billion valuation[2] | Do not compete for US enterprise SaaS; win self-hosted, regulated, regional buyers first |
| Incumbents bundle AI SRE cheaply | Datadog cut its average investigation cost from $25 to about $6.50[11] | Sell governance, self-hosting and audit, not cheaper investigations |
| Local willingness to pay is unknown | No Bangladesh-specific spending data found (see market research gaps) | Ask about budget in every discovery interview; offer local-currency pricing |
| Long sales cycles at banks | Banks evaluate deployment posture first[34] | Start with fintechs and MFS operators; prepare the security package early |

## 3. Product and technical risks

| Risk | Evidence | Mitigation |
| --- | --- | --- |
| Model accuracy unmeasured at useful scale | 12-case pilot: a 360M-parameter local model had 0 accepted proposals; the hosted model had 1 correct of 12, with 11 calls refused by quota (HTTP 429); `artifacts/evidence/benchmark-2h-20261204T181722Z/report.md` | Sell the governed workflow; benchmark at least one capable hosted and one capable local model before the first pilot; measure accuracy in each shadow pilot; plan model tuning on customer incidents |
| Hosted model availability | Quota limits refused 11 of 12 hosted calls in the same pilot | Customer-owned paid model contract or local model for production; keep the provider fallback chain and the labelled rules fallback; report fallback rate in every pilot |
| Product runs on simulated targets and fixtures | See [limitations](../project/limitations.md) | Milestones A and B of the [commercialization roadmap](commercialization-roadmap.md) |
| Agentic operations can cause outages | Gartner, as reported by The Register, predicts 40% of I&O organizations using agentic I&O at scale will have a business-critical disruption by 2028[21] | Keep code-enforced guards, approvals and verification; never relax them for a deal; use this as a selling point |
| Over-trust by operators | The EU AI Act names automation bias as a risk humans must stay aware of[25] | Show evidence and uncertainty in the UI; keep declines visible; train users |
| Integration breadth | Customers run many different stacks | Prioritize connectors by pilot demand only |

## 4. Legal, compliance and liability risks

| Risk | Mitigation |
| --- | --- |
| Liability if an approved action causes damage | Contract terms limiting liability; actions require customer approval; complete event log shows who approved what; professional liability insurance once paid remediation is enabled |
| Data protection in Bangladesh | Since the January 2026 amendment, strict localisation applies to Critical Information Infrastructure data[27]; payment systems may be designated CII; self-hosting with a local or in-country model keeps data in the customer's perimeter; get legal review per customer |
| Regulatory claims | Do not claim "DORA compliant" or "central-bank compliant"; say which reporting duties the product supports, after legal review |
| Third-party model terms | Check each model provider's terms for data use and resale; prefer customer-owned model contracts |
| Open-source licence obligations | Audit dependency licences before distribution |

## 5. Team risks

| Risk | Mitigation |
| --- | --- |
| Hackathon team may not continue full time | Decide roles and commitment in Phase 0; vesting agreement if a company is formed |
| Skills gap in sales and compliance | Advisor from Bangladesh fintech or banking; partner with an integrator |
| Founder time split between pilots and product | Limit Phase 1 to five pilots; standardize install early |

## 6. Questions to answer in discovery interviews

1. How many production incidents per month, and how many are customer-visible?
2. What does an hour of degradation cost you, roughly?
3. What telemetry do you collect today (metrics, logs, traces), and with which tools?
4. Who approves production changes during an incident today?
5. What do you report to the regulator after an incident, and how long does it take?
6. Can any incident data leave your network? Can a model run on your hardware?
7. What would make you trust an AI suggestion? What would make you stop using it?
8. What do you pay today for monitoring and incident tooling, and who owns that budget?
9. Would you run a 30-day read-only pilot? Who must approve it?
10. What result in that pilot would make you buy?

## Sources

[2] https://resolve.ai/news/Series-A-extension-and-Resolve-AI-Labs — Resolve AI: Series A extension at $1.5B valuation (Apr 2026)
[11] https://www.datadoghq.com/blog/bits-investigations-cost-speed-accuracy — Datadog: Bits investigations are faster, more accurate, and cost less (Nov 2026)
[21] https://www.theregister.com/ai-and-ml/2026/07/20/ai-ops-tools-will-create-console-sprawl-and-break-it-more-often-gartner/5274712 — The Register: Gartner Hype Cycle for AI in IT Operations 2026
[25] https://ai-act-service-desk.ec.europa.eu/en/ai-act/article-14 — EU AI Act Service Desk: Article 14 human oversight
[27] https://www.thedailystar.net/news/govt-eases-data-localisation-rules-4076666 — The Daily Star: Govt eases data localisation rules (Jan 2026)
[34] https://corelayer.com/guides/onprem-ai-sre-tools-banks-2026 — Corelayer: On-prem AI SRE tools for banks (2026)
