"""Stored stage results (saearth.build.stages): what the world stages see, the key, the
store's round trip and when stored work stops being usable."""

from __future__ import annotations

import builtins
import os
import symtable
from pathlib import Path
from typing import Any

from saearth.build import stages
from saearth.build.options import BuildOptions
from saearth.build.pipeline import BuildInputs
from saearth.edits import Edit
from saearth.library import Library, Recipe


def _inputs(tmp_path: Path, settings: dict[str, Any], edits: list[Edit]) -> BuildInputs:
    library = Library(tmp_path / "lib")
    entry = library.create_map(Recipe(name="Stage Test", center=(41.0, -77.0), settings=settings))
    return BuildInputs(entry.recipe, library.root, tmp_path / "game", entry, edits)


def _key(opts: BuildOptions, inputs: BuildInputs) -> dict[str, Any]:
    return stages.world_key(*stages.world_view(opts, inputs))


def test_the_world_does_not_see_what_only_the_script_reads(tmp_path: Path) -> None:
    settings = {
        "weather": {"profile": "custom"},
        "side_jobs": "taxi,missions",
        "pinned_places": [{"x": 1}],
        "start_money": 500,
        "safe_houses": {"starter": "h1", "saving": True, "garages": False},
        "forest": "dense",
    }
    edits = [
        Edit(0, "set", "gang_zones", "z1", {"gang": "a"}),
        Edit(1, "delete", "buildings", "b1"),
        Edit(2, "add", "pinned_places", "p1", {"x": 2}),
    ]
    inputs = _inputs(tmp_path, settings, edits)
    opts = BuildOptions.from_recipe(25.0, settings)
    w_opts, w_inputs = stages.world_view(opts, inputs)
    assert w_opts.side_jobs == ""
    assert w_inputs.recipe.settings == {"safe_houses": {"garages": False}, "forest": "dense"}
    assert w_inputs.map_entry is not None
    assert w_inputs.map_entry.recipe.settings == w_inputs.recipe.settings
    assert [e.layer for e in w_inputs.edits] == ["buildings"]
    # The caller's inputs are not changed.
    assert inputs.recipe.settings["weather"] == {"profile": "custom"}
    assert len(inputs.edits) == 3


def test_the_key_moves_with_the_world_inputs_only(tmp_path: Path) -> None:
    base = _inputs(tmp_path / "a", {"side_jobs": "taxi"}, [])
    opts = BuildOptions.from_recipe(25.0, base.recipe.settings)
    key = _key(opts, base)
    script_only = _inputs(
        tmp_path / "b",
        {
            "side_jobs": "taxi,missions,gangs",
            "weather": {"profile": "wet"},
            "start_money": 9,
            "safe_houses": {"starter": "h2", "saving": False},
        },
        [Edit(0, "set", "story_contacts", "c1", {"x": 1})],
    )
    opts2 = BuildOptions.from_recipe(25.0, script_only.recipe.settings)
    assert _key(opts2, script_only) == key
    world = _inputs(tmp_path / "c", {"side_jobs": "taxi", "forest": "sparse"}, [])
    opts3 = BuildOptions.from_recipe(25.0, world.recipe.settings)
    assert _key(opts3, world)["options"] != key["options"]
    garage = _inputs(tmp_path / "d", {"side_jobs": "taxi", "safe_houses": {"garages": False}}, [])
    assert _key(opts, garage)["recipe"] != key["recipe"]
    # The driving side shapes the world (the traffic paths are in it): a full build.
    left = _inputs(tmp_path / "e", {"side_jobs": "taxi", "driving_side": "left"}, [])
    opts5 = BuildOptions.from_recipe(25.0, left.recipe.settings)
    assert _key(opts5, left)["options"] != key["options"]
    assert _key(opts5, left)["recipe"] != key["recipe"]


def test_watching_opens_sees_reads_of_this_thread(tmp_path: Path) -> None:
    a = tmp_path / "a.txt"
    a.write_text("x", encoding="utf-8")
    b = tmp_path / "b.txt"
    with stages.watching_opens() as seen:
        a.read_text(encoding="utf-8")
        b.write_text("y", encoding="utf-8")  # written, not read: an output
    assert any(Path(p).name == "a.txt" for p in seen)
    assert not any(Path(p).name == "b.txt" for p in seen)
    a.read_text(encoding="utf-8")


def test_the_store_keeps_and_gives_back_the_world(tmp_path: Path) -> None:
    library = tmp_path / "lib"
    data = library / "cache" / "dem.bin"
    data.parent.mkdir(parents=True)
    data.write_bytes(b"heights")
    build = library / "maps" / "m" / "build"
    out = build / "out.partial"
    (out / "maps").mkdir(parents=True)
    (out / "maps" / "t.ipl").write_text("inst\nend\n", encoding="ascii")
    store = stages.StageStore(build, {"library": library})
    key = {"format": stages.FORMAT, "code": "c1", "options": "o1"}
    assert not store.check(stages.WORLD, key).usable
    state = {"heights": [1.0, 2.5], "notes": ("a", "b")}
    store.save(
        stages.WORLD,
        key,
        state=state,
        out=out,
        opened={str(data), str(out / "maps" / "t.ipl")},
        log_entries=[{"stage": "setup", "message": "hello"}],
        reads={"elevation": ["t1:abc"]},
        extra={"pick_buildings": {"p1": "b1"}},
    )
    verdict = store.check(stages.WORLD, key)
    assert verdict.usable and verdict.stored_bytes > 0
    again = tmp_path / "again"
    restored = store.load(stages.WORLD, again)
    assert restored.state == state
    assert restored.log_entries == [{"stage": "setup", "message": "hello"}]
    assert restored.reads == {"elevation": ["t1:abc"]}
    assert restored.extra == {"pick_buildings": {"p1": "b1"}}
    assert (again / "maps" / "t.ipl").read_text(encoding="ascii") == "inst\nend\n"
    # Writing into the copy leaves the store alone.
    (again / "maps" / "t.ipl").write_text("changed", encoding="ascii")
    assert store.load_state(stages.WORLD) == state
    # The output was not counted as an input; the cache file was.
    changed = dict(key, options="o2")
    assert store.check(stages.WORLD, changed).why == [
        "Build switches that shape the world have changed."
    ]
    st = data.stat()
    os.utime(data, ns=(st.st_atime_ns, st.st_mtime_ns + 10_000_000))
    assert store.check(stages.WORLD, key).usable  # touched, same content
    data.write_bytes(b"other heights")
    verdict = store.check(stages.WORLD, key)
    assert not verdict.usable
    assert verdict.why == ["Changed since the stored work was made: the downloaded map data."]
    store.clear()
    assert not store.check(stages.WORLD, key).usable


def test_the_later_stages_take_every_world_name_they_use() -> None:
    """``_finish`` runs on the world's state: a name it reads that is neither its own,
    a parameter nor a module name would fail only on the path that reads it."""
    import saearth.build.pipeline as pipeline

    source = Path(pipeline.__file__).read_text(encoding="utf-8")
    table = symtable.symtable(source, pipeline.__file__, "exec")
    for child in table.get_children():
        if child.get_name() not in ("_run", "_terrain", "_streets", "_placements", "_finish"):
            continue
        missing = [
            s.get_name()
            for s in child.get_symbols()
            if s.is_global()
            and not hasattr(pipeline, s.get_name())
            and not hasattr(builtins, s.get_name())
        ]
        assert missing == [], child.get_name()
    assert "heights" in pipeline._STATE and "tile_records" in pipeline._STATE
    assert "recipe" not in pipeline._STATE and "map_edits" not in pipeline._STATE
