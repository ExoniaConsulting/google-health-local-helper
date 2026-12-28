"""JSON-RPC 2.0 MCP server over stdio with Content-Length framing."""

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
            message = self._read_message()
            if message is None:
                return
            response = self.handle_message(message)
            if response is not None:
                self._write_message(response)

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
            return {
                "jsonrpc": "2.0",
                "id": msg_id,
                "error": {
                    "code": -32000,
                    "message": redact_text(str(exc) or "Internal error"),
                },
            }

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

    def _read_message(self) -> dict[str, Any] | None:
        headers: dict[str, str] = {}
        while True:
            line = self.stdin.readline()
            if not line:
                return None
            if line in (b"\r\n", b"\n"):
                break
            decoded = line.decode("utf-8").strip()
            if ":" in decoded:
                key, value = decoded.split(":", 1)
                headers[key.strip().lower()] = value.strip()
        length = int(headers.get("content-length") or "0")
        if length <= 0:
            return None
        body = self.stdin.read(length)
        if not body:
            return None
        payload = json.loads(body.decode("utf-8"))
        if not isinstance(payload, dict):
            raise ValueError("MCP payload must be a JSON object.")
        return payload

    def _write_message(self, payload: dict[str, Any]) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        header = f"Content-Length: {len(body)}\r\n\r\n".encode("ascii")
        self.stdout.write(header + body)
        self.stdout.flush()


def run_stdio_server(store: SecretStore | None = None, http: HttpClient | None = None) -> None:
    McpServer(store=store, http=http).serve_forever()
