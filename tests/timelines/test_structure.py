"""Validation of measure maps: their rows, measures and dictionary forms."""

from __future__ import annotations

import json
import warnings
from fractions import Fraction as F
from pathlib import Path
from typing import Any

import pydantic
import pytest

from timetoalign.core import (
    BeatPolicy,
    CadenzaMeasure,
    Coordinate,
)
from timetoalign.core import Duration as D
from timetoalign.core import (
    IrregularMeasure,
    Measure,
    MeasureConstituent,
    NumberType,
    RegularMeasure,
    SplitIrregularMeasure,
    SplitRegularMeasure,
    Tempo,
    TimeUnit,
)
from timetoalign.core.time import number_from_json, number_to_json
from timetoalign.loader.score import MeasureMapLoader, Ms3Loader
from timetoalign.testdata import ensure_data
from timetoalign.timelines import (
    MeasureMap,
    TempoEntry,
    TempoMap,
    Timeline,
)

SCORE_DATA = ensure_data("score")


def _score_measure_paths() -> list[Path]:
    """Return folded score measure tables used by the loader suite."""
    names = {
        "c05n05_musete.measures.tsv",
        "c11n08_Rondeau.measures.tsv",
        "Bruckner_WAB.105_3a_Scherzo.measures.tsv",
        "Piano_Concerto_No._2_Opus_18_1st_Movement__Rachmaninoff.measures.tsv",
        "WoO71.measures.tsv",
    }
    return sorted(
        path
        for path in SCORE_DATA.rglob("*.measures.tsv")
        if path.name in names and "unfolded" not in path.name
    )


def _mm_paths() -> list[Path]:
    """Return the folded Measure Map specimens."""
    return [
        path
        for path in sorted(SCORE_DATA.rglob("*.mm.json"))
        if "unfolded" not in path.name
    ]


def _oracle_rows(rows: list[dict[str, object]]) -> list[dict[str, object]]:
    """Return the reference compressed rows for one expanded library map."""
    from pymeasuremap.base import MeasureMap as OracleMeasureMap

    expanded = MeasureMap.expand_rows(rows)
    oracle_expanded = [
        {
            key: float(value) if isinstance(value, F) else value
            for key, value in row.items()
            if key not in {"ID", "volta", "offset_within_measure", "tempo"}
        }
        for row in expanded
    ]
    return (
        OracleMeasureMap.from_dicts(oracle_expanded)
        .compress(ignore_ids=True)
        .to_dicts()
    )


def _float_rows(rows: list[dict[str, object]]) -> list[dict[str, object]]:
    """Convert exact JSON row numbers to the reference numeric representation."""
    return [
        {
            key: (
                float(F(*value))
                if key in {"qstamp", "nominal_length", "actual_length"}
                and isinstance(value, list)
                else value
            )
            for key, value in row.items()
        }
        for row in rows
    ]


def _abstract(count: int) -> list[Measure]:
    """Return a run of abstract measures."""
    return [Measure() for _ in range(count)]


def _tempi() -> tuple[Tempo, ...]:
    """Return the five exact sonata tempo facts."""
    return (
        Tempo(bpm=F(138), beat=D(F(1, 2), "whole_notes"), text="Allegro"),
        Tempo(bpm=F(80), beat=D(F(3, 4), "whole_notes"), text="Assai vivace"),
        Tempo(bpm=F(92), beat=D(F(1, 8), "whole_notes"), text="Adagio sostenuto"),
        Tempo(bpm=F(76), beat=D(F(1, 16), "whole_notes"), text="Largo"),
        Tempo(bpm=F(144), beat=D(F(1, 4), "whole_notes"), text="Allegro risoluto"),
    )


def _rows(*, anacrusis: bool = False) -> list[dict[str, object]]:
    """Return compressed rows for the four movements.

    A row beginning one of the five tempi (:func:`_tempi`) has a ``tempo`` key,
    which no row of a measure map holds: :func:`_measure_rows` leaves it out.
    """
    allegro, scherzo, adagio, largo, risoluto = _tempi()
    return [
        {
            "number": 0 if anacrusis else 1,
            "time_signature": "2/2",
            **(
                {"actual_length": [1, 2], "offset_within_measure": [7, 2]}
                if anacrusis
                else {}
            ),
            "tempo": allegro,
        },
        {"number": 405},
        {
            "number": 0 if anacrusis else 1,
            "time_signature": "3/4",
            **({"actual_length": 1, "offset_within_measure": 2} if anacrusis else {}),
            "tempo": scherzo,
        },
        {"number": 175},
        {"number": 1, "time_signature": "6/8", "tempo": adagio},
        {"number": 187},
        {"number": 1, "time_signature": "4/4", "tempo": largo},
        {"number": 11, "tempo": risoluto},
        {"number": 400},
    ]


def _measure_rows(*, anacrusis: bool = False) -> list[dict[str, object]]:
    """The rows of :func:`_rows` without their tempi."""
    return [
        {key: value for key, value in row.items() if key != "tempo"}
        for row in _rows(anacrusis=anacrusis)
    ]


def _tempo_indications(starts: list[F]) -> TempoMap:
    """The five sonata tempi as a score's tempo marking, each from its start."""
    return TempoMap(
        id="tempo_map_sonata",
        kind="tempo_indication",
        entries=tuple(
            TempoEntry(at=Coordinate(start, "quarters"), tempo=tempo)
            for start, tempo in zip(starts, _tempi(), strict=True)
        ),
    )


def test_sonata_rows_build_exact_measures_and_carry_their_tempi() -> None:
    measure_map = MeasureMap.from_rows(_measure_rows())
    selected = [measure_map[index - 1] for index in (1, 406, 581, 768, 778)]

    assert len(measure_map) == 1167
    assert all(type(measure) is RegularMeasure for measure in measure_map)
    assert [measure.id for measure in (measure_map[0], measure_map[-1])] == [
        "1",
        "1167",
    ]
    assert [measure.number for measure in selected] == [1, 1, 1, 1, 11]
    assert [measure.qstamp for measure in selected] == [0, 1620, 2145, 2706, 2746]
    assert measure_map.total_actual_length == 4306
    with pytest.raises(ValueError, match="Unknown Measure Map row key 'tempo'"):
        MeasureMap.from_rows(_rows())

    tempo_map = _tempo_indications([measure.qstamp for measure in selected])
    payload = json.loads(json.dumps(tempo_map.to_dict()))
    assert payload["entries"] == [
        {"at": [0, 1], "bpm": 138, "per": [1, 2], "text": "Allegro"},
        {"at": [1620, 1], "bpm": 80, "per": [3, 4], "text": "Assai vivace"},
        {"at": [2145, 1], "bpm": 92, "per": [1, 8], "text": "Adagio sostenuto"},
        {"at": [2706, 1], "bpm": 76, "per": [1, 16], "text": "Largo"},
        {"at": [2746, 1], "bpm": 144, "per": [1, 4], "text": "Allegro risoluto"},
    ]
    restored = TempoMap.from_dict(
        payload, unit=TimeUnit.quarters, number_type=NumberType.fraction
    )
    assert restored == tempo_map
    assert [entry.tempo for entry in restored.entries] == list(_tempi())


def test_anacrusis_clips_the_nominal_grid() -> None:
    measure_map = MeasureMap.from_rows(_measure_rows(anacrusis=True))
    assert len(measure_map) == 1169
    assert measure_map.total_actual_length == F(8615, 2)
    starts = [measure_map[index].qstamp for index in (0, 406, 582, 769, 779)]
    assert starts == [0, F(3241, 2), F(4293, 2), F(5415, 2), F(5495, 2)]
    first, second = measure_map[0], measure_map[406]
    assert isinstance(first, MeasureConstituent) and first.offset_within_measure == F(
        7, 2
    )
    assert isinstance(second, MeasureConstituent) and second.offset_within_measure == 2


def test_rows_round_trip_fixpoint() -> None:
    """Rows restore the map under strict equality and are a fixed point."""
    maps = [
        MeasureMap.from_measure_data(Ms3Loader.from_file(path).store.measures)
        for path in _score_measure_paths()
    ] + [
        MeasureMapLoader.from_file(path).create_timeline().measure_map
        for path in _mm_paths()
    ]
    assert any(
        isinstance(measure, MeasureConstituent) and measure.count != 1
        for measure_map in maps
        for measure in measure_map
    )
    for measure_map in maps:
        rows = measure_map.to_rows()
        restored = MeasureMap.from_rows(json.loads(json.dumps(rows)))
        assert restored == measure_map
        assert restored.to_rows() == rows


def test_compression_matches_the_reference_implementation() -> None:
    """The oracle proves which rows carry information beyond default succession."""
    pinned_rachmaninoff_counts = "[1, 8, 337, 374]"
    expected_counts = {
        "c05n05_musete": [1, 5, 6, 16, 17, 31, 32, 58],
        "c11n08_Rondeau": [1, 9, 10, 18, 19, 27, 28, 60],
        "Bruckner_WAB.105_3a_Scherzo": [1, 382],
        "Piano_Concerto_No._2_Opus_18_1st_Movement__Rachmaninoff": [
            1,
            8,
            337,
            374,
        ],
    }
    assert pinned_rachmaninoff_counts == str(
        expected_counts["Piano_Concerto_No._2_Opus_18_1st_Movement__Rachmaninoff"]
    )
    specimen_rows = [
        [
            {
                key: value
                for key, value in row.items()
                if not (
                    key == "offset_within_measure"
                    and (value is None or number_from_json(value) == 0)
                )
            }
            for row in MeasureMap.from_measure_data(
                Ms3Loader.from_file(path).store.measures
            ).to_rows(compress=False)
        ]
        for path in _score_measure_paths()
    ]
    for rows in specimen_rows:
        library_rows = MeasureMap.from_rows(rows).to_rows()
        oracle_rows = _oracle_rows(rows)
        assert [row["count"] for row in library_rows] == [
            row["count"] for row in oracle_rows
        ]
        for library, oracle in zip(_float_rows(library_rows), oracle_rows, strict=True):
            assert {
                key: (
                    [int(successor) for successor in library.get("next", [])]
                    if key == "next"
                    else library.get(key)
                )
                for key in oracle
            } == oracle
    stated_counts = {
        path.name.removesuffix(".measures.tsv"): [row["count"] for row in rows]
        for path, rows in zip(_score_measure_paths(), specimen_rows, strict=True)
        for rows in [MeasureMap.from_rows(rows).to_rows()]
    }
    assert {name: stated_counts[name] for name in expected_counts} == expected_counts
    assert len(stated_counts["WoO71"]) == 52
    loaded_maps = {
        path.name.removesuffix(".measures.tsv"): MeasureMap.from_measure_data(
            Ms3Loader.from_file(path).store.measures
        )
        for path in _score_measure_paths()
    }
    loaded_counts = {
        name: [row["count"] for row in measure_map.to_rows()]
        for name, measure_map in loaded_maps.items()
    }
    # A default successor keeps a stated 0, so the rows of a table stating 0
    # on every full bar are those of the same bars stating none, plus the row
    # after each row stating an offset above 0, whose default successor
    # states none.
    after_an_offset = {
        name: {
            measure.count + 1
            for measure, following in zip(measure_map, list(measure_map)[1:])
            if (measure_map.stated_offset(measure.id) or 0) > 0
            and measure_map.stated_offset(following.id) == 0
        }
        for name, measure_map in loaded_maps.items()
    }
    assert {name: sorted(counts) for name, counts in after_an_offset.items()} == {
        "Bruckner_WAB.105_3a_Scherzo": [],
        "Piano_Concerto_No._2_Opus_18_1st_Movement__Rachmaninoff": [],
        "WoO71": [2, 13, 23, 34, 44, 55, 74, 85, 95, 106, 116, 127, 137, 148]
        + [158, 169, 179, 190, 200, 211, 221, 232, 242, 263],
        "c05n05_musete": [2, 7, 18, 33],
        "c11n08_Rondeau": [2, 11, 20],
    }
    assert loaded_counts == {
        name: sorted(set(stated_counts[name]) | after_an_offset[name])
        for name in loaded_counts
    }
    assert {name: len(counts) for name, counts in loaded_counts.items()} == {
        "Bruckner_WAB.105_3a_Scherzo": 2,
        "Piano_Concerto_No._2_Opus_18_1st_Movement__Rachmaninoff": 4,
        "WoO71": 76,
        "c05n05_musete": 12,
        "c11n08_Rondeau": 11,
    }
    for measure_map in loaded_maps.values():
        rows = measure_map.to_rows()
        restored = MeasureMap.from_rows(json.loads(json.dumps(rows)))
        assert restored == measure_map
        assert restored.to_rows() == rows


def test_standard_example_expands_and_compresses() -> None:
    """The standard example proves long omitted runs are reconstructed exactly."""
    rows = [{"time_signature": "2/2"}, {"number": 563}]
    measure_map = MeasureMap.from_rows(rows)
    assert len(measure_map) == 563
    assert measure_map.to_rows() == [
        {
            "count": 1,
            "qstamp": [0, 1],
            "number": 1,
            "name": "1",
            "time_signature": "2/2",
            "nominal_length": [4, 1],
            "actual_length": [4, 1],
            "start_repeat": False,
            "end_repeat": False,
            "next": ["2"],
        },
        {
            "count": 563,
            "qstamp": [2248, 1],
            "number": 563,
            "name": "563",
            "time_signature": "2/2",
            "nominal_length": [4, 1],
            "actual_length": [4, 1],
            "start_repeat": False,
            "end_repeat": False,
        },
    ]


def test_document_form_is_the_compressed_row_list() -> None:
    """The document list excludes derived ids and rejects the former wrapper."""
    measure_map = MeasureMap.from_rows([{"time_signature": "2/2"}, {"number": 563}])
    entry = measure_map.to_dict(minimal=False)
    assert set(entry) == {"id", "name", "meta", "rows"}
    payload = entry["rows"]
    assert isinstance(payload, list)
    assert {
        "count",
        "qstamp",
        "number",
        "name",
        "actual_length",
        "start_repeat",
        "end_repeat",
    } <= set(payload[0])
    assert "ID" not in payload[0]
    assert all(value is not None for row in payload for value in row.values())
    with pytest.raises(ValueError, match=r"lacks the key\(s\) \['id', 'rows'\]"):
        MeasureMap.from_dict({"measures": payload})
    timeline = Timeline(length=F(2252), unit=TimeUnit.quarters, uid="row_document")
    timeline.add_measure_map(measure_map)
    assert Timeline.from_dict(timeline.to_dict()).to_dict() == timeline.to_dict()


class TestStatedOffsets:
    """A map tells a stated offset of 0 from an absent one."""

    @staticmethod
    def _measures() -> MeasureMap:
        return MeasureMap.from_rows(
            [
                {"count": 1, "time_signature": "4/4", "actual_length": 1},
                {"count": 2},
                {"count": 3},
            ]
        )

    def test_stated_and_absent_offsets(self) -> None:
        absent = self._measures()
        stated = MeasureMap(absent, zero_offsets={"1"})

        assert [absent.stated_offset(i) for i in ("1", "2")] == [None, None]
        assert [stated.stated_offset(i) for i in ("1", "2")] == [F(0), None]
        assert stated != absent
        rows = stated.to_rows()
        assert [row.get("offset_within_measure", "absent") for row in rows] == [
            [0, 1],
            None,
            "absent",
        ]
        assert [
            row.get("offset_within_measure", "absent") for row in absent.to_rows()
        ] == ["absent", "absent", "absent"]
        restored = MeasureMap.from_rows(json.loads(json.dumps(rows)))
        assert restored == stated
        assert restored.stated_offset("1") == 0
        assert restored.to_rows() == rows

    def test_a_later_stated_0_is_kept_through_the_rows(self) -> None:
        measures = self._measures()
        later = MeasureMap(measures, zero_offsets={"2"})
        assert later.stated_offset("2") == 0
        assert later != measures
        rows = later.to_rows()
        assert [
            (row["count"], row.get("offset_within_measure", "absent")) for row in rows
        ] == [(1, "absent"), (2, [0, 1]), (3, None)]
        restored = MeasureMap.from_rows(json.loads(json.dumps(rows)))
        assert restored == later
        assert restored.to_rows() == rows
        document_rows: list[dict[str, Any]] = [
            {"count": 1, "time_signature": "4/4", "actual_length": 1},
            {"count": 2, "offset_within_measure": 0},
            {"count": 3, "offset_within_measure": None},
        ]
        read = MeasureMap.from_rows(document_rows)
        assert [read.stated_offset(i) for i in ("1", "2", "3")] == [None, F(0), None]
        assert read == later
        assert read != measures
        assert read.to_rows() == rows
        del document_rows[2]["offset_within_measure"]
        carried = MeasureMap.from_rows(document_rows)
        assert [carried.stated_offset(i) for i in ("1", "2", "3")] == [None, 0, 0]
        assert carried != later

    @staticmethod
    def _six_bars(zero_offsets: set[str]) -> MeasureMap:
        bars = MeasureMap.from_rows(
            [{"count": 1, "time_signature": "4/4"}, {"count": 6}]
        )
        return MeasureMap(bars, zero_offsets=zero_offsets)

    @staticmethod
    def _offsets(rows: list[dict[str, Any]]) -> list[tuple[int, Any]]:
        return [
            (row["count"], row.get("offset_within_measure", "absent")) for row in rows
        ]

    def test_a_default_successor_keeps_a_stated_0(self) -> None:
        expanded = MeasureMap.expand_rows(
            [
                {"count": 1, "time_signature": "4/4", "offset_within_measure": 0},
                {"count": 2},
            ]
        )
        assert [row["offset_within_measure"] for row in expanded] == [0, 0]
        stated = self._six_bars({str(count) for count in range(1, 7)})
        rows = stated.to_rows()
        assert self._offsets(rows) == [(1, [0, 1]), (6, [0, 1])]
        assert [row["count"] for row in self._six_bars(set()).to_rows()] == [1, 6]
        restored = MeasureMap.from_rows(json.loads(json.dumps(rows)))
        assert [restored.stated_offset(str(count)) for count in range(1, 7)] == [0] * 6
        assert restored == stated
        assert restored.to_rows() == rows

    def test_a_row_stating_none_after_0_writes_null(self) -> None:
        stated = self._six_bars({"1"})
        rows = stated.to_rows()
        assert self._offsets(rows) == [(1, [0, 1]), (2, None), (6, "absent")]
        restored = MeasureMap.from_rows(json.loads(json.dumps(rows)))
        assert [restored.stated_offset(str(count)) for count in range(1, 7)] == [
            0,
            None,
            None,
            None,
            None,
            None,
        ]
        assert restored == stated
        assert restored.to_rows() == rows
        without_null = [
            {key: value for key, value in row.items() if value is not None}
            for row in rows
        ]
        carried = MeasureMap.from_rows(without_null)
        assert [carried.stated_offset(str(count)) for count in range(1, 7)] == [0] * 6
        assert carried != stated

    def test_an_offset_above_0_is_not_carried(self) -> None:
        expanded = MeasureMap.expand_rows(
            [
                {
                    "count": 1,
                    "time_signature": "4/4",
                    "actual_length": 1,
                    "offset_within_measure": 3,
                },
                {"count": 3},
            ]
        )
        assert [row["offset_within_measure"] for row in expanded] == [3, None, None]
        upbeat = MeasureMap.from_rows(
            [
                {
                    "count": 1,
                    "time_signature": "4/4",
                    "actual_length": 1,
                    "offset_within_measure": 3,
                },
                {"count": 2, "offset_within_measure": 0},
                {"count": 4},
            ]
        )
        assert [upbeat.stated_offset(str(count)) for count in range(1, 5)] == [
            3,
            0,
            0,
            0,
        ]
        assert self._offsets(upbeat.to_rows()) == [
            (1, [3, 1]),
            (2, [0, 1]),
            (4, [0, 1]),
        ]

    def test_slices_and_standardisation_keep_the_statement(self) -> None:
        stated = MeasureMap(self._measures(), zero_offsets={"1"})

        assert stated.get_slice(0, 5).stated_offset("1") == 0
        cut = stated.get_slice(F(1, 2), 5)
        assert type(cut[0]) is MeasureConstituent
        assert cut.stated_offset("1") == F(1, 2)
        assert stated.with_anacrusis_offsets() is stated

    @pytest.mark.parametrize(
        ("measure_id", "message"),
        [
            (
                "9",
                "Measure '9' is stated at offset 0, but no measure of the map has "
                "that ID",
            ),
            (
                "1",
                "Measure '1' is stated at offset 0, but it is a MeasureConstituent, "
                "whose offset is above 0",
            ),
        ],
        ids=["unknown-id", "constituent"],
    )
    def test_a_statement_naming_no_plain_measure_is_refused(
        self, measure_id: str, message: str
    ) -> None:
        measures = self._measures().with_anacrusis_offsets()
        with pytest.raises(ValueError) as raised:
            MeasureMap(measures, zero_offsets={measure_id})
        assert str(raised.value) == message


@pytest.mark.parametrize(
    ("rows", "message"),
    [
        ([{"mystery": 1}], "mystery"),
        ([{"count": 2, "time_signature": "4/4"}], "count"),
        ([{"time_signature": "nonsense"}], "time signature"),
        ([{"time_signature": "cadenza"}], "actual_length"),
        (
            [{"time_signature": "4/4", "tempo": 60}],
            "Unknown Measure Map row key 'tempo'",
        ),
    ],
)
def test_authoring_lane_rejects_contradictions(
    rows: list[dict[str, object]], message: str
) -> None:
    with pytest.raises(ValueError, match=message):
        MeasureMap.expand_rows(rows)


def test_abstract_and_float_rows_keep_their_stated_semantics() -> None:
    abstract = MeasureMap.from_rows([{"number": 1}, {"number": 2}])
    assert all(
        measure.nominal_length is None and measure.actual_length is None
        for measure in abstract
    )
    expanded = MeasureMap.expand_rows(
        [{"number": 0, "nominal_length": 1, "actual_length": 0.5}]
    )
    assert expanded[0]["actual_length"] == F(1, 2)


class TestMeasureMapImmutability:
    """A measure map exposes no mutators and a read-only tuple."""

    @pytest.mark.parametrize("mutator", ["append", "insert", "replace", "set"])
    def test_no_mutator_attributes(self, mutator: str) -> None:
        assert not hasattr(MeasureMap(_abstract(3)), mutator)

    def test_measures_tuple_is_not_writable(self) -> None:
        measure_map = MeasureMap(_abstract(3))
        assert isinstance(measure_map.measures, tuple)
        with pytest.raises(TypeError):
            measure_map.measures[0] = Measure()  # type: ignore[index]


class TestMeasureMapEqualityAndJson:
    """Map equality preserves concrete classes and exact dictionary values."""

    def test_maps_built_twice_compare_equal(self) -> None:
        assert MeasureMap([RegularMeasure(actual_length=F(1, 3))]) == MeasureMap(
            [RegularMeasure(actual_length=F(1, 3))]
        )

    def test_equal_fields_on_different_measure_classes_compare_unequal(self) -> None:
        regular = MeasureMap([RegularMeasure(actual_length=F(1, 3))])
        irregular = MeasureMap([IrregularMeasure(actual_length=F(1, 3))])
        assert regular != irregular

    def test_foreign_equality_operand_is_not_equal(self) -> None:
        assert MeasureMap([]) != ()

    def test_json_round_trip_is_a_row_fixpoint_and_emits_no_warning(self) -> None:
        measure_map = MeasureMap(
            [
                RegularMeasure(actual_length=F(1, 3)),
                IrregularMeasure(actual_length=F(2, 3)),
            ]
        )
        payload = json.loads(json.dumps(measure_map.to_dict()))
        with warnings.catch_warnings(record=True) as emitted:
            warnings.simplefilter("always")
            restored = MeasureMap.from_dict(payload)
        assert emitted == []
        assert restored.to_rows() == measure_map.to_rows()
        assert restored.to_dict() == payload


class TestBeatPolicyScalarEquality:
    """Beat policies retain name-aware scalar equality."""

    def test_name_participates_in_scalar_equality(self) -> None:
        first = BeatPolicy(grouping=(1, 1, 1), division=F(1), name="a")
        second = BeatPolicy(grouping=(1, 1, 1), division=F(1), name="b")
        assert first != second

    def test_identical_policies_including_name_are_equal(self) -> None:
        first = BeatPolicy(grouping=(1, 1, 1), division=F(1), name="a")
        second = BeatPolicy(grouping=(1, 1, 1), division=F(1), name="a")
        assert first == second


class TestBeatPolicyJson:
    """A beat policy's dictionary form preserves its authored units."""

    @pytest.mark.parametrize(
        "policy",
        [
            BeatPolicy(
                grouping=(1, 2),
                beat_size=D(F(1, 3), TimeUnit.whole_notes),
                name="whole-note spelling",
            ),
            BeatPolicy(
                grouping=(2, 1),
                beat_size=D(F(1, 3), TimeUnit.quarters),
                name="quarters spelling",
            ),
            BeatPolicy(grouping=(3, 2), division=F(1, 3), name="division spelling"),
        ],
        ids=("whole-note", "quarters", "division"),
    )
    def test_policy_json_round_trip_preserves_full_scalar(
        self, policy: BeatPolicy
    ) -> None:
        payload = json.loads(json.dumps(policy.to_dict()))
        restored = BeatPolicy.from_dict(payload)
        assert restored == policy
        assert restored.to_dict() == payload
        assert payload["beat_size"]["number_type"] == "fraction"


class TestMeasureScalar:
    """The measure scalar's field set and map-derived arithmetic."""

    def test_constructs_with_no_arguments(self) -> None:
        measure = Measure()
        assert measure.id is None
        assert measure.count is None
        assert measure.qstamp is None
        assert measure.actual_length is None

    def test_field_set_is_exactly_the_standard_plus_volta(self) -> None:
        assert set(Measure.model_fields) == {
            "id",
            "count",
            "qstamp",
            "number",
            "name",
            "time_signature",
            "nominal_length",
            "actual_length",
            "start_repeat",
            "end_repeat",
            "next",
            "volta",
        }

    def test_is_frozen(self) -> None:
        with pytest.raises(pydantic.ValidationError):
            Measure().count = 5  # type: ignore[misc]

    def test_count_and_qstamp_are_prefix_sums_when_omitted(self) -> None:
        measure_map = MeasureMap(
            [
                Measure(actual_length=F(3)),
                Measure(actual_length=F(3)),
                Measure(actual_length=F(2)),
            ]
        )
        assert [measure.count for measure in measure_map] == [1, 2, 3]
        assert [measure.qstamp for measure in measure_map] == [F(0), F(3), F(6)]
        assert [measure.id for measure in measure_map] == ["1", "2", "3"]

    def test_disagreeing_count_warns_and_is_corrected(self) -> None:
        with pytest.warns(UserWarning, match="supplies count 5"):
            measure_map = MeasureMap(
                [
                    Measure(count=5, actual_length=F(3)),
                    Measure(actual_length=F(3)),
                ]
            )
        assert [measure.count for measure in measure_map] == [1, 2]

    def test_disagreeing_qstamp_warns_and_is_corrected(self) -> None:
        with pytest.warns(UserWarning, match="supplies qstamp 99"):
            measure_map = MeasureMap(
                [
                    Measure(actual_length=F(3)),
                    Measure(qstamp=F(99), actual_length=F(3)),
                ]
            )
        assert [measure.qstamp for measure in measure_map] == [F(0), F(3)]


class TestMeasureJson:
    """Every concrete measure class survives JSON with exact fractions."""

    @pytest.mark.parametrize(
        "measure_class",
        [
            RegularMeasure,
            IrregularMeasure,
            SplitRegularMeasure,
            SplitIrregularMeasure,
            MeasureConstituent,
            CadenzaMeasure,
        ],
    )
    def test_concrete_class_and_all_fields_round_trip(
        self, measure_class: type[Measure]
    ) -> None:
        kwargs = {
            "id": "m7",
            "count": 7,
            "qstamp": F(2, 3),
            "number": 5,
            "name": "5a",
            "time_signature": "7/9",
            "nominal_length": F(7, 3),
            "actual_length": F(5, 3),
            "start_repeat": True,
            "end_repeat": True,
            "next": ("m8", "m11"),
            "volta": 2,
        }
        if measure_class is MeasureConstituent:
            kwargs["offset_within_measure"] = F(1, 3)
        measure = measure_class(**kwargs)
        payload = json.loads(json.dumps(measure.to_dict()))
        restored = Measure.from_dict(payload)
        assert type(restored) is measure_class
        assert restored == measure
        assert restored.qstamp == F(2, 3)
        assert restored.nominal_length == F(7, 3)
        assert restored.actual_length == F(5, 3)
        if isinstance(restored, MeasureConstituent):
            assert restored.offset_within_measure == F(1, 3)
        assert restored.to_dict() == payload

    def test_unknown_class_tag_names_known_classes(self) -> None:
        with pytest.raises(
            ValueError,
            match=r"Unknown or missing Measure class 'UnknownMeasure'.*RegularMeasure",
        ):
            Measure.from_dict({"class": "UnknownMeasure"})

    def test_missing_class_tag_names_known_classes(self) -> None:
        payload = RegularMeasure(id="m1").to_dict()
        del payload["class"]
        with pytest.raises(
            ValueError, match=r"Unknown or missing Measure class None.*RegularMeasure"
        ):
            Measure.from_dict(payload)

    def test_undeclared_payload_key_is_rejected_by_name(self) -> None:
        payload = RegularMeasure(id="m1").to_dict()
        payload["offset_within_measure"] = number_to_json(F(1, 3))
        with pytest.raises(
            ValueError,
            match=(
                "Measure class 'RegularMeasure' does not declare the keys: "
                "offset_within_measure"
            ),
        ):
            Measure.from_dict(payload)

    def test_subclass_rejects_a_different_tag(self) -> None:
        with pytest.raises(
            ValueError, match="does not match receiving subclass 'RegularMeasure'"
        ):
            RegularMeasure.from_dict(IrregularMeasure().to_dict())


def test_rows_without_nominal_length_are_plain_measures() -> None:
    measure_map = MeasureMap.from_rows(
        [
            {"number": 0, "actual_length": 1},
            {"number": 1, "actual_length": 2},
        ]
    )
    assert [type(measure) for measure in measure_map] == [Measure, Measure]
    assert [measure.actual_length for measure in measure_map] == [F(1), F(2)]


def test_a_shared_number_is_never_read_as_a_split_measure() -> None:
    """Endings share a number ('16a', '16b'); only a stated offset splits a bar."""
    endings = MeasureMap.from_rows(
        [
            {"number": 15, "time_signature": "4/4"},
            {"number": 16, "name": "16a", "actual_length": 3, "volta": 1},
            {"number": 16, "name": "16b", "actual_length": 3, "volta": 2},
        ]
    )
    assert [type(measure) for measure in endings] == [
        RegularMeasure,
        IrregularMeasure,
        IrregularMeasure,
    ]
    zeros = MeasureMap.from_rows(
        [
            {"number": 0, "time_signature": "4/4", "actual_length": 1},
            {"number": 0, "actual_length": 3},
        ]
    )
    assert [type(measure) for measure in zeros] == [IrregularMeasure, IrregularMeasure]
    split = MeasureMap.from_rows(
        [
            {"number": 0, "time_signature": "4/4", "actual_length": 1},
            {"number": 0, "actual_length": 3, "offset_within_measure": 1},
        ]
    )
    assert [type(measure) for measure in split] == [
        IrregularMeasure,
        MeasureConstituent,
    ]
    assert split[1].offset_within_measure == F(1)


def test_count_keyed_anacrusis_row_without_count_is_position_one() -> None:
    expanded = MeasureMap.expand_rows(
        [{"time_signature": "4/4", "actual_length": 1}, {"count": 2}]
    )
    assert [(row["count"], row["number"]) for row in expanded] == [(1, 0), (2, 2)]


def test_nominal_length_contradicting_signature_is_refused() -> None:
    with pytest.raises(
        ValueError,
        match=r"row number 7.*'3/4'.*length 3.*nominal_length 2",
    ):
        MeasureMap.expand_rows(
            [
                {
                    "number": 7,
                    "time_signature": "3/4",
                    "nominal_length": 2,
                    "actual_length": 2,
                }
            ]
        )


def test_representations_name_what_they_hold() -> None:
    measure_map = MeasureMap.from_rows(
        [
            {"number": 1, "time_signature": "3/4"},
            {"number": 2},
            {"number": 3, "time_signature": "2/4"},
        ]
    )
    assert repr(measure_map) == (
        "MeasureMap(measures=3, actual_length=8, signatures=('3/4', '2/4'))"
    )
    assert repr(BeatPolicy.from_time_signature("3/4")) == "BeatPolicy(1+1+1 x 1, '3/4')"
    measure_repr = repr(measure_map[0])
    for fragment in (
        "number=1",
        "time_signature='3/4'",
        "qstamp=Fraction(0, 1)",
        "actual_length=Fraction(3, 1)",
    ):
        assert fragment in measure_repr


class TestRowIdentity:
    """A measure's id is its row ID, and next names successors by these IDs."""

    AUTHORED = [
        {
            "ID": "a",
            "count": 1,
            "qstamp": [0, 1],
            "number": 1,
            "name": "1",
            "time_signature": "3/4",
            "nominal_length": [3, 1],
            "actual_length": [3, 1],
            "start_repeat": False,
            "end_repeat": False,
            "next": ["b"],
        },
        {
            "ID": "b",
            "count": 2,
            "qstamp": [3, 1],
            "number": 2,
            "name": "2",
            "time_signature": "3/4",
            "nominal_length": [3, 1],
            "actual_length": [3, 1],
            "start_repeat": False,
            "end_repeat": False,
            "next": ["c"],
        },
        {
            "ID": "c",
            "count": 3,
            "qstamp": [6, 1],
            "number": 3,
            "name": "3",
            "time_signature": "3/4",
            "nominal_length": [3, 1],
            "actual_length": [3, 1],
            "start_repeat": False,
            "end_repeat": False,
        },
    ]

    def test_authored_ids_round_trip_byte_exact(self) -> None:
        measure_map = MeasureMap.from_rows(self.AUTHORED)
        assert [measure.id for measure in measure_map] == ["a", "b", "c"]
        assert [measure.next for measure in measure_map] == [("b",), ("c",), ()]
        assert json.dumps(measure_map.to_rows()) == json.dumps(self.AUTHORED)

    def test_counts_and_ids_in_next_build_equal_maps(self) -> None:
        rows = [
            {"count": 1, "time_signature": "4/4", "next": [2, 3]},
            {"count": 2, "end_repeat": True, "next": [1]},
            {"count": 3, "next": []},
        ]
        by_count = MeasureMap.from_rows(rows)
        by_id = MeasureMap.from_rows(
            [
                {"count": 1, "time_signature": "4/4", "next": ["2", "3"]},
                {"count": 2, "end_repeat": True, "next": ["1"]},
                {"count": 3, "next": []},
            ]
        )
        assert by_count == by_id
        assert [measure.next for measure in by_count] == [("2", "3"), ("1",), ()]

    def test_a_map_built_from_measures_equals_its_rows(self) -> None:
        measure_map = MeasureMap(
            [
                RegularMeasure(
                    number=n, time_signature="2/4", nominal_length=2, actual_length=2
                )
                for n in (1, 2, 3)
            ]
        )
        assert [measure.next for measure in measure_map] == [("2",), ("3",), ()]
        assert MeasureMap.from_rows(measure_map.to_rows()) == measure_map

    @pytest.mark.parametrize(
        ("rows", "message"),
        [
            (
                [{"count": 1, "time_signature": "4/4", "next": [3]}, {"count": 2}],
                "next 3 at count 1 lies beyond the last row",
            ),
            (
                [{"count": 1, "time_signature": "4/4", "next": [0]}, {"count": 2}],
                "next 0 at count 1 lies beyond the last row",
            ),
            (
                [{"count": 1, "time_signature": "4/4", "next": [-1]}, {"count": 2}],
                "next -1 at count 1 lies beyond the last row",
            ),
            (
                [{"count": 1, "time_signature": "4/4", "next": ["z"]}, {"count": 2}],
                "next 'z' at count 1 names no row ID",
            ),
            (
                [
                    {"ID": "x", "count": 1, "time_signature": "4/4"},
                    {"ID": "x", "count": 2},
                ],
                "ID 'x' is stated twice",
            ),
        ],
    )
    def test_unresolvable_references_are_refused(
        self, rows: list[dict[str, object]], message: str
    ) -> None:
        with pytest.raises(ValueError, match=message):
            MeasureMap.from_rows(rows)

    @pytest.mark.parametrize(
        "split_class", [SplitRegularMeasure, SplitIrregularMeasure]
    )
    def test_split_classes_have_no_row_form(self, split_class: type[Measure]) -> None:
        measure_map = MeasureMap(
            [
                RegularMeasure(number=1, nominal_length=4, actual_length=4),
                split_class(number=2, nominal_length=4, actual_length=4),
            ]
        )
        with pytest.raises(
            ValueError,
            match=(
                f"Measure '2' is a {split_class.__name__}, which the Measure Map "
                "row form cannot express"
            ),
        ):
            measure_map.to_rows()

    def test_a_measure_naming_an_unknown_successor_is_refused(self) -> None:
        with pytest.raises(ValueError, match="names successor 'z'"):
            MeasureMap([Measure(next=("z",)), Measure()])


class TestOneClassifier:
    """Rows are classified by Measure.from_values and nothing else."""

    @pytest.mark.parametrize(
        ("row", "expected"),
        [
            ({"number": 1, "actual_length": 2}, Measure),
            (
                {"number": 1, "time_signature": "cadenza", "actual_length": 7},
                CadenzaMeasure,
            ),
            (
                {
                    "number": 0,
                    "time_signature": "4/4",
                    "actual_length": 1,
                    "offset_within_measure": 3,
                },
                MeasureConstituent,
            ),
            ({"number": 1, "time_signature": "4/4"}, RegularMeasure),
            (
                {"number": 0, "time_signature": "4/4", "actual_length": 1},
                IrregularMeasure,
            ),
        ],
    )
    def test_each_class_follows_from_its_row(
        self, row: dict[str, object], expected: type[Measure]
    ) -> None:
        (measure,) = MeasureMap.from_rows([{"count": 1, **row}])
        assert type(measure) is expected

    def test_constituent_offset_is_written_and_read(self) -> None:
        constituent = MeasureMap.from_rows(
            [
                {
                    "count": 1,
                    "number": 0,
                    "time_signature": "4/4",
                    "actual_length": 1,
                    "offset_within_measure": [3, 1],
                }
            ]
        )
        irregular = MeasureMap.from_rows(
            [{"count": 1, "number": 0, "time_signature": "4/4", "actual_length": 1}]
        )
        assert constituent[0].offset_within_measure == F(3)
        assert constituent.to_rows()[0]["offset_within_measure"] == [3, 1]
        assert "offset_within_measure" not in irregular.to_rows()[0]
        assert constituent != irregular

    @pytest.mark.parametrize(
        ("row", "message"),
        [
            (
                {"number": 1, "actual_length": 2, "offset_within_measure": 1},
                "A Measure cannot lie at offset 1",
            ),
            (
                {
                    "number": 1,
                    "time_signature": "cadenza",
                    "actual_length": 7,
                    "offset_within_measure": 1,
                },
                "A CadenzaMeasure cannot lie at offset 1",
            ),
            (
                {"number": 1, "time_signature": "4/4", "offset_within_measure": -1},
                "offset_within_measure -1 at count 1 is negative",
            ),
        ],
    )
    def test_offsets_that_cannot_round_trip_are_refused(
        self, row: dict[str, object], message: str
    ) -> None:
        with pytest.raises(ValueError, match=message):
            MeasureMap.from_rows([{"count": 1, **row}])


class TestOneReader:
    """Row numbers are read by number_from_json and by nothing else."""

    def test_json_float_is_its_exact_binary_expansion(self) -> None:
        (measure,) = MeasureMap.from_rows(
            [{"count": 1, "number": 0, "nominal_length": 1, "actual_length": 0.1}]
        )
        assert measure.actual_length == F(0.1)
        assert measure.actual_length == F(3602879701896397, 36028797018963968)

    @pytest.mark.parametrize("value", ["1/2", F(1, 2)])
    def test_strings_and_python_fractions_are_refused(self, value: object) -> None:
        with pytest.raises((TypeError, ValueError), match="invalid JSON number"):
            MeasureMap.from_rows(
                [{"count": 1, "nominal_length": 1, "actual_length": value}]
            )


class TestRowRules:
    """Row-level rules the schema cannot express."""

    @pytest.mark.parametrize(
        ("rows", "message"),
        [
            (
                [{"count": 1, "time_signature": "4/4"}, {"count": 3}, {"count": 2}],
                "count 2 does not increase after count 3",
            ),
            (
                [{"count": 1, "time_signature": "4/4"}, {"count": 2}, {"count": 2}],
                "count 2 does not increase after count 2",
            ),
        ],
        ids=["backwards", "repeated"],
    )
    def test_a_count_that_does_not_increase_is_refused(
        self, rows: list[dict[str, object]], message: str
    ) -> None:
        with pytest.raises(ValueError, match=message):
            MeasureMap.from_rows(rows)

    def test_an_unnumbered_row_is_read_as_unnumbered(self) -> None:
        measure_map = MeasureMap.from_rows(
            [
                {"count": 1, "time_signature": "4/4", "number": None},
                {"count": 2, "number": 1},
                {"count": 3, "number": None, "name": "X1"},
            ]
        )
        assert [measure.number for measure in measure_map] == [None, 1, None]
        assert [measure.name for measure in measure_map] == [None, "1", "X1"]
        assert [measure.actual_length for measure in measure_map] == [4, 4, 4]

    def test_a_count_jump_expands_to_default_successors(self) -> None:
        measure_map = MeasureMap.from_rows(
            [{"count": 1, "time_signature": "4/4"}, {"count": 3, "end_repeat": True}]
        )
        assert [measure.count for measure in measure_map] == [1, 2, 3]
        assert [measure.qstamp for measure in measure_map] == [0, 4, 8]

    def test_volta_carries_no_constraint(self) -> None:
        rows = [
            {"count": 1, "time_signature": "4/4", "volta": 7},
            {"count": 2},
            {"count": 3, "volta": 7},
        ]
        measure_map = MeasureMap.from_rows(rows)
        assert [measure.volta for measure in measure_map] == [7, None, 7]
        assert MeasureMap.from_rows(measure_map.to_rows()) == measure_map

    def test_a_volta_keeps_the_form_its_row_states(self) -> None:
        stated = [1, [1], [1, 3], [3, 1]]
        rows = [
            {
                "count": count,
                "volta": volta,
                **({"time_signature": "4/4"} if count == 1 else {}),
            }
            for count, volta in enumerate(stated, start=1)
        ]
        measure_map = MeasureMap.from_rows(rows)
        assert [measure.volta for measure in measure_map] == [1, (1,), (1, 3), (3, 1)]
        for compress in (True, False):
            written = measure_map.to_rows(compress=compress)
            assert [row["volta"] for row in written] == stated
            assert [type(row["volta"]) for row in written] == [int, list, list, list]
            assert MeasureMap.from_rows(written) == measure_map
        assert [row["volta"] for row in MeasureMap.expand_rows(rows)] == stated
        assert [measure.volta for measure in measure_map.get_slice(4, 12)] == [
            (1,),
            (1, 3),
        ]

    @pytest.mark.parametrize("numbers", [[], [2, 2]], ids=repr)
    def test_a_volta_list_names_at_least_one_pass_each_once(
        self, numbers: list[int]
    ) -> None:
        with pytest.raises(ValueError) as raised:
            MeasureMap.from_rows(
                [{"count": 1, "time_signature": "4/4", "volta": numbers}]
            )
        assert (
            "a volta naming several passes holds at least one number, each once, "
            f"not {numbers!r}"
        ) in str(raised.value)

    def test_a_contradicting_qstamp_warns_and_is_corrected_in_both_lanes(self) -> None:
        with warnings.catch_warnings(record=True) as from_rows:
            warnings.simplefilter("always")
            measure_map = MeasureMap.from_rows(
                [{"count": 1, "time_signature": "4/4"}, {"count": 2, "qstamp": 5}]
            )
        with warnings.catch_warnings(record=True) as from_measures:
            warnings.simplefilter("always")
            MeasureMap(
                [Measure(actual_length=F(4)), Measure(qstamp=F(5), actual_length=F(4))]
            )
        expected = "Measure '2' supplies qstamp 5, but prefix-summing actual lengths computes 4"
        assert [str(caught.message) for caught in from_rows] == [expected]
        assert [str(caught.message) for caught in from_measures] == [expected]
        assert measure_map[1].qstamp == F(4)


@pytest.mark.parametrize("unit", ["seconds", "pixels"])
def test_a_measure_map_needs_a_unit_reaching_quarter_notes(unit: str) -> None:
    timeline = Timeline(length=F(8), unit=unit)
    with pytest.raises(ValueError) as refused:
        timeline.add_measure_map(
            MeasureMap.from_rows([{"count": 1, "time_signature": "4/4"}])
        )
    assert str(refused.value) == (
        f"Timeline unit '{unit}' does not reach the quarter notes a measure map is "
        "anchored on: give it a quarters, whole_notes or ticks timeline"
    )


# region Measure map slices

_NINE_EIGHT = {
    "time_signature": "9/8",
    "nominal_length": [9, 2],
    "actual_length": [9, 2],
    "start_repeat": False,
    "end_repeat": False,
}
SEVENTY_TWO_BARS = [
    {
        "count": 1,
        "qstamp": [0, 1],
        "number": 1,
        "name": "1",
        **_NINE_EIGHT,
        "next": ["2"],
    },
    {"count": 72, "qstamp": [639, 2], "number": 72, "name": "72", **_NINE_EIGHT},
]
"""72 bars of 9/8 (324 quarters), IDs ``str(count)``, as two compressed rows."""


def _bar_row(count: int, qstamp: list[int], bar: int, *, last: bool = False) -> dict:
    """A 9/8 row of a slice, written by hand: the bar keeps its ID, number, name."""
    row: dict = {"count": count, "qstamp": qstamp, "number": bar, "name": str(bar)}
    row.update(_NINE_EIGHT)
    if str(bar) != str(count):
        row = {"ID": str(bar), **row}
    if not last:
        row["next"] = [str(bar + 1)]
    return row


BARS_1_TO_6 = [_bar_row(1, [0, 1], 1), _bar_row(6, [45, 2], 6, last=True)]
BARS_7_TO_12 = [
    _bar_row(1, [0, 1], 7),
    _bar_row(2, [9, 2], 8),
    _bar_row(3, [9, 1], 9),
    _bar_row(4, [27, 2], 10),
    _bar_row(5, [18, 1], 11),
    _bar_row(6, [45, 2], 12, last=True),
]


SEVEN_BARS_WITH_REPEATS = [
    {"count": 1, "qstamp": [0, 1], "time_signature": "4/4", "next": ["2"]},
    {"count": 2, "qstamp": [4, 1], "start_repeat": True, "next": ["3"]},
    {"count": 3, "qstamp": [8, 1], "end_repeat": True, "next": ["2", "4"]},
    {"count": 4, "qstamp": [12, 1], "start_repeat": True, "next": ["5"]},
    {
        "count": 5,
        "qstamp": [16, 1],
        "volta": 1,
        "end_repeat": True,
        "next": ["4"],
    },
    {"count": 6, "qstamp": [20, 1], "volta": 2, "next": ["7"], "tempo": "Allegro"},
    {"count": 7, "qstamp": [24, 1]},
]
"""Seven 4/4 bars: a plain repeat (bars 2-3), a repeat with two voltas (bars
4-6) and an unknown row key."""


def _repeats() -> MeasureMap:
    return MeasureMap.from_rows(SEVEN_BARS_WITH_REPEATS, keep_unknown_keys=True)


def _four_four(
    bar: int,
    count: int,
    qstamp: int,
    *,
    actual: int = 4,
    start_repeat: bool = False,
    end_repeat: bool = False,
    next: list[str] | None = None,
    volta: int | None = None,
    offset: int | None = None,
    tempo: str | None = None,
) -> dict:
    """A 4/4 row of a slice of the seven bars, written by hand."""
    row: dict = {
        "ID": str(bar),
        "count": count,
        "qstamp": [qstamp, 1],
        "number": bar,
        "name": str(bar),
        "time_signature": "4/4",
        "nominal_length": [4, 1],
        "actual_length": [actual, 1],
        "start_repeat": start_repeat,
        "end_repeat": end_repeat,
    }
    if next is not None:
        row["next"] = next
    if volta is not None:
        row["volta"] = volta
    if offset is not None:
        row["offset_within_measure"] = [offset, 1]
    if tempo is not None:
        row["tempo"] = tempo
    return row


class TestMeasureMapSlice:
    """``MeasureMap.get_slice`` against rows written by hand (README "Measure map slices")."""

    def test_the_first_six_bars(self) -> None:
        bars = MeasureMap.from_rows(SEVENTY_TWO_BARS)

        assert bars.get_slice(0, 27).to_rows() == BARS_1_TO_6

    def test_bars_seven_to_twelve_keep_their_ids(self) -> None:
        bars = MeasureMap.from_rows(SEVENTY_TWO_BARS)

        assert bars.get_slice(27, 54).to_rows() == BARS_7_TO_12
        assert [measure.id for measure in bars.get_slice(27, 54)] == [
            "7",
            "8",
            "9",
            "10",
            "11",
            "12",
        ]

    def test_a_bar_cut_at_its_middle_is_a_constituent(self) -> None:
        part = MeasureMap.from_rows(SEVENTY_TWO_BARS).get_slice(F(9, 4), 27)

        first = part[0]
        assert part.total_actual_length == F(99, 4)
        assert type(first) is MeasureConstituent
        assert first.offset_within_measure == F(9, 4)
        assert first.actual_length == F(9, 4)
        assert part.to_rows()[0] == {
            "count": 1,
            "qstamp": [0, 1],
            "number": 1,
            "name": "1",
            "time_signature": "9/8",
            "nominal_length": [9, 2],
            "actual_length": [9, 4],
            "start_repeat": False,
            "end_repeat": False,
            "next": ["2"],
            "offset_within_measure": [9, 4],
        }
        assert part.to_rows()[-1]["qstamp"] == [81, 4]
        assert part.to_rows()[-1]["count"] == 6

    def test_a_slice_is_a_new_minted_unnamed_map(self) -> None:
        whole = MeasureMap.from_rows(SEVENTY_TWO_BARS, id="whole")
        part = whole.get_slice(0, 27)

        assert (part.name, part.meta) == (None, {})
        assert part.id.startswith("measure_map_")
        assert part.id != whole.id

    @pytest.mark.parametrize(
        ("start", "end", "message"),
        [
            (27, 27, "A measure map slice must start before it ends, not at 27 and 27"),
            (
                0,
                325,
                "The slice [0, 325) leaves the measure map, which spans [0, 324]",
            ),
            (-1, 4, "The slice [-1, 4) leaves the measure map, which spans [0, 324]"),
        ],
    )
    def test_a_range_outside_the_map_is_refused(
        self, start: int, end: int, message: str
    ) -> None:
        bars = MeasureMap.from_rows(SEVENTY_TWO_BARS)

        with pytest.raises(ValueError) as refused:
            bars.get_slice(start, end)
        assert str(refused.value) == message

    def test_an_abstract_map_is_refused(self) -> None:
        abstract = MeasureMap([Measure(actual_length=F(4)), Measure()])

        with pytest.raises(ValueError) as refused:
            abstract.get_slice(0, 2)
        assert str(refused.value) == (
            "Cannot slice an abstract MeasureMap: every measure must state its "
            "qstamp and actual_length"
        )

    def test_the_source_map_is_unchanged(self) -> None:
        bars = MeasureMap.from_rows(SEVENTY_TWO_BARS)

        bars.get_slice(F(9, 4), 27)
        bars.get_slice(27, 54)

        assert bars == MeasureMap.from_rows(SEVENTY_TWO_BARS)
        assert bars.to_rows() == SEVENTY_TWO_BARS

    def test_a_slice_cut_at_both_ends_across_the_repeats(self) -> None:
        part = _repeats().get_slice(6, 22)

        assert part.to_rows() == [
            _four_four(2, 1, 0, actual=2, start_repeat=True, next=["3"], offset=2),
            _four_four(3, 2, 2, end_repeat=True, next=["2", "4"]),
            _four_four(4, 3, 6, start_repeat=True, next=["5"]),
            _four_four(5, 4, 10, end_repeat=True, next=["4"], volta=1),
            _four_four(6, 5, 14, actual=2, volta=2, tempo="Allegro"),
        ]
        assert [type(measure) for measure in part] == [
            MeasureConstituent,
            RegularMeasure,
            RegularMeasure,
            RegularMeasure,
            IrregularMeasure,
        ]

    def test_a_backward_successor_before_the_slice_is_dropped(self) -> None:
        part = _repeats().get_slice(10, 22)

        assert part.to_rows() == [
            _four_four(3, 1, 0, actual=2, end_repeat=True, next=["4"], offset=2),
            _four_four(4, 2, 2, start_repeat=True, next=["5"]),
            _four_four(5, 3, 6, end_repeat=True, next=["4"], volta=1),
            _four_four(6, 4, 10, actual=2, volta=2, tempo="Allegro"),
        ]

    def test_a_measure_whose_only_successor_is_outside_keeps_none(self) -> None:
        part = _repeats().get_slice(16, 22)

        assert part.to_rows() == [
            _four_four(5, 1, 0, end_repeat=True, next=[], volta=1),
            _four_four(6, 2, 4, actual=2, volta=2, tempo="Allegro"),
        ]

    def test_a_constituent_cut_again_sums_its_offsets(self) -> None:
        part = _repeats().get_slice(6, 22).get_slice(1, 6)

        assert part.to_rows() == [
            _four_four(2, 1, 0, actual=1, start_repeat=True, next=["3"], offset=3),
            _four_four(3, 2, 1, end_repeat=True, next=["2"]),
        ]
        assert type(part[0]) is MeasureConstituent


# endregion
