# ---
# jupyter:
#   jupytext:
#     formats: ipynb,py:percent
#     text_representation:
#       extension: .py
#       format_name: percent
#       format_version: '1.3'
#       jupytext_version: 1.19.3
#   kernelspec:
#     display_name: Python 3 (ipykernel)
#     language: python
#     name: python3
# ---

# %% [markdown]
# # How to Describe Meter and Hypermeter with Metric Maps
#
# You want to say how a piece is counted: which note value is the pulse, how
# pulses group into beats, beats into measures and measures into
# hypermeasures, where the count starts, and where it changes. And you want to
# say it as one reading among several, since two analysts may hear the same
# bars differently.
#
# A {{< glossary MetricMap >}} holds that for one timeline. It has four parts:
#
# - **meters** and **hypermeters**: named definitions, each a list of
#   **layers**, bottom-up. The first layer is the **pulse**, a note value;
#   every further layer groups units of the layer below. The two kinds are
#   built in exactly the same way.
# - **readings**: an interpreter's array of **oscillators**. An oscillator is
#   one use of a meter, a hypermeter or both over a stretch of the timeline.
# - **tempo maps**: clocks that place a reading's positions in seconds.
#
# A place is named by an **address**: counts on the layers of an oscillator,
# "measure 177, beat 3". Beats are not events and have no IDs; nothing is
# stored per beat. The map refers to no {{< glossary MeasureMap >}}: the
# library compares the two instead.
#
# Every example below is written as the manifest writes it and read with
# `MetricMap.from_dict()`. The IDs are yours to choose.

# %%
from fractions import Fraction

import pandas as pd

from timetoalign import (
    ContinuousLogicalTimeline,
    MeasureMap,
    MetricAddress,
    MetricDefinition,
    MetricLayer,
    MetricMap,
    NumberType,
    RekordboxLoader,
    Timeline,
    TimeUnit,
    compare_with_measure_map,
)
from timetoalign.loader.tabular import BeatTableLoader, RwcBeatLoader
from timetoalign.testdata import ensure_data


def score_map(oscillators, *, meters, hypermeters=None, tempo_maps=None):
    """A metric map of one reading on a score's axis (quarters, exact)."""
    form = {
        "id": "metric_map",
        "timeline": "score",
        "meters": meters,
        "readings": [{"id": "reading", "oscillators": oscillators}],
    }
    if hypermeters:
        form["hypermeters"] = hypermeters
    if tempo_maps:
        form["tempo_maps"] = tempo_maps
    return MetricMap.from_dict(
        form, unit=TimeUnit.quarters, number_type=NumberType.fraction
    )


def at(counts, oscillator):
    """An address: counts on the layers of an oscillator."""
    return MetricAddress.of(counts, oscillator)


def reason(error):
    """The reason a value was refused, without the validator's details."""
    text = str(error)
    if "Value error, " in text:
        text = text.split("Value error, ", 1)[1].split(" [type=", 1)[0]
    return text


# %% [markdown]
# ## A meter is a list of layers
#
# Common time, read down to the sixteenth: a sixteenth-note pulse (`[1, 16]`
# of a whole note), eighths grouping two pulses, quarters grouping two eighths
# and counted as the beat (`role: beat`), halves, and the measure. A layer
# with a role is counted as that; a layer without one is addressed by its
# `name`.
#
# `plot()` draws a definition alone: a row per layer, top first, with `x`
# where the layer ticks; the beat labels, with `|` where a cycle (one unit of
# the top layer) starts; and the **weight** of each point, the number of
# layers ticking there. The argument is the length of the stretch, in whole
# notes.

# %%
common_time = MetricDefinition.from_dict(
    {
        "layers": [
            {"pulse": [1, 16]},
            {"grouping": 2, "name": "eighth"},
            {"grouping": 2, "role": "beat", "name": "quarter"},
            {"grouping": 2, "name": "half"},
            {"grouping": 2, "role": "measure"},
        ]
    }
)
print(common_time.plot(1))

# %% [markdown]
# Which layers exist is the interpretation. The same bar read with fewer
# layers weighs differently, and other meters are other lists. A grouping may
# be a list of sizes, a cycle that runs on (`[3, 3, 2]`), and a size may be a
# fraction, written as a pair inside the list (`[[3, 2]]`): the layer then
# ticks at that multiple of the layer below. A layer may hold two roles: in
# fast 3/8 the measure is the beat.

# %%
meters = {
    "beats_only": [
        {"pulse": [1, 4], "role": "beat"},
        {"grouping": 4, "role": "measure"},
    ],
    "with_half_bar": [
        {"pulse": [1, 4], "role": "beat"},
        {"grouping": 2},
        {"grouping": 2, "role": "measure"},
    ],
    "alla_breve": [
        {"pulse": [1, 4]},
        {"grouping": 2, "role": "beat"},
        {"grouping": 2, "role": "measure"},
    ],
    "tresillo": [
        {"pulse": [1, 8]},
        {"grouping": [3, 3, 2], "role": "beat"},
        {"grouping": 3, "role": "measure"},
    ],
    "five_eight": [
        {"pulse": [1, 8]},
        {"grouping": [3, 2], "role": "beat"},
        {"grouping": 2, "role": "measure"},
    ],
    "fast_three_eight": [
        {"pulse": [1, 8]},
        {"grouping": 3, "role": ["beat", "measure"]},
    ],
    "slow_three_eight": [
        {"pulse": [1, 8], "role": "beat"},
        {"grouping": 3, "role": "measure"},
    ],
    "tempus_perfectum_prolatio_maior": [
        {"pulse": [1, 2], "name": "minim"},
        {"grouping": 3, "role": "beat", "name": "semibreve (prolatio maior)"},
        {"grouping": 3, "role": "measure", "name": "breve (tempus perfectum)"},
    ],
    "two_two_two_three": [
        {"pulse": [1, 8]},
        {"grouping": [2, 2, 2, 3], "role": "beat"},
        {"grouping": [2, 2], "name": "half"},
        {"grouping": 2, "role": "measure"},
    ],
    "quarters_and_dotted_quarters": [
        {"pulse": [1, 8]},
        {"grouping": 2, "name": "quarter"},
        {"grouping": [[3, 2]], "role": "beat", "name": "dotted quarter"},
        {"grouping": 2, "role": "measure"},
    ],
}
lengths = {
    "five_eight": Fraction(5, 8),
    "fast_three_eight": Fraction(3, 4),
    "slow_three_eight": Fraction(3, 4),
    "tempus_perfectum_prolatio_maior": Fraction(9, 2),
    "two_two_two_three": Fraction(9, 4),
    "quarters_and_dotted_quarters": Fraction(3, 2),
}
for name, layers in meters.items():
    definition = MetricDefinition.from_dict({"layers": layers})
    print(name, definition.plot(lengths.get(name, 1)), sep="\n", end="\n\n")

# %% [markdown]
# Fast and slow 3/8 tick at the same places and differ only in which layer is
# the beat: one beat to the bar, or three. `two_two_two_three` is a nested
# uneven meter, beats of 2, 2, 2 and 3 eighths grouped in two halves; two
# measures of it are shown.
#
# A definition can also be built up layer by layer, as an editor would:
# start from the pulse and add each grouping with `with_layer()`.

# %%
built = MetricDefinition(layers=(MetricLayer(pulse=Fraction(1, 4), role="beat"),))
built = built.with_layer(MetricLayer(grouping=2, name="half"))
built = built.with_layer(MetricLayer(grouping=2, role="measure"))
built.to_dict()

# %% [markdown]
# ## A meter and a hypermeter together
#
# A hypermeter is a list of layers too, with a pulse of its own. Here the
# pulse is a whole note, counted as the hyperbeat, so in 4/4 it coincides
# with the measure; two layers of two bars each make a four-bar hypermeasure.
# One oscillator uses both. A reading is resolved with `resolve()`, which
# places its oscillators and answers the queries on it; its `plot()` draws a
# stretch of it (`by` names the layer whose ticks are the columns).
#
# Where layers of the meter and the hypermeter tick at the same places
# (`measure/hyperbeat`), they count once.

# %%
four_four = {
    "layers": [
        {"pulse": [1, 4], "role": "beat"},
        {"grouping": 2, "name": "half"},
        {"grouping": 2, "role": "measure"},
    ]
}
three_four = {
    "layers": [{"pulse": [1, 4], "role": "beat"}, {"grouping": 3, "role": "measure"}]
}
four_bars = {
    "layers": [
        {"pulse": [1, 1], "role": "hyperbeat"},
        {"grouping": 2, "name": "two bars"},
        {"grouping": 2, "role": "hypermeasure"},
    ]
}
bars = score_map(
    [{"id": "bars", "meter": "four_four", "hypermeter": "four_bars"}],
    meters={"four_four": four_four},
    hypermeters={"four_bars": four_bars},
).resolve()
print(bars.plot(4, by="beat"))

# %% [markdown]
# Where no hypermeter is stated, every measure is its own hypermeasure: that
# is implied and never written.
#
# ## Where a cycle starts
#
# An oscillator starts at a `|` unless its definition says otherwise. A
# reading may use a definition with changes, `{"use": name, …}`, overriding
# two of its keys for that oscillator:
#
# - `cycle_shift` moves every tick of the list later against `|`, by a note
#   value: a positive value is an anacrusis.
# - `start_beat` names the beat the oscillator begins on.

# %%
for reference in (
    {"use": "four_four", "cycle_shift": [1, 4]},
    {"use": "four_four", "start_beat": 4},
    {"use": "four_four", "cycle_shift": [1, 4], "start_beat": 2},
):
    shifted = score_map(
        [{"id": "bars", "meter": reference}], meters={"four_four": four_four}
    ).resolve()
    print(reference, shifted.plot(Fraction(9, 4), by="beat"), sep="\n", end="\n\n")

# %% [markdown]
# With `cycle_shift` the numbers move against `|`: the cycle `|4 1 2 3` opens
# with its upbeat. With `start_beat` the cycles keep their place and the
# oscillator begins before the first, on beat 4. A fraction of `start_beat`
# is a share of a beat: an eighth-note pickup in fast 3/8 begins two thirds
# through beat 1, `start_beat: [5, 3]`.

# %%
fast = {"layers": meters["fast_three_eight"]}
pickup = score_map(
    [{"id": "bars", "meter": {"use": "fast_three_eight", "start_beat": [5, 3]}}],
    meters={"fast_three_eight": fast},
).resolve()
print(pickup.plot(Fraction(7, 8)))

# %% [markdown]
# `phase_shift` moves the ticks of one layer only, on top of the cycle shift,
# and the layers above still group the unshifted units. A backbeat layer that
# ticks on beats 2 and 4 and weighs 2 (`weight` sets a layer's weight; 1
# unless stated):

# %%
backbeat = MetricDefinition.from_dict(
    {
        "layers": [
            {"pulse": [1, 4], "role": "beat"},
            {"grouping": 2, "name": "backbeat", "phase_shift": [1, 4], "weight": 2},
            {"grouping": 2, "role": "measure"},
        ]
    }
)
print(backbeat.plot(2, by="beat"))

# %% [markdown]
# The same keys apply in a hypermeter. Hypermeasures that start one bar before
# their strong bar are `cycle_shift: [1, 1]`, one whole note; plotted by
# measure:

# %%
anacrustic = score_map(
    [
        {
            "id": "bars",
            "meter": "four_four",
            "hypermeter": {"use": "four_bars", "cycle_shift": [1, 1]},
        }
    ],
    meters={"four_four": four_four},
    hypermeters={"four_bars": four_bars},
).resolve()
print(anacrustic.plot(10, by="measure"))

# %% [markdown]
# ## Addresses
#
# An address names an oscillator by its ID and counts on its layers, by role
# or by name, hypermetrical ones included; `pulse` names the oscillator's
# lowest layer. The first count names a unit (measure 3), each further one a
# tick inside it, counted from 1 at the unit's downbeat. Counting starts at
# the first `|` within the oscillator: what lies before it is unit 0, the
# pickup.
#
# `get_coordinate_for(address)` returns the position on the timeline's axis,
# here in quarters; `get_address_at(position, layers=…)` goes the other way.

# %%
sixteenths = score_map(
    [{"id": "bars", "meter": "common_time", "hypermeter": "four_bars"}],
    meters={"common_time": common_time.to_dict()},
    hypermeters={"four_bars": four_bars},
).resolve()
addresses = [
    {"measure": 3},
    {"measure": 3, "beat": 2},
    {"measure": 3, "eighth": 4},
    {"measure": 3, "pulse": 7},
    {"measure": 3, "half": 2},
    {"hypermeasure": 2, "hyperbeat": 3},
    {"hypermeasure": 2, "two bars": 2},
    {"hypermeasure": 1, "beat": 5},
]
{
    str(counts): str(sixteenths.get_coordinate_for(at(counts, "bars")))
    for counts in addresses
}

# %%
{
    "19/2 quarters": sixteenths.get_address_at(
        Fraction(19, 2), layers=("measure", "beat", "pulse")
    ).to_dict(),
    "19/2 quarters, in pulses": sixteenths.get_address_at(
        Fraction(19, 2), layers=("measure", "pulse")
    ).to_dict(),
    "36 quarters": sixteenths.get_address_at(
        36, layers=("hypermeasure", "hyperbeat")
    ).to_dict(),
}

# %% [markdown]
# The count on an address's highest layer is 0 or more (0 is the pickup);
# every other count is 1 or more. A position that is no tick of the last
# layer asked for has no address there: it is refused, never rounded.

# %%
refusals = {}
try:
    at({"measure": 6, "beat": 0}, "bars")
except ValueError as error:
    refusals["beat 0"] = reason(error)
try:
    sixteenths.get_address_at(Fraction(37, 4), layers=("measure", "beat"))
except ValueError as error:
    refusals["between two beats"] = reason(error)
refusals

# %% [markdown]
# Within one oscillator every key, a role, a name or `pulse`, is answered by
# exactly one layer. A layer named `half` in both a meter and a hypermeter
# that one oscillator uses would make `{"half": 2}` ambiguous, so the map is
# refused when it is built:

# %%
half_hyper = {
    "layers": [
        {"pulse": [1, 1], "role": "hyperbeat"},
        {"grouping": 2, "name": "half"},
        {"grouping": 2, "role": "hypermeasure"},
    ]
}
try:
    score_map(
        [{"id": "bars", "meter": "four_four", "hypermeter": "half_hyper"}],
        meters={"four_four": four_four},
        hypermeters={"half_hyper": half_hyper},
    )
except ValueError as error:
    message = reason(error)
message

# %% [markdown]
# ## Succession and overlap
#
# A change of meter is an oscillator with `until`, followed by another whose
# `from` is an address on the first. Every oscillator after the first starts
# at an address, which names the oscillator it counts on; an `until` without
# an ID counts on its own oscillator. Here 4/4 runs to the first oscillator's
# measure 3, where 3/4 takes over:

# %%
change = score_map(
    [
        {"id": "common", "meter": "four_four", "until": {"measure": 3}},
        {"id": "waltz", "meter": "three_four", "from": {"common": {"measure": 3}}},
    ],
    meters={"four_four": four_four, "three_four": three_four},
).resolve()
print(change.plot(Fraction(7, 2), by="beat"))

# %% [markdown]
# An oscillator without `until` runs on, and anything coming in later
# overlaps it. Overlap is how two meters at once are written: a hemiola is a
# 3/2 bar laid over two 3/4 bars, from the 3/4 oscillator's measure 2 and for
# one 3/2 measure of its own. Where oscillators overlap, the weight sums the
# layers of both; layers ticking at the same places (the quarter pulse) count
# once. The counting row follows the oscillator that began first.

# %%
three_two = {
    "layers": [
        {"pulse": [1, 4]},
        {"grouping": 2, "role": "beat", "name": "half"},
        {"grouping": 3, "role": "measure", "name": "3/2 measure"},
    ]
}
hemiola = score_map(
    [
        {"id": "waltz", "meter": "three_four"},
        {
            "id": "hemiola",
            "meter": "three_two",
            "from": {"waltz": {"measure": 2}},
            "until": {"measure": 2},
        },
    ],
    meters={"three_four": three_four, "three_two": three_two},
).resolve()
print(hemiola.plot(3, by="beat"))

# %% [markdown]
# ## Readings that vary others: Beethoven, Symphony No. 9, second movement
#
# The movement is in 3/4, felt one to the bar: a quarter pulse grouped in
# threes, one layer that is both beat and measure. An edition prints "Ritmo
# di tre battute" at m. 177 and "Ritmo di quattro battute" at m. 234: two
# hypermeters, each with a dotted-half pulse (one bar here). A first reading
# states what the edition prints.
#
# A reading may vary another (`varies`): its oscillators are added to the
# varied reading's, and it may address the varied reading's oscillators. A
# second reading adds the four-bar rhythm that the edition implies from
# m. 9 but does not print. A third, by a hypothetical analyst with invented
# bar numbers, varies the second: it hears the four-bar units shifted by one
# bar of anacrusis over mm. 56–75 and `overrides` the second reading's
# hypermeter there. `overrides: true` switches off, for the oscillator's
# stretch, every hypermeter (or, on a meter, every meter) of the varied
# reading; the name of a definition switches off only the oscillators using
# it.
#
# The tempo map is the score's tempo indication, dotted half = 116, placed at
# an address. Provenance may be stated per oscillator, as anywhere in the
# format.

# %%
ninth = MetricMap.from_dict(
    {
        "id": "ninth_scherzo",
        "timeline": "score",
        "meters": {
            "one_in_a_bar": {
                "layers": [
                    {"pulse": [1, 4]},
                    {"grouping": 3, "role": ["beat", "measure"]},
                ]
            }
        },
        "hypermeters": {
            "ritmo_di_tre_battute": {
                "layers": [
                    {"pulse": [3, 4], "role": "hyperbeat"},
                    {
                        "grouping": 3,
                        "role": "hypermeasure",
                        "name": "ritmo di tre battute",
                    },
                ]
            },
            "ritmo_di_quattro_battute": {
                "layers": [
                    {"pulse": [3, 4], "role": "hyperbeat"},
                    {"grouping": 2, "name": "two bars"},
                    {
                        "grouping": 2,
                        "role": "hypermeasure",
                        "name": "ritmo di quattro battute",
                    },
                ]
            },
        },
        "readings": [
            {
                "id": "edition",
                "name": "the edition's markings",
                "oscillators": [
                    {
                        "id": "bars",
                        "meter": "one_in_a_bar",
                        "provenance": [
                            {
                                "method": "inferred",
                                "note": "tempo indication, dotted half = 116",
                            }
                        ],
                    },
                    {
                        "id": "tre",
                        "hypermeter": "ritmo_di_tre_battute",
                        "from": {"bars": {"measure": 177}},
                        "until": {"bars": {"measure": 234}},
                        "provenance": [
                            {"method": "imported", "note": "Ritmo di tre battute"}
                        ],
                    },
                    {
                        "id": "quattro",
                        "hypermeter": "ritmo_di_quattro_battute",
                        "from": {"bars": {"measure": 234}},
                        "provenance": [
                            {"method": "imported", "note": "Ritmo di quattro battute"}
                        ],
                    },
                ],
            },
            {
                "id": "implied",
                "name": "an implied four-bar rhythm",
                "varies": "edition",
                "oscillators": [
                    {
                        "id": "implied_quattro",
                        "hypermeter": "ritmo_di_quattro_battute",
                        "from": {"bars": {"measure": 9}},
                        "until": {"bars": {"measure": 177}},
                        "provenance": [
                            {
                                "method": "manual",
                                "note": "implied; no marking in the edition",
                            }
                        ],
                    }
                ],
            },
            {
                "id": "analyst",
                "name": "hypothetical analyst (bar numbers invented for the example)",
                "varies": "implied",
                "oscillators": [
                    {
                        "id": "anacrustic",
                        "hypermeter": {
                            "use": "ritmo_di_quattro_battute",
                            "cycle_shift": [3, 4],
                            "overrides": True,
                        },
                        "from": {"bars": {"measure": 56}},
                        "until": {"bars": {"measure": 76}},
                        "provenance": [{"method": "manual"}],
                    }
                ],
            },
        ],
        "tempo_maps": [
            {
                "id": "marking",
                "kind": "tempo_indication",
                "entries": [
                    {"at": {"bars": {"measure": 1}}, "bpm": 116, "per": [3, 4]}
                ],
            }
        ],
    },
    unit=TimeUnit.quarters,
    number_type=NumberType.fraction,
)
readings = {reading.id: ninth.resolve(reading.id) for reading in ninth.readings}

# %% [markdown]
# `get_label_at(at, "hyperbeat")` gives a position's hyperbeat in its
# hypermeasure, `get_weight_at(at)` its weight, and
# `starts_unit_at(at, "hypermeasure")` whether a hypermeasure starts there.
# At the downbeats of selected bars, in each reading (hyperbeat and weight;
# `|` where a hypermeasure starts):


# %%
def bar_cell(reading, measure):
    """A bar's hyperbeat and weight, with ``|`` where a hypermeasure starts."""
    downbeat = at({"measure": measure}, "bars")
    start = "|" if reading.starts_unit_at(downbeat, "hypermeasure") else " "
    return (
        f"{start}{reading.get_label_at(downbeat, 'hyperbeat')}, "
        f"weight {reading.get_weight_at(downbeat)}"
    )


measures = [1, 8, 9, 10, 11, 12, 55, 56, 57, 58, 59, 60, 61, 76, 77]
measures += [177, 178, 179, 180, 234, 235, 236, 237]
pd.DataFrame(
    {
        name: [bar_cell(reading, measure) for measure in measures]
        for name, reading in readings.items()
    },
    index=pd.Index(measures, name="measure"),
)

# %% [markdown]
# Until m. 9 every reading hears one-bar hypermeasures (hyperbeat 1,
# weight 2). From m. 9 the implied four-bar rhythm weighs its bars `4 2 3 2`:
# two layers of two bars each. As one layer `{"grouping": 4}` they would
# weigh `3 2 2 2`; which it is, is the analyst's statement. The analyst's
# reading keeps the hyperbeats and weights of the reading it varies over
# mm. 55–61 but begins its units one bar earlier, at m. 56 and m. 60, and
# returns to it at m. 76. From m. 177 the three readings agree: they all
# hold the edition's markings.
#
# Plotted by measure from m. 54, the implied rhythm and the analyst's:

# %%
from_54 = at({"measure": 54}, "bars")
for name in ("implied", "analyst"):
    print(
        name, readings[name].plot(6, by="measure", start=from_54), sep="\n", end="\n\n"
    )

# %% [markdown]
# On a score a tempo indication is turned into seconds only when asked:
# `get_seconds_for(at, tempo_map=…)` reads the clock, exactly on an exact
# axis.

# %%
{
    f"m. {measure}": str(
        readings["edition"].get_seconds_for(
            at({"measure": measure}, "bars"), tempo_map="marking"
        )
    )
    for measure in (9, 177, 234)
}

# %% [markdown]
# That is 4.138 s, 91.034 s and 120.517 s, counted in notated order.
#
# ## Hypermeter on a recording
#
# On a recording the timeline's axis is seconds, and a tempo map places the
# reading's positions. This reading hears the form of a hard-techno track as
# hypermeter, all layers building up in twos: 4/4 from the first beat at
# 0.061 s, a sixteen-bar cycle whose last bar is m. 1 (`start_beat: 16`), a
# four-bar unit over mm. 18–21, and layers up to thirty-two bars from m. 22.
# The first oscillator states its start as a coordinate (`from: 0.061`); a
# steady tempo map runs at 160 quarters a minute.


# %%
def doubling(top):
    """A hypermeter of layers of two bars each, up to *top* bars."""
    layers = [
        {"pulse": [1, 1], "role": "hyperbeat"},
        {"grouping": 2, "name": "two bars"},
    ]
    layers.append({"grouping": 2, "role": "hypermeasure"})
    size = 8
    while size <= top:
        layers.append({"grouping": 2, "name": f"{size} bars"})
        size *= 2
    return {"layers": layers}


bass_kick = MetricMap.from_dict(
    {
        "id": "bass_kick",
        "timeline": "recording",
        "meters": {"four_four": four_four},
        "hypermeters": {
            "sixteen_bars": doubling(16),
            "four_bars": doubling(4),
            "thirty_two_bars": doubling(32),
        },
        "readings": [
            {
                "id": "form",
                "name": "form hierarchy read as hypermeter",
                "oscillators": [
                    {"id": "bars", "meter": "four_four", "from": 0.061},
                    {
                        "id": "sixteen",
                        "hypermeter": {"use": "sixteen_bars", "start_beat": 16},
                        "from": {"bars": {"measure": 1}},
                        "until": {"bars": {"measure": 18}},
                    },
                    {
                        "id": "four",
                        "hypermeter": "four_bars",
                        "from": {"bars": {"measure": 18}},
                        "until": {"bars": {"measure": 22}},
                    },
                    {
                        "id": "thirty_two",
                        "hypermeter": "thirty_two_bars",
                        "from": {"bars": {"measure": 22}},
                    },
                ],
            }
        ],
        "tempo_maps": [
            {
                "id": "clock",
                "kind": "steady",
                "entries": [{"at": 0.061, "bpm": 160, "per": [1, 4]}],
            }
        ],
    },
    unit=TimeUnit.seconds,
    number_type=NumberType.float,
)
form = bass_kick.resolve()
pd.DataFrame(
    [
        {
            "measure": measure,
            "seconds": form.get_coordinate_for(at({"measure": measure}, "bars")).value,
            "hyperbeat": form.get_label_at(
                at({"measure": measure}, "bars"), "hyperbeat"
            ),
            "weight": form.get_weight_at(at({"measure": measure}, "bars")),
        }
        for measure in (1, 2, 3, 4, 6, 10, 17, 18, 21, 22, 26, 30, 38, 54)
    ]
)

# %% [markdown]
# A position on a float axis written as a JSON number is read as the exact
# decimal it writes, and the library computes with it exactly: the third beat
# of m. 1 sounds at 0.061 + 2 × 0.375 s, which is 0.811 s, not the
# 0.8109999999999999 that float arithmetic would give. Values on a float axis
# leave the library as floats.

# %%
form.get_coordinate_for(at({"measure": 1, "beat": 3}, "bars"))

# %%
print(form.plot(8, by="measure"))

# %% [markdown]
# ## A default reading from a score's MeasureMap
#
# A score's {{< glossary MeasureMap >}} states its measures and their time
# signatures. `MetricMap.from_measure_map()` generates the default reading of
# those signatures: one meter per signature, its pulse the signature's unit
# and its beats the signature's default beats (12/8: four beats of three
# eighths; 3/4: three quarter beats). One oscillator runs on as long as each
# measure begins where the running meter puts it; a new one starts wherever a
# measure does not: at a signature change, after a bar of irregular length
# (an incomplete first ending followed by the second, too), and after measures
# without a meter. Each oscillator follows the one before by `until` and
# `from`. A first
# measure shorter than its signature is the pickup, measure 0, and the first
# oscillator's `start_beat` names the beat it begins on.
#
# Chopin's Nocturne Op. 9 No. 2 opens with a one-eighth pickup in 12/8 and
# changes to 3/4, 2/4 and back to 12/8. Its measures come from a Verovio
# timemap:

# %%
timemap = ensure_data("performance_precision") / "Chopin Nocturne Op. 9 No. 2.json"
nocturne_measures = MeasureMap.from_verovio_timemap(timemap)
default = MetricMap.from_measure_map(nocturne_measures, timeline="nocturne")
{
    "meters": {name: meter.to_dict() for name, meter in default.meters.items()},
    "oscillators": [
        oscillator.to_dict() for oscillator in default.readings[0].oscillators
    ],
}

# %% [markdown]
# The pickup is the last eighth of beat 4: `start_beat: [14, 3]`, two thirds
# through beat 4. Every ID the call mints is seeded from the content, so it is
# the same on every run.
#
# `compare_with_measure_map(metric_map, measure_map)` checks the measure layer
# of a reading's chain of meter oscillators against the MeasureMap, in count
# and in lengths. The pickup is covered; other irregular measures (a split
# bar, a cadenza) are listed as not checked.

# %%
check = compare_with_measure_map(default, nocturne_measures)
{
    "consistent": check.is_consistent,
    "measures": check.measure_count,
    "measures of the reading": check.reading_measure_count,
    "matches": len(check.matches),
    "not checked": len(check.not_checked),
}

# %% [markdown]
# A reading that misses the meter changes, 12/8 throughout, is reported
# measure by measure: each pair names the MeasureMap's measure (by its
# `count`, the pickup its first), the reading's address (the pickup its
# measure 0, so the reading's measure 33 is the MeasureMap's 34th), and the
# expected and found start and length, in quarters.

# %%
twelve_eight = {
    "layers": [
        {"pulse": [1, 8]},
        {"grouping": 3, "role": "beat"},
        {"grouping": 4, "role": "measure"},
    ]
}
throughout = score_map(
    [{"id": "bars", "meter": {"use": "twelve_eight", "start_beat": [14, 3]}}],
    meters={"twelve_eight": twelve_eight},
)
wrong = compare_with_measure_map(throughout, nocturne_measures)
pd.DataFrame(
    [
        {
            "MeasureMap count": None if pair.measure is None else pair.measure.count,
            "address": None if pair.address is None else pair.address.to_dict(),
            "expected start": pair.expected_start,
            "found start": pair.found_start,
            "expected length": pair.expected_length,
            "found length": pair.found_length,
        }
        for pair in wrong.differences
    ]
)

# %% [markdown]
# ## Beat grids from sources
#
# A source that states a beat grid is read as a metric map: a meter, a start
# beat and a tempo map. A Rekordbox `<TEMPO Inizio="0.082" Bpm="160.00"
# Metro="4/4" Battito="3"/>` row is a meter (`Metro`), a start beat
# (`Battito`) and a steady tempo entry at `Inizio`. Each timeline the
# `RekordboxLoader` creates holds its track's map as `timeline.metric_map`.

# %%
rekordbox = RekordboxLoader.from_file(
    ensure_data("audio") / "moriero_dj_set" / "rekordbox.xml"
)
track_index = [track.name for track in rekordbox.tracks].index("See Me Coming")
see_me_coming = rekordbox.create_timelines()[track_index]
see_me_coming.metric_map.to_dict()

# %% [markdown]
# A beat table lists every beat with its time and its label in its measure.
# `BeatTableLoader` reads the rows as `Beat` events and the same rows as a
# metric map: a meter of an unknown pulse (the table states no note value),
# the first label as the start beat, and an **observed** tempo map, one time
# per beat as written. The techno corpus's beat table of the same track:

# %%
beat_table = BeatTableLoader.from_file(
    ensure_data("metric") / "techno_corpus" / "01. See Me Coming.beats.csv"
).create_timeline()
written = beat_table.metric_map.to_dict()
written["tempo_maps"][0]["times"] = written["tempo_maps"][0]["times"][:4] + ["…"]
written

# %% [markdown]
# Rendered at their beat layers with `get_addressed_ticks()`, each tick with
# its address, the two maps give the same 683 beats, time for time and label
# for label: the Rekordbox grid reproduces the table.


# %%
def beat_rows(timeline, end=None):
    """The rendered beat layer of a timeline's metric map: time, measure, beat."""
    ticks = timeline.metric_map.resolve().get_addressed_ticks("beat", end=end)
    return [(time.value, *dict(address.counts).values()) for time, address in ticks]


from_rekordbox = beat_rows(see_me_coming, end=see_me_coming.length.value)
from_table = beat_rows(beat_table)
{
    "beats": (len(from_rekordbox), len(from_table)),
    "equal": from_rekordbox == from_table,
    "first three": from_table[:3],
}

# %% [markdown]
# Under an unknown pulse a plot's length counts pulses. An RWC beat file
# (`t;beat`, read by `RwcBeatLoader`) whose first beat is beat 2:

# %%
rwc = RwcBeatLoader.from_file(
    ensure_data("metric") / "rwc_annotations" / "RWC_C025B.csv"
).create_timeline()
rwc_reading = rwc.metric_map.resolve()
print(rwc_reading.plot(8, by="beat"))
{
    "beats": len(rwc_reading.get_addressed_ticks("beat")),
    "first two": [
        (time.value, address.to_dict())
        for time, address in rwc_reading.get_addressed_ticks("beat")[:2]
    ],
}

# %% [markdown]
# More on rendering grids, tempo changes and annotation files:
# [How to Build Beat Grids](how01_beat_grids.ipynb).
#
# ## A timeline holds its map, and a manifest writes it
#
# A timeline holds one metric map, attached with `add_metric_map()`; the map
# names the timeline by its ID, and lies on the timeline's axis. The
# Nocturne's score timeline holds its MeasureMap and the default reading:

# %%
last = nocturne_measures.measures[-1]
nocturne = ContinuousLogicalTimeline(
    length=last.qstamp + last.actual_length, uid="nocturne", name="Nocturne Op. 9 No. 2"
)
nocturne.add_measure_map(nocturne_measures)
nocturne.add_metric_map(default)
nocturne.metric_map is default

# %% [markdown]
# A TimeToShare manifest lists every metric map in its top-level
# `metric_maps`, beside `measure_maps`; in the manifest every ID is written
# with `#`. `Timeline.from_dict()` reads it back onto its timeline:

# %%
manifest = nocturne.to_dict()
{key: manifest[key] for key in ("timelines", "metric_maps")}

# %%
read_back = Timeline.from_dict(manifest)
first = read_back.metric_map.readings[0].oscillators[0].id
{
    "same map": read_back.metric_map == nocturne.metric_map,
    "measure 33, the first 3/4 bar": str(
        read_back.metric_map.resolve().get_coordinate_for(at({"measure": 33}, first))
    ),
}

# %% [markdown]
# ## Summary
#
# | Task | Call |
# |---|---|
# | A metric map from its written form | `MetricMap.from_dict(form, unit=…, number_type=…)` |
# | A definition at a glance | `MetricDefinition.from_dict(…).plot(length)` |
# | Build a definition layer by layer | `MetricDefinition(layers=…).with_layer(MetricLayer(…))` |
# | The queries on a reading | `metric_map.resolve(reading_id)` |
# | A stretch of a reading as text | `reading.plot(length, by=…, start=…)` |
# | Address to position | `reading.get_coordinate_for(MetricAddress.of({...}, oscillator))` |
# | Position to address | `reading.get_address_at(at, layers=…)` |
# | Label, weight, unit start | `get_label_at(at, role)`, `get_weight_at(at)`, `starts_unit_at(at, role)` |
# | Ticks with their addresses | `reading.get_addressed_ticks(layer, end=…)` |
# | Seconds through a tempo map | `reading.get_seconds_for(at, tempo_map=…)` |
# | Shift a cycle, begin off the downbeat, shift one layer | `cycle_shift`, `start_beat`, `phase_shift` |
# | A meter change, two meters at once | `until` and `from`; an oscillator without `until` |
# | One reading varying another | `varies`, `overrides` |
# | The default reading of a score | `MetricMap.from_measure_map(measure_map, timeline=…)` |
# | Check a reading against the MeasureMap | `compare_with_measure_map(metric_map, measure_map)` |
# | Grids from sources | `RekordboxLoader`, `BeatTableLoader`, `RwcBeatLoader`: `timeline.metric_map` |
# | A timeline's map in a manifest | `timeline.add_metric_map(…)`, `to_dict()`, `Timeline.from_dict()` |
