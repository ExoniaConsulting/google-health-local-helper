# google-health-local-helper

Local, strictly read-only macOS MCP server and CLI for the **Google Health API v4** (`https://health.googleapis.com/v4`). This API replaced the legacy Fitbit Web API.

Each person runs their own install on their own Mac, with their own personal Google Account. There is no shared cloud relay, no third-party server, and no write access to Google Health data.

- Pete: Mac
- Carol: MacBook Air

Version: **1.0.0**

## Architecture

```
MCP client (Claude Desktop, Cursor, etc.)
        │  JSON-RPC 2.0 over stdio
        ▼
google-health-local-helper mcp
        │  HTTPS GET (and read-only POST rollups)
        ▼
https://health.googleapis.com/v4/...
        ▲
        │  OAuth 2.0 Desktop + PKCE
google-health-local-helper auth
        │
        ▼
macOS Keychain  (tokens + Desktop client credentials)
```

The helper is a Python 3.12+ package with **no third-party runtime dependencies**. The CLI covers `auth`, `status`, `revoke`, `doctor`, `mcp`, and `version`.

## Security model

The helper fails closed.

1. **OAuth 2.0 Desktop + PKCE (`S256`) + `state`.** Authorization uses an ephemeral listener bound only to `127.0.0.1`. The listener shuts down immediately after the callback, or after a 5-minute timeout.
2. **macOS Keychain storage.** Access token, refresh token, expiry, granted scopes, and imported Desktop OAuth client credentials are stored under service `com.exonia.google-health-local-helper`. Tokens are never written to disk in plaintext. Unit tests inject an in-memory store so they run on Linux/CI without Keychain.
3. **Hard-coded read-only enforcement.**
   - Write, unknown, and non-allowlisted scopes are rejected at config, auth, token-load, and refresh time.
   - The HTTP client allows HTTPS only, to:
     - `https://health.googleapis.com/v4/...` read paths
     - `https://oauth2.googleapis.com/token`
     - `https://oauth2.googleapis.com/revoke`
   - Health API `POST` is allowed only for the official read-only aggregation methods `dataPoints:rollUp` and `dataPoints:dailyRollUp`.
   - Create, patch, batchDelete, webhook subscriber, `v4beta`, and Smart Health Link paths are rejected.
   - Redirects to non-allowlisted hosts are refused. Requests time out.
4. **No secret leakage.** Access tokens, refresh tokens, client secrets, and raw `Authorization` headers are never written to stdout, stderr, logs, error messages, or MCP tool responses.
5. **Local file permissions.** The config directory is `0700`. Non-secret `config.json` is `0600`. Secret fields are refused in that file.

## Verified Google Health API v4 surface

Verified against official docs on 2026-12-28:

- Scopes: https://developers.google.com/health/scopes
- REST reference: https://developers.google.com/health/reference/rest
- Discovery: https://health.googleapis.com/$discovery/rest?version=v4
- Data types: https://developers.google.com/health/data-types
- Filters: https://developers.google.com/health/filters
- Setup: https://developers.google.com/health/setup

### Requested read-only scopes

The owner confirmed these nine scopes. Each URI below matches the official Health API scope list:

1. `https://www.googleapis.com/auth/googlehealth.activity_and_fitness.readonly`
2. `https://www.googleapis.com/auth/googlehealth.health_metrics_and_measurements.readonly`
3. `https://www.googleapis.com/auth/googlehealth.sleep.readonly`
4. `https://www.googleapis.com/auth/googlehealth.profile.readonly`
5. `https://www.googleapis.com/auth/googlehealth.ecg.readonly`
6. `https://www.googleapis.com/auth/googlehealth.irn.readonly`
7. `https://www.googleapis.com/auth/googlehealth.nutrition.readonly`
8. `https://www.googleapis.com/auth/googlehealth.mindfulness.readonly`
9. `https://www.googleapis.com/auth/googlehealth.location.readonly`

The helper also requests a tenth official read-only scope:

10. `https://www.googleapis.com/auth/googlehealth.settings.readonly`

`GET /v4/users/me/settings` and paired-device reads require `settings.readonly`. `profile.readonly` does not cover settings.

### Documented v4 nuances

- **POST is required for read-only aggregation.** `users.dataTypes.dataPoints.rollUp` and `dailyRollUp` are `POST` methods that only read and aggregate. They are the only Health API POST paths on the allowlist.
- **GPS routes** are exported with `GET /v4/users/me/dataTypes/exercise/dataPoints/{id}:exportExerciseTcx?alt=media`. This requires both an activity scope and `location.readonly`. The MCP tool requires an explicit exercise ID.
- **Filter naming:** URL data types use kebab case (`body-fat`); filter identifiers use snake case (`body_fat`).
- **Sleep** is filtered by interval **end** time. `list` for `sleep` does not support `dataSourceFamily`; use reconcile instead.
- **ECG** list filters support only `electrocardiogram.interval.start_time >= ...`.
- **Page sizes:** `exercise` and `sleep` default and max out at 25. Other list endpoints allow larger pages; this helper caps MCP pages to protect LLM context.
- **Rollup range limits:** 14 days for `calories-in-heart-rate-zone`, `heart-rate`, `active-minutes`, and `total-calories`; 90 days for other rollup types.
- **`nutrition.readonly`:** the official scopes page and REST method docs list this scope. The live v4 discovery document currently lists `nutrition.writeonly` on several methods and omits `nutrition.readonly` from its OAuth scope map. This helper still requests `nutrition.readonly`, matching the human-readable REST docs.
- **`mindfulness-session` and `skin-temperature-sensors`** are labeled **v4beta** on the official data-type table. Stable v4 exposes `daily-sleep-temperature-derivations` for skin-temperature summaries. The mindfulness MCP tool calls the v4 path and reports the API error if the stable channel rejects that data type.
- **Fitbit Web API** support ended 2026-09-30 and the legacy endpoints were turned off 2026-11-02 (`HTTP 410`). Existing Fitbit tokens cannot be reused; each user must complete Google OAuth.
- **Refresh tokens:** Google issues 7-day refresh tokens while an OAuth app is in Testing. Publishing the External consent screen to **Production** (unverified, under the ~100-user cap) is what keeps personal-use refresh tokens long-lived.
- Google Health does **not** support Google Workspace accounts. Use personal Google Accounts.

### Allowlisted read endpoints

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/v4/users/me/identity` | Health user ID |
| GET | `/v4/users/me/profile` | Profile |
| GET | `/v4/users/me/settings` | Settings |
| GET | `/v4/users/me/irnProfile` | IRN profile |
| GET | `/v4/users/me/pairedDevices` | Paired trackers/watches |
| GET | `/v4/users/me/dataTypes/{type}/dataPoints` | List data points |
| GET | `/v4/users/me/dataTypes/{type}/dataPoints/{id}` | Get one identifiable point |
| GET | `/v4/users/me/dataTypes/{type}/dataPoints:reconcile` | Reconciled stream |
| GET | `/v4/users/me/dataTypes/exercise/dataPoints/{id}:exportExerciseTcx` | GPS route TCX |
| POST | `/v4/users/me/dataTypes/{type}/dataPoints:rollUp` | Physical-time rollup |
| POST | `/v4/users/me/dataTypes/{type}/dataPoints:dailyRollUp` | Civil-day rollup |

## Install

On each Mac (Pete and Carol):

```bash
# Python 3.12 or newer is required
python3 --version

cd /path/to/google-health-local-helper
python3 -m pip install --user .
```

Confirm:

```bash
google-health-local-helper version
# 1.0.0
```

If the script is not on `PATH`, use:

```bash
python3 -m google_health_local_helper version
```

Complete Google Cloud setup first: [docs/google-cloud-setup.md](docs/google-cloud-setup.md). Carol can follow the shorter [docs/carol-setup.md](docs/carol-setup.md).

## CLI usage

Import the Desktop OAuth client JSON and authorize in the system browser:

```bash
google-health-local-helper auth --client-secrets ~/Downloads/client_secret_XXXX.json
```

The helper copies the client ID and secret into Keychain. After a successful import you can delete the downloaded JSON.

Other commands:

```bash
google-health-local-helper status    # connection status; never prints tokens
google-health-local-helper doctor    # local security and config checks
google-health-local-helper revoke    # revoke Google tokens and clear Keychain tokens
google-health-local-helper mcp       # stdio MCP server
google-health-local-helper version
```

`auth --no-browser` prints the authorization URL without opening a browser.

Non-secret config lives in:

```
~/Library/Application Support/google-health-local-helper/
```

## MCP client wiring

### Claude Desktop

Edit `~/Library/Application Support/Claude/claude_desktop_config.json`:

```json
{
  "mcpServers": {
    "google-health": {
      "command": "google-health-local-helper",
      "args": ["mcp"]
    }
  }
}
```

If the console script is not on Claude's `PATH`, use the absolute interpreter path:

```json
{
  "mcpServers": {
    "google-health": {
      "command": "/usr/bin/python3",
      "args": ["-m", "google_health_local_helper", "mcp"]
    }
  }
}
```

Restart Claude Desktop after saving.

### Cursor

Add the same server to Cursor MCP settings, with command `google-health-local-helper` and args `["mcp"]`.

The MCP server speaks JSON-RPC 2.0 over stdio with newline-delimited JSON framing (one compact message per line). `health_connection_status` never returns tokens or secrets.

### Tools

| Tool | What it reads |
| --- | --- |
| `health_connection_status` | Local auth status, granted scopes |
| `health_get_identity` | Health user ID |
| `health_get_profile` | Profile |
| `health_get_settings` | Settings |
| `health_list_paired_devices` | Trackers and watches |
| `health_list_data_types` | Allowlisted data-type catalog |
| `health_list_steps` / `health_list_distance` / `health_list_active_zone_minutes` | Activity intervals |
| `health_list_exercises` | Workouts |
| `health_daily_rollup` / `health_rollup` | Aggregated activity, calories, heart rate, and other rollup types |
| `health_list_sleep` / `health_reconcile_sleep` | Sleep sessions, stages, duration |
| `health_list_heart_rate` | Heart-rate samples |
| `health_list_resting_heart_rate` | Daily resting HR |
| `health_list_hrv` | Daily HRV |
| `health_list_spo2` | Daily SpO2 |
| `health_list_breathing_rate` | Daily respiratory rate |
| `health_list_skin_temperature` | Daily sleep temperature derivations |
| `health_list_weight` / `health_list_body_fat` | Body composition |
| `health_list_vo2_max` | Cardio fitness |
| `health_list_ecg` | ECG sessions |
| `health_get_irn` | IRN profile and notifications |
| `health_list_nutrition` / `health_list_hydration` | Nutrition and hydration |
| `health_list_mindfulness` | Mindfulness sessions |
| `health_export_exercise_tcx` | GPS route for one exercise ID |
| `health_get_data_point` / `health_list_data_points` | Generic allowlisted reads |

List tools accept ISO-8601 `start_date` / `end_date` (default: last 7 days), optional RFC 3339 timestamps, `page_size`, and `page_token`. Responses are truncated if they would flood the model context.

## Troubleshooting

| Symptom | What to try |
| --- | --- |
| `macOS Keychain is required` | Run on macOS. Linux is supported only for unit tests with the in-memory store. |
| Browser shows `redirect_uri_mismatch` | Recreate the OAuth client as **Desktop app**, not Web application. |
| `invalid_grant` or auth loop | Run `revoke`, then `auth` again. Confirm the Google Health mobile app is signed in with the same personal Google Account. |
| `ACCOUNT_NOT_LINKED` | Open the Google Health / Fitbit mobile app and finish linking the personal Google Account before OAuth. |
| Consent screen says the app is unverified | Expected in Production/unverified mode. Click Advanced, then continue. See [docs/google-cloud-setup.md](docs/google-cloud-setup.md). |
| Refresh token dies after 7 days | The consent screen is still in Testing. Publish to Production. |
| `403 MISSING_OAUTH_SCOPE` | Re-run `auth` and grant the missing read-only scope. Partial consent is allowed; only tools for granted scopes will succeed. |
| Settings or devices fail | Confirm `settings.readonly` was added on the Data Access page and granted at consent. |
| MCP client cannot start the server | Use an absolute path to `google-health-local-helper` or `python3`. Run `doctor` in Terminal first. |
| Empty data | Wear/sync the tracker, then retry. Google Health data appears only after the phone app syncs. |

Privacy policy and homepage text for the Google Cloud consent screen: [docs/PRIVACY.md](docs/PRIVACY.md).

## Tests

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -v
```

The suite covers PKCE and state checks, loopback callback handling, the scope allowlist, the HTTP allowlist, token refresh, Keychain storage abstraction, secret-leak guards, and MCP tool discovery/execution with mocked v4 responses. Tests make no Google network calls and do not launch a browser.
