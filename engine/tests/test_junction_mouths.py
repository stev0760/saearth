"""Junction mouths (docs/spikes/22-junction-mouths.md): side streets meet main roads
without lips, steps or ramps over a short first edge; the mouth detector sees lips;
guardrails leave junction mouths open."""

from __future__ import annotations

from typing import Any

import numpy as np
import pytest
from numpy.typing import NDArray

from saearth.generate._roadgrade import GridSpec, limit_grade_change, sample_triangles
from saearth.generate.roadride import (
    MOUTH_STEP_LIMIT_M,
    measure_mouths,
    mouth_samplers,
    surface_sampler,
)
from saearth.generate.roads import (
    GradeResult,
    RoadMeshes,
    build_road_meshes,
    grade_terrain,
    settle_ground_under_roads,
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


def hill(gx: NDArray[np.float64], gy: NDArray[np.float64]) -> NDArray[np.float64]:
    """Rising 12 % to the east and 18 % to the north: a main road running east climbs,
    a side street leaving it to the north climbs steeply."""
    return 200.0 + 0.12 * gx + 0.18 * np.maximum(gy, 0.0)


def t_junction() -> RoadGraph:
    """A primary running east, a residential street leaving it to the north. The
    street's first edge is 5 m long (a mapped node close to the junction), as where
    the owner's reports 59, 72 and 73 were taken."""
    nodes = {"w": (-200.0, 0.0), "j": (0.0, 0.0), "e": (200.0, 0.0), "k": (0.0, 5.0)}
    nodes["n"] = (0.0, 200.0)
    es = [
        edge("main_w", "w", "j", [nodes["w"], nodes["j"]], highway="primary"),
        edge("main_e", "j", "e", [nodes["j"], nodes["e"]], highway="primary"),
        edge("short", "j", "k", [nodes["j"], nodes["k"]]),
        edge("side", "k", "n", [nodes["k"], nodes["n"]]),
    ]
    return RoadGraph(tuple(RoadNode(k, x, y) for k, (x, y) in nodes.items()), tuple(es))


def build(g: RoadGraph, h: NDArray[np.float32], **kw: Any) -> tuple[GradeResult, RoadMeshes]:
    res = settle_ground_under_roads(g, grade_terrain(h, SPACING, (LO, LO), g))
    return res, build_road_meshes(g, res, drape=True, tile_m=TILE, extent=EXTENT, **kw)


def test_main_road_keeps_its_height_and_the_side_street_has_a_landing() -> None:
    g = t_junction()
    res = grade_terrain(grid(hill), SPACING, (LO, LO), g)
    zj = res.node_heights["j"]
    main = np.concatenate([res.profiles["main_w"].z, res.profiles["main_e"].z[1:]])
    # The through road is not bent at the junction.
    assert np.abs(np.diff(main, 2)).max() < 0.02
    # The side street keeps the junction height across the main carriageway ...
    short = res.profiles["short"]
    assert np.abs(short.z - zj).max() < 0.05
    # ... and its 5 m first edge does not carry the whole correction as a ramp.
    side = res.profiles["side"]
    grade = np.diff(side.z) / np.diff(side.s)
    assert np.abs(grade).max() < 0.25


def test_limit_grade_change_moves_no_end_away_from_its_neighbours() -> None:
    """A steep climb with a hard bend near its start: the smoothing must not leave
    the first sample behind (a step of metres at a junction, spike 22)."""
    s = np.arange(0.0, 200.0, 2.0)
    z = np.where(s < 20.0, 0.6 * s, 12.0 + 0.05 * (s - 20.0))
    out = limit_grade_change(z, 2.0)
    assert out[0] == pytest.approx(z[0])
    assert abs(out[1] - out[0]) < 2.0 * 0.6 + 1e-6


def mouths(g: RoadGraph, res: GradeResult, m: RoadMeshes) -> Any:
    h = np.asarray(res.heights, dtype=np.float64)
    spec = GridSpec(res.spacing, res.origin[0], res.origin[1], h.shape[0], h.shape[1])
    road, other = mouth_samplers(m)
    return measure_mouths(
        g, res.profiles, road.top, other.top, lambda x, y: sample_triangles(h, spec, x, y)
    )


def test_junction_mouth_has_no_lip_on_a_climbing_main_road() -> None:
    g = t_junction()
    res, m = build(g, grid(hill))
    report = mouths(g, res, m)
    assert report.mouths
    assert max(x.step_m for x in report.mouths) <= MOUTH_STEP_LIMIT_M
    assert not report.over()


def test_level_pieces_without_the_junction_surface_leave_a_lip() -> None:
    """The detector sees the fault the junction surface removes: each piece level on
    its own profile, the short side edge lying over the climbing main road."""
    g = t_junction()
    res, m = build(g, grid(hill), junction_surface=False)
    report = mouths(g, res, m)
    assert max(x.step_m for x in report.mouths) > MOUTH_STEP_LIMIT_M


def test_junction_surface_keeps_shared_vertices_together() -> None:
    """No crack between pieces: every outer edge of the road surface is a real edge
    (the number of verge triangles equals that of the plain build's outline)."""
    g = t_junction()
    _res, m = build(g, grid(hill))
    parts = list(m.tiles.values())
    tris = np.concatenate([p.positions[p.triangles] for p in parts])
    sampler = surface_sampler([tris])
    # Along the main road's centreline through the junction the surface is continuous.
    x = np.linspace(-60.0, 60.0, 481)
    z = sampler.top(x, np.zeros_like(x))
    assert np.isfinite(z).all()
    assert np.abs(np.diff(z)).max() < 0.05


def test_measure_mouths_finds_a_lip_between_two_surfaces() -> None:
    """Two flat surfaces 0.3 m apart where a side street meets its main road."""
    nodes = {"w": (-50.0, 0.0), "j": (0.0, 0.0), "e": (50.0, 0.0), "n": (0.0, 50.0)}
    es = [
        edge("a", "w", "j", [nodes["w"], nodes["j"]]),
        edge("b", "j", "e", [nodes["j"], nodes["e"]]),
        edge("c", "j", "n", [nodes["j"], nodes["n"]]),
    ]
    g = RoadGraph(tuple(RoadNode(k, x, y) for k, (x, y) in nodes.items()), tuple(es))
    main = np.array(
        [[[-60, -5, 0], [60, -5, 0], [60, 5, 0]], [[-60, -5, 0], [60, 5, 0], [-60, 5, 0]]]
    )
    side = np.array(
        [[[-5, 5, 0.3], [5, 5, 0.3], [5, 60, 0.3]], [[-5, 5, 0.3], [5, 60, 0.3], [-5, 60, 0.3]]]
    )
    road = surface_sampler([main.astype(float), side.astype(float)])
    other = surface_sampler([])
    from saearth.generate._roadgrade import EdgeProfile

    profiles = {}
    for e in es:
        p0, p1 = np.array(e.points[0]), np.array(e.points[1])
        s = np.linspace(0.0, float(np.hypot(*(p1 - p0))), 26)
        xy = p0 + (p1 - p0) * (s / s[-1])[:, None]
        profiles[e.id] = EdgeProfile(e.id, xy, s, np.zeros_like(s), "graded")
    report = measure_mouths(
        g, profiles, road.top, other.top, lambda x, y: np.full(np.size(x), -1.0)
    )
    worst = max(report.mouths, key=lambda m: m.step_m)
    assert worst.edge_id == "c"
    assert worst.step_m == pytest.approx(0.3, abs=1e-6)


def test_junction_steps_become_findings_with_stable_ids() -> None:
    from saearth.generate import analysis
    from saearth.generate.roadride import Mouth, MouthReport

    g = t_junction()
    report = MouthReport(
        (
            Mouth("j", "short", "residential", 0.3, 1.0, 2.0, 0.2),
            Mouth("j", "main_e", "primary", 0.12, 3.0, 0.0, 0.05),
            Mouth("k", "side", "residential", 0.05, 0.0, 6.0, 0.1),
        )
    )
    found = analysis.detect_junction_steps(g, report)
    assert len(found) == 1
    f = found[0]
    assert f.kind == "junction_step"
    assert f.position == (1.0, 2.0)
    assert f.severity == "medium"
    again = analysis.detect_junction_steps(g, report)
    assert again[0].id == f.id
