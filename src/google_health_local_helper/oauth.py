"""OAuth 2.0 Desktop + PKCE flow, token refresh, and revoke."""

from __future__ import annotations

import json
import time
import webbrowser
from pathlib import Path
from typing import Callable
from urllib.parse import urlencode

from google_health_local_helper.constants import (
    OAUTH_AUTH_URL,
    OAUTH_REVOKE_URL,
    OAUTH_TIMEOUT_SECONDS,
    OAUTH_TOKEN_URL,
)
from google_health_local_helper.errors import AuthError, ScopeError
from google_health_local_helper.http_client import HttpClient
from google_health_local_helper.loopback import LoopbackServer
from google_health_local_helper.pkce import (
    code_challenge_s256,
    generate_code_verifier,
    generate_state,
)
from google_health_local_helper.redaction import redact_text
from google_health_local_helper.scopes import (
    assert_scopes_allowed,
    parse_scope_string,
    requested_scope_string,
)
from google_health_local_helper.storage import (
    SecretStore,
    clear_tokens,
    load_client,
    load_tokens,
    save_client,
    save_tokens,
)

BrowserOpener = Callable[[str], bool]


def import_client_secrets(path: Path, store: SecretStore) -> dict:
    """Import a Desktop OAuth client JSON file into the secret store."""
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise AuthError("Unable to read the OAuth client secrets file.") from exc
    installed = payload.get("installed") or payload.get("web")
    if not isinstance(installed, dict):
        raise AuthError(
            "OAuth client file must contain an 'installed' Desktop client object."
        )
    if "web" in payload and "installed" not in payload:
        raise AuthError("Create a Desktop app OAuth client, not a Web client.")
    client_id = installed.get("client_id")
    client_secret = installed.get("client_secret")
    if not isinstance(client_id, str) or not client_id.strip():
        raise AuthError("OAuth client file is missing client_id.")
    if not isinstance(client_secret, str) or not client_secret.strip():
        raise AuthError("OAuth client file is missing client_secret.")
    save_client(store, client_id.strip(), client_secret.strip())
    return {"client_id_suffix": client_id.strip()[-12:], "imported": True}


def build_authorization_url(
    *,
    client_id: str,
    redirect_uri: str,
    state: str,
    code_challenge: str,
    scopes: str | None = None,
) -> str:
    scope_value = scopes or requested_scope_string()
    assert_scopes_allowed(parse_scope_string(scope_value), context="auth")
    if not redirect_uri.startswith("http://127.0.0.1:"):
        raise AuthError("OAuth redirect URI must use http://127.0.0.1.")
    query = urlencode(
        {
            "client_id": client_id,
            "redirect_uri": redirect_uri,
            "response_type": "code",
            "scope": scope_value,
            "state": state,
            "code_challenge": code_challenge,
            "code_challenge_method": "S256",
            "access_type": "offline",
            "prompt": "consent",
            "include_granted_scopes": "false",
        }
    )
    return f"{OAUTH_AUTH_URL}?{query}"


def exchange_code(
    http: HttpClient,
    *,
    client_id: str,
    client_secret: str,
    code: str,
    code_verifier: str,
    redirect_uri: str,
) -> dict:
    response = http.post_form(
        OAUTH_TOKEN_URL,
        {
            "client_id": client_id,
            "client_secret": client_secret,
            "code": code,
            "code_verifier": code_verifier,
            "grant_type": "authorization_code",
            "redirect_uri": redirect_uri,
        },
    )
    return _parse_token_response(response.status, response.body, require_refresh=True)


def refresh_access_token(http: HttpClient, store: SecretStore) -> dict:
    client = load_client(store)
    tokens = load_tokens(store)
    if not client or not tokens:
        raise AuthError("Not authorized. Run `google-health-local-helper auth` first.")
    refresh_token = tokens.get("refresh_token")
    if not refresh_token:
        raise AuthError("No refresh token is stored. Re-run authorization.")
    assert_scopes_allowed(tokens.get("scopes") or [], context="refresh")
    response = http.post_form(
        OAUTH_TOKEN_URL,
        {
            "client_id": client["client_id"],
            "client_secret": client["client_secret"],
            "refresh_token": refresh_token,
            "grant_type": "refresh_token",
        },
    )
    refreshed = _parse_token_response(response.status, response.body, require_refresh=False)
    if not refreshed.get("refresh_token"):
        refreshed["refresh_token"] = refresh_token
    if not refreshed.get("scopes"):
        refreshed["scopes"] = tokens.get("scopes") or []
    assert_scopes_allowed(refreshed["scopes"], context="refresh")
    save_tokens(store, refreshed)
    return refreshed


def get_valid_tokens(http: HttpClient, store: SecretStore, *, skew_seconds: int = 60) -> dict:
    tokens = load_tokens(store)
    if not tokens:
        raise AuthError("Not authorized. Run `google-health-local-helper auth` first.")
    assert_scopes_allowed(tokens.get("scopes") or [], context="token load")
    expiry = float(tokens.get("expiry") or 0)
    if expiry - skew_seconds <= time.time():
        return refresh_access_token(http, store)
    return tokens


def run_auth_flow(
    store: SecretStore,
    http: HttpClient,
    *,
    open_browser: bool = True,
    timeout: float = OAUTH_TIMEOUT_SECONDS,
    browser_opener: BrowserOpener | None = None,
    printer: Callable[[str], None] | None = None,
) -> dict:
    client = load_client(store)
    if not client:
        raise AuthError(
            "No Desktop OAuth client is stored. Pass --client-secrets to import one."
        )
    verifier = generate_code_verifier()
    challenge = code_challenge_s256(verifier)
    state = generate_state()
    loopback = LoopbackServer(expected_state=state)
    loopback.start()
    try:
        auth_url = build_authorization_url(
            client_id=client["client_id"],
            redirect_uri=loopback.redirect_uri,
            state=state,
            code_challenge=challenge,
        )
        emit = printer or (lambda _msg: None)
        emit("Open this URL to authorize read-only Google Health access:")
        emit(auth_url)
        if open_browser:
            opener = browser_opener or webbrowser.open
            opener(auth_url)
        result = loopback.wait(timeout)
        tokens = exchange_code(
            http,
            client_id=client["client_id"],
            client_secret=client["client_secret"],
            code=result.code or "",
            code_verifier=verifier,
            redirect_uri=loopback.redirect_uri,
        )
        save_tokens(store, tokens)
        return {
            "authorized": True,
            "scopes": tokens.get("scopes") or [],
            "expires_in": tokens.get("expires_in"),
        }
    finally:
        loopback.shutdown()


def revoke_tokens(http: HttpClient, store: SecretStore) -> dict:
    tokens = load_tokens(store)
    revoked = False
    if tokens:
        token = tokens.get("refresh_token") or tokens.get("access_token")
        if token:
            response = http.post_form(OAUTH_REVOKE_URL, {"token": token})
            revoked = response.status in {200, 400}
    clear_tokens(store)
    return {"revoked": revoked, "tokens_cleared": True}


def authorization_status(store: SecretStore) -> dict:
    client = load_client(store)
    tokens = load_tokens(store)
    granted = list(tokens.get("scopes") or []) if tokens else []
    expiry = tokens.get("expiry") if tokens else None
    return {
        "client_imported": bool(client),
        "authorized": bool(tokens and tokens.get("refresh_token")),
        "has_access_token": bool(tokens and tokens.get("access_token")),
        "expires_at_unix": expiry,
        "granted_scopes": granted,
        "requested_scopes": parse_scope_string(requested_scope_string()),
    }


def _parse_token_response(status: int, body: bytes, *, require_refresh: bool) -> dict:
    try:
        payload = json.loads(body.decode("utf-8") or "{}")
    except json.JSONDecodeError as exc:
        raise AuthError("Token endpoint returned invalid JSON.") from exc
    if not isinstance(payload, dict):
        raise AuthError("Token endpoint returned an unexpected payload.")
    if status >= 400 or payload.get("error"):
        error = payload.get("error") or f"http_{status}"
        description = payload.get("error_description") or ""
        raise AuthError(redact_text(f"Token request failed: {error} {description}".strip()))
    access_token = payload.get("access_token")
    if not isinstance(access_token, str) or not access_token:
        raise AuthError("Token response did not include an access token.")
    refresh_token = payload.get("refresh_token")
    if require_refresh and (not isinstance(refresh_token, str) or not refresh_token):
        raise AuthError(
            "Token response did not include a refresh token. Re-run auth with consent."
        )
    granted = parse_scope_string(payload.get("scope"))
    if granted:
        try:
            granted = assert_scopes_allowed(granted, context="token response")
        except ScopeError as exc:
            raise AuthError(str(exc)) from exc
    else:
        granted = parse_scope_string(requested_scope_string())
    expires_in = int(payload.get("expires_in") or 3600)
    record = {
        "access_token": access_token,
        "refresh_token": refresh_token if isinstance(refresh_token, str) else None,
        "token_type": payload.get("token_type") or "Bearer",
        "expires_in": expires_in,
        "expiry": time.time() + expires_in,
        "scopes": granted,
    }
    return record
