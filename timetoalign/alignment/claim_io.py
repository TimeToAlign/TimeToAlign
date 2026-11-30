"""Readers and writers of the MatchClaim table.

Columns, MatchClaims, dictionaries, Arrow tables, package tables and
Parquet files are read into a :class:`~timetoalign.alignment.claims.MatchClaimField`
and written back from it, with the refusals of malformed input and the check
that a table written over an earlier one succeeds it.
"""

from __future__ import annotations

import copy
import os
import warnings
from collections.abc import Iterable, Mapping, Sequence
from fractions import Fraction
from pathlib import Path
from typing import TYPE_CHECKING, Any

import numpy as np
import pyarrow as pa
import pyarrow.compute as pc
from timetoshare.statements import used_prefixes

from timetoalign.alignment.anchors import _axes, _Axis, _coordinate_to_dict
from timetoalign.alignment.claim_store import _canonical_nodes
from timetoalign.core import Coordinate
from timetoalign.core.fields import (
    _compared,
    _filled,
    _inferred_array,
    _struct_array,
    _struct_array_of,
    _struct_array_rows,
    _struct_child,
    _struct_members,
)
from timetoalign.core.ids import CHUNK, NOMATCH, IdMinter, given_minter, quote_id
from timetoalign.core.provenance import Provenance, provenance_array
from timetoalign.core.retrieval import coordinate_from_dict
from timetoalign.core.time import (
    COORDINATE_CELL_TYPE,
    axis_coordinate_cells,
    cell_coordinate,
    coordinate_cells,
    in_lowest_terms,
)

if TYPE_CHECKING:
    from timetoalign.alignment.claims import MatchClaim, MatchClaimField


#: The keys of a coordinate dict (:func:`coordinate_to_dict`), which is how a
#: claim coordinate cell is written in :meth:`MatchClaimField.to_dict`.
_COORDINATE_DICT_KEYS: tuple[str, ...] = ("unit", "number_type", "value")


def _number_column(
    values: Sequence[int | float | Fraction | None] | pa.Array | pa.ChunkedArray,
) -> pa.Array | np.ndarray:
    """One number per row as an Arrow array, or as objects where Arrow has no type.

    Exact numbers (Fractions) have no Arrow type and are kept as objects.
    """
    if isinstance(values, pa.ChunkedArray):
        return values.combine_chunks()
    if isinstance(values, pa.Array):
        return values
    try:
        return _inferred_array(values)
    except (pa.ArrowInvalid, pa.ArrowTypeError):
        return np.asarray(list(values), dtype=object)


def _given(
    values: Sequence[int | float | Fraction | None] | pa.Array | pa.ChunkedArray,
) -> pa.BooleanArray:
    """Per row whether a number is given (not null), whatever number it is.

    A NaN is given, so that its cell (a null, since no cell holds it) is
    refused rather than read as no number.
    """
    column = _number_column(values)
    if isinstance(column, pa.Array):
        return column.is_valid()
    return pa.array([value is not None for value in column], type=pa.bool_())


def _timeline_cells(
    values: Sequence[int | float | Fraction | None] | pa.Array | pa.ChunkedArray,
    timeline_ids: pa.Array,
    axes: dict[str, _Axis],
) -> pa.StructArray:
    """The coordinate cells of raw numbers, each a position on its row's timeline.

    A number takes the unit of the timeline its row names and is written in
    that timeline's declared number type. The rows of one timeline are built
    together (:func:`~timetoalign.core.time.axis_coordinate_cells`,
    vectorized for a numeric column), so the cost grows with the number of
    timelines, not of rows; the row order is kept.

    Args:
        values: One number per row (null for none).
        timeline_ids: The timeline of each row.
        axes: The axis of every timeline the rows name.

    Raises:
        ValueError: If a row names a timeline whose axis is not given, or
            the values and the timeline ids differ in length.
    """
    column = _number_column(values)
    if len(column) != len(timeline_ids):
        raise ValueError("Coordinate values and timeline ids must have equal length.")
    distinct = pc.unique(timeline_ids).to_pylist()
    unknown = [value for value in distinct if value not in axes]
    if unknown:
        raise ValueError(
            f"The rows name timeline {quote_id(str(unknown[0]))}, which is not "
            f"among the timelines given."
        )
    # Every timeline named is now a key of *axes*, so a string.
    named = [value for value in distinct if isinstance(value, str)]
    parts: list[pa.StructArray] = []
    rows: list[pa.Array] = []
    for timeline_id in named:
        axis = axes[timeline_id]
        where = pc.indices_nonzero(_compared("equal", timeline_ids, timeline_id))
        taken = (
            column.take(where)
            if isinstance(column, pa.Array)
            else column[where.to_numpy()].tolist()
        )
        parts.append(
            axis_coordinate_cells(taken, unit=axis.unit, number_type=axis.number_type)
        )
        rows.append(where)
    if not parts:
        return pa.nulls(0, COORDINATE_CELL_TYPE)
    cells = pa.concat_arrays(parts)
    return cells.take(pc.sort_indices(pa.concat_arrays(rows)))


#: The coordinate members of a MatchClaim node, each a claim coordinate cell.
_NODE_CELLS: tuple[str, ...] = ("start", "end")


def _with_node_members(
    nodes: pa.ListArray, members: Mapping[str, pa.Array]
) -> pa.ListArray:
    """*nodes* with the named members of every node replaced.

    The list's offsets and nulls and every node's validity are kept; a
    member's type may change (a cell into its package form).
    """
    values = _struct_array(nodes.values)
    arrays = [
        (
            members[sub_field.name]
            if sub_field.name in members
            else _struct_child(values, sub_field.name)
        )
        for sub_field in values.type
    ]
    rebuilt = pa.StructArray.from_arrays(
        arrays,
        fields=[
            pa.field(sub_field.name, array.type)
            for sub_field, array in zip(values.type, arrays, strict=True)
        ],
        mask=values.is_null() if values.null_count else None,
    )
    return pa.ListArray.from_arrays(
        nodes.offsets, rebuilt, mask=nodes.is_null() if nodes.null_count else None
    )


def _node_path(row: int, index: int, member: str | None = None) -> str:
    """The one spelling of a node's place in a message: ``row 1 nodes[1].start``."""
    path = f"row {row} nodes[{index}]"
    return path if member is None else f"{path}.{member}"


def _label(row: int, labels: np.ndarray | None) -> int:
    """The caller's label of the row at position *row* (the position without labels)."""
    return row if labels is None else int(labels[row])


def _node_cells_converted(table: pa.Table, convert: Any) -> pa.Table:
    """*table* with every node's coordinate cells passed through *convert*.

    *convert* takes a column of cells (one per node, flattened from the
    list column) and a function rendering the place of the cell at an
    index of that column (:func:`_node_path`, ``row 1 nodes[1].start``),
    and returns the converted column; a null cell stays null. A table
    without a ``nodes`` column, or whose ``nodes`` column is no list of
    nodes holding both cells, is returned as it stands, for the reader's
    check of the columns to refuse.
    """
    if "nodes" not in table.column_names:
        return table
    column_type = table.schema.field("nodes").type
    if not (
        pa.types.is_list(column_type)
        and pa.types.is_struct(column_type.value_type)
        and all(name in column_type.value_type.names for name in _NODE_CELLS)
    ):
        return table
    nodes = table.column("nodes").combine_chunks()
    values = _struct_array(nodes.values)
    offsets = nodes.offsets.to_numpy(zero_copy_only=False)

    def locator(member: str) -> Any:
        """Render the place of the *member* cell at a flattened index."""

        def locate(index: int) -> str:
            row = int(np.searchsorted(offsets, index, side="right")) - 1
            return _node_path(row, index - int(offsets[row]), member)

        return locate

    written = _with_node_members(
        nodes,
        {
            name: convert(_struct_child(values, name), locator(name))
            for name in _NODE_CELLS
        },
    )
    return table.set_column(
        table.schema.get_field_index("nodes"), pa.field("nodes", written.type), written
    )


def _with_children(
    array: pa.StructArray,
    children: Mapping[str, pa.Array],
) -> pa.StructArray:
    """Return *array* with the named top-level children replaced, its nulls kept."""
    arrays = [
        children.get(sub_field.name, _struct_child(array, sub_field.name))
        for sub_field in array.type
    ]
    return pa.StructArray.from_arrays(
        arrays,
        fields=list(array.type),
        mask=array.is_null() if array.null_count else None,
    )


def _leaf_columns(table: pa.Table) -> pa.Table:
    """*table* with every struct column flattened into its leaves."""
    while any(pa.types.is_struct(field.type) for field in table.schema):
        table = table.flatten()
    return table


def _offsets(lengths: np.ndarray) -> pa.Array:
    """The int32 list offsets of lists of the given lengths."""
    return pa.array(
        np.concatenate(
            [np.zeros(1, dtype=np.int64), np.cumsum(lengths, dtype=np.int64)]
        ),
        type=pa.int32(),
    )


def _taken(
    values: Sequence[int | float | Fraction | None] | pa.Array | pa.ChunkedArray,
    order: np.ndarray,
) -> pa.Array | np.ndarray:
    """*values* as :func:`_number_column` holds them, reordered by *order*."""
    column = _number_column(values)
    if isinstance(column, pa.Array):
        return column.take(pa.array(order, type=pa.int64()))
    return column[order]


def _from_node_cells(
    cls: type[MatchClaimField],
    offsets: pa.Array,
    nodes: Mapping[str, pa.Array],
    *,
    given_start: pa.Array,
    given_end: pa.Array,
    is_synchronous: bool,
    certainty: float,
    provenance: Provenance | None,
    minter: IdMinter | None,
    axes: dict[str, _Axis],
    labels: np.ndarray | None = None,
) -> "MatchClaimField":
    """Read rows whose nodes are given as flat columns, one entry per node.

    *labels* are the caller's labels of the rows, which the refusals name
    (none: the rows are named by their positions).
    """
    n = len(offsets) - 1
    struct_array = cls._assemble(
        n,
        {
            "is_synchronous": pa.array(np.full(n, bool(is_synchronous)), pa.bool_()),
            "certainty": pa.array(np.full(n, float(certainty)), pa.float64()),
            "nodes": cls._node_array(offsets, nodes),
        },
    )
    # A number no cell can hold (a non-finite one) leaves its cell null.
    cls._refuse_null_coordinates(struct_array, given_start, given_end, labels)
    return cls._read(
        struct_array,
        provenance,
        source="column set",
        where="as provenance=",
        minter=minter,
        labels=labels,
    )._check_on_axes(axes, labels)


def _refuse_nameless_nodes(
    events: pa.Array,
    parents: np.ndarray,
    offsets: pa.Array,
    labels: np.ndarray | None = None,
) -> None:
    """Refuse a node given without an event ID or sentinel, naming the first."""
    if events.null_count:
        index = pc.index(pc.is_null(events), True).as_py()
        row = int(parents[index])
        path = _node_path(_label(row, labels), index - offsets[row].as_py())
        raise ValueError(
            f"{path.capitalize()} names "
            f"nothing: a node of a MatchClaim names an event, or {CHUNK} for a "
            f"position on a timeline holding no event for it, or {NOMATCH}."
        )


def _from_columns(
    cls: type[MatchClaimField],
    timeline_a_ids: Sequence[str] | pa.Array | pa.ChunkedArray,
    timeline_b_ids: Sequence[str] | pa.Array | pa.ChunkedArray,
    event_a_ids: Sequence[str] | pa.Array | pa.ChunkedArray,
    event_b_ids: Sequence[str] | pa.Array | pa.ChunkedArray,
    coordinate_a: Sequence[int | float | Fraction] | pa.Array | pa.ChunkedArray,
    coordinate_b: Sequence[int | float | Fraction] | pa.Array | pa.ChunkedArray,
    *,
    timelines: Iterable[Any] | Mapping[str, Any],
    end_coordinate_a: (
        Sequence[int | float | Fraction | None] | pa.Array | pa.ChunkedArray | None
    ) = None,
    end_coordinate_b: (
        Sequence[int | float | Fraction | None] | pa.Array | pa.ChunkedArray | None
    ) = None,
    certainty: float = 1.0,
    provenance: Provenance | None = None,
    seed: int | None = None,
    minter: IdMinter | None = None,
) -> "MatchClaimField":
    """Implement :meth:`MatchClaimField.from_columns`."""
    given = given_minter(seed, minter)
    axes = _axes(timelines)
    tl_a = cls._string_array(timeline_a_ids)
    tl_b = cls._string_array(timeline_b_ids)
    ev_a = cls._string_array(event_a_ids)
    ev_b = cls._string_array(event_b_ids)
    if (end_coordinate_a is None) != (end_coordinate_b is None):
        raise ValueError(
            "from_columns takes the end columns of both nodes, or neither."
        )
    columns = {
        "timeline_a_id": tl_a,
        "timeline_b_id": tl_b,
        "event_a_id": ev_a,
        "event_b_id": ev_b,
        "coordinate_a": coordinate_a,
        "coordinate_b": coordinate_b,
    }
    if end_coordinate_a is not None:
        columns["end_coordinate_a"] = end_coordinate_a
        columns["end_coordinate_b"] = end_coordinate_b
    lengths = {name: len(column) for name, column in columns.items()}
    if len(set(lengths.values())) != 1:
        described = ", ".join(f"{name}={length}" for name, length in lengths.items())
        raise ValueError(
            f"from_columns requires equal-length columns; got lengths {described}."
        )
    n = len(tl_a)
    # Node 2i is row i's node on timeline A, node 2i + 1 its node on B.
    interleaved = pa.array(
        np.column_stack([np.arange(n), np.arange(n) + n]).ravel(), type=pa.int64()
    )

    def both(a: pa.Array, b: pa.Array) -> pa.Array:
        """Row i's A and B entries as nodes 2i and 2i + 1."""
        return pa.concat_arrays([a, b]).take(interleaved)

    offsets = _offsets(np.full(n, 2, dtype=np.int64))
    parents = np.repeat(np.arange(n), 2)
    events = both(ev_a, ev_b)
    _refuse_nameless_nodes(events, parents, offsets)
    nodes: dict[str, pa.Array] = {
        "timeline_id": both(tl_a, tl_b),
        "event_id": events,
        "start": both(
            _timeline_cells(coordinate_a, tl_a, axes),
            _timeline_cells(coordinate_b, tl_b, axes),
        ),
    }
    given_start = both(_given(coordinate_a), _given(coordinate_b))
    if end_coordinate_a is not None and end_coordinate_b is not None:
        # A row with an end on one node alone is refused by the reader.
        nodes["end"] = both(
            _timeline_cells(end_coordinate_a, tl_a, axes),
            _timeline_cells(end_coordinate_b, tl_b, axes),
        )
        given_end = both(_given(end_coordinate_a), _given(end_coordinate_b))
    else:
        given_end = pa.array(np.zeros(2 * n, dtype=bool), type=pa.bool_())
    return _from_node_cells(
        cls,
        offsets,
        nodes,
        given_start=given_start,
        given_end=given_end,
        is_synchronous=True,
        certainty=certainty,
        provenance=provenance,
        minter=given,
        axes=axes,
    )


def _from_node_columns(
    cls: type[MatchClaimField],
    rows: Sequence[int] | pa.Array | pa.ChunkedArray,
    timeline_ids: Sequence[str] | pa.Array | pa.ChunkedArray,
    event_ids: Sequence[str] | pa.Array | pa.ChunkedArray,
    starts: Sequence[int | float | Fraction | None] | pa.Array | pa.ChunkedArray,
    *,
    timelines: Iterable[Any] | Mapping[str, Any],
    ends: (
        Sequence[int | float | Fraction | None] | pa.Array | pa.ChunkedArray | None
    ) = None,
    event_names: Sequence[str | None] | pa.Array | pa.ChunkedArray | None = None,
    parse_ids: Sequence[str | None] | pa.Array | pa.ChunkedArray | None = None,
    is_synchronous: bool = True,
    certainty: float = 1.0,
    provenance: Provenance | None = None,
    seed: int | None = None,
    minter: IdMinter | None = None,
) -> "MatchClaimField":
    """Implement :meth:`MatchClaimField.from_node_columns`."""
    given = given_minter(seed, minter)
    axes = _axes(timelines)
    columns: dict[str, Any] = {
        "rows": rows,
        "timeline_ids": timeline_ids,
        "event_ids": event_ids,
        "starts": starts,
    }
    for name, column in (
        ("ends", ends),
        ("event_names", event_names),
        ("parse_ids", parse_ids),
    ):
        if column is not None:
            columns[name] = column
    lengths = {name: len(column) for name, column in columns.items()}
    if len(set(lengths.values())) != 1:
        described = ", ".join(f"{name}={length}" for name, length in lengths.items())
        raise ValueError(
            f"from_node_columns requires equal-length columns; got lengths "
            f"{described}."
        )
    row_column = _number_column(rows)
    if isinstance(row_column, pa.Array):
        if row_column.null_count or not pa.types.is_integer(row_column.type):
            raise ValueError("from_node_columns takes an integer row per node.")
        row_values = row_column.to_numpy(zero_copy_only=False).astype(np.int64)
    elif len(row_column):
        raise ValueError("from_node_columns takes an integer row per node.")
    else:
        row_values = np.zeros(0, dtype=np.int64)
    distinct, dense = np.unique(row_values, return_inverse=True)
    order = np.argsort(dense, kind="stable")
    offsets = _offsets(np.bincount(dense, minlength=len(distinct)))
    parents = dense[order]
    take = pa.array(order, type=pa.int64())
    tl = cls._string_array(timeline_ids).take(take)
    events = cls._string_array(event_ids).take(take)
    _refuse_nameless_nodes(events, parents, offsets, distinct)
    start_values = _taken(starts, order)
    nodes: dict[str, pa.Array] = {
        "timeline_id": tl,
        "event_id": events,
        "start": _timeline_cells(start_values, tl, axes),
    }
    given_start = _given(start_values)
    if ends is not None:
        end_values = _taken(ends, order)
        nodes["end"] = _timeline_cells(end_values, tl, axes)
        given_end = _given(end_values)
    else:
        given_end = pa.array(np.zeros(len(tl), dtype=bool), type=pa.bool_())
    if event_names is not None:
        nodes["event_name"] = cls._string_array(event_names).take(take)
    if parse_ids is not None:
        nodes["parse_id"] = cls._string_array(parse_ids).take(take)
    return _from_node_cells(
        cls,
        offsets,
        nodes,
        given_start=given_start,
        given_end=given_end,
        is_synchronous=is_synchronous,
        certainty=certainty,
        provenance=provenance,
        minter=given,
        axes=axes,
        labels=distinct,
    )


def _from_claims(
    cls: type[MatchClaimField],
    claims: Sequence[MatchClaim],
    *,
    provenance: Provenance | None = None,
) -> "MatchClaimField":
    """Implement :meth:`MatchClaimField.from_claims`."""
    claims = list(claims)
    if provenance is None:
        provenance = cls._common_provenance(claims)
    schema = cls.struct_schema()
    columns: dict[str, pa.Array] = {
        name: pa.array(
            [getattr(claim, name) for claim in claims],
            type=schema.field(name).type,
        )
        for name in cls._ROW_VALUES
    }
    flat = [node for claim in claims for node in claim.nodes]
    starts = [node.start for node in flat]
    ends = [node.end for node in flat]
    columns["nodes"] = cls._node_array(
        _offsets(np.array([len(claim.nodes) for claim in claims], dtype=np.int64)),
        {
            "timeline_id": pa.array([node.timeline_id for node in flat], pa.string()),
            "event_id": pa.array([node.event_id for node in flat], pa.string()),
            "event_name": pa.array([node.event_name for node in flat], pa.string()),
            "start": coordinate_cells(starts),
            "end": coordinate_cells(ends),
            "parse_id": pa.array([node.parse_id for node in flat], pa.string()),
        },
    )
    if provenance is None:
        columns["provenance"] = provenance_array([claim.provenance for claim in claims])
    # Each claim holds the scalar's rules; a coordinate no cell can hold
    # (a non-finite number) shows only once the cells are written.
    struct_array = cls._assemble(len(claims), columns)
    cls._refuse_null_coordinates(
        struct_array,
        pa.array([start is not None for start in starts], type=pa.bool_()),
        pa.array([end is not None for end in ends], type=pa.bool_()),
    )
    return cls._admitted(struct_array, provenance=provenance)


def _from_dict(
    cls: type[MatchClaimField],
    data: dict[str, Any],
    *,
    seed: int | None = None,
    minter: IdMinter | None = None,
) -> "MatchClaimField":
    """Implement :meth:`MatchClaimField.from_dict`."""
    given = given_minter(seed, minter)
    keys = ["provenance", "rows"]
    if not isinstance(data, dict) or sorted(data) != keys:
        raise ValueError(
            f"A MatchClaimField dictionary holds the keys {keys}, not "
            f"{sorted(data) if isinstance(data, dict) else data!r}."
        )
    shared = data["provenance"]
    provenance = None if shared is None else Provenance.from_dict(shared)
    rows = copy.deepcopy(data["rows"])
    for index, row in enumerate(rows):
        cls._refuse_other_keys(row, cls.struct_schema(), index)
    coordinates: dict[str, list[Coordinate | None]] = {name: [] for name in _NODE_CELLS}
    for index, row in enumerate(rows):
        for position, node in enumerate(row["nodes"] or ()):
            for name in _NODE_CELLS:
                value = None if node is None else node[name]
                if value is None:
                    coordinates[name].append(None)
                    continue
                try:
                    coordinate = coordinate_from_dict(value)
                except ValueError as error:
                    raise ValueError(
                        f"In a MatchClaimField dictionary, "
                        f"{_node_path(index, position, name)}: {error}"
                    ) from error
                coordinates[name].append(coordinate)
                node[name] = None
    struct_array = _struct_array_of(rows, cls.struct_schema())
    nodes = _with_node_members(
        struct_array.field("nodes"),
        {name: coordinate_cells(values) for name, values in coordinates.items()},
    )
    struct_array = _with_children(struct_array, {"nodes": nodes})
    cls._refuse_null_coordinates(
        struct_array,
        *(
            pa.array([value is not None for value in coordinates[name]], pa.bool_())
            for name in _NODE_CELLS
        ),
    )
    return cls._read(
        struct_array,
        provenance,
        source="dictionary",
        where="under its key 'provenance'",
        minter=given,
    )


def _refuse_other_keys(
    cls: type[MatchClaimField],
    value: Any,
    data_type: pa.StructType | pa.ListType[Any],
    index: int,
    path: tuple[str | int, ...] = (),
) -> None:
    """Implement :meth:`MatchClaimField._refuse_other_keys`."""
    if value is None and path:
        return
    # A list item by its position in brackets: ``row 1 nodes[1].start``.
    spelled = ""
    for part in path:
        if isinstance(part, int):
            spelled += f"[{part}]"
        else:
            spelled += f".{part}" if spelled else part
    where = f"row {index}" + (f" {spelled}" if spelled else "")
    if isinstance(data_type, pa.ListType):
        if not isinstance(value, list):
            raise ValueError(
                f"In a MatchClaimField dictionary, {where} must be a list, "
                f"not {value!r}."
            )
        for position, item in enumerate(value):
            cls._refuse_other_keys(item, data_type.value_type, index, (*path, position))
        return
    coordinate = data_type == COORDINATE_CELL_TYPE
    keys = list(_COORDINATE_DICT_KEYS if coordinate else data_type.names)
    if not isinstance(value, dict):
        raise ValueError(
            f"In a MatchClaimField dictionary, {where} must be a mapping "
            f"holding the keys {keys}, not {value!r}."
        )
    missing = [key for key in keys if key not in value]
    unknown = [key for key in value if key not in keys]
    if missing or unknown:
        raise ValueError(
            f"In a MatchClaimField dictionary, {where} must hold the keys "
            f"{keys}; it lacks {missing} and has the unknown keys {unknown}."
        )
    if coordinate:
        return
    for sub_field in data_type:
        sub_type = sub_field.type
        if isinstance(sub_type, pa.StructType) or (
            isinstance(sub_type, pa.ListType)
            and pa.types.is_struct(sub_type.value_type)
        ):
            cls._refuse_other_keys(
                value[sub_field.name],
                sub_type,
                index,
                (*path, sub_field.name),
            )


#: The schema metadata key under which an earlier format stated one
#: provenance for all the rows of a MatchClaim table; it is not read.
_OLD_PROVENANCE_KEY = b"timetoshare:provenance"


def _from_table(
    cls: type[MatchClaimField],
    table: pa.Table,
    *,
    seed: int | None = None,
    minter: IdMinter | None = None,
) -> "MatchClaimField":
    """Implement :meth:`MatchClaimField.from_table`."""
    given = given_minter(seed, minter)
    if _OLD_PROVENANCE_KEY in (table.schema.metadata or {}):
        warnings.warn(
            f"The MatchClaim table states a provenance for all its rows in its "
            f"schema metadata ({_OLD_PROVENANCE_KEY.decode()!r}), as an earlier "
            f"format did; it is not read: each row's provenance is its own "
            f"'provenance' cell.",
            UserWarning,
            stacklevel=4,
        )
    columns = cls.struct_schema().names
    missing = [name for name in columns if name not in table.column_names]
    if missing:
        raise ValueError(
            f"A MatchClaim table holds one column per MatchClaim property, "
            f"{columns}; this table lacks {missing}."
        )
    for sub_field in cls.struct_schema():
        stored = table.schema.field(sub_field.name).type
        if stored != sub_field.type:
            raise ValueError(
                f"Column {sub_field.name!r} has type {stored}, which is not "
                f"the type of the MatchClaim property, {sub_field.type}."
            )
    further_names = [name for name in table.column_names if name not in columns]
    further = (
        pa.table({name: table.column(name).combine_chunks() for name in further_names})
        if further_names
        else None
    )
    # Memory holds one spelling of a value (2/4 is held as 1/2), so the
    # cells compare by value wherever they are compared.
    table = _node_cells_converted(
        table.select(columns), lambda cells, _locate: in_lowest_terms(cells)
    )
    struct_array = pa.StructArray.from_arrays(
        [table.column(name).combine_chunks() for name in columns],
        fields=list(cls.struct_schema()),
    )
    # Each row states its own provenance; the table states none for all.
    cls._refuse_malformed(struct_array)
    return cls._admitted(struct_array, provenance=None, further=further, minter=given)


def _first_row(
    mask: pa.Array, parents: pa.Array | None
) -> tuple[int, int | None] | None:
    """The first row *mask* holds, and the node's position in it for a node mask."""
    filled = _filled(mask, pa.scalar(False))
    if not pc.any(filled).as_py():
        return None
    index = pc.index(filled, True).as_py()
    if parents is None:
        return index, None
    row = parents[index].as_py()
    return row, index - pc.index(parents, pa.scalar(row, parents.type)).as_py()


def _repeated_rows(table: pa.Table, keys: list[str]) -> tuple[int, str] | None:
    """The first row holding two nodes equal in *keys*, and their timeline.

    *table* holds a ``row`` column, ``timeline_id`` and the *keys*.
    """
    if table.num_rows == 0:
        return None
    counts = table.group_by(["row", *keys], use_threads=False).aggregate(
        [("row", "count")]
    )
    repeated = counts.filter(pc.greater(counts.column("row_count"), pa.scalar(1)))
    if repeated.num_rows == 0:
        return None
    first = repeated.take(pc.sort_indices(repeated, [("row", "ascending")])).slice(0, 1)
    return first.column("row")[0].as_py(), first.column("timeline_id")[0].as_py()


def _refuse_malformed(data: pa.StructArray, labels: np.ndarray | None = None) -> None:
    """Implement :meth:`MatchClaimField._refuse_malformed`."""
    from timetoalign.alignment.claims import MatchClaimField, _flat_nodes, _rows_with

    n = len(data)
    if n == 0:
        return
    synchronous = data.field("is_synchronous")
    certainty = data.field("certainty")
    lists = data.field("nodes")
    lengths = _filled(pc.list_value_length(lists), pa.scalar(0, pa.int32()))
    flat, parents = _flat_nodes(data)
    parents = pc.cast(parents, pa.int64())
    node_sync = _filled(synchronous.take(parents), pa.scalar(False))
    events = _struct_child(flat, "event_id")
    timelines = _struct_child(flat, "timeline_id")
    start = _struct_child(flat, "start")
    end = _struct_child(flat, "end")
    nomatch = _filled(_compared("equal", events, NOMATCH), pa.scalar(False))

    def repeated(mask: pa.Array, keys: list[str]) -> tuple[int, str] | None:
        """The first row holding two nodes of *mask* equal in *keys*."""
        leaves = _leaf_columns(
            pa.Table.from_arrays(
                [parents, *(_struct_child(flat, key) for key in keys)],
                names=["row", *keys],
            )
        )
        return _repeated_rows(leaves.filter(mask), leaves.column_names[1:])

    row_checks: list[tuple[pa.Array, str]] = [
        (pc.is_null(lists), "holds no nodes"),
        (
            pc.and_(pc.is_valid(lists), pc.less(lengths, pa.scalar(2, pa.int32()))),
            "holds fewer than two nodes; a MatchClaim has at least two",
        ),
    ]
    for mask, reason in row_checks:
        found = _first_row(mask, None)
        if found is not None:
            raise ValueError(
                f"MatchClaim table row {_label(found[0], labels)} {reason}."
            )
    checks: tuple[tuple[pa.Array, pa.Array | None, str], ...] = (
        (flat.is_null(), parents, "is null"),
        (pc.is_null(timelines), parents, "names no timeline_id"),
        (
            pc.is_null(events),
            parents,
            f"names no event_id (a node without an event holds {NOMATCH} or "
            f"{CHUNK})",
        ),
        (pc.is_null(synchronous), None, "states no is_synchronous"),
        (
            pc.and_(node_sync, nomatch),
            parents,
            f"names {NOMATCH} on a synchronous MatchClaim; {NOMATCH} stands only "
            f"on a MatchClaim that is not synchronous",
        ),
        (
            pc.and_(
                pc.invert(_filled(synchronous, pa.scalar(True))),
                pc.invert(_rows_with(pc.invert(nomatch), parents, n)),
            ),
            None,
            f"names {NOMATCH} on every node; a NOMATCH MatchClaim names an event "
            f"on at least one node",
        ),
        (
            pc.and_(nomatch, pc.is_valid(_struct_child(flat, "event_name"))),
            parents,
            f"is {NOMATCH} and has a name; a NOMATCH node has no name",
        ),
        (
            pc.and_(nomatch, pc.or_(start.is_valid(), end.is_valid())),
            parents,
            f"is {NOMATCH} and holds a coordinate; a NOMATCH node holds none",
        ),
        (
            pc.and_(end.is_valid(), start.is_null()),
            parents,
            "has an end but no start",
        ),
        (
            pc.and_(
                _filled(_compared("equal", events, CHUNK), pa.scalar(False)),
                start.is_null(),
            ),
            parents,
            f"is {CHUNK} without a start",
        ),
        (
            pc.and_(node_sync, start.is_null()),
            parents,
            "holds no start; every node of a synchronous MatchClaim holds one",
        ),
        (
            pc.and_(
                _filled(synchronous, pa.scalar(False)),
                pc.and_(
                    _rows_with(end.is_valid(), parents, n),
                    _rows_with(end.is_null(), parents, n),
                ),
            ),
            None,
            "is synchronous and holds an end on some of its nodes only; every "
            "node has an end, or none (an interval or an instant as a whole)",
        ),
        (
            pc.or_(
                pc.less(certainty, pa.scalar(0.0)),
                pc.greater(certainty, pa.scalar(1.0)),
            ),
            None,
            "has a certainty outside [0, 1]",
        ),
    )
    for mask, node_parents, reason in checks:
        found = _first_row(mask, node_parents)
        if found is not None:
            row, j = found
            row = _label(row, labels)
            place = f"row {row}" if node_parents is None else _node_path(row, j)
            raise ValueError(f"MatchClaim table {place} {reason}.")
    twice = repeated(nomatch, ["timeline_id"])
    if twice is not None:
        raise ValueError(
            f"MatchClaim table row {_label(twice[0], labels)} names {NOMATCH} "
            f"twice on timeline "
            f"{quote_id(twice[1])}; at most one NOMATCH node per timeline."
        )
    identical = repeated(
        pa.array(np.ones(len(flat), dtype=bool), type=pa.bool_()),
        ["timeline_id", "event_id", "start", "end"],
    )
    if identical is not None:
        raise ValueError(
            f"MatchClaim table row {_label(identical[0], labels)} holds two "
            f"identical nodes on "
            f"timeline {quote_id(identical[1])} (same event, start and end)."
        )
    MatchClaimField._refuse_two_axes(data)


def _refuse_null_coordinates(
    data: pa.StructArray,
    given_start: pa.Array,
    given_end: pa.Array,
    labels: np.ndarray | None = None,
) -> None:
    """Implement :meth:`MatchClaimField._refuse_null_coordinates`."""
    from timetoalign.alignment.claims import _flat_nodes

    flat, parents = _flat_nodes(data)
    parents = pc.cast(parents, pa.int64())
    for name, given in (("start", given_start), ("end", given_end)):
        found = _first_row(pc.and_(given, _struct_child(flat, name).is_null()), parents)
        if found is not None:
            raise ValueError(
                f"MatchClaim table "
                f"{_node_path(_label(found[0], labels), found[1], name)}: the "
                f"coordinate is null."
            )


def _refuse_two_axes(data: pa.StructArray) -> None:
    """Implement :meth:`MatchClaimField._refuse_two_axes`."""
    from timetoalign.alignment.claims import _flat_nodes

    flat, _parents = _flat_nodes(data)
    timeline = _struct_child(flat, "timeline_id")
    cell = _struct_array(
        pa.concat_arrays([_struct_child(flat, name) for name in _NODE_CELLS])
    )
    axes = pa.table(
        {
            "timeline": pa.concat_arrays([timeline, timeline]),
            "unit": _struct_child(cell, "unit"),
            "number_type": _struct_child(cell, "number_type"),
        }
    ).filter(cell.is_valid())
    distinct = axes.group_by(["timeline", "unit", "number_type"]).aggregate([])
    counts = distinct.group_by("timeline").aggregate([("unit", "count")])
    repeated = counts.filter(pc.greater(counts.column("unit_count"), pa.scalar(1)))
    if repeated.num_rows:
        timeline_id = repeated.column("timeline")[0].as_py()
        stated = distinct.filter(
            pc.equal(distinct.column("timeline"), timeline_id)
        ).to_pylist()
        described = " and ".join(
            f"{axis['unit']} ({axis['number_type']})" for axis in stated[:2]
        )
        raise ValueError(
            f"The MatchClaim table holds coordinates of timeline "
            f"{quote_id(timeline_id)} in {described}: the coordinates of "
            f"one timeline are on its one axis."
        )


def _node_array(
    cls: type[MatchClaimField],
    offsets: pa.Array,
    nodes: Mapping[str, pa.Array],
) -> pa.ListArray:
    """Implement :meth:`MatchClaimField._node_array`."""
    list_type = cls.struct_schema().field("nodes").type
    node_type = list_type.value_type
    count = len(next(iter(nodes.values())))
    values = pa.StructArray.from_arrays(
        [
            (
                nodes[sub_field.name]
                if sub_field.name in nodes
                else pa.nulls(count, type=sub_field.type)
            )
            for sub_field in node_type
        ],
        fields=list(node_type),
    )
    return pa.ListArray.from_arrays(offsets, values, type=list_type)


def _used_prefixes(self: MatchClaimField) -> list[str]:
    """Implement :meth:`MatchClaimField._used_prefixes`."""
    entries: list[dict[str, Any]] = []
    if self._provenance is not None:
        entries.append(self._provenance.to_dict())
    data = self._struct_array()
    if len(data):
        # ``flatten`` carries a null parent over to its children.
        provenance = _struct_array(
            _struct_members(data)[self.struct_schema().get_field_index("provenance")]
        )
        members = {
            member.name: column
            for member, column in zip(provenance.type, _struct_members(provenance))
        }
        beliefs = pc.list_flatten(members["beliefs"])
        references = [
            pc.list_flatten(members["stated_by"]),
            pc.list_flatten(members["basis"]),
            members["service"],
            beliefs.flatten()[beliefs.type.get_field_index("actor")],
        ]
        entries.append(
            {
                "stated_by": sorted(
                    {
                        text
                        for column in references
                        for text in pc.unique(column).to_pylist()
                        if text is not None
                    }
                )
            }
        )
        entries.extend(
            {"method": method}
            for method in pc.unique(members["method"]).to_pylist()
            if method is not None
        )
    return used_prefixes({"provenance": entries})


def _to_dict(self: MatchClaimField) -> dict[str, Any]:
    """Implement :meth:`MatchClaimField.to_dict`."""
    rows = _struct_array_rows(self._struct_array())
    for row in rows:
        for node in (row or {}).get("nodes") or ():
            for name in _NODE_CELLS:
                if node is not None and node[name] is not None:
                    node[name] = _coordinate_to_dict(cell_coordinate(node[name]))
    return {
        "provenance": (
            self._provenance.to_dict() if self._provenance is not None else None
        ),
        "rows": rows,
    }


def _to_parquet(self: MatchClaimField, path: str | os.PathLike[str]) -> Path:
    """Implement :meth:`MatchClaimField.to_parquet`."""
    import pyarrow.parquet as pq

    missing = pc.is_null(self._ids)
    if pc.any(missing).as_py():
        row = pc.index(missing, True).as_py()
        raise ValueError(
            f"MatchClaim table row {row} holds no id, and every MatchClaim "
            f"of the file holds one."
        )
    table = self.package_table
    target = self._file_path(path)
    if target.exists():
        self._refuse_unless_succeeding(type(self).from_parquet(target))
    temporary = target.with_name(f".{target.name}.writing")
    try:
        pq.write_table(table, temporary)
        os.replace(temporary, target)
    finally:
        temporary.unlink(missing_ok=True)
    return target


def _first_difference(before: pa.Table, after: pa.Table) -> tuple[int, str] | None:
    """The first index and leaf column where two equally long tables differ."""
    before = _leaf_columns(before)
    after = _leaf_columns(after)
    for name in before.column_names:
        old = before.column(name).combine_chunks()
        new = after.column(name).combine_chunks()
        same = pc.or_(
            _filled(_compared("equal", old, new), pa.scalar(False)),
            pc.and_(pc.is_null(old), pc.is_null(new)),
        )
        if not pc.all(same).as_py():
            return pc.index(same, False).as_py(), name
    return None


def _refuse_unless_succeeding(
    self: MatchClaimField, existing: "MatchClaimField"
) -> None:
    """Implement :meth:`MatchClaimField._refuse_unless_succeeding`."""
    old_ids = existing._ids
    if len(old_ids) == 0:
        return
    positions = pc.index_in(old_ids, value_set=self._ids)
    if positions.null_count:
        row = pc.index(pc.is_null(positions), True).as_py()
        raise ValueError(
            f"The new MatchClaim table lacks the MatchClaim "
            f"{quote_id(old_ids[row].as_py())} of the existing one: a "
            f"MatchClaim is never removed; record the belief 'false' in it "
            f"instead (AlignmentBundle.add_match_claim_belief)."
        )
    old = pa.Table.from_struct_array(existing._struct_array())
    new = pa.Table.from_struct_array(self._struct_array()).take(positions)
    # Node order carries no meaning: both tables' nodes in the canonical order.
    given_nodes = old.column("nodes").combine_chunks()
    old_nodes, old_order = _canonical_nodes(given_nodes)
    new_nodes = _canonical_nodes(new.column("nodes"))[0]
    changed = _first_difference(
        old.drop_columns(["provenance", "nodes"]).append_column(
            "nodes", pc.list_value_length(old_nodes)
        ),
        new.drop_columns(["provenance", "nodes"]).append_column(
            "nodes", pc.list_value_length(new_nodes)
        ),
    )
    if changed is None:
        # Each row holds as many nodes in both, so the nodes pair up.
        node_changed = _first_difference(
            pa.Table.from_struct_array(_struct_array(pc.list_flatten(old_nodes))),
            pa.Table.from_struct_array(_struct_array(pc.list_flatten(new_nodes))),
        )
        if node_changed is not None:
            # Name the node at its position in the existing table as given.
            given_index = old_order[node_changed[0]].as_py()
            row = pc.list_parent_indices(given_nodes)[given_index].as_py()
            offsets = given_nodes.offsets
            first = given_index - (offsets[row].as_py() - offsets[0].as_py())
            changed = (row, f"nodes[{first}].{node_changed[1]}")
    if changed is not None:
        row, name = changed
        raise ValueError(
            f"The new MatchClaim table changes the MatchClaim "
            f"{quote_id(old_ids[row].as_py())} of the existing one in "
            f"{name!r}: only a MatchClaim's provenance may change; a "
            f"correction is a new MatchClaim under a new id."
        )
