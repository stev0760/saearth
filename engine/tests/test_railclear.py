"""Rails, parapets and barriers kept out of the carriageway (PT-1,
saearth.generate.railclear and its use in saearth.generate.bridges)."""

from __future__ import annotations

from dataclasses import replace
from typing import Any

import numpy as np
from numpy.typing import NDArray

from saearth.generate import bridges as gb
from saearth.generate import railclear as rc
from saearth.generate.gradesep import plan_grade_separations
from saearth.generate.roadride import surface_sampler
from saearth.generate.roads import build_road_meshes, grade_terrain, settle_ground_under_roads
from saearth.model.roadgraph import RoadEdge, RoadGraph, RoadNode

F64 = NDArray[np.float64]
SPACING = 12.5
LO, HI = -400.0, 400.0
EXTENT = (LO, HI)
TILE = 200.0


# --------------------------------------------------------------------------------------
# The rule on its own: a parapet along a road edge, synthetic surfaces
# --------------------------------------------------------------------------------------


def rect(x0: float, x1: float, y0: float, y1: float, z: float = 0.0) -> F64:
    a, b, c, d = (x0, y0, z), (x1, y0, z), (x1, y1, z), (x0, y1, z)
    return np.array([[a, b, c], [a, c, d]], dtype=np.float64)


def parapet_along(surfaces: list[F64], ground_z: float, clear: bool = True) -> tuple[float, F64]:
    """A parapet on the edge y = 0 of a road lying at y < 0 (the edge run from x = 50
    to x = -50, the road on its left). Returns its length and its drawn triangles."""
    b = gb._Builder((-200.0, 200.0), 400.0)
    pts = np.array([[50.0, 0.0, 0.0], [-50.0, 0.0, 0.0]])
    style = gb.ParapetStyle("barrier", 0.9, 0.45)
    sampler = surface_sampler(surfaces)

    def ground(x: F64, y: F64) -> F64:
        return np.full(np.shape(x), ground_z)

    c = gb._Clear(sampler, rc.CLEAR_M, ground) if clear else None
    length = gb._parapet(b, pts, gb.offsets(pts, False), style, depth=1.0, closed=False, clear=c)
    tiles, _ = b.finish()
    parts = [t.positions[t.triangles] for t in tiles.values()]
    tris = np.concatenate(parts) if parts else np.zeros((0, 3, 3))
    return length, tris


ROAD = rect(-60.0, 60.0, -8.0, 0.0)


def test_a_parapet_along_its_own_road_is_kept_whole() -> None:
    length, _ = parapet_along([ROAD], ground_z=-10.0)
    assert abs(length - 100.0) < 1e-6
    assert parapet_along([ROAD], -10.0, clear=False)[0] == length


def test_a_parapet_across_a_joining_road_is_cut_back_with_the_clearance() -> None:
    side = rect(-5.0, 5.0, -0.5, 30.0)  # overlaps the edge, like a stub over a junction
    length, tris = parapet_along([ROAD, side], ground_z=-10.0)
    xs = tris[:, :, 0]
    # Nothing within the joining road or the clearance round it ...
    near = (np.abs(xs) < 5.0 + rc.CLEAR_M - 0.05).any(axis=1)
    assert not near.any()
    # ... and the rest of the edge still has its parapet.
    assert length > 100.0 - 2 * (5.0 + rc.CLEAR_M + gb.CLEAR_STEP_M) - 1e-6
    assert (xs.max(axis=1) > 40.0).any() and (xs.min(axis=1) < -40.0).any()


def test_a_parapet_over_a_slot_between_two_decks_guards_the_drop() -> None:
    twin = rect(-60.0, 60.0, 0.7, 9.0)  # a parallel deck 0.7 m away
    length, _ = parapet_along([ROAD, twin], ground_z=-10.0)
    assert abs(length - 100.0) < 1e-6
    # At grade (no drop in the gap) the same parapet is too near the other road.
    flat_len, _ = parapet_along([ROAD, twin], ground_z=0.0)
    assert flat_len < 1.0


def test_a_road_far_below_does_not_cut_the_parapet() -> None:
    under = rect(-5.0, 5.0, -30.0, 30.0, z=-6.0)  # passes under the deck
    length, _ = parapet_along([ROAD, under], ground_z=-10.0)
    assert abs(length - 100.0) < 1e-6


# --------------------------------------------------------------------------------------
# Through the structures stage, and the audit
# --------------------------------------------------------------------------------------


def edge(eid: str, a: str, b: str, pts: list[tuple[float, float]], **kw: Any) -> RoadEdge:
    base: dict[str, Any] = {
        "highway": "primary",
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


def overpass(side_street: bool) -> RoadGraph:
    """A north-south primary road on a deck over an east-west road at y = 0; with
    ``side_street``, a street joins it 52 m north of the deck's end (y = 92), where the
    approach guardrails run."""
    n = {
        "s": (0.0, -380.0),
        "ds": (0.0, -40.0),
        "dn": (0.0, 40.0),
        "j": (0.0, 52.0),
        "n": (0.0, 380.0),
        "w": (-380.0, 0.0),
        "e": (380.0, 0.0),
        "x": (300.0, 52.0),
    }
    edges = [
        edge("up_s", "s", "ds", [n["s"], n["ds"]]),
        edge("deck", "ds", "dn", [n["ds"], n["dn"]], bridge=True, layer=1),
        edge("up_n", "dn", "j", [n["dn"], n["j"]]),
        edge("on_n", "j", "n", [n["j"], n["n"]]),
        edge("low", "w", "e", [n["w"], n["e"]], highway="residential"),
    ]
    if side_street:
        edges.append(edge("side", "j", "x", [n["j"], n["x"]], highway="residential"))
    nodes = {k: v for k, v in n.items() if side_street or k != "x"}
    return RoadGraph(tuple(RoadNode(k, x, y) for k, (x, y) in nodes.items()), tuple(edges))


def built(
    g0: RoadGraph, style: gb.StructureStyle = gb.DEFAULT_STYLE
) -> tuple[Any, Any, gb.Structures]:
    axis = np.arange(LO, HI + SPACING / 2, SPACING)
    gx, _ = np.meshgrid(axis, axis)
    h = np.full(gx.shape, 100.0, dtype=np.float32)
    g, plan = plan_grade_separations(g0)
    res = grade_terrain(h, SPACING, (LO, LO), g, separations=plan.separations)
    res = settle_ground_under_roads(g, res)
    meshes = build_road_meshes(g, res, drape=True, extent=EXTENT, tile_m=TILE)
    st = gb.build_structures(g, res, meshes, extent=EXTENT, tile_m=TILE, style=style)
    return res, meshes, st


def ground_of(res: Any) -> Any:
    from saearth.generate._roadgrade import GridSpec

    h = np.asarray(res.heights, dtype=np.float64)
    spec = GridSpec(res.spacing, res.origin[0], res.origin[1], h.shape[0], h.shape[1])
    return gb._Ground(h, spec).at


def rule_pieces(res: Any, meshes: Any, st: gb.Structures) -> list[rc.RailPiece]:
    hits = rc.audit(st, meshes, half_map=HI, ground=ground_of(res))
    return [p for p in rc.pieces(hits) if p.kind in rc.RAIL_KINDS and p.cause != "over"]


OFF = replace(gb.DEFAULT_STYLE, road_clear_m=0.0)


def test_a_plain_overpass_is_unchanged_by_the_rule_and_audits_clean() -> None:
    res, meshes, st = built(overpass(False))
    _, _, old = built(overpass(False), OFF)
    assert st.parapet_m == old.parapet_m and st.guardrail_m == old.guardrail_m
    for key in old.tiles:
        assert np.array_equal(st.tiles[key].positions, old.tiles[key].positions)
    assert rule_pieces(res, meshes, st) == []
    assert rule_pieces(res, meshes, old) == []


def test_an_approach_rail_no_longer_runs_across_a_side_street() -> None:
    res, meshes, old = built(overpass(True), OFF)
    before = rule_pieces(res, meshes, old)
    assert before, "the audit sees the approach rail across the side street"
    assert all(p.kind == "guardrail" for p in before)
    assert any(abs(p.y - 52.0) < 8.0 for p in before)
    _, _, st = built(overpass(True))
    assert rule_pieces(res, meshes, st) == []
    assert st.guardrail_m < old.guardrail_m
    # The parapets on the deck are not touched.
    assert st.parapet_m == old.parapet_m


def test_the_structures_record_what_each_face_is_part_of() -> None:
    _, _, st = built(overpass(True))
    names = {gb.PARTS[int(k)] for fp in st.face_parts.values() for k in fp}
    assert {"parapet", "guardrail", "abutment"} <= names
    for key, fp in st.face_parts.items():
        assert fp.shape[0] == st.tiles[key].triangles.shape[0]


def test_road_clear_is_a_preset_key() -> None:
    style = gb.parse_structure_style("bridge guardrail road_clear=1.5\n")
    assert style.road_clear_m == 1.5
    assert gb.DEFAULT_STYLE.road_clear_m == rc.CLEAR_M
