# Operator interface and UX contract

Source: statement §§1–9, 13, 18–20. This is the target UX contract, not proof that every proposed control exists or passes browser checks. Current page routing is in `frontend/src/App.tsx`: Command center, Overview, Incidents/detail, Agent, SLO config, Platform, Learn, Chat, Board and Scenarios. Shared API/session/UI modules live directly under `frontend/src/`. English is required, Bangla optional. Desktop-first with responsive 360px review, keyboard/focus/semantic accessibility and explicit unknown/degraded/refused states. Never use green for missing telemetry.

## Pages and components
| Screen | Required information & controls |
|---|---|
| Overview | service table with SLI, raw vs eligible errors, burn long/short and tier, 30-day budget, coverage, latency, merchant outliers, canary health, shed rate, status; filters by route/service/window; platform status & kill switch always visible |
| Incident inbox | severity, status, observed impact, cause certainty, approval/owner, time, recurrence; filters; alert storm grouping; source/adapter badges |
| Incident detail | stage ribbon Collect→Learn; exact service path with impacted edges; SLI counterfactual/exclusion counts; all tiers, raw vs eligible, scope; cause candidates with field diff, commit/merge/sync/principal; why alternatives ruled out, missing evidence; evidence links; safety and plan; history/trajectory; human controls |
| Evidence drawer | actual query text, time range, backend/source, series chart or log line/span tree, raw payload, normalized attributes, query result, provenance and gaps; no dummy evidence |
| Remediation / approvals | ordered ladder, dry run, action target and exact args, diff, expected value, idempotency/reversibility/blast, all guard results, approver, expiry; edit/reject/approve/take over, blocked reason; Saga timeline, compensation; verification panels |
| Replay lab | choose original/corrected A–H, I–Q, R fault and variants, replay clock, progress, fixture/live toggle per port, trigger allowed faults, reset scoped data; never show expected answers as agent output |
| SLO configuration | objective, window, budgeting strategy, exclusions and thresholds, validate/version, recompute same stored data, display before/after and audit |
| Agent control | effective L0–L3, per-action cap, kill switch, active steps, budgets, tool result/guard reason/tokens/duration, replay trajectory, approval timeout; human correction and specific review question |
| Platform health | API instance health, worker heartbeat, queues/age, collector/backend/model health, three alerts firing/clearing, own SLO, dead-man, labeled degraded mode, live queries vs fallback |
| Learn / review | post-incident timeline, calibration denominators, correction history and later reuse, unresolved issues, budget consumed, evidence links |

## Interaction requirements
No automatic closure. Disable/label invalid operations, but API must enforce too. Operator sees whether attribution proposed/confirmed and recovery cause/symptom status independently; close enabled only if verified and human role. Approval tied to exact digest; editing invalidates it; show conflict/timeout and next action. Replay action button reissues same key and shows same effect, audit replay. UI retains incident list during LLM/Collector/monitored-service outage; no spinner forever. Poll async jobs and show last refresh/time/adapter and explicit stale state. Add loading, empty, error, degraded, unavailable and invalid transition states. Evidence drawer opens real stored or backend query, with clear source label. Show timestamps in BST and optional UTC; use replay clock clearly.

## Minimal demo visual sequence
Dashboard → incident detail → SLI explanation → evidence/candidate → plan/guards → approve → action → verification → human closure; show F/G hold, M not closed, Q injection and R fault, R17 failover. Do not build a slideshow instead of real app. Optimize first interaction; demo actions must be short, repeatable and real. Avoid hidden shortcuts that skip state transitions.

## UI acceptance
Use real APIs for smoke tests: start corrected B, verify stable and canary counts; open A evidence and submit approval; confirm missing approval refusal, replay no duplicate; edit objective and see recomputation; kill switch changes effective autonomy; backend unavailable gives stale status; invalid close refused; navigate during one API death. Check 360px/desktop viewport manually and one automated browser test per key workflow. No requirement for a huge UI test suite; domain and integration tests take priority. Show labels (simulated, measured, proposed, not tested) where relevant.
