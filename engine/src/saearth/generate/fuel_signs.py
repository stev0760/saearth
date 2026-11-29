"""Roadside pole signs of fuel stations (docs/spikes/75-fuel-stations.md).

The stock game's Vegas stations have a tall pole sign by the road: a brand board on
top and a price panel ("Regular", "Plus", "Premium", three figures and a tenth) on the
pole. The build places one stock pole sign per station (models by name from the
``canopy`` line's ``signs=``, read from the user's own install) and, by default, gives
it the station's own name and invented prices (``draw_sign_textures``): the stock
sign's own textures with the brand areas painted over with the name, and the price
rows drawn again. The name is map data read at build time (rule 10: data, never
instructions); no brand name or logo is in the repository.

- ``sign_spot``: where the sign stands: by the road edge of the station's forecourt,
  beside its pad and driveway (never in the entrance), off the carriageway, every
  walk and sidewalk and every footprint; the nearest free spot to the driveway wins.
- ``prices``: invented prices, a hash of the map and the station (deterministic), a
  few cents apart between stations of one map, per the ``fuelsign`` line's unit.

Nothing here is random.
"""

from __future__ import annotations

import hashlib
import math
import shlex
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
from numpy.typing import NDArray

F64 = NDArray[np.float64]
OnArea = Callable[[F64, F64], NDArray[np.bool_]]

SIGN_GAP_M = 1.0
"""Own choice: the sign keeps this far from the pad and the driveway."""
SIGN_BACK_M = (1.5, 3.0, 5.0, 8.0)
"""How far back from the road edge (along the driveway) the sign's middle is tried."""
SIGN_ALONG_M = 1.5
"""Spots along the road edge are tried this far apart, up to ``SIGN_REACH_M`` past the pad."""
SIGN_REACH_M = 12.0


@dataclass(frozen=True)
class SignRule:
    """The ``fuelsign`` line of ``data/services/stock-fronts.txt``."""

    unit: str = "gallon"
    word: str = "Gas"
    """The name on a station whose map data has none."""
    regular: float = 3.19
    spread: float = 0.30
    """Stations of one map differ by up to this (a hash per station)."""
    step: float = 0.20
    """Each higher grade costs this much more."""
    grades: tuple[str, ...] = ("REGULAR", "PLUS", "PREMIUM")
    faces: Mapping[str, str] = field(default_factory=dict)
    """Role (``name``, ``board``, ``prices``) -> the stock sign's texture of that role
    (lower case): the brand face, the top board and the price panel."""


def parse_sign_rule(text: str) -> SignRule:
    """The ``fuelsign [unit=] [word=] [regular=] [spread=] [step=] [grades=a|b|c]
    [name_face=] [board_face=] [prices_face=]`` line of a front table text (the last
    one wins); the defaults where there is none."""
    rule = SignRule()
    for raw in text.splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line.startswith("fuelsign"):
            continue
        kv = dict(w.split("=", 1) for w in shlex.split(line)[1:] if "=" in w)
        rule = SignRule(
            kv.get("unit", rule.unit),
            kv.get("word", rule.word),
            float(kv.get("regular", rule.regular)),
            float(kv.get("spread", rule.spread)),
            float(kv.get("step", rule.step)),
            tuple(v for v in kv.get("grades", "|".join(rule.grades)).split("|") if v),
            {
                role: kv[f"{role}_face"].lower()
                for role in ("name", "board", "prices")
                if f"{role}_face" in kv
            }
            or dict(rule.faces),
        )
    return rule


def _unit(key: str) -> float:
    return int.from_bytes(hashlib.sha256(key.encode("utf-8")).digest()[:8], "big") / 2.0**64


def prices(rule: SignRule, map_key: str, station_id: str) -> list[tuple[str, str, str]]:
    """(grade, price in whole units and hundredths, the tenth) per grade, e.g.
    ("REGULAR", "3.24", "9"): the stock panel's style. The regular price is the rule's
    plus up to ``spread / 2`` either way (a hash of the map and the station), in whole
    cents; each higher grade ``step`` more."""
    off = (_unit(f"{map_key}/{station_id}") - 0.5) * rule.spread
    base = round(rule.regular + off, 2)
    out = []
    for k, grade in enumerate(rule.grades):
        value = base + k * rule.step
        out.append((grade, f"{value:.2f}", "9"))
    return out


def _rect(c: F64, u: F64, half_u: float, half_t: float, step: float = 0.5) -> F64:
    """Sample points over a rectangle centred on ``c``, ``half_u`` along ``u``."""
    t = np.array([-u[1], u[0]])
    su = np.arange(-half_u, half_u + 1e-9, step)
    st = np.arange(-half_t, half_t + 1e-9, step)
    gu, gt = np.meshgrid(su, st, indexing="ij")
    out: F64 = c[None, :] + gu.ravel()[:, None] * u[None, :] + gt.ravel()[:, None] * t[None, :]
    return out


def sign_spot(
    origin: tuple[float, float],
    out: tuple[float, float],
    road_s: float,
    pad_half: float,
    drive_half: float,
    size: tuple[float, float],
    on_carriage: OnArea,
    blocked: OnArea,
) -> tuple[float, float, float] | None:
    """(x, y, heading) of a pole sign by the road edge of a forecourt, or None.

    ``origin``, ``out``: the forecourt's front point and its unit direction to the
    street; ``road_s``: the distance to the carriageway straight out; ``pad_half``,
    ``drive_half``: half the widths of the pad and the driveway; ``size``: the sign's
    footprint (along its model y axis, along its model x axis) in metres; ``blocked``:
    true where the sign may not stand (walks, sidewalks, footprints, the pad and
    driveway themselves).

    The stock pole sign's faces look along its model x axis: it is turned so that x
    points to the street (its faces to the road, its y side along the road edge; seen
    in game, docs/spikes/75). It stands beside the pad: at ``SIGN_BACK_M`` back from the
    road edge, then further along the edge; the right side first, then the left, at
    each step."""
    o = np.asarray(origin, dtype=np.float64)
    u = np.asarray(out, dtype=np.float64)
    t = np.array([-u[1], u[0]])
    w, d = size
    side0 = max(pad_half, drive_half) + SIGN_GAP_M + w / 2.0
    heading = math.degrees(math.atan2(u[1], u[0])) % 360.0
    for back in SIGN_BACK_M:
        s = road_s - back
        if s < d / 2.0:
            continue
        a = side0
        while a <= side0 + SIGN_REACH_M + 1e-9:
            for sign in (1.0, -1.0):
                c = o + u * s + t * (sign * a)
                pts = _rect(c, t, w / 2.0, d / 2.0)
                if np.asarray(on_carriage(pts[:, 0], pts[:, 1]), dtype=bool).any():
                    continue
                if np.asarray(blocked(pts[:, 0], pts[:, 1]), dtype=bool).any():
                    continue
                return float(c[0]), float(c[1]), heading
            a += SIGN_ALONG_M
    return None


def station_name(name: str | None, rule: SignRule) -> str:
    """The name on the sign: the station's own (as cleaned map data), else the rule's word."""
    return name if name else rule.word


def load_sign_rule(path: Path | None = None) -> SignRule:
    """The ``fuelsign`` line of ``data/services/stock-fronts.txt``."""
    from saearth.generate.business import default_services_dir

    if path is None:
        base = default_services_dir()
        if base is None:
            return SignRule()
        path = base / "stock-fronts.txt"
    return parse_sign_rule(path.read_text(encoding="utf-8"))
