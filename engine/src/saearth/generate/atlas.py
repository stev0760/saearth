"""Texture atlases for generated buildings (docs/spikes/28-town-draw-calls.md).

Every material of a model is one draw call. A textured town tile drew its buildings with
one material per look (about 50 in a downtown tile: each composed ground-floor bay, each
upper sheet, each roof and wall texture), and the town's frame time was set by those
draw calls, not by triangles (docs/spikes/27-performance-and-distance.md). This module
puts the looks into a few large textures (*pages*) at build time, so a tile draws its
buildings with one material per page it touches.

The looks tile: a wall of ``n`` bays runs U from 0 to ``n``, storeys run V a whole
repeat each, roofs and plain walls carry metric UVs (any real number). A page cannot
repeat a part of itself, so:

- ``clip_to_cells``: every atlased triangle is cut at the lines where its look repeats
  (U and V at multiples of the cell's repeat count), so each piece lies inside one
  repeat cell; positions, UVs and colours are interpolated linearly along the cuts
  (exact on planar faces: the picture does not change). Storey bands and per-vertex
  colours stay as they were (night colours and lit windows can use them later).
- a *cell* holds ``k_u x k_v`` repeats of a look (``repeats``: small textures are
  repeated in the cell so that a cell covers at least ``CELL_MIN_PX`` pixels, which
  keeps roofs and plain walls from being cut every metre or two);
- each cell has a *gutter* of ``GUTTER_PX`` pixels filled with the look's own wrapped
  pixels, and cell corners sit on multiples of ``ALIGN_PX``: mip levels made by the
  usual 2 x 2 box filter never mix two cells while the gutter is at least one texel
  (levels 0 to 4 with these numbers), so bay edges show no seam at a distance.

Packing (``plan_atlas``) is deterministic: looks ordered by how many models use them
(most first, then by name) are dealt to pages up to a fill budget, then each page is
shelf-packed by cell height (tallest first, then by name). A tile of plain houses
therefore touches one page, a downtown tile usually two.

Pure computing: no file is written here (``saearth.writers.txd`` writes the pages).
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, replace

import numpy as np
from numpy.typing import NDArray

from saearth.writers.mesh import Material, MeshArrays

F64 = NDArray[np.float64]
I64 = NDArray[np.int64]
U8 = NDArray[np.uint8]

__all__ = [
    "ALIGN_PX",
    "CELL_MIN_PX",
    "GUTTER_PX",
    "PAGE_PX",
    "AtlasPlan",
    "Cell",
    "apply_atlas",
    "clip_to_cells",
    "compose_page",
    "plan_atlas",
    "repeats",
]

PAGE_PX = 2048
"""Side of a page: the writer's (and a safe Direct3D 9) limit."""
GUTTER_PX = 16
"""Wrapped border round each cell."""
ALIGN_PX = 32
"""Cell corners and sizes are multiples of this, so box-filtered mip levels keep cells
apart down to level 5 (a 32-pixel step at level 0 is one texel there)."""
CELL_MIN_PX = 256
"""A look smaller than this is repeated inside its cell up to this size (per axis)."""
FILL = 0.86
"""Share of a page's area dealt to it before packing (shelves waste some)."""
EPS = 1.0e-7


@dataclass(frozen=True)
class Cell:
    """Where one look sits: page index, the cell's top-left corner (outer, with the
    gutter), the look's size in pixels and its repeat counts in the cell."""

    page: int
    x: int
    y: int
    width: int
    height: int
    k_u: int
    k_v: int

    @property
    def content(self) -> tuple[int, int]:
        """Pixels of the cell's content (``k`` repeats each way), without the gutter."""
        return self.k_u * self.width, self.k_v * self.height

    @property
    def outer(self) -> tuple[int, int]:
        cw, ch = self.content
        return _align(cw + 2 * GUTTER_PX), _align(ch + 2 * GUTTER_PX)


@dataclass(frozen=True)
class AtlasPlan:
    """Pages and the cell of every atlased look (by texture name)."""

    cells: Mapping[str, Cell]
    pages: tuple[str, ...]
    """Texture names of the pages."""
    page_sizes: tuple[tuple[int, int], ...]
    """(width, height) of each page: powers of two, at most ``PAGE_PX``."""

    def __contains__(self, name: object) -> bool:
        return name in self.cells


def _align(n: int) -> int:
    return -(-n // ALIGN_PX) * ALIGN_PX


def _pow2(n: int) -> int:
    return 1 << max(int(n) - 1, 0).bit_length()


def repeats(size: int, min_px: int = CELL_MIN_PX) -> int:
    """Repeats of a look ``size`` pixels long in its cell: a power of two, so the cell's
    content is at least ``min_px`` (or the look itself when it is larger)."""
    if size <= 0:
        raise ValueError(f"texture size {size} must be positive")
    k = 1
    while k * size < min_px:
        k *= 2
    return k


def _shelf_pack(
    items: Sequence[tuple[str, int, int]], page_w: int, page_h: int
) -> tuple[dict[str, tuple[int, int]], list[tuple[str, int, int]]]:
    """Shelf packing: items (name, w, h) in the given order, left to right on shelves as
    tall as their first item. Returns placed (x, y) by name and the items that did not
    fit (in order)."""
    placed: dict[str, tuple[int, int]] = {}
    left: list[tuple[str, int, int]] = []
    shelf_y = 0
    shelf_h = 0
    x = 0
    for name, w, h in items:
        if w > page_w or h > page_h:
            raise ValueError(f"texture {name!r} cell {w} x {h} exceeds the page")
        if x + w > page_w or shelf_h == 0:
            if shelf_h:
                shelf_y += shelf_h
            x = 0
            shelf_h = h
        if h > shelf_h or shelf_y + h > page_h:
            left.append((name, w, h))
            continue
        placed[name] = (x, shelf_y)
        x += w
    return placed, left


def plan_atlas(
    sizes: Mapping[str, tuple[int, int]],
    uses: Mapping[str, int] | None = None,
    *,
    prefix: str = "sae_a",
    page_px: int = PAGE_PX,
    min_px: int = CELL_MIN_PX,
) -> AtlasPlan:
    """Cells for the looks ``sizes`` (texture name -> (width, height) in pixels, powers
    of two). ``uses`` (how many models use each look) orders the looks onto pages, most
    used first; ties and missing counts go by name. Pages are named ``prefix`` plus
    their index and shrink to the smallest power of two that holds their cells."""
    uses = uses or {}
    order = sorted(sizes, key=lambda n: (-int(uses.get(n, 0)), n))
    dims: dict[str, tuple[int, int, int, int]] = {}
    for name in order:
        w, h = sizes[name]
        if w <= 0 or h <= 0 or w & (w - 1) or h & (h - 1):
            raise ValueError(f"texture {name!r}: {w} x {h} is not a power of two")
        k_u, k_v = repeats(w, min_px), repeats(h, min_px)
        dims[name] = (w, h, k_u, k_v)

    def outer(name: str) -> tuple[int, int]:
        w, h, k_u, k_v = dims[name]
        return _align(k_u * w + 2 * GUTTER_PX), _align(k_v * h + 2 * GUTTER_PX)

    cells: dict[str, Cell] = {}
    pages: list[str] = []
    page_sizes: list[tuple[int, int]] = []
    pending = list(order)
    budget = FILL * page_px * page_px
    while pending:
        page = len(pages)
        take: list[str] = []
        area = 0
        for name in pending:
            ow, oh = outer(name)
            if take and area + ow * oh > budget:
                continue
            take.append(name)
            area += ow * oh
        items = sorted(((n, *outer(n)) for n in take), key=lambda it: (-it[2], -it[1], it[0]))
        placed, left = _shelf_pack(items, page_px, page_px)
        if not placed:
            raise ValueError("an atlas page holds no cell")
        del left  # not placed: they stay pending for the next page
        pending = [n for n in pending if n not in placed]
        used_w = max(x + outer(n)[0] for n, (x, _) in placed.items())
        used_h = max(y + outer(n)[1] for n, (_, y) in placed.items())
        pages.append(f"{prefix}{page}")
        page_sizes.append((min(_pow2(used_w), page_px), min(_pow2(used_h), page_px)))
        for n, (x, y) in placed.items():
            w, h, k_u, k_v = dims[n]
            cells[n] = Cell(page, x, y, w, h, k_u, k_v)
    return AtlasPlan(cells, tuple(pages), tuple(page_sizes))


def compose_page(plan: AtlasPlan, page: int, images: Mapping[str, U8]) -> U8:
    """The page's RGBA pixels (rows top to bottom): each cell's look repeated over the
    whole cell, gutter included, so that the content starts ``GUTTER_PX`` in at the
    look's own first pixel. Uncovered pixels take the mean colour of the page's looks."""
    pw, ph = plan.page_sizes[page]
    names = sorted(n for n, c in plan.cells.items() if c.page == page)
    means = [np.asarray(images[n], dtype=np.float64)[..., :3].reshape(-1, 3).mean(0) for n in names]
    fill = np.mean(means, axis=0) if means else np.zeros(3)
    out = np.empty((ph, pw, 4), dtype=np.uint8)
    out[..., :3] = np.clip(np.rint(fill), 0, 255).astype(np.uint8)
    out[..., 3] = 255
    for n in names:
        c = plan.cells[n]
        img = np.asarray(images[n], dtype=np.uint8)
        if img.shape[:2] != (c.height, c.width):
            raise ValueError(
                f"texture {n!r} is {img.shape[1]} x {img.shape[0]}, planned {c.width} x {c.height}"
            )
        ow, oh = c.outer
        ys = (np.arange(oh) - GUTTER_PX) % c.height
        xs = (np.arange(ow) - GUTTER_PX) % c.width
        out[c.y : c.y + oh, c.x : c.x + ow, :3] = img[ys][:, xs, :3]
        out[c.y : c.y + oh, c.x : c.x + ow, 3] = 255
    return out


# --------------------------------------------------------------------------------------
# Geometry
# --------------------------------------------------------------------------------------


def _split_axis(pos: F64, uv: F64, col: F64, scale: F64, axis: int) -> tuple[F64, F64, F64, F64]:
    """Cut triangles (k, 3, ...) at the lines ``uv[axis] / scale = whole number`` until
    no triangle crosses one. ``scale`` (k,) is the cell's repeat count on this axis.
    Winding is kept."""
    done_p, done_t, done_c, done_s = [], [], [], []
    while len(pos):
        s = uv[:, :, axis] / scale[:, None]
        lo = s.min(axis=1)
        hi = s.max(axis=1)
        line = np.floor(lo + EPS) + 1.0
        cross = hi > line + EPS
        keep = ~cross
        done_p.append(pos[keep])
        done_t.append(uv[keep])
        done_c.append(col[keep])
        done_s.append(scale[keep])
        if not cross.any():
            break
        pos, uv, col, scale = pos[cross], uv[cross], col[cross], scale[cross]
        s = s[cross]
        line = line[cross]
        d = s - line[:, None]
        d = np.where(np.abs(d) <= EPS, 0.0, d)
        below = d < 0
        zero = d == 0
        n_zero = zero.sum(axis=1)
        # Case B: one vertex on the line, the other two on opposite sides.
        case_b = n_zero == 1
        # Case A: no vertex on the line; the lone vertex is the one alone on its side.
        case_a = n_zero == 0
        if (~(case_a | case_b)).any():
            raise AssertionError("a crossing triangle has two vertices on the line")
        n_below = below.sum(axis=1)
        lone_side_below = n_below == 1
        lone = np.where(lone_side_below[:, None], below, ~below & ~zero)
        r_a = np.argmax(lone, axis=1)
        r_b = np.argmax(zero, axis=1)
        r = np.where(case_a, r_a, r_b)
        idx = (r[:, None] + np.arange(3)[None, :]) % 3
        take = np.arange(len(pos))[:, None]
        p = pos[take, idx]
        t = uv[take, idx]
        c = col[take, idx]
        dd = d[take, idx]

        def lerp(
            i: int,
            j: int,
            sel: NDArray[np.bool_],
            p: F64 = p,
            t: F64 = t,
            c: F64 = c,
            dd: F64 = dd,
            line: F64 = line,
            scale: F64 = scale,
        ) -> tuple[F64, F64, F64]:
            di, dj = dd[sel, i], dd[sel, j]
            f = (di / (di - dj))[:, None]
            pp = p[sel, i] + (p[sel, j] - p[sel, i]) * f
            tt = t[sel, i] + (t[sel, j] - t[sel, i]) * f
            tt[:, axis] = line[sel] * scale[sel]
            cc = c[sel, i] + (c[sel, j] - c[sel, i]) * f
            return pp, tt, cc

        new_p, new_t, new_c, new_s = [], [], [], []
        if case_a.any():
            sel = case_a
            x1 = lerp(0, 1, sel)  # on edge lone -> next
            x2 = lerp(2, 0, sel)  # on edge prev -> lone
            a = (p[sel, 0], t[sel, 0], c[sel, 0])
            b = (p[sel, 1], t[sel, 1], c[sel, 1])
            q = (p[sel, 2], t[sel, 2], c[sel, 2])
            for tri in ((a, x1, x2), (x1, b, q), (x1, q, x2)):
                new_p.append(np.stack([v[0] for v in tri], axis=1))
                new_t.append(np.stack([v[1] for v in tri], axis=1))
                new_c.append(np.stack([v[2] for v in tri], axis=1))
                new_s.append(scale[sel])
        if case_b.any():
            sel = case_b
            x = lerp(1, 2, sel)
            z = (p[sel, 0], t[sel, 0], c[sel, 0])
            z[1][:, axis] = line[sel] * scale[sel]
            b = (p[sel, 1], t[sel, 1], c[sel, 1])
            q = (p[sel, 2], t[sel, 2], c[sel, 2])
            for tri in ((z, b, x), (z, x, q)):
                new_p.append(np.stack([v[0] for v in tri], axis=1))
                new_t.append(np.stack([v[1] for v in tri], axis=1))
                new_c.append(np.stack([v[2] for v in tri], axis=1))
                new_s.append(scale[sel])
        pos = np.concatenate(new_p)
        uv = np.concatenate(new_t)
        col = np.concatenate(new_c)
        scale = np.concatenate(new_s)
    return (
        np.concatenate(done_p) if done_p else np.zeros((0, 3, 3)),
        np.concatenate(done_t) if done_t else np.zeros((0, 3, 2)),
        np.concatenate(done_c) if done_c else np.zeros((0, 3, 4)),
        np.concatenate(done_s) if done_s else np.zeros(0),
    )


def clip_to_cells(pos: F64, uv: F64, attrs: F64, k_u: F64, k_v: F64) -> tuple[F64, F64, F64, I64]:
    """Cut triangles so that every piece lies inside one repeat cell.

    ``pos`` (k, 3, 3), ``uv`` (k, 3, 2), ``attrs`` (k, 3, a): any per-vertex values
    interpolated along the cuts (colours, normals); ``k_u``, ``k_v`` (k,): the repeat
    counts of each triangle's cell. Returns the pieces' positions, UVs, attributes and
    the index of the triangle each piece came from. Winding is kept; a triangle that
    crosses no line comes out unchanged."""
    k = len(pos)
    src = np.arange(k, dtype=np.float64)
    carry = np.concatenate([attrs, np.repeat(src[:, None, None], 3, axis=1)], axis=2)
    p1, t1, a1, _ = _split_axis(pos, uv, carry, np.asarray(k_u, dtype=np.float64), 0)
    o1 = np.rint(a1[:, 0, -1]).astype(np.int64)
    p2, t2, a2, _ = _split_axis(p1, t1, a1, np.asarray(k_v, dtype=np.float64)[o1], 1)
    origin = np.rint(a2[:, 0, -1]).astype(np.int64)
    return p2, t2, a2[:, :, :-1], origin


def apply_atlas(mesh: MeshArrays, plan: AtlasPlan) -> MeshArrays:
    """``mesh`` with every face whose material's texture is in ``plan`` cut to its
    cells and mapped onto its page; such materials become the page's material (the
    material's colour and lighting kept). Other faces are unchanged. Not welded: the
    caller welds (cut vertices along shared edges then become one)."""
    if mesh.uvs is None:
        return mesh
    names = [m.texture for m in mesh.materials]
    atl = np.array([n is not None and n in plan.cells for n in names], dtype=bool)
    faces = mesh.face_materials
    sel = atl[faces]
    if not sel.any():
        return mesh
    tri = mesh.triangles[sel]
    fm = faces[sel]
    colors = (
        mesh.colors
        if mesh.colors is not None
        else np.full((mesh.vertex_count, 4), 255, dtype=np.uint8)
    )
    pos = mesh.positions[tri]
    uv = mesh.uvs[tri]
    attrs = [colors[tri].astype(np.float64)]
    if mesh.normals is not None:
        attrs.append(mesh.normals[tri])
    att = np.concatenate(attrs, axis=2)
    cell_of = [
        plan.cells[n] if (a and n is not None) else None for n, a in zip(names, atl, strict=True)
    ]
    k_u = np.array([c.k_u if c else 1 for c in cell_of], dtype=np.float64)[fm]
    k_v = np.array([c.k_v if c else 1 for c in cell_of], dtype=np.float64)[fm]
    p, t, a, origin = clip_to_cells(pos, uv, att, k_u, k_v)
    c = a[:, :, :4]
    mat = fm[origin]
    # Cell of each piece and its position inside the cell (0..1 over k repeats).
    ku = np.array([cc.k_u if cc else 1 for cc in cell_of], dtype=np.float64)[mat]
    kv = np.array([cc.k_v if cc else 1 for cc in cell_of], dtype=np.float64)[mat]
    cen_u = t[:, :, 0].mean(axis=1) / ku
    cen_v = t[:, :, 1].mean(axis=1) / kv
    lu = np.clip(t[:, :, 0] / ku[:, None] - np.floor(cen_u)[:, None], 0.0, 1.0)
    lv = np.clip(t[:, :, 1] / kv[:, None] - np.floor(cen_v)[:, None], 0.0, 1.0)
    # Page coordinates.
    cx = np.array([cc.x if cc else 0 for cc in cell_of], dtype=np.float64)[mat]
    cy = np.array([cc.y if cc else 0 for cc in cell_of], dtype=np.float64)[mat]
    cw = np.array([cc.content[0] if cc else 1 for cc in cell_of], dtype=np.float64)[mat]
    ch = np.array([cc.content[1] if cc else 1 for cc in cell_of], dtype=np.float64)[mat]
    pg = np.array([cc.page if cc else 0 for cc in cell_of], dtype=np.int64)[mat]
    pw = np.array([s[0] for s in plan.page_sizes], dtype=np.float64)[pg]
    ph = np.array([s[1] for s in plan.page_sizes], dtype=np.float64)[pg]
    pu = (cx[:, None] + GUTTER_PX + lu * cw[:, None]) / pw[:, None]
    pv = (cy[:, None] + GUTTER_PX + lv * ch[:, None]) / ph[:, None]
    # Materials: the kept ones in order, then one per (page, colour, lighting).
    materials: list[Material] = []
    remap_keep = np.full(len(names), -1, dtype=np.int64)
    for i, m in enumerate(mesh.materials):
        if not atl[i] and np.any(faces == i):
            remap_keep[i] = len(materials)
            materials.append(m)
    page_mat: dict[tuple[int, Material], int] = {}
    piece_mat = np.empty(len(mat), dtype=np.int64)
    for i in sorted(set(int(v) for v in np.unique(mat))):
        cc = cell_of[i]
        assert cc is not None
        m = replace(mesh.materials[i], texture=plan.pages[cc.page])
        key = (cc.page, m)
        if key not in page_mat:
            page_mat[key] = -1
    for key in sorted(page_mat, key=lambda kv_: (kv_[0], _mat_key(kv_[1]))):
        page_mat[key] = len(materials)
        materials.append(key[1])
    for i in sorted(set(int(v) for v in np.unique(mat))):
        cc = cell_of[i]
        assert cc is not None
        m = replace(mesh.materials[i], texture=plan.pages[cc.page])
        piece_mat[mat == i] = page_mat[(cc.page, m)]
    keep = ~sel
    n0 = mesh.vertex_count
    k = len(p)
    new_pos = np.concatenate([mesh.positions, p.reshape(-1, 3)])
    new_uv = np.concatenate([mesh.uvs, np.stack([pu, pv], axis=2).reshape(-1, 2)])
    new_col = np.concatenate([colors, np.clip(np.rint(c.reshape(-1, 4)), 0, 255).astype(np.uint8)])
    new_tri = np.concatenate(
        [mesh.triangles[keep], n0 + np.arange(3 * k, dtype=np.int64).reshape(-1, 3)]
    )
    new_faces = np.concatenate([remap_keep[faces[keep]], piece_mat])
    new_nrm = None
    if mesh.normals is not None:
        nn = a[:, :, 4:7].reshape(-1, 3)
        nn = nn / np.maximum(np.linalg.norm(nn, axis=1, keepdims=True), 1e-12)
        new_nrm = np.concatenate([mesh.normals, nn])
    return MeshArrays(
        positions=new_pos,
        triangles=new_tri,
        face_materials=new_faces,
        materials=tuple(materials),
        uvs=new_uv,
        colors=new_col if mesh.colors is not None else None,
        normals=new_nrm,
    )


def _mat_key(m: Material) -> tuple[object, ...]:
    return (m.texture or "", m.color, m.ambient or -1.0, m.diffuse or -1.0)


def uses_by_texture(meshes: Iterable[MeshArrays]) -> dict[str, int]:
    """How many meshes use each texture (for ``plan_atlas``'s page order)."""
    out: dict[str, int] = {}
    for m in meshes:
        used = set(np.unique(m.face_materials).tolist())
        for i in sorted(used):
            name = m.materials[i].texture
            if name:
                out[name] = out.get(name, 0) + 1
    return out


def page_fill(plan: AtlasPlan) -> list[float]:
    """Share of each page covered by cells (for the build log)."""
    out = []
    for i, (w, h) in enumerate(plan.page_sizes):
        area = sum(c.outer[0] * c.outer[1] for c in plan.cells.values() if c.page == i)
        out.append(area / float(w * h))
    return out
