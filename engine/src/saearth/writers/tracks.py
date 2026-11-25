"""San Andreas train tracks: ``data/paths/tracks.dat``, ``tracks2.dat``, ``tracks3.dat``,
``tracks4.dat``.

Format (checked against the four stock files of a PC 1.0 install, read only; the
reading code is in ``CTrain::ReadAndInterpretTrackFile`` at 0x6F55D0 of the 1.0 US
executable, see ``docs/research/trains.md``)::

    <node count>
    x y z flag          (one line per node, ``count`` lines)

Text, one record per line, lines ended by ``\\n`` (stock files use CRLF; the game reads
up to each ``\\n`` and ``sscanf`` skips the ``\\r``). An optional first line
``processed`` is skipped by the game; no stock file has it. ``x y z`` are metres in
world coordinates; the game stores each as ``int16(int64(v * 8))``, so positions are
kept to 1/8 m, truncated toward zero, and must lie inside -4096 .. 4095.875. ``flag``
is an integer: non-zero marks a station, read from ``tracks.dat`` only, into a fixed
array of six station positions.

Limits the game imposes (sources in ``docs/research/trains.md``):

- the whole file is loaded into a 46384-byte (0xB530) buffer;
- the distance along the track is the running 2-D (x, y) length, stored per node as
  ``uint16(3 * distance)``: the loop, closing segment included, must stay under
  65535 / 3 = 21845 m, and consecutive nodes must differ in plan or the game divides
  by zero when it interpolates;
- the track is always a loop: after the last node a train runs straight to node 0;
- at most six station flags in ``tracks.dat`` (more would overrun the array). With
  fewer, the remaining stock station coordinates stay in the array and the game puts a
  stop at whichever of our nodes is nearest to each of them, so a generated
  ``tracks.dat`` should flag exactly six nodes.

Stock statistics: 926, 300, 67 and 656 nodes; only ``tracks.dat`` has flags (six, all
1). Stock numbers are written like C's ``%g`` (six significant digits) except for 26
hand-edited ones such as ``1799.0``; a node read from a file keeps its text so the
stock files round-trip byte for byte. Nodes built in code are quantised to 1/8 m and
written exactly (at most three decimals).
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from ._text import TextFormatError, check_finite, fmt_float

PROCESSED = "processed"
FILE_NAMES = ("tracks.dat", "tracks3.dat", "tracks2.dat", "tracks4.dat")
"""The game's track ids 0..3 in this order: ``tracks.dat`` is track 0 (the only one
with random trains outside the San Francisco weather region and the only one whose
station flags are read), ``tracks3.dat`` is track 1 (random trams, only while the
camera is in the San Francisco weather region), ``tracks2.dat`` and ``tracks4.dat``
are tracks 2 and 3 (mission trains only)."""
MOD_DIR = Path("data") / "paths"
"""Where the files go inside a ModLoader mod folder (ModLoader overrides all four
by file name; std.data.md lists them as override-only, never merged)."""

BUFFER_BYTES = 0xB530
"""The game's load buffer for one track file (46384 bytes)."""
COORD_MIN = -4096.0
COORD_MAX = 32767 / 8
DISTANCE_SCALE = 3.0
MAX_LOOP_M = 65535 / DISTANCE_SCALE
"""Longest loop (2-D, closing segment included) whose per-node distance fits a u16."""
MIN_SEGMENT_M = 0.5
"""Shortest plan distance between consecutive nodes we write. The stored distance has a
resolution of 1/3 m; two nodes with the same stored distance make the game divide by
zero, so writing at least 0.5 m keeps every step at least one unit."""
MAX_STATIONS = 6
QUANTUM = 0.125


class TrackError(ValueError):
    """A track that the game cannot load or would misread; ``problems`` lists why."""

    def __init__(self, problems: Sequence[str]) -> None:
        super().__init__("; ".join(problems))
        self.problems = tuple(problems)


@dataclass(frozen=True, slots=True)
class TrackNode:
    x: float
    y: float
    z: float
    flag: int = 0
    """Non-zero marks a station (read from ``tracks.dat`` only)."""
    text: str | None = None
    """The node's line as read from a file (without the line end), kept so a file read
    and written again is byte-identical. Ignored unless it parses to these values."""


@dataclass(frozen=True, slots=True)
class TrackFile:
    nodes: tuple[TrackNode, ...]
    processed: bool = False
    """The file starts with a ``processed`` line (the game skips it)."""
    newline: str = "\r\n"
    count_text: str | None = None
    """The count line as read, for byte-identical round trips."""


def quantise(value: float) -> float:
    """What the game keeps of a coordinate: ``int16(int64(v * 8)) / 8`` (toward zero)."""
    return math.trunc(value * 8.0) / 8.0


def node(x: float, y: float, z: float, flag: int = 0) -> TrackNode:
    """A node at the position the game will use (each coordinate quantised)."""
    return TrackNode(quantise(x), quantise(y), quantise(z), flag)


def shifted(track: TrackFile, dz: float) -> TrackFile:
    """The same track with every node ``dz`` higher (quantised again), for a plan made
    in another height datum (the build plans in metres above sea level and writes game
    z = metres minus its datum). The x and y of each node are unchanged."""
    return TrackFile(
        tuple(node(n.x, n.y, n.z + dz, n.flag) for n in track.nodes),
        processed=track.processed,
        newline=track.newline,
    )


def _parse_line(line: str, line_no: int) -> TrackNode:
    parts = line.split()
    if len(parts) < 4:
        raise TextFormatError(f"line {line_no}: expected 'x y z flag', got {line!r}")
    try:
        x, y, z = (float(p) for p in parts[:3])
        flag = int(parts[3])
    except ValueError as exc:
        raise TextFormatError(f"line {line_no}: {exc}") from None
    for label, v in (("x", x), ("y", y), ("z", z)):
        check_finite(f"line {line_no} {label}", v)
    return TrackNode(x, y, z, flag, line)


def read_tracks(data: bytes | str) -> TrackFile:
    """Parse a track file. Extra lines after the counted nodes are ignored, as the game
    ignores them."""
    text = data.decode("latin-1") if isinstance(data, bytes) else data
    newline = "\r\n" if "\r\n" in text else "\n"
    lines = text.split("\n")
    lines = [ln[:-1] if ln.endswith("\r") else ln for ln in lines]
    i = 0
    processed = False
    if lines and lines[0].strip() == PROCESSED:
        processed = True
        i = 1
    if i >= len(lines):
        raise TextFormatError("track file has no count line")
    count_text = lines[i]
    try:
        count = int(count_text.split()[0])
    except (ValueError, IndexError):
        raise TextFormatError(f"line {i + 1}: bad node count {count_text!r}") from None
    body = lines[i + 1 : i + 1 + count]
    if len(body) < count or (len(lines) == i + 1 + count and count):
        # The game reads each node line up to its '\n': the last one must be ended.
        raise TextFormatError(f"track file has {count} nodes in its count line but fewer lines")
    nodes = tuple(_parse_line(ln, i + 2 + k) for k, ln in enumerate(body))
    return TrackFile(nodes, processed, newline, count_text)


def _num(v: float) -> str:
    if v == quantise(v):
        return fmt_float(v, 3)
    return f"{v:g}" if float(f"{v:g}") == v else repr(float(v))


def _line(n: TrackNode) -> str:
    if n.text is not None:
        try:
            parsed = _parse_line(n.text, 0)
        except TextFormatError:
            parsed = None
        if parsed is not None and (parsed.x, parsed.y, parsed.z, parsed.flag) == (
            n.x,
            n.y,
            n.z,
            n.flag,
        ):
            return n.text
    return f"{_num(n.x)} {_num(n.y)} {_num(n.z)} {int(n.flag)}"


def track_text(track: TrackFile) -> str:
    """The file text. Not checked; ``write_tracks`` checks first."""
    nl = track.newline
    out = []
    if track.processed:
        out.append(PROCESSED)
    count = track.count_text
    if count is None or count.split()[:1] != [str(len(track.nodes))]:
        count = str(len(track.nodes))
    out.append(count)
    out.extend(_line(n) for n in track.nodes)
    return nl.join(out) + nl


def loop_length(nodes: Sequence[TrackNode]) -> float:
    """The 2-D length the game computes: every segment plus the closing one, on the
    stored (quantised) positions."""
    total = 0.0
    n = len(nodes)
    for i in range(n):
        a, b = nodes[i], nodes[(i + 1) % n]
        total += math.hypot(quantise(b.x) - quantise(a.x), quantise(b.y) - quantise(a.y))
    return total


def check_track(track: TrackFile, *, track_id: int = 0, stock_ok: bool = False) -> list[str]:
    """Problems that would break the game's reading of this file. ``stock_ok`` relaxes
    the rules stock files break harmlessly (they have plan steps under 0.5 m)."""
    problems: list[str] = []
    nodes = track.nodes
    if len(nodes) < 3:
        problems.append(f"{len(nodes)} nodes; a track needs at least 3 (it is a loop)")
    size = len(track_text(track).encode("latin-1"))
    if size > BUFFER_BYTES:
        problems.append(f"file is {size} bytes; the game reads at most {BUFFER_BYTES}")
    for k, n in enumerate(nodes):
        for label, v in (("x", n.x), ("y", n.y), ("z", n.z)):
            if not math.isfinite(v) or not COORD_MIN <= v <= COORD_MAX:
                problems.append(f"node {k}: {label} {v} is outside {COORD_MIN}..{COORD_MAX}")
    if nodes:
        length = loop_length(nodes)
        if length >= MAX_LOOP_M:
            problems.append(
                f"loop is {length:.0f} m; the most the game can hold is {MAX_LOOP_M:.0f}"
            )
        q = [(quantise(n.x), quantise(n.y)) for n in nodes]
        dist = 0.0
        last_stored = -1
        for k in range(len(nodes)):
            stored = int(DISTANCE_SCALE * dist)
            if stored <= last_stored and k:
                problems.append(f"node {k}: same stored distance as node {k - 1} (no plan step)")
            last_stored = stored
            step = math.dist(q[k], q[(k + 1) % len(q)])
            if not stock_ok and step < MIN_SEGMENT_M:
                problems.append(f"node {k}: next node only {step:.2f} m away in plan")
            dist += step
    flagged = sum(1 for n in nodes if n.flag)
    if track_id == 0 and flagged > MAX_STATIONS:
        problems.append(f"{flagged} station flags; the game has room for {MAX_STATIONS}")
    return problems


def write_tracks(path: Path, track: TrackFile, *, track_id: int = 0) -> None:
    """Check and write one track file (bytes exactly as ``track_text``)."""
    problems = check_track(track, track_id=track_id)
    if problems:
        raise TrackError(problems)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(track_text(track).encode("latin-1"))


def placeholder_loop(corner: tuple[float, float] = (4000.0, 4000.0), z: float = 0.0) -> TrackFile:
    """A tiny closed loop far outside any playable area, for track files a map does not
    use. The game must find nodes in every file (an empty file would make the random
    tram generator divide by zero), and the stock files would put stock tracks into our
    map, so all four files are always written."""
    cx, cy = corner
    pts = ((0.0, 0.0), (20.0, 0.0), (20.0, 20.0), (0.0, 20.0))
    return TrackFile(tuple(node(cx + dx, cy + dy, z) for dx, dy in pts))
