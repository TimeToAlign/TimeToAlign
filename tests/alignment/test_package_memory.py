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
            "e969f5ca2600575eed19cb0322d3ebd36aebe07343a4d7d875d039413a70d6ff"
        ),
        "registry/part_0jy80lcbefj6t.parquet": (
            "99a6223382f5df49a0fa87dc93ebf023a79331b9d9b739a1e86f0286759a44ab"
        ),
        "registry/part_0ortg0efsu01y.parquet": (
            "fd73014dbd60e2391617b2f50f91399d8f3452a7959b4639288c5b454820732f"
        ),
        "registry/part_0sa8bzjuhw0vv.parquet": (
            "7ccab344cf1b8a2e42fabcadcb1cd686c870f5943984944a16817bc60710c6df"
        ),
        "registry/part_182na4a2cpeii.parquet": (
            "860784da96843f3a73921fc7649199673a59c0eb159af9f15b768e6cb5e79da8"
        ),
        "registry/part_1b99adnqtlq71.parquet": (
            "34974ff0d8afdefb4e8a3e0c4b2d5c66f3c060dbf9d5f2f73ac214528239e297"
        ),
        "registry/part_2heejycc0etsm.parquet": (
            "a570051b90a997cfa4e1f10b73318f8f2f0f09688c5c6b5f2b44c758db5da87a"
        ),
        "registry/part_2p05ck3ld65v7.parquet": (
            "4b60052d394bad220666641e63341b67ceb436c419247b36cc47111f64b390ad"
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
        "tables/Note/part_21bhwjo5cxzmm.parquet": (
            "d7459237b596b2759e14bd1ef949f33b7ff96e0d10c072eb704b3245fe8cd2f2"
        ),
        "tables/Note/part_2pgkhzgdn31iw.parquet": (
            "6a6632df808cdfa67ee6632acf26f942b56504bfdf1c795d954413afb6527873"
        ),
        "tables/Note/part_3gfsfabtpopo4.parquet": (
            "8145c3b04ea90506d1487aee6f07dd61839f07b0911b66450ff8f79faf7536ea"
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
            "a4fed60147b9657548e1a7e7dce381a990482a9e8745c5cea387dd8ac74096bd"
        ),
        "registry/part_34jtqdz32vbao.parquet": (
            "33b76acf3f6752bebc940e5412f2b68c7cee93c6678d2cb6b3436e827014b8e1"
        ),
        "tables/MatchClaim/part_27u6e6bngux29.parquet": (
            "352106c5bf1882a5d37368e996b4cba6e74223c5596929f80846f0f4a9781a58"
        ),
        "tables/Note/part_2hhmbb8j8zh4n.parquet": (
            "3d571a11be536ed11348a5120eed64caa01c1b89c304b9dcd4a92aa973307b92"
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
            "26137ed742504236ef45428c651890c5f20c1a1e9e80334630a43f5bd23447c7"
        ),
        "tables/MatchClaim.parquet": (
            "352106c5bf1882a5d37368e996b4cba6e74223c5596929f80846f0f4a9781a58"
        ),
        "tables/Note.parquet": (
            "3d571a11be536ed11348a5120eed64caa01c1b89c304b9dcd4a92aa973307b92"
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
            "1f6563d3115a005806baa52ca86fd1f8b46e016e2ebd578c60111decbb2474c3"
        ),
        "registry/part_05xwnkemnlarw.parquet": (
            "83057b21cd29502cd226d5713416d05204a1a6750a523b9b5ec79e1dcf9843fe"
        ),
        "registry/part_0jy80lcbefj6t.parquet": (
            "99a6223382f5df49a0fa87dc93ebf023a79331b9d9b739a1e86f0286759a44ab"
        ),
        "registry/part_0ortg0efsu01y.parquet": (
            "fd73014dbd60e2391617b2f50f91399d8f3452a7959b4639288c5b454820732f"
        ),
        "registry/part_0sa8bzjuhw0vv.parquet": (
            "7ccab344cf1b8a2e42fabcadcb1cd686c870f5943984944a16817bc60710c6df"
        ),
        "registry/part_182na4a2cpeii.parquet": (
            "860784da96843f3a73921fc7649199673a59c0eb159af9f15b768e6cb5e79da8"
        ),
        "registry/part_1olkqzn5a1wlu.parquet": (
            "2d8d3478b319106a589286661e843f6dc1c01df864799cfc898d785403d6241f"
        ),
        "registry/part_1ylsaxb70bkcn.parquet": (
            "ceb6bfb34773d8224bc045d34122c020a56c24edc353f5145da6b1e7747f76a1"
        ),
        "registry/part_23f19lpajk01f.parquet": (
            "3c8b6461c5e78a4ae74d796556934499c3a8396e9735139cc30e7f5a38e1a49b"
        ),
        "registry/part_2heejycc0etsm.parquet": (
            "a570051b90a997cfa4e1f10b73318f8f2f0f09688c5c6b5f2b44c758db5da87a"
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
        "tables/Note/part_0bqv30g3ofjn4.parquet": (
            "cc4b0bcabe4738a78f71da5ab8abadb2df9c547594b7dc23fb2102ef03def3f2"
        ),
        "tables/Note/part_1e0rbccww3ec6.parquet": (
            "18550f48c4b202fcd97fd3d24fa98435942a7d26777adb9187dce9ef7bc42a29"
        ),
        "tables/Note/part_2nucsg30x4i1u.parquet": (
            "f1000de41b5b013a1fa0de21556f3227600c551d70c6e38b438516c57cebb050"
        ),
        "tables/Note/part_2pgkhzgdn31iw.parquet": (
            "6a6632df808cdfa67ee6632acf26f942b56504bfdf1c795d954413afb6527873"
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
