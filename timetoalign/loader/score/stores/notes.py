"""NoteEventData: Storage for note/rest/chord events."""

from __future__ import annotations

from typing import Any, ClassVar

import pyarrow as pa
from typing_extensions import Self

from timetoalign.core import IntervalPolicy, NumberType, TimeUnit
from timetoalign.core.events import EnharmonicPitchField, SpecificPitchField
from timetoalign.core.fields import SemanticField
from timetoalign.core.ids import IdMinter
from timetoalign.loader.score.stores.base import ScoreEventData
from timetoalign.storage.events import EventData
from timetoalign.storage.schema import make_rational_field

#: The column of a note's deviation from equal temperament, in cents.
CENTS = "cents"


class NoteEventData(ScoreEventData):
    """EventData for note, rest, and chord events.

    Rich temporal schema following TSV gold standard:
    - start: Continuous logical time (Fraction) - from 'quarterbeats'
    - duration: Duration (Fraction) - from 'duration_qb'
    - mc/mn: Measure context
    - mc_onset/mn_onset: Measure-relative offsets (Fraction)

    Pitch is **represented exactly once**.  A spelled score source
    faithfully supports :class:`~timetoalign.core.events.SpecificPitch`
    (line-of-fifths position + octave), so ``specific_pitch`` is the **sole default
    semantic pitch field** and :meth:`get_pitch_field` returns it.  The
    source MIDI pitch is kept only as the **non-default raw ``midi``
    int** column — redundant data the spelling already determines — which
    the EventData *affords* as an
    :class:`~timetoalign.core.events.EnharmonicPitch` view on request via
    :attr:`_afforded_fields` (so ``get_field(EnharmonicPitch)`` works
    without storing a second pitch struct, and a future check can confirm
    the raw number agrees with the value derived from ``specific_pitch``).

    Pitch / pitch-adjacent fields:
    - specific_pitch: {fifths, octave} (SpecificPitchField, default)
    - midi: source MIDI pitch (raw int64; affords EnharmonicPitch on request)
    - tpc: Tonal Pitch Class (fifths)
    - octave: Octave number
    - cents: the deviation from equal temperament in cents (float64), a
      column only where a note of the source states one
    """

    _extra_fields: ClassVar[list[pa.Field]] = [
        # Temporal - Measure context
        pa.field("mc", pa.int64(), nullable=True, metadata={"number_type": "int64"}),
        pa.field("mn", pa.string(), nullable=True),
        make_rational_field("mc_onset", nullable=True),
        make_rational_field("mn_onset", nullable=True),
        # Pitch — represented once.  SpecificPitch is the sole default
        # semantic pitch field (schema derived from the paired Field's
        # pydantic model, see core/events.py).
        pa.field("specific_pitch", SpecificPitchField.struct_schema(), nullable=True),
        # The source MIDI pitch, kept as a NON-DEFAULT raw int.  It is
        # redundant with ``specific_pitch`` (the spelling determines it),
        # so it is NOT a semantic pitch struct; it affords an
        # EnharmonicPitch view on request (see _afforded_fields).
        pa.field("midi", pa.int64(), nullable=True, metadata={"number_type": "int64"}),
        pa.field(
            "tpc",
            pa.int64(),
            nullable=True,
            metadata={"number_type": "int64", "unit": "fifths"},
        ),
        pa.field(
            "octave", pa.int64(), nullable=True, metadata={"number_type": "int64"}
        ),
        # Attributes
        # ms3 tie values: 1 start, 0 middle, -1 end; null where no tie is stated
        pa.field("tied", pa.int64(), nullable=True),
        pa.field("gracenote", pa.string(), nullable=True),
        pa.field("chord_id", pa.string(), nullable=True),  # the source's chord id
        # Context
        pa.field("voice", pa.int64(), nullable=True, metadata={"number_type": "int64"}),
        pa.field("staff", pa.int64(), nullable=True, metadata={"number_type": "int64"}),
        pa.field("part_id", pa.string(), nullable=True),
    ]

    # The raw ``midi`` integer (ms3's name) affords an EnharmonicPitch view
    # on request (non-default — SpecificPitch remains the sole default pitch
    # field), as ``midi_pitch`` does on every table: a table holding a MIDI
    # file's notes beside a score's reads both, whichever came first.
    _afforded_fields: dict[str, type[SemanticField[Any]]] = {
        **EventData._afforded_fields,
        "midi": EnharmonicPitchField,
    }

    _dropped_keys: ClassVar[tuple[str, ...]] = (
        "quarterbeats_float",
        "duration_qb_float",
        "nominal_duration",
        "scalar",
        "timesig",
        "instant",
    )

    @classmethod
    def _rows_table(
        cls,
        rows: Any,
        unit: TimeUnit,
        number_type: NumberType,
        *,
        interval_policy: IntervalPolicy = IntervalPolicy.warn,
    ) -> pa.Table:
        """The rows' table, with a ``cents`` column where a row states one."""
        table = super()._rows_table(
            rows, unit, number_type, interval_policy=interval_policy
        )
        cents = [row.get(CENTS) for row in rows] if rows else []
        if any(value is not None for value in cents):
            table = table.append_column(
                pa.field(CENTS, pa.float64(), nullable=True),
                pa.array(cents, type=pa.float64()),
            )
        return table

    def __init__(
        self,
        table: pa.Table,
        unit: TimeUnit,
        number_type: NumberType | None = None,
        has_rests: bool = False,
    ) -> None:
        """Initialize NoteEventData.

        Args:
            table: PyArrow table.
            unit: Time unit.
            number_type: Number type.
            has_rests: Whether the source explicitly includes rests.
        """
        super().__init__(table, unit, number_type)
        self._has_rests = has_rests

    @property
    def has_rests(self) -> bool:
        """Return whether the store explicitly contains rests."""
        return self._has_rests

    @property
    def enharmonic_pitch_field(self) -> EnharmonicPitchField:
        """Return an ``EnharmonicPitchField`` view over the source MIDI pitch.

        The score stores pitch once (as ``specific_pitch``); the
        EnharmonicPitch view is *afforded* on request from the raw
        ``midi`` column (see :attr:`_afforded_fields`).

        Returns:
            An ``EnharmonicPitchField`` wrapping the afforded ``midi`` view.

        Raises:
            KeyError: If the table affords no EnharmonicPitch view.
        """
        result = self.get_field(EnharmonicPitchField)
        assert isinstance(result, EnharmonicPitchField)
        return result

    @property
    def specific_pitch_field(self) -> SpecificPitchField:
        """Extract the ``specific_pitch`` field as a ``SpecificPitchField``.

        Returns:
            A ``SpecificPitchField`` wrapping the ``specific_pitch`` field.

        Raises:
            KeyError: If the table has no ``specific_pitch`` field.
        """
        try:
            result = self.get_pitch_field(SpecificPitchField)
            if isinstance(result, SpecificPitchField):
                return result
        except KeyError:
            pass

        col = self._table.column("specific_pitch")
        pa_field = self._table.schema.field("specific_pitch")
        return SpecificPitchField.from_field((col, pa_field))

    @classmethod
    def empty(
        cls,
        unit: TimeUnit = TimeUnit.quarters,
        number_type: NumberType | None = None,
        has_rests: bool = False,
    ) -> Self:
        """Create empty NoteEventData."""
        store = super().empty(unit, number_type)
        store._has_rests = has_rests
        return store

    @classmethod
    def from_dicts(
        cls,
        rows: list[dict[str, Any]],
        unit: TimeUnit = TimeUnit.quarters,
        number_type: NumberType | None = None,
        has_rests: bool = False,
        *,
        interval_policy: IntervalPolicy = IntervalPolicy.warn,
        seed: int | None = None,
        minter: IdMinter | None = None,
    ) -> Self:
        """Create from a score loader's rows, stating whether the source has rests.

        Rows and IDs as :meth:`ScoreEventData.from_dicts
        <timetoalign.loader.score.stores.base.ScoreEventData.from_dicts>`.

        Raises:
            TypeError: If both *seed* and *minter* are given.
        """
        store = super().from_dicts(
            rows,
            unit,
            number_type,
            interval_policy=interval_policy,
            seed=seed,
            minter=minter,
        )
        store._has_rests = has_rests
        return store

    def concat(self, *others: EventData) -> Self:
        """Concatenate as :meth:`EventData.concat`; the join has rests if any part has.

        Args:
            *others: Other EventData.

        Returns:
            A new NoteEventData containing all events, this table's first.
        """
        joined = super().concat(*others)
        joined._has_rests = self._has_rests or any(
            isinstance(other, NoteEventData) and other.has_rests for other in others
        )
        return joined


class MidiNoteEventData(NoteEventData):
    """EventData for the notes of a MIDI file read as a score.

    A MIDI file states each note by its MIDI pitch, with a velocity, on a
    channel, in a track; it spells no note and writes none on a staff or in
    a voice.  The spelling, staff and voice a score reader gives such a note
    are the reader's estimate, so this table holds none of them: its notes
    are :class:`~timetoalign.core.events.MidiNote` s.

    The class declares the columns a MIDI file's rows are built with; it
    reads a table as :class:`NoteEventData` does (the same afforded fields),
    and a table holding a score's notes beside a MIDI file's is a
    :class:`NoteEventData`.

    Fields beyond the base schema:
    - mc/mn, mc_onset/mn_onset: the measure context, as in NoteEventData
    - midi_pitch: the MIDI pitch (raw int64; affords EnharmonicPitch)
    - velocity, channel, track: as the file's messages state them, else null
    - part_id: the reader's part
    """

    _extra_fields: ClassVar[list[pa.Field]] = [
        pa.field("mc", pa.int64(), nullable=True, metadata={"number_type": "int64"}),
        pa.field("mn", pa.string(), nullable=True),
        make_rational_field("mc_onset", nullable=True),
        make_rational_field("mn_onset", nullable=True),
        pa.field(
            "midi_pitch", pa.int64(), nullable=True, metadata={"number_type": "int64"}
        ),
        pa.field("velocity", pa.int64(), nullable=True),
        pa.field("channel", pa.int64(), nullable=True),
        pa.field("track", pa.int64(), nullable=True),
        pa.field("part_id", pa.string(), nullable=True),
    ]
