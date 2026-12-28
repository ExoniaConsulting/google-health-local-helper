"""Typed errors that never include secrets in their messages."""

from __future__ import annotations


class HelperError(Exception):
    """Base error for the local helper."""

    def __init__(self, message: str, *, code: str = "helper_error") -> None:
        super().__init__(message)
        self.code = code
        self.message = message


class ConfigError(HelperError):
    def __init__(self, message: str) -> None:
        super().__init__(message, code="config_error")


class ScopeError(HelperError):
    def __init__(self, message: str) -> None:
        super().__init__(message, code="scope_error")


class AuthError(HelperError):
    def __init__(self, message: str) -> None:
        super().__init__(message, code="auth_error")


class AllowlistError(HelperError):
    def __init__(self, message: str) -> None:
        super().__init__(message, code="allowlist_error")


class ApiError(HelperError):
    def __init__(self, message: str, *, status: int | None = None) -> None:
        super().__init__(message, code="api_error")
        self.status = status


class StorageError(HelperError):
    def __init__(self, message: str) -> None:
        super().__init__(message, code="storage_error")
