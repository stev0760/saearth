"""The Overture converters (spike 71): Overture rows back into OpenStreetMap elements
with OSM ids, answered through each stage's own parser; the details overlay; the
ring's WorldCover areas; and the per-map data source. Made-up rows, no network."""

from __future__ import annotations

import base64
import json
import random
import struct
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from saearth.fetch import (
    mapdata,
    osm_details,
    overpass_batch,
    overture_osm,
    places,
    props,
    ring_cover,
    roads,
)
from saearth.fetch.worldcover import WorldCover
from saearth.model.coords import LocalFrame
from saearth.model.roadgraph import build_graph

LAT, LON = 41.0, -77.0
FRAME = LocalFrame(LAT, LON)
EXT = (-3000.0, 3000.0)
BOX = roads.roads_bbox(FRAME, EXT)


def pt(x: float, y: float) -> tuple[float, float]:
    """(lon, lat) of a local point."""
    lat, lon = FRAME.to_geodetic(x, y)
    return (lon, lat)


def wkb_point(p: tuple[float, float]) -> str:
    return base64.b64encode(struct.pack("<BIdd", 1, 1, *p)).decode()


def wkb_line(pts: list[tuple[float, float]]) -> str:
    data = struct.pack("<BII", 1, 2, len(pts)) + b"".join(struct.pack("<dd", *p) for p in pts)
    return base64.b64encode(data).decode()


def wkb_polygon(rings: list[list[tuple[float, float]]]) -> str:
    data = struct.pack("<BII", 1, 3, len(rings))
    for ring in rings:
        data += struct.pack("<I", len(ring)) + b"".join(struct.pack("<dd", *p) for p in ring)
    return base64.b64encode(data).decode()


def osm(record: str, prop: str = "", between: list[float] | None = None) -> dict[str, Any]:
    return {"dataset": "OpenStreetMap", "property": prop, "record_id": record, "between": between}


A, B, C, D = pt(0, 0), pt(100, 0), pt(200, 0), pt(100, 100)


def segment_rows() -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Way 10 (A-B-C, a residential street, one way) split at B where way 20 (B-D, a
    bridge on a service road) meets it; segment s3 is way 30 and way 31 merged."""
    e, f = pt(300, 0), pt(400, 0)
    segments: list[dict[str, Any]] = [
        {
            "id": "s1",
            "subtype": "road",
            "class": "residential",
            "names": {"primary": "Main Street"},
            "geometry": wkb_line([A, pt(50, 1), B]),
            "sources": [osm("w10@3")],
            "access_restrictions": [
                {"access_type": "denied", "between": None, "when": {"heading": "backward"}}
            ],
        },
        {
            "id": "s2",
            "subtype": "road",
            "class": "residential",
            "names": {"primary": "Main Street"},
            "geometry": wkb_line([B, C]),
            "sources": [osm("w10@3")],
            "access_restrictions": [
                {"access_type": "denied", "between": None, "when": {"heading": "backward"}}
            ],
        },
        {
            "id": "s3",
            "subtype": "road",
            "class": "service",
            "subclass": "driveway",
            "geometry": wkb_line([B, D]),
            "sources": [osm("w20@1")],
            "road_flags": [{"between": None, "values": ["is_bridge"]}],
        },
        {
            "id": "s4",
            "subtype": "road",
            "class": "primary",
            "geometry": wkb_line([C, e, f]),
            "sources": [osm("w30@1", between=[0.0, 0.5]), osm("w31@1", between=[0.5, 1.0])],
            "road_flags": [{"between": [0.5, 1.0], "values": ["is_tunnel"]}],
        },
        {
            "id": "s5",
            "subtype": "road",
            "class": "unknown",
            "geometry": wkb_line([f, pt(500, 0)]),
            "sources": [{"dataset": "TomTom", "property": "", "record_id": "x"}],
        },
        {
            "id": "s6",
            "subtype": "rail",
            "class": "standard_gauge",
            "geometry": wkb_line([pt(0, 500), pt(500, 500)]),
            "sources": [osm("w40@2")],
        },
    ]
    connectors: list[dict[str, Any]] = [
        {"id": "c1", "geometry": wkb_point(A), "sources": [osm("n1@1")]},
        {"id": "c2", "geometry": wkb_point(B), "sources": [osm("n2@1")]},
        {"id": "c3", "geometry": wkb_point(C), "sources": [osm("n3@1")]},
        {"id": "c4", "geometry": wkb_point(D), "sources": []},
    ]
    return segments, connectors


def base_rows() -> list[dict[str, Any]]:
    square = [pt(1000, 1000), pt(1100, 1000), pt(1100, 1100), pt(1000, 1100), pt(1000, 1000)]
    hole = [pt(1040, 1040), pt(1060, 1040), pt(1060, 1060), pt(1040, 1060), pt(1040, 1040)]
    return [
        {
            "id": "g1",
            "geometry": wkb_polygon([square]),
            "source_tags": {"landuse": "grass"},
            "names": {"primary": "Town Green"},
            "sources": [osm("w500@2")],
        },
        {
            "id": "g2",
            "geometry": wkb_polygon([square, hole]),
            "source_tags": {"natural": "wood", "type": "multipolygon"},
            "sources": [osm("r600@1")],
        },
        {
            "id": "g3",
            "geometry": wkb_point(pt(1200, 1200)),
            "source_tags": {"natural": "tree"},
            "sources": [osm("n700@1")],
        },
        {
            "id": "g4",
            "geometry": wkb_point(pt(1300, 1300)),
            "source_tags": {"natural": "tree"},
            "sources": [{"dataset": "meta", "property": "", "record_id": "x"}],
        },
    ]


def division_rows() -> list[dict[str, Any]]:
    return [
        {
            "id": "d1",
            "subtype": "locality",
            "class": "city",
            "names": {"primary": "Sample City"},
            "geometry": wkb_point(pt(10, 10)),
            "sources": [osm("r900@3"), osm("n901@2", prop="/properties/geometry")],
        }
    ]


def store() -> overture_osm.OsmStore:
    segments, connectors = segment_rows()
    built, _ = overture_osm.build_store(
        {
            "transportation/segment": segments,
            "transportation/connector": connectors,
            "base/land": base_rows(),
            "divisions/division": division_rows(),
        }
    )
    return built


def test_roads_keep_their_osm_ids_and_split_at_the_same_junctions() -> None:
    data = overture_osm.answer(store(), roads.overpass_query(*BOX), "2026-11-18.0")
    raw = roads.parse_overpass(data)
    ways = {w.feature_id: w for w in raw.ways}
    assert sorted(ways) == ["osm:way/10", "osm:way/20", "osm:way/30", "osm:way/31"]
    assert ways["osm:way/10"].node_refs[0] == "osm:node/1"
    assert ways["osm:way/10"].node_refs[-1] == "osm:node/3"
    assert "osm:node/2" in ways["osm:way/10"].node_refs
    tags10 = ways["osm:way/10"].tag_map()
    assert tags10 == {"highway": "residential", "name": "Main Street", "oneway": "yes"}
    assert ways["osm:way/20"].tag_map() == {
        "highway": "service",
        "service": "driveway",
        "bridge": "yes",
    }
    assert "tunnel" not in ways["osm:way/30"].tag_map()
    assert ways["osm:way/31"].tag_map()["tunnel"] == "yes"
    graph = build_graph(raw, FRAME, EXT).graph
    assert sorted(e.id for e in graph.edges if e.source_id == "osm:way/10") == [
        "osm:way/10#0",
        "osm:way/10#1",
    ]
    doc = json.loads(data)
    assert doc["osm3s"]["timestamp_osm_base"] == "overture:2026-11-18.0"


def test_shape_points_and_rings_have_synthetic_ids_that_never_become_features() -> None:
    s = store()
    synthetic = [n for n in s.nodes if n >= overture_osm.SYNTHETIC_BASE]
    assert synthetic and all(n < 2 * overture_osm.SYNTHETIC_BASE for n in synthetic)
    data = overture_osm.answer(s, props.overpass_props_query(*props.props_bbox(FRAME, EXT)), "r")
    raw = props.parse_props_overpass(data)
    ids = {w.feature_id for w in raw.ways if w.tags} | {r.feature_id for r in raw.relations}
    assert "osm:way/500" in ids and "osm:relation/600" in ids
    assert all(int(i.rsplit("/", 1)[1]) < overture_osm.SYNTHETIC_BASE for i in ids)


def test_rows_with_no_osm_record_are_left_out() -> None:
    s = store()
    assert all(not tags.get("natural") or nid == 700 for nid, tags in s.node_tags.items())
    assert s.skipped.get("base row with no OSM record") == 1


def test_the_answer_does_not_depend_on_row_order() -> None:
    segments, connectors = segment_rows()
    rows = {"transportation/segment": segments, "transportation/connector": connectors}
    rows["base/land"] = base_rows()
    first, _ = overture_osm.build_store(rows)
    shuffled = {k: random.Random(3).sample(v, len(v)) for k, v in rows.items()}
    second, _ = overture_osm.build_store(shuffled)
    query = roads.overpass_query(*BOX)
    assert overture_osm.answer(first, query, "r") == overture_osm.answer(second, query, "r")


def test_place_nodes_take_the_osm_place_node_id() -> None:
    data = overture_osm.answer(
        store(), places.overpass_places_query(*places.places_bbox(FRAME, EXT)), "r"
    )
    raw = places.parse_places_overpass(data)
    assert [(p.feature_id, dict(p.tags)["name"]) for p in raw.points] == [
        ("osm:node/901", "Sample City")
    ]


def test_details_put_osm_tags_on_the_rebuilt_ways_and_add_missing_ones() -> None:
    s = store()
    pedestrian_far = pt(150, 50)
    lat_b, lon_b = B[1], B[0]
    lat_p, lon_p = pedestrian_far[1], pedestrian_far[0]
    answer = {
        "elements": [
            {"type": "way", "id": 10, "tags": {"highway": "residential", "lanes": "3"}},
            {"type": "node", "id": 2, "lat": lat_b, "lon": lon_b},
            {"type": "node", "id": 77, "lat": lat_p, "lon": lon_p},
            {"type": "way", "id": 50, "nodes": [2, 77], "tags": {"highway": "pedestrian"}},
        ]
    }
    tagged, added = overture_osm.overlay_tags(s, json.dumps(answer).encode())
    assert (tagged, added) == (1, 1)
    raw = roads.parse_overpass(overture_osm.answer(s, roads.overpass_query(*BOX), "r"))
    ways = {w.feature_id: w for w in raw.ways}
    assert ways["osm:way/10"].tag_map() == {"highway": "residential", "lanes": "3"}
    assert ways["osm:way/50"].node_refs[0] == "osm:node/2"


def _place_details(nodes: list[tuple[int, tuple[float, float], dict[str, str]]]) -> bytes:
    return json.dumps(
        {
            "elements": [
                {"type": "node", "id": nid, "lat": p[1], "lon": p[0], "tags": tags}
                for nid, p, tags in nodes
            ]
        },
        ensure_ascii=False,
    ).encode()


def _two_places() -> overture_osm.OsmStore:
    rows = [
        *division_rows(),
        {
            "id": "d2",
            "subtype": "locality",
            "class": "suburb",
            "names": {"primary": "Мурманск"},
            "geometry": wkb_point(pt(800, 800)),
            "sources": [osm("n902@5")],
        },
    ]
    built, _ = overture_osm.build_store({"divisions/division": rows})
    return built


def test_a_place_named_in_another_script_takes_osm_other_names() -> None:
    """docs/spikes/89: a division keeps only Overture's primary name, so a place named in
    Cyrillic lost its English name; the details give OpenStreetMap's own names back."""
    s = _two_places()
    osm_tags = {
        "place": "suburb",
        "name": "Мурманск",
        "name:en": "Murmansk",
        "name:ru": "Мурманск",
        "int_name": "Murmansk",
        "alt_name": "Murman",
        "population": "270000",
        "wikidata": "Q1",
    }
    details = _place_details([(902, pt(800, 800), osm_tags)])
    overture_osm.overlay_tags(s, details)
    assert s.node_tags[902] == {
        "place": "suburb",
        "name": "Мурманск",
        "name:en": "Murmansk",
        "name:ru": "Мурманск",
        "int_name": "Murmansk",
        "alt_name": "Murman",
    }
    raw = places.parse_places_overpass(
        overture_osm.answer(s, places.overpass_places_query(*places.places_bbox(FRAME, EXT)), "r")
    )
    got = {p.feature_id: dict(p.tags) for p in raw.points}
    # The places stage keeps the keys it reads: name:en and alt_name, not name:ru.
    assert got["osm:node/902"]["name:en"] == "Murmansk"
    assert "name:ru" not in got["osm:node/902"]


def test_a_place_named_in_latin_keeps_exactly_its_tags() -> None:
    """A map whose names are Latin gets the same answers as before the rule."""
    plain = _two_places()
    s = _two_places()
    osm_tags = {
        "place": "city",
        "name": "Sample City",
        "name:en": "Sample",
        "short_name": "SC",
        "alt_name": "Old Sample",
    }
    before = overture_osm.answer(
        plain, places.overpass_places_query(*places.places_bbox(FRAME, EXT)), "r"
    )
    overture_osm.overlay_tags(s, _place_details([(901, pt(10, 10), osm_tags)]))
    assert s.node_tags[901] == {"place": "city", "name": "Sample City"}
    query = places.overpass_places_query(*places.places_bbox(FRAME, EXT))
    assert overture_osm.answer(s, query, "r") == before
    # Accents are Latin too; a name with no letters is left alone.
    assert overture_osm.other_names({"name": "Zürich"}, {"name:en": "Zurich"}) == {}
    assert overture_osm.other_names({"name": "146"}, {"name:en": "x"}) == {}
    assert overture_osm.other_names({}, {"name:en": "x"}) == {}
    # Only names, never other keys, and never over a key the element has.
    assert overture_osm.other_names(
        {"name": "Тбилиси", "alt_name": "own"}, {"alt_name": "osm", "name:en": "Tbilisi", "x": "y"}
    ) == {"name:en": "Tbilisi"}


def test_details_query_is_one_combinable_request() -> None:
    query = osm_details.overpass_details_query(*BOX)
    assert overpass_batch.parse_query(query) is not None
    assert "out tags;" in query and 'node["advertising"]' in query


def test_ring_areas_cover_every_known_cell() -> None:
    codes = np.full((600, 600), 10, dtype=np.uint8)
    codes[:, 300:] = 40
    cover = WorldCover(codes, round((LON - 0.025) * 12000), round((LAT + 0.025) * 12000), (), ())
    classes = ring_cover.cell_classes(cover, FRAME, 2.0)
    assert set(np.unique(classes)) == {10, 40}
    rects = ring_cover.rectangles(classes)
    painted = np.zeros(classes.shape, dtype=bool)
    for r0, c0, r1, c1, _ in rects:
        assert not painted[r0:r1, c0:c1].any()
        painted[r0:r1, c0:c1] = True
    assert painted.all()
    doc = json.loads(ring_cover.ring_answer(cover, FRAME, 2.0))
    assert doc["osm3s"]["timestamp_osm_base"].startswith("worldcover:")


class Net:
    """Overpass answers every combined request with empty parts; Overture is faked."""

    def __init__(self, base: str = "2026-11-29T00:00:00Z") -> None:
        self.posts: list[str] = []
        self.base = base

    def post(self, url: str, body: bytes) -> bytes:
        query = overpass_batch.query_of(body) or ""
        self.posts.append(query)
        parts = query.count("make saearth_part")
        elements: list[dict[str, Any]] = [
            {"type": "saearth_part", "id": 1, "tags": {"index": str(k)}} for k in range(parts)
        ]
        return json.dumps(
            {"osm3s": {"timestamp_osm_base": self.base}, "elements": elements}
        ).encode()

    def get(self, url: str, byte_range: tuple[int, int] | None = None) -> bytes:
        raise OSError("network unavailable: test")

    def download(self, url: str, dest: Path) -> bool:
        return False


def test_an_overture_map_asks_overpass_once_and_converts_the_rest(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    segments, connectors = segment_rows()
    rows: dict[str, tuple[dict[str, Any], ...]] = {k: () for k in overture_osm.STORE_TYPES}
    rows.update(
        {
            "transportation/segment": tuple(segments),
            "transportation/connector": tuple(connectors),
            "base/land": tuple(base_rows()),
            "divisions/division": tuple(division_rows()),
        }
    )
    monkeypatch.setattr(mapdata, "overture_rows", lambda *a, **k: rows)
    net = Net()
    out = mapdata.fetch(
        tmp_path,
        LAT,
        LON,
        6.0,
        "2026-11-18.0",
        progress=lambda f, m: None,
        net=mapdata.Network(net.post, net.get, net.download),
        sleep=lambda s: None,
        data_source=mapdata.OVERTURE,
    )
    states = {o.id: o for o in out}
    assert len(net.posts) == 1  # one combined request; no ring request (ring_km 0)
    assert "out tags;" in net.posts[0]  # the details part
    assert net.posts[0].count("make saearth_part") == 6  # five gaps and the details
    # The roads go out only as tags (the details), never with their geometry.
    assert net.posts[0].count('way["highway"~') == 1
    for sid in ("roads", "water", "land_use", "kit", "districts", "railways"):
        assert states[sid].state == "fetched", states[sid]
    roads_query = mapdata.capture_queries("roads", FRAME, EXT, "2026-11-18.0")[0]
    base = mapdata.entry_source(tmp_path, roads_query)
    assert base is not None and base.startswith("overture:2026-11-18.0+osm:")
    raw = roads.fetch_roads(tmp_path, *BOX, post=mapdata.OFFLINE.post).raw
    assert {w.feature_id for w in raw.ways} >= {"osm:way/10", "osm:way/20"}


def test_a_map_fetched_from_overpass_stays_on_overpass(tmp_path: Path) -> None:
    assert mapdata.map_data_source(tmp_path, LAT, LON, 6.0, "2026-11-18.0") == mapdata.OVERTURE
    net = Net()
    mapdata.fetch(
        tmp_path,
        LAT,
        LON,
        6.0,
        "2026-11-18.0",
        only=["roads"],
        progress=lambda f, m: None,
        net=mapdata.Network(net.post, net.get, net.download),
        sleep=lambda s: None,
    )
    assert mapdata.map_data_source(tmp_path, LAT, LON, 6.0, "2026-11-18.0") == mapdata.OVERPASS_ONLY


def run_overture(cache: Path, net: Net) -> dict[str, mapdata.Outcome]:
    out = mapdata.fetch(
        cache,
        LAT,
        LON,
        6.0,
        "2026-11-18.0",
        progress=lambda f, m: None,
        net=mapdata.Network(net.post, net.get, net.download),
        sleep=lambda s: None,
        data_source=mapdata.OVERTURE,
    )
    return {o.id: o for o in out}


def test_when_the_overture_files_fail_overpass_gets_one_more_request_not_six(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail(*args: Any, **kwargs: Any) -> None:
        raise OSError("network unavailable: test")

    monkeypatch.setattr(mapdata, "overture_rows", fail)
    net = Net()
    states = run_overture(tmp_path, net)
    assert len(net.posts) == 2
    assert 'way["highway"~' in net.posts[1] and "(._;>;);" in net.posts[1]
    for sid in ("roads", "water", "land_use", "kit", "districts"):
        assert states[sid].state == "fetched", states[sid]
    query = mapdata.capture_queries("roads", FRAME, EXT, "2026-11-18.0")[0]
    assert mapdata.entry_source(tmp_path, query) == "2026-11-29T00:00:00Z"


def test_details_from_a_stale_mirror_are_not_put_on_the_roads() -> None:
    assert mapdata.stale_details("2026-06-01T08:52:28Z", "2026-11-18.0")
    assert not mapdata.stale_details("2026-11-29T07:48:32Z", "2026-11-18.0")
    assert not mapdata.stale_details(None, "2026-11-18.0")


def test_details_ask_for_place_nodes_and_named_campuses() -> None:
    query = osm_details.overpass_details_query(*BOX)
    assert 'node["place"~"^(' in query and "village" in query
    assert 'nwr["amenity"~"^(college|grave_yard|hospital' in query


def test_new_maps_are_pinned_to_overture_and_old_maps_to_overpass(
    ctx: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    from saearth.api import REGISTRY
    from saearth.build.options import BuildOptions

    monkeypatch.setattr(mapdata, "overture_rows", lambda *a, **k: {})
    real = mapdata.fetch
    net = Net()

    def fake(*args: Any, **kwargs: Any) -> list[mapdata.Outcome]:
        return real(*args, **{**kwargs, "net": mapdata.Network(net.post, net.get, net.download)})

    monkeypatch.setattr(mapdata, "fetch", fake)
    new = REGISTRY.call(ctx, "create_map", {"name": "New Town", "lat": LAT, "lon": LON})
    described = REGISTRY.call(ctx, "describe_data_sources", {"lat": LAT, "lon": LON})
    assert described["data_source"] == "overture"
    assert any(s["id"] == "details" for s in described["sources"])
    result = REGISTRY.call(ctx, "fetch_map_data", {"map_id": new["map_id"]})
    assert result["data_source"] == "overture"
    recipe = ctx.library.open_map(new["map_id"]).recipe
    assert recipe.settings["map_data"] == "overture"
    BuildOptions.from_recipe(recipe.ring_km, recipe.settings)  # the setting is accepted

    # An area whose roads came from Overpass (as every map before spike 71) stays there.
    lat2, lon2 = LAT + 0.5, LON
    mapdata.fetch(
        ctx.library.cache_dir,
        lat2,
        lon2,
        6.0,
        "2026-11-18.0",
        only=["roads"],
        progress=lambda f, m: None,
        data_source=mapdata.OVERPASS_ONLY,
    )
    old = REGISTRY.call(ctx, "create_map", {"name": "Old Town", "lat": lat2, "lon": lon2})
    assert REGISTRY.call(ctx, "fetch_map_data", {"map_id": old["map_id"]})["data_source"] == (
        "overpass"
    )
    assert ctx.library.open_map(old["map_id"]).recipe.settings["map_data"] == "overpass"
    pinned = REGISTRY.call(
        ctx, "describe_data_sources", {"lat": lat2, "lon": lon2, "map_id": old["map_id"]}
    )
    assert pinned["data_source"] == "overpass"
    assert not any(s["id"] == "details" for s in pinned["sources"])


def test_a_stale_mirror_answer_is_reported_and_not_kept(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    segments, connectors = segment_rows()
    rows: dict[str, tuple[dict[str, Any], ...]] = {k: () for k in overture_osm.STORE_TYPES}
    rows["transportation/segment"] = tuple(segments)
    rows["transportation/connector"] = tuple(connectors)
    monkeypatch.setattr(mapdata, "overture_rows", lambda *a, **k: rows)
    states = run_overture(tmp_path, Net("2026-06-01T08:52:28Z"))
    assert states["details"].state == "failed" and states["details"].retryable
    assert "old copy" in states["details"].message
    assert states["roads"].state == "fetched"
    query = mapdata.capture_queries("roads", FRAME, EXT, "2026-11-18.0")[0]
    assert mapdata.entry_source(tmp_path, query) == "overture:2026-11-18.0"
    assert not mapdata.is_cached("details", tmp_path, FRAME, EXT, "2026-11-18.0")
