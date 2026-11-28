"""The build log: what each stage did, in words and counts, one JSON object per line.

``build/build-log.jsonl`` in the library map. Durations never go into it (rule 8: the
same build writes the same log); they go only to the progress messages and to the
build status (``timings``), which is not part of the build output.

Code deep inside a stage that has something to say calls ``note``; it goes to the log
of the build running in this thread (a context variable), or nowhere outside a build.
Nothing in a build prints: the MCP front door talks over stdout.
"""

from __future__ import annotations

import contextvars
import json
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

LOG_FILE = "build-log.jsonl"


@dataclass
class BuildLog:
    echo: Callable[[str], None] | None = None
    """Also hand every message to this (the spike script prints them)."""
    entries: list[dict[str, Any]] = field(default_factory=list)
    stage: str = "setup"

    def note(self, message: str, stage: str | None = None, **counts: Any) -> None:
        entry: dict[str, Any] = {"stage": stage or self.stage, "message": message}
        if counts:
            entry["counts"] = counts
        self.entries.append(entry)
        if self.echo is not None:
            self.echo(message)

    def text(self) -> str:
        return "".join(
            json.dumps(e, ensure_ascii=False, sort_keys=True) + "\n" for e in self.entries
        )

    def write(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(self.text(), encoding="utf-8", newline="\n")


_CURRENT: contextvars.ContextVar[BuildLog | None] = contextvars.ContextVar(
    "saearth_build_log", default=None
)


@contextmanager
def logging_to(log: BuildLog) -> Iterator[BuildLog]:
    token = _CURRENT.set(log)
    try:
        yield log
    finally:
        _CURRENT.reset(token)


def note(message: str) -> None:
    """A note from inside a stage, for the running build's log."""
    log = _CURRENT.get()
    if log is not None:
        log.note(message)


def read_log(path: Path) -> list[dict[str, Any]]:
    if not path.is_file():
        return []
    out = []
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            out.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return out
