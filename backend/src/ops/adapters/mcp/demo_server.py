"""Local demo MCP server (stdio), labelled: it stands in for a Grafana or Kubernetes MCP server so the demo shows the
agent reading an external source over the real protocol. Tools: the service catalog (config/topology.yaml), a PromQL
instant query against the configured Prometheus, and `restart_pod`, a destructive tool the client must refuse.

Run: `uv run python -m ops.adapters.mcp.demo_server` (speaks JSON-RPC on stdin/stdout)."""

from __future__ import annotations

import json
import sys
from typing import Any

import httpx

from ops.adapters import config_yaml

READ_ONLY = {"readOnlyHint": True, "openWorldHint": False}
TOOLS = [
    {
        "name": "list_services",
        "description": "List services in the catalog with owner team.",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
        "annotations": READ_ONLY,
    },
    {
        "name": "get_service",
        "description": "Owner, callers, callees and replica count of one service.",
        "inputSchema": {
            "type": "object",
            "properties": {"name": {"type": "string"}},
            "required": ["name"],
            "additionalProperties": False,
        },
        "annotations": READ_ONLY,
    },
    {
        "name": "query_prometheus",
        "description": "PromQL instant query against the configured Prometheus (live stack only).",
        "inputSchema": {
            "type": "object",
            "properties": {"query": {"type": "string"}, "time": {"type": "string"}},
            "required": ["query"],
            "additionalProperties": False,
        },
        "annotations": READ_ONLY,
    },
    {
        "name": "restart_pod",
        "description": "Restart a pod (write). Present so the demo shows the client refusing destructive tools.",
        "inputSchema": {"type": "object", "properties": {"pod": {"type": "string"}}, "required": ["pod"]},
        "annotations": {"readOnlyHint": False, "destructiveHint": True},
    },
]


def _catalog() -> dict[str, Any]:
    topo = config_yaml.load("topology")
    edges = [tuple(e) for e in topo.get("edges") or []]
    return {
        s["id"]: {
            "owner": s.get("owner"),
            "edge_path": bool(s.get("edge_path")),
            "replicas": s.get("replicas", "unknown"),
            "callers": sorted(a for a, b in edges if b == s["id"]),
            "callees": sorted(b for a, b in edges if a == s["id"]),
        }
        for s in topo.get("services") or []
    }


def _call(name: str, args: dict[str, Any]) -> tuple[str, bool]:
    if name == "list_services":
        return json.dumps({k: v["owner"] for k, v in _catalog().items()}), False
    if name == "get_service":
        svc = _catalog().get(str(args.get("name")))
        return (json.dumps(svc), False) if svc else (f"unknown service {args.get('name')!r}", True)
    if name == "query_prometheus":
        base = str((config_yaml.load("adapters").get("endpoints") or {}).get("prometheus", ""))
        params = {"query": str(args.get("query"))} | ({"time": str(args["time"])} if args.get("time") else {})
        try:
            r = httpx.get(f"{base}/api/v1/query", params=params, timeout=5)
            return r.text[:3500], r.status_code >= 400
        except httpx.HTTPError as exc:
            return f"prometheus unavailable at {base}: {type(exc).__name__}", True
    if name == "restart_pod":
        return "demo server: restart_pod is never executed here", True
    raise KeyError(name)


def handle(msg: dict[str, Any]) -> dict[str, Any] | None:
    if "id" not in msg:
        return None  # notification
    mid, method, params = msg["id"], msg.get("method"), msg.get("params") or {}
    if method == "initialize":
        result: dict[str, Any] = {
            "protocolVersion": params.get("protocolVersion") or "2025-06-18",
            "capabilities": {"tools": {"listChanged": False}},
            "serverInfo": {"name": "cha-bagan-demo-catalog", "version": "1"},
        }
    elif method == "ping":
        result = {}
    elif method == "tools/list":
        result = {"tools": TOOLS}
    elif method == "tools/call":
        try:
            text, is_error = _call(str(params.get("name")), dict(params.get("arguments") or {}))
        except KeyError:
            return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32602, "message": "unknown tool"}}
        result = {"content": [{"type": "text", "text": text}], "isError": is_error}
    else:
        return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": f"method not found: {method}"}}
    return {"jsonrpc": "2.0", "id": mid, "result": result}


def main() -> None:
    for line in sys.stdin:
        try:
            msg = json.loads(line)
        except json.JSONDecodeError:
            continue
        reply = handle(msg) if isinstance(msg, dict) else None
        if reply is not None:
            sys.stdout.write(json.dumps(reply) + "\n")
            sys.stdout.flush()


if __name__ == "__main__":
    main()
