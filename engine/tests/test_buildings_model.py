"""Building model: ring cleaning, holes, winding, self-intersections, tags, relations."""

from __future__ import annotations

import numpy as np
import pytest

from saearth.fetch.buildings import (
    RawBuildingRelation,
    RawBuildings,
    RawBuildingWay,
    RawMember,
)
from saearth.model.buildings import (
    MIN_AREA_M2,
    build_buildings,
    clean_ring,
    parse_count,
    parse_length_m,
    self_intersections,
    signed_area,
)
from saearth.model.coords import LocalFrame

FRAME = LocalFrame(41.1378, -77.4508)


class Raw:
    """Builds a RawBuildings from local-metre rings."""

    def __init__(self) -> None:
        self.nodes: dict[str, tuple[float, float]] = {}
        self.ways: list[RawBuildingWay] = []
        self.relations: list[RawBuildingRelation] = []
        self.next = 1

    def node(self, x: float, y: float) -> str:
        ref = f"osm:node/{self.next}"
        self.next += 1
        self.nodes[ref] = FRAME.to_geodetic(x, y)
        return ref

    def way(self, wid: int, pts: list[tuple[float, float]], **tags: str) -> tuple[str, ...]:
        refs = [self.node(x, y) for x, y in pts]
        refs.append(refs[0])
        self.ways.append(RawBuildingWay(f"osm:way/{wid}", tuple(refs), tuple(sorted(tags.items()))))
        return tuple(refs)

    def way_refs(self, wid: int, refs: tuple[str, ...], **tags: str) -> None:
        self.ways.append(RawBuildingWay(f"osm:way/{wid}", refs, tuple(sorted(tags.items()))))

    def relation(self, rid: int, members: list[tuple[int, str]], **tags: str) -> None:
        self.relations.append(
            RawBuildingRelation(
                f"osm:relation/{rid}",
                tuple(RawMember("way", f"osm:way/{w}", role) for w, role in members),
                tuple(sorted({"type": "multipolygon", **tags}.items())),
            )
        )

    def build(self) -> RawBuildings:
        return RawBuildings(
            dict(sorted(self.nodes.items())),
            tuple(sorted(self.ways, key=lambda w: w.feature_id)),
            tuple(sorted(self.relations, key=lambda r: r.feature_id)),
        )


def square(x: float, y: float, s: float) -> list[tuple[float, float]]:
    return [(x, y), (x + s, y), (x + s, y + s), (x, y + s)]


# --------------------------------------------------------------------------------------
# Rings
# --------------------------------------------------------------------------------------


def test_clean_ring_drops_duplicates_collinear_and_spikes() -> None:
    ring = [
        (0.0, 0.0),
        (0.0, 0.0),  # duplicate
        (5.0, 0.0),  # collinear
        (10.0, 0.0),
        (10.0, 10.0),
        (10.0, 14.0),  # spike that doubles back
        (10.0, 10.000001),
        (0.0, 10.0),
        (0.0, 0.0),  # closing repeat
    ]
    res = clean_ring(ring)
    assert res.ring is not None and not res.repaired
    assert len(res.ring) == 4
    assert abs(abs(signed_area(res.ring)) - 100.0) < 1e-3


def test_self_intersecting_bow_tie_keeps_the_larger_loop_and_reports() -> None:
    # A figure eight: a 10 x 10 loop and a 4 x 4 loop crossing at (10, 5).
    ring = [(0, 0), (10, 0), (14, 7), (14, 3), (10, 10), (0, 10)]
    assert self_intersections(np.asarray(ring, dtype=float))
    res = clean_ring(ring)
    assert res.repaired and res.ring is not None
    assert not self_intersections(res.ring)
    kept = abs(signed_area(res.ring))
    assert kept > 90.0 and res.dropped_area_m2 > 0
    assert "self-intersecting" in res.notes[0]


def test_degenerate_rings_are_refused() -> None:
    assert clean_ring([(0, 0), (1, 0), (2, 0)]).ring is None
    assert clean_ring([(0, 0), (0, 0)]).ring is None


def test_length_and_count_tags() -> None:
    assert parse_length_m("12") == (12.0, None)
    assert parse_length_m("12.5 m") == (12.5, None)
    assert parse_length_m("12,5") == (12.5, None)
    assert parse_length_m("10;15")[0] == 10.0
    feet, _ = parse_length_m("40'")
    assert feet is not None and abs(feet - 12.192) < 1e-6
    inches, _ = parse_length_m("10'6\"")
    assert inches is not None and abs(inches - 3.2004) < 1e-6
    assert parse_length_m("tall")[0] is None and parse_length_m("tall")[1]
    assert parse_count("3") == (3.0, None) and parse_count("x")[0] is None


# --------------------------------------------------------------------------------------
# Building records
# --------------------------------------------------------------------------------------


def test_winding_holes_and_classes() -> None:
    raw = Raw()
    # Outer drawn clockwise on purpose; the model makes it counter-clockwise.
    raw.way(1, list(reversed(square(0, 0, 30))), building="yes", amenity="restaurant")
    raw.way(2, square(10, 10, 10))  # untagged inner member
    raw.relation(5, [(1, "outer"), (2, "inner")], building="school", name="Central")
    raw.way(3, square(100, 0, 8), building="garage")
    raw.way(4, square(200, 0, 3), building="shed")  # 9 m2: too small
    raw.way(6, square(300, 0, 10), building="no")
    raw.way(7, square(400, 0, 10), building="yes", location="underground")
    raw.way(8, square(500, 0, 10), building="yes", shop="bakery")
    s = build_buildings(raw.build(), FRAME)
    ids = [b.id for b in s.buildings]
    assert ids == sorted(ids)
    by_id = {b.id: b for b in s.buildings}
    school = by_id["osm:relation/5"]
    assert school.type_class == "school" and school.name == "Central"
    assert signed_area(school.outer) > 0
    assert len(school.holes) == 1 and signed_area(school.holes[0]) < 0
    assert abs(school.area_m2 - 800.0) < 0.5
    # The outer way is also tagged as a building: the relation wins, reported.
    dropped = dict(s.dropped)
    assert "relation" in dropped["osm:way/1"]
    assert by_id["osm:way/3"].type_class == "garage"
    assert by_id["osm:way/8"].type_class == "retail"
    assert "below" in dropped["osm:way/4"] and MIN_AREA_M2 == 12.0
    assert dropped["osm:way/6"] == "building=no"
    assert dropped["osm:way/7"] == "underground"


def test_bad_holes_are_dropped_and_reported() -> None:
    raw = Raw()
    raw.way(1, square(0, 0, 30))
    raw.way(2, square(25, 5, 10))  # crosses the outer ring
    raw.way(3, square(5, 5, 5))  # fine
    raw.relation(9, [(1, "outer"), (2, "inner"), (3, "inner")], building="yes")
    s = build_buildings(raw.build(), FRAME)
    b = s.buildings[0]
    assert len(b.holes) == 1
    assert any("hole" in why and "dropped" in why for _, why in s.repaired)


def test_self_intersecting_footprint_is_repaired_and_reported() -> None:
    raw = Raw()
    raw.way(1, [(0, 0), (10, 0), (14, 7), (14, 3), (10, 10), (0, 10)], building="house")
    s = build_buildings(raw.build(), FRAME)
    assert len(s.buildings) == 1
    assert s.repaired and "self-intersecting" in s.repaired[0][1]
    assert not self_intersections(s.buildings[0].outer)


def test_attached_campus_and_extent() -> None:
    raw = Raw()
    left = raw.way(1, square(0, 0, 10), building="house")
    # A neighbour sharing the wall (two nodes) with the first house.
    a, b = left[1], left[2]
    c, d = raw.node(20, 10), raw.node(20, 0)
    raw.way_refs(2, (a, d, c, b, a), building="house")
    raw.way(3, square(100, 100, 10), building="yes")
    raw.way(4, square(90, 90, 50), amenity="university", name="College")
    raw.way(5, square(2995, 0, 10), building="yes")  # crosses the east edge
    s = build_buildings(raw.build(), FRAME)
    by_id = {b.id: b for b in s.buildings}
    assert by_id["osm:way/1"].attached and by_id["osm:way/2"].attached
    assert not by_id["osm:way/3"].attached
    assert by_id["osm:way/3"].on_campus and by_id["osm:way/3"].type_class == "university"
    assert [c.name for c in s.campuses] == ["College"]
    assert "extent" in dict(s.dropped)["osm:way/5"]


def test_relation_with_two_outers_gives_two_stable_ids() -> None:
    raw = Raw()
    raw.way(1, square(0, 0, 10))
    raw.way(2, square(50, 0, 10))
    raw.relation(3, [(2, "outer"), (1, "outer")], building="yes")
    s = build_buildings(raw.build(), FRAME)
    assert [b.id for b in s.buildings] == ["osm:relation/3#0", "osm:relation/3#1"]
    assert s.buildings[0].centroid[0] == pytest.approx(5.0, abs=0.01)


def test_parts_replace_an_outline_only_when_they_cover_it() -> None:
    """docs/spikes/86: parts covering nine tenths of an outline draw it and take its
    class; fewer parts would leave a hole, so the outline is drawn whole and its parts
    are dropped and reported."""
    raw = Raw()
    # A church covered by two parts (the nave and the tower).
    raw.way(1, square(0, 0, 40), building="church", name="Church")
    raw.way(2, [(0, 0), (40, 0), (40, 30), (0, 30)], **{"building:part": "yes"})
    raw.way(3, [(0, 30), (40, 30), (40, 40), (0, 40)], **{"building:part": "yes"})
    # A cathedral with parts over only 60 % of it.
    raw.way(4, square(200, 0, 40), building="cathedral")
    raw.way(5, [(200, 0), (240, 0), (240, 24), (200, 24)], **{"building:part": "yes"})
    # A part with a class of its own keeps it; a part outside any outline stays.
    raw.way(6, square(400, 0, 20), building="school")
    raw.way(7, square(400, 0, 20), **{"building:part": "retail"})
    raw.way(8, square(600, 0, 10), **{"building:part": "yes"})
    s = build_buildings(raw.build(), FRAME)
    by_id = {b.id: b for b in s.buildings}
    dropped = dict(s.dropped)
    assert by_id["osm:way/1"].has_parts
    assert by_id["osm:way/2"].type_class == by_id["osm:way/3"].type_class == "church"
    assert not by_id["osm:way/4"].has_parts and by_id["osm:way/4"].type_class == "church"
    assert "osm:way/5" not in by_id and "drawn whole" in dropped["osm:way/5"]
    assert "osm:way/5" in s.dropped_where
    assert by_id["osm:way/6"].has_parts and by_id["osm:way/7"].type_class == "retail"
    assert by_id["osm:way/8"].kind == "part" and by_id["osm:way/8"].type_class == "unknown"
