"""Ground surfaces and long-range tree stand-ins for the real-terrain spike.

Used by ``realterrain.py`` behind ``--surfaces`` and ``--tree-lods``. The decisions are
made by the engine (``saearth.generate.surfaces`` and ``saearth.generate.canopy``);
this file only joins them to the spike's tiles, placement files and shots.

``--tree-lods`` has three parts:

1. The stock tree models the props stage placed get a draw distance of 299 instead of
   150, through a copy of their stock IDE file made at build time from the user's
   install (written to the spike folder, never committed) that takes the stock
   file's place in gta.dat. Same definitions, so no object-store slot is used. Skipped
   when too many props would stand within 299 m of one point (renderer list of 1000).
2. Crowns (``canopy_mesh``) merged into each tile's existing stand-in ``LODsaeNNN``:
   no new definitions, pools or list entries.
3. Woods in the scenic ring (slope rule, as its colours): mottled colour and a
   canopy lift away from the ring's sunk inner edge.

Throwaway spike code like the rest of ``tools/spikes``.
"""

from __future__ import annotations

import dataclasses
from pathlib import Path
from typing import Any

import numpy as np

from saearth.catalog.sources import read_surface_names
from saearth.generate import canopy as gcanopy
from saearth.generate import plantbudget as gplantbudget
from saearth.generate import props as gprops
from saearth.generate import surfaces as gsurfaces
from saearth.generate.roads import terrain_height
from saearth.model import coords
from saearth.writers.ide import retune_draw_distances

ORIGIN = (-coords.CORE_HALF_M, -coords.CORE_HALF_M)
TREE_DRAW_DISTANCE = 299.0
"""Below 300: above it a model with collision becomes a long-range object (spike 03)."""
TREE_CATEGORIES = ("tree",)
MAX_PROPS_WITHIN = 600
"""Raised tree draw distance only if no point has more props than this within 299 m
(the game's visible-entity list holds 1000, shared with tiles and other objects)."""
RING_CANOPY_LIFT_M = 12.0
CANOPY_COLOUR = (50, 90, 50)  # realterrain.FOREST, before BRIGHTNESS


def surface_grid(
    heights,
    spacing,
    prop_features,
    road_graph,
    building_set,
    water,
    install,
    paved_rings=(),
    yards=False,
    rail_lines=(),
    walk_lines=(),
    fields=None,
    biome=None,
):
    """Surface class per terrain cell from whatever layers were built. ``paved_rings``
    are more paved ground (the airfield's paved strips and aprons, downtown paving);
    ``walk_lines`` the streetscape's walks on the terrain (no grass scattered there);
    ``fields`` the farmland layer per cell and ``biome`` the map's biome, whose SA
    surfaces replace the stock ones of its ground and field classes (docs/spikes/57)."""
    forest = None
    if prop_features is not None:
        forest = gprops.forest_weight(prop_features, ORIGIN, spacing, heights.shape)
    rings = []
    if building_set is not None:
        rings = [(b.outer, *b.holes) for b in building_set.buildings]
    layers = gsurfaces.ground_layers(
        heights.shape,
        ORIGIN,
        spacing,
        features=prop_features,
        forest=forest,
        graph=road_graph,
        building_rings=rings,
        bed=None if water is None else water.class_bed,
        creek=None if water is None else water.creek_cells,
        paved_rings=paved_rings,
        yards=yards,
        rail_lines=rail_lines,
        walk_lines=walk_lines,
        fields=fields,
    )
    grid = gsurfaces.classify_surfaces(heights, spacing, layers)
    if water is not None and water.bed_cells is not None:
        import dataclasses

        grid = dataclasses.replace(grid, keep_off=water.bed_cells)
    names = read_surface_names(Path(install))
    problems = gsurfaces.check_surface_names(names)
    if biome is not None:
        import dataclasses

        from saearth.generate.biome import surface_overrides

        overrides, biome_problems = surface_overrides(biome, names)
        grid = dataclasses.replace(grid, overrides=overrides)
        problems += biome_problems
    total = grid.classes.size
    note = "surfaces: " + ", ".join(
        f"{name} {count * 100 / total:.1f} %" for name, count in grid.counts().items()
    )
    if problems:
        note += f"; surfinfo.dat differs: {problems}"
    return grid, note


def col_materials(grid, row0, col0, steps, road_parts, road_meshes, index, slivers=False):
    """SA surface ids for the tile's terrain faces then its road and deck faces, in the
    order realterrain merges them into the collision mesh. ``grid`` is a
    ``SurfaceGrid`` or a ``plantbudget.PlantBudget``; with ``slivers`` road-mesh faces
    too small to grow plants take a surface that does not scatter (docs/spikes/31)."""
    mats = grid.tile_materials(row0, col0, steps)
    for part in road_parts:
        if road_meshes is not None and road_meshes.decks.get(index) is part:
            mats += [gsurfaces.sa_id(gsurfaces.Surface.ROAD)] * len(part.triangles)
        else:
            ids = gsurfaces.road_face_surfaces(part.colors, part.triangles)
            if slivers:
                ids = gplantbudget.sliver_ids(ids, part.positions, part.triangles)
            mats += ids
    return mats


def channel_materials(mats, channel, part, row0, col0, steps):
    """The tile's collision materials with the channels' finer ground
    (``channelbank``): the grid faces it covers take a surface that grows nothing (they
    lie hidden under it), and its own faces, which follow the road faces, are bed
    (``RIVER_BED``), the wet strip and dry beds (``CREEK_BED``) or the ground of their
    cell, the banks too (as its no-scatter twin where a face is a sliver)."""
    mats = list(mats)
    grid_faces = 2 * steps * steps
    own = list(mats[:grid_faces])
    covered = channel.covered[row0 : row0 + steps, col0 : col0 + steps]
    hidden = gsurfaces.sa_id(gsurfaces.Surface.UNDER_ROAD)
    for i, j in zip(*np.nonzero(covered), strict=True):
        k = (int(i) * steps + int(j)) * 2
        mats[k] = mats[k + 1] = hidden
    if part is None:
        return mats
    cols = channel.covered.shape[1]
    bed = gsurfaces.sa_id(gsurfaces.Surface.RIVER_BED)
    stones = gsurfaces.sa_id(gsurfaces.Surface.CREEK_BED)
    extra = []
    for kind, cell in zip(part.kinds.tolist(), part.cells.tolist(), strict=True):
        if kind == 2:
            extra.append(bed)  # under the water
        elif kind in (3, 4):
            extra.append(stones)  # the wet strip and dry beds: stones, not water
        else:
            r, c = divmod(int(cell), cols)
            extra.append(own[((r - row0) * steps + (c - col0)) * 2])
    # Its faces are small: on a scatter surface each would take one of the game's plant
    # slots and grow nothing (``plantbudget``'s sliver rule), and they cost the frame
    # rate (docs/spikes/110).
    return mats + gplantbudget.sliver_ids(extra, part.positions, part.triangles)


def without_covered(col: Any, channel: Any, row0: int, col0: int, steps: int) -> Any:
    """The tile's collision without the grid faces the channels' finer ground covers
    (``channelbank``): they lie lowered under its own collision, which closes over
    them, and only add to the game's collision tests (docs/spikes/110)."""
    covered = channel.covered[row0 : row0 + steps, col0 : col0 + steps]
    if not covered.any():
        return col
    keep = np.ones(col.face_count, dtype=bool)
    i, j = np.nonzero(covered)
    k = (i * steps + j) * 2
    keep[k] = False
    keep[k + 1] = False
    return dataclasses.replace(col, triangles=col.triangles[keep], materials=col.materials[keep])


def pad_building(mats, col_mesh):
    """Building collision faces come last in the tile's collision mesh."""
    if mats is None:
        return None
    extra = col_mesh.triangle_count - len(mats)
    if extra < 0:
        raise ValueError(f"{len(mats)} materials for {col_mesh.triangle_count} faces")
    return mats + [gsurfaces.sa_id(gsurfaces.Surface.BUILDING)] * extra


def canopy_points(prop_features, prop_plan, heights, spacing, grid):
    """Crowns over mapped woods plus one per tree the props stage placed outside them."""
    forest = gprops.forest_weight(prop_features, ORIGIN, spacing, heights.shape)
    blocked = None
    if grid is not None:
        c = grid.classes
        S = gsurfaces.Surface
        blocked = (
            (c == S.UNDER_ROAD)
            | (c == S.PAVED)
            | (c == S.RIVER_BED)
            | (c == S.CREEK_BED)
            | (c == S.ROCK)
            | (c == S.RAIL)
        )
        if grid.keep_off is not None:
            blocked = blocked | grid.keep_off
    parts = [gcanopy.canopy_points(forest, ORIGIN, spacing, blocked=blocked)]
    if prop_plan is not None:
        trees = [
            p for p in prop_plan.placements if p.category in TREE_CATEGORIES and p.rule != "forest"
        ]
        if trees:
            parts.append(
                gcanopy.tree_points(np.array([p.x for p in trees]), np.array([p.y for p in trees]))
            )
    points = gcanopy.CanopyPoints.join(parts)
    return points, f"canopy: {len(points)} crowns ({len(parts[0])} over woods)"


def lod_canopy(
    points,
    heights,
    spacing,
    lod_stride,
    index,
    origin,
    brightness,
    shape="cone",
    colour=None,
    crown_colors=None,
):
    """Crowns of one tile, seated on the stand-in's own coarse surface (the same
    diagonal split as its grid mesh), in the tile's frame. ``crown_colors``: each
    point's own prelit colour (already at game brightness)."""
    b = coords.tile_bounds(index)
    here = gcanopy.points_in_box(points, b.min_x, b.min_y, b.max_x, b.max_y)
    coarse = heights[::lod_stride, ::lod_stride]

    def ground(x, y):
        x = np.clip(x, -coords.CORE_HALF_M, coords.CORE_HALF_M)
        y = np.clip(y, -coords.CORE_HALF_M, coords.CORE_HALF_M)
        return terrain_height(coarse, spacing * lod_stride, ORIGIN, x, y)

    colour = tuple(int(v * brightness) for v in (colour or CANOPY_COLOUR))
    if crown_colors is not None:
        keep = (
            (points.x >= b.min_x)
            & (points.x < b.max_x)
            & (points.y >= b.min_y)
            & (points.y < b.max_y)
        )
        crown_colors = np.asarray(crown_colors)[keep]
    return gcanopy.canopy_mesh(here, ground, origin, colour, shape=shape, crown_colors=crown_colors)


def retune_tree_ides(stock_lines, install, out, map_dir, prop_plan):
    """gta.dat lines with each stock IDE that defines a placed tree model replaced by a
    retuned copy in the spike folder. Returns (lines, note)."""
    trees = [p for p in prop_plan.placements if p.category in TREE_CATEGORIES]
    names = {p.model.lower() for p in trees}
    count, px, py = gcanopy.densest_count(
        np.array([p.x for p in prop_plan.placements]),
        np.array([p.y for p in prop_plan.placements]),
        TREE_DRAW_DISTANCE,
    )
    note = (
        f"most props within {TREE_DRAW_DISTANCE:g} m of a point: {count} near ({px:.0f}, {py:.0f})"
    )
    if count > MAX_PROPS_WITHIN:
        return stock_lines, note + f"; over {MAX_PROPS_WITHIN}, tree draw distance left as stock"
    lines = []
    changed_total = 0
    for line in stock_lines:
        parts = line.split(None, 1)
        if len(parts) == 2 and parts[0].upper() == "IDE":
            rel = parts[1].strip().replace("\\", "/")
            source = _find(Path(install), rel)
            if source is not None:
                text, changed = retune_draw_distances(
                    source.read_bytes().decode("latin-1"),
                    {n: TREE_DRAW_DISTANCE for n in names},
                )
                if changed:
                    target = out / map_dir / f"sae_{source.name.lower()}"
                    target.write_bytes(text.encode("latin-1"))
                    lines.append(f"IDE {map_dir}/{target.name}".replace("/", "\\"))
                    changed_total += changed
                    continue
        lines.append(line)
    return lines, note + f"; {changed_total} tree definitions at {TREE_DRAW_DISTANCE:g}"


def _find(root, rel):
    """Case-insensitive path under the install (the game's paths are not case-exact)."""
    current = root
    for part in rel.split("/"):
        if not current.is_dir():
            return None
        match = [c for c in sorted(current.iterdir()) if c.name.lower() == part.lower()]
        if not match:
            return None
        current = match[0]
    return current if current.is_file() else None


def ring_canopy(ring_heights, ring_colours, spacing, half_extent, hole):
    """Ring woods by the slope rule of ``shade_colours``: colour mottled, surface lifted
    by the canopy height except within two samples of the sunk inner edge."""
    dz_dy, dz_dx = np.gradient(ring_heights.astype(np.float64), spacing)
    slope = np.degrees(np.arctan(np.hypot(dz_dx, dz_dy)))
    forest = np.clip((slope - 5.0) / 10.0, 0.0, 1.0) * (1 - np.clip((slope - 32.0) / 8.0, 0, 1))
    n = ring_heights.shape[0]
    xs = -half_extent + np.arange(n) * spacing
    far = np.maximum(np.abs(xs)[None, :], np.abs(xs)[:, None]) > hole + 2 * spacing
    lifted = ring_heights + RING_CANOPY_LIFT_M * forest * far
    colours = gcanopy.mottle(ring_colours, forest, key="ring-canopy", strength=0.35)
    return lifted.astype(ring_heights.dtype), colours


def surface_shots(grid, spacing, ground, heights=None):
    """Ground-level views of grass in a park, a field and a wood floor: the first cell
    (from the map centre outwards) whose 7 x 7 neighbourhood is all that class. With
    ``heights``, also ``wood_flat``: the flattest such wood cell."""
    S = gsurfaces.Surface
    c = grid.classes
    rows, cols = c.shape
    rr, cc = np.meshgrid(np.arange(rows), np.arange(cols), indexing="ij")
    centre_dist = np.hypot(rr - rows / 2, cc - cols / 2)
    shots = []
    for label, surface in (
        ("grass_park", S.PARK_GRASS),
        ("grass_lawn", S.URBAN_GRASS),
        ("grass_field", S.FIELD),
        ("wood_floor", S.WOOD),
        ("wood_flat", S.WOOD),
    ):
        if label == "wood_flat" and heights is None:
            continue
        same = c == surface
        full = same.copy()
        for dr in range(-3, 4):
            for dc in range(-3, 4):
                full &= np.roll(np.roll(same, dr, axis=0), dc, axis=1)
        full[:3, :] = full[-3:, :] = False
        full[:, :3] = full[:, -3:] = False
        if not full.any():
            continue
        score = centre_dist
        if label == "wood_flat":
            h = np.asarray(heights, dtype=np.float64)
            relief = np.zeros_like(centre_dist)
            for dr in (-3, 3):
                for dc in (-3, 3):
                    relief = np.maximum(
                        relief, np.abs(np.roll(np.roll(h[:-1, :-1], dr, 0), dc, 1) - h[:-1, :-1])
                    )
            score = relief * 1000.0 + centre_dist
        flat = np.where(full, score, np.inf)
        r, k = np.unravel_index(int(np.argmin(flat)), flat.shape)
        x = ORIGIN[0] + (k + 0.5) * spacing
        y = ORIGIN[1] + (r + 0.5) * spacing
        # Eye in the middle of the patch, looking level along the ground 60 m east.
        ez = ground(x, y) + 1.7
        shots.append(f"{label} {x:.1f} {y:.1f} {ez:.1f} {x + 60:.1f} {y:.1f} {ez - 1.0:.1f} 4000")
    return shots


def woods_distance_shots(prop_features, spacing, shape, ground):
    """Woods seen from 400 m, 1 km and 2 km: the target is the solidly wooded node
    nearest the map centre, the eye stands between it and the centre (the town looks
    out at the wooded ridges), 40 m above its own ground and below 500 m game Z
    (higher fixed cameras show only sky)."""
    forest = gprops.forest_weight(prop_features, ORIGIN, spacing, shape)
    solid = forest >= 0.95
    k = 8
    full = solid.copy()
    for dr in range(-k, k + 1, 2):
        for dc in range(-k, k + 1, 2):
            full &= np.roll(np.roll(solid, dr, axis=0), dc, axis=1)
    full[:k, :] = full[-k:, :] = False
    full[:, :k] = full[:, -k:] = False
    if not full.any():
        return []
    rows, cols = shape
    rr, cc = np.meshgrid(np.arange(rows), np.arange(cols), indexing="ij")
    dist = np.where(full, np.hypot(rr - rows // 2, cc - cols // 2), np.inf)
    r, c = np.unravel_index(int(np.argmin(dist)), dist.shape)
    wx, wy = ORIGIN[0] + c * spacing, ORIGIN[1] + r * spacing
    norm = float(np.hypot(wx, wy))
    ux, uy = (-wx / norm, -wy / norm) if norm > 1.0 else (0.0, -1.0)
    wz = ground(wx, wy)
    half = coords.CORE_HALF_M - 50
    shots = []
    for label, d in (("woods_400m", 400.0), ("woods_1km", 1000.0), ("woods_2km", 2000.0)):
        ex = min(max(wx + ux * d, -half), half)
        ey = min(max(wy + uy * d, -half), half)
        ez = min(ground(ex, ey) + 40.0, 500.0)
        shots.append(f"{label} {ex:.1f} {ey:.1f} {ez:.1f} {wx:.1f} {wy:.1f} {wz + 10:.1f} 3000")
    return shots
