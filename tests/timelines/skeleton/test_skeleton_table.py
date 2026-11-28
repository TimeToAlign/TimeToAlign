"""The skeleton table: expansion, compression, measure maps and refusals.

The test strategy is in this folder's README.
"""

from __future__ import annotations

import csv
import warnings
from fractions import Fraction
from pathlib import Path
from typing import Any

import pytest

from timetoalign.core import MeasureConstituent
from timetoalign.timelines import SectionBreak, SkeletonTable

HERE = Path(__file__).parent
SAMPLE = HERE / "skeleton_sample.tsv"


def sample_rows() -> list[dict[str, str]]:
    with SAMPLE.open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle, delimiter="\t"))


def quietly(rows: list[dict[str, Any]], **keys: Any) -> SkeletonTable:
    """Build a table, ignoring the warnings its implied pages give."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", UserWarning)
        return SkeletonTable.from_rows(rows, **keys)


def accolade_lines(table: SkeletonTable) -> dict[tuple[str, int], str]:
    """Each accolade's measures as the README writes them."""
    lines: dict[tuple[str, int], list[str]] = {}
    for row in table.expand():
        cells = lines.setdefault((row["page"], row["acc"]), [])
        if row["mn"] is None:
            continue
        text = row["label"]
        if row["act_dur"] != row["nominal"]:
            text += f"[act {row['act_dur']}]"
        if row["flow"]:
            text += "{" + ",".join(row["flow"]) + "}"
        cells.append(text)
    return {key: " ".join(cells) for key, cells in lines.items()}


# region The sample


SAMPLE_LINES = {
    ("82", 1): "1 2 3 4 5",
    ("82", 2): "6 7 8 9 10",
    ("82", 3): "11 12{:|} 13{|:} 14 15 16",
    ("82", 4): "17 18 19 20 21",
    ("82", 5): "22 23 24 25 26",
    ("82", 6): "27 28 29 30 31 32{:|}",
    ("83", 1): "1 2 3 4 5",
    ("83", 2): "6 7 8 9 10",
    ("83", 3): "11 12 13 14 15 16{:|}",
    ("83", 4): "17{|:} 18 19 20 21",
    ("83", 5): "22 23 24 25 26",
    ("83", 6): "27 28 29 30 31 32{:|}",
    ("84", 1): "1 2 3 4 5",
    ("84", 2): "6 7 8 9 10",
    ("84", 3): "11 12 13 14 15 16{:|}",
    ("84", 4): "17{|:} 18 19 20 21",
    ("84", 5): "22 23 24 25 26",
    ("84", 6): "27 28 29 30 31 32{:|}",
    ("85", 0): "",
    ("86", 0): "",
    ("87", 0): "",
    ("88", 0): "",
    ("89", 1): "",
    ("89", 2): "",
    ("89", 3): "1 2 3 4 5 6",
    ("89", 4): "7 8a{:|} 8b 9{|:} 10 11",
    ("89", 5): "12 13 14 15 16 17 18",
    ("89", 6): "19 20 21 22 23 24a{:|} 24b",
    ("90", 0): "",
    ("91", 0): "",
    ("92", 0): "",
    ("93", 0): "",
    ("94", 1): "0[act 1] 1 2 3 4",
    ("94", 2): "5 6 7 8 9.1[act 3]{:|}",
    ("94", 3): "9.2[act 1]{|:} 10 11 12 13",
    ("94", 4): "14 15 16 17",
    ("94", 5): "18 19 20 21 22[act 3]{:|}",
    ("95", 0): "",
    ("96", 0): "",
    ("97", 0): "",
    ("98", 0): "",
    ("99", 1): "",
    ("99", 2): "",
    ("99", 3): "",
    ("99", 4): "1 2 3 4 5 6",
    ("99", 5): "7 8{:|,fine} 9{|:} 10 11 12 13",
    ("99", 6): "14 15 16 17 18 19 20{:|,dc-fine}",
}

SAMPLE_TO_ROWS: list[dict[str, Any]] = [
    {"page": "82", "acc": 1, "piece": "3", "mn": 1, "ts": "3/4"},
    {"acc": 2, "mn": 6},
    {"acc": 3, "mn": 11},
    {"flow": ":|"},
    {"flow": "|:"},
    {"acc": 4, "mn": 17},
    {"acc": 5, "mn": 22},
    {"acc": 6, "mn": 27},
    {"mn": 32, "flow": ":|"},
    {"page": "83", "acc": 1, "piece": "4", "mn": 1, "ts": "3/4"},
    {"acc": 2, "mn": 6},
    {"acc": 3, "mn": 11},
    {"mn": 16, "flow": ":|"},
    {"acc": 4, "mn": 17, "flow": "|:"},
    {"acc": 5, "mn": 22},
    {"acc": 6, "mn": 27},
    {"mn": 32, "flow": ":|"},
    {"page": "84", "acc": 1, "piece": "5", "mn": 1, "ts": "3/4"},
    {"acc": 2, "mn": 6},
    {"acc": 3, "mn": 11},
    {"mn": 16, "flow": ":|"},
    {"acc": 4, "mn": 17, "flow": "|:"},
    {"acc": 5, "mn": 22},
    {"acc": 6, "mn": 27},
    {"mn": 32, "flow": ":|"},
    {"page": "85", "acc": 0},
    {"page": "86", "acc": 0},
    {"page": "87", "acc": 0},
    {"page": "88", "acc": 0},
    {"page": "89", "acc": 3, "piece": "9", "mn": 1, "ts": "3/4"},
    {"acc": 4, "mn": 7},
    {"volta": 1},
    {"volta": 2},
    {"flow": "|:"},
    {"acc": 5, "mn": 12},
    {"acc": 6, "mn": 19},
    {"mn": 24, "volta": 1},
    {"volta": 2},
    {"page": "90", "acc": 0},
    {"page": "91", "acc": 0},
    {"page": "92", "acc": 0},
    {"page": "93", "acc": 0},
    {
        "page": "94",
        "acc": 1,
        "piece": "16",
        "mn": 0,
        "ts": "2/2",
        "act_dur": Fraction(1),
    },
    {"acc": 2, "mn": 5},
    {"mn": 9, "act_dur": Fraction(3), "flow": ":|"},
    {"acc": 3, "mn": 9, "act_dur": Fraction(1), "flow": "|:"},
    {"acc": 4, "mn": 14},
    {"acc": 5, "mn": 18},
    {"mn": 22, "act_dur": Fraction(3), "flow": ":|"},
    {"page": "95", "acc": 0},
    {"page": "96", "acc": 0},
    {"page": "97", "acc": 0},
    {"page": "98", "acc": 0},
    {"page": "99", "acc": 4, "piece": "22", "mn": 1, "ts": "2/4"},
    {"acc": 5, "mn": 7},
    {"flow": ":|,fine"},
    {"flow": "|:"},
    {"acc": 6, "mn": 14},
    {"mn": 20, "flow": ":|,dc-fine"},
]


def test_the_sample_expands_to_the_printed_pages() -> None:
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        table = SkeletonTable.from_rows(sample_rows())

    assert table.level == "measure"
    assert table.pieces == ("3", "4", "5", "9", "16", "22")
    assert accolade_lines(table) == SAMPLE_LINES
    assert [str(warning.message) for warning in caught] == [
        f"Page {page} is not written: it lies between pages {before} and "
        f"{after}, and is expanded as a page without accolades"
        for before, after in ((84, 89), (89, 94), (94, 99))
        for page in range(before + 1, after)
    ]
    assert all(warning.category is UserWarning for warning in caught)


def test_a_full_row_holds_every_key() -> None:
    table = quietly(sample_rows())
    rows = table.expand()

    assert rows[0] == {
        "part": None,
        "page": "82",
        "page_inferred": False,
        "acc": 1,
        "piece": "3",
        "mn": 1,
        "label": "1",
        "volta": None,
        "ts": "3/4",
        "nominal": Fraction(3),
        "act_dur": Fraction(3),
        "flow": (),
    }
    empty = next(row for row in rows if row["page"] == "85")
    assert empty == {
        "part": None,
        "page": "85",
        "page_inferred": False,
        "acc": 0,
        "piece": None,
        "mn": None,
        "label": None,
        "volta": None,
        "ts": None,
        "nominal": None,
        "act_dur": None,
        "flow": (),
    }
    assert len(table) == len(rows) == 183


def test_a_piece_ends_at_its_last_measure() -> None:
    rows = quietly(sample_rows()).expand()

    assert [(row["page"], row["acc"]) for row in rows if row["piece"] is None] == [
        *[(str(page), 0) for page in range(85, 89)],
        ("89", 1),
        ("89", 2),
        *[(str(page), 0) for page in range(90, 94)],
        *[(str(page), 0) for page in range(95, 99)],
        ("99", 1),
        ("99", 2),
        ("99", 3),
    ]
    assert all(row["mn"] is not None for row in rows if row["piece"] is not None)


def test_the_sample_compresses_to_its_canonical_rows() -> None:
    table = quietly(sample_rows())

    assert table.to_rows() == SAMPLE_TO_ROWS


def test_piece_16_measure_map_counts_quarters() -> None:
    maps = quietly(sample_rows(), timeline_id="ed").create_measure_maps()
    piece = maps["16"]

    assert piece.name == "16"
    assert [(m.name, m.qstamp, m.actual_length) for m in piece] == [
        ("0", Fraction(0), Fraction(1)),
        *[(str(n), Fraction(1 + 4 * (n - 1)), Fraction(4)) for n in range(1, 9)],
        ("9.1", Fraction(33), Fraction(3)),
        ("9.2", Fraction(36), Fraction(1)),
        *[(str(n), Fraction(37 + 4 * (n - 10)), Fraction(4)) for n in range(10, 22)],
        ("22", Fraction(85), Fraction(3)),
    ]
    assert piece.total_actual_length == Fraction(88)
    split = piece.measures[10]
    assert isinstance(split, MeasureConstituent)
    assert split.offset_within_measure == Fraction(3)
    assert piece.measures[0].id == "ed_p94_a1_m1"
    assert [m.number for m in piece][:3] == [0, 1, 2]


def irregular_successors(table: SkeletonTable) -> dict[str | None, list[Any]]:
    """Per piece, the measures whose ``next`` is not the following measure."""
    found: dict[str | None, list[Any]] = {}
    for piece, measure_map in table.create_measure_maps().items():
        measures = list(measure_map)
        names = {measure.id: measure.name for measure in measures}
        found[piece] = [
            (measure.name, [names[n] for n in measure.next])
            for index, measure in enumerate(measures)
            if list(measure.next)
            != ([measures[index + 1].id] if index + 1 < len(measures) else [])
        ]
    return found


def test_next_follows_the_default_flow() -> None:
    table = quietly(sample_rows())

    assert irregular_successors(table) == {
        "3": [("12", ["1", "13"]), ("32", ["13"])],
        "4": [("16", ["1", "17"]), ("32", ["17"])],
        "5": [("16", ["1", "17"]), ("32", ["17"])],
        "9": [
            ("7", ["8a", "8b"]),
            ("8a", ["1"]),
            ("23", ["24a", "24b"]),
            ("24a", ["9"]),
        ],
        "16": [("9.1", ["0", "9.2"]), ("22", ["9.2"])],
        "22": [("8", ["1", "9"]), ("20", ["9", "1"])],
    }


def test_endings_and_repeats_reach_the_measure_maps() -> None:
    maps = quietly(sample_rows()).create_measure_maps()
    nine = {measure.name: measure for measure in maps["9"]}

    assert (nine["8a"].volta, nine["8a"].end_repeat, nine["8b"].volta) == (1, True, 2)
    assert (nine["8b"].number, nine["9"].start_repeat) == (8, True)
    assert [m.name for m in maps["9"]][6:10] == ["7", "8a", "8b", "9"]


# endregion

# region Fewer columns

PAGES_ONLY = [
    {"part": "1722", "page": "1"},
    {"page": "44"},
    {"part": "1725", "page": "45"},
    {"page": "132"},
    {"part": "Anhang", "page": "133"},
    {"page": "138"},
]

PAGES_AND_ACCOLADES = [
    {"page": "1", "acc": "1"},
    {"acc": "4"},
    {"page": "2", "acc": "0"},
    {"page": "3", "acc": "1"},
    {"page": "4", "acc": "2"},
]

WITH_PIECES = [
    {"page": "1", "acc": "1", "piece": "A"},
    {"acc": "3", "piece": "B"},
    {"acc": "4"},
    {"page": "2", "acc": "0"},
    {"page": "3", "acc": "1", "piece": "C"},
    {"page": "4", "acc": "2"},
]

ROMAN = [
    {"part": "Vorrede", "page": "I"},
    {"page": "XII"},
    {"part": "Choräle", "page": "1"},
    {"page": "3"},
]


def test_pages_only() -> None:
    table = SkeletonTable.from_rows(PAGES_ONLY)

    assert table.level == "page"
    assert len(table) == 138
    assert [row["part"] for row in table.expand()].count("1725") == 88
    assert table.to_rows() == [
        {"part": "1722", "page": "1"},
        {"part": "1725", "page": "45"},
        {"part": "Anhang", "page": "133"},
        {"page": "138"},
    ]


def test_pages_and_accolades() -> None:
    table = SkeletonTable.from_rows(PAGES_AND_ACCOLADES)

    assert table.level == "accolade"
    assert [(row["page"], row["acc"]) for row in table.expand()] == [
        ("1", 1),
        ("1", 2),
        ("1", 3),
        ("1", 4),
        ("2", 0),
        ("3", 1),
        ("4", 1),
        ("4", 2),
    ]
    assert table.to_rows() == [
        {"page": "1", "acc": 1},
        {"acc": 4},
        {"page": "2", "acc": 0},
        {"page": "3", "acc": 1},
        {"page": "4", "acc": 1},
        {"acc": 2},
    ]


def test_pieces_run_to_the_next() -> None:
    table = SkeletonTable.from_rows(WITH_PIECES)

    assert [row["piece"] for row in table.expand()] == [
        "A",
        "A",
        "B",
        "B",
        "B",
        "C",
        "C",
        "C",
    ]
    assert table.to_rows() == [
        {"page": "1", "acc": 1, "piece": "A"},
        {"acc": 3, "piece": "B"},
        {"acc": 4},
        {"page": "2", "acc": 0},
        {"page": "3", "acc": 1, "piece": "C"},
        {"page": "4", "acc": 1},
        {"acc": 2},
    ]
    assert [
        (region.name, region.start.value, region.end.value)
        for region in table.create_timeline().iter_regions()
    ] == [("A", 0, Fraction(1, 2)), ("B", Fraction(1, 2), 2), ("C", 2, 4)]


PIECES_AND_EMPTY_PAGES = [
    {"page": "1", "acc": "1", "piece": "A", "mn": "1", "ts": "4/4"},
    {"page": "2", "acc": "0"},
    {"page": "3", "acc": "1", "mn": "2"},
    {"page": "4", "acc": "0"},
    {"page": "5", "acc": "1", "piece": "B", "mn": "1"},
    {"page": "6", "acc": "0"},
]


def test_pages_after_a_piece_s_last_measure_belong_to_none() -> None:
    table = SkeletonTable.from_rows(PIECES_AND_EMPTY_PAGES, timeline_id="g")
    root = table.create_timeline()

    assert [row["piece"] for row in table.expand()] == ["A", "A", "A", None, "B", None]
    assert table.to_rows() == [
        {"page": "1", "acc": 1, "piece": "A", "mn": 1, "ts": "4/4"},
        {"page": "2", "acc": 0},
        {"page": "3", "acc": 1, "mn": 2},
        {"page": "4", "acc": 0},
        {"page": "5", "acc": 1, "piece": "B", "mn": 1, "ts": "4/4"},
        {"page": "6", "acc": 0},
    ]
    assert root.length is not None and root.length.value == 6
    assert [
        (region.name, region.start.value, region.end.value)
        for region in root.iter_regions()
    ] == [("A", 0, 3), ("B", 4, 5)]
    assert [
        element.coordinate.value
        for element in root.flow_control.elements
        if isinstance(element, SectionBreak)
    ] == [4]


def test_roman_pages_restart_with_a_part() -> None:
    table = SkeletonTable.from_rows(ROMAN)

    assert [(row["part"], row["page"]) for row in table.expand()] == [
        *[
            ("Vorrede", page)
            for page in "I II III IV V VI VII VIII IX X XI XII".split()
        ],
        ("Choräle", "1"),
        ("Choräle", "2"),
        ("Choräle", "3"),
    ]
    assert table.to_rows() == [
        {"part": "Vorrede", "page": "I"},
        {"page": "XII"},
        {"part": "Choräle", "page": "1"},
        {"page": "3"},
    ]


def test_an_inferred_page_and_implied_pages_after_it() -> None:
    table = SkeletonTable.from_rows([{"page": "x"}, {"page": "[xii]"}, {"page": "xv"}])

    assert [(row["page"], row["page_inferred"]) for row in table.expand()] == [
        ("x", False),
        ("xi", False),
        ("xii", True),
        ("xiii", False),
        ("xiv", False),
        ("xv", False),
    ]
    assert table.to_rows() == [{"page": "x"}, {"page": "[xii]"}, {"page": "xv"}]


def test_a_bracketed_page_is_inferred_and_labelled_without_brackets() -> None:
    (row,) = SkeletonTable.expand_rows([{"page": "[125]"}])

    assert row == {
        "part": None,
        "page": "125",
        "page_inferred": True,
        "acc": None,
        "piece": None,
    }


def test_an_implied_page_at_accolade_level_warns() -> None:
    with pytest.warns(UserWarning) as caught:
        table = SkeletonTable.from_rows(
            [{"page": "124", "acc": "1"}, {"page": "126", "acc": "1"}]
        )

    assert [str(warning.message) for warning in caught] == [
        "Page 125 is not written: it lies between pages 124 and 126, and is "
        "expanded as a page without accolades"
    ]
    assert [(row["page"], row["acc"]) for row in table.expand()] == [
        ("124", 1),
        ("125", 0),
        ("126", 1),
    ]
    assert [warning.filename for warning in caught] == [__file__]


def test_a_keyed_table_is_sorted() -> None:
    table = SkeletonTable.from_rows(
        [
            {"page": "2", "acc": "1", "piece": "C"},
            {"page": "1", "acc": "3", "piece": "B"},
            {"page": "1", "acc": "1", "piece": "A"},
        ]
    )

    assert table.pieces == ("A", "B", "C")
    assert [(row["page"], row["acc"], row["piece"]) for row in table.expand()] == [
        ("1", 1, "A"),
        ("1", 2, "A"),
        ("1", 3, "B"),
        ("2", 1, "C"),
    ]


# endregion

# region Flow words

FLOW = [
    {"page": "1", "acc": "1", "piece": "A", "mn": "1", "ts": "4/4"},
    {"mn": "3", "flow": "Segno"},
    {"flow": "to-coda"},
    {"mn": "6", "flow": "DS-coda"},
    {"flow": "coda"},
    {"flow": "|]"},
    {"page": "2", "acc": "1", "piece": "B", "mn": "1", "ts": "3/4"},
    {"mn": "2", "flow": "fine, ||"},
    {"mn": "4", "flow": "DC-fine"},
]


def test_flow_words_are_canonical() -> None:
    table = SkeletonTable.from_rows(FLOW)

    assert [(row["label"], row["flow"]) for row in table.expand() if row["flow"]] == [
        ("3", ("segno",)),
        ("4", ("to-coda",)),
        ("6", ("ds-coda",)),
        ("7", ("coda",)),
        ("8", ("|]",)),
        ("2", ("fine", "||")),
        ("4", ("dc-fine",)),
    ]
    assert irregular_successors(table) == {
        "A": [("4", ["5", "7"]), ("6", ["3"])],
        "B": [("4", ["1"])],
    }


def test_numbers_pair_words_and_are_renumbered() -> None:
    table = SkeletonTable.from_rows(
        [
            {"page": "1", "acc": "1", "piece": "P", "mn": "1", "ts": "4/4"},
            {"mn": "2", "flow": "segno5"},
            {"mn": "3", "flow": "segno2"},
            {"mn": "4", "flow": "fine2"},
            {"mn": "5", "flow": "DS5"},
            {"mn": "6", "flow": "DS-fine2, DC"},
        ]
    )

    assert [(row["label"], row["flow"]) for row in table.expand() if row["flow"]] == [
        ("2", ("segno",)),
        ("3", ("segno2",)),
        ("4", ("fine2",)),
        ("5", ("ds",)),
        ("6", ("dc", "ds-fine2")),
    ]


# endregion

# region Refusals


def refusal(rows: list[dict[str, Any]]) -> str:
    with pytest.raises(ValueError) as caught:
        SkeletonTable.from_rows(rows)
    return str(caught.value)


def test_an_unknown_flow_word_is_refused() -> None:
    assert refusal([{"page": "1", "mn": "1", "flow": ":|, dsx"}]) == (
        "Skeleton table row 1, column flow: 'dsx' is no flow word; the words are "
        "|:, segno, coda, :|, fine, DC, DC-fine, DC-coda, DS, DS-fine, DS-coda, "
        "to-coda, ||, |], those but the barline signs with an appended number to "
        "pair several (segno2, DS2)"
    )


def test_a_dal_segno_without_its_segno_is_refused() -> None:
    assert refusal(
        [{"page": "1", "mn": "1", "flow": "segno2"}, {"mn": "2", "flow": "DS"}]
    ) == ("Skeleton table row 2, column flow: 'ds' names no 'segno' in its piece")


def test_a_table_out_of_order_is_refused() -> None:
    assert refusal(
        [{"page": "2", "acc": "1"}, {"page": "1", "acc": "1"}, {"acc": "2"}]
    ) == (
        "Skeleton table row 2 is out of reading order: page 1 follows page 2. A "
        "table not in reading order writes page and acc on every row and is then "
        "sorted"
    )


def test_measure_maps_need_time_signatures() -> None:
    table = SkeletonTable.from_rows([{"page": "1", "acc": "1", "mn": "1"}, {"mn": "4"}])

    with pytest.raises(ValueError) as caught:
        table.create_measure_maps()

    assert str(caught.value) == (
        "create_measure_maps() needs the measures' time signatures: the table "
        "writes no ts"
    )


@pytest.mark.parametrize(
    ("rows", "message"),
    [
        (
            [{"page": "1", "bar": "3"}],
            "Skeleton table row 1: 'bar' is no column of a skeleton table. Available "
            "columns: ['part', 'page', 'acc', 'piece', 'mn', 'volta', 'ts', "
            "'act_dur', 'flow']",
        ),
        (
            [{"part": "A", "page": "1"}, {"part": "A"}],
            "Skeleton table row 2, column part: part 'A' is written twice; a part is "
            "written once, on its first row",
        ),
        (
            [{"page": "1", "piece": "X"}, {"piece": "X"}],
            "Skeleton table row 2, column piece: piece 'X' is written twice; a piece "
            "is written once, on its first item",
        ),
        (
            [{"page": "1", "acc": "0", "mn": "1"}],
            "Skeleton table row 1: a page without accolades (acc 0) holds no "
            "measure, but the row writes mn",
        ),
        (
            [{"page": "1", "act_dur": 1.5, "mn": "1"}],
            "Skeleton table row 1, column act_dur: 1.5 is not a positive exact "
            "number of quarters (1, 3/2, 1.5)",
        ),
        (
            [{"page": "1", "acc": "1", "piece": "x", "mn": "2"}, {"mn": "1"}],
            "Skeleton table row 2 is out of reading order: measure 1 follows measure "
            "2 of piece 'x'. A table not in reading order writes page and acc on "
            "every row and is then sorted",
        ),
        (
            [{"page": "1"}, {"page": "i"}],
            "Skeleton table row 2, column page: page i follows page 1 in another "
            "numeral system; write the new numbering as a part of its own",
        ),
        (
            [
                {"page": "1", "acc": "1"},
                {"page": "i", "acc": "1"},
                {"page": "1", "acc": "2"},
            ],
            "Skeleton table row 2, column page: page i follows page 1 in another "
            "numeral system; write the new numbering as a part of its own",
        ),
    ],
)
def test_malformed_tables_are_refused(rows: list[dict[str, Any]], message: str) -> None:
    assert refusal(rows) == message


# endregion

# region Round trips

PART_AFTER_AN_EMPTY_ACCOLADE = [
    {"part": "X", "page": "1", "acc": "1", "mn": "1", "ts": "4/4"},
    {"part": "Y", "page": "1", "acc": "2", "mn": "2"},
]


def test_a_part_beginning_on_an_accolade_without_measures_is_written() -> None:
    table = SkeletonTable.from_rows(PART_AFTER_AN_EMPTY_ACCOLADE)

    assert [(row["part"], row["acc"], row["mn"]) for row in table.expand()] == [
        ("X", 1, 1),
        ("Y", 1, None),
        ("Y", 2, 2),
    ]
    assert table.to_rows() == [
        {"part": "X", "page": "1", "acc": 1, "mn": 1, "ts": "4/4"},
        {"part": "Y", "page": "1", "acc": 2, "mn": 2},
    ]


TABLES = {
    "sample": sample_rows,
    "pages_only": lambda: PAGES_ONLY,
    "pages_and_accolades": lambda: PAGES_AND_ACCOLADES,
    "with_pieces": lambda: WITH_PIECES,
    "roman": lambda: ROMAN,
    "flow": lambda: FLOW,
    "part_after_an_empty_accolade": lambda: PART_AFTER_AN_EMPTY_ACCOLADE,
    "pieces_and_empty_pages": lambda: PIECES_AND_EMPTY_PAGES,
}


@pytest.mark.parametrize("name", list(TABLES))
def test_to_rows_is_a_fixpoint_and_expands_back(name: str) -> None:
    table = quietly(TABLES[name]())
    rows = table.to_rows()

    with warnings.catch_warnings():
        warnings.simplefilter("error")
        again = SkeletonTable.from_rows(rows)
        expanded = SkeletonTable.expand_rows(rows)

    assert again == table
    assert again.to_rows() == rows
    assert expanded == table.expand()


@pytest.mark.parametrize("name", list(TABLES))
def test_every_table_comes_back_from_its_timeline(name: str) -> None:
    table = quietly(TABLES[name]())
    root = table.create_timeline()
    timed = any(row.get("ts") is not None for row in table.expand())

    back = SkeletonTable.from_timeline(
        root, table.create_measure_maps() if timed else None
    )

    assert back == table


# endregion
