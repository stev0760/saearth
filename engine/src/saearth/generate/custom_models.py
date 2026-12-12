"""The user's own models in place of generated buildings (decision 0017).

A building whose override-log entry names a model (``model``: ``assets/<sha256>.glb``,
``saearth.generate.building_edits``) is not drawn by the generator; the model stands in
its place instead. The model is made in the map's metres (x east, y north, from the map
centre; the file's own glTF axes are converted on reading) with its floor at z = 0: its
x and y say where it stands, and the build sets its floor on the ground it has and moves
no ground: at the model's first door mark, else at the highest ground along the
building's outline. Geometry below z = 0 (lower storeys on the downhill side) is taken
as made; where a wall still ends above the ground it is continued downward in its own
look (``walkout``), so no blank foundation shows. Its
materials name stock textures (read from the user's own install at build time) and carry
an optional colour.

This module turns a read model into the game mesh: placed at the middle of its
footprint, shaded the way the generated buildings are (prelit colours from the face's
facing to the sun, ``saearth.generate.buildings.SUN``), with a collision mesh of the
same triangles. The game hides the back of every face, so the faces of a
double-sided material (glTF ``doubleSided``, the default of several 3D programs) are
drawn both ways. Plain data in, plain data out; the files are written by
``saearth.build.glue.customglue``.
"""

from __future__ import annotations

import hashlib
import math
import re
from collections.abc import Callable
from dataclasses import dataclass, replace

import numpy as np
from numpy.typing import NDArray

from saearth.catalog.gltfread import GltfModel
from saearth.generate._facademesh import DOOR_WALK_M, DoorSpot
from saearth.writers.mesh import Material, TriMesh

F64 = NDArray[np.float64]

__all__ = [
    "ASSET_RE",
    "DOOR_WALK_M",
    "MAX_OFFSET_M",
    "MAX_TRIANGLES",
    "WALKOUT_MAX_M",
    "CustomPlan",
    "PlacedModel",
    "asset_name",
    "door_on_wall",
    "model_name_for",
    "place_model",
    "walkout",
]

ASSET_RE = re.compile(r"^assets/[0-9a-f]{64}\.glb$")
"""What a ``model`` edit value looks like: the file in the map's ``assets`` folder, named
by the SHA-256 of its bytes (so a build is the same for the same file, rule 8)."""
MAX_TRIANGLES = 20000
"""Own limit for one building model (the generated buildings use a few hundred)."""
MAX_OFFSET_M = 25.0
"""How far the middle of the model may lie from the middle of the building's outline:
further means the model was made in other axes or another place."""
MAX_REACH_M = 250.0
"""Every vertex within this distance of the model's origin (collision limit 256 m)."""
NIGHT_SHARE = 0.45
WALKOUT_MAX_M = 8.0
"""Own choice: the model's own walls are continued at most this far below its floor;
lower, the wall is the plain foundation skirt."""
DOOR_END_M = 1.0
"""A door stands at least this far from the ends of its wall (half a door and a jamb)."""
FLOOR_EPS_M = 0.02
WALL_NORMAL_Z = 0.3
"""A face is a wall when the vertical part of its unit normal is under this."""

SUN = (-0.5, 0.5, 0.7071)
SHADE_BASE, SHADE_GAIN = 0.45, 0.75
"""As ``saearth.generate.buildings`` (kept equal by a test)."""


def asset_name(data: bytes) -> str:
    """The edit value for a model file's bytes."""
    return f"assets/{hashlib.sha256(data).hexdigest()}.glb"


def model_name_for(building_id: str) -> str:
    """A game model name for a building (at most 23 characters, stable)."""
    return "saecm_" + hashlib.sha256(building_id.encode("utf-8")).hexdigest()[:12]


@dataclass(frozen=True)
class PlacedModel:
    building_id: str
    name: str
    mesh: TriMesh
    """Relative to ``origin`` (game axes, metres)."""
    night: NDArray[np.uint8]
    origin_xy: tuple[float, float]
    """Map metres; the z is the floor, set from the ground the build has."""
    top_m: float
    textures: tuple[tuple[str, str | None], ...]
    """(texture name, dictionary hint) the mesh uses."""
    bottom_m: float = 0.0
    """The file's lowest z (0 or above: nothing below the floor)."""
    doors: tuple[tuple[float, float], ...] = ()
    """The model's own door marks (``GltfModel.doors``), relative to ``origin_xy``."""


@dataclass(frozen=True)
class CustomPlan:
    placed: tuple[PlacedModel, ...]
    problems: tuple[tuple[str, str], ...]
    """(building id, why it keeps its generated look)."""
    skirt_tops: tuple[tuple[str, float], ...] = ()
    """(building id, height where the plain foundation skirt starts), set with the
    floors."""
    doors: tuple[DoorSpot, ...] = ()
    """The models' doors, for the door walks and their steps (map metres), set with
    the floors."""
    report: tuple[tuple[tuple[str, object], ...], ...] = ()
    """One row per placed model, as sorted (key, value) pairs: how it stands (for the
    build's model report)."""


def _shade(normal: NDArray[np.float64]) -> float:
    n = normal / max(float(np.linalg.norm(normal)), 1e-12)
    return SHADE_BASE + SHADE_GAIN * max(float(n @ np.asarray(SUN)), 0.0)


def place_model(
    building_id: str, model: GltfModel, centroid: tuple[float, float]
) -> tuple[PlacedModel | None, str | None]:
    """The model as a placed game mesh, or (None, why not) in plain words."""
    tri_count = model.triangle_count
    if tri_count > MAX_TRIANGLES:
        return None, f"the model has {tri_count} triangles, over the limit of {MAX_TRIANGLES}"
    lo, hi = model.bounds()
    cx, cy = round(float(lo[0] + hi[0]) / 2.0, 2), round(float(lo[1] + hi[1]) / 2.0, 2)
    off = math.hypot(cx - centroid[0], cy - centroid[1])
    if off > MAX_OFFSET_M:
        return None, (
            f"the model's middle is {off:.0f} m from the building (made elsewhere, or in "
            "other axes: it must be in the map's metres, x east, y north)"
        )
    if hi[2] - lo[2] < 0.5:
        return None, "the model is flat (under 0.5 m tall)"
    shift = np.array([cx, cy, 0.0])
    positions: list[NDArray[np.float64]] = []
    triangles: list[NDArray[np.int64]] = []
    uvs: list[NDArray[np.float64]] = []
    colours: list[NDArray[np.uint8]] = []
    faces: list[NDArray[np.int64]] = []
    materials: list[Material] = []
    mat_index: dict[tuple[str | None, tuple[int, int, int, int]], int] = {}
    textures: dict[str, str | None] = {}
    count = 0
    for part in model.parts:
        m = part.material
        key = (m.texture, m.color)
        if key not in mat_index:
            mat_index[key] = len(materials)
            materials.append(Material(color=m.color, texture=m.texture))
            if m.texture is not None:
                textures.setdefault(m.texture, m.txd)
        # flat-shaded: every triangle its own three vertices, coloured by its facing
        p = part.positions - shift
        t = part.triangles
        if m.double_sided:
            # The game draws only the front of a face: a two-sided face is drawn twice.
            t = np.concatenate([t, t[:, ::-1]])
        corners = p[t.reshape(-1)]
        n = np.cross(corners[1::3] - corners[0::3], corners[2::3] - corners[0::3])
        k = np.array([_shade(v) for v in n])
        base = (
            np.full((len(t), 3), 255.0)
            if part.colors is None
            else part.colors[t][:, 0, :3].astype(float)
        )
        c = np.clip(np.round(128.0 * (base / 255.0) * k[:, None]), 0, 255)
        col = np.repeat(np.column_stack([c, np.full(len(t), 255.0)]).astype(np.uint8), 3, axis=0)
        positions.append(corners)
        triangles.append(np.arange(len(corners), dtype=np.int64).reshape(-1, 3) + count)
        uvs.append(part.uvs[t.reshape(-1)] if part.uvs is not None else np.zeros((len(corners), 2)))
        colours.append(col)
        faces.append(np.full(len(t), mat_index[key], dtype=np.int64))
        count += len(corners)
    pos = np.concatenate(positions)
    if (
        float(np.abs(pos[:, :2]).max()) > MAX_REACH_M
        or float(np.abs(pos[:, 2]).max()) > MAX_REACH_M
    ):
        return None, f"the model reaches over {MAX_REACH_M:.0f} m from its middle"
    cols = np.concatenate(colours)
    mesh = TriMesh(
        positions=pos.round(4).tolist(),
        triangles=np.concatenate(triangles).tolist(),
        uvs=np.concatenate(uvs).round(5).tolist(),
        colors=cols.tolist(),
        materials=materials,
        face_materials=np.concatenate(faces).tolist(),
    )
    night = cols.copy()
    night[:, :3] = np.round(cols[:, :3] * NIGHT_SHARE)
    return (
        PlacedModel(
            building_id,
            model_name_for(building_id),
            mesh,
            night.astype(np.uint8),
            (cx, cy),
            round(float(hi[2]), 2),
            tuple(sorted(textures.items())),
            round(float(lo[2]), 2),
            tuple((round(d[0] - cx, 3), round(d[1] - cy, 3)) for d in model.doors),
        ),
        None,
    )


def _floor_edges(mesh: TriMesh) -> tuple[F64, F64, F64]:
    """Where the model's upright walls meet the floor (z = 0): starts, ends and outward
    unit normals in the plane (each (n, 2), relative to the model's origin). A wall
    standing on the floor gives its bottom edge; a wall running on below the floor (a
    model with its own lower storeys) gives the line where the floor cuts it."""
    pos = np.asarray(mesh.positions, dtype=np.float64)
    starts: list[F64] = []
    ends: list[F64] = []
    normals: list[F64] = []
    seen: set[tuple[tuple[float, ...], ...]] = set()
    for t in np.asarray(mesh.triangles, dtype=np.int64):
        tri = pos[t]
        # A two-sided face is in the mesh twice (``place_model``), as made first: the
        # way it was made says which way the wall faces.
        key = tuple(sorted(tuple(v) for v in tri.round(3).tolist()))
        if key in seen:
            continue
        seen.add(key)
        z = tri[:, 2]
        n = np.cross(tri[1] - tri[0], tri[2] - tri[0])
        size = float(np.linalg.norm(n))
        flat = float(np.hypot(n[0], n[1]))
        if size < 1e-9 or abs(n[2]) / size >= WALL_NORMAL_Z or flat < 1e-9:
            continue
        on_floor = np.abs(z) <= FLOOR_EPS_M
        if int(on_floor.sum()) == 2 and float(z.max()) >= 0.3:
            k = int(np.flatnonzero(~on_floor)[0])
            a, b = tri[(k + 1) % 3][:2], tri[(k + 2) % 3][:2]
        elif float(z.min()) < -FLOOR_EPS_M and float(z.max()) > FLOOR_EPS_M:
            cut = [
                (p + (q - p) * (p[2] / (p[2] - q[2])))[:2]
                for p, q in ((tri[0], tri[1]), (tri[1], tri[2]), (tri[2], tri[0]))
                if (p[2] < 0.0) != (q[2] < 0.0)
            ]
            if len(cut) != 2:
                continue
            a, b = cut
        else:
            continue
        if float(np.hypot(*(b - a))) < 1e-6:
            continue
        starts.append(a)
        ends.append(b)
        normals.append(n[:2] / flat)
    if not starts:
        return np.zeros((0, 2)), np.zeros((0, 2)), np.zeros((0, 2))
    return np.array(starts), np.array(ends), np.array(normals)


def door_on_wall(
    mesh: TriMesh, at: tuple[float, float], facing: tuple[float, float] | None = None
) -> tuple[float, float, float, float] | None:
    """(x, y, nx, ny): the point of the model's walls at floor height nearest ``at``
    (relative to the model's origin) and the way that wall faces, or None (no wall
    stands on the floor). With ``facing`` only walls facing that way count, when there
    are any. The point keeps ``DOOR_END_M`` from the wall's ends where the wall is long
    enough."""
    a, b, n = _floor_edges(mesh)
    if not len(a):
        return None
    if facing is not None:
        ok = n @ np.asarray(facing, dtype=np.float64) > 0.5
        if ok.any():
            a, b, n = a[ok], b[ok], n[ok]
    d = b - a
    length = np.maximum(np.hypot(d[:, 0], d[:, 1]), 1e-9)
    t = ((np.asarray(at, dtype=np.float64) - a) * d).sum(axis=1) / (length * length)
    margin = np.minimum(DOOR_END_M / length, 0.5)
    t = np.clip(t, margin, 1.0 - margin)
    pts = a + t[:, None] * d
    k = int(np.argmin(np.hypot(pts[:, 0] - at[0], pts[:, 1] - at[1])))
    return float(pts[k, 0]), float(pts[k, 1]), float(n[k, 0]), float(n[k, 1])


def walkout(
    p: PlacedModel, depth_at: Callable[[F64, F64, float], float]
) -> tuple[PlacedModel, float]:
    """The model with its walls continued down to the ground. Under every upright wall
    triangle whose level bottom edge is free (no wall below it) and lies at or below the
    floor, a quad goes down by ``depth_at(a, b, z)`` (the edge's ends relative to the
    model's origin and its height over the floor; 0 or less: nothing), at most
    ``WALKOUT_MAX_M``, in the wall's own material, colours and night colours, its
    texture carried on at the same scale. Returns (model, deepest continuation)."""
    mesh = p.mesh
    pos = np.asarray(mesh.positions, dtype=np.float64)
    uv = np.asarray(mesh.uvs, dtype=np.float64)
    col = np.asarray(mesh.colors, dtype=np.uint8)
    tris = np.asarray(mesh.triangles, dtype=np.int64)
    fmat = list(mesh.face_materials or [0] * len(tris))

    def edge_key(a: F64, b: F64) -> tuple[tuple[float, ...], ...]:
        return tuple(sorted((tuple(a.round(3).tolist()), tuple(b.round(3).tolist()))))

    # Upright triangles (a two-sided face counts once), and how many use each edge.
    walls: list[int] = []
    seen: set[tuple[tuple[float, ...], ...]] = set()
    uses: dict[tuple[tuple[float, ...], ...], int] = {}
    for f, t in enumerate(tris):
        tri = pos[t]
        n = np.cross(tri[1] - tri[0], tri[2] - tri[0])
        size = float(np.linalg.norm(n))
        if size < 1e-9 or abs(n[2]) / size >= WALL_NORMAL_Z:
            continue
        key = tuple(sorted(tuple(v) for v in tri.round(3).tolist()))
        if key not in seen:
            seen.add(key)
            for i in range(3):
                e = edge_key(tri[i], tri[(i + 1) % 3])
                uses[e] = uses.get(e, 0) + 1
        walls.append(f)
    new_pos: list[NDArray[np.float64]] = []
    new_uv: list[NDArray[np.float64]] = []
    new_col: list[NDArray[np.uint8]] = []
    new_night: list[NDArray[np.uint8]] = []
    new_tri: list[tuple[int, int, int]] = []
    new_mat: list[int] = []
    count = len(pos)
    deepest = 0.0
    for f in walls:
        t = tris[f]
        z = pos[t, 2]
        k = int(np.argmax(z))
        ia, ib, ic = int(t[(k + 1) % 3]), int(t[(k + 2) % 3]), int(t[k])
        a, b, c = pos[ia], pos[ib], pos[ic]
        edge = b - a
        length = float(np.hypot(edge[0], edge[1]))
        low = float(a[2])
        if (
            abs(float(b[2]) - low) > FLOOR_EPS_M
            or low > FLOOR_EPS_M
            or c[2] - low < 0.3
            or length < 0.05
            or uses.get(edge_key(a, b), 0) != 1
        ):
            continue
        d = min(float(depth_at(a[:2], b[:2], low)), WALKOUT_MAX_M)
        if d <= 0.05:
            continue
        # The face's own texture map, as u, v = uv_a + du * (along the edge) + dv * z.
        du = (uv[ib] - uv[ia]) / length
        along = float((c[:2] - a[:2]) @ edge[:2]) / length
        dv = (uv[ic] - uv[ia] - du * along) / float(c[2] - low)
        down = np.array([0.0, 0.0, d])
        new_pos += [a - down, b - down, b, a]
        new_uv += [uv[ia] - dv * d, uv[ib] - dv * d, uv[ib], uv[ia]]
        new_col += [col[ia]] * 4
        new_night += [p.night[ia]] * 4
        new_tri += [(count, count + 1, count + 2), (count, count + 2, count + 3)]
        new_mat += [fmat[f], fmat[f]]
        count += 4
        deepest = max(deepest, d)
    if not new_tri:
        return p, 0.0
    out = TriMesh(
        positions=np.concatenate([pos, np.array(new_pos)]).round(4).tolist(),
        triangles=[(int(t[0]), int(t[1]), int(t[2])) for t in tris] + new_tri,
        uvs=np.concatenate([uv, np.array(new_uv)]).round(5).tolist(),
        colors=np.concatenate([col, np.array(new_col, dtype=np.uint8)]).tolist(),
        materials=mesh.materials,
        face_materials=fmat + new_mat,
    )
    night = np.concatenate([p.night, np.array(new_night, dtype=np.uint8)])
    return replace(p, mesh=out, night=night), round(deepest, 3)
