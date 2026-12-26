"""Recruiting on the compiled story's main route (owner's rule: side missions stay
optional, the respect that opens recruiting is guaranteed on the way to the Ballas
finale). Checked on the compiled entries, after missions left out at build time,
hand removals, moves and reward edits, for every story size (synthetic map, invented
names only)."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

from saearth.build.glue import sidejobs
from saearth.generate import story as gs
from saearth.scm import storymissions as sm
from test_story_generator import CONTACTS, PLACES, inputs, zones
from test_story_structure import story_with_shops


def context(result: gs.StoryResult, doors: Any = None) -> sidejobs.StoryContext:
    boxes = [
        SimpleNamespace(id=z.id, label=f"SZ{k:05d}", name=z.name, x1=z.box[0], y1=z.box[1],
                        x2=z.box[2], y2=z.box[3])
        for k, z in enumerate(zones())
    ]  # fmt: skip
    base = {k: {f: v for f, v in d.items() if f != "id"} for k, d in result.missions.items()}
    return sidejobs.StoryContext(
        base=base, zone_plan=SimpleNamespace(zones=boxes), contacts=CONTACTS, places=PLACES,
        start=(50.0, 50.0), chain=result.chain, shop_doors=doors,
    )  # fmt: skip


def compiled(
    result: gs.StoryResult, edits: Any = (), doors: Any = None
) -> tuple[sidejobs.RecruitingRoute, list[Any], list[str]]:
    story = context(result, doors)
    entries, notes, _ = sidejobs.story_entries(list(edits), lambda x, y: 0.0, 2950.0, story)
    templates = {
        k: str(d.get("template")) for k, d in sm.effective_missions(story.base, list(edits)).items()
    }
    route = sidejobs.recruiting_route(entries, templates, [c["id"] for c in result.chain])
    return route, entries, notes


def edit(seq: int, op: str, feature: str, props: Any = None) -> SimpleNamespace:
    return SimpleNamespace(seq=seq, op=op, layer=sm.LAYER, feature=feature, props=props or {})


def carrier(result: gs.StoryResult) -> str:
    return next(m for m, d in result.missions.items() if d["reward"].get("respect"))


@pytest.fixture(scope="module")
def medium() -> gs.StoryResult:
    return gs.generate_story(inputs(), "medium")


@pytest.mark.parametrize("size", gs.SIZES)
@pytest.mark.parametrize("doors", [None, []], ids=["shops", "no-shop-doors"])
def test_every_size_opens_recruiting_on_the_compiled_main_route(size: str, doors: Any) -> None:
    """Shop missions left out (no door anywhere) pass their waits on; the respect stays
    on the route and the finale compiles."""
    result = story_with_shops(size)
    route, entries, notes = compiled(result, doors=doors)
    assert route.end is not None and result.missions[route.end]["template"] == "finale"
    assert route.opens and route.respect >= gs.RECRUITING_OPENS_AT, notes
    if doors == []:
        assert not any(e.id.startswith("mission:g_errand") for e in entries)
    assert not any("recruiting" in n for n in notes)


def test_a_money_edit_that_drops_the_respect_gets_it_back(medium: gs.StoryResult) -> None:
    """The app's mission editor sends ``reward: {money}``, replacing the whole reward."""
    gives = carrier(medium)
    route, entries, notes = compiled(medium, [edit(1, "set", gives, {"reward": {"money": 999}})])
    assert route.opens, notes
    by = {e.id: e for e in entries}
    assert by[gives].respect == 12 and "SAERECR" in dict(by[gives].text)
    assert any("recruiting opens" in n for n in notes)


def test_respect_set_by_hand_is_kept_and_moved_elsewhere(medium: gs.StoryResult) -> None:
    gives = carrier(medium)
    hand = {"reward": {"money": 999, "respect": 0}}
    route, entries, notes = compiled(medium, [edit(1, "set", gives, hand)])
    by = {e.id: e for e in entries}
    assert by[gives].respect == 0
    assert route.opens and sum(e.respect for e in entries) == 12, notes


def test_moving_the_carrier_off_the_main_route(medium: gs.StoryResult) -> None:
    """``move_mission`` later, as often as it goes: the carrier ends up last in its
    contact's chain, which the next contact does not wait for (optional)."""
    gives = carrier(medium)
    docs = sm.effective_missions(context(medium).base, [])
    edits: list[SimpleNamespace] = []
    contact = docs[gives]["contact"]
    while True:
        later = [k for k, d in docs.items() if gives in d.get("unlocks_after", ())]
        same = [k for k in later if docs[k].get("contact") == contact]
        if not same:
            break
        for k, after in sorted(sm.swap_in_chain(docs, gives, same[0]).items()):
            edits.append(edit(len(edits) + 1, "set", k, {"unlocks_after": after}))
        docs = sm.effective_missions(context(medium).base, edits)
    _, required = gs.required_route(docs, sm.story_order(docs, [c["id"] for c in medium.chain]))
    assert gives not in required  # the move really took it off the route
    route, _, notes = compiled(medium, edits)
    assert route.opens, notes
    assert gives not in route.required


def test_removing_the_carrier_moves_the_respect_with_a_note(medium: gs.StoryResult) -> None:
    gives = carrier(medium)
    route, entries, notes = compiled(medium, [edit(1, "delete", gives)])
    assert gives not in {e.id for e in entries}
    assert route.opens and any("recruiting opens" in n for n in notes), notes


def test_removed_carrier_and_an_edited_next_one(medium: gs.StoryResult) -> None:
    """The next candidate had its money edited (no respect set by hand): it still takes
    the respect."""
    gives = carrier(medium)
    docs = sm.effective_missions(context(medium).base, [edit(1, "delete", gives)])
    order = sm.story_order(docs, [c["id"] for c in medium.chain])
    nxt = gs.first_gang_mission(docs, order, gs.templates())
    assert nxt is not None
    edits = [edit(1, "delete", gives), edit(2, "set", nxt, {"reward": {"money": 5}})]
    route, entries, notes = compiled(medium, edits)
    assert route.opens, notes
    assert {e.id: e for e in entries}[nxt].respect == 12


def test_no_mission_can_carry_it_says_so() -> None:
    """A sparse story whose main route is only errands before the finale: nothing can
    carry the respect, and the build says so instead of staying silent."""
    from test_story_missions import doc

    base = {
        "mission:a": doc(id="mission:a", number=64, template="errand"),
        "mission:z": doc(id="mission:z", number=65, template="finale",
                         unlocks_after=["mission:a"]),
    }  # fmt: skip
    story = sidejobs.StoryContext(base={k: dict(v) for k, v in base.items()})
    entries, notes, _ = sidejobs.story_entries([], None, story=story)
    route = sidejobs.recruiting_route(entries, {k: v["template"] for k, v in base.items()})
    assert not route.opens and route.required == ("mission:a",)
    assert any("recruiting does not open" in n for n in notes), notes


def test_a_story_made_by_hand_alone_is_left_alone() -> None:
    from test_story_missions import doc

    hand = doc(id="mission:own", number=64)
    log = [edit(1, "add", "mission:own", {k: v for k, v in hand.items() if k != "id"})]
    entries, notes, _ = sidejobs.story_entries(log, None, story=sidejobs.StoryContext())
    assert entries and entries[0].respect == 0
    assert not any("recruiting" in n for n in notes)
