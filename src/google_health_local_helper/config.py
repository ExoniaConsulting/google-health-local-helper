"""Non-secret local configuration with strict filesystem permissions."""

from __future__ import annotations

import json
import os
import platform
from pathlib import Path

from google_health_local_helper.constants import CONFIG_DIR_MODE, CONFIG_FILE_MODE, PACKAGE_NAME
from google_health_local_helper.errors import ConfigError


def default_config_dir() -> Path:
    override = os.environ.get("GOOGLE_HEALTH_HELPER_HOME")
    if override:
        return Path(override).expanduser()
    if platform.system() == "Darwin":
        return Path.home() / "Library" / "Application Support" / PACKAGE_NAME
    xdg = os.environ.get("XDG_CONFIG_HOME")
    if xdg:
        return Path(xdg) / PACKAGE_NAME
    return Path.home() / ".config" / PACKAGE_NAME


def ensure_config_dir(path: Path | None = None) -> Path:
    config_dir = path or default_config_dir()
    config_dir.mkdir(parents=True, exist_ok=True)
    os.chmod(config_dir, CONFIG_DIR_MODE)
    mode = config_dir.stat().st_mode & 0o777
    if mode != CONFIG_DIR_MODE:
        raise ConfigError(
            f"Config directory permissions must be 0700; found {oct(mode)}."
        )
    return config_dir


def config_file_path(config_dir: Path | None = None) -> Path:
    return (config_dir or default_config_dir()) / "config.json"


def load_config(config_dir: Path | None = None) -> dict:
    path = config_file_path(config_dir)
    if not path.exists():
        return {}
    _assert_file_mode(path)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ConfigError("Unable to read local config.json.") from exc
    if not isinstance(data, dict):
        raise ConfigError("config.json must contain a JSON object.")
    _reject_secret_fields(data)
    return data


def save_config(data: dict, config_dir: Path | None = None) -> Path:
    _reject_secret_fields(data)
    directory = ensure_config_dir(config_dir)
    path = config_file_path(directory)
    tmp = path.with_suffix(".json.tmp")
    payload = json.dumps(data, indent=2, sort_keys=True) + "\n"
    if tmp.exists():
        tmp.unlink()
    fd = os.open(str(tmp), os.O_WRONLY | os.O_CREAT | os.O_EXCL, CONFIG_FILE_MODE)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
    except Exception:
        try:
            tmp.unlink()
        except OSError:
            pass
        raise
    tmp.replace(path)
    os.chmod(path, CONFIG_FILE_MODE)
    _assert_file_mode(path)
    return path


def _assert_file_mode(path: Path) -> None:
    mode = path.stat().st_mode & 0o777
    if mode != CONFIG_FILE_MODE:
        raise ConfigError(f"{path.name} permissions must be 0600; found {oct(mode)}.")


def _reject_secret_fields(data: dict) -> None:
    forbidden = {
        "access_token",
        "refresh_token",
        "client_secret",
        "client_id",
        "authorization",
        "token",
    }
    lowered = {str(key).lower() for key in data}
    leaked = sorted(forbidden & lowered)
    if leaked:
        raise ConfigError(
            "Refusing to write secret fields to config.json: " + ", ".join(leaked)
        )
