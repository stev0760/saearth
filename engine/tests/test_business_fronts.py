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
