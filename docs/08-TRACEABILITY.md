# 08 — Traceability matrix

Official requirements R1–R17, implementation ownership proposed. Detailed test assertions in `06-TEST-AND-SCENARIO-MATRIX.md`, source and implementation per linked spec. All rows initially unimplemented. The matrix is not a scored rubric.

| Requirement | Spec | Owner | Dependencies / cases | Visible proof |
|---|---|---|---|---|
| R1 | [Observe: honest SLI and error budget](requirements/R01.md) | A | A–E; R8 extends | Overview / SLO config |
| R2 | [Evidence-based root cause attribution](requirements/R02.md) | B/C | A/B/C/D/E/P; R9/R10/R15 inputs | Incident cause / evidence |
| R3 | [Blast radius, severity, retry amplification](requirements/R03.md) | A | B/D/E/N/O; R1 | Impact graph |
| R4 | [Recovery ladder and safety classification](requirements/R04.md) | C | F/G/M; R2/R3/R11/R15 | Plan/guards |
| R5 | [Safe command execution, replay and audit](requirements/R05.md) | C | A/F/G/H/R17; R4 | Action history |
| R6 | [Failure replay and verified human closure](requirements/R06.md) | C/D | A–H; R5/R12 | Verification/closure |
| R7 | [Real OpenTelemetry collection](requirements/R07.md) | B | I–Q and all variants; independent infra | Replay/health |
| R8 | [72-hour SLO evaluator](requirements/R08.md) | A | I–Q, latency-queueing, gray failure; R1 | SLO/merchant/latency |
| R9 | [Cross-signal correlation and real evidence queries](requirements/R09.md) | B | I–Q/P/variants; R7 | Evidence drawer |
| R10 | [Mechanism-ranked multi-source attribution](requirements/R10.md) | B | I–Q and variants; R2/R9 | Ranked candidates |
| R11 | [Git-native remediation as Saga](requirements/R11.md) | C | G/M and three GitOps variants; R4/R5 | PR/Saga |
| R12 | [Independent cause and symptom verification](requirements/R12.md) | C/A | M/H/Flux; R8/R11 | Cause + symptom |
| R13 | [Platform self-observability and alerts](requirements/R13.md) | C/B | outages, G, R17; all stages | Platform health |
| R14 | [Learning, calibration, post-incident review](requirements/R14.md) | B | A–R, later operator correction | Learning/review |
| R15 | [Bounded agent and human checkpoints](requirements/R15.md) | B | Q/R and any incident; R2/R4/R16 | Agent control |
| R16 | [Code-enforced model guardrails](requirements/R16.md) | B/C | Q/R; R15/R4/R5 | Guard trajectory |
| R17 | [Load-balanced API, separate worker, durable recovery](requirements/R17.md) | C | R5/R13 and chaos; all scenarios | Health / failover |

Cross-cutting mandatory gates: hexagonal import test and all ports; eight-stage pipe; patterns in §19; five ADRs/C4; guard unit tests; replay event history; contract tests; worker/Collector/LLM chaos; R17 active failover; real model and Collector; config-only adapter swap; independent UI workflow and freeze. Use PROGRESS.md for execution evidence.
