# Local adaptations

Preserve the origin/licence table in the library README and the original licence texts. The library is no longer byte-identical to its imported origins. Local changes are project-scoped corrections, not claims about upstream quality/current releases.

- Consolidated all skill bodies/resources under `.claude/skills/`; merged the new agent procedure into `cha-bagan-guardrails` and generic verification into the existing completion skill plus the project testing guide.
- Replaced unbundled SLO generator/triage/postmortem dependencies with actual local exporter, typed remediation and retained-event workflows. Removed raw cluster recovery authority from the project-facing remediation skill.
- Corrected no-data SLI examples and removed the direct threshold-to-kubectl restart example. Generic reference examples remain subordinate to the explicit synthetic-only project boundary.
- Corrected three uv recipes and the PromQL stale-exporter/unsupported relabel example. Replaced missing Loki references with maintained project sources and corrected the duration-unwrapping example.
- Scoped generic templates and backend/browser lifecycle guidance to current ports/manifests and observable readiness. Skill-creator's minimal packaging validator accepts boolean user-invocable; this does not prove harness activation or skill-following.
- Historical pre-change findings/hashes remain in `artifacts/evidence/skill-overlap-review/`; final command/evidence records belong in the docs-restructure evidence manifest, not as timeless PASS counts in skills.
