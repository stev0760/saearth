"""Stairs that climb the real ground: the profile, the treads and risers, and the
drawn and collided geometry (private to ``saearth.generate.streetscape``).

A stair runs along a centre line (a mapped ``highway=steps`` way, a door walk, or the
few metres from a stoop down to the ground). Its walking surface:

- **Profile.** The ground along the line (``ground(x, y)``, the terrain or a road
  surface where there is one, plus pinned heights such as a porch deck) is lifted to
  its upper envelope of slope ``riser / tread``: the lowest line at or above the ground
  that is never steeper than a comfortable stair (``max over t of g(t) - m |s - t|``).
  Ground steeper than that is bridged, so the stair stands proud of it (its sides hang
  down to the ground) and the terrain never pokes through a tread. Where the envelope
  still stands above the ground at a mapped end, the stair runs on past the end, along
  its direction, until it meets the ground (at most ``extend_m``).
- **Flights and ramps.** Stretches of the envelope steeper than ``ramp_grade`` are
  flights; the rest are sloped walks at the envelope height. A flight of rise ``H``
  has ``ceil(H / riser)`` equal risers; a riser stands where the envelope reaches its
  level, so each tread lies at or above the envelope (and the ground) over its length.
- **Collision.** Stock stairs collide as one smooth ramp per flight with a stairs
  surface (seen in the stock collision: ``docs/spikes/23-streetscape-ground.md``), so
  the player and peds walk up without catching on risers. Here the ramp runs through the
  nosings (the front edge of each tread) and one tread out past the bottom riser.
- **Handrails** (drawn only) follow the ramp at ``rail_height_m``, on posts.

Heights are metres in the frame of the grid the ground sampler reads. Deterministic.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field

import numpy as np
from numpy.typing import NDArray

_interp = np._core.multiarray.interp  # type: ignore[attr-defined]
"""``np.interp`` for real values without its Python wrapper (it calls this function
with the same arguments, so the numbers are the same)."""

F64 = NDArray[np.float64]
Ground = Callable[[F64, F64], F64]

STATION_M = 0.1
"""Station spacing along the line for the profile."""
ON_GROUND_M = 0.02
"""An extension ends where the envelope comes within this of the ground."""
MIN_STEEP_RUN_M = 0.6
"""Gaps between steep stretches shorter than this join them into one flight."""
SIMPLIFY_M = 0.02
"""Collision and rail profiles are simplified to this vertical tolerance."""


@dataclass(frozen=True)
class StairSpec:
    riser_m: float = 0.17
    tread_m: float = 0.30
    ramp_grade: float = 0.08
    extend_m: float = 4.0
    lift_m: float = 0.06
    """Sloped walk stretches lie this far above the envelope (over the ground)."""

    @property
    def max_grade(self) -> float:
        return self.riser_m / self.tread_m


@dataclass(frozen=True)
class Tread:
    s0: float
    s1: float
    z: float


@dataclass(frozen=True, eq=False)
class StairPlan:
    s: F64
    """Stations (m) along the drawn line, from its start (an extension before the
    mapped start makes the first stations negative)."""
    xy: F64
    """(n, 2) centre-line points at the stations."""
    tangent: F64
    """(n, 2) unit directions at the stations."""
    ground: F64
    envelope: F64
    treads: tuple[Tread, ...]
    ramps: tuple[tuple[float, float], ...]
    """(s0, s1) stretches drawn as sloped walks."""
    collision: F64
    """(m, 2) (s, z) of the collision ramp profile, simplified."""
    extended_m: tuple[float, float] = (0.0, 0.0)
    """Metres run on past the (start, end) of the mapped line."""
    notes: tuple[str, ...] = field(default_factory=tuple)

    @property
    def rise_m(self) -> float:
        return float(self.envelope.max() - self.envelope.min()) if self.envelope.size else 0.0

    @property
    def risers(self) -> int:
        return len(self.treads)

    def surface(self, s: F64) -> F64:
        """The walking surface (treads and walks) at stations ``s``."""
        s = np.asarray(s, dtype=np.float64)
        z = np.interp(s, self.s, self.envelope) + 0.0
        for t in self.treads:
            z = np.where((s >= t.s0) & (s <= t.s1), t.z, z)
        return z

    def collision_z(self, s: F64) -> F64:
        return np.interp(
            np.asarray(s, dtype=np.float64), self.collision[:, 0], self.collision[:, 1]
        )

    def point(self, s: float) -> tuple[F64, F64]:
        """(xy, unit tangent) at station ``s``."""
        x = float(_interp(s, self.s, self.xy[:, 0]))
        y = float(_interp(s, self.s, self.xy[:, 1]))
        k = min(max(int(np.searchsorted(self.s, s)), 1), len(self.s) - 1)
        return np.array([x, y]), self.tangent[k - 1]


def resample(points: F64, step: float = STATION_M) -> tuple[F64, F64, F64]:
    """(s, xy, tangent) every ``step`` along a polyline (its own vertices kept)."""
    pts = np.asarray(points, dtype=np.float64)[:, :2]
    seg = np.hypot(*np.diff(pts, axis=0).T)
    keep = np.concatenate([[True], seg > 1e-6])
    pts = pts[keep]
    seg = np.hypot(*np.diff(pts, axis=0).T)
    cum = np.concatenate([[0.0], np.cumsum(seg)])
    n = max(2, math.ceil(cum[-1] / step) + 1)
    s = np.unique(np.concatenate([np.linspace(0.0, cum[-1], n), cum]))
    xy = np.column_stack([np.interp(s, cum, pts[:, 0]), np.interp(s, cum, pts[:, 1])])
    k = np.clip(np.searchsorted(cum, s, side="right") - 1, 0, len(seg) - 1)
    d = pts[k + 1] - pts[k]
    tangent = d / np.maximum(np.hypot(d[:, 0], d[:, 1]), 1e-9)[:, None]
    return s, xy, tangent


def upper_envelope(s: F64, z: F64, grade: float) -> F64:
    """The lowest profile at or above ``z`` that is nowhere steeper than ``grade``:
    ``max over t of z(t) - grade |s - t|`` (two passes over the stations)."""
    # On Python floats: the same IEEE double arithmetic and comparisons as on the
    # array's elements, without a NumPy scalar per step.
    out = np.asarray(z, dtype=np.float64).tolist()
    ds = np.diff(s).tolist()
    for i in range(1, len(out)):
        out[i] = max(out[i], out[i - 1] - grade * ds[i - 1])
    for i in range(len(out) - 2, -1, -1):
        out[i] = max(out[i], out[i + 1] - grade * ds[i])
    return np.array(out, dtype=np.float64)


def _intervals(mask: NDArray[np.bool_]) -> list[tuple[int, int]]:
    """Index ranges [a, b] (inclusive of b as the end station) of runs of True in the
    per-segment ``mask`` (segment i joins stations i and i + 1)."""
    out: list[tuple[int, int]] = []
    i = 0
    n = len(mask)
    while i < n:
        if not mask[i]:
            i += 1
            continue
        j = i
        while j + 1 < n and mask[j + 1]:
            j += 1
        out.append((i, j + 1))
        i = j + 1
    return out


def _simplify(p: F64, tol: float) -> F64:
    """Douglas-Peucker on (s, z) points by vertical distance."""
    if len(p) <= 2:
        return p
    keep = np.zeros(len(p), dtype=bool)
    keep[0] = keep[-1] = True
    stack = [(0, len(p) - 1)]
    while stack:
        a, b = stack.pop()
        if b <= a + 1:
            continue
        sa, za = p[a]
        sb, zb = p[b]
        t = (p[a + 1 : b, 0] - sa) / max(sb - sa, 1e-12)
        dev = np.abs(p[a + 1 : b, 1] - (za + t * (zb - za)))
        k = int(np.argmax(dev))
        if dev[k] > tol:
            m = a + 1 + k
            keep[m] = True
            stack += [(a, m), (m, b)]
    out: F64 = p[keep]
    return out


def _flight(s: F64, env: F64, a: int, b: int, riser: float) -> list[Tread]:
    """Treads of one monotone flight between stations a and b."""
    za, zb = float(env[a]), float(env[b])
    rise = zb - za
    if abs(rise) < 1e-6:
        return []
    n = max(1, math.ceil(abs(rise) / riser - 1e-6))
    seg_s = s[a : b + 1]
    seg_z = env[a : b + 1]
    if rise < 0:
        # Walk it from the top: the same rule mirrored.
        seg_s = seg_s[::-1]
        seg_z = seg_z[::-1]
        za, zb = zb, za
    mono = np.maximum.accumulate(seg_z)
    levels = za + (zb - za) * np.arange(n + 1) / n
    pos = np.interp(levels, mono, seg_s)
    pos[0], pos[-1] = seg_s[0], seg_s[-1]
    out = []
    for k in range(n):
        lo, hi = sorted((float(pos[k]), float(pos[k + 1])))
        if hi - lo < 1e-4:
            continue
        out.append(Tread(lo, hi, float(levels[k + 1])))
    return out


def plan_stair(
    points: F64,
    ground: Ground,
    spec: StairSpec,
    *,
    pins: Mapping[int, float] | None = None,
    extend: tuple[bool, bool] = (True, True),
) -> StairPlan:
    """The stair along ``points`` (see the module notes). ``pins`` raise the ground at
    vertex indices of ``points`` (a porch deck the stair starts from); ``extend`` allows
    running on past the (start, end) to reach the ground."""
    pts = np.asarray(points, dtype=np.float64)[:, :2]
    pts = pts[np.concatenate([[True], np.hypot(*np.diff(pts, axis=0).T) > 1e-6])]
    if len(pts) < 2:
        raise ValueError("a stair needs two distinct points")
    ext0 = spec.extend_m if extend[0] else 0.0
    ext1 = spec.extend_m if extend[1] else 0.0
    d0 = pts[0] - pts[1]
    d0 /= np.linalg.norm(d0)
    d1 = pts[-1] - pts[-2]
    d1 /= np.linalg.norm(d1)
    line = np.vstack([[pts[0] + d0 * ext0], pts, [pts[-1] + d1 * ext1]])
    s, xy, tangent = resample(line)
    s = s - ext0
    zg = np.asarray(ground(xy[:, 0], xy[:, 1]), dtype=np.float64)
    if pins:
        cum = np.concatenate([[0.0], np.cumsum(np.hypot(*np.diff(pts, axis=0).T))])
        for idx, z in pins.items():
            k = int(np.argmin(np.abs(s - cum[idx])))
            zg[k] = max(zg[k], float(z))
    env = upper_envelope(s, zg, spec.max_grade)
    # Trim the extensions where the stair has reached the ground.
    lo, hi = 0, len(s) - 1
    start = int(np.searchsorted(s, 0.0))
    end = int(np.searchsorted(s, s[-1] - ext1))
    k = start
    while k > 0 and env[k] - zg[k] > ON_GROUND_M:
        k -= 1
    lo = k
    k = end
    while k < len(s) - 1 and env[k] - zg[k] > ON_GROUND_M:
        k += 1
    hi = k
    s, xy, tangent, zg = s[lo : hi + 1], xy[lo : hi + 1], tangent[lo : hi + 1], zg[lo : hi + 1]
    env = upper_envelope(s, zg, spec.max_grade)
    extended = (max(0.0, -float(s[0])), max(0.0, float(s[-1]) - float(s[end - lo])))
    notes = []
    if env[0] - zg[0] > 0.05 or env[-1] - zg[-1] > 0.05:
        notes.append(
            f"stands {max(env[0] - zg[0], env[-1] - zg[-1]):.2f} m above the ground at an end"
        )
    # Flights where the envelope is steeper than a walk.
    grade = np.diff(env) / np.maximum(np.diff(s), 1e-9)
    steep = np.abs(grade) > spec.ramp_grade
    runs = _intervals(steep)
    merged: list[list[int]] = []
    for a, b in runs:
        if (
            merged
            and s[a] - s[merged[-1][1]] < MIN_STEEP_RUN_M
            and (np.sign(grade[a]) == np.sign(grade[merged[-1][1] - 1]))
        ):
            merged[-1][1] = b
        else:
            merged.append([a, b])
    treads: list[Tread] = []
    flights: list[tuple[int, int]] = []
    for a, b in merged:
        # Split where the direction changes.
        sign = np.sign(grade[a:b])
        cut = a
        for i in range(a + 1, b):
            if sign[i - a] != 0 and sign[i - a] != sign[i - a - 1] and sign[i - a - 1] != 0:
                flights.append((cut, i))
                cut = i
        flights.append((cut, b))
    for a, b in flights:
        if abs(env[b] - env[a]) < spec.riser_m * 0.5:
            continue
        treads += _flight(s, env, a, b, spec.riser_m)
    treads.sort(key=lambda t: t.s0)
    covered = [(t.s0, t.s1) for t in treads]
    ramps: list[tuple[float, float]] = []
    cursor = float(s[0])
    for t0, t1 in covered:
        if t0 - cursor > 1e-4:
            ramps.append((cursor, t0))
        cursor = max(cursor, t1)
    if s[-1] - cursor > 1e-4:
        ramps.append((cursor, float(s[-1])))
    collision = _collision_profile(s, env, treads)
    return StairPlan(
        s, xy, tangent, zg, env, tuple(treads), tuple(ramps), collision, extended, tuple(notes)
    )


def _collision_profile(s: F64, env: F64, treads: list[Tread]) -> F64:
    """(s, z) of the collision ramp: the envelope on walks; through the nosings on
    flights, starting one tread before the bottom riser."""
    pts: list[tuple[float, float]] = [(float(si), float(zi)) for si, zi in zip(s, env, strict=True)]
    if treads:
        # Group consecutive treads into flights (touching ends).
        groups: list[list[Tread]] = [[treads[0]]]
        for t in treads[1:]:
            if abs(t.s0 - groups[-1][-1].s1) < 1e-3:
                groups[-1].append(t)
            else:
                groups.append([t])
        replace: list[tuple[float, float, list[tuple[float, float]]]] = []
        for g in groups:
            up = (
                g[-1].z > g[0].z
                if len(g) > 1
                else g[0].z > float(np.interp(g[0].s0 - 1e-3, s, env))
            )
            prof: list[tuple[float, float]] = []
            if up:
                base = float(np.interp(g[0].s0, s, env))
                depth = g[0].s1 - g[0].s0
                prof.append((g[0].s0 - depth, base))
                prof += [(t.s0, t.z) for t in g]
                prof.append((g[-1].s1, g[-1].z))
                lo, hi = g[0].s0 - depth, g[-1].s1
            else:
                base = float(np.interp(g[-1].s1, s, env))
                depth = g[-1].s1 - g[-1].s0
                prof.append((g[0].s0, g[0].z))
                prof += [(t.s1, t.z) for t in g]
                prof.append((g[-1].s1 + depth, base))
                lo, hi = g[0].s0, g[-1].s1 + depth
            replace.append((lo, hi, prof))
        out: list[tuple[float, float]] = []
        for si, zi in pts:
            if not any(lo <= si <= hi for lo, hi, _ in replace):
                out.append((si, zi))
        for _, _, prof in replace:
            out += prof
        out.sort()
        pts = out
    arr = np.array(pts, dtype=np.float64)
    # Keep the higher point where two share a station (a tread end on the envelope).
    arr = arr[np.concatenate([np.diff(arr[:, 0]) > 1e-6, [True]])]
    return _simplify(arr, SIMPLIFY_M)
