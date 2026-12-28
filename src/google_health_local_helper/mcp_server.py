"""JSON-RPC 2.0 MCP server over stdio with newline-delimited JSON framing."""

from __future__ import annotations

import json
import sys
from typing import Any, BinaryIO

from google_health_local_helper.api import HealthApi
from google_health_local_helper.http_client import HttpClient
from google_health_local_helper.redaction import redact_obj, redact_text
from google_health_local_helper.storage import SecretStore, default_store
from google_health_local_helper.tools import call_tool, tool_definitions
from google_health_local_helper.version import __version__

PROTOCOL_VERSION = "2024-11-05"
SERVER_NAME = "google-health-local-helper"
PARSE_ERROR = -32700
INVALID_REQUEST = -32600
MAX_MCP_LINE_BYTES = 1 * 1024 * 1024


class McpServer:
    def __init__(
        self,
        store: SecretStore | None = None,
        http: HttpClient | None = None,
        stdin: BinaryIO | None = None,
        stdout: BinaryIO | None = None,
    ) -> None:
        self.store = store or default_store()
        self.http = http or HttpClient()
        self.api = HealthApi(self.store, self.http)
        self.stdin = stdin or sys.stdin.buffer
        self.stdout = stdout or sys.stdout.buffer

    def serve_forever(self) -> None:
        while True:
            try:
                line = self._read_capped_line()
            except _LineTooLong:
                self._write_message(_error_response(None, INVALID_REQUEST, "Request too large"))
                continue
            if line is None:
                return
            if not line.strip():
                continue
            try:
                payload = json.loads(line.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                self._write_message(_error_response(None, PARSE_ERROR, "Parse error"))
                continue
            if not isinstance(payload, dict):
                self._write_message(_error_response(None, INVALID_REQUEST, "Invalid Request"))
                continue
            response = self.handle_message(payload)
            if response is not None:
                self._write_message(response)

    def _read_capped_line(self) -> bytes | None:
        line = self.stdin.readline(MAX_MCP_LINE_BYTES + 1)
        if not line:
            return None
        if len(line) > MAX_MCP_LINE_BYTES:
            if not line.endswith(b"\n"):
                self._drain_line()
            raise _LineTooLong
        return line

    def _drain_line(self) -> None:
        while True:
            chunk = self.stdin.readline(MAX_MCP_LINE_BYTES + 1)
            if not chunk or chunk.endswith(b"\n"):
                return

    def handle_message(self, message: dict[str, Any]) -> dict[str, Any] | None:
        method = message.get("method")
        msg_id = message.get("id")
        if method is None:
            return None
        if msg_id is None:
            # Notification such as notifications/initialized.
            return None
        try:
            result = self._dispatch(method, message.get("params") or {})
            return {"jsonrpc": "2.0", "id": msg_id, "result": redact_obj(result)}
        except Exception as exc:
            return _error_response(msg_id, -32000, redact_text(str(exc) or "Internal error"))

    def _dispatch(self, method: str, params: dict[str, Any]) -> Any:
        if method == "initialize":
            return {
                "protocolVersion": PROTOCOL_VERSION,
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": {"name": SERVER_NAME, "version": __version__},
            }
        if method == "ping":
            return {}
        if method == "tools/list":
            return {"tools": tool_definitions()}
        if method == "tools/call":
            name = params.get("name")
            if not isinstance(name, str):
                raise ValueError("tools/call requires a tool name.")
            arguments = params.get("arguments") or {}
            if not isinstance(arguments, dict):
                raise ValueError("tools/call arguments must be an object.")
            return call_tool(name, arguments, self.api, self.store)
        if method == "shutdown":
            return {}
        raise ValueError(f"Unsupported method: {method}")

    def _write_message(self, payload: dict[str, Any]) -> None:
        # MCP stdio requires one compact JSON-RPC message per newline-terminated line.
        body = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
        if "\n" in body or "\r" in body:
            body = json.dumps(
                _error_response(payload.get("id"), -32603, "Internal error"),
                ensure_ascii=True,
                separators=(",", ":"),
            )
        self.stdout.write(body.encode("utf-8") + b"\n")
        self.stdout.flush()


class _LineTooLong(Exception):
    """Raised when a stdio frame exceeds MAX_MCP_LINE_BYTES."""


def _error_response(msg_id: Any, code: int, message: str) -> dict[str, Any]:
    return {
        "jsonrpc": "2.0",
        "id": msg_id,
        "error": {"code": code, "message": message},
    }


def run_stdio_server(store: SecretStore | None = None, http: HttpClient | None = None) -> None:
    McpServer(store=store, http=http).serve_forever()
