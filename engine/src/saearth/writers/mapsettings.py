"""The map's runtime settings for the plugin: ``saearth-map.ini`` next to gta_sa.exe.

The runtime plugin (``plugin/``) reads this file when the game starts. With no file
the game behaves as stock. Sections and keys today:

    [trains]
    freight_only=0|1        random trains are freight sets only (no Brown Streak)
    boxcars=0|1             with freight_only: box cars (stock freibox) mixed in
    max_speed_mps=<float>   cap on random train speed in metres per second, 0 = stock

The build writes it into the map folder; ``tools/workcopy.py spike`` puts it next to
the exe (it is not a ModLoader file). Plain ASCII, ``key=value``, ``#`` comments,
``\\n`` line ends. The plugin ignores keys it does not know.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path

FILE_NAME = "saearth-map.ini"


class MapSettingsError(ValueError):
    pass


@dataclass(frozen=True)
class TrainSettings:
    freight_only: bool = False
    """Stock: random trains rotate through three freight and five passenger sets."""
    boxcars: bool = False
    """With ``freight_only``: the five replaced sets carry box cars as well as flat cars
    (the stock ``freibox`` model, in no stock set; seen working in game)."""
    max_speed_mps: float = 0.0
    """0 keeps the stock speeds (random trains cruise at 15 to 44 game units)."""


@dataclass(frozen=True)
class MapSettings:
    trains: TrainSettings = TrainSettings()

    @property
    def is_stock(self) -> bool:
        return self == MapSettings()


def _num(v: float) -> str:
    text = f"{v:.3f}".rstrip("0").rstrip(".")
    return text or "0"


def settings_text(settings: MapSettings) -> str:
    t = settings.trains
    if not math.isfinite(t.max_speed_mps) or t.max_speed_mps < 0:
        raise MapSettingsError(f"max_speed_mps must be 0 or positive: {t.max_speed_mps}")
    lines = [
        "# SAndbox Earth map settings, read by the runtime plugin (saearth.asi).",
        "# Delete this file, or set the values to 0, for stock behaviour.",
        "[trains]",
        f"freight_only={1 if t.freight_only else 0}",
        f"boxcars={1 if t.boxcars else 0}",
        f"max_speed_mps={_num(t.max_speed_mps)}",
    ]
    return "\n".join(lines) + "\n"


def read_settings(text: str) -> MapSettings:
    section = ""
    freight = False
    boxcars = False
    speed = 0.0
    for number, raw in enumerate(text.splitlines(), 1):
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        if line.startswith("[") and line.endswith("]"):
            section = line[1:-1].strip().lower()
            continue
        if "=" not in line:
            raise MapSettingsError(f"line {number}: expected key=value, got {raw!r}")
        key, value = (part.strip() for part in line.split("=", 1))
        if section != "trains":
            continue
        try:
            if key == "freight_only":
                freight = int(value) != 0
            elif key == "boxcars":
                boxcars = int(value) != 0
            elif key == "max_speed_mps":
                speed = float(value)
        except ValueError:
            raise MapSettingsError(f"line {number}: bad value {value!r} for {key}") from None
    return MapSettings(TrainSettings(freight_only=freight, boxcars=boxcars, max_speed_mps=speed))


def write_settings(path: Path, settings: MapSettings) -> None:
    text = settings_text(settings)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode("ascii"))
