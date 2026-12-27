"""The story generator on a synthetic map (invented names only): every template where
the map has what it needs, skipped where it does not, the unlock chain, numbers around
hand-added missions, determinism, and the engine functions with hand edits kept over a
regeneration (docs/spikes/68)."""

from __future__ import annotations

import itertools
import json
from dataclasses import replace
from types import SimpleNamespace
from typing import Any

import pytest

from saearth.api import REGISTRY, EngineContext
from saearth.api.gangs import write_zones
from saearth.api.storyplaces import story_path
from saearth.build.glue import sidejobs
from saearth.edits import EditLog
from saearth.generate import story as gs
from saearth.library import Library, Recipe
from saearth.model.roadgraph import RoadEdge, RoadGraph, RoadNode
from saearth.scm import missions, walk
from saearth.scm import storymissions as sm
from saearth.scm.minimal import build_minimal_scm
from saearth.scm.stock import _segments, parse_missions

SPACING = 200
SPAN = 3000


def grid_graph() -> RoadGraph:
    """A street grid every 200 m over 6 km by 6 km, centred on 0."""
    nodes, edges = [], []
    steps = range(-SPAN, SPAN + 1, SPACING)
    for x in steps:
        for y in steps:
            nodes.append(RoadNode(f"n{x}_{y}", float(x), float(y)))
    base: dict[str, Any] = dict(
        mode="both", lanes_forward=1, lanes_backward=1, width_m=7.0, width_source="default",
        oneway=False, speed_kmh=50.0,
    )  # fmt: skip
    for x in steps:
        for y in steps:
            if x + SPACING <= SPAN:
                edges.append(
                    RoadEdge(id=f"h{x}_{y}", start=f"n{x}_{y}", end=f"n{x + SPACING}_{y}",
                             points=((x, y), (x + SPACING, y)), highway="residential", **base)
                )  # fmt: skip
            if y + SPACING <= SPAN:
                edges.append(
                    RoadEdge(id=f"v{x}_{y}", start=f"n{x}_{y}", end=f"n{x}_{y + SPACING}",
                             points=((x, y), (x, y + SPACING)), highway="residential", **base)
                )  # fmt: skip
    return RoadGraph(tuple(nodes), tuple(edges))


def place(
    pid: str, kind: str, name: str, x: float, y: float, hosts: tuple[str, ...]
) -> dict[str, Any]:
    return {
        "id": f"story:{kind}:{pid}", "kind": kind, "label": kind.capitalize(), "name": name,
        "position": [x, y], "door": [x + 10.0, y, 270.0], "hosts": list(hosts), "zone": "b0_0",
    }  # fmt: skip


PLACES = [
    place("a", "bar", "The Rusty Anchor", 100, 100, ("contact", "mission_start")),
    place("b", "diner", "Elm Flats Diner", 1300, 900, ("contact", "mission_start")),
    place("c", "warehouse", "Gull Storage", -1500, 700, ("contact", "mission_start", "stronghold")),
    place("d", "farm", "Pinecone Acres", 1800, -1600, ("contact", "stronghold")),
    place("e", "gym", "Iron Kettle Gym", -900, -1200, ("contact", "mission_start")),
    place("f", "hotel", "Driftwood Motel", 2400, 2200, ("contact", "mission_start")),
]
CONTACTS = [
    {"id": f"contact:{k:016x}", "name": n, "role": "fixer", "model": 15 + k,
     "place": p["id"], "zone": "b0_0"}
    for k, (n, p) in enumerate(zip(
        ("Ada Quill", "Bo Tamsin", "Cy Morrow", "Dee Larkin", "Eli Penrose", "Fay Corbin"),
        PLACES, strict=True,
    ))
]  # fmt: skip


def zones() -> tuple[gs.Zone, ...]:
    out = []
    for i, x in enumerate(range(-3000, 3000, 1000)):
        for j, y in enumerate(range(-3000, 3000, 1000)):
            kind = "residential" if (i + j) % 2 else "industrial"
            gang = "ballas" if kind == "residential" else "vagos"
            if (i, j) == (3, 3):
                kind, gang = "residential", "grove"
            out.append(
                gs.Zone(id=f"zone:d{i}{j}/a", district=f"zone:d{i}{j}", name=f"Quarter {i}{j}",
                        kind=kind, box=(x, y, x + 1000, y + 1000), gang=gang, strength=25)
            )  # fmt: skip
    return tuple(out)


def inputs(**over: Any) -> gs.StoryInputs:
    graph = grid_graph()
    base: dict[str, Any] = dict(
        map_id="test-town", places=tuple(PLACES), contacts=tuple(CONTACTS), zones=zones(),
        streets=gs.streets_of(graph), graph=graph, start=(0.0, 0.0),
    )  # fmt: skip
    base.update(over)
    return gs.StoryInputs(**base)


@pytest.fixture(scope="module")
def long_story() -> gs.StoryResult:
    return gs.generate_story(inputs(), "long")


def test_every_template_is_used_and_compiles(long_story: gs.StoryResult) -> None:
    used = {c["template"] for c in long_story.chain}
    # Templates with terrain needs are offered only on maps with that terrain
    # (test_story_terrain); this map has none.
    assert {t["id"] for t in gs.templates()["templates"] if not gs.is_terrain(t)} <= used
    assert not used & {t["id"] for t in gs.templates()["templates"] if gs.is_terrain(t)}
    assert "finale" in used
    numbers = {k: int(d["number"]) for k, d in long_story.missions.items()}
    for doc in long_story.missions.values():
        assert sm.validate_mission(doc, check_refs=False) == [], doc["id"]
        compiled = sm.compile_mission(
            doc, ground=lambda x, y: 0.0, numbers=numbers, zone_at=lambda x, y: "SZ00001"
        )
        assert compiled.entry is not None, compiled.problems
        assert walk.check_targets(walk.walk(compiled.entry.block), 0) == []
        for ob in doc["objectives"]:
            assert len(ob["text"]) <= 100 and "{" not in ob["text"]
        for line in doc.get("briefing", ()):
            assert len(line) <= 100 and "{" not in line
        if doc.get("outro"):
            assert len(doc["outro"]) <= 100 and "{" not in doc["outro"]


def test_chain_shape_one_available_per_contact(long_story: gs.StoryResult) -> None:
    """Chains per contact (docs/spikes/73): a contact's missions are a line, and the
    next contact's chain opens when the contact before has one mission left."""
    chain = long_story.chain
    assert not chain[0]["unlocks_after"]
    by_contact: dict[str, list[dict[str, Any]]] = {}
    for c in chain:
        by_contact.setdefault(c["contact"], []).append(c)
    chains = list(by_contact.values())
    for prev, cur in itertools.pairwise(chains):
        assert cur[0]["unlocks_after"] == [prev[-2]["id"]]
    for ms in chains:
        assert 2 <= len(ms) <= 4
        for a, b in itertools.pairwise(ms):
            assert b["unlocks_after"] == [a["id"]]
    # The first contact is the one nearest the start.
    assert chain[0]["contact"] == CONTACTS[0]["id"]


def test_rules_for_money_time_and_the_takeover(long_story: gs.StoryResult) -> None:
    docs = list(long_story.missions.values())
    timed = [d for d in docs if d["template"] in ("delivery", "race")]
    assert timed and all(d["time_limit_s"] >= 60 and d["time_limit_s"] % 10 == 0 for d in timed)
    assert all(d["reward"]["money"] % 50 == 0 and d["reward"]["money"] >= 300 for d in docs)
    take = [o for d in docs for o in d["objectives"] if o["type"] == "take_over_zone"]
    assert take and all(o["gang"] in ("ballas", "vagos") for o in take)
    # Never a zone the player's gang holds.
    grove = next(z for z in zones() if z.gang == "grove")
    assert not any(grove.holds(o["at"][0], o["at"][1]) for o in take)
    race = next(d for d in docs if d["template"] == "race")
    assert all(o["in_vehicle"] for o in race["objectives"])
    deal = next(d for d in docs if d["template"] == "dealing")
    drops = [o for o in deal["objectives"] if o["type"] == "go_to"]
    assert [o["wanted"] for o in drops] == list(range(1, len(drops) + 1))
    assert [o["pay"] for o in drops] == sorted(o["pay"] for o in drops)


def test_deterministic_and_maps_differ() -> None:
    a = gs.generate_story(inputs(), "medium")
    assert a.missions == gs.generate_story(inputs(), "medium").missions
    b = gs.generate_story(inputs(map_id="other-town"), "medium")
    assert [d["title"] for d in a.missions.values()] != [d["title"] for d in b.missions.values()]


def test_the_first_gang_mission_gives_the_respect_that_opens_recruiting(
    long_story: gs.StoryResult,
) -> None:
    """Recruiting opens at 10 total respect and nothing else in a new game gives any
    (owner, 2026-12-02): one mission of a story gives respect, the first gang mission
    in chain order."""
    order = [c["id"] for c in long_story.chain]
    gives = [m for m in order if long_story.missions[m]["reward"].get("respect")]
    gang = [m for m in order if long_story.missions[m]["template"] in ("takeover", "defend")]
    assert gang and gives == [gang[0]]
    assert long_story.missions[gives[0]]["reward"]["respect"] == 12
    assert any(n.startswith("respect: 12 for ") for n in long_story.notes)
    # A map without gang missions: the first mission that is not an errand.
    bare = gs.generate_story(
        inputs(
            streets=(), graph=None, zones=(), places=tuple(PLACES[:2]), contacts=tuple(CONTACTS[:2])
        ),
        "long",
    )
    order = [c["id"] for c in bare.chain]
    gives = [m for m in order if bare.missions[m]["reward"].get("respect")]
    plain = [m for m in order if bare.missions[m]["template"] != "errand"]
    assert plain and gives == [plain[0]]


def test_templates_are_skipped_when_the_map_lacks_their_needs() -> None:
    bare = gs.generate_story(
        inputs(
            streets=(), graph=None, zones=(), places=tuple(PLACES[:2]), contacts=tuple(CONTACTS[:2])
        ),
        "long",
    )
    reasons = {s["template"] for s in bare.skipped}
    assert {"chase", "race", "takeover", "dealing", "defend", "sabotage", "tour"} <= reasons
    assert {c["template"] for c in bare.chain} <= {"delivery", "heat", "ambush"}


def test_numbers_skip_hand_added_missions() -> None:
    story = gs.generate_story(inputs(), "short", hand_numbers=[64, 66])
    assert [c["number"] for c in story.chain] == [65, 67, 68, 69, 70, 71]


def test_build_glue_fills_zones_contacts_and_the_opening(long_story: gs.StoryResult) -> None:
    boxes = [
        SimpleNamespace(id=z.id, label=f"SZ{k:05d}", name=z.name, x1=z.box[0], y1=z.box[1],
                        x2=z.box[2], y2=z.box[3])
        for k, z in enumerate(zones())
    ]  # fmt: skip
    base = {k: {f: v for f, v in d.items() if f != "id"} for k, d in long_story.missions.items()}
    story = sidejobs.StoryContext(
        base=base, zone_plan=SimpleNamespace(zones=boxes), contacts=CONTACTS, places=PLACES,
        start=(50.0, 50.0), chain=long_story.chain,
    )  # fmt: skip
    entries, notes, opening = sidejobs.story_entries((), lambda x, y: 0.0, 2950.0, story)
    assert len(entries) == len(base), notes
    assert not any("SAEZONE" in n for n in notes)
    assert all(e.place_trigger is not None and e.place_trigger.ped_model for e in entries)
    assert [k for k, _ in opening] == ["SAEOP01", "SAEOP05", "SAEOP02", "SAEOP03", "SAEOP04"]
    assert "Quarter 33" in opening[0][1] and "Ada Quill" in opening[4][1]
    # No map name given: the city blank takes the fallback words.
    assert "this town" in opening[1][1]
    script = missions.MissionScript(tuple(entries), opening=opening)
    script.validate()
    data = build_minimal_scm((0.0, 0.0, 10.0), missions=script)
    table = parse_missions(data)
    main = walk.walk(data, _segments(data)[-1][2], table.main_size)
    # The opening's boxes stay up until the script takes them down (0512, 03E6).
    helps = [str(i.operands[0].value) for i in main if i.opcode == 0x0512]
    assert [h for h in helps if h.startswith("SAEOP")] == [k for k, _ in opening]
    # The contact peds: created at the markers, one per mission while it is available.
    assert sum(1 for i in main if i.opcode == 0x009A) == len(entries)
    # A takeover's zone comes from the plan, not the placeholder.
    takes = [e for e in entries if e.id.startswith("mission:g_takeover")]
    code = walk.walk(takes[0].block)
    assert {str(i.operands[0].value) for i in code if i.opcode == 0x076D} <= {
        b.label for b in boxes
    }
    # Hand edits replay over the generated story at build time.
    # Removing one in the middle keeps the chain after it: it waits for what that one
    # waited for.
    middle = long_story.chain[1]
    gone = SimpleNamespace(seq=0, op="delete", layer=sm.LAYER, feature=middle["id"], props={})
    fewer, _, _ = sidejobs.story_entries((gone,), lambda x, y: 0.0, 2950.0, story)
    assert len(fewer) == len(entries) - 1
    docs = sm.effective_missions(base, [gone])
    after = [d for d in docs.values() if middle["unlocks_after"] and d["unlocks_after"]]
    assert all(middle["id"] not in d["unlocks_after"] for d in after)


def call(ctx: EngineContext, function: str, **params: Any) -> Any:
    return REGISTRY.call(ctx, function, params)


def test_engine_functions_keep_hand_edits_over_a_regeneration(
    ctx: EngineContext, library: Library
) -> None:
    entry = library.create_map(Recipe.from_dict({"name": "Story town", "center": [41.0, -77.0]}))
    story_path(entry).parent.mkdir(parents=True, exist_ok=True)
    story_path(entry).write_text(
        json.dumps({"format": 1, "kind": "story_places", "places": PLACES, "contacts": CONTACTS}),
        encoding="utf-8",
    )
    boxes = [
        SimpleNamespace(id=z.id, label=f"SZ{k:05d}", district=z.district, name=z.name,
                        kind=z.kind, x1=z.box[0], y1=z.box[1], x2=z.box[2], y2=z.box[3])
        for k, z in enumerate(zones())
    ]  # fmt: skip
    write_zones(entry.model_dir, SimpleNamespace(zones=boxes), (0.0, 0.0))
    made = call(ctx, "generate_story", map_id=entry.map_id, size="medium")
    ids = [c["id"] for c in made["chain"]]
    assert ids and made["start_from"] == "the last build's new-game start"
    hand = {
        "title": "My Own Job", "start": {"at": [10, 20]},
        "objectives": [{"type": "go_to", "at": [30, 40], "text": "Go there."}],
    }  # fmt: skip
    added = call(ctx, "add_mission", map_id=entry.map_id, document=hand)["mission"]
    assert added["number"] not in [c["number"] for c in made["chain"]]
    call(ctx, "edit_mission", map_id=entry.map_id, mission_id=ids[0], changes={"title": "Renamed"})
    call(ctx, "remove_mission", map_id=entry.map_id, mission_id=ids[1])
    again = call(ctx, "generate_story", map_id=entry.map_id, size="medium")
    assert [c["id"] for c in again["chain"]] == ids
    listed = call(ctx, "list_story", map_id=entry.map_id)
    by = {m["id"]: m for m in listed["missions"]}
    assert by[ids[0]]["title"] == "Renamed" and by[ids[0]]["origin"] == "generated, edited"
    assert ids[1] not in by and listed["removed"] == [ids[1]]
    assert by[added["id"]]["origin"] == "hand"
    assert by[added["id"]]["number"] not in [c["number"] for c in again["chain"]]
    cleared = call(ctx, "clear_story", map_id=entry.map_id)
    assert cleared["kept"] == [added["id"]] and cleared["removed"] == len(ids)
    assert [m["id"] for m in call(ctx, "list_missions", map_id=entry.map_id)["missions"]] == [
        added["id"]
    ]
    # The edits stay in the log: generating again brings the rename back.
    call(ctx, "generate_story", map_id=entry.map_id, size="medium")
    titles = {m["id"]: m["title"] for m in call(ctx, "list_story", map_id=entry.map_id)["missions"]}
    assert titles[ids[0]] == "Renamed"
    assert len([e for e in EditLog(entry.edits_path).effective() if e.layer == sm.LAYER]) == 3


def test_a_given_start_gives_the_player_its_zone(ctx: EngineContext, library: Library) -> None:
    """The takeovers never aim at the zone of the start the story is made for, even
    when that start is given rather than the last build's."""
    entry = library.create_map(Recipe.from_dict({"name": "Start town", "center": [41.0, -77.0]}))
    story_path(entry).parent.mkdir(parents=True, exist_ok=True)
    story_path(entry).write_text(
        json.dumps({"format": 1, "kind": "story_places", "places": PLACES, "contacts": CONTACTS}),
        encoding="utf-8",
    )
    boxes = [
        SimpleNamespace(id=f"zone:d{k}/a", label=f"SZ{k:05d}", district=f"zone:d{k}",
                        name=f"Ward {k}", kind="residential", x1=x, y1=-3000, x2=x + 500,
                        y2=3000)
        for k, x in enumerate(range(-3000, 3000, 500))
    ]  # fmt: skip
    write_zones(entry.model_dir, SimpleNamespace(zones=boxes), (-2900.0, 0.0))
    made = call(ctx, "generate_story", map_id=entry.map_id, size="long", start=[150.0, 0.0])
    assert made["start_from"] == "given"
    story = json.loads((entry.model_dir / "story_missions.json").read_text(encoding="utf-8"))
    takes = [o["at"] for d in story["missions"].values() for o in d["objectives"]
             if o["type"] == "take_over_zone"]  # fmt: skip
    assert takes and not any(0 <= x <= 500 for x, _ in takes)


@pytest.mark.parametrize("rival", ["ballas", "vagos"])
def test_ballas_finale_and_required_respect(rival: str) -> None:
    from dataclasses import replace

    territory = tuple(replace(z, gang=rival) for z in zones())
    result = gs.generate_story(inputs(zones=territory))
    final = result.missions[result.chain[-1]["id"]]
    assert final["template"] == "finale"
    roles = {ob["type"]: ob for ob in final["objectives"]}
    assert roles["ambush"]["enemies"]["model"] in {102, 103, 104}
    if rival == "ballas":
        assert roles["take_over_zone"]["gang"] == rival
    else:
        assert "take_over_zone" not in roles
        assert roles["defend"]["attackers"]["model"] in {102, 103, 104}
    prev = final["unlocks_after"]
    earned = 0
    while prev:
        mission = result.missions[prev[0]]
        earned += mission["reward"].get("respect", 0)
        prev = mission["unlocks_after"]
    assert earned == 12


def test_optional_gang_mission_cannot_gate_recruiting() -> None:
    docs: dict[str, dict[str, Any]] = {
        "first": {"template": "delivery"},
        "optional": {"template": "takeover", "unlocks_after": ["first"]},
        "end": {"template": "finale", "unlocks_after": ["first"]},
    }
    assert gs.first_gang_mission(docs, list(docs), gs.templates()) == "first"


def test_gameplay_presets(
    ctx: EngineContext, library: Library, monkeypatch: pytest.MonkeyPatch
) -> None:
    from saearth.build.glue import services

    entry = library.create_map(Recipe.from_dict({"name": "Presets", "center": [41, -77]}))
    picks = [SimpleNamespace(service="safe_house")]
    monkeypatch.setattr(services, "picks", lambda *_: (picks, ""))
    info = call(ctx, "get_economy", map_id=entry.map_id)
    assert info["spots"] == {"safe_house": 1, "betting_shop": 0}
    assert set(info["presets"]["roam"]) == {"taxi", "firefighter", "paramedic", "vigilante"}
    assert set(info["presets"]["story"]) == set(sidejobs.SIDE_JOBS) - {"betting"}
    picks.append(SimpleNamespace(service="betting_shop"))
    ready = call(ctx, "get_economy", map_id=entry.map_id)
    assert ready["presets"]["story"] == list(sidejobs.SIDE_JOBS)
    for jobs in [ready["presets"]["story"], info["presets"]["roam"], []]:
        saved = call(ctx, "set_build_switches", map_id=entry.map_id, side_jobs=",".join(jobs))
        assert saved["side_jobs"] == ",".join(jobs)
        assert call(ctx, "get_economy", map_id=entry.map_id)["side_jobs"] == sorted(jobs)


def test_finale_zone_points_stay_inside_the_map() -> None:
    """A Ballas zone box that reaches past the playable map (half 2950 m here, the grid's
    streets run to 3000) still gives the finale its takeover, from street points inside
    the map: a point outside would have the whole finale refused."""
    edge = tuple(
        gs.Zone(id=f"zone:e{k}/a", district=f"zone:e{k}", name=f"Edge {k}", kind="residential",
                box=(x, 2400.0, x + 600.0, 3000.0), gang="ballas", strength=25)
        for k, x in enumerate(range(-3000, 3000, 600))
    )  # fmt: skip
    ctx, _, with_spot = gs._setup(inputs(zones=edge))
    for _, home in with_spot:
        got = gs._pick_takeover_zone(ctx, home, 6000.0, "k", ballas_only=True)
        assert not isinstance(got, str)
        _, at, group = got
        assert all(max(abs(p.x), abs(p.y)) <= ctx.inputs.half for p in [at, *group])
    for number in range(3):
        story = gs.generate_story(inputs(zones=edge, number=number), "long")
        assert story.chain[-1]["template"] == "finale", story.notes


def test_a_story_without_its_finale_says_why() -> None:
    """With no Ballas zone, no target and no yard the finale cannot be made: the story
    ends with another mission and a note says why."""
    no_ballas = tuple(replace(z, gang="vagos") for z in zones())
    lone = [
        place("a", "bar", "The Rusty Anchor", 100, 100, ("contact", "mission_start")),
        place("b", "diner", "Elm Flats Diner", 300, 100, ("contact", "mission_start")),
    ]
    contacts = [{**c, "place": p["id"]} for c, p in zip(CONTACTS, lone, strict=False)]
    story = gs.generate_story(
        inputs(zones=no_ballas, places=tuple(lone), contacts=tuple(contacts)), "short"
    )
    assert all(c["template"] != "finale" for c in story.chain)
    assert any(n.startswith("no finale:") for n in story.notes), story.notes


def test_a_contacts_first_mission_keeps_its_own_setup() -> None:
    """A contact's first mission opens with the introduction and then the job's own
    lines (a manhunt still says it is a manhunt, the hunted still hands over the
    pistol), within the game's briefing length; the story's opening keeps its three
    lines (the premise) and the job's first."""
    blanks = {
        "contact": ("Ada Quill", "your contact"), "first": ("Ada", "Contact"),
        "prev": ("Bo Tamsin", "a friend"), "city": ("Testville", "this town"),
        "place": ("The Rusty Anchor", "the bar"), "place2": ("Gull Storage", "the yard"),
        "district": ("Quarter 11", "this side of town"), "home": ("The Rusty Anchor", "the bar"),
    }  # fmt: skip
    roles = {r for r in gs.personas()["roles"] if r != "work"}
    ids = [str(t["id"]) for t in gs.templates()["templates"]]
    for role in sorted(roles):
        for what in ids:
            for k in range(4):
                key = f"brief|{role}|{what}|{k}"
                job = gs._briefing("mission", role, what, blanks, key)
                for kind in ("contact", "first"):
                    got = gs._opening_briefing(kind, role, what, blanks, blanks, key)
                    intro = gs._briefing(kind, role, what, blanks, key)
                    assert len(got) <= sm.MAX_BRIEFING, (role, what, got)
                    assert got[0] == intro[0]
                    if kind == "contact":
                        assert got[-len(job) :] == job, (role, what, got)
                    else:
                        assert got[: len(intro)] == intro and job[0] in got
    # In a story: every contact's first mission carries its job's own first line.
    story = gs.generate_story(inputs(), "long")
    seen: set[str] = set()
    for c in story.chain:
        doc = story.missions[c["id"]]
        if c["contact"] in seen or c["template"] == "errand":
            continue
        seen.add(c["contact"])
        assert len(doc["briefing"]) > 3, doc["briefing"]
