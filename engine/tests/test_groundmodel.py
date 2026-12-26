"""The ground of a built map as a 3D file (decision 0017): the glb writer, the collision
reader and the engine function. Everything here is synthetic: a collision model made
with the project's own writer, in a map folder made by the test."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import numpy as np
import pytest
from rwfury import Col

from saearth.api import REGISTRY, EngineContext, EngineError
from saearth.build.glue import customglue
from saearth.build.runner import out_dir
from saearth.build.terrain import MAP_DIR
from saearth.catalog.colread import read_col_meshes
from saearth.catalog.gltfread import read_glb
from saearth.generate import custom_models as cm
from saearth.generate.surfaces import SA_SURFACES
from saearth.library import Library, Recipe
from saearth.model.buildings import Building
from saearth.writers.col import build_col_model
from saearth.writers.glb import GlbPart, glb_bytes
from saearth.writers.ipl import IplInst, write_ipl
from saearth.writers.mesh import TriMesh
from test_custom_models import _door_node, box_parts, glb

GRASS, PAVED = 10, 4


def _surface_name(material: int) -> str:
    names = {s.id: s.name for s in SA_SURFACES.values()}
    return "ground_" + names[material].lower()


def test_glb_writer_round_trip() -> None:
    a = GlbPart(
        "ground_a",
        np.array([[0.0, 0.0, 0.0], [4.0, 0.0, 1.0], [0.0, 3.0, 2.5], [4.5, 3.25, 0.125]]),
        np.array([[0, 1, 2], [1, 3, 2]]),
        (10, 200, 30),
    )
    b = GlbPart(
        "ground_b",
        np.array([[-10.0, 5.0, 7.0], [-8.0, 5.0, 7.0], [-8.0, 9.0, 7.5]]),
        np.array([[0, 1, 2]]),
    )
    model = read_glb(glb_bytes([a, b]))
    assert len(model.parts) == 2
    for part, src in zip(model.parts, (a, b), strict=True):
        assert part.material.name == src.name
        assert np.allclose(part.positions, src.positions, atol=1e-5)
        assert np.array_equal(part.triangles, src.triangles)
    assert model.parts[0].material.color[:3] == (10, 200, 30)
    with pytest.raises(ValueError):
        glb_bytes([])
    with pytest.raises(ValueError):
        glb_bytes([GlbPart("empty", np.zeros((0, 3)), np.zeros((0, 3), dtype=np.int64))])


def _terrain_col() -> Col:
    """One tile model, three triangles: grass and paved, one of them far to the east."""
    pos = [
        (0.0, 0.0, 0.0), (4.0, 0.0, 0.0), (0.0, 4.0, 0.0),  # grass, near the tile origin
        (50.0, 0.0, 0.0), (54.0, 0.0, 0.0), (50.0, 4.0, 0.0),  # paved, 50 m east
        (-3.0, -3.0, 1.0), (-1.0, -3.0, 1.0), (-3.0, -1.0, 1.0),  # grass, south-west
    ]  # fmt: skip
    mesh = TriMesh(positions=pos, triangles=[(0, 1, 2), (3, 4, 5), (6, 7, 8)])
    col = Col()
    col.models.append(build_col_model(mesh, model_name="sae_t0", materials=[GRASS, PAVED, GRASS]))
    return col


def test_read_col_meshes_round_trip() -> None:
    meshes = read_col_meshes(_terrain_col().to_bytes())
    assert [m.name for m in meshes] == ["sae_t0"]
    m = meshes[0]
    assert len(m.faces) == 3 and m.vertices.shape == (9, 3)
    assert sorted(m.materials.tolist()) == [PAVED, GRASS, GRASS]
    want = {
        tuple(sorted(map(tuple, (np.array(t, dtype=float)).tolist())))
        for t in (
            [(0, 0, 0), (4, 0, 0), (0, 4, 0)],
            [(50, 0, 0), (54, 0, 0), (50, 4, 0)],
            [(-3, -3, 1), (-1, -3, 1), (-3, -1, 1)],
        )
    }
    got = {tuple(sorted(map(tuple, m.vertices[f].tolist()))) for f in m.faces}
    assert got == want  # every corner within the 1/128 m grid of the file (these are exact)
    assert np.allclose(m.vertices * 128, np.round(m.vertices * 128))
    assert read_col_meshes(b"") == []


def _built_map(library: Library) -> str:
    entry = library.create_map(Recipe.from_dict({"name": "Ground town", "center": [41.0, -77.0]}))
    maps = out_dir(library.open_map(entry.map_id)) / MAP_DIR
    maps.mkdir(parents=True)
    (maps / "terrain.col").write_bytes(_terrain_col().to_bytes())
    write_ipl(
        [IplInst(1, "sae_t0", 0, 100.0, 200.0, 5.0, 0.0, 0.0, 0.0, 1.0)], maps / "terrain00.ipl"
    )
    return entry.map_id


def test_export_ground_model(ctx: EngineContext, library: Library, tmp_path: Path) -> None:
    map_id = _built_map(library)
    target = tmp_path / "sub" / "ground.glb"

    def run(
        west: float, south: float, east: float, north: float, file: Path = target
    ) -> dict[str, Any]:
        out: dict[str, Any] = REGISTRY.call(
            ctx,
            "export_ground_model",
            {
                "map_id": map_id,
                "west": west,
                "south": south,
                "east": east,
                "north": north,
                "file": str(file),
            },
        )
        return out

    # the box around the tile origin: the two grass triangles, not the paved one 50 m east
    out = run(90.0, 190.0, 120.0, 210.0)
    assert out["triangles"] == 2 and out["surfaces"] == {_surface_name(GRASS): 2}
    model = read_glb(target.read_bytes())
    assert [p.material.name for p in model.parts] == [_surface_name(GRASS)]
    pos = model.parts[0].positions[model.parts[0].triangles.reshape(-1)]
    assert len(pos) == 6
    assert pos[:, 0].min() >= 90.0 and pos[:, 0].max() <= 120.0
    # world position = tile position + the model's own vertex, z included
    assert {tuple(v) for v in np.round(pos, 3).tolist()} == {
        (100.0, 200.0, 5.0), (104.0, 200.0, 5.0), (100.0, 204.0, 5.0),
        (97.0, 197.0, 6.0), (99.0, 197.0, 6.0), (97.0, 199.0, 6.0),
    }  # fmt: skip
    # a wider box brings in the paved triangle as its own part, in surface id order
    run(90.0, 190.0, 180.0, 210.0)
    wide = read_glb(target.read_bytes())
    assert [p.material.name for p in wide.parts] == [_surface_name(PAVED), _surface_name(GRASS)]
    assert [len(p.triangles) for p in wide.parts] == [1, 2]
    # refusals
    with pytest.raises(EngineError):
        run(0.0, 0.0, 1001.0, 10.0)
    with pytest.raises(EngineError):
        run(10.0, 0.0, 0.0, 10.0)
    with pytest.raises(EngineError):
        run(90.0, 190.0, 120.0, 210.0, tmp_path / "ground.gltf")
    with pytest.raises(EngineError):
        run(1000.0, 1000.0, 1010.0, 1010.0)  # a box with no ground of this map


def test_export_ground_model_needs_a_build(
    ctx: EngineContext, library: Library, tmp_path: Path
) -> None:
    map_id = library.create_map(
        Recipe.from_dict({"name": "Unbuilt", "center": [41.0, -77.0]})
    ).map_id
    with pytest.raises(EngineError, match="no build"):
        REGISTRY.call(
            ctx,
            "export_ground_model",
            {
                "map_id": map_id,
                "west": 0.0,
                "south": 0.0,
                "east": 10.0,
                "north": 10.0,
                "file": str(tmp_path / "g.glb"),
            },
        )


# ---------------------------------------------------------------------------
# write_sites and check_building_model (decision 0017)


def _building(
    bid: str, half_x: float = 4.0, half_y: float = 3.0, at: tuple[float, float] = (100.0, 200.0)
) -> Building:
    cx, cy = at
    ring = np.array(
        [[cx - half_x, cy - half_y], [cx + half_x, cy - half_y],
         [cx + half_x, cy + half_y], [cx - half_x, cy + half_y]]
    )  # fmt: skip
    return Building(
        id=bid, kind="building", outer=ring, holes=(), type_class="unknown",
        building_tag="yes", area_m2=4.0 * half_x * half_y, centroid=(cx, cy),
    )  # fmt: skip


def _roads(*edges: tuple[list[tuple[float, float]], float, dict[str, bool]]) -> SimpleNamespace:
    return SimpleNamespace(
        edges=[
            SimpleNamespace(
                for_vehicles=flags.get("for_vehicles", True),
                bridge=flags.get("bridge", False),
                tunnel=flags.get("tunnel", False),
                width_m=width,
                points=pts,
            )
            for pts, width, flags in edges
        ]
    )


def test_write_sites_round_trip(tmp_path: Path) -> None:
    a = _building("gers:aaaa", 4.0, 3.0, (100.0, 200.0))
    b = _building("gers:bbbb", 2.5, 5.0, (150.25, 80.125))
    graph = _roads(
        ([(80.0, 190.0), (120.0, 190.0), (120.0, 230.0)], 6.0, {}),
        ([(0.0, 0.0), (10.0, 0.0)], 4.0, {"for_vehicles": False}),  # a path: no carriageway
        ([(0.0, 5.0), (10.0, 5.0)], 4.0, {"bridge": True}),  # not on the ground
    )
    path = tmp_path / customglue.SITES_FILE
    customglue.write_sites(path, [b, a], graph)  # given out of order
    assert path.read_bytes().count(b"\r") == 0
    doc = json.loads(path.read_text(encoding="utf-8"))
    assert list(doc["buildings"]) == ["gers:aaaa", "gers:bbbb"]
    for src in (a, b):
        got = doc["buildings"][src.id]
        assert np.allclose(got["ring"], src.outer, atol=0.001)
        assert np.allclose(got["c"], src.centroid, atol=0.001)
    assert np.allclose(
        doc["lanes"],
        [[80.0, 190.0, 120.0, 190.0, 3.0], [120.0, 190.0, 120.0, 230.0, 3.0]],
        atol=0.001,
    )
    customglue.write_sites(path, [a], None)  # no roads: no lanes
    assert json.loads(path.read_text(encoding="utf-8"))["lanes"] == []
    customglue.write_sites(path, [a], _roads())
    assert json.loads(path.read_text(encoding="utf-8"))["lanes"] == []


TILE = (100.0, 200.0, 10.0)


def _plane_col(slope: float) -> Col:
    """One tile model: a plane falling east by ``slope`` m per m, made of 10 m cells
    (two triangles each) from x -50..50, y -30..30 about the tile origin."""
    xs, ys = list(range(-50, 51, 10)), list(range(-30, 31, 10))
    pos = [(float(x), float(y), -slope * x) for y in ys for x in xs]
    n = len(xs)
    tris = []
    for j in range(len(ys) - 1):
        for i in range(n - 1):
            k = j * n + i
            tris += [(k, k + 1, k + n), (k + 1, k + n + 1, k + n)]
    col = Col()
    col.models.append(
        build_col_model(
            TriMesh(positions=pos, triangles=tris),
            model_name="sae_t0",
            materials=[GRASS] * len(tris),
        )
    )
    return col


def _plane_map(library: Library, name: str, slope: float) -> tuple[str, Any]:
    """A fake built map whose ground is the plane; height at x = 10 - slope * (x - 100)."""
    entry = library.create_map(Recipe.from_dict({"name": name, "center": [41.0, -77.0]}))
    entry = library.open_map(entry.map_id)
    maps = out_dir(entry) / MAP_DIR
    maps.mkdir(parents=True)
    (maps / "terrain.col").write_bytes(_plane_col(slope).to_bytes())
    write_ipl([IplInst(1, "sae_t0", 0, *TILE, 0.0, 0.0, 0.0, 1.0)], maps / "terrain00.ipl")
    return entry.map_id, entry


def _ground_at(x: Any, slope: float) -> Any:
    return TILE[2] - slope * (x - TILE[0])


def _box_file(
    tmp_path: Path,
    name: str = "box.glb",
    doors: list[dict[str, Any]] | None = None,
    dz: float = 0.0,
    w: float = 6.0,
) -> Path:
    f = tmp_path / name
    f.write_bytes(glb(box_parts(w=w), {"translation": [100.0, dz, -200.0]}, doors))
    return f


def _check(ctx: EngineContext, map_id: str, bid: str, file: Path) -> dict[str, Any]:
    out: dict[str, Any] = REGISTRY.call(
        ctx, "check_building_model", {"map_id": map_id, "building_id": bid, "file": str(file)}
    )
    return out


def _write_sites(entry: Any, buildings: list[Building], graph: Any = None) -> None:
    entry.build_dir.mkdir(parents=True, exist_ok=True)
    customglue.write_sites(entry.build_dir / customglue.SITES_FILE, buildings, graph)


def test_check_building_model_without_a_door_mark(
    ctx: EngineContext, library: Library, tmp_path: Path
) -> None:
    map_id, entry = _plane_map(library, "Plane a", 0.4)
    _write_sites(entry, [_building("gers:abc")])  # outline x 96..104, box x 97..103
    out = _check(ctx, map_id, "gers:abc", _box_file(tmp_path))
    assert out["fits"] is True and out["problem"] is None
    # the highest ground along the outline is its west edge (x 96)
    assert out["floor"] == pytest.approx(_ground_at(96.0, 0.4), abs=0.02)
    assert out["ground_high"] == pytest.approx(out["floor"], abs=0.001)
    assert out["ground_low"] == pytest.approx(_ground_at(104.0, 0.4), abs=0.02)
    assert "outline" in out["floor_from"]
    assert out["into_ground_m"] == pytest.approx(0.0, abs=0.001)
    # the east wall (x 103) stands over the ground that is lowest under the model
    drop = _ground_at(96.0, 0.4) - _ground_at(103.0, 0.4)
    assert out["walls_continued_m"] == pytest.approx(drop, abs=0.05)
    assert out["doors"] == [] and out["triangles"] == 10
    assert any("no door mark" in line for line in out["advice"])
    assert any("walls end" in line for line in out["advice"])


def test_check_building_model_door_on_the_low_wall(
    ctx: EngineContext, library: Library, tmp_path: Path
) -> None:
    map_id, entry = _plane_map(library, "Plane b", 0.4)
    _write_sites(entry, [_building("gers:abc")])
    f = _box_file(tmp_path, doors=[_door_node("Door.main", (103.0, 0.0, -200.0))])
    out = _check(ctx, map_id, "gers:abc", f)
    assert out["fits"] is True
    assert out["floor"] == pytest.approx(_ground_at(103.5, 0.4), abs=0.02)
    assert "door mark" in out["floor_from"]
    # the ground over the floor at the outline: its west edge against the floor
    assert out["into_ground_m"] == pytest.approx(
        _ground_at(96.0, 0.4) - _ground_at(103.5, 0.4), abs=0.03
    )
    assert out["walls_continued_m"] == pytest.approx(0.0, abs=0.001)  # all ground is above it
    assert len(out["doors"]) == 1 and out["doors"][0]["faces"] == [1.0, 0.0]
    assert out["doors"][0]["x"] == pytest.approx(103.0) and out["doors"][0]["y"] == pytest.approx(
        200.0
    )
    assert out["into_ground_m"] > customglue.LOOK_M
    assert any("ground floor is under the ground" in line for line in out["advice"])
    assert not any("no door mark" in line for line in out["advice"])


def test_check_building_model_door_on_the_high_wall(
    ctx: EngineContext, library: Library, tmp_path: Path
) -> None:
    map_id, entry = _plane_map(library, "Plane c", 0.4)
    _write_sites(entry, [_building("gers:abc")])
    f = _box_file(tmp_path, doors=[_door_node("Door.main", (97.0, 0.0, -200.0))])
    out = _check(ctx, map_id, "gers:abc", f)
    # the ground 0.5 m outside the west wall is 0.4 m under the highest point of the outline
    assert out["floor"] == pytest.approx(_ground_at(96.5, 0.4), abs=0.02)
    assert out["into_ground_m"] == pytest.approx(0.4 * 0.5, abs=0.03)
    assert out["into_ground_m"] < customglue.LOOK_M
    assert [d["faces"] for d in out["doors"]] == [[-1.0, 0.0]]
    assert not any("ground floor is under the ground" in line for line in out["advice"])


def test_check_building_model_fit_problems(
    ctx: EngineContext, library: Library, tmp_path: Path
) -> None:
    map_id, entry = _plane_map(library, "Plane d", 0.4)
    # an outline 1 m wide and 2 m deep: the box reaches 2.5 m out of it at the sides
    _write_sites(entry, [_building("gers:small", 0.5, 1.0)])
    out = _check(ctx, map_id, "gers:small", _box_file(tmp_path))
    assert out["fits"] is False and "outside the building's outline" in out["problem"]
    assert any("keep the generated building" in line for line in out["advice"])
    # a carriageway through the box
    _write_sites(entry, [_building("gers:abc")], _roads(([(80.0, 200.0), (120.0, 200.0)], 6.0, {})))
    out = _check(ctx, map_id, "gers:abc", _box_file(tmp_path))
    assert out["fits"] is False and "into a road" in out["problem"]
    # the same road a long way off: it fits
    _write_sites(entry, [_building("gers:abc")], _roads(([(80.0, 190.0), (120.0, 190.0)], 6.0, {})))
    assert _check(ctx, map_id, "gers:abc", _box_file(tmp_path))["fits"] is True


def test_check_building_model_lower_storeys_need_less_continuing(
    ctx: EngineContext, library: Library, tmp_path: Path
) -> None:
    map_id, entry = _plane_map(library, "Plane e", 0.8)
    _write_sites(entry, [_building("gers:abc")])
    plain = _check(ctx, map_id, "gers:abc", _box_file(tmp_path))
    lower = _check(ctx, map_id, "gers:abc", _box_file(tmp_path, "lower.glb", dz=-3.0))
    assert plain["floor"] == pytest.approx(lower["floor"], abs=0.001)
    assert plain["walls_continued_m"] == pytest.approx(0.8 * 7.0, abs=0.05)
    assert plain["walls_continued_m"] - lower["walls_continued_m"] == pytest.approx(3.0, abs=0.05)


def test_check_building_model_refusals(
    ctx: EngineContext, library: Library, tmp_path: Path
) -> None:
    good = _box_file(tmp_path)
    # a map that was never built
    bare = library.create_map(Recipe.from_dict({"name": "Bare", "center": [41.0, -77.0]})).map_id
    with pytest.raises(EngineError):
        _check(ctx, bare, "gers:abc", good)
    # a build without the side file: ask for a new build
    map_id, entry = _plane_map(library, "Plane f", 0.4)
    with pytest.raises(EngineError, match="model check data") as info:
        _check(ctx, map_id, "gers:abc", good)
    assert "again" in str(info.value.fix)
    # the side file but no ground
    other = library.create_map(Recipe.from_dict({"name": "No ground", "center": [41.0, -77.0]}))
    _write_sites(library.open_map(other.map_id), [_building("gers:abc")])
    with pytest.raises(EngineError, match="no build"):
        _check(ctx, other.map_id, "gers:abc", good)
    _write_sites(entry, [_building("gers:abc")])
    with pytest.raises(EngineError, match="no building"):
        _check(ctx, map_id, "gers:nope", good)
    with pytest.raises(EngineError, match="cannot read"):
        _check(ctx, map_id, "gers:abc", tmp_path / "missing.glb")
    junk = tmp_path / "junk.glb"
    junk.write_bytes(b"not a model at all, honestly")
    with pytest.raises(EngineError, match="glb"):
        _check(ctx, map_id, "gers:abc", junk)


@pytest.mark.parametrize("door", [None, (103.0, 0.0, -200.0)], ids=["no_mark", "low_wall_mark"])
def test_check_agrees_with_the_build(
    ctx: EngineContext, library: Library, tmp_path: Path, door: Any
) -> None:
    slope = 0.4
    map_id, entry = _plane_map(library, "Plane agree", slope)
    bld = _building("gers:abc")
    _write_sites(entry, [bld])
    f = _box_file(tmp_path, doors=[_door_node("Door.main", door)] if door else None)
    checked = _check(ctx, map_id, "gers:abc", f)
    # the build's height grid of the same plane: 1 m cells from (70, 170)
    cols = np.arange(60.0)
    heights = np.tile(_ground_at(70.0 + cols, slope), (60, 1))
    model = read_glb(f.read_bytes())
    placed, why = cm.place_model("gers:abc", model, (100.0, 200.0))
    assert placed is not None, why
    plan, floors, _note = customglue.ground(
        heights, cm.CustomPlan((placed,), ()), [bld], None, 1.0, (70.0, 170.0)
    )
    assert checked["fits"] is True and not plan.problems and len(plan.placed) == 1
    assert checked["floor"] == pytest.approx(floors["gers:abc"], abs=0.05)
    # a model that does not fit is refused by both
    small = _building("gers:abc", 0.5, 1.0)
    _write_sites(entry, [small])
    bad = _check(ctx, map_id, "gers:abc", f)
    plan2, floors2, _ = customglue.ground(
        heights, cm.CustomPlan((placed,), ()), [small], None, 1.0, (70.0, 170.0)
    )
    assert bad["fits"] is False and not plan2.placed and floors2 == {}


# ---------------------------------------------------------------------------
# write_report and list_building_models (decision 0017)


def _model_at(tmp_path: Path, name: str, x: float, y: float, door: bool = False) -> Path:
    f = tmp_path / name
    doors = [_door_node("Door.main", (x + 3.0, 0.0, -y))] if door else None
    f.write_bytes(glb(box_parts(), {"translation": [x, 0.0, -y]}, doors))
    return f


def test_write_report_round_trip(tmp_path: Path) -> None:
    heights = np.zeros((80, 60))  # flat ground, 1 m cells from (70, 170)
    good = _building("gers:bbbb", 4.0, 3.0, (100.0, 200.0))
    small = _building("gers:aaaa", 0.5, 1.0, (100.0, 215.0))  # the 6 m box does not fit
    placed = []
    for bld, door in ((good, True), (small, False)):
        f = _model_at(tmp_path, f"{bld.id[-4:]}.glb", bld.centroid[0], bld.centroid[1], door)
        p, why = cm.place_model(bld.id, read_glb(f.read_bytes()), bld.centroid)
        assert p is not None, why
        placed.append(p)
    plan, _floors, _note = customglue.ground(
        heights, cm.CustomPlan(tuple(placed), ()), [good, small], None, 1.0, (70.0, 170.0)
    )
    assert len(plan.placed) == 1 and len(plan.report) == 1 and len(plan.problems) == 1
    path = tmp_path / customglue.REPORT_FILE
    customglue.write_report(path, plan)
    assert path.read_bytes().count(b"\r") == 0
    rows = json.loads(path.read_text(encoding="utf-8"))
    assert [r["building"] for r in rows] == ["gers:aaaa", "gers:bbbb"]  # sorted by id
    bad, ok = rows
    assert bad["drawn"] is False and "outside the building's outline" in bad["problem"]
    assert set(bad) == {"building", "drawn", "problem"}
    assert ok["drawn"] is True and "problem" not in ok
    assert ok["floor_from"] == "the ground at the first door mark"
    assert ok["own_door_marks"] == 1 and ok["doors"] == 1
    assert ok["into_ground_m"] == pytest.approx(0.0, abs=0.01)
    assert ok["walls_continued_m"] == pytest.approx(0.0, abs=0.01)
    customglue.write_report(path, None)
    assert path.read_text(encoding="utf-8") == "[]"
    assert path.read_bytes().count(b"\r") == 0


def _set_model(ctx: EngineContext, map_id: str, bid: str, file: Path | None) -> None:
    args: dict[str, Any] = {"map_id": map_id, "building_id": bid}
    if file is not None:
        args["file"] = str(file)
    REGISTRY.call(ctx, "set_building_model", args)


def _list_models(ctx: EngineContext, map_id: str) -> dict[str, Any]:
    out: dict[str, Any] = REGISTRY.call(ctx, "list_building_models", {"map_id": map_id})
    return out


def test_list_building_models(ctx: EngineContext, library: Library, tmp_path: Path) -> None:
    map_id = library.create_map(
        Recipe.from_dict({"name": "Model list", "center": [41.0, -77.0]})
    ).map_id
    entry = library.open_map(map_id)
    one = _model_at(tmp_path, "one.glb", 100.0, 200.0)
    two = _model_at(tmp_path, "two.glb", 100.0, 215.0)
    three = _model_at(tmp_path, "three.glb", 100.0, 230.0)
    assert _list_models(ctx, map_id)["models"] == []
    _set_model(ctx, map_id, "gers:0123aaa1", one)
    _set_model(ctx, map_id, "gers:0123bbb2", two)
    out = _list_models(ctx, map_id)
    assert out["map_id"] == map_id and out["note"] != ""
    assert [(r["building"], r["state"]) for r in out["models"]] == [
        ("gers:0123aaa1", "not built yet"),
        ("gers:0123bbb2", "not built yet"),
    ]
    assert all(r["model"].startswith("assets/") for r in out["models"])
    # a build's report: aaaa drawn, bbbb kept
    stats = (
        ("building", "gers:0123aaa1"),
        ("doors", 1),
        ("floor_from", "x"),
        ("into_ground_m", 0.4),
    )
    entry.build_dir.mkdir(parents=True, exist_ok=True)
    customglue.write_report(
        entry.build_dir / customglue.REPORT_FILE,
        cm.CustomPlan(
            (), (("gers:0123bbb2", "the model reaches 2.0 m into a road"),), (), (), (stats,)
        ),
    )
    out = _list_models(ctx, map_id)
    assert out["note"] == ""
    a, b = out["models"]
    assert a["state"] == "drawn" and a["doors"] == 1 and a["into_ground_m"] == 0.4
    assert "drawn" not in a and a["building"] == "gers:0123aaa1"
    assert b["state"] == "generated building kept" and "into a road" in b["problem"]
    # a model set after the build is not built yet; one taken back is gone
    _set_model(ctx, map_id, "gers:0123ccc3", three)
    _set_model(ctx, map_id, "gers:0123bbb2", None)
    out = _list_models(ctx, map_id)
    assert [(r["building"], r["state"]) for r in out["models"]] == [
        ("gers:0123aaa1", "drawn"),
        ("gers:0123ccc3", "not built yet"),
    ]


def test_the_build_and_the_check_give_a_floor_in_the_same_heights(
    ctx: EngineContext, library: Library, tmp_path: Path
) -> None:
    """The build finds a model's floor on its ground in the map's heights; the check
    finds it on the built ground in the game's (the map's less the datum). The build's
    report and log give it as the check does, in the heights of the exported ground."""
    from test_custom_models import _plain_building, _slope_world, _sloped

    heights, origin = _sloped(0.4)  # the map's heights: 48 - 0.4 x
    datum = -2.0  # the built ground (the plane map): 50 - 0.4 x
    out, floors, note = customglue.ground(
        heights, cm.CustomPlan((_slope_world(),), ()), [_plain_building()], None, 1.0, origin
    )
    report = tmp_path / customglue.REPORT_FILE
    customglue.write_report(report, out, datum)
    (row,) = json.loads(report.read_text(encoding="utf-8"))
    assert row["floor"] == pytest.approx(floors["gers:abc"] - datum, abs=0.01)
    assert customglue.FLOOR_MAP not in row
    line = customglue.floor_note(out, datum)
    assert f"gers:abc {row['floor']:.2f} m" in line and "export_ground_model" in line

    map_id, entry = _plane_map(library, "Plane same", 0.4)
    _write_sites(entry, [_building("gers:abc")])
    checked = _check(ctx, map_id, "gers:abc", _box_file(tmp_path))
    assert checked["floor"] == pytest.approx(row["floor"], abs=0.02)
    assert "export_ground_model" in checked["heights"]
    del note


def test_export_ground_model_round_a_building(
    ctx: EngineContext, library: Library, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Naming a building exports its outline's box grown by the margin, wherever the
    building is (a model outside a hand-drawn box was made blind, docs/spikes/101)."""
    from saearth.cli.main import EXIT_OK, main

    map_id = _built_map(library)
    entry = library.open_map(map_id)
    _write_sites(entry, [_building("gers:abc")])  # outline x 96..104, y 197..203
    target = tmp_path / "round.glb"

    def call(**kw: Any) -> dict[str, Any]:
        out: dict[str, Any] = REGISTRY.call(
            ctx, "export_ground_model", {"map_id": map_id, "file": str(target), **kw}
        )
        return out

    out = call(building_id="gers:abc", margin_m=10.0)
    assert out["box"] == [86.0, 187.0, 114.0, 213.0]
    assert out["triangles"] == 2 and out["surfaces"] == {_surface_name(GRASS): 2}
    # The default margin reaches the paved triangle 50 m east of the tile.
    assert call(building_id="gers:abc")["triangles"] == 3
    with pytest.raises(EngineError, match="not both"):
        call(building_id="gers:abc", west=0.0, south=0.0, east=10.0, north=10.0)
    with pytest.raises(EngineError, match="building_id"):
        call(west=0.0, south=0.0, east=10.0)
    with pytest.raises(EngineError, match="no building"):
        call(building_id="gers:nope")
    with pytest.raises(EngineError, match="at most"):
        call(building_id="gers:abc", margin_m=600.0)
    # The command line: the file and --building, or the box and the file as before.
    root = str(library.root)
    args = ["--library", root, "edit", "ground-model", map_id]
    assert main([*args, str(target), "--building", "gers:abc", "--margin", "10"]) == EXIT_OK
    assert json.loads(capsys.readouterr().out)["box"] == [86.0, 187.0, 114.0, 213.0]
    assert main([*args, "90", "190", "120", "210", str(target)]) == EXIT_OK
    assert json.loads(capsys.readouterr().out)["triangles"] == 2
