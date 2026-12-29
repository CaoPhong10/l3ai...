"""MCP Client implementations for `stdio` and `Streamable HTTP` transports.

Architectural role of MCP Client:
- Lives inside the MCP Host application and maintains a stateful **1:1 session**
  with a single MCP Server.
- Handles JSON-RPC 2.0 framing, `initialize` capability negotiation,
  `notifications/initialized`, session IDs, and discovery/invocation calls
  (`tools/*`, `resources/*`, `prompts/*`).
- Has ZERO direct knowledge of the LLM (Gemini/OpenAI/Claude).
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import requests

from src.t02_mcp_architecture.server import MCP_PROTOCOL_VERSION

PROJECT_ROOT = Path(__file__).resolve().parents[2]


class MCPProtocolError(RuntimeError):
    """Raised when an MCP JSON-RPC call fails at the protocol layer."""


@dataclass
class WireEvent:
    direction: str  # "-->" (client->server) | "<--" (server->client)
    transport: str  # "stdio" | "streamable-http"
    payload: dict[str, Any]
    metadata: dict[str, Any] = field(default_factory=dict)


class BaseMCPClient(ABC):
    """Stateful 1:1 MCP Client session."""

    transport_name: str = "base"

    def __init__(self, client_name: str = "l3ai-mcp-client", client_version: str = "1.0.0") -> None:
        self.client_name = client_name
        self.client_version = client_version
        self._next_id = 1
        self.server_info: dict[str, Any] = {}
        self.server_capabilities: dict[str, Any] = {}
        self.wire_log: list[WireEvent] = []
        self._initialized = False

    def _alloc_id(self) -> int:
        cur = self._next_id
        self._next_id += 1
        return cur

    @abstractmethod
    def _send_request(self, message: dict[str, Any]) -> dict[str, Any]:
        """Send a JSON-RPC request (with `id`) and return the parsed JSON-RPC response."""

    @abstractmethod
    def _send_notification(self, message: dict[str, Any]) -> None:
        """Send a JSON-RPC notification (no `id`, no response payload expected)."""

    @abstractmethod
    def close(self) -> None:
        """Tear down transport session / child process cleanly."""

    def __enter__(self) -> "BaseMCPClient":
        self.initialize()
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        self.close()

    # ------------------------------------------------------------------
    # Standard MCP Lifecycle & Primitive Methods
    # ------------------------------------------------------------------
    def initialize(self) -> dict[str, Any]:
        req = {
            "jsonrpc": "2.0",
            "id": self._alloc_id(),
            "method": "initialize",
            "params": {
                "protocolVersion": MCP_PROTOCOL_VERSION,
                "capabilities": {},
                "clientInfo": {"name": self.client_name, "version": self.client_version},
            },
        }
        resp = self._checked_call(req)
        self.server_info = resp.get("serverInfo", {})
        self.server_capabilities = resp.get("capabilities", {})
        self._send_notification({"jsonrpc": "2.0", "method": "notifications/initialized"})
        self._initialized = True
        return resp

    def list_tools(self) -> list[dict[str, Any]]:
        res = self._checked_call(
            {"jsonrpc": "2.0", "id": self._alloc_id(), "method": "tools/list", "params": {}}
        )
        return res.get("tools", [])

    def call_tool(self, name: str, arguments: dict[str, Any] | None = None) -> dict[str, Any]:
        return self._checked_call(
            {
                "jsonrpc": "2.0",
                "id": self._alloc_id(),
                "method": "tools/call",
                "params": {"name": name, "arguments": arguments or {}},
            }
        )

    def list_resources(self) -> list[dict[str, Any]]:
        res = self._checked_call(
            {"jsonrpc": "2.0", "id": self._alloc_id(), "method": "resources/list", "params": {}}
        )
        return res.get("resources", [])

    def read_resource(self, uri: str) -> list[dict[str, Any]]:
        res = self._checked_call(
            {
                "jsonrpc": "2.0",
                "id": self._alloc_id(),
                "method": "resources/read",
                "params": {"uri": uri},
            }
        )
        return res.get("contents", [])

    def list_prompts(self) -> list[dict[str, Any]]:
        res = self._checked_call(
            {"jsonrpc": "2.0", "id": self._alloc_id(), "method": "prompts/list", "params": {}}
        )
        return res.get("prompts", [])

    def get_prompt(self, name: str, arguments: dict[str, str] | None = None) -> dict[str, Any]:
        return self._checked_call(
            {
                "jsonrpc": "2.0",
                "id": self._alloc_id(),
                "method": "prompts/get",
                "params": {"name": name, "arguments": arguments or {}},
            }
        )

    def _checked_call(self, req: dict[str, Any]) -> dict[str, Any]:
        resp = self._send_request(req)
        if "error" in resp:
            err = resp["error"]
            raise MCPProtocolError(f"MCP error ({err.get('code')}): {err.get('message')}")
        return resp.get("result", {})


class StdioMCPClient(BaseMCPClient):
    """MCP Client that spawns a local MCP Server child process over stdin/stdout."""

    transport_name = "stdio"

    def __init__(
        self,
        command: list[str] | None = None,
        cwd: Path = PROJECT_ROOT,
    ) -> None:
        super().__init__()
        self.command = command or [
            sys.executable,
            "-m",
            "src.t02_mcp_architecture.server",
            "--transport",
            "stdio",
        ]
        env = dict(os.environ)
        env["PYTHONIOENCODING"] = "utf-8"
        existing_pp = env.get("PYTHONPATH", "")
        env["PYTHONPATH"] = f"{cwd}{os.pathsep}{existing_pp}" if existing_pp else str(cwd)

        self._proc = subprocess.Popen(
            self.command,
            cwd=str(cwd),
            env=env,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            bufsize=1,
        )

    def initialize(self) -> dict[str, Any]:
        req = {
            "jsonrpc": "2.0",
            "id": self._alloc_id(),
            "method": "initialize",
            "params": {
                "protocolVersion": MCP_PROTOCOL_VERSION,
                "capabilities": {},
                "clientInfo": {"name": self.client_name, "version": self.client_version},
            },
        }
        resp = self._checked_call(req)
        self.server_info = resp.get("serverInfo", {})
        self.server_capabilities = resp.get("capabilities", {})
        self._send_notification({"jsonrpc": "2.0", "method": "notifications/initialized"})
        self._initialized = True
        return resp

    def _send_request(self, message: dict[str, Any]) -> dict[str, Any]:
        assert self._proc.stdin is not None and self._proc.stdout is not None
        self.wire_log.append(WireEvent("-->", self.transport_name, message))
        self._proc.stdin.write(json.dumps(message, ensure_ascii=False) + "\n")
        self._proc.stdin.flush()

        raw_line = self._proc.stdout.readline()
        if not raw_line:
            stderr_tail = self._proc.stderr.read() if self._proc.stderr else ""
            raise MCPProtocolError(
                f"MCP stdio server closed stdout unexpectedly. stderr: {stderr_tail[:400]}"
            )
        parsed = json.loads(raw_line)
        self.wire_log.append(WireEvent("<--", self.transport_name, parsed))
        return parsed

    def _send_notification(self, message: dict[str, Any]) -> None:
        assert self._proc.stdin is not None
        self.wire_log.append(WireEvent("-->", self.transport_name, message))
        self._proc.stdin.write(json.dumps(message, ensure_ascii=False) + "\n")
        self._proc.stdin.flush()

    def close(self) -> None:
        if self._proc.poll() is None:
            if self._proc.stdin:
                self._proc.stdin.close()
            try:
                self._proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                self._proc.terminate()
                self._proc.wait(timeout=2)
        if self._proc.stdout:
            self._proc.stdout.close()
        if self._proc.stderr:
            self._proc.stderr.close()


class StreamableHTTPMCPClient(BaseMCPClient):
    """MCP Client speaking Streamable HTTP (`POST /mcp` + `Mcp-Session-Id`)."""

    transport_name = "streamable-http"

    def __init__(self, endpoint_url: str, timeout_seconds: int = 15) -> None:
        super().__init__()
        self.endpoint_url = endpoint_url
        self.timeout_seconds = timeout_seconds
        self.session_id: str | None = None
        self._http = requests.Session()
        # Bypass environment proxy settings for reliable localhost / direct MCP traffic
        self._http.trust_env = False

    def initialize(self) -> dict[str, Any]:
        req = {
            "jsonrpc": "2.0",
            "id": self._alloc_id(),
            "method": "initialize",
            "params": {
                "protocolVersion": MCP_PROTOCOL_VERSION,
                "capabilities": {},
                "clientInfo": {"name": self.client_name, "version": self.client_version},
            },
        }
        resp = self._checked_call(req)
        self.server_info = resp.get("serverInfo", {})
        self.server_capabilities = resp.get("capabilities", {})
        self._send_notification({"jsonrpc": "2.0", "method": "notifications/initialized"})
        self._initialized = True
        return resp

    def _headers(self) -> dict[str, str]:
        h = {
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
        }
        if self.session_id:
            h["Mcp-Session-Id"] = self.session_id
        return h

    def _send_request(self, message: dict[str, Any]) -> dict[str, Any]:
        self.wire_log.append(
            WireEvent("-->", self.transport_name, message, {"session_id": self.session_id})
        )
        resp = self._http.post(
            self.endpoint_url,
            headers=self._headers(),
            json=message,
            timeout=self.timeout_seconds,
        )
        if resp.status_code >= 400:
            raise MCPProtocolError(
                f"Streamable HTTP error ({resp.status_code}): {resp.text[:400]}"
            )
        new_sid = resp.headers.get("Mcp-Session-Id")
        if new_sid:
            self.session_id = new_sid
        parsed = resp.json()
        self.wire_log.append(
            WireEvent("<--", self.transport_name, parsed, {"session_id": self.session_id})
        )
        return parsed

    def _send_notification(self, message: dict[str, Any]) -> None:
        self.wire_log.append(
            WireEvent("-->", self.transport_name, message, {"session_id": self.session_id})
        )
        resp = self._http.post(
            self.endpoint_url,
            headers=self._headers(),
            json=message,
            timeout=self.timeout_seconds,
        )
        if resp.status_code >= 400:
            raise MCPProtocolError(
                f"Streamable HTTP notification error ({resp.status_code}): {resp.text[:400]}"
            )

    def close(self) -> None:
        if self.session_id:
            try:
                self._http.delete(
                    self.endpoint_url,
                    headers=self._headers(),
                    timeout=3,
                )
            except requests.RequestException:
                pass
        self._http.close()
