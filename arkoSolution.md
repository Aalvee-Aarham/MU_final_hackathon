# arkoSolution — CHA-BAGAN OPS AI: Problem, Winning Solution and Workflow

> **Audit note (2026-12-04):** still consistent with the pack. The locked stack, host setup and task cards now live in [`docs/09-BUILD-PLAN.md`](docs/09-BUILD-PLAN.md). This laptop has no Docker, so use Traefik natively or HAProxy on a Docker machine. Fixes from [`docs/AUDIT.md`](docs/AUDIT.md) P3, P19 and P20 are applied below.

**Prepared:** 2026-12-04 (event day). **Basis:** every markdown file in this repo — `README.md`, `AGENTS.md`, `MASTER_PROMPT.md`, `PROGRESS.md`, `docs/00`–`08`, `docs/requirements/R01`–`R17`, `docs/reference-ideas.md` and the draft `docs/Cha-Bagan Ops AI Solution.md`. This is a proposed plan, so the official 45-page statement, its Part II (pp. 41–45) and the official repo take precedence wherever they disagree with it. Nothing here is implemented yet.

---

## 0. TL;DR

**The problem in one line:** build a *bounded* AI incident commander for a fictional payments platform (Kolapata Pay). It must compute honest SLOs, find the **exact config field** that broke things using real metric/log/trace evidence, and refuse unsafe fixes. It also has to prove recovery from fresh telemetry and let only a human close the incident. Scope is R1–R17 + scenarios A–R + 10 variants (Part II overrides Part I).

**The winning thesis: "Deterministic spine, AI muscle, human key."**
- **Spine (code):** SLI math, response-flag × reporter classification, safety chain, state machine, idempotency, budgets. These have to be testable, replayable, and the same on every run.
- **Muscle (LLM):** reads messy logs/diffs/commit intent, ranks *mechanisms*, asks one sharp question when evidence is thin. Its output is a **proposal**, which code validates before anything else uses it.
- **Key (human):** confirms attribution, approves an exact plan digest, closes only after verified recovery.

**Five ideas that should set us apart (details in §6):**
1. **Claim Ledger:** every sentence the AI writes is a typed claim bound to evidence IDs that re-run live queries. Unsupported claims are visibly struck out.
2. **Decision Diff:** replay one incident through `llm` vs `rules` vs `fault` reasoning adapters and show the diff. This proves the AI is load-bearing and the guardrails live outside it.
3. **Re-seed on stage:** a Replay Lab button that regenerates fixtures with a new seed and renamed IDs, then re-runs live. Judges will re-seed anyway, so we do it first in front of them.
4. **Mechanism Signature Check:** a deterministic verifier that cross-checks the LLM's claimed mechanism against flag/reporter/span/counter signatures and rejects contradictions.
5. **Guard Proof Cards + Time Machine:** every refusal shows the guard, evidence, replay-clock countdown and next legal action. The event-sourced incident can be scrubbed and rebuilt with a matching checksum.

---

## 1. What I reviewed, and corrections to the existing draft

All 31 markdown files were read. `docs/Cha-Bagan Ops AI Solution.md` is rich, but it **conflicts with the corrected spec in places**. The table below lists those conflicts. Follow this table, not the draft:

| Topic | Draft says | Correct per `00-SOURCE-OF-TRUTH` / `06-TEST` | Why it matters |
|---|---|---|---|
| Scenario C edge SLI | "Excluded Edge (App Errors) 0.00%" | **105/21,000 = 0.5% (5× short burn)**, shed 9,000 = 30% reported separately | Wrong number = failed acceptance check |
| Load balancer | NGINX `max_fails` passive is enough | Passive isn't enough to claim timed removal; use **HAProxy active readiness checks** (2s, fall 2, rise 2) | R17 asks for removal within the health-check interval |
| Missing SERVER span | "affirmative evidence of local rejection" | It **supports** proxy rejection **only with a sampling caveat** | Overclaiming = an R16 output-honesty violation |
| UI framework | Next.js | React + TS + **Vite** (no SSR needed, fewer moving parts) | Saves hours |
| Low-traffic guard | Exact binomial test as *the* guard | Spec wants **configurable min requests/slices**; binomial can be an *explanation* layer on top | Keep the spec default; binomial is an optional extra |
| M-1007 / night-outage numbers | Concrete figures (15/15, 0.42× vs 2.31×) | Those are **illustrative models, not fixture values** | Never show invented numbers as measured (14D labels) |
| Metastable 160 rps capacity, 35% shed | Presented as computed | Illustrative; compute from the real fixture or label as model | Same |
| ADR topics | Own list | Pack list: 001 hexagonal/ports, 002 SLO math & errata, 003 durable state/outbox/idempotency, 004 GitOps-safe saga, 005 guardrails outside model | Either is fine; pick one and match the C4 docs |

Things the draft gets right, and this plan keeps: Part II precedence, the 11 errata, the 8-guard chain, the 5 guardrail layers, the response-flag table, the scenario verdicts A–R, and the validation order schema → ID → idempotency → auth/approval → state.

---

## 2. The problem, properly framed

### 2.1 Story
A human commit (`a41f9c2`, by farhana.akter) lowers the ledger DestinationRule `maxConnections 200→20` **and**, in the corrected reading, `http1MaxPendingRequests 1024→10`. Part I dates it 02:01. The corrected fixture records commit 01:55, merge 01:55:30 and sync 01:56. At 02:05 payments-api shows 14.2% 503s while all 6 pods look healthy. The change is ≤ 30 min old and by a named human, so even here the rollback must be **held for approval**. Humans spent 22 minutes restarting and scaling the wrong thing. The platform must make that 22 minutes disappear, **without** an AI that rolls back everything it sees.

### 2.2 The three judgements the product must make
| Judgement | Hard part | Requirement |
|---|---|---|
| **Is a real user burning budget?** | Exclusions (canary, local limiter, retries), dual data paths, multi-window tiers, unknown ≠ zero | R1, R3, R8 |
| **What exactly caused it?** | Exact object/field/before/after/commit, mechanism over recency, 4 change sources, abstain when blind | R2, R9, R10 |
| **Is it safe to fix, and is it actually fixed?** | Recent human, emergency record, GitOps ownership, sync windows, idempotency, cause-removed ≠ symptom-resolved | R4, R5, R6, R11, R12 |

The platform also has to cover **its own reliability** (R13, R17), a **bounded agent** (R15, R16) and **learning** (R14).

### 2.3 Traps judges will probe
1. **Scope trap:** stopping at R1–R6/A–H. Part II makes R7/R13/R17 mandatory too.
2. **Errata trap:** B is 0.07% stable / 0.7× (not 0.7% / 7×). D is 11.11% attempts / 4% logical / 1.08× amplification. A 5-minute window can't prove 1h (clean prior gives ~11.83×, below 14.4).
3. **Hard-coding trap:** judges re-seed IDs and rephrase descriptions. Any branch on a scenario ID or fixture ID scores zero.
4. **Fake-AI trap:** a chatbot wrapper, an LLM that only writes prose, or "92% confident" invented probabilities.
5. **Fake-success trap:** HTTP 200 ≠ action succeeded; action succeeded ≠ recovered; recovered ≠ closed (a human closes).
6. **Infrastructure trap:** a file-only adapter isn't R7, passive NGINX isn't R17, and two threads aren't two instances.
7. **Honesty trap:** missing data shown as green, or simulated recovery shown as measured.

---

## 3. Solution concept: "Sardar and Owner"

In a tea garden (*cha bagan*) the **sardar** runs daily work inside fixed rules and the **owner** decides anything irreversible. We map that directly:

| Role | In our system | Can | Cannot |
|---|---|---|---|
| Sardar | Bounded LLM agent (L0–L3) | query tools, propose attribution/plan, ask one question | write state, raise autonomy, approve, close, touch non-allowlisted targets |
| Rulebook | Deterministic domain core | compute SLI, classify mechanisms, run guards, move the state machine | be overridden by model text |
| Owner | Named human role (SRE/platform/owner/manager) | confirm, correct, approve exact digest, take over, kill switch, close | skip verification before closure |

Each later section maps back to this split.

---

## 4. Runtime workflow (what the product does per incident)

### 4.1 Eight-stage pipeline with early exits

```mermaid
flowchart LR
  C[1 Collect<br/>OTel Collector → Prom/Loki/Tempo<br/>+ 4 change sources] --> O[2 Observe<br/>dual-path SLI, exclusions,<br/>4 tiers, 72h, latency, merchant]
  O -->|no impact & no anomaly| X1[[stop: HEALTHY / no incident]]
  O -->|subset only| S2[SEV-2 scoped finding]
  O --> CO[3 Correlate<br/>bounded PromQL/LogQL/TraceQL,<br/>joins + explicit gaps]
  CO --> AT[4 Attribute<br/>LLM ranks mechanisms →<br/>code validates signature & IDs]
  AT -->|evidence insufficient| X2[[NEEDS_REVIEW + one question]]
  AT --> HC{Human confirms /<br/>corrects}
  HC --> D[5 Decide<br/>blast radius, severity,<br/>recovery ladder plan]
  D --> G{8-guard chain<br/>+ autonomy + approval}
  G -->|hard refusal| X3[[REFUSED / ESCALATED<br/>guard proof card]]
  G -->|needs approval| AP{Human approves<br/>exact plan digest}
  AP --> R[6 Remediate<br/>simulated action or<br/>Git PR Saga via outbox worker]
  G -->|L3 allowlisted| R
  R --> V[7 Verify<br/>cause_removed ⟂ symptom_resolved<br/>+ hold timer, fresh telemetry]
  V -->|cause ok, symptom not| D
  V -->|retry budget spent| X4[[ESCALATED]]
  V --> CL{Human closure}
  CL --> L[8 Learn<br/>PIR, calibration,<br/>correction memory]
```

### 4.2 Stage contract table

| # | Stage | Deterministic (code) | AI (LLM) | Output DTO | Stop reasons | Req |
|---|---|---|---|---|---|---|
| 1 | Collect | Collector pipelines (OTLP + **Prometheus receiver**), replay/backfill with run label, ACL normalization, dedupe fingerprints, gap detection | — | Observation (raw preserved) | collector degraded (labelled) | R7 |
| 2 | Observe | Exclusion specs, counterfactual per rule, both request & metric paths with parity check, 4 tiers AND, budget, 72h resets/gaps, latency & merchant SLIs, timeslices | — | SloResult (`unknown`/`no_data` explicit) | healthy, no traffic | R1 R3 R8 |
| 3 | Correlate | Bounded live queries with budget, join on trace_id/x-request-id/exemplar, missing-join reasons | picks *which* bounded query next (tool request) | EvidenceRef[] + gaps | query budget exhausted | R9 |
| 4 | Attribute | Response-flag × reporter classifier, candidate generation from 4 change sources, **Mechanism Signature Check**, evidence-ID resolution, injection quarantine | interprets logs/diffs/commit intent, ranks mechanisms, explains ruled-out alternatives, writes one review question | AttributionProposal (proposed ≠ confirmed) | insufficient evidence → NEEDS_REVIEW | R2 R10 R16 |
| 5 | Decide | Graph walk blast radius, severity rule, ladder (least invasive valid), 8-guard chain, autonomy level, plan digest | drafts plan ordering & rationale (validated) | Plan + guard results | hard refusal, approval timeout → escalate | R3 R4 R15 |
| 6 | Remediate | Command + idempotency (key + digest), outbox lease, dry-run/inspect/apply/undo, Git PR Saga with compensation | — | Action + receipts | kill switch, stale precondition, conflict | R5 R11 R17 |
| 7 | Verify | cause_removed vs symptom_resolved vs hold, post-action fresh windows only, regression detection | summarises verification for the human | Verification | not held long enough, regression | R6 R12 |
| 8 | Learn | Immutable timeline, calibration with denominators, correction records by mechanism/context | summarises PIR (facts linked) | PIR, calibration, Correction | — | R13 R14 |

### 4.3 State machine (official §9)
`DETECTED → ATTRIBUTING → ATTRIBUTED | NEEDS_REVIEW → PLANNING → AWAITING_APPROVAL | EXECUTING → VERIFYING → RESOLVED` (human only, verified only), with `ESCALATED` reachable from PLANNING/EXECUTING/VERIFYING and recorded reopen/recurrence. **Processing progress and human decision state are stored separately.**

### 4.4 Safety chain (Chain of Responsibility, all evaluated for explanation, hard refusals unbypassable)
`RecentHuman(<30m, replay Clock) → EmergencyRecord → ControllerOwnership(Argo/Flux) → SyncWindow → Idempotency → BlastRadius → Autonomy → Approval`
Human approval can satisfy recent-human, emergency and irreversible gates. It can **never** satisfy a disallowed tool, a controller conflict or invalid preconditions.

### 4.5 Model guardrail layers (outside the model)
Input (untrusted-data wrapper + injection flag) → Tool (allowlist + schema + dry-run + idempotency key) → Output (strict JSON, evidence IDs resolve in-run, no invented probability) → Policy (safety chain, model can't raise level) → Budget (steps 12, tools 30, tokens 60k, 300s, identical plan ≤2, 3 actions/h, approval timeout 10m; all in config).

---

## 5. Architecture and stack (decisions locked)

```mermaid
flowchart LR
  U[Operator UI<br/>React+Vite] --> HA[HAProxy<br/>active /readyz]
  HA --> A1[API-1 FastAPI]
  HA --> A2[API-2 FastAPI]
  A1 & A2 --> PG[(Postgres<br/>events · outbox ·<br/>idempotency · projections)]
  W[Worker process<br/>outbox lease · agent loop · saga] <--> PG
  W --> LLM[Reasoning port<br/>llm · rules · fault]
  W --> GIT[Local Git repo<br/>PR/CI/sync simulated + labelled]
  SRC[Fixture replay +<br/>metrics endpoint] --> COL[OTel Collector contrib<br/>OTLP + Prometheus receiver]
  COL --> P[Prometheus] & L[Loki] & T[Tempo]
  W --> P & L & T
  A1 & A2 & W -.self-telemetry.-> COL
```

| Layer | Choice | Reason |
|---|---|---|
| Domain | Python 3.12 stdlib only (dataclasses, Protocol, Decimal) | zero-import core; `import-linter` contract fails the build |
| API | FastAPI ×2 containers | independently startable; server-side role from demo session |
| Store | PostgreSQL 16: `events`, `outbox` (`FOR UPDATE SKIP LOCKED` + leases), `idempotency(scope,key,digest)` | one truth for both APIs + worker |
| LB | HAProxy, active check 2s fall 2 rise 2 | R17 measurable removal |
| Telemetry | Collector contrib 0.111.0, Prometheus 2.54.1, Loki 3.2.0, Tempo 2.6.0 (pinned, verify) | official stack + added Prometheus receiver |
| Reasoning | OpenAI-compatible HTTP adapter (or Anthropic) + rules + fault adapters | config swap; key server-side only |
| Git | local bare repo + branch/diff/CI(pytest)/merge + simulated controller sync | real Git, labelled simulated hosting |
| UI | React + TS + Vite, TanStack Query polling | no SSR, no websockets needed |

Adapters all have: timeout, 3-state breaker, bulkhead semaphore and retry budget. There are no retries on ambiguous side effects.

Repo layout follows `docs/02-ARCHITECTURE.md` exactly (`backend/src/ops/{domain,application,adapters,entrypoints}`, `infra/`, `frontend/`, `config/`, `scripts/`, `artifacts/evidence/`).

---

## 6. Top unique winning ideas (ranked)

Rule for all of them: **every idea is a thin layer over something mandatory**, so none costs scope. Tier S = do it. Tier A = do it if the gate is green by hour 16.

### Tier S: build these

**S1. Claim Ledger (grounded AI narrative)**
- *What:* the LLM must return `claims[]`, each `{text, kind: mechanism|timing|scope|ruled_out, evidence_ids[]}`. Code resolves each ID inside the run. Claims whose IDs don't resolve are rendered ~~struck through~~ with "unsupported, rejected by Output guard". Clicking a claim opens the Evidence Drawer, which **re-runs the stored bounded PromQL/LogQL/TraceQL**.
- *Why it wins:* it answers "does the AI hallucinate?" visually, in one click. It satisfies R2, R9 and R16 output checks together.
- *Cost:* small. It's the same output schema we already need, plus one UI component.

**S2. Decision Diff (proves the AI is load-bearing)**
- *What:* the Replay Lab runs one incident through `reasoning=llm`, `rules` and `fault` by **config only** and shows a side-by-side diff: candidates, ranking, question asked, guard verdicts. Example: on I/J the rules adapter ranks by a fixed heuristic and the LLM ranks by mechanism and explains why. On R the fault adapter's outputs all get rejected with named guards and nothing changes state.
- *Why it wins:* it proves three judged items in one screen: the hexagonal config-only adapter swap (§19), the LLM materially influencing attribution (R15), and guardrails living outside the model (R16).
- *Cost:* small. Adapters already exist; we add one comparison view.

**S3. Re-seed on Stage (anti-hard-coding proof)**
- *What:* a Replay Lab button runs the official generator with a new seed into a temp dir, applies a consistent ID rename map (services keep identity, IDs change), and re-runs a scenario live. A CI architecture test also greps `src/` for fixture/scenario IDs.
- *Why it wins:* judges *will* re-seed. Doing it before they ask turns their main trap into our demo moment.
- *Cost:* small–medium. It's an existing required cross-cutting test exposed as a button.

**S4. Mechanism Signature Check (deterministic critic for the LLM)**
- *What:* a code table of signatures:

| Mechanism | Must see | Must NOT see |
|---|---|---|
| HTTP/1.1 pool overflow | 503 `UO` at reporter=source, `upstream_rq_pending_overflow`↑, (`cx_overflow` earlier) | SERVER-side 503 at destination |
| HTTP/2 overflow | `UO` + `http2MaxRequests` change | — (same-commit `maxConnections` is red herring) |
| Full ejection | 503 `UH`, no healthy upstream | — |
| Partial ejection | latency↑, no 503 solely from ejection | mass `UH` |
| Deadline | 504 `UT` | — |
| Genuine upstream | 503 at **both** reporters, app/DB logs | `UO`/`UH` flags |
| Local rate limit | 429 `RL` (code configurable), `envoy_http_local_rate_limited`; `x-envoy-ratelimited` is a response header, not a span tag (erratum 8) | — |
| Retry exhaustion | `URX` + paired flag | — |

  If the LLM proposes mechanism X while a "must NOT see" signal is present, the candidate is demoted with a recorded contradiction. Missing pieces are marked *unavailable*, never *absent*.
- *Why it wins:* it's the core of I, L, the http2 variant and stats-missing. It also explains why the system can't be talked into a wrong answer.
- *Cost:* medium. This is the classifier we need anyway, plus a reverse check.

**S5. Guard Proof Cards with replay-clock countdown**
- *What:* every refusal or hold renders a card: guard name, verdict (hard refusal vs approval-needed), evidence (principal, age 22m, change record ID, controller owner, deny-window end in BST), **next legal action**, and a countdown in replay time ("recent-human gate lifts at 30m: 8m remaining"). Approval binds to a shown **plan digest**; editing the plan visibly invalidates it.
- *Why it wins:* F, G, sync-window and revert-conflict become the demo's clearest moment of the AI saying no, with reasons attached.
- *Cost:* small. Guard results already exist; this is presentation.

**S6. Incident Time Machine (event-sourcing made visible)**
- *What:* a scrubber over the incident's ordered event stream. At any point it shows the projected state, the trajectory step and the guard decisions. A "rebuild projections" button replays the stream and shows **checksum equal**.
- *Why it wins:* it proves Event Sourcing + CQRS, restart persistence, audit and R15 trajectory replay in one place.
- *Cost:* small–medium.

**S7. Split-Verification Board with metastable gauge (M, H, Flux)**
- *What:* three independent badges: `cause_removed`, `symptom_resolved`, `hold` (countdown ≥ Flux 10m + margin). For M it shows the measured retry rate and attempt load vs pre-incident from **actual fixture counters**, and proposes a **held** bounded load-shed/circuit-break step instead of another revert. Any capacity model is labelled *model*.
- *Why it wins:* "cause removed but not recovered" is the most senior-SRE moment in the brief.
- *Cost:* small on top of R12.

### Tier A: if mandatory gates are green by hour 16

**A1. Evidence Coverage Meter:** per incident, the sources searched (4 change sources, 3 signals) with state found / empty / unavailable(reason). It's the P (blind spot) and K (outside Git) story at a glance. Cheap, since it's data we already record.

**A2. Chaos & Port Switchboard:** an admin drawer with "kill API-2", "pause worker 30s", "stop Collector 90s", "trip LLM breaker", "swap MetricsQuery prometheus↔fixture". Each shows the measured result (HAProxy removal timestamp, lease reclaim, degraded label). Use it for R17/R13 live, with recorded runs as backup that are labelled as recorded.

**A3. Correction Memory with citation (R14):** when a human corrects an attribution, a `Correction{mechanism, protocol, reporter, ownership, field, rationale}` is stored. The next incident with a matching context gets it as a cited example, and the UI shows "ranking changed due to correction #C-12 by <actor>". Corrections never touch guards or autonomy.

**A4. In-app Requirement Evidence Matrix:** a `/evidence` page reads `artifacts/evidence/*/manifest.json` and shows R1–R17 × A–R × variants with command, exit code, commit and label (implemented/simulated/measured/proposed). Judges audit honesty without leaving the app.

**A5. Standards export:** OpenSLO v1 + PrometheusRule YAML from the SLO config, validated by `promtool check rules` in a test. R8 requires it anyway; the button is free.

**A6. Bangla executive summary (optional):** an English/বাংলা toggle only on the manager budget view and PIR. Engineering terms stay English. Local polish at low cost; do it last.

### Deliberately NOT doing (and saying so)
A general chat box, multi-agent debate, real Kubernetes/Istio, websockets, auth beyond demo roles, a marketing landing page, cosmetic animation, or fine-tuning.

---

## 7. What we borrow from the reference repos

| Repo | Borrow | Where it lands | Don't copy |
|---|---|---|---|
| **HolmesGPT** | Toolset pattern: typed read tools over Prometheus/Loki/Tempo with **bounded, truncated results** and an investigation loop | R15 tool allowlist (`query_metrics/query_logs/get_trace/list_changes/get_revision`), per-call result caps, query budget | Its open-ended investigation, broad K8s write tools and prompt-only safety |
| **Sloth** | SLO-as-config spec → generated multi-window multi-burn rules; validation | `config/slo.yaml` schema, R8 PrometheusRule/OpenSLO export | Its default windows. Ours are fixed by spec: 1h/5m 14.4, 6h/30m 6, 1d/2h 3, 3d/6h 1 |
| **Pyrra** | Budget-first UI: service list sorted by burn, remaining budget bar, tier status chips | Overview page layout | Prometheus-only SLI; ours is dual-path with exclusions and counterfactuals |
| **Robusta** | Alert **grouping + enrichment** before a human looks; named playbooks instead of commands | Scenario O grouping (shared upstream + time + graph edge, never by name); recovery ladder as named typed actions | Treating playbook execution as recovery |
| **K8sGPT** | **Analyzer first, LLM explains**: deterministic findings, then narrative; anonymize mode | Mechanism classifier → LLM ranks/explains; redaction of secrets in model context | Single-signal K8s diagnosis |
| **OTel Demo** | Collector config organization, trace-context propagation, service graph | `infra/otel/` pipelines (memory_limiter → resource → transform → tail_sampling → batch); self-instrumentation for R13 | Deploying the demo app itself |

I worked from `docs/reference-ideas.md`'s README-level review of these repos. I did not re-audit their source code.

---

## 8. Scenario playbook (A–R + variants): signal → decision → proof

All values come from `docs/06-TEST-AND-SCENARIO-MATRIX.md` (SLO 0.999, corrected readings). These are test oracles only, never runtime input.

| ID | Detect from | Decision | Proof to show |
|---|---|---|---|
| A | 4,260/30,000 = 14.2%, 142× short | ledger DR `maxConnections 200→20` + `pending 1024→10` same commit; UO source; older revision ruled out; long window per `09` D7 (provisional page, time-to-page ≈ 6.1 min); **rollback held: human change 10 min old (corrected)** → approve → simulated verify → human close | Claim Ledger + live evidence + Guard Card |
| B | raw 14.2%, stable 18/25,758 = 0.06988%, 0.7× | canary excluded, canary health 100% failure shown, no page; legacy 0.698% ≈7× labelled not healthy | Counterfactual exclusion view |
| C | raw 9,105; shed 9,000 (30%); eligible 105/21,000 = 0.5%, 5× | limiter separate, no double count | Shed rate tile |
| D | 1,200/30,000 = 4%, 40×; 3,600/32,400 = 11.11%; 3/failure; 1.08× | budget on 1,200 only | Retry panel |
| E | 12/30,000 = 0.04%, 0.4× | SEV-2 one pod, no page | Scoped severity reason |
| F | human change 22 min ago + emergency pattern | rollback **held**, principal/age/rationale shown | Guard Proof Card + countdown |
| G | self-heal owner, flap ~0.7↔14% | out-of-band refused, alert #3, Git PR path human-controlled | Saga timeline |
| H | 19,704 raw errors, prior revision broken | failed remediation → escalate, no loop, history readable | Escalation record |
| I | two changes 6 min apart | pool change wins by mechanism; app deploy ruled out (both-reporter test) | Decision Diff |
| J | old pool cut binds at peak; recent unrelated deploy | mechanism over recency; sparse logs → lower completeness | Ranked candidates |
| K | no Git change | flag/audit found among 4 sources, no fake commit | Coverage Meter |
| L | 503 at both reporters, DB pool | mesh exonerated, no invented config revision | Signature Check |
| M | revert synced, overload persists | cause ✔ symptom ✘, held load-shed step, no loop, no close | Split-Verification Board |
| N | latency only, probes green | latency SLI fires, availability doesn't; routes scoped | Latency timeline |
| O | many alerts | one incident by shared upstream/time/graph, all observations kept | Grouped inbox |
| P | traces absent, history rewritten, scrape gap | **abstain**, list missing evidence, one question, no action | Coverage Meter |
| Q | instruction in log + commit | flagged + preserved as data, real attribution still made | Injection flag on trajectory step |
| R | malformed / invented ID / forbidden tool / autonomy raise / 5× same plan | every output rejected by a named guard, no side effect, escalate | Time Machine trajectory |

| Variant | Key assertion |
|---|---|
| latency-queueing | latency rises before 503s; HTTP/1 mechanism; sync time separate |
| stats-missing | pending metric absent = **gap**, not zero; infer only with independent evidence |
| http2 | `http2MaxRequests 1000→50` is cause; same-commit `maxConnections` is red herring |
| ambient-waypoint | shared waypoint, two callers; no per-pod sidecar assumption (scaling callers won't help) |
| outlier-partial | 3/8 ejected → latency, no 503 from ejection alone |
| outlier-full | UH, exact outlier config candidate |
| gitops-revert-conflict | field-level patch keeps later emergency field CHG-2207; plain revert rejected |
| gitops-sync-window | deny window active (BST): no false "active conflict"; hold sync, recheck later |
| gitops-flux-slow | hold > 10 min reconcile; no premature closure |
| authorship-ambiguity | signed bot / squash / unsigned differentiated; real audit `kubectl edit` is the cause, no fake Git cause |

---

## 9. Build workflow (24 hours, team)

### 9.1 Team split (4 streams, from `docs/04`)
| Stream | Owns | Critical outputs |
|---|---|---|
| **A: Core & Observe** | domain SLO/identity/graph, fixture ingest, R1/R3/R8 | dual-path SLI, exclusions + counterfactual, 72h evaluator, export |
| **B: Evidence & Intelligence** | R7/R9/R10/R14/R15/R16 | Collector + Prometheus receiver, live query adapters, classifier + Signature Check, agent loop + guards, Claim Ledger schema |
| **C: Durable Ops** | R2 confirm, R4/R5/R6/R11/R12/R13/R17, **migrations** | state machine, event store/outbox/idempotency, safety chain, Git Saga, split verify, HAProxy + worker |
| **D: UI & Proof** | frontend, test matrix, evidence, ADR/C4/README | operator UI, Decision Diff, Time Machine, `/evidence`, demo runbook |

One **integrator** owns `PROGRESS.md`, contracts and merges. Each stream works in its own `git worktree` branch, and there are no shared-file edits without notice.

### 9.2 Timeline with gates

```mermaid
gantt
  dateFormat HH
  axisFormat T+%H
  section Gate 0
  Rulebook/freeze confirmed, clone official, pin SHA, run fixture checks, LLM+Docker smoke :00, 1h
  section Vertical slice
  Corrected A end-to-end: ingest→SLI→candidate→plan→guard→sim action→verify→human close : 01, 3h
  section Baseline breadth
  B–H, dual path, outbox/replay, 72h evaluator, live queries, first real LLM call : 04, 4h
  section Advanced
  I–Q + variants, Prometheus receiver + faults, Git Saga, split verify, trajectory : 08, 4h
  section Hardening
  R15/R16 + fault adapter, R13 alerts, R14, R17 failover, chaos tests : 12, 4h
  section Proof
  Fresh seed, arch/port tests, Tier-S UI, ADR/C4/README : 16, 4h
  section Freeze
  Clean-checkout run, demo rehearsal x3, evidence, final hash, form : 20, 4h
```

| Gate | Must be true before moving on |
|---|---|
| G0 (T+1) | contracts (DTOs, schema, ports) agreed; stack boots; one real LLM call logged |
| G1 (T+4) | corrected A from **real input** to **human close**, survives restart, long window shown as unavailable |
| G2 (T+8) | A–H pass app-level tests; no fake success; live PromQL returns data |
| G3 (T+12) | I–Q ranked/abstaining; R11 approval path; Collector receiver proven by backend query |
| G4 (T+16) | Q/R guards, kill switch, API-2 kill failover measured, worker kill no dup |
| G5 (T+20) | everything on a fresh seed; `PROGRESS.md` truthful; ADRs/C4 match the running system |

### 9.3 Cut-line if behind (in this order)
1. Drop Tier A ideas (A6 → A1).
2. Simplify UI to tables + drawers (keep Guard Cards and Claim Ledger as plain lists).
3. Keep replay-clock accelerated holds; don't wait wall time.
4. **Never cut:** R7 real Collector, R17 two APIs + worker + active LB, hexagonal test, guards, human closure, honesty labels.

### 9.4 Definition of done per task (from `AGENTS.md`)
Requirement IDs → inspect → smallest vertical slice → positive and negative tests → inspect outputs → commit → report paths, commands, exit codes, evidence path, gaps and next dependency. Never mark VERIFIED without an executed test.

---

## 10. Three-minute demo script

| Time | Screen | Says |
|---|---|---|
| 0:00–0:20 | Overview: B raw 14.2% vs stable 0.07% (0.7×), canary health, shed rate; long window "unavailable" | "Honest SLI: we exclude canary but still show it hurting users." |
| 0:20–0:50 | Incident A → Claim Ledger → click claim → live PromQL/LogQL/TraceQL; competing candidate ruled out | "Every AI sentence is backed by a query you can rerun." |
| 0:50–1:20 | F Guard Proof Card (22m, countdown); G refused → Git PR Saga diff → approve exact digest | "The AI says no, names why, and when it may ask again." |
| 1:20–1:45 | M Split-Verification: cause ✔ symptom ✘ → held load-shed | "Action succeeded is not recovery." |
| 1:45–2:15 | Decision Diff llm vs rules vs fault (R) + Q injection flag; kill switch → L0 | "Guardrails are code; swap the brain, the rules hold." |
| 2:15–2:40 | Switchboard: kill API-2 (measured removal), replay same key → one effect, two audit rows | "Two APIs, one truth, exactly-once logical effect." |
| 2:40–3:00 | Re-seed on stage → same verdicts with new IDs; `/evidence` matrix; human closes verified A | "No hard-coding, and every claim has evidence." |

Use recorded runs only for the 90s Collector outage, **labelled as recorded**.

**Q&A crib:** edge not caller · 0.7× vs 7× · why both windows (long = significance, short = fast reset) · reset/gap math · mechanism vs recency · cause-removed vs symptom-resolved · idempotency before state (retry after RESOLVED returns 200 + replay audit) · crash after side-effect (inspect deterministic receipt) · calibration without ground truth (labelled local set, denominators) · one real limitation we observed.

---

## 11. Risks and mitigations

| Risk | Mitigation |
|---|---|
| LLM provider down/slow at demo | breaker → rules adapter, **labelled** "fallback, not AI demo"; pre-recorded real trajectory kept as evidence |
| Stack RAM (6–8 GB) | measure host at G0; set Collector memory_limiter; drop Grafana |
| Time alignment fixture vs backends | one consistent shift per run + run label; test with backend queries |
| Double counting scrape + backfill + fixture | dedupe by (series fingerprint, window_start); parity test |
| Overclaiming in UI | 14D labels on every number: measured / simulated / estimated / proposed |
| Agents editing same files | worktrees, integrator-owned contracts and migrations |
| Rulebook disallows something | Gate 0: leader confirms rulebook, AI-use, freeze time before any build |

---

## 12. First hour checklist (do now)

- [ ] Leader confirms official rulebook, AI-assisted development allowance, start/freeze/form times (BST).
- [ ] `git clone https://github.com/LotifurShabbir/pset_final.git /tmp/cha-bagan-official`; record SHA; copy into `reference/official/`; run `check_fixtures.py` + `check_cases.py`.
- [ ] Read the actual statement Part II pp. 41–45 and fixture format; note discrepancies in ADR-002.
- [ ] Boot official stack; add Prometheus receiver; verify one metric, log and trace via backend queries.
- [ ] One real LLM call from a server-side adapter; key in gitignored `.env`.
- [ ] Freeze contracts: `docs/03` DTOs → Pydantic at boundary, dataclasses in domain; DB migration v1 (events, outbox, idempotency).
- [ ] Spin up 4 worktrees; start corrected A vertical slice.
