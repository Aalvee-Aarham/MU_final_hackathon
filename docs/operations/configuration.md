# Configuration reference

Code/configuration files are the executable authority. Read the effective environment/config safely; do not log secrets or bake a particular provider/model into a permanent project workflow.

## Checked-in files

| File | Responsibility |
| --- | --- |
| [slo.yaml](../../config/slo.yaml) | Objectives, exclusion predicates, burn tiers, counter populations, latency and slice guards |
| [policy.yaml](../../config/policy.yaml) | Ladder/mechanisms, guard order, autonomy, approvals, budgets, verification and tool allowlists |
| [topology.yaml](../../config/topology.yaml) | Exact identities, directed graph, ownership and candidate search tuning |
| [adapters.yaml](../../config/adapters.yaml) | Fixture/live telemetry selection, reasoning/remediation strategy and local backend endpoints |
| [auth.yaml](../../config/auth.yaml), [chat.yaml](../../config/chat.yaml), [alerts.yaml](../../config/alerts.yaml) | Optional OIDC group→role mapping, Slack identity→role mapping, Alertmanager label→recorded-input routing ([integrations](integrations.md)) |
| [Collector](../../infra/otel/collector.yaml), [LB](../../infra/lb/dynamic.yml) | Real collection/export pipelines and active readiness checks |

SLO edits via `PATCH /slo/config` require an SRE/platform demo identity, rationale and optional `expected_version`; they persist a merged version in `config_versions`. Preview/rule exports read the effective version. Other YAML baselines are not automatically all versioned or hot-reloaded by that endpoint; see [D24](../architecture/decisions.md#d24).

## Server-side environment

- `DATABASE_URL`: shared durable PostgreSQL connection. Required by API/worker operations; never print it to confirm configuration.
- `CHABAGAN_NO_DOTENV=1`: disables the root `.env` loader. Tests set this automatically.
- `CHABAGAN_REASONING=rules`: forces deterministic worker reasoning; useful offline and explicitly not real-model proof.
- `CHABAGAN_CONFIG`, `CHABAGAN_FIXTURES`: alternate public config/input directories, interpreted at the adapter boundary. Re-seeded fixtures remain test inputs, not runtime scenario logic.
- `LLM_BASE_URL`, `LLM_MODEL`, `LLM_API_KEY`/`LLM_API_KEYS` (plus provider pools such as `GROQ_API_KEYS`/`GEMINI_API_KEYS`), `LLM_MAX_TOKENS`, `LLM_TIMEOUT_SECONDS`, `LLM_SCHEMA_IN_PROMPT`: primary OpenAI-compatible provider settings. The same names with `LLM_FALLBACK_`, `LLM_FALLBACK2_` and `LLM_FALLBACK3_` prefixes configure the fallback chain; a prefix is active only when its `BASE_URL` is set. Match exact names/response modes to [the adapter](../../backend/src/ops/adapters/reasoning/llm/adapter.py) and [`.env.example`](../../.env.example).
- `OTEL_EXPORTER_OTLP_ENDPOINT`, `OTEL_COLLECTOR_HEALTH`, `INSTANCE_ID`, `LOG_LEVEL`: telemetry export, Collector health probe, process identity and logging.
- `API_MAX_IN_FLIGHT`, `PG_POOL_MAX`, `WATCHDOG_INTERVAL_S`, `PLANT_EXPORTER_PORT`: per-process admission limit, pooled connections, worker-heartbeat watchdog interval and synthetic exporter port ([concurrency](../architecture/concurrency.md)).
- `CHABAGAN_RUNTIME`, `CHABAGAN_SCENARIOS`, `CHABAGAN_MCP`: script runtime directory, custom-scenario store and MCP configuration overrides.
- `AUTH_MODE` (`demo` default, or `oidc` with `OIDC_ISSUER`, `OIDC_AUDIENCE`, `OIDC_JWKS_URL`), `ALERT_WEBHOOK_TOKEN`, `SLACK_SIGNING_SECRET`, and the `token_env` variables named in `config/adapters.yaml` (default `GITHUB_TOKEN`, `ARGOCD_TOKEN`): optional integrations, all server-side ([integrations](integrations.md)).
- `API1_PORT`, `API2_PORT`, `LB_PORT`, `UI_PORT`, `PGPORT`: native startup ports. `VITE_API_TARGET` selects a manually started frontend proxy target.
- `CHAOS_STACK=1`, `LB_URL`, `EVIDENCE_DIR`: gated test/drill controls; inspect each suite first. Enabling chaos is not routine startup.

The root dotenv loader preserves existing exported values unless explicitly asked to override. A stale exported offline flag can keep a model run on rules or disable dotenv; a model smoke call must inspect actual adapter provenance, not infer access from filenames. `/agent/config` exposes nonsecret chain metadata and flags, not credentials; demo endpoints are not production authentication.

## Default local ports

| Component | Port |
| --- | --- |
| Frontend | 5173 |
| Traefik / API 1 / API 2 | 8080 / 8001 / 8002 |
| User-owned PostgreSQL | 55432 |
| Collector OTLP HTTP / gRPC / health / Prometheus exporter | 4318 / 4317 / 13133 / 8889 |
| Prometheus / Loki / Tempo HTTP | 9090 / 3100 / 3200 |
| Tempo OTLP gRPC | 4417, avoiding Collector's listener |
| Synthetic plant metrics | 9464 |

Verify current listeners/config before starting. Script-level runtime-directory overrides are not guaranteed to relocate all Python adapter state; use a separate checkout for complete isolation. Keep local demo services loopback-only and never expose this seeded-role system as a production service.
