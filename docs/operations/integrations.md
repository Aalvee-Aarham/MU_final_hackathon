# Integrations, collaboration and optional authentication

These are current source entry points and configuration boundaries, not claims that live third-party services have been exercised. Default operations remain synthetic/local and capability-checked. The existence of a remote GitOps/auth/MCP adapter is not authorization to use a real cluster/repository, send a message or expose demo endpoints publicly.

## Alertmanager and Slack

[Integration routes](../../backend/src/ops/entrypoints/integrations.py) provide `POST /integrations/alertmanager`, requiring the server-side bearer token in `ALERT_WEBHOOK_TOKEN`, and Slack interaction signature verification with a freshness window. [alerts.yaml](../../config/alerts.yaml) maps exact alert labels to recorded replay inputs: it is explicitly demo routing because live incident runs are not wired end to end. Redelivery uses a durable claim rather than a process-local set.

[chat.yaml](../../config/chat.yaml) maps Slack identities to permitted human roles. A Slack approval is the ordinary exact-digest approve command; the chat transport cannot grant an agent/system identity or bypass server policy. The real `/integrations/slack/interactions` endpoint is disabled unless `SLACK_SIGNING_SECRET` is set. The `/integrations/slack/demo/click` stand-in signs a Slack-shaped payload with that secret or a built-in demo secret and passes it through the same verification; it is a labelled demo, not measured Slack integration. Keep webhook/signing secrets server-side and out of command logs.

## Team chat, tasks and custom scenarios

[Chat routes](../../backend/src/ops/entrypoints/chat.py) expose channel/direct-message directory, persisted messages, card actions, task creation/update and bounded incident-assistance tools. [The frontend](../../frontend/src/App.tsx) includes Chat, Board and Scenarios as well as the incident/agent/SLO/platform views. A chat/task write is not automatically a remediation effect or an approval; verify capability and the actual command path.

[Scenario routes](../../backend/src/ops/entrypoints/scenarios.py) preview/validate editable synthetic scenario stories with `dry_run=true` by default. Saving a custom scenario or deleting `custom/<slug>` is an explicit local write; do not modify official inputs or treat a changed narrative as causal evidence. Selection/storage belongs at the adapter boundary, never in domain case-ID branching.

## MCP read tools

[Adapter configuration](../../config/adapters.yaml) lists bounded stdio/HTTP MCP sources; `config/policy.yaml` controls the explicit read-tool allowlist. Tools advertised as destructive are refused and supplied output remains untrusted, not automatically citable evidence. The bundled local demo server is not proof that arbitrary remote servers are safe or compatible. Inspect source, endpoint, allowlist and credential handling before connecting or invoking a server.

## GitHub / Argo CD adapter

The default is the isolated local Git PR/synthetic-controller workflow. Optional configuration can select GitHub/Argo endpoints with server-side tokens; the reviewed-head merge and observed sync revision still matter. Only owned local fakes or explicitly authorized synthetic sandbox targets are within this project's default scope. Third-party API fake tests do not prove an actual remote deployment; never seed or rewrite a real repository to imitate the demo.

## Shadow mode, review and topology

Shared shadow mode refuses effects even after approval. `/shadow/report`, incident `/coverage`, `/pir` and `/postmortem` summarize retained decisions/outcomes and explicit unknowns. One confirmed cause does not establish that every failing service is explained; leftovers are a possible second fault, not automatic new attribution/remediation. The CLI topology command proposes observed-edge differences without overwriting topology configuration.

## OIDC and request protection

[HTTP identity](../../backend/src/ops/entrypoints/auth.py) defaults to seeded demo headers. `AUTH_MODE=oidc` verifies allowed asymmetric JWT signatures, issuer/audience/expiry and configured human role groups using [auth.yaml](../../config/auth.yaml); demo headers are ignored in that mode. The frontend still uses its demo role selector, so this is not a completed browser sign-in flow or a real identity-provider integration proof. Do not publish the local demo as production authentication.

LB/API admission limits and a per-process psycopg pool bound resource use; health checks are treated separately. Cache only safe file/query views, never approval/kill-switch/quota authority. See [concurrency](../architecture/concurrency.md), [caching](../architecture/caching.md), [contracts](../architecture/contracts.md), [limits](../project/limitations.md) and [testing](../development/testing.md).
