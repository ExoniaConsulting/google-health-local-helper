"""Ephemeral 127.0.0.1-only OAuth callback listener."""

from __future__ import annotations

import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from google_health_local_helper.constants import LOOPBACK_CALLBACK_PATH, LOOPBACK_HOST
from google_health_local_helper.errors import AuthError
from google_health_local_helper.pkce import states_match

SUCCESS_HTML = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>Google Health helper</title></head>
<body>
<p>Authorization complete. You can close this tab and return to the terminal.</p>
</body></html>
"""

ERROR_HTML = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>Google Health helper</title></head>
<body>
<p>Authorization failed. Return to the terminal for details.</p>
</body></html>
"""

LOOPBACK_HANDLER_TIMEOUT_SECONDS = 10


def sanitize_oauth_error(value: str | None) -> str:
    """Strip control, escape, and newline characters from an OAuth error code."""
    if not value:
        return "unknown_error"
    cleaned = "".join(ch for ch in value if ch.isprintable() and ch not in "\r\n\t")
    cleaned = cleaned.replace("\x1b", "")
    return (cleaned[:200] or "unknown_error")


class LoopbackResult:
    def __init__(self) -> None:
        self.code: str | None = None
        self.error: str | None = None
        self.state: str | None = None
        self.event = threading.Event()


class LoopbackServer:
    """One-shot loopback HTTP server bound exclusively to 127.0.0.1."""

    def __init__(self, expected_state: str, host: str = LOOPBACK_HOST) -> None:
        if host != LOOPBACK_HOST:
            raise AuthError("OAuth loopback listener must bind to 127.0.0.1 only.")
        self.expected_state = expected_state
        self.result = LoopbackResult()
        handler = _make_handler(self)
        self._httpd = ThreadingHTTPServer((LOOPBACK_HOST, 0), handler)
        self.port = int(self._httpd.server_address[1])
        self.redirect_uri = f"http://{LOOPBACK_HOST}:{self.port}{LOOPBACK_CALLBACK_PATH}"
        self._thread = threading.Thread(target=self._httpd.serve_forever, name="oauth-loopback", daemon=True)
        self._stopped = False

    def start(self) -> None:
        self._thread.start()

    def wait(self, timeout: float) -> LoopbackResult:
        finished = self.result.event.wait(timeout)
        self.shutdown()
        if not finished:
            raise AuthError("Timed out waiting for the OAuth callback.")
        if self.result.error:
            raise AuthError(
                f"OAuth callback returned an error: {sanitize_oauth_error(self.result.error)}"
            )
        if not states_match(self.expected_state, self.result.state):
            raise AuthError("OAuth state mismatch. Authorization was rejected.")
        if not self.result.code:
            raise AuthError("OAuth callback did not include an authorization code.")
        return self.result

    def shutdown(self) -> None:
        if self._stopped:
            return
        self._stopped = True
        try:
            self._httpd.shutdown()
        except Exception:
            pass
        try:
            self._httpd.server_close()
        except Exception:
            pass
        if self._thread.is_alive():
            self._thread.join(timeout=2)


def _make_handler(server: LoopbackServer) -> type[BaseHTTPRequestHandler]:
    class CallbackHandler(BaseHTTPRequestHandler):
        timeout = LOOPBACK_HANDLER_TIMEOUT_SECONDS

        def setup(self) -> None:
            super().setup()
            self.connection.settimeout(LOOPBACK_HANDLER_TIMEOUT_SECONDS)

        def do_GET(self) -> None:  # noqa: N802
            parsed = urlparse(self.path)
            if parsed.path != LOOPBACK_CALLBACK_PATH:
                self._write(404, ERROR_HTML)
                return
            query = parse_qs(parsed.query)
            error = (query.get("error") or [None])[0]
            state = (query.get("state") or [None])[0]
            code = (query.get("code") or [None])[0]
            # Ignore stray or forged callbacks so they cannot abort the real wait.
            if not states_match(server.expected_state, state):
                self._write(400, ERROR_HTML)
                return
            server.result.state = state
            if error:
                server.result.error = sanitize_oauth_error(error)
                self._write(400, ERROR_HTML)
                server.result.event.set()
                return
            server.result.code = code
            self._write(200, SUCCESS_HTML)
            server.result.event.set()

        def log_message(self, format: str, *args: object) -> None:  # noqa: A003
            return

        def _write(self, status: int, html: str) -> None:
            body = html.encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

    return CallbackHandler
