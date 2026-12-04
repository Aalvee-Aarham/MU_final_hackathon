# 04 — 24-hour implementation strategy

Proposed schedule relative to official start T0, not a claim about exact clock time. Team leader must account for time already elapsed and checkpoint/freeze timing. All four streams run in parallel after interfaces agreed; human team monitors agent work and can explain it. One integration owner controls schema and shared contracts. No duplicative agents editing same files.

| Workstream | Ownership | Main output |
|---|---|---|
| A — core data and observe | R1/R3/R8; domain SLO/identity/graph, fixture ingest, SLO API | trustworthy baseline and 72h evaluator |
| B — evidence and intelligence | R7/R9/R10/R14/R15/R16; collector/query adapters, model tool loop, calibration | real telemetry + reasoning + guarded trajectory |
| C — durable operations | R2/R4/R5/R6/R11/R12/R13/R17; attribution confirmation, state/store/outbox, remediation, deployment | safe actions and availability |
| D — UI and validation | UI, contracts consumer, test matrix, judging evidence, docs | operator interface and integrated proof |

A and B collaborate on R2 cause generation; C owns state transition/confirmation. C owns migration changes, B uses typed ports. R13 platform instrumentation shared, C integrates. Adjust agents by workload; assign subagents within streams only if isolated. UI agent owns frontend exclusively. Integrator owns `PROGRESS.md`, acceptance runner and integration branch. Use `git worktree add -b workstream-X ../cha-X main`, merge small tested changes; rebase only own branch when safe. Before any contract change update contract doc and notify peers; no shared-file free-for-all.

## Milestones (compress if starting late)
| Time from T0 | Must deliver | Gate |
|---|---|---|
| 0–1h | clone references, inspect actual fixtures, confirmed rulebook/deadline/form fields, choose host path A (Docker; WSL2 install needs admin + reboot) or B (native binaries + Traefik, `09` §4), pin stack, env, API DTOs, DB schema, seed/replay CLI, LLM smoke call | all agents agree contracts; no paid/real cluster dependency; one schema-valid LLM response logged |
| 1–4h | corrected A vertical slice (ingest → SLI → cause review → plan/hold → simulated action → verification evidence → human close), initial operator UI, real stack boot | actual backend + UI, restart persistence, explicit unknown long windows |
| 4–8h | B–H, dual paths, corrected arithmetic, R4/R5 safety, outbox/replay, 72h evaluator, live query endpoints, initial real model | unit + baseline E2E pass; no fake success |
| 8–12h | I–Q reasoning, variants, R7 receiver/faults, R11 field-level saga, R12 hold, LLM tool trajectory | live query proof, multiple ranked candidates, abstention, R11 approval |
| 12–16h | R15/R16 all checkpoints/fault adapter, R13 own alerts, R14 calibration/correction reuse, R17 LB/worker fault | actual LLM call, chaos+guard tests; integration branch stable |
| 16–20h | full A–R/variants on fresh seed, concurrency/replay, architecture and port tests, UX polish, ADR/C4/README | traceability evidence and known blockers; prioritize red mandatory gates |
| 20–22h | rehearse 3-minute demo + Q&A, verify setup from clean checkout, test backup provider/fallback, gather evidence | team can explain code, no fake artifacts |
| 22–24h | buffer until official freeze; final check, freeze commit, team form before closure, no development after freeze | repository access + final hash + runnable app; confirmation captured by leader |

## Prioritization when time is tight
Do not cut required R7/R17 or architecture just because Part I calls them optional. Use simpler local implementations, reuse stock stack where valid, select minimal UI and one coherent vertical slice. Keep all 17 specs in ledger; record partial coverage honestly. No general chat, user onboarding, marketing landing, real cluster, complex auth, fancy streaming, mobile-native app, paid services, multi-agent debates or cosmetic animations before mandatory tests. Use polling, bounded local replay, seeded demo roles. Parallelize data ingest and infrastructure first because they are critical path. Keep backup fixture adapter functional when live stack unavailable, but mark live requirement blocked.

## Coding-agent handoff format
Task: requirement IDs and acceptance tests; files owned; contracts consumed; changes/commit; commands with exit statuses; evidence file; failures and exact next action. At each milestone integrator reruns application acceptance, updates ledger, resolves interface conflicts. No claims from code inspection alone. Estimate resource usage from measured host. Kill runaway development processes, not unrelated user services. Use actual freeze time and stop changes at freeze; demo inputs allowed only as stated in §15.
