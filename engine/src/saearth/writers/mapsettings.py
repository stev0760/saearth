"""The map's runtime settings for the plugin: ``saearth-map.ini`` next to gta_sa.exe.

The runtime plugin (``plugin/``) reads this file when the game starts. With no file
the game behaves as stock. Sections and keys today:

    [trains]
    freight_only=0|1        random trains are freight sets only (no Brown Streak)
    boxcars=0|1             with freight_only: box cars (stock freibox) mixed in
    max_speed_mps=<float>   cap on random train speed in metres per second, 0 = stock
    [streaming]
    memory_mb=<int>         the streaming budget (stock 50; ``DEFAULT_STREAMING_MB``)
    reserve_mb=<int>        address space the plugin keeps free: while less is free
                            (or the largest free block is small) it lowers the budget
                            to what is loaded (docs/spikes/26-businesses-and-signs.md)
    [weather]               (only when the map has a weather sequence)
    list=<64 ints>          weather type ids, written into all five of the game's
                            weather lists (saearth.model.weather_cycle)
    [saves]                 (only when the map names its saves)
    map=<map id>            the save folder is saearth-saves/<map>/<build> beside the
    build=<hex>             exe, so a build only ever sees its own saves
    gate_global=<offset>    the script global the plugin marks while that holds
    gate_value=<int>        (saearth.scm.houses)
    [edge]                  (only when the map guards its edge; docs/spikes/34)
    enabled=0|1             the plugin puts the player back inside
    min_x= min_y= max_x= max_y=   the playable box (game coordinates)
    margin_m=<float>        on the ground or water past the box by this much: back
    air_margin_m=<float>    in an aircraft: turned round this far out
    sea_margin_m=<float>    past an open-sea side (sea_sides) by this much: back
    sea_sides=<list>        sides left open to the stock ocean (south,east,north,west)
    safe_inset_m=<float>    the last safe position is only taken this far inside
    floor_z=<float>         below this game Z anywhere: back (fell through the world)
    safe_count=<n>, safe1=x,y,z,heading ...   fallback places on the roads inside
    [limits]                (only when the map needs a raised pool; docs/spikes/44)
    dummy_pool=<int>        the Dummys pool size the map was built for
    dummies=<int>           the dummies the map places (estimate at game start); the
                            plugin logs a problem when its running pool is smaller
    [traffic]               (only when the plugin mirrors the lanes; prototype BL-9b)
    mirror_lanes=0|1        traffic keeps left of each path line: the plugin points the
                            game's lane-width reads at a negated copy and swaps its
                            left and right turn codes (docs/research/left-hand-traffic.md)
    [clouds]                (only when the map's ground reaches the stock band)
    bottom_base=<float>     the lowest height of the game's bottom clouds, game Z (stock
                            160 m, the band 30 m deep); the plugin moves the band there
                            so it stays off the ground (saearth.generate.clouds,
                            docs/spikes/94)

The build writes it into the map folder; ``tools/workcopy.py spike`` puts it next to
the exe (it is not a ModLoader file). Plain ASCII, ``key=value``, ``#`` comments,
``\\n`` line ends. The plugin ignores keys it does not know.
"""

from __future__ import annotations

import math
import re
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


DEFAULT_STREAMING_MB = 384
"""The streaming budget asked for by default (docs/spikes/26): the 32-bit exe has 2 GB
of address space, and each megabyte the streamer keeps cost about 1.7 MB of it with
DXVK in the measured runs."""
DEFAULT_RESERVE_MB = 384
MIN_STREAMING_MB, MAX_STREAMING_MB = 50, 1536


@dataclass(frozen=True)
class StreamingSettings:
    memory_mb: int = DEFAULT_STREAMING_MB
    reserve_mb: int = DEFAULT_RESERVE_MB


@dataclass(frozen=True)
class WeatherSettings:
    types: tuple[int, ...] = ()
    """The map's weather sequence (64 type ids), empty for the stock lists."""


@dataclass(frozen=True)
class SaveSettings:
    map_id: str = ""
    build: str = ""
    gate_global: int = 0
    gate_value: int = 0

    @property
    def present(self) -> bool:
        return bool(self.map_id)


WEATHER_LIST_LENGTH = 64
MAX_WEATHER_TYPE = 22
_MAP_ID = re.compile(r"^[a-z0-9][a-z0-9-]{0,79}$")
_BUILD = re.compile(r"^[0-9a-f]{8,40}$")


EDGE_SIDES = ("south", "east", "north", "west")
MAX_SAFE_POINTS = 64


@dataclass(frozen=True)
class EdgeSettings:
    """The map's boundary for the plugin's teleport-back rule (docs/spikes/34)."""

    enabled: bool = False
    min_x: float = -3000.0
    min_y: float = -3000.0
    max_x: float = 3000.0
    max_y: float = 3000.0
    margin_m: float = 25.0
    air_margin_m: float = 150.0
    sea_margin_m: float = 1500.0
    sea_sides: tuple[str, ...] = ()
    safe_inset_m: float = 60.0
    floor_z: float = -100.0
    safe_points: tuple[tuple[float, float, float, float], ...] = ()
    """(x, y, z, heading degrees) in game coordinates."""


@dataclass(frozen=True)
class LimitSettings:
    dummy_pool: int = 0
    """The Dummys pool the map was built for (0: stock, no section written)."""
    dummies: int = 0
    """The dummies the map places, estimated at game start."""


@dataclass(frozen=True)
class TrafficSettings:
    mirror_lanes: bool = False
    """The plugin puts the lanes left of each path line (left-hand traffic, BL-9b)."""


@dataclass(frozen=True)
class CloudSettings:
    bottom_base_m: float = 0.0
    """The lowest height of the bottom clouds' band (game Z); 0 keeps the stock 160 m."""


MIN_CLOUD_BASE_M, MAX_CLOUD_BASE_M = 160.0, 3000.0


@dataclass(frozen=True)
class MapSettings:
    trains: TrainSettings = TrainSettings()
    streaming: StreamingSettings = StreamingSettings()
    weather: WeatherSettings = WeatherSettings()
    saves: SaveSettings = SaveSettings()
    edge: EdgeSettings = EdgeSettings()
    limits: LimitSettings = LimitSettings()
    traffic: TrafficSettings = TrafficSettings()
    clouds: CloudSettings = CloudSettings()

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
    m = settings.streaming
    if not MIN_STREAMING_MB <= m.memory_mb <= MAX_STREAMING_MB:
        raise MapSettingsError(
            f"streaming memory_mb must be {MIN_STREAMING_MB}..{MAX_STREAMING_MB}: {m.memory_mb}"
        )
    if not 0 <= m.reserve_mb <= 1024:
        raise MapSettingsError(f"streaming reserve_mb must be 0..1024: {m.reserve_mb}")
    lines = [
        "# SAndbox Earth map settings, read by the runtime plugin (saearth.asi).",
        "# Delete this file, or set the values to 0, for stock behaviour.",
        "[trains]",
        f"freight_only={1 if t.freight_only else 0}",
        f"boxcars={1 if t.boxcars else 0}",
        f"max_speed_mps={_num(t.max_speed_mps)}",
        "[streaming]",
        f"memory_mb={m.memory_mb}",
        f"reserve_mb={m.reserve_mb}",
    ]
    w = settings.weather
    if w.types:
        if len(w.types) != WEATHER_LIST_LENGTH or not all(
            isinstance(t, int) and 0 <= t <= MAX_WEATHER_TYPE for t in w.types
        ):
            raise MapSettingsError(
                f"the weather list needs {WEATHER_LIST_LENGTH} type ids 0..{MAX_WEATHER_TYPE}"
            )
        lines += ["[weather]", "list=" + ",".join(str(t) for t in w.types)]
    v = settings.saves
    if v.present:
        if not _MAP_ID.match(v.map_id) or not _BUILD.match(v.build):
            raise MapSettingsError(f"bad saves map id or build: {v.map_id!r} {v.build!r}")
        if v.gate_global % 4 or not 0 <= v.gate_global < 43800:
            raise MapSettingsError(f"bad save gate global {v.gate_global}")
        lines += [
            "[saves]",
            f"map={v.map_id}",
            f"build={v.build}",
            f"gate_global={v.gate_global}",
            f"gate_value={v.gate_value}",
        ]
    lines += _edge_lines(settings.edge)
    lim = settings.limits
    if lim.dummy_pool or lim.dummies:
        if not (0 < lim.dummy_pool <= 65535 and 0 <= lim.dummies <= lim.dummy_pool):
            raise MapSettingsError(
                f"limits: dummies {lim.dummies} must fit the pool {lim.dummy_pool} (1..65535)"
            )
        lines += ["[limits]", f"dummy_pool={lim.dummy_pool}", f"dummies={lim.dummies}"]
    if settings.traffic.mirror_lanes:
        lines += ["[traffic]", "mirror_lanes=1"]
    base = settings.clouds.bottom_base_m
    if base:
        if not (math.isfinite(base) and MIN_CLOUD_BASE_M < base <= MAX_CLOUD_BASE_M):
            raise MapSettingsError(
                f"clouds bottom_base must be 0 or above {MIN_CLOUD_BASE_M:.0f} up to "
                f"{MAX_CLOUD_BASE_M:.0f}: {base}"
            )
        lines += ["[clouds]", f"bottom_base={_num(base)}"]
    return "\n".join(lines) + "\n"


def _edge_lines(e: EdgeSettings) -> list[str]:
    if not e.enabled:
        return []
    nums = (e.min_x, e.min_y, e.max_x, e.max_y, e.margin_m, e.air_margin_m, e.sea_margin_m)
    if not all(math.isfinite(v) for v in (*nums, e.safe_inset_m, e.floor_z)):
        raise MapSettingsError("edge values must be finite")
    if not (e.min_x < e.max_x and e.min_y < e.max_y):
        raise MapSettingsError("edge box is empty")
    if any(v < 0 for v in nums[4:]) or e.safe_inset_m < 0:
        raise MapSettingsError("edge margins must be 0 or positive")
    if any(s not in EDGE_SIDES for s in e.sea_sides):
        raise MapSettingsError(f"edge sea sides must be of {EDGE_SIDES}: {e.sea_sides}")
    if len(e.safe_points) > MAX_SAFE_POINTS:
        raise MapSettingsError(f"at most {MAX_SAFE_POINTS} edge safe points")
    out = [
        "[edge]",
        "enabled=1",
        f"min_x={_num(e.min_x)}",
        f"min_y={_num(e.min_y)}",
        f"max_x={_num(e.max_x)}",
        f"max_y={_num(e.max_y)}",
        f"margin_m={_num(e.margin_m)}",
        f"air_margin_m={_num(e.air_margin_m)}",
        f"sea_margin_m={_num(e.sea_margin_m)}",
        f"sea_sides={','.join(e.sea_sides)}",
        f"safe_inset_m={_num(e.safe_inset_m)}",
        f"floor_z={_num(e.floor_z)}",
        f"safe_count={len(e.safe_points)}",
    ]
    for k, p in enumerate(e.safe_points, 1):
        if not all(math.isfinite(v) for v in p):
            raise MapSettingsError("edge safe points must be finite")
        out.append(f"safe{k}=" + ",".join(_num(v) for v in p))
    return out


def _read_edge(values: dict[str, str]) -> EdgeSettings:
    if not values or values.get("enabled", "0").strip() in ("", "0"):
        return EdgeSettings()
    default = EdgeSettings()
    try:
        count = int(values.get("safe_count", "0"))
        points = []
        for k in range(1, min(count, MAX_SAFE_POINTS) + 1):
            parts = [float(v) for v in values.get(f"safe{k}", "").split(",")]
            if len(parts) != 4:
                raise ValueError
            points.append((parts[0], parts[1], parts[2], parts[3]))
        return EdgeSettings(
            enabled=True,
            min_x=float(values.get("min_x", default.min_x)),
            min_y=float(values.get("min_y", default.min_y)),
            max_x=float(values.get("max_x", default.max_x)),
            max_y=float(values.get("max_y", default.max_y)),
            margin_m=float(values.get("margin_m", default.margin_m)),
            air_margin_m=float(values.get("air_margin_m", default.air_margin_m)),
            sea_margin_m=float(values.get("sea_margin_m", default.sea_margin_m)),
            sea_sides=tuple(v for v in values.get("sea_sides", "").split(",") if v),
            safe_inset_m=float(values.get("safe_inset_m", default.safe_inset_m)),
            floor_z=float(values.get("floor_z", default.floor_z)),
            safe_points=tuple(points),
        )
    except ValueError:
        raise MapSettingsError("bad [edge] value") from None


def read_settings(text: str) -> MapSettings:
    section = ""
    freight = False
    boxcars = False
    speed = 0.0
    memory = DEFAULT_STREAMING_MB
    reserve = DEFAULT_RESERVE_MB
    weather: tuple[int, ...] = ()
    saves: dict[str, str] = {}
    edge: dict[str, str] = {}
    limits: dict[str, str] = {}
    mirror_lanes = False
    cloud_base = 0.0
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
        if section == "weather" and key == "list":
            try:
                weather = tuple(int(v) for v in value.split(",") if v.strip())
            except ValueError:
                raise MapSettingsError(f"line {number}: bad weather list") from None
            continue
        if section == "saves":
            saves[key] = value
            continue
        if section == "edge":
            edge[key] = value
            continue
        if section == "limits":
            limits[key] = value
            continue
        if section == "traffic":
            if key == "mirror_lanes":
                try:
                    mirror_lanes = int(value) != 0
                except ValueError:
                    raise MapSettingsError(
                        f"line {number}: bad value {value!r} for {key}"
                    ) from None
            continue
        if section == "clouds":
            if key == "bottom_base":
                try:
                    cloud_base = float(value)
                except ValueError:
                    raise MapSettingsError(
                        f"line {number}: bad value {value!r} for {key}"
                    ) from None
            continue
        if section == "streaming":
            try:
                if key == "memory_mb":
                    memory = int(value)
                elif key == "reserve_mb":
                    reserve = int(value)
            except ValueError:
                raise MapSettingsError(f"line {number}: bad value {value!r} for {key}") from None
            continue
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
    try:
        save = SaveSettings(
            saves.get("map", ""),
            saves.get("build", ""),
            int(saves.get("gate_global", "0")),
            int(saves.get("gate_value", "0")),
        )
    except ValueError:
        raise MapSettingsError("bad [saves] value") from None
    return MapSettings(
        TrainSettings(freight_only=freight, boxcars=boxcars, max_speed_mps=speed),
        StreamingSettings(memory, reserve),
        WeatherSettings(weather),
        save,
        _read_edge(edge),
        _read_limits(limits),
        TrafficSettings(mirror_lanes),
        CloudSettings(cloud_base),
    )


def _read_limits(values: dict[str, str]) -> LimitSettings:
    try:
        return LimitSettings(int(values.get("dummy_pool", "0")), int(values.get("dummies", "0")))
    except ValueError:
        raise MapSettingsError("bad [limits] value") from None


def write_settings(path: Path, settings: MapSettings) -> None:
    text = settings_text(settings)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode("ascii"))
