"""Typed construction and comparison helpers shared by alignment tests."""

from __future__ import annotations

import re
from collections.abc import Mapping
from fractions import Fraction
from pathlib import Path
from typing import Any

import pyarrow as pa
import pyarrow.parquet as pq

from timetoalign.alignment import MatchClaim
from timetoalign.alignment.claims import ClaimNode
from timetoalign.alignment.graph import MatchStamp
from timetoalign.core import NOMATCH, Coordinate, Provenance, TimeUnit


def make_match_stamp(
    *,
    coordinates: Mapping[str, Coordinate | int | float | Fraction],
    source_id: str | None = None,
    coordinate_units: Mapping[str, TimeUnit | str] | None = None,
    **kwargs: Any,
) -> MatchStamp:
    """Construct a MatchStamp with canonical typed coordinate storage.

    Args:
        coordinates: Timeline coordinates, already typed or numeric fixture values.
        source_id: Source timeline ID, defaulting to the first coordinate key.
        coordinate_units: Units for numeric fixture values; unspecified values use
            the dimensionless number unit.
        **kwargs: Remaining MatchStamp constructor fields.

    Returns:
        A MatchStamp whose coordinate entries are plain Coordinate scalars.
    """
    units = coordinate_units or {}
    typed = {
        timeline_id: (
            value
            if type(value) is Coordinate
            else Coordinate(value, TimeUnit(units.get(timeline_id, TimeUnit.number)))
        )
        for timeline_id, value in coordinates.items()
    }
    resolved_source = source_id or next(iter(typed), None)
    if resolved_source is None:
        raise ValueError("A typed test stamp requires at least one coordinate")
    return MatchStamp(coordinates=typed, source_id=resolved_source, **kwargs)


def event_id(timeline_id: str, coordinate: Coordinate) -> str:
    """The id a fixture gives the event at *coordinate* on *timeline_id*.

    A MatchClaim names the events it matches; a fixture claim built from
    positions names its events after them (``score@4``, ``audio@2.0``).
    The ids are names only: no timeline holds such an event unless the
    test adds it.
    """
    return f"{timeline_id}@{coordinate.value}"


def match_claim(
    timeline_a: str,
    coordinate_a: Coordinate,
    timeline_b: str,
    coordinate_b: Coordinate,
    *,
    end_a: Coordinate | None = None,
    end_b: Coordinate | None = None,
    id: str | None = None,  # noqa: A002 - the claim's id
    provenance: Provenance | None = None,
    certainty: float | None = 1.0,
) -> MatchClaim:
    """A synchronous, explicit MatchClaim between two fixture events.

    The claim names an event on each of its two nodes (:func:`event_id`):
    its first node holds *coordinate_a* on *timeline_a*, its second
    *coordinate_b* on *timeline_b*; with *end_a* and *end_b* it is an
    interval claim whose nodes end there. The coordinates are taken as
    given: a bundle refuses them unless each is on its timeline's own axis
    (unit and declared number type).
    """
    if (end_a is None) != (end_b is None):
        raise ValueError("An interval fixture claim takes end_a and end_b")
    return MatchClaim(
        nodes=(
            ClaimNode(
                timeline_id=timeline_a,
                event_id=event_id(timeline_a, coordinate_a),
                start=coordinate_a,
                end=end_a,
            ),
            ClaimNode(
                timeline_id=timeline_b,
                event_id=event_id(timeline_b, coordinate_b),
                start=coordinate_b,
                end=end_b,
            ),
        ),
        id=id,
        provenance=provenance,
        certainty=certainty,
    )


def nomatch_claim(
    timeline_id: str, event: str, *other_timeline_ids: str, **kwargs: Any
) -> MatchClaim:
    """A NOMATCH claim: *event* on *timeline_id* has no counterpart on the others.

    Its first node names *event*, each further node :data:`NOMATCH` on one
    of *other_timeline_ids*; no node holds a coordinate.

    Args:
        timeline_id: The event's timeline.
        event: The event's id.
        *other_timeline_ids: The timelines holding nothing for it, at least one.
        **kwargs: Remaining MatchClaim fields (``id``, ``certainty``, ``provenance``).
    """
    return MatchClaim(
        nodes=(
            ClaimNode(timeline_id=timeline_id, event_id=event),
            *(
                ClaimNode(timeline_id=other, event_id=NOMATCH)
                for other in other_timeline_ids
            ),
        ),
        is_synchronous=False,
        **kwargs,
    )


def conceptual_claim(
    timeline_a: str, event_a: str, timeline_b: str, event_b: str, **kwargs: Any
) -> MatchClaim:
    """A conceptual claim: two events correspond, without stating synchrony.

    Args:
        timeline_a: The first node's timeline.
        event_a: The event it names.
        timeline_b: The second node's timeline.
        event_b: The event it names.
        **kwargs: Remaining MatchClaim fields (``id``, ``certainty``, ``provenance``).
    """
    return MatchClaim(
        nodes=(
            ClaimNode(timeline_id=timeline_a, event_id=event_a),
            ClaimNode(timeline_id=timeline_b, event_id=event_b),
        ),
        is_synchronous=False,
        **kwargs,
    )


def node_column(table: pa.Table, index: int, key: str) -> list[Any]:
    """The *key* of node *index* in each row of a MatchClaim table."""
    return [nodes[index][key] for nodes in table.column("nodes").to_pylist()]


def with_node_column(
    table: pa.Table, index: int, key: str, values: list[Any]
) -> pa.Table:
    """*table* with the *key* of node *index* replaced, row by row, by *values*."""
    rows = table.column("nodes").to_pylist()
    for nodes, value in zip(rows, values, strict=True):
        nodes[index][key] = value
    at = table.schema.get_field_index("nodes")
    field = table.schema.field(at)
    return table.set_column(at, field, pa.array(rows, type=field.type))


def rows_by_id(table: pa.Table) -> list[dict[str, Any]]:
    """The rows of *table*, sorted by ``id``: tables compared whatever their
    row order, which no reader relies on."""
    return sorted(table.to_pylist(), key=lambda row: row["id"])


def assert_same_package(first: Path, second: Path) -> None:
    """Assert that the folders *first* and *second* hold the same package,
    whatever the order of their tables' rows: the same files, every Parquet
    table's rows equal by ID, every other file's bytes equal but for the
    digest and size a manifest records of a resource (a table's bytes
    follow its row order)."""

    def unsized(data: bytes) -> bytes:
        return re.sub(rb'(digest: "?[0-9a-f]+"?|size: \d+)\n', b"", data)

    names = sorted(
        p.relative_to(first).as_posix() for p in first.rglob("*") if p.is_file()
    )
    assert names == sorted(
        p.relative_to(second).as_posix() for p in second.rglob("*") if p.is_file()
    )
    for name in names:
        if name.endswith(".parquet"):
            assert rows_by_id(pq.read_table(second / name)) == rows_by_id(
                pq.read_table(first / name)
            ), name
        else:
            assert unsized((second / name).read_bytes()) == unsized(
                (first / name).read_bytes()
            ), name
