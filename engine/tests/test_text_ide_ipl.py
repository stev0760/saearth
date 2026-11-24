from __future__ import annotations

import dataclasses
import math
from pathlib import Path
from typing import Any

import pytest

from saearth.writers._text import TextFormatError
from saearth.writers.ide import (
    IdeFlags,
    IdeObject,
    IdeTimedObject,
    format_ide,
    parse_ide,
    write_ide,
)
from saearth.writers.ipl import (
    EnexFlags,
    IplEnex,
    IplInst,
    assign_lod_indices,
    format_ipl,
    heading_from_quaternion,
    parse_ipl,
    quaternion_from_heading,
    write_ipl,
)


def _close(a: Any, b: Any) -> bool:
    ta, tb = dataclasses.astuple(a), dataclasses.astuple(b)
    if type(a) is not type(b) or len(ta) != len(tb):
        return False
    for u, v in zip(ta, tb, strict=True):
        if isinstance(u, float) or isinstance(v, float):
            if not math.isclose(u, v, abs_tol=2e-6):
                return False
        elif u != v:
            return False
    return True


def _assert_entries_close(a: list[Any], b: list[Any]) -> None:
    assert len(a) == len(b)
    for x, y in zip(a, b, strict=True):
        assert _close(x, y), (x, y)


SAMPLE_IDE = """# comment
objs
5390, laeskateparkLA, glenpark7_lae, 150, 0
5391, laeroad01, laeroads2s, 150.5, 1
end
tobj
5465, laeGlenPark05Nt, glenpark6d_lae, 90, 128, 22, 7
end
path
end
"""


def test_ide_round_trip_exact(tmp_path: Path) -> None:
    entries = parse_ide(SAMPLE_IDE)
    assert entries[0] == IdeObject(5390, "laeskateparkLA", "glenpark7_lae", 150.0, 0)
    assert entries[2] == IdeTimedObject(5465, "laeGlenPark05Nt", "glenpark6d_lae", 90.0, 128, 22, 7)
    path = tmp_path / "a.ide"
    write_ide(entries, path)
    assert parse_ide(path) == entries
    raw = path.read_bytes()
    assert b"\r" not in raw and raw.endswith(b"end\n")
    assert raw.decode() == format_ide(entries)


def test_ide_deterministic(tmp_path: Path) -> None:
    entries = parse_ide(SAMPLE_IDE)
    write_ide(entries, tmp_path / "1.ide")
    write_ide(list(entries), tmp_path / "2.ide")
    assert (tmp_path / "1.ide").read_bytes() == (tmp_path / "2.ide").read_bytes()


def test_ide_flags_value() -> None:
    flags = IdeFlags.DRAW_LAST | IdeFlags.NO_BACKFACE_CULLING
    assert int(flags) == 0x200004
    assert format_ide([IdeObject(1, "a", "b", 100, int(flags))]).splitlines()[1].endswith("2097156")


@pytest.mark.parametrize(
    "entry",
    [
        IdeObject(1, "x" * 20, "tx", 100),
        IdeObject(1, "has space", "tx", 100),
        IdeObject(1, "a,b", "tx", 100),
        IdeObject(1, "a", "tx.txd", 100),
        IdeObject(1, "a", "", 100),
        IdeObject(-1, "a", "tx", 100),
        IdeObject(20000, "a", "tx", 100),
        IdeObject(1, "a", "tx", -1),
        IdeObject(1, "a", "tx", float("nan")),
        IdeObject(1, "a", "tx", 100, flags=-1),
        IdeTimedObject(1, "a", "tx", 100, 0, 25, 3),
    ],
)
def test_ide_rejects(entry: IdeObject) -> None:
    with pytest.raises(TextFormatError):
        format_ide([entry])


def test_ide_accepts_19_chars_and_rejects_duplicates() -> None:
    format_ide([IdeObject(1, "a" * 19, "b" * 19, 100)])
    with pytest.raises(TextFormatError, match="duplicate"):
        format_ide([IdeObject(1, "a", "b", 1), IdeObject(1, "c", "d", 1)])


def test_ide_parse_errors() -> None:
    with pytest.raises(TextFormatError, match="line 2"):
        parse_ide("objs\n1, a, b\nend\n")


SAMPLE_IPL = """# IPL
inst
3563, LODpmedhos2_LAe, 0, 2063.132813, -1731.78125, 15.273438, 0, 0, 0.7071068883, 0.7071066499, -1
3559, medhos, 0, 2021.132813, -1702.820313, 15.5, 0, 0, -0.7071067095, 0.7071068287, 0
end
cull
1 2 3
end
enex
2232.87, -1159.71, 24.94, 0, 1.4, 1.4, 8, 2229.02, -1159.8, 24.94, 90, 0, 4, "MOTEL1", 0, 2, 0, 24
end
"""


def test_ipl_round_trip_exact(tmp_path: Path) -> None:
    entries = parse_ipl(SAMPLE_IPL)
    assert len(entries) == 3
    inst = entries[1]
    assert isinstance(inst, IplInst) and inst.lod_index == 0 and inst.qz == -0.7071067095
    enex = entries[2]
    assert isinstance(enex, IplEnex) and enex.name == "MOTEL1"
    assert enex.flags == EnexFlags.CREATE_LINKED_PAIR
    path = tmp_path / "a.ipl"
    write_ipl(entries, path)
    assert parse_ipl(path) == entries
    raw = path.read_bytes()
    assert b"\r" not in raw
    assert raw.decode() == format_ipl(entries)
    assert "0.7071068883" in raw.decode()


def test_ipl_rejects() -> None:
    good = IplInst(1, "a", 0, 0, 0, 0, 0, 0, 0, 1)
    for bad in (
        dataclasses.replace(good, model="a b"),
        dataclasses.replace(good, model="n" * 20),
        dataclasses.replace(good, id=20000),
        dataclasses.replace(good, interior=-1),
        dataclasses.replace(good, x=float("inf")),
        dataclasses.replace(good, lod_index=-2),
        dataclasses.replace(good, lod_index=5),
        dataclasses.replace(good, lod_index=0),
    ):
        with pytest.raises(TextFormatError):
            format_ipl([bad])
    enex = parse_ipl(SAMPLE_IPL)[2]
    assert isinstance(enex, IplEnex)
    for bad_enex in (
        dataclasses.replace(enex, name="TOOLONGNAME"),
        dataclasses.replace(enex, name='A"B'),
        dataclasses.replace(enex, time_on=30),
    ):
        with pytest.raises(TextFormatError):
            format_ipl([bad_enex])


def test_heading_quaternion_convention() -> None:
    qx, qy, qz, qw = quaternion_from_heading(0)
    assert (qx, qy, qz, qw) == (0.0, 0.0, 0.0, 1.0)
    qx, qy, qz, qw = quaternion_from_heading(90)
    assert qz == pytest.approx(-math.sqrt(0.5)) and qw == pytest.approx(math.sqrt(0.5))
    assert quaternion_from_heading(270) == pytest.approx(quaternion_from_heading(-90))
    assert quaternion_from_heading(180)[3] == pytest.approx(0.0, abs=1e-12)
    for deg in (-179.0, -90.0, 0.0, 33.3, 90.0, 180.0):
        back = heading_from_quaternion(*quaternion_from_heading(deg))
        assert back == pytest.approx(deg)
    for deg in (1, 77, 359):
        assert math.isclose(math.sqrt(sum(c * c for c in quaternion_from_heading(deg))), 1.0)


def _inst(model: str, x: float) -> IplInst:
    return IplInst(100, model, 0, x, 0, 0, 0, 0, 0, 1)


def test_assign_lod_indices() -> None:
    lod_a, lod_b = _inst("LODa", 0), _inst("LODb", 1)
    o1, o2, o3, o4 = _inst("o1", 2), _inst("o2", 3), _inst("o3", 4), _inst("o4", 5)
    out = assign_lod_indices([(o1, lod_a), (o2, lod_b), (o3, lod_a), (o4, None)])
    assert [i.model for i in out] == ["LODa", "LODb", "o1", "o2", "o3", "o4"]
    assert [i.lod_index for i in out] == [-1, -1, 0, 1, 0, -1]
    format_ipl(out)


def test_assign_lod_chain_and_errors() -> None:
    top, mid, leaf = _inst("top", 0), _inst("mid", 1), _inst("leaf", 2)
    out = assign_lod_indices([(leaf, mid), (mid, top)])
    assert [i.model for i in out] == ["top", "mid", "leaf"]
    assert [i.lod_index for i in out] == [-1, 0, 1]
    with pytest.raises(TextFormatError, match="cycle"):
        assign_lod_indices([(top, mid), (mid, top)])
    with pytest.raises(TextFormatError):
        assign_lod_indices([(top, top)])
    with pytest.raises(TextFormatError, match="two different"):
        assign_lod_indices([(leaf, mid), (leaf, top)])


def test_negative_zero_not_written() -> None:
    text = format_ipl([IplInst(1, "a", 0, -0.0, -0.0000001, 0, 0, 0, -0.0, 1)])
    assert "-0" not in text


def test_real_ide_round_trip(sa_install: Path, tmp_path: Path) -> None:
    first = parse_ide(sa_install / "data" / "maps" / "LA" / "LAe.ide")
    assert len(first) > 100
    out = tmp_path / "LAe.ide"
    write_ide(first, out)
    second = parse_ide(out)
    _assert_entries_close(first, second)
    out2 = tmp_path / "LAe2.ide"
    write_ide(second, out2)
    assert out.read_bytes() == out2.read_bytes()


def test_real_ipl_round_trip(sa_install: Path, tmp_path: Path) -> None:
    saw_enex = False
    for rel in ("maps/LA/LAe.ipl", "maps/country/countrye.ipl"):
        first = parse_ipl(sa_install / "data" / rel)
        assert first
        saw_enex = saw_enex or any(isinstance(e, IplEnex) for e in first)
        out = tmp_path / "x.ipl"
        write_ipl(first, out)
        second = parse_ipl(out)
        _assert_entries_close(first, second)
        out2 = tmp_path / "y.ipl"
        write_ipl(second, out2)
        assert out.read_bytes() == out2.read_bytes()
    assert saw_enex
