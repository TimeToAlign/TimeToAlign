"""MatchClaims as sets of nodes: pairs, repeats, refusals and exact round trips.

Strategy: ``tests/alignment/README.md``, "MatchClaims as Sets of Nodes".
"""

from __future__ import annotations

import re
from fractions import Fraction
from pathlib import Path

import pyarrow as pa
import pytest
from pydantic import ValidationError
from timetoshare.tables import MATCH_CLAIM_SCHEMA

from timetoalign.alignment.claims import ClaimNode, MatchClaim, MatchClaimField
from timetoalign.alignment.graph import MatchGraph
from timetoalign.alignment.stamp_table import _table_anchors
from timetoalign.core import Coordinate
from timetoalign.core.ids import CHUNK, NOMATCH, reset_content_minters
from timetoalign.timelines.types import (
    ContinuousLogicalTimeline,
    ContinuousPhysicalTimeline,
)

AXES = {
    "score": ("quarters", "fraction"),
    "take_1": ("seconds", "float"),
    "take_2": ("seconds", "float"),
}


def node(timeline_id: str, event_id: str, start=None, end=None, **kwargs) -> ClaimNode:
    """A node, its coordinates in its timeline's unit."""
    unit = AXES[timeline_id][0]
    return ClaimNode(
        timeline_id=timeline_id,
        event_id=event_id,
        start=None if start is None else Coordinate(start, unit),
        end=None if end is None else Coordinate(end, unit),
        **kwargs,
    )


def claim(*nodes: ClaimNode, **kwargs) -> MatchClaim:
    """A claim of the given nodes, its id minted from its content."""
    return MatchClaim(nodes=nodes, **kwargs)


def anchor_values(anchors) -> list[tuple]:
    """Each anchor as its two timelines and two exact values."""
    return [
        (
            a.timeline_a_id,
            a.coordinate_a.value,
            a.timeline_b_id,
            a.coordinate_b.value,
        )
        for a in anchors
    ]


SCORE = node("score", "m1", Fraction(1, 3))
TAKE_1 = node("take_1", CHUNK, 1.5)
TAKE_2 = node("take_2", CHUNK, 2.0)


class TestThreeNodesArePairs:
    """A claim of three nodes gives the anchors of its three two-node claims."""

    @pytest.mark.parametrize(
        ("x", "y", "pair"),
        [
            ("score", "take_1", (SCORE, TAKE_1)),
            ("score", "take_2", (SCORE, TAKE_2)),
            ("take_1", "take_2", (TAKE_1, TAKE_2)),
            ("take_2", "score", (TAKE_2, SCORE)),
        ],
    )
    def test_pair(self, x: str, y: str, pair: tuple[ClaimNode, ClaimNode]) -> None:
        three = claim(SCORE, TAKE_1, TAKE_2)
        two = claim(*pair)
        assert anchor_values(three.anchors(x, y)) == anchor_values(two.anchors(x, y))
        assert len(three.anchors(x, y)) == 1

    def test_all_anchors(self) -> None:
        assert anchor_values(claim(SCORE, TAKE_1, TAKE_2).anchors()) == [
            ("score", Fraction(1, 3), "take_1", 1.5),
            ("score", Fraction(1, 3), "take_2", 2.0),
            ("take_1", 1.5, "take_2", 2.0),
        ]


class TestRepeat:
    """Two nodes on one timeline: both positions, one anchor to the score each."""

    def test_positions_and_anchors(self) -> None:
        repeat = claim(SCORE, node("take_1", CHUNK, 1.5), node("take_1", CHUNK, 61.5))
        values = repeat.get_coordinates_for(["take_1"], format="coordinate")
        assert [c.value for c in values] == [1.5, 61.5]
        assert anchor_values(repeat.anchors("score", "take_1")) == [
            ("score", Fraction(1, 3), "take_1", 1.5),
            ("score", Fraction(1, 3), "take_1", 61.5),
        ]


def table_of(*claims: MatchClaim) -> pa.Table:
    """The package table of the claims, for the reader's refusals."""
    return MatchClaimField.from_claims(list(claims)).table


def with_nodes(table: pa.Table, rows: list[list[dict | None] | None]) -> pa.Table:
    """*table* with its ``nodes`` column replaced, coordinates as memory cells."""
    from timetoalign.core.time import coordinate_cells

    node_type = table.schema.field("nodes").type.value_type
    built = []
    for row in rows:
        if row is None:
            built.append(None)
            continue
        items = []
        for item in row:
            if item is None:
                items.append(None)
                continue
            filled = {name: None for name in node_type.names}
            filled.update(item)
            for name in ("start", "end"):
                if filled[name] is not None:
                    filled[name] = coordinate_cells([filled[name]]).to_pylist()[0]
            items.append(filled)
        built.append(items)
    column = pa.array(built, type=table.schema.field("nodes").type)
    return table.set_column(
        table.schema.get_field_index("nodes"), table.schema.field("nodes"), column
    )


def q(value) -> Coordinate:
    return Coordinate(value, "quarters")


def s(value) -> Coordinate:
    return Coordinate(value, "seconds")


class TestRefusals:
    """Each rule refused with its exact message, by the scalar and the reader."""

    @pytest.mark.parametrize(
        ("nodes", "synchronous", "message"),
        [
            (
                [{"timeline_id": "score", "event_id": "m1", "start": q(1)}],
                True,
                "MatchClaim table row 0 holds fewer than two nodes; a MatchClaim "
                "has at least two.",
            ),
            (
                [
                    {"timeline_id": "score", "event_id": "m1", "start": q(1)},
                    {"timeline_id": "take_1", "event_id": NOMATCH},
                ],
                True,
                f"MatchClaim table row 0 nodes[1] names {NOMATCH} on a synchronous "
                f"MatchClaim; {NOMATCH} stands only on a MatchClaim that is not "
                f"synchronous.",
            ),
            (
                [
                    {"timeline_id": "score", "event_id": NOMATCH},
                    {"timeline_id": "take_1", "event_id": NOMATCH},
                ],
                False,
                f"MatchClaim table row 0 names {NOMATCH} on every node; a NOMATCH "
                f"MatchClaim names an event on at least one node.",
            ),
            (
                [
                    {"timeline_id": "score", "event_id": "m1"},
                    {"timeline_id": "take_1", "event_id": NOMATCH, "event_name": "x"},
                ],
                False,
                f"MatchClaim table row 0 nodes[1] is {NOMATCH} and has a name; a "
                f"NOMATCH node has no name.",
            ),
            (
                [
                    {"timeline_id": "score", "event_id": "m1"},
                    {"timeline_id": "take_1", "event_id": NOMATCH, "start": s(1.0)},
                ],
                False,
                f"MatchClaim table row 0 nodes[1] is {NOMATCH} and holds a "
                f"coordinate; a NOMATCH node holds none.",
            ),
            (
                [
                    {"timeline_id": "score", "event_id": "m1", "end": q(2)},
                    {"timeline_id": "take_1", "event_id": "t1"},
                ],
                False,
                "MatchClaim table row 0 nodes[0] has an end but no start.",
            ),
            (
                [
                    {"timeline_id": "score", "event_id": "m1", "start": q(1)},
                    {"timeline_id": "take_1", "event_id": "t1"},
                ],
                True,
                "MatchClaim table row 0 nodes[1] holds no start; every node of a "
                "synchronous MatchClaim holds one.",
            ),
            (
                [
                    {
                        "timeline_id": "score",
                        "event_id": "m1",
                        "start": q(1),
                        "end": q(2),
                    },
                    {"timeline_id": "take_1", "event_id": CHUNK, "start": s(1.0)},
                ],
                True,
                "MatchClaim table row 0 is synchronous and holds an end on some of "
                "its nodes only; every node has an end, or none (an interval or an "
                "instant as a whole).",
            ),
            (
                [
                    {"timeline_id": "score", "event_id": "m1", "start": q(1)},
                    {"timeline_id": "take_1", "event_id": CHUNK, "start": s(1.0)},
                    {"timeline_id": "take_1", "event_id": CHUNK, "start": s(1.0)},
                ],
                True,
                "MatchClaim table row 0 holds two identical nodes on timeline "
                "'take_1' (same event, start and end).",
            ),
            (
                [
                    {"timeline_id": "score", "event_id": "m1", "start": q(1)},
                    {"timeline_id": "score", "event_id": "m2", "start": s(1.0)},
                ],
                True,
                "The MatchClaim table holds coordinates of timeline 'score' in "
                "quarters (fraction) and seconds (float): the coordinates of one "
                "timeline are on its one axis.",
            ),
        ],
    )
    def test_reader_refuses(self, nodes, synchronous, message) -> None:
        base = table_of(claim(SCORE, TAKE_1, id="claim_a"))
        table = with_nodes(base, [nodes]).set_column(
            1, base.schema.field("is_synchronous"), pa.array([synchronous])
        )
        with pytest.raises(ValueError) as caught:
            MatchClaimField.from_table(table)
        assert str(caught.value) == message

    def test_reader_refuses_two_nomatch_on_one_timeline(self) -> None:
        base = table_of(claim(SCORE, TAKE_1, id="claim_a"))
        table = with_nodes(
            base,
            [
                [
                    {"timeline_id": "score", "event_id": "m1"},
                    {"timeline_id": "take_1", "event_id": NOMATCH},
                    {"timeline_id": "take_1", "event_id": NOMATCH},
                ]
            ],
        ).set_column(1, base.schema.field("is_synchronous"), pa.array([False]))
        with pytest.raises(ValueError) as caught:
            MatchClaimField.from_table(table)
        assert str(caught.value) == (
            f"MatchClaim table row 0 names {NOMATCH} twice on timeline 'take_1'; "
            f"at most one NOMATCH node per timeline."
        )

    @pytest.mark.parametrize("is_synchronous", [True, False])
    def test_reader_refuses_a_chunk_node_without_a_start(
        self, is_synchronous: bool
    ) -> None:
        table = with_nodes(
            table_of(claim(SCORE, TAKE_1)),
            [
                [
                    {"timeline_id": "score", "event_id": "m1", "start": q(1)},
                    {"timeline_id": "take_1", "event_id": CHUNK},
                ]
            ],
        )
        table = table.set_column(
            1, table.schema.field("is_synchronous"), pa.array([is_synchronous])
        )
        with pytest.raises(ValueError) as caught:
            MatchClaimField.from_table(table)
        assert str(caught.value) == (
            f"MatchClaim table row 0 nodes[1] is {CHUNK} without a start."
        )

    @pytest.mark.parametrize("is_synchronous", [True, False])
    def test_scalar_refuses_a_chunk_node_without_a_start(
        self, is_synchronous: bool
    ) -> None:
        with pytest.raises(
            ValueError,
            match=re.escape(f"MatchClaim nodes[1] is {CHUNK} without a start."),
        ):
            claim(SCORE, node("take_1", CHUNK), is_synchronous=is_synchronous)

    def test_from_events_makes_no_chunk_node_without_a_position(self) -> None:
        score = ContinuousLogicalTimeline(length=8, uid="score")
        take = ContinuousPhysicalTimeline(length=8, uid="take_1")
        with pytest.raises(ValueError) as caught:
            MatchClaim.from_events(
                {"id": "m1", "start": 1}, score, {}, take, is_synchronous=False
            )
        assert str(caught.value) == (
            f"MatchClaim.from_events nodes[1] is {CHUNK} without a start: an "
            f"event dict without an id states a position, under 'start'."
        )

    @pytest.mark.parametrize(
        ("build", "message"),
        [
            (
                lambda: claim(SCORE),
                "A MatchClaim has at least two nodes; this one has 1.",
            ),
            (
                lambda: claim(SCORE, node("take_1", "t1")),
                "MatchClaim nodes[1] (timeline 'take_1') has no start: every node "
                "of a synchronous MatchClaim has one. Use is_synchronous=False for "
                "conceptual and NOMATCH claims.",
            ),
            (
                lambda: claim(node("score", "m1", 1, 2), TAKE_1),
                "MatchClaim nodes[1] has no end, nodes[0] has one: every node of a "
                "synchronous MatchClaim has an end, or none (an interval or an "
                "instant as a whole).",
            ),
            (
                lambda: claim(SCORE, node("take_1", "t1", 1.5, 2.5)),
                "MatchClaim nodes[1] has an end, nodes[0] none: every node of a "
                "synchronous MatchClaim has an end, or none (an interval or an "
                "instant as a whole).",
            ),
            (
                lambda: claim(
                    node("score", "m1"),
                    node("take_1", NOMATCH),
                    node("take_1", NOMATCH),
                    is_synchronous=False,
                ),
                f"MatchClaim nodes[2] is a second {NOMATCH} node on timeline "
                f"'take_1': at most one per timeline.",
            ),
            (
                lambda: node("score", "m1", end=2),
                "A node on timeline 'score' has an end but no start.",
            ),
        ],
        ids=[
            "fewer-than-two",
            "synchronous-without-start",
            "end-missing-on-some",
            "end-on-some",
            "two-nomatch-on-one-timeline",
            "end-without-start",
        ],
    )
    def test_scalar_refuses(self, build, message: str) -> None:
        with pytest.raises(ValidationError) as caught:
            build()
        assert str(caught.value.errors()[0]["ctx"]["error"]) == message

    def test_scalar_refuses_identical_nodes(self) -> None:
        with pytest.raises(
            ValueError,
            match=re.escape("MatchClaim nodes[1] and nodes[2] are identical"),
        ):
            claim(SCORE, TAKE_1, node("take_1", CHUNK, 1.5))

    def test_unwritable_coordinate(self) -> None:
        with pytest.raises(ValueError) as caught:
            MatchClaimField.from_node_columns(
                [0, 0],
                ["score", "take_1"],
                ["m1", CHUNK],
                [1, float("nan")],
                timelines=AXES,
            )
        assert str(caught.value) == (
            "MatchClaim table row 0 nodes[1].start: the coordinate is null."
        )

    @pytest.mark.parametrize(
        ("event_ids", "starts", "message"),
        [
            # Each refusal names the row as the caller labelled it (7), not
            # its position among the claims made (1).
            (
                ["m1", CHUNK, "m2", None],
                [1, 1.5, 2, 2.5],
                "Row 7 nodes[1] names nothing: a node of a MatchClaim names an "
                f"event, or {CHUNK} for a position on a timeline holding no event "
                f"for it, or {NOMATCH}.",
            ),
            (
                ["m1", CHUNK, "m2", CHUNK],
                [1, 1.5, 2, float("nan")],
                "MatchClaim table row 7 nodes[1].start: the coordinate is null.",
            ),
            (
                ["m1", CHUNK, "m2", NOMATCH],
                [1, 1.5, 2, None],
                f"MatchClaim table row 7 nodes[1] names {NOMATCH} on a synchronous "
                f"MatchClaim; {NOMATCH} stands only on a MatchClaim that is not "
                f"synchronous.",
            ),
        ],
    )
    def test_refusals_name_the_callers_row(
        self, event_ids: list, starts: list, message: str
    ) -> None:
        with pytest.raises(ValueError) as caught:
            MatchClaimField.from_node_columns(
                [3, 3, 7, 7],
                ["score", "take_1", "score", "take_1"],
                event_ids,
                starts,
                timelines=AXES,
            )
        assert str(caught.value) == message


def round_trips(field: MatchClaimField, tmp_path: Path) -> list[MatchClaimField]:
    """Every reading of *field*'s written forms."""
    return [
        MatchClaimField.from_table(field.table),
        MatchClaimField.from_package_table(field.package_table),
        MatchClaimField.from_dict(field.to_dict()),
        MatchClaimField.from_claims(list(field)),
        MatchClaimField.from_parquet(
            field.to_parquet(tmp_path / "match_claims.parquet")
        ),
    ]


class TestRoundTrips:
    """Every written form reads back equal, Fractions as Fractions."""

    def test_three_nodes_exact(self, tmp_path: Path) -> None:
        field = MatchClaimField.from_claims(
            [
                claim(SCORE, TAKE_1, TAKE_2, id="claim_a"),
                claim(
                    node("score", "m2", Fraction(2, 4)),
                    node("take_1", "o2", 3.0),
                    id="claim_b",
                ),
            ]
        )
        assert field.package_table.schema.field("nodes").type == (
            MATCH_CLAIM_SCHEMA.field("nodes").type
        )
        for read in round_trips(field, tmp_path):
            assert read == field
            starts = [n.start.value for c in read for n in c.nodes]
            assert starts == [Fraction(1, 3), 1.5, 2.0, Fraction(1, 2), 3.0]
            assert type(starts[0]) is Fraction and type(starts[3]) is Fraction

    def test_unsynchronous_with_coordinates(self, tmp_path: Path) -> None:
        from timetoalign.timelines.types import (
            ContinuousLogicalTimeline,
            ContinuousPhysicalTimeline,
        )

        score = ContinuousLogicalTimeline(length=16, uid="score")
        take = ContinuousPhysicalTimeline(length=60.0, uid="take_1")
        made = MatchClaim.from_events(
            {"id": "m1", "start": Fraction(1, 3)},
            score,
            {"id": "o1"},
            take,
            is_synchronous=False,
            id="claim_c",
        )
        assert [n.start for n in made.nodes] == [
            Coordinate(Fraction(1, 3), "quarters"),
            None,
        ]
        assert made.anchors() == []
        field = MatchClaimField.from_claims([made])
        for read in round_trips(field, tmp_path):
            assert list(read) == [made]


class TestFromNodeColumns:
    """One entry per node builds the claims from_claims builds."""

    def test_equals_from_claims(self) -> None:
        field = MatchClaimField.from_node_columns(
            [7, 3, 7, 7, 3],
            ["score", "score", "take_1", "take_2", "take_1"],
            ["m1", "m2", CHUNK, CHUNK, "o2"],
            [Fraction(1, 3), Fraction(2, 4), 1.5, 2.0, 3.0],
            timelines=AXES,
            seed=0,
        )
        expected = [
            claim(
                node("score", "m2", Fraction(1, 2)),
                node("take_1", "o2", 3.0),
                id=field[0].id,
            ),
            claim(SCORE, TAKE_1, TAKE_2, id=field[1].id),
        ]
        assert list(field) == expected


class TestNodeOrder:
    """Node order carries no meaning: identity reads the canonical node order."""

    def test_reversed_claim_mints_the_same_id_and_is_equal(self) -> None:
        written = claim(SCORE, TAKE_1, TAKE_2)
        reset_content_minters()
        reversed_ = claim(TAKE_2, TAKE_1, SCORE)
        assert reversed_.id == written.id
        assert reversed_ == written
        assert hash(reversed_) == hash(written)
        assert reversed_.nodes == (TAKE_2, TAKE_1, SCORE)
        assert written.nodes == (SCORE, TAKE_1, TAKE_2)
        other = claim(SCORE, TAKE_1, node("take_2", CHUNK, 2.5), id=written.id)
        assert other != written

    def test_reversed_rows_mint_the_same_ids(self) -> None:
        def minted(nodes: list[ClaimNode]) -> MatchClaimField:
            table = table_of(claim(*nodes, id="claim_a"))
            table = table.set_column(
                0, table.schema.field("id"), pa.array([None], pa.string())
            )
            return MatchClaimField.from_table(table)

        written = minted([SCORE, TAKE_1, TAKE_2])
        reset_content_minters()
        reversed_ = minted([TAKE_2, TAKE_1, SCORE])
        assert reversed_[0].id == written[0].id
        assert reversed_[0].nodes == (TAKE_2, TAKE_1, SCORE)
        reset_content_minters()
        assert minted([SCORE, TAKE_1, node("take_2", CHUNK, 2.5)])[0].id != (
            written[0].id
        )

    def test_rewritten_with_reordered_nodes_succeeds(self, tmp_path: Path) -> None:
        MatchClaimField.from_claims(
            [claim(SCORE, TAKE_1, TAKE_2, id="claim_a")]
        ).to_parquet(tmp_path)
        reordered = claim(TAKE_2, TAKE_1, SCORE, id="claim_a")
        MatchClaimField.from_claims([reordered]).to_parquet(tmp_path)
        read = MatchClaimField.from_parquet(tmp_path).to_claims()
        assert read == [reordered]
        assert read[0].nodes == (TAKE_2, TAKE_1, SCORE)

        # TAKE_2 is first in the file and last in the canonical order: the
        # refusal names it where the file holds it.
        moved = claim(node("take_2", CHUNK, 2.5), TAKE_1, SCORE, id="claim_a")
        with pytest.raises(ValueError) as caught:
            MatchClaimField.from_claims([moved]).to_parquet(tmp_path)
        assert str(caught.value) == (
            "The new MatchClaim table changes the MatchClaim 'claim_a' of the "
            "existing one in 'nodes[0].start.value': only a MatchClaim's "
            "provenance may change; a correction is a new MatchClaim under a new id."
        )

    def test_reversed_claim_gives_the_same_anchors(self) -> None:
        written = claim(SCORE, TAKE_1, TAKE_2)
        reversed_ = claim(TAKE_2, TAKE_1, SCORE)
        expected = [
            ("score", Fraction(1, 3), "take_1", 1.5),
            ("score", Fraction(1, 3), "take_2", 2.0),
            ("take_1", 1.5, "take_2", 2.0),
        ]
        assert anchor_values(written.anchors()) == expected
        assert anchor_values(reversed_.anchors()) == expected
        assert anchor_values(reversed_.anchors("take_2")) == anchor_values(
            written.anchors("take_2")
        )
        assert anchor_values(written.anchors("take_2")) == [
            ("take_2", 2.0, "score", Fraction(1, 3)),
            ("take_2", 2.0, "take_1", 1.5),
        ]

    def test_reversed_rows_give_the_same_table_anchors(self) -> None:
        from timetoalign.alignment.stamp_table import _table_anchors

        def read(*nodes: ClaimNode) -> list[tuple]:
            rows = MatchClaimField.from_claims([claim(*nodes)])
            return [(a, ca.value, b, cb.value) for a, ca, b, cb in _table_anchors(rows)]

        assert (
            read(TAKE_2, TAKE_1, SCORE)
            == read(SCORE, TAKE_1, TAKE_2)
            == [
                ("score", Fraction(1, 3), "take_1", 1.5),
                ("score", Fraction(1, 3), "take_2", 2.0),
                ("take_1", 1.5, "take_2", 2.0),
            ]
        )

    def test_repeat_stored_either_way_gives_the_same_anchors_and_closure(self) -> None:
        from timetoalign.alignment import AlignmentBundle
        from timetoalign.core import IdCoordinate
        from timetoalign.core.enums import TimeUnit

        early = node("take_1", CHUNK, 1.5)
        late = node("take_1", CHUNK, 41.5)
        early_first = claim(SCORE, early, late)
        late_first = claim(late, SCORE, early)
        assert anchor_values(late_first.anchors()) == anchor_values(
            early_first.anchors()
        )
        assert anchor_values(late_first.anchors("score")) == [
            ("score", Fraction(1, 3), "take_1", 1.5),
            ("score", Fraction(1, 3), "take_1", 41.5),
        ]

        reached = []
        for stored in (early_first, late_first):
            bundle = AlignmentBundle()
            bundle.add_timeline(
                ContinuousLogicalTimeline(length=16, uid="score"), as_group="score"
            )
            bundle.add_timeline(
                ContinuousPhysicalTimeline(length=60.0, uid="take_1"), as_group="take_1"
            )
            bundle.add_match_claims([stored])
            stamp = bundle.get_matchstamp_at(
                IdCoordinate(Fraction(1, 3), TimeUnit.quarters, "score")
            )
            reached.append(
                {key: coordinate.value for key, coordinate in stamp.coordinates.items()}
            )
        assert reached[0] == reached[1] == {"score": Fraction(1, 3), "take_1": 1.5}


class TestChunkOnAnyClaim:
    """A CHUNK node with a start on a claim that is not synchronous (README
    item 8)."""

    CLAIM = claim(node("score", "m1"), node("take_1", CHUNK, 1.5), is_synchronous=False)

    def test_scalar(self) -> None:
        assert self.CLAIM.nodes[1].event_id == CHUNK
        assert self.CLAIM.nodes[1].start == Coordinate(1.5, "seconds")
        assert self.CLAIM.anchors() == []

    def test_table_round_trip(self, tmp_path: Path) -> None:
        assert MatchClaimField.from_table(table_of(self.CLAIM)).to_claims() == [
            self.CLAIM
        ]
        MatchClaimField.from_claims([self.CLAIM]).to_parquet(tmp_path)
        read = MatchClaimField.from_parquet(tmp_path).to_claims()
        assert read == [self.CLAIM]
        assert read[0].nodes[1].start == Coordinate(1.5, "seconds")


class TestEveryPairIsAnAnchor:
    """Pairs of nodes on one timeline give anchors, duplicates kept (README
    item 9)."""

    CLAIM = claim(
        SCORE,
        node("take_1", CHUNK, 61.5),
        node("take_1", "e1", 1.5),
        node("take_1", CHUNK, 1.5),
    )
    EXPECTED = [
        ("score", Fraction(1, 3), "take_1", 1.5),
        ("score", Fraction(1, 3), "take_1", 61.5),
        ("score", Fraction(1, 3), "take_1", 1.5),
        ("take_1", 1.5, "take_1", 61.5),
        ("take_1", 1.5, "take_1", 1.5),
        ("take_1", 61.5, "take_1", 1.5),
    ]

    def test_scalar_anchors(self) -> None:
        assert anchor_values(self.CLAIM.anchors()) == self.EXPECTED

    def test_table_anchors_agree(self) -> None:
        read = _table_anchors(MatchClaimField.from_claims([self.CLAIM]))
        assert [(a, x.value, b, y.value) for a, x, b, y in read] == self.EXPECTED

    def test_graph_joins_the_two_positions_of_the_recording(self) -> None:
        graph = MatchGraph(claims=[self.CLAIM])
        assert {frozenset(edge) for edge in graph._graph.edges()} == {
            frozenset({("score", Fraction(1, 3)), ("take_1", 1.5)}),
            frozenset({("score", Fraction(1, 3)), ("take_1", 61.5)}),
            frozenset({("take_1", 1.5), ("take_1", 61.5)}),
            frozenset({("take_1", 1.5)}),
        }
