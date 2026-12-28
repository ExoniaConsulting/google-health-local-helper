"""CLI commands that must not launch a browser or touch the network."""

from __future__ import annotations

import io
import json
import unittest
from unittest import mock

from google_health_local_helper.cli import main
from google_health_local_helper.doctor import run_doctor
from google_health_local_helper.http_client import HttpClient
from google_health_local_helper.storage import MemorySecretStore
from tests.fakes import FakeTransport, authorized_store


class CliTests(unittest.TestCase):
    def test_version(self) -> None:
        stdout = io.StringIO()
        with mock.patch("sys.stdout", stdout):
            code = main(["version"], store=MemorySecretStore(), http=HttpClient(FakeTransport()))
        self.assertEqual(code, 0)
        self.assertEqual(stdout.getvalue().strip(), "1.0.0")

    def test_doctor_with_authorized_store(self) -> None:
        report = run_doctor(authorized_store())
        names = {item["name"]: item for item in report["checks"]}
        self.assertTrue(names["scope_allowlist"]["ok"])
        self.assertTrue(names["http_allowlist"]["ok"])
        self.assertTrue(names["authorized"]["ok"])
        dumped = json.dumps(report)
        self.assertNotIn("ya29.", dumped)
        self.assertNotIn("1//REFRESH", dumped)

    def test_revoke_clears_tokens_without_printing_them(self) -> None:
        store = authorized_store()

        def handler(method, url, headers, body):
            from google_health_local_helper.http_client import HttpResponse

            return HttpResponse(status=200, headers={}, body=b"", url=url)

        stdout = io.StringIO()
        with mock.patch("sys.stdout", stdout):
            code = main(["revoke"], store=store, http=HttpClient(FakeTransport(handler)))
        self.assertEqual(code, 0)
        self.assertIsNone(store.get("oauth-tokens"))
        self.assertNotIn("REFRESH_TOKEN", stdout.getvalue())


if __name__ == "__main__":
    unittest.main()
