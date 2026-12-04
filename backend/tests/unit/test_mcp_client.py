"""MCP client adapter (roadmap #6): JSON-RPC over stdio (against the bundled demo server, a real subprocess) and over
streamable HTTP (JSON and SSE replies, session header), plus the toolbox's own checks: policy allowlist, server
annotations (a destructive tool is refused even when allowlisted) and argument checks against the server's schema."""

from __future__ import annotations

import json
import sys

import httpx
import pytest

from ops.adapters.mcp.client import HttpTransport, McpClient, McpError, StdioTransport
from ops.adapters.mcp.toolbox import McpToolbox

DEMO = [sys.executable, "-m", "ops.adapters.mcp.demo_server"]
SERVERS = {"catalog": {"transport": "stdio", "command": DEMO}}


def test_stdio_client_initializes_lists_and_calls_the_demo_server():
    with McpClient(StdioTransport(DEMO, timeout=20)) as c:
        info = c.initialize()
        assert info["serverInfo"]["name"] and info["protocolVersion"]
        names = {t["name"] for t in c.list_tools()}
        assert {"list_services", "get_service", "query_prometheus", "restart_pod"} <= names
        res = c.call_tool("get_service", {"name": "payments-api"})
        text = "".join(x["text"] for x in res["content"] if x["type"] == "text")
        assert "TEAM-PAYMENTS" in text and not res.get("isError")


def test_http_transport_handles_json_sse_and_the_session_header():
    seen: list[tuple[str, str | None]] = []

    def handler(req: httpx.Request) -> httpx.Response:
        msg = json.loads(req.content)
        seen.append((msg["method"], req.headers.get("mcp-session-id")))
        assert "text/event-stream" in req.headers["accept"]
        if msg["method"] == "initialize":
            body = {
                "jsonrpc": "2.0",
                "id": msg["id"],
                "result": {"protocolVersion": "2025-06-18", "serverInfo": {"name": "mock"}, "capabilities": {}},
            }
            return httpx.Response(200, json=body, headers={"Mcp-Session-Id": "s-1"})
        if "id" not in msg:
            return httpx.Response(202)
        result = {"tools": [{"name": "t", "inputSchema": {"type": "object"}}]}
        sse = f"event: message\ndata: {json.dumps({'jsonrpc': '2.0', 'id': msg['id'], 'result': result})}\n\n"
        return httpx.Response(200, text=sse, headers={"content-type": "text/event-stream"})

    t = HttpTransport("http://mcp.test/mcp", client=httpx.Client(transport=httpx.MockTransport(handler)))
    with McpClient(t) as c:
        c.initialize()
        assert [x["name"] for x in c.list_tools()] == ["t"]
    assert seen == [("initialize", None), ("notifications/initialized", "s-1"), ("tools/list", "s-1")]


def test_json_rpc_error_raises():
    def handler(req: httpx.Request) -> httpx.Response:
        msg = json.loads(req.content)
        return httpx.Response(200, json={"jsonrpc": "2.0", "id": msg["id"], "error": {"code": -32601, "message": "no"}})

    t = HttpTransport("http://mcp.test/mcp", client=httpx.Client(transport=httpx.MockTransport(handler)))
    with pytest.raises(McpError, match="-32601"):
        McpClient(t).initialize()


def test_toolbox_exposes_only_allowlisted_non_destructive_tools():
    allow = ["mcp:catalog:get_service", "mcp:catalog:restart_pod", "mcp:catalog:not_on_server", "query_logs"]
    box = McpToolbox(SERVERS, allow, timeout=20)
    specs = box.discover()
    assert set(specs) == {"mcp:catalog:get_service"}  # list_services not allowlisted; restart_pod destructive
    assert specs["mcp:catalog:get_service"] == {"params": {"name": "string"}, "required": ["name"]}
    why = " ".join(box.problems)
    assert "restart_pod" in why and "destructive" in why and "not_on_server" in why
    assert "TEAM-PAYMENTS" in box.call("mcp:catalog:get_service", {"name": "payments-api"})
    with pytest.raises(McpError, match="destructive"):
        box.call("mcp:catalog:restart_pod", {"pod": "x"})
    with pytest.raises(McpError, match="not in the policy allowlist"):
        box.call("mcp:catalog:list_services", {})


def test_toolbox_checks_arguments_against_the_server_schema():
    box = McpToolbox(SERVERS, ["mcp:catalog:get_service", "mcp:catalog:query_prometheus"], timeout=20)
    with pytest.raises(McpError, match="required"):
        box.call("mcp:catalog:get_service", {})
    with pytest.raises(McpError, match="unknown argument"):
        box.call("mcp:catalog:get_service", {"name": "payments-api", "extra": "1"})


def test_unreachable_server_is_a_reported_problem_not_a_crash():
    box = McpToolbox({"gone": {"transport": "stdio", "command": ["no-such-binary-xyz"]}}, ["mcp:gone:t"], timeout=5)
    assert box.discover() == {}
    assert box.problems and "gone" in box.problems[0]
