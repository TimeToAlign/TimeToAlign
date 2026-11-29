"""Addresses and positions on a score: exact, and inverse to each other.

The test strategy is in this folder's README, section 6.
"""

from __future__ import annotations

from fractions import Fraction
from typing import Any

import pytest

from tests.timelines.metric_map.examples import SCORE, case
from timetoalign.core import Coordinate, TimeUnit
from timetoalign.timelines.metric import MetricAddress, MetricMap
from timetoalign.timelines.metric_reading import ResolvedReading

FIRST = "oscillator_0k3f9a2m7xq1b"
SECOND = "oscillator_1c8v5n0r4hd2e"


def _resolved(name: str, **changes: Any) -> ResolvedReading:
    data = case(name)
    data.update(changes)
    return MetricMap.from_dict(data, unit=SCORE[0], number_type=SCORE[1]).resolve()


def _at(counts: dict[str, int], oscillator: str = FIRST) -> MetricAddress:
    return MetricAddress.of(counts, oscillator)


def _quarters(value: Fraction | int) -> Coordinate:
    return Coordinate(Fraction(value), TimeUnit.quarters)


@pytest.mark.parametrize(
    ("name", "counts", "oscillator", "quarters"),
    [
        # A cycle shift of a quarter: the unit |4 1 2 3 begins with beat 4.
        ("3. cycle_shift", {"measure": 1}, FIRST, 0),
        ("3. cycle_shift", {"measure": 1, "beat": 1}, FIRST, 1),
        ("3. cycle_shift", {"measure": 1, "beat": 4}, FIRST, 0),
        ("3. cycle_shift", {"measure": 2, "beat": 3}, FIRST, 7),
        # Entered on beat 4: measure 0 is that beat, measure 1 the next bar.
        ("4. start_beat 4", {"measure": 0, "beat": 4}, FIRST, 0),
        ("4. start_beat 4", {"measure": 1}, FIRST, 1),
        ("4. start_beat 4", {"measure": 1, "half": 2}, FIRST, 3),
        # Both: the cycle starts a quarter before beat 4.
        ("5. cycle_shift 1/4 and start_beat 2", {"measure": 0, "beat": 2}, FIRST, 0),
        ("5. cycle_shift 1/4 and start_beat 2", {"measure": 1}, FIRST, 2),
        ("5. cycle_shift 1/4 and start_beat 2", {"measure": 1, "beat": 1}, FIRST, 3),
        # An eighth-note pickup in fast 3/8: its last pulse, then the bar.
        ("12. fast 3/8", {"measure": 0, "pulse": 3}, FIRST, 0),
        ("12. fast 3/8", {"measure": 1}, FIRST, Fraction(1, 2)),
        ("12. fast 3/8", {"measure": 2, "beat": 1}, FIRST, 2),
        # A change of meter: the 3/4 begins at bar 3 of the 4/4, which counts on.
        ("9. a change of meter", {"measure": 3}, FIRST, 8),
        ("9. a change of meter", {"measure": 3, "beat": 2}, FIRST, 9),
        ("9. a change of meter", {"measure": 1}, SECOND, 8),
        ("9. a change of meter", {"measure": 2, "beat": 3}, SECOND, 13),
        ("9. a change of meter", {"measure": 300}, FIRST, 1196),
        # A meter that runs on: three thousand bars from the start.
        ("2. four bars", {"measure": 3000, "beat": 3}, FIRST, 11998),
        ("2. four bars", {"hypermeasure": 750, "two bars": 2}, FIRST, 11992),
        (
            "2. four bars",
            {"hypermeasure": 750, "two bars": 2, "measure": 2, "beat": 4},
            FIRST,
            11999,
        ),
    ],
)
def test_an_address_lies_where_the_definition_puts_it(
    name: str, counts: dict[str, int], oscillator: str, quarters: Fraction | int
) -> None:
    resolved = _resolved(name)
    position = resolved.get_coordinate_for(_at(counts, oscillator))
    assert position == _quarters(quarters)
    assert isinstance(position.value, Fraction)


@pytest.mark.parametrize(
    "name",
    [
        "3. cycle_shift",
        "4. start_beat 4",
        "5. cycle_shift 1/4 and start_beat 2",
        "9. a change of meter",
    ],
)
def test_every_beat_reads_back_as_its_address(name: str) -> None:
    resolved = _resolved(name)
    beats = resolved.get_ticks("beat", end=_quarters(24))
    assert beats == [_quarters(value) for value in range(len(beats))]
    for beat in beats:
        address = resolved.get_address_at(beat)
        assert address.oscillator == FIRST
        assert resolved.get_coordinate_for(address) == beat


def test_the_address_of_a_beat_names_its_measure_and_label() -> None:
    resolved = _resolved("4. start_beat 4")
    addresses = [
        resolved.get_address_at(quarter).to_dict()[FIRST] for quarter in range(6)
    ]
    assert addresses == [
        {"measure": 0, "beat": 4},
        {"measure": 1, "beat": 1},
        {"measure": 1, "beat": 2},
        {"measure": 1, "beat": 3},
        {"measure": 1, "beat": 4},
        {"measure": 2, "beat": 1},
    ]


def test_an_oscillator_counts_past_its_until() -> None:
    resolved = _resolved("9. a change of meter")
    assert resolved.get_address_at(Fraction(1196)).to_dict() == {
        FIRST: {"measure": 300, "beat": 1}
    }
    assert resolved.get_address_at(Fraction(1196), oscillator=SECOND).to_dict() == {
        SECOND: {"measure": 397, "beat": 1}
    }


def test_the_ticks_of_an_oscillator_end_at_its_until() -> None:
    resolved = _resolved("9. a change of meter")
    assert resolved.get_ticks("measure") == [_quarters(0), _quarters(4)]
    assert resolved.get_ticks("measure", oscillator=SECOND, end=_quarters(14)) == [
        _quarters(8),
        _quarters(11),
    ]
    with pytest.raises(ValueError, match="runs on: name the end of the stretch"):
        resolved.get_ticks("measure", oscillator=SECOND)


def test_a_first_oscillator_may_begin_at_a_coordinate() -> None:
    data = case("3. cycle_shift")
    data["readings"][0]["oscillators"][0]["from"] = [4, 1]
    resolved = MetricMap.from_dict(data, unit=SCORE[0], number_type=SCORE[1]).resolve()
    assert resolved.get_coordinate_for(_at({"measure": 2, "beat": 1})) == _quarters(9)
    assert resolved.get_address_at(_quarters(9)).to_dict() == {
        FIRST: {"measure": 2, "beat": 1}
    }


def test_a_position_between_ticks_has_no_address() -> None:
    resolved = _resolved("3. cycle_shift")
    assert resolved.get_address_at(Fraction(5, 2), layers=("measure",)).to_dict() == {
        FIRST: {"measure": 1}
    }
    with pytest.raises(
        ValueError,
        match=r"5/8 is no tick of 'beat'; the tick before it is at 1/2 \(whole",
    ):
        resolved.get_address_at(Fraction(5, 2))


def test_a_label_past_its_unit_names_no_tick() -> None:
    resolved = _resolved("3. cycle_shift")
    with pytest.raises(ValueError, match="names beat 5, which is no tick of 'beat'"):
        resolved.get_coordinate_for(_at({"measure": 1, "beat": 5}))


def test_labels_and_weights_answer_on_the_axis_and_by_address() -> None:
    resolved = _resolved("2. four bars")
    assert resolved.get_label_at(_quarters(9), "beat") == 2
    assert resolved.get_label_at(_quarters(8), "hyperbeat") == 3
    assert resolved.get_label_at(_quarters(9), "hyperbeat") is None
    assert resolved.get_weight_at(_quarters(8)) == 4
    assert resolved.get_weight_at(_at({"measure": 3})) == 4
    assert resolved.starts_unit_at(_quarters(16), "hypermeasure") is True
    assert resolved.starts_unit_at(_quarters(8), "hypermeasure") is False
    fast = _resolved("12. fast 3/8")
    assert fast.get_label_at(_quarters(Fraction(1, 2))) == 1


def test_a_coordinate_on_another_axis_is_refused() -> None:
    resolved = _resolved("3. cycle_shift")
    with pytest.raises(
        ValueError, match="not on the timeline's axis, which is in quarters"
    ):
        resolved.get_weight_at(Coordinate(1.0, TimeUnit.seconds))
