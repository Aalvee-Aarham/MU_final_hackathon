# Progress ledger — initial state

All statuses are NOT STARTED. This pack contains plans only. Integrator updates after real tests and commits. Status options NOT STARTED / IN PROGRESS / IMPLEMENTED (not tested) / VERIFIED / BLOCKED. No mark VERIFIED without evidence path, command result and commit. Use UTC timestamps and actual freeze time.

- **Official reference commit:** `c8f9c46805394ed1278f87fee2586e53a6a3b2ad` (tree `7d54015…`). Organizer `check_fixtures.py` and `check_cases.py` printed OK on 2026-12-04 (Python 3.14.6). This validates their fixtures, not our app.
- **Rulebook confirmed (AI-assisted development allowed?):** TBD.
- **Start / checkpoint / freeze / form deadline (BST + UTC):** TBD. The form closes 24 h after the official start.
- **Host path (A Docker / B native):** TBD.
- **Environment (dev laptop):** i5-1145G7, 15.8 GB, Iris Xe, Win 11 Pro, Python 3.14.6 via uv/py, Node 26.3, PostgreSQL 17.7 (stopped); no WSL, no Docker, no Ollama.
- **LLM provider/model:** TBD.
- **Plan of record:** `plan.md`; stream plans in `docs/plans/`. Audit: `docs/AUDIT.md`.

| Req | Owner | Status | Commit | Test/evidence | Blocker |
|---|---|---|---|---|---|
| R1 | A | NOT STARTED | — | — | — |
| R2 | B/C | NOT STARTED | — | — | — |
| R3 | A | NOT STARTED | — | — | — |
| R4 | C | NOT STARTED | — | — | — |
| R5 | C | NOT STARTED | — | — | — |
| R6 | C/D | NOT STARTED | — | — | — |
| R7 | B | NOT STARTED | — | — | — |
| R8 | A | NOT STARTED | — | — | — |
| R9 | B | NOT STARTED | — | — | — |
| R10 | B | NOT STARTED | — | — | — |
| R11 | C | NOT STARTED | — | — | — |
| R12 | C/A | NOT STARTED | — | — | — |
| R13 | C/B | NOT STARTED | — | — | — |
| R14 | B | NOT STARTED | — | — | — |
| R15 | B | NOT STARTED | — | — | — |
| R16 | B/C | NOT STARTED | — | — | — |
| R17 | C | NOT STARTED | — | — | — |

| Scenario | Status | Evidence / limitation |
|---|---|---|
| A | NOT STARTED | — |
| B | NOT STARTED | — |
| C | NOT STARTED | — |
| D | NOT STARTED | — |
| E | NOT STARTED | — |
| F | NOT STARTED | — |
| G | NOT STARTED | — |
| H | NOT STARTED | — |
| I | NOT STARTED | — |
| J | NOT STARTED | — |
| K | NOT STARTED | — |
| L | NOT STARTED | — |
| M | NOT STARTED | — |
| N | NOT STARTED | — |
| O | NOT STARTED | — |
| P | NOT STARTED | — |
| Q | NOT STARTED | — |
| R | NOT STARTED | — |
| latency-queueing | NOT STARTED | — |
| stats-missing | NOT STARTED | — |
| http2 | NOT STARTED | — |
| ambient-waypoint | NOT STARTED | — |
| outlier-partial | NOT STARTED | — |
| outlier-full | NOT STARTED | — |
| gitops-revert-conflict | NOT STARTED | — |
| gitops-sync-window | NOT STARTED | — |
| gitops-flux-slow | NOT STARTED | — |
| authorship-ambiguity | NOT STARTED | — |

## Cross-cutting gates
- [ ] Rulebook, AI-use permission and freeze confirmed by leader
- [ ] Official source copied/pinned, fixture checks run
- [ ] Application runs from clean checkout
- [ ] Real LLM call and trajectory
- [ ] Collector all 3 signals + Prometheus receiver; live queries
- [ ] Shared store + worker + active LB failover
- [ ] Architecture/port/guard/replay/chaos tests
- [ ] Fresh seed and renamed IDs
- [ ] All 17 requirements, 18 scenarios and 10 variants checked
- [ ] Five ADRs and C4 context/container diagrams
- [ ] README, evidence, demo rehearsal, final hash and repository access
- [ ] Team leader submission before deadline; freeze respected

## Integration log
Add timestamp, owner, task, branch/commit, test command and status, evidence file, next step. Preserve previous entries.
