"""IPL ``cars`` section (parked-vehicle generators): write, read back, compare."""

from __future__ import annotations

import dataclasses
import math
from pathlib import Path

import pytest

from saearth.writers._text import TextFormatError
from saearth.writers.ipl import (
    CarGenFlags,
    IplCar,
    IplEnex,
    IplInst,
    car_angle_from_heading,
    format_ipl,
    heading_from_car_angle,
    parse_ipl,
    write_ipl,
)

CARS = [
    IplCar(10.5, -20.25, 31.5, 0.0),
    IplCar(-2999.0, 2999.0, 0.0, -math.pi / 2, 593, -1, -1, int(CarGenFlags(3)), 0, 0),
    IplCar(1.0, 2.0, 3.0, 3.14159, 531, 1, 2, int(CarGenFlags.FORCE_SPAWN), 25, 10),
    IplCar(1.0, 2.0, 3.0, 1.0, -1, -1, -1, int(CarGenFlags.IGNORE_POPULATION_LIMIT), 100, 100),
    IplCar(0.0, 0.0, 0.0, 0.0, 611, 126, 0, 0, 0, 0, 0, 65535),
]


def test_cars_round_trip(tmp_path: Path) -> None:
    inst = IplInst(1, "a", 0, 0, 0, 0, 0, 0, 0, 1)
    path = tmp_path / "parked.ipl"
    write_ipl([CARS[0], inst, *CARS[1:]], path)
    text = path.read_text(encoding="ascii")
    assert text.index("inst\n") < text.index("cars\n")
    back = parse_ipl(path)
    assert back[0] == inst
    cars = back[1:]
    assert len(cars) == len(CARS)
    for got, want in zip(cars, CARS, strict=True):
        assert isinstance(got, IplCar)
        assert got.angle == pytest.approx(want.angle, abs=1e-6)
        assert dataclasses.replace(got, angle=want.angle) == want
    assert format_ipl(back) == text


def test_cars_line_layout() -> None:
    text = format_ipl([CARS[1]])
    assert text == "cars\n-2999, 2999, 0, -1.570796, 593, -1, -1, 3, 0, 0, -1, -1\nend\n"


def test_cars_parse_stock_style() -> None:
    sample = "inst\nend\ncars\n1, 2, 3, 0.5, -1, -1, -1, 0, 10, 25, 0, 0\nend\njump\nend\n"
    (car,) = parse_ipl(sample)
    assert car == IplCar(1, 2, 3, 0.5, -1, -1, -1, 0, 10, 25, 0, 0)
    with pytest.raises(TextFormatError, match="12 fields"):
        parse_ipl("cars\n1, 2, 3\nend\n")


@pytest.mark.parametrize(
    "bad",
    [
        dataclasses.replace(CARS[0], model_id=399),
        dataclasses.replace(CARS[0], model_id=612),
        dataclasses.replace(CARS[0], colour1=-2),
        dataclasses.replace(CARS[0], colour2=128),
        dataclasses.replace(CARS[0], flags=4),
        dataclasses.replace(CARS[0], alarm=101),
        dataclasses.replace(CARS[0], door_lock=-1),
        dataclasses.replace(CARS[0], max_delay=70000),
        dataclasses.replace(CARS[0], z=float("nan")),
    ],
)
def test_cars_rejects(bad: IplCar) -> None:
    with pytest.raises(TextFormatError):
        format_ipl([bad])


def test_unknown_entry_is_refused() -> None:
    with pytest.raises(TextFormatError, match="not an IPL entry"):
        format_ipl([object()])  # type: ignore[list-item]


def test_car_angle_convention() -> None:
    # Nose north (+Y) is the model's own facing: angle 0.
    assert car_angle_from_heading(90.0) == 0.0
    # Nose west (-X): a quarter turn counter-clockwise.
    assert car_angle_from_heading(180.0) == pytest.approx(math.pi / 2)
    assert car_angle_from_heading(0.0) == pytest.approx(-math.pi / 2)
    assert car_angle_from_heading(270.0) == pytest.approx(math.pi)
    for heading in (0.0, 45.0, 90.0, 179.0, 271.5, 359.0):
        angle = car_angle_from_heading(heading)
        assert -math.pi < angle <= math.pi
        assert heading_from_car_angle(angle) == pytest.approx(heading)
        # The nose direction the game computes, (-sin a, cos a), matches the heading.
        nose = (-math.sin(angle), math.cos(angle))
        want = (math.cos(math.radians(heading)), math.sin(math.radians(heading)))
        assert nose == pytest.approx(want, abs=1e-9)


def test_enex_and_cars_together() -> None:
    enex = IplEnex(0, 0, 0, 0, 1, 1, 8, 1, 1, 1, 0, 0, 4, "A")
    text = format_ipl([CARS[0], enex])
    assert text.index("enex") < text.index("cars")
    assert parse_ipl(text) == [enex, CARS[0]]
