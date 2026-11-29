"""SkeletonTableLoader: skeleton tables read from CSV and TSV files.

The test strategy is in this folder's README, section "SkeletonTableLoader",
and in ``tests/timelines/skeleton/README.md``, whose files these tests read.
"""

from __future__ import annotations

import csv
import warnings
from fractions import Fraction
from pathlib import Path

import pytest

from timetoalign.loader.tabular import SkeletonTableLoader
from timetoalign.timelines import SegmentLine, SkeletonLevel, SkeletonTable, Timeline

FILES = Path(__file__).parents[2] / "timelines" / "skeleton"
ANHALT = FILES / "page_music.csv"
SAMPLE = FILES / "skeleton_sample.tsv"
ANHALT_COLUMNS = {"Title": "piece", "accolades": "acc", "anacrusis": None}


@pytest.fixture
def anhalt() -> tuple[SkeletonTableLoader, list[str]]:
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        loader = SkeletonTableLoader().load(ANHALT, columns=ANHALT_COLUMNS)
    return loader, [str(warning.message) for warning in caught]


def test_the_anhalt_table_is_keyed_and_sorted(
    anhalt: tuple[SkeletonTableLoader, list[str]],
) -> None:
    loader, _ = anhalt
    table = loader.create_table()
    pieces = table.pieces

    assert table.level == "accolade"
    assert len(pieces) == 242
    assert pieces[:2] == (
        "1. Ach bleib bei uns, Herr Jesu Christ.",
        "2. Ach, Gott vom Himmel, sieh darein.",
    )
    for earlier, later in [
        ("110. Lasst uns Alle fröhlich sein.", "109b. Lasset uns den Herren preisen."),
        ("154. ", "153b. "),
        ("192b. ", "192a. "),
    ]:
        first = next(i for i, piece in enumerate(pieces) if piece.startswith(earlier))
        second = next(i for i, piece in enumerate(pieces) if piece.startswith(later))
        assert second == first + 1
    starts = {}
    for row in table.expand():
        starts.setdefault(row["piece"], (row["page"], row["acc"]))
    assert starts["110. Lasst uns Alle fröhlich sein."] == ("66", 4)
    assert starts["109b. Lasset uns den Herren preisen."] == ("67", 1)


def test_the_anhalt_pages_and_their_gaps(
    anhalt: tuple[SkeletonTableLoader, list[str]],
) -> None:
    loader, messages = anhalt
    rows = loader.create_table().expand()

    assert [row["page"] for row in rows][0] == "1"
    assert list(dict.fromkeys(row["page"] for row in rows)) == [
        str(page) for page in range(1, 144)
    ]
    implied = {
        125: (124, 126),
        129: (128, 131),
        130: (128, 131),
        135: (134, 136),
        139: (138, 140),
        141: (140, 143),
        142: (140, 143),
    }
    assert messages == [
        f"Page {page} is not written: it lies between pages {before} and {after}, "
        "and is expanded as a page without accolades"
        for page, (before, after) in implied.items()
    ]
    assert [row["acc"] for row in rows if int(row["page"]) in implied] == [0] * 7
    assert [(row["acc"], row["piece"][:2]) for row in rows if row["page"] == "1"] == [
        (1, "1."),
        (2, "1."),
        (3, "2."),
    ]


def test_the_anhalt_skeleton(anhalt: tuple[SkeletonTableLoader, list[str]]) -> None:
    loader, _ = anhalt
    root = loader.create_timeline(name="Anhaltisches Choralbuch")

    assert isinstance(root, SegmentLine)
    assert (root.id, root.name) == (
        loader.create_table().timeline_id,
        "Anhaltisches Choralbuch",
    )
    assert root.n_segments == 143
    assert root.length is not None and root.length.value == 143
    first = next(root.iter_regions())
    assert (first.name, first.start.value, first.end.value) == (
        "1. Ach bleib bei uns, Herr Jesu Christ.",
        0,
        Fraction(2, 3),
    )
    assert root.meta == {"skeleton": ["page", "accolade"]}
    pages = [page for _, _, page in root.iter_segments()]
    assert [page.name for page in pages] == [str(page) for page in range(1, 144)]
    assert isinstance(pages[0], SegmentLine)
    assert [accolade.name for _, _, accolade in pages[0].iter_segments()] == [
        "1",
        "2",
        "3",
    ]
    assert SkeletonTable.from_timeline(root) == loader.create_table()


def test_a_title_keeps_its_backslashes(
    anhalt: tuple[SkeletonTableLoader, list[str]],
) -> None:
    loader, _ = anhalt
    (title,) = [
        piece for piece in loader.create_table().pieces if piece.startswith("74.")
    ]

    assert (
        title == "74. Herr Jesu Christ, mein's Lebens Licht.\\n\\      O Jesu Christ,"
    )


def test_the_anhalt_table_compresses(
    anhalt: tuple[SkeletonTableLoader, list[str]],
) -> None:
    loader, _ = anhalt
    table = loader.create_table()
    rows = table.to_rows()

    assert rows[:4] == [
        {"page": "1", "acc": 1, "piece": "1. Ach bleib bei uns, Herr Jesu Christ."},
        {"acc": 3, "piece": "2. Ach, Gott vom Himmel, sieh darein."},
        {
            "page": "2",
            "acc": 1,
            "piece": "3. Ach Gott, erhör mein Seufzen und Wehklagen.",
        },
        {"acc": 3, "piece": "4. Ach, Gott und Herr."},
    ]
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        again = SkeletonTable.from_rows(rows)
    assert again == table
    assert again.to_rows() == rows


def test_a_column_outside_the_table_goes_into_the_accolades_meta(
    anhalt: tuple[SkeletonTableLoader, list[str]],
) -> None:
    dropped, _ = anhalt
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", UserWarning)
        kept = SkeletonTableLoader().load(
            ANHALT, columns={"Title": "piece", "accolades": "acc"}, timeline_id="book"
        )
    table = kept.create_table()
    rows = table.expand()

    assert [
        (row["page"], row["acc"], row["anacrusis"])
        for row in rows
        if row["page"] in ("1", "3")
    ] == [
        ("1", 1, "1"),
        ("1", 2, None),
        ("1", 3, "1"),
        ("3", 1, "0"),
        ("3", 2, None),
        ("3", 3, "0"),
    ]
    values = [row["anacrusis"] for row in rows if row["anacrusis"] is not None]
    assert (values.count("1"), values.count("0"), len(values)) == (141, 101, 242)
    assert [
        {key: value for key, value in row.items() if key != "anacrusis"} for row in rows
    ] == dropped.create_table().expand()
    page = next(table.create_timeline().iter_segments())[2]
    assert [accolade.meta for _, _, accolade in page.iter_segments()] == [
        {"anacrusis": "1"},
        {},
        {"anacrusis": "1"},
    ]


def test_a_tsv_file_reads_like_its_rows() -> None:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", UserWarning)
        loader = SkeletonTableLoader().load(SAMPLE)
        maps = loader.create_measure_maps()

    table = loader.create_table()
    assert table.level == "measure"
    assert list(maps) == ["3", "4", "5", "9", "16", "22"]
    assert maps["16"].total_actual_length == Fraction(88)
    assert maps["16"].measures[0].id == f"{table.timeline_id}_p94_a1_m1"


def test_a_row_longer_than_the_header_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "b.csv"
    path.write_text("page,acc,piece\n1,1,A\n\n1,3,B,EXTRA\n", encoding="utf-8")

    with pytest.raises(ValueError) as caught:
        SkeletonTableLoader().load(path)

    assert str(caught.value) == (
        "b.csv: row 2 (line 4) has 4 cells, but the header names 3 columns"
    )


def test_a_shorter_row_reads_its_missing_cells_as_blank(tmp_path: Path) -> None:
    path = tmp_path / "b.csv"
    path.write_text("page,acc,piece\n1,1,A\n,3\n", encoding="utf-8")

    table = SkeletonTableLoader().load(path).create_table()

    assert [(row["acc"], row["piece"]) for row in table.expand()] == [
        (1, "A"),
        (2, "A"),
        (3, "A"),
    ]


def test_the_loader_warns_at_its_caller() -> None:
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        SkeletonTableLoader().load(ANHALT, columns=ANHALT_COLUMNS)

    assert len(caught) == 7
    assert {warning.filename for warning in caught} == {__file__}


def test_a_byte_order_mark_and_another_separator(tmp_path: Path) -> None:
    path = tmp_path / "pages.txt"
    path.write_bytes("﻿page;acc;piece\n1;1;A\n;3;B\n".encode())

    table = SkeletonTableLoader().load(path, sep=";").create_table()

    assert [(row["page"], row["acc"], row["piece"]) for row in table.expand()] == [
        ("1", 1, "A"),
        ("1", 2, "A"),
        ("1", 3, "B"),
    ]


def test_compressed_rows_written_to_a_file_read_back(tmp_path: Path) -> None:
    table = SkeletonTable.from_rows(
        [
            {"page": "1", "acc": "1", "piece": "A", "mn": "1", "ts": "4/4"},
            {"acc": "2", "mn": "3"},
            {"mn": "4"},
        ]
    )
    rows = table.to_rows()
    path = tmp_path / "t.tsv"
    with path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(
            file, fieldnames=SkeletonTable.columns_of(), delimiter="\t"
        )
        writer.writeheader()
        writer.writerows(rows)

    back = SkeletonTableLoader().load(path).create_table()

    assert rows[-1] == {"mn": 4}
    assert back == table
    assert [row["mn"] for row in back.expand()] == [1, 2, 3, 4]


PAGE_LINE = (
    SkeletonLevel("page", "page", "numbered", "p. ", "p"),
    SkeletonLevel("line", "line", "counted", "l. ", "l"),
)


def test_a_table_of_declared_levels(tmp_path: Path) -> None:
    path = tmp_path / "x.tsv"
    path.write_text("page\tline\n1\t1\n\t3\n2\t0\n3\t2\n", encoding="utf-8")

    table = SkeletonTableLoader().load(path, levels=PAGE_LINE).create_table()

    assert table == SkeletonTable.from_rows(
        [
            {"page": "1", "line": "1"},
            {"line": "3"},
            {"page": "2", "line": "0"},
            {"page": "3", "line": "2"},
        ],
        levels=PAGE_LINE,
    )
    assert [(row["page"], row["line"]) for row in table.expand()] == [
        ("1", 1),
        ("1", 2),
        ("1", 3),
        ("2", 0),
        ("3", 1),
        ("3", 2),
    ]


def test_a_column_outside_the_declared_levels_is_an_extra_column(
    tmp_path: Path,
) -> None:
    path = tmp_path / "x.tsv"
    path.write_text("page\tacc\n1\t1\n", encoding="utf-8")

    loader = SkeletonTableLoader().load(path, levels=PAGE_LINE, timeline_id="x")

    assert loader.create_table().expand() == [
        {"page": "1", "page_inferred": False, "line": None, "piece": None, "acc": "1"}
    ]
    page = next(loader.create_timeline().iter_segments())[2]
    assert page.meta == {"acc": "1"}


def test_the_loader_passes_the_levels_of_extra_columns(tmp_path: Path) -> None:
    path = tmp_path / "henle.tsv"
    path.write_text(
        "pdf_page\tpage\tacc\tmn\tts\n1\t227\t1\t1\t3/4\n\t\t2\t3\t\n2\t228\t1\t5\t\n",
        encoding="utf-8",
    )
    rows = [
        {"pdf_page": "1", "page": "227", "acc": "1", "mn": "1", "ts": "3/4"},
        {"pdf_page": "", "page": "", "acc": "2", "mn": "3", "ts": ""},
        {"pdf_page": "2", "page": "228", "acc": "1", "mn": "5", "ts": ""},
    ]

    table = (
        SkeletonTableLoader()
        .load(path, meta_levels={"pdf_page": "page"}, timeline_id="h")
        .create_table()
    )

    assert [row["pdf_page"] for row in table.expand()] == ["1", "1", "1", "1", "2"]
    assert table == SkeletonTable.from_rows(
        rows, meta_levels={"pdf_page": "page"}, timeline_id="h"
    )


def test_a_reserved_column_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "x.tsv"
    path.write_text("page\tnominal\n1\t3\n", encoding="utf-8")

    with pytest.raises(ValueError) as caught:
        SkeletonTableLoader().load(path)

    assert str(caught.value) == (
        "Skeleton table row 1: the column 'nominal' is no column of the table's "
        "levels, and is reserved: mn, label, volta, ts, nominal, act_dur and flow are "
        "the measure's keys of a full row"
    )


@pytest.mark.filterwarnings("ignore:Page .* is not written")
def test_one_file_per_loader() -> None:
    loader = SkeletonTableLoader().load(ANHALT, columns=ANHALT_COLUMNS)

    with pytest.raises(ValueError) as caught:
        loader.load(SAMPLE)

    assert str(caught.value).startswith(
        "SkeletonTableLoader reads one source and already holds"
    )


@pytest.mark.filterwarnings("ignore:Page .* is not written")
def test_the_loader_mints_from_its_source() -> None:
    first = SkeletonTableLoader().load(ANHALT, columns=ANHALT_COLUMNS)
    second = SkeletonTableLoader().load(ANHALT, columns=ANHALT_COLUMNS)

    assert first.create_table().timeline_id == second.create_table().timeline_id
    assert first.create_table().timeline_id.startswith("clt_")
    with pytest.raises(ValueError) as caught:
        first.create_timeline("anhalt")
    assert str(caught.value) == (
        "SkeletonTableLoader.create_timeline() takes no uid: the root's ID is the "
        f"table's timeline_id, {first.create_table().timeline_id!r}; give the ID "
        "to load(..., timeline_id=...)"
    )


BOOK = (
    "page\tacc\tpiece\tmn\tts\tflow\n"
    "1\t1\tChorale\t1\t2/4\t\n"
    "\t\t\t4\t\t:|\n"
    "\t2\tHymn\t1\t3/4\t\n"
    "2\t1\t\t3\t\t\n"
)


def timeline_ids(timeline: Timeline) -> list[str]:
    ids = [timeline.id]
    if isinstance(timeline, SegmentLine):
        for _, _, child in timeline.iter_segments():
            ids += timeline_ids(child)
    return ids


@pytest.fixture
def book_files(tmp_path: Path) -> tuple[Path, Path]:
    first, respelled = tmp_path / "book.tsv", tmp_path / "book_respelled.tsv"
    first.write_text(BOOK, encoding="utf-8")
    respelled.write_text(BOOK.replace("Chorale", "Choral"), encoding="utf-8")
    return first, respelled


def test_a_minted_root_id_follows_the_content(book_files: tuple[Path, Path]) -> None:
    first, respelled = (
        SkeletonTableLoader().load(path).create_table().timeline_id
        for path in book_files
    )

    assert first.startswith("clt_") and respelled.startswith("clt_")
    assert first != respelled


def test_a_given_root_id_survives_a_respelled_title(
    book_files: tuple[Path, Path],
) -> None:
    built = []
    for path in book_files:
        loader = SkeletonTableLoader().load(path, timeline_id="book")
        table = loader.create_table()
        root = loader.create_timeline()
        assert table.timeline_id == root.id == "book"
        assert [page.id for _, _, page in root.iter_segments()] == [
            "book_p1",
            "book_p2",
        ]
        built.append(root)
    first, respelled = built

    assert timeline_ids(first) == [
        "book",
        "book_p1",
        "book_p1_a1",
        "book_p1_a1_m1",
        "book_p1_a1_m2",
        "book_p1_a1_m3",
        "book_p1_a1_m4",
        "book_p1_a2",
        "book_p1_a2_m1",
        "book_p1_a2_m2",
        "book_p2",
        "book_p2_a1",
        "book_p2_a1_m1",
    ]
    assert set(timeline_ids(respelled)) == set(timeline_ids(first))
    assert [region.name for region in first.iter_regions()] == ["Chorale", "Hymn"]
    assert [region.name for region in respelled.iter_regions()] == ["Choral", "Hymn"]
    regions = [region.id for region in first.iter_regions()]
    assert len(set(regions)) == 2
    assert [region.id for region in respelled.iter_regions()] == regions
    elements = {element.id for element in first.flow_control.elements}
    assert sorted(element.rsplit("_", 1)[0] for element in elements) == [
        "jump",
        "section_break",
    ]
    assert {element.id for element in respelled.flow_control.elements} == elements


def test_create_timeline_points_a_uid_to_load(book_files: tuple[Path, Path]) -> None:
    loader = SkeletonTableLoader().load(book_files[0], timeline_id="book")

    with pytest.raises(ValueError) as caught:
        loader.create_timeline(uid="other")

    assert str(caught.value) == (
        "SkeletonTableLoader.create_timeline() takes no uid: the root's ID is the "
        "table's timeline_id, 'book'; give the ID to load(..., timeline_id=...)"
    )
