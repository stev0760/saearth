from __future__ import annotations

import os
from pathlib import Path

import pytest

from saearth.api import EngineContext
from saearth.config import ENV_SA_INSTALL, Config
from saearth.library import Library

REPO_ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def library(tmp_path: Path) -> Library:
    return Library(tmp_path / "library")


@pytest.fixture
def ctx(library: Library) -> EngineContext:
    return EngineContext(Config(library=library.root, sa_install=None, work_copy=None), "test")


@pytest.fixture
def sa_install() -> Path:
    """The SA install of the developer. Tests using it are skipped when it is not set,
    so CI never needs game files (rule 1)."""
    value = os.environ.get(ENV_SA_INSTALL)
    if not value or not Path(value).is_dir():
        pytest.skip(f"{ENV_SA_INSTALL} is not set")
    return Path(value)
