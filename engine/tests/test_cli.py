from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from saearth import __version__
from saearth.cli.main import EXIT_ERROR, EXIT_NOT_IMPLEMENTED, EXIT_OK, main
from saearth.config import ENV_LIBRARY

REPO_ROOT = Path(__file__).resolve().parents[2]
LOCK_HAVEN = REPO_ROOT / "recipes" / "lock-haven-pa.json"


def test_version_through_the_real_entry_point() -> None:
    done = subprocess.run(
        [sys.executable, "-m", "saearth", "--version"], capture_output=True, text=True, check=True
    )
    assert done.stdout.strip().startswith(f"saearth {__version__} (texture encoder: ")


def test_no_command_prints_help(capsys: pytest.CaptureFixture[str]) -> None:
    assert main([]) == EXIT_OK
    out = capsys.readouterr().out
    for command in ("analyze", "build", "mcp", "serve", "maps"):
        assert command in out


@pytest.mark.parametrize("command", ["analyze"])
def test_stubs_say_so(command: str, capsys: pytest.CaptureFixture[str]) -> None:
    assert main([command, str(LOCK_HAVEN)]) == EXIT_NOT_IMPLEMENTED
    assert "not implemented yet" in capsys.readouterr().err


def test_maps_create_and_list(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    library = str(tmp_path / "library")
    assert main(["--library", library, "maps", "create", str(LOCK_HAVEN)]) == EXIT_OK
    assert json.loads(capsys.readouterr().out)["map_id"] == "lock-haven-pa"
    assert main(["--library", library, "maps", "list"]) == EXIT_OK
    maps = json.loads(capsys.readouterr().out)["maps"]
    assert [m["recipe"]["name"] for m in maps] == ["Lock Haven, PA"]


def test_library_comes_from_the_environment(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv(ENV_LIBRARY, str(tmp_path / "from-env"))
    assert main(["maps", "create", str(LOCK_HAVEN)]) == EXIT_OK
    capsys.readouterr()
    assert (tmp_path / "from-env" / "maps" / "lock-haven-pa").is_dir()


def test_bad_recipe_is_a_clean_error(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    bad = tmp_path / "bad.json"
    bad.write_text('{"name": "x", "center": [200, 0]}', encoding="utf-8")
    assert main(["--library", str(tmp_path / "lib"), "maps", "create", str(bad)]) == EXIT_ERROR
    assert "error" in capsys.readouterr().err


def test_serve_announces_its_port_and_exits_with_parent(tmp_path: Path) -> None:
    process = subprocess.Popen(
        [sys.executable, "-m", "saearth", "serve", "--exit-with-parent"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
        env={**os.environ, ENV_LIBRARY: str(tmp_path / "library")},
    )
    try:
        assert process.stdout is not None
        assert process.stdin is not None
        announcement = json.loads(process.stdout.readline())
        assert announcement["event"] == "listening"
        assert announcement["host"] == "127.0.0.1"
        assert announcement["port"] > 0
        process.stdin.close()
        assert process.wait(timeout=15) == EXIT_OK
    finally:
        if process.poll() is None:
            process.kill()


_WORKER_UNDER_PARENT_WATCH = """
import asyncio, sys, threading
from saearth import _platform
from saearth.rpc import server

if __name__ == "__main__":
    loop = asyncio.new_event_loop()
    server._watch_stdin(loop, asyncio.Event())
    threading.Event().wait(0.5)
    with _platform.process_context().Pool(1) as pool:
        print(pool.apply_async(int, ("3",)).get(30), flush=True)
"""


def test_worker_processes_start_while_the_parent_watch_waits(tmp_path: Path) -> None:
    """The app starts the engine with a pipe as its standard input and the engine waits
    on it; a worker process of a build must still start (on Windows it did not: every
    worker of the buildings stage waited for ever, with no load on the machine)."""
    script = tmp_path / "worker_under_watch.py"
    script.write_text(_WORKER_UNDER_PARENT_WATCH, encoding="utf-8", newline="\n")
    process = subprocess.Popen(
        [sys.executable, str(script)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True
    )
    try:
        assert process.stdout is not None
        assert process.stdin is not None
        # The input stays open while the worker starts, as the app holds it: closing
        # it would end the waiting read and hide the fault.
        assert process.stdout.readline().strip() == "3"
        process.stdin.close()
        process.wait(timeout=30)
    finally:
        if process.poll() is None:
            process.kill()


def test_setup_and_places_commands(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SAEARTH_SETTINGS", str(tmp_path / "settings.json"))
    monkeypatch.delenv("SAEARTH_SA_INSTALL", raising=False)
    monkeypatch.delenv("SAEARTH_WORK_COPY", raising=False)
    library = ["--library", str(tmp_path / "lib")]
    assert main([*library, "setup", "status"]) == 0
    status = json.loads(capsys.readouterr().out)
    assert status["items"][0]["id"] == "game_folder"
    assert main([*library, "setup", "game", str(tmp_path)]) == 1
    err = capsys.readouterr().err
    assert "does not look like San Andreas" in err
    assert "what to do:" in err
    assert main([*library, "places", "search", "51.8985, -8.4756"]) == 0
    assert json.loads(capsys.readouterr().out)["places"][0]["lat"] == 51.8985


def test_maps_rename_and_delete(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    library = str(tmp_path / "library")
    assert main(["--library", library, "maps", "create", str(LOCK_HAVEN)]) == EXIT_OK
    map_id = json.loads(capsys.readouterr().out)["map_id"]
    assert main(["--library", library, "maps", "rename", map_id, "Lock Haven 2"]) == EXIT_OK
    assert json.loads(capsys.readouterr().out)["recipe"]["name"] == "Lock Haven 2"
    assert main(["--library", library, "maps", "delete", map_id]) == EXIT_ERROR
    assert "--yes" in capsys.readouterr().err
    assert (tmp_path / "library" / "maps" / map_id).is_dir()
    assert main(["--library", library, "maps", "delete", map_id, "--yes"]) == EXIT_OK
    assert not (tmp_path / "library" / "maps" / map_id).exists()


def test_json_is_printed_as_utf8_whatever_the_console_encoding(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A map name in another script must not fail on a console that cannot encode it."""
    import io
    import sys

    from saearth.cli import main as cli_main

    raw = io.BytesIO()
    monkeypatch.setattr(sys, "stdout", io.TextIOWrapper(raw, encoding="cp1252"))
    cli_main._print_json({"name": "\u039d\u03b1\u03cd\u03c0\u03bb\u03b9\u03bf"})
    assert "\u039d\u03b1\u03cd\u03c0\u03bb\u03b9\u03bf" in raw.getvalue().decode("utf-8")
