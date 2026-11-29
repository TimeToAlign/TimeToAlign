"""Endings numbered as an edition prints them.

The test strategy is in this folder's README, section 9.
"""

from __future__ import annotations

from typing import Any

import pytest

from timetoalign.maps import QuartersToFloatingMeasures
from timetoalign.timelines import SkeletonTable
from timetoalign.timelines.base import Timeline
from timetoalign.timelines.structure import MeasureMap

from .test_skeleton_table import accolade_lines

FIRST_ENDING_BELOW = [
    {"page": "230", "acc": "1", "piece": "I", "mn": "117", "ts": "2/2"},
    {"mn": "119"},
    {"mn": "118", "volta": "1"},
    {"volta": "1"},
    {"page": "231", "acc": "1", "mn": "120", "volta": "1"},
    {"volta": "1"},
    {"volta": "1"},
    {"volta": "1"},
    {"mn": "120", "volta": "2"},
    {"volta": "2"},
    {"volta": "2"},
    {"volta": "2"},
    {"mn": "124"},
]


@pytest.fixture
def table() -> SkeletonTable:
    return SkeletonTable.from_rows(FIRST_ENDING_BELOW, timeline_id="ed")


def test_a_first_ending_keeps_the_numbers_it_prints(table: SkeletonTable) -> None:
    assert accolade_lines(table) == {
        ("230", 1): "117 118 119 118a 119a",
        ("231", 1): "120a 121a 122a 123a{:|} 120b 121b 122b 123b 124",
    }


def test_a_first_ending_below_is_written_back_unchanged(table: SkeletonTable) -> None:
    rows = table.to_rows()

    assert rows == [
        {"page": "230", "acc": 1, "piece": "I", "mn": 117, "ts": "2/2"},
        {"mn": 119},
        {"mn": 118, "volta": 1},
        {"volta": 1},
        {"page": "231", "acc": 1, "mn": 120, "volta": 1},
        {"volta": 1},
        {"volta": 1},
        {"volta": 1},
        {"mn": 120, "volta": 2},
        {"volta": 2},
        {"volta": 2},
        {"volta": 2},
        {"mn": 124},
    ]
    assert SkeletonTable.from_rows(rows, timeline_id="ed") == table


def test_the_measure_map_counts_through_the_endings(table: SkeletonTable) -> None:
    measure_map = table.create_measure_maps()["I"]
    rows = measure_map.to_rows()

    assert [(row["count"], row["number"], row["name"]) for row in rows] == [
        (1, 117, "117"),
        (2, 118, "118"),
        (3, 119, "119"),
        (4, 118, "118a"),
        (5, 119, "119a"),
        (6, 120, "120a"),
        (7, 121, "121a"),
        (8, 122, "122a"),
        (9, 123, "123a"),
        (10, 120, "120b"),
        (11, 121, "121b"),
        (12, 122, "122b"),
        (13, 123, "123b"),
        (14, 124, "124"),
    ]
    assert rows[2]["next"] == ["ed_p230_a1_m4", "ed_p231_a1_m5"]
    assert rows[8]["next"] == ["ed_p230_a1_m1"]
    floating = QuartersToFloatingMeasures.from_measure_map(measure_map)
    assert [floating(quarter) for quarter in (12, 14, 36, 52)] == [4.0, 4.5, 10.0, 14.0]


def test_a_skeleton_with_a_first_ending_below_survives_its_manifest(
    table: SkeletonTable,
) -> None:
    root = table.create_timeline()
    page = next(root.iter_segments())[2]
    accolade = next(page.iter_segments())[2]
    maps = table.create_measure_maps()

    read = Timeline.from_dict(root.to_dict())
    read_maps = [MeasureMap.from_dict(each.to_dict()) for each in maps.values()]

    assert [measure.name for _, _, measure in accolade.iter_segments()] == [
        "117",
        "118",
        "119",
        "118a",
        "119a",
    ]
    assert SkeletonTable.from_timeline(read, read_maps) == table


def test_a_later_ending_implies_no_measures() -> None:
    rows: list[dict[str, Any]] = [
        {"page": "1", "acc": 1, "piece": "A", "mn": 1, "ts": "4/4"},
        {"mn": 3, "volta": 1},
        {"mn": 9, "volta": 2},
        {"mn": 10},
    ]
    table = SkeletonTable.from_rows(rows, timeline_id="ed")

    assert accolade_lines(table) == {("1", 1): "1 2 3a{:|} 9b 10"}
    assert table.to_rows() == rows
    assert [
        (row["count"], row["number"])
        for row in table.create_measure_maps()["A"].to_rows()
    ] == [(1, 1), (2, 2), (3, 3), (4, 9), (5, 10)]


def test_a_measure_after_an_ending_keeps_the_reading_order() -> None:
    with pytest.raises(ValueError) as caught:
        SkeletonTable.from_rows(
            [
                {"page": "1", "acc": "1", "piece": "x", "mn": "16", "volta": "1"},
                {"mn": "16"},
            ]
        )

    assert str(caught.value) == (
        "Skeleton table row 2 is out of reading order: measure 16 follows measure "
        "16 in ending 1. A table not in reading order writes page and acc on every "
        "row and is then sorted"
    )
