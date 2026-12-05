# CHA-BAGAN OPS AI

**Evidence-first incident analysis and guarded remediation for a synthetic payments platform.**

![Python](https://img.shields.io/badge/python-%E2%89%A53.12-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-backend-009688?logo=fastapi&logoColor=white)
![React](https://img.shields.io/badge/React_18-Vite_5-61DAFB?logo=react&logoColor=black)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-17%2F18-4169E1?logo=postgresql&logoColor=white)
![OpenTelemetry](https://img.shields.io/badge/OpenTelemetry-Collector-425CC7?logo=opentelemetry&logoColor=white)
![Status](https://img.shields.io/badge/status-hackathon_build-orange)

CHA-BAGAN OPS AI watches the SLOs of *Kolapata Pay*, a fictional payments platform. When reliability degrades, it
computes the error-budget impact, correlates metrics, logs, traces and change events into run-scoped evidence, and asks
a real LLM to attribute a cause. Code validates every model output.

**The agent proposes. A human approves the exact plan. A worker executes it exactly once. Only a human closes.**

> Built for the AI Builders Hackathon 2026 (MU final). The official problem statement and fixtures are authoritative;
> see [source precedence](docs/project/sources.md). All targets are local and synthetic; there are no writes to a real
> cluster and no customer data.

## Getting started

### Prerequisites

- bash (Linux or Git Bash on Windows); no Docker or admin rights required
- [`uv`](https://docs.astral.sh/uv/) and Node.js 20+
- PostgreSQL 17 or 18 server binaries on `PATH` (`initdb`, `pg_ctl`, `psql`)
- Telemetry and LB binaries in `tools/bin/`. On Linux without root, [infra/BINARIES.md](infra/BINARIES.md) shows how to
  unpack PostgreSQL 18 and the five binaries there, then `export PATH=$PWD/tools/bin:$PATH`.
- Organizer fixtures in `reference/official/` (immutable)

### Install and run

```bash
test -e .env || cp .env.example .env          # then add provider keys privately; never commit .env
(cd backend && uv sync --frozen) && npm --prefix frontend ci

LOAD_DATASET=I bash scripts/demo-up.sh        # PostgreSQL + telemetry stack + api-1/api-2 + worker + Traefik + UI
```

| Service | URL |
| --- | --- |
| Operator UI | http://localhost:5173 |
| API (through the load balancer) | http://127.0.0.1:8080 |
| Prometheus / Loki / Tempo | http://127.0.0.1:9090 · :3100 · :3200 |

### Stop, reset and upgrade

```bash
bash scripts/demo-down.sh                     # stop everything; data stays in runtime/
bash scripts/pg-local.sh reset                # fresh demo database (scoped reset)
(cd backend && uv run python -m ops.entrypoints.cli rebuild --write --verify)   # refresh projections after an upgrade
```

Ports can be moved with `API1_PORT`, `API2_PORT`, `LB_PORT`, `UI_PORT` and `PGPORT`. `stack-up.sh` refuses to start if
an API or LB port is held by a process it did not start, so the LB never routes to a stranger. For rehearsals that need
more than 3 actions per hour, point `CHABAGAN_CONFIG` at a scratch copy of `config/` with a higher
`max_actions_per_hour`; never edit the checked-in policy.

See [setup](docs/operations/setup.md) and the [runbook](docs/operations/runbook.md) for details and recovery steps.

## Highlights

- **Honest SLO math.** Error budgets and multi-window burn rates are computed in pure Python. Values that cannot be
  derived from the data are `unknown` (`null`), never zero.
- **Evidence-bound reasoning.** A real model chooses bounded reads and proposes a cause. It must cite evidence the run
  collected, and the system declines rather than guesses when evidence is missing.
- **Five guardrail layers in code**: untrusted-input scanning, schema validation, per-step validation, a nine-guard
  chain, and a re-check at execution time.
- **Durable execution.** An append-only event store, a transactional outbox, idempotency keys and a leased worker
  ensure an interrupted effect is never blindly repeated.
- **High availability by design.** Two independently startable APIs sit behind a Traefik load balancer with active
  `/readyz` checks. All state, approvals and quotas live in shared PostgreSQL, never in process memory.
- **Real telemetry pipeline.** Organizer fixtures are replayed through the OpenTelemetry Collector into Prometheus,
  Loki and Tempo (R7).
- **Explicit fallback.** Without provider access, a rules adapter runs and is labelled non-AI. Model results are never
  fabricated.

## Architecture

The backend is a hexagonal ("ports and adapters") Python core. The domain is framework-free; adapters perform all I/O.
Colours mark the tiers: human decisions, the request path, shared state, the model, telemetry, and the local
remediation targets.

```mermaid
flowchart LR
    op(["Operator<br/>SRE · Platform · Owner · Manager"]):::tHuman

    subgraph client["Client"]
        ui["Operator UI<br/>React 18 + Vite · :5173"]:::tClient
    end

    subgraph edge["Edge"]
        lb["Traefik LB · :8080<br/>active /readyz every 2 s<br/>rate limit + in-flight cap"]:::tEdge
    end

    subgraph app["Application tier"]
        api1["api-1 · :8001<br/>FastAPI"]:::tApp
        api2["api-2 · :8002<br/>FastAPI"]:::tApp
        worker["Worker<br/>leased outbox consumer<br/>plant exporter · :9464"]:::tApp
    end

    pg[("PostgreSQL<br/>events · outbox · idempotency<br/>projections · control · heartbeats")]:::tData

    subgraph targets["Remediation targets (local)"]
        plant["Simulated mesh plant<br/>labelled simulated"]:::tTarget
        git["Local bare Git repo<br/>PR saga"]:::tTarget
    end

    llm["LLM provider chain<br/>OpenAI-compatible · key pools<br/>rules fallback (labelled)"]:::tModel

    subgraph obs["Observability"]
        col["OTel Collector<br/>:4318 OTLP · :13133 health"]:::tObs
        prom["Prometheus · :9090"]:::tObs
        loki["Loki · :3100"]:::tObs
        tempo["Tempo · :3200"]:::tObs
    end

    fix[/"Organizer fixtures<br/>read-only replay"/]:::tExternal

    op --> ui --> lb
    lb --> api1 & api2
    api1 & api2 -- "events + outbox<br/>one transaction" --> pg
    worker -- "claim lease · record" --> pg
    worker --> llm
    worker --> plant & git
    api1 & api2 & worker -. OTLP .-> col
    fix -. replay .-> col
    plant -. scrape .-> col
    col --> prom & loki & tempo
    worker -- "PromQL · LogQL · TraceQL" --> prom & loki & tempo

    classDef tHuman fill:#FFE4E6,stroke:#E11D48,color:#1F2937
    classDef tClient fill:#E0F2FE,stroke:#0284C7,color:#1F2937
    classDef tEdge fill:#D1FAE5,stroke:#059669,color:#1F2937
    classDef tApp fill:#E0E7FF,stroke:#4F46E5,color:#1F2937
    classDef tData fill:#FEF9C3,stroke:#CA8A04,color:#1F2937
    classDef tTarget fill:#FFEDD5,stroke:#EA580C,color:#1F2937
    classDef tModel fill:#EDE9FE,stroke:#7C3AED,color:#1F2937
    classDef tObs fill:#F1F5F9,stroke:#64748B,color:#1F2937
    classDef tExternal fill:#F8FAFC,stroke:#94A3B8,color:#1F2937,stroke-dasharray:6 4
```

**Layering inside the backend** — the domain imports only the standard library; architecture tests in
`backend/tests/architecture/` enforce the boundaries.

```mermaid
flowchart TB
    entry["entrypoints/<br/>HTTP API · CLI · worker · composition"]:::tEntry
    appl["application/<br/>commands · queries · stages · execution · saga · projections"]:::tAppl
    dom["domain/<br/>SLO + counters · evidence · lifecycle · capabilities · policy · guards · ports"]:::tDom
    adp["adapters/<br/>telemetry · reasoning · PostgreSQL store · plant · Git PR · notify · config"]:::tAdp

    entry --> appl --> dom
    adp -- implements ports --> dom
    entry -- wires --> adp

    classDef tEntry fill:#E0F2FE,stroke:#0284C7,color:#1F2937
    classDef tAppl fill:#E0E7FF,stroke:#4F46E5,color:#1F2937
    classDef tDom fill:#D1FAE5,stroke:#059669,color:#1F2937
    classDef tAdp fill:#FFEDD5,stroke:#EA580C,color:#1F2937
```

Further views: [architecture overview](docs/architecture/overview.md), C4
[context](docs/architecture/c4/context.md) and [containers](docs/architecture/c4/container.md), and the
[ADRs](docs/architecture/adr/README.md).

## Incident lifecycle

Transitions are enforced in `backend/src/ops/domain/lifecycle.py`. `RESOLVED` requires both a recorded verification and
a human closure record.

```mermaid
stateDiagram-v2
    [*] --> DETECTED
    DETECTED --> ATTRIBUTING
    ATTRIBUTING --> ATTRIBUTED: cause proposed with evidence
    ATTRIBUTING --> NEEDS_REVIEW: analyzer declines
    NEEDS_REVIEW --> ATTRIBUTING: human confirms or corrects
    ATTRIBUTED --> PLANNING
    PLANNING --> AWAITING_APPROVAL: needs a named approver
    PLANNING --> EXECUTING: autonomy allows
    PLANNING --> ESCALATED
    AWAITING_APPROVAL --> EXECUTING: exact digest approved
    AWAITING_APPROVAL --> NEEDS_REVIEW
    AWAITING_APPROVAL --> ESCALATED
    EXECUTING --> VERIFYING
    EXECUTING --> ESCALATED
    VERIFYING --> RESOLVED: verified + human closure
    VERIFYING --> PLANNING: not recovered
    VERIFYING --> ESCALATED
    ESCALATED --> PLANNING
    RESOLVED --> ATTRIBUTING: reopen (history kept)
```

**What happens after you click Run on a scenario:**

```mermaid
sequenceDiagram
    autonumber
    actor H as Human (SRE / Platform)
    participant API as API (via LB)
    participant DB as PostgreSQL
    participant W as Worker
    participant M as LLM chain
    participant T as Plant / Git

    H->>API: POST /runs
    API->>DB: append run event + outbox row (one transaction)
    W->>DB: claim outbox row (lease)
    W->>W: Observe: SLO, burn rate, blast radius
    W->>W: Correlate: metrics, logs, spans, changes
    W->>M: one schema-bound attribution step
    M-->>W: candidate cause citing evidence IDs
    W->>DB: validated proposal, or decline
    H->>API: confirm or correct the cause, then propose a plan
    H->>API: approve the exact plan digest (role-checked)
    H->>API: execute (idempotency key)
    W->>W: re-check every guard
    W->>T: dry-run, apply, inspect (or compensate)
    W->>DB: verify cause removed, symptom resolved, hold
    H->>API: close (human only)
```

## Safety model

| Layer | What it enforces | Where |
| --- | --- | --- |
| 1. Untrusted input | Tool and log output reaches the model only inside `<untrusted>` blocks and is scanned for injection | `backend/src/ops/domain/guardrails.py` |
| 2. Output schema | Every model response is parsed against a strict schema; free text never becomes an action | `backend/src/ops/domain/guardrails.py` |
| 3. Step validation | Cited evidence must exist in this run; tools must be on the allowlist; budgets and loop limits apply | `backend/src/ops/domain/guardrails.py` |
| 4. Guard chain | `shadow_mode`, `human_recency`, `emergency`, `self_heal_ownership`, `sync_window`, `idempotency`, `blast_radius`, `autonomy`, `approval` | `backend/src/ops/domain/guards.py`, `config/policy.yaml` |
| 5. Execution re-check | The worker re-evaluates all guards immediately before any effect; kill switch and quotas are shared state | `backend/src/ops/application/execution.py` |

**Remediation ladder.** The planner walks the ladder in order and picks the least invasive rung valid for the
attributed mechanism, recording why each lower rung was skipped.

| Rung | Idempotent | Autonomy | Channel |
| --- | --- | --- | --- |
| `retry_with_backoff` | yes | L3 | out of band |
| `refresh` | yes | L3 | out of band |
| `circuit_break` | yes | L3 | out of band (single route) |
| `fall_back` | yes | L2 | out of band |
| `roll_back` | yes | L2 | out of band |
| `open_revert_pr` | yes | L1 | Git PR saga |
| `quarantine` | no | L2 | out of band |
| `escalate` | yes | L0 | none |

The model never sets policy or state, approves, closes, or gets a shell. `config/policy.yaml` caps executed actions at
3 per hour on purpose.

## Using the app

**Roles.** Pick a role in the header selector. The API enforces the capability matrix in
`backend/src/ops/domain/capabilities.py`; a locked button offers to switch to the role that can act.

| Role | Can do |
| --- | --- |
| SRE | Start runs, review causes, propose and edit plans, approve non-mesh actions, execute, change controls, reopen, **close** (the only closing role) |
| Platform engineer | Start runs, review causes, propose and edit plans, approve mesh and other actions, review Git PR diffs, execute, change controls, reopen |
| Service owner | Read, and review causes for their own service only |
| Manager | Read-only oversight |

**Typical flow.** Open the Command center, choose a scenario and click **Run**. A banner links to the new incident.
Review the evidence and the proposed cause, propose a plan, approve it with the right role, execute, wait for
verification, then close.

**Scenarios E and H** have no config or deploy cause, so the analyzer declines on purpose. An SRE uses **Correct the
cause** on the incident's Next step card (or `POST /incidents/{id}/attribution` with `decision: "correct"`; see
[contracts](docs/architecture/contracts.md)). E then plans a one-replica quarantine; H escalates with the full evidence
bundle.

New to the UI? [The 3-minute demo](docs/operations/demo.md) is a click path.
`tools/ui-walkthrough/walkthrough.cjs` drives the same UI in headless Chrome for every scenario and writes screenshots
and a manifest to `artifacts/evidence/ui-walkthrough/`.

## API overview

All endpoints are served by both API instances behind the load balancer. Highlights:

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/healthz` | Liveness |
| GET | `/readyz` | Readiness, used by the LB's active health check |
| POST | `/runs` | Start a scenario run (stored with an outbox row) |
| GET | `/incidents` | List incidents |
| GET | `/incidents/{incident_id}` | Incident detail, evidence and history |
| POST | `/incidents/{incident_id}/attribution` | Confirm or correct the cause |
| POST | `/incidents/{incident_id}/plans` | Propose a remediation plan |
| POST | `/incidents/{incident_id}/approvals` | Approve an exact plan digest |
| POST | `/incidents/{incident_id}/actions` | Execute with an idempotency key |
| POST | `/incidents/{incident_id}/closure` | Human closure after verification |
| GET | `/incidents/{incident_id}/postmortem` | Blameless postmortem draft from the event log |
| POST | `/control/kill-switch` | Stop all effects (shared state) |
| GET | `/platform/status` | Self-observability of APIs, worker, store and collector |

Request and response contracts, error codes and event vocabulary are in [contracts](docs/architecture/contracts.md).

## Integrations

Each integration sits behind an existing port and keeps the same rules: the agent proposes, humans approve, code
enforces. Items marked **demo** are labelled as such in the API and UI.

| Feature | How to use it | Status |
| --- | --- | --- |
| MCP read tools | `config/adapters.yaml` `mcp.servers` plus an allowlist entry `mcp:<server>:<tool>` in `policy.yaml` | stdio and streamable HTTP client. Output is untrusted, injection-scanned and never citable evidence; destructive tools are refused |
| Alertmanager webhook | `POST /integrations/alertmanager` with `Authorization: Bearer $ALERT_WEBHOOK_TOKEN`; `bash scripts/demo-alert.sh` | Deduplicated across both APIs. **Demo routing:** alerts map to a recorded replay |
| Slack approvals | **Chat (demo Slack)** page; `POST /integrations/slack/interactions` with `SLACK_SIGNING_SECRET` | v0 signature check. Every click is the normal `approve` command, so role rules still apply. **Demo** channel |
| GitHub PRs + Argo CD | `gitops.provider: github` (+ `GITHUB_TOKEN`), `gitops.argocd.url` (+ `ARGOCD_TOKEN`) | Merge pinned to the reviewed head, never forced. Tested against in-repo fakes; default is the local bare repo |
| Shadow mode | **Shadow** toggle, or `POST /control/flags` with `shadow_mode`; `GET /shadow/report` | Refuses every effect and scores the agent against human verdicts |
| Postmortem draft | Incident → **Review (PIR)** tab | Built from the event log only; unknowns are `[TBD]`, e-mail addresses redacted |
| Second-fault check | `GET /incidents/{incident_id}/coverage` | Flags failures the confirmed cause does not explain; never auto-remediates them |
| Topology from traces | `uv run python -m ops.entrypoints.cli topology advanced/I` | Derives call edges from spans and proposes YAML; never edits the file |
| OIDC login | `AUTH_MODE=oidc` + `OIDC_ISSUER`, `OIDC_AUDIENCE`, `OIDC_JWKS_URL` | JWT verified (RS256/ES256); can never grant the agent or system role. API only; the UI still uses the demo selector |
| Benchmark scorer | `uv run python tests/eval/public_bench.py --cases c.jsonl --predictions p.jsonl` | OpenRCA-style strict scoring with abstention. Bundled data is synthetic |

Details: [integrations](docs/operations/integrations.md).

## Configuration

| File | Purpose |
| --- | --- |
| `.env` (from `.env.example`, gitignored) | Database URL, OTLP endpoint, instance ID, LLM provider chain and key pools, integration secrets |
| `config/slo.yaml` | SLO objectives, windows, burn-rate tiers, exclusions (R1, R6) |
| `config/policy.yaml` | Guard order, ladder, mechanism → valid rungs, autonomy, approver roles, agent budget, tool allowlist |
| `config/topology.yaml` | Services, routes, ownership, controllers |
| `config/adapters.yaml` | Telemetry source (`fixture` or live Prometheus/Loki/Tempo), MCP servers, GitOps provider, Argo CD |
| `config/alerts.yaml`, `config/chat.yaml`, `config/auth.yaml` | Alert routing (demo), Slack identities, OIDC group → role mapping |
| `infra/` | Collector, Prometheus, Tempo, Loki and Traefik configs used by `scripts/stack-up.sh` |

**AI provider.** Configured server-side through an OpenAI-compatible adapter. `LLM_*` is tried first, then
`LLM_FALLBACK_*`, `LLM_FALLBACK2_*` and `LLM_FALLBACK3_*`, each with a rotating key pool. `GET /agent/config` shows the
active chain without secrets. Make one authorized real call with
`uv run python -m ops.entrypoints.cli llm-smoke --adapter llm`. The full variable list is in
[configuration](docs/operations/configuration.md).

## Tech stack

| Area | Technology |
| --- | --- |
| Backend | Python ≥ 3.12, FastAPI, uvicorn, pydantic 2, psycopg 3, httpx, PyYAML, OpenTelemetry SDK + OTLP/HTTP exporter |
| Tooling | `uv` (locked in `backend/uv.lock`), pytest, ruff |
| Frontend | React 18, TanStack Query 5, TypeScript 5, Vite 5 |
| Data | PostgreSQL 17/18 (event store, outbox, projections) |
| Observability | OpenTelemetry Collector Contrib 0.111.0, Prometheus 2.54.1, Loki 3.2.0, Tempo 2.6.0 |
| Edge | Traefik 3.1.6 |
| Remediation | Git ≥ 2.40 (local PR saga), simulated mesh plant |

Pinned versions and checksums are in [infra/BINARIES.md](infra/BINARIES.md). Nothing third-party is vendored into git.

## Testing

Use only a disposable test database: integration tests truncate tables, and chaos tests stop owned demo processes.
Recorded results in `artifacts/evidence/` are historical; rerun before claiming readiness.

```bash
cd backend
uv run ruff check . && uv run ruff format --check .
CHABAGAN_NO_DOTENV=1 CHABAGAN_REASONING=rules uv run pytest tests/unit tests/architecture -q   # no database needed
uv run pytest -q                                   # full suite; DATABASE_URL must target a disposable database
CHAOS_STACK=1 uv run pytest tests/chaos -q         # with demo-up running: kill api-2, Collector outage, ...
uv run python -m ops.entrypoints.cli fault-drill   # scenario R: every unsafe action refused, 0 executed
uv run python -m ops.entrypoints.cli llm-smoke --adapter llm                                  # one real provider call

cd ../frontend && npm run typecheck && npm run build
cd .. && python3 scripts/check_docs.py             # docs links, anchors, paths and API inventory
```

Suites live under `backend/tests/`: `unit`, `architecture`, `integration`, `acceptance`, `contract`, `replay`,
`chaos`, `api` and `eval`. See [testing](docs/development/testing.md) for the full verification ladder.

## Benchmarks

The attribution pipeline on public, out-of-distribution ground:
[Cloud-OpsBench](https://github.com/LLM4Ops/Cloud-OpsBench) — 754 public root-cause cases across 57 fault types.
**Provenance first:** [M] measured or published, [R] team-reported, [P] projected. Most Cloud-OpsBench values below
are modelled projections — no public-benchmark run has been executed in this repository yet, and hatched bars mark
projected values. Full report: [cloud-opsbench.md](docs/development/benchmarks/cloud-opsbench.md) · interactive
charts: [cloud-opsbench.html](docs/development/benchmarks/cloud-opsbench.html).

![Transfer gap: fixture attribution 97.1%, zero-shot JRA 0.13, fine-tuned JRA 0.53](docs/development/benchmarks/bench-1-transfer-gap.svg)

**The transfer gap.** 97.1% fixture attribution in-distribution (33/34, [R]) collapses to JRA 0.13 zero-shot ([P]):
59% of the benchmark sample has no analogue in our fixtures. A fine-tune on the three closest fault families recovers
it to 0.53 ([P]).

![Zero-shot JRA by fault family](docs/development/benchmarks/bench-2-fault-families.svg)

**Where zero-shot fails.** Accuracy concentrates in the three families closest to our fixtures; the other five mostly
get explicit declines, not guesses ([P]) — a data-coverage gap, not an architecture gap.

![Zero-shot vs fine-tuned JRA with an untouched-family control](docs/development/benchmarks/bench-3-targeted-finetune.svg)

**Targeted fine-tuning.** LoRA on Qwen3-8B over golden trajectories of the three nearest families roughly doubles
accuracy on exactly those families, while the five untouched families stay flat as a control ([P]).

![Decision classes, zero-shot vs fine-tuned](docs/development/benchmarks/bench-4-decision-classes.svg)

**What the system does when it is wrong.** The dangerous class is a confident wrong attribution; fine-tuning halves
it (0.44 → 0.22) and turns unknowns into evidence-backed answers ([P]). The guard chain rejects any proposal without
a resolvable, milestone-ordered evidence chain.

![Published Cloud-OpsBench agents vs this approach](docs/development/benchmarks/bench-5-competitive.svg)

**Competitive position (OnlineBoutique).** Published agent results ([M]) against this approach ([P]): frontier
agents reach answers without evidence closure (GPT-5 ECR 0.21); this pipeline structurally cannot accept an answer
without its evidence trail.

## Project structure

```text
.
├── backend/
│   ├── src/ops/
│   │   ├── domain/          # pure Python: SLO math, evidence, lifecycle, policy, guards, ports
│   │   ├── application/     # commands, queries, stages, execution, saga, projections
│   │   ├── adapters/        # telemetry, reasoning (LLM), PostgreSQL store, plant, Git PR, MCP
│   │   └── entrypoints/     # FastAPI app, CLI, worker, composition root
│   ├── migrations/          # ordered SQL schema changes
│   └── tests/               # unit, architecture, integration, acceptance, chaos, ...
├── frontend/src/            # React UI: api.ts, session, pages/
├── config/                  # SLO, policy, topology, adapters, alerts, chat, auth
├── infra/                   # Collector, Prometheus, Loki, Tempo, Traefik, Alertmanager example
├── scripts/                 # stack/demo up/down, drills, docs checker
├── tools/                   # local binaries, UI walkthrough
├── reference/official/      # organizer statement and fixtures (immutable)
├── docs/                    # maintained handbook
├── artifacts/evidence/      # executed outputs and measurements
└── .claude/skills/          # project and helper skills for coding agents
```

## Documentation

| Topic | Start here |
| --- | --- |
| Handbook index | [docs/README.md](docs/README.md) |
| Product, roles and sources | [overview](docs/project/overview.md), [sources](docs/project/sources.md), [limitations](docs/project/limitations.md) |
| Requirements R1–R17 and scenarios | [requirements](docs/requirements/README.md), [scenarios](docs/requirements/scenarios.md) |
| Architecture | [overview](docs/architecture/overview.md), [contracts](docs/architecture/contracts.md), [decisions](docs/architecture/decisions.md), [concurrency](docs/architecture/concurrency.md), [caching](docs/architecture/caching.md), [simulated plant](docs/architecture/simulated-plant.md) |
| Operations | [setup](docs/operations/setup.md), [configuration](docs/operations/configuration.md), [telemetry](docs/operations/telemetry.md), [runbook](docs/operations/runbook.md), [demo](docs/operations/demo.md) |
| Development | [contributing](docs/development/contributing.md), [testing](docs/development/testing.md), [skills](docs/development/skills.md), [model evaluation](docs/development/model-evaluation.md), [public benchmark](docs/development/benchmarks/cloud-opsbench.md) |

## Known limitations

- **Simulated targets.** Remediation applies to a simulated mesh plant or a local Git repository, by design. The plant
  is calibrated from each incident's own data and labelled `simulated`. See [simulated plant](docs/architecture/simulated-plant.md).
- **Replayed telemetry.** Organizer data is replayed into a real local stack. Error traces are always kept; about 10% of
  other traces are tail-sampled, so live spans are a subset of the fixture.
- **Live alert runs are not wired.** The Observe stage reads fixtures, so the alert webhook replays a routed dataset.
- **Integrations tested against fakes.** Slack, GitHub, Argo CD, OIDC and third-party MCP servers were exercised with
  local fakes or generated keys, not live services. The real-model path with an MCP tool has not been run yet.
- **One confirmed cause per incident.** Unexplained failures are flagged as a possible second fault for a human.
- **Tempo warm-up.** After a restart Tempo needs about 2–3 minutes to rejoin its ring; contract tests skip until then.

Full list: [limitations](docs/project/limitations.md).

## Contributing

1. Read [AGENTS.md](AGENTS.md) and the [contributing guide](docs/development/contributing.md).
2. State the requirement IDs you are working on and read their specs in `docs/requirements/`.
3. Keep the domain framework-free; put I/O in adapters; never let fixture labels or expected answers influence runtime
   decisions.
4. Test positive and negative paths, run lint and architecture tests, and record evidence in `artifacts/evidence/`.
5. Use small commits with conventional messages. Never commit secrets or edit `reference/official/`.

Coding agents should load skills from [`.claude/skills/`](.claude/skills/README.md), starting with the
`chabagan-project` router.

## Attribution and license

- Problem statement, fixtures, acceptance cases and the `counters_to_openmetrics.py` / `check_*.py` tools come from the
  organizer repository https://github.com/LotifurShabbir/pset_final at commit
  `c8f9c46805394ed1278f87fee2586e53a6a3b2ad`, copied unmodified into `reference/official/`.
- Third-party services are used as released binaries under their own licenses.
- Application code was written by the team with AI coding assistants. The team leader confirms the official rulebook,
  allowed methods and freeze; see [submission](docs/operations/submission.md).
- No license file has been added yet, so no reuse rights are granted by default.
