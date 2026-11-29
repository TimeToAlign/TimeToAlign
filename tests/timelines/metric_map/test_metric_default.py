"""Default readings generated from a measure map's time signatures.

The test strategy is in this folder's README, section 7; the corpus cases
follow ``tests/loader/metric/README.md``, cases 4 to 7.
"""

from __future__ import annotations

import csv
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
    # The second oscillator counts measures on the first, past its until.
    assert _oscillators(metric_map) == [
        {"meter": "four_four", "until": {"measure": 3}},
        {"meter": "four_four", "from": {"#1": {"measure": 4}}},
    ]
    _round_trips(metric_map)


def test_measures_without_a_signature_are_reported() -> None:
    measures = MeasureMap.from_rows([{"count": 1, "actual_length": [3, 1]}])
    with pytest.warns(UserWarning, match=r"for the measures 1-1 \(none\)"):
        metric_map = _generate(measures)
    assert metric_map.readings == ()
    assert metric_map.meters == {}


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


def test_couperin_stored_six_four_with_its_pickup() -> None:
    metric_map = _generate(Ms3Loader().load(COURANTE).measure_map)
    assert _oscillators(metric_map) == [
        {"meter": {"use": "six_four", "start_beat": [17, 6]}}
    ]
    assert metric_map.meters["six_four"].to_dict() == {"layers": TABLE["6/4"][1]}
    starts = _quarterbeats(COURANTE)
    # mc 1 is the pickup (measure 0); mc 2-7 and 10-17 are checked, mc 8 and 9
    # (measure 7 split at a repeat) add up to one bar.
    assert _downbeats(metric_map, starts[8]) == [starts[mc] for mc in range(2, 8)]
    assert [
        tick for tick in _downbeats(metric_map, starts[18]) if tick >= starts[10]
    ] == [starts[mc] for mc in range(10, 18)]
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
    ("path", "piece", "changes", "agreeing"),
    [
        (NOCTUELLES, "Ravel_-_Miroirs_I._Noctuelles", (13, 14, 16), 18),
        (
            ALBORADA,
            "Ravel_-_Miroirs_IV._Alborada_del_gracioso",
            (30, 31, 35, 36, 41),
            57,
        ),
    ],
)
def test_ravel_one_oscillator_per_stored_signature(
    path: Any, piece: str, changes: tuple[int, ...], agreeing: int
) -> None:
    metric_map = _generate(Ms3Loader().load(path).measure_map)
    stored = _stored_signatures(piece)
    expected: list[dict[str, Any]] = []
    for index, (mc, signature) in enumerate(stored):
        item: dict[str, Any] = {"meter": RAVEL_TABLE[signature][0]}
        if index:
            item["from"] = {f"#{index}": {"measure": mc - stored[index - 1][0] + 1}}
        if index + 1 < len(stored):
            item["until"] = {"measure": stored[index + 1][0] - mc + 1}
        expected.append(item)
    assert _oscillators(metric_map) == expected
    assert {name: value.to_dict() for name, value in metric_map.meters.items()} == {
        RAVEL_TABLE[signature][0]: {"layers": RAVEL_TABLE[signature][1]}
        for _, signature in stored
    }
    starts = _quarterbeats(path)
    reading = metric_map.resolve()
    begins = {mc: index for index, (mc, _) in enumerate(stored)}
    for mc in changes:
        oscillator = reading.oscillators[begins[mc]]
        assert (
            reading.get_coordinate_for(
                MetricAddress.of({"measure": 1}, oscillator.id)
            ).value
            == starts[mc]
        )
    assert _downbeats(metric_map, starts[agreeing + 1]) == [
        starts[mc] for mc in range(1, agreeing + 1)
    ]
    _round_trips(metric_map)


# endregion
