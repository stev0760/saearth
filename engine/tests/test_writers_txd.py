from __future__ import annotations

import random
import struct
from pathlib import Path
from typing import Any

import pytest
from rwfury import Txd

from saearth.writers import _txd_dxt
from saearth.writers.txd import (
    D3DFMT_A8R8G8B8,
    D3DFMT_DXT1,
    D3DFMT_DXT5,
    D3DFMT_X8R8G8B8,
    Compression,
    Texture,
    build_txd,
    write_txd,
)

# DXT error bounds against the box-filtered reference, per channel, on the 256 x 256
# gradient below (three independent ramps, so each 4 x 4 block is a plane in colour
# space that a DXT line can only approximate). Measured on level 0: DXT1 max 5, mean
# 1.14; DXT5 colour max 5, alpha max 0, mean 0.85 over RGBA. rwfury expands 565 with
# x * 255 // 31 where Direct3D replicates bits, adding up to 1 to the encoder's error.
LEVEL0_MAX_ERROR = 8
LEVEL0_MEAN_ERROR = 1.5
# Smaller levels have steeper per-pixel gradients, and a block with 4 palette entries
# cannot follow them (inherent to DXT; the 8 x 8 level measures max 67, mean 19).
# This looser bound only catches gross errors such as misplaced blocks or levels.
MIP_MEAN_ERROR = 40.0


def gradient(w: int, h: int) -> bytes:
    out = bytearray()
    for y in range(h):
        for x in range(w):
            out += bytes(
                (
                    x * 255 // max(1, w - 1),
                    y * 255 // max(1, h - 1),
                    (x + y) * 255 // max(1, w + h - 2),
                    255 - x * 255 // max(1, w - 1) // 2,
                )
            )
    return bytes(out)


A = (255, 0, 255, 255)
B = (0, 255, 0, 0)


def two_colour(w: int, h: int) -> bytes:
    """Two colours whose channels are 0 or 255 (exact in 565 under any expansion)."""
    out = bytearray()
    for y in range(h):
        for x in range(w):
            out += bytes(A if (x * 3 + y * 5) % 7 < 3 else B)
    return bytes(out)


def opaque(pixels: bytes) -> bytes:
    out = bytearray(pixels)
    out[3::4] = b"\xff" * (len(pixels) // 4)
    return bytes(out)


def read_back(data: bytes) -> list[Any]:
    return list(Txd.from_bytes(data).textures)


def channel_errors(got: bytes, want: bytes, channels: tuple[int, ...]) -> tuple[int, float]:
    diffs = [abs(got[i + c] - want[i + c]) for i in range(0, len(want), 4) for c in channels]
    return max(diffs), sum(diffs) / len(diffs)


def native_headers(data: bytes) -> list[dict[str, Any]]:
    """Parse our own output's chunk tree and native headers directly from the bytes."""
    cid, size, ver = struct.unpack_from("<III", data, 0)
    assert (cid, size, ver) == (0x16, len(data) - 12, 0x1803FFFF)
    assert struct.unpack_from("<III", data, 12) == (1, 4, 0x1803FFFF)
    count, device = struct.unpack_from("<HH", data, 24)
    assert device == 2
    off = 28
    out = []
    for _ in range(count):
        tid, tsize, tver = struct.unpack_from("<III", data, off)
        assert (tid, tver) == (0x15, 0x1803FFFF)
        sid, ssize, sver = struct.unpack_from("<III", data, off + 12)
        assert (sid, sver) == (1, 0x1803FFFF)
        p = off + 24
        platform, filt = struct.unpack_from("<II", data, p)
        rf, d3d, w, h, depth, mips, rtype, flags = struct.unpack_from("<IIHHBBBB", data, p + 72)
        q = p + 88
        sizes = []
        for _m in range(mips):
            (n,) = struct.unpack_from("<I", data, q)
            sizes.append(n)
            q += 4 + n
        assert q - p == ssize
        assert struct.unpack_from("<III", data, q) == (3, 0, 0x1803FFFF)
        assert q + 12 == off + 12 + tsize
        out.append(
            dict(
                platform=platform,
                filter=filt,
                name=data[p + 8 : p + 40],
                mask=data[p + 40 : p + 72],
                raster=rf,
                d3d=d3d,
                width=w,
                height=h,
                depth=depth,
                mips=mips,
                raster_type=rtype,
                flags=flags,
                sizes=sizes,
            )
        )
        off += 12 + tsize
    assert struct.unpack_from("<III", data, off) == (3, 0, 0x1803FFFF)
    assert off + 12 == len(data)
    return out


@pytest.mark.parametrize(
    ("compression", "alpha", "raster", "d3d", "depth", "flags"),
    [
        ("none", True, 0x0500, D3DFMT_A8R8G8B8, 32, 1),
        ("none", False, 0x0600, D3DFMT_X8R8G8B8, 32, 0),
        ("dxt1", False, 0x0200, D3DFMT_DXT1, 16, 8),
        ("dxt1", True, 0x0100, D3DFMT_DXT1, 16, 9),
        ("dxt5", True, 0x0300, D3DFMT_DXT5, 16, 9),
    ],
)
@pytest.mark.parametrize("mipmaps", [True, False])
def test_headers(
    compression: Any, alpha: bool, raster: int, d3d: int, depth: int, flags: int, mipmaps: bool
) -> None:
    tex = Texture(
        "Sae_tex_01",
        32,
        16,
        gradient(32, 16),
        has_alpha=alpha,
        compression=compression,
        mipmaps=mipmaps,
    )
    data = build_txd([tex])
    (hdr,) = native_headers(data)
    assert hdr["platform"] == 9
    assert hdr["filter"] == 0x1106
    assert hdr["name"] == b"Sae_tex_01".ljust(32, b"\x00")
    assert hdr["mask"] == bytes(32)
    assert hdr["raster"] == raster | (0x8000 if mipmaps else 0)
    assert (hdr["d3d"], hdr["depth"], hdr["raster_type"], hdr["flags"]) == (d3d, depth, 4, flags)
    assert (hdr["width"], hdr["height"]) == (32, 16)
    assert hdr["mips"] == (6 if mipmaps else 1)
    (got,) = read_back(data)
    assert (got.name, got.width, got.height, got.mipmap_count) == (
        "Sae_tex_01",
        32,
        16,
        hdr["mips"],
    )
    assert got.compression_name == {"none": "none", "dxt1": "DXT1", "dxt5": "DXT5"}[compression]
    assert got.raster_format == hdr["raster"]
    assert got.alpha_name == ""


def test_non_square_mip_sizes() -> None:
    """Stock 64 x 32 DXT1 chains have 7 levels: 1024, 256, 64, 16, 8, 8, 8 bytes."""
    data = build_txd([Texture("t", 64, 32, gradient(64, 32))])
    (hdr,) = native_headers(data)
    assert hdr["sizes"] == [1024, 256, 64, 16, 8, 8, 8]
    data = build_txd([Texture("t", 64, 32, gradient(64, 32), has_alpha=True, compression="dxt5")])
    assert native_headers(data)[0]["sizes"] == [2048, 512, 128, 32, 16, 16, 16]
    data = build_txd([Texture("t", 4, 1, gradient(4, 1), compression="none")])
    assert native_headers(data)[0]["sizes"] == [16, 8, 4]


def test_mip_dimensions() -> None:
    assert _txd_dxt.mip_dimensions(8, 2) == [(8, 2), (4, 1), (2, 1), (1, 1)]
    assert _txd_dxt.mip_dimensions(1, 1) == [(1, 1)]


def test_box_filter() -> None:
    px = bytes([0, 10, 20, 255, 1, 11, 21, 255, 3, 13, 23, 0, 4, 14, 24, 0])  # 2 x 2
    assert _txd_dxt.downsample(px, 2, 2) == bytes([2, 12, 22, 128])  # (8 + 2) // 4 = 2
    assert _txd_dxt.downsample(px, 4, 1) == bytes([1, 11, 21, 255, 4, 14, 24, 0])
    assert _txd_dxt.downsample(px, 1, 4) == bytes([1, 11, 21, 255, 4, 14, 24, 0])


@pytest.mark.parametrize("alpha", [True, False])
def test_uncompressed_round_trip_exact(tmp_path: Path, alpha: bool) -> None:
    w, h = 16, 8
    px = gradient(w, h)
    out = tmp_path / "t.txd"
    write_txd([Texture("grad", w, h, px, has_alpha=alpha, compression="none")], out)
    (tex,) = list(Txd.from_file(str(out)).textures)
    levels, _ = tex.to_rgba()
    want = _txd_dxt.mip_chain(px if alpha else opaque(px), w, h)
    assert len(levels) == len(want) == 5
    assert levels == want


def test_uncompressed_any_size_without_mipmaps() -> None:
    px = gradient(13, 7)
    (tex,) = read_back(build_txd([Texture("odd", 13, 7, px, compression="none", mipmaps=False)]))
    assert tex.mipmap_count == 1
    assert tex.to_rgba()[0] == [opaque(px)]


@pytest.mark.parametrize(
    ("compression", "alpha", "channels"),
    [("dxt1", False, (0, 1, 2)), ("dxt5", True, (0, 1, 2, 3))],
)
def test_dxt_gradient_error_bound(compression: Any, alpha: bool, channels: tuple[int, ...]) -> None:
    w = h = 256
    px = gradient(w, h)
    (tex,) = read_back(
        build_txd([Texture("g", w, h, px, has_alpha=alpha, compression=compression)])
    )
    levels, _ = tex.to_rgba()
    want = _txd_dxt.mip_chain(px, w, h)
    assert len(levels) == len(want) == 9
    worst, mean = channel_errors(levels[0], want[0], channels)
    assert worst <= LEVEL0_MAX_ERROR
    assert mean <= LEVEL0_MEAN_ERROR
    for got, ref in zip(levels[1:], want[1:], strict=True):
        assert len(got) == len(ref)
        assert channel_errors(got, ref, channels)[1] <= MIP_MEAN_ERROR


@pytest.mark.parametrize(
    ("compression", "alpha"), [("dxt1", False), ("dxt1", True), ("dxt5", True)]
)
def test_dxt_two_colour_mips_exact(compression: Any, alpha: bool) -> None:
    """Left half A, right half B: every level down to 2 x 2 holds only A and B."""
    w = h = 32
    px = b"".join(bytes(A if x < w // 2 else B) for _y in range(h) for x in range(w))
    tex = Texture("halves", w, h, px, has_alpha=alpha, compression=compression)
    (got,) = read_back(build_txd([tex]))
    levels, _ = got.to_rgba()
    want = _txd_dxt.mip_chain(px, w, h)
    assert len(levels) == 6
    for level, ref in zip(levels[:-1], want[:-1], strict=True):
        if compression == "dxt1":
            ref = opaque(ref)
            if alpha:  # B has alpha 0: transparent black
                ref = ref.replace(bytes((0, 255, 0, 255)), bytes(4))
        assert level == ref


@pytest.mark.parametrize(
    ("compression", "alpha"), [("dxt1", False), ("dxt1", True), ("dxt5", True)]
)
def test_dxt_two_colour_exact(compression: Any, alpha: bool) -> None:
    w, h = 32, 16
    px = two_colour(w, h)
    tex = Texture("two", w, h, px, has_alpha=alpha, compression=compression, mipmaps=False)
    (got,) = read_back(build_txd([tex]))
    (level,) = got.to_rgba()[0]
    if compression == "dxt5":
        assert level == px
    elif alpha:
        # alpha 0 pixels become transparent black, the others keep their colour
        want = bytearray(px)
        for i in range(0, len(want), 4):
            if want[i + 3] < 128:
                want[i : i + 4] = bytes(4)
        assert level == bytes(want)
    else:
        assert level == opaque(px)


def test_dxt1_alpha_threshold_and_mips() -> None:
    w, h = 16, 16
    px = gradient(w, h)  # alpha falls from 255 to 128 left to right
    cut = bytearray(px)
    for i in range(0, len(cut), 4):
        cut[i + 3] = 0 if (i // 4) % w < 5 else 200
    (tex,) = read_back(build_txd([Texture("cut", w, h, bytes(cut), has_alpha=True)]))
    levels, _ = tex.to_rgba()
    for got, ref in zip(levels, _txd_dxt.mip_chain(bytes(cut), w, h), strict=True):
        for i in range(3, len(ref), 4):
            assert got[i] == (255 if ref[i] >= 128 else 0)


def test_single_colour_and_tiny_levels() -> None:
    px = bytes((120, 64, 200, 255)) * 16
    combos: list[tuple[Compression, bool]] = [("dxt1", False), ("dxt5", True)]
    for comp, alpha in combos:
        (tex,) = read_back(build_txd([Texture("c", 4, 4, px, has_alpha=alpha, compression=comp)]))
        levels, _ = tex.to_rgba()
        assert [len(lv) for lv in levels] == [64, 16, 4]
        for lv in levels:
            assert channel_errors(lv, px[: len(lv)], (0, 1, 2))[0] <= 5
            assert all(a == 255 for a in lv[3::4])


def test_several_textures_sorted_and_deterministic(tmp_path: Path) -> None:
    textures = [
        Texture("zeta", 8, 8, gradient(8, 8)),
        Texture("Alpha", 16, 4, gradient(16, 4), has_alpha=True, compression="dxt5"),
        Texture("mid", 4, 4, gradient(4, 4), compression="none", mipmaps=False),
    ]
    write_txd(textures, tmp_path / "a.txd")
    write_txd(list(reversed(textures)), tmp_path / "b.txd")
    write_txd(textures, tmp_path / "c.txd")
    a = (tmp_path / "a.txd").read_bytes()
    assert a == (tmp_path / "b.txd").read_bytes() == (tmp_path / "c.txd").read_bytes()
    assert [t.name for t in Txd.from_file(str(tmp_path / "a.txd")).textures] == [
        "Alpha",
        "mid",
        "zeta",
    ]


def test_empty_dictionary() -> None:
    data = build_txd([])
    assert native_headers(data) == []
    assert read_back(data) == []


def test_address_and_filter_flags() -> None:
    tex = Texture("t", 4, 4, gradient(4, 4), filter="linear", address_u="mirror", address_v="clamp")
    assert native_headers(build_txd([tex]))[0]["filter"] == 0x3202


@pytest.mark.parametrize(
    ("kwargs", "message"),
    [
        (dict(name=""), "texture name"),
        (dict(name="a" * 32), "texture name"),
        (dict(name="bad name"), "texture name"),
        (dict(name="bad.png"), "texture name"),
        (dict(width=0), "width"),
        (dict(width=4096, height=4096), "width"),
        (dict(width=12), "power-of-two"),
        (dict(width=2, height=2), "at least 4"),
        (dict(compression="none", width=12), "mipmaps need power-of-two"),
        (dict(compression="dxt3"), "compression"),
        (dict(compression="dxt5"), "dxt5 is for textures with alpha"),
        (dict(pixels=b"\x00" * 63), "pixels hold 63 bytes"),
        (dict(filter="bilinear"), "filter"),
        (dict(address_u="repeat"), "address_u"),
    ],
)
def test_invalid_texture(kwargs: dict[str, Any], message: str) -> None:
    args: dict[str, Any] = dict(name="ok", width=4, height=4)
    args.update(kwargs)
    if "pixels" not in args:
        args["pixels"] = bytes(args["width"] * args["height"] * 4)
    with pytest.raises(ValueError, match=message):
        Texture(**args)


def test_invalid_pixels_type() -> None:
    with pytest.raises(TypeError, match="bytes"):
        Texture("t", 1, 1, [0, 0, 0, 0], compression="none")  # type: ignore[arg-type]


def test_name_limit_fits_field() -> None:
    name = "n" * 31
    (hdr,) = native_headers(build_txd([Texture(name, 4, 4, bytes(64))]))
    assert hdr["name"] == name.encode() + b"\x00"


def test_duplicate_names_rejected() -> None:
    with pytest.raises(ValueError, match="duplicate texture name"):
        build_txd([Texture("Road", 4, 4, bytes(64)), Texture("road", 4, 4, bytes(64))])


def test_not_a_texture_rejected() -> None:
    with pytest.raises(TypeError, match="expected Texture"):
        build_txd(["road"])  # type: ignore[list-item]


def test_reencoding_dxt_output_is_near_lossless() -> None:
    """Pixels decoded from DXT1 already lie on block lines, so a second pass must find
    (nearly) the same blocks. Catches endpoint-fitting bugs that smooth gradients hide."""
    rng = random.Random(7)
    w = h = 32
    px = bytes(rng.randrange(256) if i % 4 != 3 else 255 for i in range(w * h * 4))
    first = read_back(build_txd([Texture("n", w, h, px, mipmaps=False)]))[0].to_rgba()[0][0]
    _worst, mean = channel_errors(first, px, (0, 1, 2))
    assert mean <= 60.0  # uniform noise: the first pass is lossy by nature (measured 42)
    second = read_back(build_txd([Texture("n", w, h, first, mipmaps=False)]))[0].to_rgba()[0][0]
    _worst, mean = channel_errors(second, first, (0, 1, 2))
    assert mean <= 1.0
