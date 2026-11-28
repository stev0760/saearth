"""Library: the per-user folder that holds every map.

<library>/
  maps/<map-id>/
    recipe.json    area, ring, settings, generator version, snapshot id
    edits.jsonl    append-only override log
    model/         generated world model (cache, rebuildable)
    build/         last SA output plus build and preflight logs
    thumbs/
  cache/           shared data snapshots (content-addressed)
  catalog/         asset catalog built from the SA install of the user
"""

from __future__ import annotations

import re
import shutil
import stat
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from anyascii import anyascii

from saearth.library.recipe import Recipe, RecipeError

RECIPE_FILE = "recipe.json"
EDITS_FILE = "edits.jsonl"
MAP_SUBDIRS = ("model", "build", "thumbs")
LIBRARY_SUBDIRS = ("maps", "cache", "catalog")

_MAP_ID_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
_MAX_SLUG_CHARS = 48
_RESERVED = frozenset(
    ["con", "prn", "aux", "nul"] + [f"{p}{n}" for p in ("com", "lpt") for n in range(1, 10)]
)


class MapNotFoundError(LookupError):
    pass


@dataclass(frozen=True)
class MapEntry:
    map_id: str
    path: Path
    recipe: Recipe

    @property
    def recipe_path(self) -> Path:
        return self.path / RECIPE_FILE

    @property
    def edits_path(self) -> Path:
        return self.path / EDITS_FILE

    @property
    def model_dir(self) -> Path:
        return self.path / "model"

    @property
    def build_dir(self) -> Path:
        return self.path / "build"


class Library:
    def __init__(self, root: Path) -> None:
        self.root = root

    @property
    def maps_dir(self) -> Path:
        return self.root / "maps"

    @property
    def cache_dir(self) -> Path:
        return self.root / "cache"

    @property
    def catalog_dir(self) -> Path:
        return self.root / "catalog"

    def ensure(self) -> None:
        for name in LIBRARY_SUBDIRS:
            (self.root / name).mkdir(parents=True, exist_ok=True)

    def create_map(self, recipe: Recipe) -> MapEntry:
        """Create a new map folder. The ID is the slug of the name, numbered if taken."""
        self.ensure()
        base = slugify(recipe.name)
        map_id = base
        suffix = 2
        while True:
            path = self.maps_dir / map_id
            try:
                path.mkdir()
                break
            except FileExistsError:
                map_id = f"{base}-{suffix}"
                suffix += 1
        for name in MAP_SUBDIRS:
            (path / name).mkdir()
        recipe.save(path / RECIPE_FILE)
        (path / EDITS_FILE).touch()
        return MapEntry(map_id, path, recipe)

    def open_map(self, map_id: str) -> MapEntry:
        if not _MAP_ID_RE.fullmatch(map_id):
            # Also keeps IDs from walking out of the library ("..", separators).
            raise MapNotFoundError(f"not a valid map id: {map_id!r}")
        path = self.maps_dir / map_id
        if not (path / RECIPE_FILE).is_file():
            raise MapNotFoundError(f"no map with id {map_id!r}")
        return MapEntry(map_id, path, Recipe.load(path / RECIPE_FILE))

    def rename_map(self, map_id: str, name: str) -> MapEntry:
        """Give a map a new name. Only the recipe's name changes; the map id (its
        folder) stays, so edits, caches and installed copies keep pointing at it."""
        entry = self.open_map(map_id)
        recipe = Recipe.from_dict(entry.recipe.to_dict() | {"name": name})
        recipe.save(entry.recipe_path)
        return MapEntry(entry.map_id, entry.path, recipe)

    def delete_map(self, map_id: str) -> MapEntry:
        """Remove one map's folder (``maps/<map-id>``) and nothing else: the shared
        download cache, the catalog and anything outside the library stay."""
        entry = self.open_map(map_id)
        maps = self.maps_dir.resolve()
        target = entry.path
        if target.is_symlink() or target.resolve().parent != maps:
            raise MapNotFoundError(f"map {map_id!r} is not a folder inside the library")
        shutil.rmtree(target, onexc=_clear_read_only)
        return entry

    def list_maps(self) -> list[MapEntry]:
        """All readable maps, sorted by ID. Folders without a valid recipe are skipped."""
        if not self.maps_dir.is_dir():
            return []
        entries: list[MapEntry] = []
        for path in sorted(self.maps_dir.iterdir(), key=lambda p: p.name):
            if not path.is_dir() or not _MAP_ID_RE.fullmatch(path.name):
                continue
            try:
                entries.append(self.open_map(path.name))
            except (MapNotFoundError, RecipeError):
                continue
        return entries


def _clear_read_only(function: Any, path: str, exc: BaseException) -> None:
    """rmtree helper: Windows refuses to delete read-only files; clear the flag once
    and try again. Anything else is raised."""
    if not isinstance(exc, PermissionError):
        raise exc
    Path(path).chmod(stat.S_IWRITE)
    function(path)


def _ascii_slug(text: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return slug[:_MAX_SLUG_CHARS].strip("-")


def slugify(name: str) -> str:
    """Lowercase ASCII slug usable as a folder name on every OS.

    Latin names lose their accents ("München" -> "munchen"). A name with no Latin
    letters at all is transliterated (AnyAscii, ISC licence) so its folder is still
    telling: "Αθήνα" -> "athina", "Кам'янець" -> "kam-yanets". Chinese characters get
    their Mandarin reading, also in Japanese names ("白川村" -> "baichuancun"). The
    id is fixed when the map is made; the app always shows the name itself."""
    folded = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode("ascii")
    slug = _ascii_slug(folded) or _ascii_slug(anyascii(name)) or "map"
    # Windows cannot make folders with these names, in any case.
    return f"{slug}-map" if slug in _RESERVED else slug
