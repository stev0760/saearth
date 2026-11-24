from __future__ import annotations

import pytest

from saearth.library import Library, MapNotFoundError, Recipe
from saearth.library.library import slugify

LOCK_HAVEN = Recipe(name="Lock Haven, PA", center=(41.1378, -77.4508))
CORK = Recipe(name="Cork, Ireland", center=(51.8985, -8.4756), ring_km=15)


def test_empty_library_lists_nothing(library: Library) -> None:
    assert library.list_maps() == []
    assert not library.root.exists()  # listing must not create anything


def test_create_makes_the_documented_layout(library: Library) -> None:
    entry = library.create_map(LOCK_HAVEN)
    assert entry.map_id == "lock-haven-pa"
    assert entry.path == library.maps_dir / "lock-haven-pa"
    assert sorted(p.name for p in entry.path.iterdir()) == [
        "build",
        "edits.jsonl",
        "model",
        "recipe.json",
        "thumbs",
    ]
    assert entry.edits_path.read_bytes() == b""
    assert library.cache_dir.is_dir()
    assert library.catalog_dir.is_dir()


def test_open_returns_the_saved_recipe(library: Library) -> None:
    created = library.create_map(CORK)
    opened = library.open_map(created.map_id)
    assert opened == created
    assert opened.recipe.ring_km == 15


def test_same_name_gets_a_numbered_id(library: Library) -> None:
    ids = [library.create_map(LOCK_HAVEN).map_id for _ in range(3)]
    assert ids == ["lock-haven-pa", "lock-haven-pa-2", "lock-haven-pa-3"]


def test_list_is_sorted_and_skips_broken_folders(library: Library) -> None:
    library.create_map(LOCK_HAVEN)
    library.create_map(CORK)
    (library.maps_dir / "no-recipe").mkdir()
    broken = library.maps_dir / "broken"
    broken.mkdir()
    (broken / "recipe.json").write_text("{", encoding="utf-8")
    (library.maps_dir / "stray.txt").write_text("x", encoding="utf-8")
    assert [entry.map_id for entry in library.list_maps()] == ["cork-ireland", "lock-haven-pa"]


@pytest.mark.parametrize("map_id", ["nope", "", "..", "../outside", "a/b", "a\\b", "UPPER", "."])
def test_open_rejects_unknown_and_unsafe_ids(library: Library, map_id: str) -> None:
    library.create_map(LOCK_HAVEN)
    with pytest.raises(MapNotFoundError):
        library.open_map(map_id)


@pytest.mark.parametrize(
    ("name", "slug"),
    [
        ("Lock Haven, PA", "lock-haven-pa"),
        ("  São Paulo / Centro  ", "sao-paulo-centro"),
        ("東京", "map"),
        ("CON", "con"),
        ("a" * 80, "a" * 48),
    ],
)
def test_slugify(name: str, slug: str) -> None:
    assert slugify(name) == slug
