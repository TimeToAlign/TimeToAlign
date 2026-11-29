"""Score event-type constants.

This module defines :class:`ScoreEventType`, the shared vocabulary of
``event_type`` / ``event_category`` string constants used across the
score loaders.  Note storage itself lives in
:class:`~timetoalign.loader.score.stores.notes.NoteEventData`, which
represents pitch exactly once.
"""

from __future__ import annotations

from timetoalign.core.events import MidiNote, ScoreNote

#: The suffixes of a Standard MIDI File (``.kar`` a karaoke one), which
#: partitura and music21 read as a score.
MIDI_SUFFIXES = frozenset({".mid", ".midi", ".smf", ".kar"})


class ScoreEventType:
    """Constants for score event types.

    A note of a score is a :class:`~timetoalign.core.events.ScoreNote`: a
    score spells its notes and writes them on a staff, in a voice. A MIDI
    file read as a score states its notes by their MIDI pitch alone, so its
    notes are :class:`~timetoalign.core.events.MidiNote` s
    (:meth:`note_for`).
    """

    # Categories
    CAT_MEASURE = "measure"
    CAT_NOTE = "note"
    CAT_CONTROL = "control"
    CAT_ANNOTATION = "annotation"

    # Common Event Types
    NOTE = ScoreNote.__name__
    MIDI_NOTE = MidiNote.__name__
    REST = "Rest"
    CHORD = "Chord"
    MEASURE = "Measure"

    # Control/Direction Types
    TIME_SIGNATURE = "TimeSignature"
    KEY_SIGNATURE = "KeySignature"
    TEMPO = "Tempo"
    TEMPO_INDICATION = "tempo indication"
    METRONOME = "Metronome"
    DYNAMIC = "Dynamic"
    DIRECTION = "Direction"
    WEDGE = "Wedge"  # Hairpins
    pedal = "Pedal"
    OCTAVE_SHIFT = "OctaveShift"

    # Annotation
    TEXT_BOX = "TextBox"
    TEXT_EXPRESSION = "TextExpression"

    @classmethod
    def note_for(cls, suffix: str) -> str:
        """Return the event type of the notes of a source with *suffix*.

        Args:
            suffix: The source's file suffix, such as ``".musicxml"``; case is
                ignored.

        Returns:
            ``"MidiNote"`` for a MIDI file (its notes are MIDI pitches, any
            spelling a reader gives them is its own estimate), else
            ``"ScoreNote"``.
        """
        return cls.MIDI_NOTE if suffix.lower() in MIDI_SUFFIXES else cls.NOTE
