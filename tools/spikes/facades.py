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


def type_buildings(building_set, road_graph, areas, preset_name) -> Typing:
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
    before = {}
    after = {}
    for b0, b1 in zip(building_set.buildings, result.buildings, strict=True):
        c0 = gbuildings.rule_class(b0)
        c1 = gbuildings.rule_class(b1)
        before[c0] = before.get(c0, 0) + 1
        after[c1] = after.get(c1, 0) + 1
    note = (
        f"building classes ({preset.region}): untyped by rule {result.by_reason}; "
        f"inferred {result.by_class}; classes before {dict(sorted(before.items()))}, "
        f"after {dict(sorted(after.items()))}; {len(fronts)} street fronts, "
        f"{len(areas)} land-use areas; {time.time() - t0:.1f} s"
    )
    return Typing(preset, result.buildings, fronts, note)


def plan_facades(install, typing: Typing, roofed) -> FacadePlan:
    t0 = time.time()
    preset = typing.preset
    groups = bclass.attached_groups(roofed)
    styles = choose_styles(roofed, preset, typing.fronts, groups)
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


def plan_standins(library, install, typing: Typing, roofed):
    """Stand-ins for the preset's standin classes, with the catalogue's model sizes."""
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
    plan = choose_standins(roofed, classes, preset.standins, dims, fronts)
    return plan, dims, cat


def flatten_for_standins(real, plan, roofed, road_graph, spacing, origin, margin=1.5):
    """Grid nodes under each stand-in's footprint (oriented rectangle plus margin)
    raised to the highest ground under it, so the stock model stands level; nodes
    within about 6 m of a carriageway are left alone (the roads are already draped).
    Returns (floors by building ID, nodes changed)."""
    import numpy as np
    from saearth.generate._buildgeom import ground_extremes, oriented_rectangle
    from saearth.generate._roadgrade import GridSpec

    by_id = {b.id: b for b in roofed}
    lanes = gbuildings._carriageways(road_graph)
    rows, cols = real.shape
    spec = GridSpec(spacing, origin[0], origin[1], rows, cols)
    floors = {}
    changed = 0
    for p in plan.placements:
        b = by_id[p.building_id]
        centre, axis, half_l, half_w = oriented_rectangle(b.outer)
        perp = np.array([-axis[1], axis[0]])
        corners = np.array(
            [
                centre - half_l * axis - half_w * perp,
                centre + half_l * axis - half_w * perp,
                centre + half_l * axis + half_w * perp,
                centre - half_l * axis + half_w * perp,
            ]
        )
        _, g_max = ground_extremes((corners,), real, spec)
        floors[p.building_id] = float(g_max)
        reach = half_l + half_w + margin
        c0 = max(int(np.floor((centre[0] - reach - origin[0]) / spacing)), 0)
        c1 = min(int(np.ceil((centre[0] + reach - origin[0]) / spacing)), cols - 1)
        r0 = max(int(np.floor((centre[1] - reach - origin[1]) / spacing)), 0)
        r1 = min(int(np.ceil((centre[1] + reach - origin[1]) / spacing)), rows - 1)
        for r in range(r0, r1 + 1):
            for c in range(c0, c1 + 1):
                q = np.array([origin[0] + c * spacing, origin[1] + r * spacing])
                rel = q - centre
                if abs(rel @ axis) > half_l + margin or abs(rel @ perp) > half_w + margin:
                    continue
                off = gbuildings.off_carriageways(q[None, :], (lanes[0], lanes[1], lanes[2] + 5.5))
                if off.shape[0] == 0:
                    continue
                if real[r, c] < g_max:
                    real[r, c] = g_max
                    changed += 1
    return floors, changed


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


def style_views(plan: FacadePlan, building_set, segs, ground) -> list[str]:
    """Views of extras that only a textured build has (so no before picture): a
    loading dock, a house with a porch close to its street, a parapet block from
    above. Picked from the styles, first by ID."""
    import looks

    by_id = {b.id: b for b in building_set.buildings}
    out = []
    docks = sorted(k for k, s in plan.styles.items() if s.dock)
    if docks:
        b = by_id[docks[0]]
        out += looks._street_and_air("bld_dock", segs, *b.centroid, ground, back=35, air=50)
    porches = sorted(
        (s.setback_m, k) for k, s in plan.styles.items() if s.porch and s.setback_m is not None
    )
    if porches:
        b = by_id[porches[len(porches) // 2][1]]
        out += looks._street_and_air("bld_porch", segs, *b.centroid, ground, back=14, air=25)
    parapets = sorted(
        (-by_id[k].area_m2, k)
        for k, s in plan.styles.items()
        if s.parapet_m > 0 and s.front_kind == "shop"
    )
    if parapets:
        b = by_id[parapets[0][1]]
        out += looks._street_and_air("bld_parapet", segs, *b.centroid, ground, back=25, air=35)
    return out
