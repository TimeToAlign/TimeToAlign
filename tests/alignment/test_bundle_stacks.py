"""The stacks of a bundle's block, recorded from its MatchClaims.

The cases and expected values are those of the TimeLineEditor's own
implementation of the rule, on the same shape (see the README, "Stacks
recorded from MatchClaims").
"""

from __future__ import annotations

from fractions import Fraction

import pytest

from tests.helpers import bare, filed
from timetoalign.alignment import AlignmentBundle, MatchClaim
from timetoalign.alignment.claims import ClaimNode
from timetoalign.core import CHUNK, Coordinate, TimeUnit
from timetoalign.timelines import TimelineGroup
from timetoalign.timelines.types import ContinuousLogicalTimeline

from .helpers import conceptual_claim, nomatch_claim


def _track(
    *claims: tuple[str, str],
    b_name: str | None = None,
    midi: bool = False,
    shared: bool = False,
) -> AlignmentBundle:
    """The shape of a track with its excerpt: the root ``T`` holding ``E``
    (offset 10, length 20); group ``A`` of ``E``; groups ``B``, ``C``, ``D`` of
    the roots ``b``, ``c``, ``d``; one conceptual claim per pair in *claims*.

    With *midi*, the root ``m`` holds the span child ``s`` (offset 0, length
    20), a member of ``A``; with *shared*, ``T`` also holds ``F`` (offset 0,
    length 10), a member of ``B``."""
    bundle = AlignmentBundle(id="track")
    track = ContinuousLogicalTimeline(length=40, uid="T")
    excerpt = ContinuousLogicalTimeline(length=20, uid="E")
    track.add_child(excerpt, offset=10)
    first = [excerpt]
    if midi:
        root = ContinuousLogicalTimeline(length=20, uid="m")
        span = ContinuousLogicalTimeline(length=20, uid="s")
        root.add_child(span, offset=0)
        first.append(span)
    bundle.add_group(TimelineGroup(id="A", timelines=first))
    for group_id, root_id in (("B", "b"), ("C", "c"), ("D", "d")):
        members = [ContinuousLogicalTimeline(length=20, uid=root_id)]
        if shared and group_id == "B":
            second = ContinuousLogicalTimeline(length=10, uid="F")
            track.add_child(second, offset=0)
            members.append(second)
        name = b_name if group_id == "B" else None
        bundle.add_group(TimelineGroup(id=group_id, name=name, timelines=members))
    bundle.add_match_claims(_claims(claims))
    return bundle


def _claims(pairs: tuple[tuple[str, str], ...]) -> list[MatchClaim]:
    """One conceptual claim per pair, naming events no timeline holds."""
    return [
        conceptual_claim(left, f"ev_{left}", right, f"ev_{right}", id=f"claim_{index}")
        for index, (left, right) in enumerate(pairs)
    ]


@pytest.mark.parametrize(
    ("pairs", "expected"),
    [
        ((("E", "b"), ("E", "c")), (("A", "B", "C"),)),
        ((("b", "c"),), (("B", "C"),)),
        ((), ()),
        ((("T", "b"),), (("A", "B"),)),
    ],
    ids=["hanging-first", "two-roots", "no-claim", "ancestor-card"],
)
def test_stacks_follow_the_rule(
    pairs: tuple[tuple[str, str], ...], expected: tuple[tuple[str, ...], ...]
) -> None:
    """Cases (a)-(d): the TimeLineEditor's expected values on its shape."""
    bundle = _track(*pairs)

    assert bundle.stacks is None
    assert bundle.record_stacks() == expected
    assert bundle.stacks == expected
    written = bare(bundle.to_dict())
    assert written["graphical"]["stacks"] == [list(stack) for stack in expected]


def test_an_ancestor_card_counts_for_its_one_group() -> None:
    """Case (h): the root ``m``, no member and drawn only behind ``A``'s
    frame, is drawn in ``A``, so claims on it link ``A``."""
    bundle = _track(("m", "b"), ("m", "c"), midi=True)
    assert bundle.record_stacks() == (("A", "B", "C"),)


def test_a_shared_root_links_nothing() -> None:
    """Case (i): ``T``, above members of ``A`` and ``B``, is drawn in neither."""
    bundle = _track(("T", "c"), ("T", "d"), ("T", "b"), shared=True)
    assert bundle.record_stacks() == ()


def test_drawing_order_decides_within_a_part() -> None:
    """A stated item order, then names, order the items of a stack."""
    stated = _track(("b", "c"))
    stated.item_order = ["C", "B"]
    assert stated.record_stacks() == (("C", "B"),)

    named = _track(("b", "c"), b_name="Zed")
    assert named.record_stacks() == (("C", "B"),)


def test_stated_stacks_are_kept_unless_overwritten() -> None:
    """Case (e): recording once; ``overwrite`` replaces."""
    bundle = _track(("E", "b"), ("E", "c"))
    bundle.stacks = [["D", "B"]]

    assert bundle.record_stacks() == (("D", "B"),)
    assert bundle.stacks == (("D", "B"),)
    assert bundle.record_stacks(overwrite=True) == (("A", "B", "C"),)
    assert bundle.stacks == (("A", "B", "C"),)

    none = _track(("E", "b"))
    none.stacks = []
    assert none.record_stacks() == ()
    assert none.record_stacks(overwrite=True) == (("A", "B"),)


@pytest.mark.parametrize("minimal", [True, False])
def test_stacks_round_trip(minimal: bool) -> None:
    """Case (f): written with file ids, read back equal; absent stays absent."""
    bundle = _track()
    absent = bundle.to_dict(minimal=minimal)
    assert "stacks" not in absent.get("graphical", {})
    assert AlignmentBundle.from_dict(absent).stacks is None

    bundle.stacks = [["B", "A", "C"]]
    written = bundle.to_dict(minimal=minimal)
    assert written["graphical"]["stacks"] == [["#B", "#A", "#C"]]
    read = AlignmentBundle.from_dict(written)
    assert read.stacks == (("B", "A", "C"),)
    assert read.to_dict(minimal=minimal) == written

    bundle.stacks = []
    written = bundle.to_dict(minimal=minimal)
    assert written["graphical"]["stacks"] == []
    assert AlignmentBundle.from_dict(written).stacks == ()

    bundle.stacks = None
    assert "stacks" not in bundle.to_dict(minimal=minimal).get("graphical", {})


def test_stacks_read_from_a_manifest() -> None:
    """A manifest's ``graphical.stacks`` reads to the property."""
    data = bare(_track().to_dict())
    data.setdefault("graphical", {})["stacks"] = [["C", "B"]]
    assert AlignmentBundle.from_dict(filed(data)).stacks == (("C", "B"),)


def test_setting_a_string_is_refused() -> None:
    """A string is no sequence of stacks, nor of ids."""
    bundle = _track()
    with pytest.raises(TypeError, match="not the string 'AB'"):
        bundle.stacks = "AB"
    with pytest.raises(TypeError, match="not the string 'AB'"):
        bundle.stacks = ["AB"]
    assert bundle.stacks is None


def test_any_claim_kind_links_its_timelines() -> None:
    """Only the nodes' timelines are read: a NOMATCH claim links as well."""
    bundle = _track()
    bundle.add_match_claims([nomatch_claim("E", "ev_E", "b", id="claim_nomatch")])
    assert bundle.record_stacks() == (("A", "B"),)


def test_chunk_and_three_node_claims_link_like_any_other() -> None:
    """A CHUNK claim links its two timelines; three nodes link three items."""
    chunk = _track()
    chunk.add_match_claims(
        [
            MatchClaim(
                nodes=tuple(
                    ClaimNode(
                        timeline_id=timeline_id,
                        event_id=CHUNK,
                        start=Coordinate(Fraction(1), TimeUnit("quarters")),
                    )
                    for timeline_id in ("b", "c")
                ),
                id="claim_chunk",
            )
        ]
    )
    assert chunk.record_stacks() == (("B", "C"),)

    three = _track()
    three.add_match_claims(
        [
            MatchClaim(
                nodes=tuple(
                    ClaimNode(timeline_id=timeline_id, event_id=f"ev_{timeline_id}")
                    for timeline_id in ("b", "c", "d")
                ),
                is_synchronous=False,
                id="claim_three",
            )
        ]
    )
    assert three.record_stacks() == (("B", "C", "D"),)


def test_an_ungrouped_root_stacks_after_the_groups() -> None:
    """An ungrouped root is an item; groups come first in drawing order."""
    bundle = _track()
    bundle.add_timeline(ContinuousLogicalTimeline(length=20, uid="0u"))
    bundle.add_match_claims(_claims((("0u", "b"),)))
    assert bundle.record_stacks() == (("B", "0u"),)


def test_stacks_stand_by_their_earliest_item() -> None:
    """Two stacks: the one whose earliest item comes first stands first,
    though its hanging item, which leads it, comes later."""
    bundle = AlignmentBundle(id="two")
    for group_id in ("A", "B", "C"):
        root = ContinuousLogicalTimeline(length=20, uid=group_id.lower())
        bundle.add_group(TimelineGroup(id=group_id, timelines=[root]))
    root = ContinuousLogicalTimeline(length=40, uid="r")
    child = ContinuousLogicalTimeline(length=20, uid="z")
    root.add_child(child, offset=10)
    bundle.add_group(TimelineGroup(id="Z", timelines=[child]))
    bundle.item_order = ["A", "B", "Z", "C"]
    bundle.add_match_claims(_claims((("a", "z"), ("b", "c"))))

    assert bundle.record_stacks() == (("Z", "A"), ("B", "C"))
