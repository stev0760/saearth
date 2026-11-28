#!/usr/bin/env python3
"""A canned, repeatable frame-rate benchmark: fixed routes, N unattended runs each.

    B="python tools/dev.py py tools/spikes/benchmark.py"
    $B run --world stock --copy local/tmp-e2e/work-copy [--runs 3] [--look]
    $B run --world lock-haven --copy local/work-copy
    $B via --nodes <img or folder> [--zones info.zon] X0 Y0 X1 Y1 ...
    $B trace --nodes <img or folder> X Y HEADING [M]
    $B compare RESULT.json [RESULT.json ...]

The routes are in tools/spikes/benchmark_routes.json: per world, a list of named routes,
each a polyline along road centrelines (traced once from the game's own vehicle path
nodes with ``trace``, then frozen in the file) plus the settings every run shares (speed,
camera height and pitch, hour, weather). ``run`` writes one shot list holding every
route as a plugin ``bench`` line, launches the game N times through
tools/spikes/run_unattended.py (muted, test mode, a new game each time), and reads the
frame times the plugin writes per route (one Present-to-Present interval per frame,
measured with QueryPerformanceCounter, no pictures inside the timed part). It writes
``local/bench/<label>/results.json`` and ``results.md``.

Definitions (also in docs/spikes/29-benchmark.md):
- average fps: frames / sum of frame times;
- 1% low: 1000 / (mean of the slowest 1% of frame times), so it is an fps figure;
- 0.1% low: the same over the slowest 0.1%; worst frame: the longest frame time in ms;
- p99 frame time: the 99th percentile frame time in ms;
- run-to-run spread: (max - min) / mean of the per-run average fps, in per cent, and the
  standard deviation of the per-run averages.

Windows only (the game is). Never launches while a gta_sa.exe is running.
"""

from __future__ import annotations

import argparse
import itertools
import json
import math
import os
import shutil
import statistics
import struct
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ROUTES = Path(__file__).with_name("benchmark_routes.json")
RUNNER = Path(__file__).with_name("run_unattended.py")
OUT = ROOT / "local" / "bench"

# --- path node tracing (design aid; the routes file holds the result) -------------


def _read_img_entries(img: Path) -> dict[str, bytes]:
    """nodes*.dat out of a VER2 archive, or out of a folder of loose files."""
    out: dict[str, bytes] = {}
    if img.is_dir():
        for f in sorted(img.glob("nodes*.dat")):
            out[f.name.lower()] = f.read_bytes()
        return out
    with img.open("rb") as fh:
        head = fh.read(8)
        if head[:4] != b"VER2":
            raise SystemExit(f"{img}: not a VER2 archive")
        (count,) = struct.unpack("<I", head[4:])
        entries = [struct.unpack("<IHH24s", fh.read(32)) for _ in range(count)]
        for offset, size, size2, raw in entries:
            name = raw.split(b"\0")[0].decode("latin-1").lower()
            if name.startswith("nodes") and name.endswith(".dat"):
                fh.seek(offset * 2048)
                out[name] = fh.read((size or size2) * 2048)
    return out


def load_vehicle_graph(img: Path) -> tuple[dict, dict]:
    """Vehicle path nodes: {(area, node): (x, y, z, flags)} and their neighbours."""
    sys.path.insert(0, str(ROOT / "engine" / "src"))
    from saearth.generate._pathformat import POSITION_SCALE, read_area

    files = _read_img_entries(img)
    nodes: dict[tuple[int, int], tuple[float, float, float, int]] = {}
    nbrs: dict[tuple[int, int], list[tuple[int, int]]] = {}
    areas = {}
    for area in range(64):
        data = files.get(f"nodes{area}.dat")
        if data is None:
            continue
        areas[area] = read_area(data, area)
    for area, af in areas.items():
        for i in range(af.vehicle_count):
            n = af.nodes[i]
            key = (area, i)
            s = POSITION_SCALE
            nodes[key] = (n.x / s, n.y / s, n.z / s, n.flags)
            out = []
            for li in af.link_range(i):
                a, b = af.links[li]
                if a in areas and b < areas[a].vehicle_count:
                    out.append((a, b))
            nbrs[key] = out
    return nodes, nbrs


def trace(
    nodes: dict,
    nbrs: dict,
    x: float,
    y: float,
    heading: float,
    length: float,
    highway: bool = False,
) -> list[tuple[float, float]]:
    """From the vehicle node nearest (x, y), follow the road: at each node take the
    unvisited neighbour whose direction is closest to the current one (headings in
    degrees, 0 north, 90 west, as the places file). Stops after length metres or at a
    dead end. Deterministic: ties go to the lower (area, node)."""
    start = min(nodes, key=lambda k: ((nodes[k][0] - x) ** 2 + (nodes[k][1] - y) ** 2, k))
    rad = math.radians(heading)
    dx, dy = -math.sin(rad), math.cos(rad)
    path = [start]
    seen = {start}
    run = 0.0
    while run < length:
        here = path[-1]
        hx, hy = nodes[here][0], nodes[here][1]
        best = None
        for nb in sorted(nbrs.get(here, [])):
            if nb in seen:
                continue
            vx, vy = nodes[nb][0] - hx, nodes[nb][1] - hy
            d = math.hypot(vx, vy)
            if d < 0.1:
                continue
            score = (vx * dx + vy * dy) / d
            if highway and nodes[nb][3] & (1 << 13):
                score += 0.3
            if best is None or score > best[0]:
                best = (score, nb, vx / d, vy / d, d)
        if best is None or best[0] < -0.3:
            break
        _, nb, ux, uy, d = best
        # Smooth the heading so one kinked node does not turn the route.
        dx, dy = dx * 0.5 + ux * 0.5, dy * 0.5 + uy * 0.5
        norm = math.hypot(dx, dy)
        dx, dy = dx / norm, dy / norm
        path.append(nb)
        seen.add(nb)
        run += d
    pts = [(round(nodes[k][0], 1), round(nodes[k][1], 1)) for k in path]
    return _simplify(pts, 2.0)


def _simplify(pts: list[tuple[float, float]], tol: float) -> list[tuple[float, float]]:
    if len(pts) < 3:
        return pts
    keep = [0]

    def rec(i: int, j: int) -> None:
        ax, ay = pts[i]
        bx, by = pts[j]
        seg = math.hypot(bx - ax, by - ay) or 1e-9
        far, idx = 0.0, -1
        for k in range(i + 1, j):
            px, py = pts[k]
            dist = abs((bx - ax) * (ay - py) - (ax - px) * (by - ay)) / seg
            if dist > far:
                far, idx = dist, k
        if far > tol:
            rec(i, idx)
            keep.append(idx)
            rec(idx, j)

    rec(0, len(pts) - 1)
    keep.append(len(pts) - 1)
    return [pts[k] for k in sorted(set(keep))]


def route_length(points: list[list[float]]) -> float:
    return sum(math.dist(points[i], points[i + 1]) for i in range(len(points) - 1))


# --- running -----------------------------------------------------------------------


def game_running() -> bool:
    out = subprocess.run(
        ["tasklist", "/FI", "IMAGENAME eq gta_sa.exe", "/NH"],
        capture_output=True,
        text=True,
        check=False,
    ).stdout
    return "gta_sa.exe" in out.lower()


def wait_for_no_game() -> None:
    """A running game is the owner's: never touch it, wait until it is gone."""
    while game_running():
        print("a gta_sa.exe is running; waiting 60 s and checking again", flush=True)
        time.sleep(60)


FLAG = ROOT / "local" / "bench-running.flag"
"""Present while a timed run is in progress: other agents on this machine do not start
map builds or full test runs while it exists. Held per run (about 10 minutes), never
left behind (removed in a finally)."""

LOAD_LIMIT = 25.0
DISTURB_LIMIT = 10.0
"""Build and test tools above this share of the machine during the timed part mark a run
as disturbed (it is kept, marked, and run again)."""


def cpu_load(seconds: int = 5) -> float:
    """Total CPU load in per cent, averaged over a few one-second samples."""
    script = (
        f"(Get-Counter '\\Processor(_Total)\\% Processor Time' -SampleInterval 1 "
        f"-MaxSamples {seconds}).CounterSamples | Measure-Object CookedValue -Average | "
        "ForEach-Object { $_.Average }"
    )
    out = subprocess.run(
        ["powershell", "-NoProfile", "-Command", script],
        capture_output=True,
        text=True,
        check=False,
    ).stdout.strip()
    try:
        return round(float(out.replace(",", ".")), 1)
    except ValueError:
        return -1.0


BUILD_TOOLS = (
    "python",
    "py",
    "cl",
    "link",
    "rustc",
    "cargo",
    "node",
    "pytest",
    "MSBuild",
    "ninja",
    "cmake",
    "mypy",
    "ruff",
    "pnpm",
    "esbuild",
    "clang",
    "lld",
    "premake5",
)
"""Processes that map builds and test runs use. Total load minus the game's own share
was tried first and is not usable: the game's GPU driver and kernel work (counted under
_Total, not under gta_sa) peaks at the same route positions every run."""


def other_load() -> float:
    """CPU load of build and test tools (BUILD_TOOLS), in per cent of the machine,
    measured over two seconds."""
    names = ",".join(f"'{n}'" for n in BUILD_TOOLS)
    script = (
        f"$n = @({names}); "
        "function Get-Times { $h = @{}; Get-Process -Name $n -ErrorAction SilentlyContinue | "
        "ForEach-Object { if ($_.CPU) { $h[$_.Id] = $_.CPU } }; $h }; "
        "$a = Get-Times; Start-Sleep -Seconds 2; $b = Get-Times; $s = 0.0; "
        "foreach ($k in $b.Keys) { $s += $b[$k] - $(if ($a.ContainsKey($k)) { $a[$k] } "
        "else { 0 }) }; 100.0 * $s / 2.0 / [Environment]::ProcessorCount"
    )
    out = subprocess.run(
        ["powershell", "-NoProfile", "-Command", script],
        capture_output=True,
        text=True,
        check=False,
    ).stdout.strip()
    try:
        return round(float(out.splitlines()[-1].replace(",", ".")), 1)
    except (ValueError, IndexError):
        return -1.0


class LoadWatch:
    """Samples the load of everything but the game every few seconds while a run goes."""

    def __init__(self) -> None:
        import threading

        self.samples: list[float] = []
        self.start = time.monotonic()
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._loop, daemon=True)

    def _loop(self) -> None:
        while not self._stop.wait(10.0):
            value = other_load()
            if value >= 0:
                self.samples.append(round(time.monotonic() - self.start))
                self.samples.append(value)

    def __enter__(self) -> LoadWatch:
        self._thread.start()
        return self

    def __exit__(self, *exc: object) -> None:
        self._stop.set()
        self._thread.join(timeout=10)


def wait_for_quiet() -> float:
    """Wait until the machine is quiet enough for a timed run; returns the load seen."""
    while True:
        load = cpu_load()
        tools = other_load()
        if 0.0 <= load <= LOAD_LIMIT and tools <= DISTURB_LIMIT:
            return load
        print(
            f"CPU load {load} % (limit {LOAD_LIMIT} %), build and test tools {tools} % "
            f"(limit {DISTURB_LIMIT} %); waiting 60 s",
            flush=True,
        )
        time.sleep(60)


def shot_list(world: dict, settings: dict, names: list[str], look: bool) -> str:
    lines = [
        "# benchmark shot list, written by tools/spikes/benchmark.py",
        f"clock {settings['hour']}",
        f"weather {settings['weather']}",
    ]
    every = settings.get("look_every_ms", 5000) if look else 0
    for route in world["routes"]:
        if route["name"] not in names:
            continue
        pts = " ".join(f"{x:.1f} {y:.1f}" for x, y in route["points"])
        lines.append(
            f"bench {route['name']} {settings['speed_mps']} {settings['height_m']} "
            f"{settings['pitch_deg']} {every} {pts}"
        )
    return "\n".join(lines) + "\n"


def frame_stats(ms: list[float]) -> dict:
    s = sorted(ms)
    n = len(s)
    total = sum(s)

    def low(frac: float) -> float:
        k = max(1, round(n * frac))
        worst = s[-k:]
        return 1000.0 / (sum(worst) / k)

    # The game presents in pairs (a short frame, then one that waits out the timer loop
    # at the top of Idle; docs/spikes/29-benchmark.md), so single-frame lows mostly
    # measure that loop. The lows over two-frame windows (overlapping) say how long the
    # game took for two frames at its worst, as fps.
    pairs = sorted(ms[i] + ms[i + 1] for i in range(len(ms) - 1)) if len(ms) > 1 else [total]

    def pair_low(frac: float) -> float:
        k = max(1, round(len(pairs) * frac))
        return 2000.0 / (sum(pairs[-k:]) / k)

    return {
        "pair_low_1pct_fps": round(pair_low(0.01), 1),
        "pair_low_01pct_fps": round(pair_low(0.001), 1),
        "frames": n,
        "seconds": round(total / 1000.0, 2),
        "avg_fps": round(n * 1000.0 / total, 1),
        "low_1pct_fps": round(low(0.01), 1),
        "low_01pct_fps": round(low(0.001), 1),
        "p99_ms": round(s[min(n - 1, int(0.99 * (n - 1)))], 2),
        "median_ms": round(s[n // 2], 2),
        "worst_ms": round(s[-1], 2),
        "frames_over_33ms": sum(1 for v in s if v > 33.3),
        "frames_over_50ms": sum(1 for v in s if v > 50.0),
    }


def parse_done_line(log: str, name: str) -> dict:
    """The plugin's own end line for a route: streaming, render list, draws, camera z."""
    import re

    for line in log.splitlines():
        if f"bench {name} done:" not in line:
            continue
        m = re.search(
            r"streaming mean ([\d.]+) most ([\d.]+) MB; visible mean (\d+) most (\d+); "
            r"draws mean (\d+) most (\d+); triangles mean (\d+); camera z ([-\d.]+) to ([-\d.]+)",
            line,
        )
        zone = re.search(r'zonename="([^"]*)"', line)
        if m:
            return {
                "streaming_mean_mb": float(m.group(1)),
                "streaming_most_mb": float(m.group(2)),
                "visible_mean": int(m.group(3)),
                "visible_most": int(m.group(4)),
                "draws_mean": int(m.group(5)),
                "draws_most": int(m.group(6)),
                "triangles_mean": int(m.group(7)),
                "camera_z": [float(m.group(8)), float(m.group(9))],
                "zone_at_end": zone.group(1) if zone else "",
            }
    return {}


def parse_start(log: str, name: str) -> dict:
    import re

    for line in log.splitlines():
        if f"bench {name} start:" in line:
            m = re.search(
                r"frame limiter (\d), draw distance ([\d.]+), (\d+)x(\d+), d3d9 (.*?), "
                r"frame times from (\w+(?: \w+)?), streaming ([\d.]+) MB",
                line,
            )
            zone = re.search(r'zonename="([^"]*)"', line)
            out = {"zone_at_start": zone.group(1) if zone else ""}
            if m:
                out.update(
                    frame_limiter=int(m.group(1)),
                    draw_distance=float(m.group(2)),
                    resolution=f"{m.group(3)}x{m.group(4)}",
                    d3d9=m.group(5),
                    timed_at=m.group(6),
                    streaming_budget_mb=float(m.group(7)),
                )
            return out
    return {}


def run(args: argparse.Namespace) -> int:
    data = json.loads(ROUTES.read_text(encoding="utf-8"))
    settings = data["settings"]
    world = data["worlds"][args.world]
    names = [r["name"] for r in world["routes"]]
    if args.routes:
        names = [n for n in names if n in args.routes.split(",")]
    copy = Path(args.copy).resolve()
    label = args.label or f"{args.world}"
    out = OUT / label
    out.mkdir(parents=True, exist_ok=True)
    shots = out / "bench.shots.txt"
    shots.write_text(shot_list(world, settings, names, args.look), encoding="ascii")
    env = dict(os.environ, SAEARTH_WORK_COPY=str(copy))
    runs: list[dict] = []
    total_runs = args.runs + (1 if args.warmup else 0)
    plan = [
        ("warmup" if args.warmup and i == 0 else f"run{i + (0 if args.warmup else 1)}")
        for i in range(total_runs)
    ]
    retries = 0
    while plan:
        tag = plan.pop(0)
        wait_for_no_game()
        # --busy: a machine that never goes quiet (other agents' builds): launch at once,
        # record the load, never rerun as disturbed; the results say so.
        load_before = cpu_load() if args.busy else wait_for_quiet()
        run_label = f"bench-{label}-{tag}"
        print(f"{tag}: CPU load {load_before} %, launching ({run_label})", flush=True)
        FLAG.write_text(f"benchmark {label} {tag}\n", encoding="ascii")
        try:
            with LoadWatch() as watch:
                proc = subprocess.run(
                    [
                        sys.executable,
                        str(RUNNER),
                        "--shots",
                        str(shots),
                        "--label",
                        run_label,
                    ],
                    env=env,
                    capture_output=True,
                    text=True,
                    check=False,
                )
        finally:
            FLAG.unlink(missing_ok=True)
        # Pairs of (seconds since launch, load). Start-up (loading, the first 120 s)
        # comes before the first timed route and is left out.
        timed = [
            v for t, v in zip(watch.samples[0::2], watch.samples[1::2], strict=True) if t > 120
        ]
        other_most = max(timed, default=-1.0)
        disturbed = other_most > DISTURB_LIMIT
        result_line = next(
            (ln for ln in proc.stdout.splitlines() if ln.startswith("RESULT")),
            "RESULT: none",
        )
        print(
            f"{tag}: {result_line}; other load most {other_most} %"
            + (" DISTURBED" if disturbed else ""),
            flush=True,
        )
        if disturbed and retries < 3 and not args.look and not args.busy:
            # Rerun a disturbed run (kept in the results, marked, not counted).
            retries += 1
            plan.insert(0, tag)
            tag = f"{tag}-disturbed{retries}"
            shutil.rmtree(ROOT / "local" / "shots" / f"bench-{label}-{tag}", ignore_errors=True)
            shutil.copytree(
                ROOT / "local" / "shots" / run_label,
                ROOT / "local" / "shots" / f"bench-{label}-{tag}",
            )
            run_label = f"bench-{label}-{tag}"
        shot_dir = ROOT / "local" / "shots" / run_label
        log_path = shot_dir / "saearth-runtime.log"
        log = log_path.read_text(encoding="latin-1") if log_path.exists() else ""
        fault = next((ln for ln in log.splitlines() if "FAULT" in ln), "")
        record: dict = {
            "tag": tag,
            "result": result_line,
            "fault": fault,
            "cpu_load_before_pct": load_before,
            "other_load_most_pct": other_most,
            "other_load_samples": watch.samples,
            "routes": {},
        }
        for name in names:
            frames_file = shot_dir / f"{name}.frames.txt"
            if not frames_file.exists():
                record["routes"][name] = {"missing": True}
                continue
            ms = [float(v) for v in frames_file.read_text().split()]
            stats = frame_stats(ms) if ms else {"missing": True}
            stats.update(parse_done_line(log, name))
            stats.update(parse_start(log, name))
            record["routes"][name] = stats
        runs.append(record)
        (out / "results.json").write_text(
            json.dumps(
                {
                    "world": args.world,
                    "copy": str(copy),
                    "settings": settings,
                    "routes": names,
                    "look": args.look,
                    "runs": runs,
                    "note": args.note,
                    "busy": bool(args.busy),
                },
                indent=1,
            ),
            encoding="utf-8",
        )
    summary = summarise(json.loads((out / "results.json").read_text(encoding="utf-8")))
    (out / "results.md").write_text(summary, encoding="utf-8")
    print(summary)
    return 0


def aggregate(result: dict) -> dict[str, dict]:
    """Per route over the counted runs (warm-up left out): the mean of each figure, the
    per-run averages and their spread."""
    counted = [r for r in result["runs"] if r["tag"].startswith("run") and "-" not in r["tag"]]
    out: dict[str, dict] = {}
    for name in result["routes"]:
        per = [r["routes"].get(name, {}) for r in counted]
        per = [p for p in per if not p.get("missing") and "avg_fps" in p]
        if not per:
            out[name] = {"runs": 0}
            continue
        avgs = [p["avg_fps"] for p in per]
        mean = statistics.fmean(avgs)
        agg = {
            "runs": len(per),
            "avg_fps": round(mean, 1),
            "avg_fps_per_run": avgs,
            "spread_pct": round((max(avgs) - min(avgs)) / mean * 100.0, 1),
            "stdev_fps": round(statistics.pstdev(avgs), 2),
            "low_1pct_fps": round(statistics.fmean(p["low_1pct_fps"] for p in per), 1),
            "low_01pct_fps": round(statistics.fmean(p["low_01pct_fps"] for p in per), 1),
            "pair_low_1pct_fps": round(statistics.fmean(p["pair_low_1pct_fps"] for p in per), 1),
            "pair_low_01pct_fps": round(statistics.fmean(p["pair_low_01pct_fps"] for p in per), 1),
            "p99_ms": round(statistics.fmean(p["p99_ms"] for p in per), 2),
            "worst_ms": round(max(p["worst_ms"] for p in per), 1),
            "frames_over_33ms": sum(p["frames_over_33ms"] for p in per),
            "frames_over_50ms": sum(p["frames_over_50ms"] for p in per),
        }
        for key in (
            "streaming_mean_mb",
            "streaming_most_mb",
            "visible_mean",
            "draws_mean",
            "triangles_mean",
        ):
            vals = [p[key] for p in per if key in p]
            if vals:
                agg[key] = round(statistics.fmean(vals), 1)
        for key in (
            "zone_at_start",
            "zone_at_end",
            "camera_z",
            "d3d9",
            "resolution",
            "frame_limiter",
            "draw_distance",
            "streaming_budget_mb",
            "timed_at",
        ):
            if key in per[0]:
                agg[key] = per[0][key]
        out[name] = agg
    return out


def summarise(result: dict) -> str:
    agg = aggregate(result)
    s = result["settings"]
    first = next((a for a in agg.values() if a.get("runs")), {})
    lines = [
        f"# Benchmark: {result['world']}",
        "",
        f"Copy `{result['copy']}`; {len([r for r in result['runs'] if r['tag'] != 'warmup'])} "
        f"counted runs; speed {s['speed_mps']} m/s, camera {s['height_m']} m above the "
        f"ground, pitch {s['pitch_deg']} deg, {s['hour']}:00, weather {s['weather']}; "
        f"d3d9 `{first.get('d3d9', '?')}`, {first.get('resolution', '?')}, frame limiter "
        f"{first.get('frame_limiter', '?')}, draw distance {first.get('draw_distance', '?')}, "
        f"streaming budget {first.get('streaming_budget_mb', '?')} MB."
        + (
            " LOOK RUN: pictures inside the timed part, not a frame-rate result."
            if result.get("look")
            else ""
        ),
        "",
        (
            "| Route | Zone | Avg fps | 1% low | 0.1% low | 1% low (2-frame) | "
            "0.1% low (2-frame) | p99 ms | Worst ms | Frames >33/>50 ms | Spread % | Per-run avg | "
            "Stream MB (mean/most) | Visible | Draws | Triangles |"
        ),
        "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for name, a in agg.items():
        if not a.get("runs"):
            lines.append(f"| {name} | | no data |" + " |" * 13)
            continue
        lines.append(
            f"| {name} | {a.get('zone_at_start', '')} | {a['avg_fps']} | {a['low_1pct_fps']} | "
            f"{a['low_01pct_fps']} | {a['pair_low_1pct_fps']} | {a['pair_low_01pct_fps']} | "
            f"{a['p99_ms']} | {a['worst_ms']} | "
            f"{a['frames_over_33ms']}/{a['frames_over_50ms']} | {a['spread_pct']} | "
            f"{', '.join(str(v) for v in a['avg_fps_per_run'])} | "
            f"{a.get('streaming_mean_mb', '')}/{a.get('streaming_most_mb', '')} | "
            f"{a.get('visible_mean', '')} | {a.get('draws_mean', '')} | "
            f"{a.get('triangles_mean', '')} |"
        )
    faults = [r for r in result["runs"] if r.get("fault")]
    lines.append("")
    for r in result["runs"]:
        lines.append(
            f"- {r['tag']}: {r['result']}; CPU load before {r.get('cpu_load_before_pct')} %, "
            f"other load during at most {r.get('other_load_most_pct')} %"
            + (f"; {r['fault']}" if r.get("fault") else "")
        )
    if not faults:
        lines.append("- no fault in any run")
    return "\n".join(lines) + "\n"


def compare(args: argparse.Namespace) -> int:
    for path in args.results:
        result = json.loads(Path(path).read_text(encoding="utf-8"))
        print(summarise(result))
    return 0


def trace_cmd(args: argparse.Namespace) -> int:
    nodes, nbrs = load_vehicle_graph(Path(args.nodes))
    print(f"{len(nodes)} vehicle nodes")
    pts = trace(nodes, nbrs, args.x, args.y, args.heading, args.length, args.highway)
    print(f"{route_length([list(p) for p in pts]):.0f} m, {len(pts)} points")
    print(json.dumps([list(p) for p in pts]))
    return 0


def shortest(nodes: dict, nbrs: dict, a: tuple, b: tuple) -> list:
    """Dijkstra over the vehicle links (lengths in metres), deterministic."""
    import heapq

    dist = {a: 0.0}
    prev: dict = {}
    heap = [(0.0, a)]
    while heap:
        d, k = heapq.heappop(heap)
        if k == b:
            break
        if d > dist.get(k, math.inf):
            continue
        for nb in sorted(nbrs.get(k, [])):
            nd = d + math.dist(nodes[k][:2], nodes[nb][:2])
            if nd < dist.get(nb, math.inf):
                dist[nb] = nd
                prev[nb] = k
                heapq.heappush(heap, (nd, nb))
    if b not in dist:
        raise SystemExit(f"no road path from {a} to {b}")
    path = [b]
    while path[-1] != a:
        path.append(prev[path[-1]])
    return path[::-1]


def zones_along(zon: Path, pts: list) -> list[str]:
    """The smallest stock or map zone box (info.zon) at each point, in order, deduplicated."""
    boxes = []
    for line in zon.read_text(encoding="latin-1").splitlines():
        f = [v.strip() for v in line.split(",")]
        if len(f) < 10:
            continue
        try:
            x0, y0, x1, y1 = float(f[2]), float(f[3]), float(f[5]), float(f[6])
        except ValueError:
            continue
        boxes.append(((x1 - x0) * (y1 - y0), f[0], f[9], x0, y0, x1, y1))
    out: list[str] = []
    for x, y in pts:
        inside = [b for b in boxes if b[3] <= x <= b[5] and b[4] <= y <= b[6]]
        name = f"{min(inside)[1]}/{min(inside)[2]}" if inside else "-"
        if not out or out[-1] != name:
            out.append(name)
    return out


def via_cmd(args: argparse.Namespace) -> int:
    nodes, nbrs = load_vehicle_graph(Path(args.nodes))
    xy = list(zip(args.coords[0::2], args.coords[1::2], strict=True))

    def nearest(x: float, y: float) -> tuple:
        return min(nodes, key=lambda k: ((nodes[k][0] - x) ** 2 + (nodes[k][1] - y) ** 2, k))

    keys = [nearest(x, y) for x, y in xy]
    path = [keys[0]]
    for a, b in itertools.pairwise(keys):
        path += shortest(nodes, nbrs, a, b)[1:]
    # No out-and-back spurs (a waypoint snapped to a dead end): drop A B A to A.
    changed = True
    while changed:
        changed = False
        for i in range(len(path) - 2):
            if path[i] == path[i + 2]:
                del path[i + 1 : i + 3]
                changed = True
                break
    # Cut at the wanted length.
    if args.max:
        run = 0.0
        for i in range(1, len(path)):
            run += math.dist(nodes[path[i - 1]][:2], nodes[path[i]][:2])
            if run >= args.max:
                path = path[: i + 1]
                break
    pts = [(round(nodes[k][0], 1), round(nodes[k][1], 1)) for k in path]
    hw = sum(1 for k in path if nodes[k][3] & (1 << 13))
    simple = _simplify(pts, 2.0)
    zs = [round(nodes[k][2]) for k in path]
    print(
        f"{route_length([list(p) for p in simple]):.0f} m, {len(simple)} points, "
        f"{hw}/{len(path)} highway nodes, z {min(zs)} to {max(zs)}"
    )
    if args.zones:
        print("zones: " + " > ".join(zones_along(Path(args.zones), pts)))
    print(json.dumps([list(p) for p in simple]))
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = parser.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("run", help="run the routes of one world N times")
    p.add_argument("--world", required=True, help="a world in benchmark_routes.json")
    p.add_argument("--copy", required=True, help="the game copy to run (SAEARTH_WORK_COPY)")
    p.add_argument("--runs", type=int, default=3)
    p.add_argument("--warmup", action="store_true", help="one uncounted run first")
    p.add_argument("--routes", help="comma-separated subset of route names")
    p.add_argument("--label", help="folder name under local/bench/ (default: the world)")
    p.add_argument(
        "--look",
        action="store_true",
        help="pictures along the routes (checks the routes; not a timing run)",
    )
    p.add_argument("--note", default="", help="free text stored in results.json")
    p.add_argument(
        "--busy",
        action="store_true",
        help="do not wait for a quiet machine nor rerun disturbed runs (load is recorded)",
    )
    p.set_defaults(func=run)
    t = sub.add_parser("trace", help="trace a route along vehicle path nodes")
    t.add_argument("--nodes", required=True, help="gta3.img or a folder holding nodes*.dat")
    t.add_argument("--highway", action="store_true", help="prefer highway nodes")
    t.add_argument("x", type=float)
    t.add_argument("y", type=float)
    t.add_argument("heading", type=float)
    t.add_argument("length", type=float, nargs="?", default=1650.0)
    t.set_defaults(func=trace_cmd)
    v = sub.add_parser("via", help="shortest road route through rough waypoints")
    v.add_argument("--nodes", required=True, help="gta3.img or a folder holding nodes*.dat")
    v.add_argument("--zones", help="an info.zon to name the zones along the route")
    v.add_argument("--max", type=float, default=1700.0, help="cut the route at this length")
    v.add_argument("coords", type=float, nargs="+", help="x0 y0 x1 y1 ...")
    v.set_defaults(func=via_cmd)
    c = sub.add_parser("compare", help="print the tables of result files")
    c.add_argument("results", nargs="+")
    c.set_defaults(func=compare)
    args = parser.parse_args()
    if sys.platform != "win32" and args.cmd == "run":
        sys.exit("run needs Windows (the game is a Windows program)")
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
