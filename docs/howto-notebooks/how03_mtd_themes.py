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
# # How to Load Musical Themes Aligned to Recordings (MTD)
#
# The Musical Theme Dataset (MTD; Zalkow, Balke, Arifi-Müller and Müller,
# TISMIR 2020, [doi:10.5334/tismir.68](https://doi.org/10.5334/tismir.68))
# takes 2,067 themes from Barlow and Morgenstern's *A Dictionary of Musical
# Themes*. Each theme is sixteen files: its metadata, an excerpt of a
# commercial recording of its movement, an alignment of the excerpt with an
# encoding of the theme, and four encodings of the theme as MIDI files, note
# lists, PDFs, a Sibelius file and a MusicXML file. This guide reads one
# movement with `MtdLoader`:
#
# 1. the CD track, a seconds timeline holding each theme's excerpt as a
#    child;
# 2. per theme, one timeline per file but the note lists, each naming its
#    file and what it was made from;
# 3. per theme, the notes of each note list (CSV) on the timeline of the
#    file it describes;
# 4. per theme, four {{< glossary TimelineGroup >}}s, one per encoding;
# 5. MTD's alignment as {{< glossary Projection >}}s of the notes on the
#    excerpt or on the CD track (the notes of rows outside the excerpt, and
#    the last note where its end lies past the excerpt), with a
#    {{< glossary MatchClaim >}} from each note to its Projection;
# 6. per theme, MatchClaims between its MIDI files joining the notes that
#    encode the same note of the theme;
#
# and writes the {{< glossary AlignmentBundle >}} as a TimeToShare manifest.

# %% [markdown]
# ## Setup
#
# Install the library with `pip install timetoalign`. The example data is a
# sample of four themes in the layout of the MTD archive, `MTD_sample.zip`,
# fetched by the test-data helper; the full `MTD_1.0.0.zip` is read the same
# way, in place, without extracting it. The files that MTD's licence does not
# cover (the excerpts, the EDM encodings, the MusicXML files) are stand-ins
# shaped like MTD's own; an excerpt is silence as long as MTD's.
#
# Five helpers show what the loader made: `files` one row per timeline of a
# theme, `listed` one row per note a timeline holds from a note list,
# `members` one row per member of a theme's groups, `projections` one row
# per Projection on an excerpt or a track, and `claims` one row per
# MatchClaim from a timeline.

# %%
import tempfile
from pathlib import Path

import pandas as pd
import pyarrow.parquet as pq
from timetoshare import loads, validate

from timetoalign import AlignmentBundle, MatchClaim, MtdLoader
from timetoalign.loader.alignment.mtd import MTD_ARCHIVE_URL
from timetoalign.testdata import ensure_data

ARCHIVE = ensure_data("mtd") / "MTD_sample.zip"


def label(timeline, theme):
    """A timeline's name without its theme: ``SCORE MIDI``, the excerpt ``excerpt``."""
    if timeline.name == f"Theme {theme}":
        return "excerpt"
    return timeline.name.removeprefix(f"{theme}, ")


def theme_timelines(bundle, theme):
    """The excerpt and the file timelines of *theme*, as the bundle holds them."""
    timelines = [bundle.get_timeline(uid) for uid in bundle.timeline_ids]
    children = {uid for timeline in timelines for uid in timeline.list_children()}
    excerpt = next(t for t in timelines if t.name == f"Theme {theme}")
    roots = [
        t for t in timelines if t.id not in children and t.name.startswith(f"{theme}, ")
    ]
    return [excerpt, *roots]


def files(bundle, theme):
    """One row per timeline of *theme*: its axis, length, file and source."""
    timelines = theme_timelines(bundle, theme)
    labels = {f"#{t.id}": label(t, theme) for t in timelines}
    rows = []
    for timeline in timelines:
        statements = timeline.statements
        (item,) = statements["lrmoo:R7i_is_exemplified_by"]
        sources = statements.get("dcterms:source", [])
        rows.append(
            {
                "timeline": label(timeline, theme),
                "unit": timeline.unit.value,
                "length": (
                    "unknown" if timeline.length is None else str(timeline.length)
                ),
                "events": len(timeline.get_events()),
                "file": item["label"],
                "derived from": ", ".join(labels[s["id"]] for s in sources),
                "children": ", ".join(
                    label(timeline.get_child(uid), theme)
                    for uid in timeline.list_children()
                ),
            }
        )
    return pd.DataFrame(rows)


def listed(timeline):
    """One row per note *timeline* itself holds from a CSV note list: its start,
    duration and MIDI pitch, its row and file."""
    registry = timeline.registry
    sources = {
        parse.id: parse.source.rpartition("!/")[2]
        for parse in registry.parses
        if "_CSV/" in parse.source
    }
    located = {
        row["id"]: row
        for row in registry.table.select(["id", "locator", "parse_id"]).to_pylist()
        if row["parse_id"] in sources
    }
    events = timeline.get_events(include_children=False).table.to_pylist()
    return pd.DataFrame(
        {
            "start": event["start"]["value"],
            "duration": event["duration"]["value"],
            "MIDI pitch": event["midi_pitch"],
            "locator": ", ".join(
                f"{step['name']}={step['value']}"
                for step in located[event["id"]]["locator"]
            ),
            "parse of": sources[located[event["id"]]["parse_id"]],
        }
        for event in events
        if event["id"] in located
    )


def members(bundle, theme):
    """One row per member of *theme*'s groups: the group, the member, its length."""
    rows = []
    for group_id in bundle.group_ids:
        group = bundle.get_group(group_id)
        if not group.name.startswith(f"{theme}, "):
            continue
        for uid in group.timeline_ids:
            member = group.get_timeline(uid)
            rows.append(
                {
                    "group": group.name.removeprefix(f"{theme}, "),
                    "member": label(member, theme),
                    "length": (
                        "unknown" if member.length is None else str(member.length)
                    ),
                }
            )
    return pd.DataFrame(rows)


def projections(timeline):
    """One row per Projection on *timeline* itself (an excerpt or a track, not its
    children): its second and end, its note, its row and file."""
    registry = timeline.registry
    sources = {parse.id: parse.source.rpartition("!/")[2] for parse in registry.parses}
    located = {
        row["id"]: row
        for row in registry.table.select(["id", "locator", "parse_id"]).to_pylist()
    }
    events = timeline.get_events(include_children=False, event_type="Projection")
    return pd.DataFrame(
        {
            "Projection": event["id"],
            "seconds": event["start"]["value"],
            "end": event["end"] and event["end"]["value"],
            "projection of": event["projection_of"]["event_id"],
            "locator": ", ".join(
                f"{step['name']}={step['value']}"
                for step in located[event["id"]]["locator"]
            ),
            "parse of": sources[located[event["id"]]["parse_id"]],
        }
        for event in events.table.to_pylist()
    )


def claims(field, timeline, bundle):
    """One row per MatchClaim with a node on *timeline*: the note, its Projection."""
    events = timeline.get_events().table
    pitches = dict(
        zip(events.column("id").to_pylist(), events.column("midi_pitch").to_pylist())
    )
    rows = []
    for claim in field:
        if timeline.id not in claim.timelines:
            continue
        (note,) = claim.nodes_on(timeline.id)
        (projected,) = (node for node in claim.nodes if node.timeline_id != timeline.id)
        rows.append(
            {
                "onset (ticks)": note.start.value,
                "MIDI pitch": pitches[note.event_id],
                "Projection": projected.event_id,
                "on": bundle.get_timeline(projected.timeline_id).name,
                "seconds": projected.start.value,
                "claim type": claim.claim_type.value,
            }
        )
    return pd.DataFrame(rows)


# %% [markdown]
# ## Load one movement
#
# A movement is named as MTD names it, `<ComposerID>_<WorkID>`; the first
# movement of Beethoven's Piano Sonata Op. 2 No. 1 is
# `Beethoven_Op002No1-01`. The loader reads every theme's metadata to find
# the movement's themes, then only their files. Themes can also be named by
# their MTD IDs, `themes=["MTD0807"]`; without either, every theme is read.

# %%
loader = MtdLoader.from_file(ARCHIVE, movements=["Beethoven_Op002No1-01"])
loader

# %% [markdown]
# Two themes of the movement lie in one CD track of Alfred Brendel's
# recording. A track is named as MTD names it: the MusicBrainz release, the
# disc and the track.

# %%
loader.themes, loader.tracks

# %% [markdown]
# ## The CD track and its excerpts
#
# `create_bundle()` assembles the bundle. Its first timeline is the CD
# track, named after its movement, its performer, the disc and the track.
# MTD does not state how long the track is, so its length is unknown,
# `None`.

# %%
bundle = loader.create_bundle()
track = bundle.get_timeline(bundle.timeline_ids[0])
track.name, track.length

# %% [markdown]
# Each theme's excerpt is a child of the track, placed at the theme's
# `StartTime` and as long as `EndTime − StartTime`, both read as the
# decimals MTD writes.

# %%
excerpts = [track.get_child(uid) for uid in track.list_children()]
pd.DataFrame(
    {
        "excerpt": [excerpt.name for excerpt in excerpts],
        "offset (seconds)": [track.get_child_offset(e.id).value for e in excerpts],
        "length (seconds)": [excerpt.length.value for excerpt in excerpts],
    }
)

# %% [markdown]
# The track states what MTD says of the recording: that it records the
# movement, its release on MusicBrainz, the collection, disc and track as
# MTD names them, the performer, and that the recording is in copyright and
# identified here, not shared.

# %%
track.statements

# %% [markdown]
# ## The files of one theme
#
# The first theme, B689 in Barlow and Morgenstern, is ten timelines: the
# excerpt and one per file of its four encodings but the note lists, whose
# notes lie on the timelines of the files they describe (next section). A
# MIDI file is the
# ticks timeline the MIDI loader builds of it, on the file's own axis,
# with what the file states of that axis: a C-Map to quarters (480 ticks
# per quarter here), a C-Map to seconds from its tempo map, and a measure
# map of its bars; the MusicXML file and the Sibelius file are
# quarters timelines, the excerpt a seconds timeline, a PDF a points
# timeline. Each
# names its file in the archive (`lrmoo:R7i_is_exemplified_by`) and, where
# MTD's paper states that the file was made from another, that file's
# timeline (`dcterms:source`): the SCORE exports derive from the Sibelius
# file, EDM-corr's MIDI file from EDM-orig's, each EDM encoding's PDF from
# its MIDI file, and EDM-alig's MIDI file from EDM-corr's.
#
# A timeline is as long as its file states: a MIDI file its end of track
# (its timeline is locked at that length), the MusicXML file the end of its
# last bar, the excerpt its seconds. A PDF and the Sibelius file state no
# end: their length is unknown (`length` is `None`). The MIDI files'
# timelines hold their notes and those of the note list describing them;
# the excerpt holds EDM-alig's listed notes and the Projections of
# EDM-corr's notes, which the alignment places on it, and the track those
# it places outside the excerpt (see below).

# %%
theme = excerpts[0].name.removeprefix("Theme ")
files(bundle, theme)

# %% [markdown]
# The theme's identifiers and its movement are stated on the two timelines
# nothing is derived from, EDM-orig's MIDI file and the Sibelius file.

# %%
edm_orig = next(
    t for t in theme_timelines(bundle, theme) if label(t, theme) == "EDM-orig MIDI"
)
edm_orig.statements

# %% [markdown]
# ## The note lists as notes
#
# Each encoding but the Sibelius file comes with a note list, a CSV file of
# `Start;Duration;Pitch` rows in seconds and MIDI pitches. Its rows are
# notes of the file it describes, so the loader reads them onto that
# file's timeline, with the CSV as their parse and the row as their
# locator: EDM-orig's, EDM-corr's and SCORE's onto their MIDI file's ticks,
# each second converted by the file's ticks → seconds C-Map; EDM-alig's
# onto the excerpt, in its seconds. On the ticks they are the MIDI file's
# own notes again: MTD wrote these lists from the files' ticks, so every
# second lands on a whole tick.

# %%
listed(edm_orig)

# %% [markdown]
# Read back through the C-Map, a listed note's tick is the second its row
# writes: the eighth row starts at `3.3333333333333335` seconds.

# %%
edm_orig.get_conversion_map("seconds")(3200)

# %% [markdown]
# EDM-alig's list lies on the excerpt as written. A note whose end lies
# past the excerpt, here the last, lies on the track instead, at the
# excerpt's offset plus its second, as the alignment's Projections do: the
# excerpt keeps its length.

# %%
listed(excerpts[0])

# %%
listed(track)

# %% [markdown]
# The timeline holding a list's notes names the list (`dcterms:hasPart`)
# and, on the list's item, what MTD's paper says it was made from: here
# EDM-orig's MIDI file itself.

# %%
edm_orig.statements["dcterms:hasPart"]

# %% [markdown]
# ## Four groups, one per encoding
#
# Each encoding of the theme is a group: EDM-orig, EDM-corr and SCORE of
# their files, EDM-alig of its MIDI file and the excerpt, to which
# EDM-alig is aligned (its quarter notes are the excerpt's seconds). The
# members of a group share its start and end. Two pairs of members state
# different lengths: EDM-alig's MIDI file ends at tick 1369, 25 ticks past
# the 1344 ticks (2.8 quarters) of the excerpt's 2.8 seconds, since the
# aligned notes run past the excerpt's cut; the MusicXML file's last bar
# ends at 9 quarters, past the SCORE MIDI file's end of track at tick 3840,
# 8 quarters. Nothing is stretched to fit: the
# longer member takes part through a child of it, starting at 0 and as long
# as the shorter one, named after the span it covers (the children of the
# table above).

# %%
members(bundle, theme)

# %% [markdown]
# The EDM-orig, EDM-corr and SCORE groups each hold a member of unknown
# length (a PDF or the Sibelius file), so they convert no position until
# those lengths are known. The EDM-alig group holds the excerpt and the
# child of EDM-alig's MIDI file, both of known length, and converts: 1.4
# seconds of the excerpt are tick 672 of the MIDI file's child.

# %%
alig = next(
    bundle.get_group(uid)
    for uid in bundle.group_ids
    if bundle.get_group(uid).name == f"{theme}, EDM-alig"
)
alig.get_timestamp_at(1.4, excerpts[0].id)

# %% [markdown]
# ## The recording's transposition
#
# The notes keep their encoding's pitches. META's `MidiTransposition`, the
# semitones by which the recording sounds transposed against the encodings,
# is a comment on the excerpt: 0 for this theme. The finale of the Fifth
# Symphony, read by its MTD ID, states 5.

# %%
excerpts[0].statements["rdfs:comment"]

# %%
fifth = MtdLoader.from_file(ARCHIVE, themes=["MTD1080"]).create_bundle()
fifth_track = fifth.get_timeline(fifth.timeline_ids[0])
fifth_track.get_child(fifth_track.list_children()[0]).statements["rdfs:comment"]

# %% [markdown]
# ## MTD's alignment as Projections and MatchClaims
#
# The alignment file has rows of quarters in EDM-corr's MIDI file and
# seconds in the excerpt. Every row but the last is an onset: for each note
# at that onset of the EDM-corr MIDI timeline, the loader places a
# {{< glossary Projection >}} on the excerpt at the row's second, an event
# standing for the note on a timeline that does not hold it. Its
# `projection_of` names the note. The last row is the end of the last
# note; where it lies past the excerpt's end, as here, the last note's
# Projection lies on the track (below). The registry also records where each
# Projection was read: the parse of the alignment file and, as its locator,
# the data row (`row=0` is the first row after the header).

# %%
projections(excerpts[0])

# %% [markdown]
# Each note and its Projection are joined by a synchronous MatchClaim: its
# first node is on the note, its second names the note's Projection, on the
# excerpt or the track. The file writes the onset with five decimals (`6.66667`); the
# claim holds the onset of the note it meets on the MIDI file's own axis,
# tick 3200. The loader hands the claims over as one field.

# %%
field = loader.get_field(MatchClaim)
edm_corr = next(
    t for t in theme_timelines(bundle, theme) if label(t, theme) == "EDM-corr MIDI"
)
claims(field, edm_corr, bundle)

# %% [markdown]
# The timeline's C-Map reads tick 3200 as exactly `20/3` quarters, the
# onset the alignment file writes as `6.66667`. Its tempo map, a second per
# quarter in this file, reads it as `20/3` seconds, shown as the float the
# seconds axis holds.

# %%
edm_corr.get_timestamp_at(3200)

# %% [markdown]
# The excerpt keeps the length META states, and the alignment file is read
# as it is. A row whose second lies outside the excerpt places its notes'
# Projections on the CD track instead, at `StartTime` plus the row's second,
# the same second of the recording. The last row, the end of the last note,
# lies 0.05 seconds past the excerpt's end in all but one theme of MTD
# 1.0.0, so the last note's Projection lies on the track: from `StartTime`
# plus its onset's second to `StartTime` plus the last row's second, the
# one end MTD states. The loader lists the rows whose second lies outside
# the excerpt in `rows_outside_excerpt`, with the quarters and seconds the
# row writes, as exact values of its decimals, and the row counted as a
# locator counts it: here the last rows, not the rows of the last notes'
# onsets, which lie within the excerpt.

# %%
pd.DataFrame(loader.rows_outside_excerpt)

# %% [markdown]
# On the track, the last notes of both themes: B689's from 2.55321 seconds
# (0.2 + 2.35321), ending at 3.05 (0.2 + 2.85), B690's from 88.9931
# seconds. A row lying before the start of the track as well would have
# neither a Projection nor a MatchClaim, and would be listed in
# `rows_outside_track`; this movement has none.

# %%
projections(track)

# %% [markdown]
# The bundle holds these claims (`bundle.match_claim_table`), and those of
# the next section, beside its groups, whose members of unknown length leave its matchstamps without an
# answer. A bundle of the timelines and the claims without the groups
# answers one: from the triplet's onset, the excerpt's second and, through
# the excerpt's offset, the track's.

# %%
plain = AlignmentBundle(name="timelines and claims")
for timeline in loader.create_timelines():
    plain.add_timeline(timeline)
plain.add_match_claim_field(field)
plain.get_matchstamp_at(3200, edm_corr.id)

# %% [markdown]
# ## Claims between a theme's encodings
#
# Three MIDI files of a theme encode the same notes: EDM-corr is corrected
# from EDM-orig, and EDM-alig is EDM-corr's notes with the timing of the
# recording. `create_encoding_claims()` joins the notes that are the same
# note of the theme in two of them, each at its onset in ticks on its own
# MIDI timeline: EDM-orig and EDM-corr by equal onset, MIDI pitch and
# duration (or one to one where EDM-corr is EDM-orig moved by whole
# octaves), EDM-corr and EDM-alig by equal MIDI pitch. The loader makes no
# claims between EDM-corr and SCORE, an independent encoding: a theme
# matcher locates one in the other, and MTD's own build states those
# claims. A note without a partner gets no claim. `encoding_pairings`
# counts, per theme and pair of files, the claims and the notes of each
# file left without a partner; in this sample every note has its partner.

# %%
pd.DataFrame(loader.encoding_pairings)

# %% [markdown]
# Each theme and pair of files is one field of claims, whose provenance
# note says how the notes were paired. `create_bundle()` adds them to the
# bundle beside the alignment's claims.

# %%
encoding_fields = loader.create_encoding_claims()
encoding_fields[1].to_claims()[0].provenance.note

# %%
len(field), sum(len(f) for f in encoding_fields), len(bundle.match_claim_table)

# %% [markdown]
# ## Track lengths from elsewhere
#
# A track length known from elsewhere, MusicBrainz for instance, is given to
# `create_bundle` by the track's key (431 seconds here, for illustration).

# %%
(key,) = loader.tracks
loader.create_bundle(track_lengths={key: 431.0}).get_timeline(track.id).length

# %% [markdown]
# ## Write the manifest
#
# `to_file()` writes the manifest and, in the folder `tables/` beside it,
# the MatchClaim table (`tables/MatchClaim.parquet`), the registry
# (`tables/registry.parquet`) and the Parse table (`tables/parses.parquet`);
# the manifest names the first two among its resources, and the registry
# locates the Parse table. With `events=False` the notes are not written, but the
# Projections are, since the claims name them: the registry holds each
# with the note it stands for and its locator, the Parse table the parses
# of the alignment files. `published=` maps the archive read to the URL it
# is published at, so the Parse table names the archive's members by that
# public URL instead of by a path on this machine.

# %%
package = Path(tempfile.mkdtemp()) / "beethoven_op002no1-01"
package.mkdir()
manifest = bundle.to_file(
    package / "beethoven_op002no1-01.tts.yaml",
    events=False,
    published={ARCHIVE: MTD_ARCHIVE_URL},
)
sorted(
    path.relative_to(package).as_posix()
    for path in package.rglob("*")
    if path.is_file()
)

# %%
(registry_url,) = [r.url for r in bundle.resources if r.type == "Registry"]
registry = pq.read_table(package / registry_url, columns=["kind", "location"])
(parse_url,) = {
    row["location"] for row in registry.to_pylist() if row["kind"] == "Parse"
}
pq.read_table(package / parse_url).column("source").to_pylist()

# %% [markdown]
# `to_file()` validates the manifest before writing it; TimeToShare's
# `validate` repeats the check on the file and raises at the first
# violation. `from_file()` reads the manifest and its table back: the
# timelines (children included), the groups and the claims.

# %%
validate(loads(manifest.read_text(encoding="utf-8")))
read = AlignmentBundle.from_file(manifest)
len(read.timeline_ids), len(read.group_ids), len(read.match_claim_table)
