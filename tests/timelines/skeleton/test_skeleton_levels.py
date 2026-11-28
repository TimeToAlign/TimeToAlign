"""Skeleton tables of declared levels: lines, columns, volumes, systems, measures.

The test strategy is in this folder's README, section 7.
"""

from __future__ import annotations

import warnings
from fractions import Fraction
from typing import Any

import pytest

from timetoalign.core import NumberType, TimeUnit
from timetoalign.core.ids import reset_content_minters
from timetoalign.timelines import (
    DEFAULT_LEVELS,
    ContinuousLogicalTimeline,
    SegmentLine,
    SkeletonLevel,
    SkeletonTable,
    Timeline,
)
from timetoalign.timelines.skeleton import COLUMNS

PAGE = SkeletonLevel("page", "page", "numbered", "p. ", "p")
LINE = SkeletonLevel("line", "line", "counted", "l. ", "l")
PAGE_LINE = (PAGE, LINE)

VOLUME = SkeletonLevel("volume", "volume", "named", None, "v")
FOLIO = SkeletonLevel("page", "page", "numbered", "S. ", "p")
SYSTEM = SkeletonLevel("system", "system", "counted", "sys. ", "s")
TAKT = SkeletonLevel("measure", "mn", "measure", "T. ", "t")
FOUR = (VOLUME, FOLIO, SYSTEM, TAKT)


def segments(timeline: Timeline) -> list[tuple[Fraction, Timeline]]:
    assert isinstance(timeline, SegmentLine)
    return [
        (Fraction(offset.value), child) for _, offset, child in timeline.iter_segments()
    ]


def tree(timeline: Timeline, start: Fraction = Fraction(0)) -> list[tuple[Any, ...]]:
    """Every item below *timeline*: (ID, name, start on the root, length, is a line)."""
    found = []
    for offset, child in segments(timeline):
        length = child.length
        assert length is not None
        found.append(
            (
                child.id,
                child.name,
                start + offset,
                Fraction(length.value),
                isinstance(child, SegmentLine),
            )
        )
        if isinstance(child, SegmentLine):
            found.extend(tree(child, start + offset))
    return found


def test_the_default_levels_are_the_default_columns() -> None:
    assert (
        SkeletonTable.columns_of()
        == COLUMNS
        == SkeletonTable.columns_of(DEFAULT_LEVELS)
    )
    assert COLUMNS == (
        "part",
        "page",
        "acc",
        "piece",
        "mn",
        "volta",
        "ts",
        "act_dur",
        "flow",
    )
    assert [level.plural for level in DEFAULT_LEVELS] == [
        "parts",
        "pages",
        "accolades",
        "measures",
    ]


# region page > line

LINES = [
    {"page": "1", "line": "1"},
    {"line": "3"},
    {"page": "2", "line": "0"},
    {"page": "3", "line": "2"},
]


def test_lines_expand_per_page() -> None:
    table = SkeletonTable.from_rows(LINES, levels=PAGE_LINE, timeline_id="r")

    assert SkeletonTable.columns_of(PAGE_LINE) == ("page", "line", "piece")
    assert (table.level, table.levels) == ("line", PAGE_LINE)
    assert table.expand() == [
        {"page": page, "page_inferred": False, "line": line, "piece": None}
        for page, line in [("1", 1), ("1", 2), ("1", 3), ("2", 0), ("3", 1), ("3", 2)]
    ]
    assert table.to_rows() == [
        {"page": "1", "line": 1},
        {"line": 3},
        {"page": "2", "line": 0},
        {"page": "3", "line": 1},
        {"line": 2},
    ]


def test_lines_build_their_skeleton() -> None:
    table = SkeletonTable.from_rows(LINES, levels=PAGE_LINE, timeline_id="r")
    root = table.create_timeline()

    assert root.length is not None and root.length.value == 3
    third = Fraction(1, 3)
    assert tree(root) == [
        ("r_p1", "p. 1", 0, 1, True),
        ("r_p1_l1", "l. 1", 0, third, False),
        ("r_p1_l2", "l. 2", third, third, False),
        ("r_p1_l3", "l. 3", 2 * third, third, False),
        ("r_p2", "p. 2", 1, 1, False),
        ("r_p3", "p. 3", 2, 1, True),
        ("r_p3_l1", "l. 1", 2, Fraction(1, 2), False),
        ("r_p3_l2", "l. 2", Fraction(5, 2), Fraction(1, 2), False),
    ]
    assert type(segments(root)[1][1]) is ContinuousLogicalTimeline
    assert root.meta == {"skeleton": ["page", "line"]}
    assert SkeletonTable.from_timeline(root, levels=PAGE_LINE) == table


def test_an_implied_page_names_the_level_below() -> None:
    with pytest.warns(UserWarning) as caught:
        table = SkeletonTable.from_rows(
            [{"page": "1", "line": "1"}, {"page": "3", "line": "1"}], levels=PAGE_LINE
        )

    assert [str(warning.message) for warning in caught] == [
        "Page 2 is not written: it lies between pages 1 and 3, and is expanded as a "
        "page without lines"
    ]
    assert [(row["page"], row["line"]) for row in table.expand()] == [
        ("1", 1),
        ("2", 0),
        ("3", 1),
    ]


# endregion

# region volume > page > system > measure

VOLUMES = [
    {
        "volume": "I",
        "page": "ii",
        "system": "1",
        "piece": "Prelude",
        "mn": "1",
        "ts": "2/4",
    },
    {"mn": "3"},
    {
        "volume": "II",
        "page": "1",
        "system": "1",
        "piece": "Air",
        "mn": "1",
        "ts": "3/4",
    },
    {"mn": "4", "volta": "1"},
    {"volta": "2"},
    {"page": "2", "system": "0"},
    {"page": "[3]", "system": "2", "mn": "5", "act_dur": "2"},
    {"system": "3", "mn": "5", "act_dur": "1"},
    {"mn": "6", "flow": "|]"},
]


def full(
    volume: str,
    page: str,
    inferred: bool,
    system: int,
    piece: str,
    measure: tuple[Any, ...] | None,
) -> dict[str, Any]:
    """A full row; *measure* is (mn, label, volta, ts, act_dur, flow)."""
    row: dict[str, Any] = {
        "volume": volume,
        "page": page,
        "page_inferred": inferred,
        "system": system,
        "piece": piece,
    }
    if measure is None:
        row.update(
            mn=None,
            label=None,
            volta=None,
            ts=None,
            nominal=None,
            act_dur=None,
            flow=(),
        )
        return row
    mn, label, volta, ts, act_dur, flow = measure
    nominal = {"2/4": Fraction(2), "3/4": Fraction(3)}[ts]
    row.update(
        mn=mn,
        label=label,
        volta=volta,
        ts=ts,
        nominal=nominal,
        act_dur=nominal if act_dur is None else Fraction(act_dur),
        flow=flow,
    )
    return row


VOLUMES_FULL = [
    *[
        full("I", "ii", False, 1, "Prelude", (n, str(n), None, "2/4", None, ()))
        for n in (1, 2, 3)
    ],
    *[
        full("II", "1", False, 1, "Air", (n, str(n), None, "3/4", None, ()))
        for n in (1, 2, 3)
    ],
    full("II", "1", False, 1, "Air", (4, "4a", 1, "3/4", None, (":|",))),
    full("II", "1", False, 1, "Air", (4, "4b", 2, "3/4", None, ())),
    full("II", "2", False, 0, "Air", None),
    full("II", "3", True, 1, "Air", None),
    full("II", "3", True, 2, "Air", (5, "5.1", None, "3/4", 2, ())),
    full("II", "3", True, 3, "Air", (5, "5.2", None, "3/4", 1, ())),
    full("II", "3", True, 3, "Air", (6, "6", None, "3/4", None, ("|]",))),
]


@pytest.fixture
def volumes() -> SkeletonTable:
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        return SkeletonTable.from_rows(VOLUMES, levels=FOUR, timeline_id="r")


def test_four_levels_expand(volumes: SkeletonTable) -> None:
    assert SkeletonTable.columns_of(FOUR) == (
        "volume",
        "page",
        "system",
        "piece",
        "mn",
        "volta",
        "ts",
        "act_dur",
        "flow",
    )
    assert (volumes.level, volumes.levels) == ("measure", FOUR)
    assert volumes.pieces == ("Prelude", "Air")
    assert volumes.expand() == VOLUMES_FULL


def test_four_levels_compress(volumes: SkeletonTable) -> None:
    assert volumes.to_rows() == [
        {
            "volume": "I",
            "page": "ii",
            "system": 1,
            "piece": "Prelude",
            "mn": 1,
            "ts": "2/4",
        },
        {"mn": 3},
        {
            "volume": "II",
            "page": "1",
            "system": 1,
            "piece": "Air",
            "mn": 1,
            "ts": "3/4",
        },
        {"mn": 4, "volta": 1},
        {"volta": 2},
        {"page": "2", "system": 0},
        {"page": "[3]", "system": 2, "mn": 5, "act_dur": Fraction(2)},
        {"system": 3, "mn": 5, "act_dur": Fraction(1)},
        {"flow": "|]"},
    ]


def test_four_levels_build_their_skeleton(volumes: SkeletonTable) -> None:
    root = volumes.create_timeline()
    items = {item[0]: item[1:] for item in tree(root)}

    assert root.length is not None and root.length.value == 4
    assert [(offset, child.id, child.name) for offset, child in segments(root)] == [
        (0, "r_v1", "I"),
        (1, "r_v2", "II"),
    ]
    assert [item[0] for item in tree(root) if item[0].count("_") == 2] == [
        "r_v1_pii",
        "r_v2_p1",
        "r_v2_p2",
        "r_v2_p3",
    ]
    assert items["r_v1_pii"] == ("S. ii", 0, 1, True)
    assert items["r_v2_p2"] == ("S. 2", 2, 1, False)
    assert items["r_v2_p3_s1"] == ("sys. 1", 3, Fraction(1, 3), False)
    assert items["r_v2_p1_s1_t5"] == ("T. 4b", Fraction(9, 5), Fraction(1, 5), False)
    assert items["r_v2_p3_s3_t1"] == (
        "T. 5.2",
        Fraction(11, 3),
        Fraction(1, 6),
        False,
    )
    pages = {
        child.id: child for _, volume in segments(root) for _, child in segments(volume)
    }
    assert pages["r_v2_p3"].meta == {"page_number": "inferred"}
    assert pages["r_v2_p1"].meta == {}
    assert [
        (region.name, region.start.value, region.end.value)
        for region in root.iter_regions()
    ] == [("Prelude", 0, 1), ("Air", 1, 4)]


def test_four_levels_come_back(volumes: SkeletonTable) -> None:
    root = volumes.create_timeline()

    back = SkeletonTable.from_timeline(root, volumes.create_measure_maps(), levels=FOUR)

    assert root.meta == {"skeleton": ["volume", "page", "system", "measure"]}
    assert back == volumes
    assert back.levels == FOUR


def test_custom_levels_take_part_in_the_ids() -> None:
    rows = [{"page": "1", "acc": "2"}]
    renamed = (
        DEFAULT_LEVELS[0],
        DEFAULT_LEVELS[1],
        SkeletonLevel("accolade", "acc", "counted", "Akk. ", "a"),
        DEFAULT_LEVELS[3],
    )

    def content_id(levels: tuple[SkeletonLevel, ...]) -> str:
        reset_content_minters()
        return SkeletonTable.from_rows(rows, levels=levels).timeline_id

    assert content_id(DEFAULT_LEVELS) == content_id(DEFAULT_LEVELS)
    assert content_id(renamed) == content_id(renamed) != content_id(DEFAULT_LEVELS)
    assert (
        SkeletonTable.from_rows(rows, seed=1).timeline_id
        == SkeletonTable.from_rows(rows, levels=renamed, seed=1).timeline_id
    )
    assert SkeletonTable.from_rows(rows) != SkeletonTable.from_rows(
        rows, levels=renamed
    )
    table = SkeletonTable.from_rows(rows, levels=renamed, timeline_id="k")
    root = table.create_timeline()
    assert [child.name for _, child in segments(segments(root)[0][1])] == [
        "Akk. 1",
        "Akk. 2",
    ]
    assert SkeletonTable.from_timeline(root, levels=renamed) == table
    plain = SkeletonTable.from_rows(rows, timeline_id="k").create_timeline()
    assert [child.name for _, child in segments(segments(plain)[0][1])] == ["1", "2"]


# endregion

# region page > column > line

COLUMN = SkeletonLevel("column", "col", "counted", "col. ", "c")
PAGE_COLUMN_LINE = (PAGE, COLUMN, LINE)

COLUMNS_LINES = [
    {"page": "1", "col": "2", "line": "2"},
    {"col": "3", "line": "0"},
    {"page": "2", "col": "0"},
    {"page": "3", "line": "1"},
    {"line": "2"},
]


def page_column_line(page: str, col: int, line: int | None) -> dict[str, Any]:
    return {
        "page": page,
        "page_inferred": False,
        "col": col,
        "line": line,
        "piece": None,
    }


COLUMNS_LINES_FULL = [
    page_column_line("1", 1, 0),
    page_column_line("1", 2, 1),
    page_column_line("1", 2, 2),
    page_column_line("1", 3, 0),
    page_column_line("2", 0, None),
    page_column_line("3", 1, 1),
    page_column_line("3", 1, 2),
]


def test_two_counted_levels_expand_and_compress() -> None:
    table = SkeletonTable.from_rows(COLUMNS_LINES, levels=PAGE_COLUMN_LINE)

    assert (table.level, table.levels) == ("line", PAGE_COLUMN_LINE)
    assert table.expand() == COLUMNS_LINES_FULL
    assert table.to_rows() == [
        {"page": "1", "col": 2, "line": 1},
        {"line": 2},
        {"col": 3, "line": 0},
        {"page": "2", "col": 0},
        {"page": "3", "col": 1, "line": 1},
        {"line": 2},
    ]


def test_two_counted_levels_build_their_skeleton() -> None:
    table = SkeletonTable.from_rows(
        COLUMNS_LINES, levels=PAGE_COLUMN_LINE, timeline_id="r"
    )
    root = table.create_timeline()

    assert root.length is not None and root.length.value == 3
    third, sixth, half = Fraction(1, 3), Fraction(1, 6), Fraction(1, 2)
    assert tree(root) == [
        ("r_p1", "p. 1", 0, 1, True),
        ("r_p1_c1", "col. 1", 0, third, False),
        ("r_p1_c2", "col. 2", third, third, True),
        ("r_p1_c2_l1", "l. 1", third, sixth, False),
        ("r_p1_c2_l2", "l. 2", half, sixth, False),
        ("r_p1_c3", "col. 3", 2 * third, third, False),
        ("r_p2", "p. 2", 1, 1, False),
        ("r_p3", "p. 3", 2, 1, True),
        ("r_p3_c1", "col. 1", 2, 1, True),
        ("r_p3_c1_l1", "l. 1", 2, half, False),
        ("r_p3_c1_l2", "l. 2", Fraction(5, 2), half, False),
    ]
    assert SkeletonTable.from_timeline(root, levels=PAGE_COLUMN_LINE) == table


def test_a_keyed_table_of_declared_levels_is_sorted() -> None:
    keyed = SkeletonTable.from_rows(
        [
            {"page": "3", "col": "1", "line": "2"},
            {"page": "1", "col": "3", "line": "0"},
            {"page": "2", "col": "0"},
            {"page": "1", "col": "2", "line": "2"},
        ],
        levels=PAGE_COLUMN_LINE,
    )

    assert keyed.expand() == COLUMNS_LINES_FULL
    assert keyed == SkeletonTable.from_rows(COLUMNS_LINES, levels=PAGE_COLUMN_LINE)


# endregion

# region volume > part > page

PART = SkeletonLevel("part", "part", "named", None, "")
VOLUME_PART_PAGE = (VOLUME, PART, PAGE)

PARTS = [
    {"volume": "A", "part": "Front", "page": "i"},
    {"page": "iii"},
    {"part": "Main", "page": "1"},
    {"page": "[3]"},
    {"volume": "B", "part": "Main", "page": "4"},
    {"page": "5"},
]


def volume_part_page(
    volume: str | None, part: str, page: str, inferred: bool = False
) -> dict[str, Any]:
    return {
        "volume": volume,
        "part": part,
        "page": page,
        "page_inferred": inferred,
        "piece": None,
    }


def test_two_named_levels_expand_and_compress() -> None:
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        table = SkeletonTable.from_rows(PARTS, levels=VOLUME_PART_PAGE)

    assert (table.level, table.levels) == ("page", VOLUME_PART_PAGE)
    assert table.expand() == [
        volume_part_page("A", "Front", "i"),
        volume_part_page("A", "Front", "ii"),
        volume_part_page("A", "Front", "iii"),
        volume_part_page("A", "Main", "1"),
        volume_part_page("A", "Main", "2"),
        volume_part_page("A", "Main", "3", True),
        volume_part_page("B", "Main", "4"),
        volume_part_page("B", "Main", "5"),
    ]
    assert table.to_rows() == PARTS


def test_two_named_levels_build_their_skeleton() -> None:
    table = SkeletonTable.from_rows(PARTS, levels=VOLUME_PART_PAGE, timeline_id="r")
    root = table.create_timeline()

    assert root.length is not None and root.length.value == 8
    assert tree(root) == [
        ("r_v1", "A", 0, 6, True),
        ("r_v1_1", "Front", 0, 3, True),
        ("r_v1_1_pi", "p. i", 0, 1, False),
        ("r_v1_1_pii", "p. ii", 1, 1, False),
        ("r_v1_1_piii", "p. iii", 2, 1, False),
        ("r_v1_2", "Main", 3, 3, True),
        ("r_v1_2_p1", "p. 1", 3, 1, False),
        ("r_v1_2_p2", "p. 2", 4, 1, False),
        ("r_v1_2_p3", "p. 3", 5, 1, False),
        ("r_v2", "B", 6, 2, True),
        ("r_v2_1", "Main", 6, 2, True),
        ("r_v2_1_p4", "p. 4", 6, 1, False),
        ("r_v2_1_p5", "p. 5", 7, 1, False),
    ]
    pages = {
        page.id: page
        for _, volume in segments(root)
        for _, part in segments(volume)
        for _, page in segments(part)
    }
    assert [uid for uid, page in pages.items() if page.meta] == ["r_v1_2_p3"]
    assert pages["r_v1_2_p3"].meta == {"page_number": "inferred"}
    assert root.meta == {"skeleton": ["volume", "part", "page"]}
    assert SkeletonTable.from_timeline(root, levels=VOLUME_PART_PAGE) == table


def test_a_named_level_without_its_column_is_not_used() -> None:
    rows = [{k: v for k, v in row.items() if k != "volume"} for row in PARTS[:4]]
    table = SkeletonTable.from_rows(rows, levels=VOLUME_PART_PAGE, timeline_id="r")
    root = table.create_timeline()

    assert table.levels == (PART, PAGE)
    assert table.expand() == [
        volume_part_page(None, "Front", "i"),
        volume_part_page(None, "Front", "ii"),
        volume_part_page(None, "Front", "iii"),
        volume_part_page(None, "Main", "1"),
        volume_part_page(None, "Main", "2"),
        volume_part_page(None, "Main", "3", True),
    ]
    assert table.to_rows() == rows
    assert [(offset, child.id, child.name) for offset, child in segments(root)] == [
        (0, "r_1", "Front"),
        (3, "r_2", "Main"),
    ]
    assert root.meta == {"skeleton": ["part", "page"]}
    assert SkeletonTable.from_timeline(root, levels=VOLUME_PART_PAGE) == table


# endregion

# region page > measure

MEASURE = SkeletonLevel("measure", "mn", "measure", "m. ", "m")
PAGE_MEASURE = (PAGE, MEASURE)

PAGE_MEASURES = [
    {"page": "1", "piece": "A", "mn": "1", "ts": "3/4"},
    {"mn": "3"},
    {"page": "2"},
    {"flow": ":|"},
]


def test_measures_directly_on_pages() -> None:
    table = SkeletonTable.from_rows(PAGE_MEASURES, levels=PAGE_MEASURE, timeline_id="r")
    three = Fraction(3)

    assert (table.level, table.levels) == ("measure", PAGE_MEASURE)
    assert table.expand() == [
        {
            "page": page,
            "page_inferred": False,
            "piece": "A",
            "mn": mn,
            "label": str(mn),
            "volta": None,
            "ts": "3/4",
            "nominal": three,
            "act_dur": three,
            "flow": flow,
        }
        for page, mn, flow in [
            ("1", 1, ()),
            ("1", 2, ()),
            ("1", 3, ()),
            ("2", 4, ()),
            ("2", 5, (":|",)),
        ]
    ]
    assert table.to_rows() == [
        {"page": "1", "piece": "A", "mn": 1, "ts": "3/4"},
        {"page": "2", "mn": 4},
        {"flow": ":|"},
    ]
    root = table.create_timeline()
    third, half = Fraction(1, 3), Fraction(1, 2)
    assert tree(root) == [
        ("r_p1", "p. 1", 0, 1, True),
        ("r_p1_m1", "m. 1", 0, third, False),
        ("r_p1_m2", "m. 2", third, third, False),
        ("r_p1_m3", "m. 3", 2 * third, third, False),
        ("r_p2", "p. 2", 1, 1, True),
        ("r_p2_m1", "m. 4", 1, half, False),
        ("r_p2_m2", "m. 5", Fraction(3, 2), half, False),
    ]
    assert [
        (region.name, region.start.value, region.end.value)
        for region in root.iter_regions()
    ] == [("A", 0, 2)]
    back = SkeletonTable.from_timeline(
        root, table.create_measure_maps(), levels=PAGE_MEASURE
    )
    assert back == table


# endregion

# region A finest counted column of zeros only


@pytest.mark.parametrize(
    ("levels", "level", "below"),
    [
        (PAGE_LINE, "page", {"line": None}),
        (PAGE_COLUMN_LINE, "column", {"col": 1, "line": None}),
    ],
    ids=["page_line", "page_column_line"],
)
def test_a_finest_column_of_zeros_is_not_used(
    levels: tuple[SkeletonLevel, ...], level: str, below: dict[str, Any]
) -> None:
    rows = [{"page": "1", "line": "0"}, {"page": "2", "line": "0"}]
    table = SkeletonTable.from_rows(rows, levels=levels)

    assert table.level == level
    assert table.expand() == [
        {"page": page, "page_inferred": False, **below, "piece": None}
        for page in ("1", "2")
    ]
    assert SkeletonTable.from_timeline(table.create_timeline(), levels=levels) == table


def test_a_column_of_zeros_is_the_table_without_it() -> None:
    zeros = SkeletonTable.from_rows(
        [{"page": "1", "line": "0"}, {"page": "2", "line": "0"}], levels=PAGE_LINE
    )
    accolades = SkeletonTable.from_rows(
        [{"page": "1", "acc": "0"}, {"page": "2", "acc": "0"}]
    )

    assert zeros == SkeletonTable.from_rows(
        [{"page": "1"}, {"page": "2"}], levels=PAGE_LINE
    )
    assert accolades == SkeletonTable.from_rows([{"page": "1"}, {"page": "2"}])
    assert accolades.level == "page"
    assert accolades.to_rows() == [{"page": "1"}, {"page": "2"}]
    assert accolades.create_timeline().meta == {"skeleton": ["page"]}
    assert SkeletonTable.from_timeline(accolades.create_timeline()) == accolades
    beside = SkeletonTable.from_rows(
        [{"page": "1", "acc": "0"}, {"page": "2", "mn": "1"}]
    )
    assert beside.level == "measure"
    assert [(row["page"], row["acc"], row["mn"]) for row in beside.expand()] == [
        ("1", 0, None),
        ("2", 1, 1),
    ]


# endregion

# region Refusals


FULL_ROW_KEYS = (
    "piece is no level's, and mn, label, volta, ts, nominal, act_dur and flow are "
    "the measure's keys of a full row"
)


@pytest.mark.parametrize(
    ("levels", "message"),
    [
        (
            (PAGE, SkeletonLevel("folio", "folio", "numbered", "f. ", "f")),
            "Skeleton levels: exactly one level is numbered (the unit), but 2 are",
        ),
        (
            (PAGE, SkeletonLevel("part", "part", "named", None, "")),
            "Skeleton levels: the named level 'part' follows the numbered level "
            "'page'; named levels lie above it",
        ),
        (
            (LINE, PAGE),
            "Skeleton levels: the counted level 'line' precedes the numbered level "
            "'page'; counted levels lie below it",
        ),
        (
            (PAGE, SkeletonLevel("measure", "mn", "measure", "m. ", "m"), LINE),
            "Skeleton levels: the measure level 'measure' is not the last; a measure "
            "level is the finest",
        ),
        (
            (PAGE, SkeletonLevel("work", "piece", "counted", "w. ", "w")),
            "Skeleton levels: level 'work' takes the column 'piece', which is "
            f"reserved: {FULL_ROW_KEYS}",
        ),
        (
            (PAGE, SkeletonLevel("label", "label", "counted", "lb. ", "lb"), TAKT),
            "Skeleton levels: level 'label' takes the column 'label', which is "
            f"reserved: {FULL_ROW_KEYS}",
        ),
        (
            (PAGE, SkeletonLevel("sheet", "nominal", "counted", "sh. ", "sh")),
            "Skeleton levels: level 'sheet' takes the column 'nominal', which is "
            f"reserved: {FULL_ROW_KEYS}",
        ),
        (
            (PAGE, SkeletonLevel("staff", "mn", "counted", "st. ", "st")),
            "Skeleton levels: level 'staff' takes the column 'mn', which is "
            f"reserved: {FULL_ROW_KEYS}",
        ),
        (
            (PAGE, SkeletonLevel("flag", "page_inferred", "counted", "f. ", "f")),
            "Skeleton levels: level 'flag' takes the column 'page_inferred', which "
            "is reserved: a full row states under it whether the number of the "
            "numbered level's item is inferred",
        ),
        (
            (PAGE, SkeletonLevel("row", "_row", "counted", "r. ", "r")),
            "Skeleton levels: level 'row' takes the column '_row', which is "
            "reserved: a column beginning with _ is internal",
        ),
    ],
)
def test_invalid_levels_are_refused(
    levels: tuple[SkeletonLevel, ...], message: str
) -> None:
    with pytest.raises(ValueError) as caught:
        SkeletonTable.columns_of(levels)
    assert str(caught.value) == message

    with pytest.raises(ValueError) as again:
        SkeletonTable.from_rows([{"page": "1"}], levels=levels)
    assert str(again.value) == message


@pytest.mark.parametrize(
    ("keys", "message"),
    [
        (
            ("part", "part", "named", "p. ", ""),
            "Skeleton level 'part': a named level's items are named by their values, "
            "so it takes no prefix",
        ),
        (
            ("bar", "bar", "measure", "b. ", "b"),
            "Skeleton level 'bar': a measure level's column is mn, not 'bar'",
        ),
    ],
)
def test_an_invalid_level_is_refused(keys: tuple[Any, ...], message: str) -> None:
    with pytest.raises(ValueError) as caught:
        SkeletonLevel(*keys)

    assert str(caught.value) == message


@pytest.mark.parametrize("kind", ["numbered", "counted", "measure"])
@pytest.mark.parametrize("prefix", [None, "", "x. "])
def test_a_level_takes_any_prefix_or_none(kind: Any, prefix: str | None) -> None:
    level = SkeletonLevel(
        "item", "mn" if kind == "measure" else "item", kind, prefix, "i"
    )

    assert level.prefix == prefix
    assert [level.prefix for level in DEFAULT_LEVELS] == [None] * 4


# endregion

# region Reading a skeleton back

DEFAULT_ORDER = "a table of the levels given uses them in the order " + str(
    ["part", "page", "accolade", "measure"]
)


def stating(meta: dict[str, Any]) -> Timeline:
    """The skeleton of ``page 1, acc 2`` (root ``k``), its root's meta *meta*."""
    root = SkeletonTable.from_rows(
        [{"page": "1", "acc": "2"}], timeline_id="k"
    ).create_timeline()
    manifest = root.to_dict()
    manifest["timelines"][0]["meta"] = meta
    return Timeline.from_dict(manifest)


def a_part_without_pages() -> Timeline:
    def line(uid: str, **keys: Any) -> SegmentLine:
        return SegmentLine[ContinuousLogicalTimeline](
            length=0,
            unit=TimeUnit.ordinals,
            number_type=NumberType.fraction,
            uid=uid,
            **keys,
        )

    root = line("h", meta={"skeleton": ["part", "page"]})
    root.append_segment(
        ContinuousLogicalTimeline(
            length=1,
            unit=TimeUnit.ordinals,
            number_type=NumberType.fraction,
            uid="h_1",
            name="X",
        )
    )
    return root


def test_the_levels_are_read_from_the_root() -> None:
    assert SkeletonTable.from_timeline(
        stating({"skeleton": ["page", "accolade"]})
    ) == SkeletonTable.from_rows([{"page": "1", "acc": "2"}])


@pytest.mark.parametrize(
    ("timeline", "levels", "message"),
    [
        (
            stating({}),
            DEFAULT_LEVELS,
            "Timeline 'k' states no skeleton levels: a skeleton's root names the "
            "levels it uses in meta['skeleton'], outermost first",
        ),
        (
            stating({"skeleton": "page"}),
            DEFAULT_LEVELS,
            "Timeline 'k': meta['skeleton'] is 'page', not a list of level names",
        ),
        (
            SkeletonTable.from_rows(
                LINES, levels=PAGE_LINE, timeline_id="r"
            ).create_timeline(),
            DEFAULT_LEVELS,
            "Timeline 'r': meta['skeleton'] names the level 'line', which the levels "
            "given do not declare. Available levels: ['part', 'page', 'accolade', "
            "'measure']",
        ),
        (
            stating({"skeleton": ["accolade", "page"]}),
            DEFAULT_LEVELS,
            "Timeline 'k': meta['skeleton'] names ['accolade', 'page'], out of the "
            f"levels' order or twice; {DEFAULT_ORDER}",
        ),
        (
            stating({"skeleton": ["page", "page"]}),
            DEFAULT_LEVELS,
            "Timeline 'k': meta['skeleton'] names ['page', 'page'], out of the "
            f"levels' order or twice; {DEFAULT_ORDER}",
        ),
        (
            stating({"skeleton": ["accolade"]}),
            DEFAULT_LEVELS,
            "Timeline 'k': meta['skeleton'] names ['accolade'], without the "
            f"numbered level; {DEFAULT_ORDER}",
        ),
        (
            stating({"skeleton": ["page", "measure"]}),
            DEFAULT_LEVELS,
            "Timeline 'k': meta['skeleton'] names ['page', 'measure'], skipping a "
            "counted level, which a table uses from the coarsest down, every one "
            f"with the measure level; {DEFAULT_ORDER}",
        ),
        (
            stating({"skeleton": ["page"]}),
            DEFAULT_LEVELS,
            "Timeline 'k' reaches 2 levels below its root, but its meta['skeleton'] "
            "names 1",
        ),
        (
            a_part_without_pages(),
            DEFAULT_LEVELS,
            "Timeline 'h_1' is a part without pages: it is no part of a skeleton",
        ),
        (
            stating({"skeleton": ["page", "accolade"]}),
            (
                DEFAULT_LEVELS[0],
                SkeletonLevel("page", "page", "numbered", "p. ", "p"),
                *DEFAULT_LEVELS[2:],
            ),
            "Timeline 'k_p1' is named '1', not p. <label>: it is no part of a "
            "skeleton",
        ),
    ],
    ids=[
        "no_meta",
        "no_list",
        "unknown",
        "out_of_order",
        "twice",
        "no_unit",
        "skipped",
        "deeper",
        "named_leaf",
        "prefix",
    ],
)
def test_a_skeleton_read_back_is_refused(
    timeline: Timeline, levels: tuple[SkeletonLevel, ...], message: str
) -> None:
    with pytest.raises(ValueError) as caught:
        SkeletonTable.from_timeline(timeline, levels=levels)

    assert str(caught.value) == message


# endregion

# region Round trips


@pytest.mark.parametrize(
    ("rows", "levels"),
    [
        (LINES, PAGE_LINE),
        (VOLUMES, FOUR),
        (COLUMNS_LINES, PAGE_COLUMN_LINE),
        (PARTS, VOLUME_PART_PAGE),
        (PAGE_MEASURES, PAGE_MEASURE),
    ],
    ids=["lines", "four", "columns", "parts", "page_measure"],
)
def test_to_rows_is_a_fixpoint_and_expands_back(
    rows: list[dict[str, Any]], levels: tuple[SkeletonLevel, ...]
) -> None:
    table = SkeletonTable.from_rows(rows, levels=levels)
    compressed = table.to_rows()

    with warnings.catch_warnings():
        warnings.simplefilter("error")
        again = SkeletonTable.from_rows(compressed, levels=levels)
        expanded = SkeletonTable.expand_rows(compressed, levels=levels)

    assert again == table
    assert again.to_rows() == compressed
    assert expanded == table.expand()


# endregion
