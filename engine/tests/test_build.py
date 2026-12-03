"""The map build package: options, stage order, the cache-only input rule, the
manifest, the partial folder on a stop, and installing and switching maps in a work
copy. No game files and no network."""

from __future__ import annotations

import ast
import json
import sys
from pathlib import Path
from typing import Any

import pytest

from saearth import _platform
from saearth.api import REGISTRY, EngineContext, EngineError
from saearth.api.registry import Cancelled
from saearth.build import cached, manifest, progress, runner
from saearth.build.cached import MissingInput
from saearth.build.log import BuildLog, logging_to, note
from saearth.build.options import (
    APP_SWITCHES,
    BAD_STANDIN_TILES,
    MAP_SETTINGS,
    SPIKE_ONLY,
    TUNING,
    BuildOptions,
    standin_tiles,
)
from saearth.config import Config
from saearth.fetch import mapdata
from saearth.library import Library, Recipe
from saearth.model.coords import LocalFrame
from saearth.setup import profiles
from saearth.setup.workcopy import MARKER, WorkCopyError

ROOT = Path(__file__).resolve().parents[2]
BUILD_SRC = ROOT / "engine" / "src" / "saearth" / "build"
FULL_FLAGS = [
    "--lod-col",
    "--lod-tiles",
    standin_tiles(),
    "--ring-km",
    "20",
    "--far-clip",
    "22000",
    "--roads",
    "--water",
    "--buildings",
    "--props",
    "--surfaces",
    "--tree-lods",
    "--zones",
    "--parked",
    "--airfield",
    "--rail-freight-only",
    "--rail-boxcars",
    "--rail-max-speed",
    "12",
    "--shops",
    "ammu_nation,burger_shot,cluckin_bell,well_stacked_pizza,tattoo,gym,twenty_four_seven,"
    "barber,clothes_shop",
    "--garages",
    "--safe-houses",
]


# --------------------------------------------------------------------------------------
# Options
# --------------------------------------------------------------------------------------


def test_every_option_is_in_exactly_one_group() -> None:
    groups = [*MAP_SETTINGS, *TUNING, *SPIKE_ONLY]
    assert len(groups) == len(set(groups))
    assert set(groups) == set(BuildOptions.model_fields)


def test_normalised_ties_options_together() -> None:
    opts = BuildOptions(parked=True, rail=True, roads=False, buildings=False).normalised()
    assert opts.airfield  # parked vehicles stand on the airfield
    assert not opts.rail  # the railway needs roads
    assert not opts.facades and not opts.standins  # facades need buildings
    assert opts.normalised() == opts
    tiles = BuildOptions(lod_tiles="1,2,3").normalised()
    assert tiles.lod_count == 3


def test_app_defaults_leave_out_the_bad_standin_tile() -> None:
    opts = BuildOptions.app_defaults()
    tiles = [int(v) for v in opts.lod_tiles.split(",")]
    assert set(BAD_STANDIN_TILES).isdisjoint(tiles)
    assert len(tiles) == 576 - len(BAD_STANDIN_TILES) == opts.lod_count


def test_from_recipe_plain_switches() -> None:
    full = BuildOptions.from_recipe(20.0, {})
    assert full == BuildOptions.app_defaults()
    bare = BuildOptions.from_recipe(
        0.0,
        {
            "forest": "off",
            "shops": False,
            "pickups": False,
            "parked_vehicles": False,
            "trains": False,
            "name_signs": False,
        },
    )
    assert (bare.ring_km, bare.far_clip) == (0.0, 3000.0)
    assert not bare.stands and bare.shops == "" and not bare.garages
    assert bare.pickups == "none" and not bare.parked and bare.airfield
    assert not bare.rail and bare.no_signs
    dense = BuildOptions.from_recipe(25.0, {"forest": "dense"})
    assert dense.far_clip == 27000.0 and dense.stand_spacing == 4.5
    assert BuildOptions.from_recipe(30.0, {"far_clip_m": 9000}).far_clip == 9000.0
    with pytest.raises(ValueError, match="forest"):
        BuildOptions.from_recipe(0.0, {"forest": "jungle"})
    with pytest.raises(ValueError, match="shops"):
        BuildOptions.from_recipe(0.0, {"shops": "yes"})
    assert set(APP_SWITCHES) == {
        "forest",
        "shops",
        "pickups",
        "parked_vehicles",
        "trains",
        "name_signs",
        "driving_side",
    }


def test_driving_side_is_one_map_setting() -> None:
    assert BuildOptions.from_recipe(20.0, {}).driving_side == "right"
    assert BuildOptions.from_recipe(20.0, {}).right_hand
    left = BuildOptions.from_recipe(20.0, {"driving_side": "left"})
    assert left.driving_side == "left" and not left.right_hand
    assert "driving_side" in MAP_SETTINGS
    with pytest.raises(ValueError, match="driving_side"):
        BuildOptions.from_recipe(20.0, {"driving_side": "middle"})


def test_lane_mirror_is_a_recipe_setting_left_out_of_the_options_while_off() -> None:
    """Prototype BL-9b: read from the recipe, not an app switch; a build made before it
    existed keeps the same options dict (``manifest.outdated`` compares it)."""
    off = BuildOptions.from_recipe(20.0, {"driving_side": "left"})
    assert not off.lane_mirror and "lane_mirror" not in off.to_json()
    on = BuildOptions.from_recipe(20.0, {"driving_side": "left", "lane_mirror": True})
    assert on.lane_mirror and on.to_json()["lane_mirror"] is True
    assert "lane_mirror" in MAP_SETTINGS and "lane_mirror" not in APP_SWITCHES
    with pytest.raises(ValueError, match="lane_mirror"):
        BuildOptions.from_recipe(20.0, {"lane_mirror": "yes"})


def test_the_spike_script_parses_into_the_app_defaults(monkeypatch: pytest.MonkeyPatch) -> None:
    """``realterrain.py`` with the full flags builds exactly what the app builds."""
    monkeypatch.syspath_prepend(str(ROOT / "tools" / "spikes"))
    import realterrain  # type: ignore[import-not-found]

    monkeypatch.setattr(sys, "argv", ["realterrain.py", *FULL_FLAGS])
    args = realterrain.parse_args()
    opts = BuildOptions(**{k: v for k, v in vars(args).items() if k not in realterrain.SPIKE_ARGS})
    assert opts.normalised() == BuildOptions.app_defaults()


# --------------------------------------------------------------------------------------
# Stages and progress
# --------------------------------------------------------------------------------------


def _stage_calls(path: Path) -> list[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    out: list[tuple[int, str]] = []
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "stage"
            and node.args
            and isinstance(node.args[0], ast.Constant)
        ):
            out.append((node.lineno, str(node.args[0].value)))
    return [name for _, name in sorted(out)]


def test_pipeline_runs_the_stages_in_the_listed_order() -> None:
    assert _stage_calls(BUILD_SRC / "pipeline.py") == list(progress.STAGE_IDS)


def test_progress_is_monotonic_and_stops_when_asked() -> None:
    seen: list[tuple[float, str]] = []
    stop = {"now": False}

    def check() -> None:
        if stop["now"]:
            raise Cancelled()

    p = progress.Progress(lambda f, m: seen.append((f, m)), check)
    for stage in progress.STAGE_IDS[:-1]:
        p.stage(stage)
        p.within(1, 2, "half")
    p.stage("done")
    fractions = [f for f, _ in seen]
    assert fractions == sorted(fractions) and fractions[-1] == pytest.approx(1.0)
    assert seen[1][1].startswith("Ground: ")
    assert set(p.timings) == set(progress.STAGE_IDS[:-1])
    stop["now"] = True
    with pytest.raises(Cancelled):
        p.within(1, 2, "more")


def test_notes_go_to_the_running_build_only() -> None:
    note("outside a build: nowhere")
    log = BuildLog()
    with logging_to(log):
        note("inside")
    assert [e["message"] for e in log.entries] == ["inside"]
    assert '"message": "inside"' in log.text()


# --------------------------------------------------------------------------------------
# The cache-only rule
# --------------------------------------------------------------------------------------


def _fetch_imports(path: Path) -> list[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    names = []
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and (node.module or "").startswith("saearth.fetch"):
            names += [f"{node.module}.{a.name}" for a in node.names]
    return names


def test_build_code_reads_map_data_only_through_the_cache_only_module() -> None:
    """No module of the build but ``cached`` imports a fetch function or a whole fetch
    stage (parsers, constants and the cache check of ``fetch.mapdata`` are fine)."""
    for path in sorted(BUILD_SRC.rglob("*.py")):
        if path.name == "cached.py":
            continue
        found = [
            n
            for n in _fetch_imports(path)
            if n.rsplit(".", 1)[1].startswith(("fetch", "http_"))
            or (
                n.startswith("saearth.fetch.")
                and n.count(".") == 2
                and n != "saearth.fetch.mapdata"
            )
        ]
        assert found == [], f"{path.name} imports {found}"


def test_cache_misses_never_reach_the_network(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def no_network(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError("a build touched the network")

    from saearth.fetch import dem, overture_buildings, roads

    monkeypatch.setattr(roads, "http_post", no_network)
    monkeypatch.setattr(dem, "http_download", no_network)
    monkeypatch.setattr(overture_buildings, "http_get", no_network)
    cache = tmp_path / "cache"
    frame = LocalFrame(41.1378, -77.4508)
    extent = (-3000.0, 3000.0)
    strict = [
        (cached.elevation, "elevation"),
        (cached.road_data, "roads"),
        (cached.water_data, "water"),
        (cached.prop_data, "land_use"),
        (cached.site_data, "airfields"),
        (cached.place_data, "districts"),
        (cached.bank_data, "banks"),
        (cached.building_tag_data, "building_tags"),
        (cached.osm_pois, "pois"),
    ]
    for fn, source in strict:
        with pytest.raises(MissingInput) as caught:
            fn(cache, frame, extent)
        assert caught.value.source == source
    with pytest.raises(MissingInput):
        cached.building_data(cache, frame, extent, "overture")
    # The two with a documented fallback raise the stage's own error.
    from saearth.fetch.lines import LineFetchError
    from saearth.fetch.pois import PoiFetchError
    from saearth.fetch.stations import StationFetchError

    with pytest.raises(LineFetchError):
        cached.rail_lines(cache, frame, extent)
    with pytest.raises(StationFetchError):
        cached.rail_stations(cache, frame, extent)
    with pytest.raises(PoiFetchError):
        cached.overture_places(cache, frame, extent)


def test_the_download_lists_the_ring_elevation() -> None:
    assert "ring_elevation" in mapdata.SOURCE_IDS
    source = next(s for s in mapdata.SOURCES if s.id == "railways")
    assert "stations" in source.what


# --------------------------------------------------------------------------------------
# Manifest
# --------------------------------------------------------------------------------------


def _write(folder: Path, files: dict[str, bytes]) -> None:
    for rel, data in files.items():
        path = folder / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)


def test_manifest_is_deterministic_and_has_no_timestamps(tmp_path: Path) -> None:
    _write(tmp_path / "a", {"data/gta.dat": b"x", "models/b.dff": b"yy", "z.txt": b""})
    _write(tmp_path / "b", {"z.txt": b"", "models/b.dff": b"yy", "data/gta.dat": b"x"})
    files_a = manifest.output_files(tmp_path / "a")
    files_b = manifest.output_files(tmp_path / "b")
    assert files_a == files_b and list(files_a) == sorted(files_a)

    def make(files: dict[str, list[Any]]) -> dict[str, Any]:
        return manifest.make_manifest(
            map_id="m",
            recipe_sha256="r",
            edits_sha256="e",
            layers={"service_candidates.json": "s"},
            options=BuildOptions().to_json(),
            data={"roads": ["abc"]},
            game={"data/gta.dat": [1, "d"]},
            files=files,
        )

    one, two = make(files_a), make(files_b)
    assert json.dumps(one) == json.dumps(two)
    assert not [k for k in one if any(w in k for w in ("time", "date", "stamp", "path"))]
    assert str(tmp_path).lower() not in json.dumps(one).lower().replace("\\\\", "\\")
    _write(tmp_path / "a", {"z.txt": b"!"})
    assert make(manifest.output_files(tmp_path / "a"))["output_sha256"] != one["output_sha256"]
    current: dict[str, Any] = {
        "recipe_sha256": "r",
        "edits_sha256": "e",
        "layers": {"service_candidates.json": "s"},
        "options": BuildOptions().to_json(),
    }
    assert manifest.outdated(one, **current) == []
    assert manifest.outdated(one, **(current | {"edits_sha256": "new"})) == [
        "There are hand edits made after the build."
    ]


# --------------------------------------------------------------------------------------
# The partial folder
# --------------------------------------------------------------------------------------


def _map(library: Library, **recipe: Any) -> Any:
    doc = {"name": "Testville", "center": [41.1378, -77.4508], "ring_km": 0.0} | recipe
    return library.create_map(Recipe.from_dict(doc))


def _fake_run(stop_at: str | None) -> Any:
    from saearth.build.pipeline import BuildResult

    def run(
        opts: Any, inputs: Any, out: Path, *, log: Any, progress: Any, source: str, **_: Any
    ) -> Any:
        out.mkdir(parents=True)
        (out / "saearth-places.txt").write_text("spawn 0 0 ground\n", encoding="ascii")
        progress.stage("elevation")
        note("a note with a duration, 12.5 s")
        (out / "data").mkdir()
        (out / "data" / "gta.dat").write_text(source, encoding="ascii")
        progress.stage("roads")
        if stop_at == "roads":
            raise Cancelled()
        (out / "findings.json").write_text('{"findings": []}', encoding="utf-8")
        progress.stage("done")
        return BuildResult(out, ["spawn 0 0 ground"], "", {})

    return run


def test_a_stopped_build_leaves_the_previous_build_alone(
    library: Library, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from saearth.build import pipeline

    entry = _map(library)
    install = tmp_path / "game"
    install.mkdir()
    monkeypatch.setattr(pipeline, "run", _fake_run(None))
    first = runner.build(library, entry, install)
    out = runner.out_dir(entry)
    assert (out / "data" / "gta.dat").read_text(encoding="ascii") == "saearth build testville"
    assert (entry.build_dir / "saearth-places.txt").is_file()  # published for the world map
    assert (entry.build_dir / "findings.json").is_file()
    assert (entry.build_dir / manifest.MANIFEST_FILE).is_file()
    log = (entry.build_dir / "build-log.jsonl").read_text(encoding="utf-8")
    assert "12.5 s" not in log and "a note with a duration" in log
    assert first["files"] == 3 and set(first["timings"]) == {"elevation", "roads"}
    status = runner.status(entry)
    assert status["built"] and status["current"]

    monkeypatch.setattr(pipeline, "run", _fake_run("roads"))
    with pytest.raises(Cancelled):
        runner.build(library, entry, install)
    assert not runner.partial_dir(entry).exists()
    assert (out / "findings.json").is_file()  # the earlier build is still there
    assert runner.status(entry)["output_sha256"] == first["output_sha256"]


def test_the_build_outdates_on_edits(
    library: Library, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from saearth.build import pipeline
    from saearth.edits import EditLog

    entry = _map(library)
    monkeypatch.setattr(pipeline, "run", _fake_run(None))
    runner.build(library, entry, tmp_path)
    EditLog(entry.edits_path).append("delete", "buildings", "osm:way/1", {}, client="test")
    status = runner.status(entry)
    assert not status["current"]
    assert status["outdated_because"] == ["There are hand edits made after the build."]


def test_check_build_names_what_is_missing(library: Library, tmp_path: Path) -> None:
    entry = _map(library, core_km=4.0, ring_km=10.0)
    found = runner.check(library, entry, None)
    assert not found["ready"]
    by_id = {i["id"]: i for i in found["items"]}
    assert by_id["game_folder"]["state"] == "todo"
    assert by_id["map_size"]["state"] == "problem"
    assert by_id["map_data"]["state"] == "todo"
    assert by_id["map_data"]["action"]["function"] == "fetch_map_data"
    assert "Scenic ring elevation" in by_id["map_data"]["summary"]
    assert by_id["scan_service_spots"]["state"] == "todo"
    assert found["switches"]["forest"] == "normal"


def test_build_map_refuses_with_reasons(ctx: EngineContext, library: Library) -> None:
    entry = _map(library)
    with pytest.raises(EngineError) as caught:
        REGISTRY.call(ctx, "build_map", {"map_id": entry.map_id})
    assert caught.value.message == "The map cannot be built yet"
    assert "Map data" in caught.value.why


def test_check_says_when_the_country_drives_on_the_left(
    library: Library, monkeypatch: pytest.MonkeyPatch
) -> None:
    from saearth.fetch.country import Country

    found: dict[str, Country | None] = {"answer": Country("IE", "IE-M", "Cork")}
    monkeypatch.setattr(cached, "known_country", lambda *a, **k: found["answer"])
    entry = _map(library)

    def notice(e: Any) -> list[dict[str, Any]]:
        items = runner.check(library, library.open_map(e.map_id), None)["items"]
        return [i for i in items if i["id"] == "driving_side"]

    shown = notice(entry)
    assert len(shown) == 1 and "(IE)" in shown[0]["summary"] and not shown[0]["required"]
    left = _map(library, name="Leftville", settings={"driving_side": "left"})
    assert notice(left) == []
    found["answer"] = Country("US", "US-PA", "Lock Haven")
    assert notice(entry) == []
    found["answer"] = None  # not downloaded: nothing to say
    assert notice(entry) == []


def test_set_build_switches(ctx: EngineContext, library: Library) -> None:
    entry = _map(library)
    out = REGISTRY.call(
        ctx, "set_build_switches", {"map_id": entry.map_id, "forest": "sparse", "trains": False}
    )
    assert out["switches"]["forest"] == "sparse" and out["switches"]["trains"] is False
    opts = runner.options_for(library.open_map(entry.map_id))
    assert opts.stand_spacing == 9.0 and not opts.rail
    with pytest.raises(EngineError):
        REGISTRY.call(ctx, "set_build_switches", {"map_id": entry.map_id, "forest": "x"})
    # Land cover and farmland: on by default, off through the same function, read by
    # the builder's options; side jobs are not an app switch.
    found = REGISTRY.call(ctx, "check_build", {"map_id": entry.map_id})["switches"]
    assert found["land_cover"] is True and found["farmland"] is True
    assert "side_jobs" not in found
    out = REGISTRY.call(
        ctx, "set_build_switches", {"map_id": entry.map_id, "land_cover": False, "farmland": False}
    )
    assert out["switches"]["land_cover"] is False and out["switches"]["farmland"] is False
    opts = runner.options_for(library.open_map(entry.map_id))
    assert not opts.land_cover and not opts.farmland
    # The driving side: right unless set, kept in the recipe, read by the builder.
    assert found["driving_side"] == "right"
    out = REGISTRY.call(ctx, "set_build_switches", {"map_id": entry.map_id, "driving_side": "left"})
    assert out["switches"]["driving_side"] == "left"
    assert library.open_map(entry.map_id).recipe.settings["driving_side"] == "left"
    assert not runner.options_for(library.open_map(entry.map_id)).right_hand
    with pytest.raises(EngineError):
        REGISTRY.call(ctx, "set_build_switches", {"map_id": entry.map_id, "driving_side": "up"})


# --------------------------------------------------------------------------------------
# Installing and switching in a work copy
# --------------------------------------------------------------------------------------


@pytest.fixture
def work_copy(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    copy = tmp_path / "work-copy"
    (copy / "modloader" / "saearth-base").mkdir(parents=True)
    (copy / MARKER).write_text("test\n", encoding="utf-8")
    (copy / "gta_sa.exe").write_bytes(b"")
    (copy / "saearth-reports.txt").write_text("owner's notes\n", encoding="utf-8")
    monkeypatch.setattr(_platform, "process_running", lambda name: False)
    monkeypatch.setattr(_platform, "running_images", lambda name: [])
    return copy


def _built(tmp_path: Path, name: str, places: str) -> Path:
    out = tmp_path / f"built-{name}"
    _write(
        out,
        {
            "data/gta.dat": name.encode(),
            "data/maps/saearth/terrain.ide": b"objs\nend\n",
            "saearth-places.txt": places.encode(),
            "saearth-map.ini": b"[train]\n",
        },
    )
    return out


def _snapshot(folder: Path) -> dict[str, bytes]:
    return {
        p.relative_to(folder).as_posix(): p.read_bytes()
        for p in sorted(folder.rglob("*"))
        if p.is_file()
    }


def test_install_activate_switch_and_back(work_copy: Path, tmp_path: Path) -> None:
    before = _snapshot(work_copy)
    a = _built(tmp_path, "a", "spawn a\n")
    b = _built(tmp_path, "b", "spawn b\n")
    (work_copy / "modloader" / "saearth-spike-realterrain").mkdir()
    done = profiles.install(work_copy, "town-a", a, name="Town A", output_sha256="ha")
    assert done["active"] and done["activation"]["removed_spikes"] == ["realterrain"]
    mod = work_copy / "modloader" / "saearth-map-town-a"
    assert (mod / "data" / "gta.dat").read_bytes() == b"a"
    assert not (mod / "saearth-places.txt").exists()  # beside the exe instead
    assert (work_copy / "saearth-places.txt").read_text() == "spawn a\n"
    profiles.install(work_copy, "town-b", b, name="Town B", output_sha256="hb", activate_now=False)
    listing = profiles.list_installed(work_copy)
    assert listing["active"] == "town-a"
    assert [m["map_id"] for m in listing["maps"]] == ["town-a", "town-b"]
    profiles.activate(work_copy, "town-b")
    assert not mod.exists()
    assert (
        work_copy / "modloader" / "saearth-map-town-b" / "data" / "gta.dat"
    ).read_bytes() == b"b"
    assert (work_copy / "saearth-places.txt").read_text() == "spawn b\n"
    assert profiles.activate(work_copy, "town-b")["changed"] is False
    # Back to the start: nothing active, nothing installed; only our own files differ.
    profiles.deactivate(work_copy)
    assert profiles.list_installed(work_copy)["active"] is None
    assert not (work_copy / "saearth-places.txt").exists()
    profiles.remove(work_copy, "town-a")
    profiles.remove(work_copy, "town-b")
    after = _snapshot(work_copy)
    assert after == before  # including the owner's report file


def test_reinstall_of_the_active_map_keeps_it_active(work_copy: Path, tmp_path: Path) -> None:
    profiles.install(work_copy, "town-a", _built(tmp_path, "a", "x\n"), name="A", output_sha256="1")
    again = profiles.install(
        work_copy,
        "town-a",
        _built(tmp_path, "a2", "y\n"),
        name="A",
        output_sha256="2",
        activate_now=False,
    )
    assert again["active"] and profiles.active_map(work_copy) == "town-a"
    assert (work_copy / "saearth-places.txt").read_text() == "y\n"
    assert not (profiles.maps_root(work_copy) / "town-a.partial").exists()


def test_nothing_changes_while_the_game_runs(
    work_copy: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    profiles.install(work_copy, "town-a", _built(tmp_path, "a", "x\n"), name="A", output_sha256="1")
    monkeypatch.setattr(_platform, "running_images", lambda name: [work_copy / "gta_sa.exe"])
    with pytest.raises(WorkCopyError, match="game is running"):
        profiles.deactivate(work_copy)
    with pytest.raises(WorkCopyError, match="game is running"):
        profiles.install(
            work_copy, "town-b", _built(tmp_path, "b", "x\n"), name="B", output_sha256="2"
        )
    assert profiles.active_map(work_copy) == "town-a"


def test_a_game_running_from_another_folder_does_not_block_the_copy(
    work_copy: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The user's own install (or another copy) running does not hold this copy's files.
    own = tmp_path / "GTA San Andreas" / "gta_sa.exe"
    near = tmp_path / "work-copy-2" / "gta_sa.exe"  # a sibling whose name starts alike
    monkeypatch.setattr(_platform, "running_images", lambda name: [own, near])
    profiles.install(work_copy, "town-a", _built(tmp_path, "a", "x\n"), name="A", output_sha256="1")
    assert profiles.active_map(work_copy) == "town-a"
    profiles.deactivate(work_copy)
    assert profiles.active_map(work_copy) is None


def test_a_game_whose_folder_cannot_be_read_blocks_to_be_safe(
    work_copy: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    profiles.install(work_copy, "town-a", _built(tmp_path, "a", "x\n"), name="A", output_sha256="1")
    monkeypatch.setattr(_platform, "running_images", lambda name: [None])
    with pytest.raises(WorkCopyError, match="A game is running") as caught:
        profiles.remove(work_copy, "town-a")
    assert "cannot tell which folder" in caught.value.why
    assert profiles.active_map(work_copy) == "town-a"


def test_play_names_the_other_game_that_is_running(
    work_copy: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    profiles.install(work_copy, "town-a", _built(tmp_path, "a", "x\n"), name="A", output_sha256="1")
    started: list[Path] = []
    monkeypatch.setattr(_platform, "game_can_run_natively", lambda: True)

    def start(exe: Path) -> int:
        started.append(exe)
        return 1

    monkeypatch.setattr(_platform, "start_program", start)
    own = tmp_path / "GTA San Andreas" / "gta_sa.exe"
    monkeypatch.setattr(_platform, "running_images", lambda name: [own])
    with pytest.raises(WorkCopyError, match="Another San Andreas") as caught:
        profiles.launch(work_copy)
    assert str(own.parent) in caught.value.why
    monkeypatch.setattr(_platform, "running_images", lambda name: [work_copy / "gta_sa.exe"])
    with pytest.raises(WorkCopyError, match="already running"):
        profiles.launch(work_copy)
    assert started == []


def test_inside_compares_whole_folder_names(tmp_path: Path) -> None:
    copy = tmp_path / "copy"
    assert _platform.inside(copy / "gta_sa.exe", copy)
    assert _platform.inside(copy, copy)
    assert not _platform.inside(tmp_path / "copy-2" / "gta_sa.exe", copy)
    if sys.platform == "win32":
        assert _platform.inside(Path(str(copy).upper()) / "GTA_SA.EXE", copy)


def test_wine_processes_map_the_z_drive_and_leave_other_drives_unknown(
    tmp_path: Path,
) -> None:
    proc = tmp_path / "proc"
    for pid, argv0 in (
        ("10", "Z:\\home\\u\\copy\\gta_sa.exe"),
        ("11", "C:\\Games\\GTA San Andreas\\gta_sa.exe"),
        ("12", "/usr/bin/python3"),
        ("13", "/home/u/copy/GTA_SA.EXE"),
    ):
        (proc / pid).mkdir(parents=True)
        (proc / pid / "cmdline").write_bytes(argv0.encode() + b"\0--flag\0")
    (proc / "self").mkdir()
    images = _platform._wine_images("gta_sa.exe", proc)
    assert images == [Path("/home/u/copy/gta_sa.exe"), None, Path("/home/u/copy/GTA_SA.EXE")]


def test_only_a_marked_work_copy_is_touched(tmp_path: Path) -> None:
    folder = tmp_path / "not-a-copy"
    folder.mkdir()
    with pytest.raises(WorkCopyError):
        profiles.install(
            folder, "town-a", _built(tmp_path, "a", "x\n"), name="A", output_sha256="1"
        )
    assert sorted(p.name for p in folder.iterdir()) == []


def test_runtime_log_reports_a_crash(work_copy: Path) -> None:
    assert profiles.read_runtime_log(work_copy)["state"] == "none"
    (work_copy / "saearth-runtime.log").write_text(
        "game state 9\nFAULT code=C0000005 addr=005A0A23\n", encoding="latin-1"
    )
    found = profiles.read_runtime_log(work_copy)
    assert found["state"] == "crashed" and found["fault_address"] == "005A0A23"


def test_install_map_needs_a_game_copy(library: Library, tmp_path: Path) -> None:
    ctx = EngineContext(Config(library=library.root, sa_install=None, work_copy=None), "test")
    entry = _map(library)
    with pytest.raises(EngineError, match="no game copy"):
        REGISTRY.call(ctx, "install_map", {"map_id": entry.map_id})


SPIKE_MODULES = {p.stem for p in (ROOT / "tools" / "spikes").glob("*.py") if p.stem != "outhash"}


def test_build_code_never_imports_a_spike_script() -> None:
    """tools/spikes is not on the engine's path: an import of a spike module (even one
    inside a function) would fail only when that code runs in the app."""
    for path in sorted(BUILD_SRC.rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                names = [a.name.split(".")[0] for a in node.names]
            elif isinstance(node, ast.ImportFrom) and node.level == 0:
                names = [(node.module or "").split(".")[0]]
            else:
                continue
            assert not set(names) & SPIKE_MODULES, f"{path.name}:{node.lineno} imports {names}"


def test_pinned_places_come_from_the_recipe_and_bad_entries_are_left_out() -> None:
    from saearth.build.terrain import pinned_place_lines

    settings = {
        "pinned_places": [
            {"name": "old_mill", "x": 120.04, "y": -45.5},
            {"name": "ferry_slip", "x": -10, "y": 20, "heading_deg": 347.4},
            {"name": "old_mill", "x": 1, "y": 2},  # repeated name
            {"name": "Bad Name", "x": 1, "y": 2},
            {"name": "far_away", "x": 99999, "y": 0},
            {"name": "no_y", "x": 1},
            "not a mapping",
        ]
    }
    assert pinned_place_lines(settings) == [
        "old_mill 120.0 -45.5 ground",
        "ferry_slip -10.0 20.0 ground 347",
    ]
    assert pinned_place_lines({}) == []
    assert pinned_place_lines({"pinned_places": "x"}) == []
    assert pinned_place_lines(None) == []


# --------------------------------------------------------------------------------------
# What a built map needs in the game copy (docs/spikes/28-town-draw-calls.md)
# --------------------------------------------------------------------------------------


def test_map_requirements_name_the_plugin_only_over_the_stock_pool() -> None:
    from saearth.build.pipeline import OTHER_NODES, STOCK_NODES, map_requirements

    small = [{"cells": 10}, {"cells": 20}]
    assert map_requirements(small) == {}
    big = [{"cells": STOCK_NODES - OTHER_NODES}, {"cells": 1}]
    need = map_requirements(big)
    assert need["runtime_plugin"]["reason"] == "pointer_node_pool"
    assert need["runtime_plugin"]["pointer_nodes"] == STOCK_NODES + 1
    assert map_requirements(big) == need  # deterministic
    doc = manifest.make_manifest(
        map_id="m",
        recipe_sha256="r",
        edits_sha256="e",
        layers={},
        options=BuildOptions().to_json(),
        data={},
        game={},
        files={},
        requires=need,
    )
    assert doc["requires"] == need


def test_install_refuses_an_outdated_plugin_for_a_map_that_needs_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from saearth.api import build as api_build

    items = [
        {"id": "work_copy", "title": "Game copy", "state": "ok", "summary": "Ready."},
        {
            "id": "plugin",
            "title": "Runtime plugin",
            "state": "warning",
            "summary": "Installed, but a different version comes with this app.",
        },
    ]
    monkeypatch.setattr(api_build, "get_setup_status", lambda ctx: {"items": items})
    # A map that fits the stock pools installs with an outdated plugin (a warning).
    assert api_build._install_blockers(None) == []  # type: ignore[arg-type]
    need = {"runtime_plugin": {"pointer_nodes": 72015, "stock_pool": 70000}}
    blocked = api_build._install_blockers(None, need)  # type: ignore[arg-type]
    assert [b["id"] for b in blocked] == ["plugin"]
    assert "72015" in blocked[0]["summary"] and "crash" in blocked[0]["summary"]
    items[1]["state"] = "ok"
    assert api_build._install_blockers(None, need) == []  # type: ignore[arg-type]


def test_a_heartbeat_runs_the_stop_check_inside_a_stage(monkeypatch: pytest.MonkeyPatch) -> None:
    """Long loops beat; with a hook set the stop check runs from inside the loop, and
    without one ``beat`` does nothing (docs/spikes/46)."""
    from saearth import heartbeat
    from saearth.build.progress import Progress

    class Stop(Exception):
        pass

    calls: list[str] = []

    def check() -> None:
        calls.append("check")
        if len(calls) > 3:
            raise Stop

    monkeypatch.setattr(heartbeat, "INTERVAL_S", 0.0)
    heartbeat.beat()  # no hook: nothing happens
    progress = Progress(check=check)
    progress.stage("buildings")
    with heartbeat.hooked(progress.pulse):
        try:
            for _ in range(100):
                heartbeat.beat()
        except Stop:
            pass
    assert len(calls) == 4
    heartbeat.beat()  # the hook is gone again
    assert len(calls) == 4
