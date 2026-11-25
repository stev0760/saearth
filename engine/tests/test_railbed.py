"""Railway beds in the world: grading, drawn strips, keep-outs, crossing pins and
approach nodes, plus the small pieces the build uses with them (surfaces, radar,
station fetch, map settings, shifted track files). All offline, synthetic data."""

from __future__ import annotations

import dataclasses
import json
import math
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from numpy.typing import NDArray

from saearth.fetch.stations import (
    CACHE_SUBDIR,
    StationFetchError,
    fetch_stations,
    overpass_stations_query,
    parse_stations_overpass,
)
from saearth.generate import railbed, surfaces
from saearth.generate._roadgrade import GridSpec, sample_triangles
from saearth.generate.buildings import RoadOverlap
from saearth.generate.groundlook import appearance_classes
from saearth.generate.radar import MapLayers, RailLine, render_map
from saearth.generate.rail import (
    BedLine,
    LevelCrossing,
    _barriers,
    station_points,
)
from saearth.generate.roads import grade_terrain
from saearth.model.coords import LocalFrame
from saearth.model.roadgraph import RoadEdge, RoadGraph, RoadNode
from saearth.writers import mapsettings
from saearth.writers import tracks as trk

SPACING = 12.5
LO, HI = -500.0, 500.0


def grid(z: float = 100.0) -> NDArray[np.float32]:
    axis = np.arange(LO, HI + SPACING / 2, SPACING)
    gx, gy = np.meshgrid(axis, axis)
    out: NDArray[np.float32] = (z + 0.02 * gx + 0.05 * gy).astype(np.float32)
    return out


def bed(pts: list[tuple[float, float, float]], *, bid: str = "rail-bed:a", **kw: Any) -> BedLine:
    base: dict[str, Any] = {"width_m": 4.6, "cls": "main", "on_route": True}
    base.update(kw)
    return BedLine(id=bid, edges=(bid,), points=tuple(pts), **base)


def line(
    x0: float, x1: float, y: float, z0: float, z1: float, n: int = 50
) -> list[tuple[float, float, float]]:
    return [(x0 + (x1 - x0) * k / n, y, z0 + (z1 - z0) * k / n) for k in range(n + 1)]


# --- grading -------------------------------------------------------------------------


def test_grade_beds_flat_along_the_centre_and_blends_back() -> None:
    h = grid()
    before = h.copy()
    b = bed(line(-400, 400, 10.0, 95.0, 99.0))
    g = railbed.grade_beds(h, SPACING, (LO, LO), [b])
    assert np.array_equal(h, before)  # input untouched
    xs = -400 + np.arange(5, 60) * SPACING
    row = round((10.0 - LO) / SPACING)
    cols = np.round((xs - LO) / SPACING).astype(int)
    want = 95.0 + 4.0 * (xs + 400) / 800
    assert np.max(np.abs(g.heights[row, cols] - want)) < 1e-3
    # Far away the ground is unchanged; the blend band lies between.
    assert g.heights[-1, 40] == pytest.approx(before[-1, 40])
    assert g.max_cut_m > 0 and g.changed_nodes > 0


def test_settle_under_beds_keeps_the_ground_below_the_bed() -> None:
    h = grid()
    # A bed along a slope across x: the grid rises 0.05 m per metre to the north.
    b = bed(line(-400, 400, 13.0, 95.0, 99.0))
    g = railbed.grade_beds(h, SPACING, (LO, LO), [b])
    settled = railbed.settle_under_beds(g.heights, SPACING, (LO, LO), [b])
    assert (settled <= g.heights + 1e-6).all()
    fit = railbed.bed_fit(settled, SPACING, (LO, LO), [b])
    assert fit.samples > 100 and fit.min_m >= -1e-3 and fit.max_m < 0.5
    spec = GridSpec(SPACING, LO, LO, *h.shape)
    for off in (-2.3, 2.3):
        xs = np.linspace(-300, 300, 61)
        t = sample_triangles(settled.astype(np.float64), spec, xs, np.full_like(xs, 13.0 + off))
        assert (t <= 95.0 + 4.0 * (xs + 400) / 800 + 1e-3).all()


def test_grade_beds_skips_bridges_and_nearer_bed_wins() -> None:
    h = grid()
    on_bridge = bed(line(-400, 400, 100.0, 120.0, 120.0), bid="rail-bed:b", bridge=True)
    g = railbed.grade_beds(h, SPACING, (LO, LO), [on_bridge])
    assert np.array_equal(g.heights, h)
    near = bed(line(-400, 400, 0.0, 90.0, 90.0), bid="rail-bed:n", on_route=False, cls="yard")
    far = bed(line(-400, 400, 25.0, 92.0, 92.0), bid="rail-bed:f", on_route=False, cls="yard")
    g2 = railbed.grade_beds(h, SPACING, (LO, LO), [far, near])
    row0 = round((0.0 - LO) / SPACING)
    row25 = round((25.0 - LO) / SPACING)
    assert g2.heights[row0, 40] == pytest.approx(90.0)
    assert g2.heights[row25, 40] == pytest.approx(92.0)
    again = railbed.grade_beds(h, SPACING, (LO, LO), [near, far])
    assert np.array_equal(again.heights, g2.heights)


# --- drawn bed -----------------------------------------------------------------------


def test_strip_faces_up_with_track_uvs() -> None:
    pos, uvs, tris, length = railbed.strip(
        np.array(line(0, 100, 0, 1, 1, n=10)), 2.72, along_uv_m=2.72
    )
    assert length == pytest.approx(100.0)
    p = pos[tris]
    area = (p[:, 1, 0] - p[:, 0, 0]) * (p[:, 2, 1] - p[:, 0, 1]) - (p[:, 1, 1] - p[:, 0, 1]) * (
        p[:, 2, 0] - p[:, 0, 0]
    )
    assert (area > 0).all()
    assert set(np.round(uvs[:, 0], 6)) == {0.0, 1.0}
    assert uvs[:, 1].max() == pytest.approx(100.0 / 2.72)
    # Left side (u = 0) lies left of the direction of travel (+x): +y.
    assert pos[0, 1] == pytest.approx(1.36) and pos[1, 1] == pytest.approx(-1.36)


def test_bed_meshes_lie_at_bed_height_with_gaps_and_skirts() -> None:
    b = bed(line(-400, 400, 10.0, 95.0, 99.0))
    m = railbed.bed_meshes([b], extent=(LO, HI), tile_m=250.0)
    assert m.beds == 1 and m.triangles > 0 and m.track
    assert m.track_length_m == pytest.approx(800.0)
    for part in m.track.values():
        x = part.positions[:, 0]
        want = 95.0 + 4.0 * (x + 400) / 800 + railbed.TRACK_LIFT_M
        assert np.allclose(part.positions[:, 2], want, atol=1e-6)
    zs = np.concatenate([p.positions[:, 2] for p in m.ballast.values()])
    xs = np.concatenate([p.positions[:, 0] for p in m.ballast.values()])
    top = 95.0 + 4.0 * (xs + 400) / 800 + railbed.BALLAST_LIFT_M
    assert np.isclose(zs, top, atol=1e-6).any()
    assert np.isclose(zs, top - railbed.SKIRT_M, atol=1e-6).any()  # skirts
    with_gap = railbed.bed_meshes([b], gaps=[(0.0, 10.0, 10.0)], extent=(LO, HI), tile_m=250.0)
    tris = sum(p.triangles.shape[0] for p in with_gap.ballast.values())
    assert tris < sum(p.triangles.shape[0] for p in m.ballast.values())
    for part in with_gap.ballast.values():
        c = part.positions[part.triangles].mean(axis=1)
        assert (np.hypot(c[:, 0], c[:, 1] - 10.0) > 4.0).all()
    assert with_gap.track_length_m == pytest.approx(800.0)


def test_keep_out_edges_are_wider_than_the_bed() -> None:
    b = bed(line(0, 100, 0, 1, 1))
    (e,) = railbed.keep_out_edges([b])
    assert e.width_m == pytest.approx(4.6 + 2 * railbed.KEEP_MARGIN_M)
    assert e.highway == "rail" and e.id == b.id and e.for_vehicles


# --- crossings -------------------------------------------------------------------------


def crossing(angle: float, *, rail_z: float | None = 101.0, width: float = 8.2) -> LevelCrossing:
    a = math.radians(angle)
    rail_dir = (math.cos(a), math.sin(a))
    return LevelCrossing(
        id="level-crossing:x",
        road_edge="r",
        rail_edge="t",
        rail_way="osm:way/1",
        x=0.0,
        y=0.0,
        angle_deg=angle,
        s_road=100.0,
        road_mode="vehicle",
        road_highway="residential",
        on_route=rail_z is not None,
        route_s=0.0 if rail_z is not None else None,
        rail_z=rail_z,
        barriers=_barriers(0.0, 0.0, rail_dir, width),
        road_edges=("r",),
        rail_edges=("t",),
    )


@pytest.mark.parametrize("angle", [90.0, 60.0, 30.0])
def test_approach_cuts_put_navis_in_and_out_of_the_light_boxes(angle: float) -> None:
    c = crossing(angle)
    road = np.array([[0.0, -100.0], [0.0, 100.0]])  # north-south road, track at angle
    a = railbed.approach_cuts(c, "r", road)
    assert not a.problems, a.problems
    assert len(a.cuts) == 4
    boxes = railbed.crossing_boxes([c])
    s = list(a.cuts)
    pts = [(0.0, -100.0 + v) for v in s]
    # The link over the tracks (between the two inner cuts) has its navi in a box.
    mid = (0.0, (pts[1][1] + pts[2][1]) / 2)
    assert railbed._in_boxes(mid, boxes)
    # The links before it have their navi outside every box and are long enough.
    for p, q in ((pts[0], pts[1]), (pts[2], pts[3])):
        assert not railbed._in_boxes((0.0, (p[1] + q[1]) / 2), boxes)
        assert abs(q[1] - p[1]) >= railbed.MIN_STOP_LINK_M - 1e-6
    # A waiting car stands behind the arm: perpendicular distance from the track.
    sin_a = math.sin(math.radians(angle))
    for v in (pts[1][1], pts[2][1]):
        assert abs(v) * sin_a >= 4.8 + railbed.STOP_CLEAR_M - 1e-6


def test_approach_cuts_report_a_short_road() -> None:
    c = crossing(90.0)
    road = np.array([[0.0, -12.0], [0.0, 100.0]])
    a = railbed.approach_cuts(c, "r", road)
    assert any("start" in p for p in a.problems)
    assert len(a.cuts) == 3  # the waiting point fits, the braking link does not


def test_split_polyline_keeps_vertices_and_shares_ends() -> None:
    xy = np.array([[0.0, 0.0], [10.0, 0.0], [10.0, 10.0]])
    pieces = railbed.split_polyline(xy, [5.0, 15.0])
    assert len(pieces) == 3
    assert np.allclose(pieces[0], [[0, 0], [5, 0]])
    assert np.allclose(pieces[1], [[5, 0], [10, 0], [10, 5]])
    assert np.allclose(pieces[2], [[10, 5], [10, 10]])


def test_crossing_pins_use_rail_height_or_the_bed() -> None:
    beds = [bed(line(-100, 100, 0.0, 50.0, 50.0), on_route=False)]
    on = railbed.crossing_pins([crossing(90.0, rail_z=101.0)], beds)
    off = railbed.crossing_pins([crossing(90.0, rail_z=None)], beds)
    assert on[0].z == pytest.approx(100.8) and on[0].edge == "r"
    assert off[0].z == pytest.approx(50.0)


def road(eid: str, a: str, b: str, pts: list[tuple[float, float]]) -> RoadEdge:
    return RoadEdge(
        id=eid,
        start=a,
        end=b,
        points=tuple(pts),
        highway="residential",
        mode="vehicle",
        lanes_forward=1,
        lanes_backward=1,
        width_m=8.2,
        width_source="default",
        oneway=False,
        speed_kmh=40.0,
    )


def test_pins_hold_the_road_at_the_rail_and_ramp_back() -> None:
    h = np.full((81, 81), 100.0, dtype=np.float32)
    g = RoadGraph(
        (RoadNode("a", 0.0, -400.0), RoadNode("m", 0.0, 0.0), RoadNode("b", 0.0, 400.0)),
        (
            road("r1", "a", "m", [(0.0, -400.0), (0.0, 0.0)]),
            road("r2", "m", "b", [(0.0, 0.0), (0.0, 400.0)]),
        ),
    )
    plain = grade_terrain(h, SPACING, (LO, LO), g)
    pinned = grade_terrain(h, SPACING, (LO, LO), g, pins=[("r1", 0.0, -40.0, 101.5, 8.0)])
    p = pinned.profiles["r1"]
    z_at = float(np.interp(360.0, p.s, p.z))
    assert z_at == pytest.approx(101.5, abs=1e-6)
    assert float(plain.profiles["r1"].z[0]) == pytest.approx(float(p.z[0]))
    # The ramp reaches across the junction into r2, continuously.
    assert float(pinned.profiles["r2"].z[0]) == pytest.approx(float(p.z[-1]))
    grades = np.abs(np.diff(p.z) / np.diff(p.s))
    assert grades.max() <= 0.08 * 1.6


# --- surfaces, looks, radar ---------------------------------------------------------------


def test_rail_cells_get_the_railtrack_surface_and_draw_as_the_ground_beneath() -> None:
    h = np.full((21, 21), 10.0)
    layers = surfaces.ground_layers(
        h.shape, (0.0, 0.0), SPACING, rail_lines=[(np.array([[0.0, 120.0], [250.0, 120.0]]), 2.3)]
    )
    grid_ = surfaces.classify_surfaces(h, SPACING, layers)
    assert (grid_.classes == surfaces.Surface.RAIL).sum() > 0
    assert surfaces.SA_SURFACES[surfaces.Surface.RAIL].name == "RAILTRACK"
    assert 178 in set(grid_.sa_ids().ravel().tolist())
    plain = surfaces.classify_surfaces(h, SPACING, surfaces.ground_layers(h.shape, (0, 0), SPACING))
    drawn = appearance_classes(grid_.classes, plain.classes)
    assert (drawn == surfaces.Surface.RAIL).sum() == 0


def test_radar_draws_railways() -> None:
    blank = render_map(MapLayers(extent=(0.0, 1000.0)), size=128)
    with_rail = render_map(
        MapLayers(
            extent=(0.0, 1000.0),
            rails=[RailLine(np.array([[0.0, 500.0], [1000.0, 500.0]]), True)],
        ),
        size=128,
    )
    changed = np.any(with_rail != blank, axis=2)
    assert changed[64].sum() > 100  # the line along row 64
    assert changed[60:69].sum() > changed[64].sum()  # and ticks across it


# --- track files, map settings ---------------------------------------------------------------


def test_shifted_track_moves_only_z_and_stays_quantised() -> None:
    tf = trk.TrackFile(
        tuple(trk.node(x, 0.0, 170.3, 1 if x == 0 else 0) for x in (0.0, 50.0, 100.0))
    )
    out = trk.shifted(tf, -134.0)
    assert [n.x for n in out.nodes] == [n.x for n in tf.nodes]
    assert [n.flag for n in out.nodes] == [1, 0, 0]
    assert all(n.z == trk.quantise(n.z) for n in out.nodes)
    assert out.nodes[0].z == pytest.approx(36.25, abs=0.13)
    back = trk.read_tracks(trk.track_text(out))
    assert [(n.x, n.y, n.z, n.flag) for n in back.nodes] == [
        (n.x, n.y, n.z, n.flag) for n in out.nodes
    ]


def test_map_settings_round_trip(tmp_path: Path) -> None:
    s = mapsettings.MapSettings(
        mapsettings.TrainSettings(freight_only=True, boxcars=True, max_speed_mps=12.5)
    )
    path = tmp_path / mapsettings.FILE_NAME
    mapsettings.write_settings(path, s)
    raw = path.read_bytes()
    assert b"\r" not in raw and b"freight_only=1" in raw and b"max_speed_mps=12.5" in raw
    assert mapsettings.read_settings(raw.decode("ascii")) == s
    assert mapsettings.read_settings(mapsettings.settings_text(mapsettings.MapSettings())).is_stock
    with pytest.raises(mapsettings.MapSettingsError):
        mapsettings.settings_text(
            mapsettings.MapSettings(mapsettings.TrainSettings(max_speed_mps=-1.0))
        )
    with pytest.raises(mapsettings.MapSettingsError):
        mapsettings.read_settings("[trains]\nfreight_only=yes\n")


# --- stations ---------------------------------------------------------------------------------

BOX = (41.11, -77.49, 41.17, -77.41)
STATIONS = {
    "osm3s": {"timestamp_osm_base": "2026-11-20T10:00:00Z"},
    "elements": [
        {
            "type": "node",
            "id": 5,
            "lat": 41.14,
            "lon": -77.45,
            "tags": {"railway": "station", "name": "Town", "operator": "x"},
        },
        {
            "type": "node",
            "id": 6,
            "lat": 41.15,
            "lon": -77.44,
            "tags": {"railway": "station", "station": "subway"},
        },
        {
            "type": "way",
            "id": 7,
            "center": {"lat": 41.13, "lon": -77.43},
            "tags": {"public_transport": "station", "train": "yes"},
        },
        {
            "type": "node",
            "id": 8,
            "lat": 41.16,
            "lon": -77.42,
            "tags": {"railway": "halt", "disused": "yes"},
        },
        {"type": "node", "id": 9, "lat": 41.16, "lon": -77.42, "tags": {"amenity": "x"}},
    ],
}


class Post:
    def __init__(self, *answers: bytes | Exception) -> None:
        self.answers = list(answers)
        self.calls = 0

    def __call__(self, url: str, body: bytes) -> bytes:
        self.calls += 1
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer


def test_station_query_and_parse() -> None:
    q = overpass_stations_query(*BOX)
    assert '"railway"~"^(station|halt|stop)$"' in q and "out center" in q
    got = parse_stations_overpass(json.dumps(STATIONS).encode())
    assert [s.feature_id for s in got] == ["osm:node/5", "osm:way/7"]
    assert got[0].kind == "station" and dict(got[0].tags) == {"name": "Town", "railway": "station"}
    pts = station_points(
        ((s.feature_id, s.lat, s.lon, s.kind, s.tag_map().get("name")) for s in got),
        LocalFrame(41.14, -77.45),
    )
    assert pts[0].x == pytest.approx(0.0, abs=1e-6) and pts[0].name == "Town"


def test_station_fetch_caches_and_goes_offline(tmp_path: Path) -> None:
    post = Post(json.dumps(STATIONS).encode())
    first = fetch_stations(tmp_path, *BOX, post=post)
    again = fetch_stations(tmp_path, *BOX, post=post, offline=True)
    assert post.calls == 1 and first.sha256 == again.sha256
    assert (tmp_path / CACHE_SUBDIR / "manifest.json").is_file()
    with pytest.raises(StationFetchError):
        fetch_stations(tmp_path, BOX[0], BOX[1], BOX[2] + 0.01, BOX[3], offline=True)
    waits: list[float] = []
    with pytest.raises(StationFetchError):
        fetch_stations(
            tmp_path / "x", *BOX, post=Post(OSError("a"), OSError("b")), sleep=waits.append
        )
    assert waits == [60.0]


def test_conform_beds_puts_side_tracks_on_the_route_bed() -> None:
    h = grid()
    route = bed(line(-400, 400, 0.0, 90.0, 90.0))
    # A yard track 5 m beside the route, planned on the raw ground (about 100 m).
    yard = bed(line(-300, 300, 5.0, 100.0, 100.0), bid="rail-bed:y", on_route=False, cls="yard")
    first = railbed.grade_beds(h, SPACING, (LO, LO), [route]).heights
    out = railbed.conform_beds([route, yard], first, SPACING, (LO, LO))
    assert out[0] is route
    z = np.asarray(out[1].points)[:, 2]
    assert np.abs(z - 90.0).max() < 0.05
    both = railbed.grade_beds(h, SPACING, (LO, LO), out)
    settled = railbed.settle_under_beds(both.heights, SPACING, (LO, LO), out)
    fit = railbed.bed_fit(settled, SPACING, (LO, LO), out)
    assert fit.max_m < 0.1


def test_approach_cuts_on_a_road_split_at_the_crossing() -> None:
    # OpenStreetMap shares the crossing node between road and railway: the road is two
    # edges that both end at the tracks; each gets its own side.
    c = crossing(90.0)
    south = railbed.approach_cuts(c, "r", np.array([[0.0, -100.0], [0.0, 0.0]]))
    north = railbed.approach_cuts(c, "r", np.array([[0.0, 0.0], [0.0, 100.0]]))
    assert not south.problems and not north.problems
    assert len(south.cuts) == 2 and len(north.cuts) == 2
    assert south.cuts[1] == pytest.approx(100.0 - (4.8 + railbed.STOP_CLEAR_M))
    assert north.cuts[0] == pytest.approx(4.8 + railbed.STOP_CLEAR_M)


def test_crossing_gaps_reach_the_carriageway_edge() -> None:
    square = crossing(90.0)
    oblique = crossing(30.0)
    foot = dataclasses.replace(crossing(90.0), road_mode="pedestrian")
    gaps = railbed.crossing_gaps([square, oblique, foot], {"r": 8.2})
    assert len(gaps) == 2
    assert gaps[0] == pytest.approx((0.0, 0.0, 4.1 + 1.0))
    assert gaps[1][2] == pytest.approx(4.1 / 0.5 + 1.0)


def test_buildings_on_beds_become_findings() -> None:
    o = RoadOverlap("osm:way/9", "rail-bed:x", "rail", 1.25)
    (f,) = railbed.detect_buildings_on_beds([o], {"osm:way/9": (10.0, 20.0)})
    assert f.kind == "rail_building_on_bed" and f.position == (10.0, 20.0)
    assert f.features == ("osm:way/9", "rail-bed:x") and f.data["depth_m"] == 1.25
    assert f.fixes[0].edits[0].op == "delete" and f.fixes[0].edits[0].feature == "osm:way/9"
