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
# # How to Read an Audiveris Book
#
# [Audiveris](https://github.com/Audiveris/audiveris) is an optical music
# recognition system. It keeps what it recognised on a set of scanned pages
# in a **book**, a `.omr` file: a ZIP archive holding `book.xml` and, per
# scanned page (a **sheet**), the systems, staves, measures, chords and
# noteheads it found, each placed in the pixels of the page image.
#
# Two loaders read a book, each in place, without extracting it:
#
# - `AudiverisLoader` reads it as a **score**: one row per measure and one
#   row per notehead, with the notes spelled from clef, key signature and
#   accidentals.
# - `AudiverisLayoutLoader` reads it as **page layout**: per sheet a page
#   timeline built of its systems, each measure a `Box` holding its area
#   on the page.
#
# The example is an IMSLP scan of Cécile Chaminade's *Sérénade* op. 29,
# eight sheets of which Audiveris recognised sheets 3 to 7.

# %% [markdown]
# ## Setup
#
# Install the library with `pip install timetoalign`; the book comes with
# the library's test data. The loaders log a warning for what a book holds
# and they leave out; this guide reads the same facts from the loaded
# store, so the warnings are silenced. Cells holding exact numbers are
# structs of a numerator and a denominator; the helper `exact` reads one as
# a `Fraction`, and `table` shows chosen columns of a table's rows, those
# cells read exactly.

# %%
import logging
from fractions import Fraction

import pandas as pd

from timetoalign import AudiverisLayoutLoader, AudiverisLoader
from timetoalign.testdata import ensure_data

logging.getLogger("timetoalign.loader").setLevel(logging.ERROR)
BOOK = ensure_data("audiveris") / "IMSLP226462.omr"


def exact(cell):
    """A number cell as a Fraction (None for an empty cell)."""
    if cell is None:
        return None
    return Fraction(cell["numerator"], cell["denominator"])


def table(rows, columns, numbers=()):
    """Some columns of *rows*, the number columns read exactly."""
    return pd.DataFrame(
        [
            {c: exact(row[c]) if c in numbers else row[c] for c in columns}
            for row in rows
        ]
    )


# %% [markdown]
# ## The measures
#
# A **stack** is Audiveris's measure across a whole system. Its barlines
# are what the recognition gets right most reliably; the length of what it
# recognised inside (a missed rest, a misread triplet) is not. The loader
# therefore lays the measures out by the time signature in force: each
# measure starts where the nominal lengths of those before it end, and its
# actual length is its nominal one. What Audiveris recognised stays beside
# it, as `recognized_length` in quarters.

# %%
score = AudiverisLoader.from_file(BOOK)
measures = score.store.measures.table.to_pylist()
len(measures), score.store.metadata["unrecognised_sheets"]

# %% [markdown]
# Sheets 1, 2 and 8 (a cover, a blank page and an advertisement) were not
# recognised; the loader names them and reads the 111 measures of the
# others. `mc` counts them through the book; `mn` is the measure id
# Audiveris gives them, the number its own MusicXML export prints.

# %%
columns = ["mc", "mn", "sheet", "system", "timesig", "start", "duration"]
table(
    measures[:6],
    [*columns, "recognized_length"],
    ["start", "duration", "recognized_length"],
)

# %% [markdown]
# Measures 4 and 6 were recognised longer than a 3/4 bar; they still last
# three quarters, so measure 7 starts at 18. Here are all measures whose
# recognised length differs from the time signature's:

# %%
differing = [row for row in measures if exact(row["recognized_length"]) != 3]
table(differing, ["mc", "sheet", "system", "recognized_length"], ["recognized_length"])

# %% [markdown]
# ## The notes
#
# A note's onset in its measure, `mc_onset`, is the time Audiveris gives
# the slot where the note's chord starts; its position, `quarterbeats`
# (the `start` column), adds the nominal lengths of the measures before.
# Audiveris persists no length of a chord, so the notes are instants.
# `bounds` is the notehead's rectangle on its page image. The treble staff
# of measure 5:

# %%
notes = score.store.notes.table.to_pylist()
treble_5 = [row for row in notes if row["mc"] == 5 and row["staff"] == 1]
frame = table(
    treble_5,
    ["name", "midi", "mc_onset", "start", "voice", "shape", "bounds"],
    ["mc_onset", "start"],
)
frame["bounds"] = [
    tuple(row["bounds"][k]["numerator"] for k in ("x", "y", "width", "height"))
    for row in treble_5
]
frame

# %% [markdown]
# Ten noteheads belong to chords Audiveris placed in no voice, so it states
# no onset for them (nor does its MusicXML export hold them): the loader
# leaves them out and names their chords.

# %%
len(notes), score.store.metadata["unplaced_chords"][:2]

# %% [markdown]
# The score timeline holds notes and measures; its measures make its
# measure map, and it is as long as the measures are.

# %%
timeline = score.create_timeline()
timeline.length, len(timeline.measure_map)

# %% [markdown]
# ## The page layout
#
# The layout loader reads the same book as pages: a sheet's time path is
# its systems read one after the other, each system an accolade over its
# x extent, each measure a `Box` whose `Quadrilateral` runs between the
# stack's left and right x, from the top staff line to the bottom one, so
# that the page's skew is kept. Numbering the Boxes `m1`, `m2`, … through
# the book gives them the measure counts of the score.

# %%
layout = AudiverisLayoutLoader.from_file(BOOK)
volume = layout.create_timeline(uid="serenade", box_ids="m{n}")
[
    (volume.get_child(page).name, volume.get_child(page).length)
    for page in volume.list_children()
]

# %% [markdown]
# The first system of sheet 3 holds measures 1 to 5. Each Box's interval is
# the stack's x extent measured from the system's left end, and its shape
# the four corners on the page:

# %%
sheet_3 = volume.get_child(volume.list_children()[0])
system_1 = sheet_3.get_child(sheet_3.list_children()[0])
boxes = system_1.get_events().table.to_pylist()
pd.DataFrame(
    [
        {
            "id": box["id"],
            "start": exact(box["start"]),
            "duration": exact(box["duration"]),
            **{
                corner: (
                    box["quadrilateral"][corner]["x"]["numerator"],
                    box["quadrilateral"][corner]["y"]["numerator"],
                )
                for corner in ("top_left", "top_right", "bottom_right", "bottom_left")
            },
        }
        for box in boxes
    ]
)

# %% [markdown]
# The F♯4 opening measure 5 has its notehead at x 2536 to 2563 on the
# page, inside Box `m5`, which spans x 2502 to 2868: the score's notes and
# the page's measures meet on the image.
