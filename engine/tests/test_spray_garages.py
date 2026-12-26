"""A stock garage set standing in at a garage pick. Synthetic set and map only."""

from __future__ import annotations

import numpy as np
import pytest

from saearth.generate._roadgrade import GridSpec, sample_triangles
from saearth.generate.forecourts import Forecourt, grade_nodes
from saearth.generate.spray_garages import (
    SprayPlacement,
    StockGarageSet,
    door_steps,
    level_pads,
    place_garage_sets,
    too_steep,
)
from test_restarts import flat, make, pick, street

# A made-up garage: an 8 x 15 m box at (100, 200) whose door side faces south (y min);
# a shed in the middle, a door model on the south side.
BOX = (100.0, 200.0, 10.0, 108.0, 200.0, 100.0, 215.0, 16.0)
PLACEMENTS = [
    ("shed", 104.0, 207.5, 10.4, 0.0),
    ("door", 104.0, 199.9, 11.5, 270.0),
]
BBOXES = {"shed": (-5.0, -8.0, -0.4, 5.0, 8.0, 6.8), "door": (-0.1, -2.2, -1.9, 0.1, 2.2, 1.9)}


def stock() -> StockGarageSet:
    return StockGarageSet.from_placements(BOX, PLACEMENTS, BBOXES, "door")


def test_set_frame_from_the_door_side() -> None:
    s = stock()
    by = {m.name: m for m in s.models}
    assert (by["door"].x, by["door"].y) == pytest.approx((0.0, -0.1))
    assert (by["shed"].x, by["shed"].y, by["shed"].z) == pytest.approx((0.0, 7.5, 0.4))
    assert by["door"].heading_deg == pytest.approx(270.0)
    assert s.door_width == pytest.approx(8.0) and s.box_height == pytest.approx(6.0)
    xmin, xmax, ymin, ymax = s.footprint
    assert (xmin, xmax, ymin, ymax) == pytest.approx((-5.0, 5.0, -0.5, 15.5))


def test_door_on_the_other_side_turns_the_frame() -> None:
    placements = [("shed", 104.0, 207.5, 10.4, 0.0), ("door", 104.0, 215.1, 11.5, 90.0)]
    s = StockGarageSet.from_placements(BOX, placements, BBOXES, "door")
    by = {m.name: m for m in s.models}
    assert (by["door"].x, by["door"].y) == pytest.approx((0.0, -0.1))
    assert by["door"].heading_deg == pytest.approx(270.0)
    assert by["shed"].heading_deg == pytest.approx(180.0)


def test_set_replaces_the_pick_facing_the_street() -> None:
    # Footprint north of the street, front wall at y = 20 (street centre y = 0).
    b = make("shop", -8, 20, 16, 20)
    placed, unplaced = place_garage_sets(
        [pick("pay_n_spray", "shop", 0, 30, "shop")], stock(), [b], street(), flat
    )
    assert unplaced == ()
    (g,) = placed
    assert g.building == "shop" and g.shift_m == 0.0
    assert (g.x, g.y) == pytest.approx((0.0, 20.0))
    assert g.heading_deg == pytest.approx(180.0)
    # The shed stands inside the lot, the door on the front wall, facing south.
    assert g.to_world(0.0, 7.5) == pytest.approx((0.0, 27.5))
    assert g.to_world(0.0, -0.1) == pytest.approx((0.0, 19.9))
    assert g.model_heading(270.0) == pytest.approx(270.0)
    assert g.floor_z == pytest.approx(flat(0.0, 20.0))
    (_, sy), (_, by) = g.approach
    assert sy == pytest.approx(4.0) and by == pytest.approx(35.5)


def test_neighbour_shifts_then_blocks() -> None:
    b = make("shop", -8, 20, 16, 20)
    # A neighbour 4 m to the east of the centre line: the set slides west.
    east = make("east", 4.5, 20, 10, 20)
    placed, _ = place_garage_sets(
        [pick("pay_n_spray", "shop", 0, 30, "shop")], stock(), [b, east], street(), flat
    )
    (g,) = placed
    assert g.shift_m != 0.0
    assert max(x for x, _ in g.footprint) <= 4.5 - 0.5 + 1e-6
    # Neighbours on both sides close enough: no room, the pick is listed.
    west = make("west", -14.5, 20, 10, 20)
    east2 = make("east2", 1.0, 20, 10, 20)
    placed, unplaced = place_garage_sets(
        [pick("pay_n_spray", "shop", 0, 30, "shop")], stock(), [b, west, east2], street(), flat
    )
    assert placed == () and unplaced[0][0] == "pay_n_spray/shop"


def test_short_forecourt_and_other_services() -> None:
    b = make("tight", -8, 6.5, 16, 20)  # front wall 2.5 m from the carriageway edge
    placed, unplaced = place_garage_sets(
        [pick("pay_n_spray", "tight", 0, 15, "tight"), pick("gym", "x", 0, 15, None)],
        stock(),
        [b],
        street(),
        flat,
    )
    assert placed == ()
    assert len(unplaced) == 1 and "between the street and the front" in unplaced[0][1]


def test_pick_with_no_footprint_takes_the_set_on_open_ground() -> None:
    """A pick on an empty lot beside the street (no mapped building): the set stands
    there facing the street and replaces nothing (the owner's report 70)."""
    placed, unplaced = place_garage_sets(
        [pick("pay_n_spray", "lot", 0, 25, None)], stock(), [], street(), flat
    )
    assert unplaced == ()
    (g,) = placed
    assert g.building is None
    # The door side faces the street to the south.
    assert g.heading_deg == pytest.approx(180.0)
    assert min(y for _, y in g.footprint) > 4.0


def test_a_building_far_larger_than_the_set_is_not_replaced() -> None:
    """A garage pick inside a supermarket-sized footprint keeps the building: the set
    does not stand in for it (docs/spikes/50: a 21,653 m2 strip of shops vanished behind
    a 164 m2 stock body shop and its name boards floated in the air)."""
    from saearth.generate.spray_garages import REPLACE_MAX_FACTOR

    s = stock()
    xmin, xmax, ymin, ymax = s.footprint
    set_area = (xmax - xmin) * (ymax - ymin)
    big = make("mall", -60, 20, 120, 60)  # 7,200 m2, 45 times the set
    assert big.area_m2 > REPLACE_MAX_FACTOR * set_area
    placed, unplaced = place_garage_sets(
        [pick("pay_n_spray", "mall", 0, 30, "mall")], s, [big], street(), flat
    )
    assert placed == ()
    ((pid, why),) = unplaced
    assert pid == "pay_n_spray/mall" and "times the stock garage" in why
    # Just under the limit the set still replaces it, as before.
    side = (REPLACE_MAX_FACTOR * set_area) ** 0.5 * 0.95
    shop = make("shop", -side / 2, 20, side, side)
    placed, unplaced = place_garage_sets(
        [pick("pay_n_spray", "shop", 0, 30, "shop")], s, [shop], street(), flat
    )
    assert unplaced == () and placed[0].building == "shop"


# The ground at a placed set (docs/spikes/79): Lock Haven's Flemington garage stood
# 0.96 m above the ground at its door. The ground there falls across the door side,
# the grid nodes are 12.5 m apart, and only the one node inside the outline was levelled.

SPACING_M = 12.5


def cross_slope(rise_per_m: float = 0.13) -> tuple[np.ndarray, GridSpec]:
    """A 9 x 9 grid that rises northward by ``rise_per_m``."""
    spec = GridSpec(SPACING_M, 0.0, 0.0, 9, 9)
    ys = np.arange(9) * SPACING_M
    heights = np.repeat((100.0 + rise_per_m * (ys - 50.0))[:, None], 9, axis=1)
    return heights, spec


def placed_set(heights: np.ndarray, spec: GridSpec) -> SprayPlacement:
    """A set 8.5 m wide and 16 m deep with its door at (37, 41.9) facing west (heading
    90), floor at the ground there, as ``place_garage_sets`` gives it."""
    x, y = 37.0, 41.9
    floor = float(sample_triangles(heights, spec, np.array([x]), np.array([y]))[0])
    return SprayPlacement(
        "pay_n_spray/test",
        "pay_n_spray",
        "b1",
        x,
        y,
        90.0,
        floor,
        0.0,
        ((37.0, 37.65), (53.0, 37.65), (53.0, 46.15), (37.0, 46.15)),
        ((14.0, 41.9), (53.0, 41.9)),
        8.5,
    )


def test_levelling_only_inside_the_outline_leaves_a_step_at_the_door() -> None:
    heights, spec = cross_slope()
    g = placed_set(heights, spec)
    # The rule before 0.7.9: the nodes inside the outline (plus 1.5 m) only.
    for r in range(spec.rows):
        for c in range(spec.cols):
            x, y = c * SPACING_M, r * SPACING_M
            if 35.5 <= x <= 54.5 and 36.15 <= y <= 47.65:
                heights[r, c] = g.floor_z
    ((_, step),) = door_steps(heights, spec, [g])
    assert step > 0.5


def test_whole_cells_under_the_set_and_its_door_are_levelled() -> None:
    heights, spec = cross_slope()
    g = placed_set(heights, spec)
    pads = level_pads(heights, spec, [g])
    assert pads.changed > 2 and pads.kept == 0
    assert door_steps(heights, spec, [g]) == ()
    # Inside the set the ground lies at the floor too.
    inside = np.array([[40.0, 39.0], [50.0, 45.0], [45.0, 41.9]])
    z = sample_triangles(heights, spec, inside[:, 0], inside[:, 1])
    assert np.allclose(z, g.floor_z)


def test_a_forecourt_graded_after_the_pad_keeps_the_door_level() -> None:
    heights, spec = cross_slope()
    g = placed_set(heights, spec)
    pads = level_pads(heights, spec, [g])
    court = Forecourt(
        g.pick_id,
        g.service,
        (g.x, g.y),
        (-1.0, 0.0),
        np.array([[27.0, 47.9], [27.0, 35.9], [37.0, 35.9], [37.0, 47.9]]),
        np.array([[14.0, 44.9], [14.0, 38.9], [27.0, 38.9], [27.0, 44.9]]),
        23.0,
        10.0,
        12.0,
        6.0,
    )

    def keep(x: float, y: float) -> bool:
        return (round(y / SPACING_M), round(x / SPACING_M)) in pads.nodes

    grade_nodes(heights, SPACING_M, (0.0, 0.0), court, g.floor_z, g.floor_z - 1.3, keep=keep)
    assert door_steps(heights, spec, [g]) == ()


def test_a_set_on_ground_too_steep_to_level_is_not_used() -> None:
    heights, spec = cross_slope(0.4)
    g = placed_set(heights, spec)
    kept, out = too_steep(heights, spec, [g])
    assert kept == ()
    ((pick_id, reason),) = out
    assert pick_id == g.pick_id and "rises" in reason and "limit 3 m" in reason
    flat_heights, flat_spec = cross_slope(0.0)
    assert too_steep(flat_heights, flat_spec, [placed_set(flat_heights, flat_spec)])[1] == ()


def test_the_set_stands_on_the_build_s_decided_front() -> None:
    """With the build's decided fronts the set's door is on the front the business's
    facade would be on (here the side street to the east, not the nearest street to the
    south); a decided front with no carriageway straight out of it (a car park side)
    has no approach to drive, and the set is not placed there."""
    from saearth.generate.building_class import Front
    from test_restarts import two_streets

    b = make("shop", -8, 20, 16, 20)  # centre (0, 30): the south street is nearest
    p = pick("pay_n_spray", "shop", 0, 30, "shop")
    roads = two_streets(40.0)
    (plain,), _ = place_garage_sets([p], stock(), [b], roads, flat)
    assert plain.heading_deg == pytest.approx(180.0)
    side = {"shop": Front((1.0, 0.0), 28.0, "residential", "e2", 1)}
    (g,), unplaced = place_garage_sets([p], stock(), [b], roads, flat, fronts=side)
    assert unplaced == ()
    assert g.heading_deg == pytest.approx(270.0) and g.x == pytest.approx(8.0)
    lot = {"shop": Front((0.0, 1.0), 0.5, "parking", "parking", 0)}
    placed, unplaced = place_garage_sets([p], stock(), [b], roads, flat, fronts=lot)
    assert placed == () and unplaced == (
        ("pay_n_spray/shop", "no street straight out of its front"),
    )
