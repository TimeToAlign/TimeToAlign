"""Parses and locators: what a loader read, where each event lives in it.

The validation logic is written down in ``tests/loader/README.md``
("Parses and locators"); every expected value is read off the file
with mido or ``hashlib`` by the test, never by the loader.
"""

from __future__ import annotations

import hashlib
import importlib.metadata
import json
import logging
import os
import re
import subprocess
import sys
import warnings
from pathlib import Path
from typing import Any

import mido
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq
import pytest

from tests.helpers import steps, steps_text
from timetoalign import AlignmentBundle, __version__
from timetoalign.alignment import Package
from timetoalign.core import TimeUnit
from timetoalign.loader._source_log import log_for_source, note_for_source, source_log
from timetoalign.loader._sources import as_source
from timetoalign.loader.alignment.matchfile import MatchfileLoader
from timetoalign.loader.alignment.tilia import TiliaJsonLoader
from timetoalign.loader.base import EventLoader, locate, locators
from timetoalign.loader.format import JsonLoader
from timetoalign.loader.midi import PerformanceMidiLoader, ScoreMidiLoader
from timetoalign.loader.score import MeasureMapLoader, Music21Loader, PartituraLoader
from timetoalign.loader.tabular import CsvLoader
from timetoalign.timelines import ContinuousLogicalTimeline
from timetoalign.timelines.factory import create_timeline_from_event_data

from .conftest import VIENNA_DATA_DIR

#: The notes the test file holds: (onset, end, pitch, velocity) in ticks.
NOTES = [(0, 240, 60, 64), (480, 720, 64, 70), (960, 1200, 67, 80)]

#: The registry's type of a locator: a list of named steps.
LOCATOR_TYPE = pa.list_(
    pa.struct([pa.field("name", pa.string()), pa.field("value", pa.string())])
)


def write_midi(path: Path, notes: list[tuple[int, int, int, int]]) -> Path:
    """A type 1 file: a meta track, then a program change and *notes* in track 1."""
    meta = mido.MidiTrack([mido.MetaMessage("end_of_track", time=0)])
    track = mido.MidiTrack([mido.Message("program_change", program=0, time=0)])
    now = 0
    for start, end, pitch, velocity in notes:
        track.append(
            mido.Message("note_on", note=pitch, velocity=velocity, time=start - now)
        )
        track.append(mido.Message("note_off", note=pitch, velocity=0, time=end - start))
        now = end
    track.append(mido.MetaMessage("end_of_track", time=0))
    midi = mido.MidiFile(type=1, ticks_per_beat=480)
    midi.tracks += [meta, track]
    midi.save(path)
    return path


def message_locators(path: Path) -> dict[str, str]:
    """Per note-on and program change, its locator, by kind and pitch: read with mido."""
    found: dict[str, str] = {}
    for i, track in enumerate(mido.MidiFile(path).tracks):
        for j, message in enumerate(track):
            if message.type == "note_on" and message.velocity > 0:
                found[f"MidiNote {message.note}"] = f"track={i}, message={j}"
            elif message.type == "program_change":
                found["ProgramChange"] = f"track={i}, message={j}"
    return found


def digest(path: Path) -> str:
    """The SHA-256 digest of the file's bytes."""
    return hashlib.sha256(path.read_bytes()).hexdigest()


def rows_by_locator(timeline: object) -> dict[str, dict[str, object]]:
    """The timeline's registry rows that name a locator, by its text."""
    table = timeline.registry.table  # type: ignore[attr-defined]
    table = table.filter(pc.is_valid(table.column("locator")))
    return {steps_text(row["locator"]): row for row in table.to_pylist()}


PARAMETERS = {
    "unit": "ticks",
    "number_type": "int",
    "interval_policy": "warn",
    "parse_durations": True,
    "on0_means_off": True,
    "include_controls": True,
    "include_program_changes": True,
}


class TestOneParsePerFile:
    """One parse per file read, its fields the run's."""

    def test_the_fields(self, tmp_path: Path) -> None:
        path = write_midi(tmp_path / "a.mid", NOTES)
        (parse,) = PerformanceMidiLoader().load(path).parses
        assert parse.source == path.as_posix()
        assert parse.source_integrity == {
            "algorithm": "SHA-256",
            "digest": digest(path),
        }
        assert parse.parser == "PerformanceMidiLoader"
        assert parse.parser_version == (
            f"timetoalign {__version__}; mido {importlib.metadata.version('mido')}"
        )
        assert parse.parameters == PARAMETERS
        assert (parse.minter, parse.id_length, parse.seed) == (
            "splitmix64-base36-1",
            13,
            None,
        )

    def test_a_given_seed(self, tmp_path: Path) -> None:
        path = write_midi(tmp_path / "a.mid", NOTES)
        (parse,) = PerformanceMidiLoader(seed=7).load(path).parses
        assert parse.seed == "7"

    def test_two_files_two_parses(self, tmp_path: Path) -> None:
        first = write_midi(tmp_path / "a.mid", NOTES)
        second = write_midi(tmp_path / "b.mid", NOTES[:1])
        loader = PerformanceMidiLoader().load(first, second)
        assert [e.source for e in loader.parses] == [
            first.as_posix(),
            second.as_posix(),
        ]
        named = loader.events.table.column("parse_id").to_pylist()
        assert named == [loader.parses[0].id] * 4 + [loader.parses[1].id] * 2

    def test_one_file_read_twice(self, tmp_path: Path) -> None:
        path = write_midi(tmp_path / "a.mid", NOTES)
        loader = PerformanceMidiLoader().load(path).load(path)
        assert len(loader.parses) == 1


class TestLocators:
    """The locator of an event is its place in the file."""

    def test_midi_messages(self, tmp_path: Path) -> None:
        path = write_midi(tmp_path / "a.mid", NOTES)
        table = PerformanceMidiLoader().load(path).events.table
        kinds = table.column("event_type").to_pylist()
        pitches = table.column("midi_pitch").to_pylist()
        keys = [
            kind if kind == "ProgramChange" else f"{kind} {pitch}"
            for kind, pitch in zip(kinds, pitches, strict=True)
        ]
        expected = message_locators(path)
        assert table.column("locator").type == LOCATOR_TYPE
        assert dict(zip(keys, table.column("locator").to_pylist(), strict=True)) == {
            key: steps(value) for key, value in expected.items()
        }
        assert expected == {
            "ProgramChange": "track=1, message=0",
            "MidiNote 60": "track=1, message=1",
            "MidiNote 64": "track=1, message=3",
            "MidiNote 67": "track=1, message=5",
        }

    def test_the_rows_reach_the_timeline(self, tmp_path: Path) -> None:
        path = write_midi(tmp_path / "a.mid", NOTES)
        loader = PerformanceMidiLoader().load(path)
        timeline = loader.create_timeline()
        (parse,) = loader.parses
        rows = rows_by_locator(timeline)
        assert set(rows) == set(message_locators(path).values())
        assert {row["parse_id"] for row in rows.values()} == {parse.id}
        assert parse in timeline.registry.parses
        for uid in [timeline.id, *timeline.list_children()]:
            events = (
                timeline if uid == timeline.id else timeline.get_child(uid)
            ).events.table
            assert "locator" not in events.column_names
            assert "parse_id" not in events.column_names

    def test_the_table_carries_them_to_any_timeline(self, tmp_path: Path) -> None:
        path = write_midi(tmp_path / "a.mid", NOTES)
        loader = PerformanceMidiLoader().load(path)
        (parse,) = loader.parses
        assert loader.events.parses == (parse,)
        timeline = create_timeline_from_event_data(loader.events, uid="dpt_store")
        assert timeline.registry.parses == [parse]
        assert set(timeline.registry.table.column("parse_id").to_pylist()) == {parse.id}

    def test_saved_events_keep_them(self, tmp_path: Path) -> None:
        path = write_midi(tmp_path / "a.mid", NOTES)
        loader = PerformanceMidiLoader().load(path)
        (parse,) = loader.parses
        saved = tmp_path / "events.parquet"
        loader.to_parquet(saved)
        back = PerformanceMidiLoader.from_parquet(saved)
        assert back.parses == [parse]
        assert back.create_timeline().registry.parses == [parse]

    def test_rows_added_as_dictionaries_bring_them(self) -> None:
        loader = MatchfileLoader().load(VIENNA_DATA_DIR / "Chopin_op10_no3_p01.match")
        (parse,) = loader.parses
        timelines = loader.create_timelines()
        assert timelines
        for timeline in timelines:
            assert timeline.registry.parses == [parse]
            named = timeline.registry.table.column("parse_id").to_pylist()
            assert set(named) == {parse.id}

    def test_csv_data_rows(self, tmp_path: Path) -> None:
        path = tmp_path / "events.csv"
        path.write_text("start,end\n0.5,1.0\n1.0,1.5\n2.0,2.5\n", encoding="utf-8")
        loader = CsvLoader().load(path)
        assert loader.events.table.column("locator").to_pylist() == [
            steps("row=0"),
            steps("row=1"),
            steps("row=2"),
        ]
        (parse,) = loader.parses
        assert parse.parser == "CsvLoader"
        assert parse.parser_version == (
            f"timetoalign {__version__}; pandas {importlib.metadata.version('pandas')}"
        )


class TestLocatorForm:
    """One form for every loader: the steps, then the key the source states."""

    def test_locate(self) -> None:
        assert locate(("row", 3)) == [{"name": "row", "value": "3"}]
        assert locate(("row", 3), key="n12") == [
            {"name": "row", "value": "3"},
            {"name": "key", "value": "n12"},
        ]
        assert locate(("track", 1), ("message", 4)) == steps("track=1, message=4")
        assert locate(("p", 1), key="a key:b") == steps("p=1, key=a key:b")
        assert locate(("note", 1), key="n1", key_name="xml:id") == (
            steps("note=1, xml:id=n1")
        )
        assert locate(("p", 1), key="") == steps("p=1")
        assert locate(("p", 1), key=None) == steps("p=1")
        assert locate(("p", 1), key=float("nan")) == steps("p=1")
        assert locate(("p", 1), key=12) == steps("p=1, key=12")

    def test_locators_row_for_row(self) -> None:
        rows = locators([("row", [0, 1, 2])], ["x", None, ""])
        assert rows.type == LOCATOR_TYPE
        assert rows.to_pylist() == [
            steps("row=0, key=x"),
            steps("row=1"),
            steps("row=2"),
        ]
        messages = locators([("track", [1, 1]), ("message", [3, 5])], [12, None])
        assert messages.to_pylist() == [
            steps("track=1, message=3, key=12"),
            steps("track=1, message=5"),
        ]

    def test_one_text_for_a_value(self) -> None:
        assert locate(("p", 1), key=7.0) == steps("p=1, key=7")
        assert locate(("p", True)) == steps("p=true")
        assert locate(("p", 1), key=False) == steps("p=1, key=false")
        rows = [("row", [0, 1, 2])]
        for keys in (pa.array([7.0, 2.5, float("nan")]), [7.0, 2.5, float("nan")]):
            assert locators(rows, keys).to_pylist() == [
                steps("row=0, key=7"),
                steps("row=1, key=2.5"),
                steps("row=2"),
            ]
        for flags in (pa.array([True, False]), [True, False]):
            assert locators([("row", [0, 1])], flags).to_pylist() == [
                steps("row=0, key=true"),
                steps("row=1, key=false"),
            ]

    def test_lengths_and_text_are_refused(self, tmp_path: Path) -> None:
        for keys in (["x"], pa.array(["x"])):
            with pytest.raises(ValueError) as refusal:
                locators([("row", [0, 1, 2])], keys)
            assert str(refusal.value) == "a locator step holds 1 values for 3 events"
        with pytest.raises(ValueError) as refusal:
            locators([("row", [0, 1, 2]), ("key", ["x"])])
        assert str(refusal.value) == "a locator step holds 1 values for 3 events"
        source = as_source(write_midi(tmp_path / "a.mid", NOTES))
        loader = PerformanceMidiLoader()
        text = (
            "a locator is a list of steps, each a {name, value} struct of strings "
            "(list<item: struct<name: string, value: string>>), not string"
        )
        with pytest.raises(ValueError) as refusal:
            loader._stamps(source, ["row=3"])
        assert str(refusal.value) == text
        with pytest.raises(ValueError) as refusal:
            loader._stamp_rows([{"id": "a"}], source, ["row=3"])
        assert str(refusal.value) == text
        with pytest.raises(ValueError) as refusal:
            loader._stamp_rows([{"id": "a"}, {"id": "b"}], source, [None])
        assert str(refusal.value) == "1 locators are given for 2 rows"
        assert loader.parses == []

    def test_a_csv_s_id_column(self, tmp_path: Path) -> None:
        path = tmp_path / "events.csv"
        path.write_text(
            "id,start,end\nn1,0.5,1.0\nn7,1.0,1.5\nn2,2.0,2.5\n", encoding="utf-8"
        )
        table = CsvLoader().load(path).events.table
        assert table.column("locator").to_pylist() == [
            steps("row=0, key=n1"),
            steps("row=1, key=n7"),
            steps("row=2, key=n2"),
        ]


SCORE_XML = """<?xml version="1.0" encoding="UTF-8"?>
<score-partwise version="3.1">
  <part-list><score-part id="P1"><part-name>P</part-name></score-part></part-list>
  <part id="P1">
    <measure number="1">
      <attributes><divisions>1</divisions>
        <time><beats>2</beats><beat-type>4</beat-type></time></attributes>
      <note id="n1"><pitch><step>C</step><octave>4</octave></pitch>
        <duration>2</duration><type>half</type></note>
    </measure>
    <measure number="2a">
      <note><pitch><step>D</step><octave>4</octave></pitch>
        <duration>2</duration><type>half</type></note>
    </measure>
  </part>
</score-partwise>
"""


class TestLocatorsOfTheLoaders:
    """Each loader's locators, written out from the file the test writes."""

    @pytest.fixture
    def score(self, tmp_path: Path) -> Path:
        path = tmp_path / "score.musicxml"
        path.write_text(SCORE_XML, encoding="utf-8")
        return path

    def test_partitura(self, score: Path) -> None:
        import partitura

        part = partitura.load_score(str(score)).parts[0]
        place = {id(obj): k for k, obj in enumerate(part.iter_all())}
        measures = [f"part=0, element={place[id(m)]}" for m in part.measures]
        notes = [f"part=0, element={place[id(n)]}" for n in part.notes]
        store = PartituraLoader().load(score).store
        assert store.measures.table.column("locator").to_pylist() == [
            steps(f"{measures[0]}, key=1"),
            steps(f"{measures[1]}, key=2a"),
        ]
        assert store.notes.table.column("locator").to_pylist() == [
            steps(f"{notes[0]}, key=n1"),
            steps(notes[1]),
        ]

    def test_music21(self, score: Path) -> None:
        import music21

        flat = music21.converter.parse(str(score)).parts[0].flatten()
        notes = [
            steps(f"part=0, element={k}")
            for k, obj in enumerate(flat)
            if isinstance(obj, music21.note.Note)
        ]
        store = Music21Loader().load(score).store
        assert store.measures.table.column("locator").to_pylist() == [
            steps("part=0, measure=0, key=1"),
            steps("part=0, measure=1, key=2a"),
        ]
        assert store.notes.table.column("locator").to_pylist() == notes

    def test_measure_map(self, tmp_path: Path) -> None:
        rows = [
            {
                "ID": "m1",
                "count": 1,
                "qstamp": 0,
                "number": 1,
                "time_signature": "2/4",
                "nominal_length": 2,
                "actual_length": 2,
                "next": [2],
            },
            {"count": 2},
            {"count": 3},
        ]
        path = tmp_path / "piece.mm.json"
        path.write_text(json.dumps(rows), encoding="utf-8")
        loader = MeasureMapLoader().load(path)
        table = loader.store.measures.table
        (parse,) = loader.parses
        assert table.column("locator").to_pylist() == [
            steps("measure=1, key=m1"),
            steps("measure=2"),
            steps("measure=3"),
        ]
        assert table.column("parse_id").to_pylist() == [parse.id] * 3

    @pytest.mark.parametrize(
        ("document", "expected"),
        [
            (
                {
                    "timelines": {
                        "t7": {
                            "kind": "MARKER_TIMELINE",
                            "components": {"c1": {"time": 1.0}, "c2": {"time": 2.0}},
                        }
                    },
                    "media_metadata": {"media length": 10},
                },
                [
                    "member=timelines, member=t7, member=components, member=c1, key=c1",
                    "member=timelines, member=t7, member=components, member=c2, key=c2",
                ],
            ),
            (
                {
                    "timelines": [
                        {
                            "kind": "MARKER_TIMELINE",
                            "components": [{"id": "x", "time": 1.0}, {"time": 2.0}],
                        }
                    ],
                    "media_metadata": {"media length": 10},
                },
                [
                    "member=timelines, index=0, member=components, index=0, key=x",
                    "member=timelines, index=0, member=components, index=1",
                ],
            ),
        ],
        ids=["v2", "v1"],
    )
    def test_tilia(
        self, tmp_path: Path, document: dict[str, object], expected: list[str]
    ) -> None:
        path = tmp_path / "markers.tla"
        path.write_text(json.dumps(document), encoding="utf-8")
        (timeline,) = TiliaJsonLoader().load(path).create_timelines()
        assert timeline.registry.table.column("locator").to_pylist() == [
            steps(locator) for locator in expected
        ]


MATCH_FILE = VIENNA_DATA_DIR / "Chopin_op10_no3_p01.match"


def statements(path: Path, kind: str) -> list[str]:
    """The IDs of a match file's ``snote(`` or ``note(`` statements, in file order."""
    pattern = re.compile(rf"(?:^|-){kind}\(([^,)]+)")
    found = []
    for line in path.read_text(encoding="utf-8").splitlines():
        match = pattern.search(line)
        if match is not None:
            found.append(match.group(1))
    return found


def id_locator_pairs(bundle: AlignmentBundle) -> dict[str, list[tuple[str, str]]]:
    """Per timeline of *bundle*, its registry's (id, locator text) pairs of its events."""
    pairs = {}
    for timeline in bundle.get_timelines(bundle.timeline_ids):
        table = timeline.registry.table
        table = table.filter(pc.is_valid(table.column("locator")))
        pairs[timeline.id] = sorted(
            zip(
                table.column("id").to_pylist(),
                map(steps_text, table.column("locator").to_pylist()),
                strict=True,
            )
        )
    return pairs


class TestMatchfileLocatorsAndIds:
    """Matchfile notes are located by their statement; a repeated ID is minted."""

    @pytest.fixture(scope="class")
    def bundle(self) -> AlignmentBundle:
        return MatchfileLoader().load(MATCH_FILE).create_bundle()

    def test_the_locators(self, bundle: AlignmentBundle) -> None:
        snotes, notes = statements(MATCH_FILE, "snote"), statements(MATCH_FILE, "note")
        score, performance = bundle.get_timelines(bundle.timeline_ids)
        by_id = dict(
            zip(
                score.registry.table.column("id").to_pylist(),
                score.registry.table.column("locator").to_pylist(),
                strict=True,
            )
        )
        assert by_id == {
            sid: steps(f"snote={k}, key={sid}") for k, sid in enumerate(snotes)
        }
        assert sorted(
            map(steps_text, performance.registry.table.column("locator").to_pylist())
        ) == sorted(f"note={k}, key={nid}" for k, nid in enumerate(notes))
        assert (len(snotes), len(notes)) == (454, 451)

    def test_a_performed_id_held_by_a_score_note_is_minted(
        self, bundle: AlignmentBundle
    ) -> None:
        score, performance = bundle.get_timelines(bundle.timeline_ids)
        by_locator = dict(
            zip(
                map(
                    steps_text, performance.registry.table.column("locator").to_pylist()
                ),
                performance.registry.table.column("id").to_pylist(),
                strict=True,
            )
        )
        score_ids = set(score.registry.table.column("id").to_pylist())
        assert by_locator["note=0, key=n0"] == "n0"
        assert by_locator["note=1, key=n2"].startswith("midinote_")
        assert not set(by_locator.values()) & score_ids
        claim = next(
            claim
            for claim in bundle.get_match_claims()
            if claim.nodes[0].event_id == "n2"
        )
        assert claim.nodes[1].event_id == by_locator["note=1, key=n2"]

    def test_a_second_performance_mints_what_the_first_holds(self) -> None:
        second = VIENNA_DATA_DIR / "Chopin_op10_no3_p02.match"
        loader = MatchfileLoader().load(MATCH_FILE, second)
        score, first, again = loader.create_timelines()
        ids = [set(t.registry.table.column("id").to_pylist()) for t in (score, first)]
        held = again.registry.table
        stated = [
            locator[-1]["value"] for locator in held.column("locator").to_pylist()
        ]
        assert {
            locator[-1]["name"] for locator in held.column("locator").to_pylist()
        } == {"key"}
        for stated_id, event_id in zip(
            stated, held.column("id").to_pylist(), strict=True
        ):
            if stated_id in ids[0] | ids[1]:
                assert event_id.startswith("midinote_"), stated_id
            else:
                assert event_id == stated_id
        assert "n0" in ids[1]
        assert not (ids[0] | ids[1]) & set(held.column("id").to_pylist())

    def test_the_file_s_own_performed_id(self, tmp_path: Path) -> None:
        text = MATCH_FILE.read_text(encoding="utf-8")
        assert text.count("-note(n0,") == 1
        path = tmp_path / "renamed.match"
        path.write_text(text.replace("-note(n0,", "-note(p0,"), encoding="utf-8")
        bundle = MatchfileLoader().load(path).create_bundle()
        _, performance = bundle.get_timelines(bundle.timeline_ids)
        rows = performance.registry.table
        first = dict(
            zip(
                map(steps_text, rows.column("locator").to_pylist()),
                rows.column("id").to_pylist(),
            )
        )
        assert first["note=0, key=p0"] == "p0"
        (claim,) = [c for c in bundle.get_match_claims() if c.nodes[0].event_id == "n1"]
        assert claim.nodes[1].event_id == "p0"

    def test_the_bundle_writes_and_reads_back(
        self, bundle: AlignmentBundle, tmp_path: Path
    ) -> None:
        warning = (
            f"The parse source {MATCH_FILE.as_posix()!r} lies outside the "
            f"package's root '{(tmp_path / 'match').resolve()}'"
        )
        with pytest.warns(UserWarning, match=f"^{re.escape(warning)} "):
            path = bundle.to_file(tmp_path / "match" / "match.tts.yaml", events=True)
        read = AlignmentBundle.from_file(path)
        assert id_locator_pairs(read) == id_locator_pairs(bundle)


class TestUpdate:
    """``update`` keeps the rows it finds by locator and removes what is gone."""

    def test_found_changed_and_removed(self, tmp_path: Path) -> None:
        path = write_midi(tmp_path / "a.mid", NOTES)
        timeline = PerformanceMidiLoader().load(path).create_timeline()
        before = rows_by_locator(timeline)
        held = len(timeline.registry.table)
        old_parse = next(iter(before.values()))["parse_id"]
        changed = [NOTES[0], (480, 720, 64, 99)]
        write_midi(path, changed)
        loader = PerformanceMidiLoader.from_registry(timeline.registry)
        removed = loader.update(timeline.registry)
        gone = before["track=1, message=5"]
        change = before["track=1, message=0"]
        assert removed == {
            change["timeline_id"]: [],
            gone["timeline_id"]: [gone["id"]],
        }
        (new_parse,) = loader.parses
        assert new_parse.source_integrity == {
            "algorithm": "SHA-256",
            "digest": digest(path),
        }
        after = rows_by_locator(timeline)
        found = message_locators(tmp_path / "a.mid")
        assert set(after) == set(found.values())
        assert set(found.values()) == {
            "track=1, message=0",
            "track=1, message=1",
            "track=1, message=3",
        }
        assert set(before) - set(after) == {"track=1, message=5"}
        assert len(timeline.registry.table) == held - 1
        assert {locator: row["id"] for locator, row in after.items()} == {
            locator: before[locator]["id"] for locator in after
        }
        assert {row["parse_id"] for row in after.values()} == {new_parse.id}
        assert "vanished_in" not in timeline.registry.table.column_names
        notes = timeline.get_events(event_type="Note").table
        by_pitch = dict(
            zip(
                notes.column("midi_pitch").to_pylist(),
                notes.column("velocity").to_pylist(),
                strict=True,
            )
        )
        assert by_pitch == {60: 64, 64: 99}
        # No row names the first parse any more.
        assert old_parse != new_parse.id
        assert [e.id for e in timeline.registry.parses] == [new_parse.id]

    def test_an_added_note(self, tmp_path: Path) -> None:
        path = write_midi(tmp_path / "a.mid", NOTES)
        timeline = PerformanceMidiLoader().load(path).create_timeline()
        before = rows_by_locator(timeline)
        write_midi(path, [*NOTES, (1440, 1680, 72, 90)])
        PerformanceMidiLoader.from_registry(timeline.registry).update(timeline.registry)
        after = rows_by_locator(timeline)
        (added,) = set(after) - set(before)
        assert added == message_locators(path)["MidiNote 72"]
        assert after[added]["id"] not in {row["id"] for row in before.values()}
        assert all(after[locator]["id"] == row["id"] for locator, row in before.items())

    def test_an_unchanged_file(self, tmp_path: Path) -> None:
        path = write_midi(tmp_path / "a.mid", NOTES)
        loader = PerformanceMidiLoader().load(path)
        timeline = loader.create_timeline()
        before = timeline.registry.table.to_pylist()
        assert loader.update(timeline.registry) == {
            row["timeline_id"]: [] for row in before
        }
        assert timeline.registry.table.to_pylist() == before

    def test_every_timeline_of_a_bundle(self) -> None:
        loader = MatchfileLoader().load(MATCH_FILE)
        bundle = loader.create_bundle()
        before = bundle.registry.table.to_pylist()
        assert loader.update(bundle.registry) == {
            timeline_id: [] for timeline_id in bundle.timeline_ids
        }
        assert len(bundle.timeline_ids) == 2
        assert bundle.registry.table.to_pylist() == before
        performance = bundle.get_timeline(bundle.timeline_ids[1])
        assert set(performance.registry.table.column("kind").to_pylist()) == {
            "MidiNote"
        }

    def test_a_timeline_given_no_rows_loses_its_rows(self, tmp_path: Path) -> None:
        path = write_midi(tmp_path / "a.mid", NOTES)
        registry = PerformanceMidiLoader().load(path).create_timeline().registry
        rows = registry.table.to_pylist()
        notes = [row for row in rows if row["kind"] == "MidiNote"]
        (change,) = [row for row in rows if row["kind"] == "ProgramChange"]
        assert len(notes) == 3
        assert notes[0]["timeline_id"] != change["timeline_id"]
        write_midi(path, [])
        loader = PerformanceMidiLoader.from_registry(registry)
        assert list(loader.update(registry).items()) == [
            (change["timeline_id"], []),
            (notes[0]["timeline_id"], [row["id"] for row in notes]),
        ]
        (new_parse,) = loader.parses
        assert [
            (row["id"], row["timeline_id"], row["parse_id"])
            for row in registry.table.to_pylist()
        ] == [(change["id"], change["timeline_id"], new_parse.id)]
        assert [parse.id for parse in registry.parses] == [new_parse.id]

    def test_rows_without_a_locator_are_read_again(self, tmp_path: Path) -> None:
        path = write_midi(tmp_path / "a.mid", NOTES)
        timeline = ScoreMidiLoader(assign_note_ids=False).load(path).create_timeline()
        registry = timeline.registry
        rows = registry.table.to_pylist()
        assert [row["locator"] for row in rows] == [None, None, None]
        (target,) = {row["timeline_id"] for row in rows}
        unchanged = ScoreMidiLoader.from_registry(registry)
        assert unchanged.update(registry) == {target: []}
        assert registry.table.to_pylist() == rows

        write_midi(path, [NOTES[0], (480, 720, 65, 70), NOTES[2]])
        fresh = ScoreMidiLoader(assign_note_ids=False).load(path).create_timeline()
        expected = fresh.events.table.select(["id", "midi_pitch"]).to_pylist()
        loader = ScoreMidiLoader.from_registry(registry)
        assert loader.update(registry) == {target: [row["id"] for row in rows]}
        (new_parse,) = loader.parses
        timeline_rows = registry.table.to_pylist()
        assert [row["id"] for row in timeline_rows] == [row["id"] for row in expected]
        assert {row["parse_id"] for row in timeline_rows} == {new_parse.id}
        assert [parse.id for parse in registry.parses] == [new_parse.id]
        assert [row["midi_pitch"] for row in expected] == [60, 65, 67]
        assert (
            timeline.events.table.select(["id", "midi_pitch"]).to_pylist() == expected
        )

    def test_rows_of_another_file_are_refused(self, tmp_path: Path) -> None:
        path = write_midi(tmp_path / "a.mid", NOTES)
        other = write_midi(tmp_path / "b.mid", NOTES[:2])
        timeline = PerformanceMidiLoader().load(path).create_timeline()
        before = timeline.registry.table.to_pylist()
        loader = PerformanceMidiLoader().load(other)
        with pytest.raises(ValueError, match="match no timeline of the registry") as e:
            loader.update(timeline.registry)
        assert other.as_posix() in str(e.value)
        assert timeline.registry.table.to_pylist() == before


class TestFromRegistry:
    """A loader set up from a registry runs as its parses record."""

    def test_the_recorded_parameters(self, tmp_path: Path) -> None:
        path = write_midi(tmp_path / "a.mid", NOTES)
        registry = (
            PerformanceMidiLoader(include_controls=False)
            .load(path)
            .create_timeline()
            .registry
        )
        loader = PerformanceMidiLoader.from_registry(registry)
        assert loader._seed_config()["include_controls"] is False

    def test_other_parameters_are_refused(self, tmp_path: Path) -> None:
        path = write_midi(tmp_path / "a.mid", NOTES)
        registry = (
            PerformanceMidiLoader(include_controls=False)
            .load(path)
            .create_timeline()
            .registry
        )
        with pytest.raises(ValueError, match="include_controls"):
            PerformanceMidiLoader.from_registry(registry, include_controls=True)

    def test_no_source_of_the_class(self, tmp_path: Path) -> None:
        path = tmp_path / "events.csv"
        path.write_text("start,end\n0.5,1.0\n", encoding="utf-8")
        registry = CsvLoader().load(path).create_timeline().registry
        with pytest.raises(ValueError, match="no source file PerformanceMidiLoader"):
            PerformanceMidiLoader.from_registry(registry)

    def test_nothing_to_read_again(self) -> None:
        timeline = ContinuousLogicalTimeline(length=4, unit="quarters", uid="clt_a")
        with pytest.raises(RuntimeError, match="no load\\(\\) call"):
            PerformanceMidiLoader().update(timeline.registry)


class _TalkingLoader(EventLoader):
    """Logs and warns while it reads a file (README, "The messages given
    while a file is read are its parse's log")."""

    _default_unit = TimeUnit.ticks
    #: Read every file without a word (set by a test, the class kept).
    silent = False

    def _load_source(self, source: Path) -> tuple[dict[str, Any], dict[str, list[Any]]]:
        text = source.read_text()
        talk = logging.getLogger("timetoalign.loader.test")
        if text == "quiet" or self.silent:
            pass
        elif text == "lines":
            talk.warning("two\nlines")
        elif text == "repeat":
            for message in ("again", "again", "once", "again"):
                talk.warning(message)
        elif text == "filter":
            warnings.filterwarnings("ignore", message="added while reading")
        elif text == "malformed":
            talk.warning("bad %d", "x")
            talk.warning("after")
        else:
            talk.info(f"read {source.name}")
            talk.debug("detail")
            note_for_source(f"odd {source.name}", "UserWarning")
            warnings.warn(f"odd {source.name}", UserWarning, stacklevel=1)
            warnings.warn("foreign", DeprecationWarning, stacklevel=1)
            talk.warning("late")
            if text == "fail":
                raise ValueError("unreadable")
        return {"format": "talk"}, {
            "id": [f"{source.stem}_n"],
            "temporal_type": ["instant"],
            "event_type": ["Note"],
            "start": [0],
        }


#: Run with no logging configured: what reaches stderr through the last resort.
_UNCONFIGURED = """
import logging, sys
from pathlib import Path
from timetoalign.core import TimeUnit
from timetoalign.loader._source_log import log_for_source, source_log
from timetoalign.loader.base import EventLoader

talk = logging.getLogger("timetoalign.loader.test")


class Late(EventLoader):
    _default_unit = TimeUnit.ticks

    def _load_source(self, source):
        talk.info("read")
        talk.warning("late")
        return {}, {"id": ["n"], "temporal_type": ["instant"], "event_type": ["Note"],
                    "start": [0]}


path = Path(sys.argv[1])
path.write_text("talk")
talk.warning("outside")
(parse,) = Late().load(path).parses
with source_log() as outer:
    with source_log() as inner:
        talk.warning("inner")
        log_for_source(talk, logging.WARNING, "noted")
print(repr((parse.log, outer.text(), inner.text())))
logging.getLogger().addHandler(logging.StreamHandler(sys.stdout))
with source_log() as handled:
    talk.warning("handled")
print(repr(handled.text()))
"""


def _talking(tmp_path: Path, name: str, text: str = "talk") -> Path:
    path = tmp_path / name
    path.write_text(text)
    return path


def _logger_state() -> tuple[int, list[logging.Handler], bool]:
    logger = logging.getLogger("timetoalign")
    return logger.level, list(logger.handlers), logger.propagate


class TestTheLog:
    """Values in tests/loader/README.md, "The messages given while a file
    is read are its parse's log"."""

    def test_the_messages_in_order(
        self,
        tmp_path: Path,
        caplog: pytest.LogCaptureFixture,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        path = _talking(tmp_path, "a.txt")
        before = _logger_state()

        with caplog.at_level(logging.WARNING), pytest.warns(Warning) as shown:
            loader = _TalkingLoader().load(path)

        (parse,) = loader.parses
        assert parse.log == "UserWarning: odd a.txt\nWARNING: late"
        assert [r.getMessage() for r in caplog.records] == ["late"]
        assert [(str(w.message), w.category, w.filename) for w in shown] == [
            ("odd a.txt", UserWarning, __file__),
            ("foreign", DeprecationWarning, __file__),
        ]
        assert _logger_state() == before
        monkeypatch.setattr(_TalkingLoader, "silent", True)
        (plain,) = _TalkingLoader().load(path).parses
        assert (plain.log, plain.id) == (None, parse.id)
        timeline = loader.create_timeline()
        (held,) = timeline.registry.parses
        assert (held, held.log) == (parse, parse.log)

    def test_info_where_the_logger_gives_it(
        self, tmp_path: Path, caplog: pytest.LogCaptureFixture
    ) -> None:
        with caplog.at_level(logging.INFO, "timetoalign"), pytest.warns(Warning):
            loader = _TalkingLoader().load(_talking(tmp_path, "a.txt"))

        (parse,) = loader.parses
        assert parse.log == "INFO: read a.txt\nUserWarning: odd a.txt\nWARNING: late"
        assert [r.getMessage() for r in caplog.records] == ["read a.txt", "late"]

    def test_an_error_filter_raises_where_the_warning_is_issued(
        self, tmp_path: Path
    ) -> None:
        loader = _TalkingLoader()
        before = _logger_state()

        with warnings.catch_warnings():
            warnings.simplefilter("error")
            filters = warnings.filters
            entries = list(filters)
            with pytest.raises(UserWarning, match="^odd a.txt$"):
                loader.load(_talking(tmp_path, "a.txt"))
            assert warnings.filters is filters
            assert warnings.filters == entries

        assert loader._sources == []
        assert _logger_state() == before

    def test_an_ignored_warning_is_not_shown_but_logged(self, tmp_path: Path) -> None:
        with warnings.catch_warnings(record=True) as shown:
            warnings.simplefilter("ignore")
            loader = _TalkingLoader().load(_talking(tmp_path, "a.txt"))

        assert shown == []
        (parse,) = loader.parses
        assert parse.log == "UserWarning: odd a.txt\nWARNING: late"

    def test_a_filter_added_while_reading_stays(self, tmp_path: Path) -> None:
        with warnings.catch_warnings():
            filters = warnings.filters
            entries = list(filters)
            _TalkingLoader().load(_talking(tmp_path, "q.txt", "quiet"))
            assert (warnings.filters is filters, warnings.filters) == (True, entries)
            _TalkingLoader().load(_talking(tmp_path, "f.txt", "filter"))
            assert warnings.filters is filters
            assert [
                entry[1].pattern
                for entry in warnings.filters
                if entry[1] is not None and entry[1].pattern == "added while reading"
            ] == ["added while reading"]

    def test_nested_spans_keep_their_own_lines(self) -> None:
        talk = logging.getLogger("timetoalign.loader.test")
        before = _logger_state()

        with source_log() as outer:
            with source_log() as inner:
                talk.warning("inner message")
            talk.warning("after inner")

        assert inner.text() == "WARNING: inner message"
        assert outer.text() == "WARNING: inner message\nWARNING: after inner"
        assert _logger_state() == before

    def test_the_last_resort_prints_while_a_file_is_read(self, tmp_path: Path) -> None:
        env = {**os.environ, "PYTHONPATH": os.pathsep.join(sys.path)}
        done = subprocess.run(
            [sys.executable, "-c", _UNCONFIGURED, str(tmp_path / "a.txt")],
            capture_output=True,
            text=True,
            env=env,
            check=True,
        )

        assert done.stderr == "outside\nlate\ninner\nnoted\n"
        assert done.stdout == (
            repr(
                (
                    "WARNING: late",
                    "WARNING: inner\nWARNING: noted",
                    "WARNING: inner\nWARNING: noted",
                )
            )
            + "\nhandled\n'WARNING: handled'\n"
        )

    def test_a_noted_record_is_logged_once_and_plain(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        talk = logging.getLogger("timetoalign.loader.test")

        with caplog.at_level(logging.INFO, "timetoalign"), source_log() as log:
            log_for_source(talk, logging.INFO, "noted")
            talk.info("plain")

        assert log.text() == "INFO: noted\nINFO: plain"
        noted, plain = caplog.records
        assert (noted.getMessage(), set(vars(noted))) == ("noted", set(vars(plain)))

    def test_a_malformed_call_does_not_abort_the_read(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # Silences the report of the bad call, here and in pytest's own handler.
        monkeypatch.setattr(logging, "raiseExceptions", False)
        loader = _TalkingLoader().load(_talking(tmp_path, "m.txt", "malformed"))

        (parse,) = loader.parses
        assert (parse.log, len(loader.events)) == ("WARNING: after", 1)

    def test_a_repeated_message_is_one_line(self, tmp_path: Path) -> None:
        (parse,) = _TalkingLoader().load(_talking(tmp_path, "r.txt", "repeat")).parses

        assert parse.log == "WARNING: again (3 times)\nWARNING: once"

    def test_files_lines_and_reading_twice(self, tmp_path: Path) -> None:
        quiet = _talking(tmp_path, "q.txt", "quiet")
        lines = _talking(tmp_path, "l.txt", "lines")
        loader = _TalkingLoader().load(quiet, lines)

        assert [parse.log for parse in loader.parses] == [None, "WARNING: two\n  lines"]
        same = _TalkingLoader()
        same.load(lines)
        same.load(lines)
        (parse,) = same.parses
        assert parse.log == "WARNING: two\n  lines"
        assert parse.id == loader.parses[1].id

    def test_a_reading_that_raises(self, tmp_path: Path) -> None:
        before = _logger_state()

        with (
            pytest.warns(Warning, match="odd f.txt|foreign"),
            pytest.raises(ValueError, match="unreadable"),
        ):
            _TalkingLoader().load(_talking(tmp_path, "f.txt", "fail"))

        assert _logger_state() == before


class _TalkingJsonLoader(JsonLoader):
    """Logs ``late <name>`` before it reads a JSON file."""

    def _load_source(self, source: Any) -> Any:
        logging.getLogger("timetoalign.loader.test").warning(f"late {source.name}")
        return super()._load_source(source)


class _TalkingPartituraLoader(PartituraLoader):
    """Logs ``late <name>`` before it reads a score."""

    def _load_source(self, source: Any) -> Any:
        logging.getLogger("timetoalign.loader.test").warning(f"late {source.name}")
        return super()._load_source(source)


class TestTheLogReachesWhatIsHandedOut:
    """Values in tests/loader/README.md, "Every table a loader hands out
    carries the parse with its log"."""

    def test_events_store_and_package(self, tmp_path: Path) -> None:
        root = tmp_path / "package"
        (root / "sources").mkdir(parents=True)
        path = _talking(root / "sources", "a.txt")
        with pytest.warns(Warning):
            loader = _TalkingLoader().load(path)

        (parse,) = loader.parses
        assert parse.log == "UserWarning: odd a.txt\nWARNING: late"
        handed = [loader.events, loader.get_events(False), loader.store["events"]]
        assert [data.parses for data in handed] == [(parse,)] * 3
        assert [data.parses[0].log for data in handed] == [parse.log] * 3
        bundle = AlignmentBundle(id="piece")
        bundle.add_timeline(loader.create_timeline())
        package = Package()
        package.write_bundle(bundle, "a.tts.yaml")
        package.to_file(root / "package.yaml")
        rows = pq.read_table(root / "tables" / "parses").to_pylist()
        assert [(row["id"], row["log"]) for row in rows] == [(parse.id, parse.log)]

    def test_normalised_tables(self, tmp_path: Path) -> None:
        from tests.loader.format.test_json_loader import LOCATED

        path = tmp_path / "located.json"
        path.write_text(json.dumps(LOCATED), encoding="utf-8")
        loader = _TalkingJsonLoader(principal_keys=["audio"]).load(path)

        (parse,) = loader.parses
        assert parse.log == "WARNING: late located.json"
        held = loader.store["audio"].parses
        assert (held, held[0].log) == ((parse,), parse.log)

    def test_score_store_events_and_timeline(self, tmp_path: Path) -> None:
        path = tmp_path / "score.musicxml"
        path.write_text(SCORE_XML, encoding="utf-8")
        loader = _TalkingPartituraLoader().load(path)

        (parse,) = loader.parses
        assert parse.log == "WARNING: late score.musicxml"
        store = loader.store
        handed = [
            store.notes.parses,
            store.measures.parses,
            loader.events.parses,
            tuple(loader.create_timeline().registry.parses),
        ]
        assert handed == [(parse,)] * 4
        assert [held[0].log for held in handed] == [parse.log] * 4

        loader.to_parquet(tmp_path / "written")
        read = type(loader).from_parquet(tmp_path / "written")
        back = [tuple(read.parses), read.store.notes.parses, read.events.parses]
        assert back == [(parse,)] * 3
        assert [held[0].log for held in back] == [parse.log] * 3

    def test_matchfile_timelines_and_package(self, tmp_path: Path) -> None:
        root = tmp_path / "package"
        (root / "sources").mkdir(parents=True)
        vienna = root / "sources" / MATCH_FILE.name
        vienna.write_bytes(MATCH_FILE.read_bytes())
        text = MATCH_FILE.read_text(encoding="utf-8")
        first = "snote(n1,[B,n],3,0:1,0,1/8,-0.5000,0.0000,[v1,staff1])"
        last = "snote(n454,[E,n],3,21:1,0,1/4,40.0000,41.0000,[v4,staff2])"
        assert (text.count(first), text.count(last)) == (1, 1)
        added = "snote(n9001,[C,n],4,0:1,0,1/8,-0.5000,0.0000,[v1,staff1])-deletion.\n"
        moved = last.replace("40.0000,41.0000", "40.5000,41.5000")
        shifted = root / "sources" / "shifted.match"
        shifted.write_text(
            text.replace(first, added + first).replace(last, moved), encoding="utf-8"
        )
        log = (
            "WARNING: File 'shifted.match': snote 'n454' has onset 41 but timeline "
            "stores 81/2 — file rejected.\n"
            "WARNING: File 'shifted.match' rejected due to incompatible score "
            "coordinates."
        )

        loader = MatchfileLoader().load(vienna, shifted)

        plain, logged = loader.parses
        assert (plain.log, logged.log) == (None, log)
        score, performance = loader.create_timelines()
        assert [(p, p.log) for p in score.registry.parses] == [
            (plain, None),
            (logged, log),
        ]
        assert performance.registry.parses == [plain]
        package = Package()
        package.write_bundle(loader.create_bundle(), "match.tts.yaml")
        package.to_file(root / "package.yaml")
        rows = pq.read_table(root / "tables" / "parses").to_pylist()
        assert {row["id"]: row["log"] for row in rows} == {
            plain.id: None,
            logged.id: log,
        }
