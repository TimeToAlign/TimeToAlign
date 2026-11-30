"""MidiLoader: Abstract base class for MIDI loaders."""

from __future__ import annotations

import logging
import warnings
from abc import abstractmethod
from collections import deque
from collections.abc import Callable, Hashable, Sequence
from typing import TYPE_CHECKING, Any, ClassVar, Generic, TypeVar, cast

import numpy as np
import pyarrow as pa
import pyarrow.compute as pc

from timetoalign.core import TimeUnit
from timetoalign.loader._optional import missing_dependency
from timetoalign.loader._source_log import log_for_source, note_for_source
from timetoalign.loader._sources import Source, describe_source
from timetoalign.loader.base import EventLoader, LoadSourceResult, Locator, locate

from .constants import MidiEventType
from .events import MidiEventData

if TYPE_CHECKING:
    import mido

    from timetoalign.loader.midi.store import MidiStore
    from timetoalign.timelines import Timeline


def _read_midi_file(source: Source) -> mido.MidiFile:
    """Parse the MIDI file *source* with mido, from its open file object.

    A path and a member of a ZIP archive are both opened in binary mode and
    parsed in place (mido parses a file it opens itself the same way). The
    ``filename`` mido records, which Partitura takes as the score's id, is
    the source as messages name it.

    Args:
        source: The MIDI file: a path or a ZIP archive member.

    Returns:
        The parsed file.

    Raises:
        ImportError: If mido is not installed (the caller names the extra).
        OSError, EOFError, ValueError: If mido cannot read the file.
    """
    import mido

    with source.open("rb") as handle:
        return mido.MidiFile(filename=describe_source(source), file=handle)


def _end_of_track(mid: mido.MidiFile) -> int:
    """The tick at which the last track of *mid* ends.

    A track ends at its last message, the ``end_of_track`` meta message a
    valid file closes it with: the sum of the track's delta times. The file
    ends where its latest track ends; a file without tracks ends at 0.
    """
    return max(
        (sum(message.time for message in track) for track in mid.tracks), default=0
    )


def _stated_meter_and_tempo(mid: mido.MidiFile) -> dict[str, list[tuple[int, ...]]]:
    """The tempo changes and time signatures *mid* states, by tick.

    Every ``set_tempo`` and ``time_signature`` meta message of any track is
    read at its absolute tick, the integers as the file states them:
    ``tempo_events`` holds ``(tick, microseconds_per_quarter)`` pairs,
    ``time_signatures`` ``(tick, numerator, denominator)`` triples. Both are
    sorted by tick; of two messages at one tick the later one replaces the
    earlier, "later" in reading order (tracks in file order, each track's
    messages in its order), as a sequencer reading the tracks in turn would
    leave the last one in force.

    Args:
        mid: The parsed MIDI file.

    Returns:
        ``{"tempo_events": [...], "time_signatures": [...]}``.
    """
    tempi: dict[int, tuple[int, ...]] = {}
    signatures: dict[int, tuple[int, ...]] = {}
    for track in mid.tracks:
        tick = 0
        for message in track:
            tick += message.time
            if message.type == "set_tempo":
                tempi[tick] = (tick, int(message.tempo))
            elif message.type == "time_signature":
                signatures[tick] = (
                    tick,
                    int(message.numerator),
                    int(message.denominator),
                )
    return {
        "tempo_events": [tempi[tick] for tick in sorted(tempi)],
        "time_signatures": [signatures[tick] for tick in sorted(signatures)],
    }


_Opened = TypeVar("_Opened")

module_logger = logging.getLogger(__name__)


def _counted(count: int, noun: str, plural: str | None = None) -> str:
    """*count* and *noun*, the noun plural unless the count is one."""
    return f"{count} {noun if count == 1 else (plural or noun + 's')}"


def _ticks(ticks: Sequence[int | float]) -> str:
    """*ticks* as a comma-separated list."""
    return ", ".join(str(tick) for tick in ticks)


class _Overlap:
    """Notes of one track, channel and MIDI pitch sounding over one another.

    A group starts with a note-on where no note of its key sounds and
    ends where none sounds any more; it counts only where a note started
    while another of its key was sounding.

    Attributes:
        track: The track.
        channel: The channel.
        pitch: The MIDI pitch.
        ons: The ticks of the note-ons, in order.
        offs: The ticks of the messages that ended a note, in order.
        notes: The notes as paired, ``(start, end)`` ticks, in the order
            they ended; the notes no message ended last, ending with the
            track.
        stacked: The notes that started while a note of the key sounded.
        track_end: The tick of the track's end where it ended notes of the
            group (:meth:`_SoundingNotes.finish`), else None.
    """

    def __init__(self, track: int, channel: int, pitch: int) -> None:
        self.track = track
        self.channel = channel
        self.pitch = pitch
        self.ons: list[int | float] = []
        self.offs: list[int | float] = []
        self.notes: list[tuple[int | float, int | float]] = []
        self.stacked = 0
        self.track_end: int | float | None = None

    @property
    def decided(self) -> bool:
        """Whether the pairing rule decided the notes' ends: they end on
        more than one tick (a note-off's, or the track's end's)."""
        return len({end for _, end in self.notes}) > 1

    def describe(self) -> str:
        """The group's log line: its key, its messages' ticks and its notes."""
        notes = ", ".join(f"{start}–{end}" for start, end in self.notes)
        ends = f"note-offs at ticks {_ticks(self.offs)}"
        if self.track_end is not None:
            ends += f" and the track's end at tick {self.track_end}"
        return (
            f"track {self.track}, channel {self.channel}, MIDI pitch {self.pitch}: "
            f"note-ons at ticks {_ticks(self.ons)} and {ends} are paired first on, "
            f"first off, as the notes {notes}"
        )


class _SoundingNotes(Generic[_Opened]):
    """The notes sounding on one track of a MIDI file, by channel and MIDI pitch.

    A note-on of velocity above 0 starts a note even where a note of its
    channel and pitch is still sounding: every one the file states is a
    note. Several open notes of one channel and pitch close first on, first
    off: a note-off, or a note-on of velocity 0, ends the earliest of them.
    This is the one pairing of note messages in the library; every parser
    that pairs a file's messages itself pairs them here.

    Notes of one channel and pitch sounding over one another are kept as
    groups (:attr:`overlaps`, see :func:`_log_overlaps`): from a note-on
    where none of them sounds to the message after which none does, or to
    the track's end (:meth:`finish`). Only where a group's notes end on
    more than one tick does the pairing rule decide where they end.

    Partitura's score reading of a MIDI file keeps one sounding note per
    channel and pitch: a note-on replaces the note still sounding, which
    Partitura then does not read. ``as_partitura=True`` pairs the messages
    that way, only to number the file's notes as Partitura numbers its own;
    it keeps no groups.
    """

    def __init__(self, track: int = 0, *, as_partitura: bool = False) -> None:
        """Start a track with no note sounding.

        Args:
            track: The track's number, named in its groups.
            as_partitura: Replace a sounding note by a note-on of its key,
                as Partitura's score reading does, instead of opening a
                second one.
        """
        self._track = track
        self._as_partitura = as_partitura
        self._open: dict[tuple[int, int], deque[tuple[_Opened, int | float]]] = {}
        self._groups: dict[tuple[int, int], _Overlap] = {}
        self._overlaps: list[_Overlap] = []

    @property
    def overlaps(self) -> list[_Overlap]:
        """The groups ended in which a note started while one of its key
        sounded, by the tick of their first note-on (then channel and
        pitch); a group still sounding counts once :meth:`finish` ends it."""
        return sorted(self._overlaps, key=lambda g: (g.ons[0], g.channel, g.pitch))

    def start(self, key: tuple[int, int], note: _Opened, tick: int | float) -> None:
        """Open *note* under its ``(channel, pitch)`` *key* at *tick*."""
        if self._as_partitura:
            self._open[key] = deque([(note, tick)])
            return
        notes = self._open.setdefault(key, deque())
        group = self._groups.get(key)
        if group is None:
            group = self._groups[key] = _Overlap(self._track, *key)
        if notes:
            group.stacked += 1
        group.ons.append(tick)
        notes.append((note, tick))

    def end(self, key: tuple[int, int], tick: int | float) -> _Opened | None:
        """Close the earliest open note of *key* at *tick*; None where none is open."""
        notes = self._open.get(key)
        if not notes:
            return None
        note, start = notes.popleft()
        group = self._groups.get(key)
        if group is not None:
            group.offs.append(tick)
            group.notes.append((start, tick))
        if not notes:
            del self._open[key]
            group = self._groups.pop(key, None)
            if group is not None and group.stacked:
                self._overlaps.append(group)
        return note

    def finish(self, tick: int | float) -> list[_Opened]:
        """End the notes still open with the track, at *tick*, its end.

        Returns:
            The notes ended, each key's in the order they started.
        """
        ended: list[_Opened] = []
        for key, notes in self._open.items():
            group = self._groups.pop(key, None)
            for note, start in notes:
                ended.append(note)
                if group is not None:
                    group.notes.append((start, tick))
            if group is not None and group.stacked:
                group.track_end = tick
                self._overlaps.append(group)
        self._open.clear()
        return ended


def _log_overlaps(tracks: Sequence[_SoundingNotes[Any]]) -> None:
    """Log the overlapping notes of a file, its *tracks* paired and finished.

    One ``INFO`` line per group whose notes end on more than one tick
    (:meth:`_Overlap.describe`), track by track, then one for the file:
    how many notes started while a note of their track, channel and MIDI
    pitch sounded, in how many groups, and in how many of these the
    pairing rule decided the notes' ends. Nothing where no note did. The
    lines are the file's parse's log whatever the logger's level
    (:func:`log_for_source`); they name no file, the parse does.
    """
    groups = [group for track in tracks for group in track.overlaps]
    if not groups:
        return
    for group in groups:
        if group.decided:
            log_for_source(module_logger, logging.INFO, group.describe())
    stacked = sum(group.stacked for group in groups)
    decided = sum(group.decided for group in groups)
    log_for_source(
        module_logger,
        logging.INFO,
        f"{_counted(stacked, 'note')} started while a note of "
        f"{'its' if stacked == 1 else 'their'} track, channel and MIDI pitch "
        f"was sounding, in {_counted(len(groups), 'group')} of overlapping "
        f"notes; first on, first off decided where the notes end in "
        f"{decided} of them",
    )


# One note of a MIDI file as its messages state it: onset, MIDI pitch,
# duration, velocity, channel, track and the note-on message's locator.
_StatedNote = tuple[int | float, int, int | float, int, int, int, Locator]

# The velocity, channel and track of one note, as the file's messages state them.
_NoteMessages = tuple[int | None, int | None, int | None]


def _stated_notes(
    mid: mido.MidiFile,
    at: Callable[[int], int | float] | None = None,
    *,
    as_partitura: bool = False,
) -> dict[tuple[int, int], list[_StatedNote]]:
    """Read every note of a MIDI file from its messages, by track and channel.

    A note-on of velocity above 0 starts a note; a note-off, or note-on of
    velocity 0, of the same channel and pitch in the same track ends the
    earliest such note still sounding (:class:`_SoundingNotes`); a note-off
    without a sounding note is ignored, and so is a note no message ends.

    Args:
        mid: The parsed MIDI file.
        at: The time a message's absolute tick is read as (Partitura's
            quantization); the tick itself without it.
        as_partitura: Pair the messages as Partitura's score reading does
            (see :class:`_SoundingNotes`).

    Returns:
        ``(onset, pitch, duration, velocity, channel, track, locator)`` per
        note, keyed by ``(track, channel)``, each channel's notes in the
        order they end; the locator names the note-on message, its steps
        ``track`` and ``message``.
    """
    notes: dict[tuple[int, int], list[_StatedNote]] = {}
    for track_number, track in enumerate(mid.tracks):
        time = 0
        sounding = _SoundingNotes[tuple[int | float, int, Locator]](
            track_number, as_partitura=as_partitura
        )
        for index, message in enumerate(track):
            time += message.time
            if message.type not in ("note_on", "note_off"):
                continue
            onset = at(time) if at is not None else time
            key = (message.channel, message.note)
            if message.type == "note_on" and message.velocity > 0:
                sounding.start(
                    key,
                    (
                        onset,
                        message.velocity,
                        locate(("track", track_number), ("message", index)),
                    ),
                    time,
                )
            elif (opened := sounding.end(key, time)) is not None:
                start, velocity, locator = opened
                notes.setdefault((track_number, message.channel), []).append(
                    (
                        start,
                        message.note,
                        onset - start,
                        velocity,
                        message.channel,
                        track_number,
                        locator,
                    )
                )
    return notes


def _warn_partitura_left_out(mid: mido.MidiFile, source: Source, paired: int) -> None:
    """Warn, once for the file, of the notes Partitura's reading leaves out.

    The file states a note with every note-on of velocity above 0.
    Partitura's score reading pairs *paired* of them (:func:`_stated_notes`
    with ``as_partitura=True``): a note-on of a pitch still sounding on its
    track and channel replaces that note, and a note no message ends is not
    read. Nothing is said where Partitura reads every note.

    Args:
        mid: The parsed MIDI file.
        source: The file, named in the warning.
        paired: The number of notes Partitura's pairing gives.
    """
    stated = sum(
        1
        for track in mid.tracks
        for message in track
        if message.type == "note_on" and message.velocity > 0
    )
    if stated > paired:

        def message(where: str) -> str:
            return (
                f"Partitura leaves out {stated - paired} of the {stated} notes "
                f"{where} states: a note-on of a pitch still sounding on its track "
                f"and channel replaces that note, and a note no message ends is "
                f"not read. ScoreMidiLoader(parser='mido') reads every one."
            )

        # The log names no path: its parse names the file.
        note_for_source(message("the file"), UserWarning.__name__)
        warnings.warn(
            message(f"'{describe_source(source)}'"), UserWarning, stacklevel=4
        )


class _StatedMidiNotes:
    """The notes a MIDI file's messages state, joined to a score reader's notes.

    A score reader (Partitura, music21) makes one part of each track
    holding notes, in the file's order, and keeps no channel or track of a
    note (and Partitura no velocity). It splits a note crossing a barline,
    or of a duration it cannot write, into tied notes: the reader hands the
    first note of such a chain to the join with the chain's whole duration
    (:meth:`add`), each later one to the chain (:meth:`tie`), and every row
    of the chain takes the file note's messages (:meth:`join`).

    The reader's notes of a part and one MIDI pitch are paired with the
    file's notes of that track and pitch. A quantizing reader keeps the
    order of onsets but can move two onsets onto one, and then orders the
    two by duration: the file's notes, in the order of their onsets, take
    the reader's onsets in the order of theirs, and both are paired in the
    order of those onsets and of their durations. Where the reader holds
    another number of such notes than the file states, they keep none
    (nothing is invented and the file is still read), and one
    ``UserWarning`` per file names the first pitch and part.
    """

    def __init__(
        self, source: Source, reader: str, *, as_partitura: bool = False
    ) -> None:
        """Read the notes of the MIDI file *source* from its messages.

        Args:
            source: The MIDI file the reader reads.
            reader: The loader reading the file, named in a warning and
                where mido is missing.
            as_partitura: Pair the messages as Partitura's score reading
                does (see :class:`_SoundingNotes`), so that the file's notes
                are the ones Partitura reads; the notes it leaves out are
                then named in one ``UserWarning``.

        Raises:
            ImportError: If mido is not installed, naming the extra.
        """
        try:
            mid = _read_midi_file(source)
        except ImportError as error:
            raise ImportError(missing_dependency(reader, "mido", "midi")) from error
        self._source = source
        self._reader = reader
        self._by_track: dict[tuple[int, int | None], list[_StatedNote]] = {}
        stated = _stated_notes(mid, as_partitura=as_partitura)
        for channel_notes in stated.values():
            for note in channel_notes:
                self._by_track.setdefault((note[5], note[1]), []).append(note)
        if as_partitura:
            _warn_partitura_left_out(
                mid, source, sum(len(notes) for notes in self._by_track.values())
            )
        #: The tracks holding notes, the track of part ``i`` at index ``i``.
        self.tracks: list[int] = sorted({track for track, _ in self._by_track})
        # The reader's notes handed to the join, each with the rows of its
        # tie chain, and the open chains by the reader's key of each.
        self._notes: list[tuple[int, int | None, Any, Any]] = []
        self._rows: list[list[dict[str, Any]]] = []
        self._chains: dict[Hashable, int] = {}

    def part_id(self, part: int) -> str:
        """The track number of the reader's part *part*, else the part's index."""
        return str(self.tracks[part] if part < len(self.tracks) else part)

    def add(
        self,
        row: dict[str, Any],
        part: int,
        pitch: int | None,
        onset: Any,
        duration: Any,
        chain: Hashable | None = None,
    ) -> None:
        """Hand one of the reader's notes, read as *row*, to the join.

        Args:
            row: The note's row, given its velocity, channel and track by
                :meth:`join`.
            part: The note's part, its index from 0.
            pitch: The note's MIDI pitch.
            onset: The note's onset, in any unit that orders the part's.
            duration: The note's duration, in the unit of *onset*.
            chain: The key of the tie chain the note opens, under which
                :meth:`tie` finds it; none for a note tied to no later one.
        """
        self._notes.append((part, pitch, onset, duration))
        self._rows.append([row])
        if chain is not None:
            self._chains[chain] = len(self._notes) - 1

    def tie(
        self, row: dict[str, Any], duration: Any, chain: Hashable, last: bool
    ) -> bool:
        """Add a note tied to an earlier one, read as *row*, to its chain.

        Args:
            row: The tied note's row; it takes the messages of the chain's
                first note.
            duration: The tied note's duration, added to the chain's.
            chain: The key :meth:`add` opened the chain under.
            last: Whether the note ends the chain (no later note is tied
                to it); the chain is then closed.

        Returns:
            ``False``, and nothing added, where no chain *chain* is open:
            the caller hands the note to :meth:`add` as a note of its own.
        """
        index = self._chains.get(chain)
        if index is None:
            return False
        part, pitch, onset, held = self._notes[index]
        self._notes[index] = (part, pitch, onset, held + duration)
        self._rows[index].append(row)
        if last:
            del self._chains[chain]
        return True

    def join(self) -> None:
        """Write the velocity, channel and track of every note into its rows.

        Each row of a tie chain takes the messages of the chain's first
        note; a note :meth:`messages` cannot join keeps ``None`` for each.
        """
        for rows, (velocity, channel, track) in zip(
            self._rows, self.messages(self._notes)
        ):
            for row in rows:
                row.update(velocity=velocity, channel=channel, track=track)

    def messages(
        self, notes: Sequence[tuple[int, int | None, Any, Any]]
    ) -> list[_NoteMessages]:
        """Return the velocity, channel and track of each of the reader's *notes*.

        Args:
            notes: ``(part, midi_pitch, onset, duration)`` of each of the
                reader's notes, the part its index from 0; onsets and
                durations in any unit that orders them.

        Returns:
            One ``(velocity, channel, track)`` per note, ``None`` each where
            the note cannot be joined.
        """
        by_part: dict[tuple[int, int | None], list[int]] = {}
        for index, (part, pitch, _, _) in enumerate(notes):
            by_part.setdefault((part, pitch), []).append(index)
        messages: list[_NoteMessages] = [(None, None, None)] * len(notes)
        unjoined: list[tuple[int, int | None, int, int]] = []
        for (part, pitch), indices in by_part.items():
            stated = (
                sorted(
                    self._by_track.get((self.tracks[part], pitch), []),
                    key=lambda note: (note[0], note[2], note[4]),
                )
                if part < len(self.tracks)
                else []
            )
            if len(stated) != len(indices):
                unjoined.append((part, pitch, len(indices), len(stated)))
                continue
            ordered = sorted(
                indices, key=lambda index: (notes[index][2], notes[index][3])
            )
            # The file's notes in onset order take the reader's onsets in
            # theirs: two the reader quantized onto one onset are then
            # ordered by duration on both sides.
            onsets = [notes[index][2] for index in ordered]
            paired = sorted(
                zip(onsets, stated),
                key=lambda pair: (pair[0], pair[1][2], pair[1][0], pair[1][4]),
            )
            for index, (_, note) in zip(ordered, paired):
                messages[index] = (note[3], note[4], note[5])
        if unjoined:
            part, pitch, held, stated_count = unjoined[0]
            left = sum(held for _, _, held, _ in unjoined)

            def message(where: str) -> str:
                return (
                    f"{left} of {len(notes)} notes of {where} are left without a "
                    f"velocity, channel and track: {self._reader} holds {held} notes "
                    f"of MIDI pitch {pitch} in part {part}, the file states "
                    f"{stated_count} in its track."
                )

            # The log names no path: its parse names the file.
            note_for_source(message("the file"), UserWarning.__name__)
            warnings.warn(
                message(f"'{describe_source(self._source)}'"), UserWarning, stacklevel=3
            )
        return messages


#: The facts about its time axis each MIDI source's metadata records.
_AXIS_FACTS = ("ticks_per_beat", "end_of_track", "tempo_events", "time_signatures")


class MidiLoader(EventLoader):
    """Abstract base class for MIDI loaders.

    Subclasses must implement:
    - _load_source(): Parse MIDI file into event rows
    - ticks_per_beat: Property returning PPQ

    Every parse records, in the source's metadata, the facts the file states
    about its time axis: ``ticks_per_beat`` (the header's resolution),
    ``end_of_track`` (:attr:`end_of_track`), ``tempo_events`` and
    ``time_signatures`` (see :func:`_stated_meter_and_tempo`). The timeline
    :meth:`create_timeline` builds stays on ticks and carries them as its
    conversion maps and its measure map (:meth:`MidiStore.create_timeline`).
    Every event names its file's parse and, as its ``locator``, the
    MIDI message it was read from: the steps ``track`` and ``message``,
    the track's index in the file and the message's in the track, both from
    0 (a note's note-on message), as in ``[{name: track, value: 1}, {name:
    message, value: 4}]``.

    Notes pair as the messages state them: every note-on of velocity above
    0 starts a note, also where a note of its pitch is still sounding on
    the same track and channel; several such notes close first on, first
    off, a note-off (or a note-on of velocity 0) ending the earliest of
    them. A note-off without a sounding note ends nothing; a note no
    message ends ends with its track, at the tick of the track's last
    message, with a warning.
    """

    _default_unit: ClassVar[TimeUnit] = TimeUnit.ticks
    _event_data_class = MidiEventData

    #: The end of track of the file read last, in ticks; None before a file is read.
    _end_of_track: int | None = None

    def _backends(self) -> tuple[str, ...]:
        """mido reads the file's messages."""
        return ("mido",)

    @property
    @abstractmethod
    def ticks_per_beat(self) -> int | None:
        """Return the ticks per beat (PPQ) if available."""
        ...

    @property
    def end_of_track(self) -> int | None:
        """The end of track of the MIDI file read last, in ticks.

        The tick of the ``end_of_track`` message closing the file's latest
        track: the extent the file states, which may lie after the last
        note's end (MIDI files often close a track one tick after it) and
        never before it. In quarter notes it is
        ``Fraction(end_of_track, ticks_per_beat)``, exactly. Each source's
        metadata records its own (``metadata["sources"][i]["end_of_track"]``).

        Returns:
            The tick, or None before a file is read.
        """
        return self._end_of_track

    @property
    def events(self) -> MidiEventData:
        """The MidiEventData containing all loaded events."""
        return cast(MidiEventData, super().events)

    def clear(self) -> None:
        """Clear all loaded sources and events, and the file read last's state.

        :attr:`ticks_per_beat` and :attr:`end_of_track` answer None again,
        as before a file is read.
        """
        super().clear()
        self._ticks_per_beat = None
        self._end_of_track = None

    def _parse_mido_source(
        self,
        source: Source,
        *,
        parse_durations: bool,
        include_controls: bool,
        include_program_changes: bool,
        on0_means_off: bool,
    ) -> LoadSourceResult:
        """Parse a MIDI file's event stream with mido.

        Args:
            source: The MIDI file: a path or a ZIP archive member.
            parse_durations: Whether to pair note-on and note-off messages.
            include_controls: Whether to emit control-change messages.
            include_program_changes: Whether to emit program-change messages.
            on0_means_off: Whether zero-velocity note-ons end active notes.

        Returns:
            Tuple of MIDI metadata and vectorized event field arrays.

        Raises:
            ImportError: If ``mido`` is not installed, naming the extra.
            ValueError: If the file is no valid MIDI file.
        """
        # The missing extra is named before any file is read.
        try:
            import mido  # noqa: F401
        except ModuleNotFoundError as error:
            raise ImportError(
                missing_dependency(type(self).__name__, error.name, "midi")
            ) from error
        try:
            mid = _read_midi_file(source)
        except (OSError, EOFError, ValueError) as e:
            # mido raises diverse exceptions for invalid files
            raise ValueError(f"Invalid MIDI file {describe_source(source)}: {e}") from e

        self._ticks_per_beat = mid.ticks_per_beat
        self._end_of_track = _end_of_track(mid)

        events = []
        tracks: list[_SoundingNotes[Any]] = []

        for i, track in enumerate(mid.tracks):
            absolute_time = 0
            active_notes = _SoundingNotes[dict[str, Any]](i)
            tracks.append(active_notes)

            for j, msg in enumerate(track):
                absolute_time += msg.time
                locator = locate(("track", i), ("message", j))

                # Handle Note Events
                if msg.type == "note_on" or msg.type == "note_off":
                    channel = msg.channel
                    note = msg.note
                    velocity = msg.velocity

                    is_note_on = msg.type == "note_on" and velocity > 0
                    is_note_off = msg.type == "note_off" or (
                        on0_means_off and msg.type == "note_on" and velocity == 0
                    )

                    if is_note_on:
                        # Start of a note
                        note_event = {
                            "temporal_type": "interval",
                            "event_type": MidiEventType.NOTE,
                            "start": absolute_time,
                            "instant": None,
                            "end": None,  # Will be filled by note_off
                            "duration": None,
                            "midi_pitch": note,
                            "velocity": velocity,
                            "channel": channel,
                            "track": i,
                            "control": None,
                            "value": None,
                            "program": None,
                            "locator": locator,
                        }
                        if parse_durations:
                            active_notes.start(
                                (channel, note), note_event, absolute_time
                            )
                        else:
                            # If not parsing durations, store as instant event (unusual but supported)
                            note_event["temporal_type"] = "instant"
                            note_event["instant"] = absolute_time
                            events.append(note_event)

                    elif is_note_off:
                        # A note-off without a sounding note ends nothing.
                        ended = active_notes.end((channel, note), absolute_time)
                        if parse_durations and ended is not None:
                            ended["end"] = absolute_time
                            ended["duration"] = absolute_time - ended["start"]
                            events.append(ended)

                # Handle Control Changes
                elif msg.type == "control_change" and include_controls:
                    cc_event = {
                        "temporal_type": "instant",
                        "event_type": MidiEventType.CONTROL_CHANGE,
                        "start": None,
                        "instant": absolute_time,
                        "end": None,
                        "duration": None,
                        "control": msg.control,
                        "value": msg.value,
                        "channel": msg.channel,
                        "track": i,
                        # Other fields null
                        "midi_pitch": None,
                        "velocity": None,
                        "program": None,
                        "locator": locator,
                    }
                    events.append(cc_event)

                # Handle Program Changes
                elif msg.type == "program_change" and include_program_changes:
                    pc_event = {
                        "temporal_type": "instant",
                        "event_type": MidiEventType.PROGRAM_CHANGE,
                        "start": None,
                        "instant": absolute_time,
                        "end": None,
                        "duration": None,
                        "program": msg.program,
                        "channel": msg.channel,
                        "track": i,
                        # Other fields null
                        "midi_pitch": None,
                        "velocity": None,
                        "control": None,
                        "value": None,
                        "locator": locator,
                    }
                    events.append(pc_event)

            # A note no message ends ends with its track.
            unended = active_notes.finish(absolute_time)
            if parse_durations and unended:
                noun, verb, ends = (
                    ("note", "is", "it ends")
                    if len(unended) == 1
                    else ("notes", "are", "they end")
                )
                message = (
                    f"{len(unended)} {noun} on track {i} of {source.name} {verb} "
                    f"not ended by a note-off; {ends} with the track, at tick "
                    f"{absolute_time}."
                )
                note_for_source(message, UserWarning.__name__)
                warnings.warn(message)
                for note_event in unended:
                    note_event["end"] = absolute_time
                    note_event["duration"] = absolute_time - note_event["start"]
                    events.append(note_event)

        _log_overlaps(tracks)

        metadata = {
            "format": "midi",
            "parser": "mido",
            "type": mid.type,
            "ticks_per_beat": mid.ticks_per_beat,
            "end_of_track": self._end_of_track,
            **_stated_meter_and_tempo(mid),
            "num_tracks": len(mid.tracks),
            "length_seconds": mid.length,
        }

        if not events:
            return metadata, {}
        table = pa.Table.from_pylist(events)
        columns = {name: table.column(name) for name in table.column_names}
        if "instant" in columns:
            starts = columns.get(
                "start",
                pa.chunked_array([pa.nulls(len(events), type=columns["instant"].type)]),
            )
            instants = columns["instant"]
            if pa.types.is_null(instants.type):
                columns["start"] = starts
            elif pa.types.is_null(starts.type):
                columns["start"] = instants
            else:
                columns["start"] = pc.coalesce(starts, instants)
            del columns["instant"]
        fields: dict[str, np.ndarray | pa.Array | pa.ChunkedArray] = dict(columns)
        return metadata, fields

    def _stated_axis(self) -> dict[str, Any]:
        """The time-axis facts the loaded sources state, for one timeline.

        One source states its own. Several, whose events share one ticks
        axis, state a fact when every source states it alike; the end of
        track is the latest. A fact the sources state differently is left
        out, since a resolution, tempo map or meter of one file is no fact
        of the others, and its key is listed under ``disagreeing_facts``.
        Nothing warns here: :meth:`MidiStore.create_timeline` warns where a
        timeline is built without the facts left out.

        Returns:
            The facts of :data:`_AXIS_FACTS` the sources agree on, and
            ``disagreeing_facts``, the keys of those they state differently,
            when there are any.
        """
        sources = self._source_metadata
        if not sources:
            return {}
        axis: dict[str, Any] = {}
        ends = [meta["end_of_track"] for meta in sources if "end_of_track" in meta]
        if ends:
            axis["end_of_track"] = max(ends)
        disagreeing: list[str] = []
        for key in _AXIS_FACTS:
            if key == "end_of_track":
                continue
            values = [meta.get(key) for meta in sources]
            if all(value == values[0] for value in values):
                if values[0] is not None:
                    axis[key] = values[0]
            else:
                disagreeing.append(key)
        if disagreeing:
            axis["disagreeing_facts"] = disagreeing
        return axis

    @property
    def store(self) -> "MidiStore":
        """Return a MidiStore wrapping the loader's events.

        The single MidiEventData is split into notes and controls
        for consistent interface with ScoreStore. The store's metadata
        holds the loader's (:attr:`metadata`) and, at its top level, the
        time-axis facts the sources state (``ticks_per_beat``,
        ``end_of_track``, ``tempo_events``, ``time_signatures``), from
        which it builds the timeline's conversion maps and measure map.
        A fact several sources state differently is left out, and its key
        listed under ``disagreeing_facts`` (:meth:`_stated_axis`); reading
        the store never warns.

        Returns:
            A MidiStore with notes and controls separated.
        """
        from timetoalign.loader.midi.store import MidiStore

        return MidiStore.from_data(
            self.events, metadata={**self.metadata, **self._stated_axis()}
        )

    def create_timeline(
        self,
        uid: str | None = None,
        store_filters: dict[str, dict[str, Any]] | None = None,
        include_stores: list[str] | None = None,
        exclude_stores: list[str] | None = None,
        flatten: bool = False,
        *,
        attach_cmaps: bool = True,
    ) -> Timeline:
        """Create the ticks timeline of the loaded file, with its stated axis.

        The timeline stays on ticks, the file's own unit, and reaches the
        units the file states through what it states
        (:meth:`MidiStore.create_timeline`): quarters at the file's
        resolution, seconds from its tempo map, and its bars as a measure
        map. It is as long as the file states, its end of track, and
        locked. Every ID it mints comes from the loader's minter.

        Args:
            uid: Unique ID for the parent timeline. Auto-generated if None.
            store_filters: Per-data filter kwargs to apply before timeline
                creation.
            include_stores: Only include these data (default: all non-empty).
            exclude_stores: Exclude these data from the timeline.
            flatten: If True, merge all events into a single parent timeline.
            attach_cmaps: If True (default), attach the conversion maps and
                the measure map the file states; if False, none.

        Returns:
            The ticks timeline.

        Warns:
            UserWarning: If several sources state a fact of the axis
                differently, so that the timeline carries none for it
                (:meth:`MidiStore.create_timeline`).
        """
        return self.store.create_timeline(
            uid=uid,
            store_filters=store_filters,
            include_stores=include_stores,
            exclude_stores=exclude_stores,
            flatten=flatten,
            attach_cmaps=attach_cmaps,
            minter=self._id_minter,
        )
