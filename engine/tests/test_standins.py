"""Stock stand-ins: which footprints a listed stock model fits, and where it goes.

Model sizes are made up here (the catalogue's form), no game data."""

from __future__ import annotations

import math

import numpy as np

from saearth.generate.building_preset import StandinRule, parse_building_preset
from saearth.generate.standins import choose_standins
from saearth.model.buildings import Building, ring_centroid, signed_area


def make(
    bid: str, cx: float, cy: float, w: float, d: float, angle: float = 0.0, **kw: object
) -> Building:
    a = math.radians(angle)
    u = np.array([math.cos(a), math.sin(a)])
    v = np.array([-u[1], u[0]])
    c = np.array([cx, cy])
    ring = np.array(
        [
            c - u * w / 2 - v * d / 2,
            c + u * w / 2 - v * d / 2,
            c + u * w / 2 + v * d / 2,
            c - u * w / 2 + v * d / 2,
        ]
    )
    if signed_area(ring) < 0:
        ring = ring[::-1].copy()
    return Building(
        id=bid,
        kind="building",
        outer=ring,
        holes=(),
        type_class="church",
        building_tag="church",
        area_m2=abs(signed_area(ring)),
        centroid=ring_centroid(ring),
        **kw,  # type: ignore[arg-type]
    )


DIMS = {
    "wee_church": {
        "width": 18.0,
        "depth": 10.0,
        "height": 12.0,
        "fill": 0.95,
        "angle": 90.0,
        "cx": 0.0,
        "cy": -0.7,
        "ground_z": 0.0,
    },
    "big_barn": {
        "width": 30.0,
        "depth": 15.0,
        "height": 10.0,
        "fill": 0.95,
        "angle": 0.0,
        "cx": 0.0,
        "cy": 0.0,
        "ground_z": 0.0,
    },
}


def test_fits_and_rejects() -> None:
    rules = (StandinRule("church", ("wee_church",), 0.3),)
    fits = make("c1", 100, 50, 19, 10.5, angle=30)
    too_big = make("c2", 300, 50, 40, 25)
    other = make("x1", 500, 50, 19, 10.5)
    classes = {"c1": "church", "c2": "church", "x1": "house"}
    plan = choose_standins([fits, too_big, other], classes, rules, DIMS)
    assert [p.building_id for p in plan.placements] == ["c1"]
    assert plan.rejected == {"church: no model fits": 1}
    p = plan.placements[0]
    assert p.model == "wee_church" and p.size_error < 0.1
    # The model's long side (its "angle" of 90 degrees) is turned onto the footprint's
    # long side (30 degrees): 300 or 120 degrees.
    assert min(abs(p.heading_deg - 300.0), abs(p.heading_deg - 120.0)) < 1e-6
    # The model's footprint centre (0, -0.7 in its own frame) lands on the footprint's.
    r = math.radians(p.heading_deg)
    off = (0.7 * math.sin(r), -0.7 * math.cos(r))  # (0, -0.7) turned by the heading
    assert abs(p.x + off[0] - 100.0) < 1e-6 and abs(p.y + off[1] - 50.0) < 1e-6
    assert plan.cost() == {
        "definitions": 1,
        "model_files": 1,
        "collision_entries": 1,
        "objects": 1,
    }


def test_tags_and_front_choose_heading() -> None:
    rules = (StandinRule("canopy", ("big_barn",), 0.3, (("amenity", "fuel"),)),)
    tagged = make("t", 0, 0, 30, 15, use_tags=(("amenity", "fuel"),))
    untagged = make("u", 100, 0, 30, 15)
    classes = {"t": "canopy", "u": "canopy"}
    plan = choose_standins([tagged, untagged], classes, rules, DIMS, {"t": (0.0, -1.0)})
    assert [p.building_id for p in plan.placements] == ["t"]
    assert plan.rejected == {"canopy: tags": 1}
    # Street to the south: the model's -Y side faces it (heading 0, not 180).
    assert abs(plan.placements[0].heading_deg) < 1e-6
    plan2 = choose_standins([tagged], classes, rules, DIMS, {"t": (0.0, 1.0)})
    assert abs(plan2.placements[0].heading_deg - 180.0) < 1e-6


def test_preset_standin_lines() -> None:
    p = parse_building_preset(
        """
region t
defaults foundation=a soffit=a chimney=a porch=a dock=a canopy=a spire=a
facade f wall=a upper=b
class default facades=f
standin farm models=b1,b2 max_error=0.25
standin canopy models=c1 tags=amenity:fuel
"""
    )
    assert p.standins == (
        StandinRule("farm", ("b1", "b2"), 0.25),
        StandinRule("canopy", ("c1",), 0.3, (("amenity", "fuel"),)),
    )
