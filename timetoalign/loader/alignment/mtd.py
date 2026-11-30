"""MtdLoader: themes of the Musical Theme Dataset (MTD) as one AlignmentBundle.

The Musical Theme Dataset (Zalkow, Balke, Arifi-Müller and Müller, TISMIR
2020, doi:10.5334/tismir.68) gives, for each of 2,067 themes (by MTD ID)
from Barlow and Morgenstern's *A Dictionary of Musical Themes*, several
encodings of the theme, an excerpt of a commercial recording of its
movement, and an alignment between the two. One theme
``MTDxxxx_<ComposerID>_<WorkID>`` is sixteen files of the archive's ``MTD/``
folder:

* ``data_META/<stem>.json``: the theme's identifiers (``MTDID``, ``BMID``),
  its movement (``ComposerID``, ``WorkID``), the recording (the MusicBrainz
  release ``MusicBrainzID``, the disc ``NameCD`` and track ``NameTrack`` in
  the collection ``CollectionID``, the performer ``PerformanceID``), the
  excerpt's place in that track (``StartTime``, ``EndTime``, written
  ``mm:ss.s``) and ``MidiTransposition``, the semitones by which the
  recording sounds transposed against the symbolic encodings;
* ``data_ALIGNMENT/<stem>.csv``: ``"MID";"WAV"`` rows, MID in quarter notes
  of ``data_EDM-corr_MID`` written with five decimals, WAV in seconds from
  the excerpt's start; every row but the last is the onset of a note, the
  last the end of the last note;
* ``data_AUDIO/<stem>.wav``: the excerpt, ``EndTime - StartTime`` long;
* four encodings of the theme (:data:`THEME_FILES`): EDM-orig, the theme as
  the Electronic Dictionary of Musical Themes (EDM) gives it, and EDM-corr,
  MTD's correction of it, each as MIDI, CSV note list and PDF; EDM-alig,
  EDM-corr's MIDI aligned to the excerpt by the alignment (its quarter notes
  are the excerpt's seconds), as MIDI and CSV; SCORE, the engraved theme,
  as a Sibelius file and its exports to MusicXML, MIDI, CSV and PDF.

The themes of one movement (one ``ComposerID`` and ``WorkID``) lie in one CD
track. ``MtdLoader`` reads the archive in place, or an extracted folder, and
makes, for the movements or themes selected::

    bundle = MtdLoader.from_file(archive, movements=["Beethoven_Op002No1-01"]).create_bundle()

* per CD track, a seconds
  :class:`~timetoalign.timelines.types.ContinuousPhysicalTimeline`
  (``cpt_…``, number type float) of unknown length, unless the caller gives
  it (MTD does not state it), with statements of what MTD says of the
  recording;
* per theme, one timeline per file but META, the alignment and the CSV
  note lists, each naming its file: the excerpt, a child of its track at
  ``StartTime``; per MIDI
  file the ticks timeline
  :class:`~timetoalign.loader.midi.ScoreMidiLoader` builds of it
  (:class:`~timetoalign.timelines.types.DiscreteLogicalTimeline`,
  ``dlt_…``, number type int), holding its notes, as long as its end of
  track and locked, its quarters, seconds and bars the C-Maps and measure
  map the file states (the ticks → quarters C-Map at its resolution, the
  ticks → seconds C-Map of its tempo map, a measure map of its time
  signatures); a quarters
  :class:`~timetoalign.timelines.types.ContinuousLogicalTimeline`
  (``clt_…``, number type fraction) per MusicXML file and for the Sibelius
  file; a points
  :class:`~timetoalign.timelines.types.ContinuousGraphicalTimeline`
  (``cgt_…``, number type float) per PDF;
* per theme, the notes of each CSV note list (:data:`NOTE_LISTS`) as
  events on the timeline of the file the list describes (below);
* per theme, four :class:`~timetoalign.timelines.TimelineGroup` s, one per
  encoding: EDM-orig, EDM-corr, SCORE, and EDM-alig with the excerpt;
* per alignment row but the last, for each note at that onset of the
  EDM-corr MIDI timeline, a :class:`~timetoalign.core.Projection` of the
  note at the row's second, on the excerpt or its CD track (below), and a
  synchronous
  :class:`~timetoalign.alignment.claims.MatchClaim` from the note to its
  Projection, anchored at the onset in ticks and the Projection's start:
  the row's quarters reach the MIDI file's ticks through its C-Map. The
  alignment places events of the MIDI file on the recording, so each
  position it states is the note's Projection, never a position holding
  no event. MTD's last row is the end of the notes ending last: the end
  of their Projections, the only ones with an end;
* per theme, the MatchClaims of :meth:`MtdLoader.create_encoding_claims`
  between its MIDI files, joining the notes that encode the same note of
  the theme in EDM-orig and EDM-corr, and in EDM-corr and EDM-alig, each
  at its onset in ticks. The loader makes no claims between EDM-corr and
  SCORE: SCORE is an independent encoding, a theme matcher locates one
  in the other, and MTD's own build states those claims.

A CSV note list writes ``Start;Duration;Pitch`` rows (the header quoted in
some files, not in others): onset and duration in seconds, a MIDI pitch.
Each row is a :class:`~timetoalign.core.events.MidiNote`, the type the
library gives a note stated by its MIDI pitch without a spelling (a MIDI
file's notes, and the performed notes of the other alignment loaders), its
pitch in ``midi_pitch``; a row names the CSV's parse (parser
``MtdLoader``, source the CSV) and its data row as its locator
(``row=<n>``, counted from 0 after the header). The notes lie on the
timeline of the file they describe: EDM-orig's, EDM-corr's and SCORE's
CSV on the ticks of that encoding's MIDI file, their seconds converted
by the file's ticks → seconds C-Map (a second between two ticks is placed
by the C-Map on the nearer one, never refused; a duration is the span
from the onset, both ends converted); EDM-alig's CSV on the excerpt, in
its seconds as written. In MTD 1.0.0 every onset and end an EDM or SCORE
list writes lies on a whole tick of its MIDI file through that file's
tempo map (the lists were written from the files' ticks), so the ticks
keep the list's values: read back through the C-Map, a position is the
second the list writes up to the binary rounding of the list's own float
arithmetic (a duration written ``0.08229166666666643`` is 79 ticks,
``79/960`` seconds). An EDM-alig note that starts before the excerpt or
ends after it lies on the CD track instead, at ``StartTime`` plus its
second (computed exactly from the decimals), its duration as written:
the excerpt keeps META's length, as for the alignment's Projections (in
MTD 1.0.0, 2,071 notes of 2,066 themes, mostly the note ending last,
whose end lies past the excerpt's). The statement of MTD's paper
that a list was made from its encoding's MIDI file, exported from the
Sibelius file, or aligned to the excerpt is stated on the timeline
holding the list's notes: ``dcterms:hasPart`` the CSV's item, which
states ``dcterms:source`` the timeline of the file it was made from.

Each timeline is as long as its file states: a MIDI file its end of track,
the MusicXML file the end of its last measure, the excerpt
``EndTime - StartTime``. A PDF and the Sibelius file state no end: their
length is unknown. The members of a group share its start and
end; where two members of known length differ, the longer takes part
through a child of it, starting at 0 and as long as the shorter one, so
that nothing is stretched. This is the case of the EDM-alig MIDI file,
which ends after the excerpt (its last note ends 0.05 seconds after the
excerpt's end, and its track one tick later), and of the MusicXML file of
some themes, whose last measure ends after its MIDI export's end of track.

Where MTD's paper states that one file was made from another, the file's
timeline says so (``dcterms:source`` naming the other's timeline): the
SCORE exports derive from the Sibelius file, an EDM encoding's PDF from
its MIDI file, EDM-corr's MIDI file from EDM-orig's, and EDM-alig's MIDI
file from EDM-corr's (the CSV note lists state theirs on their items,
above). The theme's identifiers and its movement
are stated on the timelines nothing is derived from: EDM-orig's MIDI file
and the Sibelius file.

The loader reads what MTD states; it fetches nothing. Track lengths, and
MusicBrainz recording and track IDs, are the caller's to add. The notes
keep their encoding's pitches; ``MidiTransposition`` is stated as a comment
on the excerpt.

Every excerpt keeps the length META states, and MTD's rows are read as
they are. A note's Projection lies on the excerpt when its row's second
does and, for a note ending last, its end as well; otherwise on the CD
track, at ``StartTime`` plus the row's second, computed exactly from the
decimals, unless that lies before the track's start: then the note has
no Projection and no claim. No row is clamped or shifted, and the end
is read as written, also one before its onset.
:attr:`MtdLoader.rows_outside_excerpt` lists the rows whose second lies
outside the excerpt, :attr:`MtdLoader.rows_outside_track` those lying
before the track's start as well.

Matchstamps of the bundle :meth:`MtdLoader.create_bundle` returns raise
:exc:`~timetoalign.timelines.UnknownLengthError`, at every claim: the
EDM-orig, EDM-corr and SCORE groups each hold a member of unknown length
(a PDF or the Sibelius file), a group converts no position while a
member's length is unknown, and every claim reaches one of them (the
alignment's claims through the EDM-corr MIDI file); ``within=`` does not
avoid it. The EDM-alig group (the excerpt and the MIDI file, each whole
or through its child) holds members of known length only and converts
positions between them. The claims are read through
``get_field(MatchClaim)`` or the bundle's MatchClaim table, and
matchstamps through a bundle holding the timelines and claims without the
groups.
"""

from __future__ import annotations

import csv
import io
import json
import logging
import re
from collections.abc import Hashable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from fractions import Fraction
from typing import TYPE_CHECKING, Any, ClassVar, NamedTuple

import numpy as np
import pyarrow as pa
import pyarrow.compute as pc
from typing_extensions import Self

from timetoalign.alignment.claims import MatchClaim, MatchClaimField
from timetoalign.core import (
    Coordinate,
    Duration,
    EventReference,
    NumberType,
    Provenance,
    TimeUnit,
)
from timetoalign.core.events import MidiNote
from timetoalign.core.fields import SemanticField
from timetoalign.core.ids import GROUP_PREFIX, minting_from, seed_from
from timetoalign.core.time import express_as
from timetoalign.display.html import code
from timetoalign.loader._source_log import log_for_source
from timetoalign.loader._sources import (
    Source,
    SourceLike,
    as_directory,
    as_source,
    describe_source,
    find_sources,
    join_source,
    source_record,
)
from timetoalign.loader.base import LOCATOR, PARSE_ID, AlignmentLoader, locate
from timetoalign.maps.convenience import QuartersToTicks, TicksToQuarters
from timetoalign.storage.events import mint_event_ids
from timetoalign.timelines.factory import mint_timeline_id
from timetoalign.timelines.groups import TimelineGroup
from timetoalign.timelines.types import (
    ContinuousGraphicalTimeline,
    ContinuousLogicalTimeline,
    ContinuousPhysicalTimeline,
    DiscreteLogicalTimeline,
)

if TYPE_CHECKING:
    from timetoalign.alignment.bundle import AlignmentBundle
    from timetoalign.loader.midi import ScoreMidiLoader
    from timetoalign.storage import Parse
    from timetoalign.timelines.base import Timeline


_logger = logging.getLogger(__name__)

# region Constants

#: The paper describing the dataset, the basis of every statement and claim.
MTD_DOI = "https://doi.org/10.5334/tismir.68"

#: The release of the MTD whose layout the loader reads, as provenance names
#: it (the archive states no version of its own).
MTD_VERSION = "MTD 1.0.0"

#: The archive of that release, which every file a timeline names is part of.
MTD_ARCHIVE_URL = "https://www.audiolabs-erlangen.de/resources/MIR/MTD/MTD_1.0.0.zip"

#: The folder of the theme encoding whose quarter notes the alignment counts.
DEFAULT_THEME_MIDI = "data_EDM-corr_MID"

#: The MIDI folders the alignment can be matched against, with how a message
#: names the encoding.
THEME_MIDI_FOLDERS: dict[str, str] = {
    "data_EDM-corr_MID": "MTD's corrected EDM encoding of the theme",
    "data_SCORE_MID": "MTD's encoding of the engraved theme",
}

#: The copyright status of a commercial recording (rightsstatements.org).
IN_COPYRIGHT = "http://rightsstatements.org/vocab/InC/1.0/"

#: COAR access right of a recording identified but not shared.
METADATA_ONLY_ACCESS = "http://purl.org/coar/access_right/c_14cb"

_MUSICBRAINZ_RELEASE = "http://musicbrainz.org/release/"

#: ``mm:ss`` with optional decimals, as ``StartTime`` / ``EndTime`` write it.
_TIME = re.compile(r"(\d+):(\d{2}(?:\.\d+)?)")

#: A theme file's stem: ``MTD<id>_<ComposerID>_<WorkID>``.
_STEM = re.compile(r"(MTD[^_]+)_.+")


@dataclass(frozen=True)
class MtdFile:
    """One file MTD ships per theme, as the loader reads it.

    Attributes:
        folder: Its folder in ``MTD/`` (``data_SCORE_XML``).
        extension: Its file name extension (``xml``).
        encoding: The encoding it is part of: ``EDM-orig``, ``EDM-corr``,
            ``SCORE`` or ``EDM-alig``; ``excerpt`` for the recording.
        kind: What the file is: ``MIDI``, ``CSV``, ``PDF``, ``MusicXML``,
            ``Sibelius`` or ``WAV``.
    """

    folder: str
    extension: str
    encoding: str
    kind: str

    @property
    def label(self) -> str:
        """The file as names say it: ``SCORE MusicXML``; the WAV ``excerpt``."""
        return self.encoding if self.kind == "WAV" else f"{self.encoding} {self.kind}"

    def member(self, stem: str) -> str:
        """The file of the theme *stem*, relative to ``MTD/``."""
        return f"{self.folder}/{stem}.{self.extension}"


#: The excerpt's recording, a child of its CD track.
EXCERPT_FILE = MtdFile("data_AUDIO", "wav", "excerpt", "WAV")

#: The nine files of a theme beside META, the alignment, the excerpt and
#: the CSV note lists, in the order :meth:`MtdLoader.create_timelines`
#: returns their timelines: encoding by encoding, as :data:`ENCODINGS`
#: orders them.
THEME_FILES: tuple[MtdFile, ...] = (
    MtdFile("data_EDM-orig_MID", "mid", "EDM-orig", "MIDI"),
    MtdFile("data_EDM-orig_IMG", "pdf", "EDM-orig", "PDF"),
    MtdFile("data_EDM-corr_MID", "mid", "EDM-corr", "MIDI"),
    MtdFile("data_EDM-corr_IMG", "pdf", "EDM-corr", "PDF"),
    MtdFile("data_SCORE_SIB", "sib", "SCORE", "Sibelius"),
    MtdFile("data_SCORE_XML", "xml", "SCORE", "MusicXML"),
    MtdFile("data_SCORE_MID", "mid", "SCORE", "MIDI"),
    MtdFile("data_SCORE_IMG", "pdf", "SCORE", "PDF"),
    MtdFile("data_EDM-alig_MID", "mid", "EDM-alig", "MIDI"),
)

#: The four CSV note lists of a theme, whose notes are events on the
#: timeline of the file each describes (:data:`NOTES_ON`), in the order
#: their notes' IDs are minted.
NOTE_LISTS: tuple[MtdFile, ...] = (
    MtdFile("data_EDM-orig_CSV", "csv", "EDM-orig", "CSV"),
    MtdFile("data_EDM-corr_CSV", "csv", "EDM-corr", "CSV"),
    MtdFile("data_SCORE_CSV", "csv", "SCORE", "CSV"),
    MtdFile("data_EDM-alig_CSV", "csv", "EDM-alig", "CSV"),
)

#: The files by label.
_BY_LABEL: dict[str, MtdFile] = {
    file.label: file for file in (EXCERPT_FILE, *THEME_FILES, *NOTE_LISTS)
}

#: The timeline holding each note list's notes, by the labels of both: the
#: MIDI file an EDM or SCORE list describes, the excerpt EDM-alig's.
NOTES_ON: dict[str, str] = {
    "EDM-orig CSV": "EDM-orig MIDI",
    "EDM-corr CSV": "EDM-corr MIDI",
    "SCORE CSV": "SCORE MIDI",
    "EDM-alig CSV": EXCERPT_FILE.label,
}

#: The header of a CSV note list, its cells unquoted.
_NOTE_LIST_HEADER = ["Start", "Duration", "Pitch"]

#: The encodings, in the order of a theme's groups; the EDM-alig group holds
#: the excerpt first, then EDM-alig's MIDI file.
ENCODINGS: tuple[str, ...] = ("EDM-orig", "EDM-corr", "SCORE", "EDM-alig")

#: The axis of each kind of file: timeline class, unit, number type.
_AXES: dict[str, tuple[type[Timeline], TimeUnit, NumberType]] = {
    "MIDI": (DiscreteLogicalTimeline, TimeUnit.ticks, NumberType.int),
    "MusicXML": (ContinuousLogicalTimeline, TimeUnit.quarters, NumberType.fraction),
    "Sibelius": (ContinuousLogicalTimeline, TimeUnit.quarters, NumberType.fraction),
    "WAV": (ContinuousPhysicalTimeline, TimeUnit.seconds, NumberType.float),
    "PDF": (ContinuousGraphicalTimeline, TimeUnit.points, NumberType.float),
}

#: The axis of a CD track: unit, number type.
_TRACK_AXIS: tuple[TimeUnit, NumberType] = (TimeUnit.seconds, NumberType.float)

_SCORE_EXPORT = "exported from the Sibelius file, as MTD's paper states"
_EDM_RENDERING = "made from the encoding's MIDI file, as MTD's paper states"

#: Which file each file was made from, by label, and the statement of MTD's
#: paper saying so; no other relation between encodings is stated.
_DERIVED_FROM: dict[str, tuple[str, str]] = {
    "SCORE MusicXML": ("SCORE Sibelius", _SCORE_EXPORT),
    "SCORE MIDI": ("SCORE Sibelius", _SCORE_EXPORT),
    "SCORE PDF": ("SCORE Sibelius", _SCORE_EXPORT),
    "EDM-orig PDF": ("EDM-orig MIDI", _EDM_RENDERING),
    "EDM-corr MIDI": (
        "EDM-orig MIDI",
        "MTD's correction of the EDM encoding, as MTD's paper states",
    ),
    "EDM-corr PDF": ("EDM-corr MIDI", _EDM_RENDERING),
    "EDM-alig MIDI": (
        "EDM-corr MIDI",
        "aligned to the excerpt by data_ALIGNMENT, as MTD's paper states",
    ),
}

#: Which file each CSV note list was made from, by label, and the statement
#: of MTD's paper saying so: stated on the list's item.
_NOTE_LIST_FROM: dict[str, tuple[str, str]] = {
    "EDM-orig CSV": ("EDM-orig MIDI", _EDM_RENDERING),
    "EDM-corr CSV": ("EDM-corr MIDI", _EDM_RENDERING),
    "SCORE CSV": ("SCORE Sibelius", _SCORE_EXPORT),
    "EDM-alig CSV": (
        "EDM-corr MIDI",
        "aligned to the excerpt by data_ALIGNMENT, as MTD's paper states",
    ),
}

#: The timelines stating the theme's identifiers and movement: those no
#: other file is derived from.
_THEME_STATED_ON: tuple[str, ...] = ("EDM-orig MIDI", "SCORE Sibelius")

#: The pairs of a theme's MIDI files whose notes
#: :meth:`MtdLoader.create_encoding_claims` joins, by encoding, in the order
#: of its fields.
ENCODING_PAIRS: tuple[tuple[str, str], ...] = (
    ("EDM-orig", "EDM-corr"),
    ("EDM-corr", "EDM-alig"),
)

#: The pairs of group members whose known lengths are compared; the longer
#: takes part through a child as long as the shorter.
_COMPARED: tuple[tuple[str, str], ...] = (
    ("excerpt", "EDM-alig MIDI"),
    ("SCORE MusicXML", "SCORE MIDI"),
)

# endregion


# region Parsed data


class RowOutsideExcerpt(NamedTuple):
    """An alignment row whose second lies outside its excerpt.

    The element of :attr:`MtdLoader.rows_outside_excerpt` (its notes'
    Projections lie on the CD track) and of
    :attr:`MtdLoader.rows_outside_track` (they have none).

    Attributes:
        theme: The theme's MTD ID (``MTD0807``).
        row: The row's place among the alignment file's data rows, counted
            from 0, the header ``"MID";"WAV"`` and empty lines not counted
            (as a locator ``row`` step counts it), so it is the file's line
            number less one only where the file holds no empty line.
        quarters: The quarters the row writes (``MID``), the exact value
            of its decimal.
        seconds: The second the row writes (``WAV``), the exact value of
            its decimal.
    """

    theme: str
    row: int
    quarters: Fraction
    seconds: Fraction


class EncodingPairing(NamedTuple):
    """How the notes of two of a theme's MIDI files were paired.

    The element of :attr:`MtdLoader.encoding_pairings`, one per theme and
    pair of :data:`ENCODING_PAIRS`, also where no note was paired (then
    :meth:`MtdLoader.create_encoding_claims` gives no field for it).

    Attributes:
        theme: The theme's MTD ID (``MTD0807``).
        first: The encoding of the first file (``EDM-orig``).
        second: The encoding of the second file (``EDM-corr``).
        claims: The notes paired, one MatchClaim each.
        alone_first: The notes of the first file without a partner.
        alone_second: The notes of the second file without a partner.
    """

    theme: str
    first: str
    second: str
    claims: int
    alone_first: int
    alone_second: int


class _Notes(NamedTuple):
    """A MIDI file's notes sorted by onset and MIDI pitch (stable), on its ticks."""

    ids: list[str]
    starts: list[int]
    durations: list[int]
    pitches: list[int]


@dataclass(frozen=True)
class _Pairing:
    """The notes of two of a theme's MIDI files as paired.

    ``timelines`` the two files' timeline IDs, ``notes`` their sorted notes,
    ``pairs`` the index pairs into them, ``method`` how they were found, as
    the claims' provenance note says it.
    """

    theme: str
    first: str
    second: str
    timelines: tuple[str, str]
    notes: tuple[_Notes, _Notes]
    pairs: tuple[tuple[int, int], ...]
    method: str

    @property
    def counted(self) -> EncodingPairing:
        """The counts of the pairing."""
        n = len(self.pairs)
        return EncodingPairing(
            self.theme,
            self.first,
            self.second,
            n,
            len(self.notes[0].ids) - n,
            len(self.notes[1].ids) - n,
        )

    @property
    def note(self) -> str:
        """The claims' provenance note."""
        counted = self.counted
        return (
            f"{self.theme}, {self.first} MIDI and {self.second} MIDI: {self.method}; "
            f"{counted.claims} pairs, {counted.alone_first} of {self.first}'s "
            f"{len(self.notes[0].ids)} notes and {counted.alone_second} of "
            f"{self.second}'s {len(self.notes[1].ids)} notes without a partner"
        )


@dataclass(frozen=True)
class _File:
    """One file of a theme as the loader holds it after ``load``.

    ``length`` is the file's extent on its axis (``None`` when the file
    states none). A MIDI file's ``midi`` is the
    :class:`~timetoalign.loader.midi.ScoreMidiLoader` that read it, which
    builds its timeline on ticks, as long as its end of track and locked,
    with the C-Maps the file states; ``length`` is that end of track,
    ``ppq`` its ticks per quarter, and ``cmap`` its ticks → quarters C-Map
    as the MIDI loader states it, attached nowhere: it gives the file's
    extent in quarters and places extents on the ticks. A file read for its
    length alone (the MusicXML file) keeps its ``parse``, which the
    file's timeline holds though it holds no event.
    """

    file: MtdFile
    id: str
    length: Fraction | float | int | None
    ppq: int | None = None
    midi: ScoreMidiLoader | None = None
    cmap: TicksToQuarters | None = None
    parse: Parse | None = None

    @property
    def to_ticks(self) -> QuartersToTicks:
        """The inverse of :attr:`cmap`: quarters → the MIDI file's ticks.

        It places a value on the ticks and is attached nowhere, so it is
        built under a minter of its own and draws no ID from the loader's.
        """
        assert self.cmap is not None
        with minting_from(0):
            return self.cmap.inverse()

    @property
    def quarters(self) -> Fraction | None:
        """A MIDI file's extent in quarters, through its C-Map."""
        if self.cmap is None or self.length is None:
            return None
        return Fraction(self.cmap(self.length))


@dataclass(frozen=True)
class _NoteList:
    """One CSV note list of a theme as the loader holds it after ``load``.

    ``on`` is the label of the timeline holding its notes
    (:data:`NOTES_ON`); ``ids`` the notes' IDs, minted at ``load``;
    ``starts`` and ``durations`` the seconds each row writes, the floats of
    its decimals; ``pitches`` its MIDI pitches; ``on_track`` per note
    whether it lies on the CD track rather than the excerpt (an EDM-alig
    note starting before the excerpt or ending after it; always False for
    a list on a MIDI file); ``track_starts`` per note its start on the CD
    track, ``StartTime`` plus its second, exact (``None`` for a note not
    on the track); ``parse`` the parse of the file.
    """

    file: MtdFile
    on: str
    ids: tuple[str, ...]
    starts: tuple[float, ...]
    durations: tuple[float, ...]
    pitches: tuple[int, ...]
    on_track: tuple[bool, ...]
    track_starts: tuple[Fraction | None, ...]
    parse: Parse


@dataclass(frozen=True)
class _Part:
    """The child through which the longer of two group members takes part.

    ``whole`` is the label of the member it is a child of, ``covers`` the
    label of the shorter member whose span it covers.
    """

    whole: str
    covers: str
    id: str
    length: Fraction | float


@dataclass(frozen=True)
class _Projected:
    """A theme's Projections of the notes of its MIDI file, on excerpt or track.

    One per claim, in the order of the claims: ``ids`` the Projections'
    IDs, ``timelines`` the timeline holding each (the excerpt or its CD
    track), ``notes`` the IDs of the notes they stand for on the timeline
    ``of``, ``starts`` and ``ends`` their seconds in the number type of
    the timeline holding them (an end only for the notes ending last,
    ``None`` otherwise), ``rows`` the data rows of the alignment file they
    were read from (counted from 0). ``parse`` is the parse of that file,
    which the Projections name.
    """

    of: str
    ids: tuple[str, ...]
    timelines: tuple[str, ...]
    notes: tuple[str, ...]
    starts: tuple[int | float | Fraction, ...]
    ends: tuple[int | float | Fraction | None, ...]
    rows: tuple[int, ...]
    parse: Parse


class _PlacedNote(NamedTuple):
    """A note's Projection as placed.

    ``note`` the note's place among the notes of its MIDI file (counted
    from 0), ``row`` the data row of its onset (counted from 0), ``tick``
    that onset, ``on_track`` whether the Projection lies on the CD track
    rather than the excerpt, ``start`` the row's second on that timeline,
    exact; ``end`` the last row's second on that timeline, exact, for a
    note ending last, ``None`` for every other note.
    """

    note: int
    row: int
    tick: int
    on_track: bool
    start: Fraction
    end: Fraction | None


@dataclass(frozen=True)
class _Theme:
    """One theme as the loader holds it after ``load``.

    ``placed`` are the notes' Projections, as placed, in the order of the
    claims; ``outside`` the rows outside the excerpt, ``outside_track``
    those outside the CD track as well; ``alignment`` the parse of the
    alignment file; ``note_lists`` the CSV note lists, in the order of
    :data:`NOTE_LISTS`.
    """

    stem: str
    meta: dict[str, str]
    start: Decimal
    end: Decimal
    files: dict[str, _File]
    parts: tuple[_Part, ...]
    group_ids: dict[str, str]
    claimed: str
    placed: tuple[_PlacedNote, ...]
    outside: tuple[RowOutsideExcerpt, ...]
    outside_track: tuple[RowOutsideExcerpt, ...]
    alignment: Parse
    note_lists: tuple[_NoteList, ...]

    @property
    def movement(self) -> str:
        """The movement, ``<ComposerID>_<WorkID>``."""
        return f"{self.meta['ComposerID']}_{self.meta['WorkID']}"

    @property
    def track(self) -> tuple[str, str, str]:
        """The CD track: MusicBrainz release, disc and track as MTD names them."""
        return (self.meta["MusicBrainzID"], self.meta["NameCD"], self.meta["NameTrack"])

    @property
    def name(self) -> str:
        """The theme as names say it: ``B689 (MTD 0807)``."""
        return f"{self.meta['BMID']} (MTD {self.meta['MTDID']})"

    @property
    def excerpt(self) -> _File:
        """The excerpt."""
        return self.files[EXCERPT_FILE.label]

    def part_of(self, label: str) -> _Part | None:
        """The child through which the member *label* takes part, if any."""
        return next((part for part in self.parts if part.whole == label), None)


def _seconds(text: str, field: str, stem: str) -> Decimal:
    """The seconds a ``mm:ss.s`` string of META writes, as an exact decimal.

    Raises:
        ValueError: If *text* is not of that form.
    """
    match = _TIME.fullmatch(text.strip())
    if match is None:
        raise ValueError(
            f"{field} {text!r} of MTD theme {stem} is not a time written mm:ss or mm:ss.s"
        )
    return Decimal(match.group(1)) * 60 + Decimal(match.group(2))


def _mtd_id(stem: str) -> str:
    """The MTD ID a theme's file name starts with: ``MTD0807`` of ``MTD0807_Beethoven_…``."""
    return stem.split("_", 1)[0]


def _movement_label(movement: str) -> str:
    """``Beethoven_Op002No1-01`` as a person reads it: ``Beethoven Op002No1-01``."""
    return movement.replace("_", " ", 1)


def _movements_label(movements: Iterable[str]) -> str:
    """Movements as a person reads them: ``A``, ``A and B``, ``A, B and C``."""
    labels = [_movement_label(movement) for movement in dict.fromkeys(movements)]
    if len(labels) == 1:
        return labels[0]
    return f"{', '.join(labels[:-1])} and {labels[-1]}"


def _number_or_text(text: str) -> str:
    """A disc or track number as a person reads it: ``049`` → ``49``, ``Track01`` → ``1``."""
    digits = text.removeprefix("Track")
    return str(int(digits)) if digits.isdigit() else text


def _identifier(scheme: str, value: str) -> dict[str, Any]:
    """An identifier node in MeLODy's form, its scheme as label."""
    return {
        "type": ["melod:Identifier"],
        "rdfs:label": [scheme],
        "owl:hasValue": [value],
    }


def _item(member: str) -> dict[str, Any]:
    """The item a timeline is exemplified by: *member* of the MTD archive."""
    return {
        "type": ["melod:Item"],
        "label": f"MTD/{member}",
        "schema:isPartOf": [{"id": MTD_ARCHIVE_URL}],
    }


def _transposition(text: str) -> str:
    """MTD's ``MidiTransposition`` as the excerpt's comment states it."""
    unit = "semitone" if text.strip().lstrip("+-") == "1" else "semitones"
    return (
        f"MTD's MidiTransposition: {text.strip()} {unit}, the recording against "
        "the symbolic encodings"
    )


# endregion


# region MtdLoader


class MtdLoader(AlignmentLoader):
    """Load themes of the Musical Theme Dataset as one AlignmentBundle.

    The loader reads the MTD archive in place (its path, or a
    ``zipfile.Path`` of it) or an extracted copy (the folder holding
    ``MTD/``, or ``MTD/`` itself), the movements or themes selected only.
    Per CD track it makes a seconds timeline with an excerpt child per
    theme; per theme a timeline per file of :data:`THEME_FILES`, each naming
    its file, grouped by encoding (:data:`ENCODINGS`, the excerpt with
    EDM-alig); the notes of each CSV note list (:data:`NOTE_LISTS`) as
    ``MidiNote`` events on the timeline of the file it describes
    (:data:`NOTES_ON`); and per alignment row but the last, for each note at that
    onset of the EDM-corr MIDI timeline, a Projection of the note at the
    row's second, on the excerpt or, outside it, on the CD track, and a
    MatchClaim from the note to it; the Projections of the notes ending
    last end at the last row's second.

    The notes keep their encoding's pitches; MTD's ``MidiTransposition``
    between the encodings and the recording is a comment on the excerpt.
    :attr:`rows_outside_excerpt` lists the rows whose second lies outside
    the excerpt, :attr:`rows_outside_track` those before the track's start,
    which have no Projection and no claim; which Projections lie on the
    track the module's placement rule says.

    The EDM-orig, EDM-corr and SCORE groups each hold a member of unknown
    length (a PDF or the Sibelius file), so every matchstamp of the bundle
    :meth:`create_bundle` returns raises
    :exc:`~timetoalign.timelines.UnknownLengthError`; the claims are read
    through ``get_field(MatchClaim)`` or the bundle's MatchClaim table, and
    matchstamps through a bundle holding the timelines and claims without
    the groups. The EDM-alig group converts positions between its members.

    **Usage follows the standard loader two-phase pattern:**

    1. ``loader.load(source, movements=..., themes=...)`` — read the
       selected themes.
    2. ``loader.create_bundle(track_lengths=...)`` — assemble the
       AlignmentBundle; ``create_timelines()`` / ``create_timeline(uid)``
       give the timelines alone, ``create_groups(timelines)`` their groups,
       ``create_encoding_claims()`` the claims between each theme's
       EDM-orig and EDM-corr, and EDM-corr and EDM-alig MIDI files (none
       between EDM-corr and SCORE, which MTD's own build states).

    Every ID is minted at ``load`` from the bytes of every file of the
    themes read, so a fresh loader reading the same themes mints the same
    IDs, from the archive and from an extracted folder alike. The
    Projections' IDs are among them: every excerpt :meth:`create_timelines`
    or :meth:`create_bundle` makes holds its Projections under the IDs the
    claims of ``get_field(MatchClaim)`` name.

    A loader reads one source; ``clear()`` before reading another.
    """

    _single_source: ClassVar[bool] = True

    def __init__(self, *, seed: int | None = None) -> None:
        super().__init__(seed=seed)
        self._themes: list[_Theme] = []
        self._track_ids: dict[tuple[str, str, str], str] = {}
        self._theme_midi: str = DEFAULT_THEME_MIDI
        self._claim_field: MatchClaimField | None = None
        self._projected: dict[str, _Projected] = {}
        self._pairings: list[_Pairing] = []

    # region Abstract-method satisfaction

    def _load_source(self, source: Source) -> Any:
        """Not used: the MTD is read through :meth:`load`, theme by theme."""
        raise NotImplementedError(
            "MtdLoader reads the MTD through load(source, movements=..., themes=...); "
            "per-source loading is not used."
        )

    # endregion

    # region Loading

    def load(
        self,
        *sources: SourceLike,
        movements: Iterable[str] | None = None,
        themes: Iterable[str] | None = None,
        theme_midi: str = DEFAULT_THEME_MIDI,
    ) -> Self:
        """Read the selected themes of the MTD.

        Without a selection every theme is read. A theme is selected when
        its movement (``<ComposerID>_<WorkID>`` as its META file states
        them, e.g. ``Beethoven_Op002No1-01``) is among *movements* or its
        MTD ID (the file name's ``MTD0807``) among *themes*. The META files
        of every theme are read to find the movements; the other files only
        of the themes selected, each of which must hold all sixteen.

        The four MIDI files are read with
        :class:`~timetoalign.loader.midi.ScoreMidiLoader` (``parser="mido"``):
        their notes and their end of track. The MusicXML file is read with
        :class:`~timetoalign.loader.score.PartituraLoader`, which reads a
        measure's length exactly from the file's divisions: the end of its
        last measure is the sum of the lengths of its measures; its parse of
        the file, with the messages given while it was read (its floating
        measures), is this loader's, and the MusicXML file's timeline holds
        it, though it holds no event. Each CSV note list is read by this
        loader, its parse this loader's: its rows as the module says, the
        header ``Start;Duration;Pitch`` quoted or not; where an EDM or
        SCORE list holds other notes than the MIDI file it describes
        (another number, or other MIDI pitches), its parse's log says so.
        The PDFs, the Sibelius file and the WAV are named, not parsed:
        their bytes enter the seed of the IDs only.

        Each alignment row but the last is matched to the onset it writes
        in the MIDI file of *theme_midi*: the onset within half a tick of
        the row's five-decimal quarters (``6.66667`` is ``20/3``) times the
        file's ticks per quarter, compared exactly, so a row lying exactly
        half-way between two onsets meets both and is refused. The last row
        is checked to be the end of the last note within half a tick. Each
        note at an onset gives a Projection and a claim from the note to
        it, placed as the module says: on the excerpt at the row's second,
        or on the CD track at ``StartTime`` plus it, a note ending last
        ending at the last row's second; a row before the track's start
        gives neither (:attr:`rows_outside_track`).

        :meth:`from_file` passes *movements*, *themes* and *theme_midi* to
        this method and ``seed`` to the constructor.

        Args:
            *sources: One source: the MTD archive (a path, or a
                ``zipfile.Path`` of it), the folder holding ``MTD/``, or
                ``MTD/`` itself.
            movements: Movements to read, ``<ComposerID>_<WorkID>``.
            themes: Themes to read, by MTD ID (``MTD0807``).
            theme_midi: The MIDI folder the alignment is matched against,
                one of :data:`THEME_MIDI_FOLDERS`; by default
                ``data_EDM-corr_MID``, whose quarter notes the alignment
                counts. The claims and Projections name the notes of that
                file's timeline.

        Returns:
            Self, for method chaining.

        Raises:
            FileNotFoundError: If *source* holds no ``MTD/data_META`` folder,
                or a selected theme lacks one of its files (every missing
                file is named).
            KeyError: If a movement or MTD ID asked for is not in *source*.
            ValueError: If *theme_midi* is no theme encoding folder; if not
                one source is given, or the loader holds one already; if a
                time of META is not ``mm:ss.s`` or the excerpt ends before
                it starts; if a MIDI file states no ticks per quarter; if an
                alignment row meets no onset of the MIDI file matched
                against, or its last row is not the end of the last note; if
                two themes of one CD track name different performers; if a
                CSV note list does not start with its header, or a row of it
                is not two seconds and a MIDI pitch; if an EDM-alig note
                outside its excerpt starts before its CD track.
        """
        if theme_midi not in THEME_MIDI_FOLDERS:
            raise ValueError(
                f"theme_midi {theme_midi!r} is no theme encoding folder of the MTD. "
                f"Available: {list(THEME_MIDI_FOLDERS)}"
            )
        self._refuse_further_source(*sources)
        held = as_source(sources[0])
        root = self._mtd_folder(held)
        metas = self._read_metas(root)
        selected = self._select(metas, movements, themes, held)

        members: list[Source] = []
        for stem in selected:
            members += [
                join_source(root, f"data_META/{stem}.json"),
                join_source(root, f"data_ALIGNMENT/{stem}.csv"),
                join_source(root, EXCERPT_FILE.member(stem)),
            ]
            members += [
                join_source(root, file.member(stem))
                for file in (*THEME_FILES, *NOTE_LISTS)
            ]
        missing = [
            describe_source(member) for member in members if not member.is_file()
        ]
        if missing:
            raise FileNotFoundError(f"MTD files missing: {missing}")
        self._start_minter(theme_midi, *members)

        self._theme_midi = theme_midi
        self._themes = [self._read_theme(root, stem, metas[stem]) for stem in selected]
        self._track_ids = {}
        for theme in self._themes:
            if theme.track not in self._track_ids:
                self._track_ids[theme.track] = mint_timeline_id(
                    _TRACK_AXIS[0], self._id_minter
                )
        self._refuse_two_performers()
        self._claim_field = self._build_claim_field()
        self._pairings = [
            pairing for theme in self._themes for pairing in _pair_encodings(theme)
        ]
        self._sources = [held]
        self._source_metadata = [
            {
                **source_record(held),
                "themes": [_mtd_id(stem) for stem in selected],
                "theme_midi": theme_midi,
                "loaded_at": datetime.now(timezone.utc).isoformat(),
            }
        ]
        return self

    @staticmethod
    def _mtd_folder(source: Source) -> Source:
        """The ``MTD/`` folder of *source*: archive, folder holding it, or itself.

        Raises:
            FileNotFoundError: If *source* holds no ``MTD/data_META``.
        """
        folder = as_directory(source)
        for candidate in (join_source(folder, "MTD"), folder):
            if join_source(candidate, "data_META").is_dir():
                return candidate
        raise FileNotFoundError(
            f"{describe_source(source)} holds no MTD/data_META folder: neither an MTD "
            "archive, nor a folder holding MTD/, nor MTD/ itself."
        )

    @staticmethod
    def _read_metas(root: Source) -> dict[str, dict[str, str]]:
        """Every theme's META file, by stem."""
        metas: dict[str, dict[str, str]] = {}
        for member in find_sources(join_source(root, "data_META"), "*.json"):
            stem = member.name.removesuffix(".json")
            if _STEM.fullmatch(stem) is None:
                continue
            with member.open("rb") as handle:
                metas[stem] = json.load(handle)
        return metas

    @staticmethod
    def _select(
        metas: Mapping[str, Mapping[str, str]],
        movements: Iterable[str] | None,
        themes: Iterable[str] | None,
        source: Source,
    ) -> list[str]:
        """The stems of the themes selected, in file-name order.

        Raises:
            KeyError: If a movement or MTD ID asked for is not in *metas*.
        """
        if movements is None and themes is None:
            return sorted(metas)
        by_movement: dict[str, list[str]] = {}
        by_id: dict[str, str] = {}
        for stem, meta in metas.items():
            by_movement.setdefault(f"{meta['ComposerID']}_{meta['WorkID']}", []).append(
                stem
            )
            by_id[_mtd_id(stem)] = stem
        wanted_movements = list(movements or ())
        wanted_ids = list(themes or ())
        unknown_movements = [m for m in wanted_movements if m not in by_movement]
        unknown_ids = [i for i in wanted_ids if i not in by_id]
        if unknown_movements or unknown_ids:
            raise KeyError(
                f"{describe_source(source)} holds no "
                + "; no ".join(
                    part
                    for part in (
                        f"movement {unknown_movements}" if unknown_movements else "",
                        f"theme {unknown_ids}" if unknown_ids else "",
                    )
                    if part
                )
                + f". It holds {len(by_movement)} movements (e.g. "
                f"{sorted(by_movement)[:3]}) and {len(by_id)} themes (e.g. "
                f"{sorted(by_id)[:3]})."
            )
        chosen = {
            stem for movement in wanted_movements for stem in by_movement[movement]
        }
        chosen |= {by_id[mtd_id] for mtd_id in wanted_ids}
        return sorted(chosen)

    def _read_theme(self, root: Source, stem: str, meta: dict[str, str]) -> _Theme:
        """Read one theme's files and alignment; mint its IDs.

        The MIDI files are read by their own loaders (:meth:`_read_midi`),
        which mint their notes' IDs. This loader mints, in this order: the
        excerpt, the timelines of :data:`THEME_FILES` (in that order), the
        children through which a longer member takes part (in the order of
        :data:`_COMPARED`), the groups (in the order of :data:`ENCODINGS`),
        the notes of the CSV note lists (one batch, list by list in the
        order of :data:`NOTE_LISTS`, each in its rows' order). The maps of
        the MIDI files' timelines are minted when :meth:`create_timelines`
        builds them.
        """
        start = _seconds(meta["StartTime"], "StartTime", stem)
        end = _seconds(meta["EndTime"], "EndTime", stem)
        if end <= start:
            raise ValueError(
                f"MTD theme {stem} ends ({meta['EndTime']}) before it starts "
                f"({meta['StartTime']})"
            )
        midis = {
            file.label: self._read_midi(
                join_source(root, file.member(stem)), file.member(stem)
            )
            for file in THEME_FILES
            if file.kind == "MIDI"
        }
        score_length, score_parse = self._read_score_length(
            join_source(root, _BY_LABEL["SCORE MusicXML"].member(stem))
        )

        def minted(file: MtdFile) -> str:
            return mint_timeline_id(_AXES[file.kind][1], self._id_minter)

        files = {
            EXCERPT_FILE.label: _File(
                EXCERPT_FILE, minted(EXCERPT_FILE), float(end - start)
            )
        }
        for file in THEME_FILES:
            if file.kind == "MIDI":
                midi = midis[file.label]
                files[file.label] = _File(
                    file,
                    minted(file),
                    midi.end_of_track,
                    midi.ticks_per_beat,
                    midi,
                    _quarters_map(midi),
                )
            elif file.kind == "MusicXML":
                files[file.label] = _File(
                    file, minted(file), score_length, parse=score_parse
                )
            else:
                files[file.label] = _File(file, minted(file), None)

        # Exact extents, in quarters or seconds (EDM-alig's quarters are the
        # excerpt's seconds): the excerpt's as META writes its decimals,
        # never its float; a MIDI file's through its C-Map. They decide
        # which member is longer, and the child of the longer takes the
        # shorter's exact extent on the longer's axis: a MIDI file's in
        # ticks through the C-Map, the excerpt's in its float (2.8 seconds
        # is 1344 ticks at 480 per quarter, never the float's dyadic).
        extents: dict[str, Fraction | None] = {
            label: (
                held.quarters
                if held.midi is not None
                else None if held.length is None else Fraction(held.length)
            )
            for label, held in files.items()
        }
        extents[EXCERPT_FILE.label] = Fraction(end - start)
        parts: list[_Part] = []
        for first, second in _COMPARED:
            one, other = extents[first], extents[second]
            if one is None or other is None or one == other:
                continue
            longer, shorter = (first, second) if one > other else (second, first)
            whole = files[longer]
            parts.append(
                _Part(
                    whole=longer,
                    covers=shorter,
                    id=mint_timeline_id(_AXES[whole.file.kind][1], self._id_minter),
                    length=_span(whole, min(one, other)),
                )
            )
        group_ids = {
            encoding: self._id_minter.mint(GROUP_PREFIX) for encoding in ENCODINGS
        }
        read = [
            self._read_note_list(
                join_source(root, file.member(stem)),
                file.member(stem),
                files[NOTES_ON[file.label]].midi,
                _BY_LABEL[NOTES_ON[file.label]].member(stem),
            )
            for file in NOTE_LISTS
        ]
        note_ids: list[str] = (
            mint_event_ids(
                [MidiNote.__name__] * sum(len(rows) for rows, _ in read),
                self._id_minter,
            )
            .to_numpy(zero_copy_only=False)
            .tolist()
        )
        note_lists: list[_NoteList] = []
        first = 0
        for file, (rows, parse) in zip(NOTE_LISTS, read, strict=True):
            starts = tuple(row[0] for row in rows)
            durations = tuple(row[1] for row in rows)
            on = NOTES_ON[file.label]
            on_track, track_starts = (
                _outside_excerpt(
                    starts,
                    durations,
                    Fraction(start),
                    float(end - start),
                    describe_source(join_source(root, file.member(stem))),
                )
                if on == EXCERPT_FILE.label
                else ((False,) * len(rows), (None,) * len(rows))
            )
            note_lists.append(
                _NoteList(
                    file=file,
                    on=on,
                    ids=tuple(note_ids[first:][: len(rows)]),
                    starts=starts,
                    durations=durations,
                    pitches=tuple(row[2] for row in rows),
                    on_track=on_track,
                    track_starts=track_starts,
                    parse=parse,
                )
            )
            first += len(rows)

        claimed = next(
            file.label for file in THEME_FILES if file.folder == self._theme_midi
        )
        alignment = join_source(root, f"data_ALIGNMENT/{stem}.csv")
        placed, outside, outside_track = _placed_notes(
            _mtd_id(stem),
            *self._match_rows(
                self._read_alignment(alignment),
                files[claimed],
                alignment,
                join_source(root, files[claimed].file.member(stem)),
                self._theme_midi,
            ),
            Fraction(start),
            Fraction(end - start),
        )
        return _Theme(
            stem=stem,
            meta=meta,
            start=start,
            end=end,
            files=files,
            parts=tuple(parts),
            group_ids=group_ids,
            claimed=claimed,
            placed=placed,
            outside=outside,
            outside_track=outside_track,
            alignment=self._parse_of(
                alignment, seed=self._member_seed(f"data_ALIGNMENT/{stem}.csv")
            ),
            note_lists=tuple(note_lists),
        )

    def _read_midi(self, midi: Source, member: str) -> ScoreMidiLoader:
        """The :class:`~timetoalign.loader.midi.ScoreMidiLoader` that read a MIDI file.

        The file is read with ``parser="mido"``, which pairs note-ons with
        note-offs on the file's own axis, ticks, and states its end of
        track; the loader mints the notes' IDs from the file, or, where
        this loader was given a ``seed``, from a seed of it and *member*,
        the file's path below ``MTD/`` (``data_EDM-orig_MID/<stem>.mid``),
        so the IDs do not depend on where the dataset lies. The MIDI
        loader's parse of the file is this loader's too.

        Raises:
            ValueError: If the file states no ticks per quarter, or holds a
                note without onset, end or pitch.
        """
        from timetoalign.loader.midi import ScoreMidiLoader

        midi_loader = ScoreMidiLoader(
            parser="mido", seed=self._member_seed(member)
        ).load(midi)
        if not midi_loader.ticks_per_beat or midi_loader.end_of_track is None:
            raise ValueError(f"{describe_source(midi)} states no ticks per quarter")
        table = _notes(midi_loader)
        if any(
            table.column(name).null_count for name in ("start", "end", "midi_pitch")
        ):
            raise ValueError(
                f"{describe_source(midi)} holds a note without onset, end or pitch"
            )
        self._adopt_parses(midi_loader)
        return midi_loader

    def _member_seed(self, member: str) -> int | None:
        """The seed of the file *member*, its path below ``MTD/``: None without a ``seed``.

        Where this loader was given a ``seed``, each file it reads is
        seeded from it and *member*, so that byte-identical files of two
        themes (MTD ships such copies) have two parses, each naming the
        events of its own theme, and their IDs do not depend on where the
        dataset lies.
        """
        return None if self._seed is None else seed_from(self._seed, member)

    def _read_score_length(self, musicxml: Source) -> tuple[Fraction | None, Parse]:
        """The end of the MusicXML file's last measure, in exact quarters, and
        the parse of the file.

        Read with :class:`~timetoalign.loader.score.PartituraLoader`, whose
        timeline's measure map states each measure's actual length from the
        file's divisions; their sum is where the last measure ends. A file
        whose measures leave a length unstated gives ``None``. The
        PartituraLoader's parse of the file, its log holding the messages
        given while the file was read and its measures built (its floating
        measures), is this loader's too, and the file's timeline holds it.
        """
        from timetoalign.loader.score import PartituraLoader

        score_loader = PartituraLoader().load(musicxml)
        timeline = score_loader.create_timeline()
        self._adopt_parses(score_loader)
        parse = self._parse_of(musicxml)
        measure_map = timeline.measure_map
        length = None if measure_map is None else measure_map.total_actual_length
        return (None if length is None else Fraction(length)), parse

    def _read_note_list(
        self,
        source: Source,
        member: str,
        midi: ScoreMidiLoader | None,
        described: str,
    ) -> tuple[list[tuple[float, float, int]], Parse]:
        """The rows of a CSV note list as ``(start, duration, MIDI pitch)``, and its parse.

        Start and duration are the seconds the row writes, the floats of
        its decimals. The header is ``Start;Duration;Pitch``, its cells
        quoted or not (MTD writes both); empty lines are passed over. Read
        in the parse's log: where *midi*, the MIDI file the list describes
        (*described*, its path below ``MTD/``), holds another number of
        notes or other MIDI pitches than the list, the log says so; the
        list is read as it is. The parse is seeded from *member*, the
        list's path below ``MTD/`` (:meth:`_member_seed`).

        Raises:
            ValueError: If the file does not start with the header, or a
                row is not two numbers and an integer.
        """
        self._parse_of(source, seed=self._member_seed(member))
        with self._parse_log(source):
            with source.open("rb") as handle:
                text = io.TextIOWrapper(handle, encoding="utf-8").read()
            lines = list(csv.reader(text.splitlines(), delimiter=";"))
            if not lines or [cell.strip() for cell in lines[0]] != _NOTE_LIST_HEADER:
                raise ValueError(
                    f"{describe_source(source)} does not start with the header "
                    "Start;Duration;Pitch"
                )
            rows: list[tuple[float, float, int]] = []
            for n, row in enumerate(line for line in lines[1:] if line):
                try:
                    if len(row) != 3:
                        raise ValueError(f"{len(row)} cells")
                    rows.append((float(row[0]), float(row[1]), int(row[2])))
                except ValueError as error:
                    raise ValueError(
                        f"Row {n} {';'.join(row)!r} of {describe_source(source)} is not "
                        "Start;Duration;Pitch: two numbers of seconds and a MIDI pitch"
                    ) from error
            if midi is not None:
                notes = _notes(midi)
                # Never null: _read_midi refuses a note without a pitch.
                midi_pitches: list[int] = notes.column("midi_pitch").to_numpy().tolist()
                pitches = sorted(midi_pitches)
                listed = sorted(pitch for _, _, pitch in rows)
                if len(rows) != len(pitches) or listed != pitches:
                    log_for_source(
                        _logger,
                        logging.WARNING,
                        f"The note list holds {len(rows)} notes, MIDI pitches "
                        f"{listed}; the MIDI file it describes, MTD/{described}, "
                        f"holds {len(pitches)}, MIDI pitches {pitches}. The list is "
                        "read as it is.",
                    )
        return rows, self._parse_of(source)

    @staticmethod
    def _read_alignment(alignment: Source) -> list[tuple[str, str]]:
        """The ``(MID, WAV)`` strings of an alignment file, header dropped."""
        with alignment.open("rb") as handle:
            text = io.TextIOWrapper(handle, encoding="utf-8").read()
        lines = list(csv.reader(text.splitlines(), delimiter=";"))
        if not lines or [cell.strip() for cell in lines[0]] != ["MID", "WAV"]:
            raise ValueError(
                f'{describe_source(alignment)} does not start with the header "MID";"WAV"'
            )
        return [(row[0], row[1]) for row in lines[1:] if row]

    @staticmethod
    def _match_rows(
        rows: list[tuple[str, str]],
        midi_file: _File,
        alignment: Source,
        midi: Source,
        theme_midi: str,
    ) -> tuple[
        tuple[tuple[int, Fraction, Fraction], ...],
        tuple[Fraction, Fraction],
        tuple[tuple[int, bool], ...],
    ]:
        """Each row but the last as ``(onset in ticks, quarters, seconds)``, the last row's
        ``(quarters, seconds)``, and each note as ``(onset in ticks, ends last)``.

        Quarters and seconds are the exact decimals the file writes. The
        notes are in the order the MIDI file's loader holds them; a note
        ends last when its end is the latest end of the file, the one the
        last row states (several notes may share it).

        A row's quarters, read as the exact decimal it writes, times the
        file's ticks per quarter (the scalar of its C-Map, unrounded: the
        product is compared, never placed on the ticks) meet the onset
        within half a tick (``|tick - quarters * ppq| <= 1/2``), so a row
        exactly half-way between two onsets meets both. The last row is the
        end of the last note within half a tick.

        Raises:
            ValueError: If a row meets no onset or two, or the last row is
                not the end of the last note; the message names the folder
                the encoding was read from.
        """
        reading = (
            f" The alignment counts the quarters of {DEFAULT_THEME_MIDI}; this theme "
            f"encoding was read from {theme_midi}."
        )
        ppq = midi_file.ppq
        assert ppq is not None and midi_file.midi is not None
        if len(rows) < 2:
            raise ValueError(f"{describe_source(alignment)} holds fewer than two rows")
        notes = _notes(midi_file.midi)
        if not notes.num_rows:
            raise ValueError(f"{describe_source(midi)} holds no note." + reading)
        onsets = np.unique(
            pc.struct_field(notes.column("start"), "numerator").to_numpy()
        )
        matched: list[tuple[int, Fraction, Fraction]] = []
        for mid, wav in rows[:-1]:
            quarters = _decimal(mid, alignment)
            ticks = quarters * ppq
            # |onset - n/d| <= 1/2, in integers.
            near = 2 * np.abs(onsets * ticks.denominator - ticks.numerator)
            hits = onsets[near <= ticks.denominator]
            if len(hits) != 1:
                raise ValueError(
                    f"The alignment row {mid};{wav} of {describe_source(alignment)} meets "
                    f"{len(hits)} onsets of {describe_source(midi)} within half a tick "
                    f"({ppq} ticks per quarter): "
                    f"{[str(Fraction(int(t), ppq)) for t in hits]}." + reading
                )
            matched.append((int(hits[0]), quarters, _decimal(wav, alignment)))
        last_mid, last_wav = rows[-1]
        last_end = pc.max(pc.struct_field(notes.column("end"), "numerator")).as_py()
        last_quarters = _decimal(last_mid, alignment)
        if abs(last_end - last_quarters * ppq) > Fraction(1, 2):
            raise ValueError(
                f"The last alignment row {last_mid} of {describe_source(alignment)} is not "
                f"the end of the last note of {describe_source(midi)}, "
                f"{Fraction(last_end, ppq)} quarters, within half a tick." + reading
            )
        ends_last = pc.equal(
            pc.struct_field(notes.column("end"), "numerator"), last_end
        )
        return (
            tuple(matched),
            (last_quarters, _decimal(last_wav, alignment)),
            tuple(
                zip(
                    pc.struct_field(notes.column("start"), "numerator").to_pylist(),
                    ends_last.to_pylist(),
                    strict=True,
                )
            ),
        )

    def _refuse_two_performers(self) -> None:
        """Refuse two themes of one CD track naming different performers."""
        performers: dict[tuple[str, str, str], tuple[str, str]] = {}
        for theme in self._themes:
            named = performers.setdefault(
                theme.track, (theme.stem, theme.meta["PerformanceID"])
            )
            if named[1] != theme.meta["PerformanceID"]:
                raise ValueError(
                    f"MTD themes {named[0]} and {theme.stem} lie in one CD track {theme.track} "
                    f"but name the performers {named[1]!r} and "
                    f"{theme.meta['PerformanceID']!r}"
                )

    def _build_claim_field(self) -> MatchClaimField:
        """One Projection and one synchronous claim per note at an aligned onset.

        Per theme, each note placed (:func:`_placed_notes`, in the order of
        its onset rows, the notes of one onset in the order the MIDI file's
        loader holds them) gives a Projection of it at its row's second on
        the excerpt or the CD track, in that timeline's number type, a note
        ending last with its end at the last row's second; it is held in
        ``_projected`` until :meth:`create_timelines` adds it to its
        timeline. Each note gives a claim too, from the note, at its onset
        in ticks, to that Projection, at its start. The Projections' IDs are
        minted in one batch, in the order of the claims, before the claims'
        IDs.
        """
        excerpt_unit, excerpt_number_type = _AXES[EXCERPT_FILE.kind][1:]
        track_unit, track_number_type = _TRACK_AXIS
        encoding_ids: list[str] = []
        target_ids: list[str] = []
        note_ids: list[str] = []
        ticks: list[int] = []
        seconds: list[int | float | Fraction] = []
        ends: list[int | float | Fraction | None] = []
        data_rows: list[int] = []
        counts: list[int] = []
        axes: dict[str, tuple[TimeUnit, NumberType]] = {}
        for theme in self._themes:
            encoding = theme.files[theme.claimed]
            excerpt = theme.excerpt
            track = self._track_ids[theme.track]
            assert encoding.midi is not None
            axes[encoding.id] = (TimeUnit.ticks, NumberType.int)
            axes[excerpt.id] = (excerpt_unit, excerpt_number_type)
            axes[track] = (track_unit, track_number_type)
            ids = _notes(encoding.midi).column("id").to_pylist()
            counts.append(len(theme.placed))
            for placed in theme.placed:
                number_type = (
                    track_number_type if placed.on_track else excerpt_number_type
                )
                encoding_ids.append(encoding.id)
                note_ids.append(ids[placed.note])
                ticks.append(placed.tick)
                target_ids.append(track if placed.on_track else excerpt.id)
                seconds.append(express_as(placed.start, number_type))
                ends.append(
                    None if placed.end is None else express_as(placed.end, number_type)
                )
                data_rows.append(placed.row)
        projection_ids: list[str] = (
            mint_event_ids(["Projection"] * len(note_ids), self._id_minter)
            .to_numpy(zero_copy_only=False)
            .tolist()
        )
        self._projected = {}
        end = 0
        for theme, count in zip(self._themes, counts, strict=True):
            first, end = end, end + count
            self._projected[theme.stem] = _Projected(
                of=theme.files[theme.claimed].id,
                ids=tuple(projection_ids[first:end]),
                timelines=tuple(target_ids[first:end]),
                notes=tuple(note_ids[first:end]),
                starts=tuple(seconds[first:end]),
                ends=tuple(ends[first:end]),
                rows=tuple(data_rows[first:end]),
                parse=theme.alignment,
            )
        return MatchClaimField.from_columns(
            encoding_ids,
            target_ids,
            pa.array(note_ids, pa.string()),
            pa.array(projection_ids, pa.string()),
            pa.array(ticks, pa.int64()),
            seconds,
            timelines=axes,
            provenance=Provenance(
                method="imported",
                basis=(MTD_DOI,),
                note=f"{MTD_VERSION} data_ALIGNMENT",
            ),
            minter=self._id_minter,
        )

    # endregion

    # region Field access

    def get_field(
        self,
        selector: type[MatchClaim] | type[SemanticField[Any]],
    ) -> MatchClaimField:
        """Return the field of the themes' MatchClaims.

        Args:
            selector: ``MatchClaim`` or ``MatchClaimField``.

        Raises:
            RuntimeError: If ``load()`` has not been called yet.
            TypeError: If *selector* is neither.
        """
        claims = self._loaded()
        if selector is MatchClaim or selector is MatchClaimField:
            return claims
        name = getattr(selector, "__name__", repr(selector))
        raise TypeError(
            f"MtdLoader.get_field() resolves only MatchClaim / MatchClaimField; got {name}."
        )

    def _loaded(self) -> MatchClaimField:
        """The claim field; refuses a loader that has read nothing."""
        if self._claim_field is None:
            raise RuntimeError("No MTD themes loaded yet. Call load() first.")
        return self._claim_field

    # endregion

    # region Properties

    @property
    def movements(self) -> list[str]:
        """The movements read, ``<ComposerID>_<WorkID>``, in order of their first theme."""
        return list(dict.fromkeys(theme.movement for theme in self._themes))

    @property
    def themes(self) -> list[str]:
        """The MTD IDs of the themes read (``MTD0807``), in file-name order."""
        return [_mtd_id(theme.stem) for theme in self._themes]

    @property
    def tracks(self) -> list[tuple[str, str, str]]:
        """The CD tracks read: ``(MusicBrainzID, NameCD, NameTrack)`` as MTD writes them.

        These are the keys of ``track_lengths`` in :meth:`create_bundle`.
        """
        return list(self._track_ids)

    @property
    def rows_outside_excerpt(self) -> list[RowOutsideExcerpt]:
        """The alignment rows whose second lies outside their excerpt, theme by theme.

        Every row whose second is below 0 or above the excerpt's length
        (``EndTime - StartTime``), the last row (the end of the last note)
        among them where its second lies past the excerpt's end. Their
        notes' Projections and claims lie on the CD track, at ``StartTime``
        plus the row's second, unless the row is among
        :attr:`rows_outside_track`.
        """
        return [row for theme in self._themes for row in theme.outside]

    @property
    def rows_outside_track(self) -> list[RowOutsideExcerpt]:
        """The alignment rows lying before the start of their CD track, theme by theme.

        Every row whose ``StartTime`` plus second is below 0: such a row
        has no Projection and no MatchClaim. Each is in
        :attr:`rows_outside_excerpt` too.
        """
        return [row for theme in self._themes for row in theme.outside_track]

    @property
    def theme_midi(self) -> str:
        """The MIDI folder the alignment was matched against."""
        return self._theme_midi

    @property
    def encoding_pairings(self) -> list[EncodingPairing]:
        """How the notes of each theme's MIDI files were paired, theme by theme.

        One entry per theme and pair of :data:`ENCODING_PAIRS`, in that
        order, also for a pair whose notes found no partner, for which
        :meth:`create_encoding_claims` gives no field.
        """
        return [pairing.counted for pairing in self._pairings]

    # endregion

    # region Domain Object Creation

    def create_bundle(
        self,
        *,
        track_lengths: Mapping[tuple[str, str, str], float | None] | None = None,
        name: str | None = None,
        **kwargs: Any,
    ) -> "AlignmentBundle":
        """Assemble the AlignmentBundle of the themes read.

        The bundle holds every timeline of :meth:`create_timelines` (the CD
        tracks with their excerpts as children, each excerpt holding its
        Projections and EDM-alig's CSV notes, each track the Projections of
        rows outside its excerpts and the CSV notes outside them, then each
        theme's file timelines, a MIDI file's holding its CSV notes), every
        group of
        :meth:`create_groups` over them, the MatchClaims of the
        alignments, columnar, each from a note to its Projection, and those
        of :meth:`create_encoding_claims` between each theme's EDM-orig and
        EDM-corr, and EDM-corr and EDM-alig MIDI files; the loader makes
        none between EDM-corr and SCORE, which MTD's own build states.

        Note:
            Every claim reaches a group holding a member of unknown length
            (the EDM-orig, EDM-corr and SCORE groups), so every
            matchstamp of this bundle raises
            :exc:`~timetoalign.timelines.UnknownLengthError`, ``within=``
            or not. The claims are read through ``get_field(MatchClaim)``
            or the bundle's MatchClaim table; a bundle holding the
            timelines and claims without the groups gives matchstamps.

        Args:
            track_lengths: Lengths in seconds of CD tracks, keyed as
                :attr:`tracks` lists them; a track not named, or named with
                ``None``, has an unknown length.
            name: The bundle's name; by default the movement's
                (``Beethoven Op002No1-01``), or ``MTD, <n> movements``.
            **kwargs: None is taken; any is refused.

        Returns:
            The AlignmentBundle.

        Raises:
            RuntimeError: If ``load()`` has not been called yet.
            KeyError: If *track_lengths* names a track not read.
            TypeError: If another keyword is given.
        """
        from timetoalign.alignment.bundle import AlignmentBundle

        if kwargs:
            raise TypeError(
                f"MtdLoader.create_bundle() takes track_lengths and name; got {sorted(kwargs)}"
            )
        claims = self._loaded()
        if name is None:
            movements = self.movements
            name = (
                _movement_label(movements[0])
                if len(movements) == 1
                else f"MTD, {len(movements)} movements"
            )
        bundle = AlignmentBundle(name=name)
        timelines = self.create_timelines(track_lengths=track_lengths)
        for timeline in timelines:
            bundle.add_timeline(timeline)
        for group in self.create_groups(timelines):
            bundle.add_group(group)
        bundle.add_match_claim_field(claims)
        for field in self.create_encoding_claims():
            bundle.add_match_claim_field(field)
        return bundle

    def create_encoding_claims(self) -> list[MatchClaimField]:
        """The MatchClaims between a theme's EDM MIDI files that encode the same note.

        Three of a theme's MIDI files encode the same notes: EDM-corr is
        corrected from EDM-orig, and EDM-alig is EDM-corr's notes with the
        timing of the recording. A synchronous claim joins two notes that
        are the same note of the theme in two of these files, each at its
        onset in ticks on its own MIDI timeline (the timelines of
        :meth:`create_timelines`). The notes of each file are sorted by
        onset and MIDI pitch, and two pairs of files are joined
        (:data:`ENCODING_PAIRS`):

        * EDM-orig and EDM-corr: notes equal in onset, MIDI pitch and
          duration (in ticks where both files have the same ticks per
          quarter, otherwise in quarters), paired by a longest common
          subsequence (of several, the one taking EDM-orig's earliest
          notes). Where no note is equal but EDM-corr is EDM-orig moved by
          whole octaves, note for note at equal onsets (each pitch shifted
          alike; durations may be corrected too), the notes pair one to one
          and the claims' provenance note says so.
        * EDM-corr and EDM-alig: notes of equal MIDI pitch, paired by a
          longest common subsequence.

        The loader makes no claims between EDM-corr and SCORE: SCORE, the
        theme as the score has it, is an independent encoding, a theme
        matcher locates one in the other, and MTD's own build states those
        claims.

        A note without a partner gets no claim: a correction, or a
        difference between the encodings, changed it. Each theme and pair
        of files with at least one claim is one field, provenance
        ``inferred``, basis MTD's paper, whose note names the theme, the
        two files, how the notes were paired and how many notes of each
        file stay without a partner (:attr:`encoding_pairings` gives the
        counts, also of the pairs without a claim).

        The notes are paired at ``load``; the claims' IDs are minted here,
        each field's from its own seed, computed from the loader's seed,
        the theme's MTD ID and the two encodings, so every call gives the
        same IDs and no other ID of the loader moves.

        Returns:
            The fields, theme by theme, each theme's in the order of
            :data:`ENCODING_PAIRS`.

        Raises:
            RuntimeError: If ``load()`` has not been called yet.
        """
        self._loaded()
        seed = self._id_minter.seed
        fields: list[MatchClaimField] = []
        for pairing in self._pairings:
            if not pairing.pairs:
                continue
            first, second = pairing.notes
            timeline_a, timeline_b = pairing.timelines
            n = len(pairing.pairs)
            fields.append(
                MatchClaimField.from_columns(
                    [timeline_a] * n,
                    [timeline_b] * n,
                    pa.array([first.ids[i] for i, _ in pairing.pairs], pa.string()),
                    pa.array([second.ids[j] for _, j in pairing.pairs], pa.string()),
                    pa.array([first.starts[i] for i, _ in pairing.pairs], pa.int64()),
                    pa.array([second.starts[j] for _, j in pairing.pairs], pa.int64()),
                    timelines={
                        timeline_a: (TimeUnit.ticks, NumberType.int),
                        timeline_b: (TimeUnit.ticks, NumberType.int),
                    },
                    provenance=Provenance(
                        method="inferred", basis=(MTD_DOI,), note=pairing.note
                    ),
                    seed=seed_from(
                        seed,
                        "encoding claims",
                        pairing.theme,
                        f"{pairing.first} {pairing.second}",
                    ),
                )
            )
        return fields

    def create_timelines(
        self,
        id_pattern: str | None = None,
        *,
        track_lengths: Mapping[tuple[str, str, str], float | None] | None = None,
    ) -> list["Timeline"]:
        """The root timelines: the CD tracks', then per theme its files'.

        A CD track holds its themes' excerpts as children, each holding the
        Projections of its theme's notes and the notes of EDM-alig's CSV
        lying within it, and itself the Projections the module's placement
        rule puts on the track and EDM-alig's CSV notes lying outside the
        excerpts, all under the IDs minted at ``load``, which the claims of
        ``get_field(MatchClaim)`` name; every excerpt keeps the length META
        states. A track length given is grown, as an unlocked timeline is,
        to the end of an excerpt, Projection or note past it. Per theme
        follow the timelines of :data:`THEME_FILES`, in that order (9 per
        theme), a MIDI file's holding the notes of its CSV note list.
        Where the longer of two group members takes part through a child,
        that child is a child of its member's timeline (an excerpt's child
        of the excerpt). Call :meth:`create_groups` with the timelines
        returned to group them.

        A MIDI file's timeline is the one its MIDI loader's store builds,
        as long as the file's end of track and locked. The IDs of its maps
        (the ticks → quarters and ticks → seconds C-Maps, the measure map,
        and the ``ChainMap`` reading it with its two links) are drawn from
        this loader's minter when the timeline is built, six per MIDI
        file, after every ID ``load`` mints; a second call draws new ones,
        as a second
        :meth:`ScoreMidiLoader.create_timeline
        <timetoalign.loader.midi.MidiLoader.create_timeline>` does.

        A timeline derived from another (``dcterms:source``) refuses
        ``to_dict()`` when written alone: its derivation names a timeline
        outside its one-timeline manifest. The same timeline taken from
        the bundle of :meth:`create_bundle` writes while that bundle is
        held, the reference left out.

        Args:
            id_pattern: Optional regular expression the IDs must match.
            track_lengths: Lengths in seconds of CD tracks (see
                :meth:`create_bundle`).

        Returns:
            The CD tracks' timelines, then the file timelines theme by
            theme.

        Raises:
            RuntimeError: If ``load()`` has not been called yet.
            KeyError: If *track_lengths* names a track not read.
        """
        self._loaded()
        lengths = dict(track_lengths or {})
        unknown = [track for track in lengths if track not in self._track_ids]
        if unknown:
            raise KeyError(
                f"track_lengths names tracks not read: {unknown}. Available: {self.tracks}"
            )
        timelines: list[Timeline] = [
            self._make_track(track, lengths.get(track)) for track in self._track_ids
        ]
        for theme in self._themes:
            timelines += [self._make_file(theme, file) for file in THEME_FILES]
        return self._filter_timelines_by_id_pattern(timelines, id_pattern)

    def create_groups(
        self, timelines: Sequence["Timeline"] | None = None
    ) -> list[TimelineGroup]:
        """Group each theme's timelines by encoding, members as their timelines.

        Per theme, in the order of :data:`ENCODINGS`, one group named after
        the theme and the encoding (``B689 (MTD 0807), EDM-corr``): EDM-orig
        {MIDI, PDF}, EDM-corr {MIDI, PDF}, SCORE {Sibelius, MusicXML, MIDI,
        PDF} and EDM-alig {excerpt, MIDI}. A member is its file's timeline,
        or the child through which that timeline takes part where it is the
        longer of two members of known length.

        The EDM-orig, EDM-corr and SCORE groups each hold a member of
        unknown length (a PDF or the Sibelius file), so they convert no
        position, and a matchstamp of a bundle holding these groups raises
        :exc:`~timetoalign.timelines.UnknownLengthError`; the claims are
        read through ``get_field(MatchClaim)``. The EDM-alig group holds
        members of known length only and converts positions between them.
        A group taken alone whose member is derived from a timeline outside
        it (EDM-corr's MIDI from EDM-orig's, EDM-alig's MIDI from EDM-corr's,
        the item of EDM-alig's CSV on the excerpt from EDM-corr's MIDI) refuses
        ``to_dict()``, its derivation naming a timeline outside its
        manifest; the bundle writes it.

        Args:
            timelines: The timelines of :meth:`create_timelines` to group
                (their members are taken from them, so that groups and
                timelines are the same objects). Without them, the
                timelines are made afresh, every CD track of unknown length.

        Returns:
            The groups, theme by theme.

        Raises:
            RuntimeError: If ``load()`` has not been called yet.
            KeyError: If *timelines* lack a timeline a group holds.
        """
        self._loaded()
        if timelines is None:
            timelines = self.create_timelines()
        roots = {timeline.id: timeline for timeline in timelines}

        def root(uid: str) -> Timeline:
            if uid not in roots:
                raise KeyError(
                    f"The timelines given lack {uid!r}, which a group holds. "
                    f"Available: {list(roots)}"
                )
            return roots[uid]

        groups: list[TimelineGroup] = []
        for theme in self._themes:
            for encoding in ENCODINGS:
                members: list[Timeline] = []
                labels = [
                    file.label for file in THEME_FILES if file.encoding == encoding
                ]
                if encoding == "EDM-alig":
                    labels.insert(0, EXCERPT_FILE.label)
                for label in labels:
                    if label == EXCERPT_FILE.label:
                        timeline = root(self._track_ids[theme.track]).get_child(
                            theme.excerpt.id
                        )
                    else:
                        timeline = root(theme.files[label].id)
                    part = theme.part_of(label)
                    members.append(
                        timeline if part is None else timeline.get_child(part.id)
                    )
                groups.append(
                    TimelineGroup(
                        id=theme.group_ids[encoding],
                        name=f"{theme.name}, {encoding}",
                        timelines=members,
                    )
                )
        return groups

    def create_timeline(self, uid: str | None = None, **kwargs: Any) -> "Timeline":
        """One timeline of :meth:`create_timelines` by its ID.

        Args:
            uid: A CD track's or a theme file's timeline ID.
            **kwargs: ``track_lengths``, as :meth:`create_timelines` takes
                it; any other keyword is refused.

        Returns:
            The timeline with the ID, made afresh. Written alone, a
            timeline derived from another refuses ``to_dict()`` (see
            :meth:`create_timelines`).

        Raises:
            KeyError: If no timeline has the ID.
            RuntimeError: If ``load()`` has not been called yet.
            TypeError: If another keyword is given.
        """
        unknown = sorted(set(kwargs) - {"track_lengths"})
        if unknown:
            raise TypeError(
                f"MtdLoader.create_timeline() takes uid and track_lengths; got {unknown}"
            )
        timelines = self.create_timelines(track_lengths=kwargs.get("track_lengths"))
        for timeline in timelines:
            if timeline.id == uid:
                return timeline
        raise KeyError(
            f"No timeline with uid {uid!r}. Available: {[t.id for t in timelines]}"
        )

    def _make_track(
        self, track: tuple[str, str, str], length: float | None
    ) -> ContinuousPhysicalTimeline:
        """A CD track's seconds timeline: its statements, its excerpts as children,
        the Projections and the EDM-alig CSV notes of its themes placed on it.
        """
        themes = [theme for theme in self._themes if theme.track == track]
        first = themes[0].meta
        release, disc, number = track
        unit, number_type = _TRACK_AXIS
        timeline = ContinuousPhysicalTimeline(
            length=length,
            unit=unit,
            number_type=number_type,
            uid=self._track_ids[track],
            name=(
                f"{_movements_label(theme.movement for theme in themes)}, "
                f"{first['PerformanceID']} "
                f"(CD {_number_or_text(disc)}, track {_number_or_text(number)})"
            ),
        )
        provenance = Provenance(
            method="imported",
            basis=(MTD_DOI,),
            note=f"{MTD_VERSION} data_META of "
            + ", ".join(_mtd_id(theme.stem) for theme in themes),
        )
        pairs: list[tuple[str, Any]] = [("type", "schema:MusicRecording")]
        pairs += [
            ("schema:recordingOf", {"label": _movement_label(movement)})
            for movement in dict.fromkeys(theme.movement for theme in themes)
        ]
        pairs += [
            ("schema:inAlbum", {"id": f"{_MUSICBRAINZ_RELEASE}{release}"}),
            (
                "melod:hasIdentifier",
                _identifier("MTD CollectionID", first["CollectionID"]),
            ),
            ("melod:hasIdentifier", _identifier("MTD NameCD", disc)),
            ("melod:hasIdentifier", _identifier("MTD NameTrack", number)),
            ("rel:prf", {"label": first["PerformanceID"]}),
            ("dcterms:rights", {"id": IN_COPYRIGHT}),
            ("dcterms:accessRights", {"id": METADATA_ONLY_ACCESS}),
        ]
        for property, value in pairs:
            timeline.add_statement(property, value, provenance=provenance)
        for theme in themes:
            timeline.add_child(self._make_file(theme, EXCERPT_FILE), float(theme.start))
        projections = [
            row
            for theme in themes
            for row in self._projections(theme, timeline.id, unit)
        ]
        timeline.add_events(
            projections,
            parses=[
                self._projected[theme.stem].parse
                for theme in themes
                if timeline.id in self._projected[theme.stem].timelines
            ],
        )
        notes = [row for theme in themes for row in self._note_rows(theme, None, unit)]
        timeline.add_events(
            notes,
            parses=[
                listed.parse
                for theme in themes
                for listed in theme.note_lists
                if any(listed.on_track)
            ],
        )
        return timeline

    def _make_file(self, theme: _Theme, file: MtdFile) -> Timeline:
        """The timeline of one file of a theme, with the child it takes part through.

        Every such timeline names its file and states what it was made
        from; a MIDI file's holds its notes and the notes of the CSV note
        list describing it, the excerpt EDM-alig's CSV notes lying within
        it (each states the list's item, ``dcterms:hasPart``, and what the
        list was made from); the derivation roots state the theme; the
        excerpt states MTD's transposition and the recording's rights.
        """
        held = theme.files[file.label]
        cls, unit, number_type = _AXES[file.kind]
        name = (
            f"Theme {theme.name}"
            if file is EXCERPT_FILE
            else f"{theme.name}, {file.label}"
        )
        if held.midi is None:
            timeline = cls(
                length=held.length,
                unit=unit,
                number_type=number_type,
                uid=held.id,
                name=name,
            )
        else:
            # The MIDI loader's store builds the file's timeline on its
            # ticks, as long as its end of track and locked, with the C-Maps
            # (quarters, seconds) and the measure map the file states. Their
            # IDs come from this loader's minter: two MIDI files of one
            # selection may be equal byte for byte (MTD8510 and MTD8522),
            # and their own loaders, seeded from their content, would give
            # the maps of both one ID, which a bundle refuses.
            timeline = held.midi.store.create_timeline(
                uid=held.id, minter=self._id_minter
            )
            timeline.name = name
        if held.parse is not None:
            self._hold_parses(timeline, held.parse)
        member = file.member(theme.stem)
        timeline.add_statement(
            "lrmoo:R7i_is_exemplified_by",
            _item(member),
            provenance=Provenance(
                method="imported",
                basis=(MTD_DOI,),
                note=f"{MTD_VERSION} MTD/{member}",
            ),
        )
        if file.label in _DERIVED_FROM:
            source, statement = _DERIVED_FROM[file.label]
            timeline.add_statement(
                "dcterms:source",
                {"id": f"#{theme.files[source].id}"},
                provenance=Provenance(
                    method="imported", basis=(MTD_DOI,), note=statement
                ),
            )
        meta = Provenance(
            method="imported",
            basis=(MTD_DOI,),
            note=f"{MTD_VERSION} data_META/{theme.stem}.json",
        )
        pairs: list[tuple[str, Any]] = []
        if file.label in _THEME_STATED_ON:
            pairs += [
                ("schema:isPartOf", {"label": _movement_label(theme.movement)}),
                ("melod:hasIdentifier", _identifier("MTD", theme.meta["MTDID"])),
                (
                    "melod:hasIdentifier",
                    _identifier("Barlow and Morgenstern", theme.meta["BMID"]),
                ),
            ]
        if file is EXCERPT_FILE:
            pairs += [
                ("rdfs:comment", _transposition(theme.meta["MidiTransposition"])),
                ("dcterms:rights", {"id": IN_COPYRIGHT}),
                ("dcterms:accessRights", {"id": METADATA_ONLY_ACCESS}),
            ]
        for property, value in pairs:
            timeline.add_statement(property, value, provenance=meta)
        if file is EXCERPT_FILE:
            timeline.add_events(
                self._projections(theme, held.id, unit),
                parses=[self._projected[theme.stem].parse],
            )
        for listed in theme.note_lists:
            if listed.on != file.label:
                continue
            listed_member = listed.file.member(theme.stem)
            timeline.add_statement(
                "dcterms:hasPart",
                _item(listed_member),
                provenance=Provenance(
                    method="imported",
                    basis=(MTD_DOI,),
                    note=f"{MTD_VERSION} MTD/{listed_member}",
                ),
            )
            made_from, statement = _NOTE_LIST_FROM[listed.file.label]
            timeline.add_statement(
                "dcterms:source",
                {"id": f"#{theme.files[made_from].id}"},
                node=("dcterms:hasPart", 0),
                provenance=Provenance(
                    method="imported", basis=(MTD_DOI,), note=statement
                ),
            )
            # Converting a second onto a MIDI file's ticks builds the inverse
            # of its seconds C-Map for the query, attached nowhere: under a
            # minter of its own it draws no ID from the loader's, whose maps
            # of the next MIDI file it would otherwise move.
            with minting_from(0):
                timeline.add_events(
                    self._note_rows(theme, file.label, unit), parses=[listed.parse]
                )
        part = theme.part_of(file.label)
        if part is not None:
            covered = theme.files[part.covers].file
            child = cls(
                length=part.length,
                unit=unit,
                number_type=number_type,
                uid=part.id,
                name=f"{timeline.name}, span of the {covered.label}",
            )
            timeline.add_child(child, express_as(0, number_type))
        return timeline

    def _projections(
        self, theme: _Theme, timeline: str, unit: TimeUnit
    ) -> list[dict[str, Any]]:
        """The Projections of a theme's notes on *timeline*, its excerpt or track.

        Each under the ID minted at ``load``, in *unit*, the unit of
        *timeline*'s axis, naming the parse of the theme's alignment file
        and, as its locator, the data row it was read from (``row=<n>``,
        counted from 0 after the header, empty lines not counted, as
        :attr:`RowOutsideExcerpt.row` counts); a note ending last with its
        end, written in the timeline's number type as its start is, so that
        an end within the excerpt never passes the excerpt's end.
        """
        projected = self._projected[theme.stem]
        rows: list[dict[str, Any]] = []
        for uid, held_by, note, start, end, row in zip(
            projected.ids,
            projected.timelines,
            projected.notes,
            projected.starts,
            projected.ends,
            projected.rows,
            strict=True,
        ):
            if held_by != timeline:
                continue
            event: dict[str, Any] = {
                "event_type": "Projection",
                "id": uid,
                "start": Coordinate(start, unit),
                "projection_of": EventReference(
                    timeline_id=projected.of, event_id=note
                ),
                LOCATOR: locate(("row", row)),
                PARSE_ID: projected.parse.id,
            }
            if end is not None:
                event["end"] = Coordinate(end, unit)
            rows.append(event)
        return rows

    def _note_rows(
        self, theme: _Theme, label: str | None, unit: TimeUnit
    ) -> list[dict[str, Any]]:
        """The CSV notes of a theme lying on the timeline *label*, or on its CD track.

        *label* is the timeline's label (``EDM-corr MIDI``, ``excerpt``),
        ``None`` for the CD track, *unit* its unit. Each note is a
        ``MidiNote`` under the ID minted at ``load``, its MIDI pitch in
        ``midi_pitch``, naming the parse of its CSV and, as its locator,
        its data row (``row=<n>``). On a MIDI file's ticks its start and
        duration are given in seconds, which the timeline's ticks →
        seconds C-Map converts; on the excerpt they are its seconds as
        written; on the CD track its start is ``StartTime`` plus its
        second, in the track's number type, its duration as written.
        """
        rows: list[dict[str, Any]] = []
        for listed in theme.note_lists:
            if label is not None and listed.on != label:
                continue
            on_ticks = listed.on != EXCERPT_FILE.label
            for row, (uid, start, duration, pitch, on_track, track_start) in enumerate(
                zip(
                    listed.ids,
                    listed.starts,
                    listed.durations,
                    listed.pitches,
                    listed.on_track,
                    listed.track_starts,
                    strict=True,
                )
            ):
                if on_track != (label is None):
                    continue
                event: dict[str, Any] = {
                    "event_type": MidiNote.__name__,
                    "id": uid,
                    "midi_pitch": pitch,
                    LOCATOR: locate(("row", row)),
                    PARSE_ID: listed.parse.id,
                }
                if on_ticks:
                    event["start"] = Coordinate(start, TimeUnit.seconds)
                    event["duration"] = Duration(duration, TimeUnit.seconds)
                elif track_start is not None:
                    event["start"] = Coordinate(
                        express_as(track_start, _TRACK_AXIS[1]), unit
                    )
                    event["duration"] = Duration(duration, unit)
                else:
                    event["start"] = Coordinate(start, unit)
                    event["duration"] = Duration(duration, unit)
                rows.append(event)
        return rows

    # endregion

    # region HTML Representation

    def _repr_count_row(self) -> tuple[str, str]:
        """This loader's payload is MatchClaims, not store events."""
        return ("Claims", str(len(self)))

    def _repr_rows(self) -> list[tuple[str, str]]:
        """The base rows, then the movements, themes and tracks read."""
        rows = super()._repr_rows()
        rows.append(
            ("Movements", ", ".join(code(m) for m in self.movements) or "(none)")
        )
        rows.append(("Themes", str(len(self._themes))))
        rows.append(("CD tracks", str(len(self._track_ids))))
        rows.append(("Claims matched against", code(self._theme_midi)))
        return rows

    # endregion

    # region Magic Methods

    def __len__(self) -> int:
        """The number of MatchClaims read."""
        return len(self._claim_field) if self._claim_field is not None else 0

    def __repr__(self) -> str:
        return (
            f"MtdLoader(movements={len(self.movements)}, themes={len(self._themes)}, "
            f"claims={len(self)})"
        )

    # endregion


def _notes(midi: ScoreMidiLoader) -> pa.Table:
    """The note rows of the events a MIDI loader read, in its order."""
    return midi.events.filter(event_type="Note").table


def _sorted_notes(midi: ScoreMidiLoader) -> _Notes:
    """A MIDI file's notes sorted by onset and MIDI pitch, the loader's order on ties."""
    table = _notes(midi)
    ids = [str(uid) for uid in table.column("id").to_pylist()]
    starts = pc.struct_field(table.column("start"), "numerator").to_pylist()
    durations = pc.struct_field(table.column("duration"), "numerator").to_pylist()
    pitches: list[int] = table.column("midi_pitch").to_numpy().tolist()  # never null
    order = sorted(range(len(ids)), key=lambda n: (starts[n], pitches[n]))
    return _Notes(
        [ids[n] for n in order],
        [starts[n] for n in order],
        [durations[n] for n in order],
        [pitches[n] for n in order],
    )


def _common_subsequence(
    a: Sequence[Hashable], b: Sequence[Hashable]
) -> list[tuple[int, int]]:
    """The index pairs of a longest common subsequence of *a* and *b*.

    Of several longest ones, the one taking the earliest elements of *a*.
    """
    lengths = [[0] * (len(b) + 1) for _ in range(len(a) + 1)]
    for i in range(len(a) - 1, -1, -1):
        for j in range(len(b) - 1, -1, -1):
            lengths[i][j] = (
                lengths[i + 1][j + 1] + 1
                if a[i] == b[j]
                else max(lengths[i + 1][j], lengths[i][j + 1])
            )
    pairs: list[tuple[int, int]] = []
    i, j = 0, 0
    while i < len(a) and j < len(b):
        if a[i] == b[j] and lengths[i][j] == lengths[i + 1][j + 1] + 1:
            pairs.append((i, j))
            i, j = i + 1, j + 1
        elif lengths[i + 1][j] >= lengths[i][j + 1]:
            i += 1
        else:
            j += 1
    return pairs


def _pair_corrected(
    orig: _Notes, corr: _Notes, ppq_orig: int, ppq_corr: int
) -> tuple[list[tuple[int, int]], str]:
    """Pair EDM-orig's notes with EDM-corr's, MTD's correction of them.

    Notes equal in onset, MIDI pitch and duration, in ticks where both files
    have the same ticks per quarter, else in quarters, paired by a longest
    common subsequence. Where none is equal but EDM-corr is EDM-orig moved
    by whole octaves, note for note at equal onsets (each pitch shifted
    alike, its durations possibly corrected too), the notes pair one to one.
    """
    keys: list[list[tuple[int | Fraction, int, int | Fraction]]]
    if ppq_orig == ppq_corr:
        keys = [
            list(zip(n.starts, n.pitches, n.durations, strict=True))
            for n in (orig, corr)
        ]
        unit = "ticks"
    else:
        keys = [
            [
                (Fraction(s, ppq), p, Fraction(d, ppq))
                for s, p, d in zip(n.starts, n.pitches, n.durations, strict=True)
            ]
            for n, ppq in ((orig, ppq_orig), (corr, ppq_corr))
        ]
        unit = "quarters"
    pairs = _common_subsequence(*keys)
    method = (
        f"EDM-corr is corrected from EDM-orig; notes equal in onset, MIDI pitch and "
        f"duration (in {unit}), paired by a longest common subsequence of the notes "
        "sorted by onset and pitch"
    )
    shifts = {q - p for (_, p, _), (_, q, _) in zip(*keys)}
    if (
        not pairs
        and len(keys[0]) == len(keys[1])
        and len(shifts) == 1
        and next(iter(shifts)) % 12 == 0
        and all(s == t for (s, _, _), (t, _, _) in zip(*keys))
    ):
        shift = next(iter(shifts))
        pairs = [(n, n) for n in range(len(keys[0]))]
        changed = sum(d != e for (_, _, d), (_, _, e) in zip(*keys))
        method = (
            f"EDM-corr is EDM-orig moved by {shift // 12:+d} octave(s); notes equal in "
            f"onset (in {unit}), each pitch shifted by {shift} semitones, {changed} "
            "durations changed by the correction, paired one to one in order of onset "
            "and pitch"
        )
    return pairs, method


def _pair_aligned(corr: _Notes, alig: _Notes) -> tuple[list[tuple[int, int]], str]:
    """Pair EDM-corr's notes with EDM-alig's: equal MIDI pitch, a longest common subsequence."""
    return _common_subsequence(corr.pitches, alig.pitches), (
        "EDM-alig is EDM-corr's notes with the timing of the recording; notes of equal "
        "MIDI pitch, paired by a longest common subsequence of the notes sorted by onset "
        "and pitch"
    )


def _pair_encodings(theme: _Theme) -> list[_Pairing]:
    """The pairings of a theme's MIDI files, in the order of :data:`ENCODING_PAIRS`."""
    files = {
        encoding: theme.files[f"{encoding} MIDI"]
        for encoding in ("EDM-orig", "EDM-corr", "EDM-alig")
    }
    notes: dict[str, _Notes] = {}
    ppq: dict[str, int] = {}
    for encoding, held in files.items():
        assert held.midi is not None and held.ppq is not None
        notes[encoding] = _sorted_notes(held.midi)
        ppq[encoding] = held.ppq
    found = {
        ENCODING_PAIRS[0]: _pair_corrected(
            notes["EDM-orig"], notes["EDM-corr"], ppq["EDM-orig"], ppq["EDM-corr"]
        ),
        ENCODING_PAIRS[1]: _pair_aligned(notes["EDM-corr"], notes["EDM-alig"]),
    }
    return [
        _Pairing(
            theme=_mtd_id(theme.stem),
            first=first,
            second=second,
            timelines=(files[first].id, files[second].id),
            notes=(notes[first], notes[second]),
            pairs=tuple(pairs),
            method=method,
        )
        for (first, second), (pairs, method) in found.items()
    ]


def _quarters_map(midi: ScoreMidiLoader) -> TicksToQuarters:
    """The ticks → quarters C-Map a MIDI loader states of its file, unattached.

    The map its timeline carries, built anew under a minter of its own, so
    that it draws no ID from any loader's minter; the store is built
    before, outside that minter.
    """
    store = midi.store
    with minting_from(0):
        cmap = store.get_cmaps()["quarters"]
    assert isinstance(cmap, TicksToQuarters)
    return cmap


def _span(whole: _File, extent: Fraction) -> Fraction | float | int:
    """*extent* (quarters or seconds) as a length on *whole*'s axis.

    On a MIDI file's ticks through the inverse of its C-Map (quarters →
    ticks), which places the extent on the ticks: an extent ending between
    two ticks takes the nearer one, a tie the even one (``3.33`` quarters
    at 480 per quarter, ``1598.4`` ticks, is ``1598``); on the excerpt its
    float; on MusicXML the exact quarters.
    """
    if whole.ppq is None:
        return express_as(extent, _AXES[whole.file.kind][2])
    return int(whole.to_ticks(extent))


def _placed_notes(
    theme: str,
    onsets: tuple[tuple[int, Fraction, Fraction], ...],
    last: tuple[Fraction, Fraction],
    notes: tuple[tuple[int, bool], ...],
    start: Fraction,
    length: Fraction,
) -> tuple[
    tuple[_PlacedNote, ...],
    tuple[RowOutsideExcerpt, ...],
    tuple[RowOutsideExcerpt, ...],
]:
    """Where each note's Projection and MatchClaim lie.

    The one place deciding it, note by note, every comparison exact, as
    the files write their decimals. A note lies on the excerpt when its
    onset row's second does, ``0 <= seconds <= length``, and, for a note
    ending last, the last row's second (its end) as well; otherwise on the
    CD track at ``start + seconds`` (its end at ``start`` plus the last
    row's second), unless that is below 0: then it has no Projection and
    no claim. A note sharing its onset with a note ending last stays where
    its own row's second puts it. The end is read as written, also where
    it lies before the onset. The excerpt is never grown, a row never
    clamped or shifted.

    Args:
        theme: The theme's MTD ID.
        onsets: Every row but the last, as ``(onset in ticks, quarters,
            seconds)``.
        last: The last row's ``(quarters, seconds)``.
        notes: Every note of the MIDI file, as ``(onset in ticks, ends
            last)``, in its loader's order.
        start: The excerpt's start on its track (``StartTime``), seconds.
        length: The excerpt's length in seconds, as META's decimals give it.

    Returns:
        The notes placed, by onset row and, within one, in the notes'
        order; every row outside the excerpt, the last row included; every
        row outside the track as well.
    """
    last_quarters, last_seconds = last

    def within(seconds: Fraction) -> bool:
        return 0 <= seconds <= length

    at_onset: dict[int, list[tuple[int, bool]]] = {}
    for note, (tick, ends_last) in enumerate(notes):
        at_onset.setdefault(tick, []).append((note, ends_last))
    placed: list[_PlacedNote] = []
    outside: list[RowOutsideExcerpt] = []
    outside_track: list[RowOutsideExcerpt] = []
    for row, (tick, quarters, seconds) in enumerate(onsets):
        listed = RowOutsideExcerpt(theme, row, quarters, seconds)
        if not within(seconds):
            outside.append(listed)
        if start + seconds < 0:
            outside_track.append(listed)
            continue
        for note, ends_last in at_onset[tick]:
            end = last_seconds if ends_last else None
            if within(seconds) and (end is None or within(end)):
                placed.append(_PlacedNote(note, row, tick, False, seconds, end))
            else:
                placed.append(
                    _PlacedNote(
                        note,
                        row,
                        tick,
                        True,
                        start + seconds,
                        None if end is None else start + end,
                    )
                )
    final = RowOutsideExcerpt(theme, len(onsets), last_quarters, last_seconds)
    if not within(last_seconds):
        outside.append(final)
    if start + last_seconds < 0:
        outside_track.append(final)
    return tuple(placed), tuple(outside), tuple(outside_track)


def _outside_excerpt(
    starts: Sequence[float],
    durations: Sequence[float],
    start: Fraction,
    length: float,
    name: str,
) -> tuple[tuple[bool, ...], tuple[Fraction | None, ...]]:
    """Which notes of EDM-alig's CSV lie on the CD track, and where.

    A note lies on the excerpt when its start and end (its start plus its
    duration, as the excerpt's float axis adds them) lie within it, ``0
    <= seconds <= length``; otherwise on the CD track at *start*
    (``StartTime``) plus its second, exact: the second read as the decimal
    its float writes (``repr``), which is what the CSV writes. The excerpt
    keeps its length.

    Args:
        starts: The notes' starts, seconds.
        durations: Their durations, seconds.
        start: The excerpt's start on its track, exact.
        length: The excerpt's length on its float axis.
        name: The note list as a message names it.

    Returns:
        Per note whether it lies on the track, and its start there
        (``None`` for a note on the excerpt).

    Raises:
        ValueError: If a note outside the excerpt starts before the track.
    """
    on_track: list[bool] = []
    track_starts: list[Fraction | None] = []
    for n, (seconds, duration) in enumerate(zip(starts, durations, strict=True)):
        end = seconds + duration
        outside = not (0 <= seconds <= length and 0 <= end <= length)
        on_track.append(outside)
        on_the_track = start + Fraction(repr(seconds)) if outside else None
        if on_the_track is not None and on_the_track < 0:
            raise ValueError(
                f"Row {n} of {name} starts at {seconds!r} seconds, "
                f"before its excerpt and before the start of its CD track (the excerpt "
                f"starts at {start} seconds): the note has no place on either"
            )
        track_starts.append(on_the_track)
    return tuple(on_track), tuple(track_starts)


def _decimal(text: str, source: Source) -> Fraction:
    """The exact value of a decimal number an alignment file writes.

    Raises:
        ValueError: If *text* is no decimal number.
    """
    try:
        return Fraction(Decimal(text.strip()))
    except (InvalidOperation, ValueError) as error:
        raise ValueError(
            f"{text!r} in {describe_source(source)} is no number"
        ) from error


# endregion
