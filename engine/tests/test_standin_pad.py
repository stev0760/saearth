"""Level pads, the slope limit and foundation skirts under stock models placed as
buildings (docs/spikes/54, fault 3), and porch posts clear of the stair (fault 7).

Model sizes are made up (the catalogue's form); no game data."""

from __future__ import annotations

import math

import numpy as np
import pytest

from saearth.generate import standin_pad as sp
from saearth.generate._facademesh import POST_BAY_CLEAR_M, POST_M, porch_posts
from saearth.generate._roadgrade import GridSpec, sample_triangles
from saearth.generate.building_preset import StandinRule
from saearth.generate.standins import choose_standins
from saearth.model.buildings import point_in_ring

SPEC = GridSpec(12.5, -100.0, -100.0, 17, 17)
DIMS = {"width": 18.0, "depth": 10.0, "angle": 0.0, "cx": 0.0, "cy": 0.0}


def sloped(grade: float) -> np.ndarray:
    """Ground rising along +x at ``grade`` (metres per metre), 100 m at x = 0."""
    xs = SPEC.x0 + np.arange(SPEC.cols) * SPEC.spacing
    return np.tile(100.0 + grade * xs, (SPEC.rows, 1)).astype(np.float64)


def test_footprint_ring_turns_and_moves_the_model_rectangle() -> None:
    ring = sp.footprint_ring(10.0, 20.0, 90.0, {**DIMS, "cx": 2.0})
    # 90 degrees: the model's x runs along world y; its centre offset (2, 0) -> (0, 2).
    assert ring.mean(axis=0) == pytest.approx((10.0, 22.0))
    span = ring.max(axis=0) - ring.min(axis=0)
    assert span == pytest.approx((10.0, 18.0))
    x, y = ring[:, 0], ring[:, 1]
    assert float(np.sum(x * np.roll(y, -1) - np.roll(x, -1) * y)) > 0  # counter-clockwise


def test_steep_ground_refuses_the_stock_model() -> None:
    ring = sp.footprint_ring(0.0, 0.0, 0.0, DIMS)  # 18 m along the slope
    assert sp.slope_reason(ring, sloped(0.10), SPEC) is None  # 1.8 m of relief
    why = sp.slope_reason(ring, sloped(0.25), SPEC)  # 4.5 m
    assert why is not None and "4.5 m" in why


def test_pad_levels_every_triangle_under_the_footprint_at_the_middle() -> None:
    h = sloped(0.12)
    ring = sp.footprint_ring(3.0, -4.0, 30.0, DIMS)
    lo, hi = sp.relief(ring, h, SPEC)
    pads = sp.level_pads(h, SPEC, [("m", ring)])
    floor = pads.floors["m"]
    assert floor == pytest.approx((lo + hi) / 2)
    # Cut on the uphill side and fill on the downhill side, about half the relief each
    # under the footprint (more at the pad nodes a cell beyond it).
    assert pads.max_cut_m > 0 and pads.max_fill_m > 0
    xs, ys = np.meshgrid(np.linspace(-12, 18, 61), np.linspace(-20, 12, 61))
    inside = np.array(
        [point_in_ring(x, y, ring) for x, y in zip(xs.ravel(), ys.ravel(), strict=True)]
    )
    z = sample_triangles(h, SPEC, xs.ravel()[inside], ys.ravel()[inside])
    assert np.abs(z - floor).max() < 1e-6
    # No gap left: no skirt needed on a full pad.
    assert sp.skirt(ring, floor, h, SPEC) is None


def test_nodes_by_a_road_stay_and_the_skirt_covers_the_gap() -> None:
    h = sloped(0.12)
    ring = sp.footprint_ring(0.0, 0.0, 0.0, DIMS)
    before = h.copy()
    # Every node west of x = -5 is "by a carriageway": it keeps its (lower) height.
    pads = sp.level_pads(h, SPEC, [("m", ring)], keep=lambda pts: pts[:, 0] < -5.0)
    assert pads.kept["m"] > 0
    west = SPEC.x0 + np.arange(SPEC.cols) * SPEC.spacing < -5.0
    assert np.array_equal(h[:, west], before[:, west])
    sk = sp.skirt(ring, pads.floors["m"], h, SPEC)
    assert sk is not None and sk.max_gap_m > 0.3
    # Top at the floor, bottom below the ground, every face facing out of the ring.
    assert sk.positions[:, 2].max() == pytest.approx(pads.floors["m"])
    g = sample_triangles(h, SPEC, sk.positions[:, 0], sk.positions[:, 1])
    low = sk.positions[:, 2] < pads.floors["m"] - 1e-9
    assert (sk.positions[low, 2] <= g[low] - sp.SKIRT_DEPTH_M + 1e-6).all()
    centre = ring.mean(axis=0)
    for t in sk.triangles:
        p = sk.positions[t]
        n = np.cross(p[1] - p[0], p[2] - p[0])
        out = p.mean(axis=0)[:2] - centre
        assert float(n[:2] @ out) > 0


def test_choose_standins_keeps_the_extrusion_on_steep_ground() -> None:
    from test_standins import DIMS as MODEL_DIMS
    from test_standins import make

    rules = (StandinRule("church", ("wee_church",), 0.3),)
    flat = make("c1", 0, 0, 19, 10.5)
    steep = make("c2", 50, 0, 19, 10.5)
    classes = {"c1": "church", "c2": "church"}

    def ground(model: str, x: float, y: float, heading: float) -> str | None:
        assert model == "wee_church"
        return "too steep" if x > 25 else None

    plan = choose_standins([flat, steep], classes, rules, MODEL_DIMS, ground=ground)
    assert [p.building_id for p in plan.placements] == ["c1"]
    assert plan.rejected == {"church: slope": 1}


def test_place_exteriors_keeps_the_generated_front_on_a_steep_lot() -> None:
    from saearth.generate.business import StockExterior, place_exteriors
    from test_business import make as bmake
    from test_business import street

    ext = StockExterior.from_stock(
        "cluckin_bell", "model_a", (100.0, 100.0, 90.0), (106.0, 100.0), (-5, -5, 0, 5, 5, 4)
    )
    args = (
        [("p1", "cluckin_bell", "b", 0.0, 11.5, 180.0)],
        {"cluckin_bell": [ext]},
        [bmake("b", -6.0, 12.0, 12.0, 12.0)],
        street(0.0, 8.0),
        (-3000.0, 3000.0),
    )
    placed, failed = place_exteriors(*args, ground=lambda *_: None)
    assert len(placed) == 1 and not failed
    placed, failed = place_exteriors(*args, ground=lambda *_: "the ground under it rises 4 m")
    assert not placed
    assert failed == [
        ("p1", "the lot is too steep for a stock building (the ground under it rises 4 m)")
    ]


def test_porch_posts_leave_the_stair_bay_clear() -> None:
    stair = 1.6
    half = stair / 2 + POST_M / 2 + POST_BAY_CLEAR_M
    # A 7 m porch centred on the door: the middle post would stand in the stair's bay.
    posts = porch_posts(10.0, 7.0, 10.0, stair)
    assert all(abs(t - 10.0) >= half - 1e-9 for t in posts)
    assert min(posts) == pytest.approx(10.0 - 3.25) and max(posts) == pytest.approx(10.0 + 3.25)
    assert len(posts) == 3  # the middle post moved beside the bay, not dropped
    # A narrow porch (no middle post) keeps its two corner posts.
    assert porch_posts(5.0, 4.0, 5.0, stair) == pytest.approx([3.25, 6.75])
    # A door near a corner: the corner post moves out of the bay, staying on the deck.
    posts = porch_posts(10.0, 7.0, 13.0, stair)
    assert all(abs(t - 13.0) >= half - 1e-9 for t in posts)
    assert all(10.0 - 3.25 - 1e-9 <= t <= 10.0 + 3.25 + 1e-9 for t in posts)
    assert math.isclose(min(posts), 6.75)


def test_a_replaced_building_gets_a_drawn_and_colliding_skirt() -> None:
    from saearth.generate import buildings as gb
    from test_buildings_mesh import ORIGIN, SPACING, decided, make, slope_grid, square

    b = decided(make("osm:way/1", square(0, 0, 14), cls="church", tag="church"))[0]
    h = slope_grid()
    ring = sp.footprint_ring(7.0, 7.0, 0.0, {**DIMS, "width": 14.0, "depth": 14.0})
    plain = gb.build_building_meshes([b], h, SPACING, ORIGIN, replaced=frozenset({b.id}))
    assert not plain.tiles and not plain.collision
    _lo, hi = sp.relief(ring, h, GridSpec(SPACING, ORIGIN[0], ORIGIN[1], *h.shape))
    floor = hi + 0.5  # a floor over the ground all round: a skirt on every side
    skirted = gb.build_building_meshes(
        [b], h, SPACING, ORIGIN, replaced=frozenset({b.id}), skirts={b.id: (ring, floor)}
    )
    assert len(skirted.tiles) == 1 and len(skirted.collision) == 1
    mesh = next(iter(skirted.collision.values()))
    assert mesh.triangles.shape[0] >= 2 * 4 * math.ceil(14 / sp.SKIRT_STEP_M)
