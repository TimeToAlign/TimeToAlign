"""A package's memory while it is built: staged bundles wait on disk, the files stay.

Values in tests/alignment/README.md, section "A Package's Memory While It Is Built".
"""

from __future__ import annotations

import gc
import hashlib
import weakref
from pathlib import Path

import pyarrow as pa
import pytest

from timetoalign import Provenance
from timetoalign.alignment import AlignmentBundle, Chunks, Package, ParquetLayout
from timetoalign.timelines.types import DiscreteLogicalTimeline

from .test_package_layout import _piece

#: The limit the chunked package is written with: 10,485 bytes.
_LIMIT = Chunks(max_mb=0.01)


def _claimed(name: str, pitch: int = 60) -> AlignmentBundle:
    """The bundle *name* of the README: ``_piece`` with 300 MatchClaims."""
    bundle = _piece(name, pitch=pitch)
    bundle.create_match_claims(
        [
            (f"{name}_t0_n{i}", f"{name}_t0", f"{name}_t1_n{i}", f"{name}_t1")
            for i in range(300)
        ],
        provenance=Provenance(
            method="imported",
            note=f"the notes of {name}_t0 paired with those of {name}_t1, "
            + "the k-th note of each pitch with the k-th of that pitch, " * 3,
        ),
    )
    return bundle


def _grown(bundle: AlignmentBundle) -> AlignmentBundle:
    """*bundle* given the root ``y_t2`` of 100 Notes ``y_t2_n<i>`` at ``7 i``."""
    timeline = DiscreteLogicalTimeline(length=100000, uid="y_t2")
    timeline.add_events(
        [
            {"id": f"y_t2_n{i}", "event_type": "Note", "start": 7 * i, "midi": 50}
            for i in range(100)
        ]
    )
    bundle.add_timeline(timeline)
    return bundle


def _digests(directory: Path) -> dict[str, str]:
    """The SHA-256 of every file under *directory* by its path, but the
    Parse table's parts, whose rows state the date they were written."""
    return {
        path.relative_to(directory)
        .as_posix(): hashlib.sha256(path.read_bytes())
        .hexdigest()
        for path in sorted(directory.rglob("*"))
        if path.is_file()
        and not path.relative_to(directory).as_posix().startswith("tables/parses")
    }


def _staged(layout: ParquetLayout) -> Package:
    """``x``, ``y`` and ``z`` staged in a new package of *layout*."""
    package = Package(parquet_layout=layout)
    for name in "xyz":
        package.write_bundle(_claimed(name), f"{name}.tts.yaml")
    return package


#: The SHA-256 of every file of each package of the README (but the Parse
#: table's parts), read once from the writer streaming each table in the
#: order staged.
_PINNED: dict[str, dict[str, str]] = {
    "chunks": {
        "package.yaml": (
            "857c85b81df0ba3569f27a468f503453dcb020f7b29a1a28604e3eaf295046b0"
        ),
        "registry/part_0000000000000.parquet": (
            "54090b4799206a987a7f8fffc435ef59e442f7280bfbd583081e70b7ab8de932"
        ),
        "registry/part_1w2x9libl8v41.parquet": (
            "d96ecc314da8a35cef57d4a08d0e4df70d176f226c81461080bb460d5e7c0799"
        ),
        "registry/part_249kctszxjm7a.parquet": (
            "7563faed9fe72a08cf7c5b52ba23774a6c17e7719b3742d8201a64f0291cebc2"
        ),
        "registry/part_3ey218zjtqovv.parquet": (
            "71c8089393b949498bd4159063dc49788bea0f5791987bce378c965f37f74264"
        ),
        "registry/part_3ggimx6is8qsm.parquet": (
            "0ed5ea20b8b9ab947dfbe15a8eb35b81304ecdf8b52b522fff640742d41d05e6"
        ),
        "registry/part_3jdtos417r17s.parquet": (
            "b62da0ba661dbb9a4e402f553bfc2a5411c9be594d0a59a18b03b96ae7353da9"
        ),
        "registry/part_3nhx68jpemq83.parquet": (
            "a1c71744a9a4441a6f9edeafc1f5340e7bf6e12ce819824b3c111582ff6fdb3e"
        ),
        "registry/part_3u2lkrtaoufti.parquet": (
            "df7103dc80bbc66b186bd263e562d120c2584194c4e11e9b49413a0e65902a1b"
        ),
        "tables/MatchClaim/part_0ocmcjv2paybe.parquet": (
            "f58a34b88e6f5f8fe1c6243f315786d8b9adc20a09ffbd57d20afa4552c1340f"
        ),
        "tables/MatchClaim/part_24493ssqg5tgj.parquet": (
            "c00ed2751d64a1fc4fc9693e2f5d6965b3c310e39398f8414b1b916d61d38487"
        ),
        "tables/MatchClaim/part_25p428nvk3262.parquet": (
            "ea52195fa5dbe491f63e8e8ae8d8887ccdf279b7936acd6210767ed19ad85f48"
        ),
        "tables/MatchClaim/part_2xbb56l1o23rl.parquet": (
            "45585ef7b958f021a6be4aeb5b2a63cd1731f54f62fa61b6354d60b2243ac5d5"
        ),
        "tables/MatchClaim/part_3lqh99stmeaoj.parquet": (
            "3fab4bdddd19f6f5f080470d06235d30a881fa9f053aeaacb5bb901fd7d9741a"
        ),
        "tables/Note/part_1ffdo82s6keb5.parquet": (
            "d9f9051cefa6e94d7669deee47f3d5e32d72fb3f8c7858ca00266c46bf413980"
        ),
        "tables/Note/part_2aalmekm7sk3p.parquet": (
            "8f83bcfcbb14ac296414330eaa6f338eb0499d55f1688a9e1128e7868c7dd3db"
        ),
        "tables/Note/part_2zfcu9oxcjjq2.parquet": (
            "2d0ec2d5580737e67068ae32a8b819e3f8da6ab94f0137e9352383316e0b03be"
        ),
        "x.tts.yaml": (
            "f3f73752a027cbbc9d8072f60d89ec068a6d06cca8bd1f5e67e1b9e00c4490ff"
        ),
        "y.tts.yaml": (
            "3b55acdaaba336e13e856a4c968d5c5cde6ab0b7a54998ec8734613e32172fe8"
        ),
        "z.tts.yaml": (
            "81fa4246bd4ee4dce0ecefdefa34fd21ff0367e0ccfb81ba810ace5e1ce600f3"
        ),
    },
    "per_write": {
        "package.yaml": (
            "857c85b81df0ba3569f27a468f503453dcb020f7b29a1a28604e3eaf295046b0"
        ),
        "registry/part_0000000000000.parquet": (
            "ee0ca8f91d973a211163e44b9c1750250cfb718a4dbf213e00368043447acff2"
        ),
        "registry/part_315czg8j5sefy.parquet": (
            "ab0d0451e61401e4169e948f58790305b225caa7e6ba738fd938032062fa47f7"
        ),
        "tables/MatchClaim/part_27u6e6bngux29.parquet": (
            "352106c5bf1882a5d37368e996b4cba6e74223c5596929f80846f0f4a9781a58"
        ),
        "tables/Note/part_3v6p7po4bf0di.parquet": (
            "adaba22b7c878b022319999479f7a53f94fad72b8dc734b6d79a692d3caf5e61"
        ),
        "x.tts.yaml": (
            "f3f73752a027cbbc9d8072f60d89ec068a6d06cca8bd1f5e67e1b9e00c4490ff"
        ),
        "y.tts.yaml": (
            "3b55acdaaba336e13e856a4c968d5c5cde6ab0b7a54998ec8734613e32172fe8"
        ),
        "z.tts.yaml": (
            "81fa4246bd4ee4dce0ecefdefa34fd21ff0367e0ccfb81ba810ace5e1ce600f3"
        ),
    },
    "file": {
        "package.yaml": (
            "0962cc0be1d467ebd4f84382f45af9eccf28827b235bfb50deaf9b7b8560f4db"
        ),
        "registry.parquet": (
            "313ca0fb790fad12711dfa1396ffbf87f9c061b79232313d6be9b926e9108c31"
        ),
        "tables/MatchClaim.parquet": (
            "352106c5bf1882a5d37368e996b4cba6e74223c5596929f80846f0f4a9781a58"
        ),
        "tables/Note.parquet": (
            "adaba22b7c878b022319999479f7a53f94fad72b8dc734b6d79a692d3caf5e61"
        ),
        "x.tts.yaml": (
            "4d7174796b47f928e465d6ce4089d6b5ef8f4625269af49e79b8b52420b3d259"
        ),
        "y.tts.yaml": (
            "a8a7a653ba209a64c1f4123ecf1d52b17fde97fa9cab95383415deb2a8907b3e"
        ),
        "z.tts.yaml": (
            "8d51f444a1b6067defc404cedf80b9578365b38532302a18796e3ccaae72f5bc"
        ),
    },
    "replaced": {
        "package.yaml": (
            "857c85b81df0ba3569f27a468f503453dcb020f7b29a1a28604e3eaf295046b0"
        ),
        "registry/part_0000000000000.parquet": (
            "3b2e77d994e0c5d99024690011d8ec93cdcd4c6c8b11d8b74c7e17079d5e5439"
        ),
        "registry/part_0zgqn50yov8fe.parquet": (
            "26eb993bc325b60a52cb7e2bca48bbedb9fc41073067733b6237c0922cb3e5b0"
        ),
        "registry/part_1d3ix3eavtybm.parquet": (
            "91bee9c6c766c9e5584c79ebb988abe1f544e7c7c3f895fd32b4738d6fa63f93"
        ),
        "registry/part_249kctszxjm7a.parquet": (
            "7563faed9fe72a08cf7c5b52ba23774a6c17e7719b3742d8201a64f0291cebc2"
        ),
        "registry/part_2qpp01a2qx3w0.parquet": (
            "ef88e23b8d577b012c1e701d68725e54a53b709608ecf926dab5d9af0e495242"
        ),
        "registry/part_3by0t9hjhxc1v.parquet": (
            "8586e5cfee1696c14738b11f45d4d8797162fd373fd425801a1029232778d14f"
        ),
        "registry/part_3ggimx6is8qsm.parquet": (
            "0ed5ea20b8b9ab947dfbe15a8eb35b81304ecdf8b52b522fff640742d41d05e6"
        ),
        "registry/part_3jdtos417r17s.parquet": (
            "b62da0ba661dbb9a4e402f553bfc2a5411c9be594d0a59a18b03b96ae7353da9"
        ),
        "registry/part_3nhx68jpemq83.parquet": (
            "a1c71744a9a4441a6f9edeafc1f5340e7bf6e12ce819824b3c111582ff6fdb3e"
        ),
        "registry/part_3u2lkrtaoufti.parquet": (
            "df7103dc80bbc66b186bd263e562d120c2584194c4e11e9b49413a0e65902a1b"
        ),
        "tables/MatchClaim/part_0ocmcjv2paybe.parquet": (
            "f58a34b88e6f5f8fe1c6243f315786d8b9adc20a09ffbd57d20afa4552c1340f"
        ),
        "tables/MatchClaim/part_24493ssqg5tgj.parquet": (
            "c00ed2751d64a1fc4fc9693e2f5d6965b3c310e39398f8414b1b916d61d38487"
        ),
        "tables/MatchClaim/part_25p428nvk3262.parquet": (
            "ea52195fa5dbe491f63e8e8ae8d8887ccdf279b7936acd6210767ed19ad85f48"
        ),
        "tables/MatchClaim/part_2xbb56l1o23rl.parquet": (
            "45585ef7b958f021a6be4aeb5b2a63cd1731f54f62fa61b6354d60b2243ac5d5"
        ),
        "tables/MatchClaim/part_3lqh99stmeaoj.parquet": (
            "3fab4bdddd19f6f5f080470d06235d30a881fa9f053aeaacb5bb901fd7d9741a"
        ),
        "tables/Note/part_01lcx1swa2lwq.parquet": (
            "f7f531b9e4b2b647008e7f9be121aeef311d8ded1739583d562c412f3f1775a1"
        ),
        "tables/Note/part_10sx87i0g2y68.parquet": (
            "4e60485b83a6c141416f6611bc206dd3d88b27597f84de61b6344c440b0256f6"
        ),
        "tables/Note/part_1j1eu6eli9w1g.parquet": (
            "3d53dc2b60abb7deea140e17b369f3b82371a174fea0e207dc86dc13acf862d3"
        ),
        "tables/Note/part_2zfcu9oxcjjq2.parquet": (
            "2d0ec2d5580737e67068ae32a8b819e3f8da6ab94f0137e9352383316e0b03be"
        ),
        "x.tts.yaml": (
            "f3f73752a027cbbc9d8072f60d89ec068a6d06cca8bd1f5e67e1b9e00c4490ff"
        ),
        "y.tts.yaml": (
            "28397f3b7684ed2ddc94b39de8b4ec16d57d4c9ee3ad4d9ba09b4ec8047c6163"
        ),
        "z.tts.yaml": (
            "81fa4246bd4ee4dce0ecefdefa34fd21ff0367e0ccfb81ba810ace5e1ce600f3"
        ),
    },
}


class TestTheFilesAreThoseWrittenBefore:
    @pytest.mark.parametrize(
        ("layout", "key"),
        [(_LIMIT, "chunks"), ("per_write", "per_write"), ("file", "file")],
        ids=["chunks", "per_write", "file"],
    )
    def test_every_file_as_pinned(
        self, tmp_path: Path, layout: ParquetLayout, key: str
    ) -> None:
        _staged(layout).to_file(tmp_path / "package.yaml")

        assert _digests(tmp_path) == _PINNED[key]

    def test_a_manifest_replaced_in_a_package_on_disk(self, tmp_path: Path) -> None:
        path = _staged(_LIMIT).to_file(tmp_path / "package.yaml")

        opened = Package.from_file(path, parquet_layout=_LIMIT)
        opened.write_bundle(_grown(opened.bundle("y.tts.yaml")), "y.tts.yaml")

        assert _digests(tmp_path) == _PINNED["replaced"]


class TestNothingStagedStaysInMemory:
    def test_the_package_keeps_no_staged_bundle(self, tmp_path: Path) -> None:
        package = Package(parquet_layout=_LIMIT)
        refs = []
        for name in "xyz":
            bundle = _claimed(name)
            refs.append(weakref.ref(bundle))
            package.write_bundle(bundle, f"{name}.tts.yaml")
            del bundle
        gc.collect()

        assert [ref() for ref in refs] == [None, None, None]
        package.to_file(tmp_path / "package.yaml")
        assert _digests(tmp_path) == _PINNED["chunks"]

    def test_the_package_keeps_no_staged_table(self) -> None:
        gc.collect()
        before = pa.total_allocated_bytes()

        package = _staged(_LIMIT)
        gc.collect()

        assert pa.total_allocated_bytes() == before
        assert package.manifests == ["x.tts.yaml", "y.tts.yaml", "z.tts.yaml"]

    def test_the_staging_folder_goes_with_the_write(self, tmp_path: Path) -> None:
        package = Package(parquet_layout=_LIMIT)
        package.write_bundle(_claimed("x"), "x.tts.yaml")
        folder = package._staging
        assert folder is not None
        assert len(list(folder.iterdir())) == 3

        package.write_bundle(_claimed("x"), "x.tts.yaml")
        assert len(list(folder.iterdir())) == 3

        package.to_file(tmp_path / "package.yaml")
        assert not folder.exists()

    def test_a_package_dropped_unwritten_takes_its_folder(self) -> None:
        package = Package(parquet_layout=_LIMIT)
        package.write_bundle(_claimed("x"), "x.tts.yaml")
        folder = package._staging
        assert folder is not None
        assert len(list(folder.iterdir())) == 3

        del package
        gc.collect()

        assert not folder.exists()

    def test_a_failed_write_keeps_what_was_staged(self, tmp_path: Path) -> None:
        package = _staged(_LIMIT)
        folder = package._staging
        assert folder is not None
        (tmp_path / "blocker").write_text("")

        with pytest.raises(NotADirectoryError) as refused:
            package.to_file(tmp_path / "blocker" / "package.yaml")

        assert refused.value.filename == str(tmp_path / "blocker" / "registry")
        assert sorted(path.name for path in folder.iterdir()) == [
            f"{k}.arrow" for k in range(1, 10)
        ]
        assert package.path is None
        written = package.to_file(tmp_path / "good" / "package.yaml")
        assert written == tmp_path / "good" / "package.yaml"
        assert _digests(tmp_path / "good") == _PINNED["chunks"]
        assert not folder.exists()
