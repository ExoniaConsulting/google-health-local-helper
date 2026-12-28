"""Well-typed read-only MCP tools."""

from __future__ import annotations

import json
from typing import Any, Callable

from google_health_local_helper.api import HealthApi
from google_health_local_helper.catalog import DATA_TYPES
from google_health_local_helper.constants import MCP_MAX_RESPONSE_CHARS
from google_health_local_helper.errors import HelperError
from google_health_local_helper.oauth import authorization_status
from google_health_local_helper.redaction import redact_obj
from google_health_local_helper.scopes import short_scope
from google_health_local_helper.storage import SecretStore
from google_health_local_helper.version import __version__

ToolHandler = Callable[[HealthApi, SecretStore, dict[str, Any]], Any]


def _schema(properties: dict, required: list[str] | None = None) -> dict:
    schema: dict[str, Any] = {"type": "object", "properties": properties, "additionalProperties": False}
    if required:
        schema["required"] = required
    return schema


DATE_PROPS = {
    "start_date": {
        "type": "string",
        "description": "Inclusive ISO-8601 start date YYYY-MM-DD. Defaults to 7 days before end_date.",
    },
    "end_date": {
        "type": "string",
        "description": "Exclusive ISO-8601 end date YYYY-MM-DD. Defaults to tomorrow (UTC).",
    },
    "start_time": {
        "type": "string",
        "description": "Optional RFC 3339 start timestamp. Use with end_time instead of civil dates.",
    },
    "end_time": {
        "type": "string",
        "description": "Optional RFC 3339 exclusive end timestamp.",
    },
    "page_size": {"type": "integer", "minimum": 1, "maximum": 500},
    "page_token": {"type": "string"},
    "data_source_family": {
        "type": "string",
        "enum": ["all-sources", "google-wearables", "google-sources", "self-sources"],
    },
}


def _list_args(arguments: dict[str, Any]) -> dict[str, Any]:
    return {
        "start_date": arguments.get("start_date"),
        "end_date": arguments.get("end_date"),
        "start_time": arguments.get("start_time"),
        "end_time": arguments.get("end_time"),
        "page_size": arguments.get("page_size"),
        "page_token": arguments.get("page_token"),
        "data_source_family": arguments.get("data_source_family"),
    }


def _connection_status(api: HealthApi, store: SecretStore, arguments: dict[str, Any]) -> dict:
    status = authorization_status(store)
    status["helper_version"] = __version__
    status["read_only"] = True
    status["granted_scopes_short"] = [short_scope(scope) for scope in status.get("granted_scopes") or []]
    return status


def _identity(api: HealthApi, store: SecretStore, arguments: dict[str, Any]) -> Any:
    return api.get_identity()


def _profile(api: HealthApi, store: SecretStore, arguments: dict[str, Any]) -> Any:
    return api.get_profile()


def _settings(api: HealthApi, store: SecretStore, arguments: dict[str, Any]) -> Any:
    return api.get_settings()


def _devices(api: HealthApi, store: SecretStore, arguments: dict[str, Any]) -> Any:
    return api.list_paired_devices(
        page_size=arguments.get("page_size"),
        page_token=arguments.get("page_token"),
    )


def _list_type(data_type: str, *, reconcile: bool = False) -> ToolHandler:
    def handler(api: HealthApi, store: SecretStore, arguments: dict[str, Any]) -> Any:
        return api.list_data_points(data_type, reconcile=reconcile, **_list_args(arguments))

    return handler


def _get_point(api: HealthApi, store: SecretStore, arguments: dict[str, Any]) -> Any:
    return api.get_data_point(arguments["data_type"], arguments["data_point_id"])


def _daily_rollup(api: HealthApi, store: SecretStore, arguments: dict[str, Any]) -> Any:
    return api.daily_rollup(
        arguments["data_type"],
        start_date=arguments.get("start_date"),
        end_date=arguments.get("end_date"),
        window_size_days=int(arguments.get("window_size_days") or 1),
        page_size=arguments.get("page_size"),
        page_token=arguments.get("page_token"),
        data_source_family=arguments.get("data_source_family"),
    )


def _rollup(api: HealthApi, store: SecretStore, arguments: dict[str, Any]) -> Any:
    return api.rollup(
        arguments["data_type"],
        start_time=arguments["start_time"],
        end_time=arguments["end_time"],
        window_size=arguments.get("window_size") or "3600s",
        page_size=arguments.get("page_size"),
        page_token=arguments.get("page_token"),
        data_source_family=arguments.get("data_source_family"),
    )


def _irn(api: HealthApi, store: SecretStore, arguments: dict[str, Any]) -> Any:
    notifications = api.list_data_points("irregular-rhythm-notification", **_list_args(arguments))
    profile = api.get_irn_profile()
    return {"profile": profile, "notifications": notifications}


def _tcx(api: HealthApi, store: SecretStore, arguments: dict[str, Any]) -> Any:
    return api.export_exercise_tcx(
        arguments["exercise_id"],
        partial_data=bool(arguments.get("partial_data") or False),
    )


def _catalog(api: HealthApi, store: SecretStore, arguments: dict[str, Any]) -> dict:
    items = []
    for spec in DATA_TYPES.values():
        items.append(
            {
                "data_type": spec.data_type,
                "record_type": spec.record_type,
                "scope": short_scope(spec.scope),
                "operations": sorted(spec.operations),
                "channel": spec.channel,
                "notes": spec.notes,
            }
        )
    return {"data_types": items, "read_only": True}


TOOLS: list[dict[str, Any]] = [
    {
        "name": "health_connection_status",
        "description": "Return local authorization status. Never returns tokens or client secrets.",
        "inputSchema": _schema({}),
        "handler": _connection_status,
    },
    {
        "name": "health_get_identity",
        "description": "Get the Google Health user identity (healthUserId and legacy Fitbit ID).",
        "inputSchema": _schema({}),
        "handler": _identity,
    },
    {
        "name": "health_get_profile",
        "description": "Get the Google Health profile. Requires profile.readonly.",
        "inputSchema": _schema({}),
        "handler": _profile,
    },
    {
        "name": "health_get_settings",
        "description": "Get Google Health settings. Requires settings.readonly.",
        "inputSchema": _schema({}),
        "handler": _settings,
    },
    {
        "name": "health_list_paired_devices",
        "description": "List paired first-party trackers and smartwatches. Requires settings.readonly.",
        "inputSchema": _schema(
            {
                "page_size": {"type": "integer", "minimum": 1, "maximum": 100},
                "page_token": {"type": "string"},
            }
        ),
        "handler": _devices,
    },
    {
        "name": "health_list_data_types",
        "description": "List supported read-only data types, scopes, and operations.",
        "inputSchema": _schema({}),
        "handler": _catalog,
    },
    {
        "name": "health_list_steps",
        "description": "List steps interval data points.",
        "inputSchema": _schema(DATE_PROPS),
        "handler": _list_type("steps"),
    },
    {
        "name": "health_list_distance",
        "description": "List distance interval data points (millimeters).",
        "inputSchema": _schema(DATE_PROPS),
        "handler": _list_type("distance"),
    },
    {
        "name": "health_list_active_zone_minutes",
        "description": "List active zone minutes.",
        "inputSchema": _schema(DATE_PROPS),
        "handler": _list_type("active-zone-minutes"),
    },
    {
        "name": "health_list_exercises",
        "description": "List exercise/workout sessions. Page size is capped at 25.",
        "inputSchema": _schema(DATE_PROPS),
        "handler": _list_type("exercise"),
    },
    {
        "name": "health_daily_rollup",
        "description": "Daily civil-time rollup for a supported data type. Uses POST dataPoints:dailyRollUp.",
        "inputSchema": _schema(
            {
                "data_type": {"type": "string"},
                "start_date": DATE_PROPS["start_date"],
                "end_date": DATE_PROPS["end_date"],
                "window_size_days": {"type": "integer", "minimum": 1, "maximum": 90},
                "page_size": DATE_PROPS["page_size"],
                "page_token": DATE_PROPS["page_token"],
                "data_source_family": DATE_PROPS["data_source_family"],
            },
            required=["data_type"],
        ),
        "handler": _daily_rollup,
    },
    {
        "name": "health_rollup",
        "description": "Physical-time rollup for a supported data type. Uses POST dataPoints:rollUp.",
        "inputSchema": _schema(
            {
                "data_type": {"type": "string"},
                "start_time": {"type": "string"},
                "end_time": {"type": "string"},
                "window_size": {"type": "string", "description": "Duration such as 60s or 3600s."},
                "page_size": DATE_PROPS["page_size"],
                "page_token": DATE_PROPS["page_token"],
                "data_source_family": DATE_PROPS["data_source_family"],
            },
            required=["data_type", "start_time", "end_time"],
        ),
        "handler": _rollup,
    },
    {
        "name": "health_list_sleep",
        "description": "List sleep sessions. Filtered by civil end time. Page size is capped at 25.",
        "inputSchema": _schema(DATE_PROPS),
        "handler": _list_type("sleep"),
    },
    {
        "name": "health_reconcile_sleep",
        "description": "Reconciled sleep stream. Prefer this when filtering sleep by data source family.",
        "inputSchema": _schema(DATE_PROPS),
        "handler": _list_type("sleep", reconcile=True),
    },
    {
        "name": "health_list_heart_rate",
        "description": "List heart-rate samples. Prefer daily rollup for long ranges.",
        "inputSchema": _schema(DATE_PROPS),
        "handler": _list_type("heart-rate"),
    },
    {
        "name": "health_list_resting_heart_rate",
        "description": "List daily resting heart rate summaries.",
        "inputSchema": _schema(DATE_PROPS),
        "handler": _list_type("daily-resting-heart-rate"),
    },
    {
        "name": "health_list_hrv",
        "description": "List daily heart-rate variability summaries.",
        "inputSchema": _schema(DATE_PROPS),
        "handler": _list_type("daily-heart-rate-variability"),
    },
    {
        "name": "health_list_spo2",
        "description": "List daily oxygen saturation summaries.",
        "inputSchema": _schema(DATE_PROPS),
        "handler": _list_type("daily-oxygen-saturation"),
    },
    {
        "name": "health_list_breathing_rate",
        "description": "List daily respiratory rate summaries.",
        "inputSchema": _schema(DATE_PROPS),
        "handler": _list_type("daily-respiratory-rate"),
    },
    {
        "name": "health_list_skin_temperature",
        "description": "List daily sleep temperature derivations (stable v4 skin-temperature summary).",
        "inputSchema": _schema(DATE_PROPS),
        "handler": _list_type("daily-sleep-temperature-derivations"),
    },
    {
        "name": "health_list_weight",
        "description": "List weight samples.",
        "inputSchema": _schema(DATE_PROPS),
        "handler": _list_type("weight"),
    },
    {
        "name": "health_list_body_fat",
        "description": "List body-fat samples.",
        "inputSchema": _schema(DATE_PROPS),
        "handler": _list_type("body-fat"),
    },
    {
        "name": "health_list_vo2_max",
        "description": "List VO2 max samples.",
        "inputSchema": _schema(DATE_PROPS),
        "handler": _list_type("vo2-max"),
    },
    {
        "name": "health_list_ecg",
        "description": "List ECG sessions. Date filters use start_time >= only.",
        "inputSchema": _schema(DATE_PROPS),
        "handler": _list_type("electrocardiogram"),
    },
    {
        "name": "health_get_irn",
        "description": "Get IRN profile and list irregular rhythm notifications.",
        "inputSchema": _schema(DATE_PROPS),
        "handler": _irn,
    },
    {
        "name": "health_list_nutrition",
        "description": "List nutrition-log sessions.",
        "inputSchema": _schema(DATE_PROPS),
        "handler": _list_type("nutrition-log"),
    },
    {
        "name": "health_list_hydration",
        "description": "List hydration-log sessions.",
        "inputSchema": _schema(DATE_PROPS),
        "handler": _list_type("hydration-log"),
    },
    {
        "name": "health_list_mindfulness",
        "description": "List mindfulness sessions. Official docs currently label this data type v4beta.",
        "inputSchema": _schema(DATE_PROPS),
        "handler": _list_type("mindfulness-session"),
    },
    {
        "name": "health_export_exercise_tcx",
        "description": "Export a bounded exercise GPS route as TCX. Requires activity and location scopes plus an explicit exercise ID.",
        "inputSchema": _schema(
            {
                "exercise_id": {"type": "string"},
                "partial_data": {"type": "boolean"},
            },
            required=["exercise_id"],
        ),
        "handler": _tcx,
    },
    {
        "name": "health_get_data_point",
        "description": "Get one identifiable data point by data type and ID.",
        "inputSchema": _schema(
            {
                "data_type": {"type": "string"},
                "data_point_id": {"type": "string"},
            },
            required=["data_type", "data_point_id"],
        ),
        "handler": _get_point,
    },
    {
        "name": "health_list_data_points",
        "description": "List data points for any allowlisted read-only data type.",
        "inputSchema": _schema(
            {"data_type": {"type": "string"}, **DATE_PROPS, "reconcile": {"type": "boolean"}},
            required=["data_type"],
        ),
        "handler": lambda api, store, arguments: api.list_data_points(
            arguments["data_type"],
            reconcile=bool(arguments.get("reconcile") or False),
            **_list_args(arguments),
        ),
    },
]


def tool_definitions() -> list[dict[str, Any]]:
    return [
        {
            "name": tool["name"],
            "description": tool["description"],
            "inputSchema": tool["inputSchema"],
        }
        for tool in TOOLS
    ]


def call_tool(name: str, arguments: dict[str, Any] | None, api: HealthApi, store: SecretStore) -> dict:
    arguments = arguments or {}
    for tool in TOOLS:
        if tool["name"] == name:
            try:
                result = tool["handler"](api, store, arguments)
                return _tool_result(result)
            except HelperError as exc:
                return _tool_error(exc.message)
            except Exception:
                return _tool_error("Tool execution failed.")
    return _tool_error(f"Unknown tool: {name}")


def _tool_result(result: Any) -> dict:
    redacted = redact_obj(result)
    text = json.dumps(redacted, ensure_ascii=False, indent=2)
    truncated = False
    if len(text) > MCP_MAX_RESPONSE_CHARS:
        text = text[:MCP_MAX_RESPONSE_CHARS] + "\n… truncated to protect LLM context …"
        truncated = True
    payload = {"content": [{"type": "text", "text": text}]}
    if truncated:
        payload["truncated"] = True
    return payload


def _tool_error(message: str) -> dict:
    return {
        "isError": True,
        "content": [{"type": "text", "text": message}],
    }
