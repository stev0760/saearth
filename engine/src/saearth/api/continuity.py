"""Local, explicit progress transfers. Never write into a save directory."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from saearth._platform import FileLock
from saearth.api.build import LOCK_FILE, _copy
from saearth.api.registry import INVALID_INPUT, EngineContext, EngineError, engine_function
from saearth.api.services import _write_atomic
from saearth.build import continuity as c
from saearth.build import rebuildplan, runner
from saearth.library import MapEntry

BUILD = re.compile(r"[a-f0-9]{16}")
SLOT = re.compile(r"GTASAsf[1-8]\.b")


def _index(entry: MapEntry, build: str) -> dict[str, Any] | None:
    if not BUILD.fullmatch(build):
        raise ValueError("Invalid build ID.")
    path = entry.path / "save-index" / (build + ".json")
    if not path.is_file():
        return None
    doc = json.loads(path.read_text(encoding="utf8"))
    if not isinstance(doc, dict) or doc.get("format") != c.FORMAT:
        raise ValueError("Unsupported build index.")
    return doc


def _slots(ctx: EngineContext, entry: MapEntry) -> dict[str, Path]:
    copy = Path(_copy(ctx)).resolve()
    root = copy / "saearth-saves" / entry.map_id
    if not root.is_dir() or root.resolve() != root:
        return {}
    return {
        f"{p.parent.name}/{p.name}": p
        for p in sorted(root.glob("*/GTASAsf*.b"))
        if BUILD.fullmatch(p.parent.name)
        and SLOT.fullmatch(p.name)
        and p.is_file()
        and p.resolve() == p
    }


@engine_function(read_only=True)
def preview_progress(ctx: EngineContext, map_id: str, slot: str = "") -> dict[str, Any]:
    """List local saves for this map or preview one against the last compiled build.
    A slot is an identifier returned by the list. Old saves without an index offer cash only."""
    entry = ctx.library.open_map(map_id)
    try:
        slots = _slots(ctx, entry)
        build = rebuildplan.save_id(runner.out_dir(entry))
        target = _index(entry, build) if build else None
        if not slot:
            return {
                "slots": list(slots),
                "ready": target is not None,
                "active": (entry.model_dir / c.SEED).is_file(),
            }
        if target is None or slot not in slots:
            raise ValueError("Build this map first and select an available save.")
        source = _index(entry, slots[slot].parent.name)
        with slots[slot].open("rb") as f:
            saved = c.read_slot(f.read(c.SIZE + 1), source)
        preview = c.match(saved, source, target)
        return {**preview, "review": c.signature(preview)}
    except (OSError, ValueError, TypeError, KeyError, IndexError) as exc:
        raise EngineError(INVALID_INPUT, f"Cannot preview this transfer. {exc}") from exc


@engine_function()
def set_progress_transfer(
    ctx: EngineContext, map_id: str, slot: str, review: str
) -> dict[str, Any]:
    """Use the reviewed progress for New Game after rebuilding. Empty slot and review clear it.
    Never changes an existing save. The setting remains local until cleared."""
    entry = ctx.library.open_map(map_id)
    lock = FileLock(entry.path / LOCK_FILE)
    if not lock.acquire():
        raise EngineError(INVALID_INPUT, "Wait for the current build to finish.")
    try:
        path = entry.model_dir / c.SEED
        if not slot and not review:
            path.unlink(missing_ok=True)
            return {"active": False}
        preview = preview_progress(ctx, map_id, slot)
        if not slot or preview["review"] != review:
            raise EngineError(INVALID_INPUT, "The source or target changed. Preview again.")
        _write_atomic(path, preview["seed"])
        return {"active": True}
    finally:
        lock.release()
