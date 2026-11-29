"""The comparison of a reading's measures with a timeline's MeasureMap.

A metric map refers to no measure map: its measures are those of its
readings. Where a timeline has both, :func:`compare_with_measure_map` sets the
measure layer of one reading against the MeasureMap, in count and in lengths,
and reports every difference (:class:`MeasureMapCheck`). It changes neither
object.

**The measures of the reading** are those of the chain of meter oscillators
that succeed one another: the reading's first oscillator, then the oscillator
with a meter that starts where the previous one's ``until`` lies (the first
listed, where several do), and so on. An oscillator overlapping the chain (a
hemiola, a second meter at once) is not compared, nor is a hypermeter. Within
the chain the barlines are the ticks of each oscillator's ``measure`` layer: a
measure of the reading runs from one barline to the next, the stretch before
an oscillator's first barline (measure 0, a pickup) included, and an
oscillator's last measure ends at its ``until``. A chain whose last oscillator
runs on is compared up to the end of the MeasureMap.

**Overriding meters.** Where the reading varies another, the chain is built
on the oscillators of the varied readings, and every stretch that an
oscillator of a varying reading takes over by a meter marked ``overrides``
(``True``, or the name of the definition the chain's oscillator uses) is
compared with that oscillator's measures instead, from its start to its
``until`` (to the end of the MeasureMap where it runs on). A measure of the
chain that the stretch cuts ends, or begins again, at the stretch's edge.
An overriding oscillator that takes over no stretch of the chain overlaps
it and is not compared.

**Pairing.** The measures of the MeasureMap and of the reading are paired in
order. A pair matches when both start at the same position and have the same
length, compared exactly; anything else is a difference. A measure that has
no counterpart, because one side has more measures, is a difference with the
other side empty.

**Measures not checked.** Irregular measures are a heuristic for now: a
measure of the MeasureMap whose actual length differs from its nominal length
(a split bar's first half, a final bar, an odd bar of 19/16 in a 4/4), a part
of a split measure (a constituent at an offset) and a cadenza are listed as
not checked and never count as differences. The first measure shorter than
its nominal length is the exception where floating measures read it as an
anacrusis (by the offset its source states, or, where it states none, by
their convention; see :meth:`QuartersToFloatingMeasures.from_measure_map
<timetoalign.maps.interval.QuartersToFloatingMeasures.from_measure_map>`):
it is the pickup, compared with the reading's measure 0. A short first
measure stating the offset 0 and the first part of a split first bar are
irregular measures like any other. After a measure not checked the comparison resumes at
the first measure of the MeasureMap that starts on a barline of the reading,
pairing it with the reading's measure starting there; the measures before it
are listed as not checked, the two not meeting there. A MeasureMap whose
measures state no nominal length (a timemap's) has no irregular measures to
tell: every measure is compared.

Positions are compared on a score's axis: the MeasureMap's quarters, which
are four times the reading's whole notes.
"""

from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction
from typing import Literal, TypeAlias

from timetoalign.core import (
    CadenzaMeasure,
    Coordinate,
    Duration,
    IrregularMeasure,
    Measure,
    MeasureConstituent,
    TimeUnit,
)
from timetoalign.core.ids import quote_id
from timetoalign.core.time import format_number
from timetoalign.maps.interval import QuartersToFloatingMeasures
from timetoalign.timelines.metric import (
    DefinitionReference,
    MetricAddress,
    MetricMap,
    Oscillator,
)
from timetoalign.timelines.metric_reading import ResolvedReading
from timetoalign.timelines.structure import MeasureMap

__all__ = [
    "CheckedMeasure",
    "MeasureMapCheck",
    "UncheckedMeasure",
    "UncheckedReason",
    "compare_with_measure_map",
]

UncheckedReason: TypeAlias = Literal[
    "irregular_length", "split_measure", "cadenza", "not_met"
]
"""Why a measure of the MeasureMap is not checked: its actual length differs
from its nominal length, it is a part of a split measure, it is a cadenza, or
it follows a measure not checked before the reading's barlines meet the
MeasureMap's again."""

_QUARTERS_PER_UNIT = {TimeUnit.quarters: Fraction(1), TimeUnit.whole_notes: Fraction(4)}
"""Quarters per unit of the score axes a MeasureMap is compared on."""

_MEASURE = "measure"


@dataclass(frozen=True, slots=True)
class CheckedMeasure:
    """One measure of the MeasureMap set against the reading's measure paired with it.

    The expected values are the MeasureMap's, the found ones the reading's;
    positions and lengths are on the timeline's axis, exact. Where one side
    has no measure in the pair (the two count differently), its values are
    ``None``.

    Attributes:
        measure: The MeasureMap's measure (its ``count`` and ``number`` name
            it), or ``None``.
        address: The reading's measure, as its address on the oscillator it
            belongs to (``{oscillator: {measure: n}}``), or ``None``.
        expected_start: Where the MeasureMap's measure starts.
        found_start: Where the reading's measure starts.
        expected_length: The MeasureMap's actual length of the measure.
        found_length: The length of the reading's measure.
    """

    measure: Measure | None
    address: MetricAddress | None
    expected_start: Coordinate | None
    found_start: Coordinate | None
    expected_length: Duration | None
    found_length: Duration | None

    @property
    def matches(self) -> bool:
        """Whether both sides hold a measure, with one start and one length."""
        return (
            self.measure is not None
            and self.address is not None
            and self.expected_start == self.found_start
            and self.expected_length == self.found_length
        )


@dataclass(frozen=True, slots=True)
class UncheckedMeasure:
    """A measure of the MeasureMap that the comparison leaves out, and why.

    Attributes:
        measure: The measure.
        reason: Why it is not checked (:data:`UncheckedReason`).
    """

    measure: Measure
    reason: UncheckedReason

    @property
    def description(self) -> str:
        """The reason in words, with the measure's values."""
        measure = self.measure
        if self.reason == "cadenza":
            return "a cadenza"
        if isinstance(measure, MeasureConstituent) and self.reason == "split_measure":
            return (
                f"a part of a split measure, at offset "
                f"{format_number(measure.offset_within_measure)} quarters of its "
                "nominal measure"
            )
        if self.reason == "irregular_length":
            nominal = measure.nominal_length
            return (
                f"its actual length of {format_number(_length(measure))} quarters "
                f"differs from its nominal length of "
                f"{'none' if nominal is None else format_number(nominal)}"
            )
        return (
            "it follows a measure not checked, and the reading has no barline at "
            "its start"
        )


@dataclass(frozen=True, slots=True)
class MeasureMapCheck:
    """The comparison of a reading's measure layer with a MeasureMap.

    Built by :func:`compare_with_measure_map`.

    Attributes:
        reading: The ID of the reading compared.
        measure_map: The ID of the MeasureMap.
        oscillators: The IDs of the oscillators whose measures were compared,
            stretch by stretch in succession: an oscillator whose stretch an
            overriding meter interrupts is listed again where it resumes.
        matches: The pairs that agree, in order.
        differences: The pairs that disagree, in order: a measure of one
            side without a counterpart on the other included.
        not_checked: The MeasureMap's measures left out, in order.
        measure_count: The number of measures of the MeasureMap.
        reading_measure_count: The number of measures of the reading's chain
            (up to the end of the MeasureMap where the chain runs on).
    """

    reading: str
    measure_map: str
    oscillators: tuple[str, ...]
    matches: tuple[CheckedMeasure, ...]
    differences: tuple[CheckedMeasure, ...]
    not_checked: tuple[UncheckedMeasure, ...]
    measure_count: int
    reading_measure_count: int

    @property
    def is_consistent(self) -> bool:
        """Whether the comparison found no difference."""
        return not self.differences


@dataclass(frozen=True, slots=True)
class _Span:
    """A measure of the reading, in quarters."""

    address: MetricAddress
    start: Fraction
    end: Fraction


def compare_with_measure_map(
    metric_map: MetricMap, measure_map: MeasureMap, *, reading: str | None = None
) -> MeasureMapCheck:
    """Compare the measure layer of a reading with a MeasureMap.

    See the module for what is compared, how measures are paired and which
    measures are not checked. Neither object is changed.

    Args:
        metric_map: The timeline's metric map.
        measure_map: The timeline's MeasureMap.
        reading: The reading's ID; may be left out when the map holds one.

    Returns:
        The report: matches, differences, the measures not checked, and
        whether the whole is consistent.

    Raises:
        KeyError: If the reading is none of the map's, or the map holds
            several readings and none is named.
        ValueError: If the timeline's axis is not a score's (quarters or
            whole notes), the MeasureMap states no position or length for a
            measure, or an oscillator of the chain has no measure layer.

    Examples:
        >>> from timetoalign.core import NumberType
        >>> metric_map = MetricMap.from_dict(
        ...     {
        ...         "id": "metric_map_1",
        ...         "timeline": "clt_1",
        ...         "meters": {"three_four": {"layers": [
        ...             {"pulse": [1, 4], "role": "beat"}, {"grouping": 3, "role": "measure"}
        ...         ]}},
        ...         "readings": [{"id": "reading_1", "oscillators": [
        ...             {"id": "oscillator_1", "meter": "three_four"}
        ...         ]}],
        ...     },
        ...     unit=TimeUnit.quarters,
        ...     number_type=NumberType.fraction,
        ... )
        >>> bars = MeasureMap.from_rows([{"count": 1, "time_signature": "3/4"}, {"count": 4}])
        >>> check = compare_with_measure_map(metric_map, bars)
        >>> check.is_consistent, len(check.matches)
        (True, 4)
    """
    unit = metric_map.unit
    if unit not in _QUARTERS_PER_UNIT:
        raise ValueError(
            f"a reading is compared with a MeasureMap on a score's axis, in quarters or "
            f"whole notes, not in {unit.value}"
        )
    resolved = metric_map.resolve(reading)
    scale = _QUARTERS_PER_UNIT[unit]
    measures = _measures(measure_map)
    end = _start(measures[-1]) + _length(measures[-1]) if measures else Fraction(0)
    stretches = _overridden(resolved, _chain(resolved), end, scale)
    spans = _spans(resolved, stretches, scale)

    def axis(quarters: Fraction) -> Coordinate:
        return Coordinate(quarters / scale, unit, number_type=metric_map.number_type)

    def length(quarters: Fraction) -> Duration:
        return Duration(quarters / scale, unit, number_type=metric_map.number_type)

    def pair(measure: Measure | None, span: _Span | None) -> CheckedMeasure:
        return CheckedMeasure(
            measure=measure,
            address=None if span is None else span.address,
            expected_start=None if measure is None else axis(_start(measure)),
            found_start=None if span is None else axis(span.start),
            expected_length=None if measure is None else length(_length(measure)),
            found_length=None if span is None else length(span.end - span.start),
        )

    pairs: list[CheckedMeasure] = []
    not_checked: list[UncheckedMeasure] = []
    barlines = {span.start: index for index, span in enumerate(spans)}
    index, resuming = 0, False
    pickup = QuartersToFloatingMeasures._opening_offset(measure_map) > 0
    for position, measure in enumerate(measures):
        reason = _irregularity(measure, pickup and position == 0)
        if reason is not None:
            not_checked.append(UncheckedMeasure(measure, reason))
            resuming = True
            continue
        if resuming:
            met = barlines.get(_start(measure))
            if met is None or met < index:
                not_checked.append(UncheckedMeasure(measure, "not_met"))
                continue
            index, resuming = met, False
        pairs.append(pair(measure, spans[index] if index < len(spans) else None))
        index += 1
    pairs.extend(
        pair(None, span) for span in spans[index:] if not resuming or span.start >= end
    )
    return MeasureMapCheck(
        reading=resolved.reading.id,
        measure_map=measure_map.id,
        oscillators=tuple(stretch.oscillator.id for stretch in stretches),
        matches=tuple(item for item in pairs if item.matches),
        differences=tuple(item for item in pairs if not item.matches),
        not_checked=tuple(not_checked),
        measure_count=len(measures),
        reading_measure_count=len(spans),
    )


def _measures(measure_map: MeasureMap) -> tuple[Measure, ...]:
    for measure in measure_map:
        if measure.qstamp is None or measure.actual_length is None:
            raise ValueError(
                f"measure {measure.id!r} of MeasureMap {quote_id(measure_map.id)} states "
                "no position or no actual length, so it cannot be compared"
            )
    return measure_map.measures


def _start(measure: Measure) -> Fraction:
    assert measure.qstamp is not None  # checked in _measures
    return measure.qstamp


def _length(measure: Measure) -> Fraction:
    assert measure.actual_length is not None  # checked in _measures
    return measure.actual_length


def _irregularity(measure: Measure, pickup: bool) -> UncheckedReason | None:
    """Why *measure* is not checked, or ``None``; *pickup* marks the opening anacrusis."""
    if isinstance(measure, CadenzaMeasure):
        return "cadenza"
    if not isinstance(measure, IrregularMeasure):
        return None
    nominal = measure.nominal_length
    if pickup and nominal is not None and _length(measure) < nominal:
        return None
    if isinstance(measure, MeasureConstituent):
        return "split_measure"
    return "irregular_length"


def _overrides(oscillator: Oscillator) -> bool | str:
    """What *oscillator*'s meter overrides: ``True``, a definition's name, or ``False``."""
    meter = oscillator.meter
    return meter.overrides if isinstance(meter, DefinitionReference) else False


def _meter_name(oscillator: Oscillator) -> str | None:
    meter = oscillator.meter
    return meter.use if isinstance(meter, DefinitionReference) else meter


def _chain(resolved: ResolvedReading) -> list[Oscillator]:
    """The reading's first oscillator and the meter oscillators succeeding it.

    An oscillator whose meter overrides does not continue the chain: it
    takes over a stretch of it (:func:`_overridden`).
    """
    oscillators = [
        oscillator
        for oscillator in resolved.oscillators
        if _overrides(oscillator) is False
    ]
    first = oscillators[0]
    if first.meter is None:
        raise ValueError(
            f"oscillator {quote_id(first.id)} begins the reading but states no meter, "
            "so the reading has no measures to compare"
        )
    chain = [first]
    while (until := _until(resolved, chain[-1])) is not None:
        successor = next(
            (
                oscillator
                for oscillator in oscillators
                if oscillator.meter is not None
                and oscillator.id not in {item.id for item in chain}
                and _begin(resolved, oscillator, "pulse") == until
            ),
            None,
        )
        if successor is None:
            break
        chain.append(successor)
    return chain


def _begin(
    resolved: ResolvedReading, oscillator: Oscillator, layer: str = _MEASURE
) -> Coordinate:
    """Where *oscillator* starts on the axis: the start of unit 0 of its *layer*."""
    try:
        return resolved.get_coordinate_for(MetricAddress.of({layer: 0}, oscillator.id))
    except KeyError as error:
        raise ValueError(
            f"oscillator {quote_id(oscillator.id)} has a meter without a measure layer, "
            "so its measures cannot be compared"
        ) from error


def _until(resolved: ResolvedReading, oscillator: Oscillator) -> Coordinate | None:
    until = oscillator.until
    if until is None:
        return None
    if until.oscillator is None:
        until = MetricAddress(oscillator=oscillator.id, counts=until.counts)
    return resolved.get_coordinate_for(until)


@dataclass(frozen=True, slots=True)
class _Stretch:
    """A stretch of the timeline whose measures are one oscillator's, in quarters."""

    oscillator: Oscillator
    begin: Fraction
    stop: Fraction


def _overridden(
    resolved: ResolvedReading,
    chain: list[Oscillator],
    end: Fraction,
    scale: Fraction,
) -> list[_Stretch]:
    """The stretches of the chain, each taken over by an overriding meter replaced.

    The overriding oscillators are taken in the order they are placed; each
    takes over the stretches of the oscillators it overrides: placed before
    it, in another reading, and using the definition it names (any, for
    ``True``).
    """

    def quarters(value: Coordinate) -> Fraction:
        return Fraction(value.value) * scale

    stretches: list[_Stretch] = []
    for oscillator in chain:
        until = _until(resolved, oscillator)
        begin = quarters(_begin(resolved, oscillator))
        stop = end if until is None else quarters(until)
        if begin < stop:
            stretches.append(_Stretch(oscillator, begin, stop))
    reading_of = {
        oscillator.id: reading.id
        for reading in resolved.metric_map.varied_chain(resolved.reading)
        for oscillator in reading.oscillators
    }
    placed = list(resolved.oscillators)
    for position, overriding in enumerate(placed):
        flag = _overrides(overriding)
        if flag is False:
            continue
        earlier = {oscillator.id for oscillator in placed[:position]}
        taken = [
            stretch
            for stretch in stretches
            if stretch.oscillator.id in earlier
            and reading_of[stretch.oscillator.id] != reading_of[overriding.id]
            and (flag is True or _meter_name(stretch.oscillator) == flag)
        ]
        until = _until(resolved, overriding)
        begin = quarters(_begin(resolved, overriding))
        stop = end if until is None else quarters(until)
        taken = [item for item in taken if item.begin < stop and begin < item.stop]
        if not taken or stop <= begin:
            continue
        kept = [item for item in stretches if item not in taken]
        for item in taken:
            if item.begin < begin:
                kept.append(_Stretch(item.oscillator, item.begin, begin))
            if stop < item.stop:
                kept.append(_Stretch(item.oscillator, stop, item.stop))
        kept.append(_Stretch(overriding, begin, stop))
        stretches = sorted(kept, key=lambda item: item.begin)
    return stretches


def _spans(
    resolved: ResolvedReading, stretches: list[_Stretch], scale: Fraction
) -> list[_Span]:
    """The measures of the stretches, in quarters: from barline to barline."""
    spans: list[_Span] = []
    unit = resolved.metric_map.unit
    for stretch in stretches:
        oscillator, begin, stop = stretch.oscillator, stretch.begin, stretch.stop
        ticks = resolved.get_ticks(
            _MEASURE,
            oscillator=oscillator.id,
            start=Coordinate(begin / scale, unit),
            end=Coordinate(stop / scale, unit),
        )
        bounds = sorted({begin, *(Fraction(tick.value) * scale for tick in ticks)})
        for start, finish in zip(bounds, [*bounds[1:], stop], strict=True):
            address = resolved.get_address_at(
                Coordinate(start / scale, resolved.metric_map.unit),
                oscillator=oscillator.id,
                layers=(_MEASURE,),
            )
            spans.append(_Span(address, start, finish))
    return spans
