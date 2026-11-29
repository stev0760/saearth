"""The map picture (get_world_map) and the map markers (list_map_markers): picture
bytes, extent maths, the picture cache and its key, marker ids and layers, offline
behaviour. Synthetic data only."""

from __future__ import annotations

import base64
import hashlib
import json
import struct
import urllib.request
import zlib
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from saearth.api import REGISTRY, EngineContext, EngineError
from saearth.api import worldmap as wm
from saearth.cli.main import EXIT_OK, main
from saearth.edits import EditLog
from saearth.generate import analysis, mapshapes, radar
from saearth.generate.poi_inputs import (
    MAP_SOURCES,
    LayerIds,
    MapInputs,
    ScanInputError,
    load_map_layers,
)
from saearth.generate.surfaces import Surface
from saearth.library import Library, Recipe
from saearth.model.coords import LocalFrame
from saearth.model.roadgraph import RoadEdge, RoadGraph, RoadNode
from saearth.scm.minimal import build_minimal_scm, read_restart_points
from saearth.writers.png import encode_png
from test_poi_candidates import scan, write_layer


def square(x0: float, y0: float, x1: float, y1: float) -> np.ndarray:
    return np.array([(x0, y0), (x1, y0), (x1, y1), (x0, y1)], dtype=np.float64)


def synthetic_layers(lo: float = -3000.0, hi: float = 3000.0) -> radar.MapLayers:
    n = 48
    classes = np.full((n, n), Surface.FIELD, dtype=np.uint8)
    classes[: n // 2, : n // 2] = Surface.WOOD  # south-west quarter
    return radar.MapLayers(
        extent=(lo, hi),
        cell_classes=classes,
        cell_spacing=(hi - lo) / n,
        water_rings=[(square(1500, 1500, 2500, 2500),)],  # north-east
        water_lines=[(np.array([(-3000.0, 2000.0), (0.0, 2000.0)]), 30.0)],
        building_rings=[(square(-2500, 2000, -2200, 2300),)],
        roads=[radar.RoadLine(np.array([(-3000.0, -500.0), (3000.0, -500.0)]), 30.0, "main")],
        rails=[radar.RailLine(np.array([(-3000.0, -1500.0), (3000.0, -1500.0)]))],
    )


SYNTHETIC_IDS = LayerIds(
    water_rings=("water:osm:way/1",),
    water_lines=("osm:way/2",),
    building_rings=("osm:way/3",),
    roads=("osm:way/4#0",),
    rails=("osm:way/5",),
)


def decode_png(data: bytes) -> np.ndarray:
    """Read back what ``encode_png`` writes (RGBA, filter 0 on every row)."""
    assert data[:8] == b"\x89PNG\r\n\x1a\n"
    pos, idat, w, h = 8, b"", 0, 0
    while pos < len(data):
        (length,) = struct.unpack(">I", data[pos : pos + 4])
        kind = data[pos + 4 : pos + 8]
        body = data[pos + 8 : pos + 8 + length]
        if kind == b"IHDR":
            w, h = struct.unpack(">II", body[:8])
        elif kind == b"IDAT":
            idat += body
        pos += 12 + length
    raw = np.frombuffer(zlib.decompress(idat), dtype=np.uint8).reshape(h, 1 + w * 4)
    return raw[:, 1:].reshape(h, w, 4)


# --------------------------------------------------------------------------------------
# Picture and extent
# --------------------------------------------------------------------------------------


def test_picture_bytes_are_deterministic_and_north_up() -> None:
    a = encode_png(radar.render_map(synthetic_layers(), 256))
    b = encode_png(radar.render_map(synthetic_layers(), 256))
    assert a == b
    img = decode_png(a)
    assert img.shape == (256, 256, 4)

    def at(x: float, y: float) -> tuple[int, ...]:
        px, py = wm.world_to_pixel(x, y, -3000.0, 3000.0, 256)
        return tuple(int(v) for v in img[int(py), int(px), :3])

    assert at(-1500, -2500) == radar.CLEAN.ground[Surface.WOOD]
    assert at(2000, 2000) == radar.CLEAN.water
    assert at(-1000, 2000) == radar.CLEAN.water  # the stream line
    assert at(-2350, 2150) == radar.CLEAN.building
    assert at(0, -500) == radar.CLEAN.road["main"]


def test_extent_maths() -> None:
    lo, hi, size = -3000.0, 3000.0, 1024
    assert wm.world_to_pixel(lo, hi, lo, hi, size) == (0.0, 0.0)  # north-west corner
    assert wm.world_to_pixel(hi, lo, lo, hi, size) == (size, size)  # south-east corner
    assert wm.world_to_pixel(0.0, 0.0, lo, hi, size) == (size / 2, size / 2)
    for x, y in [(-2999.0, 1234.5), (17.25, -2500.0), (2999.9, 0.1)]:
        px, py = wm.world_to_pixel(x, y, lo, hi, size)
        assert wm.pixel_to_world(px, py, lo, hi, size) == pytest.approx((x, y))
    doc = wm.extent_doc(lo, hi, 512)
    assert (doc["west"], doc["east"], doc["south"], doc["north"]) == (lo, hi, lo, hi)
    assert doc["metres_per_px"] == pytest.approx(6000 / 512)
    assert "north-west" in doc["orientation"]


def fake_inputs(calls: list[int]) -> Any:
    def load(cache_dir: Path, frame: LocalFrame, extent: tuple[float, float], edits: Any) -> Any:
        del cache_dir, frame, edits
        calls.append(1)
        return MapInputs(
            synthetic_layers(*extent), ("railways not cached (test)",), {}, SYNTHETIC_IDS
        )

    return load


def make_map(library: Library, name: str = "Test Town", core_km: float = 6.0) -> str:
    recipe = Recipe.from_dict({"name": name, "center": [41.0, -77.0], "core_km": core_km})
    return library.create_map(recipe).map_id


def test_get_world_map_caches_and_rebuilds(
    ctx: EngineContext, library: Library, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[int] = []
    monkeypatch.setattr(wm, "load_map_layers", fake_inputs(calls))
    map_id = make_map(library, core_km=2.0)
    first = REGISTRY.call(ctx, "get_world_map", {"map_id": map_id, "size": 512})
    assert first["cached"] is False and calls == [1]
    assert first["extent"]["west"] == -1000.0 and first["extent"]["north"] == 1000.0
    assert first["notes"] == ["railways not cached (test)"]
    folder = library.open_map(map_id).path / "thumbs" / "worldmap"
    key = first["key"]
    assert sorted(p.name for p in folder.iterdir()) == sorted(
        [f"{key}-{s}.png" for s in wm.SIZES]
        + [f"{key}-ground-{s}.png" for s in wm.SIZES]
        + [f"{key}.json", f"{key}-shapes"]
    )
    assert len(list((folder / f"{key}-shapes").iterdir())) == 4 * 4  # 2 km, 500 m tiles
    # Another size and include_data come from the cache.
    big = REGISTRY.call(
        ctx, "get_world_map", {"map_id": map_id, "size": 2048, "include_data": True}
    )
    assert big["cached"] is True and calls == [1] and big["key"] == first["key"]
    data = base64.b64decode(big["data_base64"])
    assert data == Path(big["path"]).read_bytes()
    assert decode_png(data).shape == (2048, 2048, 4)
    assert "data_base64" not in first

    # A service choice or a finding review leaves the picture alone ...
    log = EditLog(library.open_map(map_id).edits_path)
    log.append("add", "service_spots", "fuel/osm:node/1", {"state": "chosen"})
    log.append("add", "findings", "x:1", {"reviewed": True})
    again = REGISTRY.call(ctx, "get_world_map", {"map_id": map_id, "size": 512})
    assert again["cached"] is True and again["key"] == first["key"]
    # ... a road edit rebuilds it, and the old files go.
    log.append("set", "roads", "osm:way/1#0", {"deck": "keep"})
    rebuilt = REGISTRY.call(ctx, "get_world_map", {"map_id": map_id, "size": 512})
    assert rebuilt["cached"] is False and rebuilt["key"] != first["key"] and calls == [1, 1]
    assert not any(p.name.startswith(first["key"]) for p in folder.iterdir())
    # Same inputs, same bytes.
    assert Path(rebuilt["path"]).read_bytes() == Path(rebuilt["path"]).read_bytes()

    with pytest.raises(EngineError):
        REGISTRY.call(ctx, "get_world_map", {"map_id": map_id, "size": 700})


def test_key_follows_snapshots_and_recipe(library: Library) -> None:
    map_id = make_map(library)
    entry = library.open_map(map_id)
    key = wm.picture_key(library, entry)
    assert wm.picture_key(library, entry) == key
    manifest = library.cache_dir / MAP_SOURCES[0] / "manifest.json"
    manifest.parent.mkdir(parents=True)
    manifest.write_text('{"requests": {}}', encoding="utf-8")
    newer = wm.picture_key(library, entry)
    assert newer != key
    other = library.open_map(make_map(library, "Other Town", core_km=4.0))
    assert wm.picture_key(library, other) != newer


def test_picture_never_fetches(
    ctx: EngineContext, library: Library, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    def no_network(*args: object, **kwargs: object) -> object:
        raise AssertionError("the network was used")

    monkeypatch.setattr(urllib.request, "urlopen", no_network)
    with pytest.raises(ScanInputError):
        load_map_layers(tmp_path / "cache", LocalFrame(41.0, -77.0), (-500.0, 500.0))
    map_id = make_map(library)
    with pytest.raises(EngineError) as err:
        REGISTRY.call(ctx, "get_world_map", {"map_id": map_id})
    assert "missing" in err.value.message


# --------------------------------------------------------------------------------------
# Markers
# --------------------------------------------------------------------------------------


def test_restart_points_round_trip() -> None:
    hospitals = [(10.5, -20.25, 30.0, 90.0), (-1.0, 2.0, 3.0, 0.0)]
    police = [(100.0, 200.0, 5.5, 180.0)]
    scm = build_minimal_scm((0.0, 0.0, 1.0), hospitals, police)
    assert read_restart_points(scm) == {"hospital": hospitals, "police": police}
    default = read_restart_points(build_minimal_scm((7.0, 8.0, 9.0)))
    assert default == {"hospital": [(7.0, 8.0, 9.0, 0.0)], "police": [(7.0, 8.0, 9.0, 0.0)]}


def by_layer(result: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {layer["id"]: layer for layer in result["layers"]}


def test_markers_of_an_unbuilt_map_are_unavailable(ctx: EngineContext, library: Library) -> None:
    map_id = make_map(library)
    layers = by_layer(REGISTRY.call(ctx, "list_map_markers", {"map_id": map_id}))
    assert list(layers) == [
        "safe_houses",
        "service_picks",
        "service_candidates",
        "pickup_picks",
        "pickup_candidates",
        "pinned_places",
        "places",
        "respawns",
        "findings",
        "name_signs",
        "props",
        "kit",
        "story_places",
        "contacts",
        "missions",
    ]
    # The user's own pins and missions need no build or scan: available, empty.
    pins = layers.pop("pinned_places")
    assert pins["available"] and pins["count"] == 0
    missions = layers.pop("missions")
    assert missions["available"] and missions["count"] == 0
    assert all(not layer["available"] and layer["note"] for layer in layers.values())
    with pytest.raises(EngineError):
        REGISTRY.call(ctx, "list_map_markers", {"map_id": map_id, "layers": ["parked"]})


def build_outputs(library: Library, map_id: str) -> None:
    entry = library.open_map(map_id)
    (entry.build_dir / "saearth-places.txt").write_text(
        "# name x y z [heading]\nkeys next=F7\nspawn 0.0 0.0 ground\n"
        "runway_end 400.5 -10.0 ground 98\nbad x y ground\n",
        encoding="ascii",
    )
    script = entry.build_dir / "data" / "script"
    script.mkdir(parents=True)
    (script / "main.scm").write_bytes(
        build_minimal_scm((0.0, 0.0, 1.5), [(50.0, 60.0, 2.0, 90.0)], None)
    )
    n = {"s": (0.0, -100.0), "n": (0.0, 100.0), "w": (-100.0, 0.0), "e": (100.0, 0.0)}
    base: dict[str, Any] = {
        "highway": "residential",
        "mode": "vehicle",
        "lanes_forward": 1,
        "lanes_backward": 1,
        "width_m": 8.2,
        "width_source": "default",
        "oneway": False,
        "speed_kmh": 40.0,
    }
    graph = RoadGraph(
        tuple(RoadNode(k, x, y) for k, (x, y) in n.items()),
        (
            RoadEdge(id="osm:way/1#0", start="s", end="n", points=(n["s"], n["n"]), **base),
            RoadEdge(id="osm:way/2#0", start="w", end="e", points=(n["w"], n["e"]), **base),
        ),
    )
    found = analysis.assemble(
        analysis.detect_crossings(graph) + analysis.detect_stage_notes([("water", "a note")])
    )
    (entry.build_dir / "findings.json").write_text(
        json.dumps(analysis.findings_document(found)), encoding="utf-8"
    )


def test_markers_layers_ids_and_choices(ctx: EngineContext, library: Library) -> None:
    map_id = write_layer(library, scan())
    build_outputs(library, map_id)
    first = REGISTRY.call(ctx, "list_map_markers", {"map_id": map_id})
    second = REGISTRY.call(ctx, "list_map_markers", {"map_id": map_id})
    assert first == second
    layers = by_layer(first)
    later = {"name_signs", "props", "kit", "story_places", "contacts"}  # spike 60 layers
    assert all(
        layer["available"]
        for name, layer in layers.items()
        if not name.startswith("pickup_") and name not in later
    )
    ids = [m["id"] for layer in first["layers"] for m in layer["markers"]]
    assert len(ids) == len(set(ids))

    picks = layers["service_picks"]["markers"]
    cands = layers["service_candidates"]["markers"]
    assert picks and all(m["id"].startswith("service:") and m["movable"] for m in picks)
    assert {m["state"] for m in picks} == {"picked"}
    assert {m["state"] for m in cands} == {"candidate"}
    spray = next(m for m in picks if m["kind"] == "spray")
    assert spray["data"]["candidate"]["reasons"] and spray["data"]["match"] in (
        "real",
        "substitute",
    )

    places = {m["id"]: m for m in layers["places"]["markers"]}
    assert sorted(places) == ["place:runway_end", "place:spawn"]
    assert places["place:spawn"]["kind"] == "player_start"
    assert (places["place:runway_end"]["x"], places["place:runway_end"]["heading_deg"]) == (
        400.5,
        98.0,
    )
    respawns = {m["id"]: m for m in layers["respawns"]["markers"]}
    assert respawns["respawn:hospital:0"]["x"] == 50.0
    assert respawns["respawn:police:0"]["x"] == 0.0  # defaults to the player start
    finds = layers["findings"]["markers"]
    assert len(finds) == 1 and finds[0]["state"] == "open"  # the stage note has no position
    assert "no place on the map" in layers["findings"]["note"]

    # Reject a candidate and move a pick: ids stay, states follow the override log.
    cand = cands[0]["id"].removeprefix("service:")
    REGISTRY.call(
        ctx, "choose_service_spot", {"map_id": map_id, "candidate_id": cand, "chosen": False}
    )
    pick = spray["id"].removeprefix("service:")
    REGISTRY.call(
        ctx, "move_service_spot", {"map_id": map_id, "candidate_id": pick, "x": -50.0, "y": 5.0}
    )
    REGISTRY.call(
        ctx, "review_finding", {"map_id": map_id, "finding_id": finds[0]["data"]["finding_id"]}
    )
    after = by_layer(REGISTRY.call(ctx, "list_map_markers", {"map_id": map_id}))
    moved = next(m for m in after["service_picks"]["markers"] if m["id"] == spray["id"])
    assert (moved["state"], moved["x"], moved["y"]) == ("moved", -50.0, 5.0)
    rejected = next(m for m in after["service_candidates"]["markers"] if m["id"] == cands[0]["id"])
    assert rejected["state"] == "rejected"
    assert after["findings"]["markers"][0]["state"] == "reviewed"

    only = REGISTRY.call(ctx, "list_map_markers", {"map_id": map_id, "layers": ["places"]})
    assert [layer["id"] for layer in only["layers"]] == ["places"]


def test_cli_worldmap(
    capsys: pytest.CaptureFixture[str], library: Library, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[int] = []
    monkeypatch.setattr(wm, "load_map_layers", fake_inputs(calls))
    map_id = make_map(library)
    root = str(library.root)
    assert main(["--library", root, "worldmap", "picture", map_id, "--size", "512"]) == EXIT_OK
    doc = json.loads(capsys.readouterr().out)
    assert Path(doc["path"]).is_file() and doc["size"] == 512
    digest = hashlib.sha256(Path(doc["path"]).read_bytes()).hexdigest()
    assert (
        digest == hashlib.sha256(encode_png(radar.render_map(synthetic_layers(), 512))).hexdigest()
    )
    assert main(["--library", root, "worldmap", "markers", map_id, "--layer", "places"]) == EXIT_OK
    assert [layer["id"] for layer in json.loads(capsys.readouterr().out)["layers"]] == ["places"]


# --------------------------------------------------------------------------------------
# Vector shapes
# --------------------------------------------------------------------------------------


def test_clip_ring_and_polyline() -> None:
    rect = (0.0, 0.0, 10.0, 10.0)
    cut = mapshapes.clip_ring(square(-5, -5, 5, 5), rect)
    assert cut is not None
    assert sorted(map(tuple, cut.tolist())) == [(0.0, 0.0), (0.0, 5.0), (5.0, 0.0), (5.0, 5.0)]
    assert mapshapes.clip_ring(square(20, 20, 30, 30), rect) is None
    inside = square(1, 1, 2, 2)
    kept = mapshapes.clip_ring(inside, rect)
    assert kept is not None and np.array_equal(kept, inside)

    line = np.array([(-5.0, 5.0), (15.0, 5.0), (15.0, 8.0), (5.0, 8.0), (5.0, 20.0)])
    pieces = mapshapes.clip_polyline(line, rect)
    assert [p.tolist() for p in pieces] == [
        [[0.0, 5.0], [10.0, 5.0]],
        [[10.0, 8.0], [5.0, 8.0], [5.0, 10.0]],
    ]
    assert mapshapes.clip_polyline(np.array([(20.0, 0.0), (30.0, 0.0)]), rect) == []


def test_tiles_cover_the_map_with_stable_ids() -> None:
    layers = synthetic_layers()
    tiles = mapshapes.tile_shapes(layers, SYNTHETIC_IDS)
    assert len(tiles) == 12 * 12
    assert tiles == mapshapes.tile_shapes(layers, SYNTHETIC_IDS)  # deterministic
    by_id: dict[str, list[tuple[int, int]]] = {}
    for key, feats in tiles.items():
        for f in feats:
            by_id.setdefault(f["id"], []).append(key)
    # The road along y = -500 runs through every column, in the rows next to it.
    assert {c for c, _ in by_id["osm:way/4#0"]} == set(range(12))
    # The building is in one tile only: x -2500, y 2000 is column 1, row 10.
    assert by_id["osm:way/3"] == [(1, 10)]
    # The lake 1500..2500 is cut into the tiles it covers.
    assert sorted(by_id["water:osm:way/1"]) == [(9, 9), (9, 10), (10, 9), (10, 10)]
    lake = next(f for f in tiles[(9, 9)] if f["layer"] == "water")
    xs, ys = lake["rings"][0][0::2], lake["rings"][0][1::2]
    assert (min(xs), max(xs), min(ys), max(ys)) == (1500.0, 2000.0, 1500.0, 2000.0)
    road = next(f for f in tiles[(0, 4)] if f["layer"] == "road")
    assert road["kind"] == "main" and road["width_m"] == 30.0
    layers_in_order = [f["layer"] for f in tiles[(1, 10)]]
    assert layers_in_order == sorted(layers_in_order, key=mapshapes._LAYER_ORDER.__getitem__)


def test_get_map_shapes(
    ctx: EngineContext, library: Library, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[int] = []
    monkeypatch.setattr(wm, "load_map_layers", fake_inputs(calls))
    map_id = make_map(library)
    args = {"map_id": map_id, "west": -2600.0, "south": 1900.0, "east": -2100.0, "north": 2400.0}
    first = REGISTRY.call(ctx, "get_map_shapes", args)
    assert first["cached"] is False and calls == [1]
    assert [(t["col"], t["row"]) for t in first["tiles"]] == [(0, 9), (1, 9), (0, 10), (1, 10)]
    ids = {f["id"] for t in first["tiles"] for f in t["features"]}
    assert "osm:way/3" in ids and "osm:way/2" in ids
    assert first["tiles"][0]["bounds"] == {
        "west": -3000.0,
        "south": 1500.0,
        "east": -2500.0,
        "north": 2000.0,
    }
    assert first["style"]["road"]["main"].startswith("#")
    # Second call and the picture come from the same cached build.
    again = REGISTRY.call(ctx, "get_map_shapes", args)
    assert again["cached"] is True and again["tiles"] == first["tiles"] and calls == [1]
    assert REGISTRY.call(ctx, "get_world_map", {"map_id": map_id})["cached"] is True
    ground = REGISTRY.call(ctx, "get_world_map", {"map_id": map_id, "kind": "ground"})
    assert ground["cached"] is True and "ground" in Path(ground["path"]).name

    too_big = {**args, "west": -3000.0, "east": 0.0}
    with pytest.raises(EngineError) as err:
        REGISTRY.call(ctx, "get_map_shapes", too_big)
    assert "at most 9" in err.value.message
    for bad in ({"west": 0.0, "east": -1.0}, {"west": 4000.0, "east": 5000.0}):
        with pytest.raises(EngineError):
            REGISTRY.call(ctx, "get_map_shapes", {**args, **bad})
    # A road edit rebuilds the shapes too.
    EditLog(library.open_map(map_id).edits_path).append("set", "roads", "osm:way/4#0", {"x": 1})
    assert REGISTRY.call(ctx, "get_map_shapes", args)["cached"] is False
