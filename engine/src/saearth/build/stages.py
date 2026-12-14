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

Three cut points (``CUTS``), each with its own view of the inputs and its own key:

- ``TERRAIN``, before the buildings stage: the ground, roads, water, flood banks and the
  road surface. Its view hides the hand edits of buildings (all but which buildings are
  deleted: their outlines keep rivers off them), name boards, shop and service spots,
  props and street furniture, and the safe houses' garages, none of which those stages
  read (``terrain_view``).
- ``STREETS``, before the props stage: also the buildings, the streetscape and the fuel
  and map-edge plans. Its view hides only the props and street-furniture edits.
- ``WORLD``, before the shops stage: everything before the script (the terrain tiles,
  models and placement files too).

A build carries on after the latest cut whose stored work it can use. Each later cut is
stored again with the files read before it (those of the cut it resumed from and those
opened since), so its key always covers the inputs of every stage before it. Nothing is
written into the output folder before the tiles stage, so only the world cut stores
an output folder; the two earlier cuts store their state alone.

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
from pathlib import Path, PurePath
from typing import Any

STORE_DIR = "stages"
FORMAT = 3
"""3: three cut points, edits keyed with their sequence numbers. 2: paths in the stored
state are kept relative to the output folder or a root, so a moved or copied library
keeps its stored work and never writes outside itself."""
TERRAIN = "terrain"
"""The cut point before the buildings stage."""
STREETS = "streets"
"""The cut point before the props stage."""
WORLD = "world"
"""The cut point before the shops stage."""
CUTS = (TERRAIN, STREETS, WORLD)
"""In build order."""
CUT_STAGE = {TERRAIN: "buildings", STREETS: "props", WORLD: "shops"}
"""The first stage that runs after each cut (``progress.STAGES`` ids)."""
WORLD_CUT_STAGE = CUT_STAGE[WORLD]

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
TERRAIN_HIDDEN_LAYERS = ("buildings", "name_signs", "service_spots", "props", "kit")
"""Hand-edit layers the stages before the terrain cut never read (traced: they read the
roads, junctions, railways and banks layers through ``inputs.edits``, open no edit log
of their own and take no library map); which buildings are deleted they do read, so the
terrain view keeps those as plain deletes. A layer not named here stays in the view."""
TERRAIN_HIDDEN_SETTINGS = ("safe_houses",)
"""Recipe settings the stages before the terrain cut never read (they read the biome,
locale, streaming memory and driving side settings and the options)."""
STREETS_HIDDEN_LAYERS = ("props", "kit")
"""Hand-edit layers the stages before the streets cut never read."""
DIRECT_READS = {TERRAIN: frozenset(), STREETS: frozenset({"edits"}), WORLD: None}
"""Which of the map's own keyed files (``StageStore.keyed``: its recipe and edit log)
the stages before each cut may open themselves, besides what their view hands them:
None for any. The services glue reads the shop and service spots from the edit log
(``api.services``), which the streets view keeps. A cut whose stages opened another is
not stored, since its view might not cover what was read."""
LIBRARIES = ("numpy", "rwfury", "pyproj", "rasterio", "pyarrow", "uharfbuzz", "pydantic")

_CHUNK = 8 << 20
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


def terrain_view(opts: Any, inputs: Any) -> tuple[Any, Any]:
    """(options, build inputs) as the stages before the terrain cut see them, from
    the world view: without ``TERRAIN_HIDDEN_LAYERS`` (the deleted buildings kept as
    plain deletes, one per building, in id order) and ``TERRAIN_HIDDEN_SETTINGS``."""
    import dataclasses

    from saearth.edits import Edit
    from saearth.generate.road_edits import BUILDINGS_LAYER, deleted_features

    gone = deleted_features(inputs.edits, BUILDINGS_LAYER)
    edits = [e for e in inputs.edits if e.layer not in TERRAIN_HIDDEN_LAYERS]
    edits += [Edit(0, "delete", BUILDINGS_LAYER, fid) for fid in sorted(gone)]
    settings = {
        k: v for k, v in (inputs.recipe.settings or {}).items() if k not in TERRAIN_HIDDEN_SETTINGS
    }
    recipe = inputs.recipe.model_copy(update={"settings": settings})
    entry = inputs.map_entry
    if entry is not None:
        entry = dataclasses.replace(entry, recipe=recipe)
    return opts, dataclasses.replace(inputs, recipe=recipe, map_entry=entry, edits=edits)


def streets_view(opts: Any, inputs: Any) -> tuple[Any, Any]:
    """(options, build inputs) as the stages before the streets cut see them, from the
    world view: without ``STREETS_HIDDEN_LAYERS``."""
    import dataclasses

    edits = [e for e in inputs.edits if e.layer not in STREETS_HIDDEN_LAYERS]
    return opts, dataclasses.replace(inputs, edits=edits)


def cut_views(opts: Any, inputs: Any) -> dict[str, tuple[Any, Any]]:
    """Each cut's (options, build inputs), from the world view (``world_view``). The
    stages before a cut run on its view, so what the view hides can never make stored
    work at that cut wrong."""
    return {
        TERRAIN: terrain_view(opts, inputs),
        STREETS: streets_view(opts, inputs),
        WORLD: (opts, inputs),
    }


def world_key(opts: Any, inputs: Any, code: str | None = None) -> dict[str, Any]:
    """The static key of the stages before a cut: what they read besides files.
    ``opts`` and ``inputs`` as the cut's view gives them (``cut_views``); ``code``: the
    ``code_digest`` when the caller has it already."""
    from saearth import GENERATOR_VERSION, __version__

    recipe = inputs.recipe.to_dict()
    recipe = {k: v for k, v in recipe.items() if k not in ("generator_version", "snapshot_id")}
    edits = [
        {"seq": e.seq, "op": e.op, "layer": e.layer, "feature": e.feature, "props": e.props}
        for e in inputs.edits
    ]
    return {
        "format": FORMAT,
        "generator_version": GENERATOR_VERSION,
        "engine_version": __version__,
        "python": sys.version.split()[0],
        "libraries": library_versions(),
        "code": code if code is not None else code_digest(),
        "options": _digest_json(opts.to_json()),
        "recipe": _digest_json(recipe),
        "edits": _digest_json(edits),
    }


def cut_keys(views: Mapping[str, tuple[Any, Any]]) -> dict[str, dict[str, Any]]:
    """Each cut's key from its view (``cut_views``)."""
    code = code_digest()
    return {cut: world_key(*view, code=code) for cut, view in views.items()}


def library_versions() -> dict[str, str]:
    from importlib import metadata

    out = {}
    for name in LIBRARIES:
        try:
            out[name] = metadata.version(name)
        except metadata.PackageNotFoundError:
            out[name] = "none"
    out["saearth_native"] = _native_digest()
    return out


def _native_digest() -> str:
    """SHA-256 over the files of the compiled module ``saearth_native``, "none" without
    it. The code digest covers only Python files, and work stored by one compiled module
    must not be carried on by another."""
    from importlib import util

    try:
        spec = util.find_spec("saearth_native")
    except (ImportError, ValueError):
        spec = None
    if spec is None:
        return "none"
    roots = [Path(p) for p in (spec.submodule_search_locations or [])]
    files = sorted(
        p
        for root in roots
        for p in root.rglob("*")
        if p.is_file() and "__pycache__" not in p.parts and p.suffix not in (".pyc", ".pyo")
    )
    if not files and spec.origin:
        files = [Path(spec.origin)]
    h = hashlib.sha256()
    for path in files:
        h.update(f"{path.name}\n".encode())
        h.update(_file_sha(path).encode())
    return h.hexdigest()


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
    h = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(_CHUNK):
            h.update(chunk)
    return h.hexdigest()


# --- the files a build opens ----------------------------------------------------------

_WATCH = threading.local()
_HOOKED = False
_HOOK_LOCK = threading.Lock()
_WRITE_FLAGS = os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND


def _audit(event: str, args: tuple[Any, ...]) -> None:
    if event != "open":
        return
    seen = getattr(_WATCH, "seen", None)
    if seen is None:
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
            seen.add(os.fsdecode(path))
    except Exception:  # an audit hook must never fail the call it watches
        return


@contextmanager
def watching_opens() -> Iterator[set[str]]:
    """Collect the paths of the files this thread opens for reading inside the block."""
    global _HOOKED
    with _HOOK_LOCK:
        if not _HOOKED:
            sys.addaudithook(_audit)
            _HOOKED = True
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
        self._out: Path | None = None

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
        inherit: Iterable[list[Any]] = (),
    ) -> None:
        """Store the work done up to the cut ``name``: the state the later stages need,
        the output folder as it is now (when there is one), the log entries and the data
        read. ``opened``: the files opened by the stages that ran in this build;
        ``inherit``: the file rows of the stored cut it carried on from (``rows``), so
        the files read before that cut stay part of this one. Raises
        ``pickle.PicklingError`` (or another error) when the state cannot be stored;
        nothing half-written is left then."""
        self.dir.mkdir(parents=True, exist_ok=True)
        tmp = self.dir / (name + ".partial")
        shutil.rmtree(tmp, ignore_errors=True)
        tmp.mkdir()
        try:
            with (tmp / "state.pickle").open("wb") as handle:
                _StatePickler(handle, self._places(out)).dump(dict(state))
            if out.is_dir():
                _copy_tree(out, tmp / "out")
            side = {"log": log_entries, "reads": dict(reads), "extra": dict(extra)}
            (tmp / "side.json").write_text(
                json.dumps(side, ensure_ascii=False, sort_keys=True), encoding="utf-8"
            )
            files = self._file_list(opened, out)
            seen = {(r[0], r[1]) for r in files}
            files += [list(r) for r in inherit if (r[0], r[1]) not in seen]
            files.sort(key=lambda r: (r[0], r[1]))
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
        try:
            if final.exists():
                final.rename(old)
            tmp.rename(final)
        except BaseException:
            # Another program holds the folder (Windows refuses the rename then): the
            # new work is dropped, and no half-swapped folder is left behind.
            shutil.rmtree(tmp, ignore_errors=True)
            raise
        shutil.rmtree(old, ignore_errors=True)
        self._out = out

    def load(self, name: str, out: Path) -> Restored:
        """Copy the stored output folder, if the cut has one, to ``out`` (which must not
        exist) and load the stored state. Call ``check`` first."""
        folder = self.path(name)
        side = json.loads((folder / "side.json").read_text(encoding="utf-8"))
        with (folder / "state.pickle").open("rb") as handle:
            state = _StateUnpickler(handle, self._places(out)).load()
        if (folder / "out").is_dir():
            _copy_tree(folder / "out", out)
        return Restored(state, list(side["log"]), dict(side["reads"]), dict(side["extra"]))

    def load_state(self, name: str, out: Path | None = None) -> dict[str, Any]:
        """The stored state, its paths bound to ``out`` (by default the output folder of
        the last ``save``) and to this store's roots."""
        where = out if out is not None else self._out
        if where is None:
            raise ValueError("load_state needs the output folder the state is used with")
        with (self.path(name) / "state.pickle").open("rb") as handle:
            state: dict[str, Any] = _StateUnpickler(handle, self._places(where)).load()
        return state

    def rows(self, name: str) -> list[list[Any]]:
        """The files the stored cut ``name`` was made from: [tag, relative path, size,
        mtime_ns, sha256] each."""
        try:
            doc = json.loads((self.path(name) / "key.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return []
        return [list(r) for r in doc.get("files") or []]

    def cut_bytes(self) -> dict[str, int]:
        """Bytes on disk of each stored cut."""
        out = {}
        for name in CUTS:
            folder = self.path(name)
            if folder.is_dir():
                out[name] = sum(p.stat().st_size for p in folder.rglob("*") if p.is_file())
        return out

    def keyed_opened(self, opened: Iterable[str]) -> set[str]:
        """Which of the keyed files (``keyed``) were opened: "recipe", "edits" or the
        file name."""
        found = set()
        for raw in opened:
            try:
                path = Path(raw).resolve()
            except (OSError, ValueError):
                continue
            if path in self.keyed:
                name = path.name
                found.add(
                    "edits" if name.startswith("edits") else "recipe" if "recipe" in name else name
                )
        return found

    def places(self, out: Path) -> list[tuple[str, str]]:
        """Where a stored path may lie (``_places``)."""
        return self._places(out)

    def _places(self, out: Path) -> list[tuple[str, str]]:
        """Where a stored path may lie, by tag: the build's output folder first (it is
        inside the library), then the roots, each as an absolute folder name."""
        places = [(_OUT_TAG, out), *self.roots.items()]
        return [(tag, os.path.abspath(p)) for tag, p in places]  # noqa: PTH100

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
        # Digests of the stored cuts' files, for those unchanged since.
        known: dict[tuple[str, str], list[Any]] = {}
        for cut in CUTS:
            try:
                old = json.loads((self.dir / cut / "key.json").read_text(encoding="utf-8"))
                known.update({(r[0], r[1]): r for r in old.get("files") or []})
            except (OSError, ValueError, IndexError, TypeError):
                continue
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
_OUT_TAG = "out"


class _StatePickler(pickle.Pickler):
    """Pickles the state with every absolute path that lies in the output folder or a
    root kept as (tag, relative path): the stored state never holds where the library
    was when it was stored."""

    def __init__(self, handle: Any, places: list[tuple[str, str]]) -> None:
        super().__init__(handle, protocol=pickle.HIGHEST_PROTOCOL)
        self.places = [(tag, os.path.normcase(base).rstrip("\\/")) for tag, base in places]

    def persistent_id(self, obj: Any) -> Any:
        if not isinstance(obj, PurePath) or not obj.is_absolute():
            return None
        text = os.path.abspath(obj)  # noqa: PTH100 (normalises, does not follow links)
        folded = os.path.normcase(text)
        for tag, base in self.places:
            if folded == base or folded.startswith(base + os.sep):
                # The relative part in the path's own spelling (normcase may fold it).
                rel = PurePath(text[len(base) :].lstrip("\\/")).as_posix()
                return ("saearth-path", tag, "" if rel == "." else rel)
        return None


class _StateUnpickler(pickle.Unpickler):
    """Binds the relative paths of ``_StatePickler`` to the folders of this build."""

    def __init__(self, handle: Any, places: list[tuple[str, str]]) -> None:
        super().__init__(handle)
        self.places = dict(places)

    def persistent_load(self, pid: Any) -> Any:
        if not (isinstance(pid, tuple) and len(pid) == 3 and pid[0] == "saearth-path"):
            raise pickle.UnpicklingError(f"unknown stored reference {pid!r}")
        base = self.places.get(pid[1])
        if base is None:
            raise pickle.UnpicklingError(f"stored path under an unknown folder {pid[1]!r}")
        return Path(base) / pid[2] if pid[2] else Path(base)


def _copy_tree(src: Path, dst: Path) -> None:
    """``shutil.copytree`` on several threads (copies with their times, as copy2)."""
    pairs: list[tuple[Path, Path]] = []
    for root, _dirs, names in os.walk(src):
        here = Path(root)
        there = dst / here.relative_to(src)
        there.mkdir(parents=True, exist_ok=True)
        pairs += [(here / n, there / n) for n in sorted(names)]
    with ThreadPoolExecutor(_THREADS) as pool:
        for _ in pool.map(lambda pair: shutil.copy2(*pair), pairs):
            pass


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
    "edits": "Hand edits that shape the stored work have changed.",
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
    return "Changed since the stored work was made: " + ", ".join(kinds) + "."
