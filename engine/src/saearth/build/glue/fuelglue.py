"""Fuel stations in the map build (docs/spikes/75-fuel-stations.md): every mapped
station, not only the picks, and the stock arrangement of pumps under a canopy.

Glue between the build and ``saearth.generate.fuel_stations``: the stations from the
library map's candidate layer and picks; the stations that are not picks as pick-like
records for the business, forecourt and fuel stages only (they never reach doors,
restarts or radar icons); the stock pump layouts read from the user's own install.
"""

from __future__ import annotations

from pathlib import Path

FUEL_SERVICE = "fuel_station"

_CACHE: dict = {}


def stations(map_entry):
    """(stations, extra picks, note). The extra picks are the stations that hold no
    pick, as ``Pick`` records (origin ``mapped``), in station order; cached per map."""
    from saearth.api.services import service_state
    from saearth.generate.fuel_stations import group_stations
    from saearth.generate.poi_selection import Pick

    if map_entry is None:
        return [], [], "fuel stations: no library map"
    key = getattr(map_entry, "map_id", id(map_entry))
    if key in _CACHE:
        return _CACHE[key]
    try:
        state = service_state(map_entry)
    except Exception as exc:  # no scan yet: picks only
        return [], [], f"fuel stations: no candidate layer ({exc})"
    picks = [
        p for sel in state.selection.services if sel.service.id == FUEL_SERVICE for p in sel.picks
    ]
    cands = list(state.candidates.get(FUEL_SERVICE, ()))
    by_id = {c.id: c for c in cands}
    found = group_stations(cands, [p.id for p in picks])
    extra = []
    for s in found:
        if s.pick is not None:
            continue
        c = by_id[s.id]
        extra.append(
            Pick(
                c.id,
                FUEL_SERVICE,
                "mapped",
                c.x,
                c.y,
                None,
                c.match,
                c.variant,
                c.score,
                c,
                None,
                note="a mapped fuel station that is not a pick",
            )
        )
    # Picks whose station holds no real candidate (a hand-added spot) still count.
    in_stations = {m for s in found for m in s.members}
    hand = [p.id for p in picks if p.id not in in_stations]
    note = (
        f"fuel stations: {len(found) + len(hand)} ({len(found) - len(extra) + len(hand)} picks, "
        f"{len(extra)} mapped stations that are not picks) from {len(cands)} candidates"
    )
    out = (found, extra, note)
    _CACHE[key] = out
    return out


def extra_picks(map_entry, wanted=None):
    """The stations that are not picks, as picks, when the fuel service is wanted."""
    if wanted is not None and FUEL_SERVICE not in wanted:
        return []
    return list(stations(map_entry)[1])


def with_stations(found, map_entry, wanted=None):
    """``found`` picks plus the fuel stations that are not picks (not already in it)."""
    have = {p.id for p in found}
    return list(found) + [p for p in extra_picks(map_entry, wanted) if p.id not in have]


def stock_layouts(install, cat, canopy_models, pump_models):
    """{canopy model (lower case): PumpLayout} from the stock placements of the user's
    install: every placement of the canopy models and of the pump models in the
    binary placement files of gta3.img and the text placement files."""
    from saearth.build.glue import services
    from saearth.catalog.placements import parse_binary_insts, parse_text_insts
    from saearth.catalog.query import model_dimensions
    from saearth.catalog.sources import ImgArchive
    from saearth.generate.fuel_stations import layouts_from_stock
    from saearth.writers.ipl import heading_from_quaternion

    names = sorted({m.lower() for m in canopy_models} | {m.lower() for m in pump_models})
    ids = services._stock_ids(install, names)
    by_id = {v: k for k, v in ids.items()}
    pumps_lc = {m.lower() for m in pump_models}
    canopies = {}
    pumps = []

    def take(insts):
        for i in insts:
            name = by_id.get(i.model_id)
            if name is None or i.interior not in (0, 13):
                continue
            row = (i.x, i.y, i.z, heading_from_quaternion(i.qx, i.qy, i.qz, i.qw))
            if name in pumps_lc:
                pumps.append((*row, name))
            else:
                canopies.setdefault(name, []).append(row)

    install = Path(install)
    for path in sorted((install / "data" / "maps").rglob("*")):
        if path.suffix.lower() == ".ipl":
            take(parse_text_insts(path.read_text(encoding="latin-1"))[0])
    with ImgArchive(install / "models" / "gta3.img") as img:
        for name in sorted(img.by_name):
            if name.endswith(".ipl"):
                data = img.read(img.by_name[name])
                if data[:4] == b"bnry":
                    take(parse_binary_insts(data))
    boxes = {}
    for name in canopies:
        rec = cat.get(name)
        if rec is not None and rec.get("col"):
            b = rec["col"]["bbox"]
            # Heights from the model's ground contact (as the build stands it).
            gz = float(model_dimensions(rec)["ground_z"])
            boxes[name] = (float(b[0]), float(b[3]), float(b[1]), float(b[4]), gz)
    floor = {}
    for name in pumps_lc:
        rec = cat.get(name)
        if rec is not None and rec.get("col"):
            floor[name] = float(model_dimensions(rec)["ground_z"])
    return layouts_from_stock(canopies, sorted(pumps), boxes, floor)


def clear_cache():
    _CACHE.clear()


def describe(layouts):
    return "stock pump layouts: " + (
        ", ".join(f"{k} {len(v.pumps)} pumps" for k, v in sorted(layouts.items())) or "none"
    )


__all__ = [
    "FUEL_SERVICE",
    "clear_cache",
    "describe",
    "extra_picks",
    "stations",
    "stock_layouts",
    "with_stations",
]


def layouts(plan, install, cat, extra_models=()):
    """The stock pump layouts of the canopy rule's models and ``extra_models`` (the
    preset's stand-in canopies), from the user's install (cached per plan)."""
    if plan is None or plan.table is None or install is None or cat is None:
        return {}
    cached = getattr(plan, "fuel_layouts", None)
    if cached is not None:
        return cached
    rule = plan.table.canopy_for(FUEL_SERVICE)
    if rule is None or not rule.stock_pumps:
        plan.fuel_layouts = {}
        return {}
    models = [rule.model, *rule.smaller, *extra_models]
    found = stock_layouts(install, cat, models, rule.stock_pumps)
    plan.fuel_layouts = found
    return found


# --------------------------------------------------------------------------------------
# The pole sign by the road (saearth.generate.fuel_signs)
# --------------------------------------------------------------------------------------


def plan_signs(plan, sites, forecourts, buildings, cat, on_carriage, keep):
    """``sites`` with a pole sign (``FuelSite.sign``) where one stands by the road edge
    of the station's forecourt, and the note. The first stock sign model of the canopy
    line's ``signs=`` found in the catalogue is used. A station without a forecourt or
    a free spot has no sign (named in the note)."""
    import dataclasses

    import numpy as np

    from saearth.generate.forecourts import CLEAR_M, _Footprints
    from saearth.generate.fuel_signs import sign_spot

    rule = plan.fuel_rule
    model = None
    for name in getattr(rule, "signs", ()) or ():
        rec = cat.get(name.lower())
        if rec is not None and rec.get("col"):
            model = (name, rec)
            break
    if model is None:
        return list(sites), "signs: no stock pole sign in the catalogue"
    name, rec = model
    b = rec["col"]["bbox"]
    size = (float(b[3]) - float(b[0]), float(b[4]) - float(b[1]))
    prints = _Footprints(list(buildings))
    courts = {f.pick_id: f for f in forecourts}
    placed = []
    out = []
    missing = []
    for s in sites:
        f = courts.get(s.pick_id)
        if f is None:
            missing.append((s.pick_id, "no forecourt"))
            out.append(s)
            continue

        def blocked(x, y, f=f):
            pts = np.column_stack([np.atleast_1d(x), np.atleast_1d(y)])
            hit = prints.blocked(pts, CLEAR_M, None)
            hit = hit or any(bool(g.contains(pts[:, 0], pts[:, 1], 1.0).any()) for g in forecourts)
            if keep is not None:
                hit = hit or bool(np.asarray(keep(pts[:, 0], pts[:, 1])).any())
            for q in placed:
                if bool((np.hypot(pts[:, 0] - q[0], pts[:, 1] - q[1]) < 6.0).any()):
                    hit = True
            return np.array([hit])

        spot = sign_spot(
            f.origin, f.out, f.road_s, f.width_m / 2.0, f.drive_m / 2.0, size, on_carriage, blocked
        )
        if spot is None:
            missing.append((s.pick_id, "no free spot by the road"))
            out.append(s)
            continue
        placed.append(spot)
        out.append(dataclasses.replace(s, sign=(name, *spot)))
    note = f"signs: {len(placed)} {name}; without a sign {missing}"
    return out, note


def sign_textures(install, cat, model, name, price_rows, fonts, faces):
    """The stock sign's textures with the station's name over the brand areas and the
    price rows drawn again (``Texture`` list), from the user's own install. ``faces``:
    role (``name``, ``board``, ``prices``) -> the stock texture's name (lower case),
    from the ``fuelsign`` line."""
    import numpy as np

    from saearth.catalog.sources import ImgArchive
    from saearth.catalog.txdread import decode_rgba, read_txd
    from saearth.generate.signboards import BoardStyle, draw_board, fit_name
    from saearth.writers.txd import Texture

    rec = cat.get(model.lower())
    with ImgArchive(Path(install) / "models" / "gta3.img") as img:
        stock = read_txd(img.read(img.by_name[rec["txd"].lower() + ".txd"]))
    out = []

    def board(text, w, h, bg, fg):
        fit = fit_name(text, fonts, w / h)
        if fit is None:
            return None
        return draw_board(fit, BoardStyle("fuel", bg, fg), fonts, w, h)

    for t in stock:
        px = decode_rgba(t).copy()
        h, w = px.shape[:2]
        key = t.name.lower()
        if key == faces.get("name"):
            # The brand board: the top of the texture (the face shows rows 0 to 73 %).
            top = int(h * 0.47)
            b = board(name, w, top, (240, 240, 236), (170, 30, 36))
            if b is not None:
                px[:top] = b
        elif key == faces.get("board"):
            # The big board on top: its face shows the left 70 % of the upper half.
            bw, bh = int(w * 0.72), int(h * 0.53)
            b = board(name, bw, bh, tuple(int(v) for v in px[bh + 4, 4, :3]), (245, 245, 240))
            if b is not None:
                px[:bh, :bw] = b
        elif key == faces.get("prices"):
            # The price rows under the stock header, drawn again.
            y0 = int(h * 0.32)
            bg = tuple(int(v) for v in px[int(h * 0.6), 2, :3])
            px[y0:, :, :3] = bg
            rows = len(price_rows)
            row_h = (h - y0) // max(rows, 1)
            for k, (grade, price, tenth) in enumerate(price_rows):
                ry = y0 + k * row_h
                pad = max(row_h // 8, 2)
                lw = int(w * 0.46)
                lab = board(grade, lw, row_h - 2 * pad, bg, (245, 245, 240))
                if lab is not None:
                    px[ry + pad : ry + row_h - pad, 2 : 2 + lw] = lab
                dw = int(w * 0.36)
                dig = board(
                    price.replace(".", ""), dw, row_h - 2 * pad, (12, 12, 12), (250, 220, 40)
                )
                if dig is not None:
                    px[ry + pad : ry + row_h - pad, lw + 6 : lw + 6 + dw] = dig
                tw = w - (lw + 6 + dw) - 6
                ten = board(tenth, tw, (row_h - 2 * pad) // 2, (12, 12, 12), (250, 220, 40))
                if ten is not None and tw > 4:
                    px[
                        ry + pad : ry + pad + (row_h - 2 * pad) // 2, lw + 8 + dw : lw + 8 + dw + tw
                    ] = ten
        else:
            out.append(t)
            continue
        out.append(Texture(t.name, w, h, np.ascontiguousarray(px).tobytes()))
    return out


def write_signs(plan, cat, install, models, col, first_id, ground, datum, map_key, named=True):
    """IDE lines, loose files, collision and placements of the pole signs
    (``FuelSite.sign``). ``named``: each sign is a copy of the stock model with its own
    texture dictionary: the station's name and invented prices (one model id each,
    while ids last up to ``ids.MAX_ID``); otherwise the stock sign as it is, one model
    id in all. ``ground(x, y)``: the floor there (datum included). Returns (ide lines,
    placements, note)."""
    from rwfury import Col

    from saearth.build.ids import MAX_ID
    from saearth.catalog.query import model_dimensions
    from saearth.catalog.sources import ImgArchive
    from saearth.generate.fuel_signs import load_sign_rule, prices, station_name
    from saearth.text.fonts import load_font_set
    from saearth.writers.ipl import IplInst, quaternion_from_heading
    from saearth.writers.txd import write_txd

    signs = [s for s in plan.fuel if getattr(s, "sign", None)]
    if not signs:
        return [], [], "signs: none"
    rule = load_sign_rule()
    fonts = load_font_set() if named else None
    ide, insts = [], []
    next_id = first_id
    stock_id = None
    named_count = 0
    fell_back = 0
    names = getattr(plan, "names", {}) or {}
    with ImgArchive(Path(install) / "models" / "gta3.img") as img:
        model = signs[0].sign[0]
        rec = cat.get(model.lower())
        dff = img.read(img.by_name[rec["dff"]["entry"].lower()])
        col_bytes = img.read(img.by_name[rec["col"]["entry"].lower()])
    gz = float(model_dimensions(rec)["ground_z"])
    dist = max(float(rec["draw_distance"]), 299.0)
    flags = int(rec.get("flags") or 0)

    def add_model(mname, txd):
        nonlocal next_id
        archive = Col.from_bytes(col_bytes)
        entry = next(m for m in archive.models if m.name.lower() == model.lower())
        entry.model_id = 0
        entry.name = mname
        col.models.append(entry)
        (models / f"{mname}.dff").write_bytes(dff)
        ide.append(f"{next_id}, {mname}, {txd}, {dist:g}, {flags}")
        next_id += 1
        return next_id - 1

    for k, s in enumerate(signs):
        _m, x, y, h = s.sign
        z = ground(x, y) - datum - gz
        if named and next_id <= MAX_ID:
            name = station_name(names.get(s.pick_id), rule)
            rows = prices(rule, map_key, s.pick_id)
            mname = f"sae_fsign{k}"
            texs = sign_textures(install, cat, model, name, rows, fonts, rule.faces)
            write_txd(texs, models / f"{mname}.txd")
            mid = add_model(mname, mname)
            named_count += 1
        else:
            fell_back += int(named)
            if stock_id is None:
                stock_id = add_model(rec["name"], rec["txd"])
            mid = stock_id
            mname = rec["name"]
        insts.append(IplInst(mid, mname, 0, x, y, z, *quaternion_from_heading(h)))
    note = (
        f"signs written: {len(insts)} ({named_count} with the station's name and invented "
        f"prices, {len(insts) - named_count} stock), {len(ide)} model ids"
        + (f"; {fell_back} stock for want of model ids" if fell_back else "")
    )
    return ide, insts, note
