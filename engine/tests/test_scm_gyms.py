"""The gyms' fighting styles (gap register TD-4, TD-6): the stock GYM thread's rooms
read from the user's own main.scm, the three fighting-style missions lifted, our copy
of the thread, and the globals they keep or move (``saearth.scm.gyms``)."""

from __future__ import annotations

from pathlib import Path

import pytest

from saearth.build.glue import gyms as gymglue
from saearth.build.glue import services
from saearth.scm import brains as sb
from saearth.scm import gyms, layout, lift, missions, walk
from saearth.scm.minimal import StockTables, build_minimal_scm
from saearth.scm.stock import _segments, parse_missions

START = (0.0, 0.0, 10.0)
TERMINATE = b"\x4e\x00"
OP_LISTEN_TO_PLAYER_GROUP_COMMANDS = 0x07CB
OP_GIVE_MELEE_ATTACK_TO_CHAR = 0x07FE
STOCK_MOVED = {172, 32608, 32612, 32616, 32620, 32624, 32628, 32632, 292, 296, 300}
"""The gym missions' stock offsets that move into our mission block."""
STYLES = {"gym_ls": 5, "gym_sf": 6, "gym_lv": 7}
"""The fighting style each stock gym teaches (``GIVE_MELEE_ATTACK_TO_CHAR``)."""


def _main(data: bytes) -> list[walk.Instruction]:
    table = parse_missions(data)
    return walk.walk(data, _segments(data)[-1][2], table.main_size)


def _room_stub(number: int, area: int) -> missions.MissionEntry:
    trigger = missions.RoomTrigger(10.0, 20.0, 1000.0, (50.0, 50.0, 10.0), area, gyms.AREA_SCRATCH)
    return missions.MissionEntry(
        id=f"room.{number}", number=number, block=TERMINATE, room_trigger=trigger, progress=1
    )


def _refs(data: bytes) -> list[tuple[int, int]]:
    table = parse_missions(data)
    parts = [(_segments(data)[-1][2], table.main_size)]
    parts += [table.block(k) for k in range(len(table.offsets))]
    out: list[tuple[int, int]] = []
    for start, end in parts:
        out += [(off, n) for _, off, n in walk.global_refs(walk.walk(data, start, end))]
    return out


def _gym_brains() -> sb.BrainTable:
    names = ("GYMBIKE", "GYMBENCH", "GYMTREAD", "GYMDUMB")
    return sb.BrainTable(
        tuple(sb.ObjectBrain(n, k + 1, -(k + 1), 100, 20.0) for k, n in enumerate(names))
    )


# ---- without game files --------------------------------------------------------------


def test_the_gym_state_fits_one_slot() -> None:
    specs = [lift.JOBS[n] for n in gyms.GYM_JOBS]
    assert [s.stock_index for s in specs] == [114, 115, 116]
    starts = {s.state_start() for s in specs}
    assert starts == {missions.job_slot(missions.JOB_NUMBERS["gym_ls"]) + missions.SLOT_STATE}
    slot = missions.job_slot(missions.JOB_NUMBERS["gym_ls"])
    assert specs[0].state_end() <= gyms.AREA_SCRATCH < slot + missions.SLOT_SIZE - 3
    # The three share one mapping, so the style they last taught is one value.
    maps = [s.global_map() for s in specs]
    for off in (32620, 32624, 32628):
        assert len({m[off] for m in maps}) == 1
    for s in specs:
        assert s.keep == lift.GYM_KEEP and s.launch == "room" and s.trigger() is None
        held = {o for a, b in layout.GYM_SHARED for o in range(a, b, 4)}
        assert set(s.keep) == held


def test_the_room_thread_launches_each_room() -> None:
    ms = missions.MissionScript((_room_stub(6, 5), _room_stub(8, 7)))
    ms.validate()
    data = build_minimal_scm(START, missions=ms)
    main = _main(data)
    names = [i.operands[0].value for i in main if i.opcode == 0x03A4]
    assert missions.THREAD_ROOMS in names
    launches = [int(str(i.operands[0].value)) for i in main if i.opcode == 0x0417]
    assert sorted(launches) == [0, 1]
    areas = [
        i.operands[1].value
        for i in main
        if i.opcode == 0x0038 and i.operands[0].value == gyms.AREA_SCRATCH
    ]
    assert areas == [5, 7]
    assert any(i.opcode == 0x03EE for i in main)  # CAN_PLAYER_START_MISSION
    reads = [i for i in main if i.opcode == 0x09E8]
    assert [i.operands[1].value for i in reads] == [gyms.AREA_SCRATCH] * 2
    # The progress total counts one point a gym.
    assert [i.operands[0].value for i in main if i.opcode == 0x030D] == [0, 2]


def test_a_map_without_rooms_has_no_room_thread() -> None:
    stub = missions.MissionEntry(id="m", number=64, block=TERMINATE)
    data = build_minimal_scm(START, missions=missions.MissionScript((stub,)))
    main = _main(data)
    assert missions.THREAD_ROOMS.encode() not in data
    assert not any(i.opcode in (0x03EE, 0x09E8) for i in main)


def test_kept_stock_globals_must_be_held_and_declared() -> None:
    block = bytes([0x04, 0x00, 0x02]) + (9648).to_bytes(2, "little") + bytes([0x04, 0x01])
    used = ((9648, 9652),)
    bare = missions.MissionEntry(id="m", number=6, block=block, globals_used=used)
    with pytest.raises(ValueError, match="outside"):
        missions.MissionScript((bare,)).validate()
    ok = missions.MissionEntry(id="m", number=6, block=block, globals_used=used, stock_globals=used)
    missions.MissionScript((ok,)).validate()
    stray = missions.MissionEntry(
        id="m", number=6, block=block, globals_used=((9700, 9704),),
        stock_globals=((9700, 9704),),
    )  # fmt: skip
    with pytest.raises(ValueError, match="no shared base"):
        missions.MissionScript((stray,)).validate()


def test_the_gym_state_has_one_owner_with_the_brains() -> None:
    for a, b in layout.GYM_SHARED:
        for o in range(a, b, 4):
            assert layout.owner_of(o, layout.BASE_RESERVATIONS) == layout.GYM_SHARED_OWNER
    brains = _gym_brains()
    for r in brains.reservations():
        assert all(not (r.start < b and a < r.end) for a, b in layout.GYM_SHARED)
    ms = missions.MissionScript((_room_stub(6, 5),))
    layout.check([*layout.BASE_RESERVATIONS, *ms.reservations(), *brains.reservations()])
    stock = StockTables(("", *(f"M{k}" for k in range(1, 8))), tuple(("S", 10) for _ in range(6)))
    data = build_minimal_scm(START, stock=stock, missions=ms, brains=brains)
    reserved = [*layout.BASE_RESERVATIONS, *ms.reservations(), *brains.reservations()]
    stray = sorted({o for o, _ in _refs(data) if layout.owner_of(o, reserved) is None})
    assert not stray


def test_the_glue_needs_a_gym_door(tmp_path: Path) -> None:
    script, notes = gymglue.add_gyms(tmp_path, None, {}, ())
    assert script is None and notes == []
    script, notes = gymglue.add_gyms(tmp_path, None, {}, ["GYM9"])
    assert script is None and notes == ["gyms: no stock interior for door GYM9"]
    # A door whose room is known but no main.scm to read: nothing, with a note.
    script, notes = gymglue.add_gyms(tmp_path, None, {"GYM1": 5}, ["GYM1"])
    assert script is None and any("cannot read" in n for n in notes)


# ---- the user's own script (skipped without SAEARTH_SA_INSTALL) ------------------------


def _data(sa_install: Path) -> bytes:
    data = (sa_install / "data" / "script" / "main.scm").read_bytes()
    try:
        lift.verify_script(data)
    except lift.LiftError:
        pytest.skip("the install's main.scm is not the 1.0 US script")
    return data


def test_the_stock_thread_names_three_rooms(sa_install: Path) -> None:
    rooms = gyms.read_rooms(_data(sa_install))
    assert [r.mission for r in rooms] == [114, 115, 116]
    assert [r.area for r in rooms] == [5, 6, 7]
    assert all(r.reach == (50.0, 50.0, 10.0) and r.z > 900.0 for r in rooms)


def test_the_gym_rooms_are_the_door_interiors(sa_install: Path) -> None:
    """The stock interior markers GYM1 to GYM3 (the door table's gym variants) stand in
    the three rooms, each inside its room's box."""
    lines = ["IPL DATA\\MAPS\\INTERIOR\\GEN_INT3.IPL"]
    gym_doors = ["GYM1", "GYM2", "GYM3"]
    areas = services.kept_interior_areas(sa_install, lines, gym_doors)  # type: ignore[no-untyped-call]
    assert areas == {"GYM1": 5, "GYM2": 6, "GYM3": 7}
    _names, _count, where = services.kept_interior_markers(sa_install, lines)  # type: ignore[no-untyped-call]
    rooms = {r.area: r for r in gyms.read_rooms(_data(sa_install))}
    for name, area in areas.items():
        r = rooms[area]
        x, y, z = where[name]
        assert abs(x - r.x) <= r.reach[0] and abs(y - r.y) <= r.reach[1]
        assert abs(z - r.z) <= r.reach[2]


def test_the_three_missions_lift(sa_install: Path) -> None:
    data = _data(sa_install)
    entries, notes = gyms.lift_gyms(data, [5, 6, 7])
    assert notes == []
    assert [e.id for e in entries] == ["job.gym_ls", "job.gym_sf", "job.gym_lv"]
    for e in entries:
        name = e.id.removeprefix("job.")
        spec = lift.JOBS[name]
        assert len(e.block) == spec.size and e.progress == 1 and not e.externals
        code = walk.walk(e.block)
        ops = {i.opcode for i in code}
        assert OP_LISTEN_TO_PLAYER_GROUP_COMMANDS in ops
        styles = {
            i.operands[1].value
            for i in code
            if i.opcode == OP_GIVE_MELEE_ATTACK_TO_CHAR and i.operands[0].value == 12
        }
        assert styles == {STYLES[name]}
        offs = {off for _, off, _ in walk.global_refs(code)}
        # The state the gym machines share stays at the stock offsets ...
        assert {9648, 21380} <= offs
        # ... the rest moved into the mission block.
        assert not offs & STOCK_MOVED
        assert e.room_trigger is not None and e.room_trigger.area_scratch == gyms.AREA_SCRATCH


def test_only_the_rooms_with_doors_are_carried(sa_install: Path) -> None:
    data = _data(sa_install)
    entries, notes = gyms.lift_gyms(data, [6])
    assert [e.id for e in entries] == ["job.gym_sf"] and notes == []
    entries, notes = gyms.lift_gyms(data, [6, 9])
    assert [e.id for e in entries] == ["job.gym_sf"]
    assert notes == ["gyms: no stock gym room in interior areas [9]"]


def test_the_compiled_script_with_gyms_keeps_to_the_layout(sa_install: Path) -> None:
    data = _data(sa_install)
    entries, _ = gyms.lift_gyms(data, [5, 6, 7])
    firefighter = lift.lift_job(data, lift.JOBS["firefighter"])
    ms = missions.MissionScript((firefighter, *entries))
    ms.validate()
    brains = _gym_brains()
    stock = StockTables(("", *(f"M{k}" for k in range(1, 8))), tuple(("S", 10) for _ in range(6)))
    built = build_minimal_scm(START, stock=stock, missions=ms, brains=brains)
    table = parse_missions(built)
    assert len(table.offsets) == 4
    for k in range(len(table.offsets)):
        start, end = table.block(k)
        walk.check_targets(walk.walk(built, start, end), start)
    for name in (b"GYMLS", b"GYMSF", b"GYMLV", missions.THREAD_ROOMS.encode()):
        assert name in built
    main = _main(built)
    launched = sorted(int(str(i.operands[0].value)) for i in main if i.opcode == 0x0417)
    assert launched == [0, 1, 2, 3]
    reserved = [*layout.BASE_RESERVATIONS, *ms.reservations(), *brains.reservations()]
    stray = sorted({o for o, _ in _refs(built) if layout.owner_of(o, reserved) is None})
    assert not stray, f"globals outside every reservation: {stray}"
    lo, hi = layout.MOD_SHOP_STATE
    assert not [o for o, n in _refs(built) if o < hi and lo < o + n]


def test_a_map_without_a_gym_carries_none_of_it(sa_install: Path) -> None:
    data = _data(sa_install)
    firefighter = lift.lift_job(data, lift.JOBS["firefighter"])
    ms = missions.MissionScript((firefighter,))
    built = build_minimal_scm(START, missions=ms)
    for name in (b"GYMLS", b"GYMSF", b"GYMLV", missions.THREAD_ROOMS.encode()):
        assert name not in built
    table = parse_missions(built)
    for k in range(len(table.offsets)):
        start, end = table.block(k)
        ops = {i.opcode for i in walk.walk(built, start, end)}
        assert OP_LISTEN_TO_PLAYER_GROUP_COMMANDS not in ops
    # The glue leaves a script alone when the map has no gym door.
    same, notes = gymglue.add_gyms(sa_install, ms, {"GYM1": 5}, ())
    assert same is ms and notes == []


def test_the_glue_adds_the_gyms_of_the_doors(sa_install: Path) -> None:
    _data(sa_install)
    script, notes = gymglue.add_gyms(sa_install, None, {"GYM1": 5, "GYM3": 7}, ["GYM1", "GYM3"])
    assert script is not None
    assert [e.id for e in script.ordered()] == ["job.gym_ls", "job.gym_lv"]
    assert any("job.gym_ls" in n and "area 5" in n for n in notes)
    built = build_minimal_scm(START, missions=script)
    assert b"GYMLS" in built and b"GYMLV" in built and b"GYMSF" not in built
