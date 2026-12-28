"""Scope allowlist and HTTP host/method/path allowlist tests."""

from __future__ import annotations

import unittest

from google_health_local_helper.allowlist import assert_redirect_allowed, assert_request_allowed
from google_health_local_helper.errors import AllowlistError, ScopeError
from google_health_local_helper.http_client import HttpClient
from google_health_local_helper.scopes import (
    OWNER_READONLY_SCOPES,
    REQUESTED_SCOPES,
    assert_scopes_allowed,
)
from tests.fakes import FakeTransport, json_response


class ScopeAllowlistTests(unittest.TestCase):
    def test_owner_scopes_are_accepted(self) -> None:
        allowed = assert_scopes_allowed(OWNER_READONLY_SCOPES, context="test")
        self.assertEqual(len(allowed), 9)

    def test_requested_scopes_include_settings(self) -> None:
        allowed = assert_scopes_allowed(REQUESTED_SCOPES, context="test")
        self.assertIn(
            "https://www.googleapis.com/auth/googlehealth.settings.readonly",
            allowed,
        )

    def test_write_scope_rejected(self) -> None:
        with self.assertRaises(ScopeError):
            assert_scopes_allowed(
                ["https://www.googleapis.com/auth/googlehealth.sleep.writeonly"],
                context="auth",
            )

    def test_unknown_scope_rejected(self) -> None:
        with self.assertRaises(ScopeError):
            assert_scopes_allowed(
                ["https://www.googleapis.com/auth/googlehealth.unknown.readonly"],
                context="auth",
            )

    def test_cloud_platform_rejected(self) -> None:
        with self.assertRaises(ScopeError):
            assert_scopes_allowed(
                ["https://www.googleapis.com/auth/cloud-platform"],
                context="refresh",
            )


class HttpAllowlistTests(unittest.TestCase):
    def test_allows_readonly_gets(self) -> None:
        assert_request_allowed("GET", "https://health.googleapis.com/v4/users/me/profile")
        assert_request_allowed(
            "GET",
            "https://health.googleapis.com/v4/users/me/dataTypes/steps/dataPoints?pageSize=10",
        )
        assert_request_allowed(
            "GET",
            "https://health.googleapis.com/v4/users/me/dataTypes/sleep/dataPoints:reconcile",
        )
        assert_request_allowed(
            "GET",
            "https://health.googleapis.com/v4/users/me/dataTypes/exercise/dataPoints/123:exportExerciseTcx?alt=media",
        )

    def test_allows_readonly_rollup_posts(self) -> None:
        assert_request_allowed(
            "POST",
            "https://health.googleapis.com/v4/users/me/dataTypes/steps/dataPoints:dailyRollUp",
        )
        assert_request_allowed(
            "POST",
            "https://health.googleapis.com/v4/users/me/dataTypes/heart-rate/dataPoints:rollUp",
        )
        assert_request_allowed("POST", "https://oauth2.googleapis.com/token")
        assert_request_allowed("POST", "https://oauth2.googleapis.com/revoke")

    def test_rejects_http_and_foreign_hosts(self) -> None:
        with self.assertRaises(AllowlistError):
            assert_request_allowed("GET", "http://health.googleapis.com/v4/users/me/profile")
        with self.assertRaises(AllowlistError):
            assert_request_allowed("GET", "https://evil.example/v4/users/me/profile")
        with self.assertRaises(AllowlistError):
            assert_redirect_allowed("https://evil.example/steal")

    def test_rejects_write_methods_and_paths(self) -> None:
        with self.assertRaises(AllowlistError):
            assert_request_allowed(
                "POST",
                "https://health.googleapis.com/v4/users/me/dataTypes/weight/dataPoints",
            )
        with self.assertRaises(AllowlistError):
            assert_request_allowed(
                "PATCH",
                "https://health.googleapis.com/v4/users/me/profile",
            )
        with self.assertRaises(AllowlistError):
            assert_request_allowed(
                "POST",
                "https://health.googleapis.com/v4/users/me/dataTypes/weight/dataPoints:batchDelete",
            )
        with self.assertRaises(AllowlistError):
            assert_request_allowed(
                "GET",
                "https://health.googleapis.com/v4beta/users/me/dataTypes/steps/dataPoints",
            )
        with self.assertRaises(AllowlistError):
            assert_request_allowed("DELETE", "https://oauth2.googleapis.com/token")

    def test_rejects_dot_segments_numeric_users_ports_and_control_chars(self) -> None:
        with self.assertRaises(AllowlistError):
            assert_request_allowed(
                "GET",
                "https://health.googleapis.com/v4/users/me/dataTypes/steps/dataPoints/..",
            )
        with self.assertRaises(AllowlistError):
            assert_request_allowed(
                "GET",
                "https://health.googleapis.com/v4/users/me/dataTypes/steps/dataPoints/.",
            )
        with self.assertRaises(AllowlistError):
            assert_request_allowed(
                "GET",
                "https://health.googleapis.com/v4/users/1234567890/profile",
            )
        with self.assertRaises(AllowlistError):
            assert_request_allowed(
                "GET",
                "https://health.googleapis.com:444/v4/users/me/profile",
            )
        with self.assertRaises(AllowlistError):
            assert_request_allowed(
                "GET",
                "https://health.googleapis.com/v4/users/me/profile\n",
            )
        with self.assertRaises(AllowlistError):
            assert_request_allowed(
                "GET",
                "https://health.googleapis.com:abc/v4/users/me/profile",
            )
        assert_request_allowed(
            "GET",
            "https://health.googleapis.com:443/v4/users/me/profile",
        )

    def test_http_client_enforces_allowlist_before_transport(self) -> None:
        transport = FakeTransport(lambda *args: json_response({"ok": True}))
        client = HttpClient(transport)
        with self.assertRaises(AllowlistError):
            client.get_json("https://example.com/secret", access_token="ya29.TOKEN")
        self.assertEqual(transport.calls, [])
        client.get_json(
            "https://health.googleapis.com/v4/users/me/identity",
            access_token="ya29.TOKEN",
        )
        self.assertEqual(len(transport.calls), 1)
        self.assertEqual(transport.calls[0]["method"], "GET")


if __name__ == "__main__":
    unittest.main()
