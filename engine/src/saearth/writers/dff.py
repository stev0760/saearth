"""Static single-atomic DFF writer (RenderWare 3.6.0.3, San Andreas PC).

The RenderWare chunk serialisation is rwfury's (``Dff.to_file``); this module builds
the object it serialises and fills in everything rwfury leaves to the caller: geometry
flags, the bounding sphere, the bin mesh, atomic flags and the frame name. See
``docs/spikes/rwfury-audit.md`` for what rwfury does and does not do.

Output layout: Clump > FrameList (one identity frame named after the model) >
GeometryList (one geometry, one or more materials, BinMesh triangle list with one
split per material) > Atomic (flags 5).

Optional, written after the bin mesh in the stock order (docs/spikes/31): night vertex
colours (0x253F2F9: a non-zero u32, then one RGBA per vertex; the game blends the
prelit colours towards them by the clock) and 2d effects (0x253F2F8,
``saearth.writers.twodfx``). Without them the bytes are rwfury's, as before.

Not written (stock SA static models carry them; assumed not required for a static
object, unverified in game, spike 5): the breakable plugin (0x253F2FD), material
effects, pipeline set and right-to-render plugins.
"""

from __future__ import annotations

import math
import struct
from pathlib import Path

import numpy as np
from rwfury import (
    BinMeshPLG,
    BinMeshSplit,
    Dff,
    DffAtomic,
    DffFrame,
    DffGeometry,
    DffMaterial,
)

from ._rwnames import check_model_name, check_texture_name
from .mesh import Material, MeshArrays, TriMesh, bounding_sphere
from .twodfx import CHUNK_2DFX, Effect, encode_effects

RW_VERSION_3_6_0_3 = 0x1803FFFF  # library-stamped 3.6.0.3, build 0xFFFF, as in stock files

GEO_POSITIONS = 0x02
GEO_TEXTURED = 0x04
GEO_PRELIT = 0x08
GEO_NORMALS = 0x10
GEO_LIGHT = 0x20
GEO_MODULATE_COLOR = 0x40

ATOMIC_COLLISION_TEST = 0x01
ATOMIC_RENDER = 0x04

BIN_MESH_TRIANGLE_LIST = 0
MAX_VERTICES = 0xFFFF  # triangle indices are u16


def geometry_flags(mesh: TriMesh) -> int:
    """RpGeometry flags for a mesh. LIGHT is always set, as on every stock static model."""
    flags = GEO_POSITIONS | GEO_LIGHT
    if mesh.uvs is not None:
        flags |= GEO_TEXTURED
    if mesh.colors is not None:
        flags |= GEO_PRELIT
    if mesh.normals is not None:
        flags |= GEO_NORMALS
    if any(m.color != (255, 255, 255, 255) for m in mesh.material_list()):
        flags |= GEO_MODULATE_COLOR
    return flags


def build_dff(
    mesh: TriMesh,
    *,
    model_name: str,
    ambient: float = 1.0,
    diffuse: float = 1.0,
    max_bounding_radius: float | None = None,
) -> Dff:
    """The rwfury object ``write_dff`` serialises. Exposed for tests and inspection."""
    check_model_name(model_name)
    materials = mesh.material_list()
    for material in materials:
        if material.texture is not None:
            check_texture_name(material.texture)
            if mesh.uvs is None:
                raise ValueError("a textured material needs UVs")
    if mesh.vertex_count > MAX_VERTICES:
        raise ValueError(f"{mesh.vertex_count} vertices; a DFF geometry holds at most 65535")

    centre, radius = bounding_sphere(mesh.positions)
    if max_bounding_radius is not None:
        radius = min(radius, max_bounding_radius)
    face_mats = mesh.face_material_list()
    # One bin-mesh split per material in material order; triangles keep their order
    # inside a split (and in the geometry, where collision materials follow them).
    splits = []
    for index in range(len(materials)):
        indices = [
            i for tri, m in zip(mesh.triangles, face_mats, strict=True) if m == index for i in tri
        ]
        if indices:
            splits.append(BinMeshSplit(material_index=index, indices=indices))
    geometry = DffGeometry(
        flags=geometry_flags(mesh),
        num_uv_sets=1 if mesh.uvs is not None else 0,
        vertices=list(mesh.positions),
        normals=list(mesh.normals) if mesh.normals is not None else [],
        # rwfury's (v1, v2, v3) order is the front-face order: on stock SA models the
        # face normal of (v1, v2, v3) agrees with the stored vertex normals (CCW).
        triangles=[(a, b, c, m) for (a, b, c), m in zip(mesh.triangles, face_mats, strict=True)],
        texcoord_sets=[list(mesh.uvs)] if mesh.uvs is not None else [],
        vertex_colors=list(mesh.colors) if mesh.colors is not None else [],
        materials=[
            DffMaterial(
                color=material.color,
                texture_name=material.texture or "",
                ambient=ambient if material.ambient is None else material.ambient,
                specular=0.0,
                diffuse=diffuse if material.diffuse is None else material.diffuse,
            )
            for material in materials
        ],
        bounding_sphere=(*centre, radius),
        bin_mesh=BinMeshPLG(
            flags=BIN_MESH_TRIANGLE_LIST,
            splits=splits,
        ),
    )
    dff = Dff()
    dff.rw_version = RW_VERSION_3_6_0_3
    dff.frames = [
        DffFrame(
            name=model_name,
            rotation_matrix=(1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0),
            position=(0.0, 0.0, 0.0),
            parent=-1,
        )
    ]
    dff.geometries = [geometry]
    dff.atomics = [
        DffAtomic(frame_index=0, geometry_index=0, flags=ATOMIC_COLLISION_TEST | ATOMIC_RENDER)
    ]
    return dff


def write_dff(
    mesh: TriMesh | MeshArrays,
    path: Path,
    *,
    model_name: str,
    ambient: float = 1.0,
    diffuse: float = 1.0,
    max_bounding_radius: float | None = None,
    night_colors: np.ndarray | None = None,
    effects: list[Effect] | tuple[Effect, ...] = (),
) -> None:
    """Write ``mesh`` as a static San Andreas DFF.

    Vertex colours become prelit colours; a mesh with colours and no texture renders
    as plain vertex colour (times the material colour, if that is not white).

    ``ambient`` and ``diffuse`` are the material's surface lighting coefficients: how
    much of the scene's ambient and directional light is added on top of the vertex
    colours (a material's own values, when set, win).

    ``max_bounding_radius`` caps the bounding sphere stored in the file. The game
    files a long-range object into its grid by that sphere, so one at the edge of the
    world box must not reach past it.

    ``night_colors`` (n, 4) uint8, one per vertex: the night set (needs vertex
    colours). ``effects``: 2d effects (lights, particles, road-sign text).

    The bytes are those rwfury writes for ``build_dff(...)`` (tested byte for byte),
    made with NumPy by ``encode_dff``: rwfury packs vertex by vertex, about 10 s per
    50k vertices.
    """
    Path(path).write_bytes(
        encode_dff(
            mesh,
            model_name=model_name,
            ambient=ambient,
            diffuse=diffuse,
            max_bounding_radius=max_bounding_radius,
            night_colors=night_colors,
            effects=effects,
        )
    )


# --------------------------------------------------------------------------------------
# NumPy encoder: the chunk layout rwfury's writer produces for ``build_dff`` output.

_RW_STRUCT = 0x01
_RW_STRING = 0x02
_RW_EXTENSION = 0x03
_RW_TEXTURE = 0x06
_RW_MATERIAL = 0x07
_RW_MATERIAL_LIST = 0x08
_RW_FRAME_LIST = 0x0E
_RW_GEOMETRY = 0x0F
_RW_CLUMP = 0x10
_RW_ATOMIC = 0x14
_RW_GEOMETRY_LIST = 0x1A
_RW_FRAME_NAME = 0x0253F2FE
_RW_BIN_MESH = 0x050E
_RW_NIGHT_COLOURS = 0x0253F2F9
NIGHT_MARKER = 1
"""The night chunk's leading u32: any non-zero value means "colours follow" (stock
files hold leftover pointers there)."""
_TEXTURE_FILTER = 0x1106


def _chunk(cid: int, body: bytes) -> bytes:
    return struct.pack("<III", cid, len(body), RW_VERSION_3_6_0_3) + body


def _rw_string(text: str) -> bytes:
    raw = text.encode("ascii", errors="replace") + b"\x00"
    return _chunk(_RW_STRING, raw.ljust((len(raw) + 3) & ~3, b"\x00"))


def _material(material: Material, ambient: float, diffuse: float) -> bytes:
    textured = 1 if material.texture else 0
    body = _chunk(
        _RW_STRUCT,
        struct.pack(
            "<I4BIIfff",
            0,
            *material.color,
            0,
            textured,
            ambient if material.ambient is None else material.ambient,
            0.0,
            diffuse if material.diffuse is None else material.diffuse,
        ),
    )
    if material.texture:
        body += _chunk(
            _RW_TEXTURE,
            _chunk(_RW_STRUCT, struct.pack("<I", _TEXTURE_FILTER))
            + _rw_string(material.texture)
            + _rw_string("")
            + _chunk(_RW_EXTENSION, b""),
        )
    body += _chunk(_RW_EXTENSION, b"")
    return _chunk(_RW_MATERIAL, body)


def _sphere(positions: np.ndarray) -> tuple[float, float, float, float]:
    """``mesh.bounding_sphere`` on an array, with the same float results: the AABB
    centre, and the radius from ``math.dist`` over the farthest candidates."""
    lo = positions.min(axis=0)
    hi = positions.max(axis=0)
    centre = (
        (float(lo[0]) + float(hi[0])) / 2,
        (float(lo[1]) + float(hi[1])) / 2,
        (float(lo[2]) + float(hi[2])) / 2,
    )
    d2 = ((positions - np.array(centre)) ** 2).sum(axis=1)
    top = float(d2.max())
    idx = np.flatnonzero(d2 >= top * (1 - 1e-9))
    radius = max(math.dist(centre, tuple(float(v) for v in positions[i])) for i in idx)
    return (*centre, radius + 0.001)


def encode_dff(
    mesh: TriMesh | MeshArrays,
    *,
    model_name: str,
    ambient: float = 1.0,
    diffuse: float = 1.0,
    max_bounding_radius: float | None = None,
    night_colors: np.ndarray | None = None,
    effects: list[Effect] | tuple[Effect, ...] = (),
) -> bytes:
    """The bytes ``write_dff`` writes (see there), built with NumPy."""
    check_model_name(model_name)
    arr = MeshArrays.from_trimesh(mesh) if isinstance(mesh, TriMesh) else mesh
    for material in arr.materials:
        if material.texture is not None:
            check_texture_name(material.texture)
            if arr.uvs is None:
                raise ValueError("a textured material needs UVs")
    n = arr.vertex_count
    if n > MAX_VERTICES:
        raise ValueError(f"{n} vertices; a DFF geometry holds at most 65535")
    flags = GEO_POSITIONS | GEO_LIGHT
    if arr.uvs is not None:
        flags |= GEO_TEXTURED
    if arr.colors is not None:
        flags |= GEO_PRELIT
    if arr.normals is not None:
        flags |= GEO_NORMALS
    if any(m.color != (255, 255, 255, 255) for m in arr.materials):
        flags |= GEO_MODULATE_COLOR
    cx, cy, cz, radius = _sphere(arr.positions)
    if max_bounding_radius is not None:
        radius = min(radius, max_bounding_radius)
    tri = arr.triangles
    faces = arr.face_materials
    parts = [struct.pack("<HBBiii", flags, 1 if arr.uvs is not None else 0, 0, len(tri), n, 1)]
    if arr.colors is not None:
        parts.append(np.ascontiguousarray(arr.colors, dtype=np.uint8).tobytes())
    if arr.uvs is not None:
        parts.append(arr.uvs.astype("<f4").tobytes())
    packed = np.empty((len(tri), 4), dtype="<u2")
    packed[:, 0] = tri[:, 1]
    packed[:, 1] = tri[:, 0]
    packed[:, 2] = faces
    packed[:, 3] = tri[:, 2]
    parts.append(packed.tobytes())
    parts.append(struct.pack("<4fII", cx, cy, cz, radius, 1, 1 if arr.normals is not None else 0))
    parts.append(arr.positions.astype("<f4").tobytes())
    if arr.normals is not None:
        parts.append(arr.normals.astype("<f4").tobytes())
    geometry_struct = _chunk(_RW_STRUCT, b"".join(parts))
    mats = arr.materials
    material_list = _chunk(
        _RW_MATERIAL_LIST,
        _chunk(_RW_STRUCT, struct.pack("<I", len(mats)) + struct.pack("<i", -1) * len(mats))
        + b"".join(_material(m, ambient, diffuse) for m in mats),
    )
    splits = []
    total = 0
    for index in range(len(mats)):
        ind = tri[faces == index].reshape(-1)
        if ind.size:
            splits.append(struct.pack("<II", ind.size, index) + ind.astype("<u4").tobytes())
            total += int(ind.size)
    bin_mesh = _chunk(
        _RW_BIN_MESH,
        struct.pack("<III", BIN_MESH_TRIANGLE_LIST, len(splits), total) + b"".join(splits),
    )
    extension = bin_mesh
    if night_colors is not None:
        night = np.ascontiguousarray(night_colors, dtype=np.uint8)
        if arr.colors is None:
            raise ValueError("night colours need day (prelit) colours")
        if night.shape != (n, 4):
            raise ValueError(f"night colours of shape {night.shape} for {n} vertices")
        extension += _chunk(_RW_NIGHT_COLOURS, struct.pack("<I", NIGHT_MARKER) + night.tobytes())
    if effects:
        extension += _chunk(CHUNK_2DFX, encode_effects(effects))
    geometry = _chunk(
        _RW_GEOMETRY, geometry_struct + material_list + _chunk(_RW_EXTENSION, extension)
    )
    name = model_name.encode("ascii", errors="replace")
    frame_list = _chunk(
        _RW_FRAME_LIST,
        _chunk(
            _RW_STRUCT,
            struct.pack("<I", 1)
            + struct.pack("<9f", 1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0)
            + struct.pack("<3f", 0.0, 0.0, 0.0)
            + struct.pack("<iI", -1, 0),
        )
        + _chunk(_RW_EXTENSION, _chunk(_RW_FRAME_NAME, name)),
    )
    atomic = _chunk(
        _RW_ATOMIC,
        _chunk(_RW_STRUCT, struct.pack("<IIII", 0, 0, ATOMIC_COLLISION_TEST | ATOMIC_RENDER, 0))
        + _chunk(_RW_EXTENSION, b""),
    )
    body = (
        _chunk(_RW_STRUCT, struct.pack("<III", 1, 0, 0))
        + frame_list
        + _chunk(_RW_GEOMETRY_LIST, _chunk(_RW_STRUCT, struct.pack("<I", 1)) + geometry)
        + atomic
        + _chunk(_RW_EXTENSION, b"")
    )
    return _chunk(_RW_CLUMP, body)
