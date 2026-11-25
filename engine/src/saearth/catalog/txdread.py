"""Texture dictionary (TXD) reader for San Andreas PC (Direct3D 9 native textures).

``read_txd`` returns each texture in its stored form (``EncodedTexture``), so a
texture from the user's own install can be copied into a map's dictionary byte for
byte (``saearth.writers.txd`` writes them back unchanged). ``decode_rgba`` turns one
mip level into RGBA pixels for the places that need colours: tints for stand-ins and
the radar.

See the layout notes in ``saearth.writers.txd``. The reader also decodes DXT3, which
the writer does not produce; palettised rasters are rejected (no stock ground or road
texture uses a palette). Nothing here writes or keeps game files: callers hold the bytes in memory
and write them only into a build folder.
"""

from __future__ import annotations

import struct

import numpy as np
from numpy.typing import NDArray

from saearth.writers.txd import (
    CHUNK_STRUCT,
    CHUNK_TEXTURE_DICTIONARY,
    CHUNK_TEXTURE_NATIVE,
    D3DFMT_A8R8G8B8,
    D3DFMT_DXT1,
    D3DFMT_DXT5,
    D3DFMT_X8R8G8B8,
    PLATFORM_D3D,
    EncodedTexture,
)

D3DFMT_DXT3 = int.from_bytes(b"DXT3", "little")
RASTER_PAL8 = 0x2000
RASTER_PAL4 = 0x4000


class TxdError(ValueError):
    pass


def _header(buf: bytes, offset: int) -> tuple[int, int]:
    if offset + 12 > len(buf):
        raise TxdError("chunk header past the end")
    kind, size, _version = struct.unpack_from("<III", buf, offset)
    if offset + 12 + size > len(buf):
        raise TxdError(f"chunk 0x{kind:X} at {offset} runs past the end")
    return kind, size


def _native(buf: bytes, start: int, end: int) -> EncodedTexture:
    kind, size = _header(buf, start)
    if kind != CHUNK_STRUCT:
        raise TxdError("texture native without a struct")
    body = start + 12
    if size < 88:
        raise TxdError("texture native struct is too short")
    platform, filt = struct.unpack_from("<II", buf, body)
    if platform != PLATFORM_D3D:
        raise TxdError(f"platform {platform} is not Direct3D 9")
    name = buf[body + 8 : body + 40].split(b"\x00", 1)[0].decode("latin-1")
    raster, d3d, width, height, depth, count, _rtype, flags = struct.unpack_from(
        "<IIHHBBBB", buf, body + 72
    )
    if raster & (RASTER_PAL8 | RASTER_PAL4):
        raise TxdError(f"texture {name!r} is palettised (not supported)")
    pos = body + 88
    levels = []
    for _ in range(count):
        (n,) = struct.unpack_from("<I", buf, pos)
        pos += 4
        if pos + n > body + size:
            raise TxdError(f"texture {name!r}: mip level runs past its struct")
        levels.append(bytes(buf[pos : pos + n]))
        pos += n
    return EncodedTexture(
        name=name,
        width=width,
        height=height,
        raster_format=raster,
        d3d_format=d3d,
        depth=depth,
        flags=flags,
        levels=tuple(levels),
        filter_flags=filt,
    )


def read_txd(buf: bytes) -> list[EncodedTexture]:
    """Every texture of a TXD in stored order. Trailing IMG sector padding is ignored.
    Raises ``TxdError`` on anything it cannot read (a palettised texture included)."""
    kind, size = _header(buf, 0)
    if kind != CHUNK_TEXTURE_DICTIONARY:
        raise TxdError(f"not a texture dictionary (chunk 0x{kind:X})")
    end = 12 + size
    pos = 12
    k, n = _header(buf, pos)
    if k != CHUNK_STRUCT or n < 4:
        raise TxdError("dictionary without a struct")
    (count,) = struct.unpack_from("<H", buf, pos + 12)
    pos += 12 + n
    out: list[EncodedTexture] = []
    while pos < end and len(out) < count:
        k, n = _header(buf, pos)
        if k == CHUNK_TEXTURE_NATIVE:
            out.append(_native(buf, pos + 12, pos + 12 + n))
        pos += 12 + n
    if len(out) != count:
        raise TxdError(f"dictionary says {count} textures, found {len(out)}")
    return out


def mip_size(tex: EncodedTexture, level: int) -> tuple[int, int]:
    return max(1, tex.width >> level), max(1, tex.height >> level)


def _rgb565(c: NDArray[np.integer]) -> NDArray[np.float64]:
    r = (c >> 11) & 31
    g = (c >> 5) & 63
    b = c & 31
    # Bit replication, as Direct3D expands 565.
    out = np.stack([(r << 3) | (r >> 2), (g << 2) | (g >> 4), (b << 3) | (b >> 2)], axis=-1)
    return out.astype(np.float64)


def _colour_blocks(raw: NDArray[np.uint8], four_always: bool) -> NDArray[np.uint8]:
    """(n, 8) colour block bytes -> (n, 16, 4) RGBA."""
    c0 = raw[:, 0].astype(np.uint16) | (raw[:, 1].astype(np.uint16) << 8)
    c1 = raw[:, 2].astype(np.uint16) | (raw[:, 3].astype(np.uint16) << 8)
    p0, p1 = _rgb565(c0), _rgb565(c1)
    four = (c0 > c1) | four_always
    p2 = np.where(four[:, None], (2 * p0 + p1) / 3, (p0 + p1) / 2)
    p3 = np.where(four[:, None], (p0 + 2 * p1) / 3, 0.0)
    pal = np.stack([p0, p1, p2, p3], axis=1)  # (n, 4, 3)
    alpha = np.full((raw.shape[0], 4), 255.0)
    alpha[:, 3] = np.where(four, 255.0, 0.0)
    bits = raw[:, 4:8].astype(np.uint32)
    word = bits[:, 0] | (bits[:, 1] << 8) | (bits[:, 2] << 16) | (bits[:, 3] << 24)
    idx = (word[:, None] >> (2 * np.arange(16, dtype=np.uint32))[None, :]) & 3
    rows = np.arange(raw.shape[0])[:, None]
    rgb = pal[rows, idx]
    a = alpha[rows, idx]
    out = np.concatenate([np.rint(rgb), a[..., None]], axis=-1)
    return out.astype(np.uint8)


def _unblock(blocks: NDArray[np.uint8], w: int, h: int) -> NDArray[np.uint8]:
    bw, bh = max(1, (w + 3) // 4), max(1, (h + 3) // 4)
    img = blocks.reshape(bh, bw, 4, 4, 4).transpose(0, 2, 1, 3, 4).reshape(bh * 4, bw * 4, 4)
    return np.ascontiguousarray(img[:h, :w])


def decode_rgba(tex: EncodedTexture, level: int = 0) -> NDArray[np.uint8]:
    """One mip level as an (height, width, 4) RGBA array, rows top to bottom.
    Supports DXT1, DXT3, DXT5, 8888 and 888."""
    w, h = mip_size(tex, level)
    data = np.frombuffer(tex.levels[level], dtype=np.uint8)
    nblocks = max(1, (w + 3) // 4) * max(1, (h + 3) // 4)
    if tex.d3d_format == D3DFMT_DXT1:
        raw = data[: nblocks * 8].reshape(nblocks, 8)
        return _unblock(_colour_blocks(raw, False), w, h)
    if tex.d3d_format in (D3DFMT_DXT3, D3DFMT_DXT5):
        raw = data[: nblocks * 16].reshape(nblocks, 16)
        out = _colour_blocks(np.ascontiguousarray(raw[:, 8:]), True)
        if tex.d3d_format == D3DFMT_DXT3:
            nib = raw[:, :8]
            a = np.stack([nib & 15, nib >> 4], axis=-1).reshape(nblocks, 16) * 17
        else:
            a0 = raw[:, 0].astype(np.float64)
            a1 = raw[:, 1].astype(np.float64)
            k = np.arange(1, 7, dtype=np.float64)
            eight = a0 > a1
            pal = np.zeros((nblocks, 8))
            pal[:, 0], pal[:, 1] = a0, a1
            pal[:, 2:8] = np.where(
                eight[:, None],
                ((7 - k) * a0[:, None] + k * a1[:, None]) / 7,
                0.0,
            )
            k5 = np.arange(1, 5, dtype=np.float64)
            five = ((5 - k5) * a0[:, None] + k5 * a1[:, None]) / 5
            pal[~eight, 2:6] = five[~eight]
            pal[~eight, 6] = 0.0
            pal[~eight, 7] = 255.0
            bits = raw[:, 2:8].astype(np.uint64)
            word = np.zeros(nblocks, dtype=np.uint64)
            for i in range(6):
                word |= bits[:, i] << np.uint64(8 * i)
            idx = (word[:, None] >> (np.uint64(3) * np.arange(16, dtype=np.uint64))[None, :]) & 7
            a = np.rint(pal[np.arange(nblocks)[:, None], idx.astype(np.int64)])
        out[..., 3] = a.astype(np.uint8)
        return _unblock(out, w, h)
    if tex.d3d_format in (D3DFMT_A8R8G8B8, D3DFMT_X8R8G8B8) or tex.depth == 32:
        px = data[: w * h * 4].reshape(h, w, 4)
        out32 = px[..., [2, 1, 0, 3]].copy()
        if tex.d3d_format == D3DFMT_X8R8G8B8 or not tex.flags & 1:
            out32[..., 3] = 255
        return out32
    raise TxdError(f"texture {tex.name!r}: format {tex.d3d_format} not supported")


def mean_colour(tex: EncodedTexture) -> tuple[float, float, float]:
    """Mean RGB of the largest mip level (0..255)."""
    rgba = decode_rgba(tex, 0).reshape(-1, 4).astype(np.float64)
    r, g, b = rgba[:, :3].mean(axis=0)
    return float(r), float(g), float(b)
