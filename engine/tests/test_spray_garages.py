"""A stock garage set standing in at a garage pick. Synthetic set and map only."""

from __future__ import annotations

import pytest

from saearth.generate.spray_garages import StockGarageSet, place_garage_sets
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
