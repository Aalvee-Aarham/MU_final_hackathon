# CHA-BAGAN OPS AI

Evidence-first synthetic incident analysis and guarded remediation for fictional Kolapata Pay. Application code and the maintained handbook live here; the official statement/repository remain authoritative. Start with [the documentation index](docs/README.md) and [source precedence](docs/project/sources.md). Current readiness requires executed evidence, not the original planning pack or historical PASS counts.

## Run the app (one command)

Prerequisites: Git Bash (Windows) or bash (Linux), `uv`, Node 20+, PostgreSQL 17 or 18 server binaries on `PATH`
(`initdb`, `pg_ctl`, `psql`), the binaries in `tools/bin/` (see `infra/BINARIES.md`), organizer fixtures in
`reference/official/`. No admin rights or Docker needed. On Linux without root, `infra/BINARIES.md` shows how to unpack
PostgreSQL 18 and the five telemetry/LB binaries into `tools/bin/`, then `export PATH=$PWD/tools/bin:$PATH`.

```bash
test -e .env || cp .env.example .env  # fresh setup only; configure server-side keys privately, never print them
(cd backend && uv sync --frozen) && npm --prefix frontend ci
LOAD_DATASET=I bash scripts/demo-up.sh     # PostgreSQL + Tempo/Loki/Prometheus/Collector + api-1/api-2 + worker + Traefik + UI
# UI: http://localhost:5173 (UI_PORT=...)   API via the load balancer: http://127.0.0.1:8080
bash scripts/demo-down.sh                  # stop everything; data stays in runtime/
bash scripts/pg-local.sh reset             # fresh demo database (scoped reset)
(cd backend && uv run python -m ops.entrypoints.cli rebuild --write --verify)   # after an upgrade: refresh stored projections
```

Ports can be moved if taken: `API1_PORT`, `API2_PORT`, `LB_PORT`, `UI_PORT`, `PGPORT`. `stack-up.sh` refuses to start
when an API or LB port is held by a process it did not start (otherwise the LB would route to that stranger).
`config/policy.yaml` allows 3 executed actions per hour on purpose. For rehearsals only, point `CHABAGAN_CONFIG` at a scratch copy of `config/` with a higher `max_actions_per_hour`; never edit the checked-in policy.

**What happens when you click Run on a scenario** (Command center): `POST /runs` stores the replay and an outbox row;
the worker runs Observe (SLO math), Correlate (metrics, logs, spans, changes as run-scoped evidence) and Attribute (one
schema-validated step from the configured provider chain with rotating key pools, then the explicitly labelled non-AI rules adapter), validated by five guardrail layers in code. It
opens the incident as `system` and the agent can only *propose*. A human confirms or corrects the cause, proposes a plan
(ladder + 9 guards), the right role approves the exact digest, an idempotent execute queues the action, the worker
re-checks every guard, applies it (simulated plant or Git PR saga), verifies cause-removed / symptom-resolved / hold
separately, and only a human closes.

Demo roles (header selector): SRE, Platform engineer, Service owner, Manager. The API enforces the capability matrix.

**Scenarios E and H** (no config/deploy cause): the analyzer declines on purpose. An SRE opens **Correct the cause**
on the incident's Next step card and enters the target, mechanism, supporting evidence IDs and ruled-out alternatives
(or calls `POST /incidents/{id}/attribution` with `decision: "correct"`, payload in `docs/architecture/contracts.md`).
E then plans a one-replica quarantine (approval, apply, verify, human close); H escalates with the full evidence bundle.

New to the UI? `docs/operations/demo.md` is a 3-minute click path. A locked button offers to switch to the role that can
act; after **Run**, a banner opens the new incident. `tools/ui-walkthrough/walkthrough.cjs` drives the same UI in
headless Chrome for every scenario and writes screenshots + `manifest.json` to `artifacts/evidence/ui-walkthrough/`.

## Integrations and operator features

Built after a review of production AI-SRE tools (HolmesGPT, K8sGPT, Keep, Aurora and others). Each one sits behind an
existing port and keeps the same rules: the agent only proposes, humans approve, code enforces. Items marked **demo**
are labelled as such in the API and UI.

| Feature | How to use it | Status |
|---|---|---|
| **MCP read tools** for the agent | `config/adapters.yaml` `mcp.servers` + an allowlist entry `mcp:<server>:<tool>` in `policy.yaml` `tools.read`. `uv run python -m ops.entrypoints.cli mcp --call mcp:demo-catalog:get_service --param name=payments-api` | stdio + streamable HTTP client. Output reaches the model only in `<untrusted>` blocks, is scanned for injection, and is never citable evidence. Tools a server marks destructive are refused. Tested with the bundled demo server (`ops.adapters.mcp.demo_server`) and a mocked HTTP server |
| **Alertmanager webhook** | `POST /integrations/alertmanager` with `Authorization: Bearer $ALERT_WEBHOOK_TOKEN`; `bash scripts/demo-alert.sh`; receiver example in `infra/alertmanager/` | A firing alert starts one run (redelivery is deduplicated in the store, safe across both APIs). **Demo routing:** live runs are not wired yet, so `config/alerts.yaml` maps alert labels to a recorded replay |
| **Slack approvals** | **Chat (demo Slack)** page in the UI; `POST /integrations/slack/interactions` (needs `SLACK_SIGNING_SECRET`); users mapped in `config/chat.yaml` | The interactions endpoint implements Slack's v0 signature check (5-minute window). The channel is a **demo** stand-in for a workspace. Every click is the normal `approve` command, so role rules still apply |
| **GitHub PRs + Argo CD sync** | `config/adapters.yaml` `gitops.provider: github` (+ `GITHUB_TOKEN`), `gitops.argocd.url` (+ `ARGOCD_TOKEN`) | Real PR, merge pinned to the reviewed head, never forced; a real repo is never seeded. "Synced" is recorded only when Argo CD reports the merge SHA Synced. Tested against an in-repo fake of both APIs; default stays the local bare repo |
| **Shadow mode** | **Shadow** toggle in the status strip (SRE/platform), or `POST /control/flags {"flag":"shadow_mode","value":true}`; `GET /shadow/report` | A guard REFUSEs every effect, also when switched on after an approval. The report scores the agent against human verdicts and lists what would have run |
| **Postmortem draft** | Incident → **Review (PIR)** tab, or `GET /incidents/{id}/postmortem` | Blameless Markdown from the event log only; unknowns are `[TBD]` and listed as open questions; e-mail addresses redacted |
| **Benchmark scorer** | `uv run python tests/eval/public_bench.py --cases c.jsonl --predictions p.jsonl` | OpenRCA-style strict scoring with denominators and separate abstention. Bundled data is **synthetic**; no public-benchmark result yet |
| **Topology from traces** | `uv run python -m ops.entrypoints.cli topology advanced/I` | Derives call edges from spans, diffs against `config/topology.yaml`, proposes YAML; never edits the file |
| **Second-fault check** | `GET /incidents/{id}/coverage`; shown in the postmortem draft | Does the confirmed cause explain every failing service along the call graph? Leftovers are a *possible second fault*; no confirmed cause or no recorded impact is `unknown`, never "explained". On all 27 datasets: 18 explained, 9 unknown (analyzer declined), 0 false alarms |
| **Real login (OIDC)** | `AUTH_MODE=oidc` + `OIDC_ISSUER`, `OIDC_AUDIENCE`, `OIDC_JWKS_URL`; groups → roles in `config/auth.yaml`; `GET /auth/me` | Verifies the JWT signature with the provider's keys (RS256/ES256 only), issuer, audience, expiry; demo headers ignored; a token can never grant the agent or system role. Backend only: the UI still uses the demo role selector |
| **Overload protection** | Built in; tune `infra/lb/dynamic.yml`, `API_MAX_IN_FLIGHT`, `PG_POOL_MAX` | LB: at most 100 requests in flight, then 50 req/s per client IP (excess → 429). Each API: above 64 in flight → 503 + `Retry-After` for the excess only (health checks exempt). Measured: a 600-request flood → 350 served, 250 fast 429s; normal traffic unaffected |

**Historical performance report (dev laptop, 2026-12-05; not rerun by documentation maintenance).** PostgreSQL access is pooled per process (a new connection per
request cost ~40 ms and capped an API near 60 req/s): `/readyz` 41 ms → 3 ms, 59 → 187 req/s. Config files are cached
by modification time and returned as copies: `/slo` 162 → 30 ms, `/datasets` 440 → 5 ms, `/platform/status` 76 → 19
ms. Never cached: kill switch, shadow flag, approvals, config versions, anything a guard decides from.

## Configuration

| Where | What |
|---|---|
| `.env` (from `.env.example`, gitignored) | `DATABASE_URL`, `OTEL_EXPORTER_OTLP_ENDPOINT`, `INSTANCE_ID`, the LLM chain (`LLM_*`, `LLM_FALLBACK_*`, `LLM_FALLBACK2_*`) and key pools (`LLM_API_KEYS`, `GROQ_API_KEYS`, `GEMINI_API_KEYS`); integrations `ALERT_WEBHOOK_TOKEN`, `SLACK_SIGNING_SECRET` (unset = disabled), `CHABAGAN_MCP=off` |
| `config/slo.yaml` | SLO objectives, windows, burn-rate tiers, exclusion rules (R1/R6) |
| `config/policy.yaml` | remediation ladder, mechanisms → valid rungs, guards (incl. `shadow_mode`), autonomy, approver roles, agent budget, tool allowlist incl. MCP tools (R3/R5/R10/R11) |
| `config/topology.yaml` | services, routes, ownership, controllers |
| `config/adapters.yaml` | telemetry source (`fixture` or live `prometheus`/`loki`/`tempo`) and endpoints (R9); `mcp` servers; `gitops` provider (`local` / `github`) and Argo CD |
| `config/alerts.yaml`, `config/chat.yaml` | alert-label → replay routing (demo); Slack user → human identity |
| `config/auth.yaml` | OIDC: user claim, groups claim, group → role (human roles only) |
| `infra/` | Collector, Prometheus, Tempo, Loki and Traefik configs used by `scripts/stack-up.sh`; Alertmanager receiver example |

**AI provider:** configured server-side through the existing OpenAI-compatible adapter and provider/key-pool settings. Inspect the nonsecret `/agent/config` view for the active chain; names are not fixed skill constants. `uv run python -m ops.entrypoints.cli llm-smoke --adapter llm` makes one authorized real call. Without working access, rules fallback is labelled non-AI. See [configuration](docs/operations/configuration.md) and [model evaluation](docs/development/model-evaluation.md).

## Dependencies

- Backend (Python ≥ 3.12, `uv`): FastAPI, uvicorn, pydantic 2, psycopg 3, httpx, PyYAML, OpenTelemetry SDK + OTLP/HTTP
  exporter; dev: pytest, ruff (`backend/pyproject.toml`, locked in `backend/uv.lock`).
- Frontend (Node 20+): React 18, TanStack Query 5, Vite 5, TypeScript 5 (`frontend/package.json`).
- Services: PostgreSQL 17/18, OpenTelemetry Collector Contrib 0.111.0, Prometheus 2.54.1, Tempo 2.6.0, Loki 3.2.0,
  Traefik 3.1.6, git ≥ 2.40 (versions and checksums in `infra/BINARIES.md`).

Verification recipes (historical results are not current readiness). Use only an explicitly disposable test database: integration tests truncate tables; chaos stops owned demo processes. Configure credentials privately, not in recorded commands. See [testing](docs/development/testing.md).

```bash
cd backend
uv run ruff check .
uv run pytest -q  # DATABASE_URL must already target an explicitly disposable test database      # unit/integration/acceptance/replay/contract
# tests write evidence manifests; EVIDENCE_DIR=<scratch dir> keeps the chaos ones out of artifacts/
CHAOS_STACK=1 uv run pytest tests/chaos -q                                        # needs demo-up: kill api-2, Collector outage, ...
uv run python -m ops.entrypoints.cli llm-smoke --adapter llm                      # real provider call
uv run python -m ops.entrypoints.cli fault-drill                                  # scenario R: 9/9 refused, 0 actions
cd ../frontend && npx tsc --noEmit && npm run build
```

## Source attribution

- Problem statement, fixtures, acceptance cases and the `counters_to_openmetrics.py` / `check_*.py` tools: organizer
  repository https://github.com/LotifurShabbir/pset_final, commit `c8f9c46805394ed1278f87fee2586e53a6a3b2ad`
  (`reference/official/SOURCE_COMMIT`), copied unmodified into `reference/official/`.
- Third-party services above are used as released binaries under their own licenses; nothing is vendored into git.
- Application code was written by the team with AI coding assistants (see the rulebook confirmation in the quick start).

## Known limitations

- The remediation target is a simulated plant or a local git repository for the PR saga. There are no writes to a real
  cluster, by design. The plant has three labelled models, each calibrated from the incident's own data: pool capacity
  with retry feedback, one failing replica, and config-defect (the observed errors are tied to a changed non-capacity
  field such as a canary label or rate-limit filter, assumed to stop when that field is reverted).
  - Part I calibrates from the run's request rows.
  - Part II has no request rows. It calibrates from the 72 h counters' recent edge population (served requests plus
    client-side rejections to the dependency), labelled as a proxy.
  - When nothing identifies demand, the plant emits no windows. Verification is then recorded as pending once, and
    the worker stops re-checking.
- Telemetry is the organizer's data replayed into a real local stack (R7). Error traces are always kept; about 10% of
  the other traces are tail-sampled, so live spans are a subset of the fixture (asserted in `tests/contract`).
- Error-budget values that cannot be computed from the data are shown as unknown (`null`), never as zero.
- After a restart, Tempo's ingester needs about 2–3 minutes to rejoin its ring. Until then `tests/contract` skips
  with "tempo not ready"; `load-dataset.sh` waits for it.
- The integrations above were tested against local fakes and the bundled demo MCP server, not against a real Slack
  workspace, github.com, a real Argo CD or third-party MCP servers. Alert routing and the Slack channel are labelled
  demo. The real-model path with an MCP tool has not been run yet (scripted model only).
- OIDC login is verified with locally generated keys, not against a running identity provider, and the UI has no
  sign-in screen yet (it uses the demo role selector; `AUTH_MODE=oidc` is for API clients today).
- One confirmed cause per incident. A failure that cause cannot explain is flagged as a possible second fault for a
  human; it is not attributed or remediated automatically.
- Live alert runs are not wired: the Observe stage reads fixtures (`pipeline.py` builds the case with
  `source="fixture"`), so the alert webhook replays a routed dataset. That remains an integration boundary, not an assigned historical workstream.
- Rolling restarts of `api-1`/`api-2` keep the LB serving; the LB reads a generated copy of `infra/lb/dynamic.yml`
  in `runtime/lb/`, regenerated by `stack-up.sh` (or `source scripts/_lib.sh; lb_config`), which Traefik hot-reloads.
- Clean setup was verified from a fresh clone on Linux (`artifacts/evidence/clean-setup/`) and on Windows Git Bash
  (`artifacts/evidence/clean-setup-windows/`).

## Development and documentation

Read [AGENTS.md](AGENTS.md), then the maintained [handbook](docs/README.md), [architecture](docs/architecture/overview.md), [contracts](docs/architecture/contracts.md), [requirements](docs/requirements/README.md) and [development workflow](docs/development/contributing.md). All skill files are in [`.claude/skills/`](.claude/skills/README.md); start with the project router and load only needed specialists/helpers.

- [Setup and reset boundaries](docs/operations/setup.md), [configuration](docs/operations/configuration.md), [telemetry](docs/operations/telemetry.md), [integrations/chat/auth](docs/operations/integrations.md).
- [Concurrency](docs/architecture/concurrency.md), [caching](docs/architecture/caching.md), [decision register](docs/architecture/decisions.md), [ADRs](docs/architecture/adr/README.md) and C4 [context](docs/architecture/c4/context.md)/[containers](docs/architecture/c4/container.md).
- [Testing/evidence](docs/development/testing.md), [model evaluation](docs/development/model-evaluation.md), [operator workflow](docs/architecture/operator-ui.md), [demo](docs/operations/demo.md) and [limitations](docs/project/limitations.md).

Completed issue/task allocation documents and duplicate solution drafts are not active docs. Historical root plans/strategy/changelogs and `PROGRESS.md` remain provenance, not current onboarding instructions or proof of a fresh run. Do not edit immutable `reference/official/` or repeat its fixture-validator PASS as application validation.

The team leader must confirm the separate official rulebook, allowed methods, actual freeze and submission access. [Submission boundaries](docs/operations/submission.md) authorize neither external forms nor development after a confirmed freeze. No automatic commits, pushes, branch creation or trust/global-config changes are part of documentation maintenance.
