"""The reader of Audiveris books: what a ``.omr`` file states, as frozen records.

Audiveris, an optical music recognition system, keeps everything it
recognised in a *book*: a ZIP archive holding ``book.xml`` and, per scanned
page (a *sheet*), ``sheet#N/sheet#N.xml`` beside the page's images
(``sheet#N/BINARY.png``, the binarised scan). This module reads that archive
in place, without extracting it, into the records below; nothing in it
computes a musical time or a pitch, which the loaders built on it do
(:class:`~timetoalign.loader.score.AudiverisLoader`,
:class:`~timetoalign.loader.graphical.AudiverisLayoutLoader`).

What is read:

- ``book.xml``: one ``<sheet number=N>`` per sheet. A sheet marked
  ``invalid="true"``, or holding no ``<page>``, was not recognised: it is
  listed (:attr:`OmrBook.unrecognised`), never parsed. A recognised sheet
  lists its pages, each with the ``delta-measure-id`` by which it advances
  the measure ids. The ``<score>`` elements list, in order, the pages that
  make each score (``sheet-number``, ``sheet-page-id``).
- ``sheet#N.xml``: the ``picture``'s ``width`` and ``height`` (pixels), the
  ``skew`` ``slope``, and per ``page`` its ``measure-count`` and systems. A
  *system* (one line of music) holds its *stacks* (one measure across the
  whole system: ``left`` and ``right`` x, ``expected``, ``duration`` and
  ``excess`` in whole notes, optional ``special`` and ``repeat``, and its
  time *slots*: ``x-offset``, ``time-offset`` in whole notes from the
  measure's start), its parts (staves with the points of every staff line;
  one ``measure`` per stack, in stack order, listing its clefs, keys, time
  signatures, chords and per voice the slots each chord occupies) and its
  symbol interpretation graph (``sig``): the *inters* by id and the
  *relations* between them.

Of the inters, these are read: ``head`` (``pitch``: the staff position, 0
on the middle line and counting steps downwards; ``shape``, ``staff``,
``grade``, ``bounds``), ``head-chord`` and ``rest-chord`` (their members
through ``containment`` relations), ``clef`` (``shape``, ``kind``,
``pitch`` of its reference line), ``key`` (``fifths``), ``time-pair`` and
``time-whole`` (``time-rational``), ``alter`` (an accidental, attached to
its head by an ``alter-head`` relation) and ``slur`` (``tie``, its
``left-extension`` into the previous system, its heads by ``slur-head``
relations with their ``side``). Everything else (stems, beams, rests'
positions, texts, dynamics, the glyph index) is not read.

Staff ids and inter ids are unique within a sheet, stack ids within a page.
A malformed book is refused with a ``ValueError`` naming the sheet, the
system and the id concerned.
"""

from __future__ import annotations

import xml.etree.ElementTree as ET
import zipfile
from dataclasses import dataclass
from decimal import ROUND_HALF_EVEN, Decimal, InvalidOperation
from fractions import Fraction
from typing import TYPE_CHECKING

from timetoalign.loader._sources import describe_source

if TYPE_CHECKING:
    from timetoalign.loader._sources import Source

__all__ = [
    "OmrBook",
    "OmrBounds",
    "OmrChord",
    "OmrClef",
    "OmrHead",
    "OmrKey",
    "OmrMeasure",
    "OmrPage",
    "OmrPart",
    "OmrSheet",
    "OmrSlot",
    "OmrStack",
    "OmrStaff",
    "OmrSystem",
    "OmrTime",
    "OmrVoice",
    "OmrVoiceEntry",
    "read_book",
]

#: The book's table of contents inside the archive.
BOOK_MEMBER = "book.xml"


def sheet_member(number: int) -> str:
    """The archive member holding what was recognised on sheet *number*."""
    return f"sheet#{number}/sheet#{number}.xml"


# region Records


@dataclass(frozen=True)
class OmrBounds:
    """An inter's bounding rectangle, in the pixels of its sheet's image.

    Attributes:
        x: The left edge.
        y: The top edge.
        width: The extent along x.
        height: The extent along y.
    """

    x: int
    y: int
    width: int
    height: int

    @property
    def center_x(self) -> int:
        """The x of the centre as Audiveris takes it: ``x + width // 2``."""
        return self.x + self.width // 2


@dataclass(frozen=True)
class OmrHead:
    """One notehead.

    Attributes:
        id: The inter id.
        pitch: The staff position: 0 on the staff's middle line, counting
            steps (lines and spaces) downwards; ``pitch`` rounded as
            Audiveris rounds it (half to even).
        shape: The head's shape (``NOTEHEAD_BLACK``, ``NOTEHEAD_VOID``, …).
        staff: The id of the staff it stands on (unique within the sheet).
        grade: Audiveris's confidence in the interpretation.
        bounds: Its rectangle on the sheet image.
        accidental: The shape of the accidental attached to it
            (``SHARP``, ``FLAT``, ``NATURAL``, ``DOUBLE_SHARP``,
            ``DOUBLE_FLAT``), or None. Where two ``alter-head`` relations
            name the head, the first in the file (Audiveris's choice).
        tied_from: Where a tie ending at this head starts: the id of the
            head at the tie's left end in the same system, or None.
        tie_extension: For a tie ending at this head whose slur continues a
            slur of the previous system (its ``left-extension``), that slur's
            id, else None: its left head is in
            :attr:`OmrSystem.slur_left_heads` of an earlier system of the
            sheet.
        starts_tie: Whether a tie starts at this head: it is the left head
            of a slur marked ``tie="true"``, whether the slur ends in the
            same system or continues into the next (Audiveris marks both
            parts of a tie across systems, ``SlurInter.checkCrossTie``).
    """

    id: str
    pitch: int
    shape: str
    staff: int
    grade: float
    bounds: OmrBounds
    accidental: str | None
    tied_from: str | None
    tie_extension: str | None
    starts_tie: bool

    @property
    def ends_tie(self) -> bool:
        """Whether a tie ends at this head, from this system or the previous one."""
        return self.tied_from is not None or self.tie_extension is not None


@dataclass(frozen=True)
class OmrChord:
    """One chord: heads, or rests.

    Attributes:
        id: The inter id.
        rest: True for a ``rest-chord``, False for a ``head-chord``.
        staff: The id of the staff the chord stands on, as stated.
        members: The ids of its heads (or rests), as the containment
            relations state them, in document order.
    """

    id: str
    rest: bool
    staff: int | None
    members: tuple[str, ...]


@dataclass(frozen=True)
class OmrClef:
    """One clef.

    Attributes:
        id: The inter id.
        shape: ``G_CLEF``, ``F_CLEF``, ``C_CLEF``, ``G_CLEF_8VB``, …
        kind: ``TREBLE``, ``BASS``, ``ALTO``, …, or None.
        pitch: The staff position of the clef's reference line.
        staff: The id of its staff.
        center_x: The x of its centre.
    """

    id: str
    shape: str
    kind: str | None
    pitch: int
    staff: int
    center_x: int


@dataclass(frozen=True)
class OmrKey:
    """One key signature: ``fifths`` sharps (positive) or flats (negative)."""

    id: str
    fifths: int
    staff: int


@dataclass(frozen=True)
class OmrTime:
    """One time signature: ``numerator`` over ``denominator``."""

    id: str
    numerator: int
    denominator: int
    staff: int | None

    @property
    def label(self) -> str:
        """The signature as written, ``"3/4"``."""
        return f"{self.numerator}/{self.denominator}"


@dataclass(frozen=True)
class OmrSlot:
    """One time slot of a stack.

    Attributes:
        id: The slot id, from 1 within its stack.
        x_offset: Its x offset from the stack's left.
        time_offset: Its time from the measure's start, in whole notes; None
            where Audiveris states none.
    """

    id: int
    x_offset: int
    time_offset: Fraction | None


@dataclass(frozen=True)
class OmrStack:
    """One measure across the whole system.

    Attributes:
        id: The stack id, from 1 within its page.
        left: Its least x, across all staves.
        right: Its greatest x.
        expected: Its length by the time signature, in whole notes; None
            where not stated.
        duration: The length of what was recognised in it, in whole notes;
            None where Audiveris states none.
        excess: How far ``duration`` exceeds ``expected``, or None.
        special: ``PICKUP``, ``FIRST_HALF``, ``SECOND_HALF``, ``CAUTIONARY``
            or ``MULTI_REST``, or None.
        repeats: The sides carrying a repeat sign (``LEFT``, ``RIGHT``).
        slots: Its time slots, in order.
    """

    id: int
    left: int
    right: int
    expected: Fraction | None
    duration: Fraction | None
    excess: Fraction | None
    special: str | None
    repeats: tuple[str, ...]
    slots: tuple[OmrSlot, ...]

    def score_id(self, offset: int) -> str:
        """The measure id Audiveris gives the stack in its score.

        The page-based id plus the page's measure id *offset*, ``X`` before
        it for the second half of a measure split by a repeat.
        """
        prefix = "X" if self.special == "SECOND_HALF" else ""
        return f"{prefix}{offset + self.id}"


@dataclass(frozen=True)
class OmrVoiceEntry:
    """One slot a chord occupies in a voice.

    Attributes:
        slot: The slot id.
        chord: The chord's inter id.
        status: ``BEGIN`` where the chord starts, ``CONTINUE`` where it
            still sounds.
    """

    slot: int
    chord: str
    status: str


@dataclass(frozen=True)
class OmrVoice:
    """One voice of a measure: its id and the slots its chords occupy."""

    id: int
    entries: tuple[OmrVoiceEntry, ...]


@dataclass(frozen=True)
class OmrMeasure:
    """One part's measure in one stack.

    Attributes:
        clefs: The ids of the clefs in it, as listed.
        keys: The ids of its key signatures.
        times: The ids of its time signatures.
        head_chords: The ids of its head chords.
        rest_chords: The ids of its rest chords.
        voices: Its voices.
    """

    clefs: tuple[str, ...]
    keys: tuple[str, ...]
    times: tuple[str, ...]
    head_chords: tuple[str, ...]
    rest_chords: tuple[str, ...]
    voices: tuple[OmrVoice, ...]


@dataclass(frozen=True)
class OmrStaff:
    """One staff of a system.

    Attributes:
        id: The staff id, unique within the sheet.
        left: Its least x.
        right: Its greatest x.
        lines: Its lines from top to bottom, each the points Audiveris
            states for it, ``(x, y)`` from left to right, exactly as written.
    """

    id: int
    left: int
    right: int
    lines: tuple[tuple[tuple[Fraction, Fraction], ...], ...]


@dataclass(frozen=True)
class OmrPart:
    """One part of a system: its staves and one measure per stack."""

    id: str
    name: str | None
    staves: tuple[OmrStaff, ...]
    measures: tuple[OmrMeasure, ...]


@dataclass(frozen=True)
class OmrSystem:
    """One system (a line of music) of a page.

    Attributes:
        id: The system id, from 1 within its page.
        indented: Whether Audiveris found it indented.
        stacks: Its stacks, in order.
        parts: Its parts, from top to bottom.
        heads: Its heads, by id.
        chords: Its head and rest chords, by id.
        clefs: Its clefs, by id.
        keys: Its key signatures, by id.
        times: Its time signatures, by id.
        slur_left_heads: Per slur with a head at its left end, that head's
            id, by slur id.
    """

    id: int
    indented: bool
    stacks: tuple[OmrStack, ...]
    parts: tuple[OmrPart, ...]
    heads: dict[str, OmrHead]
    chords: dict[str, OmrChord]
    clefs: dict[str, OmrClef]
    keys: dict[str, OmrKey]
    times: dict[str, OmrTime]
    slur_left_heads: dict[str, str]

    @property
    def staves(self) -> tuple[OmrStaff, ...]:
        """Its staves from top to bottom, over all parts."""
        return tuple(staff for part in self.parts for staff in part.staves)


@dataclass(frozen=True)
class OmrPage:
    """One page of a sheet: a run of systems with its own measure ids.

    Attributes:
        id: The page id, from 1 within its sheet.
        measure_count: The number of measures Audiveris counts on it.
        delta_measure_id: How far the page advances the measure ids, as
            ``book.xml`` states it; None where it states none.
        systems: Its systems, in order.
    """

    id: int
    measure_count: int | None
    delta_measure_id: int | None
    systems: tuple[OmrSystem, ...]


@dataclass(frozen=True)
class OmrSheet:
    """One recognised sheet: a scanned page image and what is on it.

    Attributes:
        number: The sheet's number in the book, from 1.
        width: The image's width, in pixels.
        height: Its height, in pixels.
        slope: The ``skew`` ``slope`` as written, or None.
        image: The archive member of its binarised image
            (``sheet#N/BINARY.png``), where the sheet lists it; else None.
        pages: Its pages, in order.
    """

    number: int
    width: int
    height: int
    slope: str | None
    image: str | None
    pages: tuple[OmrPage, ...]

    @property
    def systems(self) -> tuple[OmrSystem, ...]:
        """Its systems, page by page, in order."""
        return tuple(system for page in self.pages for system in page.systems)


@dataclass(frozen=True)
class OmrBook:
    """One Audiveris book.

    Attributes:
        alias: The book's ``alias``, or None.
        software_version: The Audiveris version that wrote it, or None.
        sheets: The recognised sheets, in book order.
        unrecognised: The numbers of the sheets that were not recognised.
        scores: Per score, the pages that make it, in order: ``(sheet
            number, page id)``. A book without ``<score>`` gives one score
            of every page of the recognised sheets, in book order.
    """

    alias: str | None
    software_version: str | None
    sheets: tuple[OmrSheet, ...]
    unrecognised: tuple[int, ...]
    scores: tuple[tuple[tuple[int, int], ...], ...]

    def sheet(self, number: int) -> OmrSheet:
        """The recognised sheet *number*.

        Raises:
            KeyError: If no recognised sheet has that number.
        """
        for sheet in self.sheets:
            if sheet.number == number:
                return sheet
        raise KeyError(
            f"No recognised sheet {number}. Available sheets: "
            f"{[sheet.number for sheet in self.sheets]}"
        )


# endregion


# region Attribute readers


def _attribute(element: ET.Element, name: str, where: str) -> str:
    """The attribute *name* of *element*, refusing an element without it."""
    value = element.get(name)
    if value is None:
        raise ValueError(f"{where}: <{element.tag}> has no {name!r} attribute.")
    return value


def _integer(text: str, what: str, where: str) -> int:
    """*text* as an integer, refusing anything else."""
    try:
        return int(text)
    except ValueError:
        raise ValueError(f"{where}: {what} {text!r} is no integer.") from None


def _int_attribute(element: ET.Element, name: str, where: str) -> int:
    return _integer(_attribute(element, name, where), name, where)


def _optional_int(element: ET.Element, name: str, where: str) -> int | None:
    value = element.get(name)
    return None if value is None else _integer(value, name, where)


def _rational(text: str, what: str, where: str) -> Fraction:
    """A rational as Audiveris writes it (``3/4``, ``1``), exactly."""
    try:
        return Fraction(text)
    except (ValueError, ZeroDivisionError):
        raise ValueError(f"{where}: {what} {text!r} is no rational number.") from None


def _optional_rational(element: ET.Element, name: str, where: str) -> Fraction | None:
    value = element.get(name)
    return None if value is None else _rational(value, name, where)


def _decimal(text: str, what: str, where: str) -> Fraction:
    """A decimal number as written, exactly (``"799.4"`` is ``3997/5``)."""
    try:
        return Fraction(Decimal(text))
    except (InvalidOperation, ValueError):
        raise ValueError(f"{where}: {what} {text!r} is no number.") from None


def _staff_position(text: str, where: str) -> int:
    """A staff position rounded as Audiveris rounds it (``Math.rint``: half to even)."""
    try:
        return int(Decimal(text).to_integral_value(rounding=ROUND_HALF_EVEN))
    except (InvalidOperation, ValueError):
        raise ValueError(f"{where}: pitch {text!r} is no number.") from None


def _ids(element: ET.Element | None) -> tuple[str, ...]:
    """The whitespace-separated ids an element's text lists."""
    if element is None or not element.text:
        return ()
    return tuple(element.text.split())


def _bounds(element: ET.Element, where: str) -> OmrBounds:
    bounds = element.find("bounds")
    if bounds is None:
        raise ValueError(f"{where}: <{element.tag}> has no <bounds>.")
    return OmrBounds(
        x=_int_attribute(bounds, "x", where),
        y=_int_attribute(bounds, "y", where),
        width=_int_attribute(bounds, "w", where),
        height=_int_attribute(bounds, "h", where),
    )


# endregion


# region Systems


@dataclass
class _Relations:
    """The relations of one system's sig that the records need."""

    members: dict[str, list[str]]
    accidentals: dict[str, str]
    slur_heads: dict[tuple[str, str], str]


def _relations(sig: ET.Element, where: str) -> _Relations:
    members: dict[str, list[str]] = {}
    accidentals: dict[str, str] = {}
    slur_heads: dict[tuple[str, str], str] = {}
    relations = sig.find("relations")
    for relation in () if relations is None else relations:
        kind = relation[0].tag if len(relation) else None
        if kind not in {"containment", "alter-head", "slur-head"}:
            continue
        source = _attribute(relation, "source", where)
        target = _attribute(relation, "target", where)
        if kind == "containment":
            members.setdefault(source, []).append(target)
        elif kind == "alter-head":
            # A head may hold two candidate accidentals; Audiveris takes the
            # first relation of its graph, the first in the file.
            accidentals.setdefault(target, source)
        else:
            slur_heads[(source, _attribute(relation[0], "side", where))] = target
    return _Relations(members, accidentals, slur_heads)


def _time(inter: ET.Element, where: str) -> OmrTime:
    at = f"{where}, time signature {inter.get('id')}"
    numerator, _, denominator = _attribute(inter, "time-rational", at).partition("/")
    return OmrTime(
        id=_attribute(inter, "id", where),
        numerator=_integer(numerator, "time-rational numerator", at),
        denominator=_integer(denominator or "1", "time-rational denominator", at),
        staff=_optional_int(inter, "staff", at),
    )


def _read_system(element: ET.Element, where: str) -> OmrSystem:
    """Read one ``<system>``; *where* names its sheet and page."""
    system_id = _int_attribute(element, "id", where)
    where = f"{where}, system {system_id}"
    sig = element.find("sig")
    inters = None if sig is None else sig.find("inters")
    if sig is None or inters is None:
        raise ValueError(f"{where}: no <sig> with <inters>.")
    relations = _relations(sig, where)
    by_id = {_attribute(inter, "id", where): inter for inter in inters}

    slurs: dict[str, ET.Element] = {
        id_: inter for id_, inter in by_id.items() if inter.tag == "slur"
    }
    ties_to: dict[str, tuple[str | None, str | None]] = {}
    tie_starts: set[str] = set()
    for slur_id, slur in slurs.items():
        if slur.get("tie") != "true":
            continue
        left = relations.slur_heads.get((slur_id, "LEFT"))
        if left is not None:
            tie_starts.add(left)
        right = relations.slur_heads.get((slur_id, "RIGHT"))
        if right is not None:
            ties_to[right] = (
                relations.slur_heads.get((slur_id, "LEFT")),
                slur.get("left-extension"),
            )

    heads: dict[str, OmrHead] = {}
    chords: dict[str, OmrChord] = {}
    clefs: dict[str, OmrClef] = {}
    keys: dict[str, OmrKey] = {}
    times: dict[str, OmrTime] = {}
    for id_, inter in by_id.items():
        at = f"{where}, {inter.tag} {id_}"
        if inter.tag == "head":
            alter_id = relations.accidentals.get(id_)
            alter = None if alter_id is None else by_id.get(alter_id)
            if alter_id is not None and (alter is None or alter.tag != "alter"):
                raise ValueError(f"{at}: its accidental {alter_id} is no <alter>.")
            tied_from, extension = ties_to.get(id_, (None, None))
            heads[id_] = OmrHead(
                id=id_,
                pitch=_staff_position(_attribute(inter, "pitch", at), at),
                shape=_attribute(inter, "shape", at),
                staff=_int_attribute(inter, "staff", at),
                grade=float(_attribute(inter, "grade", at)),
                bounds=_bounds(inter, at),
                accidental=None if alter is None else _attribute(alter, "shape", at),
                tied_from=tied_from,
                tie_extension=extension,
                starts_tie=id_ in tie_starts,
            )
        elif inter.tag in {"head-chord", "rest-chord"}:
            chords[id_] = OmrChord(
                id=id_,
                rest=inter.tag == "rest-chord",
                staff=_optional_int(inter, "staff", at),
                members=tuple(relations.members.get(id_, ())),
            )
        elif inter.tag == "clef":
            clefs[id_] = OmrClef(
                id=id_,
                shape=_attribute(inter, "shape", at),
                kind=inter.get("kind"),
                pitch=_staff_position(_attribute(inter, "pitch", at), at),
                staff=_int_attribute(inter, "staff", at),
                center_x=_bounds(inter, at).center_x,
            )
        elif inter.tag == "key":
            keys[id_] = OmrKey(
                id=id_,
                fifths=_int_attribute(inter, "fifths", at),
                staff=_int_attribute(inter, "staff", at),
            )
        elif inter.tag in {"time-pair", "time-whole"}:
            times[id_] = _time(inter, where)

    for chord in chords.values():
        for member in chord.members:
            if not chord.rest and member not in heads:
                raise ValueError(
                    f"{where}: head-chord {chord.id} contains {member}, which is no "
                    "head of the system."
                )

    stacks = tuple(_read_stack(stack, where) for stack in element.findall("stack"))
    parts = tuple(
        _read_part(
            part, where, stacks, chords, {"clef": clefs, "key": keys, "time": times}
        )
        for part in element.findall("part")
    )
    if not parts:
        raise ValueError(f"{where}: no <part>.")
    staves = {staff.id for part in parts for staff in part.staves}
    if not staves:
        raise ValueError(f"{where}: no <staff>.")
    for head in heads.values():
        if head.staff not in staves:
            raise ValueError(
                f"{where}: head {head.id} stands on staff {head.staff}, which is no "
                f"staff of the system (staves {sorted(staves)})."
            )
    return OmrSystem(
        id=system_id,
        indented=element.get("indented") == "true",
        stacks=stacks,
        parts=parts,
        heads=heads,
        chords=chords,
        clefs=clefs,
        keys=keys,
        times=times,
        slur_left_heads={
            slur_id: head
            for (slur_id, side), head in relations.slur_heads.items()
            if side == "LEFT"
        },
    )


def _read_stack(element: ET.Element, where: str) -> OmrStack:
    stack_id = _int_attribute(element, "id", where)
    at = f"{where}, stack {stack_id}"
    slots = tuple(
        OmrSlot(
            id=_int_attribute(slot, "id", at),
            x_offset=_int_attribute(slot, "x-offset", at),
            time_offset=_optional_rational(slot, "time-offset", at),
        )
        for slot in element.findall("slot")
    )
    return OmrStack(
        id=stack_id,
        left=_int_attribute(element, "left", at),
        right=_int_attribute(element, "right", at),
        expected=_optional_rational(element, "expected", at),
        duration=_optional_rational(element, "duration", at),
        excess=_optional_rational(element, "excess", at),
        special=element.get("special"),
        repeats=tuple((element.get("repeat") or "").split()),
        slots=slots,
    )


def _read_staff(element: ET.Element, where: str) -> OmrStaff:
    staff_id = _int_attribute(element, "id", where)
    at = f"{where}, staff {staff_id}"
    lines = []
    for line in element.findall("lines/line"):
        points = tuple(
            (
                _decimal(_attribute(p, "x", at), "x", at),
                _decimal(_attribute(p, "y", at), "y", at),
            )
            for p in line.findall("point")
        )
        if not points:
            raise ValueError(f"{at}: a staff line states no point.")
        lines.append(points)
    if not lines:
        raise ValueError(f"{at}: no staff line.")
    return OmrStaff(
        id=staff_id,
        left=_int_attribute(element, "left", at),
        right=_int_attribute(element, "right", at),
        lines=tuple(lines),
    )


def _read_part(
    element: ET.Element,
    where: str,
    stacks: tuple[OmrStack, ...],
    chords: dict[str, OmrChord],
    signs: dict[str, dict[str, OmrClef] | dict[str, OmrKey] | dict[str, OmrTime]],
) -> OmrPart:
    part_id = _attribute(element, "id", where)
    at = f"{where}, part {part_id}"
    staves = tuple(_read_staff(staff, at) for staff in element.findall("staff"))
    measures = []
    for position, measure in enumerate(element.findall("measure")):
        if position >= len(stacks):
            break
        stack = stacks[position]
        m_at = f"{at}, measure {measure.get('id', position + 1)}"
        if _optional_int(measure, "id", m_at) not in (None, stack.id):
            raise ValueError(
                f"{m_at}: the measure is the part's measure {position + 1}, whose "
                f"stack has id {stack.id}."
            )
        slot_ids = {slot.id for slot in stack.slots}
        voices = []
        for voice in measure.findall("voice"):
            v_at = f"{m_at}, voice {voice.get('id')}"
            entries = []
            for entry in voice.findall("slots/entry"):
                key, value = entry.find("key"), entry.find("value")
                if key is None or value is None or not key.text:
                    raise ValueError(f"{v_at}: a slot entry lacks its key or value.")
                slot = _integer(key.text.strip(), "slot", v_at)
                chord = _attribute(value, "chord", v_at)
                if slot not in slot_ids:
                    raise ValueError(
                        f"{v_at}: slot {slot} is no slot of stack {stack.id}."
                    )
                if chord not in chords:
                    raise ValueError(
                        f"{v_at}: chord {chord} is no chord of the system."
                    )
                entries.append(
                    OmrVoiceEntry(
                        slot=slot, chord=chord, status=_attribute(value, "status", v_at)
                    )
                )
            voices.append(
                OmrVoice(id=_int_attribute(voice, "id", v_at), entries=tuple(entries))
            )
        listed = {
            kind: _ids(measure.find(f"{kind}s")) for kind in ("clef", "key", "time")
        }
        for kind, ids in listed.items():
            for id_ in ids:
                if id_ not in signs[kind]:
                    raise ValueError(
                        f"{m_at}: {kind} {id_} is no {kind} of the system."
                    )
        head_chords = _ids(measure.find("head-chords"))
        rest_chords = _ids(measure.find("rest-chords"))
        for id_ in (*head_chords, *rest_chords):
            if id_ not in chords:
                raise ValueError(f"{m_at}: chord {id_} is no chord of the system.")
        measures.append(
            OmrMeasure(
                clefs=listed["clef"],
                keys=listed["key"],
                times=listed["time"],
                head_chords=head_chords,
                rest_chords=rest_chords,
                voices=tuple(voices),
            )
        )
    if len(measures) != len(stacks) or len(element.findall("measure")) != len(stacks):
        raise ValueError(
            f"{at}: {len(element.findall('measure'))} measure(s) for {len(stacks)} "
            "stack(s); a part holds one measure per stack."
        )
    return OmrPart(
        id=part_id, name=element.get("name"), staves=staves, measures=tuple(measures)
    )


# endregion


# region Book


def _parse(archive: zipfile.ZipFile, member: str, where: str) -> ET.Element:
    try:
        with archive.open(member) as handle:
            return ET.parse(handle).getroot()
    except KeyError:
        raise ValueError(f"{where}: the book holds no {member!r}.") from None
    except ET.ParseError as error:
        raise ValueError(f"{where}: {member!r} is no XML ({error}).") from None


def _sheet_image(root: ET.Element, number: int) -> str | None:
    for entry in root.findall("picture/images/entry"):
        key, value = entry.find("key"), entry.find("value")
        if key is not None and key.text == "BINARY" and value is not None:
            path = value.get("path")
            if path:
                return f"sheet#{number}/{path}"
    return None


def _read_sheet(
    archive: zipfile.ZipFile, number: int, deltas: dict[int, int | None], name: str
) -> OmrSheet:
    where = f"Audiveris sheet {number}"
    root = _parse(archive, sheet_member(number), f"{name}, sheet {number}")
    picture = root.find("picture")
    if picture is None:
        raise ValueError(f"{where}: no <picture>.")
    pages = []
    for page in root.findall("page"):
        page_id = _int_attribute(page, "id", where)
        at = f"{where}, page {page_id}" if len(root.findall("page")) > 1 else where
        pages.append(
            OmrPage(
                id=page_id,
                measure_count=_optional_int(page, "measure-count", at),
                delta_measure_id=deltas.get(page_id),
                systems=tuple(
                    _read_system(system, at) for system in page.findall("system")
                ),
            )
        )
    if not pages:
        raise ValueError(f"{where}: book.xml lists a page the sheet does not hold.")
    skew = root.find("skew")
    return OmrSheet(
        number=number,
        width=_int_attribute(picture, "width", where),
        height=_int_attribute(picture, "height", where),
        slope=None if skew is None else skew.get("slope"),
        image=_sheet_image(root, number),
        pages=tuple(pages),
    )


def read_book(source: Source) -> OmrBook:
    """Read the Audiveris book (``.omr``) at *source*, in place.

    Args:
        source: The ``.omr`` file: a path, or a member of a ZIP archive.

    Returns:
        The book: its recognised sheets parsed, the others listed.

    Raises:
        FileNotFoundError: If the file does not exist.
        ValueError: If the file is no ZIP archive, holds no ``book.xml`` or
            no ``sheet#N.xml`` of a recognised sheet, or a member is
            malformed: an element lacks an attribute read, a number is
            malformed, a measure, voice or chord names an id its system
            does not hold, a part does not hold one measure per stack. The
            message names the sheet, the system and the id.
    """
    name = describe_source(source)
    with source.open("rb") as handle:
        try:
            archive = zipfile.ZipFile(handle)
        except zipfile.BadZipFile:
            raise ValueError(
                f"{name} is no Audiveris book: not a ZIP archive."
            ) from None
        with archive:
            book = _parse(archive, BOOK_MEMBER, name)
            if book.tag != "book":
                raise ValueError(f"{name}: book.xml holds <{book.tag}>, not <book>.")
            sheets = []
            unrecognised = []
            for sheet in book.findall("sheet"):
                number = _int_attribute(sheet, "number", f"{name}, book.xml")
                listed = sheet.findall("page")
                if sheet.get("invalid") == "true" or not listed:
                    unrecognised.append(number)
                    continue
                deltas = {
                    _int_attribute(
                        page, "id", f"Audiveris sheet {number}"
                    ): _optional_int(
                        page, "delta-measure-id", f"Audiveris sheet {number}"
                    )
                    for page in listed
                }
                sheets.append(_read_sheet(archive, number, deltas, name))
    recognised = {(sheet.number, page.id) for sheet in sheets for page in sheet.pages}
    scores = []
    for score in book.findall("score"):
        pages = []
        for page in score.findall("page"):
            at = f"{name}, book.xml score"
            ref = (
                _int_attribute(page, "sheet-number", at),
                _int_attribute(page, "sheet-page-id", at),
            )
            if ref not in recognised:
                raise ValueError(
                    f"{at}: page {ref[1]} of sheet {ref[0]} is no page of a recognised sheet."
                )
            pages.append(ref)
        scores.append(tuple(pages))
    if not scores:
        scores = [
            tuple((sheet.number, page.id) for sheet in sheets for page in sheet.pages)
        ]
    return OmrBook(
        alias=book.get("alias"),
        software_version=book.get("software-version"),
        sheets=tuple(sheets),
        unrecognised=tuple(unrecognised),
        scores=tuple(scores),
    )


# endregion
