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
from dataclasses import dataclass
from typing import Any

import numpy as np
from numpy.typing import NDArray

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
"""Inside height over the highest ground of the footprint (the stock box reaches 3.5 m
over the floor; the roof stays clear of it)."""
SHELL_SINK_M = 0.3
"""The walls start this far under the lowest ground of the footprint."""
WALL_RGB = (200, 200, 196)


@dataclass(frozen=True)
class GarageShell:
    name: str
    footprint: str
    origin: tuple[float, float, float]
    mesh: TriMesh
    door: tuple[float, float, float, float] | None
    """Where a stock garage door stands: (x, y, z, heading in degrees), the middle of the
    open side at floor level, facing out."""
    sign: TriMesh | None = None
    """A service bay's name board over its opening (same origin as ``mesh``), drawn
    only: no collision."""
    sign_name: str = ""


def shell_mesh(
    shell: Sequence[tuple[float, float]],
    ground: Callable[[float, float], float],
    tint: tuple[tuple[int, int, int], tuple[int, int, int]] | None = None,
) -> tuple[TriMesh, tuple[float, float, float], tuple[float, float, float, float]]:
    """Walls on the three closed sides of ``shell`` (open side first: left, right, then
    back right, back left) and a flat roof, as one mesh with its own collision; UV in
    metres over ``WALL_LOOK``'s tile. ``tint``: the (wall, roof) colours of the house a
    garage is built onto, so it reads as part of it (else the plain wall look). Returns
    the mesh (relative to its origin), the origin and the door spot."""
    (lx, ly), (rx, ry), (brx, bry), (blx, bly) = shell
    zs = [float(ground(x, y)) for x, y in shell]
    floor = min(zs)
    z0 = floor - SHELL_SINK_M
    z1 = max(zs) + SHELL_CLEAR_M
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
    # The roof: a slab whose top and underside are both solid (walkable on top).
    paint[0] = roof_c
    for z in (z1, z1 + SHELL_ROOF_M):
        quad((lx, ly, z), (rx, ry, z), (brx, bry, z), (blx, bly, z))
    mesh = TriMesh(
        positions=positions,
        triangles=tris,
        uvs=uvs,
        colors=colours,
        material=Material(texture=WALL_TEXTURE),
    )
    mx, my = (lx + rx) / 2.0, (ly + ry) / 2.0
    # Facing out of the open side (the game's heading: 0 north, 90 west).
    heading = math.degrees(math.atan2(-(mx - cx), my - cy))
    door = (round(mx, 3), round(my, 3), round(floor, 3), round(heading % 360.0, 3))
    return mesh, (round(cx, 3), round(cy, 3), round(floor, 3)), door


def plan_shells(
    supports: Sequence[tuple[str, Sequence[tuple[float, float]]]],
    ground: Callable[[float, float], float],
    tints: Mapping[str, tuple[tuple[int, int, int], tuple[int, int, int]]] | None = None,
    doorless: frozenset[str] = frozenset(),
    signs: Mapping[str, str] | None = None,
) -> tuple[GarageShell, ...]:
    """One drive-in garage per (footprint id, shell rectangle), in footprint-id order;
    ``tints``: footprint id -> (wall, roof) colours of the house it is built onto;
    ``doorless``: footprint ids that get no stock door (a Pay 'n' Spray bay);
    ``signs``: footprint id -> the texture of the name board over its opening (a
    service bay: without one nothing says what the bay is)."""
    out: list[GarageShell] = []
    for fid, shell in sorted(supports, key=lambda t: t[0]):
        mesh, origin, door = shell_mesh(shell, ground, (tints or {}).get(fid))
        name = (SHELL_PREFIX + _short(fid))[:23]
        texture = (signs or {}).get(fid)
        out.append(
            GarageShell(
                name,
                fid,
                origin,
                mesh,
                None if fid in doorless else door,
                None if texture is None else bay_sign_mesh(shell, ground, texture),
                "" if texture is None else (SIGN_PREFIX + _short(fid))[:23],
            )
        )
    return tuple(out)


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
"""A drive-in bay's walls stand this far out from its garage box on each side."""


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
# A service bay says what it is: a name board over the opening, and its own colours
# --------------------------------------------------------------------------------------

SIGN_PREFIX = "saegn_"
SIGN_HEIGHT_M = 1.1
"""Own choice: the board stands this high on the front edge of the bay's roof, over the
whole width of the opening, clear of anything that drives in."""
SIGN_OUT_M = 0.06
"""The board stands this far in front of the roof's edge (no shimmer against it)."""
SIGN_PX = (512, 128)
SIGN_BOARD_RGB = (176, 28, 36)
SIGN_TEXT_RGB = (255, 255, 255)
BAY_TINT = ((238, 234, 222), (176, 28, 36))
"""Own choice: a service bay's (wall, roof) colours, pale walls under a red roof and
board, so it does not read as a bare concrete pen (owner, 2026-11-29: "not clear what
it is, and says pay n spray nowhere")."""
BAY_SIGNS = {"pay_n_spray": ("Pay 'n' Spray", "sae_gs_spray")}
"""Garage service -> (the words on its bay's board, the texture's name). The words are
the stock game's own name for the service, drawn with the tool's font."""


def bay_sign_for(footprint: str) -> tuple[str, str] | None:
    """(words, texture name) of the board of the bay with this footprint id
    (``bay:<pick id>`` or ``built-bay:<pick id>``, a pick id being
    ``<service>/<candidate>``), or None when its service has no board."""
    _, _, pick = footprint.partition(":")
    return BAY_SIGNS.get(pick.split("/", 1)[0])


def bay_sign_mesh(
    shell: Sequence[tuple[float, float]],
    ground: Callable[[float, float], float],
    texture: str,
) -> TriMesh:
    """The board over a bay's opening: the picture on the side seen from the street
    (left to right as read from there), plain on the back; relative to the origin
    ``shell_mesh`` gives the same shell."""
    (lx, ly), (rx, ry), (brx, bry), (blx, bly) = shell
    zs = [float(ground(x, y)) for x, y in shell]
    floor = min(zs)
    z0 = max(zs) + SHELL_CLEAR_M + SHELL_ROOF_M - floor
    z1 = z0 + SIGN_HEIGHT_M
    cx = (lx + rx + brx + blx) / 4.0
    cy = (ly + ry + bry + bly) / 4.0
    mx, my = (lx + rx) / 2.0, (ly + ry) / 2.0
    n = max(math.hypot(mx - cx, my - cy), 1e-9)
    ox, oy = (mx - cx) / n, (my - cy) / n  # out of the open side
    # Seen from the street, looking in (along -o): the reader's right-hand side.
    right = (-oy, ox)
    ends = [(lx, ly), (rx, ry)]
    ends.sort(key=lambda p: (p[0] - mx) * right[0] + (p[1] - my) * right[1])
    (ax, ay), (bx, by) = ends  # the reader's left end, then right end

    def at(x: float, y: float, z: float, out: float) -> tuple[float, float, float]:
        return (round(x + ox * out - cx, 4), round(y + oy * out - cy, 4), round(z, 4))

    positions = [
        # Front: bottom left, bottom right, top right, top left (anticlockwise from the
        # street). Texture rows run from the top, so V is 0 at the top edge.
        at(ax, ay, z0, SIGN_OUT_M),
        at(bx, by, z0, SIGN_OUT_M),
        at(bx, by, z1, SIGN_OUT_M),
        at(ax, ay, z1, SIGN_OUT_M),
        # Back, a hand's width behind: plain board colour (one corner of the picture).
        at(bx, by, z0, 0.0),
        at(ax, ay, z0, 0.0),
        at(ax, ay, z1, 0.0),
        at(bx, by, z1, 0.0),
    ]
    plain = (0.004, 0.02)
    uvs = [(0.0, 1.0), (1.0, 1.0), (1.0, 0.0), (0.0, 0.0), plain, plain, plain, plain]
    tris = [(0, 1, 2), (0, 2, 3), (4, 5, 6), (4, 6, 7)]
    return TriMesh(
        positions=positions,
        triangles=tris,
        uvs=uvs,
        colors=[(255, 255, 255, 255)] * len(positions),
        material=Material(texture=texture),
    )


def bay_sign_picture(words: str, fonts: Any) -> NDArray[np.uint8]:
    """The board's picture (``SIGN_PX``, RGBA, top row first): the words in the text
    colour on the board colour, inside a thin line of the text colour."""
    from saearth.text.raster import render_line
    from saearth.text.shape import shape_line

    width, height = SIGN_PX
    line = shape_line(words, fonts)
    cover = np.zeros((height, width), dtype=np.float32)
    if line.glyphs and line.width > 0:
        tall = line.ascender - line.descender
        size = min(0.86 * width / line.width, 0.70 * height / tall)
        x0 = (width - line.width * size) / 2.0
        baseline = (height - tall * size) / 2.0 + line.ascender * size
        cover = render_line(line, fonts, size, width, height, x0, baseline)
    edge = 5
    cover[edge : edge + 3, edge : width - edge] = 1.0
    cover[height - edge - 3 : height - edge, edge : width - edge] = 1.0
    cover[edge : height - edge, edge : edge + 3] = 1.0
    cover[edge : height - edge, width - edge - 3 : width - edge] = 1.0
    c = np.clip(cover, 0.0, 1.0)[..., None]
    board = np.array(SIGN_BOARD_RGB, dtype=np.float32)
    ink = np.array(SIGN_TEXT_RGB, dtype=np.float32)
    rgb = board * (1.0 - c) + ink * c
    out = np.empty((height, width, 4), dtype=np.uint8)
    out[..., :3] = np.round(rgb).astype(np.uint8)
    out[..., 3] = 255
    return out
