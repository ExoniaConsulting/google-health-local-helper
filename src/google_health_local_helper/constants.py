"""Hard-coded endpoints, identifiers, and limits."""

from __future__ import annotations

PACKAGE_NAME = "google-health-local-helper"
KEYCHAIN_SERVICE = "com.exonia.google-health-local-helper"
KEYCHAIN_ACCOUNT_CLIENT = "oauth-client"
KEYCHAIN_ACCOUNT_TOKENS = "oauth-tokens"

HEALTH_HOST = "health.googleapis.com"
HEALTH_BASE = "https://health.googleapis.com/v4"
OAUTH_HOST = "oauth2.googleapis.com"
OAUTH_TOKEN_URL = "https://oauth2.googleapis.com/token"
OAUTH_REVOKE_URL = "https://oauth2.googleapis.com/revoke"
OAUTH_AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"

LOOPBACK_HOST = "127.0.0.1"
LOOPBACK_CALLBACK_PATH = "/callback"
OAUTH_TIMEOUT_SECONDS = 300
HTTP_TIMEOUT_SECONDS = 30
MAX_RESPONSE_BYTES = 2 * 1024 * 1024
MCP_MAX_RESPONSE_CHARS = 80_000
DEFAULT_PAGE_SIZE = 100
MAX_PAGE_SIZE = 500
SLEEP_EXERCISE_MAX_PAGE_SIZE = 25
DEFAULT_LOOKBACK_DAYS = 7
MAX_LIST_RANGE_DAYS = 31
ROLLUP_SHORT_RANGE_DAYS = 14
ROLLUP_DEFAULT_RANGE_DAYS = 90

CONFIG_DIR_MODE = 0o700
CONFIG_FILE_MODE = 0o600

SHORT_ROLLUP_TYPES = frozenset(
    {
        "calories-in-heart-rate-zone",
        "heart-rate",
        "active-minutes",
        "total-calories",
    }
)

DATA_SOURCE_FAMILIES = frozenset(
    {
        "all-sources",
        "google-wearables",
        "google-sources",
        "self-sources",
    }
)
