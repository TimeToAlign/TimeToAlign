"""The library refuses every rejection case of the format without its validator.

The test strategy is in this folder's README, section 10.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
import timetoshare

from timetoalign.alignment import AlignmentBundle
from timetoalign.core import NumberType, TimeUnit
from timetoalign.timelines.metric import MetricMap

CASES = [
    path
    for path in timetoshare.rejection_paths()
    if path.stem.startswith(("metric_", "tempo_map_"))
]
VALID = [
    path
    for path in timetoshare.fixture_paths()
    if path.name in ("bundle_metric_maps.yaml", "bundle_metric_maps.minimal.yaml")
]

#: The cases only a whole manifest can show, with why, and the words the
#: library's manifest reader refuses each with.
MANIFEST_CASES: dict[str, tuple[str, str]] = {
    "metric_map_id_is_timeline_id": (
        "the map's ID is held by a timeline, which the map does not know",
        "metric map 'score' of timeline 'score' cannot join: its id 'score' is "
        "already held by timeline 'score'",
    ),
    "metric_map_timeline_twice": (
        "two maps name one timeline; each map alone is valid",
        "timeline 'score' already has metric map 'metric_map_1': a timeline has "
        "one metric map",
    ),
    "metric_map_timeline_unknown": (
        "the map names a timeline the manifest lacks, so it has no axis to be "
        "read on",
        'a metric map names timeline "recording", which is no timeline of the '
        "manifest",
    ),
}


#: The words the library's refusal of each case holds: the element at the
#: case's path (its key, ID or value) and the rule its reason states.
REASONS: dict[str, tuple[str, ...]] = {
    "metric_address_count_negative": (
        "the count of 'measure' in an address must be at least 0, not -1",
    ),
    "metric_address_inner_count_zero": (
        "counts beat 0 inside measure 3",
        "the count of 'beat' in an address must be at least 1, not 0",
    ),
    "metric_address_itself": (
        "the from of oscillator 'oscillator_2' names oscillator 'oscillator_2'",
        "which is no earlier oscillator",
    ),
    "metric_address_later_oscillator": (
        "the until of oscillator 'oscillator_1' names oscillator 'oscillator_2'",
        "which is no earlier oscillator",
    ),
    "metric_address_layer_unknown": (
        "counts on 'bar', which is no layer of oscillator 'oscillator_1'",
    ),
    "metric_address_not_varied": (
        "names oscillator 'oscillator_3'",
        "which is no earlier oscillator of the reading or of a reading it varies",
    ),
    # The two oscillators are read as counts: the second is no count.
    "metric_address_two_oscillators": (
        "the count of 'oscillator_1' in an address must be an integer",
    ),
    "metric_first_oscillator_from_address": (
        "oscillator 'oscillator_1' begins reading 'reading_1'",
        "its from is absent or a coordinate, not an address",
    ),
    "metric_from_float_on_fraction_axis": (
        "from 0.5 of 'oscillator_1' is a float on a fraction axis",
    ),
    "metric_from_position_later_oscillator": (
        "oscillator 'oscillator_2' does not begin reading 'reading_1'",
        "its from must be an address naming an earlier oscillator",
    ),
    "metric_key_in_meter_and_hypermeter": (
        "hypermeter 'four_bars' of oscillator 'oscillator_1' both answer to 'half'",
    ),
    "metric_layer_grouping_size_zero": ("a grouping must be a positive number, not 0",),
    "metric_layer_grouping_zero": ("a grouping must be a positive number, not 0",),
    "metric_layer_named_pulse": (
        "layers 1 and 2 of a definition both answer to 'pulse'",
    ),
    "metric_layer_pulse_later": (
        "a layer states either a pulse (the first layer) or a grouping",
    ),
    "metric_layer_role_repeated": (
        "layers 1 and 2 of a definition both answer to 'beat'",
    ),
    # A role outside the four is refused by the type of the roles.
    "metric_layer_role_unknown": (
        "role.0",
        "Input should be 'beat', 'measure', 'hyperbeat' or 'hypermeasure'",
        "input_value='downbeat'",
    ),
    "metric_layer_without_grouping": (
        "a layer states either a pulse (the first layer) or a grouping",
    ),
    "metric_layers_without_pulse": (
        "a layer states either a pulse (the first layer) or a grouping",
    ),
    "metric_oscillator_id_repeated": (
        "its id 'oscillator_1' is already held by oscillator 'oscillator_1' of "
        "reading 'reading_1'",
    ),
    "metric_oscillator_without_meter": (
        "oscillator 'oscillator_3' states neither a meter nor a hypermeter",
    ),
    "metric_overrides_false": ("overrides is true or a definition's name, not false",),
    "metric_overrides_unknown": ("names 'five_bars', which is no hypermeter",),
    "metric_overrides_without_varies": (
        "the meter of oscillator 'oscillator_2' overrides, but reading 'reading_1' "
        "varies no reading",
    ),
    "metric_pulse_integer": (
        "the pulse is a note value, a Fraction [n, d] in whole notes",
        "not 1",
    ),
    "metric_reading_oscillators_empty": ("reading 'reading_2' lists no oscillator",),
    "metric_reading_varies_ring": (
        "readings ['reading_2', 'reading_1'] vary one another in a circle",
    ),
    "metric_reading_varies_unknown": (
        "reading 'reading_2' varies 'reading_9', which is no reading",
    ),
    "metric_role_of_another_kind": (
        "meter 'four_four' is a meter, whose layers take the roles ['beat', "
        "'measure'], not 'hypermeasure'",
    ),
    "metric_shift_count_under_note_value": (
        "the cycle_shift of a definition 1 is a count of pulses, but the pulse is a "
        "note value",
    ),
    "metric_shift_note_value_under_unknown_pulse": (
        "the phase_shift of layer 2 of a definition 1/4 is a note value, but the "
        "pulse is unknown",
    ),
    "metric_start_beat_below_one": (
        "a start_beat names a beat label, which counts from 1, not 1/2",
    ),
    "metric_until_before_from": (
        "the until of oscillator 'oscillator_2', {'oscillator_1': {'measure': 3}}",
        "lies at or before its from",
    ),
    "metric_until_layer_unknown": (
        "the until of oscillator 'oscillator_1' counts on 'bar', which is no layer",
    ),
    "metric_use_of_another_kind": (
        "the hypermeter of oscillator 'oscillator_3' names 'four_four', which is no "
        "hypermeter",
    ),
    "metric_use_unknown": ("names 'five_four', which is no meter",),
    "tempo_map_address_unknown": (
        "an entry of tempo map 'tempo_map_1' names oscillator 'oscillator_9'",
    ),
    "tempo_map_kind_indication": ('not "indication"',),
    "tempo_map_observed_with_entries": (
        "tempo map 'tempo_map_1' is observed: it states per and times, and no entries",
    ),
    "tempo_map_per_unknown": (
        "tempo map 'tempo_map_2' times 'bar', which is no layer",
    ),
    "tempo_map_steady_without_bpm": (
        "every entry of tempo map 'tempo_map_2' states bpm and per",
    ),
    "tempo_map_times_fraction_on_float_axis": (
        "times [3, 2] of 'tempo_map_2' is a fraction on a float axis",
    ),
    "tempo_map_times_not_increasing": (
        "the times of tempo map 'tempo_map_2' must increase",
    ),
}


def _manifest(path: Path) -> dict[str, Any]:
    data = timetoshare.loads(path.read_text(encoding="utf-8"))
    return data["manifest"] if "manifest" in data and "code" in data else data


def _axes(timelines: list[dict[str, Any]]) -> dict[str, tuple[TimeUnit, NumberType]]:
    """The unit and number type of every timeline, at any depth, by bare ID."""
    axes: dict[str, tuple[TimeUnit, NumberType]] = {}
    for item in timelines:
        axes[item["id"]] = (TimeUnit(item["unit"]), NumberType[item["number_type"]])
        axes.update(_axes(item.get("children", [])))
    return axes


def _read_maps(manifest: dict[str, Any]) -> list[str]:
    """Read every metric map entry on its timeline's axis; the refusals' messages.

    An entry naming no timeline of the manifest is passed over: it has no
    axis, which only the manifest can tell.
    """
    held = timetoshare.with_bare_ids(manifest)
    # The complete form states every timeline's number type (a minimal one may
    # leave it to the unit's default).
    axes = _axes(timetoshare.complete(held)["timelines"])
    refusals: list[str] = []
    for entry in held.get("metric_maps", []):
        if entry.get("timeline") not in axes:
            continue
        unit, number_type = axes[entry["timeline"]]
        try:
            MetricMap.from_dict(entry, unit=unit, number_type=number_type)
        except ValueError as error:
            refusals.append(str(error))
    return refusals


@pytest.fixture
def without_validator(monkeypatch: pytest.MonkeyPatch) -> None:
    """Replace the format's validator by one that accepts every manifest."""
    monkeypatch.setattr(timetoshare, "validate", lambda data: None)


def test_the_cases_are_found() -> None:
    names = {path.stem for path in CASES}
    assert set(MANIFEST_CASES) <= names
    assert {"metric_use_unknown", "tempo_map_per_unknown"} <= names
    assert len(VALID) == 2


def test_every_case_has_its_reason_and_every_reason_a_case() -> None:
    names = {path.stem for path in CASES}
    assert set(REASONS) | set(MANIFEST_CASES) == names
    assert not set(REASONS) & set(MANIFEST_CASES)


@pytest.mark.parametrize("path", CASES, ids=[path.stem for path in CASES])
@pytest.mark.usefixtures("without_validator")
def test_every_rejection_case_is_refused_by_the_library(path: Path) -> None:
    manifest = _manifest(path)
    refusals = _read_maps(manifest)
    if path.stem in MANIFEST_CASES:
        assert refusals == [], "the map's own reading refuses it: drop it from the list"
        _, words = MANIFEST_CASES[path.stem]
        with pytest.raises(ValueError) as refused:
            AlignmentBundle.from_dict(manifest)
        assert not isinstance(refused.value, timetoshare.SchemaValidationError)
        assert words in str(refused.value)
    else:
        assert refusals, (
            "no metric map of the case is refused by MetricMap.from_dict; a case "
            "only a whole manifest shows is listed in MANIFEST_CASES with its reason"
        )
        # The case changes one thing, so one entry is refused, for that reason.
        assert len(refusals) == 1
        assert path.stem in REASONS, "pin the words of the case's refusal in REASONS"
        for words in REASONS[path.stem]:
            assert words in refusals[0]


@pytest.mark.parametrize("path", VALID, ids=[path.name for path in VALID])
@pytest.mark.usefixtures("without_validator")
def test_the_valid_fixtures_are_accepted_on_both_paths(path: Path) -> None:
    manifest = _manifest(path)
    assert manifest["metric_maps"]
    assert _read_maps(manifest) == []
    bundle = AlignmentBundle.from_dict(manifest)
    held = timetoshare.with_bare_ids(manifest)
    for entry in held["metric_maps"]:
        assert bundle.get_timeline(entry["timeline"]).metric_map is not None
