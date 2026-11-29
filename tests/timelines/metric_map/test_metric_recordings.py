"""Readings on recordings: a hypermeter on a steady grid, and two source beat grids.

The test strategy is in this folder's README, section 5.
"""

from __future__ import annotations

from fractions import Fraction

import pytest

from tests.timelines.metric_map.examples import bare, examples, metric_map
from timetoalign.core import NumberType, TimeUnit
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
    # 160 quarters a minute: a 4/4 bar lasts 3/2 s, from the first beat at 0.061 s.
    exact = Fraction(0.061) + (measure - 1) * Fraction(3, 2)
    assert position.unit is TimeUnit.seconds
    assert position.value == float(exact)
    assert f"{position.value:.3f}" == printed
    assert resolved.get_label_at(downbeat, "hyperbeat") == hyperbeat
    assert resolved.get_weight_at(downbeat) == weight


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
    halfway = (Fraction(0.59) + Fraction(1.78)) / 2
    assert resolved.get_address_at(halfway, layers=("measure",)).to_dict() == {
        METER: {"measure": 0}
    }
    with pytest.raises(
        ValueError, match=r"1/2 is no tick of 'beat'; the tick before it is at 0 \("
    ):
        resolved.get_address_at(halfway)
