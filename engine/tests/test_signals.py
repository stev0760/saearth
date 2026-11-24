"""Traffic light phases shared by the path compiler and the props stage."""

from __future__ import annotations

import math

import pytest

from saearth.generate.signals import (
    PHASE_NORTH_SOUTH as NS,
)
from saearth.generate.signals import (
    PHASE_WEST_EAST as WE,
)
from saearth.generate.signals import (
    assign_phases,
    heading_for_phase,
    phase_of_angle,
    phase_of_direction,
)


def _dir(deg: float) -> tuple[float, float]:
    return math.cos(math.radians(deg)), math.sin(math.radians(deg))


@pytest.mark.parametrize(
    ("deg", "phase"),
    [
        (0, WE), (60, WE), (61, NS), (90, NS), (149, NS), (150, WE), (180, WE),
        (240, WE), (241, NS), (270, NS), (329, NS), (330, WE), (-30, WE), (450, NS),
    ],
)  # fmt: skip
def test_phase_windows_follow_the_game(deg: float, phase: int) -> None:
    assert phase_of_angle(deg) == phase


def test_direction_and_its_reverse_share_a_phase() -> None:
    for deg in range(0, 360, 7):
        assert phase_of_direction(*_dir(deg)) == phase_of_direction(*_dir(deg + 180))


def test_four_way_alternates() -> None:
    dirs = [_dir(d) for d in (90, 180, 270, 0)]  # travel north, west, south, east
    assert assign_phases(dirs) == [NS, WE, NS, WE]


def test_skewed_crossing_inside_one_window_is_split() -> None:
    # axes 70 and 130 both lie in the north-south window (60, 150)
    phases = assign_phases([_dir(70), _dir(250), _dir(130), _dir(310)])
    assert phases[0] == phases[1] and phases[2] == phases[3]
    assert phases[0] != phases[2]
    # the road nearer a window edge (130 is 20 from 150; 70 is 10 from 60) moves
    assert phases[0] == WE and phases[2] == NS


def test_one_road_keeps_one_phase_on_both_sides_of_a_window_edge() -> None:
    # a road that bends at the junction: axes 55 and 65 lie on either side of 60
    phases = assign_phases([_dir(55), _dir(245), _dir(150)])
    assert phases[0] == phases[1] != phases[2]


def test_straight_road_and_single_approach() -> None:
    assert assign_phases([_dir(10), _dir(190)]) == [WE, WE]
    assert assign_phases([_dir(100)]) == [NS]
    assert assign_phases([]) == []


def test_assignment_is_independent_of_input_order() -> None:
    angles = [12.0, 101.0, 195.0, 280.0, 33.0]
    base = dict(zip(angles, assign_phases([_dir(a) for a in angles]), strict=True))
    rev = angles[::-1]
    assert dict(zip(rev, assign_phases([_dir(a) for a in rev]), strict=True)) == base


def test_heading_for_phase() -> None:
    assert heading_for_phase(90.0, NS) == 90.0
    assert heading_for_phase(55.0, NS) == 62.0
    assert heading_for_phase(140.0, WE) == 152.0
    assert heading_for_phase(-20.0, WE) == 340.0
    for deg in range(0, 360, 5):
        for phase in (NS, WE):
            out = heading_for_phase(float(deg), phase)
            assert phase_of_angle(out) == phase
            assert 0.0 <= out < 360.0
