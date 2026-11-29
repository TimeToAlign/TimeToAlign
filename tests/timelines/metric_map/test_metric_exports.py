"""The metric map's companions are exported where their siblings are.

The test strategy is in this folder's README, section 9.
"""

from __future__ import annotations

import timetoalign
from timetoalign import timelines
from timetoalign.loader import tabular
from timetoalign.loader.tabular import beats
from timetoalign.timelines import metric_beats, metric_check


def test_the_companions_of_the_metric_map_are_exported() -> None:
    homes = {
        metric_check: (
            (timelines, timetoalign),
            (
                "compare_with_measure_map",
                "MeasureMapCheck",
                "CheckedMeasure",
                "UncheckedMeasure",
            ),
        ),
        metric_beats: (
            (timelines, timetoalign),
            ("metric_map_from_beats", "NoMetricReadingError"),
        ),
        beats: ((tabular, timetoalign), ("BeatTableLoader", "RwcBeatLoader")),
    }
    for home, (packages, names) in homes.items():
        for name in names:
            for package in packages:
                assert name in package.__all__, (package.__name__, name)
                assert getattr(package, name) is getattr(home, name)
