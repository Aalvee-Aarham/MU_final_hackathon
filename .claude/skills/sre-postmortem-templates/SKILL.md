---
name: sre-postmortem-templates
description: "Draft an evidence-based, blameless post-incident review."
---

# Post-incident review template

Local adaptation using retained project events instead of uninstalled PagerDuty/database sibling tools. Follow [safety gates](../sre-safety-gates/SKILL.md); collecting a draft is not publishing or closing an incident.

## Build a grounded timeline

1. Confirm incident ID, actual lifecycle status and scope. If still active, report the review as provisional; never manufacture a resolution time.
2. Read authorized incident/history/trajectory, `GET /incidents/{incident_id}/pir` and `/postmortem`, retained alerts, evidence queries, exact changes, human decisions and Saga/verification receipts. Use [actual contracts](../../../docs/architecture/contracts.md), not hypothetical external endpoints.
3. Preserve UTC source timestamps and separately labelled replay versus operational times; display BST as required. Compute detection/acknowledgement/mitigation durations only when their endpoints are evidenced.
4. Distinguish proposed from confirmed causes, cause removed from symptom recovery, simulations from measurements and unknowns from zero. Name contradicted alternatives, coverage gaps and correction provenance.
5. Draft blamelessly, redact secrets/PII and mark missing owners/tickets/dates as TBD. Do not invent customer impact, official scores or a successful hold. Publishing/external posts need separate explicit approval.

## Draft shape

- Incident, severity/impact and verified versus provisional status.
- Summary and raw/eligible population/coverage, budget assumptions and measured duration or unknown.
- UTC timeline with an evidence/event/query/receipt source for each material step.
- Confirmed cause or abstention, alternatives, human review and current correction context.
- Actions, guard refusals, approval digest and actual effects; recovery verification and remaining gaps.
- What went well, where controls were insufficient and where luck mattered; no personal blame.
- Follow-ups with action/type/owner/due date/ticket/status; use TBD and open questions where unavailable.

Use [model evaluation](../../../docs/development/model-evaluation.md) for correction/calibration limits and [testing](../../../docs/development/testing.md) for evidence. A prior correction may inform later evidence but never becomes an unconditional runtime answer or policy override.
