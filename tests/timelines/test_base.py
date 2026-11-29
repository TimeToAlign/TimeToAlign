"""Tests for Timeline base class core functionality.

This module tests:
- Timeline construction and initialization
- Coordinate factory methods
- Event addition and retrieval
- Length management and expansion
- Locking mechanism
- Serialization (to_dict / from_dict)

Validity Rationale:
    These tests verify the fundamental Timeline contract:
    1. A Timeline has a fixed unit and number_type
    2. Events are stored in an EventStore
    3. Length can expand (if unlocked) but not contract below content
    4. Coordinates are validated against the timeline's unit
"""

from __future__ import annotations

import json
from fractions import Fraction
from typing import Any

import pytest

from timetoalign.core import (
    Coordinate,
    Duration,
    FlowManifestation,
    IrregularMeasure,
    MeasureConstituent,
    NumberType,
    RegularMeasure,
    Tempo,
    TimeUnit,
)
from timetoalign.core.ids import IdMinter, reset_content_minters
from timetoalign.maps import LinearMap, ScalarMap
from timetoalign.timelines import (
    ContinuousLogicalTimeline,
    ContinuousPhysicalTimeline,
    DiscretePhysicalTimeline,
    MeasureMap,
    MetricDefinition,
    MetricLayer,
    MetricMap,
    Oscillator,
    Reading,
    SegmentLine,
    TempoEntry,
    TempoMap,
    Timeline,
)
from timetoalign.timelines.flowcontrol import (
    Jump,
    JumpDestination,
    JumpTarget,
    SectionBreak,
)


def _metric_map(
    timeline_id: str,
    unit: TimeUnit = TimeUnit.quarters,
    number_type: NumberType = NumberType.fraction,
) -> MetricMap:
    """A metric map of thirds of a quarter, four to a bar, with a tempo marking."""
    return MetricMap(
        id="metric_map_1",
        timeline=timeline_id,
        unit=unit,
        number_type=number_type,
        meters={
            "thirds": MetricDefinition(
                layers=(
                    MetricLayer(pulse=Fraction(1, 12), role="beat"),
                    MetricLayer(grouping=4, role="measure"),
                )
            )
        },
        readings=(
            Reading(
                id="reading_1",
                oscillators=(Oscillator(id="oscillator_1", meter="thirds"),),
            ),
        ),
        tempo_maps=(
            TempoMap(
                id="tempo_map_1",
                kind="tempo_indication",
                entries=(
                    TempoEntry(
                        at=Coordinate(Fraction(0), "quarters"),
                        tempo=Tempo(
                            bpm=Fraction(120),
                            beat=Duration(Fraction(1, 12), TimeUnit.whole_notes),
                            text="triple",
                        ),
                    ),
                ),
            ),
        ),
    )


def _structure_bearing_timeline() -> Timeline:
    """Build one base timeline carrying every structural constituent."""
    timeline = Timeline(
        length=Fraction(4),
        unit=TimeUnit.quarters,
        number_type=NumberType.fraction,
        uid="structured",
    )
    measure_map = MeasureMap(
        [
            RegularMeasure(
                number=1, nominal_length=Fraction(1, 3), actual_length=Fraction(1, 3)
            ),
            IrregularMeasure(
                number=2, nominal_length=Fraction(1), actual_length=Fraction(2, 3)
            ),
            MeasureConstituent(
                number=2,
                nominal_length=Fraction(10, 3),
                actual_length=Fraction(3),
                offset_within_measure=Fraction(1, 3),
            ),
        ]
    )
    timeline.add_measure_map(measure_map)
    timeline.add_metric_map(_metric_map("structured"))
    timeline.create_region(
        Fraction(1, 3), Fraction(4, 3), id="opening", name="opening", meta={"n": 1}
    )
    timeline.flow_control.add(
        SectionBreak(
            Coordinate(Fraction(4, 3), TimeUnit.quarters),
            label="boundary",
        )
    )
    segno = timeline.flow_control.add(
        JumpTarget(
            Coordinate(Fraction(1, 3), TimeUnit.quarters),
            name="segno",
            manifestation=FlowManifestation.segno,
        )
    )
    timeline.flow_control.add(
        Jump(
            Coordinate(Fraction(10, 3), TimeUnit.quarters),
            [
                JumpDestination(
                    to=segno.id,
                    repeat_count=2,
                    manifestation=FlowManifestation.repeat_end,
                )
            ],
            label="repeat",
        )
    )
    timeline.add_child(
        ContinuousLogicalTimeline(length=Fraction(4), uid="whole"), offset=0
    )
    timeline.add_conversion_map(
        ScalarMap(
            scalar=480,
            source_unit=TimeUnit.quarters,
            target_unit=TimeUnit.ticks,
        )
    )
    return timeline


# region Construction Tests


class TestTimelineConstruction:
    """Test Timeline initialization and factory methods."""

    def test_empty_timeline_defaults(self):
        """Empty timeline uses class defaults (seconds, float)."""
        tl = Timeline.empty()
        assert tl.unit == TimeUnit.seconds
        assert tl.number_type == NumberType.float
        assert tl.length.value == 0
        assert tl.n_events == 0
        assert tl.n_children == 0

    def test_timeline_with_length(self):
        """Timeline can be created with specified length."""
        tl = Timeline(length=100.0)
        assert tl.length.value == 100.0
        assert tl.length.unit == TimeUnit.seconds

    def test_timeline_with_unit_string(self):
        """Timeline accepts unit as string."""
        tl = Timeline(length=100, unit="ticks")
        assert tl.unit == TimeUnit.ticks

    def test_timeline_with_number_type_string(self):
        """Timeline accepts number_type as string."""
        tl = Timeline(length=100, unit="number", number_type="int")
        assert tl.number_type == NumberType.int

    def test_timeline_with_custom_id(self):
        """Timeline can use custom uid."""
        tl = Timeline(uid="my_custom_id")
        assert tl.id == "my_custom_id"

    def test_timeline_auto_generated_id(self):
        """A timeline without a given id mints one with its unit's prefix: from
        the seed given, else from its content, a new one each time."""
        assert Timeline(seed=7).id == IdMinter(7).mint("cpt") == "cpt_1hvif5xc2r1fv"
        assert Timeline(seed=7).id == "cpt_1hvif5xc2r1fv"
        first, second = Timeline().id, Timeline().id
        assert first.startswith("cpt_") and second.startswith("cpt_")
        assert first != second
        reset_content_minters()
        assert Timeline().id == first

    def test_timeline_locked_on_creation(self):
        """Timeline can be created in locked state."""
        tl = Timeline(locked=True)
        assert tl.is_locked

    def test_timeline_with_metadata(self):
        """Timeline stores metadata."""
        meta = {"source": "test", "version": 1}
        tl = Timeline(meta=meta)
        assert tl.meta == meta

    def test_create_child_accepts_base_class_override(self) -> None:
        """The explicit class override can construct the experimental base class."""
        parent = ContinuousPhysicalTimeline(length=10.0)

        child = parent.create_child(length=2.0, child_class=Timeline)

        assert type(child) is Timeline
        assert parent.get_child_offset(child.id).value == 0.0

    def test_from_events_empty(self):
        """from_events with empty list creates empty timeline."""
        tl = Timeline.from_events([])
        assert tl.length.value == 0
        assert tl.n_events == 0

    def test_from_events_calculates_length(self):
        """from_events sets length to accommodate all events."""
        events = [
            {
                "id": "e1",
                "temporal_type": "instant",
                "event_type": "Beat",
                "instant": 0,
            },
            {
                "id": "e2",
                "temporal_type": "instant",
                "event_type": "Beat",
                "instant": 5,
            },
            {
                "id": "e3",
                "temporal_type": "interval",
                "event_type": "Note",
                "start": 3,
                "end": 10,
            },
        ]
        tl = Timeline.from_events(events)
        assert tl.length.value == 10.0
        assert tl.n_events == 3


# endregion


# region Coordinate Factory Tests


class TestCoordinateFactory:
    """Test coordinate creation and validation."""

    def test_make_coordinate_from_value(self):
        """make_coordinate creates Coordinate with timeline's unit."""
        tl = Timeline(unit=TimeUnit.seconds)
        coord = tl.make_coordinate(1.5)
        assert coord.value == 1.5
        assert coord.unit == TimeUnit.seconds

    def test_make_coordinate_from_int(self):
        """make_coordinate preserves int type."""
        tl = Timeline(unit=TimeUnit.ticks)
        coord = tl.make_coordinate(480)
        assert coord.value == 480
        assert coord.unit == TimeUnit.ticks

    def test_make_coordinate_from_fraction(self):
        """make_coordinate preserves Fraction type."""
        tl = Timeline(unit=TimeUnit.quarters)
        coord = tl.make_coordinate(Fraction(3, 4))
        assert coord.value == Fraction(3, 4)
        assert coord.unit == TimeUnit.quarters

    def test_origin_always_zero(self):
        """origin property returns coordinate at 0."""
        tl = Timeline(length=100, unit=TimeUnit.seconds)
        assert tl.origin.value == 0
        assert tl.origin.unit == TimeUnit.seconds

    def test_start_equals_origin(self):
        """start is an alias for origin."""
        tl = Timeline(length=100)
        assert tl.start == tl.origin

    def test_end_equals_length(self):
        """end is an alias for length."""
        tl = Timeline(length=100)
        assert tl.end == tl.length


# endregion


# region Event Management Tests


class TestEventManagement:
    """Test event addition and retrieval."""

    def test_add_events_instant(self, instant_event_rows: list[dict[str, Any]]):
        """Add instant events to timeline."""
        tl = Timeline(length=10.0)
        tl.add_events(instant_event_rows)
        assert tl.n_events == 4

    def test_add_events_interval(self, interval_event_rows: list[dict[str, Any]]):
        """Add interval events to timeline."""
        tl = Timeline(length=10.0)
        tl.add_events(interval_event_rows)
        assert tl.n_events == 3

    def test_add_events_mixed(self, mixed_event_rows: list[dict[str, Any]]):
        """Add mixed instant and interval events."""
        tl = Timeline(length=10.0)
        tl.add_events(mixed_event_rows)
        assert tl.n_events == 7

    def test_add_events_empty_list(self):
        """Adding empty list is a no-op."""
        tl = Timeline(length=10.0)
        tl.add_events([])
        assert tl.n_events == 0

    def test_get_events_all(self, timeline_with_events):
        """get_events without filters returns all events."""
        events = timeline_with_events.get_events()
        assert len(events) == 7

    def test_get_events_by_temporal_type(self, timeline_with_events):
        """Filter events by temporal_type."""
        instants = timeline_with_events.get_events(temporal_type="instant")
        assert len(instants) == 4

        intervals = timeline_with_events.get_events(temporal_type="interval")
        assert len(intervals) == 3

    def test_get_events_by_event_type(self, timeline_with_events):
        """Filter events by event_type."""
        beats = timeline_with_events.get_events(event_type="Beat")
        assert len(beats) == 4

        notes = timeline_with_events.get_events(event_type="Note")
        assert len(notes) == 3

    def test_get_events_excludes_segments_by_default(self):
        """get_events excludes segment events by default."""
        parent = Timeline(length=20.0)
        child = Timeline(length=5.0)
        parent.add_child(child, offset=0)

        # Segment events are always excluded from get_events()
        events = parent.get_events(include_children=False)
        assert len(events) == 0

        # With include_children=True, child events are included; the child
        # holds none, so nothing is added.
        events_with_children = parent.get_events(include_children=True)
        assert len(events_with_children) == 0

    def test_get_events_coordinate_range(self, timeline_with_events):
        """Filter events by coordinate range."""
        # Events in range [1.0, 2.5)
        events = timeline_with_events.get_events(min_coord=1.0, max_coord=2.5)
        # Should include beat_2 (1.0), beat_3 (2.0), note_2 (1.0-1.25), note_3 (2.0-3.0)
        assert len(events) == 4


def _samples_timeline() -> DiscretePhysicalTimeline:
    """A samples timeline (int) converting into seconds at 44.1 kHz."""
    timeline = DiscretePhysicalTimeline(length=1_000_000, uid="dpt_1")
    timeline.add_conversion_map(
        LinearMap(
            source_unit="samples",
            target_unit="seconds",
            scalar=Fraction(1, 44100),
            uid="s2s",
        )
    )
    return timeline


class TestAddEventsAxisAndIds:
    """``add_events`` stores positions on the axis and IDs unique on it."""

    def test_duration_in_seconds_is_the_span_from_its_start(self) -> None:
        timeline = _samples_timeline()
        timeline.add_events(
            [
                {
                    "event_type": "Note",
                    "id": "n",
                    "start": Coordinate(Fraction(1), TimeUnit.seconds),
                    "duration": Duration(Fraction(1, 2), TimeUnit.seconds),
                }
            ]
        )
        row = timeline.events.table.to_pylist()[0]
        assert row["start"] == {"value": 44100.0, "numerator": 44100, "denominator": 1}
        assert row["duration"] == {
            "value": 22050.0,
            "numerator": 22050,
            "denominator": 1,
        }
        assert row["end"] == {"value": 66150.0, "numerator": 66150, "denominator": 1}

    def test_duration_in_the_timeline_unit_is_its_value(self) -> None:
        timeline = _samples_timeline()
        timeline.add_events(
            [
                {
                    "event_type": "Note",
                    "id": "n",
                    "start": 0,
                    "duration": Duration(10, TimeUnit.samples),
                }
            ]
        )
        assert timeline.events.column_values("duration") == [Fraction(10)]
        assert timeline.events.column_values("end") == [Fraction(10)]

    def test_duration_in_another_unit_needs_its_start_in_that_unit(self) -> None:
        timeline = _samples_timeline()
        with pytest.raises(ValueError) as refused:
            timeline.add_events(
                [
                    {
                        "event_type": "Note",
                        "start": 44100,
                        "duration": Duration(Fraction(1, 2), TimeUnit.seconds),
                    }
                ]
            )
        assert str(refused.value) == (
            "A duration in seconds added to timeline 'dpt_1' (in samples) is a span "
            "from its start, so the start must be given as a Coordinate in seconds too"
        )
        assert len(timeline.events) == 0

    def test_an_id_already_held_is_refused(self) -> None:
        timeline = _samples_timeline()
        timeline.add_events([{"event_type": "Note", "id": "n1", "start": 1}])
        with pytest.raises(ValueError) as refused:
            timeline.add_events(
                [
                    {"event_type": "Note", "id": "n2", "start": 2},
                    {"event_type": "Beat", "id": "n1", "instant": 3},
                ]
            )
        assert str(refused.value) == (
            "Event id 'n1' is already held by an event of timeline 'dpt_1'"
        )
        assert timeline.events.column_values("id") == ["n1"]

    def test_an_id_given_twice_is_refused(self) -> None:
        timeline = _samples_timeline()
        with pytest.raises(ValueError) as refused:
            timeline.add_events(
                [
                    {"event_type": "Note", "id": "n1", "start": 1},
                    {"event_type": "Note", "id": "n1", "start": 2},
                ]
            )
        assert str(refused.value) == (
            "Event id 'n1' is given to 2 events joining timeline 'dpt_1'; event "
            "ids are unique among a root timeline and its descendants"
        )
        assert len(timeline.events) == 0

    def test_two_calls_mint_two_ids(self) -> None:
        timeline = _samples_timeline()
        (first,) = timeline.add_events([{"event_type": "Note", "start": 1}])
        (second,) = timeline.add_events([{"event_type": "Note", "start": 2}])
        assert first.startswith("note_") and second.startswith("note_")
        assert first != second
        assert timeline.events.column_values("id") == [first, second]

    def test_a_minted_id_held_is_refused(self) -> None:
        timeline = _samples_timeline()
        held = IdMinter(7).mint("note")
        timeline.add_events([{"event_type": "Note", "id": held, "start": 1}])
        with pytest.raises(ValueError) as refused:
            timeline.add_events([{"event_type": "Note", "start": 2}], seed=7)
        assert str(refused.value) == (
            f"Event id '{held}' is already held by an event of timeline 'dpt_1'"
        )
        assert timeline.events.column_values("id") == [held]

    def test_returns_the_ids_in_row_order(self) -> None:
        timeline = _samples_timeline()
        minter = IdMinter(7)
        first, second = minter.mint("beat"), minter.mint("beat")
        assert timeline.add_events(
            [
                {"event_type": "Beat", "instant": 1},
                {"event_type": "Note", "id": "given", "start": 2},
                {"event_type": "Beat", "instant": 3},
            ],
            seed=7,
        ) == [first, "given", second]


# endregion


# region Length and Expansion Tests


class TestLengthAndExpansion:
    """Test length management and auto-expansion."""

    def test_set_length_expands(self):
        """Can increase length of unlocked timeline."""
        tl = Timeline(length=10.0)
        tl.length = 20.0
        assert tl.length.value == 20.0

    def test_set_length_contracts_empty(self):
        """Can decrease length if no content beyond new length."""
        tl = Timeline(length=10.0)
        tl.length = 5.0
        assert tl.length.value == 5.0

    def test_set_length_refuses_content_cutoff(self):
        """Cannot reduce length below content."""
        tl = Timeline(length=10.0)
        tl.add_events(
            [
                {
                    "id": "e1",
                    "temporal_type": "instant",
                    "event_type": "Beat",
                    "instant": 8.0,
                }
            ]
        )
        with pytest.raises(ValueError, match="content extends to"):
            tl.length = 5.0

    def test_add_events_auto_expand_unlocked(self):
        """Unlocked timeline auto-expands for out-of-bounds events."""
        tl = Timeline(length=5.0)
        tl.add_events(
            [
                {
                    "id": "e1",
                    "temporal_type": "instant",
                    "event_type": "Beat",
                    "instant": 10.0,
                }
            ]
        )
        assert tl.length.value == 10.0

    def test_add_events_locked_raises(self):
        """Locked timeline raises on out-of-bounds events."""
        tl = Timeline(length=5.0, locked=True)
        with pytest.raises(ValueError, match="Timeline is locked"):
            tl.add_events(
                [
                    {
                        "id": "e1",
                        "temporal_type": "instant",
                        "event_type": "Beat",
                        "instant": 10.0,
                    }
                ]
            )

    def test_add_events_allow_expansion_overrides_lock(self):
        """allow_expansion=True overrides lock."""
        tl = Timeline(length=5.0, locked=True)
        tl.add_events(
            [
                {
                    "id": "e1",
                    "temporal_type": "instant",
                    "event_type": "Beat",
                    "instant": 10.0,
                }
            ],
            allow_expansion=True,
        )
        assert tl.length.value == 10.0

    def test_set_length_locked_raises(self):
        """Cannot set length on locked timeline."""
        tl = Timeline(length=10.0, locked=True)
        with pytest.raises(RuntimeError, match="locked"):
            tl.length = 20.0


# endregion


# region Locking Tests


class TestLocking:
    """Test the locking mechanism."""

    def test_is_locked_default_false(self):
        """Timeline is unlocked by default."""
        tl = Timeline()
        assert not tl.is_locked

    def test_is_locked_when_created_locked(self):
        """Timeline can be created locked."""
        tl = Timeline(locked=True)
        assert tl.is_locked

    def test_child_becomes_locked(self):
        """Child timeline is locked when added to parent."""
        parent = Timeline(length=20.0)
        child = Timeline(length=5.0)
        assert not child.is_locked

        parent.add_child(child, offset=0)
        assert child.is_locked

    def test_locked_child_cannot_expand(self):
        """Locked child cannot have events added beyond its length."""
        parent = Timeline(length=20.0)
        child = Timeline(length=5.0)
        parent.add_child(child, offset=0)

        with pytest.raises(ValueError, match="locked"):
            child.add_events(
                [
                    {
                        "id": "e1",
                        "temporal_type": "instant",
                        "event_type": "Beat",
                        "instant": 10.0,
                    }
                ]
            )

    @staticmethod
    def _quarters(length: int, uid: str | None = None) -> ContinuousLogicalTimeline:
        return ContinuousLogicalTimeline(length=length, unit="quarters", uid=uid)

    def test_lock_locks_a_root_built_unlocked(self) -> None:
        """A root built unlocked is locked by lock()."""
        root = self._quarters(8, "score")
        assert root.is_locked is False

        root.lock()

        assert root.is_locked is True

    def test_locked_root_refuses_growth(self) -> None:
        """A root locked once built refuses to grow, but holds a child that fits."""
        root = self._quarters(8, "score")
        root.lock()

        with pytest.raises(RuntimeError) as appended:
            root.append_child(self._quarters(2, "tail"))
        assert str(appended.value) == (
            "Cannot append child on locked timeline 'score': its length is fixed."
        )
        with pytest.raises(ValueError) as added:
            root.add_child(self._quarters(4, "late"), 6)
        assert str(added.value) == (
            "Adding content ending at 10 exceeds timeline length 8. "
            "Timeline is locked. Use allow_expansion=True to override."
        )

        root.add_child(self._quarters(4, "fits"), 4)

        assert root.list_children() == ["fits"]
        assert root.length == Coordinate(8, TimeUnit.quarters)

    def test_locked_root_round_trips_locked(self) -> None:
        """The dict form of a root locked once built carries the lock."""
        root = self._quarters(8, "score")
        root.add_child(self._quarters(4, "coda"), 4)
        root.lock()
        data = root.to_dict()

        rebuilt = Timeline.from_dict(data)

        assert data["timelines"][0]["locked"] is True
        assert rebuilt.is_locked is True
        assert rebuilt.to_dict() == data

    def test_segment_line_locked_once_built(self) -> None:
        """A segment line locked after its segments keeps them and refuses more."""
        line = SegmentLine[ContinuousLogicalTimeline](
            length=0, unit="quarters", uid="form"
        )
        for uid, length in (("a", 4), ("b", 2), ("c", 6)):
            line.append_segment(self._quarters(length, uid))

        line.lock()

        assert line.is_locked is True
        assert line.list_segments() == ["a", "b", "c"]
        assert line.length == Coordinate(12, TimeUnit.quarters)
        assert line.is_segment_line is True
        with pytest.raises(RuntimeError) as appended:
            line.append_segment(self._quarters(1, "d"))
        assert str(appended.value) == (
            "Cannot append child on locked timeline 'form': its length is fixed."
        )
        data = line.to_dict()
        rebuilt = Timeline.from_dict(data)
        assert type(rebuilt) is SegmentLine[ContinuousLogicalTimeline]
        assert rebuilt.is_locked is True
        assert rebuilt.list_segments() == ["a", "b", "c"]
        assert rebuilt.to_dict() == data

    def test_lock_is_idempotent(self) -> None:
        """Locking a child, or a root twice, leaves it locked and raises nothing."""
        root = self._quarters(8, "score")
        child = self._quarters(4, "coda")
        root.add_child(child, 4)
        assert child.is_locked is True

        child.lock()
        root.lock()
        root.lock()

        assert child.is_locked is True
        assert root.is_locked is True


# endregion


# region Serialization Tests


class TestSerialization:
    """Test to_dict and from_dict methods."""

    def test_to_dict_basic(self):
        """to_dict includes all timeline properties."""
        tl = Timeline(length=10.0, unit=TimeUnit.seconds, uid="test_tl")
        (data,) = tl.to_dict(minimal=False)["timelines"]

        assert data["id"] == "#test_tl"
        assert data["unit"] == "seconds"
        assert data["length"] == 10.0
        assert data["locked"] is False
        assert data["is_segment_line"] is False
        assert set(data) == {
            "id",
            "name",
            "is_segment_line",
            "unit",
            "number_type",
            "length",
            "locked",
            "meta",
            "children",
            "conversion_maps",
            "regions",
            "flow_control",
        }
        assert "events" not in data

    def test_to_dict_with_events(self, mixed_event_rows: list[dict[str, Any]]):
        """to_dict(events=True) includes events."""
        tl = Timeline(length=10.0)
        tl.add_events(mixed_event_rows)
        (data,) = tl.to_dict(events=True)["timelines"]

        assert len(data["events"]) == 7

    def test_to_dict_with_children(self):
        """to_dict includes children recursively."""
        parent = Timeline(length=20.0, uid="parent")
        child = Timeline(length=5.0, uid="child")
        parent.add_child(child, offset=10.0)

        (data,) = parent.to_dict()["timelines"]
        (child_data,) = data["children"]
        assert child_data["id"] == "#child"
        assert child_data["offset"] == 10.0

    def test_from_dict_roundtrip(self, mixed_event_rows: list[dict[str, Any]]):
        """from_dict reconstructs timeline from to_dict output."""
        original = Timeline(length=10.0, uid="original")
        original.add_events(mixed_event_rows)

        data = original.to_dict(events=True)
        restored = Timeline.from_dict(data)

        assert restored.id == original.id
        assert restored.length.value == original.length.value
        assert restored.n_events == original.n_events

    def test_from_dict_with_children(self):
        """from_dict reconstructs nested structure."""
        parent = Timeline(length=20.0, uid="parent")
        child = Timeline(length=5.0, uid="child")
        parent.add_child(child, offset=10.0)

        data = parent.to_dict()
        restored = Timeline.from_dict(data)

        assert restored.n_children == 1
        assert "child" in restored._children
        restored_child = restored.get_child("child")
        assert restored_child.length.value == 5.0

    def test_the_unit_decides_the_class(self):
        """The base class reads a seconds timeline as continuous physical."""
        restored = Timeline.from_dict(Timeline(length=10.0, uid="source").to_dict())

        assert type(restored) is ContinuousPhysicalTimeline

    def test_concrete_subclass_rejects_another_unit_class(self):
        """A concrete receiver cannot read a timeline its unit puts in another class."""
        from timetoalign.timelines import ContinuousLogicalTimeline

        data = Timeline(length=10.0, uid="source").to_dict()
        with pytest.raises(ValueError) as refused:
            ContinuousLogicalTimeline.from_dict(data)
        assert str(refused.value) == (
            "timeline 'source' of the manifest is a ContinuousPhysicalTimeline, "
            "not a ContinuousLogicalTimeline"
        )

    def test_structure_bearing_timeline_json_round_trip(self) -> None:
        original = _structure_bearing_timeline()
        payload = json.loads(json.dumps(original.to_dict()))
        restored = Timeline.from_dict(payload)
        assert restored.to_dict() == payload
        assert restored.measure_map == original.measure_map
        assert restored.measure_map[2].offset_within_measure == Fraction(1, 3)
        assert original.metric_map is not None
        assert restored.metric_map == original.metric_map
        assert restored.get_region("opening") == original.get_region("opening")
        assert restored.flow_control.elements == original.flow_control.elements
        assert [type(e).__name__ for e in restored.flow_control.elements] == [
            "JumpTarget",
            "SectionBreak",
            "Jump",
        ]
        assert (
            restored.get_child("whole").to_dict()
            == original.get_child("whole").to_dict()
        )
        assert [cmap.to_dict() for cmap in restored._conversion_maps.values()] == [
            cmap.to_dict() for cmap in original._conversion_maps.values()
        ]

    def test_each_authored_structure_slot_accepts_only_one_value(self) -> None:
        timeline = _structure_bearing_timeline()
        assert timeline.measure_map is not None
        assert timeline.metric_map is not None
        with pytest.raises(ValueError, match="already has a measure map"):
            timeline.add_measure_map(timeline.measure_map)
        with pytest.raises(
            ValueError,
            match="^timeline 'structured' already has metric map 'metric_map_1': a "
            "timeline has one metric map$",
        ):
            timeline.add_metric_map(timeline.metric_map)

    def test_timeline_refuses_a_metric_map_of_another_timeline_or_axis(
        self,
    ) -> None:
        timeline = Timeline(
            length=Fraction(4), unit=TimeUnit.quarters, number_type="fraction", uid="a"
        )
        with pytest.raises(
            ValueError,
            match="^metric map 'metric_map_1' names timeline 'b', not timeline 'a'$",
        ):
            timeline.add_metric_map(_metric_map("b"))
        with pytest.raises(
            ValueError,
            match=r"^metric map 'metric_map_1' lies on an axis in quarters \(float\), "
            r"but timeline 'a' is in quarters \(fraction\)$",
        ):
            timeline.add_metric_map(_metric_map("a", number_type=NumberType.float))
        assert timeline.metric_map is None

    def test_a_metric_map_holding_an_id_of_the_manifest_is_refused(self) -> None:
        timeline = Timeline(
            length=Fraction(4), unit=TimeUnit.quarters, number_type="fraction", uid="a"
        )
        timeline.create_region(Fraction(0), Fraction(1), id="reading_1")
        with pytest.raises(
            ValueError,
            match="^reading 'reading_1' of timeline 'a' cannot join: its id 'reading_1' "
            "is already held by region 'reading_1' of timeline 'a'$",
        ):
            timeline.add_metric_map(_metric_map("a"))
        assert timeline.metric_map is None

    def test_a_timeline_read_under_another_id_is_named_by_its_metric_map(
        self,
    ) -> None:
        renamed = Timeline.from_dict(
            _structure_bearing_timeline().to_dict(), timeline_id="renamed"
        )
        assert renamed.metric_map is not None
        assert renamed.metric_map.timeline == "renamed"
        assert renamed.to_dict()["metric_maps"][0]["timeline"] == "#renamed"
        assert Timeline.from_dict(renamed.to_dict()).metric_map == renamed.metric_map

    def test_a_measure_map_needs_a_unit_reaching_quarter_notes(self) -> None:
        owned = MeasureMap([RegularMeasure(actual_length=Fraction(4))])
        other_unit = Timeline(length=4.0, unit=TimeUnit.seconds)
        with pytest.raises(
            ValueError, match="Timeline unit 'seconds' does not reach the quarter notes"
        ):
            other_unit.add_measure_map(owned)

    @pytest.mark.parametrize("conversion", ["typed", "segment", "timeline"])
    def test_same_extent_conversion_carries_structure(self, conversion: str) -> None:
        source = _structure_bearing_timeline()
        if conversion == "typed":
            converted = source.to_typed()
        else:
            segment_line = source.as_segment_line()
            converted = (
                segment_line if conversion == "segment" else segment_line.to_timeline()
            )
        assert converted is not source
        assert converted.measure_map is source.measure_map
        assert converted.metric_map is source.metric_map
        assert converted.flow_control is not source.flow_control
        assert converted.flow_control.to_dict() == source.flow_control.to_dict()

    def test_slice_does_not_inherit_authored_structure(self) -> None:
        source = _structure_bearing_timeline()
        sliced = source.get_slice(Fraction(1, 3), Fraction(4, 3))
        assert sliced.measure_map is None
        assert sliced.metric_map is None
        assert sliced.flow_control.to_dict() == []

    def test_segment_line_finalization_preserves_restored_structure(self) -> None:
        segment_line = _structure_bearing_timeline().as_segment_line()
        restored = Timeline.from_dict(json.loads(json.dumps(segment_line.to_dict())))
        assert isinstance(restored, SegmentLine)
        assert restored.measure_map == segment_line.measure_map
        assert restored.metric_map == segment_line.metric_map
        assert restored.flow_control.to_dict() == segment_line.flow_control.to_dict()


# endregion


# region Magic Methods Tests


class TestMagicMethods:
    """Test __len__, __repr__, __str__, __contains__."""

    def test_len_returns_event_count(self, timeline_with_events):
        """__len__ returns number of events."""
        assert len(timeline_with_events) == 7

    def test_repr_format(self):
        """__repr__ includes key information."""
        tl = Timeline(length=10.0, uid="test")
        repr_str = repr(tl)
        assert "Timeline" in repr_str
        assert "test" in repr_str
        assert "10" in repr_str

    def test_str_format(self):
        """__str__ is human-readable."""
        tl = Timeline(length=10.0, uid="test", unit=TimeUnit.seconds)
        str_repr = str(tl)
        assert "Timeline" in str_repr
        assert "test" in str_repr
        assert "seconds" in str_repr

    def test_contains_child_by_object(self):
        """__contains__ works with Timeline objects."""
        parent = Timeline(length=20.0)
        child = Timeline(length=5.0)
        other = Timeline(length=3.0)

        parent.add_child(child, offset=0)

        assert child in parent
        assert other not in parent

    def test_contains_child_by_id(self):
        """__contains__ works with string IDs."""
        parent = Timeline(length=20.0)
        child = Timeline(length=5.0, uid="my_child")
        parent.add_child(child, offset=0)

        assert "my_child" in parent
        assert "nonexistent" not in parent

    def test_contains_region_by_name(self):
        """__contains__ checks regions by string name."""
        tl = Timeline(length=100.0)
        tl.create_region(30, 60, id="Chorus", name="Chorus")

        assert "Chorus" in tl
        assert "Bridge" not in tl

    def test_contains_region_by_object(self):
        """__contains__ checks Region objects by name."""
        from timetoalign.timelines import Region

        tl = Timeline(length=100.0)
        tl.create_region(30, 60, id="Chorus", name="Chorus")

        region = tl.get_region("Chorus")
        assert region in tl

        other = Region(
            name="Other",
            start=Coordinate(0, TimeUnit.seconds),
            end=Coordinate(10, TimeUnit.seconds),
        )
        assert other not in tl

    def test_contains_checks_regions_and_children(self):
        """__contains__ with string checks both regions and children."""
        tl = Timeline(length=100.0)
        tl.create_region(30, 60, id="Chorus", name="Chorus")
        child = Timeline(length=5.0, uid="my_child")
        tl.add_child(child, offset=0)

        # Both region and child names should be found
        assert "Chorus" in tl
        assert "my_child" in tl
        assert "nonexistent" not in tl


# endregion


# region Scale Tests


class TestScale:
    """Large inputs give exact results."""

    def test_add_many_events(self):
        """Ten thousand instants added in one call are all held."""
        n_events = 10000
        events = [
            {
                "id": f"e_{i}",
                "temporal_type": "instant",
                "event_type": "Beat",
                "instant": float(i),
            }
            for i in range(n_events)
        ]

        tl = Timeline(length=float(n_events))
        tl.add_events(events)

        assert tl.n_events == n_events


# endregion
