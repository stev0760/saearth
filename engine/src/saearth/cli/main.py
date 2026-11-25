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
        config = replace(config, library=args.library)
    ctx = EngineContext(config, client="cli")
    try:
        return int(args.handler(ctx, args))
    except (EngineError, RecipeError) as exc:
        print(f"saearth: error: {exc}", file=sys.stderr)
        return EXIT_ERROR


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="saearth", description="Turn a real-world area into a sandbox map."
    )
    parser.add_argument("--version", action="version", version=f"saearth {__version__}")
    parser.add_argument(
        "--library", type=Path, help="library folder (default: SAEARTH_LIBRARY or per-user data)"
    )
    commands = parser.add_subparsers(title="commands", metavar="<command>")

    analyze = commands.add_parser("analyze", help="measure how well an area suits a map")
    analyze.add_argument("recipe", type=Path, help="recipe file")
    analyze.set_defaults(handler=_not_implemented("analyze"))

    build = commands.add_parser("build", help="build a map folder from a recipe")
    build.add_argument("recipe", type=Path, help="recipe file")
    build.set_defaults(handler=_not_implemented("build"))

    maps = commands.add_parser("maps", help="list or create maps in the library")
    maps_commands = maps.add_subparsers(title="map commands", metavar="<action>", required=True)
    maps_list = maps_commands.add_parser("list", help="list maps")
    maps_list.set_defaults(handler=_maps_list)
    maps_create = maps_commands.add_parser("create", help="create a map from a recipe file")
    maps_create.add_argument("recipe", type=Path, help="recipe file")
    maps_create.set_defaults(handler=_maps_create)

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
    s_add.set_defaults(handler=_services_add)
    s_clear = s_commands.add_parser("clear", help="take back a hand choice")
    s_clear.add_argument("map_id")
    s_clear.add_argument("spot_id")
    s_clear.set_defaults(handler=_services_clear)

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
    _print_json(REGISTRY.call(ctx, "add_service_spot", arguments))
    return EXIT_OK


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
    print(json.dumps(value, indent=2, ensure_ascii=False))
