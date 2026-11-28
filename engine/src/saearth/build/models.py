"""The map's own models by kind, each within the game's limits by rule
(docs/spikes/27-performance-and-distance.md).

A 250 m tile used to be one model holding its terrain, roads, walks, kerbs, buildings
and forest, which overflowed the game's 65,535 vertices per model in a dense old town
and gave every kind one draw distance. Here a tile gives up to three models, each only
where its kind has geometry:

- ``ground``: terrain, roads, car parks, the rail bed, bridges and roadside structures,
  buildings, business fronts and name signs; its stand-in carries the coarse ground,
  the building masses and the bridge decks;
- ``street``: walks, steps, sidewalks, kerbs and handrails, with their collision; no
  stand-in (stock street furniture has none either);
- ``forest``: the stand trees, their trunk boxes as collision; its own stand-in (the
  crowns), one to one, as the stock tree clumps have.

``split_to_limit`` splits any model that would overflow (drawn vertices, collision
vertices or faces, stand-in vertices) into sub-tiles of the same placement, each with
its share of the stand-in, recursively: a build never fails on the limit. Triangles go
whole to the cell holding their centroid, so the parts meet exactly where they met
before.

Pure computation on meshes in the tile's frame; the pipeline writes the files.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field, replace

import numpy as np

from saearth.writers.mesh import MeshArrays, TriMesh

MODEL_VERTEX_CAP = 64000
"""Most vertices (drawn or collision) and collision faces in one model; the game's
limit is 65,535 (16-bit indices in the model and collision files)."""

KINDS = ("ground", "street", "forest")

Box = tuple[tuple[float, float, float], tuple[float, float, float], int]


@dataclass(frozen=True, eq=False)
class Collision:
    """Collision faces (tile frame) with one surface id per face, and boxes."""

    positions: np.ndarray
    """(n, 3) float64."""
    triangles: np.ndarray
    """(m, 3) int64."""
    materials: np.ndarray
    """(m,) int64 surface ids."""
    boxes: tuple[Box, ...] = ()

    @staticmethod
    def empty() -> Collision:
        return Collision(np.zeros((0, 3)), np.zeros((0, 3), dtype=np.int64), np.zeros(0, np.int64))

    @staticmethod
    def from_trimesh(mesh: TriMesh | None, materials: Sequence[int] | None) -> Collision:
        if mesh is None:
            return Collision.empty()
        mats = [0] * mesh.triangle_count if materials is None else list(materials)
        return Collision(
            np.asarray(mesh.positions, dtype=np.float64).reshape(-1, 3),
            np.asarray(mesh.triangles, dtype=np.int64).reshape(-1, 3),
            np.asarray(mats, dtype=np.int64),
        )

    @property
    def face_count(self) -> int:
        return int(self.triangles.shape[0])

    @property
    def vertex_count(self) -> int:
        return len(np.unique(self.triangles)) if self.face_count else 0

    def join(self, other: Collision) -> Collision:
        base = len(self.positions)
        return Collision(
            np.concatenate([self.positions, other.positions]),
            np.concatenate([self.triangles, other.triangles + base]),
            np.concatenate([self.materials, other.materials]),
            self.boxes + other.boxes,
        )

    def to_trimesh(self) -> TriMesh | None:
        if self.face_count == 0:
            return None
        used = np.unique(self.triangles)
        remap = np.full(len(self.positions), -1, dtype=np.int64)
        remap[used] = np.arange(len(used))
        return TriMesh(
            positions=[tuple(p) for p in self.positions[used].tolist()],
            triangles=[tuple(t) for t in remap[self.triangles].tolist()],
        )


@dataclass(frozen=True, eq=False)
class ModelPart:
    """One model of the map: drawn mesh, collision and an optional stand-in, all in the
    frame of ``origin`` (the placement's position, map coordinates, game Z)."""

    name: str
    kind: str
    tile: int
    origin: tuple[float, float, float]
    mesh: MeshArrays
    collision: Collision
    lod: MeshArrays | None
    bounds: tuple[float, float, float, float]
    """(min x, min y, max x, max y) of the cell this part covers, map coordinates."""
    txd: str = ""
    lod_txd: str = ""
    part: str = ""
    """Suffix of the sub-tile this part is ("" for a whole tile; "a" .. "d" per split)."""
    notes: tuple[str, ...] = field(default_factory=tuple)

    def over_limit(self, cap: int = MODEL_VERTEX_CAP) -> list[str]:
        why = []
        if self.mesh.vertex_count > cap:
            why.append(f"{self.mesh.vertex_count} drawn vertices")
        if self.collision.vertex_count > cap:
            why.append(f"{self.collision.vertex_count} collision vertices")
        if self.collision.face_count > cap:
            why.append(f"{self.collision.face_count} collision faces")
        if self.lod is not None and self.lod.vertex_count > cap:
            why.append(f"{self.lod.vertex_count} stand-in vertices")
        return why


def as_arrays(mesh: TriMesh | MeshArrays) -> MeshArrays:
    return MeshArrays.from_trimesh(mesh) if isinstance(mesh, TriMesh) else mesh


def select_triangles(mesh: MeshArrays, keep: np.ndarray) -> MeshArrays | None:
    """The triangles ``keep`` (boolean per triangle) with only the vertices they use."""
    if not keep.any():
        return None
    tri = mesh.triangles[keep]
    used = np.unique(tri)
    remap = np.full(mesh.vertex_count, -1, dtype=np.int64)
    remap[used] = np.arange(len(used))
    return MeshArrays(
        positions=mesh.positions[used],
        triangles=remap[tri],
        face_materials=mesh.face_materials[keep],
        materials=mesh.materials,
        uvs=None if mesh.uvs is None else mesh.uvs[used],
        colors=None if mesh.colors is None else mesh.colors[used],
        normals=None if mesh.normals is None else mesh.normals[used],
    )


def _cell_of(xy: np.ndarray, bounds: tuple[float, float, float, float], k: int) -> np.ndarray:
    x0, y0, x1, y1 = bounds
    cx = np.clip(np.floor((xy[:, 0] - x0) / (x1 - x0) * k), 0, k - 1).astype(np.int64)
    cy = np.clip(np.floor((xy[:, 1] - y0) / (y1 - y0) * k), 0, k - 1).astype(np.int64)
    return cy * k + cx


def split_once(part: ModelPart, k: int = 2) -> list[ModelPart]:
    """``part`` cut into ``k`` x ``k`` cells of its bounds by triangle centroid (boxes by
    their centre). Empty cells give no part; a cell whose drawn mesh is empty but has
    collision keeps it in a part with the cell's stand-in only if it has one, else the
    collision joins the first part (every face stays somewhere)."""
    ox, oy, _ = part.origin
    x0, y0, x1, y1 = part.bounds

    def cells_of_mesh(mesh: MeshArrays) -> np.ndarray:
        cen = mesh.positions[mesh.triangles].mean(axis=1)[:, :2] + (ox, oy)
        return _cell_of(cen, part.bounds, k)

    draw_cell = cells_of_mesh(part.mesh)
    lod_cell = cells_of_mesh(part.lod) if part.lod is not None else None
    col = part.collision
    col_cell = (
        _cell_of(col.positions[col.triangles].mean(axis=1)[:, :2] + (ox, oy), part.bounds, k)
        if col.face_count
        else np.zeros(0, np.int64)
    )
    box_cell = (
        _cell_of(
            np.array([((a[0] + b[0]) / 2 + ox, (a[1] + b[1]) / 2 + oy) for a, b, _ in col.boxes]),
            part.bounds,
            k,
        )
        if col.boxes
        else np.zeros(0, np.int64)
    )
    out: list[ModelPart] = []
    orphan = Collision.empty()
    letters = "abcdefghijklmnopqrstuvwxyz"
    for c in range(k * k):
        cx, cy = c % k, c // k
        sub = (
            x0 + (x1 - x0) * cx / k,
            y0 + (y1 - y0) * cy / k,
            x0 + (x1 - x0) * (cx + 1) / k,
            y0 + (y1 - y0) * (cy + 1) / k,
        )
        mesh = select_triangles(part.mesh, draw_cell == c)
        sel = col_cell == c
        used = np.unique(col.triangles[sel]) if sel.any() else np.zeros(0, np.int64)
        remap = np.full(len(col.positions), -1, dtype=np.int64)
        remap[used] = np.arange(len(used))
        here = Collision(
            col.positions[used],
            remap[col.triangles[sel]] if sel.any() else np.zeros((0, 3), np.int64),
            col.materials[sel],
            tuple(b for b, bc in zip(col.boxes, box_cell, strict=True) if bc == c),
        )
        if mesh is None:
            if here.face_count or here.boxes:
                orphan = orphan.join(here)
            continue
        lod = (
            select_triangles(part.lod, lod_cell == c)
            if part.lod is not None and lod_cell is not None
            else None
        )
        out.append(
            replace(
                part,
                mesh=mesh,
                collision=here,
                lod=lod,
                bounds=sub,
                part=part.part + letters[c],
            )
        )
    if not out:
        return []
    if orphan.face_count or orphan.boxes:
        out[0] = replace(out[0], collision=out[0].collision.join(orphan))
    return out


def split_to_limit(part: ModelPart, cap: int = MODEL_VERTEX_CAP, depth: int = 0) -> list[ModelPart]:
    """``part`` itself when it fits the limits, else its sub-tiles, each split again
    until it fits (a model of one triangle always fits, so this ends). The parts keep
    the placement and frame; the first keeps the name's place in the tile order."""
    why = part.over_limit(cap)
    if not why:
        return [part]
    if depth > 8:
        raise ValueError(f"{part.name}: cannot split under the limit ({', '.join(why)})")
    pieces = split_once(part, 2)
    if len(pieces) == 1 and pieces[0].mesh.triangle_count == part.mesh.triangle_count:
        # Everything sits in one cell: halve the bounds again (the next level is finer).
        return split_to_limit(pieces[0], cap, depth + 1)
    out: list[ModelPart] = []
    for p in pieces:
        out += split_to_limit(
            replace(p, notes=(*p.notes, f"split from {part.name}: {', '.join(why)}")),
            cap,
            depth + 1,
        )
    return out


def mesh_bounds(mesh: MeshArrays) -> tuple[np.ndarray, np.ndarray]:
    return mesh.positions.min(axis=0), mesh.positions.max(axis=0)


def cells_touched(lo: Sequence[float], hi: Sequence[float], cell: float = 50.0) -> int:
    """World sectors a placed building with this bounding rectangle (map coordinates)
    is filed into: one pointer node each (``CEntity::Add``; 50 m cells over -3000 ..
    2999, 200 m cells for stand-ins)."""
    lx = max(-3000.0, float(lo[0]))
    ly = max(-3000.0, float(lo[1]))
    hx = min(2999.0, float(hi[0]))
    hy = min(2999.0, float(hi[1]))
    if hx < lx or hy < ly:
        return 0
    nx = int(np.floor((hx + 3000.0) / cell)) - int(np.floor((lx + 3000.0) / cell)) + 1
    ny = int(np.floor((hy + 3000.0) / cell)) - int(np.floor((ly + 3000.0) / cell)) + 1
    return nx * ny
