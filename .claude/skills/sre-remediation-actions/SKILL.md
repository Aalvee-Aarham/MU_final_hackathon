---
name: sre-remediation-actions
description: "Assess recovery risk and evidence; route approved local actions."
user-invocable: false
---

# Recovery action risk reference

Local project adaptation; original provenance/licence is retained in the library index. This is operator etiquette, not an executor. All CHA-BAGAN effects use [the typed remediation workflow](../chabagan-remediation/SKILL.md), [runtime guards](../cha-bagan-guardrails/SKILL.md) and [safety gates](../sre-safety-gates/SKILL.md). No raw Kubernetes/cloud/database recovery commands are authorized here, even if a generic upstream recipe would use them.

## Before proposing a change

1. Diagnose read-only from retained metrics/logs/spans/change records and exact target identity; preserve source times and query gaps. Do not choose the newest deployment merely because it is recent.
2. State target/field/version, evidence, expected before/after effect, blast radius, reversibility/unknowns, dry-run/preconditions, required capability, exact approval digest and rollback/compensation limitations.
3. Use the configured least-invasive mechanism-compatible ladder, not a universal rollback/scale/restart order. Restart destroys state and is not automatically reversible. Unknown scope/reversibility blocks automatic action.
4. A GitOps-owned value needs the guarded desired-state PR Saga; never pause a controller or fight it out-of-band as an approval shortcut. Preserve later emergency fields and deny windows.
5. Wait for the required named human approval. Execute only through normal shared-store commands, durable idempotency, pre-effect guard/kill-switch recheck and receipt inspection.
6. Inspect actual target/receipt, then fresh cause/symptom/hold evidence. A 200/accepted job is not an effect or recovery. Stop/escalate on worse or ambiguous output; never loop on the same revert. Only the authorized human closes.

## Output

A bounded plan/refusal with evidence, risk, scope, exact approval requirement and verification/recovery step. Do not post external notifications without separate authorization or invent an ETA. Use [operations](../../../docs/operations/runbook.md) and [testing](../../../docs/development/testing.md); destructive demo/DB/chaos operations require owned disposable targets. No missing sibling triage or external snapshot scripts are prerequisites for this adapted workflow.
