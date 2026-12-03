"""The core's land-cover layer: what covers the ground in every 10 m cell of the map,
from a satellite classification, used only where OpenStreetMap maps no land use.

OpenStreetMap land use is the first word wherever it exists: a mapped wood, field,
park, car park or residential area says what is there, and this layer stays silent on
every cell whose centre lies in such an area (``mapped``). On the rest, the satellite
class fills in: unmapped woodlots and wooded strips get forest stands, and cropland and
pasture are known for the field look of a later stage. Interface and numbers:
``docs/spikes/55-map-data-sources.md``.

The grid is in the map's local frame: cell ``(r, c)`` spans ``x0 + c * 10 .. + 10`` and
``y0 + r * 10 .. + 10`` with ``(x0, y0)`` the core's south-west corner (row 0 at the
south). Each cell takes the source's class at its centre (nearest neighbour; the source
pixel is 1/12,000 degree, about 9.3 x 7 m at 40 degrees north, so no cell is invented).

Deterministic: the same cached data, box and mapped areas give the same arrays, the
same polygons in the same order and the same ids.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from enum import IntEnum

import numpy as np
from numpy.typing import NDArray

from saearth.fetch.worldcover import ATTRIBUTION, WorldCover
from saearth.generate._propfeatures import PropArea, fill_even_odd, join_rings
from saearth.model.coords import LocalFrame

__all__ = [
    "CELL_M",
    "LAND_USE_KEYS",
    "NOT_COVER",
    "Cover",
    "LandCoverLayer",
    "core_layer",
    "from_worldcover_codes",
    "mapped_land_use",
]

CELL_M = 10.0
F64 = NDArray[np.float64]
U8 = NDArray[np.uint8]
BOOL = NDArray[np.bool_]


class Cover(IntEnum):
    NODATA = 0
    WOODED = 1
    SHRUB = 2
    GRASSLAND = 3
    """Grass and pasture (also moss and lichen)."""
    CROPLAND = 4
    BUILT = 5
    BARE = 6
    """Bare or sparse vegetation, snow and ice."""
    WATER = 7
    WETLAND = 8
    """Herbaceous wetland and mangroves."""


_WORLDCOVER = {
    10: Cover.WOODED,
    20: Cover.SHRUB,
    30: Cover.GRASSLAND,
    40: Cover.CROPLAND,
    50: Cover.BUILT,
    60: Cover.BARE,
    70: Cover.BARE,
    80: Cover.WATER,
    90: Cover.WETLAND,
    95: Cover.WETLAND,
    100: Cover.GRASSLAND,
}
_LUT = np.zeros(256, dtype=np.uint8)
for _code, _cls in _WORLDCOVER.items():
    _LUT[_code] = int(_cls)


def from_worldcover_codes(codes: U8) -> U8:
    """WorldCover class codes to ``Cover`` values (unknown codes: NODATA)."""
    return _LUT[np.asarray(codes, dtype=np.uint8)]


@dataclass(frozen=True, eq=False)
class LandCoverLayer:
    classes: U8
    """``Cover`` value of every cell, shape (rows, cols), row 0 at the south."""
    mapped: BOOL
    """True where the cell centre lies in an OSM mapped land-use or cover area."""
    origin: tuple[float, float]
    """(x0, y0): local metres of the south-west corner of cell (0, 0)."""
    spacing_m: float
    source: str
    """Credit line of the data."""
    notes: tuple[str, ...] = ()

    @property
    def shape(self) -> tuple[int, int]:
        rows, cols = self.classes.shape
        return int(rows), int(cols)

    def unmapped(self, *classes: Cover) -> BOOL:
        """Cells of these classes outside every mapped area."""
        return np.isin(self.classes, [int(c) for c in classes]) & ~self.mapped

    def share(self, *classes: Cover, mapped: bool | None = None) -> float:
        """Share of all cells that are of these classes (``mapped``: only mapped or only
        unmapped cells counted in the numerator; None: all)."""
        hit = np.isin(self.classes, [int(c) for c in classes])
        if mapped is True:
            hit &= self.mapped
        elif mapped is False:
            hit &= ~self.mapped
        return float(hit.mean()) if hit.size else 0.0

    def open_share(self, *classes: Cover) -> tuple[float | None, int]:
        """(share, open cells): the share of the open land that is of these classes, and
        how many cells are open land. Open land is every cell that is not water, built-up
        ground or no data, mapped or not (the satellite's own reading of the whole
        core); the share is None when there is no open land."""
        not_open = [int(Cover.WATER), int(Cover.BUILT), int(Cover.NODATA)]
        open_land = ~np.isin(self.classes, not_open)
        n = int(open_land.sum())
        if n == 0:
            return None, 0
        hit = np.isin(self.classes, [int(c) for c in classes]) & open_land
        return float(hit.sum()) / n, n

    def cell_of(self, x: F64, y: F64) -> tuple[NDArray[np.int64], NDArray[np.int64], BOOL]:
        """(rows, cols, inside) of local points."""
        c = np.floor((np.asarray(x) - self.origin[0]) / self.spacing_m).astype(np.int64)
        r = np.floor((np.asarray(y) - self.origin[1]) / self.spacing_m).astype(np.int64)
        rows, cols = self.shape
        inside = (r >= 0) & (r < rows) & (c >= 0) & (c < cols)
        return np.clip(r, 0, rows - 1), np.clip(c, 0, cols - 1), inside

    def class_at(self, x: F64, y: F64) -> U8:
        r, c, inside = self.cell_of(x, y)
        return np.where(inside, self.classes[r, c], 0).astype(np.uint8)

    def areas(
        self,
        cls: Cover,
        *,
        min_area_m2: float = 0.0,
        kind: str | None = None,
        id_prefix: str = "worldcover",
        exclude: BOOL | None = None,
    ) -> tuple[PropArea, ...]:
        """The unmapped cells of one class as polygons on the cell edges (see the
        spike 55 interface), less the ``exclude`` cells. Sorted by id."""
        mask = self.unmapped(cls)
        if exclude is not None:
            mask &= ~exclude
        name = cls.name.lower()
        tags = (("landcover", name), ("source", "esa_worldcover"))
        out: list[PropArea] = []
        for rings, (r, c), cells in trace_regions(mask):
            if cells * self.spacing_m**2 < min_area_m2:
                continue
            x0, y0 = self.origin
            local = tuple(
                np.column_stack(
                    (x0 + ring[:, 1] * self.spacing_m, y0 + ring[:, 0] * self.spacing_m)
                )
                for ring in rings
            )
            out.append(PropArea(f"{id_prefix}:{name}/{r}_{c}", kind or name, local, tags))
        out.sort(key=lambda a: a.id)
        return tuple(out)


def core_layer(
    cover: WorldCover,
    frame: LocalFrame,
    extent: tuple[float, float],
    mapped_areas: Sequence[PropArea],
    *,
    spacing_m: float = CELL_M,
) -> LandCoverLayer:
    """The layer for the square ``extent`` (local metres, the same on both axes)."""
    lo, hi = extent
    n = round((hi - lo) / spacing_m)
    centres = lo + (np.arange(n) + 0.5) * spacing_m
    gx, gy = np.meshgrid(centres, centres)
    lon, lat = frame._inverse.transform(gx.ravel(), gy.ravel())
    codes = cover.sample(np.asarray(lat), np.asarray(lon)).reshape(n, n)
    classes = from_worldcover_codes(codes)
    mapped = mapped_mask(mapped_areas, lo, spacing_m, (n, n))
    notes = (
        f"land cover {n} x {n} cells of {spacing_m:g} m, "
        f"{float((classes == Cover.NODATA).mean()):.1%} no data, "
        f"{float(mapped.mean()):.1%} under mapped land use",
    )
    return LandCoverLayer(classes, mapped, (lo, lo), spacing_m, ATTRIBUTION, notes)


def grow(mask: BOOL, cells: int) -> BOOL:
    """``mask`` dilated by a square of ``cells`` cells each way."""
    rows, cols = mask.shape
    out = mask.copy()
    for dr in range(-cells, cells + 1):
        for dc in range(-cells, cells + 1):
            if dr == 0 and dc == 0:
                continue
            src = mask[max(0, -dr) : rows - max(0, dr), max(0, -dc) : cols - max(0, dc)]
            out[max(0, dr) : rows - max(0, -dr), max(0, dc) : cols - max(0, -dc)] |= src
    return out


def shrink(mask: BOOL, cells: int) -> BOOL:
    """``mask`` eroded by a square of ``cells`` cells each way (outside counts as in, so
    the map edge does not eat into a mask that meets it)."""
    return ~grow(~mask, cells)


def enclosed_gaps(mask: BOOL, cells: int) -> BOOL:
    """Cells outside ``mask`` that a closing of ``cells`` cells fills: gaps and corridors
    up to about ``2 * cells`` cells wide with the mask on both sides."""
    return shrink(grow(mask, cells), cells) & ~mask


def near_points(
    points: F64, lo: float, spacing_m: float, shape: tuple[int, int], reach_m: float
) -> BOOL:
    """Cells within about ``reach_m`` (a square of whole cells) of any of the points."""
    out = np.zeros(shape, dtype=bool)
    if len(points) == 0:
        return out
    rows, cols = shape
    c = np.floor((points[:, 0] - lo) / spacing_m).astype(np.int64)
    r = np.floor((points[:, 1] - lo) / spacing_m).astype(np.int64)
    ok = (r >= 0) & (r < rows) & (c >= 0) & (c < cols)
    out[r[ok], c[ok]] = True
    return grow(out, int(np.ceil(reach_m / spacing_m)))


def mapped_mask(
    areas: Sequence[PropArea], lo: float, spacing_m: float, shape: tuple[int, int]
) -> BOOL:
    """Cells whose centre is inside any of the areas (each area even-odd, all OR-ed)."""
    rows, cols = shape
    out = np.zeros(shape, dtype=bool)
    half = spacing_m / 2
    for area in areas:
        if not area.rings:
            continue
        ax0, ay0, ax1, ay1 = area.bbox()
        c0 = max(int(np.floor((ax0 - lo - half) / spacing_m)), 0)
        r0 = max(int(np.floor((ay0 - lo - half) / spacing_m)), 0)
        c1 = min(int(np.ceil((ax1 - lo - half) / spacing_m)) + 1, cols)
        r1 = min(int(np.ceil((ay1 - lo - half) / spacing_m)) + 1, rows)
        if c1 <= c0 or r1 <= r0:
            continue
        sub = fill_even_odd(
            area.rings,
            lo + half + c0 * spacing_m,
            lo + half + r0 * spacing_m,
            spacing_m,
            (r1 - r0, c1 - c0),
        )
        out[r0:r1, c0:c1] |= sub
    return out


def trace_regions(
    mask: BOOL,
) -> list[tuple[tuple[F64, ...], tuple[int, int], int]]:
    """4-connected regions of a mask as rings on the cell edges, in (row, col) corner
    coordinates: ``(rings, first cell, cell count)``, rings outer first then holes, the
    first cell the region's lowest row then lowest column. Ordered by first cell."""
    from rasterio import features
    from rasterio.transform import Affine

    if not mask.any():
        return []
    # Identity transform: shape coordinates are (col, row) corner positions.
    found = features.shapes(
        mask.astype(np.uint8), mask=mask, connectivity=4, transform=Affine.identity()
    )
    out: list[tuple[tuple[F64, ...], tuple[int, int], int]] = []
    for geom, _value in found:
        rings: list[F64] = []
        for ring in geom["coordinates"]:
            pts = np.asarray(ring, dtype=np.float64)[:-1]  # drop the closing point
            rings.append(np.column_stack((pts[:, 1], pts[:, 0])))  # (row, col)
        outer = rings[0]
        low = outer[:, 0].min()
        first_col = outer[outer[:, 0] == low][:, 1].min()
        sizes = [
            abs(
                0.5
                * float(
                    np.dot(r[:, 1], np.roll(r[:, 0], -1)) - np.dot(np.roll(r[:, 1], -1), r[:, 0])
                )
            )
            for r in rings
        ]
        cells = sizes[0] - sum(sizes[1:])
        out.append((tuple(rings), (int(low), int(first_col)), round(cells)))
    out.sort(key=lambda t: t[1])
    return out


LAND_USE_KEYS = ("landuse", "leisure", "amenity", "natural", "aeroway", "man_made")
"""Keys whose areas say what is on the ground: a cell inside one is "mapped"."""
NOT_COVER = frozenset(
    {
        ("leisure", "nature_reserve"),
        ("boundary", "protected_area"),
        ("boundary", "national_park"),
        ("natural", "tree_row"),
        ("natural", "coastline"),
        ("natural", "cliff"),
        ("natural", "ridge"),
        ("natural", "valley"),
        ("natural", "peak"),
        ("natural", "bay"),
        ("man_made", "embankment"),
        ("man_made", "dyke"),
        ("man_made", "pipeline"),
        ("man_made", "bridge"),
    }
)
"""Tags that are designations or lines, not ground cover: a nature reserve says who
protects the land, not what grows on it."""


def mapped_land_use(docs: Iterable[bytes], frame: LocalFrame) -> tuple[PropArea, ...]:
    """Every OSM area in the given Overpass answers that maps land use or cover (a key of
    ``LAND_USE_KEYS``, not a ``NOT_COVER`` tag): closed ways and multipolygon relations,
    in local metres, one per element id (the first answer that has it), sorted by id.
    The "mapped" mask of the layer is built from these (``core_layer``)."""
    nodes: dict[int, tuple[float, float]] = {}
    ways: dict[int, tuple[tuple[int, ...], dict[str, str]]] = {}
    rels: dict[int, tuple[list[tuple[int, str]], dict[str, str]]] = {}
    for data in docs:
        doc = json.loads(data.decode("utf-8"))
        for el in doc.get("elements") or ():
            if not isinstance(el, dict) or not isinstance(el.get("id"), int):
                continue
            raw_tags = el.get("tags")
            etags: dict[str, object] = raw_tags if isinstance(raw_tags, dict) else {}
            kind = el.get("type")
            if kind == "node" and isinstance(el.get("lat"), int | float):
                nodes.setdefault(el["id"], (float(el["lat"]), float(el["lon"])))
            elif kind == "way" and isinstance(el.get("nodes"), list):
                refs = tuple(r for r in el["nodes"] if isinstance(r, int))
                if el["id"] not in ways or (etags and not ways[el["id"]][1]):
                    ways[el["id"]] = (refs, {str(k): str(v) for k, v in etags.items()})
            elif kind == "relation" and isinstance(el.get("members"), list):
                members = [
                    (int(m["ref"]), str(m.get("role") or ""))
                    for m in el["members"]
                    if isinstance(m, dict)
                    and m.get("type") == "way"
                    and isinstance(m.get("ref"), int)
                ]
                rels.setdefault(el["id"], (members, {str(k): str(v) for k, v in etags.items()}))

    def cover_kind(tags: dict[str, str]) -> str | None:
        if any((k, v) in NOT_COVER for k, v in tags.items()):
            return None
        for key in LAND_USE_KEYS:
            if key in tags:
                return f"{key}={tags[key]}"
        return None

    def ring_xy(refs: Sequence[int]) -> NDArray[np.float64] | None:
        pts = [nodes[r] for r in refs if r in nodes]
        if len(pts) != len(refs) or len(pts) < 4:
            return None
        lat = np.array([p[0] for p in pts[:-1]])
        lon = np.array([p[1] for p in pts[:-1]])
        x, y = frame._forward.transform(lon, lat)
        return np.column_stack((np.asarray(x, dtype=np.float64), np.asarray(y, dtype=np.float64)))

    out: list[PropArea] = []
    for wid, (refs, tags) in ways.items():
        kind = cover_kind(tags)
        if kind is None or len(refs) < 4 or refs[0] != refs[-1]:
            continue
        ring = ring_xy(refs)
        if ring is not None:
            out.append(PropArea(f"osm:way/{wid}", kind, (ring,), tuple(sorted(tags.items()))))
    for rid, (members, tags) in rels.items():
        kind = cover_kind(tags)
        if kind is None or tags.get("type") not in ("multipolygon", "boundary"):
            continue
        pieces = [tuple(str(r) for r in ways[m][0]) for m, _ in members if m in ways]
        rings = []
        for ring_refs in join_rings(pieces):
            ring = ring_xy([int(r) for r in ring_refs])
            if ring is not None:
                rings.append(ring)
        if rings:
            out.append(
                PropArea(f"osm:relation/{rid}", kind, tuple(rings), tuple(sorted(tags.items())))
            )
    out.sort(key=lambda a: a.id)
    return tuple(out)
