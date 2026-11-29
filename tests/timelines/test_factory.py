"""Tests for create_timeline factory function.

This module tests the timeline creation API including:
- create_timeline() universal factory
- EventStore.create_timeline()
- EventData.create_timeline()

Behavior tested:
- **Single data source**: Events are placed directly on the timeline (no children).
- **Multiple data sources** (e.g., ScoreStore): Each data becomes a child timeline.
"""

from __future__ import annotations

import hashlib
from collections.abc import Iterator
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path
from typing import TYPE_CHECKING, Any

import pytest

from tests.helpers import steps
from timetoalign.core import NumberType, TimeUnit
from timetoalign.core.ids import IdMinter, reset_content_minters
from timetoalign.loader.score.stores.notes import NoteEventData
from timetoalign.loader.tabular import CsvLoader
from timetoalign.storage import EventData, SingleStore
from timetoalign.storage.store import EventStore
from timetoalign.timelines import (
    ContinuousLogicalTimeline,
    ContinuousPhysicalTimeline,
    DiscreteLogicalTimeline,
    Timeline,
    create_timeline,
)
from timetoalign.timelines.factory import (
    _infer_timeline_class,
    create_timeline_from_event_data,
    mint_timeline_id,
)

if TYPE_CHECKING:
    pass


def _child_names(timeline: Timeline) -> list[str]:
    """The names of a timeline's children, in child order."""
    return [timeline.get_child(child_id).name for child_id in timeline.list_children()]


def _child_named(timeline: Timeline, name: str) -> Timeline:
    """The one child of *timeline* named *name*; child ids are minted."""
    (child,) = [
        timeline.get_child(child_id)
        for child_id in timeline.list_children()
        if timeline.get_child(child_id).name == name
    ]
    return child


def _digest(path: Path) -> str:
    """The SHA-256 digest of the file's bytes."""
    return hashlib.sha256(path.read_bytes()).hexdigest()


# region Test Helper: DictStore


@dataclass
class DictStore(EventStore):
    """Simple multi-data store for testing.

    Implements EventStore protocol with a dict of name -> EventData.
    """

    _data: dict[str, EventData]

    def __init__(self, data: dict[str, EventData]) -> None:
        """Initialize DictStore."""
        self._data = data

    def __iter__(self) -> Iterator[EventData]:
        """Iterate over data."""
        yield from self._data.values()

    def items(self) -> Iterator[tuple[str, EventData]]:
        """Iterate over (name, data) pairs."""
        yield from self._data.items()

    def keys(self) -> tuple[str, ...]:
        """Return data names."""
        return tuple(self._data.keys())

    def __getitem__(self, name: str) -> EventData:
        """Get data by name."""
        return self._data[name]

    def __len__(self) -> int:
        """Return number of data."""
        return len(self._data)

    def __contains__(self, name: object) -> bool:
        """Check if name is in data."""
        return name in self._data


# endregion


class TestInferTimelineClass:
    """Tests for _infer_timeline_class helper."""

    def test_logical_discrete(self):
        """Ticks with int -> DiscreteLogicalTimeline."""
        cls = _infer_timeline_class(TimeUnit.ticks, NumberType.int)
        assert cls is DiscreteLogicalTimeline

    def test_logical_continuous_float(self):
        """Quarters with float -> ContinuousLogicalTimeline."""
        cls = _infer_timeline_class(TimeUnit.quarters, NumberType.float)
        assert cls is ContinuousLogicalTimeline

    def test_logical_continuous_fraction(self):
        """Quarters with fraction -> ContinuousLogicalTimeline."""
        cls = _infer_timeline_class(TimeUnit.quarters, NumberType.fraction)
        assert cls is ContinuousLogicalTimeline

    def test_physical_continuous(self):
        """Seconds with float -> ContinuousPhysicalTimeline."""
        cls = _infer_timeline_class(TimeUnit.seconds, NumberType.float)
        assert cls is ContinuousPhysicalTimeline


class TestCreateTimelineFromEventData:
    """Tests for create_timeline with EventData source (single data).

    Since EventData is a single data source, events should be placed
    directly on the timeline (no children).
    """

    @pytest.fixture
    def sample_data(self) -> EventData:
        """EventData with sample events."""
        return EventData.from_dicts(
            [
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
                    "instant": 480,
                },
            ],
            unit=TimeUnit.ticks,
        )

    def test_creates_timeline_with_events_directly(self, sample_data: EventData):
        """Single data source: events are placed directly on timeline (no children)."""
        timeline = create_timeline(sample_data, uid="test")

        assert timeline.id == "test"
        # No children for single data source
        assert timeline.n_children == 0
        # Events are directly on the timeline
        # Exact count: 2 events
        assert timeline.n_events == 2

    def test_timeline_has_correct_length(self, sample_data: EventData):
        """Timeline length matches max event coordinate."""
        timeline = create_timeline(sample_data)

        # Events go from 0 to 480
        assert timeline.length.value == 480

    def test_flatten_mode_same_as_default(self, sample_data: EventData):
        """flatten=True behaves same as default for single data source."""
        timeline_default = create_timeline(sample_data)
        timeline_flatten = create_timeline(sample_data, flatten=True)

        assert timeline_default.n_children == timeline_flatten.n_children == 0
        assert timeline_default.n_events == timeline_flatten.n_events == 2


class TestCreateTimelineFromStore:
    """Tests for create_timeline with EventStore source.

    SingleStore has 1 data source -> events directly on timeline (no children).
    DictStore with 2+ data sources -> children created for each.
    """

    @pytest.fixture
    def single_store(self) -> SingleStore:
        """SingleStore with one data source (notes)."""
        data = EventData.from_dicts(
            [
                {
                    "id": "n1",
                    "temporal_type": "interval",
                    "event_type": "Note",
                    "start": 0,
                    "end": 480,
                },
                {
                    "id": "n2",
                    "temporal_type": "interval",
                    "event_type": "Note",
                    "start": 480,
                    "end": 960,
                },
                {
                    "id": "r1",
                    "temporal_type": "interval",
                    "event_type": "Rest",
                    "start": 960,
                    "end": 1440,
                },
            ],
            unit=TimeUnit.ticks,
        )
        return SingleStore(data, name="notes")

    @pytest.fixture
    def multi_store(self) -> DictStore:
        """DictStore with multiple data sources."""
        notes = EventData.from_dicts(
            [
                {
                    "id": "n1",
                    "temporal_type": "interval",
                    "event_type": "Note",
                    "start": 0,
                    "end": 480,
                },
                {
                    "id": "n2",
                    "temporal_type": "interval",
                    "event_type": "Note",
                    "start": 480,
                    "end": 960,
                },
            ],
            unit=TimeUnit.ticks,
        )
        measures = EventData.from_dicts(
            [
                {
                    "id": "m1",
                    "temporal_type": "interval",
                    "event_type": "Measure",
                    "start": 0,
                    "end": 1920,
                },
            ],
            unit=TimeUnit.ticks,
        )

        return DictStore({"notes": notes, "measures": measures})

    def test_single_store_no_children(self, single_store: SingleStore):
        """SingleStore (1 data source): events directly on timeline, no children."""
        timeline = create_timeline(single_store, uid="test")

        assert timeline.id == "test"
        # SingleStore has 1 data source -> no children
        assert timeline.n_children == 0
        # Events directly on timeline: 3 events
        assert timeline.n_events == 3

    def test_multi_store_creates_children(self, multi_store: DictStore):
        """DictStore (2 data sources): children created at offset 0."""
        timeline = create_timeline(multi_store, uid="test")

        assert timeline.id == "test"
        # DictStore has 2 data sources -> 2 children
        assert timeline.n_children == 2
        assert "notes" in _child_names(timeline)
        assert "measures" in _child_names(timeline)

    def test_store_filters_applied(self, single_store: SingleStore):
        """store_filters excludes filtered events (single store case)."""
        timeline = create_timeline(
            single_store,
            store_filters={"notes": {"event_type": "Note"}},
        )

        # Single store: events directly on timeline, no children
        assert timeline.n_children == 0
        # Exact count: 2 notes, rest excluded
        assert timeline.n_events == 2

    def test_store_filters_on_multi_store(self, multi_store: DictStore):
        """store_filters work on multi-store (children case)."""
        timeline = create_timeline(
            multi_store,
            store_filters={"notes": {"event_type": "Note"}},
        )

        # Multi-store: children created
        child = _child_named(timeline, "notes")
        # Exact count: 2 notes (all notes pass filter)
        assert child.n_events == 2

    def test_store_surface_places_single_store_events_directly(
        self, single_store: SingleStore
    ) -> None:
        """A one-data store returns its discrete logical events without children."""
        timeline = single_store.create_timeline()

        assert type(timeline) is DiscreteLogicalTimeline
        assert timeline.n_children == 0
        assert timeline.n_events == 3

    def test_store_surface_creates_named_children_for_multiple_data(
        self, multi_store: DictStore
    ) -> None:
        """A multi-data store retains each named event table as a child."""
        timeline = multi_store.create_timeline()

        assert type(timeline) is DiscreteLogicalTimeline
        assert timeline.n_children == 2
        assert _child_names(timeline) == ["notes", "measures"]
        assert _child_named(timeline, "notes").n_events == 2
        assert _child_named(timeline, "measures").n_events == 1

    def test_store_surface_include_filter_selects_one_data_table(
        self, multi_store: DictStore
    ) -> None:
        """Selecting one source converts its events into the direct timeline payload."""
        timeline = multi_store.create_timeline(include_stores=["notes"])

        assert type(timeline) is DiscreteLogicalTimeline
        assert timeline.n_children == 0
        assert timeline.n_events == 2


class TestStoresOfTwoNumberTypes:
    """Stores of one unit and two number types make no timeline.

    A child has its parent's number type and a timeline's rows lie on its
    axis: the factory refuses a store of another number type, merged
    (``flatten``, ``group_by``) or as a child, and never casts it.
    """

    @pytest.fixture
    def store(self) -> DictStore:
        return DictStore({"thirds": self._thirds(), "decimals": self._decimals()})

    @staticmethod
    def _thirds() -> EventData:
        return EventData.from_dicts(
            [
                {
                    "id": "a",
                    "event_type": "Note",
                    "start": Fraction(1, 3),
                    "end": Fraction(2, 3),
                }
            ],
            TimeUnit.quarters,
            NumberType.fraction,
        )

    @staticmethod
    def _decimals() -> EventData:
        return EventData.from_dicts(
            [{"id": "b", "event_type": "Beat", "instant": 0.75}],
            TimeUnit.quarters,
            NumberType.float,
        )

    @staticmethod
    def _starts(timeline: Timeline) -> list[tuple[str, Fraction]]:
        events = timeline.get_events()
        return list(zip(events.column_values("id"), events.column_values("start")))

    REFUSAL = (
        "The store 'decimals' lies on quarters in float, but the timeline made of "
        "the stores on quarters in fraction: the stores of one timeline share its "
        "unit and number type. Cast the store first (EventData.to_number_type), or "
        "make a timeline of it alone."
    )

    @pytest.mark.parametrize(
        "options",
        [{"flatten": True}, {"group_by": "event_type"}, {}],
        ids=["flattened", "grouped", "a-child-per-store"],
    )
    def test_a_store_of_another_number_type_is_refused(
        self, store: DictStore, options: dict[str, Any]
    ) -> None:
        with pytest.raises(ValueError) as refusal:
            create_timeline(store, uid="t", **options)

        assert str(refusal.value) == self.REFUSAL

    def test_the_store_cast_first_joins(self) -> None:
        store = DictStore(
            {
                "thirds": self._thirds(),
                "decimals": self._decimals().to_number_type("fraction"),
            }
        )

        timeline = create_timeline(store, uid="t", flatten=True)

        assert timeline.number_type is NumberType.fraction
        assert timeline.n_children == 0
        assert self._starts(timeline) == [
            ("a", Fraction(1, 3)),
            ("b", Fraction(3, 4)),
        ]
        assert timeline.length.value == Fraction(3, 4)

    def test_rows_on_another_axis_are_refused(self, store: DictStore) -> None:
        timeline = ContinuousLogicalTimeline(
            length=1, unit="quarters", number_type="fraction", uid="clt_x"
        )

        with pytest.raises(ValueError) as refusal:
            timeline._replace_events(store["decimals"])

        assert str(refusal.value) == (
            "the rows of timeline 'clt_x' lie on its axis, quarters in fraction; "
            "these lie on quarters in float"
        )
        assert len(timeline.events) == 0


class TestFactoryMinting:
    """Timeline IDs come from the call's minter; events keep their IDs."""

    @staticmethod
    def _data(*ids: str, event_type: str = "Note") -> EventData:
        return EventData.from_dicts(
            [
                {"id": event_id, "event_type": event_type, "start": index}
                for index, event_id in enumerate(ids)
            ],
            TimeUnit.quarters,
        )

    def _store(self) -> DictStore:
        return DictStore(
            {
                "notes": self._data("n1", "n2"),
                "measures": self._data("m1", event_type="Measure"),
            }
        )

    @staticmethod
    def _ids(minter: IdMinter, count: int) -> list[str]:
        return [mint_timeline_id(TimeUnit.quarters, minter) for _ in range(count)]

    @staticmethod
    def _tree(timeline: Timeline) -> list[str]:
        return [timeline.id, *timeline.list_children()]

    def test_single_store_takes_the_first_id(self) -> None:
        timeline = create_timeline(self._data("n1"), minter=IdMinter(4))
        assert self._tree(timeline) == self._ids(IdMinter(4), 1)
        assert timeline.id.startswith("clt_")

    def test_parent_then_children_in_store_order(self) -> None:
        timeline = create_timeline(self._store(), minter=IdMinter(4))
        expected = self._ids(IdMinter(4), 3)
        assert self._tree(timeline) == expected
        assert _child_names(timeline) == ["notes", "measures"]

    def test_grouped_children_in_group_value_order(self) -> None:
        store = DictStore(
            {
                "all": self._data("n1", "n2").concat(
                    self._data("m1", event_type="Measure")
                )
            }
        )
        timeline = create_timeline(store, group_by="event_type", minter=IdMinter(4))
        assert self._tree(timeline) == self._ids(IdMinter(4), 3)
        assert _child_names(timeline) == ["Measure", "Note"]

    def test_given_uid_is_kept_and_the_children_are_minted(self) -> None:
        timeline = create_timeline(self._store(), uid="score", minter=IdMinter(4))
        assert self._tree(timeline) == ["score", *self._ids(IdMinter(4), 2)]

    def test_one_seed_twice_gives_equal_ids(self) -> None:
        first = create_timeline(self._store(), minter=IdMinter(9))
        second = create_timeline(self._store(), minter=IdMinter(9))
        assert self._tree(first) == self._tree(second)

    def test_without_a_minter_the_data_seeds_the_ids(self) -> None:
        first = self._tree(create_timeline(self._store()))
        second = self._tree(create_timeline(self._store()))
        assert len({*first, *second}) == 6
        reset_content_minters()
        assert self._tree(create_timeline(self._store())) == first

    def test_event_data_create_timeline_takes_a_minter(self) -> None:
        timeline = create_timeline_from_event_data(self._data("n1"), minter=IdMinter(4))
        assert timeline.id == self._ids(IdMinter(4), 1)[0]

    def test_a_role_leads_the_id(self) -> None:
        expected = IdMinter(4).mint("clt")
        assert mint_timeline_id(TimeUnit.quarters, IdMinter(4), role="score") == (
            f"score:{expected}"
        )

    def test_events_keep_their_ids(self) -> None:
        timeline = create_timeline(self._store(), uid="score")
        assert _child_named(timeline, "notes").get_events().column_values("id") == [
            "n1",
            "n2",
        ]
        flat = create_timeline(self._store(), uid="flat", flatten=True)
        assert flat.get_events().column_values("id") == ["n1", "n2", "m1"]

    def test_one_event_id_in_two_merged_stores_is_refused(self) -> None:
        store = DictStore({"a": self._data("x"), "b": self._data("x")})
        with pytest.raises(
            ValueError,
            match=r"Event id 'x' is given to 2 events joining timeline 'flat'",
        ):
            create_timeline(store, uid="flat", flatten=True)


class TestCreateTimelineIncludeExclude:
    """Tests for include_stores and exclude_stores parameters."""

    @pytest.fixture
    def multi_store(self) -> DictStore:
        """DictStore with multiple data sources for filtering tests."""
        notes = EventData.from_dicts(
            [
                {
                    "id": "n1",
                    "temporal_type": "interval",
                    "event_type": "Note",
                    "start": 0,
                    "end": 480,
                },
            ],
            unit=TimeUnit.ticks,
        )
        measures = EventData.from_dicts(
            [
                {
                    "id": "m1",
                    "temporal_type": "interval",
                    "event_type": "Measure",
                    "start": 0,
                    "end": 1920,
                },
            ],
            unit=TimeUnit.ticks,
        )
        controls = EventData.from_dicts(
            [
                {
                    "id": "c1",
                    "temporal_type": "instant",
                    "event_type": "Tempo",
                    "instant": 0,
                },
            ],
            unit=TimeUnit.ticks,
        )

        return DictStore({"notes": notes, "measures": measures, "controls": controls})

    def test_include_stores_limits_children(self, multi_store: DictStore):
        """include_stores only includes specified data."""
        timeline = create_timeline(
            multi_store,
            include_stores=["notes", "measures"],
        )

        # Only notes and measures included
        assert timeline.n_children == 2
        assert "notes" in _child_names(timeline)
        assert "measures" in _child_names(timeline)
        assert "controls" not in _child_names(timeline)

    def test_exclude_stores_removes_children(self, multi_store: DictStore):
        """exclude_stores removes specified data."""
        timeline = create_timeline(
            multi_store,
            exclude_stores=["controls"],
        )

        # Controls excluded
        assert "notes" in _child_names(timeline)
        assert "measures" in _child_names(timeline)
        assert "controls" not in _child_names(timeline)

    def test_empty_after_filtering_raises(self, multi_store: DictStore):
        """ValueError if all data filtered out."""
        with pytest.raises(ValueError, match="No data"):
            create_timeline(
                multi_store,
                include_stores=["nonexistent"],
            )


class TestCreateTimelineErrors:
    """Tests for error handling in create_timeline."""

    def test_invalid_source_type_raises(self):
        """TypeError for unsupported source type."""
        with pytest.raises(TypeError, match="must be EventStore"):
            create_timeline("invalid")  # type: ignore[arg-type]


class TestEventDataCreateTimeline:
    """Tests for EventData.create_timeline() method."""

    @pytest.fixture
    def sample_data(self) -> EventData:
        """EventData for testing."""
        return EventData.from_dicts(
            [
                {
                    "id": "n1",
                    "temporal_type": "interval",
                    "event_type": "Note",
                    "start": 0,
                    "end": 480,
                },
                {
                    "id": "n2",
                    "temporal_type": "interval",
                    "event_type": "Note",
                    "start": 480,
                    "end": 960,
                },
                {
                    "id": "r1",
                    "temporal_type": "interval",
                    "event_type": "Rest",
                    "start": 960,
                    "end": 1440,
                },
            ],
            unit=TimeUnit.ticks,
        )

    def test_creates_timeline_directly(self, sample_data: EventData):
        """create_timeline creates timeline with data's events."""
        timeline = sample_data.create_timeline(uid="direct")

        assert timeline.id == "direct"
        # Exact count: 3 events (2 notes + 1 rest)
        assert timeline.n_events == 3

    def test_with_filters(self, sample_data: EventData):
        """create_timeline with filters excludes filtered events."""
        timeline = sample_data.create_timeline(
            uid="filtered",
            filters={"event_type": "Note"},
        )

        # Exact count: 2 notes only
        assert timeline.n_events == 2

    def test_infers_correct_timeline_class(self, sample_data: EventData):
        """create_timeline creates appropriate timeline subclass."""
        timeline = sample_data.create_timeline()

        # ticks -> DiscreteLogicalTimeline
        assert isinstance(timeline, DiscreteLogicalTimeline)

    def test_seconds_data_creates_physical_timeline(self):
        """Seconds data creates ContinuousPhysicalTimeline."""
        data = EventData.from_dicts(
            [
                {
                    "id": "e1",
                    "temporal_type": "instant",
                    "event_type": "Beat",
                    "instant": 0.0,
                },
            ],
            unit=TimeUnit.seconds,
        )

        timeline = data.create_timeline()

        assert isinstance(timeline, ContinuousPhysicalTimeline)


class TestTimelineChildrenStructure:
    """Tests for timeline structure with children.

    Uses DictStore (multi-data) to test parent-child relationships.
    SingleStore results in no children (events directly on timeline).
    """

    @pytest.fixture
    def multi_store(self) -> DictStore:
        """DictStore with notes and measures for children testing."""
        notes = EventData.from_dicts(
            [
                {
                    "id": "n1",
                    "temporal_type": "interval",
                    "event_type": "Note",
                    "start": 0,
                    "end": 100,
                },
                {
                    "id": "n2",
                    "temporal_type": "interval",
                    "event_type": "Note",
                    "start": 100,
                    "end": 200,
                },
            ],
            unit=TimeUnit.ticks,
        )
        measures = EventData.from_dicts(
            [
                {
                    "id": "m1",
                    "temporal_type": "interval",
                    "event_type": "Measure",
                    "start": 0,
                    "end": 400,
                },
            ],
            unit=TimeUnit.ticks,
        )

        return DictStore({"notes": notes, "measures": measures})

    def test_parent_length_equals_max_child(self, multi_store: DictStore):
        """Parent timeline length is max of children lengths."""
        timeline = multi_store.create_timeline()

        # Measures end at 400, so parent length should be exactly 400
        assert timeline.length.value == 400

    def test_children_locked_after_addition(self, multi_store: DictStore):
        """Children are locked after being added to parent."""
        timeline = multi_store.create_timeline()

        child = _child_named(timeline, "notes")
        assert child.is_locked

    def test_children_maintain_own_coordinates(self, multi_store: DictStore):
        """Children maintain their own 0-based coordinate system."""
        timeline = multi_store.create_timeline()

        child = _child_named(timeline, "notes")

        # Child's origin is always 0
        assert child.origin.value == 0

        # Child's events start at their original coordinates
        events = list(child.events)
        first_event = events[0]
        assert first_event["start"]["value"] == 0

    def test_single_store_no_children(self):
        """SingleStore (1 data) puts events directly on timeline, no children."""
        data = EventData.from_dicts(
            [
                {
                    "id": "n1",
                    "temporal_type": "interval",
                    "event_type": "Note",
                    "start": 0,
                    "end": 100,
                },
            ],
            unit=TimeUnit.ticks,
        )
        store = SingleStore(data, name="notes")
        timeline = store.create_timeline()

        # SingleStore: no children, events directly on timeline
        assert timeline.n_children == 0
        assert timeline.n_events == 1
        assert timeline.length.value == 100


class TestTimelinesHoldTheirOwnEvents:
    """A timeline made from an EventData holds its own EventData."""

    @pytest.mark.parametrize("make", ["create_timeline", "from_event_data"])
    def test_adding_to_one_timeline_changes_no_other(self, make):
        source = EventData.from_dicts(
            [{"id": "e1", "event_type": "Beat", "instant": 1}], TimeUnit.quarters
        )
        if make == "create_timeline":
            a, b = source.create_timeline(), source.create_timeline()
        else:
            a = ContinuousLogicalTimeline.from_event_data(source)
            b = ContinuousLogicalTimeline.from_event_data(source)

        a.add_events([{"id": "e2", "event_type": "Beat", "instant": 2}])

        assert (a.n_events, b.n_events, len(source)) == (2, 1, 1)
        assert a.events is not b.events
        assert all(events is not source for events in (a.events, b.events))

    @pytest.mark.parametrize("make", ["create_timeline", "from_event_data"])
    def test_the_timeline_keeps_the_class_and_state_of_its_source(self, make):
        rows = NoteEventData.from_dicts(
            [{"id": "n1", "event_type": "Note", "start": 0, "end": 1, "midi": 60}],
            TimeUnit.quarters,
        )
        source = NoteEventData(rows.table, rows.unit, rows.number_type, has_rests=True)
        if make == "create_timeline":
            timeline = source.create_timeline()
        else:
            timeline = ContinuousLogicalTimeline.from_event_data(source)

        for events in (timeline.events, source.filter(event_type="Note")):
            assert type(events) is NoteEventData
            assert events.has_rests is True


class TestGroupedTimelinesKeepTheirParses:
    """A timeline split by ``group_by`` keeps each loaded row's parse and locator.

    The expected values are read off the files the test writes: the
    parse's source is the file's path and its digest the SHA-256 of
    its bytes; the CSV row ``i`` stands at ``row=i``.
    """

    @staticmethod
    def _write(path: Path, images: list[str]) -> Path:
        rows = "".join(
            f"{i}.0,{i}.5,{image}\n" for i, image in enumerate(images, start=1)
        )
        path.write_text(f"start,end,image\n{rows}", encoding="utf-8")
        return path

    @staticmethod
    def _rows_of(
        timeline: Timeline, child: Timeline
    ) -> list[tuple[str, list[dict[str, str]]]]:
        """The (source, locator) of each registry row of *child*, in row order."""
        sources = {item.id: item.source for item in timeline.registry.parses}
        table = timeline.registry.table
        return [
            (sources[row["parse_id"]], row["locator"])
            for row in table.to_pylist()
            if row["timeline_id"] == child.id
        ]

    @staticmethod
    def _identity(timeline: Timeline) -> list[tuple[str, str]]:
        """The family's parses, each by its source and its digest."""
        return [
            (item.source, item.source_integrity["digest"])
            for item in timeline.registry.parses
        ]

    def test_one_file(self, tmp_path: Path) -> None:
        path = self._write(tmp_path / "events.csv", ["a.png", "b.png", "a.png"])
        timeline = create_timeline(CsvLoader().load(path), group_by="image")

        assert _child_names(timeline) == ["a.png", "b.png"]
        source = str(path)
        assert self._rows_of(timeline, _child_named(timeline, "a.png")) == [
            (source, steps("row=0")),
            (source, steps("row=2")),
        ]
        assert self._rows_of(timeline, _child_named(timeline, "b.png")) == [
            (source, steps("row=1"))
        ]
        assert self._identity(timeline) == [(source, _digest(path))]

    def test_two_files(self, tmp_path: Path) -> None:
        one = self._write(tmp_path / "one.csv", ["a.png", "b.png"])
        two = self._write(tmp_path / "two.csv", ["a.png"])
        timeline = create_timeline(CsvLoader().load(one, two), group_by="image")

        a, b = _child_named(timeline, "a.png"), _child_named(timeline, "b.png")
        assert self._rows_of(timeline, a) == [
            (str(one), steps("row=0")),
            (str(two), steps("row=0")),
        ]
        assert self._rows_of(timeline, b) == [(str(one), steps("row=1"))]
        assert self._identity(timeline) == [
            (str(one), _digest(one)),
            (str(two), _digest(two)),
        ]
