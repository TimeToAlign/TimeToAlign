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

#: The limit the chunked package is written with: 10,485 bytes, in row groups
#: of 100 rows (``small_row_groups``).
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
            "6b4cd20cef86d10fe0794addd51868b7e666821705aa1ecd76a2701a9a1c1c02"
        ),
        "registry/part_0210loeepzzmo.parquet": (
            "4505d6e8ce04c6e3c120ae93959f33fa131d118056acf21180a828b59e8d9f59"
        ),
        "registry/part_07je64kor6e4e.parquet": (
            "42cf19c9d29169de1d13aa41e8fbb40c961831a085c6f69de7240a78fa55c102"
        ),
        "registry/part_0rl36r0xavr4k.parquet": (
            "4a66df2fbf9bfa5795dd3639fb54cae9ee259c2aa2ac558f7c82d75ed9558edd"
        ),
        "registry/part_165l0bz7q3sy2.parquet": (
            "d582cbeb3420a81719cac21b097ff61b39114e59946af78816c7898b5b82b784"
        ),
        "tables/MatchClaim/part_0heymnhwr26n8.parquet": (
            "e254ec7fcb8d9c738e7ce7044d9affd906efb38004b54ac1e27aca86686320c1"
        ),
        "tables/MatchClaim/part_1ircvsnpi6qwn.parquet": (
            "feb6b05344b4025d709adbad6f41bd267bda837155fdeebfe52e02f0b8c03d93"
        ),
        "tables/MatchClaim/part_2n88gxhpd26ck.parquet": (
            "5b3611d49b089e1c4c25f10e7cd2d8a475f21aa74abf520c7a0ab50ce714a09d"
        ),
        "tables/Note/part_21o4pybxb4p38.parquet": (
            "6a1bc387629ef56806123ab063961bf336c3a1f65bba9c77709019ac6b09633f"
        ),
        "tables/Note/part_2me9clvy3v7ak.parquet": (
            "fab43d742b2a238c959791fefd16c32c38940e7a3ce4eddadcc413cb6d0e7ce5"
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
            "5e97dc5b66fd1bda3ba459611dee73bbc1e92d2438d3b6243851f0d17f4e07cf"
        ),
        "registry/part_0210loeepzzmo.parquet": (
            "4505d6e8ce04c6e3c120ae93959f33fa131d118056acf21180a828b59e8d9f59"
        ),
        "registry/part_07je64kor6e4e.parquet": (
            "42cf19c9d29169de1d13aa41e8fbb40c961831a085c6f69de7240a78fa55c102"
        ),
        "registry/part_16znme59laxfq.parquet": (
            "8576e2a123d60482b88946c573d722ff2a25813c4a8e6ceb5d9bec9db6144fdd"
        ),
        "registry/part_1bredurof8q30.parquet": (
            "8cfd7cff21330828429ed6ae569e01f9419fc196f85c5e234c12dbf3ad41014a"
        ),
        "registry/part_342co337xxe88.parquet": (
            "3db5af0eb1864ff1f7508719cc4c2514c0db6721c57b64d966ee26fa96504c14"
        ),
        "registry/part_3maqrbasz7zlu.parquet": (
            "43307c0e1f21dc9dd9b3fa36f0d6ab356fc172a01706ce90123acbc946769e0f"
        ),
        "tables/MatchClaim/part_0heymnhwr26n8.parquet": (
            "e254ec7fcb8d9c738e7ce7044d9affd906efb38004b54ac1e27aca86686320c1"
        ),
        "tables/MatchClaim/part_1ircvsnpi6qwn.parquet": (
            "feb6b05344b4025d709adbad6f41bd267bda837155fdeebfe52e02f0b8c03d93"
        ),
        "tables/MatchClaim/part_2n88gxhpd26ck.parquet": (
            "5b3611d49b089e1c4c25f10e7cd2d8a475f21aa74abf520c7a0ab50ce714a09d"
        ),
        "tables/Note/part_03q5wct2echpd.parquet": (
            "349bca075ba6794b875319e6b902a2375ee3f8b78efcb554bca1e3a44b2c43d3"
        ),
        "tables/Note/part_0c8mw39tu7phx.parquet": (
            "a21ac774b08354c033366beda49bb85ffcda9aa557b7a35b8fe322e801a748a3"
        ),
        "tables/Note/part_3sa1vqi92nlmh.parquet": (
            "55a2a9885ee330a01d9e4ee607e1aeb444c939151794a40f15a9a4ba17bbcf73"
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
        self,
        tmp_path: Path,
        layout: ParquetLayout,
        key: str,
        request: pytest.FixtureRequest,
    ) -> None:
        if isinstance(layout, Chunks):
            request.getfixturevalue("small_row_groups")
        _staged(layout).to_file(tmp_path / "package.yaml")

        assert _digests(tmp_path) == _PINNED[key]

    @pytest.mark.usefixtures("small_row_groups")
    def test_a_manifest_replaced_in_a_package_on_disk(self, tmp_path: Path) -> None:
        path = _staged(_LIMIT).to_file(tmp_path / "package.yaml")

        opened = Package.from_file(path, parquet_layout=_LIMIT)
        opened.write_bundle(_grown(opened.bundle("y.tts.yaml")), "y.tts.yaml")

        assert _digests(tmp_path) == _PINNED["replaced"]


@pytest.mark.usefixtures("small_row_groups")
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
