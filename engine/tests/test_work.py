"""Repeatable paid jobs from the story templates (saearth.generate.work, spike 72), on the
synthetic map of the story generator's tests (invented names only)."""

from __future__ import annotations

import statistics

from saearth.build.glue import economy as econglue
from saearth.generate import economy as ge
from saearth.generate import work as gw
from test_story_generator import CONTACTS, PLACES, inputs

PRICES = (20000, 25000, 38000, 60000)


def _work() -> gw.WorkResult:
    return gw.work_variants(inputs(contacts=tuple(CONTACTS[1:]), house_prices=PRICES))


def test_board_is_the_free_place_nearest_the_start() -> None:
    free = gw.board_place(inputs(contacts=tuple(CONTACTS[1:])))
    assert free is not None and free["id"] == PLACES[0]["id"]
    # every place used by a contact: the nearest one all the same
    taken = gw.board_place(inputs())
    assert taken is not None and taken["id"] == PLACES[0]["id"]


def test_variants_start_at_the_board_wait_for_nothing_and_pay_by_rule() -> None:
    out = _work()
    rules = gw.work_rules()
    assert 4 <= len(out.jobs) <= int(rules["count"])
    assert out.board is not None and out.board["place"] == PLACES[0]["id"]
    kinds = [j["template"] for j in out.jobs]
    assert set(kinds) <= set(rules["templates"]) and "takeover" not in kinds
    assert len(set(kinds)) >= 3
    for j in out.jobs:
        assert j["unlocks_after"] == [] and j["contact"] is None
        assert j["id"].startswith("mission:w_")
        assert j["start"]["at"] == out.board["at"]
    pays = [j["reward"]["money"] for j in out.jobs]
    target = min(PRICES) * float(rules["pay_share"])
    assert abs(statistics.mean(pays) - target) <= 0.1 * target
    assert len({j["id"] for j in out.jobs}) == len(out.jobs)


def test_deterministic() -> None:
    assert _work().jobs == _work().jobs


def test_build_compiles_them_without_start_markers() -> None:
    out = _work()
    doc = {"board": out.board, "jobs": out.jobs}
    ms, econ, notes = econglue.economy_parts("work", None, None, (0.0, 0.0, 0.0), work_doc=doc)
    assert econ is not None and econ.work is not None
    assert ms is not None and all(e.place_trigger is None for e in ms.entries)
    numbers = [j.number for j in econ.work.jobs]
    assert numbers == sorted(numbers, reverse=True) and numbers[0] == 127
    assert {e.number for e in ms.entries} == set(numbers)
    assert any("job board" in n for n in notes)
    assert ge.economy_rules()["work"]["count"] >= len(numbers)
