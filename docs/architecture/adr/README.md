# Architecture decisions

These records preserve decisions, alternatives and consequences. Acceptance of a design is not a fresh verification result; commands and environment-dependent gates belong in [testing](../../development/testing.md), measured results in `artifacts/evidence/`.

1. [Hexagonal core and typed ports](001-hexagonal-core.md)
2. [SLO math, errata and 72-hour evaluation](002-slo-math-and-errata.md)
3. [Event store, outbox and idempotency](003-event-store-outbox-idempotency.md)
4. [GitOps-safe remediation and verification](004-gitops-safe-remediation.md)
5. [Runtime model guardrails](005-runtime-model-guardrails.md)

Stable cross-document IDs D1–D24 are indexed in [the decision register](../decisions.md). The earlier stream/issue ownership and host-specific BLOCKED statements are historical, not current task assignments or environment facts.
