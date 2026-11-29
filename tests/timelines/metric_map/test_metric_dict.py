"""The dictionary form of the metric map: every worked example read and written back.

The test strategy is in this folder's README, section 1.
"""

from __future__ import annotations

from fractions import Fraction

import pytest

from tests.timelines.metric_map.examples import AXES, SCORE, bare, case, examples, filed
from timetoalign.core import Coordinate, NumberType, TimeUnit
from timetoalign.timelines.metric import (
    DefinitionReference,
    MetricAddress,
    MetricDefinition,
    MetricLayer,
    MetricMap,
    Oscillator,
    Reading,
    TempoMap,
)

CASES = [item["name"] for item in examples()["cases"]]


@pytest.mark.parametrize("name", sorted(AXES))
def test_every_complete_map_is_written_back_unchanged(name: str) -> None:
    written = examples()["metric_maps"][name]
    unit, number_type = AXES[name]
    read = MetricMap.from_dict(bare(written), unit=unit, number_type=number_type)
    assert filed(read.to_dict()) == written


@pytest.mark.parametrize("name", CASES)
def test_every_plot_case_is_written_back_unchanged(name: str) -> None:
    data = case(name)
    assert (
        MetricMap.from_dict(data, unit=SCORE[0], number_type=SCORE[1]).to_dict() == data
    )


@pytest.mark.parametrize("name", sorted(examples()["definitions"]))
def test_every_definition_is_written_back_unchanged(name: str) -> None:
    written = examples()["definitions"][name]
    assert MetricDefinition.from_dict(written).to_dict() == written


@pytest.mark.parametrize("index", range(len(examples()["readings"])))
def test_every_reading_is_written_back_unchanged(index: int) -> None:
    written = examples()["readings"][index]
    read = Reading.from_dict(bare(written), unit=SCORE[0], number_type=SCORE[1])
    assert filed(read.to_dict()) == written


@pytest.mark.parametrize("index", range(len(examples()["tempo_maps"])))
def test_every_tempo_map_is_written_back_unchanged(index: int) -> None:
    written = examples()["tempo_maps"][index]
    unit, number_type = (
        (TimeUnit.seconds, NumberType.float)
        if written["kind"] in ("steady", "observed")
        else SCORE
    )
    read = TempoMap.from_dict(bare(written), unit=unit, number_type=number_type)
    assert filed(read.to_dict()) == written


def test_the_score_marking_is_spelled_tempo_indication() -> None:
    beethoven = examples()["metric_maps"]["beethoven_9_ii"]
    assert beethoven["tempo_maps"][0]["kind"] == "tempo_indication"
    data = bare(beethoven)
    data["tempo_maps"][0]["kind"] = "indication"
    with pytest.raises(ValueError, match="tempo_indication"):
        MetricMap.from_dict(data, unit=SCORE[0], number_type=SCORE[1])


def test_a_tempo_indication_of_words_alone_is_written_back_unchanged() -> None:
    data = bare(examples()["metric_maps"]["beethoven_9_ii"])
    entry = {"at": {"oscillator_0k3f9a2m7xq1b": {"measure": 1}}, "text": "Allegro"}
    data["tempo_maps"][0]["entries"] = [entry]
    read = MetricMap.from_dict(data, unit=SCORE[0], number_type=SCORE[1])
    assert read.to_dict() == data
    (stated,) = read.tempo_maps[0].entries
    assert (stated.tempo.text, stated.tempo.bpm, stated.per) == ("Allegro", None, None)
    reading = read.resolve(read.readings[0].id)
    with pytest.raises(
        ValueError,
        match=r"^an entry of tempo map 'tempo_map_0a9s3d7f1gh5j' states no bpm or no "
        r"per, so it gives no seconds$",
    ):
        reading.get_seconds_for(
            MetricAddress.of({"measure": 9}, "oscillator_0k3f9a2m7xq1b"),
            tempo_map="tempo_map_0a9s3d7f1gh5j",
        )


def test_numbers_keep_their_json_form() -> None:
    layer = MetricLayer.from_dict(
        {"grouping": [2, [3, 2]], "weight": 2, "phase_shift": [1, 4]}
    )
    assert layer.grouping == (2, Fraction(3, 2))
    assert isinstance(layer.grouping[0], int)
    assert layer.weight == 2 and isinstance(layer.weight, int)
    assert layer.to_dict() == {
        "grouping": [2, [3, 2]],
        "weight": 2,
        "phase_shift": [1, 4],
    }
    whole = MetricLayer.from_dict({"pulse": [1, 1], "role": "hyperbeat"})
    assert whole.pulse == Fraction(1) and isinstance(whole.pulse, Fraction)
    assert whole.to_dict() == {"pulse": [1, 1], "role": "hyperbeat"}
    assert MetricLayer.from_dict({"grouping": 3}).to_dict() == {"grouping": 3}
    assert MetricLayer.from_dict({"grouping": [3]}).to_dict() == {"grouping": [3]}


@pytest.mark.parametrize(
    ("rates", "written"),
    [
        ({"bpm": 123.4}, {"bpm": 123.4}),
        ({"bpm": 160}, {"bpm": 160}),
        ({"bpm": [321, 2]}, {"bpm": [321, 2]}),
        ({"bpm": [160, 1]}, {"bpm": 160}),
        (
            {"bpm": 60.5, "to_bpm": 63.25, "mean_at": 0.5},
            {"bpm": 60.5, "to_bpm": 63.25, "mean_at": 0.5},
        ),
        (
            {"bpm": 60, "to_bpm": 63, "mean_at": [17, 32]},
            {"bpm": 60, "to_bpm": 63, "mean_at": [17, 32]},
        ),
    ],
)
def test_a_rate_keeps_its_json_number_type(
    rates: dict[str, object], written: dict[str, object]
) -> None:
    entry = {"at": {"oscillator_1": {"measure": 1}}, **rates, "per": [1, 4]}
    data = {
        "id": "metric_map_1",
        "timeline": "clt_1",
        "meters": {"four_four": examples()["definitions"]["beats_only"]},
        "readings": [
            {
                "id": "reading_1",
                "oscillators": [{"id": "oscillator_1", "meter": "four_four"}],
            }
        ],
        "tempo_maps": [{"id": "tempo_map_1", "kind": "modelled", "entries": [entry]}],
    }
    read = MetricMap.from_dict(data, unit=SCORE[0], number_type=SCORE[1])
    assert read.to_dict()["tempo_maps"][0]["entries"] == [
        {"at": {"oscillator_1": {"measure": 1}}, **written, "per": [1, 4]}
    ]
    if rates.get("bpm") == 123.4:
        # Held as the decimal written, 617/5, not as the binary fraction of the float.
        assert read.tempo_maps[0].entries[0].tempo.bpm == Fraction(617, 5)


def test_defaults_are_left_out() -> None:
    assert MetricLayer.from_dict({"grouping": 2, "weight": 1}).to_dict() == {
        "grouping": 2
    }
    reference = DefinitionReference.from_dict({"use": "four_four", "overrides": False})
    assert reference.to_dict() == {"use": "four_four"}


def test_one_role_is_written_as_a_string_and_several_as_a_list() -> None:
    assert MetricLayer.from_dict({"grouping": 3, "role": ["measure"]}).to_dict() == {
        "grouping": 3,
        "role": "measure",
    }
    assert MetricLayer(grouping=3, role=("beat", "measure")).to_dict()["role"] == [
        "beat",
        "measure",
    ]


def test_coordinates_are_read_on_the_timelines_axis() -> None:
    kick = examples()["metric_maps"]["bass_kick"]
    read = MetricMap.from_dict(
        bare(kick), unit=TimeUnit.seconds, number_type=NumberType.float
    )
    begins = read.readings[0].oscillators[0].from_
    assert begins == Coordinate(0.061, TimeUnit.seconds)
    assert isinstance(begins, Coordinate) and isinstance(begins.value, float)
    score = Oscillator.from_dict(
        {"id": "oscillator_1", "meter": "m", "from": [3, 2]},
        unit=TimeUnit.quarters,
        number_type=NumberType.fraction,
    )
    assert score.from_ == Coordinate(Fraction(3, 2), TimeUnit.quarters)
    assert score.to_dict()["from"] == [3, 2]


def test_an_address_names_its_oscillator_or_none() -> None:
    address = MetricAddress.from_dict({"oscillator_1": {"measure": 177, "beat": 3}})
    assert address.oscillator == "oscillator_1"
    assert address.counts == (("measure", 177), ("beat", 3))
    assert address.to_dict() == {"oscillator_1": {"measure": 177, "beat": 3}}
    own = MetricAddress.from_dict({"measure": 3})
    assert own.oscillator is None and own.to_dict() == {"measure": 3}


def test_unknown_keys_are_kept_and_written_back() -> None:
    data = {"layers": [{"pulse": [1, 4], "color": "red"}], "comment": {"by": "x"}}
    assert MetricDefinition.from_dict(data).to_dict() == data


def test_ids_are_minted_from_the_prefixes_when_none_is_given() -> None:
    oscillator = Oscillator(meter="four_four")
    reading = Reading(oscillators=(oscillator,))
    tempo_map = TempoMap(
        kind="observed", per="pulse", times=(Coordinate(0.5, TimeUnit.seconds),)
    )
    assert (
        oscillator.id.startswith("oscillator_")
        and len(oscillator.id) == len("oscillator_") + 13
    )
    assert reading.id.startswith("reading_")
    assert tempo_map.id.startswith("tempo_map_")
    metric_map = MetricMap(
        timeline="clt_1",
        unit=TimeUnit.quarters,
        number_type=NumberType.fraction,
        meters={
            "four_four": MetricDefinition.from_dict(
                examples()["definitions"]["four_four"]
            )
        },
        readings=(reading,),
    )
    assert metric_map.id.startswith("metric_map_")
