# Strict skill overlap review

## Verdict

The existing `.claude/skills/` library is useful but **not sufficient as-is to replace the project pack wholesale**. Existing and new packs have different roles: generic tool/process references versus project-specific acceptance/safety integration. Topic overlap is not equivalent coverage.

Recommendation: use the existing generic helpers, extend the existing authored `cha-bagan-guardrails` instead of maintaining a second agent-safety skill, and collapse duplicate generic verification prose into the project test guide/router. Keep the remaining thin project overlays unless their specific requirements are migrated to an equally discoverable owner and tested. No audited repository skills were changed, merged, removed, activated or installed. The separate authoring-method skill was updated to require discovery-root inventory before proposing a new pack.

## Scope and method

All 23 existing and 8 new `SKILL.md` bodies were read. Supporting reference files and scripts were inspected for the identified issues; this is not an exhaustive semantic/security audit of every bundled reference/script. Structural source inventory, local command probes, pure snippet tests, current source/manifest comparison and focused project tests were used. A source/procedure audit is distinct from an actual with-skill/baseline behavior benchmark; no such benchmark or automatic-trigger evaluation was run.

Existing licence/provenance files were preserved. Claimed upstream-copy provenance was not independently checked against remote commits. Existing `.claude` files and application source were not edited. The documentation migration remains paused for this overlap decision.

## Findings, ranked

### P1 — Generic SRE examples violate project no-data and write boundaries

`.claude/skills/sre-engineer/references/slo-sli-management.md:14-22` returns 1.0 when total_requests is zero. A pure execution of that exact function confirmed it. This conflicts with AGENTS/R1's unknown/no-data behavior. `sre-engineer/SKILL.md:157-181` maps empty Prometheus results to 0.0 and restarts a Kubernetes deployment directly when a threshold is exceeded. It has no project dry-run, named approval, durable idempotency, guard recheck or fresh recovery/human closure. Do not use this as runtime/domain authority or paste its automation into this application.

### P1 — The SLO rules workflow is incomplete and includes a wrong reachability rule

`sre-slo-burn-rate-rules/SKILL.md:19-33` requires a nonexistent `sre-prometheus-grafana` sibling/generator/test fixture; `sre-slo-alerting` is absent too. Its <=99% statement at line 31 is false: at a 99% objective, maximum burn is 100x and a 14.4% error fraction reaches 14.4x. These are arithmetic probes, not a live alert experiment. Even repaired, rule generation alone does not cover R1/R3/R8 arithmetic/coverage/impact.

### P1 — Generic remediation is not the challenge's typed synthetic workflow

`sre-remediation-actions/SKILL.md:23-32,150-171` recommends its generic action order and raw cluster/rollback commands; required triage/manual-remediation/database sibling skills are missing. `incident-runbook-templates` and its details also contain cloud context switches, database termination and cluster writes. AGENTS requires synthetic local targets, mechanism-specific ladder selection, controller-aware desired-state fixes and human approval/closure. Generic approval etiquette does not implement those safeguards. No such write command was run in this audit.

### P2 — Four existing skills contain nine broken body-link targets

The source scan found 9 missing Markdown targets across 4 skills: 2 SLO rules, 2 remediation, 2 postmortem and 3 Loki references. This count covers SKILL.md body links only; missing named-but-unlinked siblings/scripts and reference-to-reference links are additional issues, not folded into that count. Exact paths/lines are in inventory.json. Installing one selected skill from a larger upstream pack did not bring all its prerequisites.

### P2 — Query guidance can falsely call healthy data stale

`promql/references/patterns.md:83-85` labels `changes(up[5m]) == 0` as a stale-exporter test. A constant healthy up=1 sequence also has zero changes. That expression establishes no transitions, not absent scrapes. Project coverage/staleness logic must use the relevant sample availability/timestamps and semantics, not substitute this pattern.

### P2 — Three uv command examples fail locally

`uv-package-manager/SKILL.md:242,278,342` documents `uv lock --no-install`, `uv --python 3.11 run ...`, and `uv pip freeze --require-hashes`. Parser-only `--help` probes for each returned exit 2 on this installed uv. No dependency upgrade/install was requested for these probes. Correct recipes must be based on the actual CLI; package-management examples are not a reason to change this repo's manifest.

### P2 — Framework/telemetry templates need explicit project scoping

`fastapi-templates/SKILL.md:75-90,99-137` relies on SQLAlchemy/asyncpg/pydantic-settings/pytest-asyncio/SQLite scaffolding absent from the project manifest and not equivalent to durable psycopg/outbox testing. PostgreSQL and asyncio helpers do not cover shared approvals, cross-replica idempotency or outbox effects. Tempo's library mixes deployment generations and unpinned upstream setup; native project pins/ports/replay offsets cannot be replaced without compatibility proof. These are scope/version risks, not proof that every generic example is invalid.

### P2 — The new pack is also currently unready

The interrupted migration moved the operator and scenario docs; the new pack's catalog still names `docs/05-OPERATOR-UI.md` and `docs/06-TEST-AND-SCENARIO-MATRIX.md`. Its actual validator exits 1 with those two missing paths. Some bodies also name old docs paths. I created those new skills, so these deficiencies are included in the verdict rather than using their former PASS as current evidence. Neither pack gets a blanket approval.

### P3 — Packaging, safety precedence and behavioral evidence are distinct

The bundled `skill-creator` quick validator accepts 19 and rejects 4 installed bodies: `cha-bagan-guardrails`/`tempo` descriptions contain angle-bracket punctuation; `sre-safety-gates`/`sre-remediation-actions` use user-invocable. That is an inconsistency with the bundled packaging convention, **not** proof Claude Code cannot load those skills. The generic guardrail's statement that it overrides every instruction is likewise subordinate to actual system/user/project authority. Do not run model-trigger scripts or mutate trust merely to manufacture a validation PASS.

`webapp-testing` is useful, but TCP-open/mandatory networkidle are not application acceptance, and the helper has shell-process lifecycle limitations. Existing application tests validate code, not whether a development agent reliably follows any skill. The existing README's historical guard-test count is not a skill-quality benchmark.

## Per-existing-skill disposition

| Skill | Verdict | Reason |
| --- | --- | --- |
| agent-guardrail | Keep as development helper; constrain precedence | Good secret/git/confirmation discipline. Its claim to override every other instruction and its repo-only read rule cannot override AGENTS/user/tool requirements. Not a runtime safety replacement. |
| async-python-patterns | Keep as scoped reference | Useful asyncio/cancellation/pooling patterns. In-process locks and background queues do not replace shared DB idempotency, leases or the separate worker. |
| cha-bagan-guardrails | Keep and extend as primary runtime-safety skill | Closest substantive overlap with chabagan-agent/remediation. Preserves code-owned validation and pre-effect checks, but lacks the complete R14 correction-reuse, genuine-provider versus rules verification and recovery/clock/hold procedure. Its own packaging validator rejects the description punctuation; do not infer harness incompatibility from that. |
| fastapi-templates | Reference only for this existing app | Well-organized generic starter; imports SQLAlchemy/asyncpg/pydantic-settings/pytest-asyncio and SQLite tests absent from this project manifest. Do not re-scaffold ops/ or replace psycopg/event-outbox/migrations from these examples. |
| find-skills | Optional tooling; not project coverage | Discovery/installation helper, not a project workflow. Popularity/star counts are weak quality proxies. Its default global install recipe conflicts with repo-local-only project-skill ownership unless explicitly requested. |
| incident-runbook-templates | Repair/scope before use | Useful document skeleton, but supplied examples include raw Kubernetes/cloud context changes and terminating DB backends without this project safety path. Generic severities and suspect-deploy rollback do not replace mechanism evidence and the ordered ladder. |
| loki | Repair incomplete bundle | All three linked reference files are absent. Useful syntax overview, but not collection/replay/identity/query-budget/attribution procedure. Project pin compatibility and example queries need actual backend validation. |
| postgresql-table-design | Keep as schema reference | Useful constraints/index/type advice. Does not supply event/outbox atomicity, scoped key digests, inspect-after-crash, shared controls/quota or replica failover; migrations remain coordinator-owned. |
| prometheus | Keep as gated reference | Useful query/recording-rule overview. Explicit reload example mutates a server and must not bypass local target ownership/approval. Does not define corrected eligible populations or replay-time alignment. |
| promql | Repair at least the staleness guidance | The patterns file calls changes(up[5m]) == 0 stale exporter; constant healthy up=1 also has zero changes. Keep query patterns with tests/labels; not a substitute for fixture coverage/counter semantics. |
| python-testing-patterns | Keep adapted to existing test ports/clocks | Useful pytest patterns. Extra packages and SQLite examples are not installed or authoritative durable-DB coverage. Preserve existing conftest, replay clock and real-DB gates instead of importing a new test scaffold. |
| skill-creator | Keep authoring/evaluation tooling with explicit scope | Has genuine eval/baseline methodology and supporting scripts. Trigger eval invokes claude -p and writes .claude/commands; not run by this audit. Bundled validator disagrees with four other installed skill frontmatters. Does not prove the installed skills have been behaviorally evaluated. |
| sre-engineer | Not safe as CHA-BAGAN domain/remediation authority | Zero-traffic SLI returns 1.0, empty metric result becomes 0.0, and the main example issues kubectl rollout restart from a threshold without project dry-run/approval/idempotency/verification path. Its reference burn ladder and no-data policy differ from project requirements. |
| sre-postmortem-templates | Keep template; repair source dependencies | Useful blameless timeline/draft principles. Required PagerDuty/database source skills/scripts are absent. Does not implement event-log PIR, bounded correction reuse or calibrated public-label evaluation. |
| sre-remediation-actions | Not a project execution replacement | Missing triage/manual-remediation/database dependencies; generic rollback/scale/restart order and raw cluster/DB recipes conflict with synthetic-only typed ladder/Git PR Saga. Approval etiquette alone is insufficient. |
| sre-safety-gates | Keep as operator etiquette, not runtime authority | Useful read-only/risk/explicit-approval/stop gates. Generic 5–15 min observation does not replace replay-clock, fresh symptom/cause checks or controller horizon; project code must enforce actual policy. |
| sre-slo-burn-rate-rules | Blocked as installed | Required generator skill/script and rule-test fixture are missing. The statement that objectives <=99% make a 14.4x alert impossible is mathematically wrong. Also only authors Prometheus rule files, not the whole R1/R3/R8 workflow. |
| systematic-debugging | Keep development process | Strong reproduce/trace/hypothesis/regression workflow. Use local unqualified skill names where this checkout lacks superpowers plugin aliases; never follow signing/keychain diagnostic examples as permission to inspect secrets. |
| tempo | Version-scope/reference only | Project uses pinned native Tempo/Collector ports, replay offsets and tail-sampling. Skill mixes a Kafka/live-store/block-builder architecture with ingester-based examples and unpinned upstream Compose; not demonstrated compatible with project Tempo 2.6.0. No deployment/ingestion examples were executed. |
| test-driven-development | Keep development process | Good red-green-refactor discipline and bundled good-test guidance. Generic npm/async examples are not manifest commands. Destructive/full infrastructure gates still require disposable target scope, not blind execution of every test. |
| uv-package-manager | Repair command examples | Three documented forms are rejected by installed uv: lock --no-install, pip freeze --require-hashes, and global --python before run. Other lockfile/reproducibility material is useful; do not add/uninstall/upgrade dependencies incidentally. |
| verification-before-completion | Keep as general completion discipline | Good evidence-before-claims/process template. Does not provide project-specific no-dotenv/rules behavior, destructive DB/chaos scope, real-model/telemetry gates, or scenario coverage/denominators. |
| webapp-testing | Keep helper, not project UI acceptance replacement | Useful Playwright/DOM-first mechanics. Mandatory networkidle is not semantic app readiness; helper checks open TCP only and terminates the shell handle without process-group lifecycle guarantees. Read/inspect helper before approved use; preserve real server role/API/event verification. |

## New-pack overlap decisions

| New skill | Disposition | Required content boundary |
| --- | --- | --- |
| chabagan-project | Keep a lean router | No existing project-wide router maps authoritative requirements, actual source/test ownership and cross-boundary gates. Fix migrated paths and route to existing general helpers instead of repeating them. |
| chabagan-slo | Keep project-specific overlay | Generic SLO skills are incomplete/wrong for eligible populations, union exclusions, reset/gap/coverage, counterfactuals, independent tiers, latency/slices and impact. |
| chabagan-evidence | Keep project-specific overlay | Prometheus/PromQL/Loki/Tempo syntax libraries do not cover run-scoped provenance, per-signal replay offsets, identity/mechanism attribution, real receiver proof and degraded contract checks. |
| chabagan-remediation | Keep project-specific overlay; dedupe generic etiquette | Needs inclusive human recency, emergency-field preservation, exact-digest approvals, typed local Saga, crash receipts, bounded return-to-planning and human closure. Link existing safety etiquette rather than copying it. |
| chabagan-agent | Merge then remove standalone copy | Extend existing authored cha-bagan-guardrails with genuine-provider/rules separation, correction reuse/context limits, takeover, budget/clock caveats and relevant tests. Keep its existing name; remove the new body only after content/callers/catalog are migrated and verified. |
| chabagan-runtime | Keep project-specific overlay | Generic PostgreSQL/async/monitoring references do not implement the shared event/outbox/idempotency/lease/active-LB/dead-man workflow. Incorporate the newer concurrency doc and current pooled-store behavior. |
| chabagan-operator-ui | Keep short project-specific overlay | webapp-testing supplies browser mechanics, not exact roles/DTOs, raw-filtered populations, approval invalidation, human correction/closure or server state readback. |
| chabagan-verification | Collapse into project test guide/router, then remove standalone copy | Reuse verification-before-completion for generic discipline; retain project commands, offline/live distinctions, disposable DB/chaos warnings and acceptance evidence in the handbook and router before deleting. |

## Safe consolidation order

1. Repair/scope the existing library's blocking examples/resources. Preserve vendor provenance/licenses and document local overrides; prioritize the authored project guardrail rather than editing every vendor skill gratuitously.
2. Extend `cha-bagan-guardrails` with the missing project-agent material and current test references. Update router/catalog/callers, then remove `chabagan-agent` only after no unique procedure is lost.
3. Use `verification-before-completion` for generic completion discipline. Keep actual project gate recipes in the testing handbook and router, update references, then remove standalone `chabagan-verification`.
4. Retain six concise project-specific skills (project, slo, evidence, remediation, runtime, operator-ui) until their scope has an equal or better tested home. Do not add another umbrella pack or preload all 23 helpers.
5. Finish the paused docs migration, repair all current paths and verify the single-copy discovery arrangement with the actual intended harness. User/global trust stays unchanged without separate authorization.
6. Run structure/path checks and representative positive/refusal with-skill tasks before claiming behavioral sufficiency. Preserve destructive DB/chaos scope and separate real-model/live/backend/browser gates.

## Executed checks and limits

- Existing-library inventory/body-link scan: 23 SKILL.md entries; 9 missing body targets across 4 skills. All 8 new bodies were compared.
- Bundled packaging validator in the existing backend environment: 19 accepted / 4 rejected; no harness/behavior claim.
- Three parser-only uv probes: expected exit 2, demonstrating those documented commands are rejected.
- New-pack structural validator: exit 1, two stale moved-document paths (preserved failure evidence).
- Locked offline project check initially blocked because cryptography==51.0.1 was not cached. No fresh lockfile-synchronized environment claim is made.
- Retried focused existing-environment tests using `uv run --no-sync`: **132 passed**, exit 0. Scope: guardrails, guards, SLO, counters, blast/severity and architecture. This proves that tested code subset in the existing environment, not full suite, fresh lock sync or skill-following.
- No service starts, cluster/database effects, production queries, model/paid provider calls, skill removal, trust changes, commits or pushes.

Detailed commands and output are in checks.json, supplemental-checks.json and bundled-validator-results.json. Source paths/revisions and body hashes are in inventory.json. Existing documentation changes and the unrelated R14 evidence modification were preserved.
