"""The comparison of a reading's measures with a MeasureMap.

The test strategy is in this folder's README, section 7.
"""

from __future__ import annotations

import warnings
from fractions import Fraction
from pathlib import Path
from typing import Any

import pytest

from timetoalign.core import (
    Coordinate,
    Duration,
    IrregularMeasure,
    MeasureConstituent,
    NumberType,
    RegularMeasure,
    TimeUnit,
)
from timetoalign.loader.alignment.performance_precision import (
    PerformancePrecisionLoader,
)
from timetoalign.maps import FloatingMeasureMap
from timetoalign.testdata import ensure_data
from timetoalign.timelines.metric import MetricAddress, MetricMap
from timetoalign.timelines.metric_check import (
    CheckedMeasure,
    UncheckedMeasure,
    compare_with_measure_map,
)
from timetoalign.timelines.structure import MeasureMap

_SPECIMEN = ensure_data("performance_precision")
assert isinstance(_SPECIMEN, Path)
PERFORMANCE_PRECISION: Path = _SPECIMEN

FIRST = "oscillator_0k3f9a2m7xq1b"
SECOND = "oscillator_1c8v5n0r4hd2e"
THIRD = "oscillator_2m6t1z9w3yp7s"
FOURTH = "oscillator_3h0b7g5k2uj8x"

METERS: dict[str, Any] = {
    "four_four": {
        "layers": [
            {"pulse": [1, 4], "role": "beat"},
            {"grouping": 4, "role": "measure"},
        ]
    },
    "three_four": {
        "layers": [
            {"pulse": [1, 4], "role": "beat"},
            {"grouping": 3, "role": "measure"},
        ]
    },
    "two_four": {
        "layers": [
            {"pulse": [1, 4], "role": "beat"},
            {"grouping": 2, "role": "measure"},
        ]
    },
    "three_two": {
        "layers": [
            {"pulse": [1, 4]},
            {"grouping": 2, "role": "beat", "name": "half"},
            {"grouping": 3, "role": "measure", "name": "3/2 measure"},
        ]
    },
    "twelve_eight": {
        "layers": [
            {"pulse": [1, 8]},
            {"grouping": 3, "role": "beat"},
            {"grouping": 4, "role": "measure"},
        ]
    },
}

HYPERMETERS: dict[str, Any] = {
    "four_bars": {
        "layers": [
            {"pulse": [3, 4], "role": "hyperbeat"},
            {"grouping": 4, "role": "hypermeasure"},
        ]
    }
}


def _metric_map(*oscillators: dict[str, Any]) -> MetricMap:
    return MetricMap.from_dict(
        {
            "id": "metric_map_check",
            "timeline": "clt_check",
            "meters": METERS,
            "hypermeters": HYPERMETERS,
            "readings": [{"id": "reading_check", "oscillators": list(oscillators)}],
        },
        unit=TimeUnit.quarters,
        number_type=NumberType.fraction,
    )


def _q(value: int | Fraction) -> Coordinate:
    return Coordinate(Fraction(value), TimeUnit.quarters)


def _d(value: int | Fraction) -> Duration:
    return Duration(Fraction(value), TimeUnit.quarters)


def _at(oscillator: str, measure: int) -> MetricAddress:
    return MetricAddress.of({"measure": measure}, oscillator)


def _pickup_four_then_three() -> MeasureMap:
    """A pickup of a quarter, two bars of 4/4, three bars of 3/4."""
    return MeasureMap.from_rows(
        [
            {"count": 1, "time_signature": "4/4", "actual_length": 1},
            {"count": 2, "number": 1},
            {"count": 4, "number": 3, "time_signature": "3/4"},
            {"count": 6, "number": 5},
        ]
    )


def _change_of_meter(
    four_four: Any = None, three_four_until: dict[str, int] | None = None
) -> MetricMap:
    """The change of meter of the format: a 4/4 until its bar 3, then a 3/4."""
    second: dict[str, Any] = {
        "id": SECOND,
        "meter": "three_four",
        "from": {FIRST: {"measure": 3}},
    }
    if three_four_until is not None:
        second["until"] = three_four_until
    return _metric_map(
        {
            "id": FIRST,
            "meter": four_four or {"use": "four_four", "start_beat": 4},
            "until": {"measure": 3},
        },
        second,
    )


def _pairs(items: tuple[CheckedMeasure, ...]) -> list[tuple[Any, ...]]:
    """Each pair as (count, number, address, starts, lengths); None where absent."""
    return [
        (
            None if item.measure is None else item.measure.count,
            None if item.measure is None else item.measure.number,
            None if item.address is None else item.address.to_dict(),
            item.expected_start,
            item.found_start,
            item.expected_length,
            item.found_length,
        )
        for item in items
    ]


def _unchecked(items: tuple[UncheckedMeasure, ...]) -> list[tuple[int | None, str]]:
    return [(item.measure.count, item.reason) for item in items]


# region 1. Agreement


def test_a_reading_with_a_pickup_and_a_change_of_meter_agrees() -> None:
    measure_map = _pickup_four_then_three()
    metric_map = _change_of_meter()
    measures_before, metric_before = list(measure_map), metric_map.to_dict()

    check = compare_with_measure_map(metric_map, measure_map)

    assert check.is_consistent is True
    assert check.differences == ()
    assert check.not_checked == ()
    assert check.oscillators == (FIRST, SECOND)
    assert check.reading == "reading_check"
    assert check.measure_map == measure_map.id
    assert (check.measure_count, check.reading_measure_count) == (6, 6)
    assert _pairs(check.matches) == [
        (1, 0, {FIRST: {"measure": 0}}, _q(0), _q(0), _d(1), _d(1)),
        (2, 1, {FIRST: {"measure": 1}}, _q(1), _q(1), _d(4), _d(4)),
        (3, 2, {FIRST: {"measure": 2}}, _q(5), _q(5), _d(4), _d(4)),
        (4, 3, {SECOND: {"measure": 1}}, _q(9), _q(9), _d(3), _d(3)),
        (5, 4, {SECOND: {"measure": 2}}, _q(12), _q(12), _d(3), _d(3)),
        (6, 5, {SECOND: {"measure": 3}}, _q(15), _q(15), _d(3), _d(3)),
    ]
    for item in check.matches:
        assert isinstance(item.found_start, Coordinate)
        assert isinstance(item.found_start.value, Fraction)
        assert isinstance(item.found_length, Duration)
        assert isinstance(item.found_length.value, Fraction)
    # Neither object is changed.
    assert list(measure_map) == measures_before
    assert metric_map.to_dict() == metric_before


def test_the_pickup_is_compared_with_measure_zero() -> None:
    check = compare_with_measure_map(
        _change_of_meter(four_four="four_four"), _pickup_four_then_three()
    )
    assert check.is_consistent is False
    assert check.matches == ()
    assert _pairs(check.differences) == [
        (1, 0, {FIRST: {"measure": 1}}, _q(0), _q(0), _d(1), _d(4)),
        (2, 1, {FIRST: {"measure": 2}}, _q(1), _q(4), _d(4), _d(4)),
        (3, 2, {SECOND: {"measure": 1}}, _q(5), _q(8), _d(4), _d(3)),
        (4, 3, {SECOND: {"measure": 2}}, _q(9), _q(11), _d(3), _d(3)),
        (5, 4, {SECOND: {"measure": 3}}, _q(12), _q(14), _d(3), _d(3)),
        (6, 5, {SECOND: {"measure": 4}}, _q(15), _q(17), _d(3), _d(1)),
    ]
    assert (check.measure_count, check.reading_measure_count) == (6, 6)


# endregion

# region 2. Differences


def test_a_measure_the_reading_lacks_is_a_difference() -> None:
    check = compare_with_measure_map(
        _change_of_meter(three_four_until={"measure": 3}), _pickup_four_then_three()
    )
    assert check.is_consistent is False
    assert len(check.matches) == 5
    assert _pairs(check.differences) == [(6, 5, None, _q(15), None, _d(3), None)]
    assert (check.measure_count, check.reading_measure_count) == (6, 5)


def test_every_wrong_length_is_listed_with_exact_values() -> None:
    measure_map = MeasureMap.from_rows(
        [{"count": 1, "time_signature": "4/4"}, {"count": 3}]
    )
    check = compare_with_measure_map(
        _metric_map({"id": FIRST, "meter": "three_four"}), measure_map
    )
    assert check.matches == ()
    assert _pairs(check.differences) == [
        (1, 1, {FIRST: {"measure": 1}}, _q(0), _q(0), _d(4), _d(3)),
        (2, 2, {FIRST: {"measure": 2}}, _q(4), _q(3), _d(4), _d(3)),
        (3, 3, {FIRST: {"measure": 3}}, _q(8), _q(6), _d(4), _d(3)),
        (None, None, {FIRST: {"measure": 4}}, None, _q(9), None, _d(3)),
    ]
    assert (check.measure_count, check.reading_measure_count) == (3, 4)


def test_measures_past_the_measure_map_count_where_the_reading_ends() -> None:
    measure_map = MeasureMap.from_rows(
        [{"count": 1, "time_signature": "3/4"}, {"count": 2}]
    )
    check = compare_with_measure_map(
        _metric_map({"id": FIRST, "meter": "three_four", "until": {"measure": 4}}),
        measure_map,
    )
    assert len(check.matches) == 2
    assert _pairs(check.differences) == [
        (None, None, {FIRST: {"measure": 3}}, None, _q(6), None, _d(3)),
    ]


# endregion

# region 3. Measures not checked


def test_a_split_measure_is_not_checked_and_the_comparison_resumes() -> None:
    measure_map = MeasureMap.from_rows(
        [
            {"count": 1, "time_signature": "4/4"},
            {"count": 2},
            {"count": 3, "actual_length": 2},
            {"count": 4, "number": 3, "actual_length": 2, "offset_within_measure": 2},
            {"count": 5, "number": 4},
            {"count": 6, "number": 5},
        ]
    )
    assert isinstance(measure_map[2], IrregularMeasure)
    assert isinstance(measure_map[3], MeasureConstituent)
    check = compare_with_measure_map(
        _metric_map({"id": FIRST, "meter": "four_four"}), measure_map
    )
    assert check.is_consistent is True
    assert _unchecked(check.not_checked) == [
        (3, "irregular_length"),
        (4, "split_measure"),
    ]
    assert [item.description for item in check.not_checked] == [
        "its actual length of 2 quarters differs from its nominal length of 4",
        "a part of a split measure, at offset 2 quarters of its nominal measure",
    ]
    assert _pairs(check.matches) == [
        (1, 1, {FIRST: {"measure": 1}}, _q(0), _q(0), _d(4), _d(4)),
        (2, 2, {FIRST: {"measure": 2}}, _q(4), _q(4), _d(4), _d(4)),
        (5, 4, {FIRST: {"measure": 4}}, _q(12), _q(12), _d(4), _d(4)),
        (6, 5, {FIRST: {"measure": 5}}, _q(16), _q(16), _d(4), _d(4)),
    ]
    assert (check.measure_count, check.reading_measure_count) == (6, 5)


def test_an_odd_bar_is_not_checked_and_the_two_never_meet_again() -> None:
    measure_map = MeasureMap.from_rows(
        [
            {"count": 1, "time_signature": "4/4"},
            {"count": 2},
            {"count": 3, "actual_length": [19, 4]},
            {"count": 4},
            {"count": 5},
        ]
    )
    assert isinstance(measure_map[3], RegularMeasure)
    check = compare_with_measure_map(
        _metric_map({"id": FIRST, "meter": "four_four"}), measure_map
    )
    assert check.is_consistent is True
    assert len(check.matches) == 2
    assert _unchecked(check.not_checked) == [
        (3, "irregular_length"),
        (4, "not_met"),
        (5, "not_met"),
    ]
    assert check.not_checked[0].description == (
        "its actual length of 19/4 quarters differs from its nominal length of 4"
    )
    assert check.not_checked[1].description == (
        "it follows a measure not checked, and the reading has no barline at its start"
    )


# endregion

# region 4. Overlap and hypermeter


def test_an_overlapping_meter_and_a_hypermeter_are_not_compared() -> None:
    measure_map = MeasureMap.from_rows(
        [{"count": 1, "time_signature": "3/4"}, {"count": 4}]
    )
    metric_map = _metric_map(
        {"id": FIRST, "meter": "three_four"},
        {
            "id": SECOND,
            "meter": "three_two",
            "from": {FIRST: {"measure": 2}},
            "until": {"measure": 2},
        },
        {"id": THIRD, "hypermeter": "four_bars", "from": {FIRST: {"measure": 1}}},
    )
    check = compare_with_measure_map(metric_map, measure_map)
    assert check.oscillators == (FIRST,)
    assert check.is_consistent is True
    assert [item.address for item in check.matches] == [
        _at(FIRST, measure) for measure in (1, 2, 3, 4)
    ]


def test_the_first_successor_listed_continues_the_chain() -> None:
    measure_map = MeasureMap.from_rows(
        [
            {"count": 1, "time_signature": "4/4"},
            {"count": 2},
            {"count": 3, "time_signature": "3/4"},
            {"count": 4},
        ]
    )
    metric_map = _metric_map(
        {"id": FIRST, "meter": "four_four", "until": {"measure": 3}},
        {"id": SECOND, "meter": "three_four", "from": {FIRST: {"measure": 3}}},
        {"id": THIRD, "meter": "three_two", "from": {FIRST: {"measure": 3}}},
    )
    check = compare_with_measure_map(metric_map, measure_map)
    assert check.oscillators == (FIRST, SECOND)
    assert check.is_consistent is True


# endregion

# region 5. Performance Precision


def test_the_chopin_reading_agrees_with_the_performance_precision_measures() -> None:
    measure_map = PerformancePrecisionLoader().load(PERFORMANCE_PRECISION).measure_map
    metric_map = _metric_map(
        {
            "id": FIRST,
            "meter": {"use": "twelve_eight", "start_beat": [14, 3]},
            "until": {"measure": 33},
        },
        {
            "id": SECOND,
            "meter": "three_four",
            "from": {FIRST: {"measure": 33}},
            "until": {"measure": 3},
        },
        {
            "id": THIRD,
            "meter": "two_four",
            "from": {SECOND: {"measure": 3}},
            "until": {"measure": 2},
        },
        {"id": FOURTH, "meter": "twelve_eight", "from": {THIRD: {"measure": 2}}},
    )
    check = compare_with_measure_map(metric_map, measure_map)
    assert check.is_consistent is True
    assert check.differences == ()
    assert check.not_checked == ()
    assert check.oscillators == (FIRST, SECOND, THIRD, FOURTH)
    assert (check.measure_count, check.reading_measure_count) == (38, 38)
    lengths = [Fraction(1, 2)] + [Fraction(6)] * 32 + [Fraction(3)] * 2
    lengths += [Fraction(2)] + [Fraction(6)] * 2
    assert [item.found_length for item in check.matches] == [
        _d(value) for value in lengths
    ]
    starts = [sum(lengths[:index], Fraction(0)) for index in range(38)]
    assert [item.found_start for item in check.matches] == [
        _q(value) for value in starts
    ]
    assert [item.address for item in check.matches] == [
        *(_at(FIRST, measure) for measure in range(33)),
        _at(SECOND, 1),
        _at(SECOND, 2),
        _at(THIRD, 1),
        _at(FOURTH, 1),
        _at(FOURTH, 2),
    ]
    assert [item.measure.count for item in check.matches if item.measure] == list(
        range(1, 39)
    )


# endregion


def test_a_recording_axis_is_refused() -> None:
    metric_map = MetricMap.from_dict(
        {
            "id": "metric_map_check",
            "timeline": "cpt_check",
            "meters": METERS,
            "readings": [
                {
                    "id": "reading_check",
                    "oscillators": [{"id": FIRST, "meter": "four_four"}],
                }
            ],
        },
        unit=TimeUnit.seconds,
        number_type=NumberType.float,
    )
    with pytest.raises(
        ValueError,
        match="compared with a MeasureMap on a score's axis, in quarters or whole "
        "notes, not in seconds",
    ):
        compare_with_measure_map(
            metric_map, MeasureMap.from_rows([{"count": 1, "time_signature": "4/4"}])
        )


# endregion

# region 9. Overriding meters


def _varied_and_varying(overriding: dict[str, Any]) -> MetricMap:
    """A 4/4 running on, and a reading varying it with *overriding*."""
    return MetricMap.from_dict(
        {
            "id": "metric_map_check",
            "timeline": "clt_check",
            "meters": METERS,
            "readings": [
                {
                    "id": "reading_varied",
                    "oscillators": [{"id": FIRST, "meter": "four_four"}],
                },
                {
                    "id": "reading_varying",
                    "varies": "reading_varied",
                    "oscillators": [{"id": SECOND, **overriding}],
                },
            ],
        },
        unit=TimeUnit.quarters,
        number_type=NumberType.fraction,
    )


def _three_four_over_bars_3_to_6(overrides: bool | str) -> MetricMap:
    return _varied_and_varying(
        {
            "meter": {"use": "three_four", "overrides": overrides},
            "from": {FIRST: {"measure": 3}},
            "until": {"measure": 5},
        }
    )


def _two_bars_four_bars_of_three_two_bars() -> MeasureMap:
    return MeasureMap.from_rows(
        [
            {"count": 1, "time_signature": "4/4"},
            {"count": 3, "time_signature": "3/4"},
            {"count": 7, "time_signature": "4/4"},
            {"count": 8},
        ]
    )


@pytest.mark.parametrize("overrides", [True, "four_four"])
def test_an_overriding_meter_is_compared_over_its_stretch(
    overrides: bool | str,
) -> None:
    check = compare_with_measure_map(
        _three_four_over_bars_3_to_6(overrides),
        _two_bars_four_bars_of_three_two_bars(),
        reading="reading_varying",
    )
    assert check.oscillators == (FIRST, SECOND, FIRST)
    assert check.is_consistent is True
    assert check.not_checked == ()
    assert (check.measure_count, check.reading_measure_count) == (8, 8)
    assert _pairs(check.matches) == [
        (1, 1, {FIRST: {"measure": 1}}, _q(0), _q(0), _d(4), _d(4)),
        (2, 2, {FIRST: {"measure": 2}}, _q(4), _q(4), _d(4), _d(4)),
        (3, 3, {SECOND: {"measure": 1}}, _q(8), _q(8), _d(3), _d(3)),
        (4, 4, {SECOND: {"measure": 2}}, _q(11), _q(11), _d(3), _d(3)),
        (5, 5, {SECOND: {"measure": 3}}, _q(14), _q(14), _d(3), _d(3)),
        (6, 6, {SECOND: {"measure": 4}}, _q(17), _q(17), _d(3), _d(3)),
        (7, 7, {FIRST: {"measure": 6}}, _q(20), _q(20), _d(4), _d(4)),
        (8, 8, {FIRST: {"measure": 7}}, _q(24), _q(24), _d(4), _d(4)),
    ]


#: The 4/4 chain alone against the bars of the MeasureMap of case 9.
FOUR_FOUR_CHAIN = [
    (3, 3, {FIRST: {"measure": 3}}, _q(8), _q(8), _d(3), _d(4)),
    (4, 4, {FIRST: {"measure": 4}}, _q(11), _q(12), _d(3), _d(4)),
    (5, 5, {FIRST: {"measure": 5}}, _q(14), _q(16), _d(3), _d(4)),
    (6, 6, {FIRST: {"measure": 6}}, _q(17), _q(20), _d(3), _d(4)),
    (7, 7, {FIRST: {"measure": 7}}, _q(20), _q(24), _d(4), _d(4)),
    (8, 8, None, _q(24), None, _d(4), None),
]


@pytest.mark.parametrize(
    ("reading", "overrides"),
    [("reading_varied", True), ("reading_varying", "two_four")],
)
def test_without_an_override_of_its_meter_the_chain_is_the_varied_one(
    reading: str, overrides: bool | str
) -> None:
    check = compare_with_measure_map(
        _three_four_over_bars_3_to_6(overrides),
        _two_bars_four_bars_of_three_two_bars(),
        reading=reading,
    )
    assert check.oscillators == (FIRST,)
    assert check.is_consistent is False
    assert check.reading_measure_count == 7
    assert [item.address for item in check.matches] == [_at(FIRST, 1), _at(FIRST, 2)]
    assert _pairs(check.differences) == FOUR_FOUR_CHAIN


def test_an_override_cutting_measures_of_the_chain_ends_and_resumes_them() -> None:
    metric_map = _varied_and_varying(
        {
            "meter": {"use": "three_four", "overrides": True},
            "from": {FIRST: {"measure": 2, "beat": 3}},
            "until": {"measure": 2},
        }
    )
    measure_map = MeasureMap.from_rows(
        [
            {"count": 1, "time_signature": "4/4"},
            {"count": 2, "time_signature": "2/4"},
            {"count": 3, "time_signature": "3/4"},
            {"count": 5, "time_signature": "4/4"},
        ]
    )
    check = compare_with_measure_map(metric_map, measure_map, reading="reading_varying")
    assert check.oscillators == (FIRST, SECOND, FIRST)
    assert check.is_consistent is True
    assert _pairs(check.matches) == [
        (1, 1, {FIRST: {"measure": 1}}, _q(0), _q(0), _d(4), _d(4)),
        (2, 2, {FIRST: {"measure": 2}}, _q(4), _q(4), _d(2), _d(2)),
        (3, 3, {SECOND: {"measure": 1}}, _q(6), _q(6), _d(3), _d(3)),
        (4, 4, {FIRST: {"measure": 3}}, _q(9), _q(9), _d(3), _d(3)),
        (5, 5, {FIRST: {"measure": 4}}, _q(12), _q(12), _d(4), _d(4)),
    ]


# endregion

# region 10. The pickup floating measures read


def _opening(first: dict[str, Any]) -> MeasureMap:
    """A 4/4 opening of a quarter (*first*'s keys added), then two bars; numbered 0-2."""
    return MeasureMap.from_rows(
        [
            {
                "count": 1,
                "number": 0,
                "time_signature": "4/4",
                "actual_length": 1,
                **first,
            },
            {"count": 2, "number": 1},
            {"count": 3, "number": 2},
        ]
    )


def _split_first_bar() -> MeasureMap:
    """A first bar split into two records numbered 1, then a bar numbered 2."""
    return MeasureMap.from_rows(
        [
            {"count": 1, "number": 1, "time_signature": "4/4", "actual_length": 2},
            {
                "count": 2,
                "number": 1,
                "actual_length": 2,
                "offset_within_measure": 2,
            },
            {"count": 3, "number": 2},
        ]
    )


def _default_reading(
    measure_map: MeasureMap,
) -> tuple[MetricMap, Any, Coordinate, float]:
    """The default reading, its first meter, its first downbeat and the fm read there."""
    metric_map = MetricMap.from_measure_map(measure_map, timeline="clt_check")
    oscillator = metric_map.readings[0].oscillators[0]
    meter = oscillator.meter
    downbeat = metric_map.resolve().get_coordinate_for(
        MetricAddress.of({"measure": 1}, oscillator.id)
    )
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        floating = FloatingMeasureMap(measure_map)(downbeat.value)
    return (
        metric_map,
        meter if isinstance(meter, str) else meter.to_dict(),
        downbeat,
        floating,
    )


@pytest.mark.parametrize(
    "first",
    [{}, {"offset_within_measure": 3}],
    ids=["no-offset", "offset-3"],
)
def test_an_upbeat_floating_measures_read_is_the_pickup(first: dict[str, Any]) -> None:
    measure_map = _opening(first)
    if first:
        assert type(measure_map[0]) is MeasureConstituent
    else:
        assert type(measure_map[0]) is IrregularMeasure
        assert measure_map.stated_offset("1") is None

    metric_map, meter, downbeat, floating = _default_reading(measure_map)
    check = compare_with_measure_map(metric_map, measure_map)

    assert meter == {"use": "four_four", "start_beat": 4}
    assert (downbeat, floating) == (_q(1), 1.0)
    oscillator = check.oscillators[0]
    assert _pairs(check.matches) == [
        (1, 0, {oscillator: {"measure": 0}}, _q(0), _q(0), _d(1), _d(1)),
        (2, 1, {oscillator: {"measure": 1}}, _q(1), _q(1), _d(4), _d(4)),
        (3, 2, {oscillator: {"measure": 2}}, _q(5), _q(5), _d(4), _d(4)),
    ]
    assert check.differences == ()
    assert check.not_checked == ()


def test_an_upbeat_stating_offset_0_is_no_pickup() -> None:
    measure_map = MeasureMap(_opening({}), zero_offsets={"1"})
    assert measure_map.stated_offset("1") == 0

    metric_map, meter, downbeat, floating = _default_reading(measure_map)
    check = compare_with_measure_map(metric_map, measure_map)

    assert meter == "four_four"
    assert (downbeat, floating) == (_q(0), 1.0)
    # The bar of a quarter at the downbeat is irregular: the meter restarts
    # where measure 2 begins, at quarter 1, and the next measures are met.
    first, second = check.oscillators
    assert first == metric_map.readings[0].oscillators[0].id
    assert metric_map.readings[0].oscillators[0].to_dict()["until"] == {
        "measure": 1,
        "beat": 2,
    }
    assert _pairs(check.matches) == [
        (2, 1, {second: {"measure": 1}}, _q(1), _q(1), _d(4), _d(4)),
        (3, 2, {second: {"measure": 2}}, _q(5), _q(5), _d(4), _d(4)),
    ]
    assert check.differences == ()
    assert _unchecked(check.not_checked) == [(1, "irregular_length")]


def test_a_split_first_bar_is_no_pickup() -> None:
    measure_map = _split_first_bar()
    assert [type(measure) for measure in measure_map] == [
        IrregularMeasure,
        MeasureConstituent,
        RegularMeasure,
    ]

    metric_map, meter, downbeat, floating = _default_reading(measure_map)
    check = compare_with_measure_map(metric_map, measure_map)

    assert meter == "four_four"
    assert (downbeat, floating) == (_q(0), 1.0)
    oscillator = check.oscillators[0]
    assert _pairs(check.matches) == [
        (3, 2, {oscillator: {"measure": 2}}, _q(4), _q(4), _d(4), _d(4)),
    ]
    assert check.differences == ()
    assert _unchecked(check.not_checked) == [
        (1, "irregular_length"),
        (2, "split_measure"),
    ]
    assert check.is_consistent is True


@pytest.mark.parametrize(
    "numbers", [(None, None), (0, 1)], ids=["unnumbered", "numbered-0-1"]
)
def test_a_first_bar_completed_by_a_record_stating_no_offset_is_no_pickup(
    numbers: tuple[int | None, int | None],
) -> None:
    """A quarter and 3 quarters, no offset stated: one bar, whatever the numbers."""
    first, second = numbers
    measure_map = MeasureMap(
        [
            IrregularMeasure(
                id="1",
                count=1,
                number=first,
                time_signature="4/4",
                nominal_length=Fraction(4),
                actual_length=Fraction(1),
            ),
            IrregularMeasure(
                id="2",
                count=2,
                number=second,
                time_signature="4/4",
                nominal_length=Fraction(4),
                actual_length=Fraction(3),
            ),
            RegularMeasure(
                id="3",
                count=3,
                number=2,
                time_signature="4/4",
                nominal_length=Fraction(4),
                actual_length=Fraction(4),
            ),
        ]
    )
    assert [measure_map.stated_offset(name) for name in ("1", "2")] == [None, None]

    metric_map, meter, downbeat, floating = _default_reading(measure_map)
    check = compare_with_measure_map(metric_map, measure_map)

    assert meter == "four_four"
    assert (downbeat, floating) == (_q(0), 1.0)
    oscillator = check.oscillators[0]
    assert _pairs(check.matches) == [
        (3, 2, {oscillator: {"measure": 2}}, _q(4), _q(4), _d(4), _d(4)),
    ]
    assert check.differences == ()
    assert _unchecked(check.not_checked) == [
        (1, "irregular_length"),
        (2, "irregular_length"),
    ]
    assert check.is_consistent is True


# endregion
