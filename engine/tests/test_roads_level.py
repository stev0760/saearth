"""Level road cross-sections (docs/spikes/19-hillside-roads.md): the draped road keeps
its smoothed profile, level across, the ground goes under it, raised edges get a verge
down to the ground, and path heights are the surface. Measured with the ride detector
(``saearth.generate.roadride``) on the built triangles."""

from __future__ import annotations

import math
from typing import Any

import numpy as np
from numpy.typing import NDArray

from saearth.generate._roaddrape import VERGE_MAX_M, VERGE_RUN, verge_feet
from saearth.generate._roadgrade import GridSpec, sample_triangles
from saearth.generate.roadride import RideReport, measure_ride, surface_sampler
from saearth.generate.roads import (
    DRAPE_LIFT_M,
    GradeResult,
    RoadMeshes,
    build_road_meshes,
    grade_terrain,
    settle_ground_under_roads,
)
from saearth.generate.surfaces import Surface, road_face_surfaces, sa_id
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


def side_slope(gx: NDArray[np.float64], gy: NDArray[np.float64]) -> NDArray[np.float64]:
    """A hillside falling 25 % to the south, with a little relief."""
    return 200.0 + 0.25 * gy + 1.5 * np.sin(gx / 23.0) * np.cos(gy / 19.0)


def hillside_curves() -> RoadGraph:
    """An upper road curving across the slope and a lower one 22 m below it in plan:
    the 12.5 m grid cannot hold both beds, which made the followed surface twist."""
    arc = [(120.0 * math.sin(a), 30.0 + 60.0 * math.cos(a)) for a in np.linspace(-1.2, 1.2, 25)]
    lower = [(x, y - 22.0) for x, y in arc]
    nodes = {"a": arc[0], "b": arc[-1], "c": lower[0], "d": lower[-1]}
    es = [
        edge("upper", "a", "b", arc),
        edge("lower", "c", "d", lower),
    ]
    return RoadGraph(tuple(RoadNode(k, x, y) for k, (x, y) in nodes.items()), tuple(es))


def build(
    g: RoadGraph, h: NDArray[np.float32], section: str = "level"
) -> tuple[GradeResult, RoadMeshes]:
    res = settle_ground_under_roads(
        g,
        grade_terrain(h, SPACING, (LO, LO), g),
        section=section,  # type: ignore[arg-type]
    )
    m = build_road_meshes(
        g,
        res,
        drape=True,
        tile_m=TILE,
        extent=EXTENT,
        section=section,  # type: ignore[arg-type]
    )
    return res, m


def ride(g: RoadGraph, res: GradeResult, m: RoadMeshes) -> RideReport:
    h = np.asarray(res.heights, dtype=np.float64)
    spec = GridSpec(res.spacing, res.origin[0], res.origin[1], h.shape[0], h.shape[1])
    parts = list(m.tiles.values()) + list(m.decks.values())
    sampler = surface_sampler([p.positions[p.triangles] for p in parts])
    return measure_ride(g, res.profiles, sampler.top, lambda x, y: sample_triangles(h, spec, x, y))


def test_hillside_curve_is_level_across_and_smooth() -> None:
    g = hillside_curves()
    res, m = build(g, grid(side_slope))
    assert m.section == "level"
    report = ride(g, res, m)
    for eid in ("upper", "lower"):
        r = report.edges[eid]
        assert r.valid.sum() > 100
        assert np.abs(r.crossfall[r.valid]).max() < 0.005
        assert np.abs(r.twist[r.valid]).max() < 0.005
        assert np.abs(r.grade_change[r.valid]).max() < 0.01


def test_following_the_ground_twists_on_the_same_hillside() -> None:
    """The detector sees what the owner felt: the earlier rule tilts the surface."""
    g = hillside_curves()
    res, m = build(g, grid(side_slope), section="follow")
    report = ride(g, res, m)
    worst = report.edges["upper"].worst()
    assert worst["crossfall"][0] > 0.05
    assert report.rough_edges()


def test_ground_lies_under_the_level_road() -> None:
    g = hillside_curves()
    res, _ = build(g, grid(side_slope))
    h = np.asarray(res.heights, dtype=np.float64)
    spec = GridSpec(res.spacing, res.origin[0], res.origin[1], h.shape[0], h.shape[1])
    for eid in ("upper", "lower"):
        prof = res.profiles[eid]
        t = sample_triangles(h, spec, prof.xy[:, 0], prof.xy[:, 1])
        assert (t <= prof.z + 1e-4).all()


def test_path_heights_are_the_built_surface() -> None:
    g = hillside_curves()
    res, m = build(g, grid(side_slope))
    sampler = surface_sampler([t.positions[t.triangles] for t in m.tiles.values()])
    for eid in ("upper", "lower"):
        prof = res.profiles[eid]
        assert np.array_equal(m.centre_z[eid], prof.z)
        top = sampler.top(prof.xy[:, 0], prof.xy[:, 1])
        inside = np.isfinite(top)
        assert inside.mean() > 0.9
        assert np.abs(top[inside] - DRAPE_LIFT_M - prof.z[inside]).max() < 0.02


def test_raised_edges_get_verges_that_reach_the_ground() -> None:
    g = hillside_curves()
    res, m = build(g, grid(side_slope))
    assert m.verge_triangles > 0
    looks = list(m.look_names)
    assert "verge" in looks
    verge = looks.index("verge")
    h = np.asarray(res.heights, dtype=np.float64)
    spec = GridSpec(res.spacing, res.origin[0], res.origin[1], h.shape[0], h.shape[1])
    tris = []
    for t in m.tiles.values():
        sel = t.face_looks() == verge
        tris.append(t.positions[t.triangles[sel]])
    vt = np.concatenate(tris)
    # No verge stands on its edge: every verge face slopes at most 1 in VERGE_RUN
    # (plus a margin for the corners where feet fan out).
    e1 = vt[:, 1] - vt[:, 0]
    e2 = vt[:, 2] - vt[:, 0]
    n = np.cross(e1, e2)
    slope = np.hypot(n[:, 0], n[:, 1]) / np.abs(n[:, 2])
    assert np.percentile(slope, 95) <= 1.0 / VERGE_RUN + 0.05
    # The verges' lowest corners lie on or just under the ground.
    low = vt.reshape(-1, 3)
    ground = sample_triangles(h, spec, low[:, 0], low[:, 1])
    assert (low[:, 2] - ground).min() > -0.5
    # Collision: verge faces are grass, road faces road.
    tile = next(t for t in m.tiles.values() if (t.face_looks() == verge).any())
    ids = road_face_surfaces(tile.colors, tile.triangles)
    faces = tile.face_looks()
    assert {ids[i] for i in np.flatnonzero(faces == verge)} == {sa_id(Surface.BANK)}
    assert sa_id(Surface.ROAD) in {ids[i] for i in np.flatnonzero(faces != verge)}


def test_verge_stops_short_of_another_road_and_at_its_reach() -> None:
    spec = GridSpec(1.0, -50.0, -50.0, 101, 101)
    flat = np.full((101, 101), 100.0)
    # Two edge points 5 m above flat ground, verges pointing east.
    pts = np.array([[0.0, 0.0, 105.0 + DRAPE_LIFT_M], [0.0, 10.0, 105.0 + DRAPE_LIFT_M]])
    normals = np.array([[1.0, 0.0], [1.0, 0.0]])

    def road_beyond_6m(x: NDArray[np.float64], y: NDArray[np.float64]) -> NDArray[np.float64]:
        """Another road east of x = 6 (south of y = 5), on the ground."""
        out: NDArray[np.float64] = np.where((x > 6.0) & (y < 5.0), 100.0, np.nan)
        return out

    feet, landed = verge_feet(flat, spec, pts, normals, road_beyond_6m, lift=DRAPE_LIFT_M)
    # The first runs into the other road 3 m above it: a steeper bank down to its
    # surface, ending at its edge.
    assert landed[0]
    assert feet[0, 0] == 6.0
    assert feet[0, 2] == 100.0 + DRAPE_LIFT_M

    def deep_road(x: NDArray[np.float64], y: NDArray[np.float64]) -> NDArray[np.float64]:
        out: NDArray[np.float64] = np.where(x > 6.0, 90.0, np.nan)
        return out

    held, held_landed = verge_feet(flat, spec, pts[:1], normals[:1], deep_road, lift=DRAPE_LIFT_M)
    # A road far below (a stacked hillside): held 0.5 m short of it, above the ground.
    assert not held_landed[0]
    assert held[0, 0] <= 6.0
    assert held[0, 2] > 100.0
    # The second needs 10 m of verge for 5 m: it stops at its reach, held.
    assert not landed[1]
    assert feet[1, 0] == VERGE_MAX_M
    # A 2 m drop lands at 4 m out (plus the bury).
    pts2 = np.array([[0.0, -20.0, 102.0 + DRAPE_LIFT_M]])
    feet2, landed2 = verge_feet(
        flat, spec, pts2, np.array([[1.0, 0.0]]), road_beyond_6m, lift=DRAPE_LIFT_M
    )
    assert landed2[0]
    assert 4.0 <= feet2[0, 0] <= 4.0 + 0.6
    assert feet2[0, 2] <= 100.0 + DRAPE_LIFT_M


def test_level_drape_is_deterministic() -> None:
    a = build(hillside_curves(), grid(side_slope))[1]
    b = build(hillside_curves(), grid(side_slope))[1]
    assert sorted(a.tiles) == sorted(b.tiles)
    for k in a.tiles:
        assert np.array_equal(a.tiles[k].positions, b.tiles[k].positions)
        assert np.array_equal(a.tiles[k].triangles, b.tiles[k].triangles)


def test_road_follows_the_rail_bed_at_a_level_crossing() -> None:
    """A railway on a 4 % grade crosses the road at x = 0: across the road the rail top
    is not level, so there the road follows the graded bed, and is level again away
    from the crossing."""

    def rail_slope(gx: NDArray[np.float64], gy: NDArray[np.float64]) -> NDArray[np.float64]:
        return 150.0 + 0.04 * gy + 0.0 * gx

    nodes = {"w": (-300.0, 3.0), "e": (300.0, 3.0)}
    g = RoadGraph(
        tuple(RoadNode(k, x, y) for k, (x, y) in nodes.items()),
        (edge("road", "w", "e", [nodes["w"], nodes["e"]]),),
    )
    h = grid(rail_slope)
    pins = [("road", 0.0, 3.0, 150.12, 6.0)]
    graded = grade_terrain(h, SPACING, (LO, LO), g, pins=pins)
    assert graded.crossings == ((0.0, 3.0, 12.0),)
    # The bed: the ground along the rail line keeps its slope (as the rail grade does).
    hh = np.asarray(graded.heights).copy()
    axis = np.arange(LO, HI + SPACING / 2, SPACING)
    gx, gy = np.meshgrid(axis, axis)
    near_rail = np.abs(gx) <= SPACING
    hh[near_rail] = rail_slope(gx, gy)[near_rail]
    res = settle_ground_under_roads(g, GradeResult(**{**graded.__dict__, "heights": hh}))
    m = build_road_meshes(g, res, drape=True, tile_m=TILE, extent=EXTENT)
    sampler = surface_sampler([t.positions[t.triangles] for t in m.tiles.values()])
    hf = np.asarray(res.heights, dtype=np.float64)
    spec = GridSpec(res.spacing, res.origin[0], res.origin[1], hf.shape[0], hf.shape[1])
    # On the rail line the road lies on the bed across its whole width.
    ys = np.array([0.0, 3.0, 6.0])
    top = sampler.top(np.zeros(3), ys)
    ground = sample_triangles(hf, spec, np.zeros(3), ys)
    assert np.allclose(top - ground, DRAPE_LIFT_M, atol=0.02)
    assert top[2] - top[0] > 0.2
    # Well away from the crossing it is level across.
    away = sampler.top(np.array([120.0, 120.0]), np.array([0.0, 6.0]))
    assert abs(away[1] - away[0]) < 1e-6
    # Path heights follow the surface there too.
    prof = res.profiles["road"]
    k = int(np.argmin(np.abs(prof.xy[:, 0])))
    assert (
        abs(
            m.centre_z["road"][k]
            + DRAPE_LIFT_M
            - sampler.top(prof.xy[k : k + 1, 0], prof.xy[k : k + 1, 1])[0]
        )
        < 0.03
    )
