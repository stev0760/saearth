"""Biome and farmland in the map build (docs/spikes/57-biomes-and-farmland.md).

The decisions are made by the engine (``saearth.generate.biome`` and
``saearth.generate.farmland``); this module joins them to the build's layers:

- ``choose_biome``: the map's biome from the recipe's ``"biome"`` setting, else from the
  Koeppen-Geiger class of its centre (the class that picks the weather);
- ``plan_layout``: the fields, once, right after water (they split land-cover cropland
  along roads and streams, and the road meshes, building typing, kit and ground read
  them). It reads the core land-cover layer itself through the documented interface
  (docs/spikes/55: ``cached.core_land_cover`` and ``landcover.core_layer``); the forest
  stage builds the same pure layer again for its woods;
- ``wooded``: what is planted already (mapped woods, land-cover woods, tree rows), so
  hedges and tree lines do not double it;
- ``field_stands``: the kit's field-edge and orchard tree points as stand trees in the
  forest models (the edge thicket's pattern: kinds of the preset's ``forest`` table,
  merged after the stands of each tile).

Throwaway-style glue like the rest of ``build/glue``: no rules live here.
"""

from __future__ import annotations

import hashlib
import time
from pathlib import Path

import numpy as np

from saearth.build import cached
from saearth.generate import farmland as gfarm
from saearth.generate.biome import Biome, BiomeError, load_biomes
from saearth.model import coords

ORIGIN = (-coords.CORE_HALF_M, -coords.CORE_HALF_M)


def wooded_share(library, frame, extent) -> tuple[float | None, int]:  # type: ignore[no-untyped-def]
    """(share, open cells): the share of trees on the core's open land, from the cached
    satellite land cover (``landcover.LandCoverLayer.open_share``); (None, 0) when the
    land cover is not downloaded. Every cell of the core counts, mapped land use or not."""
    if library is None or frame is None or extent is None:
        return None, 0
    found = cached.core_land_cover(Path(library) / "cache", frame, extent)
    if found is None:
        return None, 0
    from saearth.generate import landcover

    layer = landcover.core_layer(found.data, frame, extent, ())
    return layer.open_share(landcover.Cover.WOODED)


def choose_biome(recipe, opts, *, library=None, frame=None, extent=None):  # type: ignore[no-untyped-def]
    """(biome, note). ``opts.biome`` or the recipe's ``"biome"`` setting wins; else the
    climate class of the map's centre, and where that class's biome has a ``wooded`` rule
    (``data/biomes/biomes.txt``), the share of trees on the core's open land read from
    the library's cached land cover. Other maps never read the land cover here."""
    try:
        table = load_biomes()
    except (BiomeError, OSError) as exc:  # no table: the stock look, no farmland
        return Biome("stock", default=True), f"biome: none ({exc}); stock ground, no farmland"
    named = getattr(opts, "biome", "") or str((recipe.settings or {}).get("biome", "") or "")
    if named:
        biome = table.named(named)
        why = "named by the recipe or options"
    else:
        from saearth.model.weather import koppen_class

        try:
            koppen = koppen_class(*recipe.center)
        except Exception as exc:  # the climate grid is missing: the default biome
            koppen = None
            why = f"no climate class ({exc})"
        else:
            why = f"climate class {koppen}" if koppen else "no climate class here"
        biome = table.for_climate(koppen)
        if biome.wooded_share is not None:
            rule = biome
            share, cells = wooded_share(library, frame, extent)
            biome = table.for_cover(rule, share)
            limit = f"the {rule.name} biome's wooded limit {rule.wooded_share:.0%}"
            if share is None:
                why += (
                    "; no land cover to tell wet from dry places of the class (not "
                    f"downloaded, or no open land): {biome.name}, as before the {rule.name} "
                    "biome"
                )
            elif biome is rule:
                why += f"; open land {share:.1%} wooded ({cells} cells of 10 m), under {limit}"
            else:
                why += (
                    f"; open land {share:.1%} wooded ({cells} cells of 10 m), at or over "
                    f"{limit}: a wet place, {biome.name}"
                )
    note = (
        f"biome: {biome.name} ({why}); preset {biome.preset or '-'} (only without a locale); "
        f"{'farmland rules' if biome.farmland else 'no farmland rules'}"
        + ("" if biome.tested else "; NOT tested in game")
    )
    return biome, note


def with_preset_ground(biome: Biome, preset_name: str) -> tuple[Biome, str]:
    """(the biome with the ground looks the building preset sets, a note for the log or
    ""): a preset's ``ground`` lines win over the biome's (``biome.preset_ground``)."""
    from saearth.generate.biome import preset_ground
    from saearth.generate.building_preset import default_presets_dir

    folder = default_presets_dir()
    path = None if folder is None else folder / f"{preset_name}.txt"
    if path is None or not path.is_file():
        return biome, ""
    ground = preset_ground(path.read_text(encoding="utf-8"), path.name)
    if not ground:
        return biome, ""
    said = ", ".join(f"{key} {look}" for key, (look, _surface) in sorted(ground.items()))
    return biome.with_ground(ground), f"ground from the building preset {preset_name}: {said}"


def preset_for(opts, biome: Biome, locale=None) -> tuple[str, str]:  # type: ignore[no-untyped-def]
    """(building preset name, what chose it): the build option or recipe setting when
    set, else the locale's preset for the biome (``generate.locales``, task BL-2), else
    the biome's preset (a table without locales), else the default preset. A preset
    whose file is missing is passed over, and the reason says so."""
    from saearth.generate.building_preset import DEFAULT_PRESET, default_presets_dir

    chosen = str(getattr(opts, "building_preset", "") or "")
    if chosen:
        return chosen, "chosen by the recipe or the build options"
    folder = default_presets_dir()
    missing = ""
    if locale is not None:
        name = locale.preset_for(biome.name)
        if name and folder is not None and (folder / f"{name}.txt").is_file():
            for_biome = f" for the {biome.name} biome" if biome.name in locale.by_biome else ""
            return name, f"the {locale.name} locale's preset{for_biome}"
        if name:
            missing = f"; the {locale.name} locale's {name} is missing"
        else:
            missing = f"; the {locale.name} locale names no preset"
    if biome.preset and folder is not None and (folder / f"{biome.preset}.txt").is_file():
        return biome.preset, f"the {biome.name} biome's preset{missing}"
    if biome.preset:
        return (
            DEFAULT_PRESET,
            f"the default; the {biome.name} biome's {biome.preset} is missing{missing}",
        )
    return DEFAULT_PRESET, f"the default{missing}"


def without_fields(biome: Biome) -> Biome:
    """The biome with its farmland rules switched off (``--no-farmland``): the ground
    tables and land-cover looks stay."""
    import dataclasses

    return dataclasses.replace(biome, fields={}, bounds={})


def plan_layout(  # type: ignore[no-untyped-def]
    biome: Biome,
    library,
    frame,
    extent,
    road_graph,
    water_bodies,
    *,
    land_cover: bool = True,
):
    """(layout, land-cover layer or None, note)."""
    t0 = time.time()
    from saearth.generate import props as gprops

    cache = Path(library) / "cache"
    try:
        features = gprops.build_prop_features(
            cached.prop_data(cache, frame, extent).raw, frame, extent
        )
    except Exception as exc:  # no props data: no mapped fields
        features = None
        feat_note = f"; no props data ({exc})"
    else:
        feat_note = ""
    layer = None
    cover_note = "land cover off"
    if land_cover and (biome.farmland or biome.cover):
        found = cached.core_land_cover(cache, frame, extent)
        if found is None:
            cover_note = "land cover not downloaded"
        else:
            from saearth.generate import landcover

            # The same "mapped" mask as the forest stage: every cached OSM land-use
            # area (docs/spikes/55), so both lanes stay off the same cells.
            mapped = landcover.mapped_land_use(cached.land_use_docs(cache, frame, extent), frame)
            layer = landcover.core_layer(found.data, frame, extent, mapped)
            cover_note = "land cover: " + "; ".join(layer.notes)
    water_lines = []
    water_rings = []
    if water_bodies is not None:
        for ln in water_bodies.lines:
            if len(ln.points) >= 2:
                water_lines.append(
                    (np.asarray(ln.points, dtype=np.float64), (ln.width_m or 3.0) / 2)
                )
        for body in water_bodies.bodies:
            water_rings += [np.asarray(r, dtype=np.float64) for r in body.rings]
    layout = gfarm.layout_fields(
        biome,
        features,
        layer,
        graph=road_graph,
        water_lines=water_lines,
        water_rings=water_rings,
    )
    note = (
        f"farmland ({biome.name}): {len(layout.fields)} fields {layout.counts()}, "
        f"km2 {layout.area_km2()}; {'; '.join(layout.notes)}; {cover_note}{feat_note}; "
        f"{time.time() - t0:.1f} s"
    )
    return layout, layer, features, note


def wooded(features, layer, biome: Biome, spacing: float = 10.0):  # type: ignore[no-untyped-def]
    """A test (x, y) -> bool: within ``wood_clear`` of a mapped wood or scrub, a
    land-cover wood or a mapped tree row (planted by the forest stage or the props)."""
    from saearth.generate._propfeatures import fill_even_odd
    from saearth.generate.landcover import near_points
    from saearth.generate.surfaces import line_cells

    lo = ORIGIN[0]
    n = round(2 * coords.CORE_HALF_M / spacing)
    mask = np.zeros((n, n), dtype=bool)
    if features is not None:
        for area in features.areas_of("wood", "scrub"):
            mask |= fill_even_odd(area.rings, lo + spacing / 2, lo + spacing / 2, spacing, (n, n))
        rows = [(np.asarray(r.points, dtype=np.float64), 2.0) for r in features.rows]
        if rows:
            mask |= line_cells(rows, ORIGIN, spacing, (n, n))
    if layer is not None and layer.classes.shape == (n, n):
        from saearth.generate.landcover import Cover

        mask |= layer.classes == int(Cover.WOODED)
    rr, cc = np.nonzero(mask)
    pts = np.column_stack((lo + (cc + 0.5) * spacing, lo + (rr + 0.5) * spacing))
    grown = near_points(pts, lo, spacing, (n, n), biome.rules.wood_clear_m) | mask

    def test(x, y):  # type: ignore[no-untyped-def]
        c = np.clip(np.floor((np.asarray(x) - lo) / spacing).astype(np.int64), 0, n - 1)
        r = np.clip(np.floor((np.asarray(y) - lo) / spacing).astype(np.int64), 0, n - 1)
        return grown[r, c]

    return test


def track_graph(road_graph, layout, log):  # type: ignore[no-untyped-def]
    """The graph the road meshes are drawn from: service ways through fields as dirt
    tracks (``farmland.farm_tracks``). Everything else keeps ``road_graph``."""
    if road_graph is None or layout is None:
        return road_graph
    graph, changed = gfarm.farm_tracks(road_graph, layout)
    log.note(f"farmland: {changed} service ways through fields drawn as dirt tracks")
    return graph


def typing_areas(layout, building_set, areas, log):  # type: ignore[no-untyped-def]
    """Land-use areas for typing buildings: every field as ``farmland`` and a small box
    round each building beside a field that no other land use holds."""
    if layout is None or building_set is None:
        return []
    from saearth.generate.building_class import LandUseArea

    out = [LandUseArea(i, k, tuple(r)) for i, k, r in layout.land_use()]
    boxes = gfarm.farmstead_boxes(building_set.buildings, layout, [a.rings for a in areas])
    out += [LandUseArea(i, k, tuple(r)) for i, k, r in boxes]
    log.note(
        f"farmland: {len(layout.fields)} fields and {len(boxes)} buildings beside fields "
        "typed as farmland land use"
    )
    return out


def edges(layout, features, layer, map_edits):  # type: ignore[no-untyped-def]
    """The fields' fence, hedge and tree sides for the kit (None without farmland)."""
    if layout is None:
        return None
    from saearth.generate.kit import KIT_LAYER
    from saearth.generate.road_edits import deleted_features

    test = wooded(features, layer, layout.biome)
    return gfarm.field_edges(layout, test, deleted_features(map_edits, KIT_LAYER))


def cells(layout, shape, spacing, layer=None):  # type: ignore[no-untyped-def]
    """The farmland layer per terrain cell (``shape`` is the node grid's), or None. With
    the land-cover ``layer``, a cell whose centre is in an unmapped land-cover wood is
    not field: the forest stage plants those (a simplified field outline can reach a few
    metres into a wood edge; docs/spikes/63 measured 0.8 % of Rural Test's fields)."""
    if layout is None:
        return None
    out = layout.field_cells(ORIGIN, spacing, (shape[0] - 1, shape[1] - 1))
    if layer is not None:
        from saearth.generate.landcover import Cover
        from saearth.generate.surfaces import NO_FIELD

        rows, cols = out.shape
        xs = ORIGIN[0] + (np.arange(cols) + 0.5) * spacing
        ys = ORIGIN[1] + (np.arange(rows) + 0.5) * spacing
        gx, gy = np.meshgrid(xs, ys)
        r, c, inside = layer.cell_of(gx, gy)
        wood = inside & layer.unmapped(Cover.WOODED)[r, c]
        out[wood] = NO_FIELD
        biome = layout.biome
        if biome.cover:
            # Open ground no OSM area maps takes the biome's look for its land-cover
            # class (a desert: sand with cacti, scrub with junipers, dry grass), one look
            # per 50 m block by a hash, so the ground is mottled, not striped.
            from saearth.generate.canopy import hash01

            cls = np.where(inside, layer.classes[r, c], 0)
            free = (out == NO_FIELD) & inside & ~layer.mapped[r, c]
            block = 50.0
            bx = np.floor(gx / block).astype(np.int64)
            by = np.floor(gy / block).astype(np.int64)
            for name in sorted(biome.cover):
                codes = biome.cover_codes(name)
                sel = free & (cls == int(Cover[name.upper()]))
                if not sel.any() or not codes:
                    continue
                weights = np.array([w for _, w in codes], dtype=np.float64)
                bounds = np.cumsum(weights) / weights.sum()
                pick = hash01(f"cover/{name}", bx[sel], by[sel])
                k = np.minimum(np.searchsorted(bounds, pick, side="right"), len(codes) - 1)
                out[sel] = np.array([c for c, _ in codes], dtype=np.uint8)[k]
    return out


def farm_sites(sites, building_set, layout, log):  # type: ignore[no-untyped-def]
    """The parking sites with a farmyard round the biggest farm buildings that stand in
    no mapped farmyard (at most ``yards`` per map, ``YARD_SPREAD_M`` apart), so the
    parking rule ``farm`` parks a tractor and a pickup there."""
    if sites is None or building_set is None or layout is None or layout.biome.rules.yards <= 0:
        return sites
    import dataclasses

    from saearth.generate._propfeatures import points_inside
    from saearth.generate.buildings import rule_class
    from saearth.generate.parking import SiteArea

    mapped = sites.areas_of("farmyard")
    farms = [b for b in building_set.buildings if rule_class(b) == "farm"]
    farms.sort(key=lambda b: (-b.area_m2, b.id))
    chosen: list = []
    for b in farms:
        cx, cy = (float(v) for v in b.centroid)
        x, y = np.array([cx]), np.array([cy])
        if any(bool(points_inside(list(a.rings), x, y)[0]) for a in mapped):
            continue
        if any(np.hypot(cx - q[0], cy - q[1]) < YARD_SPREAD_M for q, _ in chosen):
            continue
        chosen.append(((cx, cy), b))
        if len(chosen) >= layout.biome.rules.yards:
            break
    half = YARD_HALF_M
    added = tuple(
        SiteArea(
            f"farmyard:{b.id}",
            "farmyard",
            (
                np.array(
                    [
                        [cx - half, cy - half],
                        [cx + half, cy - half],
                        [cx + half, cy + half],
                        [cx - half, cy + half],
                    ]
                ),
            ),
            (("landuse", "farmyard"),),
        )
        for (cx, cy), b in chosen
    )
    log.note(
        f"farmland: {len(added)} farmyards added round farm buildings for parked farm "
        f"vehicles ({len(farms)} farm buildings, {len(mapped)} mapped farmyards)"
    )
    return dataclasses.replace(sites, areas=tuple(sorted(sites.areas + added, key=lambda a: a.id)))


YARD_HALF_M = 35.0
"""Half size of the farmyard box round a farm building (parked farm vehicles)."""
YARD_SPREAD_M = 150.0
"""Farmyards added by rule keep this far apart (one per farmstead)."""


def woods_style(style, biome: Biome):  # type: ignore[no-untyped-def]
    """The forest style with the biome's default mix, when it names one the preset has."""
    import dataclasses

    if biome.woods_mix and biome.woods_mix in style.mixes:
        style = dataclasses.replace(style, default=biome.woods_mix)
    if not biome.woods_scrub and "scrub" in style.areas:
        # A desert's shrubland gets the ground's own scatter, not stand trees.
        style = dataclasses.replace(
            style, areas={k: v for k, v in style.areas.items() if k != "scrub"}
        )
    return style


def field_stands(points, biome: Biome, style, stands, heights, spacing):  # type: ignore[no-untyped-def]
    """(stands with the field trees merged, note): ``points`` are the kit's
    ``field_trees`` (id, kind, x, y)."""
    from saearth.generate.roads import terrain_height

    half = coords.CORE_HALF_M

    def ground(x, y):  # type: ignore[no-untyped-def]
        return terrain_height(
            heights, spacing, ORIGIN, np.clip(x, -half, half), np.clip(y, -half, half)
        )

    from saearth.generate import thicket as gthicket
    from saearth.generate.canopy import hash01
    from saearth.generate.stands import Stands, _occupied_clear
    from saearth.generate.treekit import TONE_SPREAD
    from saearth.model.coords import tile_index

    if not points or stands is None:
        return stands, "field trees: none"
    kinds = stands.kinds or tuple(style.kinds)
    xs = np.array([p[2] for p in points], dtype=np.float64)
    ys = np.array([p[3] for p in points], dtype=np.float64)
    which_rule = np.array([p[1] for p in points])
    ok = np.ones(len(points), dtype=bool)
    if len(stands):
        ok &= _occupied_clear(xs, ys, np.column_stack([stands.x, stands.y]), 1.5)
    keep = np.flatnonzero(ok)
    # A stable integer key per tree for the hashes, from its id (rule 7: a tree keeps
    # its look when other trees come or go).
    key = np.array(
        [int(hashlib.sha256(p[0].encode("utf-8")).hexdigest()[:15], 16) for p in points],
        dtype=np.int64,
    )
    kind = np.zeros(len(points), dtype=np.int64)
    scale = np.ones(len(points))
    dropped_kind = 0
    for rule_name in ("hedgerow", "orchard"):
        rule = biome.trees.get(rule_name)
        sel = which_rule == rule_name
        if rule is None or not sel.any():
            ok[sel] = False
            continue
        pairs = [(kinds.index(k), w) for k, w in rule.kinds if k in kinds and w > 0]
        if not pairs:
            dropped_kind += int(sel.sum())
            ok[sel] = False
            continue
        weights = np.array([w for _, w in pairs], dtype=np.float64)
        bounds = np.cumsum(weights) / weights.sum()
        pick = hash01(f"field/{rule_name}/kind", key[sel], key[sel] * 0, key[sel] * 0)
        idx = np.minimum(np.searchsorted(bounds, pick, side="right"), len(pairs) - 1)
        kind[sel] = np.array([k for k, _ in pairs], dtype=np.int64)[idx]
        lo, hi = rule.scale
        scale[sel] = lo + (hi - lo) * hash01(
            f"field/{rule_name}/scale", key[sel], key[sel] * 0, key[sel] * 0
        )
    keep = np.flatnonzero(ok)
    if not len(keep):
        return stands, "field trees: none placed"
    x, y, k = xs[keep], ys[keep], key[keep]
    z0 = k * 0
    variants = style.stand.variants
    variant = np.minimum(
        (hash01("field/variant", k, z0, z0) * variants).astype(np.int64), variants - 1
    )
    heading = 2 * np.pi * hash01("field/heading", k, z0, z0)
    lean = np.radians(style.stand.lean_deg) * hash01("field/lean", k, z0, z0) ** 2
    lean_dir = 2 * np.pi * hash01("field/lean_dir", k, z0, z0)
    tone = 1.0 + TONE_SPREAD * (2 * hash01("field/tone", k, z0, z0) - 1)
    seat = ground(x, y)
    for dx, dy in ((0.4, 0), (-0.4, 0), (0, 0.4), (0, -0.4)):
        seat = np.minimum(seat, ground(x + dx, y + dy))
    tile = np.array([tile_index(float(a), float(b)) for a, b in zip(x, y, strict=True)], np.int64)
    n = len(keep)
    trees = Stands(
        x,
        y,
        seat,
        kind[keep],
        variant,
        scale[keep],
        heading,
        lean,
        lean_dir,
        tone,
        np.ones(n, dtype=bool),
        tile,
        hash01("field/rank", k, z0, z0),
        kinds=kinds,
        notes=(f"field trees: {n} (hedgerows and orchards, docs/spikes/57)",),
    )
    trees = trees.select(np.lexsort((k, tile)))
    if not len(stands):
        merged = Stands(
            **{f: getattr(trees, f) for f in _FIELDS},
            kinds=kinds,
            notes=stands.notes + trees.notes,
        )
    else:
        merged = gthicket.merge(stands, trees)
    counts = {
        r: int((which_rule[keep] == r).sum()) for r in ("hedgerow", "orchard") if r in which_rule
    }
    note = (
        f"field trees: {n} built {counts} of {len(points)} points "
        f"({len(points) - n - dropped_kind} too close to a stand tree"
        + (f", {dropped_kind} with no tree kind" if dropped_kind else "")
        + ")"
    )
    return merged, note


_FIELDS = (
    "x",
    "y",
    "z",
    "kind",
    "variant",
    "scale",
    "heading",
    "lean",
    "lean_dir",
    "tone",
    "collide",
    "tile",
    "rank",
)
