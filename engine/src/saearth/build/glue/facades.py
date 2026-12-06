"""Facades, building classes and building extras for the real-terrain spike
(``realterrain.py --facades``; docs/spikes/18-facades.md).

Glue between the spike and the engine modules that do the work:

- ``saearth.generate.building_preset``: the regional preset (``data/presets/``);
- ``saearth.generate.building_class``: typing of untyped footprints, street fronts,
  attached rows;
- ``saearth.generate.building_style``: wall set, roof and extras per building;
- ``saearth.generate.facades``: facade and roof textures composed from stock pieces.

Everything taken from the game goes only into the build folder (the map's one TXD,
``saeground.txd``). Throwaway spike code.
"""

from __future__ import annotations

import time
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from saearth.catalog.looks import gather_textures, load_look_table
from saearth.catalog.txdread import decode_rgba
from saearth.generate import building_class as bclass
from saearth.generate import buildings as gbuildings
from saearth.generate._facademesh import needed_keys
from saearth.generate.building_preset import load_building_preset
from saearth.generate.building_style import choose_styles, style_counts
from saearth.generate.building_style import roof_rules as roof_rules
from saearth.generate.facades import build_facade_looks, needed_stock_looks
from saearth.writers.mesh import Material, TriMesh
from saearth.writers.txd import Texture


@dataclass
class Typing:
    preset: object
    buildings: tuple
    fronts: dict
    note: str


@dataclass
class FacadePlan:
    styles: dict
    looks: object
    textures: list = field(default_factory=list)
    note: str = ""


def land_use_areas(prop_raw, frame, extent, preset):
    """Land-use areas from the props fetch (residential, commercial, industrial, ...)."""
    from saearth.generate import props as gprops

    features = gprops.build_prop_features(prop_raw, frame, extent)
    return [
        bclass.LandUseArea(a.id, a.kind, tuple(a.rings))
        for a in features.areas
        if a.kind in preset.landuse
    ]


def storey_caps(preset):  # type: ignore[no-untyped-def]
    """The preset's storey caps per class (``storeys=``; empty for most presets)."""
    from saearth.generate.building_style import storey_caps as caps

    return caps(preset)


def type_buildings(
    building_set, road_graph, areas, preset_name, *, parking=(), shops=(), edited=()
) -> Typing:
    """Classes, street fronts and the shopping centres (``saearth.generate.retail_parks``:
    ``parking`` the car parks' rings, ``shops`` its shop points, ``edited`` the
    footprints whose building value a hand edit set; docs/spikes/99)."""
    from saearth.generate import retail_parks

    t0 = time.time()
    preset = load_building_preset(preset_name)
    fronts = bclass.road_fronts(building_set.buildings, road_graph)
    result = bclass.classify_buildings(
        building_set.buildings,
        preset,
        areas=areas,
        campuses=building_set.campuses,
        fronts=fronts,
    )
    edited_ids = {
        b.id for b in result.buildings if b.id in edited or (b.osm_ref and b.osm_ref in edited)
    }
    parks = retail_parks.find_retail_parks(
        result.buildings,
        preset.retailpark,
        fronts,
        parking=parking,
        shops=shops,
        edited=edited_ids,
    )
    fronts = parks.fronts
    before = {}
    after = {}
    for b0, b1 in zip(building_set.buildings, parks.buildings, strict=True):
        c0 = gbuildings.rule_class(b0)
        c1 = gbuildings.rule_class(b1)
        before[c0] = before.get(c0, 0) + 1
        after[c1] = after.get(c1, 0) + 1
    note = (
        f"building classes ({preset.region}): untyped by rule {result.by_reason}; "
        f"inferred {result.by_class}; classes before {dict(sorted(before.items()))}, "
        f"after {dict(sorted(after.items()))}; {len(fronts)} street fronts, "
        f"{len(areas)} land-use areas; shopping centres {parks.by_reason}, "
        f"{parks.lot_fronts} facing their car park ({len(shops)} shop points, "
        f"{len(parking)} car parks); {time.time() - t0:.1f} s"
    )
    return Typing(preset, parks.buildings, fronts, note)


def plan_facades(
    install, typing: Typing, roofed, style_hook=None, looks=None, ground=None
) -> FacadePlan:
    """``ground``: (real heights over the sea, grid spacing, grid origin) for the
    preset's hill and mountain look (``upland``, docs/spikes/100); None: lowland only."""
    t0 = time.time()
    preset = typing.preset
    groups = bclass.attached_groups(roofed)
    upland: frozenset[str] = frozenset()
    if preset.upland is not None and ground is not None:
        from saearth.generate.building_style import upland_buildings
        from saearth.generate.roads import terrain_height

        heights, spacing, origin = ground

        def at(x, y):  # type: ignore[no-untyped-def]
            return terrain_height(heights, spacing, origin, x, y)

        upland = upland_buildings(roofed, preset.upland, at)
    styles = choose_styles(roofed, preset, typing.fronts, groups, upland)
    if style_hook is not None:
        # Business fronts on the service picks (docs/spikes/26-businesses-and-signs.md).
        styles = style_hook(styles)
    if looks:
        # Looks chosen by hand win (building edits, docs/spikes/60).
        from saearth.generate.building_style import apply_look_overrides

        styles = apply_look_overrides(styles, looks, preset)
    by_id = {b.id: b for b in roofed}
    keys = needed_keys(by_id, styles, {b.id: gbuildings.ground_band_m(b) for b in roofed})
    table = load_look_table()
    want = needed_stock_looks(preset, keys)
    stock, problems = gather_textures(Path(install), table, want)
    missing = sorted(want - set(stock))
    if missing:
        raise SystemExit(f"stock textures missing for building looks {missing}: {problems}")
    images = {look: decode_rgba(stock[look], 0) for look in sorted(want)}
    looks, ftex = build_facade_looks(preset, table, images, keys)
    textures = []
    composed = 0
    for t in ftex:
        if t.look is not None:
            textures.append(stock[t.look].renamed(t.name))
        else:
            img = t.rgba
            textures.append(Texture(t.name, img.shape[1], img.shape[0], img.tobytes()))
            composed += 1
    sizes = Counter(groups.values())
    rows = sum(1 for n in sizes.values() if n > 1)
    counts = style_counts(styles)
    note = (
        f"facades: {len(keys)} looks, {len(textures)} textures ({composed} composed, "
        f"{len(textures) - composed} stock: "
        + ", ".join(sorted(f"{lk}={table[lk].texture}" for lk in want))
        + f"); {rows} attached rows; by facade {counts['facade']}; roofs {counts['roof']}; "
        f"fronts {counts['front']}; extras {counts['extras']}"
        + (
            f"; {len(upland)} of {len(roofed)} buildings in the hills and mountains "
            f"(over {preset.upland.above_m:.0f} m on slopes of {preset.upland.slope_deg:.0f} "
            "degrees and more)"
            if preset.upland is not None
            else ""
        )
        + (f"; problems {problems}" if problems else "")
        + f"; {time.time() - t0:.1f} s"
    )
    return FacadePlan(styles, looks, textures, note)


def building_part(tile_mesh, shift, meshes, looks) -> TriMesh:
    """A textured building tile mesh shifted to the tile origin: one material per look
    key used, colours as they are (already at game brightness)."""
    fields = tile_mesh.trimesh_fields(shift)
    faces = [int(i) for i in tile_mesh.face_looks]
    used = sorted(set(faces))
    remap = {old: new for new, old in enumerate(used)}
    names = meshes.look_names
    return TriMesh(
        positions=fields["positions"],
        triangles=fields["triangles"],
        uvs=fields["uvs"],
        colors=fields["colors"],
        materials=[Material(texture=looks[names[i]].texture) for i in used],
        face_materials=[remap[i] for i in faces],
    )


# --------------------------------------------------------------------------------------
# Stock stand-ins (saearth.generate.standins)
# --------------------------------------------------------------------------------------


def plan_standins(
    library, install, typing: Typing, roofed, heights=None, spacing=None, origin=None
):
    """Stand-ins for the preset's standin classes, with the catalogue's model sizes.
    With ``heights`` (the grid as graded so far, ``spacing``, ``origin``) a model is not
    used where the ground under it is too steep for a level pad (docs/spikes/54)."""
    from saearth.catalog.build import ensure_index
    from saearth.catalog.index import Catalog
    from saearth.catalog.query import model_dimensions
    from saearth.generate.standins import choose_standins

    preset = typing.preset
    catalog_dir = Path(library) / "catalog"
    ensure_index(Path(install), catalog_dir)
    cat = Catalog.load(catalog_dir)
    names = sorted({m for r in preset.standins for m in r.models})
    dims = {}
    for name in names:
        rec = cat.get(name.lower())
        d = model_dimensions(rec) if rec is not None else None
        if d is not None:
            dims[name] = d
    classes = {b.id: gbuildings.rule_class(b) for b in roofed}
    fronts = {k: f.direction for k, f in typing.fronts.items()}
    ground = standin_ground_check(heights, spacing, origin, cat) if heights is not None else None
    plan = choose_standins(roofed, classes, preset.standins, dims, fronts, ground=ground)
    return plan, dims, cat


def _grid_spec(heights, spacing, origin):
    from saearth.generate._roadgrade import GridSpec

    rows, cols = heights.shape
    return GridSpec(float(spacing), float(origin[0]), float(origin[1]), rows, cols)


def standin_ground_check(heights, spacing, origin, cat):
    """``ground(model, x, y, heading)`` for ``choose_standins`` and ``place_exteriors``:
    the reason a stock model's footprint there is too steep for a level pad, or None."""
    from saearth.catalog.query import model_dimensions
    from saearth.generate import standin_pad

    spec = _grid_spec(heights, spacing, origin)

    def ground(model, x, y, heading):
        rec = cat.get(model.lower())
        d = model_dimensions(rec) if rec is not None else None
        if d is None:
            return None
        return standin_pad.slope_reason(standin_pad.footprint_ring(x, y, heading, d), heights, spec)

    return ground


def standin_rings(plan, cat):
    """Each placement's model footprint (building ID -> counter-clockwise ring)."""
    from saearth.catalog.query import model_dimensions
    from saearth.generate import standin_pad

    out = {}
    for p in plan.placements:
        rec = cat.get(p.model.lower())
        d = model_dimensions(rec) if rec is not None else None
        if d is not None:
            out[p.building_id] = standin_pad.footprint_ring(p.x, p.y, p.heading_deg, d)
    return out


def flatten_for_standins(real, plan, roofed, road_graph, spacing, origin, cat=None):
    """A level pad under each stand-in (``saearth.generate.standin_pad.level_pads``):
    the grid nodes of every terrain cell its model footprint touches are set to the
    middle of the ground's range under it, cut and filled, in place; nodes within about
    6 m of a carriageway are left alone (the roads are already draped; the skirt of
    ``build_building_meshes(skirts=)`` covers what is left). Footprints without a
    catalogue record fall back to the building's oriented rectangle. Returns (floors
    by building ID, a note)."""
    import numpy as np

    from saearth.generate import standin_pad
    from saearth.generate._buildgeom import oriented_rectangle, rectangle_ring

    by_id = {b.id: b for b in roofed}
    lanes = gbuildings._carriageways(road_graph)
    spec = _grid_spec(real, spacing, origin)
    model_rings = standin_rings(plan, cat) if cat is not None else {}
    rings = []
    for p in plan.placements:
        ring = model_rings.get(p.building_id)
        if ring is None:
            ring = rectangle_ring(*oriented_rectangle(by_id[p.building_id].outer))
        rings.append((p.building_id, np.asarray(ring, dtype=np.float64)))

    wide = (lanes[0], lanes[1], lanes[2] + 5.5)

    def keep(points):
        return np.array(
            [gbuildings.off_carriageways(q[None, :], wide).shape[0] == 0 for q in points],
            dtype=bool,
        )

    pads = standin_pad.level_pads(real, spec, rings, keep)
    note = (
        f"{pads.changed} ground nodes levelled on pads (cut up to {pads.max_cut_m:.2f} m, "
        f"fill up to {pads.max_fill_m:.2f} m, {sum(pads.kept.values())} pad nodes left "
        "by a carriageway)"
    )
    return dict(pads.floors), note


def write_standins(plan, cat, install, models, col, first_id, floors, datum):
    """IDE lines, loose model files, collision entries and placements for the stand-ins.
    Model files and collision come from the user's own gta3.img into the build folder
    only (rule 1)."""
    from rwfury import Col

    from saearth.catalog.query import model_dimensions
    from saearth.catalog.sources import ImgArchive
    from saearth.writers.ipl import IplInst, quaternion_from_heading

    ide_lines = []
    insts = []
    ids = {}
    with ImgArchive(Path(install) / "models" / "gta3.img") as img:
        for k, model in enumerate(sorted({p.model for p in plan.placements})):
            rec = cat.get(model.lower())
            mid = first_id + k
            ids[model] = (mid, rec)
            dff = img.read(img.by_name[rec["dff"]["entry"].lower()])
            (models / f"{rec['name']}.dff").write_bytes(dff)
            archive = Col.from_bytes(img.read(img.by_name[rec["col"]["entry"].lower()]))
            entry = next(m for m in archive.models if m.name.lower() == model.lower())
            entry.model_id = 0
            col.models.append(entry)
            ide_lines.append(
                # The tile's draw distance: the extrusion is gone from the tile, so the
                # model must show as far as the tile does (stock values can be 100 m).
                f"{mid}, {rec['name']}, {rec['txd']}, "
                f"{max(float(rec['draw_distance']), 299.0):g}, "
                f"{int(rec.get('flags') or 0)}"
            )
    for p in plan.placements:
        mid, rec = ids[p.model]
        ground_z = float(model_dimensions(rec)["ground_z"])
        z = floors[p.building_id] - datum - ground_z
        insts.append(
            IplInst(mid, rec["name"], 0, p.x, p.y, z, *quaternion_from_heading(p.heading_deg))
        )
    return ide_lines, insts
