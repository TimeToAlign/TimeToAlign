"""The skeleton of an edition: its parts, pages, accolades and measures.

The skeleton is the logical structure of one page layout, independent of
any scan of it: one timeline in the unit ``ordinals``, a nested segment
line whose root is the edition, whose segments are its parts (files or
volumes) when it has any, else its pages directly; a page's segments are
its accolades, an accolade's its measures. Every page has length 1, each of
its n accolades 1/n, each of an accolade's m measures 1/(n·m), so adding an
accolade or a measure never moves anything above it: page 83, accolade 3,
measure 13 (the third of its accolade's six) of an edition beginning at
page 1 lies at 82 + 2/6 + 2/36. Works and movements are regions of the
root, named by the user's piece identifiers.

A person describes a skeleton in a table, a compressed measure map extended
by page, accolade and piece: :class:`SkeletonTable`.

The table
---------

Columns, every one optional and in any order: ``part``, ``page``, ``acc``,
``piece``, ``mn``, ``volta``, ``ts``, ``act_dur``, ``flow``. A cell arrives
as a string (from a file) or a typed value; an empty string, a string of
blanks and None are not written. A column counts as present when at least
one row writes it.

- ``part``: the part a row begins, written on its first row; each part once.
  A table with parts names one on its first row.
- ``page``: the printed page number: Arabic (``83``), Roman in either case
  (``XII``, ``xii``), or either in brackets (``[125]``), a number the page
  does not print (inferred; its label is ``125``). Page numbers continue
  across parts: a part's row without ``page`` begins at the next page, and
  one writing a later page of the same numeral system implies the pages
  between. A part's row writing an earlier or equal page, or a page of
  another numeral system (Arabic, upper or lower case Roman), restarts the
  numbering, so that front matter ``i`` … ``xii`` written as a part of its
  own may be followed by ``1``; inside a part the numeral system does not
  change. An implied page continues the numeral system and case of the
  page before it and is printed: brackets are never implied.
- ``acc``: the accolade, an integer from 1; ``0`` states a page without
  accolades (the row holds no measure then).
- ``piece``: any identifier, kept verbatim; each piece once.
- ``mn``: the measure number, an integer from 0, also spelled ``16a`` or
  ``16.1``; the suffix is accepted and ignored, the meaning of a repeated
  number coming from ``volta``.
- ``volta``: the ending a measure lies in, an integer from 1.
- ``ts``: a time signature ``n/d``; its nominal length is 4·n/d quarters.
- ``act_dur``: the measure's actual length in quarters, exact: an integer,
  a ratio ``3/2`` or a decimal ``1.5`` (an exact decimal, never a float).
- ``flow``: comma-separated words, case-insensitive. At the start of the
  measure ``|:``, ``segno``, ``coda``; at its end ``:|``, ``fine``, ``DC``,
  ``DC-fine``, ``DC-coda``, ``DS``, ``DS-fine``, ``DS-coda``, ``to-coda``,
  ``||``, ``|]``. Every word but the four barline signs takes an appended
  number (``segno2``, ``DS-fine2``): the words of one number in one piece
  belong together (a D.S. goes to the segno of its number, a Fine ends after
  the D.C. or D.S. al Fine of its number, a To Coda goes to the coda of its
  number after the D.C. or D.S. al Coda of its number), each word at most
  once per number. No number is number 1.

The finest column present decides what a row is: ``part`` and ``page``
only, a page; ``acc`` present, an accolade; any of ``mn``, ``volta``,
``ts``, ``act_dur``, ``flow`` present, a measure. ``piece`` never changes
it.

Expansion
---------

Rows are in reading order, numbered from 1 as given. A table in which every
row writes ``page`` (and ``acc``, at accolade level or finer) is keyed: it
is sorted by part (in order of first appearance; a row's part is the last
one named before it as given), page number and accolade, stably, before it
is expanded. A table neither in reading order nor keyed is refused, naming the
first row out of order.

1. An unwritten item is the default successor of the one before it: same
   part, page, accolade, piece and time signature; measure number + 1;
   actual length = nominal length; no repeat sign, no ending. At page level
   an unwritten page is the next page; at accolade level an unwritten
   accolade lies between two written ones of its page (a page row means
   accolade 1).
2. A written row states only what differs. A row without ``mn`` is the
   measure right after the row before it: number + 1, 1 at the start of a
   piece (and of the table), and for the first measure of an ending after
   the one before it, the number of the first measure of the first ending.
   A row whose ``mn`` lies beyond that implies the measures between, in the
   accolade of the measure before them.
3. The last accolade written on a page is its last accolade. Accolades
   before the first written one of a page, and between written ones, are
   implied: at accolade level as ordinary accolades, at measure level as
   accolades without measures.
4. A page implied between two written pages is, at accolade level or finer,
   a page without accolades, and a ``UserWarning`` names it; at page level
   it is an ordinary page.
5. A piece runs from the item naming it to the item before the next one
   naming a piece, or to the end. Items before the first piece belong to
   none.
6. Endings: the first measure of a later ending gives the last measure of
   the ending before it an implicit ``:|``. Measures of one piece sharing
   one number and one ``volta``, one right after the other, are the parts
   of a split bar.

Labels: a measure's is its number, the ending's letter (``a`` for ending 1,
``b`` for 2, …, ``z``, then ``aa``) and, for the parts of a split bar,
``.k`` (``9.1``, ``9.2``; ``8a``, ``8b``; a split bar in an ending
``8a.1``).

Flow words are canonical: lower case, the numbers renumbered per piece so
that each group of words belonging together takes, in the order of its first
word, the lowest number no earlier group of shared kind or bound to it
holds, and sorted in the order of the vocabulary above (start words first).

The full row
------------

:meth:`SkeletonTable.expand_rows` returns one dict per item at the table's
level, in reading order:

- every level: ``part`` (str or None), ``page`` (the label, str),
  ``page_inferred`` (bool), ``acc`` (int; ``0`` for a page without
  accolades; None at page level) and ``piece`` (str or None);
- measure level, in addition: ``mn`` (int), ``label`` (str), ``volta``
  (int or None), ``ts`` (str or None), ``nominal`` (Fraction or None),
  ``act_dur`` (Fraction or None) and ``flow`` (tuple of canonical words, the
  implicit ``:|`` included). A page without accolades and an accolade
  without measures are one row each, with ``mn``, ``label``, ``volta``,
  ``ts``, ``nominal`` and ``act_dur`` None and ``flow`` empty.

The compressed form
-------------------

:meth:`SkeletonTable.to_rows` writes only the rows that cannot be predicted
and on each only the cells that are not predicted:

- page level: a row for the first page, each page beginning a part or a
  piece, each page whose number does not continue the one before (a new
  numeral system, a part restarting it) and the page before it, each
  inferred page and the last page; every row writes ``page``.
- accolade level: a row for each page without accolades (``acc 0``), the
  first and the last accolade of every page and each accolade where a
  piece begins; the first row of a page writes ``page``; every row writes
  ``acc``.
- measure level: a row for each page without accolades, the first measure
  of every accolade, the first and last measure of every piece (and of the
  measures before the first piece), and every measure that is no default
  successor (a split part, an ending, a new time signature, an actual
  length other than the nominal, a flow word other than the implicit
  ``:|``, a number other than the predicted one). The first row of a page
  writes ``page``, a row beginning an accolade ``acc``, the first measure of
  a piece ``ts``, as does every change of time signature. ``mn`` is written
  unless the row directly follows the measure written before it with the
  predicted number and begins neither an accolade nor a piece.
- every level: ``part`` and ``piece`` where they begin; ``page`` in its
  written form (``[125]`` for an inferred page).

Values are typed: ``page``, ``part``, ``piece``, ``ts`` and ``flow`` strings
(``flow`` the canonical words joined by ``,``), ``acc``, ``mn`` and ``volta``
integers, ``act_dur`` a Fraction.

The timeline
------------

:meth:`SkeletonTable.create_timeline` builds the skeleton (unit
``ordinals``, number type fraction). IDs: the root's is the table's
:attr:`~SkeletonTable.timeline_id`, fixed when the table is built; a
part's ``<root>_<k>`` (the
k-th part, from 1), a page's ``<parent>_p<label>``, an accolade's
``<page>_a<n>``, a measure's ``<accolade>_m<k>`` (its position in the
accolade, from 1). Names: a part's is its value, a page's ``p. <label>``,
an accolade's ``acc. <n>``, a measure's ``m. <label>``. An inferred page
carries ``meta`` ``{"page_number": "inferred"}``. Pieces are regions of the
root named by their identifiers. The regions' and flow-control elements'
IDs are minted, in that order, from a fresh ``IdMinter`` seeded by the
root's ID and the full rows: every build of a table gives the same IDs,
whatever was built before it (:meth:`SkeletonTable.create_measure_maps`
included), and tables of other content or root never share one.

Flow control lies on the root, written through
:class:`~timetoalign.timelines.flow.measures.FlowControlDraft` (the D.C.,
D.S., Fine and To Coda as a score loader writes them):

- ``|:``, ``:|`` and ``volta`` as a measure map's ``start_repeat``,
  ``end_repeat`` and ``volta`` (:func:`~timetoalign.timelines.flow.measures.
  flow_control_from_measures`), read piece by piece: a repeat end without a
  repeat start before it in its piece goes back to the piece's start;
- a :class:`~timetoalign.timelines.flowcontrol.SectionBreak` at the start of
  every piece but one beginning the edition, so that a destination without
  place and a flow ended by a Fine begin at the piece;
- ``segno`` and ``coda``: a ``JumpTarget`` at the measure's start;
- ``DC``, ``DC-fine``, ``DC-coda``: a destination ``{to: <the piece's
  region>, repeat_count: 1, reset: false}`` (without place outside a
  piece); ``DS``, ``DS-fine``, ``DS-coda`` likewise ``to`` their segno;
- ``fine``: a ``Break`` at the measure's end, ``ends`` after the D.C. or
  D.S. al Fine of its number where there is one, else from its second
  arrival on (``ends: {passes: {from: 2}}``);
- ``to-coda``: a destination ``{to: <its coda>, after: <its D.C. or D.S. al
  Coda>}``; one lying on the barline of that leap is refused, since the two
  cannot be told apart;
- ``||``, ``|]``: a ``Barline`` (``double_barline``, ``final_barline``).

Endings are thus flow control too (a Jump before the brackets, a
``JumpTarget`` and a ``Break`` at the start of every later one).
"""

from __future__ import annotations

import os
import re
import sys
import warnings
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from fractions import Fraction
from types import MappingProxyType
from typing import TYPE_CHECKING, Any, Generic, Literal, TypeVar

from timetoalign.core import Coordinate, NumberType, TimeUnit
from timetoalign.core.enums import FlowManifestation
from timetoalign.core.ids import (
    REGION_PREFIX,
    IdMinter,
    content_minter,
    seed_from,
    timeline_id_prefix,
)
from timetoalign.core.time import number_to_json

from .flow.engine import _letters, play
from .flow.measures import FlowControlDraft, measure_keys_from_flow_control
from .flowcontrol import (
    Barline,
    Break,
    DestinationReference,
    FlowControlElement,
    Jump,
    JumpTarget,
    SectionBreak,
)
from .regions import Region
from .structure import MeasureMap
from .types import ContinuousLogicalTimeline, SegmentLine, SegmentLineMixin

if TYPE_CHECKING:
    from .base import Timeline

__all__ = ["SkeletonLevel", "SkeletonTable"]

SkeletonLevel = Literal["page", "accolade", "measure"]
"""What one row of a skeleton table is."""

COLUMNS: tuple[str, ...] = (
    "part",
    "page",
    "acc",
    "piece",
    "mn",
    "volta",
    "ts",
    "act_dur",
    "flow",
)
"""The columns of a skeleton table, in their written order."""

_MEASURE_COLUMNS = ("mn", "volta", "ts", "act_dur", "flow")
_UNIT = TimeUnit.ordinals
_INFERRED_META = {"page_number": "inferred"}

_PACKAGE = os.path.dirname(os.path.dirname(__file__)) + os.sep


def _warn(message: str) -> None:
    """Warn with a ``UserWarning`` at the first frame outside this package.

    The frame is the caller's whichever way the call came in: a table built
    directly, or through a loader's door.
    """
    frame = sys._getframe(0)
    level = 1
    while frame.f_back is not None and frame.f_code.co_filename.startswith(_PACKAGE):
        frame = frame.f_back
        level += 1
    warnings.warn(message, UserWarning, stacklevel=level)


# region Flow words

_START_WORDS = ("|:", "segno", "coda")
_END_WORDS = (
    ":|",
    "fine",
    "dc",
    "dc-fine",
    "dc-coda",
    "ds",
    "ds-fine",
    "ds-coda",
    "to-coda",
    "||",
    "|]",
)
_VOCABULARY = _START_WORDS + _END_WORDS
_UNNUMBERED = frozenset({"|:", ":|", "||", "|]"})
_LEAPS = frozenset({"dc", "dc-fine", "dc-coda", "ds", "ds-fine", "ds-coda"})
_TO_SEGNO = frozenset({"ds", "ds-fine", "ds-coda"})
_TO_FINE = frozenset({"dc-fine", "ds-fine"})
_TO_CODA = frozenset({"dc-coda", "ds-coda"})
_LEAP_MANIFESTATIONS = {
    "dc": FlowManifestation.da_capo,
    "dc-fine": FlowManifestation.da_capo_al_fine,
    "dc-coda": FlowManifestation.da_capo_al_coda,
    "ds": FlowManifestation.dal_segno,
    "ds-fine": FlowManifestation.dal_segno_al_fine,
    "ds-coda": FlowManifestation.dal_segno_al_coda,
}
_LEAP_WORDS = {value: key for key, value in _LEAP_MANIFESTATIONS.items()}
_WORD_PATTERN = re.compile(r"^(.*?)(\d*)$")
_WORD_LIST = (
    "|:, segno, coda, :|, fine, DC, DC-fine, DC-coda, DS, DS-fine, DS-coda, "
    "to-coda, ||, |]"
)

_Word = tuple[str, int]
"""A flow word: its base and its number (1 for none)."""

_Key = TypeVar("_Key", int, str)


def _kind(base: str) -> str | None:
    """The kind of a numbered word, of which a number holds one at most.

    A plain D.C. or D.S. has none: nothing names it, and several D.S. may go
    to one segno.
    """
    if base in _TO_FINE:
        return "fine-leap"
    if base in _TO_CODA:
        return "coda-leap"
    return None if base in ("dc", "ds") else base


_BONDS = frozenset(
    frozenset({left, right})
    for left, rights in (
        ("segno", _TO_SEGNO),
        ("fine", _TO_FINE),
        ("to-coda", _TO_CODA | {"coda"}),
    )
    for right in rights
)


def _bound(first: str, second: str) -> bool:
    """Whether two words of one number belong together."""
    return frozenset({first, second}) in _BONDS


def _word_text(word: _Word) -> str:
    base, number = word
    return base if number == 1 or base in _UNNUMBERED else f"{base}{number}"


def _parse_flow(text: str, row: int) -> tuple[_Word, ...]:
    """Read a ``flow`` cell into its words.

    Raises:
        ValueError: If a word is no flow word, or a barline sign carries a
            number.
    """
    words: list[_Word] = []
    for part in text.split(","):
        written = part.strip()
        if not written:
            continue
        match = _WORD_PATTERN.match(written.lower())
        assert match is not None
        base, digits = match.group(1), match.group(2)
        if base not in _VOCABULARY:
            raise ValueError(
                f"Skeleton table row {row}, column flow: {written!r} is no flow "
                f"word; the words are {_WORD_LIST}, those but the barline signs "
                "with an appended number to pair several (segno2, DS2)"
            )
        if digits and base in _UNNUMBERED:
            raise ValueError(
                f"Skeleton table row {row}, column flow: {written!r}: the sign "
                f"{base!r} takes no number"
            )
        number = int(digits) if digits else 1
        if number < 1:
            raise ValueError(
                f"Skeleton table row {row}, column flow: {written!r}: words are "
                "numbered from 1"
            )
        if (base, number) not in words:
            words.append((base, number))
    return tuple(words)


def _word_order(word: _Word) -> tuple[int, int]:
    return (_VOCABULARY.index(word[0]), word[1])


# endregion

# region Cells


_ROMAN_PATTERN = re.compile(r"^M{0,3}(CM|CD|D?C{0,3})(XC|XL|L?X{0,3})(IX|IV|V?I{0,3})$")
_ROMAN_VALUES = (
    (1000, "M"),
    (900, "CM"),
    (500, "D"),
    (400, "CD"),
    (100, "C"),
    (90, "XC"),
    (50, "L"),
    (40, "XL"),
    (10, "X"),
    (9, "IX"),
    (5, "V"),
    (4, "IV"),
    (1, "I"),
)
_MN_PATTERN = re.compile(r"^(\d+)(?:[a-z]+|\.\d+)?$", re.IGNORECASE)
_TS_PATTERN = re.compile(r"^(\d+)/(\d+)$")
_INTEGER_PATTERN = re.compile(r"^\d+$")

_System = Literal["arabic", "upper", "lower"]


def _roman(value: int, system: _System) -> str:
    text = ""
    for amount, letters in _ROMAN_VALUES:
        while value >= amount:
            text += letters
            value -= amount
    return text.lower() if system == "lower" else text


def _roman_value(text: str) -> int:
    upper = text.upper()
    value, position = 0, 0
    for amount, letters in _ROMAN_VALUES:
        while upper.startswith(letters, position):
            value += amount
            position += len(letters)
    return value


@dataclass(frozen=True)
class _PageNumber:
    """A page number: its value, its numeral system and whether it is inferred."""

    value: int
    system: _System
    inferred: bool = False

    @property
    def label(self) -> str:
        return (
            str(self.value)
            if self.system == "arabic"
            else _roman(self.value, self.system)
        )

    @property
    def written(self) -> str:
        return f"[{self.label}]" if self.inferred else self.label

    def following(self) -> _PageNumber:
        return _PageNumber(self.value + 1, self.system)


def _page_number(text: str) -> _PageNumber | None:
    """Read a page label or its written form; None if it is neither."""
    inferred = text.startswith("[") and text.endswith("]")
    inner = text[1:-1].strip() if inferred else text
    if _INTEGER_PATTERN.match(inner):
        return _PageNumber(int(inner), "arabic", inferred)
    if (
        inner
        and _ROMAN_PATTERN.match(inner.upper())
        and (inner.isupper() or inner.islower())
    ):
        system: _System = "upper" if inner.isupper() else "lower"
        return _PageNumber(_roman_value(inner), system, inferred)
    return None


@dataclass(frozen=True)
class _Cells:
    """What one row writes, read."""

    row: int
    part: str | None = None
    page: _PageNumber | None = None
    acc: int | None = None
    piece: str | None = None
    mn: int | None = None
    volta: int | None = None
    ts: str | None = None
    act_dur: Fraction | None = None
    flow: tuple[_Word, ...] | None = None

    def writes(self, column: str) -> bool:
        return getattr(self, column) is not None


def _blank(value: object) -> bool:
    return value is None or (isinstance(value, str) and not value.strip())


def _refuse(row: int, column: str, value: object, expected: str) -> ValueError:
    return ValueError(
        f"Skeleton table row {row}, column {column}: {value!r} is not {expected}"
    )


def _text(value: object, row: int, column: str) -> str:
    if isinstance(value, str):
        return value
    if isinstance(value, int) and not isinstance(value, bool):
        return str(value)
    raise _refuse(row, column, value, "a string")


def _integer(value: object, row: int, column: str, minimum: int) -> int:
    if isinstance(value, bool):
        raise _refuse(row, column, value, f"an integer from {minimum}")
    if isinstance(value, int):
        number = value
    elif isinstance(value, str) and _INTEGER_PATTERN.match(value.strip()):
        number = int(value.strip())
    else:
        raise _refuse(row, column, value, f"an integer from {minimum}")
    if number < minimum:
        raise _refuse(row, column, value, f"an integer from {minimum}")
    return number


def _read_cells(row: Mapping[str, Any], index: int) -> _Cells:
    """Read the cells of one row.

    Raises:
        ValueError: If a key is no column, or a cell is malformed.
    """
    unknown = [key for key in row if key not in COLUMNS]
    if unknown:
        raise ValueError(
            f"Skeleton table row {index}: {unknown[0]!r} is no column of a skeleton "
            f"table. Available columns: {list(COLUMNS)}"
        )
    read: dict[str, Any] = {}
    for column in COLUMNS:
        value = row.get(column)
        if _blank(value):
            continue
        if column in ("part", "piece"):
            read[column] = _text(value, index, column)
        elif column == "page":
            if isinstance(value, int) and not isinstance(value, bool) and value >= 0:
                read[column] = _PageNumber(value, "arabic")
                continue
            page = _page_number(value.strip()) if isinstance(value, str) else None
            if page is None:
                raise _refuse(
                    index,
                    column,
                    value,
                    "a page number (Arabic or Roman, optionally in brackets)",
                )
            read[column] = page
        elif column == "acc":
            read[column] = _integer(value, index, column, 0)
        elif column == "mn":
            if isinstance(value, str) and (match := _MN_PATTERN.match(value.strip())):
                read[column] = int(match.group(1))
            else:
                read[column] = _integer(value, index, column, 0)
        elif column == "volta":
            read[column] = _integer(value, index, column, 1)
        elif column == "ts":
            text = _text(value, index, column).strip()
            match = _TS_PATTERN.match(text)
            if match is None or int(match.group(1)) < 1 or int(match.group(2)) < 1:
                raise _refuse(index, column, value, "a time signature n/d")
            read[column] = text
        elif column == "act_dur":
            read[column] = _quarters(value, index)
        else:
            read[column] = _parse_flow(_text(value, index, column), index)
    return _Cells(row=index, **read)


def _quarters(value: object, row: int) -> Fraction:
    expected = "a positive exact number of quarters (1, 3/2, 1.5)"
    if isinstance(value, bool) or isinstance(value, float):
        raise _refuse(row, "act_dur", value, expected)
    try:
        if isinstance(value, str):
            number = Fraction(value.strip())
        elif isinstance(value, (int, Fraction)):
            number = Fraction(value)
        else:
            raise _refuse(row, "act_dur", value, expected)
    except (ValueError, ZeroDivisionError):
        raise _refuse(row, "act_dur", value, expected) from None
    if number <= 0:
        raise _refuse(row, "act_dur", value, expected)
    return number


def _nominal(signature: str | None) -> Fraction | None:
    if signature is None:
        return None
    numerator, denominator = signature.split("/")
    return Fraction(4 * int(numerator), int(denominator))


def _letters_value(text: str) -> int:
    value = 0
    for character in text:
        value = value * 26 + ord(character) - ord("a") + 1
    return value


_LABEL_PATTERN = re.compile(r"^(\d+)([a-z]*)(?:\.(\d+))?$")


def _read_label(label: str) -> tuple[int, int | None]:
    """Read a measure label back into its number and ending.

    Raises:
        ValueError: If the label is not one the table writes.
    """
    match = _LABEL_PATTERN.match(label)
    if match is None:
        raise ValueError(f"{label!r} is no measure label of a skeleton table")
    letters = match.group(2)
    return int(match.group(1)), (_letters_value(letters) if letters else None)


# endregion

# region Expansion


def _level_of(columns: set[str]) -> SkeletonLevel:
    if columns & set(_MEASURE_COLUMNS):
        return "measure"
    if "acc" in columns:
        return "accolade"
    return "page"


def _out_of_order(row: int, what: str, level: SkeletonLevel) -> ValueError:
    keys = "page" if level == "page" else "page and acc"
    return ValueError(
        f"Skeleton table row {row} is out of reading order: {what}. A table not in "
        f"reading order writes {keys} on every row and is then sorted"
    )


def _sorted_keyed(cells: list[_Cells]) -> list[_Cells]:
    """Sort a keyed table by part, page and accolade, stably."""
    parts: dict[str | None, int] = {}
    keys: list[tuple[int, int, int]] = []
    part: str | None = None
    for cell in cells:
        if cell.part is not None:
            part = cell.part
        parts.setdefault(part, len(parts))
        assert cell.page is not None
        keys.append((parts[part], cell.page.value, cell.acc or 0))
    order = sorted(range(len(cells)), key=lambda index: keys[index])
    return [cells[index] for index in order]


class _Expander:
    """Expand a table's rows, one at a time, into its items."""

    def __init__(self, level: SkeletonLevel) -> None:
        self.level: SkeletonLevel = level
        self.items: list[dict[str, Any]] = []
        self.part: str | None = None
        self.parts: set[str] = set()
        self.page: _PageNumber | None = None
        self.acc: int | None = None
        self.piece: str | None = None
        self.pieces: set[str] = set()
        self.ts: str | None = None
        self.previous: int | None = None  # index of the last measure

    # -- items --------------------------------------------------------------

    def _item(self, *, acc: int | None, row: int | None) -> dict[str, Any]:
        assert self.page is not None
        item: dict[str, Any] = {
            "part": self.part,
            "page": self.page.label,
            "page_inferred": self.page.inferred,
            "acc": acc,
            "piece": self.piece,
        }
        if self.level == "measure":
            item.update(
                mn=None,
                label=None,
                volta=None,
                ts=None,
                nominal=None,
                act_dur=None,
                flow=[],
            )
        item["_row"] = row
        return item

    def _measure(self, base: Mapping[str, Any], **values: Any) -> dict[str, Any]:
        measure = dict(base)
        measure.update(values)
        measure["flow"] = list(values.get("flow", []))
        return measure

    def _empty_page(self, page: _PageNumber, row: int | None) -> None:
        self.page = page
        self.items.append(self._item(acc=0, row=row))

    # -- reading ------------------------------------------------------------

    def _ending_start(self, volta: int | None, previous: Mapping[str, Any]) -> bool:
        return (
            volta is not None
            and volta > 1
            and previous["volta"] is not None
            and previous["volta"] < volta
        )

    def _first_of_endings(self, volta: int) -> int:
        """The number of the first measure of the endings before *volta*."""
        assert self.previous is not None
        first = self.items[self.previous]
        for index in range(self.previous, -1, -1):
            item = self.items[index]
            if item["mn"] is None:
                continue
            if item["piece"] != first["piece"] or item["volta"] is None:
                break
            if item["volta"] >= volta:
                break
            first = item
        return first["mn"]

    def add(self, cells: _Cells) -> None:
        level = self.level
        k = cells.row
        if cells.part is not None:
            if cells.part in self.parts:
                raise ValueError(
                    f"Skeleton table row {k}, column part: part {cells.part!r} is "
                    "written twice; a part is written once, on its first row"
                )
            self.parts.add(cells.part)
        if cells.piece is not None and cells.piece in self.pieces:
            raise ValueError(
                f"Skeleton table row {k}, column piece: piece {cells.piece!r} is "
                "written twice; a piece is written once, on its first item"
            )
        measure_row = level == "measure" and cells.acc != 0
        previous = self.items[self.previous] if self.previous is not None else None
        same_group = measure_row and previous is not None and cells.piece is None
        ending_start = same_group and self._ending_start(cells.volta, previous or {})
        if same_group and cells.mn is not None:
            assert previous is not None
            self._fill_measures(cells, previous, ending_start)

        new_page = self._next_page(cells)
        if cells.part is not None:
            self.part = cells.part
        if level == "page":
            assert new_page is not None
            self.page = new_page
            self._begin_piece(cells)
            self.items.append(self._item(acc=None, row=k))
            return
        if cells.acc == 0:
            if new_page is None:
                if self.acc == 0:
                    raise _out_of_order(
                        k,
                        f"page {self.page.label if self.page else ''} is written twice",
                        level,
                    )
                raise ValueError(
                    f"Skeleton table row {k}, column acc: acc 0 states a page without "
                    f"accolades, but page {self.page.label if self.page else ''} has "
                    "accolades"
                )
            written = [c for c in _MEASURE_COLUMNS if cells.writes(c)]
            if written:
                raise ValueError(
                    f"Skeleton table row {k}: a page without accolades (acc 0) holds "
                    f"no measure, but the row writes {written[0]}"
                )
            self._begin_piece(cells)
            self._empty_page(new_page, k)
            self.acc = 0
            return
        accolade = self._next_accolade(cells, new_page)
        self._begin_piece(cells)
        if level == "accolade":
            self.items.append(self._item(acc=accolade, row=k))
            return
        self._add_measure(cells, previous if same_group else None, ending_start)

    def _fill_measures(
        self, cells: _Cells, previous: Mapping[str, Any], ending_start: bool
    ) -> None:
        """Insert the measures a written number implies after the measure before it."""
        assert cells.mn is not None and self.previous is not None
        k = cells.row
        if cells.mn < previous["mn"] and not ending_start:
            raise _out_of_order(
                k,
                f"measure {cells.mn} follows measure {previous['label']} of piece "
                f"{previous['piece']!r}",
                self.level,
            )
        if (
            cells.mn == previous["mn"]
            and cells.volta != previous["volta"]
            and not ending_start
        ):
            raise _out_of_order(
                k,
                f"measure {cells.mn} in ending {cells.volta} follows measure "
                f"{previous['mn']} in ending {previous['volta']}",
                self.level,
            )
        missing = range(previous["mn"] + 1, cells.mn)
        implied = [
            self._measure(
                previous,
                mn=number,
                volta=None,
                act_dur=previous["nominal"],
                flow=[],
                _row=None,
            )
            for number in missing
        ]
        position = self.previous + 1
        self.items[position:position] = implied
        self.previous += len(implied)

    def _next_page(self, cells: _Cells) -> _PageNumber | None:
        """Return the page the row begins, None if it stays on the page; add implied pages."""
        level = self.level
        current = self.page
        page = cells.page
        if page is not None:
            if current is None:
                return page
            if cells.part is not None and (
                page.system != current.system or page.value <= current.value
            ):
                return page
            if page.system != current.system:
                raise ValueError(
                    f"Skeleton table row {cells.row}, column page: page "
                    f"{page.written} follows page {current.written} in another "
                    "numeral system; write the new numbering as a part of its own"
                )
            if page.value < current.value:
                raise _out_of_order(
                    cells.row, f"page {page.label} follows page {current.label}", level
                )
            if page.value == current.value:
                if level == "page":
                    raise _out_of_order(
                        cells.row, f"page {page.label} is written twice", level
                    )
                return None
            for value in range(current.value + 1, page.value):
                implied = _PageNumber(value, current.system)
                if level == "page":
                    self.page = implied
                    self.items.append(self._item(acc=None, row=None))
                    continue
                _warn(
                    f"Page {implied.label} is not written: it lies between pages "
                    f"{current.label} and {page.label}, and is expanded as a page "
                    "without accolades"
                )
                self._empty_page(implied, None)
                self.acc = 0
            return page
        if current is None:
            return _PageNumber(1, "arabic")
        if cells.part is not None or level == "page":
            return current.following()
        return None

    def _next_accolade(self, cells: _Cells, new_page: _PageNumber | None) -> int:
        """Return the accolade the row lies in; add the accolades it implies."""
        level = self.level
        k = cells.row
        if new_page is not None:
            self.page = new_page
            accolade = cells.acc or 1
            start = 1
        else:
            assert self.page is not None and self.acc is not None
            if self.acc == 0:
                raise ValueError(
                    f"Skeleton table row {k}: page {self.page.label} is a page without "
                    "accolades (acc 0), and the row lies on it"
                )
            if cells.acc is None:
                accolade = self.acc + 1 if level == "accolade" else self.acc
            else:
                accolade = cells.acc
                if accolade < self.acc or (
                    accolade == self.acc and level == "accolade"
                ):
                    raise _out_of_order(
                        k,
                        f"accolade {accolade} of page {self.page.label} follows "
                        f"accolade {self.acc}",
                        level,
                    )
            start = self.acc + 1
        for implied in range(start, accolade):
            self.items.append(self._item(acc=implied, row=None))
        self.acc = accolade
        return accolade

    def _begin_piece(self, cells: _Cells) -> None:
        if cells.piece is not None:
            self.piece = cells.piece
            self.pieces.add(cells.piece)

    def _add_measure(
        self, cells: _Cells, previous: Mapping[str, Any] | None, ending_start: bool
    ) -> None:
        if cells.mn is not None:
            number = cells.mn
        elif previous is None:
            number = 1
        elif ending_start:
            assert cells.volta is not None
            number = self._first_of_endings(cells.volta)
        else:
            number = previous["mn"] + 1
        if ending_start:
            assert self.previous is not None
            closing = self.items[self.previous]["flow"]
            if (":|", 1) not in closing:
                closing.append((":|", 1))
        if cells.ts is not None:
            self.ts = cells.ts
        nominal = _nominal(self.ts)
        item = self._item(acc=self.acc, row=cells.row)
        item.update(
            mn=number,
            volta=cells.volta,
            ts=self.ts,
            nominal=nominal,
            act_dur=cells.act_dur if cells.act_dur is not None else nominal,
            flow=list(cells.flow or ()),
        )
        self.items.append(item)
        self.previous = len(self.items) - 1


def _measure_groups(items: Sequence[Mapping[str, Any]]) -> list[list[int]]:
    """The indices of the measures of each piece (and those before the first)."""
    groups: list[list[int]] = []
    piece: object = object()
    for index, item in enumerate(items):
        if item.get("mn") is None:
            continue
        if item["piece"] != piece or not groups:
            groups.append([])
            piece = item["piece"]
        groups[-1].append(index)
    return groups


def _label_measures(items: Sequence[dict[str, Any]]) -> None:
    for indices in _measure_groups(items):
        group = [items[index] for index in indices]
        runs: list[list[dict[str, Any]]] = []
        for measure in group:
            if runs and (runs[-1][-1]["mn"], runs[-1][-1]["volta"]) == (
                measure["mn"],
                measure["volta"],
            ):
                runs[-1].append(measure)
            else:
                runs.append([measure])
        for run in runs:
            for part, measure in enumerate(run, start=1):
                label = str(measure["mn"])
                if measure["volta"] is not None:
                    label += _letters(measure["volta"] - 1).lower()
                if len(run) > 1:
                    label += f".{part}"
                measure["label"] = label


@dataclass
class _Entry:
    """One numbered flow word of one measure."""

    measure: int
    base: str
    number: int


class _Linked(Generic[_Key]):
    """Keys linked to one another, directly or through others (union-find)."""

    def __init__(self) -> None:
        self._parent: dict[_Key, _Key] = {}

    def find(self, key: _Key) -> _Key:
        """Return the key standing for every key linked to *key*."""
        parent = self._parent
        while (above := parent.get(key, key)) != key:
            key = above
        return key

    def link(self, first: _Key, second: _Key) -> None:
        """Link *first* to *second*."""
        root_first, root_second = self.find(first), self.find(second)
        if root_first != root_second:
            self._parent[root_first] = root_second


def _canonical_numbers(
    entries: list[_Entry], links: list[tuple[int, int]]
) -> list[int]:
    """Number the groups of words belonging together, canonically.

    A group is the words linked to one another; groups are taken in the order
    of their first word (measure, then vocabulary), each the lowest number no
    group already holding it shares a kind with or would be bound to.
    """
    linked: _Linked[int] = _Linked()
    for left, right in links:
        linked.link(left, right)
    components: dict[int, list[int]] = {}
    for index in range(len(entries)):
        components.setdefault(linked.find(index), []).append(index)

    def first(component: list[int]) -> tuple[int, int, int]:
        return min(
            (entries[i].measure, _VOCABULARY.index(entries[i].base), i)
            for i in component
        )

    held: dict[int, list[str]] = {}
    numbers = [0] * len(entries)
    for component in sorted(components.values(), key=first):
        bases = [entries[i].base for i in component]
        number = 1
        while any(
            (_kind(base) is not None and _kind(base) == _kind(other))
            or _bound(base, other)
            for base in bases
            for other in held.get(number, [])
        ):
            number += 1
        held.setdefault(number, []).extend(bases)
        for index in component:
            numbers[index] = number
    return numbers


def _entries_and_links(
    group: Sequence[Mapping[str, Any]],
) -> tuple[list[_Entry], list[tuple[int, int]]]:
    """The numbered words of a piece's measures and how they belong together.

    Words of one number belong together where they are bound: a D.S. to the
    segno, a Fine to the D.C. or D.S. al Fine, a To Coda to the coda and to
    the D.C. or D.S. al Coda.

    Raises:
        ValueError: If a number holds two words of one kind, a D.S. no segno
            or a To Coda no coda or no D.C. or D.S. al Coda.
    """
    entries: list[_Entry] = []
    rows: list[int | None] = []
    kinds: dict[tuple[int, str], int] = {}
    for position, measure in enumerate(group):
        for base, number in measure["flow"]:
            if base in _UNNUMBERED:
                continue
            index = len(entries)
            entries.append(_Entry(position, base, number))
            rows.append(measure.get("_row"))
            kind = _kind(base)
            if kind is None:
                continue
            if (number, kind) in kinds:
                earlier = entries[kinds[(number, kind)]]
                raise ValueError(
                    f"Skeleton table row {rows[index]}, column flow: "
                    f"{_word_text((base, number))!r} and "
                    f"{_word_text((earlier.base, number))!r} in piece "
                    f"{measure['piece']!r} share one number; number them apart "
                    "(segno, segno2)"
                )
            kinds[(number, kind)] = index
    links: list[tuple[int, int]] = []
    for index, entry in enumerate(entries):
        number = entry.number
        if entry.base in _TO_SEGNO:
            if (number, "segno") not in kinds:
                raise ValueError(
                    f"Skeleton table row {rows[index]}, column flow: "
                    f"{_word_text((entry.base, number))!r} names no "
                    f"{_word_text(('segno', number))!r} in its piece"
                )
            links.append((index, kinds[(number, "segno")]))
        elif entry.base == "fine" and (number, "fine-leap") in kinds:
            links.append((index, kinds[(number, "fine-leap")]))
        elif entry.base == "to-coda":
            for needed, words in (
                ("coda", "coda"),
                ("coda-leap", "DC-coda or DS-coda"),
            ):
                if (number, needed) not in kinds:
                    raise ValueError(
                        f"Skeleton table row {rows[index]}, column flow: "
                        f"{_word_text(('to-coda', number))!r} names no {words} of "
                        "its number in its piece"
                    )
                links.append((index, kinds[(number, needed)]))
    return entries, links


def _canonical_flow(items: Sequence[dict[str, Any]]) -> None:
    """Renumber the flow words of every piece and sort them, in place."""
    for indices in _measure_groups(items):
        group = [items[index] for index in indices]
        entries, links = _entries_and_links(group)
        numbers = _canonical_numbers(entries, links)
        renumbered: dict[int, list[_Word]] = {}
        for entry, number in zip(entries, numbers, strict=True):
            renumbered.setdefault(entry.measure, []).append((entry.base, number))
        for position, measure in enumerate(group):
            words = [w for w in measure["flow"] if w[0] in _UNNUMBERED]
            words.extend(renumbered.get(position, []))
            measure["flow"] = sorted(set(words), key=_word_order)


def _public(
    items: Iterable[dict[str, Any]], level: SkeletonLevel
) -> list[dict[str, Any]]:
    """The full rows of *items*: internal keys dropped, flow as canonical words."""
    rows = []
    for item in items:
        row = {key: value for key, value in item.items() if not key.startswith("_")}
        if level == "measure":
            row["flow"] = tuple(_word_text(word) for word in row["flow"])
        rows.append(row)
    return rows


def _expand(
    rows: Iterable[Mapping[str, Any]],
) -> tuple[SkeletonLevel, list[dict[str, Any]]]:
    cells = [_read_cells(row, index) for index, row in enumerate(rows, start=1)]
    written = {column for cell in cells for column in COLUMNS if cell.writes(column)}
    level = _level_of(written)
    if not cells:
        return level, []
    if "part" in written and cells[0].part is None:
        first = next(cell for cell in cells if cell.part is not None)
        raise ValueError(
            f"Skeleton table row 1 names no part, but row {first.row} names part "
            f"{first.part!r}: a table with parts names one on its first row"
        )
    keyed = all(
        cell.page is not None and (level == "page" or cell.acc is not None)
        for cell in cells
    )
    if keyed:
        cells = _sorted_keyed(cells)
    expander = _Expander(level)
    for cell in cells:
        expander.add(cell)
    items = expander.items
    if level == "measure":
        _label_measures(items)
        _canonical_flow(items)
    return level, items


# endregion

# region Compression


def _written_page(row: Mapping[str, Any]) -> str:
    return f"[{row['page']}]" if row["page_inferred"] else row["page"]


def _page_key(row: Mapping[str, Any]) -> tuple[object, ...]:
    return (row["part"], row["page"])


def _continues(previous: Mapping[str, Any], row: Mapping[str, Any]) -> bool:
    """Whether *row*'s page number is the one after *previous*'s."""
    before = _page_number(previous["page"])
    after = _page_number(row["page"])
    assert before is not None and after is not None
    return after.system == before.system and after.value == before.value + 1


def _compress_pages(rows: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    written: list[dict[str, Any]] = []
    for index, row in enumerate(rows):
        previous = rows[index - 1] if index else None
        part = previous is None or row["part"] != previous["part"]
        piece = row["piece"] is not None and (
            previous is None or row["piece"] != previous["piece"]
        )
        if not (
            previous is None
            or part
            or piece
            or row["page_inferred"]
            or index == len(rows) - 1
            or not _continues(previous, row)
            or not _continues(row, rows[index + 1])
        ):
            continue
        out: dict[str, Any] = {}
        if part and row["part"] is not None:
            out["part"] = row["part"]
        out["page"] = _written_page(row)
        if piece:
            out["piece"] = row["piece"]
        written.append(out)
    return written


def _compress_accolades(rows: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    written: list[dict[str, Any]] = []
    last_of_page = {_page_key(row): index for index, row in enumerate(rows)}
    page_written: set[tuple[object, ...]] = set()
    for index, row in enumerate(rows):
        previous = rows[index - 1] if index else None
        piece = row["piece"] is not None and (
            previous is None or row["piece"] != previous["piece"]
        )
        part = row["part"] is not None and (
            previous is None or row["part"] != previous["part"]
        )
        key = _page_key(row)
        first = previous is None or _page_key(previous) != key
        if not (
            row["acc"] == 0 or first or piece or part or last_of_page[key] == index
        ):
            continue
        out: dict[str, Any] = {}
        if part:
            out["part"] = row["part"]
        if key not in page_written:
            out["page"] = _written_page(row)
            page_written.add(key)
        out["acc"] = row["acc"]
        if piece:
            out["piece"] = row["piece"]
        written.append(out)
    return written


def _predicted_number(
    measure: Mapping[str, Any],
    previous: Mapping[str, Any] | None,
    first_of_endings: int,
) -> int:
    if previous is None or previous["piece"] != measure["piece"]:
        return 1
    if (
        measure["volta"] is not None
        and measure["volta"] > 1
        and previous["volta"] is not None
        and previous["volta"] < measure["volta"]
    ):
        return first_of_endings
    return previous["mn"] + 1


def _compress_measures(rows: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    measures = [index for index, row in enumerate(rows) if row["mn"] is not None]
    last_in_group: set[int] = set()
    first_in_group: set[int] = set()
    for position, index in enumerate(measures):
        before = rows[measures[position - 1]] if position else None
        after = rows[measures[position + 1]] if position + 1 < len(measures) else None
        if before is None or before["piece"] != rows[index]["piece"]:
            first_in_group.add(index)
        if after is None or after["piece"] != rows[index]["piece"]:
            last_in_group.add(index)

    written: list[dict[str, Any]] = []
    page_written: set[tuple[object, ...]] = set()
    previous_measure: Mapping[str, Any] | None = None
    previous_written: int | None = None  # index of the row last written
    previous_accolade: tuple[object, ...] | None = None
    ending_first: int = 0
    for index, row in enumerate(rows):
        previous = rows[index - 1] if index else None
        part = row["part"] is not None and (
            previous is None or row["part"] != previous["part"]
        )
        piece = row["piece"] is not None and (
            previous is None or row["piece"] != previous["piece"]
        )
        key = _page_key(row)
        if row["acc"] == 0:
            out: dict[str, Any] = {}
            if part:
                out["part"] = row["part"]
            out["page"] = _written_page(row)
            page_written.add(key)
            out["acc"] = 0
            if piece:
                out["piece"] = row["piece"]
            written.append(out)
            previous_written = index
            continue
        if row["mn"] is None:
            continue
        accolade = (row["part"], row["page"], row["acc"])
        begins_accolade = accolade != previous_accolade
        previous_accolade = accolade
        in_group = (
            previous_measure is not None and previous_measure["piece"] == row["piece"]
        )
        if in_group and row["volta"] is None:
            ending_first = 0
        if row["volta"] is not None and (
            not in_group
            or previous_measure is None
            or previous_measure["volta"] is None
        ):
            ending_first = row["mn"]
        predicted = _predicted_number(
            row, previous_measure if in_group else None, ending_first
        )
        closes_ending = _implicit_repeat(rows, measures, index)
        flow = [word for word in row["flow"] if not (closes_ending and word == ":|")]
        ts_change = row["ts"] is not None and (
            not in_group
            or previous_measure is None
            or previous_measure["ts"] != row["ts"]
        )
        split = "." in (row["label"] or "")
        must = (
            begins_accolade
            or index in first_in_group
            or index in last_in_group
            or part
            or piece
            or ts_change
            or row["volta"] is not None
            or row["act_dur"] != row["nominal"]
            or bool(flow)
            or split
            or row["mn"] != predicted
        )
        previous_measure = row
        if not must:
            continue
        out = {}
        if part:
            out["part"] = row["part"]
        if key not in page_written:
            out["page"] = _written_page(row)
            page_written.add(key)
        if begins_accolade:
            out["acc"] = row["acc"]
        if piece:
            out["piece"] = row["piece"]
        follows = (
            previous_written is not None
            and previous_written == _previous_measure(rows, index)
        )
        if not (
            follows and row["mn"] == predicted and not begins_accolade and not piece
        ):
            out["mn"] = row["mn"]
        if row["volta"] is not None:
            out["volta"] = row["volta"]
        if ts_change or (index in first_in_group and row["ts"] is not None):
            out["ts"] = row["ts"]
        if row["act_dur"] != row["nominal"]:
            out["act_dur"] = row["act_dur"]
        if flow:
            out["flow"] = ",".join(flow)
        written.append(out)
        previous_written = index
    return written


def _previous_measure(rows: Sequence[Mapping[str, Any]], index: int) -> int | None:
    for before in range(index - 1, -1, -1):
        if rows[before]["mn"] is not None:
            return before
        if rows[before]["acc"] == 0:
            return before
    return None


def _implicit_repeat(
    rows: Sequence[Mapping[str, Any]], measures: Sequence[int], index: int
) -> bool:
    """Whether the measure at *index* closes an ending a later one follows."""
    position = measures.index(index)
    if position + 1 == len(measures):
        return False
    row, after = rows[index], rows[measures[position + 1]]
    return (
        after["piece"] == row["piece"]
        and row["volta"] is not None
        and after["volta"] is not None
        and after["volta"] > 1
        and row["volta"] < after["volta"]
    )


# endregion

# region Timeline


@dataclass
class _Layout:
    """Where every item of a table lies on the skeleton, and its ID."""

    starts: list[Fraction]
    lengths: list[Fraction]
    ids: list[str]
    length: Fraction


def _parts_and_pages(
    rows: Sequence[Mapping[str, Any]],
) -> list[tuple[str | None, list[list[int]]]]:
    """Group item indices by part, then by page."""
    parts: list[tuple[str | None, list[list[int]]]] = []
    page: tuple[object, ...] | None = None
    for index, row in enumerate(rows):
        if not parts or row["part"] != parts[-1][0]:
            parts.append((row["part"], []))
            page = None
        key = _page_key(row)
        if key != page:
            parts[-1][1].append([])
            page = key
        parts[-1][1][-1].append(index)
    return parts


def _accolades(rows: Sequence[Mapping[str, Any]], page: list[int]) -> list[list[int]]:
    """Group the item indices of one page by accolade; [] for a page without any."""
    accolades: list[list[int]] = []
    for index in page:
        if rows[index]["acc"] == 0:
            return []
        if not accolades or rows[accolades[-1][0]]["acc"] != rows[index]["acc"]:
            accolades.append([])
        accolades[-1].append(index)
    return accolades


def _coordinate(value: Fraction) -> Coordinate:
    return Coordinate(value, _UNIT, number_type=NumberType.fraction)


# endregion


class SkeletonTable:
    """The table of an edition's skeleton: parts, pages, accolades, measures.

    An immutable expansion of a compressed table; the module docstring
    defines the columns, the rules, the full rows and the compressed form.
    Build one with :meth:`from_rows`, :meth:`from_timeline` or
    :class:`~timetoalign.loader.tabular.SkeletonTableLoader`. Two tables are
    equal when their levels and full rows are; the
    :attr:`timeline_id` takes no part.

    Examples:
        >>> table = SkeletonTable.from_rows(
        ...     [
        ...         {"page": "1", "acc": "1", "piece": "Menuet", "mn": "1", "ts": "3/4"},
        ...         {"acc": "2", "mn": "9", "flow": ":|"},
        ...         {"mn": "16", "flow": ":|"},
        ...     ],
        ...     seed=7,
        ... )
        >>> table.level, len(table), table.pieces
        ('measure', 16, ('Menuet',))
        >>> [row["label"] for row in table.expand() if row["flow"]]
        ['9', '16']
        >>> skeleton = table.create_timeline()
        >>> skeleton.length
        Coordinate(Fraction(1, 1), ordinals)
    """

    @classmethod
    def expand_rows(cls, rows: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
        """Expand table rows into their full rows (module docstring).

        Args:
            rows: The rows, each a mapping of column names to cells.

        Returns:
            One full row per item at the table's level.

        Raises:
            ValueError: If a key is no column, a cell is malformed, a part or
                piece is written twice, the rows are out of reading order and
                the table is not keyed, a page without accolades holds a
                measure, or flow words cannot be paired.

        Warns:
            UserWarning: For every page implied between two written pages at
                accolade level or finer.
        """
        level, items = _expand(rows)
        return _public(items, level)

    @classmethod
    def from_rows(
        cls,
        rows: Iterable[Mapping[str, Any]],
        *,
        timeline_id: str | None = None,
        seed: int | None = None,
    ) -> SkeletonTable:
        """Build a table from its rows (compressed or full, as a person writes them).

        Args:
            rows: The rows, as :meth:`expand_rows` takes them.
            timeline_id: The ID of the skeleton's root timeline, which every
                ID of the skeleton and of the measure maps' rows begins with;
                minted with the prefix ``clt`` when None, from
                ``IdMinter(seed)`` with *seed*, else from the content minter
                of the table's full rows.
            seed: The seed of the minter of the ID when *timeline_id* is None.

        Returns:
            The table.

        Raises:
            ValueError: As :meth:`expand_rows`.

        Warns:
            UserWarning: As :meth:`expand_rows`.
        """
        level, items = _expand(rows)
        return cls(
            _public(items, level), level=level, timeline_id=timeline_id, seed=seed
        )

    @classmethod
    def from_timeline(
        cls,
        timeline: Timeline,
        measure_maps: Mapping[Any, MeasureMap] | Iterable[MeasureMap] | None = None,
    ) -> SkeletonTable:
        """Read a skeleton back into its table.

        The root's segments are its parts when one of them is not of length 1
        (a page is), or, where every one is, when their names are not all
        page names (``p. <label>``); the level is the depth of the pages'
        segments. Page labels come from the pages' names, inferred pages from
        their ``meta``, accolade numbers from their positions, measure labels
        (and with them numbers and endings) from the measures' names, pieces
        from the root's regions, flow words from its flow control, and time
        signatures and actual lengths from *measure_maps*, the row of each
        measure being the one whose ``ID`` is the measure's.

        Args:
            timeline: A skeleton, as :meth:`create_timeline` builds it.
            measure_maps: The measure maps of its pieces, as
                :meth:`create_measure_maps` builds them (a dict of them or
                the maps alone); without them a measure has no time
                signature and no length. Given, they describe every
                measure of the skeleton and nothing else.

        Returns:
            The table, its :attr:`timeline_id` the timeline's ID.

        Raises:
            ValueError: If the timeline is no skeleton: not in ``ordinals``,
                a name that is no page or measure name, or a flow-control
                element no flow word states; or if *measure_maps* are given
                and no row of them describes a measure of the skeleton, or a
                row names no measure of it (the first of each named).
        """
        if timeline.unit is not _UNIT:
            raise ValueError(
                f"Timeline {timeline.id!r} is in {timeline.unit}, a skeleton in "
                f"{_UNIT}"
            )
        maps: Iterable[MeasureMap] = (
            measure_maps.values()
            if isinstance(measure_maps, Mapping)
            else measure_maps or ()
        )
        described = {measure.id: measure for each in maps for measure in each}
        top = [child for _, _, child in _segments(timeline)]
        with_parts = any(child.length != _coordinate(Fraction(1)) for child in top) or (
            bool(top) and not all((child.name or "").startswith("p. ") for child in top)
        )
        pages: list[tuple[str | None, Timeline, Fraction]] = []
        for _, offset, child in _segments(timeline):
            if with_parts:
                for _, page_offset, page in _segments(child):
                    pages.append(
                        (
                            child.name,
                            page,
                            Fraction(offset.value) + Fraction(page_offset.value),
                        )
                    )
            else:
                pages.append((None, child, Fraction(offset.value)))
        first_page = pages[0][1] if pages else None
        level: SkeletonLevel = "page"
        if first_page is not None and isinstance(first_page, SegmentLineMixin):
            segment_type = first_page.segment_type
            level = (
                "measure"
                if segment_type is not None
                and issubclass(segment_type, SegmentLineMixin)
                else "accolade"
            )
        regions = sorted(
            timeline.iter_regions(), key=lambda region: Fraction(region.start.value)
        )

        def piece_at(start: Fraction) -> str | None:
            for region in regions:
                if Fraction(region.start.value) <= start < Fraction(region.end.value):
                    return region.name
            return None

        rows: list[dict[str, Any]] = []
        starts: list[Fraction] = []
        ends: list[Fraction] = []
        for part, page, page_start in pages:
            label = _name_label(page, "p. ")
            base = {
                "part": part,
                "page": label,
                "page_inferred": page.meta.get("page_number") == "inferred",
            }
            accolades = list(_segments(page)) if level != "page" else []
            if not accolades:
                row = {**base, "acc": None if level == "page" else 0}
                rows.append(row)
                starts.append(page_start)
                ends.append(page_start + 1)
                continue
            for number, (_, accolade_offset, accolade) in enumerate(accolades, start=1):
                accolade_start = page_start + Fraction(accolade_offset.value)
                measures = list(_segments(accolade)) if level == "measure" else []
                if not measures:
                    rows.append({**base, "acc": number})
                    starts.append(accolade_start)
                    length = accolade.length
                    assert length is not None
                    ends.append(accolade_start + Fraction(length.value))
                    continue
                for _, measure_offset, measure in measures:
                    rows.append({**base, "acc": number, "_measure": measure})
                    start = accolade_start + Fraction(measure_offset.value)
                    starts.append(start)
                    length = measure.length
                    assert length is not None
                    ends.append(start + Fraction(length.value))
        for row, start in zip(rows, starts, strict=True):
            row["piece"] = piece_at(start)
        if measure_maps is not None:
            held = [row["_measure"].id for row in rows if "_measure" in row]
            undescribed = [uid for uid in held if uid not in described][:1]
            known = set(held)
            stray = [uid for uid in described if uid not in known][:1]
            if undescribed or stray:
                clauses = [
                    f"no row describes its measure {uid!r}" for uid in undescribed
                ]
                clauses += [
                    f"the row {uid!r} names none of its measures" for uid in stray
                ]
                raise ValueError(
                    f"The measure maps given do not describe skeleton {timeline.id!r}: "
                    + "; ".join(clauses)
                )
        if level == "measure":
            for row in rows:
                measure = row.pop("_measure", None)
                row.update(
                    mn=None,
                    label=None,
                    volta=None,
                    ts=None,
                    nominal=None,
                    act_dur=None,
                    flow=[],
                )
                if measure is None:
                    continue
                label = _name_label(measure, "m. ")
                number, volta = _read_label(label)
                row.update(mn=number, label=label, volta=volta)
                if measure.id in described:
                    row.update(
                        ts=described[measure.id].time_signature,
                        nominal=described[measure.id].nominal_length,
                        act_dur=described[measure.id].actual_length,
                    )
            _read_flow(timeline, rows, starts, ends)
            _canonical_flow(rows)
        return cls(_public(rows, level), level=level, timeline_id=timeline.id)

    def __init__(
        self,
        rows: Iterable[Mapping[str, Any]],
        *,
        level: SkeletonLevel,
        timeline_id: str | None = None,
        seed: int | None = None,
    ) -> None:
        """Hold full rows; use :meth:`from_rows` or :meth:`from_timeline`.

        Args:
            rows: Full rows, as :meth:`expand_rows` returns them.
            level: What a row is.
            timeline_id: As :meth:`from_rows` takes it.
            seed: As :meth:`from_rows` takes it.
        """
        self._level: SkeletonLevel = level
        self._rows: tuple[Mapping[str, Any], ...] = tuple(
            MappingProxyType(dict(row)) for row in rows
        )
        prefix = timeline_id_prefix(_UNIT)
        if timeline_id is not None:
            self._timeline_id = timeline_id
        else:
            minter = (
                IdMinter(seed)
                if seed is not None
                else content_minter(
                    prefix,
                    "SkeletonTable",
                    level,
                    [repr(dict(row)) for row in self._rows],
                )
            )
            self._timeline_id = minter.mint(prefix)

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, SkeletonTable):
            return NotImplemented
        return self._level == other._level and self._rows == other._rows

    def __hash__(self) -> int:
        return hash((self._level, len(self._rows)))

    def __len__(self) -> int:
        return len(self._rows)

    def __repr__(self) -> str:
        return (
            f"SkeletonTable(level={self._level!r}, items={len(self)}, "
            f"pieces={len(self.pieces)})"
        )

    @property
    def level(self) -> SkeletonLevel:
        """What one row is: ``page``, ``accolade`` or ``measure``."""
        return self._level

    @property
    def pieces(self) -> tuple[str, ...]:
        """The piece identifiers, in order."""
        return tuple(
            dict.fromkeys(
                row["piece"] for row in self._rows if row["piece"] is not None
            )
        )

    @property
    def timeline_id(self) -> str:
        """The ID of the skeleton's root timeline (see :meth:`from_rows`)."""
        return self._timeline_id

    def expand(self) -> list[dict[str, Any]]:
        """Return the full rows, as :meth:`expand_rows` gives them."""
        return [dict(row) for row in self._rows]

    def to_rows(self) -> list[dict[str, Any]]:
        """Return the compressed canonical rows (module docstring).

        ``SkeletonTable.from_rows(table.to_rows()) == table``, with no
        warning, and the rows are those of their own table again.
        """
        if self._level == "page":
            return _compress_pages(self._rows)
        if self._level == "accolade":
            return _compress_accolades(self._rows)
        return _compress_measures(self._rows)

    # region Building

    def _layout(self) -> _Layout:
        rows = self._rows
        root_id = self._timeline_id
        starts = [Fraction(0)] * len(rows)
        lengths = [Fraction(0)] * len(rows)
        ids = [""] * len(rows)
        page_number = 0
        with_parts = rows[0]["part"] is not None if rows else False
        for part_number, (_, pages) in enumerate(_parts_and_pages(rows), start=1):
            parent = f"{root_id}_{part_number}" if with_parts else root_id
            for page in pages:
                page_id = f"{parent}_p{rows[page[0]]['page']}"
                page_start = Fraction(page_number)
                page_number += 1
                accolades = _accolades(rows, page) if self._level != "page" else []
                if not accolades:
                    for index in page:
                        starts[index], lengths[index], ids[index] = (
                            page_start,
                            Fraction(1),
                            page_id,
                        )
                    continue
                n = len(accolades)
                for a, accolade in enumerate(accolades):
                    accolade_id = f"{page_id}_a{rows[accolade[0]]['acc']}"
                    accolade_start = page_start + Fraction(a, n)
                    measures = [i for i in accolade if rows[i].get("mn") is not None]
                    if self._level == "accolade" or not measures:
                        for index in accolade:
                            starts[index], lengths[index], ids[index] = (
                                accolade_start,
                                Fraction(1, n),
                                accolade_id,
                            )
                        continue
                    m = len(measures)
                    for k, index in enumerate(measures):
                        starts[index] = accolade_start + Fraction(k, n * m)
                        lengths[index] = Fraction(1, n * m)
                        ids[index] = f"{accolade_id}_m{k + 1}"
        return _Layout(starts, lengths, ids, Fraction(page_number))

    def create_timeline(self, *, name: str | None = None) -> SegmentLine:
        """Build the skeleton (module docstring, "The timeline").

        Its root's ID is :attr:`timeline_id`, fixed when the table is built.

        Args:
            name: The root's name (the edition's).

        Returns:
            The root: a nested segment line in ``ordinals``, fraction.

        Raises:
            ValueError: If the table is empty, or a To Coda lies on the
                barline of the D.C. or D.S. al Coda it follows.
        """
        rows = self._rows
        if not rows:
            raise ValueError("An empty skeleton table describes no skeleton")
        root_id = self._timeline_id
        level = self._level
        leaf = ContinuousLogicalTimeline
        accolade_class: type[Timeline] = (
            SegmentLine[leaf] if level == "measure" else leaf
        )
        page_class: type[Timeline] = (
            leaf if level == "page" else SegmentLine[accolade_class]
        )
        with_parts = rows[0]["part"] is not None
        part_class = SegmentLine[page_class]
        root = SegmentLine[part_class if with_parts else page_class](
            length=0,
            unit=_UNIT,
            number_type=NumberType.fraction,
            uid=root_id,
            name=name,
        )

        def made(cls: type[Timeline], uid: str, length: Fraction, **keys: Any) -> Any:
            return cls(
                length=length,
                unit=_UNIT,
                number_type=NumberType.fraction,
                uid=uid,
                **keys,
            )

        for part_number, (part, pages) in enumerate(_parts_and_pages(rows), start=1):
            parent: Any = root
            if with_parts:
                parent = made(
                    part_class, f"{root_id}_{part_number}", Fraction(0), name=part
                )
            for page in pages:
                first = rows[page[0]]
                page_id = f"{parent.id}_p{first['page']}"
                meta = dict(_INFERRED_META) if first["page_inferred"] else None
                accolades = _accolades(rows, page) if level != "page" else []
                if level == "page":
                    built = made(
                        leaf,
                        page_id,
                        Fraction(1),
                        name=f"p. {first['page']}",
                        meta=meta,
                    )
                elif not accolades:
                    built = made(
                        page_class,
                        page_id,
                        Fraction(1),
                        name=f"p. {first['page']}",
                        meta=meta,
                    )
                else:
                    built = made(
                        page_class,
                        page_id,
                        Fraction(0),
                        name=f"p. {first['page']}",
                        meta=meta,
                    )
                    n = len(accolades)
                    for accolade in accolades:
                        number = rows[accolade[0]]["acc"]
                        accolade_id = f"{page_id}_a{number}"
                        measures = [
                            i for i in accolade if rows[i].get("mn") is not None
                        ]
                        if level == "accolade" or not measures:
                            built.append_segment(
                                made(
                                    accolade_class,
                                    accolade_id,
                                    Fraction(1, n),
                                    name=f"acc. {number}",
                                )
                            )
                            continue
                        line = made(
                            accolade_class,
                            accolade_id,
                            Fraction(0),
                            name=f"acc. {number}",
                        )
                        m = len(measures)
                        for k, index in enumerate(measures, start=1):
                            line.append_segment(
                                made(
                                    leaf,
                                    f"{accolade_id}_m{k}",
                                    Fraction(1, n * m),
                                    name=f"m. {rows[index]['label']}",
                                )
                            )
                        built.append_segment(line)
                parent.append_segment(built)
            if with_parts:
                root.append_segment(parent)

        layout = self._layout()
        minter = self._element_minter()
        regions = self._add_regions(root, layout, minter)
        if level == "measure":
            root.flow_control.add_all(self._flow_elements(layout, regions, minter))
        return root

    def _element_minter(self) -> IdMinter:
        """A fresh minter of the regions' and flow control's IDs.

        Seeded by the root's ID and the full rows, so that every build of
        the table mints the same IDs, whatever was built before it.
        """
        return IdMinter(
            seed_from(
                "SkeletonTable",
                self._timeline_id,
                self._level,
                [repr(dict(row)) for row in self._rows],
            )
        )

    def _piece_spans(self, layout: _Layout) -> list[tuple[str, Fraction, Fraction]]:
        spans: list[tuple[str, Fraction, Fraction]] = []
        previous: str | None = None
        for index, row in enumerate(self._rows):
            if row["piece"] is not None and row["piece"] != previous:
                start = layout.starts[index]
                if spans:
                    spans[-1] = (spans[-1][0], spans[-1][1], start)
                spans.append((row["piece"], start, layout.length))
                previous = row["piece"]
        return spans

    def _add_regions(
        self, root: Timeline, layout: _Layout, minter: IdMinter
    ) -> dict[str, str]:
        """Add a region per piece; return the regions' IDs by piece."""
        ids: dict[str, str] = {}
        for piece, start, end in self._piece_spans(layout):
            region = root.add_region(
                Region(
                    _coordinate(start),
                    _coordinate(end),
                    name=piece,
                    id=minter.mint(REGION_PREFIX),
                )
            )
            ids[piece] = region.id
        return ids

    def _flow_elements(
        self, layout: _Layout, regions: Mapping[str, str], minter: IdMinter
    ) -> list[FlowControlElement]:
        draft = FlowControlDraft(minter, unit=_UNIT)
        for _, piece_start, _ in self._piece_spans(layout):
            if piece_start > 0:
                draft.add(SectionBreak, piece_start)
        rows = self._rows
        for indices in _measure_groups(rows):
            group = [rows[index] for index in indices]

            def start(position: int, indices: list[int] = indices) -> Fraction:
                return layout.starts[indices[position]]

            def end(position: int, indices: list[int] = indices) -> Fraction:
                index = indices[position]
                return layout.starts[index] + layout.lengths[index]

            draft.add_measures(
                [
                    {
                        "count": index + 1,
                        "qstamp": layout.starts[index],
                        "actual_length": layout.lengths[index],
                        "start_repeat": "|:" in rows[index]["flow"],
                        "end_repeat": ":|" in rows[index]["flow"],
                        "volta": rows[index]["volta"],
                    }
                    for index in indices
                ]
            )
            words = [
                {**row, "flow": [_split_word(word) for word in row["flow"]]}
                for row in group
            ]
            entries, _ = _entries_and_links(words)
            piece = group[0]["piece"]
            region = regions.get(piece) if piece is not None else None
            targets: dict[tuple[int, str], str] = {}
            for entry in entries:
                if entry.base in ("segno", "coda"):
                    targets[(entry.number, entry.base)] = draft.add(
                        JumpTarget,
                        start(entry.measure),
                        manifestation=FlowManifestation(entry.base),
                    ).id
            leaps: dict[tuple[int, str | None], DestinationReference] = {}
            for entry in entries:
                if entry.base not in _LEAPS:
                    continue
                leaps[(entry.number, _kind(entry.base))] = draft.add_leap(
                    end(entry.measure),
                    _LEAP_MANIFESTATIONS[entry.base],
                    to=(
                        targets[(entry.number, "segno")]
                        if entry.base in _TO_SEGNO
                        else region
                    ),
                )
            for entry in entries:
                if entry.base == "fine":
                    draft.add_fine(
                        end(entry.measure),
                        after=leaps.get((entry.number, "fine-leap")),
                    )
                elif entry.base == "to-coda":
                    written = draft.add_to_coda(
                        end(entry.measure),
                        targets[(entry.number, "coda")],
                        after=leaps[(entry.number, "coda-leap")],
                    )
                    if written is None:
                        raise ValueError(
                            f"Measure {group[entry.measure]['label']} of piece "
                            f"{piece!r}: its "
                            f"{_word_text(('to-coda', entry.number))!r} lies on the "
                            "barline of the D.C. or D.S. al Coda it follows; the two "
                            "cannot be told apart"
                        )
            for position, row in enumerate(group):
                for word in row["flow"]:
                    if word in ("||", "|]"):
                        draft.add(
                            Barline,
                            end(position),
                            manifestation=(
                                FlowManifestation.double_barline
                                if word == "||"
                                else FlowManifestation.final_barline
                            ),
                        )
        return draft.elements()

    def create_measure_maps(self) -> dict[str | None, MeasureMap]:
        """Build one measure map per piece (module docstring).

        Each map, named by its piece, holds the piece's measures in order:
        ``number`` the measure number, ``name`` its label, the time
        signature, the actual length, ``volta``, ``start_repeat`` and
        ``end_repeat`` from ``|:`` and ``:|``, ``offset_within_measure`` for
        the later parts of a split bar (the actual lengths of the parts
        before it), and ``next`` where the flow does not go on to the
        following measure: the measures the default flow of the skeleton
        goes on at after it, in the order first reached, within its piece.
        Each row's ``ID`` is the ID of the skeleton measure it describes.
        The measures before the first piece, if any, are the map keyed None.

        Returns:
            The maps by piece, in order.

        Raises:
            ValueError: If the table is not one of measures, writes no
                ``ts``, a measure has no time signature, or a To Coda lies on
                the barline of the D.C. or D.S. al Coda it follows.

        Warns:
            UserWarning: For each piece with measures the default flow never
                reaches (naming them): their rows state no ``next``.
        """
        if self._level != "measure":
            raise ValueError(
                f"create_measure_maps() needs a table of measures; this one describes "
                f"{self._level}s"
            )
        rows = self._rows
        if all(row["ts"] is None for row in rows):
            raise ValueError(
                "create_measure_maps() needs the measures' time signatures: the table "
                "writes no ts"
            )
        # The flow is played on the root's axis alone: its regions and flow
        # control, which is all the engine reads.
        layout = self._layout()
        axis = ContinuousLogicalTimeline(
            length=layout.length,
            unit=_UNIT,
            number_type=NumberType.fraction,
            uid=self._timeline_id,
        )
        minter = self._element_minter()
        axis.flow_control.add_all(
            self._flow_elements(layout, self._add_regions(axis, layout, minter), minter)
        )
        length = axis.length
        assert length is not None
        starts = sorted(
            (layout.starts[index], index)
            for index, row in enumerate(rows)
            if row["mn"] is not None
        )
        played: list[int] = []
        for run in play(axis.flow_control, length).runs:
            low, high = run.start.value, run.end.value
            played.extend(index for start, index in starts if low <= start < high)
        successors: dict[int, list[int]] = {}
        for before, after in zip(played, played[1:], strict=False):
            if rows[before]["piece"] != rows[after]["piece"]:
                continue
            following = successors.setdefault(before, [])
            if after not in following:
                following.append(after)

        reached = set(played)
        maps: dict[str | None, MeasureMap] = {}
        for indices in _measure_groups(rows):
            piece = rows[indices[0]]["piece"]
            unreached = [
                rows[index]["label"] for index in indices if index not in reached
            ]
            if unreached:
                where = (
                    f"of piece {piece!r}"
                    if piece is not None
                    else "before the first piece"
                )
                _warn(
                    f"The default flow never reaches measure"
                    f"{'s' if len(unreached) > 1 else ''} {', '.join(unreached)} "
                    f"{where}: the measure map states no next for "
                    f"{'them' if len(unreached) > 1 else 'it'}"
                )
            documents: list[dict[str, Any]] = []
            offset = Fraction(0)
            for position, index in enumerate(indices):
                row = rows[index]
                if row["ts"] is None:
                    raise ValueError(
                        f"create_measure_maps(): measure {row['label']} of piece "
                        f"{piece!r} has no time signature"
                    )
                previous = rows[indices[position - 1]] if position else None
                if (
                    previous is not None
                    and "." in (row["label"] or "")
                    and previous["mn"] == row["mn"]
                    and previous["volta"] == row["volta"]
                ):
                    offset += previous["act_dur"]
                else:
                    offset = Fraction(0)
                document: dict[str, Any] = {
                    "ID": layout.ids[index],
                    "number": row["mn"],
                    "name": row["label"],
                    "time_signature": row["ts"],
                    "actual_length": number_to_json(row["act_dur"]),
                    "start_repeat": "|:" in row["flow"],
                    "end_repeat": ":|" in row["flow"],
                }
                if row["volta"] is not None:
                    document["volta"] = row["volta"]
                if offset:
                    document["offset_within_measure"] = number_to_json(offset)
                default = [indices[position + 1]] if position + 1 < len(indices) else []
                following = successors.get(index, [])
                if following and following != default:
                    document["next"] = [layout.ids[after] for after in following]
                documents.append(document)
            maps[piece] = MeasureMap.from_rows(documents, name=piece)
        return maps

    # endregion


def _split_word(text: str) -> _Word:
    match = _WORD_PATTERN.match(text)
    assert match is not None
    return match.group(1), int(match.group(2)) if match.group(2) else 1


def _segments(timeline: Timeline) -> list[tuple[int, Coordinate, Timeline]]:
    if not isinstance(timeline, SegmentLineMixin):
        return []
    return list(timeline.iter_segments())


def _name_label(timeline: Timeline, prefix: str) -> str:
    name = timeline.name or ""
    if not name.startswith(prefix):
        raise ValueError(
            f"Timeline {timeline.id!r} is named {timeline.name!r}, not {prefix}<label>: "
            "it is no part of a skeleton"
        )
    return name.removeprefix(prefix)


def _read_flow(
    timeline: Timeline,
    rows: list[dict[str, Any]],
    starts: Sequence[Fraction],
    ends: Sequence[Fraction],
) -> None:
    """Read the flow words of the measures from the root's flow control.

    ``|:`` and ``:|`` are the row keys ``start_repeat`` and ``end_repeat``
    the flow control states (:func:`~timetoalign.timelines.flow.measures.
    measure_keys_from_flow_control`); endings come from the measures'
    labels. Every other word is read with a provisional number of its own;
    the links between the words (a D.S. to its segno, a Fine after its D.C.
    or D.S., a To Coda to its coda and after its leap) are given as shared
    numbers, which :func:`_canonical_flow` then makes canonical.

    Raises:
        ValueError: If an element states no flow word of a measure.
    """
    measures = [index for index, row in enumerate(rows) if row["mn"] is not None]
    beginning = {starts[index]: index for index in measures}
    ending = {ends[index]: index for index in measures}
    elements = list(timeline.flow_control.elements)
    keys = measure_keys_from_flow_control(
        elements,
        [
            {
                "count": count,
                "qstamp": starts[index],
                "actual_length": ends[index] - starts[index],
            }
            for count, index in enumerate(measures, start=1)
        ],
    )
    for index, key in zip(measures, keys, strict=True):
        if key["start_repeat"]:
            rows[index]["flow"].append(("|:", 1))
        if key["end_repeat"]:
            rows[index]["flow"].append((":|", 1))
    words: list[tuple[int, str, str]] = []  # (row, base, key)
    linked: _Linked[str] = _Linked()

    def where(table: Mapping[Fraction, int], element: FlowControlElement) -> int:
        at = Fraction(element.coordinate.value)
        if at not in table:
            raise ValueError(
                f"{element.role} {element.id!r} lies at {at}, where no measure of the "
                "skeleton begins or ends"
            )
        return table[at]

    for element in elements:
        if isinstance(element, SectionBreak):
            continue
        if isinstance(element, JumpTarget):
            manifestation = element.manifestation
            if manifestation is FlowManifestation.volta:
                continue
            index = where(beginning, element)
            if manifestation in (FlowManifestation.segno, FlowManifestation.coda):
                words.append((index, str(manifestation), element.id))
            elif manifestation is not FlowManifestation.repeat_start:
                raise ValueError(
                    f"jump_target {element.id!r} ({manifestation}) states no flow word"
                )
        elif isinstance(element, Break):
            if element.manifestation is FlowManifestation.volta:
                continue
            if element.manifestation is not FlowManifestation.fine:
                raise ValueError(
                    f"break {element.id!r} ({element.manifestation}) states no flow word"
                )
            words.append((where(ending, element), "fine", element.id))
            if element.ends is not None and element.ends.after is not None:
                after = element.ends.after
                linked.link(element.id, f"{after.jump}|{after.to}")
        elif isinstance(element, Barline):
            word = None
            if element.manifestation is FlowManifestation.double_barline:
                word = "||"
            elif element.manifestation is FlowManifestation.final_barline:
                word = "|]"
            if word is None:
                raise ValueError(
                    f"barline {element.id!r} ({element.manifestation}) states no flow word"
                )
            rows[where(ending, element)]["flow"].append((word, 1))
        elif isinstance(element, Jump):
            for destination in element.targets:
                manifestation = destination.manifestation
                if manifestation is FlowManifestation.volta:
                    continue
                key = f"{element.id}|{destination.to}"
                if manifestation is FlowManifestation.repeat_end:
                    where(ending, element)
                elif (
                    isinstance(manifestation, FlowManifestation)
                    and manifestation in _LEAP_WORDS
                ):
                    base = _LEAP_WORDS[manifestation]
                    words.append((where(ending, element), base, key))
                    if base in _TO_SEGNO and destination.to is not None:
                        linked.link(key, destination.to)
                elif manifestation is FlowManifestation.to_coda:
                    words.append((where(ending, element), "to-coda", key))
                    if destination.to is not None:
                        linked.link(key, destination.to)
                    if destination.after is not None:
                        after = destination.after
                        linked.link(key, f"{after.jump}|{after.to}")
                else:
                    raise ValueError(
                        f"a destination of jump {element.id!r} ({manifestation}) states "
                        "no flow word"
                    )
        else:  # pragma: no cover - the five classes are exhaustive
            raise ValueError(f"{element.role} {element.id!r} states no flow word")
    # Provisional numbers: one per group of linked words.
    numbers: dict[str, int] = {}
    for index, base, key in words:
        number = numbers.setdefault(linked.find(key), len(numbers) + 1)
        rows[index]["flow"].append((base, number))
