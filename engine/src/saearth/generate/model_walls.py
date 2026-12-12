"""Flat wall faces of a model, measured from its own triangles.

A name board on a building that a stock model stands in for must hang on a wall of the
model that is drawn, not on the outline of the building that is not (docs/spikes/102).
A stock model's walls are not its bounding box: sheds have roof overhangs, doors,
recessed windows and their own signs. This module finds where a board can sit flat:

- **Faces.** A triangle is a wall triangle when its normal is horizontal within
  ``VERTICAL_TOL``. Wall triangles in one plane (normals within ``ANGLE_TOL_DEG``,
  every vertex within ``PLANE_TOL_M`` of the plane) form a face; the largest triangle
  not yet in a face seeds the next one. Faces under ``MIN_FACE_M2`` are dropped. The
  normal is the triangles' own (their winding): a face looks the way its wall is seen
  from.
- **Free wall.** Each face is rasterised on ``CELL_M`` cells along the wall and up. A
  cell is free when its centre lies in a triangle of the face (so a door or window
  opening cut into the wall is not free) and nothing of the model stands in front of
  it: every other triangle with a part more than ``PLANE_TOL_M`` in front of the plane
  blocks the box of that part, seen along the normal, grown by one cell (an awning, a
  sign of the model's own, a porch, the opposite wall of a room for a face that looks
  inward). Triangles marked ``moving`` (a garage door that opens) are never wall and
  block the wall they lie in as well.
- **Panels.** A face that lies up to ``PANEL_PROUD_M`` in front of a larger face that
  looks the same way, within that face's length, is a panel mounted on that wall (the
  model's own sign, a trim) and is dropped: a board never covers it, and the wall
  behind it is not free there.
- **A board's place** (``WallFace.fit``): a rectangle of free cells that holds the board
  and ``MARGIN_M`` around it, not lower than a given height, clear of the boards
  already on the face; of all such places the one nearest a preferred spot (height
  counts double).

Pure geometry on numpy arrays, deterministic (seeds by area then index, places by
cost then row and column).
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass, replace

import numpy as np
from numpy.typing import NDArray

__all__ = [
    "ANGLE_TOL_DEG",
    "CELL_M",
    "MARGIN_M",
    "MIN_FACE_M2",
    "PANEL_PROUD_M",
    "PLANE_TOL_M",
    "WallFace",
    "merge_parts",
    "placed_face",
    "wall_faces",
]

F64 = NDArray[np.float64]

VERTICAL_TOL = 0.03
"""Largest vertical part of a wall triangle's unit normal (about 1.7 degrees)."""
ANGLE_TOL_DEG = 2.0
PLANE_TOL_M = 0.03
"""Own choices: what still counts as one flat wall."""
MIN_FACE_M2 = 6.0
"""Own choice: a smaller face holds no board."""
PANEL_PROUD_M = 0.5
"""Own choice: how far in front of a wall a face still counts as a panel on it."""
CELL_M = 0.1
MARGIN_M = 0.1
"""Own choice: free wall kept around a board."""
Z_WEIGHT = 2.0
"""A metre off the preferred height costs as much as this many metres along the wall."""


@dataclass(frozen=True, eq=False)
class WallFace:
    """One flat wall face with its free cells. ``origin`` + ``along`` * t is the point
    of the wall plane t metres along it; ``normal`` looks out of the wall
    (``normal`` = ``along`` turned clockwise by 90 degrees, as ``signs.wall_front``)."""

    origin: tuple[float, float]
    along: tuple[float, float]
    normal: tuple[float, float]
    z0: float
    """Height of the bottom of the first row of cells."""
    free: NDArray[np.bool_]
    """(rows up, columns along): wall there and nothing in front of it."""
    area_m2: float
    """Area of the face's triangles."""
    cell: float = CELL_M

    @property
    def length(self) -> float:
        return float(self.free.shape[1]) * self.cell

    @property
    def height(self) -> float:
        return float(self.free.shape[0]) * self.cell

    def along_of(self, xy: tuple[float, float]) -> float:
        """How far along the face the point ``xy`` stands (not clamped)."""
        return (xy[0] - self.origin[0]) * self.along[0] + (xy[1] - self.origin[1]) * self.along[1]

    def point(self, t: float, proud: float = 0.0) -> tuple[float, float]:
        """The point ``t`` metres along the face, ``proud`` metres out of the wall."""
        return (
            self.origin[0] + self.along[0] * t + self.normal[0] * proud,
            self.origin[1] + self.along[1] * t + self.normal[1] * proud,
        )

    def fit(
        self,
        width: float,
        height: float,
        *,
        low_z: float,
        prefer_t: float,
        prefer_z: float,
        taken: Sequence[tuple[float, float, float, float]] = (),
        margin: float = MARGIN_M,
    ) -> tuple[float, float] | None:
        """(t, z) of the middle of a ``width`` x ``height`` board on free wall, its
        bottom at ``low_z`` or higher, clear of ``taken`` (t0, t1, z0, z1 of the boards
        already on the face), nearest (``prefer_t``, ``prefer_z``); None when no place
        holds it."""
        rows, cols = self.free.shape
        wc = math.ceil((width + 2.0 * margin) / self.cell - 1e-9)
        hc = math.ceil((height + 2.0 * margin) / self.cell - 1e-9)
        if wc > cols or hc > rows:
            return None
        ok = self.free.copy()
        for t0, t1, b0, b1 in taken:
            c0 = max(math.floor(t0 / self.cell), 0)
            c1 = min(math.ceil(t1 / self.cell), cols)
            r0 = max(math.floor((b0 - self.z0) / self.cell), 0)
            r1 = min(math.ceil((b1 - self.z0) / self.cell), rows)
            if c0 < c1 and r0 < r1:
                ok[r0:r1, c0:c1] = False
        total = np.zeros((rows + 1, cols + 1), dtype=np.int64)
        total[1:, 1:] = ok.astype(np.int64).cumsum(axis=0).cumsum(axis=1)
        full = (
            total[hc:, wc:] - total[:-hc, wc:] - total[hc:, :-wc] + total[:-hc, :-wc]
        ) == wc * hc
        # The board's middle for each lower-left cell of its rectangle.
        tc = (np.arange(full.shape[1]) + wc / 2.0) * self.cell
        zc = self.z0 + (np.arange(full.shape[0]) + hc / 2.0) * self.cell
        full &= (zc - height / 2.0 >= low_z - 1e-9)[:, None]
        if not full.any():
            return None
        cost = Z_WEIGHT * np.abs(zc - prefer_z)[:, None] + np.abs(tc - prefer_t)[None, :]
        cost = np.where(full, np.round(cost, 6), np.inf)
        r, c = np.unravel_index(int(np.argmin(cost)), cost.shape)
        return float(tc[c]), float(zc[r])


def merge_parts(
    parts: Sequence[tuple[F64, NDArray[np.integer], float, float, float, float]],
) -> tuple[F64, NDArray[np.int64], NDArray[np.int64]]:
    """One mesh from several models: each part is (positions, triangles, x, y, z,
    heading in degrees counter-clockwise) of a model in a common frame. Returns
    (positions, triangles, the part each triangle came from)."""
    pos: list[F64] = []
    tri: list[NDArray[np.int64]] = []
    of: list[NDArray[np.int64]] = []
    base = 0
    for k, (p, t, x, y, z, heading) in enumerate(parts):
        p = np.asarray(p, dtype=np.float64)
        c, s = math.cos(math.radians(heading)), math.sin(math.radians(heading))
        q = np.column_stack(
            [x + p[:, 0] * c - p[:, 1] * s, y + p[:, 0] * s + p[:, 1] * c, z + p[:, 2]]
        )
        pos.append(q)
        tri.append(np.asarray(t, dtype=np.int64).reshape(-1, 3) + base)
        of.append(np.full(len(tri[-1]), k, dtype=np.int64))
        base += len(q)
    if not pos:
        return np.zeros((0, 3)), np.zeros((0, 3), dtype=np.int64), np.zeros(0, dtype=np.int64)
    return np.vstack(pos), np.vstack(tri), np.concatenate(of)


def placed_face(face: WallFace, x: float, y: float, z: float, heading_deg: float) -> WallFace:
    """``face`` of a model placed at (x, y, z), turned counter-clockwise by
    ``heading_deg``."""
    c, s = math.cos(math.radians(heading_deg)), math.sin(math.radians(heading_deg))

    def turn(v: tuple[float, float]) -> tuple[float, float]:
        return (v[0] * c - v[1] * s, v[0] * s + v[1] * c)

    ox, oy = turn(face.origin)
    return replace(
        face,
        origin=(x + ox, y + oy),
        along=turn(face.along),
        normal=turn(face.normal),
        z0=face.z0 + z,
    )


def _in_triangle(u: F64, v: F64, a: F64, b: F64, c: F64) -> NDArray[np.bool_]:
    """Grid points (u[j], v[i]) inside or on the 2D triangle a, b, c."""
    uu, vv = u[None, :], v[:, None]
    d1 = (b[0] - a[0]) * (vv - a[1]) - (b[1] - a[1]) * (uu - a[0])
    d2 = (c[0] - b[0]) * (vv - b[1]) - (c[1] - b[1]) * (uu - b[0])
    d3 = (a[0] - c[0]) * (vv - c[1]) - (a[1] - c[1]) * (uu - c[0])
    eps = 1e-9
    neg = (d1 < -eps) | (d2 < -eps) | (d3 < -eps)
    pos = (d1 > eps) | (d2 > eps) | (d3 > eps)
    inside: NDArray[np.bool_] = ~(neg & pos)
    return inside


def _front_part(tri: F64, depth: F64, limit: float) -> F64 | None:
    """The part of a triangle (3 points) whose ``depth`` is over ``limit``: a polygon
    of up to four points, or None when no part is."""
    inside = depth > limit
    if not inside.any():
        return None
    if inside.all():
        return tri
    out = []
    for k in range(3):
        j = (k + 1) % 3
        if inside[k]:
            out.append(tri[k])
        if inside[k] != inside[j]:
            w = (limit - depth[k]) / (depth[j] - depth[k])
            out.append(tri[k] + (tri[j] - tri[k]) * w)
    return np.array(out)


def wall_faces(
    positions: F64,
    triangles: NDArray[np.integer],
    *,
    moving: NDArray[np.bool_] | None = None,
    min_area: float = MIN_FACE_M2,
    cell: float = CELL_M,
) -> tuple[WallFace, ...]:
    """The flat wall faces of a mesh (see the module docstring), largest first, in the
    mesh's own frame. ``moving``: per triangle, true for parts that move (never wall)."""
    pos = np.asarray(positions, dtype=np.float64)
    tri = np.asarray(triangles, dtype=np.int64)
    if len(tri) == 0:
        return ()
    a, b, c = pos[tri[:, 0]], pos[tri[:, 1]], pos[tri[:, 2]]
    n = np.cross(b - a, c - a)
    twice = np.linalg.norm(n, axis=1)
    area = twice / 2.0
    n = n / np.maximum(twice, 1e-12)[:, None]
    flat = np.hypot(n[:, 0], n[:, 1])
    wall = (area > 1e-6) & (np.abs(n[:, 2]) <= VERTICAL_TOL) & (flat > 0.5)
    still = np.ones(len(tri), dtype=bool)
    if moving is not None:
        still = ~np.asarray(moving, dtype=bool)
        wall &= still
    d2 = np.zeros((len(tri), 2))
    d2[wall] = n[wall, :2] / flat[wall, None]
    unassigned = wall.copy()
    cos_tol = math.cos(math.radians(ANGLE_TOL_DEG))
    out: list[WallFace] = []
    for seed in sorted(np.nonzero(wall)[0].tolist(), key=lambda i: (-float(area[i]), i)):
        if not unassigned[seed]:
            continue
        d = d2[seed]
        off = float(d @ a[seed, :2])
        depth = np.stack([p[:, :2] @ d - off for p in (a, b, c)], axis=1)
        members = unassigned & (d2 @ d >= cos_tol) & (np.abs(depth).max(axis=1) <= PLANE_TOL_M)
        unassigned &= ~members
        face_area = float(area[members].sum())
        if face_area < min_area:
            continue
        along = np.array([-d[1], d[0]])
        idx = np.nonzero(members)[0]
        ts = np.stack([p[idx, :2] @ along for p in (a, b, c)], axis=1)
        zs = np.stack([p[idx, 2] for p in (a, b, c)], axis=1)
        t0, z0 = float(ts.min()), float(zs.min())
        cols = max(math.ceil((float(ts.max()) - t0) / cell - 1e-9), 1)
        rows = max(math.ceil((float(zs.max()) - z0) / cell - 1e-9), 1)
        u = (np.arange(cols, dtype=np.float64) + 0.5) * cell
        v = (np.arange(rows, dtype=np.float64) + 0.5) * cell
        covered = np.zeros((rows, cols), dtype=bool)
        for k in range(len(idx)):
            pu, pv = ts[k] - t0, zs[k] - z0
            c0 = max(math.floor(float(pu.min()) / cell), 0)
            c1 = min(math.ceil(float(pu.max()) / cell), cols)
            r0 = max(math.floor(float(pv.min()) / cell), 0)
            r1 = min(math.ceil(float(pv.max()) / cell), rows)
            if c0 >= c1 or r0 >= r1:
                continue
            covered[r0:r1, c0:c1] |= _in_triangle(
                u[c0:c1],
                v[r0:r1],
                np.array([pu[0], pv[0]]),
                np.array([pu[1], pv[1]]),
                np.array([pu[2], pv[2]]),
            )
        # Whatever stands in front of the plane hides or crosses a board there.
        limit = np.where(still, PLANE_TOL_M, -PLANE_TOL_M)
        for k in np.nonzero(~members & (depth.max(axis=1) > limit))[0]:
            part = _front_part(np.array([a[k], b[k], c[k]]), depth[k], float(limit[k]))
            if part is None:
                continue
            pu = part[:, :2] @ along - t0
            pv = part[:, 2] - z0
            c0 = max(math.floor(float(pu.min()) / cell) - 1, 0)
            c1 = min(math.ceil(float(pu.max()) / cell) + 1, cols)
            r0 = max(math.floor(float(pv.min()) / cell) - 1, 0)
            r1 = min(math.ceil(float(pv.max()) / cell) + 1, rows)
            if c0 < c1 and r0 < r1:
                covered[r0:r1, c0:c1] = False
        origin = d * off + along * t0
        out.append(
            WallFace(
                (float(origin[0]), float(origin[1])),
                (float(along[0]), float(along[1])),
                (float(d[0]), float(d[1])),
                z0,
                covered,
                face_area,
                cell,
            )
        )
    out.sort(key=lambda f: -f.area_m2)
    keep = []
    for i, f in enumerate(out):
        panel = False
        for g in out[:i]:
            if g.area_m2 <= f.area_m2 or f.normal[0] * g.normal[0] + f.normal[1] * g.normal[1] < (
                cos_tol
            ):
                continue
            proud = (f.origin[0] - g.origin[0]) * g.normal[0] + (f.origin[1] - g.origin[1]) * (
                g.normal[1]
            )
            start = g.along_of(f.origin)
            if (
                PLANE_TOL_M < proud <= PANEL_PROUD_M
                and start >= -PANEL_PROUD_M
                and start + f.length <= g.length + PANEL_PROUD_M
            ):
                panel = True
                break
        if not panel:
            keep.append(f)
    return tuple(keep)
