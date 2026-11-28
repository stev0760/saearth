"""Police by zone (saearth.generate.policezones): the main town at the city level, the
rest at the countryside level. Synthetic zone boxes."""

from __future__ import annotations

from dataclasses import dataclass

from saearth.generate.policezones import MAX_TOWN_BOXES, town_boxes


@dataclass(frozen=True)
class Box:
    kind: str
    x1: int
    y1: int
    x2: int
    y2: int


def plan() -> list[Box]:
    return [
        Box("countryside", -3000, -3000, 3000, 3000),
        # the main town: residential round a downtown, split by a river (water)
        Box("residential", -1000, -800, 1000, 800),
        Box("downtown", -200, -200, 200, 200),
        Box("water", -1000, -40, 1000, 40),
        # a village far away: built up but outlying
        Box("residential", 2000, 2000, 2400, 2400),
    ]


def inside(boxes, x: float, y: float) -> bool:  # type: ignore[no-untyped-def]
    return any(b.x1 <= x <= b.x2 and b.y1 <= y <= b.y2 for b in boxes)


def test_main_town_gets_the_city_level_and_the_village_does_not() -> None:
    boxes, note = town_boxes(plan())
    assert 0 < len(boxes) <= MAX_TOWN_BOXES
    assert inside(boxes, 0, 0) and inside(boxes, 800, 600) and inside(boxes, -800, -600)
    # the river through the town is closed over: one town, not two
    assert inside(boxes, 0, 10)
    assert not inside(boxes, 2200, 2200)  # the village keeps the country police
    assert not inside(boxes, -2500, 0)
    assert "main town" in note


def test_no_town_means_country_police_everywhere() -> None:
    boxes, note = town_boxes([Box("countryside", -3000, -3000, 3000, 3000)])
    assert boxes == [] and "no town" in note


def test_deterministic() -> None:
    assert town_boxes(plan()) == town_boxes(plan())
