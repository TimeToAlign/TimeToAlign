"""Domain-specific Timeline subclasses.

This module provides the 6 concrete Timeline types:
- ContinuousLogicalTimeline, DiscreteLogicalTimeline
- ContinuousPhysicalTimeline, DiscretePhysicalTimeline
- ContinuousGraphicalTimeline, DiscreteGraphicalTimeline

Each class restricts valid units to its domain and modality,
and provides sensible defaults.

Additionally provides:
- SegmentLine: A timeline where all children are contiguous (Segments), each
  a plain timeline or a segment line itself
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, ClassVar, Iterator

from timetoalign.core import (
    Coordinate,
    CoordinateSpec,
    CoordinateValue,
    Domain,
    TimeUnit,
)
from timetoalign.core.time import child_end_number
from timetoalign.core.timestamp import ConversionMapsSpec, _format_coordinate_value

from .base import Timeline, UnknownLengthError

# region Unit Sets by Domain

# Every set is derived from TimeUnit's own domain and discreteness, so the
# unit vocabulary is listed once, in ``timetoalign.core.enums``.


def _units(domain: Domain, *, discrete: bool | None = None) -> frozenset[TimeUnit]:
    """Return the units of *domain*, optionally only the (non-)discrete ones."""
    return frozenset(
        unit
        for unit in TimeUnit
        if unit.domain is domain and (discrete is None or unit.is_discrete is discrete)
    )


LOGICAL_UNITS: frozenset[TimeUnit] = _units(Domain.logical)
PHYSICAL_UNITS: frozenset[TimeUnit] = _units(Domain.physical)
GRAPHICAL_UNITS: frozenset[TimeUnit] = _units(Domain.graphical)

CONTINUOUS_LOGICAL_UNITS: frozenset[TimeUnit] = _units(Domain.logical, discrete=False)
DISCRETE_LOGICAL_UNITS: frozenset[TimeUnit] = _units(Domain.logical, discrete=True)
CONTINUOUS_PHYSICAL_UNITS: frozenset[TimeUnit] = _units(Domain.physical, discrete=False)
DISCRETE_PHYSICAL_UNITS: frozenset[TimeUnit] = _units(Domain.physical, discrete=True)
CONTINUOUS_GRAPHICAL_UNITS: frozenset[TimeUnit] = _units(
    Domain.graphical, discrete=False
)
DISCRETE_GRAPHICAL_UNITS: frozenset[TimeUnit] = _units(Domain.graphical, discrete=True)

# endregion


# region Domain Base Classes


class LogicalTimeline(Timeline):
    """A timeline representing logical/musical time.

    Logical timelines measure symbolic musical time such as beats,
    quarter notes, measures, or MIDI ticks. They are used for
    score-based representations of music.

    Allowed units: beats, quarters, measures, ticks, number.
    """

    _allowed_units = LOGICAL_UNITS
    _default_unit: ClassVar[TimeUnit] = TimeUnit.quarters


class PhysicalTimeline(Timeline):
    """A timeline representing physical/acoustic time.

    Physical timelines measure real-world time in units like
    seconds, milliseconds, or audio samples. They are used for
    performance and audio representations.

    Allowed units: seconds, milliseconds, minutes, samples, frames.
    """

    _allowed_units = PHYSICAL_UNITS
    _default_unit: ClassVar[TimeUnit] = TimeUnit.seconds


class GraphicalTimeline(Timeline):
    """A timeline representing graphical/spatial coordinates.

    Graphical timelines measure visual positions for score
    visualization and plotting. They can be in pixels, physical
    measurements, CSS pixels, or a document's own user units.

    Allowed units: pixels, meters, centimeters, millimeters, inches, points,
    css_pixels, user_units.
    """

    _allowed_units = GRAPHICAL_UNITS
    _default_unit: ClassVar[TimeUnit] = TimeUnit.pixels


# endregion


# region Continuous Timeline Types


class ContinuousLogicalTimeline(LogicalTimeline):
    """A logical timeline with continuous coordinates.

    Used for score representations where fractional beat positions
    are meaningful (e.g., a note at beat 2.5 or quarter beat 3/4).

    Default unit: quarters (quarter notes).
    Default number type: Fraction (for exact rhythmic representation).
    Allowed units: beats, quarters, measures, number (NOT ticks).
    """

    _allowed_units = CONTINUOUS_LOGICAL_UNITS
    _default_unit: ClassVar[TimeUnit] = TimeUnit.quarters


class ContinuousPhysicalTimeline(PhysicalTimeline):
    """A physical timeline with continuous coordinates.

    Used for acoustic time measurements where arbitrary precision
    is needed (e.g., note onsets at 1.234 seconds).

    Default unit: seconds.
    Default number type: float.
    Allowed units: seconds, milliseconds, minutes (NOT samples/frames).
    """

    _allowed_units = CONTINUOUS_PHYSICAL_UNITS
    _default_unit: ClassVar[TimeUnit] = TimeUnit.seconds


class ContinuousGraphicalTimeline(GraphicalTimeline):
    """A graphical timeline with continuous coordinates.

    Used for visualization where real-valued positions are needed
    (e.g., a note head at x=12.75 centimeters).

    Default unit: centimeters.
    Default number type: float.
    Allowed units: meters, centimeters, millimeters, inches, points,
    css_pixels, user_units.
    """

    _allowed_units = CONTINUOUS_GRAPHICAL_UNITS
    _default_unit: ClassVar[TimeUnit] = TimeUnit.centimeters


# endregion


# region Discrete Timeline Types


class DiscreteLogicalTimeline(LogicalTimeline):
    """A logical timeline with discrete (integer) coordinates.

    Used for MIDI-based representations where time is measured in
    quantized ticks. Essential for MIDI file parsing and generation.

    Default unit: ticks.
    Default number type: int.
    Allowed units: ticks only.
    """

    _allowed_units = DISCRETE_LOGICAL_UNITS
    _default_unit: ClassVar[TimeUnit] = TimeUnit.ticks


class DiscretePhysicalTimeline(PhysicalTimeline):
    """A physical timeline with discrete (integer) coordinates.

    Used for audio sample-based representations where time is
    measured in discrete sample indices or video frames.

    Default unit: samples.
    Default number type: int.
    Allowed units: samples, frames.
    """

    _allowed_units = DISCRETE_PHYSICAL_UNITS
    _default_unit: ClassVar[TimeUnit] = TimeUnit.samples


class DiscreteGraphicalTimeline(GraphicalTimeline):
    """A graphical timeline with discrete (integer) coordinates.

    Used for pixel-based visualization where positions are
    quantized to screen coordinates.

    Default unit: pixels.
    Default number type: int.
    Allowed units: pixels only.
    """

    _allowed_units = DISCRETE_GRAPHICAL_UNITS
    _default_unit: ClassVar[TimeUnit] = TimeUnit.pixels


# endregion


# region SegmentLine

# SegmentLine(SegmentLineMixin, Timeline) is the mixin's one user, so the type
# checker reads the mixin's self and super() as that Timeline.
if TYPE_CHECKING:
    _SegmentLineBase = Timeline
else:
    _SegmentLineBase = object


class SegmentLineMixin(_SegmentLineBase):
    """Enforce and expose contiguous child segments of one timeline class.

    Every segment is an instance of the line's :attr:`segment_type`: a plain
    timeline of that class or a segment line over it, independently of its
    siblings.
    """

    _segment_type: type[Timeline] | None = None

    def __init__(self, **kwargs: Any) -> None:
        """Initialize segment ordering before accepting children."""
        super().__init__(**kwargs)
        self._segment_order: list[str] = []

    @classmethod
    def _from_dict_initial_length(cls, length: Coordinate | None) -> int:
        """Start empty so restored segments can be appended contiguously."""
        return 0

    def _finalize_from_dict(self, length: Coordinate | None) -> None:
        """Check that the rebuilt segments end exactly at the serialized length.

        The check runs between known values: a serialized length of ``None``
        is restored as unknown, and a last segment of unknown length ends at
        the serialized length, which must not precede its offset.

        Raises:
            ValueError: If the segments end short of, or beyond, the length.
        """
        if length is None:
            self._length = None
            return
        end = length.value
        last_id = self._segment_order[-1] if self._segment_order else None
        if last_id is not None and self._children[last_id].length is None:
            last_offset = self._child_offsets[last_id].value
            if end < last_offset:
                raise ValueError(
                    f"Segment line {self.id!r} has a last segment starting at "
                    f"{_format_coordinate_value(float(last_offset))}, beyond its "
                    f"length {_format_coordinate_value(float(end))}"
                )
            self._length = self._make_coordinate(end)
            return
        segments_end = self._require_length("check where its segments end").value
        if segments_end != end:
            raise ValueError(
                f"Segment line {self.id!r} has segments ending at "
                f"{_format_coordinate_value(float(segments_end))}, but its "
                f"length is {_format_coordinate_value(float(end))}"
            )

    def _is_segment_line_instance(self) -> bool:
        """Whether this timeline is a SegmentLine (the dictionary's flag)."""
        return True

    @property
    def segment_type(self) -> type[Timeline] | None:
        """Return the segments' timeline class, inferred on first append for a bare line.

        It is never a segment line class: a segment is an instance of it,
        either a plain timeline or a segment line over it.
        """
        return self._segment_type

    def _segment_class(self) -> type[Timeline]:
        """Count as a segment of the class it holds segments of.

        That is its segment type, or the class of its unit while a bare line
        has none.
        """
        if self._segment_type is not None:
            return self._segment_type
        return super()._typed_class()

    @property
    def class_name(self) -> str:
        """Return the dynamic class name or a bare line's inferred dictionary tag."""
        if type(self) is SegmentLine and self._segment_type is not None:
            return f"SegmentLine[{self._segment_type.__name__}]"
        return type(self).__name__

    def _child_extent(self, child_id: str) -> Any:
        """A segment of unknown length ends at its successor's offset.

        The last one ends at the line's length, unbounded while that is
        unknown too.
        """
        extent = super()._child_extent(child_id)
        if extent is not None:
            return extent
        index = self._segment_order.index(child_id)
        if index + 1 < len(self._segment_order):
            end = self._child_offsets[self._segment_order[index + 1]].value
        elif self._length is not None:
            end = self._length.value
        else:
            return None
        return end - self._child_offsets[child_id].value

    def _check_child_length(self, child_id: str, length: Coordinate | None) -> None:
        """Keep the segments contiguous and ending at the line's known length.

        A segment with a successor must end at the successor's offset, or be
        of unknown length and end there. The last segment must end at the
        line's length, or be of unknown length and end there; a line of
        unknown length has no end to keep. Successors never move, and the
        line never changes its length because a segment did.

        Raises:
            ValueError: If the new length breaks contiguity, or would move the
                last segment's end away from the line's known length.
        """
        index = self._segment_order.index(child_id)
        if length is None:
            return
        end = self._child_offsets[child_id].value + length.value
        if index + 1 < len(self._segment_order):
            successor = self._segment_order[index + 1]
            boundary = self._child_offsets[successor].value
            where = f"its successor '{successor}' starts at"
        elif self._length is not None:
            boundary = self._length.value
            where = f"the line '{self.id}' ends at"
        else:
            return
        if end != boundary:
            raise ValueError(
                f"SegmentLine requires contiguous segments. Segment "
                f"'{child_id}' cannot end at {_format_coordinate_value(end)}: "
                f"{where} {_format_coordinate_value(boundary)}."
            )

    def validate_child(
        self,
        child: Timeline,
        offset: CoordinateSpec,
    ) -> None:
        """Validate the segment class and its exact contiguous offset.

        A segment counts as the class :meth:`_segment_class` gives, the one
        that infers a bare line's segment type from its first segment, and is
        accepted when that class is the segment type or a subclass of it.
        """
        super().validate_child(child, offset)

        if self._segment_type is not None:
            if not issubclass(child._segment_class(), self._segment_type):
                raise TypeError(
                    f"SegmentLine expects segments of type "
                    f"{self._segment_type.__name__}, got "
                    f"{type(child).__name__}. Every segment of a "
                    f"SegmentLine is a {self._segment_type.__name__}, plain "
                    f"or a segment line of it."
                )

        offset_val = self._resolve_axis_value(offset)
        if not self._segment_order:
            expected_offset = 0
        else:
            last_id = self._segment_order[-1]
            last_offset = self._child_offsets[last_id].value
            last_length = self._children[last_id].length
            if last_length is None:
                # A segment of unknown length ends at its successor's offset.
                if offset_val < last_offset:
                    raise ValueError(
                        f"SegmentLine requires contiguous segments. Segment "
                        f"'{last_id}' of unknown length starts at {last_offset}, "
                        f"so its successor cannot start at {offset_val}."
                    )
                return
            expected_offset = child_end_number(
                last_offset, last_length.value, self._number_type
            )

        if offset_val != expected_offset:
            raise ValueError(
                f"SegmentLine requires contiguous segments. "
                f"Expected offset {expected_offset}, got {offset_val}. "
                f"Use append_segment() for automatic offset calculation."
            )

    def add_child(
        self,
        child: Timeline,
        offset: CoordinateSpec,
        allow_expansion: bool = False,
        use_conversion_map: ConversionMapsSpec = None,
        *,
        locked: bool | None = None,
    ) -> None:
        """Add a validated segment and record its insertion order.

        A segment is never locked, unless it is itself a segment line, which
        is locked like any child: ``locked=True`` is refused for a plain
        segment, and ``locked=False`` for a segment that is an unlocked
        segment line, since unlocking one is not supported yet.

        The line ends where its last segment ends, so a growing line whose
        new last segment is of unknown length has an unknown length too.
        """
        super().add_child(
            child, offset, allow_expansion, use_conversion_map, locked=locked
        )

    def _embed_child(
        self,
        child: Timeline,
        offset: CoordinateSpec,
        allow_expansion: bool = False,
        *,
        locked: bool,
    ) -> None:
        """Embed a segment as :meth:`add_child` does, taking the lock as given."""
        super()._embed_child(child, offset, allow_expansion, locked=locked)

        if self._segment_type is None:
            self._segment_type = child._segment_class()
        self._segment_order.append(child.id)
        if child.length is None and (allow_expansion or not self._locked):
            self._set_length(None)

    def _append_offset(self) -> Coordinate:
        """Append after the last segment, at 0 on an empty line.

        The line's own length need not be known.

        Raises:
            UnknownLengthError: If the last segment's length is unknown, so
                that nothing says where it ends.
        """
        if not self._segment_order:
            return self._make_coordinate(0)
        last_id = self._segment_order[-1]
        last = self._children[last_id]
        if last.length is None:
            raise UnknownLengthError(last.id, f"append a segment to '{self.id}'")
        return self._make_coordinate(
            self._child_offsets[last_id].value + last.length.value
        )

    def _rename_child(self, old_id: str, new_id: str) -> None:
        """Re-key a segment, keeping its place in the segment order."""
        super()._rename_child(old_id, new_id)
        self._segment_order = [
            new_id if segment_id == old_id else segment_id
            for segment_id in self._segment_order
        ]

    def append_segment(
        self,
        segment: Timeline,
        name: str | None = None,
    ) -> None:
        """Append a segment at the current end coordinate."""
        self.append_child(segment, name=name)

    def get_segment_at(
        self,
        coord: CoordinateSpec,
    ) -> tuple[int, Timeline, Any]:
        """Return the index, segment, and local timestamp at a coordinate."""
        ts = self.get_timestamp_at(coord)
        coord_val = float(self._resolve_axis_value(coord))

        for i, seg_id in enumerate(self._segment_order):
            try:
                seg_coord = ts.get_coordinate_for(seg_id, format="coordinate")
            except KeyError:
                continue
            if seg_coord.value >= 0:
                segment = self._children[seg_id]
                if segment.length is None or seg_coord.value <= segment.length.value:
                    seg_ts = segment.get_timestamp_at(seg_coord.value)
                    return (i, segment, seg_ts)

        raise ValueError(f"No segment contains coordinate {coord_val}")

    def get_segment_by_index(self, index: int) -> tuple[Coordinate, Timeline]:
        """Return a segment's offset and timeline by zero-based index."""
        if index < 0 or index >= len(self._segment_order):
            raise IndexError(f"Segment index {index} out of range")

        seg_id = self._segment_order[index]
        return (self._child_offsets[seg_id], self._children[seg_id])

    @property
    def n_segments(self) -> int:
        """Number of segments."""
        return len(self._segment_order)

    def list_segments(self) -> list[str]:
        """Return segment IDs in insertion order."""
        return list(self._segment_order)

    def has_segment(self, segment_id: str) -> bool:
        """Return whether a segment ID exists."""
        return segment_id in self._segment_order

    def __contains__(self, item: Any) -> bool:
        """Return whether a region, child, or segment belongs to this line."""
        if isinstance(item, str):
            return (
                item in self._regions
                or item in self._children
                or item in self._segment_order
            )
        return super().__contains__(item)

    def iter_segments(self) -> Iterator[tuple[int, Coordinate, Timeline]]:
        """Yield each segment's index, offset, and timeline."""
        for i, seg_id in enumerate(self._segment_order):
            yield (i, self._child_offsets[seg_id], self._children[seg_id])

    def _empty_slice(self, length: CoordinateValue) -> Timeline:
        """An empty line of this parameterized class: its segments set its length."""
        return type(self)(
            length=0,
            unit=self._unit,
            number_type=self._number_type,
        )

    def _close_slice(self, sliced: Timeline, length: CoordinateValue) -> None:
        """Give a slice falling between segments the slice's *length*."""
        if sliced._require_length("be sliced").value < length:
            sliced._length = sliced._make_coordinate(length)

    def _typed_class(self) -> type[Timeline]:
        """Return the line over the class of its unit, whatever its segments are."""
        return SegmentLine[super()._typed_class()]

    def to_timeline(self) -> Timeline:
        """Return the parameter timeline type without segment enforcement.

        The result is a copy holding copies of the segments, so a change to it
        never reaches this line. The plain segments it holds as children are
        unlocked, as they were on the line.
        """
        target_class = self.segment_type
        if target_class is None:
            target_class = Timeline.resolve_subclass(self.unit, self.number_type)
        return self._recast(
            target_class,
            [
                (child_id, child._copy_tree())
                for child_id, child in self._children.items()
            ],
        )


class SegmentLine(SegmentLineMixin, Timeline):
    """A timeline whose cached parameterized classes inherit the segment API."""

    _parameter_cache: ClassVar[dict[type[Timeline], type["SegmentLine"]]] = {}

    @classmethod
    def __class_getitem__(cls, segment_type: type[Timeline]) -> type["SegmentLine"]:
        """Return the cached dynamic class for the segments' timeline class.

        Raises:
            TypeError: If the receiver is parameterized already, or the
                parameter is no strict Timeline subclass or is a segment line
                class: the parameter is the segments' timeline class, and a
                segment may be a segment line of it or not.
        """
        if cls is not SegmentLine:
            raise TypeError("Only bare SegmentLine can be parameterized")
        if (
            not isinstance(segment_type, type)
            or not issubclass(segment_type, Timeline)
            or segment_type is Timeline
        ):
            raise TypeError("SegmentLine parameter must be a strict Timeline subclass")
        if issubclass(segment_type, SegmentLineMixin):
            raise TypeError(
                f"SegmentLine parameter is the segments' timeline class, never a "
                f"segment line class such as {segment_type.__name__}: each segment "
                f"may be a segment line of that class or not, so write "
                f"SegmentLine[X] for segments of class X."
            )

        cached = cls._parameter_cache.get(segment_type)
        if cached is not None:
            return cached

        name = f"SegmentLine[{segment_type.__name__}]"
        attributes = {"_segment_type": segment_type, "__module__": __name__}
        parameterized = type(name, (SegmentLine, segment_type), attributes)
        cls._parameter_cache[segment_type] = parameterized
        return parameterized

    @classmethod
    def from_segmentation(
        cls,
        source: Timeline,
        split_coords: list[CoordinateSpec],
        copy_events: bool = True,
    ) -> "SegmentLine":
        """Create a parameterized line from slices of an unchanged source.

        Each segment takes the source's events and area of an image as
        :meth:`~timetoalign.timelines.Timeline.create_segment_line` gives
        them.

        Args:
            source: Timeline to segment (not modified).
            split_coords: Coordinates defining segment boundaries.
                k+1 coordinates create k segments.
            copy_events: If True, copy events to their respective segments.

        Returns:
            New SegmentLine with segments typed to match ``source``.

        Raises:
            ValueError: If source already has children (ambiguous nesting).
            ValueError: If fewer than 2 split coordinates provided.
            ValueError: As ``create_segment_line`` refuses a Box.
            TypeError: If a parameterized receiver does not match the source,
                or a receiver other than ``SegmentLine`` names no segment type.
        """
        if source.n_children > 0:
            raise ValueError(
                "Cannot segment a timeline that already has children. "
                "This would create conflicting nesting hierarchies."
            )

        if len(split_coords) < 2:
            raise ValueError(
                f"Segmentation requires at least 2 coordinates, got {len(split_coords)}"
            )

        # In the source's number type: exact boundaries on an exact axis.
        coords = sorted(source._resolve_axis_value(coord) for coord in split_coords)
        source_class = type(source)
        segment_class = source._segment_class()

        if cls is SegmentLine:
            line_class = SegmentLine[segment_class]
        elif cls._segment_type is None:
            raise TypeError(
                f"{cls.__name__}.from_segmentation() requires a class naming its "
                f"segment type, such as SegmentLine[{segment_class.__name__}]; "
                f"{cls.__name__} names none"
            )
        elif cls._segment_type is not segment_class:
            raise TypeError(
                f"{cls.__name__}.from_segmentation() requires source type "
                f"{cls._segment_type.__name__}, got {source_class.__name__}"
            )
        else:
            line_class = cls

        segment_line = line_class(
            length=0,
            unit=source.unit,
            number_type=source.number_type,
        )

        for i in range(len(coords) - 1):
            start = coords[i]
            end = coords[i + 1]
            length = end - start

            segment = source_class(
                length=length,
                unit=source.unit,
                number_type=source.number_type,
                name=f"segment_{i}",
            )

            source._copy_events_to_cut(segment, start, end, copy_events=copy_events)
            segment_line.append_segment(segment)

        return segment_line


# endregion


# region Factory Function


def get_timeline_class(
    domain: str,
    discrete: bool = False,
) -> type[Timeline]:
    """Get the appropriate Timeline class for a domain and modality.

    Args:
        domain: One of "logical", "physical", "graphical".
        discrete: If True, return discrete variant; else continuous.

    Returns:
        The appropriate Timeline subclass.

    Raises:
        ValueError: If domain is not recognized.

    Examples:
        >>> get_timeline_class("logical", discrete=False)
        <class 'timetoalign.timelines.types.ContinuousLogicalTimeline'>
        >>> get_timeline_class("physical", discrete=True)
        <class 'timetoalign.timelines.types.DiscretePhysicalTimeline'>
    """
    classes = {
        ("logical", False): ContinuousLogicalTimeline,
        ("logical", True): DiscreteLogicalTimeline,
        ("physical", False): ContinuousPhysicalTimeline,
        ("physical", True): DiscretePhysicalTimeline,
        ("graphical", False): ContinuousGraphicalTimeline,
        ("graphical", True): DiscreteGraphicalTimeline,
    }

    key = (domain.lower(), discrete)
    if key not in classes:
        raise ValueError(f"Unknown domain '{domain}'")

    return classes[key]


# endregion


def __getattr__(name: str) -> Any:
    """Materialize a parameterized SegmentLine class requested by pickle.

    Pickle addresses a parameterized class by its name
    (``SegmentLine[DiscreteGraphicalTimeline]``); the parameter is resolved
    among the timeline classes by name.
    """
    if name.startswith("SegmentLine[") and name.endswith("]"):
        try:
            return SegmentLine[
                _timeline_class_named(name.removeprefix("SegmentLine[")[:-1])
            ]
        except (TypeError, LookupError) as error:
            raise AttributeError(name) from error
    raise AttributeError(name)


def _timeline_class_named(name: str) -> type[Timeline]:
    """Return the timeline class named *name*.

    Raises:
        LookupError: If no timeline class, or several, have the name.
    """

    def descendants(base: type[Timeline]) -> list[type[Timeline]]:
        """Return *base* and all its subclasses, depth first."""
        return [
            base,
            *(cls for sub in base.__subclasses__() for cls in descendants(sub)),
        ]

    matches = {cls for cls in descendants(Timeline) if cls.__name__ == name}
    if len(matches) != 1:
        raise LookupError(name)
    return matches.pop()
