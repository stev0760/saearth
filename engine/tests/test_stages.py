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


# --------------------------------------------------------------------------------------
# The three cuts: what each sees, its key, and a build that carries on from each
# --------------------------------------------------------------------------------------


def _cut_keys(inputs: BuildInputs) -> dict[str, dict[str, Any]]:
    opts = BuildOptions.from_recipe(25.0, inputs.recipe.settings)
    return stages.cut_keys(stages.cut_views(*stages.world_view(opts, inputs)))


def test_each_cut_sees_only_what_its_stages_read(tmp_path: Path) -> None:
    settings = {"safe_houses": {"garage_choice": {"h1": "built"}}, "forest": "dense"}
    edits = [
        Edit(0, "set", "buildings", "b1", {"height_m": 20}),
        Edit(1, "delete", "buildings", "b2"),
        Edit(2, "set", "roads", "r1", {"lanes_forward": 2}),
        Edit(3, "set", "name_signs", "s1", {"text": "A"}),
        Edit(4, "add", "service_spots", "p1", {"x": 1}),
        Edit(5, "delete", "props", "prop:1"),
        Edit(6, "delete", "kit", "kit:1"),
        Edit(7, "set", "banks", "k1", {"crest_m": 3}),
        Edit(8, "set", "pinned_places", "home", {"x": 1}),
    ]
    inputs = _inputs(tmp_path, settings, edits)
    opts = BuildOptions.from_recipe(25.0, settings)
    views = stages.cut_views(*stages.world_view(opts, inputs))
    terrain = views[stages.TERRAIN][1]
    assert [(e.op, e.layer, e.feature) for e in terrain.edits] == [
        ("set", "roads", "r1"),
        ("set", "banks", "k1"),
        ("delete", "buildings", "b2"),
    ]
    assert terrain.recipe.settings == {"forest": "dense"}
    assert terrain.map_entry is not None and terrain.map_entry.recipe.settings == {
        "forest": "dense"
    }
    streets = views[stages.STREETS][1]
    assert [e.layer for e in streets.edits] == [
        "buildings",
        "buildings",
        "roads",
        "name_signs",
        "service_spots",
        "banks",
    ]
    assert streets.recipe.settings == settings
    world = views[stages.WORLD][1]
    assert "props" in [e.layer for e in world.edits] and "kit" in [e.layer for e in world.edits]
    assert "pinned_places" not in [e.layer for e in world.edits]


def test_each_cut_key_moves_with_the_inputs_of_its_own_stages(tmp_path: Path) -> None:
    base_edits = [Edit(0, "set", "roads", "r1", {"lanes_forward": 2})]
    base = _cut_keys(_inputs(tmp_path / "base", {}, base_edits))
    cases: dict[str, tuple[dict[str, Any], list[Edit], tuple[str, ...]]] = {
        "height": ({}, [Edit(1, "set", "buildings", "b1", {"height_m": 20})], ("streets", "world")),
        "sign": ({}, [Edit(1, "set", "name_signs", "s1", {"text": "B"})], ("streets", "world")),
        "spot": ({}, [Edit(1, "add", "service_spots", "p1", {"x": 1})], ("streets", "world")),
        "garage": (
            {"safe_houses": {"garage_choice": {"h1": "built"}}},
            [],
            ("streets", "world"),
        ),
        "prop": ({}, [Edit(1, "delete", "props", "prop:1")], ("world",)),
        "kit": ({}, [Edit(1, "delete", "kit", "kit:1")], ("world",)),
        "pin": ({}, [Edit(1, "add", "pinned_places", "home", {"x": 1})], ()),
        "removed": ({}, [Edit(1, "delete", "buildings", "b1")], ("terrain", "streets", "world")),
        "road": (
            {},
            [Edit(1, "set", "roads", "r2", {"width_m": 9})],
            ("terrain", "streets", "world"),
        ),
        "unknown layer": (
            {},
            [Edit(1, "set", "new_layer", "x", {})],
            ("terrain", "streets", "world"),
        ),
    }
    for name, (settings, extra, moved) in cases.items():
        keys = _cut_keys(_inputs(tmp_path / name.replace(" ", "_"), settings, base_edits + extra))
        changed = tuple(c for c in stages.CUTS if keys[c] != base[c])
        assert changed == moved, name
    # A building deleted and then set again is not deleted: the ground's key is as before.
    back = [Edit(1, "delete", "buildings", "b1"), Edit(2, "set", "buildings", "b1", {"x": 1})]
    keys = _cut_keys(_inputs(tmp_path / "back", {}, base_edits + back))
    assert keys["terrain"] == base["terrain"] and keys["streets"] != base["streets"]


def test_a_cut_without_an_output_folder_keeps_the_files_of_the_cut_before(tmp_path: Path) -> None:
    library = tmp_path / "lib"
    first = library / "cache" / "dem.bin"
    second = library / "cache" / "roads.bin"
    first.parent.mkdir(parents=True)
    first.write_bytes(b"heights")
    second.write_bytes(b"roads")
    build = library / "maps" / "m" / "build"
    out = build / "out.partial"
    store = stages.StageStore(build, {"library": library})
    common: dict[str, Any] = {"log_entries": [], "reads": {}, "extra": {}}
    store.save(stages.TERRAIN, {"k": 1}, state={"a": 1}, out=out, opened={str(first)}, **common)
    assert not out.exists() and not (store.path(stages.TERRAIN) / "out").exists()
    store.save(
        stages.STREETS,
        {"k": 2},
        state={"a": 2},
        out=out,
        opened={str(second)},
        inherit=store.rows(stages.TERRAIN),
        **common,
    )
    assert [r[1] for r in store.rows(stages.STREETS)] == ["cache/dem.bin", "cache/roads.bin"]
    restored = store.load(stages.STREETS, out)
    assert restored.state == {"a": 2} and not out.exists()
    first.write_bytes(b"other")
    assert not store.check(stages.STREETS, {"k": 2}).usable
    assert set(store.cut_bytes()) == {stages.TERRAIN, stages.STREETS}


def test_state_digests_follow_content_not_order_or_place(tmp_path: Path) -> None:
    import numpy as np

    from saearth.build import statedigest

    a, b = tmp_path / "a", tmp_path / "b"
    one: dict[str, Any] = {
        "s": {"x", "y", "z"},
        "d": {"k1": 1.5, "k2": [1, 2]},
        "p": a / "models" / "t.dff",
        "arr": np.arange(6, dtype=np.float32),
    }
    two: dict[str, Any] = {
        "s": {"z", "x", "y"},
        "d": {"k2": [1, 2], "k1": 1.5},
        "p": b / "models" / "t.dff",
        "arr": np.arange(6, dtype=np.float32),
    }
    one["note"], two["note"] = "structures: 4 piers, 1.5 s", "structures: 4 piers, 2.0 s"
    d1, _ = statedigest.digests(one, [("out", str(a))])
    d2, _ = statedigest.digests(two, [("out", str(b))])
    assert d1 == d2
    two["arr"][3] = 9.0
    two["d"]["k2"] = [2, 1]
    d3, _ = statedigest.digests(two, [("out", str(b))])
    assert statedigest.differing(d1, d3) == ["arr", "d"]
    base = np.zeros((4, 4))
    loop: list[Any] = []
    loop.append(loop)
    _, shared = statedigest.digests({"real": base, "row": base[1], "loop": loop}, [])
    assert shared == ["real (4, 4), row (4,)"]


_HIDDEN = {"value": 1.0}
"""An input the stand-in ground stage reads that no key covers (the audit's test)."""


def _fake_terrain(opts: Any, inputs: Any, out: Path, *, log: Any, progress: Any, source: str):  # type: ignore[no-untyped-def]
    from types import SimpleNamespace

    import numpy as np

    del opts, out, log, progress, source
    real = np.full(4, _HIDDEN["value"])
    graded = SimpleNamespace(heights=real)
    roads = sorted(e.feature for e in inputs.edits if e.layer == "roads")
    seen = sorted((e.op, e.layer) for e in inputs.edits)
    return locals()


def _fake_streets(  # type: ignore[no-untyped-def]
    opts, inputs, out, *, log, progress, source, real=None, graded=None, roads=None
):
    del opts, out, log, progress, source
    heights = [e.props.get("height_m", 0) for e in inputs.edits if e.layer == "buildings"]
    assert graded.heights is real  # one object after a stored cut too
    real += sum(heights)  # in place, as the buildings stage levels pads
    seen_streets = sorted({e.layer for e in inputs.edits})
    return locals()


def _fake_placements(  # type: ignore[no-untyped-def]
    opts,
    inputs,
    out,
    *,
    log,
    progress,
    source,
    real=None,
    graded=None,
    roads=None,
    heights=None,
    tile_store=None,
):
    del opts, log, progress, source, tile_store
    props = sorted(e.feature for e in inputs.edits if e.layer == "props")
    out.mkdir(parents=True, exist_ok=True)
    (out / "tiles.bin").write_bytes(
        graded.heights.tobytes() + repr((roads, heights, props)).encode()
    )
    return locals()


def _fake_finish(opts, inputs, out, *, log, progress, source, **state):  # type: ignore[no-untyped-def]
    from saearth.build.pipeline import BuildResult

    (out / "seen.txt").write_text(repr(sorted(state)), encoding="utf-8")
    return BuildResult(out, [], "", {})


def _fake_pipeline(monkeypatch: Any) -> Any:
    import saearth.build.pipeline as pipeline

    segments = {
        stages.TERRAIN: _fake_terrain,
        stages.STREETS: _fake_streets,
        stages.WORLD: _fake_placements,
    }
    takes = {cut: pipeline._takes(f) for cut, f in segments.items()}
    keep = {
        stages.WORLD: frozenset(
            {"real", "graded", "roads", "heights", "props", "seen", "seen_streets"}
        ),
        stages.STREETS: takes[stages.WORLD] | {"seen", "seen_streets"},
        stages.TERRAIN: takes[stages.STREETS] | takes[stages.WORLD] | {"seen"},
    }
    monkeypatch.setattr(pipeline, "_SEGMENTS", segments)
    monkeypatch.setattr(pipeline, "_SEGMENT_TAKES", takes)
    monkeypatch.setattr(pipeline, "_CUT_STATE", keep)
    monkeypatch.setattr(pipeline, "_finish", _fake_finish)
    return pipeline


def _fake_build(pipeline: Any, tmp_path: Path, edits: list[Edit], name: str) -> Any:
    from saearth.build.log import BuildLog
    from saearth.build.progress import Progress

    library = Library(tmp_path / "lib")
    try:
        entry = library.open_map("stage-test")
    except Exception:
        entry = library.create_map(Recipe(name="Stage Test", center=(41.0, -77.0)))
    inputs = BuildInputs(entry.recipe, library.root, tmp_path / "game", entry, edits)
    out = tmp_path / name
    store = stages.StageStore(entry.build_dir, {"library": library.root})
    result = pipeline.run(
        BuildOptions.from_recipe(0.0, {}),
        inputs,
        out,
        log=BuildLog(),
        progress=Progress(),
        source="test",
        stages=store,
    )
    files = {p.name: p.read_bytes() for p in sorted(out.iterdir())}
    return result.resumed_from, files


def test_a_build_carries_on_from_the_latest_cut_it_can_use(
    tmp_path: Path, monkeypatch: Any
) -> None:
    pipeline = _fake_pipeline(monkeypatch)
    road = Edit(0, "set", "roads", "r1", {"lanes_forward": 2})
    first, full = _fake_build(pipeline, tmp_path, [road], "a")
    assert first is None
    again, same = _fake_build(pipeline, tmp_path, [road], "b")
    assert again == stages.WORLD and same == full
    height = Edit(1, "set", "buildings", "b1", {"height_m": 3})
    plain = _fake_build(pipeline, tmp_path, [road, height], "c")
    prop = Edit(2, "delete", "props", "prop:1")
    plain_prop = _fake_build(pipeline, tmp_path, [road, height, prop], "d")
    road2 = Edit(3, "set", "roads", "r2", {"width_m": 9})
    plain_road = _fake_build(pipeline, tmp_path, [road, height, prop, road2], "e")
    assert (plain[0], plain_prop[0], plain_road[0]) == (stages.TERRAIN, stages.STREETS, None)
    # Each equals a build of the same inputs from nothing.
    for edits, got in (
        ([road, height], plain),
        ([road, height, prop], plain_prop),
        ([road, height, prop, road2], plain_road),
    ):
        Library(tmp_path / "lib").open_map("stage-test")
        import shutil

        shutil.rmtree(tmp_path / "lib" / "maps" / "stage-test" / "build", ignore_errors=True)
        fresh = _fake_build(pipeline, tmp_path, edits, "f" + str(len(edits)))
        assert fresh[0] is None and fresh[1] == got[1]
    # The heights the buildings stage wrote in place reached the tiles through the store.
    assert b"(['r1'], [3], [])" in plain[1]["tiles.bin"]


def test_the_reuse_audit_finds_an_input_no_key_covers(tmp_path: Path, monkeypatch: Any) -> None:
    import pytest

    pipeline = _fake_pipeline(monkeypatch)
    monkeypatch.setenv(pipeline.AUDIT_ENV, "1")
    monkeypatch.setitem(_HIDDEN, "value", 1.0)
    _fake_build(pipeline, tmp_path, [], "a")
    height = Edit(1, "set", "buildings", "b1", {"height_m": 3})
    assert _fake_build(pipeline, tmp_path, [height], "b")[0] == stages.TERRAIN
    _HIDDEN["value"] = 2.0
    prop = Edit(2, "delete", "props", "prop:1")
    with pytest.raises(pipeline.ReuseAuditError) as found:
        _fake_build(pipeline, tmp_path, [height, prop], "c")
    assert "state at the streets cut differs in ['graded', 'real']" in str(found.value)
    assert "output differs" in str(found.value)
    assert not (tmp_path / "c.audit").exists() and not (tmp_path / "c.audit-store").exists()


def test_a_build_without_a_store_runs_every_segment_and_keeps_their_layers(
    tmp_path: Path, monkeypatch: Any
) -> None:
    from saearth.build.log import BuildLog
    from saearth.build.progress import Progress

    pipeline = _fake_pipeline(monkeypatch)
    seen: dict[str, Any] = {}

    def finish(opts: Any, inputs: Any, out: Path, *, head_layers: Any = None, **state: Any) -> Any:
        seen.update(head_layers or {})
        return _fake_finish(opts, inputs, out, **state)  # type: ignore[no-untyped-call]

    monkeypatch.setattr(pipeline, "_finish", finish)
    stored = _fake_build(pipeline, tmp_path / "a", [Edit(0, "set", "roads", "r1", {})], "out")
    library = Library(tmp_path / "b" / "lib")
    entry = library.create_map(Recipe(name="Stage Test", center=(41.0, -77.0)))
    out = tmp_path / "b" / "out"
    inputs = BuildInputs(
        entry.recipe, library.root, tmp_path / "game", entry, [Edit(0, "set", "roads", "r1", {})]
    )
    result = pipeline.run(
        BuildOptions.from_recipe(0.0, {}),
        inputs,
        out,
        log=BuildLog(),
        progress=Progress(),
        source="test",
    )
    assert result.resumed_from is None
    assert {p.name: p.read_bytes() for p in sorted(out.iterdir())} == stored[1]
    assert {"real", "seen", "seen_streets", "props"} <= set(seen)


def test_the_key_names_the_compiled_module() -> None:
    # Work stored by one compiled module is not carried on by another: the code digest
    # covers Python files only.
    digest = stages.library_versions()["saearth_native"]
    assert digest == "none" or len(digest) == 64
    assert stages.library_versions()["saearth_native"] == digest
