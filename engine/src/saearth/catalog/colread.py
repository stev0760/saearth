"""A summary reader for San Andreas collision archives (COL1, COL2, COL3).

A .col entry in an IMG archive is a run of collision models, each starting with a
four-character tag (``COLL``, ``COL2``, ``COL3``, ``COL4``) and its size. For each
model this reads the name, the bounds, how many spheres, boxes, faces and shadow faces
it has, and how often each surface material occurs. ``read_col_meshes`` also reads the
collision mesh of the newer versions (COL2 and up).

Layout (gtamods.com/wiki/Collision_File, checked against rwfury's reader)::

    tag[4], u32 size, name[22], u16 model id
    COL1: f32 radius, f32 centre[3], f32 min[3], f32 max[3], then counted arrays:
          spheres (20 bytes), unknown (0), boxes (28), vertices (12), faces (16)
    COL2+: f32 min[3], f32 max[3], f32 centre[3], f32 radius,
          u16 spheres, u16 boxes, u16 faces, u8 lines, u8 pad, u32 flags,
          u32 offsets of spheres, boxes, lines, vertices, faces, triangle planes
          (relative to the byte after the tag), COL3 adds shadow face count and offsets
    COL2+ records: sphere 20 bytes (material at +16), box 28 (material at +24),
          face 8 (u16 a, b, c, u8 material, u8 light)
          vertex 6 (i16 x, y, z, each a 128th of a metre)
"""

from __future__ import annotations

import struct
from dataclasses import dataclass, field

import numpy as np

TAGS = {b"COLL": 1, b"COL2": 2, b"COL3": 3, b"COL4": 4}


class ColError(ValueError):
    pass


@dataclass(slots=True)
class ColSummary:
    name: str
    version: int
    bounds_min: tuple[float, float, float]
    bounds_max: tuple[float, float, float]
    centre: tuple[float, float, float]
    radius: float
    spheres: int
    boxes: int
    faces: int
    shadow_faces: int
    #: surface material id -> number of faces, spheres and boxes using it
    materials: dict[int, int] = field(default_factory=dict)
    #: same, faces only (the collision mesh)
    face_materials: dict[int, int] = field(default_factory=dict)


def _count(into: dict[int, int], values: np.ndarray) -> None:
    if values.size == 0:
        return
    ids, counts = np.unique(values, return_counts=True)
    for i, c in zip(ids.tolist(), counts.tolist(), strict=True):
        into[i] = into.get(i, 0) + c


def read_col_archive(buf: bytes) -> list[ColSummary]:
    """Every collision model in ``buf``; stops at padding or an unknown tag."""
    out: list[ColSummary] = []
    pos = 0
    total = len(buf)
    while pos + 8 <= total:
        version = TAGS.get(bytes(buf[pos : pos + 4]))
        if version is None:
            break
        (size,) = struct.unpack_from("<I", buf, pos + 4)
        end = pos + 8 + size
        if end > total or size < 24:
            raise ColError(f"collision model at byte {pos} runs past the end")
        out.append(_read_model(buf, pos, end, version))
        pos = end
    return out


def _read_model(buf: bytes, pos: int, end: int, version: int) -> ColSummary:
    name = bytes(buf[pos + 8 : pos + 30]).split(b"\x00", 1)[0].decode("latin-1")
    p = pos + 32
    if version == 1:
        radius, cx, cy, cz, x0, y0, z0, x1, y1, z1 = struct.unpack_from("<10f", buf, p)
        p += 40
        summary = ColSummary(name, 1, (x0, y0, z0), (x1, y1, z1), (cx, cy, cz), radius, 0, 0, 0, 0)
        (n,) = struct.unpack_from("<I", buf, p)
        p += 4
        spheres = np.frombuffer(buf, np.uint8, 20 * n, p).reshape(-1, 20)[:, 16]
        p += 20 * n
        (n_unknown,) = struct.unpack_from("<I", buf, p)
        p += 4 + 20 * n_unknown
        (nb,) = struct.unpack_from("<I", buf, p)
        p += 4
        boxes = np.frombuffer(buf, np.uint8, 28 * nb, p).reshape(-1, 28)[:, 24]
        p += 28 * nb
        (nv,) = struct.unpack_from("<I", buf, p)
        p += 4 + 12 * nv
        (nf,) = struct.unpack_from("<I", buf, p)
        p += 4
        faces = np.frombuffer(buf, np.uint8, 16 * nf, p).reshape(-1, 16)[:, 12]
        summary.spheres, summary.boxes, summary.faces = n, nb, nf
    else:
        values = struct.unpack_from("<10f", buf, p)
        x0, y0, z0, x1, y1, z1, cx, cy, cz, radius = values
        p += 40
        ns, nb, nf, _lines, _pad, _flags = struct.unpack_from("<HHHBBI", buf, p)
        p += 12
        off_s, off_b, _off_l, _off_v, off_f, _off_tp = struct.unpack_from("<6I", buf, p)
        p += 24
        n_shadow = 0
        if version >= 3:
            (n_shadow,) = struct.unpack_from("<I", buf, p)
        base = pos + 4
        summary = ColSummary(
            name, version, (x0, y0, z0), (x1, y1, z1), (cx, cy, cz), radius, ns, nb, nf, n_shadow
        )

        def column(offset: int, count: int, stride: int, at: int) -> np.ndarray:
            if count == 0 or offset == 0:
                return np.zeros(0, np.uint8)
            start = base + offset
            if start + stride * count > end:
                raise ColError(f"{name}: records run past the model")
            return np.frombuffer(buf, np.uint8, stride * count, start).reshape(-1, stride)[:, at]

        spheres = column(off_s, ns, 20, 16)
        boxes = column(off_b, nb, 28, 24)
        faces = column(off_f, nf, 8, 6)
    _count(summary.face_materials, faces)
    for part in (spheres, boxes, faces):
        _count(summary.materials, part)
    return summary


@dataclass(slots=True)
class ColMesh:
    name: str
    vertices: np.ndarray
    """(n, 3) metres, relative to the model."""
    faces: np.ndarray
    """(m, 3) vertex indices."""
    materials: np.ndarray
    """(m,) surface material id of each face."""


_FACE = np.dtype([("a", "<u2"), ("b", "<u2"), ("c", "<u2"), ("m", "u1"), ("l", "u1")])


def read_col_meshes(buf: bytes) -> list[ColMesh]:
    """The collision mesh of every COL2+ model in ``buf`` that has faces (COL1 models
    are skipped); stops at padding or an unknown tag."""
    out: list[ColMesh] = []
    pos = 0
    total = len(buf)
    while pos + 8 <= total:
        version = TAGS.get(bytes(buf[pos : pos + 4]))
        if version is None:
            break
        (size,) = struct.unpack_from("<I", buf, pos + 4)
        end = pos + 8 + size
        if end > total or size < 24:
            raise ColError(f"collision model at byte {pos} runs past the end")
        if version >= 2:
            name = bytes(buf[pos + 8 : pos + 30]).split(b"\x00", 1)[0].decode("latin-1")
            _ns, _nb, nf = struct.unpack_from("<HHH", buf, pos + 72)
            _s, _b, _l, off_v, off_f, _tp = struct.unpack_from("<6I", buf, pos + 84)
            base = pos + 4
            if nf:
                if base + off_f + 8 * nf > end:
                    raise ColError(f"{name}: faces run past the model")
                faces = np.frombuffer(buf, _FACE, nf, base + off_f)
                idx = np.column_stack([faces["a"], faces["b"], faces["c"]]).astype(np.int64)
                nv = int(idx.max()) + 1
                if base + off_v + 6 * nv > end:
                    raise ColError(f"{name}: vertices run past the model")
                verts = np.frombuffer(buf, "<i2", nv * 3, base + off_v).reshape(-1, 3) / 128.0
                out.append(ColMesh(name, verts, idx, faces["m"].astype(np.int64)))
        pos = end
    return out
