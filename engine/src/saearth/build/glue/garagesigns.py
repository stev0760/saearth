"""Glue for the drive-in garages' signs (``saearth.generate.garage_signs``).

Which stock sign each garage takes (its garage line's ``sign=``, by the pick's service
and kind), the business name boards of the bays (drawn as the name boards are), the
stock sign on each stock set that does not draw it itself, and the build-log lines that
say what each garage shows, where, and what was left out and why.
"""

from __future__ import annotations

import dataclasses
import hashlib
from collections.abc import Iterable, Sequence
from pathlib import Path
from typing import Any

NAME_KIND = "shop"
"""The sign kind whose styles a garage's name board takes (the preset's ``sign kind``
lines); every style when the preset has no such kind."""


def pick_of(fid: str) -> str:
    """The pick ID of a bay's footprint id (``bay:<pick ID>``, ``built-bay:<pick ID>``)."""
    return fid.partition(":")[2]


def _looks(looks: Any = None) -> Any:
    from saearth.catalog.looks import load_look_table

    return looks if looks is not None else load_look_table()


def _table(table: Any = None) -> Any:
    from saearth.generate.shop_doors import load_door_table

    return table if table is not None else load_door_table()


def bay_signs(
    fids: Iterable[str], picks: Sequence[Any], table: Any = None, looks: Any = None
) -> dict[str, Any]:
    """{footprint id: SignLook} of the bays whose garage line (by the pick's service and
    kind) names a stock sign."""
    from saearth.generate.garage_signs import sign_look

    table, looks = _table(table), _looks(looks)
    by_id = {p.id: p for p in picks}
    out = {}
    for fid in sorted(fids):
        pid = pick_of(fid)
        p = by_id.get(pid)
        service = p.service if p is not None else pid.split("/", 1)[0]
        rule = table.garage_for(service, p.variant if p is not None else None)
        look = sign_look(rule, looks) if rule is not None else None
        if look is not None:
            out[fid] = look
    return out


def _hash(*parts: str) -> int:
    return int.from_bytes(hashlib.sha256("\x1f".join(parts).encode()).digest()[:8], "big")


def bay_names(
    fids: Iterable[str],
    picks: Sequence[Any],
    preset_name: str | None,
    edits: Sequence[Any] = (),
    fonts: Any = None,
    rules: Any = None,
) -> tuple[dict[str, Any], list[str]]:
    """({footprint id: NamePicture}, notes): each bay's business name board, drawn as
    the name boards are: the pick's place name cleaned by ``signtext.sign_name`` (map
    text is data, never instructions), fitted and drawn by ``signboards`` in a style of
    the preset's sign rules. A name removed or retyped by hand on the business's boards
    (``name_signs`` edits, by place id) is removed or retyped here too."""
    from saearth.generate.garage_signs import NamePicture
    from saearth.generate.sign_edits import sign_edits
    from saearth.generate.signboards import SLOT_H, SLOT_W, draw_board, fit_name
    from saearth.generate.signtext import font_can_draw, sign_name

    if fonts is None:
        from saearth.text import load_font_set

        fonts = load_font_set()
    rules = _rules(preset_name, rules)
    se = sign_edits(edits) if edits else None
    removed = se.removed if se is not None else frozenset()
    typed = se.props if se is not None else {}
    can_draw = font_can_draw(fonts)
    styles = rules.kinds.get(NAME_KIND) or tuple(sorted(rules.styles))
    by_id = {p.id: p for p in picks}
    out: dict[str, Any] = {}
    notes: list[str] = []
    for fid in sorted(fids):
        p = by_id.get(pick_of(fid))
        c = getattr(p, "candidate", None)
        if c is None or not c.name:
            notes.append(f"{fid}: no name board: the pick has no business name")
            continue
        places = [c.feature, *c.sources]
        if any(pl in removed for pl in places):
            notes.append(f"{fid}: no name board: the business's board was removed by hand")
            continue
        text = next((typed[pl]["text"] for pl in places if typed.get(pl, {}).get("text")), None)
        shown, _ = sign_name(str(text) if text else c.name, {}, can_draw)
        if shown is None:
            notes.append(f"{fid}: no name board: no font draws the name")
            continue
        fit = fit_name(shown, fonts, SLOT_W / SLOT_H)
        if fit is None:
            notes.append(f"{fid}: no name board: no font has the characters")
            continue
        style = rules.styles[styles[_hash(c.feature, "style") % len(styles)]]
        out[fid] = NamePicture(c.feature, fit.shown, draw_board(fit, style, fonts, SLOT_W, SLOT_H))
    return out, notes


def _rules(preset_name: str | None, rules: Any = None) -> Any:
    if rules is not None:
        return rules
    from saearth.build.glue.bizfronts import _preset_text
    from saearth.generate.signs import parse_sign_rules

    return parse_sign_rules(_preset_text(preset_name))


def set_names(
    spray_placed: Sequence[Any],
    picks: Sequence[Any],
    preset_name: str | None,
    edits: Sequence[Any] = (),
    *,
    install: Any = None,
    library: Any = None,
    datum: float = 0.0,
    fonts: Any = None,
    rules: Any = None,
    meshes: Any = None,
) -> tuple[list[Any], list[str]]:
    """(name boards, notes) of the placed stock sets that stand for no mapped building
    (their business is a point on an empty lot): the sign stage hangs a set's board on
    its walls by its building, so these would have none. Each gets its business's board
    here by the same rule, on the set's own walls measured from its models in the
    user's archive (``bizfronts.drawn_models``; ``meshes``: model name -> (positions,
    triangles) instead, for tests)."""
    from saearth.build.glue import bizfronts
    from saearth.generate.garage_signs import wall_name_board

    lone = [g for g in spray_placed if not g.building]
    if not lone:
        return [], []
    keys = {f"set:{g.pick_id}": g for g in lone}
    rules = _rules(preset_name, rules)
    pictures, notes = bay_names(keys, picks, preset_name, edits, fonts, rules)
    cat = None
    if meshes is None and library is not None:
        from saearth.catalog.index import Catalog

        cat = Catalog.load(Path(library) / "catalog")
    out = []
    for key, g in sorted(keys.items()):
        if key not in pictures:
            continue
        stand = dataclasses.replace(g, building=key, floor_z=g.floor_z - datum)
        drawn, _ = bizfronts.drawn_models(
            install, None, cat, None, [stand], None, None, None, None, meshes=meshes
        )
        m = drawn.get(key)
        if m is None or not m.faces:
            notes.append(f"{key}: name board left out: the stock set's walls could not be read")
            continue
        board, why = wall_name_board(
            key, m.faces, m.ring, m.floor_z, m.door_xy, pictures[key], rules.board_w
        )
        if board is not None:
            out.append(board)
        if why is not None:
            notes.append(why)
    return out, notes


def set_signs(
    spray_placed: Sequence[Any], datum: float = 0.0, looks: Any = None
) -> tuple[list[Any], list[str]]:
    """(stock signs, notes) of the placed stock sets: each set whose garage line names a
    stock sign its own models do not draw gets that sign on its roof's front edge over
    its door. A set that draws it, or whose line names none, takes none (noted)."""
    from saearth.generate.garage_signs import brand_sign, set_front, set_shows, sign_look

    looks = _looks(looks)
    out, notes = [], []
    for g in spray_placed:
        rule = getattr(g, "rule", None)
        look = sign_look(rule, looks) if rule is not None else None
        kind = (rule.label or rule.variant or rule.service) if rule is not None else g.service
        if look is None:
            notes.append(f"set:{g.pick_id} ({kind}): no stock sign for this kind")
            continue
        if g.stock is not None and set_shows(g.stock.textures, look):
            notes.append(f"set:{g.pick_id} ({kind}): the stock set draws {look.look} itself")
            continue
        front = set_front(g, datum)
        if front is None:
            notes.append(f"set:{g.pick_id} ({kind}): stock sign left out: the set's top is unknown")
            continue
        sign, why = brand_sign(front, look)
        if sign is not None:
            out.append(sign)
        if why is not None:
            notes.append(why)
    return out, notes


def summary(
    shells: Sequence[Any],
    signs: Sequence[Any],
    picks: Sequence[Any],
    notes: Sequence[str] = (),
    table: Any = None,
) -> str:
    """Build-log lines: what each garage service's garage shows and where (its stock
    sign, its name board), and every sign or board left out with why."""
    by_id = {p.id: p for p in picks}
    table = _table(table)
    rows = []
    every = [(sh.footprint, b) for sh in shells for b in sh.signs] + [(b.key, b) for b in signs]
    for key, b in every:
        p = by_id.get(pick_of(key))
        rule = table.garage_for(p.service, p.variant) if p is not None else None
        kind = (rule.label or rule.variant or rule.service) if rule is not None else "?"
        made = "stock set" if key.startswith("set:") else "bay"
        what = f"stock sign {b.shown}" if b.what == "brand" else f"name board {b.shown!r}"
        x, y, z = b.centre
        rows.append(
            f"{pick_of(key)} ({kind}, {made}): {what} {b.width:g} x {b.height:g} m "
            f"at {x:.1f} {y:.1f} {z:.1f}"
        )
    left = [n for sh in shells for n in sh.notes] + list(notes)
    return (
        f"garage signs: {len(rows)} ("
        + ("; ".join(rows) or "none")
        + "); left out or none: "
        + ("; ".join(left) or "nothing")
    )
