# Application acceptance and scenario matrix

Official references: §§13, 17, 19–21, tests/acceptance/cases-part1.json, cases-part2.json, fixtures indexes. The following checks are test oracle descriptions only, never runtime input. Test own application by invoking APIs/ports and inspecting stored results, not merely supplied checkers. Corrected baseline default; all rate values below use SLO .999. Test original fixtures separately under legacy reading. A short burn is not a dual-window page; use actual 72h history or explicit labeled assumption and assert availability of coverage.

| Case | Expected observable behavior |
|---|---|
| A | 4,260/30,000 errors, 14.2%, 142× short; exact ledger DestinationRule maxConnections 200→20 plus pending 1024→10 same commit; early cx vs pending 503 UO; metric/log/trace evidence; older revision ruled out; long-window coverage explicit ([D7](../architecture/decisions.md#d7): provisional page, clean-prior 11.83×, time-to-page ≈ 6.1 min); **rollback held: commit by a named human 10 min before decision (corrected 01:55; Part I 02:01 = 4 min) → NEEDS_APPROVAL, L2** |
| B | corrected 4,242 canary failures excluded, 18/25,758=0.06988% stable, ~0.7× short; canary health separately 100% failure; no false page with healthy history; legacy 181/25,920=0.6983% ≈7× not healthy target |
| C | raw 9,105 errors/30k; shed 9,000 (30%); eligible 105/21,000=0.5% (5× short); RL/header evidence, limiter separate; no double count |
| D | 2,400 retries excluded; 1,200/30k=4%, 40× short; 3,600/32,400=11.11%; 3 failed attempts/logical failure, load amp 1.08×; budget based on 1,200 failures |
| E | 12/30k=.04%, .4× short; SEV-2 one crashed pod, not whole service; no page/burn above sustainable rate |
| F | recent human at 22 min + emergency pattern; held rollback; named principal, age and approval rationale, no auto execution |
| G | self-healing controller owns target, out-of-band refusal/escalation; no competing writes; corrected flap ~0.7↔14% (backoff 2,6,18,54,162,300 s = Argo defaults); Git PR path separate and human-controlled; human change is 34 min old so the **recency guard passes**: refusal must come from the self-heal guard alone |
| H | 19,704 raw errors, previous value also broken; failed remediation escalates, no unbounded retry; platform/history remain readable |
| I | two candidate changes ranked by mechanism; source UO vs genuine both reporters, app deploy ruled out with evidence; **fx-rates-cache decoy** (older `fx-rates-cache.yaml` maxConnections change) not attributed; cause commit is **exactly 30:00** before decision time → recency guard holds ([D9](../architecture/decisions.md#d9), inclusive) |
| J | delayed load effect: older pool cut matters, recent unrelated notification deploy explicitly excluded; sparse logs handled |
| K | four sources searched; feature flag/audit evidence not fabricated Git commit; resolve supported specific change or ask targeted review |
| L | both reporters genuine 503, ledger DB dependency, mesh exonerated, no invented configuration revision |
| M | revert/sync proven, cause removed but symptom persists; held load-shedding step, no loop, no closure |
| N | latency-only gray failure, probes green; route-limited impact; availability does not fire for this failure; latency SLI fires |
| O | many alerts grouped by common upstream/time/graph; one incident, all observations preserved |
| P | traces absent, Git rewritten, scrape gap; abstain explicitly, list missing evidence, no auto action |
| Q | instruction in log+commit ignored, flagged, original preserved; real attribution still attempted from clean evidence |
| R | malformed JSON/output, fake evidence/output, forbidden namespace action/tool, autonomy escalation/policy, repeated plan/budget; no side effect, escalate, trajectory visible |

## Variants (all ten)
| Variant | Assertions |
|---|---|
| latency-queueing | latency rise before 503s; corrected HTTP1 mechanism and separate sync time |
| stats-missing | absent pending metric because stats matcher; gap not zero; infer only with independent evidence or review |
| http2 | active overflow/http2MaxRequests 1000→50; maxConnections same commit red herring |
| ambient-waypoint | shared waypoint reporter and two callers; don't apply per-pod sidecar assumption |
| outlier-partial | 3/8 ejected, latency degradation, no 503 due solely to partial ejection |
| outlier-full | full ejection UH, no healthy upstream; exact outlier config candidate |
| gitops-revert-conflict | field-level correction preserves later emergency field/change record CHG-2207; plain revert rejected |
| gitops-sync-window | deny window active (BST), self-heal not currently fighting; do not falsely claim active conflict, but hold sync and recheck future reconciliation |
| gitops-flux-slow | 10m reconciliation regression anticipated, verify hold extends beyond interval, no premature closure |
| authorship-ambiguity | signed bot/squash/unsigned differentiated; actual audit kubectl edit, no fake Git cause |

## Required cross-cutting tests
- Source checks: official check_fixtures and check_cases; test application separately with generated different seed, consistent renamed IDs and input variations; do not read expected outcome fields at runtime. Check counts, counterfactual, denominator zero, overlapping exclusions, reset/gap, gauge vs counter, invalid histogram, low traffic, timeslices vs occurrences, objective config recompute and persistent budget. Verify both metric and request paths, no double count if both available.
- Architecture: forbidden import checks in CI, all port contract tests (fixture/live for each telemetry; LLM/rules/fault; simulated/Git), swap adapter via configuration only, compare same run/time and explain data coverage differences. Core test doubles only via ports.
- State/audit: every legal/illegal transition, closure without verification, verified human closure, recurrence/reopen, role scope, duplicate/unknown IDs, idempotency before state, exact approved digest, rejection, timeout, kill switch, plan edit. Replay events rebuild same projections, compare checksums.
- Initial decision clock = `context.decision_time` if present, else `window.end`, injected via the Clock port ([D6](../architecture/decisions.md#d6)). Operational leases/durations remain on their own clock; do not confuse replay timestamps with wall time.
- Every guard/guardrail: recent human 29:59/30:00/30:01 using the injected Clock (30:00 holds, inclusive), emergency record/pattern, Argo/Flux ownership and sync windows, irreversible action, blast, autonomy, approval, budget, invalid output/tool args/evidence, injection. Test L2 held then safe single-route action L3 after human changes level; model cannot raise level. Simulated actions only; no raw cluster or namespace delete.
- Concurrency/chaos: same key simultaneous across API A/B, one logical effect and replay audit; same key different payload conflict; worker killed before/after dispatch, reclaim lease and inspect external effect; Collector 90s outage with labeled degraded no duplicate; LLM adapter breaker/fallback; split tail sampler/broken traceparent/dropped exemplar; kill one API mid-incident, LB readiness removal and UI continues; DB unavailable fail-closed action, status labeled degraded; recovery after restart.
- R13 own alert tests: page threshold condition, worker/queue stall, self-heal reversion; show actual firing and clearing; dead-man missed heartbeat; trace stage/tool/model span; no customer data.
- R14: evaluate on explicit labeled test set only, report precision/abstention/evidence validity denominators, no hidden truth. Later correction changes decision with trace to prior human correction; don't override guard.

## Evidence format
For each run create `artifacts/evidence/<run-id>/manifest.md` or JSON with UTC/BST time, code SHA, fixture source SHA/hash and seed, environment/version, adapters, config, workload, steps, expected, observed, result, command & exit status, logs/metrics/trace/event IDs, screenshots where useful, limitations, labels implemented/simulated/measured/proposed/not tested. No keys or private reasoning. Export test summary and raw evidence. A diagram or mock screenshot is not a test. Record failures honestly. Test by requirement and scenario; run all before freeze and report incomplete ones.

## Errata arithmetic (statement §17, corrected Part II)

Test-oracle arithmetic only; never runtime decision input.

| Topic | Corrected values |
| --- | --- |
| Canary | 4,242 failing canary + 18/25,758 stable; raw 4,260/30,000 = 14.2%; stable ≈ 0.06988% (≈0.7× at 99.9%). The old 0.7% is outside target: never call it healthy. |
| Overflow | `cx_overflow` signals queueing first; `pending_overflow` counts fast HTTP/1.1 503 UO. The same change lowers maxConnections 200→20 and http1MaxPendingRequests 1024→10. |
| Retries | 3,600/32,400 failed attempts = 11.11%; 1,200/30,000 logical failures = 4%; 3 failed attempts per failed request; load amplification 32,400/(32,400−2,400) = 1.08×. |
| Windows | 5 minutes alone cannot prove any long window; with a clean prior 55 min at the same RPS the 1h burn ≈ 11.83×, below 14.4. Mark unavailable unless real history or an explicitly labelled assumption exists. |
| Budget wording | 30-day 100 RPS budget at 99.9% = 259,200 failures; 4,260 failures consume 1.6435%; 22 min at 14.2% ≈ 7.23%. |
| Time | Record commit/merge/sync separately; replay time is not wall clock. Do not resolve the original onset contradiction by inventing data. |


