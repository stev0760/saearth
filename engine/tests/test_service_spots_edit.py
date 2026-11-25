"""Service spots: airfield sites placed on their paving, and turning and moving spots
(candidates and spots added by hand) through move_service_spot. Synthetic data only."""

from __future__ import annotations

from typing import Any

import numpy as np
import pytest

from saearth.api import REGISTRY, EngineContext, EngineError
from saearth.cli.main import EXIT_OK, main
from saearth.edits import EditLog
from saearth.generate.parking import AirArea, AirfieldSurface, AirStrip
from saearth.generate.poi_candidates import AIRFIELD_REACH_M, airfield_spot, find_candidates
from saearth.generate.poi_rules import parse_service_rules
from saearth.library import Library
from test_poi_candidates import place, scan, street, write_layer

AIR_RULES = parse_service_rules(
    """
scale reference_density=10 min_density=0.5 max_density=2 stock_area_km2=1
service air label="Air" stock=1 min=1 max=1 spacing=3000 entry=area
service food label="Food" stock=1 min=1 max=2 spacing=0 entry=door
rule air real 1.0 aeroway=aerodrome
rule air real 0.9 overture:taxonomy=airport
rule food substitute 0.5 amenity=fast_food
""",
    "test",
)
EXTENT = (-3000.0, 3000.0)


def box(x0: float, y0: float, x1: float, y1: float) -> np.ndarray:
    return np.array([(x0, y0), (x1, y0), (x1, y1), (x0, y1)], dtype=np.float64)


def strip(sid: str, pts: list[tuple[float, float]], surface: str | None) -> AirStrip:
    return AirStrip(sid, "runway", np.array(pts, dtype=np.float64), 30.0, "default", surface, None)


def field(
    aprons: list[AirArea],
    runways: list[AirStrip],
    outline: tuple[np.ndarray, ...] | None = None,
) -> AirfieldSurface:
    drome = ("osm:way/50" if outline else "osm:node/50", "Field", outline, (0.0, 0.0))
    return AirfieldSurface(tuple(runways), tuple(aprons), (drome,))


def test_airfield_spot_prefers_the_largest_apron_then_runways() -> None:
    small = AirArea("osm:way/2", "apron", (box(100, 100, 140, 140),), None)
    big = AirArea("osm:way/3", "apron", (box(300, -50, 500, 50),), "concrete")
    grass = AirArea("osm:way/4", "apron", (box(-400, 0, -100, 300),), "grass")
    far = AirArea("osm:way/5", "apron", (box(5000, 0, 5400, 400),), None)
    paved = strip("osm:way/10", [(-500.0, -200.0), (500.0, -200.0)], "asphalt")
    long_grass = strip("osm:way/11", [(-900.0, -400.0), (900.0, -400.0)], "grass")

    spot = airfield_spot(["osm:node/50"], 0.0, 0.0, field([small, big, grass, far], [paved]))
    assert spot is not None and spot[:2] == (400.0, 0.0) and "osm:way/3" in spot[2]

    # No apron: the paved runway's middle, before a longer grass one.
    spot = airfield_spot(["osm:node/50"], 0.0, 0.0, field([grass], [long_grass, paved]))
    assert spot is not None and spot[:2] == (0.0, -200.0) and "osm:way/10" in spot[2]
    spot = airfield_spot(["osm:node/50"], 0.0, 0.0, field([], [long_grass]))
    assert spot is not None and spot[:2] == (0.0, -400.0)

    # Nothing in reach.
    assert airfield_spot(["osm:node/50"], 0.0, 0.0, field([far], [])) is None
    assert AIRFIELD_REACH_M < 5000

    # An aerodrome mapped as an area keeps only the paving inside its outline.
    outline = (box(-200, -300, 200, 200),)
    spot = airfield_spot(["osm:way/50"], 0.0, 0.0, field([small, big], [paved], outline))
    assert spot is not None and spot[:2] == (120.0, 120.0)


def test_scan_puts_the_airfield_on_its_apron() -> None:
    places = [
        place("osm:node/50", 0.0, 0.0, {"aeroway": "aerodrome", "name": "Field"}),
        place("osm:node/60", 50.0, 0.0, {"amenity": "fast_food"}),
    ]
    apron = AirArea("osm:way/3", "apron", (box(300, -50, 500, 50),), None)
    plain = find_candidates(places, [], street(), AIR_RULES, EXTENT)
    paved = find_candidates(places, [], street(), AIR_RULES, EXTENT, airfields=field([apron], []))
    before = plain.candidates["air"][0]
    after = paved.candidates["air"][0]
    assert (before.x, before.y) == (0.0, 0.0)
    assert after.id == before.id == "air/osm:node/50"  # hand choices stay keyed
    assert (after.x, after.y) == (400.0, 0.0)
    assert any("apron osm:way/3" in r for r in after.reasons)
    # A door-entry service near the apron is not moved.
    assert paved.candidates["food"][0].x == plain.candidates["food"][0].x == 50.0


def picks(ctx: EngineContext, map_id: str, service: str) -> list[dict[str, Any]]:
    sel = REGISTRY.call(ctx, "get_service_selection", {"map_id": map_id, "service": service})
    return list(sel["services"][0]["picks"])


def test_turn_and_move_keep_each_other(ctx: EngineContext, library: Library) -> None:
    map_id = write_layer(library, scan())
    sid = "spray/b:ind"
    REGISTRY.call(
        ctx, "move_service_spot", {"map_id": map_id, "candidate_id": sid, "heading_deg": 45.0}
    )
    p = next(p for p in picks(ctx, map_id, "spray") if p["id"] == sid)
    original = p["position"]
    assert (p["origin"], p["heading_deg"]) == ("chosen", 45.0)  # turned in place

    REGISTRY.call(
        ctx, "move_service_spot", {"map_id": map_id, "candidate_id": sid, "x": -290.0, "y": -10.0}
    )
    p = next(p for p in picks(ctx, map_id, "spray") if p["id"] == sid)
    assert (p["origin"], p["position"], p["heading_deg"]) == ("moved", [-290.0, -10.0], 45.0)
    assert original != [-290.0, -10.0]

    REGISTRY.call(
        ctx, "move_service_spot", {"map_id": map_id, "candidate_id": sid, "heading_deg": -90.0}
    )
    p = next(p for p in picks(ctx, map_id, "spray") if p["id"] == sid)
    assert (p["position"], p["heading_deg"]) == ([-290.0, -10.0], 270.0)

    # Reset clears position and heading together.
    REGISTRY.call(ctx, "clear_service_choice", {"map_id": map_id, "spot_id": sid})
    sel = REGISTRY.call(ctx, "get_service_selection", {"map_id": map_id})
    assert all(
        p["id"] != sid or p["origin"] == "default" for s in sel["services"] for p in s["picks"]
    )

    for bad in ({"x": 1.0}, {}, {"x": 9000.0, "y": 0.0}):
        with pytest.raises(EngineError):
            REGISTRY.call(ctx, "move_service_spot", {"map_id": map_id, "candidate_id": sid, **bad})


def test_added_spots_move_and_turn_under_their_id(ctx: EngineContext, library: Library) -> None:
    map_id = write_layer(library, scan())
    added = REGISTRY.call(
        ctx,
        "add_service_spot",
        {"map_id": map_id, "service": "guns", "x": 1.0, "y": 2.0, "note": "by the river"},
    )
    spot = added["spot_id"]
    REGISTRY.call(
        ctx, "move_service_spot", {"map_id": map_id, "candidate_id": spot, "x": 30.0, "y": 40.0}
    )
    REGISTRY.call(
        ctx, "move_service_spot", {"map_id": map_id, "candidate_id": spot, "heading_deg": 180.0}
    )
    p = next(p for p in picks(ctx, map_id, "guns") if p["id"] == spot)
    assert (p["origin"], p["position"], p["heading_deg"], p["note"]) == (
        "added",
        [30.0, 40.0],
        180.0,
        "by the river",
    )
    entries = EditLog(library.open_map(map_id).edits_path).effective()
    assert [(e.op, e.feature) for e in entries] == [("add", spot), ("set", spot), ("set", spot)]

    markers = REGISTRY.call(
        ctx, "list_map_markers", {"map_id": map_id, "layers": ["service_picks"]}
    )
    m = next(m for m in markers["layers"][0]["markers"] if m["id"] == f"service:{spot}")
    assert m["movable"] and m["state"] == "added" and m["heading_deg"] == 180.0
    pick = next(m for m in markers["layers"][0]["markers"] if m["kind"] == "spray")
    assert pick["data"]["street_heading_deg"] == pick["data"]["candidate"]["door"]["heading_deg"]

    # Removing an added spot takes it away entirely.
    REGISTRY.call(ctx, "clear_service_choice", {"map_id": map_id, "spot_id": spot})
    assert all(p["id"] != spot for p in picks(ctx, map_id, "guns"))


def test_cli_turns_a_spot(capsys: pytest.CaptureFixture[str], library: Library) -> None:
    map_id = write_layer(library, scan())
    root = str(library.root)
    args = ["--library", root, "services", "move", map_id, "spray/b:ind", "--heading", "90"]
    assert main(args) == EXIT_OK
    capsys.readouterr()
    entries = EditLog(library.open_map(map_id).edits_path).effective()
    assert dict(entries[-1].props) == {"state": "chosen", "heading_deg": 90.0}
