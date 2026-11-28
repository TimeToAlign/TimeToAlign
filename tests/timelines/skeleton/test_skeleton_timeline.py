"""The skeleton timeline a table builds, and the way back to the table.

The test strategy is in this folder's README.
"""

from __future__ import annotations

import csv
import warnings
from fractions import Fraction
from pathlib import Path
from typing import Any

import pytest

from timetoalign.core.enums import FlowManifestation
from timetoalign.timelines import (
    ContinuousLogicalTimeline,
    Jump,
    SectionBreak,
    SegmentLine,
    SkeletonTable,
    Timeline,
    play,
)

HERE = Path(__file__).parent


def sample_rows() -> list[dict[str, str]]:
    with (HERE / "skeleton_sample.tsv").open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle, delimiter="\t"))


def pages_82_to_84() -> list[dict[str, str]]:
    rows = sample_rows()
    return rows[: next(i for i, row in enumerate(rows) if row["page"] == "89")]


def segments(timeline: Timeline) -> list[tuple[Fraction, Timeline]]:
    assert isinstance(timeline, SegmentLine)
    return [
        (Fraction(offset.value), child) for _, offset, child in timeline.iter_segments()
    ]


def runs(root: Timeline) -> list[str]:
    assert root.length is not None
    return [str(run) for run in play(root.flow_control, root.length).runs]


# region Pages 82 to 84


@pytest.fixture
def table() -> SkeletonTable:
    return SkeletonTable.from_rows(pages_82_to_84())


def test_the_skeleton_counts_pages_accolades_and_measures(table: SkeletonTable) -> None:
    root = table.create_timeline(id="ed", name="NBA V/4")

    pages = [page for _, page in segments(root)]
    accolades = [accolade for page in pages for _, accolade in segments(page)]
    measures = [measure for accolade in accolades for _, measure in segments(accolade)]
    assert (len(pages), len(accolades), len(measures)) == (3, 18, 96)
    assert root.unit.value == "ordinals"
    assert root.number_type.name == "fraction"
    assert root.length is not None and root.length.value == Fraction(3)
    assert (root.id, root.name) == ("ed", "NBA V/4")
    assert [page.id for page in pages] == ["ed_p82", "ed_p83", "ed_p84"]
    assert [page.name for page in pages] == ["p. 82", "p. 83", "p. 84"]
    assert all(type(measure) is ContinuousLogicalTimeline for measure in measures)


def test_a_measure_lies_at_its_address(table: SkeletonTable) -> None:
    root = table.create_timeline(id="ed")

    page_offset, page = segments(root)[1]
    accolade_offset, accolade = segments(page)[2]
    measure_offset, measure = segments(accolade)[2]
    assert (page.name, accolade.name, measure.name) == ("p. 83", "acc. 3", "m. 13")
    assert (accolade.id, measure.id) == ("ed_p83_a3", "ed_p83_a3_m3")
    assert page_offset + accolade_offset + measure_offset == Fraction(25, 18)
    assert Fraction(1) + Fraction(2, 6) + Fraction(2, 36) == Fraction(25, 18)
    assert measure.length is not None and measure.length.value == Fraction(1, 36)


def test_pieces_are_regions(table: SkeletonTable) -> None:
    root = table.create_timeline(id="ed")

    assert [
        (region.name, region.start.value, region.end.value)
        for region in root.iter_regions()
    ] == [("3", 0, 1), ("4", 1, 2), ("5", 2, 3)]


def test_repeat_signs_go_where_the_pieces_say(table: SkeletonTable) -> None:
    root = table.create_timeline(id="ed")
    registry = root.flow_control

    places = {
        jump.coordinate.value: [
            registry.place_of(destination, jump).value for destination in jump.targets
        ]
        for jump in registry.elements
        if isinstance(jump, Jump)
    }
    assert places == {
        Fraction(7, 18): [0],
        Fraction(1): [Fraction(7, 18)],
        Fraction(3, 2): [1],
        Fraction(2): [Fraction(3, 2)],
        Fraction(5, 2): [2],
        Fraction(3): [Fraction(5, 2)],
    }
    assert all(
        destination.manifestation is FlowManifestation.repeat_end
        for jump in registry.elements
        if isinstance(jump, Jump)
        for destination in jump.targets
    )
    assert [
        element.coordinate.value
        for element in registry.elements
        if isinstance(element, SectionBreak)
    ] == [1, 2]
    assert runs(root) == [
        "[0, 7/18) ordinals",
        "[0, 1) ordinals",
        "[7/18, 3/2) ordinals",
        "[1, 2) ordinals",
        "[3/2, 5/2) ordinals",
        "[2, 3) ordinals",
        "[5/2, 3) ordinals",
    ]


def test_the_way_back(table: SkeletonTable) -> None:
    root = table.create_timeline()

    back = SkeletonTable.from_timeline(root, table.create_measure_maps())

    assert back == table
    assert back.timeline_id == root.id == table.timeline_id
    assert SkeletonTable.from_timeline(root) != table  # no time signatures


# endregion

# region Other tables


def test_parts_are_segments_of_the_root() -> None:
    table = SkeletonTable.from_rows(
        [
            {"part": "1722", "page": "1"},
            {"page": "44"},
            {"part": "1725", "page": "45"},
            {"page": "132"},
            {"part": "Anhang", "page": "133"},
            {"page": "138"},
        ]
    )
    root = table.create_timeline(id="nba")

    parts = segments(root)
    assert [(offset, part.id, part.name) for offset, part in parts] == [
        (0, "nba_1", "1722"),
        (44, "nba_2", "1725"),
        (132, "nba_3", "Anhang"),
    ]
    assert [part.length.value for _, part in parts if part.length] == [44, 88, 6]
    assert [page.id for _, page in segments(parts[2][1])] == [
        f"nba_3_p{page}" for page in range(133, 139)
    ]
    assert SkeletonTable.from_timeline(root) == table


def test_roman_front_matter_comes_first() -> None:
    table = SkeletonTable.from_rows(
        [
            {"part": "Vorrede", "page": "I"},
            {"page": "XII"},
            {"part": "Choräle", "page": "1"},
            {"page": "3"},
        ]
    )
    root = table.create_timeline(id="b")

    (_, front), (chorales_offset, chorales) = segments(root)
    assert chorales_offset == 12
    assert [(offset, page.id) for offset, page in segments(front)][-1] == (
        11,
        "b_1_pXII",
    )
    assert segments(chorales)[0][1].id == "b_2_p1"
    assert SkeletonTable.from_timeline(root) == table


def test_an_inferred_page_says_so_in_its_meta() -> None:
    table = SkeletonTable.from_rows(
        [{"page": "124"}, {"page": "[125]"}, {"page": "126"}]
    )
    root = table.create_timeline(id="c")

    assert [(page.id, page.name, page.meta) for _, page in segments(root)] == [
        ("c_p124", "p. 124", {}),
        ("c_p125", "p. 125", {"page_number": "inferred"}),
        ("c_p126", "p. 126", {}),
    ]
    assert SkeletonTable.from_timeline(root) == table


def test_a_page_without_accolades_is_an_empty_segment_line() -> None:
    table = SkeletonTable.from_rows(
        [
            {"page": "1", "acc": "1", "piece": "A"},
            {"acc": "3", "piece": "B"},
            {"acc": "4"},
            {"page": "2", "acc": "0"},
            {"page": "3", "acc": "1", "piece": "C"},
            {"page": "4", "acc": "2"},
        ]
    )
    root = table.create_timeline(id="d")

    pages = segments(root)
    assert [
        (offset, page.length.value if page.length else None, len(segments(page)))
        for offset, page in pages
    ] == [(0, 1, 4), (1, 1, 0), (2, 1, 1), (3, 1, 2)]
    assert [offset for offset, _ in segments(pages[3][1])] == [0, Fraction(1, 2)]
    assert [
        (region.name, region.start.value, region.end.value)
        for region in root.iter_regions()
    ] == [("A", 0, Fraction(1, 2)), ("B", Fraction(1, 2), 2), ("C", 2, 4)]
    assert SkeletonTable.from_timeline(root) == table


FLOW: list[dict[str, Any]] = [
    {"page": "1", "acc": "1", "piece": "A", "mn": "1", "ts": "4/4"},
    {"mn": "3", "flow": "segno"},
    {"flow": "to-coda"},
    {"mn": "6", "flow": "DS-coda"},
    {"flow": "coda"},
    {"flow": "|]"},
    {"page": "2", "acc": "1", "piece": "B", "mn": "1", "ts": "3/4"},
    {"mn": "2", "flow": "fine, ||"},
    {"mn": "4", "flow": "DC-fine"},
]


def test_leaps_codas_and_fines_play_as_written() -> None:
    table = SkeletonTable.from_rows(FLOW)
    root = table.create_timeline(id="e")
    regions = {region.name: region.id for region in root.iter_regions()}
    elements = root.flow_control.elements

    looks = sorted(
        (
            element.coordinate.value,
            type(element).__name__,
            str(getattr(element, "manifestation", None)),
        )
        for element in elements
    )
    assert looks == [
        (Fraction(1, 4), "JumpTarget", "segno"),
        (Fraction(1, 2), "Jump", "None"),
        (Fraction(3, 4), "Jump", "None"),
        (Fraction(3, 4), "JumpTarget", "coda"),
        (Fraction(1), "Barline", "final_barline"),
        (Fraction(1), "SectionBreak", "None"),
        (Fraction(3, 2), "Barline", "double_barline"),
        (Fraction(3, 2), "Break", "fine"),
        (Fraction(2), "Jump", "None"),
    ]
    (capo,) = [e for e in elements if isinstance(e, Jump) and e.coordinate.value == 2]
    assert capo.targets[0].to_dict() == {
        "to": regions["B"],
        "repeat_count": 1,
        "reset": False,
        "manifestation": "da_capo_al_fine",
    }
    assert runs(root) == [
        "[0, 3/4) ordinals",
        "[1/4, 1/2) ordinals",
        "[3/4, 2) ordinals",
        "[1, 3/2) ordinals",
    ]
    assert SkeletonTable.from_timeline(root, table.create_measure_maps(id="e")) == table


def test_the_sample_comes_back() -> None:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", UserWarning)
        table = SkeletonTable.from_rows(sample_rows())
    root = table.create_timeline()

    assert root.length is not None and root.length.value == 18
    assert SkeletonTable.from_timeline(root, table.create_measure_maps()) == table


def test_the_skeleton_survives_its_manifest(table: SkeletonTable) -> None:
    root = table.create_timeline(id="ed")

    read = Timeline.from_dict(root.to_dict())

    assert read.to_dict() == root.to_dict()
    assert (
        SkeletonTable.from_timeline(read, table.create_measure_maps(id="ed")) == table
    )


def test_a_timeline_in_another_unit_is_no_skeleton() -> None:
    with pytest.raises(ValueError) as caught:
        SkeletonTable.from_timeline(ContinuousLogicalTimeline(length=4, uid="q"))

    assert str(caught.value) == "Timeline 'q' is in quarters, a skeleton in ordinals"


# endregion
