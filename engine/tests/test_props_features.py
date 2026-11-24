"""Props features from the raw form: points, tree rows, areas and multipolygon rings."""

from __future__ import annotations

import numpy as np

from saearth.fetch.props import RawMember, RawPropNode, RawPropRelation, RawProps, RawPropWay
from saearth.generate._propfeatures import (
    area_kind,
    build_prop_features,
    fill_even_odd,
    join_rings,
    point_kind,
)
from saearth.model.coords import LocalFrame

FRAME = LocalFrame(41.1378, -77.4508)


def ll(x: float, y: float) -> tuple[float, float]:
    return FRAME.to_geodetic(x, y)


def test_join_rings_joins_pieces_in_either_direction() -> None:
    rings = join_rings([("a", "b"), ("c", "b"), ("c", "d", "a"), ("x", "y")])
    assert len(rings) == 1
    ring = rings[0]
    assert ring[0] == ring[-1] and set(ring) == {"a", "b", "c", "d"}
    assert join_rings([("p", "q", "r", "p")]) == [("p", "q", "r", "p")]


def test_kinds() -> None:
    assert point_kind({"natural": "tree"}) == "tree"
    assert point_kind({"highway": "traffic_signals"}) == "traffic_signals"
    assert point_kind({"amenity": "bench"}) == "bench"
    assert point_kind({"highway": "crossing"}) is None
    assert area_kind({"landuse": "forest"}) == "wood"
    assert area_kind({"natural": "wood", "leisure": "park"}) == "wood"
    assert area_kind({"amenity": "grave_yard"}) == "cemetery"
    assert area_kind({"amenity": "parking", "parking": "multi-storey"}) is None
    assert area_kind({"landuse": "retail"}) == "commercial"


def test_build_features() -> None:
    corners = {"n1": (0, 0), "n2": (100, 0), "n3": (100, 100), "n4": (0, 100)}
    nodes = {k: ll(*v) for k, v in corners.items()}
    nodes |= {"t1": ll(10, 10), "t2": ll(50, 10), "far": ll(9000, 0), "b1": ll(5, 5)}
    points = (
        RawPropNode("osm:node/1", *ll(20, 30), (("natural", "tree"),)),
        RawPropNode("osm:node/2", *ll(9000, 0), (("natural", "tree"),)),
        RawPropNode("osm:node/3", *ll(5, 5), (("amenity", "bench"), ("covered", "yes"))),
        RawPropNode("osm:node/4", *ll(-5, 5), (("name", "x"),)),
    )
    ways = (
        RawPropWay("osm:way/1", ("n1", "n2", "n3"), ()),
        RawPropWay("osm:way/2", ("n3", "n4", "n1"), ()),
        RawPropWay("osm:way/3", ("t1", "t2"), (("natural", "tree_row"),)),
        RawPropWay("osm:way/4", ("n1", "n2", "n3", "n1"), (("leisure", "park"),)),
        RawPropWay("osm:way/5", ("n1", "n2", "n3"), (("landuse", "cemetery"),)),
    )
    rels = (
        RawPropRelation(
            "osm:relation/9",
            (RawMember("way", "osm:way/1", "outer"), RawMember("way", "osm:way/2", "outer")),
            (("natural", "wood"), ("type", "multipolygon")),
        ),
    )
    feats = build_prop_features(RawProps(nodes, points, ways, rels), FRAME, (-3000.0, 3000.0))
    assert [p.id for p in feats.points] == ["osm:node/1"]
    assert feats.points[0].x == np.float64(feats.points[0].x)
    assert abs(feats.points[0].x - 20) < 0.01 and abs(feats.points[0].y - 30) < 0.01
    assert [r.id for r in feats.rows] == ["osm:way/3"]
    kinds = {a.id: a.kind for a in feats.areas}
    assert kinds == {"osm:relation/9": "wood", "osm:way/4": "park"}
    wood = feats.areas_of("wood")[0]
    assert abs(wood.area_m2 - 10000) < 5
    assert ("osm:node/3", "not outdoors at ground level") in feats.dropped
    assert ("osm:way/5", "area way is not closed") in feats.dropped
    assert feats.counts() == {"area:park": 1, "area:wood": 1, "tree": 1, "tree_row": 1}


def test_fill_even_odd_scanline() -> None:
    outer = np.array([(0, 0), (40, 0), (40, 40), (0, 40)], dtype=np.float64)
    hole = np.array([(15, 15), (25, 15), (25, 25), (15, 25)], dtype=np.float64)
    mask = fill_even_odd([outer, hole], -10.0, -10.0, 5.0, (13, 13))

    def at(x: float, y: float) -> bool:
        return bool(mask[round((y + 10) / 5), round((x + 10) / 5)])

    assert at(5, 5) and at(35, 35) and not at(20, 20) and not at(-5, 20) and not at(45, 20)
