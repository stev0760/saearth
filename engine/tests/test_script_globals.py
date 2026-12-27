"""The global-variable layout of our main.scm: our blocks clear of each other and of the
globals of every stock streamed script we start or plan to start (gap register TD-3,
TD-5; the map is in ``saearth.scm.layout`` and docs/research/script-globals.md)."""

from __future__ import annotations

import copy
from pathlib import Path
from typing import Any

import pytest

from saearth.scm import economy as se
from saearth.scm import gyms, houses, layout, lift, missions, modshops, walk
from saearth.scm import jobpatch as jp
from saearth.scm import storymissions as sm
from saearth.scm.minimal import build_minimal_scm
from saearth.scm.stock import _segments, parse_missions

START = (0.0, 0.0, 10.0)
TERMINATE = b"\x4e\x00"

GYM_HANDLES = frozenset({16, 24, 28, 36})
"""Written by the stock gym brains GYMBIKE (16, 24) and GYMTREAD (28, 36); held for them
in the base reservations (our handles moved off them, gap register TD-5)."""

CARMOD_STATE = range(*layout.MOD_SHOP_STATE)

MISSION_DOC: dict[str, Any] = {
    "id": "mission:late_delivery",
    "number": 64,
    "title": "Late Delivery",
    "template": "delivery",
    "start": {"at": [10, 20]},
    "time_limit_s": 120,
    "reward": {"money": 500},
    "fail": ["time_out"],
    "objectives": [
        {"type": "collect", "at": [30, 40], "wanted": 2, "text": "Get the package."},
        {
            "type": "destroy",
            "vehicle": {"model": 400, "at": [50, 60], "heading": 90},
            "text": "Wreck the car.",
        },
        {"type": "deliver", "at": [70, 80], "radius": 5, "text": "Drop it off."},
        {"type": "lose_wanted", "text": "Lose the cops."},
    ],
}


def _stub(number: int, eid: str) -> missions.MissionEntry:
    return missions.MissionEntry(id=eid, number=number, block=TERMINATE)


def _gym_stub() -> missions.MissionEntry:
    """A gym mission's shape: a room trigger whose area scratch is in the gym slot, and
    the stock gym state it keeps (``layout.GYM_SHARED``)."""
    room = missions.RoomTrigger(1.0, 2.0, 1000.0, (50.0, 50.0, 10.0), 5, gyms.AREA_SCRATCH)
    return missions.MissionEntry(
        id="job.gym_ls",
        number=missions.JOB_NUMBERS["gym_ls"],
        block=TERMINATE,
        room_trigger=room,
        stock_globals=layout.GYM_SHARED,
    )


def _economy(betting: int | None = 5) -> se.EconomyScript:
    return se.EconomyScript(
        houses=(se.HouseIncome(1, (1.0, 2.0, 3.0), 1000, 1000),),
        district=se.DistrictIncome((4.0, 5.0, 6.0), 5000, 10000),
        work=se.WorkBoard(
            (7.0, 8.0, 9.0), (se.WorkJob(127, "SAEW1"), se.WorkJob(126, "SAEW2")), 52
        ),
        betting_number=betting,
        betting_slot=missions.job_slot(betting) + missions.SLOT_STATE if betting else None,
    )


def _houses() -> houses.HouseScript:
    return houses.HouseScript(
        (
            houses.ScriptHouse("a", (0.0, 0.0, 0.0), 2.0, (1.0, 1.0, 1.0), 0, owned=True),
            houses.ScriptHouse("b", (50.0, 0.0, 0.0), 2.0, (51.0, 1.0, 1.0), 25000),
        )
    )


def _ours() -> list[layout.Reservation]:
    ms = missions.MissionScript((_stub(5, "job.betting"), _gym_stub()))
    mods = modshops.ModShopScript((modshops.ScriptGarage("saes000", 38, 1),), 66)
    return (
        list(layout.BASE_RESERVATIONS)
        + ms.reservations()
        + _economy().reservations()
        + mods.reservations()
    )


def _words(r: layout.Reservation, a: int, b: int) -> set[int]:
    """The 4-byte globals where reservation ``r`` meets the stock range a..b."""
    lo, hi = max(r.start, a), min(r.end, b)
    return set(range(lo - lo % 4, hi, 4)) if lo < hi else set()


def _refs(data: bytes) -> list[tuple[int, int]]:
    """(offset, bytes) of every global operand in the main part and every mission block."""
    table = parse_missions(data)
    parts = [(_segments(data)[-1][2], table.main_size)]
    parts += [table.block(k) for k in range(len(table.offsets))]
    out: list[tuple[int, int]] = []
    for start, end in parts:
        out += [(off, n) for _, off, n in walk.global_refs(walk.walk(data, start, end))]
    return out


def _assert_clear_of_mod_shop(refs: list[tuple[int, int]]) -> None:
    gate = [r for r in refs if r[0] <= layout.MOD_SHOP_GATE < r[0] + r[1]]
    assert not gate, f"the script touches the mod-shop gate {layout.MOD_SHOP_GATE}: {gate}"
    lo, hi = layout.MOD_SHOP_STATE
    inside = sorted({off for off, n in refs if off < hi and lo < off + n})
    assert not inside, f"the script touches the mod-shop script's globals: {inside}"
    # Nothing of ours in any held-back stock range (the parachute's and the camera's
    # switch words among them): ``owner_of`` names them, so the stray check alone would
    # let them through.
    held = sorted(
        {
            (off, r.owner)
            for off, n in refs
            for r in layout.HELD_BACK
            if off < r.end and r.start < off + n
        }
    )
    assert not held, f"the script touches held-back stock globals: {held}"


def test_our_blocks_do_not_overlap_each_other() -> None:
    layout.check(_ours(), layout.GLOBAL_SPACE)


@pytest.mark.parametrize("script", layout.STOCK_SCRIPTS, ids=lambda s: s.name)
def test_our_blocks_are_clear_of_the_stock_script(script: layout.StockScript) -> None:
    hits = [
        f"{r.owner} {r.start}..{r.end} on {script.name} {a}..{b}"
        for r in _ours()
        if not r.shared and r not in layout.HELD_BACK
        for a, b in script.ranges
        if _words(r, a, b)
    ]
    assert not hits


def test_the_gym_brains_globals_are_free() -> None:
    """Nothing of ours, shared or not, sits on 16, 24, 28 or 36: only the reservations
    that hold them for the gym brains."""
    hits = [
        f"{r.owner} {r.start}..{r.end}: {sorted(_words(r, a, b) & GYM_HANDLES)}"
        for r in _ours()
        if r.owner != layout.GYM_BRAINS
        for s in layout.STOCK_SCRIPTS
        for a, b in s.ranges
        if _words(r, a, b) & GYM_HANDLES
    ]
    assert not hits
    held = {o for o in GYM_HANDLES if layout.owner_of(o, _ours()) == layout.GYM_BRAINS}
    assert held == GYM_HANDLES


def test_stock_conflicts_reports_what_the_test_checks() -> None:
    old = layout.Reservation(41000, 41552, "the economy block where it used to be")
    found = layout.stock_conflicts([old])
    assert found and all("CARMOD1" in f for f in found)
    assert not layout.stock_conflicts([layout.Reservation(se.G_BLOCK, se.G_BLOCK_END, "economy")])


def test_the_stock_map_agrees_with_the_verified_read() -> None:
    by_name = {s.name: s for s in layout.STOCK_SCRIPTS}

    def covers(name: str, offset: int) -> bool:
        return any(a <= offset < b for a, b in by_name[name].ranges)

    # docs/research/gap-audits-2026-12-15/stock-features-verification.md 1.4 and 2
    assert layout.MOD_SHOP_STATE in by_name["CARMOD1"].ranges
    assert covers("CARMOD1", layout.MOD_SHOP_GATE)
    assert covers("GYMBIKE", 16) and covers("GYMBIKE", 24)
    assert covers("GYMTREAD", 28) and covers("GYMTREAD", 36)
    numbers = [s.number for s in layout.STOCK_SCRIPTS]
    assert numbers == sorted(set(numbers))
    # The gym state the lifted gym missions keep is the gym brains' (section 2).
    for a, b in layout.GYM_SHARED:
        for name in ("GYMBIKE", "GYMBENCH", "GYMTREAD", "GYMDUMB"):
            assert all(covers(name, o) for o in range(a, b, 4))
    for s in layout.STOCK_SCRIPTS:
        assert s.status in ("runs", "listed", "planned")
        assert all(0 <= a < b <= layout.GLOBAL_SPACE for a, b in s.ranges)


def test_the_mod_shop_ranges_are_held_back_at_build_time() -> None:
    old = layout.Reservation(41000, 41552, "the economy block where it used to be")
    with pytest.raises(ValueError, match="CARMOD1"):
        layout.check([*layout.BASE_RESERVATIONS, old], layout.GLOBAL_SPACE)
    gate = layout.Reservation(layout.MOD_SHOP_GATE, layout.MOD_SHOP_GATE + 4, "ours")
    with pytest.raises(ValueError, match="mod-shop gate"):
        layout.check([*layout.BASE_RESERVATIONS, gate], layout.GLOBAL_SPACE)


def test_the_economy_block_is_one_number() -> None:
    steps = [
        se.G_DISTRICT_PICKUP,
        se.G_DISTRICT_RATE,
        se.G_TERRITORY,
        se.G_WORK_DRAW,
        se.G_WORK_BLIP,
        se.G_WORK_DONE,
        se.G_TICKS,
        se.G_WORK_AWAY,
        se.G_WORK_HELP,
        se.G_PREVIOUS_JOB,
        se.G_HOUSES,
    ]
    assert [g - se.G_BLOCK for g in steps] == list(range(0, 44, 4))
    assert se.G_BLOCK_END == se.G_HOUSES + se.HOUSE_STRIDE * houses.MAX_HOUSES
    assert missions.G_BLOCK_END <= se.G_BLOCK and layout.MOD_SHOP_STATE[0] >= se.G_BLOCK_END


def test_the_compiled_script_keeps_to_the_layout() -> None:
    story = sm.compile_mission(copy.deepcopy(MISSION_DOC), ground=lambda x, y: 0.0).entry
    work_doc = {**copy.deepcopy(MISSION_DOC), "id": "mission:work_a", "number": 126}
    work = sm.compile_mission(work_doc, ground=lambda x, y: 0.0, repeatable=True).entry
    assert story is not None and work is not None
    ms = missions.MissionScript(
        (_stub(5, "job.betting"), _gym_stub(), work, _stub(127, "work:b"), story)
    )
    econ = _economy()
    data = build_minimal_scm(START, missions=ms, economy=econ, houses=_houses())
    refs = _refs(data)
    _assert_clear_of_mod_shop(refs)
    # every global the script names belongs to a block in the layout
    ours = _ours()
    stray = sorted({off for off, _ in refs if layout.owner_of(off, ours) is None})
    assert not stray, f"globals outside every reservation: {stray}"
    # the economy's state is in its new block, nothing of it in the old one
    econ_refs = {off for off, _ in refs if se.G_BLOCK <= off < se.G_BLOCK_END}
    assert {se.G_WORK_DONE, se.G_PREVIOUS_JOB, se.G_DISTRICT_PICKUP} <= econ_refs
    assert se.G_HOUSES + se.HOUSE_STRIDE * 1 in econ_refs  # house 1's income pickup


def test_lifted_jobs_keep_off_the_mod_shop_globals(sa_install: Path) -> None:
    data = (sa_install / "data" / "script" / "main.scm").read_bytes()
    try:
        lift.verify_script(data)
    except lift.LiftError:
        pytest.skip("the install's main.scm is not the 1.0 US script")
    map_data = jp.JobMapData(
        hospitals=(jp.Hospital((10.0, 20.0, 5.0), (12.0, 22.0, 5.0)),),
        destinations=(
            jp.Destination("Downtown", 1.0, 2.0, 3.0),
            jp.Destination("Park", 4.0, 5.0, 6.0),
        ),
        sprays=((7.0, 8.0, 9.0),),
        model_table=389,
    )
    entries = [lift.lift_job(data, spec, map_data=map_data) for spec in lift.JOBS.values()]
    ms = missions.MissionScript(tuple(entries))
    betting = missions.JOB_NUMBERS["betting"]
    econ = se.EconomyScript(
        district=se.DistrictIncome((4.0, 5.0, 6.0), 5000, 10000),
        betting_number=betting,
        betting_slot=missions.job_slot(betting) + missions.SLOT_STATE,
    )
    built = build_minimal_scm(START, missions=ms, economy=econ, houses=_houses())
    assert len(parse_missions(built).offsets) >= len(lift.JOBS)
    _assert_clear_of_mod_shop(_refs(built))


def test_lifted_gyms_keep_to_the_layout(sa_install: Path) -> None:
    """The gym missions and our copy of the GYM thread name only reserved globals, and
    their own ranges lie on no other block of ours (gap register TD-4)."""
    data = (sa_install / "data" / "script" / "main.scm").read_bytes()
    try:
        lift.verify_script(data)
    except lift.LiftError:
        pytest.skip("the install's main.scm is not the 1.0 US script")
    entries, notes = gyms.lift_gyms(data, [5, 6, 7])
    assert len(entries) == 3 and not notes
    ms = missions.MissionScript((_stub(5, "job.betting"), *entries))
    econ = se.EconomyScript(
        district=se.DistrictIncome((4.0, 5.0, 6.0), 5000, 10000),
        betting_number=5,
        betting_slot=missions.job_slot(5) + missions.SLOT_STATE,
    )
    built = build_minimal_scm(START, missions=ms, economy=econ, houses=_houses())
    refs = _refs(built)
    _assert_clear_of_mod_shop(refs)
    ours = list(layout.BASE_RESERVATIONS) + ms.reservations() + econ.reservations()
    layout.check(ours, layout.GLOBAL_SPACE)
    stray = sorted({off for off, _ in refs if layout.owner_of(off, ours) is None})
    assert not stray, f"globals outside every reservation: {stray}"
    kept = {off for off, _ in refs if layout.owner_of(off, ours) == layout.GYM_SHARED_OWNER}
    assert kept == {9648, 21380, 21384, 21388, 21392, 21396}
    gym_slot = missions.job_slot(missions.JOB_NUMBERS["gym_ls"])
    moved = {off for off, _ in refs if gym_slot <= off < gym_slot + missions.SLOT_SIZE}
    state = set(range(gym_slot + missions.SLOT_STATE, gyms.AREA_SCRATCH + 4, 4))
    # registry number and launch count, the eight stock values moved, the area scratch
    assert moved == {gym_slot, gym_slot + 4} | state and len(state) == 9
