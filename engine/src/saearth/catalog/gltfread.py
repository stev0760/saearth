"""Read a binary glTF 2.0 file (``.glb``): the user's own models (decision 0017).

Only what a building needs: triangle meshes with positions, one UV set, optional vertex
colours, and materials. Node transforms (translation, rotation, scale or a matrix) are
applied through the node tree of the default scene. glTF is Y-up; the result is in the
game's axes (x east, y north, z up): ``(x, y, z)_gltf -> (x, -z, y)``, a rotation, so
the winding stays as it is. UVs keep glTF's top-left origin, which is the game's.

A material names its texture by the stock texture name: the material's extras
``stock_texture`` when present (and ``txd``, the dictionary to look in first), else the
material's own name. An empty ``stock_texture`` means no texture (a plain colour). Its
colour is the extras ``color`` or ``tint`` (0..255 RGB or RGBA) when present, else
``baseColorFactor``. Image textures inside the file are not read (stock textures by name
only, for now). A ``doubleSided`` material is kept as such (``GltfMaterial.double_sided``).
"""

from __future__ import annotations

import json
import math
import struct
from dataclasses import dataclass, field
from typing import Any

import numpy as np
from numpy.typing import NDArray

__all__ = ["GltfError", "GltfMaterial", "GltfModel", "GltfPart", "read_glb"]

F64 = NDArray[np.float64]

_MAGIC = 0x46546C67  # "glTF"
_JSON = 0x4E4F534A
_BIN = 0x004E4942
_COMPONENTS = {
    5120: np.int8,
    5121: np.uint8,
    5122: np.int16,
    5123: np.uint16,
    5125: np.uint32,
    5126: np.float32,
}
_WIDTH = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT4": 16}
_TRIANGLES = 4
MAX_BYTES = 64 * 1024 * 1024


class GltfError(ValueError):
    """The file is not a glb this reader can use; the message says why in plain words."""


@dataclass(frozen=True)
class GltfMaterial:
    name: str
    texture: str | None
    """Stock texture name, or None for a plain colour."""
    txd: str | None
    """The stock dictionary to look in first (a hint)."""
    color: tuple[int, int, int, int]
    double_sided: bool = False
    """glTF ``doubleSided``: seen from both sides (the game hides back faces, so such
    faces are drawn twice, once each way)."""


@dataclass(frozen=True)
class GltfPart:
    positions: F64
    """(n, 3), game axes."""
    triangles: NDArray[np.int64]
    uvs: F64 | None
    colors: NDArray[np.uint8] | None
    material: GltfMaterial


@dataclass(frozen=True)
class GltfModel:
    parts: tuple[GltfPart, ...]
    extras: dict[str, Any] = field(default_factory=dict)
    """The extras of the first node with a mesh (the exporter's custom properties)."""
    doors: tuple[tuple[float, float, float], ...] = ()
    """Where the model's doors are, game axes: the nodes without a mesh whose name
    starts with ``door`` (an empty in a 3D program), in file order."""

    @property
    def triangle_count(self) -> int:
        return int(sum(p.triangles.shape[0] for p in self.parts))

    def bounds(self) -> tuple[F64, F64]:
        allp = np.concatenate([p.positions for p in self.parts])
        return allp.min(axis=0), allp.max(axis=0)


def _rgba(value: Any, scale: float) -> tuple[int, int, int, int] | None:
    if not isinstance(value, list | tuple) or len(value) not in (3, 4):
        return None
    try:
        c = [float(v) * scale for v in value]
    except (TypeError, ValueError):
        return None
    if len(c) == 3:
        c.append(255.0)
    if not all(math.isfinite(v) for v in c):
        return None
    out = tuple(min(max(round(v), 0), 255) for v in c)
    return out[0], out[1], out[2], out[3]


def _material(doc: dict[str, Any], index: int | None) -> GltfMaterial:
    if index is None:
        return GltfMaterial("default", None, None, (255, 255, 255, 255))
    try:
        m = doc["materials"][index]
    except (KeyError, IndexError, TypeError) as exc:
        raise GltfError(f"material {index} is missing") from exc
    name = str(m.get("name") or f"material{index}")
    extras = m.get("extras") if isinstance(m.get("extras"), dict) else {}
    tex = (str(extras["stock_texture"] or "") or None) if "stock_texture" in extras else name
    txd = str(extras["txd"]) if extras.get("txd") else None
    color = _rgba(extras.get("color"), 1.0) or _rgba(extras.get("tint"), 1.0)
    if color is None:
        pbr = m.get("pbrMetallicRoughness") or {}
        color = _rgba(pbr.get("baseColorFactor"), 255.0) or (255, 255, 255, 255)
    return GltfMaterial(name, tex, txd, color, bool(m.get("doubleSided", False)))


def _accessor(doc: dict[str, Any], binary: bytes, index: int) -> NDArray[Any]:
    try:
        acc = doc["accessors"][index]
        count = int(acc["count"])
        dtype = np.dtype(_COMPONENTS[int(acc["componentType"])]).newbyteorder("<")
        width = _WIDTH[acc["type"]]
    except (KeyError, IndexError, TypeError, ValueError) as exc:
        raise GltfError(f"accessor {index} cannot be read") from exc
    if "sparse" in acc or "bufferView" not in acc:
        raise GltfError(f"accessor {index}: sparse or empty accessors are not supported")
    view = doc["bufferViews"][int(acc["bufferView"])]
    if int(view.get("buffer", 0)) != 0:
        raise GltfError("only the file's own binary chunk is supported as a buffer")
    start = int(view.get("byteOffset", 0)) + int(acc.get("byteOffset", 0))
    item = dtype.itemsize * width
    stride = int(view.get("byteStride") or item)
    end = start + stride * (count - 1) + item if count else start
    if end > len(binary) or start < 0:
        raise GltfError(f"accessor {index} reaches past the end of the file")
    if stride == item:
        arr = np.frombuffer(binary, dtype=dtype, count=count * width, offset=start)
    else:
        rows = [
            np.frombuffer(binary, dtype=dtype, count=width, offset=start + i * stride)
            for i in range(count)
        ]
        arr = np.concatenate(rows) if rows else np.zeros(0, dtype=dtype)
    arr = arr.reshape(count, width) if width > 1 else arr.reshape(count)
    if acc.get("normalized") and dtype.kind in "iu":
        arr = arr.astype(np.float64) / float(np.iinfo(dtype.type).max)
    return arr


def _node_matrix(node: dict[str, Any]) -> F64:
    if "matrix" in node:
        return np.asarray(node["matrix"], dtype=np.float64).reshape(4, 4).T
    t = np.asarray(node.get("translation", (0, 0, 0)), dtype=np.float64)
    x, y, z, w = (float(v) for v in node.get("rotation", (0, 0, 0, 1)))
    s = np.asarray(node.get("scale", (1, 1, 1)), dtype=np.float64)
    r = np.array(
        [
            [1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
            [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
            [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)],
        ]
    )
    m = np.eye(4)
    m[:3, :3] = r * s
    m[:3, 3] = t
    return m


_TO_GAME = np.array([[1.0, 0, 0, 0], [0, 0, -1.0, 0], [0, 1.0, 0, 0], [0, 0, 0, 1.0]])


def read_glb(data: bytes) -> GltfModel:
    """The meshes of a ``.glb`` in game axes. Raises ``GltfError`` in plain words."""
    if len(data) > MAX_BYTES:
        raise GltfError(f"the file is over {MAX_BYTES // (1024 * 1024)} MB")
    if len(data) < 20:
        raise GltfError("not a glb file (too short)")
    magic, version, length = struct.unpack_from("<III", data, 0)
    if magic != _MAGIC:
        raise GltfError("not a glb file (a .gltf text file must be saved as binary .glb)")
    if version != 2:
        raise GltfError(f"glTF version {version}; version 2 is needed")
    pos = 12
    doc: dict[str, Any] | None = None
    binary = b""
    while pos + 8 <= min(length, len(data)):
        clen, ctype = struct.unpack_from("<II", data, pos)
        chunk = data[pos + 8 : pos + 8 + clen]
        if ctype == _JSON and doc is None:
            try:
                doc = json.loads(chunk.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                raise GltfError("the file's description cannot be read") from exc
        elif ctype == _BIN and not binary:
            binary = bytes(chunk)
        pos += 8 + clen + (-clen % 4)
    if not isinstance(doc, dict):
        raise GltfError("the file has no description chunk")
    for ext in doc.get("extensionsRequired") or ():
        raise GltfError(f"the file needs the extension {ext} (export without compression)")

    nodes = doc.get("nodes") or []
    scenes = doc.get("scenes") or [{"nodes": list(range(len(nodes)))}]
    scene = scenes[int(doc.get("scene", 0))] if scenes else {"nodes": []}
    parts: list[GltfPart] = []
    first_extras: dict[str, Any] = {}
    doors: list[tuple[float, float, float]] = []

    def visit(index: int, parent: F64, depth: int) -> None:
        nonlocal first_extras
        if depth > 64:
            raise GltfError("the node tree is too deep")
        node = nodes[index]
        world = parent @ _node_matrix(node)
        if "mesh" in node:
            if not first_extras and isinstance(node.get("extras"), dict):
                first_extras = dict(node["extras"])
            to_game = _TO_GAME @ world
            normal_m = np.linalg.det(to_game[:3, :3])
            mesh = doc["meshes"][int(node["mesh"])]
            for prim in mesh.get("primitives", []):
                if int(prim.get("mode", _TRIANGLES)) != _TRIANGLES:
                    raise GltfError("only triangle meshes are supported")
                attrs = prim.get("attributes") or {}
                if "POSITION" not in attrs:
                    continue
                p = _accessor(doc, binary, int(attrs["POSITION"])).astype(np.float64)
                p = (np.column_stack([p, np.ones(len(p))]) @ to_game.T)[:, :3]
                if "indices" in prim:
                    idx = _accessor(doc, binary, int(prim["indices"])).astype(np.int64)
                else:
                    idx = np.arange(len(p), dtype=np.int64)
                if idx.size % 3 or (idx.size and (idx.min() < 0 or idx.max() >= len(p))):
                    raise GltfError("a mesh has broken triangle indices")
                tris = idx.reshape(-1, 3)
                if normal_m < 0:  # a mirroring transform: keep the faces facing out
                    tris = tris[:, ::-1].copy()
                uvs = None
                if "TEXCOORD_0" in attrs:
                    uvs = _accessor(doc, binary, int(attrs["TEXCOORD_0"])).astype(np.float64)
                cols = None
                if "COLOR_0" in attrs:
                    c = _accessor(doc, binary, int(attrs["COLOR_0"]))
                    c = c.astype(np.float64)
                    if c.max(initial=0) <= 1.0:
                        c = c * 255.0
                    if c.shape[1] == 3:
                        c = np.column_stack([c, np.full(len(c), 255.0)])
                    cols = np.clip(np.round(c), 0, 255).astype(np.uint8)
                parts.append(GltfPart(p, tris, uvs, cols, _material(doc, prim.get("material"))))
        elif str(node.get("name") or "").lower().startswith("door"):
            at = (_TO_GAME @ world)[:3, 3]
            doors.append((float(at[0]), float(at[1]), float(at[2])))
        for child in node.get("children", []):
            visit(int(child), world, depth + 1)

    try:
        for root in scene.get("nodes", []):
            visit(int(root), np.eye(4), 0)
    except (KeyError, IndexError, TypeError) as exc:
        raise GltfError("the file's node or mesh list is broken") from exc
    parts = [p for p in parts if p.triangles.size]
    if not parts:
        raise GltfError("the file has no triangle mesh")
    return GltfModel(tuple(parts), first_extras, tuple(doors))
