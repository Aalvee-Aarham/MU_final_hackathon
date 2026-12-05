# CHA-BAGAN OPS AI

**An evidence-first AI incident commander for a payments platform. The AI investigates, code enforces the rules, and humans make every decision that matters.**

When the fictional Kolapata Pay platform starts burning its error budget, CHA-BAGAN measures the real user impact,
collects metrics, logs, traces and change records, and asks a real LLM to name the change that caused it, with
citations. It then proposes the least invasive safe fix, waits for the right human to approve the exact plan, applies
it, and **proves** the recovery before a human may close the incident.

![Incident view: confirmed cause with evidence, ranked candidates and ruled-out alternatives](artifacts/evidence/ui-walkthrough/advanced-I/03-attributed.jpg)

<sub>Scenario I, recorded from the real UI: a real LLM traced 503s on `payments-api` to a one-line `DestinationRule`
change (`http1MaxPendingRequests 1024 → 10`), cited 10 evidence records, and ruled out a deploy and a feature flag.</sub>

---

## Why it stands out

| | |
|---|---|
| **Real AI, honestly bounded** | Every attribution is a real LLM call (Groq Qwen3 → Groq GPT-OSS-120B → Gemini, rotating key pools). The model only *proposes*. Its output is schema-locked, and every claim must cite evidence IDs that exist. If the model is unavailable, a deterministic rules adapter takes over and the UI labels the result "not an AI result". |
| **Five layers of defence in code, not in a prompt** | Untrusted input → validated output → 9-guard policy chain → re-check right before the effect → independent verification. Scenario R's fault drill feeds 9 malicious or broken model outputs: **9/9 refused, 0 actions executed**. |
| **Verification is real** | "Request returned 200" never counts as success. Cause removed, symptom resolved and hold period are checked separately. Scenario M (cause reverted but symptom persists) is caught and escalated, not closed. |
| **Production-shaped platform** | Event-sourced store + transactional outbox on PostgreSQL, a separate worker, two independent APIs behind an active health-checking load balancer, idempotent commands. Kill an API or the worker mid-action and the effect still happens exactly once (9 chaos drills pass). |
| **Real telemetry stack** | The organizer's data is replayed through a real OpenTelemetry Collector into Prometheus, Loki and Tempo, and read back through typed live adapters. The platform observes itself too: it has its own SLO, alerts and a dead-man switch. |
| **Every scenario, end to end** | All 17 requirements (R1–R17), scenarios A–R and the 10 published variants. Each scenario was driven through the real UI in headless Chrome, with screenshots as evidence. |
| **Measured, not claimed** | 658 backend tests pass. 150+ evidence manifests record the command, commit and outcome. We also ran a public benchmark (Cloud-OpsBench) and published a negative result. |

## How it works

```mermaid
flowchart LR
    A[Alert / Run] --> O[Observe<br/>SLO + burn-rate math]
    O --> C[Correlate<br/>metrics · logs · spans · changes]
    C --> AT[Attribute<br/>real LLM, schema-locked]
    AT -->|propose only| H1{{Human confirms<br/>or corrects cause}}
    H1 --> P[Plan<br/>least-invasive rung + 9 guards]
    P --> H2{{Right role approves<br/>exact plan digest}}
    H2 --> X[Execute<br/>worker re-checks every guard]
    X --> V[Verify<br/>cause removed · symptom gone · hold]
    V -->|failed, bounded| P
    V --> H3{{Human closes}}
```

Every arrow is a command against an append-only event log. Approvals bind to the SHA digest of the exact plan, so a
plan edited after approval needs approval again. Remediations run on a labelled simulated plant or through a Git PR
saga (local bare repo, or GitHub + Argo CD). Nothing writes to a real cluster.

**Architecture** (details: [C4 context](docs/c4/context.md), [C4 container](docs/c4/container.md)):

```mermaid
flowchart TB
    UI[React operator UI] --> LB[Traefik LB<br/>active health checks, rate limits]
    MCP[Claude / MCP clients] --> LB
    LB --> API1[api-1 FastAPI]
    LB --> API2[api-2 FastAPI]
    API1 & API2 --> PG[(PostgreSQL<br/>event store + outbox)]
    W[Worker<br/>pipeline · saga · verification] --> PG
    W --> LLM[LLM chain<br/>Groq → Gemini → rules]
    W --> TEL[Prometheus · Loki · Tempo]
    COL[OTel Collector] --> TEL
    API1 & API2 & W -. own spans/metrics .-> COL
```

The core is pure, framework-free Python (hexagonal: domain → application → typed ports → adapters). All SLO math,
lifecycle, policy, authorization, idempotency, budgets and kill-switch decisions are code. Architecture tests enforce
the layer boundaries.

## Requirement coverage

| Req | What | Status | Proof |
|---|---|---|---|
| R1 | SLO / error-budget math with exclusions, two-window burn | VERIFIED | `tests/unit/test_slo.py` |
| R2 | Change attribution with cited evidence | VERIFIED | `tests/acceptance/test_attribution.py`, re-seeded fixtures with renamed IDs |
| R3 | Blast radius, severity, retry amplification | VERIFIED | `tests/unit/test_blast_severity.py` |
| R4 | Remediation ladder + guards | VERIFIED | `test_plan_ladder.py`, `test_guards.py` |
| R5 | Lifecycle commands, event sourcing, replay | VERIFIED | `test_commands.py`, `tests/replay/`, restart persistence 7/7 |
| R6 | Worker execution, human closure | VERIFIED | `tests/integration/test_worker.py` |
| R7 | Real Collector + Prometheus/Loki/Tempo | VERIFIED | `tests/contract/` live 6/6 |
| R8 | 72 h counter evaluator | VERIFIED | `test_counters.py` (+ `promtool` rule check) |
| R9 | Typed fixture/live adapters, degradation | VERIFIED | `test_live_adapters.py`, `test_live_degradation.py` |
| R10 | Multi-source, mechanism-ranked candidates | VERIFIED | `test_mechanisms_fixtures.py` (I, J, K, L, P, variants) |
| R11 | GitOps remediation saga, approval | VERIFIED (local git; GitHub/Argo CD against fakes) | `tests/integration/test_saga.py` |
| R12 | Verification (cause / symptom / hold) | VERIFIED (simulated plant, labelled) | `test_verification.py` |
| R13 | Self-observability, alerts, dead-man | VERIFIED | `test_alerts.py`, chaos `collector_outage` |
| R14 | Calibration and correction reuse | VERIFIED | `test_correction_reuse.py` |
| R15 | Bounded agent loop, budgets, takeover | VERIFIED | `test_agent_loop.py`, chaos agent drills |
| R16 | Runtime model guardrails | VERIFIED | `test_guardrails.py`, `test_scenario_r_faults.py`, [ADR 005](docs/adr/005-runtime-model-guardrails.md) |
| R17 | HA: two APIs, active LB, worker recovery | VERIFIED | `CHAOS_STACK=1 tests/chaos` 9/9; LB removes a killed API in 1.4 s |

Per-scenario status (A–R + variants), commits and evidence paths: [`PROGRESS.md`](PROGRESS.md). Requirement specs:
[`docs/requirements/`](docs/requirements/). Traceability: [`docs/08-TRACEABILITY.md`](docs/08-TRACEABILITY.md).

## Quick start

Prerequisites: Git Bash (Windows) or bash (Linux), [`uv`](https://docs.astral.sh/uv/), Node 20+, PostgreSQL 17/18
server binaries on `PATH` (`initdb`, `pg_ctl`, `psql`), and the telemetry/LB binaries in `tools/bin/` (versions and
checksums in [`infra/BINARIES.md`](infra/BINARIES.md)). No Docker and no admin rights needed.

```bash
cp .env.example .env            # add LLM key pools: GROQ_API_KEYS / GEMINI_API_KEYS (comma-separated)
(cd backend && uv sync) && npm --prefix frontend install
LOAD_DATASET=I bash scripts/demo-up.sh     # PostgreSQL + Collector/Prometheus/Loki/Tempo + api-1/api-2 + worker + Traefik + UI
```

- UI: http://localhost:5173 · API (through the LB): http://127.0.0.1:8080
- Stop: `bash scripts/demo-down.sh` (data stays in `runtime/`)
- Fresh demo database: `bash scripts/pg-local.sh reset`
- After an upgrade: `(cd backend && uv run python -m ops.entrypoints.cli rebuild --write --verify)`
- Ports can be moved: `API1_PORT`, `API2_PORT`, `LB_PORT`, `UI_PORT`, `PGPORT`.

Organizer fixtures live unmodified in `reference/official/` (source:
[LotifurShabbir/pset_final](https://github.com/LotifurShabbir/pset_final) @ `c8f9c46`).

## Demo in 3 minutes

The full click path is in [`docs/DEMO-SCRIPT.md`](docs/DEMO-SCRIPT.md). Short version:

1. **Command center** → pick scenario **I** → **Run**. Within seconds the AI attributes the incident (the AI trajectory tab shows every step).
2. As **SRE**: **Confirm** the cause → **Propose plan**. The ladder picks the least invasive valid rung and shows all guards.
3. Switch the role to **Platform engineer** → approve the exact plan digest → **Execute**.
4. Watch verification refuse a fake recovery (Git still holds the bad config) → propose the revert PR → verified.
5. As **SRE**: close with a rationale. **Review (PIR)** shows the generated blameless postmortem.

Demo roles (header selector): **SRE**, **Platform engineer**, **Service owner**, **Manager**. The API enforces the
role-capability matrix. The UI only hides what a role cannot do. Bangla UI is one click away.

**Scenarios E and H** have no config/deploy cause, so the analyzer declines on purpose rather than inventing one. An
SRE uses **Correct the cause** on the Next step card. E then gets a one-replica quarantine, and H escalates with the
full evidence bundle.

## Operator features and integrations

Each sits behind an existing port and keeps the same rule: the agent proposes, humans approve, code enforces. Items
marked **demo** are labelled as such in the API and UI.

| Feature | How | Notes |
|---|---|---|
| **Ops chat** | **Chat** page | Ask questions about incidents. Answers are grounded in the event log and evidence. |
| **Scenario builder** | **Scenarios** page | Author a custom fixture (Part I or Part II format), validate with a dry run, save as `custom/<slug>`. Organizer fixtures stay byte-identical. |
| **CHA as an MCP server** | `.mcp.json` registers `cha-bagan` for Claude Code. Others: `uv run --directory backend python -m ops.entrypoints.mcp_server` | 9 read/investigate tools (`list_incidents`, `get_trajectory`, `start_investigation`, ...). Approve, execute, close and the kill switch are deliberately **not** exposed. |
| **MCP client** for the agent | `config/adapters.yaml` `mcp.servers` + allowlist `mcp:<server>:<tool>` in `policy.yaml` | Output reaches the model only inside `<untrusted>` blocks and is never citable evidence. Destructive tools are refused. |
| **Alertmanager webhook** | `POST /integrations/alertmanager` (Bearer `ALERT_WEBHOOK_TOKEN`); `bash scripts/demo-alert.sh` | Deduplicated across both APIs. **Demo routing:** alert labels map to a recorded replay. |
| **Slack approvals** | **Chat (demo Slack)** page; `POST /integrations/slack/interactions` | Slack v0 signature check. Every click is the normal `approve` command. **Demo** channel. |
| **GitHub PRs + Argo CD** | `gitops.provider: github` + `GITHUB_TOKEN`, `gitops.argocd.url` + `ARGOCD_TOKEN` | Merge pinned to the reviewed head, never forced. "Synced" only when Argo CD reports the merge SHA. |
| **Shadow mode** | **Shadow** toggle in the status strip | Every effect is refused. `GET /shadow/report` scores the agent against human verdicts. |
| **Postmortem draft** | Incident → **Review (PIR)** tab | Blameless Markdown built from the event log only. Unknowns stay `[TBD]`. E-mail addresses are redacted. |
| **Second-fault check** | `GET /incidents/{id}/coverage` | Flags failures the confirmed cause cannot explain. On all 27 datasets: 18 explained, 9 unknown, 0 false alarms. |
| **OIDC login** | `AUTH_MODE=oidc` + `OIDC_ISSUER/AUDIENCE/JWKS_URL`; groups → roles in `config/auth.yaml` | RS256/ES256 signature, issuer, audience and expiry checked. A token can never grant the agent or system role. |
| **Overload protection** | `infra/lb/dynamic.yml`, `API_MAX_IN_FLIGHT`, `PG_POOL_MAX` | 600-request flood: 350 served, 250 fast 429s, normal traffic unaffected. |
| **Topology from traces** | `uv run python -m ops.entrypoints.cli topology advanced/I` | Diffs the observed call graph against `config/topology.yaml` and proposes YAML. Never edits the file. |

## Configuration

| Where | What |
|---|---|
| `.env` (from `.env.example`, gitignored) | `DATABASE_URL`, `OTEL_EXPORTER_OTLP_ENDPOINT`, LLM chain (`LLM_*`, `LLM_FALLBACK_*`, `LLM_FALLBACK2_*`) and key pools; `ALERT_WEBHOOK_TOKEN`, `SLACK_SIGNING_SECRET` (unset = disabled) |
| `config/slo.yaml` | SLO objectives, windows, burn-rate tiers, exclusion rules |
| `config/policy.yaml` | remediation ladder, mechanism → valid rungs, guards, autonomy, approver roles, agent budget, tool allowlist |
| `config/topology.yaml` | services, routes, ownership, controllers |
| `config/adapters.yaml` | telemetry source (`fixture` / live), endpoints, MCP servers, GitOps provider |
| `config/alerts.yaml`, `config/chat.yaml`, `config/auth.yaml` | alert routing (demo), Slack user mapping, OIDC group → role |

**AI provider:** any OpenAI-compatible endpoint. Keys stay server-side and never reach the UI, logs or git.
`uv run python -m ops.entrypoints.cli llm-smoke --adapter llm` makes one real call and writes an evidence manifest.
`LLM_HEDGE=2` sends each agent step to two Groq keys at once and keeps the first good answer. Measured end to end
over 4 incidents per setting: mean time to a proposed cause 8.9 s → 7.8 s, for 2× the tokens
(`artifacts/evidence/llm-hedge-e2e-20261205T021422Z/`, `scripts/llm_hedge_bench.py`).
`config/policy.yaml` allows 3 executed actions per hour on purpose. For rehearsals, point `CHABAGAN_CONFIG` at a copy
with a higher `max_actions_per_hour`.

## Testing and evidence

```bash
cd backend
uv run ruff check .
DATABASE_URL=postgresql://ops:ops@127.0.0.1:55432/ops_test uv run pytest -q   # unit · integration · acceptance · replay · contract · architecture
CHAOS_STACK=1 uv run pytest tests/chaos -q                                     # needs demo-up: kill api-2, worker crash, DB down, Collector outage ...
uv run python -m ops.entrypoints.cli fault-drill                               # scenario R: 9/9 refused, 0 actions
uv run python -m ops.entrypoints.cli llm-smoke --adapter llm                   # one real provider call
cd .. && uv run --project backend python scripts/smoke_latency.py                # live smoke (17 checks) + p50/p95/p99 via the LB
cd frontend && npx tsc --noEmit && npm run build
NODE_PATH=<dir with playwright-core@1.49.1> node tools/ui-walkthrough/walkthrough.cjs   # every scenario through the UI, headless Chrome
```

Last full run (2026-12-05): **658 passed, 2 skipped**, ruff clean, frontend type-check and build clean. Tests write
evidence manifests (command, commit, outcome) to `artifacts/evidence/`. Set `EVIDENCE_DIR=<scratch dir>` to keep
local runs out of it.

**Live smoke + latency** (`scripts/smoke_latency.py`, 2026-12-05, dev laptop, through the LB with both APIs up):
17/17 smoke checks pass. These include LB spreading load over api-1 and api-2, the role check, and a real run that
opens an incident in 0.6 s, after which three real LLM agent steps (triage → attributor → verifier, 1.3–2.3 s each,
no fallback) propose the cause in **6.8 s**. 200 requests per endpoint, paced at 40 req/s under the LB limit,
0 errors:

| Endpoint | p50 | p95 | p99 | max |
|---|---|---|---|---|
| `/healthz` | 13.5 | 27.7 | 36.2 | 37.7 |
| `/readyz` | 16.8 | 28.2 | 28.7 | 46.0 |
| `/platform/status` | 36.7 | 56.9 | 88.3 | 92.3 |
| `/incidents?limit=50` | 32.7 | 45.7 | 75.6 | 102.0 |
| `/incidents/{id}` (full event-sourced fold) | 20.8 | 32.2 | 42.3 | 44.4 |
| `/slo` | 15.8 | 28.1 | 32.1 | 57.3 |
| `/datasets` | 35.1 | 49.3 | 87.1 | 88.2 |
| `/runs?limit=30` | 31.3 | 46.4 | 63.5 | 85.3 |
| **All (1,600 requests)** | **25.1** | **45.5** | **67.4** | **102.0** |

<sub>Milliseconds. Client, LB, APIs, PostgreSQL and the telemetry stack share one laptop. One new TCP connection per
request. Evidence: `artifacts/evidence/smoke-latency-20261205T005929Z/manifest.json`.</sub>

**Performance tuning (dev laptop).** Pooled PostgreSQL per process: `/readyz` 41 → 3 ms, 59 → 187 req/s per API.
Config reads are cached by mtime (`/datasets` 440 → 5 ms). Kill switch, shadow flag, approvals and anything a guard
decides from are never cached.

## Public benchmark: Cloud-OpsBench

We tested our design ideas on public data: [Cloud-OpsBench](https://github.com/LLM4Ops/Cloud-OpsBench) (LLM4Ops,
arXiv 2603.00468, MIT), 754 recorded Kubernetes failures in Online Boutique and Train-Ticket. We kept the
benchmark's own agent, prompt and scorer unchanged and varied one thing at a time.

**Harness check** (`gemini-2.5-flash`, 1 case per category): Online Boutique JRA **0.63** vs the published **0.65**
(n=8, within one case). Our harness does not inflate scores.

**Evidence gate** (Submit rejected unless the suspect was found and inspected by a tool; `gemini-3.1-flash-lite`,
36 paired cases):

| | Baseline | + Evidence gate |
|---|---|---|
| Right component (CA) | 0.64 | 0.67 |
| Right fault type (FA) | 0.53 | 0.53 |
| **Both right (JRA)** | **0.50** | **0.47** |
| Checked key evidence (ECR) | 0.50 | 0.56 |

**Result: no effect.** The gate never fired, and two runs of the same agent disagree on 3 of 36 cases. We report
this as a negative result. Failure analysis: 13 of 18 misses blamed the wrong component. Small samples, free-tier
keys. Score reports, per-case rows and the run log are in `artifacts/evidence/cloudopsbench-20261205/`.

```bash
git clone https://github.com/LLM4Ops/Cloud-OpsBench runtime/bench/Cloud-OpsBench && git -C runtime/bench/Cloud-OpsBench checkout a38ef396
uv venv runtime/bench/.venv && uv pip install --python runtime/bench/.venv openai pydantic pyyaml
PY=runtime/bench/.venv/Scripts/python            # Linux/macOS: runtime/bench/.venv/bin/python
$PY -I tools/cloudopsbench/test_bench.py         # self-check
$PY -I tools/cloudopsbench/bench.py run --variant baseline --model gemini-3.1-flash-lite --per-cat 5 --take 3 --workers 12
$PY -I tools/cloudopsbench/bench.py run --variant gate     --model gemini-3.1-flash-lite --per-cat 5 --take 3 --workers 12
$PY -I tools/cloudopsbench/bench.py score --model gemini-3.1-flash-lite --per-cat 5 --take 3
```

## Known limitations

- **Remediation target is simulated by design**: a labelled simulated plant, or a local git repository for the PR
  saga. There are no writes to a real cluster. The plant is calibrated from each incident's own data. When nothing
  identifies demand, verification stays *pending* rather than claiming success.
- **Telemetry is the organizer's data replayed into a real local stack.** Error traces are always kept, and about
  10% of the others are tail-sampled, so live spans are a subset of the fixture (asserted in `tests/contract`).
- **Live alert runs are not wired yet.** The alert webhook replays a routed dataset (labelled demo).
- **Integrations were tested against local fakes**, not a real Slack workspace, github.com or Argo CD. OIDC is
  verified with locally generated keys, and the UI still uses the demo role selector.
- **One confirmed cause per incident.** Anything that cause cannot explain is flagged as a possible second fault for
  a human.
- Values that cannot be computed are shown as **unknown, never zero**.
- After a restart, Tempo needs about 2–3 minutes to rejoin its ring. Until then `tests/contract` skips with "tempo not
  ready".

## Repository map

| Path | What |
|---|---|
| `backend/src/ops/domain/` | pure domain: SLO math, attribution, blast radius, guards, lifecycle |
| `backend/src/ops/application/` | use cases: commands, pipeline, agent loop, saga, verification, alerts |
| `backend/src/ops/adapters/` | PostgreSQL store, telemetry (fixture/live), LLM + rules reasoning, GitOps, MCP, OTel |
| `backend/src/ops/entrypoints/` | FastAPI app, worker, CLI, MCP server |
| `frontend/` | React 18 + TanStack Query operator UI |
| `config/`, `infra/`, `scripts/` | policy and SLO config; Collector/Prometheus/Loki/Tempo/Traefik configs; stack scripts |
| `docs/adr/` | five ADRs: hexagonal core, SLO math and errata, event store/outbox, GitOps remediation, model guardrails |
| `docs/c4/`, `docs/00–08`, `docs/requirements/` | C4 diagrams, architecture and contracts, per-requirement specs |
| `plan.md`, `PROGRESS.md` | plan of record (cited by code as `plan.md §n`); requirement and scenario evidence ledger |
| `artifacts/evidence/` | evidence manifests and UI walkthrough screenshots |

## Stack and attribution

- **Backend:** Python ≥ 3.12, FastAPI, pydantic 2, psycopg 3, httpx, PyYAML, OpenTelemetry SDK; pytest, ruff (locked in `backend/uv.lock`).
- **Frontend:** React 18, TanStack Query 5, Vite 5, TypeScript 5.
- **Services:** PostgreSQL 17/18, OpenTelemetry Collector Contrib 0.111.0, Prometheus 2.54.1, Tempo 2.6.0, Loki 3.2.0, Traefik 3.1.6, git ≥ 2.40, all used as released binaries under their own licenses. Nothing is vendored.
- **Problem statement, fixtures and acceptance cases:** organizer repository
  https://github.com/LotifurShabbir/pset_final, commit `c8f9c46805394ed1278f87fee2586e53a6a3b2ad`, copied unmodified
  into `reference/official/`.
- **Cloud-OpsBench** (MIT) is cloned into gitignored `runtime/bench/` for evaluation only. None of its code or data
  is copied into this repository.
- Application code was written by the team with AI coding assistants.
