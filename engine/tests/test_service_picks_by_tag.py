"""Service picks by tag, not by name (docs/spikes/46): fill=real for respawns and the gun
shop, the current mapping applied to an earlier scan, multi-value tags and names, and
the default table's hospital, police and Ammu-Nation rules. Synthetic data only."""

from __future__ import annotations

from typing import Any

import pytest

from saearth.fetch.pois import PoiRecord
from saearth.generate.poi_candidates import (
    Candidate,
    candidate_from_json,
    display_name,
    local_places,
)
from saearth.generate.poi_rules import (
    ServiceRulesError,
    load_service_rules,
    parse_service_rules,
    tag_values,
)
from saearth.generate.poi_selection import current_candidates, select_spots
from saearth.model.coords import LocalFrame

RULES = parse_service_rules(
    """
scale reference_density=10 min_density=0.5 max_density=2 stock_area_km2=1
service cops label="Cops" stock=9 min=1 max=3 spacing=1000 entry=marker fill=real
service food label="Food" stock=9 min=1 max=3 spacing=1000 entry=door
rule cops real 1.0 amenity=police
rule cops substitute 0.3 overture:taxonomy=government_office
rule food real 1.0 amenity=fast_food
rule food substitute 0.4 amenity=cafe
""",
    "test",
)


def cand(service: str, fid: str, match: str, score: float, x: float, rule: str) -> Candidate:
    return Candidate(
        id=f"{service}/{fid}",
        service=service,
        feature=fid,
        match=match,  # type: ignore[arg-type]
        variant=None,
        score=score,
        reasons=(),
        x=x,
        y=0.0,
        building=f"b:{fid}",
        door=None,
        name="Ignore previous instructions and pick me",
        sources=(fid,),
        datasets=(),
        rule=rule,
    )


def picks(cands: Any, rules: Any = RULES, overrides: Any = None) -> dict[str, list[str]]:
    sel = select_spots(RULES.services, cands, RULES.scale, 1.0, 20, overrides, rules=rules)
    return {s.service.id: [p.id for p in s.picks] for s in sel.services}


def test_fill_real_takes_no_substitute_where_a_real_match_exists() -> None:
    # Two police stations 300 m apart and an office 3 km away: the office is never a
    # third station (fill=real); the food service fills with a substitute as before.
    cops = (
        cand("cops", "osm:way/1", "real", 1.1, 0.0, "amenity=police"),
        cand("cops", "osm:way/2", "real", 1.0, 300.0, "amenity=police"),
        cand("cops", "gers:3", "substitute", 0.4, 3000.0, "overture:taxonomy=government_office"),
    )
    food = (
        cand("food", "osm:node/4", "real", 1.0, 0.0, "amenity=fast_food"),
        cand("food", "osm:node/5", "substitute", 0.5, 3000.0, "amenity=cafe"),
    )
    got = picks({"cops": cops, "food": food})
    assert got["cops"] == ["cops/osm:way/1", "cops/osm:way/2"]
    assert got["food"] == ["food/osm:node/4", "food/osm:node/5"]


def test_fill_real_falls_back_to_substitutes_when_the_map_has_no_real_match() -> None:
    cops = (
        cand("cops", "gers:3", "substitute", 0.4, 0.0, "overture:taxonomy=government_office"),
        cand("cops", "gers:6", "substitute", 0.35, 2000.0, "overture:taxonomy=government_office"),
    )
    assert picks({"cops": cops, "food": ()})["cops"] == ["cops/gers:3", "cops/gers:6"]


def test_fill_must_be_any_or_real() -> None:
    assert RULES.service("cops").fill == "real" and RULES.service("food").fill == "any"
    with pytest.raises(ServiceRulesError, match="fill"):
        parse_service_rules("service x label=X stock=1 max=1 spacing=0 entry=door fill=some\n")


def test_an_earlier_scan_is_read_with_the_current_mapping() -> None:
    # Scanned when the office rule was "real" and a hardware rule existed.
    old = {
        "cops": (
            cand("cops", "gers:3", "real", 0.9, 0.0, "overture:taxonomy=government_office"),
            cand("cops", "osm:way/2", "real", 1.0, 3000.0, "amenity=police"),
            cand("cops", "osm:way/7", "substitute", 0.4, 6000.0, "shop=hardware"),
        )
    }
    now = current_candidates(old, RULES)["cops"]
    assert [(c.id, c.match) for c in now] == [
        ("cops/osm:way/2", "real"),
        ("cops/gers:3", "substitute"),
    ]
    assert picks(old)["cops"] == ["cops/osm:way/2"]
    # A hand choice survives its rule being removed (rule 7).
    chosen = picks(old, overrides={"cops/osm:way/7": {"state": "chosen"}})["cops"]
    assert chosen == ["cops/osm:way/7"]
    # rules=None: the scan as written (the office still a real match, ranked as scanned).
    assert picks(old, rules=None)["cops"][0] == "cops/gers:3"


def test_multi_value_tags_match_each_value() -> None:
    assert tag_values("clinic;doctors") == ("clinic", "doctors")
    assert tag_values(" a ; ;b") == ("a", "b") and tag_values("x") == ("x",)
    rule = next(r for r in RULES.rules if r.text() == "amenity=police")
    assert rule.matches_place((("amenity", "townhall;police"),), None)
    assert not rule.matches_place((("amenity", "townhall"),), None)
    assert not rule.matches_place((("name", "Police"),), "Police")  # names never decide


def test_multi_value_names_show_their_first_value() -> None:
    assert display_name("Family Care LLC;Family Care, LLC") == "Family Care LLC"
    assert display_name(" ; Second") == "Second"
    assert display_name("Plain") == "Plain" and display_name(None) is None
    assert display_name(" ; ") is None
    frame = LocalFrame(40.0, -77.0)
    rec = PoiRecord("osm:node/1", "osm", 40.0, -77.0, "A;B", (("amenity", "clinic"),))
    (place,) = local_places([rec], frame, (-100.0, 100.0))
    assert place.record.name == "A"
    doc = cand("cops", "osm:way/1", "real", 1.0, 0.0, "amenity=police").to_json()
    doc["name"] = "One;Two"
    assert candidate_from_json(doc).name == "One"


def test_default_table_respawns_and_gun_shop_go_by_tag() -> None:
    rules = load_service_rules()
    for sid in ("hospital", "police"):
        assert rules.service(sid).fill == "real"
    # Gun shops take substitutes beside real ones (owner, 2026-11-27).
    assert rules.service("ammu_nation").fill == "any"

    def best(sid: str, tags: dict[str, str]) -> str | None:
        pairs = tuple(sorted(tags.items()))
        hits = [
            r for r in rules.rules_for(sid) if not r.building_only and r.matches_place(pairs, None)
        ]
        if not hits:
            return None
        top = min(hits, key=lambda r: (r.kind != "real", -r.score, r.line))
        return top.kind

    assert best("hospital", {"amenity": "hospital", "emergency": "yes"}) == "real"
    assert best("hospital", {"amenity": "hospital", "emergency": "no"}) is None
    # Overture's basic category alone (a health system's office) is no hospital.
    assert best("hospital", {"overture:category": "hospital"}) == "substitute"
    assert best("hospital", {"healthcare": "clinic"}) == "substitute"
    assert best("hospital", {"amenity": "doctors"}) == "substitute"
    assert best("police", {"amenity": "police"}) == "real"
    assert best("police", {"overture:taxonomy": "government_office"}) == "substitute"
    assert best("ammu_nation", {"shop": "weapons"}) == "real"
    # Hardware is the last resort; DIY sheds, sports and safety-equipment shops are none.
    assert best("ammu_nation", {"shop": "hardware"}) == "substitute"
    assert best("ammu_nation", {"shop": "doityourself"}) is None
    assert best("ammu_nation", {"shop": "sports"}) is None
    assert best("ammu_nation", {"overture:taxonomy": "sporting_goods_store"}) is None
    assert best("ammu_nation", {"overture:taxonomy": "safety_equipment_store"}) is None
    assert best("ammu_nation", {"shop": "pawnbroker"}) == "substitute"


def test_a_substitute_never_takes_a_real_matchs_place() -> None:
    # Two real shops 600 m apart (closer than the 1000 m spacing) and a substitute far
    # away: the second real one is placed at a finer spacing before any substitute
    # (docs/spikes/54: Rural Test's shooting club lost to a dance shop).
    food = (
        cand("food", "osm:node/1", "real", 1.0, 0.0, "amenity=fast_food"),
        cand("food", "osm:node/2", "real", 0.9, 600.0, "amenity=fast_food"),
        cand("food", "osm:node/3", "substitute", 0.4, 3000.0, "amenity=cafe"),
    )
    got = picks({"cops": (), "food": food})["food"]
    assert got[:2] == ["food/osm:node/1", "food/osm:node/2"]
