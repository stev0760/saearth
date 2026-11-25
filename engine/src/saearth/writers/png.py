"""Minimal PNG writer (8-bit RGB or RGBA, no filtering) for previews such as the map
picture. Standard library only."""

from __future__ import annotations

import struct
import zlib
from pathlib import Path

import numpy as np
from numpy.typing import NDArray


def _chunk(kind: bytes, data: bytes) -> bytes:
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))


def encode_png(pixels: NDArray[np.uint8]) -> bytes:
    """PNG bytes for an (h, w, 3) or (h, w, 4) uint8 array, row 0 at the top."""
    a = np.ascontiguousarray(pixels, dtype=np.uint8)
    if a.ndim != 3 or a.shape[2] not in (3, 4):
        raise ValueError(f"expected (h, w, 3|4) pixels, got {a.shape}")
    h, w, n = a.shape
    raw = np.zeros((h, 1 + w * n), dtype=np.uint8)
    raw[:, 1:] = a.reshape(h, w * n)
    colour_type = 2 if n == 3 else 6
    head = struct.pack(">IIBBBBB", w, h, 8, colour_type, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + _chunk(b"IHDR", head)
        + _chunk(b"IDAT", zlib.compress(raw.tobytes(), 6))
        + _chunk(b"IEND", b"")
    )


def write_png(pixels: NDArray[np.uint8], path: Path) -> None:
    Path(path).write_bytes(encode_png(pixels))
