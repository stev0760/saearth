"""A minimal, fast reader for static RenderWare DFF models (San Andreas PC).

rwfury reads every chunk into Python objects; for 13000 models that is the slowest
part of a build. This reader walks the chunk tree and takes only what the catalogue
needs: frames (names and matrices), geometry counts and flags, vertex positions and
triangle indices (as NumPy arrays, no per-vertex Python objects), the stored bounding
sphere, material colours and texture names, and whether night vertex colours exist.

Layout read (RenderWare 3.6, as in every stock static model)::

    Clump 0x10 > Struct, FrameList 0x0E, GeometryList 0x1A, Atomic 0x14 ..., Extension
    FrameList  > Struct (count, 56 bytes per frame), Extension per frame (name 0x253F2FE)
    Geometry   0x0F > Struct, MaterialList 0x08, Extension (night colours 0x253F2F9)
    Material   0x07 > Struct, Texture 0x06 > Struct, String (name), String (mask)

Native (platform) geometry, which static PC models never use, is reported as an
error rather than guessed at.
"""

from __future__ import annotations

import struct
from dataclasses import dataclass, field

import numpy as np
from numpy.typing import NDArray

CHUNK_STRUCT = 0x01
CHUNK_STRING = 0x02
CHUNK_EXTENSION = 0x03
CHUNK_TEXTURE = 0x06
CHUNK_MATERIAL = 0x07
CHUNK_MATERIAL_LIST = 0x08
CHUNK_FRAME_LIST = 0x0E
CHUNK_GEOMETRY = 0x0F
CHUNK_CLUMP = 0x10
CHUNK_ATOMIC = 0x14
CHUNK_GEOMETRY_LIST = 0x1A
CHUNK_FRAME_NAME = 0x253F2FE
CHUNK_NIGHT_COLOURS = 0x253F2F9
CHUNK_2DFX = 0x253F2F8

GEO_TRISTRIP = 0x01
GEO_TEXTURED = 0x04
GEO_PRELIT = 0x08
GEO_NORMALS = 0x10
GEO_TEXTURED2 = 0x80
GEO_NATIVE = 0x01000000


class DffError(ValueError):
    pass


@dataclass(slots=True)
class DffGeometryData:
    flags: int
    vertex_count: int
    triangle_count: int
    positions: NDArray[np.float32]  # (n, 3), geometry space
    triangles: NDArray[np.int32]  # (m, 3) vertex indices
    triangle_materials: NDArray[np.int32]  # (m,)
    sphere: tuple[float, float, float, float]
    materials: list[tuple[tuple[int, int, int, int], str]]  # (rgba, texture name or "")
    has_prelit: bool
    has_night_colours: bool
    has_2dfx: bool
    prelit: NDArray[np.uint8] | None = None
    """(n, 4) day colours when the geometry is prelit."""
    night: NDArray[np.uint8] | None = None
    """(n, 4) night colours (chunk 0x253F2F9) when present."""
    effects_raw: bytes = b""
    """Body of the 2dfx chunk (0x253F2F8): ``saearth.writers.twodfx.decode_effects``."""


@dataclass(slots=True)
class DffFrameData:
    name: str
    rotation: NDArray[np.float64]  # (3, 3), rows as stored: right, up, at
    position: NDArray[np.float64]  # (3,)
    parent: int


@dataclass(slots=True)
class DffAtomicData:
    frame: int
    geometry: int
    flags: int


@dataclass(slots=True)
class DffData:
    frames: list[DffFrameData] = field(default_factory=list)
    geometries: list[DffGeometryData] = field(default_factory=list)
    atomics: list[DffAtomicData] = field(default_factory=list)

    def frame_matrix(self, index: int) -> tuple[NDArray[np.float64], NDArray[np.float64]]:
        """(R, t) taking frame-local points to clump space: p_clump = p @ R + t, with
        the RenderWare row-vector convention (rows of R are the frame's axes)."""
        rot = np.eye(3)
        pos = np.zeros(3)
        seen: set[int] = set()
        while 0 <= index < len(self.frames) and index not in seen:
            seen.add(index)
            frame = self.frames[index]
            rot = rot @ frame.rotation
            pos = pos @ frame.rotation + frame.position
            index = frame.parent
        return rot, pos


def _header(buf: bytes, offset: int) -> tuple[int, int, int]:
    if offset + 12 > len(buf):
        raise DffError("chunk header past the end of the file")
    kind, size, _version = struct.unpack_from("<III", buf, offset)
    end = offset + 12 + size
    if end > len(buf):
        raise DffError(f"chunk 0x{kind:X} runs past the end of the file")
    return kind, offset + 12, end


def _children(buf: bytes, start: int, end: int) -> list[tuple[int, int, int]]:
    out = []
    offset = start
    while offset + 12 <= end:
        kind, body, chunk_end = _header(buf, offset)
        if chunk_end > end:
            raise DffError(f"chunk 0x{kind:X} overruns its parent")
        out.append((kind, body, chunk_end))
        offset = chunk_end
    return out


def _string(buf: bytes, start: int, end: int) -> str:
    return buf[start:end].split(b"\x00", 1)[0].decode("latin-1")


def _read_frames(buf: bytes, start: int, end: int) -> list[DffFrameData]:
    parts = _children(buf, start, end)
    if not parts or parts[0][0] != CHUNK_STRUCT:
        raise DffError("frame list without a struct")
    _, body, _ = parts[0]
    (count,) = struct.unpack_from("<I", buf, body)
    frames = []
    for i in range(count):
        values = struct.unpack_from("<12fiI", buf, body + 4 + 56 * i)
        rotation = np.array(values[0:9], dtype=np.float64).reshape(3, 3)
        position = np.array(values[9:12], dtype=np.float64)
        frames.append(DffFrameData("", rotation, position, int(values[12])))
    extensions = [p for p in parts[1:] if p[0] == CHUNK_EXTENSION]
    for frame, (_, ext_start, ext_end) in zip(frames, extensions, strict=False):
        for kind, s, e in _children(buf, ext_start, ext_end):
            if kind == CHUNK_FRAME_NAME:
                frame.name = buf[s:e].split(b"\x00", 1)[0].decode("latin-1")
    return frames


def _read_material(buf: bytes, start: int, end: int) -> tuple[tuple[int, int, int, int], str]:
    rgba = (255, 255, 255, 255)
    texture = ""
    for kind, s, e in _children(buf, start, end):
        if kind == CHUNK_STRUCT and e - s >= 8:
            r, g, b, a = buf[s + 4 : s + 8]
            rgba = (r, g, b, a)
        elif kind == CHUNK_TEXTURE:
            strings = [(s2, e2) for k2, s2, e2 in _children(buf, s, e) if k2 == CHUNK_STRING]
            if strings:
                texture = _string(buf, *strings[0])
    return rgba, texture


def _read_material_list(
    buf: bytes, start: int, end: int
) -> list[tuple[tuple[int, int, int, int], str]]:
    parts = _children(buf, start, end)
    if not parts or parts[0][0] != CHUNK_STRUCT:
        raise DffError("material list without a struct")
    _, body, _ = parts[0]
    (count,) = struct.unpack_from("<I", buf, body)
    indices = struct.unpack_from(f"<{count}i", buf, body + 4)
    chunks = [_read_material(buf, s, e) for kind, s, e in parts[1:] if kind == CHUNK_MATERIAL]
    out: list[tuple[tuple[int, int, int, int], str]] = []
    next_chunk = 0
    for index in indices:
        # -1: the next material chunk; otherwise a reference to an earlier slot.
        if index < 0:
            if next_chunk >= len(chunks):
                raise DffError("material list has fewer materials than slots")
            out.append(chunks[next_chunk])
            next_chunk += 1
        elif index < len(out):
            out.append(out[index])
        else:
            raise DffError("material slot refers forward")
    return out


def _read_geometry(buf: bytes, start: int, end: int) -> DffGeometryData:
    parts = _children(buf, start, end)
    if not parts or parts[0][0] != CHUNK_STRUCT:
        raise DffError("geometry without a struct")
    _, body, body_end = parts[0]
    flags, n_tris, n_verts, n_morph = struct.unpack_from("<Iiii", buf, body)
    if flags & GEO_NATIVE:
        raise DffError("native (platform) geometry is not supported")
    n_uv = (flags >> 16) & 0xFF
    if n_uv == 0:
        n_uv = 2 if flags & GEO_TEXTURED2 else (1 if flags & GEO_TEXTURED else 0)
    offset = body + 16
    has_prelit = bool(flags & GEO_PRELIT)
    prelit = None
    if has_prelit:
        prelit = np.frombuffer(buf, dtype=np.uint8, count=4 * n_verts, offset=offset).reshape(-1, 4)
        offset += 4 * n_verts
    offset += 8 * n_uv * n_verts
    tri_raw = np.frombuffer(buf, dtype="<u2", count=4 * n_tris, offset=offset).reshape(-1, 4)
    offset += 8 * n_tris
    # Stored as (vertex2, vertex1, material, vertex3); rwfury's (v1, v2, v3) order.
    triangles = np.stack([tri_raw[:, 1], tri_raw[:, 0], tri_raw[:, 3]], axis=1).astype(np.int32)
    tri_mats = tri_raw[:, 2].astype(np.int32)
    sphere = (0.0, 0.0, 0.0, 0.0)
    positions = np.zeros((0, 3), dtype=np.float32)
    if n_morph >= 1:
        sx, sy, sz, sr, has_verts, has_normals = struct.unpack_from("<4fii", buf, offset)
        sphere = (sx, sy, sz, sr)
        offset += 24
        if has_verts:
            positions = np.frombuffer(buf, dtype="<f4", count=3 * n_verts, offset=offset).reshape(
                -1, 3
            )
            offset += 12 * n_verts
        if has_normals:
            offset += 12 * n_verts
    if offset > body_end:
        raise DffError("geometry struct is shorter than its counts")
    materials: list[tuple[tuple[int, int, int, int], str]] = []
    night = False
    effects = False
    night_rgba = None
    effects_raw = b""
    for kind, s, e in parts[1:]:
        if kind == CHUNK_MATERIAL_LIST:
            materials = _read_material_list(buf, s, e)
        elif kind == CHUNK_EXTENSION:
            for k2, s2, e2 in _children(buf, s, e):
                if k2 == CHUNK_NIGHT_COLOURS and e2 - s2 > 4:
                    night = struct.unpack_from("<I", buf, s2)[0] != 0
                    if night and e2 - s2 >= 4 + 4 * n_verts:
                        night_rgba = np.frombuffer(
                            buf, dtype=np.uint8, count=4 * n_verts, offset=s2 + 4
                        ).reshape(-1, 4)
                elif k2 == CHUNK_2DFX:
                    effects = True
                    effects_raw = bytes(buf[s2:e2])
    if n_tris and len(positions) and int(triangles.max()) >= len(positions):
        raise DffError("triangle index outside the vertex list")
    return DffGeometryData(
        flags=flags & 0xFFFF,
        vertex_count=n_verts,
        triangle_count=n_tris,
        positions=positions,
        triangles=triangles,
        triangle_materials=tri_mats,
        sphere=sphere,
        materials=materials,
        has_prelit=has_prelit,
        has_night_colours=night,
        has_2dfx=effects,
        prelit=prelit,
        night=night_rgba,
        effects_raw=effects_raw,
    )


def read_dff(buf: bytes) -> DffData:
    """Parse the first clump of a DFF file (IMG sector padding after it is ignored).
    Chunks before the clump (a UV animation dictionary, 0x2B) are skipped."""
    offset = 0
    while True:
        kind, start, end = _header(buf, offset)
        if kind == CHUNK_CLUMP:
            break
        if kind == 0:
            raise DffError("no clump in the file")
        offset = end
    data = DffData()
    for kind, s, e in _children(buf, start, end):
        if kind == CHUNK_FRAME_LIST:
            data.frames = _read_frames(buf, s, e)
        elif kind == CHUNK_GEOMETRY_LIST:
            parts = _children(buf, s, e)
            data.geometries = [_read_geometry(buf, s2, e2) for k2, s2, e2 in parts if k2 == 0x0F]
        elif kind == CHUNK_ATOMIC:
            parts = _children(buf, s, e)
            if parts and parts[0][0] == CHUNK_STRUCT:
                frame, geometry, flags = struct.unpack_from("<iiI", buf, parts[0][1])
                data.atomics.append(DffAtomicData(frame, geometry, flags))
    return data
