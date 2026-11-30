"""ClaimNode and MatchClaim scalars and the paired MatchClaimField.

This module implements the atomic and low-level alignment claims from the
multi-level alignment hierarchy:

- ClaimNode: One node of a MatchClaim: an event, or a sentinel, on one
  timeline, with its coordinates where it states them.
- MatchClaim: A claim relating two or more nodes (a hyperedge): their
  events correspond, or an event has no counterpart on other timelines
  (NOMATCH), with its provenance
  (:class:`~timetoalign.core.provenance.Provenance`) and certainty. A
  synchronous MatchClaim may state a position on a timeline holding no
  event for it: that node is the sentinel CHUNK.
- MatchClaimField: The MatchClaim table, a ``SemanticField[MatchClaim]``
  holding every kind of MatchClaim as columns, read from and written to a
  Parquet file: in a package, the file its ``MatchClaim`` resource names.

The hierarchy is:
    AlignmentAnchor -> MatchClaim -> MatchGraph -> MatchStamp -> MatchLine

Design:
    ClaimNode and MatchClaim are frozen pydantic v2 ``BaseModel`` scalars.
    A MatchClaim holds its nodes, at least two; two or more may lie on one
    timeline. Every coordinate a node holds is on its timeline's own axis,
    in the timeline's unit and declared number type
    (:meth:`MatchClaim.check_on_timelines`); a position given in another
    unit is converted through the timeline's C-Map before the claim exists.
    An :class:`~timetoalign.alignment.anchors.AlignmentAnchor` is a pair of
    a synchronous claim's nodes' coordinates, derived, never stored.

    ``MatchClaim`` is paired with ``MatchClaimField``, the MatchClaim table:
    one row per claim, one column per ``MatchClaim`` property. A provenance
    shared by every row is held once, at field level, and injected on read.
    A claim's id never changes once given, and a MatchClaim is addressed by
    its id alone: a table or a bundle holding an id refuses a second claim
    under it.
"""

from __future__ import annotations

import copy
import itertools
import logging
import os
import re
from collections.abc import Collection, Iterable, Iterator, Mapping, Sequence
from fractions import Fraction
from pathlib import Path
from typing import TYPE_CHECKING, Any, ClassVar, Literal, overload

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.compute as pc
from pydantic import (
    BaseModel,
    ConfigDict,
    PrivateAttr,
    field_serializer,
    field_validator,
    model_validator,
)
from timetoshare import DEFAULT_BELIEFS, BeliefState, check_belief_filter

from timetoalign.alignment import claim_io, claim_store
from timetoalign.alignment.anchors import (  # noqa: F401
    AlignmentAnchor,
    _axes,
    _Axis,
    _axis_of,
    _coordinate_from_dict,
    _coordinate_to_dict,
    _on_timeline,
    _refuse_off_axis,
)
from timetoalign.alignment.claim_events import (  # noqa: F401
    _STORED_FLOATS,
    ClaimSide,
    _as_given,
    _claimed_event,
    _claims_between_events,
    _event_coordinate,
    _event_id,
    _event_name,
    _event_position,
    _event_text,
    _held_events,
    _is_projection,
    _kept_names,
    _node_id,
    _placed,
    _projection_values,
    _recorded_names,
    _refuse_other_span,
    _refuse_past_the_end,
    _refuse_sentinel_id,
    _refuse_unstorable,
    _resolved_side,
    _Side,
)
from timetoalign.alignment.claim_io import (  # noqa: F401
    _COORDINATE_DICT_KEYS,
    _NODE_CELLS,
    _given,
    _label,
    _leaf_columns,
    _node_cells_converted,
    _node_path,
    _number_column,
    _timeline_cells,
    _with_children,
)
from timetoalign.alignment.claim_store import (  # noqa: F401
    _given_or_seeded_claim_id,
    _join_claims,
    _minted_claim_ids,
    _refuse_held_claim_ids,
)
from timetoalign.core import (
    ClaimType,
    Coordinate,
    CoordinateSpec,
    IdCoordinate,
    Interval,
    NumberType,
    TimeUnit,
)
from timetoalign.core.fields import (
    SemanticField,
    StructField,
    _compared,
    _filled,
    _if_else,
    _struct_array,
    _struct_array_of,
    _struct_array_rows,
    _struct_child,
    _valid_struct_cell,
    register_value_projector,
)
from timetoalign.core.ids import (
    CHUNK,
    CLAIM_PREFIX,
    NOMATCH,
    IdMinter,
    content_minter,
    quote_id,
    validate_id,
)
from timetoalign.core.provenance import (
    Belief,
    Provenance,
    belief_mask,
    provenance_array,
)
from timetoalign.core.retrieval import (
    CoordinateFormat,
    CoordinateResult,
    KeyCollection,
    Rounding,
    classify_dispatch_input,
    format_coordinates,
    validate_key_collection,
)
from timetoalign.core.time import (
    cell_coordinate,
    cells_from_package,
    compare_number_column,
    coordinate_cell_projector,
    package_cells,
)
from timetoalign.core.timestamp import _format_coordinate

if TYPE_CHECKING:
    from timetoalign.alignment.bundle import AlignmentBundle
    from timetoalign.alignment.stamps import MatchStamp
    from timetoalign.core.timestamp import ConversionMapsSpec

module_logger = logging.getLogger(__name__)


# region Beliefs and provenance


def _believed_entry(
    provenance: Provenance | None,
    belief: Belief,
    context: Mapping[str, Any] | None,
) -> Provenance:
    """*provenance* holding *belief*, which replaces its actor's earlier one.

    A MatchClaim stated without provenance gets an entry holding the belief
    alone; actors compare as IRIs under *context*
    (:meth:`~timetoalign.core.provenance.Provenance.with_belief`).
    """
    if provenance is None:
        return Provenance(beliefs=(belief,))
    return provenance.with_belief(belief, context=context)


def _provenance_lines(provenance: Provenance | None) -> list[tuple[str, str]]:
    """The labelled display lines of a claim's provenance (none without one).

    The paradata keys set, in order, on one line; the beliefs on another.
    """
    if provenance is None:
        return []
    described = provenance.to_dict()
    beliefs = described.pop("beliefs", [])
    lines: list[tuple[str, str]] = []
    if described:
        lines.append(
            (
                "Provenance",
                ", ".join(
                    f"{key}={' '.join(value) if isinstance(value, list) else value}"
                    for key, value in described.items()
                ),
            )
        )
    if beliefs:
        lines.append(
            (
                "Beliefs",
                "; ".join(
                    f"{belief['actor']} {belief['belief']} ({belief['date']})"
                    for belief in beliefs
                ),
            )
        )
    return lines


# endregion


# region MatchClaim


def _node_text(node: "ClaimNode") -> str:
    """A node as the one-line rendering shows it: timeline, position, CHUNK mark."""
    chunk = " [CHUNK]" if node.event_id == CHUNK else ""
    if node.start is None:
        return f"{node.timeline_id}{chunk}"
    if node.end is None:
        return f"{node.timeline_id}@{_format_coordinate(node.start)}{chunk}"
    return (
        f"{node.timeline_id}["
        f"{_format_coordinate(node.start)}-{_format_coordinate(node.end)}]{chunk}"
    )


def _node_position(node: "ClaimNode", *, separator: str = "--") -> str:
    """A node's position for the multi-line renderings (empty without one)."""
    if node.start is None:
        return ""
    if node.end is None:
        return f"@{_format_coordinate(node.start)}"
    return (
        f"[{_format_coordinate(node.start)} {separator} "
        f"{_format_coordinate(node.end)}]"
    )


class ClaimNode(BaseModel):
    """One node of a :class:`MatchClaim`: an event, or a sentinel, on one timeline.

    A node names its timeline and, there, the ID of an event or a sentinel,
    a reserved string no element takes as its ID: :data:`CHUNK` (a position
    the node states where its timeline holds no event for it) or
    :data:`NOMATCH` (its timeline holds nothing for the claim's other
    nodes). Its ``start`` and ``end`` are coordinates on its timeline's own
    axis (:meth:`MatchClaim.check_on_timelines`).

    Attributes:
        timeline_id: The node's timeline.
        event_id: The ID of an event on the timeline, :data:`CHUNK` or
            :data:`NOMATCH`.
        event_name: The event's name, or the name of the position a CHUNK
            node states (``None`` where not known, and on a NOMATCH node).
        start: The node's position, or ``None``.
        end: Its end, for an interval claim, or ``None``.
        parse_id: The parse of the file the node was read from (``None``
            for a node made by hand).

    Examples:
        >>> node = ClaimNode(
        ...     timeline_id="score", event_id="e001", start=Coordinate(8, "quarters")
        ... )
        >>> node
        ClaimNode(score@8 quarters: e001)
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    timeline_id: str
    event_id: str
    event_name: str | None = None
    start: Coordinate | None = None
    end: Coordinate | None = None
    parse_id: str | None = None

    @field_validator("start", "end", mode="before")
    @classmethod
    def _parse_coordinate(cls, value: Any) -> Any:
        """Accept the serialized coordinate dict as well as a Coordinate."""
        if isinstance(value, dict) and "unit" in value:
            return _coordinate_from_dict(value)
        if isinstance(value, IdCoordinate):
            return value.to_coordinate()
        return value

    @model_validator(mode="after")
    def _validate_node(self) -> "ClaimNode":
        """Refuse an end without a start, and a NOMATCH node holding more than its timeline.

        Raises:
            ValueError: If the node has an end but no start, or is
                :data:`NOMATCH` and holds a name or a coordinate.
        """
        if self.end is not None and self.start is None:
            raise ValueError(
                f"A node on timeline {quote_id(self.timeline_id)} has an end but "
                f"no start."
            )
        if self.event_id == NOMATCH:
            if self.event_name is not None:
                raise ValueError(
                    f"The node on timeline {quote_id(self.timeline_id)} is "
                    f"{NOMATCH} and names {self.event_name!r}: a NOMATCH node has "
                    f"no name."
                )
            if self.start is not None:
                raise ValueError(
                    f"The node on timeline {quote_id(self.timeline_id)} is "
                    f"{NOMATCH} and holds a coordinate: a NOMATCH node holds none."
                )
        return self

    @property
    def is_chunk(self) -> bool:
        """Whether the node is :data:`CHUNK`, a position without an event."""
        return self.event_id == CHUNK

    @property
    def is_nomatch(self) -> bool:
        """Whether the node is :data:`NOMATCH`."""
        return self.event_id == NOMATCH

    @property
    def is_event(self) -> bool:
        """Whether the node names an event (no sentinel)."""
        return self.event_id not in (CHUNK, NOMATCH)

    @field_serializer("start", "end")
    def _serialize_coordinate(
        self, coordinate: Coordinate | None
    ) -> dict[str, Any] | None:
        """Emit a coordinate through the shared JSON representation."""
        return None if coordinate is None else _coordinate_to_dict(coordinate)

    def to_dict(self) -> dict[str, Any]:
        """Serialize to a dictionary, its coordinates as coordinate dicts."""
        return self.model_dump(mode="json")

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "ClaimNode":
        """Deserialize from a dictionary (inverse of :meth:`to_dict`).

        Raises:
            ValueError: If a key is missing or unknown, or a value invalid.
        """
        return cls.model_validate(dict(data))

    def __repr__(self) -> str:
        position = _node_position(self).replace(" -- ", "-")
        return f"ClaimNode({self.timeline_id}{position}: {_event_text(self.event_id)})"

    def __str__(self) -> str:
        """The node with exact, unit-bearing coordinates."""
        return repr(self)


# A node's coordinates name their axes: a node's timeline is its own.
register_value_projector(ClaimNode, "start", coordinate_cell_projector)
register_value_projector(ClaimNode, "end", coordinate_cell_projector)


def _coordinate_order(coordinate: Coordinate | None) -> tuple[Any, ...]:
    """A coordinate's place in the canonical node order: missing first, then by value."""
    if coordinate is None:
        return (False,)
    return (True, coordinate.value, str(coordinate.unit), str(coordinate.number_type))


def _node_order_key(
    timeline_id: str,
    event_id: str,
    start: Coordinate | None,
    end: Coordinate | None,
    parse_id: str | None,
) -> tuple[Any, ...]:
    """A node's place in the canonical node order (:func:`_canonical_node_order`)."""
    return (
        timeline_id,
        event_id,
        _coordinate_order(start),
        _coordinate_order(end),
        (parse_id is not None, parse_id or ""),
    )


def _canonical_node_order(nodes: Sequence[ClaimNode]) -> tuple[ClaimNode, ...]:
    """The nodes in the canonical node order, which a claim's identity reads.

    By ``timeline_id``, ``event_id``, ``start``, ``end`` and ``parse_id``, a
    missing value first; coordinates by their exact value (a Fraction and a
    float compare exactly).
    """
    return tuple(
        sorted(
            nodes,
            key=lambda node: _node_order_key(
                node.timeline_id, node.event_id, node.start, node.end, node.parse_id
            ),
        )
    )


class MatchClaim(BaseModel):
    """A claim that events, or positions, on timelines correspond: a hyperedge.

    A MatchClaim relates its :attr:`nodes`, at least two, each a
    :class:`ClaimNode` naming a timeline and, there, an event or a sentinel
    (:data:`CHUNK`, :data:`NOMATCH`). Two or more nodes may lie on one
    timeline (a repeat); two identical nodes (same timeline, event, start
    and end) are refused. The nodes are kept in the order given, which
    carries no meaning: the content-minted id and equality read them in the
    canonical node order (by timeline, event, start, end and parse).

    - A synchronous claim states where its nodes coincide: every node has a
      ``start``, and either every node or none an ``end`` (the claim is an
      instant or an interval as a whole); each node is an event or
      :data:`CHUNK`, never :data:`NOMATCH`.
    - A claim that is not synchronous is conceptual (every node an event)
      or states absence: one or more NOMATCH nodes, at most one per
      timeline, each without a coordinate, and at least one node naming an
      event or :data:`CHUNK`. Its event nodes may hold coordinates.
    - A :data:`CHUNK` node, on any claim, synchronous or not, holds a
      ``start``: a position, which states nothing without one.

    Every coordinate is on its node's timeline's own axis, in the
    timeline's unit and declared number type (:meth:`check_on_timelines`).
    An alignment anchor is a pair of nodes' ``start`` (or ``end``)
    coordinates of a synchronous claim (:meth:`anchors`); nothing stores
    anchors. A MatchClaim is always stated: the correspondences a
    :class:`~timetoalign.alignment.graph.MatchGraph` infers through groups
    are the graph's own inferred edges, never MatchClaims.

    Two factories:
        (a) ``from_events``: Events (or positions) on timelines correspond.
        (b) ``nomatch``: An event has no equivalent on other timelines.

    Attributes:
        id: The claim's identifier, which alone addresses it: unique in
            the :class:`MatchClaimField` or ``AlignmentBundle`` holding the
            claim. It never changes: a table or bundle already holding it
            refuses the claim. A claim made without one mints one at
            construction (``claim_…``): from ``IdMinter(seed)`` when
            :meth:`from_events` or :meth:`nomatch` is given ``seed=``, else
            from the content minter of its other properties (:meth:`to_dict`
            without ``id``, its nodes in the canonical node order).
        is_synchronous: True if the nodes are temporally synchronous.
        nodes: The claim's nodes, at least two.
        certainty: How certain the claim is, in [0, 1] (1.0, certain;
            ``None``, not stated).
        provenance: How the claim was made and who believes it
            (:class:`~timetoalign.core.provenance.Provenance`), once for the
            whole claim.

    Examples:
        >>> from timetoalign.timelines.types import (
        ...     ContinuousLogicalTimeline,
        ...     ContinuousPhysicalTimeline,
        ... )
        >>> score = ContinuousLogicalTimeline(length=16, uid="score")
        >>> recording = ContinuousPhysicalTimeline(length=60.0, uid="recording")
        >>> claim = MatchClaim.from_events(
        ...     {"id": "e001", "name": "Note C4", "start": 8},
        ...     score,
        ...     {"id": "e042", "name": "Note C4", "start": 45.5},
        ...     recording,
        ... )
        >>> claim.nodes[0].event_id, claim.get_coordinate_for("score", format="coordinate")
        ('e001', Coordinate(Fraction(8, 1), quarters))

        >>> claim = MatchClaim.nomatch({"id": "orphan", "start": 12}, score, recording)
        >>> claim.anchors(), claim.claim_type.name, claim.nodes[1].event_id
        ([], 'nomatch', 'NOMATCH_SENTINEL')

        Two positions where neither timeline holds an event, CHUNK on both
        nodes:

        >>> claim = MatchClaim.from_events({"start": 4}, score, {"start": 30.0}, recording)
        >>> [node.timeline_id for node in claim.chunk_nodes], claim.claim_type.name
        (['score', 'recording'], 'event_match')
        >>> claim
        MatchClaim(instant: score@4 quarters [CHUNK] <-> recording@30 seconds [CHUNK])
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    id: str | None = None  # noqa: A003 — minted at construction where not given
    is_synchronous: bool = True
    nodes: tuple[ClaimNode, ...]
    certainty: float | None = 1.0
    provenance: Provenance | None = None

    # Runtime association with the owning bundle. A private attr takes no
    # part in the derived Arrow schema or the repr, and ``__eq__`` excludes it.
    _bundle: Any = PrivateAttr(default=None)

    @field_validator("certainty")
    @classmethod
    def _validate_certainty(cls, value: float | None) -> float | None:
        """Validate certainty is in the closed range [0, 1] where stated."""
        if value is not None and not 0.0 <= value <= 1.0:
            raise ValueError(f"Certainty must be in [0, 1], got {value}")
        return value

    @model_validator(mode="after")
    def _validate_claim(self) -> "MatchClaim":
        """Validate the ID, and the nodes against the claim's kind.

        A claim without an ID is minted one from the content minter of its
        other properties.
        """
        if self.id is not None:
            validate_id(self.id)
        nodes = self.nodes
        if len(nodes) < 2:
            raise ValueError(
                f"A MatchClaim has at least two nodes; this one has {len(nodes)}."
            )
        seen: dict[tuple[Any, ...], int] = {}
        for index, node in enumerate(nodes):
            if node.event_id == NOMATCH:
                # Refused by the NOMATCH rules below, which name the reason.
                continue
            key = (node.timeline_id, node.event_id, node.start, node.end)
            if key in seen:
                raise ValueError(
                    f"MatchClaim nodes[{seen[key]}] and nodes[{index}] are "
                    f"identical (timeline {quote_id(node.timeline_id)}, event "
                    f"{_event_text(node.event_id)}, same start and end)."
                )
            seen[key] = index
        for index, node in enumerate(nodes):
            # A CHUNK node is a position; without one it states nothing.
            if node.event_id == CHUNK and node.start is None:
                raise ValueError(
                    f"MatchClaim nodes[{index}] is {CHUNK} without a start."
                )
        if self.is_synchronous:
            for index, node in enumerate(nodes):
                if node.event_id == NOMATCH:
                    raise ValueError(
                        f"MatchClaim nodes[{index}] is {NOMATCH}, which stands only "
                        f"on a MatchClaim that is not synchronous: each node of a "
                        f"synchronous MatchClaim is an event or {CHUNK}."
                    )
                if node.start is None:
                    raise ValueError(
                        f"MatchClaim nodes[{index}] (timeline "
                        f"{quote_id(node.timeline_id)}) has no start: every node of "
                        f"a synchronous MatchClaim has one. Use is_synchronous=False "
                        f"for conceptual and NOMATCH claims."
                    )
            with_end = [node.end is not None for node in nodes]
            if any(with_end) and not all(with_end):
                raise ValueError(
                    f"MatchClaim nodes[{with_end.index(not with_end[0])}] "
                    f"{'has no' if with_end[0] else 'has an'} end, nodes[0] "
                    f"{'has one' if with_end[0] else 'none'}: every node of a "
                    f"synchronous MatchClaim has an end, or none (an interval or an "
                    f"instant as a whole)."
                )
        else:
            nomatch_timelines: set[str] = set()
            for index, node in enumerate(nodes):
                if node.event_id != NOMATCH:
                    continue
                if node.timeline_id in nomatch_timelines:
                    raise ValueError(
                        f"MatchClaim nodes[{index}] is a second {NOMATCH} node on "
                        f"timeline {quote_id(node.timeline_id)}: at most one per "
                        f"timeline."
                    )
                nomatch_timelines.add(node.timeline_id)
            if all(node.event_id == NOMATCH for node in nodes):
                raise ValueError(
                    "A NOMATCH MatchClaim names an event on at least one node."
                )
        if self.id is None:
            content = {
                key: value for key, value in self.to_dict().items() if key != "id"
            }
            content["nodes"] = [
                node.to_dict() for node in _canonical_node_order(self.nodes)
            ]
            # Frozen model: its id is set once, here, through object.__setattr__.
            object.__setattr__(
                self,
                "id",
                content_minter(CLAIM_PREFIX, content).mint(CLAIM_PREFIX),
            )
        return self

    def __eq__(self, other: object) -> bool:
        """Compare every field, the nodes in the canonical node order.

        Node order carries no meaning, so two claims whose nodes differ only
        in their order are equal. A claim records the bundle holding it
        (:attr:`bundle`) for :meth:`get_matchstamp`; that is where the claim
        is, not what it claims, so it takes no part: a claim equals its copy
        read back from a :class:`MatchClaimField`, in a bundle or not.
        """
        if not isinstance(other, MatchClaim):
            return NotImplemented
        if type(self) is not type(other):
            return False
        mine = {**self.__dict__, "nodes": _canonical_node_order(self.nodes)}
        theirs = {**other.__dict__, "nodes": _canonical_node_order(other.nodes)}
        return mine == theirs

    def __hash__(self) -> int:
        """Hash the id, which equal claims share whatever their node order."""
        return hash(self.id)

    def __deepcopy__(self, memo: dict[int, Any] | None = None) -> "MatchClaim":
        """Copy every field deeply; never copy the bundle holding the claim.

        The bundle back-reference (:attr:`bundle`) records where the claim
        is. A copy is not among that bundle's claims, so it is held by no
        bundle and :attr:`bundle` is ``None`` -- unless the bundle itself is
        being copied in the same operation, whose copy then holds the
        claim's copy. Copying the bundle along with one claim would copy
        every other claim it holds, so a deep copy would cost as much as the
        whole alignment.

        Args:
            memo: The memo dictionary of :func:`copy.deepcopy`.

        Returns:
            The copy.
        """
        memo = {} if memo is None else memo
        copied = copy.copy(self)
        object.__setattr__(copied, "__dict__", copy.deepcopy(self.__dict__, memo))
        held_by = self._bundle
        copied._bundle = None if held_by is None else memo.get(id(held_by))
        return copied

    @property
    def is_interval(self) -> bool:
        """Whether this is a synchronous interval claim (its nodes have ends)."""
        return self.is_synchronous and self.nodes[0].end is not None

    @property
    def claim_type(self) -> ClaimType:
        """The semantic kind of this claim, derived from its structure.

        The classification reads only ``is_synchronous`` and whether a node
        is :data:`NOMATCH` — no stored field records the kind, so it always
        reflects the claim's current shape.

        Returns:
            The :class:`~timetoalign.core.enums.ClaimType` for this claim.

        The cases, in evaluation order:

        | Condition                                   | Result          |
        |---------------------------------------------|-----------------|
        | synchronous (each node an event or CHUNK)   | ``event_match`` |
        | non-synchronous, a NOMATCH node             | ``nomatch``     |
        | non-synchronous, every node an event        | ``conceptual``  |
        """
        if self.is_synchronous:
            return ClaimType.event_match
        if any(node.event_id == NOMATCH for node in self.nodes):
            return ClaimType.nomatch
        return ClaimType.conceptual

    @property
    def chunk_nodes(self) -> tuple[ClaimNode, ...]:
        """The nodes that are :data:`CHUNK`, in the claim's order.

        Empty for a claim naming an event on each node, a NOMATCH or a
        conceptual claim.
        """
        return tuple(node for node in self.nodes if node.event_id == CHUNK)

    @property
    def is_nomatch(self) -> bool:
        """Whether a named event is claimed to have no counterpart."""
        return self.claim_type is ClaimType.nomatch

    @property
    def is_conceptual(self) -> bool:
        """Whether this is a structural correspondence with no anchors."""
        return self.claim_type is ClaimType.conceptual

    @property
    def bundle(self) -> Any:
        """The AlignmentBundle this claim belongs to, if set."""
        return self._bundle

    def set_bundle(self, bundle: Any) -> None:
        """Associate this claim with an AlignmentBundle.

        This is called automatically when claims are added to a bundle.
        Once set, ``get_matchstamp(from_graph=True)`` can be called
        without passing the bundle explicitly.

        Args:
            bundle: The AlignmentBundle containing this claim.
        """
        # Private attrs are mutable on frozen pydantic models.
        self._bundle = bundle

    @property
    def timelines(self) -> tuple[str, ...]:
        """The distinct timeline IDs of the nodes, in node order."""
        return tuple(dict.fromkeys(node.timeline_id for node in self.nodes))

    def nodes_on(self, timeline_id: str) -> tuple[ClaimNode, ...]:
        """The claim's nodes on one timeline, in node order.

        Args:
            timeline_id: The timeline.

        Returns:
            One node, or several for a repeat.

        Raises:
            KeyError: If no node lies on the timeline.
        """
        found = tuple(node for node in self.nodes if node.timeline_id == timeline_id)
        if not found:
            raise KeyError(
                f"Timeline {timeline_id!r} holds no node of this MatchClaim. "
                f"Available timelines: {list(self.timelines)}"
            )
        return found

    def _node_on(self, timeline_id: str, plural: str) -> ClaimNode:
        """The one node on *timeline_id*, refusing a repeat in favour of *plural*.

        Raises:
            KeyError: If no node lies on the timeline.
            ValueError: If several do.
        """
        found = self.nodes_on(timeline_id)
        if len(found) > 1:
            raise ValueError(
                f"The MatchClaim has {len(found)} nodes on timeline "
                f"{quote_id(timeline_id)}; {plural} returns all of them."
            )
        return found[0]

    def check_on_timelines(
        self, timelines: Iterable[Any] | Mapping[str, Any]
    ) -> "MatchClaim":
        """Refuse this claim unless every coordinate is on its timeline's axis.

        Every coordinate the claim holds (each node's ``start`` and ``end``)
        must be in its node's timeline's unit and declared number type.
        Every factory that receives the timelines runs this check.

        Args:
            timelines: The timelines of the nodes holding coordinates:
                timelines, or a mapping from a timeline id to a timeline or
                its ``(unit, number_type)`` pair. Further timelines are not
                read.

        Returns:
            This claim.

        Raises:
            ValueError: If a node holds a coordinate on a timeline whose axis
                is not given, or a coordinate is not on its timeline's axis.
        """
        axes = _axes(timelines)
        for index, node in enumerate(self.nodes):
            for name in ("start", "end"):
                coordinate = getattr(node, name)
                if coordinate is None:
                    continue
                where = f"nodes[{index}].{name}"
                if node.timeline_id not in axes:
                    raise ValueError(
                        f"{where} is on timeline {quote_id(node.timeline_id)}, "
                        f"whose axis is not given"
                    )
                _refuse_off_axis(
                    coordinate.unit,
                    coordinate.number_type,
                    axes[node.timeline_id],
                    timeline_id=node.timeline_id,
                    where=where,
                )
        return self

    @overload
    def get_coordinate_for(
        self,
        timeline_id: str,
        *,
        format: Literal["id_coordinate"] = ...,
        rounding: Rounding = ...,
    ) -> IdCoordinate: ...

    @overload
    def get_coordinate_for(
        self,
        timeline_id: str,
        *,
        format: Literal["coordinate"],
        rounding: Rounding = ...,
    ) -> Coordinate: ...

    @overload
    def get_coordinate_for(
        self,
        timeline_id: str,
        *,
        format: CoordinateFormat,
        rounding: Rounding = ...,
    ) -> CoordinateResult | pd.Series: ...

    def get_coordinate_for(
        self,
        timeline_id: str,
        *,
        format: CoordinateFormat = "id_coordinate",
        rounding: Rounding = "round",
    ) -> CoordinateResult | pd.Series:
        """Return the start coordinate of the claim's node on one timeline.

        Args:
            timeline_id: The timeline to get the coordinate for.
            format: Requested coordinate output format.
            rounding: Integral projection mode.

        Returns:
            The requested start-coordinate projection.

        Raises:
            KeyError: If no node lies on the timeline.
            ValueError: If several nodes lie on it (:meth:`get_coordinates_for`
                returns all), or the node holds no coordinate.
        """
        node = self._node_on(timeline_id, "get_coordinates_for")
        return format_coordinates(
            [self._start_of(node)],
            format=format,
            rounding=rounding,
            scalar=True,
            index=pd.Index([timeline_id]),
            series_name="coordinate",
        )

    @staticmethod
    def _start_of(node: ClaimNode) -> IdCoordinate:
        """The start of *node* on its timeline.

        Raises:
            ValueError: If the node holds no coordinate.
        """
        if node.start is None:
            raise ValueError(
                f"The node on timeline {quote_id(node.timeline_id)} (event "
                f"{_event_text(node.event_id)}) holds no coordinate."
            )
        return IdCoordinate.from_coordinate(node.start, node.timeline_id)

    def get_coordinates_for(
        self,
        timeline_ids: KeyCollection,
        *,
        format: CoordinateFormat = "id_coordinate",
        rounding: Rounding = "round",
    ) -> list[CoordinateResult] | pd.Series:
        """Return the start coordinates of the nodes on the given timelines.

        Every node on each timeline gives its coordinate, in node order, so
        a timeline holding two nodes (a repeat) gives two.

        Args:
            timeline_ids: Timeline IDs in retrieval order.
            format: Requested coordinate output format.
            rounding: Integral projection mode.

        Returns:
            A list of projections or canonical-value Series (indexed by
            timeline ID, an ID repeated for each of its nodes).

        Raises:
            KeyError: If no node lies on a timeline.
            ValueError: If a node holds no coordinate.
        """
        keys, index = validate_key_collection(timeline_ids)
        results: list[IdCoordinate] = []
        labels: list[str] = []
        for key in keys:
            for node in self.nodes_on(key):
                results.append(self._start_of(node))
                labels.append(key)
        if format == "series" and (index is None or len(labels) != len(keys)):
            index = pd.Index(labels)
        return format_coordinates(
            results,
            format=format,
            rounding=rounding,
            scalar=False,
            index=index,
            series_name="coordinate",
        )

    def get_interval_for(self, timeline_id: str) -> Interval:
        """Return the asserted interval of the claim's node on one timeline.

        Args:
            timeline_id: The timeline.

        Returns:
            The typed asserted interval.

        Raises:
            KeyError: If no node lies on the timeline.
            ValueError: If several nodes lie on it (:meth:`get_intervals_for`
                returns all), or the node holds no start and end.
        """
        return self._interval_of(self._node_on(timeline_id, "get_intervals_for"))

    def get_intervals_for(self, timeline_ids: KeyCollection) -> list[Interval]:
        """Return the asserted intervals of the nodes on the given timelines.

        Every node on each timeline gives its interval, in node order.

        Args:
            timeline_ids: Timeline IDs in retrieval order.

        Returns:
            The typed asserted intervals.

        Raises:
            KeyError: If no node lies on a timeline.
            ValueError: If a node holds no start and end.
        """
        keys, _index = validate_key_collection(timeline_ids)
        return [self._interval_of(node) for key in keys for node in self.nodes_on(key)]

    @staticmethod
    def _interval_of(node: ClaimNode) -> Interval:
        """The interval *node* asserts.

        Raises:
            ValueError: If the node holds no start, or no end.
        """
        if node.start is None:
            raise ValueError(
                f"The node on timeline {quote_id(node.timeline_id)} holds no "
                f"coordinate assertion."
            )
        if node.end is None:
            raise ValueError(
                f"The node on timeline {quote_id(node.timeline_id)} holds an "
                f"instant, no interval assertion."
            )
        return Interval(start=node.start, end=node.end)

    def get_coordinate(
        self,
        at: str | KeyCollection,
        timeline_id: None = None,
        *,
        format: CoordinateFormat = "id_coordinate",
        rounding: Rounding = "round",
    ) -> CoordinateResult | list[CoordinateResult] | pd.Series:
        """Dispatch a singular or plural timeline-key claim query.

        Args:
            at: One timeline ID or a collection of timeline IDs.
            timeline_id: Must be ``None`` because ``at`` carries the keys.
            format: Requested coordinate output format.
            rounding: Integral projection mode.

        Returns:
            The selected precise-getter result.
        """
        if timeline_id is not None:
            raise TypeError("MatchClaim.get_coordinate does not accept timeline_id")
        # A string is the one input classified as a key.
        if isinstance(at, str):
            return self.get_coordinate_for(at, format=format, rounding=rounding)
        branch = classify_dispatch_input(at, empty_is_keys=True)
        if branch == "keys":
            return self.get_coordinates_for(at, format=format, rounding=rounding)
        raise TypeError("MatchClaim.get_coordinate accepts timeline keys only")

    def connects(self, timeline_id: str) -> bool:
        """Whether a node of this claim lies on a timeline.

        Args:
            timeline_id: The timeline to check.

        Returns:
            True if the claim involves this timeline.
        """
        return any(node.timeline_id == timeline_id for node in self.nodes)

    def connects_both(self, timeline_a_id: str, timeline_b_id: str) -> bool:
        """Whether this claim joins two timelines: a node on each.

        Args:
            timeline_a_id: First timeline.
            timeline_b_id: Second timeline.

        Returns:
            True if a pair of the claim's nodes lies on these two timelines
            (one node on each; two nodes on the timeline when both are one).
        """
        if timeline_a_id == timeline_b_id:
            return sum(node.timeline_id == timeline_a_id for node in self.nodes) > 1
        return self.connects(timeline_a_id) and self.connects(timeline_b_id)

    def anchors(
        self, timeline_x: str | None = None, timeline_y: str | None = None
    ) -> list[AlignmentAnchor]:
        """The alignment anchors of a synchronous claim: pairs of its nodes.

        Each pair of nodes, taken in the canonical node order (by timeline,
        event, start, end and parse, as the claim's identity reads them), gives
        the anchor of their starts and, on an interval claim, the anchor of
        their ends: equal claims give the same anchors in the same order and
        orientation, whatever order their nodes were stored in. Given
        *timeline_x*, only the pairs with a node on it, that node first;
        given *timeline_y* too, only those whose other node lies on it. A
        claim that is not synchronous states no synchrony and gives none.

        Args:
            timeline_x: Where given, the timeline of each anchor's first
                coordinate.
            timeline_y: Where given (with *timeline_x*), the timeline of each
                anchor's second coordinate.

        Returns:
            The anchors, per pair the start's before the end's.

        Raises:
            TypeError: If *timeline_y* is given without *timeline_x*.
        """
        if timeline_y is not None and timeline_x is None:
            raise TypeError("anchors() takes timeline_y only with timeline_x")
        if not self.is_synchronous:
            return []
        found: list[AlignmentAnchor] = []
        for first, second in itertools.combinations(
            _canonical_node_order(self.nodes), 2
        ):
            pair = (first, second)
            if timeline_x is not None:
                if first.timeline_id == timeline_x and (
                    timeline_y is None or second.timeline_id == timeline_y
                ):
                    pass
                elif second.timeline_id == timeline_x and (
                    timeline_y is None or first.timeline_id == timeline_y
                ):
                    pair = (second, first)
                else:
                    continue
            for name in ("start", "end"):
                coordinate_a = getattr(pair[0], name)
                coordinate_b = getattr(pair[1], name)
                if coordinate_a is None or coordinate_b is None:
                    continue
                found.append(
                    AlignmentAnchor(
                        timeline_a_id=pair[0].timeline_id,
                        coordinate_a=coordinate_a,
                        timeline_b_id=pair[1].timeline_id,
                        coordinate_b=coordinate_b,
                    )
                )
        return found

    def get_matchstamp(
        self,
        *,
        bundle: "AlignmentBundle | None" = None,
        from_graph: bool = True,
        conversion_maps: "ConversionMapsSpec" = False,
    ) -> "MatchStamp | None":
        """Return a MatchStamp at this claim's start.

        With ``from_graph=True`` (the default), the method builds or retrieves
        the full MatchGraph for the coordinate of the claim's first node from
        the bundle's cache and returns the FULL MatchStamp combining
        timestamps from ALL groups connected at this coordinate.

        With ``from_graph=False``, constructs a **reduced** MatchStamp from
        only the timelines of this claim (no graph construction needed).

        Args:
            bundle: The ``AlignmentBundle`` containing this claim. Required
                for ``from_graph=True``. Provides group info and the
                MatchGraph cache.
            from_graph: If True (default), build/retrieve the full
                MatchGraph and return the FULL MatchStamp across ALL
                connected groups. If False, return a reduced MatchStamp of
                the claim's timelines.
            conversion_maps: C-map conversions available through unit lookup.
                Opt-in: defaults to ``False``.

        Returns:
            MatchStamp with coordinates, or None if this claim is
            non-synchronous.

        Raises:
            ValueError: If ``from_graph=True`` but no bundle is available
                (neither passed nor set via ``set_bundle()``), or, for the
                reduced stamp, two nodes lie on one timeline (a stamp holds
                one coordinate per timeline).

        Examples:
            A score and two performances, each in its own group, each
            claimed at the score's quarter 8:

            >>> from timetoalign.alignment import AlignmentBundle
            >>> from timetoalign.timelines.types import (
            ...     ContinuousLogicalTimeline,
            ...     ContinuousPhysicalTimeline,
            ... )
            >>> bundle = AlignmentBundle()
            >>> score = ContinuousLogicalTimeline(length=16, uid="score")
            >>> _ = bundle.add_timeline(score, as_group="score")
            >>> for n, seconds in ((1, 40.0), (2, 32.0)):
            ...     performance = ContinuousPhysicalTimeline(
            ...         length=seconds, uid=f"perf_{n}"
            ...     )
            ...     _ = bundle.add_timeline(performance, as_group=f"perf_{n}")
            ...     claim = MatchClaim.from_events(
            ...         {"id": "note_8", "start": 8},
            ...         score,
            ...         {"id": f"onset_{n}", "start": seconds / 2},
            ...         performance,
            ...         id=f"claim_{n}",
            ...     )
            ...     _ = bundle.add_match_claims([claim])
            >>> # claim: score <-> perf_2

            The full stamp (from the graph) reaches every connected timeline:

            >>> stamp = claim.get_matchstamp()  # uses the claim's bundle
            >>> stamp.n_timelines
            3
            >>> stamp.get_coordinate_for("perf_1", format="float")
            20.0

            The reduced stamp holds the claim's timelines only:

            >>> claim.get_matchstamp(from_graph=False).n_timelines
            2
        """
        if not self.is_synchronous:
            return None
        first = self.nodes[0]

        if from_graph:
            # Use provided bundle, or fall back to the claim's bundle
            effective_bundle = bundle if bundle is not None else self._bundle
            if effective_bundle is None:
                raise ValueError(
                    "bundle is required for from_graph=True. Either pass the "
                    "AlignmentBundle or ensure this claim was added to a bundle."
                )
            # The query is the claim's coordinate on its timeline's axis.
            return effective_bundle.get_matchstamp_at(
                self._start_of(first), conversion_maps=conversion_maps
            )
        # Reduced stamp: one coordinate per timeline of this claim.
        from timetoalign.alignment.graph import MatchStamp

        timelines = self.timelines
        if len(timelines) < len(self.nodes):
            raise ValueError(
                "The MatchClaim has two nodes on one timeline; a MatchStamp holds "
                "one coordinate per timeline. Use from_graph=True."
            )
        coords: dict[str, Coordinate] = {}
        for node in self.nodes:
            assert node.start is not None  # every synchronous node has one
            coords[node.timeline_id] = node.start
        effective_bundle = bundle if bundle is not None else self._bundle
        return MatchStamp(
            coordinates=coords,
            source_id=first.timeline_id,
            stated_pairs=list(itertools.combinations(timelines, 2)),
            inferred_pairs=[],
            source=effective_bundle,
            is_interpolated=False,
            conversion_maps=conversion_maps,
        )

    def with_belief(
        self, belief: Belief, *, context: Mapping[str, Any] | None = None
    ) -> "MatchClaim":
        """A copy of the claim whose provenance holds *belief*.

        Only the provenance changes: the belief replaces its actor's earlier
        one, every other actor's belief stands, and a claim stated without
        provenance gets an entry holding the belief alone. The copy is held
        by no bundle (:attr:`bundle` is ``None``); a bundle records a belief
        in a MatchClaim it holds with :meth:`AlignmentBundle.add_match_claim_belief
        <timetoalign.alignment.bundle.AlignmentBundle.add_match_claim_belief>`.

        Args:
            belief: The belief.
            context: The JSON-LD context under which actors compare as IRIs;
                ``None`` declares no prefix.

        Returns:
            The copy.
        """
        copied = self.model_copy(
            update={"provenance": _believed_entry(self.provenance, belief, context)}
        )
        copied._bundle = None
        return copied

    # region Factory Methods

    @classmethod
    def from_events(
        cls,
        *nodes: Any,
        coord_key: str = "start",
        end_coord_key: str | None = None,
        is_synchronous: bool = True,
        certainty: float = 1.0,
        provenance: Provenance | None = None,
        id: str | None = None,  # noqa: A002 — the claim's id
        seed: int | None = None,
    ) -> "MatchClaim":
        """Case (a): Events, or positions, on timelines correspond.

        *nodes* alternates an event dict and its timeline, one pair per
        node, at least two: ``from_events(event_a, timeline_a, event_b,
        timeline_b, ...)``. Two or more nodes may lie on one timeline.

        An event dict without ``id`` states a position where its timeline
        holds no event, and the node names :data:`CHUNK` there. A claim that
        is not synchronous holds the coordinates its event dicts give under
        the coordinate keys, and none where they give none.

        Each node's coordinate is placed on its timeline's axis: a number is
        a position on the timeline, in its unit and declared number type; a
        :class:`Coordinate` in another unit is converted through the
        timeline's C-Map; a coordinate in the timeline's unit but another
        number type is refused (:meth:`check_on_timelines`, which runs on
        the claim made).

        Args:
            *nodes: Per node an event dict, then its timeline. An event dict
                holds ``coord_key`` (and ``end_coord_key`` for an interval
                match) on a synchronous claim, where a claim that is not
                synchronous may hold them, and the event's ``id`` (without
                one, the node is CHUNK); it may hold ``name`` (the event's, or on a
                CHUNK node the stated position's) and ``parse_id`` (the
                parse of the file the event was read from).
            coord_key: Key for the start coordinate in event dicts.
            end_coord_key: Key for the end coordinate (creates an interval
                match).
            is_synchronous: Whether the events are temporally synchronous.
            certainty: How certain the claim is, in [0, 1].
            provenance: How the claim was made and who believes it.
            id: The claim's id; without one, it is minted (:class:`MatchClaim`).
            seed: The seed of the minter of a missing id.

        Returns:
            A MatchClaim with one node per pair given.

        Raises:
            TypeError: If *nodes* is not pairs of an event dict and a
                timeline, or names fewer than two nodes.
            ValueError: If an event dict's ``id`` is :data:`NOMATCH` or
                :data:`CHUNK` (a sentinel is no event), an event dict holds
                neither an ``id`` nor a start (a CHUNK node is a position),
                or a coordinate cannot be placed on its timeline's axis.
        """
        if len(nodes) % 2 or len(nodes) < 4:
            raise TypeError(
                "MatchClaim.from_events takes an event dict and its timeline per "
                f"node, at least two nodes; got {len(nodes)} positional argument(s)."
            )
        pairs = [(nodes[i], nodes[i + 1]) for i in range(0, len(nodes), 2)]
        made: list[ClaimNode] = []
        for index, (event, timeline) in enumerate(pairs):
            if not isinstance(event, Mapping):
                raise TypeError(
                    f"MatchClaim.from_events nodes[{index}] is "
                    f"{type(event).__name__}, not an event dict."
                )
            where = f"nodes[{index}]"
            coordinates: dict[str, Coordinate | None] = {"start": None, "end": None}
            for name, key in (("start", coord_key), ("end", end_coord_key)):
                # A synchronous claim requires the key; one that is not
                # records the coordinate where the event dict gives it.
                if key is None or (not is_synchronous and event.get(key) is None):
                    continue
                coordinates[name] = _on_timeline(
                    _event_coordinate(event[key]), timeline, f"{where}.{name}"
                )
            if event.get("id") is None and coordinates["start"] is None:
                raise ValueError(
                    f"MatchClaim.from_events nodes[{index}] is {CHUNK} without a "
                    f"start: an event dict without an id states a position, "
                    f"under {coord_key!r}."
                )
            parse_id = event.get("parse_id")
            made.append(
                ClaimNode(
                    timeline_id=timeline.id,
                    event_id=_node_id(dict(event), where),
                    event_name=_event_name(dict(event)),
                    parse_id=None if parse_id is None else str(parse_id),
                    **coordinates,
                )
            )
        claim = cls(
            id=_given_or_seeded_claim_id(id, seed),
            is_synchronous=is_synchronous,
            nodes=tuple(made),
            certainty=certainty,
            provenance=provenance,
        )
        return claim.check_on_timelines([timeline for _event, timeline in pairs])

    @classmethod
    def nomatch(
        cls,
        event: dict[str, Any],
        timeline: Any,
        *other_timelines: Any,
        certainty: float = 1.0,
        provenance: Provenance | None = None,
        id: str | None = None,  # noqa: A002 — the claim's id
        seed: int | None = None,
    ) -> "MatchClaim":
        """Case (b): An event has no equivalent on other timelines.

        Creates a non-synchronous claim without coordinates: its first node
        names the event, and each other timeline gets a node naming the
        NOMATCH sentinel (:data:`NOMATCH`).

        Args:
            event: Event dict from *timeline*; must hold ``id``, may hold
                ``name`` and ``parse_id``.
            timeline: The event's timeline.
            *other_timelines: The timelines on which the event has no
                counterpart (timelines, or their ids), at least one, each
                once.
            certainty: How certain the claim is, in [0, 1].
            provenance: How the claim was made and who believes it.
            id: The claim's id; without one, it is minted (:class:`MatchClaim`).
            seed: The seed of the minter of a missing id.

        Returns:
            A non-synchronous MatchClaim without coordinates.

        Raises:
            TypeError: If no other timeline is given.
            ValueError: If the event names no id, or names :data:`NOMATCH`
                or :data:`CHUNK` (a sentinel is no event), or an other
                timeline is given twice.
        """
        if not other_timelines:
            raise TypeError(
                "MatchClaim.nomatch takes at least one timeline without a "
                "counterpart."
            )
        parse_id = event.get("parse_id")
        nodes = [
            ClaimNode(
                timeline_id=timeline.id,
                event_id=_event_id(event, "event"),
                event_name=_event_name(event),
                parse_id=None if parse_id is None else str(parse_id),
            )
        ]
        for other in other_timelines:
            nodes.append(
                ClaimNode(
                    timeline_id=other if isinstance(other, str) else other.id,
                    event_id=NOMATCH,
                )
            )
        claim = cls(
            id=_given_or_seeded_claim_id(id, seed),
            is_synchronous=False,
            nodes=tuple(nodes),
            certainty=certainty,
            provenance=provenance,
        )
        return claim.check_on_timelines([timeline])

    # endregion

    @field_serializer("provenance")
    def _serialize_provenance(
        self, provenance: Provenance | None
    ) -> dict[str, Any] | None:
        """Emit the provenance as its dictionary, absent keys left out."""
        return None if provenance is None else provenance.to_dict()

    def to_dict(self) -> dict[str, Any]:
        """Serialize to dictionary for storage.

        The keys are the columns of the MatchClaim table, in its order
        (:attr:`MatchClaimField.table`), and the values those of a row of
        its dictionary (:meth:`MatchClaimField.to_dict`): ``nodes`` a list
        of node dicts (:meth:`ClaimNode.to_dict`), their coordinates
        coordinate dicts.
        """
        return self.model_dump(mode="json")

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "MatchClaim":
        """Deserialize from dictionary (inverse of :meth:`to_dict`).

        ``nodes`` is a list of node mappings (:meth:`ClaimNode.from_dict`)
        or :class:`ClaimNode` objects. A missing or null ``id`` is minted
        (:class:`MatchClaim`).

        Raises:
            ValueError: If the nodes are missing, or a node mapping holds a
                key no node has.
        """
        payload = dict(data)
        if not payload.get("provenance"):
            payload["provenance"] = None
        nodes = payload.get("nodes")
        if nodes is None:
            raise ValueError("Cannot deserialize MatchClaim: missing nodes.")
        payload["nodes"] = tuple(
            node if isinstance(node, ClaimNode) else ClaimNode.from_dict(node)
            for node in nodes
        )
        return cls.model_validate(payload)

    @classmethod
    def from_row(cls, row: dict[str, Any]) -> "MatchClaim":
        """Reconstruct a claim from a struct-shaped Arrow row dict.

        This is the entry point ``SemanticField.__getitem__`` uses to
        materialise a scalar from the backing struct array. Every coordinate
        cell (each node's ``start`` and ``end``) is read as the coordinate
        it stores, in its unit and number type; the rest of the row is the
        shape :meth:`from_dict` accepts.

        Args:
            row: The ``.as_py()`` dict of one struct-column element.

        Returns:
            A reconstructed :class:`MatchClaim`.
        """
        return cls._from_own_row(copy.deepcopy(row))

    @classmethod
    def _from_own_row(cls, payload: dict[str, Any]) -> "MatchClaim":
        """:meth:`from_row` on a row dict handed over to it, such as one of
        a ``to_pylist()`` made for it: its coordinate cells are replaced in
        place by their coordinates, so the caller keeps no use of it."""
        for node in payload.get("nodes") or ():
            for name in ("start", "end"):
                if node.get(name) is not None:
                    node[name] = cell_coordinate(node[name])
        return cls.from_dict(payload)

    def __repr__(self) -> str:
        # The badge is the claim kind, shown for every kind except a plain
        # event_match (which keeps the clean, badge-free form).
        claim_type = self.claim_type
        badge = (
            ""
            if claim_type is ClaimType.event_match
            else f" [{claim_type.name.upper()}]"
        )
        if not self.is_synchronous:
            joined = " <-> ".join(node.timeline_id for node in self.nodes)
            return f"MatchClaim({joined}{badge})"
        match_type = "interval" if self.is_interval else "instant"
        joined = " <-> ".join(_node_text(node) for node in self.nodes)
        return f"MatchClaim({match_type}: {joined}{badge})"

    def __str__(self) -> str:
        """Readable multi-line display showing claim details.

        Shows claim type, each node's timeline with its coordinates and its
        event, certainty (where below 1), provenance and beliefs.

        Examples:
            >>> from timetoalign.core.provenance import Belief
            >>> from timetoalign.timelines.types import (
            ...     ContinuousLogicalTimeline,
            ...     DiscreteLogicalTimeline,
            ... )
            >>> claim = MatchClaim.from_events(
            ...     {"id": "e001", "name": "Intro", "start": 0, "end": Fraction(1, 2)},
            ...     ContinuousLogicalTimeline(length=4, uid="score:clt_1"),
            ...     {"id": "e042", "name": "Intro", "start": 0, "end": 261},
            ...     DiscreteLogicalTimeline(length=1000, uid="perf:dlt_1"),
            ...     end_coord_key="end",
            ...     certainty=0.9,
            ...     provenance=Provenance(
            ...         method="imported",
            ...         service="https://example.org/partitura",
            ...         beliefs=(Belief(actor="ana", belief="true", date="2026-11-21"),),
            ...     ),
            ... )
            >>> print(claim)
            MatchClaim (synchronous, interval)
              Node 1:      score:clt_1  [0 quarters -- 1/2 quarters]
              Event 1:     e001 "Intro"
              Node 2:      perf:dlt_1  [0 ticks -- 261 ticks]
              Event 2:     e042 "Intro"
              Certainty:   0.9
              Provenance:  method=imported, service=https://example.org/partitura
              Beliefs:     ana true (2026-11-21)
        """
        # Header: synchronous claims report their instant/interval shape;
        # non-synchronous ones report their derived kind (NOMATCH vs CONCEPTUAL).
        if not self.is_synchronous:
            header = f"MatchClaim ({self.claim_type.name.upper()})"
        elif self.is_interval:
            header = "MatchClaim (synchronous, interval)"
        else:
            header = "MatchClaim (synchronous, instant)"

        lines = [header]
        for number, node in enumerate(self.nodes, start=1):
            position = _node_position(node)
            lines.append(
                f"  {f'Node {number}:':<12} {node.timeline_id}"
                + (f"  {position}" if position else "")
            )
            event = _event_text(node.event_id)
            if node.event_name:
                event = f'{event} "{node.event_name}"'
            lines.append(f"  {f'Event {number}:':<12} {event}")
            if node.parse_id is not None:
                lines.append(f"  {f'Parse {number}:':<12} {node.parse_id}")

        if self.certainty is not None and self.certainty < 1.0:
            lines.append(f"  Certainty:   {self.certainty}")
        for label, text in _provenance_lines(self.provenance):
            lines.append(f"  {label + ':':<12} {text}")

        return "\n".join(lines)

    def _repr_html_(self) -> str:
        """Return HTML representation for Jupyter notebooks.

        Displays the MatchClaim as a compact HTML block with claim details,
        one row per node and one for its event.
        """
        import html as html_mod

        from timetoalign.display.html import affordance_line

        # Header badge derives from the claim kind. A plain event_match keeps
        # the instant/interval colour scheme; every other kind shows its name.
        claim_type = self.claim_type
        if claim_type is ClaimType.event_match:
            if self.is_interval:
                badge_bg = "#e3f2fd"
                badge_text = "synchronous, interval"
            else:
                badge_bg = "#e8f5e9"
                badge_text = "synchronous, instant"
        else:  # nomatch, conceptual
            badge_bg = "#ffcdd2"
            badge_text = claim_type.name.upper()

        badge = (
            f"<span style='background: {badge_bg}; padding: 0 4px; "
            f"border-radius: 3px; font-size: 0.8em;'>{badge_text}</span>"
        )

        rows = []
        for number, node in enumerate(self.nodes, start=1):
            position = _node_position(node, separator="&ndash;")
            timeline = html_mod.escape(node.timeline_id)
            if position:
                timeline = f"<strong>{timeline}</strong>"
            rows.append(
                f"<tr><td>Node {number}</td><td>{timeline}</td>"
                f"<td>{position}</td></tr>"
            )
            shown = html_mod.escape(_event_text(node.event_id))
            if node.event_name:
                rows.append(
                    f"<tr style='color: #555; font-size: 0.9em;'>"
                    f"<td>Event {number}</td><td>{shown}</td>"
                    f'<td>"{html_mod.escape(node.event_name)}"</td></tr>'
                )
            else:
                rows.append(
                    f"<tr style='color: #555; font-size: 0.9em;'>"
                    f"<td>Event {number}</td><td colspan='2'>{shown}</td></tr>"
                )
            if node.parse_id is not None:
                rows.append(
                    f"<tr style='color: #666;'><td>Parse {number}</td>"
                    f"<td colspan='2'>{html_mod.escape(node.parse_id)}</td></tr>"
                )

        # Certainty and provenance rows
        described = _provenance_lines(self.provenance)
        if self.certainty is not None and self.certainty < 1.0:
            described.insert(0, ("Certainty", str(self.certainty)))
        for label, text in described:
            rows.append(
                f"<tr style='color: #666;'><td>{label}</td>"
                f"<td colspan='2'>{html_mod.escape(text)}</td></tr>"
            )

        return (
            f"<div style='font-family: monospace;'>"
            f"<strong>MatchClaim</strong> {badge}"
            f"<table style='border-collapse: collapse; margin-top: 4px;'>"
            f"<tbody>{''.join(rows)}</tbody>"
            f"</table>"
            f"{affordance_line(['claim.get_matchstamp()'])}"
            f"</div>"
        )


# endregion


# region MatchClaimField


def _flat_nodes(data: pa.StructArray) -> tuple[pa.StructArray, pa.Array]:
    """Every node of *data*'s rows, flattened, and the row each belongs to.

    Rows are never null (:class:`MatchClaimField`), so a row's nodes are
    the items of its ``nodes`` list.
    """
    nodes = data.field("nodes")
    return _struct_array(pc.list_flatten(nodes)), pc.list_parent_indices(nodes)


def _rows_with(node_mask: pa.Array, parents: pa.Array, n: int) -> pa.Array:
    """Boolean mask over *n* rows: those holding a node *node_mask* keeps."""
    kept = pc.filter(parents, _filled(node_mask, pa.scalar(False)))
    return pc.is_in(
        pa.array(np.arange(n, dtype=np.int64)), value_set=pc.cast(kept, pa.int64())
    )


def _rows_all(node_mask: pa.Array, parents: pa.Array, n: int) -> pa.Array:
    """Boolean mask over *n* rows: those every node of which *node_mask* keeps."""
    return pc.invert(
        _rows_with(pc.invert(_filled(node_mask, pa.scalar(False))), parents, n)
    )


def _belonging(
    timelines: pa.Array,
    parents: pa.Array,
    count: int,
    manifests: Iterable[Collection[str]],
) -> np.ndarray:
    """Per row of *count*, whether its MatchClaim belongs to one of *manifests*.

    *timelines* and *parents* are every node's timeline and row
    (:func:`_flat_nodes`); each manifest is given by the timelines it
    holds. A MatchClaim belongs to every manifest holding at least two of
    its distinct timelines; one whose nodes all lie on one timeline belongs
    to the manifest holding that timeline. A null timeline names none.
    Vectorized: no claim is materialised.
    """
    belongs = np.zeros(count, dtype=bool)
    if not count:
        return belongs
    named = pa.table(
        {"row": pc.cast(parents, pa.int64()), "timeline": timelines}
    ).filter(pc.is_valid(timelines))
    distinct = named.group_by(["row", "timeline"]).aggregate([])
    rows = distinct.column("row").to_numpy()
    total = np.bincount(rows, minlength=count)
    for held in manifests:
        listed = pa.array(sorted(held), pa.string())
        inside = pc.is_in(distinct.column("timeline"), value_set=listed)
        within = np.bincount(
            rows, weights=inside.to_numpy().astype(np.int64), minlength=count
        )
        belongs |= (within >= 2) | ((total == 1) & (within == 1))
    return belongs


class MatchClaimField(SemanticField[MatchClaim]):
    """The MatchClaim table: a ``SemanticField[MatchClaim]`` columnar store.

    ``MatchClaimField`` is the Field paired with the :class:`MatchClaim`
    scalar. It holds a large set of MatchClaims (millions of rows) as Arrow
    columns instead of one frozen :class:`MatchClaim` per claim; individual
    claims are materialised lazily, only when a row is indexed or iterated.
    Every kind of MatchClaim is a row like any other, its ``nodes`` a list
    of node structs (:class:`ClaimNode`). A node's event ID is never null:
    a node without an event holds its sentinel, :data:`NOMATCH` or
    :data:`CHUNK`; a NOMATCH node's name and coordinates are null, a CHUNK
    node's name names the stated position where one is given.

    Like every paired Field, its struct schema is derived from the scalar by
    :func:`~timetoalign.core.fields.derive_arrow_struct` — so a row's type is
    exactly ``MatchClaimField.pa_schema``. Its :attr:`table` (and the
    Parquet file :meth:`to_parquet` writes, ``match_claims.parquet``) has
    one column per top-level property of :class:`MatchClaim`, each nested as
    the property is. In memory, a provenance shared by every row may be held
    once at field level (or ``None``) and **injected on read**: the
    ``provenance`` column is left null, and :meth:`__getitem__` gives each
    materialised claim the field's provenance. Claims whose provenance
    differs, given to :meth:`from_claims`, carry it per row. A table written
    (:attr:`table`, :meth:`to_parquet`) states every row's provenance in
    that row's ``provenance`` cell, as TimeToShare's MatchClaim table does;
    no file states a provenance for all its rows.

    A MatchClaim is addressed by its id alone: an id held twice is refused,
    and an id never changes. A field never holds a row without an id: every
    constructor mints the missing ones (``claim_…``), from ``IdMinter(seed)``
    when given ``seed=``, from the minter given as ``minter=`` (a loader's),
    else from the content minter of the rows (every column but ``id``).
    Joining a :class:`~timetoalign.alignment.bundle.AlignmentBundle` mints
    nothing.

    Attributes:
        table: The claims as a :class:`pyarrow.Table` (read-only property),
            one column per ``MatchClaim`` property.
        provenance: Shared :class:`~timetoalign.core.provenance.Provenance`
            (or ``None``) applied to every materialised claim.

    Examples:
        >>> field = MatchClaimField.from_columns(
        ...     timeline_a_ids=["A", "A", "B"],
        ...     timeline_b_ids=["B", "C", "C"],
        ...     event_a_ids=["a1", "a1", "b1"],
        ...     event_b_ids=["b0", "c0", "c1"],
        ...     coordinate_a=[0, 0, 1],
        ...     coordinate_b=[10.0, 20.0, 21.0],
        ...     timelines={
        ...         "A": ("quarters", "fraction"),
        ...         "B": ("seconds", "float"),
        ...         "C": ("seconds", "float"),
        ...     },
        ...     provenance=Provenance(service="https://example.org/aligner"),
        ... )
        >>> len(field)
        3
        >>> field[0].timelines
        ('A', 'B')
    """

    #: The file name of the MatchClaim table beside a manifest.
    file_name: ClassVar[str] = "match_claims.parquet"
    #: The per-row values beside the nodes and the provenance that
    #: :meth:`from_claims` reads from each claim under its own name; the
    #: types are the derived struct's.
    _ROW_VALUES: ClassVar[tuple[str, ...]] = ("id", "is_synchronous", "certainty")

    # ── construction ──────────────────────────────────────────────────────

    @classmethod
    def from_columns(
        cls,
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
        """Build a field of event matches from parallel columns (the vectorized path).

        This is the constructor a bulk producer (e.g. an alignment loader)
        uses. It assembles the derived ``MatchClaim`` struct array straight
        from the parallel inputs and **never** materialises a single
        :class:`MatchClaim` Python object, so it scales to millions of rows.

        Each row is a synchronous claim of two nodes, the first on the
        row's timeline A, the second on its timeline B: each node an event
        ID or :data:`CHUNK` (a position on a timeline holding no event for
        it), and every coordinate a position on its node's timeline, written
        in that timeline's unit and declared number type. With the two end
        columns, every row with an end on both nodes is an interval claim.
        Claims of more than two nodes are built by :meth:`from_node_columns`.
        The ids are minted, in row order (:class:`MatchClaimField`). Names
        and parses are left null, and so is the ``provenance`` column (the
        shared provenance is injected on read). The field is checked against
        the timelines (:meth:`check_on_timelines`).

        Args:
            timeline_a_ids: Timeline-A ids, one per claim.
            timeline_b_ids: Timeline-B ids, one per claim.
            event_a_ids: The event on timeline A, or :data:`CHUNK`, one per
                claim.
            event_b_ids: The event on timeline B, or :data:`CHUNK`, one per
                claim.
            coordinate_a: The position of the first node, on timeline A.
            coordinate_b: The position of the second node, on timeline B.
            timelines: Every timeline the rows name: timelines, or a mapping
                from a timeline id to a timeline or its ``(unit,
                number_type)`` pair.
            end_coordinate_a: The end of each event on timeline A (null on
                both nodes for an instant claim).
            end_coordinate_b: The end of each event on timeline B.
            certainty: How certain every claim is, in [0, 1].
            provenance: Shared provenance for every claim in the field.
            seed: The seed of the minter of the ids.
            minter: The minter of the ids (a loader's).

        Returns:
            A new :class:`MatchClaimField`.

        Raises:
            TypeError: If both *seed* and *minter* are given.
            ValueError: If the inputs do not all have the same length, a row
                names no event ID or sentinel on a node (a null), names
                :data:`NOMATCH` (a synchronous claim names an event or
                :data:`CHUNK`), a row names a timeline not among
                *timelines*, the end columns are given one without the
                other, a row gives an end on one node only, or a coordinate
                is a number no cell holds (a NaN).
        """
        return claim_io._from_columns(
            cls,
            timeline_a_ids,
            timeline_b_ids,
            event_a_ids,
            event_b_ids,
            coordinate_a,
            coordinate_b,
            timelines=timelines,
            end_coordinate_a=end_coordinate_a,
            end_coordinate_b=end_coordinate_b,
            certainty=certainty,
            provenance=provenance,
            seed=seed,
            minter=minter,
        )

    @classmethod
    def from_node_columns(
        cls,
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
        """Build a field of claims of any number of nodes from columns, one entry per node.

        The vectorized constructor of claims with more than two nodes: each
        entry of the columns is one node, and *rows* names the claim it
        belongs to. Nodes naming the same row form one claim, in the order
        given; the claims follow in ascending order of their row numbers,
        which need not be consecutive. Every coordinate is a position on its
        node's timeline, written in that timeline's unit and declared number
        type; a null start (or end) is a node without one. The ids are
        minted, in row order (:class:`MatchClaimField`); the ``provenance``
        column is left null (the shared provenance is injected on read). The
        field is checked against the timelines (:meth:`check_on_timelines`).

        Args:
            rows: The claim of each node, an integer.
            timeline_ids: The timeline of each node.
            event_ids: The event of each node, or a sentinel
                (:data:`CHUNK`, :data:`NOMATCH`).
            starts: The position of each node on its timeline (null for
                none).
            timelines: Every timeline the nodes name: timelines, or a
                mapping from a timeline id to a timeline or its ``(unit,
                number_type)`` pair.
            ends: The end of each node (null for none).
            event_names: The name of each node's event (null for none).
            parse_ids: The parse each node was read from (null for none).
            is_synchronous: Whether every claim is synchronous.
            certainty: How certain every claim is, in [0, 1].
            provenance: Shared provenance for every claim in the field.
            seed: The seed of the minter of the ids.
            minter: The minter of the ids (a loader's).

        Returns:
            A new :class:`MatchClaimField`.

        Raises:
            TypeError: If both *seed* and *minter* are given.
            ValueError: If the columns do not all have the same length, a
                row number is not an integer, a node names no event ID or
                sentinel, a node names a timeline not among *timelines*, a
                coordinate is a number no cell holds (a NaN), or a claim
                breaks a rule of :class:`MatchClaim` (:meth:`_refuse_malformed`).

        Examples:
            >>> field = MatchClaimField.from_node_columns(
            ...     rows=[0, 0, 0],
            ...     timeline_ids=["score", "take_1", "take_2"],
            ...     event_ids=["m1", CHUNK, CHUNK],
            ...     starts=[0, 1.5, 2.0],
            ...     timelines={
            ...         "score": ("quarters", "fraction"),
            ...         "take_1": ("seconds", "float"),
            ...         "take_2": ("seconds", "float"),
            ...     },
            ... )
            >>> field[0].timelines
            ('score', 'take_1', 'take_2')
        """
        return claim_io._from_node_columns(
            cls,
            rows,
            timeline_ids,
            event_ids,
            starts,
            timelines=timelines,
            ends=ends,
            event_names=event_names,
            parse_ids=parse_ids,
            is_synchronous=is_synchronous,
            certainty=certainty,
            provenance=provenance,
            seed=seed,
            minter=minter,
        )

    @classmethod
    def from_claims(
        cls,
        claims: Sequence[MatchClaim],
        *,
        provenance: Provenance | None = None,
    ) -> "MatchClaimField":
        """Build a field from existing :class:`MatchClaim` objects.

        Every kind of claim is a row, its nodes in its ``nodes`` list. Each
        row keeps every property of its claim, so every claim
        materialises equal to the one stored. A MatchClaim is addressed by
        its id alone: two claims under one id are refused (an id is never
        renamed); every claim holds its id from construction.

        If ``provenance`` is ``None`` and all claims share one equal
        :class:`~timetoalign.core.provenance.Provenance`, it is adopted as
        the field-level provenance and the rows carry none. If the claims'
        provenance differs (``None`` included), the field's stays ``None``
        and each row carries its own claim's.

        Args:
            claims: The claims to store.
            provenance: Explicit field-level provenance. When provided it
                replaces every claim's own.

        Returns:
            A new :class:`MatchClaimField`.

        Raises:
            ValueError: If two claims hold the same id, or a node holds a
                coordinate no cell can hold (a non-finite number), which
                every reader of the MatchClaim table refuses.
        """
        return claim_io._from_claims(cls, claims, provenance=provenance)

    @classmethod
    def from_dict(
        cls,
        data: dict[str, Any],
        *,
        seed: int | None = None,
        minter: IdMinter | None = None,
    ) -> "MatchClaimField":
        """Deserialize a field from a plain dictionary (inverse of :meth:`to_dict`).

        The mapping holds ``provenance`` (the field's
        :meth:`~timetoalign.core.provenance.Provenance.to_dict`, or ``None``)
        and ``rows``: one mapping per claim whose keys are the
        :attr:`table`'s columns. Each coordinate is a coordinate dict
        (``{unit, number_type, value}``), read by
        :func:`~timetoalign.core.retrieval.coordinate_from_dict` and written
        into its storage cell as :meth:`from_claims` writes a claim's; every
        other cell is read as stored. A field built from claims therefore
        comes back with an equal table and equal claims. A row without an id
        is minted one (:class:`MatchClaimField`).

        Args:
            data: A mapping as :meth:`to_dict` writes it.
            seed: The seed of the minter of the missing ids.
            minter: The minter of the missing ids (a loader's).

        Returns:
            A new :class:`MatchClaimField`.

        Raises:
            TypeError: If both *seed* and *minter* are given.
            ValueError: If a mapping, at any depth, lacks a key it must hold
                or holds an unknown one (the mapping itself, row, node,
                provenance, belief, coordinate), or a coordinate dict is
                invalid; if a row is not a MatchClaim (:meth:`_read`); if the
                mapping carries provenance both under its key ``provenance``
                and in its rows; or if two rows hold the same id.
        """
        return claim_io._from_dict(cls, data, seed=seed, minter=minter)

    @classmethod
    def _refuse_other_keys(
        cls,
        value: Any,
        data_type: pa.StructType | pa.ListType[Any],
        index: int,
        path: tuple[str | int, ...] = (),
    ) -> None:
        """Refuse a dictionary mapping whose keys are not those it must hold.

        A coordinate cell must hold the keys of a coordinate dict, any other
        struct its fields; the check descends into every nested struct and
        every item of a list of structs (the nodes, the beliefs), since Arrow would fill
        a missing key with null and drop an unknown one.

        Args:
            value: The value read (``None`` for a null nested value).
            data_type: The type it is read into.
            index: The row's index, for the message.
            path: The keys leading from the row to the value (none for the
                row itself, which may not be null).

        Raises:
            ValueError: Naming the path, the keys lacking and the unknown keys.
        """
        return claim_io._refuse_other_keys(cls, value, data_type, index, path)

    @classmethod
    def from_table(
        cls,
        table: pa.Table,
        *,
        seed: int | None = None,
        minter: IdMinter | None = None,
    ) -> "MatchClaimField":
        """Read a field back from its Arrow table (inverse of :attr:`table`).

        The table must hold one column per top-level property of
        :class:`MatchClaim`, named and typed as the fields of
        :attr:`pa_schema`; the columns are read by name, in any order, and
        may be chunked, as they are when the table was read from Parquet.
        Further columns (any other name, such as a ``scope`` column a
        package written by an earlier tool holds) are kept as they stand,
        after the properties, and never read: :attr:`table` and the file
        :meth:`to_parquet` writes hold them again, and the field's own
        queries carry them row for row. Each row's provenance is its
        ``provenance`` cell, null where the row states none; the field read
        holds no field-level provenance, and the table's schema metadata is
        not read: a table stating one provenance for all its rows there
        (the key ``timetoshare:provenance`` of an earlier format) is read
        with a warning naming the key, its rows' provenance their own
        cells. Every row is kept as stored; a row without an id is
        minted one (:class:`MatchClaimField`).

        Args:
            table: A table as written by :attr:`table`.
            seed: The seed of the minter of the missing ids.
            minter: The minter of the missing ids (a loader's).

        Returns:
            A new :class:`MatchClaimField`.

        Raises:
            TypeError: If both *seed* and *minter* are given.
            ValueError: If the table lacks a column of a ``MatchClaim``
                property, or a column's type is not the property's; if a
                row is not a MatchClaim (:meth:`_read`); or if two rows hold
                the same id (a MatchClaim is addressed by its id alone).
        """
        return claim_io._from_table(cls, table, seed=seed, minter=minter)

    @classmethod
    def from_package_table(
        cls,
        table: pa.Table,
        *,
        seed: int | None = None,
        minter: IdMinter | None = None,
    ) -> "MatchClaimField":
        """Read a field from a MatchClaim table in the package form.

        The inverse of :attr:`package_table`: every node's coordinate cell is
        read back from the package form, then the table is read as
        :meth:`from_table` reads one. A cell whose numbers do not stand as
        its ``number_type`` says (an int ``(n, null, null)``, a fraction
        ``(n, d >= 1, null)``, a float ``(null, null, x)``) is refused.

        Args:
            table: A table as :attr:`package_table` gives it, or as read from
                the file a package's ``MatchClaim`` resource names.
            seed: The seed of the minter of the missing ids.
            minter: The minter of the missing ids (a loader's).

        Returns:
            A new :class:`MatchClaimField`.

        Raises:
            TypeError: If both *seed* and *minter* are given.
            ValueError: As :meth:`from_table`, or naming the column and row
                of a cell not in the package form.
        """
        return cls.from_table(cls._memory_table(table), seed=seed, minter=minter)

    @staticmethod
    def _memory_table(table: pa.Table) -> pa.Table:
        """A package-form MatchClaim table with its node cells as memory holds them."""
        return _node_cells_converted(
            table,
            lambda cells, locate: cells_from_package(
                cells, where="MatchClaim table", locate=locate
            ),
        )

    @classmethod
    def from_parquet(
        cls,
        path: str | os.PathLike[str],
        *,
        timelines: Iterable[Any] | Mapping[str, Any] | None = None,
        seed: int | None = None,
        minter: IdMinter | None = None,
    ) -> "MatchClaimField":
        """Read the MatchClaim table from its Parquet file.

        Args:
            path: The file, or a directory holding :attr:`file_name`
                (``match_claims.parquet``).
            timelines: Where given, the timelines the rows name (as
                :meth:`check_on_timelines` takes them); the field is checked
                against them.
            seed: The seed of the minter of the missing ids.
            minter: The minter of the missing ids (a loader's).

        Returns:
            The field :meth:`to_parquet` wrote, value for value.

        Raises:
            TypeError: If both *seed* and *minter* are given.
            ValueError: As :meth:`from_table`, or as
                :meth:`check_on_timelines`.
        """
        import pyarrow.parquet as pq

        field = cls.from_package_table(
            pq.read_table(cls._file_path(path)), seed=seed, minter=minter
        )
        return field if timelines is None else field.check_on_timelines(timelines)

    @classmethod
    def _file_path(cls, path: str | os.PathLike[str]) -> Path:
        """The file *path* names: itself, or :attr:`file_name` in a directory."""
        path = Path(path)
        return path / cls.file_name if path.is_dir() else path

    @classmethod
    def _read(
        cls,
        struct_array: pa.StructArray,
        provenance: Provenance | None,
        *,
        source: str,
        where: str,
        further: pa.Table | None = None,
        minter: IdMinter | None = None,
        labels: np.ndarray | None = None,
    ) -> "MatchClaimField":
        """Admit rows read from a table, a dictionary or columns.

        Refuses a row no :class:`MatchClaim` could be (:meth:`_refuse_malformed`)
        and provenance stated twice (:meth:`_refuse_provenance_twice`), then
        mints the missing ids and admits them (:meth:`_admitted`).

        Args:
            struct_array: The rows, of type :attr:`pa_schema`.
            provenance: The field-level provenance the source states, if any.
            source: What is read, for the messages (``"table"``).
            where: Where the source states the field-level provenance.
            further: The table's further columns, row for row, if any.
            minter: The minter of the missing ids; None for the content
                minter of the rows.
            labels: The caller's labels of the rows, which the refusals
                name; None names them by their positions.
        """
        cls._refuse_malformed(struct_array, labels)
        cls._refuse_provenance_twice(
            provenance, struct_array.field("provenance"), source=source, where=where
        )
        return cls._admitted(
            struct_array, provenance=provenance, further=further, minter=minter
        )

    @staticmethod
    def _refuse_malformed(
        data: pa.StructArray, labels: np.ndarray | None = None
    ) -> None:
        """Refuse a row no :class:`MatchClaim` could be, naming the first.

        The rules of the scalar, vectorized over the flattened nodes, which
        are the rules of TimeToShare's MatchClaim table: at least two nodes;
        every node names its timeline and an event ID (an event's, or a
        sentinel); ``is_synchronous`` stated; :data:`NOMATCH` only on a row
        that is not synchronous, never on every node, at most once per
        timeline, without a name or a coordinate; an end only beside a
        start; on a synchronous row every node has a start, and an end on
        every node or on none; no two identical nodes (same timeline,
        event, start and end); a stated certainty lies in [0, 1]. Across
        rows, every coordinate of one timeline is in one unit and number
        type (:meth:`_refuse_two_axes`). Each node's coordinates are on its
        own timeline.

        Args:
            data: The rows.
            labels: The caller's labels of the rows, which the message
                names; None names a row by its position.

        Raises:
            ValueError: Naming the first offending row and what it lacks.
        """
        return claim_io._refuse_malformed(data, labels)

    @staticmethod
    def _refuse_null_coordinates(
        data: pa.StructArray,
        given_start: pa.Array,
        given_end: pa.Array,
        labels: np.ndarray | None = None,
    ) -> None:
        """Refuse a node whose coordinate was given but whose cell is null.

        A number no cell can hold (a non-finite one) is written as a null
        cell, TimeToShare's ``invalid_coordinate``, which would read as a
        node without the coordinate; the writers refuse it, naming the
        first.

        Args:
            data: The rows written.
            given_start: Per flattened node, whether a start was given.
            given_end: Per flattened node, whether an end was given.
            labels: The caller's labels of the rows, which the message
                names; None names a row by its position.

        Raises:
            ValueError: ``MatchClaim table row {i} nodes[{j}].start: the
                coordinate is null.``
        """
        return claim_io._refuse_null_coordinates(data, given_start, given_end, labels)

    @staticmethod
    def _refuse_two_axes(data: pa.StructArray) -> None:
        """Refuse a table holding one timeline's coordinates on two axes.

        Every coordinate cell names its axis (unit and number type); the
        cells of one timeline, wherever they are (the start or end of any
        node on it, in any row), name one axis, or one position could be
        written two ways. Vectorized: the cells are
        gathered once and grouped by timeline.

        Raises:
            ValueError: Naming the timeline and two of its axes.
        """
        return claim_io._refuse_two_axes(data)

    @staticmethod
    def _refuse_provenance_twice(
        provenance: Provenance | None,
        row_provenance: pa.Array,
        *,
        source: str,
        where: str,
    ) -> None:
        """Refuse provenance stated for the whole field and in rows as well.

        A field states a provenance once: for every row, or per row. A
        source stating both would lose one of them on reading.

        Args:
            provenance: The field-level provenance the source states, if any.
            row_provenance: The rows' provenance (null where a row states none).
            source: What is read, for the message (``"table"``).
            where: Where the source states the field-level provenance.

        Raises:
            ValueError: If both are stated.
        """
        if provenance is None:
            return
        with_provenance = len(row_provenance) - row_provenance.null_count
        if with_provenance:
            raise ValueError(
                f"A MatchClaimField {source} states its provenance once: this "
                f"{source} carries it {where} and in {with_provenance} row(s)."
            )

    @classmethod
    def _admitted(
        cls,
        struct_array: pa.StructArray,
        *,
        provenance: Provenance | None,
        taken: pa.Array | None = None,
        holder: str = "field",
        further: pa.Table | None = None,
        minter: IdMinter | None = None,
    ) -> "MatchClaimField":
        """Wrap *struct_array* with its ids minted and admitted.

        A row without an id is minted one (:func:`_minted_claim_ids`); then
        an id already held or held twice is refused
        (:func:`_refuse_held_claim_ids`).

        Args:
            struct_array: The claim rows.
            provenance: The field-level provenance.
            taken: The ids already held (none: the field holds only its
                own).
            holder: What holds the ids, for the message.
            further: The further columns of the rows, if any.
            minter: The minter of the missing ids; None for the content
                minter of the rows.
        """
        taken = pa.array([], type=pa.string()) if taken is None else taken
        struct_array = _minted_claim_ids(struct_array, minter)
        _refuse_held_claim_ids(struct_array.field("id"), taken, holder=holder)
        return cls._from_struct_array(
            struct_array, provenance=provenance, further=further
        )

    @classmethod
    def _from_struct_array(
        cls,
        struct_array: pa.StructArray,
        *,
        provenance: Provenance | None = None,
        further: pa.Table | None = None,
    ) -> "MatchClaimField":
        """Wrap a derived ``MatchClaim`` struct array as a live field.

        The in-memory struct is named as :meth:`SemanticField.from_array`
        names a field by default; :attr:`table` spells each of its fields as
        a column of its own. *further* holds the further columns a table
        read held, row for row (:meth:`from_table`).
        """
        pa_field = pa.field(
            cls.__name__.removesuffix("Field").lower(), cls.struct_schema()
        )
        raw = StructField(struct_array, pa_field)
        field = cls(raw, provenance=provenance)
        field._further = further
        return field

    @classmethod
    def _assemble(cls, n: int, columns: dict[str, pa.Array]) -> pa.StructArray:
        """Assemble the derived ``MatchClaim`` struct array from named columns.

        The children are produced in the exact field order of
        :attr:`pa_schema` (so the resulting type equals ``pa_schema``); a
        column not given is all null.
        """
        arrays = [
            (
                columns[sub_field.name]
                if sub_field.name in columns
                else pa.nulls(n, type=sub_field.type)
            )
            for sub_field in cls.struct_schema()
        ]
        return pa.StructArray.from_arrays(arrays, fields=list(cls.struct_schema()))

    @classmethod
    def _node_array(
        cls, offsets: pa.Array, nodes: Mapping[str, pa.Array]
    ) -> pa.ListArray:
        """Build the ``nodes`` column from flat node columns and list offsets.

        *nodes* maps node members to one entry per node (a member not given
        is all null); *offsets* (int32) delimit each row's nodes.
        """
        return claim_io._node_array(cls, offsets, nodes)

    @staticmethod
    def _string_array(
        values: Sequence[str | None] | pa.Array | pa.ChunkedArray,
    ) -> pa.Array:
        """Coerce a sequence/array of ids into a plain ``string`` array."""
        if isinstance(values, pa.ChunkedArray):
            values = values.combine_chunks()
        if isinstance(values, pa.Array):
            return pc.cast(values, pa.string())
        return pa.array(list(values), type=pa.string())

    @staticmethod
    def _common_provenance(claims: list[MatchClaim]) -> Provenance | None:
        """Return the shared provenance if all claims agree, else ``None``."""
        if not claims:
            return None
        first = claims[0].provenance
        if first is None:
            return None
        for claim in claims[1:]:
            if claim.provenance != first:
                return None
        return first

    def __init__(
        self,
        raw: "StructField | None" = None,
        *,
        source_fields: "str | dict[str, Any] | None" = None,
        name: str | None = None,
        provenance: Provenance | None = None,
    ) -> None:
        """Wrap a derived ``MatchClaim`` struct field, carrying shared provenance.

        Prefer the :meth:`from_columns` / :meth:`from_claims` /
        :meth:`from_dict` / :meth:`from_parquet` classmethods; this
        constructor mirrors the base ``SemanticField`` so blueprint
        construction keeps working, plus a field-level ``provenance``.

        Raises:
            ValueError: If a row of *raw* is null: a MatchClaim table holds
                no null rows.
        """
        super().__init__(raw, source_fields=source_fields, name=name)
        data = self._raw.data
        if data is not None and data.null_count > 0:
            row = pc.index(pc.is_null(data), True).as_py()
            raise ValueError(
                f"MatchClaimField row {row} is null: a MatchClaim table holds no "
                "null rows."
            )
        self._provenance: Provenance | None = provenance
        # The further columns of a table read (:meth:`from_table`), row for
        # row; ``None`` where there are none.
        self._further: pa.Table | None = None

    # ── access ────────────────────────────────────────────────────────────

    def __len__(self) -> int:
        """Number of claims (rows) in the field."""
        data = self._raw.data
        return 0 if data is None else len(data)

    def __getitem__(self, i: int) -> MatchClaim:
        """Materialise the claim at row ``i`` as a :class:`MatchClaim`.

        Supports negative indexing. The field-level shared provenance, when
        set, is injected into the materialised claim; otherwise the claim
        carries the row's own provenance (``None`` where the row has none).

        Args:
            i: Zero-based row index (negative counts from the end).

        Returns:
            The :class:`MatchClaim` of the row.

        Raises:
            IndexError: If ``i`` is out of range.
        """
        n = len(self)
        if i < 0:
            i += n
        if i < 0 or i >= n:
            raise IndexError(f"MatchClaimField index {i} out of range (len={n})")
        claim = MatchClaim._from_own_row(self._raw[i])
        if self._provenance is not None:
            claim = claim.model_copy(update={"provenance": self._provenance})
        return claim

    def __iter__(self) -> Iterator[MatchClaim]:
        """Yield each claim, materialised lazily one row at a time."""
        for i in range(len(self)):
            yield self[i]

    def __repr__(self) -> str:
        return (
            f"MatchClaimField(claims={len(self)}, "
            f"timelines={len(self.timeline_ids)})"
        )

    def __eq__(self, other: object) -> bool:
        """Whether two MatchClaim tables hold equal rows, in the same order.

        Every column is compared, provenance and further columns included,
        as each row is read: a provenance the field holds once counts as
        every row's, so a field sharing one provenance equals a field whose
        rows each carry it. The file-level form is not compared.
        """
        if not isinstance(other, MatchClaimField):
            return NotImplemented
        mine, theirs = self._further, other._further
        if (mine is None) != (theirs is None) or (
            mine is not None and theirs is not None and not mine.equals(theirs)
        ):
            return False
        return self._rows_with_provenance().equals(other._rows_with_provenance())

    @property
    def table(self) -> pa.Table:
        """The claims as a :class:`pyarrow.Table`, one column per property.

        The columns are the top-level properties of :class:`MatchClaim`, the
        fields of the derived struct ``MatchClaimField.pa_schema`` in its
        order, each nested as the property is (``nodes`` a list of node
        structs holding their coordinate structs, ``provenance`` a struct holding its list of
        beliefs). Every row states its own provenance in its ``provenance``
        cell: a provenance the field holds once is written into each row,
        and the table carries no schema metadata, so the table (and the
        Parquet file written from it) reads back through :meth:`from_table`
        to a field equal to this one. The further columns of a table read
        follow the properties, as read.
        """
        table = pa.Table.from_struct_array(self._rows_with_provenance())
        if self._further is not None:
            for name in self._further.column_names:
                table = table.append_column(
                    self._further.schema.field(name), self._further.column(name)
                )
        return table

    @property
    def package_table(self) -> pa.Table:
        """The claims as a package writes them: :attr:`table` in the package form.

        The columns of :attr:`table`, every node's
        coordinate cell written in the package form
        (:data:`~timetoalign.core.time.PACKAGE_COORDINATE_CELL_TYPE`): its
        number once, in the member its ``number_type`` names, the others
        null, beside its ``unit`` and ``number_type``. It is TimeToShare's
        MatchClaim table, the table :meth:`to_parquet` writes and
        :meth:`from_package_table` reads; in memory the cells keep both sides
        of every number.
        """
        return _node_cells_converted(
            self.table, lambda cells, _locate: package_cells(cells)
        )

    @property
    def provenance(self) -> Provenance | None:
        """Shared provenance applied to every materialised claim."""
        return self._provenance

    def _used_prefixes(self) -> list[str]:
        """The sorted prefixes the table's provenance uses, its actors among them.

        Every prefix of a compact IRI at an IRI position of the shared
        provenance and of the rows' (``stated_by``, ``basis``, ``service``,
        a ``method`` that is no method word, each belief's ``actor``), as
        :func:`timetoshare.used_prefixes` finds them. Vectorized: each
        distinct string is read once, no row is materialised.
        """
        return claim_io._used_prefixes(self)

    @property
    def timeline_ids(self) -> set[str]:
        """The distinct timeline ids of the rows' nodes.

        Reads the nodes' ``timeline_id`` vectorized (no claim is
        materialised), once per table: the ids are kept beside the struct
        array they were read from and read again only when the field holds
        another array. Every call returns a new set.
        """
        data = self._raw.data
        if data is None or len(data) == 0:
            return set()
        cached = self.__dict__.get("_timeline_ids_read")
        if cached is None or cached[0] is not data:
            cached = (data, self._distinct_timeline_ids(_struct_array(data)))
            self._timeline_ids_read = cached
        return set(cached[1])

    @staticmethod
    def _distinct_timeline_ids(data: pa.StructArray) -> tuple[str, ...]:
        """The distinct timeline ids of *data*'s nodes, in order of first occurrence.

        A set built from them iterates as one built row by row, node by
        node.
        """
        both = _flat_nodes(data)[0].field("timeline_id")
        # Without its nulls, the column holds strings only.
        return tuple(
            value
            for value in pc.unique(both.drop_null()).to_pylist()
            if isinstance(value, str)
        )

    @property
    def _ids(self) -> pa.Array:
        """The claim ids, one per row."""
        return self._struct_array().field("id")

    def _belonging_to(self, timeline_ids: Collection[str]) -> np.ndarray:
        """Per row, whether its MatchClaim belongs to a holder of *timeline_ids*.

        A MatchClaim belongs where at least two of its distinct timelines
        are held, or the one timeline all its nodes lie on
        (:func:`_belonging`).
        """
        data = self._raw.data
        if data is None or len(data) == 0:
            return np.zeros(0, dtype=bool)
        nodes, parents = _flat_nodes(_struct_array(data))
        return _belonging(
            nodes.field("timeline_id"), parents, len(data), [timeline_ids]
        )

    def check_on_timelines(
        self, timelines: Iterable[Any] | Mapping[str, Any]
    ) -> "MatchClaimField":
        """Refuse this field unless every coordinate is on its timeline's axis.

        The vectorized form of :meth:`MatchClaim.check_on_timelines`: every
        coordinate cell (each node's ``start`` and ``end``, on the node's
        timeline) is compared with the unit and declared number type of the
        timeline it is on; the first offending cell is refused with the
        scalar check's message.

        Args:
            timelines: Every timeline the rows name: timelines, or a mapping
                from a timeline id to a timeline or its ``(unit,
                number_type)`` pair.

        Returns:
            This field.

        Raises:
            ValueError: If a node holding a coordinate names a timeline not
                given, or a coordinate is not on its timeline's axis.
        """
        return self._check_on_axes(timelines)

    def _check_on_axes(
        self,
        timelines: Iterable[Any] | Mapping[str, Any],
        labels: np.ndarray | None = None,
        *,
        others_skipped: bool = False,
    ) -> "MatchClaimField":
        """Implement :meth:`check_on_timelines`, naming a row by *labels*.

        *labels* are the caller's labels of the rows (None: their
        positions), for :meth:`from_node_columns`. With *others_skipped*, a
        node on a timeline not given is passed over instead of refused: a
        bundle holds a MatchClaim belonging to it whole, nodes on timelines
        of other manifests included, whose axes the package check compares.
        """
        data = self._struct_array()
        if len(data) == 0:
            return self
        nodes, parents = _flat_nodes(data)
        # The position of each node in its row's list.
        offsets = pc.list_value_length(data.field("nodes"))
        starts = np.concatenate([[0], np.cumsum(offsets.to_numpy())[:-1]])
        within = np.arange(len(nodes)) - starts[parents.to_numpy()]
        axes = _axes(timelines)
        keys = pa.array(list(axes), type=pa.string())
        units = pa.array([axis.unit.value for axis in axes.values()], pa.string())
        number_types = pa.array(
            [axis.number_type.name for axis in axes.values()], pa.string()
        )
        timeline_ids = nodes.field("timeline_id")
        for name in ("start", "end"):
            cells = _struct_array(nodes.field(name))
            valid = cells.is_valid()
            position = pc.index_in(timeline_ids, value_set=keys)
            unknown = pc.and_(valid, pc.is_null(position))
            if others_skipped:
                valid = pc.and_(valid, pc.is_valid(position))
            elif pc.any(unknown).as_py():
                node = pc.index(unknown, True).as_py()
                row = _label(parents[node].as_py(), labels)
                where = _node_path(row, within[node], name)
                raise ValueError(
                    f"{where.capitalize()} is on timeline "
                    f"{quote_id(timeline_ids[node].as_py())}, which is not among "
                    f"the timelines given."
                )
            off = pc.and_(
                valid,
                pc.or_(
                    pc.not_equal(cells.field("unit"), pc.take(units, position)),
                    pc.not_equal(
                        cells.field("number_type"), pc.take(number_types, position)
                    ),
                ),
            )
            off = _filled(off, pa.scalar(False))
            if pc.any(off).as_py():
                node = pc.index(off, True).as_py()
                row = _label(parents[node].as_py(), labels)
                where = _node_path(row, within[node], name)
                timeline_id = timeline_ids[node].as_py()
                # An off-axis cell is a valid one.
                cell = _valid_struct_cell(cells[node])
                _refuse_off_axis(
                    TimeUnit(cell["unit"]),
                    NumberType(cell["number_type"]),
                    axes[timeline_id],
                    timeline_id=timeline_id,
                    where=where.capitalize(),
                )
        return self

    def connecting(self, timeline_id: str) -> "MatchClaimField":
        """Return the claims holding a node on ``timeline_id``.

        The filter is a vectorized boolean mask over the nodes' timeline
        ids; no claim is materialised. The shared provenance carries over.

        Args:
            timeline_id: The exact timeline id to match against each node's.

        Returns:
            A new :class:`MatchClaimField` holding only the matching rows.
        """
        mask = self._involves_mask(timeline_id)
        return self._filtered(mask)

    def at(self, timeline_id: str, coordinate: CoordinateSpec) -> "MatchClaimField":
        """Return claims relevant at ``(timeline_id, coordinate)``.

        The selection is a vectorized PyArrow boolean mask over the struct
        column. A row is relevant where a node on ``timeline_id`` is: on an
        instant row its start equals the coordinate exactly, on an interval
        row the coordinate lies between its start and end (closed). Rows that
        are not synchronous (NOMATCH, conceptual) are never relevant. No
        claim is materialised and the rest of the field is never touched;
        the shared provenance carries over.

        Coordinate matching is exact in the query coordinate's declared
        number representation. There is no tolerance or nearest-value
        fallback.

        Args:
            timeline_id: The timeline the queried coordinate lives on.
            coordinate: A raw or typed coordinate on that timeline.

        Returns:
            A new :class:`MatchClaimField` holding only the matching rows
            (possibly empty).
        """
        data = self._struct_array()
        if len(data) == 0:
            return self._empty()
        if isinstance(coordinate, IdCoordinate):
            if coordinate.timeline_id != timeline_id:
                raise ValueError(
                    f"coordinate timeline_id {coordinate.timeline_id!r} does not "
                    f"match {timeline_id!r}"
                )
            query = coordinate.to_coordinate()
        elif isinstance(coordinate, Coordinate):
            query = coordinate
        elif not isinstance(coordinate, bool) and isinstance(
            coordinate, (int, float, Fraction)
        ):
            number_type = (
                NumberType.fraction
                if isinstance(coordinate, Fraction)
                else (
                    NumberType.float
                    if isinstance(coordinate, float)
                    else NumberType.int
                )
            )
            query = Coordinate(coordinate, TimeUnit.number, number_type=number_type)
        else:
            raise TypeError(
                "MatchClaimField.at coordinate must be int, float, Fraction, "
                "Coordinate, or IdCoordinate"
            )
        nodes, parents = _flat_nodes(data)
        on_timeline = _compared(
            "equal", _struct_child(nodes, "timeline_id"), timeline_id
        )
        synchronous = pc.take(data.field("is_synchronous"), parents)
        start_cells = nodes.field("start")
        end_cells = nodes.field("end")
        start = compare_number_column(
            start_cells, query.value, "equal", query.number_type
        )
        contained = pc.and_(
            compare_number_column(
                start_cells, query.value, "less_equal", query.number_type
            ),
            compare_number_column(
                end_cells, query.value, "greater_equal", query.number_type
            ),
        )
        relevant = _if_else(pc.is_valid(end_cells), contained, start)
        # A node whose cells cannot answer the query (null) is not relevant.
        mask = _rows_with(
            pc.and_(pc.and_(on_timeline, synchronous), relevant), parents, len(data)
        )
        # Empty-mask short-circuit: skip building a filtered sub-field.
        if not pc.any(mask).as_py():
            return self._empty()
        return self._filtered(mask)

    def filter(
        self,
        *,
        timeline_id: str | None = None,
        timeline_ids: set[str] | None = None,
        id_pattern: str | None = None,
        between: tuple[str, str] | None = None,
        within: set[str] | None = None,
        synchronous_only: bool = False,
        nomatch_only: bool = False,
        believer: str | None = None,
        beliefs: Collection[BeliefState] = DEFAULT_BELIEFS,
        context: Mapping[str, Any] | None = None,
    ) -> "MatchClaimField":
        """Return a filtered view following the unified filter API.

        Every criterion is a vectorized boolean mask over the claim columns;
        no claim is materialised and the shared provenance carries over. All
        non-default criteria are combined with logical AND.

        ``include_domains`` / ``include_units`` are deliberately absent: they
        need per-timeline metadata (domain, unit) that this store does not
        hold. A caller that owns that metadata — an
        :class:`~timetoalign.alignment.bundle.AlignmentBundle`, say — resolves
        them into the set of timeline ids that pass and hands that set to
        ``within``.

        Args:
            timeline_id: Keep rows holding a node on this exact id
                (equivalent to :meth:`connecting`).
            timeline_ids: Keep rows holding a node on **any** id in this set.
            id_pattern: Keep rows involving any id matching this regex
                (``re.search`` against the field's :attr:`timeline_ids`).
            between: Keep rows joining these two ids: a node on each
                (order-independent; two nodes on it where both are one id).
            within: Keep rows **every** node of which lies on an id in this
                set. This is the primitive behind domain- and unit-restricted
                queries.
            synchronous_only: Keep the synchronous rows (those with anchors).
            nomatch_only: Keep the NOMATCH rows (not synchronous, a
                :data:`NOMATCH` node).
            believer: The actor whose beliefs filter the rows (the belief
                filter, :func:`~timetoalign.core.provenance.belief_mask`);
                ``None`` filters nothing.
            beliefs: The states kept: a row passes when the believer's
                belief in it (``"true"``, ``"unlikely"``, ``"false"``), or
                ``"undecided"`` where the believer holds none, is one of
                them. Default: every state but ``"false"``.
            context: The JSON-LD context under which the believer and the
                rows' actors compare as IRIs (a bundle passes its manifest's
                ``@context``); ``None`` declares no prefix.

        Returns:
            A new :class:`MatchClaimField`. With no criteria set, a copy of
            the whole field is returned.

        Raises:
            ValueError: If ``synchronous_only`` and ``nomatch_only`` are both
                set, or ``beliefs`` is not a collection of belief states.
        """
        if synchronous_only and nomatch_only:
            raise ValueError("synchronous_only and nomatch_only are mutually exclusive")

        data = self._struct_array()
        masks: list[pa.Array] = []
        if timeline_id is not None:
            masks.append(self._involves_mask(timeline_id))
        if timeline_ids is not None:
            masks.append(self._involves_any_mask(timeline_ids))
        if id_pattern is not None:
            pattern = re.compile(id_pattern)
            masks.append(
                self._involves_any_mask(
                    {tid for tid in self.timeline_ids if pattern.search(tid)}
                )
            )
        if between is not None:
            masks.append(self._between_mask(*between))
        if within is not None:
            masks.append(self._within_mask(within))
        if synchronous_only:
            masks.append(data.field("is_synchronous").fill_null(False))
        if nomatch_only:
            masks.append(self._nomatch_mask())
        if believer is not None:
            masks.append(self._belief_mask(believer, beliefs, context))
        else:
            check_belief_filter(beliefs)

        if not masks:
            return self._from_struct_array(
                data, provenance=self._provenance, further=self._further
            )
        mask = masks[0]
        for extra in masks[1:]:
            mask = pc.and_(mask, extra)
        return self._filtered(mask)

    def connects_groups(self, group_a_ids: set[str], group_b_ids: set[str]) -> bool:
        """Whether any synchronous claim spans the two given sets of timeline ids.

        True when at least one synchronous row has a node in ``group_a_ids``
        and another node in ``group_b_ids``; a NOMATCH or
        conceptual row states no temporal equivalence and connects nothing.
        The test is a vectorized mask reduced with :func:`pyarrow.compute.any`;
        no claim is materialised, so it answers commensurability over a
        million-row field in one pass.

        Args:
            group_a_ids: One set of timeline ids.
            group_b_ids: The other set of timeline ids.

        Returns:
            True if some claim connects the two sets.
        """
        data = self._struct_array()
        if len(data) == 0:
            return False
        mask = pc.and_(
            self._pair_mask(group_a_ids, group_b_ids),
            data.field("is_synchronous").fill_null(False),
        )
        return pc.any(mask).as_py() is True

    def _item_links(
        self, items_on: Mapping[str, Collection[int]]
    ) -> set[tuple[int, int]]:
        """The links the rows state between items holding their timelines.

        *items_on* maps a timeline id to the items (numbers) it is drawn
        in. A row touches every item one of its nodes' timelines is drawn
        in, whatever the row's kind; each row gives the pairs of its
        smallest touched item with each item it touches, so that two items
        lie in one connected component of the pairs exactly when a chain
        of rows links them. Reads the nodes' ``timeline_id`` vectorized; no
        claim is materialised.

        Returns:
            The distinct pairs ``(smallest item of a row, item of that row)``.
        """
        data = self._struct_array()
        pairs = [(tid, item) for tid, items in items_on.items() for item in items]
        if len(data) == 0 or not pairs:
            return set()
        nodes, parents = _flat_nodes(data)
        drawn = pa.table(
            {
                "timeline_id": pa.array([tid for tid, _ in pairs], pa.string()),
                "item": pa.array([item for _, item in pairs], pa.int64()),
            }
        )
        touched = pa.table(
            {
                "row": pc.cast(parents, pa.int64()),
                "timeline_id": pc.cast(nodes.field("timeline_id"), pa.string()),
            }
        ).join(drawn, "timeline_id", join_type="inner")
        if touched.num_rows == 0:
            return set()
        first = touched.group_by("row").aggregate([("item", "min")])
        links = touched.join(first, "row").group_by(["item_min", "item"]).aggregate([])
        # Neither column holds a null: the join is inner and the items int64.
        firsts: list[int] = links.column("item_min").to_numpy().tolist()
        others: list[int] = links.column("item").to_numpy().tolist()
        return set(zip(firsts, others, strict=True))

    def to_claims(self) -> list[MatchClaim]:
        """Materialise every row into a list of :class:`MatchClaim` objects.

        This is ``O(n)`` and defeats the columnar purpose for large sets; it
        is provided for convenience and round-tripping, not for hot paths.

        Returns:
            A list of claims, one per row.
        """
        claims = [
            MatchClaim._from_own_row(row)
            for row in _struct_array_rows(self._struct_array())
        ]
        if self._provenance is None:
            return claims
        update = {"provenance": self._provenance}
        return [claim.model_copy(update=update) for claim in claims]

    def to_dict(self) -> dict[str, Any]:
        """Render the :attr:`table` as a plain dictionary (inverse of :meth:`from_dict`).

        ``{"provenance": ..., "rows": [...]}``: the field's provenance
        (:meth:`~timetoalign.core.provenance.Provenance.to_dict`, or
        ``None``) and one mapping per claim whose keys are the table's
        columns. A coordinate cell is written as a coordinate dict
        (:func:`~timetoalign.core.retrieval.coordinate_to_dict`: ``unit``,
        ``number_type``, ``value``, a Fraction as ``[numerator,
        denominator]``), the value the materialised claim holds, as
        :meth:`MatchClaim.to_dict` writes it; every other cell as stored, a
        nested property a nested mapping. Every value is a string, number,
        boolean, ``None``, mapping or list, so the dictionary can be written
        as JSON or YAML.

        Returns:
            A round-trippable mapping.

        Examples:
            >>> field = MatchClaimField.from_columns(
            ...     ["score"], ["audio"], ["n1"], ["o1"], [Fraction(1, 3)], [0.5],
            ...     timelines={
            ...         "score": ("quarters", "fraction"),
            ...         "audio": ("seconds", "float"),
            ...     },
            ...     seed=0,
            ... )
            >>> row = field.to_dict()["rows"][0]
            >>> row["nodes"][0]["start"]
            {'unit': 'quarters', 'number_type': 'fraction', 'value': [1, 3]}
            >>> row["nodes"][1]["start"]
            {'unit': 'seconds', 'number_type': 'float', 'value': 0.5}
            >>> row["id"], row["nodes"][0]["end"]
            ('claim_1be6k8ij6dzad', None)
        """
        return claim_io._to_dict(self)

    def to_parquet(self, path: str | os.PathLike[str]) -> Path:
        """Write the MatchClaim table to its Parquet file.

        The file holds :attr:`package_table` (each node coordinate's
        number written once, by its number type), every row's provenance
        in its own cell, so :meth:`from_parquet` reads back every value
        exactly; further columns of a table read follow
        the properties (:meth:`from_table`). Where the file exists, the new
        table must succeed it: every MatchClaim of the existing table, by
        its id, is in this one, with the same nodes and
        every other value; only its provenance may differ (a MatchClaim is
        never removed and never changed, only believed or disbelieved). The
        file is replaced whole, never in part: a write that fails leaves the
        file as it was and no temporary file.

        Every MatchClaim written holds an id, which a named MatchStamp may
        record: a field holds an id in every row from its construction.

        Args:
            path: The file, or a directory to hold :attr:`file_name`
                (``match_claims.parquet``).

        Returns:
            The path of the file written.

        Raises:
            ValueError: If a row holds no id, or the existing table holds a
                MatchClaim this one lacks or changes.
        """
        return claim_io._to_parquet(self, path)

    def _refuse_unless_succeeding(self, existing: "MatchClaimField") -> None:
        """Refuse this table as a successor of *existing* unless it keeps it.

        Every MatchClaim of *existing*, by its id, must be here, its row
        equal in every column of the MatchClaim table but ``provenance``,
        the nodes of both in the canonical node order (a table rewritten
        with a claim's nodes reordered succeeds itself); further columns are
        not compared. Vectorized: the rows are matched by id and compared
        leaf column by leaf column.

        Args:
            existing: The table written before.

        Raises:
            ValueError: Naming the first MatchClaim missing or changed, and
                for a change the column that differs.
        """
        return claim_io._refuse_unless_succeeding(self, existing)

    def with_belief(
        self,
        claim_id: str,
        belief: Belief,
        *,
        context: Mapping[str, Any] | None = None,
    ) -> "MatchClaimField":
        """A copy of the table whose MatchClaim *claim_id* holds *belief*.

        Only that row's provenance changes, as :meth:`MatchClaim.with_belief`
        changes a claim's; every other row, and every other column, is kept.
        A provenance the field holds once for every row stays shared where
        the field has one row; otherwise every row then carries its own,
        since one row's differs.

        Args:
            claim_id: The MatchClaim's id, held by one row.
            belief: The belief.
            context: The JSON-LD context under which actors compare as IRIs;
                ``None`` declares no prefix.

        Returns:
            The new field; this one is left as it is.

        Raises:
            KeyError: If no row holds *claim_id*.
        """
        held = pc.indices_nonzero(_compared("equal", self._ids, claim_id))
        # An index is never null.
        rows = [row for row in held.to_pylist() if row is not None]
        if not rows:
            raise KeyError(
                f"The MatchClaim table holds no MatchClaim {quote_id(claim_id)} "
                f"({len(self)} MatchClaims)."
            )
        return self._with_belief_at(rows[0], belief, context)

    def _with_belief_at(
        self, row: int, belief: Belief, context: Mapping[str, Any] | None
    ) -> "MatchClaimField":
        """A copy of the table whose row *row* holds *belief* (:meth:`with_belief`)."""
        if self._provenance is not None and len(self) == 1:
            return self._from_struct_array(
                self._struct_array(),
                provenance=_believed_entry(self._provenance, belief, context),
                further=self._further,
            )
        data = self._rows_with_provenance()
        index = self.struct_schema().get_field_index("provenance")
        children = data.flatten()
        column = children[index]
        earlier = column[row].as_py()
        entry = _believed_entry(
            None if earlier is None else Provenance.from_row(earlier), belief, context
        )
        children[index] = pa.concat_arrays(
            [
                column.slice(0, row),
                provenance_array([entry]).cast(column.type),
                column.slice(row + 1),
            ]
        )
        rows = pa.StructArray.from_arrays(children, fields=list(self.struct_schema()))
        return self._from_struct_array(rows, provenance=None, further=self._further)

    def _rows_with_provenance(self) -> pa.StructArray:
        """The rows' struct, each row carrying the provenance it is read with.

        A field's shared provenance is written into every row's
        ``provenance`` cell, so the rows can join rows of another provenance
        and compare with them.
        """
        data = self._struct_array()
        if self._provenance is None:
            return data
        schema = self.struct_schema()
        children = data.flatten()
        children[schema.get_field_index("provenance")] = provenance_array(
            [self._provenance]
        ).take(np.zeros(len(data), dtype=np.int64))
        return pa.StructArray.from_arrays(children, fields=list(schema))

    def _concatenated(self, other: "MatchClaimField") -> "MatchClaimField":
        """The rows of this table, then those of *other*, in one table.

        A provenance both share stays shared; otherwise every row carries
        its own. Further columns are joined by name, null in the rows of a
        table without them. The ids are neither checked nor changed here.

        Raises:
            ValueError: If the two tables hold a further column of one name
                in two types.
        """
        return claim_store._concatenated(self, other)

    def _further_concatenated(self, other: "MatchClaimField") -> pa.Table | None:
        """The further columns of this table's rows, then of *other*'s."""
        return claim_store._further_concatenated(self, other)

    def _joined(self, taken: pa.Array, *, holder: str) -> "MatchClaimField":
        """Return this field as it joins a bundle holding the ids *taken*.

        Joining mints nothing: an id the bundle holds, or one held twice, is
        refused (an id never changes). The field itself is left as it is.
        """
        return self._admitted(
            self._struct_array(),
            provenance=self._provenance,
            taken=taken,
            holder=holder,
            further=self._further,
        )

    def _struct_array(self) -> pa.StructArray:
        """The claim rows, an empty array of the struct type when none."""
        data = self._raw.data
        return (
            _struct_array_of([], self.struct_schema())
            if data is None
            else _struct_array(data)
        )

    def _empty(self) -> "MatchClaimField":
        """Return a zero-row field of this schema, keeping the provenance."""
        return self._from_struct_array(
            self._struct_array().slice(0, 0),
            provenance=self._provenance,
            further=None if self._further is None else self._further.slice(0, 0),
        )

    def _filtered(self, mask: pa.Array) -> "MatchClaimField":
        """Return a new field with the struct array filtered by ``mask``."""
        filtered = self._struct_array().filter(mask)
        return self._from_struct_array(
            filtered,
            provenance=self._provenance,
            further=None if self._further is None else self._further.filter(mask),
        )

    def _nomatch_mask(self) -> pa.Array:
        """Boolean mask: the NOMATCH rows (not synchronous, a :data:`NOMATCH` node)."""
        data = self._struct_array()
        nodes, parents = _flat_nodes(data)
        nomatch = _compared("equal", _struct_child(nodes, "event_id"), NOMATCH)
        return _filled(
            pc.and_(
                pc.invert(data.field("is_synchronous")),
                _rows_with(nomatch, parents, len(data)),
            ),
            pa.scalar(False),
        )

    def _belief_mask(
        self,
        believer: str | None,
        beliefs: Collection[BeliefState],
        context: Mapping[str, Any] | None = None,
    ) -> pa.Array:
        """Boolean mask: the rows the belief filter keeps for *believer*.

        The shared provenance, where the field holds one, decides for every
        row; otherwise each row's own (:func:`belief_mask` either way, actors
        compared as IRIs under *context*).
        """
        data = self._struct_array()
        if self._provenance is not None:
            keep = self._provenance.passes_belief_filter(
                believer, beliefs, context=context
            )
            return pa.array(np.full(len(data), keep), type=pa.bool_())
        return belief_mask(data.field("provenance"), believer, beliefs, context=context)

    @staticmethod
    def _id_value_set(timeline_ids: set[str]) -> pa.Array:
        """A deterministic ``string`` value set for :func:`pyarrow.compute.is_in`."""
        return pa.array(sorted(timeline_ids), type=pa.string())

    def _involves_mask(self, timeline_id: str) -> pa.Array:
        """Boolean mask: rows holding a node on ``timeline_id``."""
        return self._involves_any_mask({timeline_id})

    def _involves_any_mask(self, timeline_ids: set[str]) -> pa.Array:
        """Boolean mask: rows holding a node on any id in ``timeline_ids``."""
        data = self._struct_array()
        nodes, parents = _flat_nodes(data)
        wanted = self._id_value_set(timeline_ids)
        return _rows_with(
            pc.is_in(nodes.field("timeline_id"), value_set=wanted), parents, len(data)
        )

    def _within_mask(self, timeline_ids: set[str]) -> pa.Array:
        """Boolean mask: rows every node of which lies on an id in ``timeline_ids``."""
        data = self._struct_array()
        nodes, parents = _flat_nodes(data)
        wanted = self._id_value_set(timeline_ids)
        return _rows_all(
            pc.is_in(nodes.field("timeline_id"), value_set=wanted), parents, len(data)
        )

    def _between_mask(self, timeline_a_id: str, timeline_b_id: str) -> pa.Array:
        """Boolean mask: rows joining the two ids, a node on each, either way round."""
        return self._pair_mask({timeline_a_id}, {timeline_b_id})

    def _pair_mask(self, ids_a: set[str], ids_b: set[str]) -> pa.Array:
        """Boolean mask: rows holding a node on an id of *ids_a* and another on one of *ids_b*.

        Two distinct nodes: a row counts its nodes in each set and in both,
        and joins the sets where one node lies in each, a node in both
        serving either set but not both at once.
        """
        data = self._struct_array()
        n = len(data)
        nodes, parents = _flat_nodes(data)
        timeline_ids = nodes.field("timeline_id")
        in_a = pc.is_in(timeline_ids, value_set=self._id_value_set(ids_a))
        in_b = pc.is_in(timeline_ids, value_set=self._id_value_set(ids_b))
        rows = parents.to_numpy()

        def count(mask: pa.Array) -> np.ndarray:
            """Per row, how many of its nodes *mask* keeps."""
            return np.bincount(
                rows, weights=mask.to_numpy(zero_copy_only=False), minlength=n
            )

        n_a, n_b, n_ab = count(in_a), count(in_b), count(pc.and_(in_a, in_b))
        n_either = n_a + n_b - n_ab
        return pa.array((n_a >= 1) & (n_b >= 1) & (n_either >= 2), type=pa.bool_())

    def _repr_html_(self) -> str:
        """Compact Jupyter summary: claim count, timeline count, head sample."""
        import html as html_mod

        n = len(self)
        n_timelines = len(self.timeline_ids)
        head = min(n, 5)
        rows = []
        for i in range(head):
            claim = self[i]
            shown = "<br>".join(
                html_mod.escape(_node_text(node)) for node in claim.nodes
            )
            rows.append(
                f"<tr><td>{i}</td><td>{html_mod.escape(str(claim.id))}</td>"
                f"<td>{shown}</td></tr>"
            )
        if n > head:
            rows.append("<tr><td colspan='3'>&hellip;</td></tr>")
        header = "<tr><th>#</th><th>id</th><th>nodes</th></tr>"
        return (
            f"<div style='font-family: monospace;'>"
            f"<strong>MatchClaimField</strong> "
            f"<span style='color: #555;'>claims={n}, timelines={n_timelines}</span>"
            f"<table style='border-collapse: collapse; margin-top: 4px;'>"
            f"<thead>{header}</thead><tbody>{''.join(rows)}</tbody>"
            f"</table></div>"
        )


# endregion
