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
# # How to Write the Registry and Share Tables in a Package
#
# A TimeToShare manifest holds the structure of its timelines and names no
# event. What lies on the timelines lies in Parquet tables, by default in
# the folder `tables/` beside it:
#
# - the **registry**, one row per ID the package can resolve: for every
#   event its ID, its type, its timeline, its position on the axis of its
#   timeline's root and the parse that made it, and for a Projection the
#   event it stands for; and a non-event row for every element of the
#   manifest, every MatchClaim and every parse;
# - the **Parse table**, one row per **parse**: a run of a parser over a
#   source file, or of a tool that made events without one (here the
#   library, since the events are made in code);
# - one **pre-parsed table** per event type, holding what is particular to
#   events of that type, keyed by their IDs and without positions (a
#   MidiNote table holding each note's MIDI pitch); an event type whose events hold
#   nothing but their ID and position has none, its events lying in the
#   registry alone, and an event whose content can be read again from its
#   source file is **re-parsed** instead and has no row there;
# - the **MatchClaim table**.
#
# The manifest names the registry and the MatchClaim table in its
# `resources`. Several manifests can share their tables in a **package**: a
# folder whose `package.yaml` lists the manifests and the tables, each
# table holding the rows of every manifest, by default as a folder of
# Parquet parts (`tables/registry/`, `tables/parses/`, `tables/<Type>/`,
# `tables/MatchClaim/`). An ID combined with the location of a manifest, or
# of the package, resolves to what it names.
#
# This guide writes a bundle with its tables, resolves IDs through its
# manifest, builds a package of two bundles with `Package` and chooses how
# it lays out its Parquet files, opens one of its manifests, checks the
# package with TimeToShare's package check, writes one bundle into the
# package again, and updates a loaded timeline from its changed source
# file.

# %% [markdown]
# ## Setup
#
# Install the library with `pip install timetoalign`; the TimeToShare
# package, which defines the format and checks it, comes with it. Every file
# is written to a temporary directory.
#
# The helper `piece` builds the bundle of one piece: a score of four notes,
# each a `MidiNote` (a note stated by its MIDI pitch), a recording with an
# onset for each note but the last, a MatchClaim for each note and onset,
# and one claim giving the last note a position on the recording, where it
# gets a Projection. Every ID starts with the piece's
# key, so that the IDs of two pieces differ. `files` lists a directory's files
# and folders, showing a Parquet part's name, which the library mints from
# the part's content, as `part_…` (the Parse table's part holds the date of
# each parse, so its name changes from run to run); `show` prints one key of
# a YAML file as the file holds it,
# `values_per_file` names the values of one column in each file of a table
# folder, `event_rows` reads the event rows of a registry, a file or a
# folder of parts, and `changes` tells which Parquet files of a folder a
# step left as they were, rewrote, added or deleted.

# %%
import hashlib
import re
import tempfile
import warnings
from fractions import Fraction
from pathlib import Path

import pyarrow.compute as pc
import pyarrow.parquet as pq
from timetoshare import dumps, loads
from timetoshare.tables import package_problems

from timetoalign import (
    AlignmentBundle,
    ContinuousLogicalTimeline,
    ContinuousPhysicalTimeline,
    Package,
    Provenance,
    resolve,
)
from timetoalign.alignment import Chunks
from timetoalign.loader.tabular import CsvLoader

FILES = Path(tempfile.mkdtemp())
EDITOR = "https://example.org/people/editor"
STATED = Provenance(stated_by=(EDITOR,), method="manual", date="2026-11-27")


def piece(key, pitches, onsets):
    """The bundle of one piece: a score, a recording, and their MatchClaims."""
    score = ContinuousLogicalTimeline(
        length=Fraction(4), uid=f"{key}_score", name="Score"
    )
    score.add_events(
        [
            {
                "id": f"{key}_n{number}",
                "event_type": "MidiNote",
                "start": Fraction(number - 1),
                "duration": Fraction(1),
                "midi_pitch": pitch,
            }
            for number, pitch in enumerate(pitches, start=1)
        ]
    )
    recording = ContinuousPhysicalTimeline(
        length=4.0, uid=f"{key}_recording", name="Recording"
    )
    recording.add_events(
        [
            {"id": f"{key}_o{number}", "event_type": "Onset", "instant": seconds}
            for number, seconds in enumerate(onsets, start=1)
        ]
    )
    bundle = AlignmentBundle(id=key, name=key.title())
    bundle.add_timeline(score, as_group=f"{key}_score")
    bundle.add_timeline(recording, as_group=f"{key}_recording")
    pairs = [
        (f"{key}_n{number}", score.id, f"{key}_o{number}", recording.id)
        for number in range(1, len(onsets) + 1)
    ]
    pairs.append((f"{key}_n4", score.id, {"start": 3.5}, recording.id))
    bundle.create_match_claims(pairs, provenance=STATED)
    return bundle


def named(path, directory):
    """A path under a directory, a part's minted name shown as part_…."""
    text = str(path.relative_to(directory))
    return re.sub(r"part_(?!0{13}\.)[0-9a-z]{13}\.parquet", "part_….parquet", text)


def files(directory):
    """Every file and folder under a directory, folders ending in '/', sorted."""
    return sorted(
        named(path, directory) + ("/" if path.is_dir() else "")
        for path in directory.rglob("*")
    )


def show(path, key):
    """Print one key of a YAML file as canonical YAML."""
    print(dumps({key: loads(path.read_text(encoding="utf-8"))[key]}), end="")


def values_per_file(folder, column, field=None):
    """For each Parquet file of a table folder, the values of one column.

    Given *field*, the column is a list of structs (a MatchClaim's ``nodes``),
    and the values are that field's in every entry of every list.
    """

    def values(file):
        found = pq.read_table(file, columns=[column])[column]
        if field is not None:
            found = pc.struct_field(pc.list_flatten(found), field)
        return pc.unique(found).to_pylist()

    return {
        named(file, folder): sorted(
            value for value in values(file) if value is not None
        )
        for file in sorted(folder.glob("*.parquet"))
    }


def table_file(manifest, kind):
    """Where a lone manifest's table of a kind lies: the registry and the
    MatchClaim table where its resources name them, the Parse table and a
    pre-parsed table where the registry's rows locate them."""
    directory = manifest.parent
    resources = loads(manifest.read_text(encoding="utf-8"))["resources"]
    urls = {resource["type"]: resource["url"] for resource in resources}
    if kind in urls:
        return directory / urls[kind]
    rows = pq.read_table(directory / urls["Registry"], columns=["kind", "location"])
    (location,) = {row["location"] for row in rows.to_pylist() if row["kind"] == kind}
    return directory / location


def event_rows(path, columns=("id", "kind", "timeline_id", "start", "location")):
    """The event rows of a registry, a file or a folder of parts: the rows with a position."""
    parts = sorted(path.glob("*.parquet")) if path.is_dir() else [path]
    return [
        {name: row[name] for name in columns}
        for part in parts
        for row in pq.read_table(part).to_pylist()
        if row["start"] is not None
    ]


def digests(folder):
    """The SHA-256 digest of every Parquet file under a folder, by its path there."""
    return {
        named(path, folder): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in sorted(folder.rglob("*.parquet"))
    }


def changes(before, folder):
    """Which Parquet files under a folder were kept, rewritten, added or deleted."""
    after = digests(folder)
    return {
        path: (
            "added"
            if path not in before
            else (
                "deleted"
                if path not in after
                else "kept" if before[path] == after[path] else "rewritten"
            )
        )
        for path in sorted(before.keys() | after.keys())
    }


# %% [markdown]
# ## Two bundles
#
# Two pieces, each with its score and recording. Their onsets were detected
# at slightly different times.

# %%
bach = piece("bach", [60, 62, 64, 65], [0.0, 0.9, 1.8])
handel = piece("handel", [67, 69, 71, 72], [0.1, 1.1, 2.0])
bach

# %% [markdown]
# ## Write a bundle with its tables
#
# `to_file()` always writes the Projections and Boxes the bundle holds,
# with the MatchClaim table. With `events=True` it also writes every other
# event type its timelines hold: the registry gets a row for each note and
# onset, and the notes their pre-parsed table, `tables/MidiNote.parquet`. An onset
# holds nothing but its ID and position, which its registry row states, so
# the onsets have no pre-parsed table, and nor have the Projections. The
# manifest itself still names no event.

# %%
single = FILES / "bach"
single.mkdir()
manifest_path = bach.to_file(single / "bach.tts.yaml", events=True)
files(single)

# %% [markdown]
# Every table lies in the folder `tables/` beside the manifest. The
# manifest names the registry and the MatchClaim table in its
# `resources`: their `type`, the timelines whose rows they hold for it, and
# their location relative to the manifest, here `tables/registry.parquet`
# and `tables/MatchClaim.parquet`, with their size and SHA-256 digest. The
# pre-parsed table and the Parse table are not named: the registry's rows
# point to them. The guide finds each table where the manifest and its
# registry place it (`table_file` in the setup).

# %%
show(manifest_path, "resources")

# %% [markdown]
# Each event row states the event's ID, its type (`kind`), its timeline and
# its position, each number written once in the member its number type
# names (the score's quarters as a fraction's numerator and denominator,
# the recording's seconds as a float's `value`), and the `location` of the
# pre-parsed table holding its content, empty where the row itself holds
# all there is of the event, as for the onsets and the Projection. The
# rows are sorted by timeline, exact start and ID.

# %%
registry_file = table_file(manifest_path, "Registry")
event_rows(registry_file)[:6]

# %% [markdown]
# The other rows of the registry are its non-event rows: one per element
# of the manifest (its timelines, groups and resources, the manifest
# itself), per MatchClaim and per parse, each with its kind and its
# location, so that an ID found in the registry leads to the file holding
# it.

# %%
sorted(
    (row["kind"], row["location"])
    for row in pq.read_table(registry_file).to_pylist()
    if row["start"] is None
)[:8]

# %% [markdown]
# Every event names the parse that made it. These events were made in
# code, so each timeline family (a root and its children) names one
# parse of the library itself: no source file, the parser
# `timetoalign` and its version, and the ID minter. A loader records the
# source file it read and its digest instead.

# %%
pq.read_table(table_file(manifest_path, "Parse")).select(
    ["id", "source", "parser", "minter", "id_length"]
).to_pylist()

# %% [markdown]
# A pre-parsed table holds the content of each event, keyed by ID, without
# its position: here each note's MIDI pitch. A Projection's content, the
# event it stands for, lies in its registry row (`projection_of`): here the
# last note, whose position on the recording the claim states.

# %%
{
    "MidiNote": pq.read_table(table_file(manifest_path, "MidiNote")).to_pylist(),
    "Projection": [
        {name: row[name] for name in ("id", "timeline_id", "projection_of")}
        for row in pq.read_table(registry_file).to_pylist()
        if row["kind"] == "Projection"
    ],
}

# %% [markdown]
# `from_file()` reads the manifest and its tables, so the bundle read holds
# the notes and onsets again, beside the recording's Projection and the
# MatchClaims; each note's pitch is read from the MidiNote table when its
# timeline's events are first read. Written again, without `events=` (a
# manifest read with notes and onsets is written with them), it gives the
# same bytes, file by file.

# %%
read = AlignmentBundle.from_file(manifest_path)
copy = FILES / "copy"
copy.mkdir()
read.to_file(copy / "bach.tts.yaml")
{
    "events per timeline": {
        timeline_id: len(read.get_timeline(timeline_id).get_events())
        for timeline_id in read.timeline_ids
    },
    "same MatchClaim table": read.match_claim_table == bach.match_claim_table,
    "same manifest": read.to_dict() == bach.to_dict(),
    "same bytes": all(
        (single / name).read_bytes() == (copy / name).read_bytes()
        for name in files(single)
        if not name.endswith("/")
    ),
}

# %% [markdown]
# ## Resolve an ID
#
# `resolve(target, id)` answers what an ID names, through a manifest (a
# path or a `file:` URL) or a package root, always as a list: a timeline,
# an event as its scalar, a MatchClaim, a parse. An event's position
# is the registry's, on the axis of its timeline's root. An ID nothing
# holds gives the empty list.

# %%
{
    "bach_n3": resolve(manifest_path, "bach_n3"),
    "bach_recording": resolve(manifest_path.as_uri(), "bach_recording"),
    "nothing": resolve(manifest_path, "bach_n9"),
}

# %% [markdown]
# ## Build a package of two bundles
#
# A `Package` takes a `name` (and an `id`, its IRI where it is published).
# `write_bundle(bundle, url)` adds a bundle as the manifest at `url`,
# relative to the package's root. A new package only stages the bundles;
# `to_file()` writes them all at once, then `package.yaml`, then the
# registry's non-event rows, into a folder that holds no package yet.

# %%
package = Package(name="Two pieces")
package.write_bundle(bach, "bach.tts.yaml")
package.write_bundle(handel, "handel.tts.yaml")
root = FILES / "pieces"
root.mkdir()
package_path = package.to_file(root / "package.yaml")
files(root)

# %% [markdown]
# A package writes every event type of its bundles, with no `events=`
# needed. Every table is a folder of Parquet **parts**, each holding rows
# of every manifest, all in the folder `tables/`: the registry
# `tables/registry/`, the Parse table `tables/parses/`, each pre-parsed
# table `tables/<Type>/` and the MatchClaim table `tables/MatchClaim/`.
# The registry's first part, `part_0000000000000.parquet`, holds its
# non-event rows, one per element of every manifest, per MatchClaim and per
# parse; the event rows lie in the parts after it. Every other part is named from its content.
# `package.yaml` lists the manifests and the tables.

# %%
print(package_path.read_text(encoding="utf-8"), end="")

# %% [markdown]
# Each manifest names the registry and the MatchClaim folder, relative to
# itself, with the timelines whose rows it keeps. Neither has a size or a
# digest: the rows of other manifests share them.

# %%
show(root / "bach.tts.yaml", "resources")

# %% [markdown]
# The registry holds the event rows of the four timelines of both pieces;
# the one part of notes holds the notes of both scores, and the one part of
# MatchClaims the claims of both pieces.

# %%
tables = {table["type"]: root / table["url"] for table in package.tables}
{
    "registry": sorted({row["timeline_id"] for row in event_rows(tables["Registry"])}),
    "MidiNote": values_per_file(tables["MidiNote"], "id"),
    "MatchClaim": values_per_file(tables["MatchClaim"], "nodes", field="timeline_id"),
}

# %% [markdown]
# ## Choose how the Parquet files are laid out
#
# `parquet_layout` decides how a package writes every Parquet file it
# holds: the registry, the Parse table, the pre-parsed tables and the
# MatchClaim table alike. Nothing in a manifest or in `package.yaml`
# records the choice: a package written one way can be opened with
# another, and each table a write then changes takes the new layout.
#
# - `Chunks(max_mb=50)`, the default: each table a folder of parts of at
#   most about 50 MiB each, the rows in the table's sort order (the
#   registry's by timeline and start). A write adds a row to the part whose
#   range holds it, rewrites that part under its own name, and cuts a part
#   grown past the limit in pieces; a part no row of the write touches
#   keeps its bytes. Parts are never merged; one part may exceed the limit
#   where many rows share one key.
# - `"file"`: each table one Parquet file in `tables/`
#   (`tables/registry.parquet`, `tables/parses.parquet`,
#   `tables/<Type>.parquet`), rewritten whole by every write that changes
#   it.
# - `"per_write"`: each table a folder, each write adding one part of the
#   rows it adds and rewriting in place the parts that lose rows.
#
# The two pieces, written with `parquet_layout="file"`:

# %%
as_files = Package(name="Two pieces", parquet_layout="file")
as_files.write_bundle(bach, "bach.tts.yaml")
as_files.write_bundle(handel, "handel.tts.yaml")
files_root = FILES / "pieces_as_files"
files_root.mkdir()
as_files.to_file(files_root / "package.yaml")
{"parquet_layout": as_files.parquet_layout, "files": files(files_root)}

# %% [markdown]
# `Chunks` gives another limit (`Chunks(max_mb=95)`, say, for a host whose
# limit is 100 MiB); the limit is counted in mebibytes, as GitHub states
# its own. The default package's layout:

# %%
{"default": package.parquet_layout, "limit in bytes": Chunks().max_bytes}

# %% [markdown]
# ## Open one manifest from the package
#
# `Package.from_file()` opens the package at its `package.yaml`;
# `manifests` lists the manifests' URLs and `tables` the table entries.
# `bundle(url)` reads one manifest as an `AlignmentBundle`, every table
# filtered to the timelines its resources list, so the Bach bundle holds
# its own events and claims and none of Handel's. Its MatchClaims are the
# ones written; the package's file orders them by timeline and ID and states
# each claim's provenance in its own row, so compare the claims, not the
# tables.

# %%
opened = Package.from_file(package_path)
from_package = opened.bundle("bach.tts.yaml")
{
    "manifests": opened.manifests,
    "table types": [table["type"] for table in opened.tables],
    "timelines read": from_package.timeline_ids,
    "events per timeline": {
        timeline_id: len(from_package.get_timeline(timeline_id).get_events())
        for timeline_id in from_package.timeline_ids
    },
    "same MatchClaims": set(from_package.get_match_claims())
    == set(bach.get_match_claims()),
}

# %% [markdown]
# The claims read answer as before: the third note, at quarter 2, lies at
# 1.8 seconds on the Bach recording.

# %%
from_package.get_matchstamp_at(Fraction(2), "bach_score")

# %% [markdown]
# Through the package root, `resolve` finds every row of an ID in the
# registry: Handel's first onset, and the manifest itself, with no manifest
# named.

# %%
{
    "handel_o1": resolve(root, "handel_o1"),
    "bach": resolve(root, "bach"),
}

# %% [markdown]
# ## Check the package
#
# `timetoshare.tables.package_problems()` checks a package whole from its
# `package.yaml`: every manifest valid, every table file of its type and
# version, every resource naming a table of the package, every ID held once,
# every event row naming a parse and, where it gives a location, a table
# holding its content, the non-event rows agreeing with the manifests and
# tables, and the rows of each manifest checked against it. It returns the
# list of problems, here none. `Package` runs the same check after every write and raises its
# first problem, with every file restored.

# %%
package_problems(package_path)

# %% [markdown]
# ## IDs are the package's
#
# Within a package, an event ID is held once among all events of every
# type, and a MatchClaim ID once among its MatchClaims; as `Package` writes
# a package, a timeline ID is held by one manifest. A bundle colliding with
# what the package holds is refused before anything is written, naming the
# ID and both holders. Writing the Bach piece a second time, under another
# URL, collides at its timelines.

# %%
try:
    opened.write_bundle(
        piece("bach", [60, 62, 64, 65], [0.0, 0.9, 1.8]), "bach_again.tts.yaml"
    )
except ValueError as refusal:
    print(refusal)

# %% [markdown]
# ## Write one bundle again
#
# The editor adds a conceptual claim to the Bach bundle read from the
# package: the last note, which the detector missed, relates to the third
# onset. `write_bundle()` on a package lying on disk writes at once and
# replaces the manifest at that URL. Only the parts whose rows change are
# rewritten, each under its own name: the MatchClaim part, which gains the
# claim, and the registry's first part, which gains the claim's non-event
# row. The parts of notes, of parses and of event rows keep their bytes.
# As with a single MatchClaim table, every claim the package held for the
# manifest must still be in the bundle, and the bundle may add claims.

# %%
before = digests(root)
from_package.create_match_claims(
    [("bach_n4", "bach_score", "bach_o3", "bach_recording")],
    synchronous=False,
    provenance=STATED,
)
opened.write_bundle(from_package, "bach.tts.yaml")
changes(before, root)

# %% [markdown]
# The package still checks clean, and each manifest reads its own claims:
# five for Bach now, four for Handel as before.

# %%
{
    "problems": package_problems(package_path),
    "MatchClaims": {
        url: len(opened.bundle(url).get_match_claims()) for url in opened.manifests
    },
}

# %% [markdown]
# A bundle read from a package names the package's tables, which other
# manifests share. `to_file()` writes a manifest's tables as single files
# in `tables/` beside it and refuses to write into a package's tables; it
# names `Package.write_bundle` instead.

# %%
elsewhere = FILES / "elsewhere"
elsewhere.mkdir()
try:
    from_package.to_file(elsewhere / "bach.tts.yaml")
except NotImplementedError as refusal:
    print(refusal)

# %% [markdown]
# ## Update events from a changed source file
#
# Events a loader read name the parse that read them and their place in the
# source file, their **locator**, a list of named steps: a CSV row is
# `row=<n>`. When the file changes, `Loader.from_registry(registry)` sets a
# loader up as the registry's parses recorded it, and `update(registry)`
# reads the file again. A row found again at its locator keeps its ID and
# takes the new content; a new row is added; a row whose locator is no
# longer found is removed.
#
# Here a CSV of three onsets detected in a Corelli recording, aligned with
# a score of three notes:

# %%
onsets_csv = FILES / "corelli_onsets.csv"
onsets_csv.write_text(
    "event_type,start\nOnset,0.0\nOnset,1.0\nOnset,2.0\n", encoding="utf-8"
)


def corelli():
    """The Corelli bundle: a score of three notes, the onsets read, a claim per pair."""
    score = ContinuousLogicalTimeline(
        length=Fraction(3), uid="corelli_score", name="Score"
    )
    score.add_events(
        [
            {
                "id": f"corelli_n{number}",
                "event_type": "MidiNote",
                "start": Fraction(number - 1),
                "duration": Fraction(1),
                "midi_pitch": pitch,
            }
            for number, pitch in enumerate([62, 64, 66], start=1)
        ]
    )
    detected = CsvLoader().load(onsets_csv).create_timeline(uid="corelli_onsets")
    bundle = AlignmentBundle(id="corelli", name="Corelli")
    bundle.add_timeline(score)
    bundle.add_timeline(detected)
    onset_ids = detected.events.table.column("id").to_pylist()
    bundle.create_match_claims(
        [
            (f"corelli_n{number}", score.id, onset_id, detected.id)
            for number, onset_id in enumerate(onset_ids, start=1)
        ],
        provenance=STATED,
    )
    return bundle


def onsets(bundle):
    """The onsets' IDs, positions in seconds and locators, as the registry holds them."""
    rows = bundle.get_timeline("corelli_onsets").registry.table
    return [
        (
            row["id"],
            row["start"]["value"],
            [(step["name"], step["value"]) for step in row["locator"]],
        )
        for row in rows.select(["id", "start", "locator"]).to_pylist()
    ]


corelli_bundle = corelli()
onsets(corelli_bundle)

# %% [markdown]
# The detector is run again and finds no third onset. The update returns,
# for each timeline it updated, the IDs of the events it removed;
# `registry.removed()` lists them as a table for as long as no timeline
# holds them again.

# %%
onsets_csv.write_text("event_type,start\nOnset,0.0\nOnset,1.0\n", encoding="utf-8")
loader = CsvLoader.from_registry(corelli_bundle.registry)
{
    "removed": loader.update(corelli_bundle.registry),
    "registry.removed()": corelli_bundle.registry.removed().to_pylist(),
}

# %% [markdown]
# A MatchClaim is never deleted, so the claim of the third note still names
# the onset removed. A bundle in that state is not written: `to_file()`
# (and a package's `write_bundle()`) refuses it, naming the claim, the
# event and its timeline, and writes nothing.

# %%
corelli_folder = FILES / "corelli"
corelli_folder.mkdir()
try:
    corelli_bundle.to_file(corelli_folder / "corelli.tts.yaml", events=True)
except ValueError as refusal:
    print(refusal)
files(corelli_folder)

# %% [markdown]
# When the onset is back in the file, the update finds it at its locator
# with the content it had, and it takes its ID again: nothing is removed
# any more, and the bundle is written. The write also warns: the onsets
# file lies outside the package's folder, so the manifest names it by its
# `file:` URI, a path on this machine. A package meant for others names
# where such a source is published, with `published=`. The cell records
# the warning and shows its message, the temporary folder written `…`.

# %%
onsets_csv.write_text(
    "event_type,start\nOnset,0.0\nOnset,1.0\nOnset,2.0\n", encoding="utf-8"
)
removed = CsvLoader.from_registry(corelli_bundle.registry).update(
    corelli_bundle.registry
)
with warnings.catch_warnings(record=True) as caught:
    warnings.simplefilter("always")
    written = corelli_bundle.to_file(corelli_folder / "corelli.tts.yaml", events=True)
{
    "removed": removed,
    "registry.removed()": corelli_bundle.registry.removed().to_pylist(),
    "written": written.name,
    "warning": [
        str(warning.message).replace(str(FILES.resolve()), "…") for warning in caught
    ],
}

# %% [markdown]
# **A known limitation: an update matches events by locator alone.** In a
# source that states no keys of its own, a locator is a place (a row
# number, a message index), so an event inserted into the file shifts the
# places of the events after it, and with them their IDs. Here a fourth
# onset is found at half a second. The ID of the onset that was at row 1,
# one second, now names the inserted onset; the onset at one second has
# moved to row 2 and takes the ID that was there; the onset at two seconds
# is new, under an ID minted for it. Nothing is removed, so nothing is
# refused, but the MatchClaims name other onsets than they were made for.

# %%
before_insert = onsets(corelli_bundle)
onsets_csv.write_text(
    "event_type,start\nOnset,0.0\nOnset,0.5\nOnset,1.0\nOnset,2.0\n", encoding="utf-8"
)
{
    "removed": CsvLoader.from_registry(corelli_bundle.registry).update(
        corelli_bundle.registry
    ),
    "before": before_insert,
    "after": onsets(corelli_bundle),
}

# %% [markdown]
# Each claim still states, in its node on the onsets, the seconds it was
# made at; the onset that node's ID names now lies elsewhere for the second
# and third notes.
# The update reports nothing and the bundle is written as it is: the shift
# is silent.

# %%
now_at = {onset_id: seconds for onset_id, seconds, _ in onsets(corelli_bundle)}


def event_on(claim, timeline_id):
    """The event ID of the claim's node on one timeline."""
    return claim.nodes_on(timeline_id)[0].event_id


[
    {
        "note": event_on(claim, "corelli_score"),
        "onset": event_on(claim, "corelli_onsets"),
        "claim states": claim.get_coordinate_for("corelli_onsets", format="float"),
        "onset lies at": now_at[event_on(claim, "corelli_onsets")],
    }
    for claim in sorted(
        corelli_bundle.get_match_claims(), key=lambda c: event_on(c, "corelli_score")
    )
]

# %% [markdown]
# A source that states its events' IDs does not have this problem: a given
# ID is kept, whatever its row. A CSV with an `id` column gives each row
# that ID and a locator naming it (`row=<n>, key=<id>`). Read the
# same insertion from such a file, and every onset keeps its ID.

# %%
keyed_csv = FILES / "corelli_onsets_keyed.csv"
keyed_csv.write_text(
    "id,event_type,start\nc_o1,Onset,0.0\nc_o2,Onset,1.0\nc_o3,Onset,2.0\n",
    encoding="utf-8",
)
keyed = CsvLoader().load(keyed_csv).create_timeline(uid="corelli_onsets_keyed")
keyed_csv.write_text(
    "id,event_type,start\nc_o1,Onset,0.0\nc_o4,Onset,0.5\nc_o2,Onset,1.0\nc_o3,Onset,2.0\n",
    encoding="utf-8",
)
{
    "removed": CsvLoader.from_registry(keyed.registry).update(keyed.registry),
    "after": [
        (row["id"], row["start"]["value"])
        for row in keyed.registry.table.select(["id", "start"]).to_pylist()
    ],
}

# %% [markdown]
# ## Next
#
# - MatchClaims, Projections and beliefs, written as a single manifest
#   with its tables:
#   [How to Keep MatchClaims, Projections and Beliefs in a Package](how03_match_claims_package.ipynb).
# - Manifests in depth (minimal and complete form, serializations, editing
#   a file): [How to Save and Load Timelines, Groups and Bundles](how02_group_and_bundle_files.ipynb).
# - The format of the registry, the Parse table, pre-parsed tables and
#   packages, and every rule the package check applies:
#   [TimeToShare's README, "Resources and tables"](https://github.com/TimeToAlign/TimeToShare#resources-and-tables).
