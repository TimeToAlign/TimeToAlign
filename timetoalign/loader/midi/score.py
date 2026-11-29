"""ScoreMidiLoader: Load score MIDI using partitura."""

from __future__ import annotations

import re
import warnings
from typing import Any

import mido
import numpy as np
import pyarrow as pa

from timetoalign.core.backends import suppressed_backend_warnings

with suppressed_backend_warnings():
    import partitura as pt
    from partitura.io.importmidi import quantize
    from partitura.utils.music import note_array_from_part_list
    from partitura.score import Part, PartGroup, Score

from timetoalign.core import NumberType, TimeUnit
from timetoalign.loader._sources import Source, describe_source
from timetoalign.loader.base import LoadSourceResult, Locator, locate

from .base import (
    MidiLoader,
    _end_of_track,
    _read_midi_file,
    _stated_meter_and_tempo,
)
from .constants import MidiEventType

# Partitura numbers the notes of a score MIDI file ``n0``, ``n1``, ... in the
# order it pairs them; a note array of several parts prefixes ``P00_``, ...
_PARTITURA_NOTE_ID = re.compile(r"(?:P\d+_)?n(\d+)")


def _quantized(time: int, unit: int | float) -> int | float:
    """Quantize a tick time as Partitura's MIDI import does.

    Partitura's ``quantize`` returns an ``int`` for an integer unit and a
    float otherwise; for a scalar time it never returns an array.

    Args:
        time: The absolute tick time of a message.
        unit: The quantization unit.

    Returns:
        The quantized time, exactly as Partitura computes it.

    Raises:
        TypeError: If Partitura returns an array for the scalar time.
    """
    at = quantize(time, unit)
    if isinstance(at, np.ndarray):
        raise TypeError(f"Partitura quantized the tick time {time} to an array")
    return at


# One note of the file as its messages state it: onset, MIDI pitch, duration,
# velocity, channel, track and the note-on message's locator.
_StatedNote = tuple[int | float, int, int | float, int, int, int, Locator]


def _partitura_stated_notes(
    mid: mido.MidiFile, quantization_unit: int | float | None
) -> list[_StatedNote]:
    """Read every note of a MIDI file in Partitura's score numbering.

    ``partitura.load_score_midi`` pairs note-ons with note-offs but keeps
    neither velocity, nor channel, nor track. This pass pairs the same
    messages the same way (per track, keyed by channel and pitch; a note-on
    of velocity 0 ends a note; a note-off without a sounding note is
    ignored) and orders the notes as Partitura numbers them: tracks and
    channels in ascending order, each channel's notes in the order they end.

    Args:
        mid: The parsed MIDI file.
        quantization_unit: The quantization Partitura applies to times.

    Returns:
        ``(onset, pitch, duration, velocity, channel, track, locator)`` per
        note, at index ``i`` for Partitura's note ``n{i}``; the locator
        names the note-on message, its steps ``track`` and ``message``.
    """
    notes: dict[tuple[int, int], list[_StatedNote]] = {}
    for track_number, track in enumerate(mid.tracks):
        time = 0
        sounding: dict[tuple[int, int], tuple[int | float, int, Locator]] = {}
        for index, message in enumerate(track):
            time += message.time
            if message.type not in ("note_on", "note_off"):
                continue
            at = _quantized(time, quantization_unit) if quantization_unit else time
            key = (message.channel, message.note)
            if message.type == "note_on" and message.velocity > 0:
                sounding[key] = (
                    at,
                    message.velocity,
                    locate(("track", track_number), ("message", index)),
                )
            elif key in sounding:
                onset, velocity, locator = sounding.pop(key)
                notes.setdefault((track_number, message.channel), []).append(
                    (
                        onset,
                        message.note,
                        at - onset,
                        velocity,
                        message.channel,
                        track_number,
                        locator,
                    )
                )
    return [note for key in sorted(notes) for note in notes[key]]


class ScoreMidiLoader(MidiLoader):
    """Load score MIDI files using partitura or a mido fast path.

    A MIDI file of a score states its notes as any MIDI file does: a MIDI
    pitch, a velocity, the channel of the note-on and the track it is in.
    Both parsers store exactly that, in :class:`MidiEventData`
    (``midi_pitch``, ``velocity``, ``channel``, ``track``). Partitura's
    score parse adds a spelling, a staff, a voice and a part that the file
    does not state (its pitch-spelling estimate, a default staff, and voices
    and parts numbered from the tracks and channels); none of them is
    stored. The default partitura path keeps the notes as Partitura pairs
    them, quantized where ``quantization_unit`` asks; ``parser="mido"``
    pairs the messages itself.

    Partitura's score parse keeps no velocity, channel or track, so the
    default path reads them from the same file and joins them to
    partitura's notes by partitura's note number, checking onset, pitch and
    duration. A note that cannot be joined that way (a partitura release
    numbering its notes otherwise) keeps an empty velocity, channel and
    track, and one ``UserWarning`` per file names the first such note;
    ``parser="mido"`` reads every one.

    A MIDI file states no note IDs, so every event ID is minted by the
    loader's minter (``note_…``), whichever parser reads the file. Each
    note's ``locator`` names its note-on message (its steps ``track`` and
    ``message``, see :class:`MidiLoader`); a note the default path cannot join to the
    file's messages, as for its velocity, names none (null), nor does any
    note read with ``assign_note_ids=False``.
    """

    def __init__(
        self,
        *,
        quantization_unit: int | None = None,
        assign_note_ids: bool = True,
        parser: str = "partitura",
        unit: TimeUnit | None = None,
        number_type: NumberType | None = None,
        **kwargs: Any,
    ) -> None:
        """Initialize ScoreMidiLoader.

        Args:
            quantization_unit: Quantize times to multiples of this unit.
            assign_note_ids: Let Partitura number its notes, which joins each
                note to the velocity, channel and track the file states
                (without it, none is read). The event IDs are minted either
                way: a MIDI file states none.
            parser: MIDI parser, either ``"partitura"`` or ``"mido"``.
            unit: Time unit for coordinates.
            number_type: Number type for coordinates. Defaults to the
                one the unit itself uses.
            **kwargs: Additional arguments passed to parent Loader.
        """
        if parser not in {"partitura", "mido"}:
            raise ValueError("parser must be either 'partitura' or 'mido'")
        if parser == "mido" and quantization_unit is not None:
            raise ValueError(
                "parser='mido' cannot quantize; quantization_unit needs partitura"
            )
        super().__init__(unit=unit, number_type=number_type, **kwargs)
        self._quantization_unit = quantization_unit
        self._assign_note_ids = assign_note_ids
        self._parser = parser
        self._ticks_per_beat: int | None = None

    def _seed_config(self) -> dict[str, object]:
        """The parser and Partitura's options, which shape the events, for the seed."""
        return {
            **super()._seed_config(),
            "parser": self._parser,
            "quantization_unit": self._quantization_unit,
            "assign_note_ids": self._assign_note_ids,
        }

    def _backends(self) -> tuple[str, ...]:
        """mido reads the messages; Partitura, unless ``parser="mido"``, the score."""
        return ("mido",) if self._parser == "mido" else ("mido", "partitura")

    @property
    def ticks_per_beat(self) -> int | None:
        """Return the ticks per beat (PPQ) of the loaded file."""
        return self._ticks_per_beat

    def _stated_messages(
        self,
        note_array: Any,
        stated: list[_StatedNote],
        source: Source,
    ) -> list[tuple[int | None, int | None, int | None, Locator | None]]:
        """Return the velocity, channel, track and note-on of Partitura's notes.

        A row is joined to the file's note of its number (``n{i}``) when that
        note has the row's onset, pitch and duration. A row that cannot be
        joined, because Partitura numbered its notes otherwise, keeps none of
        them: nothing is invented and the file is still read. One
        ``UserWarning`` per file then names the first such note.

        Args:
            note_array: Partitura's note array.
            stated: The file's notes in Partitura's numbering.
            source: The file, named in the warning.

        Returns:
            One velocity, channel, track and locator (steps ``track`` and
            ``message``) per row, all None where Partitura assigned no note
            ID (``assign_note_ids=False``, so no note of the file is named)
            or where the row cannot be joined.
        """
        unjoined: tuple[None, None, None, None] = (None, None, None, None)
        if not self._assign_note_ids:
            return [unjoined] * len(note_array)
        messages: list[tuple[int | None, int | None, int | None, Locator | None]] = []
        first_unjoined: tuple[str, tuple[int, int, int]] | None = None
        for row in note_array:
            note_id = str(row["id"])
            match = _PARTITURA_NOTE_ID.fullmatch(note_id)
            number = int(match.group(1)) if match else len(stated)
            note = (int(row["onset_div"]), int(row["pitch"]), int(row["duration_div"]))
            if number < len(stated) and stated[number][:3] == note:
                messages.append(stated[number][3:])
                continue
            messages.append(unjoined)
            if first_unjoined is None:
                first_unjoined = (note_id, note)
        if first_unjoined is not None:
            note_id, (onset, pitch, duration) = first_unjoined
            warnings.warn(
                f"{messages.count(unjoined)} of {len(messages)} notes of "
                f"'{describe_source(source)}' "
                f"are left without a velocity, channel and track: Partitura's "
                f"note {note_id!r} (onset {onset}, pitch {pitch}, duration "
                f"{duration}) is the first that is not the file's note of that "
                f"number. parser='mido' reads every one.",
                UserWarning,
                stacklevel=4,
            )
        return messages

    def _load_source(self, source: Source) -> LoadSourceResult:
        """Load a MIDI file using the configured parser.

        Args:
            source: The MIDI file: a path or a ZIP archive member.

        Returns:
            Tuple of metadata and vectorized event field arrays.
        """
        if self._parser == "mido":
            return self._parse_mido_source(
                source,
                parse_durations=True,
                include_controls=False,
                include_program_changes=False,
                on0_means_off=True,
            )

        # Load score using partitura, from the file parsed once: the same
        # messages give the velocities partitura's score parse leaves out.
        # Note: partitura can return Score, Part, PartGroup, or list
        mid = _read_midi_file(source)
        # The axis the file states, read from its messages as the mido
        # parser reads it: Partitura's divisions are the header's ticks per
        # quarter, and its score parse keeps no tempo map.
        self._ticks_per_beat = mid.ticks_per_beat
        self._end_of_track = _end_of_track(mid)
        axis = {
            "ticks_per_beat": self._ticks_per_beat,
            "end_of_track": self._end_of_track,
            **_stated_meter_and_tempo(mid),
        }
        with suppressed_backend_warnings():
            score_data = pt.load_score_midi(
                mid,
                quantization_unit=self._quantization_unit,
                assign_note_ids=self._assign_note_ids,
            )

        # Normalize to a list of parts
        parts: list[Part] = []
        if isinstance(score_data, Score):
            parts = score_data.parts
        elif isinstance(score_data, (Part, PartGroup)):
            # PartGroup handling is recursive in partitura, but we need flat list for note_array
            # Helper to flatten
            def flatten_parts(obj):
                """Return the parts of a Part or PartGroup tree, depth first."""
                if isinstance(obj, Part):
                    return [obj]
                elif isinstance(obj, PartGroup):
                    flat = []
                    for child in obj.children:
                        flat.extend(flatten_parts(child))
                    return flat
                return []

            parts = flatten_parts(score_data)
        elif isinstance(score_data, list):
            # List of Part/PartGroup
            parts = []
            for item in score_data:
                if isinstance(item, Part):
                    parts.append(item)
                # ... theoretically could be PartGroup in list, but load_score_midi usually returns Score or parts

        if not parts:
            # Empty score
            return {"format": "midi", "parser": "partitura", "parts": 0, **axis}, {}

        # Onset, duration, pitch and Partitura's note number of each note;
        # its spelling, staff, voice and part are Partitura's, not the
        # file's, and are not read.
        note_array = note_array_from_part_list(parts)

        messages = self._stated_messages(
            note_array, _partitura_stated_notes(mid, self._quantization_unit), source
        )

        events = []
        for row, (velocity, channel, track, locator) in zip(note_array, messages):
            # No "id": a MIDI file states no note IDs. Partitura's numbering
            # serves the join to the file's messages only; the loader mints
            # the IDs.
            events.append(
                {
                    "temporal_type": "interval",
                    "event_type": MidiEventType.NOTE,
                    "start": int(row["onset_div"]),
                    "end": int(row["onset_div"] + row["duration_div"]),
                    "duration": int(row["duration_div"]),
                    "midi_pitch": int(row["pitch"]),
                    "velocity": velocity,
                    "channel": channel,
                    "track": track,
                    "control": None,
                    "value": None,
                    "program": None,
                    "locator": locator,
                }
            )

        metadata = {
            "format": "midi",
            "parser": "partitura",
            "parts": len(parts),
            **axis,
        }

        if not events:
            return metadata, {}
        table = pa.Table.from_pylist(events)
        fields: dict[str, np.ndarray | pa.Array | pa.ChunkedArray] = {
            name: table.column(name) for name in table.column_names
        }
        return metadata, fields
