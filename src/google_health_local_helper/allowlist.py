"""Strict HTTPS host, method, and path allowlist."""

from __future__ import annotations

import re
from urllib.parse import urlparse

from google_health_local_helper.constants import HEALTH_HOST, OAUTH_HOST
from google_health_local_helper.errors import AllowlistError

_USER = r"me"
_DATA_TYPE = r"[a-z0-9]+(?:-[a-z0-9]+)*"
_POINT_ID = r"(?!\.\.?$)[A-Za-z0-9._-]{1,128}"
_DEVICE_ID = r"(?!\.\.?$)[A-Za-z0-9._-]{1,128}"

_GET_PATHS = (
    re.compile(rf"^/v4/users/{_USER}/(?:identity|profile|settings|irnProfile)$"),
    re.compile(rf"^/v4/users/{_USER}/pairedDevices$"),
    re.compile(rf"^/v4/users/{_USER}/pairedDevices/{_DEVICE_ID}$"),
    re.compile(rf"^/v4/users/{_USER}/dataTypes/{_DATA_TYPE}/dataPoints$"),
    re.compile(rf"^/v4/users/{_USER}/dataTypes/{_DATA_TYPE}/dataPoints:reconcile$"),
    re.compile(rf"^/v4/users/{_USER}/dataTypes/{_DATA_TYPE}/dataPoints/{_POINT_ID}$"),
    re.compile(
        rf"^/v4/users/{_USER}/dataTypes/exercise/dataPoints/{_POINT_ID}:exportExerciseTcx$"
    ),
)

_POST_HEALTH_PATHS = (
    re.compile(rf"^/v4/users/{_USER}/dataTypes/{_DATA_TYPE}/dataPoints:rollUp$"),
    re.compile(rf"^/v4/users/{_USER}/dataTypes/{_DATA_TYPE}/dataPoints:dailyRollUp$"),
)

_OAUTH_POST_PATHS = frozenset({"/token", "/revoke"})

_FORBIDDEN_PATH_MARKERS = (
    ":batchDelete",
    "/subscribers",
    "/subscriptions",
    "/v4beta/",
    "/shl/",
)


def assert_request_allowed(method: str, url: str) -> None:
    """Raise AllowlistError unless method+URL are on the read-only allowlist."""
    _assert_safe_url_text(url)
    parsed = urlparse(url)
    verb = method.upper()
    if parsed.scheme != "https":
        raise AllowlistError("Only HTTPS requests are allowed.")
    try:
        port = parsed.port
    except ValueError as exc:
        raise AllowlistError("URL port is malformed.") from exc
    if port not in (None, 443):
        raise AllowlistError("Only HTTPS port 443 is allowed.")
    if parsed.username or parsed.password:
        raise AllowlistError("Credentials in URLs are not allowed.")
    if parsed.fragment:
        raise AllowlistError("URL fragments are not allowed.")
    host = (parsed.hostname or "").lower()
    path = parsed.path or ""
    _assert_safe_path(path)
    if any(marker in path for marker in _FORBIDDEN_PATH_MARKERS):
        raise AllowlistError("Request path is not on the read-only allowlist.")
    if host == HEALTH_HOST:
        _assert_health(verb, path)
        return
    if host == OAUTH_HOST:
        _assert_oauth(verb, path)
        return
    raise AllowlistError("Request host is not on the allowlist.")


def _assert_safe_url_text(url: str) -> None:
    if not url or any(ord(ch) < 32 or ord(ch) == 127 for ch in url):
        raise AllowlistError("URL contains control characters.")


def _assert_safe_path(path: str) -> None:
    for segment in path.split("/"):
        if segment in {".", ".."}:
            raise AllowlistError("URL path must not contain '.' or '..' segments.")


def _assert_health(method: str, path: str) -> None:
    if method == "GET":
        if any(pattern.match(path) for pattern in _GET_PATHS):
            return
        raise AllowlistError("Health API GET path is not on the read-only allowlist.")
    if method == "POST":
        if any(pattern.match(path) for pattern in _POST_HEALTH_PATHS):
            return
        raise AllowlistError(
            "Health API POST is allowed only for read-only rollUp and dailyRollUp paths."
        )
    raise AllowlistError("Health API method is not allowed.")


def _assert_oauth(method: str, path: str) -> None:
    if method == "POST" and path in _OAUTH_POST_PATHS:
        return
    raise AllowlistError("OAuth path or method is not on the allowlist.")


def assert_redirect_allowed(url: str) -> None:
    """Refuse redirects to any host that is not already allowlisted."""
    _assert_safe_url_text(url)
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    try:
        port = parsed.port
    except ValueError as exc:
        raise AllowlistError("Refusing redirect to a non-allowlisted host.") from exc
    if parsed.scheme != "https" or port not in (None, 443) or host not in {HEALTH_HOST, OAUTH_HOST}:
        raise AllowlistError("Refusing redirect to a non-allowlisted host.")
