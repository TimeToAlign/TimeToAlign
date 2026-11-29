"""MidiNote: the note a MIDI pitch states (see README, ``test_midi_note.py``)."""

from __future__ import annotations

from fractions import Fraction
from pathlib import Path
from typing import Any

import pyarrow as pa
import pytest
from pydantic import ValidationError

from timetoalign.core import (
    Coordinate,
    Duration,
    EnharmonicPitch,
    MidiNote,
    MidiNoteField,
    MidiPitch,
    Note,
    NoteField,
    NumberType,
    ScoreNote,
    SpecificPitch,
    SpecificPitchClass,
    TimeUnit,
)
from timetoalign.core.protocols import MidiNoteLike, NoteLike, ScoreNoteLike
from timetoalign.storage.events import EventData
from timetoalign.storage.mixins import _get_field_class_for_scalar, _get_field_type_map

NOTE_MEMBERS = ["start", "end", "duration", "pitch", "cents", "velocity", "instrument"]


def _midi_note() -> MidiNote:
    return MidiNote(
        start=Coordinate(Fraction(1, 3), TimeUnit.quarters),
        end=Coordinate(Fraction(1, 2), TimeUnit.quarters),
        duration=Duration(Fraction(1, 6), TimeUnit.quarters),
        pitch=EnharmonicPitch(midi_number=59),
        velocity=64,
        channel=9,
        track=2,
    )


def _refusal(pitch: object) -> str:
    return (
        "Value error, A MidiNote states its pitch as a MIDI pitch, never a "
        f"spelling: got the {type(pitch).__name__} {pitch}. Give an "
        "EnharmonicPitch (its midi_number), or write the note as a ScoreNote."
    )


class TestMidiNoteType:
    """A Note with a channel and a track."""

    def test_subtype_and_members(self) -> None:
        assert issubclass(MidiNote, Note)
        assert not issubclass(MidiNote, ScoreNote)
        assert list(MidiNote.model_fields) == [*NOTE_MEMBERS, "channel", "track"]
        note = _midi_note()
        assert (note.channel, note.track, note.velocity) == (9, 2, 64)

    def test_field_struct(self) -> None:
        schema = MidiNoteField.pa_schema
        assert schema.names == [*NoteField.pa_schema.names, "channel", "track"]
        assert schema.field("channel").type == pa.int64()
        assert schema.field("track").type == pa.int64()
        for name in NoteField.pa_schema.names:
            assert schema.field(name) == NoteField.pa_schema.field(name)

    def test_protocols(self) -> None:
        note = _midi_note()
        assert isinstance(note, MidiNoteLike)
        assert isinstance(note, NoteLike)
        assert not isinstance(note, ScoreNoteLike)
        score_note = ScoreNote(start=Coordinate(0, TimeUnit.quarters), voice=1, staff=1)
        assert not isinstance(score_note, MidiNoteLike)

    def test_semantic_type(self) -> None:
        assert _midi_note().semantic_type == "MidiNote"


class TestMidiNotePitch:
    """Its pitch is a MIDI pitch, never a spelling."""

    @pytest.mark.parametrize(
        ("given", "stored"),
        [
            pytest.param(
                EnharmonicPitch(midi_number=60),
                EnharmonicPitch(midi_number=60),
                id="EnharmonicPitch",
            ),
            pytest.param(
                MidiPitch(midi_number=60), MidiPitch(midi_number=60), id="MidiPitch"
            ),
            pytest.param(
                {"midi_number": 60}, EnharmonicPitch(midi_number=60), id="dict"
            ),
            pytest.param(None, None, id="rest"),
        ],
    )
    def test_accepted(self, given: Any, stored: EnharmonicPitch | None) -> None:
        note = MidiNote(start=Coordinate(0, TimeUnit.seconds), pitch=given)
        assert note.pitch == stored
        assert type(note.pitch) is type(stored)
        assert note.is_rest is (stored is None)

    @pytest.mark.parametrize(
        "spelled",
        [
            pytest.param(SpecificPitch.from_string("C4"), id="SpecificPitch"),
            pytest.param(SpecificPitchClass.from_string("C"), id="SpecificPitchClass"),
        ],
    )
    def test_spelling_refused(self, spelled: object) -> None:
        with pytest.raises(ValidationError) as exc_info:
            MidiNote(start=Coordinate(0, TimeUnit.seconds), pitch=spelled)
        errors = exc_info.value.errors()
        assert [(e["type"], e["loc"], e["msg"]) for e in errors] == [
            ("value_error", ("pitch",), _refusal(spelled))
        ]

    def test_a_note_keeps_its_spelling(self) -> None:
        spelled = SpecificPitch.from_string("C4")
        note = Note(start=Coordinate(0, TimeUnit.quarters), pitch=spelled)
        assert note.pitch == spelled


class TestMidiNoteField:
    """One field hierarchy."""

    def test_field_hierarchy(self) -> None:
        assert issubclass(MidiNoteField, NoteField)
        assert MidiNoteField.scalar_cls is MidiNote
        assert MidiNoteField.field_type() == "MidiNoteField"
        assert MidiNoteField.is_rest is NoteField.is_rest

    def test_registered(self) -> None:
        assert _get_field_class_for_scalar(MidiNote) is MidiNoteField
        assert _get_field_type_map()["MidiNoteField"] is MidiNoteField


class TestMidiNoteRows:
    """Rows read alike; a MidiNote never reads a spelling column."""

    def test_to_dict_is_the_notes_plus_channel_and_track(self) -> None:
        note = _midi_note()
        plain = Note(**{name: getattr(note, name) for name in NOTE_MEMBERS})
        assert note.to_dict() == {**plain.to_dict(), "channel": 9, "track": 2}

    def test_row_round_trip(self) -> None:
        note = _midi_note()
        row = {**note.to_dict(), "pitch": {"midi_number": 59}}
        assert MidiNote.from_row(row, unit="quarters", number_type="fraction") == note

    def test_no_spelling_column_is_read(self) -> None:
        spelled = SpecificPitch.from_string("B3")
        row = {
            "start": {"value": 0.0, "numerator": 0, "denominator": 1},
            "specific_pitch": spelled.model_dump(),
            "midi": 59,
        }
        midi_note = MidiNote.from_row(row, unit="quarters", number_type="fraction")
        assert midi_note is not None
        assert midi_note.pitch == EnharmonicPitch(midi_number=59)
        note = Note.from_row(row, unit="quarters", number_type="fraction")
        assert note is not None
        assert note.pitch == spelled
        only_spelled = {key: row[key] for key in ("start", "specific_pitch")}
        rest = MidiNote.from_row(only_spelled, unit="quarters", number_type="fraction")
        assert rest is not None
        assert rest.pitch is None


def _seconds(value: float) -> Coordinate:
    return Coordinate(value, "seconds", number_type="float")


def _played(
    start: float, duration: float, midi: int, velocity: int, channel: int, track: int
) -> dict[str, Any]:
    members = {
        "start": _seconds(start),
        "end": _seconds(start + duration),
        "duration": Duration(duration, "seconds", number_type="float"),
        "pitch": EnharmonicPitch(midi_number=midi),
        "velocity": velocity,
    }
    return members | {"channel": channel, "track": track}


class TestMidiNoteThroughTheTable:
    """A MidiNote is written and read back by its name and through Note."""

    ROWS: list[dict[str, Any]] = [
        {
            "event_type": "MidiNote",
            "start": 0.5,
            "duration": 0.25,
            "pitch": {"midi_number": 60},
            "velocity": 80,
            "channel": 0,
            "track": 1,
        },
        {"event_type": "Rest", "start": 0.75, "duration": 0.25},
        {
            "event_type": "MidiNote",
            "start": 1.0,
            "duration": 0.5,
            "pitch": {"midi_number": 62},
            "velocity": 70,
            "channel": 9,
            "track": 2,
        },
    ]
    PLAYED = [_played(0.5, 0.25, 60, 80, 0, 1), None, _played(1.0, 0.5, 62, 70, 9, 2)]

    def _data(self, **columns: Any) -> EventData:
        rows = [{**row, **columns} for row in self.ROWS]
        return EventData.from_dicts(rows, TimeUnit.seconds, NumberType.float)

    def test_by_its_name(self, tmp_path: Path) -> None:
        data = self._data()
        assert data.table.column("event_type").to_pylist() == [
            "MidiNote",
            "Rest",
            "MidiNote",
        ]
        expected = [None if m is None else MidiNote(**m) for m in self.PLAYED]
        notes = data.get_field(MidiNote)
        assert type(notes) is MidiNoteField
        assert (notes.unit, notes.number_type) == (TimeUnit.seconds, NumberType.float)
        assert list(notes) == expected
        path = tmp_path / "notes.parquet"
        data.to_parquet(path)
        assert list(EventData.from_parquet(path).get_field(MidiNote)) == expected

    def test_through_note(self) -> None:
        notes = self._data().get_field(Note)
        assert type(notes) is NoteField
        assert list(notes) == [
            None if m is None else Note(**{k: m[k] for k in NOTE_MEMBERS if k in m})
            for m in self.PLAYED
        ]

    def test_a_sibling_is_no_score_note(self) -> None:
        data = self._data(staff=1, voice=1)
        with pytest.raises(KeyError) as refused:
            data.get_field(ScoreNote)
        assert refused.value.args[0].startswith(
            "No field matching 'ScoreNoteField' found in table."
        )

    def test_filter_by_type(self) -> None:
        rows = [
            {"event_type": "ScoreNote", "start": Fraction(0), "duration": Fraction(1)},
            {"event_type": "MidiNote", "start": Fraction(1), "duration": Fraction(1)},
            {"event_type": "Rest", "start": Fraction(2), "duration": Fraction(1)},
        ]
        data = EventData.from_dicts(rows, TimeUnit.quarters, NumberType.fraction)

        def types(event_type: str) -> list[str]:
            kept = data.filter(event_type=event_type).table
            return kept.column("event_type").to_pylist()

        assert types("Note") == ["ScoreNote", "MidiNote"]
        assert types("MidiNote") == ["MidiNote"]
        assert types("Rest") == ["Rest"]
