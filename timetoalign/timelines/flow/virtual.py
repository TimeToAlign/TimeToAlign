"""Virtual timelines as group members, MatchClaim sides and event holders,
and the route through a group.

A virtual timeline is a statement on the tree it comes from (its
``virtual_timelines`` entry): it has an ID, a unit, a number type and a
length. Its one object is a :class:`VirtualMember`: an axis from 0 to its
length, holding events of any type and no children, flow control or
conversion maps. A group admits it as a member, a bundle MatchClaims naming
it. Its ID belongs to the manifest of the tree it comes from, so the
member's tree is that tree: a group holding the member holds that tree, and
writes it with the group.

A virtual timeline stating ``through`` a group applies the FlowMap of one
member to another member: a position is carried from one to the other by the
group's own conversion between its members.

Examples:
    >>> from timetoalign.timelines import (
    ...     ContinuousLogicalTimeline,
    ...     ContinuousPhysicalTimeline,
    ...     TimelineGroup,
    ... )
    >>> score = ContinuousLogicalTimeline(length=24, uid="score")
    >>> a = score.create_region(0, 16, id="a")
    >>> b = score.create_region(16, 24, id="b")
    >>> played = score.create_virtual_timeline(
    ...     score.create_flow_map([a, a, b]), id="played"
    ... )
    >>> recording = ContinuousPhysicalTimeline(length=80.0, uid="recording")
    >>> group = TimelineGroup(
    ...     id="performance", timelines=[played.as_member(score), recording]
    ... )
    >>> group.timeline_ids
    ['played', 'recording']
    >>> group.get_timestamp_at(20, "played").get_coordinate_for(
    ...     "recording", format="float"
    ... )
    40.0
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, ClassVar

import pyarrow as pa
import pyarrow.compute as pc

from timetoalign.core import Coordinate, IdCoordinate
from timetoalign.core.enums import NumberType, TimeUnit
from timetoalign.core.fields import _filled
from timetoalign.core.ids import quote_id
from timetoalign.core.time import compare_number_column, struct_to_coordinate
from timetoalign.core.timestamp import _format_coordinate_value

if TYPE_CHECKING:
    from collections.abc import Iterable, Mapping, Sequence

    from timetoalign.core import CoordinateValue, Event, Projection
    from timetoalign.storage import Parse

    from ..base import Timeline
    from ..groups import TimelineGroup, _IdScope
    from .flowmap import CoordinateInput, VirtualTimeline

    # Statically a member answers as a timeline does wherever a group or a
    # bundle reads it; at run time only the answers of an axis holding
    # events are given (VirtualMember._AXIS_ANSWERS), anything else is no
    # attribute.
    _MemberBase = Timeline
else:
    _MemberBase = object


# region The member


class VirtualMember(_MemberBase):
    """A virtual timeline's one object: an axis holding its events.

    What :meth:`VirtualTimeline.as_member
    <timetoalign.timelines.flow.VirtualTimeline.as_member>` gives, and what
    :meth:`AlignmentBundle.get_timeline
    <timetoalign.alignment.AlignmentBundle.get_timeline>` gives for the
    virtual timeline's ID. A virtual timeline has an ID, a unit, a number
    type, its start 0 and its length; the member reads them from the
    virtual timeline its root holds, whenever it is asked, so a virtual
    timeline given a new length answers with it. It holds events of any
    type on its own axis (:meth:`add_events`, :meth:`add_projections`),
    which has no parent: positions on it are its own, never shifted. A
    group's timestamps reach it, a group's table has its column, a
    MatchClaim may name it, a package's registry holds its events under
    its ID. It holds no children, no flow control and no conversion maps of
    its own, and its length is the one its map gives: nothing extends it,
    and a map giving it a length shorter than its events is refused. Event
    IDs are unique among the tree it comes from and every virtual timeline
    of that tree's root. Written with ``events=True``, its events are the
    ``events`` of its ``virtual_timelines`` entry, in the row form of a
    timeline object's.

    The member's manifest tree is the tree its virtual timeline comes from,
    which holds its ID: a group or bundle admitting the member admits that
    tree, writes it, and holds the member under the virtual timeline's ID.
    Its root holds the one member of each virtual timeline, and with it its
    events, as long as the root lives; a copy of the root holds copies.

    Attributes:
        id: The virtual timeline's ID.

    Examples:
        >>> from timetoalign.timelines import ContinuousLogicalTimeline
        >>> score = ContinuousLogicalTimeline(length=24, uid="score")
        >>> a = score.create_region(0, 16, id="a")
        >>> b = score.create_region(16, 24, id="b")
        >>> played = score.create_virtual_timeline(
        ...     score.create_flow_map([a, a, b]), id="played"
        ... )
        >>> member = played.as_member(score)
        >>> member.id, member.length, member is played.as_member(score)
        ('played', Coordinate(Fraction(40, 1), quarters), True)
        >>> member.add_events(
        ...     [{"id": "c1", "event_type": "Chord", "start": 30, "duration": 4}]
        ... )
        ['c1']
        >>> member.get_timestamp_for("c1").axis
        Interval(start=Coordinate(Fraction(30, 1), quarters), end=Coordinate(Fraction(34, 1), quarters))
    """

    _AXIS_ANSWERS: ClassVar[frozenset[str]] = frozenset(
        {
            "_all_conversion_maps",
            "_child_offsets",
            "_children",
            "_conversion_maps",
            "_convert_coordinate_to_self",
            "_events",
            "_find_descendant",
            "_get_available_units",
            "_get_child_coordinate",
            "_get_descendant_timeline_ids",
            "_get_number_type_for_timeline",
            "_get_unit_for_timeline",
            "_get_unit_maps",
            "_holds_position",
            "_iter_descendants",
            "_refuse_boxes_off_their_shapes",
            "_registry",
            "_require_length",
            "domain",
            "events",
            "get_coordinate",
            "get_coordinate_at",
            "get_coordinate_for",
            "get_coordinates_at",
            "get_coordinates_for",
            "get_event",
            "get_events",
            "get_events_at",
            "get_timestamp",
            "get_timestamp_at",
            "get_timestamp_for",
            "get_timestamp_table",
            "get_timestamps_at",
            "get_timestamps_for",
            "is_continuous",
            "is_discrete",
            "is_locked",
            "iter_children",
            "iter_regions",
            "n_children",
            "n_conversion_maps",
            "n_events",
            "n_regions",
            "origin",
            "registry",
        }
    )
    """What the member answers as its axis answers: a timeline holding its
    events and nothing else (no conversion maps, no children), its own
    family's root (the events, the registry, the positions)."""

    _parent: Timeline | None = None
    """A virtual timeline is no child: it has no parent."""

    _virtual_id: str
    _root: Timeline
    _axis_timeline: Timeline | None

    @classmethod
    def of(cls, virtual_id: str, root: Timeline) -> VirtualMember:
        """Return the member of the virtual timeline *virtual_id* of *root*.

        Args:
            virtual_id: The ID of a virtual timeline *root* holds.
            root: The root timeline holding it.

        Raises:
            KeyError: If *root* holds no such virtual timeline.
        """
        root.get_virtual_timeline(virtual_id)
        member = root._virtual_members.get(virtual_id)
        if member is None:
            member = cls(virtual_id, root)
            root._virtual_members[virtual_id] = member
        return member

    def __init__(self, virtual_id: str, root: Timeline) -> None:
        """Make the member; :meth:`of` gives the one member of a virtual timeline.

        Args:
            virtual_id: The ID of a virtual timeline *root* holds.
            root: The root timeline holding it.
        """
        self._virtual_id = virtual_id
        self._root = root
        self._axis_timeline = None

    def __getattr__(self, name: str) -> Any:
        """Answer as the axis of the member's unit, number type and length does.

        Raises:
            AttributeError: For anything an axis holding events only does
                not answer: a virtual timeline holds no children, flow
                control or conversion maps of its own.
        """
        if name in VirtualMember._AXIS_ANSWERS:
            return getattr(self._axis(), name)
        if name.startswith("__") or "_virtual_id" not in self.__dict__:
            raise AttributeError(name)
        raise AttributeError(
            f"virtual timeline {quote_id(self._virtual_id)} is an axis holding "
            f"events only and has no {name!r}: it holds no children, flow "
            "control or conversion maps of its own"
        )

    def __repr__(self) -> str:
        return (
            f"VirtualMember({self.id!r}, unit={self.unit}, length={self.length}, "
            f"root={self._root.id!r})"
        )

    def __str__(self) -> str:
        return f"virtual timeline {quote_id(self.id)} [0, {self.length}]"

    @property
    def id(self) -> str:
        """The virtual timeline's ID."""
        return self._virtual_id

    @property
    def virtual(self) -> VirtualTimeline:
        """The virtual timeline, as its root holds it now."""
        return self._root.get_virtual_timeline(self._virtual_id)

    @property
    def name(self) -> str:
        """The virtual timeline's name, else its ID."""
        name = self.virtual.name
        return self._virtual_id if name is None else name

    @name.setter
    def name(self, value: str | None) -> None:
        """Refuse: the name is the virtual timeline's, stated where its root holds it."""
        raise AttributeError(
            f"the name of virtual timeline {quote_id(self._virtual_id)} is set on "
            "the virtual timeline its root holds, not on its member"
        )

    @property
    def _name(self) -> str | None:
        """The virtual timeline's name as stated, or None."""
        return self.virtual.name

    @property
    def unit(self) -> TimeUnit:
        """The unit of the virtual timeline's axis."""
        return self.virtual.unit

    @property
    def number_type(self) -> NumberType:
        """The number type of the virtual timeline's axis."""
        return self.virtual.number_type

    @property
    def length(self) -> Coordinate:
        """The virtual timeline's length: always known."""
        return self.virtual.length

    @length.setter
    def length(self, value: Any) -> None:
        """Refuse: the length is the virtual timeline's, which its map gives."""
        raise AttributeError(
            f"the length of virtual timeline {quote_id(self._virtual_id)} is the "
            "length its map gives, never set on its member"
        )

    @property
    def class_name(self) -> str:
        """The kind of member, as a display names it."""
        return "VirtualTimeline"

    def add_events(
        self,
        rows: Event | Sequence[dict[str, Any] | Event],
        allow_expansion: bool = False,
        *,
        seed: int | None = None,
        parses: Iterable[Parse] = (),
    ) -> list[str]:
        """Add events of any type to the virtual timeline, on its own axis.

        As :meth:`Timeline.add_events
        <timetoalign.timelines.Timeline.add_events>` adds them, within the
        length the virtual timeline's map gives.

        Raises:
            ValueError: If *allow_expansion* is given, a row ends past the
                length (:meth:`_ensure_capacity`), an ID is held by an event
                of the tree the virtual timeline comes from or of another of
                its root's virtual timelines, or as :meth:`Timeline.add_events
                <timetoalign.timelines.Timeline.add_events>` refuses a row;
                nothing is added then.
        """
        self._refuse_expansion(allow_expansion)
        return self._axis().add_events(rows, seed=seed, parses=parses)

    def add_projections(
        self,
        projections: Projection | Sequence[dict[str, Any] | Projection],
        allow_expansion: bool = False,
        *,
        seed: int | None = None,
        parses: Iterable[Parse] = (),
    ) -> list[str]:
        """Add Projections to the virtual timeline, reusing those it holds.

        As :meth:`Timeline.add_projections
        <timetoalign.timelines.Timeline.add_projections>` adds them, within
        the length the virtual timeline's map gives.

        Raises:
            ValueError: As :meth:`add_events`.
        """
        self._refuse_expansion(allow_expansion)
        return self._axis().add_projections(projections, seed=seed, parses=parses)

    def _ensure_capacity(
        self,
        required_end: CoordinateValue | Coordinate,
        allow_expansion: bool = False,
    ) -> None:
        """Refuse anything ending past the length the virtual timeline's map gives.

        The one check of an end on the virtual axis, whatever brings it:
        events added (:meth:`add_events`, :meth:`add_projections`), a
        ``CHUNK_SENTINEL`` side of :meth:`AlignmentBundle.create_match_claims
        <timetoalign.alignment.AlignmentBundle.create_match_claims>`, rows
        read from a package's registry or a manifest's ``virtual_timelines``
        entry. The length never grows; *allow_expansion* changes nothing.

        Raises:
            ValueError: If *required_end* lies past the length.
        """
        required = (
            required_end.value if isinstance(required_end, Coordinate) else required_end
        )
        length = self.length
        if required > length.value:
            raise ValueError(
                f"virtual timeline {quote_id(self._virtual_id)} ends at {length}, "
                "the length its map gives: nothing on it can end at "
                f"{_format_coordinate_value(required)}"
            )

    def _refuse_length(self, length: Coordinate) -> None:
        """Refuse *length* for the virtual timeline where an event the member
        holds ends past it.

        Each end is compared exactly on an exact axis (an instant's end is
        its start).

        Raises:
            ValueError: Naming the virtual timeline, *length*, and the first
                event of the member ending past it with its end.
        """
        axis = self._axis_timeline
        if axis is None:
            return
        table = axis._events.table
        if not table.num_rows:
            return
        number_type = self.number_type
        start = table.column("start").combine_chunks()
        end = table.column("end").combine_chunks()
        ends = pc.if_else(end.is_valid(), end, start)
        past = _filled(
            pc.invert(
                compare_number_column(ends, length.value, "less_equal", number_type)
            ),
            pa.scalar(False),
        )
        if not pc.any(past).as_py():
            return
        at = pc.index(past, True).as_py()
        event_id = table.column("id")[at].as_py()
        event_end = Coordinate(
            struct_to_coordinate(ends[at].as_py(), number_type),
            self.unit,
            number_type=number_type,
        )
        raise ValueError(
            f"virtual timeline {quote_id(self._virtual_id)} cannot take the "
            f"length {length} its map gives: its event {quote_id(event_id)} "
            f"ends at {event_end}"
        )

    def _add_rows_read(self, rows: Sequence[Mapping[str, Any]]) -> None:
        """Add the event rows of the virtual timeline's manifest entry.

        Read as a timeline reads the rows of its timeline object
        (:meth:`Timeline._event_rows_from_json
        <timetoalign.timelines.Timeline._event_rows_from_json>`), each held
        within the length (:meth:`_ensure_capacity`), their IDs unique
        among the root's families (:meth:`Timeline._refuse_family_event_ids
        <timetoalign.timelines.Timeline._refuse_family_event_ids>`).

        Raises:
            ValueError: As a timeline object's rows are refused, or a row
                ends past the length, or its ID is held by another family
                of the root; nothing is added then.
        """
        if not rows:
            return
        axis = self._axis()
        read = axis._event_rows_from_json([dict(row) for row in rows])
        self._root._refuse_family_event_ids(
            self._virtual_id,
            pa.array([row.get("id") for row in read], pa.string()),
        )
        added = axis._add_stated_events(read)
        if added is not None:
            axis._fit_length(added)

    def _refuse_expansion(self, allow_expansion: bool) -> None:
        """Refuse growing the axis: its length is the one its map gives."""
        if allow_expansion:
            raise ValueError(
                f"the length of virtual timeline {quote_id(self._virtual_id)} is the "
                "length its map gives; adding events never extends it"
            )

    def _is_segment_line_instance(self) -> bool:
        """False: a virtual timeline writes no ``is_segment_line`` and holds no
        timelines as segments.

        It is read as a segment line of its chunks all the same, each segment
        a window onto the stretch its chunk plays
        (:meth:`ResolvedFlowMap.get_chunk_at
        <timetoalign.timelines.flow.flowmap.ResolvedFlowMap.get_chunk_at>`).
        """
        return False

    def _tree_root(self) -> Timeline:
        """Return the root of the tree the virtual timeline comes from."""
        return self._root

    def _family_root(self) -> VirtualMember:
        """Return the member itself: its events are a family of their own,
        on its own axis."""
        return self

    def _join_scope(self, container: _IdScope) -> None:
        """Record on the tree the member comes from that it joined *container*."""
        self._root._join_scope(container)

    def _leave_scope(self, container: _IdScope) -> None:
        """Record that the member left *container*.

        The tree it comes from stays in *container* while the root itself or
        another virtual timeline of it is a member there.
        """
        root = self._root
        if not any(
            member is not self
            and member._tree_root() is root
            and (member is root or isinstance(member, VirtualMember))
            for member in container._scope_members()
        ):
            root._leave_scope(container)

    def _drop_references(self, ids: Any) -> None:
        """Drop the elements of *ids* that left the manifest from the
        statements of the tree the member comes from."""
        self._root._drop_references(ids)

    def _copy_events_to(self, root: Timeline) -> None:
        """Give the member of this virtual timeline of *root*, a copy of this
        member's root, copies of this member's events."""
        events = [dict(event) for event in self._axis()._events]
        if events:
            VirtualMember.of(self._virtual_id, root)._axis()._add_events_unchecked(
                events
            )

    def _axis(self) -> Timeline:
        """The axis the member answers on: a locked timeline holding its events.

        Built in the member's unit and number type, with its ID and length,
        when first asked for; it is the root of its events' family, and the
        member holds its events (its ``_events_holder``), answering for
        their length and IDs. Its length follows the virtual timeline's: a
        rewritten FlowMap giving a length shorter than the events is refused
        before it changes anything (:meth:`_refuse_length`).

        Raises:
            ValueError: If the virtual timeline's length changed to end before
                an event the member holds.
        """
        from ..types import get_timeline_class

        virtual = self.virtual
        axis = self._axis_timeline
        if axis is None:
            unit = virtual.unit
            timeline_class = get_timeline_class(
                unit.domain.value, discrete=unit.is_discrete
            )
            axis = timeline_class(
                length=virtual.length,
                unit=unit,
                number_type=virtual.number_type,
                uid=self._virtual_id,
                locked=True,
            )
            axis._events_holder = self
            self._axis_timeline = axis
        elif axis.length != virtual.length:
            self._refuse_length(virtual.length)
            axis._set_length(virtual.length)
        return axis


def virtual_event_rows(root: Timeline, virtual_id: str) -> list[dict[str, Any]]:
    """Return the event rows of a virtual timeline of *root* as its manifest
    entry holds them with ``events=True``.

    The row form of a timeline object's ``events``
    (:meth:`Timeline._event_rows_to_json
    <timetoalign.timelines.Timeline._event_rows_to_json>`), written by the
    same code; none where the virtual timeline was never given a member.
    """
    member = root._virtual_members.get(virtual_id)
    return [] if member is None else member._axis()._event_rows_to_json()


def place_virtual_events(
    entries: Sequence[Mapping[str, Any]], timelines: Mapping[str, Timeline]
) -> None:
    """Put the ``events`` of a manifest's virtual timeline entries on their members.

    Args:
        entries: The manifest's ``virtual_timelines`` entries, IDs bare.
        timelines: Every timeline of the manifest, by ID; the roots hold
            the virtual timelines already.

    Raises:
        ValueError: As :meth:`VirtualMember._add_rows_read` refuses rows.
    """
    rows = {entry["id"]: entry["events"] for entry in entries if "events" in entry}
    if not rows:
        return
    for timeline in timelines.values():
        for virtual_id in timeline._virtual_timelines:
            if virtual_id in rows:
                VirtualMember.of(virtual_id, timeline)._add_rows_read(rows[virtual_id])


def _member_named(timelines: dict[str, Timeline], member_id: str) -> Timeline:
    """Return the timeline or virtual timeline a group's ``members`` names.

    Args:
        timelines: Every timeline of a manifest, roots and descendants, by
            ID; the roots hold the manifest's virtual timelines.
        member_id: A member of a ``Group`` object.

    Raises:
        KeyError: If neither a timeline nor a virtual timeline has the ID.
    """
    if member_id in timelines:
        return timelines[member_id]
    for timeline in timelines.values():
        if member_id in timeline._virtual_timelines:
            return VirtualMember.of(member_id, timeline)
    raise KeyError(
        f"{quote_id(member_id)} names no timeline and no virtual timeline. "
        f"Available timelines: {list(timelines)}"
    )


# endregion


# region The route through a group


def _through_group(root: Timeline, group_id: str, what: str) -> TimelineGroup:
    """Return the group named *group_id* that a timeline of *root*'s tree is in.

    Args:
        root: The root of the tree a virtual timeline comes from.
        group_id: The ID its ``through`` states.
        what: How a message names the virtual timeline.

    Raises:
        ValueError: If no group of that ID holds a timeline of the tree (a
            conversion map's ID among them: carrying a FlowMap through one is
            not evaluated), or several do.
    """
    from ..groups import TimelineGroup

    found: list[TimelineGroup] = []
    for container in root._scope_containers():
        if isinstance(container, TimelineGroup) and container.id == group_id:
            if not any(group is container for group in found):
                found.append(container)
    if not found:
        raise ValueError(
            f"{what} goes through {quote_id(group_id)}, which is no group holding "
            f"a timeline of the tree of {quote_id(root.id)}: carrying a FlowMap "
            "through anything else (a conversion map) is not supported yet"
        )
    if len(found) > 1:
        raise ValueError(
            f"{what} goes through group {quote_id(group_id)}, and {len(found)} "
            "groups of that ID hold timelines of its tree"
        )
    return found[0]


def _carry_through(
    group: TimelineGroup,
    coordinate: CoordinateInput,
    source_id: str,
    target_id: str,
) -> Coordinate:
    """Carry a position from one timeline of a group to another.

    Each of the two is a member of the group or a descendant of one. The
    position goes from *source_id* to the member holding it by exact offset
    arithmetic, from that member to every other by the group's own
    conversion between its members (:meth:`TimelineGroup.get_timestamp_at
    <timetoalign.timelines.TimelineGroup.get_timestamp_at>`), and is read
    on *target_id*: in its unit and declared number type.

    Args:
        group: The group.
        coordinate: A position on *source_id*: a bare value, a Coordinate in
            its unit or an IdCoordinate naming it.
        source_id: The timeline the position is on.
        target_id: The timeline it is carried to.

    Returns:
        The position on *target_id*.

    Raises:
        KeyError: If *source_id* or *target_id* is neither a member nor
            inside one.
        ValueError: If the position lies outside *source_id*, an
            IdCoordinate names another timeline, or the position does not
            reach *target_id* (outside the child of a member).

    Examples:
        >>> from fractions import Fraction
        >>> from timetoalign.timelines import ContinuousLogicalTimeline, TimelineGroup
        >>> edition = ContinuousLogicalTimeline(length=30, uid="edition")
        >>> score = ContinuousLogicalTimeline(length=24, uid="score")
        >>> group = TimelineGroup(id="scores", timelines=[edition, score])
        >>> _carry_through(group, 5, "edition", "score")
        Coordinate(Fraction(4, 1), quarters)
        >>> _carry_through(group, Fraction(18), "score", "edition")
        Coordinate(Fraction(45, 2), quarters)
    """
    source = group._resolve_member(source_id)
    if isinstance(coordinate, IdCoordinate) and coordinate.timeline_id != source_id:
        raise ValueError(
            f"{coordinate!r} is no position of timeline {quote_id(source_id)}"
        )
    position = source.get_coordinate_at(coordinate, format="coordinate")
    assert isinstance(position, Coordinate)
    members = list(group)
    member = source
    while not any(member is held for held in members):
        parent = member._parent
        assert parent is not None, "a timeline inside a member has the member above it"
        member = parent
    if member is not source:
        position = member.get_coordinate_at(
            IdCoordinate.from_coordinate(position, source.id), format="coordinate"
        )
        assert isinstance(position, Coordinate)
    reached = group.get_timestamp_at(position, member.id, conversion_maps=False)
    if target_id not in reached.coordinates:
        group._resolve_member(target_id)
        raise ValueError(
            f"{position} on {quote_id(member.id)} does not reach "
            f"{quote_id(target_id)} in group {quote_id(group.id)}"
        )
    carried = reached.coordinates[target_id]
    return Coordinate(carried.value, carried.unit, number_type=carried.number_type)


# endregion
