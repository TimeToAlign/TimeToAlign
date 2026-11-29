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
from .events import MidiEventData, ScoreMidiEventData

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


def _partitura_note_velocities(
    mid: mido.MidiFile, quantization_unit: int | float | None
) -> list[tuple[int | float, int, int | float, int, Locator]]:
    """Read every note of a MIDI file in Partitura's score numbering.

    ``partitura.load_score_midi`` pairs note-ons with note-offs but keeps no
    velocity. This pass pairs the same messages the same way (per track,
    keyed by channel and pitch; a note-on of velocity 0 ends a note; a
    note-off without a sounding note is ignored) and orders the notes as
    Partitura numbers them: tracks and channels in ascending order, each
    channel's notes in the order they end.

    Args:
        mid: The parsed MIDI file.
        quantization_unit: The quantization Partitura applies to times.

    Returns:
        ``(onset, pitch, duration, velocity, locator)`` per note, at index
        ``i`` for Partitura's note ``n{i}``; the locator names the note-on
        message, its steps ``track`` and ``message``.
    """
    notes: dict[
        tuple[int, int], list[tuple[int | float, int, int | float, int, Locator]]
    ] = {}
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
                    (onset, message.note, at - onset, velocity, locator)
                )
    return [note for key in sorted(notes) for note in notes[key]]


class ScoreMidiLoader(MidiLoader):
    """Load score MIDI files using partitura or a mido fast path.

    This loader uses partitura's sophisticated MIDI parsing to extract structural
    information like voices, parts, and specific pitches (optional). It is ideal
    for quantized MIDI files representing scores.

    The default partitura parser emits :class:`ScoreMidiEventData`, the wider
    schema containing ``voice``, ``staff``, and ``part_id``. ``parser="mido"``
    parses only MIDI messages and emits the base :class:`MidiEventData` schema;
    it is appropriate when structural score information is not required.
    Both parsers write each note's ``velocity`` as its note-on message states
    it; partitura's score parse keeps none, so the default path reads the
    velocities from the same file and joins them to partitura's notes by
    partitura's note number, checking onset, pitch and duration. A note that
    cannot be joined that way (a partitura release numbering its notes
    otherwise) keeps an empty velocity, and one ``UserWarning`` per file names
    the first such note; ``parser="mido"`` reads every velocity.

    A MIDI file states no note IDs, so every event ID is minted by the
    loader's minter (``note_…``), whichever parser reads the file. Each
    note's ``locator`` names its note-on message (its steps ``track`` and
    ``message``, see :class:`MidiLoader`); a note the default path cannot join to the
    file's messages, as for its velocity, names none (null), nor does any
    note read with ``assign_note_ids=False``.
    """

    _event_data_class = ScoreMidiEventData

    def __init__(
        self,
        *,
        part_voice_assign_mode: int = 0,
        quantization_unit: int | None = None,
        estimate_voice_info: bool = False,
        estimate_key: bool = False,
        assign_note_ids: bool = True,
        parser: str = "partitura",
        unit: TimeUnit | None = None,
        number_type: NumberType | None = None,
        **kwargs: Any,
    ) -> None:
        """Initialize ScoreMidiLoader.

        Args:
            part_voice_assign_mode: Partitura mode for assigning parts/voices (0-5).
            quantization_unit: Quantize times to multiples of this unit.
            estimate_voice_info: Use Chew & Wu algorithm for voice separation.
            estimate_key: Use Krumhansl algorithm for key estimation.
            assign_note_ids: Let Partitura number its notes, which joins each
                note to the velocity the file states (without it, no
                velocity is read). The event IDs are minted either way: a
                MIDI file states none.
            parser: MIDI parser, either ``"partitura"`` or ``"mido"``.
            unit: Time unit for coordinates.
            number_type: Number type for coordinates. Defaults to the
                one the unit itself uses.
            **kwargs: Additional arguments passed to parent Loader.
        """
        if parser not in {"partitura", "mido"}:
            raise ValueError("parser must be either 'partitura' or 'mido'")
        if parser == "mido" and (
            part_voice_assign_mode != 0
            or quantization_unit is not None
            or estimate_voice_info
            or estimate_key
        ):
            raise ValueError(
                "parser='mido' cannot use structural score options; "
                "part_voice_assign_mode, quantization_unit, estimate_voice_info, "
                "and estimate_key need partitura"
            )
        if parser == "mido":
            self._event_data_class = MidiEventData
        super().__init__(unit=unit, number_type=number_type, **kwargs)
        self._part_voice_assign_mode = part_voice_assign_mode
        self._quantization_unit = quantization_unit
        self._estimate_voice_info = estimate_voice_info
        self._estimate_key = estimate_key
        self._assign_note_ids = assign_note_ids
        self._parser = parser
        self._ticks_per_beat: int | None = None

    def _seed_config(self) -> dict[str, object]:
        """The parser and Partitura's options, which shape the events, for the seed."""
        return {
            **super()._seed_config(),
            "parser": self._parser,
            "part_voice_assign_mode": self._part_voice_assign_mode,
            "quantization_unit": self._quantization_unit,
            "estimate_voice_info": self._estimate_voice_info,
            "estimate_key": self._estimate_key,
            "assign_note_ids": self._assign_note_ids,
        }

    def _backends(self) -> tuple[str, ...]:
        """mido reads the messages; Partitura, unless ``parser="mido"``, the score."""
        return ("mido",) if self._parser == "mido" else ("mido", "partitura")

    @property
    def ticks_per_beat(self) -> int | None:
        """Return the ticks per beat (PPQ) of the loaded file."""
        return self._ticks_per_beat

    def _stated_velocities(
        self,
        note_array: Any,
        stated: list[tuple[int | float, int, int | float, int, Locator]],
        source: Source,
    ) -> list[tuple[int | None, Locator | None]]:
        """Return the velocity and note-on message of each of Partitura's notes.

        A row is joined to the file's note of its number (``n{i}``) when that
        note has the row's onset, pitch and duration. A row that cannot be
        joined, because Partitura numbered its notes otherwise, keeps an empty
        velocity: nothing is invented and the file is still read. One
        ``UserWarning`` per file then names the first such note.

        Args:
            note_array: Partitura's note array.
            stated: The file's notes in Partitura's numbering.
            source: The file, named in the warning.

        Returns:
            One velocity and locator (steps ``track`` and ``message``) per row,
            both None where Partitura assigned no note ID
            (``assign_note_ids=False``, so no note of the file is named) or
            where the row cannot be joined.
        """
        if not self._assign_note_ids:
            return [(None, None)] * len(note_array)
        velocities: list[tuple[int | None, Locator | None]] = []
        first_unjoined: tuple[str, tuple[int, int, int]] | None = None
        for row in note_array:
            note_id = str(row["id"])
            match = _PARTITURA_NOTE_ID.fullmatch(note_id)
            number = int(match.group(1)) if match else len(stated)
            note = (int(row["onset_div"]), int(row["pitch"]), int(row["duration_div"]))
            if number < len(stated) and stated[number][:3] == note:
                velocities.append((stated[number][3], stated[number][4]))
                continue
            velocities.append((None, None))
            if first_unjoined is None:
                first_unjoined = (note_id, note)
        if first_unjoined is not None:
            note_id, (onset, pitch, duration) = first_unjoined
            warnings.warn(
                f"{velocities.count((None, None))} of {len(velocities)} notes of "
                f"'{describe_source(source)}' "
                f"are left without a velocity: Partitura's note {note_id!r} (onset "
                f"{onset}, pitch {pitch}, duration {duration}) is the first that is "
                f"not the file's note of that number. parser='mido' reads every "
                f"velocity.",
                UserWarning,
                stacklevel=4,
            )
        return velocities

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
                part_voice_assign_mode=self._part_voice_assign_mode,
                quantization_unit=self._quantization_unit,
                estimate_voice_info=self._estimate_voice_info,
                estimate_key=self._estimate_key,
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

        # Generate note array with all info
        # We use include_staff=True if available in partitura version
        note_array = note_array_from_part_list(parts, include_staff=True)

        velocities = self._stated_velocities(
            note_array, _partitura_note_velocities(mid, self._quantization_unit), source
        )

        # Extract events
        events = []

        # Iterate over structured array
        for row, (velocity, locator) in zip(note_array, velocities):
            # row fields: onset_div, duration_div, pitch, voice, id, staff, ...
            # No "id": a MIDI file states no note IDs. Partitura's numbering
            # serves the velocity join only; the loader mints the IDs.
            event = {
                "temporal_type": "interval",
                "event_type": MidiEventType.NOTE,
                "start": int(row["onset_div"]),
                "end": int(row["onset_div"] + row["duration_div"]),
                "duration": int(row["duration_div"]),
                "pitch": int(row["pitch"]),
                "velocity": velocity,
                "voice": int(row["voice"]) if "voice" in row.dtype.names else None,
                "staff": int(row["staff"]) if "staff" in row.dtype.names else None,
                # Part ID is tricky in unified array, but partitura usually encodes it in ID
                # or we can't easily get it per row without complex mapping.
                # For now, we'll leave part_id null or extract from ID if encoded.
                "part_id": None,
                # Nullable mido fields
                "channel": None,
                "track": None,
                "control": None,
                "value": None,
                "program": None,
                "locator": locator,
            }
            events.append(event)

        metadata = {
            "format": "midi",
            "parser": "partitura",
            "part_voice_assign_mode": self._part_voice_assign_mode,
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
