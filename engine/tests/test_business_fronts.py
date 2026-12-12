"""Where a business's board and awning hang on its wall (``build.glue.bizfronts``)."""

from __future__ import annotations

import dataclasses
from types import SimpleNamespace
from typing import Any

import numpy as np
import pytest

from saearth.build.glue import bizfronts
from test_house_garages import make


def _awning_top(door_floor: float) -> float:
    """The top of the awning of a shop whose building's floor is at 12 m and whose
    door, on the street wall, is drawn with its floor at ``door_floor``."""
    b = dataclasses.replace(
        make("osm:way/1", 0.0, 0.0, 20.0, 10.0, "retail", "commercial"),
        eave_m=15.0,
        levels=5.0,
    )
    site = SimpleNamespace(
        building=b.id,
        pick_id="twenty_four_seven/osm:node/1",
        service="twenty_four_seven",
        look="svc_sign_247",
        rule=SimpleNamespace(sign="svc_sign_247", label=None, awning=(20, 120, 60)),
        style=SimpleNamespace(sign_w=4.0, awning=True),
    )
    plan = SimpleNamespace(sites=[site], exteriors=(), generated=(), fascia={})
    meshes = SimpleNamespace(
        standing=[SimpleNamespace(id=b.id, floor_z=12.0, eave_z=27.0, tile=3)],
        doors=[SimpleNamespace(building=b.id, x=10.0, y=0.0, floor=door_floor)],
    )
    fronts = {b.id: SimpleNamespace(direction=(0.0, -1.0))}
    looks = {"svc_sign_247": ("svc_sign_247", 2.0)}
    parts = bizfronts.front_parts(plan, [b], meshes, fronts, looks)  # type: ignore[no-untyped-call]
    assert 3 in parts and "1 boards" in plan.front_note
    (slope,) = plan.awning_collision[3]
    return float(np.asarray(slope)[:, 2].max())


def test_the_board_and_awning_follow_a_door_moved_down_to_the_ground() -> None:
    """On a slope a building's floor is at its highest ground and the street door is
    drawn lower, at the ground. The awning hangs over that door, not a storey or two
    above it; a door at the floor leaves the front where it was."""
    at_floor = _awning_top(12.0)
    assert 14.6 <= at_floor <= 16.5
    low = _awning_top(7.0)
    assert 9.6 <= low <= 11.5
    assert _awning_top(11.0) == at_floor  # a step down is not a moved door


def test_a_business_under_a_covered_walk_shows_its_board_above_it_and_no_awning() -> None:
    """A game shop in a plaza: its board hangs over its own unit's door, on the wall
    above the covered walk, and no awning is hung under the slab (docs/spikes/102)."""
    from saearth.generate._facademesh import SIGN_OVER_CANOPY_M, CanopyRun, UnitDoor

    b = dataclasses.replace(
        make("osm:way/2", 0.0, 0.0, 60.0, 30.0, "retail", "commercial"),
        eave_m=5.5,
        levels=1.0,
    )
    site = SimpleNamespace(
        building=b.id,
        pick_id="clothes_shop/osm:node/2",
        service="clothes_shop",
        look="svc_sign",
        rule=SimpleNamespace(sign="svc_sign", label=None, awning=(20, 120, 60)),
        style=SimpleNamespace(sign_w=4.0, awning=True),
    )

    def parts(
        canopies: list[CanopyRun], pick_doors: dict[str, UnitDoor] | None
    ) -> tuple[np.ndarray, SimpleNamespace]:
        plan = SimpleNamespace(sites=[site], exteriors=(), generated=(), fascia={})
        meshes = SimpleNamespace(
            standing=[SimpleNamespace(id=b.id, floor_z=10.0, eave_z=15.5, tile=3)],
            doors=[SimpleNamespace(building=b.id, x=30.0, y=0.0, floor=10.0)],
            canopies=canopies,
        )
        fronts = {b.id: SimpleNamespace(direction=(0.0, -1.0))}
        looks = {"svc_sign": ("svc_sign", 2.0)}
        out = bizfronts.front_parts(plan, [b], meshes, fronts, looks, pick_doors=pick_doors)  # type: ignore[no-untyped-call]
        board = np.vstack(out[3].positions[:6])  # the board's box comes first
        return board, plan

    run = CanopyRun(b.id, 0.0, 0.0, 1.0, 0.0, 0.0, 60.0, 10.0, 13.7, 14.15, 2.8, 16.7)
    unit = UnitDoor(b.id, 46.0, 0.0, 0.0, -1.0, 10.0, 4.0)
    board, plan = parts([run], {site.pick_id: unit})
    assert board[:, 2].min() >= 14.15 + SIGN_OVER_CANOPY_M - 1e-9
    assert board[:, 2].max() <= 16.7
    assert board[:, 0].mean() == np.float64(46.0)  # over the pick's own door
    assert -0.3 < board[:, 1].max() < 0.0  # on the wall's plane
    assert not plan.awning_collision
    # Without a canopy the front is as before: the board under the eave, an awning.
    board, plan = parts([], None)
    assert board[:, 2].max() < 15.5 and abs(board[:, 0].mean() - 30.0) < 1e-9
    assert len(plan.awning_collision[3]) == 1


def _place(pid: str, name: str, x: float, y: float, tags=(("shop", "x"),), confidence=None):  # type: ignore[no-untyped-def]
    return SimpleNamespace(
        record=SimpleNamespace(id=pid, name=name, tags=tags, confidence=confidence), x=x, y=y
    )


def test_other_businesses_counts_fronts_and_named_places_in_the_pick_building() -> None:
    """The stock exterior rule's count (spike 102): the other fronts in the building
    and the named places there that are not the pick's own."""
    alone = make("osm:way/1", 0.0, 0.0, 12.0, 10.0, "retail", "commercial")
    strip = make("osm:way/2", 40.0, 0.0, 60.0, 12.0, "retail", "commercial")

    def site(pick_id: str, building: str) -> SimpleNamespace:
        return SimpleNamespace(pick_id=pick_id, building=building)

    plan = SimpleNamespace(
        sites=[
            site("cluckin_bell/osm:node/1", alone.id),
            site("cluckin_bell/osm:node/2", strip.id),
            site("barber/osm:node/3", strip.id),
        ],
        site_sources={
            "cluckin_bell/osm:node/1": ("gers:a", "osm:node/1"),
            "cluckin_bell/osm:node/2": ("osm:node/2",),
            "barber/osm:node/3": ("osm:node/3",),
        },
        names={
            "cluckin_bell/osm:node/1": "Made-up Chicken",
            "cluckin_bell/osm:node/2": "Invented Wings",
        },
    )
    places = [
        # The pick's own place, from both sources, and a second spelling of its name.
        _place("osm:node/1", "Made-up Chicken", 5.0, 5.0),
        _place("gers:a", "Made-up Chicken Inc", 6.0, 5.0),
        _place("gers:b", "Made-up Chickan", 6.5, 5.0),
        # In the strip: the two fronts' own places and two other shops, one named twice.
        _place("osm:node/2", "Invented Wings", 45.0, 6.0),
        _place("osm:node/3", "Sample Cuts", 55.0, 6.0),
        _place("osm:node/4", "Third Wheel Tyres", 65.0, 6.0),
        _place("gers:c", "Third Wheel Tyres", 66.0, 6.0),
        _place("osm:node/5", "Plain Phones", 75.0, 6.0),
        # Not in any building.
        _place("osm:node/6", "Far Away", 300.0, 300.0),
    ]
    got = bizfronts.other_businesses(plan, places, [alone, strip])  # type: ignore[no-untyped-call]
    assert got == {
        "cluckin_bell/osm:node/1": 0,
        "cluckin_bell/osm:node/2": 3,
        "barber/osm:node/3": 3,
    }
    # Without the places only the other fronts count.
    assert bizfronts.other_businesses(plan, None, [alone, strip]) == {  # type: ignore[no-untyped-call]
        "cluckin_bell/osm:node/1": 0,
        "cluckin_bell/osm:node/2": 1,
        "barber/osm:node/3": 1,
    }


def test_name_boards_of_a_stock_garage_hang_on_the_garage_not_the_old_outline() -> None:
    """Spike 102: the business a stock garage set stands in for keeps its name board,
    on a wall of the set that is drawn. The check that must not fail: no board's anchor
    further than 0.5 m from the drawn footprint of its building."""
    from saearth.generate.spray_garages import SetModel, SprayPlacement, StockGarageSet
    from saearth.text import load_font_set
    from test_model_walls import join, wall

    # The business's mapped building, and the stock set placed with its door on the
    # street wall 9 m further east (the set is 10 x 16 m; frame: y into the garage).
    b = dataclasses.replace(
        make("osm:way/1", 0.0, 10.0, 24.0, 20.0, "retail", "commercial"), eave_m=4.0, levels=1.0
    )
    other = dataclasses.replace(
        make("osm:way/2", 0.0, 60.0, 24.0, 20.0, "retail", "commercial"), eave_m=4.0, levels=1.0
    )
    # The shed in the set frame: walls at x = -5 and 5, y = 0 and 16, a door opening
    # 5 m wide and 4 m high in the front wall; the door is a model of its own.
    shed = join(
        wall(-5, 0, -2.5, 0, 0, 6),
        wall(2.5, 0, 5, 0, 0, 6),
        wall(-2.5, 0, 2.5, 0, 4, 6),
        wall(5, 0, 5, 16, 0, 6),
        wall(5, 16, -5, 16, 0, 6),
        wall(-5, 16, -5, 0, 0, 6),
    )
    door = wall(-2.5, 0, 2.5, 0, 0, 4)
    stock = StockGarageSet(
        (SetModel("shed", 0.0, 0.0, 0.0, 0.0), SetModel("shed_door", 0.0, 0.0, 0.0, 0.0)),
        ((-4.0, 0.0), (4.0, 0.0), (-4.0, 15.0)),
        5.0,
        (-5.0, 5.0, 0.0, 16.0),
        8.0,
    )
    # Door at (38, 10) facing the street to the south (heading 180).
    g = SprayPlacement(
        "pay_n_spray/osm:way/1",
        "pay_n_spray",
        b.id,
        38.0,
        10.0,
        180.0,
        50.0,
        0.0,
        ((43.0, 10.0), (33.0, 10.0), (33.0, 26.0), (43.0, 26.0)),
        ((38.0, 4.0), (38.0, 26.0)),
        10.0,
    )
    drawn, note = bizfronts.drawn_models(  # type: ignore[no-untyped-call]
        None,
        stock,
        None,
        SimpleNamespace(door="shed_door"),
        (g,),
        None,
        None,
        {},
        {},
        gone=("osm:way/9",),
        meshes={"shed": shed, "shed_door": door},
    )
    assert drawn["osm:way/9"] is None and "1 garage sets" in note
    model = drawn[b.id]
    assert model.max_boards == 2 and model.door_xy == (38.0, 10.0)
    # The street wall first, then the two sides; the back is never tried.
    normals = [tuple(round(v, 6) + 0.0 for v in f.normal) for f in model.faces]
    assert normals[0] == (0.0, -1.0) and sorted(normals[1:]) == [(-1.0, 0.0), (1.0, 0.0)]
    meshes = SimpleNamespace(
        standing=[
            SimpleNamespace(id=b.id, floor_z=50.0, eave_z=54.0, tile=3),
            SimpleNamespace(id=other.id, floor_z=50.0, eave_z=54.0, tile=3),
        ],
        doors=[],
    )
    fronts = {
        b.id: SimpleNamespace(direction=(0.0, -1.0), setback_m=6.0, highway="primary"),
        other.id: SimpleNamespace(direction=(0.0, -1.0), setback_m=6.0, highway="primary"),
    }
    places = [
        _place("osm:way/1", "Made-up Body Shop", 12.0, 20.0, (("shop", "car_repair"),)),
        _place("osm:node/7", "Invented Bakery", 12.0, 70.0, (("shop", "bakery"),)),
    ]

    def plan(drawn_map: Any) -> Any:
        return bizfronts.plan_name_signs(  # type: ignore[no-untyped-call]
            places,
            [b, other],
            meshes,
            SimpleNamespace(fronts=fronts),
            "ne-us-small-town",
            load_font_set(),
            set(),
            drawn=drawn_map,
        )

    before = plan(None)
    after = plan(drawn)
    assert len(before.signs) == 2 and len(after.signs) == 2
    # Before: the board hangs on the outline that is not drawn, metres from the set.
    assert bizfronts.far_boards(before, drawn)  # type: ignore[no-untyped-call]
    # After: none is further than 0.5 m from the drawn footprint of its building.
    assert bizfronts.far_boards(after, drawn) == []  # type: ignore[no-untyped-call]
    board = next(s.board for s in after.signs if s.building == b.id)
    # Over the door on the street wall of the set: flat on y = 10, above the opening.
    assert board.out == pytest.approx((0.0, -1.0), abs=1e-9)
    assert board.centre[0] == pytest.approx(38.0, abs=0.06)
    assert board.centre[1] == pytest.approx(10.0 - 0.03 - board.depth, abs=1e-6)
    assert board.centre[2] - board.height / 2 >= 54.0 - 1e-6
    # The neighbour's board is where it was.
    assert [s.board for s in after.signs if s.building == other.id] == [
        s.board for s in before.signs if s.building == other.id
    ]
    # A replaced building with nothing known drawn (a removed outbuilding): no board.
    gone = plan({b.id: None})
    assert [s.building for s in gone.signs] == [other.id]
