"""Minimal MCP client: initialize, tools/list (paged) and tools/call over stdio or streamable HTTP (JSON or SSE replies,
Mcp-Session-Id echoed). Only the client half the agent needs; no sampling, roots or resources.
ponytail: one connection per call (spawn/handshake each time); keep a pooled session if call latency starts to matter."""

from __future__ import annotations

import itertools
import json
import os
import queue
import subprocess
import threading
from typing import Any, Self

import httpx

PROTOCOL_VERSION = "2025-06-18"
CLIENT_INFO = {"name": "cha-bagan-ops", "version": "1"}


class McpError(Exception):
    """A transport failure, a JSON-RPC error, or a refusal by the toolbox."""


class StdioTransport:
    """Newline-delimited JSON-RPC on a child process's stdin/stdout; stderr is drained and discarded."""

    def __init__(self, command: list[str], env: dict[str, str] | None = None, timeout: float = 10.0) -> None:
        self.command, self.timeout = command, timeout
        try:
            self.proc = subprocess.Popen(
                command,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                env={**os.environ, **(env or {})},
                text=True,
                encoding="utf-8",
                bufsize=1,
            )
        except OSError as exc:
            raise McpError(f"cannot start {command[0]!r}: {exc}") from exc
        self.lines: queue.Queue[str | None] = queue.Queue()
        threading.Thread(target=self._read, daemon=True, name="mcp-stdio").start()

    def _read(self) -> None:
        assert self.proc.stdout is not None
        for line in self.proc.stdout:
            self.lines.put(line)
        self.lines.put(None)

    def _send(self, msg: dict[str, Any]) -> None:
        assert self.proc.stdin is not None
        try:
            self.proc.stdin.write(json.dumps(msg) + "\n")
            self.proc.stdin.flush()
        except OSError as exc:
            raise McpError(f"server {self.command[0]!r} closed its input: {exc}") from exc

    def notify(self, msg: dict[str, Any]) -> None:
        self._send(msg)

    def request(self, msg: dict[str, Any]) -> dict[str, Any]:
        self._send(msg)
        while True:
            try:
                line = self.lines.get(timeout=self.timeout)
            except queue.Empty:
                raise McpError(f"no reply to {msg['method']} within {self.timeout:g} s") from None
            if line is None:
                raise McpError(f"server {self.command[0]!r} exited (code {self.proc.poll()})")
            try:
                reply = json.loads(line)
            except json.JSONDecodeError:
                continue  # a stray log line on stdout is not a protocol message
            if isinstance(reply, dict) and reply.get("id") == msg["id"]:
                return reply

    def close(self) -> None:
        try:
            if self.proc.stdin:
                self.proc.stdin.close()
            self.proc.wait(timeout=2)
        except (OSError, subprocess.TimeoutExpired):
            self.proc.kill()


class HttpTransport:
    """Streamable HTTP: every message is a POST; a reply is JSON or an SSE stream holding the response."""

    def __init__(
        self,
        url: str,
        headers: dict[str, str] | None = None,
        timeout: float = 10.0,
        client: httpx.Client | None = None,
    ) -> None:
        self.url, self.session = url, None
        self.http = client or httpx.Client(timeout=timeout)
        self.headers = {"Accept": "application/json, text/event-stream", **(headers or {})}

    def _post(self, msg: dict[str, Any]) -> httpx.Response:
        h = dict(self.headers, **({"Mcp-Session-Id": self.session} if self.session else {}))
        if msg.get("method") != "initialize":
            h["MCP-Protocol-Version"] = PROTOCOL_VERSION
        try:
            r = self.http.post(self.url, json=msg, headers=h)
        except httpx.HTTPError as exc:
            raise McpError(f"{type(exc).__name__} talking to {self.url}") from exc
        if r.status_code >= 400:
            raise McpError(f"HTTP {r.status_code} from {self.url}")
        self.session = r.headers.get("mcp-session-id") or self.session
        return r

    def notify(self, msg: dict[str, Any]) -> None:
        self._post(msg)

    def request(self, msg: dict[str, Any]) -> dict[str, Any]:
        r = self._post(msg)
        if "text/event-stream" not in r.headers.get("content-type", ""):
            return r.json()
        for line in r.text.splitlines():
            if line.startswith("data:"):
                reply = json.loads(line[5:].strip() or "null")
                if isinstance(reply, dict) and reply.get("id") == msg["id"]:
                    return reply
        raise McpError(f"no reply to {msg['method']} in the event stream")

    def close(self) -> None:
        self.http.close()


class McpClient:
    def __init__(self, transport: StdioTransport | HttpTransport) -> None:
        self.t, self.ids = transport, itertools.count(1)

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *exc: object) -> None:
        self.t.close()

    def _call(self, method: str, params: dict[str, Any]) -> dict[str, Any]:
        reply = self.t.request({"jsonrpc": "2.0", "id": next(self.ids), "method": method, "params": params})
        if "error" in reply:
            err = reply["error"] or {}
            raise McpError(f"{method}: JSON-RPC error {err.get('code')}: {str(err.get('message'))[:200]}")
        return reply.get("result") or {}

    def initialize(self) -> dict[str, Any]:
        info = self._call(
            "initialize", {"protocolVersion": PROTOCOL_VERSION, "capabilities": {}, "clientInfo": CLIENT_INFO}
        )
        self.t.notify({"jsonrpc": "2.0", "method": "notifications/initialized"})
        return info

    def list_tools(self) -> list[dict[str, Any]]:
        tools: list[dict[str, Any]] = []
        cursor = None
        for _ in range(20):  # bounded paging
            page = self._call("tools/list", {"cursor": cursor} if cursor else {})
            tools += page.get("tools") or []
            cursor = page.get("nextCursor")
            if not cursor:
                break
        return tools

    def call_tool(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        return self._call("tools/call", {"name": name, "arguments": arguments})
