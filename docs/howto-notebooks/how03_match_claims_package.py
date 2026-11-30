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
# # How to Keep MatchClaims, Projections and Beliefs in a Package
#
# A TimeToShare manifest holds the structure of its timelines. The
# MatchClaims that relate them are data and live beside it, by default in
# the folder `tables/`, in the **MatchClaim table**
# (`tables/MatchClaim.parquet`). The events that stand in for an event a
# timeline does not hold, Projections, are events like any other: each has
# a row in the **registry** (`tables/registry.parquet`), which holds every
# event's ID, timeline and position, and for a Projection the event it
# stands for (`projection_of`), all of a Projection there is; the **Parse
# table** (`tables/parses.parquet`) records the parse that made them. The
# manifest names the registry and the MatchClaim table in its `resources`;
# the manifest and the files beside it make a **package**. (Several
# manifests sharing their tables in a `Package` keep each table as a folder
# of Parquet parts instead of one file:
# see [How to Write the Registry and Share Tables in a Package](how03_registry_and_packages.ipynb).)
#
# This guide states MatchClaims between the events of a score and a
# recording, gives a node without an event a Projection, records who
# believes which claim and filters by those beliefs, writes the bundle as a
# package with `to_file()` and reads it back with `from_file()`, shows
# why a package's claims can be added to but never removed, and ends with
# a claim of three nodes.

# %% [markdown]
# ## Setup
#
# Install the library with `pip install timetoalign`. Two people take part:
# an editor, who states claims and believes what they state, and an
# automatic aligner, which states how it made its claims and believes
# nothing. Every date is a fixed string. The helper `claim_rows` shows
# claims one per row with the editor's belief, `node_rows` shows a
# MatchClaim table one row per node, `files` lists a directory, and `show`
# prints part of a manifest as the file holds it.

# %%
import tempfile
from fractions import Fraction
from pathlib import Path

import pandas as pd
import pyarrow.parquet as pq
from timetoshare import dumps, loads

from timetoalign import (
    CHUNK,
    AlignmentBundle,
    ContinuousLogicalTimeline,
    ContinuousPhysicalTimeline,
    Coordinate,
    EventReference,
    MatchClaim,
    MatchClaimField,
    Projection,
    Provenance,
)

FILES = Path(tempfile.mkdtemp())
EDITOR = "https://example.org/people/editor"
ALIGNER = "https://example.org/tools/onset-aligner"
DAY = "2026-11-21"


def claim_rows(claims):
    """One row per claim: its id, its nodes, its kind, the editor's belief."""

    def editor_belief(claim):
        beliefs = claim.provenance.beliefs if claim.provenance else ()
        return next((b.belief for b in beliefs if b.actor == EDITOR), None)

    return pd.DataFrame(
        [
            {
                "id": claim.id,
                "nodes": " · ".join(
                    f"{node.timeline_id}: {node.event_id}" for node in claim.nodes
                ),
                "claim_type": claim.claim_type.value,
                "editor believes": editor_belief(claim),
            }
            for claim in claims
        ]
    )


def node_rows(table):
    """One row per node of a MatchClaim table: the claim, the node's timeline,
    event ID and start, each number of the start written once."""
    return pd.DataFrame(
        [
            {
                "claim": row["id"],
                "timeline_id": node["timeline_id"],
                "event_id": node["event_id"],
                **{
                    f"start {member}": node["start"][member]
                    for member in ("numerator", "denominator", "value", "unit")
                },
            }
            for row in table.select(["id", "nodes"]).to_pylist()
            for node in row["nodes"]
        ]
    )


def files(directory):
    """The paths of the files under a directory, relative to it, sorted."""
    return sorted(
        path.relative_to(directory).as_posix()
        for path in directory.rglob("*")
        if path.is_file()
    )


def table_file(manifest_path, kind):
    """Where the table of a kind lies, as the manifest's resources name it."""
    resources = loads(manifest_path.read_text(encoding="utf-8"))["resources"]
    (url,) = [resource["url"] for resource in resources if resource["type"] == kind]
    return manifest_path.parent / url


def show(manifest_path, key):
    """Print one key of a manifest file as canonical YAML."""
    print(dumps({key: loads(manifest_path.read_text(encoding="utf-8"))[key]}), end="")


# %% [markdown]
# ## Two timelines with events
#
# A score of eight quarters with four notes, and a recording of six seconds
# in which an onset detector found three onsets. The fourth note, held at
# the end, was played too softly for the detector.

# %%
score = ContinuousLogicalTimeline(length=Fraction(8), uid="score", name="Score")
notes = {"n1": (0, 1), "n2": (1, 1), "n3": (2, 2), "n4": (4, 4)}
score.add_events(
    [
        {
            "id": note,
            "event_type": "ScoreNote",
            "start": Fraction(start),
            "duration": Fraction(length),
        }
        for note, (start, length) in notes.items()
    ]
)
recording = ContinuousPhysicalTimeline(length=6.0, uid="recording", name="Recording")
recording.add_events(
    [
        {"id": "o1", "event_type": "Onset", "instant": 0.25},
        {"id": "o2", "event_type": "Onset", "instant": 1.0},
        {"id": "o3", "event_type": "Onset", "instant": 1.75},
    ]
)

bundle = AlignmentBundle(name="Song")
bundle.add_timeline(score, as_group="score")
bundle.add_timeline(recording, as_group="recording")

# %% [markdown]
# ## MatchClaims between events
#
# A MatchClaim relates two or more **nodes**, each an event or a position
# on one timeline. Give `create_match_claims()` one tuple per claim of two
# nodes, `(event, timeline ID, event, timeline ID)`, each event by its id.
# Its `provenance` records
# how the claims were made, by whom and when. `actor=` names the person
# stating them: a person who states a claim believes it, so the editor's
# belief `"true"` is recorded in the provenance, dated `date=`. Every claim
# is minted its id when it is made, `claim_…`, which never changes.

# %%
stated = Provenance(stated_by=(EDITOR,), method="manual", date=DAY)
event_claims = bundle.create_match_claims(
    [
        ("n1", score.id, "o1", recording.id),
        ("n2", score.id, "o2", recording.id),
        ("n3", score.id, "o3", recording.id),
    ],
    provenance=stated,
    actor=EDITOR,
    date=DAY,
)
claim_rows(event_claims)

# %% [markdown]
# Each node takes its coordinate from its event, on its own timeline's
# axis: quarters on the score, seconds on the recording.

# %%
event_claims[2]

# %% [markdown]
# ## A node without an event: a Projection
#
# The recording holds no event for `n4`, but the editor hears it begin at
# 3.5 seconds. Give that node as a position, a dict with `start` (and `end`
# for a span). A **Projection** is added to the recording there: an event
# that stands on the recording for `n4`, which its `projection_of` names.
# The claim then relates two events like any other, and its recording node
# names the Projection.

# %%
projected = bundle.create_match_claims(
    [("n4", score.id, {"start": 3.5}, recording.id)],
    provenance=stated,
    actor=EDITOR,
    date=DAY,
)[0]
recording.get_event(projected.nodes_on(recording.id)[0].event_id)

# %% [markdown]
# The timeline keeps one Projection per event it stands for and position.
# Stating the same pair again makes a second claim with its own id, and it
# reuses the Projection rather than adding another.

# %%
again = bundle.create_match_claims(
    [("n4", score.id, {"start": 3.5}, recording.id)],
    provenance=stated,
    actor=EDITOR,
    date=DAY,
)[0]
{"claim": again.id, "its recording event": again.nodes_on(recording.id)[0].event_id}

# %% [markdown]
# `Timeline.add_projections()` is the same operation, for adding
# Projections yourself: a `Projection` holds its position (a `Coordinate`,
# converted onto the timeline's axis like any event's) and, in
# `projection_of`, an `EventReference` to the event it stands for. It
# returns the id of the Projection standing for each one, here the one
# already held.

# %%
recording.add_projections(
    Projection(
        start=Coordinate(3.5, "seconds"),
        projection_of=EventReference(timeline_id=score.id, event_id="n4"),
    )
)

# %% [markdown]
# ## Who believes a claim
#
# The aligner proposes two claims. Software records how it made a claim and
# believes nothing, so the aligner gives a `provenance` and no `actor`. One
# claim matches the third note to the second onset. The other places
# quarter 6, where the score has no event, at 5 seconds, where the recording
# has none: both nodes are positions, so neither gets a Projection. Each
# node names the sentinel CHUNK in place of an event and holds its
# position.

# %%
proposed = Provenance(service=ALIGNER, method="inferred", date=DAY)
rejected, doubted = bundle.create_match_claims(
    [
        ("n3", score.id, "o2", recording.id),
        ({"start": Fraction(6)}, score.id, {"start": 5.0}, recording.id),
    ],
    provenance=proposed,
)
claim_rows([rejected, doubted])

# %% [markdown]
# The editor reviews the proposals later. `add_match_claim_belief()`
# records a belief in a claim the bundle holds, named by its id: the editor
# believes the first `"false"` and finds the second `"unlikely"`. A belief
# replaces the actor's earlier one in that claim and leaves every other
# actor's belief as it is. It changes only the claim's provenance and never
# removes the claim.

# %%
bundle.add_match_claim_belief(rejected.id, actor=EDITOR, belief="false", date=DAY)
bundle.add_match_claim_belief(doubted.id, actor=EDITOR, belief="unlikely", date=DAY)
claim_rows(bundle.get_match_claims())

# %% [markdown]
# Every reader of claims takes the belief filter: `believer=` names an
# actor, and `beliefs=` lists the states kept for that actor: `"true"`,
# `"undecided"` (the actor holds no belief on the claim), `"unlikely"` and
# `"false"`. The default keeps every state but `"false"`, so `"unlikely"`
# passes. Without a `believer=` nothing is filtered.

# %%
{
    "every claim": len(bundle.get_match_claims()),
    "not believed false by the editor": len(bundle.get_match_claims(believer=EDITOR)),
    "believed true by the editor": len(
        bundle.get_match_claims(believer=EDITOR, beliefs=["true"])
    ),
    "undecided for the editor": len(
        bundle.get_match_claims(believer=EDITOR, beliefs=["undecided"])
    ),
}

# %% [markdown]
# MatchStamps read the same filter, and so do the bundle's coordinate
# getters (`get_coordinate_at` and the rest of its row). At quarter 6, the
# doubted claim reaches the recording under the default filter; with
# `beliefs=["true"]` the stamp holds the score alone.

# %%
[
    bundle.get_matchstamp_at(Fraction(6), score.id, believer=EDITOR),
    bundle.get_matchstamp_at(Fraction(6), score.id, believer=EDITOR, beliefs=["true"]),
]

# %% [markdown]
# ## Write the package
#
# `to_file()` writes the MatchClaim table, the registry and the Parse
# table in the folder `tables/` beside the manifest, then the manifest
# naming the registry and the MatchClaim table. A manifest names no event: the claims name the score's
# notes and the recording's onsets by their ids, and by default those
# events stay with the sources they came from, here the score and the
# onset list. The package holds the events it made itself, the
# Projections. To keep the notes and onsets in the package as well,
# `to_file(events=True)` writes them into the registry, and the content of
# each event type whose events hold more than their ID and position into a
# pre-parsed table, never into the manifest itself:
# see [How to Write the Registry and Share Tables in a Package](how03_registry_and_packages.ipynb).

# %%
package = FILES / "song"
package.mkdir()
manifest_path = bundle.to_file(package / "song.yaml")
files(package)

# %% [markdown]
# The manifest's `resources` names the registry and the MatchClaim table:
# each its `id`, its `type` (what its rows are: `Registry` or
# `MatchClaim`), the `timelines` it holds rows for, its `url` relative to
# the manifest, and its media type, size in bytes and SHA-256 digest. The
# guide reads each table where the manifest names it (`table_file` in the
# setup).

# %%
show(manifest_path, "resources")

# %% [markdown]
# ## What the tables hold
#
# The MatchClaim table has one row per claim and one column per property of
# a MatchClaim: its id, its `nodes`, its provenance with the beliefs, and
# more. The `nodes` column holds a list per claim, one entry per node: its
# timeline, its event ID, its name, its `start` and `end` in the package
# form, and the parse it was read from. An event ID is never empty: a node
# without an event holds a sentinel, `NOMATCH_SENTINEL` for a timeline that
# holds nothing for a NOMATCH claim's other nodes and `CHUNK_SENTINEL` for
# a position, as on both nodes of the doubted claim. The claims' nodes,
# with their starts:

# %%
node_rows(pq.read_table(table_file(manifest_path, "MatchClaim")))

# %% [markdown]
# A Projection's registry row holds its id, its timeline and its position
# on the axis of the timeline's root (`start`, and `duration` for a span),
# with that axis's unit and number type once, each number written once, as
# that number type says: an int as its numerator alone, a fraction as
# numerator and denominator, a float as its value alone. Its
# `projection_of` names the event it stands for, if any, by its timeline
# and ID. That is all a Projection holds, so it has no pre-parsed table:
# its `location` is empty. The registry's other rows, its non-event rows,
# name the manifest's elements, the MatchClaims and the parse.

# %%
[
    {
        name: row[name]
        for name in (
            "id",
            "kind",
            "timeline_id",
            "unit",
            "number_type",
            "start",
            "location",
            "projection_of",
        )
    }
    for row in pq.read_table(table_file(manifest_path, "Registry")).to_pylist()
    if row["kind"] == "Projection"
]

# %% [markdown]
# An event's id is unique among all the events of the package, whichever
# timeline holds it, so the registry names each id once. Here it holds one
# Projection, the recording's for the fourth note; the claim between two
# positions added none. Each id is minted (`projection_…`) and never re-minted, and a
# Projection given an id another timeline's Projection holds is refused.

# %% [markdown]
# ## Read the package
#
# `from_file()` reads the manifest, then the tables it names: each
# Projection's registry row onto its timeline, the event it stands for
# with it, then the MatchClaim table. The bundle read
# holds the same claims and the same manifest, and its belief filter gives
# the same answers. Its timelines hold their Projections but not the notes
# and onsets, which the manifest does not carry (the score read holds no
# event at all). Each claim keeps the coordinates of its
# nodes, so MatchStamps need no event: under the editor's beliefs the
# third note, at quarter 2, still lies at 1.75 seconds.

# %%
read = AlignmentBundle.from_file(manifest_path)
{
    "same MatchClaim table": read.match_claim_table == bundle.match_claim_table,
    "same manifest": read.to_dict() == bundle.to_dict(),
    "believed true by the editor": [
        claim.id for claim in read.get_match_claims(believer=EDITOR, beliefs=["true"])
    ],
    "events of the score read": len(read.get_timeline(score.id).get_events()),
}

# %%
read.get_matchstamp_at(Fraction(2), score.id, believer=EDITOR)

# %% [markdown]
# Writing the bundle read gives the same bytes, file by file.

# %%
copy = FILES / "copy"
copy.mkdir()
read.to_file(copy / "song.yaml")
{
    name: (package / name).read_bytes() == (copy / name).read_bytes()
    for name in files(package)
}

# %% [markdown]
# ## Add to a package, never remove from it
#
# A MatchClaim is never deleted and its id never changes; whoever disagrees
# states a belief instead. So writing over a package's MatchClaim table
# obeys the succession rule: every claim of the old table is in the new
# one, with the same nodes; only its provenance
# may differ. Adding a claim, stating a belief and writing the bundle back
# is fine. The editor goes on in the bundle that holds the events: a
# conceptual claim between the second note and the second onset, and a
# change of mind about the doubted claim.

# %%
bundle.create_match_claims(
    [("n2", score.id, "o2", recording.id)], synchronous=False, actor=EDITOR, date=DAY
)
bundle.add_match_claim_belief(doubted.id, actor=EDITOR, belief="false", date=DAY)
bundle.to_file(manifest_path)
claim_rows(AlignmentBundle.from_file(manifest_path).get_match_claims())

# %% [markdown]
# A bundle that lacks claims the table holds cannot be written over it.
# Here a draft is built from the manifest alone (`from_dict()` reads no
# tables, and the manifest holds no event) and states one claim between two
# positions: the write is refused before any file is touched, and the
# package keeps its claims.

# %%
draft = AlignmentBundle.from_dict(read.to_dict())
draft.create_match_claims([({"start": 0}, score.id, {"start": 0.25}, recording.id)])
try:
    draft.to_file(manifest_path)
except ValueError as refusal:
    print(refusal)
len(AlignmentBundle.from_file(manifest_path).get_match_claims())

# %% [markdown]
# ## A claim of three nodes
#
# A MatchClaim is not limited to two timelines. A second take of the song
# is recorded, and the editor hears the held fourth note begin at 3.5
# seconds in the first recording and at 3.8 seconds in the second take.
# One claim states all three at once: `MatchClaim.from_events()` takes an
# event dict and its timeline per node, here the score's note `n4` and a
# position on each recording. A position names no event, so its node is
# CHUNK, and no Projection is added.

# %%
second_take = ContinuousPhysicalTimeline(
    length=7.0, uid="second_take", name="Second take"
)
three = MatchClaim.from_events(
    {"id": "n4", "start": Fraction(4)},
    score,
    {"start": 3.5},
    recording,
    {"start": 3.8},
    second_take,
    provenance=stated,
)
three.nodes

# %% [markdown]
# Its anchors are not stored but derived: `anchors()` pairs every two
# nodes of a synchronous claim, so three nodes give three anchors.

# %%
three.anchors()

# %% [markdown]
# Claims read from a source often come as columns.
# `MatchClaimField.from_node_columns()` builds claims of any number of
# nodes from columns with one entry per node; `rows` names the claim each
# node belongs to, and each start is a position on its node's timeline. The
# field's table is the MatchClaim table, the claim's three nodes in its
# `nodes` column:

# %%
field = MatchClaimField.from_node_columns(
    rows=[0, 0, 0],
    timeline_ids=[score.id, recording.id, second_take.id],
    event_ids=["n4", CHUNK, CHUNK],
    starts=[Fraction(4), 3.5, 3.8],
    timelines=[score, recording, second_take],
)
{"same nodes": field[0].nodes == three.nodes}

# %%
node_rows(field.package_table)

# %% [markdown]
# ## Next
#
# - The kinds of claim (event match, NOMATCH, conceptual) and how
#   claims become MatchStamps: the
#   [Alignment Bundles and MatchClaims](../tutorials/tut06_alignment_bundles.ipynb)
#   tutorial.
# - Events in the registry and pre-parsed tables, and several manifests
#   sharing their tables in one package:
#   [How to Write the Registry and Share Tables in a Package](how03_registry_and_packages.ipynb).
# - Manifests in depth (minimal and complete form, serializations, editing
#   a file): [How to Save and Load Timelines, Groups and Bundles](how02_group_and_bundle_files.ipynb).
# - Beliefs on statements as well as claims:
#   [How to Describe What a Bundle and Its Timelines Stand For](how03_describe_the_work.ipynb).
# - The format of the package, its resources and the two tables:
#   [TimeToShare's README, "Resources and tables"](https://github.com/TimeToAlign/TimeToShare#resources-and-tables).
