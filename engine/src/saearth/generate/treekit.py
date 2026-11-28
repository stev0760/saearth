"""Trees built by rule for forest stands, in the way the stock trees are built.

The stock trees of the user's install (read at build time, docs/spikes/24-forest-
stands.md) are a trunk with a bark texture and 45 to 180 flat "branch cards": quads
whose texture is a branch sprite with its stem on the left edge (u = 0 at the trunk,
u = 1 at the tip, v across), tilted about halfway between upright and flat. Elms lift
their cards about 50 degrees, pines about 15, spruces droop about 20 below; each model
has 123 to 772 vertices. A forest of them is far beyond the 65,535 vertices a tile
model holds, so a stand tree here is the same build with fewer, larger cards:

- a three-sided trunk (6 vertices, 6 triangles) with the kind's bark look;
- ``cards`` branch cards (4 vertices each, drawn from both sides: 4 triangles) with
  the kind's leaf look, set in a spiral up the crown, each starting at the trunk;
- prelit grey vertex colours darker at the trunk and low in the crown, as the stock
  trees' are, and the stock trees' lighting (ambient and diffuse 1.0).

``tree_template`` makes one shape (a kind, a variant) in metres for the kind's middle
height; ``instance`` places many copies at once (scale, heading, lean) with NumPy.
Every choice is a hash of the kind's name and the variant (``canopy.hash01``), so the
same table gives the same trees on every run.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

from saearth.generate.canopy import hash01
from saearth.generate.forest_style import TreeKind
from saearth.writers.mesh import Material

F64 = NDArray[np.float64]

TRUNK_SIDES = 3
TRUNK_SINK_M = 0.3
"""The trunk starts this far below the seat, so it never floats on a slope."""
TRUNK_TOP_RADIUS = 0.35
"""Top radius as a share of the foot radius."""
BARK_REPEAT_M = 2.0
LEAF_SHADE = (62, 132)
"""Prelit grey at the trunk end and at the tip of a card (stock leaves: 75 to 150 mean)."""
BARK_SHADE = (34, 72)
"""Prelit grey at the foot and the top of the trunk (stock bark: about 105 mean)."""
TONE_SPREAD = 0.12
LEAF_TINT = (0.84, 0.96, 0.80)
"""Prelit colour of the leaves as a share of the grey: the stock leaf textures lit by
the game's ambient light read yellow in a closed canopy (spike 24, run d6b), stock
trees standing alone do not show it."""
BARK_TINT = (1.0, 1.0, 1.04)
TREE_LIGHT = 1.0
"""Ambient and diffuse of the tree materials, as on every stock tree."""


@dataclass(frozen=True, eq=False)
class TreeTemplate:
    """One tree shape at ``height_m``, trunk foot at the origin, +Y its heading."""

    kind: str
    variant: int
    height_m: float
    positions: F64
    """(k, 3)"""
    uvs: F64
    shade: F64
    """(k,) prelit grey before the tree's tone."""
    triangles: NDArray[np.int64]
    """(t, 3) counter-clockwise; cards appear twice, once each way round."""
    face_part: NDArray[np.int64]
    """(t,) 0 bark, 1 leaves."""
    trunk_radius_m: float
    trunk_top_m: float

    @property
    def vertex_count(self) -> int:
        return len(self.positions)


def vertices_per_tree(cards: int) -> int:
    return 2 * TRUNK_SIDES + 4 * cards


def tree_template(kind: TreeKind, variant: int, cards: int) -> TreeTemplate:
    """The shape of one variant of a kind (see the module docstring)."""
    key = f"tree/{kind.name}/{variant}"

    def h(what: str, i: int = 0) -> float:
        return float(hash01(f"{key}/{what}", i))

    lo, hi = kind.height_m
    height = (lo + hi) / 2 * (0.9 + 0.2 * h("height"))
    conifer = kind.type == "conifer"
    crown_base = height * (1.0 - kind.crown)
    spread = kind.spread * height * (0.85 + 0.3 * h("spread"))
    trunk_r = kind.trunk_m * (0.85 + 0.3 * h("trunk"))
    trunk_top = height * (0.8 if conifer else max(0.45, 1.0 - kind.crown * 0.55))
    pos: list[tuple[float, float, float]] = []
    uv: list[tuple[float, float]] = []
    shade: list[float] = []
    tris: list[tuple[int, int, int]] = []
    part: list[int] = []
    # Trunk: a tapering three-sided prism.
    for k in range(TRUNK_SIDES):
        a = 2 * math.pi * k / TRUNK_SIDES + h("trunk_turn") * 2.0
        u = k / TRUNK_SIDES
        pos.append((trunk_r * math.cos(a), trunk_r * math.sin(a), -TRUNK_SINK_M))
        uv.append((u, 0.0))
        shade.append(BARK_SHADE[0])
        r1 = trunk_r * TRUNK_TOP_RADIUS
        pos.append((r1 * math.cos(a), r1 * math.sin(a), trunk_top))
        uv.append((u, (trunk_top + TRUNK_SINK_M) / BARK_REPEAT_M))
        shade.append(BARK_SHADE[1])
    for k in range(TRUNK_SIDES):
        b0, t0 = 2 * k, 2 * k + 1
        b1, t1 = 2 * ((k + 1) % TRUNK_SIDES), 2 * ((k + 1) % TRUNK_SIDES) + 1
        tris += [(b0, b1, t1), (b0, t1, t0)]
        part += [0, 0]
    # Leaf cards: all but the last in a spiral up the crown (golden angle, a seeded
    # start), the last a cap over the top that hides the trunk's tip from above.
    turn = 2 * math.pi * h("turn")
    golden = math.pi * (3 - math.sqrt(5))

    def add_card(
        start: tuple[float, float, float],
        u_vec: tuple[float, float, float],
        v_vec: tuple[float, float, float],
        u0: float,
        shade_at: tuple[float, float],
    ) -> None:
        """A quad from ``start`` (+ ``u0`` of u_vec) along u_vec, centred across v_vec,
        drawn from both sides."""
        base = len(pos)
        for cu, cv in ((0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)):
            off = cv - 0.5
            k = cu - u0
            pos.append(
                (
                    start[0] + k * u_vec[0] + off * v_vec[0],
                    start[1] + k * u_vec[1] + off * v_vec[1],
                    start[2] + k * u_vec[2] + off * v_vec[2],
                )
            )
            uv.append((cu, cv))
            shade.append(shade_at[0] + (shade_at[1] - shade_at[0]) * cu)
        a, b, c, d = base, base + 1, base + 2, base + 3
        tris.extend([(a, b, c), (a, c, d), (a, c, b), (a, d, c)])
        part.extend([1, 1, 1, 1])

    lo_shade, hi_shade = LEAF_SHADE
    for i in range(max(cards - 1, 0)):
        t = (i + 0.5) / max(cards - 1, 1)
        az = turn + i * golden + (h("az", i) - 0.5) * 0.6
        low = t  # 0 low in the crown, 1 high
        tone = (lo_shade + (hi_shade - lo_shade) * 0.35 * low, hi_shade * (0.85 + 0.15 * low))
        hx, hy = -math.sin(az), math.cos(az)
        if kind.form == "clump":
            # A leaf mass standing round the crown, facing out and up.
            r = spread * (0.35 + 0.35 * h("r", i))
            z = crown_base + (height - crown_base) * (0.2 + 0.6 * t)
            size = spread * (1.5 - 0.4 * t) * (0.9 + 0.2 * h("size", i))
            tilt = math.radians(20 + 25 * h("tilt", i))
            # u across (tangent), v from the top of the picture down.
            ox, oy = math.cos(az), math.sin(az)
            ux, uy, uz = hx * size, hy * size, 0.0
            vx = -math.sin(tilt) * ox * size
            vy = -math.sin(tilt) * oy * size
            vz = -math.cos(tilt) * size
            centre = (r * ox, r * oy, z)
            add_card(
                (centre[0] - 0.5 * ux, centre[1] - 0.5 * uy, centre[2]),
                (ux, uy, uz),
                (vx, vy, vz),
                0.0,
                (tone[0] + 20, tone[1]),
            )
            continue
        if conifer:
            z0 = crown_base + (height * 0.95 - crown_base) * t
            length = spread * (1.05 - 0.8 * t) + 0.6
            lift = math.radians(kind.lift_deg + (h("lift", i) - 0.5) * 16)
            width = 0.8 * length
            roll = math.radians(20 + 25 * h("roll", i))
        else:
            z0 = crown_base + (trunk_top - crown_base) * (0.15 + 0.85 * t)
            length = spread * (1.15 - 0.35 * t) * (0.85 + 0.3 * h("len", i))
            lift = math.radians(kind.lift_deg + (t - 0.5) * 30 + (h("lift", i) - 0.5) * 16)
            width = 0.95 * length
            roll = math.radians(30 + 35 * h("roll", i))
        lift = min(lift, math.radians(80))
        ux = math.cos(lift) * math.cos(az)
        uy = math.cos(lift) * math.sin(az)
        uz = math.sin(lift)
        # Up-perpendicular of the branch: U x h.
        px, py, pz = -uz * hy, uz * hx, ux * hy - uy * hx
        vx = (math.cos(roll) * hx + math.sin(roll) * px) * width
        vy = (math.cos(roll) * hy + math.sin(roll) * py) * width
        vz = math.sin(roll) * pz * width
        add_card(
            (0.1 * ux, 0.1 * uy, z0),
            (ux * length, uy * length, uz * length),
            (vx, vy, vz),
            0.0,
            tone,
        )
    # The cap: nearly flat over the top of the crown, centred on the trunk.
    size = spread * (1.7 if kind.form == "clump" else 1.4) * (0.9 + 0.2 * h("cap"))
    if conifer:
        size = spread * 0.9
    az = turn + 0.7
    hx, hy = -math.sin(az), math.cos(az)
    ox, oy = math.cos(az), math.sin(az)
    tilt = math.radians(12 + 10 * h("cap_tilt"))
    vx, vy, vz = ox * math.cos(tilt) * size, oy * math.cos(tilt) * size, -math.sin(tilt) * size
    top = height - (0.3 if conifer else 0.22) * size
    centre = (0.0, 0.0, top)
    add_card(
        (centre[0] - 0.5 * hx * size, centre[1] - 0.5 * hy * size, centre[2]),
        (hx * size, hy * size, 0.0),
        (vx, vy, vz),
        0.0,
        (hi_shade * 0.9, hi_shade),
    )
    return TreeTemplate(
        kind=kind.name,
        variant=variant,
        height_m=height,
        positions=np.array(pos, dtype=np.float64),
        uvs=np.array(uv, dtype=np.float64),
        shade=np.clip(np.array(shade, dtype=np.float64), 0, 255),
        triangles=np.array(tris, dtype=np.int64),
        face_part=np.array(part, dtype=np.int64),
        trunk_radius_m=trunk_r,
        trunk_top_m=trunk_top,
    )


def tree_materials(kind: TreeKind, texture_of: dict[str, str]) -> tuple[Material, Material]:
    """(bark, leaves) materials of a kind; ``texture_of`` maps a look to the texture
    name it has in the map's texture dictionary."""
    return (
        Material(texture=texture_of[kind.bark], ambient=TREE_LIGHT, diffuse=TREE_LIGHT),
        Material(texture=texture_of[kind.leaf], ambient=TREE_LIGHT, diffuse=TREE_LIGHT),
    )


def instance(
    template: TreeTemplate,
    x: F64,
    y: F64,
    z: F64,
    scale: F64,
    heading: F64,
    lean: F64,
    lean_dir: F64,
    tone: F64,
) -> tuple[F64, F64, NDArray[np.uint8], NDArray[np.int64], NDArray[np.int64]]:
    """Copies of a template, in the caller's frame: (positions, uvs, colours, triangles,
    face parts), the triangles indexing the returned positions. Each copy is scaled,
    turned by ``heading`` (radians, about +Z), leaned by ``lean`` (radians) towards
    ``lean_dir`` and set with its trunk foot (before the sink) at (x, y, z)."""
    n = len(x)
    k = template.vertex_count
    ch, sh = np.cos(heading), np.sin(heading)
    rz = np.zeros((n, 3, 3))
    rz[:, 0, 0], rz[:, 0, 1] = ch, -sh
    rz[:, 1, 0], rz[:, 1, 1] = sh, ch
    rz[:, 2, 2] = 1.0
    # Lean: rotate about the horizontal axis perpendicular to lean_dir.
    ax, ay = -np.sin(lean_dir), np.cos(lean_dir)
    c, s = np.cos(lean), np.sin(lean)
    one = 1 - c
    rl = np.zeros((n, 3, 3))
    rl[:, 0, 0] = c + ax * ax * one
    rl[:, 0, 1] = ax * ay * one
    rl[:, 0, 2] = ay * s
    rl[:, 1, 0] = ax * ay * one
    rl[:, 1, 1] = c + ay * ay * one
    rl[:, 1, 2] = -ax * s
    rl[:, 2, 0] = -ay * s
    rl[:, 2, 1] = ax * s
    rl[:, 2, 2] = c
    rot = np.einsum("nij,njk->nik", rl, rz) * scale[:, None, None]
    pos = np.einsum("nij,kj->nki", rot, template.positions)
    pos += np.stack([x, y, z], axis=1)[:, None, :]
    uvs = np.broadcast_to(template.uvs, (n, k, 2))
    grey = np.clip(template.shade[None, :] * tone[:, None], 0, 255)
    leaf = np.arange(k) >= 2 * TRUNK_SIDES
    tint = np.where(leaf[:, None], np.array(LEAF_TINT), np.array(BARK_TINT))
    cols = np.empty((n, k, 4), dtype=np.uint8)
    cols[..., :3] = np.rint(np.clip(grey[..., None] * tint[None, :, :], 0, 255))
    cols[..., 3] = 255
    tris = template.triangles[None, :, :] + (np.arange(n) * k)[:, None, None]
    parts = np.broadcast_to(template.face_part, (n, len(template.face_part)))
    return (
        pos.reshape(-1, 3),
        uvs.reshape(-1, 2),
        cols.reshape(-1, 4),
        tris.reshape(-1, 3),
        parts.reshape(-1),
    )
