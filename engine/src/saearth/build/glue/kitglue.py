"""The lived-in kit in the map build (docs/spikes/33-lived-in-kit.md): the kit style and
models checked against the user's install, the kit plan on the map's layers, its
placement files, the fence geometry for the streetscape models, and the offline measure.

The generator (``saearth.generate.kit``) writes no file; this module is the writer side
(``kit00.ipl`` ...: stock models only, defined by the kept IDE files, so no IDE lines and
no copy entries).
"""

from __future__ import annotations

import dataclasses
import time
from pathlib import Path
from typing import Any

import numpy as np

from saearth.build import cached
from saearth.build.glue import stock
from saearth.catalog.build import ensure_index
from saearth.catalog.index import Catalog
from saearth.generate import kit as gkit
from saearth.generate import kit_space as gspace
from saearth.generate import power as gpower
from saearth.generate import props as gprops
from saearth.generate.kit_fences import fence_structures, merge_structures
from saearth.generate.kit_style import KitStyle, load_kit_style
from saearth.generate.road_edits import deleted_features
from saearth.generate.roads import terrain_height
from saearth.model import coords
from saearth.writers.ipl import IplInst, quaternion_from_heading, write_ipl

COPY_ROLES = frozenset({"fieldfence", "pylon", "substation", "gravestone", "graveplot"})
"""Roles whose stock model may come from an IDE file the slim base drops: the map copies
the model, defines it in an IDE file of its own read before the first IPL line (so its
object.dat row applies). The user's own stock row is kept unchanged, so the piece
behaves as the stock Red County ranch fence (docs/spikes/67); the lattice pylon and the
substation pieces of the power lines likewise (docs/spikes/76), and the gravestones of
the cemetery fill (docs/spikes/103)."""
FIELD_FENCE_IDE = "fieldfence.ide"
FIELD_FENCE_COL = "fieldfence.col"
FIELD_FENCE_DISTANCE = 150.0
"""Draw distance of the copied fence pieces (stock: 100 m)."""
KIT_PER_IPL = 1000
"""As the props files: well under the 4096 limit (spike 03)."""
SPACING = 12.5
ORIGIN = (-coords.CORE_HALF_M, -coords.CORE_HALF_M)
"""Node (0, 0) of the terrain grid."""
KIT_RULES = frozenset(
    {
        "mapped",
        "poles",
        "bins",
        "clutter",
        "farm",
        "fences",
        "lots",
        "fields",
        "power",
        "cemetery",
        "carts",
    }
)
LAND_KINDS = ("industrial", "commercial", "retail")


def kit_models(
    style: KitStyle, install: Path, catalog: Catalog
) -> tuple[dict[str, tuple[gkit.KitModelInfo, ...]], list[str]]:
    """Role -> the style's models that pass the install check: named in an IDE file the
    slim base keeps, the same id there, a collision entry and bounds. Whether a model
    is dynamic (an ``object.dat`` entry) is read from the install."""
    kept = stock.kept_model_names(install)
    dyn = stock.object_dat_names(install)
    out: dict[str, list[gkit.KitModelInfo]] = {}
    notes: list[str] = []
    for m in style.models:
        rec = catalog.get(m.name)
        lower = m.name.lower()
        why = None
        if rec is None:
            why = "not in the install's catalogue"
        elif int(rec["id"]) != m.model_id:
            why = f"id {rec['id']} in the install, {m.model_id} in the kit file"
        elif lower not in kept and m.role not in COPY_ROLES:
            why = "not defined by a kept IDE file"
        elif not rec.get("col") or not (rec.get("dff") or {}).get("bbox"):
            why = "no collision or bounds"
        if why is not None:
            notes.append(f"kit model {m.name} ({m.role}) skipped: {why}")
            continue
        x0, y0, z0, x1, y1, z1 = (float(v) for v in rec["dff"]["bbox"])
        fp = rec.get("footprint") or {}
        out.setdefault(m.role, []).append(
            gkit.KitModelInfo(
                role=m.role,
                name=str(rec["name"]),
                model_id=int(rec["id"]),
                facing=m.facing,
                box=(-m.base_m, -m.base_m, m.base_m, m.base_m)
                if m.base_m > 0
                else (x0, y0, x1, y1),
                base_z=float(fp.get("z_min", z0)),
                height=z1 - z0,
                dynamic=lower in dyn,
                draw_distance=float(rec.get("draw_distance") or 0.0),
                axis=m.axis,
                length_m=m.length_m,
                copy=lower not in kept,
                weight=m.weight,
                sink_m=m.sink_m,
                distance=m.distance_m,
            )
        )
    return {
        k: tuple(sorted(v, key=lambda q: q.name.lower())) for k, v in sorted(out.items())
    }, notes


def _ground(real):  # type: ignore[no-untyped-def]
    origin = (-coords.CORE_HALF_M, -coords.CORE_HALF_M)
    half = coords.CORE_HALF_M

    def ground(x, y):  # type: ignore[no-untyped-def]
        return terrain_height(
            real, SPACING, origin, np.clip(x, -half, half), np.clip(y, -half, half)
        )

    return ground


def _grow_cells(cells):  # type: ignore[no-untyped-def]
    """The cells and every cell beside them (8 neighbours)."""
    out = np.asarray(cells, dtype=bool).copy()
    src = out.copy()
    out[1:, :] |= src[:-1, :]
    out[:-1, :] |= src[1:, :]
    grown = out.copy()
    out[:, 1:] |= grown[:, :-1]
    out[:, :-1] |= grown[:, 1:]
    return out


def build(  # type: ignore[no-untyped-def]
    frame,
    extent,
    library,
    install,
    preset,
    road_graph,
    building_set,
    fronts,
    water_bodies,
    real,
    *,
    keep_out=(),
    scape=None,
    prop_plan=None,
    prop_features=None,
    parking_plan=None,
    edits=(),
    fields=None,
    power=True,
    keep_cells=None,
    road_surface=None,
):
    """(plan, space, style, note). ``road_surface``: a sampler of the drawn road
    surface, which the kit and the road signs keep off as off the carriageways. The
    kit's data source is optional: without it only
    the fallback rules run, and the note says so. ``fields``: the farmland's field
    edges (``farmland.FieldEdges``, docs/spikes/57), or None. ``power``: the mapped
    power lines' supports (rule ``power``, docs/spikes/76)."""
    t0 = time.perf_counter()
    style = load_kit_style(preset)
    cache = Path(library) / "cache"
    features = None
    data_note = ""
    try:
        raw = cached.kit_data(cache, frame, extent).raw
        features = gkit.build_kit_features(raw, frame, extent)
    except Exception as exc:  # the source is not downloaded: fallback rules only
        data_note = f"; no kit map data ({exc}); fallback rules only"
    catalog_dir = Path(library) / "catalog"
    ensure_index(Path(install), catalog_dir)
    models, model_notes = kit_models(style, Path(install), Catalog.load(catalog_dir))
    k = style.rules.get("keepout", {})
    margins = gspace.KitMargins(**{key: float(v) for key, v in k.items()})
    objects: list[tuple[float, float, float]] = []
    if prop_plan is not None:
        for p in prop_plan.placements:
            r = gprops.CLEARANCE_M.get(p.category, 0.6)
            objects.append((p.x, p.y, 0.5 if p.category in ("tree", "bush") else r * 0.5))
    if parking_plan is not None:
        for g in parking_plan.generators:
            objects.append((g.x, g.y, float(g.radius)))
    buildings = building_set.buildings if building_set is not None else ()
    if fronts is None:
        from saearth.generate.building_class import road_fronts

        fronts = road_fronts(buildings, road_graph)
    space = gspace.KitSpace.build(
        graph=road_graph,
        buildings=buildings,
        water=water_bodies,
        extent=extent,
        margins=margins,
        keep_edges=tuple(keep_out),
        walk_lines=tuple(scape.walk_lines) if scape is not None else (),
        objects=objects,
        sidewalk_lines=tuple(getattr(scape, "sidewalk_lines", ())) if scape is not None else (),
        # Creek and channel beds and banks (docs/spikes/110), as trees keep off them.
        # The look of a bed blends over one cell beside it: kept clear too.
        extra=(
            (gspace.CellLayer("bed", _grow_cells(keep_cells), ORIGIN, SPACING),)
            if keep_cells is not None
            else ()
        )
        + ((gspace.SurfaceLayer("carriageway", road_surface),) if road_surface is not None else ()),
    )
    land = []
    skip_land = []
    skip_kinds = tuple(sorted(style.words("poles", "skip_land")))
    if prop_features is not None:
        for area in prop_features.areas_of(*LAND_KINDS):
            land += list(area.rings)
        if skip_kinds:
            for area in prop_features.areas_of(*skip_kinds):
                skip_land += list(area.rings)
    plan = gkit.decide_kit(
        style,
        models,
        space,
        features=features,
        graph=road_graph,
        buildings=buildings,
        fronts=fronts or {},
        land_rings=land,
        pole_skip_rings=skip_land,
        ground=_ground(real),
        deleted=deleted_features(edits, gkit.KIT_LAYER),
        fields=fields,
        rules=KIT_RULES if power else KIT_RULES - {"power"},
        cemeteries=prop_features.areas_of("cemetery") if prop_features is not None else (),
        parks=prop_features.areas_of("park") if prop_features is not None else (),
    )
    # Later stages (road signs) keep off the kit's fences as well as its objects.
    space.extra = (*space.extra, gkit.fence_keep_layer(plan))
    dyn = sum(p.dynamic for p in plan.placements)
    caps = plan.caps
    note = (
        f"kit: {len(plan.placements)} objects {plan.counts()} ({dyn} with object.dat entries), "
        f"{len(plan.runs)} fence runs {plan.fence_m:.0f} m (back-lot fallback "
        f"{sum(1 for r in plan.runs if r.id.startswith('kit/lots/'))} runs "
        f"{sum(r.length_m for r in plan.runs if r.id.startswith('kit/lots/')):.0f} m); "
        f"before budget {dict(plan.before)}; "
        f"caps: {caps['total']:.0f} kit objects ({caps['built_tiles']:.0f} built-up tiles, "
        f"{caps['built_km2']:.2f} km2), {caps['per_tile']:.0f} per tile, {caps['poles']:.0f} "
        f"poles, {caps['dynamic']:.0f} dynamic, {caps['fence_pieces']:.0f} fence pieces, "
        f"{caps['fence_m']:.0f} m fence; models {dict(_models_used(plan))}; not placed "
        f"{dict(plan.rejected)}; map data {dict(plan.data)}"
        + data_note
        + ("; " + "; ".join(model_notes) if model_notes else "")
        + ("; " + "; ".join(plan.notes) if plan.notes else "")
        + _field_note(plan)
        + f"; {time.perf_counter() - t0:.1f} s"
    )
    return plan, space, style, note


def _field_note(plan) -> str:  # type: ignore[no-untyped-def]
    """Farmland's share of the kit (docs/spikes/57), empty when there is none."""
    runs = [r for r in plan.runs if r.id.startswith("kit/fields/")]
    if not runs and not plan.field_trees:
        return ""
    by: dict[str, list[float]] = {}
    for r in runs:
        k = by.setdefault(f"{r.kind}:{r.look}", [0, 0.0])
        k[0] += 1
        k[1] += r.length_m
    trees: dict[str, int] = {}
    for t in plan.field_trees:
        trees[t[1]] = trees.get(t[1], 0) + 1
    return (
        "; farmland: "
        + ", ".join(f"{k} {int(v[0])} runs {v[1]:.0f} m" for k, v in sorted(by.items()))
        + f"; field trees {dict(sorted(trees.items()))} (cap {plan.caps['field_m']:.0f} m, "
        f"{plan.caps['field_trees']:.0f} trees)"
    )


def write_copies(plan, library, install, maps: Path, models: Path) -> list[str]:  # type: ignore[no-untyped-def]
    """For the copy roles' models the slim base drops (``KitModelInfo.copy``: the field
    fence, the pylon): the model file copied loose into the build folder and its
    collision into ``fieldfence.col``, both from the user's own gta3.img (rule 1),
    unchanged, and ``fieldfence.ide`` defining it at its stock id (the field fence at
    ``FIELD_FENCE_DISTANCE``, the others at their stock draw distance). Returns the
    files written (empty when nothing is copied). A model whose table line names a draw
    distance (``KitPlan.distances``) is defined with it."""
    from rwfury import Col

    from saearth.catalog.sources import ImgArchive

    kept = stock.kept_model_names(Path(install))
    wanted = sorted(
        {
            (p.model, p.model_id, p.category)
            for p in plan.placements
            if p.category in COPY_ROLES and p.model.lower() not in kept
        }
    )
    if not wanted:
        return []
    catalog = Catalog.load(Path(library) / "catalog")
    col = Col()
    col.models = []
    lines = ["objs"]
    with ImgArchive(Path(install) / "models" / "gta3.img") as img:
        for name, model_id, role in wanted:
            rec = catalog.get(name)
            (models / f"{rec['name']}.dff").write_bytes(
                img.read(img.by_name[rec["dff"]["entry"].lower()])
            )
            archive = Col.from_bytes(img.read(img.by_name[rec["col"]["entry"].lower()]))
            entry = next(m for m in archive.models if m.name.lower() == name.lower())
            entry.model_id = 0
            col.models.append(entry)
            distance = (
                FIELD_FENCE_DISTANCE
                if role == "fieldfence"
                else float(
                    plan.distances.get(name) or rec.get("draw_distance") or FIELD_FENCE_DISTANCE
                )
            )
            lines.append(
                f"{model_id}, {rec['name']}, {rec['txd']}, {distance:g}, "
                f"{int(rec.get('flags') or 0)}"
            )
    lines.append("end")
    (maps / FIELD_FENCE_IDE).write_text("\n".join(lines) + "\n", encoding="ascii", newline="\n")
    (maps / FIELD_FENCE_COL).write_bytes(col.to_bytes())
    return [FIELD_FENCE_IDE, FIELD_FENCE_COL]


def _models_used(plan) -> list[tuple[str, int]]:  # type: ignore[no-untyped-def]
    used: dict[str, int] = {}
    for p in plan.placements:
        used[p.model] = used.get(p.model, 0) + 1
    return sorted(used.items(), key=lambda kv: (-kv[1], kv[0]))


def fences(plan, style, real, scape):  # type: ignore[no-untyped-def]
    """(scape with the fence geometry merged into its structures, note). Without a
    streetscape the generated fences are left out (noted)."""
    if not plan.runs:
        return scape, "kit fences: no generated runs"
    if scape is None:
        return scape, f"kit fences: {len(plan.runs)} runs left out (no streetscape models)"
    roles = ("wood", "wall", "stone", "concrete", "hedge", "rails")
    looks = {r: style.text("fences", r) for r in roles if style.text("fences", r)}
    turned = frozenset(style.words("fences", "turned"))
    built = fence_structures(plan.runs, looks, _ground(real), turned)
    merged = merge_structures(scape.structures, built)
    note = (
        f"kit fences: {len(plan.runs)} runs, {plan.fence_m:.0f} m, {built.triangles} render + "
        f"{built.collision_triangles} collision triangles in {len(built.tiles)} tiles"
    )
    return dataclasses.replace(scape, structures=merged), note


def for_stands(prop_plan, plan):  # type: ignore[no-untyped-def]
    """The prop plan with the kit's objects added, for the stands' clearance test."""
    if prop_plan is None or plan is None:
        return prop_plan
    return dataclasses.replace(prop_plan, placements=prop_plan.placements + plan.placements)


def write(plan, heights, maps: Path) -> list[str]:
    """``kit00.ipl`` ...: the kit's stock-model placements on the final ground. Field
    fence pieces go to ``fieldfence00.ipl`` ... of their own, nearest roads, tracks and
    farm buildings first, so the pool guard (``build.poolguard``) thins them from the far
    end of the files (docs/spikes/63). Pylons and the supports that carry a wire go to
    ``power00.ipl`` ..., which the pool guard never thins (the wires are drawn into the
    tiles: a thinned pole would leave them hanging, docs/spikes/76). Gravestones go to
    ``graves00.ipl`` ..., every cemetery's first stones first, so the pool guard takes the
    last of each cemetery when the map is over the game's limit (docs/spikes/103)."""
    zs = gprops.ground_heights(plan.placements, _ground(heights))
    rows = list(zip(plan.placements, zs, strict=True))
    fence = sorted(
        ((p, z) for p, z in rows if p.category == "fieldfence"),
        key=lambda pz: (-pz[0].value, pz[0].id),
    )
    graves = sorted(
        ((p, z) for p, z in rows if p.category in gkit.GRAVE_ROLES),
        key=lambda pz: (-pz[0].value, pz[0].id),
    )
    power = [(p, z) for p, z in rows if p.category == "pylon" or p.id in plan.keep]
    other = [
        (p, z)
        for p, z in rows
        if p.category not in ("fieldfence", "pylon", *gkit.GRAVE_ROLES) and p.id not in plan.keep
    ]
    names = []
    for prefix, part in (
        ("kit", other),
        ("fieldfence", fence),
        ("graves", graves),
        ("power", power),
    ):
        insts = [
            IplInst(p.model_id, p.model, 0, p.x, p.y, float(z), *quaternion_from_heading(p.heading))
            for p, z in part
        ]
        for k, start in enumerate(range(0, len(insts), KIT_PER_IPL)):
            name = f"{prefix}{k:02d}.ipl"
            write_ipl(insts[start : start + KIT_PER_IPL], maps / name)
            names.append(name)
    return names


def measure_note(plan, space, buildings, water) -> str:  # type: ignore[no-untyped-def]
    """The offline measure: kit objects (their turned plan boxes) and fence runs that
    overlap a keep-out at zero margin, by layer and kind (target: none)."""
    objs: list[tuple[str, str, Any, bool]] = []
    for p in plan.placements:
        box = plan.footprints[p.id]
        pts = gspace.footprint_points(p.x, p.y, p.heading, box, step=0.5)
        tall = p.id in plan.tall
        objs.append((p.id, p.category, pts, tall))
    for r in plan.runs:
        objs.append((r.id, f"fence_{r.kind}", np.asarray(r.points, dtype=np.float64), False))
    rows = gspace.measure(objs, space, buildings, water)
    return (
        f"kit measure: {len(objs)} objects and runs; overlaps at zero margin: "
        + gspace.summarise(rows)
    )


PLACE_KINDS = (
    ("kit_poles", ("pole",)),
    ("kit_pylons", ("pylon",)),
    ("kit_industrial_yard", ("pallets", "crates", "drums", "container")),
    ("kit_commercial_back", ("dumpster", "bags")),
    ("kit_farmyard", ("bale",)),
    ("kit_chainlink", ("chainlink",)),
    ("kit_carts", (gkit.CART_ROLE,)),
)


def places(plan, space, buildings) -> list[str]:  # type: ignore[no-untyped-def]
    """Teleport places for the in-game check (``name x y ground heading``): for each kind,
    the object with the most of its kind within 60 m, seen from 9 m off towards the
    nearest carriageway (a pylon from 45 m); ``kit_wires`` on the carriageway beside a
    wired pole, looking along its wires; ``kit_fence`` at the longest generated run's
    middle; and
    ``kit_campus`` at the kit object nearest the middle of the campus-class buildings."""
    from saearth.generate.buildings import rule_class

    out = []

    def view(x: float, y: float, name: str, off: float = 9.0) -> str:
        near = space.carriageway.index.nearest(x, y)
        dx, dy = (near.px - x, near.py - y) if near is not None else (0.0, -1.0)
        n = float(np.hypot(dx, dy)) or 1.0
        sx, sy = x + dx / n * off, y + dy / n * off
        lo, hi = space.extent
        sx, sy = min(max(sx, lo + 5), hi - 5), min(max(sy, lo + 5), hi - 5)
        heading = float(np.degrees(np.arctan2(-(x - sx), (y - sy))) % 360.0)
        return f"{name} {sx:.1f} {sy:.1f} ground {heading:.0f}"

    for name, kinds in PLACE_KINDS:
        sel = [p for p in plan.placements if p.category in kinds]
        if not sel:
            continue
        xy = np.array([(p.x, p.y) for p in sel])
        counts = [int((np.hypot(*(xy - q).T) < 60.0).sum()) for q in xy]
        best = sel[max(range(len(sel)), key=lambda i: (counts[i], -i))]
        # A pylon is 40 m tall: seen from further off.
        out.append(view(best.x, best.y, name, 45.0 if name == "kit_pylons" else 9.0))
    wired = [p for p in plan.placements if p.category == "pole" and p.id in plan.keep]
    if wired:
        # Street wires: on the carriageway beside the wired pole with the most wired poles
        # within 60 m, looking along its wires (docs/spikes/76).
        xy = np.array([(p.x, p.y) for p in wired])
        counts = [int((np.hypot(*(xy - q).T) < 60.0).sum()) for q in xy]
        best = wired[max(range(len(wired)), key=lambda i: (counts[i], -i))]
        near = space.carriageway.index.nearest(best.x, best.y)
        sx, sy = (near.px, near.py) if near is not None else (best.x, best.y)
        heading = (best.heading - 90.0) % 360.0
        out.append(f"kit_wires {sx:.1f} {sy:.1f} ground {heading:.0f}")
    lots = [r for r in plan.runs if r.id.startswith("kit/lots/")]
    if lots:
        mid = lots[len(lots) // 2].points[0]
        out.append(view(float(mid[0]), float(mid[1]), "kit_backlots"))
    mapped_runs = [r for r in plan.runs if not r.id.startswith("kit/lots/")]
    if mapped_runs:
        run = max(mapped_runs, key=lambda r: (r.length_m, r.id))
        mid = run.points[len(run.points) // 2]
        out.append(view(float(mid[0]), float(mid[1]), "kit_fence"))
    campus = [b.centroid for b in buildings if rule_class(b) in ("university", "school")]
    if campus and plan.placements:
        c = np.mean(np.array(campus), axis=0)
        best = min(plan.placements, key=lambda p: (float(np.hypot(p.x - c[0], p.y - c[1])), p.id))
        out.append(view(best.x, best.y, "kit_campus"))
    return out


# --------------------------------------------------------------------------------------
# Power lines: wires (docs/spikes/76)
# --------------------------------------------------------------------------------------


def wire_style(style: KitStyle) -> gpower.WireStyle:
    """The kit style's ``wires`` lines as a ``WireStyle``."""
    look = style.text("wires", "look", "power_wire")
    attach = {}
    for role in ("pole", "pylon"):
        text = style.text("wires", role)
        if not text:
            continue
        u0, u1 = (float(v) for v in (style.text("wires", f"{role}_u") or "0:1").split(":"))
        attach[role] = gpower.parse_attach(
            text, style.num("wires", f"{role}_width", 1.0), look, u0=u0, u1=u1
        )
    base = gpower.WireStyle(attach={})
    return gpower.WireStyle(
        attach=attach,
        max_span=style.num("wires", "max_span", base.max_span),
        line_span=style.num("wires", "line_span", base.line_span),
        turn=style.num("wires", "turn", base.turn),
        sag=style.num("wires", "sag", base.sag),
        line_sag=style.num("wires", "line_sag", base.line_sag),
        clear=style.num("wires", "clear", base.clear),
        tree_reach=style.num("wires", "tree_reach", base.tree_reach),
        tree_top=style.num("wires", "tree_top", base.tree_top),
        trees=int(style.num("wires", "trees", base.trees)),
    )


WOOD_KINDS = ("wood",)


def wires(  # type: ignore[no-untyped-def]
    plan,
    style,
    real,
    scape,
    structures,
    *,
    buildings=(),
    prop_plan=None,
    prop_features=None,
    road_graph=None,
    edits=(),
):
    """(plan with the wire-carrying supports kept, scape, structures, note). Street
    spans join the streetscape models (drawn as far as the walks), mapped line spans the
    tile's structures (drawn as far as the tile: the pylons are 40 m tall); without
    structures the line spans join the streetscape too, without either they are left
    out (noted). Supports stand at ``gprops.ground_heights`` on ``real``, as
    ``write`` puts them (``heights`` is ``real`` less the datum)."""
    t0 = time.perf_counter()
    wstyle = wire_style(style)
    roles = set(wstyle.attach)
    sel = [p for p in plan.placements if p.category in roles]
    if not sel:
        return plan, scape, structures, "power wires: no poles or pylons"
    ground = _ground(real)
    zs = gprops.ground_heights(sel, ground)
    sups = [
        gpower.Support(p.id, p.category, p.x, p.y, float(z), p.heading)
        for p, z in zip(sel, zs, strict=True)
    ]
    lines = [(ln.id, ln.kind, ln.supports) for ln in plan.power_lines]
    rings = [(b.outer,) for b in buildings]
    blocked = gpower.RingIndex(rings).inside if rings else None
    woods = None
    trees = None
    if prop_features is not None:
        wood_rings = [a.rings for a in prop_features.areas_of(*WOOD_KINDS)]
        if wood_rings:
            woods = gpower.RingIndex(wood_rings).inside
    if prop_plan is not None:
        xy = [(p.x, p.y) for p in prop_plan.placements if p.category == "tree"]
        if xy:
            trees = np.array(xy, dtype=np.float64)
    bridges = []
    if road_graph is not None:
        for e in sorted(road_graph.edges, key=lambda q: q.id):
            if not e.bridge:
                continue
            pts = np.asarray(e.points, dtype=np.float64)
            if pts.shape[0] < 2:
                continue
            if pts.shape[1] >= 3:
                z0, z1 = float(pts[0, 2]), float(pts[-1, 2])
            else:
                g = ground(pts[[0, -1], 0], pts[[0, -1], 1])
                z0, z1 = float(g[0]), float(g[1])
            bridges.append((pts[:, :2], z0, z1))
    wplan = gpower.plan_wires(
        sups,
        lines,
        wstyle,
        ground=ground,
        blocked=blocked,
        woods=woods,
        bridges=bridges,
        trees=trees,
        deleted=deleted_features(edits, gkit.KIT_LAYER),
    )
    street, s_counts = gpower.wire_structures(wplan, wstyle, frozenset({"street"}))
    line, l_counts = gpower.wire_structures(wplan, wstyle, frozenset({"line"}))
    where = []
    if scape is not None:
        scape = dataclasses.replace(scape, structures=merge_structures(scape.structures, street))
        where.append(f"street spans in {s_counts['tiles']} streetscape tiles")
    elif street.tiles:
        where.append("street spans left out (no streetscape models)")
    if structures is not None:
        structures = merge_structures(structures, line)
        where.append(f"line spans in {l_counts['tiles']} tiles")
    elif scape is not None:
        scape = dataclasses.replace(scape, structures=merge_structures(scape.structures, line))
        where.append(f"line spans in {l_counts['tiles']} streetscape tiles (no structures)")
    elif line.tiles:
        where.append("line spans left out (no structures)")
    plan = dataclasses.replace(plan, keep=plan.keep | wplan.carried)
    tris = {**s_counts, **l_counts}
    tris.pop("tiles", None)
    note = (
        f"power wires: spans {wplan.counts()}, {len(wplan.carried)} supports carry a wire, "
        f"render triangles {dict(sorted(tris.items()))} (no collision); "
        f"not strung {dict(wplan.skipped)}; "
        + ", ".join(where)
        + f"; {time.perf_counter() - t0:.1f} s"
    )
    return plan, scape, structures, note
