"""The parses a MatchClaim's nodes name: held, refused, written and read back.

Values in tests/alignment/README.md, section "The Parses a MatchClaim's Nodes Name".
"""

from __future__ import annotations

from fractions import Fraction
from pathlib import Path

import pytest
from timetoshare.tables import package_problems, read_table

from timetoalign.alignment import AlignmentBundle, Chunks, Package, ParquetLayout
from timetoalign.alignment.claims import MatchClaimField
from timetoalign.core.ids import CHUNK
from timetoalign.storage import Parse
from timetoalign.timelines.types import (
    ContinuousLogicalTimeline,
    ContinuousPhysicalTimeline,
)

_DATE = "2026-11-30T08:00:00Z"

_BEATS = Parse(
    id="parse_beats", parser="BeatAnnotations", parser_version="1", date=_DATE
)
_MEASURES = Parse(
    id="parse_measures", parser="MeasureAnnotations", parser_version="2", date=_DATE
)
_UNUSED = Parse(id="parse_unused", parser="Unused", parser_version="1", date=_DATE)

_LAYOUTS: list[ParquetLayout] = ["file", "per_write", Chunks()]


def _bundle() -> tuple[AlignmentBundle, MatchClaimField]:
    """The bundle ``cp`` of two timelines without events, and its claim."""
    score = ContinuousLogicalTimeline(length=16, uid="cp_score")
    take = ContinuousPhysicalTimeline(length=10.0, uid="cp_take")
    bundle = AlignmentBundle(id="cp")
    bundle.add_timeline(score)
    bundle.add_timeline(take)
    field = MatchClaimField.from_node_columns(
        rows=[0, 0],
        timeline_ids=["cp_score", "cp_take"],
        event_ids=[CHUNK, CHUNK],
        starts=[Fraction(1, 2), 1.25],
        parse_ids=["parse_measures", "parse_beats"],
        timelines=[score, take],
        seed=0,
    )
    return bundle, field


def _node_parses(bundle: AlignmentBundle) -> list[str | None]:
    """The ``parse_id`` of every node of the bundle's MatchClaims, in order."""
    return [node.parse_id for claim in bundle.match_claim_table for node in claim.nodes]


class TestHeld:
    def test_the_field_holds_the_parses_its_nodes_name(self) -> None:
        bundle, field = _bundle()
        bundle.add_match_claim_field(field, parses=[_BEATS, _MEASURES, _UNUSED])
        assert bundle.match_claim_parses == [_BEATS, _MEASURES]
        assert _node_parses(bundle) == ["parse_measures", "parse_beats"]

    def test_claims_hold_the_parses_their_nodes_name(self) -> None:
        bundle, field = _bundle()
        bundle.add_match_claims(list(field), parses=[_UNUSED, _MEASURES, _BEATS])
        assert bundle.match_claim_parses == [_BEATS, _MEASURES]
        assert _node_parses(bundle) == ["parse_measures", "parse_beats"]

    def test_a_parse_of_the_events_needs_not_be_given(self) -> None:
        bundle, field = _bundle()
        bundle.get_timeline("cp_score").add_events(
            [
                {
                    "id": "cp_b1",
                    "event_type": "Beat",
                    "start": 0,
                    "parse_id": "parse_measures",
                }
            ],
            parses=[_MEASURES],
        )
        bundle.add_match_claim_field(field, parses=[_BEATS])
        assert bundle.match_claim_parses == [_BEATS, _MEASURES]

    def test_a_merge_keeps_the_parses(self) -> None:
        bundle, field = _bundle()
        bundle.add_match_claim_field(field, parses=[_BEATS, _MEASURES])
        merged = AlignmentBundle.from_bundles([bundle])
        assert merged.match_claim_table == bundle.match_claim_table
        assert merged.match_claim_parses == [_BEATS, _MEASURES]


class TestRefused:
    @staticmethod
    def _unknown(field: MatchClaimField) -> str:
        return (
            f"The MatchClaim '{field[0].id}' names the parse 'parse_measures' at "
            f"its node 0 (timeline 'cp_score'), which the bundle neither holds "
            f"nor is given (parses=); nothing is added."
        )

    def test_a_node_naming_an_unknown_parse_in_a_field(self) -> None:
        bundle, field = _bundle()
        with pytest.raises(ValueError) as raised:
            bundle.add_match_claim_field(field, parses=[_BEATS])
        assert str(raised.value) == self._unknown(field)
        assert len(bundle.match_claim_table) == 0
        assert bundle.match_claim_parses == []

    def test_a_node_naming_an_unknown_parse_in_claims(self) -> None:
        bundle, field = _bundle()
        with pytest.raises(ValueError) as raised:
            bundle.add_match_claims(list(field), parses=[_BEATS])
        assert str(raised.value) == self._unknown(field)
        assert len(bundle.match_claim_table) == 0
        assert bundle.match_claim_parses == []

    def test_two_parses_of_one_id(self) -> None:
        bundle, field = _bundle()
        other = Parse(
            id="parse_beats", parser="BeatAnnotations", parser_version="9", date=_DATE
        )
        with pytest.raises(ValueError) as raised:
            bundle.add_match_claim_field(field, parses=[_BEATS, _MEASURES, other])
        assert (
            str(raised.value) == "parse 'parse_beats' is given twice, of other content"
        )
        assert len(bundle.match_claim_table) == 0

    def test_a_parse_held_with_other_content(self) -> None:
        bundle, field = _bundle()
        bundle.add_match_claim_field(field, parses=[_BEATS, _MEASURES])
        _, again = _bundle()
        other = Parse(
            id="parse_beats", parser="BeatAnnotations", parser_version="9", date=_DATE
        )
        renamed = MatchClaimField.from_node_columns(
            rows=[0, 0],
            timeline_ids=["cp_score", "cp_take"],
            event_ids=[CHUNK, CHUNK],
            starts=[Fraction(3, 2), 2.5],
            parse_ids=["parse_beats", "parse_beats"],
            timelines=[bundle.get_timeline("cp_score"), bundle.get_timeline("cp_take")],
            seed=1,
        )
        with pytest.raises(ValueError) as raised:
            bundle.add_match_claim_field(renamed, parses=[other])
        assert (
            str(raised.value) == "parse 'parse_beats' is held already, of other content"
        )
        assert len(bundle.match_claim_table) == 1


class TestWritten:
    @pytest.mark.parametrize("layout", _LAYOUTS, ids=str)
    def test_a_package_holds_and_reads_back_the_parses(
        self, tmp_path: Path, layout: ParquetLayout
    ) -> None:
        bundle, field = _bundle()
        bundle.add_match_claim_field(field, parses=[_BEATS, _MEASURES])
        package = Package(parquet_layout=layout)
        package.write_bundle(bundle, "cp.tts.yaml")
        path = package.to_file(tmp_path / "package.yaml")
        folder = "tables/parses.parquet" if layout == "file" else "tables/parses/"
        rows = read_table(tmp_path / folder, type="Parse").to_pylist()
        assert [Parse.from_row(row) for row in rows] == [_BEATS, _MEASURES]
        assert package_problems(path) == []
        read = Package.from_file(path, parquet_layout=layout).bundle("cp.tts.yaml")
        assert read.match_claim_table == bundle.match_claim_table
        assert _node_parses(read) == ["parse_measures", "parse_beats"]
        assert read.match_claim_parses == [_BEATS, _MEASURES]

    def test_a_manifest_alone_holds_and_reads_back_the_parses(
        self, tmp_path: Path
    ) -> None:
        bundle, field = _bundle()
        bundle.add_match_claim_field(field, parses=[_BEATS, _MEASURES])
        path = tmp_path / "cp.tts.yaml"
        bundle.to_file(path)
        read = AlignmentBundle.from_file(path)
        assert sorted(item.name for item in tmp_path.iterdir()) == [
            "cp.tts.yaml",
            "tables",
        ]
        assert sorted(item.name for item in (tmp_path / "tables").iterdir()) == [
            "MatchClaim.parquet",
            "parses.parquet",
            "registry.parquet",
        ]
        registry = read_table(tmp_path / "tables" / "registry.parquet", type="Registry")
        resources = sorted(resource.id for resource in read.resources)
        assert registry.select(["id", "kind", "location"]).to_pylist() == [
            {"id": "cp_score", "kind": "Timeline", "location": "cp.tts.yaml"},
            {"id": "cp_take", "kind": "Timeline", "location": "cp.tts.yaml"},
            *(
                {"id": resource_id, "kind": "Resource", "location": "cp.tts.yaml"}
                for resource_id in resources
            ),
            {"id": "cp", "kind": "Manifest", "location": "cp.tts.yaml"},
            {
                "id": field[0].id,
                "kind": "MatchClaim",
                "location": "tables/MatchClaim.parquet",
            },
            {"id": "parse_beats", "kind": "Parse", "location": "tables/parses.parquet"},
            {
                "id": "parse_measures",
                "kind": "Parse",
                "location": "tables/parses.parquet",
            },
        ]
        rows = read_table(
            tmp_path / "tables" / "parses.parquet", type="Parse"
        ).to_pylist()
        assert [Parse.from_row(row) for row in rows] == [_BEATS, _MEASURES]
        assert read.match_claim_table == bundle.match_claim_table
        assert read.match_claim_parses == [_BEATS, _MEASURES]
