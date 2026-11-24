"""The one place OS-specific behaviour is allowed to live."""

from __future__ import annotations

import sys
from collections.abc import Mapping
from pathlib import Path

APP_DIR_NAME = "saearth"


def default_library_dir(env: Mapping[str, str]) -> Path:
    """Per-user data directory used when SAEARTH_LIBRARY is unset."""
    if sys.platform == "win32":
        base = env.get("LOCALAPPDATA")
        root = Path(base) if base else Path.home() / "AppData" / "Local"
    else:
        base = env.get("XDG_DATA_HOME")
        root = Path(base) if base else Path.home() / ".local" / "share"
    return root / APP_DIR_NAME / "library"


def game_can_run_natively() -> bool:
    """The game, the runtime plugin and Sanny Builder are 32-bit Windows programs."""
    return sys.platform == "win32"
