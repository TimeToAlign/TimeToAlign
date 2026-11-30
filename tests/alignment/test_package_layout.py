"""The Parquet layouts of a package: one file per table, one part per write, parts by size.

Values in tests/alignment/README.md, section "The Parquet Layouts of a Package".
"""

from __future__ import annotations

import hashlib
import math
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq
import pytest
import timetoshare
from timetoshare.tables import (
    NON_EVENT_KINDS,
    PackageProblem,
    package_problems,
    read_table,
)

from timetoalign.alignment import AlignmentBundle, Chunks, Package, ParquetLayout
from timetoalign.alignment import package as package_module
from timetoalign.alignment.bundle import Resource
from timetoalign.timelines.manifest import event_tables
from timetoalign.timelines.types import DiscreteLogicalTimeline

from .test_package_files import _a, _b, _files, _rows

#: Every package of this module is written in row groups of 100 rows.
pytestmark = pytest.mark.usefixtures("small_row_groups")

#: A part's name, as the package writer mints it.
_PART = re.compile(r"part_[0-9a-z]{13}\.parquet")

#: The name of a registry folder's first part, which holds the non-event rows.
_FIRST = "part_0000000000000.parquet"

#: The limit the chunked fixtures are written with: 10,485 bytes.
_LIMIT = Chunks(max_mb=0.01)

#: The tables of the package of ``a`` and ``b``, in the order listed.
_TYPES = ("Registry", "Parse", "Note", "Box", "MatchClaim")

_FILE_URLS = (
    "tables/registry.parquet",
    "tables/parses.parquet",
    "tables/Note.parquet",
    "tables/Box.parquet",
    "tables/MatchClaim.parquet",
)

_FOLDER_URLS = (
    "tables/registry/",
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


def _velocities(name: str, velocity: Callable[[int], Any]) -> AlignmentBundle:
    """The bundle *name* of the README for column types: one root of five
    Notes, their ``velocity`` *velocity* of their index."""
    bundle = AlignmentBundle(id=name)
    timeline = DiscreteLogicalTimeline(length=1000, uid=f"{name}_t")
    timeline.add_events(
        [
            {
                "id": f"{name}_n{i}",
                "event_type": "Note",
                "start": 10 * i,
                "velocity": velocity(i),
            }
            for i in range(5)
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
            path, columns=["id", "kind"] if folder == "tables/registry" else ["id"]
        )
        kinds = rows.column("kind").to_pylist() if folder == "tables/registry" else None
        ids = rows.column("id").to_pylist()
        events = [
            i
            for at, i in enumerate(ids)
            if kinds is None or kinds[at] not in NON_EVENT_KINDS
        ]
        first = (events[0], events[-1], len(events)) if events else (None, None, 0)
        runs.append((*first, len(ids) - len(events)))
    return sorted(runs, key=lambda run: (run[0] is None, run[0] or ""))


def _rolled(directory: Path, folder: str, limit: Chunks) -> list[tuple[int, int, int]]:
    """The parts of the folder *folder* of the package in *directory*, each
    as its count of rows, the bytes of its row groups (with the 4 bytes
    before them, as written when it was closed) and the bytes of its last
    row group, sorted; each part, asserted, below the limit before its last
    row group, so that it was closed at the first row group reaching it."""
    rolled = []
    for path in (directory / folder).glob("*.parquet"):
        metadata = pq.read_metadata(path)
        groups = [
            sum(
                metadata.row_group(i).column(j).total_compressed_size
                for j in range(metadata.num_columns)
            )
            for i in range(metadata.num_row_groups)
        ]
        written = 4 + sum(groups)
        assert written - groups[-1] < limit.max_bytes
        rolled.append((metadata.num_rows, written, groups[-1]))
    return sorted(rolled)


def _in_parts(directory: Path, folder: str, staged: list[str]) -> list[str]:
    """The IDs of the event rows of the folder *folder* of the package in
    *directory*, each part's in its order, the parts in the order their
    first rows hold in *staged*: the IDs staged, where each part is a run
    of them."""
    parts = []
    for path in (directory / folder).glob("*.parquet"):
        rows = pq.read_table(
            path, columns=["id", "kind"] if folder == "tables/registry" else ["id"]
        ).to_pylist()
        ids = [row["id"] for row in rows if row.get("kind") not in NON_EVENT_KINDS]
        if ids:
            parts.append(ids)
    return [
        i for ids in sorted(parts, key=lambda ids: staged.index(ids[0])) for i in ids
    ]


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
                [*urls, "tables/registry/"]
            )
            assert all(_PART.fullmatch(name.rsplit("/", 1)[1]) for name in names)
            assert f"tables/registry/{_FIRST}" in names
            assert _runs(tmp_path, "tables/registry")[-1][:3] == (None, None, 0)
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

    @pytest.mark.parametrize("layout", _LAYOUTS, ids=str)
    def test_a_nan_is_equal_to_a_nan(
        self, tmp_path: Path, layout: ParquetLayout
    ) -> None:
        def nan_at_two(base: int) -> Callable[[int], float]:
            return lambda i: math.nan if i == 2 else float(base + i)

        bundles = {
            "v.tts.yaml": _velocities("v", nan_at_two(60)),
            "w.tts.yaml": _velocities("w", nan_at_two(70)),
        }
        path = _written(tmp_path, layout, bundles)
        before = _files(tmp_path)

        opened = Package.from_file(path, parquet_layout=layout)
        for url, bundle in bundles.items():
            opened.write_bundle(bundle, url)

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
        assert len([name for name in one if name.endswith(".parquet")]) == 3
        assert f"tables/registry/{_FIRST}" in one
        assert one == two


class TestChunks:
    def test_parts_roll_at_the_limit_in_staging_order(self, tmp_path: Path) -> None:
        bundles = {f"{m}.tts.yaml": _piece(m) for m in "xyz"}
        path = _written(tmp_path, _LIMIT, bundles)

        assert _runs(tmp_path, "tables/registry") == [
            ("x_t0_n0", "y_t0_n99", 700, 0),
            ("y_t0_n100", "z_t0_n199", 700, 0),
            ("z_t0_n200", "z_t1_n299", 400, 0),
            (None, None, 0, 18),
        ]
        assert _runs(tmp_path, "tables/Note") == [
            ("x_t0_n0", "y_t0_n299", 900, 0),
            ("y_t1_n0", "z_t1_n299", 900, 0),
        ]
        # Each part a run of the rows staged, the runs one after the other.
        staged = [
            i
            for bundle in bundles.values()
            for i in event_tables(bundle.registry, events=True)
            .rows.column("id")
            .to_pylist()
        ]
        for folder in ("tables/registry", "tables/Note"):
            assert _in_parts(tmp_path, folder, staged) == staged
        # The first part holds the non-event rows, and no event row.
        first = sorted((tmp_path / "tables" / "registry").glob("*.parquet"))[0]
        assert first.name == _FIRST
        kinds = pq.read_table(first, columns=["kind"]).column("kind").to_pylist()
        assert len(kinds) == 18
        assert all(kind in NON_EVENT_KINDS for kind in kinds)
        # Closed at the first row group of 100 rows whose bytes reach the
        # limit (10,485), the table's last part below it.
        assert _rolled(tmp_path, "tables/registry", _LIMIT) == [
            (18, 1232, 1228),
            (400, 6168, 1530),
            (700, 10802, 1530),
            (700, 10846, 1574),
        ]
        assert _rolled(tmp_path, "tables/Note", _LIMIT) == [
            (900, 11038, 1218),
            (900, 11039, 1227),
        ]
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
        x_parts = sorted(
            name
            for name in before
            if name.startswith("tables/Note/")
            and not _holds_none_of(tmp_path / name, "x_")
        )
        opened = Package.from_file(path, parquet_layout=_LIMIT)

        opened.write_bundle(_piece("x", pitch=61), "x.tts.yaml")

        after = _files(tmp_path)
        # The Note part holding x's rows is rewritten into a part named anew:
        # the rows kept, then x's.
        assert len(x_parts) == 1
        new = sorted(set(after) - set(before))
        assert len(new) == 1 and all(name.startswith("tables/Note/") for name in new)
        assert _changed(before, after) == sorted([*x_parts, *new])
        assert package_problems(path) == []
        assert _notes(opened.bundle("x.tts.yaml"), "x") == _notes(
            _piece("x", pitch=61), "x"
        )

        # Grown past the limit, the parts holding x's rows are split.
        before = after
        untouched = [name for name in before if _holds_none_of(tmp_path / name, "x_")]
        assert [name.rsplit("/", 1)[0] for name in untouched] == [
            "tables/Note",
            "tables/parses",
            "tables/registry",
            "tables/registry",
        ]
        opened.write_bundle(_piece("x", n=600, pitch=61), "x.tts.yaml")

        after = _files(tmp_path)
        assert _runs(tmp_path, "tables/registry") == [
            ("x_t1_n0", "x_t1_n599", 600, 0),
            ("y_t0_n0", "x_t0_n599", 700, 0),
            ("y_t0_n100", "z_t0_n199", 700, 0),
            ("z_t0_n200", "z_t1_n299", 400, 0),
            (None, None, 0, 18),
        ]
        assert _runs(tmp_path, "tables/Note") == [
            ("x_t1_n0", "x_t1_n599", 600, 0),
            ("y_t0_n0", "x_t0_n599", 900, 0),
            ("y_t1_n0", "z_t1_n299", 900, 0),
        ]
        for name in untouched:
            assert after[name] == before[name]
        assert _rolled(tmp_path, "tables/registry", _LIMIT) == [
            (18, 1232, 1228),
            (400, 6168, 1530),
            (600, 9228, 1530),
            (700, 10802, 1530),
            (700, 10802, 1530),
        ]
        assert _rolled(tmp_path, "tables/Note", _LIMIT) == [
            (600, 7342, 1218),
            (900, 11010, 1211),
            (900, 11039, 1227),
        ]
        assert package_problems(path) == []

        # Without events, x's rows leave; a part left without a row goes, the
        # others are not merged.
        empty = AlignmentBundle(id="x")
        for k in range(2):
            empty.add_timeline(DiscreteLogicalTimeline(length=100000, uid=f"x_t{k}"))
        opened.write_bundle(empty, "x.tts.yaml")

        assert _runs(tmp_path, "tables/registry") == [
            ("y_t0_n0", "y_t0_n99", 100, 0),
            ("y_t0_n100", "z_t0_n199", 700, 0),
            ("z_t0_n200", "z_t1_n299", 400, 0),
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
        for folder, parts in (
            ("tables/registry", 2),
            ("tables/Note", 1),
            ("tables/parses", 1),
        ):
            assert len(list((tmp_path / folder).glob("*.parquet"))) == parts
        before = _files(tmp_path)
        opened = Package.from_file(path, parquet_layout="per_write")

        opened.write_bundle(_piece("z"), "z.tts.yaml")

        after = _files(tmp_path)
        new = sorted(set(after) - set(before))
        assert [name.rsplit("/", 1)[0] for name in new] == [
            "tables/Note",
            "tables/parses",
            "tables/registry",
            "z.tts.yaml",
        ]
        # The registry's first part in file-name order takes z's non-event
        # rows; package.yaml lists z.
        assert [name for name in before if before[name] != after[name]] == [
            "package.yaml",
            f"tables/registry/{_FIRST}",
        ]
        assert package_problems(path) == []

        before = after
        (x_and_y,) = [
            name
            for name in before
            if name.startswith("tables/Note/")
            and not _holds_none_of(tmp_path / name, "x_")
        ]
        held = (
            pq.read_table(tmp_path / x_and_y, columns=["id"]).column("id").to_pylist()
        )
        opened.write_bundle(_piece("x", pitch=61), "x.tts.yaml")

        after = _files(tmp_path)
        # The part losing x's rows is rewritten into the write's one new part:
        # y's rows it keeps, in their order, then x's new ones.
        (fresh,) = sorted(
            name for name in set(after) - set(before) if name.startswith("tables/Note/")
        )
        assert _changed(before, after) == sorted([x_and_y, fresh])
        ids = pq.read_table(tmp_path / fresh, columns=["id"]).column("id").to_pylist()
        assert ids[:600] == [i for i in held if i.startswith("y_")]
        assert sorted(ids[600:]) == sorted(
            f"x_t{k}_n{i}" for k in range(2) for i in range(300)
        )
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
            ("Registry", "tables/registry/"),
            ("Parse", "tables/parses/"),
            ("Note", "tables/Note/"),
            ("Box", "tables/Box.parquet"),
            ("MatchClaim", "tables/MatchClaim.parquet"),
        ]
        names = sorted(name for name in _files(tmp_path) if name.endswith(".parquet"))
        assert [name.rsplit("/", 1)[0] for name in names] == [
            "tables",
            "tables",
            "tables/Note",
            "tables/parses",
            "tables/registry",
            "tables/registry",
        ]
        assert f"tables/registry/{_FIRST}" in names
        assert _runs(tmp_path, "tables/registry")[-1][:3] == (None, None, 0)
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
            ("Registry", "tables/registry/"),
        ]
        old = timetoshare.loads(before["a.tts.yaml"].decode("utf-8"))
        new = timetoshare.loads((tmp_path / "a.tts.yaml").read_text(encoding="utf-8"))
        assert [r for r in new["resources"] if r["type"] != "Registry"] == [
            r for r in old["resources"] if r["type"] != "Registry"
        ]
        registry = read_table(
            tmp_path / "tables" / "registry", type="Registry"
        ).to_pylist()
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
        assert _resources(tmp_path / "b.tts.yaml") == [
            ("Registry", "tables/registry.parquet")
        ]
        assert package_problems(path) == []
        for url, bundle in (("a.tts.yaml", a), ("b.tts.yaml", b)):
            assert _rows(Package.from_file(path).bundle(url)) == _rows(bundle)


class TestRegistryFolder:
    def test_a_registry_folder_always_holds_its_first_part(
        self, tmp_path: Path
    ) -> None:
        bundle = AlignmentBundle(id="bare")
        bundle.add_timeline(DiscreteLogicalTimeline(length=100, uid="bare_t"))

        path = _written(tmp_path, Chunks(), {"bare.tts.yaml": bundle})

        (part,) = (tmp_path / "tables" / "registry").glob("*.parquet")
        assert part.name == _FIRST
        kinds = pq.read_table(part, columns=["kind"]).column("kind").to_pylist()
        assert kinds and all(kind in NON_EVENT_KINDS for kind in kinds)
        assert package_problems(path) == []


class TestNonEventRows:
    def test_a_non_event_change_rewrites_no_event_part(self, tmp_path: Path) -> None:
        path = _written(tmp_path, _LIMIT, {f"{m}.tts.yaml": _piece(m) for m in "xyz"})
        before = _files(tmp_path)
        x = _piece("x")
        x.create_match_claims(
            [
                (f"x_t0_n{i}", "x_t0", f"x_t1_n{(i + shift) % 300}", "x_t1")
                for shift in (0, 1)
                for i in range(300)
            ]
        )
        opened = Package.from_file(path, parquet_layout=_LIMIT)

        opened.write_bundle(x, "x.tts.yaml")

        after = _files(tmp_path)
        claims = sorted(name for name in after if name.startswith("tables/MatchClaim/"))
        split = sorted(set(after) - set(before) - set(claims))
        assert len(claims) == 2 and len(split) == 1
        assert _changed(before, after) == sorted(
            ["package.yaml", f"tables/registry/{_FIRST}", "x.tts.yaml", *split, *claims]
        )
        assert _runs(tmp_path, "tables/registry") == [
            ("x_t0_n0", "y_t0_n99", 700, 0),
            ("y_t0_n100", "z_t0_n199", 700, 0),
            ("z_t0_n200", "z_t1_n299", 400, 0),
            (None, None, 0, 600),
            (None, None, 0, 19),
        ]
        # Rolled in their order at the first row group reaching the limit:
        # the first part keeps its name and the first 600 of the 619
        # non-event rows, no event row among them.
        assert (
            pq.read_metadata(tmp_path / "tables" / "registry" / _FIRST).num_rows == 600
        )
        assert _rolled(tmp_path, "tables/registry", _LIMIT) == [
            (19, 1299, 1295),
            (400, 6168, 1530),
            (600, 12403, 2060),
            (700, 10802, 1530),
            (700, 10846, 1574),
        ]
        assert _rolled(tmp_path, "tables/MatchClaim", _LIMIT) == [
            (300, 11112, 3644),
            (300, 11120, 3636),
        ]
        assert package_problems(path) == []
        before = after

        opened.write_bundle(opened.bundle("x.tts.yaml"), "x.tts.yaml")

        assert _files(tmp_path) == before

    def test_a_part_the_non_event_rows_roll_into_is_undone(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        path = _written(tmp_path, _LIMIT, {f"{m}.tts.yaml": _piece(m) for m in "xyz"})
        before = _files(tmp_path)
        x = _piece("x")
        x.create_match_claims(
            [
                (f"x_t0_n{i}", "x_t0", f"x_t1_n{(i + shift) % 300}", "x_t1")
                for shift in (0, 1)
                for i in range(300)
            ]
        )
        opened = Package.from_file(path, parquet_layout=_LIMIT)
        rolled: list[list[str]] = []

        def refused(at: Path) -> list[PackageProblem]:
            rolled.append(sorted(set(_files(tmp_path)) - set(before)))
            return [PackageProblem("duplicate_id", "x.tts.yaml", 0, (), "induced")]

        monkeypatch.setattr(package_module, "package_problems", refused)
        with pytest.raises(ValueError):
            opened.write_bundle(x, "x.tts.yaml")

        # The registry part rolled over into and the two MatchClaim parts.
        assert rolled == [
            [
                "tables/MatchClaim/part_0m05njjlc5u2j.parquet",
                "tables/MatchClaim/part_2yjpci3ixe7ik.parquet",
                "tables/registry/part_4yfc5ay2fik86.parquet",
            ]
        ]
        assert _files(tmp_path) == before
        assert sorted(
            p.relative_to(tmp_path).as_posix()
            for p in tmp_path.rglob("*")
            if p.is_file()
        ) == sorted(before)

    def test_a_rewritten_mixed_part_keeps_the_first_part_s_rows(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        path = _written(tmp_path, _LIMIT, {f"{m}.tts.yaml": _piece(m) for m in "xyz"})
        registry = tmp_path / "tables" / "registry"
        (event,) = [
            p
            for p in sorted(registry.glob("*.parquet"))
            if "y_t1_n0" in pq.read_table(p, columns=["id"]).column("id").to_pylist()
        ]
        held, events = pq.read_table(registry / _FIRST), pq.read_table(event)
        at_y = pc.equal(held.column("location"), "y.tts.yaml")
        pq.write_table(pa.concat_tables([events, held.filter(at_y)]), event)
        pq.write_table(held.filter(pc.invert(at_y)), registry / _FIRST)
        z = tmp_path / "z.tts.yaml"
        z.write_text(
            z.read_text(encoding="utf-8").replace(
                f'timetoshare: "{timetoshare.SCHEMA_VERSION}"', 'timetoshare: "9.9.9"'
            ),
            encoding="utf-8",
        )
        monkeypatch.setattr(package_module, "package_problems", lambda at: [])
        opened = Package.from_file(path, parquet_layout=_LIMIT)

        opened.write_bundle(_piece("y", n=299), "y.tts.yaml")

        first = pq.read_table(registry / _FIRST, columns=["id", "location"])
        assert sorted(zip(*first.to_pydict().values(), strict=True)) == sorted(
            zip(*held.select(["id", "location"]).to_pydict().values(), strict=True)
        )
        assert [run[3] for run in _runs(tmp_path, "tables/registry")] == [0, 0, 0, 18]


class TestColumnTypes:
    _CHANGES = [
        (
            lambda i: 60 + i,
            lambda i: float(60 + i),
            "double",
            [60.0, 61.0, 62.0, 63.0, 64.0],
        ),
        (lambda i: float(60 + i), lambda i: 60 + i, "int64", [60, 61, 62, 63, 64]),
        (lambda i: str(60 + i), lambda i: 60 + i, "int64", [60, 61, 62, 63, 64]),
    ]

    @pytest.mark.parametrize("layout", _LAYOUTS, ids=str)
    @pytest.mark.parametrize(
        ("first", "then", "type_", "values"),
        _CHANGES,
        ids=["int-float", "float-int", "str-int"],
    )
    def test_a_rewrite_keeps_the_new_type(
        self,
        tmp_path: Path,
        layout: ParquetLayout,
        first: Callable[[int], Any],
        then: Callable[[int], Any],
        type_: str,
        values: list[Any],
    ) -> None:
        path = _written(tmp_path, layout, {"v.tts.yaml": _velocities("v", first)})
        opened = Package.from_file(path, parquet_layout=layout)

        opened.write_bundle(_velocities("v", then), "v.tts.yaml")

        events = Package.from_file(path).bundle("v.tts.yaml").get_timeline("v_t")
        table = events.events.table
        assert str(table.schema.field("velocity").type) == type_
        assert table.column("velocity").to_pylist() == values
        assert package_problems(path) == []

    @pytest.mark.parametrize("layout", _LAYOUTS, ids=str)
    def test_a_part_shared_with_the_old_type_is_refused(
        self, tmp_path: Path, layout: ParquetLayout
    ) -> None:
        path = _written(
            tmp_path,
            layout,
            {
                "v.tts.yaml": _velocities("v", lambda i: 60 + i),
                "w.tts.yaml": _velocities("w", lambda i: 70 + i),
            },
        )
        before = _files(tmp_path)
        (note,) = [name for name in before if name.startswith("tables/Note")]
        opened = Package.from_file(path, parquet_layout=layout)

        with pytest.raises(ValueError) as refused:
            opened.write_bundle(_velocities("v", lambda i: float(60 + i)), "v.tts.yaml")

        assert str(refused.value) == (
            "The Note table cannot hold the column 'velocity' of the manifest "
            f"'v.tts.yaml' (double): '{note}' holds it as int64, and a column has "
            "one type in a table."
        )
        assert _files(tmp_path) == before


class TestCarriedTable:
    @pytest.mark.parametrize("layout", _LAYOUTS, ids=str)
    def test_a_carried_table_of_a_governed_type(
        self, tmp_path: Path, layout: ParquetLayout
    ) -> None:
        lone = tmp_path / "lone"
        lone.mkdir()
        pq.write_table(
            pa.table({"id": ["x1", "x2"], "velocity": [1, 2]}), lone / "extra.parquet"
        )
        v = _velocities("v", lambda i: i)
        v.resources.append(Resource("extra", "Note", ("v_t",), "extra.parquet"))
        v.to_file(lone / "v.yaml", events=True)
        package = Package(parquet_layout=layout)
        package.write_bundle(AlignmentBundle.from_file(lone / "v.yaml"), "v.tts.yaml")
        package.write_bundle(_velocities("w", lambda i: i), "w.tts.yaml")

        with pytest.raises(ValueError) as refused:
            package.to_file(tmp_path / "pk" / "package.yaml")

        if layout == "file":
            expected = (
                "duplicate_table in 'package.yaml': the package lists a second "
                "local table of the type Note"
            )
        else:
            expected = (
                "unregistered_id in 'tables/Note/extra.parquet', row 0: no event "
                "row of the type Note in the registry has the ID 'x1'"
            )
        assert expected in str(refused.value)


class TestLayoutValues:
    @pytest.mark.parametrize("value", [0, -1, math.inf, math.nan])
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
