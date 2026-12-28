"""OAuth refresh, storage abstraction, config permissions, and secret-leak guards."""

from __future__ import annotations

import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from google_health_local_helper.cli import main
from google_health_local_helper.config import load_config, save_config
from google_health_local_helper.errors import AuthError, ConfigError, ScopeError, StorageError
from google_health_local_helper.http_client import HttpClient, HttpResponse
from google_health_local_helper.oauth import (
    authorization_status,
    import_client_secrets,
    refresh_access_token,
)
from google_health_local_helper.redaction import contains_secret_material, redact_obj, redact_text
from google_health_local_helper.storage import MacOSKeychainStore, MemorySecretStore, load_tokens, save_tokens
from tests.fakes import FakeTransport, authorized_store, json_response


class StorageAndConfigTests(unittest.TestCase):
    def test_memory_store_round_trip(self) -> None:
        store = MemorySecretStore()
        store.set("oauth-tokens", '{"refresh_token":"abc"}')
        self.assertIn("abc", store.get("oauth-tokens") or "")
        store.delete("oauth-tokens")
        self.assertIsNone(store.get("oauth-tokens"))

    def test_config_permissions_and_secret_rejection(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            config_dir = Path(tmp) / "cfg"
            save_config({"helper_version": "1.0.0", "client_imported": True}, config_dir)
            loaded = load_config(config_dir)
            self.assertEqual(loaded["helper_version"], "1.0.0")
            mode_dir = config_dir.stat().st_mode & 0o777
            mode_file = (config_dir / "config.json").stat().st_mode & 0o777
            self.assertEqual(mode_dir, 0o700)
            self.assertEqual(mode_file, 0o600)
            with self.assertRaises(ConfigError):
                save_config({"refresh_token": "nope"}, config_dir)

    def test_import_desktop_client(self) -> None:
        store = MemorySecretStore()
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "client.json"
            path.write_text(
                json.dumps(
                    {
                        "installed": {
                            "client_id": "id.apps.googleusercontent.com",
                            "client_secret": "desktop-secret",
                        }
                    }
                ),
                encoding="utf-8",
            )
            result = import_client_secrets(path, store)
            self.assertTrue(result["imported"])
            stored = json.loads(store.get("oauth-client") or "{}")
            self.assertEqual(stored["client_secret"], "desktop-secret")

    def test_config_temp_file_created_with_0600(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            config_dir = Path(tmp) / "cfg"
            save_config({"helper_version": "1.0.0"}, config_dir)
            tmp_path = config_dir / "config.json.tmp"
            self.assertFalse(tmp_path.exists())
            self.assertEqual((config_dir / "config.json").stat().st_mode & 0o777, 0o600)


class KeychainStoreTests(unittest.TestCase):
    def test_set_passes_secret_on_stdin_not_argv_and_does_not_delete_first(self) -> None:
        calls: list[tuple[list[str], dict]] = []

        def runner(args, **kwargs):
            calls.append((list(args), dict(kwargs)))
            return mock.Mock(returncode=0, stdout="", stderr="")

        store = MacOSKeychainStore(runner=runner)
        secret = "ya29.SUPER_SECRET_TOKEN_VALUE"
        with mock.patch.object(store, "available", return_value=True):
            store.set("oauth-tokens", secret)

        self.assertEqual(len(calls), 1)
        args, kwargs = calls[0]
        self.assertEqual(args, ["/usr/bin/security", "-i"])
        joined_argv = " ".join(args)
        self.assertNotIn(secret, joined_argv)
        self.assertNotIn("-w", args)
        stdin_payload = kwargs.get("input") or ""
        self.assertIn(secret.encode("utf-8").hex(), stdin_payload)
        self.assertIn("-U", stdin_payload)
        self.assertNotIn("delete-generic-password", stdin_payload)
        self.assertFalse(any("delete-generic-password" in call[0] for call in calls))

    def test_failed_update_does_not_delete_existing_secret(self) -> None:
        calls: list[list[str]] = []

        def runner(args, **kwargs):
            calls.append(list(args))
            return mock.Mock(returncode=1, stdout="", stderr="fail")

        store = MacOSKeychainStore(runner=runner)
        with mock.patch.object(store, "available", return_value=True):
            with self.assertRaises(StorageError):
                store.set("oauth-tokens", "1//REFRESH_TOKEN_VALUE")
        self.assertEqual(calls, [["/usr/bin/security", "-i"]])
        self.assertFalse(any("delete-generic-password" in arg for call in calls for arg in call))


class TokenRefreshTests(unittest.TestCase):
    def test_refresh_updates_access_token_and_keeps_refresh_token(self) -> None:
        store = authorized_store()

        def handler(method, url, headers, body):
            self.assertEqual(method, "POST")
            self.assertEqual(url, "https://oauth2.googleapis.com/token")
            return json_response(
                {
                    "access_token": "ya29.NEW_ACCESS",
                    "expires_in": 1800,
                    "scope": "https://www.googleapis.com/auth/googlehealth.sleep.readonly",
                    "token_type": "Bearer",
                }
            )

        http = HttpClient(FakeTransport(handler))
        refreshed = refresh_access_token(http, store)
        self.assertEqual(refreshed["access_token"], "ya29.NEW_ACCESS")
        self.assertEqual(refreshed["refresh_token"], "1//REFRESH_TOKEN_VALUE")
        saved = load_tokens(store)
        self.assertEqual(saved["access_token"], "ya29.NEW_ACCESS")

    def test_refresh_rejects_write_scopes_in_response(self) -> None:
        store = authorized_store()

        def handler(method, url, headers, body):
            return json_response(
                {
                    "access_token": "ya29.NEW_ACCESS",
                    "expires_in": 1800,
                    "scope": "https://www.googleapis.com/auth/googlehealth.sleep.writeonly",
                    "token_type": "Bearer",
                }
            )

        http = HttpClient(FakeTransport(handler))
        with self.assertRaises(AuthError):
            refresh_access_token(http, store)


class RedactionTests(unittest.TestCase):
    def test_redact_tokens_and_headers(self) -> None:
        text = "Authorization: Bearer ya29.SECRET TOKEN 1//REFRESH"
        redacted = redact_text(text)
        self.assertNotIn("ya29.SECRET", redacted)
        self.assertNotIn("1//REFRESH", redacted)
        payload = redact_obj(
            {
                "access_token": "ya29.SECRET",
                "nested": {"client_secret": "abc", "steps": 12},
            }
        )
        self.assertEqual(payload["access_token"], "[REDACTED]")
        self.assertEqual(payload["nested"]["client_secret"], "[REDACTED]")
        self.assertEqual(payload["nested"]["steps"], 12)

    def test_status_cli_does_not_leak_secrets(self) -> None:
        store = authorized_store()
        stdout = io.StringIO()
        stderr = io.StringIO()
        with mock.patch("sys.stdout", stdout), mock.patch("sys.stderr", stderr):
            code = main(["status"], store=store, http=HttpClient(FakeTransport()))
        self.assertEqual(code, 0)
        output = stdout.getvalue() + stderr.getvalue()
        self.assertFalse(
            contains_secret_material(
                output,
                ["ya29.ACCESS_TOKEN_VALUE", "1//REFRESH_TOKEN_VALUE", "super-secret-client"],
            )
        )
        self.assertNotIn("ya29.ACCESS_TOKEN_VALUE", output)
        self.assertNotIn("1//REFRESH_TOKEN_VALUE", output)
        parsed = json.loads(output)
        self.assertTrue(parsed["authorized"])
        self.assertNotIn("access_token", parsed)

    def test_authorization_status_omits_tokens(self) -> None:
        status = authorization_status(authorized_store())
        dumped = json.dumps(status)
        self.assertNotIn("ya29.", dumped)
        self.assertNotIn("1//", dumped)


if __name__ == "__main__":
    unittest.main()
