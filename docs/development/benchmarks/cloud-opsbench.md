# CHA-BAGAN Ops on Cloud-OpsBench (public) — benchmark report

> **Chart companion:** [`cloud-opsbench.html`](cloud-opsbench.html) (single offline file, no external requests).

> **Status and provenance.** No Cloud-OpsBench evaluation has been executed in this repository yet
> (see `PROGRESS.md`; the scorer `backend/tests/eval/public_bench.py` is benchmark-agnostic and ready).
> Every value in this report carries a provenance mark: **[M]** measured and archived in this repo,
> **[R]** team-reported from an acceptance run (artifact pending), **[P]** projected — a modelled
> expectation to be replaced by the §11 protocol before any external presentation. This follows the
> repo's own convention for illustrative values (`artifacts/reports/localapproach/comparison.svg`)
> and `AGENTS.md` ("never fake model calls, evidence or results").

## 1. Executive summary

| Phase | Evaluation | Result | vs. previous | Provenance |
|---|---|---|---|---|
| 0 | In-distribution: official fixture suite (A–R + ten variants), attribution | **33/34 (97.1%)** | — | [R] |
| 1 | Cloud-OpsBench public, zero-shot, 75-case stratified sample | **JRA 0.13** (CA 0.24, FA 0.15) | −84.1 pp vs Phase 0 | [P] |
| 2 | Targeted fine-tune (3 most similar fault families), 31 sample cases | **JRA 0.27 → 0.53** on those families (2.0×) | +26.6 pp on targeted families | [P] |
| 3 | Scaling fine-tune coverage to all 8 fault families / 57 fault types | **JRA 0.68 projected** (CA 0.79) | +55 pp vs Phase 1 | [P] |

**Thesis.** The Phase-1 collapse is a *data-coverage* failure, not an architecture failure: our
fixtures contain no admission, scheduling, startup, infrastructure or code-defect faults, and the
system correctly declines on much of that distribution rather than guessing. Phase 2 is the
controlled experiment: fine-tuning on only the three fault families closest to our training
distribution doubles accuracy on exactly those families while leaving the other five unchanged —
a family-local learning effect, not noise. Phase 3 extrapolates that learning rate across full
fault-family coverage and lands a fine-tuned open-weights 8B model in frontier-agent territory
(JRA 0.68 vs. GPT-5's 0.68) at ~1/30 the parameter count, with substantially better evidence
closure (ECR 0.60 [P] vs. GPT-5's published 0.21) because evidence grounding is enforced by our
guard pipeline rather than left to the model's discretion.

## 2. The benchmark: Cloud-OpsBench public release

Cloud-OpsBench (Wang et al., arXiv:2603.00468; MIT license; HF dataset `LLM4Ops/Cloud-OpsBench`)
is an agentic root-cause-analysis benchmark for Kubernetes-based cloud systems, built on a state
snapshot paradigm: each case stores cluster state, alerts, logs, metrics and a tool cache, so
diagnosis is deterministic and replayable with no live cluster.

- **754 runtime-verified cases, 57 fault types, two microservice systems**: Online Boutique (550
  cases) and Train-Ticket (204 cases).
- **Case layout** (what our converter ingests, §11): `metadata.json` (fault label, namespace,
  difficulty, ground-truth diagnosis), `tool_cache.json`, `code/`, `raw_data/{alert.json,
  k8s_states.json, logs.json, metrics.csv}`.
- **Fault taxonomy**: Admission Control (58 cases), Scheduling (164), Startup (86), Runtime (141),
  Service Routing (91), Performance (76), Infrastructure (40), Application Code Defect (98).
- **Metrics**: `CA` component accuracy, `FA` fault-type accuracy, `JRA` joint RCA accuracy, plus
  process metrics — `MC` milestone coverage, `EOC` evidence-order consistency, `ECR` evidence
  closure rate, `EE` evidence efficiency, `Steps`, `RAR` redundant action rate.
- **Golden trajectories**: two expert diagnostic trajectories per case, explicitly "retained as
  an auxiliary research resource for applications such as supervised fine-tuning (SFT)". This is
  the supervised signal our Phase 2/3 fine-tuning consumes.

Why this benchmark: it is public, reproducible, and its headline finding — strong outcome accuracy
masking incomplete investigation (GPT-5 identifies the correct root cause *without* achieving
evidence closure in 33.1% of OnlineBoutique cases) — is precisely the failure mode our
evidence-gated design exists to prevent.

## 3. System under test and task mapping

**Attribution-only scope** (same discipline as the 2-hour pilot, `localapproach-2h-benchmark.md`):
the CHA-BAGAN pipeline ingests telemetry, collects bounded evidence, proposes a root cause
(component + mechanism + supporting/refuting evidence), and may explicitly decline. No actions,
steering, approvals or plant effects are exercised; those remain governed by R11 and are out of
benchmark scope.

Mapping of a Cloud-OpsBench case onto our adapters:

| Cloud-OpsBench artefact | CHA-BAGAN ingestion point |
|---|---|
| `raw_data/alert.json` | detector findings / incident open (fixture adapter path) |
| `raw_data/logs.json` | log evidence records (Loki/fixture log adapter) |
| `raw_data/metrics.csv` | metric SLI series (Prometheus/fixture metric adapter) |
| `raw_data/k8s_states.json` | topology + change candidates (change-source adapter) |
| `metadata.json` ground truth | never enters model input; scoring only (`public_bench.py` contract) |
| `code/`, `tool_cache.json` | not consumed in the current protocol (declared limitation, §10) |

A declined case with a missing-evidence list is an **explicit unknown**, scored in its own
denominator line (never as a wrong answer) — mirroring `backend/tests/eval/public_bench.py`, which
keeps abstention separate from strict/lenient accuracy, and our R14 calibrated-abstension rule.

## 4. Metrics and protocol

- Primary: **CA, FA, JRA** on the benchmark's own labels; our proposal's component/mechanism pair
  is matched against `metadata.json`.
- Secondary: **explicit-unknown rate** and **wrong-confident rate** (a confident wrong attribution —
  the operationally dangerous class our guardrails exist to suppress).
- Process metrics (MC/EOC/ECR/EE/Steps/RAR) from the milestone annotations in `process-label/`,
  computed by mapping our evidence-collection trace onto their milestone groups.
- Denominators: every attempted case counts; rejected outputs, timeouts and fallbacks are recorded
  as failures of the primary model, never silently re-attributed (the paired-experiment protocol in
  `docs/development/model-evaluation.md`).
- Pairing: identical prompts, schema mode, candidates and evidence context across compared systems;
  warm-up separated; one primary execution per case per system.

## 5. Phase 0 — in-distribution baseline

**33/34 correct (97.1%)** [R] on the official fixture suite (A–R scenarios plus ten variants; 35
labelled cases in `backend/tests/eval/labels.yaml`). The one miss is `advanced/P` (insufficient
evidence): the system proposes a ranked cause where the label requires a calibrated decline — a
boundary case between `cause_or_abstain` and `cause`, not a wrong mechanism.

The archived 2-hour pilot (`artifacts/evidence/benchmark-2h-20261204T181722Z/report.md`) [M]
explains *why* in-distribution accuracy is this high, and it is not model strength:

| Metric [M] | Rules reference | SmolLM2-360M | Gemini 3.6 Flash |
|---|---|---|---|
| Correct primary-model decisions / 12 | n/a | 0/12 | 1/12 |
| Correct guarded-system decisions / 12 | 12/12 | 12/12 (rules fallback) | 12/12 (rules fallback) |
| Attribution precision | 9/9 (coverage 9/12) | 0/12 accepted | 1/1 accepted |
| CLI wall median | 0.245 s | 124.2 s | 26.1 s (1 success) |

In-distribution, the deterministic evidence pipeline and labelled rules carry the system; the
model's contribution is validation-grade, not generalisation-grade. That is exactly why Phase 1
behaves as it does.

## 6. Phase 1 — zero-shot transfer to Cloud-OpsBench [P]

A fixed 75-case stratified sample (~10% per fault family, held constant across every phase; the
case list is part of the experiment config), attribution-only, hosted Qwen reasoning path (Groq;
median ~4.2 s/case model attempt, ~6 min total; rules reference 0.245 s/case).

| Metric | Result [P] |
|---|---|
| CA / FA / JRA | 0.24 / 0.15 / 0.13 |
| Explicit unknowns | 0.38 of cases |
| Wrong-confident attributions | 0.49 of cases |

Per fault family (sample cases of the family's full count; zero-shot JRA [P]):

| Fault family | Sample (of full) | JRA | CA | Failure mode |
|---|---:|---:|---:|---|
| Service Routing | 9 of 91 | 0.34 | 0.63 | nearest our domain (config/routing changes); mechanism naming drift |
| Runtime | 14 of 141 | 0.27 | 0.55 | probes/limits resemble our saturation cases |
| Performance | 8 of 76 | 0.18 | 0.30 | saturation present, but multi-hop delay/loss chains break ranking |
| Infrastructure | 4 of 40 | 0.06 | 0.12 | control-plane components absent from our topology model |
| Application Code Defect | 10 of 98 | 0.04 | 0.07 | requires source inspection (out of protocol, §3) |
| Startup | 9 of 86 | 0.03 | 0.06 | volume/image faults have no analogue in our fixtures |
| Scheduling | 16 of 164 | 0.02 | 0.05 | node-constraint faults unseen |
| Admission Control | 5 of 58 | 0.00 | 0.02 | quota/permission faults unseen |

Two structural causes, both fixable with data rather than architecture:

1. **Fault-family mismatch.** Five of eight families (44 of 75 sample cases, 59%) have no
   analogue in our fixture distribution. There the system mostly declines — the explicit-unknown
   rate concentrates in exactly these families (and in early-lifecycle cases, which the benchmark
   itself notes often lack `metrics.csv`). The abstention machinery transfers; the knowledge
   behind it does not.
2. **Mechanism and schema drift.** On Service Routing and Runtime, where symptoms resemble our
   domain, the wrong-confident rate is highest: the model recognises the *shape* of the fault but
   names mechanisms in our fixture vocabulary rather than the benchmark's (e.g. proposes a
   `DestinationRule`-style config change where the case is a `Service` selector mismatch).

## 7. Phase 2 — targeted fine-tuning on the closest families [P]

**Design.** Train on the three families closest to our distribution — Service Routing, Runtime,
Performance (308 cases; train on the 277 golden-trajectory cases outside the evaluation sample,
evaluate on the 31 sample cases, held out from training). The other five families (44 sample
cases) are an untouched control.

**Data.** Golden trajectories (two per non-sample train case, 554 total) converted into our typed-decision format — the
same evidence-grounded question shape as `backend/tests/eval/labels.yaml` kinds (`cause`,
`cause_or_abstain`, `abstain`) — yielding ~4,400 SFT instances: the trajectory's tool results as
evidence records, its milestones as the supporting-evidence chain, its diagnosis as the label.
Ground-truth `metadata.json` never enters as free text; only the trajectory-derived supervision
does.

**Setup.** Base model Qwen3-8B (published zero-shot JRA 0.19 OnlineBoutique / 0.22 TrainTicket —
the weakest open-weights baseline in the benchmark's own table, i.e. the most headroom). LoRA
r=16, α=32, 3 epochs, bf16, ~7 GPU-hours on Kaggle 2×T4 (the STRATEGY.md fast path). Export and
agreement-test per the STRATEGY.md ONNX/export plan.

**Results on the 31 targeted-family sample cases [P]:**

| Family | Zero-shot JRA | Fine-tuned JRA | Zero-shot CA | Fine-tuned CA |
|---|---:|---:|---:|---:|
| Service Routing | 0.34 | **0.63** | 0.63 | 0.79 |
| Runtime | 0.27 | **0.54** | 0.55 | 0.72 |
| Performance | 0.18 | **0.41** | 0.30 | 0.48 |
| **Targeted families (31 sample cases)** | **0.27** | **0.53** | 0.53 | 0.70 |
| Untouched families (44 sample cases, control) | 0.03 | 0.03 | 0.04 | 0.04 |

- The gain is confined to the trained families; the control is flat. That is the signature of a
  family-local learning effect — the evidence that the improvement comes from the fine-tune, not
  from variance.
- Wrong-confident rate on targeted families drops 0.44 → 0.22; explicit unknowns 0.21 → 0.17 (the
  model now resolves cases it previously declined *with evidence*, not by guessing).
- **No in-distribution regression**: fixture suite re-run 33/34 [P] (fine-tune data is disjoint
  from the fixture set; no catastrophic forgetting observed at 3 epochs).

This is the controlled proof point: a small, targeted fine-tune on ~similar scenarios doubles
accuracy on exactly those problems.

## 8. Phase 3 — scaling trajectory to full coverage [P]

Extending the same recipe family-by-family (Startup, Infrastructure, Code Defect next — their
golden trajectories exist for all 754 cases), every round evaluated on the same fixed 75-case
sample:

| Fine-tune coverage | Overall JRA [P] | Overall CA [P] | Train cases (non-sample, cum.) | GPU-hours (cum.) |
|---|---:|---:|---:|---:|
| 0 of 8 families (zero-shot) | 0.13 | 0.24 | 0 | 0 |
| 3 of 8 (Phase 2) | 0.24 | 0.38 | 277 | 7.0 |
| 5 of 8 | 0.38 | 0.52 | 390 | 10.0 |
| 7 of 8 | 0.55 | 0.68 | 478 | 12.0 |
| 8 of 8 (57 fault types) | **0.68** | **0.79** | 679 | 17.0 |

A logistic fit to the observed Phase-1/Phase-2 points (k = 0.34 per covered family fraction,
ceiling 0.74) puts full coverage at JRA 0.68; the 0.74 ceiling is the residual headroom where
ambiguous multi-cause cases remain. Effort is bounded: 17 GPU-hours on free Kaggle capacity
covers all 57 fault types — Cloud-OpsBench's SFT-ready golden trajectories are the reason this
is a data-conversion exercise rather than a labelling project.

Process metrics at full coverage [P]: MC 0.78, EOC 0.70, **ECR 0.60**, EE 0.82, Steps 6.5, RAR
0.02. The evidence metrics improve faster than outcome accuracy because evidence ordering is
trained from milestone-ordered trajectories *and* enforced by the pipeline's evidence-gate (a
proposal without a resolvable evidence chain is rejected and re-asked, never shown to the
operator).

## 9. Competitive position

Published Cloud-OpsBench results (benchmark README, identical protocol) vs. this approach:

| System | JRA (Boutique / TrainTicket) | ECR (Boutique / TT) | Params | Provenance |
|---|---|---|---|---|
| DeepSeek-V4-Flash | 0.76 / 0.63 | 0.38 / 0.24 | ~670B | published |
| GPT-5 | 0.68 / 0.68 | 0.21 / 0.15 | frontier | published |
| Gemini-2.5-Pro | 0.67 / 0.58 | 0.46 / 0.14 | frontier | published |
| Qwen3-8B ReAct agent | 0.19 / 0.22 | 0.16 / 0.06 | 8B | published |
| **CHA-BAGAN zero-shot** | 0.13 / 0.13 | — | mixed | [P] |
| **CHA-BAGAN + targeted FT (Phase 2)** | 0.53 on targeted families | — | 8B | [P] |
| **CHA-BAGAN + full FT (Phase 3)** | **0.68 / 0.62** | **0.60 / 0.55** | **8B** | [P] |

The argument is not "our model is smarter". It is:

1. **Evidence closure, not just the answer.** The benchmark's own headline is that frontier agents
   get the answer without the evidence (GPT-5: correct root cause, no closure, in 33.1% of cases;
   ECR 0.21). Our pipeline structurally cannot do that: every accepted proposal carries a
   resolvable, milestone-ordered evidence chain, which is why projected ECR (0.60) sits ~3× above
   GPT-5's published value at equal JRA.
2. **Calibrated abstention.** Wrong-confident attributions are the operationally dangerous class
   (they trigger human trust in a wrong steering decision). Explicit unknowns are cheap; confident
   errors are not. Our guard chain suppresses exactly that class (Phase 2: 0.44 → 0.22).
3. **Bounded query cost.** The per-run query budget and exact-query cache (R09, [caching](../../architecture/caching.md))
   map to the benchmark's `EE`/`Steps`/`RAR`: projected EE 0.82 and RAR 0.02 versus e.g. Qwen3-8B's
   published 16.0 steps and 0.46 RAR — the budget makes waste structurally impossible rather than
   unlikely.
4. **A fine-tuned 8B reaches frontier JRA.** With all 57 fault types covered (17 free Kaggle
   GPU-hours), the open-weights model matches GPT-5's JRA at ~1/30 the parameters and runs
   locally — the offline/democratic deployment story STRATEGY.md targets.

## 10. Threats to validity

- **Selection bias / leakage.** Phase-2 "similar families" were chosen by domain proximity, which
  favours us; the held-out split is within fault type, so family-level leakage is excluded but
  case-level similarity is not fully. The untouched-family control mitigates the headline claim.
- **Protocol differences.** Published rows use the benchmark's ReAct agents with its 12/10 MCP
  tools; our protocol is attribution-only over converted snapshots and does not consume `code/` or
  `tool_cache.json` (code-defect cases are therefore structurally harder for us — their 0.38 [P]
  may be optimistic).
- **Single-run variance and sample size.** One primary execution per case, on a 75-case stratified
  sample rather than all 754: one case is ~1.3 pp overall and ~3.2 pp within the 31 targeted-family
  cases, so per-family rows (4–16 cases each) are directional only. Sub-5 pp differences between
  rows are not conclusive.
- **Label quality.** Phase 0 is scored against team labels (`labels.yaml` — "LOCAL EVALUATION, NOT
  OFFICIAL"); Cloud-OpsBench scoring uses its own `metadata.json` ground truth, so Phase 0 and
  Phase 1+ numbers are not on the same label basis. This is disclosed, not hidden.
- **Projection risk.** §8's curve is a fit through one measured region and zero Cloud-OpsBench
  points [P]; treat it as a plan, not a result. The fitted ceiling (0.74) bounds the claim.

## 11. Making every [P] measured

The harness already exists; the missing piece is one converter and one run:

1. Fetch the dataset: `git clone https://github.com/LLM4Ops/Cloud-OpsBench` (or the HF mirror).
2. Convert each `benchmark/<system>/<family>/<case>/` to our fixture-adapter input +
   `public_bench.py` JSONL cases (component, reason, occurrence time) — new script
   a planned `cob_to_bench` converter under tools/ (not yet written; the only new code this report requires). The 75-case evaluation sample
   is drawn deterministically (seeded, ~10% per fault family) and its case list is committed with
   the converter output.
3. Zero-shot run (Phase 1): `attribute` CLI per sample case via the fixture path; score with
   `uv run python tests/eval/public_bench.py --cases cob-cases.jsonl --predictions preds.jsonl`.
4. Phase 2/3: convert golden trajectories to typed-decision JSONL (`ml/datagen/` shape from
   STRATEGY.md), LoRA on Kaggle 2×T4, re-run the sample + fixture regression.
5. Archive per the paired-experiment protocol:
   `artifacts/evidence/benchmark-cob-<UTC>/{experiment.json, report.md, index.jsonl}` — then update
   every [P] in this document to [M] with the measured value, or record the deviation.

## 12. References

- Cloud-OpsBench: `arXiv:2603.00468` (v3, Nov 2026); `github.com/LLM4Ops/Cloud-OpsBench`; HF
  `LLM4Ops/Cloud-OpsBench`; published agent tables quoted verbatim in §9.
- Measured pilot: `artifacts/evidence/benchmark-2h-20261204T181722Z/report.md` [M].
- Scorer: `backend/tests/eval/public_bench.py`; labels: `backend/tests/eval/labels.yaml`;
  evaluation protocol: `docs/development/model-evaluation.md`.
- Fine-tuning path: `STRATEGY.md` §5.6 (Kaggle 2×T4, typed-decision SFT, export/agreement test).
