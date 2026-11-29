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
# # How to Build Beat Grids
#
# You have a recording, you know its tempo, and you know the second at which a
# beat sounds. You want the beat and measure times, and you want them in a file
# an annotation program can open.
#
# A beat grid is a meter, a start beat and a tempo map. All three belong to a
# timeline's **metric map**: the meter says how beats group into measures, the
# start beat which beat of a measure the grid begins on, and the tempo map
# where each beat sounds in seconds. The grid itself is never stored: it is
# one layer of one reading of the map, rendered on the timeline's axis, each
# beat with its **address** (measure, beat in measure). Beats are not events
# and have no IDs; an address names a beat. Nothing is stored per beat, so a
# grid can cover a whole DJ set as cheaply as a bar. The whole model, meters
# and hypermeters, readings and their variants, and the check against a
# score's measures, is in
# [How to Describe Meter and Hypermeter with Metric Maps](how01_metric_maps.ipynb).

# %%
import csv
from pathlib import Path
from tempfile import TemporaryDirectory

import pandas as pd

from timetoalign import MetricAddress, MetricMap, NumberType, RekordboxLoader, TimeUnit
from timetoalign.testdata import ensure_data


def grid_table(ticks):
    """The rendered ticks of a layer as a table: seconds, measure, beat."""
    return pd.DataFrame(
        [{"seconds": time.value, **dict(address.counts)} for time, address in ticks]
    )


# %% [markdown]
# ## One tempo statement, one grid
#
# A metric map is written as the manifest writes it and read with
# `MetricMap.from_dict()`, given the unit and number type of the timeline it
# belongs to (here a recording: seconds, floats). It holds:
#
# - a **meter** `four_four`: a pulse of a quarter note (`[1, 4]` of a whole
#   note) that is counted as the beat, and a measure grouping four of them;
# - a **reading** with one **oscillator**, one use of that meter. It starts at
#   0.5 s (`from`) on beat 3 of its measure (`start_beat`);
# - a **steady tempo map**: 160 quarters a minute from 0.5 s on.
#
# The IDs are yours to choose; addresses name the oscillator by its ID.

# %%
metric_map = MetricMap.from_dict(
    {
        "id": "beats",
        "timeline": "recording",
        "meters": {
            "four_four": {
                "layers": [
                    {"pulse": [1, 4], "role": "beat"},
                    {"grouping": 4, "role": "measure"},
                ]
            }
        },
        "readings": [
            {
                "id": "grid",
                "oscillators": [
                    {
                        "id": "meter",
                        "meter": {"use": "four_four", "start_beat": 3},
                        "from": 0.5,
                    }
                ],
            }
        ],
        "tempo_maps": [
            {
                "id": "clock",
                "kind": "steady",
                "entries": [{"at": 0.5, "bpm": 160, "per": [1, 4]}],
            }
        ],
    },
    unit=TimeUnit.seconds,
    number_type=NumberType.float,
)
print(metric_map.meters["four_four"].plot(1))

# %% [markdown]
# The plot is the meter alone, one measure long: a row per layer (`x` where it
# ticks), the beat labels with `|` where a measure starts, and the metric
# weight of each beat. `resolve()` places the reading's oscillators and
# answers the queries on it.

# %%
reading = metric_map.resolve()
print(reading.plot(2))

# %% [markdown]
# Two measures from where the reading begins: it opens on beat 3, so the
# first two beats are measure 0, the part of a bar before the first downbeat,
# and measure 1 opens on the third.

# %% [markdown]
# ## The beat grid
#
# `get_addressed_ticks()` renders one layer of an oscillator in a stretch, each
# tick with its address. The beat layer from where the reading begins to 6 s
# is the beat grid:

# %%
beats = grid_table(reading.get_addressed_ticks("beat", end=6.0))
beats.head(8)

# %% [markdown]
# **Downbeats are the ticks of the measure layer**, rendered the same way;
# there is nothing a separate downbeat list could know.

# %%
downbeats = grid_table(
    reading.get_addressed_ticks("measure", layers=("measure",), end=6.0)
)
{"beats": len(beats), "downbeats": downbeats["seconds"].tolist()}

# %% [markdown]
# ## Asking in both directions
#
# `get_coordinate_for(address)` goes from an address to a
# `Coordinate` in seconds; `get_address_at(seconds)` goes the other way.

# %%
{
    "measure 2": reading.get_coordinate_for(MetricAddress.of({"measure": 2}, "meter")),
    "measure 2, beat 3": reading.get_coordinate_for(
        MetricAddress.of({"measure": 2, "beat": 3}, "meter")
    ),
    "the beat at 2.375 s": reading.get_address_at(2.375).to_dict(),
    "the measure 2.4 s lies in": reading.get_address_at(
        2.4, layers=("measure",)
    ).to_dict(),
}

# %% [markdown]
# An address counts on layers: the first count names a unit (measure 2), each
# further one a tick inside it (its beat 3). A position between two beats lies
# in a measure but is no beat, so asked for measure and beat it is refused
# rather than rounded; asked for the measure alone it answers.
#
# The reading knows more than the grid: the beat label and the metric weight
# of a position, and its time through the tempo map.

# %%
{
    "beat label at 2.375 s": reading.get_label_at(2.375),
    "weight at the downbeat 1.25 s": reading.get_weight_at(1.25),
    "weight at 2.375 s": reading.get_weight_at(2.375),
}

# %% [markdown]
# ## A tempo change
#
# A tempo map holds as many entries as the source states. An entry is placed
# at a time on the recording, or at an address: here 128 quarters a minute
# from measure 9 on. Measures before it last 1.5 s, measures after it 1.875 s.

# %%
form = metric_map.to_dict()
form["tempo_maps"][0]["entries"].append(
    {"at": {"meter": {"measure": 9}}, "bpm": 128, "per": [1, 4]}
)
changing = MetricMap.from_dict(
    form, unit=TimeUnit.seconds, number_type=NumberType.float
).resolve()
{
    f"measure {measure}": changing.get_coordinate_for(
        MetricAddress.of({"measure": measure}, "meter")
    )
    for measure in (8, 9, 10, 11)
}

# %% [markdown]
# ## A re-anchor that breaks the count
#
# A source may restart the count mid-recording: a beat grid re-anchored on
# beat 3 where the running count says beat 1. That is a second oscillator. It
# starts at an address on the first (`from`), the first stops there
# (`until`), and the second states its own start beat. Measures 1 to 3 below
# run on the first; at its measure 4 the second takes over on beat 3.

# %%
form = metric_map.to_dict()
(first,) = form["readings"][0]["oscillators"]
first["until"] = {"meter": {"measure": 4}}
form["readings"][0]["oscillators"].append(
    {
        "id": "re-anchored",
        "meter": {"use": "four_four", "start_beat": 3},
        "from": {"meter": {"measure": 4}},
    }
)
re_anchored = MetricMap.from_dict(
    form, unit=TimeUnit.seconds, number_type=NumberType.float
).resolve()
grid_table(
    re_anchored.get_addressed_ticks("beat", oscillator="re-anchored", end=8.0)
).head(4)

# %% [markdown]
# The second oscillator counts its own measures: its first two beats are its
# measure 0. Each beat keeps one address on the oscillator that sounds it,
# so beat 3 of the first oscillator's measure 3 and beat 3 of the second's
# measure 0 are two instants, named apart:

# %%
{
    "beat 3 of measure 3, first oscillator": re_anchored.get_coordinate_for(
        MetricAddress.of({"measure": 3, "beat": 3}, "meter")
    ),
    "beat 3 of measure 0, second oscillator": re_anchored.get_coordinate_for(
        MetricAddress.of({"measure": 0, "beat": 3}, "re-anchored")
    ),
}

# %% [markdown]
# ## From a Rekordbox export
#
# You rarely write a grid by hand: a loader states the grid its source holds.
# `RekordboxLoader.create_metric_maps()` returns one metric map per track of a
# Rekordbox collection (`create_metric_map()` the only track's), and each
# timeline `create_timelines()` makes holds its track's map as
# `timeline.metric_map`. Each
# `<TEMPO Inizio=… Bpm=… Metro=… Battito=…>` row is a meter (`Metro`), a start
# beat (`Battito`) and a tempo entry at `Inizio`.

# %%
loader = RekordboxLoader.from_file(
    ensure_data("audio") / "moriero_dj_set" / "rekordbox.xml"
)
tracks = {track.name: index for index, track in enumerate(loader.tracks)}
loaded = loader.create_metric_maps()
see_me_coming = loaded[tracks["See Me Coming"]]
see_me_coming.to_dict()

# %% [markdown]
# The map names a seconds timeline and every ID is minted. Its one row says:
# 4/4, the first beat at 0.082 s is beat 3, 160 BPM. Rendered to the track's
# end, it is the track's beat grid, 683 beats:

# %%
oscillator = see_me_coming.readings[0].oscillators[0]
rendered = see_me_coming.resolve().get_addressed_ticks(
    "beat", oscillator=oscillator.id, end=256.0
)
{
    "beats": len(rendered),
    "first": grid_table(rendered[:3]),
    "last": grid_table(rendered[-2:]),
}

# %% [markdown]
# A track with several rows keeps one tempo entry per row. Rekordbox rounds an
# anchor to milliseconds and, when a later row moves its anchor, freezes the
# beats before it, so the beat a row would sound just before the next anchor
# is that anchor, displaced. The loader reads a beat within half a beat of the
# next row's `Inizio` as that anchor, and holds the last beat before it until
# the anchor: an entry at that beat states the rate of the one longer (or
# shorter) beat. *Fkn Raw* has four rows; each later one is 0.376 s after the
# last beat before it, one millisecond more than a beat at 160 BPM:

# %%
loaded[tracks["Fkn Raw"]].to_dict()["tempo_maps"][0]["entries"]

# %% [markdown]
# ## Writing an annotation file
#
# An annotation program reads a beat track as rows of time, measure and beat.
# The rendered grid is those rows; write them with the `csv` module in the
# columns the program expects (TiLiA's beat track here).

# %%
with TemporaryDirectory() as export_dir:
    beat_track = Path(export_dir) / "see_me_coming_beats.csv"
    with beat_track.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["time", "measure", "beat", "is_first_in_measure"])
        for time, address in rendered:
            counts = dict(address.counts)
            writer.writerow(
                [
                    f"{time.value:.3f}",
                    counts["measure"],
                    counts["beat"],
                    counts["beat"] == 1,
                ]
            )
    written = beat_track.read_text(encoding="utf-8").splitlines()
{"rows written": len(written) - 1, "first lines": written[:4]}

# %% [markdown]
# ## A reading that runs on
#
# An oscillator without `until` runs on: the grid has no end of its own, and a
# rendering names the end of its stretch. Asked without one, it says so
# rather than guessing.

# %%
try:
    reading.get_ticks("beat")
except ValueError as error:
    message = str(error)
message

# %% [markdown]
# ## Summary
#
# | Task | Call |
# |---|---|
# | A metric map from its written form | `MetricMap.from_dict(form, unit=…, number_type=…)` |
# | A meter at a glance | `metric_map.meters[name].plot(length)` |
# | The queries on a reading | `metric_map.resolve()` |
# | The beat grid | `reading.get_addressed_ticks("beat", end=…)` |
# | Downbeats | `reading.get_addressed_ticks("measure", layers=("measure",), end=…)` |
# | Address to seconds | `reading.get_coordinate_for(MetricAddress.of({...}, oscillator))` |
# | Seconds to address | `reading.get_address_at(seconds, layers=…)` |
# | Beat label, metric weight | `reading.get_label_at(at)`, `reading.get_weight_at(at)` |
# | A stretch of the reading as text | `reading.plot(length)` |
# | A tempo change | another tempo entry, at a time or an address |
# | A count that restarts | a second oscillator `from` an address on the first |
# | A Rekordbox collection's grids | `RekordboxLoader.create_metric_maps()` |
