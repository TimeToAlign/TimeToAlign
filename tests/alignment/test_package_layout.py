"""The Parquet layouts of a package: one file per table, one part per write, parts by size.

Values in tests/alignment/README.md, section "The Parquet Layouts of a Package".
"""

from __future__ import annotations

import hashlib
import re
from pathlib import Path
from typing import Any

import pyarrow.parquet as pq
import pytest
import timetoshare
from timetoshare.tables import NON_EVENT_KINDS, package_problems, read_table

from timetoalign.alignment import AlignmentBundle, Chunks, Package
from timetoalign.alignment.package import ParquetLayout
from timetoalign.timelines.types import DiscreteLogicalTimeline

from .test_package_files import _a, _b, _files, _rows

#: A part's name, as the package writer mints it.
_PART = re.compile(r"part_[0-9a-z]{13}\.parquet")

#: The limit the chunked fixtures are written with: 10,485 bytes.
_LIMIT = Chunks(max_mb=0.01)

#: The tables of the package of ``a`` and ``b``, in the order listed.
_TYPES = ("Registry", "Parse", "Note", "Box", "MatchClaim")

_FILE_URLS = (
    "registry.parquet",
    "tables/parses.parquet",
    "tables/Note.parquet",
    "tables/Box.parquet",
    "tables/MatchClaim.parquet",
)

_FOLDER_URLS = (
    "registry/",
    "tables/parses/",
    "tables/Note/",
    "tables/Box/",
    "tables/MatchClaim/",
)

_LAYOUTS: list[ParquetLayout] = ["file", "per_write", Chunks()]


def _piece(name: str, n: int = 300, pitch: int = 60) -> AlignmentBundle:
    """The bundle *name* of the README: two roots of *n* Notes each."""
    bundle = AlignmentBundle(id=name)
    for k in range(2):
        timeline = DiscreteLogicalTimeline(length=100000, uid=f"{name}_t{k}")
        timeline.add_events(
            [
                {
                    "id": f"{name}_t{k}_n{i}",
                    "event_type": "Note",
                    "start": 10 * i,
                    "midi": pitch + i % 12,
                    "label": hashlib.sha256(f"{name}{k}{i}".encode()).hexdigest()[:12],
                }
                for i in range(n)
            ]
        )
        bundle.add_timeline(timeline)
    return bundle


def _written(
    directory: Path, layout: ParquetLayout, bundles: dict[str, AlignmentBundle]
) -> Path:
    """*bundles* (by manifest URL) staged and written in *layout*."""
    package = Package(parquet_layout=layout)
    for url, bundle in bundles.items():
        package.write_bundle(bundle, url)
    return package.to_file(directory / "package.yaml")


def _runs(directory: Path, folder: str) -> list[tuple[Any, ...]]:
    """The parts of the folder *folder* of the package in *directory*, in the
    order of their first keys: each part's first and last event row (by
    ID), its count of event rows and of non-event rows."""
    runs = []
    for path in sorted((directory / folder).glob("*.parquet")):
        rows = pq.read_table(
            path, columns=["id", "kind"] if folder == "registry" else ["id"]
        )
        kinds = rows.column("kind").to_pylist() if folder == "registry" else None
        ids = rows.column("id").to_pylist()
        events = [
            i
            for at, i in enumerate(ids)
            if kinds is None or kinds[at] not in NON_EVENT_KINDS
        ]
        first = (events[0], events[-1], len(events)) if events else (None, None, 0)
        runs.append((*first, len(ids) - len(events)))
    return sorted(runs, key=lambda run: (run[0] is None, run[0] or ""))


def _holds_none_of(path: Path, prefix: str) -> bool:
    """Whether the file at *path* is a part holding no row whose ID starts
    with *prefix*."""
    if path.suffix != ".parquet":
        return False
    ids = pq.read_table(path, columns=["id"]).column("id").to_pylist()
    return not any(str(i).startswith(prefix) for i in ids)


def _changed(before: dict[str, bytes], after: dict[str, bytes]) -> list[str]:
    """The files added, removed or rewritten with other bytes."""
    return sorted(
        name
        for name in before.keys() | after.keys()
        if before.get(name) != after.get(name)
    )


def _tables(path: Path) -> list[tuple[str, str]]:
    """The tables ``package.yaml`` lists, each its type and URL."""
    document = timetoshare.loads(path.read_text(encoding="utf-8"))
    return [(table["type"], table["url"]) for table in document["tables"]]


def _resources(path: Path) -> list[tuple[str, str]]:
    """The table resources of the manifest at *path*, each its type and URL."""
    manifest = timetoshare.loads(path.read_text(encoding="utf-8"))
    return sorted(
        (resource["type"], resource["url"])
        for resource in manifest["resources"]
        if resource["type"] in ("Registry", "MatchClaim")
    )


def _notes(bundle: AlignmentBundle, name: str) -> dict[str, tuple[Any, ...]]:
    """Every Note of the bundle *name*, by ID: its start, ``midi`` and ``label``."""
    return {
        row["id"]: (row["start"], row["midi"], row["label"])
        for k in range(2)
        for row in bundle.get_timeline(f"{name}_t{k}").events.table.to_pylist()
    }


class TestUrls:
    @pytest.mark.parametrize("layout", _LAYOUTS, ids=str)
    def test_the_urls_of_each_layout(
        self, tmp_path: Path, layout: ParquetLayout
    ) -> None:
        a, b = _a(), _b()
        path = _written(tmp_path, layout, {"a.tts.yaml": a, "b.tts.yaml": b})

        urls = _FILE_URLS if layout == "file" else _FOLDER_URLS
        assert _tables(path) == list(zip(_TYPES, urls, strict=True))
        names = [name for name in _files(tmp_path) if name.endswith(".parquet")]
        if layout == "file":
            assert sorted(names) == sorted(urls)
        else:
            assert sorted(name.rsplit("/", 1)[0] + "/" for name in names) == sorted(
                urls
            )
            assert all(_PART.fullmatch(name.rsplit("/", 1)[1]) for name in names)
        assert _resources(tmp_path / "a.tts.yaml") == [
            ("MatchClaim", urls[4]),
            ("Registry", urls[0]),
        ]
        assert _resources(tmp_path / "b.tts.yaml") == [("Registry", urls[0])]
        for name in ("package.yaml", "a.tts.yaml", "b.tts.yaml"):
            text = (tmp_path / name).read_text(encoding="utf-8")
            assert "per_write" not in text and "max_mb" not in text
        assert package_problems(path) == []
        opened = Package.from_file(path, parquet_layout=layout)
        assert opened.parquet_layout == layout
        for url, bundle in (("a.tts.yaml", a), ("b.tts.yaml", b)):
            read = opened.bundle(url)
            assert _rows(read) == _rows(bundle)
            assert read.match_claim_table == bundle.match_claim_table


class TestSameBundlesAgain:
    @pytest.mark.parametrize("layout", _LAYOUTS, ids=str)
    def test_the_same_bundles_again_change_no_byte(
        self, tmp_path: Path, layout: ParquetLayout
    ) -> None:
        path = _written(tmp_path, layout, {"a.tts.yaml": _a(), "b.tts.yaml": _b()})
        before = _files(tmp_path)

        opened = Package.from_file(path, parquet_layout=layout)
        for url in ("a.tts.yaml", "b.tts.yaml"):
            opened.write_bundle(opened.bundle(url), url)

        assert _files(tmp_path) == before

    def test_the_same_chunked_bundles_again_change_no_byte(
        self, tmp_path: Path
    ) -> None:
        path = _written(tmp_path, _LIMIT, {f"{m}.tts.yaml": _piece(m) for m in "xyz"})
        before = _files(tmp_path)

        opened = Package.from_file(path, parquet_layout=_LIMIT)
        for m in "xyz":
            opened.write_bundle(opened.bundle(f"{m}.tts.yaml"), f"{m}.tts.yaml")

        assert _files(tmp_path) == before

    def test_a_bundle_built_twice_is_written_twice_alike(self, tmp_path: Path) -> None:
        for folder in ("one", "two"):
            _written(tmp_path / folder, _LIMIT, {"x.tts.yaml": _piece("x")})

        one, two = _files(tmp_path / "one"), _files(tmp_path / "two")
        for files in (one, two):
            for name in [name for name in files if name.startswith("tables/parses/")]:
                del files[name]
        assert [name for name in one if name.endswith(".parquet")] == [
            name for name in two if name.endswith(".parquet")
        ]
        assert len([name for name in one if name.endswith(".parquet")]) == 2
        assert one == two


class TestChunks:
    def test_parts_are_cut_along_the_sort_order(self, tmp_path: Path) -> None:
        bundles = {f"{m}.tts.yaml": _piece(m) for m in "xyz"}
        path = _written(tmp_path, _LIMIT, bundles)

        assert _runs(tmp_path, "registry") == [
            ("x_t0_n0", "y_t0_n299", 900, 18),
            ("y_t1_n0", "z_t1_n299", 900, 0),
        ]
        assert _runs(tmp_path, "tables/Note") == [
            ("x_t0_n0", "y_t0_n299", 900, 0),
            ("y_t1_n0", "z_t1_n299", 900, 0),
        ]
        # The first part in file-name order holds the non-event rows.
        first = sorted((tmp_path / "registry").glob("*.parquet"))[0]
        kinds = pq.read_table(first, columns=["kind"]).column("kind").to_pylist()
        assert sum(kind in NON_EVENT_KINDS for kind in kinds) == 18
        for folder in ("registry", "tables/Note", "tables/parses"):
            for part in (tmp_path / folder).glob("*.parquet"):
                assert part.stat().st_size <= _LIMIT.max_bytes
        assert package_problems(path) == []
        opened = Package.from_file(path, parquet_layout=_LIMIT)
        for url, bundle in bundles.items():
            name = url.split(".")[0]
            read = _notes(opened.bundle(url), name)
            assert len(read) == 600
            assert read == _notes(bundle, name)

    def test_rewriting_one_manifest_leaves_the_other_parts(
        self, tmp_path: Path
    ) -> None:
        path = _written(tmp_path, _LIMIT, {f"{m}.tts.yaml": _piece(m) for m in "xyz"})
        before = _files(tmp_path)
        (x_part,) = [
            part.relative_to(tmp_path).as_posix()
            for part in (tmp_path / "tables" / "Note").glob("*.parquet")
            if "x_t0_n0" in pq.read_table(part, columns=["id"]).column("id").to_pylist()
        ]
        opened = Package.from_file(path, parquet_layout=_LIMIT)

        opened.write_bundle(_piece("x", pitch=61), "x.tts.yaml")

        after = _files(tmp_path)
        assert _changed(before, after) == [x_part]
        assert package_problems(path) == []
        assert _notes(opened.bundle("x.tts.yaml"), "x") == _notes(
            _piece("x", pitch=61), "x"
        )

        # Grown past the limit, the parts holding x's rows are split.
        before = after
        untouched = [name for name in before if _holds_none_of(tmp_path / name, "x_")]
        assert [name.rsplit("/", 1)[0] for name in untouched] == [
            "registry",
            "tables/Note",
            "tables/parses",
        ]
        opened.write_bundle(_piece("x", n=600, pitch=61), "x.tts.yaml")

        after = _files(tmp_path)
        assert _runs(tmp_path, "registry") == [
            ("x_t0_n0", "x_t1_n140", 741, 18),
            ("x_t1_n141", "y_t0_n299", 759, 0),
            ("y_t1_n0", "z_t1_n299", 900, 0),
        ]
        assert _runs(tmp_path, "tables/Note") == [
            ("x_t0_n0", "x_t1_n149", 750, 0),
            ("x_t1_n150", "y_t0_n299", 750, 0),
            ("y_t1_n0", "z_t1_n299", 900, 0),
        ]
        for name in untouched:
            assert after[name] == before[name]
        for folder in ("registry", "tables/Note"):
            for part in (tmp_path / folder).glob("*.parquet"):
                assert part.stat().st_size <= _LIMIT.max_bytes
        assert package_problems(path) == []

        # Without events, x's rows leave; a part left without a row goes, the
        # others are not merged.
        empty = AlignmentBundle(id="x")
        for k in range(2):
            empty.add_timeline(DiscreteLogicalTimeline(length=100000, uid=f"x_t{k}"))
        opened.write_bundle(empty, "x.tts.yaml")

        assert _runs(tmp_path, "registry") == [
            ("y_t0_n0", "y_t0_n299", 300, 0),
            ("y_t1_n0", "z_t1_n299", 900, 0),
            (None, None, 0, 18),
        ]
        assert _runs(tmp_path, "tables/Note") == [
            ("y_t0_n0", "y_t0_n299", 300, 0),
            ("y_t1_n0", "z_t1_n299", 900, 0),
        ]
        assert package_problems(path) == []
        reopened = Package.from_file(path, parquet_layout=_LIMIT)
        assert reopened.bundle("x.tts.yaml").get_timeline("x_t0").n_events == 0
        for name in "yz":
            assert _notes(reopened.bundle(f"{name}.tts.yaml"), name) == _notes(
                _piece(name), name
            )


class TestPerWrite:
    def test_one_part_per_write(self, tmp_path: Path) -> None:
        path = _written(
            tmp_path,
            "per_write",
            {"x.tts.yaml": _piece("x"), "y.tts.yaml": _piece("y")},
        )
        for folder in ("registry", "tables/Note", "tables/parses"):
            assert len(list((tmp_path / folder).glob("*.parquet"))) == 1
        before = _files(tmp_path)
        (old_registry,) = [name for name in before if name.startswith("registry/")]
        opened = Package.from_file(path, parquet_layout="per_write")

        opened.write_bundle(_piece("z"), "z.tts.yaml")

        after = _files(tmp_path)
        new = sorted(set(after) - set(before))
        assert [name.rsplit("/", 1)[0] for name in new] == [
            "registry",
            "tables/Note",
            "tables/parses",
            "z.tts.yaml",
        ]
        # The registry's first part in file-name order takes z's non-event
        # rows; package.yaml lists z.
        rewritten = ["package.yaml"] + ([old_registry] if old_registry < new[0] else [])
        assert [name for name in before if before[name] != after[name]] == rewritten
        assert package_problems(path) == []

        before = after
        (x_and_y,) = [
            name
            for name in before
            if name.startswith("tables/Note/")
            and not _holds_none_of(tmp_path / name, "x_")
        ]
        opened.write_bundle(_piece("x", pitch=61), "x.tts.yaml")

        after = _files(tmp_path)
        (fresh,) = sorted(
            name for name in set(after) - set(before) if name.startswith("tables/Note/")
        )
        assert _changed(before, after) == sorted([x_and_y, fresh])
        assert sorted(
            pq.read_table(tmp_path / x_and_y, columns=["id"]).column("id").to_pylist()
        ) == sorted(f"y_t{k}_n{i}" for k in range(2) for i in range(300))
        assert len(pq.read_table(tmp_path / fresh)) == 600
        assert package_problems(path) == []
        assert _notes(opened.bundle("x.tts.yaml"), "x") == _notes(
            _piece("x", pitch=61), "x"
        )


class TestFile:
    def test_the_one_file_is_rewritten(self, tmp_path: Path) -> None:
        path = _written(
            tmp_path, "file", {"x.tts.yaml": _piece("x"), "y.tts.yaml": _piece("y")}
        )
        before = _files(tmp_path)
        opened = Package.from_file(path, parquet_layout="file")

        opened.write_bundle(_piece("x", pitch=61), "x.tts.yaml")

        after = _files(tmp_path)
        assert _changed(before, after) == ["tables/Note.parquet"]
        midi = {
            row["id"]: row["midi"]
            for row in pq.read_table(tmp_path / "tables" / "Note.parquet").to_pylist()
        }
        assert midi == {
            f"{m}_t{k}_n{i}": (61 if m == "x" else 60) + i % 12
            for m in "xy"
            for k in range(2)
            for i in range(300)
        }
        assert package_problems(path) == []


class TestConversion:
    def test_a_package_in_another_layout_is_converted_by_a_write(
        self, tmp_path: Path
    ) -> None:
        a, b = _a(), _b()
        path = _written(tmp_path, "file", {"a.tts.yaml": a, "b.tts.yaml": b})
        before = _files(tmp_path)

        opened = Package.from_file(path, parquet_layout=Chunks())
        assert _files(tmp_path) == before
        opened.write_bundle(opened.bundle("b.tts.yaml"), "b.tts.yaml")

        assert _tables(path) == [
            ("Registry", "registry/"),
            ("Parse", "tables/parses/"),
            ("Note", "tables/Note/"),
            ("Box", "tables/Box.parquet"),
            ("MatchClaim", "tables/MatchClaim.parquet"),
        ]
        names = sorted(name for name in _files(tmp_path) if name.endswith(".parquet"))
        assert [name.rsplit("/", 1)[0] for name in names] == [
            "registry",
            "tables",
            "tables",
            "tables/Note",
            "tables/parses",
        ]
        assert [
            name
            for name in names
            if name.startswith("tables/") and name.count("/") == 1
        ] == [
            "tables/Box.parquet",
            "tables/MatchClaim.parquet",
        ]
        assert _resources(tmp_path / "a.tts.yaml") == [
            ("MatchClaim", "tables/MatchClaim.parquet"),
            ("Registry", "registry/"),
        ]
        old = timetoshare.loads(before["a.tts.yaml"].decode("utf-8"))
        new = timetoshare.loads((tmp_path / "a.tts.yaml").read_text(encoding="utf-8"))
        assert [r for r in new["resources"] if r["type"] != "Registry"] == [
            r for r in old["resources"] if r["type"] != "Registry"
        ]
        registry = read_table(tmp_path / "registry", type="Registry").to_pylist()
        assert {row["location"] for row in registry if row["kind"] == "Note"} == {
            "tables/Note/"
        }
        assert package_problems(path) == []
        reopened = Package.from_file(path, parquet_layout="file")
        for url, bundle in (("a.tts.yaml", a), ("b.tts.yaml", b)):
            read = reopened.bundle(url)
            assert _rows(read) == _rows(bundle)
            assert read.match_claim_table == bundle.match_claim_table

        reopened.write_bundle(reopened.bundle("a.tts.yaml"), "a.tts.yaml")

        assert _tables(path) == list(zip(_TYPES, _FILE_URLS, strict=True))
        assert sorted(
            name for name in _files(tmp_path) if name.endswith(".parquet")
        ) == sorted(_FILE_URLS)
        assert _resources(tmp_path / "b.tts.yaml") == [("Registry", "registry.parquet")]
        assert package_problems(path) == []
        for url, bundle in (("a.tts.yaml", a), ("b.tts.yaml", b)):
            assert _rows(Package.from_file(path).bundle(url)) == _rows(bundle)


class TestRegistryFolder:
    def test_a_registry_folder_always_holds_a_part(self, tmp_path: Path) -> None:
        bundle = AlignmentBundle(id="bare")
        bundle.add_timeline(DiscreteLogicalTimeline(length=100, uid="bare_t"))

        path = _written(tmp_path, Chunks(), {"bare.tts.yaml": bundle})

        (part,) = (tmp_path / "registry").glob("*.parquet")
        kinds = pq.read_table(part, columns=["kind"]).column("kind").to_pylist()
        assert kinds and all(kind in NON_EVENT_KINDS for kind in kinds)
        assert package_problems(path) == []


class TestLayoutValues:
    @pytest.mark.parametrize("value", [0, -1])
    def test_a_size_limit_is_above_zero(self, value: float) -> None:
        with pytest.raises(ValueError) as refused:
            Chunks(max_mb=value)
        assert str(refused.value) == (
            f"A part's size limit is a number of mebibytes above zero, not {value}."
        )

    def test_a_layout_is_one_of_the_three(self, tmp_path: Path) -> None:
        message = (
            "A package's parquet_layout is 'file', 'per_write' or "
            "Chunks(max_mb=...), not 'folder'."
        )
        with pytest.raises(ValueError) as refused:
            Package(parquet_layout="folder")  # type: ignore[arg-type]
        assert str(refused.value) == message
        path = Package().to_file(tmp_path / "package.yaml")
        with pytest.raises(ValueError) as refused:
            Package.from_file(path, parquet_layout="folder")  # type: ignore[arg-type]
        assert str(refused.value) == message
