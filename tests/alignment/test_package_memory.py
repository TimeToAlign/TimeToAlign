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
#: table's parts), read once from the writer that held every table in memory.
_PINNED: dict[str, dict[str, str]] = {
    "chunks": {
        "package.yaml": (
            "857c85b81df0ba3569f27a468f503453dcb020f7b29a1a28604e3eaf295046b0"
        ),
        "registry/part_0000000000000.parquet": (
            "68deaa61017257e2cdf16f96d54c4a062a596ea6153ddd946358a5b24ae146f9"
        ),
        "registry/part_04dp1xpwhen2a.parquet": (
            "949bc8095a2424b90c363b8dda6a6cfd3b4e31264bcedb48586978dd4353bcfd"
        ),
        "registry/part_0e5awi3a0pvjm.parquet": (
            "6fbada7c2396381f58de139d7158f111224c40f580a599df6b8c60e45a04b76d"
        ),
        "registry/part_3u2ptmqkiud9q.parquet": (
            "10fdfc4296cafdae66615e2f4ee310e0ef495695e991f8ee5219dee71269ae02"
        ),
        "tables/MatchClaim/part_04n0vzko0grur.parquet": (
            "3b61f1828ade420782e1e467471f7f11ba909a8d4ff1a0c3eb352c34f01249d4"
        ),
        "tables/MatchClaim/part_36pcfwys4oxt5.parquet": (
            "72fd7002f34398ad361321eb304e99758314a6bd42c790284b0354aaab854a6c"
        ),
        "tables/Note/part_06bst0u2hfutf.parquet": (
            "d6861b2be4f7f19d642b4954d47e0a9734c4ed88b5e846dbe9c653f9843512e0"
        ),
        "tables/Note/part_2j539ztdx8qpj.parquet": (
            "656c9c553f0a51822a621966df48e8cf802b7d4044ab8534dc96c4b3f4c98a77"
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
            "6e6050c7079a59c61cc46dcf696f250252c82912c872a95cce6c0b9695960e3c"
        ),
        "registry/part_0e5awi3a0pvjm.parquet": (
            "241b76e9b68aab7cb8386ba498d1789721b439f7789605494e466316aa01837f"
        ),
        "tables/MatchClaim/part_04n0vzko0grur.parquet": (
            "a59a2874e6c2b26bd954e00f43240e06633bf0baba07d49ade740cf0053cdee1"
        ),
        "tables/Note/part_2j539ztdx8qpj.parquet": (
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
            "8cf9b6e7cb513402924b4014f8dd6ca11464b917cd5b524fb718a4a4da0cd0c3"
        ),
        "tables/MatchClaim.parquet": (
            "a59a2874e6c2b26bd954e00f43240e06633bf0baba07d49ade740cf0053cdee1"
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
            "1a8b9d52c0eb5d266487288c33f3b787d8e00eb62bd727a6630a6e5f857236a0"
        ),
        "registry/part_04dp1xpwhen2a.parquet": (
            "949bc8095a2424b90c363b8dda6a6cfd3b4e31264bcedb48586978dd4353bcfd"
        ),
        "registry/part_0e5awi3a0pvjm.parquet": (
            "6fbada7c2396381f58de139d7158f111224c40f580a599df6b8c60e45a04b76d"
        ),
        "registry/part_3u2ptmqkiud9q.parquet": (
            "c7ea6d689cb1feeeebf58db623797e9eb5eb5cd2fde91b69b31a04942a893377"
        ),
        "tables/MatchClaim/part_04n0vzko0grur.parquet": (
            "3b61f1828ade420782e1e467471f7f11ba909a8d4ff1a0c3eb352c34f01249d4"
        ),
        "tables/MatchClaim/part_36pcfwys4oxt5.parquet": (
            "72fd7002f34398ad361321eb304e99758314a6bd42c790284b0354aaab854a6c"
        ),
        "tables/Note/part_05u9tlbse8pm4.parquet": (
            "02fce482517726a8f7c39c80c9f0adc4eafba506c16332a72c1f9c302070ddd0"
        ),
        "tables/Note/part_06bst0u2hfutf.parquet": (
            "e40d9c263b8c9665e01272ef7aad48fdd2c91094265d6ba96cdb692bbc48a79a"
        ),
        "tables/Note/part_2j539ztdx8qpj.parquet": (
            "656c9c553f0a51822a621966df48e8cf802b7d4044ab8534dc96c4b3f4c98a77"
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
