"""Parked vehicles, restart points and teleport places keep clear of drawn solid things
(owner's play test of Cork, reports 175, 180, 181, and the Jinka Pay 'n' Spray place).
Synthetic data only."""

from __future__ import annotations

import dataclasses
import math
from types import SimpleNamespace

import numpy as np
import pytest

from saearth.build.glue import clearglue, services
from saearth.generate import clearance as cl
from saearth.generate.garagepads import bay_shell
from saearth.generate.restarts import KERB_M, plan_restarts
from saearth.generate.shop_doors import GaragePlan
from saearth.scm.minimal import CarGenerator
from test_restarts import START, flat, make, pick, street


def rect(x0: float, y0: float, x1: float, y1: float) -> np.ndarray:
    return np.array([[x0, y0], [x1, y0], [x1, y1], [x0, y1]], dtype=np.float64)


def stairs(x0: float, y0: float, x1: float, y1: float, z_low: float, z_high: float):  # type: ignore[no-untyped-def]
    """A fake streetscape with one stair: two triangles over the rectangle, sloping
    from ``z_low`` at y0 to ``z_high`` at y1, look role ``steps``."""
    pos = np.array(
        [[x0, y0, z_low], [x1, y0, z_low], [x1, y1, z_high], [x0, y1, z_high]], dtype=np.float64
    )
    tile = SimpleNamespace(
        positions=pos,
        triangles=np.array([[0, 1, 2], [0, 2, 3]], dtype=np.int64),
        face_looks=np.array([3, 3], dtype=np.uint8),
    )
    return SimpleNamespace(
        structures=SimpleNamespace(
            look_names=("walk", "sidewalk", "kerb", "steps", "rail"), tiles={0: tile}
        )
    )


def zero(x, y):  # type: ignore[no-untyped-def]
    return np.zeros(np.shape(x))


# --- the index ---------------------------------------------------------------------------


def test_point_inside_near_and_clear_of_a_building() -> None:
    idx = cl.SolidIndex([cl.Solid("building", "b1", (rect(0, 0, 10, 10),))])
    kinds = cl.SOLIDS_FOR[cl.RESTART]
    inside = idx.first_hit([5.0], [5.0], 0.0, kinds)
    assert inside is not None and inside.id == "b1"
    assert idx.first_hit([10.3], [5.0], 0.0, kinds) is None
    near = idx.first_hit([10.3], [5.0], cl.POINT_CLEAR_M, kinds)
    assert near is not None and near.id == "b1"
    assert idx.clear(10.6, 5.0, cl.POINT_CLEAR_M, kinds)


def test_kinds_order_and_roof_counts_only_for_places() -> None:
    roof = cl.Solid("roof", "canopy", (rect(0, 0, 10, 10),))
    idx = cl.SolidIndex([roof])
    assert idx.clear(5.0, 5.0, cl.POINT_CLEAR_M, cl.SOLIDS_FOR[cl.RESTART])
    assert idx.clear(5.0, 5.0, cl.VEHICLE_CLEAR_M, cl.SOLIDS_FOR[cl.VEHICLE])
    assert not idx.clear(5.0, 5.0, cl.POINT_CLEAR_M, cl.SOLIDS_FOR[cl.PLACE])


def test_pier_decks_count_for_vehicles_not_places() -> None:
    deck = cl.pier_solids([SimpleNamespace(x0=0.0, y0=0.0, x1=4.0, y1=30.0)])
    idx = cl.SolidIndex(deck)
    assert not idx.clear(2.0, 10.0, cl.VEHICLE_CLEAR_M, cl.SOLIDS_FOR[cl.VEHICLE])
    assert idx.clear(2.0, 10.0, cl.POINT_CLEAR_M, cl.SOLIDS_FOR[cl.PLACE])


def test_stair_triangles_keep_only_parts_standing_over_the_ground() -> None:
    low = cl.stair_triangles(stairs(0, 0, 2, 1, 0.0, 0.17).structures, zero)
    high = cl.stair_triangles(stairs(0, 0, 2, 4, 0.0, 2.2).structures, zero)
    assert len(low) == 0  # one step up to a door is walked over
    assert len(high) == 2
    idx = cl.SolidIndex([], [high])
    hit = idx.first_hit([1.0], [2.0], 0.0, cl.SOLIDS_FOR[cl.RESTART])
    assert hit is not None and hit.kind == "stair"
    assert idx.clear(1.0, 5.0, cl.POINT_CLEAR_M, cl.SOLIDS_FOR[cl.RESTART])
    assert not idx.clear(1.0, 4.3, cl.POINT_CLEAR_M, cl.SOLIDS_FOR[cl.RESTART])


def test_low_fences_are_not_walls() -> None:
    runs = [
        SimpleNamespace(
            id="f1", points=np.array([[0.0, 0.0], [10.0, 0.0]]), height_m=0.3, thick_m=0.1
        ),
        SimpleNamespace(
            id="w1", points=np.array([[0.0, 5.0], [10.0, 5.0]]), height_m=1.6, thick_m=0.3
        ),
    ]
    idx = cl.SolidIndex(cl.wall_solids(runs))
    kinds = cl.SOLIDS_FOR[cl.RESTART]
    assert idx.clear(5.0, 0.0, cl.POINT_CLEAR_M, kinds)
    assert not idx.clear(5.0, 5.0, cl.POINT_CLEAR_M, kinds)
    assert not idx.clear(5.0, 5.5, cl.POINT_CLEAR_M, kinds)


def test_clear_spot_finds_the_nearest_clear_point_and_is_deterministic() -> None:
    idx = cl.SolidIndex([cl.Solid("building", "b1", (rect(0, 0, 10, 10),))])
    a = cl.clear_spot(idx, 9.0, 5.0, cl.PLACE, reach_m=10.0)
    b = cl.clear_spot(idx, 9.0, 5.0, cl.PLACE, reach_m=10.0)
    assert a == b and a is not None
    assert idx.clear(a[0], a[1], cl.POINT_CLEAR_M, cl.SOLIDS_FOR[cl.PLACE])
    assert math.hypot(a[0] - 9.0, a[1] - 5.0) <= 1.5 + 1e-6  # out through the near wall
    assert cl.clear_spot(idx, 5.0, 5.0, cl.PLACE, reach_m=1.0) is None


# --- PT-5: a parked car never stands in a garage -----------------------------------------


def test_a_car_whose_box_reaches_into_a_bay_is_a_clash_and_is_dropped() -> None:
    # A bay 6 m wide on x 0..6, the car's centre 1.5 m outside its side wall: the
    # centre is clear, the box (2.6 m half length along x) is not.
    bay = cl.garage_solid("garage", "bay:pay_n_spray/x", [(0, 0), (6, 0), (6, 8), (0, 8)])
    idx = cl.SolidIndex([bay])
    car = CarGenerator(-1.5, 4.0, 1.0, -90.0, -1)  # nose along +X (game angle -90)
    assert idx.clear(-1.5, 4.0, cl.VEHICLE_CLEAR_M, cl.SOLIDS_FOR[cl.VEHICLE])
    clash = cl.check(clearglue.car_spot(car, "dealer/1", {}), idx)
    assert clash is not None and clash.solid_kind == "garage" and clash.inside
    far = CarGenerator(-4.0, 4.0, 1.0, -90.0, -1)
    kept, labels, dropped = clearglue.keep_cars_clear([car, far], ["a", "b"], idx, {})
    assert kept == [far] and labels == ["b"] and [c.spot.id for c in dropped] == ["a"]


def test_parking_sees_the_garages_the_build_adds() -> None:
    from saearth.build.pipeline import _with_built_garages

    @dataclasses.dataclass(frozen=True)
    class BuildingSet:
        buildings: tuple  # type: ignore[type-arg]

    mapped = make("osm:way/1", 0, 0, 10, 10)
    bay = dataclasses.replace(make("built-bay:pay_n_spray/x", 10, 0, 6, 8), type_class="garage")
    other = make("osm:way/2", 30, 0, 5, 5)  # in the build's list, not a garage
    out = _with_built_garages(BuildingSet((mapped,)), [mapped, bay, other])
    assert [b.id for b in out.buildings] == ["osm:way/1", "built-bay:pay_n_spray/x"]
    assert _with_built_garages(None, [bay]) is None


# --- PT-6: a restart point never stands in a stair ---------------------------------------


def _station_with_steps() -> tuple:  # type: ignore[type-arg]
    # A station north of the street (front wall at y = 20, street at y = 0, 8 m wide):
    # a door stair 3 m wide runs 4 m out of the front wall, rising 2.2 m to the door.
    b = make("osm:way/1", -10, 20, 20, 15)
    scape = stairs(-1.5, 16.0, 1.5, 20.0, 2.2, 0.0)
    return b, scape


def test_without_solids_the_restart_point_stands_in_the_door_stair() -> None:
    b, scape = _station_with_steps()
    idx = clearglue.solid_index([b], scape=scape, ground=zero)
    plan = plan_restarts(
        [pick("police", "osm:way/1", 0, 27, "osm:way/1")], [b], street(), flat, START
    )
    s = plan.police[0]
    assert not idx.clear(s.x, s.y, cl.RESTART_CLEAR_M, cl.SOLIDS_FOR[cl.RESTART])


def test_the_restart_point_moves_past_the_stair_onto_clear_ground() -> None:
    b, scape = _station_with_steps()
    idx = clearglue.solid_index([b], scape=scape, ground=zero)
    plan = plan_restarts(
        [pick("police", "osm:way/1", 0, 27, "osm:way/1")], [b], street(), flat, START, solids=idx
    )
    s = plan.police[0]
    assert idx.clear(s.x, s.y, cl.RESTART_CLEAR_M, cl.SOLIDS_FOR[cl.RESTART])
    assert s.y >= 4.0 + KERB_M - 1e-6  # off the carriageway (half width 4 m)
    assert s.y < 20.0  # in front of the building
    assert s.heading_deg == pytest.approx(180.0)  # still facing the street
    assert any("drawn solid" in n for n in plan.notes)
    # Clear points are left where they were.
    plain = plan_restarts(
        [pick("police", "osm:way/1", 0, 27, "osm:way/1")],
        [b],
        street(),
        flat,
        START,
        solids=clearglue.solid_index([b]),
    )
    before = plan_restarts(
        [pick("police", "osm:way/1", 0, 27, "osm:way/1")], [b], street(), flat, START
    )
    assert plain.police == before.police


# --- the place of a bay is its apron -----------------------------------------------------


def _bay() -> GaragePlan:
    # Door side along y = 10 (x 0..5), the box 8 m deep behind it (towards y = 18).
    return GaragePlan(
        "pay_n_spray/osm:way/9",
        "pay_n_spray",
        5,
        (0.0, 10.0, 0.0),
        (5.0, 10.0),
        (0.0, 18.0, 4.0),
        "saeg000",
    )


def test_a_bay_place_stands_on_its_apron_facing_the_door() -> None:
    g = _bay()
    (line,) = services.shop_places([], [g])
    name, x, y, z, face = line.split()
    assert name == "pay_n_spray_0" and z == "ground"
    assert float(x) == pytest.approx(2.5)
    assert float(y) == pytest.approx(10.0 - cl.APRON_M)
    assert float(face) % 360 == pytest.approx(0.0)  # facing north, into the door
    shell = cl.garage_solid("garage", "bay", bay_shell(g))
    idx = cl.SolidIndex([shell])
    assert idx.clear(float(x), float(y), cl.POINT_CLEAR_M, cl.SOLIDS_FOR[cl.PLACE])


def test_a_place_inside_a_garage_moves_to_the_apron() -> None:
    g = _bay()
    idx = cl.SolidIndex([cl.garage_solid("garage", "bay", bay_shell(g))])
    lines = [
        "# comment",
        "house_garage_x 2.5 14.0 ground",
        "fixed 2.5 14.0 30.0",
        "mine 2.5 14.0 ground",
    ]
    out, notes = clearglue.keep_places_clear(lines, idx, skip=["mine"])
    assert out[0] == "# comment"
    _name, x, y, z = out[1].split()
    assert z == "ground"
    assert (float(x), float(y)) == pytest.approx((2.5, 10.0 - cl.APRON_M))
    assert out[2] == lines[2]  # a given height is left alone
    assert out[3] == lines[3]  # the owner's pinned place stays
    assert len(notes) == 1


def test_a_place_inside_a_building_moves_to_clear_ground() -> None:
    idx = cl.SolidIndex([cl.Solid("building", "b1", (rect(0, 0, 10, 10),))])
    out, notes = clearglue.keep_places_clear(["kit_x 9.0 5.0 ground 90"], idx)
    _name, x, y, z, h = out[0].split()
    assert idx.clear(float(x), float(y), cl.POINT_CLEAR_M, cl.SOLIDS_FOR[cl.PLACE])
    assert (z, h) == ("ground", "90")
    assert "moved" in notes[0]


def test_the_audit_counts_clashes_by_spot_and_solid() -> None:
    idx = cl.SolidIndex([cl.Solid("building", "b1", (rect(0, 0, 10, 10),))])
    spots = [
        cl.Spot(cl.PLACE, "in", 5.0, 5.0),
        cl.Spot(cl.PLACE, "near", 10.2, 5.0),
        cl.Spot(cl.PLACE, "out", 20.0, 5.0),
        cl.Spot(cl.RESTART, "r", 20.0, 5.0),
    ]
    clashes = cl.audit(spots, idx)
    assert [(c.spot.id, c.inside) for c in clashes] == [("in", True), ("near", False)]
    assert cl.tally(spots, clashes) == {
        "restart": {"checked": 1},
        "place": {"checked": 3, "building": 2},
    }
