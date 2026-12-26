"""The built ground of a part of a map as a 3D file, for making models that fit it
(decision 0017): the user's own building model must meet the ground the build made,
and a 3D program can only show that ground if the tool hands it over.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import numpy as np

from saearth.api.registry import (
    INVALID_INPUT,
    NOT_FOUND,
    EngineContext,
    EngineError,
    engine_function,
)

MAX_BOX_M = 1000.0
MARGIN_M = 60.0
"""Own choice: the ground round a building named to export_ground_model reaches this far
past its outline by default (its walks, stairs and the street in front)."""
BUILDING_SURFACE = 0
"""The surface the generated buildings collide with (``surfaces.Surface.BUILDING``):
their walls and roofs are in the build's ground file but are not ground."""
_INST = re.compile(r"^\d+, (sae_[ts]\d+), 0, ([-\d.eE]+), ([-\d.eE]+), ([-\d.eE]+),")

_COLOURS = {
    "grass": (96, 132, 70),
    "road": (70, 70, 74),
    "paved": (150, 150, 146),
    "stairs": (190, 186, 170),
    "water": (60, 100, 150),
}


def _colour(name: str) -> tuple[int, int, int]:
    low = name.lower()
    if "stair" in low:
        return _COLOURS["stairs"]
    if "tarmac" in low or "road" in low:
        return _COLOURS["road"]
    if "pave" in low or "concrete" in low or "kerb" in low:
        return _COLOURS["paved"]
    if "water" in low:
        return _COLOURS["water"]
    if "grass" in low:
        return _COLOURS["grass"]
    return (150, 135, 105)


def _built_ground(entry: Any) -> list[tuple[str, np.ndarray, np.ndarray]]:
    """(model name, world triangles (m, 3, 3), surface ids) of the build's ground."""
    from saearth.build.runner import out_dir
    from saearth.build.terrain import MAP_DIR
    from saearth.catalog.colread import ColError, read_col_meshes

    maps = out_dir(entry) / MAP_DIR
    col = maps / "terrain.col"
    if not col.is_file():
        raise EngineError(NOT_FOUND, "the map has no build yet", fix="Build the map first.")
    where: dict[str, tuple[float, float, float]] = {}
    for ipl in sorted(maps.glob("terrain*.ipl")):
        for line in ipl.read_text(encoding="ascii", errors="replace").splitlines():
            m = _INST.match(line)
            if m:
                where[m[1]] = (float(m[2]), float(m[3]), float(m[4]))
    try:
        meshes = read_col_meshes(col.read_bytes())
    except ColError as exc:
        raise EngineError(INVALID_INPUT, f"the build's ground cannot be read: {exc}") from exc
    return [
        (m.name, m.vertices[m.faces] + np.asarray(where[m.name]), m.materials)
        for m in meshes
        if m.name in where
    ]


def _sampler(tris: np.ndarray):  # type: ignore[no-untyped-def]
    """Height of the top of the triangles (m, 3, 3) at points; nan where none lies."""
    a, b, c = tris[:, 0], tris[:, 1], tris[:, 2]
    den = (b[:, 1] - c[:, 1]) * (a[:, 0] - c[:, 0]) + (c[:, 0] - b[:, 0]) * (a[:, 1] - c[:, 1])
    ok = np.abs(den) > 1e-9
    a, b, c, den = a[ok], b[ok], c[ok], den[ok]

    def sample(x, y):  # type: ignore[no-untyped-def]
        x = np.atleast_1d(np.asarray(x, dtype=np.float64))
        y = np.atleast_1d(np.asarray(y, dtype=np.float64))
        out = np.full(len(x), np.nan)
        for i, (px, py) in enumerate(zip(x, y, strict=True)):
            w0 = ((b[:, 1] - c[:, 1]) * (px - c[:, 0]) + (c[:, 0] - b[:, 0]) * (py - c[:, 1])) / den
            w1 = ((c[:, 1] - a[:, 1]) * (px - c[:, 0]) + (a[:, 0] - c[:, 0]) * (py - c[:, 1])) / den
            w2 = 1.0 - w0 - w1
            hit = (w0 >= -1e-6) & (w1 >= -1e-6) & (w2 >= -1e-6)
            if hit.any():
                out[i] = float(
                    (w0[hit] * a[hit, 2] + w1[hit] * b[hit, 2] + w2[hit] * c[hit, 2]).max()
                )
        return out

    return sample


@engine_function()
def check_building_model(
    ctx: EngineContext, map_id: str, building_id: str, file: str
) -> dict[str, Any]:
    """Test a model file (.glb) against a built map before set_building_model, without
    a new build: whether it fits (inside the building's outline within 1 m, out of
    every road), where its door marks land, and how it will stand on the ground the
    build made. Returns fits and problem (why the build would keep the generated
    building), floor (the height its height 0 gets) and floor_from, ground_low
    and ground_high along the outline (all three in the heights of the ground
    export_ground_model writes, as in the build log and list_building_models; see
    heights), into_ground_m (how far the ground stands over
    the floor at the outline: that much of the ground floor is hidden), walls_continued_m
    (how far the build must continue walls below the model to reach the ground: model
    lower storeys instead when this is large), doors, and advice in plain words. The
    map must be built; nothing is changed."""
    import json

    from saearth.build.glue import customglue
    from saearth.catalog.gltfread import GltfError, read_glb
    from saearth.generate.custom_models import place_model

    entry = ctx.library.open_map(map_id)
    sites_path = entry.build_dir / customglue.SITES_FILE
    if not sites_path.is_file():
        raise EngineError(
            NOT_FOUND,
            "the map's build has no model check data",
            fix="Build the map (again) with this version, then check the model.",
        )
    sites = json.loads(sites_path.read_text(encoding="utf-8"))
    site = sites["buildings"].get(building_id)
    if site is None:
        raise EngineError(NOT_FOUND, f"no building {building_id} in the built map")
    try:
        model = read_glb(Path(file).read_bytes())
    except OSError as exc:
        raise EngineError(INVALID_INPUT, f"cannot read {file}: {exc.strerror or exc}") from exc
    except GltfError as exc:
        raise EngineError(INVALID_INPUT, f"{Path(file).name}: {exc}") from exc
    placed, why = place_model(building_id, model, (site["c"][0], site["c"][1]))
    if placed is None:
        return {"fits": False, "problem": str(why)}
    outer = np.asarray(site["ring"], dtype=np.float64)
    lanes_arr = np.asarray(sites["lanes"], dtype=np.float64).reshape(-1, 5)
    lanes = (lanes_arr[:, 0:2], lanes_arr[:, 2:4], lanes_arr[:, 4])
    problem = customglue._fit_problem(placed, outer, lanes)
    lo_xy, hi_xy = outer.min(axis=0) - 6.0, outer.max(axis=0) + 6.0
    near = []
    for name, tris, materials in _built_ground(entry):
        if not name.startswith("sae_t"):
            continue
        mid = tris.mean(axis=1)[:, :2]
        # The generated buildings collide in the same files: they are not ground.
        keep = ((mid >= lo_xy - 30.0) & (mid <= hi_xy + 30.0)).all(axis=1) & (
            materials != BUILDING_SURFACE
        )
        if keep.any():
            near.append(tris[keep])
    if not near:
        raise EngineError(INVALID_INPUT, "the build has no ground at this building")
    sample = _sampler(np.concatenate(near))
    xs = np.arange(lo_xy[0] + 6.0, hi_xy[0] - 6.0 + 1e-6, 2.0)
    ys = np.arange(lo_xy[1] + 6.0, hi_xy[1] - 6.0 + 1e-6, 2.0)
    gx, gy = np.meshgrid(xs, ys)
    from saearth.model.buildings import points_in_rings

    inside = points_in_rings(gx.reshape(-1), gy.reshape(-1), [outer])
    under = sample(gx.reshape(-1)[inside], gy.reshape(-1)[inside])
    under = under[np.isfinite(under)]

    def filled(x: Any, y: Any) -> Any:
        z = sample(x, y)
        return np.where(np.isfinite(z), z, float(np.nanmean(z)) if np.isfinite(z).any() else 0.0)

    edge = filled(outer[:, 0], outer[:, 1])
    lo = float(min(under.min(initial=np.inf), edge.min()))
    hi = float(max(under.max(initial=-np.inf), edge.max()))
    seat = customglue.seat_model(placed, outer, filled, lo, hi)
    ox, oy = placed.origin_xy
    continued = max(seat.deepest - customglue.BURY_M, 0.0)
    advice = []
    if problem is not None:
        advice.append(f"The build would keep the generated building: {problem}.")
    if not placed.doors:
        advice.append(
            "The model has no door mark (an empty named door...): its floor goes to the "
            "highest ground along the outline and its door is guessed from the street side."
        )
    if seat.buried > customglue.LOOK_M:
        advice.append(
            f"{seat.buried:.1f} m of the ground floor is under the ground at the outline: "
            "put the first door mark on the high side, or model that level as a lower storey."
        )
    if continued > customglue.LOOK_M:
        advice.append(
            f"The walls end {continued:.1f} m above the ground at the lowest side: model "
            "lower storeys there, or the build repeats the wall's texture downward."
        )
    return {
        "fits": problem is None,
        "problem": problem,
        "floor": round(seat.floor, 2),
        "floor_from": seat.floor_from,
        "ground_low": round(seat.edge_low, 2),
        "ground_high": round(seat.edge_high, 2),
        "into_ground_m": round(seat.buried, 2),
        "walls_continued_m": round(continued, 2),
        "doors": [
            {"x": round(dx + ox, 2), "y": round(dy + oy, 2), "faces": [round(nx, 2), round(ny, 2)]}
            for dx, dy, nx, ny in seat.doors
        ],
        "triangles": model.triangle_count,
        "advice": advice,
        "heights": f"floor, ground_low and ground_high are in {customglue.HEIGHTS}",
    }


def _building_box(entry: Any, building_id: str, margin_m: float) -> tuple[float, ...]:
    """(west, south, east, north): a built building's outline box grown by ``margin_m``,
    from the build's model check data (``customglue.SITES_FILE``)."""
    import json

    from saearth.build.glue import customglue

    if not margin_m >= 0.0:
        raise EngineError(INVALID_INPUT, "margin_m must be 0 or more")
    path = entry.build_dir / customglue.SITES_FILE
    if not path.is_file():
        raise EngineError(
            NOT_FOUND,
            "the map's build has no building outlines to export round",
            fix="Build the map (again) with this version, or give a box.",
        )
    site = json.loads(path.read_text(encoding="utf-8"))["buildings"].get(building_id)
    if site is None:
        raise EngineError(NOT_FOUND, f"no building {building_id} in the built map")
    ring = np.asarray(site["ring"], dtype=np.float64)
    lo, hi = ring.min(axis=0) - margin_m, ring.max(axis=0) + margin_m
    return float(lo[0]), float(lo[1]), float(hi[0]), float(hi[1])


@engine_function()
def export_ground_model(
    ctx: EngineContext,
    map_id: str,
    *,
    west: float | None = None,
    south: float | None = None,
    east: float | None = None,
    north: float | None = None,
    file: str,
    building_id: str | None = None,
    margin_m: float = MARGIN_M,
) -> dict[str, Any]:
    """Write the ground of a built map inside a box as a binary glTF (.glb) for a 3D program:
    terrain, roads, pavements, walks and stairs exactly as the game collides with them, one
    mesh per surface kind (ground_...), and the generated buildings as they stand
    (buildings_generated, for reference: not ground), in the map's metres (x east, y north
    from the map centre, as get_map_shapes gives them). Heights are the game's own (the
    map's heights less the build's datum): the floors check_building_model,
    list_building_models and the build log give are in these heights; return value
    "floor_note" says how a model's floor relates to them. Use it to make a building
    model that meets the real ground before set_building_model: the build never moves
    ground for a model. The box is west, south, east, north, at most 1000 m a side; or
    give building_id instead, and the box is that building's outline grown by margin_m
    (60 m unless given), wherever the building is. The answer gives the box used. The map
    must be built; nothing in the map is changed."""
    from saearth.generate.surfaces import SA_SURFACES
    from saearth.writers.glb import GlbPart, glb_bytes

    sides = (west, south, east, north)
    entry = ctx.library.open_map(map_id)
    if building_id is not None:
        if any(v is not None for v in sides):
            raise EngineError(INVALID_INPUT, "give a box or a building_id, not both")
        west, south, east, north = _building_box(entry, building_id, margin_m)
    elif any(v is None for v in sides):
        raise EngineError(
            INVALID_INPUT, "give the box (west, south, east and north) or a building_id"
        )
    assert west is not None and south is not None and east is not None and north is not None
    if not (west < east and south < north):
        raise EngineError(INVALID_INPUT, "the box needs west < east and south < north")
    if east - west > MAX_BOX_M or north - south > MAX_BOX_M:
        raise EngineError(INVALID_INPUT, f"the box is at most {MAX_BOX_M:g} m a side")
    if not file.lower().endswith(".glb"):
        raise EngineError(INVALID_INPUT, "file must end in .glb")
    names = {s.id: s.name for s in SA_SURFACES.values()}
    grouped: dict[int, list[np.ndarray]] = {}
    for _name, tri, mats in _built_ground(entry):
        mid = tri.mean(axis=1)
        keep = (
            (mid[:, 0] >= west) & (mid[:, 0] <= east) & (mid[:, 1] >= south) & (mid[:, 1] <= north)
        )
        for material in np.unique(mats[keep]).tolist():
            grouped.setdefault(int(material), []).append(tri[keep & (mats == material)])
    if not grouped:
        raise EngineError(INVALID_INPUT, "the box holds no ground of this map")
    parts = []
    counts: dict[str, int] = {}
    for material in sorted(grouped):
        tri = np.concatenate(grouped[material])
        name = (
            "buildings_generated"
            if material == BUILDING_SURFACE
            else "ground_" + names.get(material, f"surface{material}").lower()
        )
        counts[name] = len(tri)
        parts.append(
            GlbPart(name, tri.reshape(-1, 3), np.arange(len(tri) * 3).reshape(-1, 3), _colour(name))
        )
    target = Path(file)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(glb_bytes(parts))
    return {
        "file": str(target),
        "box": [round(west, 2), round(south, 2), round(east, 2), round(north, 2)],
        "triangles": int(sum(counts.values())),
        "surfaces": counts,
        "floor_note": (
            "A model's height 0 is set on this ground at its first door mark (an empty "
            "named door...), else on the highest ground along the building's outline. "
            "The floors check_building_model, list_building_models and the build log "
            "give are in this file's heights."
        ),
    }


@engine_function()
def list_building_models(ctx: EngineContext, map_id: str) -> dict[str, Any]:
    """The buildings of a map that have the user's own model (set_building_model), and
    what the last build did with each: drawn or not, the problem in plain words when
    the build kept the generated building, and for a drawn model how it stands
    (floor, in the heights of the ground export_ground_model writes; floor_from,
    into_ground_m, walls_continued_m, doors, own_door_marks). state is
    "not built yet" for a model set or changed after the last build. Changes nothing."""
    import json

    from saearth.build.glue import customglue
    from saearth.edits import EditLog
    from saearth.generate.building_edits import model_overrides

    entry = ctx.library.open_map(map_id)
    models = model_overrides(EditLog(entry.edits_path).effective())
    built: dict[str, dict[str, Any]] = {}
    path = entry.build_dir / customglue.REPORT_FILE
    if path.is_file():
        built = {str(r["building"]): r for r in json.loads(path.read_text(encoding="utf-8"))}
    rows = []
    for building in sorted(models):
        row: dict[str, Any] = {"building": building, "model": models[building]}
        last = built.get(building)
        if last is None:
            row["state"] = "not built yet"
        else:
            row["state"] = "drawn" if last.get("drawn") else "generated building kept"
            row.update({k: v for k, v in last.items() if k not in ("building", "drawn")})
        rows.append(row)
    note = "" if path.is_file() else "no build with a model report yet"
    return {"map_id": entry.map_id, "models": rows, "note": note}
