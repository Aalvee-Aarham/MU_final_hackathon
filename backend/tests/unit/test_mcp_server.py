"""CHA as an MCP server: protocol handshake, tool listing, calls mapped onto the real HTTP API with the configured
identity, argument checks, path-parameter encoding, and that human-only commands are not offered at all."""

from __future__ import annotations

import json

import httpx

from ops.entrypoints import mcp_server as srv

seen: list[httpx.Request] = []


def _api(req: httpx.Request) -> httpx.Response:
    seen.append(req)
    if req.url.path == "/runs":
        return httpx.Response(202, json={"run_id": "r-1", "body": json.loads(req.content)})
    if req.url.path.startswith("/incidents/missing"):
        return httpx.Response(404, json={"error": "NOT_FOUND"})
    return httpx.Response(200, json={"path": req.url.raw_path.decode(), "role": req.headers.get("x-demo-role")})


def _rpc(method: str, params: dict | None = None) -> dict:
    http = httpx.Client(base_url="http://cha.test", headers=srv._headers(), transport=httpx.MockTransport(_api))
    reply = srv.handle({"jsonrpc": "2.0", "id": 7, "method": method, "params": params or {}}, http)
    assert reply is not None and reply["id"] == 7
    return reply


def _text(reply: dict) -> tuple[str, bool]:
    res = reply["result"]
    return res["content"][0]["text"], res["isError"]


def test_initialize_and_tools_list():
    info = _rpc("initialize", {"protocolVersion": "2025-06-18"})["result"]
    assert info["serverInfo"]["name"] == "cha-bagan-ops" and "human-only" in info["instructions"]
    tools = {t["name"]: t for t in _rpc("tools/list")["result"]["tools"]}
    assert {"list_incidents", "get_incident", "get_trajectory", "start_investigation"} <= set(tools)
    assert not {"approve", "execute", "close", "kill_switch"} & set(tools)  # human-only stays in the UI
    assert tools["get_incident"]["annotations"]["readOnlyHint"] is True
    assert tools["start_investigation"]["annotations"]["destructiveHint"] is False
    assert srv.handle({"jsonrpc": "2.0", "method": "notifications/initialized"}, None) is None  # type: ignore[arg-type]


def test_calls_hit_the_api_with_identity_and_encoded_ids():
    text, err = _text(_rpc("tools/call", {"name": "get_incident", "arguments": {"incident_id": "../control"}}))
    body = json.loads(text)
    assert not err and body["path"] == "/incidents/..%2Fcontrol" and body["role"] == "sre"
    text, err = _text(_rpc("tools/call", {"name": "start_investigation", "arguments": {"dataset": "corrected/A"}}))
    assert not err and json.loads(text)["body"] == {"dataset": "corrected/A"}
    assert seen[-1].method == "POST"
    _, err = _text(_rpc("tools/call", {"name": "get_incident", "arguments": {"incident_id": "missing"}}))
    assert err  # an HTTP error is reported as a tool error, never as success


def test_bad_arguments_and_unknown_tools():
    text, err = _text(_rpc("tools/call", {"name": "get_incident", "arguments": {}}))
    assert err and "missing" in text
    text, err = _text(_rpc("tools/call", {"name": "list_incidents", "arguments": {"sql": "x"}}))
    assert err and "unknown argument" in text
    assert _rpc("tools/call", {"name": "approve", "arguments": {}})["error"]["code"] == -32602
    assert _rpc("resources/list")["error"]["code"] == -32601
