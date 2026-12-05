// AI agent (R15, R16): the reasoning chain the worker uses, the guardrail layers enforced in code, budgets, tool
// allowlist and autonomy policy, plus the trajectory of the latest incidents. Config comes from GET /agent/config.
import { useQuery } from "@tanstack/react-query";
import { getJson, INCIDENTS, type InboxItem, type Rec } from "../api";
import { useSession } from "../session";
import { ApiState, Badge, Fold, Kpi, PageHead, Pending } from "../ui";

// Mirrors backend/src/ops/entrypoints/mcp_server.py TOOLS and the repo's .mcp.json; update together.
const MCP_TOOLS = ["platform_status", "list_datasets", "list_incidents", "get_incident", "get_trajectory", "get_postmortem", "get_run", "get_slo", "start_investigation"];
const MCP_ENV = { CHA_API_URL: "http://127.0.0.1:8080", CHA_MCP_USER: "claude-mcp", CHA_MCP_ROLE: "sre" };
const DESKTOP_CONFIG = JSON.stringify({ mcpServers: { "cha-bagan": {
  command: "uv", args: ["run", "--quiet", "--directory", "<path-to-repo>/backend", "python", "-m", "ops.entrypoints.mcp_server"], env: MCP_ENV } } }, null, 2);

function McpConnect() {
  const { t } = useSession();
  return (
    <Fold title={t("Connect Claude via MCP")} remember="mcp-connect">
      <p>{t("CHA runs as a stdio MCP server. Every tool calls the real API behind the load balancer as the identity below, with the same role checks as the UI. Approve, execute, close, autonomy and the kill switch are not exposed: those stay with a human here.")}</p>
      <h3>{t("Claude Code")}</h3>
      <p className="muted"><small>{t("The repo's .mcp.json already registers cha-bagan: open Claude Code in the repo root, approve the project server when asked, then run /mcp to check it is connected. Outside the repo, add it once:")}</small></p>
      <pre>{`claude mcp add cha-bagan ${Object.entries(MCP_ENV).map(([k, v]) => `--env ${k}=${v}`).join(" ")} -- uv run --quiet --directory <path-to-repo>/backend python -m ops.entrypoints.mcp_server`}</pre>
      <h3>{t("Claude Desktop")}</h3>
      <p className="muted"><small>{t("Settings → Developer → Edit Config (claude_desktop_config.json), add the block below with your absolute repo path, then restart Claude Desktop.")}</small></p>
      <pre>{DESKTOP_CONFIG}</pre>
      <h3>{t("Before you connect")}</h3>
      <ul>
        <li>{t("The stack is up (bash scripts/demo-up.sh) and the load balancer answers at")} <code>{MCP_ENV.CHA_API_URL}/readyz</code>.</li>
        <li><code>uv</code> {t("is on PATH (the server runs from backend/ with its own environment).")}</li>
        <li>{t("Role: CHA_MCP_ROLE picks the demo role (sre by default). With AUTH_MODE=oidc set CHA_MCP_TOKEN to a bearer token instead.")}</li>
      </ul>
      <h3>{t("Tools Claude gets")} <span className="count">{MCP_TOOLS.length}</span></h3>
      <p>{MCP_TOOLS.map((x) => <code key={x} className="tag">{x}</code>)}</p>
      <p className="muted"><small>{t("Try: \"List open SEV-1 incidents and summarise the agent's trajectory for the newest one.\"")}</small></p>
    </Fold>
  );
}

export function AgentPage({ incident }: { incident: string | null }) {
  const { t } = useSession();
  const inc = useQuery({ queryKey: [INCIDENTS], queryFn: () => getJson<{ items: InboxItem[] }>(INCIDENTS) });
  return (
    <>
      <PageHead title={t("AI agent")} sub={t("A load-bearing model, fenced by code: what it may see, say and cause.")} />
      <Pending<Rec> path="/agent/config" what={t("Agent configuration")} every={false}>
        {(c) => (
          <>
            <div className="kpis">
              <Kpi label={t("Primary model")} value={c.chain?.[0]?.model ?? t("none")} sub={c.chain?.[0] ? `${c.chain[0].provider} · ${c.chain[0].keys} ${t("keys rotating")}` : t("rules only")} kind={c.chain?.length ? "ok" : "watch"} />
              <Kpi label={t("Fallback chain")} value={`${Math.max(0, (c.chain?.length ?? 1) - 1)} + rules`} sub={(c.chain ?? []).slice(1).map((x: Rec) => x.model).join(" → ")} />
              <Kpi label={t("Default autonomy")} value={c.autonomy?.default} sub={`${t("operator cap")} ${c.autonomy?.max_operator_settable}`} />
              <Kpi label={t("Step budget")} value={c.budgets?.max_agent_steps} sub={`${c.budgets?.max_tokens} ${t("tokens")} · ${c.budgets?.max_wall_clock_seconds}s`} />
            </div>
            {c.forced_rules && <p className="panel warn">{t("CHABAGAN_REASONING=rules is set: the deterministic adapter is forced (labelled, not an AI demonstration).")}</p>}
            <div className="split even">
              <section className="panel"><h2>{t("Reasoning chain")}</h2>
                <ol className="chain">{(c.chain ?? []).map((x: Rec, i: number) => (
                  <li key={i}><strong>{x.model}</strong> <small className="muted">@ {x.provider}</small> <Badge kind="ok">{x.keys} {t("keys")}</Badge> <Badge kind="none">{x.response_format}</Badge>
                    <div className="muted"><small>{i === 0 ? t("primary: round-robin start key per call; 401/403/404/429/503 move to the next key; one retry on a bad sample") : t("tried only when every key of the provider above failed")}</small></div></li>))}
                  <li><strong>rules</strong> <Badge kind="RULES">{t("not an AI demonstration")}</Badge><div className="muted"><small>{c.fallback}</small></div></li></ol>
                <p className="muted"><small>{t("Keys stay server-side in .env; the UI and events only ever see model names and pool sizes.")}</small></p>
              </section>
              <section className="panel"><h2>{t("Guardrails enforced outside the model")}</h2>
                <ol className="layers-list">{(c.guard_layers ?? []).map((l: string) => <li key={l}>{l}</li>)}</ol>
                <p>{t("Every raw output is parsed, checked against the tool allowlist, the autonomy policy, the strict schema with run-scoped evidence IDs, and the budget. A rejected output is retried once with the reason, then the labelled rules fallback runs. The model never writes state: proposals go through the same commands and the 8-guard safety chain as a human.")}</p>
                <details className="sub"><summary>{t("Tool allowlist")}</summary>
                {Object.entries(c.tools ?? {}).map(([k, v]) => <p key={k}><strong>{k}</strong>: {(v as string[]).map((x) => <code key={x} className="tag">{x}</code>)}</p>)}</details>
              </section>
            </div>
          </>)}
      </Pending>
      <section className="panel"><h2>{t("Scenario R: model faults stopped by code")}</h2>
        <p>{t("The fault adapter replays the organizer's malformed JSON, invented evidence ID, out-of-policy action, autonomy raise and a plan repeated 5 times into the same validator. Open any incident → AI trajectory → Decision Diff to see every fault rejected by its named layer with 0 actions executed.")}</p>
      </section>
      <McpConnect />
      <Fold title={t("Recent incidents")} count={(inc.data?.data.items ?? []).slice(0, 20).length}>
        <ApiState error={inc.error} what={t("Incidents")} />
        <ul className="inline-list">{(inc.data?.data.items ?? []).slice(0, 20).map((i) => (
          <li key={i.incident_id}><a href={`#incidents/${i.incident_id}`}><code>{i.incident_id}</code></a> <Badge kind={i.status}>{i.status}</Badge> {i.cause?.change_ref && <code>{i.cause.change_ref}</code>}</li>))}</ul>
        {incident && <p>{t("Selected")}: <a href={`#incidents/${incident}`}>{incident}</a></p>}
      </Fold>
    </>
  );
}
