# Limits and verification boundaries

This is a source-grounded maintenance checklist, not a fresh full-system audit or a claim that every requirement passes. The historical run ledger is root `PROGRESS.md`; current PASS claims require executed evidence with revision, environment and command.

## Deliberate boundaries

- Only synthetic local targets are supported. Plant and Argo/Flux controller behavior are modeled; recovery values are synthetic even when served through real telemetry binaries.
- Git branch/commit/diff/merge operations use a real isolated local repository. PR hosting, local CI validation and controller sync are simulated. The CI stage checks allowlist/YAML/field scope; it must not be described as executing the full application test suite.
- Default `X-Demo-*` headers demonstrate seeded roles, not production authentication. Optional API OIDC verifies JWT claims/groups, but browser sign-in and a real identity-provider integration are not established by local-key tests.
- Rules/fault adapters are deterministic test/fallback paths, not genuine runtime AI. Missing provider access cannot satisfy real-model requirements.
- Five-minute fixtures cannot establish measured long-window or 30-day history. Provisional page/budget projections carry explicit assumptions. Counter gaps, histogram tolerance and proxy populations are documented in the SLO ADR.

## Current source/report caveats to preserve

- R14 correction reuse can reorder only an admissible candidate under current evidence; it cannot lift an evidence decline or change guards. Public-label evaluation is local, never an official score. Sparse-signal cases can abstain despite the scenario oracle's named cause.
- Planning uses the deterministic ladder; the model influences bounded triage/attribution/critique. Do not describe it as an unrestricted action planner or autonomous approver.
- The fixture/live contract covers specified data and deliberately allows sampling/unqueried-series differences. It is not universal parity or full receiver validation.
- `demo-up.sh`/`stack-up.sh` can continue after missing binary notices. Exit zero alone does not establish complete startup.
- Compose starts telemetry with host networking, not a portable complete application deployment. Native startup is the application run path documented here.
- The SLO configuration endpoint versions SLO config. Policy/topology/adapter file baselines are not all automatically versioned by that route.
- `CHABAGAN_RUNTIME` changes script paths but not every Python adapter's fixed repo runtime path; complete isolation needs an independently scoped setup.
- Historical UI walkthroughs include verification/recovery gaps; preserve their manifests and rerun changed flows rather than claiming every demo scenario closes. Some healthy/insufficient-evidence runs correctly produce no automatic action.

## Unverified by documentation restructuring

Reorganizing docs or validating links does not freshly verify database/replica recovery, real telemetry queries, a paid/remote/local model, browser interactions, Windows setup, chaos, full scenario acceptance or contest compliance. Their positive and refusal/failure gates are in [testing](../development/testing.md), with expected behavior in [requirements](../requirements/README.md).

Record new failures with exact scope and recovery steps. Do not weaken requirements/tests, delete prior evidence or replace unavailable live results with simulations to make this page look complete.

