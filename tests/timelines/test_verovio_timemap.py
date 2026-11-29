"""Measure maps built from a Verovio timemap.

``MeasureMap.from_verovio_timemap`` reads the measure-start entries of a
Verovio timemap JSON file. Validated against the Chopin Nocturne specimen of
the ``performance_precision`` corpus; the validation logic and the expected
values are documented in ``tests/timelines/README.md`` (*Measure maps from a
Verovio timemap*).
"""

from __future__ import annotations

import json
from fractions import Fraction
from pathlib import Path

import pytest

from timetoalign.maps import MeasureRecordMap
from timetoalign.testdata import ensure_data
from timetoalign.timelines import MeasureMap

SPECIMEN_DIR = ensure_data("performance_precision")
TIMEMAP_PATH = SPECIMEN_DIR / "Chopin Nocturne Op. 9 No. 2.json"


@pytest.fixture
def measures() -> MeasureMap:
    return MeasureMap.from_verovio_timemap(TIMEMAP_PATH)


# region The measures read


class TestFromVerovioTimemap:
    """The measures of the Chopin specimen's timemap, every value pinned."""

    def test_n_measures(self, measures: MeasureMap) -> None:
        assert len(measures) == 38

    def test_total_length(self, measures: MeasureMap) -> None:
        assert measures.total_actual_length == Fraction(425, 2)

    def test_measure_starts(self, measures: MeasureMap) -> None:
        assert measures[0].qstamp == Fraction(0)
        assert measures[1].qstamp == Fraction(1, 2)
        assert measures[2].qstamp == Fraction(13, 2)
        assert measures[37].qstamp == Fraction(413, 2)

    def test_measure_number_labels(self, measures: MeasureMap) -> None:
        assert measures[0].name == "1"
        assert measures[-1].name == "38"

    def test_measure_numbers_and_counts(self, measures: MeasureMap) -> None:
        assert [measure.number for measure in measures] == list(range(1, 39))
        assert [measure.count for measure in measures] == list(range(1, 39))

    def test_last_measure_length(self, measures: MeasureMap) -> None:
        assert measures[-1].actual_length == Fraction(6)

    def test_signatures_as_stated(self, measures: MeasureMap) -> None:
        assert [measure.time_signature for measure in measures] == (
            ["12/8"] * 33 + ["3/4"] * 2 + ["2/4"] + ["12/8"] * 2
        )
        assert [measure.nominal_length for measure in measures] == (
            [Fraction(6)] * 33 + [Fraction(3)] * 2 + [Fraction(2)] + [Fraction(6)] * 2
        )

    def test_the_pickup_is_the_one_irregular_measure(
        self, measures: MeasureMap
    ) -> None:
        assert [type(measure).__name__ for measure in measures] == (
            ["IrregularMeasure"] + ["RegularMeasure"] * 37
        )

    def test_a_meter_sig_without_signature_states_none(self, tmp_path: Path) -> None:
        timemap = tmp_path / "numbers_only.json"
        timemap.write_text(
            json.dumps(
                [
                    {"qstamp": 0.0, "measureOn": "m1", "meterSig": "1"},
                    {"qstamp": 3.0, "measureOn": "m2", "meterSig": "2 3/4"},
                    {"qstamp": 6.0, "measureOn": "m3", "meterSig": "3"},
                    {"qstamp": 9.0},
                ]
            )
        )
        read = MeasureMap.from_verovio_timemap(timemap)
        assert [measure.time_signature for measure in read] == [None, "3/4", "3/4"]

    def test_starts_are_fractions(self, measures: MeasureMap) -> None:
        # Fraction(str(qstamp)) keeps 0.5 exact as 1/2 (not a float artifact).
        assert all(type(measure.qstamp) is Fraction for measure in measures)

    def test_no_boundaries_raises(self, tmp_path: Path) -> None:
        empty = tmp_path / "no_measures.json"
        empty.write_text(json.dumps([{"qstamp": 0.0}, {"qstamp": 4.0}]))
        with pytest.raises(ValueError, match="no measure boundaries"):
            MeasureMap.from_verovio_timemap(empty)

    def test_accepts_str_path(self) -> None:
        assert len(MeasureMap.from_verovio_timemap(str(TIMEMAP_PATH))) == 38


# endregion


# region Lookups


class TestMeasureLookups:
    """Downbeats, beats and the measure holding a position."""

    def test_downbeats(self, measures: MeasureMap) -> None:
        assert measures.by_id("1").qstamp == Fraction(0)
        assert measures.by_id("2").qstamp == Fraction(1, 2)
        assert measures.by_id("3").qstamp == Fraction(13, 2)

    def test_beat_offset(self, measures: MeasureMap) -> None:
        # Measure 3 starts at 6.5; beat 2 is one quarter later.
        downbeat = measures.by_id("3").qstamp
        assert downbeat is not None
        assert downbeat + Fraction(2) - 1 == Fraction(15, 2)

    def test_measure_holding_a_position(self, measures: MeasureMap) -> None:
        # A position inside measure 3 (6.5 .. 12.5) lies in measure "3".
        assert MeasureRecordMap(measures)(Fraction(7)).name == "3"

    def test_unknown_measure_raises(self, measures: MeasureMap) -> None:
        with pytest.raises(KeyError):
            measures.by_id("999")


# endregion
