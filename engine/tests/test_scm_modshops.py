"""The mod garages' script side (gap register TD-1, TD-2): the patched copy of the stock
mod-shop script, carried in our main.scm, and our start condition for it
(``saearth.scm.modshops``).

Tests without game files use a small script built here with the tool's own assembler,
shaped like the stock one (stop checks, exit runs, exit headings) but holding none of
its bytes (rule 1). Tests that need the user's own CARMOD1 read ``SAEARTH_SA_INSTALL``
and skip without it. The carried copy was not tested in game."""

from __future__ import annotations

import hashlib
import struct
from pathlib import Path

import pytest

from saearth.scm import layout, modshops, reader, walk
from saearth.scm.minimal import (
    Assembler,
    End,
    Global,
    Label,
    StockTables,
    build_minimal_scm,
    read_restart_points,
)
from saearth.scm.stock import _segments, parse_missions

START = (0.0, 0.0, 10.0)
TF, LL, WA = modshops.TYPE_TRANSFENDER, modshops.TYPE_LOCO_LOW, modshops.TYPE_WHEEL_ARCH
CAR = 41724


def _check(asm: Assembler, label: str, point: tuple[float, float, float]) -> None:
    asm.label(label)
    asm.op(0x0103, Global(12), *point, 4.0, 4.0, 2.0, 1)


def _exit(asm: Assembler, label: str, point: tuple[float, float, float]) -> None:
    for k, (g, v) in enumerate(zip(modshops.EXIT_GLOBALS, point, strict=True)):
        asm.label(f"{label}_{k}")
        asm.op(0x0005, Global(g), v)


def synthetic(
    fingerprint: bool = True, control: bool = False
) -> tuple[bytes, modshops.ModShopShape]:
    """A small script with the stock script's structure (3 + 1 + 1 sites, the start's
    zeroing, 3 exit headings and one interior heading) and its shape. With ``control``
    it also loops, calls a subroutine and ends itself twice, its jumps written as a
    streamed script writes them (minus the offset from its start)."""
    asm = Assembler()
    asm.op(0x0001, 0)
    if control:
        asm.op(0x03A4, "CARMOD")
        asm.label("top")
        asm.op(0x0001, 0)
        asm.op(0x0050, Label("sub"))  # GOSUB
    _exit(asm, "zero", (0.0, 0.0, 0.0))
    points = [(100.0 + k, 200.0 + k, 10.0 + k) for k in range(5)]
    for k in range(3):
        _check(asm, f"idle{k}", points[k])
    for k in range(3):
        _check(asm, f"pick{k}", points[k])
        _exit(asm, f"exit{k}", points[k])
    asm.op(0x0175, Global(CAR), 90.0)  # an interior heading: never patched
    _check(asm, "low", points[3])
    _exit(asm, "lowexit", points[3])
    _check(asm, "race", points[4])
    _exit(asm, "raceexit", points[4])
    for t, h in ((TF, 0.0), (LL, 180.0), (WA, 90.0)):
        asm.label(f"head{t}")
        asm.op(0x0175, Global(CAR), h)
    asm.op(0x0001, 0)
    if control:
        asm.op(0x0002, Label("top"))
        asm.label("sub")
        asm.op(0x00D6, 0)
        asm.op(0x0038, Global(9328), 0)  # the gate, read
        asm.op(0x004D, Label("bye"))  # a jump onto a terminate
        asm.op(0x0051)  # RETURN
        asm.label("bye")
        asm.op(0x004E)
        asm.op(0x004E)
    data = asm.assemble_mission() if control else asm.assemble(0)
    at = asm.labels(0)

    def run(label: str) -> tuple[int, int, int]:
        return (at[f"{label}_0"], at[f"{label}_1"], at[f"{label}_2"])

    shape = modshops.ModShopShape(
        size=len(data),
        fingerprint=hashlib.sha256(data).hexdigest()[:16] if fingerprint else None,
        slots=(
            (
                TF,
                tuple(
                    modshops.SiteSlot((at[f"idle{k}"], at[f"pick{k}"]), run(f"exit{k}"))
                    for k in range(3)
                ),
            ),
            (LL, (modshops.SiteSlot((at["low"],), run("lowexit")),)),
            (WA, (modshops.SiteSlot((at["race"],), run("raceexit")),)),
        ),
        headings=((TF, at[f"head{TF}"]), (LL, at[f"head{LL}"]), (WA, at[f"head{WA}"])),
        exit_zeroing=run("zero"),
    )
    return data, shape


def _points_of(data: bytes, shape: modshops.ModShopShape) -> dict[str, object]:
    """Read back through the walker: every slot's checks and exit, every heading."""
    script = reader.read_streamed_bytes("TEST", data)
    at = {ins.pos: ins for ins in script.code}
    out: dict[str, object] = {}
    for t, slots in shape.slots:
        for k, slot in enumerate(slots):
            out[f"{t}/{k}/checks"] = [at[p].triples[0].value for p in slot.checks]
            out[f"{t}/{k}/exit"] = tuple(at[p].floats[0].value for p in slot.exit)
    for t, p in shape.headings:
        out[f"{t}/heading"] = at[p].floats[0].value
    return out


def _f32(v: float) -> float:
    return float(struct.unpack("<f", struct.pack("<f", v))[0])


def test_the_synthetic_script_has_the_measured_shape() -> None:
    data, shape = synthetic()
    assert modshops.check_shape(reader.read_streamed_bytes("TEST", data), data, shape) == []


def test_patch_round_trip_writes_only_the_points() -> None:
    data, shape = synthetic()
    sites = [
        modshops.Site(TF, 10.5, -20.25, 3.0, 45.0),
        modshops.Site(LL, -1.0, 2.0, 0.5, 200.0),
        modshops.Site(TF, 30.0, 40.0, 5.0, 300.0),
    ]
    out = modshops.patch(data, sites, shape)
    assert len(out.data) == len(data)
    got = _points_of(out.data, shape)
    tf1 = (_f32(10.5), _f32(-20.25), _f32(3.0))
    tf2 = (_f32(30.0), _f32(40.0), _f32(5.0))
    unused = modshops.UNUSED_POINT
    assert got[f"{TF}/0/checks"] == [tf1, tf1] and got[f"{TF}/0/exit"] == tf1
    assert got[f"{TF}/1/checks"] == [tf2, tf2] and got[f"{TF}/1/exit"] == tf2
    assert got[f"{TF}/2/checks"] == [unused, unused] and got[f"{TF}/2/exit"] == unused
    assert got[f"{LL}/0/checks"] == [(-1.0, 2.0, 0.5)] and got[f"{LL}/0/exit"] == (-1.0, 2.0, 0.5)
    assert got[f"{WA}/0/checks"] == [unused] and got[f"{WA}/0/exit"] == unused
    # One heading per kind: the first site's; a kind without a site keeps its own.
    assert got[f"{TF}/heading"] == 45.0 and got[f"{LL}/heading"] == 200.0
    assert got[f"{WA}/heading"] == 90.0
    assert out.headings == {TF: 45.0, LL: 200.0}
    # Every byte outside the float values the shape names is the input's.
    script = reader.read_streamed_bytes("TEST", data)
    at = {ins.pos: ins for ins in script.code}
    touched: set[int] = set()
    for _, slots in shape.slots:
        for slot in slots:
            for p in slot.checks:
                for v in at[p].triples[0].value_pos:
                    touched.update(range(v, v + 4))
            for p in slot.exit:
                v = at[p].floats[0].value_pos
                touched.update(range(v, v + 4))
    for _, p in shape.headings:
        v = at[p].floats[0].value_pos
        touched.update(range(v, v + 4))
    assert all(out.data[k] == data[k] for k in range(len(data)) if k not in touched)
    # Deterministic.
    assert modshops.patch(data, sites, shape).data == out.data


def test_patch_refuses_another_script() -> None:
    data, shape = synthetic()
    with pytest.raises(modshops.ModShopError, match="bytes"):
        modshops.patch(data + b"\x01\x00\x04\x00", [], shape)
    changed = bytearray(data)
    changed[-1] ^= 1  # the last WAIT's value: still walks, the fingerprint differs
    with pytest.raises(modshops.ModShopError, match="fingerprint"):
        modshops.patch(bytes(changed), [], shape)
    # A stop check the shape does not list (another site in a changed script).
    asm = Assembler()
    _check(asm, "x", (1.0, 2.0, 3.0))
    extra = data + asm.assemble(len(data))
    loose = modshops.ModShopShape(len(extra), None, shape.slots, shape.headings, shape.exit_zeroing)
    with pytest.raises(modshops.ModShopError, match="does not list"):
        modshops.patch(extra, [], loose)
    # A shape pointing at the wrong instruction.
    (t, slots), *rest = shape.slots
    moved = modshops.SiteSlot((slots[0].checks[0] + 1,), slots[0].exit)
    wrong = modshops.ModShopShape(
        shape.size, None, ((t, (moved, *slots[1:])), *rest), shape.headings, shape.exit_zeroing
    )
    with pytest.raises(modshops.ModShopError, match="stop check"):
        modshops.patch(data, [], wrong)


def test_patch_refuses_sites_beyond_the_script() -> None:
    data, shape = synthetic()
    with pytest.raises(modshops.ModShopError, match="2 garages of type 36"):
        modshops.patch(data, [modshops.Site(LL, 0, 0, 0, 0), modshops.Site(LL, 1, 1, 1, 0)], shape)
    with pytest.raises(modshops.ModShopError, match="4 garages of type 38"):
        modshops.patch(data, [modshops.Site(TF, k, 0, 0, 0) for k in range(4)], shape)
    with pytest.raises(modshops.ModShopError, match="not a mod-shop type"):
        modshops.patch(data, [modshops.Site(5, 0, 0, 0, 0)], shape)


def test_stock_stops_lists_each_site_once() -> None:
    data, shape = synthetic()
    stops = modshops.stock_stops(data, shape)
    assert stops == [(100.0 + k, 200.0 + k, 10.0 + k) for k in range(5)]


# ---- our main.scm --------------------------------------------------------------------


def _script(
    fixes: tuple[modshops.HeadingFix, ...] = (), carried: modshops.Carried | None = None
) -> modshops.ModShopScript:
    return modshops.ModShopScript(
        (
            modshops.ScriptGarage("saes000", TF, 1),
            modshops.ScriptGarage("saes001", LL, 1),
            modshops.ScriptGarage("saeg000", TF, TF),
        ),
        carried if carried is not None else modshops.carry(synthetic(control=True)[0]),
        fixes,
    )


def _stock() -> StockTables:
    return StockTables(("",), tuple((f"S{k}", 10) for k in range(79)))


def _main(data: bytes) -> list[walk.Instruction]:
    return walk.walk(data, _segments(data)[-1][2], parse_missions(data).main_size)


def _carried_span(data: bytes) -> tuple[list[walk.Instruction], int, int]:
    """(the main part's instructions, start, end of the carried copy): the copy starts
    where our thread's START_NEW_SCRIPT points, right after it sets the guard, and runs
    to the end of the main part's code."""
    code = _main(data)
    guard = [
        k
        for k, i in enumerate(code)
        if i.opcode == 0x0004 and [o.value for o in i.operands] == [modshops.G_INSTANCES, 1]
    ]
    assert len(guard) == 1
    start = code[guard[0] + 1]
    assert start.opcode == 0x004F
    target = start.operands[0].value
    assert isinstance(target, int)
    return code, target, parse_missions(data).main_size


def check_carried(
    data: bytes, carried: modshops.Carried, shape: modshops.ModShopShape, expect: dict[str, object]
) -> None:
    """The checks of a main.scm carrying ``carried``: every jump of the copy lands on one
    of its own instructions, the walked points hold ``expect`` (``_points_of`` keys),
    nothing writes the gate, nothing outside the copy names the gate or the copy's
    state, and nothing streams or starts a streamed script."""
    code, lo, hi = _carried_span(data)
    assert hi - lo == len(carried.code)
    mine = [i for i in code if lo <= i.pos < hi]
    starts = {i.pos for i in mine}
    for ins in mine:
        for _, target in ins.targets():
            assert target in starts, f"the jump at {ins.pos} goes to {target}, outside the copy"
    at = {i.pos: reader._read(i) for i in mine}
    got: dict[str, object] = {}
    for t, slots in shape.slots:
        for k, slot in enumerate(slots):
            got[f"{t}/{k}/checks"] = [
                at[lo + carried.moved(p)].triples[0].value for p in slot.checks
            ]
            got[f"{t}/{k}/exit"] = tuple(
                at[lo + carried.moved(p)].floats[0].value for p in slot.exit
            )
    for t, p in shape.headings:
        got[f"{t}/heading"] = at[lo + carried.moved(p)].floats[0].value
    assert got == expect
    # Our flag cleared right before every terminate of the copy.
    ends = [i for i in mine if i.opcode == 0x004E]
    assert len(ends) == len(carried.inserts)
    by_end = {i.end: i for i in mine}
    for e in ends:
        clear = by_end[e.pos]
        assert clear.opcode == 0x0004
        assert [o.value for o in clear.operands] == [modshops.G_INSTANCES, 0]
    # The gate is only read (an IF test), never written; the stock state is the copy's.
    for ins in code:
        refs = walk.global_refs([ins])
        gate = [r for r in refs if r[1] <= layout.MOD_SHOP_GATE < r[1] + r[2]]
        if lo <= ins.pos < hi:
            assert not gate or ins.opcode in (0x0038, 0x0039), f"{ins.opcode:04X} at {ins.pos}"
            continue
        assert not gate, f"the gate named outside the copy at {ins.pos}"
        lo_s, hi_s = layout.MOD_SHOP_STATE
        assert not [r for r in refs if r[1] < hi_s and lo_s < r[1] + r[2]], ins.pos
    # Nothing streams a script: the stock CARMOD1 never runs on our maps.
    assert not [i.pos for i in code if i.opcode in modshops.STREAMED_ONLY]
    # The flag and the thread agree at every frame boundary (so in every save): the flag
    # is written only by the guard, right before START_NEW_SCRIPT, and by the clears,
    # right before a terminate; no WAIT can come between.
    for k, ins in enumerate(code):
        refs = walk.global_refs([ins])
        if not [r for r in refs if r[1] <= modshops.G_INSTANCES < r[1] + r[2]]:
            continue
        values = [o.value for o in ins.operands]
        if ins.opcode in (0x0038, 0x0039) and ins.pos < lo:
            continue  # the guard's test
        assert ins.opcode == 0x0004, f"{ins.opcode:04X} on the flag at {ins.pos}"
        follows = code[k + 1].opcode
        assert (values, follows) in (
            ([modshops.G_INSTANCES, 1], 0x004F),
            ([modshops.G_INSTANCES, 0], 0x004E),
        ), f"the flag set to {values[1]!r} at {ins.pos}, then {follows:04X}"


def test_carry_moves_every_jump_and_clears_the_flag_before_each_end() -> None:
    data, _ = synthetic(control=True)
    out = modshops.carry(data)
    assert len(out.code) == len(data) + 2 * modshops.INSTANCE_CLEAR_SIZE
    assert len(out.inserts) == 2 and len(out.jumps) == 3
    code = walk.walk(out.code)
    starts = {i.pos for i in code}
    for ins in code:
        for _, t in ins.targets():
            assert t < 0 and -t in starts
    # The jump onto the first terminate lands on its clear.
    bye = out.moved(out.inserts[0])
    assert code[[i.pos for i in code].index(bye)].opcode == 0x0004
    assert any(t == -bye for i in code for _, t in i.targets())
    # Before the first insert nothing moves.
    first = out.inserts[0]
    assert out.moved(first) == first and out.moved(first + 1) == first + 8
    # Deterministic.
    assert modshops.carry(data) == out


def test_carry_refuses_what_it_cannot_carry() -> None:
    data, _ = synthetic()  # never ends itself
    with pytest.raises(modshops.ModShopError, match="never ends"):
        modshops.carry(data)
    asm = Assembler()
    asm.op(0x0001, 0)
    asm.op(0x0002, Label("main_part"))
    asm.op(0x004E)
    jumpy = asm.assemble_mission({"main_part": 1234})
    with pytest.raises(modshops.ModShopError, match="main part"):
        modshops.carry(jumpy)
    asm = Assembler()
    asm.op(0x0913, 66, End())  # START_NEW_STREAMED_SCRIPT
    asm.op(0x004E)
    with pytest.raises(modshops.ModShopError, match="streamed"):
        modshops.carry(asm.assemble(0))


def test_the_main_script_carries_the_copy_and_starts_it() -> None:
    data0, shape = synthetic(control=True)
    sites = [modshops.Site(TF, 10.5, -20.25, 3.0, 45.0), modshops.Site(WA, 1.0, 2.0, 3.0, 90.0)]
    patched = modshops.patch(data0, sites, shape)
    fix = modshops.HeadingFix(30.0, 40.0, 5.0, 300.0)
    script = _script((fix,), modshops.carry(patched.data))
    data = build_minimal_scm(START, stock=_stock(), mod_shops=script)
    code = _main(data)
    ops = [(i.opcode, tuple(o.value for o in i.operands)) for i in code]
    # A new game: types changed where the IPL carries another, every garage switched on.
    assert (0x02FA, ("SAES000", TF)) in ops and (0x02FA, ("SAES001", LL)) in ops
    assert not any(op == 0x02FA and args[0] == "SAEG000" for op, args in ops)
    assert sum(1 for op, _ in ops if op == 0x0299) == 3
    # The start condition over our names, the guard in our own global.
    opened = [args[0] for op, args in ops if op == 0x03B0]
    assert opened == ["SAES000", "SAES001", "SAEG000"]
    assert (0x0004, (modshops.G_INSTANCES, 1)) in ops
    # The heading fix: the site's own heading.
    assert any(op == 0x0175 and args[1] == pytest.approx(300.0) for op, args in ops)
    expect = _points_of(patched.data, shape)
    check_carried(data, script.carried, shape, expect)
    # The restart points read back past the carried copy.
    assert read_restart_points(data) == read_restart_points(
        build_minimal_scm(START, stock=_stock())
    )


def test_without_fixes_the_thread_has_no_heading_part() -> None:
    data = build_minimal_scm(START, stock=_stock(), mod_shops=_script())
    code, lo, _ = _carried_span(data)
    assert not any(i.opcode == 0x0175 for i in code if i.pos < lo)


def test_a_map_without_mod_garages_has_none_of_it() -> None:
    data = build_minimal_scm(START, stock=_stock())
    code = _main(data)
    assert not any(i.opcode in (0x03B0, 0x004E) for i in code)
    assert modshops.THREAD not in {i.operands[0].value for i in code if i.opcode == 0x03A4}


def test_the_script_side_refuses_bad_garages() -> None:
    copy = modshops.carry(synthetic(control=True)[0])
    bad = modshops.ModShopScript((modshops.ScriptGarage("toolong1", TF, 1),), copy)
    with pytest.raises(ValueError, match=r"1\.\.7"):
        build_minimal_scm(START, stock=_stock(), mod_shops=bad)
    twice = modshops.ModShopScript(
        (modshops.ScriptGarage("a", TF, 1), modshops.ScriptGarage("A", LL, 1)), copy
    )
    with pytest.raises(ValueError, match="unique"):
        build_minimal_scm(START, stock=_stock(), mod_shops=twice)


def test_our_block_is_clear_of_every_stock_script() -> None:
    ours = _script().reservations()
    layout.check([*layout.BASE_RESERVATIONS, *ours], layout.GLOBAL_SPACE)
    assert layout.stock_conflicts(ours) == []


# ---- the user's own files ------------------------------------------------------------


def test_the_stock_shape_is_the_users_script(sa_install: Path) -> None:
    number, data = modshops.installed_script(sa_install)
    assert number == 66
    script = reader.read_streamed_bytes(modshops.SCRIPT_NAME, data)
    assert modshops.check_shape(script, data, modshops.STOCK_SHAPE) == []
    # The five stock stop points, as docs/research/mod-shop-script.md lists them.
    stops = modshops.stock_stops(data)
    assert [tuple(round(v, 3) for v in p) for p in stops] == [
        (1042.013, -1019.927, 31.127),
        (-1935.528, 247.029, 33.561),
        (2387.075, 1050.511, 9.812),
        (2645.112, -2045.745, 12.607),
        (-2723.845, 217.804, 3.585),
    ]


def _flow(code: list[walk.Instruction], start: int) -> set[int]:
    """Positions reachable from ``start`` (a GOSUB counts as going on after it)."""
    at = {i.pos: k for k, i in enumerate(code)}
    seen: set[int] = set()
    todo = [start]
    while todo:
        pos = todo.pop()
        if pos in seen:
            continue
        seen.add(pos)
        k = at[pos]
        ins = code[k]
        nxt = [code[k + 1].pos] if k + 1 < len(code) else []
        jumps = [-t for _, t in ins.targets()]
        if ins.opcode == 0x0002:  # GOTO
            todo += jumps
        elif ins.opcode in (0x004E, 0x0051):  # TERMINATE_THIS_SCRIPT, RETURN
            pass
        else:
            todo += jumps + nxt
    return seen


def test_when_the_users_script_ends(sa_install: Path) -> None:
    """When CARMOD1 ends itself (docs/research/mod-shop-script.md, "When it ends"): only
    through its cleanup subroutine, which always terminates, and that is called on four
    conditions, none of which is leaving the area, leaving the car or the door closing.
    So an idle copy runs until the next visit ends or the player dies or is arrested."""
    _, data = modshops.installed_script(sa_install)
    code = walk.walk(data)
    at = {i.pos: i for i in code}
    jumped = {-t for i in code for _, t in i.targets()}
    assert [i.pos for i in code if i.opcode == 0x004E] == [14255, 24475]
    # The last instruction follows a RETURN and nothing jumps to it: never reached.
    assert code[-2].opcode == 0x0051 and 24475 not in jumped
    reach = _flow(code, 0)
    assert 14255 in reach and 24475 not in reach
    # The cleanup (@13950) always reaches the terminate; its RETURN never runs.
    cleanup = _flow(code, 13950)
    assert 14255 in cleanup and 14257 not in cleanup and 14257 not in jumped
    assert all(13950 <= p <= 14255 for p in cleanup)
    # Its callers, and the condition in front of each.
    calls = sorted(i.pos for i in code if i.opcode == 0x0050 and i.targets()[0][1] == -13950)
    assert calls == [10071, 10232, 10881, 13936]
    # @13936: the player is not playing (wasted or busted), tested at the loop's head.
    assert at[1414].opcode == 0x0256 and at[1419].targets()[0][1] == -13936
    assert 13936 in jumped and at[13929].opcode == 0x0002  # reached only by that jump
    # @10071: the visit is over (step 4) and the player's car has left the 4 m box
    # around the exit; straight on from there to the call.
    assert at[9966].opcode == 0x0038 and [o.value for o in at[9966].operands] == [40332, 4]
    exit_check = at[9984]
    assert exit_check.opcode == 0x0100 and exit_check.negated
    assert [o.value for o in exit_check.operands[1:4]] == list(modshops.EXIT_GLOBALS)
    straight = [i for i in code if 10015 < i.pos < 10071]
    assert not any(i.targets() for i in straight)
    # @10232 and @10881: the car was destroyed while its parts were on show.
    assert at[10220].opcode == 0x0119 and at[10869].opcode == 0x0119
    # The engine never ends it on a death or an arrest by itself.
    assert at[1391].opcode == 0x0111 and at[1391].operands[0].value == 0
    # Nothing else ends a thread or checks a garage door.
    assert not [i.pos for i in code if i.opcode in (0x0459, 0x03B0)]


def test_patching_the_users_script_round_trips(sa_install: Path) -> None:
    sites = [
        modshops.Site(TF, 100.0, 200.0, 10.0, 30.0),
        modshops.Site(WA, -50.0, 60.0, 4.0, 270.0),
    ]
    number, out = modshops.patch_installed(sa_install, sites)
    assert number == 66
    _, data = modshops.installed_script(sa_install)
    assert len(out.data) == len(data) == modshops.STOCK_SHAPE.size
    got = _points_of(out.data, modshops.STOCK_SHAPE)
    assert got[f"{TF}/0/exit"] == (100.0, 200.0, 10.0)
    assert got[f"{WA}/0/checks"] == [(-50.0, 60.0, 4.0)]
    assert got[f"{TF}/1/exit"] == modshops.UNUSED_POINT
    assert got[f"{LL}/0/exit"] == modshops.UNUSED_POINT
    assert got[f"{TF}/heading"] == 30.0 and got[f"{WA}/heading"] == 270.0
    assert got[f"{LL}/heading"] == 180.0
    # The copy still walks, with no jump into the main part.
    assert reader.read_streamed_bytes("COPY", out.data).main_jumps == ()


def test_the_users_script_carried_in_main_scm(sa_install: Path) -> None:
    """The user's own CARMOD1, patched and carried: every jump lands inside the copy, the
    42 values hold the sites', nothing of ours on the gate or the copy's state, nothing
    streamed; the size the research note gives."""
    sites = [
        modshops.Site(TF, 100.0, 200.0, 10.0, 30.0),
        modshops.Site(TF, 110.0, 210.0, 11.0, 30.0),
        modshops.Site(LL, 120.0, 220.0, 12.0, 180.0),
        modshops.Site(WA, -50.0, 60.0, 4.0, 270.0),
    ]
    _, out = modshops.patch_installed(sa_install, sites)
    carried = modshops.carry(out.data)
    assert carried.inserts == (14255, 24475)
    assert len(carried.code) == 24_477 + 14 and len(carried.jumps) == 490
    # Every patched value lies before the first insert: the measured offsets hold.
    shape = modshops.STOCK_SHAPE
    last = max(
        [p for _, slots in shape.slots for sl in slots for p in (*sl.checks, *sl.exit)]
        + [p for _, p in shape.headings]
    )
    assert last < carried.inserts[0]
    script = modshops.ModShopScript((modshops.ScriptGarage("saes000", TF, 1),), carried)
    data = build_minimal_scm(START, stock=_stock(), mod_shops=script)
    expect = _points_of(out.data, shape)
    assert expect[f"{TF}/0/checks"] == [(100.0, 200.0, 10.0)] * 2
    assert expect[f"{TF}/1/exit"] == (110.0, 210.0, 11.0)
    assert expect[f"{TF}/2/exit"] == modshops.UNUSED_POINT
    assert expect[f"{LL}/0/checks"] == [(120.0, 220.0, 12.0)]
    assert expect[f"{WA}/0/exit"] == (-50.0, 60.0, 4.0)
    assert (expect[f"{TF}/heading"], expect[f"{LL}/heading"], expect[f"{WA}/heading"]) == (
        30.0,
        180.0,
        270.0,
    )
    check_carried(data, carried, shape, expect)
    # The byte-pattern readers of our own scripts find nothing extra in the copy.
    from saearth.scm.houses import read_house_script
    from saearth.scm.pickups import read_pickup_script
    from test_pickup_writer import sample_script
    from test_script_globals import _houses

    extras = {"stock": _stock(), "pickups": sample_script(), "houses": _houses()}
    plain = build_minimal_scm(START, **extras)  # type: ignore[arg-type]
    full = build_minimal_scm(START, mod_shops=script, **extras)  # type: ignore[arg-type]
    assert read_restart_points(full) == read_restart_points(plain)
    assert read_pickup_script(full) == read_pickup_script(plain)
    assert read_house_script(full) == read_house_script(plain)
