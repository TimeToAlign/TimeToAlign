"""Readings that vary others: Beethoven, Symphony No. 9, second movement.

The test strategy is in this folder's README, section 4.
"""

from __future__ import annotations

from fractions import Fraction

import pytest

from tests.timelines.metric_map.examples import metric_map
from timetoalign.core import Coordinate, TimeUnit
from timetoalign.timelines.metric import MetricAddress

EDITION = "reading_1p7j3e9y5wb0d"
JO = "reading_2u4h6c1o8zg3r"
ANALYST = "reading_3f5n0q7i2lk9a"
METER = "oscillator_0k3f9a2m7xq1b"
MARKING = "tempo_map_0a9s3d7f1gh5j"

#: (measure, hyperbeat, weight, a hypermeasure starts) at each bar's downbeat.
TABLES = {
    EDITION: [
        (1, 1, 2, True),
        (8, 1, 2, True),
        (9, 1, 2, True),
        *[(measure, 1, 2, True) for measure in range(55, 62)],
        (76, 1, 2, True),
        (77, 1, 2, True),
        (176, 1, 2, True),
        (177, 1, 3, True),
        (178, 2, 2, False),
        (179, 3, 2, False),
        (180, 1, 3, True),
        (233, 3, 2, False),
        (234, 1, 4, True),
        (235, 2, 2, False),
        (236, 3, 3, False),
        (237, 4, 2, False),
        (238, 1, 4, True),
    ],
    JO: [
        (1, 1, 2, True),
        (8, 1, 2, True),
        (9, 1, 4, True),
        (10, 2, 2, False),
        (11, 3, 3, False),
        (12, 4, 2, False),
        (13, 1, 4, True),
        (55, 3, 3, False),
        (56, 4, 2, False),
        (57, 1, 4, True),
        (58, 2, 2, False),
        (59, 3, 3, False),
        (60, 4, 2, False),
        (61, 1, 4, True),
        (76, 4, 2, False),
        (77, 1, 4, True),
        (175, 3, 3, False),
        (176, 4, 2, False),
        (177, 1, 3, True),
        (178, 2, 2, False),
        (179, 3, 2, False),
        (180, 1, 3, True),
        (234, 1, 4, True),
        (235, 2, 2, False),
        (236, 3, 3, False),
        (237, 4, 2, False),
    ],
    ANALYST: [
        (1, 1, 2, True),
        (8, 1, 2, True),
        (9, 1, 4, True),
        (10, 2, 2, False),
        (11, 3, 3, False),
        (12, 4, 2, False),
        (55, 3, 3, False),
        (56, 4, 2, True),
        (57, 1, 4, False),
        (58, 2, 2, False),
        (59, 3, 3, False),
        (60, 4, 2, True),
        (61, 1, 4, False),
        (74, 2, 2, False),
        (75, 3, 3, False),
        (76, 4, 2, False),
        (77, 1, 4, True),
        (78, 2, 2, False),
        (177, 1, 3, True),
        (178, 2, 2, False),
        (179, 3, 2, False),
        (180, 1, 3, True),
        (234, 1, 4, True),
        (235, 2, 2, False),
        (236, 3, 3, False),
        (237, 4, 2, False),
    ],
}

ROWS = [(reading, *row) for reading, rows in TABLES.items() for row in rows]


@pytest.mark.parametrize(("reading", "measure", "hyperbeat", "weight", "starts"), ROWS)
def test_each_reading_counts_and_weighs_the_bars_as_stated(
    reading: str, measure: int, hyperbeat: int, weight: int, starts: bool
) -> None:
    resolved = metric_map("beethoven_9_ii").resolve(reading)
    downbeat = MetricAddress.of({"measure": measure}, METER)
    assert resolved.get_label_at(downbeat, "hyperbeat") == hyperbeat
    assert resolved.get_weight_at(downbeat) == weight
    assert resolved.starts_unit_at(downbeat, "hypermeasure") is starts


def test_a_bar_lies_where_the_one_in_a_bar_meter_puts_it() -> None:
    resolved = metric_map("beethoven_9_ii").resolve(EDITION)
    position = resolved.get_coordinate_for(MetricAddress.of({"measure": 234}, METER))
    assert position == Coordinate(Fraction(699), TimeUnit.quarters)
    assert isinstance(position.value, Fraction)


@pytest.mark.parametrize(
    ("measure", "seconds", "printed"),
    [
        (1, Fraction(0), "0.000"),
        (9, Fraction(120, 29), "4.138"),
        (177, Fraction(2640, 29), "91.034"),
        (234, Fraction(3495, 29), "120.517"),
    ],
)
def test_the_tempo_marking_gives_seconds_on_request(
    measure: int, seconds: Fraction, printed: str
) -> None:
    resolved = metric_map("beethoven_9_ii").resolve(EDITION)
    time = resolved.get_seconds_for(
        MetricAddress.of({"measure": measure}, METER), tempo_map=MARKING
    )
    assert time == Coordinate(seconds, TimeUnit.seconds)
    assert isinstance(time.value, Fraction)
    assert f"{float(time.value):.3f}" == printed


def test_a_tempo_marking_is_no_clock_unless_named() -> None:
    resolved = metric_map("beethoven_9_ii").resolve(EDITION)
    with pytest.raises(ValueError, match="needs a tempo map"):
        resolved.get_seconds_for(MetricAddress.of({"measure": 9}, METER))


def test_a_varying_reading_holds_the_oscillators_of_the_readings_it_varies() -> None:
    resolved = metric_map("beethoven_9_ii").resolve(ANALYST)
    assert [oscillator.id for oscillator in resolved.oscillators] == [
        METER,
        "oscillator_1c8v5n0r4hd2e",
        "oscillator_2m6t1z9w3yp7s",
        "oscillator_3h0b7g5k2uj8x",
        "oscillator_4q9d3f6l1ci5n",
    ]
