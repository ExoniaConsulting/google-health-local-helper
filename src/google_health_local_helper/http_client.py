"""Allowlisted HTTPS client with timeouts, redirect refusal, and size guards."""

from __future__ import annotations

import json
import ssl
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Protocol
from urllib.parse import urlencode

from google_health_local_helper.allowlist import assert_redirect_allowed, assert_request_allowed
from google_health_local_helper.constants import HTTP_TIMEOUT_SECONDS, MAX_RESPONSE_BYTES
from google_health_local_helper.errors import AllowlistError, ApiError
from google_health_local_helper.redaction import redact_text


@dataclass
class HttpResponse:
    status: int
    headers: dict[str, str]
    body: bytes
    url: str

    def text(self) -> str:
        return self.body.decode("utf-8", errors="replace")

    def json(self) -> object:
        if not self.body:
            return {}
        try:
            return json.loads(self.body.decode("utf-8"))
        except json.JSONDecodeError as exc:
            raise ApiError("API response was not valid JSON.") from exc


class Transport(Protocol):
    def request(
        self,
        method: str,
        url: str,
        *,
        headers: dict[str, str] | None = None,
        body: bytes | None = None,
        timeout: float = HTTP_TIMEOUT_SECONDS,
    ) -> HttpResponse: ...


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):  # type: ignore[no-untyped-def]
        assert_redirect_allowed(newurl)
        raise AllowlistError("HTTP redirects are refused.")


class UrllibTransport:
    """stdlib HTTPS transport that never follows redirects."""

    def __init__(self) -> None:
        context = ssl.create_default_context()
        https_handler = urllib.request.HTTPSHandler(context=context)
        self._opener = urllib.request.build_opener(_NoRedirect, https_handler)

    def request(
        self,
        method: str,
        url: str,
        *,
        headers: dict[str, str] | None = None,
        body: bytes | None = None,
        timeout: float = HTTP_TIMEOUT_SECONDS,
    ) -> HttpResponse:
        assert_request_allowed(method, url)
        request = urllib.request.Request(url, data=body, method=method.upper())
        for key, value in (headers or {}).items():
            request.add_header(key, value)
        try:
            with self._opener.open(request, timeout=timeout) as response:
                raw = response.read(MAX_RESPONSE_BYTES + 1)
                if len(raw) > MAX_RESPONSE_BYTES:
                    raise ApiError("API response exceeded the maximum allowed size.")
                header_map = {k.lower(): v for k, v in response.headers.items()}
                return HttpResponse(
                    status=getattr(response, "status", 200),
                    headers=header_map,
                    body=raw,
                    url=url,
                )
        except AllowlistError:
            raise
        except urllib.error.HTTPError as exc:
            raw = exc.read(MAX_RESPONSE_BYTES + 1) if exc.fp else b""
            if len(raw) > MAX_RESPONSE_BYTES:
                raw = raw[:MAX_RESPONSE_BYTES]
            header_map = {k.lower(): v for k, v in (exc.headers.items() if exc.headers else [])}
            return HttpResponse(status=exc.code, headers=header_map, body=raw, url=url)
        except urllib.error.URLError as exc:
            raise ApiError("Network request failed.") from exc
        except TimeoutError as exc:
            raise ApiError("Network request timed out.") from exc


class HttpClient:
    """Public HTTP client that enforces the allowlist before every call."""

    def __init__(self, transport: Transport | None = None) -> None:
        self.transport = transport or UrllibTransport()

    def request(
        self,
        method: str,
        url: str,
        *,
        headers: dict[str, str] | None = None,
        body: bytes | None = None,
        timeout: float = HTTP_TIMEOUT_SECONDS,
    ) -> HttpResponse:
        assert_request_allowed(method, url)
        safe_headers = dict(headers or {})
        return self.transport.request(
            method,
            url,
            headers=safe_headers,
            body=body,
            timeout=timeout,
        )

    def get_json(self, url: str, *, access_token: str) -> object:
        response = self.request(
            "GET",
            url,
            headers={
                "Authorization": f"Bearer {access_token}",
                "Accept": "application/json",
            },
        )
        return _parse_api_response(response)

    def post_json(self, url: str, payload: dict, *, access_token: str) -> object:
        body = json.dumps(payload).encode("utf-8")
        response = self.request(
            "POST",
            url,
            headers={
                "Authorization": f"Bearer {access_token}",
                "Accept": "application/json",
                "Content-Type": "application/json",
            },
            body=body,
        )
        return _parse_api_response(response)

    def post_form(self, url: str, fields: dict[str, str]) -> HttpResponse:
        body = urlencode(fields).encode("utf-8")
        return self.request(
            "POST",
            url,
            headers={
                "Content-Type": "application/x-www-form-urlencoded",
                "Accept": "application/json",
            },
            body=body,
        )

    def get_bytes(self, url: str, *, access_token: str, accept: str) -> HttpResponse:
        response = self.request(
            "GET",
            url,
            headers={
                "Authorization": f"Bearer {access_token}",
                "Accept": accept,
            },
        )
        if response.status >= 400:
            raise ApiError(_safe_api_error(response), status=response.status)
        return response


def _parse_api_response(response: HttpResponse) -> object:
    if response.status >= 400:
        raise ApiError(_safe_api_error(response), status=response.status)
    if not response.body:
        return {}
    content_type = response.headers.get("content-type", "")
    if "json" in content_type or response.body[:1] in (b"{", b"["):
        return response.json()
    return {"raw": response.text()}


def _safe_api_error(response: HttpResponse) -> str:
    message = f"Google Health API request failed with HTTP {response.status}."
    try:
        payload = response.json()
    except ApiError:
        return message
    if isinstance(payload, dict):
        error = payload.get("error")
        if isinstance(error, dict):
            status = error.get("status") or error.get("code")
            reason = error.get("message")
            if status:
                message = f"Google Health API error {status}."
            if isinstance(reason, str) and reason:
                message = f"{message} {redact_text(reason)}"
        elif isinstance(error, str):
            message = f"{message} {redact_text(error)}"
    return redact_text(message)
