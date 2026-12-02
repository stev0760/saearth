"""Road signs in the map build (docs/spikes/35-road-signs-and-names.md): the extra tags
of the cached road data, the sign plan on the map's layers, and the writers (sign
models, one texture dictionary, collision, IDE and placement files).

The generator (``saearth.generate.roadsigns``) writes no file. Models written here:

- ``saers_<face>``: a post and a plate of one face (shared, placed at every sign of
  that face); its picture is a stock texture read from the user's install (names in
  ``data/textures/stock-looks.txt``) or a plain board drawn at build time.
- ``saers_npost``: the street-name post; ``saersn<k>``: a blade with one street name
  (both sides), placed on posts or flat on a wall.
- ``saersx<k>``: a direction or exit board on two posts, one model per board and placed
  once, carrying its text as a road-sign effect in world coordinates (the stock
  mechanism) or, where the stock font cannot show the text, a baked picture.
- stock warning objects (``ws_roadwarning_*``) by their stock ids (no IDE line).

All in ``saerdsign.txd`` (one dictionary: one slot of the game's TXD pool),
``roadsigns.ide`` / ``roadsigns.col`` / ``roadsignsNN.ipl``. Ids come from the same
free pool as the tiles' models, after them.
"""

from __future__ import annotations

import json
import math
import time
from pathlib import Path
from typing import Any, NamedTuple

import numpy as np

from saearth.generate import roadsigns as grs
from saearth.generate.roadsign_rules import Face, RoadSignRules, load_roadsign_rules
from saearth.generate.signtext import sign_rotation
from saearth.model import coords

TXD = "saerdsign"
PER_IPL = 1000
DRAW = {"sign": 120.0, "name": 90.0, "text": 299.0}
POLE_LOOK = "rsign_pole"
"""The stock sign-pole metal (``data/textures/stock-looks.txt``): posts and plate backs."""
POLE_TEX = "saersf_pole"
POLE_REPEAT_M = 1.0
POLE_DAY = (75, 75, 75, 255)
"""Day colour of posts and plate backs: the stock sign poles' pole metal (``Alumox64b`` on
``noparkingsign1`` 75, ``banding9_64HV`` 66, ``phonesign`` 80; measured read-only)."""
FACE_DAY = (104, 104, 104, 255)
"""Day colour of sign faces and blades: the stock sign faces (``NoParking2_128`` 98,
``roadsign01_128`` 102, ``bus_stop64`` 108), not full white."""
LAMP_POST_SURFACE = 53
"""Surface ``LAMP_POST`` (surfinfo.dat order): the stock sign poles' collision surface."""
SIGN_IDE_FLAGS = 0x80
"""IDE flags of a knock-over post: those of the stock ``noparkingsign1`` (128)."""
KNOCK_ORDER = ("control", "name", "speed", "oneway", "dead_end", "crossing", "rail")
"""Kinds of free-standing posts that knock over, in the order they take the Dummys room."""
DUMMY_POOL_STOCK = 2500
"""The game's own Dummys pool (gta-reversed ``CPools::Initialise``)."""
DUMMY_POOL = 8000
"""The Dummys pool as the runtime plugin raises it (``kDummyPool`` in plugin/src/main.cpp).
A map whose dummies pass the stock pool records this in ``saearth-map.ini`` [limits] and
needs the plugin."""
DUMMY_MAP_SHARE = 5000
"""The part of the pool the map's own placements may fill. The rest is left free for
the stock interiors: their props are dummies too, and a whole file of interiors streams
in when the player walks through one door. A map that started with 4,785 of 5,000
slots used crashed the game in ``CFileLoader::LoadObjectInstance`` on entering a barber
(owner, 2026-11-29: no slot for the interior's props). The stock pool of 2,500 holds
everything the stock game ever has loaded at once, so 3,000 free slots are enough."""
DUMMY_OUTSIDE_MAP = 53
"""Dummys the slim base's kept stock files and the game use besides the map's IPLs:
1,912 logged at game init on build c36f, 1,859 of them the map's (docs/spikes/41)."""
DUMMY_MARGIN = 100
FACE_PX = 128
NAME_W, NAME_H = 256, 64
TEXT_W, TEXT_H = 256, 128
WALL_PLATE_LIFT = 0.0


# --------------------------------------------------------------------------------------
# Inputs: the extra tags of the cached road data
# --------------------------------------------------------------------------------------

NODE_KEYS = ("highway", "crossing", "stop", "direction", "noexit", "ref", "exit_to", "railway")
WAY_KEYS = ("destination", "destination:ref", "junction:ref", "exit_to", "ref", "maxspeed")


def extra_tags(cache: Path, frame, extent):  # type: ignore[no-untyped-def]
    """(node tags by OSM node id, node positions, way tags by OSM way id) read from the
    cached Overpass road response: the sign keys the road graph does not keep. Tag
    values are data (rule 10)."""
    from saearth.build import cached

    fetch = cached.road_data(cache, frame, extent)
    doc = json.loads(Path(fetch.path).read_bytes().decode("utf-8"))
    nodes: dict[str, dict[str, str]] = {}
    xy: dict[str, tuple[float, float]] = {}
    ways: dict[str, dict[str, str]] = {}
    for el in doc.get("elements", ()):
        if not isinstance(el, dict):
            continue
        tags = el.get("tags") or {}
        if not isinstance(tags, dict):
            continue
        if el.get("type") == "node":
            keep = {k: str(v) for k, v in tags.items() if k in NODE_KEYS and isinstance(v, str)}
            if keep:
                nid = f"osm:node/{el['id']}"
                nodes[nid] = keep
                if isinstance(el.get("lat"), int | float) and isinstance(
                    el.get("lon"), int | float
                ):
                    xy[nid] = frame.to_local(float(el["lat"]), float(el["lon"]))
        elif el.get("type") == "way":
            keep = {
                k: str(v)
                for k, v in tags.items()
                if (k in WAY_KEYS or k == "int_name" or k.startswith("name:"))
                and isinstance(v, str)
            }
            if keep:
                ways[f"osm:way/{el['id']}"] = keep
    return nodes, xy, ways


def stock_warning_models(
    rules: RoadSignRules, install: Path, catalog
) -> dict[str, tuple[int, Any]]:  # type: ignore[no-untyped-def]
    """Stock warning models named in the rules that pass the install check (a kept IDE
    file, collision): lower name -> (stock id, catalogue record)."""
    from saearth.build.glue import stock

    kept = stock.kept_model_names(install)
    out = {}
    for key in ("side", "tee", "cross"):
        name = rules.get("warn", key, "")
        rec = catalog.get(name) if name else None
        if rec is None or name.lower() not in kept or not rec.get("col"):
            continue
        out[name.lower()] = (int(rec["id"]), rec)
    return out


# --------------------------------------------------------------------------------------
# The plan
# --------------------------------------------------------------------------------------


def plan(  # type: ignore[no-untyped-def]
    opts,
    frame,
    extent,
    library,
    install,
    road_graph,
    kit_space,
    *,
    prop_features=None,
    prop_plan=None,
    rail_build=None,
    buildings=(),
):
    """(plan, rules, note, warn models). Needs the lived-in kit's keep-out space."""
    from saearth.catalog.build import ensure_index
    from saearth.catalog.index import Catalog
    from saearth.generate.signtext import font_can_draw
    from saearth.text import load_font_set

    t0 = time.perf_counter()
    rules = load_roadsign_rules(opts.building_preset)
    sections = dict(rules.sections)
    kinds = dict(sections.get("kinds", {}))
    if not opts.road_signs:
        kinds.update(
            {
                k: "no"
                for k in ("control", "oneway", "dead_end", "rail", "crossing", "speed", "warn")
            }
        )
    kinds["names"] = "yes" if opts.street_names else "no"
    kinds["text"] = "yes" if opts.sign_text else "no"
    sections["kinds"] = kinds
    # The driving side is the map's one setting (BuildOptions.driving_side), never a
    # preset's.
    sections["traffic"] = {**sections.get("traffic", {}), "side": opts.driving_side}
    rules = RoadSignRules(rules.faces, sections, rules.abbreviations)
    note_extra = ""
    try:
        node_tags, node_xy, way_tags = extra_tags(Path(library) / "cache", frame, extent)
    except Exception as exc:  # no cached road response: graph-only rules
        node_tags, node_xy, way_tags = {}, {}, {}
        note_extra = f"; no extra road tags ({exc})"
    stops = []
    if prop_features is not None:
        for p in prop_features.points:
            if p.kind in ("stop", "give_way"):
                stops.append(grs.PointIn(p.id, p.x, p.y, dict(p.tags)))
    crossings = [
        grs.PointIn(nid, *node_xy[nid], t)
        for nid, t in sorted(node_tags.items())
        if t.get("highway") == "crossing" and nid in node_xy
    ]
    lit = frozenset(getattr(prop_plan, "signal_junctions", ()) or ())
    rail = []
    if rail_build is not None:
        for c in rail_build.plan.crossings:
            if c.road_mode == "pedestrian":
                continue
            rail.append(
                grs.RailCrossingIn(
                    c.id, c.road_edge, c.x, c.y, c.s_road, bool(c.on_route and c.barriers)
                )
            )
    catalog_dir = Path(library) / "catalog"
    ensure_index(Path(install), catalog_dir)
    warn_models = stock_warning_models(rules, Path(install), Catalog.load(catalog_dir))
    band = rules.num("place", "band", 0.55)
    space = grs.SignSpace(kit_space, band, rules.num("place", "clear", 0.25))
    inputs = grs.SignInputs(
        road_graph,
        space,
        stops=stops,
        crossings=crossings,
        node_tags=node_tags,
        way_tags=way_tags,
        lit=lit,
        rail=rail,
        buildings=tuple(buildings),
        stock_warnings=frozenset(warn_models),
        can_draw=font_can_draw(load_font_set()),
    )
    sp = grs.plan_road_signs(inputs, rules, extent)
    sp.notes.append(f"lit junctions (traffic lights, spike 08) {len(lit)}")
    effects = sum(1 for p in sp.posts if p.kind == "text" and p.stock_text)
    n_dest = sum(1 for t in way_tags.values() if "destination" in t or "destination:ref" in t)
    note = (
        f"road signs: {len(sp.posts)} posts {sp.counts()}; "
        f"candidates {dict(sorted(sp.candidates.items()))}; "
        f"not placed {sp.rejected}; text signs {sum(1 for p in sp.posts if p.kind == 'text')} "
        f"({effects} as stock road-sign text, refused for the stock font {sp.text_refused}); "
        f"data: {len(stops)} mapped stop/give-way nodes, {len(crossings)} crossing nodes, "
        f"{len(rail)} level crossings, {n_dest} ways with destinations; "
        f"stock warnings {sorted(warn_models)}; "
        f"driving side {rules.get('traffic', 'side', 'right')}; "
        f"names in a script no font draws {sp.stand_ins}"
        + note_extra
        + f"; {time.perf_counter() - t0:.1f} s"
    )
    return sp, rules, note, warn_models


def for_stands(prop_plan, sign_plan):  # type: ignore[no-untyped-def]
    """The prop plan with the sign posts added, for the forest stands' clearance test."""
    import dataclasses

    from saearth.generate.props import Placement

    if prop_plan is None or sign_plan is None or not sign_plan.posts:
        return prop_plan
    extra = tuple(
        Placement(
            p.id,
            "sign",
            0,
            p.x,
            p.y,
            0.0,
            p.heading,
            "road_signs",
            "sign",
            0,
            1.0,
            "rule",
            coords.tile_index(p.x, p.y),
            0.2,
            0.0,
            False,
        )
        for p in sign_plan.posts
        if not p.wall
    )
    return dataclasses.replace(prop_plan, placements=prop_plan.placements + extra)


# --------------------------------------------------------------------------------------
# Pictures
# --------------------------------------------------------------------------------------


def _outline(shape: str) -> list[np.ndarray]:
    """Counter-clockwise rings (x right, z up) in the unit square centred on 0."""
    if shape == "rect":
        return [np.array([[-0.5, -0.5], [0.5, -0.5], [0.5, 0.5], [-0.5, 0.5]])]
    if shape == "diamond":
        return [np.array([[0.0, -0.5], [0.5, 0.0], [0.0, 0.5], [-0.5, 0.0]])]
    if shape == "triangle":
        return [np.array([[-0.5, -0.43], [0.5, -0.43], [0.0, 0.5]])]
    if shape == "triangle_down":
        return [np.array([[0.0, -0.5], [0.5, 0.43], [-0.5, 0.43]])]
    if shape in ("octagon", "disc"):
        n = 8 if shape == "octagon" else 24
        r = 0.5 / math.cos(math.pi / n) if shape == "octagon" else 0.5
        a = np.arange(n) * 2 * math.pi / n + (math.pi / n if shape == "octagon" else 0.0)
        return [np.column_stack([np.cos(a) * r, np.sin(a) * r])]
    if shape == "crossbuck":
        w = 0.11
        bars = []
        for sgn in (1.0, -1.0):
            d = np.array([0.5, 0.5 * sgn]) / math.hypot(0.5, 0.5)
            nrm = np.array([-d[1], d[0]])
            a, b = -d * 0.68, d * 0.68
            ring = np.array([a - nrm * w, b - nrm * w, b + nrm * w, a + nrm * w])
            if _area(ring) < 0:
                ring = ring[::-1]
            bars.append(ring)
        return bars
    raise ValueError(shape)


def _area(ring: np.ndarray) -> float:
    x, y = ring[:, 0], ring[:, 1]
    return 0.5 * float(np.dot(x, np.roll(y, -1)) - np.dot(np.roll(x, -1), y))


def face_px(face: Face) -> tuple[int, int]:
    """Texture size of a face: power-of-two sides near the face's own proportions."""
    aspect = face.width / face.height
    if aspect >= 2.5:
        return 256, 64
    if aspect >= 1.5:
        return 256, 128
    return FACE_PX, FACE_PX


def _grid(w: int, h: int) -> tuple[np.ndarray, np.ndarray]:
    """Picture coordinates of pixel centres: x to the picture's right, z up, both in
    -0.5 .. 0.5 of the face."""
    xs = (np.arange(w) + 0.5) / w - 0.5
    zs = 0.5 - (np.arange(h) + 0.5) / h
    return np.meshgrid(xs, zs)


def _inside(rings: list[np.ndarray], w: int, h: int, scale: float = 1.0) -> np.ndarray:
    from saearth.generate._propfeatures import points_inside

    xx, zz = _grid(w, h)
    out = np.zeros(xx.size, dtype=bool)
    for r in rings:
        out |= points_inside([r * scale], xx.ravel(), zz.ravel())
    return out.reshape(h, w)


BORDER_M = 0.02
"""Width of the thin border of a rectangular or diamond plate (m): the 0.5 to 0.75 inch
border of a US regulatory or warning plate. Triangles and discs keep their wide band
(a yield sign's red band, a speed ring) at ``BAND_SCALE`` of the outline."""
BAND_SCALE = 0.86
TEXT_SS = 2
"""Supersampling of face text before it is resampled to the texture."""
WORD_INK = 0.105
"""Ink height of a word line on a stacked plate (SPEED, LIMIT), share of the plate
height: about 3 of 30 inches."""
NUMBER_INK = 0.4
"""Ink height of a number on a stacked plate (the speed): the large figure of a
speed-limit plate."""


def _border_scale(face: Face) -> Any:
    """Scale of the outline inside the border: per axis for a rectangle or a diamond
    (a thin metric border), one factor for other shapes."""
    if face.shape == "rect":
        return np.array([1.0 - 2 * BORDER_M / face.width, 1.0 - 2 * BORDER_M / face.height])
    if face.shape == "diamond":
        k = 2 * math.sqrt(2.0) * BORDER_M
        return np.array([1.0 - k / face.width, 1.0 - k / face.height])
    return BAND_SCALE


def _ink_box(line, fonts) -> tuple[float, float, float, float] | None:  # type: ignore[no-untyped-def]
    """The inked box of a shaped line per pixel of font size: (left, top, right,
    bottom) from the pen start and the baseline (y down)."""
    from saearth.text.raster import render_line

    size = 100.0
    pad = 20
    wm = math.ceil(line.width * size) + 2 * pad
    hm = math.ceil((line.ascender - line.descender) * size) + 2 * pad
    base = pad + line.ascender * size
    cov = render_line(line, fonts, size, wm, hm, float(pad), base)
    rows = np.flatnonzero(cov.max(axis=1) > 0.25)
    cols = np.flatnonzero(cov.max(axis=0) > 0.25)
    if rows.size == 0 or cols.size == 0:
        return None
    return (
        (cols[0] - pad) / size,
        (rows[0] - base) / size,
        (cols[-1] + 1 - pad) / size,
        (rows[-1] + 1 - base) / size,
    )


def text_cover(face: Face, items, fonts, w: int, h: int) -> np.ndarray:  # type: ignore[no-untyped-def]
    """Coverage (h x w, 0..1) of text lines on a face. ``items``: (text, centre x,
    centre z, most width, ink height); positions in face units (-0.5 .. 0.5, x to the
    picture's right, z up), the width a share of the face width, the ink height (of
    the drawn glyphs: capitals and digits) a share of the face height. Text is drawn at
    the face's metric shape and resampled to the texture, so letters keep their
    proportions on a face whose texture is not to scale."""
    from saearth.text.raster import render_line
    from saearth.text.shape import shape_line

    hc = TEXT_SS * h
    wc = max(round(hc * face.width / face.height), 8)
    cover = np.zeros((hc, wc), dtype=np.float32)
    for text, cx, cz, max_w, ink_h in items:
        line = shape_line(text, fonts)
        if not line.glyphs:
            continue
        box = _ink_box(line, fonts)
        if box is None:
            continue
        left, top, right, bottom = box
        size = ink_h * hc / (bottom - top)
        if (right - left) * size > max_w * wc:
            size = max_w * wc / (right - left)
        x0 = (0.5 + cx) * wc - (left + right) / 2 * size
        baseline = (0.5 - cz) * hc - (top + bottom) / 2 * size
        cover = np.maximum(cover, render_line(line, fonts, size, wc, hc, x0, baseline))
    rows = cover.reshape(h, TEXT_SS, wc).mean(axis=1)
    xs = (np.arange(w) + 0.5) * wc / w - 0.5
    i0 = np.clip(np.floor(xs).astype(np.int64), 0, wc - 1)
    i1 = np.clip(i0 + 1, 0, wc - 1)
    f = np.clip(xs - i0, 0.0, 1.0).astype(np.float32)
    out: np.ndarray = rows[:, i0] * (1.0 - f) + rows[:, i1] * f
    return out


def label_items(face: Face) -> list[tuple[str, float, float, float, float, bool]]:
    """Where a face's words go: (text, centre x, centre z, most width, ink height, on
    the symbol). On the symbol: drawn in the board's colour over the symbol (words
    inside a one-way arrow or a no-entry bar), else in the text colour. ``|`` in the
    label starts a new line."""
    rows = [t for t in face.label.split("|") if t]
    if not rows:
        return []
    if face.symbol == "arrow":
        # In the arrow's shaft (|z| < 0.22), clear of the head.
        right = not face.name.endswith("_l")
        return [(" ".join(rows), -0.1 if right else 0.1, 0.0, 0.6, 0.27, True)]
    if face.symbol == "bar":
        if len(rows) == 1:
            return [(rows[0], 0.0, 0.0, 0.7, 0.11, True)]
        # Words above and below the bar (the US no-entry plate).
        return [
            (rows[0], 0.0, 0.25, 0.62, 0.11, False),
            (" ".join(rows[1:]), 0.0, -0.25, 0.62, 0.11, False),
        ]
    if face.shape == "triangle_down":
        return [(" ".join(rows), 0.0, 0.2, 0.46, 0.12, False)]
    if face.shape in ("diamond", "disc", "octagon", "triangle"):
        if len(rows) == 1 and rows[0].isdigit():
            return [(rows[0], 0.0, 0.0, 0.56, 0.36, False)]
        ink = 0.13 if len(rows) <= 2 else 0.1
        step = ink * 1.6
        z0 = step * (len(rows) - 1) / 2
        width = 0.56 if face.shape == "diamond" else 0.62
        return [(t, 0.0, z0 - i * step, width, ink, False) for i, t in enumerate(rows)]
    # A rectangle: lines stacked down the plate, a number large; the rest of the height
    # shared evenly above, between and below the lines.
    inks = [NUMBER_INK if t.isdigit() else WORD_INK for t in rows]
    if len(rows) == 1 and not rows[0].isdigit():
        inks = [0.3]
    inner = 1.0 - 2 * BORDER_M / face.height - 0.06
    gap = max(inner - sum(inks), 0.0) / (len(rows) + 1)
    z = inner / 2
    out = []
    for t, ink in zip(rows, inks, strict=True):
        z -= gap
        out.append((t, 0.0, z - ink / 2, 0.84, ink, False))
        z -= ink
    return out


def draw_face(face: Face, fonts, stock: dict) -> np.ndarray:  # type: ignore[no-untyped-def]
    """A face's picture, RGBA (row 0 at the top), ``face_px(face)`` pixels."""
    from saearth.catalog.txdread import decode_rgba

    w, h = face_px(face)
    if face.look is not None and face.look in stock:
        img = decode_rgba(stock[face.look])
        ih, iw = img.shape[:2]
        ys = (np.arange(h) * ih // h).clip(0, ih - 1)
        xs = (np.arange(w) * iw // w).clip(0, iw - 1)
        out = img[ys][:, xs].copy()
        out[..., 3] = 255
        return out
    img = np.zeros((h, w, 3), dtype=np.float32)
    rings = _outline(face.shape)
    outer = _inside(rings, w, h)
    img[:] = face.board
    if face.border is not None:
        inner = _inside(rings, w, h, _border_scale(face))
        img[outer & ~inner] = face.border
    xx, zz = _grid(w, h)
    fg = np.asarray(face.text, dtype=np.float32)
    if face.symbol == "bar":
        img[(np.abs(zz) < 0.12) & (np.abs(xx) < 0.38)] = fg
    elif face.symbol == "arrow":
        right = not face.name.endswith("_l")
        sx = xx if right else -xx
        shaft = (np.abs(zz) < 0.22) & (sx > -0.44) & (sx < 0.24)
        head = (sx >= 0.24) & (sx < 0.46) & (np.abs(zz) < (0.46 - sx) * 0.4 / 0.22 + 0.0)
        img[shaft | (head & (np.abs(zz) < 0.42))] = fg
    elif face.symbol == "tee":
        img[(np.abs(xx) < 0.08) & (zz < 0.3) & (zz > -0.4)] = fg
        img[(np.abs(xx) < 0.3) & (zz >= 0.22) & (zz < 0.36)] = (200, 30, 30)
    elif face.symbol == "triangle":
        img[(zz > -0.3) & (zz < 0.33) & (np.abs(xx) < (0.33 - zz) * 0.55)] = fg
    if face.label:
        items = label_items(face)
        for on_symbol in (False, True):
            group = [it[:5] for it in items if it[5] == on_symbol]
            if not group:
                continue
            colour = np.asarray(face.board if on_symbol else face.text, dtype=np.float32)
            a = text_cover(face, group, fonts, w, h)[..., None]
            img = img * (1.0 - a) + colour * a
    out = np.empty((h, w, 4), dtype=np.uint8)
    out[..., :3] = np.clip(np.rint(img), 0, 255).astype(np.uint8)
    out[..., 3] = 255
    return out


def draw_lines(lines, board, text, fonts, w: int, h: int) -> np.ndarray:  # type: ignore[no-untyped-def]
    """Text lines on a plain board (a baked direction sign), RGBA."""
    from saearth.generate.signboards import BoardStyle, draw_board, fit_name

    img = np.zeros((h, w, 4), dtype=np.uint8)
    img[..., :3] = board
    img[..., 3] = 255
    k = max(len(lines), 1)
    bh = h // k
    for i, ln in enumerate(lines):
        fit = fit_name(ln, fonts, w / bh)
        if fit is None:
            continue
        img[i * bh : (i + 1) * bh] = draw_board(fit, BoardStyle("x", board, text), fonts, w, bh)
    return img


# --------------------------------------------------------------------------------------
# Meshes (model space: origin at the post foot, +z up, faces towards +y)
# --------------------------------------------------------------------------------------


class ColSpec(NamedTuple):
    """A model's collision: boxes (min, max, surface) and spheres (centre, radius,
    surface)."""

    boxes: list[tuple[tuple[float, float, float], tuple[float, float, float], int]]
    spheres: list[tuple[tuple[float, float, float], float, int]]


def night_set(colours) -> np.ndarray:  # type: ignore[no-untyped-def]
    """The night colours of a sign model: street furniture's factor of the day colour
    (``nightlook.KIND_RULES['street']``, the stock map's own ratio; the stock sign poles
    measure 0.31 to 0.36)."""
    from saearth.generate.nightlook import KIND_RULES

    factor, tint = KIND_RULES["street"]
    t = np.asarray(tint, dtype=np.float64)
    t = t / (0.299 * t[0] + 0.587 * t[1] + 0.114 * t[2])
    day = np.asarray(colours, dtype=np.float64)
    out = day.copy()
    out[:, :3] = day[:, :3] * factor * t
    return np.clip(np.rint(out), 0, 255).astype(np.uint8)


class _Mesh:
    def __init__(self) -> None:
        self.pos: list[tuple[float, float, float]] = []
        self.uv: list[tuple[float, float]] = []
        self.col: list[tuple[int, int, int, int]] = []
        self.tri: list[tuple[int, int, int]] = []
        self.fm: list[int] = []
        self.mats: list[Any] = []

    def mat(self, texture: str | None) -> int:
        from saearth.writers.mesh import Material

        for i, m in enumerate(self.mats):
            if m.texture == texture:
                return i
        self.mats.append(Material(texture=texture))
        return len(self.mats) - 1

    def poly(self, pts, uvs, colour, texture, reverse: bool) -> None:  # type: ignore[no-untyped-def]
        """A convex polygon; corners counter-clockwise as the viewer sees them unless
        ``reverse``; triangles listed as the game draws a face towards the viewer."""
        m = self.mat(texture)
        base = len(self.pos)
        for p, t in zip(pts, uvs, strict=True):
            self.pos.append((float(p[0]), float(p[1]), float(p[2])))
            self.uv.append((float(t[0]), float(t[1])))
            self.col.append(colour)
        n = len(pts)
        for i in range(1, n - 1):
            tri = (base, base + i + 1, base + i) if not reverse else (base, base + i, base + i + 1)
            self.tri.append(tri)
            self.fm.append(m)

    def box(self, x0, y0, z0, x1, y1, z1, colour, texture=None) -> None:  # type: ignore[no-untyped-def]
        """An axis box without a bottom; with ``texture`` its sides take it at one repeat
        per ``POLE_REPEAT_M`` (around and up)."""
        c = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
        s = 1.0 / POLE_REPEAT_M
        u0 = 0.0
        for k in range(4):
            (ax, ay), (bx, by) = c[k], c[(k + 1) % 4]
            side = math.hypot(bx - ax, by - ay)
            # Outward face of an axis box side, corners counter-clockwise seen from out.
            pts = [(bx, by, z0), (ax, ay, z0), (ax, ay, z1), (bx, by, z1)]
            uvs = [
                (u0 * s, -z0 * s),
                ((u0 + side) * s, -z0 * s),
                ((u0 + side) * s, -z1 * s),
                (u0 * s, -z1 * s),
            ]
            self.poly(pts, uvs, colour, texture, reverse=False)
            u0 += side
        self.poly(
            [(x0, y0, z1), (x0, y1, z1), (x1, y1, z1), (x1, y0, z1)],
            [(x0 * s, y0 * s), (x0 * s, y1 * s), (x1 * s, y1 * s), (x1 * s, y0 * s)],
            colour,
            texture,
            reverse=True,
        )

    def trimesh(self):  # type: ignore[no-untyped-def]
        from saearth.writers.mesh import TriMesh

        return TriMesh(
            positions=self.pos,
            triangles=self.tri,
            uvs=self.uv,
            colors=self.col,
            materials=list(self.mats),
            face_materials=self.fm,
        )


def _plate(  # type: ignore[no-untyped-def]
    m: _Mesh,
    face: Face,
    tex: str,
    back_tex: str | None,
    z: float,
    y: float = 0.05,
    pole_tex: str | None = None,
) -> None:
    """The face's outline at height ``z`` (centre) in the plane y = ``y`` facing +y; the
    back with ``back_tex`` (a two-faced sign) or the pole's metal. A two-faced plate
    has its back face behind the post (y = -``y``), so the post, standing between the
    two faces, hides no word of either (report 95: the post covered the O of ONE WAY
    on the back of a one-way plate)."""
    w, h = face.width, face.height
    for ring in _outline(face.shape):
        front = [(x * w, y, z + t * h) for x, t in ring]
        uv = [(0.5 - x, 0.5 - t) for x, t in ring]
        # Seen from +y the viewer's left is +x: the ring (x, z) counter-clockwise is
        # counter-clockwise for that viewer.
        m.poly(front, uv, FACE_DAY, tex, reverse=False)
        back_y = -y if back_tex is not None else y - 0.01
        back = [(x * w, back_y, z + t * h) for x, t in ring[::-1]]
        if back_tex is not None:
            buv = [(0.5 + x, 0.5 - t) for x, t in ring[::-1]]
            m.poly(back, buv, FACE_DAY, back_tex, reverse=False)
        else:
            s = 1.0 / POLE_REPEAT_M
            buv = [(x * w * s, -(z + t * h) * s) for x, t in ring[::-1]]
            m.poly(back, buv, POLE_DAY, pole_tex, reverse=False)


def _post_col(top: float, plate=None) -> ColSpec:  # type: ignore[no-untyped-def]
    """Collision of a post that can be knocked over, after the stock sign poles
    (``noparkingsign1``, ``ws_roadwarning_*``): a box round the post, a box round the
    plate, small spheres low on the post and one in the plate, all ``LAMP_POST``.
    ``plate``: (x0, y0, z0, x1, y1, z1) of the plate. Spheres sit clear of the ground so
    a freed post does not start inside it."""
    s = LAMP_POST_SURFACE
    boxes: list[Any] = [((-0.06, -0.06, 0.0), (0.06, 0.06, top), s)]
    spheres: list[Any] = [((0.0, 0.0, 0.37), 0.2, s), ((0.0, 0.0, 0.8), 0.2, s)]
    if plate is not None:
        x0, y0, z0, x1, y1, z1 = plate
        boxes.append(((x0, y0, z0), (x1, y1, z1), s))
        r = min(0.46, 0.45 * min(x1 - x0, z1 - z0))
        spheres.append((((x0 + x1) / 2, (y0 + y1) / 2, (z0 + z1) / 2), r, s))
    else:
        spheres.append(((0.0, 0.0, top - 0.2), 0.2, s))
    return ColSpec(boxes, spheres)


def plate_centre(face: Face, bottom: float) -> float:
    """Height of a face's centre whose lowest point is ``bottom`` above the ground."""
    low = min(float(r[:, 1].min()) for r in _outline(face.shape))
    return bottom - low * face.height


def sign_mesh(  # type: ignore[no-untyped-def]
    face: Face, tex: str, back_tex: str | None, height: float, pole_tex: str | None = None
):
    """A post with a plate whose centre is ``height`` above the post foot."""
    m = _Mesh()
    top = height + face.height / 2
    m.box(-0.03, -0.03, 0.0, 0.03, 0.03, top, POLE_DAY, pole_tex)
    _plate(m, face, tex, back_tex, height, pole_tex=pole_tex)
    plate = (
        -face.width / 2,
        -0.07 if back_tex is not None else 0.02,
        height - face.height / 2,
        face.width / 2,
        0.07,
        height + face.height / 2,
    )
    return m.trimesh(), _post_col(top, plate)


def _blade(m: _Mesh, tex: str, w: float, h: float, z: float = 0.0, turn: float = 0.0) -> None:
    """A two-sided blade centred on (0, 0, ``z``), turned ``turn`` degrees
    counter-clockwise about +z from facing +y."""
    ring = _outline("rect")[0]
    ca, sa = math.cos(math.radians(turn)), math.sin(math.radians(turn))
    for y, rev in ((0.012, False), (-0.012, True)):
        pts = [(x * w, y, z + t * h) for x, t in ring]
        uv = (
            [(0.5 - x, 0.5 - t) for x, t in ring]
            if not rev
            else [(0.5 + x, 0.5 - t) for x, t in ring]
        )
        if rev:
            pts = pts[::-1]
            uv = uv[::-1]
        pts = [(px * ca - py * sa, px * sa + py * ca, pz) for px, py, pz in pts]
        m.poly(pts, uv, FACE_DAY, tex, reverse=False)


def blade_mesh(tex: str, w: float, h: float):  # type: ignore[no-untyped-def]
    """A two-sided blade centred on the model origin (placed at its height): the wall
    plate, fixed to the wall (no object.dat row)."""
    m = _Mesh()
    _blade(m, tex, w, h)
    return m.trimesh(), ColSpec([((-w / 2, -0.03, -h / 2), (w / 2, 0.03, h / 2), 0)], [])


def name_post_mesh(top: float, blades=(), pole_tex: str | None = None):  # type: ignore[no-untyped-def]
    """A street name post with its blades in one model, so the blades go down with the
    post. ``blades``: (texture, width, height, centre height, turn in degrees from the
    post's heading)."""
    m = _Mesh()
    m.box(-0.035, -0.035, 0.0, 0.035, 0.035, top, POLE_DAY, pole_tex)
    for tex, w, h, z, turn in blades:
        _blade(m, tex, w, h, z, turn)
    return m.trimesh(), _post_col(top)


def text_mesh(tex: str, w: float, h: float, bottom: float, pole_tex: str | None = None):  # type: ignore[no-untyped-def]
    """A direction or exit board on two legs. Stays fixed, as the stock overhead boards
    (``gen_roadsign1/2`` have no object.dat row)."""
    m = _Mesh()
    face = Face("board", "rect", w, h)
    zc = bottom + h / 2
    for px in (-w * 0.3, w * 0.3):
        m.box(px - 0.06, -0.06, 0.0, px + 0.06, 0.06, bottom + h, POLE_DAY, pole_tex)
    _plate(m, face, tex, None, zc, y=0.08, pole_tex=pole_tex)
    boxes: list[Any] = [
        ((px - 0.08, -0.08, 0.0), (px + 0.08, 0.08, bottom + h), 0) for px in (-w * 0.3, w * 0.3)
    ]
    return m.trimesh(), ColSpec(boxes, [])


# --------------------------------------------------------------------------------------
# Knock-over posts: which become dynamic, and the room the dummy pool leaves
# --------------------------------------------------------------------------------------


def knock_over_row(name: str):  # type: ignore[no-untyped-def]
    """The object.dat row of a sign post that knocks over: the values of the stock sign
    poles ``noparkingsign1``, ``phonesign`` and ``CE_hairpinL/R`` (mass 30, turn mass
    50, uproot limit 100, the lamp-post collision response, camera avoids it, no damage
    effect). A row equal to theirs shares their object-info slot."""
    from saearth.writers.objectdat import RESPONSE_LAMPPOST, ObjectData

    return ObjectData(
        name,
        30.0,
        50.0,
        0.99,
        0.05,
        50.0,
        100.0,
        1.0,
        damage_effect=0,
        special_response=RESPONSE_LAMPPOST,
        camera_avoid=1,
    )


def map_dummies(install: Path, maps: Path, skip_prefix: str | tuple[str, ...] = "roadsigns") -> int:
    """Placed instances in the map's text IPL files (all but the sign files) whose model
    has a row in the user's object.dat: each takes a slot of the Dummys pool."""
    from saearth.writers.objectdat import row_names

    names = row_names((Path(install) / "data" / "object.dat").read_text(encoding="latin-1"))
    count = 0
    for path in sorted(Path(maps).glob("*.ipl")):
        if path.name.lower().startswith(skip_prefix):
            continue
        section = ""
        for raw in path.read_text(encoding="latin-1").splitlines():
            line = raw.strip()
            low = line.lower()
            if low in ("inst", "end", "cull", "pick", "path", "grge", "enex", "jump", "occl"):
                section = low
                continue
            if section == "inst" and line:
                parts = [t.strip() for t in line.split(",")]
                if len(parts) > 1 and parts[1].lower() in names:
                    count += 1
    return count


def dummy_room(install: Path, maps: Path) -> tuple[int, int]:
    """(sign instances that may still take a Dummys slot, the map's other dummies). Field
    fence pieces are not counted: they are optional and the pool guard thins them first
    when the signs need their room (docs/spikes/63)."""
    used = map_dummies(install, maps, skip_prefix=("roadsigns", "fieldfence"))
    return max(0, DUMMY_MAP_SHARE - DUMMY_OUTSIDE_MAP - DUMMY_MARGIN - used), used


def dummy_estimate(map_dummies_total: int) -> int:
    """Dummys at game start: the map's own (every IPL instance whose model has a row,
    ours included) plus those of the kept stock files and the game."""
    return map_dummies_total + DUMMY_OUTSIDE_MAP


def record_limits(out: Path, estimate: int) -> dict[str, Any]:
    """When ``estimate`` passes the stock Dummys pool: write [limits] into the map's
    ``saearth-map.ini`` (the pool the map was built for and its dummies, which the
    plugin checks) and return the runtime-plugin requirement for the manifest; else {}
    (nothing written)."""
    import dataclasses

    from saearth.writers import mapsettings

    if estimate <= DUMMY_POOL_STOCK:
        return {}
    if estimate > DUMMY_MAP_SHARE:
        raise ValueError(
            f"the map places about {estimate} dummies; its share of the pool is "
            f"{DUMMY_MAP_SHARE} of {DUMMY_POOL}"
        )
    path = Path(out) / mapsettings.FILE_NAME
    current = (
        mapsettings.read_settings(path.read_text(encoding="ascii"))
        if path.is_file()
        else mapsettings.MapSettings()
    )
    mapsettings.write_settings(
        path,
        dataclasses.replace(current, limits=mapsettings.LimitSettings(DUMMY_POOL, estimate)),
    )
    return {
        "dummies": estimate,
        "dummy_stock_pool": DUMMY_POOL_STOCK,
        "dummy_raised_pool": DUMMY_POOL,
    }


def choose_dynamic(posts, room: int | None) -> set[str]:  # type: ignore[no-untyped-def]
    """Ids of the posts that knock over: every free-standing post of a kind in
    ``KNOCK_ORDER`` (not wall plates, not the two-legged boards, not the stock warnings,
    which have their own stock row), at most ``room`` (None: no cap), taken by kind in
    that order, then by id."""
    cands = [p for p in posts if p.kind in KNOCK_ORDER and not p.wall]
    cands.sort(key=lambda p: (KNOCK_ORDER.index(p.kind), p.id))
    if room is not None:
        cands = cands[: max(0, room)]
    return {p.id for p in cands}


# --------------------------------------------------------------------------------------
# Writing
# --------------------------------------------------------------------------------------


def _pool(install: Path, out: Path, maps: Path, stock_lines):  # type: ignore[no-untyped-def]
    from saearth.build import ids as gids
    from saearth.build.glue import stock as gstock
    from saearth.build.terrain import FIRST_ID

    default_ides = gids.ide_paths((install / "data" / "default.dat").read_text(encoding="latin-1"))
    loaded = gids.defined_ids(default_ides + gids.ide_paths("\n".join(stock_lines)), [out, install])
    dropped = gids.defined_ids(gstock.dropped_ide_paths(install), [install])
    own: set[int] = set()
    for p in sorted(maps.glob("*.ide")):
        own |= gids.ide_ids(p.read_text(encoding="latin-1"))
    return gids.free_pool(dropped, loaded | own, range(FIRST_ID, gids.MAX_ID + 1), own)


def write(  # type: ignore[no-untyped-def]
    sign_plan,
    rules,
    warn_models,
    install,
    out: Path,
    maps: Path,
    models: Path,
    heights,
    stock_lines,
    fonts,
    *,
    knock_over: bool = True,
    room: int | None = None,
    surface=None,
):
    """Write the sign models, ``saerdsign.txd``, ``roadsigns.ide``, ``roadsigns.col`` and
    the placement files. ``knock_over``: free-standing posts get an object.dat row (the
    returned rows), at most ``room`` of them (``dummy_room``). ``surface``: the drawn
    road and walk surface (``ride_surface``); a post stands on it where it is above the
    terrain grid. Returns (gta.dat lines as
    (kind, path), note, report rows, object.dat rows, counts)."""
    from saearth.build.glue.kitglue import _ground
    from saearth.catalog.looks import gather_textures, load_look_table
    from saearth.catalog.txdread import decode_rgba
    from saearth.generate.signboards import BoardStyle, draw_board, fit_name
    from saearth.writers.col import Col, build_col_model
    from saearth.writers.dff import write_dff
    from saearth.writers.ipl import IplInst, quaternion_from_heading, write_ipl
    from saearth.writers.twodfx import RoadSign
    from saearth.writers.txd import Texture, write_txd

    posts = list(sign_plan.posts)
    if not posts:
        return [], "road signs: none written", [], [], {}
    ground = _ground(heights)
    pool = _pool(Path(install), out, maps, stock_lines)
    textures: dict[str, Texture] = {}
    ide: list[str] = ["objs"]
    col = Col()
    col.models = []
    insts: list[IplInst] = []
    ids: dict[str, int] = {}
    rows = []
    bottom_m = rules.num("place", "bottom", 2.1)
    warns = sum(1 for p in posts if p.kind == "warn")
    cap = None if room is None else max(0, room - warns)
    dynamic = choose_dynamic(posts, cap) if knock_over else set()

    def add_model(name: str, mesh, cs: ColSpec, draw: float, effects=(), dyn=False) -> int:  # type: ignore[no-untyped-def]
        mid = pool.take(1)[0]
        ids[name] = mid
        write_dff(
            mesh,
            models / f"{name}.dff",
            model_name=name,
            night_colors=night_set(mesh.colors),
            effects=list(effects),
        )
        col.models.append(
            build_col_model(None, model_name=name, boxes=cs.boxes, spheres=cs.spheres)
        )
        ide.append(f"{mid}, {name}, {TXD}, {draw:g}, {SIGN_IDE_FLAGS if dyn else 0}")
        if dyn:
            rows.append(knock_over_row(name))
        return mid

    def z_at(x: float, y: float) -> float:
        g = float(ground(np.array([x]), np.array([y]))[0])
        if surface is None:
            return g
        top = float(surface(x, y, g))
        return max(g, top) if math.isfinite(top) else g

    # Stock pictures (names only in the repo; read from the user's install).
    looks = {f.look for f in rules.faces.values() if f.look} | {POLE_LOOK}
    if any(p.kind == "text" and p.stock_text for p in posts):
        looks.add("rsign_board")
    stock, problems = gather_textures(Path(install), load_look_table(), sorted(looks))
    pole_tex: str | None = None
    if POLE_LOOK in stock:
        img = decode_rgba(stock[POLE_LOOK]).copy()
        img[..., 3] = 255
        pole_tex = POLE_TEX
        textures[POLE_TEX] = Texture(POLE_TEX, img.shape[1], img.shape[0], img.tobytes())
    # Regulatory faces: one model for the posts that knock over, one for those that stay.
    used_faces = sorted({p.face for p in posts if p.kind not in ("warn", "name", "text")})
    model_of: dict[tuple[str, bool], str] = {}
    for fname in used_faces:
        face = rules.face(fname)
        tex = f"saersf_{face.name}"
        textures[tex] = Texture(tex, *face_px(face), draw_face(face, fonts, stock).tobytes())
        back_tex = None
        if face.back is not None:
            back = rules.faces[face.back]
            back_tex = f"saersf_{back.name}"
            textures[back_tex] = Texture(
                back_tex, *face_px(back), draw_face(back, fonts, stock).tobytes()
            )
        mesh, cs = sign_mesh(face, tex, back_tex, plate_centre(face, bottom_m), pole_tex)
        with_face = [p for p in posts if p.face == fname and p.kind not in ("warn", "name", "text")]
        for dyn in (True, False):
            if any((p.id in dynamic) == dyn for p in with_face):
                name = f"saers_{face.name}" if dyn else f"saerss_{face.name}"
                add_model(name, mesh, cs, DRAW["sign"], dyn=dyn)
                model_of[(fname, dyn)] = name
    # Street names: the blade textures; wall plates as blade models, posts as one model
    # each with their blades.
    bw, _, bh = rules.get("names", "blade", "1.0x0.22").partition("x")
    blade_w, blade_h = float(bw), float(bh)
    name_h = rules.num("names", "height", 2.6)
    plate_h = rules.num("names", "plate_height", 3.0)
    style = BoardStyle(
        "street",
        rules.colour("names", "board", (250, 250, 245)),
        rules.colour("names", "text", (30, 40, 60)),
        rules.colour("names", "border", (30, 40, 60)),
    )
    names = sorted({n for p in posts if p.kind == "name" for n, _ in p.names})
    blade_tex: dict[str, str] = {}
    refused_names = 0
    for k, nm in enumerate(names):
        fit = fit_name(nm, fonts, NAME_W / NAME_H)
        if fit is None:
            refused_names += 1
            continue
        tex = f"saersn_{k}"
        textures[tex] = Texture(
            tex, NAME_W, NAME_H, draw_board(fit, style, fonts, NAME_W, NAME_H).tobytes()
        )
        blade_tex[nm] = tex
    blade_of: dict[str, str] = {}
    for nm in sorted({p.names[0][0] for p in posts if p.kind == "name" and p.wall}):
        if nm in blade_tex:
            k = names.index(nm)
            mesh, cs = blade_mesh(blade_tex[nm], blade_w, blade_h)
            add_model(f"saersn{k}", mesh, cs, DRAW["name"])
            blade_of[nm] = f"saersn{k}"
    name_posts = sorted((p for p in posts if p.kind == "name" and not p.wall), key=lambda q: q.id)
    post_model: dict[str, str] = {}
    for k, p in enumerate(name_posts):
        blades = [
            (blade_tex[nm], blade_w, blade_h, name_h + i * (blade_h + 0.04), h - p.heading)
            for i, (nm, h) in enumerate(p.names)
            if nm in blade_tex
        ]
        top = name_h + 0.45
        if blades:
            top = max(top, max(b[3] for b in blades) + blade_h / 2 + 0.05)
        mesh, cs = name_post_mesh(top, blades, pole_tex)
        name = f"saersp{k}"
        add_model(name, mesh, cs, DRAW["name"], dyn=p.id in dynamic)
        post_model[p.id] = name
    # Placements of shared models.
    text_rows = []
    effects_total = 0
    for p in posts:
        z = z_at(p.x, p.y)
        if p.kind == "warn":
            mid, rec = warn_models[p.face.lower()]
            fp = rec.get("footprint") or {}
            base = float(fp.get("z_min", rec["dff"]["bbox"][2]))
            insts.append(
                IplInst(
                    mid, rec["name"], 0, p.x, p.y, z - base, *quaternion_from_heading(p.heading)
                )
            )
        elif p.kind == "name":
            if p.wall:
                nm, h = p.names[0]
                if nm in blade_of:
                    insts.append(
                        IplInst(
                            ids[blade_of[nm]],
                            blade_of[nm],
                            0,
                            p.x,
                            p.y,
                            z + plate_h,
                            *quaternion_from_heading(h),
                        )
                    )
                continue
            name = post_model[p.id]
            insts.append(
                IplInst(ids[name], name, 0, p.x, p.y, z, *quaternion_from_heading(p.heading))
            )
        elif p.kind == "text":
            continue
        else:
            name = model_of[(p.face, p.id in dynamic)]
            insts.append(
                IplInst(ids[name], name, 0, p.x, p.y, z, *quaternion_from_heading(p.heading))
            )
    # Direction and exit boards: one model each, placed once.
    ew, _, eh = rules.get("exit", "size", "4.4x2.2").partition("x")
    board_w, board_h = float(ew), float(eh)
    bottom = 2.2
    for k, p in enumerate(sorted((q for q in posts if q.kind == "text"), key=lambda q: q.id)):
        name = f"saersx{k}"
        z = z_at(p.x, p.y)
        nx, ny = p.face_normal
        effects = []
        if p.stock_text is not None and "rsign_board" in stock:
            tex = "saersf_board"
            if tex not in textures:
                img = draw_face(Face("board", look="rsign_board"), fonts, stock)
                textures[tex] = Texture(tex, FACE_PX, FACE_PX, img.tobytes())
            front = 0.08 + 0.03
            effects.append(
                RoadSign(
                    (p.x + nx * front, p.y + ny * front, z + bottom + board_h / 2),
                    (board_w * 0.94, board_h * 0.9),
                    sign_rotation(nx, ny),
                    p.stock_text,
                    16,
                    "white",
                )
            )
            mode = "stock text"
        else:
            tex = f"saersx_{k}"
            img = draw_lines(
                list(p.lines),
                rules.colour("exit", "board", (30, 80, 170)),
                rules.colour("exit", "text", (250, 250, 250)),
                fonts,
                TEXT_W,
                TEXT_H,
            )
            textures[tex] = Texture(tex, TEXT_W, TEXT_H, img.tobytes())
            mode = "baked"
        mesh, cs = text_mesh(tex, board_w, board_h, bottom, pole_tex)
        mid = add_model(name, mesh, cs, DRAW["text"], effects)
        effects_total += len(effects)
        insts.append(IplInst(mid, name, 0, p.x, p.y, z, *quaternion_from_heading(p.heading)))
        text_rows.append(
            {
                "id": p.id,
                "model": name,
                "mode": mode,
                "lines": list(p.lines),
                "x": round(p.x, 1),
                "y": round(p.y, 1),
                "z": round(z, 1),
                "heading": round(p.heading, 1),
            }
        )
    ide.append("end")
    write_txd(list(textures.values()), models / f"{TXD}.txd")
    (maps / "roadsigns.ide").write_text("\n".join(ide) + "\n", encoding="ascii", newline="\n")
    (maps / "roadsigns.col").write_bytes(col.to_bytes())
    ipls: list[str] = []
    for start in range(0, len(insts), PER_IPL):
        nm = f"roadsigns{len(ipls):02d}.ipl"
        write_ipl(insts[start : start + PER_IPL], maps / nm)
        ipls.append(nm)
    lines = [("COLFILE", "roadsigns.col"), ("IDE", "roadsigns.ide")] + [("IPL", n) for n in ipls]
    candidates = sum(1 for p in posts if p.kind in KNOCK_ORDER and not p.wall)
    counts = {
        "posts": len(posts),
        "knock_over": len(dynamic),
        "fixed_by_room": candidates - len(dynamic) if knock_over else 0,
        "fixed": len(posts) - len(dynamic),
        "stock_warnings": warns,
        "dummy_instances": len(dynamic) + warns,
        "object_dat_rows": len(rows),
    }
    note = (
        f"road sign files: {len(ids)} models (ids {min(ids.values())}..{max(ids.values())}), "
        f"{len(textures)} textures in {TXD}.txd, {len(insts)} placements in {len(ipls)} files, "
        f"{effects_total} road-sign text effects (at most 1 per model; the game's per-model "
        f"effect count is a byte, 255), street names drawn {len(blade_tex)} "
        f"(refused {refused_names}); knock-over posts {len(dynamic)} of {candidates} "
        f"(room {room if room is not None else 'not capped'}, {len(rows)} object.dat rows), "
        f"pole look {'stock' if pole_tex else 'missing: plain colour'}; "
        f"texture problems {problems}"
    )
    return lines, note, text_rows, rows, counts


SURFACE_REACH_M = 1.5
"""A drawn surface more than this above the terrain at a post (a bridge deck over it) is
not the post's ground."""
KERB_REACH_M = 0.25
"""The streetscape's walked surface counts as a post's ground up to this above the road or
terrain there (a sidewalk a kerb up); higher faces (wall and stair tops) do not."""


def ride_surface(ride, datum: float, lift_m: float | None, scape=None):  # type: ignore[no-untyped-def]
    """The drawn road and walk surface for ``write(surface=...)``: f(x, y, terrain) in
    the heights' frame (metres above the datum), the highest of the road surface (less
    its drape lift) and the streetscape's walked collision up to ``KERB_REACH_M`` above
    it (a sidewalk; not a wall or stair top);
    NaN where nothing is drawn, and a deck more than ``SURFACE_REACH_M`` above the
    terrain is not ground. Report 99: a post set on the terrain grid stood 0.4 to 0.7
    m below the walk beside a raised road, so its plate hung at chest height."""
    from saearth.generate.roadride import surface_sampler

    walk = None
    if scape is not None:
        blocks = [
            np.asarray(t.positions, dtype=np.float64)[np.asarray(t.triangles, dtype=np.int64)]
            for _, t in sorted(scape.structures.collision.items())
            if len(t.triangles)
        ]
        if blocks:
            walk = surface_sampler(blocks)
    if ride is None and walk is None:
        return None

    def surface(x: float, y: float, terrain: float) -> float:
        below = np.array([terrain + datum + SURFACE_REACH_M])
        xs, ys = np.array([x]), np.array([y])
        best = math.nan
        if ride is not None:
            top = float(ride[1].top(xs, ys, below=below)[0])
            if math.isfinite(top):
                best = top - (lift_m or 0.0)
        if walk is not None:
            base = terrain + datum if not math.isfinite(best) else max(best, terrain + datum)
            top = float(walk.top(xs, ys, below=np.array([base + KERB_REACH_M]))[0])
            if math.isfinite(top) and not (best >= top):
                best = top
        return best - datum

    return surface


def places(sign_plan, ground) -> list[str]:  # type: ignore[no-untyped-def]
    """Teleport places, one per kind (the first post of the kind in id order), standing
    a little in front of the sign facing it."""
    out = []
    seen: set[str] = set()
    for p in sorted(sign_plan.posts, key=lambda q: q.id):
        key = p.kind if p.kind != "control" else f"control_{p.face}"
        if key in seen:
            continue
        seen.add(key)
        nx, ny = p.face_normal
        dist = 14.0 if p.kind == "text" else 6.0
        x, y = p.x + nx * dist, p.y + ny * dist
        # The heading of a place (degrees from +y, counter-clockwise): looking back at
        # the sign, along (-nx, -ny).
        h = math.degrees(math.atan2(nx, -ny)) % 360.0
        out.append(f"sign_{key} {x:.1f} {y:.1f} ground {h:.0f}")
    return out
