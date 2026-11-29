"""Per-user settings: the choices a user makes in the app's first-run setup.

One small JSON file per user (``saearth._platform.default_settings_path``, or
``SAEARTH_SETTINGS``). It holds where the game is and where the work copy is, and
whether online place search is allowed. Never a game file, never inside the game
folder. ``local/dev.env`` is a developer convenience and is not read here.

An environment variable (``SAEARTH_SA_INSTALL``, ``SAEARTH_WORK_COPY``) wins over the
file; ``resolve`` says which one a value came from so the app can tell the user.
"""

from __future__ import annotations

import json
import os
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from saearth.config import Config

SETTINGS_VERSION = 1

Source = Literal["environment", "settings", "unset"]

_KEYS = {"game_folder": str, "work_copy": str, "place_search_online": bool, "library": str}


class SettingsError(RuntimeError):
    """The settings file cannot be read or written."""


def load(path: Path | None) -> dict[str, Any]:
    """The stored settings (an empty dict when there is no file yet). Unknown keys and
    values of the wrong type are ignored, so a damaged file never stops the engine."""
    if path is None or not path.is_file():
        return {}
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return {}
    if not isinstance(doc, dict):
        return {}
    return {k: v for k, v in doc.items() if k in _KEYS and isinstance(v, _KEYS[k])}


def update(path: Path | None, **values: Any) -> dict[str, Any]:
    """Change some settings (None removes a key) and write the file atomically."""
    if path is None:
        raise SettingsError("no settings file is configured for this engine")
    current = load(path)
    for key, value in values.items():
        if key not in _KEYS:
            raise SettingsError(f"unknown setting {key!r}")
        if value is None:
            current.pop(key, None)
        elif not isinstance(value, _KEYS[key]):
            raise SettingsError(f"setting {key!r} has the wrong type")
        else:
            current[key] = value
    doc = {"version": SETTINGS_VERSION, **dict(sorted(current.items()))}
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        handle, tmp = tempfile.mkstemp(dir=path.parent, prefix=".settings-", suffix=".tmp")
        with os.fdopen(handle, "w", encoding="utf-8", newline="\n") as out:
            out.write(json.dumps(doc, indent=2, ensure_ascii=False) + "\n")
        Path(tmp).replace(path)
    except OSError as exc:
        raise SettingsError(f"could not write the settings file {path}: {exc}") from exc
    return current


@dataclass(frozen=True)
class Resolved:
    game_folder: Path | None
    game_folder_source: Source
    work_copy: Path | None
    work_copy_source: Source
    place_search_online: bool


def resolve(config: Config) -> Resolved:
    """The effective paths now: the environment first, then the settings file."""
    stored = load(config.settings_path)
    game, game_source = _pick(config.sa_install, stored.get("game_folder"))
    copy, copy_source = _pick(config.work_copy, stored.get("work_copy"))
    return Resolved(game, game_source, copy, copy_source, stored.get("place_search_online", True))


def library_dir(config: Config) -> tuple[Path, Source]:
    """Where the maps are kept now, and who said so: a folder given from outside
    ("environment": ``SAEARTH_LIBRARY`` or ``--library``), the folder chosen in the app
    ("settings"), or the per-user default ("unset"). Read at call time, like the game
    folder: the app can change it while the engine runs."""
    if config.library_fixed:
        return config.library, "environment"
    stored = load(config.settings_path).get("library")
    if stored:
        return Path(stored), "settings"
    return config.library, "unset"


def _pick(from_env: Path | None, stored: str | None) -> tuple[Path | None, Source]:
    if from_env is not None:
        return from_env, "environment"
    if stored:
        return Path(stored), "settings"
    return None, "unset"
