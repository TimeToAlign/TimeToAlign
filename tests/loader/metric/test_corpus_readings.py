"""Readings of scores and performances that the sources state or imply.

The test strategy is in this folder's README, cases 4 to 7: the slow 3/8
reading of K. 280/iii against the fast one, the Chopin performers' beat and
bar files under the default reading, Couperin's printed signature against
the stored one, and Ravel's doubled signature. Expected values are facts of
the source files, read here with the standard library, or copied from the
README.
"""

from __future__ import annotations

import csv
import re
import xml.etree.ElementTree as ET
from decimal import ROUND_HALF_UP, Decimal
from fractions import Fraction
from pathlib import Path
from typing import Any

import pytest

from timetoalign.core import NumberType, TimeUnit
from timetoalign.loader.score import Ms3Loader, VerovioLoader
from timetoalign.testdata import ensure_data
from timetoalign.timelines import MeasureMap, compare_with_measure_map
from timetoalign.timelines.metric import MetricAddress, MetricMap
from timetoalign.timelines.metric_check import MeasureMapCheck

METRIC = ensure_data("metric")
PRECISION = ensure_data("performance_precision")
K280 = METRIC / "when_in_rome" / "K280" / "3"
DCML = METRIC / "dcml"
COURANTE = DCML / "couperin_concerts"
NOCTUELLES = "Ravel_-_Miroirs_I._Noctuelles"
TIMEMAP = PRECISION / "Chopin Nocturne Op. 9 No. 2.json"
ALIGNMENTS = PRECISION / "Alignments"
PERFORMERS = [
    "Ashkenazy",
    "Barenboim",
    "Freire",
    "Horowitz",
    "Pollini",
    "Rachmaninoff",
    "Rubinstein",
]


# region Helpers


def _read(data: dict[str, Any]) -> MetricMap:
    """A hand-written map on a score's axis, its form checked to round-trip."""
    metric_map = MetricMap.from_dict(
        data, unit=TimeUnit.quarters, number_type=NumberType.fraction
    )
    assert metric_map.to_dict() == data
    return metric_map


def _first_oscillator(metric_map: MetricMap) -> dict[str, Any]:
    """The default reading's first oscillator, without its ID."""
    (reading,) = metric_map.to_dict()["readings"]
    oscillator = dict(reading["oscillators"][0])
    del oscillator["id"]
    return oscillator


def _checked_bars(check: MeasureMapCheck) -> list[MetricAddress]:
    """The addresses of the reading's measures 1 and up that agree with the MeasureMap."""
    addresses = [item.address for item in check.matches]
    assert all(address is not None for address in addresses)
    return [
        address
        for address in addresses
        if address is not None and dict(address.counts)["measure"] >= 1
    ]


def _time_signatures(path: Path) -> list[list[tuple[int, dict[str, str | None]]]]:
    """Every ``TimeSig`` of a MuseScore file, staff by staff, with its ``mc``."""
    score = ET.parse(path).getroot().find("Score")
    assert score is not None
    staves: list[list[tuple[int, dict[str, str | None]]]] = []
    for staff in score.findall("Staff"):
        staves.append(
            [
                (
                    mc,
                    {
                        key: signature.findtext(key)
                        for key in ("sigN", "sigD", "textN", "textD")
                    },
                )
                for mc, measure in enumerate(staff.findall("Measure"), start=1)
                for signature in measure.iter("TimeSig")
            ]
        )
    return staves


def _quarterbeats(path: Path) -> dict[int, Fraction]:
    """Where each ``mc`` of a DCML measures table begins, in quarters, in printed order."""
    with path.open(newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle, delimiter="\t"))
    column = (
        "quarterbeats_all_endings"
        if "quarterbeats_all_endings" in rows[0]
        else "quarterbeats"
    )
    return {int(row["mc"]): Fraction(row[column]) for row in rows}


# endregion


# region K. 280/iii: fast and slow 3/8 (case 4)

FAST_THREE_EIGHT = {
    "layers": [{"pulse": [1, 8]}, {"grouping": 3, "role": ["beat", "measure"]}]
}
SLOW_THREE_EIGHT = {
    "layers": [{"pulse": [1, 8], "role": "beat"}, {"grouping": 3, "role": "measure"}]
}

#: The README's plots of both readings from the start, at the eighth pulse.
PLOTS = {
    "reading_fast": """\
beat/measure  . x . . x . .
       pulse  x x x x x x x
      weight  1 2 1 1 2 1 1""",
    "reading_slow": """\
measure  . x . . x . .
   beat  x x x x x x x
  beats  3|1 2 3|1 2 3
 weight  1 2 1 1 2 1 1""",
}

OSCILLATORS = {"reading_fast": "oscillator_fast", "reading_slow": "oscillator_slow"}


def _first_beat_label(path: Path) -> str:
    """The beat of the first chord of a RomanText file, as written (``m0 b3``)."""
    match = re.search(r"^m0 b(\S+) ", path.read_text(encoding="utf-8"), re.MULTILINE)
    assert match is not None
    return match.group(1)


@pytest.fixture(scope="module")
def k280_measures() -> MeasureMap:
    measure_map = (
        VerovioLoader.from_file(K280 / "score.mxl").create_timeline().measure_map
    )
    assert measure_map is not None
    return measure_map


@pytest.fixture(scope="module")
def k280() -> MetricMap:
    """Both readings by hand; the slow start beat is the eighth-count files' label."""
    labels = {
        _first_beat_label(K280 / name)
        for name in ("analysis_automatic.rntxt", "analysis_DT.txt")
    }
    assert labels == {"3"}
    (label,) = labels
    return _read(
        {
            "id": "metric_map_k280",
            "timeline": "clt_1",
            "meters": {
                "fast_three_eight": FAST_THREE_EIGHT,
                "slow_three_eight": SLOW_THREE_EIGHT,
            },
            "readings": [
                {
                    "id": "reading_fast",
                    "name": "dotted-quarter beats (analysis.txt)",
                    "oscillators": [
                        {
                            "id": "oscillator_fast",
                            "meter": {"use": "fast_three_eight", "start_beat": [5, 3]},
                        }
                    ],
                },
                {
                    "id": "reading_slow",
                    "name": "eighth beats (analysis_automatic.rntxt)",
                    "oscillators": [
                        {
                            "id": "oscillator_slow",
                            "meter": {
                                "use": "slow_three_eight",
                                "start_beat": int(label),
                            },
                        }
                    ],
                },
            ],
        }
    )


def test_k280_the_fast_reading_is_the_default_one(k280_measures: MeasureMap) -> None:
    default = MetricMap.from_measure_map(k280_measures, timeline="clt_1")
    assert _first_oscillator(default) == {
        "meter": {"use": "three_eight", "start_beat": [5, 3]}
    }
    assert default.meters["three_eight"].to_dict() == FAST_THREE_EIGHT


def test_k280_the_dotted_quarter_label_is_five_thirds_written_with_two_decimals() -> (
    None
):
    label = _first_beat_label(K280 / "analysis.txt")
    assert label == "1.67"
    written = Decimal(5) / Decimal(3)
    assert str(written.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)) == label


@pytest.mark.parametrize("reading", list(PLOTS))
def test_k280_plots_from_the_start(k280: MetricMap, reading: str) -> None:
    assert k280.resolve(reading).plot(Fraction(7, 8)) == PLOTS[reading]


@pytest.mark.parametrize(
    ("reading", "beats"), [("reading_fast", 1), ("reading_slow", 3)]
)
def test_k280_beats_per_measure(k280: MetricMap, reading: str, beats: int) -> None:
    resolved = k280.resolve(reading)
    oscillator = OSCILLATORS[reading]
    for measure in range(1, 6):
        ticks = resolved.get_ticks(
            "beat",
            oscillator=oscillator,
            start=MetricAddress.of({"measure": measure}, oscillator),
            end=MetricAddress.of({"measure": measure + 1}, oscillator),
        )
        downbeat = Fraction(1, 2) + 3 * Fraction(1, 2) * (measure - 1)
        assert [tick.value for tick in ticks] == [
            downbeat + Fraction(k, 2) for k in range(0, 3, 3 // beats)
        ]


def test_k280_measure_one_beat_one_is_one_instant_in_both(
    k280: MetricMap, k280_measures: MeasureMap
) -> None:
    positions = {
        reading: k280.resolve(reading).get_coordinate_for(
            MetricAddress.of({"measure": 1, "beat": 1}, oscillator)
        )
        for reading, oscillator in OSCILLATORS.items()
    }
    assert positions["reading_fast"] == positions["reading_slow"]
    assert positions["reading_fast"].value == Fraction(1, 2)
    # The score's measure 1 (Verovio unfolds the repeats; its first pass).
    measure_one = next(item for item in k280_measures.measures if item.number == 1)
    assert measure_one.qstamp == Fraction(1, 2)


@pytest.mark.parametrize("reading", list(OSCILLATORS))
def test_k280_the_pickup_agrees_with_the_measure_map(
    k280: MetricMap, k280_measures: MeasureMap, reading: str
) -> None:
    check = compare_with_measure_map(k280, k280_measures, reading=reading)
    assert check.is_consistent
    pickup = check.matches[0]
    assert pickup.address == MetricAddress.of({"measure": 0}, OSCILLATORS[reading])
    assert (pickup.found_start, pickup.found_length) == (
        pickup.expected_start,
        pickup.expected_length,
    )
    assert pickup.found_length is not None
    assert pickup.found_length.value == Fraction(1, 2)


# endregion


# region Chopin, Op. 9 No. 2: every performer's beat and bar file (case 5)


@pytest.fixture(scope="module")
def chopin() -> MetricMap:
    return MetricMap.from_measure_map(
        MeasureMap.from_verovio_timemap(TIMEMAP), timeline="clt_1"
    )


def _labels(path: Path) -> list[str]:
    with path.open(newline="", encoding="utf-8") as handle:
        return [row["LABEL"] for row in csv.DictReader(handle)]


def _position(label: str) -> tuple[int, Fraction, Fraction]:
    """Measure, offset in whole notes, and position in quarters of a ``m+offset`` label."""
    measure, offset = label.split("+")
    whole = Fraction(1, 8) + (int(measure) - 1) * Fraction(3, 2) + Fraction(offset)
    return int(measure), Fraction(offset), 4 * whole


def test_the_corpus_holds_the_seven_performers() -> None:
    for kind in ("beats", "bar"):
        assert sorted(
            path.name for path in ALIGNMENTS.glob(f"Chopin_*_{kind}.csv")
        ) == [f"Chopin_{performer}_{kind}.csv" for performer in PERFORMERS]


@pytest.mark.parametrize("performer", PERFORMERS)
def test_every_beat_row_lands_on_a_pulse_tick(
    chopin: MetricMap, performer: str
) -> None:
    reading = chopin.resolve()
    first = reading.oscillators[0].id
    labels = _labels(ALIGNMENTS / f"Chopin_{performer}_beats.csv")
    assert len(labels) == 376
    per_measure = [0] * 38
    positions: list[Fraction] = []
    for label in labels:
        measure, offset, position = _position(label)
        per_measure[measure] += 1
        address = reading.get_address_at(position, layers=("measure", "pulse"))
        assert address == MetricAddress.of(
            {"measure": measure, "pulse": int(offset * 8) + 1}, first
        ), label
        positions.append(position)
    assert per_measure == [1] + [12] * 31 + [3] + [0] * 5
    assert [label for label in labels if label.startswith("32+")] == [
        "32+0/1",
        "32+3/8",
        "32+3/4",
    ]
    end_of_31 = 4 * (Fraction(1, 8) + 31 * Fraction(3, 2))
    pulse_ticks = [
        Fraction(tick.value) for tick in reading.get_ticks("pulse", end=end_of_31)
    ]
    assert len(pulse_ticks) == 373
    assert [position for position in positions if position < end_of_31] == pulse_ticks


@pytest.mark.parametrize("performer", PERFORMERS)
def test_every_bar_row_is_a_downbeat(chopin: MetricMap, performer: str) -> None:
    reading = chopin.resolve()
    first = reading.oscillators[0].id
    labels = _labels(ALIGNMENTS / f"Chopin_{performer}_bar.csv")
    assert labels == [f"{measure}+0/1" for measure in range(1, 33)]
    positions = [_position(label)[2] for label in labels]
    # The first oscillator (12/8) ends at m. 33: its measure ticks are mm. 1-32.
    assert [
        Fraction(tick.value) for tick in reading.get_ticks("measure", oscillator=first)
    ] == positions
    for measure, position in enumerate(positions, start=1):
        assert reading.get_address_at(position, layers=("measure",)) == (
            MetricAddress.of({"measure": measure}, first)
        )


# endregion


# region Couperin, Courante: stored against printed signature (case 6)

SIX_FOUR = {
    "layers": [
        {"pulse": [1, 4]},
        {"grouping": 3, "role": "beat"},
        {"grouping": 2, "role": "measure"},
    ]
}
THREE_TWO = {
    "layers": [{"pulse": [1, 2], "role": "beat"}, {"grouping": 3, "role": "measure"}]
}
STORED = {"use": "six_four", "start_beat": [17, 6]}
PRINTED = {"use": "three_two", "start_beat": [15, 4]}
COURANTE_OSCILLATORS = {
    "reading_stored": "oscillator_stored",
    "reading_printed": "oscillator_printed",
    "reading_both": "oscillator_both_stored",
}


@pytest.fixture(scope="module")
def courante_measures() -> MeasureMap:
    return (
        Ms3Loader()
        .load(COURANTE / "measures" / "c11n04_courante.measures.tsv")
        .measure_map
    )


@pytest.fixture(scope="module")
def courante() -> MetricMap:
    return _read(
        {
            "id": "metric_map_courante",
            "timeline": "clt_1",
            "meters": {"six_four": SIX_FOUR, "three_two": THREE_TWO},
            "readings": [
                {
                    "id": "reading_stored",
                    "name": "stored signature (the default reading)",
                    "oscillators": [{"id": "oscillator_stored", "meter": STORED}],
                },
                {
                    "id": "reading_printed",
                    "name": "printed signature",
                    "oscillators": [{"id": "oscillator_printed", "meter": PRINTED}],
                },
                {
                    "id": "reading_both",
                    "name": "stored and printed signature at once",
                    "oscillators": [
                        {"id": "oscillator_both_stored", "meter": STORED},
                        {
                            "id": "oscillator_both_printed",
                            "meter": PRINTED,
                            "from": {"oscillator_both_stored": {"measure": 0}},
                        },
                    ],
                },
            ],
        }
    )


def test_couperin_the_score_stores_six_four_and_prints_three_two() -> None:
    staves = _time_signatures(COURANTE / "MS3" / "c11n04_courante.mscx")
    assert len(staves) == 2
    for staff in staves:
        assert staff == [(1, {"sigN": "6", "sigD": "4", "textN": "3", "textD": "2"})]


def test_couperin_the_stored_reading_is_the_default_one(
    courante_measures: MeasureMap,
) -> None:
    default = MetricMap.from_measure_map(courante_measures, timeline="clt_1")
    # The first ending (mc 18) is half a quarter short, so the reading
    # restarts for the second; the first oscillator's meter is the stored one.
    assert _first_oscillator(default)["meter"] == STORED
    assert default.meters["six_four"].to_dict() == SIX_FOUR


@pytest.mark.parametrize("reading", list(COURANTE_OSCILLATORS))
def test_couperin_the_measure_layers_agree_with_the_measure_map(
    courante: MetricMap, courante_measures: MeasureMap, reading: str
) -> None:
    check = compare_with_measure_map(courante, courante_measures, reading=reading)
    assert check.is_consistent
    # Only the chain is compared: the overlapping printed oscillator is not.
    assert check.oscillators == (COURANTE_OSCILLATORS[reading],)
    assert [item.measure.count for item in check.matches if item.measure] == [
        *range(1, 8),
        *range(10, 18),
    ]
    assert [item.measure.count for item in check.not_checked] == [8, 9, 18, 19, 20, 21]
    pickup = check.matches[0]
    assert pickup.address == MetricAddress.of(
        {"measure": 0}, COURANTE_OSCILLATORS[reading]
    )
    assert pickup.found_length is not None
    assert pickup.found_length.value == Fraction(1, 2)
    starts = _quarterbeats(COURANTE / "measures" / "c11n04_courante.measures.tsv")
    assert [item.found_start.value for item in check.matches if item.found_start] == [
        starts[mc] for mc in [*range(1, 8), *range(10, 18)]
    ]
    assert {
        item.found_length.value for item in check.matches[1:] if item.found_length
    } == {Fraction(6)}


@pytest.mark.parametrize(
    ("reading", "beats"),
    [
        ("reading_stored", [Fraction(0), Fraction(3, 4)]),
        ("reading_printed", [Fraction(0), Fraction(1, 2), Fraction(1)]),
    ],
)
def test_couperin_the_beat_layers_differ(
    courante: MetricMap,
    courante_measures: MeasureMap,
    reading: str,
    beats: list[Fraction],
) -> None:
    resolved = courante.resolve(reading)
    oscillator = COURANTE_OSCILLATORS[reading]
    check = compare_with_measure_map(courante, courante_measures, reading=reading)
    bars = _checked_bars(check)
    assert len(bars) == 14
    for bar in bars:
        downbeat = Fraction(resolved.get_coordinate_for(bar).value)
        measure = dict(bar.counts)["measure"]
        ticks = resolved.get_ticks(
            "beat",
            oscillator=oscillator,
            start=bar,
            end=MetricAddress.of({"measure": measure + 1}, oscillator),
        )
        assert [(Fraction(tick.value) - downbeat) / 4 for tick in ticks] == beats


def test_couperin_both_meters_at_once_weigh_each_bar_alike(
    courante: MetricMap, courante_measures: MeasureMap
) -> None:
    resolved = courante.resolve("reading_both")
    check = compare_with_measure_map(
        courante, courante_measures, reading="reading_both"
    )
    bars = _checked_bars(check)
    assert len(bars) == 14
    for bar in bars:
        downbeat = Fraction(resolved.get_coordinate_for(bar).value)
        assert [resolved.get_weight_at(downbeat + k) for k in range(6)] == [
            4,
            1,
            2,
            2,
            2,
            1,
        ]


# endregion


# region Ravel, Noctuelles: the doubled signature 6/8 3/4 (case 7)

NOCTUELLES_MEASURES = DCML / "ravel_piano" / "measures" / f"{NOCTUELLES}.measures.tsv"


def test_noctuelles_prints_six_eight_three_four_at_mc_16_and_98() -> None:
    staves = _time_signatures(DCML / "ravel_piano" / "MS3" / f"{NOCTUELLES}.mscx")
    assert len(staves) == 2
    for staff in staves:
        assert [
            (mc, signature) for mc, signature in staff if signature["textN"] is not None
        ] == [
            (mc, {"sigN": "6", "sigD": "8", "textN": "6  3", "textD": "8  4"})
            for mc in (16, 98)
        ]


@pytest.fixture(scope="module")
def noctuelles() -> MetricMap:
    """The default reading and one varying it with the printed 3/4 from m. 16."""
    default = MetricMap.from_measure_map(
        Ms3Loader().load(NOCTUELLES_MEASURES).measure_map, timeline="clt_1"
    )
    data = default.to_dict()
    (reading,) = data["readings"]
    # The fourth stored signature is the 6/8 of m. 16 (metadata.tsv: 1, 13, 14, 16).
    six_eight = reading["oscillators"][3]
    # It ends where m. 20 begins, after the 6/8 bar of 4 quarters of m. 19.
    assert (six_eight["meter"], six_eight["until"]) == (
        "six_eight",
        {"measure": 5, "beat": 1, "pulse": 3},
    )
    data["readings"].append(
        {
            "id": "reading_printed",
            "name": "printed signatures",
            "varies": reading["id"],
            "oscillators": [
                {
                    "id": "oscillator_three_four",
                    "meter": "three_four",
                    "from": {six_eight["id"]: {"measure": 1}},
                    "until": {six_eight["id"]: {"measure": 6}},
                }
            ],
        }
    )
    metric_map = MetricMap.from_dict(
        data, unit=default.unit, number_type=default.number_type
    )
    assert metric_map.to_dict() == data
    return metric_map


def test_noctuelles_the_three_four_measures_begin_at_the_scores_downbeats(
    noctuelles: MetricMap,
) -> None:
    resolved = noctuelles.resolve("reading_printed")
    starts = _quarterbeats(NOCTUELLES_MEASURES)
    assert [
        resolved.get_coordinate_for(
            MetricAddress.of({"measure": measure}, "oscillator_three_four")
        ).value
        for measure in (1, 2, 3)
    ] == [starts[16], starts[17], starts[18]]


def test_noctuelles_the_doubled_signature_weighs_each_bar_alike(
    noctuelles: MetricMap,
) -> None:
    resolved = noctuelles.resolve("reading_printed")
    starts = _quarterbeats(NOCTUELLES_MEASURES)
    for mc in (16, 17, 18):
        assert [
            resolved.get_weight_at(starts[mc] + Fraction(k, 2)) for k in range(6)
        ] == [4, 1, 2, 2, 2, 1], mc


# endregion
