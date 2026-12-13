#!/usr/bin/env python3
"""Build the Windows application: a folder to unzip, with an exe to double-click.

Run through the task runner, inside the project environment:

    python tools/dev.py package                 build everything, assemble, test, zip
    python tools/dev.py package --skip-app      reuse the app built before
    python tools/dev.py package --skip-engine   reuse the engine frozen before
    python tools/dev.py package --skip-plugin   use plugin/build/saearth.asi as it is

The result is dist/SAndbox-Earth-<version>-windows-x64/ and the same folder zipped:

    SAndbox Earth.exe            the app (Tauri); it starts the engine below
    engine/saearth.exe           the engine, frozen with PyInstaller (engine/_internal,
                                 with the compiled saearth_native texture encoder)
    data/                        the tool's rules, presets and fonts (no game assets)
    engine/saearth.asi           the runtime plugin the app puts into the game copy
    README.txt, KNOWN_ISSUES.md, CHANGELOG.md, LICENSE.txt, NOTICE.md,
    THIRD-PARTY-LICENSES.txt

The engine looks for `data` in the folder two levels above its own package, which is
the repository root in a source checkout (engine/src/saearth) and the application
folder here (engine/_internal/saearth). That is why the engine sits in its own
`engine` folder: no path in the engine differs between the two. The plugin is looked
for next to the engine executable (saearth.setup.workcopy.bundled_plugin).

Needs, besides the project environment: Node with pnpm, Rust (cargo, 1.100; it builds
the app and the engine's native texture encoder, engine/native, which is frozen into
the engine and checked in the smoke test: packaging fails without it), and for the
plugin Visual Studio with the C++ x86 tools and plugin-sdk (see plugin/README.md).
Nothing of the game is read or packed.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import zipfile
from importlib import metadata
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ENGINE_SRC = ROOT / "engine" / "src"
APP = ROOT / "app"
PLUGIN_ASI = ROOT / "plugin" / "build" / "saearth.asi"
WORK = ROOT / "build" / "package"
DIST = ROOT / "dist"
NATIVE_CRATE = ROOT / "engine" / "native"
PRODUCT = "SAndbox Earth"
APP_EXE = APP / "src-tauri" / "target" / "release" / "sa-earth-app.exe"

# Packages whose data files or lazily imported modules the freezer cannot see. The MCP
# SDK is not collected whole: its command-line module needs an optional package and
# exits on import; the server modules the engine uses are found from its imports.
# rasterio and pyproj carry compiled modules that import each other out of sight and
# the GDAL and PROJ data folders they read at run time.
COLLECT_ALL = ("rwfury", "rasterio", "pyproj")
# saearth_native is the engine's compiled texture encoder (engine/native); the engine
# loads it through importlib, which the freezer cannot see, so it is named here.
HIDDEN_IMPORTS = ("anyio._backends._asyncio", "saearth_native")
COLLECT_DATA = ("anyascii",)
COLLECT_SUBMODULES = ("saearth", "websockets")
EXCLUDE = ("tkinter", "pytest", "mypy", "ruff", "PyInstaller", "pip", "setuptools")


def fail(message: str) -> None:
    sys.exit(f"package: {message}")


def version() -> str:
    text = (ENGINE_SRC / "saearth" / "__init__.py").read_text(encoding="utf-8")
    found = re.search(r'^__version__ = "([^"]+)"', text, re.MULTILINE)
    if not found:
        fail("no __version__ in engine/src/saearth/__init__.py")
    assert found is not None
    return found.group(1)


def run(command: list[str], cwd: Path = ROOT, env: dict[str, str] | None = None) -> None:
    print("+", " ".join(str(c) for c in command), flush=True)
    done = subprocess.run(command, cwd=cwd, env=env)
    if done.returncode != 0:
        fail(f"{command[0]} failed with exit code {done.returncode}")


def requirement_names(dist: metadata.Distribution) -> list[str]:
    """The names a distribution requires, without the ones only an extra asks for."""
    names = []
    for line in dist.requires or []:
        if "extra ==" in line:
            continue
        found = re.match(r"[A-Za-z0-9_.\-]+", line)
        if found:
            names.append(found.group(0))
    return names


def dependency_closure(root: str) -> list[metadata.Distribution]:
    """Every installed distribution the engine needs, the engine itself left out."""
    seen: dict[str, metadata.Distribution] = {}
    todo = [root]
    while todo:
        name = todo.pop()
        key = re.sub(r"[-_.]+", "-", name).lower()
        if key in seen:
            continue
        try:
            dist = metadata.distribution(name)
        except metadata.PackageNotFoundError:
            continue  # only needed on another platform or Python version
        seen[key] = dist
        todo.extend(requirement_names(dist))
    seen.pop(re.sub(r"[-_.]+", "-", root).lower(), None)
    return [seen[k] for k in sorted(seen)]


def cargo_env() -> dict[str, str]:
    """The environment with cargo on PATH (rustup puts it in ~/.cargo/bin)."""
    env = dict(os.environ)
    cargo_home = Path.home() / ".cargo" / "bin"
    if shutil.which("cargo", path=env.get("PATH")) is None and cargo_home.is_dir():
        env["PATH"] = f"{cargo_home}{os.pathsep}{env.get('PATH', '')}"
    if shutil.which("cargo", path=env.get("PATH")) is None:
        fail("Rust (cargo) was not found; install it from https://rustup.rs")
    return env


def build_native_module() -> None:
    """Build engine/native with maturin into the build environment, so the freezer
    packs the current compiled texture encoder, and fail if it is not importable."""
    env = cargo_env()
    run(
        [sys.executable, "-m", "pip", "install", "--quiet", "--force-reinstall", str(NATIVE_CRATE)],
        env=env,
    )
    done = subprocess.run(
        [
            sys.executable,
            "-c",
            "import saearth_native, saearth.writers._txd_codec as c;"
            "assert c.backend() == 'native', 'the encoder self-check failed';"
            "print('native module:', saearth_native.__file__)",
        ],
        capture_output=True,
        text=True,
    )
    if done.returncode != 0:
        fail(f"the native module was built but is not usable:\n{done.stdout}\n{done.stderr}")
    print(done.stdout.strip(), flush=True)


def native_crates() -> list[tuple[str, str, str]]:
    """(name, version, licence) of the Rust crates of engine/native, from cargo itself."""
    done = subprocess.run(
        ["cargo", "metadata", "--format-version", "1", "--locked", "--features", "python"],
        cwd=NATIVE_CRATE,
        env=cargo_env(),
        capture_output=True,
        text=True,
    )
    if done.returncode != 0:
        fail(f"cargo metadata failed in engine/native:\n{done.stderr}")
    packages = json.loads(done.stdout)["packages"]
    return sorted(
        (p["name"], p["version"], p.get("license") or "see the crate")
        for p in packages
        if p["name"] != "saearth_native"
    )


def freeze_engine() -> Path:
    """Freeze the engine into WORK/engine/saearth (saearth.exe and _internal)."""
    build_native_module()
    try:
        import PyInstaller  # noqa: F401
    except ImportError:
        run([sys.executable, "-m", "pip", "install", "--quiet", "pyinstaller>=6.11,<7"])
    out = WORK / "engine"
    command = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--onedir",
        "--console",
        "--name",
        "saearth",
        "--distpath",
        str(out),
        "--workpath",
        str(WORK / "pyinstaller"),
        "--specpath",
        str(WORK),
        "--paths",
        str(ENGINE_SRC),
        "--icon",
        str(APP / "src-tauri" / "icons" / "icon.ico"),
    ]
    for name in COLLECT_ALL:
        command += ["--collect-all", name]
    for name in COLLECT_DATA:
        command += ["--collect-data", name]
    for name in COLLECT_SUBMODULES:
        command += ["--collect-submodules", name]
    for name in HIDDEN_IMPORTS:
        command += ["--hidden-import", name]
    # The stored-world key of a build records the versions of what it was built with.
    for dist in dependency_closure("saearth"):
        command += ["--copy-metadata", dist.metadata["Name"]]
    for name in EXCLUDE:
        command += ["--exclude-module", name]
    command.append(str(ROOT / "tools" / "package_entry.py"))
    run(command)
    frozen = out / "saearth"
    if not (frozen / "saearth.exe").is_file():
        fail(f"the freezer did not produce {frozen / 'saearth.exe'}")
    return frozen


def build_app() -> Path:
    """Build the app executable alone (no installer)."""
    env = dict(os.environ)
    cargo_home = Path.home() / ".cargo" / "bin"
    if shutil.which("cargo", path=env.get("PATH")) is None and cargo_home.is_dir():
        env["PATH"] = f"{cargo_home}{os.pathsep}{env.get('PATH', '')}"
    if shutil.which("cargo", path=env.get("PATH")) is None:
        fail("Rust (cargo) was not found; install it from https://rustup.rs")
    pnpm = shutil.which("pnpm") or shutil.which("pnpm.cmd")
    if pnpm is None:
        fail("pnpm was not found; install Node, then `corepack enable`")
    assert pnpm is not None
    if not (APP / "node_modules").is_dir():
        run([pnpm, "install", "--frozen-lockfile"], cwd=APP, env=env)
    run([pnpm, "tauri", "build", "--no-bundle"], cwd=APP, env=env)
    if not APP_EXE.is_file():
        fail(f"the app build did not produce {APP_EXE}")
    return APP_EXE


def build_plugin() -> Path:
    run([sys.executable, str(ROOT / "plugin" / "build.py")])
    if not PLUGIN_ASI.is_file():
        fail(f"the plugin build did not produce {PLUGIN_ASI}")
    return PLUGIN_ASI


LICENSE_NAMES = re.compile(r"(^|/)(LICEN[CS]E|COPYING|NOTICE|AUTHORS)[^/]*$", re.IGNORECASE)


def third_party_licenses() -> str:
    """The licence of every Python package frozen into the engine, from the packages'
    own metadata and licence files as installed in the build environment."""
    parts = [
        f"{PRODUCT}: third-party software in this application",
        "",
        "The engine (engine/saearth.exe and engine/_internal) contains the Python",
        "runtime and the packages below. Their own licence texts follow. The app shell,",
        "the runtime plugin, the fonts and the map data sources are covered in NOTICE.md.",
        "",
        "Python itself: the Python Software Foundation License, https://docs.python.org/3/license.html",
        "The engine is started by the PyInstaller bootloader, which its licence allows to",
        "be distributed with any program (https://pyinstaller.org/en/stable/license.html).",
        "",
    ]
    parts += [
        "=" * 78,
        "saearth_native (this project, MIT) and the Rust crates it is built from",
        "Each crate is MIT, Apache 2.0 or both (one of them under the LLVM exception)",
        "unless its line says otherwise; its licence texts are in the crate's own source.",
        "=" * 78,
        *(f"{name} {crate_ver}: {licence}" for name, crate_ver, licence in native_crates()),
        "",
    ]
    for dist in dependency_closure("saearth"):
        meta = dist.metadata
        name, ver = meta["Name"], meta["Version"]
        licence = meta.get("License-Expression") or meta.get("License") or ""
        if len(licence) > 120 or "\n" in licence:
            licence = ""
        if not licence:
            classifiers = [
                c.split("::")[-1].strip()
                for c in meta.get_all("Classifier") or []
                if c.startswith("License ::")
            ]
            licence = "; ".join(classifiers) or "see the text below"
        parts += ["=" * 78, f"{name} {ver}", f"Licence: {licence}"]
        home = meta.get("Home-page") or next(
            (u.split(",", 1)[1].strip() for u in meta.get_all("Project-URL") or [] if "," in u),
            "",
        )
        if home:
            parts.append(f"Project: {home}")
        parts.append("=" * 78)
        texts = [f for f in (dist.files or []) if LICENSE_NAMES.search(str(f).replace("\\", "/"))]
        for file in sorted(texts, key=str):
            try:
                body = Path(str(dist.locate_file(file))).read_text(
                    encoding="utf-8", errors="replace"
                )
            except OSError:
                continue
            parts += ["", f"--- {str(file).replace(chr(92), '/')} ---", body.rstrip(), ""]
        if not texts:
            parts += [
                "",
                "(no licence file is shipped with this package; see its project page)",
                "",
            ]
    return "\n".join(parts) + "\n"


def ignore_caches(_folder: str, names: list[str]) -> list[str]:
    return [n for n in names if n == "__pycache__" or n.endswith((".pyc", ".pyo"))]


def assemble(frozen: Path, app_exe: Path, plugin_asi: Path, ver: str) -> Path:
    out = DIST / f"SAndbox-Earth-{ver}-windows-x64"
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    shutil.copy2(app_exe, out / f"{PRODUCT}.exe")
    shutil.copytree(frozen, out / "engine")
    shutil.copytree(ROOT / "data", out / "data", ignore=ignore_caches)
    shutil.copy2(plugin_asi, out / "engine" / "saearth.asi")
    shutil.copy2(ROOT / "LICENSE", out / "LICENSE.txt")
    shutil.copy2(ROOT / "NOTICE.md", out / "NOTICE.md")
    shutil.copy2(ROOT / "CHANGELOG.md", out / "CHANGELOG.md")
    shutil.copy2(ROOT / "KNOWN_ISSUES.md", out / "KNOWN_ISSUES.md")
    readme = (ROOT / "tools" / "package-readme.txt").read_text(encoding="utf-8")
    (out / "README.txt").write_text(
        readme.replace("{version}", ver), encoding="utf-8", newline="\r\n"
    )
    (out / "THIRD-PARTY-LICENSES.txt").write_text(
        third_party_licenses(), encoding="utf-8", newline="\r\n"
    )
    return out


def clean_env() -> dict[str, str]:
    """The environment of a user who has none of the project's settings."""
    return {
        k: v
        for k, v in os.environ.items()
        if not k.upper().startswith(("SAEARTH_", "PYTHON", "VIRTUAL_ENV"))
    }


def smoke_test(out: Path, ver: str) -> None:
    """Start the packaged engine as a stranger would have it and make it read its data:
    no project settings, a scratch library, the work folder somewhere else."""
    exe = out / "engine" / "saearth.exe"
    scratch = WORK / "smoke"
    if scratch.exists():
        shutil.rmtree(scratch)
    library = scratch / "library"
    library.mkdir(parents=True)
    env = clean_env()
    env["SAEARTH_LIBRARY"] = str(library)
    env["SAEARTH_SETTINGS"] = str(scratch / "settings.json")

    def call(*args: str) -> str:
        done = subprocess.run(
            [str(exe), *args],
            cwd=scratch,
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
        )
        if done.returncode != 0:
            fail(f"saearth.exe {' '.join(args)} failed:\n{done.stdout}\n{done.stderr}")
        return done.stdout

    seen = call("--version").strip()
    if ver not in seen:
        fail(f"saearth.exe --version says {seen!r}, expected {ver}")
    if "texture encoder: native" not in seen:
        fail(f"the packaged engine does not use the native texture encoder: {seen!r}")
    # Each of these reads rule tables from the packed data folder.
    for args in (
        ("maps", "list"),
        ("services", "kinds"),
        ("pickups", "kinds"),
        ("weather", "profiles"),
        ("gangs", "list"),
        ("setup", "status"),
    ):
        call(*args)
    print(f"smoke test passed: {seen}", flush=True)


def zip_folder(out: Path) -> Path:
    target = out.parent / f"{out.name}.zip"  # the version has dots: no with_suffix
    if target.exists():
        target.unlink()
    files = sorted(p for p in out.rglob("*") if p.is_file())
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
        for path in files:
            archive.write(path, Path(out.name) / path.relative_to(out))
    return target


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--skip-engine", action="store_true", help="reuse the frozen engine")
    parser.add_argument("--skip-app", action="store_true", help="reuse the app built before")
    parser.add_argument("--skip-plugin", action="store_true", help="use the plugin built before")
    parser.add_argument("--no-test", action="store_true", help="do not run the smoke test")
    parser.add_argument("--no-zip", action="store_true", help="leave the folder unzipped")
    args = parser.parse_args()
    if sys.platform != "win32":
        fail("the application is built on Windows only")

    ver = version()
    frozen = WORK / "engine" / "saearth"
    if not args.skip_engine:
        frozen = freeze_engine()
    elif not (frozen / "saearth.exe").is_file():
        fail("--skip-engine: no frozen engine from an earlier run")
    app_exe = APP_EXE
    if not args.skip_app:
        app_exe = build_app()
    elif not app_exe.is_file():
        fail("--skip-app: no app executable from an earlier run")
    plugin_asi = PLUGIN_ASI
    if not args.skip_plugin:
        plugin_asi = build_plugin()
    elif not plugin_asi.is_file():
        fail("--skip-plugin: plugin/build/saearth.asi does not exist")

    out = assemble(frozen, app_exe, plugin_asi, ver)
    if not args.no_test:
        smoke_test(out, ver)
    size = sum(p.stat().st_size for p in out.rglob("*") if p.is_file())
    print(f"application folder: {out} ({size / 1e6:.0f} MB)", flush=True)
    if not args.no_zip:
        archive = zip_folder(out)
        print(f"archive: {archive} ({archive.stat().st_size / 1e6:.0f} MB)", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
