"""The worked examples of the metric map format, read from ``examples.yaml``.

A manifest file writes every ID with a leading ``#``; in memory an ID is bare.
:func:`bare` and :func:`filed` convert the examples between the two forms: the
values of ``id``, ``timeline`` and ``varies`` and the keys of an address that
name an oscillator.
"""

from __future__ import annotations

from fractions import Fraction
from functools import cache
from pathlib import Path
from typing import Any

import yaml

from timetoalign.core import NumberType, TimeUnit
from timetoalign.timelines.metric import MetricMap

EXAMPLES = Path(__file__).with_name("examples.yaml")

ID_KEYS = ("id", "timeline", "varies")

#: The axes of the example maps' timelines: two scores, three recordings.
AXES = {
    "beethoven_9_ii": (TimeUnit.quarters, NumberType.fraction),
    "bass_kick": (TimeUnit.seconds, NumberType.float),
    "see_me_coming": (TimeUnit.seconds, NumberType.float),
    "rwc_c025b": (TimeUnit.seconds, NumberType.float),
}

SCORE = (TimeUnit.quarters, NumberType.fraction)


@cache
def _load() -> dict[str, Any]:
    return yaml.safe_load(EXAMPLES.read_text(encoding="utf-8"))


def examples() -> dict[str, Any]:
    """A fresh copy of every example, in the file form."""
    return yaml.safe_load(yaml.safe_dump(_load()))


def _convert(value: Any, change: Any) -> Any:
    if isinstance(value, dict):
        converted: dict[Any, Any] = {}
        for key, item in value.items():
            if (
                isinstance(key, str)
                and isinstance(item, dict)
                and _names_oscillator(key)
            ):
                key = change(key)
            if key in ID_KEYS and isinstance(item, str):
                item = change(item)
            converted[key] = _convert(item, change)
        return converted
    if isinstance(value, list):
        return [_convert(item, change) for item in value]
    return value


def _names_oscillator(key: str) -> bool:
    return key.lstrip("#").startswith("oscillator")


def bare(value: Any) -> Any:
    """The example with bare IDs, as the library holds it."""
    return _convert(value, lambda text: text[1:] if text.startswith("#") else text)


def filed(value: Any) -> Any:
    """The example with IDs as a file writes them, ``#`` + the ID."""
    return _convert(value, lambda text: "#" + text)


def metric_map(name: str) -> MetricMap:
    """One of the complete example maps, read on its timeline's axis."""
    unit, number_type = AXES[name]
    return MetricMap.from_dict(
        bare(examples()["metric_maps"][name]), unit=unit, number_type=number_type
    )


def case(name_start: str) -> dict[str, Any]:
    """The plot case whose name begins with *name_start*, as a metric map with bare IDs."""
    for item in examples()["cases"]:
        if item["name"].startswith(name_start):
            data = {
                key: value for key, value in item.items() if key not in ("name", "plot")
            }
            return {"id": "metric_map_case", "timeline": "clt_case", **bare(data)}
    raise KeyError(name_start)


def case_plot(name_start: str) -> dict[str, Any]:
    """The plot settings of a case: ``show`` (whole notes), ``by``, ``start``."""
    for item in examples()["cases"]:
        if item["name"].startswith(name_start):
            plot = dict(item["plot"])
            show = plot["show"]
            plot["show"] = Fraction(*show) if isinstance(show, list) else Fraction(show)
            return plot
    raise KeyError(name_start)
