"""CHA-BAGAN as an MCP server (stdio), so any MCP-capable agent (Claude Code, Claude Desktop, Cursor, ...) can use it.

Every tool is a call to the real CHA HTTP API behind the load balancer; nothing is decided or stored here. The external
agent acts as the human identity configured below and is held to the same capability checks as the UI. Approve,
execute, PR review, closure, autonomy and the kill switch are deliberately NOT exposed: those stay with a human in the
CHA UI (R11, human closure).

Env: CHA_API_URL (default http://127.0.0.1:8080), CHA_MCP_USER (default mcp-agent), CHA_MCP_ROLE (default sre),
CHA_MCP_TOKEN (bearer token; required when the API runs with AUTH_MODE=oidc).
Run: `python -m ops.entrypoints.mcp_server` (JSON-RPC, one message per line, on stdin/stdout)."""

from __future__ import annotations

import json
import os
import sys
from typing import Any
from urllib.parse import quote

import httpx

MAX_TEXT = 60_000
READ = {"readOnlyHint": True, "destructiveHint": False, "openWorldHint": False}
STR, INT = {"type": "string"}, {"type": "integer"}
INSTRUCTIONS = (
    "CHA-BAGAN Ops AI: SRE incident platform. Use these tools to read incidents, the agent's reasoning trajectory, "
    "SLOs and platform health, and to start an investigation run. Approving plans, executing actions and closing "
    "incidents are human-only and must be done in the CHA UI; tell the user when that is the next step."
)

# name -> (method, path, description, properties, required, annotations)
TOOLS: dict[str, tuple[str, str, str, dict[str, Any], list[str], dict[str, bool]]] = {
    "platform_status": ("GET", "/platform/status", "API instance, store, telemetry and degraded state.", {}, [], READ),
    "list_datasets": ("GET", "/datasets", "Datasets an investigation run can load.", {}, [], READ),
    "list_incidents": (
        "GET",
        "/incidents",
        "List incidents, newest first; optional filters.",
        {"status": STR, "severity": STR, "service": STR, "limit": INT, "offset": INT},
        [],
        READ,
    ),
    "get_incident": (
        "GET",
        "/incidents/{incident_id}",
        "One incident: state, evidence, plans, actions.",
        {"incident_id": STR},
        ["incident_id"],
        READ,
    ),
    "get_trajectory": (
        "GET",
        "/incidents/{incident_id}/trajectory",
        "The agent's step-by-step reasoning and tool calls for an incident.",
        {"incident_id": STR},
        ["incident_id"],
        READ,
    ),
    "get_postmortem": (
        "GET",
        "/incidents/{incident_id}/postmortem",
        "Draft blameless postmortem (Markdown).",
        {"incident_id": STR},
        ["incident_id"],
        READ,
    ),
    "get_run": ("GET", "/runs/{run_id}", "Status of an investigation run.", {"run_id": STR}, ["run_id"], READ),
    "get_slo": ("GET", "/slo", "Effective SLO configuration and its version.", {}, [], READ),
    "start_investigation": (
        "POST",
        "/runs",
        (
            "Start a CHA investigation run on a dataset (see list_datasets). The worker's agent investigates and opens "
            "incidents; poll get_run. Creates records but changes no infrastructure."
        ),
        {"dataset": STR, "source": {"type": "string", "enum": ["fixture", "live"]}},
        ["dataset"],
        {"readOnlyHint": False, "destructiveHint": False, "idempotentHint": False, "openWorldHint": False},
    ),
}


def tool_list() -> list[dict[str, Any]]:
    return [
        {
            "name": name,
            "description": desc,
            "inputSchema": {"type": "object", "properties": props, "required": req, "additionalProperties": False},
            "annotations": ann,
        }
        for name, (_, _, desc, props, req, ann) in TOOLS.items()
    ]


def _headers() -> dict[str, str]:
    if token := os.environ.get("CHA_MCP_TOKEN"):
        return {"Authorization": f"Bearer {token}"}
    return {
        "X-Demo-User": os.environ.get("CHA_MCP_USER", "mcp-agent"),
        "X-Demo-Role": os.environ.get("CHA_MCP_ROLE", "sre"),
    }


def call(name: str, args: dict[str, Any], http: httpx.Client) -> tuple[str, bool]:
    method, path, _, props, required, _ = TOOLS[name]
    if extra := sorted(set(args) - set(props)):
        return f"unknown argument(s): {extra}", True
    if missing := [k for k in required if args.get(k) in (None, "")]:
        return f"missing required argument(s): {missing}", True
    args = dict(args)
    for key in props:  # path parameters are percent-encoded so an id can never reach another route
        if "{" + key + "}" in path:
            path = path.replace("{" + key + "}", quote(str(args.pop(key)), safe=""))
    try:
        if method == "GET":
            r = http.get(path, params={k: v for k, v in args.items() if v is not None})
        else:
            r = http.post(path, json=args)
    except httpx.HTTPError as exc:
        return f"CHA API unreachable at {http.base_url}: {type(exc).__name__}", True
    return r.text[:MAX_TEXT], r.status_code >= 400


def handle(msg: dict[str, Any], http: httpx.Client) -> dict[str, Any] | None:
    if "id" not in msg:
        return None  # notification
    mid, method, params = msg["id"], msg.get("method"), msg.get("params") or {}
    if method == "initialize":
        result: dict[str, Any] = {
            "protocolVersion": params.get("protocolVersion") or "2025-06-18",
            "capabilities": {"tools": {"listChanged": False}},
            "serverInfo": {"name": "cha-bagan-ops", "version": "1"},
            "instructions": INSTRUCTIONS,
        }
    elif method == "ping":
        result = {}
    elif method == "tools/list":
        result = {"tools": tool_list()}
    elif method == "tools/call":
        name, args = str(params.get("name")), params.get("arguments") or {}
        if name not in TOOLS or not isinstance(args, dict):
            return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32602, "message": f"unknown tool {name!r}"}}
        text, is_error = call(name, args, http)
        result = {"content": [{"type": "text", "text": text}], "isError": is_error}
    else:
        return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": f"method not found: {method}"}}
    return {"jsonrpc": "2.0", "id": mid, "result": result}


def main() -> None:
    base = os.environ.get("CHA_API_URL", "http://127.0.0.1:8080")
    with httpx.Client(base_url=base, headers=_headers(), timeout=30) as http:
        for line in sys.stdin:
            try:
                msg = json.loads(line)
            except json.JSONDecodeError:
                continue
            reply = handle(msg, http) if isinstance(msg, dict) else None
            if reply is not None:
                sys.stdout.write(json.dumps(reply) + "\n")
                sys.stdout.flush()


if __name__ == "__main__":
    main()
