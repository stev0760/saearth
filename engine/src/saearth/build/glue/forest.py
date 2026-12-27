"""Forest stands for the real-terrain spike (``--stands``, docs/spikes/24-forest-stands.md).

The decisions are the engine's (``saearth.generate.stands``, ``treekit``,
``forest_style``); this file joins them to the spike's tiles, texture dictionary and
long-range crowns. Throwaway spike code like the rest of ``tools/spikes``.
"""

from __future__ import annotations

import math
import time
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from typing import Any

import numpy as np

from saearth.catalog.looks import gather_textures, load_look_table
from saearth.generate import canopy as gcanopy
from saearth.generate import props as gprops
from saearth.generate import surfaces as gsurfaces
from saearth.generate.building_preset import default_presets_dir
from saearth.generate.forest_style import parse_forest_style
from saearth.generate.roads import terrain_height
from saearth.generate.stands import (
    StandKit,
    plan_stands,
    plan_stands_by_area,
    stand_crowns,
    thin_unmapped,
)
from saearth.model import coords
from saearth.writers.mesh import MeshArrays, join_arrays

ORIGIN = (-coords.CORE_HALF_M, -coords.CORE_HALF_M)
TILE_VERTEX_CAP = 64000
"""Room left in a tile model for its trees (a geometry holds 65,535 vertices)."""
EDGE_REACH_M = 30.0
"""With stands, stock trees (objects) plant only this far into a wood from a road or
walk; the stands fill the rest."""
TEXTURE_PREFIX = "sae_g_"
CROWN_COLOUR = (118, 128, 70)
"""Long-range crowns over stands, before the map brightness (0.5): the stand canopy as it
reads at 250 to 300 m (sampled from the density pictures, docs/spikes/24-forest-stands.md);
the older crowns (groundcover.CANOPY_COLOUR, 50, 90, 50) drew at (49, 83, 45) beside a
stand canopy of about (110, 118, 65) in run f24d8 (hills_near)."""


def load_style(preset: str, spacing: float | None, cards: int | None):  # type: ignore[no-untyped-def]
    folder = default_presets_dir()
    if folder is None:
        raise SystemExit("no data/presets folder")
    style = parse_forest_style((folder / f"{preset}.txt").read_text(encoding="utf-8"), preset)
    stand = style.stand
    if spacing is not None:
        stand = replace(stand, spacing_m=spacing)
    if cards is not None:
        stand = replace(stand, cards=cards)
    return replace(style, stand=stand)


def thicket_planned(opts) -> bool:  # type: ignore[no-untyped-def]
    """Whether the build plants the edge thicket (``generate.thicket``): the switch,
    forest stands with textures on props, and a ``forest edge`` line in the preset. The
    map edge then leaves the wooden fence off wooded edge (docs/spikes/41)."""
    if not (opts.edge_thicket and opts.stands and opts.textures and opts.props):
        return False
    return load_style(opts.building_preset, None, None).edge is not None


def textures(install, style):  # type: ignore[no-untyped-def]
    """(encoded textures renamed for the map TXD, look -> texture name)."""
    looks = sorted(style.looks())
    stock, problems = gather_textures(Path(install), load_look_table(), looks)
    missing = sorted(set(looks) - set(stock))
    if missing:
        raise SystemExit(f"tree textures missing for looks {missing}: {problems}")
    names = {look: (TEXTURE_PREFIX + look)[:31] for look in looks}
    return [stock[look].renamed(names[look]) for look in looks], names


def plan(  # type: ignore[no-untyped-def]
    style,
    names,
    heights,
    spacing,
    prop_features,
    prop_plan,
    road_graph,
    building_set,
    water_bodies,
    keep_out=(),
    bank_lines=(),
    surface_grid=None,
    edge_plan=None,
    extra_areas=(),
    datum=0.0,
):
    """(stands, kit, note): the stand trees of the core; with ``edge_plan`` (the map
    edge's plan) and a ``forest edge`` line, the thicket inside the edge in woods
    (``saearth.generate.thicket``). ``extra_areas``: more areas to fill besides the
    mapped ones (the land cover's unmapped woods, ``land_cover_areas``); their ids sort
    after the mapped ones, so a point both hold goes to the mapped area."""
    t0 = time.time()
    half = coords.CORE_HALF_M

    def ground(x, y):
        return terrain_height(
            heights, spacing, ORIGIN, np.clip(x, -half, half), np.clip(y, -half, half)
        )

    keep = gprops.keep_out_test(
        graph=road_graph,
        buildings=building_set.buildings if building_set is not None else (),
        water=water_bodies,
        extent=(-half, half),
        road_m=style.clear.road_m,
        path_m=style.clear.path_m,
        building_m=style.clear.building_m,
        water_m=style.clear.water_m,
        keep_out=keep_out,
        lines=bank_lines,
    )
    rock = None
    if surface_grid is not None:
        classes = surface_grid.classes
        blocked = np.isin(
            classes,
            [
                gsurfaces.Surface.UNDER_ROAD,
                gsurfaces.Surface.PAVED,
                gsurfaces.Surface.RIVER_BED,
                gsurfaces.Surface.CREEK_BED,
                gsurfaces.Surface.RAIL,
                gsurfaces.Surface.STAIRS,
            ],
        )
        if surface_grid.keep_off is not None:
            blocked = blocked | surface_grid.keep_off
        is_rock = classes == gsurfaces.Surface.ROCK
        base_free = keep.free

        def cell(x, y):
            c = np.clip(
                np.floor((x - ORIGIN[0]) / spacing).astype(np.int64), 0, classes.shape[1] - 1
            )
            r = np.clip(
                np.floor((y - ORIGIN[1]) / spacing).astype(np.int64), 0, classes.shape[0] - 1
            )
            return r, c

        def free(x, y):
            ok = base_free(x, y)
            r, c = cell(x, y)
            return ok & ~blocked[r, c]

        def rock(x, y):
            r, c = cell(x, y)
            return is_rock[r, c]

        keep = gprops.KeepOut(free, keep.road_distance)
    occupied = np.array([(p.x, p.y) for p in prop_plan.placements], dtype=np.float64).reshape(-1, 2)
    areas = [a for a in prop_features.areas if a.kind in style.areas]
    extra = [a for a in extra_areas if a.kind in style.areas]
    kwargs = dict(
        extent=(-half, half),
        ground=ground,
        free=keep.free,
        road_distance=keep.road_distance,
        occupied=occupied,
        rock=rock,
        datum=datum,
    )
    stands, area_from = plan_stands_by_area(areas + extra, style, **kwargs)
    thin_note = ""
    if extra and len(stands):
        # The land cover's woods kept cheap (docs/spikes/59): which trees are the mapped
        # woods' (a point both hold goes to the mapped area, so they are the same trees).
        if _mapped_first(areas, extra):
            # The mapped areas come first in ID order, so they take the same candidates
            # as in a run of their own, and every later test is a test of the point
            # alone: their trees here are the trees such a run plants.
            mapped_only = stands.select(np.flatnonzero(area_from < len(areas)))
        else:
            mapped_only = plan_stands(areas, style, **kwargs)
        known = set(
            zip(mapped_only.x.round(4).tolist(), mapped_only.y.round(4).tolist(), strict=True)
        )
        mapped = np.array(
            [
                (x, y) in known
                for x, y in zip(stands.x.round(4).tolist(), stands.y.round(4).tolist(), strict=True)
            ],
            dtype=bool,
        )
        # The trees along a river are its bank's own (a cottonwood or willow gallery):
        # kept however few a tile has (``RIVERSIDE_M``).
        riverside = riverside_test(water_bodies)
        by_river = riverside(stands.x, stands.y) & ~mapped
        # How many the river rule keeps that the tile minimum alone would leave out.
        _, alone = thin_unmapped(
            stands,
            mapped,
            None,
            min_tile_trees=LAND_COVER_TILE_MIN,
            collide_reach_m=None,
        )
        stands, st = thin_unmapped(
            stands,
            mapped | by_river,
            keep.road_distance,
            min_tile_trees=LAND_COVER_TILE_MIN,
            collide_reach_m=None,
        )
        thin_note = (
            f"; land-cover woods: {st['unmapped_trees'] + int(by_river.sum())} trees, "
            f"{st['dropped_trees']} left out in {st['dropped_tiles']} tiles with no mapped "
            f"wood and under {LAND_COVER_TILE_MIN} of them ("
            f"{alone['dropped_trees'] - st['dropped_trees']} more kept in tiles with trees "
            f"within {RIVERSIDE_M:g} m of a river); trunk collision as the mapped woods"
        )
    if edge_plan is not None and style.edge is not None and len(stands):
        from saearth.generate import thicket as gthicket

        young = gthicket.plan_thicket(
            gthicket.forest_runs(edge_plan.segments),
            style,
            half=edge_plan.half,
            ground=ground,
            free=keep.free,
            stands=stands,
            occupied=occupied,
        )
        stands = gthicket.merge(stands, young)
    kit = StandKit(style, names)
    note = (
        f"stands: spacing {style.stand.spacing_m:g} m, {style.stand.cards} cards "
        f"({kit.per_tree} vertices a tree); {'; '.join(stands.notes)}{thin_note}; "
        f"kinds {stands.counts()}; "
        f"{time.time() - t0:.1f} s"
    )
    return stands, kit, note


def _mapped_first(areas, extra):  # type: ignore[no-untyped-def]
    """Whether every one of ``areas`` comes before every one of ``extra`` when
    ``areas + extra`` is sorted by ID (a stable sort: equal IDs keep that order)."""
    if not areas or not extra:
        return True
    return max(a.id for a in areas) <= min(e.id for e in extra)


LAND_COVER_TILE_MIN = 150
"""Own choice: a 250 m tile with no mapped wood takes land-cover trees only if there are
at least this many (about half a hectare at 6 m): fewer would cost a forest model and a
stand-in for a few trees (docs/spikes/59)."""
RIVERSIDE_M = 30.0
"""Own choice: land-cover trees within this of a river or canal (its mapped outline,
creeks drawn as ground included) are its bank's trees and are kept in a tile with no
mapped wood however few they are (``LAND_COVER_TILE_MIN`` would leave a town's
riverside strip bare: on Durango, 0 trees on both banks of its river through town where the
land cover has a gallery 10 to 50 m wide). About the width of a riparian strip in the
10 m land cover. A tile that keeps such trees keeps its other land-cover trees too, as
a tile with a mapped wood does: it has its forest model already."""


def riverside_test(water_bodies: Any) -> Callable[[Any, Any], np.ndarray]:
    """A function of points (x, y arrays, local metres): True within ``RIVERSIDE_M``
    of a river or canal body's outline (inside it too)."""
    from saearth.generate import water as gwater

    if water_bodies is None:
        return lambda x, y: np.zeros(np.shape(x), dtype=bool)
    lat = water_bodies.lattice
    near = np.zeros((lat.n, lat.n), dtype=bool)
    for body in water_bodies.bodies:
        if body.kind not in ("river", "canal"):
            continue
        p = body.patch
        h, w = p.mask.shape
        near[p.r0 : p.r0 + h, p.c0 : p.c0 + w] |= p.mask
    if not near.any():
        return lambda x, y: np.zeros(np.shape(x), dtype=bool)
    near = gwater.dilate(near, math.ceil(RIVERSIDE_M / lat.m))

    def test(x: Any, y: Any) -> np.ndarray:
        cc = np.floor((np.asarray(x, dtype=np.float64) - lat.lo) / lat.m).astype(np.int64)
        rr = np.floor((np.asarray(y, dtype=np.float64) - lat.lo) / lat.m).astype(np.int64)
        ok = (cc >= 0) & (cc < lat.n) & (rr >= 0) & (rr < lat.n)
        out = np.zeros(cc.shape, dtype=bool)
        out[ok] = near[rr[ok], cc[ok]]
        return out

    return test


LAND_COVER_MIN_M2 = 300.0
"""Smallest unmapped wood the land cover adds: three 10 m cells. A lone cell is most
often one garden tree or a mixed pixel at a field edge."""
LAND_COVER_KINDS = (("WOODED", "wood"), ("SHRUB", "scrub"))
YARD_M = 20.0
"""Land-cover woods are not taken within this of a building: satellite tree cover over
gardens and streets is the town's own trees, not a wood to fill (the props stage and
mapped land use place those)."""
CLEARING_CELLS = 3
"""Gaps between mapped woods up to about twice this many land-cover cells wide (60 m)
stay open: mappers leave power-line cuts, pipelines, tracks and rides out of a wood on
purpose, while a 10 m satellite pixel over a narrow cut still reads as tree cover."""
"""Land-cover classes that get stands, and the forest area kind they fill as."""


def land_cover_layer(cache, frame, prop_features, half):  # type: ignore[no-untyped-def]
    """(layer, note): the core's land-cover layer, or None when it is not downloaded."""
    from saearth.build import cached
    from saearth.generate import landcover as glandcover

    del prop_features  # the mask takes every OSM land-use area, not only the props'
    found = cached.core_land_cover(cache, frame, (-half, half))
    if found is None:
        return None, "no land cover downloaded (data source 'land_cover'): mapped woods only"
    mapped = glandcover.mapped_land_use(cached.land_use_docs(cache, frame, (-half, half)), frame)
    layer = glandcover.core_layer(found.data, frame, (-half, half), mapped)
    return layer, "; ".join(layer.notes) + f" ({len(mapped)} OSM land-use areas)"


def land_cover_areas(layer, style, buildings=(), woods=()):  # type: ignore[no-untyped-def]
    """(areas, note): the unmapped woods and scrub of the layer as forest areas, away
    from buildings (``YARD_M``) and out of the clearings between mapped ``woods``
    (``CLEARING_CELLS``)."""
    from saearth.generate.landcover import Cover, enclosed_gaps, mapped_mask, near_points

    pts = [b.outer for b in buildings] + [np.array([b.centroid]) for b in buildings]
    yards = near_points(
        np.concatenate(pts) if pts else np.zeros((0, 2)),
        layer.origin[0],
        layer.spacing_m,
        layer.shape,
        YARD_M,
    )
    wooded = mapped_mask(woods, layer.origin[0], layer.spacing_m, layer.shape)
    clearings = enclosed_gaps(wooded, CLEARING_CELLS)
    exclude = yards | clearings
    out = []
    parts = []
    for cls_name, kind in LAND_COVER_KINDS:
        if kind not in style.areas:
            continue
        found = layer.areas(
            Cover[cls_name], min_area_m2=LAND_COVER_MIN_M2, kind=kind, exclude=exclude
        )
        out += found
        km2 = sum(a.area_m2 for a in found) / 1e6
        parts.append(f"{len(found)} unmapped {kind} areas, {km2:.2f} km2")
    share = layer.share(Cover.WOODED)
    unmapped = layer.share(Cover.WOODED, mapped=False)
    note = (
        f"land cover: {share:.1%} of the core wooded, {unmapped:.1%} outside mapped land "
        f"use; {float((yards & layer.unmapped(Cover.WOODED)).mean()):.1%} left to the town "
        f"(within {YARD_M:g} m of a building), "
        f"{float((clearings & ~yards & layer.unmapped(Cover.WOODED)).mean()):.1%} kept open "
        f"between mapped woods; added {'; '.join(parts) or 'nothing'}; {layer.source}"
    )
    return tuple(out), note


def tile_model(kit, stands, index, origin, mesh):  # type: ignore[no-untyped-def]
    """(the tile's drawn mesh with its trees as MeshArrays or the mesh unchanged, the
    trunk boxes, trees, trees dropped for the cap)."""
    room = TILE_VERTEX_CAP - mesh.vertex_count
    ts = kit.tile(stands, index, origin, room)
    if ts.mesh is None:
        return mesh, (), 0, ts.dropped
    base = mesh if isinstance(mesh, MeshArrays) else MeshArrays.from_trimesh(mesh)
    return join_arrays([base, ts.mesh]), ts.boxes, ts.trees, ts.dropped


def bounds_corners(mesh):  # type: ignore[no-untyped-def]
    """Points the tile's collision bounds must cover (everything it draws). A tile
    without trees passes its own vertices, as before stands, so its collision entry is
    unchanged; a tile with trees two corners of its drawn box (the bounding sphere is
    then the box's half diagonal)."""
    if not isinstance(mesh, MeshArrays):
        return mesh.positions
    pos = np.asarray(mesh.positions, dtype=np.float64)
    lo, hi = pos.min(axis=0), pos.max(axis=0)
    return [tuple(float(v) for v in lo), tuple(float(v) for v in hi)]


def crowns(stands, kit, prop_plan):  # type: ignore[no-untyped-def]
    """Long-range crowns: one per occupied 18 m cell of stand trees, plus one per placed
    stock tree (both draw to the tile distance, so their crowns take over together)."""
    parts = [stand_crowns(stands, kit)]
    trees = [p for p in prop_plan.placements if p.category == "tree"] if prop_plan else []
    if trees:
        parts.append(
            gcanopy.tree_points(np.array([p.x for p in trees]), np.array([p.y for p in trees]))
        )
    points = gcanopy.CanopyPoints.join(parts)
    return points, f"canopy: {len(points)} crowns ({len(parts[0])} over stands)"


CROWN_EVERY = 7
"""A forest stand-in carries one crown for about every this many stand trees: the
trees of lowest rank (a hash of their stand cell, so an irregular subset at the trees'
own places, never a grid)."""


def tile_crowns(stands, kit, index):  # type: ignore[no-untyped-def]
    """Crowns of one tile's forest stand-in: one per kept stand tree, at the tree, as
    tall as it, wide enough that the kept crowns cover the stand as the trees do."""
    sel = np.flatnonzero((stands.tile == index) & (stands.rank < 1.0 / CROWN_EVERY))
    if sel.size == 0:
        return None
    heights = (
        np.array(
            [kit.templates[(int(stands.kind[i]), int(stands.variant[i]))].height_m for i in sel]
        )
        * stands.scale[sel]
    )
    radius = np.full(sel.size, 0.62 * kit.style.stand.spacing_m * np.sqrt(CROWN_EVERY))
    return gcanopy.CanopyPoints(
        stands.x[sel],
        stands.y[sel],
        radius,
        heights,
        stands.tone[sel],
        stands.heading[sel],
    )


def crown_look(stands, kit, tree_textures, tree_names):  # type: ignore[no-untyped-def]
    """(the crown texture colour, prelit colour by kind name, note): the far crowns'
    colour from the trees' own leaf textures and prelit colours
    (``saearth.generate.stands.crown_look``, docs/spikes/28-town-draw-calls.md)."""
    from saearth.build.glue.lodtex import leaf_mean
    from saearth.catalog.txdread import decode_rgba
    from saearth.generate.stands import crown_look as rule

    by_name = {t.name: t for t in tree_textures}
    leaf_means = {}
    for name in kit.kinds:
        look = kit.style.kinds[name].leaf
        leaf_means[name] = leaf_mean(decode_rgba(by_name[tree_names[look]], 0))
    shared, prelit = rule(stands, kit, leaf_means)
    note = (
        "crowns: texture "
        + ",".join(f"{v:.0f}" for v in shared)
        + "; prelit "
        + "; ".join(f"{k} " + ",".join(f"{v:.0f}" for v in c) for k, c in sorted(prelit.items()))
    )
    return shared, prelit, note


def tile_crown_colours(stands, index, prelit):  # type: ignore[no-untyped-def]
    """Each crown's prelit colour for ``tile_crowns(stands, kit, index)`` (same order):
    its tree's kind's colour."""
    sel = np.flatnonzero((stands.tile == index) & (stands.rank < 1.0 / CROWN_EVERY))
    table = np.array([prelit[k] for k in stands.kinds], dtype=np.float64)
    return table[stands.kind[sel]]
