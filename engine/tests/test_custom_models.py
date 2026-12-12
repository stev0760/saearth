"""The user's own building models (decision 0017): the glb reader, the placement, the
override-log key and the engine function. The test model is made here: a lopsided box
with two materials, so axes, winding, UVs and materials all show."""

from __future__ import annotations

import json
import struct
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from saearth.api import REGISTRY, EngineContext, EngineError
from saearth.catalog.gltfread import GltfError, read_glb
from saearth.edits import EditLog
from saearth.generate import buildings as gbuildings
from saearth.generate import custom_models as cm
from saearth.generate.building_edits import check_building_edit, model_overrides
from saearth.library import Library, Recipe
from saearth.writers.col import build_col_model
from saearth.writers.dff import write_dff


def glb(
    parts: list[dict[str, Any]],
    node: dict[str, Any] | None = None,
    empties: list[dict[str, Any]] | None = None,
) -> bytes:
    """A glb with one mesh node. parts: positions (glTF axes), uvs, indices, material.
    empties: extra nodes without a mesh (name, translation), at the top of the scene."""
    blob = b""
    views: list[dict[str, Any]] = []
    accessors: list[dict[str, Any]] = []
    materials: list[dict[str, Any]] = []
    prims = []

    def add(arr: np.ndarray, ctype: int, kind: str) -> int:
        nonlocal blob
        data = arr.tobytes()
        views.append({"buffer": 0, "byteOffset": len(blob), "byteLength": len(data)})
        blob += data + b"\0" * (-len(data) % 4)
        acc = {
            "bufferView": len(views) - 1,
            "componentType": ctype,
            "count": len(arr),
            "type": kind,
        }
        if kind == "VEC3":
            acc["min"] = arr.min(axis=0).tolist()
            acc["max"] = arr.max(axis=0).tolist()
        accessors.append(acc)
        return len(accessors) - 1

    for p in parts:
        attrs = {"POSITION": add(np.asarray(p["positions"], dtype="<f4"), 5126, "VEC3")}
        if "uvs" in p:
            attrs["TEXCOORD_0"] = add(np.asarray(p["uvs"], dtype="<f4"), 5126, "VEC2")
        materials.append(p["material"])
        prims.append(
            {
                "attributes": attrs,
                "indices": add(np.asarray(p["indices"], dtype="<u2"), 5123, "SCALAR"),
                "material": len(materials) - 1,
            }
        )
    doc = {
        "asset": {"version": "2.0"},
        "scene": 0,
        "scenes": [{"nodes": list(range(1 + len(empties or [])))}],
        "nodes": [{"mesh": 0, **(node or {})}, *(empties or [])],
        "meshes": [{"primitives": prims}],
        "materials": materials,
        "accessors": accessors,
        "bufferViews": views,
        "buffers": [{"byteLength": len(blob)}],
    }
    js = json.dumps(doc).encode()
    js += b" " * (-len(js) % 4)
    body = (
        struct.pack("<II", len(js), 0x4E4F534A)
        + js
        + struct.pack("<II", len(blob), 0x004E4942)
        + blob
    )
    return struct.pack("<III", 0x46546C67, 2, 12 + len(body)) + body


def box_parts(w: float = 6.0, d: float = 4.0, h: float = 9.0) -> list[dict[str, Any]]:
    """A box in game metres (x east, y north, z up), written in glTF axes (x, z, -y):
    four walls in one material, the roof in another."""

    def g(x: float, y: float, z: float) -> list[float]:
        return [x, z, -y]

    c = [(-w / 2, -d / 2), (w / 2, -d / 2), (w / 2, d / 2), (-w / 2, d / 2)]
    wall_p: list[list[float]] = []
    wall_uv: list[list[float]] = []
    wall_i: list[int] = []
    for i in range(4):
        (ax, ay), (bx, by) = c[i], c[(i + 1) % 4]
        k = len(wall_p)
        wall_p += [g(ax, ay, 0), g(bx, by, 0), g(bx, by, h), g(ax, ay, h)]
        wall_uv += [[0, 1], [1, 1], [1, 0], [0, 0]]  # top-left origin: the bottom is v = 1
        wall_i += [k, k + 1, k + 2, k, k + 2, k + 3]
    roof_p = [g(x, y, h) for x, y in c]
    return [
        {
            "positions": wall_p,
            "uvs": wall_uv,
            "indices": wall_i,
            "material": {
                "name": "sw_brick05b",
                "extras": {"stock_texture": "sw_brick05b", "txd": "cunte_cop"},
            },
        },
        {
            "positions": roof_p,
            "indices": [0, 1, 2, 0, 2, 3],
            "material": {
                "name": "red_roof",
                "extras": {"stock_texture": "sw_corrugtile", "color": [255, 80, 66]},
            },
        },
    ]


def test_reader_converts_axes_and_keeps_winding() -> None:
    m = read_glb(glb(box_parts(), {"translation": [100.0, 0.0, -200.0]}))
    lo, hi = m.bounds()
    # translation (100, 0, -200) in glTF is (100, 200, 0) in the game
    assert np.allclose(lo, [97.0, 198.0, 0.0]) and np.allclose(hi, [103.0, 202.0, 9.0])
    walls, roof = m.parts
    # the roof faces up and every wall faces out of the box
    p, t = roof.positions, roof.triangles[0]
    n = np.cross(p[t[1]] - p[t[0]], p[t[2]] - p[t[0]])
    assert n[2] > 0
    centre = np.array([100.0, 200.0, 4.5])
    for t in walls.triangles:
        q = walls.positions[t]
        n = np.cross(q[1] - q[0], q[2] - q[0])
        assert n @ (q.mean(axis=0) - centre) > 0
    # UVs as written (top-left origin both sides); the bottom of a wall is v = 1
    bottom = walls.positions[:, 2] < 1e-6
    assert walls.uvs is not None
    assert np.all(walls.uvs[bottom, 1] == 1.0) and np.all(walls.uvs[~bottom, 1] == 0.0)


def test_reader_materials() -> None:
    m = read_glb(glb(box_parts()))
    walls, roof = m.parts
    assert (walls.material.texture, walls.material.txd) == ("sw_brick05b", "cunte_cop")
    assert roof.material.texture == "sw_corrugtile"
    assert roof.material.color == (255, 80, 66, 255)
    plain = box_parts()
    plain[0]["material"] = {
        "name": "white",
        "extras": {"stock_texture": ""},
        "pbrMetallicRoughness": {"baseColorFactor": [1, 1, 1, 1]},
    }
    assert read_glb(glb(plain)).parts[0].material.texture is None
    named = box_parts()
    named[0]["material"] = {"name": "ws_officewins_1"}
    assert read_glb(glb(named)).parts[0].material.texture == "ws_officewins_1"


def test_reader_rotation_and_refusals() -> None:
    # a quarter turn about glTF's up axis (Y): game x -> game -y ... the box turns in plan
    q = [0.0, 0.7071068, 0.0, 0.7071068]
    m = read_glb(glb(box_parts(w=10.0, d=2.0), {"rotation": q}))
    lo, hi = m.bounds()
    assert np.allclose(hi - lo, [2.0, 10.0, 9.0], atol=1e-4)
    with pytest.raises(GltfError, match="not a glb"):
        read_glb(b'{"asset": {}}' + b" " * 20)
    data = bytearray(glb(box_parts()))
    with pytest.raises(GltfError):
        read_glb(bytes(data[:40]))


def test_place_model(tmp_path: Path) -> None:
    m = read_glb(glb(box_parts(), {"translation": [100.0, 0.0, -200.0]}))
    pm, why = cm.place_model("gers:abc", m, (101.0, 199.0))
    assert why is None and pm is not None
    assert pm.origin_xy == (100.0, 200.0)
    assert pm.top_m == 9.0
    assert pm.name.startswith("saecm_") and len(pm.name) <= 23
    pos = np.asarray(pm.mesh.positions)
    assert np.allclose(pos.min(axis=0), [-3, -2, 0]) and np.allclose(pos.max(axis=0), [3, 2, 9])
    assert dict(pm.textures) == {"sw_brick05b": "cunte_cop", "sw_corrugtile": None}
    cols = np.asarray(pm.mesh.colors)
    roof = [
        i
        for i, f in enumerate(pm.mesh.face_materials or ())
        if pm.mesh.material_list()[f].texture == "sw_corrugtile"
    ]
    # the roof faces the sun more than the north wall: brighter
    assert cols[roof[0] * 3, 0] > cols.min(axis=0)[0]
    assert pm.night.shape == cols.shape and (pm.night[:, :3] <= cols[:, :3]).all()
    write_dff(
        pm.mesh,
        tmp_path / "m.dff",
        model_name=pm.name,
        ambient=0.0,
        diffuse=0.0,
        night_colors=pm.night,
    )
    assert (tmp_path / "m.dff").stat().st_size > 0
    assert build_col_model(pm.mesh, model_name=pm.name) is not None
    far, why = cm.place_model("gers:abc", m, (0.0, 0.0))
    assert far is None and "m from the building" in str(why)


def test_shading_matches_generated_buildings() -> None:
    assert cm.SUN == gbuildings.SUN
    assert (cm.SHADE_BASE, cm.SHADE_GAIN) == (gbuildings.SHADE_BASE, gbuildings.SHADE_GAIN)


def test_model_edit_key() -> None:
    name = cm.asset_name(b"abc")
    assert cm.ASSET_RE.match(name)
    assert check_building_edit({"model": name}) == []
    assert check_building_edit({"model": "../x.glb"})
    assert check_building_edit({"model": None}) == []

    class E:
        def __init__(self, op: str, feature: str, props: dict[str, Any] | None) -> None:
            self.layer, self.op, self.feature, self.props = "buildings", op, feature, props or {}

    edits = [
        E("set", "gers:a", {"model": name}),
        E("set", "gers:b", {"model": name}),
        E("set", "gers:b", {"model": None}),
        E("set", "gers:c", {"model": name}),
        E("delete", "gers:c", None),
    ]
    assert model_overrides(edits) == {"gers:a": name}  # type: ignore[arg-type]


def test_set_building_model(ctx: EngineContext, library: Library, tmp_path: Path) -> None:
    map_id = library.create_map(
        Recipe.from_dict({"name": "Model town", "center": [41.0, -77.0]})
    ).map_id
    f = tmp_path / "box.glb"
    f.write_bytes(glb(box_parts()))
    out = REGISTRY.call(
        ctx,
        "set_building_model",
        {"map_id": map_id, "building_id": "gers:0123abcd", "file": str(f)},
    )
    name = cm.asset_name(f.read_bytes())
    assert out["edit"]["props"] == {"model": name, "height_m": 9.0}
    assert out["model"]["triangles"] == 10
    entry = library.open_map(map_id)
    assert (entry.path / name).read_bytes() == f.read_bytes()
    back = REGISTRY.call(
        ctx, "set_building_model", {"map_id": map_id, "building_id": "gers:0123abcd"}
    )
    assert back["edit"]["props"] == {"model": None, "height_m": None}
    assert model_overrides(EditLog(entry.edits_path).effective()) == {}
    bad = tmp_path / "bad.glb"
    bad.write_bytes(b"not a model at all, honestly")
    with pytest.raises(EngineError, match="glb"):
        REGISTRY.call(
            ctx,
            "set_building_model",
            {"map_id": map_id, "building_id": "gers:0123abcd", "file": str(bad)},
        )


def test_double_sided_faces_are_drawn_both_ways() -> None:
    one = read_glb(glb(box_parts()))
    parts = box_parts()
    parts[0]["material"] = {**parts[0]["material"], "doubleSided": True}
    two = read_glb(glb(parts))
    assert two.parts[0].material.double_sided and not two.parts[1].material.double_sided
    a, _ = cm.place_model("gers:x", one, (0.0, 0.0))
    b, _ = cm.place_model("gers:x", two, (0.0, 0.0))
    assert a is not None and b is not None
    assert len(b.mesh.triangles) == len(a.mesh.triangles) + 8  # the eight wall triangles again


def test_plan_keeps_generated_look_for_missing_or_broken_files(tmp_path: Path) -> None:
    from saearth.build.glue import customglue
    from saearth.model.buildings import Building

    def b(bid: str) -> Building:
        ring = np.array([[0.0, 0.0], [10.0, 0.0], [10.0, 10.0], [0.0, 10.0]])
        return Building(
            id=bid,
            kind="building",
            outer=ring,
            holes=(),
            type_class="unknown",
            building_tag="yes",
            area_m2=100.0,
            centroid=(5.0, 5.0),
        )

    (tmp_path / "assets").mkdir()
    broken = cm.asset_name(b"garbage")
    (tmp_path / broken).write_bytes(b"garbage bytes, not a model")
    missing = cm.asset_name(b"never written")
    plan = customglue.plan(
        tmp_path,
        {"gers:aaaaaaaa": missing, "gers:bbbbbbbb": broken, "gers:cccccccc": missing},
        [b("gers:aaaaaaaa"), b("gers:bbbbbbbb")],
    )
    assert plan.placed == ()
    why = dict(plan.problems)
    assert "missing" in why["gers:aaaaaaaa"]
    assert "cannot be read" in why["gers:bbbbbbbb"]
    assert "no building" in why["gers:cccccccc"]


def _extremes(
    heights: np.ndarray, building: Any, origin: tuple[float, float]
) -> tuple[float, float]:
    """(lowest, highest) terrain under a building's outline, as the glue reads it."""
    from saearth.build.glue.facades import _grid_spec
    from saearth.generate._buildgeom import ground_extremes

    spec = _grid_spec(heights, 1.0, origin)  # type: ignore[no-untyped-call]
    return ground_extremes((np.asarray(building.outer, dtype=np.float64),), heights, spec)


def _plain_building(half_x: float = 4.0) -> Any:
    from saearth.model.buildings import Building

    ring = np.array(
        [[100 - half_x, 197.0], [100 + half_x, 197.0], [100 + half_x, 203.0], [100 - half_x, 203.0]]
    )
    return Building(
        id="gers:abc", kind="building", outer=ring, holes=(), type_class="unknown",
        building_tag="yes", area_m2=100.0, centroid=(100.0, 200.0),
    )  # fmt: skip


def _placed_box(dz: float = 0.0) -> cm.PlacedModel:
    """The test box (x 97..103, y 198..202, z dz..dz+9) as placed."""
    m = read_glb(glb(box_parts(), {"translation": [100.0, dz, -200.0]}))
    pm, why = cm.place_model("gers:abc", m, (100.0, 200.0))
    assert pm is not None, why
    return pm


def _split_box_parts(
    low: float, mid: float, h: float, w: float = 6.0, d: float = 4.0
) -> list[dict[str, Any]]:
    """A box whose walls are two stacked quads each (split at ``mid``), from ``low`` to
    ``h`` in game metres, no roof and no floor."""

    def g(x: float, y: float, z: float) -> list[float]:
        return [x, z, -y]

    c = [(-w / 2, -d / 2), (w / 2, -d / 2), (w / 2, d / 2), (-w / 2, d / 2)]
    pts: list[list[float]] = []
    uvs: list[list[float]] = []
    idx: list[int] = []
    for i in range(4):
        (ax, ay), (bx, by) = c[i], c[(i + 1) % 4]
        for z0, z1 in ((low, mid), (mid, h)):
            k = len(pts)
            pts += [g(ax, ay, z0), g(bx, by, z0), g(bx, by, z1), g(ax, ay, z1)]
            uvs += [[0, 1], [1, 1], [1, 0], [0, 0]]
            idx += [k, k + 1, k + 2, k, k + 2, k + 3]
    return [
        {
            "positions": pts,
            "uvs": uvs,
            "indices": idx,
            "material": {"name": "wall", "extras": {"stock_texture": "sw_brick05b"}},
        }
    ]


def _placed(parts: list[dict[str, Any]]) -> cm.PlacedModel:
    """Parts made around the origin, placed as the building at (100, 200)."""
    m = read_glb(glb(parts, {"translation": [100.0, 0.0, -200.0]}))
    pm, why = cm.place_model("gers:abc", m, (100.0, 200.0))
    assert pm is not None, why
    return pm


def test_walkout_continues_every_wall_in_its_own_look() -> None:
    pm = _placed_box()
    depth = 4.0
    seen: list[float] = []

    def depth_at(a: Any, b: Any, z: float) -> float:
        assert a.shape == b.shape == (2,)
        seen.append(z)
        return depth

    out, deepest = cm.walkout(pm, depth_at)
    assert deepest == pytest.approx(depth)
    assert len(seen) == 4 and seen == pytest.approx([0.0] * 4)
    n_old = len(pm.mesh.positions)
    pos = np.asarray(out.mesh.positions)
    uv = np.asarray(out.mesh.uvs)
    col = np.asarray(out.mesh.colors)
    tris = np.asarray(out.mesh.triangles)
    fm = list(out.mesh.face_materials or ())
    src_fm = list(pm.mesh.face_materials or ())
    src = np.asarray(pm.mesh.positions)
    src_uv = np.asarray(pm.mesh.uvs)
    src_tris = np.asarray(pm.mesh.triangles)
    # the old mesh is kept as it was
    assert np.array_equal(pos[:n_old], src) and np.array_equal(tris[: len(src_tris)], src_tris)
    # one quad (two triangles, four vertices) per wall; nothing for the roof
    assert len(pos) - n_old == 16 and len(tris) - len(src_tris) == 8
    assert len(col) == len(pos) == len(uv) and len(out.night) == len(pos)
    assert pos[n_old:, 2].min() == pytest.approx(-depth)
    assert pos[n_old:, 2].max() == pytest.approx(0.0)  # never up on the roof
    # the source triangles with two corners on the floor, in the order walkout reads them
    floor_tris = [f for f, t in enumerate(src_tris) if (np.abs(src[t, 2]) < 1e-6).sum() == 2]
    assert len(floor_tris) == 4
    for q, f in enumerate(floor_tris):
        t = src_tris[f]
        on = np.abs(src[t, 2]) < 1e-6
        k = int(np.flatnonzero(~on)[0])
        ia, ic = int(t[(k + 1) % 3]), int(t[k])
        base = n_old + 4 * q
        # the same material as the wall it continues, for both new triangles
        assert fm[len(src_tris) + 2 * q] == fm[len(src_tris) + 2 * q + 1] == src_fm[f]
        # colours and night colours as the source vertex
        for j in range(4):
            assert np.array_equal(col[base + j], np.asarray(pm.mesh.colors)[ia])
            assert np.array_equal(out.night[base + j], pm.night[ia])
        # the texture scale goes on: dv/dz of the new quad is the wall face's
        face_dv = (src_uv[ic, 1] - src_uv[ia, 1]) / src[ic, 2]
        quad_dv = (uv[base + 3, 1] - uv[base, 1]) / depth  # top (floor) minus bottom
        assert quad_dv == pytest.approx(face_dv, abs=1e-4)
        # and goes the same way along the wall
        assert uv[base + 2, 0] - uv[base + 3, 0] == pytest.approx(
            src_uv[int(t[(k + 2) % 3]), 0] - src_uv[ia, 0], abs=1e-4
        )


def test_walkout_nothing_to_do_and_the_depth_cap() -> None:
    pm = _placed_box()
    same, deepest = cm.walkout(pm, lambda a, b, z: 0.0)
    assert deepest == 0.0 and same.mesh.positions == pm.mesh.positions
    assert same.mesh.triangles == pm.mesh.triangles
    deep, deepest = cm.walkout(pm, lambda a, b, z: 50.0)
    assert deepest == pytest.approx(cm.WALKOUT_MAX_M)
    assert np.asarray(deep.mesh.positions)[:, 2].min() == pytest.approx(-cm.WALKOUT_MAX_M)


def test_walkout_continues_from_the_bottom_of_lower_storeys() -> None:
    pm = _placed_box(dz=-3.0)  # z -3 .. 6, the walls not split at z = 0
    seen: list[float] = []

    def depth_at(a: Any, b: Any, z: float) -> float:
        seen.append(z)
        return 2.0

    out, deepest = cm.walkout(pm, depth_at)
    assert deepest == pytest.approx(2.0)
    assert len(seen) == 4 and seen == pytest.approx([-3.0] * 4)
    added = np.asarray(out.mesh.positions)[len(pm.mesh.positions) :]
    assert added[:, 2].max() == pytest.approx(-3.0) and added[:, 2].min() == pytest.approx(-5.0)


def test_walkout_does_not_continue_an_edge_shared_with_a_wall_below() -> None:
    # two-storey walls: stacked quads from z = -6 to -3 and from -3 to 6
    pm = _placed(_split_box_parts(-6.0, -3.0, 6.0))
    seen: list[float] = []

    def depth_at(a: Any, b: Any, z: float) -> float:
        seen.append(z)
        return 1.0

    out, _ = cm.walkout(pm, depth_at)
    assert len(seen) == 4 and seen == pytest.approx([-6.0] * 4)
    added = np.asarray(out.mesh.positions)[len(pm.mesh.positions) :]
    assert len(added) == 16
    assert added[:, 2].max() == pytest.approx(-6.0) and added[:, 2].min() == pytest.approx(-7.0)
    # the same stack split above the floor: nothing at z = 3, only the bottom edges
    seen.clear()
    cm.walkout(_placed(_split_box_parts(0.0, 3.0, 9.0)), depth_at)
    assert len(seen) == 4 and seen == pytest.approx([0.0] * 4)


def _sloped(fall_per_m: float, top: float = 20.0) -> tuple[np.ndarray, tuple[float, float]]:
    """A plane falling to the east: heights[row (y), col (x)], origin (70, 170), 1 m grid;
    the height at x is ``top - fall_per_m * (x - 70)``."""
    cols = np.arange(60.0)
    return np.tile(top - fall_per_m * cols, (60, 1)), (70.0, 170.0)


def test_ground_without_a_door_mark_floors_on_the_highest_outline_ground() -> None:
    from saearth.build.glue import customglue

    heights, origin = _sloped(0.4)  # height 20 - 0.4 * (x - 70)
    before = heights.copy()
    pm = _slope_world()  # the box, x 97..103, y 198..202, as placed at (100, 200)
    bld = _plain_building(half_x=2.5)  # the outline x 97.5..102.5: highest at its west edge
    plan = cm.CustomPlan((pm,), ())
    out, floors, note = customglue.ground(heights, plan, [bld], None, 1.0, origin)
    assert np.array_equal(heights, before), "a model must never change the ground"
    assert [p.building_id for p in out.placed] == ["gers:abc"] and not out.problems
    floor = 20.0 - 0.4 * (97.5 - 70.0)
    assert floors["gers:abc"] == pytest.approx(floor, abs=1e-3)
    assert out.skirt_tops == (("gers:abc", pytest.approx(floor - cm.WALKOUT_MAX_M, abs=1e-3)),)
    assert out.doors == () and "no ground moved" in note
    added = np.asarray(out.placed[0].mesh.positions)[len(pm.mesh.positions) :]
    assert len(added) % 4 == 0 and len(added) > 0
    # the downhill (east) wall is continued down to 0.5 m under the ground at its low end
    east = floor - (20.0 - 0.4 * (103.0 - 70.0)) + customglue.BURY_M
    assert added[:, 2].min() == pytest.approx(-east, abs=1e-3)
    assert (np.abs(added[:, 0] - 3.0) < 1e-6).any()
    # the uphill (west) wall is above the floor: no quad runs along it alone
    for i in range(0, len(added), 4):
        assert not (np.abs(added[i : i + 4, 0] + 3.0) < 1e-6).all(), "uphill wall continued"
    # a door from the street side gives a DoorSpot but does not move the floor
    out2, floors2, _ = customglue.ground(
        heights, plan, [bld], None, 1.0, origin, fronts={"gers:abc": (1.0, 0.0)}
    )
    assert floors2 == floors
    (d,) = out2.doors
    assert (d.x, d.y) == pytest.approx((103.0, 200.0)) and (d.nx, d.ny) == pytest.approx((1.0, 0.0))
    assert d.floor == d.step_top == floors["gers:abc"] and d.step == "none"
    # a front for another building changes nothing
    out3, floors3, _ = customglue.ground(
        heights, plan, [bld], None, 1.0, origin, fronts={"gers:other": (1.0, 0.0)}
    )
    assert out3.doors == () and floors3 == floors
    assert np.array_equal(heights, before)


def test_ground_floor_follows_the_first_own_door_mark() -> None:
    from saearth.build.glue import customglue

    heights, origin = _sloped(0.4)
    before = heights.copy()
    bld = _plain_building(half_x=4.0)  # the outline x 96..104
    lo, hi = _extremes(heights, bld, origin)
    # a mark on the low (east) wall at game (103, 200): the ground 0.5 m outside it
    low = _slope_world([_door_node("Door.main", (103.0, 0.0, -200.0))])
    assert low.doors == ((3.0, 0.0),)
    out, floors, _ = customglue.ground(heights, cm.CustomPlan((low,), ()), [bld], None, 1.0, origin)
    g_low = 20.0 - 0.4 * (103.5 - 70.0)
    assert lo < g_low < hi
    assert floors["gers:abc"] == pytest.approx(g_low, abs=1e-3)
    (d,) = out.doors
    assert (d.x, d.y) == pytest.approx((103.0, 200.0)) and (d.nx, d.ny) == pytest.approx((1.0, 0.0))
    assert d.floor == d.step_top == floors["gers:abc"] and d.step == "none"
    # a mark on the uphill (west) wall: the floor is higher
    up = _slope_world([_door_node("Door.main", (97.0, 0.0, -200.0))])
    out2, floors2, _ = customglue.ground(
        heights, cm.CustomPlan((up,), ()), [bld], None, 1.0, origin
    )
    g_up = 20.0 - 0.4 * (96.5 - 70.0)
    assert floors2["gers:abc"] == pytest.approx(g_up, abs=1e-3)
    assert floors2["gers:abc"] > floors["gers:abc"] + 2.0
    (d2,) = out2.doors
    assert (d2.nx, d2.ny) == pytest.approx((-1.0, 0.0))
    assert d2.floor == d2.step_top == floors2["gers:abc"]
    # the first mark counts; later ones only give doors
    both = _slope_world(
        [_door_node("Door.a", (103.0, 0.0, -200.0)), _door_node("Door.b", (97.0, 0.0, -200.0))]
    )
    _, floors3, _ = customglue.ground(heights, cm.CustomPlan((both,), ()), [bld], None, 1.0, origin)
    assert floors3["gers:abc"] == pytest.approx(g_low, abs=1e-3)
    # a mark's ground outside the range under the outline is held to it: lowest here
    narrow = _plain_building(half_x=2.5)  # x 97.5..102.5: lowest ground 7.0 > 6.6 at the mark
    lo2, hi2 = _extremes(heights, narrow, origin)
    _, floors4, _ = customglue.ground(
        heights, cm.CustomPlan((low,), ()), [narrow], None, 1.0, origin
    )
    assert floors4["gers:abc"] == pytest.approx(lo2, abs=1e-3) and lo2 > g_low
    assert hi2 > lo2
    assert np.array_equal(heights, before)


def test_ground_own_door_mark_beats_the_street_side() -> None:
    from saearth.build.glue import customglue

    heights, origin = _sloped(0.4)
    before = heights.copy()
    # the mark is on the north wall (game (100, 202)); the street is to the east
    pm = _slope_world([_door_node("Door.main", (100.0, 0.0, -202.0))])
    assert pm.doors == ((0.0, 2.0),)
    out, floors, _ = customglue.ground(
        heights, cm.CustomPlan((pm,), ()), [_plain_building()], None, 1.0, origin,
        fronts={"gers:abc": (1.0, 0.0)},
    )  # fmt: skip
    assert len(out.doors) == 1
    d = out.doors[0]
    assert (d.x, d.y) == pytest.approx((100.0, 202.0))
    assert (d.nx, d.ny) == pytest.approx((0.0, 1.0))
    assert d.floor == floors["gers:abc"] == d.step_top and d.step == "none"
    assert floors["gers:abc"] == pytest.approx(20.0 - 0.4 * (100.0 - 70.0), abs=1e-3)
    assert np.array_equal(heights, before)


def test_ground_with_lower_storeys_continues_from_their_bottom() -> None:
    from saearth.build.glue import customglue

    # a steep slope: height 40 - 0.8 * (x - 70); the outline's west edge (x 96) is highest
    heights, origin = _sloped(0.8, top=40.0)
    before = heights.copy()
    pm = _placed_box(dz=-3.0)
    assert pm.bottom_m == pytest.approx(-3.0)
    bld = _plain_building(half_x=4.0)
    plan = cm.CustomPlan((pm,), ())
    out, floors, _ = customglue.ground(heights, plan, [bld], None, 1.0, origin)
    floor = 40.0 - 0.8 * 26.0
    assert floors["gers:abc"] == pytest.approx(floor, abs=1e-3)
    assert out.skirt_tops == (
        ("gers:abc", pytest.approx(floor - 3.0 - cm.WALKOUT_MAX_M, abs=1e-3)),
    )
    added = np.asarray(out.placed[0].mesh.positions)[len(pm.mesh.positions) :]
    # the ground under the east wall (13.6) is below floor - 3 (16.2): continued from -3
    need = (floor - 3.0) - (40.0 - 0.8 * 33.0) + customglue.BURY_M
    assert len(added) > 0 and added[:, 2].max() == pytest.approx(-3.0)
    assert added[:, 2].min() == pytest.approx(-3.0 - need, abs=1e-3)
    # the ground under the west wall (18.4) is above floor - 3: nothing along it
    for i in range(0, len(added), 4):
        assert not (np.abs(added[i : i + 4, 0] + 3.0) < 1e-6).all()
    # a gentle slope: the ground stays above floor - 3 everywhere, nothing is added
    gentle, origin2 = _sloped(0.4)
    out2, floors2, _ = customglue.ground(gentle, plan, [bld], None, 1.0, origin2)
    assert floors2["gers:abc"] == pytest.approx(20.0 - 0.4 * 26.0, abs=1e-3)
    assert out2.placed[0].mesh.positions == pm.mesh.positions
    assert out2.placed[0].mesh.triangles == pm.mesh.triangles
    assert out2.skirt_tops == (
        ("gers:abc", pytest.approx(floors2["gers:abc"] - 3.0 - cm.WALKOUT_MAX_M, abs=1e-3)),
    )
    assert np.array_equal(heights, before)


def test_ground_lower_storeys_get_doors_where_the_floor_cuts_the_wall() -> None:
    from saearth.build.glue import customglue

    heights, origin = _sloped(0.4)
    pm = _placed_box(dz=-3.0)
    bld = _plain_building()
    out, floors, _ = customglue.ground(
        heights, cm.CustomPlan((pm,), ()), [bld], None, 1.0, origin,
        fronts={"gers:abc": (1.0, 0.0)},
    )  # fmt: skip
    assert floors["gers:abc"] == pytest.approx(20.0 - 0.4 * 26.0, abs=1e-3)
    (door,) = out.doors
    assert (door.nx, door.ny) == pytest.approx((1.0, 0.0))
    assert door.floor == pytest.approx(floors["gers:abc"])


def test_ground_note_names_models_not_made_for_the_ground() -> None:
    from saearth.build.glue import customglue

    plan = cm.CustomPlan((_slope_world([_door_node("Door.main", (103.0, 0.0, -200.0))]),), ())
    # standing 3 m into the ground at the outline (door on the low wall, a slope)
    heights, origin = _sloped(0.4)
    _, _, note = customglue.ground(heights, plan, [_plain_building()], None, 1.0, origin)
    assert "not made for this ground" in note and "gers:abc" in note
    # walls continued by more than 1.5 m (no door mark: floor on the highest ground)
    steep, origin2 = _sloped(0.8, top=40.0)
    plain = cm.CustomPlan((_slope_world(),), ())
    _, _, note2 = customglue.ground(steep, plain, [_plain_building()], None, 1.0, origin2)
    assert "not made for this ground" in note2 and "gers:abc" in note2
    # flat ground: nothing to say, nothing added
    flat = np.full((60, 60), 5.0)
    for p in (plan, plain):
        out, floors, note3 = customglue.ground(flat, p, [_plain_building()], None, 1.0, origin)
        assert "not made for this ground" not in note3
        assert floors["gers:abc"] == pytest.approx(5.0)
        assert out.placed[0].mesh.positions == p.placed[0].mesh.positions
    # a gentle fall within 1.5 m: not named
    gentle, origin3 = _sloped(0.05)
    _, _, note4 = customglue.ground(gentle, plain, [_plain_building()], None, 1.0, origin3)
    assert "not made for this ground" not in note4


def test_ground_on_level_ground_adds_nothing() -> None:
    from saearth.build.glue import customglue

    heights, origin = np.full((60, 60), 5.0), (70.0, 170.0)
    pm = _placed_box()
    out, floors, _ = customglue.ground(
        heights, cm.CustomPlan((pm,), ()), [_plain_building()], None, 1.0, origin
    )
    assert floors["gers:abc"] == pytest.approx(5.0)
    assert out.placed[0].mesh.positions == pm.mesh.positions
    assert out.placed[0].mesh.triangles == pm.mesh.triangles


def test_ground_never_moves_terrain_and_drops_models_that_do_not_fit() -> None:
    from types import SimpleNamespace

    from saearth.build.glue import customglue
    from saearth.model.buildings import Building

    m = read_glb(glb(box_parts(), {"translation": [100.0, 0.0, -200.0]}))
    pm, why = cm.place_model("gers:abc", m, (100.0, 200.0))
    assert pm is not None, why
    # the box spans x 97..103, y 198..202
    heights = np.add.outer(np.arange(60.0) * 0.1, np.zeros(60))  # rises 0.1 m per row
    before = heights.copy()
    origin = (70.0, 170.0)

    def b(half_x: float) -> Building:
        ring = np.array(
            [
                [100 - half_x, 197.0],
                [100 + half_x, 197.0],
                [100 + half_x, 203.0],
                [100 - half_x, 203.0],
            ]
        )
        return Building(
            id="gers:abc", kind="building", outer=ring, holes=(), type_class="unknown",
            building_tag="yes", area_m2=100.0, centroid=(100.0, 200.0),
        )  # fmt: skip

    def road(y: float, width: float) -> SimpleNamespace:
        e = SimpleNamespace(
            for_vehicles=True, bridge=False, tunnel=False, width_m=width,
            points=[(80.0, y), (120.0, y)],
        )  # fmt: skip
        return SimpleNamespace(edges=[e])

    plan = cm.CustomPlan((pm,), ())
    ok, floors, note = customglue.ground(heights, plan, [b(4.0)], None, 1.0, origin)
    assert [p.building_id for p in ok.placed] == ["gers:abc"] and not ok.problems
    assert np.array_equal(heights, before), "a model must never change the ground"
    # the floor is the highest ground along the outline's edge (y = 203: 0.1 m per row)
    assert floors["gers:abc"] == pytest.approx(3.3, abs=0.02)
    assert "no ground moved" in note
    # outline smaller than the model: the generated building stays
    out, floors, _ = customglue.ground(heights, plan, [b(1.0)], None, 1.0, origin)
    assert not out.placed and floors == {} and "outside" in out.problems[0][1]
    # a road through the model: the generated building stays
    out, _, _ = customglue.ground(heights, plan, [b(4.0)], road(200.0, 6.0), 1.0, origin)
    assert not out.placed and "into a road" in out.problems[0][1]
    # a road beside it: fine
    out, _, _ = customglue.ground(heights, plan, [b(4.0)], road(190.0, 6.0), 1.0, origin)
    assert len(out.placed) == 1
    assert np.array_equal(heights, before)


def _door_node(name: str, gltf_xyz: tuple[float, float, float]) -> dict[str, Any]:
    return {"name": name, "translation": list(gltf_xyz)}


def test_reader_door_marks() -> None:
    # glTF (3, 0, 2) is game (3, -2, 0): the box's south-east floor corner, a mesh vertex
    empties = [_door_node("Door.main", (3.0, 0.0, 2.0)), _door_node("Lamp", (0.0, 5.0, 0.0))]
    m = read_glb(glb(box_parts(), empties=empties))
    assert len(m.doors) == 1
    walls = m.parts[0]
    corner = walls.positions[np.argmin(np.abs(walls.positions - [3.0, -2.0, 0.0]).sum(axis=1))]
    assert np.allclose(m.doors[0], corner) and np.allclose(m.doors[0], [3.0, -2.0, 0.0])
    # a mark off the origin: glTF (1, 2, -3) is game (1, 3, 2); the name is case-blind
    m2 = read_glb(glb(box_parts(), empties=[_door_node("DOOR_back", (1.0, 2.0, -3.0))]))
    assert np.allclose(m2.doors, [[1.0, 3.0, 2.0]])
    assert read_glb(glb(box_parts())).doors == ()
    # the empties do not count as geometry
    assert np.allclose(m.bounds()[0], read_glb(glb(box_parts())).bounds()[0])


def test_place_model_carries_doors_relative_to_the_origin() -> None:
    # the box stands at game (100, 200); a door at game (103, 201) is (3, 1) from it
    m = read_glb(
        glb(
            box_parts(),
            {"translation": [100.0, 0.0, -200.0]},
            [_door_node("door1", (103.0, 0.0, -201.0))],
        )
    )
    pm, why = cm.place_model("gers:abc", m, (100.0, 200.0))
    assert pm is not None, why
    assert pm.origin_xy == (100.0, 200.0)
    assert pm.doors == ((3.0, 1.0),)
    assert _placed_box().doors == ()


def test_door_on_wall() -> None:
    pm = _placed_box()  # relative: x -3..3, y -2..2
    east = cm.door_on_wall(pm.mesh, (5.0, 0.3))
    assert east is not None
    assert east[:2] == pytest.approx((3.0, 0.3)) and east[2:] == pytest.approx((1.0, 0.0))
    # near a corner: kept DOOR_END_M from the end of the (4 m) east wall
    corner = cm.door_on_wall(pm.mesh, (5.0, 1.9))
    assert corner is not None
    assert corner[0] == pytest.approx(3.0)
    assert corner[1] == pytest.approx(2.0 - cm.DOOR_END_M)
    assert corner[2:] == pytest.approx((1.0, 0.0))
    # facing north: the east wall is nearer but only the north wall counts
    north = cm.door_on_wall(pm.mesh, (5.0, 0.0), facing=(0.0, 1.0))
    assert north is not None
    assert north[1] == pytest.approx(2.0) and north[2:] == pytest.approx((0.0, 1.0))
    assert abs(north[0]) <= 3.0 - cm.DOOR_END_M + 1e-9
    # no wall stands on the floor: the model floats at 3 m
    assert cm.door_on_wall(_placed_box(dz=3.0).mesh, (5.0, 0.0)) is None


def test_door_on_wall_of_a_two_sided_model_faces_out() -> None:
    from dataclasses import replace

    pm = _placed_box()
    m = pm.mesh
    both = replace(
        m,
        triangles=list(m.triangles) + [t[::-1] for t in m.triangles],
        face_materials=list(m.face_materials or []) * 2,
    )
    # the reversed copies come second: the way the face was made first wins
    for at, normal in (((5.0, 0.3), (1.0, 0.0)), ((-5.0, 0.3), (-1.0, 0.0))):
        found = cm.door_on_wall(both, at)
        assert found is not None and found[2:] == pytest.approx(normal)


def _slope_world(doors: list[dict[str, Any]] | None = None) -> cm.PlacedModel:
    m = read_glb(glb(box_parts(), {"translation": [100.0, 0.0, -200.0]}, doors))
    pm, why = cm.place_model("gers:abc", m, (100.0, 200.0))
    assert pm is not None, why
    return pm
