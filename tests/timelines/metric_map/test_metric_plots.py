"""Ticks, weights, labels and cycle starts, compared as whole text plots.

The test strategy is in this folder's README, section 3.
"""

from __future__ import annotations

from fractions import Fraction

import pytest

from tests.timelines.metric_map.examples import SCORE, case, case_plot, examples
from timetoalign.timelines.metric import MetricDefinition, MetricMap
from timetoalign.timelines.metric_reading import ResolvedReading

#: The plots of the worked examples, copied literally, by case.
PLOTS = {
    "1. 4/4 with five layers": """\
measure  x . . . . . . . . . . . . . . .
   half  x . . . . . . . x . . . . . . .
quarter  x . . . x . . . x . . . x . . .
 eighth  x . x . x . x . x . x . x . x .
  pulse  x x x x x x x x x x x x x x x x
  beats |1 . . . 2 . . . 3 . . . 4 . . .
 weight  5 1 2 1 3 1 2 1 4 1 2 1 3 1 2 1""",
    "2. four bars of 4/4 with a hypermeter": """\
     hypermeasure  x . . . . . . . . . . . . . . .
         two bars  x . . . . . . . x . . . . . . .
measure/hyperbeat  x . . . x . . . x . . . x . . .
             half  x . x . x . x . x . x . x . x .
             beat  x x x x x x x x x x x x x x x x
            beats |1 2 3 4|1 2 3 4|1 2 3 4|1 2 3 4
       hyperbeats |1 . . . 2 . . . 3 . . . 4 . . .
           weight  5 1 2 1 3 1 2 1 4 1 2 1 3 1 2 1""",
    "3. cycle_shift 1/4": """\
measure  . x . . . x . . .
   half  . x . x . x . x .
   beat  x x x x x x x x x
  beats |4 1 2 3|4 1 2 3|4
 weight  1 3 1 2 1 3 1 2 1""",
    "4. start_beat 4": """\
measure  . x . . . x . . .
   half  . x . x . x . x .
   beat  x x x x x x x x x
  beats  4|1 2 3 4|1 2 3 4
 weight  1 3 1 2 1 3 1 2 1""",
    "5. cycle_shift 1/4 and start_beat 2": """\
measure  . . . x . . . x .
   half  . x . x . x . x .
   beat  x x x x x x x x x
  beats  2 3|4 1 2 3|4 1 2
 weight  1 2 1 3 1 2 1 3 1""",
    "6. phase_shift on one level": """\
 measure  x . . . x . . .
backbeat  . x . x . x . x
    beat  x x x x x x x x
   beats |1 2 3 4|1 2 3 4
  weight  2 3 1 3 2 3 1 3""",
    # The full plot; the format shows three of its rows (see the test below).
    "7. the same keys in a hypermeter": """\
     hypermeasure  . x . . . x . . . x
         two bars  . x . x . x . x . x
measure/hyperbeat  x x x x x x x x x x
             half  x x x x x x x x x x
             beat  x x x x x x x x x x
            beats |1|1|1|1|1|1|1|1|1|1
       hyperbeats |4 1 2 3|4 1 2 3|4 1
           weight  3 5 3 4 3 5 3 4 3 5""",
    "8. a second meter comes in and overlaps": """\
3/2 measure        x . . . . .
       half        x . x . x .
    measure  x . . x . . x . . x . .
       beat  x x x x x x x x x x x x
      beats |1 2 3|1 2 3|1 2 3|1 2 3
     weight  2 1 1 4 1 2 2 2 1 2 1 1""",
    "9. a change of meter": """\
measure  x . . . x . . . x . . x . .
   half  x . x . x . x .
   beat  x x x x x x x x x x x x x x
  beats |1 2 3 4|1 2 3 4|1 2 3|1 2 3
 weight  3 1 2 1 3 1 2 1 2 1 1 2 1 1""",
    "10. a fractional grouping": """\
       measure  x . . . . . x . . . . .
dotted quarter  x . . x . . x . . x . .
       quarter  x . x . x . x . x . x .
         pulse  x x x x x x x x x x x x
         beats |1 . . 2 . .|1 . . 2 . .
        weight  4 1 2 2 2 1 4 1 2 2 2 1""",
    "11. Gotham's ((2,2),(2,3))": """\
measure  x . . . . . . . . x . . . . . . . .
   half  x . . . x . . . . x . . . x . . . .
   beat  x . x . x . x . . x . x . x . x . .
  pulse  x x x x x x x x x x x x x x x x x x
  beats |1 . 2 . 3 . 4 . .|1 . 2 . 3 . 4 . .
 weight  4 1 2 1 3 1 2 1 1 4 1 2 1 3 1 2 1 1""",
    "12. fast 3/8 entered on beat 1 2/3": """\
beat/measure  . x . . x . .
       pulse  x x x x x x x
      weight  1 2 1 1 2 1 1""",
}


def _plot(name: str) -> str:
    metric_map = MetricMap.from_dict(case(name), unit=SCORE[0], number_type=SCORE[1])
    settings = case_plot(name)
    reading = metric_map.resolve(metric_map.readings[-1].id)
    return reading.plot(settings["show"], by=settings.get("by", "pulse"))


@pytest.mark.parametrize("name", sorted(PLOTS))
def test_a_stretch_of_a_reading_plots_as_written(name: str) -> None:
    assert _plot(name) == PLOTS[name]


def _rows(plot: str) -> dict[str, str]:
    """The rows of a plot by name: the cells after the right-aligned names."""
    lines = plot.splitlines()
    # The names end where "weight" ends; a space separates them from the cells.
    cells = lines[-1].index("weight") + len("weight ")
    return {line[:cells].strip(): line[cells:] for line in lines}


def test_the_rows_shown_of_the_hypermeter_plot_are_rows_of_the_full_plot() -> None:
    # The rows as the format shows them, under the names it gives them.
    shown = {
        "hypermeasure": " . x . . . x . . . x",
        "measure": " x x x x x x x x x x",
        "hyperbeats": "|4 1 2 3|4 1 2 3|4 1",
    }
    full = _rows(_plot("7. the same keys in a hypermeter"))
    assert shown["hypermeasure"] == full["hypermeasure"]
    assert shown["measure"] == full["measure/hyperbeat"]
    assert shown["hyperbeats"] == full["hyperbeats"]


def _used_alone(name: str) -> dict[str, object] | None:
    """The meter of a case's one oscillator, if it names it and nothing else."""
    data = case(name)
    oscillators = data["readings"][-1]["oscillators"]
    oscillator = oscillators[0]
    if (
        len(oscillators) == 1
        and isinstance(oscillator.get("meter"), str)
        and "hypermeter" not in oscillator
    ):
        return data["meters"][oscillator["meter"]]
    return None


@pytest.mark.parametrize("name", [name for name in sorted(PLOTS) if _used_alone(name)])
def test_a_definition_alone_plots_as_its_reading(name: str) -> None:
    settings = case_plot(name)
    definition = MetricDefinition.from_dict(_used_alone(name) or {})
    assert (
        definition.plot(settings["show"], by=settings.get("by", "pulse")) == PLOTS[name]
    )


#: The meters listed as documentation examples, with their stated weights over
#: one measure and the number of beats a measure counts.
DOCUMENTED = {
    "beats_only": (1, "2 1 1 1", "|1 2 3 4"),
    "with_half_bar": (1, "3 1 2 1", "|1 2 3 4"),
    "alla_breve": (1, "3 1 2 1", "|1 . 2 ."),
    "tresillo": (1, "3 1 1 2 1 1 2 1", "|1 . . 2 . . 3 ."),
    "five_eight": (Fraction(5, 8), "3 1 1 2 1", "|1 . . 2 ."),
    "fast_three_eight": (Fraction(3, 8), "2 1 1", None),
    "slow_three_eight": (Fraction(3, 8), "2 1 1", "|1 2 3"),
    "tempus_perfectum_prolatio_maior": (
        Fraction(9, 2),
        "3 1 1 2 1 1 2 1 1",
        "|1 . . 2 . . 3 . .",
    ),
}


@pytest.mark.parametrize("name", sorted(DOCUMENTED))
def test_the_documented_meters_weigh_as_stated(name: str) -> None:
    length, weights, beats = DOCUMENTED[name]
    rows = _rows(
        MetricDefinition.from_dict(examples()["definitions"][name]).plot(length)
    )
    assert rows["weight"].split() == weights.split()
    if beats is None:
        assert "beats" not in rows
    else:
        assert rows["beats"] == beats


GOTHAM = {
    "id": "metric_map_bartok",
    "timeline": "clt_bartok",
    "meters": {
        "three_two_two_two": {
            "layers": [
                {"pulse": [1, 8]},
                {"grouping": [3, 2, 2, 2], "role": "beat"},
                {"grouping": 2, "name": "half"},
                {"grouping": 2, "role": "measure"},
            ]
        },
        "two_two_three_two": {
            "layers": [
                {"pulse": [1, 8]},
                {"grouping": [2, 2, 3, 2], "role": "beat"},
                {"grouping": 2, "name": "half"},
                {"grouping": 2, "role": "measure"},
            ]
        },
    },
    "readings": [
        {
            "id": "reading_a",
            "oscillators": [{"id": "oscillator_a", "meter": "three_two_two_two"}],
        },
        {
            "id": "reading_b",
            "oscillators": [{"id": "oscillator_b", "meter": "two_two_three_two"}],
        },
    ],
}


@pytest.mark.parametrize(
    ("reading", "beats", "weights"),
    [
        ("reading_a", "|1 . . 2 . 3 . 4 .", "4 1 1 2 1 3 1 2 1"),
        ("reading_b", "|1 . 2 . 3 . . 4 .", "4 1 2 1 3 1 1 2 1"),
    ],
)
def test_gothams_two_readings_of_a_bartok_bar(
    reading: str, beats: str, weights: str
) -> None:
    metric_map = MetricMap.from_dict(GOTHAM, unit=SCORE[0], number_type=SCORE[1])
    lines = metric_map.resolve(reading).plot(Fraction(9, 8)).splitlines()
    assert lines[-2] == "  beats " + beats
    assert lines[-1] == " weight  " + weights


#: Two layers of one label in one column: the meters of README section 3.
SIX_FOUR = {
    "layers": [
        {"pulse": [1, 4]},
        {"grouping": 3, "role": "beat"},
        {"grouping": 2, "role": "measure"},
    ]
}
THREE_TWO = {
    "layers": [{"pulse": [1, 2], "role": "beat"}, {"grouping": 3, "role": "measure"}]
}


def _overlap(meters: dict[str, object], oscillators: list[dict[str, object]]) -> str:
    metric_map = MetricMap.from_dict(
        {
            "id": "metric_map_1",
            "timeline": "clt_1",
            "meters": meters,
            "readings": [{"id": "reading_1", "oscillators": oscillators}],
        },
        unit=SCORE[0],
        number_type=SCORE[1],
    )
    return metric_map.resolve().plot(Fraction(3, 2))


def test_two_beat_layers_of_two_meters_keep_a_row_each() -> None:
    assert _overlap(
        {"six_four": SIX_FOUR, "three_two": THREE_TWO},
        [
            {"id": "oscillator_a", "meter": "six_four"},
            {
                "id": "oscillator_b",
                "meter": "three_two",
                "from": {"oscillator_a": {"measure": 1}},
            },
        ],
    ) == (
        "beat (three_two)  x . x . x .\n"
        "         measure  x . . . . .\n"
        " beat (six_four)  x . . x . .\n"
        "           pulse  x x x x x x\n"
        "           beats |1 . . 2 . .\n"
        "          weight  4 1 2 2 2 1"
    )


def test_two_oscillators_of_one_meter_keep_their_rows_by_oscillator() -> None:
    assert _overlap(
        {"six_four": SIX_FOUR},
        [
            {"id": "oscillator_a", "meter": "six_four"},
            {
                "id": "oscillator_b",
                "meter": "six_four",
                "from": {"oscillator_a": {"measure": 1, "pulse": 2}},
            },
        ],
    ) == (
        "measure (oscillator_b)    x . . . .\n"
        "   beat (oscillator_b)    x . . x .\n"
        "measure (oscillator_a)  x . . . . .\n"
        "   beat (oscillator_a)  x . . x . .\n"
        "                 pulse  x x x x x x\n"
        "                 beats |1 . . 2 . .\n"
        "                weight  3 3 1 2 2 1"
    )


def test_two_unnamed_layers_of_one_meter_keep_their_rows_by_place() -> None:
    meter = {
        "layers": [
            {"pulse": [1, 8]},
            {"grouping": 2},
            {"grouping": 3},
            {"grouping": 2, "role": "measure"},
        ]
    }
    assert _overlap({"m": meter}, [{"id": "oscillator_a", "meter": "m"}]) == (
        "                      measure  x . . . . . . . . . . .\n"
        "layer (oscillator_a, layer 3)  x . . . . . x . . . . .\n"
        "layer (oscillator_a, layer 2)  x . x . x . x . x . x .\n"
        "                        pulse  x x x x x x x x x x x x\n"
        "                       weight  4 1 2 1 2 1 3 1 2 1 2 1"
    )


def _resolved(
    meters: dict[str, object],
    hypermeters: dict[str, object],
    oscillators: list[dict[str, object]],
) -> ResolvedReading:
    return MetricMap.from_dict(
        {
            "id": "metric_map_1",
            "timeline": "clt_1",
            "meters": meters,
            "hypermeters": hypermeters,
            "readings": [{"id": "reading_1", "oscillators": oscillators}],
        },
        unit=SCORE[0],
        number_type=SCORE[1],
    ).resolve()


THREE_FOUR = {
    "layers": [{"pulse": [1, 4], "role": "beat"}, {"grouping": 3, "role": "measure"}]
}


def test_a_role_is_counted_on_the_first_oscillator_holding_it() -> None:
    reading = _resolved(
        {"three_four": THREE_FOUR},
        {
            "four_bars": {
                "layers": [
                    {"pulse": [3, 4], "role": "hyperbeat"},
                    {"grouping": 2, "name": "two bars"},
                    {"grouping": 2, "role": "hypermeasure"},
                ]
            },
            "halves": {
                "layers": [
                    {"pulse": [1, 4]},
                    {"grouping": 2, "role": "hyperbeat"},
                    {"grouping": 3, "role": "hypermeasure"},
                ]
            },
        },
        [
            {"id": "oscillator_1", "meter": "three_four", "hypermeter": "four_bars"},
            {
                "id": "oscillator_2",
                "hypermeter": "halves",
                "from": {"oscillator_1": {"measure": 3}},
                "until": {"hypermeasure": 2},
            },
        ],
    )
    assert reading.plot(3) == (
        "        hyperbeat              x . x . x .\n"
        "     hypermeasure  x . . . . . . . . . . .\n"
        "         two bars  x . . . . . x . . . . .\n"
        "measure/hyperbeat  x . . x . . x . . x . .\n"
        "             beat  x x x x x x x x x x x x\n"
        "            beats |1 2 3|1 2 3|1 2 3|1 2 3\n"
        "       hyperbeats |1 . . 2 . . 3 . . 4 . .\n"
        "           weight  4 1 1 2 1 1 4 1 2 2 2 1"
    )
    quarters = [0, 3, 6, 9, 12]
    assert [reading.get_label_at(q, "hyperbeat") for q in quarters] == [1, 2, 3, 4, 1]
    assert [reading.starts_unit_at(q, "hypermeasure") for q in quarters] == [
        True,
        False,
        False,
        False,
        True,
    ]


def test_a_later_oscillator_counts_a_role_no_earlier_one_holds() -> None:
    reading = _resolved(
        {"three_four": THREE_FOUR},
        {
            "two_bars": {
                "layers": [
                    {"pulse": [3, 4], "role": "hyperbeat"},
                    {"grouping": 2, "role": "hypermeasure"},
                ]
            }
        },
        [
            {"id": "oscillator_1", "meter": "three_four"},
            {
                "id": "oscillator_2",
                "hypermeter": "two_bars",
                "from": {"oscillator_1": {"measure": 3}},
            },
        ],
    )
    assert reading.plot(3) == (
        "     hypermeasure              x . . . . .\n"
        "measure/hyperbeat              x . . x . .\n"
        "          measure  x . . x . .\n"
        "             beat  x x x x x x x x x x x x\n"
        "            beats |1 2 3|1 2 3|1 2 3|1 2 3\n"
        "       hyperbeats  . . . . . .|1 . . 2 . .\n"
        "           weight  2 1 1 2 1 1 3 1 1 2 1 1"
    )
    quarters = [0, 3, 6, 9, 12]
    assert [reading.get_label_at(q, "hyperbeat") for q in quarters] == [1, 1, 1, 2, 1]
    assert [reading.starts_unit_at(q, "hypermeasure") for q in quarters] == [
        True,
        True,
        True,
        False,
        True,
    ]
