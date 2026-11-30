"""Cross-Validation Test Suite for Score Loaders.

This module validates that all score loaders produce consistent results by
cross-comparing their output on the same musical work (Chopin Op. 10 No. 3).

## Validation Rationale

The cross-validation is trustworthy because:

1. **TSV as Gold Standard**: ms3's TSV files are derived from MuseScore (.mscx)
   files using established parsing. They represent "ground truth" for temporal
   positions, durations, and pitch spelling.

2. **Independent Implementations**: Each loader uses a different parsing library:
   - TSV: ms3 (direct tabular load)
   - Partitura: partitura (specialized MIR library)
   - Music21: music21 (general-purpose musicology library)

   Agreement across 3 independent implementations strongly suggests correctness.

3. **Overlapping Columns**: We compare fields that all loaders extract:
   - quarterbeats: High trust (computed from divs/ticks)
   - duration_qb: High trust (computed from note duration)
   - midi: Very high trust (the raw MIDI number; a spelled score keeps
     it as a non-default raw int that affords EnharmonicPitch)
   - mc: Medium trust (derived from measure structure)

NOTE: Tests for quarterbeats, duration_qb, and mc cross-validation were removed
because the unified schema now uses 'start' and 'duration' struct columns instead
of the original per-field columns. Only note count and MIDI pitch (exact match)
cross-validation remain.
"""

import warnings
from collections import Counter
from pathlib import Path

import pandas as pd
import pyarrow as pa
import pytest

from timetoalign.core.events import (
    EnharmonicPitch,
    MidiNote,
    MidiPitch,
    Note,
    ScoreNote,
    SpecificPitch,
)
from timetoalign.loader.score.events import ScoreEventType
from timetoalign.loader.score.ms3 import Ms3Loader
from timetoalign.loader.score.music21 import Music21Loader
from timetoalign.loader.score.partitura import PartituraLoader
from timetoalign.loader.score.store import ScoreStore
from timetoalign.loader.score.stores import MidiNoteEventData, NoteEventData
from timetoalign.testdata import ensure_data

from .conftest import SCORE_DIR

DATA_DIR = ensure_data("vienna_1x22")
MS3_DIR = DATA_DIR / "ms3"
CHOPIN_XML = DATA_DIR / "Chopin_op10_no3.musicxml"
CHOPIN_TSV = MS3_DIR / "chopin_op10_no3.notes.tsv"


def extract_notes_df(store: ScoreStore, loader_name: str) -> pd.DataFrame:
    """Extract notes as sorted DataFrame with flattened struct columns."""
    df = store.notes.to_dataframe()

    # Filter to Notes only (exclude Rests for fair comparison)
    df = df[df["event_type"] == "ScoreNote"].reset_index(drop=True)

    # Flatten rational structs to floats for comparison
    for col in ["quarterbeats", "duration_qb", "mc_onset", "mn_onset"]:
        if col in df.columns:
            df[f"{col}_float"] = df[col].apply(
                lambda x: (
                    x["numerator"] / x["denominator"]
                    if isinstance(x, dict) and x.get("denominator")
                    else None
                )
            )

    # The source MIDI number lives in the raw ``midi`` int column
    # (represent once; EnharmonicPitch is afforded over it).
    if "midi" in df.columns:
        df["midi_number"] = df["midi"].apply(lambda x: int(x) if pd.notna(x) else None)

    # Sort deterministically by (quarterbeats, pitch)
    sort_cols = ["quarterbeats_float", "midi_number"]
    df = df.sort_values(by=[c for c in sort_cols if c in df.columns]).reset_index(
        drop=True
    )

    return df


@pytest.fixture
def gold_df():
    """Load TSV gold standard."""
    loader = Ms3Loader().load(CHOPIN_TSV)
    return extract_notes_df(loader.store, "TSV")


@pytest.fixture
def partitura_df():
    """Load Partitura MusicXML."""
    loader = PartituraLoader().load(CHOPIN_XML)
    return extract_notes_df(loader.store, "Partitura")


@pytest.fixture
def music21_df():
    """Load Music21 MusicXML."""
    loader = Music21Loader().load(CHOPIN_XML)
    return extract_notes_df(loader.store, "Music21")


class TestNoteCountConsistency:
    """Verify all loaders return consistent note counts."""

    def test_note_counts_exact_match(self, gold_df, partitura_df, music21_df):
        """All loaders should return exactly 498 notes."""
        assert len(gold_df) == 498, f"TSV gold has {len(gold_df)} notes, expected 498"
        assert (
            len(partitura_df) == 498
        ), f"Partitura has {len(partitura_df)} notes, expected 498"
        assert (
            len(music21_df) == 498
        ), f"Music21 has {len(music21_df)} notes, expected 498"


class TestMidiPitchExact:
    """MIDI pitch must match exactly (no tolerance).

    Rationale: the MIDI number is unambiguous - a note is either the right pitch
    or wrong. There is no room for interpretation or rounding. This is our
    highest-confidence validation field.
    """

    def test_partitura_pitch(self, gold_df, partitura_df):
        """Partitura MIDI pitch matches TSV gold exactly."""
        mismatches = gold_df["midi_number"] != partitura_df["midi_number"]

        if mismatches.any():
            first_idx = mismatches.idxmax()
            pytest.fail(
                f"MIDI pitch mismatch at index {first_idx}: "
                f"Gold={gold_df['midi_number'].iloc[first_idx]}, "
                f"Partitura={partitura_df['midi_number'].iloc[first_idx]}"
            )

    def test_music21_pitch(self, gold_df, music21_df):
        """Music21 MIDI pitch matches TSV gold exactly."""
        mismatches = gold_df["midi_number"] != music21_df["midi_number"]

        if mismatches.any():
            first_idx = mismatches.idxmax()
            pytest.fail(
                f"MIDI pitch mismatch at index {first_idx}: "
                f"Gold={gold_df['midi_number'].iloc[first_idx]}, "
                f"Music21={music21_df['midi_number'].iloc[first_idx]}"
            )

    @pytest.mark.parametrize(
        ("loader_class", "source"),
        [
            (Ms3Loader, CHOPIN_TSV),
            (PartituraLoader, CHOPIN_XML),
            (Music21Loader, CHOPIN_XML),
        ],
    )
    def test_loader_affords_both_midi_number_views(
        self, loader_class, source: Path
    ) -> None:
        """Every score loader exposes EP and MP over identical MIDI numbers."""
        events = loader_class.from_file(source).get_events()
        enharmonic = events.get_field(EnharmonicPitch)
        midi = events.get_field(MidiPitch)

        assert len(enharmonic) == len(midi) == 498
        assert [enharmonic[i].midi_number for i in range(498)] == [
            midi[i].midi_number for i in range(498)
        ]
        if loader_class is Ms3Loader:
            assert enharmonic[0].midi_number == midi[0].midi_number == 59


class TestPitchNameParity:
    """Every loader gives every note the same name, spelled with ``♯``/``♭``.

    The rows of the three loaders are not in one order (sorted by MIDI pitch,
    ties in parser order), so the multisets of ``(MIDI pitch, name)`` pairs are
    compared.
    """

    @staticmethod
    def _pairs(df: pd.DataFrame) -> Counter:
        return Counter(zip(df["midi_number"], df["name"]))

    def test_partitura_names(self, gold_df, partitura_df):
        assert self._pairs(gold_df) == self._pairs(partitura_df)

    def test_music21_names(self, gold_df, music21_df):
        assert self._pairs(gold_df) == self._pairs(music21_df)

    def test_ms3_names_use_the_signs(self, gold_df):
        names = gold_df["name"].tolist()
        assert sum("♯" in name for name in names) == 217
        assert names.count("B♯4") == 2
        assert [name for name in names if "#" in name or "b" in name[1:]] == []

    @pytest.mark.slow
    def test_verovio_names_are_among_ms3s(self):
        pytest.importorskip("verovio")
        from timetoalign.loader.score import VerovioLoader

        score = SCORE_DIR / "beethoven_op18-4iv_multimodal" / "ABC"

        def distinct_pairs(store: ScoreStore) -> set:
            df = store.notes.to_dataframe()
            df = df[df["event_type"] == "ScoreNote"]
            return set(zip(df["midi"], df["name"]))

        verovio = distinct_pairs(
            VerovioLoader.from_file(score / "n04op18-4_04.mei").store
        )
        ms3 = distinct_pairs(
            Ms3Loader.from_file(score / "n04op18-4_04.notes.tsv").store
        )

        assert (len(verovio), len(ms3)) == (64, 65)
        assert verovio <= ms3
        assert ms3 - verovio == {(42, "F♯2")}


def _triad(folder: Path) -> Path:
    """A one-track MIDI file: C♯4, E4, G4, a quarter each, velocity 70, channel 2."""
    mido = pytest.importorskip("mido")
    track = mido.MidiTrack()
    for pitch in (61, 64, 67):
        track.append(
            mido.Message("note_on", note=pitch, velocity=70, channel=2, time=0)
        )
        track.append(
            mido.Message("note_off", note=pitch, velocity=0, channel=2, time=480)
        )
    source = folder / "triad.midi"
    mido.MidiFile(ticks_per_beat=480, tracks=[track]).save(source)
    return source


def _types(store: ScoreStore) -> Counter:
    """The tally of the event types of *store*'s notes."""
    return Counter(store.notes.table.column("event_type").to_pylist())


def _kept_as_notes(store: ScoreStore) -> Counter:
    """The tally of the rows ``filter(event_type="Note")`` keeps."""
    kept = store.notes.filter(event_type="Note").table
    return Counter(kept.column("event_type").to_pylist())


class TestNoteTypes:
    """Every note names the type its source states (README "The type of a note")."""

    def test_every_midi_suffix_states_midi_notes(self):
        assert {
            suffix: ScoreEventType.note_for(suffix)
            for suffix in (".mid", ".midi", ".smf", ".kar", ".MID", ".musicxml", ".mei")
        } == {
            ".mid": "MidiNote",
            ".midi": "MidiNote",
            ".smf": "MidiNote",
            ".kar": "MidiNote",
            ".MID": "MidiNote",
            ".musicxml": "ScoreNote",
            ".mei": "ScoreNote",
        }

    @pytest.mark.parametrize(
        ("loader_class", "source"),
        [
            (Ms3Loader, CHOPIN_TSV),
            (PartituraLoader, CHOPIN_XML),
            (Music21Loader, CHOPIN_XML),
        ],
    )
    def test_a_score_states_score_notes(self, loader_class, source):
        store = loader_class().load(source).store
        assert _types(store) == {"ScoreNote": 498}
        assert _kept_as_notes(store) == {"ScoreNote": 498}

    def test_an_omr_book_states_score_notes(self):
        from timetoalign.loader.score import AudiverisLoader

        store = AudiverisLoader.from_file(
            ensure_data("audiveris") / "IMSLP226462.omr"
        ).store
        assert _types(store) == {"ScoreNote": 1193}
        assert _kept_as_notes(store) == {"ScoreNote": 1193}

    @pytest.mark.parametrize("loader_class", [PartituraLoader, Music21Loader])
    def test_a_midi_file_states_midi_notes(self, loader_class, tmp_path):
        store = loader_class().load(_triad(tmp_path)).store
        assert _types(store) == {"MidiNote": 3}
        assert _kept_as_notes(store) == {"MidiNote": 3}
        assert store.notes.table.column("midi_pitch").to_pylist() == [61, 64, 67]

    @pytest.mark.parametrize("loader_class", [PartituraLoader, Music21Loader])
    def test_a_midi_file_states_no_spelling_staff_or_voice(
        self, loader_class, tmp_path
    ):
        store = loader_class().load(_triad(tmp_path)).store
        notes = store.notes
        assert type(notes) is MidiNoteEventData
        assert notes.table.column_names == [
            "id",
            "name",
            "temporal_type",
            "event_type",
            "start",
            "end",
            "duration",
            "mc",
            "mn",
            "mc_onset",
            "mn_onset",
            "midi_pitch",
            "velocity",
            "channel",
            "track",
            "part_id",
            "locator",
            "parse_id",
        ]
        table = notes.table
        assert table.column("name").to_pylist() == [None, None, None]
        assert table.column("midi_pitch").to_pylist() == [61, 64, 67]
        assert table.column("velocity").to_pylist() == [70, 70, 70]
        assert table.column("channel").to_pylist() == [2, 2, 2]
        assert table.column("track").to_pylist() == [0, 0, 0]
        assert table.column("part_id").to_pylist() == ["0"] * 3
        read = list(notes.get_field(MidiNote))
        assert [type(note) for note in read] == [MidiNote] * 3
        assert [note.pitch for note in read] == [
            EnharmonicPitch(midi_number=61),
            EnharmonicPitch(midi_number=64),
            EnharmonicPitch(midi_number=67),
        ]
        assert [(note.velocity, note.channel, note.track) for note in read] == [
            (70, 2, 0)
        ] * 3
        with pytest.raises(KeyError):
            notes.get_field(SpecificPitch)
        store.to_parquet(tmp_path / "store")
        back = ScoreStore.from_parquet(tmp_path / "store").notes
        assert type(back) is MidiNoteEventData
        assert back.table.column_names == table.column_names
        assert back.table.to_pylist() == table.to_pylist()

    @pytest.mark.slow
    def test_a_midi_score_states_midi_notes(self):
        source = ensure_data("midi") / "score" / "beethoven_op18.mid"
        with warnings.catch_warnings():
            warnings.simplefilter("error", UserWarning)
            store = PartituraLoader().load(source).store
        assert _types(store) == {"MidiNote": 4186}
        assert _kept_as_notes(store) == {"MidiNote": 4186}
        table = store.notes.table
        assert Counter(
            zip(table.column("channel").to_pylist(), table.column("track").to_pylist())
        ) == {(0, 1): 1325, (1, 2): 1163, (2, 3): 934, (3, 4): 764}

    @pytest.mark.slow
    def test_music21_reads_the_midi_score_as_midi_notes(self):
        source = ensure_data("midi") / "score" / "beethoven_op18.mid"
        store = Music21Loader().load(source).store
        assert _types(store) == {"MidiNote": 3868}
        assert _kept_as_notes(store) == {"MidiNote": 3868}


def _midi_file(folder: Path, name: str, *tracks: list[tuple[int, ...]]) -> Path:
    """Write a 4/4 MIDI file: a conductor track 0, then one track per *tracks*.

    Each note is ``(onset, duration, MIDI pitch, velocity, channel)`` in
    ticks, 480 to the quarter; an empty list writes a track holding no notes.
    """
    mido = pytest.importorskip("mido")
    conductor = mido.MidiTrack(
        [
            mido.MetaMessage("set_tempo", tempo=500000, time=0),
            mido.MetaMessage("time_signature", numerator=4, denominator=4, time=0),
        ]
    )
    written = [conductor]
    for notes in tracks:
        events = []
        for onset, duration, pitch, velocity, channel in notes:
            events.append((onset, 1, "note_on", pitch, velocity, channel))
            events.append((onset + duration, 0, "note_off", pitch, 0, channel))
        track, now = mido.MidiTrack(), 0
        for at, _, kind, pitch, velocity, channel in sorted(events):
            track.append(
                mido.Message(
                    kind, note=pitch, velocity=velocity, channel=channel, time=at - now
                )
            )
            now = at
        written.append(track)
    source = folder / name
    mido.MidiFile(ticks_per_beat=480, tracks=written).save(source)
    return source


def _two_tracks(folder: Path) -> Path:
    """A conductor track and two note tracks (README "Every note of a MIDI file ...")."""
    return _midi_file(
        folder,
        "two_tracks.mid",
        [(0, 480, 60, 50, 0), (480, 480, 64, 51, 0)],
        [(480, 480, 60, 90, 5), (960, 480, 67, 91, 5)],
    )


def _messages(table: pa.Table) -> list[tuple]:
    """``(midi_pitch, start, duration, velocity, channel, track, part_id)`` per row, sorted."""
    return sorted(
        (
            row["midi_pitch"],
            row["start"]["value"],
            row["duration"]["value"],
            row["velocity"],
            row["channel"],
            row["track"],
            row["part_id"],
        )
        for row in table.to_pylist()
    )


class TestMidiMessages:
    """A MIDI file's notes keep the messages' velocity, channel and track (README)."""

    @pytest.mark.parametrize("loader_class", [PartituraLoader, Music21Loader])
    def test_each_note_keeps_its_track(self, loader_class, tmp_path):
        with warnings.catch_warnings():
            warnings.simplefilter("error", UserWarning)
            table = loader_class().load(_two_tracks(tmp_path)).store.notes.table
        rows = sorted(
            table.select(
                ["track", "start", "midi_pitch", "velocity", "channel"]
            ).to_pylist(),
            key=lambda row: (row["track"], row["start"]["value"]),
        )
        assert [
            (row["midi_pitch"], row["velocity"], row["channel"], row["track"])
            for row in rows
        ] == [(60, 50, 0, 1), (64, 51, 0, 1), (60, 90, 5, 2), (67, 91, 5, 2)]
        assert sorted(set(table.column("part_id").to_pylist())) == ["1", "2"]

    @pytest.mark.parametrize("loader_class", [PartituraLoader, Music21Loader])
    def test_a_tied_note_keeps_its_messages(self, loader_class, tmp_path):
        source = _midi_file(
            tmp_path,
            "tie.mid",
            [(0, 480, 60, 71, 2), (480, 1920, 64, 71, 2), (2400, 480, 67, 71, 2)],
        )
        with warnings.catch_warnings():
            warnings.simplefilter("error", UserWarning)
            table = loader_class().load(source).store.notes.table
        assert _messages(table) == [
            (60, 0.0, 1.0, 71, 2, 1, "1"),
            (64, 1.0, 3.0, 71, 2, 1, "1"),
            (64, 4.0, 1.0, 71, 2, 1, "1"),
            (67, 5.0, 1.0, 71, 2, 1, "1"),
        ]

    @pytest.mark.parametrize("loader_class", [PartituraLoader, Music21Loader])
    def test_part_ids_are_the_tracks(self, loader_class, tmp_path):
        source = _midi_file(
            tmp_path,
            "gap.mid",
            [(0, 480, 60, 50, 0)],
            [],
            [(0, 480, 64, 60, 1)],
        )
        with warnings.catch_warnings():
            warnings.simplefilter("error", UserWarning)
            table = loader_class().load(source).store.notes.table
        assert [
            (row[0], row[3], row[4], row[5], row[6]) for row in _messages(table)
        ] == [(60, 50, 0, 1, "1"), (64, 60, 1, 3, "3")]

    @pytest.mark.parametrize("loader_class", [PartituraLoader, Music21Loader])
    def test_a_quantized_unison_keeps_its_messages(self, loader_class, tmp_path):
        source = _midi_file(
            tmp_path, "unison.mid", [(0, 960, 60, 50, 0), (20, 480, 60, 90, 1)]
        )
        with warnings.catch_warnings():
            warnings.simplefilter("error", UserWarning)
            table = loader_class().load(source).store.notes.table
        # Partitura keeps the tick onset 20 (of 480 to the quarter), music21
        # quantizes it to 0.
        second = 20 / 480 if loader_class is PartituraLoader else 0.0
        assert sorted(
            (row[2], row[1], row[3], row[4], row[5]) for row in _messages(table)
        ) == [(1.0, second, 90, 1, 1), (2.0, 0.0, 50, 0, 1)]

    def test_quantized_onsets_pair_in_either_order(self, tmp_path):
        from timetoalign.loader.midi.base import _StatedMidiNotes

        source = _midi_file(
            tmp_path, "unison.mid", [(0, 960, 60, 50, 0), (20, 480, 60, 90, 1)]
        )
        stated = _StatedMidiNotes(source, "Reader")
        assert stated.messages([(0, 60, 0, 1), (0, 60, 0, 2)]) == [
            (90, 1, 1),
            (50, 0, 1),
        ]
        assert stated.messages([(0, 60, 0, 2), (0, 60, 0, 1)]) == [
            (50, 0, 1),
            (90, 1, 1),
        ]

    def test_counts_that_disagree_join_nothing(self, tmp_path):
        from timetoalign.loader._source_log import source_log
        from timetoalign.loader.midi.base import _StatedMidiNotes

        stated = _StatedMidiNotes(_two_tracks(tmp_path), "Reader")
        assert stated.tracks == [1, 2]
        assert [stated.part_id(part) for part in (0, 1, 2)] == ["1", "2", "2"]
        notes = [(0, 60, 0, 1), (0, 60, 2, 1), (0, 64, 1, 1), (1, 67, 2, 1)]
        with pytest.warns(UserWarning) as caught, source_log() as log:
            messages = stated.messages(notes)
        assert messages == [
            (None, None, None),
            (None, None, None),
            (51, 0, 1),
            (91, 5, 2),
        ]
        # The log names no path: the parse names the file.
        assert log.text() == (
            "UserWarning: 2 of 4 notes of the file are left without a velocity, "
            "channel and track: Reader holds 2 notes of MIDI pitch 60 in part 0, the "
            "file states 1 in its track."
        )
        assert [str(warning.message) for warning in caught] == [
            "2 of 4 notes of '"
            + str(tmp_path / "two_tracks.mid")
            + "' are left without "
            "a velocity, channel and track: Reader holds 2 notes of MIDI pitch 60 in "
            "part 0, the file states 1 in its track."
        ]


_TWO_SPELLED = """<?xml version="1.0" encoding="UTF-8"?>
<score-partwise version="4.0">
  <part-list><score-part id="P1"><part-name>Voice</part-name></score-part></part-list>
  <part id="P1">
    <measure number="1">
      <attributes><divisions>1</divisions><time><beats>2</beats><beat-type>4</beat-type></time>
        <clef><sign>G</sign><line>2</line></clef></attributes>
      <note><pitch><step>E</step><alter>-1</alter><octave>4</octave></pitch>
        <duration>1</duration><type>quarter</type></note>
      <note><pitch><step>F</step><alter>1</alter><octave>4</octave></pitch>
        <duration>1</duration><type>quarter</type></note>
    </measure>
  </part>
</score-partwise>
"""


class TestMidiBesideScore:
    """A MIDI file's notes beside a score's read alike in either order (README)."""

    SPELLED = [SpecificPitch(fifths=-3, octave=4), SpecificPitch(fifths=6, octave=4)]
    MIDI = [EnharmonicPitch(midi_number=pitch) for pitch in (61, 64, 67)]

    @staticmethod
    def _pitches(notes) -> tuple[list, list]:
        """The spelled and the MIDI pitches *notes* read, each in row order."""
        read = [note.pitch for note in notes.get_field(Note)]
        return (
            [pitch for pitch in read if isinstance(pitch, SpecificPitch)],
            [pitch for pitch in read if isinstance(pitch, EnharmonicPitch)],
        )

    @pytest.mark.parametrize("loader_class", [PartituraLoader, Music21Loader])
    @pytest.mark.parametrize("midi_first", [False, True])
    def test_either_order(self, loader_class, midi_first, tmp_path):
        score = tmp_path / "two.musicxml"
        score.write_text(_TWO_SPELLED, encoding="utf-8")
        sources = (_triad(tmp_path), score) if midi_first else (score, _triad(tmp_path))
        store = loader_class().load(*sources).store
        notes = store.notes
        assert type(notes) is NoteEventData
        assert self._pitches(notes) == (self.SPELLED, self.MIDI)
        assert len(notes) == 5
        assert notes.has_rests is (loader_class is Music21Loader)
        messages = {
            (row["midi_pitch"], row["velocity"], row["channel"], row["track"])
            for row in notes.table.to_pylist()
        }
        assert messages == {
            (None, None, None, None),
            (61, 70, 2, 0),
            (64, 70, 2, 0),
            (67, 70, 2, 0),
        }
        store.to_parquet(tmp_path / "store")
        back = ScoreStore.from_parquet(tmp_path / "store").notes
        assert type(back) is NoteEventData
        assert self._pitches(back) == (self.SPELLED, self.MIDI)


class TestMeasureOnsets:
    """``mn_onset`` is written only where the source states it."""

    def test_ms3_keeps_the_stated_onsets(self):
        row = Ms3Loader().load(CHOPIN_TSV).store.notes.table.slice(0, 1).to_pylist()[0]
        assert (row["mc_onset"]["numerator"], row["mc_onset"]["denominator"]) == (0, 1)
        assert (row["mn_onset"]["numerator"], row["mn_onset"]["denominator"]) == (3, 8)

    @pytest.mark.parametrize(
        ("loader_class", "rows"),
        [
            (PartituraLoader, {"notes": 498, "controls": 22, "annotations": 5}),
            (Music21Loader, {"notes": 498, "controls": 11, "annotations": 5}),
        ],
    )
    def test_musicxml_loaders_state_no_mn_onset(self, loader_class, rows):
        store = loader_class().load(CHOPIN_XML).store
        facets = {
            "notes": store.notes.table,
            "controls": store.controls.table,
            "annotations": store.annotations.table,
        }
        assert {name: table.num_rows for name, table in facets.items()} == rows
        nulls = {
            name: table.column("mn_onset").null_count for name, table in facets.items()
        }
        assert nulls == rows

    @pytest.mark.parametrize(
        ("loader_class", "n_events"), [(PartituraLoader, 547), (Music21Loader, 536)]
    )
    def test_a_column_of_nulls_keeps_the_stores_type(self, loader_class, n_events):
        loader = loader_class().load(CHOPIN_XML)
        declared = loader.store.notes.table.schema.field("mn_onset")

        events = loader.create_timeline().get_events().table

        assert events.num_rows == n_events
        assert events.schema.field("mn_onset") == declared
        assert declared.type == pa.struct(
            [
                ("value", pa.float64()),
                ("numerator", pa.int64()),
                ("denominator", pa.int64()),
            ]
        )
        assert events.schema.field("mn_onset").metadata == declared.metadata
        assert events.column("mn_onset").null_count == n_events


class TestFirstSpelledPitches:
    """The first notes' stored spelling (README "The first notes' stored spelling")."""

    @pytest.mark.parametrize(
        ("loader_class", "source", "expected"),
        [
            (
                Ms3Loader,
                CHOPIN_TSV,
                [("B3", 5, 3), ("E2", 4, 2), ("E2", 4, 2), ("G♯3", 8, 3)],
            ),
            (
                PartituraLoader,
                CHOPIN_XML,
                [("B3", 5, 3), ("E4", 4, 4), ("G♯3", 8, 3), ("E2", 4, 2)],
            ),
            (
                Music21Loader,
                CHOPIN_XML,
                [("B3", 5, 3), ("E4", 4, 4), ("G♯3", 8, 3), ("E2", 4, 2)],
            ),
        ],
    )
    def test_first_four(self, loader_class, source, expected):
        table = loader_class().load(source).store.notes.table
        assert table.schema.field("specific_pitch").type == pa.struct(
            [pa.field("fifths", pa.int64()), pa.field("octave", pa.int64())]
        )
        assert "cents" not in table.column_names
        rows = table.select(["name", "specific_pitch", "tpc", "octave"]).slice(0, 4)
        assert [
            (
                row["name"],
                row["specific_pitch"]["fifths"],
                row["specific_pitch"]["octave"],
            )
            for row in rows.to_pylist()
        ] == expected
        assert [(row["tpc"], row["octave"]) for row in rows.to_pylist()] == [
            (fifths, octave) for _, fifths, octave in expected
        ]


_QUARTER_TONE = """<?xml version="1.0" encoding="UTF-8"?>
<score-partwise version="4.0">
  <part-list><score-part id="P1"><part-name>Voice</part-name></score-part></part-list>
  <part id="P1">
    <measure number="1">
      <attributes><divisions>1</divisions><time><beats>2</beats><beat-type>4</beat-type></time>
        <clef><sign>G</sign><line>2</line></clef></attributes>
      <note><pitch><step>E</step><alter>-0.5</alter><octave>4</octave></pitch>
        <duration>1</duration><type>quarter</type></note>
      <note><pitch><step>F</step><alter>1</alter><octave>4</octave></pitch>
        <duration>1</duration><type>quarter</type></note>
    </measure>
  </part>
</score-partwise>
"""


class TestCents:
    """A deviation in cents where a source states one (README "Cents where a source states them")."""

    @pytest.fixture
    def source(self, tmp_path: Path) -> Path:
        path = tmp_path / "quarter_tone.musicxml"
        path.write_text(_QUARTER_TONE, encoding="utf-8")
        return path

    def test_music21_states_the_quarter_tone(self, source: Path) -> None:
        notes = Music21Loader().load(source).store.notes
        table = notes.table
        assert table.column("specific_pitch").to_pylist() == [
            {"fifths": 4, "octave": 4},
            {"fifths": 6, "octave": 4},
        ]
        assert table.schema.field("cents").type == pa.float64()
        assert table.column("cents").to_pylist() == [-50.0, None]
        read = list(notes.get_field(ScoreNote))
        assert [(note.pitch, note.cents) for note in read] == [
            (SpecificPitch(fifths=4, octave=4), -50.0),
            (SpecificPitch(fifths=6, octave=4), None),
        ]

    def test_partitura_reads_no_fractional_alteration(self, source: Path) -> None:
        """Known issue: Partitura reads ``<alter>-0.5</alter>`` as no alteration."""
        table = PartituraLoader().load(source).store.notes.table
        assert table.column("specific_pitch").to_pylist() == [
            {"fifths": 4, "octave": 4},
            {"fifths": 6, "octave": 4},
        ]
        assert "cents" not in table.column_names
