"""Engine configuration: where the library, the SA install and the work copy live.

Paths come from environment variables (or explicit arguments), never from hardcoded
locations. The SA install is read-only by rule; the work copy is the only game folder
the engine may write into.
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


@dataclass(frozen=True)
class Config:
    library: Path
    sa_install: Path | None
    work_copy: Path | None

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> Config:
        env = os.environ if env is None else env
        library = env.get(ENV_LIBRARY)
        return cls(
            library=Path(library) if library else _platform.default_library_dir(env),
            sa_install=_optional_path(env.get(ENV_SA_INSTALL)),
            work_copy=_optional_path(env.get(ENV_WORK_COPY)),
        )


def _optional_path(value: str | None) -> Path | None:
    return Path(value) if value else None
