"""COL3 writer: one collision model with a face mesh (San Andreas PC).

The byte layout is rwfury's (``Col.to_bytes``), which reproduced most stock COL3
models byte for byte in the audit. This module adds what rwfury does not check or
compute: vertex range, counts, names, bounds, face order and unused vertices.

COL3 stores vertices as int16 in 1/128 m, so every vertex must lie within about
+-256 m of the model origin. Meshes must be built around a local origin (tile centre,
including a local Z); out-of-range input raises instead of being clamped.

Faces of zero area (after quantisation) are left out. The game computes each face's
plane when it loads the model; for a zero-area face the normal comes out as the unit
x axis, and a face whose corners share y and z then passes the game's inside test
everywhere on the plane x = const: an invisible north-south wall across the whole model
(seen in game, docs/spikes/13-invisible-walls.md). Other zero-area faces act as thin
line segments. Neither is ever wanted, so ``build_col_model`` drops them all.

Boxes (axis-aligned, one surface each: tree trunks) and spheres (one surface each:
the posts of signs that knock over, docs/spikes/44-knock-over-signs.md) are written
when given. Not written: the shadow mesh.

Face groups: a model with more than ``FACE_GROUP_MIN`` faces carries them, as every
stock model of that size does (docs/spikes/rwfury-audit.md): the faces are ordered into
groups of at most ``FACE_GROUP_MAX`` neighbouring faces (``group_faces``: halves at the
median along the longest side, recursively), each with its bounding box. The game tests
a ped's or vehicle's bounding sphere against the group boxes first and only then the
faces of the groups it touches (gta-reversed ``CCollision::ProcessColModels``);
without groups it tests every face of a model every frame, which made collision the
largest single cost of the town's frame time (docs/spikes/28-town-draw-calls.md).
Line tests (``ProcessVerticalLine``, ``ProcessLineOfSight``) do not use the groups.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from pathlib import Path

import numpy as np
from rwfury import Col, ColBounds, ColBox, ColFace, ColFaceGroup, ColModel, ColSphere, ColSurface

from ._rwnames import check_model_name
from .mesh import TriMesh, Vec3

COL_SCALE = 128.0
COL_LIMIT_M = 32767 / COL_SCALE  # 255.99 m
MAX_FACES = 0xFFFF  # u16 face count in the header
MAX_VERTICES = 0xFFFF  # u16 vertex indices
MAX_BOXES = 0xFFFF  # u16 box count in the header
MAX_SPHERES = 0xFFFF  # u16 sphere count in the header
# The bounding box is written this much larger than the vertices on every side. The game
# treats a model's box as open at its faces: a vertical line exactly on a tile seam
# (x or y a multiple of 250 m) missed both tiles, while lines 1 cm off the seam and on
# shared edges inside a tile hit (docs/spikes/13-invisible-walls.md).
BOUNDS_PAD_M = 0.05
# Most common face light byte in stock SA COL3 faces (sampled). Effect not verified in game.
DEFAULT_FACE_LIGHT = 15
FACE_GROUP_MIN = 80
"""Models with more faces than this carry face groups (as every stock model does)."""
FACE_GROUP_MAX = 50
"""Most faces in one group (stock groups hold at most 50, median about 31)."""
FACE_GROUP_PAD_M = BOUNDS_PAD_M
"""Group boxes are written this much larger than their faces on every side (the
model's box is open at its faces in line tests, docs/spikes/13-invisible-walls.md)."""


def group_faces(
    vertices: Sequence[Vec3], faces: Sequence[tuple[int, int, int]], limit: int = FACE_GROUP_MAX
) -> tuple[list[int], list[tuple[Vec3, Vec3, int, int]]]:
    """Face groups for a face list: (the new face order as indices into ``faces``, and
    per group (box min, box max, first, last) with first and last inclusive positions
    in that order). Groups are the leaves of a median split of the face centres along
    the longest side of their spread, until a leaf holds at most ``limit`` faces.
    Deterministic: ties go by the face's index."""
    if limit < 1:
        raise ValueError("face group limit must be at least 1")
    n = len(faces)
    if n == 0:
        return [], []
    # Arrays give the same numbers as the per-face Python sums and comparisons: each
    # centre is (a + b + c) / 3 in that order, minima and maxima are exact, and the
    # sort is by (centre, face index) as before.
    vert = np.asarray(vertices, dtype=np.float64).reshape(-1, 3)
    tri = np.asarray(faces, dtype=np.int64).reshape(-1, 3)
    corner = vert[tri]
    centres = (corner[:, 0] + corner[:, 1] + corner[:, 2]) / 3.0
    order: list[int] = []
    groups: list[tuple[Vec3, Vec3, int, int]] = []
    stack = [np.arange(n, dtype=np.int64)]
    while stack:
        idx = stack.pop()
        if len(idx) <= limit:
            first = len(order)
            order.extend(idx.tolist())
            pts = corner[idx].reshape(-1, 3)
            lo = tuple((pts.min(axis=0) - FACE_GROUP_PAD_M).tolist())
            hi = tuple((pts.max(axis=0) + FACE_GROUP_PAD_M).tolist())
            groups.append((lo, hi, first, len(order) - 1))
            continue
        cen = centres[idx]
        spread = (cen.max(axis=0) - cen.min(axis=0)).tolist()
        axis = max(range(3), key=lambda k: (spread[k], -k))
        idx = idx[np.lexsort((idx, cen[:, axis]))]
        half = len(idx) // 2
        # Second half pushed first, so the first half is taken (and numbered) first.
        stack.append(idx[half:])
        stack.append(idx[:half])
    return order, groups


def _quantise(v: float, axis: str, index: int) -> float:
    q = round(v * COL_SCALE)
    if not -32768 <= q <= 32767:
        raise ValueError(
            f"vertex {index} {axis}={v:.3f} m is outside the COL3 range of +-{COL_LIMIT_M:.2f} m "
            "around the model origin; build the mesh around a local origin"
        )
    return q / COL_SCALE


def _cross_is_zero(a: Vec3, b: Vec3, c: Vec3) -> bool:
    """True when the triangle has zero area. Exact for quantised corners: differences are
    multiples of 1/128 m, so the products are exact in floating point."""
    ux, uy, uz = b[0] - a[0], b[1] - a[1], b[2] - a[2]
    vx, vy, vz = c[0] - a[0], c[1] - a[1], c[2] - a[2]
    return uy * vz - uz * vy == 0 and uz * vx - ux * vz == 0 and ux * vy - uy * vx == 0


def degenerate_faces(mesh: TriMesh) -> list[int]:
    """Indices of the triangles that have zero area once quantised to the COL3 grid (the
    faces ``build_col_model`` leaves out). Raises like ``build_col_model`` for corners out
    of range."""
    cache: dict[int, Vec3] = {}

    def q(i: int) -> Vec3:
        if i not in cache:
            x, y, z = mesh.positions[i]
            cache[i] = (_quantise(x, "x", i), _quantise(y, "y", i), _quantise(z, "z", i))
        return cache[i]

    return [k for k, (a, b, c) in enumerate(mesh.triangles) if _cross_is_zero(q(a), q(b), q(c))]


def _byte(value: int, what: str) -> int:
    if not 0 <= value <= 255:
        raise ValueError(f"{what} must be 0..255, got {value}")
    return value


def build_col_model(
    mesh: TriMesh | None,
    *,
    model_name: str,
    materials: Sequence[int] | None = None,
    light: int = DEFAULT_FACE_LIGHT,
    cover: Sequence[Vec3] = (),
    boxes: Sequence[tuple[Vec3, Vec3, int]] = (),
    spheres: Sequence[tuple[Vec3, float, int]] = (),
) -> ColModel:
    """The rwfury model ``write_col`` serialises. Exposed for tests and inspection.

    Faces of zero area after quantisation are dropped (see the module notes); the result
    may therefore hold fewer faces than ``mesh`` has triangles. Raises if none is left.

    ``cover``: further points the bounds must enclose, such as everything the model
    draws. The game files a placed building into its world sectors by its collision
    box and streams a model only while one of its sectors is near the camera, so a
    model that draws outside its collision box (a large building drawn whole by the
    tile of its centroid, its collision split between tiles) is dropped while the
    player stands beside it (docs/spikes/22-junction-mouths.md).

    ``boxes``: axis-aligned boxes as (min corner, max corner, surface material), kept
    in the given order (stock trees collide as one such box round the trunk). The
    game tests every box of a model against a vehicle's or ped's bounding sphere and
    keeps the first 64 that touch it (gta-reversed ``CCollision::ProcessColModels``).

    ``spheres``: (centre, radius, surface material). A model that moves (a dummy freed
    by a hit) needs them: ``ProcessColModels`` tests the moving model's spheres and lines
    against the other model's boxes and faces, never its boxes against faces, so a model
    with boxes only falls through the ground once it moves."""
    check_model_name(model_name)
    _byte(light, "face light")
    if mesh is None:
        # Boxes only (a forest patch's trunks): no faces, bounds from boxes and cover.
        if not boxes and not cover and not spheres:
            raise ValueError(f"{model_name}: no faces, boxes or cover points")
        return _with_boxes(model_name, [], [], boxes, cover, light, spheres)
    if materials is None:
        materials = [0] * mesh.triangle_count
    if len(materials) != mesh.triangle_count:
        raise ValueError(f"{len(materials)} face materials for {mesh.triangle_count} triangles")
    if mesh.triangle_count > MAX_FACES:
        raise ValueError(f"{mesh.triangle_count} faces; a COL3 model holds at most 65535")

    fast = _faces_fast(mesh, materials, light)
    if fast is not None:
        kept_vertices, kept_faces, cloud = fast
        model = _with_boxes(
            model_name, kept_vertices, kept_faces, boxes, cover, light, spheres, cloud
        )
        if len(kept_faces) > FACE_GROUP_MIN:
            order, groups = group_faces(kept_vertices, [(f.a, f.b, f.c) for f in kept_faces])
            model.faces = [kept_faces[i] for i in order]
            model.face_groups = [
                ColFaceGroup(min=lo_g, max=hi_g, start_face=first, end_face=last)
                for lo_g, hi_g, first, last in groups
            ]
        return model

    for i, m in enumerate(materials):
        _byte(int(m), f"face {i} material")
    dropped = set(degenerate_faces(mesh))
    kept = [
        (tri, m)
        for k, (tri, m) in enumerate(zip(mesh.triangles, materials, strict=True))
        if k not in dropped
    ]
    if not kept:
        raise ValueError(f"{model_name}: every face has zero area")

    # Keep only referenced vertices, in input order, so the file holds no unused
    # vertices (readers infer the vertex count from the highest face index).
    used = sorted({i for tri, _ in kept for i in tri})
    remap = {old: new for new, old in enumerate(used)}
    if len(remap) > MAX_VERTICES:
        raise ValueError(f"{len(remap)} vertices; a COL3 model holds at most 65535")
    vertices: list[Vec3] = []
    for old in remap:
        x, y, z = mesh.positions[old]
        vertices.append((_quantise(x, "x", old), _quantise(y, "y", old), _quantise(z, "z", old)))

    # Stock SA COL3 faces are stored clockwise seen from the front (the cross product
    # (b - a) x (c - a) points into the surface), the opposite of the DFF order. A
    # counter-clockwise TriMesh triangle (a, b, c) is therefore stored as (a, c, b).
    faces = [
        ColFace(
            a=remap[a],
            b=remap[c],
            c=remap[b],
            material=int(m),
            light=light,
        )
        for (a, b, c), m in kept
    ]

    model = _with_boxes(model_name, vertices, faces, boxes, cover, light, spheres)
    if len(faces) > FACE_GROUP_MIN:
        order, groups = group_faces(vertices, [(f.a, f.b, f.c) for f in faces])
        model.faces = [faces[i] for i in order]
        model.face_groups = [
            ColFaceGroup(min=lo_g, max=hi_g, start_face=first, end_face=last)
            for lo_g, hi_g, first, last in groups
        ]
    return model


def _faces_fast(
    mesh: TriMesh, materials: Sequence[int], light: int
) -> tuple[list[Vec3], list[ColFace], np.ndarray] | None:
    """The kept vertices and faces ``build_col_model`` makes, computed on arrays, plus
    the vertices as an array; None when a material or a corner is out of range (the
    per-face code then raises its precise error) or when no face is left.

    The same numbers: ``np.rint`` rounds half to even like ``round`` (on the same
    product), the zero-area test is the same expression per face, a rounded -0 is made
    +0 as ``round`` gives, and vertices keep the order of their index."""
    try:
        mats = np.array([int(m) for m in materials], dtype=np.int64)
    except Exception:  # the per-face check raises the precise error
        return None
    if mats.size and (mats.min() < 0 or mats.max() > 255):
        return None
    pos = np.array(mesh.positions, dtype=np.float64).reshape(-1, 3)
    tri = np.array(mesh.triangles, dtype=np.int64).reshape(-1, 3)
    used = np.unique(tri)
    q = np.rint(pos[used] * COL_SCALE) + 0.0
    if not ((q >= -32768) & (q <= 32767)).all():
        return None
    quant = np.zeros_like(pos)
    quant[used] = q / COL_SCALE
    a, b, c = quant[tri[:, 0]], quant[tri[:, 1]], quant[tri[:, 2]]
    ux, uy, uz = b[:, 0] - a[:, 0], b[:, 1] - a[:, 1], b[:, 2] - a[:, 2]
    vx, vy, vz = c[:, 0] - a[:, 0], c[:, 1] - a[:, 1], c[:, 2] - a[:, 2]
    zero = (uy * vz - uz * vy == 0) & (uz * vx - ux * vz == 0) & (ux * vy - uy * vx == 0)
    keep = ~zero
    if not keep.any():
        return None
    kept = tri[keep]
    corners = np.unique(kept)
    if len(corners) > MAX_VERTICES:
        return None
    remap = np.full(len(pos), -1, dtype=np.int64)
    remap[corners] = np.arange(len(corners))
    cloud = quant[corners]
    vertices: list[Vec3] = list(map(tuple, cloud.tolist()))
    r = remap[kept]
    # Stored clockwise from the front: a counter-clockwise (a, b, c) becomes (a, c, b).
    faces = [
        ColFace(a=fa, b=fb, c=fc, material=m, light=light)
        for fa, fc, fb, m in zip(
            r[:, 0].tolist(), r[:, 1].tolist(), r[:, 2].tolist(), mats[keep].tolist(), strict=True
        )
    ]
    return vertices, faces, cloud


def _with_boxes(
    model_name: str,
    vertices: list[Vec3],
    faces: list[ColFace],
    boxes: Sequence[tuple[Vec3, Vec3, int]],
    cover: Sequence[Vec3],
    light: int,
    spheres: Sequence[tuple[Vec3, float, int]] = (),
    cloud: np.ndarray | None = None,
) -> ColModel:
    if len(spheres) > MAX_SPHERES:
        raise ValueError(f"{len(spheres)} spheres; a COL3 model holds at most 65535")
    col_spheres = []
    sphere_corners: list[Vec3] = []
    for k, (c, r, m) in enumerate(spheres):
        _byte(int(m), f"sphere {k} material")
        if not all(math.isfinite(v) for v in (*c, r)) or r <= 0.0:
            raise ValueError(f"sphere {k} must have a finite centre and a positive radius")
        if max(abs(v) for v in c) + r > COL_LIMIT_M:
            raise ValueError(f"sphere {k} reaches outside +-{COL_LIMIT_M:.2f} m of the origin")
        ct = (float(c[0]), float(c[1]), float(c[2]))
        col_spheres.append(
            ColSphere(center=ct, radius=float(r), surface=ColSurface(material=int(m), light=light))
        )
        sphere_corners += [
            (ct[0] - r, ct[1] - r, ct[2] - r),
            (ct[0] + r, ct[1] + r, ct[2] + r),
        ]
    if len(boxes) > MAX_BOXES:
        raise ValueError(f"{len(boxes)} boxes; a COL3 model holds at most 65535")
    col_boxes = []
    corners: list[Vec3] = []
    for k, (lo_b, hi_b, m) in enumerate(boxes):
        _byte(int(m), f"box {k} material")
        values = (*lo_b, *hi_b)
        if not all(math.isfinite(v) for v in values) or any(
            a >= b for a, b in zip(lo_b, hi_b, strict=True)
        ):
            raise ValueError(f"box {k} must have finite corners with min < max")
        if max(abs(v) for v in values) > COL_LIMIT_M:
            raise ValueError(f"box {k} reaches outside +-{COL_LIMIT_M:.2f} m of the origin")
        lo_t = (float(lo_b[0]), float(lo_b[1]), float(lo_b[2]))
        hi_t = (float(hi_b[0]), float(hi_b[1]), float(hi_b[2]))
        col_boxes.append(
            ColBox(min=lo_t, max=hi_t, surface=ColSurface(material=int(m), light=light))
        )
        corners += [lo_t, hi_t]
    corners += sphere_corners
    if cloud is not None:
        # The same bounds from the vertex array: minima and maxima are exact, and the
        # radius is math.dist's over the points within a hair of the farthest one.
        rest = list(cover) + corners
        pts = np.concatenate([cloud, np.array(rest, dtype=np.float64).reshape(-1, 3)])
        p_lo = pts.min(axis=0).tolist()
        p_hi = pts.max(axis=0).tolist()
        lo = (p_lo[0] - BOUNDS_PAD_M, p_lo[1] - BOUNDS_PAD_M, p_lo[2] - BOUNDS_PAD_M)
        hi = (p_hi[0] + BOUNDS_PAD_M, p_hi[1] + BOUNDS_PAD_M, p_hi[2] + BOUNDS_PAD_M)
        centre = ((lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2, (lo[2] + hi[2]) / 2)
        d2 = ((pts - np.array(centre)) ** 2).sum(axis=1)
        far = np.flatnonzero(d2 >= float(d2.max()) * (1 - 1e-9))
        radius = max(math.dist(centre, tuple(pts[i].tolist())) for i in far) + BOUNDS_PAD_M
        return ColModel(
            name=model_name,
            model_id=0,
            version=3,
            bounds=ColBounds(center=centre, radius=radius, min=lo, max=hi),
            spheres=col_spheres,
            boxes=col_boxes,
            vertices=vertices,
            faces=faces,
        )
    xs, ys, zs = zip(*(list(vertices) + list(cover) + corners), strict=True)
    lo = (min(xs) - BOUNDS_PAD_M, min(ys) - BOUNDS_PAD_M, min(zs) - BOUNDS_PAD_M)
    hi = (max(xs) + BOUNDS_PAD_M, max(ys) + BOUNDS_PAD_M, max(zs) + BOUNDS_PAD_M)
    centre = ((lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2, (lo[2] + hi[2]) / 2)
    every = list(vertices) + list(cover) + corners
    radius = max(math.dist(centre, v) for v in every) + BOUNDS_PAD_M
    return ColModel(
        name=model_name,
        model_id=0,
        version=3,
        bounds=ColBounds(center=centre, radius=radius, min=lo, max=hi),
        spheres=col_spheres,
        boxes=col_boxes,
        vertices=vertices,
        faces=faces,
    )


def write_col(
    mesh: TriMesh,
    path: Path,
    *,
    model_name: str,
    materials: Sequence[int] | None = None,
    light: int = DEFAULT_FACE_LIGHT,
) -> None:
    """Write ``mesh`` as a one-model COL3 file.

    ``materials`` is one SA surface material id per triangle (default 0 for all);
    ``light`` is the face light byte used for every face.
    """
    col = Col()
    col.models = [build_col_model(mesh, model_name=model_name, materials=materials, light=light)]
    Path(path).write_bytes(col.to_bytes())
