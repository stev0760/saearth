"""Mapped garages for safe houses (generate.house_garages): support facts and the box."""

from __future__ import annotations

import dataclasses

import numpy as np
import pytest

from saearth.generate.house_garages import WALL_M, find_garage
from saearth.generate.poi_doors import StreetIndex, building_at, buildings_index
from saearth.model.buildings import Building, point_in_ring, ring_centroid, signed_area
from test_restarts import street


def make(bid: str, x: float, y: float, w: float, h: float, tag: str, cls: str) -> Building:
    ring = np.array([(x, y), (x + w, y), (x + w, y + h), (x, y + h)], dtype=np.float64)
    if signed_area(ring) < 0:
        ring = ring[::-1].copy()
    return Building(
        id=bid,
        kind="building",
        outer=ring,
        holes=(),
        type_class=cls,
        building_tag=tag,
        area_m2=abs(signed_area(ring)),
        centroid=ring_centroid(ring),
    )


HOUSE = make("osm:way/1", -10, 15, 12, 10, "house", "house")


def support(buildings: list[Building], roads=None):  # type: ignore[no-untyped-def]
    grid = buildings_index(buildings)

    def at(x: float, y: float) -> str | None:
        hit = building_at(x, y, buildings, grid, 0.0)
        return None if hit is None else buildings[hit[0]].id

    streets = StreetIndex(street() if roads is None else roads)
    return find_garage(
        HOUSE, buildings, width=5.0, depth=6.5, road_near=streets.nearest, building_at=at
    )


def test_a_mapped_garage_beside_the_house_takes_the_box_inside_its_walls() -> None:
    garage = make("osm:way/2", 6, 12, 6.0, 8.0, "garage", "garage")
    fact = support([HOUSE, garage])
    assert fact.supported and fact.footprint == "osm:way/2" and fact.reason is None
    box = np.array(fact.box)
    for x, y in box:
        assert point_in_ring(x, y, garage.outer)
    # The open side (the first two corners) faces the street at y = 0.
    assert box[0][1] == box[1][1] == 12 + WALL_M
    # The box is the whole inside of the walls (6 x 8 m less the walls), not a box of
    # the stock size at one end: a car anywhere inside the garage is inside the box.
    assert np.allclose(np.linalg.norm(box[1] - box[0]), 6.0 - 2 * WALL_M)
    assert np.allclose(np.linalg.norm(box[3] - box[0]), 8.0 - 2 * WALL_M)


def test_a_deep_garage_is_one_box_from_front_to_back() -> None:
    """The owner's starter garage (2026-11-29) was 12.2 m deep and its box 6.5 m: a car
    parked at the back stuck out of the box, so the door never closed on it."""
    garage = make("osm:way/2", 6, 12, 5.6, 12.2, "garage", "garage")
    fact = support([HOUSE, garage])
    assert fact.supported
    box = np.array(fact.box)
    assert np.allclose(np.linalg.norm(box[1] - box[0]), 5.6 - 2 * WALL_M)
    assert np.allclose(np.linalg.norm(box[3] - box[0]), 12.2 - 2 * WALL_M)
    # Every corner of the inside, 5 cm in from the walls, is inside the box.
    ring = np.array([box[0], box[1], box[2], box[3]])
    (x0, y0), (x1, y1) = np.asarray(garage.outer).min(axis=0), np.asarray(garage.outer).max(axis=0)
    m = WALL_M + 0.05
    for x, y in ((x0 + m, y0 + m), (x1 - m, y0 + m), (x1 - m, y1 - m), (x0 + m, y1 - m)):
        assert point_in_ring(x, y, ring)


def test_a_small_garage_is_not_used_and_says_why() -> None:
    shed = make("osm:way/3", 6, 12, 3.0, 4.0, "garage", "garage")
    fact = support([HOUSE, shed])
    assert not fact.supported and fact.footprint == "osm:way/3"
    assert fact.reason is not None and "too small" in fact.reason


def test_the_garage_of_the_house_next_door_is_not_this_one() -> None:
    garage = make("osm:way/2", 20, 12, 6.0, 8.0, "garage", "garage")
    neighbour = make("osm:way/4", 28, 15, 10, 10, "house", "house")
    fact = support([HOUSE, garage, neighbour])
    assert not fact.supported and fact.reason == "the garage building is nearer another house"


def test_no_garage_no_road() -> None:
    assert support([HOUSE]).reason == "no garage or outbuilding beside the house"
    garage = make("osm:way/2", 6, 12, 6.0, 8.0, "garage", "garage")
    far_street = street(y=-300.0)
    fact = support([HOUSE, garage], far_street)
    assert not fact.supported and fact.reason == "no car access to its open side"


def test_a_small_outbuilding_beside_the_house_is_the_second_choice() -> None:
    shed = dataclasses.replace(
        make("gers:5", 6, 12, 6.0, 8.0, "yes", "unknown"), inferred_class="garage", machine=True
    )
    fact = support([HOUSE, shed])
    assert fact.supported and fact.kind == "outbuilding" and fact.footprint == "gers:5"
    # The walls are the footprint, open side on the street side (y = 12).
    xs = sorted(round(p[0], 3) for p in fact.shell)
    ys = sorted(round(p[1], 3) for p in fact.shell)
    assert xs == [6.0, 6.0, 12.0, 12.0] and ys == [12.0, 12.0, 20.0, 20.0]
    assert fact.shell[0][1] == fact.shell[1][1] == 12.0
    tagged = make("osm:way/2", -30, 12, 6.0, 8.0, "garage", "garage")
    both = support([HOUSE, shed, tagged])
    assert both.kind == "tagged" and both.footprint == "osm:way/2"
    big = dataclasses.replace(shed, outer=shed.outer * 2.0, area_m2=192.0)
    assert not support([HOUSE, big]).supported


def test_a_garage_belongs_to_the_house_whose_wall_is_nearest() -> None:
    """Measured to the outlines: a long house keeps the garage at its end even when a
    small house next door has its centre nearer."""
    long_house = make("osm:way/1", -40, 15, 46, 10, "house", "house")  # x -40..6
    garage = make("osm:way/2", 8, 12, 6.0, 8.0, "garage", "garage")  # 2 m from its end
    small = make("osm:way/4", 18, 15, 8, 8, "house", "house")  # 4 m away, centre nearer
    blds = [long_house, garage, small]
    grid = buildings_index(blds)

    def at(x: float, y: float) -> str | None:
        hit = building_at(x, y, blds, grid, 0.0)
        return None if hit is None else blds[hit[0]].id

    streets = StreetIndex(street())
    fact = find_garage(
        long_house, blds, width=5.0, depth=6.5, road_near=streets.nearest, building_at=at
    )
    assert fact.supported and fact.footprint == "osm:way/2"
    other = find_garage(
        small, blds, width=5.0, depth=6.5, road_near=streets.nearest, building_at=at
    )
    assert not other.supported and other.reason == "the garage building is nearer another house"


def _built_for(house: Building, others: list[Building]):  # type: ignore[no-untyped-def]
    from saearth.generate.house_garages import built_garage

    blds = [house, *others]
    grid = buildings_index(blds)

    def at(x: float, y: float) -> str | None:
        hit = building_at(x, y, blds, grid, 0.0)
        return None if hit is None else blds[hit[0]].id

    streets = StreetIndex(street())
    return built_garage(
        house, blds, width=5.0, depth=6.5, road_near=streets.nearest, building_at=at
    )


def test_a_detached_house_gets_a_garage_built_onto_it_with_a_driveway() -> None:
    house = make("osm:way/1", -6, 15, 12, 10, "house", "house")  # front wall 15 m from the road
    fact, garage = _built_for(house, [])
    assert fact.supported and fact.kind == "built_on" and garage is not None
    assert garage.id == "built-on:osm:way/1" and garage.type_class == "garage"
    # The box is inside the garage, its open side to the road (y = 0) ...
    for x, y in fact.box:
        assert point_in_ring(x, y, garage.outer)
    assert fact.box[0][1] < fact.box[3][1]
    # ... the garage touches the house's side, and the driveway runs to the road's edge.
    xs = [p[0] for p in fact.shell]
    assert min(xs) == pytest.approx(6.0, abs=0.01) or max(xs) == pytest.approx(-6.0, abs=0.01)
    ys = sorted(p[1] for p in fact.driveway)
    assert ys[0] == pytest.approx(4.0, abs=0.6)  # the edge of the 8 m road


def test_row_houses_and_a_crowded_lot_get_no_built_garage() -> None:
    house = make("osm:way/1", -6, 15, 12, 10, "house", "house")
    row = [make("osm:way/2", 6.5, 15, 12, 10, "house", "house")]  # 0.5 m away
    fact, garage = _built_for(house, row)
    assert not fact.supported and garage is None and "joined" in (fact.reason or "")
    flats = dataclasses.replace(house, type_class="apartments")
    assert not _built_for(flats, [])[0].supported
    crowded = [
        make("osm:way/3", 9, 12, 6, 12, "house", "house"),
        make("osm:way/4", -21, 12, 12, 12, "house", "house"),
    ]
    fact, _ = _built_for(house, crowded)
    assert not fact.supported and "free ground" in (fact.reason or "")


def test_a_guessed_garage_beside_a_house_with_its_own_garage_is_a_shed() -> None:
    """One garage door per safe house, the one a car can use (owner, 2026-12-05: a
    garage was built beside a starter house that already had a small outbuilding drawn
    as a garage)."""
    from saearth.build.glue import houses as glue
    from saearth.generate.buildings import rule_class
    from saearth.generate.house_garages import GarageSupport, as_spare, spare_garages

    def guess(bid: str, x: float, y: float, w: float, h: float) -> Building:
        return dataclasses.replace(
            make(bid, x, y, w, h, "yes", "unknown"), inferred_class="garage", machine=True
        )

    small = guess("gers:small", 4, 16, 4.0, 5.0)  # 20 m2: too small for the stock box
    mapped = make("osm:way/2", -30, 12, 6.0, 8.0, "garage", "garage")  # tagged: stays
    far = guess("gers:far", 60, 16, 4.0, 5.0)  # out of reach
    neighbour = make("osm:way/9", 30, 15, 12, 10, "house", "house")
    theirs = guess("gers:theirs", 24, 16, 4.0, 5.0)  # nearer the house next door
    everything = [HOUSE, small, mapped, far, neighbour, theirs]
    assert spare_garages(HOUSE, "built:1", everything) == ["gers:small"]
    # The house's real garage is never spare, a guessed one included.
    assert spare_garages(HOUSE, "gers:small", everything) == []
    shed = as_spare(small)
    assert rule_class(small) == "garage" and rule_class(shed) == "shed"
    assert shed.class_reason == "outbuilding of a safe house that has its own garage"
    # The build: only houses with a real garage count; the list comes back retyped.
    built = GarageSupport(True, "built:1", None, kind="built_beside")
    pad = GarageSupport(True, None, None, kind="pad")
    assert glue.spare_garages({HOUSE.id: built}, everything) == frozenset({"gers:small"})
    assert glue.spare_garages({HOUSE.id: pad}, everything) == frozenset()
    # Its wall style, chosen earlier in a build, loses the garage doors too.
    from saearth.generate.building_style import BuildingStyle

    door = BuildingStyle(
        "garage", "siding", None, "roof_shingle_grey", 1.0, (0.0, -1.0), "garage", 4.0
    )
    styles = {"gers:small": door, "osm:way/2": door}
    assert glue.without_garage_fronts(styles, frozenset({"gers:small", "gers:gone"})) == 1
    assert styles["gers:small"].front_kind == "none" and styles["osm:way/2"].front_kind == "garage"
    assert styles["gers:small"].facade == "siding"
    after = glue.with_spare_garages(everything, frozenset({"gers:small"}))
    assert [rule_class(b) for b in after if b.id == "gers:small"] == ["shed"]
    assert [b for b in after if b.id != "gers:small"] == [
        b for b in everything if b.id != "gers:small"
    ]


def test_a_garage_keeps_clear_of_the_way_from_the_door_to_the_road() -> None:
    """Owner, 2026-12-05: "the added garage is partially blocking the steps". An
    outbuilding that stands beside the door walk is not the house's garage."""
    from saearth.generate.house_garages import DOOR_BLOCKED, blocks_door

    streets = StreetIndex(street())
    # The outbuilding of the test above stands at x 6..12, y 12..20, beside the house
    # (x -10..2). A door whose way to the street (along y = 0) passes 1.5 m from its
    # wall is blocked by it; one 8 m away is not.
    door = (4.5, 13.0)
    walls = [(6.0, 12.0), (12.0, 12.0), (12.0, 20.0), (6.0, 20.0)]
    assert blocks_door(walls, door, streets.nearest)
    assert not blocks_door(walls, (-4.0, 15.0), streets.nearest)
    assert not blocks_door(walls, None, streets.nearest)
    shed = dataclasses.replace(
        make("gers:5", 6, 12, 6.0, 8.0, "yes", "unknown"), inferred_class="garage", machine=True
    )
    buildings = [HOUSE, shed]
    grid = buildings_index(buildings)

    def at(x: float, y: float) -> str | None:
        hit = building_at(x, y, buildings, grid, 0.0)
        return None if hit is None else buildings[hit[0]].id

    kw = dict(width=5.0, depth=6.5, road_near=streets.nearest, building_at=at)
    assert find_garage(HOUSE, buildings, **kw).supported  # type: ignore[arg-type]
    blocked = find_garage(HOUSE, buildings, door=door, **kw)  # type: ignore[arg-type]
    assert not blocked.supported and blocked.reason == DOOR_BLOCKED


def test_a_built_garage_takes_the_place_of_a_small_outbuilding_beside_the_house() -> None:
    """Owner, 2026-12-05: the garage "would be much better just replacing that
    outbuilding to the side"."""
    from saearth.build.glue import houses as glue
    from saearth.generate.house_garages import built_garage, own_outbuildings

    small = dataclasses.replace(
        make("gers:small", 12, 6, 4.0, 5.0, "yes", "unknown"), inferred_class="garage", machine=True
    )
    buildings = [HOUSE, small]
    grid = buildings_index(buildings)
    streets = StreetIndex(street())

    def at(x: float, y: float) -> str | None:
        hit = building_at(x, y, buildings, grid, 0.0)
        return None if hit is None else buildings[hit[0]].id

    assert [b.id for b in own_outbuildings(HOUSE, buildings)] == ["gers:small"]
    kw = dict(width=5.0, depth=6.5, road_near=streets.nearest, building_at=at)
    fact, garage = built_garage(HOUSE, buildings, replaceable=[small], door=(-4.0, 15.0), **kw)  # type: ignore[arg-type]
    assert fact.supported and garage is not None, fact.reason
    assert fact.kind == "built_beside" and fact.replaces == "gers:small"
    # It stands where the outbuilding stood (its centre is inside the garage's walls).
    assert point_in_ring(*small.centroid, np.array(fact.shell))
    assert fact.driveway
    assert glue.replaced_outbuildings({HOUSE.id: fact}) == frozenset({"gers:small"})
    # Without an outbuilding the garage goes onto or beside the house, as before.
    plain, _ = built_garage(HOUSE, [HOUSE], **kw)  # type: ignore[arg-type]
    assert plain.supported and plain.replaces is None and plain.kind == "built_on"


def test_a_small_building_beside_a_safe_house_is_its_outbuilding_whatever_it_was_typed() -> None:
    """A preset for a town of small houses guesses no outbuildings (east-africa-town):
    the safe houses there keep the garages the default typing would have given them."""
    from saearth.generate.house_garages import house_outbuilding, own_outbuildings

    def small(bid: str, x: float, y: float, w: float, h: float, cls: str = "house") -> Building:
        return dataclasses.replace(
            make(bid, x, y, w, h, "yes", "unknown"), inferred_class=cls, machine=True
        )

    beside = small("gers:5", 6, 12, 6.0, 8.0)  # 48 m2 beside the 120 m2 house
    assert house_outbuilding(beside, HOUSE)
    assert not house_outbuilding(small("gers:6", 6, 12, 9.0, 8.0), HOUSE)  # 72 m2: a house
    assert not house_outbuilding(small("gers:7", 40, 12, 6.0, 8.0), HOUSE)  # 38 m away
    assert not house_outbuilding(make("osm:way/3", 6, 12, 6.0, 8.0, "house", "house"), HOUSE)
    fact = support([HOUSE, beside])
    assert fact.supported and fact.kind == "outbuilding" and fact.footprint == "gers:5"
    assert [b.id for b in own_outbuildings(HOUSE, [HOUSE, beside])] == ["gers:5"]
