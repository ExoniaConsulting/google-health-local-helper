"""Verified Google Health API v4 data-type catalog used by MCP tools."""

from __future__ import annotations

from dataclasses import dataclass

from google_health_local_helper.errors import HelperError
from google_health_local_helper.scopes import (
    OWNER_READONLY_SCOPES,
    SETTINGS_READONLY_SCOPE,
)

ACTIVITY = OWNER_READONLY_SCOPES[0]
METRICS = OWNER_READONLY_SCOPES[1]
SLEEP = OWNER_READONLY_SCOPES[2]
PROFILE = OWNER_READONLY_SCOPES[3]
ECG = OWNER_READONLY_SCOPES[4]
IRN = OWNER_READONLY_SCOPES[5]
NUTRITION = OWNER_READONLY_SCOPES[6]
MINDFULNESS = OWNER_READONLY_SCOPES[7]
LOCATION = OWNER_READONLY_SCOPES[8]
SETTINGS = SETTINGS_READONLY_SCOPE


@dataclass(frozen=True)
class DataTypeSpec:
    data_type: str
    filter_name: str
    record_type: str
    scope: str
    operations: frozenset[str]
    channel: str = "v4"
    notes: str = ""


def _spec(
    data_type: str,
    record_type: str,
    scope: str,
    operations: set[str],
    *,
    channel: str = "v4",
    notes: str = "",
) -> DataTypeSpec:
    return DataTypeSpec(
        data_type=data_type,
        filter_name=data_type.replace("-", "_"),
        record_type=record_type,
        scope=scope,
        operations=frozenset(operations),
        channel=channel,
        notes=notes,
    )


DATA_TYPES: dict[str, DataTypeSpec] = {
    spec.data_type: spec
    for spec in (
        _spec("active-energy-burned", "interval", ACTIVITY, {"list", "reconcile", "rollUp", "dailyRollUp"}),
        _spec("active-minutes", "interval", ACTIVITY, {"list", "reconcile", "rollUp", "dailyRollUp"}),
        _spec("active-zone-minutes", "interval", ACTIVITY, {"list", "reconcile", "rollUp", "dailyRollUp"}),
        _spec("activity-level", "interval", ACTIVITY, {"list", "reconcile"}),
        _spec("altitude", "interval", ACTIVITY, {"list", "reconcile", "rollUp", "dailyRollUp"}),
        _spec("blood-glucose", "sample", METRICS, {"list", "get", "reconcile", "rollUp", "dailyRollUp"}),
        _spec("body-fat", "sample", METRICS, {"list", "get", "reconcile", "rollUp", "dailyRollUp"}),
        _spec("calories-in-heart-rate-zone", "interval", ACTIVITY, {"rollUp", "dailyRollUp"}),
        _spec("core-body-temperature", "sample", METRICS, {"list", "get", "reconcile", "rollUp", "dailyRollUp"}),
        _spec("daily-heart-rate-variability", "daily", METRICS, {"list", "reconcile"}),
        _spec("daily-heart-rate-zones", "daily", METRICS, {"list", "reconcile"}),
        _spec("daily-oxygen-saturation", "daily", METRICS, {"list", "reconcile"}),
        _spec("daily-respiratory-rate", "daily", METRICS, {"list", "reconcile"}),
        _spec("daily-resting-heart-rate", "daily", METRICS, {"list", "reconcile"}),
        _spec("daily-sleep-temperature-derivations", "daily", METRICS, {"list", "reconcile"}),
        _spec("daily-vo2-max", "daily", ACTIVITY, {"list", "reconcile"}),
        _spec("distance", "interval", ACTIVITY, {"list", "reconcile", "rollUp", "dailyRollUp"}),
        _spec("electrocardiogram", "ecg", ECG, {"list"}),
        _spec("exercise", "exercise", ACTIVITY, {"list", "get", "reconcile"}),
        _spec("floors", "interval", ACTIVITY, {"reconcile", "rollUp", "dailyRollUp"}),
        _spec("food", "food", NUTRITION, {"list", "get"}),
        _spec("food-measurement-unit", "food", NUTRITION, {"list", "get"}),
        _spec("heart-rate", "sample", METRICS, {"list", "reconcile", "rollUp", "dailyRollUp"}),
        _spec("heart-rate-variability", "sample", METRICS, {"list", "reconcile"}),
        _spec("height", "sample", METRICS, {"list", "get", "reconcile"}),
        _spec("hydration-log", "session", NUTRITION, {"list", "get", "reconcile", "rollUp", "dailyRollUp"}),
        _spec("irregular-rhythm-notification", "session", IRN, {"list"}),
        _spec(
            "mindfulness-session",
            "mindfulness",
            MINDFULNESS,
            {"list", "get", "reconcile", "rollUp", "dailyRollUp"},
            channel="v4beta",
            notes="Official data-type table currently labels mindfulness-session as v4beta.",
        ),
        _spec("nutrition-log", "session", NUTRITION, {"list", "get", "reconcile", "rollUp", "dailyRollUp"}),
        _spec("oxygen-saturation", "sample", METRICS, {"list", "reconcile"}),
        _spec("respiratory-rate-sleep-summary", "sample", METRICS, {"list", "reconcile"}),
        _spec("run-vo2-max", "sample", ACTIVITY, {"list", "reconcile", "rollUp", "dailyRollUp"}),
        _spec(
            "running-vertical-oscillation",
            "sample",
            ACTIVITY,
            {"list", "reconcile", "rollUp", "dailyRollUp"},
            channel="v4beta",
        ),
        _spec("sedentary-period", "interval", ACTIVITY, {"list", "reconcile", "rollUp", "dailyRollUp"}),
        _spec(
            "skin-temperature-sensors",
            "sample",
            METRICS,
            {"list"},
            channel="v4beta",
            notes="Official data-type table currently labels skin-temperature-sensors as v4beta.",
        ),
        _spec("sleep", "sleep", SLEEP, {"list", "get", "reconcile"}),
        _spec("speed", "sample", ACTIVITY, {"list", "reconcile", "rollUp", "dailyRollUp"}, channel="v4beta"),
        _spec("step-cadence", "sample", ACTIVITY, {"list", "reconcile", "rollUp", "dailyRollUp"}, channel="v4beta"),
        _spec("steps", "interval", ACTIVITY, {"list", "reconcile", "rollUp", "dailyRollUp"}),
        _spec("stride-length", "sample", ACTIVITY, {"list", "reconcile", "rollUp", "dailyRollUp"}, channel="v4beta"),
        _spec("swim-lengths-data", "interval", ACTIVITY, {"list", "reconcile", "rollUp", "dailyRollUp"}),
        _spec("time-in-heart-rate-zone", "interval", ACTIVITY, {"list", "reconcile", "rollUp", "dailyRollUp"}),
        _spec("total-calories", "interval", ACTIVITY, {"rollUp", "dailyRollUp"}),
        _spec("vo2-max", "sample", ACTIVITY, {"list", "reconcile"}),
        _spec("weight", "sample", METRICS, {"list", "get", "reconcile", "rollUp", "dailyRollUp"}),
    )
}

NO_DATA_SOURCE_FAMILY_LIST = frozenset({"sleep", "food", "food-measurement-unit"})


def get_data_type(data_type: str) -> DataTypeSpec:
    spec = DATA_TYPES.get(data_type)
    if spec is None:
        raise HelperError(f"Unknown or unsupported data type: {data_type}", code="unknown_data_type")
    return spec


def require_operation(data_type: str, operation: str) -> DataTypeSpec:
    spec = get_data_type(data_type)
    if operation not in spec.operations:
        raise HelperError(
            f"Data type {data_type} does not support {operation}.",
            code="unsupported_operation",
        )
    return spec
