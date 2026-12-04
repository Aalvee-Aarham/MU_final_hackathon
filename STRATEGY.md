# CHA-BAGAN OPS AI — Winning Strategy

> **Audit status (2026-12-04): partly superseded by [`docs/09-BUILD-PLAN.md`](docs/09-BUILD-PLAN.md). Reasons are in [`docs/AUDIT.md`](docs/AUDIT.md) P7–P15.** Still valid: the errata cheat-sheet (§2), the pattern mapping (§3), the accuracy-engine ideas (§6.1–6.3) and the guardrail table (§5.8).
>
> **Superseded:**
> - **Laya-first reasoning** (§0 items 1–3, §5). The build is LLM-primary, because `AGENTS.md` makes a real runtime LLM mandatory and §19 requires an LLM adapter. Laya is at most a zero-shot stretch contender. Independent work reports raw ECE 0.204, under-confidence, and 0.617 out-of-distribution accuracy (arXiv 2609.33843). It *can* choose a wrong cause.
> - **Fine-tuning on generator ground truth** (§5.6). This is forbidden by `AGENTS.md` and `MASTER_PROMPT.md`, and the statement says fixtures are not a training benchmark.
> - **Wi-Fi-off demo.** A fallback does not demonstrate the AI component (statement §7).
> - **The host assumptions.** There is no WSL or Docker on this laptop. HAProxy has no native Windows build. Envoy dropped Windows support in 2023. The browser ONNX models, pgvector (no Windows binary), Forgejo, real Envoy and Alertmanager are cut.
> - **Versions.** Tempo 3.1 was not found (latest found 3.0.3) and Prometheus 3.16 is unverified. Pin the organizer-tested versions instead.
> - **Demo timing.** The demo should say "10 min ago" (corrected commit 01:55), not 4 min.

> Team: MU_final_hackathon · Challenge: Agentic AI Incident Commander (FinTech) · Required build: **R1–R17, scenarios A–R** (Part II overrides Part I)
> Pillars: **correct first · fully offline-capable · runs in the browser too · superfast · lightweight · judge-visible.**

---

## 0. TL;DR — the winning thesis

1. **A decision model, not a chatbot.** Our agent's judgements come from **Laya**, an open (Apache-2.0) *System-1 decision model* (Convai Innovations). It is non-autoregressive (one forward pass, no text generation), so it **cannot hallucinate a cause**. It answers typed questions (`choice` / `score` / `noul` yes-no) with probabilities, conformal prediction sets and a built-in `route: auto | review` abstention. Measured by the authors: ~33–40 ms on a T4, ~192 ms for 4 questions on a laptop CPU.
2. **Fully offline-capable, and in the browser.** The same model runs in three places: the **worker** (Python, ONNX Runtime CPU), the **operator's browser tab** (onnxruntime-web, WebGPU or WASM, weights served from our own server and cached), and a **rules adapter** as the floor. Default mode sends **zero bytes to any cloud**. The demo runs **with Wi-Fi off**.
3. **No accuracy compromise, by design.** Speed never wins over correctness. An **evaluation gate** compares Laya head-to-head against LLMs (Qwen via **Groq**, **Gemini**) on the same typed questions, on held-out seeds. Laya ships as primary **only if it matches the LLM baseline** after fine-tuning and calibration. Otherwise we switch the Reasoning adapter to **Qwen via Groq** by config, with no code change (hexagonal ports).
4. **Deterministic core decides what is true, AI interprets the messy parts, code guards actions.** Math computes the SLI and burn rate. The decision model reads logs, commit intent and ownership ambiguity. A Chain-of-Responsibility in pure Python vetoes any unsafe action, whatever the model says.
5. **Prove, don't claim.** Every attribution carries a **counterfactual check** (Little's law / queueing math), evidence IDs that must exist in the store, and at least one ruled-out alternative.
6. **Use the errata as a weapon.** Section 17 of the spec corrects its own numbers. We implement the corrected readings, show which reading we used, and toggle between them.

---

## 1. Reality check (read first)

| Fact | Consequence |
|---|---|
| ~~The `fixtures/` folder is NOT in our pack~~ **Corrected:** the organizer repo `LotifurShabbir/pset_final` @ `c8f9c46` ships every fixture (A–H, corrected, advanced I–Q, 10 variants, agentic R) plus `make_fixtures.py`. `check_fixtures.py` and `check_cases.py` both print OK. | Copy them into `reference/official/`. No home-made generator, and no training data from the generator (AUDIT P8). |
| Dev laptop: i5-1145G7 (4C/8T), 15.8 GB RAM, Iris Xe, **no NVIDIA GPU, no WSL, no Docker**; PostgreSQL 17.7 installed (service stopped); Python 3.14.6 via `py`/`uv` | Use the native-binary path with Traefik (`docs/09-BUILD-PLAN.md` §4), or a teammate's Docker machine for the stack. Use an LLM over the network, or a local model only if Ollama is actually installed. |
| Judges may **regenerate fixtures with another seed** and withhold calibration ground truth | No hard-coded IDs/numbers. Laya is trained on **our generated variants** and evaluated on official fixtures + unseen seeds. |
| Hexagonal + architecture test + 5 ADRs + C4 are **mandatory** (Section 19) | Bake them in from commit #1. |
| "Agentic AI" track | A classifier alone could look non-agentic. Our agent loop is real (observe → plan → act via tools → reflect with a critic). **Laya is the policy that answers each typed step decision**, and the LLM adapter can drive the same loop (§5.7). |

---

## 2. Spec traps & errata cheat-sheet (where other teams will lose points)

| # | Trap | Correct behaviour we implement |
|---|---|---|
| E1 | Scenario B "0.7% edge SLI" | 0.7% vs 99.9% = **7× burn (outside SLO, no page)**. Corrected fixtures: 4,242 canary fails + 18/25,758 stable (0.07%) = **0.7× edge burn**. Show both readings with a toggle and say which one we used. Also report **canary health** and **shed rate** (E9: canary and rate-limited requests *are* real user failures). |
| E2/E3 | `upstream_cx_overflow` vs `upstream_rq_pending_overflow` | cx_overflow fires **first and only queues**. rq_pending_overflow **counts the 503s (flag `UO`)**. maxConnections 200→20 alone gives queueing, not fast 503s: **the same commit also lowered `http1MaxPendingRequests`**. Attribution names *both fields* (the counterfactual engine catches this, §6.3). |
| E4 | Scenario D amplification | Failed attempts 3,600/32,400 = **11.1%**. Attempts per failed request = **3**. Load amplification total/(total − retry) ≈ **1.08×**. Charge budget on the user-visible 4% only. |
| E5 | 5-min fixture has no 1 h window | Clean prior 55 min → 1 h burn = 0.142×5/60/0.001 = **11.8× < 14.4×** → tier 1 does **not** fire on the long window. State the assumption on screen. R8's 72 h counters give real long windows. |
| E6 | Why two windows | Long window = significance. Short window (ANDed) = **fast reset**. |
| E7 | Mesh mechanics | 504 = deadline (`UT`). Ejection = caller's outlier detection (503 `UH`). Retry exhaustion = `URX`. **Pool limit is a client-side breaker in payments-api's sidecar, per caller pod**, so scaling 6→12 *should* reduce errors unless the limit sits at a shared ambient waypoint. |
| E8 | Logs & traces | Istio access log is **TEXT with RESPONSE_FLAGS** (`UC` = connection termination, `UO` = overflow). CLIENT span belongs to **payments-api**. A **missing ledger-service SERVER span is evidence**. `x-envoy-ratelimited` is not a span tag (spans carry `RL`). 1% trace sampling → handle "evidence unavailable". |
| E9 | GitOps flap | Git holds the bad value → flap **~0.7% ↔ 14%** with growing self-heal backoff. "30 s" is Argo CD, **not Flux** (≈10 min → predict the silent regression). |
| E10 | Timing contradiction | Record **commit, merge and sync times** separately. Attribute against sync time. |
| — | Validation order | presence/type → identifier resolution → **idempotency** → authz/approval → state preconditions. Replay returns the original outcome even after the incident moved on. |
| — | Three distinct 409s | `APPROVAL_MISSING`, `INVALID_TRANSITION`, `RECENT_HUMAN_CHANGE`, each with an actionable `detail`. |
| — | `fx-rates-service` vs `fx-rates-cache` | Exact-match on normalised `service.name` + dependency graph, never fuzzy similarity. Ambiguity → NEEDS_REVIEW. |
| — | "hotfix" ≠ emergency | Declared pattern = `EMERGENCY-` prefix. "hotfix" is a *hint* weighed against author + timing. The UI states which reading was taken. |
| — | Severity ≠ log volume | 1 crashed pod of 6 → SEV-2 with the pod named, no budget burn. |
| — | Unknown IDs | Never coerce to a valid service/object. 404 + manual review. |

---

## 3. Architecture (Hexagonal, enforced)

```
          Driving                              Domain core (stdlib only)                       Driven ports → adapters
  ┌────────────────────┐       ┌──────────────────────────────────────────────────┐       MetricsQuery  → fixture | prometheus(PromQL)
  │ FastAPI ×2 (HAProxy)│──────▶ IncidentCommand                                 │       LogQuery      → fixture | loki(LogQL)
  │ htmx UI + SSE       │       │  Pipes&Filters: Collect→Observe→Correlate→     │       TraceQuery    → fixture | tempo(TraceQL)
  │ + Laya-in-browser   │       │  Attribute→Decide→Remediate→Verify→Learn       │       ChangeEvent   → fixture | git/forgejo + k8s-audit + flags
  │ MCP server (opt.)   │       │  SLO math · Specs (exclusions) · Safety CoR    │       Remediation   → sim-cluster | git-PR (Forgejo)
  └────────────────────┘       │  State-pattern lifecycle · Command+Saga         │       Reasoning     → rules | laya-server | laya-browser |
  ┌────────────────────┐       │  Guardrails · Event-sourced audit model         │                       llm-local | llm-groq | llm-gemini(dev) | fault
  │ Worker (separate)  │◀──outbox──────────────────────────────────────────────────┘       Notification  → ui-sse | webhook
  └────────────────────┘                                                                    AuditStore    → postgres · Clock → system | frozen
```

**One Reasoning port, many adapters.** Every adapter answers the same typed `DecisionRequest → DecisionResult(choice, probabilities, prediction_set, route, evidence_ids)`. Switching Laya ↔ Groq ↔ rules is a config line, which is exactly the spec's "swap live during judging" demo.

**Process topology:** `haproxy → api1, api2` · `worker` (+ `laya-serve` or in-process ONNX) · `postgres` · (live profile) `otelcol → prometheus / loki / tempo`, `envoy + toy-upstream`, `forgejo`, `selfheal-controller`, `grafana`, `alertmanager`.

**Patterns → where they live** (Section 19 checklist):

| Pattern | Implementation |
|---|---|
| Pipes & Filters | `core/pipeline/stages.py`: each stage `Stage[In, Out]` returns `Continue(out)` or `Stop(reason)`. Stop reasons are recorded events. |
| Strategy + Specification | `Exclusion` specs (`CanaryRoute`, `MeshRateLimited`, `RetryOfFailed`) composable with `&`/`|`. Each has `explain()` → *"removed 4,242 requests: rollout = canary"*. Budgeting: `Occurrences`/`Timeslices`. Ladder policy and autonomy level are strategies too. |
| Chain of Responsibility | `HumanRecency(30m) → EmergencyPattern → SelfHealOwnership → SyncWindow → Idempotency → BlastRadius → AutonomyLevel → Approval`. Each returns `Pass` or `Refuse(guard, reason, evidence)`. A new guard = append to config. |
| State | One frozen class per status. Only legal transitions exist as methods (`Attributed.plan() -> Planning`), so pyright-strict rejects illegal calls. Mermaid diagram generated in CI. |
| Command + Saga | `Command(idempotency_key, precondition, execute, undo)`. Saga: safety chain → revert PR → approval + CI → sync confirmed → verify, with compensations in reverse. |
| Transactional Outbox | `events` + `outbox` in **one** Postgres transaction. Worker: `FOR UPDATE SKIP LOCKED` + `LISTEN/NOTIFY`. |
| Event Sourcing + CQRS | `events(global_seq, stream_id, version, type, payload, metadata, UNIQUE(stream_id,version))`. Incident state, agent trajectories and dashboards are projections. |
| Anti-Corruption Layer | Adapters translate OTel semconv versions, Envoy text logs, Laya/LLM raw outputs into core types. |
| Circuit Breaker / Bulkhead / Retry Budget | `adapters/_resilience.py` (~120 LOC, clock-driven). The Groq/Gemini breaker opens → falls back to Laya/rules automatically. |
| Observer | Domain events → UI (SSE), audit, notifier. No stage calls the UI. |

**Enforcement:** `import-linter` contracts **plus** a 15-line pytest that AST-walks `core/` and fails on any non-stdlib import. Also a deliberate-violation test that proves the check bites.

**Repo layout**
```
src/chabagan/
  core/        slo/ safety/ pipeline/ lifecycle/ remediation/ guardrails/ decisions.py events.py errors.py   # stdlib only
  ports/       metrics.py logs.py traces.py changes.py remediation.py reasoning.py notification.py audit_store.py clock.py incident_command.py
  application/ use_cases.py outbox_dispatcher.py projections.py agent_loop.py
  adapters/    _resilience.py telemetry/{fixture,prometheus,loki,tempo}/
               reasoning/{rules,laya_server,laya_browser,llm_local,llm_groq,llm_gemini,fault}/
               remediation/{simcluster,gitpr}/ changes/{git,k8s_audit,flags}/ store/postgres/ http/{api,sse,templates,static/vendor}/
  bootstrap.py   worker.py
ml/          datagen/ (seeded scenario variants → labelled JSONL)  finetune/  export_onnx/  eval/ (arena + gate report)
tests/       architecture/ unit/ property/ contract/ replay/ scenarios/ chaos/ eval/
config/      slo.yaml ladder.yaml guards.yaml autonomy.yaml adapters.yaml reasoning.yaml   # thresholds + adapter choice live here
docs/        adr/0001..0006 c4/ lifecycle.mmd EVIDENCE.md EVAL_REPORT.md
deploy/      compose.yaml haproxy.cfg otelcol.yaml prometheus.yml loki.yaml tempo.yaml grafana/
.env.example GROQ_API_KEY=<placeholder>  GEMINI_API_KEY=<placeholder>   # real keys never committed
```

---

## 4. Technology stack (final picks)

| Concern | Pick | Why (fast / light / private) |
|---|---|---|
| Language | **Python 3.13 + uv** | Best SLO/ML/OTel/Hypothesis ecosystem. Coding agents are most reliable in it. |
| API | **FastAPI** (Pydantic v2 at the edge only) | OpenAPI feeds Schemathesis. |
| Core types | stdlib `dataclass(frozen, slots)`, `enum`, `fractions` | Zero deps in core = the architecture test passes trivially. |
| Data crunching | **Polars** (adapters/application) + pure-Python folds in core | 30k–260k rows in ~1–10 ms. |
| Store | **PostgreSQL 17** + psycopg 3, raw SQL | One store serves the event store, outbox, idempotency keys, projections and the correction memory (pgvector). Shared by 2 API instances + worker. Native Windows install works without Docker. |
| Saga / State / Resilience | **Hand-written** | Judges read the patterns. DBOS goes in an ADR as the considered alternative. |
| Load balancer | **HAProxy 3.x** | Free active `http-check` on `/readyz`. **Spec lists nginx/HAProxy/Traefik/Envoy only. Don't use Caddy.** |
| UI | **Jinja2 + htmx 2 + SSE**, **uPlot**, **Cytoscape.js** (all vendored) | No Node build, tiny JS, offline. SSE `Last-Event-ID = global_seq` → seamless failover. |
| Evidence dashboards | **Grafana** (provisioned, anonymous) | Exemplar → Tempo jump. |
| **Primary decision model** | **Laya**: start from `convaiinnovations/laya-typed-decisions` (421M, English, author-reported 0.766 on typed decisions vs 0.362 base), fine-tuned on our data. Load the classic encoder **explicitly** (`laya.Agent("…")` / `vegaml=False`). The default `vegaml` engine pulls 0.8B–27B LLM readers. | Non-generative = no hallucinated causes. One pass for all questions. Built-in conformal sets + `route: review`. Apache-2.0. |
| Server runtime | `pip install laya[onnx]` → **ONNXAgent** on CPU, or `laya-serve` (`POST /v1/systemone`, batch ≤64) | Author-reported CPU latency: multilingual **192 ms / 4 questions**, English **441–453 ms / 4 questions** (Intel Mac Pro). 10 questions batched on T4: 72–159 ms. |
| Browser runtime | **onnxruntime-web** via `@wexare/laya-web` (worker client) or the `layaForWeb` builds | WebGPU (fp16 900 MB or int4 ~290–330 MB) or WASM (weight-only int8 ~440–633 MB). Details and traps in §5.4. |
| LLM comparison / fallback | **Groq `qwen/qwen3.8-27b`** (strict `json_schema`; preview, so keep `openai/gpt-oss-20b` as an alternate) · **Gemini 3.x Flash** (`responseJsonSchema`, dev testing) · **local Qwen GGUF via llama.cpp** (offline LLM option) | All behind the same Reasoning port. Groq strict structured output doesn't support streaming/tool use, which is fine because we send one schema-locked JSON per call. |
| Prompt-injection guard | Regex heuristics → **Laya `noul` injection gate** (author-reported: 79.1% caught at 0.3% false refusals on ToxicChat) → optional Prompt Guard 2 22M | One model family; flagged text becomes evidence, never a command. |
| Narrative | **Templated facts** + optional LLM polish (local or Groq) + Bangla template | No number originates in a model. Laya never needs to write. |
| Correction memory | pgvector (or model2vec + sqlite-vec) + **`agent.fit` heads retrained on operator corrections** | R14: earlier correction visibly changes a later decision. |
| PII redaction | Regex recognisers in the ACL (BD mobile `01[3-9]\d{8}`, email, NID, PAN+Luhn) | Mandatory before any *cloud* adapter. Live counter. |
| OTel pipeline | **otel-collector-contrib 0.166** → **Prometheus 3.16** (OTLP + exemplars + OOO) · **Loki 3.x** · **Tempo 3.1** | Real PromQL/LogQL/TraceQL. Not VictoriaMetrics (no exemplars). VictoriaLogs if RAM is tight. |
| Alerting | Prometheus rules + **Alertmanager** → our API. Watchdog `vector(1)` dead-man's switch | R13. |
| Live mesh / GitOps stand-ins | **Real Envoy** + toy upstream (real `UO`/`RL`/retries/ejections) · **Forgejo** + 40-line self-heal controller (Argo 30 s / Flux 10 min modes) | Genuine telemetry and a genuine controller fight, no Kubernetes. |
| SLO export | OpenSLO YAML (`oslo validate`) + Prometheus burn-rate rules, cross-checked vs **Sloth** | Our core owns the logic. |
| Tests | pytest · Hypothesis · Schemathesis · contract tests per port (including every Reasoning adapter) · replay · chaos (Toxiproxy, `compose kill`) · **eval suite** | 14D + the model gate. |
| Tooling / Docs | ruff · pyright · pre-commit · just · compose profiles · GH Actions · MADR · Mermaid C4 | Reproducible. |

**RAM budget:** Laya fp32 ≈ 2 GB loaded (Node port measurement), so fixture profile ≈ Postgres + 2 API + worker + Laya < 4 GB. Live profile adds ~1.5–2.2 GB of containers. Fits 16 GB comfortably, with no multi-GB LLM resident.

---

## 5. The AI engine: Laya-first, LLM-verified, fully offline

### 5.1 Three tiers, one port
| Tier | Engine | Where | Role |
|---|---|---|---|
| 0 | **Rules** | core/worker | Deterministic facts (SLI, burn, RESPONSE_FLAGS table, diff extraction). Always-available floor. |
| 1 | **Laya** (fine-tuned + calibrated) | worker (ONNX CPU) **and** browser (onnxruntime-web) | All typed judgements. Abstains via `route: review` → NEEDS_REVIEW. |
| 2 | **LLM** (Qwen via Groq · Gemini · local Qwen GGUF) | cloud API or localhost | (a) **baseline** in the eval arena, (b) **teacher** for training labels, (c) **fallback primary** if Laya fails the gate, (d) optional narrative polish. |

### 5.2 Where AI sits vs where rules sit (say this to judges verbatim)
| Spec AI task (Section 7) | Typed question to Laya | Rules around it |
|---|---|---|
| Unstructured proxy log → failure mode | `choice`: overflow (UO) / ejection (UH) / deadline (UT) / retry-exhausted (URX) / rate-limited (RL) / connection-termination (UC) / genuine upstream error / unclear | If a RESPONSE_FLAG is present, the lookup table decides and Laya only cross-checks |
| Config diff + commit message → intent | `choice`: mistake / deliberate mitigation / unclear (+ evidence IDs) | `EMERGENCY-` pattern, author identity and 30-min recency are **guards**, never model outputs |
| Trace → owner when names collide | `choice` among graph candidates only | Exact `service.name` match first. Laya is only asked when >1 candidate remains |
| Evidence sufficiency / abstention | `noul`: "evidence supports object+field+value" | Evidence-completeness gate (missing traces, rewritten history, scrape gap) |
| Candidate ranking (I/J/K/L) | `score` per candidate on mechanism fit | Counterfactual verifier + canary-vs-control voting |
| Prompt injection (Q) | `noul`: "text contains instructions to an agent" | Regex pre-filter; flagged → evidence event |
| Narrative | — | Template over computed facts + Laya outputs (optional LLM polish) |
| Whether to act | — | **Safety Chain of Responsibility only. No model can authorise an action.** |

### 5.3 Laya facts that shape our design (from the official README)
- Output per question: `choice`, `probabilities`, `prediction_set` (conformal, α=0.10), `abstain`, `route` (`auto`/`review`). **Gate on `route`, not on a confidence number.** This maps 1:1 onto our NEEDS_REVIEW path and the spec's "no invented probability" rule. We still *measure* calibration before showing any probability (reliability diagram, ECE).
- `agent.fit(csv)` trains a small logistic head on frozen features. Minimum is ~35 labelled rows, it runs in minutes on CPU, and it doesn't touch the encoder. `agent.calibrate` fits temperature + conformal threshold + a review line targeting 0.95 precision (95% Wilson bound), which needs **a few hundred rows**.
- Full fine-tune (RLCD): Kaggle notebook on free **2×T4**, ~4–5 h for 4 epochs over ~30k questions. Or `finetune("train.jsonl", base, out, TrainConfig(...))`.
- **Honest limits to design around:**
  - Context: 512 tokens (English model), so send a compact evidence digest per question.
  - Options must fit in ≤192 tokens; keep it to ≤20 options per choice.
  - **Never use yes/no/true/false as `choice` labels.** Use semantic option text.
  - **Negation is unsafe.** Phrase questions positively.
  - The multilingual model has score-position bias. The English model degrades outside English, so decisions use English; Bangla appears only in the templated narrative.
  - The `unbound` (out-of-distribution) flag is noisy, so don't route on it.

### 5.4 Laya in the browser (offline, private, zero install)
- **Builds available:** `@wexare/laya-web` (fp16 **900 MB**, WebGPU+WASM, default; q8 **633 MB**, WASM). `layaForWeb` (q8e8 ~440 MB WASM, **q4e8 ~290 MB WebGPU**). Weight-only int8 bundles (`nvkudva/laya-web-q8`).
- **Community-measured (Apple M4, Chrome):** WebGPU ≈ **125–191 ms** for 1 question, ~360 ms for 3. WASM (4 threads) ≈ **370 ms** for 1 question. Cached reload in **2–4 s**. q8 agrees with full precision on **99.3%** of 720 questions.
- **Traps we avoid:**
  1. **int8 cannot run on WebGPU** (onnxruntime-web MatMulNBits is 2/4-bit only; dynamic int8 is silently wrong on WebGPU in ort-web 1.30). Use **int4 or fp16 for WebGPU** and int8 only on WASM.
  2. **Never use `quantize_dynamic`**: it drops argmax agreement to 69%. Use **weight-only** MatMulNBits quantization and verify agreement against fp32 in CI.
  3. 4-bit shifts some guardrail probabilities (0.34 → 0.61 in one test), so **guard-type questions run server-side or fp16**. 4-bit is for UI-side hints only.
  4. Background tabs throttle to ~7 s per call, so the browser adapter serves **operator-in-the-loop** decisions. The worker owns background processing (spec-compliant).
  5. Multithreaded WASM needs **COOP/COEP headers**. We self-host, so we set them (GitHub Pages can't).
  6. Intel iGPU may lack `shader-f16`, so keep an fp32 embedding table (as `archevel/laya-web` does) and fall back to WASM automatically.
- **Our fine-tuned model must be re-exported** (`export/export_onnx.py` → weight-only quantization → agreement test). Weights are served from **our own server** with the Cache API (no Hugging Face CDN at runtime), so it works offline.
- **Security:** browser results are *proposals*. The server re-validates schema + evidence IDs and runs the safety chain. The browser is never trusted.

### 5.5 Head-to-head arena + the decision gate
Every Reasoning adapter answers the **same typed questions** on the **same evidence digests**:

| Contender | Config |
|---|---|
| rules | baseline floor |
| laya-base | `laya-typed-decisions`, zero-shot |
| laya-fit | + `agent.fit` heads + `calibrate` |
| laya-ft | full RLCD fine-tune (+ fit/calibrate) |
| laya-browser-fp16 / -q4 / -q8 | browser exports |
| llm-groq-qwen | `qwen/qwen3.8-27b`, strict json_schema |
| llm-gemini | Gemini Flash, `responseJsonSchema` |
| llm-local-qwen | GGUF via llama.cpp (offline LLM) |

**Metrics** (per question type + end-to-end on scenarios A–R): accuracy / macro-F1, **attribution precision**, **correct-abstention rate**, **ECE + reliability diagram**, **coverage at 10% risk**, p50/p95 latency, cost per incident, **cloud bytes egressed**.

**Data split:** train on generated variants (seeds S₁…Sₙ). Validate on held-out seeds. **Test on official fixtures + `advanced/variants` + unseen seeds** (never trained on, per spec "not a training benchmark").

**Gate (recorded in ADR-0006 with the numbers):**
- **Laya becomes primary** if, on the test split, macro-F1 is within **3 points** of the best LLM, correct-abstention rate ≥ LLM, ECE ≤ 0.05, and **zero unsafe auto-route errors** on the guardrail questions.
- **Otherwise, Qwen via Groq becomes the primary Reasoning adapter** (config switch). Laya stays as offline fallback and arena contender.
- The gate is re-run in CI on every model change. The UI shows an **arena panel**: same decision, Laya 40 ms vs Qwen-27B ~1 s, agreement ✓/✗.

### 5.6 Fine-tuning plan (fast path first)
1. **Day 1:** build `ml/datagen`. The seeded scenario generator emits `(state digest, question, gold label)` for every typed question. Gold comes from the generator's ground truth. Add variants: paraphrased commit messages (in many styles), noisy log formats, near-duplicate names, missing evidence, injection strings.
2. **Teacher labels (optional):** for free-text paraphrases, use **Qwen via Groq** to propose labels, accepted only when they agree with the generator ground truth/rules. Prefer the open-weight Qwen as teacher. Check provider terms before training on any API output (Gemini's terms restrict that kind of use, so we don't use it as a teacher).
3. **Hour-scale:** `agent.fit` + `agent.calibrate` on CPU with a few hundred rows per question → arena run.
4. **If the gate isn't met:** full RLCD fine-tune on Kaggle 2×T4 (~30k questions, ~4–5 h). Data is **100% synthetic**, so cloud training leaks nothing. Re-run the arena.
5. **Still not met:** flip to Groq-primary (§5.5). Keep iterating Laya in the background.
6. **Learning loop (R14):** operator corrections append labelled rows → `fit` heads retrain in seconds → the next incident shows "decision changed because of correction COR-007".

### 5.7 The agent loop (R15), decision-model driven
- Typed, allowlisted tools: `query_metrics`, `query_logs`, `get_trace`, `list_changes`, `propose_attribution`, `propose_plan`, `open_revert_pr`, `ask_operator`, `abstain`. Write tools support `dry_run` + `idempotency_key`. No shell, no raw cluster writes.
- **Policy step = a typed decision.** "Which tool next?" is a `choice` over the allowlist given the stage state. "Is evidence sufficient?" is a `noul`. "Does the critic accept this attribution?" is a `noul` with the ruled-out alternatives as state. Tool **arguments are filled deterministically** from incident context, so a model can't fabricate arguments. With the LLM adapter, the same step returns one schema-locked `Action` JSON instead.
- Roles: triage → attributor → planner → **verifier-as-critic** (must find a ruled-out alternative or it sends the incident back).
- Every step is a trajectory event: `input_digest(sha256), reasoning_summary (template of question + top-k probabilities), tool, args, result_ref, guardrail_verdicts, duration_ms, tokens (LLM) / forward passes (Laya), adapter used`.
- The agent never writes incident state. Results become domain commands → State machine. **Autonomy L0–L3** + **kill switch** (checked before every step). Approval timeout → escalate, never auto-approve.

### 5.8 Guardrails as code (outside every model)
| Layer | Implementation |
|---|---|
| Input | Untrusted text wrapped as data fields (`<untrusted id=LOG-123>`). Regex + Laya injection gate. Flagged → `injection_suspected` evidence (scenario Q). Laya can't "follow" instructions because it doesn't generate. That's a structural advantage, but the gate still runs. |
| Tool | Allowlist, schema-validated args, least privilege, dry-run, idempotency key. |
| Output | Schema parse. Choice must be a declared option. **Every cited evidence ID must exist** in the store. No model-stated probability is accepted from LLMs (no such field). Laya probabilities are shown only after calibration is measured. |
| Policy | Safety chain decides. No model output can raise autonomy. |
| Budget | Max steps / tool calls / tokens / wall-clock per incident. Max executed actions per hour. **Loop detection** = repeated (tool, args) or plan hash → stop + escalate with trajectory (scenario R). |

### 5.9 Offline & privacy guarantees
| Mode | What runs | Cloud egress |
|---|---|---|
| **Offline (default)** | rules + Laya (worker and/or browser) + templated narrative | **0 bytes**, proven by an egress-blocked test run and a Wi-Fi-off demo |
| Offline-LLM | + local Qwen GGUF via llama.cpp | 0 bytes |
| Cloud-assist (only if the gate selects it, or for dev) | + Groq Qwen / Gemini | Redacted evidence digests only. UI badge turns amber: **"Cloud reasoning: Groq · N bytes sent · PII redacted: M"** |

- The cloud adapter refuses to start unless the redactor is active. If the network drops, the breaker opens → Laya/rules, labelled "degraded: offline reasoning".
- Every JS/CSS/font/model file is vendored and self-hosted. A CSP blocks external origins (the cloud adapters run server-side only).

### 5.10 Initial testing phase with Groq + Gemini keys
- Keys live in `.env` only (`GROQ_API_KEY`, `GEMINI_API_KEY`). Commit `.env.example` with placeholders (spec requirement). Add a pre-commit secret scan.
- Use them to: (1) build and debug the agent loop and schemas quickly before Laya is tuned; (2) establish the **LLM baseline numbers** for the gate; (3) generate teacher labels (Groq/Qwen only).
- **Only synthetic fixtures go to these APIs.** Free tiers may retain or log prompts (check each provider's current terms), and real data never exists in this project anyway.
- Pin model IDs in `config/reasoning.yaml`. Groq's Qwen is a preview model, so keep `openai/gpt-oss-20b` (strict json_schema) as a second option. Watch rate limits; the retry budget + breaker handle 429s.

---

## 6. Accuracy engine (what makes attribution trustworthy)

### 6.1 Honest SLI (R1/R8)
- Exclusions as composable Specifications. Each reports `removed_count` and the SLI **recomputed without it** (leave-one-out table).
- SLI computed from **both paths** (request rows *and* metric series). A disagreement raises a gap.
- 4-tier MWMBR table with thresholds shown, single-window rate beside it. A config edit 99.9→99% recomputes from stored data instantly.
- R8: counter resets (`d<0 → d=v`), scrape gap → **no-data alert**, latency SLI, **per-merchant SLI** (M-1007), low-traffic guard, **Occurrences vs Timeslices**, OpenSLO + Prometheus-rule export.

### 6.2 Attribution by mechanism, not recency (R2/R10)
Score candidates on: (1) **mechanism fit** (field semantics → observed signal at reporter vs source); (2) **spatial voting** à la Gandalf (anomaly on touched entities, absent on controls: canary vs stable, payments-api vs other callers); (3) **temporal fit against sync time**, with delayed effect (J) = when demand crossed the limit; (4) **counterfactual check**; (5) **source coverage** listing every source searched (Git, GitOps, K8s audit, flags). Separate author / merger / bot / service account. Tie emergency status to a change-record ID.

### 6.3 Counterfactual verifier (signature feature)
Little's law per caller pod, `L = λ_pod × W`, compared with the old/new **maxConnections and http1MaxPendingRequests**:
- "Old limits → predicted overflow ≈ 0 (**sufficient**). New limits → predicted rejected fraction ≈ observed (**explains magnitude**)."
- If `maxConnections` alone can't explain it at fixture traffic, the verifier says so and drives attribution to the **second field in the same commit** (erratum 3).
- The same math gives a **digital-twin dry run** per ladder action: revert → ~0.07%; restart payments-api → 14.2% (no change); scale 6→12 → reduction (per-pod breaker, E7).
- Metastable check (M): after the revert, if `retry_rate × rps > capacity` → **cause removed, symptom persists** → held load-shedding step, no loop.

### 6.4 Calibrated abstention (R14, scenario P)
- Evidence-completeness gate → abstain with the **missing list**.
- Laya's **conformal prediction sets + review line** (calibrated on our validation seeds, α = 0.10) → `route: review` = NEEDS_REVIEW with one specific question for the operator.
- Report **attribution precision, correct-abstention rate, evidence-path validity**, **reliability diagram**, **coverage-vs-risk**, all labelled *measured*, with seed + commit.

---

## 7. Stand-out features (ranked by judge impact ÷ effort)

| # | Feature | Impact | Effort | Strengthens |
|---|---|---|---|---|
| 1 | **Counterfactual verifier + digital-twin dry run** | ★★★★★ | S–M | R2, R4, R12, innovation |
| 2 | **Naive dashboard vs honest SLI split-screen** + leave-one-out exclusions + errata toggle | ★★★★★ | S | R1, R8 |
| 3 | **Model arena panel:** Laya vs Qwen (Groq) vs Gemini on the live decision, with latency, agreement and calibration. Shows we measured instead of assuming | ★★★★★ | M | AI integration, R14, honesty |
| 4 | **Laya in the judge's browser tab with Wi-Fi off:** decisions in ~150 ms, 0 bytes egress, server re-validates | ★★★★★ | M | Privacy, innovation |
| 5 | **Judge-picks-the-fault** (A–R + seed) → live chain → **scrubbable trajectory replay** | ★★★★★ | M | R6, R15 |
| 6 | **Hypothesis board:** candidates supported / refuted / untested, evidence links open real PromQL/LogQL/TraceQL | ★★★★☆ | S | R2, R9, R10 |
| 7 | **Genuine refusals:** named guard, author + change age, controller + flap prediction (Argo 30 s vs Flux 10 min) | ★★★★☆ | S | R4, R5, R11 |
| 8 | **Chaos on stage:** kill api1 / worker / LLM-or-Laya adapter → reroute, resume, degrade with labels; replayed action applied once | ★★★★☆ | M | R6, R13, R17 |
| 9 | **"Can't hallucinate" injection demo:** malicious commit message → Laya flags it, no generation means nothing to hijack, real attribution still made | ★★★★☆ | S | R16, scenario Q |
| 10 | **FinTech lens:** ৳-at-risk/min, per-merchant SLOs, **ledger integrity check before closure**, Stripe-style idempotency on the retry rung | ★★★★☆ | S | R3, domain |
| 11 | **Live learning:** operator correction → `fit` head retrains in seconds → next decision changes | ★★★★☆ | S | R14 |
| 12 | **Hash-chained audit log** (`just verify-audit`) | ★★★☆☆ | S | R5 |
| 13 | **Bangla 2 a.m. narration** (templated) + post-incident review + **Bangladesh Bank CSF 72 h report draft** | ★★★☆☆ | S | R14, local relevance |
| 14 | **MCP server** exposing the same guarded tools | ★★☆☆☆ | S | Innovation |

**Skip:** causal-discovery algorithms (PC/RCD/CIRCA), OPA/Rego, Temporal/DBOS, React build, Redis, SBOM.

---

## 8. Prior art to borrow ideas from (not depend on)

| Project | Steal |
|---|---|
| [HolmesGPT](https://github.com/HolmesGPT/holmesgpt) (Apache-2.0, CNCF) | Declarative read-only toolsets; runbooks as skills; recorded-fixture eval harness |
| [k8sgpt](https://github.com/k8sgpt-ai/k8sgpt) | Analyzers first, model explains; anonymize before the model |
| [Keep](https://github.com/keephq/keep) | Fingerprint dedup + topology/time-window correlation → **scenario O** |
| [Coroot](https://github.com/coroot/coroot) | Start RCA only from an SLO burn; checks report OK/WARN/CRIT with evidence |
| [OpenSRE](https://github.com/Tracer-Cloud/opensre) | `investigate -i alert.json`; synthetic incident envs |
| Datadog Bits / Resolve / Cleric | Parallel hypotheses ruled in/out |
| Shoreline op-packs | Fixed action catalogue, never free-form shell |
| Papers: [OpenRCA](https://proceedings.iclr.cc/paper_files/paper/2025/file/d29b8d53678015079e1d245c023e49d2-Paper-Conference.pdf), [ITBench](https://arxiv.org/pdf/2502.05352), [Gandalf](https://www.usenix.org/system/files/nsdi20-paper-li.pdf), [BARO](https://arxiv.org/pdf/2405.09330), [Conformal Abstention](https://arxiv.org/pdf/2405.01563), [System-1 models survey](https://arxiv.org/pdf/2610.33775), [DICE: attacks on System-1 interfaces](https://arxiv.org/pdf/2610.14404), Metastable Failures (OSDI'22) | Benchmarks for the pitch ("frontier LLMs < 50% on RCA"); canary-vs-control voting; conformal abstention; known attack surface of decision models (read DICE before finalising the injection gate) |

---

## 9. The 3-minute demo script

| Time | Beat |
|---|---|
| 0:00–0:20 | Hook: "02:05. 14.2% errors. Pods green. The engineer restarted the wrong service for 22 minutes. Watch ours, with Wi-Fi off." Badge: **Offline · Laya in-browser · 0 bytes**. |
| 0:20–0:50 | **Judge picks a scenario + seed.** Naive "payments-api 14.2% → restart?" vs honest SLI with leave-one-out exclusions and the 4-tier burn table. Scenario B: canary excluded, no page. |
| 0:50–1:30 | Attribution card: `DestinationRule/ledger-service` · `maxConnections 200→20` **+ `http1MaxPendingRequests`** · commit `a41f9c2` · `UO` + rq_pending_overflow. Evidence opens real queries. Counterfactual: "at 200 → 0% overflow". Laya decisions with prediction sets. Dry run: "restart payments-api → no effect". **Arena panel:** Laya 40 ms ≡ Qwen-27B 1.1 s, same answer. |
| 1:30–2:05 | Refusals: rollback **held** by `HumanRecency` (farhana.akter, 4 min ago, "hotfix" → intent `unclear` → review). Scenario G: `SelfHealOwnership`, Argo would flap. Switch the remediation adapter to Git-PR **live by config** → revert PR → approve → sync → **cause removed ✓ symptom resolved ✓ ledger balanced ✓** → human closes, budget recorded. |
| 2:05–2:40 | Chaos: kill `api1` → UI streams on. Same action replayed → applied once. Kill the reasoning adapter → breaker → rules, labelled. Scenario Q: injected commit flagged, ignored. |
| 2:40–3:00 | Trajectory replay + calibration panel + operator correction changing the next decision. Close: "Bounded, offline, measured. The sardar runs the garden, the owner decides." |

Q&A prep: errata (§2), why two windows, why scaling 6→12 *should* help, **why a decision model** (no generation = no hallucinated cause, ~100× faster, calibrated, runs in a browser), **one observed limitation** (e.g., negated commit messages misread → review route; or 4-bit browser build shifts guard probabilities → guards stay server-side), measured latency with method.

---

## 10. Build plan for 4 people + coding agents

Golden rule: one vertical slice first (scenario A end-to-end in fixture mode with the **rules + Groq** adapters), then add Laya, then widen.

| Phase | Deliverable | Owner focus |
|---|---|---|
| P0 | Repo skeleton, core + ports, import-linter + allowlist test, CI, config, fixture loader/**generator**, Postgres event store + outbox, `.env.example` | **A: platform/arch** |
| P1 | SLO engine (both paths, exclusions, MWMBR, timeslices, per-merchant, resets/gaps) + Hypothesis | **B: SLO/data** |
| P1 | Lifecycle, Saga, safety chain, idempotency, distinct 409s | **A** |
| P1 | Reasoning port + rules / **Groq / Gemini** adapters + agent loop + guardrails + trajectories (fast start with API keys) | **C: AI** |
| P1 | htmx UI: incidents, SSE, roles, approve/edit/reject, kill switch, autonomy selector | **D: UI/demo** |
| P2 | `ml/datagen` → **Laya fit/calibrate** → server adapter → **arena + gate report** | **C** |
| P2 | Attribution scoring, counterfactual, hypothesis board, blast radius, ladder + dry run | **B** |
| P2 | **Laya browser adapter** (onnxruntime-web worker, self-hosted weights, COOP/COEP, WebGPU→WASM fallback, agreement test) | **D** |
| P2 | Live profile: otelcol, Prom/Loki/Tempo, Envoy, Forgejo + self-heal, Git-PR adapter, HAProxy ×2, Alertmanager | **A** |
| P3 | Scenarios I–R, full fine-tune if needed (Kaggle), learning loop, R13 self-telemetry, R7 pipeline faults; **gate decision → ADR-0006** | **all** |
| P4 | Chaos tests, Schemathesis, ADRs, C4, EVIDENCE.md + EVAL_REPORT.md, README, demo rehearsal ×3, `freeze` tag | **all** |

**ADRs:** (1) Hexagonal + stdlib-only core. (2) **Remediation through Git, never out-of-band (avoid fighting GitOps).** (3) **Guardrails enforced outside the model.** (4) Postgres event store + outbox over a workflow engine. (5) **Offline-first reasoning: Laya decision model + rules floor.** (6) **Model gate: Laya vs LLM results and the chosen primary.**

---

## 11. Performance targets (measure, then publish with method)

| Metric | Target | How measured |
|---|---|---|
| Fixture replay → SLI + burn (30k rows) | < 50 ms | pytest-benchmark p50/p95 |
| Full deterministic chain A (rules only) | < 300 ms | same |
| Laya server, 4–10 questions batched, CPU | < 500 ms p50 (target ~200 ms with the batched digest) | ONNXAgent, 20 runs, i5-1145G7 |
| Laya browser, 1 question | < 400 ms WASM / < 200 ms WebGPU | `performance.now()` around `session.run`, 20 runs, Chrome, Iris Xe |
| Groq Qwen decision | record p50/p95 | same harness, labelled "cloud" |
| API p95 via HAProxy | < 50 ms @ 20 concurrency, 60 s | `oha`, method stated |
| Failover after killing api1 | < 2 health-check intervals | HAProxy log + SSE reconnect timestamp |

Label every result **implemented / simulated / measured / proposed**, with commit hash, seed and environment. Author/community numbers quoted here are *reported*, not ours until re-measured.

---

## 12. Risks & mitigations

| Risk | Mitigation |
|---|---|
| Fixtures missing / schema differs | ACL fixture adapter; generator; contract tests. |
| **Laya underperforms after fine-tuning** | The gate switches to **Groq Qwen** by config. Laya stays as the offline fallback. The decision is documented with numbers (that honesty scores well). |
| Judges see a classifier as "not agentic" | Real tool-using loop with critic and trajectories. Laya is the step policy; the LLM adapter can drive the same loop live. |
| Groq preview model changes / rate limits | Pinned IDs, `gpt-oss-20b` alternate, breaker + retry budget, Laya fallback. |
| Cloud mode undermines the privacy story | Offline is the default and demoed. Cloud mode is redacted, amber-badged, byte-counted, synthetic data only. |
| Browser model too heavy / WebGPU broken on Iris Xe | int4 (~290 MB) or WASM fallback; worker adapter is primary for background work; measure day one. |
| Quantization degrades guard decisions | Weight-only quant + agreement CI test; guard questions server-side/fp16. |
| Laya input limits (512 tokens, negation, yes/no labels) | Evidence digests, positive phrasing, semantic option labels (§5.3). |
| Scope explosion (R1–R17) | Vertical slice first; scenario tests as definition of done. |
| Demo-day flakiness | `just demo-reset`; pre-cached browser model; rehearse 3×; backup video. |

---

## 13. Quick reference links

- **Laya:** https://github.com/NandhaKishorM/laya · weights https://huggingface.co/convaiinnovations/laya · Node port https://github.com/receptron/laya
- **Laya in browser:** https://github.com/wexare-ai/browser-laya · https://github.com/realizer-1966/laya-web-ko · https://huggingface.co/nvkudva/laya-web-q8 · https://huggingface.co/archevel/laya-web · benchmarks https://dev.to/finom/can-we-use-a-system-one-model-in-the-browser-228m
- **Jev (closed reference):** https://www.firecrawl.dev/blog/what-is-jev
- **Groq structured outputs:** https://console.groq.com/docs/structured-outputs · **Gemini structured outputs:** https://ai.google.dev/gemini-api/docs/generate-content/structured-output
- llama.cpp server (offline LLM option): https://github.com/ggml-org/llama.cpp/blob/master/tools/server/README.md
- import-linter: https://github.com/seddonym/import-linter · Hypothesis: https://github.com/HypothesisWorks/hypothesis · Schemathesis: https://github.com/schemathesis/schemathesis · Toxiproxy: https://github.com/Shopify/toxiproxy
- htmx: https://github.com/bigskysoftware/htmx · uPlot: https://github.com/leeoniya/uPlot · Cytoscape.js: https://github.com/cytoscape/cytoscape.js
- OTel Collector contrib: https://github.com/open-telemetry/opentelemetry-collector-contrib · Prometheus OTLP: https://grafana.com/blog/prometheus-3-0-and-opentelemetry-a-practical-guide-to-storing-and-querying-otel-data/ · Tempo 3: https://grafana.com/blog/tempo-3-0-release-all-the-latest-features/ · VM exemplar gap: https://github.com/VictoriaMetrics/VictoriaMetrics/issues/1169
- Sloth: https://github.com/slok/sloth · OpenSLO: https://github.com/OpenSLO/OpenSLO · SRE Workbook: https://sre.google/workbook/alerting-on-slos/
- Forgejo: https://forgejo.org · HAProxy: https://www.haproxy.org · MADR: https://github.com/adr/madr · Stripe-style idempotency: https://brandur.org/idempotency-keys

> Figures come from Dec-2026 web research (official READMEs, community benchmarks, provider docs). Model accuracy and latency numbers are **author- or community-reported** until our own arena re-measures them on our hardware.
