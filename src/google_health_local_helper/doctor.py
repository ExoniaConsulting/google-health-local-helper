"""Local environment checks that never print secrets."""

from __future__ import annotations

import os
import platform
import sys
from pathlib import Path

from google_health_local_helper.allowlist import assert_request_allowed
from google_health_local_helper.config import default_config_dir, ensure_config_dir, load_config
from google_health_local_helper.constants import HEALTH_BASE, OAUTH_TOKEN_URL
from google_health_local_helper.errors import AllowlistError, HelperError
from google_health_local_helper.oauth import authorization_status
from google_health_local_helper.scopes import REQUESTED_SCOPES, assert_scopes_allowed
from google_health_local_helper.storage import MacOSKeychainStore, SecretStore
from google_health_local_helper.version import __version__


def run_doctor(store: SecretStore, config_dir: Path | None = None) -> dict:
    checks: list[dict] = []

    def add(name: str, ok: bool, detail: str) -> None:
        checks.append({"name": name, "ok": ok, "detail": detail})

    add("python_version", sys.version_info >= (3, 12), f"Python {platform.python_version()}")
    add("helper_version", True, __version__)
    add("platform", True, platform.system())

    keychain = MacOSKeychainStore()
    if platform.system() == "Darwin":
        add(
            "macos_keychain",
            keychain.available(),
            "Security.framework Keychain available" if keychain.available() else "Security.framework Keychain missing",
        )
    else:
        add("macos_keychain", True, "Skipped on non-macOS; production installs require Darwin Keychain.")

    try:
        directory = ensure_config_dir(config_dir or default_config_dir())
        mode = directory.stat().st_mode & 0o777
        add("config_dir_mode", mode == 0o700, f"{directory} mode {oct(mode)}")
        load_config(directory)
        add("config_file", True, "config.json is absent or valid")
    except HelperError as exc:
        add("config_dir_mode", False, exc.message)

    try:
        assert_scopes_allowed(REQUESTED_SCOPES, context="doctor")
        add("scope_allowlist", True, f"{len(REQUESTED_SCOPES)} read-only scopes configured")
    except HelperError as exc:
        add("scope_allowlist", False, exc.message)

    try:
        assert_request_allowed("GET", f"{HEALTH_BASE}/users/me/profile")
        assert_request_allowed("POST", f"{HEALTH_BASE}/users/me/dataTypes/steps/dataPoints:dailyRollUp")
        assert_request_allowed("POST", OAUTH_TOKEN_URL)
        blocked = False
        try:
            assert_request_allowed("POST", f"{HEALTH_BASE}/users/me/dataTypes/weight/dataPoints")
        except AllowlistError:
            blocked = True
        add("http_allowlist", blocked, "Read paths allowed; write create path rejected")
    except AllowlistError as exc:
        add("http_allowlist", False, exc.message)

    status = authorization_status(store)
    add("client_imported", bool(status["client_imported"]), "Desktop OAuth client present in secret store" if status["client_imported"] else "Run auth --client-secrets")
    add("authorized", bool(status["authorized"]), "Refresh token present" if status["authorized"] else "Not authorized")

    # Confirm secret environment variables are not required.
    add("no_env_tokens", not os.environ.get("GOOGLE_HEALTH_ACCESS_TOKEN"), "Tokens are not read from the environment")

    ok = all(item["ok"] for item in checks)
    return {"ok": ok, "checks": checks, "status": status}
