"""Checks the TXD writer's headers against the developer's own SA install.

Stock textures are decoded with rwfury, re-encoded with our writer in the same format
and their native headers compared field for field. Game files are read at run time
only; nothing from them is stored. Skipped when SAEARTH_SA_INSTALL is unset (rule 1).
"""

from __future__ import annotations

import struct
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from rwfury import Img, Txd

from saearth.writers.txd import ADDRESSING, FILTER_MODES, Texture, build_txd

pytestmark = pytest.mark.game_files

PER_KIND = 3  # stock textures compared per kind
# Mean per-channel (RGBA) difference between rwfury's decode of the stock texture and
# of our re-encoding of that decode, level 0. Measured on the 15 DXT samples: mean 0.01
# to 0.33, max single-channel difference 3 to 27 (a few blocks where the stock encoder
# found a better fit than ours).
DXT_MEAN_DIFF = 1.0


def natives(data: bytes) -> Iterator[dict[str, Any]]:
    """Header fields of every texture native in a TXD, read from the raw bytes."""
    assert struct.unpack_from("<I", data, 0)[0] == 0x16
    count, device = struct.unpack_from("<HH", data, 24)
    off = 28
    for _ in range(count):
        cid, tsize, tver = struct.unpack_from("<III", data, off)
        sid, ssize, sver = struct.unpack_from("<III", data, off + 12)
        p = off + 24
        platform, filt = struct.unpack_from("<II", data, p)
        rf, d3d, w, h, depth, mips, rtype, flags = struct.unpack_from("<IIHHBBBB", data, p + 72)
        q = p + 88
        sizes = []
        for _m in range(mips):
            (n,) = struct.unpack_from("<I", data, q)
            sizes.append(n)
            q += 4 + n
        yield dict(
            versions=(tver, sver),
            device=device,
            chunk_ids=(cid, sid),
            struct_is_header_plus_mips=ssize == q - p,
            extension=struct.unpack_from("<III", data, q),
            extension_closes_native=q + 12 == off + 12 + tsize,
            platform=platform,
            filter=filt,
            name=data[p + 8 : p + 40],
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
        off += 12 + tsize


def kind(h: dict[str, Any]) -> str | None:
    raster, d3d, flags = h["raster"] & ~0x8000, h["d3d"], h["flags"]
    known = {
        (0x0200, 0x31545844, 8): "dxt1",
        (0x0100, 0x31545844, 9): "dxt1a",
        (0x0300, 0x35545844, 9): "dxt5",
        (0x0500, 21, 1): "8888",
        (0x0600, 22, 0): "888",
    }
    k = known.get((raster, d3d, flags))
    if k is None or h["sizes"][0] == 0:
        return None
    if h["raster"] & 0x8000:
        # only full chains whose small levels hold real blocks can be decoded fully
        k += "+mips" if all(h["sizes"]) else "+mips-empty-tail"
    return k


# Kinds that must each be found, so a pass always means each was compared. DXT5 only
# occurs in the loose models/ps3btns.txd; stock alpha textures are otherwise DXT3.
REQUIRED = ("dxt1", "dxt1+mips", "dxt1+mips-empty-tail", "dxt1a", "dxt5", "888", "8888")


@pytest.fixture
def samples(sa_install: Path) -> dict[str, list[tuple[str, bytes, int]]]:
    """Up to PER_KIND (source, TXD bytes, texture index) per kind, in a stable order."""
    found: dict[str, list[tuple[str, bytes, int]]] = {}

    def scan(source: str, data: bytes) -> bool:
        for i, h in enumerate(natives(data)):
            k = kind(h)
            if k is not None and len(found.setdefault(k, [])) < PER_KIND:
                found[k].append((source, data, i))
        return all(len(found.get(k, [])) >= PER_KIND for k in REQUIRED)

    ps3 = sa_install / "models" / "ps3btns.txd"
    if ps3.is_file():
        scan("models/ps3btns.txd", ps3.read_bytes())
    img = Img.from_file(str(sa_install / "models" / "gta3.img"))
    for name in sorted(e.name for e in img.entries if e.name.lower().endswith(".txd")):
        if scan(f"gta3.img/{name}", img.read(name)):
            break
    return found


COMPARED = (
    "versions",
    "device",
    "chunk_ids",
    "struct_is_header_plus_mips",
    "extension",
    "extension_closes_native",
    "platform",
    "filter",
    "name",
    "raster",
    "d3d",
    "width",
    "height",
    "depth",
    "mips",
    "raster_type",
    "flags",
)


def test_headers_match_stock(samples: dict[str, list[tuple[str, bytes, int]]]) -> None:
    for required in REQUIRED:
        assert samples.get(required), f"no stock sample of kind {required}"
    filters = {v: k for k, v in FILTER_MODES.items()}
    addressing = {v: k for k, v in ADDRESSING.items()}
    report = []
    for k, items in sorted(samples.items()):
        for source, data, index in items:
            stock_h = list(natives(data))[index]
            stock_tex = Txd.from_bytes(data).textures[index]
            levels, _ = stock_tex.to_rgba()
            compression = {"dxt1": "dxt1", "dxt1a": "dxt1", "dxt5": "dxt5"}.get(
                k.split("+")[0], "none"
            )
            filt = stock_h["filter"]
            tex = Texture(
                name=stock_tex.name,
                width=stock_tex.width,
                height=stock_tex.height,
                pixels=levels[0],
                has_alpha=bool(stock_h["flags"] & 1),
                compression=compression,  # type: ignore[arg-type]
                mipmaps=bool(stock_h["raster"] & 0x8000),
                filter=filters[filt & 0xFF],  # type: ignore[arg-type]
                address_u=addressing[(filt >> 8) & 0xF],  # type: ignore[arg-type]
                address_v=addressing[(filt >> 12) & 0xF],  # type: ignore[arg-type]
            )
            ours = build_txd([tex])
            (our_h,) = list(natives(ours))
            where = f"{k} {source} #{index} {stock_tex.name}"
            for field in COMPARED:
                assert our_h[field] == stock_h[field], f"{where}: {field}"
            # Mip size prefixes: equal, except that some stock chains store levels
            # smaller than one 4 x 4 block with size 0 where we store the full block.
            for level, (ours_n, stock_n) in enumerate(
                zip(our_h["sizes"], stock_h["sizes"], strict=True)
            ):
                w = max(1, tex.width >> level)
                h = max(1, tex.height >> level)
                if compression != "none" and (w < 4 or h < 4) and stock_n == 0:
                    continue
                assert ours_n == stock_n, f"{where}: size of level {level}"
            (again,) = list(Txd.from_bytes(ours).textures)
            ours_level0 = again.to_rgba()[0][0]
            if compression == "none":
                stock_level0 = stock_tex.mipmaps[0]
                assert again.mipmaps[0] == stock_level0, f"{where}: pixel bytes"
            else:
                diffs = [abs(a - b) for a, b in zip(ours_level0, levels[0], strict=True)]
                mean = sum(diffs) / len(diffs)
                report.append(f"{where}: mean {mean:.2f}, max {max(diffs)}")
                assert mean <= DXT_MEAN_DIFF, f"{where}: mean difference {mean:.2f}"
    print("\n".join(report))
