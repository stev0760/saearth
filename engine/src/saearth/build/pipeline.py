"""The map build: every stage from the elevation to the findings, in order, into one
ModLoader folder.

This is the body of ``tools/spikes/realterrain.py`` moved into the engine with its
behaviour unchanged (the byte-for-byte check of the move is in
docs/research/app-first-run.md). ``run`` computes the layers (stages A1-A20 of that
plan), then writes the folder (B1-B17); the shot list of the spike script is not part
of it: ``run`` returns the layers and the spike script makes its shots from them.

Rules this keeps:

- map data comes from the library's cache only (``saearth.build.cached``);
- the game folder is only read (textures, ``gta.dat``, ``timecyc.dat``, ``main.scm``,
  IDE files, ``object.dat``);
- nothing prints: notes go to the build log (``saearth.build.log``);
- ``progress.stage`` is called between stages and inside the tile loop, which is where
  a stop request is honoured.

Untyped code under a relaxed mypy setting (see pyproject.toml), like the glue it calls
(``saearth.build.glue``). Splitting compute from writing here is follow-up work.
"""

from __future__ import annotations

import dataclasses
import inspect
import logging
import math
import time
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

import numpy as np
from rwfury import Col

from saearth.build import buildingwork, cached, colfit, poolguard, streetwork, tilework
from saearth.build import ids as gids
from saearth.build import models as gmodels
from saearth.build import stages as gstages
from saearth.build import tilestore as gtilestore
from saearth.build.glue import (
    atlasglue,
    bizfronts,
    business,
    edgeglue,
    facades,
    farland,
    farmglue,
    forest,
    fuelglue,
    groundcover,
    kitglue,
    lodtex,
    mapextras,
    needslook,
    pickupglue,
    railway,
    roadsignglue,
    services,
    shopnames,
    streetglue,
    texturing,
)
from saearth.build.glue import houses as housesglue
from saearth.build.glue import stock as gstock
from saearth.build.log import BuildLog
from saearth.build.options import BuildOptions
from saearth.build.progress import Progress
from saearth.build.terrain import (
    BRIGHTNESS,
    CANOPY_TINT,
    CREEK_BED,
    FIELD,
    FIRST_ID,
    HIGHWAY_CLEAR_M,
    MAP_DIR,
    PLACES_FILE,
    RING_INNER_KM,
    RING_OUTER_STRIDE,
    RING_SPACING,
    RIVER_BED,
    ROCK,
    SPACING,
    STOCK_TXD,
    SUN,
    TRAFFIC_CLASSES,
    band_mesh,
    build_props,
    path_graph,
    pinned_place_lines,
    play_places,
    shade_colours,
    signal_report,
    whole_bounds,
    write_props,
    write_radar,
)
from saearth.catalog.index import Catalog
from saearth.edits import Edit
from saearth.fetch.country import SOURCE as COUNTRY_SOURCE
from saearth.generate import airfield as gair
from saearth.generate import analysis, nightlook, pathnodes, plantbudget
from saearth.generate import baylines as gbaylines
from saearth.generate import bridges as gbridges
from saearth.generate import buildings as gbuildings
from saearth.generate import channelbank as gchannel
from saearth.generate import clouds as gclouds
from saearth.generate import junctioncontrol as gjunctions
from saearth.generate import parking as gpark
from saearth.generate import piers as gpiers
from saearth.generate import props as gprops
from saearth.generate import roadcap as groadcap
from saearth.generate import roadlook as groadlook
from saearth.generate import sea as gsea
from saearth.generate import water as gwater
from saearth.generate._roaddrape import abutment_points, ramp_weight
from saearth.generate.building_edits import (
    edited_building_values,
    look_overrides,
    model_overrides,
)
from saearth.generate.building_losses import detect_building_losses as building_losses_findings
from saearth.generate.gradesep import SeparationPlan, plan_grade_separations
from saearth.generate.heightgrid import datum_offset, sample_heights
from saearth.generate.house_garages import REAL_KINDS as REAL_GARAGE_KINDS
from saearth.generate.locales import load_locales
from saearth.generate.locales import map_setting as map_locale
from saearth.generate.road_edits import (
    BUILDINGS_LAYER,
    apply_road_edits,
    deleted_features,
)
from saearth.generate.roads import (
    ROAD_CLEARANCE_M,
    build_road_meshes,
    clean_graph,
    grade_terrain,
    ground_shallow_bridges,
    settle_ground_under_roads,
    settled_surface_pieces,
    terrain_height,
    widen_for_game_lanes,
)
from saearth.generate.roadsigns import measure as gsigns_measure
from saearth.generate.street_style import load_street_style
from saearth.generate.waterdecks import WaterDeckPlan, plan_water_decks, visible_water
from saearth.library import MapEntry, Recipe
from saearth.model import coords
from saearth.model.buildings import build_buildings
from saearth.model.coords import LocalFrame
from saearth.model.roadgraph import RoadGraph, build_graph
from saearth.scm.minimal import write_minimal_scm
from saearth.writers import mapsettings
from saearth.writers.dff import write_dff
from saearth.writers.gtadat import GtaDatLine, Kind, before_first_ipl, format_gta_dat
from saearth.writers.ipl import IplInst, quaternion_from_heading, write_ipl
from saearth.writers.water import WaterPlane, WaterVertex, write_water

_log = logging.getLogger(__name__)

TILE_CHECK_EVERY = 8
"""Tiles between stop checks in the tile loop."""


@dataclass(frozen=True)
class BuildInputs:
    """What a build reads besides the options: the recipe, the library map and its
    effective hand edits, the library (cache and catalogue) and the game folder (read
    only)."""

    recipe: Recipe
    library: Path
    install: Path
    map_entry: MapEntry | None = None
    edits: list[Edit] = field(default_factory=list)

    @property
    def cache(self) -> Path:
        return self.library / "cache"


@dataclass
class BuildResult:
    out: Path
    places: list[str]
    findings_note: str
    layers: dict[str, Any]
    """Every layer the build made, by its name in the build (the spike script's shots
    read them)."""
    requires: dict[str, Any] = field(default_factory=dict)
    """What the map needs in the game copy to load (``map_requirements``); recorded in
    the build's manifest."""
    building_preset: dict[str, str] = field(default_factory=dict)
    """The building preset the build used and what chose it (the manifest records it)."""
    country: dict[str, str] = field(default_factory=dict)
    """The country and region of the map's centre (``fetch.country``), empty when its
    data was fetched before the country was a source (the manifest records it)."""
    resumed: bool = False
    """Stored stage results were used: only the stages after ``resumed_from`` ran."""
    resumed_from: str | None = None
    """The stored cut the build carried on from (``stages.CUTS``), or None."""


def run(
    opts: BuildOptions,
    inputs: BuildInputs,
    out: Path,
    *,
    log: BuildLog,
    progress: Progress,
    source: str,
    stages: gstages.StageStore | None = None,
    reads: dict[str, list[str]] | None = None,
) -> BuildResult:
    """Build the map folder ``out`` (created; it must not exist). ``source`` is
    recorded in ``findings.json``. Long loops beat (``saearth.heartbeat``), so the stop
    check also runs inside a stage.

    With ``stages`` (the map's stored stage results) the world is taken from the store
    when nothing it was built from has changed, and stored for the next build when it
    is built (``saearth.build.stages``); ``reads`` is the build's record of the map data
    read (``cached.recording``), which then gets the stored world's reads."""
    from saearth import heartbeat

    with heartbeat.hooked(progress.pulse):
        return _run(
            opts, inputs, out, log=log, progress=progress, source=source, stages=stages, reads=reads
        )


AUDIT_ENV = gtilestore.AUDIT_ENV
"""Set to 1 for the reuse audit (developers): a build that carries on from stored work
also runs the stages it skipped, from nothing, through a store of its own into a
folder beside its output, and fails when the state at the cut or any output file
differs (``_audit_reuse``). It takes the time of a full build more."""


class ReuseAuditError(RuntimeError):
    """The reuse audit found stored work that differs from a fresh run: a key misses an
    input."""


def _run(
    opts: BuildOptions,
    inputs: BuildInputs,
    out: Path,
    *,
    log: BuildLog,
    progress: Progress,
    source: str,
    stages: gstages.StageStore | None = None,
    reads: dict[str, list[str]] | None = None,
    capture: dict[str, Any] | None = None,
) -> BuildResult:
    """``capture`` (the reuse audit's fresh run): {"cut": a cut} gets that cut's state
    digests and module state under the cut's name."""
    import os

    opts = opts.normalised()
    for line in opts.notes():
        log.note(line)
    # Per-map script settings (start money, weapon tiers) from the recipe: checked
    # before the long stages, used by the script.
    from saearth.scm.settings import ScriptSettings

    script_settings = ScriptSettings.from_recipe(inputs.recipe.settings)
    start_money = script_settings.start_money if opts.start_money is None else opts.start_money
    # The fuel stations of a map are kept per process by map id: a build in a
    # long-running engine must read the map's picks of now, not of its last build.
    fuelglue.clear_cache()
    # The world (every stage before the shops) sees only what it uses, so a change to
    # the script's inputs never makes stored world work wrong; each earlier cut sees
    # less again (``stages.cut_views``).
    world_opts, world_inputs = gstages.world_view(opts, inputs)
    views = gstages.cut_views(world_opts, world_inputs)
    keys = gstages.cut_keys(views) if stages is not None else {}
    cuts = gstages.CUTS
    start = 0
    restored = None
    if stages is not None:
        for i in reversed(range(len(cuts))):
            if stages.check(cuts[i], keys[cuts[i]]).usable:
                restored = stages.load(cuts[i], out)
                start = i + 1
                break
    mark = len(log.entries)
    state: dict[str, Any] = {}
    inherit: list[list[Any]] = []
    audit_from = None
    if restored is not None:
        assert stages is not None
        state = restored.state
        log.entries.extend(restored.log_entries)
        if reads is not None:
            for source_id, digests in restored.reads.items():
                reads.setdefault(source_id, []).extend(digests)
        services.restore_state(restored.extra)
        inherit = stages.rows(cuts[start - 1])
        if os.environ.get(AUDIT_ENV, "").strip() not in ("", "0"):
            from saearth.build import statedigest

            audit_from = (
                cuts[start - 1],
                statedigest.digests(state, stages.places(out))[0],
                dict(restored.extra),
            )
    head_layers: dict[str, Any] | None = {} if stages is None else None
    # The terrain tiles are kept by the digest of their own inputs in the stored work.
    tile_where = (
        gtilestore.Where(
            stages.dir / gtilestore.STORE_DIR,
            keys[gstages.WORLD]["code"],
            keys[gstages.WORLD]["libraries"],
        )
        if stages is not None
        else None
    )
    opened_all: set[str] = set()
    saving = stages is not None
    for i in range(start, len(cuts)):
        cut = cuts[i]
        segment = _SEGMENTS[cut]
        cut_opts, cut_inputs = views[cut]
        with gstages.watching_opens() as opened:
            produced = segment(
                cut_opts,
                cut_inputs,
                out,
                log=log,
                progress=progress,
                source=source,
                **{k: v for k, v in state.items() if k in _SEGMENT_TAKES[cut]},
                **({"tile_store": tile_where} if cut == gstages.WORLD else {}),
            )
        opened_all |= opened
        if head_layers is not None:
            head_layers.update(produced)
        # The names the later stages read: a name a stage set wins over the one it was
        # handed, as in one function.
        merged = {**state, **produced}
        del produced
        state = {name: merged[name] for name in _CUT_STATE[cut] if name in merged}
        del merged
        if saving:
            assert stages is not None
            allowed = gstages.DIRECT_READS[cut]
            direct = stages.keyed_opened(opened_all) if allowed is not None else set()
            if direct - (allowed or set()):
                _log.warning(
                    "the %s cut of this build is not stored: its stages read %s themselves",
                    cut,
                    sorted(direct),
                )
                continue
            try:
                stages.save(
                    cut,
                    keys[cut],
                    state=state,
                    out=out,
                    opened=opened_all,
                    inherit=inherit,
                    log_entries=log.entries[mark:],
                    reads={k: sorted(set(v)) for k, v in (reads or {}).items()},
                    extra=services.state_extra(),
                )
                # The later stages run on the stored state, as a build that takes it
                # from the store does: both give the same bytes.
                state = stages.load_state(cut)
            except Exception:
                _log.warning("the %s cut of this build could not be stored", cut, exc_info=True)
                saving = False
        if capture is not None and capture.get("cut") == cut:
            from saearth.build import statedigest

            where = stages.places(out) if stages is not None else [("out", str(out))]
            capture[cut] = (statedigest.digests(state, where), services.state_extra())
    result = _finish(
        opts,
        inputs,
        out,
        log=log,
        progress=progress,
        source=source,
        script_settings=script_settings,
        start_money=start_money,
        head_layers=head_layers,
        **state,
    )
    result.resumed = restored is not None
    result.resumed_from = cuts[start - 1] if restored is not None else None
    if audit_from is not None:
        assert stages is not None
        _audit_reuse(
            opts,
            inputs,
            out,
            log=log,
            progress=progress,
            source=source,
            stages=stages,
            audit_from=audit_from,
        )
    return result


def _audit_reuse(
    opts: BuildOptions,
    inputs: BuildInputs,
    out: Path,
    *,
    log: BuildLog,
    progress: Progress,
    source: str,
    stages: gstages.StageStore,
    audit_from: tuple[str, dict[str, str], dict[str, Any]],
) -> None:
    """The reuse audit (``AUDIT_ENV``): the build in ``out`` carried on from the stored
    cut ``audit_from[0]``, whose state had the digests ``audit_from[1]``. Runs every
    stage again from nothing, through a store of its own, into a folder beside ``out``,
    and raises ``ReuseAuditError`` when the state at that cut, the module state kept
    with it, the files it was made from (a file read now that the stored cut does not
    watch) or any output file differs."""
    import shutil

    from saearth.build import compare, statedigest
    from saearth.build.log import logging_to
    from saearth.build.manifest import output_files

    cut, stored_digests, stored_extra = audit_from
    fresh_out = out.with_name(out.name + ".audit")
    fresh_dir = out.with_name(out.name + ".audit-store")
    for folder in (fresh_out, fresh_dir):
        shutil.rmtree(folder, ignore_errors=True)
    fresh_dir.mkdir(parents=True)
    store = gstages.StageStore(fresh_dir, stages.roots, stages.keyed)
    capture: dict[str, Any] = {"cut": cut}
    scratch = BuildLog()
    try:
        with logging_to(scratch), cached.recording():
            _run(
                opts,
                inputs,
                fresh_out,
                log=scratch,
                progress=Progress(None, progress._check),
                source=source,
                stages=store,
                capture=capture,
            )
        (fresh_digests, shared), fresh_extra = capture[cut]
        names = statedigest.differing(stored_digests, fresh_digests)
        stored_rows = {(r[0], r[1]) for r in stages.rows(cut)}
        unwatched = sorted(
            f"{r[0]}/{r[1]}" for r in store.rows(cut) if (r[0], r[1]) not in stored_rows
        )
        files = compare.compare_files(output_files(out), output_files(fresh_out), limit=20)
    finally:
        shutil.rmtree(fresh_out, ignore_errors=True)
        shutil.rmtree(fresh_dir, ignore_errors=True)
    problems = []
    if names:
        problems.append(f"state at the {cut} cut differs in {names}")
    if fresh_extra != stored_extra:
        problems.append(f"the services module state kept at the {cut} cut differs")
    if unwatched:
        problems.append(f"files read before the {cut} cut that it does not watch: {unwatched}")
    if not files["equal"]:
        problems.append(
            f"output differs: {files['differ_count']} files differ "
            f"({[d['path'] for d in files['differ']]}), {files['only_in_a_count']} only in "
            f"the build ({files['only_in_a']}), {files['only_in_b_count']} only in the fresh "
            f"run ({files['only_in_b']})"
        )
    if problems:
        raise ReuseAuditError("reuse audit: " + "; ".join(problems))
    log.note(
        f"reuse audit: carried on from the {cut} cut; a fresh run of every stage gave the "
        f"same state at the cut ({len(fresh_digests)} names) and the same "
        f"{files['a']['files']} output files"
        + (f"; arrays that are views of each other at the cut: {shared}" if shared else "")
    )


def _terrain(
    opts: BuildOptions,
    inputs: BuildInputs,
    out: Path,
    *,
    log: BuildLog,
    progress: Progress,
    source: str,
) -> dict[str, Any]:
    """The stages up to the road surface: the ground, roads, water, flood banks and
    the road surface. Returns its locals; the later stages take the ones they use
    (``_TERRAIN_STATE``). Writes nothing into ``out``."""
    opts = opts.normalised()
    install = str(inputs.install)
    library = str(inputs.library)
    recipe = inputs.recipe
    # Module state of the glue from an earlier build in this process (generated
    # buildings of service picks, replacements of picks without an entrance) must not
    # leak into this one.
    services.clear_state()
    progress.stage("elevation")
    # The plugin's streaming budget: a per-map setting (docs/spikes/26).
    streaming_settings = mapsettings.StreamingSettings(
        int(
            opts.streaming_mb
            if opts.streaming_mb is not None
            else (recipe.settings or {}).get(
                "streaming_memory_mb", mapsettings.DEFAULT_STREAMING_MB
            )
        )
    )
    frame = LocalFrame(*recipe.center)
    extent = (-coords.CORE_HALF_M, coords.CORE_HALF_M)
    dem = cached.elevation(Path(library) / "cache", frame, extent)
    real = sample_heights(frame, dem, extent, SPACING)
    original = real.copy()
    core_origin = (-coords.CORE_HALF_M, -coords.CORE_HALF_M)
    # The sea (docs/spikes/81): read once for the water, the datum and the scenic ring.
    sea_rings: tuple = ()
    if opts.water:
        found_sea = cached.sea_data(Path(library) / "cache", frame, extent, opts.ring_km)
        if found_sea is None:
            log.note(
                "sea: not downloaded for this map (its data was fetched before the sea "
                "was a source); any sea is drawn as land"
            )
        else:
            sea_rings = found_sea.rings
            log.note(f"sea: {found_sea.count} ocean pieces, {len(sea_rings)} rings")
    # The map's biome and its farmland (docs/spikes/57-biomes-and-farmland.md).
    biome, biome_note = farmglue.choose_biome(
        recipe, opts, library=library, frame=frame, extent=extent
    )
    log.note(biome_note)
    # The country and region (task BL-1) and the locale they pick (BL-2).
    place = cached.country_data(Path(library) / "cache", frame, extent, *recipe.center)
    locales = load_locales()
    if place is None:
        log.note(
            "country: not downloaded for this map (the locale and driving side come from "
            "the map's settings, or the defaults)"
        )
    else:
        log.note(f"country: {place.describe()} ({COUNTRY_SOURCE})")
    # The map's own locale setting wins (BL-3); without it the choice is as before.
    locale, locale_why = locales.for_map(map_locale(recipe.settings), place)
    log.note(
        f"locale: {locale.name} ({locale_why})"
        if locale is not None
        else "locale: none (no locale table)"
    )
    locale_markings = (locale.markings if locale is not None else None) or (
        groadlook.DEFAULT_MARKINGS
    )
    # The building preset: the recipe's or user's choice, else the locale's for the biome,
    # else the default (spike 65, BL-2).
    preset_name, preset_why = farmglue.preset_for(opts, biome, locale)
    opts = opts.model_copy(update={"building_preset": preset_name})
    log.note(f"building preset: {preset_name} ({preset_why})")
    # A region's own ground looks (the dry yards of a Mediterranean town) win over its
    # biome's (docs/spikes/96).
    biome, ground_note = farmglue.with_preset_ground(biome, preset_name)
    if ground_note:
        log.note(ground_note)
    side_set = "driving_side" in (recipe.settings or {})
    log.note(
        f"driving side: {opts.driving_side} ({'the map setting' if side_set else 'the default'})"
        + ("" if opts.right_hand else "; the runtime plugin keeps the traffic left of its paths")
    )
    if place is not None and opts.right_hand and locales.drives_left(place.country):
        log.note(
            f"country: traffic in {place.country} drives on the left, but this map's "
            "driving side is right"
        )
    farm_layout = farm_layer = farm_features = None
    sites = None
    air_surface = None
    air_grade = None
    air_keep = ()
    air_note = "no airfield surface"
    if opts.airfield or opts.parked:
        sites = mapextras.fetch_vehicle_sites(frame, extent, library)
    if opts.airfield:
        # Levelled once on the elevation so the roads grade onto the airfield level, and
        # again after road grading so the airfield wins inside its strips and aprons.
        air_surface = gpark.airfield_surface(sites)
        air_keep = gair.keep_out_edges(air_surface)
        air_grade = gair.grade_airfield(real, SPACING, core_origin, air_surface)
        real = air_grade.heights
    road_graph = None
    graded = None
    road_meshes = None
    structures = None
    ride = None
    road_note = "no roads"
    # Hand edits of the library map named like the recipe (override log, rule 7).
    map_entry, map_edits = inputs.map_entry, inputs.edits
    graph_before_clean = None
    bridge_step = None
    sep_plan = SeparationPlan()
    edit_orphans = ()
    water_decks = WaterDeckPlan()
    rails, water_lines, lines_note = (), (), "no railways (no --roads)"
    rail_build = None
    road_cap_findings: tuple = ()  # road grading beyond the cap (spike 54)
    pool_findings: tuple = ()  # optional placements thinned for the game's pools (spike 59)
    # Mapped building outlines: a river buffered from its centreline never covers one
    # (docs/spikes/46). Same inputs as the buildings stage, so the same footprints.
    # The car parks' fit keeps off the same outlines (a store's roof is in the ground).
    water_dry: tuple = ()
    if opts.buildings and (opts.water or opts.props or opts.parked):
        gone = deleted_features(inputs.edits, BUILDINGS_LAYER)  # hand edits (rule 7)
        water_dry = tuple(
            b.outer
            for b in build_buildings(
                cached.building_data(
                    Path(library) / "cache", frame, extent, opts.buildings_source
                ).raw,
                frame,
                extent,
            ).buildings
            if not b.machine and b.id not in gone and (b.osm_ref is None or b.osm_ref not in gone)
        )
    roads_heights = None
    progress.stage("roads")
    if opts.roads:
        cache = Path(library) / "cache"
        raw = cached.road_data(cache, frame, extent).raw
        edited = apply_road_edits(build_graph(raw, frame, extent).graph, map_edits)
        edit_orphans = edited.orphans
        graph_before_clean = edited.graph
        road_graph = clean_graph(edited.graph, right_hand=opts.right_hand).graph
        road_extra = [f"{len(edited.applied)} hand edits applied, {len(edit_orphans)} not"]
        if not opts.mapped_widths:
            # Stopgap until the plugin sets the lane spacing: roads at least as wide as
            # the game's lanes (docs/spikes/10-drivable-roads.md).
            road_graph, widen_step = widen_for_game_lanes(road_graph)
            road_extra.append(f"{len(widen_step.changed)} roads widened for the game's lanes")
        # Bridges with nothing under them (no drop, nothing beneath) are road. Railways
        # and drains count as beneath (docs/spikes/14-bridges-and-findings.md).
        lines = None
        if opts.water:
            lines = gwater.build_water_bodies(
                cached.water_data(cache, frame, extent).raw,
                frame,
                extent,
                dry_rings=water_dry,
                terrain=(original, SPACING, core_origin),
                sea=sea_rings,
            )
        rails, water_lines, lines_note = needslook.beneath_lines(cache, frame, extent, lines)
        road_graph, bridge_step = ground_shallow_bridges(
            road_graph,
            real,
            SPACING,
            (-coords.CORE_HALF_M, -coords.CORE_HALF_M),
            under=rails + water_lines,
        )
        road_extra.append(f"{len(bridge_step.notes)} bridge chains built as road ({lines_note})")
        # Decks follow the mapped water, culverts under short crossings (docs/spikes/46).
        road_graph, water_decks = plan_water_decks(road_graph, lines)
        road_extra.append(water_decks.note())
        # Grade separation: decks get headroom over what passes beneath, on ramps.
        road_graph, sep_plan = plan_grade_separations(road_graph, rails)
        rail_pins = []
        if opts.rail:
            # The railway is planned on the ground as graded so far (metres) and the beds
            # are graded in before the roads, so road decks over the line get their
            # headroom over the bed and level crossings are pinned to the ballast top.
            rail_build = railway.plan(
                frame,
                extent,
                library,
                real,
                SPACING,
                road_graph,
                map_edits,
                opts.rail_height,
            )
            if rail_build is not None:
                real, rail_grade_note = railway.grade(real, rail_build, SPACING)
                rail_build.note += f"; beds graded before roads: {rail_grade_note}"
                rail_pins = rail_build.pins
        # Draped roads (default): graded here, the ground settled under them on the final
        # grid below. --no-drape: the ground sunk under the road surface, skirts.
        graded = grade_terrain(
            real,
            SPACING,
            (-coords.CORE_HALF_M, -coords.CORE_HALF_M),
            road_graph,
            road_clearance_m=ROAD_CLEARANCE_M if opts.no_drape else None,
            separations=sep_plan.separations,
            pins=rail_pins,
        )
        # Off the road the ground keeps its terrain beyond the cap (docs/spikes/54).
        road_cap = groadcap.cap_grading(real, graded, road_graph)
        graded, road_cap_findings = road_cap.grade, road_cap.findings
        road_extra.append(road_cap.note())
        short = sum(1 for r in graded.separations if not r.met)
        road_extra.append(
            f"{len(graded.separations)} grade separations ({short} short of headroom), "
            f"{len(sep_plan.invented)} decks invented or lengthened, "
            f"{len(sep_plan.at_grade)} unresolved at-grade crossings"
        )
        if air_surface is not None:
            air_grade = gair.grade_airfield(graded.heights, SPACING, core_origin, air_surface)
            graded = dataclasses.replace(graded, heights=air_grade.heights)
        real = graded.heights
        # The ground as the roads left it: what the later stages move, they own (the car
        # parks keep off it).
        roads_heights = np.array(graded.heights, copy=True)
    progress.stage("water")
    water = None
    water_bodies = None
    water_carve = None
    water_sites = None
    water_note = "no water"
    if opts.water:
        # Order: roads graded first (above), then the beds are carved into that grid and
        # the water rectangles fitted; levels come from the elevation before grading.
        cache = Path(library) / "cache"
        origin_xy = (-coords.CORE_HALF_M, -coords.CORE_HALF_M)
        bodies = gwater.build_water_bodies(
            cached.water_data(cache, frame, extent).raw,
            frame,
            extent,
            dry_rings=water_dry,
            terrain=(original, SPACING, core_origin),
            sea=sea_rings,
        )
        water_bodies = bodies
        if graded is None:
            graded = grade_terrain(real, SPACING, origin_xy, RoadGraph((), ()))
        # The mapped slipways and piers (the parking fetch's features).
        try:
            water_sites = (
                sites
                if sites is not None
                else mapextras.fetch_vehicle_sites(frame, extent, library)
            )
        except Exception as exc:  # the sites data is not downloaded: no slipways, no piers
            log.note(f"slipways and piers: no site data ({type(exc).__name__})")
        # Slipways run into the water (docs/spikes/102): graded down, not protected.
        # Levels, carve and cover; a river the stock limits cannot draw whole gets
        # fewer, longer reaches (``water.fit_water``).
        fit = gwater.fit_water(
            bodies,
            original,
            SPACING,
            origin_xy,
            graded,
            road_graph or RoadGraph((), ()),
            slipways=mapextras.slipway_ids(water_sites),
        )
        levels, carve, water = fit.levels, fit.carve, fit.cover
        water_carve = carve
        graded = water.grade
        real = graded.heights
        water_note = (
            f"water: {len(bodies.bodies)} bodies, {len(levels.regions)} levels "
            f"({', '.join(f'{r.level_m:.1f}' for r in levels.regions[:6])}...), "
            f"{len(water.rects)} quads (stock limit 301), {water.unique_corners} corners "
            f"(1021), {water.block_entries} block entries (701), dropped "
            f"{len(water.dropped_regions)} small pieces; narrow streams: "
            f"{len(water.creeks)} creek reaches drawn as ground, {len(water.channels)} "
            f"channel reaches ({len(water.channels_as_creeks)} of them left out for the "
            f"stock limits and drawn as creek beds); {mapextras.slipway_note(water)}"
            f"; rapids between reaches: {len(water.ramps)} drawn"
            + (
                f", {len(water.ramps_left_out)} not ("
                + "; ".join(f"{n}: {why}" for n, why in water.ramps_left_out[:4])
                + ")"
                if water.ramps_left_out
                else ""
            )
            + (
                f", {len(levels.ramp_notes)} joints without one ("
                + "; ".join(levels.ramp_notes[:4])
                + ")"
                if levels.ramp_notes
                else ""
            )
            + f"; {carve.bank_nodes} bank nodes graded back"
            + (f"; {fit.note()}" if fit.steps else "")
        )
    # Piers over the water (docs/spikes/81): their decks, and the buildings on them.
    pier_plan = None
    if water_carve is not None:
        pier_sites = water_sites
        if pier_sites is not None:
            pier_plan = gpiers.plan_piers(
                pier_sites.areas_of("pier"), pier_sites.lines_of("pier"), water_carve.levels
            )
            log.note(pier_plan.note())
    if rail_build is not None and graded is not None:
        # Rails win over terrain: the beds again, after road grading and water carving.
        bed_heights, rail_grade_note = railway.grade(graded.heights, rail_build, SPACING)
        graded = dataclasses.replace(graded, heights=bed_heights)
        real = graded.heights
        rail_build.note += f"; beds graded again after roads and water: {rail_grade_note}"
    progress.stage("banks")
    bank_note = "no flood banks (--no-banks)"
    bank_grade = None
    if not opts.no_banks and graded is not None:
        # Levees the elevation data cannot show (docs/spikes/23-streetscape-ground.md).
        bank_heights, bank_note, bank_grade = streetglue.grade_banks(
            graded.heights,
            SPACING,
            core_origin,
            frame,
            extent,
            library,
            road_graph,
            water,
            map_edits,
            opts.building_preset,
        )
        graded = dataclasses.replace(graded, heights=bank_heights)
        real = graded.heights
    # Ways out of the water (docs/spikes/34): beaches where a swimmer would be trapped.
    beach_plan = traps_before = traps_after = None
    exits_note = "no water exits (--no-water-exits or no water)"
    if opts.water_exits and water is not None and graded is not None:
        graded, beach_plan, traps_before, exits_note = edgeglue.water_exits(
            graded, water, water_carve, rail_build, SPACING, core_origin
        )
        real = graded.heights
    if (opts.farmland and biome.farmland) or (opts.land_cover and biome.cover):
        farm_layout, farm_layer, farm_features, farm_note = farmglue.plan_layout(
            biome if opts.farmland else farmglue.without_fields(biome),
            library,
            frame,
            extent,
            road_graph,
            water_bodies,
            land_cover=opts.land_cover,
        )
        log.note(farm_note)
    car_parks = None
    if graded is not None and (opts.props or opts.parked):
        # Car parks (docs/spikes/102, item 6): each mapped lot graded to an even surface.
        # After the roads, the water, the rail beds, the flood banks and the ways out of
        # the water, whose ground wins; before the road surface is laid and before the
        # buildings, which stand on what the lots leave.
        t_lots = time.time()
        moved_since = (
            np.abs(np.asarray(graded.heights, dtype=np.float64) - roads_heights) > 1e-4
            if roads_heights is not None
            else None
        )
        graded, car_parks, car_park_note = mapextras.grade_car_parks(
            frame,
            extent,
            library,
            graded,
            road_graph,
            air_surface,
            SPACING,
            core_origin,
            moved_since,
            water_dry,
        )
        real = graded.heights
        log.note(f"{car_park_note}; {time.time() - t_lots:.1f} s")
    progress.stage("road_surface")
    if road_graph is not None and graded is not None:
        surface = None
        if not opts.no_drape:
            # The road surface's pieces made once, for the settle and the meshes.
            surface = settled_surface_pieces(road_graph, graded, section=opts.road_section)
            graded = settle_ground_under_roads(
                road_graph, graded, section=opts.road_section, shared=surface
            )
            real = graded.heights
        if rail_build is not None:
            bed_heights, rail_settle_note = railway.settle(graded.heights, rail_build, SPACING)
            graded = dataclasses.replace(graded, heights=bed_heights)
            real = graded.heights
            rail_build.note += f"; {rail_settle_note}"
        road_meshes = build_road_meshes(
            farmglue.track_graph(road_graph, farm_layout, log),
            graded,
            drape=not opts.no_drape,
            section=opts.road_section,
            shared=surface,
        )
        surface = None
        ride, ride_note = needslook.ride_report(road_graph, graded, road_meshes)
        if not opts.no_structures and road_meshes.section == "level":
            # Bridges and roadside (docs/spikes/21-bridges-and-motorways.md).
            t_struct = time.time()
            struct_beds = (
                [] if rail_build is None else list(rail_build.beds or rail_build.plan.beds)
            )
            struct_kwargs = dict(
                style=gbridges.load_structure_style(opts.building_preset),
                rail_bridges=gbridges.rail_bridges_from_beds(
                    [b for b in struct_beds if rail_build is None or b.id not in rail_build.no_deck]
                ),
                rail_beds=[(b.id, b.points, b.width_m) for b in struct_beds if not b.bridge],
                rail_portals=() if rail_build is None else rail_build.plan.portals,
                guardrails=not opts.no_guardrails,
                right_hand=opts.right_hand,
            )
            struct_input = (road_graph, graded, road_meshes)
            # Kept for the guardrails opened at forecourts in the buildings stage.
            struct_reuse = gbridges.StructureReuse()
            structures = gbridges.build_structures(
                *struct_input, **struct_kwargs, reuse=struct_reuse
            )
            road_extra.append(
                f"structures: {len(structures.piers)} piers, {structures.abutments} abutments, "
                f"{structures.parapet_m:.0f} m parapet, {structures.guardrail_m:.0f} m guardrail "
                f"{dict(structures.guardrail_by_rule)}, {structures.rail_decks} rail decks, "
                f"{structures.walkways} walkways ({structures.deck_crossings} footway crossings "
                f"on a deck not drawn), {len(structures.lamps)} lamps, "
                f"{structures.triangles} render + {structures.collision_triangles} collision "
                f"triangles in {len(structures.tiles)} tiles, {len(structures.notes)} notes, "
                f"{time.time() - t_struct:.1f} s"
            )
        road_extra.append(
            f"{opts.road_section} sections, {road_meshes.verge_triangles} verge triangles, "
            f"{road_meshes.verge_held} edge points whose verge could not reach the ground"
        )
        road_extra.append(ride_note)
        road_note = (
            f"roads: {len(road_graph.edges)} edges, {len(road_meshes.tiles)} tiles with road "
            f"surface, {len(road_meshes.decks)} with bridge decks, grading moved ground by "
            f"up to +{graded.max_raise_m:.1f} / -{graded.max_cut_m:.1f} m "
            f"(sunk under roads by up to {graded.max_sink_m:.1f} m); "
            f"{'draped' if road_meshes.draped else 'skirted'}: "
            f"{road_meshes.surface_triangles} surface + {road_meshes.skirt_triangles} skirt "
            f"triangles, {road_meshes.held_vertices} vertices held; " + "; ".join(road_extra)
        )
    air_meshes = None
    if air_grade is not None:
        final = graded.heights if graded is not None else real
        air_meshes = gair.airfield_meshes(air_grade, final)
        air_note = mapextras.airfield_note(air_grade, air_meshes)
    return locals()


def _streets(  # type: ignore[no-untyped-def]
    opts: BuildOptions,
    inputs: BuildInputs,
    out: Path,
    *,
    log: BuildLog,
    progress: Progress,
    source: str,
    preset_name=None,
    air_keep=None,
    core_origin=None,
    extent=None,
    farm_layout=None,
    frame=None,
    graded=None,
    pier_plan=None,
    rail_build=None,
    real=None,
    ride=None,
    road_graph=None,
    road_meshes=None,
    struct_input=None,
    struct_kwargs=None,
    struct_reuse=None,
    structures=None,
    water=None,
    water_bodies=None,
) -> dict[str, Any]:
    """The buildings and the streetscape (with the fuel and map-edge plans), on the
    state of ``_terrain``. Returns its locals; the later stages take the ones they use
    (``_STREETS_STATE``). Writes nothing into ``out``."""
    del source
    opts = opts.normalised().model_copy(update={"building_preset": preset_name})
    install = str(inputs.install)
    library = str(inputs.library)
    recipe = inputs.recipe
    map_entry, map_edits = inputs.map_entry, inputs.edits
    progress.stage("buildings")
    building_meshes = None
    street_prepared = None
    facade_plan = None
    standin_plan = None
    spray_set, spray_cat, spray_rule = None, None, None
    spray_placed, spray_unplaced = (), ()
    spray_pad_nodes: frozenset[tuple[int, int]] = frozenset()
    forecourts: list[Any] = []
    forecourt_note = "no forecourts"
    fuel_planned = False
    spray_note = "no stand-in garages"
    standin_cat = None
    standin_floors = {}
    standin_note = "no stand-ins"
    custom_plan = None  # the user's own models in place of buildings (decision 0017)
    custom_floors: dict[str, float] = {}
    custom_skirt_tops: dict[str, float] = {}
    custom_note = "custom models: none"
    building_set = None
    garage_pre: dict[str, Any] = {}  # safe houses' real garages (docs/spikes/46)
    store_garage_picks: frozenset[str] = frozenset()  # garage services in shopping centres
    door_fronts = None  # the fronts doors are found on (facades' fronts and sign fronts)
    biz_plan = None
    biz_sites = []
    sign_plan = None
    sign_note = "no name signs"
    biz_textures, biz_looks = [], {}
    biz_parts, sign_parts = {}, {}
    atlas_plan = None
    sign_txds = {}
    entrance_note = "no mapped entrances used"
    built: list = []  # the footprints the build keeps (restart points stand outside them)
    building_loss_items: list = []  # footprints not drawn as themselves (spike 54)
    building_note = "no buildings"
    if opts.buildings:
        # On the final grid: after road grading and water carving.
        # --buildings-source (docs/spikes/15-overture-buildings.md); osm is the earlier path.
        from saearth.generate.building_clean import clean_machine_footprints, drop_bridge_structures

        b_inputs = cached.building_data(
            Path(library) / "cache", frame, extent, opts.buildings_source
        )
        building_set = build_buildings(b_inputs.raw, frame, extent)
        if opts.buildings_source == "overture":
            # Machine-derived footprints: squared, thinned, de-duplicated, off roads.
            keep_off = road_graph if not air_keep else gair.keep_out_graph(air_keep, road_graph)
            if rail_build is not None:
                keep_off = gair.keep_out_graph(rail_build.keep, keep_off)
            building_set = clean_machine_footprints(building_set, keep_off, water_bodies).buildings
        # Buildings mapped as a bridge with a road bridge through them (docs/spikes/81).
        building_set, bridge_buildings = drop_bridge_structures(building_set, road_graph)
        if bridge_buildings:
            log.note(f"bridge structures left out: {[bid for bid, _ in bridge_buildings]}")
        # Hand edits of heights, storeys and building values (docs/spikes/60).
        from saearth.generate.building_edits import apply_building_edits

        edited_b, b_applied, b_orphans = apply_building_edits(building_set.buildings, map_edits)
        if b_applied or b_orphans:
            building_set = dataclasses.replace(building_set, buildings=tuple(edited_b))
            log.note(f"building edits: {len(b_applied)} applied, orphans {b_orphans}")
        log.note(b_inputs.describe())
        log.note("building credits: " + " ".join(b_inputs.credits(building_set)))
        if opts.facades and not opts.no_business:
            # Service picks that read as businesses; empty lots get a building
            # (docs/spikes/26-businesses-and-signs.md).
            biz_plan, with_generated = bizfronts.plan_business(
                map_entry, building_set.buildings, road_graph, opts.building_preset, extent
            )
            building_set = dataclasses.replace(building_set, buildings=tuple(with_generated))
            log.note(biz_plan.note)
        typing = None
        to_decide = building_set.buildings
        if opts.facades:
            # Classes from land use and the regional preset (docs/spikes/18-facades.md).
            prop_raw = cached.prop_data(Path(library) / "cache", frame, extent).raw
            preset_obj = facades.load_building_preset(opts.building_preset)
            areas = facades.land_use_areas(prop_raw, frame, extent, preset_obj)
            areas += farmglue.typing_areas(farm_layout, building_set, areas, log)
            # Shopping centres: car parks, shop points and hand-set building values
            # (docs/spikes/99).
            park_feats = shopnames.parking_features(prop_raw, frame, extent)
            park_rings = (
                [a.rings for a in park_feats.areas_of("parking")] if park_feats is not None else []
            )
            shop_pts: list[Any] = []
            if preset_obj.retailpark is not None:
                from saearth.build.glue.business import load_places
                from saearth.generate.retail_parks import shop_points

                try:
                    shop_pts = shop_points(load_places(library, frame, extent))
                except Exception as exc:  # no points of interest cached: land use only
                    log.note(f"shopping centres: no shop points ({exc})")
            typing = facades.type_buildings(
                building_set,
                road_graph,
                areas,
                opts.building_preset,
                parking=park_rings,
                shops=shop_pts,
                edited=edited_building_values(map_edits),
            )
            to_decide = typing.buildings
            building_set = dataclasses.replace(building_set, buildings=tuple(to_decide))
        decided = gbuildings.decide_heights(
            to_decide,
            max_storeys=facades.storey_caps(typing.preset) if typing is not None else None,
        )
        roof_override = facades.roof_rules(typing.preset) if typing is not None else None
        roof_result = gbuildings.decide_roofs(decided.buildings, rules=roof_override)
        roofed = roof_result.buildings
        if roof_result.rows:
            # ridge=along_row (docs/spikes/90-terrace-ridges.md).
            log.note(f"attached pitched roofs under ridge=along_row: {dict(roof_result.rows)}")
        removed = deleted_features(map_edits, BUILDINGS_LAYER)  # hand edits (findings fixes)
        roofed = [
            b
            for b in roofed
            if b.id not in removed and (b.osm_ref is None or b.osm_ref not in removed)
        ]
        if typing is not None and not opts.no_streetscape:
            # Mapped entrances become the doors (docs/spikes/23-streetscape-ground.md).
            roofed, entrance_note = streetglue.match_entrances(
                roofed, typing.fronts, frame, extent, library
            )
        if typing is not None:
            # A big store's main entrance on its car-park front, unless one is mapped
            # (docs/spikes/99).
            from saearth.generate.retail_parks import store_entrances

            roofed, n_store_doors = store_entrances(roofed, typing.fronts)
            entrance_note += f"; {n_store_doors} big stores take their entrance on the car park"
        # The fronts every door is found on: the facades' fronts, and a sign front for a
        # building with no street in reach (docs/spikes/35, 102).
        door_fronts = typing.fronts if typing is not None else None
        n_sign_fronts = 0
        if typing is not None and opts.sign_fronts:
            door_fronts, n_sign_fronts = shopnames.fronts_with_sign_fronts(
                typing.fronts,
                roofed,
                road_graph,
                park_feats,
            )
        if opts.shops:
            # A game shop goes only where the player can walk in (owner, 2026-12-02): a
            # pick with no room for an entrance gives way to the next-ranked candidate
            # of its service, or keeps the business's own front. Decided here, before
            # the fronts are drawn, with the shop doors' own test.
            _settled, settle_note = services.settle_entrances(
                map_entry,
                install,
                roofed,
                road_graph,
                {v for v in opts.shops.split(",") if v},
                fronts=door_fronts,
            )
            log.note(settle_note)
            if biz_plan is not None:
                log.note(
                    bizfronts.apply_entrances(
                        biz_plan, map_entry, roofed, road_graph, fronts=door_fronts
                    )
                )
        if typing is not None and biz_plan is not None:
            from saearth.generate.business import flat_roofs

            biz_sites = bizfronts.business_sites(biz_plan, roofed)
            roofed = flat_roofs(roofed, biz_sites)
            # Real names, matched shops without a door, sign fronts (docs/spikes/35).
            biz_sites, shop_note = shopnames.add_front_only(
                biz_plan,
                map_entry,
                roofed,
                enabled=opts.matched_fronts,
                real_names=opts.shop_names,
                door_services=frozenset(v for v in opts.shops.split(",") if v),
            )
            log.note(shop_note)
        sign_front_map = door_fronts
        if typing is not None and opts.sign_fronts:
            if biz_plan is not None:
                shopnames.style_fronts(biz_plan, sign_front_map)
            log.note(
                f"sign fronts: {n_sign_fronts} buildings without a street front (docs/spikes/35)"
            )
        if typing is not None:
            facade_plan = facades.plan_facades(
                install,
                typing,
                roofed,
                style_hook=bizfronts.style_hook(biz_plan, typing.preset) if biz_plan else None,
                looks=look_overrides(map_edits or ()),
                ground=(real, SPACING, core_origin),
            )
            if opts.standins:
                standin_plan, _, standin_cat = facades.plan_standins(
                    library, install, typing, roofed, real, SPACING, core_origin
                )
                if biz_plan is not None:
                    # Stock exteriors of the services where the lot takes them (docs/spikes/26).
                    from saearth.generate.standins import StandinPlan

                    ext = bizfronts.plan_exteriors(
                        biz_plan,
                        install,
                        standin_cat,
                        roofed,
                        road_graph,
                        extent,
                        real,
                        SPACING,
                        core_origin,
                        fronts=door_fronts,
                        # A building that holds another business keeps its building.
                        places=business.load_places(library, frame, extent),
                        preset_name=opts.building_preset,
                    )
                    log.note(biz_plan.exterior_note)
                    if ext:
                        standin_plan = StandinPlan(
                            standin_plan.placements + tuple(ext), standin_plan.rejected
                        )
                # Level pads, or no stock model on steep ground (docs/spikes/54).
                standin_floors, flat_nodes = facades.flatten_for_standins(
                    real, standin_plan, roofed, road_graph, SPACING, core_origin, standin_cat
                )
                standin_note = (
                    f"stand-ins: {len(standin_plan.placements)} "
                    + ", ".join(
                        f"{p.model} for {p.building_id} (size error {p.size_error:.2f})"
                        for p in standin_plan.placements
                    )
                    + f"; kept the extrusion: {dict(standin_plan.rejected)}; "
                    f"cost {standin_plan.cost()}; {flat_nodes}"
                )
        custom_models = model_overrides(map_edits or ())
        if custom_models:
            from saearth.build.glue import customglue

            custom_plan = customglue.plan(
                map_entry.path if map_entry is not None else None, custom_models, roofed
            )
            custom_plan, custom_floors, custom_note = customglue.ground(
                real,
                custom_plan,
                roofed,
                road_graph,
                SPACING,
                core_origin,
                fronts=(
                    {k: f.direction for k, f in typing.fronts.items()}
                    if typing is not None and typing.fronts
                    else None
                ),
            )
            custom_skirt_tops = dict(custom_plan.skirt_tops)
            custom_ids = {p.building_id for p in custom_plan.placed}
            if standin_plan is not None and custom_ids:
                # The user's model wins over a stock stand-in.
                from saearth.generate.standins import StandinPlan

                standin_plan = StandinPlan(
                    tuple(p for p in standin_plan.placements if p.building_id not in custom_ids),
                    standin_plan.rejected,
                )
            for bid, why in custom_plan.problems:
                custom_note += f"; {bid} keeps its generated look: {why}"
            log.note(custom_note)
        built = list(roofed)
        if opts.garages:
            # Stock Pay 'n' Spray buildings at the picks (docs/spikes/20-shop-doors.md).
            from saearth.generate.spray_garages import place_garage_sets

            # One stock set per garage line with stock=: the Pay 'n' Spray's, and the
            # mod garages' kinds (saearth.scm.modshops), placed in one pass so no two
            # overlap; the first loaded is the default set.
            garage_sets, set_notes = services.load_garage_sets(install, library)
            spray_note = "; ".join(set_notes) or spray_note
            if garage_sets:
                spray_rule, spray_set, spray_cat = garage_sets[0]
                if spray_set is not None:
                    taken_ids = (
                        {p.building_id for p in standin_plan.placements}
                        if standin_plan is not None
                        else set()
                    )
                    set_services = {r.service for r, _, _ in garage_sets}
                    spray_picks, _ = services.picks(map_entry, set_services)

                    def real_ground(x, y):
                        return float(
                            terrain_height(
                                real, SPACING, core_origin, np.array([x]), np.array([y])
                            )[0]
                        )

                    spray_placed, spray_unplaced = place_garage_sets(
                        [
                            p
                            for p in spray_picks
                            if p.candidate is None or p.candidate.building not in taken_ids
                        ],
                        spray_set,
                        roofed,
                        road_graph,
                        real_ground,
                        services=tuple(sorted(set_services)),
                        fronts=door_fronts,
                        sets=services.sets_by_pick(spray_picks, garage_sets),
                    )
                    # Too steep to level under the set and its door: a bay instead.
                    spray_placed, spray_steep = services.steep_sprays(
                        real, spray_placed, SPACING, core_origin
                    )
                    spray_unplaced = (*spray_unplaced, *spray_steep)
                    # A Pay 'n' Spray whose stock building does not fit gets a drive-in
                    # bay built onto the side of its business (docs/spikes/74).
                    garage_pre.update(
                        housesglue.garage_bays(
                            spray_picks,
                            spray_unplaced,
                            roofed,
                            road_graph,
                            real_ground,
                            {k: f.direction for k, f in typing.fronts.items()}
                            if typing is not None
                            else None,
                            park_rings if typing is not None else (),
                            {sp.id: (sp.x, sp.y) for sp in shop_pts}
                            if typing is not None
                            else None,
                            door_fronts=door_fronts,
                        )
                    )
                    built.extend(housesglue.built_buildings(garage_pre))
                    # A garage service in a shopping centre takes its bay or nothing:
                    # never a garage at the store's own door (docs/spikes/99).
                    store_garage_picks = housesglue.store_picks(spray_picks, roofed)
                    spray_pads = services.level_spray_pads(
                        real, spray_placed, road_graph, SPACING, core_origin
                    )
                    spray_pad_nodes = spray_pads.nodes
                    spray_note += (
                        f"; {len(spray_placed)} stand-in garages ("
                        + ", ".join(f"{g.pick_id} shift {g.shift_m:g}" for g in spray_placed)
                        + f"), {spray_pads.changed} ground nodes levelled "
                        + f"({spray_pads.kept} left by a carriageway); not placed: "
                        + (", ".join(f"{i} ({r})" for i, r in spray_unplaced) or "none")
                    )
        if road_meshes is not None and (opts.garages or biz_plan is not None):
            # Paved forecourts and driveways of drive-in businesses, graded into the
            # ground before the buildings stand on it (docs/spikes/30).
            from saearth.build.glue import forecourtglue
            from saearth.generate.business import load_front_table

            fc_table = biz_plan.table if biz_plan is not None else load_front_table()
            forecourts, forecourt_note = forecourtglue.plan_and_grade(
                map_entry,
                fc_table,
                roofed,
                road_graph,
                road_meshes,
                spray_placed,
                real,
                SPACING,
                core_origin,
                protect=spray_pad_nodes,
                skip=housesglue.bay_pick_ids(garage_pre) | store_garage_picks,
            )
            log.note(forecourt_note)
            if structures is not None and forecourts and not opts.no_guardrails:
                # Guardrails open where a forecourt pad or driveway meets the road, as
                # at a side road (docs/spikes/47, report 106): built again with the
                # paved rings as mouths, on the same ground as before (only the
                # guardrails are drawn again: ``StructureReuse``).
                before_m = structures.guardrail_m
                structures = gbridges.build_structures(
                    *struct_input,
                    **struct_kwargs,
                    openings=[r for f in forecourts for r in f.rings()],
                    reuse=struct_reuse,
                )
                log.note(
                    f"guardrails opened at {len(forecourts)} forecourts: "
                    f"{before_m:.0f} m -> {structures.guardrail_m:.0f} m"
                )
        spray_replaced = frozenset(g.building for g in spray_placed if g.building)
        gone_outbuildings: frozenset[str] = frozenset()
        bm_kwargs = dict(
            lod_stride=opts.lod_stride,
            roads=road_graph if not air_keep else gair.keep_out_graph(air_keep, road_graph),
            styles=facade_plan.styles if facade_plan is not None else None,
            looks=facade_plan.looks if facade_plan is not None else None,
            replaced=(
                frozenset(p.building_id for p in standin_plan.placements)
                if standin_plan is not None
                else frozenset()
            )
            | spray_replaced
            | frozenset(custom_floors),
            # A foundation skirt wherever a stock model's floor stands over the ground.
            skirts=(
                {
                    k: (ring, standin_floors[k])
                    for k, ring in facades.standin_rings(standin_plan, standin_cat).items()
                    if k in standin_floors
                }
                if standin_plan is not None and standin_cat is not None
                else {}
            )
            | {
                # The plain skirt starts where the model's own walls end.
                b.id: (
                    np.asarray(b.outer, dtype=np.float64),
                    custom_skirt_tops.get(b.id, custom_floors[b.id]),
                )
                for b in roofed
                if b.id in custom_floors
            },
            # Doors far above a falling street move down their wall (docs/spikes/30).
            door_move_rise_m=(
                load_street_style(opts.building_preset).door_move_rise_m
                if not (opts.no_streetscape or opts.no_long_stairs)
                else 0.0
            ),
        )
        if opts.safe_houses:
            # Safe houses' real garages (a tagged garage or a small outbuilding beside the
            # house) are built as drive-in garages, not solid blocks (docs/spikes/46); a
            # detached house with none gets one built onto or beside it (docs/spikes/74),
            # kept in the building list so later stages leave its ground free.
            def pre_ground(x: float, y: float) -> float:
                return float(
                    terrain_height(real, SPACING, core_origin, np.array([x]), np.array([y]))[0]
                )

            house_pre = housesglue.preselect_garages(
                map_entry,
                roofed,
                road_graph,
                recipe.settings,
                ground=pre_ground,
                fronts=door_fronts,
            )
            # One garage door per safe house: a guessed garage beside a house that has
            # its own is drawn as a shed.
            spare = housesglue.spare_garages(house_pre, roofed)
            if spare:
                roofed = housesglue.with_spare_garages(roofed, spare)
                built = housesglue.with_spare_garages(built, spare)
                if facade_plan is not None:
                    housesglue.without_garage_fronts(facade_plan.styles, spare)
                log.note(
                    f"safe houses: {len(spare)} guessed garages beside a house that has its "
                    "own garage drawn as sheds"
                )
            built.extend(housesglue.built_buildings(house_pre))
            garage_pre = {**garage_pre, **house_pre}
            # A garage built in the place of a house's small outbuilding: the
            # outbuilding is not drawn and no longer stands in the building list.
            gone = housesglue.replaced_outbuildings(house_pre)
            if gone:
                gone_outbuildings = frozenset(gone)
                built = [b for b in built if b.id not in gone]
                log.note(f"safe houses: {len(gone)} garages built in the place of an outbuilding")
            bm_kwargs["replaced"] = (
                frozenset(bm_kwargs["replaced"])
                | {str(f.footprint) for f in garage_pre.values()}
                | gone
            )
        b_origin = (-coords.CORE_HALF_M, -coords.CORE_HALF_M)
        if pier_plan is not None and pier_plan.rects:
            pier_floors = gpiers.building_floors(pier_plan, {b.id: b.centroid for b in roofed})
            if pier_floors:
                bm_kwargs["min_floors"] = pier_floors
                log.note(f"buildings on pier decks: {len(pier_floors)}")
        # The second pass for high doors redoes only the buildings it moves doors of.
        mesh_reuse: gbuildings.BuildingMeshReuse | None = gbuildings.BuildingMeshReuse()
        # Each building's meshes on all cores, merged in building order (rule 8).
        piece_runner = buildingwork.runner(out.parent)
        building_meshes = gbuildings.build_building_meshes(
            roofed,
            real,
            SPACING,
            b_origin,
            reuse=mesh_reuse,
            piece_runner=piece_runner,
            **bm_kwargs,
        )
        if (
            bm_kwargs["door_move_rise_m"]
            and building_meshes.doors
            and road_meshes is not None
            and road_meshes.section == "level"
        ):
            # High doors for which no stair fits move down their wall to the ground
            # instead (docs/spikes/30): a first door-walk pass finds them. The
            # streetscape before the door walks is kept for the streetscape stage.
            street_prepared = streetglue.Prepared(
                road_graph,
                road_meshes,
                real,
                SPACING,
                core_origin,
                opts.building_preset,
                typing,
                built,
                forecourts=forecourts,
                chain_runner=streetwork.chain_runner(out.parent),
            )
            refused = streetglue.refused_doors(
                street_prepared,
                building_meshes.doors,
                shopfronts=streetglue.shopfront_buildings(bm_kwargs["styles"]),
                door_runner=streetwork.door_runner(out.parent),
            )
            if refused:
                building_meshes = gbuildings.build_building_meshes(
                    roofed,
                    real,
                    SPACING,
                    b_origin,
                    move_doors=refused,
                    reuse=mesh_reuse,
                    piece_runner=piece_runner,
                    **bm_kwargs,
                )
            log.note(
                f"doors moved down their wall to the ground: {len(building_meshes.moved_doors)} "
                f"({len(refused)} high doors with no stair that fits)"
            )
        mesh_reuse = None  # the per-building results are not needed again
        if custom_plan is not None and custom_plan.doors:
            # The models' doors get door walks and steps as the generated doors do.
            building_meshes = replace(
                building_meshes, doors=building_meshes.doors + custom_plan.doors
            )
        # The footprints as drawn, worked out once for the three tests.
        drawn = gbuildings.drawn_rings(roofed)
        overlaps = gbuildings.find_overlaps(roofed, road_graph, water_bodies, drawn=drawn)
        on_air = (
            gbuildings.find_overlaps(roofed, gair.keep_out_graph(air_keep), drawn=drawn).roads
            if air_keep
            else ()
        )
        if rail_build is not None:
            on_bed = gbuildings.find_overlaps(
                roofed, gair.keep_out_graph(rail_build.keep), drawn=drawn
            ).roads
            rail_build.buildings_on_bed = tuple(on_bed)
        drawn = None
        stats = building_meshes.stats()
        if typing is not None and building_meshes.textured and facade_plan is not None:
            from saearth.text import load_font_set

            sign_fonts = load_font_set()
            # A building drawn by the user's own model carries no generated board: the
            # boards are hung on the generated outline and height (decision 0017).
            board_roofed = [b for b in roofed if b.id not in custom_floors]
            if biz_plan is not None:
                biz_textures, biz_looks = bizfronts.front_textures(biz_plan, install, sign_fonts)
                n_names = shopnames.name_textures(biz_plan, sign_fonts, biz_textures, biz_looks)
                log.note(
                    f"real-name boards: {n_names} drawn; names in a script no font draws "
                    f"{getattr(biz_plan, 'name_stand_ins', {})}"
                )
                biz_parts = bizfronts.front_parts(
                    biz_plan,
                    board_roofed,
                    building_meshes,
                    sign_front_map,
                    biz_looks,
                    styles=facade_plan.styles if facade_plan is not None else None,
                    pick_doors=services.pick_unit_doors(
                        map_entry, built, road_graph, door_fronts, building_meshes
                    ),
                )
                facade_plan.textures.extend(biz_textures)
                log.note(biz_plan.texture_note)
                log.note(biz_plan.front_note)
                log.note(
                    f"awnings: {bizfronts.add_awning_collision(biz_plan, building_meshes)} "
                    "collision triangles (docs/spikes/30)"
                )
            if not opts.no_signs:
                t_sign = time.time()
                sign_places = business.load_places(library, frame, extent)
                sign_skip, sign_skip_places, sign_reserved = (
                    shopnames.sign_skips(biz_plan, roofed, shopnames.big_area(opts.building_preset))
                    if biz_plan is not None
                    else (set(), frozenset(), {})
                )
                # A building a stock model stands in for carries its boards on the
                # model's own walls, not on the outline that is not drawn
                # (docs/spikes/102).
                sign_drawn, drawn_note = bizfronts.drawn_models(
                    install,
                    spray_set,
                    spray_cat,
                    spray_rule,
                    spray_placed,
                    standin_plan,
                    standin_cat,
                    standin_floors,
                    sign_front_map,
                    gone_outbuildings,
                )
                sign_plan = bizfronts.plan_name_signs(
                    sign_places,
                    board_roofed,
                    building_meshes,
                    typing,
                    opts.building_preset,
                    sign_fonts,
                    sign_skip,
                    sign_front_map,
                    sign_skip_places,
                    sign_reserved,
                    edits=map_edits or (),
                    styles=facade_plan.styles if facade_plan is not None else None,
                    drawn=sign_drawn,
                )
                if opts.sign_test_names:
                    sign_places = business.with_test_names(
                        sign_places, roofed, {x.place for x in sign_plan.signs if not x.big}
                    )
                    sign_plan = bizfronts.plan_name_signs(
                        sign_places,
                        board_roofed,
                        building_meshes,
                        typing,
                        opts.building_preset,
                        sign_fonts,
                        sign_skip,
                        sign_front_map,
                        sign_skip_places,
                        sign_reserved,
                        edits=map_edits or (),
                        styles=facade_plan.styles if facade_plan is not None else None,
                        drawn=sign_drawn,
                    )
                on_stock = [x for x in sign_plan.signs if x.building in sign_drawn]
                log.note(
                    f"{drawn_note}; {len(on_stock)} boards hung on stock buildings ("
                    + ", ".join(
                        f"{x.building} at {x.board.centre[0]:.1f} {x.board.centre[1]:.1f}"
                        for x in on_stock
                    )
                    + "); further than 0.5 m from the drawn footprint: "
                    f"{bizfronts.far_boards(sign_plan, sign_drawn)}"
                )
                sign_parts = bizfronts.sign_parts(sign_plan)
                sign_note = (
                    f"name signs: {len(sign_plan.signs)} boards of {sign_plan.candidates} "
                    f"candidates in {len(sign_plan.tiles)} tiles; by kind {sign_plan.by_kind}; "
                    f"fit {sign_plan.by_fit}; scripts {sign_plan.scripts}; names "
                    f"standing in for a script no font draws {sign_plan.names_from}; big "
                    f"{sum(1 for x in sign_plan.signs if x.big)}, projecting "
                    f"{sum(1 for x in sign_plan.signs if x.projecting)}; left out "
                    f"{sign_plan.left_out}; cost {sign_plan.cost()}; fonts "
                    f"{sign_fonts.fingerprint}; {time.time() - t_sign:.1f} s"
                )
                log.note(sign_note)
            if opts.building_atlas:
                # Ground-floor bays and business fronts on shared pages (docs/spikes/28).
                atlas_plan, atlas_note = atlasglue.plan(
                    facade_plan, building_meshes, biz_textures, biz_parts
                )
                log.note(atlas_note)
        building_note = (
            f"buildings: {len(roofed)} ({len(building_set.dropped)} dropped), heights "
            + ", ".join(f"{k} {v * 100:.0f} %" for k, v in decided.shares().items())
            + f"; {len(overlaps.roads)} on a carriageway, {len(overlaps.water)} in water, "
            + f"{len({o.building_id for o in on_air})} on the airfield; "
            + "; ".join(
                f"{k} {v['triangles']} triangles in {v['tiles']} tiles" for k, v in stats.items()
            )
        )
        if typing is not None and facade_plan is not None:
            building_note += "\n".join(
                [
                    "",
                    typing.note,
                    facade_plan.note,
                    f"building triangles by part: {dict(building_meshes.extras)}",
                ]
            )
        # Every footprint not drawn as itself is a finding, largest first
        # (docs/spikes/54, fault 6).
        from saearth.generate.building_losses import losses, summary_note

        by_id = {b.id: b for b in roofed}
        swaps: list = []
        if standin_plan is not None:
            swaps += [
                (p.building_id, f"the stock model {p.model}") for p in standin_plan.placements
            ]
        swaps += [(g.building, services.set_label(g)) for g in spray_placed if g.building]
        swaps += [(str(f.footprint), "a safe-house drive-in garage") for f in garage_pre.values()]
        if custom_plan is not None:
            swaps += [(p.building_id, "the user's own model") for p in custom_plan.placed]
        building_loss_items = losses(
            building_set.dropped,
            building_set.dropped_where,
            [
                (bid, by, by_id[bid].centroid, by_id[bid].area_m2, by_id[bid].machine)
                for bid, by in swaps
                if bid in by_id
            ],
        )
        building_note += "\n" + summary_note(building_loss_items)
    progress.stage("streetscape")
    scape = None
    scape_note = "no streetscape"
    if (
        not opts.no_streetscape
        and road_meshes is not None
        and road_meshes.section == "level"
        and building_meshes is not None
    ):
        # Walks, steps, sidewalks, door walks (docs/spikes/23-streetscape-ground.md).
        scape, scape_note = streetglue.build(
            road_graph,
            road_meshes,
            real,
            SPACING,
            core_origin,
            opts.building_preset,
            typing,
            built,
            building_meshes.doors,
            long_stairs=not opts.no_long_stairs,
            forecourts=forecourts,
            shopfronts=streetglue.shopfront_buildings(
                facade_plan.styles if facade_plan is not None else None
            ),
            prepared=street_prepared,
            chain_runner=streetwork.chain_runner(out.parent),
            door_runner=streetwork.door_runner(out.parent),
        )
    street_prepared = None
    if biz_plan is not None and standin_cat is not None and road_meshes is not None and forecourts:
        # Canopies and pumps on their pads, off the sidewalks and door walks, before the
        # props, trees and parked cars, which keep off them (docs/spikes/30 and 38).
        from saearth.build.glue import forecourtglue as fcglue

        bizfronts.plan_fuel(
            biz_plan,
            roofed,
            road_graph,
            standin_cat,
            standin_plan,
            canopy_models=[
                m for r in typing.preset.standins if r.cls == "canopy" for m in r.models
            ],
            forecourts=forecourts,
            on_carriage=fcglue.on_carriage_of(road_meshes)[0],
            keep=fcglue.walk_test(scape),
            layouts=fuelglue.layouts(
                biz_plan,
                install,
                standin_cat,
                [m for r in typing.preset.standins if r.cls == "canopy" for m in r.models],
            ),
        )
        fuel_planned = True
    # The map edge (docs/spikes/34): crossings, guards and the keep-outs.
    edge_plan = None
    edge_keep: tuple = ()
    edge_note = "no map edge guards (--no-map-edge)"
    if opts.map_edge:
        edge_plan, edge_keep, edge_note = edgeglue.plan(
            real,
            graded.lift_m if graded is not None else None,
            ride,
            road_graph,
            rail_build,
            water,
            gprops.build_prop_features(
                cached.prop_data(Path(library) / "cache", frame, extent).raw, frame, extent
            ),
            building_set,
            SPACING,
            core_origin,
            forest_fence=not forest.thicket_planned(opts),
        )
    return locals()


def _placements(  # type: ignore[no-untyped-def]
    opts: BuildOptions,
    inputs: BuildInputs,
    out: Path,
    *,
    log: BuildLog,
    progress: Progress,
    source: str,
    preset_name=None,
    air_keep=None,
    air_meshes=None,
    air_surface=None,
    atlas_plan=None,
    bank_grade=None,
    biome=None,
    biz_parts=None,
    biz_plan=None,
    biz_textures=None,
    building_meshes=None,
    building_set=None,
    car_parks=None,
    built=None,
    core_origin=None,
    custom_plan=None,
    edge_keep=None,
    edge_plan=None,
    extent=None,
    facade_plan=None,
    farm_features=None,
    farm_layer=None,
    farm_layout=None,
    forecourts=None,
    frame=None,
    fuel_planned=None,
    garage_pre=None,
    graded=None,
    locale_markings=None,
    pier_plan=None,
    rail_build=None,
    real=None,
    ride=None,
    road_graph=None,
    road_meshes=None,
    roofed=None,
    scape=None,
    sea_rings=None,
    sign_note=None,
    sign_parts=None,
    sign_plan=None,
    sign_txds=None,
    sites=None,
    spray_cat=None,
    spray_placed=None,
    spray_rule=None,
    spray_set=None,
    standin_cat=None,
    standin_floors=None,
    standin_plan=None,
    streaming_settings=None,
    structures=None,
    typing=None,
    water=None,
    water_bodies=None,
    water_carve=None,
    tile_store: gtilestore.Where | None = None,
) -> dict[str, Any]:
    """Every stage from the props to the traffic paths, on the state of ``_streets``:
    props, zones, kit, ground, forest, the terrain tiles and models and their placement
    files. Returns its locals; ``_finish`` takes the ones it uses (``_STATE``)."""
    del source
    opts = opts.normalised().model_copy(update={"building_preset": preset_name})
    install = str(inputs.install)
    library = str(inputs.library)
    recipe = inputs.recipe
    map_entry, map_edits = inputs.map_entry, inputs.edits
    progress.stage("props")

    def forecourt_keep():
        from saearth.build.glue import forecourtglue

        # With them, the driveways of the house garages and service bays.
        return forecourtglue.keep_edges(
            forecourts, biz_plan.fuel if biz_plan else ()
        ) + housesglue.driveway_keep_edges(garage_pre)

    def forecourt_obstacles():
        from saearth.build.glue import forecourtglue

        return forecourtglue.obstacles(
            forecourts, biz_plan.fuel if biz_plan else ()
        ) + housesglue.driveway_obstacles(garage_pre)

    prop_plan = None
    prop_features = None
    prop_note = "no props"
    if opts.props:
        # After roads, water and buildings, on the final grid (before the datum).
        prop_plan, prop_features, prop_note = build_props(
            frame,
            extent,
            library,
            install,
            road_graph,
            building_set,
            water_bodies,
            real,
            keep_out=tuple(air_keep)
            + (rail_build.keep if rail_build is not None else ())
            + services.spray_keep_edges(spray_placed)
            + streetglue.keep_edges(scape)
            + forecourt_keep()
            + edge_keep,
            rules=gprops.PropRules(
                forest_reach_m=forest.EDGE_REACH_M if opts.stands and opts.textures else None,
                right_hand=opts.right_hand,
            ),
            region=gprops.REGIONS.get(biome.name, gprops.TEMPERATE),
            on_road=_drawn_road(road_meshes),
        )
        # No prop stands on ground a stream's bed or banks reshape (docs/spikes/110): the
        # cells the channels' and creeks' finer ground changes, as trees and kit keep
        # off them, nor within ``PROP_CLEAR_M`` of a stream's outline.
        if prop_plan is not None and water is not None and water.bed_cells is not None:
            cells = water.bed_cells
            px = np.array([p.x for p in prop_plan.placements], dtype=np.float64)
            py = np.array([p.y for p in prop_plan.placements], dtype=np.float64)
            near = np.zeros(px.shape, dtype=bool)
            if water.channel_cut is not None and px.size:
                near = water.channel_cut.distance(px, py) < gchannel.PROP_CLEAR_M
            kept = tuple(
                p
                for i, p in enumerate(prop_plan.placements)
                if not near[i]
                and not cells[
                    min(max(int((p.y + coords.CORE_HALF_M) // SPACING), 0), cells.shape[0] - 1),
                    min(max(int((p.x + coords.CORE_HALF_M) // SPACING), 0), cells.shape[1] - 1),
                ]
            )
            prop_note += f"; {len(prop_plan.placements) - len(kept)} off stream beds and banks"
            prop_plan = dataclasses.replace(prop_plan, placements=kept)
        # Single props removed by hand (layer props, docs/spikes/60).
        gone_props = deleted_features(map_edits, "props")
        if prop_plan is not None and gone_props:
            kept = tuple(p for p in prop_plan.placements if p.id not in gone_props)
            prop_note += f"; {len(prop_plan.placements) - len(kept)} props removed by hand"
            prop_plan = dataclasses.replace(prop_plan, placements=kept)
    if prop_features is None and (opts.zones or opts.parked):
        # Zones and parking need the land use and car parks even without --props.
        prop_features = gprops.build_prop_features(
            cached.prop_data(Path(library) / "cache", frame, extent).raw,
            frame,
            extent,
        )
    # The core's satellite land cover, only where OSM maps no land use; one layer for
    # every reader (forest stands here, field looks later; docs/spikes/55).
    land_layer = None
    land_note = "land cover off (--no-land-cover)"
    if opts.land_cover and prop_features is not None:
        land_layer, land_note = forest.land_cover_layer(
            Path(library) / "cache", frame, prop_features, coords.CORE_HALF_M
        )
    progress.stage("zones")
    zone_plan = None
    zone_note = "no zones"
    if opts.zones:
        zone_plan, zone_note = mapextras.build_zone_plan(
            frame, extent, library, prop_features, water_bodies
        )
    parking_plan = None
    parked_note = "no parked vehicles"
    if opts.parked:
        parking_plan, parked_note = mapextras.build_parking(
            install,
            farmglue.farm_sites(sites, building_set, farm_layout, log),
            prop_features,
            prop_plan,
            road_graph,
            _with_built_garages(building_set, built),
            water_bodies,
            extra_obstacles=(railway.obstacles(rail_build) if rail_build is not None else [])
            + services.spray_obstacles(spray_placed)
            + streetglue.keep_obstacles(scape)
            + forecourt_obstacles(),
            right_hand=opts.right_hand,
            decks=pier_plan.rects if pier_plan is not None else (),
            # Boats stand on built water only: the drawn planes over the final ground.
            depth=(
                gwater.BuiltWater(water.rects, real, SPACING, core_origin).depth
                if water is not None
                else None
            ),
            # Bays only on level ground (docs/spikes/102, item 6): the ground as built
            # and the drawn roads with their verges.
            ground=lambda x, y: terrain_height(
                real,
                SPACING,
                core_origin,
                np.clip(x, -coords.CORE_HALF_M, coords.CORE_HALF_M),
                np.clip(y, -coords.CORE_HALF_M, coords.CORE_HALF_M),
            ),
            road_meshes=road_meshes,
            bare_lots=car_parks.too_steep_ids() if car_parks is not None else (),
        )
    progress.stage("kit")
    kit_plan = kit_space = None
    if opts.kit and prop_plan is not None and road_graph is not None:
        # Poles, bins, yard clutter, mapped small things and fences (docs/spikes/33).
        kit_plan, kit_space, kit_style, kit_note = kitglue.build(
            frame,
            extent,
            library,
            install,
            opts.building_preset,
            road_graph,
            building_set,
            typing.fronts if opts.buildings and typing is not None else None,
            water_bodies,
            real,
            keep_out=tuple(air_keep)
            + (rail_build.keep if rail_build is not None else ())
            + services.spray_keep_edges(spray_placed)
            + streetglue.keep_edges(scape)
            + forecourt_keep()
            + edge_keep,
            scape=scape,
            prop_plan=prop_plan,
            prop_features=prop_features,
            parking_plan=parking_plan,
            edits=map_edits,
            fields=farmglue.edges(farm_layout, farm_features, farm_layer, map_edits),
            power=opts.power_lines,
            keep_cells=None if water is None else water.bed_cells,
            road_surface=_drawn_surface(road_meshes),
        )
        log.note(kit_note)
        if opts.textures:
            scape, kit_fence_note = kitglue.fences(kit_plan, kit_style, real, scape)
            log.note(kit_fence_note)
            if opts.power_lines:
                # Wires between the poles and along the mapped lines (docs/spikes/76).
                kit_plan, scape, structures, wire_note = kitglue.wires(
                    kit_plan,
                    kit_style,
                    real,
                    scape,
                    structures,
                    buildings=building_set.buildings if building_set is not None else (),
                    prop_plan=prop_plan,
                    prop_features=prop_features,
                    road_graph=road_graph,
                    edits=map_edits,
                )
                log.note(wire_note)
    road_sign_plan = road_sign_rules = None
    road_sign_warn: dict[str, Any] = {}
    if kit_space is not None and (opts.road_signs or opts.street_names or opts.sign_text):
        # Road signs and street names on the kit's keep-out space (docs/spikes/35).
        road_sign_plan, road_sign_rules, road_sign_note, road_sign_warn = roadsignglue.plan(
            opts,
            frame,
            extent,
            library,
            install,
            road_graph,
            kit_space,
            prop_features=prop_features,
            prop_plan=prop_plan,
            rail_build=rail_build,
            buildings=built,
        )
        log.note(road_sign_note)
    if edge_plan is not None:
        # The edge's wall, apron and fences join the structures (docs/spikes/34).
        structures = edgeglue.structures(
            structures,
            edge_plan,
            real,
            SPACING,
            core_origin,
            ride,
            graded.lift_m if graded is not None else None,
            fences=opts.textures,
        )
    if pier_plan is not None and pier_plan.rects:
        from saearth.generate.kit_fences import merge_structures

        pier_structs = gpiers.pier_structures(pier_plan, real, SPACING, core_origin)
        structures = (
            pier_structs if structures is None else merge_structures(structures, pier_structs)
        )
    progress.stage("ground")
    ring_real = None
    if opts.ring_km > 0:
        ring_half = opts.ring_km * 1000.0
        ring_extent = (-ring_half, ring_half)
        ring_dem = cached.elevation(Path(library) / "cache", frame, ring_extent, "ring_elevation")
        ring_real = sample_heights(frame, ring_dem, ring_extent, RING_SPACING)
    # The datum rule from the design (docs/spikes/81): 0 when the sea is in view, so real
    # sea level is the game's and its ocean outside the box is the real sea; else the
    # lowest terrain minus 20 m, which hides the game's ocean under the ground.
    view = (ring_extent, RING_SPACING) if ring_real is not None else (extent, SPACING)
    coast = gsea.in_view(sea_rings, *view)
    if coast and ring_real is not None:
        ring_sea = gsea.ring_under_sea(ring_real, sea_rings, ring_extent, RING_SPACING)
        ring_real = ring_sea.heights
        log.note(ring_sea.note())
    lowest = float(real.min()) if ring_real is None else float(min(real.min(), ring_real.min()))
    datum = datum_offset([lowest], coast_in_view=coast)
    if coast:
        log.note("datum 0: the sea is in view, so sea level is the game's Z 0")
    heights = real - datum
    colours = shade_colours(heights)
    if prop_features is not None:
        weight = gprops.forest_weight(
            prop_features,
            (-coords.CORE_HALF_M, -coords.CORE_HALF_M),
            SPACING,
            heights.shape,
        )[..., None]
        tinted = colours.astype(np.float64) * np.array(CANOPY_TINT)
        colours = np.clip(colours * (1 - weight) + tinted * weight, 0, 255).astype(np.uint8)
    if water is not None:
        if water.creek_cells is not None:
            cells = water.creek_cells
            creek_nodes = np.zeros(heights.shape, dtype=bool)
            for dr in (0, 1):
                for dc in (0, 1):
                    creek_nodes[dr : dr + cells.shape[0], dc : dc + cells.shape[1]] |= cells
            colours[creek_nodes] = (np.array(CREEK_BED) * BRIGHTNESS).astype(np.uint8)
        colours[water.bed] = (np.array(RIVER_BED) * BRIGHTNESS).astype(np.uint8)
    rail_lines = []
    bed_meshes = None
    if rail_build is not None:
        from saearth.generate import railbed

        rail_beds = railbed.drape_beds(
            railway.game_beds(rail_build, datum), heights, SPACING, core_origin
        )
        rail_lines = [
            (np.asarray(b.points)[:, :2], b.width_m / 2.0) for b in rail_beds if len(b.points) > 1
        ]
        bed_meshes = railbed.bed_meshes(
            rail_beds,
            gaps=railbed.crossing_gaps(
                rail_build.plan.crossings, {e.id: e.width_m for e in road_graph.edges}
            ),
        )
        rail_build.note += (
            f"; drawn beds: {bed_meshes.beds} beds, {bed_meshes.track_length_m:.0f} m of track, "
            f"{bed_meshes.triangles} triangles in {len(bed_meshes.track)} tiles; "
            f"disused lines: {bed_meshes.old_beds} beds, {bed_meshes.old_length_m:.0f} m, "
            f"{bed_meshes.old_triangles} triangles; "
            + railway.fit_note(heights, rail_build, datum, SPACING)
        )
    surface_grid = None
    surface_note = "no surfaces (all faces DEFAULT)"
    street_paved = tuple(gair.paved_rings(air_surface) if air_surface is not None else ()) + (
        () if scape is None else tuple(scape.paved_rings)
    )
    if opts.surfaces:
        surface_grid, surface_note = groundcover.surface_grid(
            heights,
            SPACING,
            prop_features,
            road_graph,
            building_set,
            water,
            install,
            paved_rings=street_paved,
            yards=opts.textures,
            rail_lines=rail_lines,
            walk_lines=() if scape is None else scape.walk_lines,
            fields=farmglue.cells(farm_layout, heights.shape, SPACING, farm_layer),
            biome=biome,
        )
    # The 256 plant slots, slivers and clutter surfaces (docs/spikes/31).
    plant_budget = None
    if surface_grid is not None and opts.plant_budget:
        plant_budget = plantbudget.apply_budget(
            surface_grid.sa_ids(), SPACING, clutter=opts.procobj
        )
        surface_note += "; " + plant_budget.note()
    tex = None
    tex_note = "no textures (vertex colour only)"
    bay_lines = None
    bay_marked: frozenset[str] = frozenset()
    if opts.textures and prop_features is not None and parking_plan is not None:
        # Which car parks get bay lines: graded, large, paved (``baylines``).
        bay_marked = gbaylines.marked_lots(
            prop_features.areas_of("parking"),
            car_parks.graded_ids() if car_parks is not None else (),
            parking_plan.bays,
        )
    if opts.textures:
        tex = texturing.prepare(
            install,
            heights,
            SPACING,
            core_origin,
            SUN,
            prop_features,
            road_graph,
            building_set,
            water,
            surface_grid,
            road_meshes,
            paved_rings=street_paved,
            rail_lines=rail_lines,
            structure_looks=(() if structures is None else tuple(structures.looks.values()))
            + (() if scape is None else tuple(scape.structures.looks.values()))
            # An old rail bed is drawn with a ground look of its own; a map with no
            # ground of that look still needs its texture.
            + (
                (railbed.OLD_BALLAST_LOOK,)
                if bed_meshes is not None and bed_meshes.old_beds
                else ()
            ),
            ground_look=biome.ground_look_table(fields=farm_layout is not None),
            fields=farmglue.cells(farm_layout, heights.shape, SPACING, farm_layer),
            markings=locale_markings,
            right_hand=opts.right_hand,
            # The channels' finer ground draws bed and bank faces (docs/spikes/110).
            extra_ground=(
                tuple(
                    biome.ground_look_table(fields=farm_layout is not None)[s]
                    for s in (gchannel.BED_SURFACE, gchannel.WET_SURFACE)
                )
                if water is not None
                and water.channel_cut is not None
                and not water.channel_cut.empty
                else ()
            )
            + ((gbaylines.LOOK,) if bay_marked else ()),
            opaque_looks=(gbaylines.LOOK,),
        )
        tex_note = tex.note
        if facade_plan is not None:
            # Facade and roof textures join the map's one TXD.
            tex.textures.extend(facade_plan.textures)
            tex_note += f"; {len(facade_plan.textures)} building textures"
        lod_full = texturing.lod_colours(tex, opts.lod_stride, BRIGHTNESS)
        lots = None
        if prop_features is not None and "paved" in tex.looks.names:
            from saearth.generate.paved import paved_area_meshes

            lots = paved_area_meshes(
                [(a.id, a.rings) for a in prop_features.areas_of("parking")],
                heights,
                SPACING,
                core_origin,
                uv_m=tex.looks.periods[tex.looks.index("paved")],
            )
            tex_note += (
                f"; car parks draped: {lots.areas} areas, {lots.triangles} triangles, "
                f"{len(lots.skipped)} skipped"
            )
            if bay_marked:
                # Bay lines on some car parks (docs/spikes/102, item 6), from the bays
                # the parked cars use.
                bay_lines = gbaylines.bay_line_meshes(
                    prop_features.areas_of("parking"),
                    bay_marked,
                    parking_plan.bays,
                    heights,
                    SPACING,
                    core_origin,
                    width_m=gpark.BAY_WIDTH_M,
                    depth_m=gpark.BAY_DEPTH_M,
                )
                tex_note += (
                    f"; bay lines: {bay_lines.lines} on {bay_lines.lots} car parks "
                    f"({bay_lines.triangles} triangles, {bay_lines.left_out} lines left "
                    "out at a lot's edge)"
                )
    progress.stage("forest")
    stands = stand_kit = None
    stand_note = "no forest stands"
    stand_stats = {"trees": 0, "dropped": 0, "boxes": 0, "tiles": 0}
    if opts.stands and tex is not None and prop_plan is not None and prop_features is not None:
        # Mapped woods filled with trees inside the tiles (docs/spikes/24-forest-stands.md).
        stand_style = forest.load_style(opts.building_preset, opts.stand_spacing, opts.stand_cards)
        stand_style = farmglue.woods_style(stand_style, biome)
        # Vegetation belts fall with latitude where the preset says how (``forest
        # zones``); the same style otherwise.
        stand_style = stand_style.at_latitude(recipe.center[0])
        tree_textures, tree_names = forest.textures(install, stand_style)
        tex.textures.extend(tree_textures)
        bank_lines = []
        if bank_grade is not None:
            st_style = load_street_style(opts.building_preset)
            reach = st_style.bank_crest_m / 2 + st_style.bank_slope * st_style.bank_height_m
            bank_lines = [(pts, reach) for pts, _ in bank_grade.crests.values()]
        land_areas = ()
        if land_layer is not None:
            land_areas, more = forest.land_cover_areas(
                land_layer,
                stand_style,
                building_set.buildings if building_set is not None else (),
                prop_features.areas_of(*stand_style.areas),
            )
            land_note += "; " + more
        stands, stand_kit, stand_note = forest.plan(
            stand_style,
            tree_names,
            heights,
            SPACING,
            prop_features,
            roadsignglue.for_stands(
                prop_plan if kit_plan is None else kitglue.for_stands(prop_plan, kit_plan),
                road_sign_plan,
            ),
            road_graph,
            building_set,
            water_bodies,
            keep_out=tuple(air_keep)
            + (rail_build.keep if rail_build is not None else ())
            + services.spray_keep_edges(spray_placed)
            + streetglue.keep_edges(scape)
            + forecourt_keep()
            + edge_keep,
            bank_lines=bank_lines,
            surface_grid=surface_grid,
            edge_plan=edge_plan if opts.edge_thicket else None,
            extra_areas=land_areas,
            datum=datum,
        )
        stand_note = land_note + "; " + stand_note
        if kit_plan is not None and kit_plan.field_trees:
            stands, field_tree_note = farmglue.field_stands(
                kit_plan.field_trees, biome, stand_style, stands, heights, SPACING
            )
            stand_note += "; " + field_tree_note
    crowns = None
    canopy_note = "no tree stand-ins"
    crown_shared = crown_prelit = None
    if opts.tree_lods and stands is not None:
        crowns, canopy_note = forest.crowns(stands, stand_kit, prop_plan)
        crown_shared, crown_prelit, crown_note = forest.crown_look(
            stands, stand_kit, tree_textures, tree_names
        )
        canopy_note += "; " + crown_note
    elif opts.tree_lods and prop_features is not None:
        crowns, canopy_note = groundcover.canopy_points(
            prop_features, prop_plan, heights, SPACING, surface_grid
        )

    lod_img = None
    if opts.lod_look and tex is not None:
        # Textured stand-ins: one picture of the core from the layers (docs/spikes/27).
        lod_img = lodtex.picture(
            tex,
            road_graph,
            building_set,
            building_meshes.colours
            if building_meshes is not None and building_meshes.textured
            else None,
            [a.rings for a in prop_features.areas_of("parking")]
            if prop_features is not None
            else [],
            rail_lines,
            far_water=gchannel.far_cells(
                water_carve.levels,
                [n for n in water.channels if n not in set(water.channels_as_creeks)],
                [*water.creeks, *water.channels_as_creeks],
            )
            if water is not None and water_carve is not None
            else None,
        )
    progress.stage("tiles")
    maps = out / MAP_DIR
    maps.mkdir(parents=True)
    models = out / "models"
    models.mkdir()

    ide_lines = ["objs"]
    col = Col()
    col.models = []
    tile_count = coords.TILE_COUNT
    lod_heights = heights - opts.lod_sink
    # With --lod-count N only the N tiles nearest the map centre get a stand-in.
    centre_tile = coords.tile_index(0.0, 0.0)
    by_distance = sorted(
        range(tile_count),
        key=lambda i: (
            abs(coords.tile_col_row(i)[0] - coords.tile_col_row(centre_tile)[0])
            + abs(coords.tile_col_row(i)[1] - coords.tile_col_row(centre_tile)[1]),
            i,
        ),
    )
    if opts.lod_tiles:
        by_distance = [int(value) for value in opts.lod_tiles.split(",")]
    if opts.lod_far:
        by_distance.reverse()
    lod_tiles = set(by_distance[: opts.lod_count])
    largest = dict(tilework.LARGEST_START)
    zero_area_faces = 0
    tile_records: list[dict[str, Any]] = []
    # Night colours and lights of the map's own models (docs/spikes/31).
    night_rules = nightlook.NightRules(
        texture_kind=nightlook.facade_kinds(
            facade_plan.looks if facade_plan is not None else None, biz_textures
        ),
        atlas=atlas_plan,
    )
    night_stats: dict[str, int] = {"models": 0, "night": 0, "lights": 0}

    model_notes: list[str] = []
    flat_stats = {"removed": 0, "before": 0, "after": 0, "seconds": 0.0}

    # Collision that reaches past its tile model's COL3 range (a building 400 m long,
    # a long structure) moves, cut into pieces, to the tiles it lies in (docs/spikes/59).
    col_moved = 0
    if building_meshes is not None and building_meshes.collision:
        fitted_b, moved_b = colfit.refit_building_tiles(building_meshes.collision)
        if moved_b:
            building_meshes = dataclasses.replace(building_meshes, collision=fitted_b)
        col_moved += moved_b
    if structures is not None and structures.collision:
        fitted_s, moved_s = colfit.refit_collision_tiles(structures.collision)
        if moved_s:
            structures = dataclasses.replace(structures, collision=fitted_s)
        col_moved += moved_s
    if scape is not None and scape.structures.collision:
        fitted_w, moved_w = colfit.refit_collision_tiles(scape.structures.collision)
        if moved_w:
            scape = dataclasses.replace(
                scape, structures=dataclasses.replace(scape.structures, collision=fitted_w)
            )
        col_moved += moved_w
    log.note(f"collision refit: {col_moved} triangles moved to the tile they lie in")

    # The channels' banks (docs/spikes/110): their finer ground over the grid, which
    # is drawn lowered under it.
    channel_ground = None
    draw_heights = heights
    if water is not None and water.channel_cut is not None and not water.channel_cut.empty:
        channel_ground = gchannel.channel_ground(
            heights,
            SPACING,
            core_origin,
            water.channel_cut,
            datum,
            planes=tuple((q.x0, q.y0, q.x1, q.y1, q.level_m) for q in water.rects),
        )
        draw_heights = channel_ground.draw_heights
        log.note(channel_ground.note())
    # Each tile is made from its own inputs (``saearth.build.tilework``), on all cores,
    # and merged in tile order: the same output however the tiles were scheduled.
    tile_layers = {
        "road_meshes": road_meshes,
        "air_meshes": air_meshes,
        "lots": lots,
        "bay_lines": bay_lines,
        "bed_meshes": bed_meshes,
        "structures": structures,
        "street_structures": scape.structures if scape is not None else None,
        "building_meshes": building_meshes,
        "channel_meshes": channel_ground,
    }
    tile_ctx = tilework.TileContext(
        opts=opts,
        models=models,
        heights=draw_heights,
        colours=colours,
        lod_full=lod_full,
        lod_heights=lod_heights,
        datum=datum,
        core_origin=core_origin,
        tex=tilework.without_textures(tex),
        shells={name: tilework.shell(layer, name) for name, layer in tile_layers.items()},
        stands=stands is not None,
        stand_kit=stand_kit,
        crown_prelit=crown_prelit,
        crowns=crowns is not None,
        surface_grid=surface_grid,
        plant_budget=plant_budget,
        looks=facade_plan.looks if facade_plan is not None else None,
        atlas_plan=atlas_plan,
        night_rules=night_rules,
        lod_img=lod_img is not None,
        lod_tiles=frozenset(lod_tiles),
        water_planes=tuple((q.x0, q.y0, q.x1, q.y1, q.level_m - datum) for q in water.rects)
        if water is not None
        else (),
    )
    tile_stands = tilework.stands_by_tile(stands, tile_count) if stands is not None else None
    tile_crowns = tilework.crowns_by_tile(crowns, tile_count) if crowns is not None else None

    def tile_inputs(index: int) -> tilework.TileInputs:
        return tilework.TileInputs(
            index=index,
            slices={
                name: tilework.tile_slice(layer, name, index) for name, layer in tile_layers.items()
            },
            biz_parts={index: biz_parts[index]} if biz_parts and index in biz_parts else {},
            sign_parts={index: sign_parts[index]} if sign_parts and index in sign_parts else {},
            stands=tile_stands[index] if tile_stands is not None else None,
            crowns=tile_crowns[index] if tile_crowns is not None else None,
        )

    tile_totals = tilework.TileTotals(
        col_models=col.models,
        records=tile_records,
        notes=model_notes,
        largest=largest,
        night=night_stats,
        stand=stand_stats,
        flat=flat_stats,
    )
    tile_keep = gtilestore.TileStore.open(tile_store, tile_ctx) if tile_store is not None else None
    tile_run = tilework.run_tiles(
        tile_ctx,
        tile_inputs,
        tile_count,
        within=progress.within,
        features_at=lambda x, y: tilework.features_near(built, x, y),
        fold=tile_totals.fold,
        workers=tilework.worker_count(tile_count),
        check_every=TILE_CHECK_EVERY,
        scratch=out.parent,
        store=tile_keep,
    )
    if tile_keep is not None:
        kept = tile_keep.finish(tile_run.keys)
        log.note(
            f"tile store: {tile_run.reused} of {tile_count} tiles taken from the store, "
            f"{tile_run.made} made"
            + (
                f", {tile_run.audited} made again to compare (reuse audit)"
                if tile_run.audited
                else ""
            )
            + f"; {kept['bytes'] / 1e6:.0f} MB kept, {kept['removed']} old entries removed"
            + (
                f"; what every tile reads changed since the last build: {kept['changed']}"
                if kept["changed"]
                else ""
            )
        )
    zero_area_faces = tile_totals.zero_area_faces
    tile_stands = tile_crowns = None  # the slices are not kept with the world
    progress.stage("ring")
    ring_note = "no ring"
    ring_insts: list[IplInst] = []
    far_textures: list[Any] = []
    if ring_real is not None and opts.far_land:
        # The far land: no hole, rims under the finer ground, the far forest
        # (docs/spikes/31-night-ground-ring.md).
        ring_note, ring_insts, far_records, far_textures = farland.emit(
            farland.build(
                ring_heights=ring_real - datum,
                ring_colours=(
                    shade_colours(
                        ring_real - datum,
                        RING_SPACING,
                        texturing.ring_bases(tex).get("field", FIELD),
                        texturing.ring_bases(tex).get("rock", ROCK),
                    )
                    if tex is not None
                    else shade_colours(ring_real - datum, RING_SPACING)
                ),
                ring_spacing=RING_SPACING,
                ring_half=opts.ring_km * 1000.0,
                inner_reach=min(RING_INNER_KM * 1000.0, opts.ring_km * 1000.0),
                outer_stride=RING_OUTER_STRIDE,
                heights=heights,
                spacing=SPACING,
                lod_sink=opts.lod_sink,
                floor_colours=(
                    lod_full
                    if tex is not None and (4 % opts.lod_stride == 0)
                    else shade_colours(heights, SPACING)
                ),
                prop_features=prop_features,
                stands=stands,
                kit=stand_kit,
                crown_prelit=crown_prelit,
                crown_shared=crown_shared,
                textured=lod_img is not None,
                sun=SUN,
                forest_on=opts.far_forest and opts.tree_lods,
                # Real land cover for the ring (docs/spikes/39-ring-land-cover.md).
                **farland.land_cover_args(
                    Path(library) / "cache",
                    frame,
                    opts,
                    RING_SPACING,
                    texturing.ring_bases(tex) if tex is not None else None,
                ),
            ),
            models=models,
            col=col,
            ide_lines=ide_lines,
            first_id=FIRST_ID + 2 * tile_count,
            txd=lodtex.TXD_NAME if lod_img is not None else STOCK_TXD,
            night=opts.night_colours,
        )
        tile_records.extend(far_records)
        for line in ring_note[1:]:
            log.note(line)
        ring_note = ring_note[0]
    elif ring_real is not None:
        ring_heights = ring_real - datum
        if tex is not None:
            bases = texturing.ring_bases(tex)
            ring_colours = shade_colours(
                ring_heights,
                RING_SPACING,
                bases.get("field", FIELD),
                bases.get("rock", ROCK),
            )
        else:
            ring_colours = shade_colours(ring_heights, RING_SPACING)
        ring_half = opts.ring_km * 1000.0
        if opts.tree_lods:
            ring_heights, ring_colours = groundcover.ring_canopy(
                ring_heights, ring_colours, RING_SPACING, ring_half, coords.CORE_HALF_M
            )
        inner_reach = min(RING_INNER_KM * 1000.0, ring_half)
        z_origin = float(ring_heights.mean())
        bands = [("LODsaeringa", 1, coords.CORE_HALF_M, inner_reach, 6.0)]
        if ring_half > inner_reach:
            bands.append(("LODsaeringb", RING_OUTER_STRIDE, inner_reach, ring_half, 20.0))
        ring_id = FIRST_ID + 2 * tile_count
        for band_name, stride, hole, reach, sink in bands:
            mesh = band_mesh(
                ring_heights,
                ring_colours,
                ring_half,
                stride,
                hole,
                reach,
                sink,
                z_origin,
            )
            write_dff(
                mesh,
                models / f"{band_name}.dff",
                model_name=band_name,
                ambient=0.0,
                diffuse=0.0,
            )
            col.models.append(whole_bounds(band_name, mesh))
            ide_lines.append(f"{ring_id}, {band_name}, {STOCK_TXD}, 40000, 0")
            # Placed at the map centre: its bounds surround the box, which is what
            # makes the game draw it (see docs/spikes/01-scenic-ring.md).
            ring_insts.append(
                IplInst(ring_id, band_name, 0, 0.0, 0.0, z_origin, 0.0, 0.0, 0.0, 1.0)
            )
            ring_id += 1
        ring_note = (
            f"ring to {opts.ring_km:g} km in {len(bands)} objects, "
            f"ring Z {ring_heights.min():.0f}..{ring_heights.max():.0f}"
        )
    progress.stage("models")
    standin_insts = []
    if standin_plan is not None and standin_plan.placements:
        extra_ide, standin_insts = facades.write_standins(
            standin_plan,
            standin_cat,
            install,
            models,
            col,
            FIRST_ID + 2 * tile_count + 10,
            standin_floors,
            datum,
        )
        ide_lines += extra_ide
    fuel_insts = []
    fuel_note = "no fuel canopies"
    fuel_findings: tuple[str, ...] = ()
    if biz_plan is not None and standin_cat is not None:
        # Fuel canopies and pumps on the fuel picks' forecourts (docs/spikes/26); planned
        # with the forecourts when there are any (docs/spikes/30), written here.
        if not fuel_planned:
            bizfronts.plan_fuel(
                biz_plan,
                built,
                road_graph,
                standin_cat,
                standin_plan,
                canopy_models=[
                    m for r in typing.preset.standins if r.cls == "canopy" for m in r.models
                ],
                layouts=fuelglue.layouts(
                    biz_plan,
                    install,
                    standin_cat,
                    [m for r in typing.preset.standins if r.cls == "canopy" for m in r.models],
                ),
            )
        fuel_note = biz_plan.fuel_note
        fuel_findings = tuple(biz_plan.fuel_findings)

        def fuel_ground(x, y):
            o = (-coords.CORE_HALF_M, -coords.CORE_HALF_M)
            return float(terrain_height(heights, SPACING, o, np.array([x]), np.array([y]))[0])

        fuel_ide, fuel_insts = bizfronts.write_fuel(
            biz_plan,
            standin_cat,
            install,
            models,
            col,
            FIRST_ID + 2 * tile_count + 60,
            fuel_ground,
            datum,
            standin_floors=standin_floors,
            named_signs=opts.fuel_sign_names,
        )
        ide_lines += fuel_ide
        fuel_note += "; " + getattr(biz_plan, "sign_write_note", "")
    spray_insts, spray_boxes = [], []
    if spray_placed:
        spray_ide, spray_insts, spray_boxes = services.write_spray_models(
            spray_set,
            spray_cat,
            install,
            spray_placed,
            models,
            col,
            FIRST_ID + 2 * tile_count + 40,
            datum,
            spray_rule,
        )
        ide_lines += spray_ide
    # One id per stock model name: two stages that copy the same stock model (a fuel
    # canopy that is also a stand-in) share the first one's definition, or the game
    # freezes streaming the second id, which has no file (docs/spikes/80).
    ide_lines, (standin_insts, fuel_insts, spray_insts), merged_models = gids.merge_definitions(
        ide_lines, (standin_insts, fuel_insts, spray_insts)
    )
    if merged_models:
        log.note(
            "stock models copied by two stages share one definition: " + ", ".join(merged_models)
        )
    ide_lines.append("end")
    if sign_plan is not None and sign_parts and tex is not None:
        # Each tile with name signs has its own dictionary (the atlas) whose parent is
        # the map's, so the tile still finds every other texture (IDE txdp).
        sign_txds, sign_bytes = bizfronts.write_sign_txds(sign_plan, models)
        ide_lines.append("txdp")
        ide_lines += [f"{name}, {texturing.TXD_NAME}" for _, name in sorted(sign_txds.items())]
        ide_lines.append("end")
        sign_note += f"; {len(sign_txds)} sign TXDs, {sign_bytes / 1e6:.2f} MB"
        import json

        (out / "signs.json").write_text(
            json.dumps(
                [
                    {
                        "id": f"sign:{x.building}|{x.place}",
                        "place": x.place,
                        "building": x.building,
                        "shown": x.shown,
                        "kind": x.kind,
                        "style": x.style,
                        "fit": x.fit,
                        "big": x.big,
                        "projecting": x.projecting,
                        "tile": x.tile,
                        "centre": [round(v, 2) for v in x.board.centre],
                    }
                    for x in sign_plan.signs
                ],
                ensure_ascii=False,
                indent=1,
            ),
            encoding="utf-8",
        )
    # Placed props and kit items with their ids, for the markers list (docs/spikes/60).
    _write_item_report(out / "props.json", prop_plan.placements if prop_plan else ())
    _write_item_report(out / "kit.json", kit_plan.placements if kit_plan else ())
    # What a model must fit, for check_building_model (decision 0017).
    from saearth.build.glue import customglue as _customglue

    _customglue.write_sites(out / _customglue.SITES_FILE, roofed, road_graph)
    _customglue.write_report(out / _customglue.REPORT_FILE, custom_plan, datum)
    if custom_plan is not None and custom_plan.placed:
        log.note(_customglue.floor_note(custom_plan, datum))
    radar_note = "no radar (stock tiles)"
    if opts.radar:
        radar_note = write_radar(
            models,
            out,
            surface_grid,
            tex,
            road_graph,
            building_set,
            prop_features,
            air_surface,
            heights,
            prop_features_ok=prop_features is not None,
            rails=railway.radar_lines(rail_build) if rail_build is not None else (),
            streams=gchannel.far_cells(
                water_carve.levels,
                [n for n in water.channels if n not in set(water.channels_as_creeks)],
                [*water.creeks, *water.channels_as_creeks],
            )
            if water is not None and water_carve is not None
            else None,
            building_colours=building_meshes.colours
            if building_meshes is not None and building_meshes.textured
            else None,
        )
    if lod_img is not None:
        lod_bytes = lodtex.write(
            lod_img,
            sorted({r["tile"] for r in tile_records if r["lod"] is not None}),
            models,
            canopy=crown_shared,
            extra=far_textures,
        )
        tex_note += f"; stand-in pictures {lodtex.TXD_NAME}.txd {lod_bytes / 1e6:.2f} MB"
    if tex is not None:
        tex_note += f"; {texturing.TXD_NAME}.txd {texturing.write(tex, models) / 1e6:.2f} MB"
    progress.stage("files")
    ipl_names: list[str] = []
    (maps / "terrain.col").write_bytes(col.to_bytes())
    edge_audit = None
    if edge_plan is not None or (opts.water_exits and water is not None):
        # The perimeter and the water traps on the collision as written (docs/spikes/34).
        edge_meshes = edgeglue.collision_meshes(col.models, tile_records, datum)
        if edge_plan is not None:
            edge_audit = edgeglue.audit(edge_plan, edge_meshes, heights, SPACING, core_origin)
        if water is not None:
            traps_after = edgeglue.final_traps(
                water,
                heights,
                datum,
                SPACING,
                core_origin,
                edge_meshes,
            )
        del edge_meshes
    if ring_insts:
        write_ipl(ring_insts, maps / "ring.ipl")
        ipl_names.append("ring.ipl")
    if prop_plan is not None:
        ipl_names += write_props(prop_plan, heights, maps)
    fence_files: list[str] = []
    if kit_plan is not None:
        ipl_names += kitglue.write(kit_plan, heights, maps)
        # Field fence pieces from a dropped stock IDE: copied, defined early (spike 65).
        fence_files = kitglue.write_copies(kit_plan, library, install, maps, models)
        log.note(
            kitglue.measure_note(
                kit_plan, kit_space, building_set.buildings if building_set else (), water_bodies
            )
        )
    if standin_insts:
        write_ipl(standin_insts, maps / "standins.ipl")
        ipl_names.append("standins.ipl")
    if spray_insts:
        write_ipl(spray_insts, maps / "sprays.ipl")
        ipl_names.append("sprays.ipl")
    if fuel_insts:
        write_ipl(fuel_insts, maps / "fuel.ipl")
        ipl_names.append("fuel.ipl")
    if structures is not None and structures.lamps:
        # Stock lamps on long road bridges (docs/spikes/21-bridges-and-motorways.md).
        lamp_cat = Catalog.load(Path(library) / "catalog")
        lamp_entry = lamp_cat.get(structures.lamp_model)
        if lamp_entry is not None:
            lamp_insts = [
                IplInst(
                    int(lamp_entry["id"]),
                    str(lamp_entry["name"]),
                    0,
                    lamp.x,
                    lamp.y,
                    gbridges.lamp_origin_z(lamp, lamp_entry) - datum,
                    *quaternion_from_heading(lamp.heading_deg),
                )
                for lamp in structures.lamps
            ]
            write_ipl(lamp_insts, maps / "bridges.ipl")
            ipl_names.append("bridges.ipl")
    edge_settings = mapsettings.EdgeSettings()
    edge_place_lines: list[str] = []
    edge_files_note = "no map edge files"
    if edge_plan is not None:
        edge_ipl, edge_settings, edge_place_lines, edge_files_note = edgeglue.write(
            edge_plan,
            library,
            heights,
            SPACING,
            core_origin,
            datum,
            maps,
            ride,
            graded.lift_m if graded is not None else None,
        )
        if edge_ipl:
            ipl_names.append(edge_ipl)
    rail_files_note = "no railway files"
    # Traffic on the left: the paths are the same two-way roads as on the right, and
    # the runtime plugin mirrors the game's lanes (docs/spikes/93, 95).
    mirror_lanes = not opts.right_hand
    traffic_settings = mapsettings.TrafficSettings(mirror_lanes=mirror_lanes)
    # The game's bottom clouds at the stock height over the map's roads
    # (docs/spikes/94): the plugin moves their band where the build says.
    road_z, road_lengths = gclouds.road_samples(
        road_graph or RoadGraph((), ()),
        lambda xs, ys: terrain_height(heights, SPACING, core_origin, xs, ys),
    )
    clouds = gclouds.bottom_clouds(road_z, road_lengths)
    log.note(clouds.note())
    cloud_settings = mapsettings.CloudSettings(bottom_base_m=clouds.base_m)
    if rail_build is not None:

        def rail_ground(x, y):
            g = float(
                terrain_height(heights, SPACING, core_origin, np.array([x]), np.array([y]))[0]
            )
            if ride is None:
                return g
            # The road surface where there is one (level sections stand above the
            # ground sunk under them), less the lift, as the draped road had it. The
            # road meshes are in metres above sea level, heights above the datum.
            top = float(ride[1].top(np.array([x]), np.array([y]))[0]) - datum
            return max(g, top - (graded.lift_m or 0.0)) if np.isfinite(top) else g

        barriers = railway.barrier_insts(rail_build, rail_ground, datum)
        if barriers:
            write_ipl(barriers, maps / "rail.ipl")
            ipl_names.append("rail.ipl")
        settings = mapsettings.MapSettings(
            mapsettings.TrainSettings(
                freight_only=opts.rail_freight_only,
                boxcars=opts.rail_boxcars,
                max_speed_mps=opts.rail_max_speed,
            ),
            streaming_settings,
            edge=edge_settings,
            traffic=traffic_settings,
            clouds=cloud_settings,
        )
        rail_files_note = railway.write_files(out, rail_build, datum, settings)
        rail_files_note += f"; {len(barriers)} barrier models in rail.ipl"
    else:
        # No railway: the map settings still carry the streaming budget.
        mapsettings.write_settings(
            out / mapsettings.FILE_NAME,
            mapsettings.MapSettings(
                streaming=streaming_settings,
                edge=edge_settings,
                traffic=traffic_settings,
                clouds=cloud_settings,
            ),
        )
    script_generators = None
    if parking_plan is not None:

        def parked_ground(x, y):
            return terrain_height(
                heights,
                SPACING,
                core_origin,
                np.clip(x, -coords.CORE_HALF_M, coords.CORE_HALF_M),
                np.clip(y, -coords.CORE_HALF_M, coords.CORE_HALF_M),
            )

        level = (
            mapextras.water_level_fn(water_carve, SPACING, datum)
            if water_carve is not None
            else None
        )
        if opts.parked_ipl:
            parked_name, _ = mapextras.write_parked(parking_plan, parked_ground, level, maps)
            ipl_names.append(parked_name)
        else:
            script_generators = mapextras.script_generators(parking_plan, parked_ground, level)
            parked_note += f"; {len(script_generators)} generators made by the script"
    if zone_plan is not None:
        police_notes: list[str] = []
        zone_files = mapextras.write_zone_files(zone_plan, out, police_notes)
        zone_note += f"; wrote {', '.join(zone_files)}" + "".join(f"; {n}" for n in police_notes)
    progress.stage("paths")
    path_note = "no traffic paths"
    if road_graph is not None and not opts.no_paths:
        # ModLoader takes nodes*.dat only from a folder named like the archive.
        nodes_dir = out / "gta3.img"
        nodes_dir.mkdir()
        phases = tuple(prop_plan.signal_phases) if prop_plan is not None else ()
        stop_note = ""
        if road_sign_rules is not None:
            # All-way stops timed like a light, no light object (docs/spikes/45).
            stop_ctl = gjunctions.for_build(
                road_graph, road_sign_rules, extent, prop_features, prop_plan
            )
            timed = stop_ctl.timed()
            phases += tuple((node, edge, None) for node, edge in timed)
            stop_note = (
                f"\nall-way stops: {len(stop_ctl.all_way)} junctions, {len(timed)} approaches "
                f"timed like a light (stop_timing={'lights' if stop_ctl.timing else 'none'})"
            )
        rail_cuts: dict = {}
        rail_cut_problems: list[str] = []
        if rail_build is not None:
            rail_cuts, rail_cut_problems = railway.approach_cuts(rail_build, road_graph, graded)
        edge_path_notes: list[str] = []
        paths_in = edgeglue.trim_paths(
            edge_plan,
            path_graph(
                road_graph,
                graded,
                real,
                datum,
                signal_phases=phases,
                centre_z=road_meshes.centre_z if road_meshes is not None else None,
                cuts=rail_cuts,
                walk_z=None if scape is None else scape.ped_z,
            ),
            edge_path_notes,
        )
        if mirror_lanes:
            edge_path_notes.append(
                "left-hand traffic: two-way paths, lanes mirrored by the plugin "
                "([traffic] mirror_lanes=1)"
            )
        compiled = pathnodes.compile_paths(
            paths_in, pathnodes.CompileOptions(highway_clear_m=HIGHWAY_CLEAR_M)
        )
        edge_path_notes += [n for n in compiled.report.notes if n.startswith("highway speed")]
        pathnodes.write_path_files(compiled, nodes_dir)
        areas = compiled.areas
        path_note = (
            f"paths: {sum(a.vehicle_count for a in areas)} vehicle nodes, "
            f"{sum(a.ped_count for a in areas)} ped nodes, "
            f"most navi nodes in one file {max(len(a.navi) for a in areas)}"
        )
        path_note += "".join("\n" + n for n in edge_path_notes) + stop_note
        if rail_build is not None:
            path_note += "\n" + railway.path_check(rail_build, areas, rail_cuts, rail_cut_problems)
        if prop_plan is not None:
            path_note += "\n" + signal_report(prop_plan, areas)
            path_note += "".join("\n" + n for n in compiled.report.notes if "lit at both ends" in n)

    # Needs the slim base archive (tools/spikes/baseimg.py) installed in the work copy:
    # with it the exterior IDE lines can go, which frees the static-object store, and
    # there are no stock stream files or exterior collision archives left to shadow.
    return locals()


def _finish(  # type: ignore[no-untyped-def]
    opts: BuildOptions,
    inputs: BuildInputs,
    out: Path,
    *,
    log: BuildLog,
    progress: Progress,
    source: str,
    script_settings,
    start_money,
    head_layers=None,
    air_grade=None,
    air_keep=None,
    air_note=None,
    bank_note=None,
    beach_plan=None,
    bridge_step=None,
    building_loss_items=None,
    building_meshes=None,
    building_note=None,
    building_set=None,
    built=None,
    canopy_note=None,
    compiled=None,
    core_origin=None,
    crowns=None,
    custom_floors=None,
    custom_plan=None,
    datum=None,
    door_fronts=None,
    edge_audit=None,
    edge_files_note=None,
    edge_keep=None,
    edge_note=None,
    edge_place_lines=None,
    edge_plan=None,
    edit_orphans=None,
    entrance_note=None,
    exits_note=None,
    extent=None,
    fence_files=None,
    flat_stats=None,
    forecourts=None,
    frame=None,
    fuel_note=None,
    fuel_findings=None,
    garage_pre=None,
    store_garage_picks=frozenset(),
    pier_plan=None,
    graded=None,
    graph_before_clean=None,
    heights=None,
    ide_lines=None,
    ipl_names=None,
    kit_plan=None,
    kit_space=None,
    largest=None,
    maps=None,
    model_notes=None,
    models=None,
    night_stats=None,
    overlaps=None,
    parked_note=None,
    parking_plan=None,
    path_note=None,
    pool_findings=None,
    preset_name=None,
    preset_why=None,
    place=None,
    locale=None,
    locale_why=None,
    prop_features=None,
    prop_note=None,
    prop_plan=None,
    radar_note=None,
    rail_build=None,
    rail_files_note=None,
    rails=None,
    real=None,
    ride=None,
    ring_note=None,
    road_cap_findings=None,
    road_graph=None,
    road_meshes=None,
    road_note=None,
    road_sign_plan=None,
    road_sign_rules=None,
    road_sign_warn=None,
    scape=None,
    scape_note=None,
    script_generators=None,
    sep_plan=None,
    sign_note=None,
    spray_boxes=None,
    spray_note=None,
    spray_placed=None,
    spray_unplaced=None,
    stand_note=None,
    stand_stats=None,
    standin_note=None,
    stands=None,
    structures=None,
    surface_grid=None,
    surface_note=None,
    tex_note=None,
    tile_count=None,
    tile_records=None,
    traps_after=None,
    traps_before=None,
    water=None,
    water_carve=None,
    water_decks=None,
    water_lines=None,
    water_note=None,
    zero_area_faces=None,
    zone_note=None,
    zone_plan=None,
) -> BuildResult:
    """The stages from the shops on: shops, safe houses, pickups, the script, the
    teleport places and the findings, from the world's state (the keyword arguments
    after ``head_layers``, all of ``_STATE``) and the build's own inputs, which carry
    what the script reads (missions, gangs, pins, weather, the starter house)."""
    install = str(inputs.install)
    library = str(inputs.library)
    recipe = inputs.recipe
    map_entry, map_edits = inputs.map_entry, inputs.edits
    opts = opts.model_copy(update={"building_preset": preset_name})
    progress.stage("shops")
    dropped: set[str] = set()
    stock = gstock.filtered_stock_lines(Path(install), False, dropped, ())
    if crowns is not None and prop_plan is not None:
        stock, tree_note = groundcover.retune_tree_ides(stock, install, out, MAP_DIR, prop_plan)
        canopy_note += f"; {tree_note}"
    shop_doors, shop_garages, shop_table, shop_notes, shop_inside = (), (), None, [], {}
    entrance_findings: list[str] = []  # picks without an entrance (findings)
    bay_garages: tuple = ()
    shop_services = {v for v in opts.shops.split(",") if v}
    # The fronts doors were found on, for the service scan (its candidates' doors as
    # this build finds them).
    services.write_door_fronts(out / services.DOOR_FRONTS_FILE, door_fronts, built)
    if shop_services or opts.garages:
        # Doors high over the ground with a long stair (docs/spikes/26): the marker
        # stands at the door's step, where the stair brings the player, whatever the
        # stair's layout (a switchback too: docs/spikes/47, report 104).
        high_served = {
            h.building
            for h in (scape.high_doors if scape is not None else ())
            if h.how in streetglue.SERVED
        }
        high_steps = [
            (d.x, d.y, d.step_top - datum)
            for d in (building_meshes.doors if building_meshes is not None else ())
            if d.building in high_served
        ]

        def shop_ground(x: float, y: float) -> float:
            xs = np.clip(np.array([x]), -coords.CORE_HALF_M, coords.CORE_HALF_M)
            ys = np.clip(np.array([y]), -coords.CORE_HALF_M, coords.CORE_HALF_M)
            g = float(terrain_height(heights, SPACING, core_origin, xs, ys)[0])
            for hx, hy, hz in high_steps:
                if math.hypot(hx - x, hy - y) < 2.5 and hz > g:
                    return hz
            if ride is None:
                return g
            top = float(ride[1].top(np.array([x]), np.array([y]))[0]) - datum
            return max(g, top - (graded.lift_m or 0.0)) if np.isfinite(top) else g

        shop_doors, shop_garages, shop_table, shop_notes, shop_inside = services.plan_shops(
            map_entry,
            install,
            stock,
            built,
            road_graph,
            shop_ground,
            shop_services,
            opts.garages,
            # One pick, one garage: the stock building, else the bay on the side of
            # its business, else the box in front of it.
            skip={g.pick_id for g in spray_placed}
            | housesglue.bay_pick_ids(garage_pre)
            | store_garage_picks,
            fronts=door_fronts,
            meshes=building_meshes,
            zone_plan=zone_plan,
        )
        # A roof on posts has no wall to hold a door: no marker in the open air under
        # a canopy (docs/spikes/47, reports 109-111).
        roof_ids = {b.id for b in (built or ()) if gbuildings.roof_only(b)}
        on_roof = [d for d in shop_doors if d.building in roof_ids]
        if on_roof:
            shop_doors = tuple(d for d in shop_doors if d.building not in roof_ids)
            shop_notes = [
                *shop_notes,
                *(f"{d.pick_id}: its building is a roof on posts, no door" for d in on_roof),
            ]
        bay_garages = tuple(shop_garages)  # boxes with no stock building: built bays
        side_bays = housesglue.bay_garage_plans(
            garage_pre,
            shop_table,
            shop_ground,
            variants={p.id: p.variant for p in services.picks(map_entry)[0] if p.variant},
        )
        shop_garages = tuple(spray_boxes) + tuple(shop_garages) + tuple(side_bays)
        if shop_doors or shop_garages:
            services.write_shop_ipl(shop_doors, shop_garages, maps / "shops.ipl")
            ipl_names.append("shops.ipl")
        shop_notes.append(
            f"{len(shop_doors)} doors ("
            + ", ".join(sorted({f"{d.service} {d.marker}" for d in shop_doors}))
            + f"), {len(shop_garages)} garages"
        )
        # No door marker on another's or inside a garage box, whatever placed it: the
        # door rule (``shop_doors.claim_entrances``) keeps the doors apart, and any
        # overlap left in the final plan is a finding, never silently stacked.
        from saearth.generate.shop_doors import door_overlaps

        overlaps_left = door_overlaps(shop_doors, shop_garages)
        entrance_findings += overlaps_left
        shop_notes += overlaps_left
        # The business stage settled which picks get an entrance before the fronts were
        # drawn (``services.settle_entrances``). A pick it let through that still has no
        # door here (a garage or bay built after the fronts took its room) would carry
        # a game shop's front without a way in: never expected, a finding if it happens.
        if shop_table is not None:
            door_ids = {d.pick_id for d in shop_doors}
            for p in services.picks(map_entry)[0]:
                if (
                    ("all" in shop_services or p.service in shop_services)
                    and shop_table.door_for(p.service, p.variant) is not None
                    and p.id not in door_ids
                    and p.id not in services.NO_ENTRANCE
                ):
                    entrance_findings.append(
                        f"{p.id}: no entrance in the final door plan, though the business "
                        "stage found room for one; it may carry a game shop's front"
                    )
    entrance_findings += list(services.NO_ENTRANCE.values())
    # Safe houses from the safe_house picks (docs/spikes/32-weather-and-safe-houses.md).
    house_plan, house_rooms, house_rules, house_note = None, {}, None, "safe houses: off"
    garage_pads: tuple = ()
    if opts.safe_houses:
        house_plan, house_rooms, house_rules, house_note = housesglue.plan(
            map_entry,
            install,
            stock,
            built,
            road_graph,
            housesglue.door_ground(
                heights,
                SPACING,
                core_origin,
                scape,
                building_meshes,
                datum,
                ride,
                (graded.lift_m or 0.0) if graded is not None else 0.0,
            ),
            [(d.x, d.y) for d in shop_doors],
            zone_plan,
            recipe.settings,
            reserved_enex=len(shop_doors),
            reserved_garages=len(shop_garages),
            drawn=housesglue.drawn_doors(building_meshes, datum),
            garage_supports=garage_pre,
            fronts=door_fronts,
        )
        if house_plan is not None and house_plan.houses:
            housesglue.write_files(house_plan, out, maps)
            # A painted pad the size of each garage box (docs/spikes/46, task 6).
            from saearth.generate.garagepads import plan_pads

            def pad_ground(x: float, y: float) -> float:
                xs = np.clip(np.array([x]), -coords.CORE_HALF_M, coords.CORE_HALF_M)
                ys = np.clip(np.array([y]), -coords.CORE_HALF_M, coords.CORE_HALF_M)
                return float(terrain_height(heights, SPACING, core_origin, xs, ys)[0])

            garage_pads = plan_pads(house_plan, pad_ground)
            # Pads only where the house has no real garage.
            real_boxes = {
                h.garage.name
                for h in house_plan.houses
                if h.garage is not None
                and h.garage_support is not None
                and h.garage_support.kind in REAL_GARAGE_KINDS
            }
            garage_pads = tuple(pd for pd in garage_pads if pd.garage not in real_boxes)
            ipl_names.append(housesglue.HOUSES_IPL)
    # Pickups, collectibles, stunt jumps and hidden vehicles from the library map's
    # pickup layer (docs/spikes/25-pickups-in-game.md).
    pickup_world, pickup_note = None, "pickups: off (--pickups none)"
    if opts.pickups.strip() and opts.pickups.strip() != "none":

        def pickup_ground(x: float, y: float) -> float:
            xs = np.clip(np.array([x]), -coords.CORE_HALF_M, coords.CORE_HALF_M)
            ys = np.clip(np.array([y]), -coords.CORE_HALF_M, coords.CORE_HALF_M)
            return float(terrain_height(heights, SPACING, core_origin, xs, ys)[0])

        pickup_world, pickup_note = pickupglue.plan(
            map_entry,
            opts.pickups,
            ground=pickup_ground,
            road_top=pickupglue.ride_top(ride, datum, (graded.lift_m or 0.0) if graded else 0.0),
            water_cover=water,
            datum=datum,
            buildings=built,
            standing=building_meshes.standing if building_meshes is not None else (),
            roads=road_graph,
            extent=extent,
            parked=len(script_generators or ()),
        )
        if pickup_world is not None:
            pickup_ipl = pickupglue.write_ipl_file(pickup_world, maps)
            if pickup_ipl is not None:
                ipl_names.append(pickup_ipl)
            hidden = pickupglue.car_generators(pickup_world)
            if hidden:
                script_generators = list(script_generators or ()) + hidden
    progress.stage("script")
    # The map's own models get their ids now, from what this install and this map's
    # gta.dat leave free (docs/spikes/27-performance-and-distance.md).
    id_note, terrain_ipls, limit_findings = write_tile_files(
        tile_records, ide_lines, stock, Path(install), out, maps, opts
    )
    requires = map_requirements(tile_records)
    ipl_names = terrain_ipls + ipl_names
    pad_dat: list[GtaDatLine] = []
    pad_early: list[GtaDatLine] = []
    garage_shells: tuple = ()
    garage_drives: tuple = ()
    # Every drive-in garage shows the stock sign of its service and kind and its
    # business's name, however it is made (saearth.generate.garage_signs).
    from saearth.build.glue import garagesigns

    sign_picks = services.picks(map_entry)[0] if (garage_pre or bay_garages or spray_placed) else ()
    garage_set_signs, garage_sign_notes = (
        garagesigns.set_signs(spray_placed, datum) if spray_placed else ([], [])
    )
    if spray_placed and not opts.no_signs:
        # A stock set with no mapped building has no name board from the sign stage.
        set_boards, set_board_notes = garagesigns.set_names(
            spray_placed,
            sign_picks,
            opts.building_preset,
            map_edits or (),
            install=install,
            library=library,
            datum=datum,
        )
        garage_set_signs += set_boards
        garage_sign_notes += set_board_notes
    if garage_pre or bay_garages:
        from saearth.generate.garagepads import (
            BAY_TINT,
            bay_shell,
            plan_driveways,
            plan_shells,
        )
        from saearth.generate.house_garages import REAL_KINDS

        def shell_ground(x: float, y: float) -> float:
            xs = np.clip(np.array([x]), -coords.CORE_HALF_M, coords.CORE_HALF_M)
            ys = np.clip(np.array([y]), -coords.CORE_HALF_M, coords.CORE_HALF_M)
            return float(terrain_height(heights, SPACING, core_origin, xs, ys)[0])

        # Every replaced footprint gets its garage, used by a house or not; a house's
        # garage, mapped or built, takes the house's wall and roof colours, so the two
        # read as one property (docs/spikes/74, 88).
        colours = building_meshes.colours if building_meshes is not None else {}
        tints = {
            str(f.footprint): colours[hid]
            for hid, f in (garage_pre or {}).items()
            if f.kind in REAL_KINDS and hid in colours
        }
        # A garage service whose stock building does not fit gets a drive-in bay built
        # onto its business, round its garage box (docs/spikes/74): never invisible.
        bays = [(f"bay:{g.pick_id}", bay_shell(g)) for g in bay_garages]
        bay_ids = frozenset(fid for fid, _ in bays) | {
            str(f.footprint) for f in (garage_pre or {}).values() if f.kind == "bay"
        }
        # A bay says what it is: its service's own door, the game's own sign of the
        # service and kind over it, its business's name and its own colours (owner,
        # 2026-11-29: "not even enclosed with a door, not clear what it is").
        bay_signs = garagesigns.bay_signs(bay_ids, sign_picks)
        bay_names: dict = {}
        if not opts.no_signs:
            bay_names, name_notes = garagesigns.bay_names(
                bay_ids, sign_picks, opts.building_preset, map_edits or ()
            )
            garage_sign_notes += name_notes
        tints.update({fid: BAY_TINT for fid in bay_ids})
        # The doors, measured on the user's own files: a house garage takes the stock
        # safe house garage door, a bay its service's door; the front wall is built
        # round the door (docs/spikes/77).
        house_door = None
        bay_doors = {}
        if opts.garage_doors:
            from saearth.build.glue import garagepads as doorglue

            # A model the map already defines (a stand-in, the stock spray garage) is
            # not defined a second time: such a door is left out.
            taken = doorglue.defined_names(maps)
            specs = {
                n: d
                for n, d in doorglue.door_specs(
                    install, library, [doorglue.HOUSE_DOOR, doorglue.BAY_DOOR]
                ).items()
                if n not in taken
            }
            house_door = specs.get(doorglue.HOUSE_DOOR.lower())
            bay_door = specs.get(doorglue.BAY_DOOR.lower(), house_door)
            bay_doors = {fid: bay_door for fid in sorted(bay_ids)} if bay_door else {}
        garage_shells = plan_shells(
            [(str(f.footprint), f.shell) for f in (garage_pre or {}).values()] + bays,
            shell_ground,
            tints,
            signs=bay_signs,
            door=house_door,
            doors=bay_doors,
            names=bay_names,
        )
        garage_drives = plan_driveways(
            [(str(f.footprint), f.driveway) for f in (garage_pre or {}).values() if f.driveway],
            shell_ground,
        )
    if garage_shells or garage_set_signs or garage_sign_notes:
        log.note(
            garagesigns.summary(garage_shells, garage_set_signs, sign_picks, garage_sign_notes)
        )
    if garage_pads or garage_shells or garage_set_signs:
        # After the tiles' ids, before the road signs' (their pool skips ours).
        from saearth.build.glue import garagepads as padglue

        pad_lines, pad_note = padglue.write(
            garage_pads,
            install,
            out,
            maps,
            models,
            stock,
            shells=garage_shells,
            doors=opts.garage_doors,
            driveways=garage_drives,
            signs=garage_set_signs,
        )
        log.note(pad_note)
        pad_dat = [
            GtaDatLine(Kind[k], f"{MAP_DIR}/{p}", level=0 if k == "COLFILE" else None)
            for k, p in pad_lines
            if k != "IDE_EARLY"
        ]
        pad_early = [
            GtaDatLine(Kind.IDE, f"{MAP_DIR}/{p}") for k, p in pad_lines if k == "IDE_EARLY"
        ]
    custom_dat: list[GtaDatLine] = []
    if custom_plan is not None and custom_plan.placed:
        # After the tiles' ids, as the garage pads (the pool skips what is defined).
        from saearth.build.glue import customglue

        custom_lines, custom_write_note = customglue.write(
            custom_plan, custom_floors or {}, datum, install, out, maps, models, stock
        )
        log.note(custom_write_note)
        custom_dat = [
            GtaDatLine(Kind[k], f"{MAP_DIR}/{p}", level=0 if k == "COLFILE" else None)
            for k, p in custom_lines
        ]
    sign_dat: list[GtaDatLine] = []
    # The garage doors' IDE: before the first IPL line, where the game reads
    # object.dat (a door without its row is a wall).
    early_ide: list[GtaDatLine] = list(pad_early)
    if kitglue.FIELD_FENCE_IDE in fence_files:
        # Its object.dat row applies only when the model is defined before the first
        # IPL line of gta.dat (docs/spikes/44), as the sign posts' IDE.
        early_ide.append(GtaDatLine(Kind.IDE, f"{MAP_DIR}/{kitglue.FIELD_FENCE_IDE}"))
        sign_dat.append(GtaDatLine(Kind.COLFILE, f"{MAP_DIR}/{kitglue.FIELD_FENCE_COL}", level=0))
    knock_over_posts = 0
    if road_sign_plan is not None and road_sign_rules is not None:
        # Sign models take ids after the tiles' (docs/spikes/35).
        import json

        from saearth.text import load_font_set as _fonts

        # Free-standing posts knock over as the stock sign poles do, as many as the
        # game's Dummys pool has room for after the map's other dynamic objects
        # (docs/spikes/44-knock-over-signs.md).
        rs_room, rs_other = roadsignglue.dummy_room(Path(install), maps)
        rs_lines, rs_note, rs_text, rs_rows, rs_counts = roadsignglue.write(
            road_sign_plan,
            road_sign_rules,
            road_sign_warn,
            install,
            out,
            maps,
            models,
            heights,
            stock,
            _fonts(),
            knock_over=opts.knock_over_signs,
            room=rs_room,
            surface=roadsignglue.ride_surface(
                ride, datum, graded.lift_m if graded is not None else None, scape
            ),
        )
        log.note(rs_note)
        knock_over_posts = rs_counts.get("knock_over", 0)
        log.note(
            f"knock-over signs: {knock_over_posts} posts dynamic, "
            f"{rs_counts.get('fixed_by_room', 0)} kept fixed for want of Dummys room "
            f"(room {rs_room}); the map's other dummies {rs_other}"
        )
        if rs_rows:
            from saearth.writers.objectdat import read_rows, slots_used, write_object_dat

            stock_od = (Path(install) / "data" / "object.dat").read_text(encoding="latin-1")
            (out / "data").mkdir(parents=True, exist_ok=True)
            write_object_dat(stock_od, rs_rows, out / "data" / "object.dat")
            log.note(
                f"object.dat: the user's file plus {len(rs_rows)} rows of ours; object-info "
                f"slots {slots_used(read_rows(stock_od))} -> "
                f"{slots_used(read_rows((out / 'data' / 'object.dat').read_text('latin-1')))} "
                f"of 160"
            )
        log.note(
            "road signs in a keep-out (offline measure, target none): "
            + str(
                gsigns_measure(
                    road_sign_plan.posts,
                    kit_space,
                    built,
                    road_sign_rules.num("place", "band", 0.55),
                )
            )
        )
        (out / "roadsigns.json").write_text(
            json.dumps(
                {
                    "posts": [
                        {
                            "id": p.id,
                            "kind": p.kind,
                            "face": p.face,
                            "source": p.source,
                            "x": round(p.x, 1),
                            "y": round(p.y, 1),
                            "heading": round(p.heading, 1),
                            "names": [n for n, _ in p.names],
                            "wall": p.wall,
                        }
                        for p in road_sign_plan.posts
                    ],
                    "text": rs_text,
                    "counts": road_sign_plan.counts(),
                    "rejected": road_sign_plan.rejected,
                    "text_refused": road_sign_plan.text_refused,
                },
                indent=1,
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        for kind, path in rs_lines:
            line = GtaDatLine(
                Kind[kind], f"{MAP_DIR}/{path}", level=0 if kind == "COLFILE" else None
            )
            if kind == "IDE" and rs_rows:
                # The game reads object.dat at the first IPL line of gta.dat and skips a
                # row whose model is not defined by then: this IDE goes before that line.
                early_ide.append(line)
            else:
                sign_dat.append(line)
    # The game's placement pools: thin optional placements by rule when a budget is passed,
    # stop with a plain error when even that does not fit (docs/spikes/59).
    import json

    od_path = out / "data" / "object.dat"
    od_text = (od_path if od_path.is_file() else Path(install) / "data" / "object.dat").read_text(
        encoding="latin-1"
    )
    rs_json = out / "roadsigns.json"
    rs_posts = (
        json.loads(rs_json.read_text(encoding="utf-8")).get("posts", [])
        if rs_json.is_file()
        else []
    )
    pool_report = poolguard.guard(maps, od_text, rs_posts)
    log.note(pool_report.note())
    if pool_report.removed:
        pool_findings = (
            analysis.make(
                "placements_thinned",
                "medium",
                None,
                ["placement-pools"],
                "The map placed more objects than the game's placement pools hold with "
                "headroom, so optional ones were left out by rule: "
                + ", ".join(f"{v} {k}" for k, v in pool_report.removed.items())
                + ". Buildings, roads, shops, safe houses and pickups are never thinned.",
                (),
                {
                    "buildings": pool_report.buildings,
                    "dummies": pool_report.dummies,
                    **{k.replace(" ", "_"): v for k, v in pool_report.removed.items()},
                },
            ),
        )
    # Dummys at game start, counted from every placement file written (docs/spikes/44):
    # past the stock pool the map records the raised pool for the plugin to check and
    # needs the plugin.
    dummies = roadsignglue.dummy_estimate(
        roadsignglue.map_dummies(Path(install), maps, skip_prefix="//") + knock_over_posts
    )
    dummy_need = roadsignglue.record_limits(out, dummies)
    log.note(
        f"Dummys pool at game start: about {dummies} (stock pool "
        f"{roadsignglue.DUMMY_POOL_STOCK}, raised by the plugin to {roadsignglue.DUMMY_POOL}, "
        f"of which the map may fill {roadsignglue.DUMMY_MAP_SHARE})"
        + ("; needs the runtime plugin" if dummy_need else "")
    )
    if dummy_need:
        need = dict(requires.get("runtime_plugin") or {})
        need.setdefault("reason", "dummy_pool")
        need.update(dummy_need)
        requires = {**requires, "runtime_plugin": need}
    ours = format_gta_dat(
        [
            GtaDatLine(Kind.COLFILE, f"{MAP_DIR}/terrain.col", level=0),
            GtaDatLine(Kind.IDE, f"{MAP_DIR}/terrain.ide"),
            *(GtaDatLine(Kind.IPL, f"{MAP_DIR}/{ipl_name}") for ipl_name in ipl_names),
            *pad_dat,
            *custom_dat,
            *sign_dat,
        ]
    )
    text = (
        "\n".join(before_first_ipl(stock, early_ide)).rstrip()
        + "\n\n# sa-earth real terrain spike\n"
        + ours
    )
    (out / "data" / "gta.dat").write_text(text, encoding="latin-1", newline="\r\n")
    # Nothing placed may be undefined: the game crashes on launch on the first
    # placement whose model no loaded IDE defines (docs/spikes/77).
    undefined = undefined_placements(text, out, Path(install), maps)
    if undefined:
        raise ValueError(
            "the map places models that no loaded IDE defines: "
            + ", ".join(f"{name} (id {mid}) in {where}" for where, mid, name in undefined[:8])
        )
    # Nor may a model name have two ids (or an id two names): the game streams the id
    # that has no file forever and freezes (docs/spikes/80).
    twice = definitions_twice(text, out, Path(install), maps)
    if twice:
        raise ValueError("the map defines models twice: " + "; ".join(twice[:8]))
    if water is not None:
        # The game reads data/water.dat; ModLoader takes this one in place of the stock
        # file, so stock water (ocean pieces, inland lakes) is gone with it.
        planes = [
            WaterPlane(
                tuple(
                    WaterVertex(x, y, z, 0.0, 0.0, gwater.WAVE_AMPLITUDE, gwater.WAVE_FREQUENCY)
                    for x, y, z in rect.corners(datum)
                )
            )
            for rect in water.rects
        ]
        write_water(planes, out / "data" / "water.dat")
    if opts.procobj and surface_grid is not None:
        # Ground clutter by surface kind from the user's own file (docs/spikes/31).
        procobj, procobj_rows = plantbudget.procobj_text(
            (Path(install) / "data" / "procobj.dat").read_text(encoding="latin-1")
        )
        (out / "data").mkdir(parents=True, exist_ok=True)
        (out / "data" / "procobj.dat").write_text(procobj, encoding="latin-1", newline="")
        log.note(f"procobj.dat: {procobj_rows} rows (ours: {plantbudget.PROCOBJ_ROWS_NOTE})")
    if opts.far_clip > 0:
        gstock.patch_timecyc(
            Path(install) / "data" / "timecyc.dat",
            out / "data" / "timecyc.dat",
            opts.far_clip,
            -1,
        )

    def ground(x: float, y: float) -> float:
        col_index = round((x + coords.CORE_HALF_M) / SPACING)
        row_index = round((y + coords.CORE_HALF_M) / SPACING)
        return float(heights[row_index, col_index])

    def ground_bilinear(x: float, y: float) -> float:
        x = min(max(x, -coords.CORE_HALF_M), coords.CORE_HALF_M)
        y = min(max(y, -coords.CORE_HALF_M), coords.CORE_HALF_M)
        origin = (-coords.CORE_HALF_M, -coords.CORE_HALF_M)
        return float(terrain_height(heights, SPACING, origin, np.array([x]), np.array([y]))[0])

    script_dir = out / "data" / "script"
    script_dir.mkdir(parents=True)

    def standing_ground(x: float, y: float) -> float:
        # The road surface where there is one (as rail_ground), else the terrain.
        g = ground_bilinear(x, y)
        if ride is None:
            return g
        top = float(ride[1].top(np.array([x]), np.array([y]))[0]) - datum
        return max(g, top - (graded.lift_m or 0.0)) if np.isfinite(top) else g

    # Drawn solid things (footprints, garages, stairs, walls, pier decks): parked
    # vehicles, restart points and teleport places keep clear of them (owner's play
    # test of Cork, reports 175, 180, 181).
    from saearth.build.glue import clearglue
    from saearth.generate import clearance as gclear

    solids = clearglue.solid_index(
        built,
        skipped=[bid for bid, _ in (building_meshes.skipped if building_meshes else ())],
        spray_placed=spray_placed or (),
        garage_pre=garage_pre,
        bay_garages=bay_garages,
        scape=scape,
        kit_plan=kit_plan,
        pier_plan=pier_plan,
        ground=clearglue.terrain_ground(real, SPACING, core_origin, coords.CORE_HALF_M),
    )
    clear_changed: dict[str, list[str]] = {}
    car_sizes: dict[int, Any] = {}
    car_labels: list[str] = []
    if script_generators:
        parked_ids = [g.id for g in parking_plan.generators] if parking_plan is not None else []
        car_labels = [
            parked_ids[k] if k < len(parked_ids) else f"hidden_vehicle_{k - len(parked_ids)}"
            for k in range(len(script_generators))
        ]
        car_sizes = clearglue.vehicle_sizes(install, [g.model_id for g in script_generators])
        script_generators, car_labels, cars_dropped = clearglue.keep_cars_clear(
            script_generators, car_labels, solids, car_sizes
        )
        clear_changed["vehicle"] = [f"dropped {c.line()}" for c in cars_dropped]
    # Mission and job points: on the surface the player stands on there (a step, a porch
    # deck, a sidewalk, not the terrain beneath it) and clear of the drawn solids, the
    # way restart points are (validation D1: a pickup buried under a porch stair).
    mission_ground = clearglue.StandGround(
        standing_ground,
        (
            scape.structures.collision if scape is not None else None,
            building_meshes.collision if building_meshes is not None else None,
            structures.collision if structures is not None else None,
        ),
        datum,
    )
    mission_sizes: dict[int, Any] = {}

    def mission_size(model: int) -> Any:
        if model not in mission_sizes:
            mission_sizes[model] = clearglue.vehicle_sizes(install, [model]).get(model)
        return mission_sizes[model]

    # Mission points keep clear of the colliding tree trunks too (a crew in the woods,
    # a bike at a track's start: story terrain missions, docs/research/terrain-missions.md).
    # ... and clear of the map's pickups: a safe house's for-sale sign, the weapons and
    # collectibles (validation F4: a contact's marker on a for-sale sign).
    pickup_points = [
        (float(h.sale[0]), float(h.sale[1]))
        for h in (house_plan.houses if house_plan is not None else ())
    ] + [(q.x, q.y) for q in (pickup_world.placed if pickup_world is not None else ())]
    # ... and with room to stand and a clear way in from two sides (validation N1: a
    # contact's marker against a wall).
    mission_points = clearglue.MissionPoints(
        solids, mission_size, clearglue.Trunks.of_stands(stands), pickup_points, mission_ground
    )
    # Boats of missions float on the water this build draws, and their checkpoints stand
    # on its surface (story terrain kind water, docs/research/terrain-missions.md).
    mission_water = (
        clearglue.MissionWater.of_build(
            gwater.BuiltWater(water.rects, real, SPACING, core_origin),
            datum,
            mission_size,
            solids,
        )
        if water is not None
        else clearglue.NO_MISSION_WATER
    )

    # The new-game start: outside the starter house, else beside a road near the centre,
    # never inside a footprint, water or a keep-out (docs/spikes/54, fault 4).
    from saearth.generate.start_point import choose_start

    start_pick = choose_start(
        starter=house_plan.starter if house_plan is not None else None,
        roads=road_graph.edges if road_graph is not None else (),
        footprints=[b.outer for b in built],
        water=[(q.x0, q.y0, q.x1, q.y1) for q in water.rects] if water is not None else (),
        keep_out=tuple(air_keep)
        + (rail_build.keep if rail_build is not None else ())
        + tuple(edge_keep),
        ground=standing_ground,
        half_m=coords.CORE_HALF_M,
    )
    start = (start_pick.x, start_pick.y, start_pick.z + 1.0)
    log.note(
        f"new-game start ({start_pick.how}): {start_pick.note}, "
        f"heading {start_pick.heading_deg % 360.0:.1f} (game degrees, 0 north, 90 west)"
    )

    # Restart points from the hospital and police picks (docs/spikes/20-shop-doors.md),
    # else the player start.
    restarts = None
    restart_note = "restarts: the player start (--no-service-restarts)"
    if opts.service_restarts:
        restarts, restart_note = services.restart_plan(
            map_entry,
            built,
            road_graph,
            standing_ground,
            (start[0], start[1], start_pick.z),
            solids=solids,
            fronts=door_fronts,
            meshes=building_meshes,
        )
        clear_changed["restart"] = [n for n in restarts.notes if "drawn solid" in n]
    stock_tables = None
    script_shops = None
    houses_on = house_plan is not None and bool(house_plan.houses)
    if houses_on and shop_table is None:
        from saearth.generate.shop_doors import load_door_table

        shop_table = load_door_table()
    if shop_table is not None and (shop_doors or shop_garages or houses_on):
        from saearth.scm.shops import Blip

        blips = []
        if opts.shop_blips:
            blips = [Blip(d.x, d.y, d.z, d.sprite) for d in shop_doors if d.sprite > 0]
            for g in shop_garages:
                if g.sprite > 0:
                    blips.append(Blip(g.corner[0], g.corner[1], g.corner[2] + 0.5, g.sprite))
        stock_tables, script_shops, table_notes = services.resolve_shop_table(
            install,
            shop_table,
            {d.marker for d in shop_doors} | ({"CHANGER"} if houses_on else set()),
            stock,
            blips,
            script_settings.unlock_weapon_tiers if opts.shop_globals is None else opts.shop_globals,
        )
        shop_notes += table_notes
    house_script = None
    if houses_on and stock_tables is not None:
        house_script, script_notes = housesglue.house_script(
            house_plan,
            install,
            house_rules,
            house_rooms,
            housesglue.house_settings(recipe.settings)["saving"],
        )
        house_note += "; " + "; ".join(script_notes)
    elif houses_on:
        house_note += "; no house script: the user's main.scm is not the expected one"
    weather_cycle, weather_note = housesglue.weather_cycle_for(
        recipe, map_entry.map_id if map_entry is not None else recipe.name
    )
    # Side jobs lifted from the user's own main.scm (docs/spikes/56), off by default.
    mission_script = None
    economy_script = None
    if opts.side_jobs:
        from saearth.build.glue import sidejobs

        job_data = sidejobs.job_map_data(
            restarts,
            road_graph,
            zone_plan,
            shop_garages,
            mission_ground,
            len(stock_tables.model_names) if stock_tables is not None else 1,
        )
        mission_script, job_notes = sidejobs.side_job_script(
            install,
            opts.side_jobs,
            map_data=job_data,
            edits=map_edits or (),
            ground=mission_ground,
            half=coords.CORE_HALF_M - 50.0,
            story=sidejobs.story_context(map_entry, zone_plan, start, map_edits or (), shop_doors),
            points=mission_points,
            water=mission_water,
        )
        for line in job_notes:
            log.note(line)
        # Money without cheats (docs/spikes/72): income, the job board, betting.
        from saearth.build.glue import economy as econglue

        mission_script, economy_script, econ_notes = econglue.economy_parts(
            opts.side_jobs,
            mission_script,
            house_script,
            start,
            work_doc=econglue.work_doc(map_entry),
            ground=mission_ground,
            half=coords.CORE_HALF_M - 50.0,
            zone_plan=zone_plan,
            betting_doors=sum(1 for d in shop_doors if d.marker == econglue.BETTING_MARKER),
            points=mission_points,
        )
        for line in econ_notes:
            log.note(line)
    # The gyms' fighting styles (saearth.scm.gyms): the stock mission of each gym room
    # a door of the map leads into, with our copy of the stock thread that starts it.
    from saearth.build.glue import gyms as gymglue

    gym_markers = {d.marker for d in shop_doors if d.service == gymglue.GYM_SERVICE}
    if gym_markers:
        mission_script, gym_notes = gymglue.add_gyms(
            install,
            mission_script,
            services.kept_interior_areas(install, stock, gym_markers),
            gym_markers,
        )
        for line in gym_notes:
            log.note(line)
    if mission_script is not None:
        from saearth.build.glue import sidejobs as _sjtext

        _sjtext.write_text(out, mission_script, install)
    # Gang territory (docs/spikes/68): by rule and hand edits, set at a new game.
    gang_zones = None
    if opts.side_jobs:
        from saearth.build.glue import sidejobs as _sj

        if _sj.gangs_on(opts.side_jobs):
            gang_zones, gang_notes = _sj.gang_strengths(zone_plan, start, map_edits or ())
            for line in gang_notes:
                log.note(line)
    if zone_plan is not None and map_entry is not None:
        from saearth.api.gangs import write_zones

        write_zones(map_entry.model_dir, zone_plan, (start[0], start[1]))
    from saearth.build import continuity

    index = continuity.layout(
        mission_script, house_script, zone_plan if gang_zones is not None else None
    )
    if map_entry is not None:
        mission_script, house_script, gang_zones, start_money = continuity.apply(
            map_entry.model_dir / continuity.SEED,
            index,
            mission_script,
            house_script,
            gang_zones,
            start_money,
        )
    # Street machines, food carts and gym machines run their stock scripts
    # (saearth.scm.brains): registered at a new game, as the stock start-up does.
    from saearth.build.glue import brains as brainsglue

    stock_tables, brain_table, brain_notes = brainsglue.brain_script(install, stock_tables)
    for line in brain_notes:
        log.note(line)
    # The mod garages (saearth.scm.modshops): a copy of the user's own mod-shop script
    # with the map's garages in it, carried in main.scm, and our start condition for it.
    from saearth.build.glue import modshops as modglue
    from saearth.generate.shop_doors import load_door_table as _doors

    mod_script, mod_notes, mod_report = modglue.mod_shop_parts(
        install,
        shop_garages,
        [p.id for p in services.picks(map_entry)[0]],
        script_dir,
        stock_tables,
        shop_table if shop_table is not None else _doors(),
    )
    for line in mod_notes:
        log.note(line)
    # Picks beyond what the stock script serves are left out of the build: named here
    # as check_build names them.
    for line in services.garage_kind_problems(map_entry):
        log.note(f"mod garages: {line}")
    modglue.write_report(out, mod_report)
    # The parachute and the camera (saearth.scm.carried): the stock script of each item
    # the map's pickups give, started as the stock main loop starts it.
    from saearth.build.glue import carried as itemglue

    stock_tables, item_scripts, item_notes = itemglue.carried_scripts(
        install,
        itemglue.pickup_models(pickup_world.script if pickup_world is not None else None),
        stock_tables,
    )
    for line in item_notes:
        log.note(line)
    # The zone labels the script names come from the same plan as info.zon.
    write_minimal_scm(
        script_dir / "main.scm",
        start,
        hospitals=restarts.points("hospital") if restarts is not None else None,
        police=restarts.points("police") if restarts is not None else None,
        zone_population=zone_plan.population() if zone_plan is not None else None,
        car_generators=script_generators,
        stock=stock_tables,
        shops=script_shops,
        start_money=start_money,
        pickups=pickup_world.script if pickup_world is not None else None,
        houses=house_script,
        weather=True,
        missions=mission_script,
        start_heading=start_pick.heading_deg,
        gang_zones=gang_zones,
        economy=economy_script,
        brains=brain_table,
        mod_shops=mod_script,
        carried=item_scripts,
    )
    # The weather sequence and the save folder of this build (saearth-map.ini).
    build_id = housesglue.finish_settings(
        out,
        map_entry.map_id if map_entry is not None else recipe.name,
        weather_cycle,
        "saearth-generator-2|" + continuity.layout_signature(index),
    )
    if map_entry is not None:
        from saearth.api.services import _write_atomic

        # With where this build keeps progress and the territory its New Game sets, so
        # a later layout can still read its saves (the fingerprint hashes only the layout).
        _write_atomic(
            map_entry.path / "save-index" / f"{build_id}.json",
            continuity.with_reading(index, gang_zones),
        )
    house_note += f"; build fingerprint {build_id}"

    if scape is not None and road_meshes is not None:
        # Stairs, walks and rails against the roads and placed objects (docs/spikes/30).
        log.note(
            streetglue.measure_note(
                scape,
                road_meshes,
                streetglue.placed_objects(prop_plan, stands, parking_plan),
                forecourts,
            )
        )
    # Places for the plugin's teleport keys (saearth-places.txt beside the exe).
    progress.stage("places")
    places = play_places(
        heights,
        road_graph,
        building_set,
        prop_features,
        start=(start_pick.x, start_pick.y),
        start_heading=start_pick.heading_deg,
    )
    places += pinned_place_lines(recipe.settings, map_edits)
    places += mapextras.extra_places(parking_plan, air_grade)
    if restarts is not None:
        places += services.restart_places(restarts)
    places += services.shop_places(shop_doors, shop_garages)
    places += housesglue.places(house_plan)
    if forecourts:
        from saearth.build.glue import forecourtglue

        places += forecourtglue.places(forecourts)
    if pickup_world is not None:
        places += list(pickup_world.places)
    if kit_plan is not None:
        kit_buildings = building_set.buildings if building_set else ()
        places += kitglue.places(kit_plan, kit_space, kit_buildings)
    if road_sign_plan is not None:
        places += roadsignglue.places(road_sign_plan, None)
    if rail_build is not None and rail_build.plan.route is not None:
        places += railway.places(rail_build, graded)
    places += edge_place_lines
    # No teleport place inside a drawn solid: the plugin puts a "ground" place on the
    # first thing drawn there (a roof); the owner's pinned places stay as he set them.
    pinned_names = [ln.split()[0] for ln in pinned_place_lines(recipe.settings, map_edits) if ln]
    places, place_moves = clearglue.keep_places_clear(places, solids, skip=pinned_names)
    clear_changed["place"] = place_moves
    clear_changed["mission"] = mission_points.changed
    clear_spots = [
        *(
            clearglue.car_spot(g, lb, car_sizes)
            for g, lb in zip(script_generators or (), car_labels, strict=True)
        ),
        *clearglue.restart_spots(restarts),
        *clearglue.place_spots(places, skip=pinned_names),
        *mission_points.spots,
    ]
    clear_left = gclear.audit(clear_spots, solids)
    log.note(clearglue.write_report(out, solids, clear_spots, clear_left, clear_changed))
    (out / PLACES_FILE).write_text("\n".join(places) + "\n", encoding="ascii", newline="\n")

    progress.stage("findings")
    # The "needs a look" list (docs/spikes/14-bridges-and-findings.md).
    stage_notes = [("props", n) for n in (prop_plan.notes if prop_plan is not None else ())]
    stage_notes += [("parked", n) for n in (parking_plan.notes if parking_plan else ())]
    stage_notes += [("models", n) for n in limit_findings]
    stage_notes += [("shops", n) for n in shop_notes if "roof on posts" in n and "left out" in n]
    # Picks kept without an entrance (by hand, or no candidate left) and any late miss.
    stage_notes += [("shops", n) for n in entrance_findings]
    # Every mapped fuel station not built with a canopy and pumps (docs/spikes/75).
    stage_notes += [("fuel", n) for n in (fuel_findings or ())]
    if restarts is not None:
        # No hospital or police station in the map data: say how the respawn was placed.
        stage_notes += [
            ("restarts", n)
            for n in restarts.notes
            if "in the map data" in n or "no usable pick" in n
        ]
    stage_notes += [
        (
            "garages",
            f"{pid}: the stock garage does not fit ({why}); a drive-in bay is built onto "
            "its building instead",
        )
        for pid, why in spray_unplaced
    ]
    # A garage service with nothing drawn at its spot (docs/spikes/74).
    stage_notes += [
        ("garages", f"{n}: nothing is drawn for this service")
        for n in shop_notes
        if n.endswith("no garage")
        and not any(
            n.startswith(k[len(housesglue.BAY_PREFIX) :] + ":")
            for k in (garage_pre or {})
            if k.startswith(housesglue.BAY_PREFIX)
        )
    ]
    stage_notes += [("zones", n) for n in (zone_plan.notes if zone_plan is not None else ())]
    pickup_findings = tuple(pickup_world.findings()) if pickup_world is not None else ()
    stage_notes += [("airfield", n) for n in (air_grade.notes if air_grade is not None else ())]
    if road_graph is not None and not opts.no_paths:
        stage_notes += [("paths", n) for n in compiled.report.notes]
    if water is not None and water.dropped_regions:
        # Name the largest pieces: a quad-budget drop can be a whole reach of a town's
        # river (docs/spikes/46). One note, so its finding ID stays stable.
        areas = {f"{r.body_id}#{r.reach}": r.patch.area_m2 for r in water_carve.levels.regions}
        biggest = sorted(water.dropped_regions, key=lambda d: (-areas.get(d[0], 0.0), d[0]))
        as_creeks = set(water.channels_as_creeks)
        stage_notes.append(
            (
                "water",
                f"{len(water.dropped_regions)} water pieces not drawn "
                f"({sum(areas.get(d[0], 0.0) for d in biggest):.0f} m2"
                + (f"; {len(as_creeks)} of them drawn as creek beds" if as_creeks else "")
                + "); largest: "
                + "; ".join(
                    f"{n} {areas.get(n, 0.0):.0f} m2 ({w}"
                    + (", drawn as a creek bed" if n in as_creeks else "")
                    + ")"
                    for n, w in biggest[:6]
                ),
            )
        )
    stage_notes += edgeglue.findings(edge_audit, traps_after)
    if edge_plan is not None or traps_after is not None:
        edgeglue.write_report(
            out, edge_plan, edge_audit, traps_before, traps_after, beach_plan, datum
        )
    abut = abutment_points(road_graph, graded.profiles) if road_graph is not None else None
    if ride is not None:
        needslook.write_ride(out, ride)
    findings_note = needslook.write_findings(
        out,
        None,
        map_edits,
        graph_before_clean=graph_before_clean,
        road_graph=road_graph,
        bridge_step=bridge_step,
        plan=sep_plan,
        graded=graded if road_graph is not None else None,
        road_meshes=road_meshes,
        rails=rails,
        water=water_lines,
        edit_orphans=edit_orphans,
        terrain=lambda x, y: terrain_height(real, SPACING, core_origin, x, y),
        abutments=None if abut is None else (lambda x, y: ramp_weight(x, y, abut) < 1.0),
        traffic_classes=TRAFFIC_CLASSES,
        building_overlaps=overlaps.roads if building_set is not None else (),
        building_centroids={b.id: b.centroid for b in building_set.buildings}
        if building_set is not None
        else None,
        unlit=prop_plan.signal_unlit if prop_plan is not None else (),
        zone_dropped=zone_plan.dropped if zone_plan is not None else (),
        zone_positions=needslook.place_positions(library, frame, extent) if zone_plan else None,
        parking_emptied=parking_plan.emptied if parking_plan is not None else (),
        notes=stage_notes,
        in_water=water_carve.roads_in_water if water_carve is not None else (),
        water_visible=(
            visible_water(water, graded) if water is not None and graded is not None else None
        ),
        water_decks=water_decks,
        source=source,
        extra=(
            tuple(railway.findings(rail_build, building_set) if rail_build is not None else ())
            + pickup_findings
            + tuple(analysis.detect_open_pads(house_plan))
            + tuple(clearglue.findings(clear_left))
            + tuple(
                analysis.detect_door_steps(
                    services.door_step_items(real, spray_placed or (), SPACING, core_origin)
                )
            )
            + building_losses_findings(building_loss_items)
            + tuple(road_cap_findings)
            + tuple(pool_findings)
            + tuple(
                analysis.detect_structure_notes(road_graph, structures.notes)
                if structures is not None
                else ()
            )
        ),
        ride=ride,
    )

    steep = np.unravel_index(
        int(np.argmax(np.hypot(*np.gradient(heights, SPACING)))), heights.shape
    )
    steep_x = -coords.CORE_HALF_M + steep[1] * SPACING
    steep_y = -coords.CORE_HALF_M + steep[0] * SPACING
    log.note(f"Wrote {out}")
    log.note(
        f"{recipe.name}: real elevation {real.min():.1f}..{real.max():.1f} m, datum {datum:.1f}, "
        f"game Z {heights.min():.1f}..{heights.max():.1f}; {tile_count} tiles + {tile_count} LODs"
    )
    log.note(ring_note)
    log.note(road_note)
    log.note(water_note)
    log.note(exits_note)
    if traps_after is not None:
        log.note("water exits (final collision): " + traps_after.summary())
    log.note(edge_note)
    log.note(edge_files_note)
    if edge_audit is not None:
        log.note(edgeglue.audit_note(edge_audit))
    log.note(building_note)
    log.note(entrance_note)
    log.note(bank_note)
    log.note(scape_note)
    log.note(standin_note)
    log.note(prop_note)
    log.note(surface_note)
    if stands is not None:
        stand_note += (
            f"; in forest models: {stand_stats['trees']} trees in {stand_stats['tiles']} "
            f"tiles (none left out: models over the vertex limit are split), "
            f"{stand_stats['boxes']} trunk boxes"
        )
    log.note(stand_note)
    log.note(canopy_note)
    log.note(tex_note)
    log.note(radar_note)
    log.note(id_note)
    log.note(
        f"flat ground: {flat_stats['removed']} vertices removed, ground model triangles "
        f"{flat_stats['before']} -> {flat_stats['after']}, {flat_stats['seconds']:.1f} s"
    )
    log.note(model_note(tile_records, largest, model_notes))
    log.note(
        f"night look: {night_stats['night']} of {night_stats['models']} models with night "
        f"colours, {night_stats['lights']} lights (docs/spikes/31)"
    )
    if building_meshes is not None:
        log.note(
            "largest tiles (vertices, faces, tile): "
            f"model {largest['model']}, collision {largest['collision'][:3]} "
            f"({largest['collision'][3]} bytes as a COL entry), stand-in {largest['stand-in']}; "
            "limit 65535 vertices and faces per model"
        )
    log.note(
        f"collision: {zero_area_faces} zero-area faces left out of the tiles' collision "
        "(docs/spikes/13-invisible-walls.md)"
    )
    log.note(path_note)
    if rail_build is not None:
        log.note(rail_build.note)
        log.note(railway.separation_note(rail_build, graded, heights, datum, SPACING))
        log.note(rail_files_note)
    log.note(air_note)
    log.note(zone_note)
    log.note(parked_note)
    log.note(restart_note)
    log.note(spray_note)
    log.note(sign_note)
    log.note(fuel_note)
    log.note(f"script: start money {start_money}, weapon tiers {script_settings.weapon_tiers}")
    if shop_notes:
        log.note("shops: " + "; ".join(shop_notes))
    log.note(pickup_note)
    log.note(house_note)
    log.note(weather_note)
    log.note(findings_note)
    log.note(
        f"{len(stock)} stock gta.dat lines kept; "
        f"far clip {opts.far_clip:g}; start {start[0]:.0f}, {start[1]:.0f}, {start[2]:.1f}; "
        f"centre ground {ground(0, 0):.1f}; steepest at ({steep_x:.0f}, {steep_y:.0f})"
    )
    progress.stage("done")
    layers = dict(head_layers or {})
    layers.update(
        (k, v)
        for k, v in locals().items()
        if k not in ("opts", "inputs", "log", "progress", "source", "out", "head_layers", "layers")
    )
    return BuildResult(
        out=out,
        places=places,
        findings_note=findings_note,
        layers=layers,
        requires=requires,
        building_preset={"name": preset_name, "chosen_by": preset_why},
        country=(place.to_json() if place is not None else {})
        | ({"locale": locale.name} if locale is not None else {})
        | ({"locale_chosen_by": locale_why} if locale is not None and locale_why else {}),
    )


_STATE = tuple(
    name
    for name in inspect.signature(_finish).parameters
    if name
    not in (
        "opts",
        "inputs",
        "out",
        "log",
        "progress",
        "source",
        "script_settings",
        "start_money",
        "head_layers",
    )
)
"""The world's locals the stages from the shops on use: what a stored world keeps."""


def _drawn_surface(road_meshes: Any) -> Any:
    """A sampler of the road as it is drawn (carriageways and junction surfaces), or
    None without one. Props, kit and road signs keep off it: a junction's surface
    reaches further than the widths of its streets (docs/spikes/112)."""
    if road_meshes is None:
        return None
    from saearth.build.glue import forecourtglue

    return forecourtglue.on_carriage_of(road_meshes)[1]


def _drawn_road(road_meshes: Any) -> Any:
    """``_drawn_surface`` as a test of points, or None."""
    if road_meshes is None:
        return None
    from saearth.build.glue import forecourtglue

    return forecourtglue.on_carriage_of(road_meshes)[0]


def _takes(function: Any) -> frozenset[str]:
    return frozenset(inspect.signature(function).parameters) - _NOT_STATE


_NOT_STATE = frozenset(
    {"opts", "inputs", "out", "log", "progress", "source", "script_settings", "start_money"}
    | {"head_layers", "tile_store"}
)
_SEGMENTS = {gstages.TERRAIN: _terrain, gstages.STREETS: _streets, gstages.WORLD: _placements}
"""The stages before each cut, from the cut before it."""
_SEGMENT_TAKES = {cut: _takes(f) for cut, f in _SEGMENTS.items()}
_CUT_STATE = {
    gstages.WORLD: frozenset(_STATE),
    gstages.STREETS: _SEGMENT_TAKES[gstages.WORLD] | frozenset(_STATE),
    gstages.TERRAIN: _SEGMENT_TAKES[gstages.STREETS]
    | _SEGMENT_TAKES[gstages.WORLD]
    | frozenset(_STATE),
}
"""The names each cut keeps: those any later stage reads. The rest of the build's
inputs (the options, the game folder and library as text, the recipe, the map and its
edits) are taken from the build's own inputs after each cut, never from a stored one."""


REPORT_FILES = (
    Path(PLACES_FILE),
    Path("data") / "script" / "main.scm",
    Path("findings.json"),
    Path("signs.json"),
    Path("props.json"),
    Path("kit.json"),
    Path("modelsites.json"),
    Path("custommodels.json"),
    Path("doorfronts.json"),
    Path("modshops.json"),
)
"""Files of a built map folder that the library map keeps in its ``build/`` folder: the
world map's place and respawn layers and the findings tools read them there
(``saearth.api.markers``, ``saearth.api.findings``), in the mod folder's own layout."""


def _write_item_report(path: Path, placements: Any) -> None:
    """id, model, x, y, rule of every placed prop or kit item, in id order."""
    import json

    rows = [
        {"id": p.id, "model": p.model, "x": round(p.x, 2), "y": round(p.y, 2), "rule": p.rule}
        for p in sorted(placements, key=lambda q: q.id)
    ]
    path.write_text(json.dumps(rows, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")


def _with_built_garages(building_set: Any, built: Any) -> Any:
    """The building set the parking stage keeps clear of, with the garages the build
    adds to the footprints (safe houses' garages built onto or beside a house, service
    bays built onto a business): a parked car never stands inside one (owner's play
    test of Cork, reports 180, 181: a car half inside a Pay 'n' Spray bay)."""
    if building_set is None or not built:
        return building_set
    have = {b.id for b in building_set.buildings}
    extra = tuple(b for b in built if b.id not in have and b.type_class == "garage")
    if not extra:
        return building_set
    return dataclasses.replace(building_set, buildings=(*building_set.buildings, *extra))


def publish_reports(out: Path, entry: MapEntry | None) -> None:
    """Copy the report files of a finished build into the library map's build folder."""
    if entry is None:
        return
    for rel in REPORT_FILES:
        source = out / rel
        if not source.is_file():
            continue
        target = entry.build_dir / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(source.read_bytes())


IDS_MARGIN = 0.1
"""A finding when fewer than this share of the install's free model ids is left."""
STOCK_NODES = 70000
RAISED_NODES = 140000
"""The game's single-link pointer node pool, stock and as the runtime plugin raises it
(docs/spikes/27-performance-and-distance.md): one node per 50 m world cell a placed
building's bounds touch."""
OTHER_NODES = 20000
"""Nodes the rest of a map takes besides the tiles' models (stand-ins, props, kept stock
placements): measured 72,015 at game init on Lock Haven with 52,928 from the tiles'
models."""
IPL_LINES = 300
"""Most placement lines per terrain placement file (one file of about a thousand lines
crashed the game; docs/spikes/03-real-terrain.md). A model and its stand-in always share
a file: the model names its stand-in by its index in the file."""


def pointer_nodes(records) -> int:  # type: ignore[no-untyped-def]
    """The pointer nodes the map's models take at game init (estimate, see
    ``OTHER_NODES``)."""
    return OTHER_NODES + sum(int(r["cells"]) for r in records)


def map_requirements(records) -> dict[str, Any]:  # type: ignore[no-untyped-def]
    """What the game copy must have for this map to load, for the manifest and the
    install check (docs/spikes/28-town-draw-calls.md): the runtime plugin when the map's
    models need more pointer nodes than the stock pool holds (the plugin raises it,
    docs/spikes/27-performance-and-distance.md). Deterministic: counts only."""
    nodes = pointer_nodes(records)
    if nodes <= STOCK_NODES:
        return {}
    return {
        "runtime_plugin": {
            "reason": "pointer_node_pool",
            "pointer_nodes": nodes,
            "stock_pool": STOCK_NODES,
            "raised_pool": RAISED_NODES,
        }
    }


def definitions_twice(dat_text: str, out: Path, install: Path, maps: Path) -> list[str]:
    """Model names with two ids, or ids with two names, among the IDE files of
    ``default.dat`` and this ``gta.dat`` where one definition is the map's own
    (``ids.defined_twice``)."""
    default_ides = gids.ide_paths((install / "data" / "default.dat").read_text(encoding="latin-1"))
    own_dir = Path(maps).resolve()
    texts = []
    for rel in default_ides + gids.ide_paths(dat_text):
        found = gids.find_file(out, rel) or gids.find_file(install, rel)
        if found is not None:
            own = found.resolve().parent == own_dir
            texts.append((found.name, found.read_text(encoding="latin-1"), own))
    return gids.defined_twice(texts)


def undefined_placements(  # type: ignore[no-untyped-def]
    dat_text: str, out: Path, install: Path, maps: Path
) -> list[tuple[str, int, str]]:
    """(file, id, model) of every placement in the map's own text IPL files whose id
    none of the IDE files of ``default.dat`` and of this ``gta.dat`` defines, one per
    id, in file order."""
    from saearth.build import ids as gids

    default_ides = gids.ide_paths((install / "data" / "default.dat").read_text(encoding="latin-1"))
    defined = gids.defined_ids(default_ides + gids.ide_paths(dat_text), [out, install])
    out_rows: list[tuple[str, int, str]] = []
    seen: set[int] = set()
    for path in sorted(Path(maps).glob("*.ipl")):
        section = ""
        for raw in path.read_text(encoding="latin-1").splitlines():
            line = raw.strip()
            low = line.lower()
            if low in (
                "inst",
                "end",
                "cull",
                "pick",
                "path",
                "grge",
                "enex",
                "jump",
                "occl",
                "cars",
            ):
                section = low
                continue
            if section != "inst" or not line:
                continue
            parts = [t.strip() for t in line.split(",")]
            if len(parts) < 2 or not parts[0].lstrip("-").isdigit():
                continue
            mid = int(parts[0])
            if mid not in defined and mid not in seen:
                seen.add(mid)
                out_rows.append((path.name, mid, parts[1]))
    return out_rows


def write_tile_files(records, ide_lines, stock_lines, install: Path, out: Path, maps: Path, opts):
    """Give the tiles' models their ids and write ``terrain.ide`` and the terrain
    placement files. Returns (note, placement file names).

    The first ground model of each tile and its stand-in keep the ids the map has always
    used (``FIRST_ID`` + tile, after them the stand-ins), which the runtime plugin's
    sweep counters read. Every other model takes the next free id of the pool
    (``saearth.build.ids``): ids the dropped stock exterior defines that nothing this
    map loads defines, then the free ids above the stock ones."""
    tile_count = coords.TILE_COUNT
    fixed: dict[str, int] = {}
    seen_tiles: set[int] = set()
    for r in records:
        if r["kind"] == "ground" and r["tile"] not in seen_tiles:
            seen_tiles.add(r["tile"])
            fixed[r["name"]] = FIRST_ID + r["tile"]
            if r["lod"] is not None:
                fixed[r["lod"]] = FIRST_ID + tile_count + r["tile"]
    own_taken = set(fixed.values())
    for other in sorted(maps.glob("*.ide")):
        # The map's other IDE files written before the tiles' (copied field fence pieces).
        if other.name != "terrain.ide":
            own_taken |= gids.ide_ids(other.read_text(encoding="latin-1"))
    for line in ide_lines:
        first = line.split(",", 1)[0].strip()
        if first.isdigit():
            own_taken.add(int(first))
    default_ides = gids.ide_paths((install / "data" / "default.dat").read_text(encoding="latin-1"))
    loaded = gids.defined_ids(default_ides + gids.ide_paths("\n".join(stock_lines)), [out, install])
    dropped = gids.defined_ids(gstock.dropped_ide_paths(install), [install])
    pool = gids.free_pool(dropped, loaded, range(FIRST_ID, gids.MAX_ID + 1), own_taken)
    free_before = pool.left
    ids: dict[str, int] = dict(fixed)
    for r in records:
        for name in (r["name"], r["lod"]):
            if name is not None and name not in ids:
                ids[name] = pool.take(1)[0]
    clash = sorted(set(ids.values()) & loaded)
    if clash or len(set(ids.values())) != len(ids):
        raise ValueError(f"model ids defined twice: {clash[:10]}")
    lines = []
    for r in records:
        # Leaf cards have alpha: the forest draws after the solid models (IDE flag 4,
        # draw last, as stock tree definitions have), or the sky shows round the leaves.
        flags = 4 if r["kind"] == "forest" else 0
        lines.append(f"{ids[r['name']]}, {r['name']}, {r['txd']}, {r['distance']:g}, {flags}")
        if r["lod"] is not None:
            lines.append(f"{ids[r['lod']]}, {r['lod']}, {r['lod_txd']}, {r['lod_distance']:g}, 0")
    ide = [ide_lines[0], *lines, *ide_lines[1:]]
    (maps / "terrain.ide").write_text("\n".join(ide) + "\n", encoding="ascii", newline="\n")
    names = []
    group: list[dict[str, Any]] = []

    def flush() -> None:
        if not group:
            return
        lods = [r for r in group if r["lod"] is not None]
        insts = [
            IplInst(ids[r["lod"]], r["lod"], 0, *r["origin"], 0.0, 0.0, 0.0, 1.0) for r in lods
        ]
        k = 0
        for r in group:
            inst = IplInst(ids[r["name"]], r["name"], 0, *r["origin"], 0.0, 0.0, 0.0, 1.0)
            if r["lod"] is not None:
                if not opts.unlinked:
                    inst = dataclasses.replace(inst, lod_index=k)
                k += 1
            insts.append(inst)
        name = f"terrain{len(names):02d}.ipl"
        write_ipl(insts, maps / name)
        names.append(name)
        group.clear()

    count = 0
    for r in records:
        n = 1 + (r["lod"] is not None)
        if count + n > IPL_LINES:
            flush()
            count = 0
        group.append(r)
        count += n
    flush()
    reused = sorted(i for n, i in ids.items() if n not in fixed and i < FIRST_ID)
    top = sorted(i for n, i in ids.items() if n not in fixed and i >= FIRST_ID)
    note = (
        f"model ids: {len(ids)} for the tiles' models ({len(fixed)} at the map's fixed ids, "
        f"{len(reused)} reused from the dropped stock exterior "
        f"({reused[0] if reused else '-'}..{reused[-1] if reused else '-'}), {len(top)} above "
        f"the stock ids); {free_before} were free in this install, {pool.left} left; "
        f"{len(names)} terrain placement files of at most {IPL_LINES} lines"
    )
    findings = []
    if pool.left < IDS_MARGIN * max(free_before, 1):
        findings.append(
            f"model ids are running short: {pool.left} of {free_before} free ids left after "
            "this map; a denser map or more kinds may not fit"
        )
    nodes = pointer_nodes(records)
    note += f"; world-cell pointer nodes about {nodes} (stock pool {STOCK_NODES})"
    if nodes > STOCK_NODES:
        note += f", needs the runtime plugin's raised pool ({RAISED_NODES})"
    if nodes > RAISED_NODES * 0.9:
        findings.append(
            f"the map files its models into about {nodes} world cells, near the runtime "
            f"plugin's pointer-node pool of {RAISED_NODES}: the game may run out"
        )
    return note, names, findings


def model_note(records, largest, notes) -> str:
    """The models by kind: counts, sizes, the world cells they are filed into."""
    by: dict[str, list[dict[str, Any]]] = {}
    for r in records:
        by.setdefault(r["kind"], []).append(r)
    parts = []
    for kind, rs in sorted(by.items()):
        v = sorted(r["vertices"] for r in rs)
        lods = [r for r in rs if r["lod"] is not None]
        lv = sorted(r["lod_vertices"] for r in lods)
        parts.append(
            f"{kind}: {len(rs)} models (vertices median {v[len(v) // 2]}, max {v[-1]}), "
            f"{len(lods)} stand-ins"
            + (f" (vertices median {lv[len(lv) // 2]}, max {lv[-1]})" if lv else "")
            + f", {sum(r['cells'] for r in rs)} world cells"
        )
    splits = sorted({n.split(":", 1)[0] for n in notes})
    return (
        "models by kind: "
        + "; ".join(parts)
        + f"; {len(splits)} split to stay within {gmodels.MODEL_VERTEX_CAP} vertices"
        + (f" ({'; '.join(sorted(set(notes))[:12])})" if notes else "")
        + "; largest "
        + ", ".join(f"{k} {v}" for k, v in sorted(largest.items()) if " " in k)
    )
