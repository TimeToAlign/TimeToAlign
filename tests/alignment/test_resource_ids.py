"""The table writers mint a resource's ID from its type and URL, never the
timelines it lists; ``Resource.of_file`` keeps the timelines in its seed.

Values in tests/alignment/README.md, section "A Table Resource's ID Follows Its
Type and URL".
"""

from __future__ import annotations

from fractions import Fraction
from pathlib import Path
from typing import Any

import timetoshare
from timetoshare.tables import package_problems

from timetoalign.alignment import AlignmentBundle, Package
from timetoalign.core.ids import IdMinter
from timetoalign.timelines.manifest import Resource
from timetoalign.timelines.types import (
    ContinuousLogicalTimeline,
    ContinuousPhysicalTimeline,
    DiscretePhysicalTimeline,
)

#: The minted IDs, computed once by the library and pinned.
_REGISTRY = "resource_3rpp5fq1v7su0"
_PACKAGE_REGISTRY = "resource_130ufo6po1r1o"
_PACKAGE_CLAIMS = "resource_2xt5fayr5nrbh"
_LONE_CLAIMS = "resource_287b422al4otd"
#: ``Resource.of_file`` without an ID: type ``Registry`` at ``registry.parquet``.
_OF_FILE_SMALLER = "resource_10id91rpyraqm"
_OF_FILE_LARGER = "resource_1v8mz2lt9w2lc"
#: ``Resource.of_file`` without an ID: type ``Audio`` at ``take.wav``.
_TAKE_A = "resource_1dr9llr6b54a3"
_TAKE_B = "resource_1jvf019e14vc3"

_SMALLER = ["recording", "score"]
_LARGER = ["beats", "recording", "score"]


def _manifest() -> dict[str, Any]:
    """The manifest dict of the bundle ``piece``: three roots, no resources."""
    bundle = AlignmentBundle(id="piece")
    bundle.add_timeline(ContinuousLogicalTimeline(length=Fraction(8), uid="score"))
    bundle.add_timeline(ContinuousLogicalTimeline(length=Fraction(8), uid="beats"))
    bundle.add_timeline(ContinuousPhysicalTimeline(length=8.0, uid="recording"))
    manifest = bundle.to_dict()
    assert "resources" not in manifest
    return manifest


def _built(manifest: dict[str, Any], *, larger: bool) -> AlignmentBundle:
    """The bundle read afresh from *manifest*, its events and MatchClaims added
    in code; *larger* adds a Beat on ``beats`` and a MatchClaim naming it."""
    bundle = AlignmentBundle.from_dict(manifest)
    bundle.get_timeline("score").add_events(
        [{"id": "n1", "event_type": "Note", "start": Fraction(0)}]
    )
    pairs: list[tuple[dict | str, str, dict | str, str]] = [
        ("n1", "score", {"start": 0.5}, "recording")
    ]
    if larger:
        bundle.get_timeline("beats").add_events(
            [{"id": "b1", "event_type": "Beat", "start": Fraction(1)}]
        )
        pairs.append(("b1", "beats", {"start": 1.0}, "recording"))
    bundle.create_match_claims(pairs)
    return bundle


def _resources(path: Path) -> dict[str, tuple[str, str, list[str]]]:
    """The resources of the manifest file *path*: by type, ID, URL and
    timelines, IDs bare (the file writes each as ``#<id>``); a second entry
    of one type is refused, so none goes unseen."""
    manifest = timetoshare.loads(path.read_text(encoding="utf-8"))
    resources: dict[str, tuple[str, str, list[str]]] = {}
    for entry in manifest["resources"]:
        assert entry["type"] not in resources, entry
        resources[entry["type"]] = (
            entry["id"].removeprefix("#"),
            entry["url"],
            [timeline.removeprefix("#") for timeline in entry["timelines"]],
        )
    return resources


def _in_package(bundle: AlignmentBundle, directory: Path) -> Path:
    package = Package()
    package.write_bundle(bundle, "piece.tts.yaml")
    path = package.to_file(directory / "package.yaml")
    assert package_problems(path) == []
    return directory / "piece.tts.yaml"


def _lone(bundle: AlignmentBundle, directory: Path) -> Path:
    return bundle.to_file(directory / "piece.tts.yaml", events=True)


class TestMintedResourceIds:
    def test_a_package_s_resources_keep_their_ids_on_more_timelines(
        self, tmp_path: Path
    ) -> None:
        manifest = _manifest()
        first = _resources(
            _in_package(_built(manifest, larger=False), tmp_path / "first")
        )
        second = _resources(
            _in_package(_built(manifest, larger=True), tmp_path / "second")
        )

        assert first == {
            "Registry": (_PACKAGE_REGISTRY, "tables/registry/", _SMALLER),
            "MatchClaim": (_PACKAGE_CLAIMS, "tables/MatchClaim/", _SMALLER),
        }
        assert second == {
            "Registry": (_PACKAGE_REGISTRY, "tables/registry/", _LARGER),
            "MatchClaim": (_PACKAGE_CLAIMS, "tables/MatchClaim/", _LARGER),
        }

    def test_a_lone_manifest_s_resources_keep_their_ids_on_more_timelines(
        self, tmp_path: Path
    ) -> None:
        manifest = _manifest()
        first = _resources(_lone(_built(manifest, larger=False), tmp_path / "first"))
        second = _resources(_lone(_built(manifest, larger=True), tmp_path / "second"))

        assert first == {
            "Registry": (_REGISTRY, "tables/registry.parquet", _SMALLER),
            "MatchClaim": (_LONE_CLAIMS, "tables/MatchClaim.parquet", _SMALLER),
        }
        assert second == {
            "Registry": (_REGISTRY, "tables/registry.parquet", _LARGER),
            "MatchClaim": (_LONE_CLAIMS, "tables/MatchClaim.parquet", _LARGER),
        }

    def test_of_file_keeps_entries_of_different_timelines_apart(
        self, tmp_path: Path
    ) -> None:
        path = tmp_path / "registry.parquet"
        path.write_bytes(b"rows")

        def minted(timelines: list[str], seed: int | None = None) -> str:
            return Resource.of_file(
                path,
                type="Registry",
                timelines=timelines,
                url="registry.parquet",
                seed=seed,
            ).id

        assert minted(_SMALLER) == _OF_FILE_SMALLER
        assert minted(_LARGER) == _OF_FILE_LARGER
        seeded = IdMinter(6).mint("resource")
        assert minted(_SMALLER, seed=6) == seeded
        assert minted(_LARGER, seed=6) == seeded

    def test_sources_naming_their_own_take_merge(self, tmp_path: Path) -> None:
        sources = []
        for prefix in ("a", "b"):
            take = tmp_path / prefix / "take.wav"
            take.parent.mkdir()
            take.write_bytes(prefix.encode())
            source = AlignmentBundle(
                id=f"source_{prefix}",
                resources=[
                    Resource.of_file(
                        take,
                        type="Audio",
                        timelines=[f"{prefix}_pcm"],
                        url="take.wav",
                        media_type="audio/wav",
                    )
                ],
            )
            source.add_timeline(
                DiscretePhysicalTimeline(length=44100, uid=f"{prefix}_pcm")
            )
            sources.append(source)

        merged = AlignmentBundle.from_bundles(sources, id="merged")

        assert merged.resources == [*sources[0].resources, *sources[1].resources]
        assert [(r.id, r.type, r.url, r.timelines) for r in merged.resources] == [
            (_TAKE_A, "Audio", "take.wav", ("a_pcm",)),
            (_TAKE_B, "Audio", "take.wav", ("b_pcm",)),
        ]
