"""Dropped and replaced buildings as findings (docs/spikes/54, fault 6)."""

from __future__ import annotations

from saearth.generate.building_losses import (
    LARGE_M2,
    detect_building_losses,
    losses,
    summary_note,
)
from saearth.model.buildings import DroppedShape, build_buildings
from test_buildings_model import FRAME, Raw, square


def test_the_model_records_where_each_drop_was() -> None:
    raw = Raw()
    raw.way(5, square(2995, 0, 40), building="retail")  # crosses the east edge
    raw.way(6, square(0, 0, 2), building="shed")  # 4 m2, under the minimum
    raw.way(7, square(50, 50, 10), building="no")
    s = build_buildings(raw.build(), FRAME)
    where = s.dropped_where
    assert set(where) == {"osm:way/5", "osm:way/6", "osm:way/7"}
    assert abs(where["osm:way/5"].area_m2 - 1600.0) < 1.0
    assert abs(where["osm:way/5"].x - 3015.0) < 0.5
    assert not where["osm:way/5"].machine


def test_findings_largest_first_with_severity_by_size_and_source() -> None:
    dropped = [
        ("osm:way/1", "not wholly inside the extent"),
        ("gers:aa", "on road: reaches 2.0 m into service osm:way/9#0"),
        ("osm:way/2", "4.0 m2 is below 12 m2"),
    ]
    where = {
        "osm:way/1": DroppedShape(10.0, 20.0, 2500.0),
        "gers:aa": DroppedShape(5.0, 5.0, 3000.0, machine=True),
        "osm:way/2": DroppedShape(1.0, 1.0, 4.0),
    }
    replaced = [("osm:way/3", "the stock Pay 'n' Spray", (7.0, 8.0), 21653.0, False)]
    items = losses(dropped, where, replaced)
    assert [lo.id for lo in items] == ["osm:way/3", "gers:aa", "osm:way/1", "osm:way/2"]
    found = {f.features[0]: f for f in detect_building_losses(items)}
    assert found["osm:way/3"].kind == "building_replaced"
    assert found["osm:way/3"].severity == "high"  # mapped, over LARGE_M2
    assert found["osm:way/1"].severity == "high"
    assert found["gers:aa"].severity == "low"  # machine-detected, however large
    assert found["osm:way/2"].severity == "medium"
    assert found["osm:way/1"].position == (10.0, 20.0)
    assert found["osm:way/1"].data["reason"] == "not wholly inside the extent"
    note = summary_note(items)
    assert "3 left out" in note and "1 replaced" in note
    assert note.index("osm:way/3") < note.index("osm:way/1")
    assert f"{LARGE_M2:.0f} m2 or more" in note
    # Stable ids: same input, same findings.
    again = detect_building_losses(losses(dropped, where, replaced))
    assert [f.id for f in again] == [f.id for f in detect_building_losses(items)]


def test_a_drop_without_a_shape_is_still_listed() -> None:
    items = losses([("osm:relation/4", "1 member chain(s) did not close")], {})
    (f,) = detect_building_losses(items)
    assert f.position is None and f.severity == "medium"
