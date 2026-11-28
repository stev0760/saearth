"""2d effects ("2dfx") of a model: lights, particles and road-sign text, the data the
game reads from chunk 0x253F2F8 in a geometry's extension.

Layout (docs/research/stock-model-effects.md, measured on every stock DFF that has
one, and read in gta-reversed's ``2dEffect.cpp`` and the GTAMods wiki)::

    u32 count
    per entry: f32 x, y, z   u32 type   u32 data size   data

Only the types written here exist in this module, each with its fixed data size (an
unknown type or a wrong size makes the game skip or misread the rest, so ``encode``
refuses both):

- ``Light`` (type 0, 80 bytes): a corona and an optional point light and shadow.
- ``Particle`` (type 1, 24 bytes): a stock particle system by name (``effects.fxp``).
- ``RoadSign`` (type 7, 88 bytes): up to four lines of text the game draws from its
  sign font. Its position is in **world** coordinates, not the model's (measured on all
  489 stock signs, read in ``CustomRoadsignMgr``): one model per text, placed once.

Positions of lights and particles are in the model's own frame. ``decode`` reads the
same layout back (round-trip tests; also any stock chunk of these types).
"""

from __future__ import annotations

import math
import struct
from dataclasses import dataclass, field

CHUNK_2DFX = 0x253F2F8

TYPE_LIGHT = 0
TYPE_PARTICLE = 1
TYPE_ROADSIGN = 7

LIGHT_SIZE = 80
PARTICLE_SIZE = 24
ROADSIGN_SIZE = 88
NAME_FIELD = 24
SIGN_LINES = 4
SIGN_LINE_CHARS = 16

# Light flags1 bits.
LIGHT_CHECK_OBSTACLES = 0x01
LIGHT_NO_CORONA = 0x08
LIGHT_ONLY_LONG_DISTANCE = 0x10
LIGHT_AT_DAY = 0x20
LIGHT_AT_NIGHT = 0x40
# Light flags2 bits.
LIGHT_CHECK_DIRECTION = 0x08

SIGN_CHARS = frozenset(
    "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789!#$%&()*+-.:;<>?@[]^{|}~_"
)
"""Characters the sign font is known to map (the 86 of gta-reversed's table plus ``_``,
the stock texts' space). Others draw a blank cell or are untested."""
SIGN_COLOURS = {"white": 0, "black": 1, "grey": 2, "red": 3}
_SIGN_CHARS_CODE = {16: 0, 2: 1, 4: 2, 8: 3}


def _name(text: str, what: str) -> bytes:
    raw = text.encode("ascii")
    if len(raw) >= NAME_FIELD or not raw:
        raise ValueError(f"{what} must be 1 to {NAME_FIELD - 1} ASCII characters: {text!r}")
    return raw.ljust(NAME_FIELD, b"\x00")


def _unname(raw: bytes) -> str:
    return raw.split(b"\x00", 1)[0].decode("ascii", errors="replace")


@dataclass(frozen=True)
class Light:
    """A corona (and optional point light) at ``position`` in the model's frame.

    Defaults are a stock street lamp's (``lamppost1``, measured): warm orange, night
    only, steady, corona far clip 100, no point light (range 0) so a model's lights do
    not use the game's 32 point-light slots, corona textures ``coronastar`` and
    ``shad_exp`` from the stock ``particle.txd``."""

    position: tuple[float, float, float]
    colour: tuple[int, int, int, int] = (249, 145, 34, 200)
    corona_far_clip: float = 100.0
    point_light_range: float = 0.0
    corona_size: float = 1.5
    shadow_size: float = 0.0
    flash: int = 0
    reflection: bool = False
    flare: int = 0
    shadow_multiplier: int = 40
    flags1: int = LIGHT_AT_NIGHT
    corona_texture: str = "coronastar"
    shadow_texture: str = "shad_exp"
    shadow_z_distance: int = 0
    flags2: int = 0
    direction: tuple[int, int, int] = (0, 0, 100)

    def data(self) -> bytes:
        for c in self.colour:
            if not 0 <= c <= 255:
                raise ValueError(f"light colour {self.colour} must be 0..255")
        for v in self.direction:
            if not -128 <= v <= 127:
                raise ValueError(f"light direction {self.direction} must be signed bytes")
        for name, v in (
            ("flash", self.flash),
            ("flare", self.flare),
            ("shadow_multiplier", self.shadow_multiplier),
            ("flags1", self.flags1),
            ("shadow_z_distance", self.shadow_z_distance),
            ("flags2", self.flags2),
        ):
            if not 0 <= v <= 255:
                raise ValueError(f"light {name} must be a byte, got {v}")
        out = struct.pack(
            "<4B4f5B",
            *self.colour,
            self.corona_far_clip,
            self.point_light_range,
            self.corona_size,
            self.shadow_size,
            self.flash,
            int(self.reflection),
            self.flare,
            self.shadow_multiplier,
            self.flags1,
        )
        out += _name(self.corona_texture, "corona texture")
        out += _name(self.shadow_texture, "shadow texture")
        out += struct.pack("<BB3b2x", self.shadow_z_distance, self.flags2, *self.direction)
        assert len(out) == LIGHT_SIZE
        return out

    @staticmethod
    def parse(position: tuple[float, float, float], data: bytes) -> Light:
        if len(data) not in (LIGHT_SIZE, LIGHT_SIZE - 4):
            raise ValueError(f"light data of {len(data)} bytes")
        r, g, b, a, far, rng, size, shadow, flash, refl, flare, mult, f1 = struct.unpack_from(
            "<4B4f5B", data, 0
        )
        corona = _unname(data[25:49])
        shad = _unname(data[49:73])
        zd, f2 = struct.unpack_from("<BB", data, 73)
        direction = (0, 0, 100)
        if len(data) == LIGHT_SIZE:
            direction = struct.unpack_from("<3b", data, 75)
        return Light(
            position,
            (r, g, b, a),
            far,
            rng,
            size,
            shadow,
            flash,
            bool(refl),
            flare,
            mult,
            f1,
            corona,
            shad,
            zd,
            f2,
            direction,
        )


@dataclass(frozen=True)
class Particle:
    position: tuple[float, float, float]
    name: str

    def data(self) -> bytes:
        return _name(self.name, "particle name")

    @staticmethod
    def parse(position: tuple[float, float, float], data: bytes) -> Particle:
        if len(data) != PARTICLE_SIZE:
            raise ValueError(f"particle data of {len(data)} bytes")
        return Particle(position, _unname(data))


@dataclass(frozen=True)
class RoadSign:
    """Text the game draws on a board centred at ``position`` (WORLD coordinates).

    ``lines``: one to four lines, ``chars_per_line`` 2, 4, 8 or 16 characters each,
    ``_`` for a space (stock texts use it). ``size`` is the board (width, height) in
    metres; ``rotation`` degrees about x, y, z (the game turns z first, then x, then
    y; copy the stock convention, docs/research/stock-model-effects.md)."""

    position: tuple[float, float, float]
    size: tuple[float, float]
    rotation: tuple[float, float, float]
    lines: tuple[str, ...]
    chars_per_line: int = 16
    colour: str = "white"
    strict: bool = field(default=True, compare=False)
    """Refuse characters outside ``SIGN_CHARS``."""

    def flags(self) -> int:
        n = len(self.lines)
        if not 1 <= n <= SIGN_LINES:
            raise ValueError(f"a road sign has 1 to {SIGN_LINES} lines, got {n}")
        if self.chars_per_line not in _SIGN_CHARS_CODE:
            raise ValueError(f"chars_per_line must be 2, 4, 8 or 16, got {self.chars_per_line}")
        if self.colour not in SIGN_COLOURS:
            raise ValueError(f"sign colour must be one of {sorted(SIGN_COLOURS)}")
        return (
            (n % 4)
            | (_SIGN_CHARS_CODE[self.chars_per_line] << 2)
            | (SIGN_COLOURS[self.colour] << 4)
        )

    def data(self) -> bytes:
        flags = self.flags()
        text = b""
        for line in (*self.lines, *([""] * (SIGN_LINES - len(self.lines)))):
            if len(line) > SIGN_LINE_CHARS:
                raise ValueError(f"sign line longer than {SIGN_LINE_CHARS}: {line!r}")
            if self.strict:
                bad = sorted(set(line) - SIGN_CHARS)
                if bad:
                    raise ValueError(f"sign line {line!r} has characters the font lacks: {bad}")
            raw = line.encode("ascii")
            text += raw.ljust(SIGN_LINE_CHARS, b"_") if raw else b"\x00" * SIGN_LINE_CHARS
        for v in (*self.size, *self.rotation):
            if not math.isfinite(v):
                raise ValueError("road sign size and rotation must be finite")
        out = struct.pack("<2f3fH", *self.size, *self.rotation, flags) + text + b"\x00\x00"
        assert len(out) == ROADSIGN_SIZE
        return out

    @staticmethod
    def parse(position: tuple[float, float, float], data: bytes) -> RoadSign:
        if len(data) != ROADSIGN_SIZE:
            raise ValueError(f"road sign data of {len(data)} bytes")
        w, h, rx, ry, rz, flags = struct.unpack_from("<2f3fH", data, 0)
        n = flags & 3 or 4
        chars = {v: k for k, v in _SIGN_CHARS_CODE.items()}[(flags >> 2) & 3]
        colour = {v: k for k, v in SIGN_COLOURS.items()}[(flags >> 4) & 3]
        lines = []
        for i in range(n):
            raw = data[22 + i * SIGN_LINE_CHARS : 22 + (i + 1) * SIGN_LINE_CHARS]
            lines.append(raw.split(b"\x00", 1)[0].decode("ascii", errors="replace").rstrip("_"))
        return RoadSign(position, (w, h), (rx, ry, rz), tuple(lines), chars, colour, strict=False)


Effect = Light | Particle | RoadSign
_TYPES: dict[type, tuple[int, int]] = {
    Light: (TYPE_LIGHT, LIGHT_SIZE),
    Particle: (TYPE_PARTICLE, PARTICLE_SIZE),
    RoadSign: (TYPE_ROADSIGN, ROADSIGN_SIZE),
}


def encode_effects(effects: list[Effect] | tuple[Effect, ...]) -> bytes:
    """The 2dfx chunk body (count, then entries) for ``effects`` in the given order."""
    out = [struct.pack("<I", len(effects))]
    for e in effects:
        kind, size = _TYPES[type(e)]
        if not all(math.isfinite(v) for v in e.position):
            raise ValueError(f"effect position {e.position} is not finite")
        data = e.data()
        if len(data) != size:
            raise ValueError(f"effect data of {len(data)} bytes for type {kind}")
        out.append(struct.pack("<3fII", *e.position, kind, size) + data)
    return b"".join(out)


def decode_effects(body: bytes) -> list[Effect]:
    """Effects of a 2dfx chunk body (types 0, 1, 7; any other type is an error)."""
    if len(body) < 4:
        raise ValueError("2dfx body shorter than its count")
    (count,) = struct.unpack_from("<I", body, 0)
    offset = 4
    out: list[Effect] = []
    for _ in range(count):
        x, y, z, kind, size = struct.unpack_from("<3fII", body, offset)
        offset += 20
        data = body[offset : offset + size]
        offset += size
        pos = (x, y, z)
        if kind == TYPE_LIGHT:
            out.append(Light.parse(pos, data))
        elif kind == TYPE_PARTICLE:
            out.append(Particle.parse(pos, data))
        elif kind == TYPE_ROADSIGN:
            out.append(RoadSign.parse(pos, data))
        else:
            raise ValueError(f"2dfx type {kind} is not read here")
    if offset != len(body):
        raise ValueError(f"2dfx body has {len(body) - offset} bytes after its entries")
    return out
