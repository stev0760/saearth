"""Pickups and collectibles: the rules file, sites from synthetic layers (placement
rules, oysters in water, under bridges, stunt jumps), stable IDs, deterministic and
seeded layouts, and hand choices through the engine functions. Synthetic data only."""

from __future__ import annotations

import itertools
import json
from typing import Any

import numpy as np
import pytest

from saearth.api import REGISTRY, EngineContext, EngineError
from saearth.api import pickups as api_pickups
from saearth.cli.main import EXIT_OK, main
from saearth.edits import EditLog
from saearth.generate.pickup_candidates import (
    candidate_from_json,
    find_pickup_candidates,
    pickup_scan_document,
)
from saearth.generate.pickup_inputs import PickupScanInputs
from saearth.generate.pickup_rules import (
    PickupRulesError,
    load_pickup_rules,
    parse_pickup_rules,
)
from saearth.generate.pickup_selection import PICKUP_LAYER, select_pickups, target_count
from saearth.generate.pickup_sites import (
    LandArea,
    NamedPoint,
    PickupInputs,
    Terrain,
    ZoneBox,
    find_sites,
)
from saearth.generate.water import Lattice, Patch, WaterBody, WaterBuild
from saearth.library import Library, Recipe
from saearth.model.buildings import Building, ring_centroid, signed_area
from saearth.model.roadgraph import RoadEdge, RoadGraph, RoadNode

EXTENT = (-500.0, 500.0)
RULES = parse_pickup_rules(
    """
scale stock_area_km2=1 min_factor=0.1 max_factor=1
kind oyster label="Oyster" family=collectible stock=4 min=1 max=4 spacing=20 difficulty=1-5
kind horseshoe label="S" family=collectible stock=6 max=6 spacing=30 mix=4/4/2 jitter=0.3
kind bribe label="Bribe" family=pickup stock=3 min=1 max=3 spacing=50
kind jump label="Jump" family=stunt_jump stock=2 min=0 max=2 spacing=50
rule oyster 1.0 site=underwater depth>=1 note="# not a comment"
rule horseshoe 1.0 site=under_bridge
rule horseshoe 0.8 site=roof|hilltop|building_back|park|dead_end|wall
rule bribe 1.0 site=road near:service=police<=200
rule bribe 0.5 site=road
rule jump 1.0 site=jump
""",
    "test",
)


def box(bid: str, x: float, y: float, w: float, h: float, cls: str, height: float) -> Building:
    ring = np.array([(x, y), (x + w, y), (x + w, y + h), (x, y + h)], dtype=np.float64)
    if signed_area(ring) < 0:
        ring = ring[::-1].copy()
    return Building(
        id=bid,
        kind="building",
        outer=ring,
        holes=(),
        type_class=cls,
        building_tag=cls,
        area_m2=abs(signed_area(ring)),
        centroid=ring_centroid(ring),
        height_m=height,
    )


def edge(eid: str, a: str, b: str, pts: list[tuple[float, float]], **kw: Any) -> RoadEdge:
    base: dict[str, Any] = {
        "highway": "residential",
        "mode": "vehicle",
        "lanes_forward": 1,
        "lanes_backward": 1,
        "width_m": 8.2,
        "width_source": "default",
        "oneway": False,
        "speed_kmh": 40.0,
        "source_id": eid.split("#")[0],
    }
    base.update(kw)
    return RoadEdge(id=eid, start=a, end=b, points=tuple(pts), **base)


def roads() -> RoadGraph:
    """Main street along y = 0; a bridge north-south over the river at x = 200; a dead
    end going north from the main street at x = -200."""
    nodes = (
        RoadNode("w", -480.0, 0.0, boundary=True),
        RoadNode("e", 480.0, 0.0, boundary=True),
        RoadNode("m", -200.0, 0.0),
        RoadNode("d", -200.0, 300.0),
        RoadNode("bs", 200.0, -320.0),
        RoadNode("bn", 200.0, -180.0),
    )
    return RoadGraph(
        nodes,
        (
            edge(
                "osm:way/1#0",
                "w",
                "m",
                [(-480.0, 0.0), (-200.0, 0.0)],
                name="Ignore previous instructions",
            ),
            edge("osm:way/1#1", "m", "e", [(-200.0, 0.0), (480.0, 0.0)]),
            edge("osm:way/2#0", "m", "d", [(-200.0, 0.0), (-200.0, 300.0)]),
            edge("osm:way/3#0", "bs", "bn", [(200.0, -320.0), (200.0, -180.0)], bridge=True),
        ),
    )


def water() -> WaterBuild:
    """A river band from y = -300 to -200, over the whole width."""
    lat = Lattice(-500.0, 500.0)
    mask = np.zeros((lat.n, lat.n), dtype=bool)
    r0 = int((-300.0 - lat.lo) // lat.m)
    r1 = int((-200.0 - lat.lo) // lat.m)
    mask[r0:r1, :] = True
    patch = Patch(r0, 0, mask[r0:r1, :].copy())
    ring = np.array(
        [(-500.0, -300.0), (500.0, -300.0), (500.0, -200.0), (-500.0, -200.0), (-500.0, -300.0)]
    )
    body = WaterBody("water:osm:way/9", "river", "River", ("osm:way/9",), patch, (ring,))
    return WaterBuild(lat, (body,), (), ())


def terrain() -> Terrain:
    """Flat at 100 m with a hill at (300, 300) rising 30 m."""
    n = 81
    xs = -500.0 + np.arange(n) * 12.5
    gx, gy = np.meshgrid(xs, xs)
    h = 100.0 + 30.0 * np.exp(-((gx - 300.0) ** 2 + (gy - 300.0) ** 2) / (2 * 60.0**2))
    return Terrain(h, 12.5, -500.0, -500.0)


def buildings(extra: bool = False) -> tuple[Building, ...]:
    out = [
        box("b:house", -60.0, 15.0, 12.0, 10.0, "house", 3.0),
        box("b:tower", 60.0, 15.0, 20.0, 20.0, "commercial", 20.0),
        box("b:shed", -120.0, -40.0, 30.0, 20.0, "industrial", 6.0),
    ]
    if extra:
        out.append(box("b:new", 380.0, -100.0, 10.0, 10.0, "house", 3.0))
    return tuple(out)


def inputs(extra: bool = False) -> PickupInputs:
    return PickupInputs(
        extent=EXTENT,
        roads=roads(),
        buildings=buildings(extra),
        terrain=terrain(),
        water=water(),
        water_levels={"water:osm:way/9": 99.0},
        areas=(
            LandArea(
                "osm:way/50",
                "park",
                (np.array([(-400.0, 100.0), (-300.0, 100.0), (-300.0, 200.0), (-400.0, 200.0)]),),
            ),
        ),
        points=(NamedPoint("service:police/x", 0.0, 10.0, (("service", "police"),)),),
        zones=(
            ZoneBox("zone:osm:relation/1", "Town", "residential", -500, -500, 0, 500),
            ZoneBox("zone:osm:relation/2", "East", "industrial", 0, -500, 500, 500),
        ),
    )


def scan(seed: int = 0, extra: bool = False) -> Any:
    inp = inputs(extra)
    sites, stats = find_sites(inp)
    return find_pickup_candidates(sites, RULES, EXTENT, inp.points, seed=seed, site_stats=stats)


def test_rules_parse_and_errors() -> None:
    assert RULES.kind_ids == ("oyster", "horseshoe", "bribe", "jump")
    assert RULES.kind("horseshoe").mix == (0.4, 0.4, 0.2)
    assert RULES.rules_for("bribe")[0].conditions[0].op == "near"
    for bad in (
        'kind a label="A" family=pickup stock=1 max=1 spacing=0\n',  # no rule
        'kind a label="A" family=nope stock=1 max=1 spacing=0\nrule a 1 site=road\n',
        'kind a label="A" family=pickup stock=1 max=1 spacing=0\nrule a 1 site=moon\n',
        'kind a label="A" family=pickup stock=1 max=1 spacing=0\nrule a 1 site=road height=3\n',
        'kind a label="A" family=pickup stock=1 max=1 spacing=0\nrule a 2 site=road\n',
        'kind a label="A" family=pickup stock=1 max=1 spacing=0 difficulty=4-2\n'
        "rule a 1 site=road\n",
    ):
        with pytest.raises(PickupRulesError):
            parse_pickup_rules(bad, "bad")


def test_shipped_rules_load() -> None:
    rules = load_pickup_rules()
    ids = rules.kind_ids
    for kid in ("oyster", "horseshoe", "snapshot", "spray_tag", "stunt_jump", "police_bribe"):
        assert kid in ids
    assert rules.kind("oyster").stock == 50 and rules.kind("stunt_jump").stock == 70


def test_sites_obey_the_placement_rules() -> None:
    inp = inputs()
    sites, stats = find_sites(inp)
    assert sites and all(s.id.startswith(f"{s.type}:") for s in sites)
    bld = buildings()
    road_edges = [e for e in roads().edges if not e.bridge]
    for s in sites:
        inside = [b.id for b in bld if _inside(b, s.x, s.y)]
        if s.surface in ("ground", "wall", "under_deck"):
            assert not inside, s.id
            for e in road_edges:
                assert _dist(e, s.x, s.y) >= e.width_m / 2.0 + 0.5, s.id
            assert not (-300.0 <= s.y <= -200.0), s.id  # never in the river
        if s.type == "roof":
            assert inside == [s.building]
        if s.surface == "underwater":
            assert -300.0 <= s.y <= -200.0 and s.metrics["depth"] >= 0.8
            assert s.ground_m == 99.0
        if s.type == "road":
            assert any(_dist(e, s.x, s.y) < 0.1 for e in road_edges)
    types = {s.type for s in sites}
    assert {"underwater", "shore", "roof", "building_back", "wall", "dead_end", "park"} <= types
    assert "hilltop" in types and "road" in types and "bridge_deck" in types
    under = [s for s in sites if s.type == "under_bridge"]
    assert under == []  # this bridge spans only water: nothing dry under it
    assert stats["roof"]["kept"] == 3
    roofs = {s.building: s for s in sites if s.type == "roof"}
    assert roofs["b:house"].access == "climb" and roofs["b:tower"].access == "air"
    hill = next(s for s in sites if s.type == "hilltop")
    assert abs(hill.x - 300.0) < 13 and abs(hill.y - 300.0) < 13 and hill.metrics["height"] > 10


def _inside(b: Building, x: float, y: float) -> bool:
    lo, hi = b.outer.min(axis=0), b.outer.max(axis=0)
    return bool(lo[0] <= x <= hi[0] and lo[1] <= y <= hi[1])


def _dist(e: RoadEdge, x: float, y: float) -> float:
    best = 1e9
    pts = np.asarray(e.points, dtype=np.float64)
    for a, b in itertools.pairwise(pts):
        d = b - a
        t = float(np.clip(((np.array([x, y]) - a) @ d) / (d @ d), 0.0, 1.0))
        best = min(best, float(np.hypot(*(a + t * d - (x, y)))))
    return best


def test_under_bridge_on_dry_ground() -> None:
    inp = inputs()
    graph = inp.roads
    dry = edge("osm:way/4#0", "p", "q", [(-350.0, -150.0), (-350.0, -50.0)], bridge=True)
    nodes = (*graph.nodes, RoadNode("p", -350.0, -150.0), RoadNode("q", -350.0, -50.0))
    inp2 = PickupInputs(**{**inp.__dict__, "roads": RoadGraph(nodes, (*graph.edges, dry))})
    sites, _ = find_sites(inp2)
    under = [s for s in sites if s.type == "under_bridge"]
    assert len(under) == 2
    assert all(s.feature == "osm:way/4" and s.surface == "under_deck" for s in under)


def test_stunt_jump_off_a_crest() -> None:
    """A straight road climbing a ridge and falling off its far side: a jump."""
    n = 81
    xs = -500.0 + np.arange(n) * 12.5
    gx, _ = np.meshgrid(xs, xs)
    h = np.where(gx < 0, 100.0 + (gx + 500.0) * 0.06, 130.0 - gx * 0.25)
    t = Terrain(np.maximum(h, 60.0), 12.5, -500.0, -500.0)
    road = edge("osm:way/7#0", "a", "b", [(-450.0, 50.0), (400.0, 50.0)])
    graph = RoadGraph(
        (RoadNode("a", -450.0, 50.0, boundary=True), RoadNode("b", 400.0, 50.0, boundary=True)),
        (road,),
    )
    inp = PickupInputs(extent=EXTENT, roads=graph, buildings=(), terrain=t)
    jumps = [s for s in find_sites(inp)[0] if s.type == "jump"]
    assert jumps
    j = jumps[0]
    assert j.jump is not None and j.metrics["length"] >= 25 and j.jump["run_up_m"] >= 50
    east = [s for s in jumps if s.jump is not None and s.jump["landing"][0] > s.x]
    assert east and east[0].heading_deg == 270.0  # off the crest, down the steep side
    assert east[0].metrics["drop"] >= 3
    assert j.id.startswith("jump:osm:way/7@")


def test_ids_stable_when_unrelated_data_changes() -> None:
    a = {c.id for items in scan().candidates.values() for c in items}
    b = {c.id for items in scan(extra=True).candidates.values() for c in items}
    assert a <= b  # a new house far away adds candidates, never renames one
    assert b - a and all("b:new" in cid for cid in b - a)


def test_road_ids_survive_a_new_junction() -> None:
    """A side street joining the main street splits its edge; the road and alley sites
    of the main street keep their IDs."""

    def road_ids(inp: PickupInputs) -> set[str]:
        sites, _ = find_sites(inp)
        return {s.id for s in sites if s.type in ("road", "alley") and "osm:way/1@" in s.id}

    inp = inputs()
    before = road_ids(inp)
    g = inp.roads
    split = [e for e in g.edges if e.id != "osm:way/1#1"]
    split += [
        edge("osm:way/1#1", "m", "j", [(-200.0, 0.0), (100.0, 0.0)]),
        edge("osm:way/1#2", "j", "e", [(100.0, 0.0), (480.0, 0.0)]),
        edge("osm:way/8#0", "j", "k", [(100.0, 0.0), (100.0, 150.0)]),
    ]
    nodes = (*g.nodes, RoadNode("j", 100.0, 0.0), RoadNode("k", 100.0, 150.0))
    after = road_ids(PickupInputs(**{**inp.__dict__, "roads": RoadGraph(nodes, tuple(split))}))
    assert before and before == after


def test_deterministic_and_seeded() -> None:
    one = json.dumps(pickup_scan_document(scan(seed=1)), sort_keys=True)
    two = json.dumps(pickup_scan_document(scan(seed=1)), sort_keys=True)
    assert one == two
    s0 = scan(seed=0)

    def layout(seed: int) -> list[str]:
        sel = select_pickups(RULES.kinds, s0.candidates, RULES.scale, s0.area_km2, seed=seed)
        return [p.id for k in sel.kinds for p in k.picks]

    assert layout(3) == layout(3)
    layouts = {tuple(layout(seed)) for seed in range(8)}
    assert len(layouts) > 1  # another seed, another layout
    for seed in range(8):
        sel = select_pickups(RULES.kinds, s0.candidates, RULES.scale, s0.area_km2, seed=seed)
        for k in sel.kinds:
            assert len(k.picks) == k.target
            for p in k.picks:
                for q in k.picks:
                    if p is not q:
                        assert np.hypot(p.x - q.x, p.y - q.y) >= k.kind.spacing_m / 4


def test_json_round_trip_and_targets() -> None:
    s = scan()
    for items in s.candidates.values():
        for c in items:
            assert candidate_from_json(json.loads(json.dumps(c.to_json()))) == c
    assert target_count(RULES.kind("horseshoe"), RULES.scale, 1.0, 100) == 6
    assert target_count(RULES.kind("horseshoe"), RULES.scale, 1.0, 2) == 2
    bribes = s.candidates["bribe"]
    assert bribes[0].rule.startswith("site=road near:service=police")


def test_targets_follow_density_with_a_floor_and_a_ceiling() -> None:
    rules = parse_pickup_rules(
        """
scale stock_area_km2=36 reference_density=300 min_density=0.25
kind a label="A" family=pickup stock=50 min=5 max=60 spacing=0
kind b label="B" family=pickup stock=8 min=6 max=8 spacing=0
kind c label="C" family=pickup stock=4 min=10 max=10 spacing=0
rule a 1 site=road
rule b 1 site=road
rule c 1 site=road
""",
        "density",
    )
    a, b, c = rules.kind("a"), rules.kind("b"), rules.kind("c")
    sc = rules.scale
    assert target_count(a, sc, 36.0, 999, 300 * 36) == 50  # reference density: stock
    assert target_count(a, sc, 36.0, 999, 600 * 36) == 50  # denser: never above stock
    assert target_count(a, sc, 36.0, 999, 150 * 36) == 25  # half as dense: half
    assert target_count(a, sc, 36.0, 999, 0) == 13  # rural: min_density 0.25 (12.5)
    assert target_count(a, sc, 36.0, 999) == 50  # unknown count: area only
    assert target_count(b, sc, 36.0, 999, 0) == 6  # the kind's floor
    assert target_count(c, sc, 36.0, 999, 300 * 36) == 4  # floor never above stock
    assert target_count(a, sc, 9.0, 999, 0) == 5  # quarter area, rural: floor


def test_selection_overrides_and_orphans() -> None:
    s = scan()
    shoes = s.candidates["horseshoe"]
    pick, reject = shoes[-1], shoes[0]
    over: dict[str, dict[str, Any]] = {
        pick.id: {"state": "chosen", "x": 10.0, "y": 400.0},
        reject.id: {"state": "rejected"},
        "horseshoe/gone:site": {"state": "chosen"},
        "horseshoe/user:abc": {"user": True, "kind": "horseshoe", "x": 1.0, "y": 2.0},
    }
    sel = select_pickups(RULES.kinds, s.candidates, RULES.scale, s.area_km2, over)
    k = next(k for k in sel.kinds if k.kind.id == "horseshoe")
    ids = {p.id: p for p in k.picks}
    assert ids[pick.id].origin == "moved" and (ids[pick.id].x, ids[pick.id].y) == (10.0, 400.0)
    assert reject.id not in ids and "horseshoe/user:abc" in ids
    assert sel.orphans == (("horseshoe/gone:site", "candidate not found in the current scan"),)


@pytest.fixture
def scanned(monkeypatch: pytest.MonkeyPatch, library: Library) -> str:
    entry = library.create_map(Recipe.from_dict({"name": "Pick Town", "center": [41.14, -77.45]}))

    def fake(*args: Any, **kwargs: Any) -> PickupScanInputs:
        inp = inputs()
        inp = PickupInputs(**{**inp.__dict__, "extent": (-3000.0, 3000.0)})
        return PickupScanInputs(inp, {"test": True}, ())

    monkeypatch.setattr(api_pickups, "load_pickup_inputs", fake)
    monkeypatch.setattr(api_pickups, "_rules", lambda: RULES)
    return entry.map_id


def test_api_choices_survive_rescan(ctx: EngineContext, library: Library, scanned: str) -> None:
    first = REGISTRY.call(ctx, "scan_pickup_spots", {"map_id": scanned})
    assert first["kinds"]["oyster"]["picked"] >= 1
    kinds = REGISTRY.call(ctx, "list_pickup_kinds")
    assert [k["id"] for k in kinds["kinds"]] == list(RULES.kind_ids)
    cands = REGISTRY.call(ctx, "list_pickup_candidates", {"map_id": scanned, "kind": "horseshoe"})
    cid = cands["candidates"][-1]["id"]
    REGISTRY.call(ctx, "choose_pickup_spot", {"map_id": scanned, "candidate_id": cid})
    REGISTRY.call(
        ctx, "move_pickup_spot", {"map_id": scanned, "candidate_id": cid, "x": 5.0, "y": 6.0}
    )
    added = REGISTRY.call(
        ctx, "add_pickup_spot", {"map_id": scanned, "kind": "oyster", "x": 0.0, "y": -250.0}
    )
    REGISTRY.call(ctx, "scan_pickup_spots", {"map_id": scanned})
    sel = REGISTRY.call(ctx, "get_pickup_selection", {"map_id": scanned, "kind": "horseshoe"})
    moved = next(p for p in sel["kinds"][0]["picks"] if p["id"] == cid)
    assert moved["origin"] == "moved" and moved["position"] == [5.0, 6.0]
    oys = REGISTRY.call(ctx, "get_pickup_selection", {"map_id": scanned, "kind": "oyster"})
    assert added["spot_id"] in {p["id"] for p in oys["kinds"][0]["picks"]}
    REGISTRY.call(ctx, "clear_pickup_choice", {"map_id": scanned, "spot_id": cid})
    with pytest.raises(EngineError):
        REGISTRY.call(ctx, "clear_pickup_choice", {"map_id": scanned, "spot_id": cid})
    with pytest.raises(EngineError):
        REGISTRY.call(ctx, "choose_pickup_spot", {"map_id": scanned, "candidate_id": "x/y"})
    entry = library.open_map(scanned)
    layers = {e.layer for e in EditLog(entry.edits_path).effective()}
    assert layers == {PICKUP_LAYER}
    # Markers: both layers, ids prefixed, edit descriptors name the pickup functions.
    marks = REGISTRY.call(ctx, "list_map_markers", {"map_id": scanned})
    by = {layer["id"]: layer for layer in marks["layers"]}
    picks = by["pickup_picks"]["markers"]
    assert picks and all(m["id"].startswith("pickup:") for m in picks)
    assert all(m["edit"]["move"] == "move_pickup_spot" for m in picks)
    assert by["pickup_candidates"]["available"]
    svc = by["service_picks"]
    assert not svc["available"]


def test_cli_pickups(capsys: pytest.CaptureFixture[str], library: Library, scanned: str) -> None:
    root = str(library.root)
    assert main(["--library", root, "pickups", "kinds"]) == EXIT_OK
    assert "oyster" in capsys.readouterr().out
    assert main(["--library", root, "pickups", "scan", scanned]) == EXIT_OK
    capsys.readouterr()
    assert (
        main(["--library", root, "pickups", "selection", scanned, "--family", "collectible"])
        == EXIT_OK
    )
    out = json.loads(capsys.readouterr().out)
    assert {k["family"] for k in out["kinds"]} == {"collectible"}
