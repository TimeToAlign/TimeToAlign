"""PartituraLoader: Load scores using partitura."""

from __future__ import annotations

import bisect
from collections.abc import Callable
from fractions import Fraction
from numbers import Integral
from typing import Any

from timetoalign.core.backends import suppressed_backend_warnings

with suppressed_backend_warnings():
    import partitura as pt
    import partitura.score as pts

from timetoalign.core import NumberType, TimeUnit
from timetoalign.core.events import (
    spelled_pitch,
    spelled_pitch_name,
    split_alteration,
)
from timetoalign.loader._sources import Source, on_disk, source_record
from timetoalign.loader.base import LOCATOR, locate
from timetoalign.loader.midi.base import _StatedMidiNotes

from .base import ScoreLoader, _coordinate_struct, _label_number
from .events import ScoreEventType
from .store import ScoreStore
from .stores import (
    AnnotationEventData,
    ControlEventData,
    MeasureData,
    MidiNoteEventData,
    NoteEventData,
)

# The formats whose files state note IDs (MusicXML's ``id``, MEI's
# ``xml:id``, a match file's score-note IDs). Partitura numbers the notes of
# every other format itself (kern, MIDI, MuseScore's conversions).
_STATED_NOTE_ID_SUFFIXES = frozenset({".xml", ".musicxml", ".mxl", ".mei", ".match"})

# Flow control marker types (constant tuple, defined once)
_FLOW_MARKER_TYPES = (
    pts.Ending,
    pts.DaCapo,
    pts.DalSegno,
    pts.Fine,
    pts.Segno,
    pts.Coda,
    pts.ToCoda,
)

# Control event types to capture
_CONTROL_EVENT_TYPES = (
    pts.TimeSignature,
    pts.KeySignature,
    pts.Tempo,
    pts.Direction,
    pts.Slur,
)


def _signatures_in_force(part: pts.Part) -> Callable[[int], str | None]:
    """Return the time signature *part* states in force at a division position.

    A signature reads ``"<beats>/<beat type>"``; a position before the first
    one has none.
    """
    signatures = sorted(part.time_sigs, key=lambda signature: signature.start.t)
    starts = [signature.start.t for signature in signatures]

    def signature_at(position: int) -> str | None:
        index = bisect.bisect_right(starts, position) - 1
        if index < 0:
            return None
        signature = signatures[index]
        return f"{signature.beats}/{signature.beat_type}"

    return signature_at


class PartituraLoader(ScoreLoader):
    """Load symbolic scores using partitura.

    Supports MusicXML (fully typed) and MIDI (quantized).
    Returns ScoreStore with category-specific data.

    A note is a ``ScoreNote``, a rest a ``Rest``. The notes of a MIDI file
    (``.mid``, ``.midi``, ``.smf``, ``.kar``) are ``MidiNote`` s: the file states their MIDI
    pitches, and the spelling, staff and voice Partitura gives them are its own estimate, so
    their table (``MidiNoteEventData``) holds the MIDI pitch (``midi_pitch``) and none of
    those. Partitura's score reading keeps no velocity, channel or track; they are read
    from the file's messages with mido and joined to Partitura's notes by part (one per
    track holding notes), MIDI pitch and onset order, null where the two disagree on how
    many notes of a pitch a track holds (one ``UserWarning`` per file).
    A score's note stores its spelling as ``specific_pitch`` ``{fifths, octave}``.

    A fractional alteration Partitura gives a note is split into whole accidentals and the
    note's ``cents`` (as music21's is). Known issue: Partitura reads a fractional MusicXML
    ``<alter>`` (a quarter-tone) as no alteration, so a MusicXML note it reads states no
    deviation in ``cents``.

    A note keeps the ID its file states (MusicXML ``id``, MEI ``xml:id``, a
    match file's score-note ID); a note without one, and every note of a
    format that states none (kern, MIDI), gets an ID minted by the
    loader's minter. Partitura's own numbering (``n0``, ``P1-s1-v1-el3``)
    is never an ID.

    Every event names its file's parse and, as its ``locator``, its
    place in Partitura's reading of the file: the steps ``part`` and
    ``element``, the part's index and the object's in the part's
    ``iter_all()``, from 0; a repeat's start and end the steps ``part``,
    ``repeat`` and ``boundary`` (``part=0, repeat=1, boundary=start`` /
    ``boundary=end``). Where the file states a key of its own, a step
    ``key`` follows: a note's ID (as above), a measure's number as the file
    writes it (MusicXML ``number``, MEI ``n``; Partitura's
    ``Measure.name``), as in ``part=0, element=3, key=12a``.

    The measure table holds one row per measure of the score, read from
    the first part (every part states the same measures): its label as the
    source writes it (``mn``, Partitura's ``Measure.name``; ``mn_int`` where
    the label is an integer), the time signature in force (``timesig``),
    its position and its length.

    All TTA timelines start at coordinate 0.  When partitura reports negative
    quarter-beat onsets (anacrusis notes that precede the first full measure),
    this loader shifts every event coordinate so that the earliest onset maps
    to 0.0.  The magnitude of that shift is available as
    :attr:`anacrusis_offset` and is also stored in
    ``ScoreStore.metadata["anacrusis_offset"]`` so that downstream consumers
    (e.g. ``MatchfileLoader``) can apply the same correction when comparing
    raw partitura coordinates against this loader's stored values.

    The shift is equivalent to the offset of a ``ShiftMap`` whose forward
    direction is ``raw_partitura_coord → TTA_coord`` (i.e. adding the offset).
    Its ``InverseMap`` (subtracting the offset) converts TTA coordinates back
    to raw partitura space when needed.
    """

    def __init__(self, **kwargs: Any) -> None:
        """Initialize PartituraLoader.

        Args:
            **kwargs: Additional arguments passed to parent ScoreLoader.
        """
        super().__init__(**kwargs)
        self._anacrusis_offset: Fraction | float = Fraction(0)

    @property
    def anacrusis_offset(self) -> Fraction | float:
        """Quarter-beat shift applied to normalise anacrusis coordinates.

        Equal to ``-min(raw_partitura_onset)`` across all notes in the most
        recently loaded source, a ``Fraction`` when the onsets are exact and
        a ``float`` only when partitura states the earliest one as a float.
        Zero when the score has no anacrusis (i.e. the first note starts at
        or after beat 0).

        Use this value to convert a raw partitura coordinate ``c`` to the TTA
        coordinate stored on the resulting timeline: ``tta_coord = c + offset``.
        Conversely, ``raw_coord = tta_coord - offset``.
        """
        return self._anacrusis_offset

    def _backends(self) -> tuple[str, ...]:
        """Partitura reads the score."""
        return ("partitura",)

    def _load_source(self, source: Source) -> ScoreStore:
        """Load score and return ScoreStore."""
        return self._do_load(source)

    def _do_load(self, source: Source) -> ScoreStore:
        """Core loading logic for a single source file.

        Partitura reads files on disk only: a member of a ZIP archive is read
        from its copy (:func:`~timetoalign.loader.materialize`), and an error
        Partitura raises then names the archive and the member.
        """
        with suppressed_backend_warnings(), on_disk(source) as path:
            # Without forcing, Partitura keeps the IDs a file states and
            # leaves the other notes without one.
            score = pt.load_score(str(path), force_note_ids=False)
        stated_ids = source.suffix.lower() in _STATED_NOTE_ID_SUFFIXES
        # A MIDI file states MIDI pitches; Partitura's spelling is its estimate.
        note_type = ScoreEventType.note_for(source.suffix)

        # Flatten parts
        parts = []
        if isinstance(score, pts.Score):
            parts = score.parts
        elif isinstance(score, (pts.Part, pts.PartGroup)):
            parts = [score] if isinstance(score, pts.Part) else score.children
        elif isinstance(score, list):
            parts = score

        note_rows = []
        measure_rows = []
        control_rows = []
        annotation_rows = []
        has_rests = False
        # A MIDI file's messages state each note's velocity, channel and
        # track, which Partitura's score reading keeps none of, and its
        # tracks the parts: Partitura's ids of them renumber the tracks.
        file_notes = (
            _StatedMidiNotes(source, type(self).__name__, as_partitura=True)
            if note_type == ScoreEventType.MIDI_NOTE
            else None
        )

        for part_idx, part in enumerate(parts):
            if file_notes is not None:
                part_id = file_notes.part_id(part_idx)
            else:
                part_id = getattr(part, "id", f"P{part_idx+1}")

            # Get quarter beat mapping — use quarter_map, NOT beat_map.
            # beat_map is time-signature-relative in partitura; quarter_map
            # always returns quarter-note positions regardless of time sig.
            beat_map = part.quarter_map  # divs -> quarter beats

            # Partitura's quarter map is a float interpolation, but its input
            # positions and quarter durations are integer division counts.
            # Integrate those exact durations ourselves so rational coordinates
            # do not depend on reconstructing a Fraction from a float.
            quarter_duration_changes: list[tuple[int, int]] | None = []
            for time_value, duration_value in part.quarter_durations():
                if isinstance(duration_value, Integral) and not isinstance(
                    duration_value, bool
                ):
                    exact_duration = int(duration_value)
                elif isinstance(duration_value, float) and duration_value.is_integer():
                    exact_duration = int(duration_value)
                else:
                    quarter_duration_changes = None
                    break
                quarter_duration_changes.append((int(time_value), exact_duration))

            if quarter_duration_changes:
                deduplicated_changes: list[tuple[int, int]] = []
                for change in quarter_duration_changes:
                    if (
                        deduplicated_changes
                        and deduplicated_changes[-1][0] == change[0]
                    ):
                        deduplicated_changes[-1] = change
                    else:
                        deduplicated_changes.append(change)
                quarter_duration_changes = deduplicated_changes

            first_div = int(part.first_point.t)

            def exact_quarter_delta(start: int, end: int) -> Fraction | None:
                """Integrate exact quarter duration between two positions."""
                changes = quarter_duration_changes
                if not changes:
                    return None

                def duration_at(time_value: int) -> int | None:
                    """Return the divisions per quarter in force at *time_value*.

                    ``None`` before the first change.
                    """
                    current: int | None = None
                    for change_time, change_duration in changes:
                        if change_time > time_value:
                            break
                        current = change_duration
                    return current

                if end < start:
                    result = exact_quarter_delta(end, start)
                    return -result if result is not None else None

                current = start
                result = Fraction(0)
                duration = duration_at(current)
                if duration is None or duration == 0:
                    return None
                for change_time, change_duration in changes:
                    if change_time <= current:
                        continue
                    if change_time >= end:
                        break
                    result += Fraction(change_time - current, duration)
                    current = change_time
                    duration = change_duration
                    if duration == 0:
                        return None
                result += Fraction(end - current, duration)
                return result

            first_measure = next(
                (
                    obj
                    for obj in part.iter_all(include_subclasses=True)
                    if isinstance(obj, pts.Measure)
                ),
                None,
            )
            anacrusis_correction = Fraction(0)
            if first_measure is not None and first_measure.end is not None:
                actual_duration = exact_quarter_delta(
                    int(first_measure.start.t), int(first_measure.end.t)
                )
                first_time_signature = next(
                    (
                        time_signature
                        for time_signature in part.time_sigs
                        if time_signature.start.t <= first_measure.start.t
                    ),
                    None,
                )
                if actual_duration is not None and first_time_signature is not None:
                    normal_duration = Fraction(
                        int(first_time_signature.beats) * 4,
                        int(first_time_signature.beat_type),
                    )
                    if actual_duration < normal_duration:
                        anacrusis_correction = actual_duration

            def exact_quarter_position(div_val: int) -> Fraction | None:
                """Return a division position in exact quarter-note units."""
                delta = exact_quarter_delta(first_div, div_val)
                return delta - anacrusis_correction if delta is not None else None

            # Cache beat_map calls: many notes share divisions or measure starts
            beat_map_cache: dict[int, float] = {}

            def cached_beat_map(div_val: int) -> float:
                """Return cached float result of beat_map(div_val)."""
                result = beat_map_cache.get(div_val)
                if result is None:
                    result = float(beat_map(div_val))
                    beat_map_cache[div_val] = result
                return result

            # Cache exact conversions; a float map is retained only as the
            # value-only fallback for a genuinely non-rational Partitura map.
            beat_coordinate_cache: dict[int, Fraction | float] = {}

            def cached_beat_coordinate(div_val: int) -> Fraction | float:
                """Return the exact or value-only quarter position."""
                if div_val not in beat_coordinate_cache:
                    exact = exact_quarter_position(div_val)
                    beat_coordinate_cache[div_val] = (
                        exact if exact is not None else cached_beat_map(div_val)
                    )
                return beat_coordinate_cache[div_val]

            # ===== Single pass: collect all objects by type =====
            measures_list: list[pts.Measure] = []
            notes_and_rests: list[pts.Note | pts.Rest | pts.GraceNote] = []
            flow_markers: list = []
            control_objects: list = []
            annotation_objects: list = []

            # Each object's place in Partitura's reading of the part.
            places: dict[int, tuple[tuple[str, int], ...]] = {}
            for k, obj in enumerate(part.iter_all(include_subclasses=True)):
                places[id(obj)] = (("part", part_idx), ("element", k))
                if isinstance(obj, pts.Measure):
                    measures_list.append(obj)
                elif isinstance(obj, (pts.Note, pts.Rest, pts.GraceNote)):
                    notes_and_rests.append(obj)
                elif isinstance(obj, _FLOW_MARKER_TYPES):
                    flow_markers.append(obj)
                elif isinstance(obj, pts.Words):
                    annotation_objects.append(obj)
                elif isinstance(obj, _CONTROL_EVENT_TYPES):
                    control_objects.append(obj)

            # Build measure map for MC lookup
            measures = sorted(measures_list, key=lambda m: m.start.t)
            measure_starts = [m.start.t for m in measures]

            def get_mc(t: int) -> int:
                """Return the measure count (MC, 1-based) of the measure containing *t*.

                A position before the first measure gives 1.
                """
                idx = bisect.bisect_right(measure_starts, t) - 1
                return idx + 1 if idx >= 0 else 1

            # Build measure_number_map cache: MC -> measure number string
            has_mn_map = hasattr(part, "measure_number_map")
            mn_cache: dict[int, str] = {}
            if has_mn_map:
                for i, m in enumerate(measures):
                    mc = i + 1
                    mn_cache[mc] = str(part.measure_number_map(m.start.t))

            def get_mn(mc: int, start_t: int) -> str:
                """Get measure number string, using cache when possible."""
                cached = mn_cache.get(mc)
                if cached is not None:
                    return cached
                if has_mn_map:
                    result = str(part.measure_number_map(start_t))
                    mn_cache[mc] = result
                    return result
                return str(mc)

            # Pre-cache beat_map values for all measure starts
            # (these are reused heavily during note processing)
            measure_start_qb: dict[int, float] = {}
            for m_start in measure_starts:
                measure_start_qb[m_start] = cached_beat_map(m_start)
                # Also warm up the Fraction cache for measure starts
                cached_beat_coordinate(m_start)

            # ===== Extract Flow Control from part.repeats =====
            repeat_start_mcs: set[int] = set()
            repeat_end_mcs: set[int] = set()  # last MC inside each repeat

            if hasattr(part, "repeats") and part.repeats:
                for r, rep in enumerate(part.repeats):
                    start_mc = get_mc(rep.start.t)
                    repeat_start_mcs.add(start_mc)

                    qb_start = cached_beat_coordinate(rep.start.t)
                    control_rows.append(
                        {
                            LOCATOR: locate(
                                ("part", part_idx), ("repeat", r), ("boundary", "start")
                            ),
                            "name": "RepeatStart",
                            "temporal_type": "instant",
                            "event_type": "RepeatStart",
                            "quarterbeats": _coordinate_struct(qb_start),
                            "duration_qb": None,
                            "mc": start_mc,
                            "mn": get_mn(start_mc, rep.start.t),
                            "mc_onset": None,
                            "mn_onset": None,
                            "subtype": "RepeatStart",
                            "value": None,
                            "text": "||:",
                            "voice": None,
                            "staff": None,
                            "part_id": part_id,
                        }
                    )

                    if rep.end:
                        # rep.end.t is the downbeat of the measure after the
                        # repeat or, when the piece ends with it, the end of
                        # the last bar; either way the number of measure starts
                        # before it is the 1-indexed MC of the repeat's last bar.
                        last_mc_in_repeat = bisect.bisect_left(
                            measure_starts, rep.end.t
                        )

                        repeat_end_mcs.add(last_mc_in_repeat)

                        qb_end = cached_beat_coordinate(rep.end.t)
                        control_rows.append(
                            {
                                LOCATOR: locate(
                                    ("part", part_idx),
                                    ("repeat", r),
                                    ("boundary", "end"),
                                ),
                                "name": "RepeatEnd",
                                "temporal_type": "instant",
                                "event_type": "RepeatEnd",
                                "quarterbeats": _coordinate_struct(qb_end),
                                "duration_qb": None,
                                "mc": last_mc_in_repeat,
                                "mn": get_mn(last_mc_in_repeat, rep.end.t),
                                "mc_onset": None,
                                "mn_onset": None,
                                "subtype": "RepeatEnd",
                                "value": None,
                                "text": ":||",
                                "voice": None,
                                "staff": None,
                                "part_id": part_id,
                            }
                        )

            # ===== Extract Endings (Volta) and other flow control markers =====
            # ending_mcs: MC -> volta number, for every MC an ending spans.
            # Navigation directions in implicit X-measures are attached to the
            # preceding playable row in the measure-table convention. Target
            # markers remain on their own row.
            ending_mcs: dict[int, int] = {}  # MC -> volta number
            marker_names: dict[int, str] = {}
            jump_bwd: dict[int, str] = {}
            jump_fwd: dict[int, str] = {}
            play_until: dict[int, str] = {}
            fine_mcs: set[int] = set()
            implicit_mcs = {
                i + 1
                for i, measure in enumerate(measures)
                if str(getattr(measure, "name", "")).startswith("X")
            }

            for obj in flow_markers:
                marker_mc = get_mc(obj.start.t)
                qb = cached_beat_coordinate(obj.start.t)

                if isinstance(obj, pts.Ending):
                    ending_num = getattr(obj, "number", 1)
                    try:
                        num = int(ending_num)
                    except (TypeError, ValueError):
                        num = 1
                    # Like a repeat end, obj.end.t is the downbeat after the
                    # ending's last bar, so the measure starts before it count
                    # up to that bar's MC.
                    last_mc = (
                        max(marker_mc, bisect.bisect_left(measure_starts, obj.end.t))
                        if obj.end is not None
                        else marker_mc
                    )
                    for ending_mc in range(marker_mc, last_mc + 1):
                        ending_mcs[ending_mc] = num
                elif isinstance(
                    obj,
                    (
                        pts.DaCapo,
                        pts.DalSegno,
                        pts.Fine,
                        pts.Segno,
                        pts.Coda,
                        pts.ToCoda,
                    ),
                ):
                    if isinstance(obj, pts.Segno):
                        marker_names[marker_mc] = "segno"
                    elif isinstance(obj, pts.Coda):
                        marker_names[marker_mc] = "coda"
                    elif isinstance(obj, pts.Fine):
                        fine_mc = (
                            marker_mc - 1 if marker_mc in implicit_mcs else marker_mc
                        )
                        marker_names[fine_mc] = "fine"
                        fine_mcs.add(fine_mc)
                    if isinstance(obj, pts.DaCapo):
                        jump_bwd[marker_mc] = "start"
                    elif isinstance(obj, pts.DalSegno):
                        jump_bwd[marker_mc] = "segno"

                control_rows.append(
                    {
                        LOCATOR: locate(*places[id(obj)]),
                        "name": type(obj).__name__,
                        "temporal_type": "instant",
                        "event_type": type(obj).__name__,
                        "quarterbeats": _coordinate_struct(qb),
                        "duration_qb": None,
                        "mc": marker_mc,
                        "mn": get_mn(marker_mc, obj.start.t),
                        "mc_onset": None,
                        "mn_onset": None,
                        "subtype": type(obj).__name__,
                        "value": (
                            float(ending_mcs.get(marker_mc, 1))
                            if isinstance(obj, pts.Ending)
                            else None
                        ),
                        "text": type(obj).__name__,
                        "voice": None,
                        "staff": None,
                        "part_id": part_id,
                    }
                )

            # Partitura drops MusicXML coda identifiers, but retains the
            # implicit X2/X3 measures at those destinations. Associate each
            # such destination with its navigation instruction.
            coda_index = 0
            for marker_mc, target in jump_bwd.items():
                if marker_mc not in implicit_mcs:
                    continue
                coda_index += 1
                coda_name = f"{coda_index + 1}e"
                marker_names[marker_mc] = coda_name
                jump_fwd[marker_mc] = coda_name
                if target == "start":
                    play_until[marker_mc] = "segno"

            # D.S. directions in these scores return to the Fine section.
            for marker_mc, target in jump_bwd.items():
                if target == "segno" and fine_mcs:
                    play_until[marker_mc] = "fine"

            # Directions in implicit X-measures execute after the preceding
            # playable measure; other directions stay on their own row.
            jump_rows = {}
            for mc, target in jump_bwd.items():
                row_mc = mc - 1 if mc in implicit_mcs else mc
                if 1 <= row_mc <= len(measures):
                    jump_rows[row_mc] = (target, play_until.get(mc))

            # Process Measures. Every part states the score's measures, so
            # the first part's are the measure table: one row per measure.
            signature_at = _signatures_in_force(part)
            for i, m in enumerate(measures if part_idx == 0 else ()):
                qb_start = cached_beat_coordinate(m.start.t)
                qb_end = cached_beat_coordinate(m.end.t)
                dur = qb_end - qb_start
                mc = i + 1
                label = None if m.name is None else str(m.name)

                measure_rows.append(
                    {
                        LOCATOR: locate(*places[id(m)], key=m.name),
                        "name": label,
                        "temporal_type": "interval",
                        "event_type": "Measure",
                        "quarterbeats": _coordinate_struct(qb_start),
                        "duration_qb": _coordinate_struct(dur),
                        "mc": mc,
                        "mn": label,
                        "mn_int": _label_number(label),
                        "timesig": signature_at(m.start.t),
                        # Flow control fields
                        "start_repeat": mc in repeat_start_mcs,
                        "end_repeat": mc in repeat_end_mcs,
                        "volta": ending_mcs.get(mc),
                        "markers": marker_names.get(mc),
                        "jump_bwd": jump_rows.get(mc, (None, None))[0],
                        # As the jump itself, where it goes on is stated on
                        # the playable row before an implicit measure, and
                        # not a second time on that measure's own row.
                        "jump_fwd": (
                            jump_fwd[mc + 1]
                            if mc + 1 in jump_fwd and mc + 1 in implicit_mcs
                            else None if mc in implicit_mcs else jump_fwd.get(mc)
                        ),
                        "play_until": jump_rows.get(mc, (None, None))[1],
                        "fine": mc in fine_mcs,
                        "part_id": part_id,
                    }
                )

            # Process Notes/Rests (from pre-collected list)
            for obj in notes_and_rests:
                is_rest = isinstance(obj, pts.Rest)
                if is_rest:
                    has_rests = True

                # Temporal
                start_div = obj.start.t
                dur_div = obj.duration if hasattr(obj, "duration") else 0

                qb_start = cached_beat_coordinate(start_div)
                qb_end = cached_beat_coordinate(start_div + dur_div)
                dur_qb = qb_end - qb_start

                # MC context
                mc = get_mc(start_div)
                mn = get_mn(mc, start_div)

                # mc_onset: offset from measure start
                if mc > 0 and mc <= len(measure_starts):
                    m_start_div = measure_starts[mc - 1]
                    # Use cached float values to compute onset, then convert
                    mc_onset = qb_start - cached_beat_coordinate(m_start_div)
                else:
                    mc_onset = Fraction(0)

                # Pitch: a MIDI file's note states its MIDI pitch alone
                # (Partitura's spelling, staff and voice are its estimate);
                # a score's note its letter, alteration and octave.
                is_midi_note = note_type == ScoreEventType.MIDI_NOTE and not is_rest
                midi = None
                specific_pitch = None
                cents = None
                if not isinstance(obj, pts.Rest) and hasattr(obj, "midi_pitch"):
                    midi = int(obj.midi_pitch)
                    if not is_midi_note and getattr(obj, "step", None) is not None:
                        signs, cents = split_alteration(obj.alter or 0)
                        specific_pitch = spelled_pitch(obj.step, signs, int(obj.octave))

                stated = getattr(obj, "id", None) if stated_ids else None
                common = {
                    LOCATOR: locate(*places[id(obj)], key=stated),
                    # Minted by NoteEventData.from_dicts when None.
                    "id": stated,
                    "temporal_type": "interval" if dur_qb > 0 else "instant",
                    "event_type": ScoreEventType.REST if is_rest else note_type,
                    "quarterbeats": _coordinate_struct(qb_start),
                    "duration_qb": _coordinate_struct(dur_qb),
                    "mc": mc,
                    "mn": mn,
                    "mc_onset": _coordinate_struct(mc_onset),
                    "mn_onset": None,
                    "part_id": part_id,
                }
                if is_midi_note and file_notes is not None:
                    # The velocity, channel and track are joined from the
                    # file's messages. Partitura splits a note at a barline
                    # into tied notes, the file's note being the first with
                    # the chain's whole duration.
                    note_rows.append({**common, "name": None, "midi_pitch": midi})
                    first = obj
                    while (earlier := getattr(first, "tie_prev", None)) is not None:
                        first = earlier
                    last = getattr(obj, "tie_next", None) is None
                    if first is obj or not file_notes.tie(
                        note_rows[-1], obj.duration, id(first), last
                    ):
                        file_notes.add(
                            note_rows[-1],
                            part_idx,
                            midi,
                            start_div,
                            obj.duration,
                            chain=None if last else id(obj),
                        )
                    continue
                note_rows.append(
                    {
                        **common,
                        "name": (
                            spelled_pitch_name(
                                specific_pitch["fifths"], specific_pitch["octave"]
                            )
                            if specific_pitch is not None
                            else None
                        ),
                        "timesig": None,
                        "duration": None,
                        "nominal_duration": None,
                        "scalar": None,
                        "specific_pitch": specific_pitch,
                        "cents": cents,
                        "midi": midi,
                        "tpc": (
                            None if specific_pitch is None else specific_pitch["fifths"]
                        ),
                        "octave": (
                            None if specific_pitch is None else specific_pitch["octave"]
                        ),
                        "tied": None,
                        "gracenote": (
                            "grace" if isinstance(obj, pts.GraceNote) else None
                        ),
                        "chord_id": None,
                        "voice": getattr(obj, "voice", None),
                        "staff": getattr(obj, "staff", None),
                    }
                )

            # Process control events (from pre-collected list)
            for obj in control_objects:
                qb = cached_beat_coordinate(obj.start.t)
                obj_mc = get_mc(obj.start.t)
                control_rows.append(
                    {
                        LOCATOR: locate(*places[id(obj)]),
                        # ID auto-generated from event_type (class name)
                        "name": obj.__class__.__name__,
                        # Control objects are stored as point events here;
                        # their Partitura end marker is not exported as an
                        # interval coordinate.
                        "temporal_type": "instant",
                        "event_type": obj.__class__.__name__,
                        "quarterbeats": _coordinate_struct(qb),
                        "duration_qb": None,
                        "mc": obj_mc,
                        "mn": get_mn(obj_mc, obj.start.t),
                        "mc_onset": None,
                        "mn_onset": None,
                        "subtype": obj.__class__.__name__,
                        "value": None,
                        "text": str(obj),
                        "voice": getattr(obj, "voice", None),
                        "staff": getattr(obj, "staff", None),
                        "part_id": part_id,
                    }
                )

            # Process annotation events (from pre-collected list)
            for obj in annotation_objects:
                qb = cached_beat_coordinate(obj.start.t)
                obj_mc = get_mc(obj.start.t)
                annotation_rows.append(
                    {
                        LOCATOR: locate(*places[id(obj)]),
                        # ID auto-generated from event_type
                        "name": getattr(obj, "text", str(obj)),
                        "temporal_type": "instant",
                        "event_type": "Text",
                        "quarterbeats": _coordinate_struct(qb),
                        "duration_qb": None,
                        "mc": obj_mc,
                        "mn": get_mn(obj_mc, obj.start.t),
                        "mc_onset": None,
                        "mn_onset": None,
                        "subtype": "Text",
                        "text": getattr(obj, "text", str(obj)),
                        "staff": getattr(obj, "staff", None),
                        "part_id": part_id,
                    }
                )

        if file_notes is not None:
            file_notes.join()

        offset = self._normalise_anacrusis(
            note_rows, measure_rows, control_rows, annotation_rows
        )
        self._anacrusis_offset = offset
        for rows in (note_rows, measure_rows, control_rows, annotation_rows):
            self._stamp_rows(rows, source, [row[LOCATOR] for row in rows])

        # Build data: a MIDI file's notes are MidiNotes, without spelling,
        # staff or voice.
        notes_class = (
            MidiNoteEventData
            if note_type == ScoreEventType.MIDI_NOTE
            else NoteEventData
        )
        notes_data = notes_class.from_dicts(
            note_rows,
            unit=TimeUnit.quarters,
            number_type=NumberType.fraction,
            minter=self._id_minter,
            has_rests=has_rests,
        )

        measures_data = (
            MeasureData.from_dicts(
                measure_rows,
                unit=TimeUnit.quarters,
                number_type=NumberType.fraction,
                minter=self._id_minter,
            )
            if measure_rows
            else MeasureData.empty()
        )

        controls_data = (
            ControlEventData.from_dicts(
                control_rows,
                unit=TimeUnit.quarters,
                number_type=NumberType.fraction,
                minter=self._id_minter,
            )
            if control_rows
            else ControlEventData.empty()
        )

        annotations_data = (
            AnnotationEventData.from_dicts(
                annotation_rows,
                unit=TimeUnit.quarters,
                number_type=NumberType.fraction,
                minter=self._id_minter,
            )
            if annotation_rows
            else AnnotationEventData.empty()
        )

        return ScoreStore(
            notes=notes_data,
            measures=measures_data,
            controls=controls_data,
            annotations=annotations_data,
            metadata={
                "format": "score",
                "parser": "partitura",
                **source_record(source, "source"),
                "has_rests": has_rests,
                "anacrusis_offset": offset,
            },
        )
