# 00 — Source of truth and evidence provenance

## Precedence (official)
1. Separate official rulebook and organizer-wide clarifications govern conduct/evaluation; not supplied here. Team leader must verify AI use, deadlines and any constraints before execution.
2. Official statement Part II §§17–21 overrides Part I where they conflict. Both parts required. R1–R17, A–R. Sections 14A–D stretch except required pieces, especially three alerts in R13 and load balancing/separate worker in R17. Section 19 architecture/testing/documentation mandatory. Neither the README nor starter code reduces scope.
3. Official repo fixtures/acceptance docs clarify observable expected outcomes; use corrected A–H by default. Proposed design in this pack is subordinate.

## Source review performed for this pack
- Uploaded 45-page `[Final]CHA-BAGAN OPS AI - AI Builders Hackathon 2026.pdf`: supplied text and rendered diagrams, pp. 2–45; pp. 41–45 mandatory advanced work, figures 8–11. Email supplies form/deadline.
- **Update 2026-12-04 (audit):**
  - The repository was cloned locally. `c8f9c46805394ed1278f87fee2586e53a6a3b2ad` is the **commit** SHA (main HEAD, committed 2026-12-04 09:03 +06:00); its tree SHA is `7d5401508da11a9fbb4a9ac746fbb06783385832`.
  - `tools/check_fixtures.py` and `tests/check_cases.py` were executed with Python 3.14.6 (`py -3.14 -I …`); both print `OK`.
  - Fixture contexts, revisions, logs, spans and change events were inspected; see `docs/AUDIT.md`. The two statement PDFs extract to identical text.
  - The DNS-failure note below is historical.
- Official repository https://github.com/LotifurShabbir/pset_final (commit `c8f9c46805394ed1278f87fee2586e53a6a3b2ad`). Retrieved directory inventory, README, docs/API.md, docs/FIXTURE_FORMAT.md, docs/SUBMISSION.md, starter README/demo/loader/config, stack README/Compose/Collector/nginx, acceptance cases and tests README, replay_otlp/counters_to_openmetrics scripts; inspected parsed corrected A–H counts/metrics/revisions, advanced I–Q change histories and representative counters, all ten variant contexts/change events, indexes and scenario R full fault file. Not every raw sample, original A–H row, binary DOCX or full generator/checker source independently inspected. Direct git clone from this environment failed DNS; connector retrieval succeeded for listed files. No code, tests, Docker or LLM executed here. Agents must clone locally and finish inspection, including CI/checker/generator/other stack configs and official PDF revision.
- Source links: `https://github.com/LotifurShabbir/pset_final/blob/main/README.md`, `docs/FIXTURE_FORMAT.md`, `docs/API.md`, `docs/SUBMISSION.md`, `tests/acceptance/cases-part1.json`, `tests/acceptance/cases-part2.json`, `stack/README.md` (same blob/main prefix). See each requirement's source section.

## Errata decisions (official §17, pp. 41–42)
| Topic | Corrected policy |
|---|---|
| Canary | 4,242 failing canary + 18/25,758 stable; raw 4,260/30,000=14.2%, stable ~0.06988% (~0.7× at 99.9%). Old 0.7% is outside target; do not call it healthy. |
| Overflow | cx_overflow first signals queueing; pending_overflow counts fast HTTP/1.1 503 UO. Same change lowers maxConnections 200→20 and http1MaxPendingRequests 1024→10. |
| Retries | 3,600/32,400 failed attempts=11.11%; 1,200/30,000 logical failures=4%; 3 failed attempts per failed request; load amplification 32,400/(32,400−2,400)=1.08×. |
| Windows | 5m alone cannot prove any long window; with clean prior 55m at same RPS 1h burn ~11.83×, below 14.4. Mark unavailable unless actual history or explicit labeled simulation assumption. Evaluate every tier independently; 7× alone does not prove lower tiers fire. |
| Proxy semantics | 504 UT deadline, 503 UH full ejection, UO overflow, UC termination, URX exhausted retries; RL local 429 (code configurable). Source CLIENT span belongs to caller; missing SERVER can support proxy rejection only with sampling caveat. |
| Ownership | Per-caller sidecar breaker vs shared ambient waypoint; scaling caller can help sidecar but not necessarily shared limit. Distinguish author/merge/sync/service-account; record actual times. |
| GitOps | Git contains bad desired value; out-of-band flap ~0.7%↔14%, backoff; Flux can regress after 10 min; respect active deny sync windows. |
| Exclusions | Challenge SLI excludes canary, local limiter and retry attempts; also show canary failure and shed rate because real users can be affected. |
| Time | Record commit/merge/sync separately; replay time is not wall clock. Do not resolve original onset contradiction by inventing data. |
| Budget wording | A 30-day 100 RPS budget 259,200 failures at 99.9%; 4,260 failures consumes 1.6435%; 22 min at 14.2% ~7.23%. |

## Scaffolding gaps discovered
- `starter/demo.py` chooses latest change, hardcodes rules, shows only a 5m burn; not compliant. `load_fixture.py` is a parser only.
- `stack/otel-collector.yaml` includes OTLP, processors, three exports but **no Prometheus receiver** despite R7 requiring one; add actual receiver and demonstrate metrics through it; avoid scrape loop. `tools/replay_otlp.py` sends traces/logs only, and `counters_to_openmetrics.py` is a separate historical backfill. Backfill alone does not prove collection. Align query evaluation time with fixture time or shift all sources consistently; stock replay only shifts OTLP timestamps.
- `stack/lb/nginx.conf` passive failures; R17 asks instance removed within health-check interval. Use active HAProxy health checks or equivalent. Preserve client idempotency header, do not blindly replay unsafe POST.
- Advanced datasets include a gap, resets, mixed status attributes, sparse logs/traces, overlapping metric series at different reporters/granularity. Do not sum everything. State which series proxy for edge if gateway metric absent, and flag incomplete user-visible coverage. Histogram bucket data can be inconsistent; validate/correct monotonically only with explicit warning or mark unavailable, never invent precision.
- Some fixture data are synthetic and may omit evidence required by baseline attribution. Abstain when specific evidence absent; a supported non-mesh cause (e.g. L) can be named without inventing Git diff. Distinguish evidence missing from zero; use actual stored fixture values, not scenario outcomes.
