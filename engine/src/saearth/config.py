"""Engine configuration: where the library, the SA install and the work copy live.

Paths come from environment variables (or explicit arguments), never from hardcoded
locations. The SA install is read-only by rule; the work copy is the only game folder
the engine may write into.

The game folder and the work copy can also be chosen in the app; those choices are
kept in the per-user settings file (``saearth.settings``). An environment variable,
when set, wins over the settings file. Because the app can change the settings while
the engine runs, read them through ``saearth.settings.resolve`` at call time rather
than from this object.
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from saearth import _platform

ENV_LIBRARY = "SAEARTH_LIBRARY"
ENV_SA_INSTALL = "SAEARTH_SA_INSTALL"
ENV_WORK_COPY = "SAEARTH_WORK_COPY"
ENV_SETTINGS = "SAEARTH_SETTINGS"
ENV_PLUGIN = "SAEARTH_PLUGIN_ASI"


@dataclass(frozen=True)
class Config:
    library: Path
    sa_install: Path | None
    """From the environment only; see ``saearth.settings.resolve`` for the effective one."""
    work_copy: Path | None
    """From the environment only; see ``saearth.settings.resolve``."""
    settings_path: Path | None = None
    """The per-user settings file; None: no settings file (tests, one-off CLI calls)."""
    plugin_asi: Path | None = None
    """A built runtime plugin to install into the work copy, if set."""
    library_fixed: bool = True
    """The library folder was given from outside (``SAEARTH_LIBRARY``, ``--library``, a
    test): the user's settings file is not asked. False: ``library`` is the per-user
    default and the settings file may name another (``saearth.settings.library_dir``)."""

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> Config:
        env = os.environ if env is None else env
        library = env.get(ENV_LIBRARY)
        settings = env.get(ENV_SETTINGS)
        return cls(
            library=Path(library) if library else _platform.default_library_dir(env),
            sa_install=_optional_path(env.get(ENV_SA_INSTALL)),
            work_copy=_optional_path(env.get(ENV_WORK_COPY)),
            settings_path=Path(settings) if settings else _platform.default_settings_path(env),
            plugin_asi=_optional_path(env.get(ENV_PLUGIN)),
            library_fixed=bool(library),
        )


def _optional_path(value: str | None) -> Path | None:
    return Path(value) if value else None
