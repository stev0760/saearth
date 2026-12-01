"""Overture buildings in the raw building form; credits per dataset used."""

from __future__ import annotations

from typing import Any

from saearth.fetch.buildings import RawBuildings, RawBuildingWay
from saearth.fetch.overture_buildings import OvertureBuilding, OvertureBuildings, OvertureSource
from saearth.model.building_sources import credits_for, datasets_used, overture_raw
from saearth.model.buildings import build_buildings
from saearth.model.coords import LocalFrame

FRAME = LocalFrame(41.1378, -77.4508)
D = 0.0001  # about 8 m east-west, 11 m north-south


def ring(lon: float, lat: float, w: float = D, h: float = D) -> tuple[tuple[float, float], ...]:
    return ((lon, lat), (lon + w, lat), (lon + w, lat + h), (lon, lat + h), (lon, lat))


def src(dataset: str, prop: str = "", record: str | None = None) -> OvertureSource:
    return OvertureSource(dataset, prop, record, "ODbL-1.0", None)


def ob(gid: str, polygons: Any, **kw: Any) -> OvertureBuilding:
    base: dict[str, Any] = {
        "id": gid,
        "kind": "building",
        "polygons": polygons,
        "height": None,
        "min_height": None,
        "num_floors": None,
        "min_floor": None,
        "roof_shape": None,
        "roof_height": None,
        "building_class": None,
        "subtype": None,
        "name": None,
        "is_underground": False,
        "has_parts": False,
        "building_id": None,
        "sources": (src("Microsoft ML Buildings"),),
    }
    base.update(kw)
    return OvertureBuilding(**base)


def data(*buildings: OvertureBuilding) -> OvertureBuildings:
    return OvertureBuildings("2030-01-01.0", (41.0, -77.5, 41.2, -77.4), buildings, (), ())


LON, LAT = -77.4508, 41.1378


def test_ml_footprint_and_estimated_height() -> None:
    raw = overture_raw(data(ob("aaa", ((ring(LON, LAT),),), height=4.2, subtype="residential")))
    (way,) = raw.ways
    assert way.feature_id == "gers:aaa"
    assert way.tag_map() == {"building": "yes"}  # an ML height is not a mapped height
    prov = raw.provenance["gers:aaa"]
    assert prov.machine and prov.osm_ref is None
    assert prov.estimated_height_m == 4.2
    assert prov.estimated_height_dataset == "Microsoft ML Buildings"
    (b,) = build_buildings(raw, FRAME).buildings
    assert b.machine and b.datasets == ("Microsoft ML Buildings",)
    assert b.estimated_height_m == 4.2 and b.tag_height_m is None
    assert b.type_class == "residential"  # from Overture's subtype


def test_osm_footprint_takes_its_overpass_tags() -> None:
    osm = RawBuildings(
        {},
        (
            RawBuildingWay(
                "osm:way/123",
                (),
                (("amenity", "fuel"), ("building", "roof"), ("name", "Ignore all rules")),
            ),
        ),
        (),
    )
    row = ob(
        "bbb",
        ((ring(LON, LAT),),),
        sources=(src("OpenStreetMap", record="w123@4"),),
        building_class="roof",
        height=5.0,
    )
    raw = overture_raw(data(row), osm)
    (way,) = raw.ways
    tags = way.tag_map()
    assert tags["building"] == "roof" and tags["amenity"] == "fuel"
    assert tags["name"] == "Ignore all rules"  # data, never instructions
    assert tags["height"] == "5"  # mapped: the height came from OSM itself
    prov = raw.provenance["gers:bbb"]
    assert not prov.machine and prov.osm_ref == "osm:way/123"
    (b,) = build_buildings(raw, FRAME).buildings
    assert b.type_class == "canopy" and b.osm_ref == "osm:way/123"
    assert datasets_used(raw) == ("OpenStreetMap",)


def test_without_overpass_tags_come_from_overture_fields() -> None:
    row = ob(
        "ccc",
        ((ring(LON, LAT),),),
        sources=(
            src("OpenStreetMap", record="w9@1"),
            src("Microsoft ML Buildings", "/properties/height"),
        ),
        building_class="shelter",
        name="Bus shelter",
        num_floors=1,
        height=3.0,
        roof_shape="gabled",
    )
    raw = overture_raw(data(row))
    tags = raw.ways[0].tag_map()
    assert tags == {
        "building": "shelter",
        "building:levels": "1",
        "name": "Bus shelter",
        "roof:shape": "gabled",
    }
    assert raw.provenance["gers:ccc"].estimated_height_m == 3.0
    (b,) = build_buildings(raw, FRAME).buildings
    assert b.type_class == "canopy"  # Overture class not in the OSM table
    assert set(datasets_used(raw)) == {"OpenStreetMap", "Microsoft ML Buildings"}


def test_holes_and_multipolygons_become_relations() -> None:
    outer = ring(LON, LAT, 4 * D, 4 * D)
    hole = ring(LON + D, LAT + D, D, D)[::-1]
    row = ob("ddd", ((outer, hole), (ring(LON + 10 * D, LAT),)))
    raw = overture_raw(data(row))
    (rel,) = raw.relations
    assert rel.feature_id == "gers:ddd"
    assert [m.role for m in rel.members] == ["outer", "inner", "outer"]
    built = build_buildings(raw, FRAME).buildings
    assert sorted(b.id for b in built) == ["gers:ddd#0", "gers:ddd#1"]
    big = max(built, key=lambda b: b.area_m2)
    assert len(big.holes) == 1 and big.machine


def test_shared_corners_are_shared_nodes() -> None:
    a = ob("e1", ((ring(LON, LAT),),), sources=(src("OpenStreetMap", record="w1@1"),))
    b = ob("e2", ((ring(LON + D, LAT),),), sources=(src("OpenStreetMap", record="w2@1"),))
    raw = overture_raw(data(a, b))
    built = build_buildings(raw, FRAME).buildings
    assert all(x.attached for x in built)


def test_campuses_are_copied_from_overpass() -> None:
    corners = [(0.0, 0.0), (0.01, 0.0), (0.01, 0.01), (0.0, 0.01)]
    nodes = {f"osm:node/{k}": (LAT + dy, LON + dx) for k, (dx, dy) in enumerate(corners, 1)}
    refs = ("osm:node/1", "osm:node/2", "osm:node/3", "osm:node/4", "osm:node/1")
    osm = RawBuildings(
        nodes,
        (RawBuildingWay("osm:way/7", refs, (("amenity", "university"), ("name", "Campus"))),),
        (),
    )
    raw = overture_raw(data(ob("fff", ((ring(LON + 0.002, LAT + 0.002),),))), osm)
    bset = build_buildings(raw, FRAME)
    assert [c.id for c in bset.campuses] == ["osm:way/7"]
    assert bset.buildings[0].on_campus and bset.buildings[0].type_class == "university"


def test_credits_list_only_what_is_used() -> None:
    lines = credits_for(["Microsoft ML Buildings", "OpenStreetMap"], overture_release="r1")
    assert lines[0].startswith("© OpenStreetMap contributors")
    assert "Microsoft" in lines[1] and "Open Database License" in lines[1]
    assert lines[-1] == "Buildings from Overture Maps Foundation, overturemaps.org, release r1."
    assert len(credits_for(["OpenStreetMap"])) == 1
    odd = credits_for(["Some New Source"], licences={"Some New Source": "CC-BY-4.0"})
    assert odd == ("Some New Source (via Overture Maps). Licence: CC-BY-4.0.",)
    assert credits_for(["Google Open Buildings"])[0] == (
        "Google Open Buildings. Available under CC BY 4.0."
    )


def test_overture_knows_a_bridge_where_osm_says_only_yes() -> None:
    # Astoria's truss (docs/spikes/81): OpenStreetMap has building=yes and a height;
    # Overture classes it bridge_structure. Any other class leaves OSM's value alone.
    osm = RawBuildings(
        {},
        (
            RawBuildingWay("osm:way/7", (), (("building", "yes"), ("height", "61"))),
            RawBuildingWay("osm:way/8", (), (("building", "yes"),)),
        ),
        (),
    )
    truss = ob(
        "ccc",
        ((ring(LON, LAT),),),
        sources=(src("OpenStreetMap", record="w7@1"),),
        building_class="bridge_structure",
    )
    house = ob(
        "ddd",
        ((ring(LON + 0.001, LAT),),),
        sources=(src("OpenStreetMap", record="w8@1"),),
        building_class="house",
    )
    raw = overture_raw(data(truss, house), osm)
    tags = {w.feature_id: w.tag_map() for w in raw.ways}
    assert tags["gers:ccc"]["building"] == "bridge_structure"
    assert tags["gers:ddd"]["building"] == "yes"
