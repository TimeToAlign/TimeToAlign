"""Ms3Loader: companion discovery, empty note cells, pitch names, measures it cannot read.

Validation logic: ``tests/loader/score/README.md``, "MS3 facet discovery",
"MS3 empty note cells", "MS3 pitch names", "MS3 measures without a count or a
length", "A short first measure is an anacrusis" and "MS3 files that hold no
table".
"""

from __future__ import annotations

import json
import warnings
from fractions import Fraction
from pathlib import Path

import pytest

from tests.helpers import steps
from timetoalign.core import (
    IrregularMeasure,
    MeasureConstituent,
    RegularMeasure,
    SpecificPitch,
    TimeUnit,
)
from timetoalign.loader.score.ms3 import Ms3Loader
from timetoalign.maps import FloatingMeasureMap
from timetoalign.timelines import MeasureMap

MEASURES = (
    "mc\tmn\tquarterbeats\tact_dur\ttimesig\n"
    "1\t1\t0\t1\t4/4\n"
    "2\t2\t4\t1\t4/4\n"
    "3\t3\t8\t1\t4/4\n"
)
NOTES = (
    "mc\tmn\tquarterbeats\tduration_qb\tduration\tmidi\tname\toctave\n"
    "3\t3\t9\t1.0\t1/4\t60\tC4\t4\n"
)
# The last label's duration_qb is empty: its span can only come from the
# measures facet.
HARMONIES = (
    "mc\tmn\tquarterbeats\tduration_qb\tlabel\n" "1\t1\t0\t6.0\tI\n" "2\t2\t6\t\tV\n"
)
FACETS = {"notes": NOTES, "measures": MEASURES, "harmonies": HARMONIES}


def _write_piece(root: Path, layout: str, piece: str = "p") -> dict[str, Path]:
    """Write the piece's three facets in *layout* and return their paths."""
    paths = {}
    for facet, text in FACETS.items():
        directory = root / facet if layout == "dcml" else root
        directory.mkdir(parents=True, exist_ok=True)
        paths[facet] = directory / f"{piece}.{facet}.tsv"
        paths[facet].write_text(text, encoding="utf-8")
    return paths


def _load(path: Path, **kwargs) -> Ms3Loader:
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        return Ms3Loader.from_file(path, **kwargs)


def _spans(loader: Ms3Loader) -> list[Fraction]:
    durations = loader.store.annotations.table.column("duration").to_pylist()
    return [Fraction(d["numerator"], d["denominator"]) for d in durations]


def test_each_facet_locates_its_rows(tmp_path):
    paths = _write_piece(tmp_path, "flat")

    loader = _load(paths["notes"], auto_discover=True)

    source_of = {parse.id: parse.source for parse in loader.parses}
    store = loader.store
    for table, facet, expected in (
        (
            store.measures.table,
            "measures",
            [steps("row=0, key=1"), steps("row=1, key=2"), steps("row=2, key=3")],
        ),
        (store.notes.table, "notes", [steps("row=0")]),
        (store.annotations.table, "harmonies", [steps("row=0"), steps("row=1")]),
    ):
        assert table.column("locator").to_pylist() == expected
        named = {
            source_of[parse_id] for parse_id in table.column("parse_id").to_pylist()
        }
        assert named == {paths[facet].resolve().as_posix()}


@pytest.mark.parametrize("layout", ["flat", "dcml"])
def test_notes_file_discovers_every_present_facet(tmp_path, layout):
    paths = _write_piece(tmp_path, layout)

    loader = _load(paths["notes"], auto_discover=True)
    timeline = loader.create_timeline()

    assert loader.sources == [
        paths["notes"].resolve(),
        paths["measures"].resolve(),
        paths["harmonies"].resolve(),
    ]
    assert isinstance(timeline.length.value, Fraction)
    assert timeline.length.value == Fraction(12)
    assert len(timeline.measure_map) == 3
    assert len(loader.store.notes) == 1
    assert _spans(loader) == [Fraction(6), Fraction(6)]


def test_measures_file_discovers_notes_and_harmonies_in_dcml_layout(tmp_path):
    paths = _write_piece(tmp_path, "dcml")

    loader = _load(paths["measures"], auto_discover=True)

    assert loader.sources == [
        paths["measures"].resolve(),
        paths["notes"].resolve(),
        paths["harmonies"].resolve(),
    ]
    assert len(loader.store.notes) == 1
    assert len(loader.store.annotations) == 2


@pytest.mark.parametrize("layout", ["flat", "dcml"])
def test_folded_and_unfolded_files_are_never_mixed(tmp_path, layout):
    folded = _write_piece(tmp_path, layout)
    unfolded = _write_piece(tmp_path, layout, piece="p_unfolded")

    assert Ms3Loader._discover_companions(folded["notes"]) == [
        folded["measures"].resolve(),
        folded["harmonies"].resolve(),
    ]
    assert Ms3Loader._discover_companions(unfolded["notes"]) == [
        unfolded["measures"].resolve(),
        unfolded["harmonies"].resolve(),
    ]


def test_a_facet_beside_the_source_is_taken_before_its_facet_directory(tmp_path):
    paths = _write_piece(tmp_path, "dcml")
    beside = paths["notes"].parent / "p.measures.tsv"
    beside.write_text(MEASURES, encoding="utf-8")

    assert Ms3Loader._discover_companions(paths["notes"]) == [
        beside.resolve(),
        paths["harmonies"].resolve(),
    ]


def test_no_companion_warns_naming_every_path_looked_at(tmp_path):
    notes = tmp_path / "notes" / "p.notes.tsv"
    notes.parent.mkdir()
    notes.write_text(NOTES, encoding="utf-8")

    with pytest.warns(UserWarning) as record:
        loader = Ms3Loader.from_file(notes, auto_discover=True)

    assert len(record) == 1
    message = str(record[0].message)
    assert message.startswith(
        f"auto_discover found no companion facet file for '{notes.resolve()}': "
        "none of these files exists: "
    )
    for facet in ("measures", "chords", "harmonies"):
        assert str(notes.parent / f"p.{facet}.tsv") in message
        assert str(tmp_path / facet / f"p.{facet}.tsv") in message
    assert message.endswith("It is loaded alone.")
    assert loader.sources == [notes.resolve()]
    assert len(loader.store.notes) == 1


def test_a_file_naming_no_facet_warns_that_it_states_none(tmp_path):
    notes = tmp_path / "p.tsv"
    notes.write_text(NOTES, encoding="utf-8")

    with pytest.warns(UserWarning, match="its file name states no facet") as record:
        Ms3Loader.from_file(notes, auto_discover=True)

    assert len(record) == 1


def test_without_auto_discover_nothing_is_looked_for(tmp_path):
    paths = _write_piece(tmp_path, "dcml")

    loader = _load(paths["notes"])

    assert loader.sources == [paths["notes"].resolve()]


# Four notes with the four tie cells (empty, 0, 1, -1), then a spelling
# without an octave.
TIED_NOTES = (
    "mc\tmn\tquarterbeats\tduration_qb\tduration\ttied\tmidi\tname\toctave\n"
    "1\t1\t0\t1.0\t1/4\t\t62\tD4\t4\n"
    "1\t1\t1\t1.0\t1/4\t0\t64\tE4\t4\n"
    "1\t1\t2\t1.0\t1/4\t1\t65\tF4\t4\n"
    "1\t1\t3\t1.0\t1/4\t-1\t65\tF4\t4\n"
    "2\t2\t4\t1.0\t1/4\t\t60\tC\t\n"
)


def _tied_notes(tmp_path: Path):
    path = tmp_path / "p.notes.tsv"
    path.write_text(TIED_NOTES, encoding="utf-8")
    return _load(path).store.notes.table


def test_an_empty_tie_cell_is_no_tie_and_every_value_is_kept(tmp_path):
    table = _tied_notes(tmp_path)

    assert table.column("tied").to_pylist() == [None, 0, 1, -1, None]


def test_an_empty_octave_states_no_specific_pitch(tmp_path):
    table = _tied_notes(tmp_path)

    assert table.column("octave").to_pylist() == [4, 4, 4, 4, None]
    assert table.column("midi").to_pylist() == [62, 64, 65, 65, 60]
    assert table.column("specific_pitch").to_pylist() == [
        {"fifths": 2, "octave": 4},
        {"fifths": 4, "octave": 4},
        {"fifths": -1, "octave": 4},
        {"fifths": -1, "octave": 4},
        None,
    ]


# ASCII accidentals, a negative octave, a double sharp, an empty name cell.
NAMED_NOTES = (
    "mc\tmn\tquarterbeats\tduration_qb\tduration\tmidi\tname\toctave\n"
    "1\t1\t0\t1.0\t1/4\t58\tBb3\t3\n"
    "1\t1\t1\t1.0\t1/4\t66\tF#4\t4\n"
    "1\t1\t2\t1.0\t1/4\t0\tC-1\t-1\n"
    "1\t1\t3\t1.0\t1/4\t67\tF##4\t4\n"
    "2\t2\t4\t1.0\t1/4\t60\t\t4\n"
)


def test_names_are_spelled_with_sharp_and_flat_signs_and_an_empty_one_is_null(
    tmp_path,
):
    path = tmp_path / "p.notes.tsv"
    path.write_text(NAMED_NOTES, encoding="utf-8")
    table = _load(path).store.notes.table

    assert table.column("name").to_pylist() == ["B♭3", "F♯4", "C-1", "F♯♯4", None]
    assert table.column("midi").to_pylist() == [58, 66, 0, 67, 60]
    pitches = [
        None if row is None else SpecificPitch.from_row(row)
        for row in table.column("specific_pitch").to_pylist()
    ]
    # Line of fifths: B♭ = 5 - 7, F♯ = -1 + 7, C = 0, F♯♯ = -1 + 14.
    assert [None if p is None else (p.fifths, p.octave) for p in pitches] == [
        (-2, 3),
        (6, 4),
        (0, -1),
        (13, 4),
        None,
    ]


# Three 4/4 measures; each refusal case removes one cell (see "MS3 measures
# without a count or a length").
def _measures(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "p.measures.tsv"
    path.write_text(text, encoding="utf-8")
    return path


def _measure_map(path: Path) -> list[tuple[int, Fraction]]:
    timeline = _load(path).create_timeline()
    return [(m.count, m.actual_length) for m in timeline.measure_map]


def test_a_complete_measures_table_loads_its_counts_and_lengths(tmp_path):
    measures = _measure_map(_measures(tmp_path, MEASURES))

    assert measures == [(1, Fraction(4)), (2, Fraction(4)), (3, Fraction(4))]
    assert all(type(length) is Fraction for _, length in measures)


def test_duration_qb_alone_states_the_length(tmp_path):
    text = (
        "mc\tmn\tquarterbeats\tact_dur\tduration_qb\ttimesig\n"
        "1\t1\t0\t1\t4.0\t4/4\n"
        "2\t2\t4\t\t3.0\t4/4\n"
        "3\t3\t7\t1\t4.0\t4/4\n"
    )

    measures = _measure_map(_measures(tmp_path, text))

    assert measures == [(1, Fraction(4)), (2, Fraction(3)), (3, Fraction(4))]
    assert type(measures[1][1]) is Fraction


def test_a_row_without_mn_is_unnumbered(tmp_path):
    text = MEASURES.replace("2\t2\t4\t1\t4/4\n", "2\t\t4\t1\t4/4\n")

    timeline = _load(_measures(tmp_path, text)).create_timeline()

    assert [(m.number, m.name) for m in timeline.measure_map] == [
        (1, "1"),
        (None, None),
        (3, "3"),
    ]


def _upbeat_table(first_row: str) -> str:
    """A quarter upbeat in 4/4, then two whole bars at 1 and 5, numbered on from it."""
    first = int(first_row.split("\t")[1] or 0)
    return (
        "mc\tmn\tquarterbeats\tact_dur\tmc_offset\ttimesig\n"
        + first_row
        + f"2\t{first + 1}\t1\t1\t\t4/4\n"
        + f"3\t{first + 2}\t5\t1\t\t4/4\n"
    )


@pytest.mark.parametrize(
    ("first_row", "kind", "number", "name", "offset", "readings"),
    [
        ("1\t0\t0\t1/4\t\t4/4\n", IrregularMeasure, 0, "0", None, [0.75, 1, 2, 3]),
        ("1\t\t0\t1/4\t\t4/4\n", IrregularMeasure, None, None, None, [0.75, 1, 2, 3]),
        ("1\t0\t0\t1/4\t1/2\t4/4\n", MeasureConstituent, 0, "0", 2, [0.666, 1, 2, 3]),
        ("1\t1\t0\t1/4\t\t4/4\n", IrregularMeasure, 1, "1", None, [0.75, 1, 2, 3]),
        ("1\t0\t0\t1/4\t0\t4/4\n", IrregularMeasure, 0, "0", 0, [1, 2, 3, 4]),
    ],
    ids=["numbered-0", "unnumbered", "stated-offset", "numbered-1", "stated-offset-0"],
)
def test_a_short_first_measure_keeps_the_offset_its_table_states(
    tmp_path, first_row, kind, number, name, offset, readings
):
    path = _measures(tmp_path, _upbeat_table(first_row))

    with warnings.catch_warnings():
        warnings.simplefilter("error")
        timeline = _load(path).create_timeline()

    measure_map = timeline.measure_map
    first = measure_map[0]
    assert (type(first), first.number, first.name) == (kind, number, name)
    assert measure_map.stated_offset("1") == offset
    floating = timeline.get_conversion_map(TimeUnit.floating_measures)
    assert [floating(x) for x in (0, 1, 5, 9)] == readings
    assert len(floating.doubts) == (1 if offset is None else 0)


@pytest.mark.parametrize("first_offset", ["0", ""], ids=["stated-0", "absent"])
def test_a_split_first_bar_is_no_anacrusis(tmp_path, first_offset):
    text = (
        "mc\tmn\tquarterbeats\tact_dur\tmc_offset\ttimesig\n"
        f"1\t1\t0\t1/2\t{first_offset}\t4/4\n"
        "2\t1\t2\t1/2\t1/2\t4/4\n"
        "3\t2\t4\t1\t\t4/4\n"
    )

    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        measure_map = _load(_measures(tmp_path, text)).create_timeline().measure_map
        floating = FloatingMeasureMap(measure_map)
        readings = [floating(x) for x in (0, 2, 4)]

    assert [
        (type(m), m.number, getattr(m, "offset_within_measure", Fraction(0)))
        for m in measure_map
    ] == [
        (IrregularMeasure, 1, 0),
        (MeasureConstituent, 1, 2),
        (RegularMeasure, 2, 0),
    ]
    assert readings == [1.0, 1.5, 2.0]
    assert [str(w.message) for w in caught] == []


def test_only_the_first_measure_is_an_anacrusis(tmp_path):
    text = (
        "mc\tmn\tquarterbeats\tact_dur\ttimesig\n"
        "1\t1\t0\t1\t4/4\n"
        "2\t\t4\t1/4\t4/4\n"
    )

    second = _load(_measures(tmp_path, text)).create_timeline().measure_map[1]

    assert type(second) is IrregularMeasure
    assert second.number is None


def test_a_row_without_mc_is_refused(tmp_path):
    text = MEASURES.replace("2\t2\t4\t1\t4/4\n", "\t2\t4\t1\t4/4\n")

    with pytest.raises(ValueError) as raised:
        _load(_measures(tmp_path, text))

    assert (
        str(raised.value) == "The measures table 'p.measures.tsv' states no mc in row 2"
    )


NO_LENGTH = (
    "The measures table 'p.measures.tsv' states no length of mc 2 (row 2): "
    "neither act_dur nor duration_qb holds a value"
)


@pytest.mark.parametrize(
    "text",
    [
        MEASURES.replace("2\t2\t4\t1\t4/4\n", "2\t2\t4\t\t4/4\n"),
        (
            "mc\tmn\tquarterbeats\tact_dur\tduration_qb\ttimesig\n"
            "1\t1\t0\t1\t4.0\t4/4\n"
            "2\t2\t4\t\t\t4/4\n"
            "3\t3\t8\t1\t4.0\t4/4\n"
        ),
    ],
    ids=["no_duration_qb_column", "both_cells_empty"],
)
def test_a_row_without_a_length_is_refused(tmp_path, text):
    with pytest.raises(ValueError) as raised:
        _load(_measures(tmp_path, text))

    assert str(raised.value) == NO_LENGTH


def test_a_length_that_cannot_be_read_is_refused(tmp_path):
    text = (
        "mc\tmn\tquarterbeats\tact_dur\tduration_qb\ttimesig\n"
        "1\t1\t0\t1\t4.0\t4/4\n"
        "2\t2\t4\t\tfour\t4/4\n"
        "3\t3\t8\t1\t4.0\t4/4\n"
    )

    with pytest.raises(ValueError) as raised:
        _load(_measures(tmp_path, text))

    assert str(raised.value) == (
        "The measures table 'p.measures.tsv' states no readable length of mc 2 "
        "(row 2)"
    )


def _holds_no_table(path: Path) -> str:
    return (
        f"Ms3Loader cannot read '{path}': the file holds no table (an ms3 TSV file "
        "states its columns in its first line)."
    )


@pytest.mark.parametrize(
    "name",
    ["p.notes.tsv", "p.chords.tsv", "p.harmonies.tsv", "p.tsv", "p.measures.tsv"],
)
def test_an_empty_file_is_refused_naming_it(tmp_path, name):
    path = tmp_path / name
    path.write_bytes(b"")
    with pytest.raises(ValueError) as excinfo:
        Ms3Loader.from_file(path)
    assert str(excinfo.value) == _holds_no_table(path)


@pytest.mark.parametrize("auto_discover", [True, False])
def test_an_empty_measures_companion_is_passed_over_as_a_missing_one(
    tmp_path, auto_discover
):
    alone = tmp_path / "alone" / "p.harmonies.tsv"
    beside_empty = tmp_path / "beside_empty" / "p.harmonies.tsv"
    for harmonies in (alone, beside_empty):
        harmonies.parent.mkdir()
        harmonies.write_text(HARMONIES, encoding="utf-8")
    (beside_empty.parent / "p.measures.tsv").write_bytes(b"")

    with warnings.catch_warnings():
        # Loaded alone with auto_discover, the file warns that no companion exists.
        warnings.simplefilter("ignore")
        expected = Ms3Loader.from_file(alone, auto_discover=auto_discover)
    loaded = _load(beside_empty, auto_discover=auto_discover)

    # The two files are two parses; every other column is equal.
    table = loaded.store.annotations.table.drop_columns(["parse_id"])
    assert table.equals(expected.store.annotations.table.drop_columns(["parse_id"]))
    assert table.column("duration").to_pylist() == [
        {"value": 6.0, "numerator": 6, "denominator": 1},
        None,
    ]


@pytest.mark.parametrize(
    ("first_offset", "stated", "written", "counts", "readings"),
    [
        ("3/4", [3, 0, 0, 0], [3, 1], [1, 2, 4], [0.75, 1, 2, 3]),
        ("0", [0, 0, 0, 0], [0, 1], [1, 4], [1, 2, 3, 4]),
        ("", [None, 0, 0, 0], None, [1, 2, 4], [0.75, 1, 2, 3]),
    ],
    ids=["upbeat-stating-its-offset", "stated-0", "absent"],
)
def test_a_stated_offset_survives_the_rows(
    tmp_path, first_offset, stated, written, counts, readings
):
    text = (
        "mc\tmn\tquarterbeats\tact_dur\tmc_offset\ttimesig\n"
        f"1\t0\t0\t1/4\t{first_offset}\t4/4\n"
        "2\t1\t1\t1\t0\t4/4\n"
        "3\t2\t5\t1\t0\t4/4\n"
        "4\t3\t9\t1\t0\t4/4\n"
    )
    measure_map = _load(_measures(tmp_path, text)).create_timeline().measure_map
    ids = ("1", "2", "3", "4")
    assert [measure_map.stated_offset(i) for i in ids] == stated

    rows = measure_map.to_rows()
    first_row = {
        "count": 1,
        "qstamp": [0, 1],
        "number": 0,
        "name": "0",
        "time_signature": "4/4",
        "nominal_length": [4, 1],
        "actual_length": [1, 1],
        "start_repeat": False,
        "end_repeat": False,
        "next": ["2"],
        **({} if written is None else {"offset_within_measure": written}),
    }

    def bar(count: int, qstamp: int) -> dict[str, object]:
        return {
            "count": count,
            "qstamp": [qstamp, 1],
            "number": count - 1,
            "name": str(count - 1),
            "time_signature": "4/4",
            "nominal_length": [4, 1],
            "actual_length": [4, 1],
            "start_repeat": False,
            "end_repeat": False,
            **({"next": [str(count + 1)]} if count < 4 else {}),
            "offset_within_measure": [0, 1],
        }

    bars = {2: bar(2, 1), 3: bar(3, 5), 4: bar(4, 9)}
    assert rows == [first_row, *(bars[count] for count in counts[1:])]

    with warnings.catch_warnings():
        warnings.simplefilter("error")
        read_back = MeasureMap.from_rows(json.loads(json.dumps(rows)))
    assert [read_back.stated_offset(i) for i in ids] == stated
    assert read_back == measure_map
    assert read_back.to_rows() == rows
    floating = FloatingMeasureMap(read_back)
    assert [floating(x) for x in (0, 1, 5, 9)] == readings


def test_a_first_measure_stating_0_differs_from_one_stating_none(tmp_path):
    def loaded(first_offset: str) -> MeasureMap:
        text = (
            "mc\tmn\tquarterbeats\tact_dur\tmc_offset\ttimesig\n"
            f"1\t0\t0\t1/4\t{first_offset}\t4/4\n"
            "2\t1\t1\t1\t0\t4/4\n"
        )
        path = tmp_path / ("stated" if first_offset else "absent") / "p.measures.tsv"
        path.parent.mkdir()
        path.write_text(text, encoding="utf-8")
        return _load(path).create_timeline().measure_map

    stating, absent = loaded("0"), loaded("")
    assert stating != absent
    assert MeasureMap.from_rows(stating.to_rows()) != MeasureMap.from_rows(
        absent.to_rows()
    )
