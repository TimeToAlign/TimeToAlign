"""The metric map of a timeline: its meters, hypermeters, readings and tempo maps.

A **meter** and a **hypermeter** are named definitions built the same way
(:class:`MetricDefinition`): a list of layers (:class:`MetricLayer`), bottom-up.
The first layer is the **pulse**, a note value in whole notes; every further
layer groups units of the layer below. A layer ticks where one of its units
begins, and the **weight** of a point is the sum of the weights of the layers
ticking there, layers that tick at the same places counted once. Roles
(``beat``, ``measure`` in a meter, ``hyperbeat``, ``hypermeasure`` in a
hypermeter) tell which layer is counted as what.

A **reading** (:class:`Reading`) is one interpreter's array of oscillators
(:class:`Oscillator`): uses of a meter, a hypermeter or both over a stretch of
the timeline. The first oscillator begins the reading; every later one starts
at an **address** (:class:`MetricAddress`), counts on the layers of an earlier
oscillator, and may stop at another. A reading may vary another, adding its
oscillators to the other's and switching some of them off where it says
``overrides``.

A **tempo map** (:class:`TempoMap`) is a clock on one layer: it turns the
reading's positions into seconds.

:class:`MetricMap` holds all of these for one timeline. :meth:`MetricMap.resolve`
places a reading's oscillators and answers the queries on it
(:class:`~timetoalign.timelines.metric_reading.ResolvedReading`): the ticks of a layer, the weight and the labels at a
position, an address's position and a position's address. Metric positions are
exact: a fraction axis receives and returns ``Fraction`` values, never floats.
"""

from __future__ import annotations

import warnings
from collections.abc import Mapping, Sequence
from copy import deepcopy
from dataclasses import dataclass
from fractions import Fraction
from functools import cached_property
from numbers import Rational, Real
from typing import TYPE_CHECKING, Any, ClassVar, Literal, Self, TypeAlias, get_args

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    PrivateAttr,
    ValidationInfo,
    field_validator,
    model_validator,
)

from timetoalign.core import (
    BeatPolicy,
    Coordinate,
    Duration,
    Measure,
    NumberType,
    Tempo,
    TimeUnit,
)
from timetoalign.core.ids import (
    METRIC_MAP_PREFIX,
    OSCILLATOR_PREFIX,
    READING_PREFIX,
    TEMPO_MAP_PREFIX,
    _refuse_held_ids,
    content_minter,
    minting_from,
    quote_id,
    validate_id,
)
from timetoalign.core.provenance import Provenance
from timetoalign.core.time import format_number, number_from_json, number_to_json
from timetoalign.timelines.flowcontrol import _provenance_entries, _read_provenance
from timetoalign.timelines.manifest import (
    axis_value_from_json,
    axis_value_to_json,
    read_id,
    read_name,
    require_object,
    spell,
)

if TYPE_CHECKING:
    from timetoalign.timelines import metric_reading
    from timetoalign.timelines.metric_reading import _Engine, _Placed
    from timetoalign.timelines.structure import MeasureMap

__all__ = [
    "HYPERMETER_ROLES",
    "METER_ROLES",
    "DefinitionReference",
    "MetricAddress",
    "MetricDefinition",
    "MetricLayer",
    "MetricMap",
    "Oscillator",
    "Reading",
    "TempoEntry",
    "TempoMap",
]

MetricRole: TypeAlias = Literal["beat", "measure", "hyperbeat", "hypermeasure"]
"""What a layer is counted as."""
METER_ROLES: tuple[MetricRole, ...] = ("beat", "measure")
"""The roles a layer of a meter may have."""
HYPERMETER_ROLES: tuple[MetricRole, ...] = ("hyperbeat", "hypermeasure")
"""The roles a layer of a hypermeter may have."""
DefinitionKind: TypeAlias = Literal["meter", "hypermeter"]
"""The two kinds of definition, which differ only in their roles."""
TempoKind: TypeAlias = Literal["steady", "observed", "modelled", "tempo_indication"]
"""The kinds of tempo map: a steady grid, observed times of a layer's ticks, a
performance model with ramps, and a score's tempo indication."""

UNKNOWN_PULSE = "unknown"
"""The pulse of a source that counts beats without stating their note value."""

ExactValue: TypeAlias = int | Fraction
"""An exact number of the format: a JSON integer or a ``[n, d]`` pair."""
Weight: TypeAlias = int | float
"""A layer's weight: a number of the format, an integer or a float."""

_KINDS: tuple[DefinitionKind, ...] = ("meter", "hypermeter")

_FROZEN = ConfigDict(
    frozen=True, strict=True, arbitrary_types_allowed=True, populate_by_name=True
)


# region JSON helpers


def _read_exact(value: object, what: str) -> ExactValue:
    """Read an integer or a ``[n, d]`` fraction; refuse floats and booleans."""
    if isinstance(value, bool) or not isinstance(value, int | list):
        raise ValueError(
            f"{what} must be an integer or a fraction [n, d], not {spell(value)}"
        )
    read = number_from_json(value)
    return read if isinstance(read, int) else Fraction(read)


def exact_value(value: int | float | Fraction | Real) -> Fraction:
    """The exact value of a number of the format, a float read as the decimal it writes.

    A JSON number on a float axis is the decimal its file writes: ``0.061``
    is 61/1000, read from the float's shortest round-trip spelling
    (:func:`repr` of the Python ``float``, so a NumPy float reads as the
    plain float of its value), not the binary fraction the float holds. This
    reads what was written; it guesses no ratio. Integers and Fractions
    (any rational number, a NumPy integer too) are themselves, held as
    Python integers.
    """
    if isinstance(value, Rational):
        return Fraction(int(value.numerator), int(value.denominator))
    return Fraction(repr(float(value)))


def exact_position(
    value: int | float | Fraction | Real, number_type: NumberType
) -> Fraction:
    """The exact value of a position on an axis of *number_type*.

    On a float axis a float is the decimal it writes (:func:`exact_value`).
    On a fraction axis a float is the binary fraction it holds, as
    :class:`~timetoalign.core.Coordinate` converts it, so a raw float and
    its coordinate are the same position. Integers and Fractions are
    themselves on every axis.
    """
    if number_type is NumberType.float or isinstance(value, Rational):
        return exact_value(value)
    return Fraction(float(value))


def _note_value_refusal(what: str, shown: str) -> ValueError:
    return ValueError(
        f"{what} is a note value, a Fraction [n, d] in whole notes ([1, 1] for a "
        f"whole note), not {shown}"
    )


def _read_note_value(value: object, what: str) -> Fraction:
    """Read a note value, which the format writes as a ``[n, d]`` pair only."""
    if not isinstance(value, list):
        raise _note_value_refusal(what, spell(value))
    return Fraction(number_from_json(value))


def _check_note_value(value: object, what: str) -> object:
    """Refuse a note value that is no Fraction (an integer counts, it measures no time)."""
    if not isinstance(value, Fraction):
        raise _note_value_refusal(what, repr(value))
    return value


def _check_shift(
    value: int | Fraction | None, pulse_is_unknown: bool, what: str
) -> None:
    """Refuse a shift whose form its pulse rules out.

    Under a pulse that is a note value a shift is a note value, a Fraction in
    whole notes; under ``pulse: unknown`` it is an integer count of pulses.
    """
    if value is None:
        return
    if pulse_is_unknown and not isinstance(value, int):
        raise ValueError(
            f"{what} {format_number(value)} is a note value, but the pulse is unknown: "
            "write an integer count of pulses"
        )
    if not pulse_is_unknown and isinstance(value, int):
        raise ValueError(
            f"{what} {value} is a count of pulses, but the pulse is a note value: "
            "write a Fraction [n, d] in whole notes"
        )


def _layer_owners(
    layers: Sequence[MetricLayer],
) -> tuple[dict[str, int], tuple[str, int, int] | None]:
    """Map every address key of a stack of layers to the index of its layer.

    The keys of a layer are its roles and its name, and ``pulse`` for the
    lowest layer. Returns the map, and the first key two layers answer to
    (the key, the index holding it, the index answering too), or ``None``.
    """
    owners: dict[str, int] = {}
    for index, layer in enumerate(layers):
        keys = [*layer.role, *([] if layer.name is None else [layer.name])]
        if index == 0:
            keys.append("pulse")
        for key in dict.fromkeys(keys):
            held = owners.setdefault(key, index)
            if held != index:
                return owners, (key, held, index)
    return owners, None


def oscillator_layer_keys(
    oscillator: str,
    definitions: Sequence[tuple[DefinitionKind, str, MetricDefinition]],
) -> dict[str, int]:
    """Map every address key of an oscillator to the index of the layer answering to it.

    The layers are those of the oscillator's definitions, its meter's first:
    their roles, their names, and ``pulse`` for the lowest layer (the meter's
    pulse, or the hypermeter's where the oscillator uses no meter).

    Args:
        oscillator: The oscillator's ID, for the message.
        definitions: ``(kind, name, definition)`` of each definition the
            oscillator uses, the meter first.

    Raises:
        ValueError: If two layers answer to one key, which would make an
            address counting on it ambiguous.
    """
    labels: list[str] = []
    layers: list[MetricLayer] = []
    for kind, name, definition in definitions:
        for number, layer in enumerate(definition.layers, 1):
            labels.append(f"layer {number} of {kind} {name!r}")
            layers.append(layer)
    owners, clash = _layer_owners(layers)
    if clash is not None:
        key, held, index = clash
        raise ValueError(
            f"{labels[held]} and {labels[index]} of oscillator {quote_id(oscillator)} "
            f"both answer to {key!r}, which would make an address counting on it "
            "ambiguous: give each role and each name to one layer of the oscillator"
        )
    return owners


def _check_weight(value: object) -> None:
    """Refuse a weight that is no JSON number: a pair, a Fraction, a boolean."""
    if isinstance(value, bool) or not isinstance(value, int | float):
        shown = repr(value) if isinstance(value, Fraction) else spell(value)
        raise ValueError(
            f"a weight must be a number (an integer or a float), not {shown}"
        )


def _check_exact(value: object, what: str) -> None:
    """Refuse a value that is no int or Fraction (floats and booleans included)."""
    if isinstance(value, bool) or not isinstance(value, int | Fraction):
        raise ValueError(f"{what} must be an integer or a Fraction, not {value!r}")


def _held_provenance(value: object, kind: str, info: ValidationInfo) -> object:
    """Hold a provenance given as entries or their dictionaries as a tuple of entries."""
    element_id = info.data.get("id")
    what = f"{kind} {quote_id(element_id)}" if element_id else f"the {kind}"
    return _provenance_entries(value, what)


def _written_provenance(entries: tuple[Provenance, ...] | None) -> Any:
    return None if entries is None else [entry.to_dict() for entry in entries]


def _mint(prefix: str, content: object) -> str:
    return content_minter(prefix, content).mint(prefix)


# endregion


# region Values


class _MetricValue(BaseModel):
    """A frozen value of the metric map that keeps the keys its reader does not know."""

    model_config = _FROZEN

    _dict_keys: ClassVar[tuple[str, ...]] = ()
    _unknown_keys: dict[str, Any] = PrivateAttr(default_factory=dict[str, Any])

    def _keep_unknown(self, data: Mapping[str, Any]) -> Self:
        self._unknown_keys = {
            key: deepcopy(value)
            for key, value in data.items()
            if key not in self._dict_keys
        }
        return self

    def _written(self, fields: dict[str, Any]) -> dict[str, Any]:
        written = {key: value for key, value in fields.items() if value is not None}
        written.update(deepcopy(self._unknown_keys))
        return written


class MetricLayer(_MetricValue):
    """One layer of a meter or hypermeter.

    The first layer of a definition states the ``pulse`` (a note value in whole
    notes, or ``"unknown"`` for a source that counts beats without stating
    one); every other layer states a ``grouping``: how many units of the layer
    below make one of its units. A grouping is a positive integer, or a tuple
    of sizes that cycles (``(3, 2)``: after three, then after two, then three
    again); a size is a positive integer or a positive Fraction, which makes
    the layer tick at that multiple of the unit below.

    Attributes:
        pulse: The note value of the lowest layer, a Fraction in whole
            notes (``Fraction(1)`` for a whole note; an integer is refused,
            since an integer counts and measures no time).
        grouping: Units of the layer below per unit.
        role: What the layer is counted as: one or more of ``beat`` and
            ``measure`` in a meter, ``hyperbeat`` and ``hypermeasure`` in a
            hypermeter.
        name: A free name; a layer without a role is addressed by it.
        weight: The layer's weight where it ticks, 1 unless stated: an
            integer or a float, never a Fraction (the format writes a
            number).
        phase_shift: Moves this layer's ticks by a note value, a Fraction in
            whole notes (an integer count of pulses under an unknown pulse,
            which the definition checks); the layers above still group the
            unshifted units.

    Examples:
        >>> MetricLayer(pulse=Fraction(1, 4), role=("beat",)).to_dict()
        {'pulse': [1, 4], 'role': 'beat'}
        >>> MetricLayer.from_dict({"grouping": [3, [3, 2]]}).grouping
        (3, Fraction(3, 2))
    """

    _dict_keys: ClassVar[tuple[str, ...]] = (
        "pulse",
        "grouping",
        "role",
        "name",
        "weight",
        "phase_shift",
    )

    pulse: Fraction | Literal["unknown"] | None = None
    grouping: int | tuple[int | Fraction, ...] | None = None
    role: tuple[MetricRole, ...] = ()
    name: str | None = None
    weight: Weight = 1
    phase_shift: int | Fraction | None = None

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> MetricLayer:
        """Read a layer from its JSON object.

        Raises:
            ValueError: If the object is malformed (see the class).
        """
        require_object(data, "a layer")
        values: dict[str, Any] = {}
        if "pulse" in data:
            pulse = data["pulse"]
            values["pulse"] = (
                pulse
                if pulse == UNKNOWN_PULSE
                else _read_note_value(pulse, "the pulse")
            )
        if "grouping" in data:
            grouping = data["grouping"]
            if isinstance(grouping, list):
                values["grouping"] = tuple(
                    _read_exact(size, "a grouping size") for size in grouping
                )
            else:
                values["grouping"] = _read_exact(grouping, "a grouping")
        if "role" in data:
            role = data["role"]
            values["role"] = tuple(role) if isinstance(role, list) else (role,)
        if "name" in data:
            values["name"] = read_name(data, "a layer")
        if "weight" in data:
            values["weight"] = data["weight"]
        if "phase_shift" in data:
            values["phase_shift"] = _read_exact(data["phase_shift"], "a phase_shift")
        return cls(**values)._keep_unknown(data)

    @field_validator("role", mode="before")
    @classmethod
    def _one_role_or_many(cls, value: object) -> object:
        if isinstance(value, str):
            return (value,)
        if isinstance(value, list):
            return tuple(value)
        return value

    @field_validator("pulse", mode="before")
    @classmethod
    def _note_value_pulse(cls, value: object) -> object:
        if value is None or value == UNKNOWN_PULSE:
            return value
        return _check_note_value(value, "the pulse")

    @field_validator("weight", mode="before")
    @classmethod
    def _number_weight(cls, value: object) -> object:
        _check_weight(value)
        return value

    @field_validator("grouping", mode="before")
    @classmethod
    def _sizes_as_tuple(cls, value: object) -> object:
        if isinstance(value, list):
            return tuple(value)
        return value

    @model_validator(mode="after")
    def _check(self) -> MetricLayer:
        if (self.pulse is None) == (self.grouping is None):
            raise ValueError(
                "a layer states either a pulse (the first layer) or a grouping "
                "(every other layer)"
            )
        if isinstance(self.pulse, Fraction):
            if self.pulse <= 0:
                raise ValueError(f"the pulse must be positive, not {self.pulse}")
        if self.grouping is not None:
            sizes = (
                self.grouping if isinstance(self.grouping, tuple) else (self.grouping,)
            )
            if not sizes:
                raise ValueError("a grouping lists at least one size")
            for size in sizes:
                _check_exact(size, "a grouping size")
                if size <= 0:
                    raise ValueError(
                        f"a grouping must be a positive number, not {format_number(size)}"
                    )
        if len(set(self.role)) != len(self.role):
            raise ValueError(f"a layer states each role once, not {list(self.role)}")
        if self.phase_shift is not None:
            _check_exact(self.phase_shift, "a phase_shift")
        return self

    @property
    def is_pulse(self) -> bool:
        """Whether this is a definition's first layer, the pulse."""
        return self.pulse is not None

    def to_dict(self) -> dict[str, Any]:
        """Return the layer's JSON object, defaults left out."""
        grouping: Any = None
        if isinstance(self.grouping, tuple):
            grouping = [
                size if isinstance(size, int) else number_to_json(size)
                for size in self.grouping
            ]
        elif self.grouping is not None:
            grouping = number_to_json(self.grouping)
        pulse: Any = (
            self.pulse
            if self.pulse is None or self.pulse == UNKNOWN_PULSE
            else number_to_json(self.pulse)
        )
        role: Any = None
        if len(self.role) == 1:
            role = self.role[0]
        elif self.role:
            role = list(self.role)
        return self._written(
            {
                "pulse": pulse,
                "grouping": grouping,
                "role": role,
                "name": self.name,
                "weight": None if self.weight == 1 else number_to_json(self.weight),
                "phase_shift": (
                    None
                    if self.phase_shift is None
                    else number_to_json(self.phase_shift)
                ),
            }
        )


def _read_phase_keys(data: Mapping[str, Any], what: str) -> dict[str, Any]:
    values: dict[str, Any] = {}
    if "start_beat" in data:
        values["start_beat"] = _read_exact(
            data["start_beat"], f"the start_beat of {what}"
        )
    if "cycle_shift" in data:
        values["cycle_shift"] = _read_exact(
            data["cycle_shift"], f"the cycle_shift of {what}"
        )
    return values


def _check_phase_keys(
    start_beat: int | Fraction | None, cycle_shift: int | Fraction | None
) -> None:
    if start_beat is not None:
        _check_exact(start_beat, "a start_beat")
        if start_beat < 1:
            raise ValueError(
                f"a start_beat names a beat label, which counts from 1, not {start_beat}"
            )
    if cycle_shift is not None:
        _check_exact(cycle_shift, "a cycle_shift")


class MetricDefinition(_MetricValue):
    """A meter or a hypermeter: a list of layers, bottom-up.

    The first layer is the pulse, every further one a grouping of the layer
    below. A meter and a hypermeter are built in exactly the same way and
    differ in the roles their layers may have (:data:`METER_ROLES`,
    :data:`HYPERMETER_ROLES`), which the container checks.

    Attributes:
        layers: The layers, the pulse first.
        start_beat: The beat label the oscillator begins on when it does not
            begin at a cycle start; a fraction is a share of the beat
            (``Fraction(5, 3)``: two thirds through beat 1).
        cycle_shift: Moves every tick of the list later against the cycle
            start, a Fraction in whole notes (an anacrusis when positive);
            under an unknown pulse an integer count of pulses.

    Examples:
        A definition is built up layer by layer:

        >>> meter = MetricDefinition(layers=(MetricLayer(pulse=Fraction(1, 4), role="beat"),))
        >>> meter = meter.with_layer(MetricLayer(grouping=4, role="measure"))
        >>> print(meter.plot(2))
        measure  x . . . x . . .
           beat  x x x x x x x x
          beats |1 2 3 4|1 2 3 4
         weight  2 1 1 1 2 1 1 1
    """

    _dict_keys: ClassVar[tuple[str, ...]] = ("layers", "start_beat", "cycle_shift")

    layers: tuple[MetricLayer, ...]
    start_beat: int | Fraction | None = None
    cycle_shift: int | Fraction | None = None

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> MetricDefinition:
        """Read a definition from its JSON object.

        Raises:
            ValueError: If the object is malformed: no layer list, a list
                whose first layer is no pulse or with a pulse later, or a
                malformed layer.
        """
        require_object(data, "a definition", ("layers",))
        layers = data["layers"]
        if not isinstance(layers, list):
            raise ValueError("the layers of a definition must be a list")
        return cls(
            layers=tuple(MetricLayer.from_dict(layer) for layer in layers),
            **_read_phase_keys(data, "a definition"),
        )._keep_unknown(data)

    @field_validator("layers", mode="before")
    @classmethod
    def _layers_as_tuple(cls, value: object) -> object:
        if isinstance(value, list):
            return tuple(value)
        return value

    @model_validator(mode="after")
    def _check(self) -> MetricDefinition:
        if not self.layers:
            raise ValueError("a definition lists at least one layer, the pulse")
        if not self.layers[0].is_pulse:
            raise ValueError("the first layer of a definition must state the pulse")
        later = [
            index for index, layer in enumerate(self.layers[1:], 2) if layer.is_pulse
        ]
        if later:
            raise ValueError(
                f"only the first layer of a definition states a pulse; layer {later[0]} "
                "states one too"
            )
        self._check_keys()
        _check_phase_keys(self.start_beat, self.cycle_shift)
        unknown = self.pulse_is_unknown
        _check_shift(self.cycle_shift, unknown, "the cycle_shift of a definition")
        for number, layer in enumerate(self.layers, 1):
            _check_shift(
                layer.phase_shift,
                unknown,
                f"the phase_shift of layer {number} of a definition",
            )
        return self

    def _check_keys(self) -> None:
        """Refuse two layers answering to one address key (a role or a name).

        An address counts on a layer by role or by name, and ``pulse`` names
        the first layer; a key that two layers answer to would leave the
        address ambiguous.
        """
        _, clash = _layer_owners(self.layers)
        if clash is not None:
            key, held, index = clash
            raise ValueError(
                f"layers {held + 1} and {index + 1} of a definition both answer to "
                f"{key!r}, which would make an address counting on it "
                "ambiguous: give each role and each name to one layer"
            )

    @property
    def roles(self) -> tuple[MetricRole, ...]:
        """Every role of the definition's layers, bottom-up."""
        return tuple(role for layer in self.layers for role in layer.role)

    @property
    def pulse_is_unknown(self) -> bool:
        """Whether the pulse is ``unknown``, so that shifts count pulses."""
        return self.layers[0].pulse == UNKNOWN_PULSE

    def check_roles(self, kind: DefinitionKind, what: str) -> None:
        """Refuse a role that a definition of *kind* may not have.

        Raises:
            ValueError: Naming the role and *what*.
        """
        allowed = METER_ROLES if kind == "meter" else HYPERMETER_ROLES
        for role in self.roles:
            if role not in allowed:
                raise ValueError(
                    f"{what} is a {kind}, whose layers take the roles {list(allowed)}, "
                    f"not {role!r}"
                )

    def with_layer(self, layer: MetricLayer) -> MetricDefinition:
        """Return a copy with *layer* added on top."""
        grown = MetricDefinition(
            layers=(*self.layers, layer),
            start_beat=self.start_beat,
            cycle_shift=self.cycle_shift,
        )
        grown._unknown_keys = deepcopy(self._unknown_keys)
        return grown

    def plot(
        self, length: ExactValue, *, by: str = "pulse", start: ExactValue = 0
    ) -> str:
        """Plot the definition alone, placed with its downbeat at 0.

        Args:
            length: The length of the stretch, in whole notes (pulses under
                an unknown pulse).
            by: The layer whose ticks give the columns: ``pulse``, a role or
                a layer's name.
            start: Where the stretch begins, in whole notes from the downbeat.

        Returns:
            The text plot: a row per layer (the top first), the counting rows
            with ``|`` at every cycle start, and the weights.
        """
        from timetoalign.timelines.metric_reading import plot_definition

        return plot_definition(self, length, by=by, start=start)

    def to_dict(self) -> dict[str, Any]:
        """Return the definition's JSON object, defaults left out."""
        return self._written(
            {
                "start_beat": _optional_json(self.start_beat),
                "cycle_shift": _optional_json(self.cycle_shift),
                "layers": [layer.to_dict() for layer in self.layers],
            }
        )


def _optional_json(value: int | Fraction | float | None) -> Any:
    return None if value is None else number_to_json(value)


class DefinitionReference(_MetricValue):
    """A use of a named definition with changes for one oscillator.

    Attributes:
        use: The name of the definition.
        start_beat: Replaces the definition's ``start_beat``.
        cycle_shift: Replaces the definition's ``cycle_shift``.
        overrides: In a reading that varies another: ``True`` switches off,
            for the oscillator's stretch, every meter (or hypermeter) of the
            varied reading; a definition's name only those of its
            oscillators that use that definition.
    """

    _dict_keys: ClassVar[tuple[str, ...]] = (
        "use",
        "start_beat",
        "cycle_shift",
        "overrides",
    )

    use: str
    start_beat: int | Fraction | None = None
    cycle_shift: int | Fraction | None = None
    overrides: bool | str = False

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> DefinitionReference:
        """Read a reference from its JSON object (``{use: name, …}``)."""
        require_object(data, "a definition reference", ("use",))
        values = _read_phase_keys(data, f"the reference to {data['use']!r}")
        if "overrides" in data:
            overrides = data["overrides"]
            # The format writes no ``overrides: false``: a reference that
            # overrides nothing leaves the key out.
            if overrides is not True and not isinstance(overrides, str):
                raise ValueError(
                    f"overrides is true or a definition's name, not {spell(overrides)}; "
                    "a reference that overrides nothing leaves it out"
                )
            values["overrides"] = overrides
        return cls(use=data["use"], **values)._keep_unknown(data)

    @model_validator(mode="after")
    def _check(self) -> DefinitionReference:
        _check_phase_keys(self.start_beat, self.cycle_shift)
        return self

    def to_dict(self) -> dict[str, Any]:
        """Return the reference's JSON object, defaults left out."""
        return self._written(
            {
                "use": self.use,
                "start_beat": _optional_json(self.start_beat),
                "cycle_shift": _optional_json(self.cycle_shift),
                "overrides": None if self.overrides is False else self.overrides,
            }
        )


DefinitionUse: TypeAlias = str | DefinitionReference
"""How an oscillator states a meter or hypermeter: a definition's name, or a
reference to one with changes. A definition is always named, under the map's
``meters`` or ``hypermeters``."""


def _refuse_in_place(value: object, what: str) -> None:
    """Refuse a definition written in place of a definition's name."""
    if isinstance(value, MetricDefinition) or (
        isinstance(value, Mapping) and "use" not in value
    ):
        raise ValueError(
            f"{what} states a definition in place; it names one of the map's "
            "definitions, or refers to one as {use: name, …}"
        )


def _read_use(value: object, what: str) -> DefinitionUse:
    if isinstance(value, str):
        return value
    _refuse_in_place(value, what)
    if isinstance(value, dict):
        return DefinitionReference.from_dict(value)
    raise ValueError(
        f"{what} is a definition's name or {{use: name, …}}, not {spell(value)}"
    )


def _write_use(value: DefinitionUse | None) -> Any:
    if value is None or isinstance(value, str):
        return value
    return value.to_dict()


class MetricAddress(BaseModel):
    """A place named by counts on an oscillator's layers ("measure 177, beat 3").

    An address names an oscillator by its ID and counts on its layers, by role
    or by name (``pulse`` names its lowest layer). The counts are ranked by
    the oscillator's layers, never by the order they are written in:
    ``{beat: 3, measure: 3}`` and ``{measure: 3, beat: 3}`` are one address,
    equal and with one hash. The count on the highest layer counted on names
    a unit of that layer, from one cycle start (``|``) to the next: 1 the unit
    beginning at the first cycle start within the oscillator, 0 what lies
    before it. Each count on a lower layer is the label of a tick of its
    layer, counted from 1 at the last tick of the next higher layer counted
    on, as the plots count: in a 4/4 entered on beat 4, measure 0 is
    ``{measure: 0, beat: 4}``; it is 1 or more. A count may run past the
    oscillator's own ``until``. Without an oscillator, an address counts on
    the oscillator it is written in (allowed for ``until``).

    An address is distinct from a coordinate, a number on the timeline's axis.
    It is not one of the :class:`~timetoalign.core.events.Address` positions,
    which name a measure by its printed label and resolve through a measure
    map: this one counts units of a reading's layers and resolves through the
    reading, and has no text spelling.

    Attributes:
        oscillator: The ID of the oscillator counted on, or ``None``.
        counts: ``(layer, count)`` pairs, in the order written.

    Examples:
        >>> address = MetricAddress.of({"measure": 177, "beat": 3}, "oscillator_1")
        >>> address.to_dict()
        {'oscillator_1': {'measure': 177, 'beat': 3}}
        >>> MetricAddress.from_dict({"measure": 3}).oscillator is None
        True
    """

    model_config = _FROZEN

    oscillator: str | None = None
    counts: tuple[tuple[str, int], ...]

    @classmethod
    def of(
        cls, counts: Mapping[str, int], oscillator: str | None = None
    ) -> MetricAddress:
        """Build an address from a mapping of layers to counts."""
        return cls(oscillator=oscillator, counts=tuple(counts.items()))

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> MetricAddress:
        """Read an address: ``{oscillator: {layer: count, …}}`` or ``{layer: count, …}``.

        Raises:
            ValueError: If the object is neither form.
        """
        require_object(data, "an address")
        if len(data) == 1 and isinstance(next(iter(data.values())), dict):
            oscillator, counts = next(iter(data.items()))
            return cls(
                oscillator=read_id(oscillator, "an address's oscillator"),
                counts=_counts(counts),
            )
        return cls(counts=_counts(data))

    @field_validator("counts", mode="before")
    @classmethod
    def _counts_as_tuples(cls, value: object) -> object:
        if isinstance(value, list | tuple):
            return tuple(
                tuple(item) if isinstance(item, list) else item for item in value
            )
        return value

    @model_validator(mode="after")
    def _check(self) -> MetricAddress:
        if not self.counts:
            raise ValueError("an address counts on at least one layer")
        keys = [key for key, _ in self.counts]
        if len(set(keys)) != len(keys):
            raise ValueError(f"an address counts on each layer once, not {keys}")
        for key, count in self.counts:
            # Which count is the highest only the oscillator's layers tell
            # (rank_counts); none is below 0.
            if count < 0:
                raise ValueError(
                    f"the count of {key!r} in an address must be at least 0, not {count}"
                )
        if self.oscillator is not None:
            validate_id(self.oscillator)
        return self

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, MetricAddress):
            return NotImplemented
        return self._identity() == other._identity()

    def __hash__(self) -> int:
        return hash(self._identity())

    @property
    def layers(self) -> tuple[str, ...]:
        """The layers counted on, in the order written."""
        return tuple(key for key, _ in self.counts)

    def _identity(self) -> tuple[str | None, frozenset[tuple[str, int]]]:
        """What tells addresses apart: the oscillator and the counts, in any order."""
        return self.oscillator, frozenset(self.counts)

    def to_dict(self) -> dict[str, Any]:
        """Return the address's JSON object."""
        counts = dict(self.counts)
        return counts if self.oscillator is None else {self.oscillator: counts}


def rank_counts(
    address: MetricAddress, places: Mapping[str, int], what: str
) -> list[tuple[str, int]]:
    """The counts of *address*, ranked by the oscillator's layers, the highest first.

    Args:
        address: The address.
        places: The index, bottom-up, of the layer each key of the
            oscillator answers to (:func:`oscillator_layer_keys`); every key
            of the address is one of them.
        what: Where the address stands, for the message.

    Raises:
        ValueError: If a count on a layer below the highest counted on is
            below 1: only the highest layer has a unit 0, the pickup.
    """
    ranked = sorted(address.counts, key=lambda item: places[item[0]], reverse=True)
    highest = places[ranked[0][0]]
    for key, count in ranked:
        if places[key] < highest and count < 1:
            raise ValueError(
                f"{what}, {address.to_dict()}, counts {key} {count} inside "
                f"{ranked[0][0]} {ranked[0][1]}: the count of {key!r} in an address "
                f"must be at least 1, not {count}; only the address's highest layer "
                "has a unit 0, the pickup"
            )
    return ranked


def _counts(data: object) -> tuple[tuple[str, int], ...]:
    if not isinstance(data, dict) or not data:
        raise ValueError(
            f"an address counts on layers: {{layer: count}}, not {spell(data)}"
        )
    counts: list[tuple[str, int]] = []
    for key, count in data.items():
        if isinstance(count, bool) or not isinstance(count, int):
            raise ValueError(
                f"the count of {key!r} in an address must be an integer, not {spell(count)}"
            )
        counts.append((str(key), count))
    return tuple(counts)


def _read_place(
    value: object, key: str, owner: str, unit: TimeUnit, number_type: NumberType
) -> MetricAddress | Coordinate:
    """Read an address (an object) or a coordinate on the timeline's axis."""
    if isinstance(value, dict):
        return MetricAddress.from_dict(value)
    return axis_value_from_json(
        value, key=key, owner=owner, unit=unit, number_type=number_type
    )


def _write_place(value: MetricAddress | Coordinate | None) -> Any:
    if value is None:
        return None
    if isinstance(value, MetricAddress):
        return value.to_dict()
    return axis_value_to_json(value)


class Oscillator(_MetricValue):
    """One use of a meter, a hypermeter or both over a stretch of the timeline.

    Attributes:
        id: The oscillator's ID, unique in the manifest; minted from the
            content (prefix ``oscillator``) when none is given.
        meter: The meter: a definition's name, or a reference with changes
            (:class:`DefinitionReference`).
        hypermeter: The hypermeter, stated alike. At least one of the two.
        from_: Where it starts (written ``from``): an address on an earlier
            oscillator; on the first oscillator of a reading absent (where
            the timeline starts) or a coordinate on the timeline's axis.
        until: Where it stops, an address; absent, it runs on.
        provenance: Who states it and on what basis: its provenance entries
            (:class:`~timetoalign.core.provenance.Provenance`), written as
            the format's provenance array; one entry given is held as the
            tuple of that entry.
    """

    _dict_keys: ClassVar[tuple[str, ...]] = (
        "id",
        "meter",
        "hypermeter",
        "from",
        "until",
        "provenance",
    )

    id: str = ""
    meter: DefinitionUse | None = None
    hypermeter: DefinitionUse | None = None
    from_: MetricAddress | Coordinate | None = Field(default=None, alias="from")
    until: MetricAddress | None = None
    provenance: tuple[Provenance, ...] | None = None

    @classmethod
    def from_dict(
        cls, data: Mapping[str, Any], *, unit: TimeUnit, number_type: NumberType
    ) -> Oscillator:
        """Read an oscillator from its JSON object.

        Args:
            data: The oscillator object.
            unit: The unit of the timeline the metric map belongs to.
            number_type: The number type of that timeline.
        """
        require_object(data, "an oscillator", ("id",))
        oscillator_id = read_id(data["id"], "an oscillator")
        what = f"oscillator {quote_id(oscillator_id)}"
        values: dict[str, Any] = {"id": oscillator_id}
        for kind in _KINDS:
            if kind in data:
                values[kind] = _read_use(data[kind], f"the {kind} of {what}")
        if "from" in data:
            values["from_"] = _read_place(
                data["from"], "from", oscillator_id, unit, number_type
            )
        if "until" in data:
            values["until"] = MetricAddress.from_dict(
                require_object(data["until"], f"the until of {what}")
            )
        values["provenance"] = _provenance_entries(_read_provenance(data, what), what)
        return cls(**values)._keep_unknown(data)

    @field_validator("provenance", mode="before")
    @classmethod
    def _entries(cls, value: object, info: ValidationInfo) -> object:
        return _held_provenance(value, "oscillator", info)

    @field_validator("meter", "hypermeter", mode="before")
    @classmethod
    def _named(cls, value: object, info: ValidationInfo) -> object:
        element_id = info.data.get("id")
        owner = f"oscillator {quote_id(element_id)}" if element_id else "an oscillator"
        _refuse_in_place(value, f"the {info.field_name} of {owner}")
        return value

    @model_validator(mode="after")
    def _check(self) -> Oscillator:
        if self.meter is None and self.hypermeter is None:
            raise ValueError(
                f"oscillator {quote_id(self.id)} states neither a meter nor a hypermeter"
            )
        if not self.id:
            object.__setattr__(self, "id", _mint(OSCILLATOR_PREFIX, self._fields()))
        else:
            validate_id(self.id)
        return self

    def uses(self, kind: DefinitionKind) -> DefinitionUse | None:
        """The meter or the hypermeter, by *kind*."""
        return self.meter if kind == "meter" else self.hypermeter

    def _fields(self) -> dict[str, Any]:
        return {
            "meter": _write_use(self.meter),
            "hypermeter": _write_use(self.hypermeter),
            "from": _write_place(self.from_),
            "until": _write_place(self.until),
            "provenance": _written_provenance(self.provenance),
        }

    def to_dict(self) -> dict[str, Any]:
        """Return the oscillator's JSON object, absent keys left out."""
        return self._written({"id": self.id, **self._fields()})


class Reading(_MetricValue):
    """One interpreter's array of oscillators.

    Attributes:
        id: The reading's ID; minted (prefix ``reading``) when none is given.
        name: A free name.
        provenance: Who states the whole reading: its provenance entries,
            as for :class:`Oscillator`.
        varies: The ID of a reading this one varies: its oscillators are added
            to that reading's, whose meters or hypermeters a reference marked
            ``overrides`` switches off for its stretch.
        oscillators: The oscillators, the one beginning the reading first.
    """

    _dict_keys: ClassVar[tuple[str, ...]] = (
        "id",
        "name",
        "provenance",
        "varies",
        "oscillators",
    )

    id: str = ""
    name: str | None = None
    provenance: tuple[Provenance, ...] | None = None
    varies: str | None = None
    oscillators: tuple[Oscillator, ...] = ()

    @classmethod
    def from_dict(
        cls, data: Mapping[str, Any], *, unit: TimeUnit, number_type: NumberType
    ) -> Reading:
        """Read a reading from its JSON object.

        Args:
            data: The reading object.
            unit: The unit of the timeline the metric map belongs to.
            number_type: The number type of that timeline.
        """
        require_object(data, "a reading", ("id",))
        reading_id = read_id(data["id"], "a reading")
        what = f"reading {quote_id(reading_id)}"
        oscillators = data.get("oscillators", [])
        if not isinstance(oscillators, list):
            raise ValueError(f"the oscillators of {what} must be a list")
        return cls(
            id=reading_id,
            name=read_name(data, what),
            provenance=_provenance_entries(_read_provenance(data, what), what),
            varies=(
                None
                if data.get("varies") is None
                else read_id(data["varies"], f"the reading {what} varies")
            ),
            oscillators=tuple(
                Oscillator.from_dict(item, unit=unit, number_type=number_type)
                for item in oscillators
            ),
        )._keep_unknown(data)

    @field_validator("oscillators", mode="before")
    @classmethod
    def _oscillators_as_tuple(cls, value: object) -> object:
        if isinstance(value, list):
            return tuple(value)
        return value

    @field_validator("provenance", mode="before")
    @classmethod
    def _entries(cls, value: object, info: ValidationInfo) -> object:
        return _held_provenance(value, "reading", info)

    @model_validator(mode="after")
    def _check(self) -> Reading:
        if not self.id:
            object.__setattr__(self, "id", _mint(READING_PREFIX, self._fields()))
        else:
            validate_id(self.id)
        if not self.oscillators:
            raise ValueError(
                f"reading {quote_id(self.id)} lists no oscillator: a reading, varying "
                "another or not, lists at least one"
            )
        if self.varies is None:
            for oscillator in self.oscillators:
                for kind in _KINDS:
                    use = oscillator.uses(kind)
                    if (
                        isinstance(use, DefinitionReference)
                        and use.overrides is not False
                    ):
                        raise ValueError(
                            f"the {kind} of oscillator {quote_id(oscillator.id)} "
                            f"overrides, but reading {quote_id(self.id)} varies no "
                            "reading: overrides switches off a varied reading's "
                            f"{kind}s"
                        )
        return self

    def _fields(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "provenance": _written_provenance(self.provenance),
            "varies": self.varies,
            "oscillators": [oscillator.to_dict() for oscillator in self.oscillators],
        }

    def to_dict(self) -> dict[str, Any]:
        """Return the reading's JSON object, absent keys left out."""
        return self._written({"id": self.id, **self._fields()})


class TempoEntry(BaseModel):
    """One statement of a tempo map: a tempo from a place on.

    A rate the format writes as a float (``bpm: 123.4``) is held as the exact
    decimal it writes (617/5) and written back as the same float; an exact
    rate is written back exact, as an integer where it is one (``[160, 1]``
    as ``160``), else as a pair. A rate is no position on the timeline's
    axis, so it is read as its decimal on every axis, a score's fraction
    axis too; the seconds a float rate gives are floats (``bpm: 123.4`` per
    quarter makes a quarter last the float of 300/617 s), those of an exact
    rate on an exact axis Fractions.

    Attributes:
        at: Where the tempo holds from: an address, or a coordinate on the
            timeline's axis.
        tempo: The rate (:class:`~timetoalign.core.Tempo`): ``bpm``, its
            ``beat`` (written ``per``, the note value the rate is stated for,
            a ``[n, d]`` pair), ``to_bpm`` and ``mean_at`` of a ramp, and
            ``text``.
    """

    model_config = _FROZEN

    _RATES: ClassVar[tuple[str, ...]] = ("bpm", "to_bpm", "mean_at")

    at: MetricAddress | Coordinate
    tempo: Tempo
    #: The rates the dictionary wrote as floats, written back as floats.
    _float_rates: frozenset[str] = PrivateAttr(default_factory=frozenset[str])

    @classmethod
    def from_dict(
        cls,
        data: Mapping[str, Any],
        *,
        owner: str,
        unit: TimeUnit,
        number_type: NumberType,
    ) -> TempoEntry:
        """Read an entry: ``{at, bpm, per, to_bpm?, mean_at?, text?}``."""
        what = f"an entry of tempo map {quote_id(owner)}"
        require_object(data, what, ("at",))
        per = data.get("per")
        floats = frozenset(
            key for key in cls._RATES if isinstance(data.get(key), float)
        )
        rates = Tempo.from_dict(
            {
                key: (
                    number_to_json(exact_value(data[key]))
                    if key in floats
                    else data.get(key)
                )
                for key in cls._RATES
            }
            | {"text": data.get("text")}
        )
        tempo = Tempo(
            bpm=rates.bpm,
            beat=(
                None
                if per is None
                else Duration(
                    _read_note_value(per, f"the per of {what}"), TimeUnit.whole_notes
                )
            ),
            to_bpm=rates.to_bpm,
            mean_at=rates.mean_at,
            text=rates.text,
        )
        entry = cls(
            at=_read_place(data["at"], "at", owner, unit, number_type), tempo=tempo
        )
        entry._float_rates = floats
        return entry

    @property
    def per(self) -> Fraction | None:
        """The note value the rate is stated for, in whole notes."""
        beat = self.tempo.beat
        if beat is None:
            return None
        if beat.unit is TimeUnit.whole_notes:
            return Fraction(beat.value)
        if beat.unit is TimeUnit.quarters:
            return Fraction(beat.value) / 4
        raise ValueError(
            f"a tempo's beat is a note value, not a duration in {beat.unit.value}"
        )

    def to_dict(self) -> dict[str, Any]:
        """Return the entry's JSON object, absent keys left out."""
        tempo = self.tempo
        rates = {"bpm": tempo.bpm, "to_bpm": tempo.to_bpm, "mean_at": tempo.mean_at}
        written = {
            "at": _write_place(self.at),
            **{key: self._write_rate(key, value) for key, value in rates.items()},
            "per": _optional_json(self.per),
            "text": tempo.text,
        }
        return {key: value for key, value in written.items() if value is not None}

    def _write_rate(self, key: str, value: Fraction | None) -> Any:
        """A rate in its JSON number type: a float stays a float; an exact rate is
        an integer where it is one, else a pair."""
        if value is None:
            return None
        if key in self._float_rates:
            return float(value)
        return value.numerator if value.denominator == 1 else number_to_json(value)


class TempoMap(_MetricValue):
    """A clock on one layer: it places a reading's positions in seconds.

    The kinds: ``steady`` (a DJ's or a sequencer's grid: a constant rate from
    each entry on), ``observed`` (annotated beats: one time per tick of the
    layer ``per`` names, linear between ticks), ``modelled`` (a performance
    model with ramps, stored and written back, not converted yet) and
    ``tempo_indication`` (a score's marking, turned into seconds only when
    asked for).

    A tempo map belongs to the metric map. It clocks the reading it is asked
    for (:meth:`MetricMap.resolve`): an entry's address resolves on that
    reading's oscillators, and ``per`` of an observed map names a layer of
    that reading's first oscillator, whose ticks from the oscillator's start
    on are the times in order. A coordinate ``at`` is a time on a recording's
    axis; metric position 0 sounds at the first oscillator's ``from`` (0
    where it states none), and before the first entry the first entry's rate
    holds.

    Attributes:
        id: The tempo map's ID; minted (prefix ``tempo_map``) when none is given.
        kind: The kind, see above.
        entries: The statements of a ``steady``, ``modelled`` or
            ``tempo_indication`` map.
        per: The layer an ``observed`` map times (``pulse``, a role or a name).
        times: The times of an ``observed`` map, on the timeline's axis.
    """

    _dict_keys: ClassVar[tuple[str, ...]] = ("id", "kind", "entries", "per", "times")

    id: str = ""
    kind: TempoKind
    entries: tuple[TempoEntry, ...] = ()
    per: str | None = None
    times: tuple[Coordinate, ...] = ()

    @classmethod
    def from_dict(
        cls, data: Mapping[str, Any], *, unit: TimeUnit, number_type: NumberType
    ) -> TempoMap:
        """Read a tempo map from its JSON object.

        Args:
            data: The tempo map object.
            unit: The unit of the timeline the metric map belongs to.
            number_type: The number type of that timeline.
        """
        require_object(data, "a tempo map", ("id", "kind"))
        tempo_map_id = read_id(data["id"], "a tempo map")
        kind = data["kind"]
        if kind not in get_args(TempoKind):
            raise ValueError(
                f"the kind of tempo map {quote_id(tempo_map_id)} is one of "
                f"{list(get_args(TempoKind))}, not {spell(kind)}"
            )
        entries = data.get("entries", [])
        times = data.get("times", [])
        if not isinstance(entries, list) or not isinstance(times, list):
            raise ValueError(
                f"the entries and times of tempo map {quote_id(tempo_map_id)} are lists"
            )
        return cls(
            id=tempo_map_id,
            kind=kind,
            entries=tuple(
                TempoEntry.from_dict(
                    entry, owner=tempo_map_id, unit=unit, number_type=number_type
                )
                for entry in entries
            ),
            per=data.get("per"),
            times=tuple(
                axis_value_from_json(
                    time,
                    key="times",
                    owner=tempo_map_id,
                    unit=unit,
                    number_type=number_type,
                )
                for time in times
            ),
        )._keep_unknown(data)

    @field_validator("entries", "times", mode="before")
    @classmethod
    def _as_tuple(cls, value: object) -> object:
        if isinstance(value, list):
            return tuple(value)
        return value

    @model_validator(mode="after")
    def _check(self) -> TempoMap:
        if not self.id:
            object.__setattr__(self, "id", _mint(TEMPO_MAP_PREFIX, self._fields()))
        else:
            validate_id(self.id)
        what = f"tempo map {quote_id(self.id)}"
        if self.kind == "observed":
            if self.entries or self.per is None or not self.times:
                raise ValueError(
                    f"{what} is observed: it states per and times, and no entries"
                )
            values = [exact_value(time.value) for time in self.times]
            if any(later <= earlier for earlier, later in zip(values, values[1:])):
                raise ValueError(f"the times of {what} must increase")
        else:
            if not self.entries or self.per is not None or self.times:
                raise ValueError(
                    f"{what} is {self.kind}: it states entries, and no per or times"
                )
            for entry in self.entries:
                if self.kind != "tempo_indication" and (
                    entry.tempo.bpm is None or entry.per is None
                ):
                    raise ValueError(f"every entry of {what} states bpm and per")
        return self

    def _fields(self) -> dict[str, Any]:
        if self.kind == "observed":
            return {
                "kind": self.kind,
                "per": self.per,
                "times": [axis_value_to_json(time) for time in self.times],
            }
        return {
            "kind": self.kind,
            "entries": [entry.to_dict() for entry in self.entries],
        }

    def to_dict(self) -> dict[str, Any]:
        """Return the tempo map's JSON object."""
        return self._written({"id": self.id, **self._fields()})


# region Default readings

_NUMBER_WORDS = (
    "zero one two three four five six seven eight nine ten eleven twelve thirteen "
    "fourteen fifteen sixteen seventeen eighteen nineteen"
).split()
_TENS_WORDS = "_ _ twenty thirty forty fifty sixty seventy eighty ninety".split()


def _number_word(number: int) -> str:
    """Spell a positive integer in words joined by ``_`` (digits from 100 on)."""
    if number < 20:
        return _NUMBER_WORDS[number]
    if number < 100:
        tens, ones = divmod(number, 10)
        return _TENS_WORDS[tens] + ("" if ones == 0 else f"_{_NUMBER_WORDS[ones]}")
    return str(number)


def _default_meter(
    signature: str,
) -> tuple[str, MetricDefinition, tuple[Fraction, ...]]:
    """The default meter of a time signature: its name, its layers, its beats.

    The pulse is the signature's unit (the note value of its denominator).
    Beats: a stated sum (``3+2/8``) groups the stated sizes; a numerator that
    is a multiple of three above three groups three units; a numerator of
    three with a unit shorter than a quarter makes the measure one beat;
    otherwise the unit is the beat. The measure groups the beats.

    Returns:
        The definition's name (``four_four``, ``three_plus_two_eight``), the
        definition, and the beats' lengths in whole notes, in order.

    Raises:
        ValueError: If the signature cannot be read.
    """
    policy = BeatPolicy.from_time_signature(signature)
    assert policy.division is not None
    unit = policy.division / 4
    denominator = unit.denominator
    sizes = policy.grouping
    numerator = sum(sizes)
    stated_sum = len(set(sizes)) > 1 or sizes[0] not in (1, 3)
    if stated_sum:
        name = "_plus_".join(_number_word(size) for size in sizes)
    else:
        name = _number_word(numerator)
    name = f"{name}_{_number_word(denominator)}"
    pulse = MetricLayer(pulse=unit)
    if stated_sum:
        beats = sizes
        layers = (
            pulse,
            MetricLayer(grouping=tuple(sizes), role=("beat",)),
            MetricLayer(grouping=len(sizes), role=("measure",)),
        )
    elif numerator % 3 == 0 and numerator > 3:
        beats = (3,) * (numerator // 3)
        layers = (
            pulse,
            MetricLayer(grouping=3, role=("beat",)),
            MetricLayer(grouping=numerator // 3, role=("measure",)),
        )
    elif numerator == 3 and unit < Fraction(1, 4):
        beats = (3,)
        layers = (pulse, MetricLayer(grouping=3, role=("beat", "measure")))
    else:
        beats = (1,) * numerator
        layers = (
            MetricLayer(pulse=unit, role=("beat",)),
            MetricLayer(grouping=numerator, role=("measure",)),
        )
    return name, MetricDefinition(layers=layers), tuple(size * unit for size in beats)


def _start_beat(beats: tuple[Fraction, ...], offset: Fraction) -> int | Fraction:
    """The beat label of *offset* (whole notes from the downbeat) in a measure of *beats*."""
    begins = Fraction(0)
    for label, length in enumerate(beats, start=1):
        if offset < begins + length:
            beat = label + (offset - begins) / length
            return beat.numerator if beat.denominator == 1 else beat
        begins += length
    raise ValueError(f"the offset {offset} lies past a measure of {sum(beats)}")


@dataclass
class _DefaultStretch:
    """One oscillator of a default reading while it is planned.

    Positions are on the score's axis in quarters. The stretch is placed
    alone, from 0, to find its ticks and its addresses: an address counts on
    the oscillator's own cycle starts, wherever it begins.

    Attributes:
        name: The meter's name.
        definition: The meter.
        beats: The meter's beats, in whole notes.
        start: Where the oscillator begins: the coordinate of the first, a
            pulse tick of the oscillator before it for every later one.
        start_beat: The beat it begins on, ``None`` at a cycle start.
        until: Where it ends, a pulse tick of its own; ``None`` while it
            runs on.
    """

    name: str
    definition: MetricDefinition
    beats: tuple[Fraction, ...]
    start: Fraction
    start_beat: int | Fraction | None
    until: Fraction | None = None

    @property
    def use(self) -> DefinitionUse:
        """The meter as the oscillator states it."""
        if self.start_beat is None:
            return self.name
        return DefinitionReference(use=self.name, start_beat=self.start_beat)

    @cached_property
    def _placed(self) -> tuple[_Engine, _Placed]:
        from timetoalign.timelines.metric_reading import _Engine

        oscillator = Oscillator(id="oscillator_0", meter=self.use)
        engine = _Engine(
            {self.name: self.definition},
            {},
            [Reading(id="reading_0", oscillators=(oscillator,))],
        )
        return engine, engine.first

    def last_tick(self, position: Fraction) -> Fraction:
        """The last tick of the pulse at or before *position*."""
        ticks = self._placed[1].layer("pulse").ticks
        return self.start + 4 * ticks.at(
            ticks.last_index_to((position - self.start) / 4)
        )

    def counts(self, tick: Fraction) -> dict[str, int]:
        """The fewest counts naming a pulse *tick*: the measure, then the beat, then the pulse."""
        engine, placed = self._placed
        relative = (tick - self.start) / 4
        keys: list[str] = []
        for key in ("measure", "beat", "pulse"):
            index = placed.keys.get(key)
            if index is not None and index not in {placed.place(held) for held in keys}:
                keys.append(key)
        for size in range(1, len(keys) + 1):
            try:
                address = engine.address(relative, placed, keys[:size])
            except ValueError:
                continue
            if engine.resolve(address) == relative:
                return dict(address.counts)
        raise ValueError(
            f"quarter {format_number(tick)} is no pulse tick of {self.name}"
        )


def _stop_default_stretch(plan: list[_DefaultStretch], position: Fraction) -> None:
    """End the last planned oscillator at its last pulse tick at or before *position*.

    An oscillator that would end where it begins holds no tick before
    *position*: it is dropped, and the one before it ends there instead.
    """
    while plan:
        tick = plan[-1].last_tick(position)
        if tick > plan[-1].start:
            plan[-1].until = tick
            return
        plan.pop()


# endregion


class MetricMap(_MetricValue):
    """One timeline's meters, hypermeters, readings and tempo maps.

    A timeline holds its one map (:meth:`Timeline.add_metric_map
    <timetoalign.timelines.Timeline.add_metric_map>`); a manifest lists it in
    its top-level ``metric_maps``, beside ``measure_maps``. The IDs of the
    map, its readings, their oscillators and its tempo maps are unique in
    the manifest.

    The metric map refers to no measure map: its measures are those of its
    readings. Positions on the timeline's axis (a first oscillator's
    ``from``, a tempo entry's ``at``, observed times) are coordinates in the
    timeline's unit and number type, which the map holds for reading them and
    for answering in them; it does not write them.

    Every reference is checked on construction: a role in the wrong kind of
    definition, a ``use`` or ``overrides`` naming no definition, ``varies``
    naming no reading (or a chain of readings varying each other in a
    circle), an address naming no oscillator of the reading and its varied
    chain or one listed later than the oscillator using it, an address
    counting on a layer its oscillator does not have, a key two layers of
    one oscillator answer to (its meter's and its hypermeter's layers
    together), a later oscillator without an address ``from`` (a coordinate
    ``from`` included), an ``until`` at or before its oscillator's ``from``,
    a reference's ``cycle_shift`` whose form its definition's pulse rules
    out, an observed tempo map whose ``per`` names no layer of an oscillator
    beginning a reading, and two elements holding one ID.

    Attributes:
        id: The map's ID; minted (prefix ``metric_map``) when none is given.
        timeline: The ID of the timeline the map belongs to.
        unit: The unit of that timeline.
        number_type: The number type of that timeline.
        meters: The named meters.
        hypermeters: The named hypermeters.
        readings: The readings.
        tempo_maps: The tempo maps.
    """

    _dict_keys: ClassVar[tuple[str, ...]] = (
        "id",
        "timeline",
        "meters",
        "hypermeters",
        "readings",
        "tempo_maps",
    )

    id: str = ""
    timeline: str
    unit: TimeUnit
    number_type: NumberType
    meters: dict[str, MetricDefinition] = Field(
        default_factory=dict[str, MetricDefinition]
    )
    hypermeters: dict[str, MetricDefinition] = Field(
        default_factory=dict[str, MetricDefinition]
    )
    readings: tuple[Reading, ...] = ()
    tempo_maps: tuple[TempoMap, ...] = ()

    @classmethod
    def from_dict(
        cls, data: Mapping[str, Any], *, unit: TimeUnit, number_type: NumberType
    ) -> MetricMap:
        """Read a metric map from its entry of ``metric_maps``.

        Args:
            data: The entry.
            unit: The unit of the timeline it names.
            number_type: The number type of that timeline.

        Raises:
            ValueError: If the entry is malformed or a reference names
                nothing (see the class).
        """
        require_object(data, "a metric map", ("id", "timeline"))
        metric_map_id = read_id(data["id"], "a metric map")
        definitions: dict[str, dict[str, MetricDefinition]] = {}
        for kind in ("meters", "hypermeters"):
            named = data.get(kind, {})
            if not isinstance(named, dict):
                raise ValueError(
                    f"the {kind} of a metric map are an object of named definitions"
                )
            definitions[kind] = {
                str(name): MetricDefinition.from_dict(
                    require_object(value, f"{kind[:-1]} {name!r}")
                )
                for name, value in named.items()
            }
        readings = data.get("readings", [])
        tempo_maps = data.get("tempo_maps", [])
        if not isinstance(readings, list) or not isinstance(tempo_maps, list):
            raise ValueError("the readings and tempo maps of a metric map are lists")
        return cls(
            id=metric_map_id,
            timeline=read_id(data["timeline"], "a metric map's timeline"),
            unit=unit,
            number_type=number_type,
            meters=definitions["meters"],
            hypermeters=definitions["hypermeters"],
            readings=tuple(
                Reading.from_dict(item, unit=unit, number_type=number_type)
                for item in readings
            ),
            tempo_maps=tuple(
                TempoMap.from_dict(item, unit=unit, number_type=number_type)
                for item in tempo_maps
            ),
        )._keep_unknown(data)

    @classmethod
    def from_measure_map(
        cls,
        measure_map: MeasureMap,
        *,
        timeline: str,
        unit: TimeUnit = TimeUnit.quarters,
        number_type: NumberType = NumberType.fraction,
        id: str | None = None,  # noqa: A002 - the manifest's key
        seed: int | None = None,
    ) -> MetricMap:
        """Generate the default reading of a measure map's time signatures.

        The map holds one meter per distinct signature and one reading, the
        default one: an oscillator per stretch of measures in phase with one
        signature's meter.
        A meter's pulse is the signature's unit; its beats are the default
        beats of the signature, provisionally music21's: a stated sum
        (``3+2/8``) groups the stated sizes, a numerator that is a multiple
        of three above three makes beats of three units (``6/8``, ``6/4``,
        ``12/8``), ``3/8`` and ``3/16`` are one beat to the measure, every
        other signature beats its unit; the measure groups the beats. No
        other layer is added.

        Every measure begins on a downbeat (a cycle start, ``|``) of the
        oscillator covering it, except where it begins inside its bar: the
        first measure that floating measures read as an anacrusis (a
        pickup), and a part of a split bar. The pickup is measure 0, ending
        where the signature's measure ends: the oscillator's ``start_beat``
        names the beat at its offset within the bar, the one its source
        states or, where it states none, ``nominal_length - actual_length``
        (the anacrusis convention of
        :meth:`QuartersToFloatingMeasures.from_measure_map
        <timetoalign.maps.interval.QuartersToFloatingMeasures.from_measure_map>`).
        A short first measure stating the offset 0, and the first part of a
        split first bar, begin at the downbeat: measure 1. A later part of a
        split bar begins at the offset its source states, or, where it
        states none and floating measures join it to the measure before it
        (by their number, or as the record completing the bar that measure
        leaves incomplete, as a repeated upbeat completes the short bar
        closing a repeat played out), where that measure ends.

        An oscillator runs on while each measure begins where the meter
        puts it: one cycle after the bar before it, or at its offset in the
        same bar. Wherever that fails, a new oscillator starts at the
        measure's start: where the signature changes, after a bar whose
        length differs from its signature's (an irregular bar, a first
        ending shorter than its signature, two parts of a split bar adding
        up to more or less than one), and after measures without an
        oscillator. The bar after a first ending is the second ending's
        first, which begins on a downbeat. Every later oscillator starts at
        an address counting on the oscillator before it, which ends there
        (``until``): ``{previous: {measure: n}}`` where the new one begins
        at a cycle start of the old one, with ``beat`` (and ``pulse``) where
        it begins inside a measure of it (``{previous: {measure: 4, beat:
        4}}``). An address names a tick, so where the measure's start is no
        pulse tick of the oscillator before it (a bar of seven eighths in
        2/2), the new oscillator starts at the last pulse tick before the
        measure, with the ``start_beat`` that puts its cycle start at the
        measure's start; that tick then belongs to neither oscillator. A
        bar longer than its signature holds the meter's cycles that fit in
        it, so the reading has a cycle start inside it.

        Args:
            measure_map: The measure map whose signatures are read.
            timeline: The ID of the timeline the metric map belongs to.
            unit: The unit of that timeline's axis: quarters or whole notes.
            number_type: The number type of that timeline.
            id: The metric map's ID; minted from the content when None.
            seed: The seed of the minter of every ID the call mints.

        Returns:
            The metric map: the meters, named by their signatures
            (``four_four``, ``six_eight``, ``three_plus_two_eight``), and the
            default reading. Measures stating no signature, or one that
            cannot be read (a cadenza), have no oscillator.

        Raises:
            ValueError: If *unit* is not quarters or whole notes, or a
                measure states no ``qstamp`` and the measure before it no
                end.

        Warns:
            UserWarning: Naming the measures left without an oscillator and
                their signatures.

        Examples:
            >>> from timetoalign.timelines import MeasureMap
            >>> measures = MeasureMap.from_rows(
            ...     [{"count": 1, "time_signature": "4/4"}, {"count": 3, "time_signature": "3/4"}]
            ... )
            >>> metric_map = MetricMap.from_measure_map(measures, timeline="clt_1")
            >>> metric_map.meters["three_four"].to_dict()
            {'layers': [{'pulse': [1, 4], 'role': 'beat'}, {'grouping': 3, 'role': 'measure'}]}
            >>> [oscillator.meter for oscillator in metric_map.readings[0].oscillators]
            ['four_four', 'three_four']
        """
        from timetoalign.maps.interval import QuartersToFloatingMeasures

        if unit not in (TimeUnit.quarters, TimeUnit.whole_notes):
            raise ValueError(
                "a default reading is generated on a score's axis, in quarters or whole "
                f"notes, not {unit.value}"
            )
        measures = measure_map.measures
        #: The compound measure of each measure, by index: runs in order.
        compound = [
            index
            for index, run in enumerate(
                QuartersToFloatingMeasures._compound_measures(measure_map)
            )
            for _ in run
        ]
        opening = QuartersToFloatingMeasures._opening_offset(measure_map)
        #: Per run of measures without a meter: its signature, first and last.
        skipped: list[tuple[str | None, Measure, Measure]] = []
        plan: list[_DefaultStretch] = []
        #: The bar of the measure before, if it has a meter: its signature,
        #: its meter's cycle in quarters and its downbeat.
        bar: tuple[str, Fraction, Fraction] | None = None
        end: Fraction | None = None
        for index, measure in enumerate(measures):
            start = measure.qstamp if measure.qstamp is not None else end
            if start is None:
                raise ValueError(
                    f"measure {measure.name!r} states no position, so the default "
                    "reading cannot place it"
                )
            length = (
                measure.nominal_length
                if measure.actual_length is None
                else measure.actual_length
            )
            end = None if length is None else start + length
            signature = measure.time_signature
            try:
                if signature is None:
                    raise ValueError("no time signature")
                name, definition, beats = _default_meter(signature)
            except ValueError:
                if skipped and bar is None and skipped[-1][0] == signature:
                    skipped[-1] = (signature, skipped[-1][1], measure)
                else:
                    skipped.append((signature, measure, measure))
                if bar is not None:
                    _stop_default_stretch(plan, start)
                bar = None
                continue
            cycle = 4 * sum(beats, Fraction(0))
            phase = cls._default_phase(
                measure_map, index, opening, start, bar, compound
            )
            if not 0 < phase < cycle:
                phase = Fraction(0)
            if (
                bar is not None
                and bar[0] == signature
                and start == bar[2] + (phase or bar[1])
            ):
                bar = (signature, cycle, start - phase)
                continue
            if bar is not None:
                _stop_default_stretch(plan, start)
            begins = plan[-1].last_tick(start) if plan else start
            offset = (phase - (start - begins)) % cycle
            plan.append(
                _DefaultStretch(
                    name,
                    definition,
                    beats,
                    begins,
                    None if offset == 0 else _start_beat(beats, offset / 4),
                )
            )
            bar = (signature, cycle, start - phase)
        if skipped:
            listed = ", ".join(
                f"{first.name}-{last.name} ({signature or 'none'})"
                for signature, first, last in skipped
            )
            warnings.warn(
                f"measure map {quote_id(measure_map.id)}: no default meter for the "
                f"measures {listed}; they have no oscillator",
                stacklevel=2,
            )
        with minting_from(seed):
            oscillators: list[Oscillator] = []
            for position, stretch in enumerate(plan):
                values: dict[str, Any] = {"meter": stretch.use}
                if oscillators:
                    values["from_"] = MetricAddress.of(
                        plan[position - 1].counts(stretch.start), oscillators[-1].id
                    )
                elif stretch.start != 0:
                    value = (
                        stretch.start
                        if unit is TimeUnit.quarters
                        else stretch.start / 4
                    )
                    values["from_"] = Coordinate(value, unit, number_type=number_type)
                if stretch.until is not None:
                    values["until"] = MetricAddress.of(stretch.counts(stretch.until))
                oscillators.append(Oscillator(**values))
            readings = (
                (
                    Reading(
                        name="default reading of the time signatures",
                        provenance=(
                            Provenance(
                                method="inferred",
                                note="the default beats of the time signatures of "
                                f"measure map {measure_map.id}",
                            ),
                        ),
                        oscillators=tuple(oscillators),
                    ),
                )
                if oscillators
                else ()
            )
            return cls(
                id=id or "",
                timeline=timeline,
                unit=unit,
                number_type=number_type,
                meters={stretch.name: stretch.definition for stretch in plan},
                readings=readings,
            )

    @staticmethod
    def _default_phase(
        measure_map: MeasureMap,
        index: int,
        opening: Fraction,
        start: Fraction,
        bar: tuple[str, Fraction, Fraction] | None,
        compound: Sequence[int],
    ) -> Fraction:
        """Where measure *index* of a default reading begins within its bar, in quarters.

        The first measure: the opening anacrusis, if floating measures read
        one. A later one: the offset its source states; where it states
        none, where the measure before it ends in their bar, if floating
        measures join the two (*compound* holds each measure's compound
        measure, by index); 0 otherwise.
        """
        measures = measure_map.measures
        measure = measures[index]
        if index == 0:
            nominal, actual = measure.nominal_length, measure.actual_length
            if nominal is not None and actual is not None and actual < nominal:
                return opening
            return Fraction(0)
        stated = None if measure.id is None else measure_map.stated_offset(measure.id)
        if stated is not None:
            return stated
        if bar is not None and compound[index] == compound[index - 1]:
            return start - bar[2]
        return Fraction(0)

    @field_validator("readings", "tempo_maps", mode="before")
    @classmethod
    def _as_tuple(cls, value: object) -> object:
        if isinstance(value, list):
            return tuple(value)
        return value

    @model_validator(mode="after")
    def _check(self) -> MetricMap:
        validate_id(self.timeline)
        if not self.id:
            object.__setattr__(self, "id", _mint(METRIC_MAP_PREFIX, self._fields()))
        else:
            validate_id(self.id)
        for kind in _KINDS:
            for name, definition in self.named(kind).items():
                definition.check_roles(kind, f"{kind} {name!r}")
        self._check_ids()
        layers_of: dict[str, dict[str, int]] = {}
        for reading in self.readings:
            self._check_reading(reading, layers_of)
        self._check_stretches()
        beginning: set[str] = set()
        for reading in self.readings:
            if reading.varies is None:
                beginning |= layers_of[reading.oscillators[0].id].keys()
        for tempo_map in self.tempo_maps:
            if tempo_map.per is not None and tempo_map.per not in beginning:
                raise ValueError(
                    f"tempo map {quote_id(tempo_map.id)} times {tempo_map.per!r}, which "
                    "is no layer of an oscillator beginning a reading of metric map "
                    f"{quote_id(self.id)}: per names 'pulse', a role or a layer's name "
                    f"of one. Available layers: {sorted(beginning)}"
                )
            for entry in tempo_map.entries:
                self._check_place(
                    entry.at,
                    f"an entry of tempo map {quote_id(tempo_map.id)}",
                    layers_of,
                    None,
                )
            for time in tempo_map.times:
                self._check_unit(time, f"tempo map {quote_id(tempo_map.id)}")
        return self

    def _identity_entries(self, owner: str = "") -> list[tuple[str, str]]:
        """Return ``(id, description)`` for the map and every element it holds.

        The order is the map, its readings, their oscillators, its tempo maps;
        *owner* ends each description (`` of timeline 'clt_1'``).
        """
        entries = [(self.id, f"metric map {quote_id(self.id)}{owner}")]
        entries += [
            (reading.id, f"reading {quote_id(reading.id)}{owner}")
            for reading in self.readings
        ]
        entries += [
            (
                oscillator.id,
                f"oscillator {quote_id(oscillator.id)} of reading "
                f"{quote_id(reading.id)}{owner}",
            )
            for reading in self.readings
            for oscillator in reading.oscillators
        ]
        entries += [
            (tempo_map.id, f"tempo map {quote_id(tempo_map.id)}{owner}")
            for tempo_map in self.tempo_maps
        ]
        return entries

    def _check_ids(self) -> None:
        _refuse_held_ids(
            self._identity_entries(), {}, scope=f"metric map {quote_id(self.id)}"
        )

    def _check_unit(self, value: Coordinate, what: str) -> None:
        if value.unit is not self.unit:
            raise ValueError(
                f"{what} states a coordinate in {value.unit.value}, but the timeline's "
                f"axis is in {self.unit.value}"
            )

    def varied_chain(self, reading: Reading) -> list[Reading]:
        """*reading* and the readings it varies, the one varying none first.

        Raises:
            ValueError: If a reading varies one that is not in the map, or
                the readings vary one another in a circle.
        """
        readings = {item.id: item for item in self.readings}
        chain = [reading]
        while chain[0].varies is not None:
            varied = readings.get(chain[0].varies)
            if varied is None:
                raise ValueError(
                    f"reading {quote_id(chain[0].id)} varies {quote_id(chain[0].varies)}, "
                    f"which is no reading of metric map {quote_id(self.id)}. Available "
                    f"readings: {list(readings)}"
                )
            if varied in chain:
                raise ValueError(
                    f"readings {[item.id for item in chain]} vary one another in a circle"
                )
            chain.insert(0, varied)
        return chain

    def _check_reading(
        self, reading: Reading, layers_of: dict[str, dict[str, int]]
    ) -> None:
        chain = self.varied_chain(reading)
        earlier: dict[str, dict[str, int]] = {
            oscillator.id: self._layer_keys(oscillator)
            for varied in chain[:-1]
            for oscillator in varied.oscillators
        }
        for position, oscillator in enumerate(reading.oscillators):
            what = f"oscillator {quote_id(oscillator.id)}"
            for kind in _KINDS:
                self._check_use(oscillator.uses(kind), kind, what)
            begins = position == 0 and reading.varies is None
            place = oscillator.from_
            if begins:
                if isinstance(place, MetricAddress):
                    raise ValueError(
                        f"{what} begins reading {quote_id(reading.id)}: its from is absent "
                        "or a coordinate, not an address"
                    )
                if place is not None:
                    self._check_unit(place, what)
            else:
                if not isinstance(place, MetricAddress) or place.oscillator is None:
                    raise ValueError(
                        f"{what} does not begin reading {quote_id(reading.id)}: its from must "
                        "be an address naming an earlier oscillator"
                    )
                self._check_place(place, f"the from of {what}", earlier, None)
            own = self._layer_keys(oscillator)
            if oscillator.until is not None:
                self._check_place(
                    oscillator.until,
                    f"the until of {what}",
                    earlier,
                    (oscillator.id, own),
                )
            earlier[oscillator.id] = own
            layers_of[oscillator.id] = own

    def _check_stretches(self) -> None:
        """Refuse an ``until`` at or before its oscillator's ``from``.

        Where an address lies is known only once the reading is placed, so
        every reading is placed here, with the readings it varies.
        """
        from timetoalign.timelines.metric_reading import _Engine

        for reading in self.readings:
            _Engine(self.meters, self.hypermeters, self.varied_chain(reading))

    def _check_use(
        self, use: DefinitionUse | None, kind: DefinitionKind, what: str
    ) -> None:
        named = self.named(kind)
        names: list[str] = []
        if isinstance(use, str):
            names.append(use)
        elif isinstance(use, DefinitionReference):
            names.append(use.use)
            if isinstance(use.overrides, str):
                names.append(use.overrides)
        for name in names:
            if name not in named:
                raise ValueError(
                    f"the {kind} of {what} names {name!r}, which is no {kind} of metric map "
                    f"{quote_id(self.id)}. Available {kind}s: {list(named)}"
                )
        if isinstance(use, DefinitionReference):
            _check_shift(
                use.cycle_shift,
                named[use.use].pulse_is_unknown,
                f"the cycle_shift of the {kind} of {what} ({kind} {use.use!r})",
            )

    def _check_place(
        self,
        place: MetricAddress | Coordinate,
        what: str,
        earlier: Mapping[str, Mapping[str, int]],
        own: tuple[str, Mapping[str, int]] | None,
    ) -> None:
        if isinstance(place, Coordinate):
            self._check_unit(place, what)
            return
        if place.oscillator is None:
            if own is None:
                raise ValueError(f"{what} names no oscillator")
            name, keys = own
        else:
            name = place.oscillator
            if own is not None and name == own[0]:
                keys = own[1]
            elif name in earlier:
                keys = earlier[name]
            else:
                raise ValueError(
                    f"{what} names oscillator {quote_id(name)}, which is no earlier "
                    f"oscillator of the reading or of a reading it varies. Available "
                    f"oscillators: {list(earlier)}"
                )
        for key in place.layers:
            if key not in keys:
                raise ValueError(
                    f"{what} counts on {key!r}, which is no layer of oscillator "
                    f"{quote_id(name)}. Available layers: {sorted(keys)}"
                )
        rank_counts(place, keys, what)

    def _layer_keys(self, oscillator: Oscillator) -> dict[str, int]:
        """The address keys of *oscillator*, each with the index of its layer
        (see :func:`oscillator_layer_keys`).

        Raises:
            ValueError: If two of its layers answer to one key.
        """
        return oscillator_layer_keys(oscillator.id, self._used(oscillator))

    def _used(
        self, oscillator: Oscillator
    ) -> list[tuple[DefinitionKind, str, MetricDefinition]]:
        """The definitions *oscillator* uses, the meter first, with their kinds and names."""
        used: list[tuple[DefinitionKind, str, MetricDefinition]] = []
        for kind in _KINDS:
            use = oscillator.uses(kind)
            definition = self.definition(use, kind)
            if use is not None and definition is not None:
                used.append(
                    (kind, use if isinstance(use, str) else use.use, definition)
                )
        return used

    def definition(
        self, use: DefinitionUse | None, kind: DefinitionKind
    ) -> MetricDefinition | None:
        """The definition *use* names, directly or through a reference."""
        if use is None:
            return None
        return self.named(kind).get(use if isinstance(use, str) else use.use)

    def named(self, kind: DefinitionKind) -> dict[str, MetricDefinition]:
        """The named meters or hypermeters, by *kind*."""
        return self.meters if kind == "meter" else self.hypermeters

    def reading(self, reading_id: str) -> Reading:
        """The reading of the ID *reading_id*.

        Raises:
            KeyError: Naming the available readings.
        """
        for reading in self.readings:
            if reading.id == reading_id:
                return reading
        raise KeyError(
            f"No reading {quote_id(reading_id)} in metric map {quote_id(self.id)}. "
            f"Available readings: {[reading.id for reading in self.readings]}"
        )

    def tempo_map(self, tempo_map_id: str) -> TempoMap:
        """The tempo map of the ID *tempo_map_id*.

        Raises:
            KeyError: Naming the available tempo maps.
        """
        for tempo_map in self.tempo_maps:
            if tempo_map.id == tempo_map_id:
                return tempo_map
        raise KeyError(
            f"No tempo map {quote_id(tempo_map_id)} in metric map {quote_id(self.id)}. "
            f"Available tempo maps: {[tempo_map.id for tempo_map in self.tempo_maps]}"
        )

    def resolve(
        self, reading: str | None = None, *, tempo_map: str | None = None
    ) -> metric_reading.ResolvedReading:
        """Place a reading's oscillators and return the queries on it.

        Args:
            reading: The reading's ID; may be left out when the map holds one.
            tempo_map: The tempo map placing positions on a recording's axis;
                left out, the map's one tempo map that is no tempo indication.

        Raises:
            KeyError: If the reading or the tempo map is none of the map's,
                or the map holds several readings and none is named.

        Examples:
            >>> three_four = MetricDefinition.from_dict(
            ...     {"layers": [{"pulse": [1, 4], "role": "beat"}, {"grouping": 3, "role": "measure"}]}
            ... )
            >>> metric_map = MetricMap(
            ...     id="metric_map_1",
            ...     timeline="clt_1",
            ...     unit=TimeUnit.quarters,
            ...     number_type=NumberType.fraction,
            ...     meters={"three_four": three_four},
            ...     readings=(
            ...         Reading(id="reading_1", oscillators=(Oscillator(id="oscillator_1", meter="three_four"),)),
            ...     ),
            ... )
            >>> reading = metric_map.resolve()
            >>> reading.get_coordinate_for(MetricAddress.of({"measure": 300, "beat": 2}, "oscillator_1"))
            Coordinate(Fraction(898, 1), quarters)
            >>> reading.get_address_at(898).to_dict()
            {'oscillator_1': {'measure': 300, 'beat': 2}}
        """
        from timetoalign.timelines.metric_reading import ResolvedReading

        if reading is None:
            if len(self.readings) != 1:
                raise KeyError(
                    f"metric map {quote_id(self.id)} holds {len(self.readings)} readings; "
                    f"name one. Available readings: {[item.id for item in self.readings]}"
                )
            reading = self.readings[0].id
        return ResolvedReading(self, self.reading(reading), tempo_map=tempo_map)

    def _fields(self) -> dict[str, Any]:
        return {
            "timeline": self.timeline,
            "meters": {name: value.to_dict() for name, value in self.meters.items()}
            or None,
            "hypermeters": {
                name: value.to_dict() for name, value in self.hypermeters.items()
            }
            or None,
            "readings": [reading.to_dict() for reading in self.readings],
            "tempo_maps": [tempo_map.to_dict() for tempo_map in self.tempo_maps]
            or None,
        }

    def to_dict(self) -> dict[str, Any]:
        """Return the map's entry of ``metric_maps``, empty collections left out."""
        return self._written({"id": self.id, **self._fields()})


# endregion
