"""Read the table of an edition's skeleton from a CSV or TSV file.

:class:`SkeletonTableLoader` reads one file into a
:class:`~timetoalign.timelines.skeleton.SkeletonTable`, whose module states
the columns and the rules of the table. The table describes structure, not
events: the loader is no :class:`~timetoalign.loader.base.EventLoader` and
holds no event store; it derives from :class:`~timetoalign.loader.base.Loader`
directly, as the loaders of other structure (a IIIF manifest, an ATON file)
do, so that its ``load`` and ``create_*`` doors mint from the loader's
minter.
"""

from __future__ import annotations

import csv
import io
from collections.abc import Iterable, Mapping
from typing import Any, ClassVar, Self

from timetoalign.loader._sources import Source, SourceLike
from timetoalign.loader.base import Loader
from timetoalign.timelines.skeleton import DEFAULT_LEVELS, SkeletonLevel, SkeletonTable
from timetoalign.timelines.structure import MeasureMap
from timetoalign.timelines.types import SegmentLine

__all__ = ["SkeletonTableLoader"]


class SkeletonTableLoader(Loader[SkeletonTable]):
    """Load a skeleton table from a CSV or TSV file.

    ``load(path, *, columns=None, sep=None, levels=DEFAULT_LEVELS,
    timeline_id=None)`` reads the file: UTF-8, with or
    without a byte order mark, its first line the column names, cells as
    the :mod:`csv` module reads them (quoted cells kept verbatim, a
    backslash included). The separator is a tab for a ``.tsv`` or ``.tab``
    file and a comma otherwise, unless *sep* gives it. *levels* are the
    table's levels (part, page, accolade and measure by default), and its
    columns those of the levels
    (:meth:`~timetoalign.timelines.skeleton.SkeletonTable.columns_of`).
    *columns* maps the file's column names to the table's, a value of None
    dropping the column; every column left must be one of the table's. A row may
    have fewer cells than the header (the cells missing are blank), never
    more. Then
    :meth:`create_table`, :meth:`create_timeline` and
    :meth:`create_measure_maps` build from what was read: the skeleton's
    items are named by their bare labels (a page ``83``, an accolade ``3``)
    unless the levels give prefixes, and its root's ``meta`` ``skeleton``
    names the levels the table uses.

    The skeleton's root ID, which every timeline ID of the skeleton and of
    its measure maps begins with, is fixed when the file is read: it is
    *timeline_id* when given (any ID a timeline takes, such as
    ``anhaltisches_choralbuch``), else minted with the prefix ``clt`` from
    the loader's minter, whose seed is the loader's ``seed`` or, without
    one, the file's content. A minted root ID therefore changes with every
    edit of the file, and every ID of the skeleton with it; a dataset whose
    skeleton is cited gives *timeline_id*, which keeps every timeline,
    region and flow-control ID while the table's structure stays (a
    respelled title renames none).

    Examples:
        >>> import tempfile
        >>> from pathlib import Path
        >>> folder = Path(tempfile.mkdtemp())
        >>> _ = (folder / "book.csv").write_text(
        ...     '"Title","page","accolades"\\n"Chorale","1","1"\\n"Hymn","1","3"\\n',
        ...     encoding="utf-8",
        ... )
        >>> loader = SkeletonTableLoader().load(
        ...     folder / "book.csv", columns={"Title": "piece", "accolades": "acc"}
        ... )
        >>> table = loader.create_table()
        >>> table.level, table.pieces
        ('accolade', ('Chorale', 'Hymn'))
        >>> loader.create_timeline().length
        Coordinate(Fraction(1, 1), ordinals)
        >>> book = SkeletonTableLoader().load(
        ...     folder / "book.csv",
        ...     columns={"Title": "piece", "accolades": "acc"},
        ...     timeline_id="book",
        ... )
        >>> skeleton = book.create_timeline()
        >>> [(page.id, page.name) for _, _, page in skeleton.iter_segments()]
        [('book_p1', '1')]
        >>> skeleton.meta
        {'skeleton': ['page', 'accolade']}
    """

    _single_source: ClassVar[bool] = True

    def __init__(self, *, seed: int | None = None) -> None:
        """Initialise a loader holding no table.

        Args:
            seed: The seed of the loader's ID minter (see ``Loader.load``).
        """
        super().__init__(seed=seed)
        self._table: SkeletonTable | None = None
        self._columns: Mapping[str, str | None] = {}
        self._sep: str | None = None
        self._levels: tuple[SkeletonLevel, ...] = DEFAULT_LEVELS
        self._timeline_id: str | None = None

    def load(
        self,
        *sources: SourceLike,
        columns: Mapping[str, str | None] | None = None,
        sep: str | None = None,
        levels: Iterable[SkeletonLevel] = DEFAULT_LEVELS,
        timeline_id: str | None = None,
    ) -> Self:
        """Read one table file.

        Args:
            *sources: The CSV or TSV file, or its member in a ZIP archive:
                exactly one.
            columns: The file's column names mapped to the table's; None
                drops a column.
            sep: The separator; from the file's extension when None.
            levels: The table's levels, from the coarsest.
            timeline_id: The skeleton's root ID; when None, minted from the
                loader's minter (its ``seed``, else the file's content), so
                that it changes with every edit of the file.

        Returns:
            Self, for chaining.

        Raises:
            ValueError: If the loader is given no file or several, holds a
                table already, the levels are not valid, the file has a
                column outside the levels' after
                *columns* is applied, a row has more cells than the header
                (rows numbered from 1 as the table numbers them, blank lines
                not counted, and the file's line named), or the table breaks
                a rule of
                :meth:`SkeletonTable.expand_rows
                <timetoalign.timelines.skeleton.SkeletonTable.expand_rows>`.

        Warns:
            UserWarning: As :meth:`SkeletonTable.expand_rows
                <timetoalign.timelines.skeleton.SkeletonTable.expand_rows>`.
        """
        self._refuse_further_source(*sources)
        self._columns = dict(columns or {})
        self._sep = sep
        self._levels = tuple(levels)
        self._timeline_id = timeline_id
        SkeletonTable.columns_of(self._levels)  # refuses invalid levels first
        return super().load(*sources)

    def _load_source(self, source: Source) -> SkeletonTable:
        """Read the file into its table.

        Raises:
            ValueError: If a column is none of the table's, or a row has more
                cells than the header names columns.
        """
        sep = self._sep
        if sep is None:
            sep = "\t" if source.name.lower().endswith((".tsv", ".tab")) else ","
        text = source.read_bytes().decode("utf-8-sig")
        reader = csv.reader(io.StringIO(text, newline=""), delimiter=sep)
        header = next(reader, [])
        allowed = SkeletonTable.columns_of(self._levels)
        names: list[str | None] = []
        for written in header:
            name = self._columns.get(written, written)
            if name is not None and name not in allowed:
                raise ValueError(
                    f"{source.name}: the column {written!r} is no column of a skeleton "
                    f"table; map it to one or drop it with columns={{{written!r}: None}}. "
                    f"Available columns: {list(allowed)}"
                )
            names.append(name)
        rows: list[dict[str, Any]] = []
        for cells in reader:
            if not any(cell.strip() for cell in cells):
                continue
            if len(cells) > len(names):
                raise ValueError(
                    f"{source.name}: row {len(rows) + 1} (line {reader.line_num}) has "
                    f"{len(cells)} cells, but the header names {len(names)} columns"
                )
            rows.append(
                {
                    name: cell
                    for name, cell in zip(names, cells, strict=False)
                    if name is not None
                }
            )
        return SkeletonTable.from_rows(
            rows, levels=self._levels, timeline_id=self._timeline_id
        )

    def _accept_source(
        self, path: Source, source_meta: dict[str, Any], payload: SkeletonTable
    ) -> None:
        super()._accept_source(path, source_meta, payload)
        self._table = payload

    def clear(self) -> None:
        """Forget the table read."""
        super().clear()
        self._table = None

    def create_table(self) -> SkeletonTable:
        """Return the table read.

        Raises:
            ValueError: If no table was loaded.
        """
        if self._table is None:
            raise ValueError("SkeletonTableLoader holds no table; call load() first")
        return self._table

    def create_timeline(self, uid: str | None = None, **kwargs: Any) -> SegmentLine:
        """Build the skeleton of the table read.

        Its root's ID is the table's ``timeline_id``, fixed when the file
        was read: the ``timeline_id`` given to :meth:`load`, else minted
        from the loader's minter (its ``seed``, else the file's content).
        Every ID of the skeleton and of its measure maps begins with it, so
        no other is taken here.

        Args:
            uid: Refused: the root's ID is given to
                ``load(..., timeline_id=...)``.
            **kwargs: The keywords of :meth:`SkeletonTable.create_timeline
                <timetoalign.timelines.skeleton.SkeletonTable.create_timeline>`
                (``name``).

        Returns:
            The skeleton, as :meth:`SkeletonTable.create_timeline
            <timetoalign.timelines.skeleton.SkeletonTable.create_timeline>`
            builds it.

        Raises:
            ValueError: If *uid* is given.
        """
        table = self.create_table()
        if uid is not None:
            raise ValueError(
                f"SkeletonTableLoader.create_timeline() takes no uid: the root's ID "
                f"is the table's timeline_id, {table.timeline_id!r}; give the ID to "
                f"load(..., timeline_id=...)"
            )
        return table.create_timeline(**kwargs)

    def create_measure_maps(self) -> dict[str | None, MeasureMap]:
        """Build the measure maps of the table read, one per piece.

        Returns:
            :meth:`SkeletonTable.create_measure_maps
            <timetoalign.timelines.skeleton.SkeletonTable.create_measure_maps>`.
        """
        return self.create_table().create_measure_maps()
