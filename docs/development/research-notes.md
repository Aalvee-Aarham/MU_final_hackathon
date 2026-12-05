# Design provenance and optional research

This is a compact record of useful lessons from superseded solution/reference drafts, not a new upstream audit, dependency recommendation or claim about current external features. Recheck primary sources before installing or borrowing anything.

| Original research lead | Lesson retained locally |
| --- | --- |
| HolmesGPT | Typed bounded investigation and evidence spillover are useful; subprocess/read-only safeguards do not replace this project's human approval/lifecycle/idempotency. |
| Sloth / Pyrra | Keep SLO definitions/rule exports explicit and show denominator, coverage and budget; defaults do not override corrected arithmetic. |
| Robusta | Group/enrich related alerts; a playbook effect does not prove recovery or authorize closure. |
| OpenTelemetry Demo | Inspect actual context propagation and Collector pipelines; a much larger sample topology is not required here. |
| K8sGPT | Separate deterministic findings from AI interpretation; anonymization must not collapse exact identities or imply complete redaction. |

Bound queries without silently dropping contradictions; disclose truncation/omissions; preserve exact names/provenance; distinguish semantic review from schema validation and deterministic local labels from an LLM judge. Subjective match/confidence scores from the drafts are not retained as facts.

The [source audit](../../artifacts/evidence/source-audit/planning-pack-audit.md) and historical implementation/benchmark evidence remain outside the active handbook. Optional root strategy/local-model proposals must pass current requirements, safety and verification gates before adoption. See [model evaluation](model-evaluation.md) and [decisions](../architecture/decisions.md).
