"""Tests for MtdLoader: themes of the Musical Theme Dataset as an AlignmentBundle.

The corpus ``mtd`` holds ``MTD_sample.zip``: four themes in the layout of
the MTD archive, all sixteen files per theme, MTD's licensed files copied
and documented stand-ins for the others (the corpus README). Most tests read
it as it is; a test that needs a file MTD does not have changes a copy of
it. Every expected value is read off the corpus files by hand or chosen by
the test that changes a file; the validation logic is written down in
``tests/loader/alignment/README.md`` ("``MtdLoader`` validation logic").
"""

from __future__ import annotations

import csv
import json
import os
import re
import shutil
import zipfile
from fractions import Fraction
from pathlib import Path
from typing import Any

import mido
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq
import pytest
import timetoshare

from tests.helpers import steps
from tests.loader.minting import minted
from timetoalign import AlignmentBundle, MatchClaim
from timetoalign.alignment import Package
from timetoalign.core import CHUNK, NumberType, Provenance, TimeUnit
from timetoalign.core.ids import seed_from
from timetoalign.loader._sources import member_uri
from timetoalign.loader.alignment import EncodingPairing, MtdLoader
from timetoalign.loader.alignment.mtd import THEME_FILES
from timetoalign.loader.midi import ScoreMidiLoader
from timetoalign.testdata import ensure_data
from timetoalign.timelines import (
    ContinuousGraphicalTimeline,
    ContinuousLogicalTimeline,
    ContinuousPhysicalTimeline,
    DiscreteLogicalTimeline,
    UnknownLengthError,
)

#: The corpus: four themes, all sixteen files each.
SAMPLE = ensure_data("mtd") / "MTD_sample.zip"

PIANO = "Beethoven_Op002No1-01"
RELEASE_BRENDEL = "814c53fd-0732-4819-9753-4578f5ab992c"
RELEASE_ABBADO = "25f51187-906f-48fb-a16f-9e61520f2730"
TRACK_BRENDEL = (RELEASE_BRENDEL, "049", "Track01")
DOI = "https://doi.org/10.5334/tismir.68"
ZIP_URL = "https://www.audiolabs-erlangen.de/resources/MIR/MTD/MTD_1.0.0.zip"
STEM_0807 = "MTD0807_Beethoven_Op002No1-01"
STEM_1044 = "MTD1044_Beethoven_Op055-02"
ALIGNMENT_0807 = f"data_ALIGNMENT/{STEM_0807}.csv"

#: MTD0807's onsets in quarters and MIDI pitches, as its MIDI files hold them.
ONSETS_0807 = [
    Fraction(0),
    Fraction(1),
    Fraction(2),
    Fraction(3),
    Fraction(4),
    Fraction(5),
    Fraction(13, 2),
    Fraction(20, 3),
    Fraction(41, 6),
    Fraction(7),
]
PITCHES_0807 = [60, 65, 68, 72, 77, 80, 79, 77, 76, 77]

#: The same onsets in ticks, the MIDI files' own axis (480 per quarter).
TICKS_0807 = [0, 480, 960, 1440, 1920, 2400, 3120, 3200, 3280, 3360]

#: The labels of a theme's file timelines, in the order of create_timelines.
LABELS = [
    "EDM-orig MIDI",
    "EDM-orig PDF",
    "EDM-corr MIDI",
    "EDM-corr PDF",
    "SCORE Sibelius",
    "SCORE MusicXML",
    "SCORE MIDI",
    "SCORE PDF",
    "EDM-alig MIDI",
]

#: The files of MTD0807's timelines, by label, relative to the archive.
MEMBERS_0807 = {
    "EDM-orig MIDI": f"MTD/data_EDM-orig_MID/{STEM_0807}.mid",
    "EDM-orig CSV": f"MTD/data_EDM-orig_CSV/{STEM_0807}.csv",
    "EDM-orig PDF": f"MTD/data_EDM-orig_IMG/{STEM_0807}.pdf",
    "EDM-corr MIDI": f"MTD/data_EDM-corr_MID/{STEM_0807}.mid",
    "EDM-corr CSV": f"MTD/data_EDM-corr_CSV/{STEM_0807}.csv",
    "EDM-corr PDF": f"MTD/data_EDM-corr_IMG/{STEM_0807}.pdf",
    "SCORE Sibelius": f"MTD/data_SCORE_SIB/{STEM_0807}.sib",
    "SCORE MusicXML": f"MTD/data_SCORE_XML/{STEM_0807}.xml",
    "SCORE MIDI": f"MTD/data_SCORE_MID/{STEM_0807}.mid",
    "SCORE CSV": f"MTD/data_SCORE_CSV/{STEM_0807}.csv",
    "SCORE PDF": f"MTD/data_SCORE_IMG/{STEM_0807}.pdf",
    "EDM-alig MIDI": f"MTD/data_EDM-alig_MID/{STEM_0807}.mid",
    "EDM-alig CSV": f"MTD/data_EDM-alig_CSV/{STEM_0807}.csv",
}


# region The corpus and copies of it


def notes_of(path: Path) -> list[tuple[int, int, int]]:
    """The notes of a MIDI file as (onset, end, pitch) ticks, read with mido."""
    notes: list[tuple[int, int, int]] = []
    for track in mido.MidiFile(path).tracks:
        now = 0
        sounding: dict[int, int] = {}
        for message in track:
            now += message.time
            if message.type == "note_on" and message.velocity > 0:
                sounding[message.note] = now
            elif message.type in ("note_on", "note_off") and message.note in sounding:
                notes.append((sounding.pop(message.note), now, message.note))
    return sorted(notes)


def write_edm_shaped(path: Path, notes: list[tuple[int, int, int]]) -> None:
    """Write *notes* as MTD writes EDM-alig files, the track ending a tick after the last.

    Type 1, 480 ticks per quarter; a meta track (tempo 1,000,000 µs per
    quarter, MTD0807's 2/2 and A♭ major, ending at tick 1) and a note track
    (a program change, the notes at velocity 60 each ended by a note-on of
    velocity 0). Notes may overlap: the messages are written in the order
    of their ticks, at one tick the ends before the onsets, each kind in
    the order of *notes*.
    """
    meta = mido.MidiTrack(
        [
            mido.MetaMessage("set_tempo", tempo=1_000_000, time=0),
            mido.MetaMessage("time_signature", numerator=2, denominator=2, time=0),
            mido.MetaMessage("key_signature", key="Ab", time=0),
            mido.MetaMessage("end_of_track", time=1),
        ]
    )
    track = mido.MidiTrack([mido.Message("program_change", program=0, time=0)])
    messages = sorted(
        [(end, 0, index, pitch) for index, (_, end, pitch) in enumerate(notes)]
        + [(start, 1, index, pitch) for index, (start, _, pitch) in enumerate(notes)]
    )
    now = 0
    for tick, onset, _, pitch in messages:
        velocity = 60 if onset else 0
        track.append(
            mido.Message("note_on", note=pitch, velocity=velocity, time=tick - now)
        )
        now = tick
    track.append(mido.MetaMessage("end_of_track", time=1))
    midi = mido.MidiFile(type=1, ticks_per_beat=480)
    midi.tracks += [meta, track]
    midi.save(path)


@pytest.fixture(scope="module")
def archive() -> Path:
    """The corpus archive, read in place."""
    return SAMPLE


@pytest.fixture(scope="module")
def complete_folder(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """The corpus archive extracted: the folder holding ``MTD/``. Read only."""
    root = tmp_path_factory.mktemp("mtd") / "extracted"
    with zipfile.ZipFile(SAMPLE) as zipped:
        zipped.extractall(root)
    return root


@pytest.fixture
def folder(complete_folder: Path, tmp_path: Path) -> Path:
    """A copy of the extracted corpus, to change one file in."""
    copy = tmp_path / "extracted"
    shutil.copytree(complete_folder, copy)
    return copy


# endregion


# region Helpers


def exact(column: pa.ChunkedArray | pa.Array) -> list[Fraction | int]:
    """The exact values of a coordinate column: a struct's, an int column's own."""
    if pa.types.is_integer(column.type):
        return column.to_pylist()
    numerators = pc.struct_field(column, "numerator").to_pylist()
    denominators = pc.struct_field(column, "denominator").to_pylist()
    return [Fraction(n, d) for n, d in zip(numerators, denominators, strict=True)]


def read_from(timeline: Any, folder: str, stem: str = "") -> pa.Table:
    """A timeline's own events read from a file of *folder*, in the order it holds them.

    Told apart by the parse their registry rows name, whose source is the
    file (``…/<folder>/<stem>.<ext>``): a MIDI timeline holds its file's
    notes and the notes of the CSV note list describing it. With *stem*,
    only the file of that theme (a CD track holds several themes' notes).
    """
    parses = {
        parse.id
        for parse in timeline.registry.parses
        if parse.source is not None and f"/{folder}/{stem}" in parse.source
    }
    rows = timeline.registry.table
    ids = rows.filter(
        pc.and_(
            pc.equal(rows.column("timeline_id"), timeline.id),
            pc.is_in(rows.column("parse_id"), pa.array(sorted(parses), pa.string())),
        )
    ).column("id")
    table = timeline.get_events(include_children=False).table
    return table.filter(pc.is_in(table.column("id"), ids.combine_chunks()))


def read_from_midi(timeline: Any) -> pa.Table:
    """A MIDI timeline's own notes read from its MIDI file (parser ``ScoreMidiLoader``)."""
    parses = [p for p in timeline.registry.parses if p.parser == "ScoreMidiLoader"]
    assert len(parses) == 1, [p.source for p in timeline.registry.parses]
    folder = parses[0].source.rsplit("/", 2)[-2]
    return read_from(timeline, folder)


def by_label(timelines: list[Any], theme: str = "B689 (MTD 0807)") -> dict[str, Any]:
    """A theme's file timelines by label, and its excerpt under ``excerpt``."""
    found = {
        timeline.name.removeprefix(f"{theme}, "): timeline
        for timeline in timelines
        if timeline.name.startswith(f"{theme}, ")
    }
    for track in timelines:
        for uid in track.list_children():
            child = track.get_child(uid)
            if child.name == f"Theme {theme}":
                found["excerpt"] = child
    return found


def length(timeline: Any) -> Fraction | float | None:
    """A timeline's length value, None when unknown."""
    return None if timeline.length is None else timeline.length.value


def children(timeline: Any) -> list[Any]:
    """A timeline's children."""
    return [timeline.get_child(uid) for uid in timeline.list_children()]


def claims_of(loader: MtdLoader) -> list[dict[str, Any]]:
    """The loader's claims as rows of the MatchClaim table."""
    return loader.get_field(MatchClaim).table.to_pylist()


def projections_of(timeline: Any) -> list[dict[str, Any]]:
    """A timeline's own Projection rows (not its children's), in the order it holds them."""
    table = timeline.get_events(include_children=False).table
    return table.filter(pc.equal(table.column("event_type"), "Projection")).to_pylist()


def spans(timeline: Any) -> list[tuple[float, float | None, str]]:
    """A timeline's own Projections as (start, end or None, the note's ID), in its order."""
    return [
        (
            row["start"]["value"],
            row["end"] and row["end"]["value"],
            row["projection_of"]["event_id"],
        )
        for row in projections_of(timeline)
    ]


def projection_ids(timeline: Any) -> list[str]:
    """The IDs of a timeline's Projections, in the order it holds them."""
    return [row["id"] for row in projections_of(timeline)]


def registry_of(timeline: Any) -> pa.Table:
    """The registry rows of a timeline's own Projections, in the order it holds them."""
    rows = timeline.registry.table
    return rows.filter(
        pc.and_(
            pc.equal(rows.column("kind"), "Projection"),
            pc.equal(rows.column("timeline_id"), timeline.id),
        )
    )


def locators_of(timeline: Any) -> list[Any]:
    """The locators of a timeline's own Projections, in the order it holds them."""
    return registry_of(timeline).column("locator").to_pylist()


def excerpts(loader: MtdLoader, timelines: list[Any]) -> list[Any]:
    """The excerpts: the children of the CD tracks, which lead *timelines*."""
    return [
        child for track in timelines[: len(loader.tracks)] for child in children(track)
    ]


def holders(loader: MtdLoader, timelines: list[Any]) -> list[Any]:
    """The timelines holding Projections: the CD tracks, then the excerpts."""
    return [*timelines[: len(loader.tracks)], *excerpts(loader, timelines)]


def alignment_rows(archive: Path, stem: str) -> list[str]:
    """The rows of a theme's alignment file, as the archive holds them, header dropped."""
    text = zipfile.Path(archive, f"MTD/data_ALIGNMENT/{stem}.csv").read_text()
    lines = text.splitlines()
    assert lines[0] == '"MID";"WAV"'
    return [line for line in lines[1:] if line]


def ungrouped_bundle(loader: MtdLoader) -> AlignmentBundle:
    """The loader's timelines and claims in a bundle without the groups."""
    bundle = AlignmentBundle(name="ungrouped")
    for timeline in loader.create_timelines():
        bundle.add_timeline(timeline)
    bundle.add_match_claim_field(loader.get_field(MatchClaim))
    return bundle


def edit(folder: Path, member: str, old: str, new: str) -> None:
    """Replace *old* by *new* in one file of the folder copy."""
    path = folder / "MTD" / member
    text = path.read_text(encoding="utf-8")
    assert old in text
    path.write_text(text.replace(old, new, 1), encoding="utf-8")


# endregion


# region One timeline per file


class TestFileTimelines:
    """Ten timelines per theme, one per file but the CSVs, each as long as its file states."""

    def test_ten_timelines_of_mtd0807(self, archive: Path) -> None:
        loader = MtdLoader.from_file(archive, themes=["MTD0807"])
        track, *files = loader.create_timelines()
        assert [timeline.name for timeline in files] == [
            f"B689 (MTD 0807), {label}" for label in LABELS
        ]
        assert [child.name for child in children(track)] == ["Theme B689 (MTD 0807)"]
        axes = [
            (type(timeline), timeline.unit, timeline.number_type) for timeline in files
        ]
        midi = (DiscreteLogicalTimeline, TimeUnit.ticks, NumberType.int)
        score = (ContinuousLogicalTimeline, TimeUnit.quarters, NumberType.fraction)
        pdf = (ContinuousGraphicalTimeline, TimeUnit.points, NumberType.float)
        assert axes[:4] == [midi, pdf, midi, pdf]
        assert axes[4:] == [score, score, midi, pdf, midi]
        assert [timeline.id.split("_")[0] for timeline in files] == [
            "dlt", "cgt", "dlt", "cgt", "clt", "clt", "dlt", "cgt", "dlt",
        ]  # fmt: skip
        assert not any(isinstance(t, ContinuousPhysicalTimeline) for t in files)

    def test_lengths_of_mtd0807(self, archive: Path) -> None:
        timelines = MtdLoader.from_file(archive, themes=["MTD0807"]).create_timelines()
        lengths = {label: length(t) for label, t in by_label(timelines).items()}
        assert lengths == {
            "EDM-orig MIDI": 3839,
            "EDM-orig PDF": None,
            "EDM-corr MIDI": 3840,
            "EDM-corr PDF": None,
            "SCORE Sibelius": None,
            "SCORE MusicXML": Fraction(9),
            "SCORE MIDI": 3840,
            "SCORE PDF": None,
            "EDM-alig MIDI": 1369,
            "excerpt": 2.8,
        }
        assert all(
            type(value) is int
            for label, value in lengths.items()
            if label.endswith("MIDI")
        )
        assert isinstance(lengths["SCORE MusicXML"], Fraction)
        midis = [label for label in lengths if label.endswith("MIDI")]
        assert [by_label(timelines)[label].is_locked for label in midis] == [True] * 4

    def test_lengths_of_every_theme(self, archive: Path) -> None:
        timelines = MtdLoader.from_file(archive).create_timelines()
        assert len(timelines) == 3 + 4 * 9
        expected = {
            "B689 (MTD 0807)": (3839, 3840, 3840, 1369, Fraction(9), 2.8),
            "B690 (MTD 0808)": (7679, 7680, 7680, 2185, Fraction(17), 4.5),
            "B926 (MTD 1044)": (2399, 2400, 2400, 3817, Fraction(6), 7.9),
            "B962 (MTD 1080)": (7679, 7680, 7680, 2689, Fraction(17), 5.55),
        }
        for theme, (orig, corr, score, alig, xml, excerpt) in expected.items():
            found = by_label(timelines, theme)
            assert [
                length(found[label])
                for label in (
                    "EDM-orig MIDI",
                    "EDM-corr MIDI",
                    "SCORE MIDI",
                    "EDM-alig MIDI",
                    "SCORE MusicXML",
                    "excerpt",
                )
            ] == [orig, corr, score, alig, xml, excerpt], theme

    def test_every_midi_timeline_holds_its_notes(self, archive: Path) -> None:
        timelines = MtdLoader.from_file(archive, themes=["MTD0807"]).create_timelines()
        found = by_label(timelines)
        for label in ("EDM-orig MIDI", "EDM-corr MIDI", "SCORE MIDI", "EDM-alig MIDI"):
            table = read_from_midi(found[label])
            assert table.column("midi_pitch").to_pylist() == PITCHES_0807, label
        for label in ("EDM-orig MIDI", "EDM-corr MIDI", "SCORE MIDI"):
            table = read_from_midi(found[label])
            assert exact(table.column("start")) == TICKS_0807, label
        alig = read_from_midi(found["EDM-alig MIDI"])
        assert exact(alig.column("start")) == [
            62,
            218,
            361,
            512,
            667,
            822,
            1027,
            1058,
            1098,
            1130,
        ]
        assert exact(alig.column("end"))[-1] == 1368
        for label in ("EDM-orig PDF", "SCORE MusicXML", "SCORE Sibelius", "SCORE PDF"):
            assert found[label].get_events().table.num_rows == 0

    def test_file_timelines_are_roots(self, archive: Path) -> None:
        loader = MtdLoader.from_file(archive, themes=["MTD0807"])
        track, *files = loader.create_timelines()
        (excerpt,) = children(track)
        assert [child.name for child in children(excerpt)] == []
        assert loader.create_bundle().timeline_ids[:10] == [
            track.id,
            *(timeline.id for timeline in files),
        ]


# endregion


# region Children through which a longer member takes part


class TestParticipation:
    """The longer of two members of known length takes part through a child."""

    def test_the_children_of_every_theme(self, archive: Path) -> None:
        timelines = MtdLoader.from_file(archive).create_timelines()
        found = {
            theme: by_label(timelines, theme)
            for theme in (
                "B689 (MTD 0807)",
                "B690 (MTD 0808)",
                "B926 (MTD 1044)",
                "B962 (MTD 1080)",
            )
        }
        spans = {
            (theme, label): [
                (child.name, length(child), child.number_type)
                for child in children(timeline)
            ]
            for theme, labels in found.items()
            for label, timeline in labels.items()
            if label != "excerpt" and children(timeline)
        }
        assert spans == {
            ("B689 (MTD 0807)", "EDM-alig MIDI"): [
                (
                    "B689 (MTD 0807), EDM-alig MIDI, span of the excerpt",
                    1344,
                    NumberType.int,
                )
            ],
            ("B689 (MTD 0807)", "SCORE MusicXML"): [
                (
                    "B689 (MTD 0807), SCORE MusicXML, span of the SCORE MIDI",
                    Fraction(8),
                    NumberType.fraction,
                )
            ],
            ("B690 (MTD 0808)", "EDM-alig MIDI"): [
                (
                    "B690 (MTD 0808), EDM-alig MIDI, span of the excerpt",
                    2160,
                    NumberType.int,
                )
            ],
            ("B690 (MTD 0808)", "SCORE MusicXML"): [
                (
                    "B690 (MTD 0808), SCORE MusicXML, span of the SCORE MIDI",
                    Fraction(16),
                    NumberType.fraction,
                )
            ],
            ("B926 (MTD 1044)", "EDM-alig MIDI"): [
                (
                    "B926 (MTD 1044), EDM-alig MIDI, span of the excerpt",
                    3792,
                    NumberType.int,
                )
            ],
            ("B926 (MTD 1044)", "SCORE MusicXML"): [
                (
                    "B926 (MTD 1044), SCORE MusicXML, span of the SCORE MIDI",
                    Fraction(5),
                    NumberType.fraction,
                )
            ],
            ("B962 (MTD 1080)", "EDM-alig MIDI"): [
                (
                    "B962 (MTD 1080), EDM-alig MIDI, span of the excerpt",
                    2664,
                    NumberType.int,
                )
            ],
            ("B962 (MTD 1080)", "SCORE MusicXML"): [
                (
                    "B962 (MTD 1080), SCORE MusicXML, span of the SCORE MIDI",
                    Fraction(16),
                    NumberType.fraction,
                )
            ],
        }
        for labels in found.values():
            assert children(labels["excerpt"]) == []
            for timeline in labels.values():
                for child in children(timeline):
                    assert timeline.get_child_offset(child.id).value == 0

    def test_an_excerpt_longer_than_its_midi(self, folder: Path) -> None:
        edit(
            folder,
            f"data_META/{STEM_0807}.json",
            '"EndTime": "00:03"',
            '"EndTime": "00:04"',
        )
        timelines = MtdLoader.from_file(folder, themes=["MTD0807"]).create_timelines()
        found = by_label(timelines)
        assert length(found["excerpt"]) == 3.8
        (child,) = children(found["excerpt"])
        assert child.name == "Theme B689 (MTD 0807), span of the EDM-alig MIDI"
        assert length(child) == 2.8520833333333333
        assert child.number_type == NumberType.float
        assert found["excerpt"].get_child_offset(child.id).value == 0.0
        assert children(found["EDM-alig MIDI"]) == []

    def test_a_midi_longer_than_its_musicxml(self, folder: Path) -> None:
        path = folder / f"MTD/data_SCORE_XML/{STEM_1044}.xml"
        text = path.read_text(encoding="utf-8")
        start = text.index('<measure number="3">')
        end = text.index("</measure>", start) + len("</measure>")
        path.write_text(text[:start] + text[end:], encoding="utf-8")
        loader = MtdLoader.from_file(folder, themes=["MTD1044"])
        timelines = loader.create_timelines()
        found = by_label(timelines, "B926 (MTD 1044)")
        assert length(found["SCORE MusicXML"]) == Fraction(4)
        assert length(found["SCORE MIDI"]) == 2400
        assert children(found["SCORE MusicXML"]) == []
        (child,) = children(found["SCORE MIDI"])
        assert child.name == "B926 (MTD 1044), SCORE MIDI, span of the SCORE MusicXML"
        assert length(child) == 1920
        assert child.number_type == NumberType.int
        assert found["SCORE MIDI"].get_child_offset(child.id).value == 0
        score = loader.create_groups(timelines)[2]
        assert score.timeline_ids == [
            found["SCORE Sibelius"].id,
            found["SCORE MusicXML"].id,
            child.id,
            found["SCORE PDF"].id,
        ]

    @pytest.mark.parametrize(
        ("end_time", "excerpt", "ticks"),
        [("00:02.9033", 2.7033, 1298), ("00:02.896875", 2.696875, 1294)],
        ids=["nearer-tick", "tie-to-even"],
    )
    def test_a_span_between_two_ticks(
        self, folder: Path, end_time: str, excerpt: float, ticks: int
    ) -> None:
        edit(
            folder,
            f"data_META/{STEM_0807}.json",
            '"EndTime": "00:03"',
            f'"EndTime": "{end_time}"',
        )
        found = by_label(
            MtdLoader.from_file(folder, themes=["MTD0807"]).create_timelines()
        )
        assert length(found["excerpt"]) == excerpt
        (child,) = children(found["EDM-alig MIDI"])
        assert child.name == "B689 (MTD 0807), EDM-alig MIDI, span of the excerpt"
        assert length(child) == ticks
        assert type(length(child)) is int

    def test_equal_lengths_take_part_whole(self, folder: Path) -> None:
        notes = notes_of(folder / f"MTD/data_EDM-alig_MID/{STEM_0807}.mid")
        last = notes[-1]
        notes[-1] = (last[0], 1343, last[2])
        write_edm_shaped(folder / f"MTD/data_EDM-alig_MID/{STEM_0807}.mid", notes)
        loader = MtdLoader.from_file(folder, themes=["MTD0807"])
        timelines = loader.create_timelines()
        found = by_label(timelines)
        assert length(found["EDM-alig MIDI"]) == 1344
        assert children(found["EDM-alig MIDI"]) == []
        assert children(found["excerpt"]) == []
        alig = loader.create_groups(timelines)[3]
        assert alig.timeline_ids == [found["excerpt"].id, found["EDM-alig MIDI"].id]


# endregion


# region Groups


class TestGroups:
    """Four groups per theme, one per encoding."""

    def test_the_groups_of_mtd0807(self, archive: Path) -> None:
        loader = MtdLoader.from_file(archive, themes=["MTD0807"])
        timelines = loader.create_timelines()
        found = by_label(timelines)
        groups = loader.create_groups(timelines)
        assert [group.name for group in groups] == [
            "B689 (MTD 0807), EDM-orig",
            "B689 (MTD 0807), EDM-corr",
            "B689 (MTD 0807), SCORE",
            "B689 (MTD 0807), EDM-alig",
        ]
        (xml_span,) = children(found["SCORE MusicXML"])
        (alig_span,) = children(found["EDM-alig MIDI"])
        expected = [
            [found["EDM-orig MIDI"], found["EDM-orig PDF"]],
            [found["EDM-corr MIDI"], found["EDM-corr PDF"]],
            [
                found["SCORE Sibelius"],
                xml_span,
                found["SCORE MIDI"],
                found["SCORE PDF"],
            ],
            [found["excerpt"], alig_span],
        ]
        for group, members in zip(groups, expected, strict=True):
            assert group.timeline_ids == [member.id for member in members]
            assert all(group.get_timeline(member.id) is member for member in members)

    def test_the_groups_of_every_theme(self, archive: Path) -> None:
        loader = MtdLoader.from_file(archive)
        groups = loader.create_groups()
        assert len(groups) == 16
        assert [group.name for group in groups[4:8]] == [
            "B690 (MTD 0808), EDM-orig",
            "B690 (MTD 0808), EDM-corr",
            "B690 (MTD 0808), SCORE",
            "B690 (MTD 0808), EDM-alig",
        ]
        assert [group.n_timelines for group in groups] == [2, 2, 4, 2] * 4

    def test_the_bundle_holds_the_groups(self, archive: Path) -> None:
        loader = MtdLoader.from_file(archive, themes=["MTD0807"])
        bundle = loader.create_bundle()
        groups = loader.create_groups()
        assert list(bundle.groups) == [group.id for group in groups]
        for group in groups:
            assert bundle.groups[group.id].timeline_ids == group.timeline_ids
            assert bundle.groups[group.id].name == group.name

    def test_positions_convert_without_a_stretch(self, archive: Path) -> None:
        loader = MtdLoader.from_file(archive, themes=["MTD0807"])
        timelines = loader.create_timelines()
        found = by_label(timelines)
        excerpt = found["excerpt"]
        (span,) = children(found["EDM-alig MIDI"])
        assert span.length.value == 1344
        assert excerpt.length.value == 2.8
        # The EDM-alig group holds these two alone: both of known length.
        pair = loader.create_groups(timelines)[3]
        assert pair.timeline_ids == [excerpt.id, span.id]

        def ticks(seconds: float) -> int:
            return pair.get_timestamp_at(seconds, excerpt.id).get_coordinate_for(
                span.id, format="int"
            )

        def seconds(tick: int) -> float:
            return pair.get_timestamp_at(tick, span.id).get_coordinate_for(
                excerpt.id, format="float"
            )

        # Start and end meet exactly; a position between them carries the
        # rounding of the float axis, never a stretch of either member.
        assert ticks(0.0) == 0
        assert ticks(1.4) == 672
        assert ticks(2.8) == 1344
        assert ticks(1.0) == 480
        assert seconds(1344) == 2.8
        assert seconds(480) == 0.9999999999999999
        assert seconds(1120) == 2.333333333333333

    def test_a_member_of_unknown_length_stops_conversion(self, archive: Path) -> None:
        loader = MtdLoader.from_file(archive, themes=["MTD0807"])
        timelines = loader.create_timelines()
        found = by_label(timelines)
        corr = loader.create_groups(timelines)[1]
        with pytest.raises(UnknownLengthError, match=found["EDM-corr PDF"].id):
            corr.get_timestamp_at(480, found["EDM-corr MIDI"].id)
        bundle = loader.create_bundle()
        corr_id = claims_of(loader)[0]["nodes"][0]["timeline_id"]
        with pytest.raises(UnknownLengthError, match="is unknown"):
            bundle.get_matchstamp_at(3200, corr_id)


# endregion


# region Statements


def item(member: str) -> dict[str, Any]:
    """The item a timeline names: *member* of the MTD archive."""
    return {
        "type": ["melod:Item"],
        "label": member,
        "schema:isPartOf": [{"id": ZIP_URL}],
    }


RENDERING = "made from the encoding's MIDI file, as MTD's paper states"
EXPORT = "exported from the Sibelius file, as MTD's paper states"
ALIGNED = "aligned to the excerpt by data_ALIGNMENT, as MTD's paper states"


def listed_item(member: str, source: str, note: str) -> dict[str, Any]:
    """The item of a CSV note list, stating the timeline *source* it was made from."""
    reference = {"id": f"#{source}"}
    return {
        **item(member),
        "dcterms:source": [reference],
        "provenance": [
            {
                "property": "dcterms:source",
                "value": reference,
                "method": "imported",
                "basis": [DOI],
                "note": note,
            }
        ],
    }


class TestStatements:
    """Each timeline names its file; derivations, theme and excerpt statements."""

    def test_every_timeline_names_its_file(self, archive: Path) -> None:
        timelines = MtdLoader.from_file(archive, themes=["MTD0807"]).create_timelines()
        found = by_label(timelines)
        members = {
            **{label: MEMBERS_0807[label] for label in LABELS},
            "excerpt": f"MTD/data_AUDIO/{STEM_0807}.wav",
        }
        assert {
            label: timeline.statements["lrmoo:R7i_is_exemplified_by"]
            for label, timeline in found.items()
        } == {label: [item(member)] for label, member in members.items()}
        for label, timeline in found.items():
            entries = [
                entry
                for entry in timeline.provenance
                if entry["property"] == "lrmoo:R7i_is_exemplified_by"
            ]
            assert [(e["method"], e["basis"], e["note"]) for e in entries] == [
                ("imported", [DOI], f"MTD 1.0.0 {members[label]}")
            ], label
        for timeline in found.values():
            for child in children(timeline):
                assert child.statements == {}

    def test_derivations(self, archive: Path) -> None:
        timelines = MtdLoader.from_file(archive, themes=["MTD0807"]).create_timelines()
        found = by_label(timelines)
        derived = {
            label: timeline.statements.get("dcterms:source")
            for label, timeline in found.items()
        }
        ids = {label: timeline.id for label, timeline in found.items()}

        def ref(label: str) -> list[dict[str, str]]:
            return [{"id": f"#{ids[label]}"}]

        assert derived == {
            "EDM-orig MIDI": None,
            "EDM-orig PDF": ref("EDM-orig MIDI"),
            "EDM-corr MIDI": ref("EDM-orig MIDI"),
            "EDM-corr PDF": ref("EDM-corr MIDI"),
            "SCORE Sibelius": None,
            "SCORE MusicXML": ref("SCORE Sibelius"),
            "SCORE MIDI": ref("SCORE Sibelius"),
            "SCORE PDF": ref("SCORE Sibelius"),
            "EDM-alig MIDI": ref("EDM-corr MIDI"),
            "excerpt": None,
        }
        notes = {
            label: [
                (entry["method"], entry["basis"], entry["note"])
                for entry in timeline.provenance
                if entry["property"] == "dcterms:source"
            ]
            for label, timeline in found.items()
            if derived[label] is not None
        }
        export, rendering, aligned = EXPORT, RENDERING, ALIGNED
        assert notes == {
            "EDM-orig PDF": [("imported", [DOI], rendering)],
            "EDM-corr MIDI": [
                (
                    "imported",
                    [DOI],
                    "MTD's correction of the EDM encoding, as MTD's paper states",
                )
            ],
            "EDM-corr PDF": [("imported", [DOI], rendering)],
            "SCORE MusicXML": [("imported", [DOI], export)],
            "SCORE MIDI": [("imported", [DOI], export)],
            "SCORE PDF": [("imported", [DOI], export)],
            "EDM-alig MIDI": [("imported", [DOI], aligned)],
        }

    def test_each_note_list_is_stated_where_its_notes_lie(self, archive: Path) -> None:
        timelines = MtdLoader.from_file(archive, themes=["MTD0807"]).create_timelines()
        found = by_label(timelines)
        ids = {label: timeline.id for label, timeline in found.items()}
        expected = {
            "EDM-orig MIDI": ("EDM-orig CSV", "EDM-orig MIDI", RENDERING),
            "EDM-corr MIDI": ("EDM-corr CSV", "EDM-corr MIDI", RENDERING),
            "SCORE MIDI": ("SCORE CSV", "SCORE Sibelius", EXPORT),
            "excerpt": ("EDM-alig CSV", "EDM-corr MIDI", ALIGNED),
        }
        assert {
            label: timeline.statements["dcterms:hasPart"]
            for label, timeline in found.items()
            if "dcterms:hasPart" in timeline.statements
        } == {
            label: [listed_item(MEMBERS_0807[listed], ids[source], note)]
            for label, (listed, source, note) in expected.items()
        }
        for label, (listed, _, _) in expected.items():
            assert [
                (entry["method"], entry["basis"], entry["note"])
                for entry in found[label].provenance
                if entry["property"] == "dcterms:hasPart"
            ] == [("imported", [DOI], f"MTD 1.0.0 {MEMBERS_0807[listed]}")], label

    def test_the_theme_is_stated_on_the_derivation_roots(self, archive: Path) -> None:
        timelines = MtdLoader.from_file(archive, themes=["MTD0807"]).create_timelines()
        found = by_label(timelines)
        theme = {
            "melod:hasIdentifier": [
                {
                    "type": ["melod:Identifier"],
                    "rdfs:label": ["MTD"],
                    "owl:hasValue": ["0807"],
                },
                {
                    "type": ["melod:Identifier"],
                    "rdfs:label": ["Barlow and Morgenstern"],
                    "owl:hasValue": ["B689"],
                },
            ],
            "schema:isPartOf": [{"label": "Beethoven Op002No1-01"}],
        }
        orig = found["EDM-orig MIDI"]
        assert orig.statements == {
            "lrmoo:R7i_is_exemplified_by": [item(MEMBERS_0807["EDM-orig MIDI"])],
            "dcterms:hasPart": [
                listed_item(MEMBERS_0807["EDM-orig CSV"], orig.id, RENDERING)
            ],
            **theme,
        }
        assert found["SCORE Sibelius"].statements == {
            "lrmoo:R7i_is_exemplified_by": [item(MEMBERS_0807["SCORE Sibelius"])],
            **theme,
        }
        for label in ("EDM-orig MIDI", "SCORE Sibelius"):
            assert {
                entry["note"]
                for entry in found[label].provenance
                if entry["property"] in theme
            } == {f"MTD 1.0.0 data_META/{STEM_0807}.json"}
        stating = {
            label
            for label, timeline in found.items()
            if "schema:isPartOf" in timeline.statements
            or "melod:hasIdentifier" in timeline.statements
        }
        assert stating == {"EDM-orig MIDI", "SCORE Sibelius"}

    def test_the_excerpt_statements(self, archive: Path) -> None:
        timelines = MtdLoader.from_file(archive, themes=["MTD0807"]).create_timelines()
        found = by_label(timelines)
        excerpt = found["excerpt"]
        assert excerpt.statements == {
            "lrmoo:R7i_is_exemplified_by": [item(f"MTD/data_AUDIO/{STEM_0807}.wav")],
            "dcterms:hasPart": [
                listed_item(
                    MEMBERS_0807["EDM-alig CSV"], found["EDM-corr MIDI"].id, ALIGNED
                )
            ],
            "rdfs:comment": [
                "MTD's MidiTransposition: 0 semitones, the recording against the "
                "symbolic encodings"
            ],
            "dcterms:rights": [{"id": "http://rightsstatements.org/vocab/InC/1.0/"}],
            "dcterms:accessRights": [
                {"id": "http://purl.org/coar/access_right/c_14cb"}
            ],
        }
        assert {
            (entry["method"], tuple(entry["basis"]), entry["note"])
            for entry in excerpt.provenance
            if entry["property"]
            not in ("lrmoo:R7i_is_exemplified_by", "dcterms:hasPart")
        } == {("imported", (DOI,), f"MTD 1.0.0 data_META/{STEM_0807}.json")}

    def test_a_transposition_of_five_semitones(self, archive: Path) -> None:
        timelines = MtdLoader.from_file(archive, themes=["MTD1080"]).create_timelines()
        excerpt = by_label(timelines, "B962 (MTD 1080)")["excerpt"]
        assert excerpt.statements["rdfs:comment"] == [
            "MTD's MidiTransposition: 5 semitones, the recording against the "
            "symbolic encodings"
        ]

    def test_a_transposition_of_one_semitone(self, folder: Path) -> None:
        edit(
            folder,
            f"data_META/{STEM_0807}.json",
            '"MidiTransposition": "0"',
            '"MidiTransposition": "-1"',
        )
        timelines = MtdLoader.from_file(folder, themes=["MTD0807"]).create_timelines()
        assert by_label(timelines)["excerpt"].statements["rdfs:comment"] == [
            "MTD's MidiTransposition: -1 semitone, the recording against the "
            "symbolic encodings"
        ]


# endregion


# region The notes


class TestNotes:
    """The notes of a MIDI file, on its ticks."""

    def test_notes_of_mtd0807(self, archive: Path) -> None:
        loader = MtdLoader.from_file(archive, themes=["MTD0807"])
        score = by_label(loader.create_timelines())["EDM-corr MIDI"]
        assert length(score) == 3840
        table = read_from_midi(score)
        assert exact(table.column("start")) == TICKS_0807
        assert exact(table.column("end")) == [
            479,
            959,
            1439,
            1919,
            2399,
            3119,
            3199,
            3279,
            3359,
            3839,
        ]
        assert table.column("midi_pitch").to_pylist() == PITCHES_0807
        assert table.column("velocity").to_pylist() == [60] * 10
        assert table.column("event_type").to_pylist() == ["MidiNote"] * 10
        rows = claims_of(loader)
        assert [row["nodes"][0]["event_id"] for row in rows] == table.column(
            "id"
        ).to_pylist()
        assert exact(pa.array([row["nodes"][0]["start"] for row in rows])) == exact(
            table.column("start")
        )

    def test_sixths_of_mtd1044(self, archive: Path) -> None:
        loader = MtdLoader.from_file(archive, themes=["MTD1044"])
        score = by_label(loader.create_timelines(), "B926 (MTD 1044)")["EDM-corr MIDI"]
        assert exact(read_from_midi(score).column("start")) == [
            0,
            480,
            960,
            1520,
            1600,
            1680,
            1760,
            1840,
            1920,
            2040,
        ]


# endregion


class TestMusicXmlParse:
    """The MusicXML file read for its length keeps its parse."""

    SHORT = (
        "UserWarning: Floating measures that do not add up to their bars:\n"
        "    short: measure '2' (number 2) ends 11/6 quarters into a bar of 2, and "
        "measure '3' (number 3), which it leads to, does not complete the bar"
    )

    def test_every_score_timeline_holds_its_parse(self, archive: Path) -> None:
        timelines = MtdLoader.from_file(archive).create_timelines()
        stems = {
            "B689 (MTD 0807)": STEM_0807,
            "B690 (MTD 0808)": "MTD0808_Beethoven_Op002No1-01",
            "B926 (MTD 1044)": STEM_1044,
            "B962 (MTD 1080)": "MTD1080_Beethoven_Op067-04",
        }
        for theme, stem in stems.items():
            found = by_label(timelines, theme)
            score = found.pop("SCORE MusicXML")
            member = zipfile.Path(archive, at=f"MTD/data_SCORE_XML/{stem}.xml")
            assert [
                (parse.parser, parse.source, parse.log)
                for parse in score.registry.parses
            ] == [("PartituraLoader", member_uri(member), None)]
            assert len(score.registry) == 0
            assert [
                parse.parser
                for timeline in found.values()
                for parse in timeline.registry.parses
                if parse.parser == "PartituraLoader"
            ] == []

    def test_a_short_bar_reaches_the_score_timeline(self, folder: Path) -> None:
        path = folder / f"MTD/data_SCORE_XML/{STEM_1044}.xml"
        text = path.read_text(encoding="utf-8")
        last = (
            "   <note><pitch><step>B</step><octave>4</octave></pitch>"
            "<duration>80</duration><voice>1</voice></note>\n"
        )
        assert text.count(last) == 1
        path.write_text(text.replace(last, ""), encoding="utf-8")

        with pytest.warns(UserWarning, match="Floating measures"):
            loader = MtdLoader.from_file(folder, themes=["MTD1044"])
        score = by_label(loader.create_timelines(), "B926 (MTD 1044)")["SCORE MusicXML"]

        (parse,) = score.registry.parses
        assert (parse.parser, parse.source, parse.log) == (
            "PartituraLoader",
            path.as_posix(),
            self.SHORT,
        )
        assert parse in loader.parses
        assert length(score) == Fraction(35, 6)


class TestMidiFilesOnTicks:
    """A MIDI file's timeline is the one the MIDI loader builds, quarters a C-Map away."""

    def test_the_midi_loaders_timeline(self, archive: Path) -> None:
        loader = MtdLoader.from_file(archive, themes=["MTD0807"])
        found = by_label(loader.create_timelines())
        member = zipfile.Path(archive, at=MEMBERS_0807["EDM-corr MIDI"])
        alone = ScoreMidiLoader(parser="mido").load(member)
        corr = found["EDM-corr MIDI"]
        assert read_from_midi(corr).column("id").to_pylist() == (
            alone.events.table.column("id").to_pylist()
        )
        rows = corr.registry.table
        parse, listed = corr.registry.parses
        assert (parse.parser, parse.source) == (
            "ScoreMidiLoader",
            member_uri(member),
        )
        # The timeline holds the notes of its CSV note list too, under its parse.
        assert (listed.parser, listed.source) == (
            "MtdLoader",
            member_uri(zipfile.Path(archive, at=MEMBERS_0807["EDM-corr CSV"])),
        )
        assert rows.column("parse_id").to_pylist() == [parse.id] * 10 + [listed.id] * 10
        assert rows.column("locator").to_pylist() == [
            steps(f"track=1, message={j}") for j in range(1, 20, 2)
        ] + [steps(f"row={n}") for n in range(10)]
        assert [e.parser for e in loader.parses] == ["ScoreMidiLoader"] * 4 + [
            "PartituraLoader"
        ] + ["MtdLoader"] * 5
        assert [e.source for e in loader.parses] == [
            member_uri(zipfile.Path(archive, at=MEMBERS_0807[label]))
            for label in (
                "EDM-orig MIDI",
                "EDM-corr MIDI",
                "SCORE MIDI",
                "EDM-alig MIDI",
                "SCORE MusicXML",
                "EDM-orig CSV",
                "EDM-corr CSV",
                "SCORE CSV",
                "EDM-alig CSV",
            )
        ] + [member_uri(zipfile.Path(archive, at=f"MTD/{ALIGNMENT_0807}"))]

    def test_quarters_through_the_c_map(self, archive: Path) -> None:
        found = by_label(
            MtdLoader.from_file(archive, themes=["MTD0807"]).create_timelines()
        )
        cmap = found["EDM-corr MIDI"].get_conversion_map("quarters")
        assert cmap.ppq == 480
        assert cmap(3840) == Fraction(8)
        assert [cmap(tick) for tick in TICKS_0807] == ONSETS_0807

    def test_the_maps_the_midi_loader_states(self, archive: Path) -> None:
        found = by_label(
            MtdLoader.from_file(archive, themes=["MTD0807"]).create_timelines()
        )
        corr, orig = found["EDM-corr MIDI"], found["EDM-orig MIDI"]
        assert corr.n_conversion_maps == 2
        assert [
            (cmap.source_unit, cmap.target_unit)
            for cmap in (
                corr.get_conversion_map("quarters"),
                corr.get_conversion_map("seconds"),
            )
        ] == [(TimeUnit.ticks, TimeUnit.quarters), (TimeUnit.ticks, TimeUnit.seconds)]
        assert corr.get_conversion_map("seconds")(3840) == 8.0
        assert orig.get_conversion_map("seconds")(3839) == 3.9989583333333334
        assert 3.9989583333333334 == float(Fraction(3839, 960))
        for label in ("EDM-orig MIDI", "EDM-corr MIDI", "SCORE MIDI", "EDM-alig MIDI"):
            assert found[label].measure_map is not None, label


# endregion


# region The CD track and its excerpts


class TestTrackAndExcerpts:
    """The CD track's timeline and the excerpts as its children."""

    def test_two_themes_of_one_movement_are_two_children_of_one_track(
        self, archive: Path
    ) -> None:
        loader = MtdLoader.from_file(archive, movements=[PIANO])
        assert loader.tracks == [TRACK_BRENDEL]
        track = loader.create_timelines()[0]
        assert isinstance(track, ContinuousPhysicalTimeline)
        assert track.name == "Beethoven Op002No1-01, Brendel (CD 49, track 1)"
        assert track.unit == TimeUnit.seconds
        assert track.number_type == NumberType.float
        assert track.length is None
        excerpts = children(track)
        assert [child.name for child in excerpts] == [
            "Theme B689 (MTD 0807)",
            "Theme B690 (MTD 0808)",
        ]
        assert [track.get_child_offset(child.id).value for child in excerpts] == [
            0.2,
            84.7,
        ]
        assert [child.length.value for child in excerpts] == [2.8, 4.5]
        assert all(child.number_type == NumberType.float for child in excerpts)

    def test_excerpt_times_are_read_as_written(self, archive: Path) -> None:
        loader = MtdLoader.from_file(archive, themes=["MTD1080"])
        track = loader.create_timelines()[0]
        (excerpt,) = children(track)
        assert track.get_child_offset(excerpt.id).value == 60.75
        # "5.55" as written: subtracting the floats would give 5.549999999999997.
        assert excerpt.length.value == 5.55

    def test_a_track_of_two_movements_is_named_after_both(self, folder: Path) -> None:
        edit(
            folder,
            "data_META/MTD0808_Beethoven_Op002No1-01.json",
            '"WorkID": "Op002No1-01"',
            '"WorkID": "Op002No1-02"',
        )
        loader = MtdLoader.from_file(folder, themes=["MTD0807", "MTD0808"])
        assert loader.tracks == [TRACK_BRENDEL]
        assert loader.movements == [PIANO, "Beethoven_Op002No1-02"]
        track = loader.create_timelines()[0]
        assert track.name == (
            "Beethoven Op002No1-01 and Beethoven Op002No1-02, Brendel (CD 49, track 1)"
        )
        assert track.statements["schema:recordingOf"] == [
            {"label": "Beethoven Op002No1-01"},
            {"label": "Beethoven Op002No1-02"},
        ]
        assert loader.create_bundle().name == "MTD, 2 movements"

    def test_track_lengths_are_the_callers(self, archive: Path) -> None:
        loader = MtdLoader.from_file(archive, movements=[PIANO])
        track = loader.create_timelines(track_lengths={TRACK_BRENDEL: 400.5})[0]
        assert track.length.value == 400.5
        with pytest.raises(KeyError, match="not read"):
            loader.create_bundle(
                track_lengths={(RELEASE_ABBADO, "007", "Track06"): 1.0}
            )

    def test_track_statements(self, archive: Path) -> None:
        loader = MtdLoader.from_file(archive, movements=[PIANO])
        track = loader.create_timelines()[0]
        assert track.statements == {
            "dcterms:accessRights": [
                {"id": "http://purl.org/coar/access_right/c_14cb"}
            ],
            "dcterms:rights": [{"id": "http://rightsstatements.org/vocab/InC/1.0/"}],
            "melod:hasIdentifier": [
                {
                    "type": ["melod:Identifier"],
                    "rdfs:label": ["MTD CollectionID"],
                    "owl:hasValue": ["Composer/Beethoven_CompleteEdition_BC"],
                },
                {
                    "type": ["melod:Identifier"],
                    "rdfs:label": ["MTD NameCD"],
                    "owl:hasValue": ["049"],
                },
                {
                    "type": ["melod:Identifier"],
                    "rdfs:label": ["MTD NameTrack"],
                    "owl:hasValue": ["Track01"],
                },
            ],
            "rel:prf": [{"label": "Brendel"}],
            "schema:inAlbum": [
                {"id": f"http://musicbrainz.org/release/{RELEASE_BRENDEL}"}
            ],
            "schema:recordingOf": [{"label": "Beethoven Op002No1-01"}],
            "type": ["schema:MusicRecording"],
        }
        entries = track.provenance
        assert len(entries) == 9
        assert {entry["method"] for entry in entries} == {"imported"}
        assert {tuple(entry["basis"]) for entry in entries} == {(DOI,)}
        assert {entry["note"] for entry in entries} == {
            "MTD 1.0.0 data_META of MTD0807, MTD0808"
        }


# endregion


# region The claims


class TestClaims:
    """One claim per alignment row but the last, at the exact onset."""

    def test_claim_counts_are_rows_minus_one(self, archive: Path) -> None:
        counts = {
            mtd_id: len(MtdLoader.from_file(archive, themes=[mtd_id]))
            for mtd_id in ("MTD0807", "MTD0808", "MTD1044", "MTD1080")
        }
        assert counts == {"MTD0807": 10, "MTD0808": 16, "MTD1044": 10, "MTD1080": 28}
        assert len(MtdLoader.from_file(archive)) == 64

    def test_a_triplet_row_is_the_exact_onset(self, archive: Path) -> None:
        loader = MtdLoader.from_file(archive, themes=["MTD0807"])
        timelines = loader.create_timelines()
        found = by_label(timelines)
        score, excerpt, track = found["EDM-corr MIDI"], found["excerpt"], timelines[0]
        rows = claims_of(loader)
        assert [row["nodes"][0]["timeline_id"] for row in rows] == [score.id] * 10
        assert [row["nodes"][1]["timeline_id"] for row in rows] == [excerpt.id] * 9 + [
            track.id
        ]
        assert [row["nodes"][1]["event_id"] for row in rows] == projection_ids(
            excerpt
        ) + projection_ids(track)
        assert [row["is_synchronous"] for row in rows] == [True] * 10
        ticks = [
            Fraction(
                row["nodes"][0]["start"]["numerator"],
                row["nodes"][0]["start"]["denominator"],
            )
            for row in rows
        ]
        seconds = [row["nodes"][1]["start"]["value"] for row in rows]
        assert ticks == TICKS_0807
        assert {
            (
                row["nodes"][0]["start"]["unit"],
                row["nodes"][0]["start"]["number_type"],
            )
            for row in rows
        } == {("ticks", "int")}
        assert seconds == [
            0.12855,
            0.45519,
            0.75268,
            1.06608,
            1.38863,
            1.713,
            2.13951,
            2.20401,
            2.2885,
            2.55321,
        ]
        notes = read_from_midi(score)
        assert [row["nodes"][0]["event_id"] for row in rows] == notes.column(
            "id"
        ).to_pylist()
        triplet = rows[7]
        note = notes.filter(
            pc.equal(notes.column("id"), triplet["nodes"][0]["event_id"])
        )
        assert note.column("midi_pitch").to_pylist() == [77]

    def test_the_score_midi_when_chosen(self, archive: Path) -> None:
        loader = MtdLoader.from_file(
            archive, themes=["MTD0807"], theme_midi="data_SCORE_MID"
        )
        assert loader.theme_midi == "data_SCORE_MID"
        score = by_label(loader.create_timelines())["SCORE MIDI"]
        rows = claims_of(loader)
        assert [row["nodes"][0]["timeline_id"] for row in rows] == [score.id] * 10
        notes = read_from_midi(score)
        assert [row["nodes"][0]["event_id"] for row in rows] == notes.column(
            "id"
        ).to_pylist()
        assert exact(notes.column("start")) == TICKS_0807
        assert notes.column("velocity").to_pylist() == [80] * 10

    def test_provenance(self, archive: Path) -> None:
        field = MtdLoader.from_file(archive, themes=["MTD1044"]).get_field(MatchClaim)
        claim = field.to_claims()[3]
        assert claim.provenance == Provenance(
            method="imported", basis=(DOI,), note="MTD 1.0.0 data_ALIGNMENT"
        )
        assert claim.nodes[0].start.value == 1520

    def test_get_field_refuses_other_selectors(self, archive: Path) -> None:
        loader = MtdLoader.from_file(archive, themes=["MTD0807"])
        selector: Any = Provenance
        with pytest.raises(TypeError, match="MatchClaim"):
            loader.get_field(selector)


# endregion


# region Projections of the notes on the excerpt


class TestProjections:
    """The alignment places each EDM-corr note on the excerpt: its Projection there."""

    def test_projections_claims_rows_and_notes_agree(self, archive: Path) -> None:
        themes = {
            "MTD0807": (STEM_0807, "B689 (MTD 0807)"),
            "MTD0808": ("MTD0808_Beethoven_Op002No1-01", "B690 (MTD 0808)"),
            "MTD1044": (STEM_1044, "B926 (MTD 1044)"),
            "MTD1080": ("MTD1080_Beethoven_Op067-04", "B962 (MTD 1080)"),
        }
        counts = {}
        for mtd_id, (stem, name) in themes.items():
            loader = MtdLoader.from_file(archive, themes=[mtd_id])
            timelines = loader.create_timelines()
            (excerpt,) = excerpts(loader, timelines)
            notes = by_label(timelines, name)["EDM-corr MIDI"]
            counts[mtd_id] = (
                len(projections_of(excerpt)),
                len(projections_of(timelines[0])),
                len(claims_of(loader)),
                len(alignment_rows(archive, stem)) - 1,
                read_from_midi(notes).num_rows,
            )
        assert counts == {
            "MTD0807": (9, 1, 10, 10, 10),
            "MTD0808": (15, 1, 16, 16, 16),
            "MTD1044": (9, 1, 10, 10, 10),
            "MTD1080": (27, 1, 28, 28, 28),
        }

    def test_every_claim_names_the_projection_of_its_note(self, archive: Path) -> None:
        loader = MtdLoader.from_file(archive)
        held = {
            row["id"]: (holder.id, row)
            for holder in holders(loader, loader.create_timelines())
            for row in projections_of(holder)
        }
        rows = claims_of(loader)
        assert [len(rows), len(held)] == [64, 64]
        for row in rows:
            note, projected = row["nodes"]
            assert [len(row["nodes"]), row["is_synchronous"]] == [2, True]
            holder_id, projection = held[projected["event_id"]]
            assert projected["timeline_id"] == holder_id
            assert projection["projection_of"] == {
                "timeline_id": note["timeline_id"],
                "event_id": note["event_id"],
            }
            assert projection["start"]["value"] == projected["start"]["value"]
            assert (projected["start"]["unit"], projected["start"]["number_type"]) == (
                "seconds",
                "float",
            )
            assert CHUNK not in (note["event_id"], projected["event_id"])

    def test_the_projections_of_mtd0807(self, archive: Path) -> None:
        loader = MtdLoader.from_file(archive, themes=["MTD0807"])
        timelines = loader.create_timelines()
        (excerpt,) = excerpts(loader, timelines)
        notes = by_label(timelines)["EDM-corr MIDI"]
        rows = projections_of(excerpt)
        assert [row["start"]["value"] for row in rows] == [
            0.12855,
            0.45519,
            0.75268,
            1.06608,
            1.38863,
            1.713,
            2.13951,
            2.20401,
            2.2885,
        ]
        assert [row["duration"] for row in rows] == [None] * 9
        assert [
            row["projection_of"] for row in rows + projections_of(timelines[0])
        ] == [
            {"timeline_id": notes.id, "event_id": note}
            for note in read_from_midi(notes).column("id").to_pylist()
        ]
        assert (excerpt.unit, excerpt.number_type) == (
            TimeUnit.seconds,
            NumberType.float,
        )

    def test_the_projections_name_the_alignment_file(
        self, archive: Path, complete_folder: Path
    ) -> None:
        loader = MtdLoader.from_file(archive, themes=["MTD0807"])
        (excerpt,) = excerpts(loader, loader.create_timelines())
        *_, parse = loader.parses
        assert (parse.parser, parse.source) == (
            "MtdLoader",
            member_uri(zipfile.Path(archive, at=f"MTD/{ALIGNMENT_0807}")),
        )
        # Beside it, the parse of EDM-alig's CSV note list, whose notes it holds too.
        assert list(excerpt.registry.parses) == [parse, loader.parses[-2]]
        assert loader.parses[-2].source == member_uri(
            zipfile.Path(archive, at=MEMBERS_0807["EDM-alig CSV"])
        )
        track = loader.create_timelines()[0]
        rows = registry_of(excerpt)
        assert rows.column("parse_id").to_pylist() == [parse.id] * 9
        assert locators_of(excerpt) == [steps(f"row={n}") for n in range(9)]
        assert rows.column("id").to_pylist() == projection_ids(excerpt)
        assert registry_of(track).column("parse_id").to_pylist() == [parse.id]
        assert locators_of(track) == [steps("row=9")]
        extracted = MtdLoader.from_file(complete_folder, themes=["MTD0807"])
        assert (
            extracted.parses[-1].source
            == (complete_folder / "MTD" / ALIGNMENT_0807).as_posix()
        )

    def test_a_matchstamp_without_the_groups(self, archive: Path) -> None:
        loader = MtdLoader.from_file(archive, themes=["MTD0807"])
        bundle = ungrouped_bundle(loader)
        timelines = loader.create_timelines()
        found = by_label(timelines)
        track_id, excerpt_id = timelines[0].id, found["excerpt"].id
        stamp = bundle.get_matchstamp_at(3200, found["EDM-corr MIDI"].id)
        assert sorted(stamp.present_timelines) == sorted(
            [found["EDM-corr MIDI"].id, excerpt_id, track_id]
        )
        assert stamp.get_coordinate_for(excerpt_id, format="float") == 2.20401
        assert stamp.get_coordinate_for(track_id, format="float") == 2.40401

    def test_ids_are_minted_at_load(self, archive: Path, complete_folder: Path) -> None:
        loader = MtdLoader.from_file(archive, seed=0)
        named = [row["nodes"][1]["event_id"] for row in claims_of(loader)]
        first = [projection_ids(e) for e in holders(loader, loader.create_timelines())]
        second = [projection_ids(e) for e in holders(loader, loader.create_timelines())]
        bundle = loader.create_bundle()
        in_bundle = [
            projection_ids(e)
            for e in holders(loader, bundle.get_timelines(bundle.timeline_ids))
        ]
        again = MtdLoader.from_file(archive, seed=0)
        fresh = [projection_ids(e) for e in holders(again, again.create_timelines())]
        extracted = MtdLoader.from_file(complete_folder, seed=0)
        folder = [
            projection_ids(e) for e in holders(extracted, extracted.create_timelines())
        ]
        # Three tracks (Brendel's holding two last notes), then four excerpts.
        assert [len(ids) for ids in first] == [2, 1, 1, 9, 15, 9, 27]
        brendel, mtd1044, mtd1080, *on_excerpts = first
        # In claim order: theme by theme, its excerpt's, then its last note's.
        assert [
            *on_excerpts[0],
            brendel[0],
            *on_excerpts[1],
            brendel[1],
            *on_excerpts[2],
            *mtd1044,
            *on_excerpts[3],
            *mtd1080,
        ] == named
        assert len(set(named)) == 64
        assert second == first
        assert in_bundle == first
        assert fresh == first
        assert folder == first


# endregion


# region Known issues of the data


class TestSecondsOutsideTheExcerpt:
    """A row outside its excerpt places its notes on the CD track; the excerpt never grows."""

    #: MTD0807's excerpt Projections of rows 0 to 8, as the CSV writes them.
    EXCERPT_0807 = [
        0.12855,
        0.45519,
        0.75268,
        1.06608,
        1.38863,
        1.713,
        2.13951,
        2.20401,
        2.2885,
    ]

    def test_the_last_rows_lie_past_the_excerpt(self, archive: Path) -> None:
        loader = MtdLoader.from_file(archive)
        assert [tuple(row) for row in loader.rows_outside_excerpt] == [
            ("MTD0807", 10, Fraction("7.99792"), Fraction("2.85")),
            ("MTD0808", 16, Fraction("15.99792"), Fraction("4.55")),
            ("MTD1044", 10, Fraction("4.99792"), Fraction("7.95")),
            ("MTD1080", 28, Fraction("15.99792"), Fraction("5.6")),
        ]
        assert loader.rows_outside_track == []
        assert [length(e) for e in excerpts(loader, loader.create_timelines())] == [
            2.8,
            4.5,
            7.9,
            5.55,
        ]

    def test_the_last_notes_lie_on_their_tracks(self, archive: Path) -> None:
        loader = MtdLoader.from_file(archive)
        timelines = loader.create_timelines()
        tracks = timelines[: len(loader.tracks)]
        placed = [[(start, end) for start, end, _ in spans(track)] for track in tracks]
        # StartTime + the last onset row's second, StartTime + the last row's.
        assert placed == [
            [(2.55321, 3.05), (88.9931, 89.25)],
            [(254.26158, 255.05)],
            [(66.05, 66.35)],
        ]
        assert [locators_of(track) for track in tracks] == [
            [steps("row=9"), steps("row=15")],
            [steps("row=9")],
            [steps("row=27")],
        ]
        assert {
            (row["unit"], row["number_type"])
            for track in tracks
            for row in registry_of(track).select(["unit", "number_type"]).to_pylist()
        } == {("seconds", "float")}
        assert all(
            end is None
            for excerpt in excerpts(loader, timelines)
            for _, end, _ in spans(excerpt)
        )
        on_tracks = {
            row["id"]: (track.id, row["start"]["value"])
            for track in tracks
            for row in projections_of(track)
        }
        claimed = {
            node["event_id"]: (node["timeline_id"], node["start"]["value"])
            for node in (row["nodes"][1] for row in claims_of(loader))
            if node["event_id"] in on_tracks
        }
        assert claimed == on_tracks
        # Each track's Projections are the last notes of its themes.
        for track, place, name in [
            (0, 0, "B689 (MTD 0807)"),
            (0, 1, "B690 (MTD 0808)"),
            (1, 0, "B926 (MTD 1044)"),
            (2, 0, "B962 (MTD 1080)"),
        ]:
            notes = read_from_midi(by_label(timelines, name)["EDM-corr MIDI"])
            assert (
                spans(tracks[track])[place][2] == notes.column("id").to_pylist()[-1]
            ), name

    def test_the_end_of_mtd0807_on_its_track(self, archive: Path) -> None:
        loader = MtdLoader.from_file(archive, themes=["MTD0807"])
        track = loader.create_timelines()[0]
        (last,) = track.get_events(
            include_children=False, event_type="Projection"
        ).table.to_pylist()
        # It ends at the last row's second of the recording: 0.2 + 2.85 = 61/20.
        assert (last["start"]["value"], last["end"]["value"]) == (2.55321, 3.05)
        assert (track.unit, track.number_type) == (TimeUnit.seconds, NumberType.float)
        # Computed exactly, never as the float sum 247.1 + 7.16158 = 254.26157999999998.
        (mtd1044,) = projections_of(
            MtdLoader.from_file(archive, themes=["MTD1044"]).create_timelines()[0]
        )
        assert mtd1044["start"]["value"] == 254.26158

    @staticmethod
    def loaded(
        folder: Path, *edits: tuple[str, str]
    ) -> tuple[MtdLoader, Any, Any, Any]:
        """MTD0807 with alignment rows edited: the loader, its excerpt, its track, its notes."""
        for old, new in edits:
            edit(folder, ALIGNMENT_0807, old, new)
        loader = MtdLoader.from_file(folder, themes=["MTD0807"])
        timelines = loader.create_timelines()
        found = by_label(timelines)
        return loader, found["excerpt"], timelines[0], found["EDM-corr MIDI"]

    def test_a_negative_second(self, folder: Path) -> None:
        loader, excerpt, track, notes = self.loaded(folder, ("0.12855", "-0.10000"))
        note_ids = read_from_midi(notes).column("id").to_pylist()
        rows = claims_of(loader)
        assert [row["nodes"][0]["event_id"] for row in rows] == note_ids
        assert exact(pa.array([row["nodes"][0]["start"] for row in rows])) == (
            TICKS_0807
        )
        assert [row["start"]["value"] for row in projections_of(excerpt)] == (
            self.EXCERPT_0807[1:]
        )
        assert [(start, end) for start, end, _ in spans(track)] == [
            (0.1, None),
            (2.55321, 3.05),
        ]
        assert [
            row["projection_of"]["event_id"] for row in projections_of(excerpt)
        ] == (note_ids[1:-1])
        assert [row["projection_of"]["event_id"] for row in projections_of(track)] == [
            note_ids[0],
            note_ids[-1],
        ]
        first, *middle, last = (
            projection_ids(track)[:1],
            *projection_ids(excerpt),
            projection_ids(track)[1],
        )
        assert [row["nodes"][1]["event_id"] for row in rows] == [
            *first,
            *middle,
            last,
        ]
        assert [row["nodes"][1]["timeline_id"] for row in rows] == [
            track.id,
            *[excerpt.id] * 8,
            track.id,
        ]
        assert length(excerpt) == 2.8
        assert [tuple(row) for row in loader.rows_outside_excerpt] == [
            ("MTD0807", 0, Fraction(0), Fraction(-1, 10)),
            ("MTD0807", 10, Fraction("7.99792"), Fraction("2.85")),
        ]
        assert loader.rows_outside_track == []
        assert locators_of(excerpt) == [steps(f"row={n}") for n in range(1, 9)]
        assert locators_of(track) == [steps("row=0"), steps("row=9")]

    def test_a_second_past_the_end(self, folder: Path) -> None:
        loader, excerpt, track, notes = self.loaded(
            folder, ("2.35321", "2.90000"), ("2.85000", "3.00000")
        )
        note_ids = read_from_midi(notes).column("id").to_pylist()
        rows = claims_of(loader)
        assert [row["nodes"][0]["event_id"] for row in rows] == note_ids
        assert [row["start"]["value"] for row in projections_of(excerpt)] == (
            self.EXCERPT_0807
        )
        assert spans(track) == [(3.1, 3.2, note_ids[-1])]
        assert [row["nodes"][1]["event_id"] for row in rows] == projection_ids(
            excerpt
        ) + projection_ids(track)
        assert length(excerpt) == 2.8
        assert [tuple(row) for row in loader.rows_outside_excerpt] == [
            ("MTD0807", 9, Fraction(7), Fraction(29, 10)),
            ("MTD0807", 10, Fraction("7.99792"), Fraction(3)),
        ]
        assert locators_of(excerpt) == [steps(f"row={n}") for n in range(9)]
        assert locators_of(track) == [steps("row=9")]

    def test_seconds_at_the_end(self, folder: Path) -> None:
        loader, excerpt, track, notes = self.loaded(
            folder, ("2.28850", "2.80000"), ("2.85000", "2.80000")
        )
        note_ids = read_from_midi(notes).column("id").to_pylist()
        rows = claims_of(loader)
        assert [row["nodes"][0]["event_id"] for row in rows] == note_ids
        held = projections_of(excerpt)
        assert spans(excerpt) == [
            *[
                (second, None, note)
                for second, note in zip(self.EXCERPT_0807[:8], note_ids, strict=False)
            ],
            (2.8, None, note_ids[8]),
            (2.35321, 2.8, note_ids[9]),
        ]
        assert projection_ids(excerpt) == [row["nodes"][1]["event_id"] for row in rows]
        assert projections_of(track) == []
        assert length(excerpt) == 2.8
        assert held[8]["start"]["value"] == length(excerpt)
        assert (excerpt.unit, excerpt.number_type) == (
            TimeUnit.seconds,
            NumberType.float,
        )
        assert loader.rows_outside_excerpt == []
        assert locators_of(excerpt) == [steps(f"row={n}") for n in range(10)]

    def test_an_end_at_the_excerpts_end_does_not_grow_it(
        self, folder: Path, tmp_path: Path
    ) -> None:
        loader, excerpt, track, notes = self.loaded(
            folder, ("2.35321", "2.28852"), ("2.85000", "2.80000")
        )
        note_ids = read_from_midi(notes).column("id").to_pylist()
        # The float sum start + duration would be 2.8000000000000003.
        assert spans(excerpt)[-1] == (2.28852, 2.8, note_ids[-1])
        assert projections_of(track) == []
        assert length(excerpt) == 2.8
        manifest = tmp_path / "package" / "mtd0807.tts.json"
        manifest.parent.mkdir()
        with pytest.warns(UserWarning, match="lie outside the package's root"):
            loader.create_bundle().to_file(manifest, serialization="json", events=False)
        again = AlignmentBundle.from_file(manifest).get_timeline(excerpt.id)
        assert length(again) == 2.8
        assert spans(again)[-1][1:] == (2.8, note_ids[-1])

    @staticmethod
    def note_ids_at(notes: Any) -> dict[tuple[int, int], str]:
        """A MIDI timeline's note IDs by (onset in ticks, MIDI pitch)."""
        table = read_from_midi(notes)
        return dict(
            zip(
                zip(
                    exact(table.column("start")),
                    table.column("midi_pitch").to_pylist(),
                    strict=True,
                ),
                table.column("id").to_pylist(),
                strict=True,
            )
        )

    def test_a_held_note_ending_last(self, folder: Path) -> None:
        midi = folder / f"MTD/data_EDM-corr_MID/{STEM_0807}.mid"
        held = [
            (start, 3839 if start == 2400 else end, pitch)
            for start, end, pitch in notes_of(midi)
        ]
        write_edm_shaped(midi, held)
        loader, excerpt, track, notes = self.loaded(folder)
        at = self.note_ids_at(notes)
        assert spans(track) == [
            (1.913, 3.05, at[(2400, 80)]),
            (2.55321, 3.05, at[(3360, 77)]),
        ]
        assert locators_of(track) == [steps("row=5"), steps("row=9")]
        others = [(tick, pitch) for tick, pitch in zip(TICKS_0807, PITCHES_0807)]
        del others[9], others[5]
        expected = [*self.EXCERPT_0807[:5], *self.EXCERPT_0807[6:]]
        assert spans(excerpt) == [
            (second, None, at[note])
            for second, note in zip(expected, others, strict=True)
        ]
        assert [row["nodes"][1]["event_id"] for row in claims_of(loader)] == [
            *projection_ids(excerpt)[:5],
            projection_ids(track)[0],
            *projection_ids(excerpt)[5:],
            projection_ids(track)[1],
        ]
        assert length(excerpt) == 2.8
        assert loader.rows_outside_excerpt[:-1] == []

    @pytest.mark.xfail(
        strict=True,
        raises=ValueError,
        reason=(
            "The Projections of one row share its locator row=<n>, and a locator names "
            "one event of its parse: two notes at one onset are refused."
        ),
    )
    def test_a_chord_at_the_last_onset(self, folder: Path) -> None:
        midi = folder / f"MTD/data_EDM-corr_MID/{STEM_0807}.mid"
        write_edm_shaped(midi, [*notes_of(midi), (3360, 3600, 72)])
        loader, excerpt, track, notes = self.loaded(folder)
        at = self.note_ids_at(notes)
        assert spans(track) == [(2.55321, 3.05, at[(3360, 77)])]
        assert spans(excerpt)[-1] == (2.35321, None, at[(3360, 72)])
        assert [len(projections_of(excerpt)), len(claims_of(loader))] == [10, 11]
        assert length(excerpt) == 2.8

    def test_a_last_row_before_the_last_onset(self, folder: Path) -> None:
        loader, excerpt, track, notes = self.loaded(folder, ("2.85000", "2.30000"))
        note_ids = read_from_midi(notes).column("id").to_pylist()
        assert spans(excerpt) == [
            *[
                (second, None, note)
                for second, note in zip(self.EXCERPT_0807, note_ids, strict=False)
            ],
            (2.35321, 2.3, note_ids[9]),
        ]
        assert projections_of(track) == []
        assert loader.rows_outside_excerpt == []
        assert loader.rows_outside_track == []
        assert length(excerpt) == 2.8

    def test_a_second_before_the_track(self, folder: Path) -> None:
        loader, excerpt, track, notes = self.loaded(folder, ("0.12855", "-0.30000"))
        note_ids = read_from_midi(notes).column("id").to_pylist()
        rows = claims_of(loader)
        assert [row["nodes"][0]["event_id"] for row in rows] == note_ids[1:]
        assert [row["start"]["value"] for row in projections_of(excerpt)] == (
            self.EXCERPT_0807[1:]
        )
        assert [row["start"]["value"] for row in projections_of(track)] == [2.55321]
        assert [tuple(row) for row in loader.rows_outside_track] == [
            ("MTD0807", 0, Fraction(0), Fraction(-3, 10)),
        ]
        assert [tuple(row) for row in loader.rows_outside_excerpt] == [
            ("MTD0807", 0, Fraction(0), Fraction(-3, 10)),
            ("MTD0807", 10, Fraction("7.99792"), Fraction("2.85")),
        ]
        assert length(excerpt) == 2.8


# endregion


# region Selection, sources and IDs


class TestSelection:
    """What is read is what is named."""

    def test_by_movement(self, archive: Path) -> None:
        loader = MtdLoader.from_file(archive, movements=[PIANO])
        assert loader.themes == ["MTD0807", "MTD0808"]
        assert loader.movements == [PIANO]
        assert len(loader) == 26

    def test_by_theme_and_both(self, archive: Path) -> None:
        assert MtdLoader.from_file(archive, themes=["MTD1044"]).themes == ["MTD1044"]
        both = MtdLoader.from_file(archive, movements=[PIANO], themes=["MTD1080"])
        assert both.themes == ["MTD0807", "MTD0808", "MTD1080"]

    def test_everything(self, archive: Path) -> None:
        loader = MtdLoader.from_file(archive)
        assert loader.themes == ["MTD0807", "MTD0808", "MTD1044", "MTD1080"]
        assert loader.movements == [PIANO, "Beethoven_Op055-02", "Beethoven_Op067-04"]
        assert loader.tracks == [
            TRACK_BRENDEL,
            (RELEASE_ABBADO, "007", "Track06"),
            (RELEASE_ABBADO, "009", "Track04"),
        ]
        bundle = loader.create_bundle()
        assert bundle.name == "MTD, 3 movements"
        # The alignment's 64 claims and the 128 between the themes' encodings.
        assert len(bundle.match_claim_table) == 64 + 128
        assert len(bundle.groups) == 16

    def test_unknown_names_raise(self, archive: Path) -> None:
        with pytest.raises(KeyError, match="Beethoven_Op999"):
            MtdLoader.from_file(archive, movements=["Beethoven_Op999"])
        with pytest.raises(KeyError, match="MTD9999"):
            MtdLoader.from_file(archive, themes=["MTD9999"])


class TestSources:
    """The archive and an extracted folder are one source."""

    def test_archive_and_folders_agree(
        self, archive: Path, complete_folder: Path
    ) -> None:
        def read(source: Any) -> tuple[dict[str, Any], list[dict[str, Any]]]:
            loader = MtdLoader.from_file(source, movements=[PIANO])
            return loader.create_bundle().to_dict(), claims_of(loader)

        expected = read(archive)
        assert read(str(archive)) == expected
        assert read(zipfile.Path(archive)) == expected
        assert read(complete_folder) == expected
        assert read(complete_folder / "MTD") == expected

    def test_metadata_names_the_source(self, archive: Path) -> None:
        loader = MtdLoader.from_file(archive, themes=["MTD1044"])
        entry = loader.metadata["sources"][0]
        assert entry["path"] == str(archive)
        assert entry["themes"] == ["MTD1044"]
        assert entry["theme_midi"] == "data_EDM-corr_MID"


class TestIds:
    """Every ID is the minter's, seeded from the files read."""

    def test_seeded_ids_in_build_order(self, archive: Path) -> None:
        loader = MtdLoader.from_file(archive, themes=["MTD0807"], seed=0)
        files = ["dlt", "cgt", "dlt", "cgt", "clt", "clt", "dlt", "cgt", "dlt"]
        maps = ["cmap", "cmap", "measure_map", "cmap", "cmap", "cmap"]
        expected = minted(
            0,
            "cpt",
            *files,
            "dlt",
            "clt",
            *["group"] * 4,
            *["midinote"] * 40,
            "cpt",
            *["projection"] * 10,
            *["claim"] * 10,
            *maps * 4,
        )
        excerpt_id, file_ids = expected[0], expected[1:10]
        spans, group_ids = expected[10:12], expected[12:16]
        listed, track_id = expected[16:56], expected[56]
        projections, claim_ids = expected[57:67], expected[67:77]
        map_ids = expected[77:]
        timelines = loader.create_timelines()
        found = by_label(timelines)
        for label in ("EDM-orig MIDI", "EDM-corr MIDI", "SCORE MIDI", "EDM-alig MIDI"):
            below_mtd = MEMBERS_0807[label].removeprefix("MTD/")
            notes = minted(seed_from(0, below_mtd), *["midinote"] * 10)
            timeline = found[label]
            assert read_from_midi(timeline).column("id").to_pylist() == notes, label
        midi_labels = ("EDM-orig MIDI", "EDM-corr MIDI", "SCORE MIDI", "EDM-alig MIDI")
        firsts = zip(map_ids[0::6], map_ids[1::6], map_ids[2::6], strict=True)
        for label, (quarters, seconds, measures) in zip(
            midi_labels, firsts, strict=True
        ):
            timeline = found[label]
            assert timeline.n_conversion_maps == 2, label
            assert timeline.get_conversion_map("quarters").id == quarters, label
            assert timeline.get_conversion_map("seconds").id == seconds, label
            assert timeline.measure_map.id == measures, label
        assert found["excerpt"].id == excerpt_id
        assert [found[label].id for label in LABELS] == file_ids
        assert [
            found["EDM-alig MIDI"].list_children()[0],
            found["SCORE MusicXML"].list_children()[0],
        ] == spans
        assert [group.id for group in loader.create_groups(timelines)] == group_ids
        assert timelines[0].id == track_id
        assert projection_ids(found["excerpt"]) + projection_ids(timelines[0]) == (
            projections
        )
        assert [row["id"] for row in claims_of(loader)] == claim_ids
        # The CSV notes, list by list, on the timelines holding them.
        for n, (label, folder) in enumerate(
            [
                ("EDM-orig MIDI", "data_EDM-orig_CSV"),
                ("EDM-corr MIDI", "data_EDM-corr_CSV"),
                ("SCORE MIDI", "data_SCORE_CSV"),
            ]
        ):
            held = read_from(found[label], folder).column("id").to_pylist()
            first, last = 10 * n, 10 * n + 10
            assert held == listed[first:last], label
        alig = [
            *read_from(found["excerpt"], "data_EDM-alig_CSV").column("id").to_pylist(),
            *read_from(timelines[0], "data_EDM-alig_CSV").column("id").to_pylist(),
        ]
        assert alig == listed[30:]

    def test_seeded_map_ids_in_the_bundle(self, archive: Path) -> None:
        bundle = MtdLoader.from_file(
            archive, themes=["MTD0807"], seed=0
        ).create_bundle()
        maps = ["cmap", "cmap", "measure_map", "cmap", "cmap", "cmap"]
        expected = minted(0, *["x"] * 77, "bundle", *maps * 4)
        assert bundle.id == expected[77]
        written = json.dumps(bundle.to_dict())
        held = re.findall(r'"#((?:cmap|measure_map)_[0-9a-z]{13})"', written)
        assert sorted(set(held)) == sorted(expected[78:])

    def test_equal_midi_files_keep_their_maps_apart(self, folder: Path) -> None:
        mtd = folder / "MTD"
        # The MIDI file with the note list written from it, as MTD has them.
        for kind, extension in (("MID", "mid"), ("CSV", "csv")):
            shutil.copyfile(
                mtd / f"data_EDM-orig_{kind}/{STEM_0807}.{extension}",
                mtd / f"data_EDM-orig_{kind}/MTD0808_Beethoven_Op002No1-01.{extension}",
            )
        bundle = MtdLoader.from_file(folder, movements=[PIANO]).create_bundle()
        roots = bundle.get_timelines(bundle.timeline_ids)
        first, second = (
            by_label(roots, theme)["EDM-orig MIDI"]
            for theme in ("B689 (MTD 0807)", "B690 (MTD 0808)")
        )
        assert [length(first), length(second)] == [3839, 3839]
        ids = [
            {
                timeline.get_conversion_map("quarters").id,
                timeline.get_conversion_map("seconds").id,
                timeline.measure_map.id,
            }
            for timeline in (first, second)
        ]
        assert [len(ids[0]), len(ids[1]), len(ids[0] & ids[1])] == [3, 3, 0]

    def test_seeded_ids_do_not_follow_the_folder(
        self, archive: Path, complete_folder: Path
    ) -> None:
        def note_ids(source: Path) -> dict[str, list[str]]:
            loader = MtdLoader.from_file(source, themes=["MTD0807"], seed=0)
            found = by_label(loader.create_timelines())
            return {
                label: read_from_midi(found[label]).column("id").to_pylist()
                for label in ("EDM-orig MIDI", "EDM-corr MIDI", "SCORE MIDI")
            }

        assert note_ids(complete_folder) == note_ids(archive)

    def test_fresh_loaders_mint_equal_ids(self, archive: Path) -> None:
        first = MtdLoader.from_file(archive, movements=[PIANO])
        second = MtdLoader.from_file(archive, movements=[PIANO])
        assert [t.id for t in first.create_timelines()] == [
            t.id for t in second.create_timelines()
        ]
        assert claims_of(first) == claims_of(second)
        assert first.create_bundle().id == second.create_bundle().id


# endregion


# region One timeline by its ID


class TestCreateTimeline:
    """``create_timeline`` gives one timeline of ``create_timelines`` by its ID."""

    def test_the_track_and_a_file(self, archive: Path) -> None:
        loader = MtdLoader.from_file(archive, themes=["MTD0807"])
        track, *files = loader.create_timelines()
        made = loader.create_timeline(track.id)
        (excerpt,), (again,) = children(track), children(made)
        assert (made.id, made.name, made.length, made.statements) == (
            track.id,
            track.name,
            track.length,
            track.statements,
        )
        assert (again.id, again.statements) == (excerpt.id, excerpt.statements)
        for holder, other in ((made, track), (again, excerpt)):
            assert holder.get_events(include_children=False).table.equals(
                other.get_events(include_children=False).table
            )
        for timeline in files:
            again = loader.create_timeline(timeline.id)
            assert (again.id, again.name, again.length, again.statements) == (
                timeline.id,
                timeline.name,
                timeline.length,
                timeline.statements,
            )
        sized = loader.create_timeline(track.id, track_lengths={TRACK_BRENDEL: 400.5})
        assert sized.length.value == 400.5

    def test_an_unknown_id(self, archive: Path) -> None:
        loader = MtdLoader.from_file(archive, themes=["MTD0807"])
        with pytest.raises(KeyError, match="cpt_unknown"):
            loader.create_timeline("cpt_unknown")

    def test_a_derived_timeline_alone_is_not_written(self, archive: Path) -> None:
        loader = MtdLoader.from_file(archive, themes=["MTD0807"])
        timelines = loader.create_timelines()
        found = by_label(timelines)
        midi, pdf = found["EDM-corr MIDI"], found["EDM-corr PDF"]
        for alone in (pdf, loader.create_timeline(pdf.id)):
            with pytest.raises(timetoshare.SchemaValidationError, match=f"#{midi.id}"):
                alone.to_dict()
        # The excerpt's note list item names the EDM-corr MIDI file, so its
        # track, written alone, is refused the same way.
        track = timelines[0]
        for alone in (track, loader.create_timeline(track.id)):
            with pytest.raises(timetoshare.SchemaValidationError, match=f"#{midi.id}"):
                alone.to_dict()
        bundle = loader.create_bundle()
        written = bundle.get_timeline(pdf.id).to_dict()
        (entry,) = written["timelines"]
        assert entry["statements"] == {
            "lrmoo:R7i_is_exemplified_by": [item(MEMBERS_0807["EDM-corr PDF"])]
        }
        (entry,) = bundle.get_timeline(track.id).to_dict()["timelines"]
        (child,) = entry["children"]
        assert child["statements"]["dcterms:hasPart"] == [
            item(MEMBERS_0807["EDM-alig CSV"])
        ]

    def test_a_group_with_a_derived_member_alone_is_not_written(
        self, archive: Path
    ) -> None:
        loader = MtdLoader.from_file(archive, themes=["MTD0807"])
        found = by_label(loader.create_timelines())
        orig, corr, score, alig = loader.create_groups()
        orig.to_dict()
        score.to_dict()
        with pytest.raises(
            timetoshare.SchemaValidationError, match=f"#{found['EDM-orig MIDI'].id}"
        ):
            corr.to_dict()
        with pytest.raises(
            timetoshare.SchemaValidationError, match=f"#{found['EDM-corr MIDI'].id}"
        ):
            alig.to_dict()


# endregion


# region The bundle and its package


class TestBundle:
    """The bundle, written as a package and read back."""

    def test_bundle_of_one_movement(self, archive: Path) -> None:
        bundle = MtdLoader.from_file(archive, movements=[PIANO]).create_bundle()
        assert isinstance(bundle, AlignmentBundle)
        assert bundle.name == "Beethoven Op002No1-01"
        assert len(bundle.groups) == 8
        # The alignment's 26 claims and 2 × (10 + 16) between the encodings.
        assert len(bundle.match_claim_table) == 26 + 52

    def test_package_round_trip(self, archive: Path, tmp_path: Path) -> None:
        loader = MtdLoader.from_file(archive)
        bundle = loader.create_bundle()
        manifest = tmp_path / "op002no1_01.tts.json"
        with pytest.warns(UserWarning, match="lie outside the package's root"):
            bundle.to_file(manifest, serialization="json", events=False)
        timetoshare.validate(json.loads(manifest.read_text(encoding="utf-8")))
        assert (tmp_path / "tables" / "MatchClaim.parquet").is_file()
        read = AlignmentBundle.from_file(manifest)
        assert len(read.match_claim_table) == 64 + 128
        assert read.match_claim_table.table.to_pylist() == claims_of(loader) + [
            row
            for field in loader.create_encoding_claims()
            for row in field.table.to_pylist()
        ]
        timelines = loader.create_timelines()
        for timeline in timelines:
            for original in (timeline, *children(timeline)):
                again = read.get_timeline(original.id)
                assert again.statements == original.statements, original.name
                assert again.length == original.length, original.name
                assert again.name == original.name
        for group in loader.create_groups(timelines):
            assert read.groups[group.id].timeline_ids == group.timeline_ids
            assert read.groups[group.id].name == group.name
        for holder in holders(loader, timelines):
            again = read.get_timeline(holder.id)
            assert [
                (row["id"], row["projection_of"], row["duration"])
                for row in projections_of(again)
            ] == [
                (row["id"], row["projection_of"], row["duration"])
                for row in projections_of(holder)
            ], holder.name
            assert registry_of(again).select(["id", "locator", "parse_id"]) == (
                registry_of(holder).select(["id", "locator", "parse_id"])
            ), holder.name
        # The parses are the manifest's: compared on the bundle, by ID (their
        # order is not kept), the MIDI files' and the CSV note lists' left out
        # with their notes.
        assert sorted(read.registry.parses, key=lambda parse: parse.id) == sorted(
            (
                parse
                for parse in bundle.registry.parses
                if parse.parser != "ScoreMidiLoader" and "_CSV/" not in parse.source
            ),
            key=lambda parse: parse.id,
        )
        parses = pq.read_table(tmp_path / "tables" / "parses.parquet")
        assert (
            sorted(parses.column("parser").to_pylist())
            == ["MtdLoader"] * 4 + ["PartituraLoader"] * 4
        )

    def test_the_csv_notes_survive_the_round_trip(self, archive: Path) -> None:
        loader = MtdLoader.from_file(archive)
        bundle = loader.create_bundle()
        read = AlignmentBundle.from_dict(bundle.to_dict(events=True))
        columns = ["id", "event_type", "start", "duration", "midi_pitch"]
        timelines = loader.create_timelines()
        holders_of = [
            (label, folder)
            for label, folder in (
                ("EDM-orig MIDI", "data_EDM-orig_CSV"),
                ("EDM-corr MIDI", "data_EDM-corr_CSV"),
                ("SCORE MIDI", "data_SCORE_CSV"),
                ("excerpt", "data_EDM-alig_CSV"),
            )
        ]

        def same_rows(uid: str, folder: str) -> int:
            """Compare the notes of one list on one timeline; their number."""
            before = read_from(bundle.get_timeline(uid), folder)
            table = read.get_timeline(uid).get_events(include_children=False).table
            again = table.filter(pc.is_in(table.column("id"), before.column("id")))
            assert again.select(columns) == before.select(columns), (uid, folder)
            return before.num_rows

        held = 0
        for mtd_id, theme in THEMES.items():
            found = by_label(timelines, f"{theme} (MTD {mtd_id[3:]})")
            held += sum(
                same_rows(found[label].id, folder) for label, folder in holders_of
            )
        held += sum(
            same_rows(track.id, "data_EDM-alig_CSV")
            for track in timelines[: len(loader.tracks)]
        )
        # Every row of the sixteen lists: 4 × (10 + 16 + 10 + 28).
        assert held == 4 * 64

    def test_projection_starts_survive_the_round_trip(
        self, archive: Path, tmp_path: Path
    ) -> None:
        loader = MtdLoader.from_file(archive)
        manifest = tmp_path / "mtd.tts.json"
        with pytest.warns(UserWarning, match="lie outside the package's root"):
            loader.create_bundle().to_file(manifest, serialization="json", events=False)
        read = AlignmentBundle.from_file(manifest)
        for excerpt in excerpts(loader, loader.create_timelines()):
            again = read.get_timeline(excerpt.id)
            assert [(row["id"], row["start"]) for row in projections_of(again)] == [
                (row["id"], row["start"]) for row in projections_of(excerpt)
            ], excerpt.name


# endregion


# region Claims between a theme's encodings

#: The four themes' note counts, each theme's two pairs pairing every note.
NOTES = {"MTD0807": 10, "MTD0808": 16, "MTD1044": 10, "MTD1080": 28}
THEMES = {"MTD0807": "B689", "MTD0808": "B690", "MTD1044": "B926", "MTD1080": "B962"}
PAIRS = [("EDM-orig", "EDM-corr"), ("EDM-corr", "EDM-alig")]
CORR_0807 = f"MTD/data_EDM-corr_MID/{STEM_0807}.mid"
ORIG_0807 = f"MTD/data_EDM-orig_MID/{STEM_0807}.mid"
ALIG_0807 = f"MTD/data_EDM-alig_MID/{STEM_0807}.mid"


def sorted_notes(timeline: Any) -> list[tuple[int, int, str]]:
    """A MIDI timeline's notes as (onset in ticks, MIDI pitch, ID), sorted by onset and pitch."""
    table = read_from_midi(timeline)
    rows = zip(
        exact(table.column("start")),
        table.column("midi_pitch").to_pylist(),
        table.column("id").to_pylist(),
        strict=True,
    )
    return sorted(rows, key=lambda row: row[:2])


def joined(field: Any) -> list[tuple[str, str, int, str, str, int]]:
    """A field's claims as (timeline, note, onset) of node 1, then of node 2."""
    rows = []
    for row in field.table.to_pylist():
        a, b = row["nodes"]
        assert row["is_synchronous"] is True
        assert a["start"]["unit"] == b["start"]["unit"] == "ticks"
        assert a["start"]["number_type"] == b["start"]["number_type"] == "int"
        rows.append(
            (
                a["timeline_id"],
                a["event_id"],
                a["start"]["numerator"],
                b["timeline_id"],
                b["event_id"],
                b["start"]["numerator"],
            )
        )
    return rows


def expected_rows(
    first: Any, second: Any, pairs: list[tuple[int, int]]
) -> list[tuple[str, str, int, str, str, int]]:
    """The claims joining the sorted notes of two timelines at the index pairs."""
    a, b = sorted_notes(first), sorted_notes(second)
    return [(first.id, a[i][2], a[i][0], second.id, b[j][2], b[j][0]) for i, j in pairs]


def note_of(field: Any) -> str:
    """The provenance note a field's claims share."""
    notes = {row["provenance"]["note"] for row in field.table.to_pylist()}
    assert len(notes) == 1
    return notes.pop()


def edited_midi(folder: Path, member: str, change: Any) -> None:
    """Rewrite a MIDI file of the corpus copy with its notes changed by *change*."""
    path = folder / member
    write_edm_shaped(path, change(notes_of(path)))


class TestEncodingClaims:
    """The claims between a theme's MIDI files: the same note in two encodings."""

    def test_every_note_has_its_partner(self, archive: Path) -> None:
        loader = MtdLoader.from_file(archive, seed=0)
        assert loader.encoding_pairings == [
            EncodingPairing(theme, first, second, n, 0, 0)
            for theme, n in NOTES.items()
            for first, second in PAIRS
        ]
        fields = loader.create_encoding_claims()
        assert [len(field) for field in fields] == [
            n for n in NOTES.values() for _ in PAIRS
        ]
        timelines = loader.create_timelines()
        named = {
            node["timeline_id"]
            for field in fields
            for row in field.table.to_pylist()
            for node in row["nodes"]
        }
        for index, (theme, n) in enumerate(NOTES.items()):
            label = f"{THEMES[theme]} (MTD {theme.removeprefix('MTD')})"
            files = by_label(timelines, label)
            assert files["SCORE MIDI"].id not in named
            for offset, (first, second) in enumerate(PAIRS):
                field = fields[len(PAIRS) * index + offset]
                assert joined(field) == expected_rows(
                    files[f"{first} MIDI"],
                    files[f"{second} MIDI"],
                    [(k, k) for k in range(n)],
                )
                provenance = field.to_claims()[0].provenance
                assert (provenance.method, provenance.basis) == ("inferred", (DOI,))
                assert note_of(field).startswith(
                    f"{theme}, {first} MIDI and {second} MIDI: "
                )
                assert note_of(field).endswith(
                    f"; {n} pairs, 0 of {first}'s {n} notes and 0 of "
                    f"{second}'s {n} notes without a partner"
                )
        assert note_of(fields[0]) == (
            "MTD0807, EDM-orig MIDI and EDM-corr MIDI: EDM-corr is corrected from "
            "EDM-orig; notes equal in onset, MIDI pitch and duration (in ticks), "
            "paired by a longest common subsequence of the notes sorted by onset "
            "and pitch; 10 pairs, 0 of EDM-orig's 10 notes and 0 of EDM-corr's 10 "
            "notes without a partner"
        )
        assert note_of(fields[1]) == (
            "MTD0807, EDM-corr MIDI and EDM-alig MIDI: EDM-alig is EDM-corr's notes "
            "with the timing of the recording; notes of equal MIDI pitch, paired by "
            "a longest common subsequence of the notes sorted by onset and pitch; 10 "
            "pairs, 0 of EDM-corr's 10 notes and 0 of EDM-alig's 10 notes without a "
            "partner"
        )

    def test_the_octave_rule(self, folder: Path) -> None:
        edited_midi(
            folder,
            CORR_0807,
            lambda notes: [
                (start, end - 100 if index == 0 else end, pitch - 12)
                for index, (start, end, pitch) in enumerate(notes)
            ],
        )
        loader = MtdLoader.from_file(folder, themes=["MTD0807"])
        assert loader.encoding_pairings == [
            EncodingPairing("MTD0807", "EDM-orig", "EDM-corr", 10, 0, 0),
            EncodingPairing("MTD0807", "EDM-corr", "EDM-alig", 3, 7, 7),
        ]
        moved, aligned = loader.create_encoding_claims()
        files = by_label(loader.create_timelines())
        orig, corr, alig = (
            files[f"{e} MIDI"] for e in ("EDM-orig", "EDM-corr", "EDM-alig")
        )
        assert [p for _, p, _ in sorted_notes(corr)] == [
            48,
            53,
            56,
            60,
            65,
            68,
            67,
            65,
            64,
            65,
        ]
        assert joined(moved) == expected_rows(orig, corr, [(k, k) for k in range(10)])
        assert note_of(moved) == (
            "MTD0807, EDM-orig MIDI and EDM-corr MIDI: EDM-corr is EDM-orig moved by "
            "-1 octave(s); notes equal in onset (in ticks), each pitch shifted by -12 "
            "semitones, 1 durations changed by the correction, paired one to one in "
            "order of onset and pitch; 10 pairs, 0 of EDM-orig's 10 notes and 0 of "
            "EDM-corr's 10 notes without a partner"
        )
        assert joined(aligned) == expected_rows(corr, alig, [(3, 0), (4, 1), (5, 2)])

    def test_one_unmoved_pitch_is_no_move_by_octaves(self, folder: Path) -> None:
        edited_midi(
            folder,
            CORR_0807,
            lambda notes: [
                (start, end, pitch if index == 9 else pitch - 12)
                for index, (start, end, pitch) in enumerate(notes)
            ],
        )
        loader = MtdLoader.from_file(folder, themes=["MTD0807"])
        assert loader.encoding_pairings[0] == EncodingPairing(
            "MTD0807", "EDM-orig", "EDM-corr", 1, 9, 9
        )
        files = by_label(loader.create_timelines())
        corrected = loader.create_encoding_claims()[0]
        assert joined(corrected) == expected_rows(
            files["EDM-orig MIDI"], files["EDM-corr MIDI"], [(9, 9)]
        )
        assert "longest common subsequence" in note_of(corrected)

    def test_quarters_where_the_resolutions_differ(self, folder: Path) -> None:
        path = folder / ORIG_0807
        midi = mido.MidiFile(path)
        midi.ticks_per_beat = 960
        for track in midi.tracks:
            for message in track:
                message.time *= 2
        midi.save(path)
        loader = MtdLoader.from_file(folder, themes=["MTD0807"])
        assert loader.encoding_pairings[0] == EncodingPairing(
            "MTD0807", "EDM-orig", "EDM-corr", 10, 0, 0
        )
        corrected = loader.create_encoding_claims()[0]
        files = by_label(loader.create_timelines())
        rows = joined(corrected)
        assert rows == expected_rows(
            files["EDM-orig MIDI"], files["EDM-corr MIDI"], [(k, k) for k in range(10)]
        )
        assert [row[2] for row in rows] == [2 * tick for tick in TICKS_0807]
        assert [row[5] for row in rows] == TICKS_0807
        assert "duration (in quarters)" in note_of(corrected)

    def test_no_partner_no_field(self, folder: Path) -> None:
        edited_midi(
            folder,
            ALIG_0807,
            lambda notes: [(start, end, 61) for start, end, _ in notes],
        )
        loader = MtdLoader.from_file(folder, themes=["MTD0807"])
        assert loader.encoding_pairings == [
            EncodingPairing("MTD0807", "EDM-orig", "EDM-corr", 10, 0, 0),
            EncodingPairing("MTD0807", "EDM-corr", "EDM-alig", 0, 10, 10),
        ]
        fields = loader.create_encoding_claims()
        assert [note_of(field).split(":")[0] for field in fields] == [
            "MTD0807, EDM-orig MIDI and EDM-corr MIDI",
        ]

    def test_ids_from_the_loaders_seed(self, archive: Path) -> None:
        loader = MtdLoader.from_file(archive, seed=0)
        projections = [row["nodes"][1]["event_id"] for row in claims_of(loader)]
        first = loader.create_encoding_claims()
        expected = minted(
            seed_from(0, "encoding claims", "MTD0807", "EDM-orig EDM-corr"),
            *["claim"] * 10,
        )
        assert first[0].table.column("id").to_pylist() == expected
        bundle = loader.create_bundle()
        again = loader.create_encoding_claims()
        ids = [field.table.column("id").to_pylist() for field in first]
        assert [field.table.column("id").to_pylist() for field in again] == ids
        held = set(bundle.match_claim_table.table.column("id").to_pylist())
        assert {uid for field_ids in ids for uid in field_ids} <= held
        assert len({uid for field_ids in ids for uid in field_ids}) == 128
        assert [row["nodes"][1]["event_id"] for row in claims_of(loader)] == projections


#: The folders of the CSV note lists, in the order of ``NOTE_LISTS``.
CSV_FOLDERS = (
    "data_EDM-orig_CSV",
    "data_EDM-corr_CSV",
    "data_SCORE_CSV",
    "data_EDM-alig_CSV",
)
OP106 = ("MTD0949", "MTD0950", "MTD0951")


def _mtd_id_of(name: str) -> str:
    """The MTD ID a theme file's name starts with: ``MTD0807`` of ``MTD0807_….csv``."""
    return name.split("_", 1)[0]


#: The timeline holding each list's notes, by the list's folder.
HOLDERS = {
    "data_EDM-orig_CSV": "EDM-orig MIDI",
    "data_EDM-corr_CSV": "EDM-corr MIDI",
    "data_SCORE_CSV": "SCORE MIDI",
    "data_EDM-alig_CSV": "excerpt",
}

#: The four themes' file stems and names.
STEMS = {
    "MTD0807": (STEM_0807, "B689 (MTD 0807)"),
    "MTD0808": ("MTD0808_Beethoven_Op002No1-01", "B690 (MTD 0808)"),
    "MTD1044": (STEM_1044, "B926 (MTD 1044)"),
    "MTD1080": ("MTD1080_Beethoven_Op067-04", "B962 (MTD 1080)"),
}


def csv_lines(source: Path, member: str) -> list[list[str]]:
    """The lines of a CSV note list, header first, cells as ``csv`` reads them."""
    if source.is_file():
        text = zipfile.Path(source, member).read_text(encoding="utf-8")
    else:
        text = (source / member).read_text(encoding="utf-8")
    return [line for line in csv.reader(text.splitlines(), delimiter=";") if line]


def starts_and_durations(table: pa.Table) -> list[tuple[Any, Any, int]]:
    """A note table's (start, duration, MIDI pitch), exact on an exact axis."""
    starts = [cell["value"] for cell in table.column("start").to_pylist()]
    if table.schema.field("start").type.field("numerator") is not None:
        starts = exact(table.column("start"))
    return list(
        zip(
            starts,
            exact(table.column("duration")),
            table.column("midi_pitch").to_pylist(),
            strict=True,
        )
    )


class TestNoteLists:
    """The CSV note lists: notes on the timelines they describe, no timeline of their own."""

    def test_no_csv_timeline(self, archive: Path) -> None:
        loader = MtdLoader.from_file(archive)
        roots = loader.create_timelines()
        assert len(roots) == 3 + 4 * 9
        assert [t.id for t in roots if t.unit == TimeUnit.seconds] == [
            t.id for t in roots[:3]
        ]
        for track in roots[:3]:
            assert {child.unit for child in children(track)} == {TimeUnit.seconds}
        # With the excerpts and the children through which a longer member
        # takes part: 51, four fewer per theme than the 67 with CSV timelines.
        bundle = loader.create_bundle()
        held = bundle.get_timelines(bundle.timeline_ids)
        assert len(held) == 51
        assert not any("CSV" in timeline.name for timeline in held)

    def test_every_row_is_one_note(self, archive: Path) -> None:
        loader = MtdLoader.from_file(archive)
        timelines = loader.create_timelines()
        tracks = timelines[: len(loader.tracks)]
        assert [
            csv_lines(archive, f"MTD/{folder}/{STEM_0807}.csv")[0]
            for folder in CSV_FOLDERS
        ] == [["Start", "Duration", "Pitch"]] * 4
        assert [
            zipfile.Path(archive, f"MTD/{folder}/{STEM_0807}.csv")
            .read_text()
            .splitlines()[0]
            for folder in ("data_EDM-orig_CSV", "data_EDM-alig_CSV")
        ] == ['"Start";"Duration";"Pitch"', "Start;Duration;Pitch"]
        held = 0
        for stem, name in STEMS.values():
            found = by_label(timelines, name)
            for folder in CSV_FOLDERS:
                rows = csv_lines(archive, f"MTD/{folder}/{stem}.csv")[1:]
                notes = [read_from(found[HOLDERS[folder]], folder)]
                notes += [read_from(track, folder, stem) for track in tracks]
                pitches = [
                    p for table in notes for p in table.column("midi_pitch").to_pylist()
                ]
                assert pitches == [int(row[2]) for row in rows], (stem, folder)
                assert {
                    t for table in notes for t in table.column("event_type").to_pylist()
                } == {"MidiNote"}
                held += len(pitches)
        assert held == 4 * (10 + 16 + 10 + 28)
        # No other timeline holds a CSV note.
        everything = [*tracks, *(c for t in tracks for c in children(t))]
        everything += [t for t in timelines if t not in tracks]
        assert (
            sum(
                read_from(t, folder).num_rows
                for t in everything
                for folder in CSV_FOLDERS
            )
            == held
        )

    def test_notes_on_ticks_are_the_midi_notes(self, archive: Path) -> None:
        timelines = MtdLoader.from_file(archive).create_timelines()
        for _, name in STEMS.values():
            found = by_label(timelines, name)
            for folder in CSV_FOLDERS[:3]:
                holder = found[HOLDERS[folder]]
                assert starts_and_durations(read_from(holder, folder)) == (
                    starts_and_durations(read_from_midi(holder))
                ), (name, folder)

    def test_pinned_rows_of_mtd0807(self, archive: Path) -> None:
        found = by_label(
            MtdLoader.from_file(archive, themes=["MTD0807"]).create_timelines()
        )
        for label, folder, row in (
            (
                "EDM-orig MIDI",
                "data_EDM-orig_CSV",
                "3.3333333333333335;0.08229166666666643;77",
            ),
            (
                "EDM-corr MIDI",
                "data_EDM-corr_CSV",
                "6.666666666666667;0.16458333333333286;77",
            ),
            (
                "SCORE MIDI",
                "data_SCORE_CSV",
                "3.3333333333333335;0.08229166666666643;77",
            ),
        ):
            assert (
                ";".join(
                    csv_lines(archive, MEMBERS_0807[label.replace("MIDI", "CSV")])[8]
                )
                == row
            )
            notes = read_from(found[label], folder)
            assert starts_and_durations(notes)[7] == (3200, 79, 77), label
            assert notes.schema.field("start").metadata[b"timetoalign"] == (
                b'{"number_type": "int", "unit": "ticks", "version": 1}'
            )
        seconds = found["EDM-orig MIDI"].get_conversion_map("seconds")
        assert (seconds(3200), seconds(3279)) == (3.3333333333333335, 3.415625)
        assert found["EDM-corr MIDI"].get_conversion_map("seconds")(3200) == (
            6.666666666666667
        )
        excerpt = read_from(found["excerpt"], "data_EDM-alig_CSV")
        rows = csv_lines(archive, MEMBERS_0807["EDM-alig CSV"])[1:]
        assert starts_and_durations(excerpt)[0][2] == 60
        assert [
            (row["start"]["value"], row["duration"]["value"])
            for row in excerpt.to_pylist()
        ] == [(float(row[0]), float(row[1])) for row in rows[:9]]
        assert (rows[0][0], rows[0][1]) == ("0.12916666666666665", "0.325")
        assert (
            excerpt.column("start")[0]["value"].as_py(),
            excerpt.column("duration")[0]["value"].as_py(),
        ) == (0.12916666666666665, 0.325)

    def test_notes_outside_the_excerpt_lie_on_the_track(self, archive: Path) -> None:
        loader = MtdLoader.from_file(archive)
        timelines = loader.create_timelines()
        brendel, *abbado = timelines[:3]
        (last,) = read_from(brendel, "data_EDM-alig_CSV", STEM_0807).to_pylist()
        # 0.2 + 2.3541666666666665, computed exactly, rounded once.
        assert last["start"]["value"] == float(
            Fraction("0.2") + Fraction("2.3541666666666665")
        )
        assert last["start"]["value"] == 2.5541666666666667
        assert last["duration"]["value"] == 0.49583333333333357
        assert last["midi_pitch"] == 77
        assert [
            read_from(track, "data_EDM-alig_CSV").num_rows
            for track in (brendel, *abbado)
        ] == [2, 1, 1]
        rows = brendel.registry.table.to_pylist()
        assert [
            row["locator"]
            for row in rows
            if row["kind"] == "MidiNote" and row["timeline_id"] == brendel.id
        ] == [steps("row=9"), steps("row=15")]
        excerpt = by_label(timelines)["excerpt"]
        assert read_from(excerpt, "data_EDM-alig_CSV").num_rows == 9
        assert length(excerpt) == 2.8

    def test_a_negative_second(self, folder: Path) -> None:
        member = f"data_EDM-alig_CSV/{STEM_0807}.csv"
        edit(folder, member, "0.12916666666666665;0.325;60", "-0.1;0.325;60")
        loader = MtdLoader.from_file(folder, themes=["MTD0807"])
        track = loader.create_timelines()[0]
        first, last = read_from(track, "data_EDM-alig_CSV").to_pylist()
        assert (first["start"]["value"], first["duration"]["value"]) == (0.1, 0.325)
        edit(folder, member, "-0.1;0.325;60", "-0.3;0.325;60")
        with pytest.raises(
            ValueError,
            match=r"Row 0 of .*data_EDM-alig_CSV.* starts at -0\.3 seconds, before its "
            r"excerpt and before the start of its CD track",
        ):
            MtdLoader.from_file(folder, themes=["MTD0807"])

    def test_the_parse_of_each_list(self, archive: Path) -> None:
        loader = MtdLoader.from_file(archive, themes=["MTD0807"])
        found = by_label(loader.create_timelines())
        listed = loader.parses[5:9]
        assert [(p.parser, p.source, p.log) for p in listed] == [
            (
                "MtdLoader",
                member_uri(zipfile.Path(archive, at=MEMBERS_0807[label])),
                None,
            )
            for label in ("EDM-orig CSV", "EDM-corr CSV", "SCORE CSV", "EDM-alig CSV")
        ]
        for folder, parse in zip(CSV_FOLDERS, listed, strict=True):
            holder = found[HOLDERS[folder]]
            rows = holder.registry.table.filter(
                pc.equal(holder.registry.table.column("parse_id"), parse.id)
            )
            n = 9 if folder == "data_EDM-alig_CSV" else 10
            assert rows.column("locator").to_pylist() == [
                steps(f"row={i}") for i in range(n)
            ], folder
            assert parse in holder.registry.parses

    def test_identical_lists_of_two_themes_are_two_parses(self, folder: Path) -> None:
        stem_0808 = STEMS["MTD0808"][0]
        members = [f"data_EDM-orig_CSV/{stem}.csv" for stem in (STEM_0807, stem_0808)]
        mtd = folder / "MTD"
        shutil.copyfile(mtd / members[0], mtd / members[1])
        loader = MtdLoader.from_file(folder, themes=["MTD0807", "MTD0808"], seed=0)
        bundle = loader.create_bundle()
        parses = [
            next(p for p in loader.parses if p.source.endswith(member))
            for member in members
        ]
        assert parses[0].source_integrity == parses[1].source_integrity
        assert parses[0].id != parses[1].id
        assert [p.seed for p in parses] == [
            str(seed_from(0, member)) for member in members
        ]
        timelines = loader.create_timelines()
        registry = bundle.registry.table
        for parse, theme in zip(parses, ("MTD0807", "MTD0808"), strict=True):
            holder = by_label(timelines, STEMS[theme][1])["EDM-orig MIDI"]
            rows = registry.filter(pc.equal(registry.column("parse_id"), parse.id))
            assert rows.column("timeline_id").unique().to_pylist() == [holder.id]
            assert rows.column("locator").to_pylist() == [
                steps(f"row={i}") for i in range(10)
            ]
        for theme in ("MTD0807", "MTD0808"):
            member = f"data_ALIGNMENT/{STEMS[theme][0]}.csv"
            (alignment,) = [p for p in loader.parses if p.source.endswith(member)]
            assert alignment.seed == str(seed_from(0, member))
        Package().write_bundle(bundle, "mtd.tts.yaml")

    def test_a_list_unlike_its_midi_file_is_logged(self, folder: Path) -> None:
        member = folder / "MTD" / f"data_EDM-corr_CSV/{STEM_0807}.csv"
        lines = member.read_text(encoding="utf-8").splitlines()
        member.write_text("\n".join(lines[:-1]) + "\n", encoding="utf-8")
        loader = MtdLoader.from_file(folder, themes=["MTD0807"])
        (parse,) = [p for p in loader.parses if "data_EDM-corr_CSV" in p.source]
        assert parse.log == (
            "WARNING: The note list holds 9 notes, MIDI pitches "
            "[60, 65, 68, 72, 76, 77, 77, 79, 80]; the MIDI file it describes, "
            f"MTD/data_EDM-corr_MID/{STEM_0807}.mid, holds 10, MIDI pitches "
            "[60, 65, 68, 72, 76, 77, 77, 77, 79, 80]. The list is read as it is."
        )
        found = by_label(loader.create_timelines())
        assert read_from(found["EDM-corr MIDI"], "data_EDM-corr_CSV").num_rows == 9

    def test_notes_past_the_end_of_track_are_refused(self, folder: Path) -> None:
        mtd = folder / "MTD"
        shutil.copyfile(
            mtd / f"data_EDM-orig_MID/{STEM_0807}.mid",
            mtd / "data_EDM-orig_MID/MTD0808_Beethoven_Op002No1-01.mid",
        )
        loader = MtdLoader.from_file(folder, movements=[PIANO])
        (parse,) = [p for p in loader.parses if "data_EDM-orig_CSV/MTD0808" in p.source]
        assert parse.log is not None
        assert parse.log.startswith("WARNING: The note list holds 16 notes, ")
        assert ", holds 10, MIDI pitches " in parse.log
        with pytest.raises(ValueError, match="exceeds timeline length 3839"):
            loader.create_timelines()

    def test_a_header_or_row_not_read(self, folder: Path) -> None:
        member = f"data_EDM-orig_CSV/{STEM_0807}.csv"
        edit(folder, member, '"Start"', '"Onset"')
        with pytest.raises(
            ValueError, match="does not start with the header Start;Duration;Pitch"
        ):
            MtdLoader.from_file(folder, themes=["MTD0807"])
        edit(folder, member, '"Onset"', '"Start"')
        edit(folder, member, "0.0;0.49895833333333334;60", "x;0.49895833333333334;60")
        with pytest.raises(ValueError, match="Row 0 'x;0.49895833333333334;60' of "):
            MtdLoader.from_file(folder, themes=["MTD0807"])


@pytest.mark.slow
def test_the_whole_archive() -> None:
    """MTD 1.0.0's published counts of the claims between the encodings."""
    archive = os.environ.get("MTD_ARCHIVE")
    if not archive or not Path(archive).is_file():
        pytest.skip("MTD_ARCHIVE names no MTD 1.0.0 archive")
    loader = MtdLoader.from_file(Path(archive), seed=0)
    assert len(loader.themes) == 2067
    pairings = loader.encoding_pairings
    totals = {
        pair: sum(p.claims for p in pairings if (p.first, p.second) == pair)
        for pair in PAIRS
    }
    assert totals == {
        ("EDM-orig", "EDM-corr"): 36849,
        ("EDM-corr", "EDM-alig"): 39393,
    }
    assert sum(totals.values()) == 76242
    assert [p for p in pairings if p.theme in ("MTD0949", "MTD0950", "MTD0951")] == [
        EncodingPairing("MTD0949", "EDM-orig", "EDM-corr", 16, 0, 0),
        EncodingPairing("MTD0949", "EDM-corr", "EDM-alig", 16, 0, 0),
        EncodingPairing("MTD0950", "EDM-orig", "EDM-corr", 20, 0, 0),
        EncodingPairing("MTD0950", "EDM-corr", "EDM-alig", 20, 0, 0),
        EncodingPairing("MTD0951", "EDM-orig", "EDM-corr", 11, 0, 0),
        EncodingPairing("MTD0951", "EDM-corr", "EDM-alig", 11, 0, 0),
    ]
    fields = loader.create_encoding_claims()
    with_claims = [p for p in pairings if p.claims]
    assert [len(field) for field in fields] == [p.claims for p in with_claims]
    # The CSV note lists as events: every data row of the archive's 4 × 2067
    # lists (counted independently with zipfile and csv), on the timelines
    # holding them; EDM-alig notes outside their excerpt on the CD track.
    timelines = loader.create_timelines()
    tracks = timelines[: len(loader.tracks)]
    track_ids = {track.id for track in tracks}
    roots = [*tracks, *(child for track in tracks for child in children(track))]
    roots += [timeline for timeline in timelines if timeline.id not in track_ids]
    counted: dict[str, int] = {folder: 0 for folder in CSV_FOLDERS}
    on_tracks = 0
    by_theme: dict[tuple[str, str], int] = {}
    for timeline in roots:
        sources = {parse.id: parse.source for parse in timeline.registry.parses}
        rows = timeline.registry.table
        own = rows.filter(pc.equal(rows.column("timeline_id"), timeline.id))
        for entry in pc.value_counts(own.column("parse_id")).to_pylist():
            folder, name = sources[entry["values"]].rsplit("/", 2)[-2:]
            if folder not in counted:
                continue
            counted[folder] += entry["counts"]
            if timeline.id in track_ids:
                on_tracks += entry["counts"]
            if _mtd_id_of(name) in OP106:
                key = (_mtd_id_of(name), folder)
                by_theme[key] = by_theme.get(key, 0) + entry["counts"]
    assert counted == {
        "data_EDM-orig_CSV": 39459,
        "data_EDM-corr_CSV": 39393,
        "data_SCORE_CSV": 38483,
        "data_EDM-alig_CSV": 39393,
    }
    assert on_tracks == 2071
    assert by_theme == {
        (theme, folder): rows
        for theme, rows in (("MTD0949", 16), ("MTD0950", 20), ("MTD0951", 11))
        for folder in CSV_FOLDERS
    }
    assert all(parse.log is None for parse in loader.parses if "_CSV/" in parse.source)


# endregion


# region Refusals


class TestRefusals:
    """Each refusal comes from one change to an otherwise valid source."""

    def test_a_row_off_its_onset(self, folder: Path) -> None:
        edit(folder, ALIGNMENT_0807, "6.66667", "6.70000")
        with pytest.raises(ValueError, match="6.70000;2.20401 .* meets 0 onsets"):
            MtdLoader.from_file(folder, themes=["MTD0807"])

    def test_a_row_half_way_between_two_onsets(self, folder: Path) -> None:
        midi = folder / f"MTD/data_EDM-corr_MID/{STEM_0807}.mid"
        (_, end, pitch), *rest = notes_of(midi)
        # The first note shortened to one tick, two more at ticks 1 and 2.
        write_edm_shaped(midi, [(0, 1, pitch), (1, 2, 61), (2, end, 62), *rest])
        edit(
            folder,
            ALIGNMENT_0807,
            "0.00000;0.12855\n",
            "0.00000;0.12855\n0.003125;0.13000\n",
        )
        with pytest.raises(
            ValueError,
            match=r"0\.003125;0\.13000 .* meets 2 onsets .*\['1/480', '1/240'\]",
        ):
            MtdLoader.from_file(folder, themes=["MTD0807"])

    def test_a_last_row_off_the_end(self, folder: Path) -> None:
        edit(folder, ALIGNMENT_0807, "7.99792", "8.00000")
        with pytest.raises(ValueError, match="last alignment row 8.00000"):
            MtdLoader.from_file(folder, themes=["MTD0807"])

    def test_a_time_not_written_mm_ss(self, folder: Path) -> None:
        edit(folder, "data_META/MTD1044_Beethoven_Op055-02.json", '"04:07.1"', '"4.07"')
        with pytest.raises(ValueError, match="StartTime '4.07'"):
            MtdLoader.from_file(folder, themes=["MTD1044"])

    def test_an_end_before_the_start(self, folder: Path) -> None:
        edit(folder, "data_META/MTD1044_Beethoven_Op055-02.json", '"04:15"', '"04:00"')
        with pytest.raises(ValueError, match="ends"):
            MtdLoader.from_file(folder, themes=["MTD1044"])

    def test_a_missing_midi_file(self, folder: Path) -> None:
        (folder / "MTD/data_EDM-corr_MID/MTD1080_Beethoven_Op067-04.mid").unlink()
        with pytest.raises(FileNotFoundError, match="MTD1080"):
            MtdLoader.from_file(folder, themes=["MTD1080"])
        assert MtdLoader.from_file(folder, themes=["MTD1044"]).themes == ["MTD1044"]

    def test_files_named_but_not_read_are_required(self, folder: Path) -> None:
        (folder / f"MTD/data_SCORE_IMG/{STEM_0807}.pdf").unlink()
        (folder / f"MTD/data_AUDIO/{STEM_0807}.wav").unlink()
        with pytest.raises(FileNotFoundError) as missing:
            MtdLoader.from_file(folder, themes=["MTD0807"])
        assert f"data_SCORE_IMG/{STEM_0807}.pdf" in str(missing.value)
        assert f"data_AUDIO/{STEM_0807}.wav" in str(missing.value)
        assert MtdLoader.from_file(folder, themes=["MTD1044"]).themes == ["MTD1044"]

    def test_no_encoding_folder(self, archive: Path) -> None:
        with pytest.raises(ValueError, match="data_EDM-orig_MID"):
            MtdLoader.from_file(archive, theme_midi="data_EDM-orig_MID")

    def test_no_mtd_folder(self, tmp_path: Path) -> None:
        with pytest.raises(FileNotFoundError, match="data_META"):
            MtdLoader.from_file(tmp_path)

    def test_a_second_source(self, archive: Path, folder: Path) -> None:
        loader = MtdLoader.from_file(archive, themes=["MTD0807"])
        with pytest.raises(ValueError, match="reads one source"):
            loader.load(folder, themes=["MTD1044"])
        assert loader.themes == ["MTD0807"]
        loader.clear()
        assert loader.load(folder, themes=["MTD1044"]).themes == ["MTD1044"]

    def test_one_source(self, archive: Path) -> None:
        with pytest.raises(ValueError, match="got none"):
            MtdLoader().load()
        with pytest.raises(ValueError, match="got 2"):
            MtdLoader().load(archive, archive)

    def test_the_refusal_names_the_encoding_read(self, folder: Path) -> None:
        edit(folder, ALIGNMENT_0807, "6.66667", "6.70000")
        reading = (
            "The alignment counts the quarters of data_EDM-corr_MID; this theme "
            "encoding was read from {}."
        )
        with pytest.raises(ValueError) as default:
            MtdLoader.from_file(folder, themes=["MTD0807"])
        assert str(default.value).endswith(reading.format("data_EDM-corr_MID"))
        with pytest.raises(ValueError) as score:
            MtdLoader.from_file(folder, themes=["MTD0807"], theme_midi="data_SCORE_MID")
        assert f"data_SCORE_MID/{STEM_0807}.mid" in str(score.value)
        assert str(score.value).endswith(reading.format("data_SCORE_MID"))

    def test_an_unknown_keyword_of_create_bundle(self, archive: Path) -> None:
        loader = MtdLoader.from_file(archive, themes=["MTD0807"])
        with pytest.raises(TypeError, match="lengths"):
            loader.create_bundle(lengths={})

    def test_an_unknown_keyword_of_create_timeline(self, archive: Path) -> None:
        loader = MtdLoader.from_file(archive, themes=["MTD0807"])
        with pytest.raises(TypeError, match="lenghts"):
            loader.create_timeline(loader.create_timelines()[0].id, lenghts={})

    def test_groups_of_timelines_lacking_a_member(self, archive: Path) -> None:
        loader = MtdLoader.from_file(archive, themes=["MTD0807"])
        track, *files = loader.create_timelines()
        with pytest.raises(KeyError, match=track.id):
            loader.create_groups(files)

    def test_nothing_loaded(self) -> None:
        with pytest.raises(RuntimeError, match="load"):
            MtdLoader().create_bundle()
        with pytest.raises(RuntimeError, match="load"):
            MtdLoader().create_groups()


# endregion


# region Representation


def test_html_card_counts_claims(archive: Path) -> None:
    html = MtdLoader.from_file(archive, movements=[PIANO])._repr_html_()
    assert "<tr><td><b>Claims</b></td><td>26</td></tr>" in html
    assert "<tr><td><b>Themes</b></td><td>2</td></tr>" in html
    assert "Events" not in html
    assert repr(MtdLoader.from_file(archive, movements=[PIANO])) == (
        "MtdLoader(movements=1, themes=2, claims=26)"
    )


def test_theme_files_are_the_labels() -> None:
    assert [file.label for file in THEME_FILES] == LABELS
