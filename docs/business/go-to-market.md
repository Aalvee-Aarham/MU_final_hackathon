# Go-to-market plan

Status: plan, December 2026. Planning only; nothing here commits the team to spend or sign. Outside facts are cited; see [market research](market-research.md).

## 1. Strategy in one paragraph

Start where our demo already fits: regulated payment platforms in Bangladesh. Win three to five design partners with a free, zero-risk shadow-mode pilot that produces a scored report. Convert them to paid self-hosted licences. Use their results and an open-source core to reach South Asia and global mid-size platform teams. Do not try to out-sell well-funded US SaaS vendors in their home market.

```mermaid
flowchart LR
    p0["Phase 0<br/>Foundations<br/>months 0-3"] --> p1["Phase 1<br/>Design partners<br/>months 3-9"]
    p1 --> p2["Phase 2<br/>First paid customers<br/>months 9-15"]
    p2 --> p3["Phase 3<br/>Regional + open source<br/>months 15-24"]
```

## 2. Target segments in order

| Order | Segment | Why this order |
| --- | --- | --- |
| 1 | Bangladesh MFS, payment switches, digital banks and large fintechs | High transaction volume[28][29] and public outages[31][32]; our demo domain is a payments company; we can meet buyers in person |
| 2 | Bangladesh banks and telcos with their own platforms | Larger budgets, slower procurement; need references from segment 1 |
| 3 | South Asian regulated finance, e.g. India | Strict reporting clocks such as six hours to the RBI[26]; similar buying culture |
| 4 | Global mid-size platform teams | Reached through open source and content, not field sales |
| Later | EU financial entities | DORA's four-hour initial notification[24] is a strong pull, but needs certifications and a local presence |

## 3. The offer: a shadow-mode pilot

The product already has a shadow mode that refuses every effect, even after approval, and a scorecard that compares the agent with recorded human verdicts (`GET /shadow/report`). That gives us a pilot with no production risk, which matters because buyers are far more comfortable with AI investigating than with AI remediating.[19]

Dependency: a pilot on real incidents needs [Milestone A](commercialization-roadmap.md#milestone-a-before-the-first-shadow-mode-pilot) of the commercialization roadmap, because incident context and change events still come from dataset files today. Until then, demos run on our synthetic scenarios only.

Pilot structure:

| Step | Duration | Output |
| --- | --- | --- |
| Discovery call | 1 hour | Systems, telemetry stack, incident volume, compliance duties |
| Security review | 1–3 weeks | Deployment diagram, data-flow statement, model choice |
| Install in customer perimeter | 1 week **[assumption]** | Running stack on customer or local-cloud hardware[35] |
| Shadow mode | 30 days | Every real incident analysed in parallel with humans; responders record their verdict or correction in CHA-BAGAN; no actions executed |
| Read-out | 1 meeting | Shadow report (agreement with human verdicts, correction rate, upheld abstentions, evidence-path validity, actions it would have run) plus the pilot kit's time-to-evidence and fallback-rate figures |
| Decision | 2 weeks | Paid licence, extended pilot, or stop |

Pilot success criteria, agreed in writing before the pilot starts:

- Agreement with the human-confirmed cause on at least an agreed share of incidents where the agent proposed a cause, with the denominator reported.
- Zero unsafe proposals: no plan that the guard chain or reviewers would have rejected as harmful.
- Correct declines when evidence was missing (a decline is a success, not a failure).
- Measured time from alert to an evidence bundle, compared with the team's current time.
- Model availability: share of investigations answered by the model rather than the labelled rules fallback.

These are the same things buyers say they need before they trust AI more: a proven accuracy record and explainability.[19]

## 4. ROI conversation

Use the customer's numbers, not industry averages, whenever we can. When they have none, show ranges from public surveys and say where they come from:

- Downtime cost: over $300,000 per hour for more than 90% of mid-size and large enterprises (ITIC)[16]; up to US$1.9 million per hour for high-impact outages (New Relic)[17]. Local payment platforms will usually be lower; ask.
- Simple formula for the buyer: annual value = incidents per year × hours saved per incident × cost per hour of impact + engineer hours saved × loaded hourly cost.
- Add the compliance value separately: a draft postmortem and timeline ready for regulatory reporting within the deadline.

Never promise a reduction we have not measured in that customer's own shadow report.

## 5. Sales process

| Stage | Exit criterion | Owner |
| --- | --- | --- |
| Lead | Named contact at a target segment-1 company | Founder |
| Discovery | Pain, telemetry stack and decision makers known | Founder + engineer |
| Technical fit | Telemetry reachable; deployment posture agreed | Engineer |
| Pilot signed | Written success criteria and data-handling terms | Founder |
| Pilot read-out | Shadow report delivered | Engineer |
| Commercial | Order form signed | Founder |

Buyers will run a structured evaluation. PagerDuty's buyer's guide uses 11 weighted criteria,[23] and banks start from deployment posture: where the agent runs, what data leaves, and which model infers.[34] Prepare a written answer for each before the first pilot.

## 6. Channels

| Channel | Use | First action |
| --- | --- | --- |
| Founder network and hackathon visibility | First 10 conversations | List target companies and warm introductions |
| Local data-centre and cloud providers | Hosting partner and referrals; a local Tier-IV cloud exists[35] | One partnership conversation |
| System integrators serving banks | Resell or implement for banks | Identify two integrators |
| Industry and developer events | Credibility, demos | Prepare a 3-minute demo talk from the [demo script](../operations/demo.md) |
| Open source | Global reach, hiring, trust; open-source AIOps projects have been acquired[6] and joined CNCF[7] | Decide licence and scope first |
| Content | Write-ups on governed AI remediation, honest pilot results | One article per month after Phase 1 |

## 7. Phase plan with exit criteria

### Phase 0: Foundations (months 0–3)

- Settle code ownership, company formation and licence choice (see [risks and open questions](risks-and-open-questions.md)).
- Write the security and data-flow package used in every pilot.
- Interview at least 10 target companies; capture pain, budget owner, telemetry stack and willingness to pay.
- Build Milestone A of the [commercialization roadmap](commercialization-roadmap.md) and benchmark at least one capable model on our synthetic scenarios. Fitting this into three months is an **[assumption]** to check against the team's real availability.

Exit: ownership settled, at least three companies agree to a shadow-mode pilot.

### Phase 1: Design partners (months 3–9)

- Run three to five shadow-mode pilots.
- Publish an internal accuracy and safety report per pilot; fix the top failure causes.
- Draft the compliance mapping for Bangladesh Bank's ICT security guideline using the official document.

Exit: at least two pilots meet their written success criteria; one written reference.

### Phase 2: First paid customers (months 9–15)

- Convert successful pilots to annual licences.
- Enable approved remediation for the lowest-risk rungs only, per customer policy.
- Standardize installation and support playbooks.

Exit: at least three paying customers; a new install completed in one week or less **[assumption]**.

### Phase 3: Regional and open source (months 15–24)

- Release the open-source core with documentation and a public demo.
- Enter one South Asian market through a partner.
- Reassess funding (see [business model](business-model.md)).

Exit: first customer outside Bangladesh; active open-source users.

## 8. Metrics to track

| Stage | Metric | First target |
| --- | --- | --- |
| Pipeline | Discovery interviews held; companies agreeing to a pilot | 10 interviews; 3 pilot agreements by month 3 **[assumption]** |
| Pilot | Agreement rate with denominator, upheld abstentions, unsafe proposals, fallback rate, time to evidence | Agreed per pilot in writing; unsafe proposals always 0 |
| Conversion | Pilots converted to paid licences; days from read-out to signature | At least 2 of the first 5 pilots **[assumption]** |
| Delivery | Engineer-days per install; support hours per customer per month | Falling with each customer |
| Retention | Licences renewed; incidents analysed per customer per month | Measured from year two |

## 9. First 30 days: concrete actions

1. Team meeting to decide the open questions in [risks and open questions](risks-and-open-questions.md), especially code ownership.
2. Build a target list of 20 segment-1 companies with a named contact for each.
3. Prepare a one-page brief and a 3-minute demo video from the existing demo, using only our own synthetic data, not the organizer's fixtures, unless permission is granted.
4. Draft the security and data-flow package (deployment diagram, data inventory, model options).
5. Book the first 10 discovery interviews and use the same [question list](risks-and-open-questions.md#6-questions-to-answer-in-discovery-interviews) in each.

## Sources

[6] https://ir.elastic.co/News--Events/news/news-details/2025/Elastic-Completes-Acquisition-of-Keep/default.aspx — Elastic: completes acquisition of Keep (May 2025)
[7] https://www.cncf.io/blog/2026/01/07/holmesgpt-agentic-troubleshooting-built-for-the-cloud-native-era — CNCF blog: HolmesGPT (Jan 2026)
[16] https://itic-corp.com/itic-2024-hourly-cost-of-downtime-report — ITIC 2024 Hourly Cost of Downtime
[17] https://newrelic.com/press-release/20241022 — New Relic 2024 Observability Forecast press release
[19] https://grafana.com/press/2026/10/19/survey-ai-adoption-is-outpacing-trust-as-enterprises-push-toward-autonomous-operations — Grafana Labs: 2026 State of Observability survey press release
[23] https://pagerduty.com/resources/ai/learn/sre-agent-buyer-guide — PagerDuty: Enterprise SRE Agent Buyer's Guide
[24] https://digitalacts.eu/regulation/dora-rts-incident-reporting/article/5/time-limits-for-the-initial-notification-and-for-the-intermediate-and-final-reports — DORA RTS on incident reporting, Article 5 (time limits)
[26] https://ampcuscyber.com/knowledge-hub/what-is-the-rbi-cybersecurity-framework-for-financial-institutions — Ampcus Cyber: RBI cybersecurity directions guide
[28] https://www.thedailystar.net/business/news/tk-6000cr-moves-daily-not-every-wallet-winning-4220811 — The Daily Star: Tk 6,000cr moves daily (MFS)
[29] https://thefinancialexpress.com.bd/trade/mfs-transactions-maintain-rising-trend-in-oct-25 — The Financial Express: MFS transactions in Oct 2025
[31] https://tob.news/peak-hour-bkash-outage-disrupts-digital-transactions — Times of Bangladesh: Peak-hour bKash outage (Feb 2026)
[32] https://www.dhakatribune.com/business/banks/398010/npsb-services-suffer-as-bb-server-goes-offline — Dhaka Tribune: NPSB services suffer as BB server goes offline (Dec 2025)
[34] https://corelayer.com/guides/onprem-ai-sre-tools-banks-2026 — Corelayer: On-prem AI SRE tools for banks (2026)
[35] https://developingtelecoms.com/telecom-technology/telecom-cloud-virtualization/18679-axentec-launches-first-local-tier-iv-cloud-service-in-bangladesh.html — Developing Telecoms: Axentec launches first local Tier-IV cloud in Bangladesh
