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
from saearth.generate import props as gprops
from saearth.generate.kit_fences import fence_structures, merge_structures
from saearth.generate.kit_style import KitStyle, load_kit_style
from saearth.generate.road_edits import deleted_features
from saearth.generate.roads import terrain_height
from saearth.model import coords
from saearth.writers.ipl import IplInst, quaternion_from_heading, write_ipl

COPY_ROLES = frozenset({"fieldfence"})
"""Roles whose stock model may come from an IDE file the slim base drops: the map copies
the model, defines it in an IDE file of its own read before the first IPL line (so its
object.dat row applies). The user's own stock row is kept unchanged, so the piece
behaves as the stock Red County ranch fence (docs/spikes/67)."""
FIELD_FENCE_IDE = "fieldfence.ide"
FIELD_FENCE_COL = "fieldfence.col"
FIELD_FENCE_DISTANCE = 150.0
"""Draw distance of the copied fence pieces (stock: 100 m)."""
KIT_PER_IPL = 1000
"""As the props files: well under the 4096 limit (spike 03)."""
SPACING = 12.5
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
):
    """(plan, space, style, note). The kit's data source is optional: without it only
    the fallback rules run, and the note says so. ``fields``: the farmland's field
    edges (``farmland.FieldEdges``, docs/spikes/57), or None."""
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
    """For field fence models the slim base drops (``KitModelInfo.copy``): the model file
    copied loose into the build folder and its collision into ``fieldfence.col``, both
    from the user's own gta3.img (rule 1), unchanged, and ``fieldfence.ide`` defining it
    at its stock id. Returns the files written (empty when nothing is copied)."""
    from rwfury import Col

    from saearth.catalog.sources import ImgArchive

    kept = stock.kept_model_names(Path(install))
    wanted = sorted(
        {
            (p.model, p.model_id)
            for p in plan.placements
            if p.category == "fieldfence" and p.model.lower() not in kept
        }
    )
    if not wanted:
        return []
    catalog = Catalog.load(Path(library) / "catalog")
    col = Col()
    col.models = []
    lines = ["objs"]
    with ImgArchive(Path(install) / "models" / "gta3.img") as img:
        for name, model_id in wanted:
            rec = catalog.get(name)
            (models / f"{rec['name']}.dff").write_bytes(
                img.read(img.by_name[rec["dff"]["entry"].lower()])
            )
            archive = Col.from_bytes(img.read(img.by_name[rec["col"]["entry"].lower()]))
            entry = next(m for m in archive.models if m.name.lower() == name.lower())
            entry.model_id = 0
            col.models.append(entry)
            lines.append(
                f"{model_id}, {rec['name']}, {rec['txd']}, {FIELD_FENCE_DISTANCE:g}, "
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
    end of the files (docs/spikes/63)."""
    zs = gprops.ground_heights(plan.placements, _ground(heights))
    rows = list(zip(plan.placements, zs, strict=True))
    fence = sorted(
        ((p, z) for p, z in rows if p.category == "fieldfence"),
        key=lambda pz: (-pz[0].value, pz[0].id),
    )
    other = [(p, z) for p, z in rows if p.category != "fieldfence"]
    names = []
    for prefix, part in (("kit", other), ("fieldfence", fence)):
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
    ("kit_industrial_yard", ("pallets", "crates", "drums", "container")),
    ("kit_commercial_back", ("dumpster", "bags")),
    ("kit_farmyard", ("bale",)),
    ("kit_chainlink", ("chainlink",)),
)


def places(plan, space, buildings) -> list[str]:  # type: ignore[no-untyped-def]
    """Teleport places for the in-game check (``name x y ground heading``): for each kind,
    the object with the most of its kind within 60 m, seen from 9 m off towards the
    nearest carriageway; ``kit_fence`` at the longest generated run's middle; and
    ``kit_campus`` at the kit object nearest the middle of the campus-class buildings."""
    from saearth.generate.buildings import rule_class

    out = []

    def view(x: float, y: float, name: str) -> str:
        near = space.carriageway.index.nearest(x, y)
        dx, dy = (near.px - x, near.py - y) if near is not None else (0.0, -1.0)
        n = float(np.hypot(dx, dy)) or 1.0
        sx, sy = x + dx / n * 9.0, y + dy / n * 9.0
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
        out.append(view(best.x, best.y, name))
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
