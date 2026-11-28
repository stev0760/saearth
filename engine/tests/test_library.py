from __future__ import annotations

import stat

import pytest

from saearth.library import Library, MapNotFoundError, Recipe, RecipeError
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
        ("東京", "dongjing"),
        ("Αθήνα", "athina"),
        ("Кам'янець-Подільський", "kam-yanets-podil-s-kiy"),
        ("القاهرة", "lqhrh"),
        ("Kyiv Київ", "kyiv"),
        ("!!!", "map"),
        ("CON", "con-map"),
        ("com1", "com1-map"),
        ("a" * 80, "a" * 48),
    ],
)
def test_slugify(name: str, slug: str) -> None:
    assert slugify(name) == slug


EDIT_LINE = '{"x": 1}\n'


def test_rename_keeps_the_id_and_the_edits(library: Library) -> None:
    entry = library.create_map(LOCK_HAVEN)
    entry.edits_path.write_text(EDIT_LINE, encoding="utf-8")
    renamed = library.rename_map(entry.map_id, "  Lock Haven, Pennsylvania ")
    assert renamed.map_id == entry.map_id
    assert library.open_map(entry.map_id).recipe.name == "Lock Haven, Pennsylvania"
    assert library.open_map(entry.map_id).recipe.center == LOCK_HAVEN.center
    assert entry.edits_path.read_text(encoding="utf-8") == EDIT_LINE


def test_rename_refuses_a_blank_name(library: Library) -> None:
    entry = library.create_map(LOCK_HAVEN)
    with pytest.raises(RecipeError):
        library.rename_map(entry.map_id, "   ")
    assert library.open_map(entry.map_id).recipe.name == LOCK_HAVEN.name


def test_delete_removes_only_that_map(library: Library) -> None:
    first = library.create_map(LOCK_HAVEN)
    second = library.create_map(LOCK_HAVEN)
    cached = library.cache_dir / "keep.bin"
    cached.write_bytes(b"x")
    read_only = first.build_dir / "locked.txt"
    read_only.write_text("x", encoding="utf-8")
    read_only.chmod(stat.S_IREAD)
    library.delete_map(first.map_id)
    assert not first.path.exists()
    assert [e.map_id for e in library.list_maps()] == [second.map_id]
    assert cached.is_file()


@pytest.mark.parametrize("map_id", ["..", "../outside", "a/b", "", "nope"])
def test_delete_refuses_unsafe_or_unknown_ids(library: Library, map_id: str) -> None:
    library.create_map(LOCK_HAVEN)
    with pytest.raises(MapNotFoundError):
        library.delete_map(map_id)
    assert len(library.list_maps()) == 1
