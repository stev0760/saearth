"""How an AI assistant connects to this engine (MCP), for the app to show.

Nothing is switched on here: an assistant program starts ``saearth mcp`` itself and
talks to it over standard input and output. This module only describes that command,
the settings a fresh engine process would not find by itself, and what the tools are.
"""

from __future__ import annotations

import json
import os
from typing import Any

from saearth import _platform
from saearth.api.registry import REGISTRY, EngineContext, engine_function
from saearth.config import ENV_LIBRARY, ENV_SA_INSTALL, ENV_SETTINGS, ENV_WORK_COPY
from saearth.mcp.toolnames import TOOL_NAMES
from saearth.settings import resolve

SERVER_NAME = "sandbox-earth"

_GROUPS = (
    ("Maps in the library", ("maps", "areas", "catalog")),
    ("Place search and map data", ("mapdata",)),
    ("The map picture and what is on it", ("worldmap", "markers", "pins")),
    ("Shops, services and safe houses", ("services", "houses")),
    ("Pickups, collectibles and stunt jumps", ("pickups",)),
    ("Buildings, roads, signs and props", ("mapedits", "polish", "groundmodel")),
    ("Story, contacts and missions", ("story", "storygen", "storyplaces", "storyterrain")),
    ("Gang districts", ("gangs",)),
    ("Money: rewards, income and paid work", ("economy",)),
    ("Weather", ("weather",)),
    ("Places the build flagged", ("findings",)),
    ("Gameplay: Story, Free Roam or Custom", ("gameplay",)),
    ("Build, install and switch maps", ("build",)),
    ("Game setup", ("setup",)),
)
_OTHER = "Other"


def _group_of(module: str) -> str:
    short = module.rsplit(".", 1)[-1]
    return next((title for title, modules in _GROUPS if short in modules), _OTHER)


def _first_sentence(text: str) -> str:
    flat = " ".join(text.split())
    end = flat.find(". ")
    return flat if end < 0 else flat[: end + 1]


def _quote(value: str) -> str:
    return f'"{value}"' if (" " in value or not value) else value


def _env(ctx: EngineContext) -> dict[str, str]:
    """What a fresh engine process would not find by itself: paths this engine took
    from its environment instead of the per-user defaults and the settings file."""
    env: dict[str, str] = {}
    config = ctx.config
    # A folder chosen in the app is in the settings file, which a fresh engine reads.
    if config.library_fixed and config.library != _platform.default_library_dir(os.environ):
        env[ENV_LIBRARY] = str(config.library.resolve())
    default_settings = _platform.default_settings_path(os.environ)
    if config.settings_path is not None and config.settings_path != default_settings:
        env[ENV_SETTINGS] = str(config.settings_path.resolve())
    paths = resolve(config)
    if paths.work_copy is not None and paths.work_copy_source == "environment":
        env[ENV_WORK_COPY] = str(paths.work_copy.resolve())
    if paths.game_folder is not None and paths.game_folder_source == "environment":
        env[ENV_SA_INSTALL] = str(paths.game_folder.resolve())
    return env


@engine_function(read_only=True)
def describe_assistant_access(ctx: EngineContext, read_only: bool = False) -> dict[str, Any]:
    """How to connect an AI assistant to this engine through MCP: the command that
    starts the engine as an MCP server, the environment it needs, ready-made text for
    an assistant's settings (the common ``mcpServers`` JSON and a Claude Code command
    line), and the tools it offers, grouped, each marked when it changes things.
    ``read_only``: describe the variant that offers only tools that change nothing.
    Also lists the engine functions that are not offered to assistants."""
    start = _platform.engine_command()
    command, args = start[0], [*start[1:], "mcp"]
    if read_only:
        args.append("--read-only")
    env = _env(ctx)

    server: dict[str, Any] = {"command": command, "args": args}
    if env:
        server["env"] = env
    config_json = json.dumps({"mcpServers": {SERVER_NAME: server}}, indent=2)
    line = ["claude", "mcp", "add", SERVER_NAME, "-s", "user"]
    for key in sorted(env):
        line += ["-e", _quote(f"{key}={env[key]}")]
    line += ["--", _quote(command), *(_quote(a) for a in args)]

    groups: dict[str, list[dict[str, Any]]] = {}
    for name in TOOL_NAMES:
        function = REGISTRY.get(name)
        if read_only and not function.read_only:
            continue
        groups.setdefault(_group_of(function.fn.__module__), []).append(
            {
                "name": name,
                "about": _first_sentence(function.description),
                "changes_things": not function.read_only,
            }
        )
    order = [title for title, _ in _GROUPS] + [_OTHER]
    tools = [{"title": t, "tools": groups[t]} for t in order if t in groups]
    exposed = set(TOOL_NAMES)
    return {
        "server_name": SERVER_NAME,
        "read_only": read_only,
        "command": command,
        "args": args,
        "env": env,
        "snippets": {"json": config_json, "claude_code": " ".join(line)},
        "tool_count": sum(len(g["tools"]) for g in tools),
        "tools": tools,
        "not_available": sorted(n for n in REGISTRY.names() if n not in exposed),
    }
