"""Texture dictionary (TXD) writer: RenderWare 3.6.0.3, San Andreas PC (Direct3D 9).

rwfury reads TXDs but cannot write them and has no DXT encoder (see
``docs/spikes/rwfury-audit.md``), so this is own code. The DXT encoder and mipmap box
filter are in ``_txd_dxt.py`` (the reference), with a compiled port in ``engine/native``
that ``_txd_codec.py`` picks when it is installed (same bytes, faster).

Layout, every chunk stamped 0x1803FFFF as in stock files::

    TextureDictionary (0x16)
      Struct (0x01): u16 texture count, u16 device id 2 (Direct3D 9)
      per texture: TextureNative (0x15)
        Struct (0x01):
          u32 platform 9 (Direct3D)
          u32 filter flags: u8 filter mode, u4 U addressing, u4 V addressing, u16 0
          char[32] name, char[32] mask name (both NUL padded; the mask name is empty)
          u32 raster format, u32 D3DFORMAT (FOURCC for DXT)
          u16 width, u16 height, u8 depth, u8 mip count, u8 raster type 4, u8 flags
          per mip level: u32 size, data
        Extension (0x03), empty
      Extension (0x03), empty

The fixed header is 88 bytes before the first mip size. Header values per format, as
found in every stock texture of that kind (2759 TXDs in ``gta3.img`` and the loose
TXDs in ``models``; DXT5 only in ``models/ps3btns.txd``):

    format       raster  D3DFORMAT  depth  flags
    8888         0x0500  21 (A8R8G8B8)  32  1
    888          0x0600  22 (X8R8G8B8)  32  0   X byte stored as 0xFF
    DXT1         0x0200  'DXT1'     16     8
    DXT1 alpha   0x0100  'DXT1'     16     9
    DXT5         0x0300  'DXT5'     16     9

The flags byte is hasAlpha (0x01) | compressed (0x08, "use the D3DFORMAT field").
With mipmaps the raster format also has 0x8000 (mipmaps included); the auto-mipmap
bit (raster 0x1000, flags 0x04) is never set. A mip chain goes down to 1 x 1; levels
smaller than a 4 x 4 block are stored as one full block (some stock files store
those levels with size 0 instead; both occur). 32-bit pixels are stored B, G, R, A.

Filter flags: stock textures mostly use 0x1106 (linear mip linear, wrap U and V), which
is the default here; 0x1102 and 0x1101 also occur.
"""

from __future__ import annotations

import struct
from collections.abc import Iterable
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Literal

from . import _txd_codec
from ._rwnames import check_texture_name
from .dff import RW_VERSION_3_6_0_3

Compression = Literal["none", "dxt1", "dxt5"]
FilterMode = Literal[
    "nearest", "linear", "mip_nearest", "mip_linear", "linear_mip_nearest", "linear_mip_linear"
]
Addressing = Literal["wrap", "mirror", "clamp"]

CHUNK_STRUCT = 0x01
CHUNK_EXTENSION = 0x03
CHUNK_TEXTURE_NATIVE = 0x15
CHUNK_TEXTURE_DICTIONARY = 0x16

PLATFORM_D3D = 9
DEVICE_D3D9 = 2
RASTER_TYPE_TEXTURE = 4

RASTER_1555 = 0x0100
RASTER_565 = 0x0200
RASTER_4444 = 0x0300
RASTER_8888 = 0x0500
RASTER_888 = 0x0600
RASTER_MIPMAP = 0x8000

D3DFMT_A8R8G8B8 = 21
D3DFMT_X8R8G8B8 = 22
D3DFMT_DXT1 = int.from_bytes(b"DXT1", "little")
D3DFMT_DXT5 = int.from_bytes(b"DXT5", "little")

FLAG_ALPHA = 0x01
FLAG_COMPRESSED = 0x08

FILTER_MODES: dict[str, int] = {
    "nearest": 1,
    "linear": 2,
    "mip_nearest": 3,
    "mip_linear": 4,
    "linear_mip_nearest": 5,
    "linear_mip_linear": 6,
}
ADDRESSING: dict[str, int] = {"wrap": 1, "mirror": 2, "clamp": 3}

NAME_FIELD = 32
MAX_SIZE = 2048  # per side; a safe Direct3D 9 limit, stock textures stay well below it
MAX_TEXTURES = 0xFFFF  # u16 count


def _is_pow2(n: int) -> bool:
    return n > 0 and n & (n - 1) == 0


@dataclass(frozen=True)
class Texture:
    """One texture for ``write_txd``.

    ``pixels`` is RGBA8, 4 bytes per pixel (R, G, B, A), rows from top to bottom (the
    first row is the top of the image, V = 0 in DFF UVs), each row left to right.

    ``has_alpha`` selects the alpha-carrying variant: 8888 instead of 888, DXT1 with
    1-bit alpha (alpha < 128 is transparent) instead of opaque DXT1. DXT5 requires it.
    Without it the alpha channel of ``pixels`` is ignored.

    Width and height are 1..2048. Compressed textures need power-of-two sides of at
    least 4; any texture with ``mipmaps`` needs power-of-two sides. Uncompressed
    textures without mipmaps may have any size.
    """

    name: str
    width: int
    height: int
    pixels: bytes
    has_alpha: bool = False
    compression: Compression = "dxt1"
    mipmaps: bool = True
    filter: FilterMode = "linear_mip_linear"
    address_u: Addressing = "wrap"
    address_v: Addressing = "wrap"

    def __post_init__(self) -> None:
        check_texture_name(self.name)
        for side, value in (("width", self.width), ("height", self.height)):
            if not isinstance(value, int) or not 1 <= value <= MAX_SIZE:
                raise ValueError(f"texture {self.name!r}: {side} {value!r} must be 1..{MAX_SIZE}")
        pow2 = _is_pow2(self.width) and _is_pow2(self.height)
        if self.compression not in ("none", "dxt1", "dxt5"):
            raise ValueError(
                f"texture {self.name!r}: compression {self.compression!r} must be "
                "'none', 'dxt1' or 'dxt5'"
            )
        if self.compression != "none":
            if not pow2 or self.width < 4 or self.height < 4:
                raise ValueError(
                    f"texture {self.name!r}: {self.compression} needs power-of-two sides of "
                    f"at least 4, got {self.width} x {self.height}"
                )
            if self.compression == "dxt5" and not self.has_alpha:
                raise ValueError(
                    f"texture {self.name!r}: dxt5 is for textures with alpha; use dxt1"
                )
        if self.mipmaps and not pow2:
            raise ValueError(
                f"texture {self.name!r}: mipmaps need power-of-two sides, "
                f"got {self.width} x {self.height}"
            )
        if not isinstance(self.pixels, bytes | bytearray | memoryview):
            raise TypeError(f"texture {self.name!r}: pixels must be bytes")
        want = self.width * self.height * 4
        if len(self.pixels) != want:
            raise ValueError(
                f"texture {self.name!r}: pixels hold {len(self.pixels)} bytes, "
                f"{self.width} x {self.height} RGBA needs {want}"
            )
        if self.filter not in FILTER_MODES:
            raise ValueError(
                f"texture {self.name!r}: filter {self.filter!r} must be one of "
                f"{', '.join(FILTER_MODES)}"
            )
        for axis, mode in (("address_u", self.address_u), ("address_v", self.address_v)):
            if mode not in ADDRESSING:
                raise ValueError(
                    f"texture {self.name!r}: {axis} {mode!r} must be 'wrap', 'mirror' or 'clamp'"
                )


@dataclass(frozen=True)
class EncodedTexture:
    """A texture already in the stored form: the raster header and the data of each
    mip level exactly as a TXD holds them (``saearth.catalog.txdread`` reads these).

    The writer copies the levels as they are, so a texture taken from one dictionary
    goes into another without decoding or re-compressing it. ``filter_flags`` is the
    dword after the platform id (filter mode, U and V addressing).
    """

    name: str
    width: int
    height: int
    raster_format: int
    d3d_format: int
    depth: int
    flags: int
    levels: tuple[bytes, ...]
    filter_flags: int = 0x1106

    def __post_init__(self) -> None:
        # Stock names include characters our own names avoid (such as '-'), so only
        # what the 32-byte field can hold is checked here.
        if not 1 <= len(self.name) <= 31 or not self.name.isascii() or chr(0) in self.name:
            raise ValueError(f"texture name {self.name!r} does not fit a TXD name field")
        for side, value in (("width", self.width), ("height", self.height)):
            if not isinstance(value, int) or not 1 <= value <= MAX_SIZE:
                raise ValueError(f"texture {self.name!r}: {side} {value!r} must be 1..{MAX_SIZE}")
        if not self.levels:
            raise ValueError(f"texture {self.name!r}: no mip levels")
        if len(self.levels) > 0xFF:
            raise ValueError(f"texture {self.name!r}: {len(self.levels)} mip levels")
        if not 0 <= self.flags <= 0xFF or not 0 <= self.depth <= 0xFF:
            raise ValueError(f"texture {self.name!r}: flags and depth are bytes")
        object.__setattr__(self, "levels", tuple(bytes(level) for level in self.levels))

    def renamed(self, name: str) -> EncodedTexture:
        """The same texture under another name (the game looks names up per TXD)."""
        return replace(self, name=name)

    def with_addressing(
        self, address_u: Addressing = "wrap", address_v: Addressing = "wrap"
    ) -> EncodedTexture:
        """The same texture with other U and V addressing (the filter mode is kept)."""
        mode = self.filter_flags & 0xFF
        flags = mode | ADDRESSING[address_u] << 8 | ADDRESSING[address_v] << 12
        return replace(self, filter_flags=flags)


def raster_header(tex: Texture) -> tuple[int, int, int, int]:
    """(raster format, D3DFORMAT, depth, flags byte) the writer stores for ``tex``."""
    if tex.compression == "dxt1":
        raster, d3d, depth = (RASTER_1555 if tex.has_alpha else RASTER_565), D3DFMT_DXT1, 16
        flags = FLAG_COMPRESSED | (FLAG_ALPHA if tex.has_alpha else 0)
    elif tex.compression == "dxt5":
        raster, d3d, depth, flags = RASTER_4444, D3DFMT_DXT5, 16, FLAG_COMPRESSED | FLAG_ALPHA
    elif tex.has_alpha:
        raster, d3d, depth, flags = RASTER_8888, D3DFMT_A8R8G8B8, 32, FLAG_ALPHA
    else:
        raster, d3d, depth, flags = RASTER_888, D3DFMT_X8R8G8B8, 32, 0
    if tex.mipmaps:
        raster |= RASTER_MIPMAP
    return raster, d3d, depth, flags


def filter_flags(tex: Texture) -> int:
    return (
        FILTER_MODES[tex.filter] | ADDRESSING[tex.address_u] << 8 | ADDRESSING[tex.address_v] << 12
    )


def _bgra(pixels: bytes, alpha: bool) -> bytes:
    out = bytearray(pixels)
    out[0::4] = pixels[2::4]
    out[2::4] = pixels[0::4]
    if not alpha:
        out[3::4] = b"\xff" * (len(pixels) // 4)
    return bytes(out)


def encode_levels(tex: Texture) -> list[bytes]:
    """The stored data of each mip level (one level without mipmaps)."""
    return encode_many([tex])[0]


def encode_many(textures: list[Texture]) -> list[list[bytes]]:
    """``encode_levels`` of each texture, in input order. The compressed ones go to the
    encoder in one call (``_txd_codec``: native and parallel when it is installed)."""
    out: list[list[bytes]] = [[] for _ in textures]
    jobs: list[_txd_codec.Job] = []
    slots: list[int] = []
    for i, tex in enumerate(textures):
        pixels = bytes(tex.pixels)
        if tex.compression == "none":
            levels = (
                _txd_codec.mip_chain(pixels, tex.width, tex.height) if tex.mipmaps else [pixels]
            )
            out[i] = [_bgra(data, tex.has_alpha) for data in levels]
        else:
            jobs.append(
                (pixels, tex.width, tex.height, tex.compression, tex.has_alpha, tex.mipmaps)
            )
            slots.append(i)
    for i, levels in zip(slots, _txd_codec.encode_textures(jobs), strict=True):
        out[i] = levels
    return out


def _chunk(chunk_id: int, payload: bytes) -> bytes:
    return struct.pack("<III", chunk_id, len(payload), RW_VERSION_3_6_0_3) + payload


def _texture_native(tex: Texture | EncodedTexture, encoded: list[bytes] | None = None) -> bytes:
    if isinstance(tex, EncodedTexture):
        raster, d3d, depth, flags = tex.raster_format, tex.d3d_format, tex.depth, tex.flags
        levels = list(tex.levels)
        filt = tex.filter_flags
    else:
        raster, d3d, depth, flags = raster_header(tex)
        levels = encode_levels(tex) if encoded is None else encoded
        filt = filter_flags(tex)
    body = bytearray(struct.pack("<II", PLATFORM_D3D, filt))
    body += tex.name.encode("ascii").ljust(NAME_FIELD, b"\x00")
    body += bytes(NAME_FIELD)  # mask name
    body += struct.pack(
        "<IIHHBBBB",
        raster,
        d3d,
        tex.width,
        tex.height,
        depth,
        len(levels),
        RASTER_TYPE_TEXTURE,
        flags,
    )
    for data in levels:
        body += struct.pack("<I", len(data)) + data
    return _chunk(
        CHUNK_TEXTURE_NATIVE, _chunk(CHUNK_STRUCT, bytes(body)) + _chunk(CHUNK_EXTENSION, b"")
    )


def build_txd(textures: Iterable[Texture | EncodedTexture]) -> bytes:
    """The bytes ``write_txd`` writes.

    Textures are stored sorted by lower-cased name, so the output does not depend on
    input order. Names that are equal ignoring case are rejected, because the game
    looks textures up case-insensitively.
    """
    by_key: dict[str, Texture | EncodedTexture] = {}
    for tex in textures:
        if not isinstance(tex, Texture | EncodedTexture):
            raise TypeError(f"expected Texture, got {type(tex).__name__}")
        key = tex.name.lower()
        if key in by_key:
            raise ValueError(f"duplicate texture name {tex.name!r} (names are case-insensitive)")
        by_key[key] = tex
    if len(by_key) > MAX_TEXTURES:
        raise ValueError(f"{len(by_key)} textures; a TXD holds at most {MAX_TEXTURES}")
    # Every texture to encode goes to the encoder in one call, so the native encoder can
    # spread them over all cores; the dictionary is assembled in name order as before.
    raw = [(key, tex) for key, tex in by_key.items() if isinstance(tex, Texture)]
    encoded = dict(zip([k for k, _ in raw], encode_many([t for _, t in raw]), strict=True))
    body = bytearray(_chunk(CHUNK_STRUCT, struct.pack("<HH", len(by_key), DEVICE_D3D9)))
    for key in sorted(by_key):
        body += _texture_native(by_key[key], encoded.get(key))
    body += _chunk(CHUNK_EXTENSION, b"")
    return _chunk(CHUNK_TEXTURE_DICTIONARY, bytes(body))


def write_txd(textures: Iterable[Texture | EncodedTexture], path: Path) -> None:
    """Write ``textures`` as a San Andreas PC texture dictionary at ``path``."""
    data = build_txd(textures)
    Path(path).write_bytes(data)
