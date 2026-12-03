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


# ``ridge=along_row`` (docs/spikes/90-terrace-ridges.md)
ROWS_OFF = gb.RoofRule(True, pitch_deg=40.0, attached=True)
ROWS_ON = gb.RoofRule(True, pitch_deg=40.0, attached=True, ridge_along_row=True)


def terrace(n: int, w: float, d: float, step: float | None = None, **kw: Any) -> list[Building]:
    """``n`` attached houses ``w`` wide along x and ``d`` deep along y, side by side
    ``step`` apart (``w`` by default: sharing their party walls)."""
    step = w if step is None else step
    return list(
        gb.decide_heights(
            [
                make(
                    f"osm:way/{k + 1}",
                    [(k * step, 0), (k * step + w, 0), (k * step + w, d), (k * step, d)],
                    attached=True,
                    **kw,
                )
                for k in range(n)
            ]
        ).buildings
    )


def roofs(bs: Sequence[Building], rule: gb.RoofRule) -> gb.RoofResult:
    return gb.decide_roofs(bs, rules={"house": rule})


def same_roof(a: Building, b: Building) -> bool:
    return (a.roof, a.roof_reason, a.eave_m, a.height_m, a.ridge_across, a.row_trim) == (
        b.roof,
        b.roof_reason,
        b.eave_m,
        b.height_m,
        b.ridge_across,
        b.row_trim,
    )


def test_a_terrace_runs_one_ridge_along_the_row() -> None:
    """Narrow, deep houses in a row: without the key each gets a gable to the street
    (its ridge along its long side, across the row); with it the ridges turn across
    the party walls and line up into one ridge along the row, each house's roof
    spanning its depth at the rule's pitch."""
    row = terrace(4, 5.0, 10.0)
    off = roofs(row, ROWS_OFF)
    on = roofs(row, ROWS_ON)
    assert off.rows == {}
    for b in off.buildings:
        _, axis, half_l, half_w = gb.roof_frame(b)
        assert b.roof == "gabled" and not b.ridge_across and b.row_trim is None
        assert abs(axis[1]) == pytest.approx(1.0) and half_w == pytest.approx(2.5)
    assert on.rows == {"turned across the party walls": 4}
    for k, b in enumerate(on.buildings):
        centre, axis, half_l, half_w = gb.roof_frame(b)
        assert b.roof == "gabled" and b.ridge_across and b.row_trim == (0.0, 0.0)
        assert axis == pytest.approx([1.0, 0.0])
        assert centre == pytest.approx([2.5 + 5.0 * k, 5.0])  # one line along the row
        assert (half_l, half_w) == pytest.approx((2.5, 5.0))
        assert b.height_m is not None and b.eave_m is not None
        assert b.height_m - b.eave_m == pytest.approx(5.0 * math.tan(math.radians(40.0)))
        assert b.eave_m == off.buildings[k].eave_m  # the walls keep their height
    assert gb.decide_roofs(row).rows == {}  # no rules at all: no key either


def test_without_the_key_roofs_are_as_before() -> None:
    """A preset without ``ridge=along_row`` (Cochem's European town, every US preset)
    and every building the key does not reach keep the roofs they had: the same form,
    reason, eave and top, nothing turned or cut back."""
    mixed = [
        *terrace(3, 5.0, 10.0),
        *gb.decide_heights([make("osm:way/9", [(40, 0), (52, 0), (52, 8), (40, 8)])]).buildings,
    ]
    off = roofs(mixed, ROWS_OFF)
    explicit = roofs(mixed, gb.RoofRule(True, 40.0, None, None, True, False))
    for a, b in zip(off.buildings, explicit.buildings, strict=True):
        assert same_roof(a, b)
    on = roofs(mixed, ROWS_ON)
    assert same_roof(off.buildings[3], on.buildings[3])  # the detached house
    other = gb.decide_roofs(mixed, rules={"civic": ROWS_ON, "house": ROWS_OFF})
    for a, b in zip(off.buildings, other.buildings, strict=True):
        assert same_roof(a, b)  # the key on another class reaches no house


def test_row_roofs_whose_ridge_already_runs_along_the_row() -> None:
    """Wide, shallow houses in a row already have their ridge along the row: it stays,
    with its gables on the party walls; a near-square house's hip, which would slope
    down to its party walls, becomes a gable; a mapped hip stays a hip."""
    wide = roofs(terrace(3, 10.0, 6.0), ROWS_ON)
    assert wide.rows == {"already along the row": 3}
    assert all(b.roof == "gabled" and not b.ridge_across for b in wide.buildings)
    assert all(b.row_trim == (0.0, 0.0) for b in wide.buildings)
    square = terrace(3, 7.0, 6.5)
    assert {b.roof for b in roofs(square, ROWS_OFF).buildings} == {"hipped"}
    gabled = roofs(square, ROWS_ON)
    assert gabled.rows == {"hip made a gable on the party walls": 3}
    assert {b.roof for b in gabled.buildings} == {"gabled"}
    mapped = roofs(terrace(3, 5.0, 10.0, tag_roof_shape="hipped"), ROWS_ON)
    assert mapped.rows == {"mapped hip kept": 3}
    assert all(b.roof == "hipped" and b.row_trim is None for b in mapped.buildings)


def test_a_house_with_no_party_wall_found_keeps_its_roof() -> None:
    """Marked attached but with no neighbour's wall within reach (a corner touch, a
    gap): the street side cannot be told, so the roof stays as without the key."""
    lone = terrace(1, 5.0, 10.0)
    on = roofs(lone, ROWS_ON)
    assert on.rows == {"no party wall found": 1}
    assert same_roof(on.buildings[0], roofs(lone, ROWS_OFF).buildings[0])


def test_a_deep_terraced_house_has_its_rise_capped() -> None:
    """The span of a turned roof is the house's depth; the rise is capped at
    ``ROW_RIDGE_MAX_M`` so deep houses do not tower over their neighbours."""
    deep = roofs(terrace(3, 5.0, 16.0), ROWS_ON)
    assert deep.rows["turned, rise capped"] == 3
    for b in deep.buildings:
        assert b.height_m is not None and b.eave_m is not None
        assert b.height_m - b.eave_m == pytest.approx(gb.ROW_RIDGE_MAX_M)
    # A mapped roof height wins over the cap.
    tagged = roofs(terrace(2, 5.0, 16.0, tag_roof_height_m=6.0, tag_height_m=12.0), ROWS_ON)
    for b in tagged.buildings:
        assert b.ridge_across
        assert b.height_m == pytest.approx(12.0) and b.eave_m == pytest.approx(6.0)


def test_a_mapped_height_keeps_its_walls_under_a_turned_roof() -> None:
    """A building with a mapped height keeps its top and its walls: the turned roof
    keeps the rise it had (a lower pitch over the depth) instead of lowering the walls
    under a larger roof, which would squeeze the mapped storeys."""
    row = terrace(3, 5.0, 10.0, tag_height_m=9.0, tag_levels=2.0)
    off = roofs(row, ROWS_OFF)
    on = roofs(row, ROWS_ON)
    assert on.rows["turned, mapped height kept"] == 3
    for a, b in zip(off.buildings, on.buildings, strict=True):
        assert b.ridge_across and not a.ridge_across
        assert (b.eave_m, b.height_m) == (a.eave_m, a.height_m)


def test_overlapping_row_roofs_meet_on_one_line() -> None:
    """Drawn rectangles of neighbours that overlap along the row (0.2 m here) would
    put two roofs in nearly one plane, which flickers: each gives up half."""
    row = roofs(terrace(3, 5.0, 10.0, step=4.8), ROWS_ON).buildings
    trims = [t for b in row for t in (b.row_trim or (math.nan, math.nan))]
    assert trims == pytest.approx([0.0, 0.1, 0.1, 0.1, 0.1, 0.0])
    ends = []
    for b in row:
        centre, _, half_l, _ = gb.roof_frame(b)
        ends.append((centre[0] - half_l, centre[0] + half_l))
    assert ends[0][1] == pytest.approx(ends[1][0]) == pytest.approx(4.9)
    assert ends[1][1] == pytest.approx(ends[2][0]) == pytest.approx(9.7)
    assert ends[0][0] == pytest.approx(0.0) and ends[2][1] == pytest.approx(14.6)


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
