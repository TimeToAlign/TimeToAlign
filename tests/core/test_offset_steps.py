"""An offset step and its inverse on a float axis (see README)."""

from __future__ import annotations

import math
from decimal import Decimal
from fractions import Fraction

import numpy as np
import pyarrow as pa
import pytest

from timetoalign.core.enums import NumberType
from timetoalign.core.time import (
    _OFFSET_DECIMAL_CONTEXT,
    _decimal_step_column,
    _double_keys,
    _key_doubles,
    _preimage_shortcuts,
    _qualifying,
    _shift_float_column,
    _shortest_preimage,
    _shortest_preimage_column,
    build_number_struct_array,
    coordinate_to_struct,
    shift_held_number,
    shift_held_number_column,
    shift_number,
    shift_number_column,
    subtract_coordinates,
)

# (position, offset, sum, the position read back from the sum)
ROUND_TRIPS = [
    (8.925260770975056, 3.639, 12.564260770975055, 8.925260770975056),
    (27.253, 59.711995464852606, 86.9649954648526, 27.253),
    (99700 / 44100, 76.70371459980326, 78.96448557485995, 2.26077097505669),
    (12345 / 44100, 76.70371459980326, 76.98364657259238, 0.27993197278912),
    (0.45519, 0.7, 1.15519, 0.45519),
    (0.1, 0.2, 0.3, 0.1),
    (1.0, -0.3, 0.7, 1.0),
    (0.30000000000000004, 0.2, 0.5, 0.3),
]


def _add(value: float, offset: float) -> float:
    return float(shift_number(value, offset, subtract=False))


def _subtract(value: float, offset: float) -> float:
    return float(shift_number(value, offset, subtract=True))


def _column(values: list[float | None], offset: float, *, subtract: bool) -> list:
    cells = build_number_struct_array(
        pa.array(values, pa.float64()), number_type=NumberType.float
    )
    shifted = shift_number_column(cells, offset, NumberType.float, subtract=subtract)
    return [None if cell is None else cell["value"] for cell in shifted.to_pylist()]


@pytest.mark.parametrize(("position", "offset", "total", "back"), ROUND_TRIPS)
def test_adding_again_gives_back_every_sum(
    position: float, offset: float, total: float, back: float
) -> None:
    assert _add(position, offset) == total
    assert _subtract(total, offset) == back
    assert _add(back, offset) == total


def test_the_shortest_preimage_is_taken_beyond_the_neighbours() -> None:
    offset, total = 59.711995464852606, 69.5441954648526
    difference = 9.832199999999993
    above = [math.nextafter(difference, math.inf)]
    for _ in range(3):
        above.append(math.nextafter(above[-1], math.inf))

    assert _add(difference, offset) != total
    assert [_add(value, offset) == total for value in above] == [True] * 4
    assert above[3] == 9.8322
    assert _add(9.8322, offset) == total
    assert _subtract(total, offset) == 9.8322


def test_a_shorter_preimage_wins_over_a_qualifying_difference() -> None:
    position = _add(_add(0.0, 48.352), 80.92264145816493)
    assert position == 129.27464145816492
    difference = 48.35199999999999
    assert _add(difference, 80.92264145816493) == position
    assert _subtract(position, 80.92264145816493) == 48.352
    assert _subtract(48.352, 48.352) == 0.0
    assert _column([position], 80.92264145816493, subtract=True) == [48.352]


def _rewrite_sample() -> tuple[list[float], float]:
    generator = np.random.default_rng(20261130)
    samples = generator.integers(0, 44100 * 600, 1000) / 44100
    doubles = generator.uniform(0, 600, 1000)
    offset = 76.70371459980326
    values = [float(value) for value in np.concatenate([samples, doubles])]
    return [_add(value, offset) for value in values], offset


def test_a_rewrite_gives_back_every_sum_on_a_seeded_sample() -> None:
    totals, offset = _rewrite_sample()
    assert [_add(_subtract(total, offset), offset) for total in totals] == totals
    read = _column(totals, offset, subtract=True)
    assert _column(read, offset, subtract=False) == totals


def test_short_decimals_come_back_under_long_offsets() -> None:
    generator = np.random.default_rng(20261130)
    decimals = generator.choice([3, 5], 2000)
    positions = [
        round(float(value), int(places))
        for value, places in zip(generator.uniform(0, 600, 2000), decimals)
    ]
    offsets = [float(value) for value in generator.uniform(1, 200, 2000)]
    recovered = sum(
        _subtract(_add(position, offset), offset) == position
        for position, offset in zip(positions, offsets)
    )
    # The decimal difference alone gives back 1,198 of them.
    assert recovered == 2000


def test_a_value_no_addition_gives_is_carried_to_the_decimal_difference() -> None:
    assert _subtract(0.30000000000000004, 1.0) == -0.7
    assert _add(-0.7, 1.0) == 0.3
    assert _subtract(0.30000000000000004, -1.0) == 1.3
    assert _add(1.3, -1.0) == 0.3


def test_column_and_scalar_agree_on_the_fixed_list() -> None:
    for position, offset, total, back in ROUND_TRIPS:
        assert _column([position, None], offset, subtract=False) == [total, None]
        assert _column([total, None], offset, subtract=True) == [back, None]


@pytest.mark.parametrize("offset", [76.70371459980326, 3.639])
def test_column_and_scalar_agree_on_a_seeded_sample(offset: float) -> None:
    generator = np.random.default_rng(20261130)
    samples = generator.integers(0, 44100 * 600, 2000) / 44100
    doubles = generator.uniform(0, 600, 2000)
    values = [float(value) for value in np.concatenate([samples, doubles])]
    totals = [_add(value, offset) for value in values]

    assert _column(values, offset, subtract=False) == totals
    assert _column(totals, offset, subtract=True) == [
        _subtract(total, offset) for total in totals
    ]
    assert _column(values, offset, subtract=True) == [
        _subtract(value, offset) for value in values
    ]
    short = [round(value, 5) for value in doubles[:2000].tolist()]
    sums = [_add(value, 59.711995464852606) for value in short]
    assert _column(sums, 59.711995464852606, subtract=True) == [
        _subtract(total, 59.711995464852606) for total in sums
    ]
    # A stray 1e-60 spans more decades than decimal256 holds: one cell at a time.
    spread = totals[:50] + [1e-60]
    assert _column(spread, offset, subtract=True) == [
        _subtract(value, offset) for value in spread
    ]


def _shortcut_classes() -> dict[str, tuple[np.ndarray, float]]:
    """Seeded positions and their offset, one class per way the read can part."""
    generator = np.random.default_rng(20261130)
    size = 300
    return {
        "k/44100": (
            generator.integers(0, 44100 * 600, size) / 44100,
            76.70371459980326,
        ),
        "5 decimals": (
            np.round(generator.uniform(0, 600, size), 5),
            59.711995464852606,
        ),
        "under 1 ms": (generator.uniform(0, 1e-3, size), 39702.67),
        "under 1e-12": (generator.uniform(0, 1e-12, size), 1234.57),
        "under 1e-200": (generator.uniform(0, 1e-200, size), 1e-190),
        "near 1e308": (generator.uniform(0, 7e307, size), 1e308),
        "subnormal": (generator.integers(1, 10_000, size) * 5e-324, 1e-320),
        "negative position": (-generator.uniform(0, 50, size), 80.92264145816493),
        "negative offset": (generator.uniform(0, 50, size), -80.92264145816493),
        "17 digits": (generator.uniform(0, 200, size), 48.35496079128638),
    }


# Rows the column shortcut settles, of 2 * 300 values plus the offset's three.
SHORTCUT_SETTLED = {
    "k/44100": 420,
    "5 decimals": 387,
    "under 1 ms": 439,
    "under 1e-12": 352,
    "17 digits": 478,
    "negative position": 457,
    "negative offset": 466,
}


def _difference(value: float, offset: float) -> float:
    return float(
        _OFFSET_DECIMAL_CONTEXT.subtract(Decimal(repr(value)), Decimal(repr(offset)))
    )


def _settled_by_shortcut(values: np.ndarray, offset: float) -> int:
    """How many rows with a first preimage the column shortcut settles."""
    nearest = np.array([_difference(float(value), offset) for value in values])
    start = _double_keys(nearest)
    members, found = start.copy(), _qualifying(start, values, offset)
    for step in (1, 2):
        for sign in (-1, 1):
            rows = np.flatnonzero(~found)
            keys = start[rows] + sign * step
            passed = _qualifying(keys, values[rows], offset)
            members[rows[passed]], found[rows[passed]] = keys[passed], True
    rows = np.flatnonzero(found & (values != offset))
    settled, _ = _preimage_shortcuts(
        values[rows], nearest[rows], _key_doubles(members[rows]), offset
    )
    return int(settled.sum())


@pytest.mark.parametrize("name", list(_shortcut_classes()))
def test_the_shortcut_gives_the_full_search_result(name: str) -> None:
    positions, offset = _shortcut_classes()[name]
    images = [_add(float(position), offset) for position in positions]
    values = (
        images
        + [math.nextafter(image, math.inf) for image in images]
        + [offset, math.nextafter(offset, -math.inf), math.nextafter(offset, math.inf)]
    )
    full = [
        _shortest_preimage(value, offset, _difference(value, offset), exhaustive=True)
        for value in values
    ]
    fast = [
        _shortest_preimage(value, offset, _difference(value, offset))
        for value in values
    ]
    assert fast == full
    assert [math.copysign(1.0, item) for item in fast] == [
        math.copysign(1.0, item) for item in full
    ]
    # The float lane of the column step: storage cells cannot mirror 1e308.
    column = pa.array(values, pa.float64())
    assert _shift_float_column(column, offset, subtract=True).to_pylist() == full
    nearest = _decimal_step_column(column, offset, subtract=True)
    if name in SHORTCUT_SETTLED:
        assert nearest is not None
        for exhaustive in (False, True):
            read = _shortest_preimage_column(
                column, nearest, offset, exhaustive=exhaustive
            )
            assert read.to_pylist() == full
        assert _settled_by_shortcut(np.array(values), offset) == SHORTCUT_SETTLED[name]
    else:
        # Magnitudes decimal256 cannot hold: the column reads one cell at a time.
        assert nearest is None


def test_a_difference_is_binary_not_an_offset_step() -> None:
    assert subtract_coordinates(0.3, 0.1)["value"] == 0.19999999999999998
    cells = subtract_coordinates(coordinate_to_struct(0.3), coordinate_to_struct(0.1))
    assert cells["value"] == 0.19999999999999998
    exact = subtract_coordinates(Fraction(1, 3), Fraction(1, 6))
    assert (exact["numerator"], exact["denominator"]) == (1, 6)


# (position, offset, extent, the step alone, the held position carried down)
HELD = [
    (54.87869330429922, 54.87869330429923, 10.0, -1e-14, 0.0),
    (
        61.37011306564307,
        60.21362779750172,
        1.1564852681413496,
        1.15648526814135,
        1.1564852681413496,
    ),
    (61.37011306564307, 60.21362779750172, None, 1.15648526814135, 1.15648526814135),
    (0.3, 0.1, 0.2, 0.2, 0.2),
    (50.0, 48.352, 10.0, 1.648, 1.648),
]


@pytest.mark.parametrize(("position", "offset", "extent", "step", "held"), HELD)
def test_a_held_position_is_carried_down_into_the_child(
    position: float, offset: float, extent: float | None, step: float, held: float
) -> None:
    assert _subtract(position, offset) == step
    assert shift_held_number(position, offset, extent) == held
    cells = build_number_struct_array(
        pa.array([position, None], pa.float64()), number_type=NumberType.float
    )
    column = shift_held_number_column(cells, offset, extent, NumberType.float)
    assert [None if cell is None else cell["value"] for cell in column.to_pylist()] == [
        held,
        None,
    ]


def test_an_exact_held_position_needs_no_clamp() -> None:
    assert shift_held_number(
        Fraction(3, 10), Fraction(1, 10), Fraction(1, 5)
    ) == Fraction(1, 5)
