"""A writer for plain binary glTF (``.glb``): triangle meshes with a name and a flat
colour each, in the axes 3D programs expect (y up). Used to hand a part of a built map
to a 3D program (``saearth.api.groundmodel``); read back by
``saearth.catalog.gltfread.read_glb``.
"""

from __future__ import annotations

import json
import struct
from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

__all__ = ["GlbPart", "glb_bytes"]


@dataclass(frozen=True)
class GlbPart:
    name: str
    """The mesh, node and material name."""
    positions: NDArray[np.float64]
    """(n, 3) metres in game axes (x east, y north, z up)."""
    triangles: NDArray[np.int64]
    """(m, 3)."""
    color: tuple[int, int, int] = (200, 200, 200)


def glb_bytes(parts: Sequence[GlbPart]) -> bytes:
    """The parts as one ``.glb``. Game (x, y, z) is written as glTF (x, z, -y)."""
    binary = bytearray()
    views: list[dict[str, int]] = []
    accessors: list[dict[str, object]] = []
    meshes: list[dict[str, object]] = []
    materials: list[dict[str, object]] = []
    nodes: list[dict[str, object]] = []
    for part in parts:
        p = np.asarray(part.positions, dtype=np.float64).reshape(-1, 3)
        t = np.asarray(part.triangles, dtype=np.int64).reshape(-1, 3)
        if not len(p) or not len(t):
            continue
        pos = np.column_stack([p[:, 0], p[:, 2], -p[:, 1]]).astype("<f4")
        idx = t.astype("<u4").reshape(-1)
        for data, target in ((pos.tobytes(), 34962), (idx.tobytes(), 34963)):
            views.append({"buffer": 0, "byteOffset": len(binary), "byteLength": len(data)})
            views[-1]["target"] = target
            binary += data + b"\x00" * (-len(data) % 4)
        accessors.append(
            {
                "bufferView": len(views) - 2,
                "componentType": 5126,
                "count": len(pos),
                "type": "VEC3",
                "min": [float(v) for v in pos.min(axis=0)],
                "max": [float(v) for v in pos.max(axis=0)],
            }
        )
        accessors.append(
            {
                "bufferView": len(views) - 1,
                "componentType": 5125,
                "count": len(idx),
                "type": "SCALAR",
            }
        )
        r, g, b = (round(c / 255.0, 4) for c in part.color)
        materials.append(
            {
                "name": part.name,
                "pbrMetallicRoughness": {
                    "baseColorFactor": [r, g, b, 1.0],
                    "metallicFactor": 0.0,
                    "roughnessFactor": 1.0,
                },
            }
        )
        meshes.append(
            {
                "name": part.name,
                "primitives": [
                    {
                        "attributes": {"POSITION": len(accessors) - 2},
                        "indices": len(accessors) - 1,
                        "material": len(materials) - 1,
                    }
                ],
            }
        )
        nodes.append({"name": part.name, "mesh": len(meshes) - 1})
    if not nodes:
        raise ValueError("nothing to write")
    doc = {
        "asset": {"version": "2.0", "generator": "saearth"},
        "scene": 0,
        "scenes": [{"nodes": list(range(len(nodes)))}],
        "nodes": nodes,
        "meshes": meshes,
        "materials": materials,
        "accessors": accessors,
        "bufferViews": views,
        "buffers": [{"byteLength": len(binary)}],
    }
    text = json.dumps(doc, separators=(",", ":"), sort_keys=True).encode("utf-8")
    text += b" " * (-len(text) % 4)
    total = 12 + 8 + len(text) + 8 + len(binary)
    return (
        struct.pack("<III", 0x46546C67, 2, total)
        + struct.pack("<II", len(text), 0x4E4F534A)
        + text
        + struct.pack("<II", len(binary), 0x004E4942)
        + bytes(binary)
    )
