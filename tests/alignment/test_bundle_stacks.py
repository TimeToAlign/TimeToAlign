"""The stacks of a bundle's block, recorded from its MatchClaims.

The cases and expected values are those of the TimeLineEditor's own
implementation of the rule, on the same shape (see the README, "Stacks
recorded from MatchClaims").
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from tests.helpers import bare, filed
from timetoalign.alignment import AlignmentBundle, MatchClaim
from timetoalign.timelines import TimelineGroup
from timetoalign.timelines.types import ContinuousLogicalTimeline

from .helpers import conceptual_claim, nomatch_claim

# The Musical Themes Dataset's checkout: MUSICAL_THEMES_DATASET, else a
# sibling of this repository's checkout.
MTD_MANIFEST = (
    Path(
        os.environ.get(
            "MUSICAL_THEMES_DATASET",
            Path(__file__).resolve().parents[3] / "musical_themes_dataset",
        )
    )
    / "manifests"
    / "bach"
    / "bwv1065.tts.yaml"
)


def _track(*claims: tuple[str, str], b_name: str | None = None) -> AlignmentBundle:
    """The shape of a track with its excerpt: the root ``T`` holding ``E``
    (offset 10, length 20); group ``A`` of ``E``; groups ``B``, ``C``, ``D`` of
    the roots ``b``, ``c``, ``d``; one conceptual claim per pair in *claims*."""
    bundle = AlignmentBundle(id="track")
    track = ContinuousLogicalTimeline(length=40, uid="T")
    excerpt = ContinuousLogicalTimeline(length=20, uid="E")
    track.add_child(excerpt, offset=10)
    bundle.add_group(TimelineGroup(id="A", timelines=[excerpt]))
    for group_id, root_id in (("B", "b"), ("C", "c"), ("D", "d")):
        root = ContinuousLogicalTimeline(length=20, uid=root_id)
        name = b_name if group_id == "B" else None
        bundle.add_group(TimelineGroup(id=group_id, name=name, timelines=[root]))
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
        ((("T", "b"),), ()),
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


def test_mtd_manifest_records_its_stack() -> None:
    """Case (g): the real MTD manifest, read with its package."""
    if not MTD_MANIFEST.exists():
        pytest.skip(f"{MTD_MANIFEST} is not in this checkout")
    bundle = AlignmentBundle.from_file(MTD_MANIFEST)
    if len(bundle.match_claim_table) == 0:
        pytest.skip("the manifest's package holds no MatchClaims yet")
    names = {group.id: group.name for group in bundle.groups.values()}

    stacks = bundle.record_stacks(overwrite=True)

    # The package's claims link the aligned excerpt (which hangs on the
    # recording's root) with the corrected annotation only; the claims on
    # the recording's root, an ancestor card, link nothing.
    assert [[names[item] for item in stack] for stack in stacks] == [
        ["B81 (MTD 0167), EDM-alig", "B81 (MTD 0167), EDM-corr"]
    ]
