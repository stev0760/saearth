"""The mod garages' script side (gap register TD-1, TD-2): the patched copy of the stock
mod-shop script and our main.scm's start condition (``saearth.scm.modshops``).

Tests without game files use a small script built here with the tool's own assembler,
shaped like the stock one (stop checks, exit runs, exit headings) but holding none of
its bytes (rule 1). Tests that need the user's own CARMOD1 read ``SAEARTH_SA_INSTALL``
and skip without it. Nothing here was tested in game."""

from __future__ import annotations

import hashlib
import struct
from pathlib import Path

import pytest

from saearth.scm import layout, modshops, reader, walk
from saearth.scm.minimal import Assembler, Global, StockTables, build_minimal_scm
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


def synthetic(fingerprint: bool = True) -> tuple[bytes, modshops.ModShopShape]:
    """A small script with the stock script's structure (3 + 1 + 1 sites, the start's
    zeroing, 3 exit headings and one interior heading) and its shape."""
    asm = Assembler()
    asm.op(0x0001, 0)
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
    data = asm.assemble(0)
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


def _script(fixes: tuple[modshops.HeadingFix, ...] = ()) -> modshops.ModShopScript:
    return modshops.ModShopScript(
        (
            modshops.ScriptGarage("saes000", TF, 1),
            modshops.ScriptGarage("saes001", LL, 1),
            modshops.ScriptGarage("saeg000", TF, TF),
        ),
        66,
        fixes,
    )


def _stock() -> StockTables:
    return StockTables(("",), tuple((f"S{k}", 10) for k in range(79)))


def _main(data: bytes) -> list[walk.Instruction]:
    return walk.walk(data, _segments(data)[-1][2], parse_missions(data).main_size)


def test_the_main_script_starts_the_copy_as_the_stock_main_does() -> None:
    fix = modshops.HeadingFix(30.0, 40.0, 5.0, 300.0)
    data = build_minimal_scm(START, stock=_stock(), mod_shops=_script((fix,)))
    code = _main(data)
    ops = [(i.opcode, tuple(o.value for o in i.operands)) for i in code]
    # A new game: types changed where the IPL carries another, every garage switched on.
    assert (0x02FA, ("SAES000", TF)) in ops and (0x02FA, ("SAES001", LL)) in ops
    assert not any(op == 0x02FA and args[0] == "SAEG000" for op, args in ops)
    assert sum(1 for op, _ in ops if op == 0x0299) == 3
    # The start condition over our names, the instance count in our own global.
    opened = [args[0] for op, args in ops if op == 0x03B0]
    assert opened == ["SAES000", "SAES001", "SAEG000"]
    assert (0x0926, (66, modshops.G_INSTANCES)) in ops
    assert any(op == 0x0913 and args[0] == 66 for op, args in ops)
    assert any(op == 0x090F and args == (66,) for op, args in ops)
    # The heading fix: the site's own heading.
    assert any(op == 0x0175 and args[1] == pytest.approx(300.0) for op, args in ops)
    # Nothing of ours on the gate or in the stock script's state.
    refs = walk.global_refs(code)
    assert not [r for r in refs if r[1] <= layout.MOD_SHOP_GATE < r[1] + r[2]]
    lo, hi = layout.MOD_SHOP_STATE
    assert not [r for r in refs if r[1] < hi and lo < r[1] + r[2]]


def test_without_fixes_the_thread_has_no_heading_part() -> None:
    data = build_minimal_scm(START, stock=_stock(), mod_shops=_script())
    assert not any(i.opcode == 0x0175 for i in _main(data))


def test_the_script_side_refuses_bad_garages() -> None:
    bad = modshops.ModShopScript((modshops.ScriptGarage("toolong1", TF, 1),), 66)
    with pytest.raises(ValueError, match=r"1\.\.7"):
        build_minimal_scm(START, stock=_stock(), mod_shops=bad)
    twice = modshops.ModShopScript(
        (modshops.ScriptGarage("a", TF, 1), modshops.ScriptGarage("A", LL, 1)), 66
    )
    with pytest.raises(ValueError, match="unique"):
        build_minimal_scm(START, stock=_stock(), mod_shops=twice)
    with pytest.raises(ValueError, match="stock tables"):
        build_minimal_scm(START, mod_shops=_script())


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
