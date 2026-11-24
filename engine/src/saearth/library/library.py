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
import unicodedata
from dataclasses import dataclass
from pathlib import Path

from saearth.library.recipe import Recipe, RecipeError

RECIPE_FILE = "recipe.json"
EDITS_FILE = "edits.jsonl"
MAP_SUBDIRS = ("model", "build", "thumbs")
LIBRARY_SUBDIRS = ("maps", "cache", "catalog")

_MAP_ID_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
_MAX_SLUG_CHARS = 48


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


def slugify(name: str) -> str:
    """Lowercase ASCII slug usable as a folder name on every OS."""
    ascii_name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode("ascii")
    slug = re.sub(r"[^a-z0-9]+", "-", ascii_name.lower()).strip("-")
    slug = slug[:_MAX_SLUG_CHARS].strip("-")
    return slug or "map"
