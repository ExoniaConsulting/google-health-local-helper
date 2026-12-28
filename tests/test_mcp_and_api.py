"""MCP JSON-RPC discovery/execution and mocked Health API reads."""

from __future__ import annotations

import io
import json
import unittest
from urllib.parse import parse_qs, urlparse

from google_health_local_helper.api import HealthApi
from google_health_local_helper.errors import HelperError
from google_health_local_helper.http_client import HttpClient, HttpResponse
from google_health_local_helper.mcp_server import MAX_MCP_LINE_BYTES, McpServer
from google_health_local_helper.tools import call_tool, tool_definitions
from tests.fakes import FakeTransport, authorized_store, json_response, path_of


def _health_handler(method, url, headers, body):
    path = path_of(url)
    query = parse_qs(urlparse(url).query)
    if path.endswith("/identity"):
        return json_response({"name": "users/me/identity", "healthUserId": "abc", "legacyUserId": "A1B2C3"})
    if path.endswith("/profile"):
        return json_response({"name": "users/me/profile", "age": 40})
    if path.endswith("/dataTypes/steps/dataPoints"):
        return json_response(
            {
                "dataPoints": [{"steps": {"count": 1234}}],
                "nextPageToken": "page-2",
            }
        )
    if path.endswith("/dataTypes/sleep/dataPoints"):
        return json_response({"dataPoints": [{"sleep": {"type": "STAGES"}}]})
    if path.endswith("/dataTypes/steps/dataPoints:dailyRollUp"):
        payload = json.loads(body.decode("utf-8"))
        assert "range" in payload
        return json_response({"rollupDataPoints": [{"steps": {"count_sum": 8000}}]})
    if path.endswith(":exportExerciseTcx"):
        return HttpResponse(
            status=200,
            headers={"content-type": "application/tcx+xml"},
            body=b"<TrainingCenterDatabase />",
            url=url,
        )
    return json_response({"ok": True, "path": path, "query": query})


class ApiClientTests(unittest.TestCase):
    def setUp(self) -> None:
        self.transport = FakeTransport(_health_handler)
        self.api = HealthApi(authorized_store(), HttpClient(self.transport))

    def test_list_steps_builds_filter_and_pagination(self) -> None:
        result = self.api.list_data_points(
            "steps",
            start_date="2026-03-01",
            end_date="2026-03-03",
            page_size=50,
        )
        self.assertEqual(result["dataPoints"][0]["steps"]["count"], 1234)
        url = self.transport.calls[0]["url"]
        self.assertIn("/users/me/dataTypes/steps/dataPoints", url)
        query = parse_qs(urlparse(url).query)
        self.assertIn("steps.interval.civil_start_time", query["filter"][0])
        self.assertEqual(query["pageSize"], ["50"])

    def test_daily_rollup_posts_civil_range(self) -> None:
        result = self.api.daily_rollup("steps", start_date="2026-03-01", end_date="2026-03-08")
        self.assertEqual(result["rollupDataPoints"][0]["steps"]["count_sum"], 8000)
        call = self.transport.calls[0]
        self.assertEqual(call["method"], "POST")
        self.assertTrue(call["url"].endswith("/dataPoints:dailyRollUp"))

    def test_sleep_page_size_capped(self) -> None:
        self.api.list_data_points("sleep", start_date="2026-03-01", end_date="2026-03-04", page_size=100)
        query = parse_qs(urlparse(self.transport.calls[0]["url"]).query)
        self.assertEqual(query["pageSize"], ["25"])
        self.assertIn("sleep.interval.civil_end_time", query["filter"][0])

    def test_rejects_dot_and_dotdot_ids(self) -> None:
        with self.assertRaises(HelperError):
            self.api.get_data_point("sleep", ".")
        with self.assertRaises(HelperError):
            self.api.get_data_point("sleep", "..")
        with self.assertRaises(HelperError):
            self.api.export_exercise_tcx("..")
        self.assertEqual(self.transport.calls, [])


class McpServerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.store = authorized_store()
        self.http = HttpClient(FakeTransport(_health_handler))
        self.server = McpServer(store=self.store, http=self.http, stdin=io.BytesIO(), stdout=io.BytesIO())

    def test_initialize_and_tool_discovery(self) -> None:
        init = self.server.handle_message(
            {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}}
        )
        self.assertEqual(init["result"]["serverInfo"]["name"], "google-health-local-helper")
        listed = self.server.handle_message({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
        names = {tool["name"] for tool in listed["result"]["tools"]}
        self.assertIn("health_connection_status", names)
        self.assertIn("health_list_steps", names)
        self.assertIn("health_export_exercise_tcx", names)
        self.assertGreaterEqual(len(tool_definitions()), 20)

    def test_connection_status_and_steps_call(self) -> None:
        status = self.server.handle_message(
            {
                "jsonrpc": "2.0",
                "id": 3,
                "method": "tools/call",
                "params": {"name": "health_connection_status", "arguments": {}},
            }
        )
        text = status["result"]["content"][0]["text"]
        self.assertNotIn("ya29.ACCESS_TOKEN_VALUE", text)
        self.assertNotIn("1//REFRESH_TOKEN_VALUE", text)
        steps = self.server.handle_message(
            {
                "jsonrpc": "2.0",
                "id": 4,
                "method": "tools/call",
                "params": {
                    "name": "health_list_steps",
                    "arguments": {"start_date": "2026-03-01", "end_date": "2026-03-02"},
                },
            }
        )
        body = steps["result"]["content"][0]["text"]
        self.assertIn("1234", body)
        self.assertNotIn("Bearer", body)

    def test_stdio_framing_round_trip(self) -> None:
        lines = [
            json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}}),
            json.dumps({"jsonrpc": "2.0", "id": 2, "method": "ping"}),
            json.dumps({"jsonrpc": "2.0", "id": 9, "method": "tools/list"}),
        ]
        framed = ("\n".join(lines) + "\n").encode("utf-8")
        stdout = io.BytesIO()
        server = McpServer(
            store=self.store,
            http=self.http,
            stdin=io.BytesIO(framed),
            stdout=stdout,
        )
        server.serve_forever()
        output = stdout.getvalue().decode("utf-8")
        self.assertNotIn("Content-Length:", output)
        replies = [json.loads(line) for line in output.splitlines() if line]
        self.assertEqual(len(replies), 3)
        self.assertEqual(replies[0]["result"]["serverInfo"]["name"], "google-health-local-helper")
        self.assertEqual(replies[1]["result"], {})
        names = {tool["name"] for tool in replies[2]["result"]["tools"]}
        self.assertIn("health_list_sleep", names)
        for line in output.splitlines():
            self.assertNotIn("\n", line)

    def test_malformed_json_returns_parse_error_and_continues(self) -> None:
        framed = (
            "{not-json\n"
            + json.dumps({"jsonrpc": "2.0", "id": 7, "method": "ping"})
            + "\n"
        ).encode("utf-8")
        stdout = io.BytesIO()
        server = McpServer(
            store=self.store,
            http=self.http,
            stdin=io.BytesIO(framed),
            stdout=stdout,
        )
        server.serve_forever()
        replies = [json.loads(line) for line in stdout.getvalue().decode("utf-8").splitlines() if line]
        self.assertEqual(replies[0]["error"]["code"], -32700)
        self.assertEqual(replies[0]["id"], None)
        self.assertEqual(replies[1]["id"], 7)
        self.assertEqual(replies[1]["result"], {})

    def test_oversized_stdio_line_is_rejected_and_server_continues(self) -> None:
        oversized = b"x" * (MAX_MCP_LINE_BYTES + 8) + b"\n"
        ping = json.dumps({"jsonrpc": "2.0", "id": 3, "method": "ping"}).encode("utf-8") + b"\n"
        stdout = io.BytesIO()
        server = McpServer(
            store=self.store,
            http=self.http,
            stdin=io.BytesIO(oversized + ping),
            stdout=stdout,
        )
        server.serve_forever()
        replies = [json.loads(line) for line in stdout.getvalue().decode("utf-8").splitlines() if line]
        self.assertEqual(replies[0]["error"]["code"], -32600)
        self.assertEqual(replies[1]["id"], 3)
        self.assertEqual(replies[1]["result"], {})

    def test_unknown_tool_is_error(self) -> None:
        result = call_tool("health_write_steps", {}, HealthApi(self.store, self.http), self.store)
        self.assertTrue(result["isError"])


if __name__ == "__main__":
    unittest.main()
