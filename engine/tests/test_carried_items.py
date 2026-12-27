"""The parachute and the camera: the stock main loop starts PLAYER_PARACHUTE while the
player has the parachute and CAMERA while he has the camera off a mission; our main.scm
does the same on a map whose pickups give the item (``saearth.scm.carried``). Synthetic
scripts for the writer; the facts about the stock scripts need ``SAEARTH_SA_INSTALL`` and
skip without it."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

import pytest

from saearth.build.glue import carried as glue
from saearth.scm import carried as sc
from saearth.scm import layout, lift, missions, reader, walk
from saearth.scm.minimal import StockTables, build_minimal_scm
from saearth.scm.stock import _segments, parse_missions

GLOBAL, FLOAT = 0x02, 0x06
SET_VAR_FLOAT = 0x0005
IS_FLOAT_VAR_GREATER_THAN_FLOAT_VAR = 0x0024
IS_INT_VAR_EQUAL_TO_NUMBER = 0x0038
IS_GLOBAL_VAR_BIT_SET_CONST = 0x08B4
HAS_CHAR_GOT_WEAPON = 0x0491
START_NEW_STREAMED_SCRIPT = 0x0913
GET_NUMBER_OF_INSTANCES = 0x0926
SCRIPT_NAME = 0x03A4
STOCK_INSTANCES = 2852

START = (0.0, 0.0, 5.0)
STOCK = StockTables(("", "TRAY"), (("PLAYER_PARACHUTE", 5631), ("AAA", 8), ("CAMERA", 3792)))
TUNING = {6000: 5.0, 6004: -5.0, 6012: -1.5, 6016: -30.0, 6020: 32.0, 6024: 0.0}
BOTH = sc.CarriedScripts(parachute=0, camera=2, tuning=TUNING)


def _main(data: bytes) -> list[walk.Instruction]:
    return walk.walk(data, _segments(data)[-1][2], parse_missions(data).main_size)


def _args(ins: walk.Instruction) -> list[tuple[int, object]]:
    return [(o.tag, o.value) for o in ins.operands]


def _starts(code: Sequence[walk.Instruction]) -> list[int]:
    return [int(ins.operands[0].value) for ins in code if ins.opcode == START_NEW_STREAMED_SCRIPT]  # type: ignore[arg-type]


def test_both_items_are_started_as_stock_main_starts_them() -> None:
    code = _main(build_minimal_scm(START, stock=STOCK, carried=BOTH))
    names = [ins.operands[0].value for ins in code if ins.opcode == SCRIPT_NAME]
    assert sc.THREAD in names
    assert _starts(code) == [0, 2]
    # The conditions: the parachute (weapon 46) alone; the camera (43) and no mission.
    conds = [k for k, ins in enumerate(code) if ins.opcode == HAS_CHAR_GOT_WEAPON]
    assert [_args(code[k]) for k in conds] == [
        [(GLOBAL, sc.PLAYER_PED), (0x04, sc.WEAPON_PARACHUTE)],
        [(GLOBAL, sc.PLAYER_PED), (0x04, sc.WEAPON_CAMERA)],
    ]
    assert code[conds[0] - 1].operands[0].value == 0  # IF: one condition
    assert code[conds[1] - 1].operands[0].value == 1  # IF: both
    assert _args(code[conds[1] + 1]) == [(GLOBAL, sc.MISSION_FLAG), (0x04, 0)]
    # The instance count in our own global, never stock's scratch.
    counts = [ins for ins in code if ins.opcode == GET_NUMBER_OF_INSTANCES]
    assert [_args(i)[1] for i in counts] == [(GLOBAL, sc.G_INSTANCES)] * 2


def test_the_parachute_tuning_is_set_at_a_new_game() -> None:
    code = _main(build_minimal_scm(START, stock=STOCK, carried=BOTH))
    sets = {
        int(ins.operands[0].value): ins.operands[1].value  # type: ignore[arg-type]
        for ins in code
        if ins.opcode == SET_VAR_FLOAT and ins.operands[0].tag == GLOBAL
    }
    assert sets == TUNING
    # Before the player is made and before the thread starts.
    first_set = min(k for k, i in enumerate(code) if i.opcode == SET_VAR_FLOAT)
    first_start = min(k for k, i in enumerate(code) if i.opcode == 0x004F)
    assert first_set < first_start


def test_the_camera_alone_sets_no_tuning() -> None:
    camera = sc.CarriedScripts(camera=2)
    code = _main(build_minimal_scm(START, stock=STOCK, carried=camera))
    assert _starts(code) == [2]
    assert not [i for i in code if i.opcode == SET_VAR_FLOAT]
    assert camera.reservations() == [
        layout.Reservation(sc.G_INSTANCES, sc.G_BLOCK_END, camera.reservations()[0].owner)
    ]


def test_no_item_no_change() -> None:
    plain = build_minimal_scm(START, stock=STOCK)
    assert build_minimal_scm(START, stock=STOCK, carried=None) == plain
    code = _main(plain)
    assert not [i for i in code if i.opcode in (HAS_CHAR_GOT_WEAPON, START_NEW_STREAMED_SCRIPT)]
    refs = {off for _, off, _ in walk.global_refs(code)}
    assert not refs & ({sc.G_INSTANCES} | set(sc.TUNING))


def test_the_script_keeps_to_its_reservations() -> None:
    # Mod garages are left out here: their carried stock copy names the mod-shop
    # script's own globals, which test_scm_modshops checks.
    ms = missions.MissionScript((missions.MissionEntry(id="job.x", number=5, block=b"\x4e\x00"),))
    data = build_minimal_scm(START, stock=STOCK, carried=BOTH, missions=ms)
    ours = [
        *layout.BASE_RESERVATIONS,
        *ms.reservations(),
        *BOTH.reservations(),
    ]
    layout.check(ours)
    refs = {off for _, off, _ in walk.global_refs(_main(data))}
    stray = sorted(o for o in refs if layout.owner_of(o, ours) is None)
    assert not stray, f"globals outside every reservation: {stray}"
    held = {o for r in layout.HELD_BACK for o in range(r.start, r.end, 4)}
    assert not refs & held
    assert STOCK_INSTANCES not in refs
    # Clear of every stock script's own state, the parachute's included.
    assert not layout.stock_conflicts(BOTH.reservations())


def test_the_switch_words_are_held_back() -> None:
    for off, _ in layout.ITEM_SCRIPT_SWITCHES:
        mine = layout.Reservation(off, off + 4, "ours")
        with pytest.raises(ValueError, match="never ours"):
            layout.check([*layout.BASE_RESERVATIONS, mine])


def test_bad_item_scripts_are_refused() -> None:
    with pytest.raises(ValueError, match="stock tables"):
        build_minimal_scm(START, carried=BOTH)
    with pytest.raises(ValueError, match="tuning"):
        build_minimal_scm(START, stock=STOCK, carried=sc.CarriedScripts(parachute=0))
    with pytest.raises(ValueError, match="neither"):
        sc.CarriedScripts().validate()
    with pytest.raises(ValueError, match=r"not 0\.\.2"):
        build_minimal_scm(START, stock=STOCK, carried=sc.CarriedScripts(camera=3))


def test_a_map_without_the_items_reads_nothing(tmp_path: Path) -> None:
    parachute, camera = glue.item_models()
    assert (parachute, camera) == (371, 367)
    # No such item among the pickups: the install is not even opened.
    assert glue.carried_scripts(tmp_path / "nowhere", {1242, 346}, None) == (None, None, [])
    assert glue.pickup_models(None) == set()


# --- the stock side (the user's own files) -------------------------------------------


def _stock_main(sa_install: Path) -> bytes:
    data = (sa_install / "data" / "script" / "main.scm").read_bytes()
    try:
        lift.verify_script(data)
    except lift.LiftError:
        pytest.skip("the install's main.scm is not the 1.0 US script")
    return data


def _shape(code: Sequence[walk.Instruction]) -> list[tuple[int, bool, list[object]]]:
    """Opcodes with their non-jump operands, the instance global named "count"."""
    out: list[tuple[int, bool, list[object]]] = []
    for ins in code:
        if ins.opcode in (0x0002, 0x004D):
            out.append((ins.opcode, ins.negated, []))
            continue
        args: list[object] = []
        for o in ins.operands:
            if o.tag == GLOBAL and o.value in (STOCK_INSTANCES, sc.G_INSTANCES):
                args.append("count")
            else:
                args.append((o.tag if o.tag not in (0x04, 0x05, 0x01) else "int", o.value))
        out.append((ins.opcode, ins.negated, args))
    return out


def test_our_start_is_the_stock_one(sa_install: Path) -> None:
    """main@60316..60475: the same commands, conditions and numbers as ours, the
    instance count aside."""
    data = _stock_main(sa_install)
    main = [i.instruction for i in reader.read_main(data).main.code]
    k = next(
        j
        for j, ins in enumerate(main)
        if ins.opcode == HAS_CHAR_GOT_WEAPON and _args(ins)[1][1] == sc.WEAPON_PARACHUTE
    )
    end = next(
        j
        for j in range(k, len(main))
        if main[j].opcode == 0x090F and main[j].operands[0].value == 75
    )
    stock = _shape(main[k - 1 : end + 1])  # from the parachute's IF to the camera's mark
    header = StockTables(("",), tuple((f"S{n}", 8) for n in range(79)))
    ours_code = _main(
        build_minimal_scm(
            START, stock=header, carried=sc.CarriedScripts(parachute=0, camera=75, tuning=TUNING)
        )
    )
    j = next(j for j, ins in enumerate(ours_code) if ins.opcode == HAS_CHAR_GOT_WEAPON)
    e = max(j for j, ins in enumerate(ours_code) if ins.opcode == 0x090F)
    ours = _shape(ours_code[j - 1 : e + 1])
    # Stock jumps past the mark after starting; ours jumps on to the next check. Compare
    # without the plain jumps.
    assert [x for x in stock if x[0] != 0x0002] == [x for x in ours if x[0] != 0x0002]


def test_the_stock_start_up_sets_the_tuning_the_parachute_reads(sa_install: Path) -> None:
    data = _stock_main(sa_install)
    tuning = sc.read_tuning(data)
    assert sorted(tuning) == sorted(sc.TUNING)
    assert tuning[6016] < 0 and tuning[6020] > 0  # a fall-speed limit and a glide
    script = reader.read_installed_streamed(sa_install, sc.PARACHUTE_SCRIPT)
    assert script.number == 0 and not script.main_jumps
    used = {g.offset for g in script.global_refs()}
    assert set(sc.TUNING) <= used


@pytest.mark.parametrize(
    ("name", "only_read"),
    [
        (sc.PARACHUTE_SCRIPT, set(sc.TUNING) | {6044, 6048, 7608}),
        (sc.CAMERA_SCRIPT, {60, 1560, 5000, 6052}),
    ],
)
def test_the_item_scripts_only_read_what_we_hold(
    sa_install: Path, name: str, only_read: set[int]
) -> None:
    """Each word is a source operand or tested, never the target of a command."""
    script = reader.read_installed_streamed(sa_install, name)
    compares = {IS_FLOAT_VAR_GREATER_THAN_FLOAT_VAR, IS_INT_VAR_EQUAL_TO_NUMBER}
    compares.add(IS_GLOBAL_VAR_BIT_SET_CONST)
    seen = set()
    for ins in script.code:
        for g in ins.globals:
            if g.offset in only_read:
                seen.add(g.offset)
                assert g.operand >= 1 or ins.opcode in compares, (name, ins.pos)
    assert seen == only_read
    held = {o for o, _ in layout.ITEM_SCRIPT_SWITCHES}
    assert held & {g.offset for g in script.global_refs()} == held & only_read


def test_the_parachute_names_its_models_by_the_main_table(sa_install: Path) -> None:
    data = _stock_main(sa_install)
    from saearth.scm.stock import parse_header

    names = parse_header(data[: 1 << 16]).model_names
    for entry, model in sc.PARACHUTE_MODELS.items():
        assert names[entry] == model
    script = reader.read_installed_streamed(sa_install, sc.PARACHUTE_SCRIPT)
    negative = {
        o.value
        for ins in script.code
        for o in ins.instruction.operands
        if o.tag in (0x04, 0x05) and isinstance(o.value, int) and o.value in (-307, -336)
    }
    assert negative == {-e for e in sc.PARACHUTE_MODELS}


def test_the_glue_starts_both_on_the_users_files(sa_install: Path) -> None:
    _stock_main(sa_install)
    parachute, camera = glue.item_models()
    tables, script, notes = glue.carried_scripts(sa_install, {parachute, camera}, None)
    assert tables is not None and script is not None, notes
    assert (script.parachute, script.camera) == (0, 75)
    assert script.tuning is not None and sorted(script.tuning) == sorted(sc.TUNING)
    only_camera = glue.carried_scripts(sa_install, {camera}, tables)[1]
    assert only_camera == sc.CarriedScripts(camera=75)
