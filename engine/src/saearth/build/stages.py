"""Stored stage results: work a build has done, kept so that the next build does not
have to do it again (docs/spikes/70-fast-and-durable-builds.md).

A build runs its stages in order. At a cut point between two stages the work done so
far is stored in the map's build folder, keyed by everything that work read:

- the *static key*: the generator (a digest of the engine's code and the repository's
  ``data`` folder, and the versions of the libraries that do the arithmetic), the
  options, the recipe and the hand edits, each as the stages before the cut see them;
- the *files read*: every file the stages before the cut opened in the library (the
  map's layers, the download cache, the catalogue) and in the game folder, each with
  its size, modification time and SHA-256.

The next build compares both. When nothing the stored work read has changed, it copies
the stored output folder back, loads the stored state and runs only the stages after
the cut. The result is the same, byte for byte, as a full build (rule 8): the stages
after the cut run the same code on the same state either way, because a full build
also hands its state to them through the same store.

What the stages before a cut must not see is kept from them, so a change to it can
never make the stored work wrong: ``world_view`` removes the settings, the option and
the hand-edit layers that only the script and the small files after the cut use
(missions, gangs, side jobs, contacts, pins, weather, the starter house, start money).
A setting the stages before the cut do read (the safe houses' garages, which replace a
building's shape) stays in their view and in the key, so changing it rebuilds the world.

One cut point now: ``WORLD``, before the shops stage. Everything before it (ground,
roads, buildings, tiles, models) is the world; everything after it (shops, safe houses,
pickups, the script, the teleport places, the findings) is quick. The mechanism is the
same for more cut points later (a stopped build would then keep more of its work).

Files a build opens are seen through Python's audit hook (``sys.addaudithook``), for
the build's own thread only. Files a C library opens itself (GDAL, Arrow) are not
seen; the download cache keeps every such file under the SHA-256 of its content and
the manifests that name them are read by Python, so a changed download is still seen.
"""

from __future__ import annotations

import hashlib
import json
import os
import pickle
import shutil
import sys
import threading
from collections.abc import Iterable, Iterator, Mapping
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

STORE_DIR = "stages"
FORMAT = 1
WORLD = "world"
"""The cut point before the shops stage."""
WORLD_CUT_STAGE = "shops"

TAIL_SETTINGS = (
    "weather",
    "side_jobs",
    "pinned_places",
    "start_money",
    "weapon_tiers",
    "story",
)
"""Recipe settings only the stages after the world cut read."""
HOUSE_SETTING = "safe_houses"
TAIL_HOUSE_KEYS = ("starter", "saving")
"""Keys of the safe-house setting only the stages after the world cut read; its other
keys (on or off, garages, each house's garage) shape buildings and stay in the world."""
TAIL_EDIT_LAYERS = (
    "pickups",
    "story_contacts",
    "story_missions",
    "gang_zones",
    "pinned_places",
    "findings",
)
"""Hand-edit layers only the stages after the world cut read."""
TAIL_OPTIONS = ("side_jobs",)
"""Build options only the stages after the world cut read."""
LIBRARIES = ("numpy", "rwfury", "pyproj", "rasterio", "pyarrow", "uharfbuzz", "pydantic")

_DONE = "complete"


# --- what the stages before a cut see --------------------------------------------------


def world_settings(settings: Mapping[str, Any] | None) -> dict[str, Any]:
    """The recipe settings as the world stages see them."""
    out = {k: v for k, v in (settings or {}).items() if k not in TAIL_SETTINGS}
    house = out.get(HOUSE_SETTING)
    if isinstance(house, Mapping):
        house = {k: v for k, v in house.items() if k not in TAIL_HOUSE_KEYS}
        if house:
            out[HOUSE_SETTING] = house
        else:
            # Nothing but a starter house or saving was set: to the world that is the
            # same as no safe-house setting (``houses.house_settings``).
            del out[HOUSE_SETTING]
    return out


def world_view(opts: Any, inputs: Any) -> tuple[Any, Any]:
    """(options, build inputs) as the world stages see them: without what only the
    stages after the world cut read."""
    import dataclasses

    recipe = inputs.recipe.model_copy(update={"settings": world_settings(inputs.recipe.settings)})
    entry = inputs.map_entry
    if entry is not None:
        entry = dataclasses.replace(entry, recipe=recipe)
    edits = [e for e in inputs.edits if e.layer not in TAIL_EDIT_LAYERS]
    view = dataclasses.replace(inputs, recipe=recipe, map_entry=entry, edits=edits)
    return opts.model_copy(update=dict.fromkeys(TAIL_OPTIONS, "")), view


def world_key(opts: Any, inputs: Any) -> dict[str, Any]:
    """The static key of the world stages: what they read besides files. ``opts`` and
    ``inputs`` as ``world_view`` gives them."""
    from saearth import GENERATOR_VERSION, __version__

    recipe = inputs.recipe.to_dict()
    recipe = {k: v for k, v in recipe.items() if k not in ("generator_version", "snapshot_id")}
    edits = [
        {"op": e.op, "layer": e.layer, "feature": e.feature, "props": e.props} for e in inputs.edits
    ]
    return {
        "format": FORMAT,
        "generator_version": GENERATOR_VERSION,
        "engine_version": __version__,
        "python": sys.version.split()[0],
        "libraries": library_versions(),
        "code": code_digest(),
        "options": _digest_json(opts.to_json()),
        "recipe": _digest_json(recipe),
        "edits": _digest_json(edits),
    }


def library_versions() -> dict[str, str]:
    from importlib import metadata

    out = {}
    for name in LIBRARIES:
        try:
            out[name] = metadata.version(name)
        except metadata.PackageNotFoundError:
            out[name] = "none"
    return out


def code_digest() -> str:
    """SHA-256 over the engine's Python files and the repository's ``data`` folder (the
    presets, rules, fonts and textures the generator reads), by relative path."""
    package = Path(__file__).resolve().parents[1]
    h = hashlib.sha256()
    roots = [("engine", package)]
    if getattr(sys, "frozen", False):
        # A packaged engine has no source files to hash: its code is inside the
        # executable, so the executable stands for it.
        roots = []
        h.update(b"engine-executable\n")
        h.update(_file_sha(Path(sys.executable)).encode())
    data = package.parents[2] / "data"
    if data.is_dir():
        roots.append(("data", data))
    for tag, root in roots:
        files = sorted(
            p
            for p in root.rglob("*")
            if p.is_file() and "__pycache__" not in p.parts and p.suffix not in (".pyc", ".pyo")
        )
        for path in files:
            h.update(f"{tag}/{path.relative_to(root).as_posix()}\n".encode())
            h.update(_file_sha(path).encode())
    return h.hexdigest()


def _digest_json(value: Any) -> str:
    text = json.dumps(value, sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _file_sha(path: Path) -> str:
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


# --- the files a build opens ----------------------------------------------------------

_WATCH = threading.local()
_HOOKED = False
_HOOK_LOCK = threading.Lock()
_WRITE_FLAGS = os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND


_WRITERS: list[tuple[str, dict[str, int]]] = []
"""Active ``watching_writes`` blocks: (folder prefix, path -> number of its last
opening for writing)."""
_WRITERS_LOCK = threading.Lock()
_WRITE_SEQ = [0]
"""Counts openings for writing seen by ``watching_writes`` (``write_seq``)."""


def write_seq() -> int:
    """The number of the last opening for writing seen so far: a later opening has a
    higher one."""
    with _WRITERS_LOCK:
        return _WRITE_SEQ[0]


def _audit(event: str, args: tuple[Any, ...]) -> None:
    if event != "open":
        return
    seen = getattr(_WATCH, "seen", None)
    if seen is None and not _WRITERS:
        return
    try:
        path, mode, flags = args[0], args[1], args[2]
        if isinstance(path, int):
            return
        if isinstance(mode, str):
            write = any(c in mode for c in "wax+")
        else:
            write = bool(isinstance(flags, int) and flags & _WRITE_FLAGS)
        if not write:
            if seen is not None:
                seen.add(os.fsdecode(path))
            return
        if _WRITERS:
            full = write_key(os.fsdecode(path))
            with _WRITERS_LOCK:
                for prefix, written in _WRITERS:
                    if full.startswith(prefix):
                        _WRITE_SEQ[0] += 1
                        written[full] = _WRITE_SEQ[0]
    except Exception:  # an audit hook must never fail the call it watches
        return


def write_key(path: str | Path) -> str:
    """How ``watching_writes`` names a file: the absolute path, in the case and with the
    separators of the system. Not resolved: the audit hook runs on every opening, and
    the build names its own output folder the same way each time."""
    return os.path.normcase(os.path.abspath(path))  # noqa: PTH100 (no resolving here)


def _install_hook() -> None:
    global _HOOKED
    with _HOOK_LOCK:
        if not _HOOKED:
            sys.addaudithook(_audit)
            _HOOKED = True


@contextmanager
def watching_writes(folder: Path) -> Iterator[dict[str, int]]:
    """Collect the files under ``folder`` that Python code opens for writing inside the
    block, on any thread: ``os.path.normcase`` of the absolute path -> ``write_seq`` of
    its last opening. Files a native library writes itself are not seen; their new
    modification time shows them (``runner``)."""
    _install_hook()
    prefix = write_key(folder).rstrip("\\/") + os.sep
    written: dict[str, int] = {}
    entry = (prefix, written)
    with _WRITERS_LOCK:
        _WRITERS.append(entry)
    try:
        yield written
    finally:
        with _WRITERS_LOCK:
            _WRITERS.remove(entry)


@contextmanager
def watching_opens() -> Iterator[set[str]]:
    """Collect the paths of the files this thread opens for reading inside the block."""
    _install_hook()
    before = getattr(_WATCH, "seen", None)
    seen: set[str] = set()
    _WATCH.seen = seen
    try:
        yield seen
    finally:
        _WATCH.seen = before


# --- the store ------------------------------------------------------------------------


@dataclass
class Restored:
    """Stored work, copied back for a build that carries on after the cut."""

    state: dict[str, Any]
    log_entries: list[dict[str, Any]]
    reads: dict[str, list[str]]
    extra: dict[str, Any] = field(default_factory=dict)


@dataclass
class Verdict:
    """Whether stored work can be used, and if not why (plain words)."""

    usable: bool
    why: list[str]
    stored_bytes: int = 0


class StageStore:
    """The stored stage results of one library map (``<map>/build/stages``). ``roots``
    names the folders whose files count as inputs (the library and the game folder);
    files under the map's build folder are outputs, not inputs."""

    def __init__(
        self, build_dir: Path, roots: Mapping[str, Path], keyed: Iterable[Path] = ()
    ) -> None:
        self.dir = build_dir / STORE_DIR
        self.skip = build_dir.resolve()
        self.roots = {tag: Path(p).resolve() for tag, p in roots.items()}
        self.keyed = {Path(p).resolve() for p in keyed}
        """Files whose content the static key covers (not compared as files)."""
        self.restored: dict[str, tuple[int, int]] = {}
        """After ``load``: each file copied back into the output folder (relative POSIX
        path) with its size and modification time right after the copy."""
        self.saved: dict[str, tuple[int, int]] = {}
        self.saved_seq = 0
        """After ``save``: each file of the output folder stored (relative POSIX path)
        with the size and modification time of its stored copy, and ``write_seq`` just
        before the copy (a file opened for writing after it may differ from its copy)."""

    def path(self, name: str) -> Path:
        return self.dir / name

    def stored_bytes(self) -> int:
        if not self.dir.is_dir():
            return 0
        return sum(p.stat().st_size for p in self.dir.rglob("*") if p.is_file())

    def clear(self) -> None:
        shutil.rmtree(self.dir, ignore_errors=True)

    def check(self, name: str, key: Mapping[str, Any]) -> Verdict:
        """Can the stored work ``name`` stand in for running its stages with ``key``?"""
        folder = self.path(name)
        try:
            doc = json.loads((folder / "key.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return Verdict(False, ["nothing stored yet"])
        if not (folder / _DONE).is_file() or doc.get("format") != FORMAT:
            return Verdict(False, ["nothing stored yet"])
        why = _key_changes(doc.get("key") or {}, key)
        if why:
            return Verdict(False, why)
        changed = self._changed_files(doc.get("files") or [])
        if changed:
            return Verdict(False, [_files_why(changed)])
        return Verdict(True, [], int(doc.get("bytes") or 0))

    def save(
        self,
        name: str,
        key: Mapping[str, Any],
        *,
        state: Mapping[str, Any],
        out: Path,
        opened: set[str],
        log_entries: list[dict[str, Any]],
        reads: Mapping[str, list[str]],
        extra: Mapping[str, Any],
    ) -> None:
        """Store the work done up to the cut ``name``: the state the later stages need,
        the output folder as it is now, the log entries and the data read. Raises
        ``pickle.PicklingError`` (or another error) when the state cannot be stored;
        nothing half-written is left then."""
        self.dir.mkdir(parents=True, exist_ok=True)
        tmp = self.dir / (name + ".partial")
        shutil.rmtree(tmp, ignore_errors=True)
        tmp.mkdir()
        try:
            with (tmp / "state.pickle").open("wb") as handle:
                pickle.dump(dict(state), handle, protocol=pickle.HIGHEST_PROTOCOL)
            seq = write_seq()
            copied = _copy_tree(out, tmp / "out")
            side = {"log": log_entries, "reads": dict(reads), "extra": dict(extra)}
            (tmp / "side.json").write_text(
                json.dumps(side, ensure_ascii=False, sort_keys=True), encoding="utf-8"
            )
            files = self._file_list(opened, out)
            size = sum(p.stat().st_size for p in tmp.rglob("*") if p.is_file())
            doc = {"format": FORMAT, "key": dict(key), "files": files, "bytes": size}
            (tmp / "key.json").write_text(json.dumps(doc, indent=1), encoding="utf-8")
            (tmp / _DONE).write_text("", encoding="utf-8")
        except BaseException:
            shutil.rmtree(tmp, ignore_errors=True)
            raise
        final = self.path(name)
        old = self.dir / (name + ".old")
        shutil.rmtree(old, ignore_errors=True)
        if final.exists():
            final.rename(old)
        tmp.rename(final)
        shutil.rmtree(old, ignore_errors=True)
        self.saved, self.saved_seq = copied, seq

    def load(self, name: str, out: Path) -> Restored:
        """Copy the stored output folder to ``out`` (which must not exist) and load the
        stored state. Call ``check`` first."""
        folder = self.path(name)
        side = json.loads((folder / "side.json").read_text(encoding="utf-8"))
        with (folder / "state.pickle").open("rb") as handle:
            state = pickle.load(handle)
        self.restored = _copy_tree(folder / "out", out)
        return Restored(state, list(side["log"]), dict(side["reads"]), dict(side["extra"]))

    def load_state(self, name: str) -> dict[str, Any]:
        with (self.path(name) / "state.pickle").open("rb") as handle:
            state: dict[str, Any] = pickle.load(handle)
        return state

    # The files read, by root: [tag, relative path, size, mtime_ns, sha256].

    def _file_list(self, opened: set[str], out: Path) -> list[list[Any]]:
        out_dir = out.resolve()
        found: dict[tuple[str, str], Path] = {}
        for raw in opened:
            try:
                path = Path(raw).resolve()
            except (OSError, ValueError):
                continue
            if _under(path, out_dir) or _under(path, self.skip) or not path.is_file():
                continue
            for tag, root in self.roots.items():
                if _under(path, root):
                    found[(tag, path.relative_to(root).as_posix())] = path
                    break
        # Digests of the last stored world's files, for those unchanged since.
        known: dict[tuple[str, str], list[Any]] = {}
        try:
            old = json.loads((self.dir / WORLD / "key.json").read_text(encoding="utf-8"))
            known = {(r[0], r[1]): r for r in old.get("files") or []}
        except (OSError, ValueError, IndexError, TypeError):
            known = {}
        todo = []
        for (tag, rel), path in sorted(found.items()):
            if path in self.keyed:
                # In the static key, as the world stages see it (the map's recipe and
                # hand edits: a pin or a mission does not count).
                continue
            st = path.stat()
            todo.append((tag, rel, path, st.st_size, st.st_mtime_ns))

        def row(item: tuple[str, str, Path, int, int]) -> list[Any]:
            tag, rel, path, size, mtime = item
            before = known.get((tag, rel))
            if before is not None and before[2] == size and before[3] == mtime:
                return [tag, rel, size, mtime, before[4]]
            return [tag, rel, size, mtime, _file_sha(path)]

        with ThreadPoolExecutor(_THREADS) as pool:
            return list(pool.map(row, todo))

    def _changed_files(self, rows: list[list[Any]]) -> list[str]:
        changed = []
        for tag, rel, size, mtime, sha in rows:
            root = self.roots.get(tag)
            path = None if root is None else root / rel
            try:
                st = path.stat() if path is not None else None
            except OSError:
                st = None
            if st is None:
                changed.append(f"{tag}/{rel}")
                continue
            if st.st_size == size and st.st_mtime_ns == mtime:
                continue
            if st.st_size != size or _file_sha(path) != sha:  # type: ignore[arg-type]
                changed.append(f"{tag}/{rel}")
        return changed


_THREADS = max(1, min(8, os.cpu_count() or 1))


def _copy_tree(src: Path, dst: Path) -> dict[str, tuple[int, int]]:
    """``shutil.copytree`` on several threads (copies with their times, as copy2).
    Returns each copy (relative POSIX path) with its size and modification time."""
    pairs: list[tuple[Path, Path]] = []
    for root, _dirs, names in os.walk(src):
        here = Path(root)
        there = dst / here.relative_to(src)
        there.mkdir(parents=True, exist_ok=True)
        pairs += [(here / n, there / n) for n in sorted(names)]

    def copy(pair: tuple[Path, Path]) -> tuple[int, int]:
        shutil.copy2(*pair)
        st = pair[1].stat()
        return st.st_size, st.st_mtime_ns

    with ThreadPoolExecutor(_THREADS) as pool:
        stats = list(pool.map(copy, pairs))
    return {
        there.relative_to(dst).as_posix(): stat
        for (_here, there), stat in zip(pairs, stats, strict=True)
    }


def _under(path: Path, root: Path) -> bool:
    try:
        path.relative_to(root)
    except ValueError:
        return False
    return True


_KEY_WORDS = {
    "format": "The way stored work is kept has changed.",
    "generator_version": "The map builder has changed.",
    "engine_version": "The map builder has changed.",
    "python": "The map builder has changed.",
    "libraries": "The map builder has changed.",
    "code": "The map builder has changed.",
    "options": "Build switches that shape the world have changed.",
    "recipe": "Map settings that shape the world have changed.",
    "edits": "Hand edits of the world (buildings, roads, signs, shops) have changed.",
}


def _key_changes(stored: Mapping[str, Any], now: Mapping[str, Any]) -> list[str]:
    out: list[str] = []
    for k in sorted(set(stored) | set(now)):
        if stored.get(k) != now.get(k):
            text = _KEY_WORDS.get(k, f"{k} has changed.")
            if text not in out:
                out.append(text)
    return out


def _files_why(changed: list[str]) -> str:
    kinds = []
    for item in changed:
        tag, _, rel = item.partition("/")
        if tag == "install":
            kind = "the game files"
        elif tag == "cache" or rel.startswith("cache/"):
            kind = "the downloaded map data"
        elif tag == "catalog" or rel.startswith("catalog/"):
            kind = "the model catalogue"
        elif rel.startswith("maps/"):
            kind = "the map's shop and pickup scans"
        else:
            kind = "files the world was built from"
        if kind not in kinds:
            kinds.append(kind)
    return "Changed since the world was built: " + ", ".join(kinds) + "."
