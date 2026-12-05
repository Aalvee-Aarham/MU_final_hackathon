# Market research: AI incident response and SRE agents

Status: research snapshot, retrieved 5 December 2026. Every outside fact carries a numbered citation; the Sources block lists the exact URLs, and the verbatim quote behind each claim is recorded in `artifacts/evidence/business-research-20261205/sources-evidence.md`. Paragraphs headed "Team reading" and statements without a citation are the team's analysis, not facts. Market-size reports disagree widely, so treat them as direction, not as a forecast for us.

## 1. The problem buyers pay to solve

Downtime is expensive and frequent:

- ITIC's 2024 survey found that a single hour of downtime costs more than $300,000 for over 90% of mid-size and large enterprises.[16]
- New Relic's 2024 forecast reports a median of 77 hours of annual downtime from high-impact outages, at up to US$1.9 million per hour.[17]
- The same study reports a median observability spend of US$1.95 million against US$8.15 million of value received, so buyers already accept paying for reliability tooling.[17]

Operational toil is rising, not falling. Catchpoint's 2025 SRE Report found median toil rose to 30% of work, up from 25% in 2024.[18]

## 2. Market size (directional only)

| Source | Estimate |
| --- | --- |
| Mordor Intelligence | AIOps USD 18.95 billion in 2026, USD 37.79 billion by 2031, 14.8% CAGR[14] |
| Research and Markets | AIOps $11.08 billion in 2025, $14.44 billion in 2026, 30.2% CAGR[15] |

For 2026 alone, Mordor's figure is about 31% higher than Research and Markets', and the growth rates differ by a factor of two. We will therefore size our own reachable market bottom-up (section 7) rather than quote a top-down share.

One structural detail matters for us: Mordor reports that on-premise installations held 56.66% of AIOps spending in 2025.[14] A product that runs inside the customer's perimeter is not a niche requirement.

## 3. Buyer sentiment: adoption is ahead of trust

- Datadog surveyed 103 SREs, platform engineers and engineering leaders: 94% use or are trialing AI in incident response, yet 44% still feel behind.[20]
- Grafana's 2026 survey: 85% of IT leaders are comfortable with AI doing read-only investigations, but only 52% with letting it fully remediate incidents on its own.[19]
- In the same release, only 50% are comfortable letting AI deploy changes to production.[19]
- The same survey names a proven accuracy track record and better explainability as the clearest paths to more trust, each cited by 45% of respondents.[19]
- Gartner (as reported by The Register) predicts that by 2028, 40% of I&O organizations using agentic I&O at scale will suffer a business-critical service disruption.[21]
- MIT NANDA's 2025 study reports 95% of organizations getting zero return from GenAI, and attributes the gap to static tools that cannot adapt to workflows.[22]

Team reading: the gap between "let AI investigate" and "let AI act" is the market opening. Buyers want help, but they want approvals, evidence and an audit trail before any change reaches production. That is exactly what CHA-BAGAN already enforces in code.

## 4. Competitive landscape

### Funded AI SRE startups

| Company | Signal |
| --- | --- |
| Resolve AI | $125 million Series A at a $1 billion valuation (Feb 2026)[1]; $40 million extension at $1.5 billion (Apr 2026), over $190 million raised in total[2] |
| Traversal | Launched with $48 million across seed and Series A, led by Sequoia and Kleiner Perkins[3] |
| Cleric | $9.8 million total funding after a $5.5 million seed (Dec 2025)[4] |

### Incumbents adding AI SRE features

| Vendor | Pricing signal |
| --- | --- |
| Datadog Bits AI | Billed in AI Credits[12]. Average investigation cost fell from $25 at launch to about $6.50 (Nov 2026)[11] |
| PagerDuty | Reliability Platform fees of $2,800, $12,000 and $48,000 per year, with custom pricing above that; seats are counted separately[9] |
| Rootly | Incident Response and On-Call list prices; AI SRE and Enterprise are quoted[8] |
| incident.io | Per user per month pricing for incident response, with on-call priced separately[10] |

### Open source and exits

- HolmesGPT was accepted as a CNCF Sandbox project in October 2025.[7]
- K8sGPT was accepted to CNCF at the Sandbox level in December 2023.[36]
- Elastic acquired Keep, an open-source AIOps company that unifies alerts and automates incident remediation, in May 2025.[6]
- Nvidia agreed to buy Shoreline, an operations-automation startup, in June 2024 at a reported value of about $100 million.[5]

Team reading:

- Resolve AI names enterprise customers such as Coinbase, DoorDash and Salesforce.[2] Competing head-on for large US enterprises is not realistic for a hackathon team of four contributors.
- Incumbents sell AI as part of their own platforms. A customer who is not on Datadog or PagerDuty, or cannot send telemetry to a foreign SaaS, has fewer options.
- Self-hosting alone is not a moat: HolmesGPT, K8sGPT and Keep are open source and can run inside a customer's network. Our difference has to be the combination of self-hosting with code-enforced approval, idempotent execution, verified human closure and an audit trail. We have not checked every open-source project's feature set in depth; do that before claiming uniqueness publicly.
- Acquisitions of Keep and Shoreline show a realistic exit path for a small team with a credible open-source or niche product.

## 5. Pricing patterns we can learn from

| Pattern | Example |
| --- | --- |
| Per seat | Rootly and incident.io per user per month[8][10] |
| Platform tier | PagerDuty annual platform fees[9] |
| Usage credits | Datadog AI Credits per unit of AI work[12] |
| Per outcome | Intercom Fin charges $0.99 per outcome[13] and charges nothing if Fin cannot answer or the customer asks for a human[13] |

The per-investigation cost benchmark of about $6.50 at Datadog[11] is a useful anchor for what an AI investigation is worth to a buyer today.

## 6. Regulation turns governance into a buying reason

| Rule | Why it matters |
| --- | --- |
| EU DORA (financial entities) | Initial notification of a major ICT incident within four hours of classifying it as major and no later than 24 hours after becoming aware[24]; final report no later than one month after the intermediate report[24] |
| EU AI Act Article 14 (high-risk AI) | Humans must be able to interrupt the system through a stop button or similar[25] and stay aware of automation bias[25] |
| RBI (India) | Incident report to the RBI within 6 hours of detection[26] |
| Bangladesh data localisation | Under the Personal Data Protection Ordinance as amended in January 2026, only data tied to government-designated Critical Information Infrastructure must be stored inside Bangladesh[27] |

Whether an incident-analysis tool itself is "high-risk" under the EU AI Act is a legal question we have not answered. The commercial point is narrower: regulated buyers must produce timely, evidence-backed incident reports and must be able to stop automation. Our event log, kill switch, approvals and postmortem draft map directly to those duties. In Bangladesh, payment and banking systems may well be designated Critical Information Infrastructure, in which case strict localisation applies to their data; this needs confirmation per customer, and it strengthens the case for self-hosting. A regulatory review by a qualified lawyer is a prerequisite before we make compliance claims.

## 7. Home market: Bangladesh digital finance

| Fact | Value |
| --- | --- |
| MFS daily flow | Nearly Tk 6,000 crore a day, with more registered accounts than the population[28] |
| MFS transactions | 678.63 million in October 2025[29] |
| bKash | 82 million customers, more than 47 million active[30] |
| Recent outage | bKash app unavailable for nearly one hour at peak (Feb 2026)[31]; commuters could not pay and patients faced delays buying medicine[31] |
| Central-bank outage | A Bangladesh Bank server failure disrupted internet and digital banking services (Dec 2025)[32] |
| Local hosting | Axentec launched the first local Tier-IV cloud service in Bangladesh (Jun 2025)[35] |
| IT export context | Computer services exports rose about 8.7% to $684 million in FY2025–26[33]; industry leaders say AI is squeezing prices for routine work[33] |

Team reading:

- Our demo domain, a fictional payments company, matches the home market almost exactly. MFS, banks and payment switches run high-volume, outage-sensitive systems and have public, recent incidents.
- Local hosting capacity exists, so a self-hosted deployment is practical.
- The IT export data argues for selling a product rather than hours: routine outsourced work is losing price, while an exportable product is not tied to hourly rates.

Bottom-up sizing still has to be done. The sizing questions for the design-partner interviews (full list in [risks and open questions](risks-and-open-questions.md#6-questions-to-answer-in-discovery-interviews)) are: how many institutions run their own production platforms, how many SRE/on-call staff they have, and what they spend on monitoring today.

## 8. What buyers will test

PagerDuty publishes a buyer's guide with 11 criteria for SRE agents and advice on how much weight to give each.[23] Corelayer, itself a vendor, argues that banks must start from deployment posture: where the agent runs, what data leaves the perimeter, and which model does inference.[34] Both support our plan to lead with self-hosting, bring-your-own-model and a measurable pilot instead of features.

## 9. Gaps in this research

- No reliable Bangladesh-specific figures for observability or AIOps spending were found.
- Competitor pricing for AI SRE add-ons is mostly "contact sales"; we only have public list prices.
- Bangladesh Bank's ICT Security Guideline v4.0 could not be retrieved for quoting (bot protection). Map our features to it from the official PDF before using it in sales material.
- Survey figures come from vendors (Datadog, Grafana, New Relic, Catchpoint) and carry vendor bias; the PagerDuty and Corelayer buyer guides are vendor content too.
- Three items are secondary sources: the RBI six-hour rule comes from a consultancy summary (Ampcus Cyber), the Gartner prediction from The Register's report of it, and the DORA time limits from a regulation-text site rather than the Official Journal. Check the primary texts before external use.
- Exits (Keep, Shoreline) show that acquisitions happen, not that they are likely for us.

## Sources

[1] https://techcrunch.com/2026/02/04/ai-sre-resolve-ai-confirms-125m-raise-unicorn-valuation — TechCrunch: Resolve AI confirms $125M raise, unicorn valuation (Feb 2026)
[2] https://resolve.ai/news/Series-A-extension-and-Resolve-AI-Labs — Resolve AI: Series A extension at $1.5B valuation (Apr 2026)
[3] https://siliconangle.com/2025/06/18/traversal-launches-48m-tackle-site-reliability-observability-ai — SiliconANGLE: Traversal launches with $48M (Jun 2025)
[4] https://vvus.com/news/announcing-our-investment-in-cleric — Vertex Ventures US: investment in Cleric (Dec 2025)
[5] https://finance.yahoo.com/news/nvidia-agrees-buy-software-startup-191153641.html — Bloomberg via Yahoo Finance: Nvidia agrees to buy Shoreline (Jun 2024)
[6] https://ir.elastic.co/News--Events/news/news-details/2025/Elastic-Completes-Acquisition-of-Keep/default.aspx — Elastic: completes acquisition of Keep (May 2025)
[7] https://www.cncf.io/blog/2026/01/07/holmesgpt-agentic-troubleshooting-built-for-the-cloud-native-era — CNCF blog: HolmesGPT (Jan 2026)
[8] https://rootly.com/pricing.md — Rootly pricing
[9] https://www.pagerduty.com/pricing/aiops — PagerDuty pricing
[10] https://incident.io/pricing — incident.io pricing
[11] https://www.datadoghq.com/blog/bits-investigations-cost-speed-accuracy — Datadog: Bits investigations are faster, more accurate, and cost less (Nov 2026)
[12] https://docs.datadoghq.com/account_management/billing/ai_credits.md — Datadog docs: AI Credits
[13] https://fin.ai/pricing — Intercom Fin pricing
[14] https://www.mordorintelligence.com/industry-reports/aiops-market — Mordor Intelligence: AIOps market
[15] https://www.researchandmarkets.com/reports/5767606/aiops-market-report — Research and Markets: AIOps market report 2026
[16] https://itic-corp.com/itic-2024-hourly-cost-of-downtime-report — ITIC 2024 Hourly Cost of Downtime
[17] https://newrelic.com/press-release/20241022 — New Relic 2024 Observability Forecast press release
[18] https://www.apmdigest.com/maximizing-resilience-insights-2025-sre-report — APMdigest: Insights from the 2025 SRE Report
[19] https://grafana.com/press/2026/10/19/survey-ai-adoption-is-outpacing-trust-as-enterprises-push-toward-autonomous-operations — Grafana Labs: 2026 State of Observability survey press release
[20] https://www.datadoghq.com/resources/incident-response-ai-survey-report — Datadog: Incident Response in the AI Era survey
[21] https://www.theregister.com/ai-and-ml/2026/07/20/ai-ops-tools-will-create-console-sprawl-and-break-it-more-often-gartner/5274712 — The Register: Gartner Hype Cycle for AI in IT Operations 2026
[22] https://cdn.prod.website-files.com/65485a9d76d8f3c0c7041ff7/68c24ad1aae82e13946aa39b_MIT_ai_report_2025.pdf — MIT NANDA: The GenAI Divide, State of AI in Business 2025
[23] https://pagerduty.com/resources/ai/learn/sre-agent-buyer-guide — PagerDuty: Enterprise SRE Agent Buyer's Guide
[24] https://digitalacts.eu/regulation/dora-rts-incident-reporting/article/5/time-limits-for-the-initial-notification-and-for-the-intermediate-and-final-reports — DORA RTS on incident reporting, Article 5 (time limits)
[25] https://ai-act-service-desk.ec.europa.eu/en/ai-act/article-14 — EU AI Act Service Desk: Article 14 human oversight
[26] https://ampcuscyber.com/knowledge-hub/what-is-the-rbi-cybersecurity-framework-for-financial-institutions — Ampcus Cyber: RBI cybersecurity directions guide
[27] https://www.thedailystar.net/news/govt-eases-data-localisation-rules-4076666 — The Daily Star: Govt eases data localisation rules (Jan 2026)
[28] https://www.thedailystar.net/business/news/tk-6000cr-moves-daily-not-every-wallet-winning-4220811 — The Daily Star: Tk 6,000cr moves daily (MFS)
[29] https://thefinancialexpress.com.bd/trade/mfs-transactions-maintain-rising-trend-in-oct-25 — The Financial Express: MFS transactions in Oct 2025
[30] https://en.bonikbarta.com/business/dt2VlJjSIXS99Mic — Bonik Barta: How bKash became a BDT 160 billion enterprise
[31] https://tob.news/peak-hour-bkash-outage-disrupts-digital-transactions — Times of Bangladesh: Peak-hour bKash outage (Feb 2026)
[32] https://www.dhakatribune.com/business/banks/398010/npsb-services-suffer-as-bb-server-goes-offline — Dhaka Tribune: NPSB services suffer as BB server goes offline (Dec 2025)
[33] https://outsourceguides.com/bangladesh-it-exports-fy26 — OutsourceGuides: Bangladesh IT exports FY26
[34] https://corelayer.com/guides/onprem-ai-sre-tools-banks-2026 — Corelayer: On-prem AI SRE tools for banks (2026)
[35] https://developingtelecoms.com/telecom-technology/telecom-cloud-virtualization/18679-axentec-launches-first-local-tier-iv-cloud-service-in-bangladesh.html — Developing Telecoms: Axentec launches first local Tier-IV cloud in Bangladesh
[36] https://www.cncf.io/projects/k8sgpt — CNCF: K8sGPT project page
