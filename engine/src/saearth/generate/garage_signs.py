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
  rules, as every name board is: a 4 : 1 board on the front wall over the door,
  between the top of the opening and the top of the roof. A front with too little wall
  there (``MIN_NAME_H_M``) or no wall over its opening gets no board and the note says
  how much wall there is. A stock set hangs its business's board on its own walls by
  the name boards' own rule (``signs.SignSite.faces``); a set that stands for no
  mapped building (its business is a point on an empty lot) has no site there, so its
  board is hung here by that same rule on the set's measured walls
  (``wall_name_board``).

Both are drawn only (no collision): a picture on the side seen from the street, a dark
back. Geometry only; the garage writer (``build.glue.garagepads``) writes the files.
"""

from __future__ import annotations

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
    "MIN_NAME_H_M",
    "MIN_SIGN_SHARE",
    "NAME_PREFIX",
    "GarageFront",
    "GarageSign",
    "NamePicture",
    "SignLook",
    "board_mesh",
    "brand_sign",
    "name_board",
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


def name_board(
    front: GarageFront, name: NamePicture, origin: tuple[float, float, float] | None = None
) -> tuple[GarageSign | None, str | None]:
    """(the business's name board on the front wall over the opening, None) or (None,
    why it is left out: no wall over the opening, or too little of it)."""
    if front.head_z is None:
        return None, f"{front.key}: name board left out: an open front, no wall over the opening"
    room = front.top_z - front.head_z - 2.0 * NAME_GAP_M
    height = min(room, NAME_MAX_H_M)
    width = height * NAME_ASPECT
    if width > front.width - 2.0 * SIGN_EDGE_M:
        width = front.width - 2.0 * SIGN_EDGE_M
        height = width / NAME_ASPECT
    if height < MIN_NAME_H_M - 1e-9:
        return None, (
            f"{front.key}: name board left out: {max(front.top_z - front.head_z, 0.0):.2f} m "
            f"of wall over the door, a board needs {MIN_NAME_H_M + 2.0 * NAME_GAP_M:.2f} m"
        )
    z0 = (front.head_z + front.top_z) / 2.0 - height / 2.0
    o = origin if origin is not None else (front.centre[0], front.centre[1], front.top_z)
    texture = ("sae_gm_" + _short(front.key))[:31]
    mesh = board_mesh(front, z0, width, height, texture, o)
    return (
        GarageSign(
            (NAME_PREFIX + _short(front.key))[:23],
            front.key,
            "name",
            o,
            mesh,
            texture,
            _centre(front, z0 + height / 2.0),
            round(width, 3),
            round(height, 3),
            picture=name.picture,
            shown=name.shown,
        ),
        None,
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
