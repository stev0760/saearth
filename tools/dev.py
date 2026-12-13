#!/usr/bin/env python3
"""Cross-platform dev task runner. Standard library only; any Python 3.10+ can run it.

    python tools/dev.py <task> [args...]

It manages the project virtual environment (.venv, Python 3.12) and runs every other
task inside it, so the commands are the same on Windows and Linux.
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ENGINE = ROOT / "engine"
APP = ROOT / "app"
PLUGIN = ROOT / "plugin"
NATIVE = ENGINE / "native"
LOCAL = ROOT / "local"
VENV = ROOT / ".venv"
ENV_FILE = LOCAL / "dev.env"
PYTHON_VERSION = "3.12"
WEB_ENGINE_PORT = 8765

PASSTHROUGH = ("test", "engine", "py", "workcopy", "plugin", "package")

IS_WINDOWS = sys.platform == "win32"
VENV_PYTHON = VENV / ("Scripts/python.exe" if IS_WINDOWS else "bin/python")

# Used when neither the environment nor local/dev.env sets them.
DEV_DEFAULTS = {
    "SAEARTH_LIBRARY": str(LOCAL / "library"),
    "SAEARTH_WORK_COPY": str(LOCAL / "work-copy"),
}


def dev_env() -> dict[str, str]:
    """Process environment, plus local/dev.env, plus the dev defaults."""
    env = dict(os.environ)
    if ENV_FILE.is_file():
        for line in ENV_FILE.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, _, value = line.partition("=")
            env.setdefault(key.strip(), value.strip())
    for key, value in DEV_DEFAULTS.items():
        env.setdefault(key, value)
    return env


def run(command: list[str], cwd: Path = ROOT) -> int:
    return subprocess.call(command, cwd=cwd, env=dev_env())


def need_venv() -> None:
    if not VENV_PYTHON.is_file():
        sys.exit("No virtual environment yet. Run: python tools/dev.py setup")


def venv_run(arguments: list[str], cwd: Path = ROOT) -> int:
    need_venv()
    return run([str(VENV_PYTHON), *arguments], cwd)


def find_python() -> list[str]:
    """A command that starts Python 3.12."""
    candidates = [["py", f"-{PYTHON_VERSION}"]] if IS_WINDOWS else []
    candidates += [[f"python{PYTHON_VERSION}"], ["python3"], ["python"]]
    probe = "import sys; print('%d.%d' % sys.version_info[:2])"
    for candidate in candidates:
        if shutil.which(candidate[0]) is None:
            continue
        done = subprocess.run([*candidate, "-c", probe], capture_output=True, text=True)
        if done.returncode == 0 and done.stdout.strip() == PYTHON_VERSION:
            return candidate
    sys.exit(f"Python {PYTHON_VERSION} was not found. Install it and try again.")


def pnpm() -> str:
    found = shutil.which("pnpm")
    if found is None:
        sys.exit("pnpm was not found. Install Node.js 22+ and pnpm, then try again.")
    return found


def task_setup(args: argparse.Namespace) -> int:
    """Create .venv and install the engine (and the app dependencies with --app)."""
    if not VENV_PYTHON.is_file():
        code = subprocess.call([*find_python(), "-m", "venv", str(VENV)])
        if code:
            return code
    code = venv_run(["-m", "pip", "install", "--quiet", "--upgrade", "pip"])
    code = code or venv_run(["-m", "pip", "install", "--quiet", "-e", f"{ENGINE}[dev]"])
    if code == 0:
        code = build_native(required=False)
    if code == 0 and args.app:
        code = run([pnpm(), "install"], APP)
    return code


def cargo() -> str | None:
    return shutil.which("cargo")


def build_native(required: bool) -> int:
    """Build engine/native (Rust) and install it into .venv as saearth_native.

    Without cargo this says so and, unless ``required``, carries on: the engine then
    uses its pure-Python texture encoder, which gives the same bytes, only slower.
    """
    if cargo() is None:
        print(
            "cargo was not found, so the native module (engine/native) was not built; "
            "the engine uses its Python texture encoder (same output, slower). "
            "Install Rust from https://rustup.rs and run: python tools/dev.py native"
        )
        return 1 if required else 0
    print("Building the native module (engine/native) with maturin...")
    return venv_run(["-m", "pip", "install", "--quiet", "--force-reinstall", str(NATIVE)])


def task_native(args: argparse.Namespace) -> int:
    """Build the Rust native module (engine/native) into .venv; needs cargo."""
    if args.remove:
        return venv_run(["-m", "pip", "uninstall", "--yes", "saearth-native"])
    return build_native(required=True)


def native_check() -> int:
    """cargo fmt, clippy and test for engine/native, when cargo is present."""
    cargo_cmd = cargo()
    if cargo_cmd is None:
        print("cargo was not found: skipping the Rust checks of engine/native.")
        return 0
    env = dev_env()
    env["PYO3_PYTHON"] = str(VENV_PYTHON)
    steps = [
        [cargo_cmd, "fmt", "--check"],
        [cargo_cmd, "clippy", "--all-targets", "--", "-D", "warnings"],
        [cargo_cmd, "clippy", "--all-targets", "--features", "python", "--", "-D", "warnings"],
        [cargo_cmd, "test", "--release", "--quiet"],
    ]
    for step in steps:
        code = subprocess.call(step, cwd=NATIVE, env=env)
        if code:
            return code
    return 0


def task_test(args: argparse.Namespace) -> int:
    """Run the engine tests. Extra arguments go to pytest."""
    return venv_run(["-m", "pytest", *args.rest], ENGINE)


def ruff(*arguments: str) -> int:
    """Run ruff over the engine, then over the dev scripts with the same settings."""
    scripts = [
        f"--config={ENGINE / 'pyproject.toml'}",
        str(ROOT / "tools"),
        str(PLUGIN / "build.py"),
    ]
    code = venv_run(["-m", "ruff", *arguments, "."], ENGINE)
    return venv_run(["-m", "ruff", *arguments, *scripts], ROOT) or code


def task_lint(args: argparse.Namespace) -> int:
    """Lint and check formatting."""
    del args
    code = ruff("check")
    return ruff("format", "--check") or code


def task_fmt(args: argparse.Namespace) -> int:
    """Format the code and apply safe lint fixes."""
    del args
    code = ruff("format")
    return ruff("check", "--fix") or code


def task_typecheck(args: argparse.Namespace) -> int:
    """Type-check the engine."""
    del args
    return venv_run(["-m", "mypy"], ENGINE)


def task_check(args: argparse.Namespace) -> int:
    """Lint, type-check and test: what CI runs."""
    args.rest = []
    code = task_lint(args) or task_typecheck(args) or native_check() or task_test(args)
    if code == 0:
        # Say which encoder the tests ran with: the native gate skips without the module.
        venv_run(
            [
                "-c",
                "from saearth.writers import _txd_codec as c; print('DXT encoder:', c.backend())",
            ]
        )
    return code


def task_engine(args: argparse.Namespace) -> int:
    """Run the saearth command line, for example: dev.py engine maps list"""
    return venv_run(["-m", "saearth", *args.rest])


def task_py(args: argparse.Namespace) -> int:
    """Run a Python script inside the project environment, e.g. a spike builder."""
    return venv_run(args.rest)


def task_app(args: argparse.Namespace) -> int:
    """Run an app script: dev (desktop app), web (UI in a browser), check, build."""
    scripts = {
        "dev": ["tauri", "dev"],
        "web": ["dev"],
        "check": ["check"],
        "build": ["tauri", "build"],
    }
    need_venv()
    env = dev_env()
    # The desktop shell starts the engine itself, from this interpreter.
    env["SAEARTH_PYTHON"] = str(VENV_PYTHON)
    command = [pnpm(), *scripts[args.script], *args.rest]
    if args.script != "web":
        return subprocess.call(command, cwd=APP, env=env)

    # Browser mode has no shell, so run the engine here on a fixed local port.
    env["VITE_ENGINE_URL"] = f"ws://127.0.0.1:{WEB_ENGINE_PORT}"
    engine = subprocess.Popen(
        [str(VENV_PYTHON), "-m", "saearth", "serve", "--port", str(WEB_ENGINE_PORT)],
        cwd=ROOT,
        env=env,
        stdout=subprocess.DEVNULL,
    )
    try:
        return subprocess.call(command, cwd=APP, env=env)
    except KeyboardInterrupt:
        return 0
    finally:
        engine.terminate()
        engine.wait()


def task_workcopy(args: argparse.Namespace) -> int:
    """Create or inspect the game work copy (see tools/workcopy.py)."""
    return venv_run([str(ROOT / "tools" / "workcopy.py"), *args.rest])


def task_plugin(args: argparse.Namespace) -> int:
    """Build the runtime plugin. Windows only."""
    return venv_run([str(PLUGIN / "build.py"), *args.rest])


def task_package(args: argparse.Namespace) -> int:
    """Build the Windows application folder and zip (see tools/package.py)."""
    return venv_run([str(ROOT / "tools" / "package.py"), *args.rest])


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    tasks = parser.add_subparsers(title="tasks", metavar="<task>", required=True)

    def add(name: str, handler, passthrough: bool = False) -> argparse.ArgumentParser:  # type: ignore[no-untyped-def]
        sub = tasks.add_parser(name, help=handler.__doc__)
        sub.set_defaults(handler=handler, rest=[])
        if passthrough:
            sub.add_argument("rest", nargs=argparse.REMAINDER, help="passed through")
        return sub

    add("setup", task_setup).add_argument(
        "--app", action="store_true", help="also install the app dependencies with pnpm"
    )
    add("test", task_test, passthrough=True)
    add("lint", task_lint)
    add("fmt", task_fmt)
    add("typecheck", task_typecheck)
    add("check", task_check)
    add("native", task_native).add_argument(
        "--remove", action="store_true", help="uninstall it (the engine falls back to Python)"
    )
    add("engine", task_engine, passthrough=True)
    add("py", task_py, passthrough=True)
    app = tasks.add_parser("app", help=task_app.__doc__)
    app.add_argument("script", choices=["dev", "web", "check", "build"])
    app.add_argument("rest", nargs=argparse.REMAINDER)
    app.set_defaults(handler=task_app)
    add("workcopy", task_workcopy, passthrough=True)
    add("plugin", task_plugin, passthrough=True)
    add("package", task_package, passthrough=True)

    # Pass-through tasks take their arguments verbatim, including ones that look
    # like options (dev.py engine --version), which argparse would otherwise claim.
    argv = sys.argv[1:]
    if argv and argv[0] in PASSTHROUGH:
        args = parser.parse_args(argv[:1])
        args.rest = argv[1:]
    elif len(argv) > 1 and argv[0] == "app":
        args = parser.parse_args(argv[:2])
        args.rest = argv[2:]
    else:
        args = parser.parse_args(argv)
    return int(args.handler(args))


if __name__ == "__main__":
    raise SystemExit(main())
