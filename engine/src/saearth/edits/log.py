"""The override log.

Every hand edit (from the UI, the CLI or an MCP client) is one JSON line appended to
edits.jsonl, keyed by a stable feature ID. Nothing is ever edited in place: undo and
redo are entries too. A build is the generated base with the log replayed on top, so
edits survive regeneration (rule 7).

Entry shapes (version 1):

    {"v":1,"seq":0,"op":"add","layer":"pois","feature":"geom:..","props":{..},"client":"ui"}
    {"v":1,"seq":1,"op":"set","layer":"buildings","feature":"gers:..","props":{..},"client":"ui"}
    {"v":1,"seq":2,"op":"delete","layer":"roads","feature":"osm:way/1","client":"mcp:name"}
    {"v":1,"seq":3,"op":"undo","client":"ui"}
    {"v":1,"seq":4,"op":"redo","client":"ui"}

"set" merges props into the feature; a null value removes that key.
"""

from __future__ import annotations

import copy
import json
import os
import time
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal, cast, get_args

from saearth._platform import FileLock
from saearth.edits.migrations import CURRENT_VERSION, migrate

EditOp = Literal["add", "set", "delete"]
EDIT_OPS: tuple[str, ...] = get_args(EditOp)
MARKER_OPS = ("undo", "redo")
LOCK_WAIT_S = 10.0
"""How long an append waits for another program that is writing the same log."""

# layer name -> feature id -> properties
Features = dict[str, dict[str, dict[str, Any]]]


class EditLogError(ValueError):
    """The log file is corrupt or an entry is invalid."""


class NothingToUndoError(LookupError):
    pass


class NothingToRedoError(LookupError):
    pass


@dataclass(frozen=True)
class Edit:
    seq: int
    op: EditOp
    layer: str
    feature: str
    props: Mapping[str, Any] = field(default_factory=dict)
    client: str = ""


@dataclass(frozen=True)
class Orphan:
    """An edit that no longer applies, for example because its feature is gone."""

    edit: Edit
    reason: str


@dataclass(frozen=True)
class ReplayResult:
    features: Features
    orphans: tuple[Orphan, ...]


class EditLog:
    def __init__(self, path: Path) -> None:
        self.path = path

    def entries(self) -> list[dict[str, Any]]:
        """Every raw entry in file order, upgraded to the current version."""
        if not self.path.exists():
            return []
        entries: list[dict[str, Any]] = []
        with self.path.open(encoding="utf-8") as handle:
            for line_no, line in enumerate(handle, start=1):
                if not line.strip():
                    continue
                try:
                    entry = json.loads(line)
                    if not isinstance(entry, dict):
                        raise ValueError("entry is not an object")
                    entry = migrate(entry)
                    _validate(entry, expected_seq=len(entries))
                except ValueError as exc:
                    raise EditLogError(f"{self.path}:{line_no}: {exc}") from exc
                entries.append(entry)
        return entries

    def append(
        self,
        op: EditOp,
        layer: str,
        feature: str,
        props: Mapping[str, Any] | None = None,
        *,
        client: str = "",
    ) -> Edit:
        """Append one edit. This also discards anything that could have been redone."""
        entry: dict[str, Any] = {"op": op, "layer": layer, "feature": feature, "client": client}
        if op != "delete":
            entry["props"] = dict(props or {})
        elif props:
            raise EditLogError("a delete edit takes no props")
        written = self._write(entry)
        return _to_edit(written)

    def undo(self, *, client: str = "") -> Edit:
        """Undo the most recent edit still in effect. Returns the edit that was undone."""
        applied, _ = _resolve(self.entries())
        if not applied:
            raise NothingToUndoError("nothing to undo")
        self._write({"op": "undo", "client": client})
        return applied[-1]

    def redo(self, *, client: str = "") -> Edit:
        """Redo the most recently undone edit. Returns the edit that was restored."""
        _, undone = _resolve(self.entries())
        if not undone:
            raise NothingToRedoError("nothing to redo")
        self._write({"op": "redo", "client": client})
        return undone[-1]

    def effective(self) -> list[Edit]:
        """The edits in effect after resolving every undo and redo, oldest first."""
        return _resolve(self.entries())[0]

    def can_undo(self) -> bool:
        return bool(_resolve(self.entries())[0])

    def can_redo(self) -> bool:
        return bool(_resolve(self.entries())[1])

    def replay(self, base: Features) -> ReplayResult:
        return replay(base, self.effective())

    def _write(self, entry: dict[str, Any]) -> dict[str, Any]:
        """Append under a lock between processes: the app's engine and an assistant's
        (MCP) work on the same library, and two appends that both counted the same
        number of entries would write the same seq and make the log unreadable."""
        lock = FileLock(self.path.with_name(self.path.name + ".lock"))
        deadline = time.monotonic() + LOCK_WAIT_S
        while not lock.acquire():
            if time.monotonic() > deadline:
                raise EditLogError(f"{self.path}: another program is writing this log")
            time.sleep(0.02)
        try:
            return self._write_locked(entry)
        finally:
            lock.release()

    def _write_locked(self, entry: dict[str, Any]) -> dict[str, Any]:
        existing = self.entries()
        entry = {"v": CURRENT_VERSION, "seq": len(existing), **entry}
        try:
            _validate(entry, expected_seq=len(existing))
            line = json.dumps(entry, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
        except (TypeError, ValueError) as exc:
            raise EditLogError(f"invalid edit: {exc}") from exc
        with self.path.open("a", encoding="utf-8", newline="\n") as handle:
            handle.write(line + "\n")
            handle.flush()
            os.fsync(handle.fileno())
        return entry


def replay(base: Features, edits: Iterable[Edit]) -> ReplayResult:
    """Apply edits to a copy of the generated base. Edits that no longer fit are
    reported as orphans instead of failing the build."""
    features: Features = copy.deepcopy(base)
    orphans: list[Orphan] = []
    for edit in edits:
        layer = features.setdefault(edit.layer, {})
        present = edit.feature in layer
        if edit.op == "add":
            if present:
                orphans.append(Orphan(edit, "feature already exists"))
            else:
                layer[edit.feature] = copy.deepcopy(dict(edit.props))
        elif edit.op == "set":
            if not present:
                orphans.append(Orphan(edit, "feature not found"))
                continue
            target = layer[edit.feature]
            for key, value in edit.props.items():
                if value is None:
                    target.pop(key, None)
                else:
                    target[key] = copy.deepcopy(value)
        else:
            if present:
                del layer[edit.feature]
            else:
                orphans.append(Orphan(edit, "feature not found"))
    return ReplayResult(features, tuple(orphans))


def _resolve(entries: Iterable[Mapping[str, Any]]) -> tuple[list[Edit], list[Edit]]:
    """Walk the log and return (edits in effect, undone edits that can be redone)."""
    applied: list[Edit] = []
    undone: list[Edit] = []
    for entry in entries:
        op = entry["op"]
        if op == "undo":
            if not applied:
                raise EditLogError(f"seq {entry['seq']}: undo with nothing to undo")
            undone.append(applied.pop())
        elif op == "redo":
            if not undone:
                raise EditLogError(f"seq {entry['seq']}: redo with nothing to redo")
            applied.append(undone.pop())
        else:
            applied.append(_to_edit(entry))
            undone.clear()
    return applied, undone


def _to_edit(entry: Mapping[str, Any]) -> Edit:
    return Edit(
        seq=entry["seq"],
        op=cast(EditOp, entry["op"]),
        layer=entry["layer"],
        feature=entry["feature"],
        props=entry.get("props", {}),
        client=entry.get("client", ""),
    )


def _validate(entry: Mapping[str, Any], *, expected_seq: int) -> None:
    if entry.get("seq") != expected_seq:
        raise ValueError(f"expected seq {expected_seq}, found {entry.get('seq')!r}")
    op = entry.get("op")
    if not isinstance(entry.get("client", ""), str):
        raise ValueError("client must be a string")
    if op in MARKER_OPS:
        return
    if op not in EDIT_OPS:
        raise ValueError(f"unknown op: {op!r}")
    for key in ("layer", "feature"):
        value = entry.get(key)
        if not isinstance(value, str) or not value:
            raise ValueError(f"{key} must be a non-empty string")
    props = entry.get("props", {})
    if not isinstance(props, dict) or not all(isinstance(key, str) for key in props):
        raise ValueError("props must be an object with string keys")
    if op == "delete" and props:
        raise ValueError("a delete edit takes no props")
