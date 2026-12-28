"""PKCE, state, and loopback callback tests."""

from __future__ import annotations

import threading
import unittest
import urllib.error
import urllib.request

from google_health_local_helper.errors import AuthError
from google_health_local_helper.loopback import LoopbackServer, sanitize_oauth_error
from google_health_local_helper.oauth import build_authorization_url
from google_health_local_helper.pkce import (
    code_challenge_s256,
    generate_code_verifier,
    generate_state,
    states_match,
)


class PkceTests(unittest.TestCase):
    def test_verifier_length_and_s256_challenge(self) -> None:
        verifier = generate_code_verifier()
        self.assertGreaterEqual(len(verifier), 43)
        self.assertLessEqual(len(verifier), 128)
        challenge = code_challenge_s256(verifier)
        self.assertNotEqual(challenge, verifier)
        self.assertNotIn("=", challenge)
        self.assertEqual(challenge, code_challenge_s256(verifier))

    def test_known_s256_vector(self) -> None:
        # RFC 7636 appendix B.
        verifier = "dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXk"
        self.assertEqual(
            code_challenge_s256(verifier),
            "E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM",
        )

    def test_state_compare(self) -> None:
        state = generate_state()
        self.assertTrue(states_match(state, state))
        self.assertFalse(states_match(state, "other"))
        self.assertFalse(states_match(state, None))

    def test_non_ascii_state_does_not_raise(self) -> None:
        self.assertFalse(states_match("expected-state", "stäte-mismatch"))
        self.assertTrue(states_match("café-state", "café-state"))
        self.assertFalse(states_match("café-state", "cafe-state"))

    def test_authorization_url_contains_pkce_and_state(self) -> None:
        url = build_authorization_url(
            client_id="abc.apps.googleusercontent.com",
            redirect_uri="http://127.0.0.1:54321/callback",
            state="csrf-state",
            code_challenge="challenge",
        )
        self.assertIn("code_challenge_method=S256", url)
        self.assertIn("state=csrf-state", url)
        self.assertIn("access_type=offline", url)
        self.assertIn("127.0.0.1", url)
        self.assertNotIn("writeonly", url)


class LoopbackTests(unittest.TestCase):
    def test_successful_callback(self) -> None:
        server = LoopbackServer(expected_state="abc123")
        server.start()
        try:
            url = f"{server.redirect_uri}?code=auth-code&state=abc123"
            with urllib.request.urlopen(url, timeout=2) as response:
                self.assertEqual(response.status, 200)
            result = server.wait(timeout=2)
            self.assertEqual(result.code, "auth-code")
        finally:
            server.shutdown()

    def test_state_mismatch_is_ignored_until_timeout(self) -> None:
        server = LoopbackServer(expected_state="expected")
        server.start()
        try:
            url = f"{server.redirect_uri}?code=auth-code&state=wrong"
            with self.assertRaises(urllib.error.HTTPError):
                urllib.request.urlopen(url, timeout=2)
            self.assertFalse(server.result.event.is_set())
            with self.assertRaises(AuthError):
                server.wait(timeout=0.3)
        finally:
            server.shutdown()

    def test_stray_bad_state_then_valid_callback(self) -> None:
        server = LoopbackServer(expected_state="expected")
        server.start()
        try:
            with self.assertRaises(urllib.error.HTTPError):
                urllib.request.urlopen(
                    f"{server.redirect_uri}?code=stolen&state=wrong",
                    timeout=2,
                )
            self.assertFalse(server.result.event.is_set())
            with urllib.request.urlopen(
                f"{server.redirect_uri}?code=auth-code&state=expected",
                timeout=2,
            ) as response:
                self.assertEqual(response.status, 200)
            result = server.wait(timeout=2)
            self.assertEqual(result.code, "auth-code")
        finally:
            server.shutdown()

    def test_oauth_error_sanitization(self) -> None:
        dirty = "access_denied\n\x1b[31mforged\r\n"
        cleaned = sanitize_oauth_error(dirty)
        self.assertNotIn("\n", cleaned)
        self.assertNotIn("\r", cleaned)
        self.assertNotIn("\x1b", cleaned)
        self.assertTrue(cleaned.startswith("access_denied"))

        server = LoopbackServer(expected_state="expected")
        server.start()
        try:
            url = (
                f"{server.redirect_uri}?error=access_denied%0A%1Bforged&state=expected"
            )
            with self.assertRaises(urllib.error.HTTPError):
                urllib.request.urlopen(url, timeout=2)
            with self.assertRaises(AuthError) as raised:
                server.wait(timeout=2)
            message = str(raised.exception)
            self.assertNotIn("\n", message)
            self.assertNotIn("\x1b", message)
            self.assertIn("access_denied", message)
        finally:
            server.shutdown()

    def test_timeout(self) -> None:
        server = LoopbackServer(expected_state="abc")
        server.start()
        try:
            with self.assertRaises(AuthError):
                server.wait(timeout=0.2)
        finally:
            server.shutdown()

    def test_bind_host_must_be_loopback(self) -> None:
        with self.assertRaises(AuthError):
            LoopbackServer(expected_state="abc", host="0.0.0.0")

    def test_unknown_path_does_not_complete(self) -> None:
        server = LoopbackServer(expected_state="abc")
        server.start()
        try:
            with self.assertRaises(urllib.error.HTTPError):
                urllib.request.urlopen(f"http://127.0.0.1:{server.port}/not-callback", timeout=2)
            self.assertFalse(server.result.event.is_set())
        finally:
            server.shutdown()


if __name__ == "__main__":
    unittest.main()
