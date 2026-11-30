"""Consumers read a claim of many nodes as the set of its pairs.

One synchronous claim with nodes on ``score``, ``take_1`` and ``take_2``
must give exactly what the three two-node claims made of its pairs give
(README: "Consumers Read a Claim of Many Nodes as Its Pairs").
"""

from __future__ import annotations

from fractions import Fraction
from typing import Any

import pytest

from timetoalign.alignment import AlignmentBundle, MatchClaim
from timetoalign.alignment.claims import MatchClaimField
from timetoalign.alignment.graph import MatchGraph
from timetoalign.alignment.stamp_table import _table_anchors
from timetoalign.core import IdCoordinate
from timetoalign.core.enums import TimeUnit
from timetoalign.timelines.types import (
    ContinuousLogicalTimeline,
    ContinuousPhysicalTimeline,
)


@pytest.fixture
def timelines() -> dict[str, Any]:
    """A score in quarters and two takes in seconds."""
    return {
        "score": ContinuousLogicalTimeline(length=16, uid="score"),
        "take_1": ContinuousPhysicalTimeline(length=60.0, uid="take_1"),
        "take_2": ContinuousPhysicalTimeline(length=60.0, uid="take_2"),
    }


def _positions(interval: bool) -> dict[str, dict[str, Any]]:
    """Each timeline's position: a Fraction on the score, floats on the takes."""
    if interval:
        return {
            "score": {"start": Fraction(1, 3), "end": Fraction(7, 2)},
            "take_1": {"start": 2.0, "end": 5.5},
            "take_2": {"start": 3.0, "end": 7.25},
        }
    return {
        "score": {"start": Fraction(1, 3)},
        "take_1": {"start": 2.0},
        "take_2": {"start": 3.0},
    }


def _claims(
    timelines: dict[str, Any], interval: bool
) -> tuple[list[MatchClaim], list[MatchClaim]]:
    """The three-node claim, and the three two-node claims of its pairs."""
    positions = _positions(interval)
    end_key = "end" if interval else None

    def claim(*names: str) -> MatchClaim:
        nodes: list[Any] = []
        for name in names:
            nodes += [positions[name], timelines[name]]
        return MatchClaim.from_events(*nodes, end_coord_key=end_key)

    return [claim("score", "take_1", "take_2")], [
        claim("score", "take_1"),
        claim("score", "take_2"),
        claim("take_1", "take_2"),
    ]


def _edges(graph: MatchGraph) -> set[frozenset[tuple[str, Any]]]:
    """Each edge of the graph as its two ``(timeline, value)`` nodes."""
    return {frozenset(edge) for edge in graph._graph.edges()}


def _stamp_coordinates(graph: MatchGraph) -> list[str]:
    """Each stamp's coordinates, rendered exactly and sorted."""
    return sorted(
        repr(sorted(stamp.coordinates.items())) for stamp in graph.get_stamps()
    )


@pytest.mark.parametrize("interval", [False, True], ids=["instant", "interval"])
class TestMatchGraph:
    def test_nodes_and_edges_equal_the_pairs(self, timelines, interval):
        many, pairs = _claims(timelines, interval)
        graph, paired = MatchGraph(claims=many), MatchGraph(claims=pairs)
        assert set(graph._graph.nodes()) == set(paired._graph.nodes())
        assert _edges(graph) == _edges(paired)
        assert graph.n_edges == (6 if interval else 3)

    def test_stamps_equal_the_pairs(self, timelines, interval):
        many, pairs = _claims(timelines, interval)
        assert _stamp_coordinates(MatchGraph(claims=many)) == _stamp_coordinates(
            MatchGraph(claims=pairs)
        )


@pytest.mark.parametrize("interval", [False, True], ids=["instant", "interval"])
def test_stamp_table_anchors_equal_the_pairs(timelines, interval):
    many, pairs = _claims(timelines, interval)
    anchors = _table_anchors(MatchClaimField.from_claims(many))
    assert anchors == _table_anchors(MatchClaimField.from_claims(pairs))
    # Per pair in node order, the start anchor, then the end anchor.
    per_pair = 2 if interval else 1
    assert [(a, b) for a, _, b, _ in anchors] == [
        pair
        for pair in (("score", "take_1"), ("score", "take_2"), ("take_1", "take_2"))
        for _ in range(per_pair)
    ]


def test_closure_reaches_the_same_coordinates(timelines):
    stamps = []
    for claims in _claims(timelines, False):
        bundle = AlignmentBundle()
        for name in ("score", "take_1", "take_2"):
            bundle.add_timeline(timelines[name], as_group=name)
        bundle.add_match_claims(claims)
        stamp = bundle.get_matchstamp_at(
            IdCoordinate(Fraction(1, 3), TimeUnit.quarters, "score")
        )
        stamps.append(
            {
                key: (coordinate.value, coordinate.unit)
                for key, coordinate in stamp.coordinates.items()
            }
        )
    assert (
        stamps[0]
        == stamps[1]
        == {
            "score": (Fraction(1, 3), TimeUnit.quarters),
            "take_1": (2.0, TimeUnit.seconds),
            "take_2": (3.0, TimeUnit.seconds),
        }
    )


def _bundle(timelines: dict[str, Any], claim: MatchClaim) -> AlignmentBundle:
    """``score`` and ``take_1`` as standalone groups, holding *claim*."""
    bundle = AlignmentBundle()
    for name in ("score", "take_1"):
        bundle.add_timeline(timelines[name], as_group=name)
    bundle.add_match_claims([claim])
    return bundle


def _read(bundle: AlignmentBundle, at: IdCoordinate) -> tuple[Any, ...]:
    """A matchstamp's coordinate values and its stated and inferred pairs."""
    stamp = bundle.get_matchstamp_at(at)
    return (
        {key: coordinate.value for key, coordinate in stamp.coordinates.items()},
        stamp.stated_pairs,
        stamp.inferred_pairs,
    )


def _take(value: float) -> IdCoordinate:
    return IdCoordinate(value, TimeUnit.seconds, "take_1")


def _score(value: Fraction) -> IdCoordinate:
    return IdCoordinate(value, TimeUnit.quarters, "score")


class TestRepeatInAMatchstamp:
    """Two nodes on one timeline are no edge of a stamp (README items 5, 6)."""

    def test_instant(self, timelines):
        score, take = timelines["score"], timelines["take_1"]
        claim = MatchClaim.from_events(
            {"start": Fraction(1, 3)},
            score,
            {"start": 10.0},
            take,
            {"start": 2.0},
            take,
        )
        bundle = _bundle(timelines, claim)
        third = Fraction(1, 3)
        assert _read(bundle, _take(10.0)) == (
            {"take_1": 10.0, "score": third},
            [("take_1", "score")],
            [],
        )
        assert _read(bundle, _take(2.0)) == (
            {"take_1": 2.0, "score": third},
            [("take_1", "score")],
            [],
        )
        assert _read(bundle, _score(third)) == (
            {"score": third, "take_1": 2.0},
            [("take_1", "score")],
            [],
        )
        assert [
            ({k: c.value for k, c in stamp.coordinates.items()}, stamp.stated_pairs)
            for stamp in MatchGraph(claims=[claim]).get_stamps()
        ] == [({"score": third, "take_1": 2.0}, [("score", "take_1")])]

    def test_instant_on_one_timeline_alone(self, timelines):
        take = timelines["take_1"]
        claim = MatchClaim.from_events({"start": 2.0}, take, {"start": 10.0}, take)
        assert _read(_bundle(timelines, claim), _take(2.0)) == (
            {"take_1": 2.0},
            [],
            [],
        )
        assert [
            (
                {k: c.value for k, c in stamp.coordinates.items()},
                stamp.stated_pairs,
                stamp.inferred_pairs,
            )
            for stamp in MatchGraph(claims=[claim]).get_stamps()
        ] == [({"take_1": 2.0}, [], [])]

    def test_interval(self, timelines):
        score, take = timelines["score"], timelines["take_1"]
        claim = MatchClaim.from_events(
            {"start": Fraction(0), "end": Fraction(1)},
            score,
            {"start": 10.0, "end": 12.0},
            take,
            {"start": 2.0, "end": 4.0},
            take,
            end_coord_key="end",
        )
        bundle = _bundle(timelines, claim)
        half = Fraction(1, 2)
        assert _read(bundle, _take(11.0)) == (
            {"take_1": 11.0, "score": half},
            [],
            [("take_1", "score")],
        )
        assert _read(bundle, _take(3.0)) == (
            {"take_1": 3.0, "score": half},
            [],
            [("take_1", "score")],
        )
        assert _read(bundle, _score(half)) == (
            {"score": half, "take_1": 3.0},
            [],
            [("score", "take_1")],
        )

    def test_interval_on_one_timeline_alone(self, timelines):
        take = timelines["take_1"]
        claim = MatchClaim.from_events(
            {"start": 2.0, "end": 4.0},
            take,
            {"start": 10.0, "end": 12.0},
            take,
            end_coord_key="end",
        )
        assert _read(_bundle(timelines, claim), _take(3.0)) == ({"take_1": 3.0}, [], [])
