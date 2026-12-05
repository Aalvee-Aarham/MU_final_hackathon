# Business plan: turning CHA-BAGAN into a product

Status: planning documents, December 2026. These pages are research and plans only. They do not change the product, commit the team to spend, or establish legal or regulatory compliance. Outside facts are cited in each page; team estimates are marked **[assumption]**.

## Executive summary

**Opportunity.** Teams already use AI to investigate incidents, but far fewer trust it to change production.[19]
Downtime is costly.[16][17]
Toil is rising.[18]
Regulators set short incident-reporting clocks.[24][26]
Funded startups and incumbents are moving fast.[1][3][11]
In our review, most offers are vendor-hosted, so regulated platforms that must keep data and models inside their own perimeter look underserved.

**Product.** CHA-BAGAN is a governed AI SRE: evidence-cited cause analysis that declines when evidence is missing, the least risky fix from a policy ladder, execution only after a named human approves the exact plan, independent verification, and an append-only audit trail. It is self-hosted and works with the customer's choice of model.

**Honest status.** The safety and audit workflow is built and tested, and live metric, log and trace queries exist. Live incident context, real remediation targets, browser sign-in and packaging do not. Our only model pilot so far used a tiny local model and a quota-limited hosted model, so model accuracy is unmeasured. We sell the governed workflow and measure accuracy in each customer's shadow pilot.

**First market.** Bangladesh's regulated payment platforms. Mobile money alone moves nearly Tk 6,000 crore a day.[28]
Recent outages hit both bKash and Bangladesh Bank's payment switch.[31][32]
Local hosting is available.[35]
Then South Asia, then global mid-size teams through an open-source core.

**Revenue model.** Annual self-hosted licence priced by protected services with an investigation allowance, plus implementation services. No per-action pricing, so the product never earns more by acting.

**Next step.** Settle code ownership among the team, then run ten discovery interviews. In parallel, build the minimum needed for a real-incident pilot, then run three to five free 30-day shadow-mode pilots.

## Documents

| Page | Answers |
| --- | --- |
| [Market research](market-research.md) | How big is the problem, who competes, how they price, which regulations matter, what the home market looks like |
| [Product and positioning](product-and-positioning.md) | What we sell, to whom, what is ready and what is not, how we differ |
| [Business model](business-model.md) | Canvas, revenue streams, pricing hypothesis, unit economics, 24-month scenarios, funding options |
| [Go-to-market](go-to-market.md) | Segments, the shadow-mode pilot offer, sales process, channels, phased plan, first 30 days |
| [Commercialization roadmap](commercialization-roadmap.md) | Product work needed before pilots, paid licences, scale and open source |
| [Risks and open questions](risks-and-open-questions.md) | Team decisions, market, technical, legal and team risks, discovery interview questions |

## How to keep these pages honest

- Replace every **[assumption]** with data from interviews and pilots as it arrives, and note the source.
- Re-check competitor and pricing facts before any external use; this market changes monthly.
- Get legal review before using any regulatory statement in sales material.
- Never present the projected ([P]) values in the [Cloud-OpsBench report](../development/benchmarks/cloud-opsbench.md) or historical pilot numbers as product accuracy.
- Do not use the organizer's fixtures or problem statement in external material without permission.
- The verbatim quote behind every citation is in `artifacts/evidence/business-research-20261205/sources-evidence.md`.

## Sources

[1] https://techcrunch.com/2026/02/04/ai-sre-resolve-ai-confirms-125m-raise-unicorn-valuation — TechCrunch: Resolve AI confirms $125M raise, unicorn valuation (Feb 2026)
[3] https://siliconangle.com/2025/06/18/traversal-launches-48m-tackle-site-reliability-observability-ai — SiliconANGLE: Traversal launches with $48M (Jun 2025)
[11] https://www.datadoghq.com/blog/bits-investigations-cost-speed-accuracy — Datadog: Bits investigations are faster, more accurate, and cost less (Nov 2026)
[16] https://itic-corp.com/itic-2024-hourly-cost-of-downtime-report — ITIC 2024 Hourly Cost of Downtime
[17] https://newrelic.com/press-release/20241022 — New Relic 2024 Observability Forecast press release
[18] https://www.apmdigest.com/maximizing-resilience-insights-2025-sre-report — APMdigest: Insights from the 2025 SRE Report
[19] https://grafana.com/press/2026/10/19/survey-ai-adoption-is-outpacing-trust-as-enterprises-push-toward-autonomous-operations — Grafana Labs: 2026 State of Observability survey press release
[24] https://digitalacts.eu/regulation/dora-rts-incident-reporting/article/5/time-limits-for-the-initial-notification-and-for-the-intermediate-and-final-reports — DORA RTS on incident reporting, Article 5 (time limits)
[26] https://ampcuscyber.com/knowledge-hub/what-is-the-rbi-cybersecurity-framework-for-financial-institutions — Ampcus Cyber: RBI cybersecurity directions guide
[28] https://www.thedailystar.net/business/news/tk-6000cr-moves-daily-not-every-wallet-winning-4220811 — The Daily Star: Tk 6,000cr moves daily (MFS)
[31] https://tob.news/peak-hour-bkash-outage-disrupts-digital-transactions — Times of Bangladesh: Peak-hour bKash outage (Feb 2026)
[32] https://www.dhakatribune.com/business/banks/398010/npsb-services-suffer-as-bb-server-goes-offline — Dhaka Tribune: NPSB services suffer as BB server goes offline (Dec 2025)
[35] https://developingtelecoms.com/telecom-technology/telecom-cloud-virtualization/18679-axentec-launches-first-local-tier-iv-cloud-service-in-bangladesh.html — Developing Telecoms: Axentec launches first local Tier-IV cloud in Bangladesh
