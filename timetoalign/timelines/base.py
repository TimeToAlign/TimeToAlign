"""Timeline: The central object of TimeToAlign!

A Timeline is a positive coordinate axis defined by an origin (zero) and a
measuring unit. It can hold events (via an EventData) and nested child
timelines (segments) that share the same coordinate type.

Design principles:
- Events stored in PyArrow-based EventData (no flyweight pattern)
- Children stored as direct object references AND as segment events
- Unit validation at add-time prevents coordinate type mismatches
- A locked timeline's length is fixed; an embedded child's length changes
  only within its parent's known length
"""

from __future__ import annotations

import copy
import logging
import weakref
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import replace
from fractions import Fraction
from types import MappingProxyType
from typing import TYPE_CHECKING, Any, ClassVar, Iterator, Literal

import pyarrow as pa
import pyarrow.compute as pc
from typing_extensions import Self

from timetoalign.core import (
    Coordinate,
    CoordinateSpec,
    CoordinateValue,
    Domain,
    NumberType,
    TimeUnit,
)
from timetoalign.core.ids import (
    IdMinter,
    _OpenObject,
    _refuse_held_ids,
    content_minter,
    quote_id,
    timeline_id_prefix,
    validate_id,
)
from timetoalign.core.time import (
    child_end_number,
    express_as,
    express_scalar_as,
    number_from_json,
    number_to_json,
    shift_number,
    struct_to_rational,
)
from timetoalign.core.timestamp import _format_coordinate_value
from timetoalign.maps import (
    ChainMap,
    ConversionMap,
    LinearMap,
    MeasureRecordMap,
    ScalarMap,
)
from timetoalign.storage import EventData
from timetoalign.storage.events import BOX_EVENT_TYPE, SHAPE_FIELDS
from timetoalign.storage.registry import SEGMENT_KIND, EventRegistry

from .engines import (
    ChildrenMixin,
    ConversionMapsMixin,
    EventsMixin,
    ExternalReferencesMixin,
    RegionsMixin,
    SegmentsMixin,
    TabularExportMixin,
)
from .engines import children as _children_engine
from .engines import conversion as _conversion_engine
from .engines import (
    empty_external_reference_table,
)
from .engines.events import _named
from .flowcontrol import (
    FlowControlElement,
    FlowControlRegistry,
    FlowControlView,
    Jump,
)
from .manifest import (
    Manifest,
    ManifestFileMixin,
    _manifest_ids_of,
    axis_value_from_json,
    axis_value_to_json,
    listed,
    matches_any,
    select,
)
from .metric import MetricMap
from .regions import Region
from .statements import (
    STATE_KEYS,
    MutableStatementsMixin,
    needed_prefixes,
    read_statement_state,
    statement_holders,
)
from .structure import MeasureMap

if TYPE_CHECKING:
    from timetoalign.display.ascii import Diagram

    from .groups import _IdScope
    from .manifest import MeasureMapEntries

module_logger = logging.getLogger(__name__)

# region Constants

# Traversal order options for iterating children
TraversalOrder = Literal["sorted", "depth_first", "breadth_first"]

# endregion


def _is_record_map_on(cmap: ConversionMap[Any], unit: TimeUnit) -> bool:
    """Whether *cmap* reads a timeline's measure map on an axis of *unit*.

    It does as a ``MeasureRecordMap`` on a quarters axis, or as a
    ``ChainMap`` of a ``LinearMap`` from *unit* to quarters and a
    ``MeasureRecordMap``.
    """
    if isinstance(cmap, MeasureRecordMap):
        return unit is TimeUnit.quarters
    if not isinstance(cmap, ChainMap) or len(cmap.maps) != 2:
        return False
    first, last = cmap.maps
    return (
        isinstance(last, MeasureRecordMap)
        and isinstance(first, (LinearMap, ScalarMap))
        and first.source_unit is unit
        and first.target_unit is TimeUnit.quarters
    )


def _refuse_negative_length(length: Coordinate, timeline_id: str) -> Coordinate:
    """Return *length*, raising ``ValueError`` if it is negative."""
    if length.value < 0:
        raise ValueError(
            f"length {_format_coordinate_value(length.value)} of '{timeline_id}' "
            "is negative"
        )
    return length


def _length_text(length: CoordinateValue | Coordinate | None) -> str | None:
    """The length a timeline is built with, as its content seed spells it."""
    if isinstance(length, Coordinate):
        return f"{length.value} {length.unit.value}"
    return None if length is None else str(length)


class UnknownLengthError(ValueError):
    """An operation needs the end of a timeline whose length is unknown.

    A length of ``None`` states that the length is not known. Operations that
    do not need the end work on such a timeline; an operation that needs it
    raises this error before it changes anything.

    Attributes:
        timeline_id: The id of the timeline whose length is unknown.
        operation: What could not be done without the end.
    """

    def __init__(self, timeline_id: str, operation: str) -> None:
        """Name the timeline and the operation that needs its end.

        Args:
            timeline_id: The id of the timeline whose length is unknown.
            operation: What could not be done, as a verb phrase.
        """
        self.timeline_id = timeline_id
        self.operation = operation
        super().__init__(
            f"Cannot {operation}: the length of timeline '{timeline_id}' is unknown"
        )


class Timeline(
    EventsMixin,
    ExternalReferencesMixin,
    ChildrenMixin,
    ConversionMapsMixin,
    TabularExportMixin,
    RegionsMixin,
    SegmentsMixin,
    MutableStatementsMixin,
    ManifestFileMixin,
    _OpenObject,
):
    """A positive coordinate axis with events and nested child timelines.

    A Timeline represents a temporal dimension in one of three domains
    (Logical, Physical, Graphical) with either continuous or discrete
    coordinates. It stores events in an EventData and can contain
    nested child timelines (segments) at specified offsets.

    **Intended usage:** This base class provides the full Timeline API but
    does not enforce domain or modality constraints. For typical usage,
    prefer one of the six concrete subclasses or the ``create_timeline()``
    factory function:

    - ``ContinuousLogicalTimeline`` -- beats, quarters, measures (Fraction)
    - ``DiscreteLogicalTimeline`` -- ticks (int)
    - ``ContinuousPhysicalTimeline`` -- seconds, ms, minutes (float)
    - ``DiscretePhysicalTimeline`` -- samples, frames (int)
    - ``ContinuousGraphicalTimeline`` -- cm, inches, points (float)
    - ``DiscreteGraphicalTimeline`` -- pixels (int)

    These subclasses restrict allowed units and number types to prevent
    accidental cross-domain errors and provide sensible defaults.

    Direct instantiation of ``Timeline`` is appropriate for internal use,
    generic algorithms that operate across domains, or advanced scenarios
    where domain constraints are intentionally relaxed.

    If you have a ``Timeline`` instance and need the appropriate typed
    subclass, use :meth:`to_typed`.

    Attributes:
        id: Unique identifier for this timeline.
        unit: The time unit for coordinates (e.g., seconds, quarters, pixels).
        number_type: The numeric type for coordinates (int, float, Fraction).
        domain: The temporal domain (derived from unit).
        origin: The start coordinate (always 0).
        length: The end coordinate, or ``None`` when the length is unknown.
        is_locked: Whether the timeline's length is fixed.
        is_discrete: Whether the timeline uses discrete coordinates.
        is_continuous: Whether the timeline uses continuous coordinates.
        statements: What the timeline stands for, as property–value pairs,
            with their :attr:`provenance` (see
            :mod:`~timetoalign.timelines.statements`).

    Examples:
        >>> # Preferred: use concrete subclasses
        >>> from timetoalign.timelines import ContinuousPhysicalTimeline
        >>> audio = ContinuousPhysicalTimeline(length=180.0)

        >>> # Or use the factory to auto-select the right subclass
        >>> from timetoalign.timelines import create_timeline
        >>> tl = create_timeline(loader)

        >>> # Direct base class (internal/advanced use)
        >>> from timetoalign.core import TimeUnit
        >>> tl = Timeline(length=100, unit=TimeUnit.seconds)
    """

    # region Class Variables

    # Subclasses can override this to restrict which units they accept.
    # Which NUMBER types a timeline accepts is not a property of the
    # timeline at all -- it follows from the unit (see
    # ``TimeUnit.allowed_number_types``), so there is nothing to declare.
    _allowed_units: ClassVar[frozenset[TimeUnit] | None] = None

    # Default unit (subclasses override)
    _default_unit: ClassVar[TimeUnit] = TimeUnit.seconds

    # EventData class to use (subclasses can override for domain-specific data)
    _event_data_class: ClassVar[type[EventData]] = EventData

    # The keys of a timeline object, in the order the dictionary form writes
    # them; ``events`` and ``external_references`` only when requested.
    _dict_keys: ClassVar[tuple[str, ...]] = (
        "id",
        "name",
        "unit",
        "number_type",
        "offset",
        "length",
        "locked",
        "is_segment_line",
        "meta",
        "children",
        "conversion_maps",
        "regions",
        "flow_control",
        *STATE_KEYS,
        "events",
        "external_references",
    )
    # Where a root's origin lies on its unit's absolute axis (a manifest
    # root's ``offset``), or None. Stored and written back only.
    _root_offset: Coordinate | None = None

    # The manifest this timeline was read from as a whole, written back
    # around it; None for a timeline not read from a manifest.
    _manifest: Manifest | None = None

    # What holds this timeline's events as its own where that is not the
    # timeline itself: the member of a virtual timeline, whose hidden axis
    # this timeline is. It answers for their length and their IDs.
    _events_holder: Timeline | None = None

    @classmethod
    def _from_dict_initial_length(
        cls, length: Coordinate | None
    ) -> CoordinateValue | None:
        """Return the length to construct with while rebuilding a timeline."""
        return None if length is None else length.value

    def _finalize_from_dict(self, length: Coordinate | None) -> None:
        """Restore state that must be set after children are added."""

    # endregion

    # region Initialization

    def __init__(
        self,
        length: CoordinateValue | Coordinate | None = 0,
        unit: TimeUnit | str | None = None,
        number_type: NumberType | str | None = None,
        uid: str | None = None,
        name: str | None = None,
        locked: bool = False,
        meta: dict[str, Any] | None = None,
        *,
        seed: int | None = None,
    ) -> None:
        """Initialize a Timeline.

        Args:
            length: The length (end coordinate) of the timeline. Default 0.
                ``None`` states that the length is unknown; positions on such
                a timeline are not bounded above.
            unit: The time unit for coordinates. Defaults to class default.
            number_type: The number type for coordinates. Defaults to the
                one the unit itself uses.
            uid: Explicit identifier, kept verbatim. When None, an id is
                minted with the unit's prefix (``clt``, ``dpt``, ...): from
                ``IdMinter(seed)`` with *seed*, else from the content minter
                of the class, unit, number type, length and name.
            name: Human-readable name for display (distinct from uid).
            locked: If True, the length is fixed, known or not, and the
                timeline cannot expand. Default False.
            meta: Additional metadata dictionary.
            seed: The seed of the minter of the id when *uid* is None; not
                stored.

        Raises:
            ValueError: If unit or number_type is not allowed for this class,
                or if *uid* is not a valid id.
            TypeError: If length is not a valid coordinate value.
        """
        # The types of the state the engines read are declared once, on
        # ``engines.host.TimelineHost``.

        # Resolve unit
        if unit is None:
            unit = self._default_unit
        elif isinstance(unit, str):
            unit = TimeUnit(unit)
        # Validate against the concrete runtime class so each leaf type's unit
        # contract is enforced by the shared base constructor.
        type(self)._validate_unit(unit)
        self._unit = unit

        # Resolve number_type -- the unit decides what it can be.
        self._number_type = unit.resolve_number_type(number_type)

        # A given id is kept; otherwise one is minted, from the seed or the
        # content the timeline is built with.
        if uid is not None:
            self._id = validate_id(uid)
        else:
            prefix = timeline_id_prefix(unit)
            minter = (
                IdMinter(seed)
                if seed is not None
                else content_minter(
                    prefix,
                    type(self).__name__,
                    unit.value,
                    self._number_type.name,
                    _length_text(length),
                    name,
                )
            )
            self._id = minter.mint(prefix)
        self._parent = None
        # The groups and bundles this timeline joined, held weakly: their
        # trees share one id scope with this timeline's tree while they live.
        self._scopes: list[weakref.ref[_IdScope]] = []

        self._length = self._make_length(length)

        # State
        self._locked = locked
        self._name = name
        self._meta = dict(meta) if meta else {}

        # Event storage: the registry of the timeline's family (its root and
        # every descendant); this timeline reads its own rows through
        # ``_events``.
        self._registry = EventRegistry(
            self._id,
            self._event_data_class.empty(self._unit, self._number_type),
            host=self,
        )

        # Incoming external references (annotations pointing at own events)
        self._external_references = empty_external_reference_table()

        # Child timeline storage
        self._children = {}
        self._child_offsets = {}

        # Conversion maps
        self._conversion_maps = {}

        # Maps TimeUnit -> the ConversionMaps registered for that unit via
        # add_conversion_map(), in attachment order, so that any C-Map with a
        # target_unit is available in the TimeStamp system.
        self._unit_maps = {}

        # Region storage (named TimeIntervals)
        # A Region is a named part of a timeline defined by a TimeInterval.
        self._regions = {}

        # Authored structure and control events belong to this exact extent.
        # The measure map is held by the conversion map reading it on this
        # axis: a MeasureRecordMap, or a ChainMap of a LinearMap to quarters
        # and a MeasureRecordMap.
        self._measure_record_map = None
        self._metric_map: MetricMap | None = None
        self._adopt_flow_control(
            FlowControlRegistry(unit=self._unit, number_type=self._number_type)
        )

        # The FlowMaps naming this timeline as their root, and the virtual
        # timelines that come from its tree, by ID; a manifest lists both
        # at its top level. The one object of each virtual timeline, made
        # when first asked for, holds its events.
        self._flow_maps = {}
        self._virtual_timelines = {}
        self._virtual_members = {}

        # What the timeline stands for: its statements and provenance as the
        # file writes them, and the prefixes they need beyond the catalogue's.
        self._statement_state: dict[str, Any] = {}
        self._prefixes: dict[str, str] = {}

        # Logger
        self._logger = module_logger.getChild(self._id)

    # endregion

    # region Class Methods - Validation

    @classmethod
    def _validate_unit(cls, unit: TimeUnit) -> None:
        """Validate that unit is allowed for this Timeline class.

        Args:
            unit: The unit to validate.

        Raises:
            ValueError: If unit is not in _allowed_units.
        """
        if cls._allowed_units is not None and unit not in cls._allowed_units:
            allowed = ", ".join(sorted(str(u) for u in cls._allowed_units))
            raise ValueError(
                f"{cls.__name__} does not allow unit '{unit}'. "
                f"Allowed units: {allowed}"
            )

    # endregion

    # region Class Methods - Construction

    @classmethod
    def resolve_subclass(
        cls,
        unit: TimeUnit | str,
        number_type: NumberType | str | None = None,
    ) -> type[Timeline]:
        """Return the most specific Timeline subclass for a unit/number_type pair.

        Inspects all subclasses and selects the one whose
        ``_allowed_units`` includes *unit*.  Among candidates the selection
        prefers, in order:

        1. A class whose default unit uses *number_type* (when supplied).
        2. The class with the **smallest** ``_allowed_units`` set (most
           specific domain).

        Further-derived subclasses participate in the lookup and can be
        selected when they are the most specific matching candidate.

        Falls back to the base ``Timeline`` if no subclass claims the unit.

        Args:
            unit: The time unit to look up.
            number_type: Optional number type for disambiguation
                (e.g. ``NumberType.fraction`` selects a fractional logical
                timeline over ``DiscreteLogicalTimeline``).

        Returns:
            The most specific Timeline subclass that accepts *unit*.

        Examples:
            >>> Timeline.resolve_subclass(TimeUnit.quarters, NumberType.fraction)
            <class 'timetoalign.timelines.types.ContinuousLogicalTimeline'>
            >>> Timeline.resolve_subclass(TimeUnit.pixels)
            <class 'timetoalign.timelines.types.DiscreteGraphicalTimeline'>
        """
        if isinstance(unit, str):
            unit = TimeUnit(unit)
        if isinstance(number_type, str):
            number_type = NumberType(number_type)

        def _all_subclasses(base: type[Timeline]) -> Iterator[type[Timeline]]:
            """Yield *base* and all its descendants (breadth-first)."""
            for sub in base.__subclasses__():
                yield sub
                yield from _all_subclasses(sub)

        candidates: list[type[Timeline]] = []
        for sub in _all_subclasses(Timeline):
            allowed = getattr(sub, "_allowed_units", None)
            if allowed is not None and unit in allowed:
                candidates.append(sub)

        if not candidates:
            return Timeline

        # Sort by allowed-units size (smallest = most specific domain)
        candidates.sort(key=lambda c: len(getattr(c, "_allowed_units", frozenset())))

        # If number_type is given, prefer a candidate whose own default unit
        # counts that way -- a fractional request lands on the timeline
        # whose default unit is fractional.
        if number_type is not None:
            for cand in candidates:
                default_unit = getattr(cand, "_default_unit", None)
                if (
                    default_unit is not None
                    and default_unit.default_number_type == number_type
                ):
                    return cand

        # Return the most specific candidate (smallest allowed-units set)
        return candidates[0]

    @classmethod
    def empty(
        cls,
        unit: TimeUnit | str | None = None,
        number_type: NumberType | str | None = None,
        **kwargs: Any,
    ) -> Self:
        """Create an empty Timeline with length 0.

        Args:
            unit: The time unit. Defaults to class default.
            number_type: The number type. Defaults to class default.
            **kwargs: Additional arguments passed to __init__.

        Returns:
            A new empty Timeline.
        """
        return cls(length=0, unit=unit, number_type=number_type, **kwargs)

    @classmethod
    def from_events(
        cls,
        rows: list[dict[str, Any]],
        unit: TimeUnit | str | None = None,
        number_type: NumberType | str | None = None,
        **kwargs: Any,
    ) -> Self:
        """Create a Timeline from event dictionaries.

        The timeline length is automatically set to accommodate all events.

        Args:
            rows: List of event dictionaries with keys:
                - id: unique identifier
                - temporal_type: "instant" or "interval"
                - event_type: class name (e.g., "ScoreNote", "Beat")
                - instant: coordinate (for instant events)
                - start, end: coordinates (for interval events)
            unit: The time unit. Defaults to class default.
            number_type: The number type. Defaults to class default.
            **kwargs: Additional arguments passed to __init__.

        Returns:
            A new Timeline containing the events.
        """
        if not rows:
            return cls.empty(unit=unit, number_type=number_type, **kwargs)

        # Calculate max coordinate to determine length
        max_coord: Any = 0
        for row in rows:
            if row.get("instant") is not None:
                max_coord = max(max_coord, cls._coord_to_value(row["instant"]))
            if row.get("end") is not None:
                max_coord = max(max_coord, cls._coord_to_value(row["end"]))
            elif row.get("start") is not None and row.get("duration") is not None:
                start = cls._coord_to_value(row["start"])
                duration = cls._coord_to_value(row["duration"])
                # The end the row is completed with: on a float axis the
                # decimal offset step, so the length holds it exactly.
                end = (
                    shift_number(start, duration, subtract=False)
                    if isinstance(start, float) or isinstance(duration, float)
                    else start + duration
                )
                max_coord = max(max_coord, end)

        timeline = cls(length=max_coord, unit=unit, number_type=number_type, **kwargs)
        timeline._add_stated_events(rows)
        return timeline

    @classmethod
    def from_event_data(
        cls,
        data: EventData,
        **kwargs: Any,
    ) -> Self:
        """Create a Timeline from an existing EventData.

        Args:
            data: The EventData containing events.
            **kwargs: Additional arguments passed to __init__ (except unit/number_type).

        Returns:
            A new Timeline holding the events in its own ``EventData`` over
            the same table: adding events to it leaves *data* unchanged.
        """
        coord_range = data.coordinate_range()
        length = coord_range[1] if coord_range else 0

        timeline = cls(
            length=length,
            unit=data.unit,
            number_type=data.number_type,
            **kwargs,
        )
        timeline._replace_events(data)
        return timeline

    # endregion

    # region Properties - Identity

    @property
    def id(self) -> str:
        """Unique identifier for this timeline."""
        return self._id

    @property
    def name(self) -> str:
        """Human-readable name for display.

        Returns the explicit name if set, otherwise falls back to the ID.
        Use this for user-facing displays (e.g., timestamp field headers).
        """
        return self._name if self._name is not None else self._id

    @name.setter
    def name(self, value: str | None) -> None:
        """Set the human-readable name."""
        self._name = value

    @property
    def class_name(self) -> str:
        """The class name of this timeline."""
        return self.__class__.__name__

    def _is_segment_line_instance(self) -> bool:
        """Whether this timeline is a SegmentLine (the dictionary's flag)."""
        return False

    @property
    def _timeline(self) -> Timeline:
        """This timeline itself, where an engine passes ``self`` on as a Timeline."""
        return self

    # endregion

    # region Properties - Coordinate Type

    @property
    def unit(self) -> TimeUnit:
        """The time unit for coordinates."""
        return self._unit

    @property
    def number_type(self) -> NumberType:
        """The number type for coordinates."""
        return self._number_type

    @property
    def domain(self) -> Domain:
        """The temporal domain (derived from unit)."""
        return self._unit.domain

    @property
    def is_discrete(self) -> bool:
        """Whether this timeline uses discrete (integer) coordinates.

        Derived from the unit's inherent discreteness. Discrete timelines
        measure time in countable units (ticks, samples, frames, pixels).

        Returns:
            True if the timeline's unit is inherently discrete.

        Examples:
            >>> DiscreteLogicalTimeline(length=1920).is_discrete
            True
            >>> ContinuousPhysicalTimeline(length=10.0).is_discrete
            False
        """
        return self._unit.is_discrete

    @property
    def is_continuous(self) -> bool:
        """Whether this timeline uses continuous (real-valued) coordinates.

        The logical complement of :attr:`is_discrete`. Continuous timelines
        measure time in units that allow arbitrary precision (seconds,
        quarters, centimeters, etc.).

        Returns:
            True if the timeline's unit is not inherently discrete.

        Examples:
            >>> ContinuousLogicalTimeline(length=Fraction(4, 1)).is_continuous
            True
            >>> DiscreteGraphicalTimeline(length=1920).is_continuous
            False
        """
        return not self._unit.is_discrete

    # endregion

    # region Properties - Boundaries

    @property
    def origin(self) -> Coordinate:
        """The start coordinate (always 0)."""
        return self._make_coordinate(0)

    @property
    def length(self) -> Coordinate | None:
        """The end coordinate (length of the timeline), ``None`` when unknown."""
        return self._length

    @length.setter
    def length(self, value: CoordinateSpec | None) -> None:
        """Set the timeline length, or ``None`` to state that it is unknown.

        Args:
            value: New length value, or ``None``.

        A child's new end must lie within its parent's known length, which
        never grows with it; a segment must keep ending at its successor's
        offset, the last one at the line's known length.

        Raises:
            RuntimeError: If timeline is locked.
            ValueError: If new length is less than current content, or the
                parent cannot contain the new end.
        """
        self._check_not_locked("set length")

        if value is None:
            self._set_length(None)
            return

        new_length = self.get_coordinate_at(value, format="coordinate")

        # Check that new length accommodates all content
        max_content = self._get_max_content_coordinate()
        if new_length.value < max_content:
            raise ValueError(
                f"Cannot reduce length to "
                f"{_format_coordinate_value(float(new_length.value))}: "
                f"content extends to {_format_coordinate_value(float(max_content))}"
            )

        self._set_length(new_length)

    @property
    def is_length_known(self) -> bool:
        """Whether this timeline's length is known (not ``None``)."""
        return self._length is not None

    @property
    def start(self) -> Coordinate:
        """Alias for origin."""
        return self.origin

    @property
    def end(self) -> Coordinate | None:
        """Alias for length: ``None`` when the length is unknown."""
        return self._length

    @property
    def reach(self) -> Coordinate:
        """The farthest coordinate on this axis that the content reaches.

        Content means the children's ends, region ends, the coordinate of
        every flow-control element, the place of every destination of a Jump
        that states a distance (``by``), and the end of the measure map.
        A child of unknown length contributes its offset plus its own reach.
        Events are not part of it. A timeline without such content reaches
        ``0``. The reach is independent of the length, known or not; displays
        use it as the extent of a timeline whose length is unknown.

        Examples:
            >>> tl = ContinuousLogicalTimeline(length=None)
            >>> tl.create_region(2, 6).end.value
            Fraction(6, 1)
            >>> tl.reach
            Coordinate(Fraction(6, 1), quarters)
        """
        candidates: list[CoordinateValue] = [0]
        for child_id, child in self._children.items():
            offset = self._child_offsets[child_id].value
            extent = child._extent
            local_end = child.reach.value if extent is None else extent
            candidates.append(child_end_number(offset, local_end, self._number_type))
        for region in self._regions.values():
            candidates.append(region.end.value)
        registry = self._flow_control
        candidates.extend(item.coordinate.value for item in registry.elements)
        for jump in registry.jumps:
            candidates.extend(
                registry.place_of(destination, jump).value
                for destination in jump.targets
                if destination.by is not None
            )
        measure_map = self.measure_map
        if measure_map is not None:
            for measure in measure_map:
                if measure.qstamp is None:
                    continue
                candidates.append(
                    self._from_quarters(
                        measure.qstamp
                        if measure.actual_length is None
                        else measure.qstamp + measure.actual_length
                    )
                )
        return self._make_coordinate(express_as(max(candidates), self._number_type))

    # endregion

    # region Properties - State

    @property
    def is_locked(self) -> bool:
        """Whether this timeline's length is fixed, known or not."""
        return self._locked

    @property
    def is_segment_line(self) -> bool:
        """Whether children exactly and contiguously cover this timeline.

        The answer is structural: a timeline of any class whose children tile
        it without gap or overlap is one, and a timeline without children is
        not. A child of unknown length ends at its successor's offset; the
        last child's end is compared with the length only when both are known.
        :meth:`as_segment_line` casts such a timeline to a ``SegmentLine``.
        """
        return self._segment_line_structure_error() is None

    @property
    def meta(self) -> dict[str, Any]:
        """Metadata dictionary."""
        return dict(self._meta)

    @property
    def root_offset(self) -> Coordinate | None:
        """Where a root's origin lies on its unit's absolute axis, or None.

        A manifest root may carry an ``offset``, negative included: a
        recording whose origin is a point in absolute time, for example.
        :meth:`from_dict` keeps it here and :meth:`to_dict` writes it back;
        no coordinate, conversion, child placement or containment reads it.
        """
        return self._root_offset

    @property
    def measure_map(self) -> MeasureMap | None:
        """Authored measure structure; absent on fresh and derived slices.

        A child holds one only when it was created with ``measures=True``
        (see :meth:`create_child`), the slice of its parent's map over its
        span. A measure map's positions are quarters; on an axis in other units
        the timeline reaches it through a ``LinearMap`` to quarters (see
        :meth:`add_measure_map`).
        """
        record = self._measure_record_map
        if record is None:
            return None
        if isinstance(record, ChainMap):
            record = record.maps[-1]
        # _set_measure_record_map admits only a MeasureRecordMap, alone or last
        # in a ChainMap.
        assert isinstance(record, MeasureRecordMap)
        return record.measure_map

    @property
    def metric_map(self) -> MetricMap | None:
        """The timeline's one metric map, or None (see :meth:`add_metric_map`).

        Its meters, hypermeters, readings and tempo maps lie on this
        timeline's axis; it names the timeline by its ID. A manifest lists it
        among its top-level ``metric_maps``. A derived slice holds none.
        """
        return self._metric_map

    @property
    def flow_control(self) -> FlowControlRegistry:
        """The timeline's flow-control elements, bound to its axis."""
        return self._flow_control

    @property
    def tree_flow_control(self) -> FlowControlView:
        """The flow control of this timeline and of its descendants, on its axis.

        Flow control holds across descendants: a timeline is played with
        its own elements and those of every descendant of its unit, each
        element at its position on this timeline's axis (the coordinate the
        descendant states it at plus the descendant's offset from here).
        The view is what :meth:`get_flow` and
        :meth:`create_flow_maps_from_flow_control` play; the elements stay
        stored on the timeline stating them (:attr:`flow_control`) and keep
        their IDs.

        A destination's ``to`` names a jump target or a place of any
        timeline of the tree (the start of a Region, of a timeline), read on
        this axis. A destination without place goes on at the nearest
        SectionBreak not rejected that lies before its Jump on this axis,
        stated by any timeline of the tree, but never before the start of
        the timeline stating the Jump, which counts as a section boundary
        for it: a child at offset 4 stating a repeat sign without place at
        8 goes back to 4 when the root is played, as it goes back to its own
        0 when played alone, unless a section break lies from 4 up to 12.
        A descendant in another unit would be left out, since its positions
        do not lie on this axis; there is none, as a child in another unit
        than its parent's is refused (:meth:`add_child`), so the view
        gathers the whole subtree.

        Positions are summed exactly: each offset and coordinate is read as
        the number it is (a float as its exact binary value), and the sum
        is expressed in this axis's number type once, so that on a float
        axis two elements lie at one position exactly when their exact sums
        round to one double. One Jump per position of the root's axis holds
        when an element or a child is added (:meth:`add_child`,
        :meth:`FlowControlRegistry.add_all
        <timetoalign.timelines.flowcontrol.FlowControlRegistry.add_all>`);
        two Jumps whose exact positions differ but round to one double of a
        float axis are held, and are refused here.

        Raises:
            ValueError: If the elements gathered cannot be played together,
                in the words a registry refuses an element with: two Jumps
                not rejected lie at one position of this axis, or a ``to`` or
                an ``after`` names nothing of the tree.

        Examples:
            >>> from timetoalign.core import Coordinate
            >>> from timetoalign.timelines import ContinuousLogicalTimeline
            >>> from timetoalign.timelines.flowcontrol import Jump, JumpDestination
            >>> work = ContinuousLogicalTimeline(length=20, uid="work")
            >>> movement = work.create_child(12, 4, uid="movement")
            >>> _ = movement.flow_control.add(Jump(
            ...     Coordinate(8, "quarters"), [JumpDestination(repeat_count=1)], id="repeat"))
            >>> work.flow_control.elements, work.tree_flow_control.jumps
            ((), (Jump('repeat' @ 12 quarters, 1 destination),))
            >>> flow = work.get_flow()
            >>> flow.length
            Coordinate(Fraction(28, 1), quarters)
            >>> flow.unfold(6)
            [Coordinate(Fraction(6, 1), quarters), Coordinate(Fraction(14, 1), quarters)]
        """
        number_type = self._number_type
        elements: list[FlowControlElement] = []
        places: dict[str, Coordinate] = {}
        origins: dict[str, Coordinate] = {}
        for timeline, origin in self._subtree_starts(Fraction(0)):

            def here(coordinate: Coordinate, origin: Fraction = origin) -> Coordinate:
                return Coordinate(
                    origin + Fraction(coordinate.value),
                    self._unit,
                    number_type=number_type,
                )

            start = Coordinate(origin, self._unit, number_type=number_type)
            for element in timeline._flow_control.elements:
                moved = here(element.coordinate)
                elements.append(
                    element
                    if moved == element.coordinate
                    else replace(element, coordinate=moved)
                )
                origins[element.id] = start
            places.update(
                (place_id, here(place))
                for place_id, place in timeline._flow_places().items()
            )
        return FlowControlView._gathered(
            elements,
            unit=self._unit,
            number_type=number_type,
            places=places,
            origins=origins,
        )

    def _subtree_starts(self, start: Fraction) -> Iterator[tuple[Timeline, Fraction]]:
        """Yield this timeline and each descendant with its start on one axis.

        *start* is this timeline's start on that axis; a descendant's is its
        parent's plus its offset, summed exactly (a float offset as its
        exact binary value), as the format reads a child's position.
        """
        pending: list[tuple[Timeline, Fraction]] = [(self, start)]
        while pending:
            timeline, origin = pending.pop()
            yield timeline, origin
            pending.extend(
                (child, origin + Fraction(timeline._child_offsets[child_id].value))
                for child_id, child in timeline._children.items()
            )

    def _root_start(self) -> tuple[Timeline, Fraction]:
        """Return this timeline's root and this timeline's exact start on it."""
        root, start = self, Fraction(0)
        while root._parent is not None:
            start += Fraction(root._parent._child_offsets[root._id].value)
            root = root._parent
        return root, start

    def _jump_positions(self, start: Fraction) -> Iterator[tuple[Fraction, Jump, str]]:
        """Yield every Jump not rejected of this subtree at its exact position.

        Each comes with the ID of the timeline stating it; *start* is this
        timeline's start on the axis read (:meth:`_subtree_starts`).
        """
        for timeline, origin in self._subtree_starts(start):
            for jump in timeline._flow_control.jumps:
                if not jump.is_rejected:
                    yield origin + Fraction(jump.coordinate.value), jump, timeline._id

    def _refuse_repeated_jumps(
        self,
        arriving: Iterable[tuple[Fraction, Jump, str]],
        *,
        replaced: Collection[str] = (),
    ) -> None:
        """Refuse a Jump arriving at a position of the root's axis that is taken.

        One Jump lies at a position of the root's axis over the root's whole
        tree, as the format requires: the Jumps not rejected of this
        timeline's tree, but those *replaced* (by ID), and the arriving
        ones (each at its exact position on the root's axis, with the ID of
        the timeline stating it) must lie at distinct positions.

        Raises:
            ValueError: Naming the arriving Jump and the one lying there,
                each with its timeline, as the format's validator does.
        """
        coming = list(arriving)
        if not coming:
            return
        root, _ = self._root_start()
        taken = {
            position: (jump, holder)
            for position, jump, holder in root._jump_positions(Fraction(0))
            if jump.id not in replaced
        }
        for position, jump, holder in coming:
            if position in taken:
                other, other_holder = taken[position]
                raise ValueError(
                    f"jump {quote_id(jump.id)} is a second jump at "
                    f"{jump.coordinate} of timeline {quote_id(holder)}, after jump "
                    f"{quote_id(other.id)} of timeline {quote_id(other_holder)} at "
                    "the same position on their root's axis: several signs at one "
                    "place are destinations of one jump"
                )
            taken[position] = (jump, holder)

    def _refuse_flow_jumps(
        self, standing: Sequence[FlowControlElement], *, replaced: bool
    ) -> None:
        """Refuse the elements *standing* joining this timeline's flow control
        where one of their Jumps takes a position of the root's axis.

        *replaced* says whether they replace elements held under their IDs
        (a belief recorded) rather than join (an element added).

        Raises:
            ValueError: As :meth:`_refuse_repeated_jumps`.
        """
        jumps = [element for element in standing if isinstance(element, Jump)]
        if not jumps:
            return
        _, start = self._root_start()
        self._refuse_repeated_jumps(
            [
                (start + Fraction(jump.coordinate.value), jump, self._id)
                for jump in jumps
            ],
            replaced={jump.id for jump in jumps} if replaced else (),
        )

    # endregion

    # region Manifest Identity

    def _adopt_flow_control(self, registry: FlowControlRegistry) -> None:
        """Make *registry* this timeline's: its ids are checked against the
        manifest, its destinations may name the timeline's places, and its
        elements and places lie within the timeline's length."""
        self._flow_control = registry
        registry._admit = self._admit_flow_control
        registry._places = self._flow_places
        registry._length = self._flow_length
        registry._refuse_jumps = self._refuse_flow_jumps

    def _admit_flow_control(self, entries: Sequence[tuple[str, str]]) -> None:
        """Refuse flow-control elements whose id the manifest holds.

        Raises:
            ValueError: If an id is already taken.
        """
        owner = f" of timeline {quote_id(self._id)}"
        self._refuse_held(
            [(element_id, element + owner) for element_id, element in entries]
        )

    def _flow_length(self) -> Coordinate | None:
        """The length this timeline's flow control lies within, None when unknown."""
        return self._length

    def _flow_places(self) -> dict[str, Coordinate]:
        """The places a destination of this timeline's flow control may name
        beside a jump target: the timeline itself (its start), each of its
        Regions (its start) and each of its child timelines (its offset)."""
        places = {self._id: Coordinate(0, self._unit, number_type=self._number_type)}
        places.update(
            (region_id, express_scalar_as(region.start, self._number_type))
            for region_id, region in self._regions.items()
        )
        places.update(self._child_offsets)
        return places

    def _set_id(self, new_id: str) -> None:
        """Give this timeline a new id, renaming it under its parent.

        Every statement of the timeline's manifest naming the old id names
        the new one (:meth:`_rename_references`), and so does the timeline's
        metric map.
        """
        validate_id(new_id)
        old_id = self._id
        # Refused before the parent's children or rows change.
        family = self._registry._family
        family.refuse_rename(
            old_id,
            new_id,
            parent=self._parent._id if self._parent is not None else None,
        )
        if self._parent is not None and new_id != old_id:
            self._parent._rename_child(old_id, new_id)
        family.rename(old_id, new_id)
        self._id = new_id
        if self._metric_map is not None:
            self._metric_map = self._metric_map.model_copy(update={"timeline": new_id})
        self._rename_references(old_id, new_id)

    def _identity_entries(self) -> list[tuple[str, str]]:
        """Return ``(id, description)`` for this timeline and every element it
        holds itself (its children excluded), in the order timeline,
        conversion maps (each followed by the maps nested in it), regions,
        flow-control elements, FlowMaps, virtual timelines, its metric map
        followed by the readings, oscillators and tempo maps it holds."""
        owner = f"of timeline {quote_id(self._id)}"
        return [
            (self._id, f"timeline {quote_id(self._id)}"),
            *(
                entry
                for cmap in self._all_conversion_maps()
                for entry in cmap._identity_entries(f" {owner}")
            ),
            *(
                (element.id, f"{element._id_prefix} {quote_id(element.id)} {owner}")
                for element in (
                    *self._regions.values(),
                    *self._flow_control.elements,
                )
            ),
            *(
                (element.id, f"{kind} {quote_id(element.id)} {owner}")
                for kind, held in (
                    ("FlowMap", self._flow_maps),
                    ("virtual timeline", self._virtual_timelines),
                )
                for element in held.values()
            ),
            *(
                self._metric_map._identity_entries(f" {owner}")
                if self._metric_map is not None
                else ()
            ),
        ]

    def _tree_ids(self) -> dict[str, str]:
        """Map every id of this timeline's tree to its holder's description.

        The tree is the root timeline above this one and all its
        descendants, each with its maps, regions and flow-control elements.
        """
        root = self
        while root._parent is not None:
            root = root._parent
        return {
            element_id: description
            for timeline in (root, *(child for _, child in root._iter_descendants()))
            for element_id, description in timeline._identity_entries()
        }

    def _join_scope(self, container: _IdScope) -> None:
        """Record that this timeline joined *container*, a group or a bundle."""
        if not any(ref() is container for ref in self._scopes):
            self._scopes.append(weakref.ref(container))

    def _leave_scope(self, container: _IdScope) -> None:
        """Record that this timeline left *container*."""
        self._scopes = [
            ref for ref in self._scopes if ref() is not None and ref() is not container
        ]

    def _scope_containers(self) -> list[_IdScope]:
        """Return the live groups and bundles any timeline of this tree joined."""
        root = self
        while root._parent is not None:
            root = root._parent
        containers: list[_IdScope] = []
        for timeline in (root, *(child for _, child in root._iter_descendants())):
            for ref in timeline._scopes:
                container = ref()
                if container is not None and not any(
                    held is container for held in containers
                ):
                    containers.append(container)
        return containers

    def _manifest_ids(self) -> dict[str, str]:
        """Map every id of this timeline's manifest to its holder's description.

        The manifest is this timeline's tree and, while the tree is held by
        groups or bundles, every tree those hold, with each group's and
        bundle's id: an id is unique within it across all element kinds.
        """
        return _manifest_ids_of((self,))

    def _manifest_roots(self) -> list[Timeline]:
        """Return the root of every tree of this timeline's manifest, once each.

        The manifest is as for :meth:`_manifest_ids`: this timeline's tree,
        first, and every tree the groups and bundles holding it hold.
        """
        root = self._tree_root()
        roots = {id(root): root}
        for container in self._scope_containers():
            for root in container._member_roots():
                roots.setdefault(id(root), root)
        return list(roots.values())

    def _refuse_held(self, entries: Sequence[tuple[str, str]]) -> None:
        """Refuse elements joining this timeline's manifest whose id it holds.

        Every element joining the manifest is checked here: an element added
        to this timeline, a map with the maps nested in it, a child's whole
        subtree. An id the manifest holds, or one two joining elements hold,
        refuses the join, given or minted alike; nothing is renamed.

        Args:
            entries: ``(id, description)`` of each joining element.

        Raises:
            ValueError: If an id is already held, in the manifest or by
                another joining element. The caller changes nothing before.
        """
        _refuse_held_ids(entries, self._manifest_ids())

    def _refuse_held_element(self, element_id: str, element: str) -> None:
        """Refuse an element joining this timeline whose id the manifest holds.

        Raises:
            ValueError: If the id is already held.
        """
        self._refuse_held([(element_id, f"{element} of timeline {quote_id(self._id)}")])

    def _admit_map(self, cmap: ConversionMap[Any]) -> None:
        """Refuse *cmap* where an id of it or of a map nested in it is held.

        Raises:
            ValueError: If an id of the map's tree is already held in the
                manifest or in the tree, or the tree nests one map twice.
        """
        owner = f" of timeline {quote_id(self._id)}"
        cmap._unique_map_tree(owner)
        self._refuse_held(cmap._identity_entries(owner))

    def _subtree_entries(self) -> list[tuple[str, str]]:
        """Return the identity entries of this timeline and its descendants,
        in the order of :meth:`_identity_entries`, timeline by timeline from
        this one down."""
        return [
            entry
            for timeline in (self, *(t for _, t in self._iter_descendants()))
            for entry in timeline._identity_entries()
        ]

    # endregion

    # region References in statements

    def _statement_holder_name(self) -> str:
        """Return the timeline as a message names it."""
        return f"timeline {quote_id(self._id)}"

    def _rename_statement_references(self, renamed: Mapping[str, str | None]) -> None:
        """Rename the elements this timeline's statements and its regions' name,
        and those its flow control, FlowMaps and virtual timelines name."""
        super()._rename_statement_references(renamed)
        self._flow_control._rename_references(renamed)
        self._rename_flow_references(renamed)
        self._regions = {
            region_id: region._with_references_renamed(renamed)
            for region_id, region in self._regions.items()
        }

    def _take_prefixes(self, declared: Mapping[str, str]) -> None:
        """Keep the prefixes of *declared* that this timeline's statements and
        each of its regions' need beyond the catalogue's."""
        self._prefixes = needed_prefixes(self._statement_state, declared)
        self._regions = {
            region_id: (
                region._with_statement_state(
                    prefixes=needed_prefixes(region._statement_state, declared)
                )
                if region._statement_state
                else region
            )
            for region_id, region in self._regions.items()
        }

    def _tree_root(self) -> Timeline:
        """Return the root of this timeline's tree."""
        root = self
        while root._parent is not None:
            root = root._parent
        return root

    def _family_root(self) -> Timeline:
        """Return the timeline whose registry holds this timeline's events
        among its family's: the root of its tree."""
        return self._tree_root()

    def _family_registries(self) -> list[EventRegistry]:
        """Return the registries of the families of this root's manifest
        tree: the tree's own, then the family of each of its virtual
        timelines holding one, in the order the root holds them."""
        return [
            self._registry,
            *(
                self._virtual_members[virtual_id]._registry
                for virtual_id in self._virtual_timelines
                if virtual_id in self._virtual_members
            ),
        ]

    def _family_event_ids(self) -> pa.Table:
        """Return the event IDs of this root's tree and of each virtual
        timeline it holds, with the timeline holding each (columns ``id``
        and ``timeline_id``): every event its families hold
        (:meth:`_family_registries`)."""
        return EventRegistry.concat(*self._family_registries()).table.select(
            ["id", "timeline_id"]
        )

    def _refuse_family_event_ids(
        self, timeline_id: str, ids: pa.Array | pa.ChunkedArray
    ) -> None:
        """Refuse event IDs joining *timeline_id* that another family of this
        root holds.

        Event IDs are unique among a root timeline, its descendants and its
        virtual timelines, whose events are families of their own: a package
        holds each ID once. Each family refuses the IDs it holds itself; this
        refuses those held across them, on whichever side they join.

        Args:
            timeline_id: The timeline of this root's tree, or the virtual
                timeline of this root, the IDs join.
            ids: The IDs joining it, not yet held by its own family.

        Raises:
            ValueError: Naming the first ID held, its holder and
                *timeline_id*; nothing is added then.
        """
        if not self._virtual_members:
            return
        held = self._family_event_ids()
        hits = held.filter(pc.is_in(held.column("id"), value_set=ids))
        if not hits.num_rows:
            return
        event_id = str(hits.column("id")[0].as_py())
        holder = str(hits.column("timeline_id")[0].as_py())

        def named(held_by: str) -> str:
            kind = (
                "virtual timeline" if held_by in self._virtual_members else "timeline"
            )
            return f"{kind} {quote_id(held_by)}"

        raise ValueError(
            f"Event id {quote_id(event_id)} is already held by an event of "
            f"{named(holder)}, so it cannot join {named(timeline_id)}: event ids "
            "are unique among a root timeline, its descendants and its virtual "
            "timelines"
        )

    def _statement_holders(self) -> list[Any]:
        """Return everything holding statements in this timeline's manifest.

        The manifest is the timeline's tree and every tree the groups and
        bundles holding it hold (:meth:`_manifest_ids`): each timeline of
        those trees (each with its regions), the manifest each of their
        roots was read from as a whole, and what holds the statements of
        each group's and bundle's own manifest
        (``_IdScope._statements_holder``).
        """
        containers = self._scope_containers()
        root = self._tree_root()
        roots = {id(root): root}
        for container in containers:
            for member in container._scope_members():
                root = member._tree_root()
                roots.setdefault(id(root), root)
        return statement_holders(list(roots.values()), containers)

    def _rename_references(self, old_id: str, new_id: str) -> None:
        """Make every statement of this timeline's manifest naming *old_id*
        name *new_id*, the id the same element holds now."""
        if old_id == new_id:
            return
        for holder in self._statement_holders():
            holder._rename_statement_references({old_id: new_id})

    def _drop_references(self, ids: Iterable[str]) -> None:
        """Leave the elements of *ids* that left this timeline's manifest out
        of the statements of its tree.

        Each id of *ids* the manifest (:meth:`_manifest_ids`) no longer holds
        is dropped from the statements of the tree's timelines and regions
        and of the manifest its root was read from as a whole: a value
        naming it leaves its list, with its provenance entry, and a
        ``basis`` or ``stated_by`` item naming it leaves its list.
        """
        gone = set(ids).difference(self._manifest_ids())
        if not gone:
            return
        renamed: dict[str, str | None] = dict.fromkeys(gone)
        for holder in statement_holders([self._tree_root()], ()):
            holder._rename_statement_references(renamed)

    # endregion

    # region Authored Structure

    def add_measure_map(
        self, measure_map: MeasureMap, *, to_quarters: LinearMap | None = None
    ) -> Self:
        """Attach the timeline's single authored measure map.

        A measure map's positions are quarters. On a quarters axis the map is
        read as it is; on a ``whole_notes`` axis through the ``LinearMap``
        that multiplies by 4, unless *to_quarters* gives another; on a ticks
        axis through *to_quarters*, which says how many ticks a quarter
        holds. The timeline holds the map in a :class:`MeasureRecordMap`,
        chained after that ``LinearMap`` on an axis other than quarters,
        which its manifest writes among the conversion maps.

        Args:
            measure_map: Immutable measure structure to attach.
            to_quarters: The ``LinearMap`` from this timeline's unit to
                quarters, on an axis in whole notes or ticks.

        Returns:
            This timeline after attachment.

        Raises:
            ValueError: If the timeline already carries a measure map, its
                unit is none of quarters, whole notes and ticks, a ticks
                timeline is given no *to_quarters*, or *to_quarters* is given
                on a quarters axis or does not lead from this unit to
                quarters.
        """
        if self._measure_record_map is not None:
            raise ValueError(f"Timeline {self._id!r} already has a measure map")
        record = MeasureRecordMap(measure_map)
        if self._unit is TimeUnit.quarters:
            if to_quarters is not None:
                raise ValueError(
                    f"Timeline {self._id!r} is on the quarter-note axis: its measure "
                    "map needs no LinearMap to quarters"
                )
            self._set_measure_record_map(record)
            return self
        if to_quarters is None and self._unit is TimeUnit.whole_notes:
            to_quarters = LinearMap(
                scalar=4,
                source_unit=TimeUnit.whole_notes,
                target_unit=TimeUnit.quarters,
            )
        if self._unit not in (TimeUnit.whole_notes, TimeUnit.ticks):
            raise ValueError(
                f"Timeline unit {self._unit.value!r} does not reach the quarter notes "
                "a measure map is anchored on: give it a quarters, whole_notes or "
                "ticks timeline"
            )
        if to_quarters is None:
            raise ValueError(
                f"Timeline {self._id!r} is in ticks: give the LinearMap from ticks to "
                "quarters (to_quarters=) its measure map is read through"
            )
        self._set_measure_record_map(ChainMap([to_quarters, record]))
        return self

    def _set_measure_record_map(self, cmap: ConversionMap[Any]) -> None:
        """Hold *cmap* as the map reading this timeline's measure map.

        Raises:
            ValueError: If *cmap* is neither a ``MeasureRecordMap`` on a
                quarters axis nor a ``ChainMap`` of a ``LinearMap`` from this
                timeline's unit to quarters and a ``MeasureRecordMap``, or its
                given id is already held in the manifest.
        """
        if not _is_record_map_on(cmap, self._unit):
            raise ValueError(
                f"Timeline {self._id!r} reads a measure map through a "
                "MeasureRecordMap on quarters, or a ChainMap of a LinearMap from "
                f"{self._unit.value!r} to quarters and a MeasureRecordMap"
            )
        self._admit_map(cmap)
        self._measure_record_map = cmap

    def _from_quarters(self, value: CoordinateValue) -> CoordinateValue:
        """Return a position of the measure map, in quarters, on this axis."""
        record = self._measure_record_map
        if not isinstance(record, ChainMap):
            return value
        to_quarters = record.maps[0]
        # _set_measure_record_map admits only a LinearMap or ScalarMap here.
        assert isinstance(to_quarters, (LinearMap, ScalarMap))
        offset = getattr(to_quarters, "offset", 0)
        return (Fraction(value) - offset) / Fraction(to_quarters.scalar)

    def _all_conversion_maps(self) -> list[ConversionMap[Any]]:
        """Every conversion map this timeline holds, its measure map's included."""
        maps = list(self._conversion_maps.values())
        if self._measure_record_map is not None:
            maps.append(self._measure_record_map)
        return maps

    def add_metric_map(self, metric_map: MetricMap) -> Self:
        """Attach the timeline's one metric map.

        Args:
            metric_map: A metric map naming this timeline (its ``timeline``
                this timeline's ID), in this timeline's unit and number type.

        Returns:
            This timeline after attachment.

        Raises:
            ValueError: If the timeline already carries a metric map, the map
                names another timeline or lies on another unit or number
                type, or an ID of the map or of an element it holds is
                already held in the timeline's manifest.
        """
        if self._metric_map is not None:
            raise ValueError(
                f"timeline {quote_id(self._id)} already has metric map "
                f"{quote_id(self._metric_map.id)}: a timeline has one metric map"
            )
        if metric_map.timeline != self._id:
            raise ValueError(
                f"metric map {quote_id(metric_map.id)} names timeline "
                f"{quote_id(metric_map.timeline)}, not timeline {quote_id(self._id)}"
            )
        if (metric_map.unit, metric_map.number_type) != (
            self._unit,
            self._number_type,
        ):
            raise ValueError(
                f"metric map {quote_id(metric_map.id)} lies on an axis in "
                f"{metric_map.unit.value} ({metric_map.number_type.name}), but timeline "
                f"{quote_id(self._id)} is in {self._unit.value} "
                f"({self._number_type.name})"
            )
        self._refuse_held(
            metric_map._identity_entries(f" of timeline {quote_id(self._id)}")
        )
        self._metric_map = metric_map
        return self

    # endregion

    # region Coordinate Factory

    def _make_coordinate(self, value: CoordinateValue | Coordinate) -> Coordinate:
        """Create a Coordinate in this timeline's unit.

        Args:
            value: The coordinate value or an existing Coordinate.

        Returns:
            A Coordinate with this timeline's unit.

        Raises:
            ValueError: If value is a Coordinate with different unit.
        """
        if isinstance(value, Coordinate):
            if value.unit != self._unit:
                raise ValueError(
                    f"Coordinate unit mismatch: got '{value.unit}', "
                    f"expected '{self._unit}'"
                )
            return value
        return Coordinate(value, self._unit, number_type=self._number_type)

    def _make_length(
        self, value: CoordinateValue | Coordinate | None
    ) -> Coordinate | None:
        """Create a length on this axis; ``None`` (unknown) passes through.

        Raises:
            ValueError: If the length is negative.
        """
        if value is None:
            return None
        return _refuse_negative_length(self._make_coordinate(value), self._id)

    def _require_length(self, operation: str) -> Coordinate:
        """Return the length, raising when an operation needs an unknown one.

        Args:
            operation: What needs the end, as a verb phrase for the message.

        Raises:
            UnknownLengthError: If the length is unknown.
        """
        if self._length is None:
            raise UnknownLengthError(self._id, operation)
        return self._length

    def make_coordinate(self, value: CoordinateValue) -> Coordinate:
        """Create a Coordinate in this timeline's unit.

        Public API for creating coordinates compatible with this timeline.

        Args:
            value: The numeric value for the coordinate.

        Returns:
            A Coordinate with this timeline's unit.
        """
        return Coordinate(value, self._unit)

    # endregion

    # region Lock Management

    def lock(self) -> None:
        """Lock this timeline so that it can no longer expand.

        The timeline enters the state ``locked=True`` gives at construction:
        content and children must fit its length, and appending refuses. A
        root that grows by appending, such as a segment line, is locked this
        way once built. Locking a locked timeline changes nothing. A lock
        cannot be lifted. A segment of a segment line is never locked: its
        line's lock governs it.

        Raises:
            ValueError: If this timeline is a segment that is no segment line
                itself.

        Examples:
            >>> from timetoalign.timelines import (
            ...     ContinuousLogicalTimeline,
            ...     SegmentLine,
            ... )
            >>> line = SegmentLine[ContinuousLogicalTimeline](length=0, unit="quarters")
            >>> line.append_segment(ContinuousLogicalTimeline(length=4, unit="quarters"))
            >>> line.append_segment(ContinuousLogicalTimeline(length=2, unit="quarters"))
            >>> line.is_locked
            False
            >>> line.lock()
            >>> line.is_locked
            True
        """
        if self._parent is not None:
            self._parent._refuse_segment_lock(self)
        self._locked = True

    def _check_not_locked(self, operation: str) -> None:
        """Raise RuntimeError if timeline is locked.

        Args:
            operation: Description of the attempted operation.

        Raises:
            RuntimeError: If timeline is locked.
        """
        if self._locked:
            raise RuntimeError(
                f"Cannot {operation} on locked timeline '{self._id}': "
                "its length is fixed."
            )

    # endregion

    # region Event Management

    @staticmethod
    def _coord_to_value(value: Any) -> Any:
        """Return a coordinate value without discarding an exact ratio."""
        if isinstance(value, dict):
            if (
                value.get("numerator") is not None
                and value.get("denominator") is not None
            ):
                return struct_to_rational(value)
            return value["value"]
        return value

    # endregion

    # region Content Inspection

    def summary(self) -> dict[str, Any]:
        """Get a summary of the timeline.

        Returns:
            Dict with timeline information.
        """
        return {
            "id": self._id,
            "class": self.class_name,
            "unit": str(self._unit),
            "number_type": str(self._number_type),
            "domain": str(self.domain),
            "length": None if self._length is None else self._length.value,
            "is_locked": self._locked,
            "n_events": self.n_events,
            "n_children": self.n_children,
            "event_summary": self._events.summary(),
        }

    def _segment_line_structure_error(self) -> str | None:
        """Return the first exact contiguity error, if any.

        Contiguity is checked between known values: a child of unknown length
        ends at its successor's offset, and the last child's end is compared
        with the timeline's length only when both are known.
        """
        if not self._children:
            return f"Timeline '{self._id}' has no children"

        ordered = sorted(
            self._children.items(),
            key=lambda item: self._child_offsets[item[0]].value,
        )
        expected: CoordinateValue | None = 0
        previous_id: str | None = None
        for child_id, child in ordered:
            actual = self._child_offsets[child_id].value
            if expected is not None and actual != expected:
                expected_display = _format_coordinate_value(float(expected))
                actual_display = _format_coordinate_value(float(actual))
                if previous_id is None:
                    return (
                        f"Timeline start and child '{child_id}' are not contiguous: "
                        f"expected offset {expected_display}, got {actual_display}"
                    )
                return (
                    f"Children '{previous_id}' and '{child_id}' are not contiguous: "
                    f"expected offset {expected_display}, got {actual_display}"
                )
            expected = None if child.length is None else actual + child.length.value
            previous_id = child_id

        if expected is None or self._length is None:
            return None
        if expected != self._length.value:
            return (
                f"Child '{previous_id}' and timeline end are not contiguous: "
                f"expected offset {_format_coordinate_value(float(expected))}, "
                f"got {_format_coordinate_value(float(self._length.value))}"
            )
        return None

    def as_segment_line(self) -> "Timeline":
        """Cast a structurally contiguous hierarchy to a parameterized line.

        The line is a copy holding copies of the children, so a change to it
        never reaches this tree; everything else is carried over as by
        :meth:`to_typed`.
        """
        from .types import SegmentLine, SegmentLineMixin

        if isinstance(self, SegmentLineMixin):
            return self

        structure_error = self._segment_line_structure_error()
        if structure_error is not None:
            raise ValueError(structure_error)

        ordered = sorted(
            self._children.items(),
            key=lambda item: self._child_offsets[item[0]].value,
        )
        child_class = ordered[0][1]._segment_class()
        for _, child in ordered[1:]:
            if child._segment_class() is not child_class:
                raise TypeError(
                    "Cannot cast timeline with heterogeneous child classes: "
                    f"expected {child_class.__name__}, plain or a segment line "
                    f"of it, got {type(child).__name__}"
                )

        return self._recast(
            SegmentLine[child_class],
            [(child_id, child._copy_tree()) for child_id, child in ordered],
        )

    # endregion

    # region Serialization

    def to_dict(
        self,
        *,
        minimal: bool = True,
        events: bool = False,
        external_references: bool = False,
    ) -> dict[str, Any]:
        """Write a TimeToShare manifest holding this timeline as its one root.

        The timeline object is the timeline's structure: its axis, children,
        conversion maps, regions and flow control, and its statements and
        provenance (see :mod:`~timetoalign.timelines.statements`). Its measure map is a
        ``MeasureRecordMap`` among the conversion maps (chained after a
        ``LinearMap`` to quarters on an axis in whole notes or ticks) naming
        an entry of the manifest's ``measure_maps``, which also holds every
        measure map a measure view names; equal measure maps share one entry.
        The metric map is written at the manifest's top level, in
        ``metric_maps``. Every
        conversion map is written as one of the format's map types (see
        :meth:`ConversionMap.to_dict <timetoalign.maps.ConversionMap.to_dict>`).
        The library's class is not written: the unit decides it. A value on
        the timeline's own axis — ``length``, a child's ``offset``, region
        ``start``/``end``, a flow-control element's ``coordinate`` — is
        written bare, represented as the axis's number type selects (``8``,
        ``8.0``, ``[8, 1]``); a ``length`` of None is written ``null``.
        ``"events"`` and ``"external_references"`` are written only on
        request. The FlowMaps naming the timeline and the virtual timelines
        that come from its tree are written at the manifest's top level
        (``flow_maps``, ``virtual_timelines``), and so is the metric map of
        every timeline of the tree (``metric_maps``), each list sorted by id
        and left out when empty.

        By default every key at its default value is left out, except
        ``length`` (the minimal form); with ``minimal=False`` every optional
        key is written, its default value included (the complete form). Keys
        the library does not know, kept when the timeline was read, are
        written back. A timeline read from a manifest as a whole writes that
        manifest's ``id``, ``name``, ``meta``, statements, ``graphical``
        and unknown keys back around it. :meth:`to_file` writes the
        manifest as a file. Every manifest carries its inline JSON-LD
        ``@context``: the format's terms and the prefixes its statements use.

        The manifest is written whole and valid wherever the timeline
        belongs: a value naming a timeline or region this manifest leaves
        out (another timeline of the bundle) is left out with its
        provenance.

        Collections are written in one canonical order, independent of the
        order in which their content was added, so equal timelines give equal
        text: ``children`` by offset, then id; ``conversion_maps`` by id;
        ``regions`` by start, then end, then id; ``flow_control`` (every element in
        one array, see
        :meth:`FlowControlRegistry.to_dict
        <timetoalign.timelines.flowcontrol.FlowControlRegistry.to_dict>`) by
        coordinate, then id; ``measure_maps`` by id. Values compare exactly and ids by
        Unicode code point. The timeline's own storage is not reordered, and
        :meth:`from_dict` accepts any order.

        Args:
            minimal: If False, write every optional key, its default value
                included.
            events: If True, write an ``"events"`` key on every timeline
                object holding its event rows.
            external_references: If True, write an ``"external_references"``
                key on every timeline object holding the reference table as
                a list of row dicts (``access_points`` as a nested list of
                ``{"uri": ..., "kind": ...}`` dicts), even when it is empty.

        Returns:
            A JSON-serializable manifest ``{"timetoshare": "0.2.0", ...,
            "timelines": [timeline]}``, every ID written ``#`` followed by
            the ID, as a manifest file writes it.

        Raises:
            ValueError: If a conversion map has no TimeToShare form or
                cannot be written losslessly, a measure map's given id is
                held by another measure map or by a timeline, group or the
                manifest, two timelines or regions use one prefix for two
                namespaces, or
                the statements written break a rule of the format, in
                TimeToShare's words (``#/timelines/0/statements/dcterms:source/0/id:
                '#ghost' names no element of this manifest``).

        Examples:
            >>> from timetoshare import FORMAT_CONTEXT
            >>> from timetoalign.timelines import ContinuousLogicalTimeline
            >>> score = ContinuousLogicalTimeline(length=8, uid="piece")
            >>> score.to_dict() == {
            ...     "@context": dict(FORMAT_CONTEXT),
            ...     "timetoshare": "0.2.0",
            ...     "timelines": [{"id": "#piece", "unit": "quarters", "length": [8, 1]}],
            ... }
            True
        """
        manifest = self._manifest if self._manifest is not None else Manifest()
        return manifest.write(
            [self],
            minimal=minimal,
            events=events,
            external_references=external_references,
        )

    def _to_timeline_object(
        self,
        *,
        events: bool,
        external_references: bool,
        offset: Coordinate | None,
        entries: MeasureMapEntries,
    ) -> dict[str, Any]:
        """Write the timeline object, the timeline's own JSON object, in the complete form.

        The manifest's writer puts the manifest in the form asked for.

        Args:
            events: Write the event rows.
            external_references: Write the external reference table.
            offset: The ``offset`` to write (a child's placement on its
                parent, a root's origin), or None to write none.
            entries: The measure maps of the manifest written, whose ids
                the measure views name.
        """
        children = [
            child._to_timeline_object(
                events=events,
                external_references=external_references,
                offset=self._child_offsets[child_id],
                entries=entries,
            )
            for child_id, child in sorted(
                self._children.items(),
                key=lambda item: (self._child_offsets[item[0]].value, item[0]),
            )
        ]
        entries.own = self.measure_map
        conversion_maps = [
            cmap._to_manifest(minimal=False, entries=entries)
            for cmap in sorted(self._all_conversion_maps(), key=lambda cmap: cmap.id)
        ]
        flow_control = self._flow_control.to_dict(minimal=False)
        fields: dict[str, Any] = {
            "id": self._id,
            "name": self._name,
            "unit": str(self._unit),
            "number_type": str(self._number_type),
        }
        if offset is not None:
            fields["offset"] = axis_value_to_json(offset)
        fields.update(
            {
                "length": (
                    None if self.length is None else axis_value_to_json(self.length)
                ),
                "locked": self._locked,
                "is_segment_line": self._is_segment_line_instance(),
                "meta": copy.deepcopy(self._meta),
                "children": children,
                "conversion_maps": conversion_maps,
                "regions": [
                    replace(
                        region,
                        start=express_scalar_as(region.start, self._number_type),
                        end=express_scalar_as(region.end, self._number_type),
                    ).to_dict(minimal=False)
                    for region in sorted(
                        self._regions.values(),
                        key=lambda region: (
                            region.start.value,
                            region.end.value,
                            region.id,
                        ),
                    )
                ],
                "flow_control": flow_control,
                **copy.deepcopy(self._statement_state),
            }
        )
        if events:
            fields["events"] = self._event_rows_to_json()
        if external_references:
            fields["external_references"] = self._external_references.to_pylist()
        return self._dict_form(fields, minimal=False)

    def _event_rows_to_json(self) -> list[dict[str, Any]]:
        """Return the event rows with their numbers as JSON numbers.

        Each coordinate is written in the timeline's number type through
        ``number_to_json``, and so is every number of a Box's shape: the
        shape's dict form (:meth:`~timetoalign.core.Shape.to_dict`), never
        the cells memory holds.
        """
        event_rows: list[dict[str, Any]] = []
        for stored_event in self._events:
            event = dict(stored_event)
            for coord_col in ("instant", "start", "end", "duration"):
                value = event.get(coord_col)
                if value is None or not isinstance(value, dict):
                    continue
                if self.number_type == NumberType.float:
                    event[coord_col] = number_to_json(value["value"])
                elif self.number_type == NumberType.int:
                    event[coord_col] = number_to_json(int(struct_to_rational(value)))
                else:
                    event[coord_col] = number_to_json(struct_to_rational(value))
            for key, field_class in SHAPE_FIELDS.items():
                if event.get(key) is not None:
                    shape_class = field_class.paired_scalar()
                    event[key] = shape_class.from_row(
                        event[key], unit=self._unit, number_type=self._number_type
                    ).to_dict()
            event_rows.append(event)
        return event_rows

    def _event_rows_from_json(
        self, rows: list[dict[str, Any]], children: Collection[str] = ()
    ) -> list[dict[str, Any]]:
        """The event rows of a manifest with their numbers read.

        The inverse of :meth:`_event_rows_to_json`: each coordinate is read
        by the timeline's number type (``number_from_json``), and a Box's
        shape from its dict form (:meth:`~timetoalign.core.Shape.from_dict`),
        the one form a manifest writes. A child's Segment row (its ``id``
        one of *children*, the IDs of the timeline's children) is left out:
        the children recreate it. Every other Segment row is an event.

        Raises:
            ValueError: If a Box's shape is not the dict form of the
                column's shape on the timeline's axis, naming the Box, the
                column and the timeline.
        """
        events = []
        for row in rows:
            if row.get("event_type") == SEGMENT_KIND and row.get("id") in children:
                continue
            event = dict(row)
            for coord_col in ("instant", "start", "end", "duration"):
                if event.get(coord_col) is not None:
                    event[coord_col] = number_from_json(event[coord_col])
            if event.get("event_type") == BOX_EVENT_TYPE:
                for key, field_class in SHAPE_FIELDS.items():
                    if event.get(key) is None:
                        continue
                    shape_class = field_class.paired_scalar()
                    try:
                        event[key] = shape_class.from_dict(
                            event[key], unit=self._unit, number_type=self._number_type
                        )
                    except (TypeError, ValueError) as error:
                        raise ValueError(
                            f"{_named(event.get('id'))} of timeline {quote_id(self._id)}: its {key} is "
                            f"not the dict form of a {shape_class.__name__} in "
                            f"{self._unit} as {self._number_type} ({error})"
                        ) from error
            events.append(event)
        return events

    @classmethod
    def from_dict(
        cls,
        data: dict[str, Any],
        *,
        timeline_id: str | None = None,
        name: str | None = None,
    ) -> Timeline:
        """Read a timeline from a TimeToShare manifest.

        Without *timeline_id* and *name*, a manifest holding one root
        timeline and no group is read as a whole: its root is returned, and
        the manifest's own keys are kept so that :meth:`to_dict` writes the
        manifest back. An argument naming a timeline of the manifest, root
        or descendant, selects it; given both, they must name the same
        timeline. Only arguments naming no timeline override the root's id
        and name, and only in a manifest of one root and no group; the new
        id must not be held by any element of the manifest, and the
        statements naming the root name it by its new id.

        A timeline selected leaves the rest of the manifest behind: a value
        of a statement of its tree naming a timeline or region of the rest
        is dropped, with its provenance.

        The class comes from the unit (each unit belongs to exactly one
        class) and ``is_segment_line``. Every optional key may be left out
        and reads as its default; a ``number_type`` left out is the unit's
        own (``int`` for ticks, samples, frames and pixels, ``fraction`` for
        quarters and whole_notes, ``float`` otherwise). A value on the
        timeline's own axis is read as its number type decides, whatever its
        lexical form (``2.0`` on an ``int`` axis is 2, ``[1, 8.0]`` on a
        ``fraction`` axis is 1/8); a ``length`` of ``null`` reads as None. A root's ``offset`` is kept
        as :attr:`root_offset`. Keys the library does not know are kept on
        the object read from the JSON object they were found in, and written
        back.

        Args:
            data: A TimeToShare manifest.
            timeline_id: The id to select, or, when no timeline has it and
                the manifest holds one root and no group, the id the root
                takes.
            name: The name to select, or, when no timeline has it and the
                manifest holds one root and no group, the name the root
                takes.

        Returns:
            The timeline read.

        Raises:
            ValueError: If *data* is no TimeToShare manifest of version
                0.2.0, is malformed, holds a value represented otherwise than
                its axis selects, if the selection matches no timeline or
                several, or if the id the root would take is already held in
                the manifest; the message names the problem, or the
                manifest's timelines.

        Examples:
            >>> from timetoalign.timelines import Timeline
            >>> piece = Timeline.from_dict(
            ...     {
            ...         "timetoshare": "0.2.0",
            ...         "timelines": [{"id": "#piece", "unit": "quarters", "length": [32, 1]}],
            ...     }
            ... )
            >>> type(piece).__name__, piece.length
            ('ContinuousLogicalTimeline', Coordinate(Fraction(32, 1), quarters))
        """
        manifest, content = Manifest.read(data)
        whole = len(content.roots) == 1 and not content.groups
        timelines = list(content.timelines.values())
        if timeline_id is None and name is None:
            if not whole:
                raise ValueError(
                    "the manifest holds several timelines or groups: give timeline_id or "
                    f"name to select one; its timelines: {listed(content.candidates())}"
                )
            timeline = content.roots[0]
        elif whole and not matches_any(timelines, id=timeline_id, name=name):
            timeline = content.roots[0]
            if timeline_id is not None:
                _refuse_held_ids(
                    [(timeline_id, f"root timeline {quote_id(timeline.id)}")],
                    content.ids,
                )
                # The manifest's statements name the root by its new id too.
                timeline._manifest = manifest
                timeline._set_id(timeline_id)
            if name is not None:
                timeline._name = name
        else:
            timeline = select(
                timelines,
                id=timeline_id,
                name=name,
                what="timeline",
                names=content.candidates(),
            )
        if whole and timeline is content.roots[0]:
            timeline._manifest = manifest
        else:
            # The rest of the manifest is left out: no statement names it.
            timeline._drop_references(content.ids)
        if not isinstance(timeline, cls):
            raise ValueError(
                f"timeline {timeline.id!r} of the manifest is a {type(timeline).__name__}, "
                f"not a {cls.__name__}"
            )
        return timeline

    @classmethod
    def _from_timeline_object(
        cls,
        data: dict[str, Any],
        *,
        is_root: bool = True,
        measure_maps: Mapping[str, MeasureMap] = MappingProxyType({}),
    ) -> Timeline:
        """Rebuild a timeline from its timeline object.

        A ``MeasureRecordMap`` among its conversion maps, or a ``ChainMap``
        of a ``LinearMap`` from the timeline's unit to quarters and a
        ``MeasureRecordMap``, holds the timeline's measure map; the library
        keeps one measure map per timeline.

        Args:
            data: The timeline object.
            is_root: Whether the timeline is a root: a root reads its
                ``offset`` as :attr:`root_offset`, a child's ``offset`` is
                read by its parent.
            measure_maps: The manifest's measure maps by id, which its
                measure views name.

        Raises:
            ValueError: If the object breaks a rule of the library alone:
                more than one map reading a measure map as the timeline's, a
                negative child offset, or an element the library cannot read
                (see the element readers).
        """
        from .types import SegmentLine, get_timeline_class

        # The manifest holding *data* was admitted by the format's validator
        # (``Manifest.read``): its shape, its numbers and their containment
        # are the format's and are not checked again here.
        timeline_id = data["id"]
        what = f"timeline {timeline_id!r}"
        unit = TimeUnit(data["unit"])
        number_type = (
            NumberType[data["number_type"]]
            if "number_type" in data
            else unit.default_number_type
        )
        is_segment_line = data.get("is_segment_line", False)
        locked = data.get("locked", False)
        length = (
            None
            if data["length"] is None
            else axis_value_from_json(
                data["length"],
                key="length",
                owner=timeline_id,
                unit=unit,
                number_type=number_type,
            )
        )

        placed: list[tuple[Coordinate, Timeline]] = []
        for child_data in data.get("children", []):
            child = Timeline._from_timeline_object(
                child_data, is_root=False, measure_maps=measure_maps
            )
            offset = axis_value_from_json(
                child_data["offset"],
                key="offset",
                owner=child.id,
                unit=unit,
                number_type=number_type,
            )
            placed.append((offset, child))

        timeline_class = get_timeline_class(
            unit.domain.value, discrete=unit.is_discrete
        )
        if is_segment_line:
            # The format gives every segment its line's unit, so every
            # segment, a segment line or not, is of the class of that unit.
            timeline_class = SegmentLine[timeline_class]

        timeline = timeline_class(
            length=timeline_class._from_dict_initial_length(length),
            unit=unit,
            number_type=number_type,
            uid=timeline_id,
            name=data.get("name"),
            locked=False,
            meta=copy.deepcopy(data.get("meta", {})),
        )

        # Event numbers arrive as JSON numbers, a Box's shape as its dict
        # form; every Box is checked as add_events checks it.
        stated = timeline._add_stated_events(
            timeline._event_rows_from_json(
                data.get("events", []), children={child.id for _, child in placed}
            )
        )
        # Validation is skipped: references may legitimately come without events.
        references = data.get("external_references")
        if references:
            timeline.add_external_references(references, validate=False)

        # A segment line's segments in offset order, so that they append
        # contiguously whatever order the object lists them in.
        if is_segment_line:
            placed.sort(key=lambda item: item[0].value)
        for offset, child in placed:
            timeline._embed_child(child, offset, locked=timeline._kept_lock(child))

        records = []
        for map_data in data.get("conversion_maps", []):
            cmap = ConversionMap.from_dict(map_data, measure_maps=measure_maps)
            if _is_record_map_on(cmap, unit):
                records.append(cmap)
            else:
                timeline.add_conversion_map(cmap)
        if len(records) > 1:
            raise ValueError(
                f"{what} holds {len(records)} MeasureRecordMaps "
                f"{[record.id for record in records]}: the library keeps one measure "
                "map per timeline"
            )
        if records:
            timeline._set_measure_record_map(records[0])
        for region_data in data.get("regions", []):
            timeline.add_region(
                Region.from_dict(region_data, unit=unit, number_type=number_type)
            )
        timeline.flow_control._absorb(
            FlowControlRegistry.from_dict(
                data.get("flow_control", []),
                unit=unit,
                number_type=number_type,
                places=timeline._flow_places(),
            )
        )

        timeline._finalize_from_dict(length)
        timeline._locked = locked
        if stated is not None:
            # The rows stated are held within the length as add_events
            # holds rows: an unlocked timeline grows, a locked one refuses.
            timeline._fit_length(stated)
        if is_root and "offset" in data:
            timeline._root_offset = axis_value_from_json(
                data["offset"],
                key="offset",
                owner=timeline_id,
                unit=unit,
                number_type=number_type,
            )
        timeline._statement_state = read_statement_state(data)
        timeline._keep_unknown_keys(data)
        return timeline

    def _typed_class(self) -> type["Timeline"]:
        """Return the canonical concrete class for this timeline."""
        from .types import get_timeline_class

        return get_timeline_class(self.domain.value, discrete=self._unit.is_discrete)

    def _segment_class(self) -> type["Timeline"]:
        """Return the class this timeline counts as when it is a segment.

        A plain timeline counts as its own class; a segment line as the class
        of its segments, so that segments of either kind share one class.
        """
        return type(self)

    def to_typed(self) -> "Timeline":
        """Return this timeline re-instantiated as the appropriate typed subclass.

        Uses the timeline's unit and number type to determine the correct
        concrete subclass (e.g., ``ContinuousPhysicalTimeline`` for seconds/float).
        If the timeline is already an instance of the correct subclass, returns
        ``self`` unchanged.

        This is useful after deserialization (e.g., ``Timeline.from_dict()``) or
        when working with generic ``Timeline`` instances that should carry
        domain-specific type information.

        Events, external references, conversion maps, regions, FlowMaps, virtual timelines,
        metadata, the root offset and the keys the timeline was read
        with are preserved. Children are recursively re-typed copies, so a change to
        the result never reaches the source tree.

        Returns:
            A Timeline instance of the appropriate typed subclass, or ``self``
            if it is already the correct type.

        Examples:
            >>> tl = Timeline(length=10.0, unit=TimeUnit.seconds)
            >>> typed = tl.to_typed()
            >>> type(typed).__name__
            'ContinuousPhysicalTimeline'
            >>> typed.is_continuous
            True

            >>> # Already typed -- returns self
            >>> cpt = ContinuousPhysicalTimeline(length=10.0)
            >>> cpt.to_typed() is cpt
            True
        """
        if self._is_typed_tree():
            return self
        return self._typed_copy()

    def _is_typed_tree(self) -> bool:
        """Whether this timeline and every descendant are of their typed class."""
        return type(self) is self._typed_class() and all(
            child._is_typed_tree() for child in self._children.values()
        )

    def _typed_copy(self) -> "Timeline":
        """Copy this tree, each timeline re-instantiated as its typed class."""
        return self._recast(
            self._typed_class(),
            [
                (child_id, child._typed_copy())
                for child_id, child in self._children.items()
            ],
        )

    def _copy_tree(self) -> "Timeline":
        """Copy this timeline and its descendants, sharing no timeline with them."""
        return self._recast(
            type(self),
            [
                (child_id, child._copy_tree())
                for child_id, child in self._children.items()
            ],
        )

    def _recast(
        self,
        target_class: type["Timeline"],
        children: list[tuple[str, "Timeline"]],
    ) -> "Timeline":
        """Copy this timeline as a *target_class*, embedding *children* instead of its own.

        Everything the timeline holds is carried over: events, external
        references, conversion maps, regions, FlowMaps, virtual timelines
        with their events, measure map, metric
        map, a copy of its flow control, its length and lock, its root
        offset, the keys it was read with, a copy of its statements and
        prefixes and a copy of the manifest it was read from.
        Each entry of *children* pairs a child's id with the timeline to embed
        in its place, at its offset and with its lock state; the caller passes
        copies, so that a change to the result never reaches this tree.

        Args:
            target_class: The class of the copy.
            children: ``(child id, timeline to embed)`` pairs, a segment
                line's in offset order.

        Returns:
            The copy, without a parent.
        """
        from .types import SegmentLineMixin

        is_line = issubclass(target_class, SegmentLineMixin)
        copied = target_class(
            length=0 if is_line else self._length,
            unit=self._unit,
            number_type=self._number_type,
            uid=self._id,
            name=self._name,
            locked=False,
            meta=dict(self._meta) if self._meta else None,
        )
        # A child's own Segment row (its id the child's) is recreated by
        # embedding the child; a Segment row of any other id is an event.
        events = [
            dict(event)
            for event in self._events
            if event.get("event_type") != SEGMENT_KIND
            or event.get("id") not in self._children
        ]
        if events:
            copied._add_events_unchecked(events)
        # Arrow tables are immutable, so the table object can be shared.
        copied._external_references = self._external_references
        for child_id, child in children:
            copied._embed_child(
                child,
                self._child_offsets[child_id],
                allow_expansion=is_line,
                locked=copied._kept_lock(child),
            )
        for cmap in self._conversion_maps.values():
            copied.add_conversion_map(cmap)
        copied._regions.update(self._regions)
        copied._flow_maps.update(self._flow_maps)
        copied._virtual_timelines.update(self._virtual_timelines)
        for virtual_id, member in self._virtual_members.items():
            if virtual_id in self._virtual_timelines:
                member._copy_events_to(copied)
        copied._measure_record_map = self._measure_record_map
        copied._metric_map = self._metric_map
        copied._adopt_flow_control(self._flow_control.copy())
        copied._length = self._length
        copied._locked = self._locked
        copied._root_offset = self._root_offset
        copied._unknown_keys = copy.deepcopy(dict(self._unknown_keys))
        copied._statement_state = copy.deepcopy(self._statement_state)
        copied._prefixes = dict(self._prefixes)
        # A copy of the envelope, so that renaming what the copy's
        # statements name never reaches the source's.
        copied._manifest = copy.copy(self._manifest)
        return copied

    # endregion

    # region Display

    def diagram(
        self,
        width: int = 70,
        show_children: bool = True,
        max_children: int = 6,
        unicode: bool = True,
        show: set[str] | None = None,
        depth: bool | int = True,
    ) -> "Diagram":
        """Generate ASCII diagram for this timeline.

        Args:
            width: Total width of the diagram in characters.
            show_children: Whether to show child timelines (one per row).
            max_children: Maximum children to show before truncating.
            unicode: Use Unicode characters (True) or ASCII fallback (False).
            show: Optional set controlling which elements appear. Supported
                values: ``"children"``, ``"regions"``, and ``"cmaps"``
                (attached conversion maps). When ``None``, behaviour is
                exactly as before.
            depth: Child levels to render. ``True`` renders all levels,
                ``False`` renders direct children only, and a non-negative
                integer renders at most that many levels below this timeline.
                In particular, ``0`` renders no child rows.

        Returns:
            Diagram object (displays as ASCII in terminal, rich HTML in Jupyter).

        Raises:
            ValueError: If ``depth`` is a negative integer.

        Examples:
            >>> print(timeline.diagram())
            DiscreteGraphicalTimeline[dgt_1:1] (11 events, 5 children)
            0 ∶∶∶∶∶∶∶∶∶∶∶∶∶∶∶∶∶∶∶∶∶∶∶∶∶∶∶∶∶∶∶∶∶∶∶∶∶∶∶∶∶∶∶∶∶∶ 4835 pixels
              ├─ system_1     0   ∶∶∶∶∶∶∶                        967
              ├─ system_2   967          ∶∶∶∶∶∶∶∶               1934
              └─ ...
        """
        from timetoalign.display.ascii import timeline_diagram

        return timeline_diagram(
            self,
            width=width,
            show_children=show_children,
            max_children=max_children,
            unicode=unicode,
            show=show,
            depth=depth,
        )

    # endregion

    # region Magic Methods

    def __len__(self) -> int:
        """Return total number of events (excluding segments)."""
        return self.n_events

    def __getstate__(self) -> dict[str, Any]:
        """Return the state to pickle, without the weak references to scopes.

        A group or bundle pickled with this timeline records itself again
        when it is unpickled.
        """
        state = self.__dict__.copy()
        state["_scopes"] = []
        return state

    def __repr__(self) -> str:
        """Return string representation."""
        parts = [
            f"id={self._id!r}",
            f"length={'unknown' if self._length is None else self._length.value}",
            f"unit={self._unit}",
            f"events={self.n_events}",
            f"children={self.n_children}",
        ]
        if self.n_conversion_maps > 0:
            parts.append(f"cmaps={self.n_conversion_maps}")
        return f"{self.class_name}({', '.join(parts)})"

    def __str__(self) -> str:
        """Return human-readable ASCII diagram of the timeline.

        Uses the diagram() method to generate a visual representation
        showing the timeline bar and any children.
        """
        return str(self.diagram())

    def _repr_html_(self) -> str:
        """Return HTML representation for Jupyter notebooks.

        Displays the ASCII diagram in a monospace pre block so it
        renders correctly in notebook output cells.
        """
        return self.diagram()._repr_html_()

    def __contains__(self, item: str | Region | Timeline) -> bool:
        """Check if a region ID, child ID, or timeline is part of this timeline.

        Checks all noun types uniformly:
        - ``"some_id" in tl`` checks region ids AND child ids.
        - ``some_timeline in tl`` checks if it's a child (by identity).
        - ``some_region in tl`` checks if a region with that id exists.
        """
        if isinstance(item, Region):
            return item.id in self._regions
        if isinstance(item, Timeline):
            return item.id in self._children
        # String: check regions first, then children
        return item in self._regions or item in self._children

    # endregion


# Runtime type binding avoids a circular module dependency.
_children_engine.Timeline = Timeline
_conversion_engine.Timeline = Timeline
