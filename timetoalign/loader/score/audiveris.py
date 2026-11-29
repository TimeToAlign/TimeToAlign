"""AudiverisLoader: the notes and measures an Audiveris book states.

Audiveris, an optical music recognition system, writes what it recognised
on a set of scanned pages into a *book*, a ``.omr`` ZIP archive (read by
:mod:`timetoalign.loader.format.audiveris`). This loader reads the book's
scores as one score: its measures in reading order (sheet, system, stack)
and one note per notehead.

How Audiveris states time, and what is read of it:

- A **stack** is one measure across a system. Its barlines are what the
  recognition gets right most reliably; the length of what was recognised
  in it (the stack's ``duration``) is not: missed rests, misread tuplets or
  flags give a ``duration`` other than the time signature's (the stack's
  ``expected``). The measures are therefore laid out by their **nominal**
  lengths: a measure starts where the nominal lengths of the measures
  before it end, and its actual length is its nominal one. The recognised
  length stays beside it, in its own column.
- A **slot** is one onset in a stack, its ``time-offset`` the time from the
  measure's start in whole notes. A chord starts at the slot where its
  voice states it ``BEGIN``; a note's onset in its measure is that offset.
  An onset Audiveris places at or beyond the measure's nominal length (in a
  measure recognised as too long) is kept as stated, neither clipped nor
  moved: it then lies at or past the start of the next measure.
- Audiveris persists no length of a chord: the ``CONTINUE`` entries of a
  voice say that the chord still sounds at a later slot, which bounds its
  end from below and, by the next slot, from above, without stating it.
  Notes therefore have no duration (``temporal_type`` ``"instant"``).

How a pitch is spelled, as Audiveris spells it (``AbstractNoteInter.getStep``
and ``getOctave``, ``HeadInter.getAlteration``):

- The head's ``pitch`` is its staff position: 0 on the middle line, counting
  lines and spaces downwards. The clef in force is the last clef of the
  head's measure on the head's staff whose centre lies at or left of the
  head's centre, else the last clef on that staff of the closest preceding
  measure of the system holding one, else a treble clef (Audiveris's
  default). A clef's reference line is G4 (G clefs), C4 (C clefs) or F3
  (F clefs), an octave higher or lower for the ``_8VA``/``_8VB`` shapes, at
  the clef's own ``pitch``; a percussion clef reads as a G clef.
- The alteration is the head's own accidental; else the accidental of the
  closest head to its left in the same measure, on the same staff, at the
  same step and octave, that has one; else, for a head a tie ends at, the
  alteration of the head the tie starts from (in the system, or at the left
  end of the slur it continues from the previous system of the sheet); else
  the key signature in force: the key of the head's staff in its measure,
  else in the closest preceding measure of the system holding one.

Neither clef nor key is carried from one system to the next: Audiveris
requires every system to state its own, and reads a staff stating none as
treble without a key.

Measure numbers: Audiveris states no printed measure number but a measure
id, the stack's id within its page plus the ids the pages before it in its
score count (their ``delta-measure-id``), ``X`` before it for the second
half of a measure split by a repeat; its MusicXML export numbers the
measures so. A page stating no ``delta-measure-id`` (Audiveris writes none
for a page whose transcription failed) adds nothing to the ids of the pages
after it, as in Audiveris (``Score.getMeasureIdOffset``). ``mn`` is that
id; ``mc`` counts the measures 1…N over the book.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from fractions import Fraction
from typing import TYPE_CHECKING, Any, Literal

import pyarrow as pa

from timetoalign.core import BoundingBox, NumberType, TimeUnit
from timetoalign.core.events import BoundingBoxField, SpecificPitch
from timetoalign.core.time import build_number_struct_array
from timetoalign.loader._sources import Source, describe_source, source_record
from timetoalign.loader.base import LOCATOR, PARSE_ID, locate
from timetoalign.loader.format.audiveris import (
    OmrBook,
    OmrClef,
    OmrHead,
    OmrMeasure,
    OmrPart,
    OmrStack,
    OmrSystem,
    read_book,
)
from timetoalign.storage.registry import LOCATOR_TYPE
from timetoalign.storage.schema import make_rational_field

from .base import ScoreLoader
from .events import ScoreEventType
from .store import ScoreStore
from .stores import AnnotationEventData, ControlEventData, MeasureData, NoteEventData

if TYPE_CHECKING:
    from timetoalign.core.ids import IdMinter

module_logger = logging.getLogger(__name__)

#: Per clef shape: the diatonic step (C0 = 0, counting steps upwards) of its
#: reference line, and whether the clef's own ``pitch`` places that line
#: (else the line Audiveris assumes for the shape). As ``ClefInter.octaveOf``
#: and ``noteStepOf`` spell a head at staff position ``p``: ``34 - p`` (G
#: clefs, ±7 for ``_8VA``/``_8VB``), ``28 + clef pitch - p`` (C clef),
#: ``24 + clef pitch - p`` (F clef) and, for ``F_CLEF_8VA``/``F_CLEF_8VB``,
#: ``22 - p`` ±7 whatever the clef's own ``pitch``: Audiveris fixes their F
#: line at position -2.
_CLEF_LINES: dict[str, tuple[int, int | None]] = {
    "G_CLEF": (32, None),
    "G_CLEF_SMALL": (32, None),
    "G_CLEF_8VA": (39, None),
    "G_CLEF_8VB": (25, None),
    "PERCUSSION_CLEF": (32, None),
    "C_CLEF": (28, None),
    "F_CLEF": (24, None),
    "F_CLEF_SMALL": (24, None),
    "F_CLEF_8VA": (31, -2),
    "F_CLEF_8VB": (17, -2),
}

#: Audiveris's default clef: a treble clef, its G line at position 2.
_DEFAULT_CLEF = ("G_CLEF", 2)

#: The diatonic steps from C, indexed by a step number modulo 7.
_STEPS: tuple[Literal["C", "D", "E", "F", "G", "A", "B"], ...] = (
    "C", "D", "E", "F", "G", "A", "B",
)  # fmt: skip
_ACCIDENTALS = {
    "DOUBLE_FLAT": -2,
    "FLAT": -1,
    "NATURAL": 0,
    "SHARP": 1,
    "DOUBLE_SHARP": 2,
}

#: The note columns the note table does not declare, verbatim from the book.
_NOTE_EXTRA_FIELDS: dict[str, pa.Field] = {
    name: pa.field(name, data_type)
    for name, data_type in (
        ("sheet", pa.int64()),
        ("system", pa.int64()),
        ("shape", pa.string()),
        ("grade", pa.float64()),
        (LOCATOR, LOCATOR_TYPE),
        (PARSE_ID, pa.string()),
    )
}
#: The measure columns the measure table does not declare.
_MEASURE_EXTRA_FIELDS: dict[str, pa.Field] = {
    **{
        name: make_rational_field(name, nullable=True)
        for name in ("recognized_length", "expected_length", "excess_length")
    },
    **{
        name: pa.field(name, data_type)
        for name, data_type in (
            ("special", pa.string()),
            ("sheet", pa.int64()),
            ("system", pa.int64()),
            ("left", pa.int64()),
            ("right", pa.int64()),
            (LOCATOR, LOCATOR_TYPE),
            (PARSE_ID, pa.string()),
        )
    },
}


def _key_alteration(position: int, fifths: int) -> int:
    """The alteration a key of *fifths* gives the natural step at *position*.

    *position* is the step's place on the line of fifths (C 0, G 1, F -1);
    the rule is ``KeyInter.getAlterFor``.
    """
    if fifths > 0 and position <= fifths - 2:
        return 1
    if fifths < 0 and position >= 6 + fifths:
        return -1
    return 0


@dataclass(frozen=True)
class _Place:
    """Where a head stands: its system, the measure of its chord, its chord."""

    system: OmrSystem
    part: OmrPart
    position: int
    chord: str


class _Speller:
    """Spells the heads of one sheet as Audiveris does (see the module docstring)."""

    def __init__(self, systems: tuple[OmrSystem, ...], where: str) -> None:
        self._systems = systems
        self._where = where
        self._places: dict[str, _Place] = {}
        for system in systems:
            for part in system.parts:
                for position, measure in enumerate(part.measures):
                    for chord_id in measure.head_chords:
                        for head_id in system.chords[chord_id].members:
                            self._places[head_id] = _Place(
                                system, part, position, chord_id
                            )

    def place(self, head: OmrHead) -> _Place:
        return self._places[head.id]

    def _measure(self, place: _Place, position: int | None = None) -> OmrMeasure:
        return place.part.measures[place.position if position is None else position]

    def _clef(self, head: OmrHead, place: _Place) -> tuple[str, int]:
        clefs = place.system.clefs
        own = [clefs[c] for c in self._measure(place).clefs]
        for clef in reversed(own):
            if clef.staff == head.staff and clef.center_x <= head.bounds.center_x:
                return clef.shape, clef.pitch
        for position in range(place.position - 1, -1, -1):
            earlier: list[OmrClef] = [
                clefs[c] for c in self._measure(place, position).clefs
            ]
            for clef in reversed(earlier):
                if clef.staff == head.staff:
                    return clef.shape, clef.pitch
        return _DEFAULT_CLEF

    def step(self, head: OmrHead) -> int:
        """The head's diatonic step, C0 = 0, under the clef in force."""
        place = self.place(head)
        shape, clef_pitch = self._clef(head, place)
        if shape not in _CLEF_LINES:
            raise ValueError(
                f"{self._where}, system {place.system.id}: head {head.id} stands under a "
                f"clef of shape {shape!r}, which names no reference line. Known shapes: "
                f"{list(_CLEF_LINES)}"
            )
        line, assumed = _CLEF_LINES[shape]
        return line + (clef_pitch if assumed is None else assumed) - head.pitch

    def _fifths(self, head: OmrHead, place: _Place) -> int | None:
        keys = place.system.keys
        for position in range(place.position, -1, -1):
            for key_id in self._measure(place, position).keys:
                if keys[key_id].staff == head.staff:
                    return keys[key_id].fifths
        return None

    def _tie_start(self, head: OmrHead, place: _Place) -> OmrHead | None:
        if head.tied_from is not None:
            return place.system.heads.get(head.tied_from)
        if head.tie_extension is not None:
            index = self._systems.index(place.system)
            for system in reversed(self._systems[:index]):
                left = system.slur_left_heads.get(head.tie_extension)
                if left is not None:
                    return system.heads.get(left)
        return None

    def alteration(self, head: OmrHead, fifths: int | None) -> int:
        """The head's alteration under a key of *fifths* (``HeadInter.getAlteration``)."""
        if head.accidental is not None:
            return self._accidental(head)
        place = self.place(head)
        step = self.step(head)
        measure = self._measure(place)
        heads = [
            place.system.heads[member]
            for chord_id in measure.head_chords
            for member in place.system.chords[chord_id].members
        ]
        # Audiveris walks the heads by decreasing centre x from this one on.
        heads.sort(key=lambda other: -other.bounds.center_x)
        started = False
        for other in heads:
            if other is head:
                started = True
            elif (
                started
                and other.staff == head.staff
                and other.accidental is not None
                and self.step(other) == step
            ):
                return self._accidental(other)
        start = self._tie_start(head, place)
        if start is not None and start.id in self._places:
            return self.alteration(start, fifths)
        if fifths is not None:
            natural = SpecificPitch(step=_STEPS[step % 7], octave=step // 7)
            return _key_alteration(natural.fifths, fifths)
        return 0

    def _accidental(self, head: OmrHead) -> int:
        assert head.accidental is not None
        if head.accidental not in _ACCIDENTALS:
            raise ValueError(
                f"{self._where}: head {head.id} carries an accidental of shape "
                f"{head.accidental!r}. Known shapes: {list(_ACCIDENTALS)}"
            )
        return _ACCIDENTALS[head.accidental]

    def spell(self, head: OmrHead) -> SpecificPitch:
        """The head's pitch, spelled (no deviation from equal temperament)."""
        step = self.step(head)
        fifths = self._fifths(head, self.place(head))
        return SpecificPitch(
            step=_STEPS[step % 7],
            alter=self.alteration(head, fifths),
            octave=step // 7,
            cents=0.0,
        )


def _tied(head: OmrHead) -> int | None:
    """The head's ``tied``: 1 a tie starts, -1 one ends, 0 both, None neither."""
    if head.starts_tie:
        return 0 if head.ends_tie else 1
    return -1 if head.ends_tie else None


#: The columns holding numbers on the quarters axis, built exactly.
_NUMBER_COLUMNS = frozenset(
    {
        "start",
        "duration",
        "mc_onset",
        "mn_onset",
        "recognized_length",
        "expected_length",
        "excess_length",
    }
)


def _quarters(whole_notes: Fraction | None) -> Fraction | None:
    """A length Audiveris states in whole notes, in quarters."""
    return None if whole_notes is None else whole_notes * 4


def _struct(values: list[Fraction | None]) -> pa.StructArray:
    return build_number_struct_array(values, number_type=NumberType.fraction)


def _event_data(
    cls: type[NoteEventData] | type[MeasureData],
    columns: dict[str, list[Any]],
    extra: dict[str, pa.Field],
    shapes: dict[str, list[BoundingBox]],
    minter: IdMinter,
) -> Any:
    """Build *cls* from *columns* in quarters, keeping the extra columns typed.

    A column on a number struct (a position, a length) is built exactly from
    its ``Fraction`` values; *shapes* become shape columns in ``pixels``.
    """
    schema = cls.get_schema(TimeUnit.quarters, NumberType.fraction)
    arrays: dict[str, Any] = {}
    fields = []
    for name, values in columns.items():
        field = schema.field(name) if name in schema.names else extra[name]
        if name in _NUMBER_COLUMNS:
            arrays[name] = _struct(values)
        else:
            arrays[name] = pa.array(values, type=field.type)
        if name not in schema.names:
            fields.append(field)
    for name, values in shapes.items():
        field = BoundingBoxField.from_shapes(
            values, unit=TimeUnit.pixels, number_type=NumberType.int, name=name
        )
        arrays[name] = field.to_pyarrow()
        fields.append(field.to_field())
    return cls.from_arrays(
        arrays,
        unit=TimeUnit.quarters,
        number_type=NumberType.fraction,
        extra_fields=fields,
        minter=minter,
    )


class AudiverisLoader(ScoreLoader):
    """Load the notes and measures of an Audiveris book (``.omr``).

    One loader reads one book; its recognised sheets make one score, read
    as the module docstring describes. The store holds:

    - **notes**: one row per notehead, in reading order (sheet, system,
      stack; within a stack by onset, then staff from the top, then from
      the top of the page). ``mc`` and ``mn`` name the measure; ``mc_onset``
      and ``mn_onset`` are the onset in it, its slot's ``time-offset`` in
      quarters; ``quarterbeats`` (``start``) the nominal lengths of the
      measures before it plus ``mc_onset``; no duration (Audiveris states
      none). ``specific_pitch``, ``midi``, ``tpc``, ``octave`` and ``name``
      are spelled from clef, key and accidentals. ``tied`` is 1 where a
      tie starts at the head, -1 where one ends, 0 where one ends and the
      next starts, null where none touches it. Kept from the book:
      ``chord_id`` (the head chord), ``voice`` (its voice in the measure),
      ``staff`` (the staff's position in its system, from 1), ``part_id``,
      ``sheet``, ``system`` (its id on the page), ``shape`` and ``grade``
      of the head, and ``bounds``, the head's rectangle in the pixels of
      its sheet's image (a :class:`~timetoalign.core.BoundingBox` column in
      ``pixels``).
    - **measures**: one row per stack: ``mc``, ``mn``, ``timesig``,
      ``nominal_length`` and ``actual_length`` (equal: recognised lengths
      are not trusted), the measure's position and length (``start``,
      ``duration``, both nominal), ``recognized_length``, the stack's
      ``duration`` in quarters (null where Audiveris states none), the
      repeat signs of the stack (``start_repeat``, ``end_repeat``), and,
      as the stack states them: ``expected_length`` and ``excess_length``
      (its ``expected`` and ``excess``, in quarters, null where absent),
      ``special`` (``PICKUP``, ``FIRST_HALF``, ``SECOND_HALF``,
      ``CAUTIONARY`` or null), ``sheet``, ``system``, and its ``left`` and
      ``right`` x.

    The time signature in force is the last one the book states up to the
    measure, on any staff; a measure before any states none and takes its
    nominal length from the stack's ``expected``. A measure with neither is
    refused.

    The store's metadata names the sheets Audiveris did not recognise
    (``unrecognised_sheets``); loading logs one warning per book naming
    them. Rests are not read.

    Known limitations:

    - **Notes are instants.** The ``.omr`` file states no numeric length
      of a chord, and this reader does not reconstruct one from flags,
      beams, augmentation dots and tuplets; notes have no ``duration``
      (``temporal_type`` ``"instant"``).
    - **Unplaced chords are not read.** A head chord that starts in no
      voice of its measure has no onset in the book; its heads give no
      row, the chord is named in the metadata (``unplaced_chords``), and
      loading logs one warning naming every such chord. The specimen
      below holds ten (sheet 6, system 1, stack 2: four; sheet 7, system
      5, stack 23: six), which Audiveris's MusicXML export leaves out too.
    - **What Audiveris recognised, not the score.** A staff on which no
      clef or key was recognised is spelled as treble without key, as
      Audiveris spells it.

    Examples:
        >>> from timetoalign.testdata import ensure_data
        >>> book = ensure_data("audiveris") / "IMSLP226462.omr"
        >>> loader = AudiverisLoader.from_file(book)
        >>> len(loader.store.measures), len(loader.store.notes)
        (111, 1193)
    """

    _single_source = True

    def __init__(self, *, seed: int | None = None) -> None:
        """Initialize the loader.

        Args:
            seed: The seed of the loader's ID minter (see ``Loader.load``).
        """
        super().__init__(
            unit=TimeUnit.quarters, number_type=NumberType.fraction, seed=seed
        )
        self._book: OmrBook | None = None

    @property
    def book(self) -> OmrBook:
        """The book as read (:class:`~timetoalign.loader.format.audiveris.OmrBook`).

        Raises:
            RuntimeError: If no book has been loaded.
        """
        if self._book is None:
            raise RuntimeError("No Audiveris book loaded. Call load() first.")
        return self._book

    def _load_source(self, source: Source) -> ScoreStore:
        """Read one ``.omr`` book into a ScoreStore.

        Args:
            source: The book: a path or a ZIP archive member.

        Returns:
            The store of its notes and measures.

        Raises:
            FileNotFoundError: If the file does not exist.
            ValueError: If the book is malformed (as
                :func:`~timetoalign.loader.format.audiveris.read_book`
                states), a chord a voice holds starts at a slot without
                ``time-offset``, a measure has neither a time signature in
                force nor an ``expected`` length, or a head stands under a
                clef or carries an accidental of a shape that names no
                pitch; the message names sheet, system and id.
        """
        book = read_book(source)
        self._book = book
        note_columns: dict[str, list[Any]] = {
            name: []
            for name in (
                "name", "temporal_type", "event_type", "start", "mc", "mn",
                "mc_onset", "mn_onset", "specific_pitch", "midi", "tpc", "octave",
                "tied", "chord_id", "voice", "staff", "part_id", *_NOTE_EXTRA_FIELDS,
            )
        }  # fmt: skip
        bounds: list[BoundingBox] = []
        measure_columns: dict[str, list[Any]] = {
            name: []
            for name in (
                "name", "temporal_type", "event_type", "start", "duration", "mc",
                "mn", "timesig", "timesig_num", "timesig_den", "nominal_length",
                "actual_length", "start_repeat", "end_repeat",
                *_MEASURE_EXTRA_FIELDS,
            )
        }  # fmt: skip
        parse_id = self._parse_of(source).id
        unplaced: list[str] = []
        signature: str | None = None
        position = Fraction(0)
        mc = 0
        for score in book.scores:
            offset = 0
            for sheet_number, page_id in score:
                sheet = book.sheet(sheet_number)
                page = next(page for page in sheet.pages if page.id == page_id)
                where = f"Audiveris sheet {sheet_number}"
                speller = _Speller(sheet.systems, where)
                for system in page.systems:
                    at = f"{where}, system {system.id}"
                    for index, stack in enumerate(system.stacks):
                        mc += 1
                        signature = self._signature(system, index, signature)
                        nominal = self._nominal(stack, signature, at)
                        numbers = (
                            None
                            if signature is None
                            else tuple(int(n) for n in signature.split("/"))
                        )
                        mn = stack.score_id(offset)
                        locator = locate(
                            ("sheet", sheet_number),
                            ("system", system.id),
                            key=stack.id,
                            key_name="stack",
                        )
                        row = {
                            "name": f"M{mn}",
                            "temporal_type": "interval",
                            "event_type": "Measure",
                            "start": position,
                            "duration": nominal,
                            "mc": mc,
                            "mn": mn,
                            "timesig": signature,
                            "timesig_num": None if numbers is None else numbers[0],
                            "timesig_den": None if numbers is None else numbers[1],
                            "nominal_length": float(nominal),
                            "actual_length": float(nominal),
                            "start_repeat": "LEFT" in stack.repeats,
                            "end_repeat": "RIGHT" in stack.repeats,
                            "recognized_length": _quarters(stack.duration),
                            "expected_length": _quarters(stack.expected),
                            "excess_length": _quarters(stack.excess),
                            "special": stack.special,
                            "sheet": sheet_number,
                            "system": system.id,
                            "left": stack.left,
                            "right": stack.right,
                            LOCATOR: locator,
                            PARSE_ID: parse_id,
                        }
                        for key, value in row.items():
                            measure_columns[key].append(value)
                        for note in self._note_rows(
                            speller, system, index, stack, at, sheet_number, unplaced
                        ):
                            onset = note.pop("onset")
                            bounds.append(note.pop("bounds"))
                            note.update(
                                start=position + onset,
                                mc=mc,
                                mn=mn,
                                mc_onset=onset,
                                mn_onset=onset,
                            )
                            note[PARSE_ID] = parse_id
                            for key, value in note.items():
                                note_columns[key].append(value)
                        position += nominal
                # A page whose transcription failed states no delta-measure-id;
                # Audiveris then adds nothing to the ids of the pages after it
                # (``Score.getMeasureIdOffset``), and so does this reader.
                if page.delta_measure_id is not None:
                    offset += page.delta_measure_id
        notes = (
            NoteEventData(
                _event_data(
                    NoteEventData, note_columns, _NOTE_EXTRA_FIELDS,
                    {"bounds": bounds}, self._id_minter,
                ).table,
                TimeUnit.quarters,
                NumberType.fraction,
                has_rests=False,
            )
            if bounds
            else NoteEventData.empty()
        )  # fmt: skip
        measures = (
            _event_data(
                MeasureData,
                measure_columns,
                _MEASURE_EXTRA_FIELDS,
                {},
                self._id_minter,
            )
            if mc
            else MeasureData.empty()
        )
        return ScoreStore(
            notes=notes,
            measures=measures,
            controls=ControlEventData.empty(),
            annotations=AnnotationEventData.empty(),
            metadata={
                "format": "audiveris",
                "parser": "AudiverisLoader",
                **source_record(source, "source"),
                "audiveris_version": book.software_version,
                "unrecognised_sheets": list(book.unrecognised),
                "unplaced_chords": unplaced,
            },
        )

    @staticmethod
    def _signature(system: OmrSystem, index: int, before: str | None) -> str | None:
        """The time signature in force in stack *index*: its own, else *before*."""
        for part in system.parts:
            for time_id in part.measures[index].times:
                before = system.times[time_id].label
        return before

    @staticmethod
    def _nominal(stack: OmrStack, signature: str | None, where: str) -> Fraction:
        """The stack's nominal length in quarters."""
        if signature is not None:
            numerator, denominator = signature.split("/")
            return Fraction(int(numerator) * 4, int(denominator))
        if stack.expected is not None:
            return stack.expected * 4
        raise ValueError(
            f"{where}, stack {stack.id}: no time signature is in force and the stack "
            "states no expected length; its nominal length is unknown."
        )

    def _note_rows(
        self,
        speller: _Speller,
        system: OmrSystem,
        index: int,
        stack: OmrStack,
        where: str,
        sheet: int,
        unplaced: list[str],
    ) -> list[dict[str, Any]]:
        """The rows of the heads of stack *index*, ordered within the stack.

        A head chord that starts in no voice of its measure has no onset;
        it is named in *unplaced* and its heads give no row.
        """
        slots = {slot.id: slot for slot in stack.slots}
        staff_positions = {
            staff.id: k for k, staff in enumerate(system.staves, start=1)
        }
        rows = []
        for part in system.parts:
            measure = part.measures[index]
            begins: dict[str, tuple[int, int]] = {}
            for voice in measure.voices:
                for entry in voice.entries:
                    if entry.status == "BEGIN":
                        begins.setdefault(entry.chord, (voice.id, entry.slot))
            for chord_id in measure.head_chords:
                if chord_id not in begins:
                    unplaced.append(f"{where}, stack {stack.id}, head chord {chord_id}")
                    continue
                voice_id, slot_id = begins[chord_id]
                offset = slots[slot_id].time_offset
                if offset is None:
                    raise ValueError(
                        f"{where}, stack {stack.id}: head chord {chord_id} starts at "
                        f"slot {slot_id}, which states no time-offset."
                    )
                for head_id in system.chords[chord_id].members:
                    head = system.heads[head_id]
                    pitch = speller.spell(head)
                    rows.append(
                        {
                            "name": str(pitch),
                            "temporal_type": "instant",
                            "event_type": ScoreEventType.NOTE,
                            "onset": offset * 4,
                            "specific_pitch": {
                                "step": pitch.step,
                                "alter": pitch.alter,
                                "octave": pitch.octave,
                                "cents": pitch.cents,
                            },
                            "midi": pitch.midi_number,
                            "tpc": pitch.fifths,
                            "octave": pitch.octave,
                            "tied": _tied(head),
                            "chord_id": chord_id,
                            "voice": voice_id,
                            "staff": staff_positions[head.staff],
                            "part_id": part.id,
                            "sheet": sheet,
                            "system": system.id,
                            "shape": head.shape,
                            "grade": head.grade,
                            "bounds": BoundingBox.from_xywh(
                                head.bounds.x,
                                head.bounds.y,
                                head.bounds.width,
                                head.bounds.height,
                                unit=TimeUnit.pixels,
                            ),
                            LOCATOR: locate(
                                ("sheet", sheet),
                                ("system", system.id),
                                key=head.id,
                                key_name="head",
                            ),
                        }
                    )
        rows.sort(key=lambda row: (row["onset"], row["staff"], row["bounds"].y.value))
        return rows

    def _accept_source(
        self, path: Source, source_meta: dict[str, Any], payload: ScoreStore
    ) -> None:
        """Keep the store, warning once about what the book holds and places nowhere."""
        super()._accept_source(path, source_meta, payload)
        unrecognised = payload.metadata.get("unrecognised_sheets") or []
        if unrecognised:
            module_logger.warning(
                f"{describe_source(path)}: {len(unrecognised)} sheet(s) were not "
                "recognised by Audiveris and hold no measures: sheet(s) "
                f"{', '.join(map(str, unrecognised))}."
            )
        unplaced = payload.metadata.get("unplaced_chords") or []
        if unplaced:
            module_logger.warning(
                f"{describe_source(path)}: {len(unplaced)} head chord(s) start in no "
                "voice of their measure, so Audiveris states no onset for them; their "
                f"heads are not read: {'; '.join(unplaced)}."
            )

    def clear(self) -> None:
        """Forget the loaded book."""
        super().clear()
        self._book = None
