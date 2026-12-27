"""Command line front door. Parses arguments and calls engine functions; no logic."""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import json
import os
import sys
from collections.abc import Sequence
from dataclasses import replace
from pathlib import Path
from typing import Any

from saearth import __version__
from saearth.api import REGISTRY, EngineContext, EngineError
from saearth.config import Config
from saearth.library import Recipe, RecipeError

EXIT_OK = 0
EXIT_ERROR = 1
EXIT_NOT_IMPLEMENTED = 3

ENV_RPC_TOKEN = "SAEARTH_RPC_TOKEN"


def main(argv: Sequence[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    if not hasattr(args, "handler"):
        parser.print_help()
        return EXIT_OK
    config = Config.from_env()
    if args.library is not None:
        config = replace(config, library=args.library, library_fixed=True)
    ctx = EngineContext(config, client="cli")
    try:
        return int(args.handler(ctx, args))
    except (EngineError, RecipeError) as exc:
        print(f"saearth: error: {exc}", file=sys.stderr)
        if isinstance(exc, EngineError):
            for label, text in (("why", exc.why), ("what to do", exc.fix), ("detail", exc.detail)):
                if text:
                    print(f"  {label}: {text}", file=sys.stderr)
        return EXIT_ERROR


class _VersionAction(argparse.Action):
    """``--version``: the version and which texture encoder this install uses (native or
    python), so a packaged engine that lost its compiled module is noticed."""

    def __init__(self, option_strings: list[str], dest: str, **kwargs: Any) -> None:
        super().__init__(option_strings, dest, nargs=0, help="show the version and exit")

    def __call__(
        self,
        parser: argparse.ArgumentParser,
        namespace: Any,
        values: Any,
        option_string: Any = None,
    ) -> None:
        from saearth.writers import _txd_codec

        print(f"saearth {__version__} (texture encoder: {_txd_codec.backend()})")
        parser.exit()


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="saearth", description="Turn a real-world area into a sandbox map."
    )
    parser.add_argument("--version", action=_VersionAction)
    parser.add_argument(
        "--library", type=Path, help="library folder (default: SAEARTH_LIBRARY or per-user data)"
    )
    commands = parser.add_subparsers(title="commands", metavar="<command>")

    analyze = commands.add_parser("analyze", help="measure how well an area suits a map")
    analyze.add_argument("recipe", type=Path, help="recipe file")
    analyze.set_defaults(handler=_not_implemented("analyze"))

    build = commands.add_parser("build", help="build a library map into its build folder")
    build.add_argument("map_id", help="map id (saearth maps list)")
    build.add_argument(
        "--full", action="store_true", help="build everything again, not using the stored world"
    )
    build.set_defaults(handler=_call("build_map", ("map_id", "full")))
    check = commands.add_parser("check", help="what a map still needs before it can be built")
    check.add_argument("map_id")
    check.set_defaults(handler=_call("check_build", ("map_id",)))
    switches = commands.add_parser("switches", help="set a map's build switches")
    switches.add_argument("map_id")
    switches.add_argument("--forest", choices=("dense", "normal", "sparse", "off"))
    switches.add_argument("--ring-km", type=float)
    for flag in ("shops", "pickups", "parked-vehicles", "trains", "name-signs"):
        switches.add_argument(f"--{flag}", action=argparse.BooleanOptionalAction, default=None)
    switches.add_argument(
        "--driving-side", choices=("right", "left"), help="the side traffic drives on"
    )
    switches.add_argument(
        "--biome", help='the biome by name (saearth biome-locale lists them; "" for automatic)'
    )
    switches.add_argument(
        "--locale", help='the locale by name (saearth biome-locale lists them; "" for automatic)'
    )
    switches.set_defaults(
        handler=_call(
            "set_build_switches",
            (
                "map_id",
                "forest",
                "ring_km",
                "shops",
                "pickups",
                "parked_vehicles",
                "trains",
                "name_signs",
                "driving_side",
                "biome",
                "locale",
            ),
        )
    )
    style = commands.add_parser(
        "biome-locale",
        help="a map's biome and locale: the choices, the automatic values and its settings",
    )
    style.add_argument("map_id")
    style.set_defaults(handler=_call("get_map_biome_and_locale", ("map_id",)))
    install = commands.add_parser("install", help="install a built map into the game copy")
    install.add_argument("map_id")
    install.add_argument(
        "--no-activate", dest="activate", action="store_false", help="install, keep it off"
    )
    install.set_defaults(handler=_call("install_map", ("map_id", "activate")))
    compare = commands.add_parser(
        "compare",
        help="compare two builds file by file (built folders or manifest files)",
    )
    compare.add_argument("a", nargs="?", help="a built folder or a manifest.json")
    compare.add_argument("b", nargs="?", help="a built folder or a manifest.json")
    compare.add_argument(
        "--map", dest="map_id", help="a map: its built folder and manifest by default"
    )
    compare.add_argument("--limit", type=int, default=200, help="entries per list")
    compare.set_defaults(handler=_call("compare_builds", ("a", "b", "map_id", "limit")))
    installed = commands.add_parser("installed", help="maps installed in the game copy")
    installed.set_defaults(handler=_call("list_installed_maps", ()))
    activate = commands.add_parser("activate", help="make an installed map the one the game loads")
    activate.add_argument("map_id")
    activate.set_defaults(handler=_call("activate_map", ("map_id",)))
    deactivate = commands.add_parser("deactivate", help="switch the active map off")
    deactivate.set_defaults(handler=_call("deactivate_map", ()))
    play = commands.add_parser("play", help="start the game from the game copy (not muted)")
    play.set_defaults(handler=_call("launch_game", ()))
    log = commands.add_parser("log", help="what happened in the last game run")
    log.set_defaults(handler=_call("read_runtime_log", ()))

    maps = commands.add_parser("maps", help="list or create maps in the library")
    maps_commands = maps.add_subparsers(title="map commands", metavar="<action>", required=True)
    maps_list = maps_commands.add_parser("list", help="list maps")
    maps_list.set_defaults(handler=_maps_list)
    maps_create = maps_commands.add_parser("create", help="create a map from a recipe file")
    maps_create.add_argument("recipe", type=Path, help="recipe file")
    maps_create.set_defaults(handler=_maps_create)
    maps_sources = maps_commands.add_parser(
        "sources", help="what a map at a point downloads, from where, and its licences"
    )
    maps_sources.add_argument("lat", type=float)
    maps_sources.add_argument("lon", type=float)
    maps_sources.add_argument("--core-km", type=float, default=6.0)
    maps_sources.set_defaults(handler=_call("describe_data_sources", ("lat", "lon", "core_km")))
    maps_fetch = maps_commands.add_parser("fetch", help="download a map's data into the cache")
    maps_fetch.add_argument("map_id")
    maps_fetch.add_argument(
        "--only", action="append", help="only this source id (repeatable, for a retry)"
    )
    maps_fetch.set_defaults(handler=_call("fetch_map_data", ("map_id", "only")))
    maps_rename = maps_commands.add_parser("rename", help="give a map a new name (id stays)")
    maps_rename.add_argument("map_id")
    maps_rename.add_argument("name")
    maps_rename.set_defaults(handler=_call("rename_map", ("map_id", "name")))
    maps_delete = maps_commands.add_parser(
        "delete", help="delete a map's folder from the library (cannot be undone)"
    )
    maps_delete.add_argument("map_id")
    maps_delete.add_argument("--yes", action="store_true", help="really delete it")
    maps_delete.set_defaults(handler=_maps_delete)

    places = commands.add_parser("places", help="find a place by name (for a new map)")
    pl_commands = places.add_subparsers(title="place commands", metavar="<action>", required=True)
    pl_search = pl_commands.add_parser("search", help="one online lookup, answers cached")
    pl_search.add_argument("query")
    pl_search.add_argument("--language", default="", help='answer language, e.g. "de"')
    pl_search.set_defaults(handler=_call("search_places", ("query", "language")))

    setup = commands.add_parser("setup", help="first-run setup: game folder and work copy")
    su = setup.add_subparsers(title="setup commands", metavar="<action>", required=True)
    su.add_parser("status", help="the setup checklist").set_defaults(
        handler=_call("get_setup_status", ())
    )
    su.add_parser("find-games", help="look for San Andreas installs").set_defaults(
        handler=_call("find_game_folders", ())
    )
    su_game = su.add_parser("game", help="choose the game folder (only ever read)")
    su_game.add_argument("path")
    su_game.set_defaults(handler=_call("set_game_folder", ("path",)))
    su_copy = su.add_parser("workcopy", help="make the work copy (copies the game folder)")
    su_copy.add_argument("--path", default="", help="where (default: per-user data folder)")
    su_copy.set_defaults(handler=_call("create_work_copy", ("path",)))
    su_use = su.add_parser("use-workcopy", help="use an existing work copy")
    su_use.add_argument("path")
    su_use.set_defaults(handler=_call("set_work_copy", ("path",)))
    su_ml = su.add_parser("modloader", help="install ModLoader from its downloaded .zip")
    su_ml.add_argument("path")
    su_ml.set_defaults(handler=_call("install_modloader", ("path",)))
    su_asi = su.add_parser("asi-loader", help="install an ASI loader from its downloaded .zip")
    su_asi.add_argument("path")
    su_asi.set_defaults(handler=_call("install_asi_loader", ("path",)))
    su_dl = su.add_parser(
        "download",
        help="download a pinned add-on release (checked by SHA-256) and install it",
    )
    su_dl.add_argument("addon", choices=("modloader", "asi_loader"))
    su_dl.set_defaults(handler=_call("download_addon", ("addon",)))
    su.add_parser("plugin", help="install the runtime plugin into the work copy").set_defaults(
        handler=_call("install_runtime_plugin", ())
    )
    su.add_parser("base-archive", help="make the slim base archive").set_defaults(
        handler=_call("build_base_archive", ())
    )

    findings = commands.add_parser(
        "findings", help="the places in a built map that need a look, and their fixes"
    )
    findings_commands = findings.add_subparsers(
        title="findings commands", metavar="<action>", required=True
    )
    f_list = findings_commands.add_parser("list", help="list findings, most severe first")
    f_list.add_argument("map_id", help="map id (see maps list)")
    f_list.add_argument("--kind", help="only this kind")
    f_list.add_argument("--severity", choices=("high", "medium", "low", "info"))
    f_list.add_argument("--all", action="store_true", help="include reviewed findings")
    f_list.add_argument("--limit", type=int, default=100)
    f_list.add_argument("--offset", type=int, default=0)
    f_list.set_defaults(handler=_findings_list)
    f_show = findings_commands.add_parser("show", help="one finding with its fixes")
    f_show.add_argument("map_id")
    f_show.add_argument("finding_id")
    f_show.set_defaults(handler=_findings_show)
    f_review = findings_commands.add_parser("review", help="mark a finding as reviewed")
    f_review.add_argument("map_id")
    f_review.add_argument("finding_id")
    f_review.add_argument("--note", default="")
    f_review.add_argument("--undo", action="store_true", help="take the mark back")
    f_review.set_defaults(handler=_findings_review)
    f_fix = findings_commands.add_parser("fix", help="apply a suggested fix (next build)")
    f_fix.add_argument("map_id")
    f_fix.add_argument("finding_id")
    f_fix.add_argument("fix", type=int, help="fix index from findings show")
    f_fix.set_defaults(handler=_findings_fix)

    services = commands.add_parser(
        "services", help="candidate spots for the stock game services, picks and choices"
    )
    s_commands = services.add_subparsers(
        title="services commands", metavar="<action>", required=True
    )
    s_kinds = s_commands.add_parser("kinds", help="the services the tool looks for")
    s_kinds.set_defaults(handler=_services_kinds)
    s_scan = s_commands.add_parser("scan", help="scan a map for candidate spots")
    s_scan.add_argument("map_id")
    s_scan.add_argument("--no-overture", action="store_true", help="OpenStreetMap places only")
    s_scan.add_argument("--network", action="store_true", help="fetch map data that is not cached")
    s_scan.set_defaults(handler=_services_scan)
    s_list = s_commands.add_parser("candidates", help="ranked candidates, best first")
    s_list.add_argument("map_id")
    s_list.add_argument("--service")
    s_list.add_argument("--match", choices=("real", "substitute"))
    s_list.add_argument("--limit", type=int, default=50)
    s_list.add_argument("--offset", type=int, default=0)
    s_list.set_defaults(handler=_services_candidates)
    s_sel = s_commands.add_parser("selection", help="the picks per service")
    s_sel.add_argument("map_id")
    s_sel.add_argument("--service")
    s_sel.set_defaults(handler=_services_selection)
    s_choose = s_commands.add_parser("choose", help="pick a candidate (or --reject it)")
    s_choose.add_argument("map_id")
    s_choose.add_argument("candidate_id")
    s_choose.add_argument("--reject", action="store_true", help="never pick this candidate")
    s_choose.add_argument(
        "--variant",
        help="which of the service's stock shops (e.g. barber2), or a mod garage's kind "
        "(transfender, loco_low, wheel_arch)",
    )
    s_choose.set_defaults(handler=_services_choose)
    s_move = s_commands.add_parser(
        "move", help="move or turn a spot (a candidate is picked at the same time)"
    )
    s_move.add_argument("map_id")
    s_move.add_argument("candidate_id", help="candidate id, or the id of a spot added by hand")
    s_move.add_argument("x", type=float, nargs="?", help="omit x and y to keep the position")
    s_move.add_argument("y", type=float, nargs="?")
    s_move.add_argument("--heading", type=float, help="degrees, 0 north, counter-clockwise")
    s_move.set_defaults(handler=_services_move)
    s_add = s_commands.add_parser("add", help="add a spot for a service by hand")
    s_add.add_argument("map_id")
    s_add.add_argument("service")
    s_add.add_argument("x", type=float)
    s_add.add_argument("y", type=float)
    s_add.add_argument("--heading", type=float, help="degrees, 0 north, counter-clockwise")
    s_add.add_argument("--note", default="")
    s_add.add_argument(
        "--variant",
        help="which of the service's stock shops (e.g. tatto3), or a mod garage's kind "
        "(transfender, loco_low, wheel_arch)",
    )
    s_add.set_defaults(handler=_services_add)
    s_clear = s_commands.add_parser("clear", help="take back a hand choice")
    s_clear.add_argument("map_id")
    s_clear.add_argument("spot_id")
    s_clear.set_defaults(handler=_services_clear)

    pickups = commands.add_parser(
        "pickups", help="pickups, collectibles, stunt jumps: candidates, layout, choices"
    )
    p_commands = pickups.add_subparsers(title="pickups commands", metavar="<action>", required=True)
    p_kinds = p_commands.add_parser("kinds", help="the kinds the tool places")
    p_kinds.set_defaults(handler=_pickups_call("list_pickup_kinds"))
    p_scan = p_commands.add_parser("scan", help="scan a map for candidate spots (cache only)")
    p_scan.add_argument("map_id")
    p_scan.add_argument("--no-overture", action="store_true", help="OpenStreetMap places only")
    p_scan.set_defaults(handler=_pickups_call("scan_pickup_spots"))
    p_list = p_commands.add_parser("candidates", help="ranked candidates, best first")
    p_list.add_argument("map_id")
    p_list.add_argument("--kind")
    p_list.add_argument("--family", choices=("pickup", "collectible", "stunt_jump", "vehicle"))
    p_list.add_argument("--limit", type=int, default=50)
    p_list.add_argument("--offset", type=int, default=0)
    p_list.set_defaults(handler=_pickups_call("list_pickup_candidates"))
    p_sel = p_commands.add_parser("selection", help="the layout per kind")
    p_sel.add_argument("map_id")
    p_sel.add_argument("--kind")
    p_sel.add_argument("--family", choices=("pickup", "collectible", "stunt_jump", "vehicle"))
    p_sel.set_defaults(handler=_pickups_call("get_pickup_selection"))
    p_choose = p_commands.add_parser("choose", help="pick a candidate (or --reject it)")
    p_choose.add_argument("map_id")
    p_choose.add_argument("candidate_id")
    p_choose.add_argument("--reject", action="store_true", help="never pick this candidate")
    p_choose.set_defaults(handler=_pickups_call("choose_pickup_spot"))
    p_move = p_commands.add_parser("move", help="move or turn a spot (picks a candidate)")
    p_move.add_argument("map_id")
    p_move.add_argument("candidate_id", help="candidate id, or the id of a spot added by hand")
    p_move.add_argument("x", type=float, nargs="?", help="omit x and y to keep the position")
    p_move.add_argument("y", type=float, nargs="?")
    p_move.add_argument("--heading", type=float, help="degrees, 0 north, counter-clockwise")
    p_move.set_defaults(handler=_pickups_call("move_pickup_spot"))
    p_add = p_commands.add_parser("add", help="add a spot for a kind by hand")
    p_add.add_argument("map_id")
    p_add.add_argument("kind")
    p_add.add_argument("x", type=float)
    p_add.add_argument("y", type=float)
    p_add.add_argument("--heading", type=float, help="degrees, 0 north, counter-clockwise")
    p_add.add_argument("--note", default="")
    p_add.set_defaults(handler=_pickups_call("add_pickup_spot"))
    p_clear = p_commands.add_parser("clear", help="take back a hand choice")
    p_clear.add_argument("map_id")
    p_clear.add_argument("spot_id")
    p_clear.set_defaults(handler=_pickups_call("clear_pickup_choice"))

    money = commands.add_parser("economy", help="a map's money: rewards, income, paid work")
    mo_commands = money.add_subparsers(title="economy commands", metavar="<action>", required=True)
    mo_show = mo_commands.add_parser("show", help="what the map pays, by rule from its houses")
    mo_show.add_argument("map_id")
    mo_show.set_defaults(handler=_call("get_economy", ("map_id",)))
    mo_work = mo_commands.add_parser("work", help="make the job board's repeatable paid jobs")
    mo_work.add_argument("map_id")
    mo_work.add_argument("--count", type=int, help="work variants (1 to 32)")
    mo_work.set_defaults(handler=_call("generate_work", ("map_id", "count")))
    play = commands.add_parser("gameplay", help="a map's gameplay setup: story, roam or custom")
    pl_commands = play.add_subparsers(title="gameplay commands", metavar="<action>", required=True)
    pl_show = pl_commands.add_parser("show", help="the setup, what it switches on, what is missing")
    pl_show.add_argument("map_id")
    pl_show.set_defaults(handler=_call("get_gameplay", ("map_id",)))
    pl_set = pl_commands.add_parser("set", help="choose story, roam (Free Roam) or custom")
    pl_set.add_argument("map_id")
    pl_set.add_argument("setup", choices=("story", "roam", "custom"))
    pl_set.add_argument("--side-jobs", dest="side_jobs", help="custom only: comma separated")
    pl_set.set_defaults(handler=_call("set_gameplay", ("map_id", "setup", "side_jobs")))
    weather = commands.add_parser("weather", help="weather profiles and a map's weather mix")
    we_commands = weather.add_subparsers(
        title="weather commands", metavar="<action>", required=True
    )
    we_commands.add_parser("profiles", help="the named weather profiles").set_defaults(
        handler=_call("list_weather_profiles", ())
    )
    we_suggest = we_commands.add_parser("suggest", help="the profile the climate rule picks")
    we_suggest.add_argument("lat", type=float)
    we_suggest.add_argument("lon", type=float)
    we_suggest.add_argument("--elevation-m", type=float)
    we_suggest.set_defaults(handler=_call("suggest_weather", ("lat", "lon", "elevation_m")))
    we_show = we_commands.add_parser("show", help="a map's weather in effect")
    we_show.add_argument("map_id")
    we_show.set_defaults(handler=_call("get_map_weather", ("map_id",)))
    we_set = we_commands.add_parser("set", help="set a map's weather (profile and/or mix)")
    we_set.add_argument("map_id")
    we_set.add_argument("--profile")
    we_set.add_argument("--mix", type=_mix_arg, help="e.g. sunny=60,cloudy=25,rain=15")
    we_set.add_argument(
        "--default", dest="use_default", action="store_true", help="back to the rule's pick"
    )
    we_set.set_defaults(
        handler=_call("set_map_weather", ("map_id", "profile", "mix", "use_default"))
    )

    pins = commands.add_parser("pins", help="a map's pinned places (own teleport spots)")
    pn_commands = pins.add_subparsers(title="pin commands", metavar="<action>", required=True)
    pn_list = pn_commands.add_parser("list", help="the map's pins")
    pn_list.add_argument("map_id")
    pn_list.set_defaults(handler=_call("list_pinned_places", ("map_id",)))
    pn_add = pn_commands.add_parser("add", help="pin a spot (map metres from the centre)")
    pn_add.add_argument("map_id")
    pn_add.add_argument("name", help="a-z, 0-9 and _, up to 40")
    pn_add.add_argument("x", type=float)
    pn_add.add_argument("y", type=float)
    pn_add.add_argument("--heading", dest="heading_deg", type=float, help="0 north, ccw")
    pn_add.set_defaults(
        handler=_call("add_pinned_place", ("map_id", "name", "x", "y", "heading_deg"))
    )
    pn_move = pn_commands.add_parser("move", help="move or turn a pin")
    pn_move.add_argument("map_id")
    pn_move.add_argument("pin_id")
    pn_move.add_argument("x", type=float, nargs="?")
    pn_move.add_argument("y", type=float, nargs="?")
    pn_move.add_argument("--heading", dest="heading_deg", type=float)
    pn_move.add_argument("--no-heading", dest="clear_heading", action="store_true")
    pn_move.set_defaults(
        handler=_call(
            "move_pinned_place",
            ("map_id", "pin_id", "x", "y", "heading_deg", "clear_heading"),
        )
    )
    pn_rename = pn_commands.add_parser("rename", help="give a pin a new name")
    pn_rename.add_argument("map_id")
    pn_rename.add_argument("pin_id")
    pn_rename.add_argument("name")
    pn_rename.set_defaults(handler=_call("rename_pinned_place", ("map_id", "pin_id", "name")))
    pn_remove = pn_commands.add_parser("remove", help="remove a pin")
    pn_remove.add_argument("map_id")
    pn_remove.add_argument("pin_id")
    pn_remove.set_defaults(handler=_call("remove_pinned_place", ("map_id", "pin_id")))

    fe = commands.add_parser("edit", help="hand edits of buildings and roads by feature id")
    fe_c = fe.add_subparsers(title="edit commands", metavar="<action>", required=True)
    fe_b = fe_c.add_parser("building", help="height, storeys or building value of a building")
    fe_b.add_argument("map_id")
    fe_b.add_argument("building_id")
    fe_b.add_argument("--height-m", type=float)
    fe_b.add_argument("--levels", type=float)
    fe_b.add_argument(
        "--building", help="a building value: house, retail, bigbox, plaza, hospital, ..."
    )
    fe_b.add_argument("--restore", action="append", help="height_m, levels or building")
    fe_b.set_defaults(
        handler=_call(
            "edit_building", ("map_id", "building_id", "height_m", "levels", "building", "restore")
        )
    )
    fe_rb = fe_c.add_parser("remove-building", help="leave a building out")
    fe_rb.add_argument("map_id")
    fe_rb.add_argument("building_id")
    fe_rb.set_defaults(handler=_call("remove_building", ("map_id", "building_id")))
    fe_m = fe_c.add_parser(
        "building-model",
        help="draw your own model (.glb, empties named door... mark doors) in a building's place",
    )
    fe_m.add_argument("map_id")
    fe_m.add_argument("building_id")
    fe_m.add_argument("file", nargs="?", help="the .glb file; leave out to restore")
    fe_m.set_defaults(handler=_call("set_building_model", ("map_id", "building_id", "file")))
    fe_g = fe_c.add_parser(
        "ground-model",
        help="write the built ground inside a box, or round a building, as a .glb, to make "
        "models that fit it",
    )
    fe_g.add_argument("map_id")
    fe_g.add_argument(
        "args",
        nargs="+",
        metavar="WEST SOUTH EAST NORTH FILE",
        help="the box and the .glb file; with --building only the file",
    )
    fe_g.add_argument("--building", help="the building id: the box is its outline and a margin")
    fe_g.add_argument("--margin", type=float, help="metres round the building (default 60)")
    fe_g.set_defaults(handler=_ground_model)
    fe_k = fe_c.add_parser(
        "check-model",
        help="test a .glb against the built map: fit, doors, how it stands on the ground",
    )
    fe_k.add_argument("map_id")
    fe_k.add_argument("building_id")
    fe_k.add_argument("file")
    fe_k.set_defaults(handler=_call("check_building_model", ("map_id", "building_id", "file")))
    fe_l = fe_c.add_parser("models", help="the buildings with your own model and their last build")
    fe_l.add_argument("map_id")
    fe_l.set_defaults(handler=_call("list_building_models", ("map_id",)))
    fe_r = fe_c.add_parser("road", help="lanes, width, bridge, tunnel, layer or deck of a road")
    fe_r.add_argument("map_id")
    fe_r.add_argument("edge_id")
    fe_r.add_argument("--lanes-forward", type=int)
    fe_r.add_argument("--lanes-backward", type=int)
    fe_r.add_argument("--width-m", type=float)
    fe_r.add_argument("--layer", type=int)
    fe_r.add_argument("--deck", choices=("auto", "keep", "ground"))
    fe_r.set_defaults(
        handler=_call(
            "edit_road",
            ("map_id", "edge_id", "lanes_forward", "lanes_backward", "width_m", "layer", "deck"),
        )
    )
    fe_rr = fe_c.add_parser("remove-road", help="leave a road edge out")
    fe_rr.add_argument("map_id")
    fe_rr.add_argument("edge_id")
    fe_rr.set_defaults(handler=_call("remove_road", ("map_id", "edge_id")))

    fe_bs = fe_c.add_parser("buildings", help="the same change on many buildings (ids or polygon)")
    fe_bs.add_argument("map_id")
    fe_bs.add_argument("--id", action="append", dest="building_ids", help="a building id")
    fe_bs.add_argument("--polygon", type=_json_list, help="[[x, y], ...] in map metres")
    for flag in ("--height-m", "--levels"):
        fe_bs.add_argument(flag, type=float)
    for flag in ("--building", "--facade", "--roof"):
        fe_bs.add_argument(flag)
    fe_bs.add_argument("--shopfront", choices=("on", "off"))
    fe_bs.set_defaults(
        handler=_call(
            "edit_buildings",
            (
                "map_id",
                "building_ids",
                "polygon",
                "height_m",
                "levels",
                "building",
                "facade",
                "roof",
                "shopfront",
            ),
        )
    )
    fe_lk = fe_c.add_parser("looks", help="the wall sets and roof looks of the map's preset")
    fe_lk.add_argument("map_id")
    fe_lk.set_defaults(handler=_call("list_building_looks", ("map_id",)))
    fe_p = fe_c.add_parser("remove-prop", help="take one street prop or tree away by id")
    fe_p.add_argument("map_id")
    fe_p.add_argument("prop_id")
    fe_p.set_defaults(handler=_call("remove_prop", ("map_id", "prop_id")))
    fe_k = fe_c.add_parser("remove-kit", help="take one kit item away by id")
    fe_k.add_argument("map_id")
    fe_k.add_argument("kit_id")
    fe_k.set_defaults(handler=_call("remove_kit_item", ("map_id", "kit_id")))

    sg = commands.add_parser("signs", help="a map's name boards")
    sg_c = sg.add_subparsers(title="sign commands", metavar="<action>", required=True)
    sg_l = sg_c.add_parser("list", help="the boards of the last build and the edits since")
    sg_l.add_argument("map_id")
    sg_l.set_defaults(handler=_call("list_name_signs", ("map_id",)))
    sg_e = sg_c.add_parser("edit", help="change a board's text, size or place")
    sg_e.add_argument("map_id")
    sg_e.add_argument("sign_id")
    sg_e.add_argument("--text")
    sg_e.add_argument("--size", choices=("normal", "big"))
    sg_e.add_argument("--along-m", type=float)
    sg_e.add_argument("--height-m", type=float)
    sg_e.add_argument("--restore", action="append")
    sg_e.set_defaults(
        handler=_call(
            "edit_name_sign",
            ("map_id", "sign_id", "text", "size", "along_m", "height_m", "restore"),
        )
    )
    sg_a = sg_c.add_parser("add", help="a board on a building that got none")
    sg_a.add_argument("map_id")
    sg_a.add_argument("building_id")
    sg_a.add_argument("text")
    sg_a.add_argument("--kind", default="shop")
    sg_a.set_defaults(handler=_call("add_name_sign", ("map_id", "building_id", "text", "kind")))
    sg_r = sg_c.add_parser("remove", help="take a board away")
    sg_r.add_argument("map_id")
    sg_r.add_argument("sign_id")
    sg_r.set_defaults(handler=_call("remove_name_sign", ("map_id", "sign_id")))

    story = commands.add_parser("story", help="a map's story places, contacts and missions")
    st = story.add_subparsers(title="story commands", metavar="<action>", required=True)
    st_scan = st.add_parser("scan", help="find story places by rule and make the contacts")
    st_scan.add_argument("map_id")
    st_scan.add_argument("--allow-network", action="store_true")
    st_scan.set_defaults(handler=_call("scan_story_places", ("map_id", "allow_network")))
    st_places = st.add_parser("places", help="the map's story places")
    st_places.add_argument("map_id")
    st_places.set_defaults(handler=_call("list_story_places", ("map_id",)))
    st_tscan = st.add_parser("terrain-scan", help="find the map's story terrain features")
    st_tscan.add_argument("map_id")
    st_tscan.set_defaults(handler=_call("scan_story_terrain", ("map_id",)))
    st_terrain = st.add_parser("terrain", help="the map's story terrain features")
    st_terrain.add_argument("map_id")
    st_terrain.add_argument("--kind")
    st_terrain.add_argument("--points", action="store_true", help="give the long point lists")
    st_terrain.set_defaults(handler=_call("list_story_terrain", ("map_id", "kind", "points")))
    st_contacts = st.add_parser("contacts", help="the map's contacts")
    st_contacts.add_argument("map_id")
    st_contacts.set_defaults(handler=_call("list_contacts", ("map_id",)))
    st_contact = st.add_parser("contact", help="change a contact's name, role, model or place")
    st_contact.add_argument("map_id")
    st_contact.add_argument("contact_id")
    st_contact.add_argument("--name")
    st_contact.add_argument("--role")
    st_contact.add_argument("--model", type=int)
    st_contact.add_argument("--place")
    st_contact.set_defaults(
        handler=_call("edit_contact", ("map_id", "contact_id", "name", "role", "model", "place"))
    )
    st_list = st.add_parser("missions", help="the map's own missions")
    st_list.add_argument("map_id")
    st_list.set_defaults(handler=_call("list_missions", ("map_id",)))
    for verb, fn, help_text in (
        ("check", "validate_mission", "check a mission document (JSON file) without saving it"),
        ("add", "add_mission", "add a mission document (JSON file)"),
        ("dry-run", "compile_mission_dry_run", "compile a mission document (JSON file)"),
    ):
        cmd = st.add_parser(verb, help=help_text)
        cmd.add_argument("map_id")
        cmd.add_argument("document", type=_json_file, help="path of a JSON mission document")
        cmd.set_defaults(handler=_call(fn, ("map_id", "document")))
    st_edit = st.add_parser("edit", help="change fields of a mission (JSON file of fields)")
    st_edit.add_argument("map_id")
    st_edit.add_argument("mission_id")
    st_edit.add_argument("changes", type=_json_file, help="path of a JSON object of fields")
    st_edit.set_defaults(handler=_call("edit_mission", ("map_id", "mission_id", "changes")))
    st_remove = st.add_parser("remove", help="remove a mission")
    st_remove.add_argument("map_id")
    st_remove.add_argument("mission_id")
    st_remove.set_defaults(handler=_call("remove_mission", ("map_id", "mission_id")))
    st_gen = st.add_parser("generate", help="generate the map's story (a chain of missions)")
    st_gen.add_argument("map_id")
    st_gen.add_argument("--size", choices=("short", "medium", "long"), default="medium")
    st_gen.add_argument("--start", type=float, nargs=2, metavar=("X", "Y"))
    st_gen.add_argument("--number", type=int, help="story number (kept with the map)")
    st_gen.set_defaults(handler=_call("generate_story", ("map_id", "size", "start", "number")))
    st_new = st.add_parser("different", help="make a different story (the next story number)")
    st_new.add_argument("map_id")
    st_new.add_argument("--size", choices=("short", "medium", "long"))
    st_new.set_defaults(handler=_call("make_different_story", ("map_id", "size")))
    st_remake = st.add_parser(
        "remake", help="make one mission again (another place, kind or contact)"
    )
    st_remake.add_argument("map_id")
    st_remake.add_argument("mission_id")
    st_remake.add_argument("--what", choices=("place", "kind", "contact"), default="kind")
    st_remake.set_defaults(handler=_call("remake_mission", ("map_id", "mission_id", "what")))
    st_move = st.add_parser("move", help="move a mission one step earlier or later in the chain")
    st_move.add_argument("map_id")
    st_move.add_argument("mission_id")
    st_move.add_argument("direction", choices=("earlier", "later"))
    st_move.set_defaults(handler=_call("move_mission", ("map_id", "mission_id", "direction")))
    st_chain = st.add_parser("chain", help="the map's story in chain order, generated and hand")
    st_chain.add_argument("map_id")
    st_chain.set_defaults(handler=_call("list_story", ("map_id",)))
    st_clear = st.add_parser("clear", help="remove the generated story (hand missions stay)")
    st_clear.add_argument("map_id")
    st_clear.set_defaults(handler=_call("clear_story", ("map_id",)))

    gang = commands.add_parser("gangs", help="gang territory: the gangs and each zone's holder")
    gg_c = gang.add_subparsers(title="gang commands", metavar="<action>", required=True)
    gg_list = gg_c.add_parser("list", help="the stock gang slots and the default rule")
    gg_list.set_defaults(handler=_call("list_gangs", ()))
    gg_zones = gg_c.add_parser("zones", help="every zone box with its gang and strength")
    gg_zones.add_argument("map_id")
    gg_zones.set_defaults(handler=_call("list_gang_zones", ("map_id",)))
    gg_set = gg_c.add_parser("set", help="give a zone box or a district to a gang (or none)")
    gg_set.add_argument("map_id")
    gg_set.add_argument("zone", help="a zone id or a district id from 'gangs zones'")
    gg_set.add_argument("gang", help="a gang key from 'gangs list', or none")
    gg_set.add_argument("--strength", type=int)
    gg_set.set_defaults(handler=_call("set_zone_gang", ("map_id", "zone", "gang", "strength")))
    gg_clear = gg_c.add_parser("clear", help="return a zone box or a district to the rule")
    gg_clear.add_argument("map_id")
    gg_clear.add_argument("zone")
    gg_clear.set_defaults(handler=_call("clear_zone_gang", ("map_id", "zone")))

    world = commands.add_parser("worldmap", help="the map picture and what sits on it")
    w_commands = world.add_subparsers(title="worldmap commands", metavar="<action>", required=True)
    w_pic = w_commands.add_parser("picture", help="draw (or reuse) the map picture, print its path")
    w_pic.add_argument("map_id")
    w_pic.add_argument("--size", type=int, choices=(512, 1024, 2048), default=1024)
    w_pic.set_defaults(handler=_worldmap_picture)
    w_marks = w_commands.add_parser("markers", help="marker layers: service spots, places, ...")
    w_marks.add_argument("map_id")
    w_marks.add_argument(
        "--layer", action="append", dest="layers", help="only this layer (repeatable)"
    )
    w_marks.set_defaults(handler=_worldmap_markers)

    mcp = commands.add_parser("mcp", help="run the MCP server over stdio")
    mcp.add_argument("--read-only", action="store_true", help="expose only read-only tools")
    mcp.set_defaults(handler=_mcp)

    serve = commands.add_parser("serve", help="run the JSON-RPC WebSocket server (sidecar mode)")
    serve.add_argument("--port", type=int, default=0, help="port, 0 picks a free one (default)")
    serve.add_argument(
        "--exit-with-parent", action="store_true", help="stop when stdin is closed by the parent"
    )
    serve.set_defaults(handler=_serve)
    return parser


def _json_list(text: str) -> list[Any]:
    """A JSON list given inline (a polygon of [x, y] points)."""
    try:
        value = json.loads(text)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"not JSON: {exc}") from None
    if not isinstance(value, list):
        raise argparse.ArgumentTypeError("expected a JSON list")
    return value


def _json_file(text: str) -> dict[str, Any]:
    """A JSON object read from a file path (a mission document)."""
    try:
        value = json.loads(Path(text).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise argparse.ArgumentTypeError(f"cannot read a JSON object from {text}: {exc}") from None
    if not isinstance(value, dict):
        raise argparse.ArgumentTypeError(f"{text} does not hold a JSON object")
    return value


def _mix_arg(text: str) -> dict[str, float]:
    """``sunny=60,cloudy=25`` as a weather mix."""
    out: dict[str, float] = {}
    for part in text.split(","):
        key, sep, value = part.partition("=")
        if not sep:
            raise argparse.ArgumentTypeError(f"expected kind=share, found {part!r}")
        try:
            out[key.strip()] = float(value)
        except ValueError:
            raise argparse.ArgumentTypeError(f"{value!r} is not a number") from None
    return out


def _call(name: str, params: tuple[str, ...]) -> Any:
    """A handler that passes the named parsed arguments to one engine function."""

    def handler(ctx: EngineContext, args: argparse.Namespace) -> int:
        given = vars(args)
        arguments = {p: given[p] for p in params if given.get(p) is not None}
        _print_json(REGISTRY.call(_with_progress(ctx), name, arguments))
        return EXIT_OK

    return handler


def _ground_model(ctx: EngineContext, args: argparse.Namespace) -> int:
    """``edit ground-model``: the box and file, or the file and ``--building``."""
    arguments: dict[str, Any] = {"map_id": args.map_id}
    if args.building is not None:
        if len(args.args) != 1:
            print("saearth: with --building give only the .glb file", file=sys.stderr)
            return EXIT_ERROR
        arguments["building_id"] = args.building
        if args.margin is not None:
            arguments["margin_m"] = args.margin
    else:
        if len(args.args) != 5:
            print("saearth: give west south east north and the .glb file", file=sys.stderr)
            return EXIT_ERROR
        try:
            box = [float(v) for v in args.args[:4]]
        except ValueError:
            print("saearth: west, south, east and north are numbers", file=sys.stderr)
            return EXIT_ERROR
        arguments.update(zip(("west", "south", "east", "north"), box, strict=True))
    arguments["file"] = args.args[-1]
    _print_json(REGISTRY.call(_with_progress(ctx), "export_ground_model", arguments))
    return EXIT_OK


def _with_progress(ctx: EngineContext) -> EngineContext:
    def show(fraction: float, message: str) -> None:
        print(f"[{fraction * 100:5.1f}%] {message}", file=sys.stderr, flush=True)

    return ctx.with_progress(show)


def _not_implemented(name: str) -> Any:
    def handler(ctx: EngineContext, args: argparse.Namespace) -> int:
        del ctx, args
        print(f"saearth: {name} is not implemented yet", file=sys.stderr)
        return EXIT_NOT_IMPLEMENTED

    return handler


def _maps_list(ctx: EngineContext, args: argparse.Namespace) -> int:
    del args
    _print_json(REGISTRY.call(ctx, "list_maps"))
    return EXIT_OK


def _maps_delete(ctx: EngineContext, args: argparse.Namespace) -> int:
    if not args.yes:
        entry = REGISTRY.call(ctx, "open_map", {"map_id": args.map_id})
        print(
            f"saearth: this deletes the map {entry['recipe']['name']!r} ({entry['path']}) "
            "with its hand edits and cannot be undone; add --yes to do it",
            file=sys.stderr,
        )
        return EXIT_ERROR
    _print_json(REGISTRY.call(ctx, "delete_map", {"map_id": args.map_id}))
    return EXIT_OK


def _maps_create(ctx: EngineContext, args: argparse.Namespace) -> int:
    recipe = Recipe.load(args.recipe)
    result = REGISTRY.call(
        ctx,
        "create_map",
        {
            "name": recipe.name,
            "lat": recipe.center[0],
            "lon": recipe.center[1],
            "core_km": recipe.core_km,
            "ring_km": recipe.ring_km,
        },
    )
    _print_json(result)
    return EXIT_OK


def _findings_list(ctx: EngineContext, args: argparse.Namespace) -> int:
    arguments: dict[str, Any] = {
        "map_id": args.map_id,
        "include_reviewed": args.all,
        "limit": args.limit,
        "offset": args.offset,
    }
    if args.kind:
        arguments["kind"] = args.kind
    if args.severity:
        arguments["severity"] = args.severity
    _print_json(REGISTRY.call(ctx, "list_findings", arguments))
    return EXIT_OK


def _findings_show(ctx: EngineContext, args: argparse.Namespace) -> int:
    _print_json(
        REGISTRY.call(ctx, "get_finding", {"map_id": args.map_id, "finding_id": args.finding_id})
    )
    return EXIT_OK


def _findings_review(ctx: EngineContext, args: argparse.Namespace) -> int:
    _print_json(
        REGISTRY.call(
            ctx,
            "review_finding",
            {
                "map_id": args.map_id,
                "finding_id": args.finding_id,
                "reviewed": not args.undo,
                "note": args.note,
            },
        )
    )
    return EXIT_OK


def _findings_fix(ctx: EngineContext, args: argparse.Namespace) -> int:
    _print_json(
        REGISTRY.call(
            ctx,
            "apply_finding_fix",
            {"map_id": args.map_id, "finding_id": args.finding_id, "fix": args.fix},
        )
    )
    return EXIT_OK


def _services_kinds(ctx: EngineContext, args: argparse.Namespace) -> int:
    del args
    _print_json(REGISTRY.call(ctx, "list_services"))
    return EXIT_OK


def _services_scan(ctx: EngineContext, args: argparse.Namespace) -> int:
    arguments = {
        "map_id": args.map_id,
        "overture_places": not args.no_overture,
        "allow_network": args.network,
    }
    _print_json(REGISTRY.call(ctx, "scan_service_spots", arguments))
    return EXIT_OK


def _services_candidates(ctx: EngineContext, args: argparse.Namespace) -> int:
    arguments: dict[str, Any] = {"map_id": args.map_id, "limit": args.limit, "offset": args.offset}
    if args.service:
        arguments["service"] = args.service
    if args.match:
        arguments["match"] = args.match
    _print_json(REGISTRY.call(ctx, "list_service_candidates", arguments))
    return EXIT_OK


def _services_selection(ctx: EngineContext, args: argparse.Namespace) -> int:
    arguments: dict[str, Any] = {"map_id": args.map_id}
    if args.service:
        arguments["service"] = args.service
    _print_json(REGISTRY.call(ctx, "get_service_selection", arguments))
    return EXIT_OK


def _services_choose(ctx: EngineContext, args: argparse.Namespace) -> int:
    arguments = {
        "map_id": args.map_id,
        "candidate_id": args.candidate_id,
        "chosen": not args.reject,
    }
    if args.variant:
        arguments["variant"] = args.variant
    _print_json(REGISTRY.call(ctx, "choose_service_spot", arguments))
    return EXIT_OK


def _services_move(ctx: EngineContext, args: argparse.Namespace) -> int:
    arguments: dict[str, Any] = {"map_id": args.map_id, "candidate_id": args.candidate_id}
    if args.x is not None:
        arguments["x"] = args.x
    if args.y is not None:
        arguments["y"] = args.y
    if args.heading is not None:
        arguments["heading_deg"] = args.heading
    _print_json(REGISTRY.call(ctx, "move_service_spot", arguments))
    return EXIT_OK


def _services_add(ctx: EngineContext, args: argparse.Namespace) -> int:
    arguments: dict[str, Any] = {
        "map_id": args.map_id,
        "service": args.service,
        "x": args.x,
        "y": args.y,
        "note": args.note,
    }
    if args.heading is not None:
        arguments["heading_deg"] = args.heading
    if args.variant:
        arguments["variant"] = args.variant
    _print_json(REGISTRY.call(ctx, "add_service_spot", arguments))
    return EXIT_OK


_PICKUP_ARGS = {
    "map_id": "map_id",
    "kind": "kind",
    "family": "family",
    "limit": "limit",
    "offset": "offset",
    "candidate_id": "candidate_id",
    "x": "x",
    "y": "y",
    "heading": "heading_deg",
    "note": "note",
    "spot_id": "spot_id",
}


def _pickups_call(name: str) -> Any:
    """A handler that passes the parsed arguments to one pickup function by name."""

    def handler(ctx: EngineContext, args: argparse.Namespace) -> int:
        given = vars(args)
        arguments: dict[str, Any] = {
            target: given[source]
            for source, target in _PICKUP_ARGS.items()
            if given.get(source) is not None and given.get(source) != ""
        }
        if name == "choose_pickup_spot":
            arguments["chosen"] = not given["reject"]
        if name == "scan_pickup_spots":
            arguments["overture_places"] = not given["no_overture"]
        _print_json(REGISTRY.call(ctx, name, arguments))
        return EXIT_OK

    return handler


def _services_clear(ctx: EngineContext, args: argparse.Namespace) -> int:
    arguments = {"map_id": args.map_id, "spot_id": args.spot_id}
    _print_json(REGISTRY.call(ctx, "clear_service_choice", arguments))
    return EXIT_OK


def _worldmap_picture(ctx: EngineContext, args: argparse.Namespace) -> int:
    _print_json(REGISTRY.call(ctx, "get_world_map", {"map_id": args.map_id, "size": args.size}))
    return EXIT_OK


def _worldmap_markers(ctx: EngineContext, args: argparse.Namespace) -> int:
    arguments: dict[str, Any] = {"map_id": args.map_id}
    if args.layers:
        arguments["layers"] = args.layers
    _print_json(REGISTRY.call(ctx, "list_map_markers", arguments))
    return EXIT_OK


def _mcp(ctx: EngineContext, args: argparse.Namespace) -> int:
    from saearth.mcp.server import run_stdio

    run_stdio(replace(ctx, client="mcp"), read_only=args.read_only)
    return EXIT_OK


def _serve(ctx: EngineContext, args: argparse.Namespace) -> int:
    from saearth.rpc.server import run

    token = os.environ.get(ENV_RPC_TOKEN) or None
    with contextlib.suppress(KeyboardInterrupt):
        asyncio.run(
            run(
                replace(ctx, client="ui"),
                port=args.port,
                token=token,
                exit_with_parent=args.exit_with_parent,
            )
        )
    return EXIT_OK


def _print_json(value: Any) -> None:
    """Print a result as JSON in UTF-8, whatever the console's own encoding: map names
    are in any script, and a piped Windows console would otherwise fail on them."""
    text = json.dumps(value, indent=2, ensure_ascii=False) + "\n"
    out = getattr(sys.stdout, "buffer", None)
    if out is None:
        sys.stdout.write(text)
        return
    sys.stdout.flush()
    out.write(text.encode("utf-8"))
    out.flush()
