# MIDI loader tests

The MIDI tests cover the two supported interpretations of MIDI data:

- `PerformanceMidiLoader` uses mido for event-stream data and returns `MidiEventData`.
- `ScoreMidiLoader` uses Partitura (or mido, `parser="mido"`) for quantized score data and returns
  `MidiEventData` too.

`MidiEventData` adds `midi_pitch`, `velocity`, `channel`, `track`, `control`, `value`, and
`program`: what a MIDI file states of its messages. `midi_pitch` is the one name of a MIDI pitch
column in the library; no MIDI store has a column `pitch`. No MIDI store contains `voice`, `staff`
or `part_id`: a MIDI track states none of them. A loader's events end with `locator` (the message read, the
steps `track=<i>, message=<j>`) and `parse_id` (the file's parse), the two columns a timeline moves into
its registry rows (`tests/loader/README.md`, "Parses and locators").

## Test files

| File | Remaining coverage |
|---|---|
| `test_performance.py` | Performance-file event-type and extent golds, plus synthetic loader coverage. |
| `test_harmonization.py` | Canonical same-file comparisons between performance and score loaders. |
| `test_score.py` | Beethoven score loading, empty-file failure, the wider score schema, and the end of track of both parsers. |
| `test_store.py` | Base and score event-data schemas, nullability, construction, and inheritance. |
| `test_tempo_and_bars.py` | The tempo map, the bars, the timeline's length, the stated facts of synthetic and real files, and the C-Map columns of a group of MIDI timelines, on all three loaders. |
| `test_bundle.py` | `MidiStore` splitting, empty stores, extension, mapping protocol, summaries, and timelines. |
| `conftest.py` | Downloaded MIDI specimen paths and synthetic shared event data. |

## Note type

A MIDI file states its notes by their MIDI pitch, a velocity, the channel of the note-on and its
track, and no spelling: every MIDI loader names its note rows `MidiNote`
(`MidiEventType.NOTE == "MidiNote"`, asserted as the literal, so the constant cannot drift back
to the abstract `Note`), a MIDI file of a score included. What proves it:

- `supra_raw.mid` read by `PerformanceMidiLoader` counts exactly `{"MidiNote": 30092,
  "ControlChange": 4}` by event type (the whole dictionary compared, so no row is left typed
  `Note`).
- The Beethoven score file read by `ScoreMidiLoader` (Partitura) counts exactly
  `{"MidiNote": 3751}`; the rows of the velocity tests, both parsers, are all `MidiNote`, and
  their minted IDs take the type's prefix (`midinote_…`).
- A synthetic file of two tracks (track 0: C4 on channel 0; track 1: E4 on channel 9) read by
  `PerformanceMidiLoader` is read back by `get_events().get_field(MidiNote)` as the two
  `MidiNote`s with `(pitch, velocity, channel, track)` `(60, 100, 0, 0)` and `(64, 90, 9, 1)`, in
  ticks: the channel and the track the file states are the note's members, read from the raw
  columns.
- `MidiStore.from_data` puts the `MidiNote` rows into `notes` (the store fixtures are typed
  `MidiNote`, as the loaders write them).

## Performance loader

`test_performance.py` also pins unique raw-performance-file behavior that score parsing cannot
cover.

- A C4 note-on at tick 0 and note-off 480 ticks later becomes one note with pitch 60 and duration
  480.
- With controls enabled, the concrete store type is exactly `MidiEventData`, contains all seven
  performance columns, and omits `voice`, `staff`, and `part_id`.
- A program change at 0, note at 240, control change at 480, and note end at 960 produce starts
  `[0.0, 240.0, 480.0]`, ends `[None, None, 960.0]`, coordinate range `(0.0, 960.0)`, timeline
  length 960, and group ID `perf:dlt_1`.
- `supra_raw.mid` produces 30,096 total events: 30,092 notes and 4 control changes. Its coordinate
  range is `(0.0, 277776.0)`, its created timeline has length 277776 (its end of track, which is
  also its last note-off; see "Timeline length"), and it constructs a `TimelineGroup` named
  `supra`.

## A pitch sounding again before its note ends

A MIDI file may start a note of a pitch while an earlier note of that pitch, track and channel is
still sounding (a sequencer re-striking a held key). Every note-on of velocity above 0 states a
note, so every one is a row: a pairing that keeps one open note per pitch and replaces it on the
next note-on loses the earlier note without a word, and the file then reads fewer notes than it
has note-ons. The rule the loaders apply, the one implementation behind every parser that pairs
the messages itself (`PerformanceMidiLoader`, `ScoreMidiLoader(parser="mido")`, and the reading
of the file joined to a score reader's notes): several open notes of one pitch on one track and
channel close **first on, first off**. A note-off, or a note-on of velocity 0, ends the earliest
note of its track, channel and pitch still open; a note-off with no open note is ignored; a note
still open at the end of its track ends there (the tick of the track's last message) with one
`UserWarning` per track.

What proves it is a file the test writes with mido (480 ticks per quarter, one track, so the
expected rows are worked out from the messages by hand), read by `PerformanceMidiLoader` and
`ScoreMidiLoader(parser="mido")`, each compared as the multiset of `(start, pitch, duration,
velocity, channel, track)` and as the row count:

- **Two notes overlapping.** C4 on at 0 (velocity 100), on again at 240 (velocity 90), off at 480,
  off at 720: `(0, 60, 480, 100, 0, 0)` and `(240, 60, 480, 90, 0, 0)`. The replacing pairing gave
  the one note `(240, 60, 240, 90, 0, 0)`; last-on-first-off would give `(0, 60, 720, 100, …)` and
  `(240, 60, 240, 90, …)`. Only first-on-first-off gives the two rows above.
- **Three deep.** D4 on at 1,000, 1,100, 1,200 (velocities 10, 20, 30), off at 1,300, 1,400,
  1,500: `(1000, 62, 300, 10, …)`, `(1100, 62, 300, 20, …)`, `(1200, 62, 300, 30, …)`. The
  velocities tell the order of closing apart: last-on-first-off would give durations 500, 300 and
  100.
- **Keys stay apart.** A note-off of D4 on channel 1 at 1,050 ends nothing of channel 0 (it
  closes no note and is ignored), and an E4 on channel 1 from 1,000 to 1,600 is its own note,
  `(1000, 64, 600, 50, 1, 0)`.
- **A velocity-0 note-on ends a note.** F4 on at 2,000 (velocity 80), note-on of velocity 0 at
  2,240, a second F4 on at 2,100 in between (velocity 70), ended by a note-off at 2,400:
  `(2000, 65, 240, 80, …)` and `(2100, 65, 300, 70, …)`; the velocity-0 message starts no note.

The file has 8 note-ons of velocity above 0 and the loaders read exactly 8 notes. A second file
whose one track holds a G4 note-on at 0 that no message ends, its track closed by its
`end_of_track` at 960, gives `(0, 67, 960, 64, 0, 0)` and exactly one `UserWarning` naming the
one unended note.

**Partitura reads fewer notes, and says so.** Partitura's score reading keeps one sounding note
per track, channel and pitch: a note-on of a pitch still sounding replaces that note, which it
then never reads, and a note no message ends is not read either. The loader cannot make Partitura
read them; it can make the loss visible and keep the join right. The reading of the file joined to
Partitura's notes (`ScoreMidiLoader`'s default path, `PartituraLoader` on a MIDI file) pairs the
messages as Partitura does, through the same pairing in its Partitura mode, so every note
Partitura holds still finds the file's note of its number and takes its velocity, channel and
track. Each of the two paths then emits exactly one `UserWarning` per file naming how many of the
file's notes (its note-ons of velocity above 0) Partitura left out, pointing to
`ScoreMidiLoader(parser='mido')`. On the file above, worked by hand from Partitura's rule: C4
keeps only the second note, ended at 480, `(240, 60, 240, 90, 0, 0)`; D4 only the third, ended at
1,300, `(1200, 62, 100, 30, 0, 0)` (the note-offs at 1,400 and 1,500 end nothing); E4 on channel 1
stays `(1000, 64, 600, 50, 1, 0)`; F4 only the second, ended by the velocity-0 note-on,
`(2100, 65, 140, 70, 0, 0)`. Four notes of eight, and the warning reads `Partitura leaves out 4
of the 8 notes '<path>' states: …`. `ScoreMidiLoader`'s default path is pinned on these rows in
ticks; `PartituraLoader`, which writes quarters from its own first onset, on the multiset of
`(pitch, velocity, channel, track)` (the velocities 90, 30, 50, 70 tell the joined notes apart).
A file holding a G4 note-on no message ends and an A4 from 0 to 480 (velocity 60) gives
Partitura's one note `(0, 69, 480, 60, 0, 0)` and the warning names `1 of the 2 notes` (a file
of no note Partitura reads is not used: Partitura's pitch spelling fails on it, before the
loader sees a note). A file
without overlaps or unended notes gives no such warning: the fractional-unit test below counts
exactly one `UserWarning` on `Chopin_op10_no3_p01.mid`, its join's.

**The pairing says where it decided.** Only where notes of one track, channel and MIDI pitch
sound over one another and end on more than one tick does first on, first off decide where they
end; there the loaders that pair the file themselves (`performance`, `score-mido`, both the mido
path) log one `INFO` line per such group, and one line per file whenever any note started while
a note of its key sounded. The lines are the parse's log whatever the logger's level (the test
leaves the levels at their defaults, which give no `INFO`), and they name no file: the parse
does, and a path in the log would differ from machine to machine. Their text is pinned exactly,
read off the file the test writes (480 ticks per beat, one track): channel 3, pitch 50 on at 0
and 452, off at 473 and 2,165, and channel 0, pitch 62 on at 0 and 10, off at 20 and 20. The
parse's log is exactly

```
INFO: track 0, channel 3, MIDI pitch 50: note-ons at ticks 0, 452 and note-offs at ticks 473, 2165 are paired first on, first off, as the notes 0–473, 452–2165
INFO: 2 notes started while a note of their track, channel and MIDI pitch was sounding, in 2 groups of overlapping notes; first on, first off decided where the notes end in 1 of them
```

(the second key's offs share one tick, so it has no line of its own), and the notes read are
`(0, 50, 473)`, `(452, 50, 1713)`, `(0, 62, 20)`, `(10, 62, 10)`. A file without overlapping
notes has no log.

A group still sounding at the end of its track is ended there: the mido path ends a note no
message ends at the track's last tick (the end-of-track message's), so that tick is one of the
group's ends, and the group's line lists every note, those the track's end ended last. On 0,
on 10, off 20, end of track at 30 (pitch 60): first on, first off gives 0–20 and 10–30 (the other
way round 0–30 and 10–20), so the rule decided, and the log is exactly

```
UserWarning: 1 note on track 0 of eot.mid is not ended by a note-off; it ends with the track, at tick 30.
INFO: track 0, channel 0, MIDI pitch 60: note-ons at ticks 0, 10 and note-offs at ticks 20 and the track's end at tick 30 are paired first on, first off, as the notes 0–20, 10–30
INFO: 1 note started while a note of its track, channel and MIDI pitch was sounding, in 1 group of overlapping notes; first on, first off decided where the notes end in 1 of them
```

with the notes `(0, 60, 20)` and `(10, 60, 20)`, and the warning still shown. On 0, on 10 and no
note-off before the end at 30, both notes end at 30 whichever way they are paired: no group
line, the summary ends `in 0 of them`, the warning reads `2 notes … are not ended by a note-off;
they end with the track, at tick 30.`

Overlap lines come only from the library's own pairing of a file's messages. Music21Loader and
PartituraLoader join their parser's notes to the file's messages; those notes are paired by
their parser, so this section's first file read by either logs no overlap line: Music21Loader
gives no log, PartituraLoader only Partitura's warning (`Partitura leaves out 2 of the 4 notes
the file states: …`). The Partitura path of
`ScoreMidiLoader` logs none of this either (its pairing keeps no groups); the file of the section
above, read by its default path, has the log
`UserWarning: Partitura leaves out 4 of the 8 notes the file states: …`, the warning's whole
text with `the file` where the shown warning names the file's path (`'<path>'`): a log names no
path, since its parse names the file, so it reads the same on every machine. That warning is
still shown, unchanged. The library's warnings about the file being read are recorded
in its log whatever the warning filters: under `simplefilter("ignore")` that read shows nothing
and has the same log.

A real file of this kind is `RM-G026.MID` of the RWC music database (88 such overlaps, 10,475
note-ons of velocity above 0); it is not among the downloaded test data, so the synthetic file
above stands for it: its counts are the same check at a size a reader can work out by hand.

## Same-file harmonization

`test_harmonization.py` is authoritative for downloaded performance files because it loads each
input with both loader implementations.

| Input | Exact assertions |
|---|---|
| `supra_raw.mid` | Both loaders produce 30,092 notes and maximum end tick 277,776.0. |
| `Chopin_op10_no3_p01.mid` | Both loaders produce 451 notes and identical pitch histograms; MIDI 59 is most frequent with 50 occurrences. |

Performance MIDI can contain controls that score parsing omits. Harmonization therefore compares
note events rather than total raw message counts.

## Score mido fast path

The optional ``ScoreMidiLoader(parser="mido")`` path parses note intervals directly from the MIDI
event stream instead of through Partitura. Its tests pin the raw-file note count,
first and last note start ticks, and pitch sum against ``PerformanceMidiLoader`` with controls and
program changes disabled, because both paths then apply the same message-level pairing rules. A
quantized score MIDI test separately pins each parser's note count, pitch multiset, and first-note
coordinates: pitch content must agree, while partitura may use structurally derived coordinates.
The tests also pin the mido tick resolution and the exact ``MidiEventData`` column list of both
parsers, the same list, without voice, staff, or part identifiers. ``quantization_unit``, which
only Partitura applies, is rejected for this path with ``ValueError``.

## No guess of Partitura's reaches the store

Partitura's score parse of a MIDI file gives each note a spelling (its pitch-spelling estimate), a
staff (a default: it creates every note without one), a voice and a part (numbers it gives the
file's tracks and channels: in its default mode a part per track holding notes, counted from 0,
and a voice per channel of that track, counted from 1; with `estimate_voice_info` its voice
estimate where the mode leaves a voice unset). None of these is a fact of the file, so the
default path stores none of them: its column list is exactly the mido path's. The loader takes no
`part_voice_assign_mode`, `estimate_voice_info` or `estimate_key`: they changed only voices, parts
and key signatures the store does not hold. What the file does state, the channel of each
note-on and the track it is in, is stored as `channel` and `track`, read from the messages as the
velocity is (below).

## Score velocities, channels and tracks

A MIDI note states its velocity in its note-on message, and its channel there too; the track is
the one the message is in. Both score parsers write these into `velocity`, `channel` and `track`;
none is invented, and none is left out where the file states one. Partitura's score parse pairs
note-ons with note-offs but drops all three, so the default path reads them from the same file in
the same pairing and joins them to Partitura's notes by note number (Partitura numbers its notes
`n0`, `n1`, … in its own pairing order), checking that the note of that number has the row's
onset, pitch and duration.

The expected values come from the bytes, never from the loader: the test reads each file with
`mido`, pairs every note-on (velocity above 0) with a note-off or zero-velocity note-on of the
same track, channel and pitch, first on, first off (above), and takes `(start tick, MIDI pitch, duration in ticks,
velocity, channel, track)` of every note. Each parser's notes, read as the same tuple, must equal
that multiset exactly, so a velocity, channel or track joined to the wrong note fails as surely
as a missing one. The channels and tracks the Beethoven quartet states are pinned as counted from
its bytes, `(channel, track)` per note: `(0, 1)` 1,230, `(1, 2)` 1,039, `(2, 3)` 840, `(3, 4)`
642, on both parsers (the counts are literals in the test, so that a reading of the file that
agreed with a wrong loader would still fail). The velocities themselves are also pinned as written in the files:

| File | Notes | Velocities |
|---|---|---|
| `beethoven_op18.mid` | 3,751 | 100 on every note |
| `beethoven_mtd.mid` | 16 | 80 on every note |
| `rachmaninoff_piano.mid` | 111 | 112 on 98 notes, 127 on 13 |

`rachmaninoff_piano.mid` is the one that tells a correct join from a wrong one: its two values are
spread over notes of different pitches and positions. The Beethoven quartet is checked on both
parsers (`parser="mido"` reads the event stream directly); the two small files on the default
parser.

**Quantized times.** With `quantization_unit`, Partitura moves every note-on and note-off time to
the nearest multiple of the unit (ties to the even multiple) before pairing, so a note's onset is
its quantized note-on time and its duration the quantized note-off time minus the quantized onset.
The join must apply the same quantization, or no quantized note would find its number. The test
loads `rachmaninoff_piano.mid` with `quantization_unit=10` and quantizes the `mido` reading in the
test itself (`10 * round(tick / 10)` on each message time, Python's `round` ties to even as
Partitura's does): the loaded `(onset, pitch, duration, velocity)` multiset must equal that one
exactly, velocities 112 on 98 notes and 127 on 13 as unquantized.

**A fractional unit is quantized as Partitura quantizes it.** Partitura accepts a unit that is not
an integer and then returns float times (`2.5 * round(tick / 2.5)`, e.g. 12.5), which its note
array stores as integer divisions. The join compares the file's notes at the times `quantize`
returns, unaltered: the loader does not make them integral itself, so a note whose quantized onset
or duration is fractional does not equal Partitura's integer row and keeps an empty velocity, with
the one warning. Truncating the times to integers in the loader would instead join such notes by a
rule Partitura does not state. The test loads `vienna_1x22/Chopin_op10_no3_p01.mid` with
`quantization_unit=2.5` and pins the result: 288 of the 451 velocities are null and exactly one
`UserWarning` names `288 of 451 notes` (truncation gives 99 of 451). The parse's log holds that
warning's whole text, Partitura's first such note `'n7'` (onset 677, pitch 40, duration 1772)
included, with `the file` in place of the file's path.

**A note that cannot be joined is read without a velocity, channel or track.** The file is valid MIDI and Partitura
reads it; the join only reproduces Partitura's numbering, which a Partitura release could change.
Such a change must not make the file unreadable, nor give a note another note's velocity: every
note whose number does not name a note of equal onset, pitch and duration keeps an empty velocity,
channel and track, and one `UserWarning` per file names the first such note and points to
`parser="mido"`. The test
simulates a renumbering by replacing the file's reading with the same list rotated by one place
(note `n{i}` then meets the file's note `i + 1`) on `rachmaninoff_piano.mid`, where no two
consecutive notes agree in onset, pitch and duration. It asserts:

- every one of the 111 velocities, channels and tracks is null, while `(start, pitch, duration)`
  of every note still equals the `mido` reading (the file is read whole, only what the join gives
  is left out);
- exactly one warning is raised, of class `UserWarning`, with the exact text naming the count
  (`111 of 111 notes`), the file's path and Partitura's first note `'n0'` (onset 0, pitch 24,
  duration 106); the first loaded row, Partitura's `n0` (rows keep Partitura's order), is
  asserted to have these three values, so the literal is tied to the file and not to the
  loader's message alone. The parse's log holds the same text with `the file` in place of the
  quoted path: a log names no path, its parse names the file. Every row's ID is minted (`note_…`): a MIDI file states no note IDs,
  and Partitura's numbering serves the velocity join only, whichever parser reads the file.

## End of track

A MIDI file states its extent in the `end_of_track` message closing each track: the tick at which
the track ends, the sum of its delta times. The file ends where its latest track ends, which may
lie after the last note's end (many files close a track one tick after it) and never before it.
Every MIDI loader exposes that tick as `end_of_track`, and each source's metadata records it.

The test writes a type-1 file with mido whose two tracks end at ticks the test chooses: a meta
track closed at tick 1, a note track whose only note (tick 0 to 1,440) is followed by its
`end_of_track` one tick later, at 1,441. Both `ScoreMidiLoader` parsers (Partitura and mido) and
`PerformanceMidiLoader` must answer 1,441, not the last note's end (1,440) and not the first
track's end (1); the source metadata says 1,441 too. A loader that has read nothing answers
`None`. A second file whose meta track ends after its notes (at 2,000, the note again ending at
1,440) answers 2,000: the latest track decides, whatever it holds.

`clear()` forgets the file read last: each of the three loaders, having read the first file
(1,441, 480 ticks per quarter), answers `None` for both `end_of_track` and `ticks_per_beat` after
`clear()`, as one that has read nothing, and the file read next (the 2,000 one) answers its own
2,000 and 480. A value surviving `clear()` would be the previous file's, stated of none.

## Tempo map and bars

A Standard MIDI File states three facts about its time axis besides its end of track: its
resolution (ticks per quarter, the header), its tempo map (`set_tempo`, microseconds per quarter)
and its bars (`time_signature`). Every MIDI loader records the last two per source, as the file
states them: `tempo_events`, `(tick, microseconds per quarter)` pairs, and `time_signatures`,
`(tick, numerator, denominator)` triples, integers both, sorted by tick, a later message at the
same tick (in track order, then message order) replacing an earlier one. The timeline a MIDI
loader creates stays on ticks and reaches the other units through what the file states: the
exact ticks→quarters `LinearMap`, a ticks→seconds `TableMap` and a measure map. All three
loaders (`ScoreMidiLoader` with either parser, `PerformanceMidiLoader`) must state the same axis
for the same file, so every synthetic case runs on all three.

What proves it is the arithmetic of the standard, done by hand on files the test writes with
mido in `tmp_path`, and the fact that what is read is written back.

**Tempo map.** The seconds at a tick are the sum over the tempo segments before it of
Δticks · µs / (ppq · 10⁶). The map's knots are tick 0, every tempo change and the end of track,
its seconds exact `Fraction`s. Equality alone cannot tell a float from a `Fraction` at the dyadic
values of these files (`1.5 == Fraction(3, 2)` holds), so the test checks the type as well: every
seconds value the map writes must be a `[numerator, denominator]` pair of integers, never a JSON
number, before the knots are compared with `==` on `Fraction` literals. One query lies off the
binary grid: 160 ticks on the first file are 160 · 500000 / (480 · 10⁶) = 1/6 s, which no float
equals. The map's own arithmetic (`_evaluate`, the un-expressed lane every reader of a map goes
through before writing the result on its target axis) must give exactly `Fraction(1, 6)`, of type
`Fraction`; an interpolation in doubles would give a dyadic ratio near it and fail.

| File | Knots (tick, seconds) | Checks |
|---|---|---|
| ppq 480, 500,000 µs at 0, 250,000 at 960, end 1,920 | (0, 0), (960, 1), (1920, 3/2) | 480 ticks → 1/2 s, 1,440 → 5/4 s (inside the second segment: 1 + 480 · 250000 / 480·10⁶) |
| ppq 480, no `set_tempo`, end 960 | (0, 0), (960, 1) | the SMF default 500,000 µs per quarter: 960 · 500000 / 480·10⁶ = 1 |

Past the end of track the map extrapolates linearly with the tempo in force there: 2,400 ticks →
3/2 + 480 · 250000 / 480·10⁶ = 7/4 s on the first file. The public answers are written in the
seconds axis's own number type, `float`, as every map into seconds answers (the map declares no
other, since the manifest writes no number type for a map and a restored map would answer
otherwise): the call gives 0.5, 1.25 and 1.75, each exact in binary, and a timestamp asked for a
fraction gives the exact value of that float, `Fraction(5, 4)` at 1,440 ticks but
`Fraction(1/6)` (the double nearest 1/6, not 1/6) at 160 ticks; the test pins both, so that a
change of this rule shows. The exact values are the anchors, which the manifest writes as
`[numerator, denominator]` pairs (`[3, 2]`), and the test reads them there.

**Bars.** Bars run from tick 0, each the length of its signature (numerator · 4 / denominator
quarters); every time signature message starts a new bar, so a bar it interrupts keeps the length
it actually has; the last bar may be cut short by the end of track, and a bar that would start at
the end of track is not counted. A file without `time_signature` has 4/4, the SMF default. The
measure map counts bars from 1 and states no printed number (an SMF states none, so the Measure
Map standard's default applies). Expected rows, by hand:

- ppq 480, 4/4 at 0, 3/4 at 1,920, 2/4 at 2,880 (inside the 3/4 bar), end 4,800, that is
  quarters 0, 4, 6 and 10: four bars, `(count, qstamp, signature, nominal, actual)` =
  `(1, 0, 4/4, 4, 4)`, `(2, 4, 3/4, 3, 2)`, `(3, 6, 2/4, 2, 2)`, `(4, 8, 2/4, 2, 2)`.
- ppq 480, no `time_signature`, end 2,640 (5.5 quarters): `(1, 0, 4/4, 4, 4)`,
  `(2, 4, 4/4, 4, 3/2)`; and a 3/4 at the end of track itself adds no bar.
- 6/8 and 19/16 stay as written: 6/8 at 0, 19/16 at 1,440, end 3,720 (ppq 480): `(1, 0, 6/8, 3,
  3)`, `(2, 3, 19/16, 19/4, 19/4)`.

The measure map is read through the timeline (`timeline.measure_map`), whose ticks axis reaches
it through a ticks→quarters `LinearMap` chained before the `MeasureRecordMap`, so the timeline
writes `measure_maps` and the `ChainMap` in its manifest (on the bars file above, with the two
tempi: the chain's `LinearMap` has scalar `[1, 480]`, its `MeasureRecordMap` names the one
measure-map entry, and the tempo knots are (0, 0), (960, 1), (4800, 3)). `Timeline.from_dict` of the written
manifest must give an equal measure map, and writing the restored timeline must give the same
dictionary: nothing the file states is lost on the way.

**Several sources.** A loader holding several files puts their events on one ticks axis, so the
timeline states a fact of that axis only where every file states it alike; the end of track is
the latest. Two files at 480 ticks per quarter, both at 250,000 µs from tick 0, ending at 960 and
1,920, give the knots (0, 0), (1920, 1) and one bar (1,920 ticks are four quarters), without a
warning. Two files that state 250,000 and 500,000 µs, and 4/4 and 3/4 at tick 0, give no seconds
map and no measure map at all (falling back to the default tempo or meter would state one neither
file states); the fact they share still holds: the quarters map (480 ticks → 1 quarter).

The disagreement is told once, where it costs something: when a timeline is built without the
facts left out. Reading the loader does not warn: `repr(loader)`, `len(loader)`,
`loader["notes"]` and `loader.store` (which records the keys under `disagreeing_facts`, here
`["tempo_events", "time_signatures"]`) emit no warning at all, since a notebook displaying a
loader would otherwise warn on every display. `create_timeline()` emits exactly one
`UserWarning`, whose text names the number of sources and both keys
(`The 2 MIDI sources of this timeline state different tempo_events, time_signatures; the
timeline carries none of them`), attributed to the test's own line (the warning's `filename` is
the test module): the user sees the call that built the timeline, not a line of the library.
With `attach_cmaps=False` the timeline carries no maps anyway, so nothing is left out because the
sources disagree, and no warning is emitted.

**Real file.** `score/beethoven_op18.mid` (480 ticks per quarter) is checked against values read
from its bytes, not from the loader: the test scans the file's messages with mido itself and the
literals below were read off that scan. It states 14 `set_tempo` messages, at ticks 0, 15,360,
37,440, 37,920, 52,800, 53,280, 191,040, 191,520, 306,240, 306,720, 340,320, 340,560, 430,560
and 532,800, and its tracks end at 534,240. The tempo map's knot ticks must be these 14 and the
end of track (15 knots), and on every segment the slope must be exactly the segment's
microseconds over 480 · 10⁶ (352,941 µs on the first). Its bars, counted by hand from the
signatures the scan lists (a pickup of 1/4, then 2/2, 3/4, 1/4, 7/8 and 2/16 sections, each
section a whole number of bars), are 290, every one of its signature's full length. Three
signatures at one tick (1/4, 2/2, 1/4 at 30,720, quarter 64) leave the last in force: bar 19 is
`(19, 64, 1/4, 1, 1)`; bar 121 is `(121, 897/2, 2/16, 1/2, 1/2)`; and the 3/4 at its end of track
(quarter 1,113) adds no bar, so the last is `(290, 1109, 2/2, 4, 4)`. `score/beethoven_mtd.mid` (1/8 at 0, 4/4 at 240, 500,000 µs at 0, end 6,960) gives
by hand five bars, `(1, 0, 1/8, 1/2, 1/2)`, `(2, 1/2, 4/4, 4, 4)`, `(3, 9/2, …)`,
`(4, 17/2, …)`, `(5, 25/2, 4/4, 4, 2)`, and a seconds map of two knots, (0, 0) and
(6960, 29/4).

## Timeline length

A MIDI file states its extent: its end of track (above). The timeline a MIDI loader creates is
as long as the file states, the end of track, and locked, as a score whose measures state its
length is (`tests/loader/README.md`, "Loaded timelines are locked where the source states their
length"): content added later must not lengthen a stated extent silently. The length is the
larger of the end of track and the last event's end; in a valid file no event ends after its
track does, so it is the end of track. It does not depend on `attach_cmaps`: the extent is a fact
of the file, not a conversion. The bars end there too, so the measure map's total actual length
is the timeline's length.

What proves it is a file whose end of track lies after its last note, so the two candidate
lengths differ, on all three loaders: the synthetic file above with its note from 0 to 480 and
its meta track ending at 1,920 gives a timeline of length 1,920, locked, with and without
`attach_cmaps`, and the bars' total length is 4 quarters = 1,920 / 480. The lock bites: an event
starting at 1,921 is refused with `ValueError`, and the length stays 1,920. A `MidiStore` built
from the events alone (`MidiStore.from_data(loader.events)`, no metadata) states no end of track:
its timeline keeps the length its last event gives, 480, and stays unlocked.

The real files' lengths are derived from their bytes, not from the loader: the end of track of a
file is the largest, over its tracks, of the sum of the track's delta times, read with mido.

| File | Ticks per quarter | End of track | Last note-off | Timeline length |
|---|---|---|---|---|
| `performance/supra_raw.mid` | 570 | 277,776 | 277,776 | 277,776 |
| `score/beethoven_op18.mid` | 480 | 534,240 | 532,776 | 534,240 |
| `score/beethoven_mtd.mid` | 480 | 6,960 | 6,959 | 6,960 |

`supra_raw.mid` ends its track with its last note-off, so its pinned length (277,776, in
"Performance loader" above) is unchanged. `beethoven_mtd.mid` closes its track one tick after its
last note: its length is 6,960 = 29/2 quarters · 480, the bars' total (1/2 + 3 · 4 + 2 quarters).
`beethoven_op18.mid` and `rachmaninoff_perf.mid` (11,537, equal to its last note-off) are pinned
in `tests/loader/test_loaded_timelines_locked.py`, `beethoven_mtd.mid` with its bars here.

## Timestamp tables in a group

Every MIDI timeline carries two C-Maps of the same default names, `ticks_to_quarters` and
`ticks_to_seconds`, so a group of two MIDI timelines holds each name twice. The group's timestamp
table must still head every column with a name of its own: the rule (`tests/timelines/README.md`,
"Every C-Map column has a name of its own") keeps a map's name where the table holds it once and
qualifies it by its timeline, `<timeline id>:<map name>`, where it holds it twice. The measure map
is no column: it is read through `Timeline.measure_map`, and its chain (the second ticks→quarters
`LinearMap` and the `MeasureRecordMap`) is not among the timeline's conversion maps.

What proves it, on all three loaders, with two files written by the test: `a`, 4/4 at 0, the SMF
default tempo, end of track 1,920 (4 quarters, 1,920 · 500000 / (480 · 10⁶) = 2 seconds); `b`, 4/4
at 0, `set_tempo` 250000 at 0, end of track 3,840 (8 quarters, 3,840 · 250000 / (480 · 10⁶) = 2
seconds). Each timeline alone has a measure map and its own table's columns are its id,
`ticks_to_quarters`, `ticks_to_seconds`. The group of the two, asked for its stored rows, gives
with `format="table"` and with `format="dataframe"` (`units=False`) the columns `a`, `b`,
`a:ticks_to_quarters`, `a:ticks_to_seconds`, `b:ticks_to_quarters`, `b:ticks_to_seconds` (`a` and
`b` standing for the two timelines' ids) and the rows: ticks 0 and 1,920 on `a`, 0 and 3,840 on
`b`; quarters 0 and 4 on `a`, 0 and 8 on `b`, exact `Fraction`s in the frame; seconds 0.0 and 2.0
on both. The frame's default headers add the unit, `a:ticks_to_quarters (quarters)`.

## Score loader and stores

The Beethoven score test pins 3,751 events, the tick resolution 480 the file header states, Partitura metadata with four
parts, and populated `midi_pitch` data. An empty MIDI file must raise `EOFError`. `MidiEventData`
retains its declared nullable fields, `midi_pitch` among them and no `pitch`, and can be
constructed from dictionaries.

`MidiStore` tests require notes and controls to split into the correct child stores while retaining
metadata. Empty stores have empty data and default metadata. Extension merges each category and
updates metadata. Mapping keys, iteration, items, lookup, membership, and length use the canonical
`notes`, `controls` order. Summary counts are exact. Timeline conversion creates the two expected
children at offset zero with the original note/control counts; each child is named after its store
and carries a minted id, so the tests find it by name.

The ticks→quarters map a `MidiStore` offers divides by the file's tick resolution exactly:
at 480 PPQ, 240 ticks answer `Fraction(1, 2)` and 960 ticks `Fraction(2, 1)`. The answer type is
asserted, because a map built on the float `1 / 480` computes in floats and answers `0.5`, which
compares equal to `Fraction(1, 2)`.

All exact counts, ticks, schemas, IDs, and extents use equality; there are no `pytest.approx` calls
in the MIDI-loader tests.

## Running the tests

From the repository root:

```bash
python -m pytest --runslow tests/loader/midi
```
