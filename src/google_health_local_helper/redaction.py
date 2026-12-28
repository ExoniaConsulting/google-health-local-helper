"""Secret redaction for logs, errors, CLI, and MCP responses."""

from __future__ import annotations

import json
import re
from typing import Any

REDACTED = "[REDACTED]"

_SENSITIVE_KEYS = frozenset(
    {
        "access_token",
        "refresh_token",
        "id_token",
        "client_secret",
        "client_id",
        "authorization",
        "code",
        "code_verifier",
        "code_challenge",
        "token",
        "password",
        "secret",
    }
)

_BEARER_RE = re.compile(r"(?i)(bearer\s+)[A-Za-z0-9._\-+/=]+")
_AUTH_HEADER_RE = re.compile(r"(?i)(authorization\s*[:=]\s*)(\S+)")
_YA29_RE = re.compile(r"ya29\.[A-Za-z0-9._\-]+")
_REFRESH_RE = re.compile(r"1//[A-Za-z0-9._\-]+")
_QUERY_SECRET_RE = re.compile(
    r"(?i)((?:access_token|refresh_token|client_secret|code|code_verifier)=)([^&\s]+)"
)


def redact_text(value: str) -> str:
    """Return a copy of *value* with token-like material replaced."""
    if not value:
        return value
    redacted = _BEARER_RE.sub(r"\1" + REDACTED, value)
    redacted = _AUTH_HEADER_RE.sub(r"\1" + REDACTED, redacted)
    redacted = _YA29_RE.sub(REDACTED, redacted)
    redacted = _REFRESH_RE.sub(REDACTED, redacted)
    redacted = _QUERY_SECRET_RE.sub(r"\1" + REDACTED, redacted)
    return redacted


def redact_obj(value: Any) -> Any:
    """Recursively redact sensitive keys and token-like strings."""
    if isinstance(value, dict):
        out: dict[str, Any] = {}
        for key, item in value.items():
            if str(key).lower() in _SENSITIVE_KEYS:
                out[key] = REDACTED
            else:
                out[key] = redact_obj(item)
        return out
    if isinstance(value, list):
        return [redact_obj(item) for item in value]
    if isinstance(value, tuple):
        return tuple(redact_obj(item) for item in value)
    if isinstance(value, str):
        return redact_text(value)
    return value


def safe_json(value: Any) -> str:
    """Serialize *value* after redaction."""
    return json.dumps(redact_obj(value), ensure_ascii=False, separators=(",", ":"))


def contains_secret_material(text: str, secrets: list[str]) -> bool:
    """Return True if any known secret appears in *text*."""
    if not text:
        return False
    for secret in secrets:
        if secret and secret in text:
            return True
    lowered = text.lower()
    if "authorization:" in lowered and REDACTED.lower() not in lowered:
        if "bearer " in lowered:
            return True
    return False
