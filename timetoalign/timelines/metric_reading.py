"""A reading of a metric map placed on its timeline, its queries and its text plots.

:class:`ResolvedReading` places the oscillators of one reading of a
:class:`~timetoalign.timelines.metric.MetricMap`, with those of the readings it
varies, and answers the queries on it: the ticks of a layer, the weight and
the labels at a position, the position of an address and the address of a
position, the time of a position through a tempo map, and a text plot of a
stretch.

Every layer is held as a periodic set of ticks (a period and the offsets of
one period), so a query at measure 3000 costs what one at measure 3 does: no
tick is generated outside the stretch asked for.

Metric positions are whole notes from where the reading begins (pulses under
an unknown pulse), always exact. A float on a float axis is read as the
decimal it writes, on a fraction axis as the binary fraction it holds, as its
coordinate holds it (:func:`~timetoalign.timelines.metric.exact_position`).
"""

from __future__ import annotations

import bisect
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from fractions import Fraction
from math import lcm
from numbers import Real

from timetoalign.core import Coordinate, Domain, TimeUnit
from timetoalign.core.ids import quote_id
from timetoalign.core.time import format_number
from timetoalign.timelines.metric import (
    UNKNOWN_PULSE,
    DefinitionKind,
    DefinitionReference,
    DefinitionUse,
    ExactValue,
    MetricAddress,
    MetricDefinition,
    MetricLayer,
    MetricMap,
    Oscillator,
    Reading,
    TempoMap,
    Weight,
    exact_position,
    oscillator_layer_keys,
    rank_counts,
)

__all__ = ["Position", "ResolvedReading", "plot_definition"]

Position = int | float | Fraction | Coordinate
"""A position on the timeline's axis: a raw value or a coordinate."""

_ROLE_UPPER = {"beat": "measure", "hyperbeat": "hypermeasure"}
"""The role a label counts within."""


# region Ticks


@dataclass(frozen=True)
class _Ticks:
    """A periodic set of positions: ``offsets + k * period`` for every integer k.

    Built through :meth:`build`, which reduces the period to the smallest that
    describes the set, so that two equal sets compare and hash equal. A tick
    has a global index ``g``: the ``g % n``-th offset of period ``g // n``.
    """

    period: Fraction
    offsets: tuple[Fraction, ...]

    @classmethod
    def build(cls, period: Fraction, positions: Sequence[Fraction]) -> _Ticks:
        offsets = sorted({position % period for position in positions})
        count = len(offsets)
        for repeats in range(count, 1, -1):
            if count % repeats:
                continue
            step, part = period / repeats, count // repeats
            if all(offsets[j + part] == offsets[j] + step for j in range(count - part)):
                return cls(step, tuple(offsets[:part]))
        return cls(period, tuple(offsets))

    def __contains__(self, position: object) -> bool:
        if isinstance(position, bool) or not isinstance(position, int | Fraction):
            return False
        position = Fraction(position)
        rest = position - (position // self.period) * self.period
        index = bisect.bisect_left(self.offsets, rest)
        return index < len(self.offsets) and self.offsets[index] == rest

    def shifted(self, distance: Fraction) -> _Ticks:
        """The same ticks moved by *distance*."""
        return _Ticks.build(self.period, [offset + distance for offset in self.offsets])

    def at(self, index: int) -> Fraction:
        """The position of the tick of global *index*."""
        period, rest = divmod(index, len(self.offsets))
        return self.offsets[rest] + period * self.period

    def first_index_from(self, position: Fraction) -> int:
        """The index of the first tick at or after *position*."""
        period = position // self.period
        rest = bisect.bisect_left(self.offsets, position - period * self.period)
        return period * len(self.offsets) + rest

    def last_index_to(self, position: Fraction) -> int:
        """The index of the last tick at or before *position*."""
        period = position // self.period
        rest = bisect.bisect_right(self.offsets, position - period * self.period) - 1
        return period * len(self.offsets) + rest

    def between(self, start: Fraction, end: Fraction) -> Iterator[Fraction]:
        """The ticks in ``[start, end)``, in order, generated lazily."""
        index = self.first_index_from(start)
        while (position := self.at(index)) < end:
            yield position
            index += 1


class _Cursor:
    """A walk along a layer's ticks for values that never decrease.

    :meth:`last_to` answers what :meth:`_Ticks.last_index_to` does (with
    *strict*, the last tick before the value instead): the first value by
    search, every later one by stepping on from the answer before, so that
    over a stretch each tick is visited once.
    """

    def __init__(self, ticks: _Ticks, *, strict: bool = False) -> None:
        self.ticks = ticks
        self.strict = strict
        self.index = 0
        #: The position of the tick of :attr:`index`, once a value was given.
        self.position = Fraction(0)
        self._next: Fraction | None = None

    def last_to(self, value: Fraction) -> int:
        """The index of the last tick at (unless strict) or before *value*."""
        if self._next is None:
            ticks = self.ticks
            self.index = (
                ticks.first_index_from(value) - 1
                if self.strict
                else ticks.last_index_to(value)
            )
            self.position = ticks.at(self.index)
            self._next = ticks.at(self.index + 1)
        while self._next < value or (not self.strict and self._next == value):
            self.index += 1
            self.position = self._next
            self._next = self.ticks.at(self.index + 1)
        return self.index


def _stack(definition: MetricDefinition) -> list[_Ticks]:
    """The unshifted ticks of every layer of *definition*, its downbeat at 0."""
    first = definition.layers[0].pulse
    pulse = Fraction(1) if first is None or first == UNKNOWN_PULSE else Fraction(first)
    current = _Ticks(pulse, (Fraction(0),))
    stack = [current]
    for layer in definition.layers[1:]:
        grouping = layer.grouping
        sizes: tuple[int | Fraction, ...] = (
            grouping if isinstance(grouping, tuple) else (grouping or 1,)
        )
        if all(isinstance(size, int) for size in sizes):
            # Counts of units of the layer below; the list cycles.
            count, whole = len(current.offsets), int(sum(sizes))
            span = lcm(whole, count)
            indices: list[int] = []
            reached = 0
            for _ in range(span // whole):
                for size in sizes:
                    indices.append(reached)
                    reached += int(size)
            current = _Ticks.build(
                current.period * (span // count),
                [current.at(index) for index in indices],
            )
        else:
            # A fractional size: a multiple of the first unit of the layer below.
            below = current.at(1) - current.at(0)
            starts: list[Fraction] = []
            total = Fraction(0)
            for size in sizes:
                starts.append(total)
                total += Fraction(size) * below
            current = _Ticks.build(total, starts)
        stack.append(current)
    return stack


# endregion


# region Placing oscillators


@dataclass(frozen=True)
class _Layer:
    """One layer of a placed oscillator."""

    ticks: _Ticks
    #: The list's cycle shift: a unit of the layer starts this much before its tick.
    cut: Fraction
    metric_layer: MetricLayer
    hyper: bool


@dataclass
class _Placed:
    """An oscillator placed on the metric axis."""

    oscillator: Oscillator
    reading: Reading
    start: Fraction
    layers: tuple[_Layer, ...]
    names: dict[bool, str | None]
    #: The index in :attr:`layers` of the one layer each address key names.
    keys: dict[str, int]
    until: Fraction | None = None
    #: Stretches where the meter (False) or hypermeter (True) is switched off.
    off: dict[bool, list[tuple[Fraction, Fraction | None]]] = field(
        default_factory=lambda: {False: [], True: []}
    )

    def active(self, position: Fraction) -> bool:
        return self.start <= position and (self.until is None or position < self.until)

    def layer(self, key: str) -> _Layer:
        """The one layer answering to *key*: a role, a name, or ``pulse`` (the lowest)."""
        return self.layers[self.place(key)]

    def place(self, key: str) -> int:
        """The index in :attr:`layers` of the layer answering to *key*."""
        index = self.keys.get(key)
        if index is None:
            available = sorted(name for name in self.keys if name != "pulse")
            raise KeyError(
                f"oscillator {quote_id(self.oscillator.id)} has no layer {key!r}. "
                f"Available layers: {['pulse', *available]}"
            )
        return index

    def ranked(self, keys: Sequence[str]) -> list[str]:
        """*keys*, ranked by the oscillator's layers, the highest first."""
        return sorted(keys, key=self.place, reverse=True)


@dataclass
class _Merged:
    """The active layers ticking at the same places, counted as one."""

    ticks: _Ticks
    metric_layer: MetricLayer
    roles: list[str]
    #: The cycle shift of the list each role comes from.
    cuts: dict[str, Fraction]
    #: The place in the order of placement of the oscillator each role comes
    #: from: of two layers holding one role, the one placed first counts it.
    origins: dict[str, int]
    #: The meter or hypermeter, the oscillator and the place (1 the lowest)
    #: of the layer that came first, which tell equal labels apart in a plot.
    definition: str | None
    oscillator: str
    place: int

    @property
    def label(self) -> str:
        """The row name of a plot: the name, else the roles, else ``pulse``."""
        return (
            self.metric_layer.name
            or "/".join(self.roles)
            or ("pulse" if self.metric_layer.is_pulse else "layer")
        )


#: The row names of a plot, from the plainest: the label, then with the
#: meter or hypermeter, the oscillator, the oscillator and the layer's place.
_ROW_NAMES: tuple[Callable[[_Merged], str], ...] = (
    lambda item: item.label,
    lambda item: f"{item.label} ({item.definition})",
    lambda item: f"{item.label} ({item.oscillator})",
    lambda item: f"{item.label} ({item.oscillator}, layer {item.place})",
)


def _place(
    definition: MetricDefinition,
    start_beat: ExactValue | None,
    cycle_shift: ExactValue | None,
    start: Fraction,
    hyper: bool,
) -> list[_Layer]:
    """The layers of *definition* placed to begin at *start*.

    The cycle starts where the oscillator starts; ``cycle_shift`` moves every
    tick later against it, ``start_beat`` instead names the beat the
    oscillator begins on (labels counted on the beat, or hyperbeat, layer),
    and a layer's ``phase_shift`` moves that layer only.
    """
    stack = _stack(definition)
    shift = Fraction(cycle_shift or 0)
    if start_beat is None:
        origin = shift
    else:
        role = "hyperbeat" if hyper else "beat"
        counted = next(
            (
                ticks
                for ticks, layer in zip(stack, definition.layers, strict=True)
                if role in layer.role
            ),
            stack[0],
        )
        beat = Fraction(start_beat)
        whole = int(beat)
        earlier, later = counted.at(whole - 1), counted.at(whole)
        origin = -(earlier + (beat - whole) * (later - earlier))
    return [
        _Layer(
            ticks.shifted(start + origin + Fraction(layer.phase_shift or 0)),
            shift,
            layer,
            hyper,
        )
        for ticks, layer in zip(stack, definition.layers, strict=True)
    ]


class _Engine:
    """The placed oscillators of a reading and of the readings it varies."""

    def __init__(
        self,
        meters: Mapping[str, MetricDefinition],
        hypermeters: Mapping[str, MetricDefinition],
        chain: Sequence[Reading],
    ) -> None:
        self._named = {False: meters, True: hypermeters}
        self.placed: list[_Placed] = []
        self.by_id: dict[str, _Placed] = {}
        for reading in chain:
            for oscillator in reading.oscillators:
                self._add(oscillator, reading)

    @property
    def first(self) -> _Placed:
        """The oscillator beginning the reading."""
        return self.placed[0]

    def oscillator(self, oscillator_id: str | None) -> _Placed:
        """The placed oscillator of an ID; ``None`` the first."""
        if oscillator_id is None:
            return self.first
        if oscillator_id not in self.by_id:
            raise KeyError(
                f"No oscillator {quote_id(oscillator_id)} in the reading. Available "
                f"oscillators: {list(self.by_id)}"
            )
        return self.by_id[oscillator_id]

    def _add(self, oscillator: Oscillator, reading: Reading) -> None:
        start = (
            self.resolve(oscillator.from_)
            if isinstance(oscillator.from_, MetricAddress)
            else Fraction(0)
        )
        layers: list[_Layer] = []
        names: dict[bool, str | None] = {False: None, True: None}
        overriding: dict[bool, bool | str] = {False: False, True: False}
        used: list[tuple[DefinitionKind, str, MetricDefinition]] = []
        for hyper, use in ((False, oscillator.meter), (True, oscillator.hypermeter)):
            if use is None:
                continue
            definition, start_beat, cycle_shift = self._definition(use, hyper)
            if isinstance(use, DefinitionReference):
                names[hyper], overriding[hyper] = use.use, use.overrides
            elif isinstance(use, str):
                names[hyper] = use
            used.append(
                (
                    "hypermeter" if hyper else "meter",
                    use if isinstance(use, str) else use.use,
                    definition,
                )
            )
            layers += _place(definition, start_beat, cycle_shift, start, hyper)
        placed = _Placed(
            oscillator,
            reading,
            start,
            tuple(layers),
            names,
            oscillator_layer_keys(oscillator.id, used),
        )
        self.placed.append(placed)
        self.by_id[oscillator.id] = placed
        if oscillator.until is not None:
            placed.until = self.resolve(oscillator.until, own=placed)
            if placed.until <= start:
                raise ValueError(
                    f"the until of oscillator {quote_id(oscillator.id)}, "
                    f"{oscillator.until.to_dict()}, lies at or before its from (whole "
                    f"note {format_number(placed.until)}, from {format_number(start)}, "
                    "counted from where the reading begins)"
                )
        for hyper, flag in overriding.items():
            if flag is False:
                continue
            for other in self.placed:
                if other.reading.id != reading.id and (
                    flag is True or other.names[hyper] == flag
                ):
                    other.off[hyper].append((start, placed.until))

    def _definition(
        self, use: DefinitionUse, hyper: bool
    ) -> tuple[MetricDefinition, ExactValue | None, ExactValue | None]:
        """The definition a use names, with the phase keys that apply."""
        definition = self._named[hyper][use if isinstance(use, str) else use.use]
        start_beat, cycle_shift = definition.start_beat, definition.cycle_shift
        if isinstance(use, DefinitionReference):
            start_beat = start_beat if use.start_beat is None else use.start_beat
            cycle_shift = cycle_shift if use.cycle_shift is None else use.cycle_shift
        return definition, start_beat, cycle_shift

    # -- addresses ---------------------------------------------------------

    @staticmethod
    def _unit(placed: _Placed, layer: _Layer, count: int) -> tuple[Fraction, Fraction]:
        """Start and end of unit *count* of *layer*: from one ``|`` to the next.

        Unit 0 is what lies between the oscillator's start and its first
        ``|``, empty where the oscillator starts at one.
        """
        ticks, cut = layer.ticks, layer.cut
        first = ticks.first_index_from(placed.start + cut)
        if count == 0:
            return placed.start, ticks.at(first) - cut
        return ticks.at(first + count - 1) - cut, ticks.at(first + count) - cut

    @staticmethod
    def _label(below: _Layer, above: _Layer, tick: Fraction) -> int:
        """The label of a tick of *below*: counted from 1 at the last tick of *above*."""
        downbeat = above.ticks.at(above.ticks.last_index_to(tick))
        return (
            below.ticks.last_index_to(tick) - below.ticks.first_index_from(downbeat) + 1
        )

    def resolve(self, address: MetricAddress, own: _Placed | None = None) -> Fraction:
        """The metric position of *address*.

        The counts are ranked by the oscillator's layers, whatever order they
        are written in. The count on the highest layer names a unit of it,
        from one ``|`` to the next (0 the stretch before the first). Each
        lower count names the tick of its layer that bears that label,
        counted from 1 at the last tick of the next higher layer counted on:
        the second highest inside that unit, every further one between the
        tick named so far and the next tick of that higher layer.

        Raises:
            KeyError: If the address names no oscillator or layer of the reading.
            ValueError: If a count below the highest is 0, or names no tick
                of its unit.
        """
        placed = (
            own
            if address.oscillator is None and own is not None
            else self.oscillator(address.oscillator)
        )
        places = {key: placed.place(key) for key in address.layers}
        ranked = rank_counts(address, places, "the address")
        (key, count), inner = ranked[0], ranked[1:]
        above = placed.layer(key)
        start, end = self._unit(placed, above, count)
        if not inner:
            return start
        chosen = start
        for depth, (key, count) in enumerate(inner):
            below = placed.layer(key)
            if depth:
                start, end = chosen, above.ticks.at(
                    above.ticks.last_index_to(chosen) + 1
                )
            bearing = [
                tick
                for tick in below.ticks.between(start, end)
                if self._label(below, above, tick) == count
            ]
            if not bearing:
                raise ValueError(
                    f"the address {address.to_dict()} names {key} {count}, which is no "
                    f"tick of {key!r} in its unit"
                )
            chosen, above = bearing[0], below
        return chosen

    def address(
        self, position: Fraction, placed: _Placed, keys: Sequence[str]
    ) -> MetricAddress:
        """The address of *position* on *placed*, counting on the layers *keys*."""
        if not keys:
            raise ValueError("an address counts on at least one layer")
        keys = placed.ranked(keys)
        if position < placed.start:
            raise ValueError(
                f"position {format_number(position)} lies before oscillator "
                f"{quote_id(placed.oscillator.id)} starts"
            )
        above = placed.layer(keys[0])
        first = above.ticks.first_index_from(placed.start + above.cut)
        count = max(above.ticks.last_index_to(position + above.cut) - first + 1, 0)
        start = (
            placed.start
            if count == 0
            else above.ticks.at(first + count - 1) - above.cut
        )
        counts: list[tuple[str, int]] = [(keys[0], count)]
        chosen = start
        for depth, key in enumerate(keys[1:]):
            below = placed.layer(key)
            if depth:
                start = chosen
            # The position lies inside the unit, so the last tick of the layer at
            # or before it is the unit's, unless the unit holds none before it.
            index = below.ticks.last_index_to(position)
            chosen = below.ticks.at(index)
            if chosen < start:
                raise ValueError(
                    f"position {format_number(position)} lies before the first tick of "
                    f"{key!r} in its unit"
                )
            downbeat = above.ticks.at(above.ticks.last_index_to(chosen))
            counts.append((key, index - below.ticks.first_index_from(downbeat) + 1))
            above = below
        if len(keys) > 1 and chosen != position:
            raise ValueError(
                f"the position {format_number(position)} is no tick of {keys[-1]!r}; the "
                f"tick before it is at {format_number(chosen)} (whole notes from where the "
                "reading begins)"
            )
        return MetricAddress(oscillator=placed.oscillator.id, counts=tuple(counts))

    def addresses(
        self, positions: Sequence[Fraction], placed: _Placed, keys: Sequence[str]
    ) -> list[MetricAddress]:
        """The address of each of *positions*, in increasing order, as :meth:`address`
        gives it, in one walk along the layers: linear over the stretch.

        Raises:
            ValueError: As :meth:`address`, for the first position it refuses.
        """
        if not positions or not keys or positions[0] < placed.start:
            return [self.address(position, placed, keys) for position in positions]
        keys = placed.ranked(keys)
        layers = [placed.layer(key) for key in keys]
        top = layers[0]
        first = top.ticks.first_index_from(placed.start + top.cut)
        units = _Cursor(top.ticks)
        # Per inner layer: its last tick at the position, the last tick of the
        # layer above at that tick, and its own last tick before that one.
        inner = [
            (
                _Cursor(below.ticks),
                _Cursor(above.ticks),
                _Cursor(below.ticks, strict=True),
            )
            for above, below in zip(layers, layers[1:])
        ]
        oscillator = placed.oscillator.id
        result: list[MetricAddress] = []
        for position in positions:
            count = max(units.last_to(position + top.cut) - first + 1, 0)
            chosen = (
                placed.start
                if count == 0
                else top.ticks.at(first + count - 1) - top.cut
            )
            counts: list[tuple[str, int]] = [(keys[0], count)]
            refused = False
            for key, (ticking, above, before) in zip(keys[1:], inner):
                index = ticking.last_to(position)
                if ticking.position < chosen:
                    refused = True
                    break
                chosen = ticking.position
                above.last_to(chosen)
                counts.append((key, index - before.last_to(above.position)))
            if refused or (len(keys) > 1 and chosen != position):
                self.address(position, placed, keys)  # raises, naming the position
            result.append(MetricAddress(oscillator=oscillator, counts=tuple(counts)))
        return result

    # -- what ticks where --------------------------------------------------

    def merged_at(self, position: Fraction) -> list[_Merged]:
        """The distinct layers active at *position*, in the order of placement."""
        merged: list[_Merged] = []
        held: dict[_Ticks, _Merged] = {}
        for order, placed in enumerate(self.placed):
            if not placed.active(position):
                continue
            for place, layer in enumerate(placed.layers, 1):
                if any(
                    begin <= position and (end is None or position < end)
                    for begin, end in placed.off[layer.hyper]
                ):
                    continue
                item = held.get(layer.ticks)
                if item is None:
                    item = held[layer.ticks] = _Merged(
                        layer.ticks,
                        layer.metric_layer,
                        [],
                        {},
                        {},
                        placed.names[layer.hyper],
                        placed.oscillator.id,
                        place,
                    )
                    merged.append(item)
                for role in layer.metric_layer.role:
                    if role not in item.roles:
                        item.roles.append(role)
                        item.cuts[role] = layer.cut
                        item.origins[role] = order
        return merged

    @staticmethod
    def holder(merged: Sequence[_Merged], role: str) -> _Merged | None:
        """The layer of *merged* holding *role* for the first oscillator placed that
        holds it; ``None`` where no layer holds it. A later oscillator whose layer
        ticks where an earlier one's does adds its roles to that layer, which
        therefore need not be the first in *merged* to hold *role*."""
        holding = [item for item in merged if role in item.roles]
        return min(holding, key=lambda item: item.origins[role], default=None)

    def weight(self, position: Fraction) -> Weight:
        """The sum of the weights of the distinct layers ticking at *position*."""
        total: Weight = 0
        for item in self.merged_at(position):
            if position in item.ticks:
                total += item.metric_layer.weight
        return total

    def count(
        self, position: Fraction, lower: str, upper: str
    ) -> tuple[int | None, bool]:
        """The label of *position* on *lower* within *upper*, and whether a unit of
        *upper* starts there; each role taken from the first oscillator holding it.
        No label where the two roles are one layer or one of them is missing."""
        merged = self.merged_at(position)
        lo, up = self.holder(merged, lower), self.holder(merged, upper)
        if lo is None or up is None or lo is up:
            return None, False
        starts = (position + up.cuts[upper]) in up.ticks
        if position not in lo.ticks:
            return None, starts
        downbeat = up.ticks.at(up.ticks.last_index_to(position))
        return (
            lo.ticks.last_index_to(position) - lo.ticks.first_index_from(downbeat) + 1,
            starts,
        )


# endregion


# region The resolved reading


class ResolvedReading:
    """The queries on one reading of a metric map, its oscillators placed.

    Positions on the timeline's axis are given as raw values, coordinates or
    :class:`~timetoalign.timelines.metric.MetricAddress` addresses, and
    returned as coordinates in the timeline's unit and number type. On a
    score (an axis in quarters or whole notes) a reading's metric positions
    map exactly: quarters are four times the whole notes, counted from the
    first oscillator's ``from``. On a recording (seconds or milliseconds) the
    tempo map places them.

    Built by :meth:`MetricMap.resolve
    <timetoalign.timelines.metric.MetricMap.resolve>`.
    """

    def __init__(
        self, metric_map: MetricMap, reading: Reading, *, tempo_map: str | None = None
    ) -> None:
        self.metric_map = metric_map
        self.reading = reading
        self._engine = _Engine(
            metric_map.meters, metric_map.hypermeters, metric_map.varied_chain(reading)
        )
        if tempo_map is not None:
            metric_map.tempo_map(tempo_map)
        self._tempo_map = tempo_map
        self._clocks: dict[str, _Clock] = {}

    def __repr__(self) -> str:
        return f"ResolvedReading(reading={self.reading.id!r}, oscillators={len(self._engine.placed)})"

    @property
    def oscillators(self) -> tuple[Oscillator, ...]:
        """The placed oscillators, those of the varied readings first."""
        return tuple(placed.oscillator for placed in self._engine.placed)

    # -- the axis ----------------------------------------------------------

    @property
    def _unit(self) -> TimeUnit:
        return self.metric_map.unit

    def _origin(self) -> Fraction:
        """The first oscillator's ``from`` on the timeline's axis, 0 if it states none."""
        begins = self._engine.first.oscillator.from_
        return (
            self._exact(begins.value) if isinstance(begins, Coordinate) else Fraction(0)
        )

    def _exact(self, value: int | float | Fraction | Real) -> Fraction:
        """The exact value of a position on the timeline's axis.

        On a float axis a float is the decimal it writes; on a fraction axis
        the binary fraction it holds, as its coordinate holds it
        (:func:`~timetoalign.timelines.metric.exact_position`).
        """
        return exact_position(value, self.metric_map.number_type)

    def _is_exact(self) -> bool:
        begins = self._engine.first.oscillator.from_
        return not (isinstance(begins, Coordinate) and isinstance(begins.value, float))

    def _to_axis(self, position: Fraction) -> Coordinate:
        unit = self._unit
        if unit is TimeUnit.quarters:
            value = self._origin() + 4 * position
        elif unit is TimeUnit.whole_notes:
            value = self._origin() + position
        else:
            value = self._from_seconds(self._clock(None).seconds(position))
        return Coordinate(value, unit, number_type=self.metric_map.number_type)

    def _from_axis(self, value: Fraction) -> Fraction:
        unit = self._unit
        if unit is TimeUnit.quarters:
            return (value - self._origin()) / 4
        if unit is TimeUnit.whole_notes:
            return value - self._origin()
        return self._clock(None).position(self.to_seconds(value))

    def to_seconds(self, value: Fraction) -> Fraction:
        """A value on a recording's axis, in seconds."""
        if self._unit is TimeUnit.seconds:
            return value
        if self._unit is TimeUnit.milliseconds:
            return value / 1000
        raise ValueError(
            f"a reading maps to an axis in quarters, whole notes, seconds or milliseconds, "
            f"not {self._unit.value}"
        )

    def _from_seconds(self, value: Fraction) -> Fraction:
        return (
            value * 1000
            if self._unit is TimeUnit.milliseconds
            else self.to_seconds(value)
        )

    def _metric(self, at: Position | MetricAddress) -> Fraction:
        """The metric position of an address or a position on the timeline's axis."""
        if isinstance(at, MetricAddress):
            return self._engine.resolve(at)
        if isinstance(at, Coordinate):
            if at.unit is not self._unit:
                raise ValueError(
                    f"the coordinate {at} is not on the timeline's axis, which is in "
                    f"{self._unit.value}"
                )
            return self._from_axis(self._exact(at.value))
        if isinstance(at, bool) or not isinstance(at, Real):
            raise TypeError(
                f"a position is a number, a coordinate or an address, not {at!r}"
            )
        return self._from_axis(self._exact(at))

    def _clock(self, tempo_map: str | None) -> _Clock:
        chosen = tempo_map or self._tempo_map
        if chosen is None:
            clocks = [
                item
                for item in self.metric_map.tempo_maps
                if item.kind != "tempo_indication"
            ]
            if len(clocks) != 1:
                raise ValueError(
                    f"placing a position in seconds needs a tempo map; metric map "
                    f"{quote_id(self.metric_map.id)} holds {len(clocks)} that clock a "
                    f"recording: name one. Available tempo maps: "
                    f"{[item.id for item in self.metric_map.tempo_maps]}"
                )
            chosen = clocks[0].id
        if chosen not in self._clocks:
            self._clocks[chosen] = _Clock(self, self.metric_map.tempo_map(chosen))
        return self._clocks[chosen]

    @property
    def _seconds_origin(self) -> Fraction:
        """Where metric position 0 sounds: the ``from`` on a recording, else 0 s."""
        if self._unit.domain is Domain.physical:
            return self.to_seconds(self._origin())
        return Fraction(0)

    # -- queries -----------------------------------------------------------

    def get_coordinate_for(self, address: MetricAddress) -> Coordinate:
        """The position of *address* on the timeline's axis.

        Raises:
            KeyError: If the address names no oscillator or layer of the reading.
            ValueError: If an inner count names no tick of its unit.
        """
        return self._to_axis(self._engine.resolve(address))

    def get_address_at(
        self,
        at: Position | MetricAddress,
        *,
        oscillator: str | None = None,
        layers: Sequence[str] = ("measure", "beat"),
    ) -> MetricAddress:
        """The address of a position on an oscillator, counting on *layers*.

        The layers are ranked by the oscillator's, in whatever order they are
        given. The highest names the unit holding the position (1 from the
        first cycle start within the oscillator, 0 before it); every lower
        layer the label of a tick inside it. With more than one layer, the
        position must be a tick of the lowest.

        Args:
            at: The position.
            oscillator: The oscillator's ID; left out, the first.
            layers: The layers counted on.

        Raises:
            ValueError: If the position lies before the oscillator or is no
                tick of the lowest layer.
        """
        return self._engine.address(
            self._metric(at), self._engine.oscillator(oscillator), layers
        )

    def get_ticks(
        self,
        layer: str,
        *,
        oscillator: str | None = None,
        start: Position | MetricAddress | None = None,
        end: Position | MetricAddress | None = None,
    ) -> list[Coordinate]:
        """The ticks of one layer of one oscillator in a stretch, on the timeline's axis.

        The stretch is ``[start, end)`` within the oscillator's own, from its
        start to its ``until``. On a recording whose axis an observed tempo
        map places, an oscillator that runs on ends where the map's times
        end: an observed map places ticks only where it holds a time.

        Args:
            layer: The layer: ``pulse``, a role or a name.
            oscillator: The oscillator's ID; left out, the first.
            start: Where the stretch begins; left out, where the oscillator does.
            end: Where it ends; left out, at the oscillator's ``until``, else
                at the last time of an observed tempo map, that tick included.

        Raises:
            ValueError: If neither *end*, the oscillator's ``until`` nor an
                observed tempo map ends it.
        """
        placed, ticks = self._ticks(layer, oscillator, start, end)
        return [self._to_axis(tick) for tick in ticks]

    def get_addressed_ticks(
        self,
        layer: str,
        *,
        layers: Sequence[str] = ("measure", "beat"),
        oscillator: str | None = None,
        start: Position | MetricAddress | None = None,
        end: Position | MetricAddress | None = None,
    ) -> list[tuple[Coordinate, MetricAddress]]:
        """The ticks of a layer in a stretch with their addresses: a beat grid.

        Each tick's address counts on *layers* of the same oscillator and is
        taken from its exact metric position, so it holds on a float axis
        too, where a position read back from a float could fall beside the
        tick. The arguments are those of :meth:`get_ticks`.

        Raises:
            ValueError: If a tick is no tick of the lowest of *layers*.
        """
        placed, ticks = self._ticks(layer, oscillator, start, end)
        addresses = self._engine.addresses(ticks, placed, layers)
        return [
            (self._to_axis(tick), address)
            for tick, address in zip(ticks, addresses, strict=True)
        ]

    def _ticks(
        self,
        layer: str,
        oscillator: str | None,
        start: Position | MetricAddress | None,
        end: Position | MetricAddress | None,
    ) -> tuple[_Placed, list[Fraction]]:
        placed = self._engine.oscillator(oscillator)
        begin = (
            placed.start if start is None else max(self._metric(start), placed.start)
        )
        stop = placed.until if end is None else self._metric(end)
        last = self._observed_end() if stop is None else None
        if stop is None and last is None:
            raise ValueError(
                f"oscillator {quote_id(placed.oscillator.id)} runs on: name the end of the "
                "stretch"
            )
        ticks = placed.layer(layer).ticks
        if last is not None:
            # The last timed position is the stretch's last.
            return placed, [
                *ticks.between(begin, last),
                *([last] if last in ticks else []),
            ]
        assert stop is not None  # refused above
        if placed.until is not None:
            stop = min(stop, placed.until)
        return placed, list(ticks.between(begin, stop))

    def _observed_end(self) -> Fraction | None:
        """Where the times of an observed tempo map end, if one places the axis.

        The metric position of its last timed tick; ``None`` on a
        score, or where no single tempo map is chosen, or the one chosen
        states a rate instead of times.
        """
        if self._unit.domain is not Domain.physical:
            return None
        clocks = [
            item
            for item in self.metric_map.tempo_maps
            if item.kind != "tempo_indication"
        ]
        if self._tempo_map is None and len(clocks) != 1:
            return None
        return self._clock(None).end

    def get_weight_at(self, at: Position | MetricAddress) -> Weight:
        """The weight at a position: the sum of the weights of the distinct layers
        ticking there, over every active oscillator."""
        return self._engine.weight(self._metric(at))

    def get_label_at(
        self, at: Position | MetricAddress, role: str = "beat"
    ) -> int | None:
        """The label of a position: its beat in the measure, or (*role*
        ``hyperbeat``) its hyperbeat in the hypermeasure; ``None`` where that
        layer does not tick.

        Each role is counted on the first oscillator holding it. Where one
        layer is both beat and measure (fast 3/8) every tick is beat 1; where
        no hypermeter is stated, every measure is hyperbeat 1 of its own
        hypermeasure.
        """
        if role not in _ROLE_UPPER:
            raise ValueError(f"a label is counted on {list(_ROLE_UPPER)}, not {role!r}")
        position = self._metric(at)
        upper_role = _ROLE_UPPER[role]
        label, _ = self._engine.count(position, role, upper_role)
        if label is not None:
            return label
        merged = self._engine.merged_at(position)
        lower = self._engine.holder(merged, role)
        upper = self._engine.holder(merged, upper_role)
        if upper is None and role == "hyperbeat":
            measure = self._engine.holder(merged, "measure")
            return 1 if measure is not None and position in measure.ticks else None
        if lower is not None and lower is upper and position in lower.ticks:
            return 1
        return None

    def starts_unit_at(
        self, at: Position | MetricAddress, role: str = "measure"
    ) -> bool:
        """Whether a unit of the layer of *role* starts at a position: a ``|`` of
        the plots. Where no hypermeter is stated, every measure starts a
        hypermeasure."""
        position = self._metric(at)
        upper = self._engine.holder(self._engine.merged_at(position), role)
        if upper is None:
            return role == "hypermeasure" and self.starts_unit_at(at, "measure")
        return (position + upper.cuts[role]) in upper.ticks

    def get_seconds_for(
        self, at: Position | MetricAddress, *, tempo_map: str | None = None
    ) -> Coordinate:
        """The time of a position through a tempo map, in seconds.

        On a score this is how a tempo indication turns into seconds, which
        happens only when asked for. The seconds are exact where every value
        the clock reads is exact, a float otherwise.

        Args:
            at: The position.
            tempo_map: The tempo map's ID; left out, the one chosen for the
                reading.
        """
        clock = self._clock(tempo_map)
        seconds = clock.seconds(self._metric(at))
        return Coordinate(seconds if clock.exact else float(seconds), TimeUnit.seconds)

    def plot(
        self,
        length: ExactValue,
        *,
        by: str = "pulse",
        start: Position | MetricAddress | None = None,
    ) -> str:
        """Plot a stretch of the reading.

        Args:
            length: The length of the stretch, in whole notes.
            by: The layer of the first oscillator whose ticks give the
                columns: ``pulse``, a role or a name.
            start: Where the stretch begins; left out, where the reading does.

        Returns:
            The text plot: a row per layer (the top first, named by name, else
            by roles, else ``pulse``; layers ticking at the same places share
            one), the counting rows (``beats``, ``hyperbeats``) with ``|`` at
            every cycle start, and the weights. Where two layers of one name
            are active at the same place, that name's rows add the meter or
            hypermeter (``beat (six_four)``), else the oscillator, else the
            oscillator and the layer's place in it, whichever first tells
            them apart.
        """
        begin = Fraction(0) if start is None else self._metric(start)
        return _plot(self._engine, Fraction(length), by, begin)


class _Clock:
    """A tempo map clocking one resolved reading: metric positions to seconds and back."""

    def __init__(self, resolved: ResolvedReading, tempo_map: TempoMap) -> None:
        self.tempo_map = tempo_map
        self.exact = resolved._is_exact()  # noqa: SLF001 - the reading's own clock
        #: The metric position of the last tick an observed map times.
        self.end: Fraction | None = None
        self._observed: tuple[list[Fraction], list[Fraction]] | None = None
        self._segments: list[tuple[Fraction, Fraction, Fraction]] = []
        #: Where each segment starts, as a metric position and in seconds.
        self._starts: list[Fraction] = []
        self._start_times: list[Fraction] = []
        if tempo_map.kind == "modelled":
            return
        engine = resolved._engine  # noqa: SLF001 - the reading's own clock
        if tempo_map.kind == "observed":
            placed = engine.first
            ticks = placed.layer(tempo_map.per or "pulse").ticks
            first = ticks.first_index_from(placed.start)
            positions = [
                ticks.at(first + index) for index in range(len(tempo_map.times))
            ]
            self.end = positions[-1]
            self.exact = not any(
                isinstance(time.value, float) for time in tempo_map.times
            )
            times = [
                resolved.to_seconds(resolved._exact(time.value))  # noqa: SLF001
                for time in tempo_map.times
            ]
            self._observed = (positions, times)
            return
        physical = resolved.metric_map.unit.domain is Domain.physical
        for entry in tempo_map.entries:
            if entry.tempo.to_bpm is not None:
                raise NotImplementedError(
                    f"tempo map {quote_id(tempo_map.id)} states a ramp, which is not "
                    "converted to seconds yet"
                )
            self.exact &= "bpm" not in entry._float_rates  # noqa: SLF001
            bpm, per = entry.tempo.bpm, entry.per
            if bpm is None or per is None:
                raise ValueError(
                    f"an entry of tempo map {quote_id(tempo_map.id)} states no bpm or no "
                    "per, so it gives no seconds"
                )
            rate = Fraction(60) / (bpm * per)  # seconds per whole note
            base_position, base_time, base_rate = (
                self._segments[-1]
                if self._segments
                else (Fraction(0), resolved._seconds_origin, rate)  # noqa: SLF001
            )
            if isinstance(entry.at, MetricAddress):
                position = engine.resolve(entry.at)
                time = base_time + (position - base_position) * base_rate
            elif physical:
                self.exact = self.exact and not isinstance(entry.at.value, float)
                time = resolved.to_seconds(
                    resolved._exact(entry.at.value)  # noqa: SLF001
                )
                position = base_position + (time - base_time) / base_rate
            else:
                position = resolved._from_axis(  # noqa: SLF001
                    resolved._exact(entry.at.value)
                )
                time = base_time + (position - base_position) * base_rate
            if self._segments and position < base_position:
                raise ValueError(
                    f"the entries of tempo map {quote_id(tempo_map.id)} are not in order"
                )
            self._segments.append((position, time, rate))
        self._starts = [item[0] for item in self._segments]
        self._start_times = [item[1] for item in self._segments]

    def _refuse_modelled(self) -> None:
        if self.tempo_map.kind == "modelled":
            raise NotImplementedError(
                f"tempo map {quote_id(self.tempo_map.id)} is modelled; its ramps are stored "
                "and written back but not converted to seconds yet"
            )

    def seconds(self, position: Fraction) -> Fraction:
        """The time of a metric position."""
        self._refuse_modelled()
        if self._observed is not None:
            positions, times = self._observed
            return _interpolate(position, positions, times, self.tempo_map.id)
        index = max(bisect.bisect_right(self._starts, position) - 1, 0)
        start, time, rate = self._segments[index]
        return time + (position - start) * rate

    def position(self, seconds: Fraction) -> Fraction:
        """The metric position of a time."""
        self._refuse_modelled()
        if self._observed is not None:
            positions, times = self._observed
            return _interpolate(seconds, times, positions, self.tempo_map.id)
        index = max(bisect.bisect_right(self._start_times, seconds) - 1, 0)
        start, time, rate = self._segments[index]
        return start + (seconds - time) / rate


def _interpolate(
    value: Fraction, known: Sequence[Fraction], values: Sequence[Fraction], owner: str
) -> Fraction:
    """The linear interpolation of *value* between the points ``(known, values)``."""
    if not known[0] <= value <= known[-1]:
        raise ValueError(
            f"{format_number(value)} lies outside the observed ticks of tempo map "
            f"{quote_id(owner)}"
        )
    index = bisect.bisect_left(known, value)
    if known[index] == value:
        return values[index]
    share = (value - known[index - 1]) / (known[index] - known[index - 1])
    return values[index - 1] + share * (values[index] - values[index - 1])


# endregion


# region Text plots


def _plot(engine: _Engine, length: Fraction, by: str, start: Fraction) -> str:
    """The text plot of ``[start, start + length)``, columns at the ticks of *by*."""
    first = engine.first
    columns = list(first.layer(by).ticks.between(start, start + length))
    if not columns:
        raise ValueError(
            f"the stretch of {format_number(length)} whole notes from "
            f"{format_number(start)} holds no tick of {by!r}"
        )
    active = [engine.merged_at(column) for column in columns]
    # A label two distinct layers show in one column names its rows by the
    # plainest row name that tells all its layers apart in every column.
    row_name: dict[str, Callable[[_Merged], str]] = {}
    for label in dict.fromkeys(item.label for items in active for item in items):
        row_name[label] = next(
            name
            for name in _ROW_NAMES
            if all(
                len(set(shown)) == len(shown)
                for shown in (
                    [name(item) for item in items if item.label == label]
                    for items in active
                )
            )
        )
    names: list[str] = []
    marks: dict[str, dict[Fraction, str]] = {}
    for column, items in zip(columns, active, strict=True):
        for item in items:
            name = row_name[item.label](item)
            if name not in marks:
                names.append(name)
                marks[name] = {}
            marks[name][column] = "x" if column in item.ticks else "."
    weights = [format_number(engine.weight(column)) for column in columns]
    width = max(len(weight) for weight in weights) + 1

    def cell(mark: str, text: str) -> str:
        return (
            (mark + text).rjust(width) if mark == " " else mark + text.rjust(width - 1)
        )

    rows = [
        (name, "".join(cell(" ", marks[name].get(column, " ")) for column in columns))
        for name in reversed(names)
    ]
    for lower, upper in _ROLE_UPPER.items():
        cells: list[str] = []
        labelled = False
        for column in columns:
            label, starts = engine.count(column, lower, upper)
            labelled = labelled or label is not None
            cells.append(
                cell("|" if starts else " ", "." if label is None else str(label))
            )
        if labelled:
            rows.append((lower + "s", "".join(cells)))
    rows.append(("weight", "".join(cell(" ", weight) for weight in weights)))
    pad = max(len(name) for name, _ in rows)
    return "\n".join(f"{name:>{pad}} {row}".rstrip() for name, row in rows)


def plot_definition(
    definition: MetricDefinition,
    length: ExactValue,
    *,
    by: str = "pulse",
    start: ExactValue = 0,
) -> str:
    """The text plot of a definition alone, its downbeat at 0 (see
    :meth:`MetricDefinition.plot <timetoalign.timelines.metric.MetricDefinition.plot>`).
    """
    hyper = any(role in ("hyperbeat", "hypermeasure") for role in definition.roles)
    named = {"definition": definition}
    oscillator = (
        Oscillator(id="oscillator", hypermeter="definition")
        if hyper
        else Oscillator(id="oscillator", meter="definition")
    )
    engine = _Engine(
        {} if hyper else named,
        named if hyper else {},
        [Reading(id="reading", oscillators=(oscillator,))],
    )
    return _plot(engine, Fraction(length), by, Fraction(start))


# endregion
