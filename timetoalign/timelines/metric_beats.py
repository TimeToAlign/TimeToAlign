"""Metric maps of sources that list beats: a time and a label for every beat.

An annotated beat file (``0.590;2``), a table of beats with a column of beats
in the measure, a TiLiA beat timeline: each lists beats in time order, each
with its time and its label within its measure, and none states which note
value a beat is. :func:`metric_map_from_beats` reads such a list as a metric
map: meters of an unknown pulse whose measures group as many beats as the
labels show, one oscillator per run of measures with the same number of
beats, and an observed tempo map holding every time as the source writes it.

The rules:

1. A measure begins at the first beat and at every beat labelled 1. Inside a
   measure the labels count up by one, from 1, except in the first measure,
   which may begin later (a pickup).
2. A measure that another follows holds as many beats as its last label (a
   pickup ``2, 3, 4`` is the end of a measure of four). The last measure may
   be cut off by the end of the source: it keeps the number of beats of the
   measure before it unless its last label is larger.
3. One meter per number *n* of beats,
   ``[{pulse: unknown, role: beat}, {grouping: n, role: measure}]``, named by
   the number in words (``four_beats``).
4. One oscillator per run of measures with the same *n*. The first starts at
   the first time, with ``start_beat`` the first label where it is not 1;
   every later one at the address, on the oscillator before it, of the
   measure where *n* changes, where the oscillator before ends (``until``).
5. One observed tempo map ``per: pulse``: an unknown pulse counts beats, so
   the *k*-th time is the *k*-th beat, whichever oscillator holds it.

A list that breaks these rules (a missing beat inside a measure, labels
``1, 2, 4``, breaks rule 1), lists no beat or different numbers of times and
labels, or whose times do not increase has no reading as a metric map and is
refused with a :class:`NoMetricReadingError`. A missing stretch that begins at a downbeat does not show in the
labels: the beats around it are read as consecutive, and a measure of which
only the first beat is listed as a measure of one beat.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from fractions import Fraction
from typing import Any

from timetoalign.core import Coordinate, NumberType, TimeUnit
from timetoalign.core.provenance import Provenance
from timetoalign.timelines.flowcontrol import _provenance_entries
from timetoalign.timelines.metric import (
    UNKNOWN_PULSE,
    DefinitionReference,
    DefinitionUse,
    MetricAddress,
    MetricDefinition,
    MetricLayer,
    MetricMap,
    Oscillator,
    Reading,
    TempoMap,
)

__all__ = ["NoMetricReadingError", "metric_map_from_beats"]


class NoMetricReadingError(ValueError):
    """A list of beats that has no reading as a metric map.

    Raised for the rows of a source, never for a defect of the library: a
    loader keeps such beats as the events of their timeline, without a map,
    and warns, while every other error propagates.
    """


_NUMBER_WORDS = (
    "one",
    "two",
    "three",
    "four",
    "five",
    "six",
    "seven",
    "eight",
    "nine",
    "ten",
    "eleven",
    "twelve",
)


@dataclass(frozen=True)
class _Measure:
    """The beats of one measure: its first row and its first and last labels."""

    row: int
    first: int
    last: int


def metric_map_from_beats(
    times: Sequence[int | float | Fraction | Coordinate],
    labels: Sequence[int],
    *,
    timeline: str,
    unit: TimeUnit = TimeUnit.seconds,
    number_type: NumberType | None = None,
    provenance: (
        Provenance | Mapping[str, Any] | Sequence[Provenance | Mapping[str, Any]] | None
    ) = None,
) -> MetricMap:
    """Read a list of beats, each a time and its label in its measure, as a metric map.

    The rules are those of the module. The map holds one reading.

    Args:
        times: The beats' times on the timeline's axis, in order: raw values
            or coordinates in *unit*. They are kept as given, never rounded.
        labels: Each beat's label within its measure, from 1.
        timeline: The ID of the timeline the map belongs to.
        unit: The unit of that timeline.
        number_type: Its number type; left out, the one *unit* uses.
        provenance: Who states the reading and on what basis: its provenance
            entries, or one entry, each a
            :class:`~timetoalign.core.provenance.Provenance` or its
            dictionary (``{"method": "imported", "basis": ["beats.csv"],
            "note": "the beat labels"}``).

    Returns:
        The metric map.

    Raises:
        NoMetricReadingError: If there are no beats, times and labels differ
            in number, a label is no integer from 1 or does not count up by
            one inside its measure, or the times do not increase (naming the
            row, from 0).

    Examples:
        >>> metric_map = metric_map_from_beats(
        ...     [0.59, 1.78, 2.87, 4.01, 5.17], [2, 3, 4, 1, 2], timeline="cpt_1"
        ... )
        >>> metric_map.meters["four_beats"].to_dict()
        {'layers': [{'pulse': 'unknown', 'role': 'beat'}, {'grouping': 4, 'role': 'measure'}]}
        >>> oscillator = metric_map.readings[0].oscillators[0]
        >>> oscillator.meter.to_dict(), oscillator.from_.value
        ({'use': 'four_beats', 'start_beat': 2}, 0.59)
        >>> [
        ...     (time.value, address.to_dict()[oscillator.id])
        ...     for time, address in metric_map.resolve().get_addressed_ticks("beat")
        ... ][2:4]
        [(2.87, {'measure': 0, 'beat': 4}), (4.01, {'measure': 1, 'beat': 1})]
    """
    if len(times) != len(labels):
        raise NoMetricReadingError(
            f"a list of beats states a time and a label for every beat, not "
            f"{len(times)} times and {len(labels)} labels"
        )
    if not labels:
        raise NoMetricReadingError("a list of beats holds at least one beat")
    number_type = unit.resolve_number_type(number_type)
    coordinates = tuple(_coordinate(time, unit, number_type) for time in times)
    for row in range(1, len(coordinates)):
        earlier, later = coordinates[row - 1], coordinates[row]
        if not later.value > earlier.value:
            raise NoMetricReadingError(
                f"row {row} times its beat at {later}, not after row {row - 1}'s "
                f"{earlier}: the times of a list of beats must increase"
            )
    measures = _measures(labels)
    runs = _runs(_beats_per_measure(measures))
    meters = {
        _meter_name(size): MetricDefinition(
            layers=(
                MetricLayer(pulse=UNKNOWN_PULSE, role=("beat",)),
                MetricLayer(grouping=size, role=("measure",)),
            )
        )
        for size, _ in runs
    }
    oscillators: list[Oscillator] = []
    pickup = measures[0].first != 1
    place: MetricAddress | Coordinate = coordinates[0]
    for index, (size, count) in enumerate(runs):
        name = _meter_name(size)
        meter: DefinitionUse = name
        if index == 0 and pickup:
            meter = DefinitionReference(use=name, start_beat=measures[0].first)
        last = index == len(runs) - 1
        # The count, on this oscillator, of the next run's first measure; a
        # pickup is measure 0.
        after = count + (0 if index == 0 and pickup else 1)
        values: dict[str, Any] = {
            "meter": meter,
            "from": place,
            "until": None if last else MetricAddress.of({"measure": after}),
        }
        oscillator = Oscillator(**values)
        oscillators.append(oscillator)
        place = MetricAddress.of({"measure": after}, oscillator.id)
    return MetricMap(
        timeline=timeline,
        unit=unit,
        number_type=number_type,
        meters=meters,
        readings=(
            Reading(
                provenance=_provenance_entries(provenance, "the reading"),
                oscillators=tuple(oscillators),
            ),
        ),
        tempo_maps=(
            TempoMap(
                kind="observed",
                per="pulse",
                times=coordinates,
            ),
        ),
    )


def _measures(labels: Sequence[int]) -> list[_Measure]:
    """The measures of a list of labels (rule 1), refusing a label that breaks it."""
    measures: list[_Measure] = []
    for row, label in enumerate(labels):
        if isinstance(label, bool) or not isinstance(label, int) or label < 1:
            raise NoMetricReadingError(
                f"row {row} labels its beat {label!r}: a beat's label is an integer "
                "from 1"
            )
        if row and label == measures[-1].last + 1:
            measures[-1] = _Measure(measures[-1].row, measures[-1].first, label)
        elif row == 0 or label == 1:
            measures.append(_Measure(row, label, label))
        else:
            raise NoMetricReadingError(
                f"row {row} labels its beat {label} after beat {measures[-1].last}: "
                "inside a measure the labels count up by one, and a measure begins "
                "at beat 1 (only the first may begin later); a skipped or repeated "
                "beat has no reading as a metric map"
            )
    return measures


def _beats_per_measure(measures: Sequence[_Measure]) -> list[int]:
    """The number of beats of every measure (rule 2)."""
    sizes = [measure.last for measure in measures]
    if len(sizes) > 1 and sizes[-1] < sizes[-2]:
        sizes[-1] = sizes[-2]
    return sizes


def _runs(sizes: Sequence[int]) -> list[tuple[int, int]]:
    """The runs of measures with equal numbers of beats: ``(beats, measures)``."""
    runs: list[tuple[int, int]] = []
    for size in sizes:
        if runs and runs[-1][0] == size:
            runs[-1] = (size, runs[-1][1] + 1)
        else:
            runs.append((size, 1))
    return runs


def _meter_name(size: int) -> str:
    """The name of the meter of *size* beats: ``four_beats``, ``one_beat``."""
    word = _NUMBER_WORDS[size - 1] if size <= len(_NUMBER_WORDS) else str(size)
    return f"{word}_beat" if size == 1 else f"{word}_beats"


def _coordinate(
    value: int | float | Fraction | Coordinate, unit: TimeUnit, number_type: NumberType
) -> Coordinate:
    if isinstance(value, Coordinate):
        return value
    return Coordinate(value, unit, number_type=number_type)
