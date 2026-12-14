"""Terrain tiles kept by the digest of their own inputs, so a rebuild makes again only
the tiles whose inputs changed (step 2 of "Rebuilding only what an edit touches",
docs/PLAN.md; docs/spikes/109-tile-store.md).

A tile (``saearth.build.tilework``) is made by ``make_tile`` from two things only: the
map's frozen ``TileContext`` and the tile's own ``TileInputs``. Nothing else crosses
into a worker process, so nothing else can shape a tile, besides the engine's code, the
compiled module and the repository's ``data`` folder. A tile's key is therefore:

- the *shared* part, once per build: the store's format, the generator and engine
  versions, Python and the libraries that do the arithmetic (with the compiled
  module's digest, ``stages._native_digest``), the code digest (every engine source
  file and the ``data`` folder), and a strict digest of every field of the context but
  the output folder (``statedigest.strict_digest``: arrays by bytes, texts exactly,
  dicts in their order, the values a function's closure took);
- the tile's own part: a strict digest of its ``TileInputs``.

A key that matches stands for the same tile, byte for byte: the stored entry holds the
model files the tile wrote (named by its records: the parts and their stand-ins) and
its ``TileResult`` (the collision models, records, notes and counts; the seconds the
flat-ground pass took are kept as 0, they are only a note). The store lives in the map's
stored work (``stages/tiles``), so a ``--full`` build, which clears the stored work,
makes every tile again; the reuse audit's fresh run has a store of its own, empty.

With ``SAEARTH_REUSE_AUDIT=1`` every tile taken from the store is also made again, in a
folder of its own, and compared with the stored one (file names and bytes, and the
result); any difference fails the build (``TileAuditError``).

The store keeps the entries the last two builds used (one step back, so undoing an
edit finds its tiles) and removes the rest after each tiles stage.
"""

from __future__ import annotations

import dataclasses
import hashlib
import json
import os
import pickle
import shutil
import sys
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from saearth.build import statedigest

FORMAT = 1
STORE_DIR = "tiles"
"""The store's folder in a map's stored work (``stages.STORE_DIR``)."""
AUDIT_ENV = "SAEARTH_REUSE_AUDIT"
"""Set to 1: every tile taken from the store is made again and compared."""
INDEX_FILE = "index.json"
SUFFIX = ".tile"
NOT_KEYED = ("models",)
"""Context fields outside the key: where the tile's files are written."""


class TileAuditError(RuntimeError):
    """A tile taken from the store differs from the same tile made again: its key
    misses an input."""


@dataclass(frozen=True)
class Where:
    """Where a build keeps its tiles and the part of the key that is not the context:
    the store's folder and the engine (``stages.world_key``'s code and libraries)."""

    folder: Path
    code: str
    libraries: Mapping[str, str]


@dataclass(frozen=True)
class TileStore:
    """One build's view of the store: the folder, the shared part of every key, and
    whether reused tiles are audited."""

    folder: Path
    shared: str
    audit: bool = False
    fields: Mapping[str, str] = dataclasses.field(default_factory=dict)
    """The strict digest of each context field (the shells one by one): kept in the
    index, so a build can say which of them changed since the last one."""

    @classmethod
    def open(cls, where: Where, ctx: Any, audit: bool | None = None) -> TileStore:
        """The store for tiles made with the context ``ctx`` (a ``TileContext``)."""
        from saearth import GENERATOR_VERSION, __version__

        head = {
            "format": FORMAT,
            "generator_version": GENERATOR_VERSION,
            "engine_version": __version__,
            "python": sys.version.split()[0],
            "libraries": dict(where.libraries),
            "code": where.code,
        }
        values: dict[str, Any] = {}
        for f in dataclasses.fields(ctx):
            if f.name in NOT_KEYED:
                continue
            value = getattr(ctx, f.name)
            if f.name == "shells" and isinstance(value, Mapping):
                values[f.name] = list(value)  # the layers, in order
                values.update({f"shells.{k}": v for k, v in value.items()})
            else:
                values[f.name] = value
        digests = {name: statedigest.strict_digest(value) for name, value in values.items()}
        h = hashlib.sha256()
        h.update(json.dumps(head, sort_keys=True).encode())
        h.update(json.dumps(list(digests.items())).encode())
        if audit is None:
            audit = audit_on()
        return cls(Path(where.folder), h.hexdigest(), audit, digests)

    def key(self, inputs: Any) -> str:
        """The key of the tile with these ``TileInputs``."""
        h = hashlib.sha256()
        h.update(self.shared.encode())
        h.update(statedigest.strict_digest(inputs).encode())
        return h.hexdigest()

    def entry(self, key: str) -> Path:
        return self.folder / key[:2] / (key + SUFFIX)

    def has(self, key: str) -> bool:
        return self.entry(key).is_file()

    def load(self, key: str) -> tuple[list[tuple[str, bytes]], Any] | None:
        """(the tile's files as (name, bytes), its result), or None when the entry is
        missing or unreadable (the tile is made again then)."""
        try:
            with self.entry(key).open("rb") as handle:
                doc = pickle.load(handle)
        except Exception:  # missing, cut short, or of another engine: make it again
            return None
        if not isinstance(doc, dict) or doc.get("format") != FORMAT or doc.get("key") != key:
            return None
        return list(doc["files"]), doc["result"]

    def save(self, key: str, files: list[tuple[str, bytes]], result: Any) -> bool:
        """Store a tile made now; False when it could not be stored (the build goes on
        without it). Written under a name of its own, then renamed: a reader never sees
        half an entry."""
        final = self.entry(key)
        tmp = final.with_name(f"{final.name}.{os.getpid()}.partial")
        try:
            final.parent.mkdir(parents=True, exist_ok=True)
            doc = {"format": FORMAT, "key": key, "files": files, "result": stored_result(result)}
            tmp.write_bytes(pickle.dumps(doc, protocol=pickle.HIGHEST_PROTOCOL))
            tmp.replace(final)
        except Exception:
            tmp.unlink(missing_ok=True)
            return False
        return True

    def finish(self, keys: Iterable[str]) -> dict[str, Any]:
        """After the tiles stage: keep the entries of this build and of the build
        before it, remove the rest. Returns the count removed, the bytes kept, and the
        context fields that changed since the last build (``changed``; None when the
        store had no index)."""
        keys = sorted(set(keys))
        index = self.folder / INDEX_FILE
        previous: list[str] = []
        changed: list[str] | None = None
        try:
            doc = json.loads(index.read_text(encoding="utf-8"))
            if doc.get("format") == FORMAT:
                previous = [str(k) for k in doc.get("current") or []]
                before = doc.get("fields") or {}
                changed = sorted(
                    k for k in set(before) | set(self.fields) if before.get(k) != self.fields.get(k)
                )
        except (OSError, ValueError, AttributeError):
            previous = []
        keep = {self.entry(k).name for k in keys} | {self.entry(k).name for k in previous}
        removed = 0
        kept_bytes = 0
        if self.folder.is_dir():
            for sub in sorted(self.folder.iterdir()):
                if not sub.is_dir():
                    continue
                for path in sorted(sub.iterdir()):
                    if path.name in keep:
                        kept_bytes += path.stat().st_size
                    else:
                        path.unlink(missing_ok=True)
                        removed += 1
                if not any(sub.iterdir()):
                    sub.rmdir()
        self.folder.mkdir(parents=True, exist_ok=True)
        tmp = index.with_name(INDEX_FILE + ".partial")
        tmp.write_text(
            json.dumps(
                {
                    "format": FORMAT,
                    "current": keys,
                    "previous": previous,
                    "fields": dict(self.fields),
                }
            ),
            encoding="utf-8",
        )
        tmp.replace(index)
        return {"removed": removed, "bytes": kept_bytes, "changed": changed}


def audit_on() -> bool:
    return os.environ.get(AUDIT_ENV, "").strip() not in ("", "0")


def tile_files(result: Any) -> list[str]:
    """The model files a tile wrote (``tilework._write_part``): each part and its
    stand-in, in record order."""
    names = []
    for record in result.records:
        names.append(f"{record['name']}.dff")
        if record.get("lod"):
            names.append(f"{record['lod']}.dff")
    return names


def read_files(folder: Path, names: Iterable[str]) -> list[tuple[str, bytes]]:
    return [(name, (folder / name).read_bytes()) for name in names]


def write_files(folder: Path, files: Iterable[tuple[str, bytes]]) -> None:
    for name, data in files:
        (folder / name).write_bytes(data)


def stored_result(result: Any) -> Any:
    """The result as it is stored and compared: without the seconds of its flat-ground
    pass (a note of how long it took, not part of the tile)."""
    flat = dict(result.flat)
    if "seconds" in flat:
        flat["seconds"] = 0.0
    return dataclasses.replace(result, flat=flat)


def audit_tile(make: Any, ctx: Any, inputs: Any, store: TileStore, key: str, scratch: Path) -> Any:
    """Make the tile again in a folder of its own and compare it with the stored entry
    ``key``; raise ``TileAuditError`` on any difference. Returns the stored entry's
    (files, result)."""
    stored = store.load(key)
    if stored is None:
        raise TileAuditError(f"reuse audit: the stored tile {inputs.index} could not be read")
    files, result = stored
    fresh_dir = scratch / f"tile-audit-{inputs.index:03d}"
    shutil.rmtree(fresh_dir, ignore_errors=True)
    fresh_dir.mkdir(parents=True)
    try:
        fresh = make(dataclasses.replace(ctx, models=fresh_dir), inputs)
        fresh_files = sorted((p.name, p.read_bytes()) for p in fresh_dir.iterdir() if p.is_file())
    finally:
        shutil.rmtree(fresh_dir, ignore_errors=True)
    problems = []
    if sorted(files) != fresh_files:
        stored_names = {n: d for n, d in files}
        fresh_names = dict(fresh_files)
        differ = sorted(
            n
            for n in set(stored_names) | set(fresh_names)
            if stored_names.get(n) != fresh_names.get(n)
        )
        problems.append(f"files differ: {differ[:10]}")
    if sorted(n for n, _ in files) != sorted(tile_files(fresh)):
        problems.append("the stored files are not the ones the fresh tile names")
    if statedigest.strict_digest(stored_result(result)) != statedigest.strict_digest(
        stored_result(fresh)
    ):
        problems.append("its collision, records, notes or counts differ")
    if problems:
        raise TileAuditError(
            f"reuse audit: tile {inputs.index} taken from the store differs from the same "
            f"tile made again: {'; '.join(problems)}"
        )
    return files, result
