"""Default readings generated from a measure map's time signatures.

The test strategy is in this folder's README, section 7; the corpus cases
follow ``tests/loader/metric/README.md``, cases 4 to 7.
"""

from __future__ import annotations

import csv
import warnings
from fractions import Fraction
from typing import Any

import pytest

from tests.timelines.metric_map.examples import SCORE, case, case_plot
from timetoalign.core import TimeUnit
from timetoalign.loader.score import Ms3Loader, VerovioLoader
from timetoalign.testdata import ensure_data
from timetoalign.timelines import MeasureMap
from timetoalign.timelines.metric import MetricAddress, MetricMap

PRECISION = ensure_data("performance_precision")
METRIC = ensure_data("metric")
TIMEMAP = PRECISION / "Chopin Nocturne Op. 9 No. 2.json"
BEATS = PRECISION / "Alignments" / "Chopin_Ashkenazy_beats.csv"
K280 = METRIC / "when_in_rome" / "K280" / "3" / "score.mxl"
DCML = METRIC / "dcml"
COURANTE = DCML / "couperin_concerts" / "measures" / "c11n04_courante.measures.tsv"
NOCTUELLES = (
    DCML / "ravel_piano" / "measures" / "Ravel_-_Miroirs_I._Noctuelles.measures.tsv"
)
ALBORADA = (
    DCML
    / "ravel_piano"
    / "measures"
    / "Ravel_-_Miroirs_IV._Alborada_del_gracioso.measures.tsv"
)


def _generate(measure_map: MeasureMap) -> MetricMap:
    return MetricMap.from_measure_map(measure_map, timeline="clt_1")


def _signatures(*rows: dict[str, Any]) -> MeasureMap:
    return MeasureMap.from_rows(list(rows))


def _oscillators(metric_map: MetricMap) -> list[dict[str, Any]]:
    """The default reading's oscillators, each address naming an oscillator
    by its position in the reading (``"#1"``, ``"#2"``, …) instead of its ID."""
    (reading,) = metric_map.readings
    positions = {
        oscillator.id: f"#{index}"
        for index, oscillator in enumerate(reading.oscillators, start=1)
    }
    written: list[dict[str, Any]] = []
    for oscillator in reading.oscillators:
        item = oscillator.to_dict()
        del item["id"]
        if isinstance(item.get("from"), dict):
            ((target, counts),) = item["from"].items()
            item["from"] = {positions[target]: counts}
        written.append(item)
    return written


def _downbeats(metric_map: MetricMap, end: Fraction) -> list[Fraction]:
    """The measure ticks of every oscillator of the default reading before *end*."""
    reading = metric_map.resolve()
    ticks: list[Fraction] = []
    for oscillator in reading.oscillators:
        ticks += [
            Fraction(tick.value)
            for tick in reading.get_ticks("measure", oscillator=oscillator.id, end=end)
        ]
    return ticks


def _round_trips(metric_map: MetricMap) -> None:
    written = metric_map.to_dict()
    read = MetricMap.from_dict(
        written, unit=metric_map.unit, number_type=metric_map.number_type
    )
    assert read.to_dict() == written


# region The table of default meters

#: The format's table of default meters, copied literally, with the names.
TABLE = {
    "2/4": (
        "two_four",
        [{"pulse": [1, 4], "role": "beat"}, {"grouping": 2, "role": "measure"}],
    ),
    "2/2": (
        "two_two",
        [{"pulse": [1, 2], "role": "beat"}, {"grouping": 2, "role": "measure"}],
    ),
    "3/4": (
        "three_four",
        [{"pulse": [1, 4], "role": "beat"}, {"grouping": 3, "role": "measure"}],
    ),
    "4/4": (
        "four_four",
        [{"pulse": [1, 4], "role": "beat"}, {"grouping": 4, "role": "measure"}],
    ),
    "5/4": (
        "five_four",
        [{"pulse": [1, 4], "role": "beat"}, {"grouping": 5, "role": "measure"}],
    ),
    "6/8": (
        "six_eight",
        [
            {"pulse": [1, 8]},
            {"grouping": 3, "role": "beat"},
            {"grouping": 2, "role": "measure"},
        ],
    ),
    "6/4": (
        "six_four",
        [
            {"pulse": [1, 4]},
            {"grouping": 3, "role": "beat"},
            {"grouping": 2, "role": "measure"},
        ],
    ),
    "9/8": (
        "nine_eight",
        [
            {"pulse": [1, 8]},
            {"grouping": 3, "role": "beat"},
            {"grouping": 3, "role": "measure"},
        ],
    ),
    "12/8": (
        "twelve_eight",
        [
            {"pulse": [1, 8]},
            {"grouping": 3, "role": "beat"},
            {"grouping": 4, "role": "measure"},
        ],
    ),
    "15/8": (
        "fifteen_eight",
        [
            {"pulse": [1, 8]},
            {"grouping": 3, "role": "beat"},
            {"grouping": 5, "role": "measure"},
        ],
    ),
    "3/8": (
        "three_eight",
        [{"pulse": [1, 8]}, {"grouping": 3, "role": ["beat", "measure"]}],
    ),
    "3/16": (
        "three_sixteen",
        [{"pulse": [1, 16]}, {"grouping": 3, "role": ["beat", "measure"]}],
    ),
    "3+2/8": (
        "three_plus_two_eight",
        [
            {"pulse": [1, 8]},
            {"grouping": [3, 2], "role": "beat"},
            {"grouping": 2, "role": "measure"},
        ],
    ),
}


@pytest.mark.parametrize("signature", list(TABLE))
def test_each_signature_gives_the_stated_layers(signature: str) -> None:
    name, layers = TABLE[signature]
    metric_map = _generate(_signatures({"count": 1, "time_signature": signature}))
    assert {key: value.to_dict() for key, value in metric_map.meters.items()} == {
        name: {"layers": layers}
    }
    assert _oscillators(metric_map) == [{"meter": name}]
    _round_trips(metric_map)


def test_one_meter_per_distinct_signature() -> None:
    metric_map = _generate(
        _signatures(
            {"count": 1, "time_signature": "6/8"},
            {"count": 3, "time_signature": "3/4"},
            {"count": 4, "time_signature": "6/8"},
            {"count": 5},
        )
    )
    assert list(metric_map.meters) == ["six_eight", "three_four"]
    assert [item["meter"] for item in _oscillators(metric_map)] == [
        "six_eight",
        "three_four",
        "six_eight",
    ]


# endregion


# region A change of signature

#: The worked example of a change of meter, copied literally.
CHANGE_PLOT = """\
measure  x . . . x . . . x . . x . .
   half  x . x . x . x .
   beat  x x x x x x x x x x x x x x
  beats |1 2 3 4|1 2 3 4|1 2 3|1 2 3
 weight  3 1 2 1 3 1 2 1 2 1 1 2 1 1"""

#: The same stretch under the default meters: no half-bar layer in 4/4.
CHANGE_PLOT_DEFAULT = """\
measure  x . . . x . . . x . . x . .
   beat  x x x x x x x x x x x x x x
  beats |1 2 3 4|1 2 3 4|1 2 3|1 2 3
 weight  2 1 1 1 2 1 1 1 2 1 1 2 1 1"""


@pytest.fixture
def change() -> MetricMap:
    return _generate(
        _signatures(
            {"count": 1, "time_signature": "4/4"},
            {"count": 3, "time_signature": "3/4"},
            {"count": 4},
        )
    )


def test_a_change_is_until_followed_by_the_next(change: MetricMap) -> None:
    assert _oscillators(change) == [
        {"meter": "four_four", "until": {"measure": 3}},
        {"meter": "three_four", "from": {"#1": {"measure": 3}}},
    ]
    first = change.readings[0].oscillators[0]
    assert change.readings[0].oscillators[1].from_ == MetricAddress.of(
        {"measure": 3}, first.id
    )
    _round_trips(change)


def test_the_change_reproduces_the_worked_example(change: MetricMap) -> None:
    worked = case("9. a change of meter")
    written = change.to_dict()
    written["meters"]["four_four"] = worked["meters"]["four_four"]
    with_half = MetricMap.from_dict(written, unit=SCORE[0], number_type=SCORE[1])
    show = case_plot("9. a change of meter")["show"]
    assert with_half.resolve().plot(show) == CHANGE_PLOT


def test_the_change_under_the_default_meters(change: MetricMap) -> None:
    assert change.resolve().plot(Fraction(7, 2)) == CHANGE_PLOT_DEFAULT


# endregion


# region Pickups, gaps and the axis


@pytest.mark.parametrize(
    ("signature", "pickup", "start_beat"),
    [
        ("3/8", [1, 2], [5, 3]),  # one eighth in fast 3/8
        ("12/8", [1, 2], [14, 3]),  # the 0+11/8 of the Chopin nocturne
        ("6/4", [1, 2], [17, 6]),  # Couperin's stored 6/4
        ("4/4", [1, 1], 4),  # one quarter: beat 4, an integer
    ],
)
def test_a_pickup_is_measure_zero(
    signature: str, pickup: list[int], start_beat: Any
) -> None:
    metric_map = _generate(
        _signatures(
            {"count": 1, "time_signature": signature, "actual_length": pickup},
            {"count": 3},
        )
    )
    name = TABLE[signature][0]
    assert _oscillators(metric_map) == [
        {"meter": {"use": name, "start_beat": start_beat}}
    ]
    reading = metric_map.resolve()
    first = reading.oscillators[0].id
    # The first downbeat is where the pickup ends.
    assert reading.get_coordinate_for(
        MetricAddress.of({"measure": 1}, first)
    ).value == Fraction(*pickup)
    _round_trips(metric_map)


def test_a_reading_beginning_after_the_first_measure_states_a_coordinate() -> None:
    # The first measure (2 quarters) states no signature: the reading begins
    # with the second, at its qstamp.
    measures = _signatures(
        {"count": 1, "actual_length": [2, 1]},
        {"count": 2, "time_signature": "3/4"},
        {"count": 3},
    )
    with pytest.warns(UserWarning, match=r"for the measures 1-1 \(none\)"):
        metric_map = _generate(measures)
    (oscillator,) = metric_map.readings[0].oscillators
    assert oscillator.to_dict() == {
        "id": oscillator.id,
        "meter": "three_four",
        "from": [2, 1],
    }
    assert metric_map.resolve().get_coordinate_for(
        MetricAddress.of({"measure": 2}, oscillator.id)
    ).value == Fraction(5)
    with pytest.warns(UserWarning):
        whole = MetricMap.from_measure_map(
            measures, timeline="clt_1", unit=TimeUnit.whole_notes
        )
    assert whole.readings[0].oscillators[0].to_dict()["from"] == [1, 2]
    _round_trips(metric_map)


def test_a_recording_axis_is_refused() -> None:
    with pytest.raises(ValueError, match="in quarters or whole notes, not seconds"):
        MetricMap.from_measure_map(
            _signatures({"count": 1, "time_signature": "4/4"}),
            timeline="clt_1",
            unit=TimeUnit.seconds,
        )


def test_a_cadenza_has_no_oscillator_and_is_reported() -> None:
    measures = _signatures(
        {"count": 1, "time_signature": "4/4"},
        {"count": 3, "time_signature": "cadenza", "actual_length": [7, 1]},
        {"count": 4, "time_signature": "4/4", "actual_length": [4, 1]},
        {"count": 5},
    )
    with pytest.warns(UserWarning, match=r"for the measures 3-3 \(cadenza\)"):
        metric_map = _generate(measures)
    # The second oscillator begins at quarter 15, where measure 4 begins: an
    # address on the first, counted past its until.
    assert _oscillators(metric_map) == [
        {"meter": "four_four", "until": {"measure": 3}},
        {"meter": "four_four", "from": {"#1": {"measure": 4, "beat": 4}}},
    ]
    assert _downbeats(metric_map, Fraction(23)) == [0, 4, 15, 19]
    _round_trips(metric_map)


def test_measures_without_a_signature_are_reported() -> None:
    measures = MeasureMap.from_rows([{"count": 1, "actual_length": [3, 1]}])
    with pytest.warns(UserWarning, match=r"for the measures 1-1 \(none\)"):
        metric_map = _generate(measures)
    assert metric_map.readings == ()
    assert metric_map.meters == {}


# endregion


# region Bars of irregular length

#: Each case: the measure map's rows, the end of its last measure (quarters),
#: the oscillators (computed by hand) and the measure ticks of the reading,
#: which are the measure starts but where the case's comment says otherwise.
IRREGULAR: dict[str, tuple[list[dict[str, Any]], Fraction, list[Any], list[Any]]] = {
    # Op. 106/i: a bar of 7/2 quarters at 12 in 2/2. The half pulse ticks at
    # 14 (measure 4, beat 2), the last before 31/2; the new oscillator begins
    # there 3/2 quarters before its cycle start: 5/8 whole notes into the
    # bar, beat 2 + 1/4.
    "a short bar mid-piece": (
        [
            {"count": 1, "time_signature": "2/2"},
            {"count": 4, "actual_length": [7, 2]},
            {"count": 5},
            {"count": 6},
        ],
        Fraction(47, 2),
        [
            {"meter": "two_two", "until": {"measure": 4, "beat": 2}},
            {
                "meter": {"use": "two_two", "start_beat": [9, 4]},
                "from": {"#1": {"measure": 4, "beat": 2}},
            },
        ],
        [0, 4, 8, 12, Fraction(31, 2), Fraction(39, 2)],
    ),
    # The same bar as a first ending: the second ending begins on a downbeat.
    "a short first ending": (
        [
            {"count": 1, "time_signature": "2/2"},
            {"count": 4, "number": 4, "volta": 1, "actual_length": [7, 2]},
            {"count": 5, "number": 4, "volta": 2},
            {"count": 6, "number": 5},
        ],
        Fraction(47, 2),
        [
            {"meter": "two_two", "until": {"measure": 4, "beat": 2}},
            {
                "meter": {"use": "two_two", "start_beat": [9, 4]},
                "from": {"#1": {"measure": 4, "beat": 2}},
            },
        ],
        [0, 4, 8, 12, Fraction(31, 2), Fraction(39, 2)],
    ),
    # Endings of full length: one oscillator, as without them.
    "endings of full length": (
        [
            {"count": 1, "time_signature": "2/2"},
            {"count": 4, "number": 4, "volta": 1},
            {"count": 5, "number": 4, "volta": 2},
            {"count": 6, "number": 5},
        ],
        Fraction(24),
        [{"meter": "two_two"}],
        [0, 4, 8, 12, 16, 20],
    ),
    # A pickup of a quarter (no downbeat at 0), then a bar of 3 quarters at
    # 5: measure 4 begins at 8, beat 4 of the bar from 5 on the first
    # oscillator, whose measures count from the downbeat at 1.
    "a pickup and a short bar": (
        [
            {"count": 1, "time_signature": "4/4", "actual_length": [1, 1]},
            {"count": 3, "actual_length": [3, 1]},
            {"count": 4, "actual_length": [4, 1]},
            {"count": 5},
        ],
        Fraction(16),
        [
            {
                "meter": {"use": "four_four", "start_beat": 4},
                "until": {"measure": 2, "beat": 4},
            },
            {"meter": "four_four", "from": {"#1": {"measure": 2, "beat": 4}}},
        ],
        [1, 5, 8, 12],
    ),
    # Measure 2 split into 2 + 1 quarters, joined by their number: one bar,
    # its second part (at 5) no downbeat.
    "a split bar of one bar": (
        [
            {"count": 1, "time_signature": "3/4"},
            {"count": 2, "number": 2, "actual_length": [2, 1]},
            {"count": 3, "number": 2, "actual_length": [1, 1]},
            {"count": 4, "number": 3},
        ],
        Fraction(9),
        [{"meter": "three_four"}],
        [0, 3, 6],
    ),
    # Measure 2 split into 2 + 1/2 quarters: the bar ends at 11/2, no
    # quarter tick; the new oscillator begins at 5 (measure 2, beat 3), half
    # a quarter before its cycle start: beat 7/2. The second part (at 5) is
    # no downbeat.
    "a split bar of less than one bar": (
        [
            {"count": 1, "time_signature": "3/4"},
            {"count": 2, "number": 2, "actual_length": [2, 1]},
            {"count": 3, "number": 2, "actual_length": [1, 2]},
            {"count": 4, "number": 3},
            {"count": 5},
        ],
        Fraction(23, 2),
        [
            {"meter": "three_four", "until": {"measure": 2, "beat": 3}},
            {
                "meter": {"use": "three_four", "start_beat": [7, 2]},
                "from": {"#1": {"measure": 2, "beat": 3}},
            },
        ],
        [0, 3, Fraction(11, 2), Fraction(17, 2)],
    ),
    # K. 280/iii played out: a pickup of an eighth (at 0), a bar, bar 2 of
    # two eighths (at 2) closing the repeat, the upbeat again (at 3, no
    # offset), two bars. Floating measures join bar 2 and the upbeat into
    # one 3/8 bar, so the reading runs on; the upbeat is no downbeat.
    "a repeat closing on a short bar, then its upbeat": (
        [
            {"count": 1, "number": 0, "time_signature": "3/8", "actual_length": [1, 2]},
            {"count": 2, "number": 1, "actual_length": [3, 2]},
            {"count": 3, "number": 2, "actual_length": [1, 1]},
            {"count": 4, "number": 0, "actual_length": [1, 2]},
            {"count": 5, "number": 1, "actual_length": [3, 2]},
            {"count": 6, "number": 2},
        ],
        Fraction(13, 2),
        [{"meter": {"use": "three_eight", "start_beat": [5, 3]}}],
        [Fraction(1, 2), 2, Fraction(7, 2), 5],
    ),
    # A bar of 4 quarters in 3/4 at 3: the cycle that fits in it gives a
    # downbeat at 6; the next measure begins at 7, measure 3, beat 2.
    "a bar longer than its signature": (
        [
            {"count": 1, "time_signature": "3/4"},
            {"count": 2, "actual_length": [4, 1]},
            {"count": 3, "actual_length": [3, 1]},
            {"count": 4},
        ],
        Fraction(13),
        [
            {"meter": "three_four", "until": {"measure": 3, "beat": 2}},
            {"meter": "three_four", "from": {"#1": {"measure": 3, "beat": 2}}},
        ],
        [0, 3, 6, 7, 10],
    ),
    # A bar of 9/2 quarters in 4/4 at 4: the next measure (17/2) is no
    # quarter tick, so the new oscillator begins at 8, the first's measure
    # 3, which ends it: the cycle start at 8 is a downbeat of neither.
    "a longer bar ending off the pulse": (
        [
            {"count": 1, "time_signature": "4/4"},
            {"count": 2, "actual_length": [9, 2]},
            {"count": 3, "actual_length": [4, 1]},
            {"count": 4},
        ],
        Fraction(33, 2),
        [
            {"meter": "four_four", "until": {"measure": 3}},
            {
                "meter": {"use": "four_four", "start_beat": [9, 2]},
                "from": {"#1": {"measure": 3}},
            },
        ],
        [0, 4, Fraction(17, 2), Fraction(25, 2)],
    ),
    # A cadenza of 15/2 quarters at 4 (no oscillator): measure 3 begins at
    # 23/2, after the first's quarter tick 11 (measure 3, beat 4).
    "a cadenza ending off the pulse": (
        [
            {"count": 1, "time_signature": "4/4"},
            {"count": 2, "time_signature": "cadenza", "actual_length": [15, 2]},
            {"count": 3, "time_signature": "4/4", "actual_length": [4, 1]},
            {"count": 4},
        ],
        Fraction(39, 2),
        [
            {"meter": "four_four", "until": {"measure": 2}},
            {
                "meter": {"use": "four_four", "start_beat": [9, 2]},
                "from": {"#1": {"measure": 3, "beat": 4}},
            },
        ],
        [0, Fraction(23, 2), Fraction(31, 2)],
    ),
    # Noctuelles, m. 51-52: a 5/4 bar of 21/4 quarters at 5, then 4/4 at
    # 41/4, no quarter tick of 5/4: the 4/4 begins at 10, the first's
    # measure 3, a quarter before its cycle start (beat 19/4); the cycle
    # start at 10 is a downbeat of neither.
    "a change of signature after a longer bar": (
        [
            {"count": 1, "time_signature": "5/4"},
            {"count": 2, "actual_length": [21, 4]},
            {"count": 3, "time_signature": "4/4", "actual_length": [4, 1]},
            {"count": 4},
        ],
        Fraction(73, 4),
        [
            {"meter": "five_four", "until": {"measure": 3}},
            {
                "meter": {"use": "four_four", "start_beat": [19, 4]},
                "from": {"#1": {"measure": 3}},
            },
        ],
        [0, 5, Fraction(41, 4), Fraction(57, 4)],
    ),
    # A bar of five eighths in 6/8 at 3: measure 3 begins at 11/2, an
    # eighth tick but no beat: measure 2, beat 2, pulse 3.
    "a short bar ending inside a beat": (
        [
            {"count": 1, "time_signature": "6/8"},
            {"count": 2, "actual_length": [5, 2]},
            {"count": 3, "actual_length": [3, 1]},
            {"count": 4},
        ],
        Fraction(23, 2),
        [
            {"meter": "six_eight", "until": {"measure": 2, "beat": 2, "pulse": 3}},
            {
                "meter": "six_eight",
                "from": {"#1": {"measure": 2, "beat": 2, "pulse": 3}},
            },
        ],
        [0, 3, Fraction(11, 2), Fraction(17, 2)],
    ),
}


@pytest.mark.parametrize("name", list(IRREGULAR))
def test_the_reading_stays_in_phase_across_irregular_bars(name: str) -> None:
    rows, end, oscillators, downbeats = IRREGULAR[name]
    with warnings.catch_warnings():
        # The cadenza's warning is pinned by its own test.
        warnings.simplefilter("ignore")
        metric_map = _generate(_signatures(*rows))
    assert _oscillators(metric_map) == oscillators
    assert _downbeats(metric_map, end) == downbeats
    _round_trips(metric_map)


def test_each_new_oscillator_begins_at_the_tick_ending_the_one_before() -> None:
    # A from and the until before it name one instant, counted on two
    # oscillators: 14 in Op. 106's case.
    rows, _, _, _ = IRREGULAR["a short bar mid-piece"]
    metric_map = _generate(_signatures(*rows))
    reading = metric_map.resolve()
    first, second = metric_map.readings[0].oscillators
    assert first.until is not None and second.from_ is not None
    assert isinstance(second.from_, MetricAddress)
    until = reading.get_coordinate_for(
        MetricAddress.of(dict(first.until.counts), first.id)
    )
    assert until.value == reading.get_coordinate_for(second.from_).value == 14


# endregion


# region Performance Precision: Chopin, Op. 9 No. 2


@pytest.fixture(scope="module")
def chopin() -> MetricMap:
    return _generate(MeasureMap.from_verovio_timemap(TIMEMAP))


def test_chopin_gives_the_four_stated_oscillators(chopin: MetricMap) -> None:
    # The .meter file: 0 12/8, 33 3/4, 35 2/4, 36 12/8.
    assert _oscillators(chopin) == [
        {
            "meter": {"use": "twelve_eight", "start_beat": [14, 3]},
            "until": {"measure": 33},
        },
        {
            "meter": "three_four",
            "from": {"#1": {"measure": 33}},
            "until": {"measure": 3},
        },
        {"meter": "two_four", "from": {"#2": {"measure": 3}}, "until": {"measure": 2}},
        {"meter": "twelve_eight", "from": {"#3": {"measure": 2}}},
    ]
    assert chopin.meters["twelve_eight"].to_dict() == {"layers": TABLE["12/8"][1]}
    _round_trips(chopin)


def test_chopin_measure_layer_gives_the_scores_measures(chopin: MetricMap) -> None:
    reading = chopin.resolve()
    downbeats = [Fraction(0)]  # measure 0, the pickup, from the start
    for oscillator in reading.oscillators:
        downbeats += [
            Fraction(tick.value)
            for tick in reading.get_ticks(
                "measure", oscillator=oscillator.id, end=Fraction(425, 2)
            )
        ]
    lengths = [
        (later - earlier) / 4 for earlier, later in zip(downbeats, downbeats[1:])
    ]
    lengths.append(Fraction(425, 2) / 4 - downbeats[-1] / 4)
    assert lengths == (
        [Fraction(1, 8)]
        + [Fraction(3, 2)] * 32
        + [Fraction(3, 4)] * 2
        + [Fraction(1, 2)]
        + [Fraction(3, 2)] * 2
    )


def test_every_chopin_beat_row_lands_on_a_pulse_tick(chopin: MetricMap) -> None:
    reading = chopin.resolve()
    first = reading.oscillators[0].id
    with BEATS.open(newline="", encoding="utf-8") as handle:
        labels = [row["LABEL"] for row in csv.DictReader(handle)]
    assert len(labels) == 376
    positions: list[Fraction] = []
    for label in labels:
        measure, offset = label.split("+")
        whole = Fraction(1, 8) + (int(measure) - 1) * Fraction(3, 2) + Fraction(offset)
        position = 4 * whole
        address = reading.get_address_at(position, layers=("measure", "pulse"))
        assert address == MetricAddress.of(
            {"measure": int(measure), "pulse": int(Fraction(offset) * 8) + 1}, first
        ), label
        positions.append(position)
    end_of_31 = 4 * (Fraction(1, 8) + 31 * Fraction(3, 2))
    pulse_ticks = [
        Fraction(tick.value) for tick in reading.get_ticks("pulse", end=end_of_31)
    ]
    assert len(pulse_ticks) == 373
    assert [position for position in positions if position < end_of_31] == pulse_ticks


# endregion


# region K. 280/iii: fast 3/8 with a one-eighth pickup

#: The corpus README's plot of the fast reading from the start, at the eighth pulse.
K280_FAST = """\
beat/measure  . x . . x . .
       pulse  x x x x x x x
      weight  1 2 1 1 2 1 1"""


@pytest.fixture(scope="module")
def k280() -> MetricMap:
    # Verovio states the measures in performance order, the repeats unfolded;
    # the default reading's start is the score's first measure either way.
    timeline = VerovioLoader.from_file(K280).create_timeline()
    assert timeline.measure_map is not None
    return _generate(timeline.measure_map)


def test_k280_is_fast_three_eight_from_beat_five_thirds(k280: MetricMap) -> None:
    assert _oscillators(k280) == [
        {"meter": {"use": "three_eight", "start_beat": [5, 3]}}
    ]
    assert k280.meters["three_eight"].to_dict() == {"layers": TABLE["3/8"][1]}
    assert k280.resolve().plot(Fraction(7, 8)) == K280_FAST
    _round_trips(k280)


# endregion


# region DCML: stored signatures read from measures tables


def _quarterbeats(path: Any) -> dict[int, Fraction]:
    """Where each ``mc`` of a measures table begins, in quarters, in printed
    order (``quarterbeats_all_endings`` where the piece has endings)."""
    with path.open(newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle, delimiter="\t"))
    # A table of a piece without endings has the one column only.
    column = (
        "quarterbeats_all_endings"
        if "quarterbeats_all_endings" in rows[0]
        else "quarterbeats"
    )
    return {int(row["mc"]): Fraction(row[column]) for row in rows}


def _stored_signatures(piece: str) -> list[tuple[int, str]]:
    """The ``TimeSig`` column of ``metadata.tsv``: ``mc: signature`` pairs."""
    with (DCML / "ravel_piano" / "metadata.tsv").open(
        newline="", encoding="utf-8"
    ) as handle:
        (text,) = [
            row["TimeSig"]
            for row in csv.DictReader(handle, delimiter="\t")
            if row["piece"] == piece
        ]
    pairs = [item.split(":") for item in text.split(",")]
    return [(int(mc), signature.strip()) for mc, signature in pairs]


def _table_measures(path: Any) -> list[tuple[int, Fraction, Fraction, str, Fraction]]:
    """Each ``mc`` of a measures table, in printed order: where it begins and
    its length (``act_dur``), its signature (``timesig``) and its offset
    within its bar (``mc_offset``), in quarters, read from the TSV."""
    starts = _quarterbeats(path)
    with path.open(newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle, delimiter="\t"))
    return [
        (
            int(row["mc"]),
            starts[int(row["mc"])],
            4 * Fraction(row["act_dur"]),
            row["timesig"],
            4 * Fraction(row["mc_offset"]),
        )
        for row in rows
    ]


def _table_downbeats(path: Any) -> list[tuple[Fraction, str]]:
    """The downbeats of a reading in phase with every bar of a measures table,
    each with the signature of its bar.

    A bar's downbeat lies where its measure begins less the measure's offset
    in it; the downbeats in a measure are that one and every cycle of the
    signature after it, as far as the measure reaches (a pickup or a later
    part of a split bar holds none; a bar longer than its signature holds
    the cycles that fit in it). Where a measure begins on no pulse tick of
    the bar before it, the reading restarts at the last pulse tick before
    it, which is then a downbeat of neither.
    """
    downbeats: list[tuple[Fraction, str]] = []
    before: tuple[Fraction, Fraction] | None = None
    for _, start, length, signature, offset in _table_measures(path):
        if before is not None:
            bar, pulse = before
            if (start - bar) % pulse:
                tick = bar + (start - bar) // pulse * pulse
                if downbeats and downbeats[-1][0] == tick:
                    downbeats.pop()
        cycle = 4 * Fraction(signature)
        bar = start - offset
        tick = bar if offset == 0 else bar + cycle
        while tick < start + length:
            downbeats.append((tick, signature))
            tick += cycle
        before = (bar, Fraction(4, int(signature.split("/")[1])))
    return downbeats


def test_couperin_stored_six_four_with_its_pickup() -> None:
    metric_map = _generate(Ms3Loader().load(COURANTE).measure_map)
    # mc 18, the first ending of m. 16, is half a quarter short (the pickup
    # completes it on the repeat); mc 19, the second ending, begins on the
    # downbeat (quarter 96), after the six-four's quarter tick 191/2:
    # measure 16, beat 2, pulse 3.
    assert _oscillators(metric_map) == [
        {
            "meter": {"use": "six_four", "start_beat": [17, 6]},
            "until": {"measure": 16, "beat": 2, "pulse": 3},
        },
        {
            "meter": {"use": "six_four", "start_beat": [17, 6]},
            "from": {"#1": {"measure": 16, "beat": 2, "pulse": 3}},
        },
    ]
    assert metric_map.meters["six_four"].to_dict() == {"layers": TABLE["6/4"][1]}
    measures = _table_measures(COURANTE)
    _, last, length, _, _ = measures[-1]
    downbeats = [tick for tick, _ in _table_downbeats(COURANTE)]
    # mc 1 (the pickup) and mc 9 (the second part of m. 7, split at a repeat)
    # begin inside their bars; every other mc begins on a downbeat.
    assert downbeats == [start for mc, start, _, _, _ in measures if mc not in (1, 9)]
    assert _downbeats(metric_map, last + length) == downbeats
    _round_trips(metric_map)


#: The default meters of Ravel's signatures, as the corpus README states them.
RAVEL_TABLE = {
    "2/4": ("two_four", TABLE["2/4"][1]),
    "3/4": ("three_four", TABLE["3/4"][1]),
    "4/4": ("four_four", TABLE["4/4"][1]),
    "5/4": ("five_four", TABLE["5/4"][1]),
    "5/8": (
        "five_eight",
        [{"pulse": [1, 8], "role": "beat"}, {"grouping": 5, "role": "measure"}],
    ),
    "3/8": ("three_eight", TABLE["3/8"][1]),
    "6/8": ("six_eight", TABLE["6/8"][1]),
    "9/8": ("nine_eight", TABLE["9/8"][1]),
}


@pytest.mark.parametrize(
    ("path", "piece", "regular", "restart"),
    [
        # mc 19 (6/8) lasts 4 quarters: mc 20 begins at 111/2, two eighths
        # after the measure 5 (109/2) of the 6/8 from mc 16 (85/2).
        (
            NOCTUELLES,
            "Ravel_-_Miroirs_I._Noctuelles",
            4,
            {"measure": 5, "beat": 1, "pulse": 3},
        ),
        # mc 58 (6/8) lasts 7/2 quarters: mc 59 begins at 373/2, one eighth
        # after the measure 19 (186) of the 6/8 from mc 41 (132).
        (
            ALBORADA,
            "Ravel_-_Miroirs_IV._Alborada_del_gracioso",
            6,
            {"measure": 19, "beat": 1, "pulse": 2},
        ),
    ],
)
def test_ravel_one_oscillator_per_stored_signature_and_irregular_bar(
    path: Any, piece: str, regular: int, restart: dict[str, int]
) -> None:
    metric_map = _generate(Ms3Loader().load(path).measure_map)
    stored = _stored_signatures(piece)
    # Up to the first bar of irregular length, one oscillator per stored
    # signature; the last of them ends where the meter restarts after it.
    expected: list[dict[str, Any]] = []
    for index, (mc, signature) in enumerate(stored[:regular]):
        item: dict[str, Any] = {"meter": RAVEL_TABLE[signature][0]}
        if index:
            item["from"] = {f"#{index}": {"measure": mc - stored[index - 1][0] + 1}}
        item["until"] = (
            {"measure": stored[index + 1][0] - mc + 1}
            if index + 1 < regular
            else restart
        )
        expected.append(item)
    written = _oscillators(metric_map)
    assert written[:regular] == expected
    assert written[regular]["meter"] == expected[-1]["meter"]
    assert written[regular]["from"] == {f"#{regular}": restart}
    assert {name: value.to_dict() for name, value in metric_map.meters.items()} == {
        RAVEL_TABLE[signature][0]: {"layers": RAVEL_TABLE[signature][1]}
        for _, signature in stored
    }
    # Over the whole piece: the downbeats are the table's, each on an
    # oscillator of its bar's meter.
    _, last, length, _, _ = _table_measures(path)[-1]
    reading = metric_map.resolve()
    found: list[tuple[Fraction, str]] = []
    for oscillator in reading.oscillators:
        meter = oscillator.meter
        name = meter if isinstance(meter, str) else meter.use
        found += [
            (Fraction(tick.value), name)
            for tick in reading.get_ticks(
                "measure", oscillator=oscillator.id, end=last + length
            )
        ]
    assert found == [
        (tick, RAVEL_TABLE[signature][0]) for tick, signature in _table_downbeats(path)
    ]
    _round_trips(metric_map)


# endregion
