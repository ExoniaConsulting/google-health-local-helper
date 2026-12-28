"""Shared test doubles. No network and no browser."""

from __future__ import annotations

import json
from typing import Callable
from urllib.parse import urlparse

from google_health_local_helper.http_client import HttpResponse
from google_health_local_helper.storage import MemorySecretStore


class FakeTransport:
    def __init__(self, handler: Callable[..., HttpResponse] | None = None) -> None:
        self.handler = handler
        self.calls: list[dict] = []

    def request(self, method, url, *, headers=None, body=None, timeout=30):
        self.calls.append(
            {
                "method": method,
                "url": url,
                "headers": dict(headers or {}),
                "body": body,
                "timeout": timeout,
            }
        )
        if self.handler:
            return self.handler(method, url, headers or {}, body)
        return HttpResponse(status=200, headers={"content-type": "application/json"}, body=b"{}", url=url)


def json_response(payload: dict, status: int = 200) -> HttpResponse:
    return HttpResponse(
        status=status,
        headers={"content-type": "application/json"},
        body=json.dumps(payload).encode("utf-8"),
        url="https://health.googleapis.com/v4/users/me/profile",
    )


def authorized_store() -> MemorySecretStore:
    store = MemorySecretStore()
    store.set(
        "oauth-client",
        json.dumps({"client_id": "client-id.apps.googleusercontent.com", "client_secret": "super-secret-client"}),
    )
    store.set(
        "oauth-tokens",
        json.dumps(
            {
                "access_token": "ya29.ACCESS_TOKEN_VALUE",
                "refresh_token": "1//REFRESH_TOKEN_VALUE",
                "token_type": "Bearer",
                "expires_in": 3600,
                "expiry": 9_999_999_999,
                "scopes": [
                    "https://www.googleapis.com/auth/googlehealth.activity_and_fitness.readonly",
                    "https://www.googleapis.com/auth/googlehealth.health_metrics_and_measurements.readonly",
                    "https://www.googleapis.com/auth/googlehealth.sleep.readonly",
                    "https://www.googleapis.com/auth/googlehealth.profile.readonly",
                    "https://www.googleapis.com/auth/googlehealth.ecg.readonly",
                    "https://www.googleapis.com/auth/googlehealth.irn.readonly",
                    "https://www.googleapis.com/auth/googlehealth.nutrition.readonly",
                    "https://www.googleapis.com/auth/googlehealth.mindfulness.readonly",
                    "https://www.googleapis.com/auth/googlehealth.location.readonly",
                    "https://www.googleapis.com/auth/googlehealth.settings.readonly",
                ],
            }
        ),
    )
    return store


def path_of(url: str) -> str:
    return urlparse(url).path
