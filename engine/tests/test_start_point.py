"""The new-game start (docs/spikes/54, fault 4)."""

from __future__ import annotations

import dataclasses
import math
from types import SimpleNamespace

import numpy as np

from saearth.generate.start_point import SIDE_M, choose_start, inside_any
from test_restarts import make, street


def flat(x: float, y: float) -> float:
    return 100.0


def test_starter_house_wins() -> None:
    house = SimpleNamespace(id="sh1", exit=(310.0, -40.0, 101.5), heading_deg=90.0)
    sp = choose_start(
        starter=house,
        roads=street().edges,
        footprints=[],
        water=[],
        keep_out=[],
        ground=flat,
    )
    assert (sp.x, sp.y, sp.z, sp.heading_deg, sp.how) == (
        310.0,
        -40.0,
        101.5,
        90.0,
        "starter house",
    )


def test_centre_inside_a_building_moves_to_the_road_side() -> None:
    # The Kiruna case: a 100 x 100 m building over the centre, a street along y = 60.
    big = make("hotel", -50.0, -50.0, 100.0, 100.0)
    sp = choose_start(
        starter=None,
        roads=street(y=60.0, width=8.0).edges,
        footprints=[big.outer],
        water=[],
        keep_out=[],
        ground=flat,
    )
    assert sp.how == "road side"
    assert not inside_any(sp.x, sp.y, [big.outer])
    # On the side towards the centre, just beyond the carriageway edge.
    assert math.isclose(sp.y, 60.0 - 4.0 - SIDE_M, abs_tol=1e-6)
    # Faces the road (north, heading 0).
    assert math.isclose(sp.heading_deg % 360.0, 0.0, abs_tol=1e-6)


def test_water_and_keep_out_push_the_start_along() -> None:
    roads = street(y=0.0, width=8.0).edges
    base = choose_start(
        starter=None, roads=roads, footprints=[], water=[], keep_out=[], ground=flat
    )
    assert abs(base.x) < 5.0
    wet = choose_start(
        starter=None,
        roads=roads,
        footprints=[],
        water=[(-20.0, -20.0, 20.0, 20.0)],
        keep_out=[],
        ground=flat,
    )
    assert abs(wet.x) > 20.0
    bed = SimpleNamespace(points=((0.0, -30.0), (0.0, 30.0)), width_m=60.0)
    kept = choose_start(
        starter=None, roads=roads, footprints=[], water=[], keep_out=[bed], ground=flat
    )
    assert abs(kept.x) > 30.0


def test_no_start_on_a_bridge_or_steep_bank() -> None:
    edge = street(y=0.0).edges[0]
    bridge = dataclasses.replace(edge, bridge=True)
    sp = choose_start(
        starter=None, roads=[bridge], footprints=[], water=[], keep_out=[], ground=flat
    )
    assert sp.how == "centre"

    def bank(x: float, y: float) -> float:
        return 100.0 + (y * 0.8 if x < 100.0 else 0.0)

    sp = choose_start(starter=None, roads=[edge], footprints=[], water=[], keep_out=[], ground=bank)
    assert sp.how == "road side" and sp.x >= 98.0


def test_deterministic() -> None:
    roads = street(y=10.0).edges
    a = choose_start(starter=None, roads=roads, footprints=[], water=[], keep_out=[], ground=flat)
    b = choose_start(starter=None, roads=roads, footprints=[], water=[], keep_out=[], ground=flat)
    assert a == b
    assert np.isfinite(a.z)


def test_the_places_spawn_line_carries_the_start_heading() -> None:
    import numpy as np

    from saearth.build.terrain import play_places

    lines = play_places(np.zeros((4, 4)), None, None, None, start=(1.0, 2.0), start_heading=-86.8)
    assert "spawn 1.0 2.0 ground 273.2" in lines
    plain = play_places(np.zeros((4, 4)), None, None, None, start=(1.0, 2.0))
    assert "spawn 1.0 2.0 ground" in plain
