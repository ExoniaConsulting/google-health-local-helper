"""Hard-coded Google Health API OAuth scope allowlist."""

from __future__ import annotations

from google_health_local_helper.errors import ScopeError

SCOPE_PREFIX = "https://www.googleapis.com/auth/googlehealth."

# Owner-confirmed read-only scopes (verified against official Health API docs).
OWNER_READONLY_SCOPES: tuple[str, ...] = (
    "https://www.googleapis.com/auth/googlehealth.activity_and_fitness.readonly",
    "https://www.googleapis.com/auth/googlehealth.health_metrics_and_measurements.readonly",
    "https://www.googleapis.com/auth/googlehealth.sleep.readonly",
    "https://www.googleapis.com/auth/googlehealth.profile.readonly",
    "https://www.googleapis.com/auth/googlehealth.ecg.readonly",
    "https://www.googleapis.com/auth/googlehealth.irn.readonly",
    "https://www.googleapis.com/auth/googlehealth.nutrition.readonly",
    "https://www.googleapis.com/auth/googlehealth.mindfulness.readonly",
    "https://www.googleapis.com/auth/googlehealth.location.readonly",
)

# Official GET /v4/users/*/settings and paired-device reads require this scope.
# It is not in the owner's original nine, but Profile & settings tools need it.
SETTINGS_READONLY_SCOPE = (
    "https://www.googleapis.com/auth/googlehealth.settings.readonly"
)

REQUESTED_SCOPES: tuple[str, ...] = OWNER_READONLY_SCOPES + (SETTINGS_READONLY_SCOPE,)

ALLOWED_READONLY_SCOPES: frozenset[str] = frozenset(REQUESTED_SCOPES)

# Official write / extra scopes that must always be rejected.
KNOWN_REJECTED_SCOPES: frozenset[str] = frozenset(
    {
        "https://www.googleapis.com/auth/googlehealth.activity_and_fitness.writeonly",
        "https://www.googleapis.com/auth/googlehealth.health_metrics_and_measurements.writeonly",
        "https://www.googleapis.com/auth/googlehealth.sleep.writeonly",
        "https://www.googleapis.com/auth/googlehealth.profile.writeonly",
        "https://www.googleapis.com/auth/googlehealth.nutrition.writeonly",
        "https://www.googleapis.com/auth/googlehealth.mindfulness.writeonly",
        "https://www.googleapis.com/auth/googlehealth.settings.writeonly",
        "https://www.googleapis.com/auth/googlehealth.logged_symptoms.writeonly",
        "https://www.googleapis.com/auth/googlehealth.logged_symptoms.readonly",
        "https://www.googleapis.com/auth/googlehealth.reproductive_health.writeonly",
        "https://www.googleapis.com/auth/googlehealth.reproductive_health.readonly",
        "https://www.googleapis.com/auth/googlehealth.pregnancy.writeonly",
        "https://www.googleapis.com/auth/googlehealth.pregnancy.readonly",
        "https://www.googleapis.com/auth/googlehealth.sexual_health.writeonly",
        "https://www.googleapis.com/auth/googlehealth.sexual_health.readonly",
        "https://www.googleapis.com/auth/cloud-platform",
        "https://www.googleapis.com/auth/userinfo.email",
        "https://www.googleapis.com/auth/userinfo.profile",
        "openid",
        "email",
        "profile",
    }
)


def normalize_scope(scope: str) -> str:
    return scope.strip()


def parse_scope_string(scope_value: str | None) -> list[str]:
    if not scope_value:
        return []
    return [normalize_scope(part) for part in scope_value.split() if part.strip()]


def is_write_scope(scope: str) -> bool:
    lowered = scope.lower()
    return (
        lowered.endswith(".writeonly")
        or lowered.endswith(".write")
        or ".writeonly" in lowered
        or lowered.endswith("/auth/cloud-platform")
    )


def assert_scopes_allowed(scopes: list[str] | tuple[str, ...], *, context: str) -> list[str]:
    """Fail closed unless every scope is on the read-only allowlist."""
    normalized = [normalize_scope(scope) for scope in scopes if normalize_scope(scope)]
    if not normalized:
        raise ScopeError(f"{context}: no OAuth scopes were provided.")
    rejected: list[str] = []
    unknown: list[str] = []
    for scope in normalized:
        if scope in ALLOWED_READONLY_SCOPES:
            continue
        if scope in KNOWN_REJECTED_SCOPES or is_write_scope(scope):
            rejected.append(scope)
        else:
            unknown.append(scope)
    if rejected or unknown:
        parts: list[str] = []
        if rejected:
            parts.append("rejected write or disallowed scopes: " + ", ".join(rejected))
        if unknown:
            parts.append("unknown scopes: " + ", ".join(unknown))
        raise ScopeError(f"{context}: " + "; ".join(parts))
    # Preserve request order while dropping duplicates.
    seen: set[str] = set()
    ordered: list[str] = []
    for scope in normalized:
        if scope not in seen:
            seen.add(scope)
            ordered.append(scope)
    return ordered


def requested_scope_string() -> str:
    return " ".join(assert_scopes_allowed(REQUESTED_SCOPES, context="config"))


def missing_scopes(granted: list[str], required: list[str] | tuple[str, ...]) -> list[str]:
    granted_set = set(granted)
    return [scope for scope in required if scope not in granted_set]


def short_scope(scope: str) -> str:
    if scope.startswith(SCOPE_PREFIX):
        return scope[len(SCOPE_PREFIX) :]
    return scope
