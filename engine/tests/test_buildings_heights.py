"""Building heights (every rule) and roof forms."""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import replace
from typing import Any

import numpy as np
import pytest

from saearth.generate import buildings as gb
from saearth.model.buildings import Building, ring_centroid, signed_area


def make(
    bid: str = "osm:way/1",
    pts: Sequence[tuple[float, float]] | None = None,
    cls: str = "house",
    tag: str = "house",
    **kw: Any,
) -> Building:
    ring = np.asarray(pts or [(0, 0), (12, 0), (12, 8), (0, 8)], dtype=np.float64)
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
        **kw,
    )


def rect(w: float, h: float) -> list[tuple[float, float]]:
    return [(0, 0), (w, 0), (w, h), (0, h)]


def one(b: Building) -> Building:
    return gb.decide_heights([b]).buildings[0]


# --------------------------------------------------------------------------------------
# Heights
# --------------------------------------------------------------------------------------


def test_plausible_tag_height_wins() -> None:
    b = one(make(tag_height_m=14.0, tag_levels=3))
    assert b.height_source == "tag" and b.height_m == 14.0 and b.levels == 3


def test_implausible_tag_height_falls_back_to_levels() -> None:
    res = gb.decide_heights([make(tag_height_m=900.0, tag_levels=3)])
    b = res.buildings[0]
    assert b.height_source == "levels" and b.height_m == pytest.approx(9.0)
    assert res.ignored and "outside" in res.ignored[0][1]


def test_tag_height_too_low_for_its_levels_is_not_trusted() -> None:
    res = gb.decide_heights([make(tag_height_m=6.0, tag_levels=5)])
    assert res.buildings[0].height_source == "levels"
    assert "per level" in res.ignored[0][1]


def test_levels_times_storey_with_a_taller_shop_floor() -> None:
    house = one(make(tag_levels=2))
    assert house.height_source == "levels" and house.height_m == pytest.approx(2 * gb.STOREY_M)
    shop = one(make(cls="retail", tag="retail", tag_levels=3))
    assert shop.height_m == pytest.approx(gb.SHOP_GROUND_FLOOR_M + 2 * gb.STOREY_M)
    assert gb.STOREY_M == 3.0 and gb.SHOP_GROUND_FLOOR_M == 4.2


@pytest.mark.parametrize(
    ("cls", "w", "h", "height"),
    [
        ("house", 8, 8, 3.0),  # 64 m2: one floor
        ("house", 12, 8, 6.0),  # 96 m2: two floors
        ("garage", 6, 6, 2.8),
        ("shed", 4, 4, 2.5),
        ("apartments", 15, 20, 9.0),
        ("apartments", 30, 40, 12.0),
        ("commercial", 20, 20, 4.2 + 3.0),
        ("commercial", 40, 40, 6.5),
        ("industrial", 40, 40, 6.0),
        ("industrial", 60, 60, 9.0),
        ("church", 15, 30, 12.0),
        ("school", 30, 40, 7.2),
        ("university", 30, 40, 10.8),
        ("university", 40, 50, 14.4),
        ("hospital", 40, 40, 14.4),
        ("canopy", 10, 20, gb.CANOPY_HEIGHT_M),
    ],
)
def test_class_rules(cls: str, w: float, h: float, height: float) -> None:
    b = one(make(pts=rect(w, h), cls=cls, tag=cls))
    assert b.height_source == "rule"
    assert b.height_m == pytest.approx(height)
    assert b.height_rule is not None and b.height_rule.startswith(cls)


@pytest.mark.parametrize(
    ("w", "h", "resolved"),
    [
        (5, 5, "shed"),
        (6, 8, "garage"),
        (10, 12, "house"),
        (30, 30, "commercial"),
        (50, 50, "industrial"),
    ],
)
def test_untyped_buildings_by_area(w: float, h: float, resolved: str) -> None:
    b = one(make(pts=rect(w, h), cls="unknown", tag="yes"))
    assert gb.rule_class(b) == resolved
    assert b.height_rule is not None and b.height_rule.startswith(resolved)


def test_canopy_has_a_raised_underside() -> None:
    b = one(make(cls="canopy", tag="roof"))
    assert b.min_height_m == pytest.approx(gb.CANOPY_HEIGHT_M - gb.CANOPY_THICKNESS_M)


def test_shares_and_rule_rows_are_reported() -> None:
    res = gb.decide_heights(
        [
            make("osm:way/1", tag_height_m=10.0),
            make("osm:way/2", tag_levels=2),
            make("osm:way/3"),
            make("osm:way/4"),
        ]
    )
    assert res.by_source == {"levels": 1, "rule": 2, "tag": 1}
    assert res.shares() == {"levels": 0.25, "rule": 0.5, "tag": 0.25}
    assert res.by_rule == {"house 1": 2}
    # Every default class cites its source.
    assert all(rule.source for rule in gb.CLASS_RULES.values())


# --------------------------------------------------------------------------------------
# Roofs
# --------------------------------------------------------------------------------------


def roofed(b: Building) -> Building:
    return gb.decide_roofs(gb.decide_heights([b]).buildings).buildings[0]


def test_detached_rectangular_house_gets_a_gable() -> None:
    b = roofed(make(pts=rect(12, 8)))
    assert b.roof == "gabled"
    ridge = 4.0 * math.tan(math.radians(gb.ROOF_PITCH_DEG))
    assert b.eave_m == pytest.approx(6.0)
    assert b.height_m == pytest.approx(6.0 + ridge)


def test_near_square_house_gets_a_hip() -> None:
    assert roofed(make(pts=rect(10, 9))).roof == "hipped"


def test_l_shaped_house_stays_flat() -> None:
    ell = [(0, 0), (12, 0), (12, 4), (5, 4), (5, 10), (0, 10)]  # fills 0.66 of its box
    b = roofed(make(pts=ell))
    assert b.roof == "flat" and b.roof_reason is not None and "fill" in b.roof_reason


def test_fill_threshold_is_the_cited_one() -> None:
    assert gb.ROOF_FILL_MIN == 0.80
    # A rectangle with a notch: fill just over and just under 0.8.
    over = [(0, 0), (10, 0), (10, 10), (4.8, 10), (4.8, 6.0), (0, 6.0)]  # 0.808
    under = [(0, 0), (10, 0), (10, 10), (5.2, 10), (5.2, 6.0), (0, 6.0)]  # 0.792
    assert roofed(make(pts=over)).roof in ("gabled", "hipped")
    assert roofed(make(pts=under)).roof == "flat"


def test_attached_large_wide_and_non_house_stay_flat() -> None:
    assert roofed(make(attached=True)).roof == "flat"
    assert roofed(make(pts=rect(25, 20))).roof == "flat"  # 500 m2
    assert roofed(make(pts=rect(18, 16))).roof == "flat"  # 16 m span
    assert roofed(make(cls="commercial", tag="commercial")).roof == "flat"


def test_a_regional_rule_may_roof_attached_rows() -> None:
    """``attached=yes`` (a European old town): an attached house gets its pitched roof
    and the rule's pitch; without it, it stays flat."""
    rows = gb.decide_heights([make(attached=True)]).buildings[0]
    free = gb.decide_heights([make()]).buildings[0]
    plain = gb.decide_roofs([rows], rules={"house": gb.RoofRule(True)}).buildings[0]
    assert plain.roof == "flat" and plain.roof_reason == "attached"
    rule = gb.RoofRule(True, pitch_deg=45.0, attached=True)
    steep = gb.decide_roofs([rows], rules={"house": rule}).buildings[0]
    loose = gb.decide_roofs([free], rules={"house": gb.RoofRule(True)}).buildings[0]
    assert steep.roof in ("gabled", "hipped") and loose.roof == steep.roof
    assert steep.height_m is not None and loose.height_m is not None
    assert steep.height_m > loose.height_m  # 45 degrees against the default pitch


def test_roof_shape_tag_is_honoured() -> None:
    assert roofed(make(cls="commercial", tag="commercial", tag_roof_shape="gabled")).roof == (
        "gabled"
    )
    assert roofed(make(tag_roof_shape="dome")).roof == "flat"
    assert roofed(make(pts=rect(10, 9), tag_roof_shape="gabled")).roof == "gabled"


def test_tagged_height_keeps_its_top_under_a_pitched_roof() -> None:
    b = roofed(make(tag_height_m=9.0))
    assert b.roof == "gabled" and b.height_m == pytest.approx(9.0)
    assert b.eave_m is not None and b.eave_m < 9.0


def test_canopy_is_a_slab() -> None:
    b = roofed(make(cls="canopy", tag="roof"))
    assert b.roof == "slab"


def test_roofs_need_heights_first() -> None:
    with pytest.raises(ValueError, match="decide_heights"):
        gb.decide_roofs([make()])
    # A decided building passes through unchanged when flat.
    b = replace(roofed(make(cls="commercial", tag="commercial")))
    assert b.height_m == b.eave_m


# --------------------------------------------------------------------------------------
# Machine-learning height estimates
# --------------------------------------------------------------------------------------


def test_estimate_only_raises_the_rule_by_default() -> None:
    low = one(make(estimated_height_m=4.5))  # house rule: 2 floors, 6 m walls
    assert low.height_source == "rule" and low.height_m == pytest.approx(6.0)
    tall = one(make(estimated_height_m=12.0))
    assert tall.height_source == "estimate" and tall.height_m == pytest.approx(12.0)
    assert tall.levels == 4.0 and tall.height_rule is None
    res = gb.decide_heights(
        [make(estimated_height_m=4.5), make("osm:way/2", estimated_height_m=12.0)]
    )
    assert res.by_source == {"estimate": 1, "rule": 1} and res.estimates_kept_rule == 1


def test_estimate_policies() -> None:
    b = make(estimated_height_m=4.5)
    used = gb.decide_heights([b], estimates="use").buildings[0]
    assert used.height_source == "estimate" and used.height_m == pytest.approx(4.5)
    ignored = gb.decide_heights([make(estimated_height_m=12.0)], estimates="ignore").buildings[0]
    assert ignored.height_source == "rule"


def test_mapped_height_and_floors_win_over_an_estimate() -> None:
    assert one(make(tag_height_m=9.0, estimated_height_m=20.0)).height_source == "tag"
    lv = one(make(tag_levels=2.0, estimated_height_m=20.0))
    assert lv.height_source == "levels" and lv.height_m == pytest.approx(6.0)


def test_implausible_estimates_and_canopies() -> None:
    res = gb.decide_heights([make(estimated_height_m=1.2)])
    assert res.buildings[0].height_source == "rule"
    assert "estimated height 1.2 m" in res.ignored[0][1]
    canopy = one(make(cls="canopy", tag="roof", estimated_height_m=12.0))
    assert canopy.height_source == "rule" and canopy.height_m == pytest.approx(gb.CANOPY_HEIGHT_M)
