"""The skeleton of an edition: its parts, pages, accolades and measures.

The skeleton is the logical structure of one page layout, independent of
any scan of it: one timeline in the unit ``ordinals``, a nested segment line
whose root is the edition and whose levels are, by default, its parts
(files or volumes), pages, accolades and measures. Every page has length 1,
each of its n accolades 1/n, each of an accolade's m measures 1/(n·m), so
adding an accolade or a measure never moves anything above it: page 83,
accolade 3, measure 13 (the third of its accolade's six) of an edition
beginning at page 1 lies at 82 + 2/6 + 2/36. Works and movements are
regions of the root, named by the user's piece identifiers.

A person describes a skeleton in a table, a compressed measure map extended
by the levels above the measure and by piece: :class:`SkeletonTable`.

Levels
------

A :class:`SkeletonLevel` gives a level's name, the table column stating it,
its kind, and the name prefix (optional) and ID key of its items. A table's
levels, from the coarsest, are :data:`DEFAULT_LEVELS` unless it declares its
own: ``part`` (column ``part``, named), ``page`` (``page``, numbered, ID key
``p``), ``accolade`` (``acc``, counted, ``a``) and ``measure`` (``mn``,
``m``), none with a prefix: an item is named by its bare label, the level it
lies on saying what the label counts. The kinds:

- ``named``: a verbatim value written on the item's first row, each value
  once in the item above; items concatenate, the numbering below continuing
  across them. A table using a named level names one on its first row, and
  a row beginning an item of a named level names one of every named level
  used below it.
- ``numbered``, the unit, exactly one level: every item has length 1; its
  number is Arabic (``83``), Roman in either case (``XII``, ``xii``), or
  either in brackets (``[125]``), a number the item does not print
  (inferred; its label is ``125``). Numbers continue across the named
  levels: a row beginning a named item without the unit's column begins at
  the next number, and one writing a later number of the same numeral
  system implies the numbers between. Such a row writing an earlier or
  equal number, or one of another numeral system (Arabic, upper or lower
  case Roman), restarts the numbering, so that front matter ``i`` …
  ``xii`` written as a part of its own may be followed by ``1``; elsewhere
  the numeral system does not change. An implied number continues the
  numeral system and case of the one before it and is printed: brackets
  are never implied.
- ``counted``: an integer from 1, restarting in each item of the level
  above; ``0`` states that the item above has none of this level (the row
  then writes no finer column). The items of one item above share its
  length equally.
- ``measure``, the finest: the measure columns below.

Levels are valid when their names and columns are unique, no column is a
key of the full row but its own (``piece``, the measure keys but the
measure level's ``mn``, the numbered level's ``<column>_inferred``) or
begins with ``_``, exactly one is numbered, the named ones precede it, the counted ones follow it and a
measure level, if any, is the last. A table's columns, every one optional
and in any order, are its levels' columns with ``piece`` after the last
level above the measure and the measure level's ``mn``, ``volta``, ``ts``,
``act_dur``, ``flow`` (:meth:`SkeletonTable.columns_of`). A cell arrives as
a string (from a file) or a typed value; an empty string, a string of
blanks and None are not written. A column counts as present when at least
one row writes it.

Any other column is an **extra column**, such as ``pdf_page`` beside the
printed ``page``: its cells, strings or numbers kept as given, go into the
``meta`` of the skeleton's items. By default a cell states the item its row
stands for (a measure, or an item without items below, such as a page
written ``acc 0``); ``meta_levels`` maps a column to a level instead
(``{"pdf_page": "page"}``), and its cell then states the item of that level
the row lies in, which every row of that item shares; one item takes one
value of a column, written on any of its rows. A column a full row or the
skeleton's ``meta`` uses itself is reserved and refused: ``label``,
``nominal`` and the other measure keys, ``<unit column>_inferred``, a name
beginning with ``_``, ``skeleton`` and ``<unit name>_number``
(``page_number``).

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

The levels a table uses are the named levels whose column is present, the
unit, the counted levels down to the finest whose column is present (a
counted level above it that no row writes has one item in each item above)
and, when a measure column is present, every counted level and the measure
level. Without a measure column, a finest present counted column whose
every value is ``0`` states items of the level above without any of its
level, so the table does not use that level and is the table without the
column. The finest level used decides what a row is (:attr:`SkeletonTable.
level`); ``piece`` never changes it.

Expansion
---------

Rows are in reading order, numbered from 1 as given. A table in which every
row writes the unit's column and every used counted column (down to a
``0``) is keyed: it is sorted, stably, by its named items (in order of first
appearance; a row's are the last named before it as given), the unit's
number and the counted numbers before it is expanded. A table neither in
reading order nor keyed is refused, naming the first row out of order.

1. An unwritten item is the default successor of the one before it: same
   items above, piece and time signature; measure number + 1; actual length
   = nominal length; no repeat sign, no ending. A row without a column of
   the finest level is the next item of that level; without a column of a
   level above, it stays in the item before, unless an item above it
   begins (then: the next unit, counted item 1).
2. A written row states only what differs. A row without ``mn`` is the
   measure right after the row before it: number + 1, 1 at the start of a
   piece (and of the table), and for the first measure of an ending after
   the one before it, the number of the first measure of the first ending.
   A row whose ``mn`` lies beyond that implies the measures between, in the
   items of the measure before them. The number of a measure in an ending
   is a label, as an edition prints it: any number is taken as written,
   also one below or equal to the number before it (a first ending
   numbered 118–123 after measure 119), and the first measure of a later
   ending implies no measures, following the ending before it directly.
   Outside endings, a number below the one before it, or equal to that of
   a measure in an ending before it, puts the row out of reading order.
3. The last counted item written in an item above is its last. Counted
   items before the first written one of their item above, and between
   written ones, are implied: at the finest level as ordinary items, above
   it as items without items below.
4. A unit implied between two written ones is an ordinary item at the
   finest level; above it, it is an item without items below, and a
   ``UserWarning`` names it.
5. A piece runs from the item naming it to the item before the next one
   naming a piece, or to the end. With a measure level, a piece holding a
   measure ends at its last measure: the items after it up to the next
   piece's first item (pages without accolades, accolades without
   measures) belong to none, so that no piece covers pages without its
   music, and the compressed form, which writes ``piece`` only where a
   piece begins, states them as a person writes them. Items before the
   first piece belong to none.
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

:meth:`SkeletonTable.expand_rows` returns one dict per item of the finest
level, in reading order, and one per item without items below:

- one key per level above the measure, in level order: a named level's
  value, the unit's label and ``<column>_inferred`` (bool), a counted
  level's number (``0`` for the level an item has none of); None for a level
  the table does not use or the row does not reach; then ``piece`` (str or
  None). For the default levels: ``part``, ``page``, ``page_inferred``,
  ``acc``, ``piece``.
- with a measure level, in addition: ``mn`` (int), ``label`` (str),
  ``volta`` (int or None), ``ts`` (str or None), ``nominal`` (Fraction or
  None), ``act_dur`` (Fraction or None) and ``flow`` (tuple of canonical
  words, the implicit ``:|`` included); an item without measures has
  ``mn``, ``label``, ``volta``, ``ts``, ``nominal`` and ``act_dur`` None and
  ``flow`` empty.
- one key per extra column, in the order the rows first write them: the
  value of the item the column states, None where it states none.

The compressed form
-------------------

:meth:`SkeletonTable.to_rows` writes only the rows that cannot be predicted
and on each only the cells that are not predicted. A row writes the named
columns of the items beginning on it and the unit's and counted columns of
the items whose first written row it is; a row of an item without items
below writes ``0`` in the column of the level below when that is counted.

- unit finest: a row for the first unit, each unit beginning a named item
  or a piece, each unit whose number does not continue the one before (a
  new numeral system, a restart) and the unit before it, each inferred unit
  and the last.
- counted finest: a row for the first and the last item of every item
  above, each item where a piece begins, every unit without items and
  every other item without items that is the last of its item above or
  begins a piece; every row writes the finest column.
- measure finest: a row for every unit without items and every item
  without items of a counted level above the one just above the measure
  that is the last of its item above or begins a piece (an item just above
  the measure without measures is implied); the first measure of every item
  just above the measure, the first and last measure of every piece (and
  of the measures before the first piece), the measure before one in an
  ending numbered no higher than it, and every measure that is no
  default successor (a split part, an ending, a new time signature, an
  actual length other than the nominal, a flow word other than the
  implicit ``:|``, a number other than the predicted one). The first
  measure of a piece writes ``ts``, as does every change of time signature.
  ``mn`` is written unless the row directly follows the measure written
  before it with the predicted number, begins neither an item just above
  the measure nor a piece, and writes another cell (a row is never empty,
  since a file leaves out a row of blank cells).
- every level: ``piece`` where it begins; the unit in its written form
  (``[125]`` for an inferred page); an extra cell on the row of the item it
  states, or on the first row of the item of its level, after the row's
  other cells; a row holding one is written.

Values are typed: the named and unit columns, ``piece``, ``ts`` and
``flow`` strings (``flow`` the canonical words joined by ``,``), the counted
columns, ``mn`` and ``volta`` integers, ``act_dur`` a Fraction. Where no
counted level lies between the unit and the measure, a unit without
measures (only ever implied) has no row, and re-expanding warns again.

The timeline
------------

:meth:`SkeletonTable.create_timeline` builds the skeleton (unit
``ordinals``, number type fraction). The root and every item with items
below it are segment lines; an item without (a page without accolades, an
accolade without measures, a measure) is a plain timeline of its length,
with no children. IDs: the root's is the table's
:attr:`~SkeletonTable.timeline_id`, fixed when the table is built; an
item's ``<parent>_<key><k>`` for a named level and the measure (k its
position in its parent, from 1), ``<parent>_<key><label>`` for the unit and
``<parent>_<key><n>`` for a counted level (by default ``<root>_<k>``,
``<parent>_p<label>``, ``<page>_a<n>``, ``<accolade>_m<k>``). Names: a named
item's is its value, the others' their label or number after the level's
prefix, if it has one (by default the bare labels: page ``83``, accolade
``3``, measure ``13``, ``8a``, ``9.1``; with a prefix ``"p. "``, ``p. 83``).
An inferred unit carries ``meta`` ``{"<name>_number": "inferred"}``
(``page_number``), every item the values of the extra columns stating it
(``{"pdf_page": "85"}``). The root states the skeleton's levels: its ``meta``
``skeleton`` is the list of the names of the levels the table uses,
outermost first (``["part", "page", "accolade", "measure"]``, ``["page",
"accolade"]`` for a table of accolades without parts); no other timeline
carries it. Pieces are regions of the root named by their identifiers,
each from its first item's start to its last item's end (rule 5).
The regions' and flow-control elements' IDs are minted, in that order,
from a fresh ``IdMinter`` seeded by the root's ID, the finest level's name
and, when they are not the defaults, the levels: every build of a table gives the same IDs, whatever
was built before it (:meth:`SkeletonTable.create_measure_maps` included),
and tables of other roots never share one. A root ID minted from the
table's content changes with every edit of the table, and every ID with it;
a given root ID (``timeline_id``) keeps every ID of the skeleton while the
table's structure stays (a respelled title renames no ID).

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

:meth:`SkeletonTable.from_timeline` reads a skeleton back: the depths below
the root are the levels its ``meta`` ``skeleton`` names, each looked up by
name among the levels given; an item's label is its name without the
level's prefix; every other ``meta`` key of an item is an extra column,
stating items of the level it lies on when one of them has items below
(its ``meta_levels``), else the items the full rows stand for.
"""

from __future__ import annotations

import os
import re
import sys
import warnings
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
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


__all__ = ["DEFAULT_LEVELS", "SkeletonLevel", "SkeletonTable"]

LevelKind = Literal["named", "numbered", "counted", "measure"]
"""How a level's column is read (module docstring, "Levels")."""

_KINDS: tuple[LevelKind, ...] = ("named", "numbered", "counted", "measure")
_MEASURE_COLUMNS = ("mn", "volta", "ts", "act_dur", "flow")
_MEASURE_KEYS = ("mn", "label", "volta", "ts", "nominal", "act_dur", "flow")
_UNIT = TimeUnit.ordinals
_LEVELS_KEY = "skeleton"
"""The root's ``meta`` key naming the skeleton's levels, outermost first."""


@dataclass(frozen=True)
class SkeletonLevel:
    """One level of a skeleton: its items, and the column a table states them in.

    Attributes:
        name: The level's name (``"page"``), in messages and in the ``meta``
            key of an inferred unit (``page_number``).
        column: The table column stating the level (``"acc"``); a measure
            level's is ``mn``.
        kind: How the column is read: ``named``, ``numbered``, ``counted``
            or ``measure`` (module docstring, "Levels").
        prefix: The prefix of the level's items' names (``"p. "`` names a
            page ``p. 83``), or None for names that are the bare labels (the
            default levels'); always None for a named level, whose items are
            named by their values.
        key: The infix of the items' IDs (``"p"``; ``""`` gives
            ``<parent>_<k>``).
        plural: The name's plural, in messages; the name + ``s`` when None.

    Raises:
        ValueError: If the kind is none of the four, the name or column is
            empty, a named level has a prefix, or a measure level's column
            is not ``mn``.

    Examples:
        >>> SkeletonLevel("line", "line", "counted", "l. ", "l").plural
        'lines'
    """

    name: str
    column: str
    kind: LevelKind
    prefix: str | None
    key: str
    plural: str | None = None

    def __post_init__(self) -> None:
        if self.kind not in _KINDS:
            raise ValueError(
                f"Skeleton level {self.name!r}: kind {self.kind!r} is none of "
                f"{', '.join(_KINDS)}"
            )
        if not self.name or not self.column:
            raise ValueError(
                f"Skeleton level {self.name!r}: a level has a name and a column"
            )
        if self.kind == "named" and self.prefix is not None:
            raise ValueError(
                f"Skeleton level {self.name!r}: a named level's items are named by "
                "their values, so it takes no prefix"
            )
        if self.kind == "measure" and self.column != "mn":
            raise ValueError(
                f"Skeleton level {self.name!r}: a measure level's column is mn, not "
                f"{self.column!r}"
            )
        if self.plural is None:
            object.__setattr__(self, "plural", f"{self.name}s")


DEFAULT_LEVELS: tuple[SkeletonLevel, ...] = (
    SkeletonLevel("part", "part", "named", None, ""),
    SkeletonLevel("page", "page", "numbered", None, "p"),
    SkeletonLevel("accolade", "acc", "counted", None, "a"),
    SkeletonLevel("measure", "mn", "measure", None, "m"),
)
"""The levels of a table that declares none: part, page, accolade, measure.

None has a prefix: their items are named by their bare labels.
"""


def _check_levels(levels: Iterable[SkeletonLevel]) -> tuple[SkeletonLevel, ...]:
    """Return *levels* as a tuple if they are valid (module docstring, "Levels").

    Raises:
        ValueError: Naming the first rule broken.
    """
    levels = tuple(levels)
    names: set[str] = set()
    columns: set[str] = set()
    for level in levels:
        if level.name in names:
            raise ValueError(f"Skeleton levels: the name {level.name!r} is given twice")
        names.add(level.name)
    for level in levels:
        if level.column in columns:
            raise ValueError(
                f"Skeleton levels: the column {level.column!r} is given twice"
            )
        columns.add(level.column)
    inferred = {
        f"{level.column}_inferred" for level in levels if level.kind == "numbered"
    }
    for level in levels:
        if level.kind == "measure":
            continue
        why = None
        if level.column in ("piece", *_MEASURE_KEYS):
            why = (
                "piece is no level's, and mn, label, volta, ts, nominal, act_dur and "
                "flow are the measure's keys of a full row"
            )
        elif level.column in inferred:
            why = (
                "a full row states under it whether the number of the numbered "
                "level's item is inferred"
            )
        elif level.column.startswith("_"):
            why = "a column beginning with _ is internal"
        if why is not None:
            raise ValueError(
                f"Skeleton levels: level {level.name!r} takes the column "
                f"{level.column!r}, which is reserved: {why}"
            )
    numbered = [index for index, level in enumerate(levels) if level.kind == "numbered"]
    if len(numbered) != 1:
        raise ValueError(
            "Skeleton levels: exactly one level is numbered (the unit), but "
            f"{len(numbered)} are"
        )
    unit = levels[numbered[0]]
    for index, level in enumerate(levels):
        if level.kind == "named" and index > numbered[0]:
            raise ValueError(
                f"Skeleton levels: the named level {level.name!r} follows the "
                f"numbered level {unit.name!r}; named levels lie above it"
            )
    for index, level in enumerate(levels):
        if level.kind == "counted" and index < numbered[0]:
            raise ValueError(
                f"Skeleton levels: the counted level {level.name!r} precedes the "
                f"numbered level {unit.name!r}; counted levels lie below it"
            )
    for index, level in enumerate(levels):
        if level.kind == "measure" and index != len(levels) - 1:
            raise ValueError(
                f"Skeleton levels: the measure level {level.name!r} is not the last; "
                "a measure level is the finest"
            )
    return levels


def _columns(levels: Sequence[SkeletonLevel]) -> tuple[str, ...]:
    """The columns of a table of valid *levels*, in their written order."""
    above = tuple(level.column for level in levels if level.kind != "measure")
    measure = any(level.kind == "measure" for level in levels)
    return (*above, "piece", *(_MEASURE_COLUMNS if measure else ()))


COLUMNS: tuple[str, ...] = _columns(DEFAULT_LEVELS)
"""The columns of a table of the default levels, in their written order."""


class _Levels:
    """The levels a table declares and those it uses."""

    def __init__(
        self, declared: tuple[SkeletonLevel, ...], used: tuple[SkeletonLevel, ...]
    ) -> None:
        self.declared = declared
        self.used = used
        self.named = tuple(level for level in used if level.kind == "named")
        self.unit = next(level for level in used if level.kind == "numbered")
        self.counted = tuple(level for level in used if level.kind == "counted")
        self.measure = next((level for level in used if level.kind == "measure"), None)
        self.finest = used[-1]
        self.u = len(self.named)  # the unit's index in used

    @classmethod
    def written(
        cls, declared: tuple[SkeletonLevel, ...], cells: Sequence[_Cells]
    ) -> _Levels:
        """The levels a table of the rows read as *cells* uses."""
        columns = {column for cell in cells for column in cell.values}
        measure = tuple(
            level
            for level in declared
            if level.kind == "measure" and columns & set(_MEASURE_COLUMNS)
        )
        counted = [level for level in declared if level.kind == "counted"]
        if not measure:
            written = [i for i, level in enumerate(counted) if level.column in columns]
            finest = written[-1] + 1 if written else 0
            if written and all(
                cell.get(counted[written[-1]].column) in (None, 0) for cell in cells
            ):  # it states only items of the level above without any of it
                finest -= 1
            counted = counted[:finest]
        return cls(
            declared,
            (
                *(
                    level
                    for level in declared
                    if level.kind == "named" and level.column in columns
                ),
                next(level for level in declared if level.kind == "numbered"),
                *counted,
                *measure,
            ),
        )

    @classmethod
    def of_rows(
        cls, declared: tuple[SkeletonLevel, ...], rows: Sequence[Mapping[str, Any]]
    ) -> _Levels:
        """The levels full rows use."""
        return cls(
            declared,
            tuple(
                level
                for level in declared
                if level.kind == "numbered"
                or (level.kind == "measure" and bool(rows) and "mn" in rows[0])
                or (
                    level.kind in ("named", "counted")
                    and any(row[level.column] is not None for row in rows)
                )
            ),
        )

    def above(self, index: int) -> SkeletonLevel:
        """The level above the used level at *index*."""
        return self.used[index - 1]

    def seed_parts(self) -> tuple[object, ...]:
        """What the levels add to a seed: nothing for the defaults."""
        if self.declared == DEFAULT_LEVELS:
            return ()
        return (
            [
                [level.name, level.column, level.kind, level.prefix, level.key]
                for level in self.declared
            ],
        )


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
    """What one row writes, read: its cells by column."""

    row: int
    values: Mapping[str, Any]
    extras: Mapping[str, Any] = field(default_factory=lambda: {})

    def writes(self, column: str) -> bool:
        return column in self.values

    def get(self, column: str) -> Any:
        return self.values.get(column)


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


def _reserved(column: str, levels: Sequence[SkeletonLevel]) -> str | None:
    """Why *column*, no column of a table of *levels*, cannot be an extra one."""
    unit = next(level for level in levels if level.kind == "numbered")
    if column in _MEASURE_KEYS:
        return (
            "mn, label, volta, ts, nominal, act_dur and flow are the measure's keys "
            "of a full row"
        )
    if column == f"{unit.column}_inferred":
        return (
            "a full row states under it whether the number of the numbered level's "
            "item is inferred"
        )
    if column.startswith("_"):
        return "a column beginning with _ is internal"
    if column in (_LEVELS_KEY, f"{unit.name}_number"):
        return f"the skeleton's timelines state {column} in their meta"
    return None


def _extra_value(value: object, row: int, column: str) -> object:
    if isinstance(value, (str, int, float)):
        return value
    raise _refuse(row, column, value, "a string or a number")


def _read_cells(
    row: Mapping[str, Any], index: int, levels: tuple[SkeletonLevel, ...]
) -> _Cells:
    """Read the cells of one row; a key that is no column is an extra column.

    Raises:
        ValueError: If a key that is no column is reserved, or a cell is
            malformed.
    """
    columns = _columns(levels)
    extras: dict[str, Any] = {}
    for key in row:
        if key in columns:
            continue
        why = _reserved(key, levels)
        if why is not None:
            raise ValueError(
                f"Skeleton table row {index}: the column {key!r} is no column of the "
                f"table's levels, and is reserved: {why}"
            )
        if not _blank(row[key]):
            extras[key] = _extra_value(row[key], index, key)
    kinds = {level.column: level for level in levels if level.kind != "measure"}
    read: dict[str, Any] = {}
    for column in columns:
        value = row.get(column)
        if _blank(value):
            continue
        level = kinds.get(column)
        if column == "piece" or (level is not None and level.kind == "named"):
            read[column] = _text(value, index, column)
        elif level is not None and level.kind == "numbered":
            if isinstance(value, int) and not isinstance(value, bool) and value >= 0:
                read[column] = _PageNumber(value, "arabic")
                continue
            number = _page_number(value.strip()) if isinstance(value, str) else None
            if number is None:
                raise _refuse(
                    index,
                    column,
                    value,
                    f"a {level.name} number (Arabic or Roman, optionally in brackets)",
                )
            read[column] = number
        elif level is not None:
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
    return _Cells(row=index, values=read, extras=extras)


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


def _out_of_order(row: int, what: str, levels: _Levels) -> ValueError:
    keys = [levels.unit.column, *(level.column for level in levels.counted)]
    written = keys[0] if len(keys) == 1 else f"{', '.join(keys[:-1])} and {keys[-1]}"
    return ValueError(
        f"Skeleton table row {row} is out of reading order: {what}. A table not in "
        f"reading order writes {written} on every row and is then sorted"
    )


def _keyed(cell: _Cells, levels: _Levels) -> bool:
    """Whether a row writes the unit and every counted column down to a ``0``."""
    if not cell.writes(levels.unit.column):
        return False
    for level in levels.counted:
        if not cell.writes(level.column):
            return False
        if cell.get(level.column) == 0:
            return True
    return True


def _sorted_keyed(cells: list[_Cells], levels: _Levels) -> list[_Cells]:
    """Sort a keyed table by its named items, unit and counted numbers, stably."""
    ranks: dict[tuple[int, tuple[object, ...]], int] = {}
    named: list[object] = [None] * len(levels.named)
    keys: list[tuple[int, ...]] = []
    for cell in cells:
        for depth, level in enumerate(levels.named):
            if cell.writes(level.column):
                named[depth] = cell.get(level.column)
        key = [
            ranks.setdefault((depth, tuple(named[: depth + 1])), len(ranks))
            for depth in range(len(named))
        ]
        key.append(cell.get(levels.unit.column).value)
        for level in levels.counted:
            key.append(cell.get(level.column))
            if key[-1] == 0:
                break
        keys.append(tuple(key))
    order = sorted(range(len(cells)), key=lambda index: keys[index])
    return [cells[index] for index in order]


def _capitalized(text: str) -> str:
    return text[:1].upper() + text[1:]


class _Expander:
    """Expand a table's rows, one at a time, into its items."""

    def __init__(self, levels: _Levels) -> None:
        self.levels = levels
        self.items: list[dict[str, Any]] = []
        self.named: list[str | None] = [None] * len(levels.named)
        self.seen: dict[tuple[int, tuple[str | None, ...]], set[str]] = {}
        self.unit: _PageNumber | None = None
        self.counts: list[int | None] = [None] * len(levels.counted)
        self.piece: str | None = None
        self.pieces: set[str] = set()
        self.ts: str | None = None
        self.previous: int | None = None  # index of the last measure

    # -- items --------------------------------------------------------------

    def _item(self, row: int | None, stop: int | None = None) -> dict[str, Any]:
        """An item at the current position; *stop* the used level it has none of."""
        levels = self.levels
        assert self.unit is not None
        item: dict[str, Any] = {}
        for level in levels.declared:
            if level.kind == "named":
                item[level.column] = (
                    self.named[levels.named.index(level)]
                    if level in levels.named
                    else None
                )
            elif level.kind == "numbered":
                item[level.column] = self.unit.label
                item[f"{level.column}_inferred"] = self.unit.inferred
            elif level.kind == "counted":
                if level not in levels.counted:
                    item[level.column] = None
                    continue
                position = levels.used.index(level)
                item[level.column] = (
                    self.counts[levels.counted.index(level)]
                    if stop is None or position < stop
                    else 0 if position == stop else None
                )
        item["piece"] = self.piece
        if levels.measure is not None:
            item.update(dict.fromkeys(_MEASURE_KEYS[:-1]), flow=[])
        item["_row"] = row
        return item

    def _measure(self, base: Mapping[str, Any], **values: Any) -> dict[str, Any]:
        measure = dict(base)
        measure.update(values)
        measure["flow"] = list(values.get("flow", []))
        return measure

    def _label(self, index: int) -> str:
        """The label of the item above the counted level at *index*."""
        if index == 0:
            assert self.unit is not None
            return self.unit.label
        return str(self.counts[index - 1])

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

    def _check_named(self, cells: _Cells) -> bool:
        """Check the named items a row begins; return whether it begins one."""
        named = self.levels.named
        begun = [i for i, level in enumerate(named) if cells.writes(level.column)]
        if not begun:
            return False
        values = list(self.named[: begun[0]])
        for depth in range(begun[0], len(named)):
            level = named[depth]
            if not cells.writes(level.column):
                upper = named[begun[0]]
                raise ValueError(
                    f"Skeleton table row {cells.row} begins {upper.name} "
                    f"{cells.get(upper.column)!r} but names no {level.name}: a row "
                    f"beginning a {upper.name} names its {level.name} too"
                )
            value = cells.get(level.column)
            seen = self.seen.setdefault((depth, tuple(values)), set())
            if value in seen:
                raise ValueError(
                    f"Skeleton table row {cells.row}, column {level.column}: "
                    f"{level.name} {value!r} is written twice; a {level.name} is "
                    "written once, on its first row"
                )
            seen.add(value)
            values.append(value)
        return True

    def add(self, cells: _Cells) -> None:
        levels = self.levels
        k = cells.row
        begins = self._check_named(cells)
        piece = cells.get("piece")
        if piece is not None and piece in self.pieces:
            raise ValueError(
                f"Skeleton table row {k}, column piece: piece {piece!r} is "
                "written twice; a piece is written once, on its first item"
            )
        zero = any(cells.get(level.column) == 0 for level in levels.counted)
        measure_row = levels.measure is not None and not zero
        previous = self.items[self.previous] if self.previous is not None else None
        same_group = measure_row and previous is not None and piece is None
        ending_start = same_group and self._ending_start(
            cells.get("volta"), previous or {}
        )
        if same_group and cells.writes("mn"):
            assert previous is not None
            self._fill_measures(cells, previous, ending_start)

        new_unit = self._next_unit(cells, begins)
        for depth, level in enumerate(levels.named):
            if cells.writes(level.column):
                self.named[depth:] = [
                    cells.get(lower.column) for lower in levels.named[depth:]
                ]
                break
        if levels.finest is levels.unit:
            assert new_unit is not None
            self.unit = new_unit
            self._begin_piece(cells)
            self.items.append(self._item(k))
            return
        begun = new_unit is not None
        if new_unit is not None:
            self.unit = new_unit
        for index, level in enumerate(levels.counted):
            value = cells.get(level.column)
            if value == 0:
                self._without(cells, index, begun)
                return
            begun = self._next_count(cells, index, value, begun)
        self._begin_piece(cells)
        if levels.measure is None:
            self.items.append(self._item(k))
            return
        self._add_measure(cells, previous if same_group else None, ending_start)

    def _fill_measures(
        self, cells: _Cells, previous: Mapping[str, Any], ending_start: bool
    ) -> None:
        """Insert the measures a written number implies after the measure before it.

        The number of a measure in an ending is its label (rule 2): any number
        is taken as written, and only a number beyond the one after the measure
        before it implies the measures between, unless the measure begins a
        later ending, which follows the ending before it directly. Outside
        endings, a number below the one before it, or the same number after
        a measure in an ending, puts the row out of reading order.
        """
        mn, volta = cells.get("mn"), cells.get("volta")
        assert mn is not None and self.previous is not None
        k = cells.row
        if volta is None and mn < previous["mn"]:
            raise _out_of_order(
                k,
                f"measure {mn} follows measure {previous['mn']} of piece "
                f"{previous['piece']!r}",
                self.levels,
            )
        if volta is None and mn == previous["mn"] and previous["volta"] is not None:
            raise _out_of_order(
                k,
                f"measure {mn} follows measure {previous['mn']} in ending "
                f"{previous['volta']}",
                self.levels,
            )
        if ending_start:
            return
        missing = range(previous["mn"] + 1, mn)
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

    def _next_unit(self, cells: _Cells, begins: bool) -> _PageNumber | None:
        """Return the unit the row begins, None if it stays in it; add implied units.

        *begins* says whether the row begins a named item.
        """
        levels = self.levels
        unit = levels.unit
        finest = levels.finest is unit
        current = self.unit
        page: _PageNumber | None = cells.get(unit.column)
        if page is not None:
            if current is None:
                return page
            if begins and (
                page.system != current.system or page.value <= current.value
            ):
                return page
            if page.system != current.system:
                named = [level for level in levels.declared if level.kind == "named"]
                hint = (
                    f"write the new numbering as a {named[-1].name} of its own"
                    if named
                    else "only a named level restarts the numbering"
                )
                raise ValueError(
                    f"Skeleton table row {cells.row}, column {unit.column}: "
                    f"{unit.name} {page.written} follows {unit.name} {current.written} "
                    f"in another numeral system; {hint}"
                )
            if page.value < current.value:
                raise _out_of_order(
                    cells.row,
                    f"{unit.name} {page.label} follows {unit.name} {current.label}",
                    levels,
                )
            if page.value == current.value:
                if finest:
                    raise _out_of_order(
                        cells.row, f"{unit.name} {page.label} is written twice", levels
                    )
                return None
            below = None if finest else levels.used[levels.u + 1]
            for value in range(current.value + 1, page.value):
                self.unit = _PageNumber(value, current.system)
                if below is None:
                    self.items.append(self._item(None))
                    continue
                _warn(
                    f"{_capitalized(unit.name)} {self.unit.label} is not written: it "
                    f"lies between {unit.plural} {current.label} and {page.label}, and "
                    f"is expanded as a {unit.name} without {below.plural}"
                )
                self._without_items(levels.u + 1, None)
            return page
        if current is None:
            return _PageNumber(1, "arabic")
        if begins or finest:
            return current.following()
        return None

    def _without_items(self, stop: int, row: int | None) -> None:
        """Add an item without items of the used level at *stop*."""
        first = stop - self.levels.u - 1  # the counted index of that level
        if 0 <= first < len(self.counts):
            self.counts[first:] = [0] + [None] * (len(self.counts) - first - 1)
        self.items.append(self._item(row, stop))

    def _without(self, cells: _Cells, index: int, begun: bool) -> None:
        """Read a row writing ``0`` for the counted level at *index*."""
        levels = self.levels
        level = levels.counted[index]
        position = levels.u + 1 + index
        parent = levels.above(position)
        k = cells.row
        if not begun:
            if self.counts[index] == 0:
                raise _out_of_order(
                    k, f"{parent.name} {self._label(index)} is written twice", levels
                )
            raise ValueError(
                f"Skeleton table row {k}, column {level.column}: {level.column} 0 "
                f"states a {parent.name} without {level.plural}, but {parent.name} "
                f"{self._label(index)} has {level.plural}"
            )
        counted = [lower for lower in levels.declared if lower.kind == "counted"]
        after = counted.index(level) + 1
        lower_levels = counted[after:]
        owners = {lower.column: lower.name for lower in lower_levels}
        if levels.measure is not None:
            owners.update(dict.fromkeys(_MEASURE_COLUMNS, levels.measure.name))
        written = [column for column in owners if cells.writes(column)]
        if written:
            raise ValueError(
                f"Skeleton table row {k}: a {parent.name} without {level.plural} "
                f"({level.column} 0) holds no {owners[written[0]]}, but the row writes "
                f"{written[0]}"
            )
        self._begin_piece(cells)
        self._without_items(position, k)

    def _next_count(
        self, cells: _Cells, index: int, value: int | None, begun: bool
    ) -> bool:
        """Place the row in the counted level at *index*; add the items it implies.

        Returns:
            Whether the row begins an item of the level.
        """
        levels = self.levels
        level = levels.counted[index]
        position = levels.u + 1 + index
        parent = levels.above(position)
        finest = level is levels.finest
        k = cells.row
        current = self.counts[index]
        if begun:
            number, start = value or 1, 1
        else:
            assert current is not None
            if current == 0:
                raise ValueError(
                    f"Skeleton table row {k}: {parent.name} {self._label(index)} is a "
                    f"{parent.name} without {level.plural} ({level.column} 0), and the "
                    "row lies on it"
                )
            if value is None:
                number = current + 1 if finest else current
            else:
                number = value
                if number < current or (number == current and finest):
                    raise _out_of_order(
                        k,
                        f"{level.name} {number} of {parent.name} {self._label(index)} "
                        f"follows {level.name} {current}",
                        levels,
                    )
            start = current + 1
        for implied in range(start, number):
            self.counts[index] = implied
            if finest:
                self.items.append(self._item(None))
            else:
                self._without_items(position + 1, None)
        self.counts[index] = number
        return begun or number != current

    def _begin_piece(self, cells: _Cells) -> None:
        piece = cells.get("piece")
        if piece is not None:
            self.piece = piece
            self.pieces.add(piece)

    def _add_measure(
        self, cells: _Cells, previous: Mapping[str, Any] | None, ending_start: bool
    ) -> None:
        volta = cells.get("volta")
        if cells.writes("mn"):
            number = cells.get("mn")
        elif previous is None:
            number = 1
        elif ending_start:
            assert volta is not None
            number = self._first_of_endings(volta)
        else:
            number = previous["mn"] + 1
        if ending_start:
            assert self.previous is not None
            closing = self.items[self.previous]["flow"]
            if (":|", 1) not in closing:
                closing.append((":|", 1))
        if cells.writes("ts"):
            self.ts = cells.get("ts")
        nominal = _nominal(self.ts)
        act_dur = cells.get("act_dur")
        item = self._item(cells.row)
        item.update(
            mn=number,
            volta=volta,
            ts=self.ts,
            nominal=nominal,
            act_dur=act_dur if act_dur is not None else nominal,
            flow=list(cells.get("flow") or ()),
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


def _public(items: Iterable[dict[str, Any]], levels: _Levels) -> list[dict[str, Any]]:
    """The full rows of *items*: internal keys dropped, flow as canonical words."""
    rows = []
    for item in items:
        row = {key: value for key, value in item.items() if not key.startswith("_")}
        if levels.measure is not None:
            row["flow"] = tuple(_word_text(word) for word in row["flow"])
        rows.append(row)
    return rows


def _expand(
    rows: Iterable[Mapping[str, Any]],
    declared: Iterable[SkeletonLevel],
    meta_levels: Mapping[str, str] | None = None,
) -> tuple[_Levels, list[dict[str, Any]]]:
    checked = _check_levels(declared)
    cells = [
        _read_cells(row, index, checked) for index, row in enumerate(rows, start=1)
    ]
    levels = _Levels.written(checked, cells)
    extras = list(dict.fromkeys(key for cell in cells for key in cell.extras))
    depths = _meta_depths(meta_levels or {}, levels, extras)
    if not cells:
        return levels, []
    for level in levels.named:
        if not cells[0].writes(level.column):
            first = next(cell for cell in cells if cell.writes(level.column))
            raise ValueError(
                f"Skeleton table row 1 names no {level.name}, but row {first.row} "
                f"names {level.name} {first.get(level.column)!r}: a table with "
                f"{level.plural} names one on its first row"
            )
    if all(_keyed(cell, levels) for cell in cells):
        cells = _sorted_keyed(cells, levels)
    expander = _Expander(levels)
    for cell in cells:
        expander.add(cell)
    items = expander.items
    if levels.measure is not None:
        _end_pieces_at_measures(items)
        _label_measures(items)
        _canonical_flow(items)
    _carry_extras(items, levels, cells, depths)
    return levels, items


def _meta_depths(
    meta_levels: Mapping[str, str], levels: _Levels, extras: Sequence[str]
) -> dict[str, int | None]:
    """The used level of each extra column, by index; None for the row's item.

    Raises:
        ValueError: If *meta_levels* names a column of the levels, a level
            they do not declare, or one the table does not use for a column
            it writes.
    """
    columns = _columns(levels.declared)
    named = {level.name: level for level in levels.declared}
    for column, name in meta_levels.items():
        if column in columns:
            raise ValueError(
                f"Skeleton table meta_levels: {column!r} is a column of the table's "
                "levels, not an extra column"
            )
        if name not in named:
            raise ValueError(
                f"Skeleton table meta_levels: the column {column!r} names the level "
                f"{name!r}, which the levels do not declare: {list(named)}"
            )
        if column in extras and named[name] not in levels.used:
            raise ValueError(
                f"Skeleton table meta_levels: the column {column!r} names the level "
                f"{name!r}, which the table does not use"
            )
    return {
        column: (
            None
            if column not in meta_levels
            else levels.used.index(named[meta_levels[column]])
        )
        for column in extras
    }


def _item_label(item: Mapping[str, Any], level: SkeletonLevel) -> object:
    return item["label"] if level.kind == "measure" else item[level.column]


def _carry_extras(
    items: Sequence[dict[str, Any]],
    levels: _Levels,
    cells: Sequence[_Cells],
    depths: Mapping[str, int | None],
) -> None:
    """Give every item its extra columns' values, in place (module docstring).

    Raises:
        ValueError: If a row writes a column of a level it does not reach, or
            a second value of a column in one item of its level.
    """
    if not depths:
        return
    paths = _paths(items, levels)
    written = {cell.row: cell.extras for cell in cells if cell.extras}
    values: dict[str, dict[tuple[object, ...], object]] = {c: {} for c in depths}
    for index, item in enumerate(items):
        extras = written.get(item["_row"]) if item["_row"] is not None else None
        for column, value in (extras or {}).items():
            depth = depths[column]
            path = paths[index]
            if depth is not None and len(path) <= depth:
                raise ValueError(
                    f"Skeleton table row {item['_row']}, column {column}: the row "
                    f"lies on no {levels.used[depth].name}, whose meta the column "
                    "states"
                )
            key = path if depth is None else path[: depth + 1]
            held = values[column]
            if key in held and held[key] != value:
                assert depth is not None
                level = levels.used[depth]
                raise ValueError(
                    f"Skeleton table row {item['_row']}, column {column}: "
                    f"{level.name} {_item_label(item, level)} states {held[key]!r} "
                    f"already; a {level.name} states one {column}"
                )
            held[key] = value
    for index, item in enumerate(items):
        path = paths[index]
        for column, depth in depths.items():
            key = path if depth is None else path[: depth + 1]
            item[column] = (
                values[column].get(key) if depth is None or len(path) > depth else None
            )


def _standard_keys(levels: _Levels) -> set[str]:
    """The keys of a full row but its extra columns."""
    return {
        *(level.column for level in levels.declared if level.kind != "measure"),
        f"{levels.unit.column}_inferred",
        "piece",
        *_MEASURE_KEYS,
    }


def _extra_depths(
    rows: Sequence[Mapping[str, Any]],
    levels: _Levels,
    meta_levels: Mapping[str, str],
) -> dict[str, int | None]:
    """Each extra column of full rows and its used level's index (None: the row's)."""
    standard = _standard_keys(levels)
    named = {level.name: index for index, level in enumerate(levels.used)}
    return {
        column: named[meta_levels[column]] if column in meta_levels else None
        for column in (rows[0] if rows else {})
        if column not in standard
    }


def _normal_meta_levels(
    rows: Sequence[Mapping[str, Any]],
    levels: _Levels,
    meta_levels: Mapping[str, str],
) -> dict[str, str]:
    """The levels of the extra columns that lie on items with items below.

    A column given the finest level, or whose every item holding a value
    has no items below, states the same as one given none: its values lie
    on the items the full rows stand for.

    Raises:
        ValueError: If *meta_levels* names a level the table does not use for
            one of its extra columns.
    """
    used = [level.name for level in levels.used]
    for column, name in meta_levels.items():
        if rows and column in rows[0] and name not in used:
            raise ValueError(
                f"Skeleton table meta_levels: the column {column!r} names the level "
                f"{name!r}, which the table does not use"
            )
    paths = _paths(rows, levels)
    normal: dict[str, str] = {}
    for column, depth in _extra_depths(rows, levels, meta_levels).items():
        if depth is None:
            continue
        if any(
            row[column] is not None and len(path) > depth + 1
            for row, path in zip(rows, paths, strict=True)
        ):
            normal[column] = levels.used[depth].name
    return normal


def _end_pieces_at_measures(items: Sequence[dict[str, Any]]) -> None:
    """End every piece holding a measure at its last measure, in place (rule 5).

    The items after a piece's last measure up to the next piece's first item
    hold no measure, and belong to no piece.
    """
    last: dict[str, int] = {}
    for index, item in enumerate(items):
        if item["piece"] is not None and item["mn"] is not None:
            last[item["piece"]] = index
    for index, item in enumerate(items):
        if item["piece"] in last and index > last[item["piece"]]:
            item["piece"] = None


# endregion

# region Compression


def _written_unit(row: Mapping[str, Any], unit: SkeletonLevel) -> str:
    label = row[unit.column]
    return f"[{label}]" if row[f"{unit.column}_inferred"] else label


def _paths(
    rows: Sequence[Mapping[str, Any]], levels: _Levels
) -> list[tuple[object, ...]]:
    """Each row's item address: one key per used level the row reaches.

    A row of an item without items below it stops at that item.
    """
    paths: list[tuple[object, ...]] = []
    for index, row in enumerate(rows):
        path: list[object] = []
        for level in levels.used:
            if level.kind == "measure":
                if row["mn"] is None:
                    break
                path.append(index)
                continue
            value = row[level.column]
            if level.kind == "counted" and not value:
                break
            path.append(value)
        paths.append(tuple(path))
    return paths


class _Writer:
    """The cells of the levels above the finest a compressed row writes."""

    def __init__(
        self,
        rows: Sequence[Mapping[str, Any]],
        levels: _Levels,
        extras: Mapping[str, int | None],
    ) -> None:
        self.rows = rows
        self.levels = levels
        self.paths = _paths(rows, levels)
        self.written: set[tuple[object, ...]] = set()
        self.extras = extras

    def _extra_cells(self, index: int) -> dict[str, Any]:
        """The extra cells the row writes: its item's, and those of the items
        of a level above whose first row it is."""
        row = self.rows[index]
        return {
            column: row[column]
            for column, depth in self.extras.items()
            if row[column] is not None and (depth is None or self.begins(index, depth))
        }

    def carries(self, index: int) -> bool:
        """Whether the row writes an extra cell, and so is written."""
        return bool(self._extra_cells(index))

    def with_extras(self, index: int, out: dict[str, Any]) -> dict[str, Any]:
        """*out* with the row's extra cells after its other cells."""
        out.update(self._extra_cells(index))
        return out

    def begins(self, index: int, depth: int) -> bool:
        """Whether the row begins an item of the used level at *depth*."""
        paths = self.paths
        return index == 0 or paths[index - 1][: depth + 1] != paths[index][: depth + 1]

    def last(self, index: int, depth: int) -> bool:
        """Whether the row's item at *depth* is the last of its item above."""
        paths = self.paths
        return (
            index + 1 == len(paths) or paths[index + 1][:depth] != paths[index][:depth]
        )

    def head(self, index: int, upto: int) -> dict[str, Any]:
        """The cells of the items above *upto* whose first written row this is."""
        row, path = self.rows[index], self.paths[index]
        out: dict[str, Any] = {}
        for depth in range(min(upto, len(path))):
            node = path[: depth + 1]
            if node in self.written:
                continue
            self.written.add(node)
            level = self.levels.used[depth]
            out[level.column] = (
                _written_unit(row, level)
                if level.kind == "numbered"
                else row[level.column]
            )
        return out


def _piece_begins(rows: Sequence[Mapping[str, Any]], index: int) -> bool:
    row = rows[index]
    return row["piece"] is not None and (
        index == 0 or row["piece"] != rows[index - 1]["piece"]
    )


def _continues(
    previous: Mapping[str, Any], row: Mapping[str, Any], unit: SkeletonLevel
) -> bool:
    """Whether *row*'s unit number is the one after *previous*'s."""
    before = _page_number(previous[unit.column])
    after = _page_number(row[unit.column])
    assert before is not None and after is not None
    return after.system == before.system and after.value == before.value + 1


def _compress_units(
    rows: Sequence[Mapping[str, Any]],
    levels: _Levels,
    extras: Mapping[str, int | None],
) -> list[dict[str, Any]]:
    unit = levels.unit
    writer = _Writer(rows, levels, extras)
    written: list[dict[str, Any]] = []
    for index, row in enumerate(rows):
        previous = rows[index - 1] if index else None
        piece = _piece_begins(rows, index)
        if not (
            previous is None
            or any(writer.begins(index, depth) for depth in range(levels.u))
            or piece
            or row[f"{unit.column}_inferred"]
            or writer.carries(index)
            or index == len(rows) - 1
            or not _continues(previous, row, unit)
            or not _continues(row, rows[index + 1], unit)
        ):
            continue
        out = writer.head(index, levels.u + 1)
        if piece:
            out["piece"] = row["piece"]
        written.append(writer.with_extras(index, out))
    return written


def _compress_counted(
    rows: Sequence[Mapping[str, Any]],
    levels: _Levels,
    extras: Mapping[str, int | None],
) -> list[dict[str, Any]]:
    finest = len(levels.used) - 1
    writer = _Writer(rows, levels, extras)
    written: list[dict[str, Any]] = []
    for index, row in enumerate(rows):
        piece = _piece_begins(rows, index)
        depth = len(writer.paths[index])
        if depth <= finest:  # an item without items below
            if not (
                depth - 1 == levels.u
                or writer.last(index, depth - 1)
                or piece
                or writer.carries(index)
            ):
                continue
            out = writer.head(index, depth)
            out[levels.used[depth].column] = 0
        else:
            if not (
                writer.begins(index, finest - 1)
                or writer.last(index, finest)
                or piece
                or writer.carries(index)
                or any(writer.begins(index, d) for d in range(levels.u))
            ):
                continue
            out = writer.head(index, finest)
            out[levels.finest.column] = row[levels.finest.column]
        if piece:
            out["piece"] = row["piece"]
        written.append(writer.with_extras(index, out))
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


def _compress_measures(
    rows: Sequence[Mapping[str, Any]],
    levels: _Levels,
    extras: Mapping[str, int | None],
) -> list[dict[str, Any]]:
    finest = len(levels.used) - 1
    writer = _Writer(rows, levels, extras)
    paths = writer.paths
    measures = [index for index, path in enumerate(paths) if len(path) > finest]
    last_in_group: set[int] = set()
    first_in_group: set[int] = set()
    before_label: set[int] = set()  # followed by an ending numbered no higher
    for position, index in enumerate(measures):
        before = rows[measures[position - 1]] if position else None
        after = rows[measures[position + 1]] if position + 1 < len(measures) else None
        if before is None or before["piece"] != rows[index]["piece"]:
            first_in_group.add(index)
        if after is None or after["piece"] != rows[index]["piece"]:
            last_in_group.add(index)
        elif after["volta"] is not None and after["mn"] <= rows[index]["mn"]:
            before_label.add(index)  # the ending's number implies no measure

    written: list[dict[str, Any]] = []
    previous_measure: Mapping[str, Any] | None = None
    previous_written: int | None = None  # index of the row last written
    previous_accolade: tuple[object, ...] | None = None
    ending_first: int = 0
    for index, row in enumerate(rows):
        piece = _piece_begins(rows, index)
        depth = len(paths[index])
        if depth <= finest:  # an item without items below
            if depth == finest:  # without measures: implied before a later item
                continue
            if not (
                depth - 1 == levels.u
                or writer.last(index, depth - 1)
                or piece
                or writer.carries(index)
            ):
                continue
            out = writer.head(index, depth)
            out[levels.used[depth].column] = 0
            if piece:
                out["piece"] = row["piece"]
            written.append(writer.with_extras(index, out))
            previous_written = index
            continue
        accolade = paths[index][:finest]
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
            or index in before_label
            or writer.carries(index)
            or any(writer.begins(index, d) for d in range(levels.u))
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
        out = writer.head(index, finest)
        if piece:
            out["piece"] = row["piece"]
        follows = (
            previous_written is not None
            and previous_written == _previous_measure(paths, index, finest)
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
        writer.with_extras(index, out)
        if not out:  # a row writes a cell: a file drops an empty one
            out["mn"] = row["mn"]
        written.append(out)
        previous_written = index
    return written


def _previous_measure(
    paths: Sequence[tuple[object, ...]], index: int, finest: int
) -> int | None:
    """The measure before *index*, or the item without items written between."""
    for before in range(index - 1, -1, -1):
        if len(paths[before]) > finest or len(paths[before]) < finest:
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
class _Node:
    """One item of a skeleton: its level, place, ID, name and items."""

    level: SkeletonLevel | None  # None for the root
    first: int  # the index of its first row
    children: list[_Node] = field(default_factory=lambda: [])
    start: Fraction = Fraction(0)
    length: Fraction = Fraction(0)
    id: str = ""
    name: str | None = None


@dataclass
class _Layout:
    """Where every item of a table lies on the skeleton, and its ID."""

    root: _Node
    starts: list[Fraction]
    lengths: list[Fraction]
    ids: list[str]
    length: Fraction


def _units(node: _Node) -> int:
    """The number of units in a named item (or the root)."""
    return sum(
        (
            1
            if child.level is not None and child.level.kind == "numbered"
            else _units(child)
        )
        for child in node.children
    )


def _layout(
    rows: Sequence[Mapping[str, Any]], levels: _Levels, root_id: str
) -> _Layout:
    """Lay a table's items out: the units one after another, each 1 long, and
    every counted item and measure an equal share of its item above."""
    paths = _paths(rows, levels)
    root = _Node(None, 0, id=root_id)
    deepest: list[_Node] = []
    for index, path in enumerate(paths):
        node = root
        for depth in range(len(path)):
            if index and paths[index - 1][: depth + 1] == path[: depth + 1]:
                node = node.children[-1]
            else:
                child = _Node(levels.used[depth], index)
                node.children.append(child)
                node = child
        deepest.append(node)

    def place(node: _Node) -> None:
        position = node.start
        n = len(node.children)
        for k, child in enumerate(node.children, start=1):
            level = child.level
            assert level is not None
            row = rows[child.first]
            if level.kind in ("named", "numbered"):
                child.start = position
                child.length = Fraction(_units(child) if level.kind == "named" else 1)
                position += child.length
            else:
                child.length = node.length / n
                child.start = node.start + (k - 1) * child.length
            if level.kind == "named":
                suffix, child.name = str(k), row[level.column]
            elif level.kind == "numbered":
                suffix = row[level.column]
                child.name = f"{level.prefix or ''}{suffix}"
            elif level.kind == "counted":
                suffix = str(row[level.column])
                child.name = f"{level.prefix or ''}{suffix}"
            else:
                suffix, child.name = str(k), f"{level.prefix or ''}{row['label']}"
            child.id = f"{node.id}_{level.key}{suffix}"
            place(child)

    root.length = Fraction(_units(root))
    place(root)
    return _Layout(
        root,
        [node.start for node in deepest],
        [node.length for node in deepest],
        [node.id for node in deepest],
        root.length,
    )


def _coordinate(value: Fraction) -> Coordinate:
    return Coordinate(value, _UNIT, number_type=NumberType.fraction)


# endregion


class SkeletonTable:
    """The table of an edition's skeleton: parts, pages, accolades, measures.

    An immutable expansion of a compressed table; the module docstring
    defines the levels, the columns, the rules, the full rows and the
    compressed form. Build one with :meth:`from_rows`, :meth:`from_timeline`
    or :class:`~timetoalign.loader.tabular.SkeletonTableLoader`. Two tables
    are equal when their levels, full rows and :attr:`meta_levels` are; the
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
        >>> skeleton.meta
        {'skeleton': ['page', 'accolade', 'measure']}
        >>> page = next(skeleton.iter_segments())[2]
        >>> accolade = list(page.iter_segments())[1][2]
        >>> page.name, accolade.name, list(accolade.iter_segments())[0][2].name
        ('1', '2', '9')
        >>> SkeletonTable.from_timeline(skeleton, table.create_measure_maps()) == table
        True

        A table of its own levels, pages and their lines:

        >>> lines = (
        ...     SkeletonLevel("page", "page", "numbered", "p. ", "p"),
        ...     SkeletonLevel("line", "line", "counted", "l. ", "l"),
        ... )
        >>> SkeletonTable.columns_of(lines)
        ('page', 'line', 'piece')
        >>> table = SkeletonTable.from_rows(
        ...     [{"page": "1", "line": "4"}], levels=lines, timeline_id="poem"
        ... )
        >>> table.level, [row["line"] for row in table.expand()]
        ('line', [1, 2, 3, 4])
        >>> poem = table.create_timeline()
        >>> page = next(poem.iter_segments())[2]
        >>> poem.meta, [line.name for _, _, line in page.iter_segments()]
        ({'skeleton': ['page', 'line']}, ['l. 1', 'l. 2', 'l. 3', 'l. 4'])
    """

    @classmethod
    def columns_of(
        cls, levels: Iterable[SkeletonLevel] = DEFAULT_LEVELS
    ) -> tuple[str, ...]:
        """Return the columns of a table of *levels*, in their written order.

        Args:
            levels: The levels, from the coarsest.

        Returns:
            The levels' columns, ``piece`` after the last level above the
            measure, then the measure columns if there is a measure level.

        Raises:
            ValueError: If the levels are not valid (module docstring).
        """
        return _columns(_check_levels(levels))

    @classmethod
    def expand_rows(
        cls,
        rows: Iterable[Mapping[str, Any]],
        *,
        levels: Iterable[SkeletonLevel] = DEFAULT_LEVELS,
        meta_levels: Mapping[str, str] | None = None,
    ) -> list[dict[str, Any]]:
        """Expand table rows into their full rows (module docstring).

        Args:
            rows: The rows, each a mapping of column names to cells.
            levels: The table's levels, from the coarsest.
            meta_levels: The extra columns stating items of a level above the
                row's item, each mapped to that level's name (``{"pdf_page":
                "page"}``); every other extra column states the row's item.

        Returns:
            One full row per item of the finest level and per item without
            items below.

        Raises:
            ValueError: If the levels are not valid, a key that is no column
                is reserved, *meta_levels* name a column of the levels or a
                level the table does not use, a cell is malformed, a row
                writes an extra column of a level it does not reach or a
                second value of it in one item, a named item or piece is written twice,
                the rows are out of reading order and the table is not keyed,
                an item stated to have no items holds one, or flow words
                cannot be paired.

        Warns:
            UserWarning: For every unit implied between two written ones
                when the unit is not the finest level.
        """
        used, items = _expand(rows, levels, meta_levels)
        return _public(items, used)

    @classmethod
    def from_rows(
        cls,
        rows: Iterable[Mapping[str, Any]],
        *,
        levels: Iterable[SkeletonLevel] = DEFAULT_LEVELS,
        meta_levels: Mapping[str, str] | None = None,
        timeline_id: str | None = None,
        seed: int | None = None,
    ) -> SkeletonTable:
        """Build a table from its rows (compressed or full, as a person writes them).

        Args:
            rows: The rows, as :meth:`expand_rows` takes them.
            levels: The table's levels, from the coarsest.
            meta_levels: As :meth:`expand_rows` takes them.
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
        used, items = _expand(rows, levels, meta_levels)
        return cls(
            _public(items, used),
            levels=used.declared,
            meta_levels=meta_levels,
            timeline_id=timeline_id,
            seed=seed,
        )

    @classmethod
    def from_timeline(
        cls,
        timeline: Timeline,
        measure_maps: Mapping[Any, MeasureMap] | Iterable[MeasureMap] | None = None,
        *,
        levels: Iterable[SkeletonLevel] = DEFAULT_LEVELS,
    ) -> SkeletonTable:
        """Read a skeleton back into its table.

        The root's ``meta`` ``skeleton`` names the levels used, outermost
        first, each looked up by name in *levels*: the root's segments are
        items of the first, theirs of the second, and so on. Labels come
        from the items' names, without their level's prefix where it has
        one: the units' labels, and the measures' (and with them numbers and
        endings); inferred units from their ``meta``, counted numbers from
        the items' positions, pieces from the root's regions, flow words
        from its flow control, and time signatures and actual lengths from
        *measure_maps*, the row of each measure being the one whose ``ID``
        is the measure's.

        Args:
            timeline: A skeleton, as :meth:`create_timeline` builds it.
            measure_maps: The measure maps of its pieces, as
                :meth:`create_measure_maps` builds them (a dict of them or
                the maps alone); without them a measure has no time
                signature and no length. Given, they describe every
                measure of the skeleton and nothing else.
            levels: The levels the skeleton was built with, from the
                coarsest.

        Returns:
            The table, its :attr:`timeline_id` the timeline's ID.

        Raises:
            ValueError: If the levels are not valid, or the timeline is no
                skeleton of them: not in ``ordinals``, its root's ``meta``
                ``skeleton`` missing, no list of level names, naming a level
                *levels* do not declare, or naming levels a table of them
                does not use together (out of their order, twice, without
                the numbered level, a counted level skipped), the tree
                deeper than the levels named, an item of a named level
                without items, a name without its level's prefix or a
                measure name that is no label, a flow-control element
                no flow word states, an item's ``meta`` key reserved for a
                full row, or a key lying on an item with items below and
                on an item of another level; or if
                *measure_maps* are given and no row of them describes a
                measure of the skeleton, or a row names no measure of it
                (the first of each named).
        """
        declared = _check_levels(levels)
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
        used = _Levels(declared, _stated_levels(timeline, declared))
        deepest = _height(timeline)
        if deepest > len(used.used):
            raise ValueError(
                f"Timeline {timeline.id!r} reaches {deepest} levels below its root, "
                f"but its meta['{_LEVELS_KEY}'] names {len(used.used)}"
            )
        rows: list[dict[str, Any]] = []
        starts: list[Fraction] = []
        ends: list[Fraction] = []
        extra_rows: list[dict[str, Any]] = []
        places: dict[str, set[tuple[int, bool]]] = {}

        def visit(
            node: Timeline,
            index: int,
            number: int,
            start: Fraction,
            values: dict[str, Any],
            inherited: dict[str, Any],
        ) -> None:
            level = used.used[index]
            values = dict(values)
            segments = _segments(node)
            stated = _stated_extras(node, declared)
            for key in stated:
                places.setdefault(key, set()).add((index, not segments))
            inherited = {**inherited, **stated}
            if level.kind == "named":
                values[level.column] = node.name
            elif level.kind == "numbered":
                values[level.column] = _name_label(node, level.prefix)
                values[f"{level.column}_inferred"] = (
                    node.meta.get(f"{level.name}_number") == "inferred"
                )
            elif level.kind == "counted":
                values[level.column] = number
            else:
                values["_measure"] = node
            if not segments and level.kind == "named":
                raise ValueError(
                    f"Timeline {node.id!r} is a {level.name} without "
                    f"{used.unit.plural}: it is no part of a skeleton"
                )
            if not segments:
                if index + 1 < len(used.used):
                    lower = used.used[index + 1]
                    if lower.kind == "counted":
                        values[lower.column] = 0
                length = node.length
                assert length is not None
                rows.append(values)
                extra_rows.append(inherited)
                starts.append(start)
                ends.append(start + Fraction(length.value))
                return
            for position, (_, offset, child) in enumerate(segments, start=1):
                visit(
                    child,
                    index + 1,
                    position,
                    start + Fraction(offset.value),
                    values,
                    inherited,
                )

        for position, (_, offset, child) in enumerate(_segments(timeline), start=1):
            visit(child, 0, position, Fraction(offset.value), {}, {})
        meta_levels = _read_meta_levels(timeline, places, used)
        regions = sorted(
            timeline.iter_regions(), key=lambda region: Fraction(region.start.value)
        )

        def piece_at(start: Fraction) -> str | None:
            for region in regions:
                if Fraction(region.start.value) <= start < Fraction(region.end.value):
                    return region.name
            return None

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
        full: list[dict[str, Any]] = []
        for values, start in zip(rows, starts, strict=True):
            row: dict[str, Any] = {}
            for level in declared:
                if level.kind == "numbered":
                    row[level.column] = values[level.column]
                    row[f"{level.column}_inferred"] = values[f"{level.column}_inferred"]
                elif level.kind != "measure":
                    row[level.column] = values.get(level.column)
            row["piece"] = piece_at(start)
            if used.measure is not None:
                row.update(dict.fromkeys(_MEASURE_KEYS[:-1]), flow=[])
                measure = values.get("_measure")
                if measure is not None:
                    label = _name_label(measure, used.measure.prefix)
                    number, volta = _read_label(label)
                    row.update(mn=number, label=label, volta=volta)
                    if measure.id in described:
                        row.update(
                            ts=described[measure.id].time_signature,
                            nominal=described[measure.id].nominal_length,
                            act_dur=described[measure.id].actual_length,
                        )
            full.append(row)
        if used.measure is not None:
            _read_flow(timeline, full, starts, ends)
            _canonical_flow(full)
        for row, extras in zip(full, extra_rows, strict=True):
            row.update({key: extras.get(key) for key in places})
        return cls(
            _public(full, used),
            levels=declared,
            meta_levels=meta_levels,
            timeline_id=timeline.id,
        )

    def __init__(
        self,
        rows: Iterable[Mapping[str, Any]],
        *,
        levels: Iterable[SkeletonLevel] = DEFAULT_LEVELS,
        meta_levels: Mapping[str, str] | None = None,
        timeline_id: str | None = None,
        seed: int | None = None,
    ) -> None:
        """Hold full rows; use :meth:`from_rows` or :meth:`from_timeline`.

        Args:
            rows: Full rows, as :meth:`expand_rows` returns them.
            levels: The table's levels, from the coarsest; those it uses
                are read off the rows.
            meta_levels: The levels of the rows' extra columns, as
                :meth:`expand_rows` takes them.
            timeline_id: As :meth:`from_rows` takes it.
            seed: As :meth:`from_rows` takes it.

        Raises:
            ValueError: If the levels are not valid, or *meta_levels* name a
                level the table does not use.
        """
        self._rows: tuple[Mapping[str, Any], ...] = tuple(
            MappingProxyType(dict(row)) for row in rows
        )
        self._levels = _Levels.of_rows(_check_levels(levels), self._rows)
        self._meta_levels = _normal_meta_levels(
            self._rows, self._levels, meta_levels or {}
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
                    self.level,
                    [repr(dict(row)) for row in self._rows],
                    *self._levels.seed_parts(),
                    *([sorted(self._meta_levels.items())] if self._meta_levels else []),
                )
            )
            self._timeline_id = minter.mint(prefix)

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, SkeletonTable):
            return NotImplemented
        return (
            self._levels.declared == other._levels.declared
            and self._rows == other._rows
            and self._meta_levels == other._meta_levels
        )

    def __hash__(self) -> int:
        return hash((self.level, len(self._rows)))

    def __len__(self) -> int:
        return len(self._rows)

    def __repr__(self) -> str:
        return (
            f"SkeletonTable(level={self.level!r}, items={len(self)}, "
            f"pieces={len(self.pieces)})"
        )

    @property
    def level(self) -> str:
        """The name of the finest level used (``page``, ``accolade``, ``measure``)."""
        return self._levels.finest.name

    @property
    def levels(self) -> tuple[SkeletonLevel, ...]:
        """The levels the table uses, from the coarsest."""
        return self._levels.used

    @property
    def meta_levels(self) -> dict[str, str]:
        """The extra columns stating items above the full rows', by level name.

        Every other extra column states the items the full rows stand for.
        """
        return dict(self._meta_levels)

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

        ``SkeletonTable.from_rows(table.to_rows(), levels=…) == table``, with
        no warning (but for a unit without measures where no counted level
        lies between unit and measure), and the rows are those of their own
        table again.
        """
        levels = self._levels
        extras = _extra_depths(self._rows, levels, self._meta_levels)
        if levels.finest is levels.unit:
            return _compress_units(self._rows, levels, extras)
        if levels.measure is None:
            return _compress_counted(self._rows, levels, extras)
        return _compress_measures(self._rows, levels, extras)

    # region Building

    def _layout(self) -> _Layout:
        return _layout(self._rows, self._levels, self._timeline_id)

    def create_timeline(self, *, name: str | None = None) -> SegmentLine:
        """Build the skeleton (module docstring, "The timeline").

        Its root's ID is :attr:`timeline_id`, fixed when the table is built;
        its ``meta`` ``skeleton`` names the levels used, outermost first.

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
        layout = self._layout()
        unit = self._levels.unit
        levels_used = self._levels.used
        extras = _extra_depths(rows, self._levels, self._meta_levels)

        def built(node: _Node) -> Timeline:
            keys: dict[str, Any] = {}
            level = node.level
            if level is unit and rows[node.first][f"{unit.column}_inferred"]:
                keys["meta"] = {f"{unit.name}_number": "inferred"}
            elif level is unit:
                keys["meta"] = None
            elif node is layout.root:
                keys["meta"] = {_LEVELS_KEY: [used.name for used in self._levels.used]}
            if node is not layout.root:
                stated = {
                    column: rows[node.first][column]
                    for column, depth in extras.items()
                    if rows[node.first][column] is not None
                    and (
                        (depth is None and not node.children)
                        or (depth is not None and levels_used[depth] is level)
                    )
                }
                if stated:
                    keys["meta"] = {**(keys.get("meta") or {}), **stated}
            if not node.children:
                return ContinuousLogicalTimeline(
                    length=node.length,
                    unit=_UNIT,
                    number_type=NumberType.fraction,
                    uid=node.id,
                    name=node.name,
                    **keys,
                )
            line = SegmentLine[ContinuousLogicalTimeline](
                length=0,
                unit=_UNIT,
                number_type=NumberType.fraction,
                uid=node.id,
                name=node.name,
                **keys,
            )
            for child in node.children:
                line.append_segment(built(child))
            return line

        layout.root.name = name
        root = built(layout.root)
        minter = self._element_minter()
        regions = self._add_regions(root, layout, minter)
        if self._levels.measure is not None:
            root.flow_control.add_all(self._flow_elements(layout, regions, minter))
        assert isinstance(root, SegmentLine)
        return root

    def _element_minter(self) -> IdMinter:
        """A fresh minter of the regions' and flow control's IDs.

        Seeded by the root's ID, the finest level and the levels when they
        are not the defaults, so that every build of the table mints the
        same IDs, whatever was built before it. The rows take no part: a
        table edited under a given root ID (a respelled title) keeps its
        IDs, and a root ID minted from the content already differs between
        tables of other rows.
        """
        return IdMinter(
            seed_from(
                "SkeletonTable",
                self._timeline_id,
                self.level,
                *self._levels.seed_parts(),
            )
        )

    def _piece_spans(self, layout: _Layout) -> list[tuple[str, Fraction, Fraction]]:
        """Each piece's span: from its first item's start to its last item's end."""
        spans: list[tuple[str, Fraction, Fraction]] = []
        for index, row in enumerate(self._rows):
            piece = row["piece"]
            if piece is None:
                continue
            end = layout.starts[index] + layout.lengths[index]
            if spans and spans[-1][0] == piece:
                spans[-1] = (piece, spans[-1][1], end)
            else:
                spans.append((piece, layout.starts[index], end))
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
        ``count`` their position in the piece, from 1, whatever their numbers
        (an ending numbered below the measure before it included),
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
        if self._levels.measure is None:
            raise ValueError(
                f"create_measure_maps() needs a table of measures; this one describes "
                f"{self._levels.finest.plural}"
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
                    "count": position + 1,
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


def _height(timeline: Timeline) -> int:
    """The number of segment levels below *timeline*."""
    return max((1 + _height(child) for _, _, child in _segments(timeline)), default=0)


def _stated_levels(
    timeline: Timeline, declared: tuple[SkeletonLevel, ...]
) -> tuple[SkeletonLevel, ...]:
    """The levels a skeleton's root names in its ``meta``, among *declared*.

    Raises:
        ValueError: If the root names none, names them in no list of
            strings, names one *declared* lacks, or names levels a table of
            *declared* does not use together.
    """
    key = f"meta[{_LEVELS_KEY!r}]"
    if _LEVELS_KEY not in timeline.meta:
        raise ValueError(
            f"Timeline {timeline.id!r} states no skeleton levels: a skeleton's root "
            f"names the levels it uses in {key}, outermost first"
        )
    stated = timeline.meta[_LEVELS_KEY]
    if not isinstance(stated, (list, tuple)) or not all(
        isinstance(name, str) for name in stated
    ):
        raise ValueError(
            f"Timeline {timeline.id!r}: {key} is {stated!r}, not a list of level names"
        )
    by_name = {level.name: level for level in declared}
    for name in stated:
        if name not in by_name:
            raise ValueError(
                f"Timeline {timeline.id!r}: {key} names the level {name!r}, which the "
                f"levels given do not declare. Available levels: {list(by_name)}"
            )
    chosen = tuple(by_name[name] for name in stated)
    counted = [level for level in declared if level.kind == "counted"]
    used = [level for level in chosen if level.kind == "counted"]
    why = None
    if chosen != tuple(level for level in declared if level in chosen):
        why = "out of the levels' order or twice"
    elif not any(level.kind == "numbered" for level in chosen):
        why = "without the numbered level"
    elif used != counted[: len(used)] or (
        chosen[-1].kind == "measure" and len(used) != len(counted)
    ):
        why = (
            "skipping a counted level, which a table uses from the coarsest down, "
            "every one with the measure level"
        )
    if why is not None:
        raise ValueError(
            f"Timeline {timeline.id!r}: {key} names {list(stated)}, {why}; a table of "
            f"the levels given uses them in the order {list(by_name)}"
        )
    return chosen


def _stated_extras(
    timeline: Timeline, declared: Sequence[SkeletonLevel]
) -> dict[str, Any]:
    """The meta of an item of a skeleton that extra columns state.

    Raises:
        ValueError: If a key is reserved for a full row's own keys.
    """
    unit = next(level for level in declared if level.kind == "numbered")
    stated: dict[str, Any] = {}
    for key, value in timeline.meta.items():
        if key in (_LEVELS_KEY, f"{unit.name}_number"):
            continue
        why = _reserved(key, declared)
        if why is not None:
            raise ValueError(
                f"Timeline {timeline.id!r} states meta {key!r}, which no extra column "
                f"of a skeleton table holds: {why}"
            )
        stated[key] = value
    return stated


def _read_meta_levels(
    timeline: Timeline, places: Mapping[str, set[tuple[int, bool]]], used: _Levels
) -> dict[str, str]:
    """The levels of the meta keys that lie on items with items below.

    *places* gives, per key, the used level's index and leafness of every
    item stating it.

    Raises:
        ValueError: If a key lies on an item with items below and on an item
            of another level.
    """
    meta_levels: dict[str, str] = {}
    for key, where in places.items():
        inner = sorted({index for index, leaf in where if not leaf})
        if not inner:
            continue
        indices = sorted({index for index, _ in where})
        if len(indices) > 1:
            names = [used.used[index].name for index in indices]
            raise ValueError(
                f"Skeleton {timeline.id!r}: meta {key!r} lies on items of the levels "
                f"{names}; an extra column states the items of one level, or the "
                "items without items below"
            )
        meta_levels[key] = used.used[inner[0]].name
    return meta_levels


def _name_label(timeline: Timeline, prefix: str | None) -> str:
    """The label of an item named ``<prefix><label>`` (the bare label without one).

    Raises:
        ValueError: If the item has no name, or one without *prefix*.
    """
    name = timeline.name
    if name is None or not name.startswith(prefix or ""):
        raise ValueError(
            f"Timeline {timeline.id!r} is named {name!r}, not {prefix or ''}<label>: "
            "it is no part of a skeleton"
        )
    return name.removeprefix(prefix or "")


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
