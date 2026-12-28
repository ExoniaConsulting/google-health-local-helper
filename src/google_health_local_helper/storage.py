"""Secret storage abstraction: macOS Keychain in production, memory in tests."""

from __future__ import annotations

import json
import os
import platform
import re
import subprocess
from typing import Protocol

from google_health_local_helper.constants import (
    KEYCHAIN_ACCOUNT_CLIENT,
    KEYCHAIN_ACCOUNT_TOKENS,
    KEYCHAIN_SERVICE,
)
from google_health_local_helper.errors import StorageError

_SAFE_KEYCHAIN_TOKEN = re.compile(r"^[A-Za-z0-9._-]+$")


class SecretStore(Protocol):
    def get(self, account: str) -> str | None: ...

    def set(self, account: str, value: str) -> None: ...

    def delete(self, account: str) -> None: ...

    def available(self) -> bool: ...


class MemorySecretStore:
    """In-memory store for unit tests and non-macOS development."""

    def __init__(self) -> None:
        self._data: dict[str, str] = {}

    def get(self, account: str) -> str | None:
        return self._data.get(account)

    def set(self, account: str, value: str) -> None:
        self._data[account] = value

    def delete(self, account: str) -> None:
        self._data.pop(account, None)

    def available(self) -> bool:
        return True


class MacOSKeychainStore:
    """Store secrets in the login Keychain via `/usr/bin/security`.

    Secret values are passed on stdin through `security -i` as hex (`-X`), never
    as process arguments. Updates use `-U` in place so a failed write cannot
    wipe the existing credential.
    """

    def __init__(
        self,
        service: str = KEYCHAIN_SERVICE,
        runner: object | None = None,
    ) -> None:
        self.service = service
        self._runner = runner or subprocess.run

    def available(self) -> bool:
        return platform.system() == "Darwin" and os.path.exists("/usr/bin/security")

    def get(self, account: str) -> str | None:
        self._require_macos()
        result = self._runner(
            [
                "/usr/bin/security",
                "find-generic-password",
                "-s",
                self.service,
                "-a",
                account,
                "-w",
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        if result.returncode != 0:
            return None
        value = (result.stdout or "").rstrip("\n")
        return value or None

    def set(self, account: str, value: str) -> None:
        self._require_macos()
        _assert_safe_keychain_token(self.service, "service")
        _assert_safe_keychain_token(account, "account")
        hex_value = value.encode("utf-8").hex()
        command = (
            f"add-generic-password -a {account} -s {self.service} -U -X {hex_value}\n"
        )
        result = self._runner(
            ["/usr/bin/security", "-i"],
            input=command,
            capture_output=True,
            text=True,
            check=False,
        )
        if result.returncode != 0:
            raise StorageError("Unable to store a secret in the macOS Keychain.")

    def delete(self, account: str) -> None:
        if not self.available():
            return
        self._runner(
            [
                "/usr/bin/security",
                "delete-generic-password",
                "-s",
                self.service,
                "-a",
                account,
            ],
            capture_output=True,
            text=True,
            check=False,
        )

    def _require_macos(self) -> None:
        if not self.available():
            raise StorageError(
                "macOS Keychain is required to store OAuth secrets. "
                "This helper does not write tokens to disk."
            )


def _assert_safe_keychain_token(value: str, field: str) -> None:
    if not _SAFE_KEYCHAIN_TOKEN.match(value):
        raise StorageError(f"Refusing unsafe Keychain {field} value.")


def default_store() -> SecretStore:
    store = MacOSKeychainStore()
    if store.available():
        return store
    raise StorageError(
        "macOS Keychain is required. Unit tests should inject MemorySecretStore."
    )


def save_json(store: SecretStore, account: str, payload: dict) -> None:
    store.set(account, json.dumps(payload, separators=(",", ":")))


def load_json(store: SecretStore, account: str) -> dict | None:
    raw = store.get(account)
    if not raw:
        return None
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise StorageError("Stored secret payload is not valid JSON.") from exc
    if not isinstance(data, dict):
        raise StorageError("Stored secret payload has an unexpected shape.")
    return data


def save_client(store: SecretStore, client_id: str, client_secret: str) -> None:
    save_json(
        store,
        KEYCHAIN_ACCOUNT_CLIENT,
        {"client_id": client_id, "client_secret": client_secret},
    )


def load_client(store: SecretStore) -> dict | None:
    return load_json(store, KEYCHAIN_ACCOUNT_CLIENT)


def save_tokens(store: SecretStore, tokens: dict) -> None:
    save_json(store, KEYCHAIN_ACCOUNT_TOKENS, tokens)


def load_tokens(store: SecretStore) -> dict | None:
    return load_json(store, KEYCHAIN_ACCOUNT_TOKENS)


def clear_tokens(store: SecretStore) -> None:
    store.delete(KEYCHAIN_ACCOUNT_TOKENS)


def clear_all_secrets(store: SecretStore) -> None:
    store.delete(KEYCHAIN_ACCOUNT_TOKENS)
    store.delete(KEYCHAIN_ACCOUNT_CLIENT)
