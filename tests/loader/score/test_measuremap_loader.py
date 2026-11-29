"""MeasureMapLoader Tests: Validation and Cross-Validation.

This module tests the MeasureMapLoader implementation, including:
1. JSON parsing and expansion
2. Validation rules (MC unique, qstamp monotonic, next valid)
3. Cross-validation against Ms3Loader (measures.tsv gold standard)

ZERO TOLERANCE VALIDATION POLICY:
- EXACT counts required (no tolerances)
- Every mismatch must be investigated
- Gold standard is authoritative
"""

from __future__ import annotations

import json
import warnings
from fractions import Fraction
from pathlib import Path

import pyarrow as pa
import pytest

from tests.loader.minting import named_flow_control
from timetoalign.testdata import ensure_data
from timetoalign.timelines import MeasureMap

SCORE_DATA_DIR = ensure_data("score")
BEETHOVEN_WOO71_DIR = SCORE_DATA_DIR / "beethoven_woo71"
BEETHOVEN_MM_JSON = BEETHOVEN_WOO71_DIR / "WoO71.measures.mm.json"
BEETHOVEN_MEASURES_TSV = BEETHOVEN_WOO71_DIR / "WoO71.measures.tsv"
BEETHOVEN_UNFOLDED_TSV = BEETHOVEN_WOO71_DIR / "WoO71_unfolded.measures.tsv"

FLOW_CONTROL_DIR = SCORE_DATA_DIR / "flow_control" / "flow_only"
FLOW_MM_JSON = (
    FLOW_CONTROL_DIR / "out_of_the_flow_experience-flow_only.measures.mm.json"
)

# Gold standard counts (verified from specimen files):
# - WoO71.measures.mm.json: 397 entries (MC 1-397, folded)
# - WoO71.measures.tsv: 397 data rows (folded, header excluded)
# - WoO71_unfolded.measures.tsv: 505 data rows (unfolded, header excluded)
BEETHOVEN_FOLDED_MEASURES = 397  # Exact count from mm.json
BEETHOVEN_UNFOLDED_MEASURES = 505  # Exact count from unfolded TSV


def specimens_available() -> bool:
    """Check if specimen files are available."""
    return BEETHOVEN_MM_JSON.exists() and BEETHOVEN_MEASURES_TSV.exists()


@pytest.fixture
def measuremap_loader():
    """Get MeasureMapLoader."""
    from timetoalign.loader.score import MeasureMapLoader

    return MeasureMapLoader()


@pytest.fixture
def tsv_loader():
    """Get Ms3Loader if ms3 is available."""
    try:
        from timetoalign.loader.score import Ms3Loader

        return Ms3Loader()
    except ImportError:
        pytest.skip("Ms3Loader requires ms3. Install with: pip install ms3")


class TestMeasureMapLoaderBasic:
    """Basic functionality tests for MeasureMapLoader."""

    def test_loader_exists(self):
        """MeasureMapLoader is importable."""
        from timetoalign.loader.score import MeasureMapLoader

        assert MeasureMapLoader is not None

    def test_loader_init(self, measuremap_loader):
        """Loader initializes correctly."""
        assert measuremap_loader.unit.value == "quarters"

    def test_file_without_nominal_length_names_path_and_first_row(
        self, measuremap_loader, tmp_path: Path
    ) -> None:
        path = tmp_path / "no_nominal.mm.json"
        path.write_text(
            json.dumps([{"number": 1, "actual_length": 3}]), encoding="utf-8"
        )
        with pytest.raises(ValueError, match=r"no_nominal\.mm\.json.*row 1"):
            measuremap_loader.load(path)

    @pytest.mark.skipif(not specimens_available(), reason="Specimen files not found")
    def test_load_beethoven_mm_json(self, measuremap_loader):
        """Load Beethoven WoO71 MeasureMap JSON."""
        measuremap_loader.load(BEETHOVEN_MM_JSON)
        assert len(measuremap_loader.store.measures) == BEETHOVEN_FOLDED_MEASURES

    @pytest.mark.skipif(not specimens_available(), reason="Specimen files not found")
    def test_beethoven_folded_count_exact(self, measuremap_loader):
        """Beethoven WoO71 MeasureMap has exactly 397 measures.

        Gold standard: WoO71.measures.mm.json contains MC 1-397.
        This count is verified against the source file.
        """
        measuremap_loader.load(BEETHOVEN_MM_JSON)
        actual_count = len(measuremap_loader.store.measures)
        assert actual_count == BEETHOVEN_FOLDED_MEASURES, (
            f"Folded measure count mismatch: got {actual_count}, "
            f"expected {BEETHOVEN_FOLDED_MEASURES}"
        )


class TestMeasureMapExpansion:
    """Tests for MeasureMap compression/expansion logic."""

    def test_expand_minimal_compressed(self, measuremap_loader):
        """Expand a minimally compressed MeasureMap."""
        # Minimal compressed: just time signature and final MN
        compressed = [
            {"time_signature": "4/4"},  # First bar, defaults fill in
            {"number": 10},  # 10 bars total
        ]
        expanded = MeasureMap.expand_rows(compressed)

        assert len(expanded) == 10
        assert expanded[0]["count"] == 1
        assert expanded[0]["time_signature"] == "4/4"
        assert [row["number"] for row in expanded] == list(range(1, 11))
        assert expanded[-1]["count"] == 10

    def test_expand_with_anacrusis(self, measuremap_loader):
        """Expand MeasureMap with anacrusis (pickup measure)."""
        compressed = [
            {"time_signature": "2/4", "actual_length": 1.0, "number": 0},  # Anacrusis
            {"number": 1},  # M1
            {"number": 2},  # M2
        ]
        expanded = MeasureMap.expand_rows(compressed)

        assert len(expanded) == 3
        assert expanded[0]["number"] == 0  # Anacrusis
        assert expanded[0]["actual_length"] == Fraction(1)  # Half bar
        assert expanded[0]["qstamp"] == Fraction(0)
        assert expanded[1]["qstamp"] == Fraction(1)  # After anacrusis

    def test_expand_with_repeat(self, measuremap_loader):
        """Expand MeasureMap with repeat markers."""
        compressed = [
            {"time_signature": "4/4"},
            {"start_repeat": True},  # ||:
            {},
            {"end_repeat": True, "next": [2, 5]},  # :||
            {},  # After repeat
        ]
        expanded = MeasureMap.expand_rows(compressed)

        assert len(expanded) == 5
        assert expanded[1]["start_repeat"] is True
        assert expanded[3]["end_repeat"] is True
        assert expanded[3]["next"] == [2, 5]


class TestMeasureMapValidation:
    """Tests for MeasureMap validation rules."""

    def test_validate_mc_unique(self, measuremap_loader):
        """MC values must be unique."""
        expanded = [
            {"count": 1, "qstamp": Fraction(0), "next": [2]},
            {"count": 1, "qstamp": Fraction(4), "next": [-1]},  # Duplicate!
        ]

        with pytest.raises(ValueError, match="Duplicate MC"):
            measuremap_loader._validate_measuremap(expanded)

    def test_validate_qstamp_monotonic(self, measuremap_loader):
        """qstamp values must be monotonically increasing."""
        expanded = [
            {"count": 1, "qstamp": Fraction(4), "next": [2]},  # Starts at 4
            {"count": 2, "qstamp": Fraction(2), "next": [-1]},  # Goes back to 2!
        ]

        with pytest.raises(ValueError, match="not monotonic"):
            measuremap_loader._validate_measuremap(expanded)

    def test_validate_next_references(self, measuremap_loader):
        """next field must reference valid MCs or -1."""
        expanded = [
            {"count": 1, "qstamp": Fraction(0), "next": [2]},
            {"count": 2, "qstamp": Fraction(4), "next": [99]},  # Invalid ref!
        ]

        with pytest.raises(ValueError, match="invalid next MC"):
            measuremap_loader._validate_measuremap(expanded)


@pytest.mark.skipif(not specimens_available(), reason="Specimen files not found")
class TestMeasureMapCrossValidation:
    """Cross-validation: MeasureMapLoader vs Ms3Loader.

    Per ZERO TOLERANCE VALIDATION POLICY:
    - EXACT counts required
    - EXACT MC sequence match
    - EXACT qstamp values match
    - EXACT durations match
    """

    def test_measure_count_match(self, measuremap_loader, tsv_loader):
        """Both loaders return same number of folded measures."""
        measuremap_loader.load(BEETHOVEN_MM_JSON)
        tsv_loader.load(BEETHOVEN_MEASURES_TSV)

        mm_count = len(measuremap_loader.store.measures)
        tsv_count = len(tsv_loader.store.measures)

        # Note: TSV may have different count due to format differences
        # Both should match the gold standard: 397 folded measures
        assert mm_count == BEETHOVEN_FOLDED_MEASURES, (
            f"MeasureMapLoader returned {mm_count} measures, "
            f"expected {BEETHOVEN_FOLDED_MEASURES}"
        )
        assert tsv_count == BEETHOVEN_FOLDED_MEASURES, (
            f"Ms3Loader returned {tsv_count} measures, "
            f"expected {BEETHOVEN_FOLDED_MEASURES}"
        )

    def test_mc_sequence_match(self, measuremap_loader, tsv_loader):
        """MC values match between loaders."""
        measuremap_loader.load(BEETHOVEN_MM_JSON)
        tsv_loader.load(BEETHOVEN_MEASURES_TSV)

        mm_measures = measuremap_loader.store.measures
        tsv_measures = tsv_loader.store.measures

        # Get MC columns
        mm_mc = mm_measures._table.column("mc").to_pylist()
        tsv_mc = tsv_measures._table.column("mc").to_pylist()

        # Compare overlap (both should cover same MC range)
        mm_mc_set = set(mm_mc)
        tsv_mc_set = set(tsv_mc)

        # Both should start at MC 1
        assert min(mm_mc) == 1, f"MeasureMap MC should start at 1, got {min(mm_mc)}"
        assert min(tsv_mc) == 1, f"TSV MC should start at 1, got {min(tsv_mc)}"

        # MCs in both should match exactly
        common = mm_mc_set & tsv_mc_set
        assert len(common) == len(mm_mc_set), (
            f"MC mismatch: MeasureMap has {len(mm_mc_set)} MCs, "
            f"TSV has {len(tsv_mc_set)} MCs, common: {len(common)}"
        )

    def test_flow_control_summary_match(self, measuremap_loader, tsv_loader):
        """Flow control summary matches between loaders."""
        measuremap_loader.load(BEETHOVEN_MM_JSON)
        tsv_loader.load(BEETHOVEN_MEASURES_TSV)

        mm_summary = measuremap_loader.store.measures.get_flow_control_summary()
        tsv_summary = tsv_loader.store.measures.get_flow_control_summary()

        # Both should detect repeats
        assert mm_summary["has_repeats"] == tsv_summary["has_repeats"], (
            f"Repeat detection mismatch: "
            f"MeasureMap={mm_summary['has_repeats']}, TSV={tsv_summary['has_repeats']}"
        )


class TestMeasureDataSchema:
    """Tests for the enhanced MeasureData schema."""

    def test_schema_has_flow_control_fields(self):
        """MeasureData schema includes flow control fields."""
        from timetoalign.core import TimeUnit
        from timetoalign.loader.score.stores import MeasureData

        schema = MeasureData.get_schema(TimeUnit.quarters)
        field_names = [f.name for f in schema]

        assert "start_repeat" in field_names
        assert "end_repeat" in field_names
        assert "next" in field_names
        assert "volta" in field_names
        assert "breaks" in field_names

    def test_schema_has_identity_fields(self):
        """MeasureData schema includes identity fields."""
        from timetoalign.core import TimeUnit
        from timetoalign.loader.score.stores import MeasureData

        schema = MeasureData.get_schema(TimeUnit.quarters)
        field_names = [f.name for f in schema]

        assert "mc" in field_names
        assert "mn" in field_names
        assert "mn_int" in field_names
        assert "mm_id" in field_names

    def test_flow_control_summary(self):
        """get_flow_control_summary works correctly."""
        from timetoalign.core.time import coordinate_to_struct
        from timetoalign.loader.score.stores import MeasureData

        # Use coordinate_to_struct for temporal fields (schema expects struct type)
        rows = [
            {
                "mc": 1,
                "mn": "1",
                "start": coordinate_to_struct(0.0),
                "duration": coordinate_to_struct(4.0),
                "start_repeat": False,
                "end_repeat": False,
            },
            {
                "mc": 2,
                "mn": "2",
                "start": coordinate_to_struct(4.0),
                "duration": coordinate_to_struct(4.0),
                "start_repeat": True,
                "end_repeat": False,
            },
            {
                "mc": 3,
                "mn": "3",
                "start": coordinate_to_struct(8.0),
                "duration": coordinate_to_struct(4.0),
                "start_repeat": False,
                "end_repeat": True,
            },
        ]
        data = MeasureData.from_dicts(rows)
        summary = data.get_flow_control_summary()

        assert summary["total_measures"] == 3
        assert summary["repeat_starts"] == 1
        assert summary["repeat_ends"] == 1
        assert summary["has_repeats"] is True


@pytest.mark.skipif(not FLOW_MM_JSON.exists(), reason="Flow control specimen not found")
class TestFlowControlSpecimen:
    """Tests using the flow_control specimen (complex flow control)."""

    def test_load_flow_control_mm(self, measuremap_loader):
        """Load complex flow control MeasureMap."""
        measuremap_loader.load(FLOW_MM_JSON)
        measures = measuremap_loader.store.measures

        assert len(measures) == 15  # flow_only specimen has exactly 15 measures
        summary = measures.get_flow_control_summary()
        assert summary["has_repeats"], "Flow control specimen should have repeats"


class TestVoltaBrackets:
    """A bracket states one pass or several; the loader keeps what the file states."""

    @staticmethod
    def _rows(first: object, second: object) -> list[dict[str, object]]:
        """Four 4/4 measures, the last two under brackets closed by repeat signs."""
        return [
            {"count": 1, "time_signature": "4/4"},
            {"count": 3, "end_repeat": True, "volta": first},
            {"count": 4, "end_repeat": True, "volta": second},
        ]

    @staticmethod
    def _loaded(tmp_path: Path, rows: list[dict[str, object]]):
        from timetoalign.loader.score import MeasureMapLoader

        path = tmp_path / "brackets.mm.json"
        path.write_text(json.dumps(rows), encoding="utf-8")
        return MeasureMapLoader(seed=1).load(path)

    def test_a_bracket_for_several_passes_reaches_the_timeline(self, tmp_path):
        loader = self._loaded(tmp_path, self._rows([1, 3], [2]))

        assert [bar["volta"] for bar in loader.expanded_data] == [
            None,
            None,
            [1, 3],
            [2],
        ]
        table = loader.store.measures.table
        assert table.column("volta").to_pylist() == [None, None, None, None]
        assert table.column("volta_list").to_pylist() == [None, None, [1, 3], [2]]
        summary = loader.store.measures.get_flow_control_summary()
        assert (summary["has_voltas"], summary["voltas"]) == (True, {1, 2, 3})

        timeline = loader.create_timeline()
        assert [measure.volta for measure in timeline.measure_map] == [
            None,
            None,
            (1, 3),
            (2,),
        ]
        assert [row.get("volta") for row in timeline.measure_map.to_rows()] == [
            None,
            [1, 3],
            [2],
        ]
        assert named_flow_control(timeline.flow_control.to_dict(), 1) == [
            {
                "id": "jump_1",
                "role": "jump",
                "coordinate": [8, 1],
                "targets": [
                    {"by": [0, 1], "passes": [1, 3], "manifestation": "volta"},
                    {"to": "jump_target_1", "passes": [2], "manifestation": "volta"},
                ],
            },
            {
                "id": "break_1",
                "role": "break",
                "coordinate": [12, 1],
                "manifestation": "volta",
            },
            {
                "id": "jump_2",
                "role": "jump",
                "coordinate": [12, 1],
                "targets": [{"repeat_count": 1, "manifestation": "repeat_end"}],
            },
            {
                "id": "jump_target_1",
                "role": "jump_target",
                "coordinate": [12, 1],
                "manifestation": "volta",
            },
            {
                "id": "jump_3",
                "role": "jump",
                "coordinate": [16, 1],
                "targets": [
                    {"repeat_count": 1, "reset": False, "manifestation": "repeat_end"}
                ],
            },
        ]

    def test_a_number_is_never_read_as_a_list(self, tmp_path):
        loader = self._loaded(tmp_path, self._rows(1, 2))

        table = loader.store.measures.table
        assert table.column("volta").to_pylist() == [None, None, 1, 2]
        assert table.column("volta_list").to_pylist() == [None, None, None, None]
        timeline = loader.create_timeline()
        assert [measure.volta for measure in timeline.measure_map] == [None, None, 1, 2]
        assert [row.get("volta") for row in timeline.measure_map.to_rows()] == [
            None,
            1,
            2,
        ]
        first_jump, *_ = timeline.flow_control.to_dict()
        assert [target["passes"] for target in first_jump["targets"]] == [[1], [2]]


class TestStoredMeasureTables:
    """A stored measure table tells a number from a list, and old files still read."""

    @staticmethod
    def _measures(*voltas: object):
        """A measure table of 4/4 measures, one per volta stated."""
        from timetoalign.core import NumberType, TimeUnit
        from timetoalign.loader.score.stores import MeasureData

        return MeasureData.from_dicts(
            [
                {
                    "event_type": "Measure",
                    "mc": count,
                    "mn": str(count),
                    "start": Fraction(4 * (count - 1)),
                    "duration": Fraction(4),
                    "timesig": "4/4",
                    "volta": volta,
                }
                for count, volta in enumerate(voltas, start=1)
            ],
            unit=TimeUnit.quarters,
            number_type=NumberType.fraction,
        )

    def test_a_parquet_file_keeps_the_two_forms_apart(self, tmp_path):
        from timetoalign.loader.score.stores import MeasureData

        path = tmp_path / "measures.parquet"
        self._measures(2, [1, 3], [1], None).to_parquet(path)
        read = MeasureData.from_parquet(path)

        assert read.table.schema.field("volta").type == pa.int64()
        assert read.table.schema.field("volta_list").type == pa.list_(pa.int64())
        assert read.table.column("volta").to_pylist() == [2, None, None, None]
        assert read.table.column("volta_list").to_pylist() == [
            None,
            [1, 3],
            [1],
            None,
        ]
        assert [measure.volta for measure in MeasureMap.from_measure_data(read)] == [
            2,
            (1, 3),
            (1,),
            None,
        ]

    def test_a_file_stored_without_the_list_column_reads_as_before(self, tmp_path):
        import pyarrow.parquet as pq

        from timetoalign.loader.score.stores import MeasureData

        earlier = self._measures(None, 1, 2).table.drop_columns(["volta_list"])
        assert earlier.schema.field("volta").type == pa.int64()
        path = tmp_path / "earlier.parquet"
        pq.write_table(earlier, path)

        read = MeasureData.from_parquet(path)
        assert "volta_list" not in read.table.column_names
        assert read.table.column("volta").to_pylist() == [None, 1, 2]
        assert [measure.volta for measure in MeasureMap.from_measure_data(read)] == [
            None,
            1,
            2,
        ]


class TestOffsetsAsStated:
    """The loader reads each row's offset as the file states it, inferring none."""

    @staticmethod
    def _first_measure(tmp_path: Path, rows: list[dict[str, object]]):
        from timetoalign.loader.score import MeasureMapLoader

        path = tmp_path / "rows.mm.json"
        path.write_text(json.dumps(rows), encoding="utf-8")
        timeline = MeasureMapLoader().load(path).create_timeline()
        return timeline.measure_map

    @staticmethod
    def _readings(measure_map, positions):
        from timetoalign.maps.measures import FloatingMeasureMap

        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            floating = FloatingMeasureMap(measure_map)
        return [floating(x) for x in positions]

    @pytest.mark.parametrize("number", [0, 1], ids=["numbered-0", "numbered-1"])
    def test_a_short_first_row_states_no_offset(self, tmp_path, number):
        from timetoalign.core import IrregularMeasure, MeasureConstituent

        measure_map = self._first_measure(
            tmp_path,
            [
                {
                    "count": 1,
                    "number": number,
                    "time_signature": "4/4",
                    "actual_length": 1,
                },
                {"count": 3},
            ],
        )
        assert type(measure_map[0]) is IrregularMeasure
        assert measure_map.stated_offset("1") is None
        assert "offset_within_measure" not in measure_map.to_rows()[0]
        assert self._readings(measure_map, (0, 1, 5)) == [0.75, 1.0, 2.0]
        standard = measure_map.with_anacrusis_offsets()
        assert type(standard[0]) is MeasureConstituent
        assert standard.to_rows()[0]["offset_within_measure"] == [3, 1]

    def test_a_stated_offset_is_kept(self, tmp_path):
        measure_map = self._first_measure(
            tmp_path,
            [
                {
                    "count": 1,
                    "number": 0,
                    "time_signature": "4/4",
                    "actual_length": 1,
                    "offset_within_measure": 2,
                },
                {"count": 2},
            ],
        )
        assert measure_map[0].offset_within_measure == Fraction(2)

    def test_adjacent_short_rows_numbered_zero_are_one_bar(self, tmp_path):
        from timetoalign.core import IrregularMeasure

        measure_map = self._first_measure(
            tmp_path,
            [
                {"count": 1, "number": 0, "time_signature": "4/4", "actual_length": 1},
                {"count": 2, "number": 0, "actual_length": 3},
                {"count": 3, "number": 1, "actual_length": 4},
            ],
        )
        assert [type(measure) for measure in measure_map][:2] == [
            IrregularMeasure,
            IrregularMeasure,
        ]
        assert self._readings(measure_map, (0, 1, 4)) == [1.0, 1.25, 2.0]

    @pytest.mark.skipif(not specimens_available(), reason="Specimen files not found")
    def test_corpus_anacrusis_matches_the_measure_table(self):
        from timetoalign.core import IrregularMeasure
        from timetoalign.loader.score import MeasureMapLoader, Ms3Loader

        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            from_json = MeasureMapLoader().load(BEETHOVEN_MM_JSON).create_timeline()
            from_table = Ms3Loader().load(BEETHOVEN_MEASURES_TSV).create_timeline()
        first = from_json.measure_map[0]
        assert type(first) is IrregularMeasure
        assert from_table.measure_map[0].offset_within_measure == Fraction(1)
        standard = from_json.measure_map.with_anacrusis_offsets()
        assert standard[0].offset_within_measure == Fraction(1)
        assert self._readings(from_json.measure_map, (0, 1, 3)) == self._readings(
            from_table.measure_map, (0, 1, 3)
        )
