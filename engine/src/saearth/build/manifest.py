"""The build manifest: what a build was made from and what it wrote.

``build/manifest.json`` in the library map, next to the built folder ``build/out``:

- the recipe, the effective hand edits and the map's scan layers, each as a SHA-256;
- the generator and engine versions, the numpy version (floating point), the options;
- the map data read, by source, with the digests the cache keeps for them;
- the game files read (size and SHA-256);
- every output file with its size and SHA-256, in sorted order, and one hash over
  that list;
- ``requires``: what the game copy must have for the map to load (the runtime plugin
  when the map's models need its raised pools; ``pipeline.map_requirements``).

No timestamps and no machine paths (rule 8): two builds of the same recipe, edits,
data and generator write the same manifest. ``outdated`` compares a manifest with the
map as it is now.
"""

from __future__ import annotations

import hashlib
import json
import os
import threading
from collections.abc import Iterable, Mapping
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import numpy as np

from saearth import GENERATOR_VERSION, __version__

MANIFEST_FILE = "manifest.json"
FORMAT = 1
GAME_FILES = (
    "models/gta3.img",
    "data/gta.dat",
    "data/default.dat",
    "data/object.dat",
    "data/timecyc.dat",
    "data/script/main.scm",
    "data/peds.ide",
    "data/surfinfo.dat",
)
"""Files of the game folder a build reads directly (it reads more through these: the
IDE files that gta.dat names, the textures inside gta3.img)."""
HASH_THREADS = max(1, min(8, (os.cpu_count() or 1)))
"""Files are hashed on this many threads (hashlib and file reads let go of the
interpreter lock); the results are put in the same sorted order as before."""
_MEMO: dict[tuple[str, int, int], str] = {}
_MEMO_LOCK = threading.Lock()


def file_digest(path: Path) -> str:
    # ``hashlib.file_digest`` reads into one small reused buffer; reading 8 MB chunks
    # cost a fresh 8 MB buffer per file, ten times slower over a build's 3,000 files.
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def digests(paths: Iterable[Path]) -> list[str]:
    """``file_digest`` of each path, in the order given, on ``HASH_THREADS`` threads."""
    items = list(paths)
    if len(items) < 2 or HASH_THREADS == 1:
        return [file_digest(p) for p in items]
    with ThreadPoolExecutor(HASH_THREADS) as pool:
        return list(pool.map(file_digest, items))


def remembered_digest(path: Path) -> str:
    """``file_digest`` of a file this process has hashed before unless its size or
    modification time changed since (the game's own files, read by every build)."""
    st = path.stat()
    key = (str(path.resolve()), st.st_size, st.st_mtime_ns)
    with _MEMO_LOCK:
        known = _MEMO.get(key)
    if known is None:
        known = file_digest(path)
        with _MEMO_LOCK:
            _MEMO[key] = known
    return known


def text_digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def output_files(folder: Path) -> dict[str, list[Any]]:
    """Relative POSIX path -> [size, SHA-256] of every file under ``folder``, sorted."""
    return hashed_outputs(folder)[0]


Hint = tuple[int, int, str]
"""(size, modification time in ns, SHA-256) of a file as it was hashed before."""


def hashed_outputs(
    folder: Path, reuse: Mapping[str, Hint] | None = None
) -> tuple[dict[str, list[Any]], dict[str, Hint], int]:
    """``output_files`` of ``folder``, taking the SHA-256 from ``reuse`` (relative path
    -> hint) for a file whose size and modification time are still those of its hint;
    every other file is hashed. Returns (files, hints for the next build, how many files
    were hashed). The caller hands in only the hints of files the build did not write
    (``runner``), so the times are a skip hint and nothing more; ``files`` holds no time,
    and its hash is the same as hashing every file (rule 8)."""
    reuse = reuse or {}
    entries: list[tuple[str, Path, int, int]] = []
    for path in sorted(p for p in folder.rglob("*") if p.is_file()):
        st = path.stat()
        entries.append((path.relative_to(folder).as_posix(), path, st.st_size, st.st_mtime_ns))
    todo = [e for e in entries if (h := reuse.get(e[0])) is None or h[0] != e[2] or h[1] != e[3]]
    fresh = dict(zip((e[0] for e in todo), digests(e[1] for e in todo), strict=True))
    files: dict[str, list[Any]] = {}
    hints: dict[str, Hint] = {}
    for rel, _path, size, mtime in entries:
        sha = fresh[rel] if rel in fresh else reuse[rel][2]
        files[rel] = [size, sha]
        hints[rel] = (size, mtime, sha)
    return files, hints, len(todo)


HINTS_FILE = "hash-hints.json"
"""In the library map's build folder, beside the manifest (never in the output): each
output file's size, modification time and SHA-256 when the last build hashed it."""
_HINTS_FORMAT = 1


def read_hints(path: Path) -> dict[str, Hint]:
    """The hints of the last build; empty when missing or unreadable (then every file
    is hashed)."""
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
        if doc.get("format") != _HINTS_FORMAT:
            return {}
        return {
            str(rel): (int(row[0]), int(row[1]), str(row[2]))
            for rel, row in doc["files"].items()
            if isinstance(row, list) and len(row) == 3
        }
    except (OSError, ValueError, KeyError, TypeError, AttributeError, IndexError):
        return {}


def write_hints(path: Path, hints: Mapping[str, Hint]) -> None:
    doc = {"format": _HINTS_FORMAT, "files": {k: list(v) for k, v in sorted(hints.items())}}
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(doc, separators=(",", ":")) + "\n", encoding="utf-8", newline="\n")
    tmp.replace(path)


def files_hash(files: Mapping[str, list[Any]]) -> str:
    """One SHA-256 over the sorted file list: equal when every output file is equal."""
    text = "".join(f"{k}\t{v[0]}\t{v[1]}\n" for k, v in sorted(files.items()))
    return text_digest(text)


def game_fingerprints(install: Path, names: Iterable[str] = GAME_FILES) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for rel in names:
        path = install / rel
        out[rel] = [path.stat().st_size, remembered_digest(path)] if path.is_file() else None
    return out


def recipe_digest(recipe_doc: Mapping[str, Any]) -> str:
    """The recipe without the fields a build itself fills in."""
    doc = {k: v for k, v in recipe_doc.items() if k not in ("generator_version", "snapshot_id")}
    return text_digest(json.dumps(doc, sort_keys=True, ensure_ascii=False))


def layer_digests(model_dir: Path) -> dict[str, str]:
    """The map's scan layers (service and pickup candidates) by file name."""
    if not model_dir.is_dir():
        return {}
    return {p.name: file_digest(p) for p in sorted(model_dir.glob("*.json")) if p.is_file()}


def make_manifest(
    *,
    map_id: str,
    recipe_sha256: str,
    edits_sha256: str,
    layers: Mapping[str, str],
    options: Mapping[str, Any],
    data: Mapping[str, Any],
    game: Mapping[str, Any],
    files: Mapping[str, list[Any]],
    requires: Mapping[str, Any] | None = None,
    building_preset: Mapping[str, str] | None = None,
    country: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    out = {
        "format": FORMAT,
        "map_id": map_id,
        "generator_version": GENERATOR_VERSION,
        "engine_version": __version__,
        "numpy_version": np.__version__,
        "recipe_sha256": recipe_sha256,
        "edits_sha256": edits_sha256,
        "layers": dict(sorted(layers.items())),
        "options": dict(sorted(options.items())),
        "data": dict(sorted(data.items())),
        "game_files": dict(sorted(game.items())),
        "output_sha256": files_hash(files),
        "output_bytes": sum(int(v[0]) for v in files.values()),
        "requires": dict(sorted((requires or {}).items())),
        "files": dict(sorted(files.items())),
    }
    if building_preset:
        # The preset the build used and what chose it (the options may leave it to the
        # biome, docs/spikes/65).
        out["building_preset"] = dict(sorted(building_preset.items()))
    if country:
        # The country and region of the map's centre (task BL-1).
        out["country"] = dict(sorted(country.items()))
    return out


def write_manifest(path: Path, manifest: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(manifest, indent=1, sort_keys=False, ensure_ascii=False) + "\n"
    path.write_text(text, encoding="utf-8", newline="\n")


def read_manifest(path: Path) -> dict[str, Any] | None:
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return doc if isinstance(doc, dict) else None


def outdated(
    manifest: Mapping[str, Any],
    *,
    recipe_sha256: str,
    edits_sha256: str,
    layers: Mapping[str, str],
    options: Mapping[str, Any],
) -> list[str]:
    """Why a build no longer matches the map, in words (empty: it is current)."""
    why = []
    if manifest.get("generator_version") != GENERATOR_VERSION:
        why.append("The map builder has changed since this map was built.")
    if manifest.get("recipe_sha256") != recipe_sha256:
        why.append("The map's settings have changed since it was built.")
    elif manifest.get("options") != dict(sorted(options.items())):
        why.append("The build switches have changed since it was built.")
    if manifest.get("edits_sha256") != edits_sha256:
        why.append("There are hand edits made after the build.")
    if manifest.get("layers") != dict(sorted(layers.items())):
        why.append("The shop or pickup choices have changed since the build.")
    return why
