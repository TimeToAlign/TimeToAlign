"""MatchClaims and events on virtual timelines (see README, *Virtual Timelines
Holding MatchClaims and Events*).
"""

from __future__ import annotations

import copy
from fractions import Fraction
from pathlib import Path
from typing import Any

import pyarrow as pa
import pyarrow.parquet as pq
import pytest
import timetoshare
from timetoshare.tables import (
    CHUNK_SENTINEL,
    MATCH_CLAIM_SCHEMA,
    number_cell,
    package_problems,
)

from timetoalign.alignment import AlignmentBundle, MatchClaimField, Package
from timetoalign.core import Coordinate, Duration, IdCoordinate, Interval, TimeUnit
from timetoalign.core.enums import FlowConvention, NumberType
from timetoalign.maps import FloatingMeasureMap, LinearMap
from timetoalign.storage import Parse
from timetoalign.timelines import (
    ContinuousLogicalTimeline,
    ContinuousPhysicalTimeline,
    DiscretePhysicalTimeline,
    MeasureMap,
    Timeline,
    TimelineGroup,
)
from timetoalign.timelines.flow import VirtualMember, VirtualTimeline
from timetoalign.timelines.flowcontrol import Jump, JumpDestination, JumpTarget

Q = TimeUnit.quarters
SAMPLES = TimeUnit.samples
SECONDS = TimeUnit.seconds
MEASURES = TimeUnit.floating_measures


def q(value: Any) -> Coordinate:
    return Coordinate(Fraction(value), Q)


def smp(value: int) -> Coordinate:
    return Coordinate(value, SAMPLES)


# region Fixtures


def _performance() -> tuple[ContinuousLogicalTimeline, AlignmentBundle]:
    """The score with its virtual timeline ``played`` (a [0, 16) twice, then
    b [16, 24): 40 quarters) and a recording of 1764000 samples, both roots
    in the bundle ``performance``."""
    score = ContinuousLogicalTimeline(length=24, uid="score")
    a = score.create_region(0, 16, id="a")
    b = score.create_region(16, 24, id="b")
    score.create_virtual_timeline(
        score.create_flow_map([a, a, b], id="twice"), id="played"
    )
    recording = DiscretePhysicalTimeline(length=1764000, uid="recording")
    bundle = AlignmentBundle(id="performance")
    bundle.add_timeline(score)
    bundle.add_timeline(recording)
    return score, bundle


#: The start anchors (``played`` ↔ ``recording``).
ANCHORS = [(Fraction(0), 0), (Fraction(16), 705600), (Fraction(32), 1411200)]

#: Positions on ``played`` and on ``recording`` the anchors relate.
STAMPS = [
    (Fraction(0), 0),
    (Fraction(8), 352800),
    (Fraction(16), 705600),
    (Fraction(24), 1058400),
    (Fraction(32), 1411200),
]


def _cell(value: Any, unit: str, number_type: str) -> dict[str, Any]:
    return {**number_cell(value, number_type), "unit": unit, "number_type": number_type}


def _claim_table(
    anchors: list[tuple[Any, Any]],
    *,
    timeline: str = "played",
    unit: str = "quarters",
    number_type: str = "fraction",
    other: tuple[str, str, str] = ("recording", "samples", "int"),
) -> pa.Table:
    """MatchClaims between *timeline* and *other* in the package form,
    ``CHUNK_SENTINEL`` on both sides, IDs ``claim_0`` … in order."""
    other_id, other_unit, other_type = other
    rows = [
        {
            "timeline_a_id": timeline,
            "timeline_b_id": other_id,
            "start_anchor": {
                "coordinate_a": _cell(a, unit, number_type),
                "coordinate_b": _cell(b, other_unit, other_type),
            },
            "end_anchor": None,
            "is_synchronous": True,
            "provenance": None,
            "certainty": None,
            "event_a_id": CHUNK_SENTINEL,
            "event_a_name": None,
            "event_b_id": CHUNK_SENTINEL,
            "event_b_name": None,
            "id": f"claim_{index}",
        }
        for index, (a, b) in enumerate(anchors)
    ]
    return pa.Table.from_pylist(rows, schema=MATCH_CLAIM_SCHEMA)


PARSE = Parse(
    id="parse_chords",
    parser="ChordReader",
    parser_version="1",
    date="2026-11-28T00:00:00Z",
)

#: The chords: ID, start, duration, the raw ``chord`` field, locator.
CHORDS = [
    ("chord_1", Fraction(0), Fraction(16), "I", [{"name": "row", "value": "1"}]),
    ("chord_2", Fraction(16), Fraction(16), "I", [{"name": "row", "value": "2"}]),
    ("chord_3", Fraction(32), Fraction(8), "V7", [{"name": "row", "value": "3"}]),
]


def _add_chords(bundle: AlignmentBundle) -> list[str]:
    return bundle.get_timeline("played").add_events(
        [
            {
                "id": event_id,
                "event_type": "Chord",
                "start": start,
                "duration": duration,
                "chord": chord,
                "parse_id": PARSE.id,
                "locator": locator,
            }
            for event_id, start, duration, chord, locator in CHORDS
        ],
        parses=[PARSE],
    )


def _held(bundle: AlignmentBundle) -> AlignmentBundle:
    """*bundle* with the chords, the anchors and the Projection standing
    for the Onset ``onset_16`` of the recording on ``played`` at 16."""
    _add_chords(bundle)
    bundle.add_match_claim_field(
        MatchClaimField.from_package_table(_claim_table(ANCHORS))
    )
    bundle.get_timeline("recording").add_events(
        [{"id": "onset_16", "event_type": "Onset", "start": 705600}]
    )
    bundle.create_match_claims(
        [({"start": Fraction(16)}, "played", "onset_16", "recording")]
    )
    return bundle


def _events(timeline: Any) -> list[tuple[str, str, Coordinate, Duration | None]]:
    """Each event of *timeline*: ID, type, start, duration, on its own axis."""
    events = timeline.get_events()
    starts, durations = events.get_start_field(), events.get_duration_field()
    table = events.table
    return [
        (
            table.column("id")[index].as_py(),
            table.column("event_type")[index].as_py(),
            starts[index],
            durations[index] if table.column("duration")[index].is_valid else None,
        )
        for index in range(table.num_rows)
    ]


def _chords(timeline: Any) -> dict[str, Any]:
    """The raw ``chord`` field of each event of *timeline*, by ID."""
    table = timeline.get_events().table
    return dict(zip(table.column("id").to_pylist(), table.column("chord").to_pylist()))


def _stamps(bundle: AlignmentBundle) -> list[tuple[dict[str, Any], dict[str, Any]]]:
    return [
        (
            bundle.get_matchstamp_at(played, "played").coordinates,
            bundle.get_matchstamp_at(samples, "recording").coordinates,
        )
        for played, samples in STAMPS
    ]


def _expected_stamps() -> list[tuple[dict[str, Any], dict[str, Any]]]:
    return [
        (
            {"played": q(played), "recording": smp(samples)},
            {"recording": smp(samples), "played": q(played)},
        )
        for played, samples in STAMPS
    ]


def _registry_rows(path: Path, timeline_id: str) -> list[tuple[Any, ...]]:
    rows = pq.read_table(path).to_pylist()
    return [
        (
            row["id"],
            row["kind"],
            row["location"],
            row["timeline_id"],
            row["unit"],
            row["number_type"],
            row["start"],
            row["duration"],
            row["parse_id"],
        )
        for row in rows
        if row["timeline_id"] == timeline_id and row["start"] is not None
    ]


# endregion


# region MatchClaims


class TestMatchClaims:
    """A virtual timeline is a known timeline of the bundle."""

    def test_the_bundle_knows_it_as_its_one_object(self) -> None:
        score, bundle = _performance()
        assert list(bundle._known_timelines()) == ["score", "recording", "played"]
        member = bundle.get_timeline("played")
        assert isinstance(member, VirtualMember)
        assert member is score.get_virtual_timeline("played").as_member(score)
        assert list(bundle.timelines) == ["score", "recording"]

    def test_claims_from_the_package_table(self) -> None:
        _score, bundle = _performance()
        bundle.add_match_claim_field(
            MatchClaimField.from_package_table(_claim_table(ANCHORS))
        )
        held = bundle.get_match_claims(timeline_id="played")
        assert [claim.id for claim in held] == ["claim_0", "claim_1", "claim_2"]
        assert {(claim.timeline_a_id, claim.timeline_b_id) for claim in held} == {
            ("played", "recording")
        }
        assert _stamps(bundle) == _expected_stamps()
        for from_played, from_recording in _stamps(bundle):
            for coordinates in (from_played, from_recording):
                assert type(coordinates["played"].value) is Fraction
                assert type(coordinates["recording"].value) is int

    def test_claims_from_positions(self) -> None:
        _score, bundle = _performance()
        claims = bundle.create_match_claims(
            [
                ({"start": played}, "played", {"start": samples}, "recording")
                for played, samples in ANCHORS
            ]
        )
        assert [(c.event_a_id, c.event_b_id) for c in claims] == [
            (CHUNK_SENTINEL, CHUNK_SENTINEL)
        ] * 3
        assert _stamps(bundle) == _expected_stamps()

    @pytest.mark.parametrize(
        ("unit", "number_type", "value"),
        [("seconds", "float", 1.0), ("quarters", "float", 16.0)],
    )
    def test_a_coordinate_off_its_axis_is_refused_as_on_a_timeline(
        self, unit: str, number_type: str, value: float
    ) -> None:
        refusals = []
        for timeline in ("played", "score"):
            _score, bundle = _performance()
            table = _claim_table(
                [(value, 705600)], timeline=timeline, unit=unit, number_type=number_type
            )
            with pytest.raises(ValueError) as raised:
                bundle.add_match_claim_field(MatchClaimField.from_package_table(table))
            refusals.append(str(raised.value).replace(f"'{timeline}'", "'X'"))
            assert len(bundle.match_claim_table) == 0
        assert refusals[0] == refusals[1]
        assert refusals[0] == (
            f"Row 0 start_anchor.coordinate_a is in {unit} ({number_type}), but "
            "timeline 'X' counts in quarters (fraction): a MatchClaim's coordinates "
            "are on its timelines' own axes. Convert a position through the "
            "timeline's C-Map before the MatchClaim is made."
        )

    def test_a_position_in_another_unit_is_refused_as_on_a_timeline(self) -> None:
        _score, bundle = _performance()
        with pytest.raises(ValueError) as raised:
            bundle.create_match_claims(
                [
                    (
                        {"start": Coordinate(1.0, SECONDS)},
                        "played",
                        {"start": 0},
                        "recording",
                    )
                ]
            )
        assert str(raised.value) == (
            "No C-Map available to convert coordinate from unit 'seconds' to "
            "'quarters' on timeline 'played'"
        )


# endregion


# region Events


class TestEvents:
    """A virtual timeline holds events of any type, on its own axis."""

    def test_chords_on_the_virtual_axis(self) -> None:
        _score, bundle = _performance()
        assert _add_chords(bundle) == ["chord_1", "chord_2", "chord_3"]
        played = bundle.get_timeline("played")
        assert _events(played) == [
            (event_id, "Chord", q(start), Duration(duration, Q))
            for event_id, start, duration, _chord, _locator in CHORDS
        ]
        assert played.get_events().table.column("chord").to_pylist() == ["I", "I", "V7"]
        assert played.get_timestamp_for("chord_3").axis == Interval(
            start=q(32), end=q(40)
        )
        assert bundle.get_matchstamp_for("chord_3").coordinates == {"played": q(32)}

    def test_the_bundle_registry_holds_them_on_the_virtual_axis(self) -> None:
        _score, bundle = _performance()
        _add_chords(bundle)
        rows = [
            (
                r["id"],
                r["kind"],
                r["timeline_id"],
                r["unit"],
                r["number_type"],
                r["parse_id"],
            )
            for r in bundle.registry.table.to_pylist()
        ]
        assert rows == [
            (event_id, "Chord", "played", "quarters", "fraction", "parse_chords")
            for event_id, *_ in CHORDS
        ]

    def test_an_event_s_matchstamp_reaches_the_recording(self) -> None:
        _score, bundle = _performance()
        _add_chords(bundle)
        bundle.add_match_claim_field(
            MatchClaimField.from_package_table(_claim_table(ANCHORS))
        )
        assert bundle.get_matchstamp_for("chord_3").coordinates == {
            "played": q(32),
            "recording": smp(1411200),
        }
        assert bundle.get_matchstamp_for("chord_2").coordinates == {
            "played": q(16),
            "recording": smp(705600),
        }

    def test_a_projection_on_the_virtual_timeline(self) -> None:
        _score, bundle = _performance()
        held = _held(bundle)
        played = held.get_timeline("played")
        (projection,) = [
            row
            for row in played.registry.table.to_pylist()
            if row["kind"] == "Projection"
        ]
        assert projection["timeline_id"] == "played"
        assert projection["projection_of"] == {
            "timeline_id": "recording",
            "event_id": "onset_16",
        }
        assert played.get_coordinate_for(projection["id"], format="coordinate") == q(16)

    def test_the_length_is_the_one_its_map_gives(self) -> None:
        _score, bundle = _performance()
        played = bundle.get_timeline("played")
        late = [{"id": "late", "event_type": "Chord", "start": 38, "duration": 4}]
        with pytest.raises(ValueError) as raised:
            played.add_events(late)
        assert str(raised.value) == (
            "virtual timeline 'played' ends at 40 quarters, the length its map "
            "gives: nothing on it can end at 42"
        )
        with pytest.raises(ValueError) as raised:
            played.add_events(late, allow_expansion=True)
        assert str(raised.value) == (
            "the length of virtual timeline 'played' is the length its map gives; "
            "adding events never extends it"
        )
        assert played.n_events == 0
        assert played.length == q(40)

    def test_a_chunk_side_past_the_length_is_refused(self) -> None:
        _score, bundle = _performance()
        with pytest.raises(ValueError) as raised:
            bundle.create_match_claims(
                [({"start": 42}, "played", {"start": 0}, "recording")]
            )
        assert str(raised.value) == (
            "Pair 0: the side on timeline 'played' reaches 42 quarters, past the "
            "end of timeline 'played' at 40 quarters. The timeline is locked: its "
            "length is fixed, as a loader fixes a length its source states, and a "
            "MatchClaim never lengthens it. Correct the span; or, if the source is "
            "known to be longer than the timeline states, make the timeline with "
            "the source's length."
        )
        assert bundle.get_timeline("played").n_events == 0
        assert bundle.get_timeline("recording").n_events == 0
        assert len(bundle.match_claim_table.package_table) == 0

    def test_rows_read_past_the_length_are_refused(self, tmp_path: Path) -> None:
        _score, bundle = _performance()
        _add_chords(bundle)
        path = bundle.to_file(tmp_path / "performance.tts.yaml", events=True)
        registry = pq.read_table(tmp_path / "registry.parquet")
        rows = registry.to_pylist()
        for row in rows:
            if row["id"] == "chord_3":
                row["start"] = _pair(Fraction(38))
        pq.write_table(
            pa.Table.from_pylist(rows, schema=registry.schema),
            tmp_path / "registry.parquet",
        )
        with pytest.raises(ValueError) as raised:
            AlignmentBundle.from_file(path)
        assert str(raised.value) == (
            "virtual timeline 'played' ends at 40 quarters, the length its map "
            "gives: nothing on it can end at 46"
        )

    def test_copies_hold_copies_of_the_events(self) -> None:
        score, bundle = _performance()
        _add_chords(bundle)
        held = bundle.get_timeline("played")
        copied = score._copy_tree()
        member = copied.get_virtual_timeline("played").as_member(copied)
        deep = copy.deepcopy(bundle)
        for copy_of in (member, deep.get_timeline("played")):
            assert copy_of is not held
            assert _events(copy_of) == _events(held)
            assert _chords(copy_of) == {"chord_1": "I", "chord_2": "I", "chord_3": "V7"}

    def test_the_events_live_as_long_as_the_root(self) -> None:
        score, bundle = _performance()
        _add_chords(bundle)
        del bundle
        member = score.get_virtual_timeline("played").as_member(score)
        assert member.n_events == 3


# endregion


# region Floating measures


def _measured() -> AlignmentBundle:
    """The score of four 4/4 bars with its virtual timeline ``measures``
    (``floating_measures``, float, through the FloatingMeasureMap
    ``to_measures``) and a recording of 32.0 seconds."""
    four = {
        "actual_length": [4, 1],
        "nominal_length": [4, 1],
        "time_signature": "4/4",
        "start_repeat": False,
        "end_repeat": False,
    }
    rows = [
        {"count": 1, "qstamp": [0, 1], "number": 1, "name": "1", **four, "next": ["2"]},
        {"count": 4, "qstamp": [12, 1], "number": 4, "name": "4", **four},
    ]
    score = ContinuousLogicalTimeline(length=16, uid="score")
    score.add_measure_map(MeasureMap.from_rows(rows))
    to_measures = FloatingMeasureMap(score.measure_map, uid="to_measures")
    score.add_conversion_map(to_measures)
    score.create_virtual_timeline(to_measures, id="measures")
    bundle = AlignmentBundle(id="measured")
    bundle.add_timeline(score)
    bundle.add_timeline(ContinuousPhysicalTimeline(length=32.0, uid="recording"))
    return bundle


def _with_key_and_claims(bundle: AlignmentBundle) -> AlignmentBundle:
    bundle.get_timeline("measures").add_events(
        [
            {
                "id": "key_1",
                "event_type": "LocalKey",
                "start": 1.0,
                "duration": 2.5,
                "key": "C",
            }
        ]
    )
    bundle.add_match_claim_field(
        MatchClaimField.from_package_table(
            _claim_table(
                [(1.0, 0.0), (3.5, 20.0)],
                timeline="measures",
                unit="floating_measures",
                number_type="float",
                other=("recording", "seconds", "float"),
            )
        )
    )
    return bundle


class TestFloatingMeasures:
    """RUBATO's measure axis: a virtual timeline of a conversion map, in float."""

    def test_events_and_claims_in_floating_measures(self) -> None:
        bundle = _with_key_and_claims(_measured())
        measures = bundle.get_timeline("measures")
        assert (measures.unit, measures.number_type.name) == (MEASURES, "float")
        assert measures.length == Coordinate(5.0, MEASURES)
        ((event_id, kind, start, duration),) = _events(measures)
        assert (event_id, kind) == ("key_1", "LocalKey")
        assert start == Coordinate(1.0, MEASURES)
        assert duration == Duration(2.5, MEASURES)
        assert type(start.value) is float and type(duration.value) is float
        forward = bundle.get_matchstamp_at(2.25, "measures").coordinates
        back = bundle.get_matchstamp_at(10.0, "recording").coordinates
        assert forward == {
            "measures": Coordinate(2.25, MEASURES),
            "recording": Coordinate(10.0, SECONDS),
        }
        assert back == {
            "recording": Coordinate(10.0, SECONDS),
            "measures": Coordinate(2.25, MEASURES),
        }
        assert all(type(c.value) is float for c in (*forward.values(), *back.values()))

    def test_written_into_a_package_and_read_back(self, tmp_path: Path) -> None:
        bundle = _with_key_and_claims(_measured())
        package = Package()
        package.write_bundle(bundle, "measured.tts.yaml")
        path = package.to_file(tmp_path / "package.yaml")
        assert package_problems(path) == []
        ((*head, start, duration, _parse),) = _registry_rows(
            tmp_path / "registry.parquet", "measures"
        )
        assert head == [
            "key_1",
            "LocalKey",
            "tables/LocalKey/",
            "measures",
            "floating_measures",
            "float",
        ]
        assert (start["value"], duration["value"]) == (1.0, 2.5)
        read = Package.from_file(path).bundle("measured.tts.yaml")
        assert _events(read.get_timeline("measures")) == _events(
            bundle.get_timeline("measures")
        )
        assert read.get_matchstamp_at(2.25, "measures").coordinates == {
            "measures": Coordinate(2.25, MEASURES),
            "recording": Coordinate(10.0, SECONDS),
        }


# endregion


# region Round trip


def _written_by_package(
    bundle: AlignmentBundle, folder: Path
) -> tuple[AlignmentBundle, Path]:
    package = Package()
    package.write_bundle(bundle, "performance.tts.yaml")
    path = package.to_file(folder / "package.yaml")
    assert package_problems(path) == []
    return (
        Package.from_file(path).bundle("performance.tts.yaml"),
        folder / "registry.parquet",
    )


def _written_by_to_file(
    bundle: AlignmentBundle, folder: Path
) -> tuple[AlignmentBundle, Path]:
    bundle.to_file(folder / "performance.tts.yaml", events=True)
    return (
        AlignmentBundle.from_file(folder / "performance.tts.yaml"),
        folder / "registry.parquet",
    )


def _pair(value: Fraction) -> dict[str, Any]:
    return {
        "numerator": value.numerator,
        "denominator": value.denominator,
        "value": None,
    }


class TestRoundTrip:
    """Written and read back, the virtual timeline holds the same."""

    @pytest.mark.parametrize("write", [_written_by_package, _written_by_to_file])
    def test_events_and_claims_come_back(self, tmp_path: Path, write: Any) -> None:
        _score, bundle = _performance()
        held = _held(bundle)
        expected_events = _events(held.get_timeline("played"))
        claims = held.match_claim_table.package_table
        read, registry = write(held, tmp_path)

        (projection_id,) = [
            event_id for event_id, kind, *_ in expected_events if kind == "Projection"
        ]
        rows = _registry_rows(registry, "played")
        by_package = write is _written_by_package
        location = "tables/Chord/" if by_package else "Chord.parquet"
        (library_parse,) = {row[8] for row in rows if row[1] == "Projection"}
        assert library_parse != "parse_chords"
        chords = [
            ("chord_1", "Chord", location, "played", "quarters", "fraction",
             _pair(Fraction(0)), _pair(Fraction(16)), "parse_chords"),
            ("chord_2", "Chord", location, "played", "quarters", "fraction",
             _pair(Fraction(16)), _pair(Fraction(16)), "parse_chords"),
            ("chord_3", "Chord", location, "played", "quarters", "fraction",
             _pair(Fraction(32)), _pair(Fraction(8)), "parse_chords"),
        ]  # fmt: skip
        projection = (
            projection_id, "Projection", None, "played", "quarters", "fraction",
            _pair(Fraction(16)), None, library_parse,
        )  # fmt: skip
        # The package's registry in the format's order (start, then ID); the
        # file beside a manifest by parse, timeline, start and ID.
        expected = (
            [*chords[:2], projection, chords[2]]
            if by_package
            else [projection, *chords]
        )
        assert rows == expected

        played = read.get_timeline("played")
        assert isinstance(played, VirtualMember)
        assert sorted(_events(played)) == sorted(expected_events)
        table = played.get_events().table
        chords_read = dict(
            zip(table.column("id").to_pylist(), table.column("chord").to_pylist())
        )
        assert chords_read == {
            "chord_1": "I", "chord_2": "I", projection_id: None, "chord_3": "V7"
        }  # fmt: skip
        assert read.match_claim_table.package_table.sort_by("id").equals(
            claims.sort_by("id")
        )
        assert _stamps(read) == _expected_stamps()
        resources = {r.type: r.timelines for r in read.resources if r.is_table}
        assert "played" in resources["Registry"]
        assert set(resources["MatchClaim"]) == {"played", "recording"}


# endregion


# region A conversion map applied


def _bar(count: int, qstamp: int, **keys: Any) -> dict[str, Any]:
    return {
        "count": count,
        "qstamp": [qstamp, 1],
        "number": count - 1,
        "name": str(count - 1),
        "nominal_length": [4, 1],
        "actual_length": [4, 1],
        "time_signature": "4/4",
        "start_repeat": False,
        "end_repeat": False,
        **keys,
    }


def _anacrusis() -> tuple[ContinuousLogicalTimeline, FloatingMeasureMap]:
    """The score of 13 quarters: the anacrusis ``0`` [0, 1), the repeat of
    ``1`` [1, 5) and ``2`` [5, 9), then ``3`` [9, 13); and its
    FloatingMeasureMap ``to_measures``."""
    rows = [
        _bar(
            1,
            0,
            actual_length=[1, 1],
            offset_within_measure=[3, 1],
            next=["1"],
        ),
        _bar(2, 1, start_repeat=True, next=["2"]),
        _bar(3, 5, end_repeat=True, next=["1", "3"]),
        _bar(4, 9),
    ]
    score = ContinuousLogicalTimeline(length=13, uid="score")
    score.add_measure_map(MeasureMap.from_rows(rows))
    to_measures = FloatingMeasureMap(score.measure_map, uid="to_measures")
    score.add_conversion_map(to_measures)
    return score, to_measures


def _fm(value: float) -> Coordinate:
    return Coordinate(value, MEASURES)


def _sec(value: float) -> Coordinate:
    return Coordinate(value, SECONDS)


def _measures_bundle() -> AlignmentBundle:
    """The score with its virtual timeline ``measures``, the LocalKey
    ``key_1`` [1.25, 2.875) on it and the MatchClaims (2.0 ↔ 1.0),
    (18.0 ↔ 3.0) from ``recording`` (30.0 seconds) to it."""
    score, to_measures = _anacrusis()
    score.create_virtual_timeline(to_measures, id="measures")
    bundle = AlignmentBundle(id="measured")
    bundle.add_timeline(score)
    bundle.add_timeline(ContinuousPhysicalTimeline(length=30.0, uid="recording"))
    bundle.get_timeline("measures").add_events(
        [
            {
                "id": "key_1",
                "event_type": "LocalKey",
                "start": 1.25,
                "duration": 1.625,
                "key": "G",
            }
        ]
    )
    bundle.add_match_claim_field(
        MatchClaimField.from_package_table(
            _claim_table(
                [(2.0, 1.0), (18.0, 3.0)],
                timeline="recording",
                unit="seconds",
                number_type="float",
                other=("measures", "floating_measures", "float"),
            )
        )
    )
    return bundle


def _measure_stamps(bundle: AlignmentBundle) -> list[dict[str, Coordinate]]:
    return [
        bundle.get_matchstamp_at(1.25, "measures").coordinates,
        bundle.get_matchstamp_at(2.875, "measures").coordinates,
        bundle.get_matchstamp_at(4.0, "recording").coordinates,
        bundle.get_matchstamp_at(17.0, "recording").coordinates,
    ]


#: What the anchors give: 8 seconds a floating measure between them.
MEASURE_STAMPS = [
    {"measures": _fm(1.25), "recording": _sec(4.0)},
    {"measures": _fm(2.875), "recording": _sec(17.0)},
    {"recording": _sec(4.0), "measures": _fm(1.25)},
    {"recording": _sec(17.0), "measures": _fm(2.875)},
]


class TestConversionMapApplied:
    """A virtual timeline applying a conversion map of its timeline."""

    def test_the_axis_the_map_gives(self) -> None:
        score, to_measures = _anacrusis()
        measures = score.create_virtual_timeline(to_measures, id="measures")
        by_id = score.create_virtual_timeline("to_measures", id="by_id")
        assert measures == VirtualTimeline(
            "to_measures", "score", _fm(4.0), id="measures"
        )
        assert (by_id.map, by_id.timeline, by_id.length) == (
            "to_measures",
            "score",
            _fm(4.0),
        )
        assert (measures.unit, measures.number_type) == (MEASURES, NumberType.float)
        assert type(measures.length.value) is float
        assert score.list_virtual_timelines() == ["measures", "by_id"]

    def test_positions_convert_through_the_map_and_its_inverse(self) -> None:
        score, to_measures = _anacrusis()
        measures = score.create_virtual_timeline(to_measures, id="measures")
        for written, floating in [
            (0, 0.75),
            (2, 1.25),
            (Fraction(17, 2), 2.875),
            (13, 4.0),
        ]:
            (unfolded,) = measures.unfold(written, score)
            assert unfolded == _fm(floating)
            assert type(unfolded.value) is float
        assert measures.unfold(q(2), score) == [_fm(1.25)]
        for floating, written in [(1.25, 2), (2.875, Fraction(17, 2)), (4.0, 13)]:
            folded = measures.fold(floating, score)
            assert folded == q(written)
            assert type(folded.value) is Fraction
        assert measures.fold(
            IdCoordinate(2.875, MEASURES, timeline_id="measures"), score
        ) == q(Fraction(17, 2))
        with pytest.raises(ValueError) as raised:
            measures.fold(IdCoordinate(2, Q, timeline_id="score"), score)
        assert "is no position of virtual timeline 'measures'" in str(raised.value)

    def test_a_conversion_map_plays_no_order(self) -> None:
        score, to_measures = _anacrusis()
        measures = score.create_virtual_timeline(to_measures, id="measures")
        message = (
            "virtual timeline 'measures' applies conversion map 'to_measures' of "
            "'score', which plays no order of stretches: unfold and fold convert "
            "through the map"
        )
        for call in (
            lambda: measures.resolve(score),
            lambda: measures.get_chunk_at(1.25, score),
        ):
            with pytest.raises(ValueError) as raised:
                call()
            assert str(raised.value) == message

    def test_the_number_type_is_the_maps(self) -> None:
        score, to_measures = _anacrusis()
        with pytest.raises(ValueError) as raised:
            score.create_virtual_timeline(to_measures, number_type="fraction")
        assert str(raised.value) == (
            "the virtual timeline applying 'to_measures' is in float, the number "
            "type the map gives; fraction is refused: a map decides the number type "
            "of its axis"
        )
        assert score.list_virtual_timelines() == []
        accepted = score.create_virtual_timeline(
            to_measures, id="measures", number_type="float"
        )
        assert accepted.length == _fm(4.0)

    def test_a_statement_that_is_not_true_of_the_timeline_does_not_join(self) -> None:
        score, _to_measures = _anacrusis()
        with pytest.raises(ValueError) as raised:
            score.add_virtual_timeline(
                VirtualTimeline("to_measures", "score", _fm(5.0), id="measures")
            )
        assert str(raised.value) == (
            "virtual timeline 'measures' states the length Coordinate(5.0, "
            "floating_measures); map 'to_measures' gives Coordinate(4.0, "
            "floating_measures)"
        )
        with pytest.raises(ValueError) as raised:
            score.add_virtual_timeline(
                VirtualTimeline("to_measures", "score", q(4), id="measures")
            )
        assert str(raised.value) == (
            "virtual timeline 'measures' states quarters (fraction); conversion map "
            "'to_measures' gives floating_measures (float): its positions are not "
            "converted"
        )
        with pytest.raises(KeyError, match="Available FlowMaps: \\[\\]; conversion"):
            score.create_virtual_timeline("to_nothing")
        assert score.list_virtual_timelines() == []

    def test_events_and_claims_on_it(self) -> None:
        bundle = _measures_bundle()
        measures = bundle.get_timeline("measures")
        ((event_id, kind, start, duration),) = _events(measures)
        assert (event_id, kind) == ("key_1", "LocalKey")
        assert (start, duration) == (_fm(1.25), Duration(1.625, MEASURES))
        assert type(start.value) is float and type(duration.value) is float
        assert measures.get_timestamp_for("key_1").axis == Interval(
            start=_fm(1.25), end=_fm(2.875)
        )
        stamps = _measure_stamps(bundle)
        assert stamps == MEASURE_STAMPS
        assert all(
            type(coordinate.value) is float
            for stamp in stamps
            for coordinate in stamp.values()
        )

    def test_the_manifest_round_trip(self) -> None:
        bundle = _measures_bundle()
        written = bundle.to_dict()
        assert written["virtual_timelines"] == [
            {
                "id": "#measures",
                "map": "#to_measures",
                "timeline": "#score",
                "unit": "floating_measures",
                "number_type": "float",
                "length": 4.0,
            }
        ]
        assert AlignmentBundle.from_dict(written).to_dict() == written

    @pytest.mark.parametrize("write", [_written_by_package, _written_by_to_file])
    def test_written_and_read_back(self, write: Any, tmp_path: Path) -> None:
        bundle = _measures_bundle()
        read, _registry = write(bundle, tmp_path)
        score = read.get_timeline("score")
        assert score.get_virtual_timeline("measures") == bundle.get_timeline(
            "score"
        ).get_virtual_timeline("measures")
        assert _events(read.get_timeline("measures")) == _events(
            bundle.get_timeline("measures")
        )
        assert _measure_stamps(read) == MEASURE_STAMPS
        virtual = score.get_virtual_timeline("measures")
        assert virtual.fold(2.875, score) == q(Fraction(17, 2))

    def test_any_conversion_map_the_timeline_holds(self) -> None:
        score = ContinuousLogicalTimeline(length=12, uid="score")
        score.add_conversion_map(
            LinearMap(scalar=0.5, source_unit=Q, target_unit=SECONDS, uid="to_seconds")
        )
        manifest = score.to_dict()
        manifest["virtual_timelines"] = [
            {
                "id": "#in_seconds",
                "map": "#to_seconds",
                "timeline": "#score",
                "unit": "seconds",
                "number_type": "float",
                "length": 6.0,
            }
        ]
        read = Timeline.from_dict(manifest)
        assert read.to_dict() == manifest
        virtual = read.get_virtual_timeline("in_seconds")
        folded = virtual.fold(3.0, read)
        assert folded == q(6) and type(folded.value) is Fraction
        (unfolded,) = virtual.unfold(6, read)
        assert unfolded == _sec(3.0) and type(unfolded.value) is float
        made = score.create_virtual_timeline("to_seconds", id="in_seconds")
        assert made.length == _sec(6.0)


# endregion


# region What still holds


class TestRefusals:
    """A virtual timeline holds no children, flow control or conversion maps."""

    @pytest.mark.parametrize(
        "name",
        [
            "add_child",
            "create_region",
            "create_flow_map",
            "add_conversion_map",
            "flow_control",
        ],
    )
    def test_no_children_flow_control_or_conversion_maps(self, name: str) -> None:
        _score, bundle = _performance()
        with pytest.raises(AttributeError) as raised:
            getattr(bundle.get_timeline("played"), name)
        assert str(raised.value) == (
            f"virtual timeline 'played' is an axis holding events only and has no "
            f"{name!r}: it holds no children, flow control or conversion maps of its own"
        )

    def test_length_and_name_stay_the_virtual_timeline_s(self) -> None:
        _score, bundle = _performance()
        played = bundle.get_timeline("played")
        with pytest.raises(AttributeError, match="its map gives"):
            played.length = q(48)  # type: ignore[misc]
        with pytest.raises(AttributeError, match="not on its member"):
            played.name = "renamed"


# endregion


# region Inline events


def _inline() -> tuple[ContinuousLogicalTimeline, AlignmentBundle]:
    """The performance with the Note ``s1`` on the score and the chords on
    ``played``, without parse or locator."""
    score, bundle = _performance()
    score.add_events([{"id": "s1", "event_type": "Note", "start": 0, "duration": 1}])
    bundle.get_timeline("played").add_events(
        [
            {
                "id": event_id,
                "event_type": "Chord",
                "start": start,
                "duration": duration,
                "chord": chord,
            }
            for event_id, start, duration, chord, _locator in CHORDS
        ]
    )
    return score, bundle


def _member_of(read: Any) -> VirtualMember:
    """The member of ``played`` in what a reader returned."""
    if isinstance(read, AlignmentBundle):
        member = read.get_timeline("played")
        assert isinstance(member, VirtualMember)
        return member
    root = read if isinstance(read, Timeline) else read.get_timeline("score")
    return root.get_virtual_timeline("played").as_member(root)


def _score_of(read: Any) -> Timeline:
    return read if isinstance(read, Timeline) else read.get_timeline("score")


def _group(score: Timeline, bundle: AlignmentBundle) -> TimelineGroup:
    return TimelineGroup(id="g", timelines=[score, bundle.get_timeline("recording")])


#: Each writer family with ``events=True``: (write, read, writes a file).
WRITERS = {
    "Timeline.to_dict": (
        lambda score, bundle, path: score.to_dict(events=True),
        Timeline.from_dict,
        False,
    ),
    "Timeline.to_file": (
        lambda score, bundle, path: score.to_file(path, events=True),
        Timeline.from_file,
        True,
    ),
    "TimelineGroup.to_dict": (
        lambda score, bundle, path: _group(score, bundle).to_dict(events=True),
        TimelineGroup.from_dict,
        False,
    ),
    "TimelineGroup.to_file": (
        lambda score, bundle, path: _group(score, bundle).to_file(path, events=True),
        TimelineGroup.from_file,
        True,
    ),
    "AlignmentBundle.to_dict": (
        lambda score, bundle, path: bundle.to_dict(events=True),
        AlignmentBundle.from_dict,
        False,
    ),
    "AlignmentBundle.to_file": (
        lambda score, bundle, path: bundle.to_file(path, events=True),
        AlignmentBundle.from_file,
        True,
    ),
}

#: The chords as a ``virtual_timelines`` entry holds them.
INLINE_ROWS = [
    {
        "id": event_id,
        "name": None,
        "temporal_type": "interval",
        "event_type": "Chord",
        "start": [start.numerator, start.denominator],
        "end": [(start + duration).numerator, (start + duration).denominator],
        "duration": [duration.numerator, duration.denominator],
        "chord": chord,
    }
    for event_id, start, duration, chord, _locator in CHORDS
]


class TestInlineEvents:
    """A virtual timeline's entry holds its events as a timeline object does."""

    @pytest.mark.parametrize("writer", list(WRITERS))
    def test_written_and_read_back(self, tmp_path: Path, writer: str) -> None:
        write, read_back, to_file = WRITERS[writer]
        score, bundle = _inline()
        held = bundle.get_timeline("played")
        expected = _events(held)
        parses = held.registry.table.select(["id", "parse_id"]).to_pylist()
        path = tmp_path / "performance.tts.yaml"

        written = write(score, bundle, path)
        data = (
            timetoshare.loads(path.read_text(encoding="utf-8")) if to_file else written
        )
        timetoshare.validate(data)
        (entry,) = data["virtual_timelines"]
        if writer == "AlignmentBundle.to_file":
            # The bundle's file writes its events once, into its registry.
            assert "events" not in entry
        else:
            assert entry["events"] == INLINE_ROWS

        read = read_back(path if to_file else data)
        member = _member_of(read)
        assert _events(member) == expected
        assert _chords(member) == {"chord_1": "I", "chord_2": "I", "chord_3": "V7"}
        assert member.registry.table.select(["id", "parse_id"]).to_pylist() == parses
        assert [parse.parser for parse in member.registry.parses] == ["timetoalign"]
        assert [row[0] for row in _events(_score_of(read))] == ["s1"]
        # Read as events, not kept as an unknown key of the entry.
        (again,) = read.to_dict()["virtual_timelines"]
        assert "events" not in again

    @pytest.mark.parametrize("writer", ["Timeline.to_file", "TimelineGroup.to_file"])
    def test_a_file_read_keeps_its_events(self, tmp_path: Path, writer: str) -> None:
        write, read_back, _ = WRITERS[writer]
        score, bundle = _inline()
        path = write(score, bundle, tmp_path / "first.tts.yaml")
        again = read_back(path).to_file(tmp_path / "again.tts.yaml")
        assert again.read_text(encoding="utf-8") == path.read_text(encoding="utf-8")


# endregion


# region Event IDs


def _held_by_both() -> tuple[ContinuousLogicalTimeline, AlignmentBundle]:
    """``score`` holding ``s1``, ``played`` holding ``chord_1``."""
    score, bundle = _performance()
    score.add_events([{"id": "s1", "event_type": "Note", "start": 0, "duration": 1}])
    bundle.get_timeline("played").add_events(
        [{"id": "chord_1", "event_type": "Chord", "start": 0, "duration": 16}]
    )
    return score, bundle


def _shared(event_id: str, holder: str, joining: str) -> str:
    return (
        f"Event id '{event_id}' is already held by an event of {holder}, so it "
        f"cannot join {joining}: event ids are unique among a root timeline, its "
        "descendants and its virtual timelines"
    )


class TestEventIds:
    """One event ID is held once among the tree and its virtual timelines."""

    def test_an_id_of_the_tree_is_refused_on_the_virtual_timeline(self) -> None:
        _score, bundle = _held_by_both()
        played = bundle.get_timeline("played")
        with pytest.raises(ValueError) as raised:
            played.add_events(
                [{"id": "s1", "event_type": "Chord", "start": 16, "duration": 16}]
            )
        assert str(raised.value) == _shared(
            "s1", "timeline 'score'", "virtual timeline 'played'"
        )
        assert [row[0] for row in _events(played)] == ["chord_1"]

    def test_an_id_of_the_virtual_timeline_is_refused_on_the_tree(self) -> None:
        score, _bundle = _held_by_both()
        with pytest.raises(ValueError) as raised:
            score.add_events(
                [{"id": "chord_1", "event_type": "Note", "start": 2, "duration": 1}]
            )
        assert str(raised.value) == _shared(
            "chord_1", "virtual timeline 'played'", "timeline 'score'"
        )
        assert [row[0] for row in _events(score)] == ["s1"]

    def test_nor_may_a_child_bring_one(self) -> None:
        score, _bundle = _held_by_both()
        child = ContinuousLogicalTimeline(length=4, uid="child")
        child.add_events(
            [{"id": "chord_1", "event_type": "Note", "start": 0, "duration": 1}]
        )
        with pytest.raises(ValueError) as raised:
            score.add_child(child, offset=0)
        assert str(raised.value) == _shared(
            "chord_1", "virtual timeline 'played'", "timeline 'child'"
        )
        assert score.n_children == 0
        assert child._parent is None

    def test_nor_may_a_manifest(self) -> None:
        score, _bundle = _held_by_both()
        data = score.to_dict(events=True)
        data["virtual_timelines"][0]["events"][0]["id"] = "s1"
        with pytest.raises(ValueError) as raised:
            Timeline.from_dict(data)
        assert str(raised.value) == _shared(
            "s1", "timeline 'score'", "virtual timeline 'played'"
        )


# endregion


# region The length a rewritten FlowMap gives


EDITOR = "https://example.org/people/editor"


def _repeated() -> tuple[ContinuousLogicalTimeline, VirtualMember, str]:
    """``|: 8 :| 12`` with ``default`` (A A B) written and ``played``
    applying it (length 20), holding ``early`` [0, 4) and ``late`` [16, 20)."""
    score = ContinuousLogicalTimeline(length=12, uid="score")
    score.flow_control.add(Jump(q(8), [JumpDestination(repeat_count=1)], id="repeat"))
    written = score.create_flow_maps_from_flow_control()
    assert written is not None
    (default,) = [
        flow_map.id
        for flow_map in written.flow_maps
        if flow_map.convention is FlowConvention.default
    ]
    score.create_virtual_timeline(default, id="played")
    played = score.get_virtual_timeline("played").as_member(score)
    played.add_events(
        [
            {"id": "early", "event_type": "Chord", "start": 0, "duration": 4},
            {"id": "late", "event_type": "Chord", "start": 16, "duration": 4},
        ]
    )
    assert played.length == q(20)
    return score, played, default


EARLY_AND_LATE = [
    ("early", "Chord", q(0), Duration(Fraction(4), Q)),
    ("late", "Chord", q(16), Duration(Fraction(4), Q)),
]


def _state(timeline: Timeline) -> tuple[Any, ...]:
    """Everything the call may change."""
    return (
        dict(timeline._regions),
        dict(timeline._flow_maps),
        dict(timeline._virtual_timelines),
        timeline.to_dict(minimal=False),
    )


class TestLengthFollowsItsFlowMap:
    """A virtual timeline takes the length its rewritten FlowMap gives."""

    def test_a_growth_is_followed(self) -> None:
        score, played, default = _repeated()
        score.flow_control.add(
            Jump(q(12), [JumpDestination(repeat_count=1)], id="again")
        )
        score.create_flow_maps_from_flow_control()
        assert played.length == q(40)
        assert score.get_flow_map(default).resolve(score).length == q(40)
        assert _events(played) == EARLY_AND_LATE

    def test_a_shrink_below_its_events_is_refused(self) -> None:
        score, played, _default = _repeated()
        score.flow_control.with_belief("repeat", EDITOR, "false", date="2026-11-25")
        score.flow_control.add(JumpTarget(q(4), id="sign"))
        before = _state(score)
        with pytest.raises(ValueError) as raised:
            score.create_flow_maps_from_flow_control(actor=EDITOR, date="2026-11-26")
        assert str(raised.value) == (
            "virtual timeline 'played' cannot take the length 12 quarters its map "
            "gives: its event 'late' ends at 20 quarters"
        )
        assert _state(score) == before
        assert played.length == q(20)
        assert _events(played) == EARLY_AND_LATE


# endregion
