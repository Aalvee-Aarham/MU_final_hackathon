"""MCP servers as external read tools (implements the ExternalReadTools port).

A tool is offered to the agent only when all hold: it is named `mcp:<server>:<tool>` in policy.yaml tools.read (the
allowlist; nothing is implied), the configured server advertises it, and the server does not mark it destructive or
not-read-only (annotations can veto, never grant). Arguments are checked against the server's input schema and typed
from the model's string values. Server descriptions are never forwarded to the model: they are free text from outside.
"""

from __future__ import annotations

import os
import sys
from collections.abc import Iterable, Mapping
from typing import Any

from ops.adapters.mcp.client import HttpTransport, McpClient, McpError, StdioTransport

PREFIX = "mcp:"
MAX_TEXT = 4000
_TYPES = ("string", "integer", "number", "boolean")


def _connect(cfg: Mapping[str, Any], timeout: float) -> McpClient:
    if cfg.get("transport") == "http":
        headers = {h: os.environ.get(env, "") for h, env in (cfg.get("headers_env") or {}).items()}
        return McpClient(HttpTransport(str(cfg["url"]), headers=headers, timeout=timeout))
    command = [sys.executable if part == "{python}" else str(part) for part in cfg.get("command") or []]
    if not command:
        raise McpError("stdio server has no command")
    return McpClient(StdioTransport(command, timeout=timeout))


def _veto(spec: Mapping[str, Any]) -> str | None:
    ann = spec.get("annotations") or {}
    if ann.get("destructiveHint") is True:
        return "the server marks it destructive"
    if ann.get("readOnlyHint") is False:
        return "the server marks it not read-only"
    return None


def _params(schema: Mapping[str, Any] | None) -> dict[str, Any]:
    props = (schema or {}).get("properties") or {}
    return {
        "params": {k: (v.get("type") if v.get("type") in _TYPES else "string") for k, v in props.items()},
        "required": [k for k in (schema or {}).get("required") or [] if k in props],
    }


def _typed(spec: Mapping[str, Any], args: Mapping[str, Any]) -> dict[str, Any]:
    shape = _params(spec.get("inputSchema"))
    out: dict[str, Any] = {}
    for k, v in args.items():
        kind = shape["params"].get(k)
        if kind is None:
            raise McpError(f"unknown argument {k!r} for {spec['name']}")
        try:
            out[k] = (
                int(v)
                if kind == "integer"
                else float(v)
                if kind == "number"
                else str(v).lower() == "true"
                if kind == "boolean"
                else str(v)
            )
        except ValueError:
            raise McpError(f"argument {k!r} must be {kind}") from None
    missing = [k for k in shape["required"] if k not in out]
    if missing:
        raise McpError(f"required argument(s) missing for {spec['name']}: {missing}")
    return out


class McpToolbox:
    def __init__(self, servers: Mapping[str, Mapping[str, Any]], allow: Iterable[str], timeout: float = 10.0) -> None:
        self.servers, self.timeout = dict(servers), timeout
        self.allow = {n for n in allow if n.startswith(PREFIX)}
        self.problems: list[str] = []

    def _split(self, name: str) -> tuple[str, str]:
        _, server, tool = (name.split(":", 2) + ["", ""])[:3]
        return server, tool

    def _tools(self, server: str) -> dict[str, dict[str, Any]]:
        with _connect(self.servers[server], self.timeout) as c:
            c.initialize()
            return {t["name"]: t for t in c.list_tools() if isinstance(t, dict) and t.get("name")}

    def discover(self) -> dict[str, dict[str, Any]]:
        """Allowlisted, advertised, non-destructive tools -> argument shape (names and types only, no prose)."""
        self.problems = []
        specs: dict[str, dict[str, Any]] = {}
        for server in sorted({self._split(n)[0] for n in self.allow}):
            mine = sorted(n for n in self.allow if self._split(n)[0] == server)
            if server not in self.servers:
                self.problems.append(f"{server}: allowlisted but not configured in adapters.yaml mcp.servers")
                continue
            try:
                tools = self._tools(server)
            except (McpError, OSError, KeyError, ValueError) as exc:
                self.problems.append(f"{server}: unavailable ({str(exc)[:160]})")
                continue
            for name in mine:
                spec = tools.get(self._split(name)[1])
                why = "not advertised by the server" if spec is None else _veto(spec)
                if why:
                    self.problems.append(f"{name}: refused, {why}")
                else:
                    specs[name] = _params(spec.get("inputSchema"))
        return specs

    def call(self, name: str, args: Mapping[str, Any]) -> str:
        if name not in self.allow:
            raise McpError(f"{name} is not in the policy allowlist")
        server, tool = self._split(name)
        if server not in self.servers:
            raise McpError(f"server {server!r} is not configured")
        with _connect(self.servers[server], self.timeout) as c:
            c.initialize()
            spec = {t.get("name"): t for t in c.list_tools()}.get(tool)
            if spec is None:
                raise McpError(f"{name} is not advertised by the server")
            if why := _veto(spec):
                raise McpError(f"{name} refused: {why}")
            res = c.call_tool(tool, _typed(spec, args))
        parts = [
            str(x.get("text", "")) if x.get("type") == "text" else f"[{x.get('type')} content omitted]"
            for x in res.get("content") or []
            if isinstance(x, dict)
        ]
        text = "\n".join(parts)[:MAX_TEXT]
        return f"tool error: {text}" if res.get("isError") else text
