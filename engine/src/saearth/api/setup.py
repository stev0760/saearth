"""First-run setup functions: find and check the game folder, make the work copy and
put in what it needs, and report the state of each step in plain words.

The game folder is only read (rule 2). Everything that writes goes into the work copy,
and only into a folder with the work-copy marker. The choices are kept in the per-user
settings file (``saearth.settings``); an environment variable wins over them.
"""

from __future__ import annotations

import hashlib
import os
from pathlib import Path
from typing import Any

from saearth import _platform
from saearth.api.registry import (
    INVALID_INPUT,
    NOT_FOUND,
    EngineContext,
    EngineError,
    engine_function,
)
from saearth.settings import Resolved, SettingsError, library_dir, resolve, update
from saearth.setup import addons, baseimg, gameinfo
from saearth.setup import workcopy as wc

MODLOADER_RELEASES = "https://github.com/thelink2012/modloader/releases"
ASI_LOADER_RELEASES = "https://github.com/ThirteenAG/Ultimate-ASI-Loader/releases"

_ENV_NAMES = {
    "game_folder": "SAEARTH_SA_INSTALL",
    "work_copy": "SAEARTH_WORK_COPY",
    "library": "SAEARTH_LIBRARY",
}


def _paths(ctx: EngineContext) -> Resolved:
    return resolve(ctx.config)


def _env() -> dict[str, str]:
    return dict(os.environ)


def _item(
    item_id: str,
    title: str,
    state: str,
    summary: str,
    explanation: str = "",
    *,
    path: str | None = None,
    action: dict[str, Any] | None = None,
    manual: dict[str, Any] | None = None,
    detail: str = "",
    required: bool = True,
) -> dict[str, Any]:
    out: dict[str, Any] = {
        "id": item_id,
        "title": title,
        "state": state,
        "summary": summary,
        "explanation": explanation,
        "required": required,
    }
    if path is not None:
        out["path"] = path
    if action is not None:
        out["action"] = action
    if manual is not None:
        out["manual"] = manual
    if detail:
        out["detail"] = detail
    return out


def _action(
    function: str,
    label: str,
    *,
    needs: str | None = None,
    suggest: str | None = None,
    confirm: str = "",
) -> dict[str, Any]:
    """A step the engine can do: call ``function``; ``needs`` says whether the user
    must first pick a "folder" or a "file-or-folder" (passed as the path parameter)."""
    out: dict[str, Any] = {"function": function, "label": label}
    if needs:
        out["needs"] = needs
    if suggest:
        out["suggest"] = suggest
    if confirm:
        out["confirm"] = confirm
    return out


def _found_download(patterns: tuple[str, ...]) -> str | None:
    """The newest file in the user's Downloads folder whose name matches."""
    folder = _platform.downloads_dir()
    try:
        files = [p for p in folder.iterdir() if p.is_file()]
    except OSError:
        return None
    hits = [p for p in files if any(p.match(pattern) for pattern in patterns)]
    if not hits:
        return None
    return str(max(hits, key=lambda p: (p.stat().st_mtime_ns, p.name)))


def _source_note(source: str, key: str) -> str:
    if source == "environment":
        return f"Set by the environment variable {_ENV_NAMES[key]}, which wins over the app."
    return ""


@engine_function(read_only=True)
def get_setup_status(ctx: EngineContext) -> dict[str, Any]:
    """The first-run checklist: the game folder (found, version, script), the work copy
    and what it needs (ASI loader, ModLoader, base archive, runtime plugin). Each item
    has a state (ok, todo, warning, problem, blocked, info), a plain-language summary
    and explanation, and either an engine function that does the step ("action") or
    the steps the user must take by hand ("manual")."""
    paths = _paths(ctx)
    items: list[dict[str, Any]] = []
    game = paths.game_folder
    game_ok = game is not None and gameinfo.looks_like_game_folder(game)

    # 1. Game folder
    if game is None:
        found = [str(p) for p in _candidates()]
        items.append(
            _item(
                "game_folder",
                "Your San Andreas folder",
                "todo",
                "Not chosen yet."
                if not found
                else "Found on this computer; check it is the right one."
                if len(found) == 1
                else f"Found {len(found)} possible folders on this computer.",
                "The tool builds maps from your own copy of the game (PC, version 1.0 US). "
                "Choose the folder that holds gta_sa.exe.",
                action=_action(
                    "set_game_folder",
                    "Choose game folder",
                    needs="folder",
                    suggest=found[0] if found else None,
                ),
            )
            | {"found": found}
        )
    elif not game_ok:
        items.append(
            _item(
                "game_folder",
                "Your San Andreas folder",
                "problem",
                "This folder does not look like San Andreas.",
                "It has no gta_sa.exe or no models/gta3.img. "
                + _source_note(paths.game_folder_source, "game_folder"),
                path=str(game),
                action=_action("set_game_folder", "Choose another folder", needs="folder"),
            )
        )
    else:
        items.append(
            _item(
                "game_folder",
                "Your San Andreas folder",
                "ok",
                "Found.",
                _source_note(paths.game_folder_source, "game_folder"),
                path=str(game),
                action=_action("set_game_folder", "Change", needs="folder"),
                required=True,
            )
        )

    # 2. Version, 3. script, 4. read-only note
    if game_ok and game is not None:
        version = gameinfo.exe_version(game)
        if version.supported:
            items.append(_item("game_version", "Game version", "ok", f"Version {version.label}."))
        elif version.id == "unknown":
            items.append(
                _item(
                    "game_version",
                    "Game version",
                    "warning",
                    "The game executable was not recognised.",
                    "SAndbox Earth needs the 1.0 US executable. This one does not match any "
                    "version the tool knows, which can also happen with an executable that "
                    "is packed. Maps may not run with it.",
                    detail=f"gta_sa.exe: {version.size} bytes",
                )
            )
        else:
            items.append(
                _item(
                    "game_version",
                    "Game version",
                    "problem",
                    f"This is version {version.label}; the tool needs 1.0 US.",
                    "The runtime plugin and the generated files rely on the memory layout "
                    "of the 1.0 US executable; other versions differ. Choose a game folder "
                    "with the 1.0 US executable.",
                    detail=f"gta_sa.exe: {version.size} bytes, detected {version.id}",
                )
            )
        script = gameinfo.main_scm_check(game)
        if script.state == "stock":
            items.append(
                _item("main_scm", "Game script", "ok", "Unmodified main.scm.", required=False)
            )
        else:
            items.append(
                _item(
                    "main_scm",
                    "Game script",
                    "warning",
                    "main.scm is not the unmodified 1.0 script."
                    if script.state != "missing"
                    else "main.scm is missing.",
                    "Maps still work, but they get no working shops: the shop scripts are "
                    "only connected when the game's own script is the stock one.",
                    detail="; ".join(script.differences),
                    required=False,
                )
            )
        mods = gameinfo.other_mods(game)
        note = (
            " Other add-ons in it will also load in the work copy: " + ", ".join(mods) + "."
            if mods
            else ""
        )
        items.append(
            _item(
                "read_only",
                "Your game stays untouched",
                "info",
                "The game folder is only ever read.",
                "Everything the tool makes goes into a separate copy of the game (the work "
                "copy). Your own install is never changed. Note that the game keeps saved games "
                "and its settings in your Documents folder (GTA San Andreas User Files), "
                "shared by every copy of the game, the work copy included." + note,
                required=False,
            )
        )
    else:
        items.append(
            _item(
                "game_version",
                "Game version",
                "blocked",
                "Checked once the game folder is chosen.",
            )
        )

    # 5. Work copy
    copy = paths.work_copy
    copy_ok = copy is not None and wc.is_work_copy(copy)
    suggested = _platform.default_work_copy_dir(_env())
    if copy is None:
        size_note = ""
        if game_ok and game is not None:
            size, _ = wc.folder_size(game)
            suggested = suggest_work_copy(game, size)
            free = wc.free_bytes(suggested)
            size_note = f" It needs about {size / 1e9:.1f} GB" + (
                f"; {free / 1e9:.1f} GB are free on that drive. Suggested place: {suggested}."
                if free
                else f". Suggested place: {suggested}."
            )
        items.append(
            _item(
                "work_copy",
                "Work copy of the game",
                "todo" if game_ok else "blocked",
                "Not made yet." if game_ok else "Needs the game folder first.",
                "A full copy of your game folder that the tool installs maps into, so your "
                "own install is never changed." + size_note,
                action=_action(
                    "create_work_copy",
                    "Make the work copy",
                    needs="folder",
                    suggest=str(suggested),
                    confirm="This copies the whole game folder. It can take several minutes.",
                )
                if game_ok
                else None,
            )
            | {"alternative": _action("set_work_copy", "Use an existing work copy", needs="folder")}
        )
    elif not copy_ok:
        items.append(
            _item(
                "work_copy",
                "Work copy of the game",
                "problem",
                "No work copy at this place.",
                "The folder is missing or was not made by this tool (it has no "
                f"{wc.MARKER} file). " + _source_note(paths.work_copy_source, "work_copy"),
                path=str(copy),
                action=_action("set_work_copy", "Choose another work copy", needs="folder"),
            )
        )
    else:
        items.append(
            _item(
                "work_copy",
                "Work copy of the game",
                "ok",
                "Ready.",
                _source_note(paths.work_copy_source, "work_copy"),
                path=str(copy),
            )
        )

    items += _work_copy_items(ctx, game if game_ok else None, copy if copy_ok else None)
    items.append(_library_item(ctx))

    required = [i for i in items if i["required"]]
    ready = all(i["state"] in ("ok", "warning", "info") for i in required)
    return {
        "items": items,
        "ready_to_build": ready,
        "library": str(ctx.library.root),
        "settings_file": str(ctx.config.settings_path) if ctx.config.settings_path else None,
        "game_runs_here": _platform.game_can_run_natively(),
        "place_search_online": paths.place_search_online,
    }


def _work_copy_items(
    ctx: EngineContext, game: Path | None, copy: Path | None
) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    if copy is None:
        for item_id, title in (
            ("asi_loader", "ASI loader"),
            ("modloader", "ModLoader"),
            ("base_archive", "Base archive"),
            ("plugin", "Runtime plugin"),
            ("silentpatch", "SilentPatch (recommended)"),
        ):
            items.append(_item(item_id, title, "blocked", "Needs the work copy first."))
        return items

    loader = gameinfo.asi_loader(copy)
    if loader is not None:
        label = (
            "An ASI loader (vorbisFile.dll with vorbisHooked.dll, the kind Silent's ASI Loader is)"
            if loader == "silent"
            else "An ASI loader (dinput8.dll, the kind Ultimate ASI Loader is)"
        )
        items.append(_item("asi_loader", "ASI loader", "ok", f"{label} is installed."))
    else:
        zip_found = _found_download(("*ASI*Loader*.zip", "*asi*loader*.zip", "*ASI*.zip"))
        items.append(
            _item(
                "asi_loader",
                "ASI loader",
                "todo",
                "No ASI loader in the work copy.",
                "The game needs an ASI loader to load add-ons such as ModLoader and the "
                "tool's runtime plugin. The tool can download Ultimate ASI Loader for you, "
                "or you can install a loader you downloaded yourself.",
                manual={
                    "steps": [
                        "Download Ultimate ASI Loader (the 32-bit .zip, not x64) from its "
                        "releases page, or Silent's ASI Loader.",
                        "Come back here and choose the downloaded .zip file.",
                    ],
                    "links": [
                        {"label": "Ultimate ASI Loader releases", "url": ASI_LOADER_RELEASES}
                    ],
                },
                action=_action(
                    "install_asi_loader",
                    "Install from a file",
                    needs="file-or-folder",
                    suggest=zip_found,
                ),
            )
            | {"download": _download_offer(ctx, "asi_loader")}
        )

    if wc.has_modloader(copy):
        items.append(_item("modloader", "ModLoader", "ok", "Installed."))
    else:
        zip_found = _found_download(("modloader*.zip", "ModLoader*.zip"))
        items.append(
            _item(
                "modloader",
                "ModLoader",
                "todo",
                "Not installed in the work copy.",
                "Each map is one ModLoader folder, so maps can be swapped without touching "
                "game files. The tool can download it for you, or you can install a copy "
                "you downloaded yourself.",
                manual={
                    "steps": [
                        "Download a ModLoader release (the modloader .zip file).",
                        "Come back here and choose the downloaded .zip file.",
                    ],
                    "links": [{"label": "ModLoader releases", "url": MODLOADER_RELEASES}],
                },
                action=_action(
                    "install_modloader",
                    "Install from a file",
                    needs="file-or-folder",
                    suggest=zip_found,
                ),
            )
            | {"download": _download_offer(ctx, "modloader")}
        )

    base = baseimg.status(game, copy)
    explain = (
        "A slimmer copy of your game's main model archive without the stock city, so a "
        "map has room for its own models. Made from your own game files."
    )
    if base in ("current", "present"):
        items.append(_item("base_archive", "Base archive", "ok", "Made.", explain))
    elif game is None:
        items.append(
            _item("base_archive", "Base archive", "blocked", "Needs the game folder.", explain)
        )
    elif not wc.has_modloader(copy):
        items.append(
            _item("base_archive", "Base archive", "blocked", "Needs ModLoader first.", explain)
        )
    else:
        items.append(
            _item(
                "base_archive",
                "Base archive",
                "todo" if base == "missing" else "warning",
                "Not made yet." if base == "missing" else "Your game's archive changed since.",
                explain + " Takes about a minute.",
                action=_action("build_base_archive", "Make it"),
            )
        )

    plugin = wc.bundled_plugin(ctx.config.plugin_asi)
    installed = copy / wc.PLUGIN_ASI
    explain = (
        "The tool's own add-on for the game: it applies the map's settings at run time "
        "and writes a crash log that helps find problems."
    )
    if installed.is_file():
        if plugin is not None and wc.file_digest(plugin) != wc.file_digest(installed):
            items.append(
                _item(
                    "plugin",
                    "Runtime plugin",
                    "warning",
                    "Installed, but a different version comes with this app.",
                    explain,
                    action=_action("install_runtime_plugin", "Update it"),
                )
            )
        else:
            items.append(_item("plugin", "Runtime plugin", "ok", "Installed.", explain))
    elif plugin is not None:
        items.append(
            _item(
                "plugin",
                "Runtime plugin",
                "todo",
                "Not installed in the work copy.",
                explain,
                action=_action("install_runtime_plugin", "Install it"),
            )
        )
    else:
        items.append(
            _item(
                "plugin",
                "Runtime plugin",
                "problem",
                "Not included in this copy of the app.",
                explain + " This copy of the app has no built plugin to install.",
                manual={
                    "steps": [
                        "For developers: build and install it with "
                        "python tools/dev.py plugin --install (Windows, Visual Studio).",
                    ],
                    "links": [],
                },
            )
        )
    items.append(_silentpatch_item(ctx, copy, loader is not None))
    return items


SILENTPATCH_RELEASES = "https://github.com/CookiePLMonster/SilentPatch/releases"
SILENTPATCH_EXPLAIN = (
    "A widely used community fix for the original game by Silent (free software, MIT "
    "licence). It fixes many of the game's own bugs, among them a crash when a car "
    "explodes, and makes the game run more smoothly. It goes into the work copy only."
)
SILENTPATCH_SKIP_NOTE = (
    "Skipped. Without SilentPatch the game may crash when a car explodes, and may run "
    "less smoothly."
)


def _skip(skip: bool) -> dict[str, Any]:
    return {
        "function": "skip_addon",
        "label": "Skip this" if skip else "Undo skip",
        "addon": "silentpatch",
        "skip": skip,
    }


def _silentpatch_item(ctx: EngineContext, copy: Path, has_loader: bool) -> dict[str, Any]:
    """SilentPatch: installed by default, with the choice to skip it (owner's decision,
    docs/decisions/0016-silentpatch-add-on.md). A skip counts as done."""
    title = "SilentPatch (recommended)"
    found = wc.find_silentpatch(copy)
    if found is not None:
        return _item("silentpatch", title, "ok", _silentpatch_summary(found), SILENTPATCH_EXPLAIN)
    if wc.silentpatch_skipped(copy):
        return _item("silentpatch", title, "ok", SILENTPATCH_SKIP_NOTE, SILENTPATCH_EXPLAIN) | {
            "skipped": True,
            "skip": _skip(False),
            "download": _download_offer(ctx, "silentpatch"),
        }
    if not has_loader:
        return _item(
            "silentpatch", title, "blocked", "Needs the ASI loader first.", SILENTPATCH_EXPLAIN
        ) | {"skip": _skip(True)}
    zip_found = _found_download(("SilentPatchSA*.zip",))
    return _item(
        "silentpatch",
        title,
        "todo",
        "Not installed in the work copy.",
        SILENTPATCH_EXPLAIN,
        manual={
            "steps": [
                "Download SilentPatchSA.zip (the San Andreas one) from its releases page.",
                "Come back here and choose the downloaded .zip file.",
            ],
            "links": [{"label": "SilentPatch releases", "url": SILENTPATCH_RELEASES}],
        },
        action=_action(
            "install_silentpatch", "Install from a file", needs="file-or-folder", suggest=zip_found
        ),
    ) | {"download": _download_offer(ctx, "silentpatch"), "skip": _skip(True)}


def _silentpatch_summary(asi: Path) -> str:
    """Installed, with its version: from the file's version resource, or the pinned
    release when the file is that release's."""
    try:
        data = asi.read_bytes()
    except OSError:
        return "Installed."
    version = addons.file_version(data)
    pinned = hashlib.sha256(data).hexdigest() == addons.SILENTPATCH_ASI_SHA256
    where = (
        "" if asi.parent.name.lower() not in ("scripts", "plugins") else f" (in {asi.parent.name})"
    )
    if pinned:
        return f"Installed: version {addons.ADDONS['silentpatch'].version}{where}."
    if version:
        return f"Installed: version {version}{where}."
    return f"Installed{where}; its version could not be read."


def _candidates() -> list[Path]:
    seen: set[str] = set()
    out: list[Path] = []
    for path in _platform.game_folder_candidates(_env()):
        key = _platform.folder_key(path)
        if key in seen:
            continue
        seen.add(key)
        try:
            if gameinfo.looks_like_game_folder(path):
                out.append(path)
        except OSError:
            continue
    return out


@engine_function(read_only=True)
def find_game_folders(ctx: EngineContext) -> dict[str, Any]:
    """Folders on this computer that look like a San Andreas install (common install
    places and the installer's registry entry), each with its detected version."""
    del ctx
    out = []
    for path in _candidates():
        version = gameinfo.exe_version(path)
        out.append({"path": str(path), "version": version.label, "supported": version.supported})
    return {"folders": out}


def _settings_error(exc: SettingsError) -> EngineError:
    return EngineError(
        INVALID_INPUT,
        "The choice could not be saved",
        why="The settings file could not be written.",
        fix="Check that your user folder is writable, then try again.",
        detail=str(exc),
    )


def _library_item(ctx: EngineContext) -> dict[str, Any]:
    """Where the maps are kept, with a way to choose another folder: a library made
    before (its maps show at once) or an empty folder on a drive with more room."""
    folder, source = library_dir(ctx.config)
    count = len(ctx.library.list_maps())
    maps = "no maps yet" if count == 0 else f"{count} map{'' if count == 1 else 's'}"
    explanation = (
        "Each map you make is kept here: what you chose, your hand edits, its story, the "
        "downloaded map data and the built game files. It grows by 1 to 3 GB a map, so "
        "pick a drive with room. To carry on with maps made before, choose the folder "
        "they are in. Changing the folder moves nothing."
    )
    if source == "environment":
        return _item(
            "library",
            "Where your maps are kept",
            "info",
            f"{maps}.",
            explanation + " " + _source_note(source, "library"),
            path=str(folder),
            required=False,
        )
    return _item(
        "library",
        "Where your maps are kept",
        "info",
        f"{maps}.",
        explanation,
        path=str(folder),
        action=_action("set_library_folder", "Choose another folder", needs="folder"),
        required=False,
    )


def _check_not_env(ctx: EngineContext, key: str) -> None:
    paths = _paths(ctx)
    source = paths.game_folder_source if key == "game_folder" else paths.work_copy_source
    if source == "environment":
        raise EngineError(
            INVALID_INPUT,
            "This path is set outside the app",
            why=f"The environment variable {_ENV_NAMES[key]} is set, and it wins over the "
            "app's settings.",
            fix=f"Remove {_ENV_NAMES[key]} from the environment to choose the folder here.",
        )


def _folder(path: str) -> Path:
    text = path.strip().strip('"')
    if not text:
        raise EngineError(INVALID_INPUT, "No folder given", fix="Choose a folder.")
    return Path(text).expanduser()


@engine_function(idempotent=True)
def set_game_folder(ctx: EngineContext, path: str) -> dict[str, Any]:
    """Choose the San Andreas folder (the one with gta_sa.exe). It is only ever read.
    Kept in the user's settings. Returns the detected version."""
    _check_not_env(ctx, "game_folder")
    folder = _folder(path)
    if folder.name.lower() == "gta_sa.exe":
        folder = folder.parent
    if not gameinfo.looks_like_game_folder(folder):
        raise EngineError(
            INVALID_INPUT,
            "That folder does not look like San Andreas",
            why="It has no gta_sa.exe, or no models/gta3.img.",
            fix="Choose the folder that holds gta_sa.exe (the game's main folder).",
            detail=str(folder),
        )
    try:
        update(ctx.config.settings_path, game_folder=str(folder))
    except SettingsError as exc:
        raise _settings_error(exc) from exc
    version = gameinfo.exe_version(folder)
    return {"path": str(folder), "version": version.label, "supported": version.supported}


@engine_function(idempotent=True)
def set_work_copy(ctx: EngineContext, path: str) -> dict[str, Any]:
    """Use an existing work copy (a folder made by this tool, with its marker file).
    Kept in the user's settings."""
    _check_not_env(ctx, "work_copy")
    folder = _folder(path)
    if not wc.is_work_copy(folder):
        raise EngineError(
            INVALID_INPUT,
            "That folder is not a work copy made by this tool",
            why=f"It has no {wc.MARKER} file. The tool only writes into folders it made, "
            "so it never changes a game folder by mistake.",
            fix="Choose the folder of a work copy you made before, or make a new one.",
            detail=str(folder),
        )
    game = _paths(ctx).game_folder
    if game is not None and (_platform.inside(folder, game) or _platform.inside(game, folder)):
        raise EngineError(
            INVALID_INPUT,
            "The work copy cannot be inside the game folder",
            why="The game folder is never written to.",
            fix="Choose a work copy somewhere else.",
        )
    try:
        update(ctx.config.settings_path, work_copy=str(folder))
    except SettingsError as exc:
        raise _settings_error(exc) from exc
    return {"path": str(folder)}


def _work_copy_error(exc: wc.WorkCopyError) -> EngineError:
    return EngineError(INVALID_INPUT, str(exc), why=exc.why, fix=exc.fix)


def _need_game(ctx: EngineContext) -> Path:
    game = _paths(ctx).game_folder
    if game is None or not gameinfo.looks_like_game_folder(game):
        raise EngineError(
            NOT_FOUND,
            "No game folder chosen",
            why="This step reads your own game files.",
            fix="Choose your San Andreas folder in the setup list first.",
        )
    return game


def _need_copy(ctx: EngineContext) -> Path:
    copy = _paths(ctx).work_copy
    if copy is None or not wc.is_work_copy(copy):
        raise EngineError(
            NOT_FOUND,
            "No work copy yet",
            why="This step installs into the work copy, never into your game folder.",
            fix="Make the work copy in the setup list first.",
        )
    return copy


def suggest_work_copy(game: Path, size: int) -> Path:
    """Where to suggest the work copy: a visible folder in the user's home, or on the
    game's own drive when that is another drive with more room (a game on a big games
    drive usually wants its copy there too)."""
    home = _platform.default_work_copy_dir(_env())
    other = Path(game.anchor) / _platform.WORK_COPY_NAME if game.anchor else None
    if other is None or Path(game.anchor) == Path(home.anchor):
        return home
    room_home = wc.free_bytes(home) or 0
    room_other = wc.free_bytes(other) or 0
    if room_other > max(room_home, int(size * 1.2)):
        return other
    return home


@engine_function(keeps_running=True)
def create_work_copy(ctx: EngineContext, path: str = "") -> dict[str, Any]:
    """Copy the game folder to a new work copy (default: the per-user data folder) and
    use it. Reads the game folder only. Takes minutes (several GB); reports progress.
    Refuses a place inside the game folder, a folder that is not empty, or a drive
    without enough free space."""
    _check_not_env(ctx, "work_copy")
    game = _need_game(ctx)
    target = _folder(path) if path.strip() else _platform.default_work_copy_dir(_env())
    try:
        result = wc.create(game, target, ctx.progress)
    except wc.WorkCopyError as exc:
        raise _work_copy_error(exc) from exc
    except OSError as exc:
        raise EngineError(
            INVALID_INPUT,
            "The work copy could not be made",
            why="Copying the game folder failed part way. The unfinished copy is kept "
            "aside and is replaced when you try again.",
            fix="Check the free space and that the folder is writable, then try again.",
            detail=str(exc),
            retryable=True,
        ) from exc
    try:
        update(ctx.config.settings_path, work_copy=str(target))
    except SettingsError as exc:
        raise _settings_error(exc) from exc
    return result


def _install(ctx: EngineContext, step: str, path: str) -> dict[str, Any]:
    copy = _need_copy(ctx)
    source = _folder(path)
    if not source.exists():
        raise EngineError(
            NOT_FOUND,
            "That file or folder does not exist",
            fix="Choose the downloaded .zip file, or the folder you unpacked it into.",
            detail=str(source),
        )
    try:
        if step == "modloader":
            return wc.install_modloader(copy, source)
        if step == "silentpatch":
            return wc.install_silentpatch(copy, source)
        return wc.install_asi_loader(copy, source)
    except wc.WorkCopyError as exc:
        raise _work_copy_error(exc) from exc
    except (OSError, ValueError) as exc:
        raise EngineError(
            INVALID_INPUT,
            "The download could not be read",
            why="The .zip file may be incomplete or damaged.",
            fix="Download it again and choose the new file.",
            detail=str(exc),
        ) from exc


@engine_function(idempotent=True)
def install_modloader(ctx: EngineContext, path: str) -> dict[str, Any]:
    """Install ModLoader into the work copy from the release the user downloaded (the
    .zip file, or the folder it was unpacked into). Mods already there are kept."""
    return _install(ctx, "modloader", path)


@engine_function(idempotent=True)
def install_asi_loader(ctx: EngineContext, path: str) -> dict[str, Any]:
    """Install an ASI loader into the work copy from the user's download: Ultimate ASI
    Loader (dinput8.dll) or Silent's ASI Loader (vorbisFile.dll, vorbisHooked.dll)."""
    return _install(ctx, "asi_loader", path)


@engine_function(idempotent=True)
def install_silentpatch(ctx: EngineContext, path: str) -> dict[str, Any]:
    """Install SilentPatch for San Andreas into the work copy from the release the user
    downloaded (SilentPatchSA.zip, or the folder it was unpacked into). An existing
    SilentPatchSA.ini (the user's settings) is kept."""
    return _install(ctx, "silentpatch", path)


@engine_function(idempotent=True)
def skip_addon(ctx: EngineContext, addon: str, skip: bool = True) -> dict[str, Any]:
    """Go without a recommended add-on in this work copy (only "silentpatch"), or with
    skip false take that back. A skipped step counts as done; the setup checklist says
    what the game may do without it. Writes only a marker file in the work copy."""
    if addon != "silentpatch":
        raise EngineError(
            INVALID_INPUT,
            f"{addon!r} cannot be skipped",
            fix="Only SilentPatch is optional this way.",
        )
    copy = _need_copy(ctx)
    try:
        wc.skip_silentpatch(copy, skip)
    except wc.WorkCopyError as exc:
        raise _work_copy_error(exc) from exc
    return {"addon": addon, "skipped": skip}


def _download_offer(ctx: EngineContext, addon_id: str) -> dict[str, Any]:
    """What the app shows before asking for consent: the exact file, where it comes
    from, its licence and size, and whether it is already downloaded."""
    addon = addons.ADDONS[addon_id]
    size_mb = addon.size / 1e6
    host = addon.url.split("/")[2]
    return addon.to_dict() | {
        "function": "download_addon",
        "label": f"Download and install {addon.name}",
        "cached": addons.cached(ctx.library.cache_dir, addon) is not None,
        "consent": (
            f"SAndbox Earth will download {addon.file_name} ({size_mb:.1f} MB): "
            f"{addon.name} version {addon.version} by {addon.author}, from the project's "
            f"own release page on {host}. It is free software under the {addon.licence} "
            "licence. The file is checked against the SHA-256 this version of SAndbox "
            f"Earth expects and refused if it differs. Then {addon.installs} go into the "
            "work copy only; your game folder is not touched. Nothing about you is sent."
        ),
    }


ADDON_DOWNLOAD: list[addons.Downloader] = [addons.http_download]
"""The network function download_addon uses; tests replace it."""


@engine_function(idempotent=True, open_world=True, keeps_running=True)
def download_addon(ctx: EngineContext, addon: str) -> dict[str, Any]:
    """Download a pinned add-on release ("modloader", "asi_loader" for Ultimate ASI
    Loader, or "silentpatch") from its project's own release page, check its size and SHA-256, and
    install it into the work copy. Only for a user who agreed to that download in the
    app; the exact file, licence and size are in get_setup_status. Reports progress;
    can be stopped."""
    pin = addons.ADDONS.get(addon)
    if pin is None:
        raise EngineError(
            INVALID_INPUT,
            f"Unknown add-on {addon!r}",
            fix="Use one of: " + ", ".join(sorted(addons.ADDONS)) + ".",
        )
    copy = _need_copy(ctx)
    game = _paths(ctx).game_folder
    if game is not None and (_platform.inside(copy, game) or _platform.inside(game, copy)):
        raise EngineError(
            INVALID_INPUT,
            "The work copy overlaps the game folder",
            why="The game folder is never written to.",
            fix="Choose a work copy somewhere else.",
        )
    try:
        path, was_cached = addons.fetch(
            ctx.library.cache_dir, pin, ctx.progress, download=ADDON_DOWNLOAD[0]
        )
    except addons.AddonError as exc:
        if exc.mismatch:
            raise EngineError(
                INVALID_INPUT,
                f"The downloaded {pin.name} is not the expected file",
                why="Its size or SHA-256 differs from the release this version of SAndbox "
                "Earth was checked with, so it was deleted and nothing was installed. The "
                "release may have been replaced upstream, or the download was changed on "
                "the way.",
                fix=f"Try again later, or download {pin.file_name} yourself from "
                f'{pin.release_page} and use "Install from a file".',
                detail=str(exc),
            ) from exc
        raise EngineError(
            INVALID_INPUT,
            f"{pin.name} could not be downloaded",
            why="Its release page could not be reached; the computer may be offline.",
            fix="Check the connection and try again, or download the file yourself and "
            'use "Install from a file".',
            detail=str(exc),
            retryable=True,
        ) from exc
    ctx.progress(0.995, f"installing {pin.name} into the work copy")
    result = _install(ctx, addon, str(path))
    return result | {
        "addon": addon,
        "version": pin.version,
        "sha256": pin.sha256,
        "cached": was_cached,
        "file": str(path),
    }


@engine_function(idempotent=True)
def install_runtime_plugin(ctx: EngineContext) -> dict[str, Any]:
    """Copy the runtime plugin that comes with this app (saearth.asi) into the work
    copy."""
    copy = _need_copy(ctx)
    plugin = wc.bundled_plugin(ctx.config.plugin_asi)
    if plugin is None:
        raise EngineError(
            NOT_FOUND,
            "This copy of the app has no runtime plugin",
            why="The plugin is built separately and was not found next to the engine.",
            fix="Developers: build it with python tools/dev.py plugin --install.",
        )
    return wc.install_plugin(copy, plugin)


@engine_function(idempotent=True, keeps_running=True)
def build_base_archive(ctx: EngineContext) -> dict[str, Any]:
    """Make the slim base archive (the game's models/gta3.img without the stock city)
    in the work copy, from the user's own game files. About a minute; reports
    progress."""
    game = _need_game(ctx)
    copy = _need_copy(ctx)
    try:
        return baseimg.build(game, copy, ctx.progress)
    except wc.WorkCopyError as exc:
        raise _work_copy_error(exc) from exc
    except (OSError, ValueError) as exc:
        raise EngineError(
            INVALID_INPUT,
            "The base archive could not be made",
            why="Reading your game's model archive or writing the copy failed.",
            fix="Check the free space in the work copy and try again.",
            detail=str(exc),
            retryable=True,
        ) from exc


@engine_function(idempotent=True)
def set_place_search_online(ctx: EngineContext, enabled: bool) -> dict[str, Any]:
    """Allow or forbid online place search (one lookup per press of Search, at a public
    service). When off, only typed coordinates are understood. Kept in the settings."""
    try:
        update(ctx.config.settings_path, place_search_online=enabled)
    except SettingsError as exc:
        raise _settings_error(exc) from exc
    return {"place_search_online": enabled}


@engine_function(read_only=True)
def browse_folders(ctx: EngineContext, path: str = "", file_suffix: str = "") -> dict[str, Any]:
    """List the folders inside ``path`` (the drives or top folders when empty), and the
    files ending in ``file_suffix`` when one is given (for example ".zip"), so the app
    can offer a folder or file picker. Reads names only."""
    del ctx
    if not path.strip():
        roots = [str(p) for p in _platform.filesystem_roots()]
        home = Path.home()
        extra = [str(p) for p in (home, _platform.downloads_dir()) if p.is_dir()]
        return {"path": "", "parent": None, "folders": extra + roots, "files": []}
    folder = _folder(path)
    try:
        entries = sorted(folder.iterdir(), key=lambda p: p.name.lower())
    except OSError as exc:
        raise EngineError(
            NOT_FOUND,
            "That folder cannot be opened",
            fix="Choose another folder.",
            detail=str(exc),
        ) from exc
    folders: list[str] = []
    files: list[str] = []
    suffix = file_suffix.lower()
    for entry in entries:
        if entry.name.startswith("."):
            continue
        try:
            if entry.is_dir():
                folders.append(entry.name)
            elif suffix and entry.name.lower().endswith(suffix):
                files.append(entry.name)
        except OSError:
            continue
    parent = folder.parent
    return {
        "path": str(folder),
        "parent": str(parent) if parent != folder else "",
        "folders": folders,
        "files": files,
        "is_game_folder": gameinfo.looks_like_game_folder(folder),
    }


@engine_function(idempotent=True)
def set_library_folder(ctx: EngineContext, path: str = "") -> dict[str, Any]:
    """Choose the folder the maps are kept in: each map's recipe, hand edits, story,
    downloaded data and builds. A folder that already holds a library shows its maps at
    once; an empty or new folder starts a new library. "" goes back to the default
    folder. Nothing is moved or deleted. Kept in the user's settings; not available
    while ``SAEARTH_LIBRARY`` or ``--library`` names the folder."""
    _, source = library_dir(ctx.config)
    if source == "environment":
        raise EngineError(
            INVALID_INPUT,
            "This path is set outside the app",
            why=f"The environment variable {_ENV_NAMES['library']} (or the --library option) "
            "names the folder, and it wins over the app's settings.",
            fix=f"Remove {_ENV_NAMES['library']} from the environment to choose the folder here.",
        )
    if not path.strip():
        try:
            update(ctx.config.settings_path, library=None)
        except SettingsError as exc:
            raise _settings_error(exc) from exc
        return {"path": str(ctx.library.root), "maps": len(ctx.library.list_maps())}
    folder = _folder(path)
    paths = _paths(ctx)
    for other, what in ((paths.game_folder, "the game folder"), (paths.work_copy, "the game copy")):
        if other is not None and (folder == other or _platform.inside(folder, other)):
            raise EngineError(
                INVALID_INPUT,
                f"Your maps cannot be kept inside {what}",
                why="The game folder is never written to, and the game copy holds only what "
                "the game loads.",
                fix="Choose a folder somewhere else.",
                detail=str(folder),
            )
    if folder.exists() and not folder.is_dir():
        raise EngineError(INVALID_INPUT, "That is a file, not a folder", fix="Choose a folder.")
    looks_like_library = (folder / "maps").is_dir()
    if folder.is_dir() and not looks_like_library and any(folder.iterdir()):
        raise EngineError(
            INVALID_INPUT,
            "That folder has other things in it",
            why="The tool keeps many files of its own in this folder, so it wants either a "
            "folder that already holds a SAndbox Earth library (it has a 'maps' folder inside) "
            "or an empty one.",
            fix="Choose the folder of a library made before, or make a new empty folder.",
            detail=str(folder),
        )
    try:
        folder.mkdir(parents=True, exist_ok=True)
        update(ctx.config.settings_path, library=str(folder))
    except OSError as exc:
        raise EngineError(
            INVALID_INPUT,
            "That folder cannot be made or written to",
            fix="Choose a folder you can write to.",
            detail=str(exc),
        ) from exc
    except SettingsError as exc:
        raise _settings_error(exc) from exc
    return {"path": str(ctx.library.root), "maps": len(ctx.library.list_maps())}
