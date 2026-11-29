"""Extra columns of a skeleton table: carried into the items' meta.

The test strategy is in this folder's README, section 10.
"""

from __future__ import annotations

from typing import Any

import pytest

from timetoalign.timelines import SkeletonTable
from timetoalign.timelines.base import Timeline
from timetoalign.timelines.structure import MeasureMap

from .test_skeleton_table import accolade_lines

ROWS: list[dict[str, Any]] = [
    {"pdf_page": "1", "page": "227", "acc": "1", "piece": "I", "mn": "1", "ts": "3/4"},
    {"mn": "2", "note": "fermata"},
    {"acc": "2", "mn": "4"},
    {"pdf_page": "2", "page": "228", "acc": "1", "mn": "6"},
    {"pdf_page": "3", "page": "229", "acc": "0"},
    {"pdf_page": "4", "page": "230", "acc": "1", "mn": "8"},
]
PAGES = {"pdf_page": "page"}
LINES = {
    ("227", 1): "1 2 3",
    ("227", 2): "4 5",
    ("228", 1): "6 7",
    ("229", 0): "",
    ("230", 1): "8",
}


def cells(table: SkeletonTable, column: str) -> list[tuple[Any, Any, Any]]:
    return [(row["page"], row["label"], row[column]) for row in table.expand()]


def metas(root: Timeline) -> dict[str, dict[str, Any]]:
    """The meta of every timeline below the root that has one."""
    found: dict[str, dict[str, Any]] = {}

    def visit(node: Timeline) -> None:
        if node.meta:
            found[node.id] = dict(node.meta)
        for _, _, child in getattr(node, "iter_segments", lambda: [])():
            visit(child)

    for _, _, child in root.iter_segments():
        visit(child)
    return found


def survives_its_manifest(table: SkeletonTable) -> SkeletonTable:
    root = table.create_timeline()
    read = Timeline.from_dict(root.to_dict())
    maps = [
        MeasureMap.from_dict(each.to_dict())
        for each in table.create_measure_maps().values()
    ]
    return SkeletonTable.from_timeline(read, maps)


@pytest.fixture
def by_page() -> SkeletonTable:
    return SkeletonTable.from_rows(ROWS, meta_levels=PAGES, timeline_id="ed")


@pytest.fixture
def by_row() -> SkeletonTable:
    return SkeletonTable.from_rows(ROWS, timeline_id="ed")


# region Of a level


def test_a_column_of_a_level_lies_on_every_row_of_its_items(
    by_page: SkeletonTable,
) -> None:
    assert accolade_lines(by_page) == LINES
    assert by_page.meta_levels == {"pdf_page": "page"}
    assert cells(by_page, "pdf_page") == [
        ("227", "1", "1"),
        ("227", "2", "1"),
        ("227", "3", "1"),
        ("227", "4", "1"),
        ("227", "5", "1"),
        ("228", "6", "2"),
        ("228", "7", "2"),
        ("229", None, "3"),
        ("230", "8", "4"),
    ]
    assert [label for _, label, note in cells(by_page, "note") if note is not None] == [
        "2"
    ]
    assert [row["note"] for row in by_page.expand()].count(None) == 8


def test_a_column_of_a_level_is_written_on_its_items_first_rows(
    by_page: SkeletonTable,
) -> None:
    rows = by_page.to_rows()

    assert rows == [
        {"page": "227", "acc": 1, "piece": "I", "mn": 1, "ts": "3/4", "pdf_page": "1"},
        {"note": "fermata"},
        {"acc": 2, "mn": 4},
        {"page": "228", "acc": 1, "mn": 6, "pdf_page": "2"},
        {"page": "229", "acc": 0, "pdf_page": "3"},
        {"page": "230", "acc": 1, "mn": 8, "pdf_page": "4"},
    ]
    assert SkeletonTable.from_rows(rows, meta_levels=PAGES, timeline_id="ed") == by_page


def test_a_column_of_a_level_is_the_meta_of_its_items(by_page: SkeletonTable) -> None:
    assert metas(by_page.create_timeline()) == {
        "ed_p227": {"pdf_page": "1"},
        "ed_p227_a1_m2": {"note": "fermata"},
        "ed_p228": {"pdf_page": "2"},
        "ed_p229": {"pdf_page": "3"},
        "ed_p230": {"pdf_page": "4"},
    }
    read = survives_its_manifest(by_page)
    assert read == by_page
    assert read.meta_levels == {"pdf_page": "page"}


# endregion

# region Of the row's item


def test_a_column_states_the_item_its_row_stands_for(by_row: SkeletonTable) -> None:
    assert by_row.meta_levels == {}
    assert cells(by_row, "pdf_page") == [
        ("227", "1", "1"),
        ("227", "2", None),
        ("227", "3", None),
        ("227", "4", None),
        ("227", "5", None),
        ("228", "6", "2"),
        ("228", "7", None),
        ("229", None, "3"),
        ("230", "8", "4"),
    ]
    assert metas(by_row.create_timeline()) == {
        "ed_p227_a1_m1": {"pdf_page": "1"},
        "ed_p227_a1_m2": {"note": "fermata"},
        "ed_p228_a1_m1": {"pdf_page": "2"},
        "ed_p229": {"pdf_page": "3"},
        "ed_p230_a1_m1": {"pdf_page": "4"},
    }
    assert SkeletonTable.from_rows(by_row.to_rows(), timeline_id="ed") == by_row
    assert survives_its_manifest(by_row) == by_row


def test_the_finest_level_states_the_row_item(by_row: SkeletonTable) -> None:
    assert (
        SkeletonTable.from_rows(ROWS, meta_levels={"note": "measure"}, timeline_id="ed")
        == by_row
    )


# endregion

# region Refusals


@pytest.mark.parametrize(
    ("rows", "meta_levels", "message"),
    [
        (
            [{"page": "1", "label": "3"}],
            None,
            "Skeleton table row 1: the column 'label' is no column of the table's "
            "levels, and is reserved: mn, label, volta, ts, nominal, act_dur and flow "
            "are the measure's keys of a full row",
        ),
        (
            [*ROWS[:2], {"acc": "2", "mn": "4", "pdf_page": "9"}, *ROWS[3:]],
            PAGES,
            "Skeleton table row 3, column pdf_page: page 227 states '1' already; a "
            "page states one pdf_page",
        ),
        (
            ROWS,
            {"pdf_page": "accolade"},
            "Skeleton table row 5, column pdf_page: the row lies on no accolade, whose "
            "meta the column states",
        ),
        (
            ROWS,
            {"page": "page"},
            "Skeleton table meta_levels: 'page' is a column of the table's levels, not "
            "an extra column",
        ),
        (
            ROWS,
            {"pdf_page": "volume"},
            "Skeleton table meta_levels: the column 'pdf_page' names the level "
            "'volume', which the levels do not declare: ['part', 'page', 'accolade', "
            "'measure']",
        ),
        (
            [{"page": "1", "pdf_page": ["1"]}],
            None,
            "Skeleton table row 1, column pdf_page: ['1'] is not a string or a number",
        ),
    ],
)
def test_malformed_extra_columns_are_refused(
    rows: list[dict[str, Any]], meta_levels: dict[str, str] | None, message: str
) -> None:
    with pytest.raises(ValueError) as caught:
        SkeletonTable.from_rows(rows, meta_levels=meta_levels)

    assert str(caught.value) == message


# endregion
