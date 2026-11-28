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
from saearth.build import cached
from saearth.edits import Edit, EditLog
from saearth.fetch.lines import LineFetchError
from saearth.generate import analysis
from saearth.generate.crossings import UnderLine, lines_from_raw
from saearth.generate.road_edits import reviewed_findings
from saearth.library import Library, MapEntry, MapNotFoundError
from saearth.library.library import slugify
from saearth.model import coords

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
        raw = cached.rail_lines(cache, frame, extent).raw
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
    from saearth.generate import zones as gz

    raw = cached.place_data(Path(library) / "cache", frame, extent).raw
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
    water_visible: Callable[[float, float], bool] | None = None,
    water_decks=None,
    source: str = "",
    extra: Sequence[analysis.Finding] = (),
    ride=None,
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
        beside = terrain
        if ride is not None:
            # What lies beside the road is a verge where one was built, else the ground.
            report, sampler = ride[0], ride[1]

            def beside(x, y):
                g = terrain(x, y)
                top = sampler.top(x, y)
                return np.where(np.isfinite(top), np.maximum(top, g), g)

            found += analysis.detect_rough_roads(road_graph, report)
            if len(ride) > 3:
                found += analysis.detect_junction_steps(road_graph, ride[3])
        found += analysis.detect_retaining_walls(
            road_graph, road_z, prof_xy, beside, skip=abutments
        )
        found += analysis.detect_grade_breaks(road_graph, road_z, prof_s, prof_xy)
        found += analysis.detect_water_without_bridge(
            road_graph, water, in_water=in_water, visible=water_visible
        )
        if water_decks is not None:
            found += analysis.detect_water_decks(road_graph, water_decks)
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


def ride_report(road_graph, graded, road_meshes):
    """The ride measures of the built road surface (``saearth.generate.roadride``):
    (report, sampler, document for ``road-ride.json``, junction mouths) and a one-line
    note."""
    from saearth.generate._roadgrade import GridSpec, sample_triangles
    from saearth.generate.roadride import (
        measure_mouths,
        measure_ride,
        mouth_samplers,
        surface_sampler,
    )

    parts = list(road_meshes.tiles.values()) + list(road_meshes.decks.values())
    sampler = surface_sampler([p.positions[p.triangles] for p in parts])
    h = np.asarray(graded.heights, dtype=np.float64)
    spec = GridSpec(graded.spacing, graded.origin[0], graded.origin[1], h.shape[0], h.shape[1])
    report = measure_ride(
        road_graph,
        graded.profiles,
        sampler.top,
        lambda x, y: sample_triangles(h, spec, x, y),
    )
    summary = report.summary()
    rough = report.rough_edges()
    road_top, other_top = mouth_samplers(road_meshes)
    mouths = measure_mouths(
        road_graph,
        graded.profiles,
        road_top.top,
        other_top.top,
        lambda x, y: sample_triangles(h, spec, x, y),
        extent=(-coords.CORE_HALF_M, coords.CORE_HALF_M),
    )
    worst = sorted(
        rough,
        key=lambda item: (
            -max(
                item[1]["crossfall"][0] / report.limits.crossfall,
                item[1]["grade_change"][0] / report.limits.grade_change,
                item[1]["twist"][0] / report.limits.twist,
            )
        ),
    )[:40]
    doc = {
        "limits": {
            "crossfall": report.limits.crossfall,
            "grade_change_per_m": report.limits.grade_change,
            "twist_per_m": report.limits.twist,
            "edge_step_m": report.limits.edge_step_m,
        },
        "summary": summary,
        "edges_over_a_limit": len(rough),
        "junction_mouths": mouths.summary(),
        "edges_measured": len(report.edges),
        "worst": [
            {
                "edge": eid,
                "highway": report.edges[eid].highway,
                "at": [round(float(v), 1) for v in report.edges[eid].xy[w["crossfall"][1]]]
                if w["crossfall"][1] >= 0
                else None,
                **{k: round(v[0], 4) for k, v in w.items()},
            }
            for eid, w in worst
        ],
    }

    def share(name: str, key: str = "over_limit") -> str:
        row = summary.get(name, {})
        return f"{100 * row.get(key, 0.0):.2f}%"

    note = (
        f"ride: cross-fall over {report.limits.crossfall:.0%} at {share('crossfall')} of "
        f"stations, grade change over {report.limits.grade_change:.0%}/m at "
        f"{share('grade_change')}, twist over {report.limits.twist:.0%}/m at "
        f"{share('twist')}, edge drop over {report.limits.edge_step_m} m at "
        f"{share('edge_step')}; {len(rough)} of {len(report.edges)} edges over a limit "
        "somewhere; junction mouths: "
        f"{mouths.summary()['over_limit']} of {len(mouths.mouths)} with a lip over "
        f"{mouths.limit_m} m (road-ride.json)"
    )
    return (report, sampler, doc, mouths), note


def write_ride(out_dir: Path, ride) -> None:
    """``road-ride.json``: the ride summary and the worst edges."""
    text = json.dumps(ride[2], indent=1) + "\n"
    (out_dir / "road-ride.json").write_text(text, encoding="utf-8", newline="\n")


def summary_json(doc: dict[str, Any]) -> str:
    return json.dumps(doc.get("summary", {}), sort_keys=True)
