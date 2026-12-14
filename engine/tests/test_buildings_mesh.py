"""Building geometry: triangulation, ground, walls and roofs, tiles, collision, stand-ins,
determinism, overlaps."""

from __future__ import annotations

import dataclasses
import functools
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from saearth.generate import buildings as gb
from saearth.generate._buildgeom import (
    ground_extremes,
    oriented_rectangle,
    simplify_ring,
    triangulate,
)
from saearth.generate._roadgrade import GridSpec, sample_triangles
from saearth.generate.water import Lattice, Patch, WaterBody, WaterBuild
from saearth.model.buildings import Building, points_in_rings, ring_centroid, signed_area
from saearth.model.roadgraph import RoadEdge, RoadGraph, RoadNode

SPACING = 12.5
ORIGIN = (-3000.0, -3000.0)
N = 481  # 6000 m / 12.5 m + 1


def make(
    bid: str,
    pts: list[tuple[float, float]],
    holes: tuple[list[tuple[float, float]], ...] = (),
    cls: str = "commercial",
    tag: str = "commercial",
    **kw: Any,
) -> Building:
    ring = np.asarray(pts, dtype=np.float64)
    if signed_area(ring) < 0:
        ring = ring[::-1].copy()
    hole_rings = []
    for h in holes:
        hr = np.asarray(h, dtype=np.float64)
        if signed_area(hr) > 0:
            hr = hr[::-1].copy()
        hole_rings.append(hr)
    area = abs(signed_area(ring)) - sum(abs(signed_area(h)) for h in hole_rings)
    return Building(
        id=bid,
        kind="building",
        outer=ring,
        holes=tuple(hole_rings),
        type_class=cls,
        building_tag=tag,
        area_m2=area,
        centroid=ring_centroid(ring),
        **kw,
    )


def decided(*bs: Building) -> tuple[Building, ...]:
    return gb.decide_roofs(gb.decide_heights(list(bs)).buildings).buildings


def square(x: float, y: float, s: float) -> list[tuple[float, float]]:
    return [(x, y), (x + s, y), (x + s, y + s), (x, y + s)]


def flat_grid(z: float = 100.0) -> np.ndarray:
    return np.full((N, N), z, dtype=np.float32)


def slope_grid() -> np.ndarray:
    """A 30 % slope rising to the east with a bump and a dip near the origin."""
    x = ORIGIN[0] + np.arange(N) * SPACING
    gx, gy = np.meshgrid(x, x)
    z = 200.0 + 0.3 * gx + 6.0 * np.exp(-((gx - 12) ** 2 + (gy - 5) ** 2) / 200.0)
    z -= 4.0 * np.exp(-((gx + 8) ** 2 + (gy + 9) ** 2) / 120.0)
    out: np.ndarray = z.astype(np.float32)
    return out


SPEC = GridSpec(SPACING, ORIGIN[0], ORIGIN[1], N, N)
ELL = [(0, 0), (30, 0), (30, 10), (10, 10), (10, 30), (0, 30)]


# --------------------------------------------------------------------------------------
# Triangulation
# --------------------------------------------------------------------------------------


def _tri_area(pts: np.ndarray, t: np.ndarray) -> np.ndarray:
    a, b, c = pts[t[:, 0]], pts[t[:, 1]], pts[t[:, 2]]
    out: np.ndarray = 0.5 * (
        (b[:, 0] - a[:, 0]) * (c[:, 1] - a[:, 1]) - (b[:, 1] - a[:, 1]) * (c[:, 0] - a[:, 0])
    )
    return out


def test_triangulate_l_shape() -> None:
    ring = np.asarray(ELL, dtype=float)
    res = triangulate(ring)
    assert res is not None
    pts, t = res
    area = _tri_area(pts, t)
    assert (area > 0).all() and area.sum() == pytest.approx(500.0)
    assert len(t) == len(ring) - 2
    # No triangle covers the missing corner.
    centres = pts[t].mean(axis=1)
    assert points_in_rings(centres[:, 0], centres[:, 1], [ring]).all()


def test_triangulate_courtyard() -> None:
    outer = np.asarray(square(0, 0, 30), dtype=float)
    hole = np.asarray(square(10, 10, 10), dtype=float)[::-1].copy()
    res = triangulate(outer, [hole])
    assert res is not None
    pts, t = res
    area = _tri_area(pts, t)
    assert (area > 0).all() and area.sum() == pytest.approx(800.0)
    centres = pts[t].mean(axis=1)
    assert points_in_rings(centres[:, 0], centres[:, 1], [outer, hole]).all()


def test_triangulate_two_holes_and_a_concave_outer() -> None:
    outer = np.asarray([(0, 0), (40, 0), (40, 30), (20, 15), (0, 30)], dtype=float)
    holes = [
        np.asarray(square(5, 3, 6), dtype=float)[::-1].copy(),
        np.asarray(square(28, 3, 6), dtype=float)[::-1].copy(),
    ]
    res = triangulate(outer, holes)
    assert res is not None
    pts, t = res
    assert _tri_area(pts, t).sum() == pytest.approx(abs(signed_area(outer)) - 72.0)


def test_simplify_and_rectangle() -> None:
    ring = np.asarray([(0, 0), (5, 0.1), (10, 0), (10, 10), (0, 10)], dtype=float)
    assert len(simplify_ring(ring, 0.35)) == 4
    _, axis, half_l, half_w = oriented_rectangle(np.asarray([*square(0, 0, 4), (8, 2)]))
    assert half_l >= half_w and abs(np.linalg.norm(axis) - 1) < 1e-9


# --------------------------------------------------------------------------------------
# Ground
# --------------------------------------------------------------------------------------


def _dense(rings: list[np.ndarray], step: float = 0.25) -> np.ndarray:
    outer = rings[0]
    xs = np.arange(outer[:, 0].min(), outer[:, 0].max() + step / 2, step)
    ys = np.arange(outer[:, 1].min(), outer[:, 1].max() + step / 2, step)
    mx, my = np.meshgrid(xs, ys)
    gx, gy = mx.ravel(), my.ravel()
    keep = points_in_rings(gx, gy, rings)
    edge = []
    for r in rings:
        for a, b in zip(r, np.roll(r, -1, axis=0), strict=True):
            t = np.linspace(0, 1, 400)[:, None]
            edge.append(a + t * (b - a))
    return np.vstack([np.column_stack([gx[keep], gy[keep]]), *edge])


def test_ground_extremes_are_exact_on_the_drawn_terrain() -> None:
    h = slope_grid()
    rings = [np.asarray(ELL, dtype=float) - 15.0]
    lo, hi = ground_extremes(rings, h, SPEC)
    pts = _dense(rings)
    z = sample_triangles(h, SPEC, pts[:, 0], pts[:, 1])
    assert lo <= z.min() + 1e-9 and hi >= z.max() - 1e-9
    assert lo == pytest.approx(z.min(), abs=0.05) and hi == pytest.approx(z.max(), abs=0.05)


def test_standing_on_a_slope_nothing_floats_and_no_roof_is_buried() -> None:
    h = slope_grid()
    bs = decided(
        make("osm:way/1", [(x - 15, y - 15) for x, y in ELL]),
        make("osm:way/2", square(-30, -20, 12), cls="house", tag="house"),
    )
    meshes = gb.build_building_meshes(bs, h, SPACING, ORIGIN, lod_stride=10)
    by_id = {s.id: s for s in meshes.standing}
    for b in bs:
        st = by_id[b.id]
        rings = [b.outer] if b.roof == "flat" else []
        if b.roof != "flat":
            from saearth.generate._buildgeom import rectangle_ring

            rings = [rectangle_ring(*oriented_rectangle(b.outer))]
        pts = _dense(rings)
        z = sample_triangles(h, SPEC, pts[:, 0], pts[:, 1])
        assert st.base_z < z.min()  # walls reach into the ground everywhere
        assert st.floor_z >= z.max() - 1e-9  # the floor is at the highest ground
        assert st.eave_z > z.max() + 2.0  # roof well clear of the ground
    mesh = meshes.tiles[next(iter(meshes.tiles))]
    # The detailed mesh reaches down to the foundation and up to the roof.
    assert mesh.positions[:, 2].min() == pytest.approx(min(s.base_z for s in meshes.standing))
    assert mesh.positions[:, 2].max() == pytest.approx(max(s.top_z for s in meshes.standing))


# --------------------------------------------------------------------------------------
# Walls, roofs, UVs, colours
# --------------------------------------------------------------------------------------


def _normals(mesh: gb.BuildingTileMesh) -> tuple[np.ndarray, np.ndarray]:
    p = mesh.positions[mesh.triangles]
    n = np.cross(p[:, 1] - p[:, 0], p[:, 2] - p[:, 0])
    return n, p.mean(axis=1)


def test_walls_face_out_and_roofs_face_up_with_a_courtyard() -> None:
    b = decided(make("osm:way/1", square(0, 0, 30), holes=(square(10, 10, 10),)))[0]
    meshes = gb.build_building_meshes([b], flat_grid(), SPACING, ORIGIN)
    mesh = next(iter(meshes.tiles.values()))
    n, c = _normals(mesh)
    walls = np.abs(n[:, 2]) < 1e-9
    centre = np.array([15.0, 15.0])
    radial = c[walls, :2] - centre
    outer = np.abs(radial).max(axis=1) > 10.0
    dots = (n[walls, :2] * radial).sum(axis=1)
    assert (dots[outer] > 0).all()  # outer walls face away from the centre
    assert (dots[~outer] < 0).all()  # courtyard walls face into the courtyard
    assert (n[~walls, 2] > 0).all()
    roof = ~walls
    roof_area = 0.5 * np.linalg.norm(n[roof], axis=1).sum()
    assert roof_area == pytest.approx(800.0)


def test_pitched_house_is_closed_and_meets_its_walls() -> None:
    b = decided(make("osm:way/1", [(0, 0), (12, 0), (12, 8), (0, 8)], cls="house", tag="house"))[0]
    assert b.roof == "gabled"
    meshes = gb.build_building_meshes([b], flat_grid(), SPACING, ORIGIN)
    mesh = next(iter(meshes.tiles.values()))
    n, _ = _normals(mesh)
    sloped = n[:, 2] > 1e-9
    assert sloped.sum() == 4  # two roof planes of two triangles
    top = mesh.positions[:, 2].max()
    assert b.height_m is not None and top == pytest.approx(100.0 + b.height_m)
    # Gable ends reach the ridge; the ridge runs along the long (x) side.
    ridge = mesh.positions[np.isclose(mesh.positions[:, 2], top)]
    assert np.allclose(ridge[:, 1], 4.0) and {0.0, 12.0} <= set(np.round(ridge[:, 0], 6))
    plans: list[tuple[list[tuple[float, float]], int]] = [
        ([(0, 0), (10, 0), (10, 9), (0, 9)], 6),
        (square(0, 0, 10), 4),
    ]
    for pts, faces in plans:
        hip = decided(make("osm:way/2", pts, cls="house", tag="house"))[0]
        assert hip.roof == "hipped"
        meshes = gb.build_building_meshes([hip], flat_grid(), SPACING, ORIGIN)
        hn, _ = _normals(next(iter(meshes.tiles.values())))
        sloped = hn[:, 2] > 1e-9
        # Two trapezoids and two triangles; a square plan hips to a point.
        assert sloped.sum() == faces
        assert (np.linalg.norm(hn, axis=1) > 1e-9).all()  # no degenerate triangles


def test_uvs_tile_per_storey_and_bay() -> None:
    b = decided(make("osm:way/1", square(0, 0, 9), tag_levels=3))[0]
    mesh = next(iter(gb.build_building_meshes([b], flat_grid(), SPACING, ORIGIN).tiles.values()))
    assert mesh.uvs is not None
    walls = np.abs(_normals(mesh)[0][:, 2]) < 1e-9
    verts = np.unique(mesh.triangles[walls].ravel())
    z, v = mesh.positions[verts, 2], mesh.uvs[verts, 1]
    floor = 100.0
    assert b.eave_m is not None
    assert np.allclose(v, (z - floor) / (b.eave_m / 3))
    assert np.isclose(v.max(), 3.0) and v.min() < 0  # 3 storeys; foundation below 0
    u = mesh.uvs[verts, 0]
    assert u.max() == pytest.approx(36.0 / gb.FACADE_BAY_M)  # perimeter in bays


def test_colours_are_deterministic_per_id_and_shaded() -> None:
    a = make("osm:way/1", square(0, 0, 10), cls="house", tag="house")
    assert gb.building_colours(a) == gb.building_colours(a)
    others = {
        gb.building_colours(make(f"osm:way/{k}", square(0, 0, 10), cls="house")) for k in range(40)
    }
    assert len(others) > 10
    mesh = next(
        iter(gb.build_building_meshes(decided(a), flat_grid(), SPACING, ORIGIN).tiles.values())
    )
    assert mesh.colors is not None and len({tuple(c) for c in mesh.colors}) > 2


# --------------------------------------------------------------------------------------
# Tiles, collision, stand-ins, determinism
# --------------------------------------------------------------------------------------


def test_building_goes_whole_to_its_centroid_tile() -> None:
    # Straddles x = 0 (a tile line), centroid at x = +5.
    b = decided(make("osm:way/1", [(-10, 100), (20, 100), (20, 120), (-10, 120)]))[0]
    meshes = gb.build_building_meshes([b], flat_grid(), SPACING, ORIGIN)
    assert list(meshes.tiles) == [12 * 24 + 12]
    assert meshes.tiles[300].positions[:, 0].min() == pytest.approx(-10.0)
    assert list(meshes.collision) == [300] and list(meshes.lod) == [300]
    assert meshes.standing[0].tile == 300


def test_collision_stays_in_range_and_huge_buildings_are_split() -> None:
    h = slope_grid()
    big = make("osm:way/9", [(-300, -40), (300, -40), (300, 40), (-300, 40)], cls="industrial")
    small = make("osm:way/1", square(500, 500, 20))
    meshes = gb.build_building_meshes(decided(big, small), h, SPACING, ORIGIN)
    assert [fid for fid, _ in meshes.collision_split] == ["osm:way/9"]
    assert not meshes.collision_excluded
    for tile, mesh in meshes.collision.items():
        origin = np.asarray(gb.tile_origin(tile, h, SPACING))
        assert (np.abs(mesh.positions - origin) <= gb.COL_REACH_M).all()
        assert mesh.colors is None and mesh.uvs is None
    # The split collision still covers the whole roof area.
    roof = 0.0
    for mesh in meshes.collision.values():
        n, _ = _normals(mesh)
        roof += 0.5 * np.linalg.norm(n[n[:, 2] > 1e-9], axis=1).sum()
    assert roof == pytest.approx(600 * 80 + 400, rel=1e-6)


def test_tile_origin_matches_the_spike_formula() -> None:
    h = slope_grid()
    steps = 20
    index = 5 * 24 + 7
    patch = h[5 * steps : 5 * steps + steps + 1, 7 * steps : 7 * steps + steps + 1]
    x, y, z = gb.tile_origin(index, h, SPACING)
    assert (x, y) == (-3000 + 7.5 * 250, -3000 + 5.5 * 250)
    assert z == pytest.approx(float((patch.min() + patch.max()) / 2))


def test_stand_in_is_lighter_and_reaches_the_coarse_ground() -> None:
    h = slope_grid()
    angles = np.linspace(0, 2 * np.pi, 48, endpoint=False)
    radius = 20 + 0.8 * np.cos(7 * angles)  # a wavy round footprint
    round_pts = [
        (-60 + r * np.cos(a), -60 + r * np.sin(a)) for r, a in zip(radius, angles, strict=True)
    ]
    bs = decided(
        make("osm:way/1", round_pts),
        make("osm:way/2", square(-90, -20, 4), cls="shed", tag="shed"),
    )
    meshes = gb.build_building_meshes(bs, h, SPACING, ORIGIN, lod_stride=10)
    lod = next(iter(meshes.lod.values()))
    detail = next(iter(meshes.tiles.values()))
    assert lod.triangle_count < detail.triangle_count / 2 and lod.uvs is None
    coarse = h[::10, ::10]
    cspec = GridSpec(125.0, ORIGIN[0], ORIGIN[1], coarse.shape[0], coarse.shape[1])
    st = {s.id: s for s in meshes.standing}
    assert st["osm:way/2"].lod_base_z is None  # sheds are left out of the stand-in
    lo = st["osm:way/1"].lod_base_z
    assert lo is not None
    ring = bs[0].outer
    assert lo < sample_triangles(coarse, cspec, ring[:, 0], ring[:, 1]).min()


def test_meshes_are_deterministic() -> None:
    h = slope_grid()
    bs = decided(
        make("osm:way/1", [(x - 15, y - 15) for x, y in ELL]),
        make("osm:way/2", square(-30, -20, 12), cls="house", tag="house"),
        make("osm:way/3", square(300, 300, 30), holes=(square(310, 310, 10),)),
    )
    first = gb.build_building_meshes(bs, h, SPACING, ORIGIN, lod_stride=10)
    second = gb.build_building_meshes(list(reversed(bs)), h, SPACING, ORIGIN, lod_stride=10)
    for name in ("tiles", "collision", "lod"):
        a, b = getattr(first, name), getattr(second, name)
        assert list(a) == list(b)
        for k in a:
            assert np.array_equal(a[k].positions, b[k].positions)
            assert np.array_equal(a[k].triangles, b[k].triangles)
    assert first.standing == second.standing
    assert first.stats() == second.stats()
    fields = first.tiles[next(iter(first.tiles))].trimesh_fields((1.0, 2.0, 3.0))
    assert set(fields) == {"positions", "triangles", "colors", "uvs"}


def _bits(value: Any) -> Any:
    """A value with every array as its dtype, shape and bytes (for exact comparison)."""
    if isinstance(value, np.ndarray):
        return ("array", value.dtype.str, value.shape, value.tobytes())
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        return (
            type(value).__name__,
            *(_bits(getattr(value, f.name)) for f in dataclasses.fields(value)),
        )
    if isinstance(value, dict):
        return ("dict", tuple((k, _bits(v)) for k, v in value.items()))
    if isinstance(value, (list, tuple)):
        return (type(value).__name__, tuple(_bits(v) for v in value))
    return value


def test_pieces_made_in_worker_processes_give_the_same_meshes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The build's pool gives the plain (untextured) meshes of one process to the bit,
    with a collision cut at the tile lines, a courtyard and the stand-in grid; with one
    worker it makes them in this process."""
    from saearth.build import buildingwork, workpool

    h = slope_grid()
    bs = decided(
        make("osm:way/9", [(-300, -40), (300, -40), (300, 40), (-300, 40)], cls="industrial"),
        make("osm:way/1", [(x - 15, y - 15) for x, y in ELL]),
        make("osm:way/2", square(-30, -20, 12), cls="house", tag="house"),
        make("osm:way/3", square(300, 300, 30), holes=(square(310, 310, 10),)),
        *(make(f"osm:way/{k}", square(-900 + 40 * k, 600, 15)) for k in range(10, 30)),
    )
    monkeypatch.setattr(buildingwork, "LEAST_IN_RUN", 1)
    serial = gb.build_building_meshes(bs, h, SPACING, ORIGIN, lod_stride=10)
    assert serial.collision_split
    calls: list[int] = []
    real_map = workpool.map_ordered

    def counted(fn: Any, ctx: Any, items: Any, **kw: Any) -> Any:
        calls.append(len(items))
        return real_map(fn, ctx, items, **kw)

    monkeypatch.setattr(workpool, "map_ordered", counted)
    for workers in (1, 3):
        calls.clear()
        runner = functools.partial(
            buildingwork.make_pieces, scratch=tmp_path, workers=workers, least_in_pool=0
        )
        pooled = gb.build_building_meshes(
            bs, h, SPACING, ORIGIN, lod_stride=10, piece_runner=runner
        )
        assert _bits(pooled) == _bits(serial)
        assert bool(calls) == (workers > 1)
    assert not list(tmp_path.iterdir())


# --------------------------------------------------------------------------------------
# Overlaps
# --------------------------------------------------------------------------------------


def _edge(eid: str, pts: list[tuple[float, float]], highway: str, **kw: Any) -> RoadEdge:
    base: dict[str, Any] = {
        "highway": highway,
        "mode": "vehicle",
        "lanes_forward": 1,
        "lanes_backward": 1,
        "width_m": 8.0,
        "width_source": "default",
        "oneway": False,
        "speed_kmh": 40.0,
    }
    base.update(kw)
    return RoadEdge(id=eid, start=f"{eid}a", end=f"{eid}b", points=tuple(pts), **base)


def test_overlaps_with_roads_and_water_are_flagged_not_removed() -> None:
    graph = RoadGraph(
        (
            RoadNode("ra", -100, 0),
            RoadNode("rb", 100, 0),
            RoadNode("sa", -100, 200),
            RoadNode("sb", 100, 200),
            RoadNode("ba", -100, 400),
            RoadNode("bb", 100, 400),
        ),
        (
            _edge("r", [(-100, 0), (100, 0)], "residential"),
            _edge("s", [(-100, 200), (100, 200)], "service"),
            _edge("b", [(-100, 400), (100, 400)], "primary", bridge=True),
        ),
    )
    on_road = make("osm:way/1", square(0, 2, 10))  # reaches 2 m into a 4 m half width
    beside = make("osm:way/2", square(0, 4.3, 10))  # 0.3 m: within tolerance
    on_service = make("osm:way/3", square(0, 199, 10))
    under_bridge = make("osm:way/4", square(0, 395, 10))
    lat = Lattice(-3000.0, 3000.0)
    mask = np.ones((20, 20), dtype=bool)
    r0 = c0 = int((1000 - lat.lo) / lat.m)
    body = WaterBody("water:x", "lake", None, ("osm:way/50",), Patch(r0, c0, mask), ())
    water = WaterBuild(lat, (body,), (), ())
    wet = make("osm:way/5", square(1030, 1030, 20))
    dry = make("osm:way/6", square(1100, 1100, 20))
    bs = [on_road, beside, on_service, under_bridge, wet, dry]
    res = gb.find_overlaps(bs, graph, water)
    roads = {r.building_id: r for r in res.roads}
    assert set(roads) == {"osm:way/1", "osm:way/3"}
    assert roads["osm:way/1"].depth_m == pytest.approx(2.0) and not roads["osm:way/1"].service
    assert roads["osm:way/3"].service
    assert [w.building_id for w in res.water] == ["osm:way/5"]
    assert res.water[0].area_m2 == pytest.approx(100.0)
    assert [fid for fid, _ in res.needs_a_look()] == ["osm:way/1", "osm:way/3", "osm:way/5"]


def test_pitched_houses_are_checked_on_the_rectangle_they_are_drawn_on() -> None:
    # A driveway 2 m wide ends in the notch of a house that fills 0.808 of its box: the
    # mapped outline is 2 m clear of it, the rectangle the house is drawn on covers it.
    graph = RoadGraph(
        (RoadNode("ra", 2.4, -20), RoadNode("rb", 2.4, 2)),
        (_edge("r", [(2.4, -20), (2.4, 2)], "residential", width_m=2.0),),
    )
    notched: list[tuple[float, float]] = [(4.8, 0), (10, 0), (10, 10), (0, 10), (0, 4), (4.8, 4)]
    bs = decided(
        make("osm:way/1", notched, cls="house", tag="house"),
        make("osm:way/2", notched),
    )
    assert bs[0].roof in ("gabled", "hipped") and bs[1].roof == "flat"
    res = gb.find_overlaps(bs, graph)
    assert [r.building_id for r in res.roads] == ["osm:way/1"]
    assert res.roads[0].depth_m == pytest.approx(1.0)


# --------------------------------------------------------------------------------------
# Canopies stand on posts
# --------------------------------------------------------------------------------------


def test_canopy_posts_sit_inside_the_outline() -> None:
    ring = np.asarray([(0, 0), (20, 0), (20, 5), (0, 5)], dtype=np.float64)
    posts = gb.canopy_posts(ring)
    assert points_in_rings(posts[:, 0], posts[:, 1], [ring]).all()
    # Four corners plus extra posts along the 20 m sides (8 m spacing: 2 more each).
    assert len(posts) == 8
    d = np.hypot(*(posts[:, None, :] - posts[None, :, :]).transpose(2, 0, 1))
    assert d[~np.eye(len(posts), dtype=bool)].min() >= 2 * gb.CANOPY_POST_M


def test_canopy_reaches_the_ground_on_posts() -> None:
    h = slope_grid()
    (b,) = decided(make("osm:way/9", square(-40, -40, 10), cls="canopy", tag="roof"))
    assert b.roof == "slab"
    meshes = gb.build_building_meshes([b], h, SPACING, ORIGIN, lod_stride=10)
    st = meshes.standing[0]
    mesh = meshes.tiles[next(iter(meshes.tiles))]
    corners = np.asarray(square(-40, -40, 10), dtype=np.float64)
    z = sample_triangles(h, SPEC, corners[:, 0], corners[:, 1])
    # Without posts the lowest point would be the slab underside, 3.6 m up.
    assert mesh.positions[:, 2].min() == pytest.approx(st.base_z)
    assert st.base_z < z.min()
    col = meshes.collision[next(iter(meshes.collision))]
    assert col.positions[:, 2].min() < z.min()


def test_canopy_posts_keep_out_of_carriageways() -> None:
    h = flat_grid()
    (b,) = decided(make("osm:way/9", square(-40, -40, 12), cls="canopy", tag="roof"))
    # A drive-through: a service road runs under the middle of the canopy.
    lane = RoadGraph(
        (RoadNode("lanea", -34.0, -80.0), RoadNode("laneb", -34.0, 0.0)),
        (_edge("lane", [(-34.0, -80.0), (-34.0, 0.0)], "service", width_m=4.0),),
    )
    free = gb.build_building_meshes([b], h, SPACING, ORIGIN)
    clear = gb.build_building_meshes([b], h, SPACING, ORIGIN, roads=lane)

    def post_feet(m: gb.BuildingMeshes) -> np.ndarray:
        mesh = m.collision[next(iter(m.collision))]
        low = mesh.positions[mesh.positions[:, 2] < 99.5]
        return np.asarray(low[:, :2])

    assert (np.abs(post_feet(free)[:, 0] + 34.0) < 2.0).any()
    feet = post_feet(clear)
    assert feet.size
    assert (np.abs(feet[:, 0] + 34.0) >= 2.0 + gb.CANOPY_POST_ROAD_M - 1e-6).all()
    posts = gb.canopy_posts(np.asarray(square(-40, -40, 12), dtype=np.float64))
    kept = gb.off_carriageways(posts, gb._carriageways(lane))
    assert 0 < len(kept) < len(posts)
