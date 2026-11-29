"""Tests for AudiverisLoader.

The validation logic is documented in ``tests/loader/score/README.md``
("AudiverisLoader"). The specimen is the Audiveris book of Chaminade's
Sérénade op. 29 (``ensure_data("audiveris")``) with the MusicXML file
Audiveris exported from it as the oracle; the rules are met one by one in
small books the tests write. Every expected value is read from the files by
hand.
"""

from __future__ import annotations

import logging
import zipfile
from collections import Counter, defaultdict
from fractions import Fraction
from pathlib import Path
from typing import Any

import pytest

from tests.helpers import steps_text
from timetoalign.core import BoundingBox, TimeUnit
from timetoalign.loader.score import AudiverisLoader
from timetoalign.testdata import ensure_data

BOOK = ensure_data("audiveris") / "IMSLP226462.omr"
EXPORT = ensure_data("audiveris") / "IMSLP226462.xml"
LOGGER = "timetoalign.loader.score.audiveris"

#: The unplaced head chords of the specimen: in no voice of their measure.
UNPLACED = [
    *(
        f"Audiveris sheet 6, system 1, stack 2, head chord {c}"
        for c in (7187, 7255, 7264, 7268)
    ),
    *(
        f"Audiveris sheet 7, system 5, stack 23, head chord {c}"
        for c in (10374, 10375, 10436, 10442, 10446, 10450)
    ),
]

#: Every stack whose recognised duration is not 3 quarters: mc and its length.
RECOGNISED = {
    4: Fraction(4),
    6: Fraction(7, 2),
    17: Fraction(10, 3),
    39: Fraction(13, 6),
    53: Fraction(17, 6),
    56: Fraction(9, 2),
    70: Fraction(4),
    71: Fraction(7, 2),
    73: Fraction(7, 2),
    77: Fraction(7, 2),
    86: Fraction(9, 2),
    88: Fraction(7, 2),
    90: Fraction(4),
    92: Fraction(4),
    94: Fraction(7, 2),
    95: Fraction(17, 6),
    101: Fraction(9, 2),
    105: Fraction(2),
    107: Fraction(4),
    110: Fraction(2),
    111: Fraction(1),
}


def _number(cell: dict[str, Any] | None) -> Fraction | None:
    return None if cell is None else Fraction(cell["numerator"], cell["denominator"])


@pytest.fixture(scope="module")
def specimen() -> AudiverisLoader:
    return AudiverisLoader.from_file(BOOK)


@pytest.fixture(scope="module")
def notes(specimen: AudiverisLoader) -> list[dict[str, Any]]:
    return specimen.store.notes.table.to_pylist()


@pytest.fixture(scope="module")
def measures(specimen: AudiverisLoader) -> list[dict[str, Any]]:
    return specimen.store.measures.table.to_pylist()


# region The specimen


class TestSpecimenMeasures:
    def test_stacks_per_sheet_and_system(self, measures: list[dict[str, Any]]) -> None:
        per_sheet = Counter(row["sheet"] for row in measures)
        assert per_sheet == {3: 20, 4: 20, 5: 22, 6: 22, 7: 27}
        systems = {
            sheet: len({r["system"] for r in measures if r["sheet"] == sheet})
            for sheet in per_sheet
        }
        assert systems == {3: 4, 4: 5, 5: 5, 6: 5, 7: 5}

    def test_counts_and_ids(self, measures: list[dict[str, Any]]) -> None:
        assert [row["mc"] for row in measures] == list(range(1, 112))
        assert [row["mn"] for row in measures] == [str(mc) for mc in range(1, 112)]
        first_of_sheet_4 = next(row for row in measures if row["sheet"] == 4)
        assert (first_of_sheet_4["mc"], first_of_sheet_4["mn"]) == (21, "21")

    def test_nominal_layout(self, measures: list[dict[str, Any]]) -> None:
        assert [_number(row["start"]) for row in measures] == [
            3 * k for k in range(111)
        ]
        assert {_number(row["duration"]) for row in measures} == {Fraction(3)}
        assert {(row["nominal_length"], row["actual_length"]) for row in measures} == {
            (3.0, 3.0)
        }
        assert {
            (row["timesig"], row["timesig_num"], row["timesig_den"]) for row in measures
        } == {("3/4", 3, 4)}

    def test_recognised_lengths(self, measures: list[dict[str, Any]]) -> None:
        differing = {
            row["mc"]: _number(row["recognized_length"])
            for row in measures
            if _number(row["recognized_length"]) != 3
        }
        assert differing == RECOGNISED
        assert len(differing) == 21

    def test_raw_stack_columns(self, measures: list[dict[str, Any]]) -> None:
        row = measures[3]
        assert (row["sheet"], row["system"], row["left"], row["right"]) == (
            3,
            1,
            2133,
            2504,
        )
        assert row["locator"] == [
            {"name": "sheet", "value": "3"},
            {"name": "system", "value": "1"},
            {"name": "stack", "value": "4"},
        ]
        assert {(r["start_repeat"], r["end_repeat"]) for r in measures} == {
            (False, False)
        }

    def test_expected_excess_special(self, measures: list[dict[str, Any]]) -> None:
        assert {_number(r["expected_length"]) for r in measures} == {Fraction(3)}
        assert {
            r["mc"]: _number(r["excess_length"])
            for r in measures
            if r["excess_length"] is not None
        } == {
            4: 1,
            6: Fraction(1, 2),
            17: Fraction(1, 3),
            56: Fraction(3, 2),
            70: 1,
            71: Fraction(1, 2),
            73: Fraction(1, 2),
            77: Fraction(1, 2),
            86: Fraction(3, 2),
            88: Fraction(1, 2),
            90: 1,
            92: 1,
            94: Fraction(1, 2),
            101: Fraction(3, 2),
            107: 1,
        }
        assert {r["special"] for r in measures} == {None}

    def test_timeline(self, specimen: AudiverisLoader) -> None:
        timeline = specimen.create_timeline()
        assert timeline.length.value == 333
        assert timeline.is_locked
        assert len(timeline.measure_map) == 111


class TestSpecimenNotes:
    def test_count(self, notes: list[dict[str, Any]]) -> None:
        assert len(notes) == 1193
        assert {row["temporal_type"] for row in notes} == {"instant"}
        assert {row["duration"] for row in notes} == {None}

    def test_measures_5_and_6_treble(self, notes: list[dict[str, Any]]) -> None:
        top = [
            (row["mc"], row["name"], _number(row["start"]))
            for row in notes
            if row["mc"] in (5, 6) and row["staff"] == 1 and row["voice"] == 1
        ]
        assert top == [
            (5, "F♯4", 12),
            (5, "A4", 13),
            (6, "G4", 15),
            (6, "A4", Fraction(31, 2)),
        ]
        b4 = [
            row
            for row in notes
            if row["mc"] == 6 and row["name"] == "B4" and row["staff"] == 1
        ]
        assert [(_number(row["start"]), row["voice"]) for row in b4] == [
            (16, 2),
            (Fraction(35, 2), 3),
        ]

    def test_onset_beyond_the_nominal_length_kept(
        self, notes: list[dict[str, Any]]
    ) -> None:
        late = [
            (row["name"], _number(row["mc_onset"]), _number(row["start"]))
            for row in notes
            if row["mc"] == 4 and _number(row["mc_onset"]) >= 3
        ]
        assert late == [("F♯3", 3, 12), ("A3", Fraction(7, 2), Fraction(25, 2))]

    def test_raw_head_properties(self, notes: list[dict[str, Any]]) -> None:
        a4 = next(
            row
            for row in notes
            if steps_text(row["locator"]) == "sheet=3, system=1, head=2131"
        )
        assert (a4["mc"], a4["name"], a4["midi"], a4["tpc"], a4["octave"]) == (
            5,
            "A4",
            69,
            3,
            4,
        )
        assert a4["specific_pitch"] == {
            "step": "A",
            "alter": 0,
            "octave": 4,
            "cents": 0.0,
        }
        assert (a4["sheet"], a4["system"], a4["staff"], a4["voice"]) == (3, 1, 1, 1)
        assert (a4["chord_id"], a4["part_id"], a4["shape"], a4["grade"]) == (
            "6938",
            "1",
            "NOTEHEAD_VOID",
            0.614,
        )
        assert (a4["mn"], _number(a4["mn_onset"])) == ("5", 1)

    def test_ties(self, notes: list[dict[str, Any]]) -> None:
        assert Counter(row["tied"] for row in notes) == {
            1: 25,
            -1: 25,
            0: 2,
            None: 1141,
        }
        sheet_3 = [
            (row["mc"], row["name"], row["tied"], steps_text(row["locator"]))
            for row in notes
            if row["sheet"] == 3 and row["tied"] is not None
        ]
        assert sheet_3 == [
            (17, "D2", 1, "sheet=3, system=4, head=3263"),
            (18, "D2", -1, "sheet=3, system=4, head=3221"),
        ]

    def test_bounds_field(
        self, specimen: AudiverisLoader, notes: list[dict[str, Any]]
    ) -> None:
        from timetoalign.core.events import BoundingBoxField

        field = specimen.store.notes.get_field(BoundingBoxField)
        index = next(
            i
            for i, row in enumerate(notes)
            if steps_text(row["locator"]).endswith("head=2131")
        )
        assert field.unit is TimeUnit.pixels
        assert field[index] == BoundingBox.from_xywh(2642, 831, 27, 24, unit="pixels")

    def test_metadata(self, specimen: AudiverisLoader) -> None:
        metadata = specimen.store.metadata
        assert metadata["unrecognised_sheets"] == [1, 2, 8]
        assert metadata["unplaced_chords"] == UNPLACED
        assert metadata["audiveris_version"] == "5.11.0"

    def test_warnings(self, caplog: pytest.LogCaptureFixture) -> None:
        with caplog.at_level(logging.WARNING, logger=LOGGER):
            AudiverisLoader.from_file(BOOK)
        assert [
            record.getMessage() for record in caplog.records if record.name == LOGGER
        ] == [
            f"{BOOK}: 3 sheet(s) were not recognised by Audiveris and hold no measures: "
            "sheet(s) 1, 2, 8.",
            f"{BOOK}: 10 head chord(s) start in no voice of their measure, so Audiveris "
            f"states no onset for them; their heads are not read: {'; '.join(UNPLACED)}.",
        ]


class TestExportOracle:
    """The MusicXML file Audiveris exported from the book, read with PartituraLoader."""

    def test_onsets_and_pitches_per_measure(self, notes: list[dict[str, Any]]) -> None:
        pytest.importorskip("partitura")
        from timetoalign.loader.score import PartituraLoader

        exported = PartituraLoader.from_file(EXPORT).store.notes.table.to_pylist()
        ours: defaultdict[int, Counter[tuple[Fraction | None, int]]] = defaultdict(
            Counter
        )
        theirs: defaultdict[int, Counter[tuple[Fraction | None, int]]] = defaultdict(
            Counter
        )
        for row in notes:
            ours[row["mc"]][(_number(row["mc_onset"]), row["midi"])] += 1
        for row in exported:
            if row["event_type"] == "ScoreNote":
                theirs[row["mc"]][(_number(row["mc_onset"]), row["midi"])] += 1
        assert sorted(theirs) == list(range(1, 112))
        assert sum(sum(counts.values()) for counts in theirs.values()) == 1193
        # No known difference: every measure agrees.
        assert [mc for mc in range(1, 112) if ours[mc] != theirs[mc]] == []


# endregion


# region Small books


def _staff(staff_id: int, top: int) -> str:
    lines = "".join(
        f'<line><point x="100" y="{top + 10 * k}"/><point x="900" y="{top + 10 * k}"/></line>'
        for k in range(5)
    )
    return (
        f'<staff id="{staff_id}" left="100" right="900"><lines>{lines}</lines></staff>'
    )


def _head(head_id: int, pitch: int, staff: int, x: int, y: int) -> str:
    return (
        f'<head pitch="{pitch}" shape="NOTEHEAD_BLACK" grade="0.8" staff="{staff}" '
        f'id="{head_id}"><bounds x="{x}" y="{y}" w="20" h="20"/></head>'
    )


def _chord(chord_id: int, staff: int) -> str:
    return (
        f'<head-chord grade="0.9" staff="{staff}" id="{chord_id}">'
        '<bounds x="0" y="0" w="1" h="1"/></head-chord>'
    )


def _contains(chord: int, *heads: int) -> str:
    return "".join(
        f'<relation source="{chord}" target="{head}"><containment/></relation>'
        for head in heads
    )


def _voice(voice_id: int, *entries: tuple[int, int, str]) -> str:
    slots = "".join(
        f'<entry><key>{slot}</key><value chord="{chord}" status="{status}"/></entry>'
        for slot, chord, status in entries
    )
    return f'<voice id="{voice_id}"><slots>{slots}</slots></voice>'


def _stack(stack_id: int, left: int, right: int, duration: str, *offsets: str) -> str:
    slots = "".join(
        f'<slot id="{k}" x-offset="{10 * k}" time-offset="{offset}"/>'
        for k, offset in enumerate(offsets, start=1)
    )
    return (
        f'<stack id="{stack_id}" left="{left}" right="{right}" expected="3/4" '
        f'duration="{duration}">{slots}</stack>'
    )


#: System 1: a treble staff (2 sharps, 3/4) and a bass staff without key, two stacks.
SYSTEM_1 = (
    '<system id="1">'
    + _stack(1, 100, 500, "1", "0", "1/4", "3/4")
    + _stack(2, 500, 900, "3/4", "0", "1/4", "1/2")
    + '<part id="1" name="Piano">'
    + _staff(1, 100)
    + _staff(2, 200)
    + '<measure id="1"><clefs>11 12</clefs><keys>13</keys><times>14</times>'
    "<head-chords>31 32 33 34</head-chords>"
    + _voice(1, (1, 31, "BEGIN"), (2, 32, "BEGIN"), (3, 33, "BEGIN"))
    + _voice(5, (1, 34, "BEGIN"), (2, 34, "CONTINUE"))
    + "</measure>"
    '<measure id="2"><head-chords>35 36 37 38</head-chords>'
    + _voice(1, (1, 35, "BEGIN"), (2, 36, "BEGIN"), (3, 38, "BEGIN"))
    + "</measure></part><sig><inters>"
    '<clef kind="TREBLE" pitch="2" shape="G_CLEF" grade="0.8" staff="1" id="11">'
    '<bounds x="110" y="90" w="20" h="60"/></clef>'
    '<clef kind="BASS" pitch="-2" shape="F_CLEF" grade="0.8" staff="2" id="12">'
    '<bounds x="110" y="200" w="20" h="30"/></clef>'
    '<key fifths="2" grade="0.8" staff="1" id="13"><bounds x="140" y="90" w="20" h="40"/></key>'
    '<time-pair time-rational="3/4" grade="0.9" staff="1" id="14">'
    '<bounds x="170" y="100" w="20" h="40"/></time-pair>'
    + _head(21, -4, 1, 200, 95)
    + _head(22, 0, 1, 300, 115)
    + _head(23, 0, 1, 400, 115)
    + _head(24, 7, 1, 400, 150)
    + _head(25, 0, 2, 200, 215)
    + _head(26, 0, 1, 600, 115)
    + _head(27, 0, 1, 700, 115)
    + _head(28, 0, 2, 600, 215)
    + _head(29, -4, 1, 800, 95)
    + "".join(_chord(c, 1) for c in (31, 32, 33, 35, 36, 38))
    + _chord(34, 2)
    + _chord(37, 2)
    + '<alter pitch="0" shape="FLAT" grade="0.8" staff="1" id="41"><bounds x="280" y="105" w="10" h="30"/></alter>'
    '<alter pitch="0" shape="SHARP" grade="0.3" staff="1" id="42"><bounds x="270" y="105" w="10" h="30"/></alter>'
    '<slur tie="true" shape="SLUR_ABOVE" grade="0.7" id="51"><bounds x="300" y="100" w="300" h="10"/></slur>'
    "</inters><relations>"
    + _contains(31, 21)
    + _contains(32, 22)
    + _contains(33, 23, 24)
    + _contains(34, 25)
    + _contains(35, 26)
    + _contains(36, 27)
    + _contains(37, 28)
    + _contains(38, 29)
    + '<relation source="41" target="22"><alter-head/></relation>'
    '<relation source="42" target="22"><alter-head/></relation>'
    '<relation source="51" target="22"><slur-head side="LEFT"/></relation>'
    '<relation source="51" target="26"><slur-head side="RIGHT"/></relation>'
    "</relations></sig></system>"
)

#: System 2: no clef, no key, one stack, one head per staff at position 0.
SYSTEM_2 = (
    '<system id="2">'
    + _stack(3, 100, 900, "3/4", "0")
    + '<part id="1">'
    + _staff(3, 400)
    + _staff(4, 500)
    + '<measure id="3"><head-chords>71 72</head-chords>'
    + _voice(1, (1, 71, "BEGIN"))
    + _voice(5, (1, 72, "BEGIN"))
    + "</measure></part><sig><inters>"
    + _head(61, 0, 3, 200, 415)
    + _head(62, 0, 4, 200, 515)
    + _chord(71, 3)
    + _chord(72, 4)
    + "</inters><relations>"
    + _contains(71, 61)
    + _contains(72, 62)
    + "</relations></sig></system>"
)

BOOK_XML = (
    '<?xml version="1.0"?><book software-version="5.11.0" alias="small">'
    '<sheet number="1" invalid="true"><steps>LOAD BINARY</steps></sheet>'
    '<sheet number="2"><page id="1" delta-measure-id="3"/></sheet>'
    '<score><page sheet-number="2" sheet-page-id="1"/></score></book>'
)


def _sheet(systems: str) -> str:
    return (
        '<?xml version="1.0"?><sheet><picture width="1000" height="800"><images><entry>'
        '<key>BINARY</key><value path="BINARY.png"/></entry></images></picture>'
        f'<skew slope="0"/><page id="1" measure-count="3">{systems}</page></sheet>'
    )


def _write(
    tmp_path: Path,
    sheet: str | None = None,
    book: str = BOOK_XML,
    more: dict[int, str] | None = None,
) -> Path:
    """Write a book: *sheet* as sheet 2, *more* as further sheets by number."""
    path = tmp_path / "small.omr"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("book.xml", book)
        if sheet is not None:
            archive.writestr("sheet#2/sheet#2.xml", sheet)
        for number, other in (more or {}).items():
            archive.writestr(f"sheet#{number}/sheet#{number}.xml", other)
    return path


SHEET = _sheet(SYSTEM_1 + SYSTEM_2)


@pytest.fixture
def small(tmp_path: Path) -> AudiverisLoader:
    return AudiverisLoader.from_file(_write(tmp_path, SHEET))


class TestRules:
    def test_spelling_and_onsets(self, small: AudiverisLoader) -> None:
        rows = [
            (
                row["mc"],
                row["staff"],
                _number(row["mc_onset"]),
                _number(row["start"]),
                row["name"],
                row["midi"],
            )
            for row in small.store.notes.table.to_pylist()
        ]
        assert rows == [
            (1, 1, 0, 0, "F♯5", 78),  # key: two sharps
            (1, 2, 0, 0, "D3", 50),  # bass clef, position 0
            (1, 1, 1, 1, "B♭4", 70),  # flat first, sharp second: flat
            (1, 1, 3, 3, "B♭4", 70),  # carried in the measure; onset 3 kept
            (1, 1, 3, 3, "B3", 59),  # another octave: not carried
            (2, 1, 0, 3, "B♭4", 70),  # tied from the flat B4
            (2, 1, 1, 4, "B4", 71),  # not tied: the key's B
            (2, 1, 2, 5, "F♯5", 78),  # key of the preceding measure
            (3, 1, 0, 6, "B4", 71),  # new system: default treble, no key
            (3, 2, 0, 6, "B4", 71),  # the bass clef is not carried
        ]

    def test_tied(self, small: AudiverisLoader) -> None:
        tied = {
            steps_text(row["locator"]): row["tied"]
            for row in small.store.notes.table.to_pylist()
            if row["tied"] is not None
        }
        assert tied == {
            "sheet=2, system=1, head=22": 1,
            "sheet=2, system=1, head=26": -1,
        }

    def test_tie_continued_from_the_previous_system(self, tmp_path: Path) -> None:
        sheet = SHEET.replace(
            "</inters><relations>" + _contains(31, 21),
            '<slur tie="true" shape="SLUR_ABOVE" grade="0.7" right-extension="53" '
            'id="52"><bounds x="610" y="100" w="290" h="10"/></slur>'
            "</inters><relations>"
            '<relation source="52" target="26"><slur-head side="LEFT"/></relation>'
            + _contains(31, 21),
        ).replace(
            "</inters><relations>" + _contains(71, 61),
            '<slur tie="true" shape="SLUR_ABOVE" grade="0.7" left-extension="52" '
            'id="53"><bounds x="100" y="400" w="100" h="10"/></slur>'
            "</inters><relations>"
            '<relation source="53" target="61"><slur-head side="RIGHT"/></relation>'
            + _contains(71, 61),
        )
        rows = AudiverisLoader.from_file(_write(tmp_path, sheet)).store.notes.table
        heads = {
            steps_text(row["locator"]): (row["name"], row["midi"], row["tied"])
            for row in rows.to_pylist()
            if row["tied"] is not None
        }
        assert heads == {
            "sheet=2, system=1, head=22": ("B♭4", 70, 1),
            "sheet=2, system=1, head=26": ("B♭4", 70, 0),
            "sheet=2, system=2, head=61": ("B♭4", 70, -1),
        }

    def test_clef_in_mid_measure(self, tmp_path: Path) -> None:
        sheet = (
            SHEET.replace("<clefs>11 12</clefs>", "<clefs>11 12 15</clefs>")
            .replace(
                "<head-chords>31 32 33 34</head-chords>",
                "<head-chords>31 32 33 34 39</head-chords>",
            )
            .replace(
                _voice(5, (1, 34, "BEGIN"), (2, 34, "CONTINUE")),
                _voice(5, (1, 34, "BEGIN"), (2, 34, "CONTINUE"), (3, 39, "BEGIN")),
            )
            .replace(
                _voice(1, (1, 35, "BEGIN"), (2, 36, "BEGIN"), (3, 38, "BEGIN")),
                _voice(1, (1, 35, "BEGIN"), (2, 36, "BEGIN"), (3, 38, "BEGIN"))
                + _voice(5, (1, 37, "BEGIN")),
            )
            .replace(
                "</inters><relations>" + _contains(31, 21),
                '<clef kind="TREBLE" pitch="2" shape="G_CLEF" grade="0.8" staff="2" '
                'id="15"><bounds x="300" y="190" w="20" h="60"/></clef>'
                + _head(30, 0, 2, 300, 215)
                + _chord(39, 2)
                + "</inters><relations>"
                + _contains(39, 30)
                + _contains(31, 21),
            )
        )
        rows = AudiverisLoader.from_file(_write(tmp_path, sheet)).store.notes.table
        assert [
            (
                row["mc"],
                _number(row["mc_onset"]),
                steps_text(row["locator"]),
                row["name"],
                row["midi"],
            )
            for row in rows.to_pylist()
            if row["staff"] == 2 and row["system"] == 1
        ] == [
            (1, 0, "sheet=2, system=1, head=25", "D3", 50),  # left of the clef
            (1, 3, "sheet=2, system=1, head=30", "B4", 71),  # at the clef's centre
            (2, 0, "sheet=2, system=1, head=28", "B4", 71),  # the staff's last clef
        ]

    def test_octave_f_clefs(self, tmp_path: Path) -> None:
        sheet = SHEET.replace(
            '<measure id="3"><head-chords>',
            '<measure id="3"><clefs>81 82</clefs><head-chords>',
        ).replace(
            "</inters><relations>" + _contains(71, 61),
            '<clef pitch="0" shape="F_CLEF_8VA" grade="0.8" staff="3" id="81">'
            '<bounds x="110" y="400" w="20" h="30"/></clef>'
            '<clef pitch="0" shape="F_CLEF_8VB" grade="0.8" staff="4" id="82">'
            '<bounds x="110" y="500" w="20" h="30"/></clef>'
            "</inters><relations>" + _contains(71, 61),
        )
        rows = AudiverisLoader.from_file(_write(tmp_path, sheet)).store.notes.table
        assert [
            (row["staff"], row["name"], row["midi"], row["tpc"])
            for row in rows.to_pylist()
            if row["mc"] == 3
        ] == [(1, "D4", 62, 2), (2, "D2", 38, 2)]

    def test_raw_stack_columns(self, tmp_path: Path) -> None:
        sheet = SHEET.replace(
            '<stack id="1" left="100" right="500" expected="3/4" duration="1">',
            '<stack id="1" left="100" right="500" expected="3/4" duration="1" '
            'excess="1/4" special="PICKUP">',
        )
        rows = AudiverisLoader.from_file(
            _write(tmp_path, sheet)
        ).store.measures.table.to_pylist()
        assert [
            (
                r["mc"],
                _number(r["expected_length"]),
                _number(r["excess_length"]),
                r["special"],
            )
            for r in rows
        ] == [(1, 3, 1, "PICKUP"), (2, 3, None, None), (3, 3, None, None)]

    @pytest.mark.parametrize(
        ("delta", "second"),
        [(' delta-measure-id="3"', ["4", "5", "6"]), ("", ["1", "2", "3"])],
    )
    def test_measure_ids_across_pages(
        self, tmp_path: Path, delta: str, second: list[str]
    ) -> None:
        book = (
            '<?xml version="1.0"?><book software-version="5.11.0">'
            f'<sheet number="2"><page id="1"{delta}/></sheet>'
            '<sheet number="3"><page id="1" delta-measure-id="3"/></sheet></book>'
        )
        rows = AudiverisLoader.from_file(
            _write(tmp_path, SHEET, book, more={3: SHEET})
        ).store.measures.table.to_pylist()
        assert [(r["sheet"], r["mc"], r["mn"]) for r in rows] == [
            (2, 1, "1"),
            (2, 2, "2"),
            (2, 3, "3"),
            *((3, mc, mn) for mc, mn in zip((4, 5, 6), second, strict=True)),
        ]

    def test_measures(self, small: AudiverisLoader) -> None:
        rows = small.store.measures.table.to_pylist()
        assert [
            (
                r["mc"],
                r["mn"],
                r["timesig"],
                _number(r["start"]),
                _number(r["recognized_length"]),
            )
            for r in rows
        ] == [
            (1, "1", "3/4", 0, 4),
            (2, "2", "3/4", 3, 3),
            (3, "3", "3/4", 6, 3),
        ]

    def test_unplaced_chord_and_unrecognised_sheet(
        self, tmp_path: Path, caplog: pytest.LogCaptureFixture
    ) -> None:
        path = _write(tmp_path, SHEET)
        with caplog.at_level(logging.WARNING, logger=LOGGER):
            loader = AudiverisLoader.from_file(path)
        assert loader.store.metadata["unplaced_chords"] == [
            "Audiveris sheet 2, system 1, stack 2, head chord 37"
        ]
        assert [
            record.getMessage() for record in caplog.records if record.name == LOGGER
        ] == [
            f"{path}: 1 sheet(s) were not recognised by Audiveris and hold no measures: "
            "sheet(s) 1.",
            f"{path}: 1 head chord(s) start in no voice of their measure, so Audiveris "
            "states no onset for them; their heads are not read: Audiveris sheet 2, "
            "system 1, stack 2, head chord 37.",
        ]

    def test_nominal_length_from_expected(self, tmp_path: Path) -> None:
        sheet = SHEET.replace("<times>14</times>", "")
        rows = AudiverisLoader.from_file(
            _write(tmp_path, sheet)
        ).store.measures.table.to_pylist()
        assert [(r["timesig"], _number(r["duration"])) for r in rows] == [(None, 3)] * 3

    def test_no_nominal_length_refused(self, tmp_path: Path) -> None:
        sheet = SHEET.replace("<times>14</times>", "").replace(' expected="3/4"', "")
        with pytest.raises(ValueError) as refused:
            AudiverisLoader.from_file(_write(tmp_path, sheet))
        assert str(refused.value) == (
            "Audiveris sheet 2, system 1, stack 1: no time signature is in force and the "
            "stack states no expected length; its nominal length is unknown."
        )


class TestRefusals:
    def _refusal(self, tmp_path: Path, sheet: str | None, book: str = BOOK_XML) -> str:
        with pytest.raises(ValueError) as refused:
            AudiverisLoader.from_file(_write(tmp_path, sheet, book))
        return str(refused.value)

    def test_no_zip(self, tmp_path: Path) -> None:
        path = tmp_path / "small.omr"
        path.write_text("no archive", encoding="utf-8")
        with pytest.raises(ValueError) as refused:
            AudiverisLoader.from_file(path)
        assert str(refused.value) == f"{path} is no Audiveris book: not a ZIP archive."

    def test_missing_sheet(self, tmp_path: Path) -> None:
        assert self._refusal(tmp_path, None) == (
            f"{tmp_path / 'small.omr'}, sheet 2: the book holds no 'sheet#2/sheet#2.xml'."
        )

    def test_chord_member_no_head(self, tmp_path: Path) -> None:
        sheet = SHEET.replace(_contains(31, 21), _contains(31, 21, 13))
        assert self._refusal(tmp_path, sheet) == (
            "Audiveris sheet 2, system 1: head-chord 31 contains 13, which is no head of "
            "the system."
        )

    def test_unknown_slot(self, tmp_path: Path) -> None:
        sheet = SHEET.replace(
            '<entry><key>3</key><value chord="33"',
            '<entry><key>9</key><value chord="33"',
        )
        assert self._refusal(tmp_path, sheet) == (
            "Audiveris sheet 2, system 1, part 1, measure 1, voice 1: slot 9 is no slot of "
            "stack 1."
        )

    def test_measure_per_stack(self, tmp_path: Path) -> None:
        start = SHEET.index('<measure id="2">')
        end = SHEET.index("</measure>", start) + len("</measure>")
        sheet = SHEET[:start] + SHEET[end:]
        assert self._refusal(tmp_path, sheet) == (
            "Audiveris sheet 2, system 1, part 1: 1 measure(s) for 2 stack(s); a part holds "
            "one measure per stack."
        )

    def test_second_source(self, tmp_path: Path) -> None:
        path = _write(tmp_path, SHEET)
        loader = AudiverisLoader.from_file(path)
        with pytest.raises(ValueError) as refused:
            loader.load(path)
        assert str(refused.value) == (
            f"AudiverisLoader reads one source and already holds {path}; use a new loader "
            f"for {path}, or call clear() first."
        )


# endregion
