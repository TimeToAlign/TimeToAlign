"""EventData for MIDI loaders.

:class:`MidiEventData` holds the seven columns a MIDI file states for its
messages, whichever loader reads it (``PerformanceMidiLoader`` through
mido, ``ScoreMidiLoader`` through mido or Partitura). A MIDI track holds no
voice, staff or part, so no such column is stored. The class pairs with the
:class:`~timetoalign.core.events.MidiEvent` pydantic scalar in
``core/events.py``.
"""

from __future__ import annotations

from typing import ClassVar

import pyarrow as pa

from timetoalign.storage.events import EventData


class MidiEventData(EventData):
    """EventData for MIDI events: the seven columns a MIDI file states.

    ``midi_pitch``, ``velocity``, ``channel``, ``track``, ``control``,
    ``value``, ``program``, stored as nullable atomic columns (NOT a struct)
    for fast columnar access.

    A MIDI source is *number-only*: it carries a bare MIDI pitch with no
    enharmonic spelling, so its most-expressive faithful pitch type is
    :class:`~timetoalign.core.events.EnharmonicPitch`. The raw
    ``midi_pitch`` column stays a plain integer (a faithful Layer-0
    column), the library's one name for a MIDI pitch column; every
    EventData *affords* the ``EnharmonicPitchField`` view over it on
    request, without storing a redundant pitch struct. ``midi_pitch`` is
    stored as ``int64`` to match the ``{midi_number: int64}`` shape that
    view materialises into.
    """

    _extra_fields: ClassVar[list[pa.Field]] = [
        # Note fields (required for Notes).  ``midi_pitch`` is int64 so it
        # packs cleanly into the EnharmonicPitch view (``{midi_number: int64}``).
        pa.field("midi_pitch", pa.int64(), nullable=True),
        pa.field("velocity", pa.int8(), nullable=True),
        # MIDI routing
        pa.field("channel", pa.int8(), nullable=True),
        pa.field("track", pa.int16(), nullable=True),
        # Control Change fields
        pa.field("control", pa.int8(), nullable=True),  # CC number
        pa.field("value", pa.int8(), nullable=True),  # CC/Program value
        # Program Change
        pa.field("program", pa.int8(), nullable=True),
    ]
