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
# # Flow Control and Grids

# %% [markdown]
# ## What you will build
#
# You will build a folded {{< glossary Timeline >}}, describe its played order
# as a {{< glossary FlowMap >}}, and convert positions between the page and the
# performance. You will read the flow control a score loader writes, play it,
# and check the result. You will also build a beat grid from a recording's
# metric map, whose measures and beats can be queried in either direction,
# survive a tempo change, and be exported for annotation software.

# %% [markdown]
# ## Before you start
#
# Complete [Nesting and Timestamps](tut02_nesting_and_timestamps.ipynb),
# [Loading Real Data](tut04_loading_data.ipynb), and
# [Timeline Groups](tut05_timeline_groups.ipynb) first. This notebook follows
# [Alignment Bundles](tut06_alignment_bundles.ipynb) in reading order but does
# not depend on its bundles or claims.

# %%
import csv
import warnings
from fractions import Fraction
from pathlib import Path
from tempfile import TemporaryDirectory

from timetoalign import (
    ContinuousLogicalTimeline,
    MetricAddress,
    MetricMap,
    Ms3Loader,
    NumberType,
    TimeUnit,
)
from timetoalign.testdata import ensure_data
from timetoalign.timelines import FlowMap
from timetoalign.timelines.flow import measure_ranges

score_data = ensure_data("score")

# %% [markdown]
# ## A page is not a performance
#
# A repeat sign or *Da Capo* changes traversal order without changing the page.
# The written timeline is **folded**; the route actually played is **unfolded**.

# %%
written_score = ContinuousLogicalTimeline.from_events(
    [
        {
            "id": "written_end",
            "temporal_type": "instant",
            "event_type": "Boundary",
            "instant": Fraction(12),
        }
    ],
    uid="written_score",
    name="Three written spans",
)
span_bounds = {
    "A": (Fraction(0), Fraction(4)),
    "B": (Fraction(4), Fraction(8)),
    "C": (Fraction(8), Fraction(12)),
}
written_order = list(span_bounds)
played_order = ["A", "A", "C"]
page_and_performance = {
    "written length": written_score.length,
    "written order": written_order,
    "played order": played_order,
}
page_and_performance

# %% [markdown]
# The length is a {{< glossary Coordinate >}} measured in quarters. The page
# contains A, B, and C once each, but the performance repeats A and skips B.

# %% [markdown]
# ## Naming the played spans
#
# A {{< glossary Region >}} gives a stable id to a span of the written score.
# We reuse `create_region` from the nesting tutorial, giving each span its letter
# as its id.

# %%
created_regions = [
    written_score.create_region(start, end, id=span_id)
    for span_id, (start, end) in span_bounds.items()
]
opening_region = created_regions[0]
closing_region = created_regions[2]
named_spans = written_score.list_regions()
region_overview = {
    "opening span": opening_region,
    "region ids": named_spans,
}
region_overview

# %% [markdown]
# Each region keeps its quarter-valued start and end. These ids now let the
# played route refer to legible musical spans rather than unexplained numbers.

# %% [markdown]
# ## Building the map
#
# A {{< glossary FlowMap >}} lists the spans of one timeline in the order they
# are played. `create_flow_map(chunks)` takes them as region ids or Region
# objects, builds the map, attaches it to the timeline, and returns it. A
# FlowMap you build yourself joins a timeline with `add_flow_map`.

# %%
flow_chunks = [played_order[0], opening_region, closing_region]
performance_map = written_score.create_flow_map(flow_chunks, id="performance")
written_score.add_flow_map(FlowMap("written_score", written_order, id="as_written"))
retrieved_map = written_score.get_flow_map("performance")
available_maps = written_score.list_flow_maps()
map_overview = {
    "selected map": retrieved_map,
    "its chunks": retrieved_map.chunks,
    "attached ids": available_maps,
}
map_overview

# %% [markdown]
# The `flow_chunks` argument mixes a region id with Region objects; the map
# holds them all as ids. `get_flow_map` retrieves an attached map by its id and
# `list_flow_maps` enumerates them.

# %% [markdown]
# ## Unfolding one position
#
# `resolve()` reads a FlowMap against its timeline: each span becomes a stretch
# of the page, placed where the one before it ends in the performance. Its
# `unfold(coord)` takes one folded position and returns a list, because
# repeated material can occur at several positions in performance.

# %%
performance = performance_map.resolve(written_score)
repeated_folded = written_score.get_coordinate(Fraction(1))
skipped_folded = written_score.get_coordinate(Fraction(5))
repeated_unfolded = performance.unfold(repeated_folded)
skipped_unfolded = performance.unfold(skipped_folded)
unfold_report = {
    "folded position in A": repeated_folded,
    "played positions": repeated_unfolded,
    "folded position in B": skipped_folded,
    "played positions for skipped B": skipped_unfolded,
}
unfold_report

# %% [markdown]
# The position in A appears once in each rendition, at 1 and 5 quarters. The
# empty list for B is the correct answer, not a failure: that written span is
# absent from this route. The played positions are Coordinates in the written
# timeline's unit, quarters.

# %% [markdown]
# ## Folding back
#
# `fold(coord)` goes in the other direction: many possible performance
# positions collapse to one position on the written page.

# %%
later_unfolded = repeated_unfolded[1]
folded_position = performance.fold(later_unfolded)
fold_report = {
    "later performance position": later_unfolded,
    "position on the page": folded_position,
    "matches the original value": folded_position.value == repeated_folded.value,
}
fold_report

# %% [markdown]
# The second rendition folds back to the original written value. Keep the
# directions distinct: unfolding is one-to-many; folding is many-to-one.

# %% [markdown]
# ## The performance as a timeline of its own
#
# A virtual timeline states that a FlowMap was applied to its timeline. It has
# an id, the written timeline's unit, and the performance's length, and holds
# nothing else: no events and no children. Positions convert through it in
# both directions, given the timeline it comes from.

# %%
performed = written_score.create_virtual_timeline(performance_map, id="performed")
performed_overview = {
    "virtual timeline": performed,
    "played positions": performed.unfold(repeated_folded, written_score),
    "virtual timelines": written_score.list_virtual_timelines(),
}
performed_overview

# %% [markdown]
# The performance is twelve quarters long, as the page is: A twice and C once
# take as long as A, B and C.

# %% [markdown]
# ## Inspecting repeat signs
#
# A score's measure table records its repeat signs. Inspecting those rows first
# makes the flow control a loader writes from them easier to read.

# %%
score_dir = score_data / "beethoven_woo71"
score_loader = Ms3Loader.from_file(
    score_dir / "WoO71.notes.tsv",
    score_dir / "WoO71.measures.tsv",
)
measure_data = score_loader.store.measures
measure_table = measure_data.to_dataframe()
repeat_mask = measure_table["start_repeat"] | measure_table["end_repeat"]
repeat_columns = ["mc", "mn", "start_repeat", "end_repeat", "next"]
repeat_rows = measure_table.loc[
    repeat_mask,
    repeat_columns,
]
repeat_events = repeat_rows.head(6)
repeat_events

# %% [markdown]
# These six rows form three repeat-start and repeat-end pairs. The `next`
# column shows the encoded destinations; each repeat end has both a backward
# destination and the following written measure.

# %% [markdown]
# ## Ids and names of flow-control elements
#
# A loader writes these signs as the timeline's **flow control**: a list of
# elements of five kinds. A jump is where the flow may leave the axis, with one
# destination for every place it may go on at; a jump target is a place a
# destination names (a repeat start, a segno, a coda, a bracket); a break is a
# place the flow does not go on across (a *Fine*, the end of a first bracket);
# a section break ends a section; a barline is a barline the source prints.
#
# Every element of a timeline (a region, a jump, a jump target, a break) has an
# `id` that identifies it, unique across everything you save together in one
# manifest, and may have a name for display. A loader gives ids where the
# source has none: one prefix per kind followed by a random suffix, `jump_…`,
# `jump_target_…`, `break_…`, `section_break_…`, `barline_…`. A short score
# with a *Fine*, a segno and a coda shows them.

# %%
flow_dir = score_data / "flow_control" / "flow_only"
with warnings.catch_warnings(record=True) as flow_only_warnings:
    warnings.simplefilter("always")
    flow_score = Ms3Loader.from_file(
        flow_dir / "out_of_the_flow_experience-flow_only.measures.tsv",
    ).create_timeline(uid="flow_only")
flow_elements = flow_score.flow_control
element_ids = {
    "regions": {region.id: region.name for region in written_score.iter_regions()},
    "breaks": {brk.id: brk.name for brk in flow_elements.breaks},
    "jump targets": {target.id: target.name for target in flow_elements.jump_targets},
    "jump destinations": {
        jump.id: [destination.to for destination in jump.targets]
        for jump in flow_elements.jumps
    },
}
element_ids

# %% [markdown]
# The written score's regions carry the ids you gave and no names; the loader
# names the *Fine*, the segno and the coda as the source names them. A
# destination that goes on at a jump target names that target's id as its
# `to`; a plain repeat and the *Da Capo* name none and go back to the start
# of their section, and a bracket the flow simply goes on into states a
# distance of 0 instead.
#
# Loading the fragment, the loader also warned that some of its measures do
# not add up to their bars. The cell above recorded the warning instead of
# letting it print; its message names each measure and how it does not fit:

# %%
print(flow_only_warnings[0].message)

# %% [markdown]
# ## Computing and checking the route
#
# `get_flow()` plays a timeline's flow control and writes nothing. Its result
# lists the stretches of the score in the order played and converts positions
# like a resolved FlowMap; its `findings` report what looks wrong. Stated in
# measures, the route of WoO 71 is easy to compare with the score.

# %%
with warnings.catch_warnings(record=True) as woo71_warnings:
    warnings.simplefilter("always")
    score_timeline = score_loader.create_timeline(uid="woo71")
route = score_timeline.get_flow()
played_measures = measure_ranges(
    [stretch.source for stretch in route.chunks], score_timeline.measure_map
)
flow_report = {
    "folded measures": len(score_timeline.measure_map),
    "played measures": sum(stretch.n_measures for stretch in played_measures),
    "first stretches": played_measures[:3],
    "findings": [finding.message for finding in route.findings] or "none",
}
flow_report

# %% [markdown]
# The default route visits 505 measures from a 397-measure folded score, in
# right-open ranges of measure counts, and finds nothing to report. The
# loader's one warning, recorded as for the fragment, is about the measures
# themselves: at three places a measure states an offset, or reaches a
# length, that does not fit its bar.

# %%
print(woo71_warnings[0].message)

# %% [markdown]
# The short score above is another matter: its second of three brackets has
# no sign at its end, so its flow stops there and never plays the rest.

# %%
[finding.message for finding in flow_score.get_flow().findings]

# %% [markdown]
# ## Segmenting the folded score
#
# `create_flow_maps_from_flow_control()` writes the stretches flow control
# never divides, its atomic sections, as Regions named by letters, and the
# route as a FlowMap of them. Their starts divide the folded timeline into a
# {{< glossary SegmentLine >}} of adjacent, inspectable sections.

# %%
computed = score_timeline.create_flow_maps_from_flow_control()
section_starts = [section.start for section in computed.sections]
boundary_coordinates = [*section_starts, score_timeline.length]
score_segments = score_timeline.create_segment_line(boundary_coordinates)
segment_report = {
    "first sections": [section.name for section in computed.sections[:4]],
    "first boundaries": boundary_coordinates[:4],
    "boundary count": len(boundary_coordinates),
    "segment count": score_segments.n_children,
    "route FlowMap": computed.flow_maps[0],
}
segment_report

# %% [markdown]
# The boundary coordinates retain their quarter unit. Twenty-seven boundaries
# divide the score into twenty-six adjacent segments, one per atomic section,
# and the SegmentLine keeps those segments as children of one timeline. The
# route's FlowMap lists the sections in the order played.

# %% [markdown]
# ## Beats as a queryable grid
#
# A beat grid answers where beats and measures fall in a recording. It is not
# a timeline and stores no beat: it is a meter, a start beat and a tempo map,
# held in the recording timeline's **metric map**. A meter is a list of
# layers, bottom-up: a pulse (a note value) counted as the beat, and a measure
# grouping three of them. A reading places it on the timeline as an
# oscillator, and a steady tempo map says how fast it runs. `MetricMap.from_dict`
# reads the map as a manifest writes it, given the timeline's unit and number
# type.

# %%
waltz = MetricMap.from_dict(
    {
        "id": "beats",
        "timeline": "recording",
        "meters": {
            "three_four": {
                "layers": [
                    {"pulse": [1, 4], "role": "beat"},
                    {"grouping": 3, "role": "measure"},
                ]
            }
        },
        "readings": [
            {"id": "grid", "oscillators": [{"id": "meter", "meter": "three_four"}]}
        ],
        "tempo_maps": [
            {
                "id": "clock",
                "kind": "steady",
                "entries": [{"at": 0.0, "bpm": 120, "per": [1, 4]}],
            }
        ],
    },
    unit=TimeUnit.seconds,
    number_type=NumberType.float,
)
grid = waltz.resolve()
print(grid.plot(Fraction(3, 2)))

# %% [markdown]
# `resolve()` places the reading and answers the queries on it; `plot` draws
# two measures of it as text: the beat and measure layers (`x` where each
# ticks), the beat labels with `|` where a measure starts, and each beat's
# metric weight. At 120 BPM a beat lasts half a second, so a 3/4 bar lasts one
# and a half. Nothing was stored per beat to say so.

# %% [markdown]
# ## Both directions
#
# A beat is named by an **address**: counts on the layers of an oscillator,
# "measure 3, beat 2". `get_coordinate_for(address)` turns an address into a
# {{< glossary Coordinate >}} in seconds; `get_address_at(seconds)` turns a
# position into its address.

# %%
direction_report = {
    "measure 3, beat 2": grid.get_coordinate_for(
        MetricAddress.of({"measure": 3, "beat": 2}, "meter")
    ),
    "the beat at 6 seconds": grid.get_address_at(6.0).to_dict(),
    "the measure 6.25 seconds lies in": grid.get_address_at(
        6.25, layers=("measure",)
    ).to_dict(),
}
direction_report

# %% [markdown]
# Six seconds is the downbeat of measure 5. 6.25 seconds lies inside that
# measure but on no beat, so it is asked for its measure alone; asked for a
# beat too, the query is refused rather than rounded to a neighbour.

# %% [markdown]
# ## The grid and an export
#
# `get_addressed_ticks()` renders one layer of the reading in a stretch, each
# tick with its address: the beat layer is the beat grid, the measure layer
# its downbeats. An annotation file is that rendering written out.

# %%
beat_grid = grid.get_addressed_ticks("beat", end=12.0)
downbeats = grid.get_addressed_ticks("measure", layers=("measure",), end=12.0)
with TemporaryDirectory() as temporary_dir:
    export_path = Path(temporary_dir) / "beats.csv"
    with export_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["TIME", "LABEL"])
        for time, address in beat_grid:
            counts = dict(address.counts)
            writer.writerow([time.value, f"M{counts['measure']}B{counts['beat']}"])
    first_export_lines = export_path.read_text(encoding="utf-8").splitlines()[:4]
table_report = {
    "first beats": [(time.value, address.to_dict()) for time, address in beat_grid[:3]],
    "beats": len(beat_grid),
    "downbeats": len(downbeats),
    "first CSV lines": first_export_lines,
}
table_report

# %% [markdown]
# Twelve seconds hold 24 beats and eight measures. The exported first column
# is measured in seconds, matching the annotation file's own convention. The
# temporary export is genuinely written and read back; it leaves no tutorial
# artefact behind.

# %% [markdown]
# ## When the tempo changes
#
# A recording that changes tempo has a tempo map with several entries, each
# holding from where it is placed: at a time on the recording, or at an
# address. Here the waltz runs at 180 BPM from measure 5 on.

# %%
written = waltz.to_dict()
written["tempo_maps"][0]["entries"].append(
    {"at": {"meter": {"measure": 5}}, "bpm": 180, "per": [1, 4]}
)
changing = MetricMap.from_dict(
    written, unit=TimeUnit.seconds, number_type=NumberType.float
).resolve()
change_report = {
    f"measure {measure}": changing.get_coordinate_for(
        MetricAddress.of({"measure": measure}, "meter")
    )
    for measure in (3, 4, 5, 6, 7)
}
change_report

# %% [markdown]
# Bars last one and a half seconds up to measure 5 and one second after it:
# the beats are the same, counted the same; only the clock that places them
# changed.

# %% [markdown]
# ## What you learned
#
# - You can distinguish a folded page from its unfolded performance order.
# - You can name written spans with regions.
# - You can build, attach, retrieve, and list flow maps.
# - You can unfold one written position to zero, one, or several played positions.
# - You can fold a played position back to one place on the page.
# - You can state a performance as a virtual timeline and convert positions through it.
# - You can inspect the repeat signs of a score and the flow control a loader writes from them.
# - You can compute a score's route and read what playing it found.
# - You can write a score's atomic sections and create a segment line from them.
# - You can state a beat grid as a meter, a reading and a steady tempo map.
# - You can turn a measure and beat into an instant, and an instant back into its address.
# - You can render the beats and downbeats of a stretch and export a real annotation CSV.
# - You can give a grid a tempo change with a second tempo entry.

# %% [markdown]
# ## Next
#
# Continue with [The Data Model](tut08_data_model.ipynb).
#
# ## Go deeper
#
# - [Flow control](../howto/how01_flow_control.ipynb)
# - [Beat grids](../howto/how01_beat_grids.ipynb)
# - [Meter and hypermeter with metric maps](../howto/how01_metric_maps.ipynb)
