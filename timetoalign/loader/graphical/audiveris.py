"""AudiverisLayoutLoader for the page layout of an Audiveris book.

Audiveris, an optical music recognition system, keeps what it recognised
on each scanned page (a *sheet*) in a book, a ``.omr`` ZIP archive (read by
:mod:`timetoalign.loader.format.audiveris`). Per sheet it states the
systems, per system its staves (each staff line as a run of points, so a
skewed or bent line is followed) and its *stacks*, one measure across the
whole system between a ``left`` and a ``right`` x, all in the pixels of the
sheet's image (x to the right, y down, origin at the top left corner).

The loader reads that layout as :class:`DmosLoader
<timetoalign.loader.graphical.DmosLoader>` reads DMOS output: a sheet's
time path is its systems read one after the other, a
:class:`~timetoalign.loader.graphical.paths.PiecewisePath`; a system is an
accolade, a sheet the segment line of its accolades, the book the segment
line of its sheets, all in ``pixels``; each stack is a :class:`Box` event
of its system's accolade. Sheets Audiveris did not recognise have no
systems and become no timeline.

Areas are read off the staff lines, so that the skew of a page is kept:

- a **stack**'s :class:`Quadrilateral` runs from its ``left`` to its
  ``right``; its upper corners lie on the top line of the system's first
  staff, its lower corners on the bottom line of the system's last staff,
  each at the corner's x;
- a **system**'s quadrilateral is built alike between its least and its
  greatest x over its staves and its stacks (a stack reaches the barline,
  which can stand a pixel or two outside the staff lines).

The y of a line at an x is read from the line's points: between two points
on the straight segment joining them, exactly; left of the first point or
right of the last, the y of that point (a line is not stated beyond its
ends). A page image is measured in whole pixels, so each corner is rounded
outwards, to enclose the area: an upper corner takes the floor of its y (a
line at y 799.4 lies in row 799), a lower corner the ceiling (a line at y
1154.3 reaches into row 1155).
"""

from __future__ import annotations

import logging
import math
from fractions import Fraction
from typing import Any, ClassVar

from timetoalign.core import Quadrilateral, TimeUnit
from timetoalign.loader._sources import Source, describe_source
from timetoalign.loader.base import Loader, locate, locator_steps
from timetoalign.loader.format.audiveris import (
    OmrBook,
    OmrSheet,
    OmrStaff,
    OmrSystem,
    read_book,
)
from timetoalign.loader.graphical._located import located
from timetoalign.loader.graphical._pages import (
    Ids,
    Page,
    PageAccolade,
    PageBox,
    build_pages,
    build_volume,
)
from timetoalign.loader.graphical.paths import PiecewisePath, TimeAxisPath
from timetoalign.timelines import DiscreteGraphicalTimeline, SegmentLine

module_logger = logging.getLogger(__name__)


def line_y(points: tuple[tuple[Fraction, Fraction], ...], x: int) -> Fraction:
    """The exact y of the staff line of *points* at *x*.

    Between two points the line is the straight segment joining them; left
    of the first point or right of the last it is that point's y.

    Args:
        points: The line's points, ``(x, y)`` from left to right.
        x: Where the line is read.

    Returns:
        The y, a ``Fraction``.
    """
    if x <= points[0][0]:
        return points[0][1]
    for (x0, y0), (x1, y1) in zip(points, points[1:]):
        if x <= x1:
            return y0 + (y1 - y0) * (x - x0) / (x1 - x0)
    return points[-1][1]


def _area(
    top: OmrStaff, bottom: OmrStaff, left: int, right: int, where: str
) -> Quadrilateral:
    """The area between *left* and *right* from *top*'s top line to *bottom*'s bottom line.

    Its corners are rounded outwards to whole pixels: the upper ones down,
    the lower ones up (y grows downwards).

    Raises:
        ValueError: The quadrilateral's refusal, prefixed by *where*.
    """
    upper, lower = top.lines[0], bottom.lines[-1]
    try:
        return Quadrilateral.from_points(
            [
                (left, math.floor(line_y(upper, left))),
                (right, math.floor(line_y(upper, right))),
                (right, math.ceil(line_y(lower, right))),
                (left, math.ceil(line_y(lower, left))),
            ],
            unit=TimeUnit.pixels,
        )
    except (TypeError, ValueError) as error:
        raise located(where, error) from error


def _system_area(sheet: OmrSheet, system: OmrSystem) -> Quadrilateral:
    """The area of *system*, between the least and greatest x of its staves and stacks."""
    where = f"Audiveris sheet {sheet.number}, system {system.id}"
    lefts = [staff.left for staff in system.staves] + [s.left for s in system.stacks]
    rights = [staff.right for staff in system.staves] + [s.right for s in system.stacks]
    return _area(system.staves[0], system.staves[-1], min(lefts), max(rights), where)


def _sheet_path(sheet: OmrSheet, areas: list[Quadrilateral]) -> PiecewisePath:
    """The time path of *sheet*: its systems' *areas*, one piece each, in order."""
    try:
        return TimeAxisPath.from_boxes(areas, accolades=range(len(areas)))
    except ValueError as error:
        raise located(f"Audiveris sheet {sheet.number}", error) from error


class AudiverisLayoutLoader(Loader[OmrBook]):
    """Load the sheets, systems and stacks of an Audiveris book as page timelines.

    A sheet's time path is its systems read one after the other
    (:meth:`create_paths`), and the timelines mirror it, all in ``pixels``
    (``int``):

    - a **system** is an accolade: a
      :class:`~timetoalign.timelines.DiscreteGraphicalTimeline` as long as
      its x extent (its staves' and stacks'), named by its system id,
      stating its quadrilateral (module docstring) in ``meta["box"]`` and
      the sheet's image in ``meta["image"]``;
    - a **sheet** is the segment line of its accolades, named by its
      number, stating ``meta["image"]`` (the archive member of its
      binarised image, ``sheet#N/BINARY.png``) and no ``meta["box"]``;
    - the **volume** (:meth:`create_timeline`) is the segment line of the
      recognised sheets, in book order.

    Each stack is a :class:`~timetoalign.core.Box` event of its system's
    accolade, holding the stack's quadrilateral in the sheet image's
    pixels: ``start`` is the stack's ``left`` minus the system's least x,
    ``duration`` its width. A Box's ``locator`` is the steps ``sheet``,
    ``system`` and ``stack``, the stack's id (``sheet=6, system=1, stack=2``),
    as the measures of :class:`~timetoalign.loader.score.AudiverisLoader`
    name it.

    Sheets Audiveris did not recognise have no layout: they become no
    timeline, and :meth:`load` logs one warning per book naming them.

    Examples:
        >>> from timetoalign.testdata import ensure_data
        >>> loader = AudiverisLayoutLoader.from_file(
        ...     ensure_data("audiveris") / "IMSLP226462.omr"
        ... )
        >>> volume = loader.create_timeline(box_ids="m{n}")
        >>> [volume.get_child(page).name for page in volume.list_children()]
        ['3', '4', '5', '6', '7']
        >>> volume.length
        Coordinate(54530, pixels)
    """

    #: One loader reads one book.
    _single_source: ClassVar[bool] = True

    def __init__(self, *, seed: int | None = None) -> None:
        """Initialize the loader.

        Args:
            seed: The seed of the loader's ID minter (see ``Loader.load``).
        """
        super().__init__(seed=seed)
        self._book: OmrBook | None = None

    def __repr__(self) -> str:
        """Return a concise representation."""
        if self._book is None:
            return "AudiverisLayoutLoader(not loaded)"
        systems = [system for sheet in self._book.sheets for system in sheet.systems]
        stacks = sum(len(system.stacks) for system in systems)
        return (
            f"AudiverisLayoutLoader(sheets={len(self._book.sheets)}, "
            f"systems={len(systems)}, stacks={stacks})"
        )

    def _load_source(self, source: Source) -> OmrBook:
        """Read one Audiveris book.

        Args:
            source: The ``.omr`` file: a path or a ZIP archive member.

        Returns:
            The book.

        Raises:
            FileNotFoundError: If the file does not exist.
            ValueError: If the book is malformed, as
                :func:`~timetoalign.loader.format.audiveris.read_book`
                states.
        """
        return read_book(source)

    def _accept_source(
        self, path: Source, source_meta: dict[str, Any], payload: OmrBook
    ) -> None:
        """Keep the book of the one source."""
        super()._accept_source(path, source_meta, payload)
        self._book = payload
        if payload.unrecognised:
            module_logger.warning(
                f"{describe_source(path)}: {len(payload.unrecognised)} sheet(s) were not "
                "recognised by Audiveris and have no layout: sheet(s) "
                f"{', '.join(map(str, payload.unrecognised))}."
            )

    def clear(self) -> None:
        """Forget the loaded book."""
        super().clear()
        self._book = None

    @property
    def book(self) -> OmrBook:
        """The book as read.

        Raises:
            RuntimeError: If no book has been loaded.
        """
        if self._book is None:
            raise RuntimeError("No Audiveris book loaded. Call load() first.")
        return self._book

    def _sheet_page(self, sheet: OmrSheet) -> Page:
        """One sheet as the page builder takes it: a path, its accolades, their Boxes."""
        where = f"Audiveris sheet {sheet.number}"
        accolades = []
        areas = []
        for system in sheet.systems:
            at = f"{where}, system {system.id}"
            top, bottom = system.staves[0], system.staves[-1]
            areas.append(_system_area(sheet, system))
            accolades.append(
                PageAccolade(
                    name=str(system.id),
                    area=areas[-1],
                    boxes=[
                        PageBox(
                            _area(
                                top,
                                bottom,
                                stack.left,
                                stack.right,
                                f"{at}, stack {stack.id}",
                            ),
                            locator=locator_steps(
                                locate(
                                    ("sheet", sheet.number),
                                    ("system", system.id),
                                    key=stack.id,
                                    key_name="stack",
                                )
                            ),
                        )
                        for stack in system.stacks
                    ],
                )
            )
        return Page(
            name=str(sheet.number),
            image=sheet.image,
            path=_sheet_path(sheet, areas),
            accolades=accolades,
            source=self._sources[0],
        )

    def _described_pages(self) -> list[Page]:
        """The recognised sheets holding a system, in book order."""
        return [self._sheet_page(sheet) for sheet in self.book.sheets if sheet.systems]

    def create_paths(self) -> dict[int, PiecewisePath]:
        """Return each recognised sheet's time path, keyed by its number.

        A sheet's path is its systems in order, each one horizontal piece
        over the system's x extent, at the middle of its quadrilateral's y
        extent with half that extent as ``tolerance``.

        Returns:
            The paths, in book order.

        Raises:
            RuntimeError: If no book has been loaded.
        """
        return {
            sheet.number: _sheet_path(
                sheet,
                [_system_area(sheet, system) for system in sheet.systems],
            )
            for sheet in self.book.sheets
            if sheet.systems
        }

    def create_timeline(
        self,
        *,
        uid: str | None = None,
        name: str | None = None,
        page_ids: Ids = None,
        accolade_ids: Ids = None,
        box_ids: Ids = None,
    ) -> SegmentLine:
        """Create the volume: one timeline of all recognised sheets, in book order.

        The volume is a locked segment line of the sheets, its length the
        sum of theirs; each sheet a segment line of its systems' accolades,
        as :meth:`create_timelines` builds it.

        *page_ids*, *accolade_ids* and *box_ids* name the sheets, systems
        and stacks as :meth:`DmosLoader.create_timeline
        <timetoalign.loader.graphical.DmosLoader.create_timeline>` states:
        a sequence of ids in book order, or a template filled from ``page``,
        ``accolade``, ``box`` and ``n``. ``box_ids="m{n}"`` numbers the
        stacks through the book as :class:`~timetoalign.loader.score.
        AudiverisLoader` counts its measures (``mc``).

        Args:
            uid: The volume's id; minted ``dgt_…`` when None.
            name: The volume's name.
            page_ids: The sheets' ids.
            accolade_ids: The accolades' ids.
            box_ids: The Boxes' ids.

        Returns:
            The volume, a ``SegmentLine[DiscreteGraphicalTimeline]`` of the
            sheets, each a segment line of its accolades.

        Raises:
            RuntimeError: If no book has been loaded.
            ValueError: If no sheet was recognised, or an ids argument does
                not fit the call. Nothing is built then.
        """
        return build_volume(
            self,
            self._described_pages(),
            uid=uid,
            name=name,
            page_ids=page_ids,
            accolade_ids=accolade_ids,
            box_ids=box_ids,
        )

    def create_timelines(
        self,
        *,
        page_ids: Ids = None,
        accolade_ids: Ids = None,
        box_ids: Ids = None,
    ) -> list[DiscreteGraphicalTimeline | SegmentLine[DiscreteGraphicalTimeline]]:
        """Create one root timeline per recognised sheet, in book order.

        Each is the locked segment line of its systems' accolades
        (:class:`AudiverisLayoutLoader`), its stacks the Box events of their
        accolade.

        Args:
            page_ids: The sheets' ids (see :meth:`create_timeline`).
            accolade_ids: The accolades' ids.
            box_ids: The Boxes' ids.

        Returns:
            The sheets' timelines, each a
            ``SegmentLine[DiscreteGraphicalTimeline]``.

        Raises:
            RuntimeError: If no book has been loaded.
            ValueError: If an ids argument does not fit the call.
        """
        return build_pages(
            self,
            self._described_pages(),
            page_ids=page_ids,
            accolade_ids=accolade_ids,
            box_ids=box_ids,
        )
