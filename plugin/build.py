#!/usr/bin/env python3
"""Build the runtime plugin (saearth.asi). Windows only. Run through the task runner:

    python tools/dev.py plugin              build plugin/build/saearth.asi
    python tools/dev.py plugin --install    build, then copy it into the work copy
    python tools/dev.py plugin --clean      remove plugin/build

Needs Visual Studio 2022 or newer with the C++ x86 tools, and plugin-sdk checked out
at local/tools/plugin-sdk (or wherever PLUGIN_SDK_DIR points). The first build also
builds plugin-sdk's own static library, which takes a few minutes.

The game is a 32-bit program, so everything here targets x86.
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PLUGIN = ROOT / "plugin"
BUILD = PLUGIN / "build"
SOURCES = sorted((PLUGIN / "src").glob("*.cpp"))
DEFINES_HEADER = PLUGIN / "src" / "sdk_defines.h"
OUTPUT = BUILD / "saearth.asi"
DEFAULT_SDK = ROOT / "local" / "tools" / "plugin-sdk"
WORK_COPY_MARKER = ".saearth-work-copy"

# Visual Studio major version -> premake action that generates projects for it.
PREMAKE_ACTIONS = {17: "vs2022", 18: "vs2026"}
SDK_INCLUDES = [
    "plugin_sa",
    "plugin_sa/game_sa",
    "plugin_sa/game_sa/enums",
    "plugin_sa/game_sa/rw",
    "shared",
    "shared/game",
]


def fail(message: str) -> None:
    sys.exit(f"plugin build: {message}")


def find_visual_studio() -> tuple[Path, int]:
    """Newest Visual Studio install that has the C++ x86 tools: (path, major version)."""
    program_files = os.environ.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)")
    vswhere = Path(program_files) / "Microsoft Visual Studio" / "Installer" / "vswhere.exe"
    if not vswhere.is_file():
        fail("Visual Studio was not found (no vswhere.exe).")
    query = [
        str(vswhere),
        "-latest",
        "-products",
        "*",
        "-requires",
        "Microsoft.VisualStudio.Component.VC.Tools.x86.x64",
        "-format",
        "value",
        "-property",
    ]
    path = subprocess.run([*query, "installationPath"], capture_output=True, text=True).stdout
    version = subprocess.run([*query, "installationVersion"], capture_output=True, text=True).stdout
    if not path.strip():
        fail("No Visual Studio install with the C++ x86 tools was found.")
    return Path(path.strip()), int(version.strip().split(".")[0])


def build_environment(visual_studio: Path, sdk: Path) -> dict[str, str]:
    """The environment vcvarsall sets up for x86 builds."""
    vcvarsall = visual_studio / "VC" / "Auxiliary" / "Build" / "vcvarsall.bat"
    done = subprocess.run(
        f'"{vcvarsall}" x86 >nul && set', capture_output=True, text=True, shell=True
    )
    if done.returncode != 0:
        fail(f"vcvarsall.bat failed:\n{done.stdout}{done.stderr}")
    env = dict(line.split("=", 1) for line in done.stdout.splitlines() if "=" in line)
    env["PLUGIN_SDK_DIR"] = str(sdk)
    return env


def run(command: list[str], env: dict[str, str], cwd: Path) -> None:
    print(">", " ".join(command), flush=True)
    # Windows looks a program up on the PATH of this process, not of env.
    search_path = next((value for key, value in env.items() if key.upper() == "PATH"), None)
    program = shutil.which(command[0], path=search_path)
    if program is None:
        fail(f"{command[0]} was not found")
    if subprocess.call([program, *command[1:]], env=env, cwd=cwd) != 0:
        fail(f"command failed: {command[0]}")


def ensure_sdk_library(sdk: Path, vs_major: int, env: dict[str, str]) -> Path:
    library = sdk / "output" / "lib" / "Plugin.lib"
    if library.is_file():
        return library
    action = PREMAKE_ACTIONS.get(vs_major)
    if action is None:
        fail(f"Visual Studio {vs_major} is not supported; use 2022 or 2026.")
    print("Building the plugin-sdk library (first time only, takes a few minutes)...")
    premake_dir = sdk / "tools" / "premake"
    run(
        [str(premake_dir / "premake5.exe"), action, f"--pluginsdkdir={sdk}"],
        env,
        premake_dir,
    )
    run(
        [
            "msbuild",
            str(sdk / "plugin_sa" / "Plugin_SA.vcxproj"),
            "-nologo",
            "-m",
            "-verbosity:minimal",
            "-p:Configuration=Release",
            "-p:Platform=Win32",
        ],
        env,
        sdk,
    )
    if not library.is_file():
        fail(f"the plugin-sdk build did not produce {library}")
    return library


def build_plugin(sdk: Path, library: Path, env: dict[str, str]) -> None:
    objects = BUILD / "obj"
    objects.mkdir(parents=True, exist_ok=True)
    command = [
        "cl",
        "/nologo",
        "/std:c++latest",
        "/O2",
        "/MT",
        "/EHsc",
        "/W3",
        "/LD",
        "/DNDEBUG",
        f"/FI{DEFINES_HEADER}",
        *(f"/I{sdk / include}" for include in SDK_INCLUDES),
        f"/Fo{objects}\\",
        *(str(source) for source in SOURCES),
        "/link",
        f"/OUT:{OUTPUT}",
        f"/IMPLIB:{objects / 'saearth.lib'}",
        "/MACHINE:X86",
        "/LTCG",
        str(library),
        "user32.lib",
        "winmm.lib",
        "ole32.lib",
        "d3d9.lib",
    ]
    run(command, env, PLUGIN)
    print(f"Built {OUTPUT}")


def install() -> None:
    work_copy = os.environ.get("SAEARTH_WORK_COPY")
    if not work_copy or not (Path(work_copy) / WORK_COPY_MARKER).is_file():
        fail("no work copy to install into. Run: python tools/dev.py workcopy create")
    target = Path(work_copy) / OUTPUT.name
    shutil.copy2(OUTPUT, target)
    print(f"Installed {target}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Build the runtime plugin (Windows only).")
    parser.add_argument("--clean", action="store_true", help="remove plugin/build and stop")
    parser.add_argument("--install", action="store_true", help="copy the plugin into the work copy")
    args = parser.parse_args()

    if args.clean:
        shutil.rmtree(BUILD, ignore_errors=True)
        return 0
    if sys.platform != "win32":
        print("Skipped: the runtime plugin can only be built on Windows.")
        return 0

    sdk = Path(os.environ.get("PLUGIN_SDK_DIR") or DEFAULT_SDK).resolve()
    if not (sdk / "plugin_sa").is_dir():
        fail(f"plugin-sdk was not found at {sdk} (see plugin/README.md).")
    visual_studio, vs_major = find_visual_studio()
    env = build_environment(visual_studio, sdk)
    library = ensure_sdk_library(sdk, vs_major, env)
    build_plugin(sdk, library, env)
    if args.install:
        install()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
