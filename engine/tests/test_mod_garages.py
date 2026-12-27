"""The mod garages on the map side (gap register TD-1): their kinds as garage lines of
the door table, the default kinds in pick order within the stock script's sites, the
stock set's stop point and swapped models, and the build's site report. Synthetic data,
except the last test, which reads the user's own script (``SAEARTH_SA_INSTALL``) and
writes only into a temporary folder. Nothing here was tested in game."""

from __future__ import annotations

import dataclasses
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from saearth.build.glue import modshops as modglue
from saearth.build.glue.services import write_shop_ipl
from saearth.generate.poi_selection import Pick
from saearth.generate.shop_doors import (
    DoorTableError,
    GaragePlan,
    assign_garage_kinds,
    load_door_table,
    parse_door_table,
)
from saearth.generate.spray_garages import StockGarageSet, place_garage_sets
from saearth.scm import modshops
from saearth.writers.ipl import IplGarage, parse_ipl
from test_restarts import flat, make, pick, street
from test_spray_garages import BBOXES, BOX, PLACEMENTS

TF, LL, WA = modshops.TYPE_TRANSFENDER, modshops.TYPE_LOCO_LOW, modshops.TYPE_WHEEL_ARCH
TABLE = """
garage spray 5 sprite=63
garage mods/tf 38 ipl=1 sprite=27 label=TransFender stock=S models=a,b door=b
garage mods/ll 36 ipl=1 sprite=27 label="Loco Low Co" stock=S models=a,b door=b swap=b:c
garage mods/wa 37 ipl=1 sprite=27 label="Wheel Arch Angels"
order mods tf,ll,wa,tf,tf
"""


def at(pid: str, variant: str | None = None, service: str = "mods") -> Pick:
    return dataclasses.replace(pick(service, pid, 0.0, 0.0, None), variant=variant)


def test_garage_lines_take_kinds() -> None:
    t = parse_door_table(TABLE, "test")
    assert t.garage_variants("mods") == ("tf", "ll", "wa")
    assert t.order_for("mods") == ("tf", "ll", "wa", "tf", "tf")
    ll = t.garage_for("mods", "ll")
    assert ll is not None and ll.garage_type == LL and ll.written_type == 1
    assert ll.label == "Loco Low Co" and ll.placed_models == ("a", "c") and ll.placed_door == "c"
    assert t.garage_for("mods") is not None and t.garage_for("mods").variant == "tf"  # type: ignore[union-attr]
    spray = t.garage_for("spray", "anything")
    assert spray is not None and spray.written_type == 5


@pytest.mark.parametrize(
    ("text", "match"),
    [
        ("garage m 38\ngarage m/x 38\n", "plain line must come last"),
        ("garage m/x 38\ngarage m/x 38\n", "given twice"),
        ("garage m/x 38 stock=S models=a door=a swap=z:y\n", "swap="),
        ("garage m/x 38\norder m x,y\n", "without a garage line"),
        ("garage m/x 38\norder m x\norder m x\n", "given twice"),
    ],
)
def test_bad_garage_lines_are_refused(text: str, match: str) -> None:
    with pytest.raises(DoorTableError, match=match):
        parse_door_table(text, "test")


def test_default_kinds_follow_the_order_in_pick_order() -> None:
    t = parse_door_table(TABLE, "test")
    picks = [at(f"p{k}") for k in range(5)]
    kinds, refused = assign_garage_kinds(picks, t, modshops.SITES_BY_TYPE)
    assert [kinds[p.id] for p in picks] == ["tf", "ll", "wa", "tf", "tf"]
    assert refused == ()
    # Deterministic, and other services untouched.
    again, _ = assign_garage_kinds([*picks, at("x", service="spray")], t, modshops.SITES_BY_TYPE)
    assert again == kinds


def test_hand_kinds_take_their_slots_first() -> None:
    t = parse_door_table(TABLE, "test")
    picks = [at("a"), at("b", "wa"), at("c"), at("d", "tf")]
    kinds, refused = assign_garage_kinds(picks, t, modshops.SITES_BY_TYPE)
    assert kinds == {"mods/b": "wa", "mods/d": "tf", "mods/a": "ll", "mods/c": "tf"}
    assert refused == ()


def test_beyond_the_scripts_sites_is_refused_in_words() -> None:
    t = parse_door_table(TABLE, "test")
    # A second lowrider shop and a fourth TransFender, chosen by hand.
    picks = [at("a", "ll"), at("b", "ll"), *(at(f"t{k}", "tf") for k in range(4))]
    kinds, refused = assign_garage_kinds(picks, t, modshops.SITES_BY_TYPE)
    why = dict(refused)
    assert "Loco Low Co too many" in why["mods/b"] and "at most 1" in why["mods/b"]
    assert "TransFender too many" in why["mods/t3"] and "at most 3" in why["mods/t3"]
    assert "mods/b" not in kinds and "mods/t3" not in kinds
    # A sixth pick by default: no slot left.
    six = [at(f"p{k}") for k in range(6)]
    kinds, refused = assign_garage_kinds(six, t, modshops.SITES_BY_TYPE)
    assert len(kinds) == 5 and [pid for pid, _ in refused] == ["mods/p5"]
    assert "no mods kind left" in refused[0][1]
    # An unknown kind (an old hand choice).
    _, refused = assign_garage_kinds([at("z", "nope")], t, modshops.SITES_BY_TYPE)
    assert "not one of" in refused[0][1]


def test_the_shipped_table_has_the_three_stock_kinds() -> None:
    t = load_door_table()
    kinds = {v: t.garage_for("mod_garage", v) for v in t.garage_variants("mod_garage")}
    assert {v: r.garage_type for v, r in kinds.items() if r} == {
        "transfender": TF,
        "loco_low": LL,
        "wheel_arch": WA,
    }
    assert all(r is not None and r.sprite == 27 and r.written_type == 1 for r in kinds.values())
    assert t.order_for("mod_garage") == (
        "transfender",
        "loco_low",
        "wheel_arch",
        "transfender",
        "transfender",
    )
    picks = [at(f"p{k}", service="mod_garage") for k in range(5)]
    _, refused = assign_garage_kinds(picks, t, modshops.SITES_BY_TYPE)
    assert refused == ()


def test_the_stock_stop_point_rides_with_the_set() -> None:
    # The stop point 7.5 m in from the door, 0.2 m over the floor; one outside the box
    # (another stock garage's) is ignored.
    stops = [(500.0, 500.0, 10.2), (104.0, 207.5, 10.2)]
    s = StockGarageSet.from_placements(BOX, PLACEMENTS, BBOXES, "door", stops)
    assert s.stop == pytest.approx((0.0, 7.5, 0.2))
    swapped = s.renamed([("door", "door2")])
    assert [m.name for m in swapped.models] == ["shed", "door2"]
    assert swapped.footprint == s.footprint and swapped.stop == s.stop


def test_two_kinds_of_set_keep_clear_of_each_other() -> None:
    plain = StockGarageSet.from_placements(BOX, PLACEMENTS, BBOXES, "door")
    t = parse_door_table(TABLE, "test")
    rule = t.garage_for("mods", "tf")
    b1, b2 = make("one", -8, 20, 16, 20), make("two", 10, 20, 16, 20)
    picks = [pick("spray", "one", 0, 30, "one"), pick("mods", "two", 18, 30, "two")]
    placed, _ = place_garage_sets(
        picks,
        plain,
        [b1, b2],
        street(),
        flat,
        services=("spray", "mods"),
        sets={"mods/two": (plain.renamed([("door", "door2")]), rule)},  # type: ignore[dict-item]
    )
    by = {g.pick_id: g for g in placed}
    assert by["spray/one"].stock is None and by["mods/two"].rule is rule
    assert [m.name for m in by["mods/two"].stock.models] == ["shed", "door2"]  # type: ignore[union-attr]


def _plan(name: str, gtype: int, pid: str, x: float = 0.0, **kw: object) -> GaragePlan:
    # A 6 x 8 m box north of a street: street side at y 0, back at y 8.
    return GaragePlan(
        pid,
        "mod_garage",
        gtype,
        (x - 3.0, 0.0, 9.5),
        (x + 3.0, 0.0),
        (x - 3.0, 8.0, 14.0),
        name,
        27,
        1,
        "bld",
        **kw,  # type: ignore[arg-type]
    )


def test_a_box_without_a_stock_building_stops_cars_in_its_middle() -> None:
    g = _plan("saeg000", TF, "mod_garage/x", 10.0)
    assert g.inside_point() == pytest.approx((10.0, 4.0, 10.15))
    assert g.inside_heading() == pytest.approx(0.0)  # into the box: north
    turned = dataclasses.replace(g, trigger=(1.0, 2.0, 3.0), exit_heading=270.0)
    assert turned.inside_point() == (1.0, 2.0, 3.0) and turned.inside_heading() == 270.0


def test_the_ipl_carries_the_stock_type_and_names_are_unique(tmp_path: Path) -> None:
    g = _plan("saeg000", TF, "mod_garage/x")
    write_shop_ipl([], [g], tmp_path / "shops.ipl")  # type: ignore[no-untyped-call]
    (entry,) = [e for e in parse_ipl(tmp_path / "shops.ipl") if isinstance(e, IplGarage)]
    assert entry.garage_type == 1 and entry.name == "saeg000"
    with pytest.raises(ValueError, match="share a name"):
        write_shop_ipl([], [g, dataclasses.replace(g, name="SAEG000")], tmp_path / "x.ipl")  # type: ignore[no-untyped-call]


def test_the_build_report_lists_every_site(sa_install: Path, tmp_path: Path) -> None:
    """The user's own script, patched for four garages (two TransFenders facing apart):
    the copy carried for main.scm (no file beside it), the report's rows, the heading
    fix for the second."""
    garages = [
        _plan("saes000", TF, "mod_garage/a", 0.0),
        _plan("saes001", LL, "mod_garage/b", 50.0),
        dataclasses.replace(
            _plan("saeb000", TF, "mod_garage/c", 100.0),
            exit_heading=90.0,
            trigger=(100.0, 4.0, 10.1),
        ),
        _plan("saeg000", TF, "mod_garage/d", 150.0),
        SimpleNamespace(garage_type=5, pick_id="pay_n_spray/z", name="saes002"),
    ]
    order = ["mod_garage/a", "mod_garage/b", "mod_garage/c", "mod_garage/d"]
    stock = SimpleNamespace(
        streamed=tuple((f"S{k}", 1) if k != 66 else ("CARMOD1", 1) for k in range(79))
    )
    # A loose copy an earlier build left goes.
    (tmp_path / modglue.LEGACY_SCRIPT_FILE).write_bytes(b"old")
    script, notes, report = modglue.mod_shop_parts(
        sa_install, garages, order, tmp_path, stock, load_door_table()
    )
    assert script is not None and report is not None
    assert not (tmp_path / modglue.LEGACY_SCRIPT_FILE).exists()
    assert len(script.carried.code) == modshops.STOCK_SHAPE.size + 14
    assert report["carried_size"] == len(script.carried.code)
    assert report["script"] == "data/script/main.scm" and report["script_number"] == 66
    assert [g.name for g in script.garages] == ["saes000", "saes001", "saeb000", "saeg000"]
    (fix,) = script.fixes
    assert (fix.x, fix.heading) == (100.0, 90.0)
    rows = report["sites"]
    assert [(r["kind"], r["site"], r["garage"]) for r in rows] == [
        ("TransFender", 1, "saes000"),
        ("Loco Low Co", 1, "saes001"),
        ("TransFender", 2, "saeb000"),
        ("TransFender", 3, "saeg000"),
    ]
    assert (
        rows[2]["heading_set_by_our_thread"] is True
        and rows[3]["heading_set_by_our_thread"] is False
    )
    assert rows[0]["made_as"] == "stock building" and rows[2]["made_as"].startswith("bay")
    assert rows[3]["made_as"] == "bay built on the forecourt"
    assert report["unused_sites"] == ["Wheel Arch Angels site 1"]
    assert report["tested_in_game"] is False
    assert any("not tested in game" in n for n in notes)
    modglue.write_report(tmp_path, report)
    assert json.loads((tmp_path / modglue.REPORT_FILE).read_text())["sites"] == rows
    # A map without mod garages: the copy and the report go.
    none, _, gone = modglue.mod_shop_parts(sa_install, [], [], tmp_path, stock, load_door_table())
    modglue.write_report(tmp_path, gone)
    assert none is None and not (tmp_path / modglue.LEGACY_SCRIPT_FILE).exists()
    assert not (tmp_path / modglue.REPORT_FILE).exists()
