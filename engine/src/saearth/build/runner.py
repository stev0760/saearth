"""Building a library map: the readiness check, the build itself into a ``.partial``
folder that is renamed when complete, the manifest and log, and the build status.

The engine functions in ``saearth.api.build`` call these; the spike script
``tools/spikes/realterrain.py`` calls ``saearth.build.pipeline.run`` directly.

Library map layout after a build::

    <map>/build/out/              the ModLoader folder (what ``install_map`` copies)
    <map>/build/manifest.json     inputs, options and output hashes (no timestamps)
    <map>/build/build-log.jsonl   what each stage did
    <map>/build/findings.json, saearth-places.txt, data/script/main.scm
                                  copies the findings tools and the world map read
    <map>/build/stages/           stored stage results of the last build at three cuts
                                  (the ground and roads; with the buildings and streets;
                                  the whole world), so an edit rebuilds only from the
                                  first stage that reads it (``saearth.build.stages``)
"""

from __future__ import annotations

import json
import re
import shutil
import threading
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

from saearth import GENERATOR_VERSION
from saearth.build import cached, mapstyle, rebuildplan
from saearth.build import stages as gstages
from saearth.build.log import LOG_FILE, BuildLog, logging_to, read_log
from saearth.build.manifest import (
    MANIFEST_FILE,
    file_digest,
    game_fingerprints,
    layer_digests,
    make_manifest,
    outdated,
    output_files,
    read_manifest,
    recipe_digest,
    text_digest,
    write_manifest,
)
from saearth.build.options import BuildOptions
from saearth.build.progress import Progress
from saearth.edits import EditLog
from saearth.fetch import mapdata
from saearth.fetch.overture_buildings import DEFAULT_RELEASE
from saearth.generate.locales import LocaleError, load_locales, map_setting
from saearth.library import Library, MapEntry
from saearth.model import coords
from saearth.setup.workcopy import free_bytes

OUT_DIR = "out"
PARTIAL_SUFFIX = ".partial"
BUILD_BYTES = 800 << 20
"""About what a full 6 x 6 km build writes (Lock Haven: 754 MB in 1490 files)."""
SPARE_BYTES = 256 << 20
_RUNNING: set[str] = set()
_RUNNING_LOCK = threading.Lock()
"""Maps being built in this engine process (one build per map at a time)."""
SOURCE = "saearth build {map_id}"
"""Recorded in findings.json as the build's source."""

GAME_FILES_NEEDED = (
    ("models/gta3.img", "the game's model archive (textures and models are taken from it)"),
    ("data/gta.dat", "the list of the game's map files"),
    ("data/default.dat", "the list of the game's generic model files"),
    ("data/object.dat", "the game's object settings"),
    ("data/timecyc.dat", "the game's weather and draw-distance table"),
    ("data/script/main.scm", "the game's main script (shops and interiors are taken from it)"),
)


def out_dir(entry: MapEntry) -> Path:
    return entry.build_dir / OUT_DIR


def partial_dir(entry: MapEntry) -> Path:
    return entry.build_dir / (OUT_DIR + PARTIAL_SUFFIX)


def options_for(entry: MapEntry) -> BuildOptions:
    return BuildOptions.from_recipe(entry.recipe.ring_km, entry.recipe.settings)


def needed_sources(opts: BuildOptions) -> list[tuple[str, bool]]:
    """(data source id, blocking): the sources a build with these options reads. A
    missing non-blocking source has a fallback the build notes (no stations, no
    Overture places)."""
    need: list[tuple[str, bool]] = [("elevation", True), ("country", False)]
    if opts.ring_km > 0:
        need.append(("ring_elevation", True))
        if opts.far_land and opts.far_forest and opts.tree_lods:
            need.append(("ring_land_cover", False))
    if opts.roads:
        need += [("roads", True), ("railways", False)]
    if opts.water or opts.roads:
        need.append(("water", True))
    if opts.roads and not opts.no_banks:
        need.append(("banks", True))
    if opts.buildings:
        need += [("buildings", True), ("building_tags", True)]
        if opts.facades and not opts.no_signs:
            need += [("pois", True), ("places", False)]
    if opts.props or opts.zones or opts.parked or opts.facades:
        need.append(("land_use", True))
    if opts.airfield or opts.parked:
        need.append(("airfields", True))
    if opts.zones:
        need.append(("districts", True))
    if opts.kit and opts.props:
        need.append(("kit", False))
    if opts.land_cover and ((opts.stands and opts.props) or opts.farmland):
        need.append(("land_cover", False))
    return need


COUNTRY = "country"
"""The data source of the map's country and region (Overture division areas)."""


def country_needed(settings: Mapping[str, Any] | None) -> bool:
    """Whether a build of a map with these recipe settings reads its country and region:
    for the automatic locale (building style, road markings, street furniture) and for
    the check of the driving side against the country. Not when the map's own settings
    fix both by hand: a locale named and a driving side set (the setting present, as
    the build's log says it, ``pipeline``)."""
    settings = settings or {}
    try:
        locale = map_setting(settings)
    except LocaleError:  # not usable: the build check stops it with its own words
        return True
    return not (locale and "driving_side" in settings)


def country_missing(library: Library, entry: MapEntry) -> bool:
    """The build needs the map's country and region (``country_needed``) and they are not
    downloaded. The build check and ``build_map`` both go by this, so they agree; the
    build itself never downloads (``build_map`` fetches it before the build starts)."""
    return country_needed(entry.recipe.settings) and not _country_cached(library, entry)


COUNTRY_CAME_LATER = (
    "The map's country and region were downloaded after the stored work was made, so "
    "everything is built again."
)


def _country_cached(library: Library, entry: MapEntry) -> bool:
    lat, lon = entry.recipe.center
    return mapdata.is_cached(
        COUNTRY,
        library.cache_dir,
        coords.LocalFrame(lat, lon),
        (-coords.CORE_HALF_M, coords.CORE_HALF_M),
        DEFAULT_RELEASE,
    )


def _made_without_country(store: gstages.StageStore, cut: str) -> bool:
    """The stored work at ``cut`` was made by a build that did not read the country (the
    data it read, kept with the work, names none; carried over from the cuts it resumed
    from). Its file rows cannot tell: with no country downloaded anywhere in the
    library, no file of it was there to be opened."""
    try:
        side = json.loads((store.path(cut) / "side.json").read_text(encoding="utf-8"))
        return COUNTRY not in (side.get("reads") or {})
    except (OSError, ValueError, AttributeError):
        return True


def stale_without_country(
    library: Library, entry: MapEntry, store: gstages.StageStore
) -> list[str]:
    """The stored cuts that must not be used: made without the country, which is
    downloaded now (by any way: build_map, the check's button, fetch_map_data). A build
    reading the country would not have made them (the locale picks the road markings
    before the first cut)."""
    stored = [c for c in gstages.CUTS if (store.path(c) / "side.json").is_file()]
    if not stored or not _country_cached(library, entry):
        return []
    return [c for c in stored if _made_without_country(store, c)]


def _item(
    item_id: str,
    title: str,
    state: str,
    summary: str,
    explanation: str = "",
    *,
    action: dict[str, Any] | None = None,
    required: bool = True,
    detail: str = "",
) -> dict[str, Any]:
    out: dict[str, Any] = {
        "id": item_id,
        "title": title,
        "state": state,
        "summary": summary,
        "explanation": explanation,
        "required": required,
    }
    if action is not None:
        out["action"] = action
    if detail:
        out["detail"] = detail
    return out


def check(library: Library, entry: MapEntry, install: Path | None) -> dict[str, Any]:
    """Whether the map can be built now, as setup-style items with plain reasons. Reads
    only: the cache, the map's folder and the game folder."""
    opts = options_for(entry)
    recipe = entry.recipe
    items: list[dict[str, Any]] = []
    # The game folder: textures, the stock map lists and the script come from it.
    if install is None or not (install / "gta_sa.exe").is_file():
        items.append(
            _item(
                "game_folder",
                "Your San Andreas folder",
                "todo",
                "Not chosen yet." if install is None else f"No gta_sa.exe in {install}.",
                "The map is built from your own copy of the game: its textures, its list "
                "of map files and its script.",
                action={"function": "set_game_folder", "label": "Choose game folder"},
            )
        )
    else:
        missing = [(rel, what) for rel, what in GAME_FILES_NEEDED if not (install / rel).is_file()]
        items.append(
            _item(
                "game_files",
                "Game files the build reads",
                "problem" if missing else "ok",
                "Missing: " + ", ".join(rel for rel, _ in missing)
                if missing
                else "All there (they are only read).",
                "The build reads " + "; ".join(what for _, what in missing) + "."
                if missing
                else "",
            )
        )
    # The box size the builder makes.
    if abs(recipe.core_km - 2 * coords.CORE_HALF_M / 1000.0) > 1e-6:
        items.append(
            _item(
                "map_size",
                "Map size",
                "problem",
                f"This map is {recipe.core_km:g} x {recipe.core_km:g} km; the builder makes "
                f"{2 * coords.CORE_HALF_M / 1000:g} x {2 * coords.CORE_HALF_M / 1000:g} km maps "
                "for now.",
                "Make a new map with the largest box size.",
            )
        )
    # Map data, from the cache.
    lat, lon = recipe.center
    labels = {s.id: s.label for s in mapdata.SOURCES}
    missing_blocking: list[str] = []
    missing_optional: list[str] = []
    for source, blocking in needed_sources(opts):
        if not mapdata.is_cached(
            source,
            library.cache_dir,
            coords.LocalFrame(lat, lon),
            (-coords.CORE_HALF_M, coords.CORE_HALF_M),
            DEFAULT_RELEASE,
            ring_km=opts.ring_km,
        ):
            (missing_blocking if blocking else missing_optional).append(source)
    # The country and region, when the build needs them, are downloaded by build_map
    # before the build starts (the owner's decision: never the default look silently).
    fetch_first = COUNTRY in missing_optional and country_needed(recipe.settings)
    if fetch_first:
        missing_optional.remove(COUNTRY)
    fetch = {"function": "fetch_map_data", "label": "Download map data", "map_id": entry.map_id}
    if missing_blocking:
        items.append(
            _item(
                "map_data",
                "Map data",
                "todo",
                "Not downloaded yet: " + ", ".join(labels[s] for s in missing_blocking) + ".",
                "A build reads map data only from what was downloaded for the map, so the "
                "same data always gives the same map.",
                action=fetch
                | {"only": missing_blocking + missing_optional + [COUNTRY] * fetch_first},
            )
        )
    else:
        items.append(_item("map_data", "Map data", "ok", "Downloaded."))
    if fetch_first:
        items.append(
            _item(
                "map_data_country",
                labels[COUNTRY],
                # "warning", not "info": the app lists it, so the user sees that the
                # build goes online first.
                "warning",
                "Not downloaded yet: the build downloads them first.",
                "The country and region choose the building style, road markings and "
                "street furniture, and say whether traffic there drives on the left. The "
                "build downloads them before it starts, so it needs a connection then; "
                "without one it stops and says so. To build without them, choose the "
                'locale and the side traffic drives on by hand under "Settings for the '
                'next build".',
                action=fetch | {"only": [COUNTRY], "label": "Download now"},
                required=False,
            )
        )
    if missing_optional:
        items.append(
            _item(
                "map_data_optional",
                "Optional map data",
                "warning",
                "Not downloaded: " + ", ".join(labels[s] for s in missing_optional) + ".",
                "The map can be built without it (no railway stations, fewer shop names"
                + (", no country" if COUNTRY in missing_optional else "")
                + "); downloading it gives a fuller map.",
                action=fetch | {"only": missing_optional},
                required=False,
            )
        )
    # The side traffic drives on, against the country's (tasks BL-1, BL-4).
    place = cached.known_country(
        library.cache_dir,
        coords.LocalFrame(lat, lon),
        (-coords.CORE_HALF_M, coords.CORE_HALF_M),
        lat,
        lon,
    )
    if place is not None and opts.right_hand and load_locales().drives_left(place.country):
        items.append(
            _item(
                "driving_side",
                "Driving side",
                "warning",
                f"Traffic in this country ({place.country}) drives on the left; this map's "
                "traffic will drive on the right.",
                'To drive on the left, set "Traffic drives on the" to Left under "Settings '
                'for the next build". Traffic on the left needs about twice the traffic '
                "path points, so a dense town may not fit; the build then stops near its end "
                "and says so.",
                required=False,
            )
        )
    # The map's own biome and locale (task BL-3): a name the tables do not have stops the
    # build here, in plain words, not at its first stage.
    style_problems = mapstyle.setting_problems(recipe.settings)
    if style_problems:
        items.append(
            _item(
                "biome_locale",
                "Biome and locale",
                "problem",
                " ".join(style_problems.values()),
                'Choose another under "Settings for the next build", or Automatic.',
            )
        )
    # The scans of the map's shops, services and pickups.
    scans = []
    if opts.shop_services() or opts.garages or opts.service_restarts or not opts.no_business:
        scans.append(("service_candidates.json", "scan_service_spots", "shops and services"))
    if opts.pickups.strip() not in ("", "none"):
        scans.append(("pickup_candidates.json", "scan_pickup_spots", "pickups"))
    for name, function, what in scans:
        done = (entry.model_dir / name).is_file()
        items.append(
            _item(
                function,
                f"Scan for {what}",
                "ok" if done else "todo",
                "Done." if done else "Not done yet.",
                "" if done else f"The build places the {what} the scan found.",
                action=None
                if done
                else {"function": function, "label": "Scan now", "map_id": entry.map_id},
            )
        )
    # Mod garages beyond what the stock mod-shop script serves (3 TransFender, 1 Loco
    # Low Co, 1 Wheel Arch Angels): named here, never dropped without a word.
    if opts.garages:
        from saearth.build.glue.services import garage_kind_problems

        left_out = garage_kind_problems(entry)
        if left_out:
            items.append(
                _item(
                    "mod_garages",
                    "Mod garages",
                    "warning",
                    f"{len(left_out)} mod garage pick(s) will be left out.",
                    " ".join(left_out)
                    + " A map can have at most 3 TransFender, 1 Loco Low Co and 1 Wheel "
                    "Arch Angels: choose another kind for the pick (choose_service_spot "
                    "with variant transfender, loco_low or wheel_arch) or reject it.",
                    required=False,
                )
            )
    progress = _progress_item(entry)
    if progress is not None:
        items.append(progress)
    # Space for the built folder.
    free = free_bytes(entry.build_dir)
    need = BUILD_BYTES + SPARE_BYTES
    if free is not None and free < need:
        items.append(
            _item(
                "space",
                "Free space",
                "problem",
                f"About {_gb(BUILD_BYTES)} is needed for the built map; {_gb(free)} is free.",
                "Free some space on the drive that holds the library.",
            )
        )
    ready = all(i["state"] in ("ok", "warning", "info") or not i["required"] for i in items)
    return {
        "map_id": entry.map_id,
        "ready": ready,
        "items": items,
        "space_needed_bytes": BUILD_BYTES,
        "switches": switches(entry),
    }


def _progress_item(entry: MapEntry) -> dict[str, Any] | None:
    """Starting progress (a transfer snapshot) is matched against one build's missions,
    houses and territory; a build with another layout stops at its script step. Said
    here first: a problem when the last build is not the one it was matched against, a
    warning when something changed since that build."""
    from saearth.build import continuity

    path = entry.model_dir / continuity.SEED
    if not path.is_file():
        return None
    clear = (
        'Clear the starting progress under "Transfer progress from another build", '
        "build the map, then preview the transfer again and use it."
    )
    try:
        target = str(json.loads(path.read_text(encoding="utf-8")).get("target", ""))
    except (OSError, ValueError, AttributeError):
        target = ""
    build = rebuildplan.save_id(out_dir(entry))
    index = entry.path / "save-index" / f"{build}.json" if build else None
    try:
        last = json.loads(index.read_text(encoding="utf-8")) if index else None
        matched = isinstance(last, dict) and continuity.layout_signature(last) == target
    except (OSError, ValueError, TypeError):
        matched = False
    if not matched:
        return _item(
            "starting_progress",
            "Starting progress",
            "problem",
            "The starting progress was matched against another build of this map than the "
            "last one, so this build would stop at the game script step.",
            clear,
        )
    changed = [k for k in rebuildplan.changed_inputs(entry) or [] if k != "scan:" + continuity.SEED]
    builder = (status(entry).get("generator_version") or GENERATOR_VERSION) != GENERATOR_VERSION
    if not changed and not builder:
        return _item("starting_progress", "Starting progress", "ok", "Set for the next build.")
    what = rebuildplan.changed_words(changed) or []
    if builder:
        what.insert(0, "the map builder")
    return _item(
        "starting_progress",
        "Starting progress",
        "warning",
        "Set for the last build's missions, houses and territory, and since that build "
        + ", ".join(what)
        + " changed. If that changes the missions, houses or territory, the build stops "
        "at the game script step.",
        clear,
        required=False,
    )


def switches(entry: MapEntry) -> dict[str, Any]:
    """The build switches a user sees, with their current values (recipe settings)."""
    s = entry.recipe.settings or {}
    return {
        "forest": s.get("forest", "normal"),
        "shops": s.get("shops", True),
        "pickups": s.get("pickups", True),
        "parked_vehicles": s.get("parked_vehicles", True),
        "trains": s.get("trains", True),
        "name_signs": s.get("name_signs", True),
        "driving_side": s.get("driving_side", "right"),
        # The map's biome and locale by name; "" is automatic (``mapstyle``, BL-3).
        "biome": mapstyle.biome_setting(s),
        "locale": str(s.get(mapstyle.LOCALE_SETTING) or "").strip(),
        "ring_km": entry.recipe.ring_km,
    }


def _gb(n: int) -> str:
    return f"{n / 1e9:.1f} GB"


def edits_digest(entry: MapEntry) -> str:
    path = entry.edits_path
    return file_digest(path) if path.is_file() else text_digest("")


_TIMING = re.compile(r"\b\d+(\.\d+)? s\b")


def _without_durations(message: str) -> str:
    return _TIMING.sub("- s", message)


def stage_store(library: Library, entry: MapEntry, install: Path) -> gstages.StageStore:
    """The map's stored stage results. Inputs are the files of the library and of the
    game folder; the map's recipe and hand edits are in the key as the world sees them."""
    return gstages.StageStore(
        entry.build_dir,
        {
            # The cache and catalogue first: either may be a link to another folder.
            "cache": library.cache_dir,
            "catalog": library.catalog_dir,
            "library": library.root,
            "install": install,
        },
        keyed=(entry.recipe_path, entry.edits_path),
    )


def plan(
    library: Library,
    entry: MapEntry,
    install: Path | None,
    installed_save_id: str | None = None,
) -> dict[str, Any]:
    """How much the next build redoes, before it starts, with the reasons in plain
    words (``why``), what changed since the last build in words (``changed``) and
    whether saved games carry over (``saves``). ``mode``: "scripts" (the world of the
    last build is stored and nothing it was built from has changed: only the shops,
    safe houses, pickups, script, places and findings are made again), "placements"
    (the ground, roads, buildings and streets are kept: the props and everything after
    are made again), "buildings" (the ground and roads are kept: the buildings and
    everything after are made again) or "full"; ``redo_from``: the first stage made
    again (a ``progress.STAGES`` id). Reads the map, the stored work and, to compare
    them, the files the stored work was built from. ``installed_save_id``: the save
    build id of the map as installed in the game copy (``[saves] build=``), when it is
    installed."""
    changed = rebuildplan.changed_inputs(entry)
    last_id = rebuildplan.save_id(out_dir(entry))
    differs = installed_save_id is not None and installed_save_id != last_id
    words = rebuildplan.changed_words(changed)
    if install is None:
        return {
            "mode": "full",
            "why": ["The game folder is not chosen yet."],
            "changed": words,
            "redo_from": "elevation",
            "saves": rebuildplan.save_outlook("full", changed, True, differs),
        }
    from saearth.build.pipeline import BuildInputs

    opts = options_for(entry).normalised()
    edits = EditLog(entry.edits_path).effective()
    inputs = BuildInputs(entry.recipe, library.root, install, entry, edits)
    world_opts, world_inputs = gstages.world_view(opts, inputs)
    keys = gstages.cut_keys(gstages.cut_views(world_opts, world_inputs))
    store = stage_store(library, entry, install)
    stale = stale_without_country(library, entry, store)
    verdicts = {}
    usable = None
    for cut in reversed(gstages.CUTS):
        verdicts[cut] = store.check(cut, keys[cut])
        if verdicts[cut].usable and cut in stale:
            verdicts[cut] = gstages.Verdict(False, [COUNTRY_CAME_LATER])
        if verdicts[cut].usable:
            usable = cut
            break
    if usable is not None:
        mode = rebuildplan.CUT_MODE[usable]
        builder_changed = False
        return {
            "mode": mode,
            "why": [rebuildplan.resume_words(mode, words)],
            "changed": words,
            "redo_from": gstages.CUT_STAGE[usable],
            "stored_bytes": verdicts[usable].stored_bytes,
            "saves": rebuildplan.save_outlook(mode, changed, builder_changed, differs),
        }
    # Why not even the ground and roads can be kept: the earliest cut's reasons, unless
    # it was never stored and a later one says more.
    first = verdicts[gstages.CUTS[0]].why
    if first == ["nothing stored yet"]:
        first = next((v.why for v in verdicts.values() if v.why != ["nothing stored yet"]), first)
    builder_changed = any("map builder" in w or "stored work" in w for w in first)
    why = rebuildplan.plain_why(first)
    if words:
        why.append("Changed since the last build: " + ", ".join(words) + ".")
    return {
        "mode": "full",
        "why": why,
        "changed": words,
        "redo_from": "elevation",
        "saves": rebuildplan.save_outlook("full", changed, builder_changed, differs),
    }


def build(
    library: Library,
    entry: MapEntry,
    install: Path,
    *,
    report: Callable[[float, str], None] | None = None,
    check_stop: Callable[[], None] | None = None,
    opts: BuildOptions | None = None,
    full: bool = False,
) -> dict[str, Any]:
    """Build the map into ``<map>/build/out``. Writes into ``out.partial`` first and
    renames it at the end, so a stopped or failed build never leaves a folder that
    looks finished; the previous build stays until the new one is complete.

    The work of the build is stored at three cuts (``plan``, ``saearth.build.stages``)
    and the next build carries on after the latest one whose inputs have not changed; a
    build stopped after a cut was stored keeps it. ``full``: build everything again.
    ``opts`` given (a spike's own options): nothing is stored or taken from the store."""
    key = str(entry.path.resolve())
    with _RUNNING_LOCK:
        if key in _RUNNING:
            raise BuildBusy(f"{entry.recipe.name} is being built already")
        _RUNNING.add(key)
    try:
        return _build(library, entry, install, report, check_stop, opts, full)
    finally:
        with _RUNNING_LOCK:
            _RUNNING.discard(key)


class BuildFailed(RuntimeError):
    """A stage of the build failed; ``stage`` is where (a ``progress.STAGES`` id)."""

    def __init__(self, stage: str, error: Exception) -> None:
        super().__init__(f"{type(error).__name__}: {error}")
        self.stage = stage
        self.error = error


class BuildBusy(RuntimeError):
    """A build of the same map is running in this engine."""


def _build(
    library: Library,
    entry: MapEntry,
    install: Path,
    report: Callable[[float, str], None] | None,
    check_stop: Callable[[], None] | None,
    opts: BuildOptions | None,
    full: bool = False,
) -> dict[str, Any]:
    from saearth.build.pipeline import BuildInputs, publish_reports, run

    stages = None if opts is not None else stage_store(library, entry, install)
    if stages is not None and (full or stale_without_country(library, entry, stages)):
        stages.clear()
    opts = (opts or options_for(entry)).normalised()
    partial = partial_dir(entry)
    final = out_dir(entry)
    entry.build_dir.mkdir(parents=True, exist_ok=True)
    if partial.exists():
        shutil.rmtree(partial)
    edits = EditLog(entry.edits_path).effective()
    inputs = BuildInputs(entry.recipe, library.root, install, entry, edits)
    made_from = rebuildplan.input_digests(entry)
    log = BuildLog()
    progress = Progress(report, check_stop)
    try:
        with logging_to(log), cached.recording() as reads:
            result = run(
                opts,
                inputs,
                partial,
                log=log,
                progress=progress,
                source=SOURCE.format(map_id=entry.map_id),
                stages=stages,
                reads=reads,
            )
    except (cached.MissingInput, KeyboardInterrupt, SystemExit):
        shutil.rmtree(partial, ignore_errors=True)
        raise
    except Exception as exc:
        shutil.rmtree(partial, ignore_errors=True)
        if type(exc).__name__ == "Cancelled":
            raise
        raise BuildFailed(progress.current, exc) from exc
    files = output_files(partial)
    manifest = make_manifest(
        map_id=entry.map_id,
        recipe_sha256=recipe_digest(entry.recipe.to_dict()),
        edits_sha256=edits_digest(entry),
        layers=layer_digests(entry.model_dir),
        options=opts.to_json(),
        data=reads,
        game=game_fingerprints(install),
        files=files,
        requires=result.requires,
        building_preset=result.building_preset,
        country=result.country,
    )
    resumed_from = getattr(result, "resumed_from", None)
    rebuilt = (
        rebuildplan.CUT_MODE.get(resumed_from, "full")
        if resumed_from
        else "scripts"
        if result.resumed
        else "full"
    )
    before = rebuildplan.save_id(final)
    saves_carry_over = before is not None and before == rebuildplan.save_id(partial)
    # Swap in the new folder: the old one is moved aside first and removed last.
    old = entry.build_dir / (OUT_DIR + ".old")
    if old.exists():
        shutil.rmtree(old)
    if final.exists():
        final.rename(old)
    partial.rename(final)
    shutil.rmtree(old, ignore_errors=True)
    publish_reports(final, entry)
    write_manifest(entry.build_dir / MANIFEST_FILE, manifest)
    rebuildplan.write_inputs(entry.build_dir, made_from)
    for item in log.entries:
        item["message"] = _without_durations(item["message"])
    log.write(entry.build_dir / LOG_FILE)
    return {
        "map_id": entry.map_id,
        "out": str(final),
        "files": len(files),
        "bytes": manifest["output_bytes"],
        "output_sha256": manifest["output_sha256"],
        "places": len([p for p in result.places if p and not p.startswith("#")]),
        "timings": {k: round(v, 1) for k, v in progress.timings.items()},
        "rebuilt": rebuilt,
        "rebuilt_note": rebuildplan.rebuilt_words(rebuilt),
        "gameplay_notes": [
            item["message"]
            for item in log.entries
            if item["message"].startswith(("economy:", "missions:", "side jobs:"))
            and any(
                word in item["message"]
                for word in (
                    "no playable finale",
                    "left out",
                    "no work variant",
                    "no betting-shop door",
                    "no work variants",
                    "job board at",
                    " compiled (",
                )
            )
        ],
        "previous_build": before is not None,
        "saves_carry_over": saves_carry_over,
    }


def status(entry: MapEntry) -> dict[str, Any]:
    """The last build of the map: its manifest summary, whether it is out of date and
    why, and its log."""
    manifest = read_manifest(entry.build_dir / MANIFEST_FILE)
    built = manifest is not None and out_dir(entry).is_dir()
    out: dict[str, Any] = {"map_id": entry.map_id, "built": built}
    if partial_dir(entry).exists():
        out["unfinished"] = True
    if not built or manifest is None:
        return out
    opts = options_for(entry)
    why = outdated(
        manifest,
        recipe_sha256=recipe_digest(entry.recipe.to_dict()),
        edits_sha256=edits_digest(entry),
        layers=layer_digests(entry.model_dir),
        options=opts.to_json(),
    )
    out.update(
        {
            "output_sha256": manifest.get("output_sha256"),
            "bytes": manifest.get("output_bytes"),
            "files": len(manifest.get("files", {})),
            "generator_version": manifest.get("generator_version"),
            "current": not why,
            "outdated_because": why,
            "requires": manifest.get("requires") or {},
            "log": read_log(entry.build_dir / LOG_FILE),
        }
    )
    return out
