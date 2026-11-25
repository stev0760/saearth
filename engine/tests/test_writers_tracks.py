"""Track file reader and writer (``saearth.writers.tracks``)."""

from __future__ import annotations

from pathlib import Path

import pytest

from saearth.writers import tracks as trk
from saearth.writers._text import TextFormatError


def _square(n_side: int = 10, step: float = 10.0) -> trk.TrackFile:
    pts: list[tuple[float, float]] = []
    for k in range(n_side):
        pts.append((k * step, 0.0))
    for k in range(n_side):
        pts.append((n_side * step, k * step))
    for k in range(n_side):
        pts.append((n_side * step - k * step, n_side * step))
    for k in range(n_side):
        pts.append((0.0, n_side * step - k * step))
    nodes = [trk.node(x + 0.3, y - 0.7, 12.34 + 0.01 * i) for i, (x, y) in enumerate(pts)]
    nodes[5] = trk.node(nodes[5].x, nodes[5].y, nodes[5].z, 1)
    return trk.TrackFile(tuple(nodes))


def test_round_trip_synthetic(tmp_path: Path) -> None:
    track = _square()
    path = tmp_path / "tracks.dat"
    trk.write_tracks(path, track)
    data = path.read_bytes()
    back = trk.read_tracks(data)
    assert [(n.x, n.y, n.z, n.flag) for n in back.nodes] == [
        (n.x, n.y, n.z, n.flag) for n in track.nodes
    ]
    assert trk.track_text(back).encode("latin-1") == data
    assert data.startswith(b"40\r\n")
    assert data.endswith(b"\r\n")


def test_nodes_are_quantised_like_the_game() -> None:
    n = trk.node(100.0626, -100.0626, 0.06)
    assert (n.x, n.y, n.z) == (100.0, -100.0, 0.0)  # truncated toward zero, not rounded
    assert trk.quantise(-0.124) == 0.0
    assert trk.quantise(3.99) == 3.875
    text = trk.track_text(trk.TrackFile((trk.node(1.875, -2.125, 3.5),) * 1))
    assert text.split("\r\n")[1] == "1.875 -2.125 3.5 0"


def test_processed_header_and_lf_are_kept() -> None:
    src = "processed\n3\n0 0 0 0\n10 0 0 1\n10 10 0 0\n"
    t = trk.read_tracks(src)
    assert t.processed and t.newline == "\n" and len(t.nodes) == 3
    assert trk.track_text(t) == src


def test_unended_last_line_is_rejected() -> None:
    with pytest.raises(TextFormatError):
        trk.read_tracks("3\n0 0 0 0\n10 0 0 0\n10 10 0 0")


def test_checks_name_every_limit() -> None:
    many = trk.TrackFile(tuple(trk.node(float(i), 0.0, 0.0, 1) for i in range(8)))
    problems = trk.check_track(many)
    assert any("station flags" in p for p in problems)
    assert not any("station" in p for p in trk.check_track(many, track_id=1))
    far = trk.TrackFile((trk.node(0, 0, 0), trk.node(5000, 0, 0), trk.node(0, 10, 0)))
    assert any("outside" in p for p in trk.check_track(far))
    dup = trk.TrackFile((trk.node(0, 0, 0), trk.node(0, 0, 5), trk.node(10, 0, 0)))
    assert any("same stored distance" in p for p in trk.check_track(dup))
    long_loop = trk.TrackFile(
        tuple(trk.node(-4000 + 80 * i, -4000, 0) for i in range(101))
        + tuple(trk.node(4000, -4000 + 80 * i, 0) for i in range(101))
        + tuple(trk.node(4000 - 80 * i, 4000, 0) for i in range(101))
    )
    assert any("loop is" in p for p in trk.check_track(long_loop))
    with pytest.raises(trk.TrackError):
        trk.write_tracks(Path("unused.dat"), dup)


def test_buffer_limit() -> None:
    nodes = tuple(trk.node(-4000 + 2.125 * i, -3999.125, -123.375) for i in range(1600))
    problems = trk.check_track(trk.TrackFile(nodes))
    assert any("bytes" in p for p in problems)


def test_placeholder_loop_is_valid_and_far_away() -> None:
    t = trk.placeholder_loop()
    assert trk.check_track(t) == []
    assert all(min(abs(n.x), abs(n.y)) > 3500 for n in t.nodes)


def test_stock_files_round_trip_byte_for_byte(sa_install: Path) -> None:
    folder = sa_install / "data" / "Paths"
    expected = {"tracks.dat": 926, "tracks2.dat": 67, "tracks3.dat": 300, "tracks4.dat": 656}
    for name, count in expected.items():
        path = next(p for p in folder.iterdir() if p.name.lower() == name)
        data = path.read_bytes()
        t = trk.read_tracks(data)
        assert len(t.nodes) == count
        assert trk.track_text(t).encode("latin-1") == data, name
        assert trk.check_track(t, track_id=trk.FILE_NAMES.index(name), stock_ok=True) == []
        flags = sum(1 for n in t.nodes if n.flag)
        assert flags == (6 if name == "tracks.dat" else 0)
