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
    assert done.stdout.strip() == f"saearth {__version__}"


def test_no_command_prints_help(capsys: pytest.CaptureFixture[str]) -> None:
    assert main([]) == EXIT_OK
    out = capsys.readouterr().out
    for command in ("analyze", "build", "mcp", "serve", "maps"):
        assert command in out


@pytest.mark.parametrize("command", ["analyze", "build"])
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
