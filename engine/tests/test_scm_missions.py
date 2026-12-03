"""Mission groundwork and the side-job lifter (docs/spikes/56).

Everything here runs on synthetic script fragments made by our own assembler, except
the tests that take ``sa_install``: those read the user's own main.scm, skip without
it, and assert structure only (sizes, counts, offsets), never stock content.
"""

from __future__ import annotations

import hashlib
import struct
from pathlib import Path
from typing import Any

import pytest

from saearth.build.glue import sidejobs
from saearth.scm import houses, layout, lift, missions, walk
from saearth.scm.minimal import (
    Assembler,
    End,
    Global,
    GlobalText8,
    Label,
    Local,
    Text,
    build_minimal_scm,
)
from saearth.scm.stock import _segments, parse_header, parse_missions
from saearth.writers.gxt import format_fxt, parse_fxt

START = (0.0, 0.0, 10.0)


def _code_start(data: bytes) -> int:
    return _segments(data)[-1][2]


# ---- the walker ----------------------------------------------------------------------


def test_walk_reads_every_parameter_type_written_by_the_assembler() -> None:
    asm = Assembler()
    asm.label("top")
    asm.op(0x0004, Global(600), 1)  # SET_VAR_INT, int8
    asm.op(0x0006, Local(3), 300)  # SET_LVAR_INT, int16
    asm.op(0x0006, Local(4), 100_000)  # int32
    asm.op(0x0007, Local(5), 1.5)  # SET_LVAR_FLOAT
    asm.op(0x03A4, "JOBNAME")  # 8-byte string
    asm.op(0x03E5, Text("LONGER_TEXT_KEY"))  # length-prefixed
    asm.op(0x05AD, GlobalText8(32864), GlobalText8(32872))
    asm.op(0x004F, Label("top"), 1, 2.0, End())  # START_NEW_SCRIPT, varargs
    asm.op(0x0002, Label("top"))
    data = asm.assemble(100)
    code = walk.walk(data)
    assert [i.opcode for i in code] == [4, 6, 6, 7, 0x3A4, 0x3E5, 0x5AD, 0x4F, 2]
    assert code[-1].end == len(data)
    assert code[0].operands[0].value == 600
    assert code[2].operands[1].value == 100_000
    assert code[3].operands[1].value == 1.5
    assert code[4].operands[0].value == "JOBNAME"
    assert code[5].operands[0].value == "LONGER_TEXT_KEY"
    assert code[7].operands[-1].tag == 0
    assert code[8].targets() == [(code[8].operands[0].pos + 1, 100)]
    refs = walk.global_refs(code)
    assert [(off, size) for _, off, size in refs] == [(600, 4), (32864, 8), (32872, 8)]
    assert walk.highest_local(code) == 5


def test_walk_refuses_what_it_cannot_read_exactly() -> None:
    with pytest.raises(walk.WalkError, match="unknown command"):
        walk.walk(struct.pack("<H", 0x7FFE))
    with pytest.raises(walk.WalkError, match="unknown parameter type"):
        walk.walk(struct.pack("<H", 0x0001) + b"\x30")
    with pytest.raises(walk.WalkError, match="past the end"):
        walk.walk(struct.pack("<H", 0x0001) + b"\x01\x00")
    with pytest.raises(walk.WalkError, match="debug string"):
        walk.walk(struct.pack("<H", 0x05B6) + bytes(128))
    with pytest.raises(walk.WalkError, match="list end"):
        walk.walk(struct.pack("<H", 0x0001) + b"\x00")


def test_negated_conditions_and_array_operands() -> None:
    raw = struct.pack("<H", 0x8038) + b"\x02" + struct.pack("<H", 1636) + b"\x04\x00"
    # SET_VAR_INT on a global array element whose index is a global
    raw += struct.pack("<H", 0x0004) + b"\x07" + struct.pack("<HHBB", 5000, 600, 4, 0x80)
    raw += b"\x04\x01"
    code = walk.walk(raw)
    assert code[0].negated and code[0].opcode == 0x0038
    refs = [(off, size) for _, off, size in walk.global_refs(code)]
    assert refs == [(1636, 4), (5000, 16), (600, 4)]


# ---- mission blocks with block-relative jumps ----------------------------------------


def _own_block(name: str = "OWNJOB") -> Assembler:
    asm = Assembler()
    missions.mission_shell(asm, name, 64, "body", "cleanup")
    asm.label("again")
    asm.op(0x0001, 0)
    missions.show_counter(asm, 0, "SAEPASS")
    missions.mission_passed(asm, 1000)
    asm.op(0x0002, Label("done"))
    asm.label("done")
    missions.mission_body_end(asm)
    asm.label("cleanup")
    missions.mission_cleanup(asm)
    return asm


def test_mission_block_jumps_are_relative_and_land_on_instructions() -> None:
    block = _own_block().assemble_mission()
    code = walk.walk(block)
    assert walk.check_targets(code, 0) == []
    # The stock shape: GOSUB body, GOSUB cleanup, end.
    assert [i.opcode for i in code[:3]] == [0x0050, 0x0050, 0x004E]
    assert code[0].targets()[0][1] == -16
    assert code[3].opcode == 0x03A4


def test_mission_block_refuses_a_jump_to_offset_zero() -> None:
    asm = Assembler()
    asm.label("start")
    asm.op(0x0002, Label("start"))
    with pytest.raises(ValueError, match="offset 0"):
        asm.assemble_mission()


def test_check_targets_refuses_a_jump_between_instructions() -> None:
    # WAIT 0, GOTO into the middle of the WAIT, GOTO into the main part
    raw = struct.pack("<H", 0x0001) + b"\x04\x00"
    raw += struct.pack("<H", 0x0002) + b"\x01" + struct.pack("<i", -3)
    raw += struct.pack("<H", 0x0002) + b"\x01" + struct.pack("<i", 100)
    code = walk.walk(raw)
    with pytest.raises(walk.WalkError, match="not an instruction"):
        walk.check_targets(code, 0)


# ---- relocation and patching ---------------------------------------------------------


def _job_block(extra_global: int | None = None, outer: int = 98073) -> bytes:
    asm = Assembler()
    asm.op(0x0050, Label("body"))
    asm.op(0x0050, Label("cleanup"))
    asm.op(0x004E)
    asm.label("body")
    asm.op(0x0004, Global(1636), 1)
    asm.op(0x0004, Global(596), 1)
    asm.op(0x03A4, "FAKEJOB")
    asm.op(0x0293, Global(52))
    asm.op(0x0843, Local(1), Local(2), Local(3), GlobalText8(32864))
    asm.op(0x0256, Global(8))
    if extra_global is not None:
        asm.op(0x0004, Global(extra_global), 0)
    asm.op(0x0051)
    asm.label("cleanup")
    asm.op(0x0004, Global(1636), 0)
    asm.op(0x0004, Global(596), 0)
    asm.op(0x00D8)
    asm.op(0x004F, Label("outside"), End())
    asm.op(0x0051)
    return asm.assemble_mission({"outside": outer})


def test_relocate_moves_globals_and_lists_the_main_jump() -> None:
    block = _job_block()
    mapping = {596: 24112, 52: 24020, 32864: 24136}
    moved = lift.relocate(block, mapping, {8, 12, 1636}, {98073: "mj_backon"})
    assert len(moved.block) == len(block)
    assert moved.patched == 4
    after = {off for _, off, _ in walk.global_refs(walk.walk(moved.block))}
    assert after == {1636, 8, 24112, 24020, 24136}
    ((pos, old, label),) = moved.externals
    assert (old, label) == (98073, "mj_backon")
    assert struct.unpack_from("<i", moved.block, pos)[0] == 98073
    # Only the patched operands changed.
    diff = [k for k in range(len(block)) if block[k] != moved.block[k]]
    assert len(diff) <= 2 * moved.patched


def test_relocate_refuses_unknown_globals_and_jumps() -> None:
    with pytest.raises(lift.LiftError, match="neither kept nor mapped"):
        lift.relocate(
            _job_block(extra_global=4000), {596: 1, 52: 2, 32864: 3}, {8, 1636}, {98073: "x"}
        )
    with pytest.raises(lift.LiftError, match="unexpected jump"):
        lift.relocate(_job_block(outer=1234), {596: 1, 52: 2, 32864: 3}, {8, 1636}, {98073: "x"})


# ---- the lifter on a synthetic "stock" script ------------------------------------------


def _fake_stock(block: bytes) -> bytes:
    """A main.scm with one mission block: our own writer with a synthetic entry."""
    entry = missions.MissionEntry(id="job.fake", number=64, block=block)
    script = missions.MissionScript((entry,))
    # validate() would refuse the stock offsets in the synthetic block; write it raw.
    data = build_minimal_scm(START, missions=script, unlock_cities=True)
    return data


def _fake_spec(data: bytes, **over: object) -> lift.JobSpec:
    table = parse_missions(data)
    start, end = table.block(0)
    values: dict[str, object] = {
        "name": "firefighter",
        "script_name": "FAKEJOB",
        "stock_index": 0,
        "size": end - start,
        "fingerprint": hashlib.sha256(data[start:end]).hexdigest()[:16],
        "models": (407,),
        "title_key": "FIRE_M",
        "help_key": missions.TEXT_FIRE_HELP,
        "started": 596,
        "private": ((596, 4), (32864, 8)),
        "shared": frozenset({52}),
        "externals": {98073: "mj_backon"},
        "progress": 0,
    }
    values.update(over)
    return lift.JobSpec(**values)  # type: ignore[arg-type]


@pytest.fixture
def fake_stock(monkeypatch: pytest.MonkeyPatch) -> bytes:
    # The synthetic block uses stock offsets on purpose; skip the entry's own check.
    monkeypatch.setattr(missions.MissionScript, "validate", lambda self: None)
    return _fake_stock(_job_block())


def test_lift_job_relocates_a_synthetic_block(fake_stock: bytes) -> None:
    data = fake_stock
    known = {hashlib.sha256(data).hexdigest(): (len(data), "synthetic")}
    entry = lift.lift_job(data, _fake_spec(data), known)
    assert entry.id == "job.firefighter" and entry.number == 1
    slot = missions.job_slot(1) + missions.SLOT_STATE
    assert entry.trigger is not None and entry.trigger.started_global == slot
    used = {s for s, _ in entry.globals_used}
    assert used == {8, 1636, slot, slot + 4, missions.G_CONTROLLER_MODE}
    assert "synthetic" in entry.source


def test_lift_job_refuses_cleanly(fake_stock: bytes) -> None:
    data = fake_stock
    known = {hashlib.sha256(data).hexdigest(): (len(data), "synthetic")}
    with pytest.raises(lift.LiftError, match="file check"):
        lift.lift_job(data, _fake_spec(data))  # not the 1.0 US file
    with pytest.raises(lift.LiftError, match="fingerprint"):
        lift.lift_job(data, _fake_spec(data, fingerprint="0" * 16), known)
    with pytest.raises(lift.LiftError, match="measured as"):
        lift.lift_job(data, _fake_spec(data, stock_index=3), known)
    with pytest.raises(lift.LiftError, match="0 mission blocks"):
        lift.lift_job(data, _fake_spec(data, script_name="NOSUCH"), known)
    with pytest.raises(lift.LiftError, match="global check"):
        lift.lift_job(data, _fake_spec(data, shared=frozenset()), known)


def test_side_job_glue_falls_back_with_a_note(tmp_path: Path) -> None:
    script_dir = tmp_path / "data" / "script"
    script_dir.mkdir(parents=True)
    (script_dir / "main.scm").write_bytes(build_minimal_scm(START))
    script, notes = sidejobs.side_job_script(tmp_path, "firefighter")
    assert script is None
    assert len(notes) == 1 and "firefighter not lifted, file check" in notes[0]
    assert sidejobs.side_job_script(tmp_path, "") == (None, [])
    with pytest.raises(ValueError, match="not known"):
        sidejobs.wanted_jobs("burglary")


# ---- the writer: mission table, launcher, state block --------------------------------


def _synthetic_job() -> missions.MissionEntry:
    block = _job_block()
    spec_map = {596: missions.job_slot(1) + 16, 52: missions.G_CONTROLLER_MODE}
    spec_map[32864] = missions.job_slot(1) + 20
    moved = lift.relocate(block, spec_map, lift.KEEP_GLOBALS, {98073: "mj_backon"})
    trig = missions.VehicleTrigger(
        "FIRE_M", missions.TEXT_FIRE_HELP, models=(407,), started_global=spec_map[596]
    )
    return missions.MissionEntry(
        id="job.firefighter",
        number=1,
        block=moved.block,
        externals=moved.externals,
        locals_used=moved.locals_used,
        trigger=trig,
        globals_used=moved.globals_used,
    )


def test_script_with_a_job_round_trips_through_the_reader() -> None:
    script = missions.MissionScript((_synthetic_job(),))
    data = build_minimal_scm(START, missions=script)
    header = parse_header(data)
    assert header.global_space == 43800
    table = parse_missions(data)
    assert len(table.offsets) == 1 and table.offsets[0] == table.main_size
    assert table.largest_mission == len(script.entries[0].block)
    assert table.largest_locals == script.entries[0].locals_used
    # The whole main part walks, so every command we write has a known shape.
    main = walk.walk(data, _code_start(data), table.main_size)
    ops = [i.opcode for i in main]
    assert 0x0180 in ops  # DECLARE_MISSION_FLAG
    declare = next(i for i in main if i.opcode == 0x0180)
    assert declare.operands[0].value == missions.MISSION_FLAG
    launch = [i for i in main if i.opcode == 0x0417]
    assert launch and all(i.operands[0].value == 0 for i in launch)
    assert any(i.opcode == 0x00DD and i.operands[1].value == 407 for i in main)
    names = {i.operands[0].value for i in main if i.opcode == 0x03A4}
    assert {"MAIN", missions.THREAD_LAUNCHER, missions.THREAD_BACKON} <= names
    # The block's jump into the main part now lands on our BACKON thread.
    start, end = table.block(0)
    block = walk.walk(data, start, end)
    ((_, target),) = walk.check_targets(block, start)
    backon = next(i for i in main if i.opcode == 0x03A4 and i.operands[0].value == "SAEBKON")
    assert target == backon.pos
    # The state block is set at a new game.
    sets: dict[object, object] = {}
    for i in main:
        if i.opcode == 0x0004 and i.operands[0].tag == 2:
            sets.setdefault(i.operands[0].value, i.operands[1].value)
    assert sets[missions.G_MAGIC] == missions.LAYOUT_MAGIC
    assert sets[missions.G_VERSION] == missions.LAYOUT_VERSION
    assert sets[missions.G_CURRENT] == -1
    assert sets[missions.job_slot(1)] == 1


def test_no_missions_writes_no_mission_code() -> None:
    data = build_minimal_scm(START)
    assert data == build_minimal_scm(START, missions=None)
    table = parse_missions(data)
    assert table.offsets == () and table.largest_mission == 0
    ops = {i.opcode for i in walk.walk(data, _code_start(data), table.main_size)}
    assert not ops & {0x0180, 0x0417}


def test_missions_need_unlocked_cities_and_small_blocks() -> None:
    script = missions.MissionScript((_synthetic_job(),))
    with pytest.raises(ValueError, match="unlock_cities"):
        build_minimal_scm(START, missions=script, unlock_cities=False)
    big = missions.MissionEntry(id="job.big", number=2, block=bytes(70_000))
    with pytest.raises(ValueError, match="at most 69000"):
        missions.MissionScript((big,)).validate()
    stray = missions.MissionEntry(id="job.stray", number=3, block=b"\x01", globals_used=((52, 56),))
    with pytest.raises(ValueError, match="outside"):
        missions.MissionScript((stray,)).validate()


def test_save_points_refuse_during_a_mission_only_on_maps_with_missions() -> None:
    save = houses.SavePoint("r", 1.0, 2.0, 3.0, 1.0, 3.0, 3.0, 0.0)
    house = houses.ScriptHouse("h", (1.0, 1.0, 3.0), 2.0, (1.0, 0.0, 3.0), 0, owned=True, room=0)
    hs = houses.HouseScript((house,), (save,), saving=True)
    plain = build_minimal_scm(START, houses=hs)
    script = missions.MissionScript((_synthetic_job(),))
    with_jobs = build_minimal_scm(START, houses=hs, missions=script)
    key = missions.TEXT_NO_SAVE.encode()
    assert key not in plain and key in with_jobs


def test_global_layout_has_no_overlap() -> None:
    script = missions.MissionScript((_synthetic_job(),))
    layout.check([*layout.BASE_RESERVATIONS, *script.reservations()])
    with pytest.raises(ValueError, match="overlap"):
        layout.check([*layout.BASE_RESERVATIONS, layout.Reservation(1632, 1640, "x")])
    # Every job's state fits its slot, inside the block.
    for spec in lift.JOBS.values():
        for new in spec.global_map().values():
            assert missions.G_BLOCK <= new < missions.G_BLOCK_END


def test_our_text_is_valid_fxt() -> None:
    script = missions.MissionScript(())
    text = format_fxt(script.fxt_entries())
    assert parse_fxt(text) == {k.upper(): v for k, v in script.fxt_entries().items()}
    assert all(len(k) <= 7 and k.startswith("SAE") for k in script.fxt_entries())


# ---- the user's own script (skipped without SAEARTH_SA_INSTALL) ------------------------


def test_firefighter_lifts_from_the_users_script(sa_install: Path, tmp_path: Path) -> None:
    data = (sa_install / "data" / "script" / "main.scm").read_bytes()
    try:
        lift.verify_script(data)
    except lift.LiftError:
        pytest.skip("the install's main.scm is not the 1.0 US script")
    spec = lift.JOBS["firefighter"]
    entry = lift.lift_job(data, spec)
    assert len(entry.block) == spec.size
    assert len(entry.externals) == 1
    assert entry.locals_used > 0
    for start, end in entry.globals_used:
        assert missions._allowed_global(start, end)
    script = missions.MissionScript((entry,))
    script.validate()
    built = build_minimal_scm(START, missions=script)
    table = parse_missions(built)
    start, end = table.block(0)
    code = walk.walk(built, start, end)
    assert len(walk.check_targets(code, start)) == 1
    # Glue: the build path lifts it too and writes our text.
    found, notes = sidejobs.side_job_script(sa_install, "firefighter")
    assert found is not None and notes and "job.firefighter" in notes[0]
    assert sidejobs.write_text(tmp_path, found, sa_install) == [sidejobs.FXT_PATH]


def test_stat_181_copy_is_taken_after_the_stat_is_set() -> None:
    data = build_minimal_scm(START, missions=missions.MissionScript((_synthetic_job(),)))
    table = parse_missions(data)
    main = walk.walk(data, _code_start(data), table.main_size)
    set_at = next(k for k, i in enumerate(main) if i.opcode == 0x0629)  # SET_INT_STAT
    get_at = next(k for k, i in enumerate(main) if i.opcode == 0x0652)  # GET_INT_STAT
    assert main[set_at].operands[0].value == 181 and get_at > set_at


# ---- the place-naming jobs: paramedic and taxi patches (spike 56, part A) ------------

from saearth.scm import jobpatch as jp  # noqa: E402

MAP_DATA = jp.JobMapData(
    hospitals=(jp.Hospital((10.0, 20.0, 5.0), (12.0, 22.0, 5.0)),),
    destinations=(jp.Destination("Downtown", 1.0, 2.0, 3.0), jp.Destination("Park", 4.0, 5.0, 6.0)),
    sprays=((7.0, 8.0, 9.0),),
    model_table=389,
)


def _paramedic_block() -> bytes:
    asm = Assembler()
    asm.op(0x0001, 0)
    for k in range(16):
        asm.op(0x050A, Local(201), Local(202), Local(203), 1.5, 2.5, 3.5, Local(204 + k % 8))
    pairs: list[Any] = []
    for v in range(1, 8):
        pairs += [v, Label(f"c{v}")]
    asm.op(0x0871, Local(213), 8, 1, Label("c0"), *pairs)
    rest: list[Any] = [-1, Label("c0")] * 8
    asm.op(0x0872, 8, Label("c8"), *rest)
    for v in range(9):
        asm.label(f"c{v}")
        for local in (167, 168, 169, 173, 174, 175, 197, 198, 199, 200):
            asm.op(0x0007, Local(local), 99.5)
        asm.op(0x0002, Label("end"))
    asm.label("end")
    asm.op(0x0051)
    return asm.assemble_mission()


def test_paramedic_patch_writes_our_hospitals() -> None:
    block = _paramedic_block()
    code = walk.walk(block)
    out, text, note = jp.patch_hospitals(block, code, MAP_DATA)
    assert text == () and "16 distances and 9 cases" in note
    after = walk.walk(bytes(out))
    floats = [o.value for i in after for o in i.operands if o.tag == 6]
    assert 1.5 not in floats and 99.5 not in floats
    assert floats.count(10.0) == 16 + 9 and floats.count(12.0) == 9
    with pytest.raises(lift.LiftError, match="hospital"):
        jp.patch_hospitals(block, code, jp.JobMapData())
    with pytest.raises(lift.LiftError, match="distances"):
        jp.patch_hospitals(block[:0] + _paramedic_block(), code[1:9] + code[17:], MAP_DATA)


def _taxi_block() -> bytes:
    asm = Assembler()
    keys = [f"TX_LS{k}" for k in range(1, 35)] + [f"TX_VE{k}" for k in range(1, 80)]
    for n, key in enumerate(keys + keys[:5]):
        asm.op(0x00BC, key, 5000, 1)
        asm.op(0x0007, Local(121), 1000.0 + n)
        asm.op(0x0007, Local(122), 2000.0)
        asm.op(0x0007, Local(123), 10.0)
    for label in jp.TAXI_ZONES:
        for _ in range(2):
            asm.op(0x0154, Global(12), label)
    for _ in range(9):
        asm.op(0x02A8, 500.0, 600.0, 7.0, 63, Local(98))
    asm.op(0x0051)
    return asm.assemble_mission()


def test_taxi_patch_writes_our_destinations_and_text() -> None:
    block = _taxi_block()
    code = walk.walk(block)
    out, text, _note = jp.patch_destinations(block, code, MAP_DATA)
    after = walk.walk(bytes(out))
    keys = {i.operands[0].value for i in after if i.opcode == 0x00BC}
    assert keys == {"SAET000", "SAET001"}
    zones = [i.operands[1].value for i in after if i.opcode == 0x0154]
    assert zones.count("SAN_AND") == 2 and "LA" not in zones
    floats = {o.value for i in after for o in i.operands if o.tag == 6}
    assert 500.0 not in floats and 1000.0 not in floats and 7.0 in floats
    assert dict(text) == {"SAET000": "Take me to Downtown.", "SAET001": "Take me to Park."}
    with pytest.raises(lift.LiftError, match="destination"):
        jp.patch_destinations(block, code, jp.JobMapData(sprays=((1.0, 1.0, 1.0),)))
    with pytest.raises(lift.LiftError, match="Spray"):
        jp.patch_destinations(block, code, jp.JobMapData(destinations=MAP_DATA.destinations))
    clash = jp.JobMapData(
        destinations=MAP_DATA.destinations, sprays=MAP_DATA.sprays, zone_labels=frozenset({"VE"})
    )
    with pytest.raises(lift.LiftError, match="stock taxi zones"):
        jp.patch_destinations(block, code, clash)


def test_launcher_covers_taxi_and_police_triggers() -> None:
    taxi = missions.VehicleTrigger("TAXI_M", "SAETHLP", taxi=True, started_global=24400)
    cop = missions.VehicleTrigger(
        "COP_M", "SAEVHLP", models=(425,), police=True, model_titles=((425, "COP_M3"),)
    )
    entries = (
        missions.MissionEntry(id="job.taxi", number=4, block=b"\x51\x00", trigger=taxi),
        missions.MissionEntry(id="job.vigilante", number=2, block=b"\x51\x00", trigger=cop),
    )
    data = build_minimal_scm(START, missions=missions.MissionScript(entries))
    table = parse_missions(data)
    main = walk.walk(data, _code_start(data), table.main_size)
    ops = [i.opcode for i in main]
    assert 0x0602 in ops and 0x0596 in ops and 0x056C in ops and 0x02BF in ops
    assert sorted(int(str(i.operands[0].value)) for i in main if i.opcode == 0x0417) == [0, 1]
    titles = {i.operands[0].value for i in main if i.opcode == 0x00BA}
    assert {"TAXI_M", "COP_M", "COP_M3"} <= titles


def test_progress_total_counts_the_jobs_on_the_map() -> None:
    job = _synthetic_job()
    entry = missions.MissionEntry(**{**job.__dict__, "progress": 1})
    data = build_minimal_scm(START, missions=missions.MissionScript((entry,)))
    table = parse_missions(data)
    main = walk.walk(data, _code_start(data), table.main_size)
    totals = [i.operands[0].value for i in main if i.opcode == 0x030D]
    assert totals == [0, 1]  # MAIN's stock-style reset, then the map's own total


def test_the_mission_respect_total_is_set_once_with_or_without_missions() -> None:
    """0997 once at a new game, whether the map has missions or not: a map that left
    the total at 0 opened with the game's "Respect - Lost" help box."""
    plain = build_minimal_scm(START)
    main = walk.walk(plain, _code_start(plain), parse_missions(plain).main_size)
    assert [i.operands[0].value for i in main if i.opcode == 0x0997] == [360]
    job = _synthetic_job()
    data = build_minimal_scm(START, missions=missions.MissionScript((job,)))
    main = walk.walk(data, _code_start(data), parse_missions(data).main_size)
    assert [i.operands[0].value for i in main if i.opcode == 0x0997] == [360]


def test_every_job_lifts_from_the_users_script(sa_install: Path) -> None:
    data = (sa_install / "data" / "script" / "main.scm").read_bytes()
    try:
        lift.verify_script(data)
    except lift.LiftError:
        pytest.skip("the install's main.scm is not the 1.0 US script")
    entries = [lift.lift_job(data, spec, map_data=MAP_DATA) for spec in lift.JOBS.values()]
    script = missions.MissionScript(tuple(entries))
    script.validate()
    assert script.progress_total() == sum(s.progress for s in lift.JOBS.values())
    built = build_minimal_scm(START, missions=script)
    table = parse_missions(built)
    assert len(table.offsets) == len(lift.JOBS)
    for k in range(len(table.offsets)):
        start, end = table.block(k)
        walk.check_targets(walk.walk(built, start, end), start)
    for name in ("paramedic", "taxi"):
        with pytest.raises(lift.LiftError, match="map check"):
            lift.lift_job(data, lift.JOBS[name], map_data=jp.JobMapData(model_table=389))
    with pytest.raises(lift.LiftError, match="model table"):
        lift.lift_job(data, lift.JOBS["taxi"], map_data=jp.JobMapData(model_table=1))
