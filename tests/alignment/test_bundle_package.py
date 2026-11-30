"""A package: the manifest's resources, the bundle's tables beside it.

Validation strategy and exact values: ``tests/alignment/README.md`` (the
section "A Package: the Manifest and Its Tables").
"""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import warnings
from fractions import Fraction
from pathlib import Path
from typing import Any

import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq
import pytest
import timetoshare
from timetoshare.fixtures import fixture_paths
from timetoshare.tables import (
    NUMBER_TYPE,
    TableError,
    check_match_claims,
    fixture_path,
    match_claim_problems,
    package_fixture_path,
    package_problems,
    registry_problems,
    write_registry,
)

from tests.alignment.helpers import assert_same_package, rows_by_id, with_node_column
from tests.helpers import refusal
from timetoalign.alignment import (
    AlignmentBundle,
    MatchClaim,
    MatchClaimField,
    MatchGraph,
    Package,
)
from timetoalign.alignment import package as package_module
from timetoalign.core import (
    NOMATCH,
    BoundingBox,
    Box,
    Coordinate,
    Duration,
    EventReference,
    Projection,
    Provenance,
    Quadrilateral,
    TimeUnit,
)
from timetoalign.core.fields import _filled
from timetoalign.core.ids import IdMinter, reset_content_minters
from timetoalign.core.time import number_to_json, struct_to_rational
from timetoalign.loader.alignment.ieee1599 import Ieee1599Loader
from timetoalign.loader.midi import PerformanceMidiLoader, ScoreMidiLoader
from timetoalign.loader.physical.eep_notes import EepNotesLoader
from timetoalign.loader.score.ms3 import Ms3Loader
from timetoalign.storage import Parse
from timetoalign.testdata import ensure_data
from timetoalign.timelines import Timeline, TimelineGroup
from timetoalign.timelines.manifest import (
    PARQUET_MEDIA_TYPE,
    Integrity,
    Manifest,
    Resource,
    event_tables,
    pre_parsed_schema,
)
from timetoalign.timelines.types import (
    ContinuousGraphicalTimeline,
    ContinuousLogicalTimeline,
    ContinuousPhysicalTimeline,
    DiscreteGraphicalTimeline,
    DiscretePhysicalTimeline,
)

_VERSION = timetoshare.SCHEMA_VERSION
#: TimeToShare's table fixture package, as its package carries it.
_TABLES = fixture_path("tables.tts.yaml").parent
(_RESOURCES,) = [
    path for path in fixture_paths() if path.name == "bundle_resources.yaml"
]

FILES = [
    "package.yaml",
    "tables/MatchClaim.parquet",
    "tables/parses.parquet",
    "tables/registry.parquet",
]


def _pre_parsed(bundle: AlignmentBundle, kind: str) -> pa.Table:
    """The pre-parsed table of *kind* *bundle* writes (:func:`event_tables`)."""
    return event_tables(bundle.registry, events=True).contents[kind]


def _projected(directory: Path, name: str = "tables/registry.parquet") -> list[tuple]:
    """The ``id`` and ``projection_of`` of the event rows of the registry in
    *directory*, as a writer sorts them."""
    return [
        (row["id"], row["projection_of"]) for row in _registry_rows(directory, name)
    ]


def _registry_column(path: Path, column: str) -> list[Any]:
    """The column *column* of the registry file at *path*, every row's."""
    return pq.read_table(path).column(column).to_pylist()


def _rewrite_registry(path: Path, column: str, values: list[Any]) -> None:
    """Rewrite the registry file at *path* with *column* holding *values*."""
    table = pq.read_table(path)
    index = table.schema.get_field_index(column)
    field = table.schema.field(index)
    pq.write_table(table.set_column(index, field, pa.array(values, field.type)), path)


def _registry_rows(
    directory: Path, name: str = "tables/registry.parquet"
) -> list[dict[str, Any]]:
    """The event rows of the registry lying in *directory*, as a writer sorts them."""
    table = pq.read_table(directory / name)
    return [row for row in table.to_pylist() if row["parse_id"] is not None]


def _manifest(**extra: Any) -> dict[str, Any]:
    """A manifest of two roots, ``score`` and ``pcm``, IDs written ``#``."""
    return {
        "timetoshare": _VERSION,
        "timelines": [
            {"id": "#score", "unit": "quarters", "length": [16, 1]},
            {"id": "#pcm", "unit": "samples", "length": 705600},
        ],
        **extra,
    }


def _resource(**members: Any) -> dict[str, Any]:
    entry = {
        "id": "#resource_1",
        "type": "MatchClaim",
        "timelines": ["#score", "#pcm"],
        "url": "match_claims.parquet",
    }
    entry.update(members)
    return entry


def _bundle(*, nomatch: bool = True) -> AlignmentBundle:
    """The synthetic package of the README, before it is written."""
    score = ContinuousLogicalTimeline(length=Fraction(16), uid="score")
    part = ContinuousLogicalTimeline(length=Fraction(4), uid="part")
    score.add_child(part, Fraction(8))
    score.add_events(
        [
            {
                "id": "n1",
                "start": Fraction(0),
                "duration": Fraction(1),
                "event_type": "Note",
            },
            {"id": "n2", "start": Fraction(3, 2), "event_type": "Note"},
        ]
    )
    part.add_events([{"id": "p1", "start": Fraction(1), "event_type": "Note"}])
    bundle = AlignmentBundle(id="package")
    bundle.add_timeline(score)
    bundle.add_timeline(DiscretePhysicalTimeline(length=705600, uid="pcm"))
    bundle.add_timeline(ContinuousPhysicalTimeline(length=16.0, uid="audio"))
    provenance = Provenance(method="imported", service="https://example.org/aligner")
    bundle.create_match_claims(
        [
            ("n1", "score", {"start": 0, "end": 44100}, "pcm"),
            ("n2", "score", {"start": 66150}, "pcm"),
            ({"start": 0.5, "id": "onset_a"}, "audio", {"start": 22050}, "pcm"),
            ("p1", "part", {"start": 9.0}, "audio"),
        ],
        provenance=provenance,
    )
    if nomatch:
        bundle.create_match_claims(
            [("n2", "score", NOMATCH, "audio")], provenance=provenance
        )
    return bundle


def _number(
    numerator: int | None = None,
    denominator: int | None = None,
    value: float | None = None,
) -> dict[str, Any]:
    """A number as a package writes it: once, the other members null."""
    return {"numerator": numerator, "denominator": denominator, "value": value}


def _merged(b_claim: str = "claim_2") -> AlignmentBundle:
    """``from_bundles`` of ``source_a`` and ``source_b``.

    Each source holds a score and a samples timeline (``a_score``,
    ``a_pcm``; ``b_score``, ``b_pcm``), the Note ``n1`` and the onset ``o1``
    at their origins, and one instant claim between them: ``source_a``'s
    minted at its construction, ``source_b``'s given *b_claim*. A MatchClaim is
    addressed by its id alone, so the two sources hold different ids.
    ``a_score`` also holds ``n2`` at 1 quarter and ``b_pcm`` ``o2`` at
    44100 samples, for a claim the merged bundle adds.
    """
    sources = []
    for prefix in ("a", "b"):
        source = AlignmentBundle(id=f"source_{prefix}")
        score = ContinuousLogicalTimeline(length=Fraction(16), uid=f"{prefix}_score")
        pcm = DiscretePhysicalTimeline(length=705600, uid=f"{prefix}_pcm")
        notes = [("n1", Fraction(0))] + ([("n2", Fraction(1))] if prefix == "a" else [])
        onsets = [("o1", 0)] + ([("o2", 44100)] if prefix == "b" else [])
        score.add_events(
            [{"id": i, "start": at, "event_type": "Note"} for i, at in notes]
        )
        pcm.add_events(
            [{"id": i, "start": at, "event_type": "Note"} for i, at in onsets]
        )
        source.add_timeline(score)
        source.add_timeline(pcm)
        claim = MatchClaim.from_events(
            {"id": "n1", "start": Fraction(0)},
            score,
            {"id": "o1", "start": 0},
            pcm,
            id=None if prefix == "a" else b_claim,
        )
        source.add_match_claims([claim])
        sources.append(source)
    return AlignmentBundle.from_bundles(sources, id="merged")


def _timeline_objects(manifest: dict[str, Any]) -> list[dict[str, Any]]:
    """Every timeline object of a manifest, the children included."""
    found, pending = [], list(manifest["timelines"])
    while pending:
        timeline = pending.pop()
        found.append(timeline)
        pending.extend(timeline.get("children", []))
    return found


def _bytes(directory: Path) -> dict[str, bytes]:
    """Every file under *directory* by its path from it, with its bytes."""
    return {
        path.relative_to(directory).as_posix(): path.read_bytes()
        for path in sorted(directory.rglob("*"))
        if path.is_file()
    }


def _listed(directory: Path) -> list[str]:
    """The path from *directory* of every file under it, sorted."""
    return sorted(_bytes(directory))


def _is_minted_resource_id(resource_id: str) -> bool:
    """Whether *resource_id* has the form of an id the library mints."""
    return re.fullmatch(r"resource_[0-9a-z]{13}", resource_id) is not None


class TestResources:
    def test_the_fixture_s_resources_are_read_as_descriptors(self) -> None:
        bundle = AlignmentBundle.from_file(_RESOURCES)

        assert bundle.resources == [
            Resource(
                "resource_1",
                "MatchClaim",
                ("score", "take_1"),
                "match_claims.parquet",
                PARQUET_MEDIA_TYPE,
            ),
            Resource("resource_2", "Registry", ("take_1",), "registry.parquet"),
        ]
        assert len(bundle.match_claim_table) == 0

    def test_unknown_keys_of_a_resource_and_its_integrity_are_kept(self) -> None:
        entry = _resource(
            integrity={"algorithm": "SHA-256", "digest": "ab", "note": "kept"},
            origin="kept too",
        )
        manifest = _manifest(resources=[entry])

        bundle = AlignmentBundle.from_dict(manifest)

        assert bundle.resources[0].integrity == Integrity("SHA-256", "ab")
        assert bundle.to_dict()["resources"] == [entry]

    def test_a_timeline_read_whole_writes_its_resources_back(self) -> None:
        entry = _resource(timelines=["#score"])
        manifest = {
            "timetoshare": _VERSION,
            "timelines": [{"id": "#score", "unit": "quarters", "length": [16, 1]}],
            "resources": [entry],
        }

        assert Timeline.from_dict(manifest).to_dict()["resources"] == [entry]

    def test_a_resource_id_of_any_shape_is_kept(self) -> None:
        entry = _resource(id="#table_1")

        bundle = AlignmentBundle.from_dict(_manifest(resources=[entry]))

        assert bundle.resources[0].id == "table_1"
        assert bundle.to_dict()["resources"] == [entry]

    @pytest.mark.parametrize(
        ("resources", "code", "path", "message"),
        [
            (
                [_resource(timelines=["#score", "#ghost"])],
                "resource_timeline",
                "#/resources/0/timelines/1",
                "'ghost' names no timeline or virtual timeline of this manifest",
            ),
            (
                [_resource(), _resource(id="#resource_2")],
                "resource_type",
                "#/resources/1/timelines/0",
                "'score' is listed by the resource 'resource_1' of the type "
                "MatchClaim already",
            ),
            (
                [_resource(integrity={"algorithm": "CRC32", "digest": "ab"})],
                "schema",
                "#/resources/0/integrity/algorithm",
                "'CRC32' is not one of ['MD5', 'SHA-1', 'SHA-256', 'SHA-384', 'SHA-512']",
            ),
            (
                [_resource(id="#resource_1"), _resource(id="#resource_1", type="Note")],
                "duplicate_id",
                "#/resources/1/id",
                "'resource_1' is not unique in the manifest, first at #/resources/0/id",
            ),
        ],
        ids=["timeline_unknown", "timeline_listed_twice", "algorithm", "id_twice"],
    )
    def test_malformed_resources_are_refused(
        self, resources: list[dict[str, Any]], code: str, path: str, message: str
    ) -> None:
        with pytest.raises(ValueError) as refused:
            Manifest.read(_manifest(resources=resources))
        assert refusal(refused.value) == (code, path, message)


class TestWriting:
    def test_a_manifest_the_format_refuses_writes_no_file(self, tmp_path: Path) -> None:
        bundle = _bundle()
        bundle.styling = {
            "timestamps": [
                {
                    "id": "timestamp_1",
                    "name": "T1",
                    "timeline": "score",
                    "coordinate": [20, 1],
                }
            ]
        }

        with pytest.raises(ValueError) as refused:
            bundle.to_file(tmp_path / "package.yaml")

        assert refusal(refused.value) == (
            "timestamp_coordinate",
            "#/graphical/timestamps/0/coordinate",
            "coordinate [20, 1] of 'timestamp_1' is beyond the length [16, 1] of "
            "its timeline 'score'",
        )
        assert list(tmp_path.iterdir()) == []

    @pytest.mark.parametrize(
        ("serialization", "message"),
        [
            (
                "jcs",
                "the integer 9007199254740993 cannot be written in RFC 8785 JSON, "
                "whose numbers are doubles",
            ),
            ("rfc8785", "unknown serialization 'rfc8785'"),
        ],
        ids=["value", "name"],
    )
    def test_a_serialization_refusal_writes_no_file(
        self, tmp_path: Path, serialization: Any, message: str
    ) -> None:
        bundle = _bundle()
        bundle.add_timeline(DiscretePhysicalTimeline(length=2**53 + 1, uid="long"))

        with pytest.raises(ValueError) as refused:
            bundle.to_file(tmp_path / "package.yaml", serialization=serialization)

        assert type(refused.value) is ValueError
        assert str(refused.value) == message
        assert list(tmp_path.iterdir()) == []
        assert bundle.resources == []

    def test_a_serialization_refusal_keeps_a_written_package(
        self, tmp_path: Path
    ) -> None:
        bundle = _bundle()
        bundle.add_timeline(DiscretePhysicalTimeline(length=2**53 + 1, uid="long"))
        bundle.to_file(tmp_path / "package.yaml")
        written = _bytes(tmp_path)
        resources = list(bundle.resources)
        assert sorted(written) == FILES
        # A belief changes the MatchClaim table a writing would write, so a
        # writer that wrote the tables before refusing changes the bytes.
        bundle.add_match_claim_belief(
            bundle.get_match_claims()[0].id,
            actor="wd:Q1",
            belief="false",
            date="2026-11-22",
        )

        with pytest.raises(ValueError) as refused:
            bundle.to_file(tmp_path / "package.yaml", serialization="jcs")

        assert str(refused.value) == (
            "the integer 9007199254740993 cannot be written in RFC 8785 JSON, "
            "whose numbers are doubles"
        )
        assert _bytes(tmp_path) == written
        assert bundle.resources == resources

    def test_the_package_is_written_and_named(self, tmp_path: Path) -> None:
        bundle = _bundle()

        path = bundle.to_file(tmp_path / "package.yaml")
        # The Projection each claim's side B names: n1's span, n2's and onset_a's
        # positions on pcm, p1's on audio.
        spans, n2, onset, p1 = (
            c.nodes[1].event_id for c in bundle.get_match_claims()[:4]
        )
        on_audio, on_pcm = (Parse.of_tool(scope=root).id for root in ("audio", "pcm"))

        assert _listed(tmp_path) == FILES
        registry = pq.read_table(tmp_path / "tables/registry.parquet")
        events = [row for row in registry.to_pylist() if row["start"] is not None]
        seconds = {"unit": "seconds", "number_type": "float"}
        samples = {"unit": "samples", "number_type": "int"}
        of = {
            p1: {"timeline_id": "part", "event_id": "p1"},
            spans: {"timeline_id": "score", "event_id": "n1"},
            n2: {"timeline_id": "score", "event_id": "n2"},
        }
        # In the registry's order: the families as the bundle took them, the
        # Projections as the claims minted them.
        rows = {
            on_pcm: [
                (spans, "pcm", samples, _number(0), _number(44100)),
                (n2, "pcm", samples, _number(66150), None),
                (onset, "pcm", samples, _number(22050), None),
            ],
            on_audio: [
                ("onset_a", "audio", seconds, _number(value=0.5), None),
                (p1, "audio", seconds, _number(value=9.0), None),
            ],
        }
        assert events == [
            {
                "id": event_id,
                "kind": "Projection",
                "location": None,
                "timeline_id": timeline_id,
                **axis,
                "start": start,
                "duration": duration,
                "parse_id": parse_id,
                "locator": None,
                "projection_of": of.get(event_id),
            }
            for parse_id in rows
            for event_id, timeline_id, axis, start, duration in rows[parse_id]
        ]
        claim_ids = [claim.id for claim in bundle.get_match_claims()]
        resource_ids = sorted(resource.id for resource in bundle.resources)
        # Never sorted: the manifest's elements as the manifest lists them,
        # then the MatchClaims and the parses in their tables' order.
        assert [
            (row["id"], row["kind"], row["location"])
            for row in registry.to_pylist()
            if row["start"] is None
        ] == [
            ("audio", "Timeline", "package.yaml"),
            ("pcm", "Timeline", "package.yaml"),
            ("score", "Timeline", "package.yaml"),
            ("part", "Timeline", "package.yaml"),
            *((key, "Resource", "package.yaml") for key in resource_ids),
            ("package", "Manifest", "package.yaml"),
            *((key, "MatchClaim", "tables/MatchClaim.parquet") for key in claim_ids),
            *((key, "Parse", "tables/parses.parquet") for key in sorted(rows)),
        ]
        assert all(
            row["projection_of"] is None
            for row in registry.to_pylist()
            if row["start"] is None
        )
        parses = pq.read_table(tmp_path / "tables/parses.parquet").to_pylist()
        assert [Parse.from_row(row) for row in parses] == sorted(
            (item for item in bundle.registry.parses if item.id in rows),
            key=lambda parse: parse.id,
        )
        manifest = timetoshare.loads(path.read_text(encoding="utf-8"))
        assert registry_problems(registry, manifest) == []
        claims = pq.read_table(tmp_path / "tables/MatchClaim.parquet")
        check_match_claims(claims, manifest)
        assert len({spans, n2, onset, p1, "onset_a"}) == 5
        row = claims.select(["id", "nodes"]).to_pylist()[3]
        assert (row["id"], [node["event_id"] for node in row["nodes"]]) == (
            bundle.get_match_claims()[3].id,
            ["p1", p1],
        )

        ids = [resource.id for resource in bundle.resources]
        assert all(_is_minted_resource_id(resource_id) for resource_id in ids)
        assert len(set(ids)) == 2
        expected = []
        for resource_id, (kind, timelines, name) in zip(
            ids,
            [
                ("Registry", ("audio", "pcm"), "tables/registry.parquet"),
                (
                    "MatchClaim",
                    ("audio", "part", "pcm", "score"),
                    "tables/MatchClaim.parquet",
                ),
            ],
            strict=True,
        ):
            data = (tmp_path / name).read_bytes()
            expected.append(
                Resource(
                    resource_id,
                    kind,
                    timelines,
                    name,
                    PARQUET_MEDIA_TYPE,
                    len(data),
                    Integrity("SHA-256", hashlib.sha256(data).hexdigest()),
                )
            )
        assert bundle.resources == expected
        # The file holds the resources in canonical order, by ID.
        in_canonical_order = sorted(expected, key=lambda resource: resource.id)
        assert (
            manifest["resources"]
            == timetoshare.with_file_ids(
                {"resources": [resource.to_dict() for resource in in_canonical_order]}
            )["resources"]
        )

    def test_the_package_reads_back_exactly(self, tmp_path: Path) -> None:
        bundle = _bundle()
        (tmp_path / "first").mkdir()
        bundle.to_file(tmp_path / "first" / "package.yaml")

        read = AlignmentBundle.from_file(tmp_path / "first" / "package.yaml")

        assert read.match_claim_table == bundle.match_claim_table
        written = event_tables(bundle.registry, events=False)
        again = event_tables(read.registry, events=False)
        assert rows_by_id(again.rows) == rows_by_id(written.rows)
        assert again.contents == written.contents == {}
        assert again.parses == written.parses
        assert read.to_dict() == bundle.to_dict()
        (tmp_path / "second").mkdir()
        read.to_file(tmp_path / "second" / "package.yaml")
        assert_same_package(tmp_path / "first", tmp_path / "second")

    def test_the_actor_context_survives_the_package(self, tmp_path: Path) -> None:
        bundle = _bundle().add_prefix("orcid", "https://orcid.org/")
        believed = bundle.get_match_claims()[1].id
        bundle.add_match_claim_belief(
            believed, actor="orcid:0000-0001", belief="true", date="2026-11-21"
        )
        believer = "https://orcid.org/0000-0001"
        (tmp_path / "first").mkdir()
        path = bundle.to_file(tmp_path / "first" / "package.yaml")

        read = AlignmentBundle.from_file(path)

        context = timetoshare.loads(path.read_text(encoding="utf-8"))["@context"]
        assert context == {**timetoshare.FORMAT_CONTEXT, "orcid": "https://orcid.org/"}
        assert read.prefixes == {"orcid": "https://orcid.org/"}
        assert [
            belief.actor
            for claim in read.get_match_claims()
            if claim.provenance is not None
            for belief in claim.provenance.beliefs
        ] == ["orcid:0000-0001"]
        for holder in (bundle, read):
            assert [
                claim.id
                for claim in holder.get_match_claims(
                    believer=believer, beliefs=["true"]
                )
            ] == [believed]
        (tmp_path / "second").mkdir()
        read.to_file(tmp_path / "second" / "package.yaml")
        assert_same_package(tmp_path / "first", tmp_path / "second")

    def test_a_prefix_nothing_uses_is_not_written(self, tmp_path: Path) -> None:
        bundle = (
            _bundle()
            .add_prefix("ex", "http://example.org/ns/")
            .add_prefix("orcid", "https://orcid.org/")
        )
        held = bundle.get_match_claims()
        bundle.add_match_claim_belief(
            held[1].id, actor="orcid:0000-0001", belief="true", date="2026-11-21"
        )
        bundle.add_match_claim_belief(
            held[2].id, actor="wd:Q1", belief="true", date="2026-11-21"
        )

        path = bundle.to_file(tmp_path / "package.yaml")

        context = timetoshare.loads(path.read_text(encoding="utf-8"))["@context"]
        assert context == {
            **timetoshare.FORMAT_CONTEXT,
            "orcid": "https://orcid.org/",
            "wd": "http://www.wikidata.org/entity/",
        }
        assert AlignmentBundle.from_file(path).prefixes == {
            "orcid": "https://orcid.org/"
        }

    def test_writing_over_the_package_obeys_the_succession_rule(
        self, tmp_path: Path
    ) -> None:
        bundle = _bundle()
        bundle.to_file(tmp_path / "package.yaml")
        before = _bytes(tmp_path)

        bundle.to_file(tmp_path / "package.yaml")
        assert _bytes(tmp_path) == before
        # The same construction run again (a fresh process) mints the same ids.
        reset_content_minters()
        _bundle().to_file(tmp_path / "package.yaml")
        assert _bytes(tmp_path) == before

        nomatch = bundle.get_match_claims()[4].id
        message = (
            f"The new MatchClaim table lacks the MatchClaim '{nomatch}' of the "
            "existing one: a MatchClaim is never removed; record the belief "
            "'false' in it instead (AlignmentBundle.add_match_claim_belief)."
        )
        reset_content_minters()
        with pytest.raises(ValueError, match=f"^{re.escape(message)}$"):
            _bundle(nomatch=False).to_file(tmp_path / "package.yaml")
        assert _bytes(tmp_path) == before

    def test_a_bundle_without_claims_writes_the_manifest_alone(
        self, tmp_path: Path
    ) -> None:
        bundle = AlignmentBundle(id="plain")
        bundle.add_timeline(DiscretePhysicalTimeline(length=705600, uid="pcm"))

        path = bundle.to_file(tmp_path / "plain.yaml")

        assert _listed(tmp_path) == ["plain.yaml"]
        assert bundle.resources == []
        assert "resources" not in timetoshare.loads(path.read_text(encoding="utf-8"))

    def test_projections_without_claims_are_written(self, tmp_path: Path) -> None:
        bundle = AlignmentBundle(id="plain")
        pcm = DiscretePhysicalTimeline(length=705600, uid="pcm")
        pcm.add_projections([Projection(start=Coordinate(22050, TimeUnit.samples))])
        bundle.add_timeline(pcm)

        bundle.to_file(tmp_path / "plain.yaml")

        assert _listed(tmp_path) == [
            "plain.yaml",
            "tables/parses.parquet",
            "tables/registry.parquet",
        ]
        (resource,) = bundle.resources
        assert _is_minted_resource_id(resource.id)
        assert (resource.type, resource.timelines, resource.url) == (
            "Registry",
            ("pcm",),
            "tables/registry.parquet",
        )
        read = AlignmentBundle.from_file(tmp_path / "plain.yaml")
        written = event_tables(bundle.registry, events=False)
        again = event_tables(read.registry, events=False)
        assert again.rows.equals(written.rows)
        assert _projected(tmp_path) == [
            (read.timelines["pcm"].events.table["id"][0].as_py(), None)
        ]
        assert len(read.match_claim_table) == 0

    def test_a_manifest_whose_tables_are_absent_loads(self, tmp_path: Path) -> None:
        copy = shutil.copy(_RESOURCES, tmp_path / _RESOURCES.name)

        bundle = AlignmentBundle.from_file(copy)
        bundle.to_file(tmp_path / "out.yaml")

        assert len(bundle.match_claim_table) == 0
        assert [resource.id for resource in bundle.resources] == [
            "resource_1",
            "resource_2",
        ]
        assert (tmp_path / "out.yaml").read_bytes() == _RESOURCES.read_bytes()
        assert _listed(tmp_path) == [
            _RESOURCES.name,
            "out.yaml",
        ]

    def test_an_entry_whose_file_is_neither_written_nor_there_goes(
        self, tmp_path: Path
    ) -> None:
        bundle = AlignmentBundle.from_file(_RESOURCES)
        bundle.timelines["take_1"].add_projections(
            [Projection(start=Coordinate(22050, TimeUnit.samples))]
        )

        bundle.to_file(tmp_path / "out.yaml")

        assert _listed(tmp_path) == [
            "out.yaml",
            "registry.parquet",
            "tables/parses.parquet",
        ]
        (registry,) = bundle.resources
        assert (registry.id, registry.type, registry.timelines, registry.url) == (
            "resource_2",
            "Registry",
            ("take_1",),
            "registry.parquet",
        )

    def test_no_event_row_is_written_into_the_manifest(self, tmp_path: Path) -> None:
        (tmp_path / "package").mkdir()
        (tmp_path / "plain").mkdir()

        bundle = _bundle()
        path = bundle.to_file(tmp_path / "package" / "package.yaml", events=True)

        # The Notes hold nothing but their IDs: their registry rows alone.
        assert _listed(path.parent) == FILES
        assert sorted(
            row["id"]
            for row in _registry_rows(path.parent)
            if row["kind"] == "Note" and row["location"] is None
        ) == ["n1", "n2", "p1"]
        manifest = timetoshare.loads(path.read_text(encoding="utf-8"))
        assert all("events" not in t for t in _timeline_objects(manifest))
        bundle = AlignmentBundle(id="plain")
        pcm = DiscretePhysicalTimeline(length=705600, uid="pcm")
        pcm.add_projections([Projection(start=Coordinate(22050, TimeUnit.samples))])
        bundle.add_timeline(pcm)
        path = bundle.to_file(tmp_path / "plain" / "plain.yaml", events=True)
        assert _listed(path.parent) == [
            "plain.yaml",
            "tables/parses.parquet",
            "tables/registry.parquet",
        ]
        manifest = timetoshare.loads(path.read_text(encoding="utf-8"))
        assert all("events" not in t for t in _timeline_objects(manifest))

    def test_event_rows_of_a_manifest_and_its_table_give_each_projection_once(
        self, tmp_path: Path
    ) -> None:
        bundle = _bundle()
        bundle.to_file(tmp_path / "package.yaml")
        # A manifest written by hand that names the Projections in its event rows.
        (tmp_path / "package.yaml").write_text(
            timetoshare.dumps(bundle.to_dict(events=True)), encoding="utf-8"
        )

        read = AlignmentBundle.from_file(tmp_path / "package.yaml")

        assert read.timelines["pcm"].n_events == 3
        assert read.timelines["audio"].n_events == 2

    def test_an_entry_read_keeps_its_id_and_location(self, tmp_path: Path) -> None:
        bundle = _bundle()
        bundle.resources = [
            Resource("resource_7", "MatchClaim", ("score",), "tables/claims.parquet")
        ]

        bundle.to_file(tmp_path / "package.yaml")

        assert _listed(tmp_path) == [
            "package.yaml",
            "tables/claims.parquet",
            "tables/parses.parquet",
            "tables/registry.parquet",
        ]
        claims, registry = bundle.resources
        assert (claims.id, claims.type, claims.timelines, claims.url) == (
            "resource_7",
            "MatchClaim",
            ("audio", "part", "pcm", "score"),
            "tables/claims.parquet",
        )
        assert _is_minted_resource_id(registry.id)
        assert (registry.type, registry.timelines, registry.url) == (
            "Registry",
            ("audio", "pcm"),
            "tables/registry.parquet",
        )
        index = pq.read_table(tmp_path / "tables/registry.parquet").to_pylist()
        assert sorted(
            row["id"] for row in index if row["location"] == "tables/claims.parquet"
        ) == sorted(claim.id for claim in bundle.get_match_claims())

    def test_a_url_with_a_scheme_is_refused(self, tmp_path: Path) -> None:
        bundle = _bundle()
        url = "https://example.org/claims.parquet"
        bundle.resources = [Resource("resource_1", "MatchClaim", ("score",), url)]

        message = (
            f"a resource lies at {url!r}; the library reads and writes only a "
            f"file named relative to the manifest"
        )
        with pytest.raises(ValueError, match=f"^{re.escape(message)}$"):
            bundle.to_file(tmp_path / "package.yaml")
        assert list(tmp_path.iterdir()) == []

    def test_claims_merged_from_other_bundles_keep_their_ids(
        self, tmp_path: Path
    ) -> None:
        merged = _merged()
        (a_claim,) = merged.get_match_claims(timeline_id="a_score")
        (created,) = merged.create_match_claims([("n2", "a_score", "o2", "b_pcm")])
        (tmp_path / "first").mkdir()

        path = merged.to_file(tmp_path / "first" / "merged.yaml")

        table = pq.read_table(tmp_path / "first" / "tables/MatchClaim.parquet")
        assert table.column_names == list(MatchClaimField.pa_schema.names)
        assert table.column("id").to_pylist() == [a_claim.id, "claim_2", created.id]
        assert len({a_claim.id, "claim_2", created.id}) == 3
        manifest = timetoshare.loads(path.read_text(encoding="utf-8"))
        assert match_claim_problems(table, manifest) == []

        read = AlignmentBundle.from_file(path)

        assert read.match_claim_table == merged.match_claim_table
        assert read.to_dict() == merged.to_dict()
        (tmp_path / "second").mkdir()
        read.to_file(tmp_path / "second" / "merged.yaml")
        assert _bytes(tmp_path / "second") == _bytes(tmp_path / "first")

    def test_a_merged_package_obeys_the_succession_rule(self, tmp_path: Path) -> None:
        merged = _merged()
        merged.to_file(tmp_path / "merged.yaml")
        before = _bytes(tmp_path)

        merged.to_file(tmp_path / "merged.yaml")
        assert _bytes(tmp_path) == before
        # The same construction run again (a fresh process) mints the same ids.
        reset_content_minters()
        _merged().to_file(tmp_path / "merged.yaml")
        assert _bytes(tmp_path) == before

        message = (
            "The new MatchClaim table lacks the MatchClaim 'claim_2' of the "
            "existing one: a MatchClaim is never removed; record the belief "
            "'false' in it instead (AlignmentBundle.add_match_claim_belief)."
        )
        reset_content_minters()
        with pytest.raises(ValueError, match=f"^{re.escape(message)}$"):
            _merged("claim_7").to_file(tmp_path / "merged.yaml")
        assert _bytes(tmp_path) == before

    def test_a_scope_column_is_kept_as_a_further_column(self, tmp_path: Path) -> None:
        (tmp_path / "first").mkdir()
        path = _merged().to_file(tmp_path / "first" / "merged.yaml")
        file = tmp_path / "first" / "tables/MatchClaim.parquet"
        written = pq.read_table(file)
        scope = pa.array(["source_a", None], pa.string())
        with_scope = written.append_column("scope", scope)
        pq.write_table(with_scope, file)

        field = MatchClaimField.from_parquet(file)
        assert field.table.column_names[-1] == "scope"
        assert field.table.column("scope").to_pylist() == ["source_a", None]
        assert field.package_table.equals(with_scope)
        read = AlignmentBundle.from_file(path)
        assert read.match_claim_table == field
        assert read.match_claim_table.filter(timeline_id="b_score").table.column(
            "scope"
        ).to_pylist() == [None]

        (tmp_path / "second").mkdir()
        read.to_file(tmp_path / "second" / "merged.yaml")
        assert pq.read_table(tmp_path / "second" / "tables/MatchClaim.parquet").equals(
            with_scope, check_metadata=True
        )

        # The manifest holds no event rows: the claim names the events it read.
        added = MatchClaim.from_events(
            {"id": "n2", "start": Fraction(1)},
            read.get_timeline("a_score"),
            {"id": "o2", "start": 44100},
            read.get_timeline("b_pcm"),
        )
        read.add_match_claims([added])
        a_claim = read.get_match_claims()[0].id
        read.add_match_claim_belief(
            a_claim,
            actor="https://orcid.org/0000-0001",
            belief="false",
            date="2026-11-21",
        )
        read.to_file(tmp_path / "second" / "merged.yaml")
        rewritten = pq.read_table(tmp_path / "second" / "tables/MatchClaim.parquet")
        assert rewritten.select(["id", "scope"]).to_pylist() == [
            {"id": a_claim, "scope": "source_a"},
            {"id": "claim_2", "scope": None},
            {"id": added.id, "scope": None},
        ]

    def test_unreduced_fractions_in_the_tables_read_as_their_value(
        self, tmp_path: Path
    ) -> None:
        score = ContinuousLogicalTimeline(length=Fraction(8), uid="score")
        score.add_events([{"id": "n1", "start": Fraction(1, 2), "event_type": "Note"}])
        audio = ContinuousPhysicalTimeline(length=60.0, uid="audio")
        audio.add_events([{"id": "o1", "start": 1.0, "event_type": "Note"}])
        bundle = AlignmentBundle(id="halves")
        bundle.add_timeline(score)
        bundle.add_timeline(audio)
        pair = ({"start": Fraction(3, 2)}, "score", "o1", "audio")
        _, projected = bundle.create_match_claims(
            [("n1", "score", "o1", "audio"), pair]
        )
        projection_id = projected.nodes[0].event_id
        bundle.to_file(tmp_path / "package.yaml")
        first = _bytes(tmp_path)

        def doubled(number: dict[str, Any] | None) -> None:
            if number is not None and number["denominator"] is not None:
                number["numerator"] *= 2
                number["denominator"] *= 2

        claims = pq.read_table(tmp_path / "tables/MatchClaim.parquet")
        index = claims.schema.get_field_index("nodes")
        anchors = claims.column(index).to_pylist()
        for nodes in anchors:
            doubled(nodes[0]["start"])
        assert [nodes[0]["start"] for nodes in anchors] == [
            {
                "numerator": n,
                "denominator": 4,
                "value": None,
                "unit": "quarters",
                "number_type": "fraction",
            }
            for n in (2, 6)
        ]
        pq.write_table(
            claims.set_column(
                index,
                claims.schema.field(index),
                pa.array(anchors, claims.schema.field(index).type),
            ),
            tmp_path / "tables/MatchClaim.parquet",
        )
        starts = _registry_column(tmp_path / "tables/registry.parquet", "start")
        for start in starts:
            doubled(start)
        assert [start for start in starts if start is not None] == [_number(6, 4)]
        _rewrite_registry(tmp_path / "tables/registry.parquet", "start", starts)

        read = AlignmentBundle.from_file(tmp_path / "package.yaml")
        assert read.match_claim_table == bundle.match_claim_table
        held = read.get_timeline("score").get_events(event_type="Projection")
        assert [(row["id"], row["start"]) for row in held] == [
            (projection_id, {"value": 1.5, "numerator": 3, "denominator": 2})
        ]
        # The package holds no Note (Notes are written with events alone), so
        # the score read holds the Projection alone, and get-or-add names it.
        again = AlignmentBundle.from_file(tmp_path / "package.yaml").get_timeline(
            "score"
        )
        projection = Projection(
            start=Coordinate(Fraction(3, 2), TimeUnit.quarters),
            projection_of=EventReference(timeline_id="audio", event_id="o1"),
        )
        assert again.add_projections([projection]) == [projection_id]
        assert len(again.events) == 1

        read.to_file(tmp_path / "package.yaml")
        assert _bytes(tmp_path) == first

    def test_a_registry_row_of_a_timeline_not_listed_is_passed_over(
        self, tmp_path: Path
    ) -> None:
        _bundle().to_file(tmp_path / "package.yaml")
        registry = tmp_path / "tables/registry.parquet"
        written = pq.read_table(registry).to_pylist()
        before = AlignmentBundle.from_file(tmp_path / "package.yaml")
        timelines = _registry_column(registry, "timeline_id")
        first = next(at for at, row in enumerate(written) if row["start"] is not None)
        timelines[first] = "ghost"
        _rewrite_registry(registry, "timeline_id", timelines)

        read = AlignmentBundle.from_file(tmp_path / "package.yaml")

        assert sorted(read.registry.table.column("id").to_pylist()) == sorted(
            row["id"]
            for at, row in enumerate(written)
            if row["start"] is not None and at != first
        )
        assert read.match_claim_table.table.equals(before.match_claim_table.table)

    @pytest.mark.parametrize("claim", [1, 3], ids=["one_timeline", "two_timelines"])
    def test_an_event_id_given_twice_in_the_package_is_refused(
        self, tmp_path: Path, claim: int
    ) -> None:
        bundle = _bundle()
        bundle.to_file(tmp_path / "package.yaml")
        # Claim 1 names P1 on pcm; claim 2 P2 on pcm too, claim 4 P4 on audio.
        sides = [c.nodes[1].event_id for c in bundle.get_match_claims()]
        registry = tmp_path / "tables/registry.parquet"
        ids = [
            sides[0] if value == sides[claim] else value
            for value in _registry_column(registry, "id")
        ]
        _rewrite_registry(registry, "id", ids)

        message = f"the ID '{sides[0]}' is given twice"
        with pytest.raises(TableError, match=f"^{re.escape(message)}$"):
            AlignmentBundle.from_file(tmp_path / "package.yaml")

    def test_one_projection_id_on_two_timelines_is_not_written(self) -> None:
        pcm = DiscretePhysicalTimeline(length=705600, uid="pcm")
        audio = ContinuousPhysicalTimeline(length=16.0, uid="audio")
        bundle = AlignmentBundle(id="package")
        bundle.add_timeline(pcm)
        bundle.add_timeline(audio)
        assert audio.add_projections(
            Projection(start=Coordinate(0.5, TimeUnit.seconds)), seed=1
        ) == [SHARED]
        # Free, so it mints on its own, from the same seed.
        part = DiscretePhysicalTimeline(length=1000, uid="part")
        assert part.add_projections(
            Projection(start=Coordinate(5, TimeUnit.samples)), seed=1
        ) == [SHARED]

        # Joining the bundle's tree as a child keeps the ID ...
        pcm.add_child(part, 0)
        assert pcm.n_children == 1
        assert part._parent is pcm
        assert part.events.table.column("id").to_pylist() == [SHARED]
        # ... and the bundle's events are not written.
        with pytest.raises(ValueError) as raised:
            event_tables(bundle.registry, events=False)
        assert str(raised.value) == _shared_message("part", "audio")


#: The first Projection ID a minter of the seed 1 mints: two timelines given
#: their Projections apart with that seed each hold it.
SHARED = IdMinter(1).mint("projection")


def _shared_message(first: str, second: str) -> str:
    """The writer's refusal of ``SHARED`` on *first* and *second*."""
    return (
        f"The event ID '{SHARED}' names an event on the timeline '{first}' and "
        f"one on '{second}': an event's ID is held once in a package: create the "
        "MatchClaims once the timelines share the bundle (for instance with "
        "AlignmentBundle.create_match_claims), so that their Projection IDs are "
        "minted unique."
    )


def _apart() -> tuple[DiscretePhysicalTimeline, ContinuousPhysicalTimeline]:
    """``pcm`` and ``audio``, each minting ``SHARED`` while free (seed 1)."""
    pcm = DiscretePhysicalTimeline(length=705600, uid="pcm")
    audio = ContinuousPhysicalTimeline(length=16.0, uid="audio")
    assert pcm.add_projections(
        Projection(start=Coordinate(22050, TimeUnit.samples)), seed=1
    ) == [SHARED]
    assert audio.add_projections(
        Projection(start=Coordinate(0.5, TimeUnit.seconds)), seed=1
    ) == [SHARED]
    return pcm, audio


def _package_projections(bundle: AlignmentBundle, path: Path) -> list[tuple[str, str]]:
    """The ``(timeline_id, id)`` event rows of the registry *bundle* writes."""
    bundle.to_file(path / "package.yaml")
    return sorted((row["timeline_id"], row["id"]) for row in _registry_rows(path))


def _held_projections(bundle: AlignmentBundle) -> dict[str, list[tuple[str, Any]]]:
    """``(id, start)`` of the Projections of each timeline of *bundle*."""
    return {
        timeline_id: [
            (row["id"], struct_to_rational(row["start"]))
            for row in bundle.timelines[timeline_id]
            .events.filter(event_type="Projection")
            .table.to_pylist()
        ]
        for timeline_id in bundle.timelines
    }


class TestProjectionIdsAtAJoin:
    """A join keeps a Projection ID the manifest holds; the writer refuses it."""

    HELD = {"pcm": [(SHARED, 22050)], "audio": [(SHARED, 0.5)]}

    @staticmethod
    def _not_written(bundle: AlignmentBundle, path: Path) -> None:
        with pytest.raises(ValueError) as raised:
            bundle.to_file(path / "package.yaml")
        assert str(raised.value) == _shared_message("pcm", "audio")
        assert list(path.iterdir()) == []

    @pytest.mark.parametrize("grouped", [False, True], ids=["standalone", "grouped"])
    def test_add_timeline_joins(self, tmp_path: Path, grouped: bool) -> None:
        pcm, audio = _apart()
        bundle = AlignmentBundle(id="package")
        bundle.add_timeline(pcm, as_group="recording" if grouped else None)
        bundle.add_timeline(audio, grouped_with="pcm" if grouped else None)
        assert list(bundle.timelines) == ["pcm", "audio"]
        assert [group.timeline_ids for group in bundle.groups.values()] == (
            [["pcm", "audio"]] if grouped else []
        )
        assert _held_projections(bundle) == self.HELD
        self._not_written(bundle, tmp_path)
        # A new Projection is minted under an ID of its own.
        (added,) = audio.add_projections(
            Projection(start=Coordinate(1.0, TimeUnit.seconds))
        )
        assert added != SHARED
        assert _held_projections(bundle) == {
            "pcm": [(SHARED, 22050)],
            "audio": [(SHARED, 0.5), (added, 1.0)],
        }

    def test_add_group_joins(self, tmp_path: Path) -> None:
        pcm, audio = _apart()
        bundle = AlignmentBundle(id="package")
        bundle.add_timeline(pcm)
        bundle.add_group(TimelineGroup(timelines=[audio]))
        assert list(bundle.timelines) == ["pcm", "audio"]
        assert [group.timeline_ids for group in bundle.groups.values()] == [["audio"]]
        assert _held_projections(bundle) == self.HELD
        self._not_written(bundle, tmp_path)

    def test_from_bundles_joins(self, tmp_path: Path) -> None:
        pcm, audio = _apart()
        first = AlignmentBundle(id="first").add_timeline(pcm)
        second = AlignmentBundle(id="second").add_timeline(audio)
        merged = AlignmentBundle.from_bundles([first, second])
        assert (list(merged.timelines), merged.groups) == (["pcm", "audio"], {})
        assert _held_projections(merged) == self.HELD
        self._not_written(merged, tmp_path)

    def test_another_id_is_written(self, tmp_path: Path) -> None:
        pcm, _ = _apart()
        audio = ContinuousPhysicalTimeline(length=16.0, uid="audio")
        audio.add_projections(
            Projection(id="onset_a", start=Coordinate(0.5, TimeUnit.seconds))
        )
        bundle = AlignmentBundle(id="package").add_timeline(pcm).add_timeline(audio)
        assert _package_projections(bundle, tmp_path) == [
            ("audio", "onset_a"),
            ("pcm", SHARED),
        ]


def _coordinate(timeline_id: str, value: Any) -> dict[str, Any]:
    return {"timeline_id": timeline_id, "value": number_to_json(value)}


def _sort_key(coordinate: dict[str, Any]) -> tuple[str, Fraction]:
    value = coordinate["value"]
    return (
        coordinate["timeline_id"],
        Fraction(*value) if isinstance(value, list) else Fraction(value),
    )


def _sorted_sets(items: list[dict[str, Any]]) -> str:
    """The anchors or MatchStamps, coordinates sorted, as TimeToShare's text."""
    normal = [
        {
            "coordinates": sorted(item["coordinates"], key=_sort_key),
            "match_claims": sorted(item["match_claims"]),
        }
        for item in items
    ]
    normal.sort(key=lambda item: [_sort_key(c) for c in item["coordinates"]])
    return timetoshare.dumps({"items": normal})


def _derived(bundle: AlignmentBundle, case: dict[str, Any]) -> tuple[str, str, int]:
    """The unique anchors, the potential MatchStamps and the edge count."""
    graph = MatchGraph(
        bundle.get_match_claims(),
        believer=case["believer"],
        beliefs=case["beliefs"],
        source=bundle,
    )
    stated: dict[tuple[tuple[str, Any], ...], set[str]] = {}
    for claim in graph.synchronous_claims:
        for anchor in claim.anchors():
            pair = tuple(
                sorted(
                    [
                        (anchor.timeline_a_id, anchor.coordinate_a.value),
                        (anchor.timeline_b_id, anchor.coordinate_b.value),
                    ],
                    key=lambda node: (node[0], Fraction(node[1])),
                )
            )
            stated.setdefault(pair, set()).add(claim.id)
    anchors = [
        {"coordinates": [_coordinate(*node) for node in pair], "match_claims": ids}
        for pair, ids in stated.items()
    ]
    stamps = []
    for component in graph.split_components():
        nodes = {
            (node.timeline_id, node.value)
            for timeline_id in component.timeline_ids
            for node in component.get_nodes_for_timeline(timeline_id)
        }
        claims = {i for pair, ids in stated.items() if pair[0] in nodes for i in ids}
        stamps.append(
            {
                "coordinates": [_coordinate(*node) for node in nodes],
                "match_claims": claims,
            }
        )
    return _sorted_sets(anchors), _sorted_sets(stamps), graph.n_edges


def _in_the_writer_s_order(table: pa.Table) -> list[dict[str, Any]]:
    """The event rows of a registry, sorted as the writer sorts them: by
    ``parse_id``, ``timeline_id``, then ``start`` compared exactly, then
    ``id``."""

    def start(row: dict[str, Any]) -> Fraction:
        number = row["start"]
        if row["number_type"] == "float":
            return Fraction(number["value"])
        return Fraction(number["numerator"], number["denominator"] or 1)

    return sorted(
        (row for row in table.to_pylist() if row["start"] is not None),
        key=lambda row: (
            row["parse_id"],
            row["timeline_id"],
            start(row),
            row["id"],
        ),
    )


class TestTimeToShareFixturePackage:
    @pytest.fixture(scope="class")
    def bundle(self) -> AlignmentBundle:
        return AlignmentBundle.from_file(_TABLES / "tables.tts.yaml")

    def test_the_package_is_read(self, bundle: AlignmentBundle) -> None:
        fixture = pq.read_table(_TABLES / "registry.parquet")
        known = bundle._known_timelines()

        assert len(bundle.match_claim_table) == 20
        assert {tid: known[tid].n_events for tid in sorted(known)} == {
            "clt_1": 0,
            "clt_2": 1,
            "cpt_1": 2,
            "dpt_1": 8,
        }
        tables = event_tables(bundle.registry, events=True)
        assert tables.contents == {}
        assert tables.located({}).to_pylist() == _in_the_writer_s_order(fixture)
        assert [(parse.id, parse.source, parse.parser) for parse in tables.parses] == [
            ("parse_1", None, "https://example.org/aligner")
        ]
        (row,) = known["clt_2"].events.table.to_pylist()
        assert (row["id"], row["start"]["numerator"], row["start"]["denominator"]) == (
            "projection_10",
            7,
            2,
        )
        (registered,) = [
            r for r in tables.rows.to_pylist() if r["id"] == "projection_10"
        ]
        assert registered["start"] == _number(23, 2)

    def test_a_projection_without_a_source_is_read(
        self, bundle: AlignmentBundle
    ) -> None:
        """``inserted_1`` stands for a note the package does not hold: a
        Projection whose ``projection_of`` is null, stating a NOMATCH."""
        inserted = bundle._known_timelines()["dpt_1"].get_event("inserted_1")
        assert (
            inserted["event_type"],
            inserted["temporal_type"],
            inserted["start"]["numerator"],
            inserted["duration"],
            inserted["projection_of"],
        ) == ("Projection", "instant", 573300, None, None)
        (claim,) = [
            claim
            for claim in bundle.get_match_claims()
            if "inserted_1" in (node.event_id for node in claim.nodes)
        ]
        assert (
            claim.id,
            claim.claim_type.name,
            claim.nodes[0].timeline_id,
            claim.nodes[0].event_id,
            claim.nodes[1].timeline_id,
            claim.nodes[1].event_id,
            claim.is_synchronous,
            claim.anchors(),
            claim.chunk_nodes,
        ) == (
            "claim_18",
            "nomatch",
            "dpt_1",
            "inserted_1",
            "clt_1",
            NOMATCH,
            False,
            [],
            (),
        )

    def test_the_package_is_written_back(self, tmp_path: Path) -> None:
        bundle = AlignmentBundle.from_file(_TABLES / "tables.tts.yaml")
        fixture = timetoshare.loads(
            (_TABLES / "tables.tts.yaml").read_text(encoding="utf-8")
        )

        bundle.to_file(tmp_path / "tables.tts.yaml")

        written = timetoshare.loads(
            (tmp_path / "tables.tts.yaml").read_text(encoding="utf-8")
        )
        # The registry and the MatchClaim table stay where the manifest's
        # resources place them; the Parse table, which no resource places, is
        # written in tables/.
        assert (tmp_path / "match_claims.parquet").read_bytes() == (
            _TABLES / "match_claims.parquet"
        ).read_bytes()
        assert _in_the_writer_s_order(
            pq.read_table(tmp_path / "registry.parquet")
        ) == _in_the_writer_s_order(pq.read_table(_TABLES / "registry.parquet"))
        assert _listed(tmp_path) == [
            "match_claims.parquet",
            "registry.parquet",
            "tables.tts.yaml",
            "tables/parses.parquet",
        ]
        assert {
            row["location"]
            for row in pq.read_table(tmp_path / "registry.parquet").to_pylist()
            if row["kind"] == "Parse"
        } == {"tables/parses.parquet"}
        claims, registry = sorted(fixture["resources"], key=lambda entry: entry["type"])
        data = (tmp_path / "registry.parquet").read_bytes()
        assert sorted(written["resources"], key=lambda entry: entry["type"]) == [
            claims,
            {
                **registry,
                "size": len(data),
                "integrity": {
                    "algorithm": "SHA-256",
                    "digest": hashlib.sha256(data).hexdigest(),
                },
            },
        ]
        first = _bytes(tmp_path)
        (tmp_path / "again").mkdir()
        AlignmentBundle.from_file(tmp_path / "tables.tts.yaml").to_file(
            tmp_path / "again" / "tables.tts.yaml"
        )
        assert _bytes(tmp_path / "again") == first

    @pytest.mark.parametrize(
        "index",
        [0, 1, 2, 3, 4, 5, 6],
        ids=[
            "no_filter",
            "actor_default",
            "actor_true",
            "other_actor_true",
            "actor_undecided",
            "actor_unlikely_false",
            "compact_actor_true",
        ],
    )
    def test_anchors_and_potential_matchstamps_are_the_expected(
        self, bundle: AlignmentBundle, index: int
    ) -> None:
        cases = timetoshare.loads(
            (_TABLES / "expected.yaml").read_text(encoding="utf-8")
        )["cases"]
        assert len(cases) == 7
        case = cases[index]

        anchors, stamps, edges = _derived(bundle, case)

        assert anchors == _sorted_sets(case["alignment_anchors"])
        assert stamps == _sorted_sets(case["potential_matchstamps"])
        assert edges == len(case["alignment_anchors"])
        kept = bundle.get_match_claims(
            believer=case["believer"], beliefs=case["beliefs"]
        )
        graph = MatchGraph(
            bundle.get_match_claims(),
            believer=case["believer"],
            beliefs=case["beliefs"],
            source=bundle,
        )
        assert [claim.id for claim in kept] == [claim.id for claim in graph.claims]
        # Every case is read under the fixture manifest's own @context (the
        # seventh names its believer by a compact IRI only it expands).
        context = timetoshare.loads(
            (_TABLES / "tables.tts.yaml").read_text(encoding="utf-8")
        )["@context"]
        table = bundle.match_claim_table.filter(
            believer=case["believer"], beliefs=case["beliefs"], context=context
        )
        assert table.table.column("id").to_pylist() == [
            claim.id for claim in graph.claims
        ]


# The package of Boxes: values in tests/alignment/README.md ("Boxes in the
# package") and tests/timelines/README.md (``test_boxes.py``).
_PAGE_URL = "https://gallica.bnf.fr/iiif/ark:/12148/bpt6k11620688/f2"
_SYSTEM_ORDER = ("top_left", "bottom_left", "top_right", "bottom_right")
_MEASURE_ORDER = ("top_left", "top_right", "bottom_left", "bottom_right")


def _boxes() -> dict[str, list[Box]]:
    """The Boxes of the package, by the ID of the timeline holding them."""
    measure_1 = Quadrilateral.from_points(
        [[1221, 1589], [2151, 1589], [1221, 2266], [2161, 2266]],
        order=_MEASURE_ORDER,
        unit="pixels",
    )
    measure_2 = Quadrilateral.from_points(
        [[2151, 1589], [2766, 1589], [2161, 2266], [2775, 2266]],
        order=_MEASURE_ORDER,
        unit="pixels",
    )
    thirds = BoundingBox.from_xywh(
        Fraction(1, 3), 0, Fraction(2, 3), 1, unit="user_units", number_type="fraction"
    )
    return {
        "seg_2": [
            Box.from_shape(
                BoundingBox.from_xywh(385, 46, 139, 20, unit="pixels"),
                origin=7,
                id="rect_h2",
            )
        ],
        "sys": [
            Box.from_shape(measure_1, origin=1221, id="m1"),
            Box.from_shape(measure_2, origin=1221, id="m2"),
        ],
        "uu": [Box.from_shape(thirds, id="f")],
    }


def _box_bundle() -> AlignmentBundle:
    """A page with its system, a Thoresen crop and a user-units timeline."""
    system_1 = Quadrilateral.from_points(
        [[1221, 1589], [1221, 2266], [4097, 1589], [4101, 2266]],
        order=_SYSTEM_ORDER,
        unit="pixels",
    )
    page = DiscreteGraphicalTimeline(
        length=4512,
        uid="page",
        meta={
            "box": {"x": 0, "y": 0, "width": 4512, "height": 6174},
            "image": _PAGE_URL,
        },
    )
    system = DiscreteGraphicalTimeline(
        length=2880, uid="sys", meta={"box": system_1.to_dict()}
    )
    page.add_child(system, 1221)
    seg_2 = DiscreteGraphicalTimeline(
        length=867,
        uid="seg_2",
        meta={"box": {"x": 7, "y": 0, "width": 867, "height": 270}},
    )
    uu = ContinuousGraphicalTimeline(
        length=2, unit="user_units", number_type="fraction", uid="uu"
    )
    holders = {"seg_2": seg_2, "sys": system, "uu": uu}
    for timeline_id, boxes in _boxes().items():
        holders[timeline_id].add_events(boxes)
    bundle = AlignmentBundle(id="boxes")
    for root in (page, seg_2, uu):
        bundle.add_timeline(root)
    return bundle


def _held_boxes(bundle: AlignmentBundle) -> dict[str, list[Box]]:
    """Each timeline's Box rows read as Boxes on its axis, for those holding one."""
    held = {}
    for timeline_id, timeline in sorted(bundle._known_timelines().items()):
        rows = [
            row
            for row in timeline.events.table.to_pylist()
            if row["event_type"] == "Box"
        ]
        if rows:
            held[timeline_id] = [
                Box.from_row(row, unit=timeline.unit, number_type=timeline.number_type)
                for row in rows
            ]
    return held


class TestBoxes:
    def test_a_projection_has_no_declared_pre_parsed_columns(self) -> None:
        assert pre_parsed_schema("Projection").remove_metadata() == pa.schema(
            [pa.field("id", pa.string())]
        )

    def test_the_box_table_schema(self) -> None:
        def numbers(*names: str) -> pa.StructType:
            return pa.struct([pa.field(name, NUMBER_TYPE) for name in names])

        point = numbers("x", "y")
        assert pre_parsed_schema("Box").remove_metadata() == pa.schema(
            [
                pa.field("id", pa.string()),
                pa.field("bounding_box", numbers("x", "y", "width", "height")),
                pa.field(
                    "quadrilateral",
                    pa.struct(
                        [
                            pa.field(corner, point)
                            for corner in Quadrilateral.CORNER_ORDER
                        ]
                    ),
                ),
            ]
        )

    def test_the_box_table_is_written_and_named(self, tmp_path: Path) -> None:
        bundle = _box_bundle()

        path = bundle.to_file(tmp_path / "package.yaml")

        assert _listed(tmp_path) == [
            "package.yaml",
            "tables/Box.parquet",
            "tables/parses.parquet",
            "tables/registry.parquet",
        ]
        events = {row["id"]: row for row in _registry_rows(tmp_path)}
        assert {
            key: (
                row["kind"],
                row["location"],
                row["timeline_id"],
                row["unit"],
                row["number_type"],
                row["start"],
                row["duration"],
            )
            for key, row in events.items()
        } == {
            "rect_h2": (
                "Box",
                "tables/Box.parquet",
                "seg_2",
                "pixels",
                "int",
                _number(378),
                _number(139),
            ),
            "m1": (
                "Box",
                "tables/Box.parquet",
                "sys",
                "pixels",
                "int",
                _number(1221),
                _number(940),
            ),
            "m2": (
                "Box",
                "tables/Box.parquet",
                "sys",
                "pixels",
                "int",
                _number(2151),
                _number(624),
            ),
            "f": (
                "Box",
                "tables/Box.parquet",
                "uu",
                "user_units",
                "fraction",
                _number(1, 3),
                _number(2, 3),
            ),
        }
        table = pq.read_table(tmp_path / "tables/Box.parquet")
        assert (
            table.schema.remove_metadata() == pre_parsed_schema("Box").remove_metadata()
        )
        assert table.column("id").to_pylist() == list(events)
        rows = {row["id"]: row for row in table.to_pylist()}
        assert rows["rect_h2"]["bounding_box"] == {
            "x": _number(385),
            "y": _number(46),
            "width": _number(139),
            "height": _number(20),
        }
        assert rows["rect_h2"]["quadrilateral"] is None
        assert rows["m1"]["quadrilateral"]["bottom_right"] == {
            "x": _number(2161),
            "y": _number(2266),
        }
        assert rows["m1"]["bounding_box"] is None
        assert rows["f"]["bounding_box"]["y"] == _number(0, 1)
        assert rows["f"]["bounding_box"]["height"] == _number(1, 1)

        data = (tmp_path / "tables/registry.parquet").read_bytes()
        (written,) = bundle.resources
        assert _is_minted_resource_id(written.id)
        expected = Resource(
            written.id,
            "Registry",
            ("seg_2", "sys", "uu"),
            "tables/registry.parquet",
            PARQUET_MEDIA_TYPE,
            len(data),
            Integrity("SHA-256", hashlib.sha256(data).hexdigest()),
        )
        assert bundle.resources == [expected]
        manifest = timetoshare.loads(path.read_text(encoding="utf-8"))
        assert (
            manifest["resources"]
            == timetoshare.with_file_ids({"resources": [expected.to_dict()]})[
                "resources"
            ]
        )

    def test_the_boxes_read_back_exactly(self, tmp_path: Path) -> None:
        bundle = _box_bundle()
        (tmp_path / "first").mkdir()
        bundle.to_file(tmp_path / "first" / "package.yaml")

        read = AlignmentBundle.from_file(tmp_path / "first" / "package.yaml")

        assert _held_boxes(read) == _boxes()
        known, written = read._known_timelines(), bundle._known_timelines()
        assert known["page"].meta == written["page"].meta
        assert known["sys"].meta == written["sys"].meta
        assert read.to_dict() == bundle.to_dict()
        (tmp_path / "second").mkdir()
        read.to_file(tmp_path / "second" / "package.yaml")
        assert _bytes(tmp_path / "second") == _bytes(tmp_path / "first")

    def test_a_box_table_contradicting_its_shapes_is_refused(
        self, tmp_path: Path
    ) -> None:
        _box_bundle().to_file(tmp_path / "package.yaml")
        registry = tmp_path / "tables/registry.parquet"
        ids = _registry_column(registry, "id")
        starts = _registry_column(registry, "start")
        starts[ids.index("m1")] = _number(1222)
        _rewrite_registry(registry, "start", starts)

        message = (
            "Box 'm1' starts at 1 on timeline 'sys', but its shape starts at x "
            "1221 and the timeline stands at x 1221 of its image "
            '(meta["box"]): its start is 0.'
        )
        with pytest.raises(ValueError, match=f"^{re.escape(message)}$"):
            AlignmentBundle.from_file(tmp_path / "package.yaml")

    def test_a_box_refused_by_its_own_rule_reads_as_add_events_refuses_it(
        self, tmp_path: Path
    ) -> None:
        _box_bundle().to_file(tmp_path / "package.yaml")
        registry = tmp_path / "tables/registry.parquet"
        ids = _registry_column(registry, "id")
        durations = _registry_column(registry, "duration")
        durations[ids.index("m1")] = _number(10)
        _rewrite_registry(registry, "duration", durations)
        message = (
            "Box 'm1': its duration is 10 and its shape spans 940 in x (1221 to "
            "2161); a Box's duration is its shape's x extent."
        )
        with pytest.raises(ValueError) as read:
            AlignmentBundle.from_file(tmp_path / "package.yaml")
        assert type(read.value) is ValueError
        assert str(read.value) == message

        # The same row as a dict, on an empty timeline standing where sys does.
        written = _box_bundle()._known_timelines()["sys"]
        empty = DiscreteGraphicalTimeline(length=2880, uid="sys", meta=written.meta)
        m1 = _boxes()["sys"][0]
        with pytest.raises(ValueError) as added:
            empty.add_events([{**m1.to_event_row(), "duration": 10}])
        assert str(added.value) == str(read.value)

    def test_no_event_row_is_written_beside_the_box_table(self, tmp_path: Path) -> None:
        path = _box_bundle().to_file(tmp_path / "package.yaml", events=True)

        assert _listed(tmp_path) == [
            "package.yaml",
            "tables/Box.parquet",
            "tables/parses.parquet",
            "tables/registry.parquet",
        ]
        manifest = timetoshare.loads(path.read_text(encoding="utf-8"))
        assert all("events" not in t for t in _timeline_objects(manifest))


def _seg_2() -> DiscreteGraphicalTimeline:
    """Thoresen's second crop: pixels, int, standing at x 7 of its image."""
    return DiscreteGraphicalTimeline(
        length=867,
        uid="seg_2",
        meta={"box": {"x": 7, "y": 0, "width": 867, "height": 270}},
    )


def _cell(value: Any) -> dict[str, Any]:
    """The memory cell of an exact value: its float, numerator, denominator."""
    value = Fraction(value)
    return {
        "value": float(value),
        "numerator": value.numerator,
        "denominator": value.denominator,
    }


def _rect_h2_row(**given: Any) -> dict[str, Any]:
    """``rect_h2`` as a dict row, its bounding box given as memory cells."""
    box = {"x": 385, "y": 46, "width": 139, "height": 20}
    return {
        "event_type": "Box",
        "id": "a",
        "start": 378,
        "duration": 139,
        "bounding_box": {name: _cell(value) for name, value in box.items()},
        **given,
    }


def _read_back(timeline: Timeline, directory: Path) -> list[dict[str, Any]]:
    """*timeline*'s events written in a bundle's package and read back, in the
    columns *timeline* holds; every further column read back is null."""
    bundle = AlignmentBundle()
    bundle.add_timeline(timeline)
    read = AlignmentBundle.from_file(bundle.to_file(directory / "package.yaml"))
    table = read._known_timeline(timeline.id).events.table
    names = timeline.events.table.column_names
    for name in set(table.column_names) - set(names):
        assert table.column(name).null_count == table.num_rows
    return table.select(names).to_pylist()


class TestBoxRowsThroughThePackage:
    """Values in tests/alignment/README.md ("Nothing is accepted in memory that
    the package would write otherwise", "The package never drops data
    silently")."""

    @pytest.mark.parametrize(
        ("y", "message"),
        [
            (
                _cell(Fraction(1, 3)),
                "A shape's y is 1/3, which pixels as int cannot hold exactly: "
                "geometry is never rounded.",
            ),
            (
                {"value": 46.0, "numerator": 47, "denominator": 1},
                "Box 'a': its bounding_box.y is the cell {'value': 46.0, "
                "'numerator': 47, 'denominator': 1}, whose sides hold two numbers "
                "(46.0 and 47/1); a cell holds one number on both sides.",
            ),
        ],
    )
    def test_a_cell_the_package_would_write_otherwise_is_refused(
        self, y: dict[str, Any], message: str
    ) -> None:
        seg_2 = _seg_2()
        row = _rect_h2_row()
        row["bounding_box"]["y"] = y

        with pytest.raises(ValueError, match=f"^{re.escape(message)}$"):
            seg_2.add_events([row])
        assert seg_2.n_events == 0

    def test_an_accepted_cell_reads_back_as_memory_holds_it(
        self, tmp_path: Path
    ) -> None:
        seg_2 = _seg_2()
        seg_2.add_events([_rect_h2_row()])

        assert _read_back(seg_2, tmp_path) == seg_2.events.table.to_pylist()

    @pytest.mark.parametrize(
        ("given", "column", "type_"),
        [({"name": "crop"}, "name", pa.string()), ({"staff": 1}, "staff", pa.int64())],
    )
    def test_a_further_box_column_is_written_and_read_back(
        self, tmp_path: Path, given: dict[str, Any], column: str, type_: pa.DataType
    ) -> None:
        seg_2 = _seg_2()
        seg_2.add_events([_rect_h2_row(id="rect_h2", **given)])

        read = _read_back(seg_2, tmp_path)

        table = pq.read_table(tmp_path / "tables/Box.parquet")
        (row,) = _registry_rows(tmp_path)
        # A name is content, as every further column: no registry row holds one.
        assert "name" not in row
        assert table.column_names == [*pre_parsed_schema("Box").names, column]
        assert table.schema.field(column).type == type_
        assert table.column(column).to_pylist() == list(given.values())
        assert read == seg_2.events.table.to_pylist()


# Event tables of timelines holding other events: values in
# tests/alignment/README.md ("Event tables of timelines holding other events").


def _score_with_notes(*, n2: bool = True) -> ContinuousLogicalTimeline:
    """``score`` holding ``n1`` (and ``n2``), Notes with a ``midi`` column."""
    score = ContinuousLogicalTimeline(length=Fraction(16), uid="score")
    notes = [
        {
            "id": "n1",
            "start": Fraction(0),
            "duration": Fraction(1),
            "event_type": "Note",
            "midi": 60,
        },
        {"id": "n2", "start": Fraction(3, 2), "event_type": "Note", "midi": 62},
    ]
    score.add_events(notes if n2 else notes[:1])
    return score


def _projection_rows(timeline: Timeline) -> list[tuple[Any, ...]]:
    """Each Projection the timeline holds: id, start, duration, reference."""
    return [
        (
            row["id"],
            struct_to_rational(row["start"]),
            struct_to_rational(row["duration"]),
            row["projection_of"],
        )
        for row in timeline.events.table.to_pylist()
        if row["event_type"] == "Projection"
    ]


def _written_twice(
    bundle: AlignmentBundle, tmp_path: Path, name: str
) -> AlignmentBundle:
    """*bundle* written, read back and written again: the bundle read back.

    Both directories hold the same files byte for byte.
    """
    (tmp_path / "first").mkdir()
    (tmp_path / "second").mkdir()
    bundle.to_file(tmp_path / "first" / name)
    read = AlignmentBundle.from_file(tmp_path / "first" / name)
    read.to_file(tmp_path / "second" / name)
    assert _bytes(tmp_path / "second") == _bytes(tmp_path / "first")
    return read


class TestEventTablesBesideOtherEvents:
    def test_one_projection_beside_notes(self, tmp_path: Path) -> None:
        score = _score_with_notes()
        (projection_id,) = score.add_projections(
            [
                Projection(
                    start=Coordinate(Fraction(1, 3), TimeUnit.quarters),
                    duration=Duration(Fraction(2, 3), TimeUnit.quarters),
                )
            ]
        )
        assert score.events.table.column("id").to_pylist() == [
            "n1",
            "n2",
            projection_id,
        ]
        bundle = AlignmentBundle(id="one")
        bundle.add_timeline(score)

        read = _written_twice(bundle, tmp_path, "one.yaml")

        first = tmp_path / "first"
        assert _listed(first) == [
            "one.yaml",
            "tables/parses.parquet",
            "tables/registry.parquet",
        ]
        assert [
            (
                row["id"],
                row["timeline_id"],
                row["start"],
                row["duration"],
                row["location"],
                row["projection_of"],
            )
            for row in _registry_rows(first)
        ] == [(projection_id, "score", _number(1, 3), _number(2, 3), None, None)]
        (resource,) = bundle.resources
        assert _is_minted_resource_id(resource.id)
        assert (resource.type, resource.timelines, resource.url) == (
            "Registry",
            ("score",),
            "tables/registry.parquet",
        )
        assert _projection_rows(read._known_timelines()["score"]) == [
            (projection_id, Fraction(1, 3), Fraction(2, 3), None)
        ]

    def test_two_boxes_beside_a_note(self, tmp_path: Path) -> None:
        seg_2 = DiscreteGraphicalTimeline(
            length=867,
            uid="seg_2",
            meta={"box": {"x": 7, "y": 0, "width": 867, "height": 270}},
        )
        boxes = [
            Box.from_shape(
                BoundingBox.from_xywh(385, 46, 139, 20, unit="pixels"),
                origin=7,
                id="rect_h2",
            ),
            Box.from_shape(
                BoundingBox.from_xywh(400, 100, 50, 30, unit="pixels"),
                origin=7,
                id="rect_b",
            ),
        ]
        assert seg_2.add_events(
            [
                {
                    "id": "note_a",
                    "event_type": "Note",
                    "start": 0,
                    "duration": 10,
                    "midi": 60,
                },
                *boxes,
            ]
        ) == ["note_a", "rect_h2", "rect_b"]
        bundle = AlignmentBundle(id="boxes")
        bundle.add_timeline(seg_2)

        read = _written_twice(bundle, tmp_path, "boxes.yaml")

        first = tmp_path / "first"
        assert _listed(first) == [
            "boxes.yaml",
            "tables/Box.parquet",
            "tables/parses.parquet",
            "tables/registry.parquet",
        ]

        def box(x: int, y: int, width: int, height: int) -> dict[str, Any]:
            return {
                "x": _number(x),
                "y": _number(y),
                "width": _number(width),
                "height": _number(height),
            }

        assert pq.read_table(first / "tables/Box.parquet").to_pylist() == [
            {
                "id": "rect_h2",
                "bounding_box": box(385, 46, 139, 20),
                "quadrilateral": None,
            },
            {
                "id": "rect_b",
                "bounding_box": box(400, 100, 50, 30),
                "quadrilateral": None,
            },
        ]
        assert [
            (row["id"], row["kind"], row["start"], row["duration"])
            for row in _registry_rows(first)
        ] == [
            ("rect_h2", "Box", _number(378), _number(139)),
            ("rect_b", "Box", _number(393), _number(50)),
        ]
        assert _held_boxes(read) == {"seg_2": boxes}

    def test_two_timelines_one_holding_a_projection(self, tmp_path: Path) -> None:
        score = _score_with_notes(n2=False)
        pcm = DiscretePhysicalTimeline(length=705600, uid="pcm")
        pcm.add_events([{"id": "o1", "start": 22050, "event_type": "Note"}])
        bundle = AlignmentBundle(id="two")
        bundle.add_timeline(score)
        bundle.add_timeline(pcm)
        (claim,) = bundle.create_match_claims(
            [({"start": 0, "end": 4}, "score", "o1", "pcm")]
        )
        projection_id = claim.nodes[0].event_id

        read = _written_twice(bundle, tmp_path, "two.yaml")

        first = tmp_path / "first"
        reference = {"timeline_id": "pcm", "event_id": "o1"}
        assert _listed(first) == [
            "tables/MatchClaim.parquet",
            "tables/parses.parquet",
            "tables/registry.parquet",
            "two.yaml",
        ]
        assert [
            (
                row["id"],
                row["timeline_id"],
                row["start"],
                row["duration"],
                row["location"],
                row["projection_of"],
            )
            for row in _registry_rows(first)
        ] == [(projection_id, "score", _number(0, 1), _number(4, 1), None, reference)]
        assert [(r.type, r.timelines) for r in bundle.resources] == [
            ("Registry", ("score",)),
            ("MatchClaim", ("pcm", "score")),
        ]
        assert _projection_rows(read._known_timelines()["score"]) == [
            (projection_id, Fraction(0), Fraction(4), reference)
        ]
        assert [
            (
                held.id,
                held.nodes[0].event_id,
                held.nodes[0].timeline_id,
                held.nodes[1].event_id,
            )
            for held in read.get_match_claims()
        ] == [(claim.id, projection_id, "score", "o1")]


def _eep_beside_midi() -> list[Timeline]:
    score = ensure_data("score") / "beethoven_op18-4iv_multimodal"
    eep = EepNotesLoader.from_file(
        score
        / "StringQuartetEEP_I_Normal"
        / "StringQuartetEEP_I_Normal_align_vln1.notes"
    ).create_timeline(uid="eep")
    midi = ScoreMidiLoader.from_file(
        ensure_data("midi") / "score" / "beethoven_op18.mid"
    ).create_timeline(uid="midi")
    return [eep, midi]


def _ieee_beside_ms3() -> list[Timeline]:
    loader = Ieee1599Loader.from_file(ensure_data("ieee1599") / "bach_artefuga_01.xml")
    ieee = loader.create_timeline(loader.los_uid)
    ms3 = Ms3Loader.from_file(
        ensure_data("vienna_1x22") / "ms3" / "chopin_op10_no3.notes.tsv"
    ).create_timeline(uid="ms3")
    return [ieee, ms3]


class TestLoadedNotesWriteNoTable:
    """Loaded notes whose columns disagree in type write as any timelines do."""

    @pytest.mark.parametrize(
        ("timelines", "columns"),
        [
            pytest.param(
                _eep_beside_midi,
                {"pitch": ("string", None), "midi_pitch": (None, "int64")},
                id="EEP+MIDI",
            ),
            pytest.param(
                _ieee_beside_ms3, {"staff": ("string", "int64")}, id="IEEE+ms3"
            ),
        ],
    )
    def test_written_without_a_note_table(
        self,
        tmp_path: Path,
        timelines: Any,
        columns: dict[str, tuple[str | None, str | None]],
    ) -> None:
        loaded = timelines()
        schemas = [timeline.get_events(event_type="Note").schema for timeline in loaded]
        assert {
            column: tuple(
                str(schema.field(column).type) if column in schema.names else None
                for schema in schemas
            )
            for column in columns
        } == columns
        bundle = AlignmentBundle(id="mix")
        for timeline in loaded:
            bundle.add_timeline(timeline)
        with warnings.catch_warnings():
            warnings.simplefilter("error")
            path = bundle.to_file(tmp_path / "mix.yaml")
        assert _listed(tmp_path) == ["mix.yaml"]
        manifest = timetoshare.loads(path.read_text(encoding="utf-8"))
        timetoshare.validate(manifest)
        assert "resources" not in manifest
        read = AlignmentBundle.from_file(path)
        assert sorted(read.timeline_ids) == sorted(t.id for t in loaded)


#: TimeToShare's package fixture of two manifests sharing their table folders.
_SHARED = package_fixture_path("shared")


def _write_midi(path: Path, pitches: list[int]) -> Path:
    """A type 1 file of one track holding *pitches*, a quarter each, one after another."""
    import mido

    track = mido.MidiTrack()
    for pitch in pitches:
        track.append(mido.Message("note_on", note=pitch, velocity=64, time=0))
        track.append(mido.Message("note_off", note=pitch, velocity=0, time=480))
    track.append(mido.MetaMessage("end_of_track", time=0))
    midi = mido.MidiFile(type=1, ticks_per_beat=480)
    midi.tracks.append(track)
    midi.save(path)
    return path


def _files(directory: Path) -> dict[str, bytes]:
    """Every file under *directory*, by its path there, with its bytes."""
    return {
        path.relative_to(directory).as_posix(): path.read_bytes()
        for path in sorted(directory.rglob("*"))
        if path.is_file()
    }


class TestEventsAnUpdateRemoved:
    """A bundle naming an event an update removed is not written (README)."""

    def test_a_bundle_s_write_is_refused(self, tmp_path: Path) -> None:
        path = _write_midi(tmp_path / "a.mid", [60, 64, 67, 72])
        performance = (
            PerformanceMidiLoader(include_controls=False, include_program_changes=False)
            .load(path)
            .create_timeline()
        )
        notes = performance.events.table.select(["id", "midi_pitch"]).to_pylist()
        by_pitch = {row["midi_pitch"]: row["id"] for row in notes}
        score = ContinuousLogicalTimeline(length=Fraction(8), uid="clt_s")
        score.add_events(
            [{"id": f"n{k}", "event_type": "Note", "start": k} for k in range(4)]
        )
        bundle = AlignmentBundle(id="b")
        bundle.add_timeline(score)
        bundle.add_timeline(performance)
        (claim,) = bundle.create_match_claims(
            [("n2", "clt_s", by_pitch[67], performance.id)]
        )
        (projection,) = score.add_projections(
            Projection(
                start=Coordinate(3, TimeUnit.quarters),
                projection_of=EventReference(
                    timeline_id=performance.id, event_id=by_pitch[72]
                ),
            )
        )
        (tmp_path / "before").mkdir()
        bundle.to_file(tmp_path / "before" / "b.tts.yaml")

        _write_midi(path, [60, 64])
        loader = PerformanceMidiLoader.from_registry(bundle.registry)
        assert loader.update(bundle.registry) == {
            performance.id: [by_pitch[67], by_pitch[72]]
        }
        assert bundle.registry.removed().to_pylist() == [
            {"timeline_id": performance.id, "id": by_pitch[67]},
            {"timeline_id": performance.id, "id": by_pitch[72]},
        ]
        after = tmp_path / "after"
        after.mkdir()
        with pytest.raises(ValueError) as refused:
            bundle.to_file(after / "b.tts.yaml")
        assert str(refused.value) == (
            f"the bundle names events an update removed: MatchClaim '{claim.id}' "
            f"(nodes[1].event_id): no event with id '{by_pitch[67]}' on timeline "
            f"'{performance.id}' or its children; Projection '{projection}' "
            f"(projection_of): no event with id '{by_pitch[72]}' on timeline "
            f"'{performance.id}' or its children; nothing is written"
        )
        assert list(after.iterdir()) == []

    def test_a_package_s_write_is_refused(self, tmp_path: Path) -> None:
        copy = shutil.copytree(_SHARED, tmp_path / "shared")
        package = Package.from_file(copy / "package.yaml")
        bundle = package.bundle("bach.tts.yaml")
        projections = bundle.get_timeline("dpt_1").events
        kept = pa.array(["projection_2", "projection_9", "projection_7"])
        rows = projections.table.filter(pc.is_in(projections.table.column("id"), kept))
        registry = bundle.registry.table
        held = registry.filter(pc.is_in(registry.column("id"), kept))
        at = pc.index_in(
            rows.column("id"), value_set=held.column("id").combine_chunks()
        )
        rows = rows.append_column(
            "locator", held.column("locator").combine_chunks().take(at)
        )
        assert [
            row["value"]
            for locator in rows.column("locator").to_pylist()
            for row in locator
        ] == ["2", "3", "4"]
        parse = Parse.of_source(
            copy / "bach" / "alignment.csv",
            parser="https://example.org/alignment-reader",
            parser_version="1.3.0",
            parameters={"delimiter": ","},
            minter="1",
            id_length=8,
        )
        run = type(projections)(rows, projections.unit, projections.number_type)
        assert bundle.registry.update(run, parse, timeline_id="dpt_1") == {
            "dpt_1": ["projection_1"]
        }
        before = _files(copy)
        with pytest.raises(ValueError) as refused:
            package.write_bundle(bundle, "bach.tts.yaml")
        assert str(refused.value) == (
            "the bundle names events an update removed: MatchClaim 'claim_1' "
            "(nodes[1].event_id): no event with id 'projection_1' on timeline 'dpt_1' or "
            "its children; nothing is written"
        )
        assert _files(copy) == before

    def test_an_event_never_held_is_written(self, tmp_path: Path) -> None:
        bundle = AlignmentBundle.from_file(_TABLES / "tables.tts.yaml")
        assert bundle._known_timelines()["clt_1"].n_events == 0
        assert "note_1" in {
            claim.nodes[0].event_id for claim in bundle.get_match_claims()
        }
        assert bundle.registry.removed().num_rows == 0
        bundle.to_file(tmp_path / "tables.tts.yaml")
        assert (tmp_path / "registry.parquet").is_file()

    def test_a_registry_of_an_earlier_format_is_read_with_a_word(
        self, tmp_path: Path
    ) -> None:
        path = _bundle().to_file(tmp_path / "package.yaml")
        registry = pq.read_table(tmp_path / "tables/registry.parquet")
        flagged = [
            "parse_9" if row == "onset_a" else None
            for row in registry.column("id").to_pylist()
        ]
        assert flagged.count("parse_9") == 1
        pq.write_table(
            registry.append_column("vanished_in", pa.array(flagged, pa.string())),
            tmp_path / "tables/registry.parquet",
        )
        with pytest.warns(UserWarning) as warned:
            read = AlignmentBundle.from_file(path)
        assert [str(warning.message) for warning in warned] == [
            "The column 'vanished_in' of an earlier format in the registry "
            "'registry.parquet' is not read: the rows it flags are read as events."
        ]
        assert sorted(read.registry.table.column("id").to_pylist()) == sorted(
            row["id"] for row in _registry_rows(tmp_path)
        )
        assert "onset_a" in read.registry.table.column("id").to_pylist()


#: The same package, its registry a folder of two parts.
_IN_PARTS = package_fixture_path("acceptances", "registry_in_parts")


def _resource_of(path: Path, resource_id: str, timelines: tuple[str, ...]) -> Resource:
    """The entry the writer makes for the registry at *path*."""
    data = path.read_bytes()
    return Resource(
        resource_id,
        "Registry",
        timelines,
        path.name,
        PARQUET_MEDIA_TYPE,
        len(data),
        Integrity("SHA-256", hashlib.sha256(data).hexdigest()),
    )


class TestSeveralResourcesOfAType:
    def test_two_registry_resources_are_read_and_written_as_one(
        self, tmp_path: Path
    ) -> None:
        bundle = _bundle()
        first = tmp_path / "first"
        first.mkdir()
        path = bundle.to_file(first / "package.yaml")
        original = pq.read_table(first / "tables/registry.parquet")
        original_bytes = (first / "tables/registry.parquet").read_bytes()
        written = event_tables(bundle.registry, events=False)
        timeline_ids = original.column("timeline_id")
        on_audio = _filled(pc.equal(timeline_ids, "audio"), pa.scalar(False))
        pq.write_table(original.filter(pc.invert(on_audio)), first / "pcm.parquet")
        pq.write_table(original.filter(on_audio), first / "audio.parquet")
        (first / "tables/registry.parquet").unlink()
        manifest = timetoshare.loads(path.read_text(encoding="utf-8"))
        (claim_entry,) = [r for r in manifest["resources"] if r["type"] == "MatchClaim"]
        manifest["resources"] = [
            claim_entry,
            {
                "id": "#resource_p",
                "type": "Registry",
                "timelines": ["#pcm"],
                "url": "pcm.parquet",
            },
            {
                "id": "#resource_a",
                "type": "Registry",
                "timelines": ["#audio"],
                "url": "audio.parquet",
            },
        ]
        path.unlink()
        (first / "package.json").write_text(json.dumps(manifest), encoding="utf-8")

        read = AlignmentBundle.from_file(first / "package.json")

        assert read.match_claim_table == bundle.match_claim_table
        again = event_tables(read.registry, events=False)
        assert rows_by_id(again.rows) == rows_by_id(written.rows)
        (claim_resource,) = [r for r in bundle.resources if r.type == "MatchClaim"]
        assert read.resources == [
            claim_resource,
            Resource("resource_p", "Registry", ("pcm",), "pcm.parquet"),
            Resource("resource_a", "Registry", ("audio",), "audio.parquet"),
        ]

        second = tmp_path / "second"
        second.mkdir()
        read.to_file(second / "package.yaml")

        assert _listed(second) == [
            "package.yaml",
            "pcm.parquet",
            "tables/MatchClaim.parquet",
            "tables/parses.parquet",
        ]
        rewritten = pq.read_table(second / "pcm.parquet")
        assert rows_by_id(rewritten.filter(rewritten.column("start").is_valid())) == (
            rows_by_id(original.filter(original.column("start").is_valid()))
        )
        assert sorted(
            row["id"] for row in rewritten.to_pylist() if row["kind"] == "Resource"
        ) == sorted([claim_entry["id"].removeprefix("#"), "resource_p"])
        assert original_bytes != (second / "pcm.parquet").read_bytes()
        assert read.resources == [
            claim_resource,
            _resource_of(second / "pcm.parquet", "resource_p", ("audio", "pcm")),
        ]
        reread = AlignmentBundle.from_file(second / "package.yaml")
        assert rows_by_id(event_tables(reread.registry, events=False).rows) == (
            rows_by_id(written.rows)
        )
        assert reread.match_claim_table == bundle.match_claim_table


class TestFolderResources:
    #: The rows each manifest of the fixture reads, as its expected.yaml states them.
    EXPECTED = {
        "bach.tts.yaml": {
            "resource_1": ["claim_1", "claim_2", "claim_5"],
            "resource_2": [
                "note_1",
                "note_2",
                "note_3",
                "note_4",
                "projection_1",
                "projection_2",
                "projection_7",
                "projection_9",
            ],
        },
        "handel.tts.yaml": {
            "resource_1": ["claim_3", "claim_4"],
            "resource_2": [
                "note_5",
                "note_6",
                "note_7",
                "projection_3",
                "projection_4",
                "projection_5",
                "projection_6",
                "projection_8",
            ],
        },
    }

    #: The content columns of each kind of note the fixture holds.
    CONTENT = {
        "ScoreNote": ("specific_pitch", "staff", "voice"),
        "MidiNote": ("midi_pitch", "velocity", "channel", "track"),
    }

    #: Bach's ScoreNotes on ``clt_1``: ID, start, spelling, staff, voice.
    SCORE_NOTES = [
        ("note_1", 0, "ScoreNote", ({"fifths": 0, "octave": 4}, 1, 1)),
        ("note_2", 1, "ScoreNote", ({"fifths": 2, "octave": 4}, 1, 1)),
        ("note_4", 2, "ScoreNote", ({"fifths": 4, "octave": 4}, 1, 1)),
        ("note_3", 3, "ScoreNote", ({"fifths": -1, "octave": 4}, 1, 1)),
    ]

    #: Handel's MidiNotes on ``clt_2``: ID, start, MIDI pitch, velocity,
    #: channel, track.
    MIDI_NOTES = [
        ("note_5", 0, "MidiNote", (67, 80, 0, 1)),
        ("note_6", 2, "MidiNote", (69, 72, 0, 1)),
        ("note_7", 3, "MidiNote", (71, 64, 0, 1)),
    ]

    @classmethod
    def _notes(
        cls, bundle: AlignmentBundle, timeline_id: str, kind: str
    ) -> list[tuple]:
        return [
            (
                row["id"],
                struct_to_rational(row["start"]),
                row["event_type"],
                tuple(row[column] for column in cls.CONTENT[kind]),
            )
            for row in bundle.get_timeline(timeline_id).get_events(
                event_type=kind, include_children=False
            )
        ]

    @staticmethod
    def _projections(bundle: AlignmentBundle, timeline_id: str) -> list[tuple]:
        return [
            (row["id"], struct_to_rational(row["start"]))
            for row in bundle.get_timeline(timeline_id).get_events(
                event_type="Projection", include_children=False
            )
        ]

    @pytest.mark.parametrize("package", [_SHARED, _IN_PARTS], ids=["file", "parts"])
    def test_the_expected_reads_are_the_fixture_s(self, package: Path) -> None:
        expected = timetoshare.loads(
            (package / "expected.yaml").read_text(encoding="utf-8")
        )
        assert expected["read"] == self.EXPECTED

    @staticmethod
    def _alone(tmp_path: Path, claims: str) -> Path:
        """The fixture copied without ``package.yaml``, every table in
        ``tables/``: its registry at ``tables/registry.parquet`` and its
        MatchClaim table at *claims* (the folder, or its one part as a
        file), both manifests' URLs rewritten to name them."""
        copy = Path(shutil.copytree(_SHARED, tmp_path / "alone"))
        (copy / "package.yaml").unlink()
        (copy / "registry.parquet").rename(copy / "tables" / "registry.parquet")
        folder = copy / "tables" / "MatchClaim"
        if not claims.endswith("/"):
            (folder / "part_a.parquet").rename(copy / claims)
            folder.rmdir()
        for name in ("bach.tts.yaml", "handel.tts.yaml"):
            manifest = copy / name
            text = manifest.read_text(encoding="utf-8")
            for old, new in (
                ("url: registry.parquet\n", "url: tables/registry.parquet\n"),
                ("url: tables/MatchClaim/\n", f"url: {claims}\n"),
            ):
                assert text.count(old) == 1
                text = text.replace(old, new)
            manifest.write_text(text, encoding="utf-8")
        return copy

    @pytest.mark.parametrize(
        ("package", "registry", "claims"),
        [
            (_SHARED, "registry.parquet", "tables/MatchClaim/"),
            (_IN_PARTS, "registry/", "tables/MatchClaim/"),
            (None, "tables/registry.parquet", "tables/MatchClaim/"),
            (None, "tables/registry.parquet", "tables/MatchClaim.parquet"),
        ],
        ids=["file", "parts", "alone", "alone_claims_file"],
    )
    def test_each_manifest_reads_its_own_rows_of_the_shared_folders(
        self, tmp_path: Path, package: Path | None, registry: str, claims: str
    ) -> None:
        if package is None:
            package = self._alone(tmp_path, claims)
            assert not (package / "package.yaml").exists()
        bach = AlignmentBundle.from_file(package / "bach.tts.yaml")
        handel = AlignmentBundle.from_file(package / "handel.tts.yaml")
        self._expect_reads(bach, handel)
        for bundle, timelines in (
            (bach, (("clt_1", "dpt_1"), ("clt_1", "dpt_1"))),
            (handel, (("clt_2", "dpt_2"), ("clt_2", "clt_3", "dpt_2"))),
        ):
            assert bundle.resources == [
                Resource(
                    "resource_1",
                    "MatchClaim",
                    timelines[0],
                    claims,
                    PARQUET_MEDIA_TYPE,
                ),
                Resource(
                    "resource_2",
                    "Registry",
                    timelines[1],
                    registry,
                    PARQUET_MEDIA_TYPE,
                ),
            ]

    def test_manifests_alone_in_subfolders_share_the_tables_above_them(
        self, tmp_path: Path
    ) -> None:
        package = self._alone(tmp_path, "tables/MatchClaim/")
        places = {
            "bach.tts.yaml": "pieces/bach/bach.tts.yaml",
            "handel.tts.yaml": "manifests/handel.tts.yaml",
        }
        registry = pq.read_table(package / "tables" / "registry.parquet")
        location = registry.column("location")
        for old, new in places.items():
            location = pc.if_else(pc.equal(location, old), new, location)
        write_registry(
            registry.set_column(
                registry.schema.get_field_index("location"), "location", location
            ),
            package / "tables" / "registry.parquet",
        )
        for old, new in places.items():
            up = "../" * new.count("/")
            text = (package / old).read_text(encoding="utf-8")
            for table in ("tables/registry.parquet", "tables/MatchClaim/"):
                assert text.count(f"url: {table}\n") == 1
                text = text.replace(f"url: {table}\n", f"url: {up}{table}\n")
            (package / new).parent.mkdir(parents=True, exist_ok=True)
            (package / new).write_text(text, encoding="utf-8")
            (package / old).unlink()

        bach = AlignmentBundle.from_file(package / places["bach.tts.yaml"])
        handel = AlignmentBundle.from_file(package / places["handel.tts.yaml"])
        self._expect_reads(bach, handel)
        for bundle, up, timelines in (
            (bach, "../../", (("clt_1", "dpt_1"), ("clt_1", "dpt_1"))),
            (handel, "../", (("clt_2", "dpt_2"), ("clt_2", "clt_3", "dpt_2"))),
        ):
            assert bundle.resources == [
                Resource(
                    "resource_1",
                    "MatchClaim",
                    timelines[0],
                    f"{up}tables/MatchClaim/",
                    PARQUET_MEDIA_TYPE,
                ),
                Resource(
                    "resource_2",
                    "Registry",
                    timelines[1],
                    f"{up}tables/registry.parquet",
                    PARQUET_MEDIA_TYPE,
                ),
            ]
        top = package.resolve()
        for place in places.values():
            assert package_module._package_root(package / place) == (top, False)

    def test_a_manifest_alone_beside_its_tables_keeps_its_own_folder(
        self, tmp_path: Path
    ) -> None:
        package = self._alone(tmp_path, "tables/MatchClaim/")
        assert package_module._package_root(package / "bach.tts.yaml") == (
            package.resolve(),
            False,
        )
        sub = Path(shutil.move(package, tmp_path / "top" / "sub"))
        for name in ("bach.tts.yaml", "handel.tts.yaml"):
            assert package_module._package_root(sub / name) == (sub.resolve(), False)

    @pytest.mark.parametrize(
        ("url", "root"),
        [
            ("/data/t.parquet", "top/sub"),
            ("https://example.org/t.parquet", "top/sub"),
            ("../t.parquet?v=2", "top/sub"),
            ("./", "top/sub"),
            ("../", "top"),
            ("../t.parquet#part", "top"),
            ("../" * 64 + "t.parquet", "/"),
        ],
        ids=[
            "absolute",
            "uri",
            "query",
            "own_folder",
            "folder_above",
            "fragment",
            "above",
        ],
    )
    def test_the_urls_a_manifest_alone_is_rooted_by(
        self, tmp_path: Path, url: str, root: str
    ) -> None:
        manifest = tmp_path / "top" / "sub" / "m.tts.yaml"
        data = {"resources": [{"id": "resource_1", "type": "Parse", "url": url}]}
        expected = Path("/") if root == "/" else tmp_path.resolve() / root
        assert package_module._package_root(manifest, data) == (expected, False)

    def _expect_reads(self, bach: AlignmentBundle, handel: AlignmentBundle) -> None:
        """Expect the two manifests' reads of the fixture: their MatchClaims,
        Projections and notes, each manifest's own."""
        assert bach.match_claim_table.table.column("id").to_pylist() == [
            "claim_1",
            "claim_2",
            "claim_5",
        ]
        assert self._projections(bach, "dpt_1") == [
            ("projection_1", 0),
            ("projection_2", 44100),
            ("projection_9", 88200),
            ("projection_7", 132300),
        ]
        assert self._projections(bach, "clt_1") == []
        # The notes' content read from the ScoreNote folder (two parts) and
        # the MidiNote folder of the package.
        assert self._notes(bach, "clt_1", "ScoreNote") == self.SCORE_NOTES
        assert self._notes(handel, "clt_2", "MidiNote") == self.MIDI_NOTES
        assert handel.match_claim_table.table.column("id").to_pylist() == [
            "claim_3",
            "claim_4",
        ]
        assert self._projections(handel, "dpt_2") == [
            ("projection_3", 0),
            ("projection_4", 88200),
            ("projection_6", 132300),
        ]
        assert self._projections(handel, "clt_3") == [
            ("projection_5", Fraction(1, 2)),
            ("projection_8", Fraction(3, 2)),
        ]
        assert [
            (row["id"], row["start"])
            for row in handel.registry.filter(within="clt_3").table.to_pylist()
        ] == [
            ("projection_5", {"value": 4.5, "numerator": 9, "denominator": 2}),
            ("projection_8", {"value": 5.5, "numerator": 11, "denominator": 2}),
        ]

    def test_a_match_claim_belonging_to_no_manifest_is_read_by_none(
        self, tmp_path: Path
    ) -> None:
        # claim_10 lies on dpt_1 (Bach's) and clt_2 (Handel's): no manifest
        # holds two of its timelines, so it belongs to none. Neither bundle
        # reads it; the package check refuses it.
        package = tmp_path / "shared"
        shutil.copytree(_SHARED, package)
        claims = pq.read_table(package / "tables" / "MatchClaim" / "part_a.parquet")
        row = claims.filter(pc.equal(claims.column("id"), "claim_5"))
        row = row.set_column(
            row.schema.get_field_index("id"), "id", pa.array(["claim_10"])
        )
        row = with_node_column(row, 1, "timeline_id", ["clt_2"])
        pq.write_table(row, package / "tables" / "MatchClaim" / "part_c.parquet")

        for manifest in ("bach", "handel"):
            bundle = AlignmentBundle.from_file(package / f"{manifest}.tts.yaml")
            assert "claim_10" not in bundle.match_claim_table._ids.to_pylist()
        found = [
            problem.message
            for problem in package_problems(package / "package.yaml")
            if problem.code == "claim_across_manifests"
        ]
        assert found == [
            "no manifest of the package holds two of the timelines of the "
            "MatchClaim: 'dpt_1', 'clt_2'"
        ]

    @staticmethod
    def _with_third_node(tmp_path: Path, timeline_id: str) -> Path:
        """The fixture with ``claim_10``: ``claim_5`` and a copy of its node
        on ``clt_1`` on *timeline_id*."""
        package = tmp_path / "shared"
        shutil.copytree(_SHARED, package)
        claims = pq.read_table(package / "tables" / "MatchClaim" / "part_a.parquet")
        row = claims.filter(pc.equal(claims.column("id"), "claim_5"))
        row = row.set_column(
            row.schema.get_field_index("id"), "id", pa.array(["claim_10"])
        )
        (nodes,) = row.column("nodes").to_pylist()
        nodes.append({**nodes[1], "timeline_id": timeline_id})
        at = row.schema.get_field_index("nodes")
        field = row.schema.field(at)
        row = row.set_column(at, field, pa.array([nodes], type=field.type))
        pq.write_table(row, package / "tables" / "MatchClaim" / "part_c.parquet")
        return package

    def test_a_node_on_a_timeline_of_another_manifest_is_kept(
        self, tmp_path: Path
    ) -> None:
        package = self._with_third_node(tmp_path, "clt_2")
        bach = AlignmentBundle.from_file(package / "bach.tts.yaml")
        (claim,) = [
            claim for claim in bach.get_match_claims() if claim.id == "claim_10"
        ]
        assert [node.timeline_id for node in claim.nodes] == ["dpt_1", "clt_1", "clt_2"]
        handel = AlignmentBundle.from_file(package / "handel.tts.yaml")
        assert "claim_10" not in handel.match_claim_table._ids.to_pylist()

    def test_a_node_on_a_timeline_no_manifest_holds_is_refused(
        self, tmp_path: Path
    ) -> None:
        package = self._with_third_node(tmp_path, "clt_9")
        with pytest.raises(KeyError) as refused:
            AlignmentBundle.from_file(package / "bach.tts.yaml")
        assert refused.value.args[0] == (
            "MatchClaims have nodes on the timelines ['clt_9'], which no manifest "
            "of the package holds (the first: 'claim_10'). Available timelines: "
            "['clt_1', 'dpt_1']"
        )

    def test_a_node_on_another_manifest_s_timeline_is_refused_in_a_fresh_package(
        self, tmp_path: Path
    ) -> None:
        package = self._with_third_node(tmp_path, "clt_2")
        bach = AlignmentBundle.from_file(package / "bach.tts.yaml")
        source = _files(package)
        out = tmp_path / "out"
        out.mkdir()
        fresh = Package(name="Bach alone")
        fresh.write_bundle(bach, "bach.tts.yaml")
        refusal = (
            f"The package check refuses the package written at "
            f"'{out / 'package.yaml'}': unknown_timeline in "
            "'tables/MatchClaim/part_2bhzr0ugltbco.parquet', row 3: no manifest "
            "of the package has the timeline 'clt_2'; the package is restored as "
            "it was."
        )
        # Twice: the refused package stays new, its bundle staged.
        for _ in range(2):
            with pytest.warns(UserWarning, match="lies outside the package's root"):
                with pytest.raises(ValueError) as refused:
                    fresh.to_file(out / "package.yaml")
            assert str(refused.value) == refusal
            assert list(out.iterdir()) == []
        assert _files(package) == source

    @pytest.mark.parametrize("manifest", ["bach", "handel"])
    def test_a_bundle_read_through_a_package_is_not_written_alone(
        self, tmp_path: Path, manifest: str
    ) -> None:
        bundle = AlignmentBundle.from_file(_SHARED / f"{manifest}.tts.yaml")
        target = tmp_path / "out"
        target.mkdir()

        def refusal(resource: str, held: str, url: str, kind: str) -> str:
            return (
                f"The resource '{resource}' names the {held} '{url}' for its {kind} "
                "rows: AlignmentBundle.to_file writes a manifest's tables as single "
                "files, in the folder 'tables/' beside it unless a resource places "
                "them, and does not write into a package's tables, which other "
                "manifests may share; write the bundle into its package with "
                "Package.write_bundle."
            )

        with pytest.raises(NotImplementedError) as refused:
            bundle.to_file(target / f"{manifest}.tts.yaml")
        assert str(refused.value) == refusal(
            "resource_1", "folder", "tables/MatchClaim/", "MatchClaim"
        )
        bundle.resources = [r for r in bundle.resources if r.type == "Registry"]
        with pytest.raises(NotImplementedError) as refused:
            bundle.to_file(target / f"{manifest}.tts.yaml")
        assert str(refused.value) == refusal(
            "resource_2", "package table", "registry.parquet", "Registry"
        )
        assert sorted(p.name for p in tmp_path.iterdir()) == ["out"]
        assert list(target.iterdir()) == []

    def test_a_registry_in_parts_is_read_and_written(self, tmp_path: Path) -> None:
        copy = Path(shutil.copytree(_IN_PARTS, tmp_path / "old"))
        package = Package.from_file(copy / "package.yaml")
        read = package.bundle("bach.tts.yaml")
        alone = AlignmentBundle.from_file(copy / "bach.tts.yaml")
        for bundle in (read, alone):
            assert self._notes(bundle, "clt_1", "ScoreNote") == self.SCORE_NOTES
            assert [row[0] for row in self._projections(bundle, "dpt_1")] == [
                "projection_1",
                "projection_2",
                "projection_9",
                "projection_7",
            ]

        def files() -> dict[str, bytes]:
            return {
                path.relative_to(copy).as_posix(): path.read_bytes()
                for path in sorted(copy.rglob("*"))
                if path.is_file()
            }

        def ids(name: str) -> list[str]:
            return pq.read_table(copy / name, columns=["id"]).column("id").to_pylist()

        before = files()
        held = {
            name: ids(name)
            for name in ("registry/part_a.parquet", "registry/part_b.parquet")
        }
        score = ContinuousLogicalTimeline(length=Fraction(4), uid="new_score")
        score.add_events([{"id": "new_n1", "event_type": "Note", "start": 0}])
        bundle = AlignmentBundle(id="new")
        bundle.add_timeline(score)

        package.write_bundle(bundle, "new.tts.yaml")

        after = files()
        first = "registry/part_0000000000000.parquet"
        (added,) = [
            name
            for name in after
            if name.startswith("registry/") and name not in before and name != first
        ]
        assert sorted(name for name in after if name.startswith("registry/")) == [
            first,
            added,
            "registry/part_a.parquet",
            "registry/part_b.parquet",
        ]
        # The event row goes into a new part, the part of event rows losing no
        # row and staying as it lies; the new non-event rows go into the
        # folder's first part; the held non-event rows stay where they lie,
        # but the parse rows, whose Parse table moved into a folder: their
        # location is new.
        (parse,) = bundle.registry.parses
        moved = ["parse_1", "parse_2", "parse_3"]
        assert re.fullmatch(r"registry/part_[0-9a-z]{13}\.parquet", added)
        assert ids(added) == ["new_n1"]
        assert after["registry/part_b.parquet"] == before["registry/part_b.parquet"]
        assert sorted(ids("registry/part_a.parquet")) == sorted(
            i for i in held["registry/part_a.parquet"] if i not in moved
        )
        assert sorted(ids(first)) == sorted(
            ["new", "new_score", parse.id, *moved]
            + [r.id for r in bundle.resources if r.type == "Registry"]
        )
        first_rows = pq.read_table(copy / first, columns=["id", "location"])
        assert {
            row["location"] for row in first_rows.to_pylist() if row["id"] in moved
        } == {"tables/parses/"}
        assert "tables/parses.parquet" not in after
        (parses,) = [name for name in after if name.startswith("tables/parses/")]
        # The rows of the file moved, then the new parse's.
        assert ids(parses) == ["parse_1", "parse_2", "parse_3", parse.id]
        kept = [
            name
            for name in before
            if name.startswith(
                ("tables/ScoreNote/", "tables/MidiNote/", "tables/MatchClaim/")
            )
            or name.endswith(".tts.yaml")
        ]
        assert kept == [
            "bach.tts.yaml",
            "handel.tts.yaml",
            "tables/MatchClaim/part_a.parquet",
            "tables/MidiNote/part_a.parquet",
            "tables/ScoreNote/part_a.parquet",
            "tables/ScoreNote/part_b.parquet",
        ]
        for name in kept:
            assert after[name] == before[name]
        assert package_problems(copy / "package.yaml") == []
        reopened = Package.from_file(copy / "package.yaml")
        assert reopened.bundle("new.tts.yaml").get_timeline(
            "new_score"
        ).events.table.column("id").to_pylist() == ["new_n1"]
        assert (
            self._notes(reopened.bundle("bach.tts.yaml"), "clt_1", "ScoreNote")
            == self.SCORE_NOTES
        )
        # A lone manifest's writer writes its tables as single files.
        bundle.resources = [Resource("registry", "Registry", ("new_score",), "reg/")]
        (tmp_path / "alone").mkdir()
        with pytest.raises(NotImplementedError) as refused:
            bundle.to_file(tmp_path / "alone" / "new.tts.yaml", events=True)
        assert str(refused.value) == (
            "The resource 'registry' names the folder 'reg/' for its Registry rows: "
            "AlignmentBundle.to_file writes a manifest's tables as single files, "
            "in the folder 'tables/' beside it unless a resource places them, and "
            "does not write into a package's tables, which other manifests may "
            "share; write the bundle into its package with Package.write_bundle."
        )
        assert list((tmp_path / "alone").iterdir()) == []
