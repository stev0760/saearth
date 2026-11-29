"""Story structure as the base game paces it (docs/spikes/73), on the synthetic map of
the story generator tests (invented names only): chains per contact, contact icons,
errands at the map's own shops, briefings with the premise, difficulty rising by rule,
story numbers, one mission made again or moved, and the build glue that keeps a chain
whole when a mission is left out."""

from __future__ import annotations

import json
from types import SimpleNamespace
from typing import Any

import pytest

from saearth.api import EngineContext
from saearth.api.gangs import write_zones
from saearth.api.storyplaces import story_path
from saearth.build.glue import sidejobs
from saearth.edits import EditLog
from saearth.generate import story as gs
from saearth.library import Library, Recipe
from saearth.scm import missions, walk
from saearth.scm import storymissions as sm
from saearth.scm.minimal import build_minimal_scm
from saearth.scm.stock import _segments, parse_missions
from test_story_generator import CONTACTS, PLACES, call, inputs, zones

SHOPS = (
    {"service": "burger_shot", "pick": "burger_shot/a", "x": 300.0, "y": 150.0},
    {"service": "tattoo", "pick": "tattoo/a", "x": -200.0, "y": 400.0},
    {"service": "barber", "pick": "barber/a", "x": 250.0, "y": -300.0},
)


def story_with_shops(size: str = "medium", **over: Any) -> gs.StoryResult:
    return gs.generate_story(inputs(shops=SHOPS, city="Elm Harbor, ZZ", **over), size)


def by_contact(result: gs.StoryResult) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for c in result.chain:
        out.setdefault(c["contact"], []).append(c["id"])
    return out


def test_errands_sit_in_the_first_contacts_chain_at_the_maps_shops() -> None:
    story = story_with_shops("medium")
    chains = list(by_contact(story).values())
    first = [story.missions[m] for m in chains[0]]
    kinds = [d["template"] for d in first]
    # Three missions of its own with the two errands between them; the opener first.
    assert kinds.count("errand") == 2 and len(first) == 5
    assert kinds[0] in ("delivery", "heat") and kinds[1] == "errand" and kinds[3] == "errand"
    services = [d["objectives"][0]["service"] for d in first if d["template"] == "errand"]
    assert services == ["burger_shot", "barber"]  # eat first, then a haircut
    for d in first:
        if d["template"] == "errand":
            ob = d["objectives"][0]
            assert ob["type"] == "shop" and ob["pick"] and "{" not in ob["text"]
            assert sm.validate_mission(d, check_refs=False) == []
    # Later contacts have no errands.
    assert all(story.missions[m]["template"] != "errand" for c in chains[1:] for m in c)
    # Without shops there are no errands, and the reason is given.
    bare = gs.generate_story(inputs(), "medium")
    assert all(d["template"] != "errand" for d in bare.missions.values())
    assert any(s["template"] == "errand" for s in bare.skipped)


def test_briefings_carry_the_premise_and_introduce_each_contact() -> None:
    story = story_with_shops("medium")
    chains = list(by_contact(story).values())
    opener = story.missions[chains[0][0]]
    assert opener["briefing"] and any("Elm Harbor" in line for line in opener["briefing"])
    assert any("Ballas" in line for line in opener["briefing"])
    assert all(len(line) <= 100 and "{" not in line for line in opener["briefing"])
    for chain in chains[1:]:
        intro = story.missions[chain[0]]["briefing"]
        assert intro and all("{" not in line for line in intro)
        assert all("briefing" not in story.missions[m] for m in chain[1:])


def test_difficulty_rises_along_the_story() -> None:
    story = gs.generate_story(inputs(), "long")
    order = sm.story_order(story.missions, [c["id"] for c in story.chain])
    rows = [gs.difficulty_row(n, 24) for n in range(24)]
    assert rows == sorted(rows) and rows[0] == 0 and rows[-1] == len(gs._rows()) - 1
    defends = [o for m in order for o in story.missions[m]["objectives"] if o["type"] == "defend"]
    counts = [o["attackers"]["count"] for o in defends]
    assert len(defends) >= 2 and counts == sorted(counts) and counts[-1] > counts[0]


def test_story_numbers_give_the_same_or_another_story() -> None:
    zero = story_with_shops("medium")
    assert zero.missions == story_with_shops("medium").missions
    one = story_with_shops("medium", number=1)
    assert one.missions == story_with_shops("medium", number=1).missions
    assert set(one.missions).isdisjoint(zero.missions)
    differs = [
        (a["template"], a["contact"], a["title"]) != (b["template"], b["contact"], b["title"])
        for a, b in zip(zero.missions.values(), one.missions.values(), strict=False)
    ]
    assert any(differs)


def test_contact_icons_are_stock_letters_or_the_first_missions_kind() -> None:
    first = {"template": "race", "objectives": []}
    assert sm.contact_icon("Zeke Ellery", first) == 47
    assert sm.contact_icon("sam", first) == 38
    assert sm.contact_icon("Ada Quill", first) == 53  # no stock A: the race flag
    assert sm.contact_icon("Ada Quill", None) == sm.ICON_OTHER
    assert {sm.contact_icon(c, None) for c in "CDRSTWZ"} == {12, 24, 34, 38, 42, 46, 47}
    story = story_with_shops("medium")
    names = {c["id"]: c["name"] for c in CONTACTS}
    icons = sm.contact_icons(story.missions, names, [c["id"] for c in story.chain])
    cy = next(c["id"] for c in CONTACTS if c["name"].startswith("Cy"))
    if cy in icons:
        assert icons[cy] == 12
    # An errand without a contact shows its shop's icon.
    errand = next(d for d in story.missions.values() if d["template"] == "errand")
    assert sm.icon_for(errand) == 10


def test_order_swap_and_waits_passed_on() -> None:
    docs: dict[str, dict[str, Any]] = {
        "mission:a": {"unlocks_after": []},
        "mission:b": {"unlocks_after": ["mission:a"]},
        "mission:c": {"unlocks_after": ["mission:b"]},
        "mission:d": {"unlocks_after": ["mission:b"]},
    }
    assert sm.story_order(docs) == ["mission:a", "mission:b", "mission:c", "mission:d"]
    swapped = sm.swap_in_chain(docs, "mission:c", "mission:b")
    assert swapped == {
        "mission:b": ["mission:c"],
        "mission:c": ["mission:a"],
        "mission:d": ["mission:c"],
    }
    assert sm.pass_on_waits(docs, {"mission:a", "mission:c", "mission:d"}) == {
        "mission:c": ["mission:a"],
        "mission:d": ["mission:a"],
    }


def test_remake_gives_another_place_kind_or_contact() -> None:
    story = story_with_shops("medium")
    docs = {k: dict(v) for k, v in story.missions.items()}
    order = sm.story_order(docs, [c["id"] for c in story.chain])
    mid = order[2]
    doc = docs[mid]
    kind = gs.remake_mission(inputs(shops=SHOPS), docs, order, mid, "kind", 1)
    assert isinstance(kind, dict) and kind["template"] != doc["template"]
    assert kind == gs.remake_mission(inputs(shops=SHOPS), docs, order, mid, "kind", 1)
    place = gs.remake_mission(inputs(shops=SHOPS), docs, order, mid, "place", 1)
    assert isinstance(place, dict) and place["objectives"] != doc["objectives"]
    assert place["template"] == doc["template"] and place["contact"] == doc["contact"]
    other = gs.remake_mission(inputs(shops=SHOPS), docs, order, mid, "contact", 1)
    assert isinstance(other, dict) and other["contact"] != doc["contact"]
    for fields in (kind, place, other):
        assert sm.validate_mission({**doc, **fields}, check_refs=False) == []
    assert isinstance(gs.remake_mission(inputs(), docs, order, mid, "colour", 1), str)
    # A later contact's first mission made again still names the contact before.
    second = list(by_contact(story).values())[1][0]
    again = gs.remake_mission(inputs(shops=SHOPS), docs, order, second, "kind", 1)
    assert isinstance(again, dict) and again["briefing"]
    assert not any("a friend" in line for line in again["briefing"])


def _glue(result: gs.StoryResult, doors: Any) -> Any:
    boxes = [
        SimpleNamespace(id=z.id, label=f"SZ{k:05d}", name=z.name, x1=z.box[0], y1=z.box[1],
                        x2=z.box[2], y2=z.box[3])
        for k, z in enumerate(zones())
    ]  # fmt: skip
    base = {k: {f: v for f, v in d.items() if f != "id"} for k, d in result.missions.items()}
    story = sidejobs.StoryContext(
        base=base, zone_plan=SimpleNamespace(zones=boxes), contacts=CONTACTS, places=PLACES,
        start=(50.0, 50.0), chain=result.chain, city="Elm Harbor, ZZ", shop_doors=doors,
    )  # fmt: skip
    return sidejobs.story_entries((), lambda x, y: 0.0, 2950.0, story)


def test_build_glue_errand_doors_icons_intros_and_a_whole_chain() -> None:
    result = story_with_shops("medium")
    door = SimpleNamespace(service="burger_shot", pick_id="burger_shot/a", exit_x=302.0,
                           exit_y=146.0, exit_z=7.0)  # fmt: skip
    entries, notes, opening = _glue(result, [door])
    by_id = {e.id: e for e in entries}
    errands = [k for k, d in result.missions.items() if d["template"] == "errand"]
    eat = next(
        k for k in errands if result.missions[k]["objectives"][0]["service"] == "burger_shot"
    )
    cut = next(k for k in errands if k != eat)
    # The burger errand is built and its blip is at the door's outside; the barber has
    # no door in this build, so it is left out and what waited for it waits for what
    # it waited for.
    assert eat in by_id and cut not in by_id
    assert any(cut in n and "no barber door" in n for n in notes)
    code = walk.walk(by_id[eat].block)
    blips = [i for i in code if i.opcode == 0x018A]
    assert [
        round(float(str(blips[0].operands[0].value))),
        round(float(str(blips[0].operands[2].value))),
    ] == [
        302,
        7,
    ]
    after_cut = [k for k, d in result.missions.items() if cut in d["unlocks_after"]]
    waited = result.missions[cut]["unlocks_after"]
    for k in after_cut:
        trig = by_id[k].place_trigger
        assert trig is not None and set(trig.after) == set(waited)
    # The stock passed text with the reward, the stock failed text, the title style.
    ops = {i.opcode for i in code}
    assert 0x01E3 in ops
    assert "Elm Harbor" in opening[1][1] and "Elm Harbor" in opening[0][1]
    # Contacts: their icons on every start, an introduction on each later contact's
    # first mission only.
    chains = list(by_contact(result).values())
    names = {c["id"]: c["name"] for c in CONTACTS}
    for chain in chains:
        icons = {by_id[m].place_trigger.sprite for m in chain if m in by_id}
        assert len(icons) == 1
        cid = result.missions[chain[0]]["contact"]
        letter = names[cid][0]
        if letter in sm.CONTACT_LETTERS:
            assert icons == {sm.CONTACT_LETTERS[letter]}
    intros = [m for m in by_id if by_id[m].place_trigger.intro_key]
    assert sorted(intros) == sorted(c[0] for c in chains[1:])
    script = missions.MissionScript(tuple(entries), opening=opening)
    script.validate()
    data = build_minimal_scm((0.0, 0.0, 10.0), missions=script)
    table = parse_missions(data)
    main = walk.walk(data, _segments(data)[-1][2], table.main_size)
    helps = [str(i.operands[0].value) for i in main if i.opcode == 0x03E5]
    assert sum(1 for h in helps if h.endswith("1O")) == len(chains) - 1
    titles = [i for i in main if i.opcode == 0x00BA and str(i.operands[0].value).endswith("00")]
    assert titles and all(
        int(str(i.operands[2].value)) == missions.STORY_TITLE_STYLE for i in titles
    )


def _story_map(library: Library, name: str) -> Any:
    entry = library.create_map(Recipe.from_dict({"name": name, "center": [41.0, -77.0]}))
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
    return entry


def test_engine_functions_number_remake_and_move(ctx: EngineContext, library: Library) -> None:
    entry = _story_map(library, "Number town, ZZ")
    made = call(ctx, "generate_story", map_id=entry.map_id, size="short")
    assert made["number"] == 0
    first = [c["id"] for c in made["chain"]]
    other = call(ctx, "make_different_story", map_id=entry.map_id)
    assert other["number"] == 1 and other["size"] == "short"
    recipe = json.loads(entry.recipe_path.read_text(encoding="utf-8"))
    assert recipe["settings"]["story"] == {"number": 1}
    assert set(c["id"] for c in other["chain"]).isdisjoint(first)
    again = call(ctx, "generate_story", map_id=entry.map_id, size="short")
    assert [c["id"] for c in again["chain"]] == [c["id"] for c in other["chain"]]
    listed = call(ctx, "list_story", map_id=entry.map_id)
    assert listed["number"] == 1 and all("icon" in m for m in listed["missions"])
    ids = [m["id"] for m in listed["missions"]]
    # Make one mission again, twice: each time another one, kept in the log.
    one = call(ctx, "remake_mission", map_id=entry.map_id, mission_id=ids[1], what="place")
    two = call(ctx, "remake_mission", map_id=entry.map_id, mission_id=ids[1], what="place")
    assert one["mission"]["objectives"] != two["mission"]["objectives"]
    kept = call(ctx, "generate_story", map_id=entry.map_id, size="short")
    by = {m["id"]: m for m in call(ctx, "list_story", map_id=entry.map_id)["missions"]}
    assert ids[1] in by and by[ids[1]]["origin"] == "generated, edited"
    assert kept["hand_edited"] == [ids[1]]
    # Move the second mission earlier: it is now first, the old first waits for it.
    moved = call(ctx, "move_mission", map_id=entry.map_id, mission_id=ids[1], direction="earlier")
    assert moved["order"][:2] == [ids[1], ids[0]]
    with pytest.raises(Exception, match="start of its chain"):
        call(ctx, "move_mission", map_id=entry.map_id, mission_id=ids[1], direction="earlier")
    log = [e for e in EditLog(entry.edits_path).effective() if e.layer == sm.LAYER]
    assert len(log) >= 4


def test_a_death_or_arrest_prints_the_stock_mission_failed() -> None:
    """Wasted or busted unwinds the body's GOSUB (stock death handling), so the failure
    text is printed between the shell's two GOSUBs, after a death-arrest check, as the
    stock missions do; the body's own fail path prints it too."""
    story = story_with_shops("short")
    doc = next(iter(story.missions.values()))
    numbers = {k: int(d["number"]) for k, d in story.missions.items()}
    compiled = sm.compile_mission(doc, ground=lambda x, y: 0.0, numbers=numbers)
    assert compiled.entry is not None
    code = walk.walk(compiled.entry.block)
    ops = [i.opcode & 0x7FFF for i in code]
    first_gosubs = [k for k, o in enumerate(ops) if o == 0x0050][:3]
    check = ops.index(0x0112)
    assert first_gosubs[0] < check < first_gosubs[1]
    fails = [i for i in code if i.opcode == 0x00BA and str(i.operands[0].value) == "M_FAIL"]
    assert len(fails) == 2
