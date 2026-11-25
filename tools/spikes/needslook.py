"""Spike glue for the "needs a look" list and hand edits (docs/spikes/14).

Used by realterrain.py so its own edits stay small. Everything here calls engine
functions; the rules live in saearth.generate.{crossings,gradesep,road_edits,analysis}.

- ``map_entry_and_edits``: the library map named like the recipe (if it exists) and the
  effective edits of its override log. The roads stage applies the road edits; the
  buildings stage drops deleted buildings; reviews hide findings.
- ``beneath_lines``: railways and drains (fetched with a cache, non-fatal when offline)
  plus the water stage's lines and outlines, as ``crossings.UnderLine``.
- ``write_findings``: run every detector over the layers of the build and write
  ``findings.json`` to the output folder and to the library map's build folder.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

import numpy as np
from saearth import GENERATOR_VERSION
from saearth.edits import Edit, EditLog
from saearth.fetch.lines import LineFetchError, fetch_lines
from saearth.fetch.roads import roads_bbox
from saearth.generate import analysis
from saearth.generate.crossings import UnderLine, lines_from_raw
from saearth.generate.road_edits import reviewed_findings
from saearth.library import Library, MapEntry, MapNotFoundError
from saearth.library.library import slugify

FINDINGS_FILE = "findings.json"


def map_entry_and_edits(
    library: str | Path, recipe_name: str
) -> tuple[MapEntry | None, list[Edit]]:
    try:
        entry = Library(Path(library)).open_map(slugify(recipe_name))
    except MapNotFoundError:
        return None, []
    return entry, EditLog(entry.edits_path).effective()


def beneath_lines(
    cache: Path, frame, extent, water_bodies
) -> tuple[tuple[UnderLine, ...], tuple[UnderLine, ...], str]:
    """(railways and drains, water lines and outlines, note). Offline without a cache
    the railways are missing: the note says so and the build goes on."""
    note = ""
    try:
        raw = fetch_lines(cache, *roads_bbox(frame, extent)).raw
        rails = lines_from_raw(
            ((w.feature_id, w.node_refs, w.tag_map()) for w in raw.ways),
            raw.nodes,
            frame,
        )
        n_rail = sum(1 for r in rails if r.kind == "rail")
        note = f"{n_rail} railways, {len(rails) - n_rail} drains"
    except LineFetchError as exc:
        rails = ()
        note = f"railways and drains not loaded ({exc})"
    water: list[UnderLine] = []
    if water_bodies is not None:
        for line in water_bodies.lines:
            water.append(
                UnderLine(
                    line.feature_id,
                    "water",
                    tuple(map(tuple, line.points)),
                    subtype=line.kind,
                )
            )
        for body in water_bodies.bodies:
            for k, ring in enumerate(body.rings):
                pts = np.vstack([ring, ring[:1]])
                water.append(
                    UnderLine(
                        f"{body.id}#ring{k}",
                        "water",
                        tuple(map(tuple, pts)),
                        subtype=body.kind,
                    )
                )
    return tuple(rails), tuple(water), note


def place_positions(library: str | Path, frame, extent) -> dict[str, tuple[float, float]]:
    """Feature id -> a representative point of every named place (for the findings)."""
    from saearth.fetch.places import fetch_places, places_bbox
    from saearth.generate import zones as gz

    raw = fetch_places(Path(library) / "cache", *places_bbox(frame, extent)).raw
    places = gz.build_place_features(raw, frame, extent)
    out: dict[str, tuple[float, float]] = {}
    for area in places.areas:
        if area.rings:
            ring = area.rings[0]
            out[area.id] = (float(ring[:, 0].mean()), float(ring[:, 1].mean()))
    for point in places.points:
        out[point.id] = (point.x, point.y)
    return out


def write_findings(
    out_dir: Path,
    entry: MapEntry | None,
    edits: Sequence[Edit],
    *,
    graph_before_clean,
    road_graph,
    bridge_step,
    plan,
    graded,
    road_meshes,
    rails: Sequence[UnderLine],
    water: Sequence[UnderLine],
    edit_orphans: Sequence[tuple[int, str, str]],
    terrain: Callable[[np.ndarray, np.ndarray], np.ndarray],
    abutments: Callable[[np.ndarray, np.ndarray], np.ndarray] | None,
    traffic_classes,
    building_overlaps=(),
    building_centroids=None,
    unlit=(),
    zone_dropped=(),
    zone_positions=None,
    parking_emptied=(),
    notes: Sequence[tuple[str, str]] = (),
    in_water: Sequence[str] = (),
    source: str = "",
    extra: Sequence[analysis.Finding] = (),
) -> str:
    """Run the detectors, write findings.json (output folder and library map) and
    return a summary by kind."""
    found: list[analysis.Finding] = []
    if road_graph is not None and graded is not None:
        profiles = graded.profiles
        centre = road_meshes.centre_z if road_meshes is not None else {}

        def road_z(eid: str):
            if eid in centre:
                return np.asarray(centre[eid])
            p = profiles.get(eid)
            return None if p is None else p.z

        def prof_xy(eid: str):
            p = profiles.get(eid)
            return None if p is None else p.xy

        def prof_s(eid: str):
            p = profiles.get(eid)
            return None if p is None else p.s

        def surface_z(eid: str, x: float, y: float):
            z, xy = road_z(eid), prof_xy(eid)
            if z is None or xy is None:
                return None
            k = int(np.argmin(np.hypot(xy[:, 0] - x, xy[:, 1] - y)))
            return float(z[k])

        found += analysis.detect_crossings(road_graph, graded.separations, surface_z=surface_z)
        found += analysis.detect_rail_separations(road_graph, graded.separations, rails)
        found += analysis.detect_flattened_bridges(road_graph, dict(bridge_step.changed))
        found += analysis.detect_plan_notes(road_graph, plan)
        found += analysis.detect_road_end_steps(road_graph, road_z, prof_xy, terrain)
        found += analysis.detect_retaining_walls(
            road_graph, road_z, prof_xy, terrain, skip=abutments
        )
        found += analysis.detect_grade_breaks(road_graph, road_z, prof_s, prof_xy)
        found += analysis.detect_water_without_bridge(road_graph, water, in_water=in_water)
        found += analysis.detect_traffic_islands(road_graph, traffic_classes)
        found += analysis.detect_cleanup_dead_ends(graph_before_clean, road_graph)
        found += analysis.detect_unlit_signals(road_graph, unlit)
    found += analysis.detect_buildings_on_roads(building_overlaps, building_centroids or {})
    found += analysis.detect_dropped_names(zone_dropped, zone_positions or {})
    found += analysis.detect_emptied_parking(parking_emptied)
    found += analysis.detect_stage_notes(notes)
    found += analysis.detect_edit_orphans(edit_orphans)
    found += list(extra)  # findings made by other stages (the railway)
    findings = analysis.assemble(found)
    doc = analysis.findings_document(findings, generator=GENERATOR_VERSION, source=source)
    text = json.dumps(doc, indent=1, sort_keys=False, ensure_ascii=False) + "\n"
    targets = [out_dir / FINDINGS_FILE]
    if entry is not None:
        targets.append(entry.build_dir / FINDINGS_FILE)
    for target in targets:
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8", newline="\n")
    reviewed = reviewed_findings(edits)
    open_ = [f for f in findings if f.id not in reviewed]
    by_kind: dict[str, dict[str, int]] = {}
    for f in open_:
        by_kind.setdefault(f.kind, {}).setdefault(f.severity, 0)
        by_kind[f.kind][f.severity] += 1
    parts = [
        f"{k} {sum(v.values())} ({', '.join(f'{s} {n}' for s, n in sorted(v.items()))})"
        for k, v in sorted(by_kind.items(), key=lambda kv: -sum(kv[1].values()))
    ]
    where = ", ".join(str(t) for t in targets)
    return (
        f"findings: {len(open_)} to look at ({len(findings) - len(open_)} reviewed), written to "
        f"{where}: " + "; ".join(parts)
    )


def summary_json(doc: dict[str, Any]) -> str:
    return json.dumps(doc.get("summary", {}), sort_keys=True)
