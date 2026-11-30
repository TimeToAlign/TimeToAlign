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
            "d62cdf827f163f26e72642b7b3b220aeb0a377d3b260fd96d36e9fce6eab5ae2"
        ),
        "tables/MatchClaim/part_0i8ekeuaqpubz.parquet": (
            "ff56000daad6fccdccd115b0c83ad31ba9a509436331f23db67fb89829c2f7bc"
        ),
        "tables/MatchClaim/part_2165br82u8p5u.parquet": (
            "1a4f5f8481b89466c8804c9b2de55d3831d27508af5ff672929d72adc9cdeb50"
        ),
        "tables/MatchClaim/part_36sgh64hfyhqh.parquet": (
            "6730b94d683a9b197cdb479d6e55b95fe88d3c51c6ee63c514b3e70b7a57a1cd"
        ),
        "tables/Note/part_21o4pybxb4p38.parquet": (
            "6a1bc387629ef56806123ab063961bf336c3a1f65bba9c77709019ac6b09633f"
        ),
        "tables/Note/part_2me9clvy3v7ak.parquet": (
            "fab43d742b2a238c959791fefd16c32c38940e7a3ce4eddadcc413cb6d0e7ce5"
        ),
        "tables/registry/part_0000000000000.parquet": (
            "5956e2212a4291c947974a3b3f835f6b38392b076ca74ef578bc83ff1e78ff61"
        ),
        "tables/registry/part_07je64kor6e4e.parquet": (
            "42cf19c9d29169de1d13aa41e8fbb40c961831a085c6f69de7240a78fa55c102"
        ),
        "tables/registry/part_0rl36r0xavr4k.parquet": (
            "4a66df2fbf9bfa5795dd3639fb54cae9ee259c2aa2ac558f7c82d75ed9558edd"
        ),
        "tables/registry/part_165l0bz7q3sy2.parquet": (
            "d582cbeb3420a81719cac21b097ff61b39114e59946af78816c7898b5b82b784"
        ),
        "tables/registry/part_3ufu2rao91txg.parquet": (
            "9a4aa6deece91e45eaf7c15df3ed0abfff37c76c61bf75bc9289ee575d6fe5d5"
        ),
        "x.tts.yaml": (
            "2870e436303dbc9c3d73a64c6a8df798b0f4cf4be22d681aa4152944e4f773f3"
        ),
        "y.tts.yaml": (
            "2c7945cef515213e84dec257477da35b5e9ab32e4b8a56993786a644bfa1c37e"
        ),
        "z.tts.yaml": (
            "90e96ebec30dca358518ce8d18ab5463a05cd215c9b1bb295859f09389871aba"
        ),
    },
    "per_write": {
        "package.yaml": (
            "d62cdf827f163f26e72642b7b3b220aeb0a377d3b260fd96d36e9fce6eab5ae2"
        ),
        "tables/MatchClaim/part_0z2l2p1h6na22.parquet": (
            "00d7d2d741d67a2035bed0ee253ee275a885f58c1a08021549d019e3df498172"
        ),
        "tables/Note/part_3v6p7po4bf0di.parquet": (
            "adaba22b7c878b022319999479f7a53f94fad72b8dc734b6d79a692d3caf5e61"
        ),
        "tables/registry/part_0000000000000.parquet": (
            "ab6512b20ba82ad7416442223c079366882bc7a810d2cb8a19cd63e341bb57b4"
        ),
        "tables/registry/part_315czg8j5sefy.parquet": (
            "ab0d0451e61401e4169e948f58790305b225caa7e6ba738fd938032062fa47f7"
        ),
        "x.tts.yaml": (
            "2870e436303dbc9c3d73a64c6a8df798b0f4cf4be22d681aa4152944e4f773f3"
        ),
        "y.tts.yaml": (
            "2c7945cef515213e84dec257477da35b5e9ab32e4b8a56993786a644bfa1c37e"
        ),
        "z.tts.yaml": (
            "90e96ebec30dca358518ce8d18ab5463a05cd215c9b1bb295859f09389871aba"
        ),
    },
    "file": {
        "package.yaml": (
            "d5ae960282870cd416f63d3b0a4032c98e0441595a9ca966b675a8fcc0a93070"
        ),
        "tables/MatchClaim.parquet": (
            "00d7d2d741d67a2035bed0ee253ee275a885f58c1a08021549d019e3df498172"
        ),
        "tables/Note.parquet": (
            "adaba22b7c878b022319999479f7a53f94fad72b8dc734b6d79a692d3caf5e61"
        ),
        "tables/registry.parquet": (
            "73111092ebde477b53bad60e978724ff5d2d503549f8d4a253c9f3f6f7154a43"
        ),
        "x.tts.yaml": (
            "8145efbc2919521ae4c3d85cb4f41ce5fdd512de0a0d951324f11b79037a1297"
        ),
        "y.tts.yaml": (
            "0a008167d2d1104dbc81165501139ecbb6c747eacc4b828d8ebaee9397fbd144"
        ),
        "z.tts.yaml": (
            "2dd516dec2666a2e318856fec6129e225d3030614ff9f5b00a4a7ed08cb63e2e"
        ),
    },
    "replaced": {
        "package.yaml": (
            "d62cdf827f163f26e72642b7b3b220aeb0a377d3b260fd96d36e9fce6eab5ae2"
        ),
        "tables/MatchClaim/part_0i8ekeuaqpubz.parquet": (
            "ff56000daad6fccdccd115b0c83ad31ba9a509436331f23db67fb89829c2f7bc"
        ),
        "tables/MatchClaim/part_2165br82u8p5u.parquet": (
            "1a4f5f8481b89466c8804c9b2de55d3831d27508af5ff672929d72adc9cdeb50"
        ),
        "tables/MatchClaim/part_36sgh64hfyhqh.parquet": (
            "6730b94d683a9b197cdb479d6e55b95fe88d3c51c6ee63c514b3e70b7a57a1cd"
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
        "tables/registry/part_0000000000000.parquet": (
            "81fa468cefdecdb8b3187c069f9274b95c9f84eda46a5b15f9066e9241b0dae5"
        ),
        "tables/registry/part_07je64kor6e4e.parquet": (
            "42cf19c9d29169de1d13aa41e8fbb40c961831a085c6f69de7240a78fa55c102"
        ),
        "tables/registry/part_16znme59laxfq.parquet": (
            "8576e2a123d60482b88946c573d722ff2a25813c4a8e6ceb5d9bec9db6144fdd"
        ),
        "tables/registry/part_342co337xxe88.parquet": (
            "3db5af0eb1864ff1f7508719cc4c2514c0db6721c57b64d966ee26fa96504c14"
        ),
        "tables/registry/part_3maqrbasz7zlu.parquet": (
            "43307c0e1f21dc9dd9b3fa36f0d6ab356fc172a01706ce90123acbc946769e0f"
        ),
        "tables/registry/part_3ufu2rao91txg.parquet": (
            "9a4aa6deece91e45eaf7c15df3ed0abfff37c76c61bf75bc9289ee575d6fe5d5"
        ),
        "tables/registry/part_4uegd0a42wv6n.parquet": (
            "c25ef6b2bd9bac1ccbdf58b9f444e59df33c8ba6eccf93652ec10eb4c04b49b0"
        ),
        "x.tts.yaml": (
            "2870e436303dbc9c3d73a64c6a8df798b0f4cf4be22d681aa4152944e4f773f3"
        ),
        "y.tts.yaml": (
            "56d17293c806dbf819c2ae300307c088a3ea3745e9368cadc502e5a928d9fa01"
        ),
        "z.tts.yaml": (
            "90e96ebec30dca358518ce8d18ab5463a05cd215c9b1bb295859f09389871aba"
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

        assert refused.value.filename == str(
            tmp_path / "blocker" / "tables" / "registry"
        )
        assert sorted(path.name for path in folder.iterdir()) == [
            f"{k}.arrow" for k in range(1, 10)
        ]
        assert package.path is None
        written = package.to_file(tmp_path / "good" / "package.yaml")
        assert written == tmp_path / "good" / "package.yaml"
        assert _digests(tmp_path / "good") == _PINNED["chunks"]
        assert not folder.exists()
