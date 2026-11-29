"""Readings on recordings: a hypermeter on a steady grid, and two source beat grids.

The test strategy is in this folder's README, section 5.
"""

from __future__ import annotations

import re
from fractions import Fraction

import numpy
import pytest

from tests.timelines.metric_map.examples import bare, examples, metric_map
from timetoalign.core import Coordinate, NumberType, TimeUnit
from timetoalign.timelines.metric import MetricAddress, MetricMap

METER = "oscillator_0k3f9a2m7xq1b"

#: Bass Kick: measure, seconds as stated, hyperbeat, weight.
BASS_KICK = [
    (1, "0.061", 4, 3),
    (2, "1.561", 1, 7),
    (3, "3.061", 2, 3),
    (4, "4.561", 3, 4),
    (6, "7.561", 1, 5),
    (10, "13.561", 1, 6),
    (17, "24.061", 4, 3),
    (18, "25.561", 1, 5),
    (21, "30.061", 4, 3),
    (22, "31.561", 1, 8),
    (26, "37.561", 1, 5),
    (30, "43.561", 1, 6),
    (38, "55.561", 1, 7),
    (54, "79.561", 1, 8),
]


@pytest.mark.parametrize(("measure", "printed", "hyperbeat", "weight"), BASS_KICK)
def test_bass_kick_places_and_weighs_the_bars_as_stated(
    measure: int, printed: str, hyperbeat: int, weight: int
) -> None:
    resolved = metric_map("bass_kick").resolve()
    downbeat = MetricAddress.of({"measure": measure}, METER)
    position = resolved.get_coordinate_for(downbeat)
    # 160 quarters a minute: a 4/4 bar lasts 3/2 s, from the first beat at 0.061 s,
    # the decimal the file writes.
    exact = Fraction(61, 1000) + (measure - 1) * Fraction(3, 2)
    assert position.unit is TimeUnit.seconds
    assert position.value == float(exact)
    assert f"{position.value:.3f}" == printed
    assert resolved.get_label_at(downbeat, "hyperbeat") == hyperbeat
    assert resolved.get_weight_at(downbeat) == weight


def test_a_decimal_on_the_float_axis_is_the_decimal_it_writes() -> None:
    resolved = metric_map("bass_kick").resolve()
    third = MetricAddress.of({"measure": 1, "beat": 3}, METER)
    position = resolved.get_coordinate_for(third)
    # 0.061 + 2 * 3/8 s = 811/1000 s, which leaves the library as the float 0.811.
    assert isinstance(position.value, float)
    assert repr(position.value) == "0.811"
    assert resolved.get_address_at(0.811).to_dict() == {
        METER: {"measure": 1, "beat": 3}
    }
    assert resolved.get_address_at(position).to_dict() == {
        METER: {"measure": 1, "beat": 3}
    }
    assert resolved.get_address_at(numpy.float64(0.811)).to_dict() == {
        METER: {"measure": 1, "beat": 3}
    }


TENTHS = {
    "id": "metric_map_1",
    "timeline": "score",
    "meters": {
        "tenths": {"layers": [{"pulse": [1, 40]}, {"grouping": 10, "role": "measure"}]}
    },
    "readings": [
        {"id": "reading_1", "oscillators": [{"id": "oscillator_1", "meter": "tenths"}]}
    ],
}
#: The binary fraction the float 0.1 holds, in quarters.
DYADIC_TENTH = Fraction(3602879701896397, 36028797018963968)


def test_on_a_fraction_axis_a_float_is_the_binary_fraction_its_coordinate_holds() -> (
    None
):
    resolved = MetricMap.from_dict(
        TENTHS, unit=TimeUnit.quarters, number_type=NumberType.fraction
    ).resolve()
    layers = ("measure", "pulse")
    assert resolved.get_address_at(Fraction(1, 10), layers=layers).to_dict() == {
        "oscillator_1": {"measure": 1, "pulse": 2}
    }
    assert Coordinate(0.1, TimeUnit.quarters).value == DYADIC_TENTH
    # In whole notes the dyadic lies 1/4 of it from where the reading begins.
    refusal = re.escape(f"the position {DYADIC_TENTH / 4} is no tick of 'pulse'")
    for tenth in (0.1, Coordinate(0.1, TimeUnit.quarters), numpy.float64(0.1)):
        with pytest.raises(ValueError, match=refusal):
            resolved.get_address_at(tenth, layers=layers)
    for half in (0.5, Coordinate(0.5, TimeUnit.quarters), numpy.float64(0.5)):
        assert resolved.get_address_at(half, layers=layers).to_dict() == {
            "oscillator_1": {"measure": 1, "pulse": 6}
        }
    address = resolved.get_address_at(numpy.int64(1), layers=layers)
    assert address.to_dict() == {"oscillator_1": {"measure": 2, "pulse": 1}}
    assert [type(count) for _, count in address.counts] == [int, int]


def test_an_address_entry_and_a_coordinate_entry_at_one_instant_are_in_order() -> None:
    data = bare(examples()["metric_maps"]["bass_kick"])
    data["tempo_maps"][0]["entries"] = [
        {"at": 0.061, "bpm": 160, "per": [1, 4]},
        {"at": {METER: {"measure": 2}}, "bpm": 160, "per": [1, 4]},
        {"at": 1.561, "bpm": 160, "per": [1, 4]},
    ]
    resolved = MetricMap.from_dict(
        data, unit=TimeUnit.seconds, number_type=NumberType.float
    ).resolve()
    assert resolved.get_seconds_for(
        MetricAddress.of({"measure": 2}, METER)
    ) == Coordinate(1.561, TimeUnit.seconds)
    assert (
        resolved.get_coordinate_for(MetricAddress.of({"measure": 3}, METER)).value
        == 3.061
    )


@pytest.mark.parametrize(
    ("bpm", "seconds"),
    [(123.4, float(Fraction(300, 617))), ([617, 5], Fraction(300, 617))],
)
def test_a_float_rate_is_its_decimal_and_gives_float_seconds(
    bpm: object, seconds: float | Fraction
) -> None:
    data = {
        "id": "metric_map_1",
        "timeline": "clt_1",
        "meters": {"four_four": examples()["definitions"]["beats_only"]},
        "readings": [
            {
                "id": "reading_1",
                "oscillators": [{"id": "oscillator_1", "meter": "four_four"}],
            }
        ],
        "tempo_maps": [
            {
                "id": "tempo_map_1",
                "kind": "tempo_indication",
                "entries": [
                    {"at": {"oscillator_1": {"measure": 1}}, "bpm": bpm, "per": [1, 4]}
                ],
            }
        ],
    }
    resolved = MetricMap.from_dict(
        data, unit=TimeUnit.quarters, number_type=NumberType.fraction
    ).resolve()
    quarter = resolved.get_seconds_for(1, tempo_map="tempo_map_1")
    assert quarter.value == seconds
    assert type(quarter.value) is type(seconds)


#: The first twelve rows of ``01. See Me Coming.beats.csv`` (time, measure,
#: beat in measure), the beat grid Rekordbox states for the track.
SEE_ME_COMING = [
    ("0.082", 0, 3),
    ("0.457", 0, 4),
    ("0.832", 1, 1),
    ("1.207", 1, 2),
    ("1.582", 1, 3),
    ("1.957", 1, 4),
    ("2.332", 2, 1),
    ("2.707", 2, 2),
    ("3.082", 2, 3),
    ("3.457", 2, 4),
    ("3.832", 3, 1),
    ("4.207", 3, 2),
]


def test_a_rekordbox_grid_is_a_meter_a_start_beat_and_a_steady_tempo() -> None:
    resolved = metric_map("see_me_coming").resolve()
    grid = resolved.get_addressed_ticks(
        "beat", end=MetricAddress.of({"measure": 3, "beat": 3}, METER)
    )
    rendered = [
        (f"{time.value:.3f}", address.counts[0][1], address.counts[1][1])
        for time, address in grid
    ]
    assert rendered == SEE_ME_COMING


#: The first twelve lines of ``RWC_C025B.csv`` (time; beat label).
RWC_C025B = [
    "0.590;2",
    "1.780;3",
    "2.870;4",
    "4.010;1",
    "5.170;2",
    "6.340;3",
    "7.440;4",
    "8.550;1",
    "9.660;2",
    "10.840;3",
    "11.990;4",
    "13.090;1",
]


def test_an_annotated_beat_file_is_a_meter_a_start_beat_and_observed_times() -> None:
    data = bare(examples()["metric_maps"]["rwc_c025b"])
    data["tempo_maps"][0]["times"] = [float(line.split(";")[0]) for line in RWC_C025B]
    resolved = MetricMap.from_dict(
        data, unit=TimeUnit.seconds, number_type=NumberType.float
    ).resolve()
    grid = resolved.get_addressed_ticks(
        "beat", end=MetricAddress.of({"measure": 3, "beat": 2}, METER)
    )
    assert [
        f"{time.value:.3f};{address.counts[1][1]}" for time, address in grid
    ] == RWC_C025B
    assert [time.value for time, _ in grid] == data["tempo_maps"][0]["times"]


def test_an_observed_clock_reaches_no_further_than_its_times() -> None:
    resolved = metric_map("rwc_c025b").resolve()
    assert (
        resolved.get_coordinate_for(
            MetricAddress.of({"measure": 1, "beat": 2}, METER)
        ).value
        == 5.17
    )
    with pytest.raises(ValueError, match="outside the observed ticks"):
        resolved.get_coordinate_for(MetricAddress.of({"measure": 1, "beat": 3}, METER))


def test_a_time_of_the_clock_reads_back_as_its_tick() -> None:
    resolved = metric_map("rwc_c025b").resolve()
    assert resolved.get_address_at(1.78).to_dict() == {METER: {"measure": 0, "beat": 3}}
    assert [
        tick.value
        for tick in resolved.get_ticks(
            "pulse", end=MetricAddress.of({"measure": 1}, METER)
        )
    ] == [0.59, 1.78, 2.87]


def test_between_observed_ticks_a_time_falls_between_their_positions() -> None:
    resolved = metric_map("rwc_c025b").resolve()
    # The times are the decimals the file writes: halfway is 237/200 s.
    halfway = (Fraction("0.59") + Fraction("1.78")) / 2
    assert resolved.get_address_at(halfway, layers=("measure",)).to_dict() == {
        METER: {"measure": 0}
    }
    with pytest.raises(
        ValueError, match=r"1/2 is no tick of 'beat'; the tick before it is at 0 \("
    ):
        resolved.get_address_at(halfway)
