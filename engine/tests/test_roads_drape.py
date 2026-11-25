"""Roads draped onto the graded terrain (12.5 m grid) with ``section="follow"``
(docs/spikes/10-drivable-roads.md): the surface lies ``lift`` above the terrain mesh, is
cut at the terrain triangles, meets bridge decks, and carries skirts only where it is
held above lower ground. Level sections (the default) are in test_roads_level.py."""

from __future__ import annotations

import math
from typing import Any

import numpy as np
import pytest
from numpy.typing import NDArray

from saearth.generate._roaddrape import (
    abutment_points,
    clip_to_terrain,
    ramp_weight,
)
from saearth.generate._roadgrade import GridSpec
from saearth.generate._roadmesh import _boundary_edges, _Piece
from saearth.generate.roads import (
    DRAPE_HOLD_M,
    DRAPE_LIFT_M,
    DRAPE_RISE_M,
    GradeResult,
    RoadMeshes,
    build_road_meshes,
    grade_terrain,
    settle_ground_under_roads,
    terrain_height,
)
from saearth.model.roadgraph import RoadEdge, RoadGraph, RoadNode

SPACING = 12.5
LO, HI = -400.0, 400.0
EXTENT = (-375.0, 375.0)
TILE = 125.0


def edge(eid: str, a: str, b: str, pts: list[tuple[float, float]], **kw: Any) -> RoadEdge:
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
    base.update(kw)
    return RoadEdge(id=eid, start=a, end=b, points=tuple(pts), **base)


def grid(fn: Any) -> NDArray[np.float32]:
    axis = np.arange(LO, HI + SPACING / 2, SPACING)
    gx, gy = np.meshgrid(axis, axis)
    out: NDArray[np.float32] = fn(gx, gy).astype(np.float32)
    return out


def hills(gx: NDArray[np.float64], gy: NDArray[np.float64]) -> NDArray[np.float64]:
    return 150.0 + 0.08 * gx - 0.05 * gy + 1.2 * np.sin(gx / 17.0) * np.cos(gy / 13.0)


def junction() -> RoadGraph:
    nodes = {"j": (6.1, -3.7), "e": (300.0, 10.0), "w": (-300.0, -20.0), "n": (40.0, 300.0)}
    es = [
        edge("east", "j", "e", [nodes["j"], (120.0, 30.0), nodes["e"]], highway="primary"),
        edge("west", "w", "j", [nodes["w"], (-120.0, -40.0), nodes["j"]], highway="primary"),
        edge("north", "j", "n", [nodes["j"], (20.0, 150.0), nodes["n"]], width_m=6.0),
    ]
    return RoadGraph(tuple(RoadNode(k, x, y) for k, (x, y) in nodes.items()), tuple(es))


def drape(g: RoadGraph, h: NDArray[np.float32]) -> tuple[GradeResult, RoadMeshes]:
    res = settle_ground_under_roads(g, grade_terrain(h, SPACING, (LO, LO), g), section="follow")
    return res, build_road_meshes(g, res, drape=True, tile_m=TILE, extent=EXTENT, section="follow")


def top_triangles(m: RoadMeshes) -> NDArray[np.float64]:
    tris = [t.positions[t.triangles] for t in m.tiles.values()]
    tri = np.concatenate(tris)
    a2 = (tri[:, 1, 0] - tri[:, 0, 0]) * (tri[:, 2, 1] - tri[:, 0, 1]) - (
        tri[:, 1, 1] - tri[:, 0, 1]
    ) * (tri[:, 2, 0] - tri[:, 0, 0])
    out: NDArray[np.float64] = tri[a2 > 1e-9]
    return out


def spec_of(res: GradeResult) -> GridSpec:
    h = np.asarray(res.heights)
    return GridSpec(res.spacing, res.origin[0], res.origin[1], h.shape[0], h.shape[1])


def in_one_terrain_triangle(spec: GridSpec, tri: NDArray[np.float64]) -> NDArray[np.bool_]:
    """Each triangle inside the closed terrain triangle that holds its centroid."""
    c = tri.mean(axis=1)
    col = np.floor((c[:, 0] - spec.x0) / spec.spacing)
    row = np.floor((c[:, 1] - spec.y0) / spec.spacing)
    u = (tri[:, :, 0] - spec.x0) / spec.spacing - col[:, None]
    v = (tri[:, :, 1] - spec.y0) / spec.spacing - row[:, None]
    lower = (c[:, 0] - spec.x0) / spec.spacing - col >= (c[:, 1] - spec.y0) / spec.spacing - row
    eps = 1e-9
    box = ((u >= -eps) & (u <= 1 + eps) & (v >= -eps) & (v <= 1 + eps)).all(axis=1)
    side = np.where(lower, (u - v >= -eps).all(axis=1), (v - u >= -eps).all(axis=1))
    res: NDArray[np.bool_] = box & side
    return res


def test_draped_surface_lies_lift_above_the_terrain() -> None:
    res, m = drape(junction(), grid(hills))
    assert m.draped
    tri = top_triangles(m)
    pts = tri.reshape(-1, 3)
    ground = terrain_height(res.heights, SPACING, (LO, LO), pts[:, 0], pts[:, 1])
    gap = pts[:, 2] - ground
    assert gap.min() >= DRAPE_LIFT_M - 1e-6
    # Gentle ground: everything draped, nothing held, no skirts.
    assert np.allclose(gap, DRAPE_LIFT_M, atol=1e-4)
    assert m.held_vertices == 0
    assert m.skirt_triangles == 0
    # Inside every triangle too: each lies inside one terrain triangle, where the
    # terrain is linear, so the corners decide.
    assert in_one_terrain_triangle(spec_of(res), tri).all()


def test_drape_covers_the_same_area_as_the_ribbons() -> None:
    g = junction()
    h = grid(hills)
    res = settle_ground_under_roads(g, grade_terrain(h, SPACING, (LO, LO), g), section="follow")
    flat = build_road_meshes(g, res, skirts=False, tile_m=TILE, extent=EXTENT)
    draped = build_road_meshes(g, res, drape=True, tile_m=TILE, extent=EXTENT, section="follow")

    def area(tris: NDArray[np.float64]) -> float:
        a = tris[:, 1, :2] - tris[:, 0, :2]
        b = tris[:, 2, :2] - tris[:, 0, :2]
        return float(0.5 * np.abs(a[:, 0] * b[:, 1] - a[:, 1] * b[:, 0]).sum())

    flat_tris = np.concatenate([t.positions[t.triangles] for t in flat.tiles.values()])
    assert area(top_triangles(draped)) == pytest.approx(area(flat_tris), rel=1e-6)
    assert draped.surface_triangles > flat.surface_triangles


def test_draped_mesh_is_watertight_across_cuts_and_tiles() -> None:
    _, m = drape(junction(), grid(hills))
    tri = top_triangles(m)
    piece = _Piece(
        tri.reshape(-1, 3),
        np.zeros((tri.shape[0] * 3, 2)),
        (0, 0, 0, 255),
        np.arange(tri.shape[0] * 3).reshape(-1, 3),
    )
    a, b, _, _ = _boundary_edges([piece])
    # Outer edges only lie on the kerbs, the road ends and the extent, never on a grid
    # or tile line in the middle of the road: check each outer edge midpoint has road on
    # one side only.
    mid = (a + b) / 2
    d = b - a
    n = np.stack([d[:, 1], -d[:, 0]], 1) / np.hypot(d[:, 0], d[:, 1])[:, None]
    inner = mid[:, :2] - 0.05 * n
    outer = mid[:, :2] + 0.05 * n

    def covered(p: NDArray[np.float64]) -> NDArray[np.bool_]:
        x, y = p[:, None, 0], p[:, None, 1]
        t = tri[None, :, :, :2]
        s = []
        for i, j in ((0, 1), (1, 2), (2, 0)):
            ax, ay = t[..., i, 0], t[..., i, 1]
            bx, by = t[..., j, 0], t[..., j, 1]
            s.append((bx - ax) * (y - ay) - (by - ay) * (x - ax) >= -1e-9)
        res: NDArray[np.bool_] = (s[0] & s[1] & s[2]).any(axis=1)
        return res

    sample = np.arange(0, mid.shape[0], max(1, mid.shape[0] // 400))
    assert covered(inner[sample]).all()
    on_extent = np.abs(np.abs(outer[sample]) - EXTENT[1]).min(axis=1) < 0.1
    assert not covered(outer[sample])[~on_extent].any()


def test_clip_to_terrain_shares_cut_points() -> None:
    spec = GridSpec(SPACING, 0.0, 0.0, 9, 9)
    a = (3.0, 2.0, 1.0, 0.0, 0.0, 1.0)
    b = (61.0, 37.0, 2.0, 1.0, 0.0, 1.0)
    c1 = (20.0, 80.0, 3.0, 0.0, 1.0, 1.0)
    c2 = (70.0, 5.0, 3.0, 1.0, 1.0, 1.0)
    left = clip_to_terrain(spec, [a, b, c1])
    right = clip_to_terrain(spec, [b, a, c2])
    on_ab_left = {v for p in left for v in p if abs((v[0] - 3) * 35 - (v[1] - 2) * 58) < 1e-6}
    on_ab_right = {v for p in right for v in p if abs((v[0] - 3) * 35 - (v[1] - 2) * 58) < 1e-6}
    assert on_ab_left == on_ab_right
    assert len(on_ab_left) > 2


def test_road_is_held_over_a_pit_with_a_retaining_face() -> None:
    def pit(gx: NDArray[np.float64], gy: NDArray[np.float64]) -> NDArray[np.float64]:
        hole = (np.abs(gx - 50.0) < 13) & (gy > 0) & (gy < 40)
        return np.where(hole, 144.0, 150.0).astype(np.float64)

    nodes = {"w": (-300.0, 3.0), "e": (300.0, 3.0)}
    g = RoadGraph(
        tuple(RoadNode(k, x, y) for k, (x, y) in nodes.items()),
        (edge("road", "w", "e", [nodes["w"], nodes["e"]]),),
    )
    res = grade_terrain(grid(pit), SPACING, (LO, LO), g, cover_cells=False)
    # Dig the pit again after grading, right beside the road: the ground under the
    # north kerb drops away.
    h = np.asarray(res.heights).copy()
    axis = np.arange(LO, HI + SPACING / 2, SPACING)
    gx, gy = np.meshgrid(axis, axis)
    h[(np.abs(gx - 50.0) < 13) & (gy > 5) & (gy < 40)] -= 6.0
    res = GradeResult(**{**res.__dict__, "heights": h.astype(np.float32)})
    m = build_road_meshes(g, res, drape=True, tile_m=TILE, extent=EXTENT, section="follow")
    assert m.held_vertices > 0
    assert m.skirt_triangles > 0
    pts = top_triangles(m).reshape(-1, 3)
    prof = res.profiles["road"]
    ground = terrain_height(res.heights, SPACING, (LO, LO), pts[:, 0], pts[:, 1])
    lowest = float(prof.z.min()) - DRAPE_HOLD_M + DRAPE_LIFT_M
    assert (pts[:, 2] >= np.minimum(ground + DRAPE_LIFT_M, lowest) - 1e-6).all()
    assert (pts[:, 2] - ground >= DRAPE_LIFT_M - 1e-6).all()


def test_settle_only_lowers_and_caps_the_rise() -> None:
    def ridge(gx: NDArray[np.float64], gy: NDArray[np.float64]) -> NDArray[np.float64]:
        return np.where(np.abs(gy) < 7, 153.0, 150.0).astype(np.float64) + 0.0 * gx

    nodes = {"w": (-300.0, 0.0), "e": (300.0, 0.0)}
    g = RoadGraph(
        tuple(RoadNode(k, x, y) for k, (x, y) in nodes.items()),
        (edge("road", "w", "e", [nodes["w"], nodes["e"]]),),
    )
    graded = grade_terrain(grid(ridge), SPACING, (LO, LO), g)
    # Put the ridge back after grading: ground 3 m above the profile under the road.
    h = np.asarray(graded.heights).copy()
    axis = np.arange(LO, HI + SPACING / 2, SPACING)
    gx, gy = np.meshgrid(axis, axis)
    h[(np.abs(gy) < 7) & (np.abs(gx) < 200)] += 3.0
    bumped = GradeResult(**{**graded.__dict__, "heights": h.astype(np.float32)})
    settled = settle_ground_under_roads(g, bumped, section="follow")
    assert (np.asarray(settled.heights) <= h + 1e-4).all()
    assert settled.max_sink_m > 1.0
    prof = settled.profiles["road"]
    t = terrain_height(settled.heights, SPACING, (LO, LO), prof.xy[:, 0], prof.xy[:, 1])
    assert (t - prof.z <= DRAPE_RISE_M + 1e-3).all()
    # Ground away from the road is not touched.
    far = np.abs(gy) > 60
    assert np.array_equal(np.asarray(settled.heights)[far], h[far])


def bridge_scene() -> RoadGraph:
    nodes = {"w": (-300.0, 2.0), "a": (-60.0, 2.0), "b": (60.0, 2.0), "e": (300.0, 2.0)}
    es = [
        edge("west", "w", "a", [nodes["w"], nodes["a"]]),
        edge("deck", "a", "b", [nodes["a"], nodes["b"]], bridge=True, layer=1),
        edge("east", "b", "e", [nodes["b"], nodes["e"]]),
    ]
    return RoadGraph(tuple(RoadNode(k, x, y) for k, (x, y) in nodes.items()), tuple(es))


def valley(gx: NDArray[np.float64], gy: NDArray[np.float64]) -> NDArray[np.float64]:
    return 150.0 - 12.0 * np.clip(1.0 - np.abs(gx) / 90.0, 0.0, 1.0) + 0.01 * gy


def test_drape_meets_the_bridge_deck_without_a_step() -> None:
    g = bridge_scene()
    res, m = drape(g, grid(valley))
    assert m.decks
    deck = np.concatenate([t.positions for t in m.decks.values()])
    road = top_triangles(m).reshape(-1, 3)
    for node in ("a", "b"):
        n = g.node(node)
        dk = deck[np.hypot(deck[:, 0] - n.x, deck[:, 1] - n.y) < 6.0]
        rd = road[np.hypot(road[:, 0] - n.x, road[:, 1] - n.y) < 6.0]
        top = dk[:, 2].max()
        # The approach's vertices on the joint are at the deck top.
        joint = rd[np.abs(rd[:, 0] - n.x) < 1e-6]
        assert joint.size
        assert np.allclose(joint[:, 2], top, atol=1e-6)
    # The abutment weight is 0 on the joint and 1 well away.
    ab = abutment_points(g, res.profiles)
    assert ab.shape == (2, 3)
    w = ramp_weight(np.array([-60.0, -60.0, -200.0]), np.array([2.0, 6.0, 2.0]), ab)
    assert w[0] == 0.0 and w[1] == 0.0 and w[2] == 1.0


def test_centre_heights_follow_the_draped_surface() -> None:
    g = bridge_scene()
    res, m = drape(g, grid(valley))
    for eid in ("west", "east"):
        prof = res.profiles[eid]
        z = m.centre_z[eid]
        t = terrain_height(res.heights, SPACING, (LO, LO), prof.xy[:, 0], prof.xy[:, 1])
        assert (z >= t - 1e-9).all()
        assert (z >= prof.z - DRAPE_HOLD_M - 1e-9).all()
    assert np.array_equal(m.centre_z["deck"], res.profiles["deck"].z)


def test_drape_is_deterministic() -> None:
    a = drape(junction(), grid(hills))[1]
    b = drape(junction(), grid(hills))[1]
    assert sorted(a.tiles) == sorted(b.tiles)
    for k in a.tiles:
        assert np.array_equal(a.tiles[k].positions, b.tiles[k].positions)
        assert np.array_equal(a.tiles[k].triangles, b.tiles[k].triangles)


@pytest.mark.parametrize("angle", [0.0, 17.0, 45.0, 73.0])
def test_drape_on_any_heading_stays_on_the_ground(angle: float) -> None:
    r = math.radians(angle)
    ends = {
        "p": (-250 * math.cos(r), -250 * math.sin(r)),
        "q": (250 * math.cos(r), 250 * math.sin(r)),
    }
    g = RoadGraph(
        tuple(RoadNode(k, x, y) for k, (x, y) in ends.items()),
        (edge("road", "p", "q", [ends["p"], ends["q"]]),),
    )
    res, m = drape(g, grid(hills))
    pts = top_triangles(m).reshape(-1, 3)
    ground = terrain_height(res.heights, SPACING, (LO, LO), pts[:, 0], pts[:, 1])
    assert np.allclose(pts[:, 2] - ground, DRAPE_LIFT_M, atol=1e-4)
