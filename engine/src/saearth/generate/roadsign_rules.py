"""The road-sign rules: sign faces and the placement rules, read from data
(``data/presets/road-signs.txt``, the neutral default, then the regional preset's
``roadsign`` lines; docs/spikes/35-road-signs-and-names.md).

Every line is ``roadsign <section> [<name>] key=value ...``. A preset line replaces
the keys it names in the default's line of the same section and name, so a region
changes only what differs. No code here knows a country: the driving side, the
fallback control at junctions, the look of every face and the street-name blades are
all data. Faces are plain generated boards (shapes and colours, plain words) or a
stock texture by its look name in ``data/textures/stock-looks.txt`` (read from the
user's install at build time); no real-world agency design or shield is copied.
"""

from __future__ import annotations

import shlex
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from pathlib import Path

Rgb = tuple[int, int, int]

SHAPES = ("rect", "octagon", "triangle", "triangle_down", "diamond", "disc", "crossbuck")
SYMBOLS = ("", "bar", "arrow", "triangle", "tee")


class RoadSignRulesError(ValueError):
    pass


@dataclass(frozen=True)
class Face:
    """One sign face: its shape and size on the post, and its picture (a stock look,
    or drawn from ``board``, ``text``, ``border``, ``label`` and ``symbol``)."""

    name: str
    shape: str = "rect"
    width: float = 0.75
    height: float = 0.75
    look: str | None = None
    board: Rgb = (255, 255, 255)
    text: Rgb = (20, 20, 20)
    border: Rgb | None = None
    label: str = ""
    symbol: str = ""
    back: str | None = None
    """The face drawn on the back (a double-sided board), or None (plain back)."""


@dataclass(frozen=True)
class RoadSignRules:
    faces: Mapping[str, Face]
    sections: Mapping[str, Mapping[str, str]]
    abbreviations: Mapping[str, str] = field(default_factory=dict)

    def get(self, section: str, key: str, default: str) -> str:
        return self.sections.get(section, {}).get(key, default)

    def num(self, section: str, key: str, default: float) -> float:
        try:
            return float(self.get(section, key, str(default)))
        except ValueError as exc:
            raise RoadSignRulesError(f"roadsign {section} {key} must be a number") from exc

    def words(self, section: str, key: str, default: str = "") -> tuple[str, ...]:
        return tuple(w for w in self.get(section, key, default).split(",") if w)

    def colour(self, section: str, key: str, default: Rgb) -> Rgb:
        raw = self.sections.get(section, {}).get(key)
        return default if raw is None else _rgb(raw, f"roadsign {section} {key}")

    def face(self, name: str) -> Face:
        """A face by name; ``<face>:<value>`` is that face with ``{speed}`` in its label
        replaced by the value's number and ``{unit}`` by its unit ("25mph": 25, mph;
        "50": 50, km/h), named ``<face>_<value>`` (a model and texture name)."""
        base, sep, value = name.partition(":")
        if not sep:
            return self.faces[name]
        f = self.faces[base]
        digits = value.rstrip("abcdefghijklmnopqrstuvwxyz/")
        unit = value[len(digits) :] or "km/h"
        label = f.label.replace("{speed}", digits).replace("{unit}", unit)
        return replace(f, name=f"{base}_{value}", label=label)

    @property
    def right_hand(self) -> bool:
        side = self.get("traffic", "side", "right")
        if side not in ("right", "left"):
            raise RoadSignRulesError(f"roadsign traffic side must be right or left, got {side!r}")
        return side == "right"


def _rgb(text: str, at: str) -> Rgb:
    try:
        parts = [int(v) for v in text.split(",")]
    except ValueError as exc:
        raise RoadSignRulesError(f"{at}: colour {text!r} must be r,g,b") from exc
    if len(parts) != 3 or not all(0 <= c <= 255 for c in parts):
        raise RoadSignRulesError(f"{at}: colour {text!r} must be r,g,b in 0..255")
    return (parts[0], parts[1], parts[2])


def _lines(text: str, where: str) -> list[tuple[str, str, dict[str, str], str]]:
    out = []
    for n, raw in enumerate(text.splitlines(), 1):
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        words = shlex.split(line)
        if words[0] != "roadsign":
            continue
        at = f"{where}:{n}"
        if len(words) < 2:
            raise RoadSignRulesError(f"{at}: roadsign needs a section")
        section = words[1]
        name = ""
        rest = words[2:]
        if section == "face":
            if not rest or "=" in rest[0]:
                raise RoadSignRulesError(f"{at}: roadsign face needs a name")
            name, rest = rest[0], rest[1:]
        kv: dict[str, str] = {}
        for w in rest:
            if "=" not in w:
                raise RoadSignRulesError(f"{at}: {w!r} is not key=value")
            k, v = w.split("=", 1)
            kv[k] = v
        out.append((section, name, kv, at))
    return out


def _face(name: str, kv: Mapping[str, str], at: str) -> Face:
    shape = kv.get("shape", "rect")
    if shape not in SHAPES:
        raise RoadSignRulesError(f"{at}: face shape must be one of {SHAPES}")
    symbol = kv.get("symbol", "")
    if symbol not in SYMBOLS:
        raise RoadSignRulesError(f"{at}: face symbol must be one of {SYMBOLS}")
    w, _, h = kv.get("size", "0.75x0.75").partition("x")
    try:
        width, height = float(w), float(h)
    except ValueError as exc:
        raise RoadSignRulesError(f"{at}: size must be <w>x<h> metres") from exc
    if not (0.1 <= width <= 6.0 and 0.1 <= height <= 4.0):
        raise RoadSignRulesError(f"{at}: face size out of range")
    return Face(
        name,
        shape,
        width,
        height,
        kv.get("look") or None,
        _rgb(kv["board"], at) if "board" in kv else (255, 255, 255),
        _rgb(kv["text"], at) if "text" in kv else (20, 20, 20),
        _rgb(kv["border"], at) if "border" in kv else None,
        kv.get("label", ""),
        symbol,
        kv.get("back") or None,
    )


def parse_roadsign_rules(*texts: tuple[str, str]) -> RoadSignRules:
    """Rules from (text, where) pairs in order; a later line replaces the keys it names."""
    face_kv: dict[str, dict[str, str]] = {}
    face_at: dict[str, str] = {}
    sections: dict[str, dict[str, str]] = {}
    abbreviations: dict[str, str] = {}
    for text, where in texts:
        for section, name, kv, at in _lines(text, where):
            if section == "face":
                face_kv.setdefault(name, {}).update(kv)
                face_at[name] = at
            elif section == "abbreviate":
                abbreviations.update(kv)
            else:
                sections.setdefault(section, {}).update(kv)
    faces = {n: _face(n, kv, face_at[n]) for n, kv in sorted(face_kv.items())}
    for f in faces.values():
        if f.back is not None and f.back not in faces:
            raise RoadSignRulesError(f"face {f.name}: back face {f.back!r} is not defined")
    rules = RoadSignRules(faces, sections, dict(sorted(abbreviations.items())))
    rules.right_hand  # noqa: B018 - validates the side
    return rules


def default_rules_path() -> Path:
    from saearth.generate.building_preset import default_presets_dir

    base = default_presets_dir()
    if base is None:
        raise RoadSignRulesError("no presets folder (data/presets or SAEARTH_PRESETS_DIR)")
    return Path(base) / "road-signs.txt"


def load_roadsign_rules(preset_name: str | None) -> RoadSignRules:
    """The default rules with the regional preset's ``roadsign`` lines over them."""
    base = default_rules_path()
    texts = [(base.read_text(encoding="utf-8"), "road-signs")]
    if preset_name:
        p = base.parent / f"{preset_name}.txt"
        if p.is_file():
            texts.append((p.read_text(encoding="utf-8"), preset_name))
    return parse_roadsign_rules(*texts)
