"""Build and play: check that a map can be built, build it, install it into the game
copy, switch between installed maps, start the game and read what happened.

A build reads only the library (the map, its hand edits and scans, the download
cache) and the game folder, which it never writes; it writes only into the library
map's ``build/`` folder. It downloads nothing, except that ``build_map`` first
downloads the country and region of a map that lacks them and needs them (they choose
its look; the build never falls back to the default look silently). Installing and
switching write only into the work copy (a folder with the work-copy marker).
Launching the game is the user's act: it is not an MCP tool (decision of 2026-11-26:
assistants may install mods into the copy, the user starts the game).
"""

from __future__ import annotations

import json
import logging
import traceback
from pathlib import Path
from typing import Any

from saearth._platform import FileLock
from saearth.api import buildtrack
from saearth.api.registry import (
    INVALID_INPUT,
    NOT_FOUND,
    Cancelled,
    EngineContext,
    EngineError,
    engine_function,
)
from saearth.api.setup import get_setup_status
from saearth.build import mapstyle, rebuildplan, runner
from saearth.build.cached import MissingInput
from saearth.build.manifest import MANIFEST_FILE, read_manifest
from saearth.build.options import APP_SWITCHES, DRIVING_SIDES, FOREST_CHOICES
from saearth.build.progress import STAGE_IDS
from saearth.catalog.build import hash_once
from saearth.generate.biome import BiomeError
from saearth.generate.locales import LocaleError
from saearth.library import MapEntry, Recipe
from saearth.library.recipe import MAX_RING_KM
from saearth.settings import resolve
from saearth.setup import profiles
from saearth.setup.workcopy import WorkCopyError, is_work_copy
from saearth.writers.mapsettings import MapSettingsError, read_settings

LOCK_FILE = "build.lock"
"""In the map's folder: held while a build of the map runs in any engine process (an
OS file lock, released when the build ends or its process dies)."""

log = logging.getLogger(__name__)

TRACE_LINES = 30
"""How many closing lines of a failed build's traceback go into the error's details."""

INSTALL_ITEMS = ("work_copy", "asi_loader", "modloader", "base_archive", "plugin")
"""Setup items an install needs (``get_setup_status``)."""


def _game(ctx: EngineContext) -> Any:
    return resolve(ctx.config).game_folder


def _copy(ctx: EngineContext) -> Any:
    copy = resolve(ctx.config).work_copy
    if copy is None or not is_work_copy(copy):
        raise EngineError(
            INVALID_INPUT,
            "There is no game copy yet",
            why="Maps are installed into a separate copy of the game, never into your game folder.",
            fix="Create the game copy in Setup first.",
        )
    return copy


def _wc_error(exc: WorkCopyError) -> EngineError:
    return EngineError(INVALID_INPUT, str(exc), why=exc.why, fix=exc.fix)


def _install_blockers(
    ctx: EngineContext, requires: dict[str, Any] | None = None
) -> list[dict[str, Any]]:
    """Setup items that stop an install. ``requires``: the built map's needs (its
    manifest): a map whose models need the runtime plugin's raised pools also needs the
    plugin up to date, since an older plugin does not raise them (docs/spikes/27,
    docs/spikes/28-town-draw-calls.md)."""
    status = get_setup_status(ctx)
    needs_plugin = bool((requires or {}).get("runtime_plugin"))
    out = []
    for item in status["items"]:
        if item["id"] not in INSTALL_ITEMS or not item.get("required", True):
            continue
        state = item["state"]
        if item["id"] == "plugin" and needs_plugin and state != "ok":
            out.append(item | {"summary": item["summary"] + " " + _plugin_need(requires)})
        elif state not in ("ok", "info", "warning"):
            out.append(item)
    return out


def _plugin_need(requires: dict[str, Any] | None) -> str:
    """Why the map needs the runtime plugin, in plain words: one clause per game pool
    the map outgrows (pointer nodes for the map's objects, the Dummys pool for its small
    movable things such as sign posts and bins). The plugin raises each of them."""
    need = (requires or {}).get("runtime_plugin") or {}
    nodes, stock = need.get("pointer_nodes"), need.get("stock_pool")
    dummies = need.get("dummies")
    dummy_stock, dummy_raised = need.get("dummy_stock_pool"), need.get("dummy_raised_pool")
    reasons = []
    if isinstance(nodes, int) and isinstance(stock, int):
        reasons.append(
            f"it has more objects than the game's stock pool holds (about {nodes} "
            f"pointer nodes, stock {stock})"
        )
    if isinstance(dummies, int) and isinstance(dummy_stock, int):
        raised = f", raised to {dummy_raised}" if isinstance(dummy_raised, int) else ""
        reasons.append(
            f"it has more small movable things (sign posts, bins, barriers) than the "
            f"game's stock pool for them holds (about {dummies}, stock {dummy_stock}"
            f"{raised})"
        )
    why = " and ".join(reasons) if reasons else "the map outgrows one of the game's pools"
    return (
        f"This map needs the runtime plugin as it comes with this app: {why}, and the "
        "plugin raises the limit. Without it the game would crash while loading the map."
    )


def _findings(entry: MapEntry) -> dict[str, Any]:
    """Open findings of the last build: how many, by severity, and grouped by kind
    with a plain title. ``on_map`` counts those with a place, as the world map's
    "Needs a look" layer shows them; ``notes`` the rest (notes from the build)."""
    from saearth.api.findings import (
        SEVERITY_ORDER,
        _load,
        _reviews,
        has_position,
        kind_explain,
        kind_title,
    )

    try:
        doc = _load(entry)
    except EngineError:
        return {"total": 0, "by_severity": {}, "on_map": 0, "notes": 0, "groups": []}
    reviews = _reviews(entry)
    by: dict[str, int] = {}
    groups: dict[str, dict[str, Any]] = {}
    total = on_map = 0
    rank = {s: k for k, s in enumerate(SEVERITY_ORDER)}
    for f in doc.get("findings", []):
        if not isinstance(f, dict) or f.get("id") in reviews:
            continue
        sev = str(f.get("severity"))
        kind = str(f.get("kind"))
        by[sev] = by.get(sev, 0) + 1
        total += 1
        placed = has_position(f)
        on_map += placed
        g = groups.setdefault(
            kind,
            {
                "kind": kind,
                "title": kind_title(kind),
                "explain": kind_explain(kind),
                "count": 0,
                "on_map": 0,
                "severity": sev,
            },
        )
        g["count"] += 1
        g["on_map"] += placed
        if rank.get(sev, 9) < rank.get(g["severity"], 9):
            g["severity"] = sev
    ordered = sorted(
        groups.values(), key=lambda g: (rank.get(g["severity"], 9), -g["count"], g["kind"])
    )
    return {
        "total": total,
        "by_severity": dict(sorted(by.items())),
        "on_map": on_map,
        "notes": total - on_map,
        "groups": ordered,
    }


def _plain_size(check: dict[str, Any]) -> dict[str, Any]:
    """The builder refuses a box other than 6 x 6 km (new maps are always that size);
    say so plainly for a map made before."""
    for item in check.get("items", []):
        if item.get("id") == "map_size" and item.get("state") not in ("ok", "info"):
            item["summary"] = (
                "This map's playable box is smaller than 6 x 6 km. Maps are built at "
                "6 x 6 km only for now."
            )
            item["explanation"] = (
                "Make a new map of the same place: new maps are always 6 x 6 km. Your hand "
                "edits stay with this map."
            )
    return check


@engine_function(read_only=True)
def check_build(ctx: EngineContext, map_id: str) -> dict[str, Any]:
    """Whether a map can be built now and installed, as a checklist in plain words:
    the game folder and the game files the build reads, the map's downloaded data (a
    missing country and region that the build needs is listed as downloaded by
    build_map first; the check itself downloads nothing), the shop and pickup scans,
    free space; and for installing, the game copy with its
    add-ons. Each open item names the function that does it. Also the build switches
    the user can set (set_build_switches), the space a build and an install need, and
    what the last build needs in the game copy (requires, requires_note: the runtime
    plugin, up to date, when the map has more objects than the game's stock pools hold;
    install refuses without it). rebuild: how much the next build redoes, "scripts" (the
    stored world of the last build is used: seconds), "placements" (the ground, roads,
    buildings and streets are kept), "buildings" (the ground and roads are kept) or
    "full", redo_from (the first stage made again), why (plain sentences), changed (what
    changed since the last build, in words; null when the last build did not record it),
    the seconds to expect, and saves: whether the saved games of the last build will
    load in the next one (carry_over "yes", "no" or "maybe", with a summary
    sentence)."""
    entry = ctx.library.open_map(map_id)
    out = _plain_size(runner.check(ctx.library, entry, _game(ctx)))
    requires = runner.status(entry).get("requires") or {}
    blockers = _install_blockers(ctx, requires)
    out["install_ready"] = not blockers
    out["install_items"] = blockers
    out["requires"] = requires
    out["requires_note"] = _plugin_need(requires) if requires.get("runtime_plugin") else ""
    out["install_space_needed_bytes"] = runner.BUILD_BYTES
    out["switches"] = _switches(entry)
    out["rebuild"] = _rebuild_plan(ctx, entry)
    return out


@engine_function(read_only=True)
def get_map_biome_and_locale(ctx: EngineContext, map_id: str) -> dict[str, Any]:
    """A map's biome (the ground, plants and farmland) and locale (the building style and
    road markings), each with: the names to choose from (choices, read from the data
    files), the automatic value and why (the biome from the climate class at the map's
    center; the locale from the map's downloaded country and region, or a note that the
    country is not downloaded; build_downloads: the next build downloads it first), the
    map's own setting ("" when automatic), what the next build uses, and a problem
    sentence when the setting names something this version does not have. Also the
    building preset the next build takes from them and why. Change them with
    set_build_switches (biome, locale). Reads only the map and the cache."""
    entry = ctx.library.open_map(map_id)
    try:
        return mapstyle.describe(ctx.library, entry)
    except (LocaleError, BiomeError, OSError) as exc:
        raise EngineError(
            INVALID_INPUT,
            "The biome or locale table cannot be read",
            why="The data folder of SAndbox Earth is missing or damaged.",
            fix="Reinstall SAndbox Earth.",
            detail=str(exc),
        ) from exc


def _rebuild_plan(ctx: EngineContext, entry: MapEntry) -> dict[str, Any]:
    """How much the next build redoes (``runner.plan``), with the time to expect."""
    try:
        plan = runner.plan(ctx.library, entry, _game(ctx), _installed_save_id(ctx, entry))
    except Exception as exc:  # the plan is advice: it must never stop the checklist
        log.warning("rebuild plan of %s failed", entry.map_id, exc_info=True)
        plan = {"mode": "full", "why": [f"The stored work could not be read ({exc})."]}
    if plan["mode"] != "full" and runner.country_missing(ctx.library, entry):
        # build_map downloads the country first and then builds everything (nothing
        # stored was made with it).
        plan |= {
            "mode": "full",
            "redo_from": "elevation",
            "why": [
                "The map's country and region are downloaded first, so everything is built again."
            ],
        }
        if (plan.get("saves") or {}).get("carry_over") == "yes":
            plan["saves"] = rebuildplan.save_outlook("full", plan.get("changed"), False)
    expect, _ = buildtrack.expected(ctx.library.root, entry.map_id)
    redo = plan.get("redo_from")
    if plan["mode"] == "scripts":
        plan["estimate_s"] = round(SCRIPTS_ONLY_S)
    elif plan["mode"] != "full" and redo in STAGE_IDS:
        # The stages from the first one made again, by the last full build's times, and
        # the stored work read back.
        later = STAGE_IDS[STAGE_IDS.index(redo) :]
        plan["estimate_s"] = round(
            sum(expect.get(s, 0.0) for s in later) + expect.get(buildtrack.FINISH, 0.0) + RESTORE_S
        )
    else:
        plan["estimate_s"] = round(sum(expect.values()))
    return plan


def _installed_save_id(ctx: EngineContext, entry: MapEntry) -> str | None:
    """The save build id of the map as installed in the game copy, or None (no game
    copy, not installed, or no id). The installed copy keeps its exe-side files in
    ``saearth-maps/<id>/exe`` whether or not it is active."""
    copy = resolve(ctx.config).work_copy
    if copy is None or not is_work_copy(copy):
        return None
    try:
        text = (profiles.maps_root(copy) / entry.map_id / "exe" / "saearth-map.ini").read_text(
            encoding="ascii"
        )
        return read_settings(text).saves.build or None
    except (OSError, ValueError, MapSettingsError):
        return None


SCRIPTS_ONLY_S = 60.0
RESTORE_S = 10.0
"""Seconds to read stored work back at an earlier cut (its state alone)."""
"""About how long a build takes that only makes the script and the small files again:
measured well under a minute on the test maps (docs/spikes/70)."""


GROUND_SWITCHES = ("land_cover", "farmland", "power_lines")
"""Settings the app shows besides runner.switches (both on unless set off): woods from
satellite land cover where the map data has none, and fields, fences and hedges by
rule. Side jobs and missions are kept out of the app until they are proven in game."""


def _switches(entry: MapEntry) -> dict[str, Any]:
    out = runner.switches(entry)
    settings = entry.recipe.settings or {}
    for key in GROUND_SWITCHES:
        out[key] = bool(settings.get(key, True))
    out["untried_shops"] = bool(settings.get("untried_shops", False))
    return out


@engine_function(idempotent=True)
def set_build_switches(
    ctx: EngineContext,
    map_id: str,
    forest: str | None = None,
    shops: bool | None = None,
    pickups: bool | None = None,
    parked_vehicles: bool | None = None,
    trains: bool | None = None,
    name_signs: bool | None = None,
    driving_side: str | None = None,
    ring_km: float | None = None,
    land_cover: bool | None = None,
    farmland: bool | None = None,
    power_lines: bool | None = None,
    side_jobs: str | None = None,
    untried_shops: bool | None = None,
    biome: str | None = None,
    locale: str | None = None,
) -> dict[str, Any]:
    """Set the map's build switches (kept in its recipe; they take effect at the next
    build): biome and locale (a name from get_map_biome_and_locale's choices; "" sets
    it back to automatic: the biome from the climate, the locale from the country; the
    locale picks the building style and road markings, the biome the ground, plants and
    farmland), forest (dense, normal, sparse or off: trees in mapped woods), shops (shop
    doors and garages), pickups (pickups, collectibles, stunt jumps, hidden vehicles),
    parked_vehicles, trains, name_signs (name boards from the map data), driving_side
    ("right" or "left": the side traffic drives on, for the whole map; on the left the
    runtime plugin keeps the game's traffic left of its paths), ring_km (the
    scenic ring's reach, 0 to 30), land_cover (woods from satellite land cover where the
    map data has none), farmland (fields, fences and hedges by rule), power_lines
    (pylons on the mapped power lines and wires between the poles), side_jobs (comma
    separated: firefighter, vigilante, paramedic, taxi, and missions for the map's own
    mission documents, gangs for gang districts, income for cash pickups at owned houses
    and for held districts, work for the job board's repeatable paid jobs, betting for
    the stock horse-race betting shop; "" turns them off), untried_shops (kept for older
    maps: shops that are ready but not proven by a person; there are none now, barbers
    and clothes shops are built like every other shop, so it changes nothing). Leave a
    switch out to keep it."""
    entry = ctx.library.open_map(map_id)
    if forest is not None and forest not in FOREST_CHOICES:
        raise EngineError(INVALID_INPUT, f"forest must be one of {list(FOREST_CHOICES)}")
    if ring_km is not None and not 0 <= ring_km <= MAX_RING_KM:
        raise EngineError(INVALID_INPUT, f"ring_km must be 0 to {MAX_RING_KM:g}")
    if driving_side is not None and driving_side not in DRIVING_SIDES:
        raise EngineError(INVALID_INPUT, f"driving_side must be one of {list(DRIVING_SIDES)}")
    named: dict[str, str] = {}
    for key, value, check in (
        (mapstyle.BIOME_SETTING, biome, mapstyle.check_biome),
        (mapstyle.LOCALE_SETTING, locale, mapstyle.check_locale),
    ):
        if value is None:
            continue
        try:
            named[key] = check(value)
        except (ValueError, LocaleError) as exc:
            raise EngineError(
                INVALID_INPUT,
                str(exc),
                fix="Choose one of them (get_map_biome_and_locale lists them), or leave it "
                "on automatic.",
            ) from exc
    values = {
        "forest": forest,
        "shops": shops,
        "pickups": pickups,
        "parked_vehicles": parked_vehicles,
        "trains": trains,
        "name_signs": name_signs,
        "driving_side": driving_side,
        "land_cover": land_cover,
        "farmland": farmland,
        "power_lines": power_lines,
    }
    doc = entry.recipe.to_dict()
    settings = dict(doc.get("settings") or {})
    for key in (*APP_SWITCHES, *GROUND_SWITCHES):
        if values[key] is not None:
            settings[key] = values[key]
    if untried_shops is not None:
        settings["untried_shops"] = bool(untried_shops)
    # Biome and locale: a name is kept; automatic removes the setting, so the recipe is
    # the same as one never set (and the build takes the same path as before BL-3).
    for key, name in named.items():
        if name:
            settings[key] = name
        else:
            settings.pop(key, None)
    if side_jobs is not None:
        from saearth.build.glue.sidejobs import wanted_jobs

        try:
            settings["side_jobs"] = ",".join(wanted_jobs(side_jobs))
        except ValueError as exc:
            raise EngineError(INVALID_INPUT, str(exc)) from exc
    doc["settings"] = settings
    if ring_km is not None:
        doc["ring_km"] = ring_km
    recipe = Recipe.from_dict(doc)
    recipe.save(entry.recipe_path)
    return {
        "map_id": entry.map_id,
        "switches": _switches(ctx.library.open_map(map_id)),
        # Not an app switch (kept out of the app until proven in game): MCP and CLI only.
        "side_jobs": str(settings.get("side_jobs", "")),
        "untried_shops": bool(settings.get("untried_shops", False)),
    }


@engine_function(idempotent=True, open_world=True, keeps_running=True)
def build_map(ctx: EngineContext, map_id: str, full: bool = False) -> dict[str, Any]:
    """Build the map into its library folder (build/out), from the downloaded data, the
    hand edits and scans, and the game folder (only read). Reports progress by stage
    and can be stopped (what was built before stays). A full build takes minutes; when
    only what the game script uses changed since the last build (missions, gangs, side
    jobs, contacts, pins, weather, the starter house), the stored world of the last
    build is used and the build takes seconds; after an edit of buildings, signs, shops
    or garages the ground and roads are kept, after an edit of props or street furniture
    the buildings and streets too (check_build says which before it starts; full: build
    everything again). Downloads nothing, except the country and region of a map that
    lacks them (they choose its building style, road markings and street furniture; not
    needed when the map's locale and driving side are both set by hand): they are
    downloaded first, and when that fails nothing is built and the error says so.
    Never touches the game copy. Returns the size, the output hash, rebuilt ("scripts",
    "placements", "buildings" or "full", with rebuilt_note in words), downloaded (the
    data sources downloaded first), story_note (what was done before the build, in
    words) and how many places need a look (list_findings). Refuses while the same map
    is being built by another engine process on this computer (a lock file in the
    map's folder)."""
    entry = ctx.library.open_map(map_id)
    lock = FileLock(entry.path / LOCK_FILE)
    if not lock.acquire():
        raise EngineError(
            INVALID_INPUT,
            f"{entry.recipe.name} is being built already",
            why="Another SAndbox Earth window or tool on this computer is building this map "
            "now. One map is built once at a time.",
            fix="Wait for that build to finish, or stop it there.",
        )
    try:
        return _build_locked(ctx, entry, full)
    finally:
        lock.release()


def _build_locked(ctx: EngineContext, entry: MapEntry, full: bool = False) -> dict[str, Any]:
    # The game install is hashed once per build, not at every catalogue check.
    with hash_once():
        return _build_hashed_once(ctx, entry, full)


def _build_hashed_once(ctx: EngineContext, entry: MapEntry, full: bool) -> dict[str, Any]:
    install = _game(ctx)
    check = _plain_size(runner.check(ctx.library, entry, install))
    if not check["ready"]:
        open_items = [
            i for i in check["items"] if i["required"] and i["state"] not in ("ok", "warning")
        ]
        raise EngineError(
            INVALID_INPUT,
            "The map cannot be built yet",
            why=" ".join(f"{i['title']}: {i['summary']}" for i in open_items),
            fix="Do the open steps (check_build lists them), then build again.",
            detail=json.dumps([i["id"] for i in open_items]),
        )
    country_note = _country_for_build(ctx, entry)
    if country_note:
        # The download may have pinned the map's data source in its recipe: the build
        # must read the recipe as it is now. Nothing stored was made with the country,
        # so the build starts from the beginning.
        entry = ctx.library.open_map(entry.map_id)
        full = True
    story_note = _story_for_build(ctx, entry)
    if country_note:
        story_note = f"{country_note} {story_note}".strip()
    work_note = _work_for_build(ctx, entry)  # paid work (docs/spikes/72)
    if work_note:
        story_note = f"{story_note} {work_note}".strip()
    expect, source = buildtrack.expected(ctx.library.root, entry.map_id)
    tracker = buildtrack.Tracker(entry.map_id, ctx.progress, expect, source)

    def check_stop() -> None:
        ctx.check_cancelled()
        if tracker.stop_requested():
            raise Cancelled()

    buildtrack.record_run(entry.build_dir, "running")
    try:
        try:
            with tracker:
                summary = runner.build(
                    ctx.library,
                    entry,
                    install,
                    report=tracker,
                    check_stop=check_stop,
                    full=full,
                )
                if summary.get("rebuilt") == "full":
                    # A build that took the stored world is not a guide to the next
                    # full one.
                    buildtrack.record_times(ctx.library.root, entry.map_id, tracker.finished())
        except BaseException as exc:
            _record_end(entry, tracker, exc)
            raise
    except runner.BuildBusy as exc:
        raise EngineError(
            INVALID_INPUT,
            str(exc),
            why="One map is built once at a time.",
            fix="Wait for that build to finish.",
        ) from exc
    except runner.BuildFailed as exc:
        from saearth.build.progress import label

        where = label(exc.stage) if exc.stage else "setup"
        log.error("build of %s failed at %s", entry.map_id, where, exc_info=exc.error)
        raise EngineError(
            INVALID_INPUT,
            f"The build stopped with an error at: {where}",
            why="Something in this place's map data is not handled by the builder yet. "
            "This is a fault in SAndbox Earth, not something you did; the previous build, "
            "if any, is kept.",
            fix=failure_fix(exc.stage),
            detail=failure_detail(exc),
        ) from exc
    except MissingInput as exc:
        raise EngineError(
            INVALID_INPUT,
            f"{exc.what} is missing from the downloaded data",
            why="A build reads map data only from what was downloaded for the map.",
            fix="Download the map data again (fetch_map_data), then build.",
            detail=exc.detail,
        ) from exc
    buildtrack.record_run(entry.build_dir, "finished", elapsed_s=round(tracker.elapsed()))
    return summary | {
        "findings": _findings(entry),
        "story_note": story_note,
        "downloaded": [runner.COUNTRY] if country_note else [],
    }


COUNTRY_DOWNLOADED = (
    "Downloaded the country and region for this map, which it did not have yet; they "
    "choose its building style, road markings and street furniture."
)


def _country_for_build(ctx: EngineContext, entry: MapEntry) -> str:
    """The build needs the map's country and region and they are not downloaded (a map
    made before they were a source): download just them now, before the build starts,
    so the build never falls back to the default look silently (the owner's decision).
    The build itself still reads only the cache. Returns what was done, in words, or ""
    when nothing was needed. Raises EngineError, before anything is built, when the
    download does not work."""
    if not runner.country_missing(ctx.library, entry):
        return ""
    from saearth.api.mapdata import fetch_map_data

    ctx.progress(0.0, "Downloading the country and region of this map, which it does not have yet")
    log.info("build of %s: downloading its country and region first", entry.map_id)

    def said(fraction: float, message: str) -> None:
        # The download's own messages, kept at the start of the build's progress.
        del fraction
        if message != "done":
            ctx.progress(0.0, message)

    result = fetch_map_data(ctx.with_progress(said), entry.map_id, only=[runner.COUNTRY])
    outcome = next((r for r in result["results"] if r["id"] == runner.COUNTRY), None)
    if (
        outcome is None
        or outcome["state"] == "failed"
        or runner.country_missing(ctx.library, ctx.library.open_map(entry.map_id))
    ):
        why = (outcome or {}).get("why") or "The download did not keep them."
        raise EngineError(
            INVALID_INPUT,
            "The country and region of this map could not be downloaded, so it was not built",
            why=f"{why} This map does not have its country and region yet. They choose "
            "its building style, road markings and street furniture and say which side "
            "traffic drives on there, and the build does not guess them.",
            fix="Build again when the computer is online (or in a few minutes, if the "
            "service was busy). Or choose the locale and the side traffic drives on by "
            'hand under "Settings for the next build" (set_build_switches: locale and '
            "driving_side); the build then does not need them.",
            detail=str((outcome or {}).get("detail") or ""),
            retryable=bool((outcome or {}).get("retryable", True)),
        )
    log.info("build of %s: its country and region were downloaded", entry.map_id)
    ctx.progress(0.0, COUNTRY_DOWNLOADED)
    return COUNTRY_DOWNLOADED


def _record_end(entry: MapEntry, tracker: buildtrack.Tracker, exc: BaseException) -> None:
    """Keep how a build that did not finish ended (``buildtrack.record_run``)."""
    from saearth.build.progress import label

    stage = None
    if isinstance(exc, runner.BuildFailed) and exc.stage:
        stage = label(exc.stage)
    elif tracker.stage_label:
        stage = tracker.stage_label
    elapsed = round(tracker.elapsed())
    if isinstance(exc, Cancelled):
        buildtrack.record_run(entry.build_dir, "stopped", stage=stage, elapsed_s=elapsed)
    elif isinstance(exc, runner.BuildBusy):
        return
    elif isinstance(exc, runner.BuildFailed):
        buildtrack.record_run(
            entry.build_dir,
            "failed",
            stage=stage,
            elapsed_s=elapsed,
            message=f"The build stopped with an error at: {stage or 'setup'}",
            fix=failure_fix(exc.stage),
            detail=failure_detail(exc),
        )
    elif isinstance(exc, MissingInput):
        buildtrack.record_run(
            entry.build_dir,
            "failed",
            stage=stage,
            elapsed_s=elapsed,
            message=f"{exc.what} is missing from the downloaded data",
            fix="Download the map data again, then build.",
        )
    elif isinstance(exc, EngineError):
        buildtrack.record_run(
            entry.build_dir,
            "failed",
            stage=stage,
            elapsed_s=elapsed,
            message=exc.message,
            fix=exc.fix or None,
        )
    elif isinstance(exc, Exception):
        buildtrack.record_run(
            entry.build_dir,
            "failed",
            stage=stage,
            elapsed_s=elapsed,
            message="Something unexpected went wrong inside the engine.",
            detail=f"{type(exc).__name__}: {exc}",
        )
    else:
        # KeyboardInterrupt, SystemExit: the engine itself is stopping.
        buildtrack.record_run(entry.build_dir, "stopped", stage=stage, elapsed_s=elapsed)


def _story_for_build(ctx: EngineContext, entry: MapEntry) -> str:
    """Missions are switched on and the map has none: make a story first, so a long
    build does not come out without the missions it was asked for. Returns what was
    done, in words, or "" when nothing was needed."""
    jobs = {v for v in str(entry.recipe.settings.get("side_jobs", "")).split(",") if v}
    if "missions" not in jobs:
        return ""
    from saearth.api import story, storygen

    if story.map_missions(entry):
        return ""
    try:
        made = storygen.generate_story(ctx, entry.map_id, "medium")
    except EngineError as exc:
        return f"Missions are switched on, but no story could be made: {exc}"
    count = len(made.get("chain", []))
    if not count:
        return "No playable story was generated. Check the map for usable contact locations."
    return (
        f"Missions were switched on and this map had none, so a medium story of {count} "
        "missions was made for this build."
    )


def _work_for_build(ctx: EngineContext, entry: MapEntry) -> str:
    """Paid work is switched on and the map has no work variants: make them first
    (``generate_work``, docs/spikes/72). Returns what was done, in words, or ""."""
    jobs = {v for v in str(entry.recipe.settings.get("side_jobs", "")).split(",") if v}
    if "work" not in jobs:
        return ""
    from saearth.api import economy

    if economy.load_work(entry) is not None:
        return ""
    try:
        made = economy.generate_work(ctx, entry.map_id)
    except EngineError as exc:
        return f"Paid work is switched on, but no work could be made: {exc}"
    count = len(made.get("jobs", []))
    return f"Paid work was switched on, so {count} jobs were made for the job board."


STAGE_SWITCHES = {
    "zones": "Parked vehicles",
    "forest": "Forest in mapped woods (set it to Off)",
    "shops": "Shops and garages, or Pickups and collectibles",
}
"""Build stages whose work an app switch can turn off (``APP_SWITCHES``), by the
switch's name in the app; a failure there may be got around with it."""


BUILDER_CHANGED = "The map builder has changed since this map was built."
DEFAULTS_CHANGED = "The build switches have changed since it was built."


def plain_outdated(why: list[str]) -> list[str]:
    """The reasons a build is out of date, as a user reads them. The builder compares
    the switches it would use now with those of the build; when the map's own settings
    are unchanged, a difference there comes from the builder's defaults, not from
    anything the user did, so it is not blamed on "the build switches"."""
    out = [w for w in why if w != DEFAULTS_CHANGED]
    if DEFAULTS_CHANGED in why and BUILDER_CHANGED not in out:
        out.insert(0, "The builder's standard settings have changed since this map was built.")
    return out


def failure_fix(stage: str | None) -> str:
    """What a user can do about a failed build stage."""
    switch = STAGE_SWITCHES.get(stage or "")
    if switch:
        return (
            "Report it with the details below (Copy details). Turning off this switch "
            f'under "What goes into the map" may get around it: {switch}.'
        )
    return (
        "Report it with the details below (Copy details). No switch turns this part of the "
        "build off, so this map cannot be built until the builder is fixed."
    )


def failure_detail(exc: runner.BuildFailed) -> str:
    """The error and the closing lines of its traceback, so a report says where in the
    builder it failed (the one-line message alone rarely does)."""
    lines = "".join(traceback.format_exception(exc.error)).rstrip().splitlines()
    if len(lines) > TRACE_LINES:
        lines = ["...", *lines[-TRACE_LINES:]]
    return str(exc) + "\n\n" + "\n".join(lines)


@engine_function(read_only=True)
def get_build_status(ctx: EngineContext, map_id: str) -> dict[str, Any]:
    """The map's last build: whether there is one, its size and output hash, whether
    it is out of date (and why: settings, hand edits, scans or the builder changed),
    the findings count and the build log. While a build of the map runs, "building"
    is true; when it runs in this engine, "live" holds its last message, elapsed time,
    an estimate of the time left and its last messages."""
    entry = ctx.library.open_map(map_id)
    from saearth.build.continuity import SEED

    out = runner.status(entry)
    out["transfer_active"] = (entry.model_dir / SEED).is_file()
    if out.get("outdated_because"):
        out["outdated_because"] = plain_outdated(out["outdated_because"])
    expect, source = buildtrack.expected(ctx.library.root, entry.map_id)
    out["estimate_s"] = round(sum(expect.values()))
    out["estimate_from"] = source
    running = buildtrack.live(entry.map_id)
    if running is not None:
        out["building"] = True
        out["live"] = running
    elif FileLock(entry.path / LOCK_FILE).held_elsewhere():
        out["building"] = True
    last = buildtrack.last_run(entry.build_dir, bool(out.get("building")))
    if last is not None:
        if last["state"] in ("stopped", "failed", "cut_off") and _world_stored(entry):
            last["summary"] += (
                " Stored ground, roads and buildings are kept: the next build uses them "
                "where nothing they were made from has changed, and says before it starts "
                "how much it makes again."
            )
        out["last_run"] = last
    if out.get("built"):
        out["findings"] = _findings(entry)
    copy = resolve(ctx.config).work_copy
    if copy is not None and is_work_copy(copy):
        installed = profiles.list_installed(copy)
        mine = next((m for m in installed["maps"] if m["map_id"] == entry.map_id), None)
        out["installed"] = mine is not None
        out["active"] = installed["active"] == entry.map_id
        out["installed_current"] = mine is not None and mine.get("output_sha256") == out.get(
            "output_sha256"
        )
        out["older_saves"] = _older_saves(copy, entry)
    return out


def _world_stored(entry: MapEntry) -> bool:
    """A complete stored world is in the map's build folder (``saearth.build.stages``)."""
    from saearth.build import stages

    return (entry.build_dir / stages.STORE_DIR / stages.WORLD / "complete").is_file()


@engine_function()
def stop_build(ctx: EngineContext, map_id: str) -> dict[str, Any]:
    """Ask the running build of the map to stop, from a window that did not start it.
    It stops at the builder's next check (between stages, and inside the long ones that
    report their progress); what was built before stays. stopping is false when no build
    of the map runs in this engine."""
    entry = ctx.library.open_map(map_id)
    return {"map_id": entry.map_id, "stopping": buildtrack.request_stop(entry.map_id)}


@engine_function(keeps_running=True)
def install_map(ctx: EngineContext, map_id: str, activate: bool = True) -> dict[str, Any]:
    """Copy the map's last build into the game copy (never the game folder) and, unless
    activate is false, make it the map the game loads; the map active before stays
    installed and can be switched back on. About 0.8 GB per installed map. When the map
    is installed already, only the files that changed since are copied (copy says how
    many and why; a game copy whose installed files do not match their list gets a full
    copy)."""
    entry = ctx.library.open_map(map_id)
    copy = _copy(ctx)
    status = runner.status(entry)
    blockers = _install_blockers(ctx, status.get("requires") or {})
    if blockers:
        raise EngineError(
            INVALID_INPUT,
            "The game copy is not ready for this map",
            why=" ".join(f"{i['title']}: {i['summary']}" for i in blockers),
            fix="Finish the open Setup steps (install or update the runtime plugin there), "
            "then install again.",
        )
    if not status.get("built"):
        raise EngineError(
            NOT_FOUND,
            "The map has not been built yet",
            fix="Build it first.",
        )
    manifest = read_manifest(entry.build_dir / MANIFEST_FILE) or {}
    listed = manifest.get("files")
    try:
        result = profiles.install(
            copy,
            entry.map_id,
            runner.out_dir(entry),
            name=entry.recipe.name,
            output_sha256=str(status.get("output_sha256")),
            files=listed if isinstance(listed, dict) else None,
            activate_now=activate,
            progress=ctx.progress,
        )
    except WorkCopyError as exc:
        raise _wc_error(exc) from exc
    return result | {"current": status.get("current", True)}


@engine_function(read_only=True)
def compare_builds(
    ctx: EngineContext,
    a: str | None = None,
    b: str | None = None,
    map_id: str | None = None,
    limit: int = 200,
) -> dict[str, Any]:
    """For developers and tests: compare two builds file by file. a and b are each a
    built folder (hashed now) or a build manifest file (its listed sizes and SHA-256).
    With map_id, a defaults to the map's built folder and b to its manifest, so the
    call checks that the build on disk is the one its manifest describes. Returns equal,
    a summary of each side (files, bytes, output hash), the files only in a, only in b,
    and those that differ with both sizes and hashes (each list at most limit long; the
    counts are whole). Only reads."""
    from saearth.build.compare import CompareError, compare_paths

    left = Path(a) if a else None
    right = Path(b) if b else None
    if map_id is not None:
        entry = ctx.library.open_map(map_id)
        left = left or runner.out_dir(entry)
        right = right or entry.build_dir / MANIFEST_FILE
    if left is None or right is None:
        raise EngineError(INVALID_INPUT, "Name two builds to compare (a and b), or a map_id")
    if limit < 0:
        raise EngineError(INVALID_INPUT, "limit must be 0 or more")
    try:
        return compare_paths(left, right, limit)
    except CompareError as exc:
        raise EngineError(NOT_FOUND, str(exc)) from exc


@engine_function(read_only=True)
def list_installed_maps(ctx: EngineContext) -> dict[str, Any]:
    """The maps installed in the game copy, which one the game loads (active), and any
    development test folders."""
    try:
        return profiles.list_installed(_copy(ctx))
    except WorkCopyError as exc:
        raise _wc_error(exc) from exc


@engine_function(idempotent=True)
def activate_map(ctx: EngineContext, map_id: str) -> dict[str, Any]:
    """Make an installed map the one the game loads. The map active before stays
    installed. Not while the game runs."""
    try:
        return profiles.activate(_copy(ctx), map_id)
    except WorkCopyError as exc:
        raise _wc_error(exc) from exc


@engine_function(idempotent=True)
def deactivate_map(ctx: EngineContext) -> dict[str, Any]:
    """Switch the active map off: the game copy goes back to no map (the map stays
    installed and can be switched on again). Not while the game runs."""
    try:
        return profiles.deactivate(_copy(ctx))
    except WorkCopyError as exc:
        raise _wc_error(exc) from exc


@engine_function(destructive=True)
def remove_installed_map(ctx: EngineContext, map_id: str) -> dict[str, Any]:
    """Remove an installed map from the game copy to free its space. The map and its
    build stay in the library; install it again to play it."""
    try:
        return profiles.remove(_copy(ctx), map_id)
    except WorkCopyError as exc:
        raise _wc_error(exc) from exc


@engine_function()
def launch_game(ctx: EngineContext) -> dict[str, Any]:
    """Start the game from the game copy, for the person at the computer, with the
    active map. Refuses when no map is active or the game already runs. Start a New
    Game in the menu: saved games do not carry over between builds."""
    try:
        return profiles.launch(_copy(ctx))
    except WorkCopyError as exc:
        raise _wc_error(exc) from exc


@engine_function(read_only=True)
def read_runtime_log(ctx: EngineContext) -> dict[str, Any]:
    """What happened in the last game run: the runtime plugin's log and the end of
    ModLoader's log, with a plain message and the faulting address when it crashed."""
    try:
        return profiles.read_runtime_log(_copy(ctx))
    except WorkCopyError as exc:
        raise _wc_error(exc) from exc


def _older_saves(copy: Path, entry: MapEntry) -> int:
    """How many save files of this map's other builds the game copy keeps
    (``saearth-saves/<map>/<build>/``). A build only ever loads its own saves, so these
    stay on disk but are not offered once the last build is installed."""
    try:
        text = (runner.out_dir(entry) / "saearth-map.ini").read_text(encoding="ascii")
        mine = read_settings(text).saves.build
    except (OSError, ValueError, MapSettingsError):
        return 0
    root = copy / "saearth-saves" / entry.map_id
    if not mine or not root.is_dir():
        return 0
    return sum(
        len(list(folder.glob("GTASAsf*.b")))
        for folder in sorted(root.iterdir())
        if folder.is_dir() and folder.name != mine
    )
