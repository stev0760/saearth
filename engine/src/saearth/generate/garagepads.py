"""Parking pads that show the box of each safe-house garage.

A safe-house garage is the stock hide-out type: an invisible box (``safe_houses``,
5.0 x 6.5 x 4 m by default) with no door object. When the garage closes, the game
deletes a car that is not wholly inside the box (docs/spikes/37, part 2), and nothing
on the ground says where the box is. Each garage therefore gets a pad: a paved
rectangle the exact size of the box footprint, draped on the ground a few centimetres
above it, with a painted line along its inner edge, so "fully inside" is "inside the
line".

This module is the layer: pad geometry and the pad picture from a tarmac picture
(``pad_picture``). ``saearth.build.glue.garagepads`` takes the tarmac from the user's own
install and writes the models. The pad has no collision of its own (cars stand on the
ground under it), and the garage itself is not changed.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

import numpy as np
from numpy.typing import NDArray

from saearth.generate.garage_signs import (
    EYE_M,
    MIN_NAME_H_M,
    NAME_GAP_M,
    DoorSweep,
    GarageFront,
    GarageSign,
    NamePicture,
    SignLook,
    brand_sign,
    front_cover,
    name_board,
    over_door_low,
)
from saearth.generate.safe_houses import HouseGarage, HousePlan
from saearth.writers.mesh import Material, TriMesh

PAD_LIFT_M = 0.05
"""The pad is drawn this far above the ground mesh (no flicker with the ground)."""
STEP_M = 0.5
"""Grid step of the draped pad, so it follows the ground's slope and its diagonals."""
LINE_M = 0.15
"""Width of the painted line along the pad's edge (a parking-bay line is 10-15 cm)."""
PICTURE_PX = 256
"""Side of the pad picture (one picture spans the whole pad)."""
LINE_RGB = (236, 236, 228)
"""Line paint: off-white, as the road markings."""
PAD_RGB = (176, 176, 176)
"""Prelit colour of the pad (the picture is multiplied by it)."""
NIGHT_SHARE = 0.45
"""Night prelight as a share of the day colour."""
TEXTURE = "sae_gpad"
"""Texture name of the pad picture."""
MODEL_PREFIX = "saegp_"


@dataclass(frozen=True)
class GaragePad:
    name: str
    """Model name (from the garage name: stable across rebuilds)."""
    house_id: str
    garage: str
    corners: tuple[tuple[float, float], ...]
    """The four footprint corners of the garage box: street side (corner, front), then
    facade side (front's partner, back)."""
    origin: tuple[float, float, float]
    """Where the model is placed; mesh positions are relative to it."""
    mesh: TriMesh


def garage_corners(g: HouseGarage) -> tuple[tuple[float, float], ...]:
    """The footprint of a stock garage box: ``corner`` and ``front`` span one side
    (the width), ``back`` is the far corner beside ``corner`` (the depth); the fourth
    corner closes the parallelogram."""
    sx, sy = g.corner[0], g.corner[1]
    fx, fy = g.front
    bx, by = g.back[0], g.back[1]
    return ((sx, sy), (fx, fy), (bx + fx - sx, by + fy - sy), (bx, by))


def pad_mesh(
    g: HouseGarage,
    ground: Callable[[float, float], float],
    *,
    lift_m: float = PAD_LIFT_M,
    step_m: float = STEP_M,
) -> tuple[TriMesh, tuple[float, float, float]]:
    """The pad of one garage, draped on ``ground`` (game metres), and its origin. U runs
    across the width (corner to front), V across the depth (corner to back)."""
    (sx, sy), (fx, fy), _, (bx, by) = garage_corners(g)
    ux, uy = fx - sx, fy - sy
    vx, vy = bx - sx, by - sy
    nu = max(1, math.ceil(math.hypot(ux, uy) / step_m))
    nv = max(1, math.ceil(math.hypot(vx, vy) / step_m))
    cx = sx + (ux + vx) / 2.0
    cy = sy + (uy + vy) / 2.0
    cz = float(ground(cx, cy))
    positions: list[tuple[float, float, float]] = []
    uvs: list[tuple[float, float]] = []
    for j in range(nv + 1):
        b = j / nv
        for i in range(nu + 1):
            a = i / nu
            x = sx + a * ux + b * vx
            y = sy + a * uy + b * vy
            z = float(ground(x, y)) + lift_m
            positions.append((round(x - cx, 4), round(y - cy, 4), round(z - cz, 4)))
            uvs.append((a, b))
    up = (ux * vy - uy * vx) >= 0.0  # corner -> front -> back turns anticlockwise
    triangles: list[tuple[int, int, int]] = []
    for j in range(nv):
        for i in range(nu):
            p = j * (nu + 1) + i
            q, r, s = p + 1, p + nu + 1, p + nu + 2
            if up:
                triangles += [(p, q, s), (p, s, r)]
            else:
                triangles += [(p, s, q), (p, r, s)]
    colour = (*PAD_RGB, 255)
    mesh = TriMesh(
        positions=positions,
        triangles=triangles,
        normals=[(0.0, 0.0, 1.0)] * len(positions),
        uvs=uvs,
        colors=[colour] * len(positions),
        material=Material(texture=TEXTURE),
    )
    return mesh, (round(cx, 3), round(cy, 3), round(cz, 3))


def plan_pads(
    house_plan: HousePlan | None, ground: Callable[[float, float], float]
) -> tuple[GaragePad, ...]:
    """One pad per safe-house garage, in the plan's order."""
    if house_plan is None:
        return ()
    out: list[GaragePad] = []
    for h in house_plan.houses:
        if h.garage is None:
            continue
        mesh, origin = pad_mesh(h.garage, ground)
        out.append(
            GaragePad(
                name=pad_model_name(h.garage),
                house_id=h.id,
                garage=h.garage.name,
                corners=garage_corners(h.garage),
                origin=origin,
                mesh=mesh,
            )
        )
    return tuple(out)


def pad_model_name(g: HouseGarage) -> str:
    return (MODEL_PREFIX + g.name)[:23]


def pad_picture(
    tarmac: NDArray[np.uint8],
    width_m: float,
    depth_m: float,
    *,
    tarmac_m: float = 8.0,
    size: int = PICTURE_PX,
    line_m: float = LINE_M,
    line: bool = True,
) -> NDArray[np.uint8]:
    """The pad picture: ``tarmac`` (h, w, 4 RGBA, one repeat of ``tarmac_m`` metres)
    resampled to the pad's size in metres, with the painted line along the edge (none
    with ``line`` false: a driveway). U is across ``width_m``, V across ``depth_m``."""
    src = np.asarray(tarmac, dtype=np.uint8)
    th, tw = src.shape[0], src.shape[1]
    cols = (np.arange(size) + 0.5) / size * width_m / tarmac_m * tw
    rows = (np.arange(size) + 0.5) / size * depth_m / tarmac_m * th
    ci = np.floor(cols).astype(np.int64) % tw
    ri = np.floor(rows).astype(np.int64) % th
    img: NDArray[np.uint8] = np.asarray(src[ri][:, ci], dtype=np.uint8).copy()
    img[..., 3] = 255
    if not line:
        return img
    lu = max(1, round(line_m / width_m * size))
    lv = max(1, round(line_m / depth_m * size))
    paint = np.array([*LINE_RGB, 255], dtype=np.uint8)
    img[:lv, :] = paint
    img[-lv:, :] = paint
    img[:, :lu] = paint
    img[:, -lu:] = paint
    return img


def night_colours(mesh: TriMesh) -> NDArray[np.uint8]:
    cols = np.asarray(mesh.colors, dtype=np.float64)
    out = cols.copy()
    out[:, :3] = np.round(cols[:, :3] * NIGHT_SHARE)
    return out.astype(np.uint8)


def pad_size(pads: Sequence[GaragePad]) -> tuple[float, float]:
    """Width and depth of the first pad (every garage box has the same size)."""
    if not pads:
        return (0.0, 0.0)
    c = pads[0].corners
    return (
        math.hypot(c[1][0] - c[0][0], c[1][1] - c[0][1]),
        math.hypot(c[3][0] - c[0][0], c[3][1] - c[0][1]),
    )


# --------------------------------------------------------------------------------------
# Drive-in garages: the chosen footprint built as three walls and a roof (docs/spikes/46)
# --------------------------------------------------------------------------------------

WALL_TEXTURE = "sae_gwall"
WALL_LOOK = "wall_concrete"
SHELL_PREFIX = "saegs_"
SHELL_WALL_M = 0.2
SHELL_ROOF_M = 0.25
SHELL_CLEAR_M = 3.6
"""Inside height over the floor of a garage that has no door (the stock box reaches
3.5 m over the floor; the roof stays clear of it). With a door the height follows the
door: ``LINTEL_M`` of wall over it."""
SHELL_SINK_M = 0.3
"""The walls start this far under the lowest ground of the footprint."""
WALL_RGB = (200, 200, 196)
FLOOR_RGB = (150, 150, 146)
"""The floor and the apron: the wall picture, darker (a concrete floor)."""
DOOR_IN_M = 0.1
"""The door stands at least this far inside the open side. The garage box starts 0.2 m
inside that side (``house_garages``) or on it (a service bay), so the door is 0.1 m in
front of the box or just inside it; the stock game stands its own doors between 0.09 m
inside and 0.18 m in front of the box side (measured on eight stock garages,
docs/spikes/77)."""
DOOR_BEHIND_M = 0.05
"""The door's front face stands this far behind the front wall."""
DOOR_LAP_M = 0.05
"""The opening in the front wall is this much smaller than the door at each side and
at the top: the door laps the wall from behind, so nothing shows round it."""
LINTEL_M = 0.45
"""The front wall over the door: the roof's underside is this far above the door's
top. An open door hangs level just under its own top's height, so it clears the roof.
A garage whose business's name board would not clear the open door over its opening
or beside it has a taller front (``plan_shells``, ``name_lintel``)."""
RAISED_BOARD_H_M = 0.65
"""Own choice: the name board a raised front makes room for (the board a bay over a
4.5 m door showed before its front was raised: 2.6 x 0.65 m)."""
RAISE_MAX_M = 1.0
"""Own choice: a front is raised by no more than this for its name board; a door that
needs more leaves the board out (noted)."""
SLAB_UP_M = 0.03
"""The floor is a level slab this far over the highest ground under the garage."""
FLOOR_STEP_M = 0.75
"""The ground under the garage is read on a grid this fine to find its highest point."""
APRON_MIN_M = 2.0
APRON_MAX_M = 6.0
APRON_RUN = 6.0
"""In front of the opening a concrete apron falls from the floor to the ground: this
many metres out per metre of fall, never shorter or longer than the limits, its far
edge ``APRON_SINK_M`` under the ground."""
APRON_SINK_M = 0.1


@dataclass(frozen=True)
class GarageDoor:
    """A stock garage door model: a slab across its own Y axis, measured on the user's
    own files (the catalogue's collision box of the model)."""

    model: str
    model_id: int
    """Its id in the stock game. A map does not load the stock exterior model lists,
    so the writer defines the model again under an id of the map's own and places
    that (docs/spikes/77: placed by the stock id, the game crashed on launch)."""
    width: float
    height: float
    thickness: float
    origin_up: float
    """The model's origin above its bottom edge (door models have it at their middle)."""
    txd: str = ""
    dff: str = ""
    col: str = ""
    """Its texture file, and the entries of the user's gta3.img that hold its model
    and its collision."""
    draw: float = 100.0
    flags: int = 0x800
    box: tuple[float, float, float, float, float, float] | None = field(default=None, compare=False)
    """Its collision box in its own frame (x0, y0, z0, x1, y1, z1), as measured; None:
    centred on its origin across X and Y, ``origin_up`` above its bottom."""

    @property
    def inside_m(self) -> float:
        """How far inside the open side the door's origin stands."""
        return max(DOOR_IN_M, self.thickness / 2.0 + DOOR_BEHIND_M)

    @property
    def own_box(self) -> tuple[float, float, float, float, float, float]:
        """Its collision box, measured or (without one) from its size."""
        if self.box is not None:
            return self.box
        return (
            -self.thickness / 2.0,
            -self.width / 2.0,
            -self.origin_up,
            self.thickness / 2.0,
            self.width / 2.0,
            self.height - self.origin_up,
        )


@dataclass(frozen=True)
class GarageShell:
    name: str
    footprint: str
    origin: tuple[float, float, float]
    mesh: TriMesh
    door: tuple[float, float, float, float] | None
    """Where the garage door stands: (x, y, z, heading in degrees): the middle of the
    open side, a little inside it, on the floor, and the direction out of the garage.
    The writer turns and lifts the door model it places (a door model's own axes and
    origin are its own)."""
    signs: tuple[GarageSign, ...] = ()
    """A service bay's stock sign over its opening and its business's name board
    (``garage_signs``), drawn only: no collision."""
    door_model: GarageDoor | None = None
    """The door model that stands at ``door``; the front wall is built round it."""
    notes: tuple[str, ...] = ()
    """Why a sign or board the bay should carry is left out."""


def door_fits(shell: Sequence[tuple[float, float]], door: GarageDoor) -> bool:
    """Whether the open side is wide enough for a front wall round this door."""
    (lx, ly), (rx, ry) = shell[0], shell[1]
    return door.width - 2.0 * DOOR_LAP_M <= math.hypot(rx - lx, ry - ly) - 0.1


def shell_levels(
    shell: Sequence[tuple[float, float]],
    ground: Callable[[float, float], float],
    door: GarageDoor | None = None,
    lintel: float = LINTEL_M,
) -> tuple[float, float, float]:
    """(lowest ground at the corners, floor slab, underside of the roof) of a garage;
    ``lintel``: the wall over a door."""
    (lx, ly), (rx, ry), _, (blx, bly) = shell
    wide = math.hypot(rx - lx, ry - ly)
    deep = math.hypot(blx - lx, bly - ly)
    nw = max(2, math.ceil(wide / FLOOR_STEP_M) + 1)
    nd = max(2, math.ceil(deep / FLOOR_STEP_M) + 1)
    top = -math.inf
    for i in range(nw):
        for j in range(nd):
            u, v = i / (nw - 1), j / (nd - 1)
            x = lx + (rx - lx) * u + (blx - lx) * v
            y = ly + (ry - ly) * u + (bly - ly) * v
            top = max(top, float(ground(x, y)))
    floor = min(float(ground(x, y)) for x, y in shell)
    slab = top + SLAB_UP_M
    clear = SHELL_CLEAR_M if door is None else door.height + lintel
    return floor, slab, slab + clear


def shell_mesh(
    shell: Sequence[tuple[float, float]],
    ground: Callable[[float, float], float],
    tint: tuple[tuple[int, int, int], tuple[int, int, int]] | None = None,
    door: GarageDoor | None = None,
    lintel: float = LINTEL_M,
) -> tuple[TriMesh, tuple[float, float, float], tuple[float, float, float, float]]:
    """A garage round ``shell`` (open side first: left, right, then back right, back
    left), as one mesh with its own collision; UV in metres over ``WALL_LOOK``'s tile:

    - walls on the three closed sides and a flat roof slab, closed at its edges;
    - a level concrete floor over the highest ground under it, and an apron falling
      from the floor to the ground in front of the open side;
    - with ``door`` (one that fits, ``door_fits``): a front wall with an opening the
      door closes from behind, and a height that follows the door.

    ``tint``: the (wall, roof) colours of the house a garage is built onto, so it reads
    as part of it (else the plain wall look); ``lintel``: the wall over a door. Returns
    the mesh (relative to its origin), the origin and the door spot."""
    (lx, ly), (rx, ry), (brx, bry), (blx, bly) = shell
    floor, slab, z1 = shell_levels(shell, ground, door, lintel)
    z0 = floor - SHELL_SINK_M
    cx = (lx + rx + brx + blx) / 4.0
    cy = (ly + ry + bry + bly) / 4.0
    positions: list[tuple[float, float, float]] = []
    uvs: list[tuple[float, float]] = []
    tris: list[tuple[int, int, int]] = []
    colours: list[tuple[int, int, int, int]] = []
    wall_c = (*WALL_RGB, 255) if tint is None else (*_shade(tint[0]), 255)
    roof_c = (*WALL_RGB, 255) if tint is None else (*_shade(tint[1]), 255)
    paint = [wall_c]

    def quad(
        a: tuple[float, float, float],
        b: tuple[float, float, float],
        c: tuple[float, float, float],
        d: tuple[float, float, float],
    ) -> None:
        # a-b-c-d anticlockwise seen from the face's front; both sides drawn.
        base = len(positions)
        w = math.dist(a, b)
        h = math.dist(b, c)
        for p, uv in (
            (a, (0.0, 0.0)),
            (b, (w / 3.0, 0.0)),
            (c, (w / 3.0, h / 3.0)),
            (d, (0.0, h / 3.0)),
        ):
            positions.append((round(p[0] - cx, 4), round(p[1] - cy, 4), round(p[2] - floor, 4)))
            uvs.append(uv)
            colours.append(paint[0])
        tris.extend([(base, base + 1, base + 2), (base, base + 2, base + 3)])
        tris.extend([(base, base + 2, base + 1), (base, base + 3, base + 2)])

    corners = [(lx, ly), (rx, ry), (brx, bry), (blx, bly)]
    # The closed sides: right -> back right, back right -> back left, back left -> left.
    for (ax, ay), (bx, by) in (
        (corners[1], corners[2]),
        (corners[2], corners[3]),
        (corners[3], corners[0]),
    ):
        quad((ax, ay, z0), (bx, by, z0), (bx, by, z1), (ax, ay, z1))
    mx, my = (lx + rx) / 2.0, (ly + ry) / 2.0
    n = max(math.hypot(mx - cx, my - cy), 1e-9)
    ox, oy = (mx - cx) / n, (my - cy) / n  # out of the open side
    wide = max(math.hypot(rx - lx, ry - ly), 1e-9)
    tx, ty = (rx - lx) / wide, (ry - ly) / wide  # along the open side, left to right
    if door is not None:
        # The front wall: a cheek on each side of the opening and the wall over it.
        half = door.width / 2.0 - DOOR_LAP_M
        head = slab + door.height - DOOR_LAP_M
        al, ar = (mx - tx * half, my - ty * half), (mx + tx * half, my + ty * half)
        if half < wide / 2.0 - 0.01:
            quad((lx, ly, z0), (*al, z0), (*al, z1), (lx, ly, z1))
            quad((*ar, z0), (rx, ry, z0), (rx, ry, z1), (*ar, z1))
        quad((*al, head), (*ar, head), (*ar, z1), (*al, z1))
    # The roof: a slab whose top and underside are both solid (walkable on top), closed
    # at its four edges.
    paint[0] = roof_c
    top = z1 + SHELL_ROOF_M
    for z in (z1, top):
        quad((lx, ly, z), (rx, ry, z), (brx, bry, z), (blx, bly, z))
    for k in range(4):
        (ax, ay), (bx, by) = corners[k], corners[(k + 1) % 4]
        quad((ax, ay, z1), (bx, by, z1), (bx, by, top), (ax, ay, top))
    # The floor: level, over the highest ground under the garage.
    paint[0] = (*FLOOR_RGB, 255)
    quad((lx, ly, slab), (rx, ry, slab), (brx, bry, slab), (blx, bly, slab))
    # The apron: from the floor's front edge down to the ground.
    fall = slab - min(
        float(ground(lx + ox * APRON_MIN_M, ly + oy * APRON_MIN_M)),
        float(ground(rx + ox * APRON_MIN_M, ry + oy * APRON_MIN_M)),
    )
    run = min(max(APRON_MIN_M, APRON_RUN * fall), APRON_MAX_M)
    lo = (lx + ox * run, ly + oy * run)
    ro = (rx + ox * run, ry + oy * run)
    zl = min(slab, float(ground(*lo))) - APRON_SINK_M
    zr = min(slab, float(ground(*ro))) - APRON_SINK_M
    quad((*lo, zl), (*ro, zr), (rx, ry, slab), (lx, ly, slab))
    # Its sides, down into the ground.
    quad((lx, ly, z0), (*lo, zl - SHELL_SINK_M), (*lo, zl), (lx, ly, slab))
    quad((*ro, zr - SHELL_SINK_M), (rx, ry, z0), (rx, ry, slab), (*ro, zr))
    mesh = TriMesh(
        positions=positions,
        triangles=tris,
        uvs=uvs,
        colors=colours,
        material=Material(texture=WALL_TEXTURE),
    )
    # Facing out of the open side (the game's heading: 0 north, 90 west).
    heading = math.degrees(math.atan2(-ox, oy))
    inside = DOOR_IN_M if door is None else door.inside_m
    spot = (
        round(mx - ox * inside, 3),
        round(my - oy * inside, 3),
        round(slab, 3),
        round(heading % 360.0, 3),
    )
    return mesh, (round(cx, 3), round(cy, 3), round(floor, 3)), spot


def plan_shells(
    supports: Sequence[tuple[str, Sequence[tuple[float, float]]]],
    ground: Callable[[float, float], float],
    tints: Mapping[str, tuple[tuple[int, int, int], tuple[int, int, int]]] | None = None,
    doorless: frozenset[str] = frozenset(),
    signs: Mapping[str, SignLook] | None = None,
    door: GarageDoor | None = None,
    doors: Mapping[str, GarageDoor] | None = None,
    names: Mapping[str, NamePicture] | None = None,
) -> tuple[GarageShell, ...]:
    """One drive-in garage per (footprint id, shell rectangle), in footprint-id order;
    ``tints``: footprint id -> (wall, roof) colours of the house it is built onto;
    ``door``: the door model of a garage, ``doors``: footprint id -> another one (a
    service bay takes its service's own door); a garage whose open side is too narrow
    for its door, or that is in ``doorless``, stays open at the front;
    ``signs``: footprint id -> the stock sign of its service and kind, on the roof's
    front edge over the opening; ``names``: footprint id -> its business's name board,
    on the front wall clear of everything the garage's own door covers as it opens
    (``garage_signs.name_board``: a service bay says what it is and whose it is). A
    garage whose board finds no such place over the opening or beside it is built with
    a taller front (``name_lintel``), its roof and stock sign with it."""
    out: list[GarageShell] = []
    for fid, shell in sorted(supports, key=lambda t: t[0]):
        model = None if fid in doorless else (doors or {}).get(fid, door)
        if model is not None and not door_fits(shell, model):
            model = None
        tint = (tints or {}).get(fid)
        mesh, origin, spot = shell_mesh(shell, ground, tint, model)
        name = (SHELL_PREFIX + _short(fid))[:23]
        look = (signs or {}).get(fid)
        board = (names or {}).get(fid)
        boards: list[GarageSign] = []
        notes: list[str] = []
        if look is not None or board is not None:
            front = shell_front(fid, shell, ground, model)
            got_name: tuple[GarageSign | None, str | None] = (None, None)
            if board is not None:
                cover = front_cover(front, shell_sweep(shell, ground, model), _eye(front))
                got_name = name_board(front, board, origin, cover)
                if got_name[0] is None and model is not None:
                    lintel = name_lintel(front, cover)
                    if lintel is not None:
                        # The front is raised for the board (the door does not move).
                        mesh, origin, spot = shell_mesh(shell, ground, tint, model, lintel)
                        front = shell_front(fid, shell, ground, model, lintel)
                        got_name = name_board(front, board, origin, cover)
            for got, why in (
                brand_sign(front, look, origin) if look is not None else (None, None),
                got_name,
            ):
                if got is not None:
                    boards.append(got)
                if why is not None:
                    notes.append(why)
        out.append(
            GarageShell(
                name,
                fid,
                origin,
                mesh,
                None if model is None else spot,
                tuple(boards),
                model,
                tuple(notes),
            )
        )
    return tuple(out)


def _eye(front: GarageFront) -> float:
    """The street reader's eye over a garage's floor (``garage_signs.EYE_M``)."""
    return (front.floor_z if front.floor_z is not None else 0.0) + EYE_M


def name_lintel(
    front: GarageFront, cover: tuple[float, float, float, float] | None
) -> float | None:
    """The wall over the door (``LINTEL_M`` or more) of a front tall enough for a name
    board of ``RAISED_BOARD_H_M`` over the opening, clear of what the door covers
    (``cover``), rounded up to 5 cm; None for an open front, or when that needs more
    than ``RAISE_MAX_M`` more wall."""
    low = over_door_low(front, cover)
    if low is None:
        return None
    board_h = max(RAISED_BOARD_H_M, MIN_NAME_H_M)
    need = low + 2.0 * NAME_GAP_M + board_h - front.top_z
    if need <= 0.0:
        return None  # the board's trouble is not the height
    raise_m = math.ceil(need / 0.05 - 1e-6) * 0.05
    if raise_m > RAISE_MAX_M + 1e-9:
        return None
    return round(LINTEL_M + raise_m, 3)


def shell_sweep(
    shell: Sequence[tuple[float, float]],
    ground: Callable[[float, float], float],
    door: GarageDoor | None,
) -> DoorSweep | None:
    """Where the door of a garage built round ``shell`` goes as the game opens it
    (``garage_signs.DoorSweep``): placed as the writer places it (``shell_mesh``'s door
    spot, its origin ``origin_up`` over the floor, its own +X into the garage,
    ``glue.garagepads.DOOR_TURN_DEG``); None without a door."""
    if door is None:
        return None
    (lx, ly), (rx, ry), (brx, bry), (blx, bly) = shell
    _, slab, _ = shell_levels(shell, ground, door)
    cx = (lx + rx + brx + blx) / 4.0
    cy = (ly + ry + bry + bly) / 4.0
    mx, my = (lx + rx) / 2.0, (ly + ry) / 2.0
    n = max(math.hypot(mx - cx, my - cy), 1e-9)
    ox, oy = (mx - cx) / n, (my - cy) / n
    inside = door.inside_m
    return DoorSweep(
        (mx - ox * inside, my - oy * inside, slab + door.origin_up), (-ox, -oy), door.own_box
    )


def shell_front(
    fid: str,
    shell: Sequence[tuple[float, float]],
    ground: Callable[[float, float], float],
    door: GarageDoor | None = None,
    lintel: float = LINTEL_M,
) -> GarageFront:
    """The street side of a garage built round ``shell`` (``shell_mesh``): the middle
    of its open side, the way out of it, the open side's length, the top of the roof
    and, with a door, the top of the opening in the front wall (without one there is
    no wall over the opening), and its floor."""
    (lx, ly), (rx, ry), (brx, bry), (blx, bly) = shell
    _, slab, under = shell_levels(shell, ground, door, lintel)
    cx = (lx + rx + brx + blx) / 4.0
    cy = (ly + ry + bry + bly) / 4.0
    mx, my = (lx + rx) / 2.0, (ly + ry) / 2.0
    n = max(math.hypot(mx - cx, my - cy), 1e-9)
    return GarageFront(
        fid,
        (mx, my),
        ((mx - cx) / n, (my - cy) / n),
        math.hypot(rx - lx, ry - ly),
        under + SHELL_ROOF_M,
        None if door is None else slab + door.height - DOOR_LAP_M,
        slab,
    )


def _shade(rgb: tuple[int, int, int]) -> tuple[int, int, int]:
    """A full-brightness building colour as the prelight of the wall picture (the plain
    wall look is lit at ``WALL_RGB``)."""
    return (
        min(255, round(rgb[0] * WALL_RGB[0] / 255)),
        min(255, round(rgb[1] * WALL_RGB[1] / 255)),
        min(255, round(rgb[2] * WALL_RGB[2] / 255)),
    )


# --------------------------------------------------------------------------------------
# Driveways: from a built garage's open side to its road (docs/spikes/74)
# --------------------------------------------------------------------------------------

DRIVE_TEXTURE = "sae_gdrv"
DRIVE_PREFIX = "saegd_"
DRIVE_TILE_M = 4.0
"""The driveway picture spans this many metres each way (it repeats)."""


@dataclass(frozen=True)
class Driveway:
    name: str
    origin: tuple[float, float, float]
    mesh: TriMesh


def plan_driveways(
    drives: Sequence[tuple[str, Sequence[tuple[float, float]]]],
    ground: Callable[[float, float], float],
) -> tuple[Driveway, ...]:
    """One draped paved strip per (id, four corners: open side left, right, then road
    side right, left), in id order; the picture is the pad's tarmac without a line."""
    out: list[Driveway] = []
    for fid, c in sorted(drives, key=lambda t: t[0]):
        (ax, ay), (bx, by), _, (dx, dy) = c
        g = HouseGarage("d", 0, (ax, ay, 0.0), (bx, by), (dx, dy, 0.0))
        mesh, origin = pad_mesh(g, ground)
        w = math.hypot(bx - ax, by - ay) / DRIVE_TILE_M
        ln = math.hypot(dx - ax, dy - ay) / DRIVE_TILE_M
        mesh = TriMesh(
            positions=mesh.positions,
            triangles=mesh.triangles,
            normals=mesh.normals,
            uvs=[(u * w, v * ln) for u, v in (mesh.uvs or ())],
            colors=mesh.colors,
            material=Material(texture=DRIVE_TEXTURE),
        )
        out.append(Driveway((DRIVE_PREFIX + _short(fid))[:23], origin, mesh))
    return tuple(out)


def _short(fid: str) -> str:
    import hashlib

    return hashlib.sha256(fid.encode("utf-8")).hexdigest()[:10]


BAY_SIDE_M = 0.3
"""A drive-in bay's walls stand this far out from its garage box on each side: close
to it, so a car inside the walls is inside the box (the opening, 5.6 m, takes the
stock spray door, 4.5 m)."""


def bay_shell(g: Any) -> tuple[tuple[float, float], ...]:
    """The walls of a drive-in bay built onto a business round a garage service's box
    (``shop_doors.GaragePlan``: ``corner`` and ``front`` on the street side, ``back``
    beside ``corner`` against the building): open side on the street, in the order
    ``shell_mesh`` takes (open left, open right, back right, back left)."""
    sx, sy = g.corner[0], g.corner[1]
    fx, fy = g.front
    bx, by = g.back[0], g.back[1]
    ax, ay = fx - sx, fy - sy
    n = max(math.hypot(ax, ay), 1e-9)
    ox, oy = ax / n * BAY_SIDE_M, ay / n * BAY_SIDE_M
    left = (sx - ox, sy - oy)
    right = (fx + ox, fy + oy)
    back_right = (bx + ax + ox, by + ay + oy)
    back_left = (bx - ox, by - oy)
    return tuple((round(x, 3), round(y, 3)) for x, y in (left, right, back_right, back_left))


# --------------------------------------------------------------------------------------
# A service bay says what it is: its own colours (its signs: ``garage_signs``)
# --------------------------------------------------------------------------------------

BAY_TINT = ((232, 230, 222), (72, 76, 84))
"""Own choice: a service bay's (wall, roof) colours, pale walls under a dark roof, so
it does not read as a bare concrete pen."""
