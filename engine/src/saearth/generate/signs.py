"""Name signs from the map data, and the boards that carry them (docs/spikes/26).

Places with a name in the map data (OpenStreetMap and Overture places, already
fetched for the service scan) get a sign on the building they stand in, showing the
place's own name as text: a board picture drawn at build time
(``saearth.generate.signboards``), mounted on the street wall above the door or
shopfront, or as a projecting sign on downtown blocks. The name is third-party map
data: only cleaned, measured, shaped and drawn (``saearth.text``), never interpreted.

The rules, all from the regional preset's ``sign`` lines (``parse_sign_rules``):

- **Which places.** A place with a name whose tags match a ``sign match`` line (first
  match gives its kind: food, shop, office, ...) or, failing that, any place with one
  of ``SIGN_KEYS`` (a business or amenity) and no ``sign skip`` match; it must stand in
  (or within ``ATTACH_M`` of) a building of the build that has a street front. Picks of
  the service scan are left to the business fronts (``saearth.generate.business``).
- **Prominence**, in this order (the cap keeps the first ones): big stores and
  warehouses (footprint at least ``big_area``, class in ``big_classes``: a large board
  on the main wall), places on main streets (``main_roads``), downtown classes
  (``downtown_classes``), the rest; ties by a hash of the place ID.
- **Caps**: at most ``max`` signs on the map and ``per_tile`` boards per terrain tile
  (one atlas each); what is left out is counted by reason (``SignPlan.left_out``).
- **Board.** Style by kind (``sign kind <kind> styles=a,b``), one of the kind's styles
  picked by a hash of the place ID, so a street does not look stamped. Normal boards
  ``board_w`` metres wide (less on a narrow front), 4 : 1; big boards up to
  ``big_w`` wide. Several places in one building share its front wall in equal slots;
  a wall holds no more boards than fit at the plain width (the least prominent places
  are left out, ``front full``), and the big board goes to the place that bears the
  building's own name (docs/spikes/47).
- **One business, one board.** A place whose name is already on a board of the same
  building is left out: the same name ignoring case, or, when the two places come from
  different data sources (OpenStreetMap and Overture), the same business spelled
  another way (``same_business``: punctuation and spaces aside, one name inside the
  other, or nearly equal; names with different numbers stay apart). OpenStreetMap's
  spelling wins. A board added or a text typed by hand is never left out for this.
- **Mounting.** On the street wall (``building_class.road_fronts``' direction, the
  wall facing it best), centred over the drawn door when the building has one, the
  board's top ``TOP_GAP_M`` under the top of the ground-floor band (the eave for a
  one-storey building), never lower than ``MIN_BOTTOM_M`` above the floor; a big board
  that does not fit there at full size goes high on the wall above the band when the
  building is tall enough (docs/spikes/47). On downtown
  buildings of two storeys or more a share (``projecting``) is a projecting sign at
  first-floor height, readable from both directions along the street.
- **Canopies.** A board on a stretch of wall with a canopy (a plaza's covered walk,
  ``_facademesh.CanopyRun``) that would hang under, in or just over the slab goes above
  it instead: on the wall, its top ``SIGN_TOP_GAP_M`` under the top of the wall there
  and its bottom at least ``SIGN_OVER_CANOPY_M`` over the slab's top on the run's own
  ground, made smaller to fit; on a raised section it stands proud with the section's
  face. The facade raises a sign fascia where that wall is too low
  (``_facademesh._sign_fascia``), so a board never goes on the canopy's outer edge
  (owner's ruling, docs/spikes/102). A height set by hand wins.

- **A building a stock model stands in for** (``SignSite.faces``, docs/spikes/102): its
  generated outline is not drawn, so its boards hang on the model that is. The site
  carries the model's flat wall faces (``saearth.generate.model_walls``) in the order
  they are tried; a plain board goes on free wall of the first face that holds it,
  ``MODEL_BOARD_GAP_M`` off the wall, its middle about ``MODEL_BOARD_Z_M`` over the
  floor, nearest the door, and never further than ``MODEL_RING_MAX_M`` from the
  model's footprint. At most ``SignSite.max_boards`` boards, a second one on a face
  without a board first, else clear of the first; a place whose board finds no wall
  gets none (``no flat wall on the stock building``). No big or projecting boards
  there, and a hand edit's position along the wall and height do not apply.

Geometry (``board_faces``) is a thin box per board, drawn only (no collision), built
into the terrain tile's model like the buildings; its picture is the tile's sign atlas,
a texture of the tile's own dictionary whose parent is the map's dictionary (an IDE
``txdp`` line), so a tile without signs costs nothing. Deterministic.
"""

from __future__ import annotations

import hashlib
import math
import shlex
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

import numpy as np
from numpy.typing import NDArray

from saearth.generate._facademesh import SIGN_OVER_CANOPY_M, SIGN_TOP_GAP_M, CanopyRun
from saearth.generate.model_walls import WallFace
from saearth.generate.signboards import (
    SLOT_H,
    SLOT_W,
    AtlasSlot,
    BoardStyle,
    draw_board,
    fit_name,
    pack_atlas,
)
from saearth.generate.signtext import font_can_draw, sign_name
from saearth.text.fonts import FontSet

__all__ = [
    "ATTACH_M",
    "SIGN_KEYS",
    "Board",
    "BoardFaces",
    "SignPlan",
    "SignRules",
    "SignSite",
    "SignTile",
    "above_canopy",
    "board_faces",
    "canopy_over",
    "parse_sign_rules",
    "plan_signs",
    "wall_front",
]

F64 = NDArray[np.float64]
U8 = NDArray[np.uint8]
Rgb = tuple[int, int, int]

ATTACH_M = 3.0
"""A place this close to a footprint belongs to it (points mapped on the pavement)."""
SIGN_KEYS = (
    "shop",
    "amenity",
    "office",
    "craft",
    "tourism",
    "leisure",
    "healthcare",
    "overture:category",
)
TOP_GAP_M = 0.35
MIN_BOTTOM_M = 2.5
"""Own choices: a wall board hangs a little under the top of the shopfront band and
clears a door (about 2.1 m) with room to spare."""
OFFSET_M = 0.18
"""Gap between the wall and the board's back (generated walls may be simplified a
little outward of the mapped outline)."""
DEPTH_M = 0.08
MIN_BOARD_H = 0.55
"""Own choice: a wall board is not made smaller than this to fit under the eave."""
PROJECT_ARM_M = 0.25
MODEL_BOARD_GAP_M = 0.03
"""Gap between a stock model's wall and the board's back: the wall is measured from the
model's own triangles, so the board sits flat on it."""
MODEL_BOARD_Z_M = 3.0
"""Own choice: the middle of a board on a stock model, above its floor (about where a
board hangs on a generated shopfront)."""
MODEL_BOARD_WIDTHS = (1.0, 0.75)
"""Shares of the plain board's width tried on a stock model's wall, in order."""
MODEL_RING_MAX_M = 0.5
"""A board on a stock model hangs on an outer wall: its middle is never further than
this from the model's footprint."""


class SignRulesError(ValueError):
    pass


@dataclass(frozen=True)
class SignRules:
    styles: Mapping[str, BoardStyle]
    kinds: Mapping[str, tuple[str, ...]]
    """Kind -> its style names."""
    matches: tuple[tuple[str, str, frozenset[str]], ...]
    """(kind, key, values) in file order; ``*`` matches any value."""
    skips: tuple[tuple[str, frozenset[str]], ...]
    max_signs: int = 600
    per_tile: int = 24
    board_w: float = 3.2
    big_w: float = 12.0
    big_area: float = 1200.0
    big_classes: frozenset[str] = frozenset(
        {"retail", "commercial", "industrial", "warehouse", "hospital", "bigbox", "plaza"}
    )
    main_roads: frozenset[str] = frozenset({"trunk", "primary", "secondary", "tertiary"})
    downtown_classes: frozenset[str] = frozenset({"commercial", "retail"})
    projecting: float = 0.35
    min_confidence: float = 0.0
    """Places with a source confidence below this get no sign (Overture lists many
    closed or duplicate places with a low confidence)."""

    def kind_of(self, tags: Sequence[tuple[str, str]]) -> str | None:
        """The sign kind of a place's tags, or None when it gets no sign."""
        have: dict[str, set[str]] = {}
        for k, v in tags:
            have.setdefault(k, set()).add(v)
        for key, values in self.skips:
            if key in have and ("*" in values or have[key] & values):
                return None
        for kind, key, values in self.matches:
            if key in have and ("*" in values or have[key] & values):
                return kind
        if any(k in have for k in SIGN_KEYS):
            return "other" if "other" in self.kinds else None
        return None


def _rgb(text: str, at: str) -> Rgb:
    parts = text.split(",")
    if len(parts) != 3:
        raise SignRulesError(f"{at}: colour {text!r} must be r,g,b")
    r, g, b = (int(p) for p in parts)
    if not all(0 <= c <= 255 for c in (r, g, b)):
        raise SignRulesError(f"{at}: colour {text!r} out of range")
    return (r, g, b)


def parse_sign_rules(text: str, where: str = "preset") -> SignRules:
    """The ``sign`` lines of a regional preset (other lines are skipped):

    sign style <name> board=r,g,b text=r,g,b [border=r,g,b] [band=r,g,b]
    sign kind <kind> styles=<style>,...
    sign match <kind> <key>=<value>|<value>|*
    sign skip <key>=<value>|<value>|*
    sign rule [max=<n>] [per_tile=<n>] [board=<m>] [big=<m>] [big_area=<m2>]
              [big_classes=a,b] [main_roads=a,b] [downtown=a,b] [projecting=<0..1>]
              [min_confidence=<0..1>]
    """
    styles: dict[str, BoardStyle] = {}
    kinds: dict[str, tuple[str, ...]] = {}
    matches: list[tuple[str, str, frozenset[str]]] = []
    skips: list[tuple[str, frozenset[str]]] = []
    rule: dict[str, object] = {}
    for n, raw in enumerate(text.splitlines(), 1):
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        words = shlex.split(line)
        if words[0] != "sign":
            continue
        at = f"{where}:{n}"
        if len(words) < 2:
            raise SignRulesError(f"{at}: sign needs a kind of line")
        what = words[1]
        if what == "style":
            if len(words) < 3:
                raise SignRulesError(f"{at}: sign style needs a name")
            kv = dict(w.split("=", 1) for w in words[3:])
            if "board" not in kv or "text" not in kv:
                raise SignRulesError(f"{at}: sign style needs board= and text=")
            styles[words[2]] = BoardStyle(
                words[2],
                _rgb(kv["board"], at),
                _rgb(kv["text"], at),
                _rgb(kv["border"], at) if "border" in kv else None,
                _rgb(kv["band"], at) if "band" in kv else None,
            )
        elif what == "kind":
            kv = dict(w.split("=", 1) for w in words[3:])
            kinds[words[2]] = tuple(s for s in kv.get("styles", "").split(",") if s)
        elif what in ("match", "skip"):
            pair = words[3] if what == "match" else words[2]
            if "=" not in pair:
                raise SignRulesError(f"{at}: sign {what} needs key=value")
            key, vals = pair.split("=", 1)
            values = frozenset(vals.split("|"))
            if what == "match":
                matches.append((words[2], key, values))
            else:
                skips.append((key, values))
        elif what == "rule":
            for w in words[2:]:
                k, v = w.split("=", 1)
                rule[k] = v
        else:
            raise SignRulesError(f"{at}: unknown sign line {what!r}")
    for kind, style_names in kinds.items():
        for s in style_names:
            if s not in styles:
                raise SignRulesError(f"{where}: sign kind {kind} uses unknown style {s!r}")
    for kind, _, _ in matches:
        if kind not in kinds:
            raise SignRulesError(f"{where}: sign match for unknown kind {kind!r}")

    def num(key: str, default: float) -> float:
        return float(str(rule[key])) if key in rule else default

    def names(key: str, default: frozenset[str]) -> frozenset[str]:
        return frozenset(str(rule[key]).split(",")) if key in rule else default

    base = SignRules(styles, kinds, tuple(matches), tuple(skips))
    return SignRules(
        styles,
        kinds,
        tuple(matches),
        tuple(skips),
        max_signs=int(num("max", base.max_signs)),
        per_tile=int(num("per_tile", base.per_tile)),
        board_w=num("board", base.board_w),
        big_w=num("big", base.big_w),
        big_area=num("big_area", base.big_area),
        big_classes=names("big_classes", base.big_classes),
        main_roads=names("main_roads", base.main_roads),
        downtown_classes=names("downtown", base.downtown_classes),
        projecting=num("projecting", base.projecting),
        min_confidence=num("min_confidence", base.min_confidence),
    )


# --------------------------------------------------------------------------------------
# Boards in the world
# --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Board:
    """A board in the world: ``centre`` (x, y, z) of its front face's middle, ``out`` the
    unit direction its face looks (horizontal), ``width`` x ``height`` metres;
    ``projecting``: standing out from the wall, a face to each side."""

    centre: tuple[float, float, float]
    out: tuple[float, float]
    width: float
    height: float
    texture: str
    uv: tuple[float, float, float, float]
    """(u0, v0, u1, v1) of the picture in the texture (v down)."""
    edge_uv: tuple[float, float]
    """A point of the texture with the board's edge colour (sides and back)."""
    projecting: bool = False
    depth: float = DEPTH_M


@dataclass
class BoardFaces:
    """Triangles of boards, one material per texture."""

    positions: list[F64] = field(default_factory=list)
    triangles: list[NDArray[np.int64]] = field(default_factory=list)
    uvs: list[F64] = field(default_factory=list)
    colours: list[U8] = field(default_factory=list)
    textures: list[str] = field(default_factory=list)
    face_textures: list[NDArray[np.int64]] = field(default_factory=list)
    count: int = 0

    def add(self, pos: F64, tri: NDArray[np.int64], uv: F64, shade: float, texture: str) -> None:
        if texture not in self.textures:
            self.textures.append(texture)
        t = self.textures.index(texture)
        c = min(max(round(128.0 * shade), 0), 255)
        self.positions.append(pos)
        self.triangles.append(tri + self.count)
        self.uvs.append(uv)
        self.colours.append(np.tile(np.array([c, c, c, 255], dtype=np.uint8), (len(pos), 1)))
        self.face_textures.append(np.full(len(tri), t, dtype=np.int64))
        self.count += len(pos)

    @property
    def triangle_count(self) -> int:
        return int(sum(len(t) for t in self.triangles))


_QUAD = np.array([[0, 2, 1], [0, 3, 2]], dtype=np.int64)
"""Quads are listed counter-clockwise as seen from their front; the game draws a
triangle whose corners run clockwise on screen (seen in game, spike 26)."""
SUN = (-0.5, 0.5, 0.7071)
SHADE_BASE, SHADE_GAIN = 0.55, 0.6
"""Own choice: a little flatter than the walls (buildings.SUN), so the board reads."""


def _shade(nx: float, ny: float, nz: float) -> float:
    return SHADE_BASE + SHADE_GAIN * max(nx * SUN[0] + ny * SUN[1] + nz * SUN[2], 0.0)


def board_faces(boards: Sequence[Board], faces: BoardFaces | None = None) -> BoardFaces:
    """Thin boxes for ``boards``: the picture on the front (and on the back of a
    projecting board, mirrored so it reads), the edge colour on the other faces."""
    out = faces if faces is not None else BoardFaces()
    for bd in boards:
        cx, cy, cz = bd.centre
        ox, oy = bd.out
        ax, ay = oy, -ox  # along the face (to the viewer's left)
        hw, hh = bd.width / 2.0, bd.height / 2.0
        u0, v0, u1, v1 = bd.uv
        eu, ev = bd.edge_uv
        edge_uv = np.array([[eu, ev]] * 4)

        def corner(
            s: float, t: float, d: float, c: tuple[float, ...] = (cx, cy, cz, ax, ay, ox, oy)
        ) -> list[float]:
            x, y, z, gx, gy, nx, ny = c
            return [x + gx * s + nx * d, y + gy * s + ny * d, z + t]

        d0 = -bd.depth
        front = np.array(
            [corner(-hw, -hh, 0), corner(hw, -hh, 0), corner(hw, hh, 0), corner(-hw, hh, 0)]
        )
        back = np.array(
            [corner(hw, -hh, d0), corner(-hw, -hh, d0), corner(-hw, hh, d0), corner(hw, hh, d0)]
        )
        # ``s`` runs to the viewer's left (seen in game: the first build read
        # mirrored), so the picture's left edge goes on the +s side.
        pic_front = np.array([[u1, v1], [u0, v1], [u0, v0], [u1, v0]])
        pic = np.array([[u0, v1], [u1, v1], [u1, v0], [u0, v0]])
        out.add(front, _QUAD, pic_front, _shade(ox, oy, 0.0), bd.texture)
        out.add(back, _QUAD, pic if bd.projecting else edge_uv, _shade(-ox, -oy, 0.0), bd.texture)
        top = np.array(
            [corner(-hw, hh, 0), corner(hw, hh, 0), corner(hw, hh, d0), corner(-hw, hh, d0)]
        )
        bottom = np.array(
            [corner(-hw, -hh, d0), corner(hw, -hh, d0), corner(hw, -hh, 0), corner(-hw, -hh, 0)]
        )
        left = np.array(
            [corner(-hw, -hh, d0), corner(-hw, -hh, 0), corner(-hw, hh, 0), corner(-hw, hh, d0)]
        )
        right = np.array(
            [corner(hw, -hh, 0), corner(hw, -hh, d0), corner(hw, hh, d0), corner(hw, hh, 0)]
        )
        out.add(top, _QUAD, edge_uv, _shade(0, 0, 1), bd.texture)
        out.add(bottom, _QUAD, edge_uv, _shade(0, 0, -1), bd.texture)
        out.add(left, _QUAD, edge_uv, _shade(-ax, -ay, 0), bd.texture)
        out.add(right, _QUAD, edge_uv, _shade(ax, ay, 0), bd.texture)
        if bd.projecting:
            # The arm from the wall to the board's inner end.
            wx, wy = cx - ax * hw, cy - ay * hw
            arm = 0.05
            pts = np.array(
                [
                    [wx - ax * PROJECT_ARM_M, wy - ay * PROJECT_ARM_M, cz + hh - arm],
                    [wx, wy, cz + hh - arm],
                    [wx, wy, cz + hh + arm],
                    [wx - ax * PROJECT_ARM_M, wy - ay * PROJECT_ARM_M, cz + hh + arm],
                ]
            )
            out.add(pts, _QUAD, edge_uv, _shade(ox, oy, 0), bd.texture)
            out.add(pts[::-1].copy(), _QUAD, edge_uv, _shade(-ox, -oy, 0), bd.texture)
    return out


def wall_front(outer: F64, front: tuple[float, float]) -> tuple[F64, F64, F64, float] | None:
    """(start, unit along, unit outward normal, length) of the wall of a
    counter-clockwise ring that faces ``front`` best (long walls preferred)."""
    f = np.asarray(front, dtype=np.float64)
    best: tuple[float, int] | None = None
    n = len(outer)
    for k in range(n):
        a, b = outer[k], outer[(k + 1) % n]
        length = float(np.hypot(*(b - a)))
        if length < 2.0:
            continue
        normal = np.array([b[1] - a[1], -(b[0] - a[0])]) / length
        dot = float(normal @ f)
        if dot < 0.5:
            continue
        score = dot * math.sqrt(length)
        if best is None or score > best[0]:
            best = (score, k)
    if best is None:
        return None
    k = best[1]
    a, b = outer[k].astype(np.float64), outer[(k + 1) % n].astype(np.float64)
    length = float(np.hypot(*(b - a)))
    along = (b - a) / length
    normal = np.array([along[1], -along[0]])
    return a, along, normal, length


BIG_STORE_SHOPS = frozenset(
    {"supermarket", "department_store", "doityourself", "hardware", "wholesale", "general"}
)
"""``shop`` values of a big store itself (its name goes on its big board)."""
BIG_STORE_CATEGORIES = frozenset(
    {
        "supermarket",
        "department_store",
        "discount_store",
        "home_improvement_store",
        "grocery_store",
        "warehouse_club",
        "wholesale_store",
    }
)
"""Overture categories of a big store itself."""


def _big_store(tags: Sequence[tuple[str, str]]) -> bool:
    """Whether a place is a big store itself (by its shop tag or Overture category)."""
    for k, v in tags:
        if k == "shop" and v in BIG_STORE_SHOPS:
            return True
        if k in ("overture:primary", "overture:category") and v in BIG_STORE_CATEGORIES:
            return True
    return False


def wall_at(outer: F64, xy: tuple[float, float]) -> tuple[F64, F64, F64, float] | None:
    """(start, unit along, unit outward normal, length) of the wall of a
    counter-clockwise ring nearest the point ``xy`` (a store's entrance)."""
    p = np.asarray(xy, dtype=np.float64)
    best: tuple[float, int] | None = None
    n = len(outer)
    for k in range(n):
        a, b = outer[k].astype(np.float64), outer[(k + 1) % n].astype(np.float64)
        length = float(np.hypot(*(b - a)))
        if length < 2.0:
            continue
        t = float(np.clip((p - a) @ (b - a) / (length * length), 0.0, 1.0))
        dist = float(np.hypot(*(a + (b - a) * t - p)))
        if best is None or dist < best[0] - 1e-9:
            best = (dist, k)
    if best is None:
        return None
    k = best[1]
    a, b = outer[k].astype(np.float64), outer[(k + 1) % n].astype(np.float64)
    length = float(np.hypot(*(b - a)))
    along = (b - a) / length
    normal = np.array([along[1], -along[0]])
    return a, along, normal, length


# --------------------------------------------------------------------------------------
# The plan
# --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class SignSite:
    """What the build knows about a building that may carry signs."""

    building: str
    outer: F64
    cls: str
    area_m2: float
    levels: float
    tile: int
    floor_z: float
    band_top_z: float
    """Top of the ground-floor band (the eave for one storey)."""
    eave_z: float
    front: tuple[float, float]
    highway: str
    door_xy: tuple[float, float] | None = None
    name: str | None = None
    """The building's own name in the map data (its big board goes to the place of that
    name, docs/spikes/47)."""
    portal: tuple[float, float, float, float] | None = None
    """A big store's raised section over its main entrance (bottom and top of its face
    above the roof, how far it stands proud of the wall, its width): the store's boards
    go on the wall of that entrance, its big board on the section's face
    (docs/spikes/99)."""
    canopies: tuple[CanopyRun, ...] = ()
    """The canopies drawn along the building's walls: a board on such a stretch goes
    above the slab (docs/spikes/102)."""
    faces: tuple[WallFace, ...] | None = None
    """Set when a stock model is drawn in the building's place (docs/spikes/102): the
    model's flat wall faces in world coordinates, in the order they are tried. ``outer``
    is then the model's footprint and ``floor_z`` its floor; the boards hang on these
    faces only (none when the tuple is empty)."""
    max_boards: int = 1
    """The most boards on ``faces``."""


CANOPY_WALL_M = 1.0
"""A canopy run lies on a wall when its line is this close to the wall's (the drawn
outline is the mapped one simplified a little)."""


def canopy_over(
    canopies: Sequence[CanopyRun],
    a: F64,
    along: F64,
    normal: F64,
    t: float,
    width: float,
) -> tuple[float, float, float] | None:
    """(slab top, wall top, face offset) over the stretch of the wall (start ``a``, unit
    ``along``, outward ``normal``) from ``t - width / 2`` to ``t + width / 2``, or None
    when no canopy covers any of it: the highest slab top and the lowest wall top of
    the runs there, and how far the proudest wall face (a raised section) stands out."""
    lo, hi = t - width / 2.0, t + width / 2.0
    found: tuple[float, float, float] | None = None
    for run in canopies:
        d = np.array([run.dx, run.dy])
        if float(d @ along) < 0.98:
            continue
        start = np.array([run.ax, run.ay]) - a
        if abs(float(start @ normal)) > CANOPY_WALL_M:
            continue
        s0 = float(start @ along) + run.t0
        s1 = float(start @ along) + run.t1
        if min(hi, s1) - max(lo, s0) <= 1e-6:
            continue
        if found is None:
            found = (run.top, run.wall_top, run.face_out)
        else:
            found = (
                max(found[0], run.top),
                min(found[1], run.wall_top),
                max(found[2], run.face_out),
            )
    return found


def above_canopy(
    slab_top: float, wall_top: float, height: float, bottom: float, min_height: float
) -> tuple[float, float] | None:
    """(centre height, board height) of a board moved above a canopy, or None when it
    clears the slab where it is (``bottom``: the board's bottom as placed). The board's
    top goes ``SIGN_TOP_GAP_M`` under the wall's top, where the most of it shows over
    the slab's edge; a board taller than the wall above the slab is made smaller, down
    to ``min_height``, and then stands with its bottom at the clearance."""
    low = slab_top + SIGN_OVER_CANOPY_M
    if bottom >= low - 1e-6:
        return None
    high = wall_top - SIGN_TOP_GAP_M
    room = high - low
    if height > room:
        height = max(room, min_height)
    z = high - height / 2.0 if height <= room + 1e-9 else low + height / 2.0
    return z, height


def _ring_distance(outer: F64, x: float, y: float) -> float:
    """Distance from a point to the nearest side of a ring."""
    ring = np.asarray(outer, dtype=np.float64)
    q = np.roll(ring, -1, axis=0)
    ab = q - ring
    t = np.clip(
        ((x - ring[:, 0]) * ab[:, 0] + (y - ring[:, 1]) * ab[:, 1])
        / np.maximum((ab * ab).sum(axis=1), 1e-12),
        0.0,
        1.0,
    )
    return float(np.hypot(ring[:, 0] + ab[:, 0] * t - x, ring[:, 1] + ab[:, 1] * t - y).min())


@dataclass(frozen=True)
class PlacedSign:
    place: str
    building: str
    name: str
    shown: str
    kind: str
    style: str
    fit: str
    big: bool
    projecting: bool
    tile: int
    board: Board


@dataclass(frozen=True, eq=False)
class SignTile:
    tile: int
    atlas: U8
    """RGBA, ``ATLAS_W`` wide."""
    signs: tuple[PlacedSign, ...]


@dataclass(frozen=True, eq=False)
class SignPlan:
    tiles: Mapping[int, SignTile]
    left_out: Mapping[str, int]
    candidates: int
    by_kind: Mapping[str, int]
    by_fit: Mapping[str, int]
    scripts: Mapping[str, int]
    """Placed names by the first script seen in them (``Latin``, ``Cyrillic``, ...)."""
    names_from: Mapping[str, int] = field(default_factory=dict)
    """Candidates whose mapped name no bundled font draws, by what stood in
    (``name:en``, ``int_name``, ``name:<lang>``, ``romanized``; spike 40)."""

    @property
    def signs(self) -> tuple[PlacedSign, ...]:
        return tuple(s for t in sorted(self.tiles) for s in self.tiles[t].signs)

    def cost(self) -> dict[str, float]:
        """Atlases, their pixels and their size as DXT1 with mipmaps (bytes)."""
        px = sum(int(t.atlas.shape[0]) * int(t.atlas.shape[1]) for t in self.tiles.values())
        return {
            "atlases": len(self.tiles),
            "pixels": px,
            "dxt1_bytes": round(px / 2 * 4 / 3),
            "boards": len(self.signs),
        }


def _hash(*parts: str) -> int:
    return int.from_bytes(hashlib.sha256("\x1f".join(parts).encode()).digest()[:8], "big")


def _script(text: str) -> str:
    import unicodedata

    for ch in text:
        if ch.isalpha():
            name = unicodedata.name(ch, "")
            return name.split(" ")[0].title() if name else "Unknown"
    return "None"


@dataclass(frozen=True)
class NamedPlace:
    id: str
    name: str
    x: float
    y: float
    tags: tuple[tuple[str, str], ...]
    confidence: float | None = None


def plan_signs(
    places: Sequence[NamedPlace],
    sites: Sequence[SignSite],
    building_of: Mapping[str, str],
    rules: SignRules,
    fonts: FontSet,
    *,
    skip_buildings: frozenset[str] = frozenset(),
    texture: str = "saesign",
    skip_places: frozenset[str] = frozenset(),
    reserved: Mapping[str, tuple[float, float]] | None = None,
    edits: Any = None,
) -> SignPlan:
    """Signs for ``places`` (see the module docstring). ``building_of``: place ID ->
    the building it stands in (the caller's point-in-footprint test); ``sites``: the
    buildings that may carry signs; ``skip_buildings``: buildings whose front is a
    business front already (service picks); ``skip_places``: places whose board is a
    business front in a large building that keeps its other tenants' boards;
    ``reserved``: building -> (position along the street wall, width) of that front's
    fascia, which the tenants' slots leave free (docs/spikes/35); ``edits``: the hand
    edits of the boards (``saearth.generate.sign_edits.SignEdits``): removed boards,
    text, size and position set by hand, boards added on buildings."""
    res_map: Mapping[str, tuple[float, float]] = reserved or {}
    by_id = {s.building: s for s in sites}
    removed: frozenset[str] = edits.removed if edits is not None else frozenset()
    hand: Mapping[str, Mapping[str, Any]] = edits.props if edits is not None else {}
    if edits is not None and edits.added:
        from saearth.generate.sign_edits import KINDS

        places = list(places)
        building_of = dict(building_of)
        for pid, (bid, props) in sorted(edits.added.items()):
            site = by_id.get(bid)
            if site is None:
                continue
            cx, cy = (float(v) for v in np.asarray(site.outer).mean(axis=0))
            akind = str(props.get("kind", "shop"))
            places.append(
                NamedPlace(pid, str(props["text"]), cx, cy, KINDS.get(akind, KINDS["shop"]))
            )
            building_of[pid] = bid
            hand = {**hand, pid: props}
    left: dict[str, int] = {}

    def drop(why: str) -> None:
        left[why] = left.get(why, 0) + 1

    can_draw = font_can_draw(fonts)
    names_from: dict[str, int] = {}

    cands: list[tuple[tuple[int, int, int, str], NamedPlace, SignSite, str, str]] = []
    seen_names: set[tuple[str, str]] = set()
    # Per building: (source, name) of the places kept so far, for one business spelled
    # two ways in two sources.
    kept_names: dict[str, list[tuple[str, str]]] = {}
    added_ids: frozenset[str] = (
        frozenset(edits.added) if edits is not None and edits.added else frozenset()
    )
    # OpenStreetMap first: where both sources name a place in one building, its
    # spelling wins.
    for p in sorted(places, key=lambda q: (not q.id.startswith("osm:"), q.id)):
        if p.id in removed:
            drop("removed by hand")
            continue
        kind = rules.kind_of(p.tags)
        if kind is None:
            continue
        if p.confidence is not None and p.confidence < rules.min_confidence:
            drop("low source confidence")
            continue
        typed = hand.get(p.id, {}).get("text")
        name, source = sign_name(str(typed) if typed else p.name, dict(p.tags), can_draw)
        if name is None:
            drop("no font for the script" if source != "no name" else "no printable name")
            continue
        if source != "name":
            names_from[source] = names_from.get(source, 0) + 1
        bid = building_of.get(p.id)
        if bid is None:
            drop("not in a building")
            continue
        key = (bid, name.casefold())
        if key in seen_names:
            drop("same name twice in a building")
            continue
        source = _source(p.id)
        if (
            not typed
            and p.id not in added_ids
            and any(
                src != source and _digits(n) == _digits(name) and same_business(n, name)
                for src, n in kept_names.get(bid, ())
            )
        ):
            drop("same business in two data sources")
            continue
        seen_names.add(key)
        kept_names.setdefault(bid, []).append((source, name))
        if bid in skip_buildings or p.id in skip_places:
            drop("service pick (business front)")
            continue
        site = by_id.get(bid)
        if site is None:
            drop("building without a street front or not drawn")
            continue
        big = (
            site.faces is None and site.area_m2 >= rules.big_area and site.cls in rules.big_classes
        )
        rank = (
            0
            if big
            else 1
            if site.highway in rules.main_roads
            else (2 if site.cls in rules.downtown_classes else 3)
        )
        # The building's own name first: on a large building it takes the big board;
        # then, in a big store with no name of its own, the store itself (a
        # supermarket or department store, not a kiosk or a tenant; docs/spikes/99).
        own = 0 if _same_name(name, site.name) else (1 if _big_store(p.tags) else 2)
        cands.append(((rank, own, _hash(p.id) % 1_000_003, p.id), p, site, kind, name))
    cands.sort(key=lambda c: c[0])
    # One building may hold several places: they share its front in slots (the big
    # board goes to the first, most prominent, place only).
    per_building: dict[str, list[tuple[NamedPlace, str, str, bool]]] = {}
    order: list[str] = []
    taken = 0
    for (rank, _, _, _), p, site, kind, name in cands:
        if taken >= rules.max_signs:
            drop("over the map cap")
            continue
        lst = per_building.setdefault(site.building, [])
        if not lst:
            order.append(site.building)
        big = rank == 0 and not lst
        size = hand.get(p.id, {}).get("size")
        if size is not None and site.faces is None:
            big = size == "big" and not any(it[3] for it in lst)
        lst.append((p, kind, name, big))
        taken += 1
    tile_boards: dict[int, list[tuple[PlacedSign, U8]]] = {}
    tile_slots: dict[int, int] = {}

    def hang(
        p: NamedPlace,
        site: SignSite,
        kind: str,
        name: str,
        style: BoardStyle,
        board: Board,
        big: bool,
        picture_px: tuple[int, int],
    ) -> bool:
        """Draw the board's picture and put it on its tile, under the tile's cap."""
        pw, ph = picture_px
        fit = fit_name(name, fonts, pw / ph)
        if fit is None:
            drop("no font has the characters")
            return False
        if tile_slots.get(site.tile, 0) + (4 if big else 1) > rules.per_tile:
            drop("over the tile cap")
            return False
        tile_slots[site.tile] = tile_slots.get(site.tile, 0) + (4 if big else 1)
        picture = draw_board(fit, style, fonts, pw, ph)
        ps = PlacedSign(
            p.id,
            site.building,
            name,
            fit.shown,
            kind,
            style.name,
            fit.how,
            big,
            board.projecting,
            site.tile,
            board,
        )
        tile_boards.setdefault(site.tile, []).append((ps, picture))
        return True

    for bid in order:
        site = by_id[bid]
        items = per_building[bid]
        if site.faces is not None:
            # A stock model stands in the building's place: the boards hang on the
            # model's own walls, never on the outline that is not drawn.
            on_face: dict[int, list[tuple[float, float, float, float]]] = {}
            hung = 0
            for p, kind, name, _big in items:
                if hung >= site.max_boards:
                    drop("stock building: boards full")
                    continue
                styles = rules.kinds.get(kind) or tuple(sorted(rules.styles))
                style = rules.styles[styles[_hash(p.id, "style") % len(styles)]]
                spot: tuple[int, float, float, float] | None = None
                # A face without a board first, then beside the boards already hung.
                tries = [k for k in range(len(site.faces)) if k not in on_face]
                tries += [k for k in range(len(site.faces)) if k in on_face]
                for share in MODEL_BOARD_WIDTHS:
                    width = rules.board_w * share
                    height = width / 4.0
                    for k in tries:
                        face = site.faces[k]
                        want = (
                            face.along_of(site.door_xy)
                            if site.door_xy is not None
                            else face.length / 2.0
                        )
                        found = face.fit(
                            width,
                            height,
                            low_z=site.floor_z + MIN_BOTTOM_M,
                            prefer_t=min(max(want, 0.0), face.length),
                            prefer_z=site.floor_z + MODEL_BOARD_Z_M,
                            taken=on_face.get(k, ()),
                        )
                        if found is None:
                            continue
                        wx, wy = face.point(found[0], MODEL_BOARD_GAP_M + DEPTH_M)
                        if _ring_distance(site.outer, wx, wy) > MODEL_RING_MAX_M - 0.01:
                            continue  # an inner wall, set back from the footprint
                        spot = (k, found[0], found[1], width)
                        break
                    if spot is not None:
                        break
                if spot is None:
                    drop("no flat wall on the stock building")
                    continue
                k, t, z, width = spot
                height = width / 4.0
                face = site.faces[k]
                cx, cy = face.point(t, MODEL_BOARD_GAP_M + DEPTH_M)
                board = Board(
                    (float(cx), float(cy), float(z)),
                    (float(face.normal[0]), float(face.normal[1])),
                    width,
                    height,
                    texture,
                    (0, 0, 0, 0),
                    (0, 0),
                )
                if hang(p, site, kind, name, style, board, False, (SLOT_W, SLOT_H)):
                    hung += 1
                    on_face.setdefault(k, []).append(
                        (t - width / 2.0, t + width / 2.0, z - height / 2.0, z + height / 2.0)
                    )
            continue
        wall = (
            wall_at(site.outer, site.door_xy)
            if site.portal is not None and site.door_xy is not None
            else wall_front(site.outer, site.front)
        )
        if wall is None:
            for _ in items:
                drop("no wall faces the street")
            continue
        a, along, normal, length = wall
        big_site = site.area_m2 >= rules.big_area and site.cls in rules.big_classes
        # A wall holds no more boards than fit at the plain board's width: the least
        # prominent places are left out rather than every board shrunk (docs/spikes/47).
        min_slot = rules.board_w / SLOT_FILL
        while len(items) > 1 and (
            min(sl for _, sl in wall_slots(length, len(items), res_map.get(bid))) < min_slot - 1e-9
        ):
            items = items[:-1]
            drop("front full")
        # Places along the wall in the order they stand.
        items = sorted(items, key=lambda it: float((np.array([it[0].x, it[0].y]) - a) @ along))
        k = len(items)
        wslots = wall_slots(length, k, res_map.get(bid))
        for i, (p, kind, name, big) in enumerate(items):
            slot_t, slot_len = wslots[i]
            styles = rules.kinds.get(kind) or tuple(sorted(rules.styles))
            style = rules.styles[styles[_hash(p.id, "style") % len(styles)]]
            on_portal = big and site.portal is not None and site.door_xy is not None
            if on_portal:
                assert site.portal is not None
                p_low, p_top, _, p_w = site.portal
                width = min(rules.big_w, 0.6 * length, p_w - 1.0, 4.0 * (p_top - p_low - 0.5))
                height = width / 4.0
                pw, ph = 2 * SLOT_W, 2 * SLOT_H
            elif big:
                width = min(rules.big_w, 0.6 * length)
                height = width / 4.0
                pw, ph = 2 * SLOT_W, 2 * SLOT_H
            elif big_site:
                # A tenant of a large store or centre: its board sized to its share of
                # the wall, between the plain board and the big one (docs/spikes/38).
                width = min(max(rules.board_w, TENANT_SHARE * slot_len), 0.5 * rules.big_w)
                width = min(width, SLOT_FILL * slot_len)
                height = width / 4.0
                pw, ph = SLOT_W, SLOT_H
            else:
                width = min(rules.board_w, SLOT_FILL * slot_len)
                height = width / 4.0
                pw, ph = SLOT_W, SLOT_H
            if width < 1.2:
                drop("front too narrow")
                continue
            if on_portal and site.door_xy is not None:
                # Over the main door, on the raised section above the roof: no fascia
                # stretch of the wall is in its way (docs/spikes/99).
                t = float((np.array(site.door_xy) - a) @ along)
            elif k == 1 and site.door_xy is not None and bid not in res_map:
                t = float((np.array(site.door_xy) - a) @ along)
            else:
                t = slot_t
            along_m = hand.get(p.id, {}).get("along_m")
            if along_m is not None:
                t = float(along_m)
            t = min(max(t, width / 2.0 + 0.2), length - width / 2.0 - 0.2)
            if length < width + 0.4:
                t = length / 2.0
            downtown = site.cls in rules.downtown_classes and site.levels >= 2.0
            projecting = (
                not big and downtown and (_hash(p.id, "project") % 1000) / 1000.0 < rules.projecting
            )
            if projecting:
                width = min(width, 1.8)
                height = width / 4.0
                z = site.band_top_z + 0.6 + height / 2.0
                if z + height / 2.0 > site.eave_z - 0.2:
                    projecting = False
            if not projecting:
                # Between the door clearance and the top of the shopfront band; a
                # board that does not fit there is made smaller, down to MIN_BOARD_H,
                # else it stands on the eave (a low building, a big box store).
                top = min(site.band_top_z, site.eave_z) - TOP_GAP_M
                room = top - (site.floor_z + MIN_BOTTOM_M)
                upper = site.eave_z - TOP_GAP_M - (site.band_top_z + TOP_GAP_M)
                if big and height > room and height <= upper:
                    # The big board of a tall building goes high on the wall above the
                    # ground-floor band at full size, not shrunk into it (docs/spikes/47).
                    z = site.eave_z - TOP_GAP_M - height / 2.0
                else:
                    if height > room and room >= MIN_BOARD_H:
                        height = room
                        width = height * 4.0
                    z = top - height / 2.0 if height <= room else site.eave_z - 0.2 + height / 2.0
            if on_portal and site.portal is not None:
                # Centred on the raised section's face above the roof (docs/spikes/99).
                z = (site.portal[0] + site.portal[1]) / 2.0
            face_out = 0.0
            if site.canopies and not projecting and not on_portal:
                # Above a canopy on this stretch of the wall, not under or in its slab
                # (docs/spikes/102).
                over = canopy_over(site.canopies, a, along, normal, t, width)
                moved = (
                    above_canopy(over[0], over[1], height, z - height / 2.0, MIN_BOARD_H)
                    if over is not None
                    else None
                )
                if over is not None and moved is not None:
                    z, new_h = moved
                    if new_h < height:
                        height = new_h
                        width = height * 4.0
                    face_out = over[2]
            height_m = hand.get(p.id, {}).get("height_m")
            if height_m is not None and not projecting:
                z = site.floor_z + float(height_m)
            base = a + along * t
            if projecting:
                # The board stands out from the wall (its width along the wall's
                # normal) and faces along the street both ways.
                c = base + normal * (PROJECT_ARM_M + width / 2.0)
                board_out = (float(along[0]), float(along[1]))
                centre = (float(c[0]), float(c[1]), float(z))
            else:
                proud = site.portal[2] if on_portal and site.portal is not None else face_out
                c = base + normal * (proud + OFFSET_M + DEPTH_M)
                board_out = (float(normal[0]), float(normal[1]))
                centre = (float(c[0]), float(c[1]), float(z))
            hang(
                p,
                site,
                kind,
                name,
                style,
                Board(centre, board_out, width, height, texture, (0, 0, 0, 0), (0, 0), projecting),
                big,
                (pw, ph),
            )
    tiles: dict[int, SignTile] = {}
    for tile in sorted(tile_boards):
        entries = tile_boards[tile]
        slots, h = pack_atlas([(pic.shape[1], pic.shape[0]) for _, pic in entries])
        atlas = np.zeros((h, 512, 4), dtype=np.uint8)
        atlas[..., 3] = 255
        placed: list[PlacedSign] = []
        for (ps, pic), slot in zip(entries, slots, strict=True):
            if slot is None:
                drop("atlas full")
                continue
            atlas[slot.y : slot.y + slot.h, slot.x : slot.x + slot.w] = pic
            placed.append(_with_uv(ps, slot, 512, h))
        if placed:
            tiles[tile] = SignTile(tile, atlas, tuple(placed))
    by_kind: dict[str, int] = {}
    by_fit: dict[str, int] = {}
    scripts: dict[str, int] = {}
    for st in tiles.values():
        for s in st.signs:
            by_kind[s.kind] = by_kind.get(s.kind, 0) + 1
            by_fit[s.fit] = by_fit.get(s.fit, 0) + 1
            sc = _script(s.shown)
            scripts[sc] = scripts.get(sc, 0) + 1
    return SignPlan(
        tiles,
        dict(sorted(left.items())),
        len(cands),
        dict(sorted(by_kind.items())),
        dict(sorted(by_fit.items())),
        dict(sorted(scripts.items())),
        dict(sorted(names_from.items())),
    )


SLOT_FILL = 0.85
"""A board spans at most this share of its slot of the wall."""


def same_business(a: str, b: str) -> bool:
    """Whether two names are one business under two spellings: equal letters and
    digits, one inside the other, or nearly equal (two sources often differ by a
    letter)."""
    import difflib

    x = "".join(ch for ch in str(a).casefold() if ch.isalnum())
    y = "".join(ch for ch in str(b).casefold() if ch.isalnum())
    if not x or not y:
        return False
    if x == y or (min(len(x), len(y)) >= 4 and (x in y or y in x)):
        return True
    return difflib.SequenceMatcher(None, x, y, autojunk=False).ratio() >= 0.85


def _digits(name: str) -> str:
    return "".join(ch for ch in name if ch.isdigit())


def _source(place_id: str) -> str:
    """The data source of a place ID (``osm``, ``gers``, ...): its prefix."""
    return place_id.split(":", 1)[0]


def _same_name(place: str, building: str | None) -> bool:
    """A place's name is the building's own name: equal ignoring case, or one contains
    the other (``UPMC Example`` in ``UPMC Example Hospital``), at least 4 letters."""
    if not building:
        return False
    a, b = place.casefold().strip(), building.casefold().strip()
    if len(a) < 4 or len(b) < 4:
        return False
    return a == b or a in b or b in a


TENANT_SHARE = 0.4
"""Own choice: a tenant's board on a large store or centre spans this share of its slot
of the wall (within the plain and the big board's widths)."""


def wall_slots(
    length: float, k: int, reserved: tuple[float, float] | None = None, gap: float = 0.4
) -> list[tuple[float, float]]:
    """(centre along the wall, slot length) of ``k`` equal slots on a wall ``length``
    long, leaving ``reserved`` (centre, width) plus ``gap`` either side free."""
    if reserved is None:
        s = length / k
        return [(s * (i + 0.5), s) for i in range(k)]
    c, w = reserved
    parts = [(0.0, max(c - w / 2 - gap, 0.0)), (min(c + w / 2 + gap, length), length)]
    parts = [(a, b) for a, b in parts if b - a > 1e-6]
    avail = sum(b - a for a, b in parts)
    if avail <= 1e-6:
        return [(length / 2, 0.0)] * k
    s = avail / k
    out = []
    for i in range(k):
        u = s * (i + 0.5)
        for a, b in parts:
            if u <= b - a + 1e-9:
                t = a + u
                # Keep the whole slot on this stretch of wall.
                t = min(max(t, a + min(s, b - a) / 2), b - min(s, b - a) / 2)
                out.append((t, min(s, b - a)))
                break
            u -= b - a
    return out


def _with_uv(ps: PlacedSign, slot: AtlasSlot, w: int, h: int) -> PlacedSign:
    half_u, half_v = 0.5 / w, 0.5 / h
    uv = (
        slot.x / w + half_u,
        slot.y / h + half_v,
        (slot.x + slot.w) / w - half_u,
        (slot.y + slot.h) / h - half_v,
    )
    # Edge colour: a pixel just inside the board's corner (its border or board colour).
    edge = ((slot.x + 1.5) / w, (slot.y + 1.5) / h)
    b = ps.board
    board = Board(b.centre, b.out, b.width, b.height, b.texture, uv, edge, b.projecting, b.depth)
    return PlacedSign(
        ps.place,
        ps.building,
        ps.name,
        ps.shown,
        ps.kind,
        ps.style,
        ps.fit,
        ps.big,
        ps.projecting,
        ps.tile,
        board,
    )
