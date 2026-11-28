"""SkeletonTableLoader: skeleton tables read from CSV and TSV files.

The test strategy is in this folder's README, section "SkeletonTableLoader",
and in ``tests/timelines/skeleton/README.md``, whose files these tests read.
"""

from __future__ import annotations

import warnings
from fractions import Fraction
from pathlib import Path

import pytest

from timetoalign.loader.tabular import SkeletonTableLoader
from timetoalign.timelines import SegmentLine, SkeletonTable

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
    root = loader.create_timeline("anhalt", name="Anhaltisches Choralbuch")

    assert isinstance(root, SegmentLine)
    assert root.n_segments == 143
    assert root.length is not None and root.length.value == 143
    first = next(root.iter_regions())
    assert (first.name, first.start.value, first.end.value) == (
        "1. Ach bleib bei uns, Herr Jesu Christ.",
        0,
        Fraction(2, 3),
    )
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


def test_a_column_outside_the_table_is_refused() -> None:
    with pytest.raises(ValueError) as caught:
        SkeletonTableLoader().load(
            ANHALT, columns={"Title": "piece", "accolades": "acc"}
        )

    assert str(caught.value) == (
        "page_music.csv: the column 'anacrusis' is no column of a skeleton table; "
        "map it to one or drop it with columns={'anacrusis': None}. Available "
        "columns: ['part', 'page', 'acc', 'piece', 'mn', 'volta', 'ts', "
        "'act_dur', 'flow']"
    )


def test_a_tsv_file_reads_like_its_rows() -> None:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", UserWarning)
        loader = SkeletonTableLoader().load(SAMPLE)
        maps = loader.create_measure_maps()

    table = loader.create_table()
    assert table.level == "measure"
    assert list(maps) == ["3", "4", "5", "9", "16", "22"]
    assert maps["16"].total_actual_length == Fraction(88)


def test_a_byte_order_mark_and_another_separator(tmp_path: Path) -> None:
    path = tmp_path / "pages.txt"
    path.write_bytes("﻿page;acc;piece\n1;1;A\n;3;B\n".encode())

    table = SkeletonTableLoader().load(path, sep=";").create_table()

    assert [(row["page"], row["acc"], row["piece"]) for row in table.expand()] == [
        ("1", 1, "A"),
        ("1", 2, "A"),
        ("1", 3, "B"),
    ]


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
