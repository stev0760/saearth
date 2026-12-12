"""Where a business's board and awning hang on its wall (``build.glue.bizfronts``)."""

from __future__ import annotations

import dataclasses
from types import SimpleNamespace

import numpy as np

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
