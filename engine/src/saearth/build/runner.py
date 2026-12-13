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
    <map>/build/stages/           stored stage results: the world of the last build,
                                  so a change to the script alone rebuilds in seconds
                                  (``saearth.build.stages``)
"""

from __future__ import annotations

import json
import re
import shutil
import threading
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

from saearth.build import cached, mapstyle
from saearth.build import stages as gstages
from saearth.build.log import LOG_FILE, BuildLog, logging_to, read_log
from saearth.build.manifest import (
    HINTS_FILE,
    MANIFEST_FILE,
    file_digest,
    game_fingerprints,
    hashed_outputs,
    layer_digests,
    make_manifest,
    outdated,
    read_hints,
    read_manifest,
    recipe_digest,
    text_digest,
    write_hints,
    write_manifest,
)
from saearth.build.options import BuildOptions
from saearth.build.progress import Progress
from saearth.edits import EditLog
from saearth.fetch import mapdata
from saearth.fetch.overture_buildings import DEFAULT_RELEASE
from saearth.generate.locales import load_locales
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
                action=fetch | {"only": missing_blocking + missing_optional},
            )
        )
    else:
        items.append(_item("map_data", "Map data", "ok", "Downloaded."))
    if missing_optional:
        items.append(
            _item(
                "map_data_optional",
                "Optional map data",
                "warning",
                "Not downloaded: " + ", ".join(labels[s] for s in missing_optional) + ".",
                "The map can be built without it (no railway stations, fewer shop names, "
                "no country); downloading it gives a fuller map.",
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


INPUTS_FILE = "inputs.json"
"""In the library map's build folder: digests of what the last build was made from, one
per hand-edit layer, recipe setting and scan, so the next ``plan`` can say in words what
has changed (no timestamps, no paths)."""

LAYER_WORDS = {
    "buildings": "buildings",
    "roads": "roads",
    "railways": "railways",
    "banks": "river banks",
    "junctions": "road junctions",
    "props": "props",
    "kit": "street furniture",
    "name_signs": "name boards",
    "service_spots": "shop and service spots",
    "pickups": "pickups",
    "story_missions": "missions",
    "story_contacts": "mission contacts",
    "gang_zones": "gang areas",
    "pinned_places": "pinned places",
    "findings": "reviewed findings",
}
SETTING_WORDS = {
    "weather": "the weather",
    "safe_houses": "safe houses",
    "side_jobs": "side jobs",
    "pinned_places": "pinned places",
    "start_money": "start money",
    "weapon_tiers": "weapons",
    "story": "the story",
    "ring_km": "the scenic ring",
    "driving_side": "the driving side",
}
SAVE_NEUTRAL = frozenset(
    {"edits:pinned_places", "edits:findings", "setting:pinned_places", "setting:weather"}
)
"""Inputs that reach no file a saved game depends on (``houses.FINGERPRINT_SUFFIXES``):
pins go only to saearth-places.txt, the weather mix only to saearth-map.ini (whose own
text the fingerprint leaves out; the script starts the weather the same way for every
mix), reviewed findings only to findings.json."""


def input_digests(library: Library, entry: MapEntry) -> dict[str, str]:
    """``kind:name`` -> SHA-256 of each thing a build is made from that a user changes:
    every hand-edit layer (its effective edits), every recipe setting, the recipe's other
    fields, the scans, and the build options."""
    out: dict[str, str] = {}
    layers: dict[str, list[dict[str, Any]]] = {}
    for e in EditLog(entry.edits_path).effective():
        layers.setdefault(e.layer, []).append({"op": e.op, "feature": e.feature, "props": e.props})
    for layer, items in layers.items():
        out[f"edits:{layer}"] = _json_digest(items)
    recipe = entry.recipe.to_dict()
    for key, value in recipe.items():
        if key in ("generator_version", "snapshot_id", "settings"):
            continue
        out[f"recipe:{key}"] = _json_digest(value)
    for key, value in (recipe.get("settings") or {}).items():
        out[f"setting:{key}"] = _json_digest(value)
    for name, digest in layer_digests(entry.model_dir).items():
        out[f"scan:{name}"] = digest
    out["options"] = _json_digest(options_for(entry).normalised().to_json())
    return dict(sorted(out.items()))


def _json_digest(value: Any) -> str:
    return text_digest(json.dumps(value, sort_keys=True, ensure_ascii=False, default=str))


def changed_inputs(library: Library, entry: MapEntry) -> list[str] | None:
    """The ``input_digests`` keys that differ from the last build's, sorted; None when
    the last build did not record them."""
    try:
        doc = json.loads((entry.build_dir / INPUTS_FILE).read_text(encoding="utf-8"))
        before = doc["inputs"]
        if not isinstance(before, dict):
            return None
    except (OSError, ValueError, KeyError, TypeError):
        return None
    now = input_digests(library, entry)
    return sorted(k for k in set(before) | set(now) if before.get(k) != now.get(k))


def _input_words(key: str) -> str:
    kind, _, name = key.partition(":")
    if kind == "edits":
        return LAYER_WORDS.get(name, name.replace("_", " "))
    if kind in ("setting", "recipe"):
        return SETTING_WORDS.get(name, name.replace("_", " "))
    if kind == "scan":
        return "the shop and pickup scans"
    return "the build switches"


_PLAIN_WHY = {
    "nothing stored yet": "No work from an earlier build of this map is stored, so "
    "everything is built.",
    "The way stored work is kept has changed.": "This version of SAndbox Earth keeps its "
    "stored work in a new way, so everything is built once.",
    "The map builder has changed.": "SAndbox Earth's map builder has changed since the "
    "last build, so everything is built again.",
    "Build switches that shape the world have changed.": "Build switches that change the "
    "ground, roads or buildings have changed, so everything is built again.",
    "Map settings that shape the world have changed.": "Map settings that change the "
    "ground, roads or buildings have changed, so everything is built again.",
    "Hand edits of the world (buildings, roads, signs, shops) have changed.": "Hand edits "
    "of buildings, roads, signs, shops or other things on the ground have changed, so "
    "everything is built again.",
}


def plain_why(why: list[str]) -> list[str]:
    """The stored-work reasons as a user reads them."""
    out = []
    for item in why:
        text = _PLAIN_WHY.get(item)
        if text is None and item.startswith("Changed since the world was built: "):
            text = (
                "Files the ground, roads and buildings were made from have changed ("
                + item.removeprefix("Changed since the world was built: ").rstrip(".")
                + "), so everything is built again."
            )
        text = text or item
        if text not in out:
            out.append(text)
    return out


def save_outlook(
    mode: str,
    changed: list[str] | None,
    builder_changed: bool,
    installed_differs: bool = False,
) -> dict[str, Any]:
    """Whether the saved games of the installed build will load in the next build.
    ``installed_differs``: the game copy holds another build of the map than the last
    one (built again since the last install).

    The runtime plugin keeps saves per map and build (``saearth-saves/<map>/<build>/``);
    the build id is a fingerprint over the script, data, placement and zone files of the
    build (``houses.fingerprint``: .scm .dat .ipl .ide .zon .fxt, without
    saearth-map.ini). Same files, same id: the saves carry over. Models, collision and
    textures are not in it. "yes" only when the stored world is used (so the ground,
    roads, buildings and their placements come out as before) and nothing a save
    depends on has changed since the build that is installed."""
    if installed_differs:
        return {
            "carry_over": "no",
            "summary": "The game copy holds an older build of this map than the last one, "
            "so the saved games you play now are from that older build and will not load "
            "in the next one; it starts a new save folder. The older saves stay in the "
            "game copy.",
        }
    if (
        mode == "scripts"
        and changed is not None
        and not builder_changed
        and set(changed) <= SAVE_NEUTRAL
    ):
        return {
            "carry_over": "yes",
            "summary": "Your saved games carry over: "
            + (
                "nothing has changed since the last build."
                if not changed
                else "what changed ("
                + ", ".join(dict.fromkeys(_input_words(k) for k in changed))
                + ") is not part of what a saved game depends on."
            ),
        }
    if mode == "scripts" and changed and not builder_changed:
        return {
            "carry_over": "no",
            "summary": "The next build starts a new save folder: the game script or the "
            "placed shops and pickups change, and a saved game from the last build would "
            "not fit them. Saves of the last build stay in the game copy and load again "
            "if you go back to it.",
        }
    return {
        "carry_over": "maybe",
        "summary": "Your saved games carry over only if the build changes nothing but how "
        "things look (models, collision, textures). If it moves, adds or removes placed "
        "things or changes the game script, the build starts a new save folder; the build "
        "result says which (saves_carry_over). Saves of the last build stay in the game "
        "copy either way.",
    }


def plan(
    library: Library,
    entry: MapEntry,
    install: Path | None,
    installed_save_id: str | None = None,
) -> dict[str, Any]:
    """How much the next build redoes, before it starts: "scripts" (the world of the
    last build is stored and nothing it was built from has changed: only the shops,
    safe houses, pickups, script, places and findings are made again) or "full", with
    the reasons in plain words (``why``), what changed since the last build in words
    (``changed``), and whether saved games carry over (``saves``). Reads the map, the
    stored work and, to compare them, the files the stored world was built from.
    ``installed_save_id``: the save build id of the map as installed in the game copy
    (``[saves] build=``), when it is installed."""
    changed = changed_inputs(library, entry)
    last_id = _save_id(out_dir(entry))
    differs = installed_save_id is not None and installed_save_id != last_id
    words = list(dict.fromkeys(_input_words(k) for k in changed)) if changed is not None else None
    if install is None:
        return {
            "mode": "full",
            "why": ["The game folder is not chosen yet."],
            "changed": words,
            "saves": save_outlook("full", changed, True, differs),
        }
    from saearth.build.pipeline import BuildInputs

    opts = options_for(entry).normalised()
    edits = EditLog(entry.edits_path).effective()
    inputs = BuildInputs(entry.recipe, library.root, install, entry, edits)
    world_opts, world_inputs = gstages.world_view(opts, inputs)
    verdict = stage_store(library, entry, install).check(
        gstages.WORLD, gstages.world_key(world_opts, world_inputs)
    )
    builder_changed = any("map builder" in w or "stored work" in w for w in verdict.why)
    if verdict.usable:
        if changed == []:
            why = [
                "Nothing has changed since the last build: only the shops, safe houses, "
                "pickups, the game script, the teleport places and the findings are made "
                "again, from the stored ground, roads and buildings, and they come out "
                "the same."
            ]
        else:
            why = [
                "The ground, roads and buildings of the last build are stored and nothing "
                "they were made from has changed"
                + (f" (what changed: {', '.join(words)})" if words else "")
                + ": only the shops, safe houses, pickups, the game script, the teleport "
                "places and the findings are made again."
            ]
        return {
            "mode": "scripts",
            "why": why,
            "changed": words,
            "stored_bytes": verdict.stored_bytes,
            "saves": save_outlook("scripts", changed, False, differs),
        }
    why = plain_why(verdict.why)
    if words:
        why.append("Changed since the last build: " + ", ".join(words) + ".")
    return {
        "mode": "full",
        "why": why,
        "changed": words,
        "saves": save_outlook("full", changed, builder_changed, differs),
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

    The world of the build is stored (``plan``, ``saearth.build.stages``) and the next
    build takes it from there when nothing it was built from has changed; a build
    stopped after the world was stored keeps it. ``full``: build everything again.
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
    if stages is not None and full:
        stages.clear()
    opts = (opts or options_for(entry)).normalised()
    partial = partial_dir(entry)
    final = out_dir(entry)
    entry.build_dir.mkdir(parents=True, exist_ok=True)
    if partial.exists():
        shutil.rmtree(partial)
    edits = EditLog(entry.edits_path).effective()
    inputs = BuildInputs(entry.recipe, library.root, install, entry, edits)
    made_from = input_digests(library, entry)
    log = BuildLog()
    progress = Progress(report, check_stop)
    try:
        with (
            logging_to(log),
            cached.recording() as reads,
            gstages.watching_writes(partial) as written,
        ):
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
    # Hashes of the last build hold for files that are still their stored copy and were
    # that copy when the last build hashed them (its hints keep only such files).
    as_stored = _as_stored(partial, stages, written, result.resumed)
    last = read_hints(entry.build_dir / HINTS_FILE) if result.resumed else {}
    files, hints, hashed = hashed_outputs(
        partial,
        {
            rel: hint
            for rel, stat in as_stored.items()
            if (hint := last.get(rel)) is not None and (hint[0], hint[1]) == stat
        },
    )
    hints = {
        rel: hint
        for rel, hint in hints.items()
        if (stat := as_stored.get(rel)) is not None and (hint[0], hint[1]) == stat
    }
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
    saves_carry_over = _save_id(final) is not None and _save_id(final) == _save_id(partial)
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
    write_hints(entry.build_dir / HINTS_FILE, hints)
    (entry.build_dir / INPUTS_FILE).write_text(
        json.dumps({"inputs": made_from}, indent=1) + "\n",
        encoding="utf-8",
        newline="\n",
    )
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
        "rebuilt": "scripts" if result.resumed else "full",
        "hashed_files": hashed,
        "saves_carry_over": saves_carry_over,
    }


def _save_id(out: Path) -> str | None:
    """The build id a built folder's saves are kept under ([saves] build= of its
    saearth-map.ini), or None."""
    from saearth.writers.mapsettings import MapSettingsError, read_settings

    try:
        text = (out / "saearth-map.ini").read_text(encoding="ascii")
        return read_settings(text).saves.build or None
    except (OSError, ValueError, MapSettingsError):
        return None


def _as_stored(
    partial: Path,
    stages: gstages.StageStore | None,
    written: Mapping[str, int],
    resumed: bool,
) -> dict[str, tuple[int, int]]:
    """Output files that are, as far as the build can tell, byte for byte their copy in
    the stage store, with that copy's size and modification time: copied back from the
    store (a resumed build) or stored by this build (a full one), and not opened for
    writing by Python code of this build since (on any thread). A native writer that
    rewrites a file leaves a new modification time, which the caller compares."""
    if stages is None:
        return {}
    if resumed:
        base, since = stages.restored, 0
    else:
        base, since = stages.saved, stages.saved_seq
    out = {}
    for rel, stat in base.items():
        seq = written.get(gstages.write_key(partial / rel))
        if seq is None or seq <= since:
            out[rel] = stat
    return out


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
