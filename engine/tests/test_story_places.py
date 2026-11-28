"""Story places and contacts (docs/spikes/56, part D), on synthetic candidate scans."""

from __future__ import annotations

from saearth.edits import Edit
from saearth.generate import story_places as sp
from saearth.generate.poi_candidates import Candidate, CandidateScan
from saearth.generate.poi_rules import ServiceDef, load_service_rules


def _service(sid: str, order: int, max_count: int = 2, spacing: float = 500.0) -> ServiceDef:
    return ServiceDef(sid, sid, 1, 0, max_count, spacing, "door", None, order, "any")


def _cand(
    sid: str, n: int, x: float, y: float, score: float = 0.9, building: str | None = None
) -> Candidate:
    return Candidate(
        id=f"{sid}/osm:node/{n}",
        service=sid,
        feature=f"osm:node/{n}",
        match="real",
        variant=None,
        score=score,
        reasons=("test",),
        x=x,
        y=y,
        building=building,
        door=None,
        name=f"Place {n}",
        sources=(f"osm:node/{n}",),
        datasets=("osm",),
        rule="amenity=bar",
    )


def _scan(cands: dict[str, list[Candidate]], services: list[ServiceDef]) -> CandidateScan:
    return CandidateScan(
        services=tuple(services),
        candidates={k: tuple(v) for k, v in cands.items()},
        area_km2=36.0,
        building_count=0,
        place_count=0,
        seed=0,
    )


def test_rules_file_parses_and_names_every_kind() -> None:
    rules = load_service_rules(sp.RULES_NAME)
    assert [s.id for s in rules.services] == list(sp.STORY_KINDS)
    for s in rules.services:
        assert s.min_count == 0 and 1 <= s.max_count <= 3
    # No rule decides a kind by a name word alone.
    for r in rules.rules:
        assert any(c.op != "word" for c in r.conditions)


def test_picks_are_spaced_spread_over_zones_and_one_per_anchor() -> None:
    bars = [
        _cand("bar", 1, 100.0, 100.0, 0.99),
        _cand("bar", 2, 200.0, 100.0, 0.98),  # too near 1
        _cand("bar", 3, 900.0, 100.0, 0.97),  # same 2 km block as 1
        _cand("bar", 4, 2500.0, 100.0, 0.90),  # another block
    ]
    diners = [_cand("diner", 5, 100.0, 100.0, 0.99, building="b1")]
    bars[0] = _cand("bar", 1, 100.0, 100.0, 0.99, building="b1")
    services = [_service("bar", 0), _service("diner", 1)]
    picks = sp.pick_story_places(_scan({"bar": bars, "diner": diners}, services))
    ids = [p.id for p in picks]
    # Bar 1 and bar 4 (two zones) beat bar 3 (the zone of 1); the diner's building is
    # bar 1's, so the diner is left out.
    assert ids == ["story:bar:b1", "story:bar:osm:node/4"]
    assert picks[0].interior == "BAR1" and picks[1].interior == "BAR2"
    assert picks[0].zone != picks[1].zone
    # Without the second zone the fill pass takes bar 3.
    picks = sp.pick_story_places(_scan({"bar": bars[:3], "diner": []}, services))
    assert [p.candidate for p in picks] == ["bar/osm:node/1", "bar/osm:node/3"]


def test_picks_do_not_depend_on_input_order() -> None:
    bars = [_cand("bar", n, 600.0 * n, 0.0, 0.5 + 0.01 * n) for n in range(1, 8)]
    services = [_service("bar", 0, max_count=3)]
    a = sp.pick_story_places(_scan({"bar": bars}, services))
    b = sp.pick_story_places(_scan({"bar": list(reversed(bars))}, services))
    assert [p.to_json() for p in a] == [p.to_json() for p in b]
    zone = sp.pick_story_places(_scan({"bar": bars}, services), zone_of=lambda x, y: "one")
    assert len(zone) == 3  # one zone: the fill pass still reaches max


def test_contacts_are_deterministic_and_unique() -> None:
    services = [_service(k, i, max_count=1, spacing=0.0) for i, k in enumerate(sp.STORY_KINDS)]
    cands = {k: [_cand(k, i + 1, 3000.0 * i, 0.0)] for i, k in enumerate(sp.STORY_KINDS)}
    places = sp.pick_story_places(_scan(cands, services))
    a = sp.make_contacts(places, "map-a")
    assert a == sp.make_contacts(list(reversed(places)), "map-a")
    assert len(a) == sp.MAX_CONTACTS
    assert len({c.name for c in a}) == len(a) and len({c.id for c in a}) == len(a)
    assert [c.place for c in a] == [p.id for p in places if "contact" in p.hosts][:8]
    for c in a:
        kind = next(p.kind for p in places if p.id == c.place)
        assert c.model in sp.STORY_KINDS[kind].models
        first = c.name.split()[0]
        assert (first in sp._FIRST_F) == (c.model in sp.FEMALE_MODELS)
    assert sp.make_contacts(places, "map-b") != a


def test_contact_edits_replay_from_the_override_log() -> None:
    services = [_service("bar", 0, max_count=2, spacing=0.0)]
    bars = [_cand("bar", 1, 0.0, 0.0), _cand("bar", 2, 2500.0, 0.0)]
    base = sp.make_contacts(sp.pick_story_places(_scan({"bar": bars}, services)), 7)
    first, second = base
    edits = [
        Edit(1, "set", sp.CONTACT_LAYER, first.id, {"name": "Ruby Okafor", "model": 205}),
        Edit(2, "delete", sp.CONTACT_LAYER, second.id),
        Edit(
            3,
            "add",
            sp.CONTACT_LAYER,
            "contact:user0001",
            {"name": "Lonnie Szabo", "role": "fixer", "model": 147, "place": first.place},
        ),
        Edit(4, "set", "pinned_places", first.id, {"name": "ignored"}),
    ]
    out = sp.effective_contacts(base, edits)
    assert [(c.id, c.name, c.model, c.origin) for c in out] == [
        (first.id, "Ruby Okafor", 205, "generated"),
        ("contact:user0001", "Lonnie Szabo", 147, "edit"),
    ]
    # Regenerating gives the same base ids, so the edits keep applying.
    again = sp.make_contacts(sp.pick_story_places(_scan({"bar": bars}, services)), 7)
    assert [c.id for c in again] == [c.id for c in base]
    bad = [Edit(5, "set", sp.CONTACT_LAYER, first.id, {"model": "tall"})]
    assert [c.id for c in sp.effective_contacts(base, bad)] == [second.id]


def test_zone_of_plan_uses_the_smallest_box() -> None:
    class Z:
        def __init__(self, zid: str, district: str, x1: int, y1: int, x2: int, y2: int):
            self.id, self.district = zid, district
            self.x1, self.y1, self.x2, self.y2 = x1, y1, x2, y2

    class Plan:
        zones = (Z("a", "zone:big", -3000, -3000, 3000, 3000), Z("b", "zone:park", 0, 0, 100, 100))

    zone_of = sp.zone_of_plan(Plan())
    assert zone_of(50.0, 50.0) == "zone:park"
    assert zone_of(-50.0, 50.0) == "zone:big"
    assert zone_of(5000.0, 0.0) == sp.block_zone(5000.0, 0.0)
