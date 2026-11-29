"""Metric maps in a manifest (see README, *Metric maps in a manifest*).

A manifest lists its metric maps in the top-level ``metric_maps`` array, each
naming its timeline; a timeline holds its one map as ``Timeline.metric_map``.
"""

from __future__ import annotations

from fractions import Fraction
from pathlib import Path
from typing import Any

import pytest
import timetoshare

from tests.helpers import bare, refusal
from timetoalign.alignment import AlignmentBundle
from timetoalign.core import Coordinate, NumberType, Provenance, TimeUnit
from timetoalign.timelines import (
    MetricDefinition,
    MetricLayer,
    MetricMap,
    Oscillator,
    Reading,
    Timeline,
)

FIXTURE = (
    Path(timetoshare.__file__).resolve().parents[3]
    / "fixtures"
    / timetoshare.SCHEMA_VERSION
    / "bundles"
    / "bundle_metric_maps.yaml"
)


def _fixture() -> dict[str, Any]:
    return timetoshare.loads(FIXTURE.read_text(encoding="utf-8"))


def _metric_map(
    metric_map_id: str,
    timeline_id: str,
    *,
    weight: int = 1,
    reading_id: str = "reading_1",
) -> MetricMap:
    """A 3/4 meter on a quarters timeline of fractions, one reading of it."""
    return MetricMap(
        id=metric_map_id,
        timeline=timeline_id,
        unit=TimeUnit.quarters,
        number_type=NumberType.fraction,
        meters={
            "three_four": MetricDefinition(
                layers=(
                    MetricLayer(pulse=Fraction(1, 4), role="beat"),
                    MetricLayer(grouping=3, role="measure", weight=weight),
                )
            )
        },
        readings=(
            Reading(
                id=reading_id,
                oscillators=(
                    Oscillator(id=f"oscillator_{metric_map_id}", meter="three_four"),
                ),
            ),
        ),
    )


def _score(timeline_id: str) -> Timeline:
    return Timeline(
        length=Fraction(12),
        unit=TimeUnit.quarters,
        number_type=NumberType.fraction,
        uid=timeline_id,
    )


def test_each_map_joins_the_timeline_it_names_on_its_axis() -> None:
    data = _fixture()
    bundle = AlignmentBundle.from_dict(data)
    held = bare(data)
    axes = {
        item["id"]: (TimeUnit(item["unit"]), NumberType[item["number_type"]])
        for item in held["timelines"]
    }
    assert len(held["metric_maps"]) == 5
    for entry in held["metric_maps"]:
        unit, number_type = axes[entry["timeline"]]
        timeline = bundle.get_timeline(entry["timeline"])
        assert timeline.metric_map == MetricMap.from_dict(
            entry, unit=unit, number_type=number_type
        )


def test_provenance_is_held_as_the_format_s_entries() -> None:
    bundle = AlignmentBundle.from_dict(_fixture())
    beethoven = bundle.get_timeline("clt_0g4k1m9p2qz7c").metric_map
    assert beethoven is not None
    first = beethoven.reading("reading_1p7j3e9y5wb0d").oscillators[0]
    assert first.provenance == (
        Provenance(method="inferred", note="tempo indication, dotted half = 116"),
    )
    bass_kick = bundle.get_timeline("cpt_0w6b2n8v4xj3l").metric_map
    assert bass_kick is not None
    assert bass_kick.reading("reading_2k8f4h6d0sl3q").provenance == (
        Provenance(
            method="inferred",
            basis=("bass_kick.tla",),
            note="nested units of the form hierarchy, built up in twos",
        ),
    )


def test_a_timeline_without_a_map_writes_no_metric_maps() -> None:
    timeline = _score("score")
    assert "metric_maps" not in timeline.to_dict()
    assert "metric_maps" not in timeline.to_dict(minimal=False)


def test_maps_are_written_by_id_and_a_timeline_alone_writes_its_own() -> None:
    a, b = _score("a"), _score("b")
    a.add_metric_map(_metric_map("metric_map_b", "a", reading_id="reading_b"))
    b.add_metric_map(_metric_map("metric_map_a", "b", reading_id="reading_a"))
    bundle = AlignmentBundle(name="two scores")
    bundle.add_timeline(a)
    bundle.add_timeline(b)
    written = bundle.to_dict()["metric_maps"]
    assert [(entry["id"], entry["timeline"]) for entry in written] == [
        ("#metric_map_a", "#b"),
        ("#metric_map_b", "#a"),
    ]
    alone = bundle.get_timeline("a").to_dict()["metric_maps"]
    assert [entry["id"] for entry in alone] == ["#metric_map_b"]
    read = AlignmentBundle.from_dict(bundle.to_dict())
    assert read.get_timeline("a").metric_map == a.metric_map
    assert read.get_timeline("b").metric_map == b.metric_map


def test_a_child_s_map_is_written_at_the_top_and_read_onto_the_child() -> None:
    score = _score("score")
    child = _score("child")
    child.add_metric_map(_metric_map("metric_map_1", "child"))
    score.add_child(child, offset=Fraction(0))
    written = score.to_dict()
    assert [entry["timeline"] for entry in written["metric_maps"]] == ["#child"]
    read = Timeline.from_dict(written)
    assert read.get_child("child").metric_map == child.metric_map
    assert read.metric_map is None
    selected = Timeline.from_dict(written, timeline_id="child")
    assert selected.metric_map == child.metric_map
    assert [entry["timeline"] for entry in selected.to_dict()["metric_maps"]] == [
        "#child"
    ]


def test_only_a_weight_other_than_one_is_written_in_the_minimal_form() -> None:
    score = _score("score")
    score.add_metric_map(_metric_map("metric_map_1", "score", weight=2))
    minimal_layers = score.to_dict()["metric_maps"][0]["meters"]["three_four"]["layers"]
    complete_layers = score.to_dict(minimal=False)["metric_maps"][0]["meters"][
        "three_four"
    ]["layers"]
    assert minimal_layers == [
        {"pulse": [1, 4], "role": "beat"},
        {"grouping": 3, "role": "measure", "weight": 2},
    ]
    assert complete_layers == [
        {"pulse": [1, 4], "role": "beat", "weight": 1},
        {"grouping": 3, "role": "measure", "weight": 2},
    ]
    assert Timeline.from_dict(score.to_dict()).metric_map == score.metric_map


def test_an_id_held_elsewhere_in_the_manifest_is_refused() -> None:
    a, b = _score("a"), _score("b")
    b.create_region(Fraction(0), Fraction(3), id="reading_1")
    bundle = AlignmentBundle(name="two scores")
    bundle.add_timeline(a)
    bundle.add_timeline(b)
    with pytest.raises(ValueError) as refused:
        a.add_metric_map(_metric_map("metric_map_1", "a"))
    assert str(refused.value) == (
        "reading 'reading_1' of timeline 'a' cannot join: its id 'reading_1' is "
        "already held by region 'reading_1' of timeline 'b'"
    )
    assert a.metric_map is None

    alone = _score("a")
    alone.add_metric_map(_metric_map("metric_map_1", "a"))
    data = bundle.to_dict()
    data["metric_maps"] = alone.to_dict()["metric_maps"]
    with pytest.raises(ValueError) as refused:
        AlignmentBundle.from_dict(data)
    code, path, _ = refusal(refused.value)
    assert (code, path) == ("duplicate_id", "#/metric_maps/0/readings/0/id")


def test_a_coordinate_from_keeps_the_axis_number_type() -> None:
    score = _score("score")
    metric_map = _metric_map("metric_map_1", "score")
    score.add_metric_map(
        MetricMap(
            id="metric_map_1",
            timeline="score",
            unit=TimeUnit.quarters,
            number_type=NumberType.fraction,
            meters=metric_map.meters,
            readings=(
                Reading(
                    id="reading_1",
                    oscillators=(
                        Oscillator(
                            id="oscillator_1",
                            meter="three_four",
                            from_=Coordinate(Fraction(1, 3), TimeUnit.quarters),
                        ),
                    ),
                ),
            ),
        )
    )
    written = score.to_dict()["metric_maps"][0]["readings"][0]["oscillators"][0]
    assert written["from"] == [1, 3]
    assert Timeline.from_dict(score.to_dict()).metric_map == score.metric_map
