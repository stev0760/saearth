"""The product version is one number: engine, app shell and app package must agree."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from saearth import __version__

ROOT = Path(__file__).resolve().parents[2]
SEMVER = re.compile(r"^\d+\.\d+\.\d+(-[0-9A-Za-z.-]+)?$")


def test_version_is_semver() -> None:
    assert SEMVER.match(__version__)


def test_app_versions_match_the_engine() -> None:
    app = ROOT / "app"
    if not app.is_dir():
        pytest.skip("app folder not present")
    package = json.loads((app / "package.json").read_text(encoding="utf-8"))
    tauri = json.loads((app / "src-tauri" / "tauri.conf.json").read_text(encoding="utf-8"))
    cargo = (app / "src-tauri" / "Cargo.toml").read_text(encoding="utf-8")
    cargo_version = re.search(r'^version = "([^"]+)"', cargo, re.M)
    assert cargo_version is not None
    assert package["version"] == __version__
    assert tauri["version"] == __version__
    assert cargo_version.group(1) == __version__
