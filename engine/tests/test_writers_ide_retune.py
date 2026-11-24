"""Round trip of ``retune_draw_distances``: write the retuned text, read it back, and
compare with the original (only the named draw distances differ)."""

from __future__ import annotations

from pathlib import Path

import pytest

from saearth.writers._text import TextFormatError
from saearth.writers.ide import IdeObject, IdeTimedObject, parse_ide, retune_draw_distances

STOCK_LIKE = (
    "# trees\r\n"
    "objs\r\n"
    "615, veg_tree3, gta_tree_boak, 150, 2130052\r\n"
    "766, Cedar1_hi, tree2, 150, 2097156\n"
    "  775,Elmwee_hi,tree2,150,2097156   # comment\n"
    "end\r\n"
    "tobj\r\n"
    "900, Night_Elm, tree2, 100, 0, 20, 6\r\n"
    "end\r\n"
    "2dfx\r\n"
    "766, 0, 0, 0, 150\r\n"
    "end\r\n"
)


def test_round_trip(tmp_path: Path) -> None:
    text, changed = retune_draw_distances(
        STOCK_LIKE, {"cedar1_hi": 299, "ELMWEE_HI": 299, "night_elm": 250}
    )
    assert changed == 3
    path = tmp_path / "vegepart.ide"
    path.write_bytes(text.encode("latin-1"))
    back = parse_ide(path)
    before = parse_ide(STOCK_LIKE)
    assert len(back) == len(before)
    expected = {"Cedar1_hi": 299.0, "Elmwee_hi": 299.0, "Night_Elm": 250.0}
    for old, new in zip(before, back, strict=True):
        assert (old.id, old.model, old.txd, old.flags) == (new.id, new.model, new.txd, new.flags)
        assert new.draw_distance == expected.get(old.model, old.draw_distance)
    timed = [e for e in back if isinstance(e, IdeTimedObject)]
    assert (timed[0].time_on, timed[0].time_off) == (20, 6)
    # Untouched lines, line endings and other sections stay byte for byte.
    old_lines = STOCK_LIKE.splitlines(keepends=True)
    new_lines = text.splitlines(keepends=True)
    assert len(old_lines) == len(new_lines)
    for a, b in zip(old_lines, new_lines, strict=True):
        if not any(n in a for n in ("Cedar1_hi", "Elmwee_hi", "Night_Elm")):
            assert a == b
        else:
            assert a[-1] == b[-1]
    assert "# comment" in new_lines[4]
    assert new_lines[-2] == "766, 0, 0, 0, 150\r\n"  # 2dfx line with the same id unchanged


def test_nothing_named_is_identity() -> None:
    text, changed = retune_draw_distances(STOCK_LIKE, {"no_such": 10})
    assert (text, changed) == (STOCK_LIKE, 0)
    assert all(isinstance(e, IdeObject) for e in parse_ide(text))


def test_bad_distance() -> None:
    with pytest.raises(TextFormatError):
        retune_draw_distances(STOCK_LIKE, {"cedar1_hi": -1})
