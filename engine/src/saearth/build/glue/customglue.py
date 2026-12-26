"""The user's own building models in the map (decision 0017,
``saearth.generate.custom_models``).

``plan``: read each model named by a ``buildings`` edit from the map's ``assets`` folder
and place it. ``ground``: the floor of each model on the ground the build already has
(no level pad, no change to terrain or roads; walls that end above the ground are
continued downward); a model that leaves its building's outline or
reaches into a road keeps the generated building. ``write``: one
model per building (``saecm_<hash>.dff``), one TXD with the stock textures the models
name, read from the user's own install (``saecustom.txd``, build folder only),
``custom.ide``, ``custom.col`` (the model's own triangles) and ``custom.ipl``. The ids
come after the tiles' (run after ``pipeline.write_tile_files``, with the garage pads).
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from saearth.catalog.gltfread import GltfError, read_glb
from saearth.generate.custom_models import (
    DOOR_WALK_M,
    WALKOUT_MAX_M,
    CustomPlan,
    PlacedModel,
    door_on_wall,
    place_model,
    walkout,
)

TXD = "saecustom"
IDE_FILE = "custom.ide"
COL_FILE = "custom.col"
IPL_FILE = "custom.ipl"
DRAW_M = 299.0


def plan(map_dir: Path | None, models: Mapping[str, str], buildings) -> CustomPlan:  # type: ignore[no-untyped-def]
    """``models``: building id -> edit value (``assets/<sha>.glb``)."""
    by_id = {b.id: b for b in buildings}
    by_ref = {b.osm_ref: b for b in buildings if getattr(b, "osm_ref", None)}
    placed: list[PlacedModel] = []
    problems: list[tuple[str, str]] = []
    for key in sorted(models):
        b = by_id.get(key) or by_ref.get(key)
        if b is None:
            problems.append((key, "no building with this id in the map data"))
            continue
        if map_dir is None:
            problems.append((b.id, "no map folder to read the model from"))
            continue
        path = map_dir / models[key]
        try:
            model = read_glb(path.read_bytes())
        except FileNotFoundError:
            problems.append((b.id, f"the model file {models[key]} is missing"))
            continue
        except GltfError as exc:
            problems.append((b.id, f"the model cannot be read: {exc}"))
            continue
        pm, why = place_model(b.id, model, (float(b.centroid[0]), float(b.centroid[1])))
        if pm is None:
            problems.append((b.id, str(why)))
        else:
            placed.append(pm)
    return CustomPlan(tuple(placed), tuple(problems))


FOOTPRINT_SLACK_M = 1.0
"""How far a model's vertex may stand outside the generated building's outline."""
ROAD_SLACK_M = 0.1
"""How far a model's vertex may reach into a carriageway (digitising noise)."""


def _outside_m(points, ring):  # type: ignore[no-untyped-def]
    """Distance of each point from the polygon ``ring`` (0 inside)."""
    x, y = points[:, 0], points[:, 1]
    inside = np.zeros(len(points), dtype=bool)
    dist = np.full(len(points), np.inf)
    for a, b in zip(ring, np.roll(ring, -1, axis=0), strict=True):
        dy = b[1] - a[1]
        if abs(dy) > 1e-12:
            cross = ((a[1] > y) != (b[1] > y)) & (x < (b[0] - a[0]) * (y - a[1]) / dy + a[0])
            inside ^= cross
        ab = b - a
        t = np.clip(((points - a) @ ab) / max(float(ab @ ab), 1e-12), 0.0, 1.0)
        dist = np.minimum(dist, np.hypot(*(points - (a + t[:, None] * ab)).T))
    return np.where(inside, 0.0, dist)


def _fit_problem(p: PlacedModel, outer, lanes) -> str | None:  # type: ignore[no-untyped-def]
    """Why a model may not replace its building without touching its surroundings
    (None: it fits). The model must stay inside the building's outline (a little
    slack) and out of every carriageway; otherwise the generated building stays."""
    pts = np.asarray(p.mesh.positions, dtype=np.float64)[:, :2] + np.asarray(p.origin_xy)
    out = float(_outside_m(pts, np.asarray(outer, dtype=np.float64)).max())
    if out > FOOTPRINT_SLACK_M:
        return (
            f"the model stands {out:.1f} m outside the building's outline "
            f"(limit {FOOTPRINT_SLACK_M:g} m)"
        )
    a, b, half = lanes
    if a.shape[0]:
        d = b - a
        len2 = np.maximum((d * d).sum(axis=1), 1e-12)
        rel = pts[:, None, :] - a[None, :, :]
        t = np.clip((rel * d[None]).sum(axis=2) / len2[None], 0.0, 1.0)
        gap = np.hypot(*(rel - t[..., None] * d[None]).transpose(2, 0, 1)) - half[None]
        worst = float(gap.min())
        if worst < -ROAD_SLACK_M:
            return f"the model reaches {-worst:.1f} m into a road"
    return None


FLOOR_MAP = "floor_map_m"
"""In ``CustomPlan.report`` rows: the floor in the map's heights (the build's datum is
not known yet when the floors are found; ``write_report`` and ``floor_note`` give it in
``HEIGHTS``)."""

SITES_FILE = "modelsites.json"
"""In the build folder: every building's outline and middle and the carriageways, what
``check_building_model`` tests a model against without a new build."""


def write_sites(path: Path, buildings, road_graph) -> None:  # type: ignore[no-untyped-def]
    import json

    from saearth.generate import buildings as gbuildings

    a, b, half = gbuildings._carriageways(road_graph)
    doc = {
        "buildings": {
            bld.id: {
                "c": [round(float(bld.centroid[0]), 3), round(float(bld.centroid[1]), 3)],
                "ring": np.asarray(bld.outer, dtype=np.float64).round(3).tolist(),
            }
            for bld in sorted(buildings, key=lambda q: q.id)
        },
        "lanes": np.column_stack([a, b, half]).round(3).tolist() if len(a) else [],
    }
    path.write_text(json.dumps(doc, separators=(",", ":")), encoding="utf-8", newline="\n")


REPORT_FILE = "custommodels.json"
"""In the build folder: what the build did with every model edit (drawn or refused and
why, and how each drawn model stands), for ``list_building_models``."""


HEIGHTS = (
    "the heights of the ground export_ground_model writes (the game's heights: the "
    "map's heights less the build's datum)"
)
"""What every floor height the tool gives a modeller is measured in: the build log,
``list_building_models`` and ``check_building_model`` all use it."""


def _game_floor(row: Mapping[str, object], datum: float) -> float | None:
    v = row.get(FLOOR_MAP)
    return None if v is None else round(float(v) - datum, 2)  # type: ignore[arg-type]


def write_report(path: Path, cplan: CustomPlan | None, datum: float = 0.0) -> None:
    """``REPORT_FILE``: each model edit, drawn or not; a drawn one with its ``floor`` in
    ``HEIGHTS`` (``datum``: the build's)."""
    import json

    rows: list[dict[str, object]] = []
    if cplan is not None:
        for r in cplan.report:
            row = {k: v for k, v in dict(r).items() if k != FLOOR_MAP}
            row["floor"] = _game_floor(dict(r), datum)
            rows.append({**row, "drawn": True})
        rows += [{"building": b, "drawn": False, "problem": why} for b, why in cplan.problems]
    rows.sort(key=lambda r: str(r["building"]))
    path.write_text(json.dumps(rows, separators=(",", ":")), encoding="utf-8", newline="\n")


def floor_note(cplan: CustomPlan | None, datum: float) -> str:
    """The floors of the drawn models in ``HEIGHTS``, for the build log."""
    if cplan is None or not cplan.report:
        return "custom model floors: none"
    rows = sorted((dict(r) for r in cplan.report), key=lambda r: str(r["building"]))
    return f"custom model floors, in {HEIGHTS}: " + ", ".join(
        f"{r['building']} {_game_floor(r, datum):.2f} m" for r in rows
    )


@dataclass(frozen=True)
class Seat:
    model: PlacedModel
    floor: float
    floor_from: str
    skirt_top: float
    deepest: float
    """Longest continuation of a wall below its bottom edge (with ``BURY_M``)."""
    buried: float
    """How far the highest ground along the outline stands over the floor."""
    edge_low: float
    edge_high: float
    doors: tuple[tuple[float, float, float, float], ...]
    """(x, y, nx, ny) relative to the model's origin."""


def seat_model(p: PlacedModel, outer, sample, lo: float, hi: float, fallback=None) -> Seat:  # type: ignore[no-untyped-def]
    """Where a model that fits stands on the ground ``sample(x, y)`` (map metres):
    its floor (the first own door mark, else the highest ground along the outline
    ``outer``), its walls continued to the ground, its doors. ``lo``, ``hi``: the
    ground's range under the outline. ``fallback``: (point, facing) of the generated
    building's door, used for a model without door marks."""
    nxt = np.roll(outer, -1, axis=0)
    ring = np.concatenate(
        [
            a + np.outer(np.linspace(0.0, 1.0, max(2, int(np.hypot(*(b - a))) + 2)), b - a)
            for a, b in zip(outer, nxt, strict=True)
        ]
    )
    edge_ground = np.asarray(sample(ring[:, 0], ring[:, 1]), dtype=np.float64)
    ox, oy = p.origin_xy
    own = [m for m in (door_on_wall(p.mesh, d) for d in p.doors) if m is not None]
    at = own
    if not p.doors and fallback is not None:
        snapped = door_on_wall(p.mesh, fallback[0], fallback[1])
        at = [snapped] if snapped is not None else []
    floor = float(edge_ground.max())
    floor_from = "the highest ground along the outline"
    if own:
        dx, dy, nx, ny = own[0]
        g = float(sample(np.array([dx + nx * 0.5 + ox]), np.array([dy + ny * 0.5 + oy]))[0])
        floor = min(max(g, lo), hi)
        floor_from = "the ground at the first door mark"
    floor = round(floor, 3)

    def depth_at(a, b, z):  # type: ignore[no-untyped-def]
        n = max(1, int(np.ceil(float(np.hypot(*(b - a))) / GROUND_STEP_M)))
        pts = a + np.outer(np.linspace(0.0, 1.0, n + 1), b - a)
        g = np.asarray(sample(pts[:, 0] + ox, pts[:, 1] + oy), dtype=np.float64)
        gap = floor + z - float(g.min())
        return gap + BURY_M if gap > 0.0 else 0.0

    model, deepest = walkout(p, depth_at)
    top = floor + min(p.bottom_m, 0.0) - WALKOUT_MAX_M
    return Seat(
        model,
        floor,
        floor_from,
        top,
        deepest,
        max(0.0, float(edge_ground.max()) - floor),
        float(edge_ground.min()),
        float(edge_ground.max()),
        tuple(at),
    )


GROUND_STEP_M = 2.0
"""The ground under a wall's bottom edge is read at least this often along it."""
BURY_M = 0.5
"""A continued wall ends this far under the lowest ground along its edge."""
LOOK_M = 1.5
"""A model standing further than this into the ground at its outline, or with walls
continued by more than this, is named in the build log: it was not made for this
ground."""


def ground(real, cplan: CustomPlan, buildings, road_graph, spacing, origin, fronts=None):  # type: ignore[no-untyped-def]
    """Floors of the models on the ground the build already has (decision 0017: a model
    never moves ground, roads or paths, and the build does not guess how a model meets a
    slope). The file's z = 0 is set on the ground at the model's first door mark, 0.5 m
    out from the wall (the modeller's own anchor), kept within the ground's range under
    the outline; without a mark, on the highest ground along the building's outline.
    Geometry below z = 0 is taken as made. A wall whose bottom edge still ends above
    the ground is continued down in its own look (``custom_models.walkout``, at most
    ``WALKOUT_MAX_M``); only below that hangs the plain foundation skirt
    (``standin_pad.skirt``). A model that leaves its outline or reaches into a
    carriageway is dropped from the plan and the generated building stays.

    Doors: the model's own door marks (nodes named ``door...`` in the file), else the
    generated building's rule (``_doorpoint.door_point``: a mapped entrance, else the
    street side, ``fronts``: building id -> direction to the street), each set on the
    nearest wall of the model at floor height. They go to the door walks and their
    steps as a generated building's doors do.

    The note names every model that stands more than ``LOOK_M`` into the ground at
    its outline, or whose walls were continued by more than ``LOOK_M``: those were not
    made for this ground.

    Returns (plan with the skirt tops and doors, floors by building id, a note).
    ``real`` is not changed."""
    from saearth.build.glue.facades import _grid_spec
    from saearth.generate import buildings as gbuildings
    from saearth.generate._buildgeom import ground_extremes
    from saearth.generate._doorpoint import door_point
    from saearth.generate._facademesh import DoorSpot
    from saearth.generate._roadgrade import sample_triangles

    if not cplan.placed:
        return cplan, {}, "custom models: none"
    by_id = {b.id: b for b in buildings}
    spec = _grid_spec(real, spacing, origin)
    lanes = gbuildings._carriageways(road_graph)
    kept: list[PlacedModel] = []
    problems = list(cplan.problems)
    floors: dict[str, float] = {}
    tops: list[tuple[str, float]] = []
    doors: list[DoorSpot] = []
    walls: list[float] = []
    plain: list[float] = []
    look: list[str] = []
    rows: list[tuple[tuple[str, object], ...]] = []
    for p in cplan.placed:
        outer = np.asarray(by_id[p.building_id].outer, dtype=np.float64)
        why = _fit_problem(p, outer, lanes)
        if why is not None:
            problems.append((p.building_id, why))
            continue
        lo, hi = ground_extremes((outer,), real, spec)
        ox, oy = p.origin_xy
        bld = by_id[p.building_id]
        fallback = None
        if not p.doors:
            front = (fronts or {}).get(p.building_id)
            found = door_point(bld, front) if (front or bld.entrance is not None) else None
            if found is not None:
                fallback = ((found[0] - ox, found[1] - oy), (found[2], found[3]))

        def sample(x, y):  # type: ignore[no-untyped-def]
            return sample_triangles(real, spec, x, y)

        seat = seat_model(p, outer, sample, lo, hi, fallback)
        p, floor, top, deepest, buried = (
            seat.model,
            seat.floor,
            seat.skirt_top,
            seat.deepest,
            seat.buried,
        )
        doors += [
            DoorSpot(
                p.building_id, dx + ox, dy + oy, nx, ny, floor, floor, 0.0, DOOR_WALK_M, "none"
            )
            for dx, dy, nx, ny in seat.doors
        ]
        floors[p.building_id] = floor
        rows.append(
            tuple(
                sorted(
                    {
                        "building": p.building_id,
                        "floor_from": seat.floor_from,
                        "into_ground_m": round(buried, 2),
                        "walls_continued_m": round(max(deepest - BURY_M, 0.0), 2),
                        "doors": len(seat.doors),
                        "own_door_marks": len(p.doors),
                        FLOOR_MAP: floor,
                    }.items()
                )
            )
        )
        tops.append((p.building_id, top))
        walls.append(deepest)
        plain.append(max(0.0, top - lo))
        if buried > LOOK_M or deepest - BURY_M > LOOK_M:
            # The floor itself goes to the log in the export's heights (``floor_note``).
            look.append(
                f"{p.building_id} ({buried:.1f} m into the ground, "
                f"walls continued {max(deepest - BURY_M, 0.0):.1f} m)"
            )
        kept.append(p)
    note = (
        f"custom models: {len(kept)} on the existing ground, no ground moved "
        f"(own walls continued down on {sum(1 for w in walls if w > 0)}, at most "
        f"{max(walls, default=0.0):.2f} m; plain foundation below that at most "
        f"{max(plain, default=0.0):.2f} m; {len(doors)} doors for walks and steps)"
    )
    if look:
        note += "; not made for this ground: " + ", ".join(look)
    return (
        CustomPlan(tuple(kept), tuple(problems), tuple(tops), tuple(doors), tuple(rows)),
        floors,
        note,
    )


def _textures(install: Path, wanted: Sequence[tuple[str, str | None]]):  # type: ignore[no-untyped-def]
    """The named stock textures from gta3.img: the hinted dictionary first, else the
    largest texture of that name anywhere. Returns (textures by lower name, missing)."""
    from saearth.catalog.looks import ImgArchive
    from saearth.catalog.txdread import TxdError, read_txd

    found: dict[str, object] = {}
    want = {n.lower(): h for n, h in wanted}
    with ImgArchive(install / "models" / "gta3.img") as img:
        for name, hint in sorted(want.items()):
            entry = img.by_name.get((hint or "").lower() + ".txd") if hint else None
            if entry is None:
                continue
            try:
                for t in read_txd(img.read(entry)):
                    if t.name.lower() == name:
                        found[name] = t
                        break
            except TxdError:
                continue
        rest = set(want) - set(found)
        if rest:
            best: dict[str, object] = {}
            for entry in img.iter_extension("txd"):
                try:
                    texs = read_txd(img.read(entry))
                except TxdError:
                    continue
                for t in texs:
                    k = t.name.lower()
                    if k in rest and (
                        k not in best or t.width * t.height > best[k].width * best[k].height
                    ):  # type: ignore[attr-defined]
                        best[k] = t
            found.update(best)
    return found, sorted(set(want) - set(found))


def write(  # type: ignore[no-untyped-def]
    cplan: CustomPlan,
    floors: Mapping[str, float],
    datum: float,
    install,
    out: Path,
    maps: Path,
    models: Path,
    stock_lines,
) -> tuple[list[tuple[str, str]], str]:
    """Write the custom models. Returns (gta.dat lines as (kind, path under the map
    folder), note)."""
    if not cplan.placed:
        return [], "custom models: none"
    from saearth.build.glue.roadsignglue import _pool
    from saearth.writers.col import Col, build_col_model
    from saearth.writers.dff import write_dff
    from saearth.writers.ipl import IplInst, write_ipl
    from saearth.writers.mesh import Material, TriMesh
    from saearth.writers.txd import write_txd

    wanted = sorted({t for p in cplan.placed for t in p.textures})
    stock, missing = _textures(Path(install), wanted)
    from saearth.writers.txd import Texture

    textures = [stock[k].renamed(k) for k in sorted(stock)]  # type: ignore[attr-defined]
    if not textures:
        # The models name this dictionary in their definitions: it must exist.
        textures = [Texture("saecm_white", 4, 4, b"\xff" * 64)]
    write_txd(textures, models / f"{TXD}.txd")
    pool = _pool(Path(install), out, maps, stock_lines)
    ide = ["objs"]
    col = Col()
    insts = []
    for p in cplan.placed:
        mesh = p.mesh
        mats = [
            m if m.texture is None or m.texture.lower() in stock else Material(color=m.color)
            for m in mesh.material_list()
        ]
        mats = [
            Material(color=m.color, texture=m.texture.lower() if m.texture else None) for m in mats
        ]
        mesh = TriMesh(
            positions=mesh.positions,
            triangles=mesh.triangles,
            uvs=mesh.uvs,
            colors=mesh.colors,
            materials=mats,
            face_materials=mesh.face_materials,
        )
        mid = pool.take(1)[0]
        write_dff(
            mesh,
            models / f"{p.name}.dff",
            model_name=p.name,
            ambient=0.0,
            diffuse=0.0,
            night_colors=p.night,
        )
        col.models.append(build_col_model(mesh, model_name=p.name))
        ide.append(f"{mid}, {p.name}, {TXD}, {DRAW_M:g}, 0")
        z = round(float(floors.get(p.building_id, 0.0)) - datum, 3)
        insts.append(IplInst(mid, p.name, 0, p.origin_xy[0], p.origin_xy[1], z, 0.0, 0.0, 0.0, 1.0))
    ide.append("end")
    (maps / IDE_FILE).write_text("\n".join(ide) + "\n", encoding="ascii", newline="\n")
    (maps / COL_FILE).write_bytes(col.to_bytes())
    write_ipl(insts, maps / IPL_FILE)
    note = (
        f"custom models: {len(cplan.placed)} written ("
        + ", ".join(f"{p.name} for {p.building_id}" for p in cplan.placed)
        + f"); {len(stock)} stock textures"
        + (f"; not found, drawn untextured: {', '.join(missing)}" if missing else "")
    )
    return [("COLFILE", COL_FILE), ("IDE", IDE_FILE), ("IPL", IPL_FILE)], note
