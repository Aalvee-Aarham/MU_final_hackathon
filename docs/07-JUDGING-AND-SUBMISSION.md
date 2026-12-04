# 07 — Judging, demonstration and submission

Official: statement §§1, 15, 17–21 and organizer email + docs/SUBMISSION.md. Development evaluation 85 marks determines Top 15; final 15 marks (3-minute presentation/live demo, 2-minute Q&A). Exact rubric category breakdown not supplied; no invented marks. Main deliverables runnable app R1–R17, persistent demo data/scenarios, dedicated GitHub repo and meaningful in-event commits, README (setup/config/startup/roles/reset/AI/deps/attribution/limits), onsite core workflow and technical explanation. Mandatory Part II adds five ADRs, C4 context/container, architecture/contract/guard/replay/chaos tests. Preliminary three-page proposal and five-minute video not required for this final.

## Proposed 3-minute demo
0:00–0:25 show operator overview, corrected B exclusion and stable vs raw, 72h tiers/no-data/merchant. 0:25–1:00 show A or I live evidence from metric/log/trace, exact field and competing candidate; human confirms. 1:00–1:35 show F/G refusal, safe plan approval and actual local Git diff/saga steps, verify hold; M cause removed but symptom remains. 1:35–2:15 show real LLM tool trajectory, Q injection flagged and R malformed/invalid/loop stopped; L2 vs L3 and kill switch. 2:15–2:45 show R17 active failover and R13 own health/alerts, earlier correction reused. 2:45–3:00 evidence matrix and frozen commit; close only verified incident via human action. Use preloaded runs and actual recorded evidence for longer 90s faults, do not falsely call recorded runs live. Adjust demo after measuring timing. Have one-click reproducible real flows; no staged fake values.

Q&A prepare: why edge not caller? why 0.7× vs 7×? why both windows? reset/gap math? mechanism vs recency? difference cause removed/symptom resolved? how approval/kill-switch safe outside model? idempotency crash recovery? how actual telemetry adapter works? how learning calibrated without ground truth? explain one observed limitation and fallback.

## Submission
- Team leader submits https://forms.gle/T88ztvEnbzEG45xHA once, within 24 hours of official start; closure means disqualification. Exact deadline not supplied beyond duration; leader verifies timestamp. Don't wait until last minute. This pack does not submit form.
- Give team repo URL to assigned panel at checkpoint; by freeze provide runnable app at workstation and final commit hash. Private repo permitted if judges can access. Do not alter organizer repo. Source, prompts, models, implementation artifacts frozen; running app/entering demo records allowed, further development prohibited.
- Verify separate official rulebook (not in repo) and official clarifications. Email phitron.contest.support@gmail.com with subject `[AI Builders Hackathon 2026] Query - [Your Team Name]` only if unresolved after reading. Do not assert approval of all AI-agent use without checking rulebook. No credentials committed; `.env.example` placeholders.

Final checklist: clean setup tested; all requirements/scenarios evidence or limitations; real LLM demonstrated; real Collector and all three backends; active LB test; restart persistence; five ADRs and C4 diagrams; tests and results; README; source attribution; team can explain; final commit hash; form submitted before deadline; no post-freeze changes.

### Final checklist status (issue #6, gate commit `3010483`, 2026-12-04 UTC; details in `PROGRESS.md`)
- [x] Clean setup tested: Linux fresh clone (`artifacts/evidence/clean-setup/`) and Windows Git Bash fresh clone (`artifacts/evidence/clean-setup-windows/`: demo-up 27 s, 508 tests pass, corrected/A resolved through the UI).
- [x] Requirement/scenario evidence or limitations: `PROGRESS.md` (17/17 VERIFIED after issue #5; scenarios TESTED with gaps listed).
- [x] Real LLM demonstrated: `cli llm-smoke --adapter llm`, provider chain in README. Re-run it at the demo station.
- [x] Real Collector and all three backends: `tests/contract` 6/6 live; `artifacts/evidence/tempo-aging/` (6/6 at T+30/T+35 min).
- [x] Active LB test: `scripts/kill-api.sh 2` removal_s=1.4; chaos 9 passed (`artifacts/evidence/issue6-gates/gates.txt`).
- [x] Restart persistence: `artifacts/evidence/restart-persistence/manifest.json` 7/7.
- [x] Five ADRs (`docs/adr/001`–`005`) and C4 context/container (`docs/c4/`).
- [x] Tests and results: `artifacts/evidence/issue6-gates/gates.txt`.
- [x] README (setup, config, startup, roles, reset, AI, dependencies, attribution, limitations).
- [x] Source attribution: README and `reference/official/SOURCE_COMMIT`.
- [ ] Team can explain: rehearsal is the team's.
- [ ] Final commit hash and freeze time: leader decision; not declared.
- [ ] Form submitted before deadline: leader only.
- [ ] No post-freeze changes: applies after the leader declares freeze.
