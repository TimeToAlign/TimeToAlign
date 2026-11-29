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

FIXTURES = Path(timetoshare.__file__).resolve().parents[3] / "fixtures"
REJECTIONS = FIXTURES / "rejections" / timetoshare.SCHEMA_VERSION
CASES = sorted(
    [*REJECTIONS.glob("metric_*.yaml"), *REJECTIONS.glob("tempo_map_*.yaml")]
)
VALID = [
    FIXTURES / timetoshare.SCHEMA_VERSION / "bundles" / name
    for name in ("bundle_metric_maps.yaml", "bundle_metric_maps.minimal.yaml")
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
