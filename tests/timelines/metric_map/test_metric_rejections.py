"""Every malformed metric map is refused on construction, naming what is wrong.

The test strategy is in this folder's README, section 2.
"""

from __future__ import annotations

import copy
import re
from fractions import Fraction
from typing import Any

import pytest

from tests.timelines.metric_map.examples import SCORE
from timetoalign.timelines.metric import (
    MetricAddress,
    MetricDefinition,
    MetricLayer,
    MetricMap,
    Oscillator,
)

FOUR_FOUR = {
    "layers": [{"pulse": [1, 4], "role": "beat"}, {"grouping": 4, "role": "measure"}]
}
FOUR_BARS = {
    "layers": [
        {"pulse": [1, 1], "role": "hyperbeat"},
        {"grouping": 4, "role": "hypermeasure"},
    ]
}

MAP: dict[str, Any] = {
    "id": "metric_map_1",
    "timeline": "clt_1",
    "meters": {"four_four": FOUR_FOUR},
    "hypermeters": {"four_bars": FOUR_BARS},
    "readings": [
        {
            "id": "reading_1",
            "oscillators": [
                {"id": "oscillator_1", "meter": "four_four"},
                {
                    "id": "oscillator_2",
                    "hypermeter": "four_bars",
                    "from": {"oscillator_1": {"measure": 2}},
                    "until": {"hypermeasure": 3},
                },
            ],
        }
    ],
}


def _varying(reading_id: str, varies: str, hypermeter: Any = "four_bars") -> Any:
    """A reading varying *varies*, with one hypermeter from measure 1 of the 4/4."""
    return {
        "id": reading_id,
        "varies": varies,
        "oscillators": [
            {
                "id": f"oscillator_{reading_id}",
                "hypermeter": hypermeter,
                "from": {"oscillator_1": {"measure": 1}},
            }
        ],
    }


def _read(data: dict[str, Any]) -> MetricMap:
    return MetricMap.from_dict(data, unit=SCORE[0], number_type=SCORE[1])


def _changed(change: Any) -> dict[str, Any]:
    data = copy.deepcopy(MAP)
    change(data)
    return data


def test_the_map_without_a_change_is_accepted() -> None:
    assert _read(copy.deepcopy(MAP)).to_dict() == MAP


@pytest.mark.parametrize(
    ("layers", "message"),
    [
        ([{"grouping": 2}], "the first layer of a definition must state the pulse"),
        (
            [{"pulse": [1, 4]}, {"pulse": [1, 8]}],
            "only the first layer of a definition states a pulse; layer 2 states one too",
        ),
        ([], "a definition lists at least one layer, the pulse"),
        ([{"pulse": [1, 4], "grouping": 2}], "a layer states either a pulse"),
        ([{"pulse": [0, 1]}], "the pulse must be positive, not 0"),
    ],
)
def test_a_layer_list_without_a_pulse_first_or_with_one_later_is_refused(
    layers: list[Any], message: str
) -> None:
    with pytest.raises(ValueError, match=message):
        MetricDefinition.from_dict({"layers": layers})


@pytest.mark.parametrize(
    ("grouping", "message"),
    [
        (0, "a grouping must be a positive number, not 0"),
        (-2, "a grouping must be a positive number, not -2"),
        ([3, -2], "a grouping must be a positive number, not -2"),
        ([[0, 1]], "a grouping must be a positive number, not 0"),
        ([], "a grouping lists at least one size"),
        (2.5, r"a grouping must be an integer or a fraction \[n, d\], not 2.5"),
        (True, r"a grouping must be an integer or a fraction \[n, d\], not true"),
        ("two", r"a grouping must be an integer or a fraction \[n, d\], not \"two\""),
    ],
)
def test_a_grouping_that_is_no_positive_number_is_refused(
    grouping: Any, message: str
) -> None:
    with pytest.raises(ValueError, match=message):
        MetricDefinition.from_dict(
            {"layers": [{"pulse": [1, 4]}, {"grouping": grouping}]}
        )


def test_a_beat_role_in_a_hypermeter_is_refused() -> None:
    def change(data: dict[str, Any]) -> None:
        data["hypermeters"]["four_bars"]["layers"][0]["role"] = "beat"

    with pytest.raises(
        ValueError,
        match=r"hypermeter 'four_bars' is a hypermeter, whose layers take the roles "
        r"\['hyperbeat', 'hypermeasure'\], not 'beat'",
    ):
        _read(_changed(change))


def test_a_hyperbeat_role_in_a_meter_is_refused() -> None:
    def change(data: dict[str, Any]) -> None:
        data["meters"]["four_four"]["layers"][1]["role"] = ["measure", "hyperbeat"]

    with pytest.raises(
        ValueError, match=r"meter 'four_four' is a meter, .* not 'hyperbeat'"
    ):
        _read(_changed(change))


@pytest.mark.parametrize(("position", "kind"), [(0, "meter"), (1, "hypermeter")])
def test_a_definition_written_in_place_is_refused(position: int, kind: str) -> None:
    def change(data: dict[str, Any]) -> None:
        data["readings"][0]["oscillators"][position][kind] = (
            FOUR_FOUR if kind == "meter" else FOUR_BARS
        )

    with pytest.raises(
        ValueError,
        match=rf"the {kind} of oscillator 'oscillator_{position + 1}' states a "
        r"definition in place; it names one of the map's definitions, or refers to "
        r"one as \{use: name, …\}",
    ):
        _read(_changed(change))


def test_a_definition_value_in_place_of_a_name_is_refused() -> None:
    with pytest.raises(
        ValueError,
        match=r"the meter of oscillator 'oscillator_1' states a definition in place",
    ):
        Oscillator(id="oscillator_1", meter=MetricDefinition.from_dict(FOUR_FOUR))


@pytest.mark.parametrize(
    ("layers", "held", "index", "key"),
    [
        (
            [
                {"pulse": [1, 8], "role": "beat"},
                {"grouping": 2, "role": "beat"},
                {"grouping": 2, "role": "measure"},
            ],
            1,
            2,
            "beat",
        ),
        (
            [
                {"pulse": [1, 8], "name": "eighth"},
                {"grouping": 2, "role": "beat", "name": "eighth"},
            ],
            1,
            2,
            "eighth",
        ),
        (
            [
                {"pulse": [1, 8], "name": "measure"},
                {"grouping": 2, "role": "beat"},
                {"grouping": 2, "role": "measure"},
            ],
            1,
            3,
            "measure",
        ),
        (
            [{"pulse": [1, 8]}, {"grouping": 2, "role": "beat", "name": "pulse"}],
            1,
            2,
            "pulse",
        ),
    ],
)
def test_two_layers_answering_to_one_key_are_refused(
    layers: list[Any], held: int, index: int, key: str
) -> None:
    with pytest.raises(
        ValueError,
        match=rf"layers {held} and {index} of a definition both answer to '{key}', "
        r"which would make an address counting on it ambiguous: give each role and "
        r"each name to one layer",
    ):
        MetricDefinition.from_dict({"layers": layers})


def test_one_layer_with_a_role_and_the_same_name_is_accepted() -> None:
    definition = MetricDefinition.from_dict(
        {"layers": [{"pulse": [1, 4], "role": "beat", "name": "beat"}]}
    )
    assert definition.layers[0].name == "beat"


@pytest.mark.parametrize(
    ("until", "position"),
    [({"hypermeasure": 0}, "1"), ({"oscillator_1": {"measure": 1}}, "0")],
)
def test_an_until_at_or_before_its_from_is_refused(
    until: dict[str, Any], position: str
) -> None:
    def change(data: dict[str, Any]) -> None:
        data["readings"][0]["oscillators"][1]["until"] = until

    with pytest.raises(
        ValueError,
        match=r"the until of oscillator 'oscillator_2', "
        + re.escape(str(until))
        + rf", lies at or before its from \(whole note {position}, from 1, counted "
        r"from where the reading begins\)",
    ):
        _read(_changed(change))


@pytest.mark.parametrize(
    ("weight", "spelled"), [([1, 2], r"\[1, 2\]"), ("half", '"half"'), (True, "true")]
)
def test_a_weight_that_is_no_number_is_refused(weight: Any, spelled: str) -> None:
    with pytest.raises(
        ValueError,
        match=rf"a weight must be a number \(an integer or a float\), not {spelled}",
    ):
        MetricLayer.from_dict({"grouping": 2, "weight": weight})


def test_a_fraction_weight_is_refused() -> None:
    with pytest.raises(
        ValueError,
        match=r"a weight must be a number \(an integer or a float\), not "
        r"Fraction\(1, 2\)",
    ):
        MetricLayer(grouping=2, weight=Fraction(1, 2))


@pytest.mark.parametrize("weight", [2, 0.5])
def test_an_integer_or_float_weight_is_accepted(weight: int | float) -> None:
    layer = MetricLayer.from_dict({"grouping": 2, "weight": weight})
    assert layer.weight == weight
    assert type(layer.weight) is type(weight)
    assert layer.to_dict() == {"grouping": 2, "weight": weight}


def test_an_address_naming_no_oscillator_is_refused() -> None:
    def change(data: dict[str, Any]) -> None:
        data["readings"][0]["oscillators"][1]["from"] = {"oscillator_9": {"measure": 2}}

    with pytest.raises(
        ValueError,
        match=r"the from of oscillator 'oscillator_2' names oscillator 'oscillator_9', which is "
        r"no earlier oscillator of the reading or of a reading it varies\. Available "
        r"oscillators: \['oscillator_1'\]",
    ):
        _read(_changed(change))


def test_an_address_naming_an_oscillator_of_another_reading_is_refused() -> None:
    def change(data: dict[str, Any]) -> None:
        data["readings"].append(
            {
                "id": "reading_2",
                "oscillators": [
                    {"id": "oscillator_3", "meter": "four_four"},
                    {
                        "id": "oscillator_4",
                        "hypermeter": "four_bars",
                        "from": {"oscillator_1": {"measure": 2}},
                    },
                ],
            }
        )

    with pytest.raises(
        ValueError,
        match=r"oscillator 'oscillator_4' names oscillator 'oscillator_1', which is no",
    ):
        _read(_changed(change))


def test_an_address_naming_a_later_oscillator_is_refused() -> None:
    def change(data: dict[str, Any]) -> None:
        oscillators = data["readings"][0]["oscillators"]
        oscillators.append(
            {
                "id": "oscillator_3",
                "meter": "four_four",
                "from": {"oscillator_1": {"measure": 5}},
            }
        )
        oscillators[1]["from"] = {"oscillator_3": {"measure": 2}}

    with pytest.raises(
        ValueError,
        match=r"the from of oscillator 'oscillator_2' names oscillator 'oscillator_3', which is "
        r"no earlier oscillator",
    ):
        _read(_changed(change))


def test_an_until_naming_a_later_oscillator_is_refused() -> None:
    def change(data: dict[str, Any]) -> None:
        oscillators = data["readings"][0]["oscillators"]
        oscillators.append(
            {
                "id": "oscillator_3",
                "meter": "four_four",
                "from": {"oscillator_1": {"measure": 5}},
            }
        )
        oscillators[1]["until"] = {"oscillator_3": {"measure": 2}}

    with pytest.raises(
        ValueError,
        match=r"the until of oscillator 'oscillator_2' names oscillator 'oscillator_3'",
    ):
        _read(_changed(change))


def test_an_address_counting_on_a_layer_its_oscillator_lacks_is_refused() -> None:
    def change(data: dict[str, Any]) -> None:
        data["readings"][0]["oscillators"][1]["from"] = {
            "oscillator_1": {"hypermeasure": 2}
        }

    with pytest.raises(
        ValueError,
        match=r"counts on 'hypermeasure', which is no layer of oscillator 'oscillator_1'\. "
        r"Available layers: \['beat', 'measure', 'pulse'\]",
    ):
        _read(_changed(change))


def test_an_address_counting_on_a_layer_of_the_varied_chain_is_accepted() -> None:
    def change(data: dict[str, Any]) -> None:
        data["readings"].append(
            {
                "id": "reading_2",
                "varies": "reading_1",
                "oscillators": [
                    {
                        "id": "oscillator_3",
                        "hypermeter": {"use": "four_bars", "overrides": True},
                        "from": {"oscillator_2": {"hypermeasure": 1}},
                    }
                ],
            }
        )

    data = _changed(change)
    assert _read(data).to_dict() == data


def test_varies_naming_no_reading_is_refused() -> None:
    def change(data: dict[str, Any]) -> None:
        data["readings"].append(_varying("reading_2", "reading_9"))

    with pytest.raises(
        ValueError,
        match=r"reading 'reading_2' varies 'reading_9', which is no reading of metric map "
        r"'metric_map_1'\. Available readings: \['reading_1', 'reading_2'\]",
    ):
        _read(_changed(change))


def test_readings_varying_one_another_in_a_circle_are_refused() -> None:
    def change(data: dict[str, Any]) -> None:
        data["readings"].append(_varying("reading_2", "reading_3"))
        data["readings"].append(_varying("reading_3", "reading_2"))

    with pytest.raises(ValueError, match=r"vary one another in a circle"):
        _read(_changed(change))


def test_use_naming_no_definition_is_refused() -> None:
    def change(data: dict[str, Any]) -> None:
        data["readings"][0]["oscillators"][0]["meter"] = {
            "use": "three_four",
            "start_beat": 2,
        }

    with pytest.raises(
        ValueError,
        match=r"the meter of oscillator 'oscillator_1' names 'three_four', which is no meter of "
        r"metric map 'metric_map_1'\. Available meters: \['four_four'\]",
    ):
        _read(_changed(change))


def test_a_name_naming_no_definition_is_refused() -> None:
    def change(data: dict[str, Any]) -> None:
        data["readings"][0]["oscillators"][1]["hypermeter"] = "four_four"

    with pytest.raises(
        ValueError,
        match=r"the hypermeter of oscillator 'oscillator_2' names 'four_four', which is no "
        r"hypermeter",
    ):
        _read(_changed(change))


def test_overrides_naming_no_definition_is_refused() -> None:
    def change(data: dict[str, Any]) -> None:
        data["readings"].append(
            _varying(
                "reading_2",
                "reading_1",
                {"use": "four_bars", "overrides": "eight_bars"},
            )
        )

    with pytest.raises(
        ValueError,
        match=r"the hypermeter of oscillator 'oscillator_reading_2' names 'eight_bars', "
        r"which is no hypermeter",
    ):
        _read(_changed(change))


@pytest.mark.parametrize(
    ("place", "message"),
    [
        (
            "first",
            r"oscillator 'oscillator_1' begins reading 'reading_1': its from is absent or a "
            r"coordinate, not an address",
        ),
        (
            "later",
            r"oscillator 'oscillator_2' does not begin reading 'reading_1': its from must be "
            r"an address naming an earlier oscillator",
        ),
        ("own", r"oscillator 'oscillator_2' does not begin reading 'reading_1'"),
        (
            "coordinate",
            r"oscillator 'oscillator_2' does not begin reading 'reading_1': its from must "
            r"be an address naming an earlier oscillator",
        ),
    ],
)
def test_a_from_out_of_its_place_is_refused(place: str, message: str) -> None:
    def change(data: dict[str, Any]) -> None:
        oscillators = data["readings"][0]["oscillators"]
        if place == "first":
            oscillators[0]["from"] = {"oscillator_1": {"measure": 2}}
        elif place == "later":
            del oscillators[1]["from"]
        elif place == "coordinate":
            oscillators[1]["from"] = [4, 1]
        else:
            oscillators[1]["from"] = {"measure": 2}

    with pytest.raises(ValueError, match=message):
        _read(_changed(change))


def test_an_oscillator_without_meter_and_hypermeter_is_refused() -> None:
    def change(data: dict[str, Any]) -> None:
        del data["readings"][0]["oscillators"][0]["meter"]

    with pytest.raises(
        ValueError,
        match="oscillator 'oscillator_1' states neither a meter nor a hypermeter",
    ):
        _read(_changed(change))


@pytest.mark.parametrize(
    ("element", "message"),
    [
        (
            "oscillator",
            r"oscillator 'oscillator_1' of reading 'reading_1' cannot join metric map "
            r"'metric_map_1': its id 'oscillator_1' is already held by oscillator "
            r"'oscillator_1' of reading 'reading_1'",
        ),
        (
            "reading",
            r"oscillator 'oscillator_1' of reading 'oscillator_1' cannot join metric map "
            r"'metric_map_1': its id 'oscillator_1' is already held by reading "
            r"'oscillator_1'",
        ),
        (
            "map",
            r"reading 'metric_map_1' cannot join metric map 'metric_map_1': its id "
            r"'metric_map_1' is already held by metric map 'metric_map_1'",
        ),
        (
            "tempo map",
            r"tempo map 'oscillator_1' cannot join metric map 'metric_map_1': its id "
            r"'oscillator_1' is already held by oscillator 'oscillator_1' of reading "
            r"'reading_1'",
        ),
    ],
)
def test_two_elements_with_one_id_are_refused(element: str, message: str) -> None:
    def change(data: dict[str, Any]) -> None:
        reading = data["readings"][0]
        if element == "oscillator":
            reading["oscillators"][1]["id"] = "oscillator_1"
            reading["oscillators"][1]["from"] = {"oscillator_1": {"measure": 2}}
        elif element == "reading":
            reading["id"] = "oscillator_1"
        elif element == "map":
            reading["id"] = "metric_map_1"
        else:
            data["tempo_maps"] = [
                {
                    "id": "oscillator_1",
                    "kind": "steady",
                    "entries": [{"at": [0, 1], "bpm": 60, "per": [1, 4]}],
                }
            ]

    with pytest.raises(ValueError, match=message):
        _read(_changed(change))


def test_a_tempo_entry_naming_no_oscillator_is_refused() -> None:
    def change(data: dict[str, Any]) -> None:
        data["tempo_maps"] = [
            {
                "id": "tempo_map_1",
                "kind": "tempo_indication",
                "entries": [
                    {"at": {"oscillator_9": {"measure": 1}}, "bpm": 60, "per": [1, 4]}
                ],
            }
        ]

    with pytest.raises(
        ValueError,
        match=r"an entry of tempo map 'tempo_map_1' names oscillator 'oscillator_9'",
    ):
        _read(_changed(change))


def test_observed_times_that_do_not_increase_are_refused() -> None:
    def change(data: dict[str, Any]) -> None:
        data["tempo_maps"] = [
            {
                "id": "tempo_map_1",
                "kind": "observed",
                "per": "pulse",
                "times": [[1, 2], [1, 2]],
            }
        ]

    with pytest.raises(
        ValueError, match=r"the times of tempo map 'tempo_map_1' must increase"
    ):
        _read(_changed(change))


@pytest.mark.parametrize("holder", ["reading", "oscillator"])
def test_a_provenance_that_is_no_array_of_entries_is_refused(holder: str) -> None:
    def change(data: dict[str, Any]) -> None:
        reading = data["readings"][0]
        target = reading if holder == "reading" else reading["oscillators"][0]
        target["provenance"] = {"method": "imported"}

    what = "reading 'reading_1'" if holder == "reading" else "oscillator 'oscillator_1'"
    with pytest.raises(
        ValueError,
        match=f"^the provenance of {what} is a list of provenance entries, not "
        r"\{'method': 'imported'\}$",
    ):
        _read(_changed(change))


def test_an_empty_provenance_is_refused() -> None:
    def change(data: dict[str, Any]) -> None:
        data["readings"][0]["oscillators"][0]["provenance"] = []

    with pytest.raises(
        ValueError,
        match="the provenance of oscillator 'oscillator_1' lists no entry: leave "
        "`provenance` out for an element that states none",
    ):
        _read(_changed(change))


@pytest.mark.parametrize("kind", ["steady", "modelled"])
def test_a_rate_entry_of_words_alone_is_refused(kind: str) -> None:
    def change(data: dict[str, Any]) -> None:
        data["tempo_maps"] = [
            {
                "id": "tempo_map_1",
                "kind": kind,
                "entries": [
                    {"at": {"oscillator_1": {"measure": 1}}, "text": "Allegro"}
                ],
            }
        ]

    with pytest.raises(
        ValueError, match=r"every entry of tempo map 'tempo_map_1' states bpm and per"
    ):
        _read(_changed(change))


# region The one rule set for keys, counts and note values

UNKNOWN_BEATS = {
    "layers": [{"pulse": "unknown", "role": "beat"}, {"grouping": 4, "role": "measure"}]
}


@pytest.mark.parametrize("pulse", [1, 2])
def test_an_integer_pulse_is_refused_read_and_built(pulse: int) -> None:
    message = (
        r"the pulse is a note value, a Fraction \[n, d\] in whole notes "
        rf"\(\[1, 1\] for a whole note\), not {pulse}"
    )
    with pytest.raises(ValueError, match=message):
        MetricDefinition.from_dict({"layers": [{"pulse": pulse, "role": "beat"}]})
    with pytest.raises(ValueError, match=message):
        MetricLayer(pulse=pulse)


def test_a_whole_note_pulse_is_a_pair_read_and_written() -> None:
    assert MetricLayer(pulse=Fraction(1)).to_dict() == {"pulse": [1, 1]}
    assert MetricLayer.from_dict({"pulse": [1, 1]}).pulse == Fraction(1)
    assert MetricLayer.from_dict({"pulse": [1, 1]}).to_dict() == {"pulse": [1, 1]}


def _with_tempo_map(tempo_map: dict[str, Any]) -> dict[str, Any]:
    def change(data: dict[str, Any]) -> None:
        data["tempo_maps"] = [tempo_map]

    return _changed(change)


def test_an_integer_per_of_a_tempo_entry_is_refused() -> None:
    data = _with_tempo_map(
        {
            "id": "tempo_map_1",
            "kind": "steady",
            "entries": [{"at": {"oscillator_1": {"measure": 1}}, "bpm": 60, "per": 1}],
        }
    )
    with pytest.raises(
        ValueError,
        match=r"the per of an entry of tempo map 'tempo_map_1' is a note value, a "
        r"Fraction \[n, d\] in whole notes \(\[1, 1\] for a whole note\), not 1",
    ):
        _read(data)
    data["tempo_maps"][0]["entries"][0]["per"] = [1, 1]
    assert _read(data).to_dict()["tempo_maps"][0]["entries"][0]["per"] == [1, 1]


@pytest.mark.parametrize(
    ("definition", "message"),
    [
        (
            {**FOUR_FOUR, "cycle_shift": 1},
            r"the cycle_shift of a definition 1 is a count of pulses, but the pulse is "
            r"a note value: write a Fraction \[n, d\] in whole notes",
        ),
        (
            {**UNKNOWN_BEATS, "cycle_shift": [1, 4]},
            r"the cycle_shift of a definition 1/4 is a note value, but the pulse is "
            r"unknown: write an integer count of pulses",
        ),
        (
            {
                "layers": [
                    {"pulse": [1, 4], "role": "beat"},
                    {"grouping": 2, "name": "backbeat", "phase_shift": 1},
                ]
            },
            r"the phase_shift of layer 2 of a definition 1 is a count of pulses, but "
            r"the pulse is a note value",
        ),
        (
            {
                "layers": [
                    {"pulse": "unknown", "role": "beat"},
                    {"grouping": 2, "name": "backbeat", "phase_shift": [1, 4]},
                ]
            },
            r"the phase_shift of layer 2 of a definition 1/4 is a note value, but the "
            r"pulse is unknown",
        ),
    ],
)
def test_a_shift_whose_form_its_pulse_rules_out_is_refused(
    definition: dict[str, Any], message: str
) -> None:
    with pytest.raises(ValueError, match=message):
        MetricDefinition.from_dict(definition)


def test_a_shift_in_the_form_its_pulse_selects_is_accepted() -> None:
    assert MetricDefinition.from_dict(
        {**FOUR_FOUR, "cycle_shift": [1, 4]}
    ).cycle_shift == Fraction(1, 4)
    assert MetricDefinition.from_dict(
        {**UNKNOWN_BEATS, "cycle_shift": 1}
    ).to_dict() == {
        **UNKNOWN_BEATS,
        "cycle_shift": 1,
    }


@pytest.mark.parametrize(
    ("meter", "shift", "message"),
    [
        (
            "four_four",
            1,
            r"the cycle_shift of the meter of oscillator 'oscillator_1' \(meter "
            r"'four_four'\) 1 is a count of pulses, but the pulse is a note value",
        ),
        (
            "unknown_beats",
            [1, 4],
            r"the cycle_shift of the meter of oscillator 'oscillator_1' \(meter "
            r"'unknown_beats'\) 1/4 is a note value, but the pulse is unknown",
        ),
    ],
)
def test_a_reference_s_shift_whose_form_its_pulse_rules_out_is_refused(
    meter: str, shift: Any, message: str
) -> None:
    def change(data: dict[str, Any]) -> None:
        data["meters"]["unknown_beats"] = UNKNOWN_BEATS
        data["readings"][0]["oscillators"][0]["meter"] = {
            "use": meter,
            "cycle_shift": shift,
        }

    with pytest.raises(ValueError, match=message):
        _read(_changed(change))


def test_overrides_in_a_reading_that_varies_none_is_refused() -> None:
    def change(data: dict[str, Any]) -> None:
        data["readings"][0]["oscillators"][1]["hypermeter"] = {
            "use": "four_bars",
            "overrides": True,
        }

    with pytest.raises(
        ValueError,
        match=r"the hypermeter of oscillator 'oscillator_2' overrides, but reading "
        r"'reading_1' varies no reading: overrides switches off a varied reading's "
        r"hypermeters",
    ):
        _read(_changed(change))

    def varying(data: dict[str, Any]) -> None:
        data["readings"].append(
            _varying("reading_2", "reading_1", {"use": "four_bars", "overrides": True})
        )

    assert _read(_changed(varying)).readings[1].varies == "reading_1"


@pytest.mark.parametrize("varies", [None, "reading_1"])
def test_a_reading_without_oscillators_is_refused(varies: str | None) -> None:
    def change(data: dict[str, Any]) -> None:
        reading: dict[str, Any] = {"id": "reading_2", "oscillators": []}
        if varies is not None:
            reading["varies"] = varies
        data["readings"].append(reading)

    with pytest.raises(
        ValueError,
        match=r"reading 'reading_2' lists no oscillator: a reading, varying another or "
        r"not, lists at least one",
    ):
        _read(_changed(change))


def _observed(per: str) -> dict[str, Any]:
    return _with_tempo_map(
        {"id": "tempo_map_1", "kind": "observed", "per": per, "times": [[0, 1], [1, 2]]}
    )


def test_an_observed_tempo_map_timing_no_layer_of_a_beginning_oscillator_is_refused() -> (
    None
):
    with pytest.raises(
        ValueError,
        match=r"tempo map 'tempo_map_1' times 'hyperbeat', which is no layer of an "
        r"oscillator beginning a reading of metric map 'metric_map_1': per names "
        r"'pulse', a role or a layer's name of one\. Available layers: \['beat', "
        r"'measure', 'pulse'\]",
    ):
        _read(_observed("hyperbeat"))


@pytest.mark.parametrize("per", ["pulse", "beat", "measure"])
def test_an_observed_tempo_map_timing_a_layer_of_the_first_oscillator_is_accepted(
    per: str,
) -> None:
    assert _read(_observed(per)).tempo_maps[0].per == per


@pytest.mark.parametrize(
    ("hypermeter", "message"),
    [
        (
            {
                "layers": [
                    {"pulse": [1, 1], "role": "hyperbeat"},
                    {"grouping": 2, "name": "half"},
                    {"grouping": 2, "role": "hypermeasure"},
                ]
            },
            r"layer 2 of meter 'four_four' and layer 2 of hypermeter 'four_bars' of "
            r"oscillator 'oscillator_1' both answer to 'half'",
        ),
        (
            {
                "layers": [
                    {"pulse": [1, 1], "role": "hyperbeat", "name": "measure"},
                    {"grouping": 4, "role": "hypermeasure"},
                ]
            },
            r"layer 3 of meter 'four_four' and layer 1 of hypermeter 'four_bars' of "
            r"oscillator 'oscillator_1' both answer to 'measure'",
        ),
        (
            {
                "layers": [
                    {"pulse": [1, 1], "role": "hyperbeat", "name": "pulse"},
                    {"grouping": 4, "role": "hypermeasure"},
                ]
            },
            r"layer 1 of meter 'four_four' and layer 1 of hypermeter 'four_bars' of "
            r"oscillator 'oscillator_1' both answer to 'pulse', which would make an "
            r"address counting on it ambiguous: give each role and each name to one "
            r"layer of the oscillator",
        ),
    ],
)
def test_a_key_two_layers_of_one_oscillator_answer_to_is_refused(
    hypermeter: dict[str, Any], message: str
) -> None:
    def change(data: dict[str, Any]) -> None:
        data["meters"]["four_four"] = {
            "layers": [
                {"pulse": [1, 4], "role": "beat"},
                {"grouping": 2, "name": "half"},
                {"grouping": 2, "role": "measure"},
            ]
        }
        data["hypermeters"]["four_bars"] = hypermeter
        oscillators = data["readings"][0]["oscillators"]
        oscillators[0]["hypermeter"] = "four_bars"
        del oscillators[1]

    with pytest.raises(ValueError, match=message):
        _read(_changed(change))


def test_a_hypermeter_s_pulse_answers_to_pulse_where_no_meter_is_used() -> None:
    def change(data: dict[str, Any]) -> None:
        data["readings"][0]["oscillators"][1]["until"] = {"pulse": 8}

    resolved = _read(_changed(change)).resolve()
    # The hypermeter starts at measure 2 (4 quarters); its pulse is a whole note.
    assert resolved.get_coordinate_for(
        MetricAddress.of({"pulse": 2}, "oscillator_2")
    ).value == Fraction(8)


def test_an_address_counting_on_pulse_names_the_lowest_layer() -> None:
    resolved = _read(copy.deepcopy(MAP)).resolve()
    assert resolved.get_coordinate_for(
        MetricAddress.of({"pulse": 6}, "oscillator_1")
    ).value == Fraction(5)
    assert resolved.get_address_at(5, layers=("measure", "pulse")).to_dict() == {
        "oscillator_1": {"measure": 2, "pulse": 2}
    }


INNER_ZERO = r"the count of 'beat' in an address must be at least 1, not 0"
INNER_ZERO_FORMS = [{"measure": 6, "beat": 0}, {"beat": 0, "measure": 6}]


def _tempo_at(at: Any) -> dict[str, Any]:
    return {
        "id": "tempo_map_1",
        "kind": "tempo_indication",
        "entries": [{"at": at, "bpm": 60, "per": [1, 4]}],
    }


@pytest.mark.parametrize("counts", INNER_ZERO_FORMS, ids=["highest first", "sorted"])
@pytest.mark.parametrize("where", ["from", "until", "tempo at"])
def test_an_inner_count_below_one_is_refused_and_a_pickup_accepted(
    counts: dict[str, int], where: str
) -> None:
    def change(data: dict[str, Any]) -> None:
        oscillators = data["readings"][0]["oscillators"]
        if where == "from":
            oscillators[1]["from"] = {"oscillator_1": counts}
        elif where == "until":
            oscillators[0]["until"] = counts
        else:
            data["tempo_maps"] = [_tempo_at({"oscillator_1": counts})]

    with pytest.raises(ValueError, match=INNER_ZERO):
        _read(_changed(change))
    # The highest layer alone may count 0, in either order.
    pickup = {key: 0 if key == "measure" else 1 for key in counts}

    def accepted(data: dict[str, Any]) -> None:
        data["tempo_maps"] = [_tempo_at({"oscillator_1": pickup})]

    assert _read(_changed(accepted)).tempo_maps[0].entries[0].at == (
        MetricAddress.of({"measure": 0, "beat": 1}, "oscillator_1")
    )


@pytest.mark.parametrize("counts", INNER_ZERO_FORMS, ids=["highest first", "sorted"])
def test_an_inner_count_below_one_is_refused_on_a_query(counts: dict[str, int]) -> None:
    resolved = _read(copy.deepcopy(MAP)).resolve()
    # Alone, an address knows no layers: only a negative count is refused.
    address = MetricAddress.of(counts, "oscillator_1")
    assert address.counts == tuple(counts.items())
    with pytest.raises(ValueError, match=INNER_ZERO):
        resolved.get_coordinate_for(address)
    with pytest.raises(
        ValueError,
        match=r"the count of 'measure' in an address must be at least 0, not -1",
    ):
        MetricAddress.from_dict({"oscillator_1": {"measure": -1}})
    assert MetricAddress.from_dict({"measure": 0}).counts == (("measure", 0),)


def test_overrides_false_is_refused_on_reading() -> None:
    def change(data: dict[str, Any]) -> None:
        data["readings"].append(
            _varying("reading_2", "reading_1", {"use": "four_bars", "overrides": False})
        )

    with pytest.raises(
        ValueError,
        match=r"overrides is true or a definition's name, not false; a reference that "
        r"overrides nothing leaves it out",
    ):
        _read(_changed(change))


# endregion
