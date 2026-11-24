"""Upgrade override-log entries written by older versions.

The log file itself is never rewritten; old entries are upgraded in memory as they are
read. Add one function per version step to MIGRATIONS when the entry format changes.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

CURRENT_VERSION = 1

# MIGRATIONS[n] upgrades an entry from version n to version n + 1.
MIGRATIONS: dict[int, Callable[[dict[str, Any]], dict[str, Any]]] = {}


def migrate(entry: dict[str, Any]) -> dict[str, Any]:
    version = entry.get("v")
    if not isinstance(version, int) or isinstance(version, bool) or version < 1:
        raise ValueError(f"entry has no valid version: {version!r}")
    if version > CURRENT_VERSION:
        raise ValueError(
            f"entry version {version} is newer than this engine understands ({CURRENT_VERSION})"
        )
    while version < CURRENT_VERSION:
        entry = MIGRATIONS[version](entry)
        version += 1
        entry["v"] = version
    return entry
