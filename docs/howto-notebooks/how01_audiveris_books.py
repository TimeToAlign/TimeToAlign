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
# store, so the warnings are silenced. A store's tables come out as pandas
# frames with `to_dataframe()`, positions and lengths as exact fractions;
# the shapes on the page images are read as objects, through `get_field`.

# %%
import logging

import pandas as pd

from timetoalign import AudiverisLayoutLoader, AudiverisLoader
from timetoalign.core import BoundingBoxField, Box
from timetoalign.testdata import ensure_data

logging.getLogger("timetoalign.loader").setLevel(logging.ERROR)
BOOK = ensure_data("audiveris") / "IMSLP226462.omr"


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
measures = score.store.measures.to_dataframe()
len(measures), score.store.metadata["unrecognised_sheets"]

# %% [markdown]
# Sheets 1, 2 and 8 (a cover, a blank page and an advertisement) were not
# recognised; the loader names them and reads the 111 measures of the
# others. `mc` counts them through the book; `mn` is the measure id
# Audiveris gives them, the number its own MusicXML export prints.

# %%
columns = ["mc", "mn", "sheet", "system", "timesig", "start", "duration"]
measures[[*columns, "recognized_length"]].head(6)

# %% [markdown]
# Measures 4 and 6 were recognised longer than a 3/4 bar; they still last
# three quarters, so measure 7 starts at 18. Here are all measures whose
# recognised length differs from the time signature's, with the excess
# Audiveris states where it states one:

# %%
measures.loc[
    measures["recognized_length"] != 3,
    ["mc", "sheet", "system", "recognized_length", "excess_length"],
]

# %% [markdown]
# ## The notes
#
# A note's onset in its measure, `mc_onset`, is the time Audiveris gives
# the slot where the note's chord starts; its position, `quarterbeats`
# (the `start` column), adds the nominal lengths of the measures before.
# Audiveris persists no length of a chord, and the reader does not
# reconstruct one from flags, beams and dots, so the notes are instants.
# `bounds` is the notehead's rectangle on its page image, read here as
# `BoundingBox` objects. The treble staff of measure 5:

# %%
notes = score.store.notes.to_dataframe()
heads = score.store.notes.get_field(BoundingBoxField)
treble_5 = notes[(notes["mc"] == 5) & (notes["staff"] == 1)]
treble_5[["name", "midi", "mc_onset", "start", "voice", "shape"]].assign(
    x=[heads[i].x.value for i in treble_5.index],
    y=[heads[i].y.value for i in treble_5.index],
    width=[heads[i].width.value for i in treble_5.index],
    height=[heads[i].height.value for i in treble_5.index],
)

# %% [markdown]
# Ten noteheads belong to chords Audiveris placed in no voice, so it states
# no onset for them (nor does its MusicXML export hold them): the loader
# leaves them out and names their chords.

# %%
len(notes), score.store.metadata["unplaced_chords"][:2]

# %% [markdown]
# The reader spells what Audiveris recognised, not a corrected score. On
# sheet 4, Audiveris recognised no clef and no key on the lower staff of
# systems 1 to 3; it reads such a staff as treble without key, and so does
# the loader. Those 50 notes are therefore spelled a treble staff's names:
# an E♯5, an F4 where the key of D major would make it F♯.

# %%
lower = notes[
    (notes["sheet"] == 4) & notes["system"].isin([1, 2, 3]) & (notes["staff"] == 2)
]
len(lower), lower["name"].value_counts().to_dict()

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
pd.DataFrame(
    [
        {
            "id": box.id,
            "start": box.start.value,
            "duration": box.duration.value,
            **{
                corner: (
                    getattr(box.shape, corner).x.value,
                    getattr(box.shape, corner).y.value,
                )
                for corner in ("top_left", "top_right", "bottom_right", "bottom_left")
            },
        }
        for box in system_1.get_events(event_type="Box").get_field(Box)
    ]
)

# %% [markdown]
# The F♯4 opening measure 5 has its notehead at x 2536 to 2563 on the
# page, inside Box `m5`, which spans x 2502 to 2868: the score's notes and
# the page's measures meet on the image.
