"""A coordinate cell names its own axis.

Validation logic is documented in ``tests/core/README.md`` under
"test_coordinate_cell.py"; every expectation here is an exact value.
"""

from __future__ import annotations

from fractions import Fraction

import pyarrow as pa
import pytest
from timetoshare.tables import COORDINATE_TYPE, NUMBER_TYPE

from timetoalign.core import time as time_module
from timetoalign.core.time import (
    COORDINATE_CELL_TYPE,
    PACKAGE_COORDINATE_CELL_TYPE,
    PACKAGE_NUMBER_TYPE,
    RATIONAL_STRUCT_TYPE,
    Coordinate,
    Duration,
    axis_coordinate_cells,
    cell_coordinate,
    cells_from_package,
    coordinate_cells,
    in_lowest_terms,
    number_cell,
    numbers_from_package,
    package_cells,
    package_numbers,
)

SPELLED_OUT = pa.struct(
    [
        pa.field("value", pa.float64()),
        pa.field("numerator", pa.int64()),
        pa.field("denominator", pa.int64()),
        pa.field("unit", pa.string()),
        pa.field("number_type", pa.string()),
    ]
)

COORDINATES = [
    Coordinate(Fraction(1, 3), "quarters"),
    None,
    Coordinate(0.1, "seconds"),
    Coordinate(139776, "samples"),
    Coordinate(Fraction(2, 3), "quarters"),
]

EXPECTED_CELLS = [
    {
        "value": 0.3333333333333333,
        "numerator": 1,
        "denominator": 3,
        "unit": "quarters",
        "number_type": "fraction",
    },
    None,
    {
        "value": 0.1,
        "numerator": 3602879701896397,
        "denominator": 36028797018963968,
        "unit": "seconds",
        "number_type": "float",
    },
    {
        "value": 139776.0,
        "numerator": 139776,
        "denominator": 1,
        "unit": "samples",
        "number_type": "int",
    },
    {
        "value": 0.6666666666666666,
        "numerator": 2,
        "denominator": 3,
        "unit": "quarters",
        "number_type": "fraction",
    },
]


class TestCellType:
    def test_the_cell_type_is_spelled_out(self) -> None:
        assert COORDINATE_CELL_TYPE == SPELLED_OUT


class TestCoordinateCells:
    def test_each_cell_holds_both_sides_on_its_own_axis(self) -> None:
        cells = coordinate_cells(COORDINATES)
        assert cells.type == COORDINATE_CELL_TYPE
        assert cells.to_pylist() == EXPECTED_CELLS

    def test_a_duration_makes_the_cell_of_its_value(self) -> None:
        cells = coordinate_cells([Duration(Fraction(1, 3), "quarters")])
        assert cells.to_pylist() == [EXPECTED_CELLS[0]]

    def test_empty_input_gives_an_empty_column(self) -> None:
        cells = coordinate_cells([])
        assert cells.type == COORDINATE_CELL_TYPE
        assert len(cells) == 0


class TestAxisCoordinateCells:
    def test_integers_on_a_samples_axis(self) -> None:
        cells = axis_coordinate_cells([0, None, 44100], unit="samples")
        assert cells.type == COORDINATE_CELL_TYPE
        assert cells.to_pylist() == [
            {
                "value": 0.0,
                "numerator": 0,
                "denominator": 1,
                "unit": "samples",
                "number_type": "int",
            },
            None,
            {
                "value": 44100.0,
                "numerator": 44100,
                "denominator": 1,
                "unit": "samples",
                "number_type": "int",
            },
        ]

    def test_a_float_axis_fills_the_ratio(self) -> None:
        cells = axis_coordinate_cells([0.25], unit="seconds", number_type="float")
        assert cells.to_pylist() == [
            {
                "value": 0.25,
                "numerator": 1,
                "denominator": 4,
                "unit": "seconds",
                "number_type": "float",
            }
        ]


def _quarters(numerator: int, denominator: int) -> dict[str, object]:
    return {
        "value": numerator / denominator,
        "numerator": numerator,
        "denominator": denominator,
        "unit": "quarters",
        "number_type": "fraction",
    }


class TestNumberStructColumns:
    NUMBERS = [
        {"value": 0.75, "numerator": 3, "denominator": 4},
        None,
        {"value": 0.5, "numerator": 2, "denominator": 4},
    ]
    # Memory holds one spelling of a value: 2/4 is held as 1/2.
    EXPECTED = [_quarters(3, 4), None, _quarters(1, 2)]

    def _column(self) -> pa.StructArray:
        return pa.array(self.NUMBERS, type=RATIONAL_STRUCT_TYPE)

    def test_a_struct_column_keeps_its_cells(self) -> None:
        cells = axis_coordinate_cells(self._column(), unit="quarters")
        assert cells.type == COORDINATE_CELL_TYPE
        assert cells.to_pylist() == self.EXPECTED

    def test_the_per_row_reader_gives_the_same_cells(self) -> None:
        cells = axis_coordinate_cells(self.NUMBERS, unit="quarters")
        assert cells.to_pylist() == self.EXPECTED

    def test_a_slice_gives_the_cells_of_its_own_rows(self) -> None:
        # Row 0 is dropped by the slice; row 2 is null with numbers underneath.
        column = pa.StructArray.from_arrays(
            [
                pa.array([9.0, 0.75, 7.0, 0.5]),
                pa.array([9, 3, 7, 2]),
                pa.array([1, 4, 1, 4]),
            ],
            fields=list(RATIONAL_STRUCT_TYPE),
            mask=pa.array([False, False, True, False]),
        ).slice(1)
        cells = axis_coordinate_cells(column, unit="quarters")
        assert cells.to_pylist() == self.EXPECTED

    def test_a_chunked_column_gives_the_cells_of_all_chunks(self) -> None:
        column = pa.chunked_array(
            [self._column().slice(0, 1), self._column().slice(1)],
            type=RATIONAL_STRUCT_TYPE,
        )
        cells = axis_coordinate_cells(column, unit="quarters")
        assert cells.to_pylist() == self.EXPECTED

    def test_no_cell_is_encoded_one_by_one(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        def refuse(*_args: object, **_kwargs: object) -> None:
            raise AssertionError("a struct column was read cell by cell")

        monkeypatch.setattr(time_module, "number_cell", refuse)
        cells = axis_coordinate_cells(self._column(), unit="quarters")
        assert cells.to_pylist() == self.EXPECTED

    def test_a_cell_missing_its_ratio_mirrors_its_float(self) -> None:
        column = pa.array(
            [{"value": 0.5, "numerator": None, "denominator": None}],
            type=RATIONAL_STRUCT_TYPE,
        )
        cells = axis_coordinate_cells(column, unit="seconds")
        assert cells.to_pylist() == [
            {
                "value": 0.5,
                "numerator": 1,
                "denominator": 2,
                "unit": "seconds",
                "number_type": "float",
            }
        ]


class TestLowestTerms:
    def test_a_number_column_is_held_in_lowest_terms(self) -> None:
        column = pa.array(
            [
                {"value": 0.5, "numerator": 2, "denominator": 4},
                {"value": -1.5, "numerator": 6, "denominator": -4},
                {"value": 0.0, "numerator": 0, "denominator": 5},
                {"value": 3.0, "numerator": 3, "denominator": 1},
                None,
                {"value": 0.5, "numerator": None, "denominator": None},
            ],
            RATIONAL_STRUCT_TYPE,
        )
        reduced = in_lowest_terms(column)
        assert reduced.type == RATIONAL_STRUCT_TYPE
        assert reduced.to_pylist() == [
            {"value": 0.5, "numerator": 1, "denominator": 2},
            {"value": -1.5, "numerator": -3, "denominator": 2},
            {"value": 0.0, "numerator": 0, "denominator": 1},
            {"value": 3.0, "numerator": 3, "denominator": 1},
            None,
            {"value": 0.5, "numerator": None, "denominator": None},
        ]

    def test_a_cell_column_keeps_its_axis(self) -> None:
        cells = pa.array(
            [
                _quarters(2, 4),
                {
                    "value": 0.25,
                    "numerator": 1,
                    "denominator": 4,
                    "unit": "seconds",
                    "number_type": "float",
                },
            ],
            COORDINATE_CELL_TYPE,
        )
        reduced = in_lowest_terms(cells)
        assert reduced.type == COORDINATE_CELL_TYPE
        assert reduced.to_pylist() == [
            _quarters(1, 2),
            {
                "value": 0.25,
                "numerator": 1,
                "denominator": 4,
                "unit": "seconds",
                "number_type": "float",
            },
        ]

    def test_a_slice_reduces_its_own_rows(self) -> None:
        column = pa.array(
            [_quarters(9, 3), _quarters(2, 4), _quarters(6, 4)],
            COORDINATE_CELL_TYPE,
        ).slice(1)
        assert in_lowest_terms(column).to_pylist() == [
            _quarters(1, 2),
            _quarters(3, 2),
        ]

    def test_a_cell_given_whole_is_reduced(self) -> None:
        assert number_cell({"value": 0.5, "numerator": 2, "denominator": 4}) == {
            "value": 0.5,
            "numerator": 1,
            "denominator": 2,
        }
        assert number_cell({"value": -1.5, "numerator": 6, "denominator": -4}) == {
            "value": -1.5,
            "numerator": -3,
            "denominator": 2,
        }


class TestCellCoordinate:
    def test_reading_back_keeps_value_and_number_type(self) -> None:
        cells = coordinate_cells(COORDINATES).to_pylist()
        read = [cell_coordinate(cell) for cell in cells]
        assert read == COORDINATES
        assert [type(c.value) if c is not None else None for c in read] == [
            Fraction,
            None,
            float,
            int,
            Fraction,
        ]

    def test_a_duration_is_read_as_one(self) -> None:
        duration = cell_coordinate(EXPECTED_CELLS[2], Duration)
        assert isinstance(duration, Duration)
        assert duration == Duration(0.1, "seconds")

    def test_a_null_cell_reads_none(self) -> None:
        assert cell_coordinate(None) is None

    def test_a_cell_without_axis_is_refused(self) -> None:
        cell = {**EXPECTED_CELLS[0], "unit": None}
        with pytest.raises(ValueError, match="names no unit or number type"):
            cell_coordinate(cell)

    def test_a_cell_read_twice_reads_the_same(self) -> None:
        cells = coordinate_cells(COORDINATES).to_pylist()
        first = [cell_coordinate(cell) for cell in cells]
        again = [cell_coordinate(cell) for cell in cells]
        assert again == first == COORDINATES
        assert [type(c.value) for c in again if c is not None] == [
            type(c.value) for c in first if c is not None
        ]

    @pytest.mark.parametrize(
        ("key", "name", "refusal"),
        [
            ("unit", "bars", "'bars' is not a valid TimeUnit"),
            ("number_type", "decimal", "'decimal' is not a valid NumberType"),
        ],
    )
    def test_an_unknown_name_is_refused_every_time(
        self, key: str, name: str, refusal: str
    ) -> None:
        cell = {**EXPECTED_CELLS[0], key: name}
        for _ in range(2):
            with pytest.raises(ValueError, match=refusal):
                cell_coordinate(cell)


PACKAGE_NUMBER_SPELLED_OUT = pa.struct(
    [
        pa.field("numerator", pa.int64()),
        pa.field("denominator", pa.int64()),
        pa.field("value", pa.float64()),
    ]
)

PACKAGE_CELLS = [
    {
        "numerator": 1,
        "denominator": 3,
        "value": None,
        "unit": "quarters",
        "number_type": "fraction",
    },
    None,
    {
        "numerator": None,
        "denominator": None,
        "value": 0.1,
        "unit": "seconds",
        "number_type": "float",
    },
    {
        "numerator": 139776,
        "denominator": None,
        "value": None,
        "unit": "samples",
        "number_type": "int",
    },
    {
        "numerator": 2,
        "denominator": 3,
        "value": None,
        "unit": "quarters",
        "number_type": "fraction",
    },
]


def _package_cell(
    numerator: int | None,
    denominator: int | None,
    value: float | None,
    number_type: str | None = "int",
    unit: str | None = "samples",
) -> dict:
    return {
        "numerator": numerator,
        "denominator": denominator,
        "value": value,
        "unit": unit,
        "number_type": number_type,
    }


class TestPackageForm:
    def test_the_types_are_spelled_out_and_timetoshares(self) -> None:
        assert PACKAGE_NUMBER_TYPE == PACKAGE_NUMBER_SPELLED_OUT
        assert PACKAGE_COORDINATE_CELL_TYPE == pa.struct(
            [
                *PACKAGE_NUMBER_SPELLED_OUT,
                pa.field("unit", pa.string()),
                pa.field("number_type", pa.string()),
            ]
        )
        assert PACKAGE_NUMBER_TYPE == NUMBER_TYPE
        assert PACKAGE_COORDINATE_CELL_TYPE == COORDINATE_TYPE

    def test_each_number_is_written_once(self) -> None:
        written = package_cells(coordinate_cells(COORDINATES))
        assert written.type == PACKAGE_COORDINATE_CELL_TYPE
        assert written.to_pylist() == PACKAGE_CELLS

    def test_a_fraction_keeps_its_denominator_one(self) -> None:
        cells = coordinate_cells([Coordinate(Fraction(4), "quarters")])
        assert package_cells(cells).to_pylist() == [
            _package_cell(4, 1, None, "fraction", "quarters")
        ]

    def test_reading_back_fills_both_sides(self) -> None:
        cells = coordinate_cells(COORDINATES)
        read = cells_from_package(package_cells(cells))
        assert read.type == COORDINATE_CELL_TYPE
        assert read.equals(cells)
        assert read.to_pylist() == EXPECTED_CELLS

    def test_a_slice_reads_its_own_rows(self) -> None:
        written = pa.array(PACKAGE_CELLS, PACKAGE_COORDINATE_CELL_TYPE)
        assert cells_from_package(written.slice(2)).to_pylist() == EXPECTED_CELLS[2:]

    def test_members_are_read_by_name(self) -> None:
        reordered = pa.struct(
            [PACKAGE_COORDINATE_CELL_TYPE.field(i) for i in (4, 2, 3, 0, 1)]
        )
        written = pa.array(PACKAGE_CELLS, reordered)
        assert cells_from_package(written).to_pylist() == EXPECTED_CELLS

    def test_the_first_wrong_cell_is_named_exactly(self) -> None:
        written = pa.array(
            [None, _package_cell(3, 1, None)], PACKAGE_COORDINATE_CELL_TYPE
        )
        with pytest.raises(ValueError) as raised:
            cells_from_package(written, where="Test")
        assert str(raised.value) == (
            "Test row 1: the int cell (numerator, denominator, value) holds "
            "(3, 1, null), where an int is (n, null, null), a fraction "
            "(n, d >= 1, null) and a float (null, null, x) with x finite"
        )

    @pytest.mark.parametrize(
        ("cell", "problem"),
        [
            (
                _package_cell(3, None, 3.0),
                "the int cell (numerator, denominator, value) holds (3, null, 3.0)",
            ),
            (
                _package_cell(1, None, None, "fraction"),
                "the fraction cell (numerator, denominator, value) holds (1, null, null)",
            ),
            (
                _package_cell(1, 0, None, "fraction"),
                "the fraction cell (numerator, denominator, value) holds (1, 0, null)",
            ),
            (
                _package_cell(1, 2, 0.5, "fraction"),
                "the fraction cell (numerator, denominator, value) holds (1, 2, 0.5)",
            ),
            (
                _package_cell(1, 2, 0.5, "float"),
                "the float cell (numerator, denominator, value) holds (1, 2, 0.5)",
            ),
            (
                _package_cell(None, None, float("inf"), "float"),
                "the float cell (numerator, denominator, value) holds (null, null, inf)",
            ),
            (
                _package_cell(None, None, None, "float"),
                "the float cell (numerator, denominator, value) holds (null, null, null)",
            ),
            (
                _package_cell(3, None, None, "decimal"),
                "its number type is 'decimal', not 'int', 'fraction' or 'float'",
            ),
            (
                _package_cell(3, None, None, None),
                "its number type is None, not 'int', 'fraction' or 'float'",
            ),
            (_package_cell(3, None, None, "int", None), "it names no unit"),
        ],
        ids=[
            "int_with_value",
            "fraction_without_denominator",
            "fraction_denominator_zero",
            "fraction_with_value",
            "float_with_ratio",
            "float_infinite",
            "float_without_value",
            "unknown_type",
            "no_type",
            "no_unit",
        ],
    )
    def test_a_cell_not_as_its_number_type_says_is_refused(
        self, cell: dict, problem: str
    ) -> None:
        written = pa.array([cell], PACKAGE_COORDINATE_CELL_TYPE)
        with pytest.raises(ValueError) as raised:
            cells_from_package(written, where="Test")
        message = str(raised.value)
        if problem.startswith("the "):
            problem += (
                ", where an int is (n, null, null), a fraction (n, d >= 1, null) "
                "and a float (null, null, x) with x finite"
            )
        assert message == f"Test row 0: {problem}"

    def test_a_fraction_is_written_as_memory_holds_it(self) -> None:
        memory = pa.array(
            [
                {"value": 0.5, "numerator": 2, "denominator": 4},
                {"value": -1.5, "numerator": -6, "denominator": 4},
                {"value": 0.0, "numerator": 0, "denominator": 5},
                {"value": 3.0, "numerator": 3, "denominator": 1},
                {"value": 0.5, "numerator": 1, "denominator": 2},
                None,
            ],
            RATIONAL_STRUCT_TYPE,
        )
        number_types = pa.array(
            ["fraction", "fraction", "fraction", "int", "float", None]
        )
        assert package_numbers(memory, number_types).to_pylist() == [
            {"numerator": 2, "denominator": 4, "value": None},
            {"numerator": -6, "denominator": 4, "value": None},
            {"numerator": 0, "denominator": 5, "value": None},
            {"numerator": 3, "denominator": None, "value": None},
            {"numerator": None, "denominator": None, "value": 0.5},
            None,
        ]

    def test_an_unreduced_fraction_reads_as_its_reduced_form(self) -> None:
        unreduced = pa.array(
            [
                _package_cell(n, d, None, "fraction", "quarters")
                for n, d in ((2, 4), (-2, 4), (0, 2), (-6, 4))
            ],
            PACKAGE_COORDINATE_CELL_TYPE,
        )
        reduced = pa.array(
            [
                _package_cell(n, d, None, "fraction", "quarters")
                for n, d in ((1, 2), (-1, 2), (0, 1), (-3, 2))
            ],
            PACKAGE_COORDINATE_CELL_TYPE,
        )
        read = cells_from_package(unreduced)
        assert read.to_pylist() == [
            {
                "value": value,
                "numerator": numerator,
                "denominator": denominator,
                "unit": "quarters",
                "number_type": "fraction",
            }
            for value, numerator, denominator in (
                (0.5, 1, 2),
                (-0.5, -1, 2),
                (0.0, 0, 1),
                (-1.5, -3, 2),
            )
        ]
        assert read.equals(cells_from_package(reduced))
        assert [cell_coordinate(cell) for cell in read.to_pylist()] == [
            Coordinate(Fraction(1, 2), "quarters"),
            Coordinate(Fraction(-1, 2), "quarters"),
            Coordinate(Fraction(0), "quarters"),
            Coordinate(Fraction(-3, 2), "quarters"),
        ]

    def test_reduced_fractions_are_read(self) -> None:
        written = pa.array(
            [
                _package_cell(n, d, None, "fraction", "quarters")
                for n, d in ((-1, 2), (0, 1), (4, 1))
            ],
            PACKAGE_COORDINATE_CELL_TYPE,
        )
        read = cells_from_package(written)
        assert [cell_coordinate(cell) for cell in read.to_pylist()] == [
            Coordinate(Fraction(-1, 2), "quarters"),
            Coordinate(Fraction(0), "quarters"),
            Coordinate(Fraction(4), "quarters"),
        ]

    def test_a_fractions_float_is_correctly_rounded(self) -> None:
        numerator = 1152921504606847009  # past 2**53
        assert float(numerator) / 3.0 == 3.843071682022823e17
        written = pa.array(
            [{"numerator": numerator, "denominator": 3, "value": None}],
            PACKAGE_NUMBER_TYPE,
        )
        read = numbers_from_package(written, pa.array(["fraction"]))
        assert read.to_pylist() == [
            {"value": 3.843071682022824e17, "numerator": numerator, "denominator": 3}
        ]
        assert read.to_pylist()[0]["value"] == float(Fraction(numerator, 3))

    def test_no_cell_is_converted_one_by_one(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        def refuse(*_args: object, **_kwargs: object) -> None:
            raise AssertionError("a cell was converted one by one")

        cells = coordinate_cells(COORDINATES * 200)
        monkeypatch.setattr(time_module, "number_cell", refuse)
        assert cells_from_package(package_cells(cells)).equals(cells)
