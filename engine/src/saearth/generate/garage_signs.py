"""What a drive-in garage says it is: the stock sign of its kind and the business's name.

Every drive-in garage of a garage service (Pay 'n' Spray, the three mod-garage kinds)
carries two things, however it is made (the stock set, the bay built onto the side of
the business, the box on its forecourt built as a bay):

- **The stock sign of its service and kind.** The garage line's ``sign=`` names a
  stock look of ``data/textures/stock-looks.txt`` (data, not code): the game's own
  picture, read from the user's install at build time. It stands on the front edge of
  the roof, centred over the door, the look's ``metres`` wide and ``height`` high where
  the front is wide enough, else narrower down to ``MIN_SIGN_SHARE`` of that, else it
  is left out and the note says so. A stock set whose own models already draw the
  sign's texture (the stock Pay 'n' Spray shed draws its sign) takes no second one; a
  line without ``sign=`` has none (``data/services/stock-doors.txt`` says why).
- **The business's own name.** The pick's place name, cleaned by
  ``signtext.sign_name`` and drawn by ``signboards`` in a style of the preset's sign
  rules, as every name board is: a 4 : 1 board on the front wall, never where the
  garage's own door covers it at any point of its travel (``DoorSweep``: the game
  swings a door up and over, and fully open it is a canopy over the apron just under
  the top of the opening, so the wall right over the opening is hidden from the
  street). Over the opening above what the door covers, else beside the opening
  (``name_board``); a bay the tool builds whose front has room for neither is built
  with a taller front (``garagepads.name_lintel``); else no board and the note says
  how much wall there is. A stock set hangs its business's board on its own walls by
  the name boards' own rule (``signs.SignSite.faces``), on wall its door does not
  cover (``face_clear_of_door``); a set that stands for no mapped building (its
  business is a point on an empty lot) has no site there, so its board is hung here
  by that same rule on the set's measured walls (``wall_name_board``).

Both are drawn only (no collision): a picture on the side seen from the street, a dark
back. Geometry only; the garage writer (``build.glue.garagepads``) writes the files.
"""

from __future__ import annotations

import dataclasses
import hashlib
import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

import numpy as np
from numpy.typing import NDArray

from saearth.writers.mesh import Material, TriMesh

__all__ = [
    "BRAND_PREFIX",
    "EYE_M",
    "MIN_NAME_H_M",
    "MIN_SIGN_SHARE",
    "NAME_PREFIX",
    "VIEW_M",
    "DoorSweep",
    "GarageFront",
    "GarageSign",
    "NamePicture",
    "SignLook",
    "board_box",
    "board_mesh",
    "brand_sign",
    "door_cover",
    "face_clear_of_door",
    "front_cover",
    "model_door_sweep",
    "name_board",
    "over_door_low",
    "overlaps",
    "set_front",
    "set_shows",
    "sign_look",
    "wall_name_board",
]

BRAND_PREFIX = "saegn_"
NAME_PREFIX = "saegm_"
"""Model names: the stock sign's and the name board's, then a hash of the garage."""
SIGN_OUT_M = 0.06
"""A sign or board stands this far in front of the wall or roof edge it is on."""
BACK_OUT_M = 0.01
"""Its dark back this far in front of it (no shimmer against the wall)."""
BACK_RGB = (58, 58, 60)
"""The back of a sign: the picture darkened to this (vertex colour), a plain dark
board whatever the picture is."""
SIGN_EDGE_M = 0.2
"""Kept free at each end of the front a sign stands on."""
MIN_SIGN_SHARE = 0.6
"""A stock sign is drawn no narrower than this share of its look's width: narrower, it
no longer reads from the street, and it is left out (the note says so)."""
NAME_ASPECT = 4.0
"""A name board is four times as wide as high (``signboards.SLOT_W`` x ``SLOT_H``)."""
NAME_GAP_M = 0.05
"""Kept free under and over a name board on the wall over the door."""
NAME_MAX_H_M = 0.8
"""Own choice: a name board over a door is no higher than a plain wall board."""
MIN_NAME_H_M = 0.55
"""The smallest name board (``signs.MIN_BOARD_H``)."""


def _short(key: str) -> str:
    return hashlib.sha256(key.encode("utf-8")).hexdigest()[:10]


@dataclass(frozen=True)
class SignLook:
    """The stock sign of a garage line: its look (``stock-looks.txt``), the stock
    texture that look reads, and its size in metres (``metres`` x ``height``)."""

    look: str
    texture: str
    width: float
    height: float

    @property
    def build_texture(self) -> str:
        """The name the picture takes in the garage texture file."""
        return ("sae_gs_" + self.look.removeprefix("sign_"))[:31]


def sign_look(rule: Any, looks: Mapping[str, Any]) -> SignLook | None:
    """The stock sign of a garage line (``GarageRule.sign``) from the look table, or
    None when the line names none or the look is not in the table."""
    name = getattr(rule, "sign", None)
    if not name or name not in looks:
        return None
    spec = looks[name]
    height = float(spec.height_m)
    return SignLook(name, str(spec.texture), float(spec.metres), height)


def set_shows(textures: Sequence[str], look: SignLook) -> bool:
    """Whether a stock set's own models already draw the sign's texture."""
    return look.texture.lower() in {t.lower() for t in textures}


@dataclass(frozen=True)
class GarageFront:
    """The street side of a drive-in garage, in game coordinates: ``centre`` the middle
    of its opening on the front plane, ``out`` the unit direction out of the door,
    ``width`` the length of front a sign may span (centred on the opening), ``top_z``
    the top of the roof at the front, ``head_z`` the top of the opening (None: no wall
    over it, an open front)."""

    key: str
    centre: tuple[float, float]
    out: tuple[float, float]
    width: float
    top_z: float
    head_z: float | None = None
    floor_z: float | None = None
    """The garage's floor at the front (None: not known; a board beside the opening
    needs it)."""


# --------------------------------------------------------------------------------------
# The garage's own door: where it goes as it opens, and what of the front it covers
# --------------------------------------------------------------------------------------

DOOR_LIFT_SHARE = 0.48
DOOR_LIFT_LESS_M = 0.1
"""How the game moves a garage door whose garage opens it up and over (garage line flag
1, every garage the tool writes: ``CObject::ProcessGarageDoorBehaviour``, 0x44A4D0):
it lifts the door's origin by ``DOOR_LIFT_SHARE`` x (the height of its collision box -
``DOOR_LIFT_LESS_M``) x the door's position (0 shut, 1 open) and turns the door about
its own Y axis through its origin by 90 degrees x that position, its top towards its
own +X (``CGarage::BuildRotatedDoorMatrix``, 0x4479F0). Fully open, the door is a
level slab: its top half inside the garage, its bottom half a canopy out over the
apron, just under the top of the opening."""
SWEEP_STEPS = 18
"""The door's travel is sampled at this many steps (5 degrees each); between two
samples a corner strays from the chord by under 2 mm."""
SWEEP_PAD_M = 0.05
"""Kept free round what the door covers."""
EYE_M = 1.6
VIEW_M = 8.0
"""Own choices: the street reader a board must be readable for, ``EYE_M`` above the
garage floor and ``VIEW_M`` out from the wall, looking straight at it (a person at the
street end of an apron of 2 to 6 m; a driver's camera sits higher and sees more)."""


@dataclass(frozen=True)
class DoorSweep:
    """A garage door that the game opens up and over: its origin where it stands shut
    (x, y, z), ``into`` the horizontal unit direction of its own +X (its top tips that
    way as it opens) and ``box`` its collision box in its own frame (x0, y0, z0, x1, y1,
    z1: a slab across its own Y)."""

    origin: tuple[float, float, float]
    into: tuple[float, float]
    box: tuple[float, float, float, float, float, float]

    def points(self, steps: int = SWEEP_STEPS) -> NDArray[np.float64]:
        """The corners of the door's box at every sampled step of its travel, shut to
        open ((steps + 1) x 8, 3): the swept volume is their hull, step to step."""
        x0, y0, z0, x1, y1, z1 = self.box
        ix, iy = self.into
        fx, fy = -iy, ix  # its own Y: up x own X
        lift = DOOR_LIFT_SHARE * (z1 - z0 - DOOR_LIFT_LESS_M)
        ox, oy, oz = self.origin
        out = []
        for k in range(steps + 1):
            pos = k / steps
            a = pos * math.pi / 2.0
            c, s = math.cos(a), math.sin(a)
            for x in (x0, x1):
                for y in (y0, y1):
                    for z in (z0, z1):
                        # own X -> cos a * into - sin a * up; own Z -> sin a * into + cos a * up
                        h = x * c + z * s
                        out.append(
                            (
                                ox + ix * h + fx * y,
                                oy + iy * h + fy * y,
                                oz + lift * pos - x * s + z * c,
                            )
                        )
        return np.asarray(out, dtype=np.float64)


def door_cover(
    sweep: DoorSweep | None,
    origin: tuple[float, float],
    along: tuple[float, float],
    normal: tuple[float, float],
    eye_z: float,
    view_m: float = VIEW_M,
) -> tuple[float, float, float, float] | None:
    """The part of a wall that the door covers at some point of its travel, as (t0, t1,
    z0, z1): ``t`` metres along ``along`` from ``origin`` on the wall plane, ``z``
    heights. ``normal`` looks out of the wall. Whatever of the swept door stands in
    front of the wall (or in it) covers the wall behind it from the street reader
    (``EYE_M``, here ``eye_z``, and ``view_m`` out, looking straight at the wall) and
    from straight ahead: the box of both shadows, grown by ``SWEEP_PAD_M``. None when
    the door never comes in front of the wall."""
    if sweep is None:
        return None
    pts = sweep.points()
    rx, ry = pts[:, 0] - origin[0], pts[:, 1] - origin[1]
    d = rx * normal[0] + ry * normal[1]
    t = rx * along[0] + ry * along[1]
    z = pts[:, 2]
    near = (d > -1e-6) & (d < view_m - 0.5)
    if not near.any():
        return None
    d, t, z = d[near], t[near], z[near]
    seen = eye_z + (z - eye_z) * view_m / (view_m - d)
    pad = SWEEP_PAD_M
    return (
        round(float(t.min()) - pad, 4),
        round(float(t.max()) + pad, 4),
        round(float(min(z.min(), seen.min())) - pad, 4),
        round(float(max(z.max(), seen.max())) + pad, 4),
    )


def front_cover(
    front: GarageFront, sweep: DoorSweep | None, eye_z: float
) -> tuple[float, float, float, float] | None:
    """``door_cover`` on a garage's front wall: ``t`` from the middle of its opening
    towards the reader's right (as ``board_mesh`` lays a board out)."""
    ox, oy = front.out
    return door_cover(sweep, front.centre, (-oy, ox), front.out, eye_z)


def model_door_sweep(
    x: float,
    y: float,
    z: float,
    heading_deg: float,
    box: Sequence[float] | None,
) -> DoorSweep | None:
    """The sweep of a door model placed at (x, y, z), turned ``heading_deg``
    counter-clockwise (a stock set's door in the set frame), with collision box
    ``box`` (x0, y0, z0, x1, y1, z1); None without a box or when the box is no slab
    across its own Y (not a door the game swings up, ``glue.garagepads.door_from_record``)."""
    if box is None or len(box) != 6:
        return None
    x0, y0, z0, x1, y1, z1 = (float(v) for v in box)
    if not x1 - x0 < y1 - y0 or z1 <= z0:
        return None
    h = math.radians(heading_deg)
    return DoorSweep((x, y, z), (math.cos(h), math.sin(h)), (x0, y0, z0, x1, y1, z1))


def face_clear_of_door(face: Any, sweep: DoorSweep | None, eye_z: float) -> Any:
    """A wall face (``model_walls.WallFace``) with what the door covers of it
    (``door_cover``) no longer free: no board is placed there."""
    cover = door_cover(sweep, face.origin, face.along, face.normal, eye_z)
    if cover is None:
        return face
    rows, cols = face.free.shape
    c0 = max(math.floor(cover[0] / face.cell), 0)
    c1 = min(math.ceil(cover[1] / face.cell), cols)
    r0 = max(math.floor((cover[2] - face.z0) / face.cell), 0)
    r1 = min(math.ceil((cover[3] - face.z0) / face.cell), rows)
    if c0 >= c1 or r0 >= r1:
        return face
    free = face.free.copy()
    free[r0:r1, c0:c1] = False
    return dataclasses.replace(face, free=free)


def overlaps(
    a: tuple[float, float, float, float], b: tuple[float, float, float, float] | None
) -> bool:
    """Whether two (t0, t1, z0, z1) boxes on one wall overlap."""
    if b is None:
        return False
    return a[0] < b[1] and b[0] < a[1] and a[2] < b[3] and b[2] < a[3]


@dataclass(frozen=True)
class NamePicture:
    """A business's name board, drawn: the place it names, the text shown and the
    picture (RGBA, 4 : 1)."""

    place: str
    shown: str
    picture: NDArray[np.uint8]


@dataclass(frozen=True, eq=False)
class GarageSign:
    """A sign or board of a garage: one drawn-only model."""

    name: str
    """The model's name."""
    key: str
    """The garage it belongs to (a footprint id or ``set:<pick ID>``)."""
    what: str
    """``brand`` (the stock sign) or ``name`` (the business's board)."""
    origin: tuple[float, float, float]
    mesh: TriMesh
    texture: str
    """The picture's name in the garage texture file."""
    centre: tuple[float, float, float]
    width: float
    height: float
    look: str | None = None
    """A stock sign's look (its picture is read from the install)."""
    picture: NDArray[np.uint8] | None = None
    """A name board's picture."""
    shown: str = ""
    """The look, or the name on the board."""


def board_mesh(
    front: GarageFront,
    z0: float,
    width: float,
    height: float,
    texture: str,
    origin: tuple[float, float, float],
) -> TriMesh:
    """A board ``width`` x ``height`` centred on ``front``'s opening, its bottom at
    ``z0``, ``SIGN_OUT_M`` in front of the front plane: the picture on the side seen
    from the street (left to right as read from there), dark on the back; relative to
    ``origin``."""
    ox, oy = front.out
    mx, my = front.centre
    # Seen from the street, looking in (along -out): the reader's right-hand side.
    right = (-oy, ox)
    ax, ay = mx - right[0] * width / 2.0, my - right[1] * width / 2.0
    bx, by = mx + right[0] * width / 2.0, my + right[1] * width / 2.0
    z1 = z0 + height

    def at(x: float, y: float, z: float, out: float) -> tuple[float, float, float]:
        return (
            round(x + ox * out - origin[0], 4),
            round(y + oy * out - origin[1], 4),
            round(z - origin[2], 4),
        )

    positions = [
        # Front: bottom left, bottom right, top right, top left (anticlockwise from the
        # street). Texture rows run from the top, so V is 0 at the top edge.
        at(ax, ay, z0, SIGN_OUT_M),
        at(bx, by, z0, SIGN_OUT_M),
        at(bx, by, z1, SIGN_OUT_M),
        at(ax, ay, z1, SIGN_OUT_M),
        # Back, just in front of the wall or the roof's edge.
        at(bx, by, z0, BACK_OUT_M),
        at(ax, ay, z0, BACK_OUT_M),
        at(ax, ay, z1, BACK_OUT_M),
        at(bx, by, z1, BACK_OUT_M),
    ]
    uvs = [(0.0, 1.0), (1.0, 1.0), (1.0, 0.0), (0.0, 0.0)] * 2
    tris = [(0, 1, 2), (0, 2, 3), (4, 5, 6), (4, 6, 7)]
    return TriMesh(
        positions=positions,
        triangles=tris,
        uvs=uvs,
        colors=[(255, 255, 255, 255)] * 4 + [(*BACK_RGB, 255)] * 4,
        material=Material(texture=texture),
    )


def _centre(front: GarageFront, z: float) -> tuple[float, float, float]:
    return (
        round(front.centre[0] + front.out[0] * SIGN_OUT_M, 3),
        round(front.centre[1] + front.out[1] * SIGN_OUT_M, 3),
        round(z, 3),
    )


def brand_sign(
    front: GarageFront, look: SignLook, origin: tuple[float, float, float] | None = None
) -> tuple[GarageSign | None, str | None]:
    """(the stock sign standing on the roof's front edge over the opening, None) or
    (None, why it is left out)."""
    room = front.width - 2.0 * SIGN_EDGE_M
    width = min(look.width, room)
    if width < MIN_SIGN_SHARE * look.width - 1e-9:
        return None, (
            f"{front.key}: stock sign {look.look} left out: {max(room, 0.0):.1f} m of front "
            f"over the door, the sign needs {MIN_SIGN_SHARE * look.width:.1f} m or more"
        )
    height = width * look.height / look.width
    o = origin if origin is not None else (front.centre[0], front.centre[1], front.top_z)
    mesh = board_mesh(front, front.top_z, width, height, look.build_texture, o)
    return (
        GarageSign(
            (BRAND_PREFIX + _short(front.key))[:23],
            front.key,
            "brand",
            o,
            mesh,
            look.build_texture,
            _centre(front, front.top_z + height / 2.0),
            round(width, 3),
            round(height, 3),
            look=look.look,
            shown=look.look,
        ),
        None,
    )


def over_door_low(
    front: GarageFront, cover: tuple[float, float, float, float] | None
) -> float | None:
    """The lowest a board over the opening may start: over the top of the opening and
    over what the door covers there (``front_cover``). None for an open front."""
    if front.head_z is None:
        return None
    low = front.head_z
    if cover is not None:
        low = max(low, cover[3])
    return low


def _board_size(room_h: float, room_w: float) -> tuple[float, float]:
    """(width, height) of the largest name board in ``room_h`` x ``room_w`` of wall."""
    height = min(room_h, NAME_MAX_H_M)
    width = height * NAME_ASPECT
    if width > room_w:
        width = room_w
        height = width / NAME_ASPECT
    return width, height


def name_board(
    front: GarageFront,
    name: NamePicture,
    origin: tuple[float, float, float] | None = None,
    cover: tuple[float, float, float, float] | None = None,
) -> tuple[GarageSign | None, str | None]:
    """(the business's name board on the front wall, None) or (None, why it is left
    out). ``cover``: what the garage's own door covers of the front at some point of
    its travel (``front_cover``); the board never overlaps it. The first place that
    holds a board of ``MIN_NAME_H_M`` or more wins:

    1. over the opening, centred on it, between the top of the opening (or of what the
       door covers, whichever is higher) and the top of the wall;
    2. beside the opening (known floor only), on the wall clear of what the door covers,
       its bottom at least ``signs.MIN_BOTTOM_M`` over the floor, as high as the wall
       lets it: the reader's left side first, then the right.

    A front with no wall over its opening (an open front) has no place for a board."""
    from saearth.generate.signs import MIN_BOTTOM_M

    low = over_door_low(front, cover)
    if low is None:
        return None, f"{front.key}: name board left out: an open front, no wall over the opening"
    edge = front.width / 2.0 - SIGN_EDGE_M
    width, height = _board_size(front.top_z - low - 2.0 * NAME_GAP_M, 2.0 * edge)
    shift = 0.0
    z0 = (low + front.top_z) / 2.0 - height / 2.0
    if height < MIN_NAME_H_M - 1e-9 and cover is not None and front.floor_z is not None:
        bottom = front.floor_z + MIN_BOTTOM_M
        for side in (-1.0, 1.0):
            inner = cover[0] if side < 0 else cover[1]
            room_w = edge - max(side * inner, 0.0) - NAME_GAP_M
            w, h = _board_size(front.top_z - NAME_GAP_M - bottom, room_w)
            if h >= MIN_NAME_H_M - 1e-9:
                width, height = w, h
                shift = side * (edge - w / 2.0)
                z0 = front.top_z - NAME_GAP_M - h
                break
    if height < MIN_NAME_H_M - 1e-9:
        return None, (
            f"{front.key}: name board left out: {max(front.top_z - low, 0.0):.2f} m of wall "
            f"over the door clear of the open door, a board needs "
            f"{MIN_NAME_H_M + 2.0 * NAME_GAP_M:.2f} m"
            + (", and no room beside the opening" if front.floor_z is not None else "")
        )
    o = origin if origin is not None else (front.centre[0], front.centre[1], front.top_z)
    at = front
    if shift:
        rx, ry = -front.out[1], front.out[0]
        at = dataclasses.replace(
            front, centre=(front.centre[0] + rx * shift, front.centre[1] + ry * shift)
        )
    texture = ("sae_gm_" + _short(front.key))[:31]
    mesh = board_mesh(at, z0, width, height, texture, o)
    return (
        GarageSign(
            (NAME_PREFIX + _short(front.key))[:23],
            front.key,
            "name",
            o,
            mesh,
            texture,
            _centre(at, z0 + height / 2.0),
            round(width, 3),
            round(height, 3),
            picture=name.picture,
            shown=name.shown,
        ),
        None,
    )


def board_box(front: GarageFront, board: GarageSign) -> tuple[float, float, float, float]:
    """A board on ``front`` as (t0, t1, z0, z1), as ``front_cover`` measures."""
    rx, ry = -front.out[1], front.out[0]
    t = (board.centre[0] - front.centre[0]) * rx + (board.centre[1] - front.centre[1]) * ry
    z = board.centre[2]
    return (
        t - board.width / 2.0,
        t + board.width / 2.0,
        z - board.height / 2.0,
        z + board.height / 2.0,
    )


def set_front(g: Any, datum: float = 0.0) -> GarageFront | None:
    """The front of a placed stock set (``spray_garages.SprayPlacement`` with its
    ``stock``): the front edge of its roof over the middle of its door
    (``StockGarageSet.roof_front``, measured), else the top of its models at their
    frontmost extent; the room on either side of the door within its models. None when
    neither is known."""
    st = g.stock
    if st is None:
        return None
    xmin, xmax, ymin, _ = st.footprint
    if not (math.isfinite(xmin) and math.isfinite(xmax) and math.isfinite(ymin)):
        return None
    if st.roof_front is not None:
        front_y, top = st.roof_front
    elif st.top is not None:
        front_y, top = min(ymin, 0.0), st.top
    else:
        return None
    h = math.radians(g.heading_deg)
    out = (-math.sin(h), math.cos(h))
    cx, cy = g.to_world(0.0, front_y)
    return GarageFront(
        f"set:{g.pick_id}",
        (round(cx, 3), round(cy, 3)),
        (round(out[0], 6), round(out[1], 6)),
        round(2.0 * max(min(-xmin, xmax), 0.0), 3),
        round(g.floor_z - datum + top, 3),
        None,
    )


def wall_name_board(
    key: str,
    faces: Sequence[Any],
    ring: Any,
    floor_z: float,
    door_xy: tuple[float, float] | None,
    name: NamePicture,
    board_w: float,
) -> tuple[GarageSign | None, str | None]:
    """The business's name board on a stock model's own walls by the name boards' rule
    for a building a stock model stands in for (``signs.plan_signs``, ``SignSite.faces``):
    the plain board width (``board_w``, then ``MODEL_BOARD_WIDTHS`` shares of it) on
    free wall of the first face that holds it, its bottom at least ``MIN_BOTTOM_M``
    over the floor, nearest the door and ``MODEL_BOARD_Z_M`` over the floor, never on an
    inner wall. ``faces``: the model's flat wall faces in world coordinates, in the
    order they are tried (``model_walls.WallFace``); ``ring``: its footprint."""
    from saearth.generate.signs import (
        MIN_BOTTOM_M,
        MODEL_BOARD_GAP_M,
        MODEL_BOARD_WIDTHS,
        MODEL_BOARD_Z_M,
        MODEL_RING_MAX_M,
        _ring_distance,
    )

    for share in MODEL_BOARD_WIDTHS:
        width = board_w * share
        height = width / NAME_ASPECT
        for face in faces:
            want = face.along_of(door_xy) if door_xy is not None else face.length / 2.0
            found = face.fit(
                width,
                height,
                low_z=floor_z + MIN_BOTTOM_M,
                prefer_t=min(max(want, 0.0), face.length),
                prefer_z=floor_z + MODEL_BOARD_Z_M,
            )
            if found is None:
                continue
            t, z = found
            wx, wy = face.point(t, MODEL_BOARD_GAP_M)
            if _ring_distance(ring, wx, wy) > MODEL_RING_MAX_M - 0.01:
                continue  # an inner wall, set back from the footprint
            front = GarageFront(
                key,
                (float(wx), float(wy)),
                (float(face.normal[0]), float(face.normal[1])),
                width,
                z + height / 2.0,
            )
            o = (front.centre[0], front.centre[1], z)
            texture = ("sae_gm_" + _short(key))[:31]
            return (
                GarageSign(
                    (NAME_PREFIX + _short(key))[:23],
                    key,
                    "name",
                    o,
                    board_mesh(front, z - height / 2.0, width, height, texture, o),
                    texture,
                    _centre(front, z),
                    round(width, 3),
                    round(height, 3),
                    picture=name.picture,
                    shown=name.shown,
                ),
                None,
            )
    return None, f"{key}: name board left out: no flat wall on the stock building holds it"
