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
from google_health_local_helper.scopes import REQUESTED_SCOPES
from google_health_local_helper.storage import (
    MacOSKeychainStore,
    MemorySecretStore,
    load_json,
    load_tokens,
    save_json,
    save_tokens,
)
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


class RecordingKeychainBackend:
    def __init__(self) -> None:
        self.data: dict[tuple[str, str], str] = {}
        self.ops: list[tuple[str, str]] = []
        self.fail_next_set = False

    def get(self, service: str, account: str) -> str | None:
        self.ops.append(("get", account))
        return self.data.get((service, account))

    def set(self, service: str, account: str, value: str) -> None:
        self.ops.append(("set", account))
        if self.fail_next_set:
            self.fail_next_set = False
            raise StorageError("Unable to store a secret in the macOS Keychain.")
        self.data[(service, account)] = value

    def delete(self, service: str, account: str) -> None:
        self.ops.append(("delete", account))
        self.data.pop((service, account), None)


class KeychainStoreTests(unittest.TestCase):
    def test_set_does_not_use_subprocess_or_delete_before_write(self) -> None:
        backend = RecordingKeychainBackend()
        store = MacOSKeychainStore(backend=backend)
        secret = "ya29.SUPER_SECRET_TOKEN_VALUE"
        store.set("oauth-tokens", secret)
        store.set("oauth-tokens", secret + "-updated")
        self.assertEqual(store.get("oauth-tokens"), secret + "-updated")
        self.assertEqual([op[0] for op in backend.ops], ["set", "set", "get"])
        self.assertFalse(any(op[0] == "delete" for op in backend.ops))

    def test_failed_update_does_not_delete_existing_secret(self) -> None:
        backend = RecordingKeychainBackend()
        store = MacOSKeychainStore(backend=backend)
        store.set("oauth-tokens", "1//REFRESH_TOKEN_VALUE")
        backend.fail_next_set = True
        with self.assertRaises(StorageError):
            store.set("oauth-tokens", "1//NEW_REFRESH_TOKEN")
        self.assertEqual(store.get("oauth-tokens"), "1//REFRESH_TOKEN_VALUE")
        self.assertFalse(any(op[0] == "delete" for op in backend.ops))

    def test_large_token_payload_round_trips_without_truncation(self) -> None:
        backend = RecordingKeychainBackend()
        store = MacOSKeychainStore(backend=backend)
        payload = {
            "access_token": "ya29." + ("A" * 3072),
            "refresh_token": "1//" + ("B" * 1024),
            "token_type": "Bearer",
            "expires_in": 3600,
            "expiry": 9_999_999_999,
            "scopes": list(REQUESTED_SCOPES),
        }
        save_json(store, "oauth-tokens", payload)
        raw = store.get("oauth-tokens") or ""
        self.assertGreaterEqual(len(raw.encode("utf-8")), 4096)
        self.assertTrue(raw.isascii())
        loaded = load_json(store, "oauth-tokens")
        self.assertEqual(loaded, payload)
        self.assertEqual(loaded["access_token"], payload["access_token"])
        self.assertEqual(len(loaded["scopes"]), 10)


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
