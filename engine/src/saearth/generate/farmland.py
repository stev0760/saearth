"""Farmland: field ground, field boundaries, field-edge and orchard trees and farm tracks
by rule (docs/spikes/57-biomes-and-farmland.md), as a world-model layer. Nothing here
writes an SA file.

Where fields come from (``FarmLayout``):

1. **Mapped fields** first: OpenStreetMap ``landuse=farmland`` (crop), ``orchard``
   (orchard) and ``meadow`` (meadow) areas of the props fetch, kept whole.
2. **Land cover** (``saearth.generate.landcover``, docs/spikes/55) only on cells no OSM
   area maps (``LandCoverLayer.unmapped``): cropland cells become crop fields, grassland
   pieces pasture when big (``pasture_min`` m2) and mostly ``pasture_clear`` metres from
   built-up ground; grass among buildings (lawns, verges) is left alone. Cells within
   ``cut`` metres of a road, track, waterway or water area are taken out first, so
   roads and streams split the land into fields; woods (tree lines) are not cropland,
   so they split it too. Connected pieces under ``min``
   m2 are dropped; pieces over ``max`` m2 are cut into strips across their long axis
   (real fields are long and narrow). Outlines are traced on the 10 m cell edges and
   simplified (``simplify`` metres) so they are not staircases.

Each field takes one ground look of its use by a hash of its id (``Biome.fields``), so
neighbouring fields differ as a patchwork does.

Boundaries (``field_sides``): a field's outline is split into sides at its corners (a
turn of more than ``CORNER_DEG``); each side is a fence, a hedge, a tree line or open by
a hash of the field id and side number against the biome's ``bound`` shares. Fences and
hedges become kit fence runs (``saearth.generate.kit``: cut at every keep-out, ``clear``
metres from carriageways so a track or driveway entering leaves a gate, not across
water or buildings, a shared side built once); tree lines become points inside the
field that the kit checks and the forest stage builds into its tile models.

Determinism: inputs sorted by id, every choice ``_h`` (SHA-256) of ids and integers.
Field ids are the OSM id or ``worldcover:<class>/<row>_<col>`` (``/<k>`` for a strip),
so a hand edit can delete a field, a side or a tree line by id (rule 7).
"""

from __future__ import annotations

import hashlib
import math
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, replace

import numpy as np
from numpy.typing import NDArray

from saearth.generate._propfeatures import PropArea, PropFeatures, fill_even_odd, points_inside
from saearth.generate.biome import Biome
from saearth.generate.surfaces import NO_FIELD, line_cells
from saearth.model.roadgraph import RoadGraph

__all__ = [
    "CORNER_DEG",
    "FarmLayout",
    "Field",
    "FieldEdges",
    "FieldSide",
    "cover_fields",
    "farm_tracks",
    "farmstead_boxes",
    "field_sides",
    "layout_fields",
    "mapped_fields",
    "orchard_points",
    "simplify_ring",
    "tree_line_points",
]

F64 = NDArray[np.float64]
B = NDArray[np.bool_]
CORNER_DEG = 30.0
"""An outline turning more than this starts a new side."""
MIN_SIDE_M = 20.0
"""Sides shorter than this are left open (a notch, not a field edge)."""
NEAR_SHARE_MAX = 0.25
"""A land-cover grass piece with more of its cells than this within ``pasture_clear`` of
built-up ground is lawn and verge, not pasture."""
PROBE_EXTRA_M = 6.0
"""Farm tracks: the probes beside a way stand this far past the road-cut strip."""
MAPPED_USE: Mapping[str, str] = {"farmland": "crop", "orchard": "orchard", "meadow": "meadow"}
"""OSM ``landuse`` value -> field use."""


def _h(*parts: object) -> float:
    digest = hashlib.sha256("|".join(str(p) for p in parts).encode("utf-8")).digest()
    return int.from_bytes(digest[:8], "big") / 2**64


def _ring_area(ring: F64) -> float:
    x, y = ring[:, 0], ring[:, 1]
    return 0.5 * float(np.dot(x, np.roll(y, -1)) - np.dot(np.roll(x, -1), y))


@dataclass(frozen=True, eq=False)
class Field:
    id: str
    use: str
    """``crop``, ``pasture``, ``meadow`` or ``orchard``."""
    rings: tuple[F64, ...]
    """Closed rings (first point not repeated), outer and holes together (even-odd)."""
    choice: int
    """Index into the biome's looks of this use."""
    code: int
    """``Surface`` code of the field's ground (a ``FIELD_SLOTS`` member)."""
    source: str
    """``osm`` or ``land cover``."""

    @property
    def area_m2(self) -> float:
        return abs(sum(_ring_area(r) for r in self.rings if len(r) >= 3))

    def bbox(self) -> tuple[float, float, float, float]:
        allp = np.concatenate(self.rings)
        return (
            float(allp[:, 0].min()),
            float(allp[:, 1].min()),
            float(allp[:, 0].max()),
            float(allp[:, 1].max()),
        )


def _choose(biome: Biome, use: str, key: str) -> int:
    choices = biome.fields[use]
    weights = np.array([c.weight for c in choices], dtype=np.float64)
    bounds = np.cumsum(weights) / weights.sum()
    found = int(np.searchsorted(bounds, _h("field-look", key), side="right"))
    return min(found, len(choices) - 1)


def _field(biome: Biome, fid: str, use: str, rings: tuple[F64, ...], source: str) -> Field:
    choice = _choose(biome, use, fid)
    return Field(fid, use, rings, choice, biome.slot_code(use, choice), source)


# --------------------------------------------------------------------------------------
# Outlines
# --------------------------------------------------------------------------------------


def _dp(points: F64, tol: float) -> list[int]:
    """Douglas-Peucker on an open polyline: indices kept (first and last always)."""
    keep = [0, len(points) - 1]
    stack = [(0, len(points) - 1)]
    while stack:
        a, b = stack.pop()
        if b <= a + 1:
            continue
        p, q = points[a], points[b]
        seg = q - p
        n = float(np.hypot(*seg))
        mid = points[a + 1 : b]
        if n < 1e-9:
            d = np.hypot(mid[:, 0] - p[0], mid[:, 1] - p[1])
        else:
            d = np.abs(seg[0] * (mid[:, 1] - p[1]) - seg[1] * (mid[:, 0] - p[0])) / n
        k = int(np.argmax(d))
        if float(d[k]) > tol:
            i = a + 1 + k
            keep.append(i)
            stack += [(a, i), (i, b)]
    return sorted(set(keep))


def simplify_ring(ring: F64, tol: float) -> F64:
    """A closed ring simplified to ``tol`` metres (Douglas-Peucker, split at the vertex
    farthest from the first). Rings that would fall under three points come back as
    they were."""
    pts = np.asarray(ring, dtype=np.float64)
    if len(pts) < 4 or tol <= 0:
        return pts
    far = int(np.argmax(np.hypot(pts[:, 0] - pts[0, 0], pts[:, 1] - pts[0, 1])))
    if far == 0:
        return pts
    a = pts[: far + 1]
    b = np.vstack([pts[far:], pts[:1]])
    ka = _dp(a, tol)
    kb = _dp(b, tol)
    out = np.vstack([a[ka[:-1]], b[kb[:-1]]])
    return out if len(out) >= 3 else pts


# --------------------------------------------------------------------------------------
# Fields
# --------------------------------------------------------------------------------------


def mapped_fields(features: PropFeatures, biome: Biome) -> list[Field]:
    """Mapped farmland, orchards and meadows that the biome has a field table for."""
    out = []
    for area in sorted(features.areas, key=lambda a: a.id):
        use = MAPPED_USE.get(area.tag("landuse") or "")
        if use is None or use not in biome.fields:
            continue
        rings = tuple(np.asarray(r, dtype=np.float64) for r in area.rings if len(r) >= 3)
        if rings:
            out.append(_field(biome, area.id, use, rings, "osm"))
    return out


def _cells_to_rings(rings_rc: Sequence[F64], origin: tuple[float, float], m: float) -> list[F64]:
    x0, y0 = origin
    return [np.column_stack((x0 + r[:, 1] * m, y0 + r[:, 0] * m)) for r in rings_rc]


def _strips(mask: B, pieces: int, key: str) -> list[B]:
    """A connected mask cut into ``pieces`` strips of about equal cell counts across its
    long (principal) axis."""
    rr, cc = np.nonzero(mask)
    pts = np.column_stack([cc, rr]).astype(np.float64)
    centre = pts.mean(axis=0)
    cov = np.cov((pts - centre).T) if len(pts) > 1 else np.eye(2)
    vals, vecs = np.linalg.eigh(cov)
    axis = vecs[:, int(np.argmax(vals))]
    if axis[0] < 0 or (axis[0] == 0 and axis[1] < 0):
        axis = -axis  # a fixed sign, so the same mask cuts the same way
    t = (pts - centre) @ axis
    order = np.argsort(t, kind="stable")
    band = np.empty(len(t), dtype=np.int64)
    band[order] = np.minimum((np.arange(len(t)) * pieces) // len(t), pieces - 1)
    out = []
    for k in range(pieces):
        sub = np.zeros_like(mask)
        sel = band == k
        sub[rr[sel], cc[sel]] = True
        out.append(sub)
    return out


def cover_fields(
    classes: NDArray[np.uint8],
    usable: B,
    origin: tuple[float, float],
    spacing: float,
    biome: Biome,
    *,
    crop_class: int,
    grass_class: int,
    building_near: B | None = None,
) -> tuple[list[Field], dict[str, int]]:
    """Fields from a land-cover grid (row 0 south): ``usable`` cells (unmapped, not cut by
    a road or stream) of ``crop_class`` become crop fields, of ``grass_class`` pasture
    when the piece is at least ``pasture_min`` m2 and at most ``NEAR_SHARE_MAX`` of it is
    in ``building_near`` (cells within ``pasture_clear`` of a building); other grass is
    left as it is. Returns (fields, counts)."""
    from saearth.generate.landcover import trace_regions

    rules = biome.rules
    cell_m2 = spacing * spacing
    counts: dict[str, int] = {"small": 0, "split": 0}
    out: list[Field] = []
    for cls, name in ((crop_class, "cropland"), (grass_class, "grassland")):
        mask = (classes == cls) & usable
        for rings_rc, (r0, c0), cells in trace_regions(mask):
            area = cells * cell_m2
            if area < rules.min_m2:
                counts["small"] += 1
                continue
            base = f"worldcover:{name}/{r0}_{c0}"
            # The piece's own cells (ring corners are (row, col); cell centres at +0.5).
            piece = (
                fill_even_odd(
                    [np.column_stack((r[:, 1], r[:, 0])) for r in rings_rc],
                    0.5,
                    0.5,
                    1.0,
                    mask.shape,
                )
                & mask
            )
            if name == "cropland":
                use = "crop"
            else:
                # Grass among buildings is lawns and verges, not farmland: only a big
                # piece mostly away from built-up cells is pasture; the rest keeps the
                # default open ground.
                near_share = (
                    float((piece & building_near).sum()) / max(int(piece.sum()), 1)
                    if building_near is not None
                    else 0.0
                )
                if area < rules.pasture_min_m2 or near_share > NEAR_SHARE_MAX:
                    counts["grass near buildings or small"] = (
                        counts.get("grass near buildings or small", 0) + 1
                    )
                    continue
                use = "pasture"
            if use not in biome.fields:
                continue
            pieces = max(1, math.ceil(area / rules.max_m2)) if use == "crop" else 1
            if pieces == 1:
                rings = tuple(
                    simplify_ring(r, rules.simplify_m)
                    for r in _cells_to_rings(rings_rc, origin, spacing)
                )
                out.append(_field(biome, base, use, rings, "land cover"))
                continue
            counts["split"] += 1
            for k, sub in enumerate(_strips(piece, pieces, base)):
                for j, (sub_rc, _first, sub_cells) in enumerate(trace_regions(sub)):
                    if sub_cells * cell_m2 < rules.min_m2:
                        counts["small"] += 1
                        continue
                    rings = tuple(
                        simplify_ring(r, rules.simplify_m)
                        for r in _cells_to_rings(sub_rc, origin, spacing)
                    )
                    out.append(_field(biome, f"{base}/{k}_{j}", use, rings, "land cover"))
    out.sort(key=lambda f: f.id)
    return out, counts


@dataclass(frozen=True, eq=False)
class FarmLayout:
    biome: Biome
    fields: tuple[Field, ...]
    """Sorted by id."""
    notes: tuple[str, ...] = ()

    def counts(self) -> dict[str, int]:
        out: dict[str, int] = {}
        for f in self.fields:
            key = f"{f.use} ({f.source})"
            out[key] = out.get(key, 0) + 1
        return dict(sorted(out.items()))

    def area_km2(self) -> dict[str, float]:
        out: dict[str, float] = {}
        for f in self.fields:
            key = f"{f.use} ({f.source})"
            out[key] = out.get(key, 0.0) + f.area_m2 / 1e6
        return {k: round(v, 3) for k, v in sorted(out.items())}

    def field_cells(
        self, origin: tuple[float, float], spacing: float, shape: tuple[int, int]
    ) -> NDArray[np.uint8]:
        """Per terrain cell (``shape`` cells, centres at ``origin + (i + 0.5) * spacing``)
        the ``Surface`` code of the field whose outline holds the centre, ``NO_FIELD``
        elsewhere. A later field (by id) wins where two overlap."""
        out = np.full(shape, NO_FIELD, dtype=np.uint8)
        rows, cols = shape
        for f in self.fields:
            fx0, fy0, fx1, fy1 = f.bbox()
            c0 = max(math.floor((fx0 - origin[0]) / spacing - 0.5), 0)
            r0 = max(math.floor((fy0 - origin[1]) / spacing - 0.5), 0)
            c1 = min(math.ceil((fx1 - origin[0]) / spacing - 0.5) + 1, cols)
            r1 = min(math.ceil((fy1 - origin[1]) / spacing - 0.5) + 1, rows)
            if c1 <= c0 or r1 <= r0:
                continue
            sub = fill_even_odd(
                f.rings,
                origin[0] + (c0 + 0.5) * spacing,
                origin[1] + (r0 + 0.5) * spacing,
                spacing,
                (r1 - r0, c1 - c0),
            )
            out[r0:r1, c0:c1][sub] = f.code
        return out

    def land_use(self) -> list[tuple[str, str, tuple[F64, ...]]]:
        """(id, kind, rings) of every field as ``farmland`` land use, for typing the
        buildings that stand in them."""
        return [(f.id, "farmland", f.rings) for f in self.fields]


def layout_fields(
    biome: Biome,
    features: PropFeatures | None,
    cover: object | None = None,
    *,
    graph: RoadGraph | None = None,
    water_lines: Iterable[tuple[F64, float]] = (),
    water_rings: Sequence[F64] = (),
    building_points: F64 | None = None,
) -> FarmLayout:
    """The map's fields (module docstring): mapped first, then the land-cover layer
    (``cover``: a ``landcover.LandCoverLayer`` or None) on unmapped cells. ``graph``,
    ``water_lines`` (centre line, half width) and ``water_rings`` cut land-cover fields;
    ``building_points`` (n, 2) building centres decide pasture against meadow (the
    layer's built-up cells when None)."""
    if not biome.farmland:
        return FarmLayout(biome, (), (f"biome {biome.name}: no field table, no farmland",))
    notes: list[str] = []
    fields = mapped_fields(features, biome) if features is not None else []
    notes.append(f"{len(fields)} mapped fields")
    if cover is not None and biome.rules.land_cover:
        lc = cover_adapter(cover)
        if lc is None:
            notes.append("land cover: not readable (no fields from it)")
        else:
            classes, unmapped, origin, spacing, crop, grass, built = lc
            shape = classes.shape
            cut = np.zeros(shape, dtype=bool)
            lines: list[tuple[F64, float]] = []
            if graph is not None:
                lines += [
                    (np.asarray(e.points, dtype=np.float64), e.width_m / 2 + biome.rules.cut_m)
                    for e in graph.edges
                    if len(e.points) >= 2 and not e.tunnel
                ]
            lines += [(p, w + biome.rules.cut_m) for p, w in water_lines]
            if lines:
                cut |= line_cells(lines, origin, spacing, shape)
            if water_rings:
                cut |= fill_even_odd(
                    list(water_rings),
                    origin[0] + spacing / 2,
                    origin[1] + spacing / 2,
                    spacing,
                    shape,
                )
            from saearth.generate.landcover import near_points

            # Buildings: the given centres, else the layer's own built-up cells.
            if building_points is not None and len(building_points):
                anchor = np.asarray(building_points, dtype=np.float64)
            else:
                br, bc = np.nonzero(classes == built)
                anchor = np.column_stack(
                    (origin[0] + (bc + 0.5) * spacing, origin[1] + (br + 0.5) * spacing)
                )
            near = near_points(anchor, origin[0], spacing, shape, biome.rules.pasture_clear_m)
            got, counts = cover_fields(
                classes,
                unmapped & ~cut,
                origin,
                spacing,
                biome,
                crop_class=crop,
                grass_class=grass,
                building_near=near,
            )
            notes.append(
                f"{len(got)} fields from land cover ({counts['split']} large pieces cut "
                f"into strips, {counts['small']} pieces under {biome.rules.min_m2:g} m2 "
                f"dropped; {int(cut.sum())} cells cut by roads and water)"
            )
            fields += got
    fields.sort(key=lambda f: f.id)
    return FarmLayout(biome, tuple(fields), tuple(notes))


def cover_adapter(
    cover: object,
) -> tuple[NDArray[np.uint8], B, tuple[float, float], float, int, int, int] | None:
    """The one place that reads the land-cover layer (docs/spikes/55 interface):
    (classes, unmapped mask, origin, cell metres, cropland, grassland and built-up
    codes), or None when ``cover`` does not look like a ``landcover.LandCoverLayer``."""
    try:
        from saearth.generate.landcover import Cover
    except ImportError:  # the land-cover lane's module is not there
        return None
    try:
        classes: NDArray[np.uint8] = np.asarray(cover.classes, dtype=np.uint8)  # type: ignore[attr-defined]
        mapped: B = np.asarray(cover.mapped).astype(np.bool_)  # type: ignore[attr-defined]
        origin = (float(cover.origin[0]), float(cover.origin[1]))  # type: ignore[attr-defined]
        spacing = float(cover.spacing_m)  # type: ignore[attr-defined]
    except AttributeError:
        return None
    return (
        classes,
        ~mapped,
        origin,
        spacing,
        int(Cover.CROPLAND),
        int(Cover.GRASSLAND),
        int(Cover.BUILT),
    )


# --------------------------------------------------------------------------------------
# Boundaries and trees
# --------------------------------------------------------------------------------------


@dataclass(frozen=True, eq=False)
class FieldSide:
    id: str
    """``<field id>/s<ring>_<side>``."""
    field: str
    use: str
    kind: str
    """``fence``, ``hedge`` or ``trees``."""
    points: F64
    inward: F64
    """(n - 1, 2) unit normals of the segments, pointing into the field."""


def _sides(ring: F64) -> list[tuple[int, int]]:
    """(start, end) vertex indices of the ring's sides: runs between corners. A ring
    with no corner is one side from vertex 0 round to vertex 0."""
    n = len(ring)
    d = np.roll(ring, -1, axis=0) - ring
    ang = np.degrees(np.arctan2(d[:, 1], d[:, 0]))
    turn = np.abs((ang - np.roll(ang, 1) + 180.0) % 360.0 - 180.0)
    corners = [i for i in range(n) if turn[i] > CORNER_DEG]
    if not corners:
        return [(0, n)]
    out = []
    for k, a in enumerate(corners):
        b = corners[(k + 1) % len(corners)]
        out.append((a, b if b > a else b + n))
    return out


def field_sides(layout: FarmLayout, deleted: frozenset[str] = frozenset()) -> list[FieldSide]:
    """Every side of every field that the biome's ``bound`` shares give a fence, a hedge
    or a tree line (module docstring). Sides shorter than ``MIN_SIDE_M`` stay open."""
    biome = layout.biome
    out: list[FieldSide] = []
    for f in layout.fields:
        bound = biome.bounds.get(f.use)
        if bound is None or f.id in deleted:
            continue
        for k, ring in enumerate(f.rings):
            ring = np.asarray(ring, dtype=np.float64)
            if len(ring) < 3:
                continue
            n = len(ring)
            for j, (a, b) in enumerate(_sides(ring)):
                pts = ring[np.arange(a, b + 1) % n]
                seg = np.diff(pts, axis=0)
                length = float(np.hypot(seg[:, 0], seg[:, 1]).sum())
                if length < MIN_SIDE_M:
                    continue
                roll = _h("side", f.id, k, j)
                if roll < bound.fence:
                    kind = "fence"
                elif roll < bound.fence + bound.hedge:
                    kind = "hedge"
                elif roll < bound.fence + bound.hedge + bound.trees:
                    kind = "trees"
                else:
                    continue
                sid = f"{f.id}/s{k}_{j}"
                if sid in deleted:
                    continue
                lens = np.hypot(seg[:, 0], seg[:, 1])
                ok = lens > 1e-9
                left = np.zeros_like(seg)
                left[ok] = np.column_stack((-seg[ok, 1], seg[ok, 0])) / lens[ok, None]
                # Which way is inside: probe the longest segment's middle a metre left.
                i = int(np.argmax(lens))
                mid = (pts[i] + pts[i + 1]) / 2 + left[i] * 1.0
                inside = bool(points_inside(f.rings, np.array([mid[0]]), np.array([mid[1]]))[0])
                out.append(FieldSide(sid, f.id, f.use, kind, pts, left if inside else -left))
    return out


def tree_line_points(side: FieldSide, biome: Biome) -> list[tuple[str, float, float]]:
    """(id, x, y) of a tree line along a side: every ``spacing`` metres, jittered along
    and across, ``offset`` metres inside the field."""
    rule = biome.trees.get("hedgerow")
    if rule is None:
        return []
    out = []
    pts = side.points
    s0 = 0.0
    for i in range(len(pts) - 1):
        a, b = pts[i], pts[i + 1]
        seg = b - a
        length = float(np.hypot(*seg))
        if length < 1e-6:
            continue
        t = seg / length
        k0 = math.ceil(s0 / rule.spacing_m - 0.5)
        k = k0
        while True:
            s = (k + 0.5) * rule.spacing_m
            if s > s0 + length:
                break
            jit = rule.jitter * (_h("tl-a", side.id, k) - 0.5) * rule.spacing_m
            across = rule.offset_m + rule.jitter * (_h("tl-c", side.id, k) - 0.5) * 1.5
            q = a + t * min(max(s + jit - s0, 0.0), length) + side.inward[i] * across
            out.append((f"{side.id}/t{k}", float(q[0]), float(q[1])))
            k += 1
        s0 += length
    return out


def orchard_points(field: Field, biome: Biome) -> list[tuple[str, float, float]]:
    """(id, x, y) of orchard trees: rows ``row`` metres apart along the field's long
    axis, a tree every ``spacing`` metres, at least ``inset`` metres inside."""
    rule = biome.trees.get("orchard")
    if rule is None:
        return []
    outer = max(field.rings, key=lambda r: abs(_ring_area(r)))
    centre = outer.mean(axis=0)
    cov = np.cov((outer - centre).T)
    vals, vecs = np.linalg.eigh(cov)
    u = vecs[:, int(np.argmax(vals))]
    if u[0] < 0 or (u[0] == 0 and u[1] < 0):
        u = -u
    v = np.array([-u[1], u[0]])
    allp = np.concatenate(field.rings)
    pu = (allp - centre) @ u
    pv = (allp - centre) @ v
    iu = np.arange(math.floor(pu.min() / rule.spacing_m), math.ceil(pu.max() / rule.spacing_m) + 1)
    iv = np.arange(math.floor(pv.min() / rule.row_m), math.ceil(pv.max() / rule.row_m) + 1)
    mu, mv = np.meshgrid(iu, iv, indexing="ij")
    gu, gv = mu.ravel(), mv.ravel()
    q = centre + np.outer(gu * rule.spacing_m, u) + np.outer(gv * rule.row_m, v)
    inside = points_inside(field.rings, q[:, 0], q[:, 1])
    # Inset: every ring edge at least ``inset`` metres away.
    d = np.full(len(q), np.inf)
    for ring in field.rings:
        a = ring
        b = np.roll(ring, -1, axis=0)
        for p0, p1 in zip(a, b, strict=True):
            seg = p1 - p0
            ll = float(seg @ seg)
            if ll < 1e-12:
                continue
            tt = np.clip(((q - p0) @ seg) / ll, 0.0, 1.0)
            proj = p0 + np.outer(tt, seg)
            d = np.minimum(d, np.hypot(q[:, 0] - proj[:, 0], q[:, 1] - proj[:, 1]))
    keep = inside & (d >= rule.inset_m)
    return [
        (f"{field.id}/o{int(a)}_{int(b)}", float(p[0]), float(p[1]))
        for a, b, p in zip(gu[keep], gv[keep], q[keep], strict=True)
    ]


@dataclass(frozen=True, eq=False)
class FieldEdges:
    """What the kit builds along fields (``saearth.generate.kit.decide_kit``, rule
    ``fields``): fence and hedge sides, tree points (hedgerows and orchards) and the
    numbers that cut them."""

    sides: tuple[FieldSide, ...]
    trees: tuple[tuple[str, str, float, float], ...]
    """(id, kind ``hedgerow`` or ``orchard``, x, y)."""
    clear_m: float
    """Fences, hedges and trees keep this far from a carriageway edge."""
    wooded: Callable[[F64, F64], B] | None = None
    """Already planted (woods, tree rows, within ``wood_clear``): fences, hedges and
    tree lines are left out there."""
    bounds: Mapping[str, tuple[str, float]] = None  # type: ignore[assignment]
    """Use -> (fence look role, fence height)."""


def field_edges(
    layout: FarmLayout,
    wooded: Callable[[F64, F64], B] | None = None,
    deleted: frozenset[str] = frozenset(),
) -> FieldEdges:
    """The fence and hedge sides and the tree points of a layout."""
    biome = layout.biome
    sides = field_sides(layout, deleted)
    trees: list[tuple[str, str, float, float]] = []
    for s in sides:
        if s.kind == "trees":
            trees += [(i, "hedgerow", x, y) for i, x, y in tree_line_points(s, biome)]
    for f in layout.fields:
        if f.use == "orchard" and f.id not in deleted:
            trees += [(i, "orchard", x, y) for i, x, y in orchard_points(f, biome)]
    trees = [t for t in trees if t[0] not in deleted]
    return FieldEdges(
        tuple(s for s in sides if s.kind in ("fence", "hedge")),
        tuple(sorted(trees)),
        biome.rules.clear_m,
        wooded,
        {use: (b.fence_look, b.height_m) for use, b in sorted(biome.bounds.items())},
    )


# --------------------------------------------------------------------------------------
# Tracks and farm buildings
# --------------------------------------------------------------------------------------


def farm_tracks(graph: RoadGraph, layout: FarmLayout) -> tuple[RoadGraph, int]:
    """A copy of the graph where service ways with no surface tag that have fields on
    both sides for at least ``track_share`` of their length are unpaved (drawn as dirt
    tracks). Only the road meshes take the copy; paths and the rest keep the graph.
    Returns (graph, ways changed)."""
    share = layout.biome.rules.track_share
    if not layout.fields or share > 1.0:
        return graph, 0
    rings = [f.rings for f in layout.fields]
    boxes = [f.bbox() for f in layout.fields]
    changed = 0
    edges = []
    for e in graph.edges:
        if e.highway != "service" or e.surface or len(e.points) < 2 or e.tunnel or e.bridge:
            edges.append(e)
            continue
        pts = np.asarray(e.points, dtype=np.float64)
        seg = np.diff(pts, axis=0)
        lens = np.hypot(seg[:, 0], seg[:, 1])
        mids = (pts[:-1] + pts[1:]) / 2
        # Fields on both sides: probes beside the way, past the strip that land-cover
        # fields keep clear of roads.
        reach = e.width_m / 2 + layout.biome.rules.cut_m + PROBE_EXTRA_M
        side = np.zeros_like(seg)
        ok = lens > 1e-9
        side[ok] = np.column_stack((-seg[ok, 1], seg[ok, 0])) / lens[ok, None] * reach
        inside = np.ones(len(mids), dtype=bool)
        for sign in (1.0, -1.0):
            probe = mids + sign * side
            hit = np.zeros(len(mids), dtype=bool)
            px0, py0 = probe.min(axis=0)
            px1, py1 = probe.max(axis=0)
            for rs, (x0, y0, x1, y1) in zip(rings, boxes, strict=True):
                if px1 < x0 or px0 > x1 or py1 < y0 or py0 > y1:
                    continue
                hit |= points_inside(rs, probe[:, 0], probe[:, 1])
            inside &= hit
        if lens.sum() > 0 and float(lens[inside].sum() / lens.sum()) >= share:
            edges.append(replace(e, surface="unpaved"))
            changed += 1
        else:
            edges.append(e)
    if not changed:
        return graph, 0
    return replace(graph, edges=tuple(edges)), changed


def farmstead_boxes(
    buildings: Sequence[object],
    layout: FarmLayout,
    land_rings: Sequence[Sequence[F64]],
    *,
    half_m: float = 2.0,
) -> list[tuple[str, str, tuple[F64, ...]]]:
    """(id, ``farmland``, rings) small boxes round the centres of buildings that stand
    within ``near`` metres of a field but inside no field and no other land-use area
    (``land_rings``: one ring set per area), so the preset's ``landuse farmland`` row
    types them (a barn by its size). A building in a field is typed by the field's own
    land use; a building with a mapped class keeps it."""
    if not layout.fields or not buildings:
        return []
    near = layout.biome.rules.near_m
    blist = sorted(buildings, key=lambda b: b.id)  # type: ignore[attr-defined]
    cents = np.array([[float(v) for v in b.centroid] for b in blist])  # type: ignore[attr-defined]
    x, y = cents[:, 0], cents[:, 1]
    taken = np.zeros(len(blist), dtype=bool)
    for rings in land_rings:
        taken |= points_inside(list(rings), x, y)
    close = np.zeros(len(blist), dtype=bool)
    for f in layout.fields:
        x0, y0, x1, y1 = f.bbox()
        cand = np.flatnonzero(
            ~taken & (x >= x0 - near) & (x <= x1 + near) & (y >= y0 - near) & (y <= y1 + near)
        )
        if not len(cand):
            continue
        cx, cy = x[cand], y[cand]
        inside = points_inside(f.rings, cx, cy)
        taken[cand[inside]] = True
        d = np.full(len(cand), np.inf)
        for ring in f.rings:
            for p0, p1 in zip(ring, np.roll(ring, -1, axis=0), strict=True):
                seg = p1 - p0
                ll = float(seg @ seg)
                if ll < 1e-12:
                    continue
                t = np.clip(((cx - p0[0]) * seg[0] + (cy - p0[1]) * seg[1]) / ll, 0.0, 1.0)
                d = np.minimum(d, np.hypot(p0[0] + t * seg[0] - cx, p0[1] + t * seg[1] - cy))
        close[cand[~inside & (d <= near)]] = True
    boxes: list[tuple[str, str, tuple[F64, ...]]] = []
    for i in np.flatnonzero(close & ~taken):
        bx, by = float(x[i]), float(y[i])
        box: F64 = np.array(
            [
                [bx - half_m, by - half_m],
                [bx + half_m, by - half_m],
                [bx + half_m, by + half_m],
                [bx - half_m, by + half_m],
            ],
            dtype=np.float64,
        )
        boxes.append((f"farmstead:{blist[i].id}", "farmland", (box,)))  # type: ignore[attr-defined]
    return boxes


def as_prop_areas(boxes: Iterable[tuple[str, str, tuple[F64, ...]]]) -> list[PropArea]:
    return [PropArea(i, k, rings, ()) for i, k, rings in boxes]
