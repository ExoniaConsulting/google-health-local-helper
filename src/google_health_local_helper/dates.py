"""ISO-8601 date-range helpers and Health API filter construction."""

from __future__ import annotations

import re
from datetime import date, datetime, timedelta, timezone

from google_health_local_helper.catalog import DataTypeSpec
from google_health_local_helper.constants import DEFAULT_LOOKBACK_DAYS, MAX_LIST_RANGE_DAYS
from google_health_local_helper.errors import HelperError

_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_CIVIL_RE = re.compile(r"^\d{4}-\d{2}-\d{2}(?:T\d{2}:\d{2}:\d{2})?$")
_RFC3339_RE = re.compile(
    r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})$"
)


def utc_today() -> date:
    return datetime.now(timezone.utc).date()


def parse_iso_date(value: str, *, field: str) -> date:
    if not _DATE_RE.match(value):
        raise HelperError(f"{field} must be an ISO-8601 date YYYY-MM-DD.", code="invalid_date")
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise HelperError(f"{field} is not a valid calendar date.", code="invalid_date") from exc


def parse_rfc3339(value: str, *, field: str) -> str:
    if not _RFC3339_RE.match(value):
        raise HelperError(
            f"{field} must be an RFC 3339 timestamp ending in Z or an offset.",
            code="invalid_datetime",
        )
    return value


def parse_civil(value: str, *, field: str) -> str:
    if not _CIVIL_RE.match(value):
        raise HelperError(
            f"{field} must be a civil ISO-8601 value YYYY-MM-DD or YYYY-MM-DDTHH:MM:SS.",
            code="invalid_datetime",
        )
    return value


def default_date_range(
    start_date: str | None,
    end_date: str | None,
    *,
    max_days: int = MAX_LIST_RANGE_DAYS,
) -> tuple[date, date]:
    end = parse_iso_date(end_date, field="end_date") if end_date else utc_today() + timedelta(days=1)
    start = (
        parse_iso_date(start_date, field="start_date")
        if start_date
        else end - timedelta(days=DEFAULT_LOOKBACK_DAYS)
    )
    if end <= start:
        raise HelperError("end_date must be after start_date.", code="invalid_range")
    if (end - start).days > max_days:
        raise HelperError(
            f"Date range cannot exceed {max_days} days.",
            code="range_too_large",
        )
    return start, end


def civil_datetime_object(day: date) -> dict:
    return {"date": {"year": day.year, "month": day.month, "day": day.day}}


def build_list_filter(
    spec: DataTypeSpec,
    *,
    start_date: str | None = None,
    end_date: str | None = None,
    start_time: str | None = None,
    end_time: str | None = None,
) -> str | None:
    """Build an AIP-160 filter using verified Health API field names."""
    if start_time or end_time:
        return _physical_filter(spec, start_time, end_time)
    if not start_date and not end_date and spec.record_type == "food":
        return None
    start, end = default_date_range(start_date, end_date)
    return _civil_or_daily_filter(spec, start, end)


def _civil_or_daily_filter(spec: DataTypeSpec, start: date, end: date) -> str:
    name = spec.filter_name
    start_s = start.isoformat()
    end_s = end.isoformat()
    if spec.record_type == "daily":
        return f'{name}.date >= "{start_s}" AND {name}.date < "{end_s}"'
    if spec.record_type == "sample":
        return (
            f'{name}.sample_time.civil_time >= "{start_s}" AND '
            f'{name}.sample_time.civil_time < "{end_s}"'
        )
    if spec.record_type == "sleep":
        return (
            f'{name}.interval.civil_end_time >= "{start_s}" AND '
            f'{name}.interval.civil_end_time < "{end_s}"'
        )
    if spec.record_type == "ecg":
        # ECG list filters only support >= on physical start_time.
        start_ts = f"{start_s}T00:00:00Z"
        return f'{name}.interval.start_time >= "{start_ts}"'
    if spec.record_type in {"exercise", "session", "mindfulness"}:
        return (
            f'{name}.interval.civil_start_time >= "{start_s}" AND '
            f'{name}.interval.civil_start_time < "{end_s}"'
        )
    if spec.record_type == "food":
        return ""
    return (
        f'{name}.interval.civil_start_time >= "{start_s}" AND '
        f'{name}.interval.civil_start_time < "{end_s}"'
    )


def _physical_filter(
    spec: DataTypeSpec,
    start_time: str | None,
    end_time: str | None,
) -> str:
    name = spec.filter_name
    clauses: list[str] = []
    if spec.record_type == "daily":
        raise HelperError(
            "Daily data types must be filtered with start_date/end_date, not timestamps.",
            code="invalid_filter",
        )
    if spec.record_type == "sample":
        field = f"{name}.sample_time.physical_time"
    elif spec.record_type == "sleep":
        field = f"{name}.interval.end_time"
    elif spec.record_type == "ecg":
        if end_time:
            raise HelperError(
                "ECG queries only support start_time (>=); end_time is not supported.",
                code="invalid_filter",
            )
        if not start_time:
            raise HelperError("ECG queries require start_time.", code="invalid_filter")
        return f'{name}.interval.start_time >= "{parse_rfc3339(start_time, field="start_time")}"'
    else:
        field = f"{name}.interval.start_time"
    if start_time:
        clauses.append(f'{field} >= "{parse_rfc3339(start_time, field="start_time")}"')
    if end_time:
        clauses.append(f'{field} < "{parse_rfc3339(end_time, field="end_time")}"')
    if not clauses:
        raise HelperError("A start_time or end_time is required.", code="invalid_filter")
    return " AND ".join(clauses)
