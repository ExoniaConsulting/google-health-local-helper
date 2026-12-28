"""Read-only Google Health API v4 client."""

from __future__ import annotations

from urllib.parse import urlencode

from google_health_local_helper.catalog import (
    NO_DATA_SOURCE_FAMILY_LIST,
    require_operation,
)
from google_health_local_helper.constants import (
    DATA_SOURCE_FAMILIES,
    DEFAULT_PAGE_SIZE,
    HEALTH_BASE,
    MAX_PAGE_SIZE,
    ROLLUP_DEFAULT_RANGE_DAYS,
    ROLLUP_SHORT_RANGE_DAYS,
    SHORT_ROLLUP_TYPES,
    SLEEP_EXERCISE_MAX_PAGE_SIZE,
)
from google_health_local_helper.dates import (
    build_list_filter,
    civil_datetime_object,
    default_date_range,
    parse_rfc3339,
)
from google_health_local_helper.errors import ApiError, HelperError
from google_health_local_helper.http_client import HttpClient
from google_health_local_helper.oauth import get_valid_tokens
from google_health_local_helper.storage import SecretStore


class HealthApi:
    def __init__(self, store: SecretStore, http: HttpClient | None = None) -> None:
        self.store = store
        self.http = http or HttpClient()

    def _token(self) -> str:
        tokens = get_valid_tokens(self.http, self.store)
        return str(tokens["access_token"])

    def get_identity(self) -> object:
        return self.http.get_json(f"{HEALTH_BASE}/users/me/identity", access_token=self._token())

    def get_profile(self) -> object:
        return self.http.get_json(f"{HEALTH_BASE}/users/me/profile", access_token=self._token())

    def get_settings(self) -> object:
        return self.http.get_json(f"{HEALTH_BASE}/users/me/settings", access_token=self._token())

    def get_irn_profile(self) -> object:
        return self.http.get_json(f"{HEALTH_BASE}/users/me/irnProfile", access_token=self._token())

    def list_paired_devices(self, *, page_size: int | None = None, page_token: str | None = None) -> object:
        query: dict[str, str] = {}
        if page_size is not None:
            query["pageSize"] = str(min(max(page_size, 1), 100))
        if page_token:
            query["pageToken"] = page_token
        url = f"{HEALTH_BASE}/users/me/pairedDevices"
        if query:
            url = f"{url}?{urlencode(query)}"
        return self.http.get_json(url, access_token=self._token())

    def list_data_points(
        self,
        data_type: str,
        *,
        start_date: str | None = None,
        end_date: str | None = None,
        start_time: str | None = None,
        end_time: str | None = None,
        page_size: int | None = None,
        page_token: str | None = None,
        data_source_family: str | None = None,
        reconcile: bool = False,
    ) -> object:
        operation = "reconcile" if reconcile else "list"
        spec = require_operation(data_type, operation)
        params: dict[str, str] = {}
        filt = build_list_filter(
            spec,
            start_date=start_date,
            end_date=end_date,
            start_time=start_time,
            end_time=end_time,
        )
        if filt:
            params["filter"] = filt
        size = _page_size_for(data_type, page_size)
        params["pageSize"] = str(size)
        if page_token:
            params["pageToken"] = page_token
        family = _normalize_family(data_source_family)
        if family:
            if not reconcile and data_type in NO_DATA_SOURCE_FAMILY_LIST:
                raise HelperError(
                    f"{data_type} list does not support data_source_family; use reconcile for sleep.",
                    code="invalid_argument",
                )
            params["dataSourceFamily"] = family
        suffix = "dataPoints:reconcile" if reconcile else "dataPoints"
        url = f"{HEALTH_BASE}/users/me/dataTypes/{data_type}/{suffix}?{urlencode(params)}"
        return self.http.get_json(url, access_token=self._token())

    def get_data_point(self, data_type: str, data_point_id: str) -> object:
        require_operation(data_type, "get")
        _assert_id(data_point_id)
        url = f"{HEALTH_BASE}/users/me/dataTypes/{data_type}/dataPoints/{data_point_id}"
        return self.http.get_json(url, access_token=self._token())

    def daily_rollup(
        self,
        data_type: str,
        *,
        start_date: str | None = None,
        end_date: str | None = None,
        window_size_days: int = 1,
        page_size: int | None = None,
        page_token: str | None = None,
        data_source_family: str | None = None,
    ) -> object:
        spec = require_operation(data_type, "dailyRollUp")
        max_days = (
            ROLLUP_SHORT_RANGE_DAYS if data_type in SHORT_ROLLUP_TYPES else ROLLUP_DEFAULT_RANGE_DAYS
        )
        start, end = default_date_range(start_date, end_date, max_days=max_days)
        body: dict = {
            "range": {
                "start": civil_datetime_object(start),
                "end": civil_datetime_object(end),
            },
            "windowSizeDays": max(1, int(window_size_days)),
        }
        if page_size is not None:
            cap = 14 if data_type in SHORT_ROLLUP_TYPES else 90
            body["pageSize"] = min(max(int(page_size), 1), cap)
        if page_token:
            body["pageToken"] = page_token
        family = _normalize_family(data_source_family)
        if family:
            body["dataSourceFamily"] = family
        url = f"{HEALTH_BASE}/users/me/dataTypes/{spec.data_type}/dataPoints:dailyRollUp"
        return self.http.post_json(url, body, access_token=self._token())

    def rollup(
        self,
        data_type: str,
        *,
        start_time: str,
        end_time: str,
        window_size: str = "3600s",
        page_size: int | None = None,
        page_token: str | None = None,
        data_source_family: str | None = None,
    ) -> object:
        spec = require_operation(data_type, "rollUp")
        start = parse_rfc3339(start_time, field="start_time")
        end = parse_rfc3339(end_time, field="end_time")
        if not window_size.endswith("s"):
            raise HelperError("window_size must be a duration such as 60s or 3600s.", code="invalid_argument")
        body: dict = {
            "range": {"startTime": start, "endTime": end},
            "windowSize": window_size,
        }
        if page_size is not None:
            body["pageSize"] = min(max(int(page_size), 1), MAX_PAGE_SIZE)
        if page_token:
            body["pageToken"] = page_token
        family = _normalize_family(data_source_family)
        if family:
            body["dataSourceFamily"] = family
        url = f"{HEALTH_BASE}/users/me/dataTypes/{spec.data_type}/dataPoints:rollUp"
        return self.http.post_json(url, body, access_token=self._token())

    def export_exercise_tcx(self, exercise_id: str, *, partial_data: bool = False) -> dict:
        _assert_id(exercise_id)
        query = {"alt": "media"}
        if partial_data:
            query["partialData"] = "true"
        url = (
            f"{HEALTH_BASE}/users/me/dataTypes/exercise/dataPoints/"
            f"{exercise_id}:exportExerciseTcx?{urlencode(query)}"
        )
        response = self.http.get_bytes(
            url,
            access_token=self._token(),
            accept="application/tcx+xml, application/xml, text/xml, application/json",
        )
        text = response.text()
        truncated = False
        if len(text) > 60_000:
            text = text[:60_000]
            truncated = True
        return {
            "exercise_id": exercise_id,
            "content_type": response.headers.get("content-type", ""),
            "tcx": text,
            "truncated": truncated,
        }


def _page_size_for(data_type: str, page_size: int | None) -> int:
    cap = SLEEP_EXERCISE_MAX_PAGE_SIZE if data_type in {"sleep", "exercise"} else MAX_PAGE_SIZE
    if page_size is None:
        default = SLEEP_EXERCISE_MAX_PAGE_SIZE if data_type in {"sleep", "exercise"} else DEFAULT_PAGE_SIZE
        return min(default, cap)
    return min(max(int(page_size), 1), cap)


def _normalize_family(value: str | None) -> str | None:
    if not value:
        return None
    family = value.strip()
    prefix = "users/me/dataSourceFamilies/"
    if family.startswith(prefix):
        family = family[len(prefix) :]
    if family not in DATA_SOURCE_FAMILIES:
        raise HelperError(
            "data_source_family must be all-sources, google-wearables, google-sources, or self-sources.",
            code="invalid_argument",
        )
    return prefix + family


def _assert_id(value: str) -> None:
    if not value or value in {".", ".."} or any(ch in value for ch in "/:?#[]@"):
        raise HelperError("Invalid resource identifier.", code="invalid_argument")
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in value):
        raise HelperError("Invalid resource identifier.", code="invalid_argument")
    if len(value) > 128:
        raise HelperError("Resource identifier is too long.", code="invalid_argument")


# Imported by tests that want to assert ApiError remains available from this module.
__all__ = ["HealthApi", "ApiError"]
