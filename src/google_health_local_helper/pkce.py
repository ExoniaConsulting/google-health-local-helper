"""PKCE S256 helpers and OAuth state generation."""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets


def generate_code_verifier(length: int = 64) -> str:
    if length < 43 or length > 128:
        raise ValueError("PKCE code verifier length must be between 43 and 128.")
    # token_urlsafe uses unreserved characters compatible with RFC 7636.
    verifier = secrets.token_urlsafe(length)
    if len(verifier) < 43:
        verifier = (verifier + secrets.token_urlsafe(43))[:64]
    return verifier[:128]


def code_challenge_s256(verifier: str) -> str:
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    return base64.urlsafe_b64encode(digest).decode("ascii").rstrip("=")


def generate_state() -> str:
    return secrets.token_urlsafe(32)


def states_match(expected: str, received: str | None) -> bool:
    if not expected or not received:
        return False
    try:
        expected_bytes = expected.encode("utf-8")
        received_bytes = received.encode("utf-8")
    except UnicodeEncodeError:
        return False
    return hmac.compare_digest(
        hashlib.sha256(expected_bytes).digest(),
        hashlib.sha256(received_bytes).digest(),
    )
