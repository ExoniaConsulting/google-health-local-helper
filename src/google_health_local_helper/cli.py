"""Command-line interface for the local Google Health helper."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from google_health_local_helper.config import default_config_dir, ensure_config_dir, save_config
from google_health_local_helper.doctor import run_doctor
from google_health_local_helper.errors import HelperError
from google_health_local_helper.http_client import HttpClient
from google_health_local_helper.mcp_server import run_stdio_server
from google_health_local_helper.oauth import (
    authorization_status,
    import_client_secrets,
    revoke_tokens,
    run_auth_flow,
)
from google_health_local_helper.redaction import redact_obj, redact_text
from google_health_local_helper.storage import SecretStore, default_store
from google_health_local_helper.version import __version__


def main(argv: list[str] | None = None, store: SecretStore | None = None, http: HttpClient | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    try:
        secret_store = store or default_store()
        client = http or HttpClient()
        if args.command == "version":
            print(__version__)
            return 0
        if args.command == "auth":
            return _cmd_auth(args, secret_store, client)
        if args.command == "status":
            _print_json(authorization_status(secret_store))
            return 0
        if args.command == "revoke":
            _print_json(revoke_tokens(client, secret_store))
            return 0
        if args.command == "doctor":
            report = run_doctor(secret_store)
            _print_json(report)
            return 0 if report.get("ok") else 1
        if args.command == "mcp":
            run_stdio_server(store=secret_store, http=client)
            return 0
        parser.print_help()
        return 2
    except HelperError as exc:
        print(redact_text(exc.message), file=sys.stderr)
        return 1
    except BrokenPipeError:
        return 0


def _cmd_auth(args: argparse.Namespace, store: SecretStore, http: HttpClient) -> int:
    ensure_config_dir()
    if args.client_secrets:
        import_client_secrets(Path(args.client_secrets).expanduser(), store)
        save_config(
            {
                "helper_version": __version__,
                "client_imported": True,
                "config_dir": str(default_config_dir()),
            }
        )
    result = run_auth_flow(
        store,
        http,
        open_browser=not args.no_browser,
        printer=lambda message: print(redact_text(message)),
    )
    _print_json(result)
    return 0


def _print_json(payload: dict) -> None:
    print(json.dumps(redact_obj(payload), indent=2, sort_keys=True))


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="google-health-local-helper",
        description="Local, strictly read-only Google Health API v4 helper.",
    )
    sub = parser.add_subparsers(dest="command")
    sub.add_parser("version", help="Print the helper version.")
    auth = sub.add_parser("auth", help="Import a Desktop OAuth client and authorize.")
    auth.add_argument(
        "--client-secrets",
        help="Path to the downloaded Desktop OAuth client JSON file.",
    )
    auth.add_argument(
        "--no-browser",
        action="store_true",
        help="Print the authorization URL without opening a browser.",
    )
    sub.add_parser("status", help="Show authorization status without secrets.")
    sub.add_parser("revoke", help="Revoke tokens and clear Keychain token storage.")
    sub.add_parser("doctor", help="Run local security and configuration checks.")
    sub.add_parser("mcp", help="Run the stdio MCP server.")
    return parser
