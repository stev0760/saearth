"""Facade and roof textures for generated buildings, composed from stock pieces.

Rule 1 holds as for the roads (``saearth.generate.roadlook``): the stock textures are
read from the user's install at build time (``saearth.catalog.looks``), composed in
memory, and written only into the map's own TXD in the build folder. Only names live
in the repo (``data/textures/stock-looks.txt``, ``data/presets/<region>.txt``).

A *look key* names one material of the building meshes:

- ``f/<facade>/upper``: one bay of one storey with its window, either a stock sheet
  (``Facade.upper``) or composed from the plain wall and the window piece; walls whose
  ``upper`` is the plain wall itself are drawn with metric UVs (``LookSpec.metric``);
- ``f/<facade>/plain``: the plain tiling wall (gable ends, party walls, narrow edges,
  parapets), metric UVs;
- ``f/<facade>/<band>@<h>``: a ground-floor bay of the street side ``h`` metres tall
  (``band_key_height``), the wall with a ``door``, ``shop`` window, ``shopdoor``,
  ``garage`` door or ``dock`` door composed onto it;
- ``r/<look>``: a roof look, metric UVs;
- ``x/<part>``: the preset's ``defaults`` (foundation, soffit, chimney, porch, dock,
  canopy, spire), metric UVs.

Bay textures are drawn so that one texture repeat is one bay wide and one band (storey)
tall; the mesh gives every wall edge a whole number of bays. Texture rows run from the
top of the image (V = 0, the writers' convention): V grows downwards on a wall.

Colour: a look's *norm* is the mean colour of its wall pixels (the plain wall's mean for
a composed bay, the texture's mean for a stock sheet or roof). A vertex coloured
``128 * paint / norm`` shows the wall at the paint colour on average (the game shows a
textured surface at ``texture * vertex colour / 128``, docs/spikes/16), with the window
and door pieces at their own relative brightness. ``LookSpec.reading`` is the colour a
look reads as unpainted: the look table's ``tint`` or the texture mean.
"""

from __future__ import annotations

import hashlib
from collections.abc import Iterable, Mapping
from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

from saearth.catalog.looks import StockLook
from saearth.generate.building_preset import BuildingPreset, Facade

U8 = NDArray[np.uint8]
F64 = NDArray[np.float64]
Rgb3 = tuple[float, float, float]

__all__ = [
    "BAND_KINDS",
    "EXTRA_PARTS",
    "NOMINAL_STOREY_M",
    "FacadeLooks",
    "FacadeTexture",
    "LookSpec",
    "band_key",
    "band_key_height",
    "build_facade_looks",
    "compose_bay",
    "resample",
    "texture_name",
]

BAND_KINDS = ("door", "shop", "shopdoor", "garage", "dock")
EXTRA_PARTS = ("foundation", "soffit", "chimney", "porch", "dock", "canopy", "spire")
NOMINAL_STOREY_M = 3.0
"""Composed upper-storey bays are drawn for this storey height (the mesh maps one
storey, whatever its height, onto one texture repeat)."""
BAY_PX = 256
"""Width of a composed bay texture in pixels."""
MIN_PX, MAX_PX = 64, 512


@dataclass(frozen=True)
class LookSpec:
    key: str
    texture: str
    """Texture name in the map TXD."""
    norm: Rgb3
    reading: Rgb3
    width_m: float
    """Metric looks: width of one repeat. Bay looks: the facade's bay."""
    height_m: float
    metric: bool


@dataclass(frozen=True)
class FacadeTexture:
    """One texture for the map TXD: a stock texture copied as stored (``look``) or a
    composed RGBA image (``rgba``)."""

    name: str
    look: str | None = None
    rgba: U8 | None = None


@dataclass(frozen=True, eq=False)
class FacadeLooks:
    specs: Mapping[str, LookSpec]

    def __contains__(self, key: object) -> bool:
        return key in self.specs

    def __getitem__(self, key: str) -> LookSpec:
        return self.specs[key]


def band_key_height(h: float) -> float:
    """Ground-floor band heights are rounded to half a metre for the texture key, so a
    region needs only a few composed ground bays per facade."""
    return max(1.0, round(h * 2.0) / 2.0)


def band_key(facade: str, band: str, height: float | None = None) -> str:
    if band in BAND_KINDS:
        if height is None:
            raise ValueError(f"band {band!r} needs a height")
        return f"f/{facade}/{band}@{band_key_height(height):.1f}"
    return f"f/{facade}/{band}"


def texture_name(key: str) -> str:
    """A TXD texture name (at most 31 characters) for a look key or stock look."""
    plain = "sae_" + key.replace("/", "_").replace("@", "_").replace(".", "")
    if len(plain) <= 31:
        return plain
    digest = hashlib.sha256(key.encode("utf-8")).hexdigest()[:8]
    return plain[:22] + "_" + digest


def resample(img: U8, size: tuple[int, int]) -> U8:
    """Bilinear resample of an (h, w, 4) image to ``size`` (h, w); for shrinking by
    more than two, it first box-filters by whole factors so pieces do not alias."""
    a = np.asarray(img, dtype=np.float64)
    h, w = size
    while (
        a.shape[0] >= 2 * h and a.shape[1] >= 2 * w and a.shape[0] % 2 == 0 and a.shape[1] % 2 == 0
    ):
        a = (a[0::2, 0::2] + a[1::2, 0::2] + a[0::2, 1::2] + a[1::2, 1::2]) / 4.0
    sh, sw = a.shape[:2]
    ys = np.clip((np.arange(h) + 0.5) * sh / h - 0.5, 0, sh - 1)
    xs = np.clip((np.arange(w) + 0.5) * sw / w - 0.5, 0, sw - 1)
    y0 = np.floor(ys).astype(np.int64)
    x0 = np.floor(xs).astype(np.int64)
    y1 = np.minimum(y0 + 1, sh - 1)
    x1 = np.minimum(x0 + 1, sw - 1)
    fy = (ys - y0)[:, None, None]
    fx = (xs - x0)[None, :, None]
    top = a[y0][:, x0] * (1 - fx) + a[y0][:, x1] * fx
    bot = a[y1][:, x0] * (1 - fx) + a[y1][:, x1] * fx
    out: U8 = np.clip(np.rint(top * (1 - fy) + bot * fy), 0, 255).astype(np.uint8)
    return out


def _pow2(n: float) -> int:
    v = int(2 ** round(np.log2(max(n, 1.0))))
    return min(max(v, MIN_PX), MAX_PX)


def _tile(base: U8, size: tuple[int, int], repeats: tuple[int, int]) -> U8:
    bh, bw = base.shape[:2]
    h, w = size
    xs = (np.floor((np.arange(w) + 0.5) / w * repeats[0] * bw).astype(np.int64)) % bw
    ys = (np.floor((np.arange(h) + 0.5) / h * repeats[1] * bh).astype(np.int64)) % bh
    out: U8 = base[ys][:, xs].copy()
    return out


def compose_bay(
    wall: U8,
    wall_size_m: tuple[float, float],
    bay_m: float,
    band_m: float,
    piece: U8 | None = None,
    piece_size_m: tuple[float, float] = (1.0, 1.0),
    bottom_m: float = 0.0,
    *,
    count: int = 1,
    width_px: int = BAY_PX,
) -> U8:
    """One bay ``bay_m`` wide and ``band_m`` tall: the wall tiled a whole number of
    times each way (about ``wall_size_m`` per repeat, so the bay tiles seamlessly), with
    ``count`` copies of ``piece`` (``piece_size_m``, shrunk to fit) spread evenly across
    and standing ``bottom_m`` above the bottom edge. Rows run top to bottom."""
    h_px = _pow2(width_px * band_m / bay_m)
    nx = max(1, round(bay_m / wall_size_m[0]))
    ny = max(1, round(band_m / wall_size_m[1]))
    img = _tile(np.asarray(wall, dtype=np.uint8), (h_px, width_px), (nx, ny))
    if piece is not None and count > 0:
        slot = bay_m / count
        pw = min(piece_size_m[0], slot * 0.92)
        ph = min(piece_size_m[1], max(band_m - bottom_m - 0.1, 0.2))
        w_px = max(2, round(pw / bay_m * width_px))
        hp_px = max(2, round(ph / band_m * h_px))
        scaled = resample(np.asarray(piece, dtype=np.uint8), (hp_px, w_px))
        bottom_px = h_px - round(bottom_m / band_m * h_px)
        y0 = max(bottom_px - hp_px, 0)
        rows = min(hp_px, bottom_px - y0)
        for k in range(count):
            cx = (k + 0.5) * slot / bay_m * width_px
            x0 = round(cx - w_px / 2)
            x0 = min(max(x0, 0), width_px - w_px)
            img[y0 : y0 + rows, x0 : x0 + w_px] = scaled[hp_px - rows :, :]
    img[..., 3] = 255
    return img


def _mean(img: U8) -> Rgb3:
    m = np.asarray(img, dtype=np.float64)[..., :3].reshape(-1, 3).mean(axis=0)
    return (float(m[0]), float(m[1]), float(m[2]))


def _reading(look: StockLook, img: U8) -> Rgb3:
    return look.tint if look.tint is not None else _mean(img)


def _facade_band(
    facade: Facade,
    band: str,
    height: float,
    table: Mapping[str, StockLook],
    images: Mapping[str, U8],
) -> U8:
    wall = images[facade.wall]
    wlook = table[facade.wall]
    wall_size = (wlook.metres, wlook.height_m)
    piece_look = facade.piece(band)
    if piece_look is None:
        raise KeyError(f"facade {facade.name!r} has no {band} piece")
    plook = table[piece_look]
    count = 1
    bottom = 0.0
    if band == "window":
        bottom = facade.sill_m
    if band == "shop":
        count = max(1, int((facade.bay_m - 0.3) // plook.metres))
    if band == "dock":
        bottom = 0.0
    return compose_bay(
        wall,
        wall_size,
        facade.bay_m,
        height,
        images[piece_look],
        (plook.metres, plook.height_m),
        bottom,
        count=count,
    )


def build_facade_looks(
    preset: BuildingPreset,
    table: Mapping[str, StockLook],
    images: Mapping[str, U8],
    keys: Iterable[str],
) -> tuple[FacadeLooks, list[FacadeTexture]]:
    """The specs and textures of the look ``keys`` (see the module docstring). ``images``
    holds the decoded RGBA of every stock look the keys need (``needed_stock_looks``).
    Stock looks are copied once, however many keys use them."""
    specs: dict[str, LookSpec] = {}
    textures: dict[str, FacadeTexture] = {}

    def stock(look: str) -> str:
        name = texture_name("l/" + look)
        if name not in textures:
            textures[name] = FacadeTexture(name, look=look)
        return name

    for key in sorted(set(keys)):
        kind, _, rest = key.partition("/")
        if kind == "r" or kind == "x":
            look = rest if kind == "r" else preset.defaults[rest]
            lk = table[look]
            img = images[look]
            specs[key] = LookSpec(
                key, stock(look), _mean(img), _reading(lk, img), lk.metres, lk.height_m, True
            )
            continue
        if kind != "f":
            raise KeyError(f"unknown look key {key!r}")
        fname, _, band = rest.partition("/")
        facade = preset.facades[fname]
        wlook = table[facade.wall]
        wimg = images[facade.wall]
        if band == "plain" or (band == "upper" and facade.upper == facade.wall):
            specs[key] = LookSpec(
                key,
                stock(facade.wall),
                _mean(wimg),
                _reading(wlook, wimg),
                wlook.metres,
                wlook.height_m,
                True,
            )
        elif band == "upper" and facade.upper is not None:
            ulook = table[facade.upper]
            uimg = images[facade.upper]
            specs[key] = LookSpec(
                key,
                stock(facade.upper),
                _mean(uimg),
                _reading(ulook, uimg),
                facade.bay_m,
                NOMINAL_STOREY_M,
                False,
            )
        else:
            name = texture_name(key)
            if band == "upper":
                img = _facade_band(facade, "window", NOMINAL_STOREY_M, table, images)
                height = NOMINAL_STOREY_M
            else:
                kind_b, _, h_text = band.partition("@")
                height = float(h_text)
                img = _facade_band(facade, kind_b, height, table, images)
            textures[name] = FacadeTexture(name, rgba=img)
            specs[key] = LookSpec(
                key,
                name,
                _mean(wimg),
                _reading(wlook, wimg),
                facade.bay_m,
                height,
                False,
            )
    return FacadeLooks(specs), [textures[k] for k in sorted(textures)]


def needed_stock_looks(preset: BuildingPreset, keys: Iterable[str]) -> set[str]:
    """The stock looks the look ``keys`` are made from."""
    out: set[str] = set()
    for key in keys:
        kind, _, rest = key.partition("/")
        if kind == "r":
            out.add(rest)
        elif kind == "x":
            out.add(preset.defaults[rest])
        elif kind == "f":
            fname, _, band = rest.partition("/")
            f = preset.facades[fname]
            out.add(f.wall)
            if band == "upper":
                out.add(f.upper if f.upper is not None else f.window or f.wall)
            elif band != "plain":
                piece = f.piece(band.partition("@")[0])
                if piece is not None:
                    out.add(piece)
    return out
