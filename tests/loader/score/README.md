# Symbolic score loader tests

These tests validate the symbolic score loaders against exact source-derived values. TSV data
loaded by `Ms3Loader` is authoritative whenever loaders are compared.

## Test files

| File | Remaining coverage |
|---|---|
| `conftest.py` | Seven specimen definitions, source lookup, size guards, `.flow.csv` parsing, a timeline's flow in the form of that file, and the stress score's repair. |
| `test_score_parsing_matrix.py` | CSV modes, folded counts, loader/format combinations, exact flow-control profiles, each loader's played default flow against the target, cross-loader counts, and pinned parser differences. |
| `test_flow_gold.py` | The gold flows played from the ms3 measures tables (see "Gold flows"), and the signs a loader writes as flow control (see "Signs written as flow control"). |
| `test_loaders.py` | MS3 coordinate and duration semantics, pitch schema, Partitura measure/MIDI regressions, shared `mc_onset`, anacrusis offsets, ticks only at a named resolution (see "Ticks only at a stated resolution" below), music21's exact tuplet positions and measure labels (see "Music21 positions are music21's exact values" below), and parquet round trips. |
| `test_cross_validation.py` | Exact Chopin note-count, MIDI-pitch and pitch-name agreement across MS3, Partitura, and Music21; measure onsets only where the source states them (see "Cross-loader parity" below); the type each loader gives its notes (see "The type of a note" below). |
| `test_measuremap_loader.py` | MeasureMap expansion, validation, schema, and comparison with MS3. |
| `test_flow_csv_validation.py` | Right-open ranges, exact atomic boundaries, and live Partitura boundaries. |
| `test_partitura_exactness.py` | Exact Partitura coordinate pairs, instant nulls, flattened timelines, and agreement with Partitura's float map. |
| `test_ms3_facets.py` | `Ms3Loader`'s companion discovery in both corpus layouts and its reading of empty note cells, and its refusal of a measure without a count or a length (see "MS3 facet discovery", "MS3 empty note cells" and "MS3 measures without a count or a length" below). |
| `test_verovio_loader.py` | `VerovioLoader` on MEI fixtures and specimens: exact onsets, kept ids, measures as structure, ties, grace notes, repeats, movements, the physical timeline, music21 parity, Verovio's expansion against the played flow control (see below). |
| `test_verovio_ids.py` | `VerovioLoader`'s minted timeline ids when the root's id is given (see "Ids of a given root" below). |
| `test_audiveris.py` | `AudiverisLoader` on an Audiveris book: measures laid out by nominal lengths, onsets, spelled pitches, the book's own MusicXML export as oracle, and small books written by the tests (see "AudiverisLoader" below). |

## Parsing matrix

The matrix covers these specimens and exact folded/unfolded measure counts:

| Specimen | Folded | Unfolded | Atomic sections |
|---|---:|---:|---:|
| `rachmaninoff` | 374 | 374 | 1 |
| `polyrhythm_only` | 14 | 14 | 1 |
| `c05n05_musete` | 58 | 138 | 4 |
| `c11n08_Rondeau` | 60 | 138 | 4 |
| `op18_no4_mov4_flow` | 226 | 291 | 13 |
| `flow_only` | 15 | 30 for MS3 | 13 |
| `WoO71` | 397 | 505 | 26 |

For every available source, the matrix checks TSV and MeasureMap folded counts, Music21
MusicXML and MEI folded counts, Partitura MusicXML and MEI folded counts, and same-loader
MEI/MusicXML equivalence where both formats exist. Files larger than 500,000 bytes use the
documented size skip because third-party parsing is too slow for this integration suite.

**The flow of a loader is what its timeline's flow control plays.** A loader's timeline is
created, the engine plays its flow control (`default`), and the runs are stated as the
`.flow.csv` file states a flow: right-open ranges of measure counts, each listing the atomic
sections it covers, divided at the section breaks (`conftest.played_ranges`). The comparison
with the file's `default` rows is exact, letters included, and the walk must report no
finding. This proves a loader end to end, source to signs to flow, against rows nobody
computed with this library's rules; it cannot be satisfied by a loader and a test agreeing
on a wrong reading, since the file is the third party.

- **Music21 MusicXML**: `op18_no4_mov4_flow` plays the target flow. Both loaders write the
  measure table from the first part, since every part states the score's measures (see
  "MusicXML measures through Partitura and music21"). `polyrhythm_only` plays the target flow
  since music21's tuplet positions are read exactly (see "Music21 positions are music21's exact
  values"). One score is a strict `xfail` (`ValueError`): on `c05n05_musete`
  music21 reads each staff's measures apart, and the lower staff of MC 5 runs on with a
  `<forward>` to 3 quarters while the upper staff, whose measures form the table, ends at 3/2
  (as the ms3 table states), so the lower staff's last notes lie past the measures.
  `c11n08_Rondeau` and `flow_only` are pinned below.
- **Partitura MusicXML**: `c05n05_musete` (two D.S. al Fine), `c11n08_Rondeau` (two D.C. that
  play until the segno), `op18_no4_mov4_flow` and `polyrhythm_only` play the target flow and
  have the target's atomic sections. `flow_only` is pinned below.
- **Music21 MEI against MusicXML**: music21 reads repeat signs and endings and nothing else, so
  the three columns the flow control is written from (`start_repeat`, `end_repeat`, `volta`)
  are compared row by row between the two formats.
- **MeasureMap**: a Measure Map row has no key for a D.S., a D.C., a segno or a Fine, and the
  corpus files state no `volta`. For every specimen the repeat signs read back from the
  timeline's flow control (`measure_keys_from_flow_control`) must equal those of the ms3
  table, measure by measure. The two Couperin pieces pin what such a timeline plays: the
  repeats and nothing else, `[(1, 17), (1, 32), (17, 59), (32, 59)]` and
  `[(1, 10), (1, 19), (10, 28), (19, 61), (28, 61)]`, and its elements are exactly the
  translation of its own measure map (`flow_control_from_measures`, seeded otherwise:
  both named by the order they were minted, see "Signs written as flow control"). What the file knows beyond the repeats is its `next`,
  which stays with the measures (`MeasureMap` and the measure table) and is no flow control.

`TestVerovioLoaderMEI` reads each matrix score's MEI with `VerovioLoader` (`expandNever`: the
printed measure table is the same either way, and Verovio crashes on expanding the
flow-control files) and requires the folded count and the target `default` flow from the
timeline's flow control. `polyrhythm_only` matches exactly. `flow_only` has a test of its own:
the MEI's marks give the signs the ms3 table gives (every jump target, break and section
break at the same coordinate with the same manifestation; Verovio names the second coda
`coda2`, the table `codab`; compared as sets, since the order of elements sharing a
coordinate follows their random IDs), so the flow ends at the second of three brackets as the
table's does, with the same findings (their messages naming each element by its role, the
IDs of the two loads differing), the atomic sections are the target's, and with the same repair the flow is the
target's `default` flow (see "Gold flows"). Each residue is a strict `xfail` naming what the
MEI states:

- `c05n05_musete`: a `daCapo` at MC 31, where the target flow jumps to the segno.
- `c11n08_Rondeau`: `daCapo`s at MCs 18 and 27 with neither a Fine nor an "al …" text, so
  nothing states where they end.
- `WoO71` (slow): no section breaks, which cut the target's sections. The MC sequence itself is
  the target's, all 505 visits, asserted by `test_woo71_mc_sequence`.
- `op18_no4_mov4_flow`: a skeleton whose measures have no content, hence no timemap entry; the
  load raises `ValueError`.

Rachmaninoff is not in the Verovio matrix: Verovio 6.4.1 crashes the process on its MEI.

Every `.flow.csv` must exist and contain `atomic` and `default` modes. Its number of atomic rows
must equal the specimen value above. TSV and MeasureMap must have identical folded counts.

## Exact flow-control profiles

`TestFlowControlProfiles` contains the former standalone parity assertions. It derives repeat
counts from either `start_repeat`/`end_repeat` booleans or MS3's `repeats` values, counting
`startend` as both a start and an end.

| Specimen and loader | Measures | Starts | Ends | Other exact values |
|---|---:|---:|---:|---|
| WoO71 TSV | 397 | 11 | 11 | 12 section breaks; 4 double barlines |
| WoO71 MeasureMap | matrix count | 11 | 11 | flow control present |
| WoO71 Music21 | matrix count | 11 | 11 | flow control present |
| WoO71 Partitura | matrix count | region model | region model | flow control present |
| `flow_only` TSV | 15 | 3 | 6 | flow control present |
| `flow_only` MeasureMap | matrix count | 3 | 6 | flow control present |
| `flow_only` Music21 | 15 | 3 | 6 | flow control present |
| `flow_only` Partitura | 15 | 7 | 7 | inferred region boundaries; flow control present |

The marker-based loaders therefore agree exactly on repeat counts. Partitura is intentionally
different on `flow_only`: it completes repeat regions by inferring boundaries.

## Pinned parser differences

`TestDocumentedDeviations` requires intentional updates when third-party parser behavior changes:

- Music21 reads no navigation mark (slow): on `c05n05_musete` and `c11n08_Rondeau` its measure
  table states the repeat starts (MCs 17, 32; MCs 10, 19, 28) and repeat ends (MCs 16, 31, 58;
  MCs 9, 18, 27, 60) and leaves `markers`, `jump_bwd`, `jump_fwd` and `play_until` empty in
  every row, so no D.S. and no D.C. can be written.
- Music21's `c11n08_Rondeau` timeline plays its repeats alone, without the two D.C.:
  `[(1, 10), (1, 19), (10, 28), (19, 61), (28, 61)]`, the flow of its `.mm.json` file, with no
  finding.
- Music21's `flow_only` timeline holds repeats and brackets alone (the manifestations of its
  destinations are `repeat_end` and `volta`). Its flow is `[(1, 4), (1, 6), (4, 5), (6, 7)]`,
  ending at the second of three brackets as the score's own source has it, and its eleven
  atomic sections lack the boundaries the segno and the codas give at MCs 8 and 13.
- Partitura's `flow_only` source rows have starts at MCs `[1, 4, 6, 9, 10, 11, 12]`, ends at
  `[3, 5, 8, 9, 10, 11, 14]`, and voltas
  `[(5, 1), (6, 2), (7, 3), (14, 1), (15, 2)]`.
- The `flow_only` CSV must retain both `default` and `ms3` interpretations.
- Music21 reads only the 10 measures of the `flow_only` MEI that state an `@n` (of 15): its
  MEI folded count and MEI-against-MusicXML flow are strict `xfail`s.
- Music21 gives a measure without timed content no length, and its MEI reader leaves out the
  endings of the `op18_no4_mov4_flow` skeleton, which hold nothing but measure rests. Such a
  measure states neither its own length nor the position of any measure after it, so the
  flow control written from it would lie at false coordinates (on the skeleton, two runs of
  brackets fell on one coordinate). `Music21Loader` refuses the source instead, as
  `VerovioLoader` refuses the same skeleton: the load raises `ValueError` naming the nine
  measures (`@n` 2, 11, 20, 29, 46, 79, 86, 95 and 104), asserted word for word. Its MEI folded
  count and MEI-against-MusicXML signs are strict `xfail`s (`ValueError`); its MusicXML plays
  the target flow.
- Partitura's MEI importer (1.7.0) raises before the loader sees a measure, so the Partitura MEI
  folded count is a strict `xfail` on three scores: on `polyrhythm_only` it raises `Exception`
  in `_handle_metersig`, because staff 3 states its meter only as `meter.sym="cut"`; on
  `c05n05_musete` and `c11n08_Rondeau` it raises `TypeError` in `_find_dir_positions`, because a
  `<dir>` with a `@type` is placed by `@startid` and states no `@tstamp`.

## Cross-loader parity

`test_cross_validation.py` loads Chopin Op. 10 No. 3 three times: the ms3 notes TSV and the
MusicXML through Partitura and through Music21. Each loader parses with a different library, so
an agreement is evidence that all three read the score, and a disagreement on a column they all
write is a defect of one of them.

- **Note count and MIDI pitch.** 498 notes each; the MIDI pitches agree exactly.
- **Pitch names.** The name a loader gives a note is its spelling, so the three must give every
  note the same name, written with `♯`/`♭`. ms3 writes ASCII (`G#4`), so this holds only when
  `Ms3Loader` respells at the loader. The rows of the three loaders are not in one order (the
  sort is by MIDI pitch, and ties keep whatever order each parser produced), so the comparison
  is of the multisets of `(MIDI pitch, name)` pairs, which must be equal; that the pairs are
  equal and not just the names also proves that each loader attaches its name to the right
  pitch. On this score 217 of the ms3 names carry a sharp, two of them `B♯4`, and no name holds
  `#` or `b`.
- **Pitch names from Verovio** (slow). Chopin has no MEI, so Verovio is compared on Beethoven
  Op. 18 No. 4/iv, whose `ABC` directory holds the MEI and the ms3 notes TSV of one score.
  Verovio renders its own expansion, which leaves out the endings at MCs 44-45, 93-94 and
  102-103, so the note counts differ and the comparison is of the sets of distinct `(MIDI
  pitch, name)` pairs: Verovio's 64 pairs must all be among ms3's 65. The one pair only ms3
  gives, `(42, "F♯2")`, belongs to the score's only F♯2, in MC 45, an ending Verovio leaves
  out. A loader
  spelling one name otherwise (`F#2`, `Gb2`) adds a pair outside ms3's and fails.
- **Measure onsets are stated, never copied.** `mn_onset` is a note's position in its notated
  measure, `mc_onset` its position in the measure count; they differ wherever a notated measure
  is split, for instance at an anacrusis. The TSV states both (its first note: `mc_onset` 0,
  `mn_onset` 3/8), so `Ms3Loader` keeps them. MusicXML states neither as such and Partitura and
  Music21 derive only `mc_onset`, so their `mn_onset` is null on every note, control and
  annotation row: a copy of `mc_onset` there would claim a fact the source does not state, and
  the TSV shows that it would be wrong.
- **A column of nulls keeps its type.** Every store declares `mn_onset` as a rational struct
  (`struct<value: double, numerator: int64, denominator: int64>`), and the stores of Partitura and
  Music21 keep that type though every cell is null. The timeline's `get_events()` rebuilds its
  rows into a new table, which took each further column's type from its values, so a column of
  nulls came out as `string`. The test asserts, for both loaders, that the `mn_onset` field of
  `create_timeline().get_events()` has the store's struct type and its metadata, and that every
  one of its cells is null (547 Partitura events, 536 Music21 events). The timeline holds one
  child per store and `get_events()` returns their events: 498 notes, 22 measures (the score's
  22 bars), the controls (Partitura 22: six slurs, fourteen loudness directions, one time and one
  key signature; Music21 11: six dynamics, three metronome marks, one key and one time
  signature) and 5 text annotations, so 547 = 498 + 22 + 22 + 5 and 536 = 498 + 22 + 11 + 5.
  The per-facet counts asserted beside them (`notes` 498, `controls` 22 or 11, `annotations`
  5) are the same stores' rows.

## The type of a note

`Note` is abstract: no score loader writes `event_type` `"Note"`. Each names the type of what its
source states. A score spells its notes and writes them on a staff, in a voice, so the notes of
`Ms3Loader`, `PartituraLoader`, `Music21Loader`, `VerovioLoader` and `AudiverisLoader` are
`ScoreNote`s; a rest keeps its own type, `Rest`. A MIDI file states its notes by their MIDI pitch
alone; Partitura and music21 read it as a score and spell its notes themselves, but that spelling
is their estimate, not the file's, so the notes of a `.mid` or `.midi` source are `MidiNote`s
whichever of the two reads it. The type is decided by the source, never by the loader class:
`ScoreEventType.note_for` gives `MidiNote` for each suffix of a Standard MIDI File, `.mid`,
`.midi`, `.smf`, `.kar` (and `.MID`, case ignored), and `ScoreNote` for `.musicxml` and `.mei`.

What proves it, in `test_cross_validation.py` (`TestNoteTypes`):

- **Every row of a notes store has a concrete type, counted exactly.** The tally of the
  `event_type` column of each store is the whole statement, so a row typed `"Note"`, or a rest
  written as a note, changes it. Chopin Op. 10 No. 3 (`vienna_1x22`): the ms3 notes TSV, the
  MusicXML through Partitura and through Music21 each give `{"ScoreNote": 498}` (none of the three
  writes a rest row here). `AudiverisLoader` on the Sérénade op. 29 book
  (`ensure_data("audiveris")`) gives `{"ScoreNote": 1193}`. A MIDI file the test writes (one
  track, C♯4, E4, G4, a quarter each, velocity 70, on channel 2, saved as `triad.midi`) gives
  `{"MidiNote": 3}` through both `PartituraLoader` and `Music21Loader`, the MIDI pitches 61, 64,
  67 in order; and
  `beethoven_op18.mid` (`ensure_data("midi")`, slow) gives `{"MidiNote": 4186}` through
  `PartituraLoader` and `{"MidiNote": 3868}` through `Music21Loader` (slow as well): music21's
  MIDI reader quantizes the file, so the two tallies differ, and each is pinned on its own.
  `VerovioLoader`'s tally stands in
  `test_verovio_loader.py`: the Eroica variation's events are exactly `{"ScoreNote": 297, "Rest":
  36, "tempo indication": 2}`.
- **A MIDI file's notes hold no spelling, staff or voice.** The same `triad.midi` through `PartituraLoader` and `Music21Loader` gives a
  `MidiNoteEventData` whose columns are exactly the base columns, `mc`, `mn`, `mc_onset`,
  `mn_onset`, `midi_pitch`, `velocity`, `channel`, `track`, `part_id` and the two registry
  columns: no `specific_pitch`, `tpc`, `octave`, `staff`, `voice` or `name` other than null,
  though both readers spell C♯4 and give each note a voice. `midi_pitch` is `[61, 64, 67]`.
  The velocity, channel and track are the file's: neither reader keeps a note's channel or
  track and Partitura keeps no velocity, so the loader reads them from the file's messages and
  joins them to the reader's notes. Through both readers `velocity` is `[70, 70, 70]`,
  `channel` `[2, 2, 2]` and `track` `[0, 0, 0]`, the values the test wrote into the file (the
  file's one track counted from 0), and `get_field(MidiNote)` reads them on each `MidiNote`.
  `part_id` is the part's track number through both readers (`"0"`): music21's own id of a MIDI
  part is a Python object's, different on every run, and Partitura's (`"P1"`) a renumbering of the
  tracks, so neither is the file's.
  `get_field(MidiNote)` reads each row as a `MidiNote` whose pitch is `EnharmonicPitch(61)` …
  and `get_field(SpecificPitch)` raises `KeyError`. Written with `ScoreStore.to_parquet` and
  read back with `from_parquet` (`tmp_path`), the notes are again a `MidiNoteEventData` with
  the same columns and rows: the class follows from the columns (a `midi_pitch` and no
  `specific_pitch`), never from the table's metadata.
- **Every note of a MIDI file of several tracks keeps its track, channel and velocity**
  (`TestMidiMessages`). A file the test writes holds a conductor track 0 (a tempo and a time
  signature, no note) and two note tracks: track 1 on channel 0, C4 at velocity 50 then E4 at
  51, a quarter each from tick 0; track 2 on channel 5, C4 at velocity 90 from tick 480 and G4
  at 91 from tick 960, a quarter each. C4 sounds in both tracks, at different times, so a join
  by pitch alone would mix them up. Through both readers each note, read as `(midi_pitch,
  velocity, channel, track)` in onset order per track, is `(60, 50, 0, 1)`, `(64, 51, 0, 1)`,
  `(60, 90, 5, 2)`, `(67, 91, 5, 2)`; the `part_id`s are `"1"` and `"2"`, the tracks, through
  both readers.
  The join pairs a reader's notes of one part and pitch with the file's notes of that track
  and pitch in onset order; where the counts disagree it invents nothing:
  `_StatedMidiNotes.messages` given four reader notes of part 0 (track 1), two of pitch 60
  where the file states one, gives `(None, None, None)` for both, the other notes their
  messages, and one `UserWarning` naming the two of four notes, MIDI pitch 60 and part 0.
  Called inside a source's log, the log holds that warning's exact text with `the file` in place
  of the quoted path: a log names no path, its parse names the file.
  A note split at a barline into tied notes is one note of the file: each of its rows takes the
  messages of the note (`beethoven_op18.mid`, slow, through Partitura: every one of its 4186 rows
  joined without a warning, by `(channel, track)` `(0, 1)` 1325, `(1, 2)` 1163, `(2, 3)` 934,
  `(3, 4)` 764). Both readers split such a note, so both are tested on a file the test writes
  (`tie.mid`: 480 ticks per quarter, a conductor track 0 with 4/4, track 1 on channel 2 with C4
  from tick 0 for a quarter, E4 from tick 480 for four quarters, crossing the barline at tick 1920,
  and G4 from tick 2400 for a quarter, all at velocity 71). Without the chain the reader holds two
  E4s where the file states one, the count check fails and both E4 rows lose their messages, so
  the test pins that the reader really split the note (two E4 rows: start `1` quarter and `4`
  quarters, durations `3` and `1`) and that both E4 rows, like the C4 and G4 rows, read
  `(71, 2, 1)`, with no `UserWarning` raised.
- **A track holding no notes between two that do keeps the parts' track numbers**
  (`TestMidiMessages.test_part_ids_are_the_tracks`). A file the test writes holds a conductor
  track 0, C4 in track 1, an empty track 2 and E4 in track 3. The reader makes one part per track
  holding notes, so its parts are two while the tracks run to 3: a renumbering (`P1`, `P2`) would
  hide the gap. Through both readers the `part_id`s are `"1"` for C4 and `"3"` for E4, and each
  note's `track` the same number.
- **A note quantized onto another's onset keeps its own messages**
  (`TestMidiMessages.test_a_quantized_unison_keeps_its_messages`). A file the test writes holds,
  in track 1, C4 on channel 0 at velocity 50 from tick 0 for two quarters, and C4 on channel 1 at
  velocity 90 from tick 20 for one quarter (480 ticks per quarter). music21 quantizes both onsets
  to 0, so it holds C4 for one quarter and C4 for two at one onset and orders them by duration,
  while the file orders them by onset: paired in those two orders each note would take the
  other's velocity and channel, silently, since the counts agree. The join therefore gives the
  file's notes, in onset order, the reader's onsets in theirs and orders both by onset and
  duration. Through music21 the row of duration `1` reads `(90, 1, 1)` and the row of duration
  `2` reads `(50, 0, 1)`, with no warning. Through Partitura, which does not quantize (onsets 0
  and 1/24), the same two rows read the same. `_StatedMidiNotes.messages` given the reader's
  notes in either row order pairs them alike.
- **A MIDI file's notes beside a score's read the same whichever came first**
  (`TestMidiBesideScore`). A MusicXML file the test writes (E♭4, F♯4, a quarter each) and
  `triad.midi`, loaded together through `PartituraLoader` and through `Music21Loader`, in both
  orders: the notes are a `NoteEventData` either way (it affords the EnharmonicPitch view of
  both `midi` and `midi_pitch`), and `get_field(Note)` reads the same five pitches,
  `SpecificPitch` E♭4 and F♯4 for the score's rows and `EnharmonicPitch` 61, 64, 67 for the
  MIDI file's, each row keeping its own (the MIDI rows with velocity 70, channel 2, track 0,
  the score's rows none). `has_rests` is the same in both orders. Written and read back with
  `ScoreStore.to_parquet` / `from_parquet`, the notes are again a `NoteEventData` reading the
  same five pitches. Before, the class of whichever table came first decided, and a score
  first read the MIDI rows with no pitch at all.
- **`Note` still reaches them through the hierarchy.** `filter(event_type="Note")` on each store
  keeps exactly the rows counted under `ScoreNote` (or `MidiNote`), and no `Rest`, so code that
  asks for notes in general is not broken by the concrete types.
- **Minted ids carry the type.** A note a source states no id for is minted under the prefix of
  its type: `test_loader_ids.py::test_ms3_notes_are_the_minters_first_ids` expects every id of
  WoO71's ms3 notes to be a `scorenote` id of `IdMinter(0)`, in order.

The tests that select notes from a raw table (`event_type == "ScoreNote"`, here, in
`test_verovio_loader.py`, `test_audiveris.py` and `tests/core/test_real_data_score.py`) name the
concrete type, since a table compared by its column has no hierarchy.

## Loader-specific assertions

`test_loaders.py` keeps behavior that is not part of the parsing matrix:

- WoO71 MS3 measures begin with exact `(start, duration, end)` Fractions `(0, 1, 1)`,
  `(1, 2, 3)`, and `(3, 2, 5)`.
- Symbolic triplet duration is exactly `1/3`; native `0.5` is exactly `1/2`; a derived
  `0.3333333333333333` without a symbolic source keeps its double, mirrored by that
  double's exact dyadic `6004799503160661/18014398509481984`. No cell is ever
  pair-less — the assertion checks the mirror is the dyadic and **not** `1/3`, since
  tidying it to `1/3` is the fabrication the exactness rules exist to forbid.
- **Every facet reads the symbolic duration column, not just notes and measures.** An
  ms3 TSV states a duration twice — exactly, as a whole-note fraction in `duration`,
  and derived, as a float in `duration_qb` — and which one a facet reads is not a
  matter of taste. Reading the float discards a representation the source actually
  carries, and the loss is not confined to the last decimal: the exact dyadic of
  `0.0833333333333333` has denominator `2**56`, so adding it to a position of any
  musical size needs a numerator wider than the int64 the coordinate struct stores,
  and the load fails outright. The chords and harmonies facets read the float and
  broke on ordinary triplet durations; both now resolve the same way notes do.

  Pinned on a chord row whose source cells are `quarterbeats = 695/4` and
  `duration = 1/48` (whole notes), beside a `duration_qb` of `0.0833333333333333`:

  | Coordinate | Exact value | Read from |
  |---|---|---|
  | start | `695/4` | `quarterbeats` |
  | duration | `1/12` | `duration` × 4 — *not* the float column |
  | end | `1043/6` | exact sum |

  Taken from the float instead, the same duration is `6004799503160659/2**56` and the
  end is `12526011763593139539/2**56`, whose numerator does not fit. The test asserts
  the exact triple, so a facet quietly falling back to `duration_qb` fails on the
  value rather than only on corpora large enough to overflow.
- **A harmony label's span is stated by the label after it.** A DCML `harmonies`
  facet has no symbolic duration column at all, so the rule above has nothing to
  read. It does carry `duration_qb` — but that column *is* the label-to-label
  subtraction already, carried out in float, and it keeps the residue: the label at
  `1003/2` records `0.16666666666668561`, which is not even the nearest double to
  `1/6`. Redoing the subtraction on the exact `quarterbeats` cells recovers what the
  source encodes (`1505/3 − 1003/2 = 1/6`), so this is the source's own derivation
  minus its rounding, not a semantics the loader invented. Snapping a float residue
  to a tidy ratio stays forbidden — the value here is *read*, never guessed.

  The final label has no successor, so its span runs to the end of the piece, taken
  from the companion `measures` facet as the furthest measure position plus that
  measure's `act_dur` × 4. Pinned on the Meistersinger prelude: the last label starts
  at `1759/2` and the measures facet ends at `884 + 4 = 888`, giving `17/2` — the same
  `8.5` ms3 derived, now exact. Where either end of a span is missing, out of order or
  inexact, the loader says nothing and falls back to the derived column rather than
  asserting a span the source does not support.

- **The whole score corpus is loaded, not a chosen file.** All 46 `.chords.tsv` and
  `.harmonies.tsv` files in the `score` corpus, and all 4 in `supra`, are loaded in
  one slow-marked sweep. This is deliberately a sweep rather than a specimen: the
  defect above sat behind a green suite because the affected files were in no test's
  load set, and a hand-picked replacement specimen would reproduce exactly that gap.
  `supra` is included because its Meistersinger harmonies are the only corpus files
  exercising the label-span derivation at a magnitude where the float column
  overflows. Marked slow; runs under `--runslow`.
- All 4,753 populated WoO71 note coordinates carry exact numerator/denominator pairs; instant
  rows keep null ends and durations.
- MS3 exposes spelled pitch once through `specific_pitch`, retains raw MIDI 59 for the first B3,
  and affords the same number through `EnharmonicPitch`.
- **The first notes' stored spelling** (`TestFirstSpelledPitches`): the first four rows of
  Chopin Op. 10 No. 3 are, as `(name, specific_pitch)`, through ms3 `B3 {5, 3}`, `E2 {4, 2}`,
  `E2 {4, 2}`, `G♯3 {8, 3}`, and through Partitura and Music21 (the MusicXML, in their reading
  order) `B3 {5, 3}`, `E4 {4, 4}`, `G♯3 {8, 3}`, `E2 {4, 2}`; each table's `tpc` equals its
  `fifths` and `octave` its octave, the struct type is exactly `struct<fifths: int64, octave:
  int64>`, and no table has a `cents` column (the sources state no deviation).
- **Cents where a source states them** (`TestCents`): a MusicXML written to `tmp_path` with an E4
  altered by `-0.5` and an F♯4 (`<alter>1</alter>`). Through Music21 the notes are
  `{fifths: 4, octave: 4}` with `cents` `-50.0` and `{fifths: 6, octave: 4}` with `cents` null:
  a quarter-tone is a deviation of the spelled pitch, never a fractional accidental, and a
  `ScoreNote` read back keeps `cents == -50.0`. **Known issue (Partitura):** Partitura reads the
  fractional `<alter>` as no alteration, so the same file gives E4 `{4, 4}` and no `cents`
  column; the loader states what Partitura gives.
- Partitura extracts 22 Chopin measures and loads the Beethoven MIDI regression as 4,186 notes.
- MS3, Partitura, and Music21 populate `mc_onset`.
- Chopin's raw Partitura onset is exactly `-0.5` quarter beats and its normalization offset is
  exactly `0.5`; Music21's offset is exactly `0.0`. Metadata and store properties carry those
  exact values.
- **The anacrusis offset is as exact as the onsets it is read from.** Partitura states the
  Chopin onsets as exact ratios, so the offset is `Fraction(1, 2)` — its type is asserted,
  not only its value, because `0.5 == Fraction(1, 2)` would pass a float. The `raw_quarters`
  ShiftMap the store attaches then reads the timeline's first note, at `1/2`, as
  `Fraction(0)` and the quarter at `3/2` as `Fraction(1)`: a float offset would answer the
  floats `0.0` and `1.0`, so the map's answer type is what proves the parameter exact. The
  offset survives `to_parquet` / `from_parquet` as the Fraction pair `[1, 2]` in
  `metadata.json`, read back as `Fraction(1, 2)`; a float offset would be written as a
  float and read back as one.
- The measures are shifted with the notes: the MusicXML's measure 1 holds one note of 8 divisions
  at 16 per quarter (an anacrusis of `1/2`), so after the offset measure 1 starts at `0` and
  measure 2 at `1/2`.
- `ScoreStore` and loader parquet tests pin files, note/measure counts, metadata, units, empty
  facets, missing paths, and event-property round trips. The loader's `notes.parquet` holds
  the notes TSV's 498 rows (the defect it guards wrote an empty file).

The 498-note Chopin gold value is asserted once per loader in
`TestNoteCountConsistency.test_note_counts_exact_match`. The same module requires exact MIDI
pitch equality and checks both `EnharmonicPitch` and `MidiPitch` views for all 498 events.

## Ticks only at a stated resolution

A score counts in quarters and states no tick resolution: a DCML measures table, a MusicXML
file (whose `divisions` may change inside the file) and a measure map name none. A ticks
C-Map on a score timeline would therefore be a number the loader made up, and a reader could
not tell it from one the source stated. `TestTicksResolution` in `test_loaders.py` proves
both sides:

- **No ticks unless asked.** `Ms3Loader.from_file(WoO71.measures.tsv).create_timeline()` (the
  measures-only branch) and `PartituraLoader` on the Chopin MusicXML through
  `store.create_timeline()` (the store's branch) both answer `None` to
  `get_conversion_map(TimeUnit.ticks)`, the unit registry every attached map with a target
  unit is entered in, so no map of any class targeting ticks is attached. An empty
  `ScoreStore`'s `get_cmaps()` is exactly `{}`: no map is derived from nothing.
- **A named resolution is honoured exactly.** `store.create_timeline(ppq=960)` attaches one
  map targeting ticks, of class `ScalarMap`, `scalar == 960`, source unit `quarters`, target
  unit `ticks`; it sends `2` quarters to `1920` and `1/3` quarter to `320`, both of type `int`
  (an exact third of a quarter at 960 PPQ is a whole tick, so a float or a Fraction here
  would show the map is not the exact scalar). `ScoreStore.empty().get_cmaps(ppq=960)` holds
  exactly the key `"ticks"`.
- **The loader passes the resolution on.** A caller holds a loader, not its store, so `ppq`
  and `attach_cmaps` must reach the store from `create_timeline()` in both of `Ms3Loader`'s
  branches; a keyword swallowed on the way would look exactly like "no ticks unless asked".
  `Ms3Loader.from_file(WoO71.measures.tsv).create_timeline(ppq=960)` (measures only) and
  `Ms3Loader.from_file(chopin_op10_no3.notes.tsv).create_timeline(ppq=960)` (notes, the
  store's branch through `ScoreLoader.create_timeline`) each register exactly one map for
  `TimeUnit.ticks`, a `ScalarMap` with `scalar == 960` from `quarters`. With
  `attach_cmaps=False` (and `ppq=960`, so that a dropped flag would show as an attached map)
  both timelines hold no conversion map at all (`n_conversion_maps == 0`), although the WoO 71
  table states a floating-measure conversion and the default attaches it.

## MS3 facet discovery

`Ms3Loader(auto_discover=True)` promises the piece's other facets from one file. Each facet
file is named `<piece>.<facet>.tsv`; a companion keeps the piece name and swaps the facet, and
is looked for beside the file (the ms3 layout) and, when the file lies in a directory named
after its facet, in the sibling directory of the other facet (the DCML corpus layout:
`notes/p.notes.tsv`, `measures/p.measures.tsv`, `harmonies/p.harmonies.tsv`). Discovery used
to look for `measures/p.notes.tsv`, so on a DCML corpus it found nothing and the notes loaded
alone, silently: Debussy's Clair de lune came out 645/2 quarters long (its last note's end)
instead of the notated 324, with no measure map and no harmony labels.

The proof is a small piece written into `tmp_path` in each layout: three 4/4 measures (12
quarters), one note at quarter 9 lasting one quarter (it ends at 10, short of the notated end),
two harmony labels at 0 and 6 and no chords facet. The last label's `duration_qb` cell is left
empty on purpose: its span can then come only from the measures facet (end 12, so 6), which the
harmonies reader finds through the same discovery. From the notes file, in both layouts:

| Assertion | Value | What it proves |
|---|---|---|
| loaded sources | notes, measures, harmonies, in that order, resolved | every present facet found, the absent chords skipped |
| timeline length | exactly `Fraction(12)` | the measures facet was read; the notes alone give 10 |
| measure map | 3 measures | the measures facet became structure |
| labels and their spans | 2; `6`, `6` (exact) | harmonies found, and the last span reached the measures facet |
| warnings | none | a complete discovery is silent |

**Locators** (`test_each_facet_locates_its_rows`). Every row names its facet file's parse and,
as its `locator`, its data row there, the step `row` counted from 0 below the header line; a
measure's row is followed by its `mc` as the step `key`: the measures `row=0, key=1`,
`row=1, key=2`, `row=2, key=3`, the note `row=0`, the labels `row=0`, `row=1` (a locator is
written here as its steps `name=value` joined by `, `), each row naming the parse of its own
file.

Both layouts give identical sources (up to directory), lengths and spans. Starting from the
measures file of the DCML layout finds the notes and harmonies. An `_unfolded` measures file
beside the folded one in `measures/` is never taken for the folded notes, and the reverse.
Where a facet exists in both places the file beside the source is taken, the order the
docstring states.

When nothing is found the loader still loads the file alone, but warns: a notes file alone in
`notes/` raises one `UserWarning` naming the source and every path it looked at (both
candidates of each of the three other facets); a file whose name states no facet warns that it
states none. Without `auto_discover` nothing is looked for and nothing warns.

The real corpus is checked by hand only (CC BY-NC-SA, never copied here): from
`notes/l075-03_suite_clair.notes.tsv` discovery loads all four facets, length 324 quarters, 72
measures, 1680 notes, 150 labels.

## MS3 empty note cells

An empty cell states nothing, so it reads as null, never as a value. In ms3's `tied` column `1`
starts a tie, `0` continues one (tied from the previous note and to the next), `-1` ends one,
and an empty cell is a note without a tie. The loader used to read the empty cell as `0`, which
turned every untied note into a tie middle: in mm. 1–6 of Clair de lune it gave `{0: 38, 1: 20,
-1: 19}` where the TSV holds 36 empty cells and two `0`s. The same reading filled an empty
`octave` with `4` and built a specific pitch on it, an octave the source never states.

The proof is one notes TSV in `tmp_path` with four notes whose `tied` cells are, in row order,
empty, `0`, `1` and `-1`; the loaded `tied` column must be exactly `[None, 0, 1, -1]`, so a
default of either `0` or any other value fails on the first row, and a reader that shifted
values fails on the others. A fifth note spelled `C` with an empty `octave` must load with a
null `octave` and a null `specific_pitch`, while its MIDI pitch `60` stays; the notes with an
octave keep their specific pitch, so the check is not passed by dropping spellings wholesale.

Every other optional integer cell of the notes facet (`mc`, `midi`, `tpc`, `voice`, `staff`,
`chord_id`) already reads as null. Music21Loader and PartituraLoader read no ties; they wrote
`0` into the shared `tied` column, which under ms3's values claims a tie middle on every note,
and now write null. By hand on Clair de lune: mm. 1–6 give start 20, end 19, middle 2, none 36;
the whole movement 118, 118, 3 and 1441, exactly the TSV's counts.

## MS3 pitch names

ms3 spells accidentals in ASCII (`Bb3`, `F#4`); the loader writes the `name` column in the
library's spelling, `♯` and `♭` after the step letter (`canonical_pitch_name`, see
`tests/core/README.md`, "Pitch names in one spelling"), as the other score loaders do. An empty
`name` cell states no name and reads as null, never as the string `"nan"`, a name no note has.
The octave of MIDI pitches 0 to 11 is `-1`, and its `-` is no flat: `C-1` is C in octave -1,
not C♭.

The proof is one notes TSV in `tmp_path` with five notes whose `name` cells are, in row
order, `Bb3`, `F#4`, `C-1`, `F##4` and empty (the last with MIDI 60 and octave 4). The loaded
`name` column must be exactly `["B♭3", "F♯4", "C-1", "F♯♯4", None]` and the specific pitches'
`(fifths, octave)` exactly `(-2, 3)`, `(6, 4)`, `(0, -1)`, `(13, 4)` and none for the nameless
note (no spelling, no specific pitch), while its MIDI pitch 60 stays. A spelling is a position on
the line of fifths (C 0, G 1, … B 5, F -1; each sharp adds 7, each flat takes 7 away), so B♭ is
5 - 7 = -2, F♯ is -1 + 7 = 6 and F♯♯ is -1 + 14 = 13. Each stored pitch is read back as a
`SpecificPitch` (`SpecificPitch.from_row`) and compared by its `fifths` and `octave`, never by
the members the column happens to store.

## MS3 measures without a count or a length

A measures table numbers every measure in `mc` and states its length in `act_dur` (whole
notes, exact) or `duration_qb` (quarters, derived). The loader used to invent what a row
left out: an empty `mc` became the row's position plus one, so a gap in the numbering moved
every following measure without a word, and a row stating neither length became a measure of
length `0`. Neither is a reading of the source; both now refuse, and no other column states
either value exactly (`timesig` states the nominal length, not the actual one, and the next
row's `quarterbeats` is not this measure's end where endings or jumps follow it).

The proof is a measures TSV in `tmp_path` of three 4/4 measures, one cell removed per case;
`Ms3Loader.from_file` must raise `ValueError` with exactly:

| Removed | Message |
|---|---|
| `mc` of the second row | `The measures table 'p.measures.tsv' states no mc in row 2` |
| `act_dur` of the second row, no `duration_qb` column | `The measures table 'p.measures.tsv' states no length of mc 2 (row 2): neither act_dur nor duration_qb holds a value` |
| both length cells of the second row, both columns present | the same message |
| `act_dur` of the second row, its `duration_qb` the text `four` | `The measures table 'p.measures.tsv' states no readable length of mc 2 (row 2)` |

The complete table loads with lengths `[4, 4, 4]` as exact `Fraction`s and counts `[1, 2, 3]`,
so the refusals are not passed by refusing every table. A row giving `duration_qb` alone still
loads: with `act_dur` empty and `duration_qb` `3.0` its measure is `Fraction(3)` long, the
length the source states.

A row whose `mn` cell is empty states no measure number, and the measure is unnumbered:
with the second row's `mn` removed, the `MeasureMap` numbers read 1, `None`, 3 and the names
`"1"`, `None`, `"3"` (the loader used to number it by its `mc`, 2, which the table does not
state).

## A short first measure keeps the offset its table states

A measure map holds what its rows state: a first measure shorter than its time signature keeps
the `mc_offset` its table states, 0 included, and one stating none states no offset
(`MeasureMap.stated_offset` answers the stated offset, `0` for a stated 0, `None` for an empty
cell). No loader infers an offset: `MeasureMap.from_measure_data` builds every score's map
alike (Verovio's Humdrum and MEI upbeats and the MusicXML upbeats of Partitura and music21 among
them, and the `.mm.json` loader, see `TestOffsetsAsStated` in `test_measuremap_loader.py`).
Floating measures read such an opening by their own convention, whatever its number: a first
measure shorter than its bar, stating no offset and not the first part of a split bar, is the
closing part of bar 0 at offset `nominal_length - actual_length` (see "The anacrusis convention
is the floating measures' own" in `tests/maps/README.md`), so the upbeat reads inside measure 0
and the bar after it at 1, the reading DCML states with `mc_offset`; the lattice lists the
inferred offset among its `doubts` without warning, and `MeasureMap.with_anacrusis_offsets()`
returns the map that states it.
What proves it: a measures TSV in `tmp_path` of an upbeat of one quarter in 4/4 (`act_dur` 1/4,
`quarterbeats` 0) and two whole 4/4 bars (at 1 and 5, numbered on from the upbeat: 1 and 2 after
an `mn` 0 or empty, 2 and 3 after an `mn` 1), the first row varied:

| First row | First measure | Floating measures at 0, 1, 5, 9 |
|---|---|---|
| `mn` 0, no `mc_offset` | `IrregularMeasure`, number 0, offset 0 | 0.75, 1.0, 2.0, 3.0 |
| `mn` empty, no `mc_offset` | `IrregularMeasure`, number and name `None`, offset 0 | 0.75, 1.0, 2.0, 3.0 |
| `mn` 0, `mc_offset` 1/2 | `MeasureConstituent`, offset 2, the stated one | 0.666, 1.0, 2.0, 3.0 |
| `mn` 1, no `mc_offset` | `IrregularMeasure`, number 1 and name `"1"` kept, offset 0 | 0.75, 1.0, 2.0, 3.0 |
| `mn` 0, `mc_offset` 0 | `IrregularMeasure`, number 0, offset 0, the stated one | 1.0, 2.0, 3.0, 4.0 |

A map carrying an offset its table does not state (3 in four of the rows) would pass a reading
for a statement, and no reader could tell the two apart. The convention makes the knot of
measure 0 lie at -3, three quarters before the upbeat, so the upbeat reads 0.75 and the bar after
it exactly 1.0; read without it, the upbeat was a floating measure of its own, a quarter long, and
every later bar read one higher (2.0 at 1). A stated offset is read as stated: its knot lies at
-2, so the upbeat reads 2/3 of the way to 1, truncated to 0.666 (3 would read 0.75). The number is
never changed: the upbeat numbered 1 keeps its label and the bar after it its 2, while floating
measures read 1.0 there. A stated `mc_offset` of 0 is a stated offset, not an absent one: the
table says the measure begins where its bar begins, so the convention infers nothing and the
short measure is a floating measure of its own, a quarter long (1.0 at 0, the bar after it 2.0);
read as absent, the statement would turn into an invented 3. The four rows stating no offset or
a non-zero one read as the convention says; each builds its timeline without a warning (an
upbeat without offset is no fault), and the rows stating none list one `anacrusis without
offset` line in the timeline's `FloatingMeasureMap.doubts`, the other two none. Only the first
measure is so read: in a table of a whole bar `mn` 1 and a second, last row with `mn` empty and
`act_dur` 1/4, the second measure is an `IrregularMeasure` without offset.

A short first measure followed by a measure of the same number is the first part of a split
bar, never an anacrusis: floating measures join the two by adjacency, as any split bar. What
proves it: a 4/4 bar `mn` 1 split into two measure records of `act_dur` 1/2 (`mc` 1 at 0 with
`mc_offset` 0, and again with the cell empty; `mc` 2 at 2 with `mc_offset` 1/2), then a whole
bar `mn` 2 at 4. Both tables read an `IrregularMeasure` without offset, a `MeasureConstituent`
at offset 2 and a `RegularMeasure`, floating measures 1.0, 1.5 and 2.0 at 0, 2 and 4, and no
warning. Read as an anacrusis, `mc` 1 would get an invented offset of 2 quarters, so `mc` 2's
stated 2 no longer meets the 4 where `mc` 1 ends (an offset-mismatch warning), and 0 and 2 would
read 1.333 and 1.666.

The last case states a length the loader cannot read: the cell holds a value, so the row is
not "without a length", but no number can be read from it. Reading it as anything (`0`, the
nominal length, the next row's position) would invent the length again, so it is refused
under its own message, which says the length is unreadable rather than absent.

## A stated offset survives the measure map's rows

A DCML table states `mc_offset` on every measure, 0 on every full bar. A stated 0 can change a
reading on any measure: on the first it decides the anacrusis convention of floating measures,
on a later one it keeps a measure that completes the bar before it apart from that bar (a
measure stating no offset joins it). So equality compares the statement of every measure, and
`MeasureMap.to_rows()` keeps every statement: a default successor keeps the stated 0 of the row
before it (and states none after a row stating an offset above 0 or none), so a run of bars
stating 0 compresses to its first row as a run stating none does, and every row written states
its offset, 0 as the Fraction pair `[0, 1]`. A writer dropping a 0 on a written row, or a reader
letting an omitted row state none after a 0, fails the round trip. What proves it: a measures
TSV in `tmp_path` of a quarter-long first measure `mn` 0 in 4/4 followed by three whole bars
`mn` 1, 2, 3 at quarters 1, 5, 9, each stating `mc_offset` 0, the first row varied:

| First row's `mc_offset` | `stated_offset` of `'1'`–`'4'` | Written rows: counts; first row's offset | Read back: `stated_offset` | Floating measures at 0, 1, 5, 9 |
|---|---|---|---|---|
| 3/4 (an upbeat stating its offset) | 3, 0, 0, 0 | `[1, 2, 4]`; `[3, 1]` | 3, 0, 0, 0 | 0.75, 1.0, 2.0, 3.0 |
| 0 | 0, 0, 0, 0 | `[1, 4]`; `[0, 1]` | 0, 0, 0, 0 | 1.0, 2.0, 3.0, 4.0 |
| empty | `None`, 0, 0, 0 | `[1, 2, 4]`; absent | `None`, 0, 0, 0 | 0.75, 1.0, 2.0, 3.0 |

Count 2 is written where the first row states 3/4 or nothing, because the default successor of
a row stating an offset above 0 or none states none, where count 2 states 0; count 3 equals the
default successor of count 2 (0 kept) and is left out. Where the first row states 0, count 2 is
its default successor too (its actual length is the nominal length, its 0 kept). Every written
row is pinned whole: the first `count` 1, `qstamp` `[0, 1]`, `number` 0, `name` `"0"`,
`time_signature` `"4/4"`, `nominal_length` `[4, 1]`, `actual_length` `[1, 1]`, no repeats,
`next` `["2"]`, then its offset; count 2 the plain bar at `qstamp` `[1, 1]` (`number` and `name`
1, `actual_length` `[4, 1]`, `next` `["3"]`), the last row count 4 at `qstamp` `[9, 1]`
without `next`, each with `offset_within_measure` `[0, 1]`. The rows read back through JSON
build a map equal to the loaded one, whose rows are a fixpoint and whose floating measures read
as the table's. The maps of the second and the third table (the same measures, the first
stating 0 or none) differ, as do the maps read back from their rows.

## MusicXML measures through Partitura and music21

A MusicXML file states its measure structure itself: each `<measure>`'s `number`, the `<time>`
in force, and, through its content, each measure's length. Partitura and music21 read the same
file with different libraries, so a measure map built from either must be the one the file
states, and the two must be equal. What proves it: a MusicXML written in `tmp_path`
(`test_loaders.py`, `TestMusicXMLMeasureStructure`) of four measures, `number` 1 to 4, a
quarter-note upbeat in 3/4 numbered 1 (the label Sibelius gives an upbeat), a full 3/4 bar,
then `<time>` 2/4 and two 2/4 bars, each note written on both staves of one piano part, and the
same music as two parts of one staff each. For both loaders and both layouts:

| Count | Number, name | Time signature | Actual length | qstamp | Offset | Floating measure at its qstamp |
|---:|---|---|---:|---:|---:|---:|
| 1 | 1, `"1"` | 3/4 | 1 | 0 | 0 | 0.666 |
| 2 | 2, `"2"` | 3/4 | 3 | 1 | 0 | 1.0 |
| 3 | 3, `"3"` | 2/4 | 2 | 4 | 0 | 2.0 |
| 4 | 4, `"4"` | 2/4 | 2 | 6 | 0 | 3.0 |

and the end of the piece, 8, reads 4.0. Each value comes from the file: the numbers are its
`number` attributes, the signatures its two `<time>` elements carried forward, the lengths and
positions the sums of its note durations; the file states no offset, so the upbeat states none
in the map (`stated_offset("1")` is `None`), floating measures read it at its place in its 3/4
bar, and `with_anacrusis_offsets()` gives it the offset 2 (see "A short first measure keeps the
offset its table states"). An upbeat stated so is the ordinary MusicXML upbeat, not a fault:
`create_timeline()` emits no `UserWarning` at all, and the timeline's floating measures list the
inferred offset on request, `doubts` holding exactly `anacrusis without offset: measure '1'
(number 1) lasts 1 quarter of a bar of 3 and states no offset, so floating measures read it at
offset 2 in measure 0 (MeasureMap.with_anacrusis_offsets() states it)`. A loader whose every
upbeat warned would bury the warnings that report faults. A loader
writing no time signature leaves every nominal
length unknown, so no upbeat is found and the upbeat reads 1.0 and every later bar one higher; a
loader numbering by its own count gives the same numbers here, so the names are also checked on a
file whose upbeat is numbered 0 (`number` 0 to 3, counts 1 to 4). The measure table holds exactly
four rows for each layout: a loader writing one set of measures per part or per staff writes
eight, which no measure map accepts (two measures of one ID).

## Music21 positions are music21's exact values

music21 holds every offset and length as an exact rational: a float where the value is a
binary fraction (`0.5`), a `Fraction` otherwise (a triplet eighth lasts `Fraction(1, 3)`).
music21 makes it so itself (it limits other floats' denominators and quantizes MIDI), so for a
MIDI file the value is music21's reading; the loader guesses no ratio.
`Music21Loader` used to turn every value into a float before building a `Fraction` from it, so
a third became the binary fraction nearest to it (`6004799503160661/2**54`), and a note's end,
the sum of two such values with different denominators, needed a numerator past int64 once
the note lay beyond 512 quarters: such a score was refused with `ValueError: exact numerator
... does not fit in int64`. A loader that reads music21's value as it is stores the third as
`1/3` at any position. What proves it (`test_loaders.py`, `TestMusic21ExactPositions`): a
MusicXML written in `tmp_path`, one part in 4/4 at 3 divisions per quarter, 130 measures
(`number` 1 to 130) each holding one rest of 4 quarters, then measure `131a` at 520 quarters
holding three triplet eighths C4, D4, E4 (duration 1 each, so `1/3` quarter), a `<direction>`
`<dynamics><p/>` between the first and the second, and a rest of 3 quarters. On the loader
before the fix the load raises the int64 refusal; now:

| Row | Start | End | Duration | `mc` | `mn` | `mc_onset` |
|---|---:|---:|---:|---:|---|---:|
| C4 | 520 | 1561/3 | 1/3 | 131 | `"131a"` | 0 |
| D4 | 1561/3 | 1562/3 | 1/3 | 131 | `"131a"` | 1/3 |
| E4 | 1562/3 | 521 | 1/3 | 131 | `"131a"` | 2/3 |
| `Dynamic` | 1561/3 | | | 131 | `"131a"` | 1/3 |

every value read from the cell's numerator and denominator, no float compared. The last
measure row starts at 520 and lasts 4. The three notes are the only notes (rests are not
stored), and the dynamic is the only `Dynamic` control.

A row's `mn` is the label of the loader's measure holding it, the label the measure table
writes for that measure (`"131a"`, the file's `number`, where music21's `measureNumber` is the
integer 131). The element of a flattened part answers music21's `measureNumber` by
searching the streams it sits in, and for a time signature that search gave a different
measure from run to run (`mn` `"1"`, `"226"`, `"27"` for one time signature of one file). The file
states its 4/4 in measure 1 and again in measure `131a`: two loads in one process give the
two `TimeSignature` controls, each at its position, `mn` `"1"` at 0 and `"131a"` at 520, and
equal rows. One process cannot show a cross-run difference; the loader no longer reads
`measureNumber` at all, which the fixed expectation `"131a"` (never music21's `131`) pins.

A MusicXML part's `part_id` is the file's `<score-part id>`, the value PartituraLoader reads
from the same file; music21's own `Part.id` of a MusicXML part is its name (`part-name`, else
its abbreviation or instrument name), and the loader reads the score-part id music21 keeps on
the part's instrument instead. music21 reads each staff of a part with several staves as a part
of its own (`P1-Staff1`, `P1-Staff2`); both staves keep the score-part id (`P1`), as Partitura's
one part does, and the staff goes to the `staff` column of the notes, controls and annotations
(the file's staff number, 1 and 2); Partitura states a note's staff there too. Any other part music21 gives no
id of its own (an ABC tune) answers `Part.id` with the Python object id of the part, a number
that changes from run to run, so the loader names it `P<n>` by its 1-based index.
What proves it (`TestMusic21ExactPositions`): a MusicXML with one part `Vn`, written in
`tmp_path`, gives `part_id` `"Vn"` with the `part-name` `Violin` (not the name) and with an
empty `<part-name/>` (not `"P1"`); an ABC tune (one voice, no id), loaded twice, gives `"P1"`
on every note both times. Parity on provisioned scores (`ensure_data("score")`): for
`couperin_concerts/c05n05_musete.musicxml` (one piano part `P1`, two staves) and
`beethoven_op18-4iv_multimodal/ABC/n04op18-4_04.musicxml` (four parts `P1`–`P4`), both
loaders give the same `part_id` values in the same order of first appearance (`["P1"]` and
`["P1", "P2", "P3", "P4"]`), and for the piano part the same set of `(part_id, staff)` pairs on
the notes, `{("P1", 1), ("P1", 2)}`. A part with one staff keeps a null `staff` through music21,
where Partitura states 1.

## MS3 files that hold no table

An empty file states no table, not an empty one: an ms3 TSV states its columns in its first line,
so a file without one is no facet the loader could read, and loading it as an empty facet would
claim that the piece has no notes, chords, labels or measures. The loader used to fail on it
with whatever came first (`AttributeError: 'NoneType' object has no attribute 'empty'` for a
notes, chords or harmonies file, `... 'columns'` for a file naming no facet, pandas'
`EmptyDataError` for a measures file). Now each is refused with a `ValueError` naming the file.
A companion is different: the caller did not name it, and a harmonies file is complete without
its measures companion (that companion only states where the last label ends). A harmonies file
whose measures companion was empty used to fail with `... 'iterrows'`, then was refused; an
empty companion is now passed over exactly as a missing one is, so the harmonies load.

The proof writes zero-byte files in `tmp_path`. `Ms3Loader.from_file` of each of
`p.notes.tsv`, `p.chords.tsv`, `p.harmonies.tsv`, `p.tsv` and `p.measures.tsv` must raise
`ValueError` with exactly `Ms3Loader cannot read '<path>': the file holds no table (an ms3 TSV
file states its columns in its first line).`, `<path>` the file's full path. The harmonies
table of "MS3 facet discovery" beside an empty `p.measures.tsv` loads, with and without
`auto_discover` (with it, the empty file is discovered and must be passed over rather than
loaded; without it, the end of the last label is still looked up in the measures companion).
Its annotations table equals, row for row, the one loaded from the same harmonies table with no
measures file at all, and its two label spans are exactly `6` quarters and null: the last
label's end is stated nowhere, so an empty companion must not invent one.

## Coordinate exactness

Temporal coordinates use structs with `value`, `numerator`, and `denominator`. Populated
coordinates must retain their pair; instant events must keep null `end` and `duration` values.
The flattened Chopin timeline contains exactly 547 rows: 31 instants and 516 intervals. Known
Partitura divisions include start `11/2` with duration `3/4` and start `3/4` with duration `1/4`.

There are no `pytest.approx` calls and no tolerances in the score-loader tests. Exact integers,
Fractions, binary halves, zero offsets, metadata values, and coordinate extents use equality.
`test_partitura_exactness.py` compares every Partitura start with its division count over the
divisions per quarter the file states (16 for Chopin Op. 10 No. 3, 72 for WoO71): a note at
division `t` starts at exactly `t/16` (or `t/72`) quarters, the first note at division 0. The
floating-point `quarter_map` is not the oracle, since it cannot state `t/72` exactly.

## MeasureMap and flow CSV contracts

### Timeline-native structure on the Rondeau specimen

The Couperin Rondeau expectations are derived directly from
``c11n08_Rondeau.measures.tsv`` resolved through the score corpus. Its 60 rows
carry repeat ends at MC ``9``, ``18``, ``27``, and ``60`` and repeat starts at
MC ``10``, ``19`` and ``28``. Each repeat end is a destination (``repeat_end``)
of the Jump at its measure's exact ``qstamp + actual_length``, and the place it
goes on at (``FlowControlRegistry.place_of``) must be the exact ``qstamp`` of MC
``1``, ``10``, ``19`` and ``28`` respectively. The last three name their repeat
start. The first has no printed start: its destination states no place
(``{repeat_count: 1, manifestation: repeat_end}`` and nothing else), and the
place is the start of its section, the piece's. The expected coordinates are
derived from independently parsed measure facts.

The ``jump_bwd`` column adds two da capo destinations. It holds ``start`` on MC
``18`` and MC ``27`` and is empty everywhere else. A backward target of ``start``
names the beginning, so each is a destination without place on the Jump at its
measure's end. Prefix sums of ``act_dur`` × 4 over the timeline's own measure map
give the end of MC ``18`` as ``23 + 1 = 24`` quarters and the end of MC ``27`` as
``35 + 1 = 36`` quarters, so the two go on from ``24`` and ``36`` at ``0``. Both
lie on the Jumps of the repeat ends of those measures: a barline has one Jump,
and the registry holds exactly ``4``. The ``play_until`` cells (``segno``) are
neither ``fine`` nor a coda, so the manifestation is plain ``da_capo``.

The TSV has no ``breaks`` cell containing ``section``, and what its two D.C. play
until is followed by a jump (``jump_fwd`` ``2e`` and ``3e``), so the registry
holds no break and no section break. The markers ``1e``, ``2e`` and ``3e`` are
jump targets at the starts of MC ``10``, ``19`` and ``28`` (``12``, ``24`` and
``36`` quarters) that keep their names and have no manifestation. The ``segno``
of MC ``9`` is named by ``play_until`` alone: it is where the two D.C. stop and
go on, the end of that measure, and no jump target.

Both normal and flattened timeline creation must store one ``MeasureMap`` and the
same flow-control facts: the timeline holds its map as one object, returned
identically on every access, with exactly ``60`` measures (one per row of the
TSV), and flattening merges events only, never dropping the map or a flow-control
fact. The registry's ``flow_control`` array is serialized through JSON and read
back to an equal array holding ``4`` jumps. The whole timeline is serialized
through JSON and restored as well: the restored payload must equal the original
payload, which is a fixpoint over every structural key, the restored registry
must hold exactly ``4`` jumps, and the restored measure map must equal the
original under type-aware measure equality.

An unfolded measures table cannot be a measure map. The map lists measures in
printed order, and each measure id is its Measure Map row ``ID``, which for a
measures table is the printed measure count (``mc``) as a string. ``c11n08_Rondeau_unfolded.measures.tsv`` has ``138`` rows that replay
the printed measures in performance order: its ``mc`` column reads
``1..9, 1..18, 10..18, 1..9, 19..27, ...``. The count ``1`` therefore occurs
more than once, and so does the id ``"1"``. Creating a timeline from that table
must raise ``ValueError`` stating that measure IDs must be unique within a
``MeasureMap``. The rows are a defect of the source, not a lossy reading of it,
so the loader must not return a timeline without its measure structure. The
uniqueness check runs before any per-measure count or ``qstamp`` comparison, so
it must emit no warning at all.

The `.mm.json` loader reads each row's `offset_within_measure` as the file
states it and infers none (`TestOffsetsAsStated`). The Measure Map standard
numbers an anacrusis 0 by convention (pyMeasureMap's `PMeasure.number`: a number
"typically follows musical convention", "except in the case of anacruses which
start instead on (0, 1, 2...)") but defines no offset within a bar, so a number
0 states no offset: it is the floating measures' convention that places the row
in bar 0. A file whose first row is numbered 0 or 1, in 4/4, with actual length
1 must load as an `IrregularMeasure` stating no offset (`stated_offset` `None`)
whose document row carries no `offset_within_measure`, while floating measures read 0.75 at 0, 1.0 at 1 and
2.0 at 5; `with_anacrusis_offsets()` gives the `MeasureConstituent` at offset
exactly 3 (nominal 4 minus actual 1) whose row carries
`"offset_within_measure": [3, 1]`. A loader that wrote the 3 into the map would
report an offset the file does not state. A first row that states its own
`offset_within_measure` keeps that offset. Two adjacent first rows numbered 0
(1 and 3 quarters, then a bar numbered 1) both stay `IrregularMeasure`s and
form one floating measure by adjacency: 1.0 at 0, 1.25 at 1, 2.0 at 4. The loader also reads the measure-table spelling `-1` in `next` (the end of the
piece). The row form refuses it as a count naming no row, so the rows are read
without it and the measure map leaves it out; the loader's own expanded data
and measure table keep it where the file states it. Every folded corpus
`.mm.json` file states `-1`, so loading `WoO71.measures.mm.json` at all pins the
conversion. Measures are
built from the expanded rows themselves, never from the measure table the loader
also fills. On the corpus, `WoO71.measures.mm.json` states no offset for its
upbeat, so it opens with an `IrregularMeasure`; its floating measures read at 0,
1 and 3 what those of `WoO71.measures.tsv` read, whose `mc_offset` states 1 for
MC 1, and `with_anacrusis_offsets()` gives the `.mm.json` map exactly that offset
of 1.

**A Measure Map file whose bracket states several passes.** No corpus file
states a `volta`, so the case is a file written for it: four 4/4 measures,
the third with `end_repeat` and `volta: [1, 3]`, the fourth with
`end_repeat` and `volta: [2]` (the measures of the format's flow fixture
"Volta brackets 1, 3 and 2"). What would prove the loader wrong: the list
refused, flattened to one number, or lost between the file and the
timeline. So every station is compared with what the file states:

- the expanded rows keep `[1, 3]` and `[2]` as lists;
- the measure table holds them in `volta_list` (`[None, None, [1, 3],
  [2]]`) and nothing in `volta`; its summary names the voltas `{1, 2, 3}`;
- the timeline's measures state `(1, 3)` and `(2,)`, and its rows written
  back state `[1, 3]` and `[2]`;
- the timeline's flow control is, element for element, what the rules of
  `tests/timelines/README.md` ("Measures and flow control") give for these
  rows: one Jump at 8 with the destinations `by` 0 on the passes `[1, 3]`
  and `to` the jump target at 12 on the passes `[2]`; at 12 the Break and
  the jump target of the second bracket and the first bracket's repeat end;
  at 16 the second bracket's repeat end with `reset: false` (compared as
  "Signs written as flow control" says: canonical order asserted, each
  element named by the order the loader, seeded, minted it);
- the same file with the integers `1` and `2` in place of the lists gives
  the measures `1` and `2`, the column `volta` `[None, None, 1, 2]` and an
  empty `volta_list`: a number is never read as a list.

**Stored measure tables keep the two forms apart, and old files read as
before.** A measure table of rows stating `2`, `[1, 3]`, `[1]` and no
bracket, written to a Parquet file and read again, has the columns `volta`
`[2, None, None, None]` and `volta_list` `[None, [1, 3], [1], None]`, and
the measure map built from it states `2`, `(1, 3)`, `(1,)` and `None`. A
file written before the list column existed (the same table without it,
`volta` an `int64` column) reads to the measures its integers state.

MeasureMap tests require unique MC values, monotonic `qstamp`, valid `next` references,
397 folded WoO71 measures, and matching MS3 MCs and repeat presence. Its schema must include flow-control and identity fields. The synthetic summary
contains three measures, one repeat start, and one repeat end.

Flow CSV tests enforce right-open contiguous atomic ranges. Exact samples are
`c05n05_musete`: `A=(1, 6)`, `B=(6, 17)`, `C=(17, 32)`, `D=(32, 59)`;
`polyrhythm_only`: `A=(1, 15)`; and `rachmaninoff`: `A=(1, 375)`. Live Partitura segments are
compared against the corresponding CSV rows.

## Gold flows

`test_flow_gold.py` plays the seven pieces of `target_flows/` from their ms3 measures tables.

**What proves the flow right.** A `.flow.csv` file was written by hand as the flow a musician
plays, and it is the only statement of that flow that does not come from this library. So the
test takes nothing from the library but its public path: `Ms3Loader` creates the timeline, the
engine plays the timeline's own flow control, `measure_ranges` states the runs in measure
counts. The result must equal the file's rows exactly: the same number of rows, the same
`[mc_start, mc_end)` of each, and the same letters of the atomic sections each covers, for
`default` and for `single`; and the atomic sections must equal the `atomic` rows. A finding
of the `default` walk is a failure too, since a correct score plays through. Going through
once leaves the earlier brackets out, and `single` reports each such stretch: its findings
must be exactly the measures the file's `default` rows play and its `single` rows do not,
each stretch of consecutive measures one `never_played` with the cause `single_playback`,
compared in measure counts (`_left_out` reads them from the file alone, `_found` states the
engine's findings through `measure_ranges`). Nothing is patched between the three steps, so a
wrong sign, a wrong rule and a wrong conversion each show.

- **`c05n05_musete`, `c11n08_Rondeau`, `op18_no4_mov4_flow`, `WoO71`**: `default`, `single`
  and `atomic` equal the file; `default` finds nothing; `single` finds what the file leaves
  out of it: nothing for the Musette and the Rondeau, MC 44, 93 and 102 for Op. 18 no. 4,
  MC 260 for WoO 71; `repeat_end_findings` is empty.
- **`rachmaninoff`, `polyrhythm_only`**: no jump, break or jump target. The file states one
  atomic section and one `default` row, both the whole piece, and no `single` rows; `default`
  and `single` are both played and both must be that one row.
- **The rows of a file never span a section break.** WoO 71 has twelve; its `default` rows
  are 25, its runs 13 (the first three `[1, 22)`, `[12, 43)`, `[33, 94)` against the file's
  `[1, 22)`, `[12, 22)`, `[22, 43)`, `[33, 43)`, `[43, 73)`). The form of the file therefore
  divides a run at every section break it crosses, which `measure_ranges(divide_at=…)` does;
  the engine's runs are not divided. A test pins both numbers so that the division stays a
  stated step.
- **`flow_only`, the stress score, as its source stands.** The second of three brackets has
  no sign at its end. The flow is the file's first four rows, `[1, 4)`, `[1, 6)`, `[4, 5)`,
  `[6, 7)`, and ends at the break between the second and the third bracket (10 quarters): the
  walk reports `flow_ends_at_break` there and `never_played` for `[10, 37)`. The atomic
  sections are the file's thirteen all the same. `repeat_end_findings` returns the repeat end
  of MC 8, whose repeat would begin right behind the last bracket.
- **`flow_only`, repaired.** `conftest.repaired_stress_score` is the one worked repair of
  the suite, done on a copy of the loaded registry as an editor would do it. A repair adds
  elements and rejects elements; none is deleted or changed in place.
  1. *Reject.* The Jumps at the ends of MC 8 and MC 14 each hold one destination, a repeat
     end without a place (no repeat start is printed for it). The editor records the belief
     `false` on both with `registry.with_belief(id, actor, "false")`: they stay in the
     registry and in what it writes, and are left out of every flow.
  2. *Add the places.* Two JumpTargets (`repeat_start`) at the starts of MC 8 and MC 13,
     provenance method `manual`, stated by the editor.
  3. *Replace.* At each of the two coordinates one new Jump holding the destination of the
     rejected one (`repeat_end`, `repeat_count: 1`) with `to` naming its new start. A
     rejected Jump and its replacement share a coordinate.
  4. *Add the way past the third bracket.* A Jump at the end of MC 6 (the second of three
     brackets, which has no sign at its end) `to` the start of MC 8.

  The test asserts the bookkeeping (five elements more than the loader wrote, exactly two
  of them rejected, by the editor; three more elements read by the engine than before; the
  five added ones `manual`; the loaded timeline's own registry untouched) and then the
  result: `default` and `single` equal the file's rows, `default` without a finding and
  `single` with the three brackets it leaves out (MC 5, 7 and 14, each `single_playback`),
  and the atomic sections equal its `atomic` rows. The file's `ms3` and `music21` rows are another tool's
  unfolding and are not computed.

## Signs written as flow control

A score loader writes repeat signs and brackets through the one translation of its measure map
(`tests/timelines/README.md`, "Measures and flow control"). Every other sign comes from the
columns of the measure table that each loader fills from its source: `markers`, `jump_bwd`,
`jump_fwd`, `play_until`, `breaks`, `barline`. `test_flow_gold.py` proves that writing on two
kinds of table.

**How the elements are compared.** The loader mints every element's ID from its own minter
(seeded here, `seed=1`), in the order it writes them; the array is written in canonical order,
by coordinate and then by ID, and a Jump's destinations by place, a destination `to` an
element by that element's ID. A random ID decides the order of elements that share a
coordinate, so each test first asserts that the array stands in that canonical order. It then
names each element `<role>_<k>`, the k-th element of its role the loader minted (the position
of an ID in the minter's sequence is read off `IdMinter(1)`), renames every reference with
it, and compares the array, sorted by coordinate and name, with the expected one. A reference
to the wrong element therefore fails, whatever the IDs are spelled.

**On the corpus**, where the expected elements are read off the table by hand:

- The Musette's whole `flow_control` array, nine elements, each commented with the cell it
  comes from. It shows the three readings of a marker: `segno` (named by `jump_bwd`) and `2e`
  (named by `jump_fwd`) are jump targets at their measures' starts, `1e` (named by no row) is
  one too, and `fine` (named by `play_until` only) is none: at the END of its measure it is a
  break ending the flow after the D.S. of MC 58, which states no `jump_fwd`, and a
  destination `to` the `2e` target after the D.S. of MC 31, which states one.
- The Rondeau: its `segno` is played until by both D.C. and is no jump target; the Jump at
  its measure's end holds the repeat end and the two destinations to `2e` and `3e`, each
  `after` its D.C., which is named without place keys.
- WoO 71: the twelve section breaks lie at the ends of MCs 21, 42, 72, 93, 114, 135, 156,
  177, 198, 219, 240, 261 and the five barlines (four `double`, one `end`) at the ends of
  MCs 53, 72, 261, 329, 371.
- `next`: the Musette's MC 16 states `1, 17, 32, -1`. The measure table keeps the cell and
  the measure map the successors `("1", "17", "32")`; nothing of it is flow control.

**On tables written by the test** (4/4 bars through `Ms3Loader`, so the real reading of
the columns is part of what is tested), one sign combination each, the whole array and the
runs it plays: a D.S. al Coda over a repeat (the To Coda destination shares the Jump of the
repeat end and names the leap with its place), a D.C. al Fine, two leaps playing until one
Fine (two breaks at one coordinate, each naming its leap), `repeats: startend`, `breaks`
cells with and without `section`, and markers no row names.

**A sign whose meaning the source leaves open is written with what it does state.** Two
signs were left out before although the elements can state them, so each is proved by the
whole array written, no warning logged, the flow derived by hand, and the format's validator
accepting the manifest:

- *A Fine no D.C. or D.S. plays until.* A Fine means "end here once the piece has come
  back", and the leap that brings it back is what the table lacks (a parse that lost the
  D.C.). It is written as a break (`fine`) at its measure's end with
  `ends: {passes: {from: 2}}`: the first arrival goes on, every later one ends the flow.
  Three bars with the Fine on the second: one break at 8 and the flow [0, 12), the Fine
  not acting. With the lost D.C. added by hand at 12 (`repeat_count: 1, reset: false`) the
  flow is [0, 12) [0, 8): the hint the loader kept is enough.
- *A D.C. on the barline of a repeat end without a printed start.* Both would go on
  without a place, and the destinations of one Jump are distinct places; the D.C.
  therefore names the timeline itself (`to` its ID), which is its start. Four bars, a
  section break after the first, repeat end and D.C. on the third: one Jump at 12 holding
  the repeat end (no place) and the D.C. (`to` the timeline's ID). The two places differ, which the
  section break makes visible: the repeat goes back to its section's start (4), the D.C.
  to the timeline's (0). The restoring destination is taken first, so the flow is
  [0, 12) [4, 12) [0, 16). The ID named is the timeline's own, whatever the loader
  minted it.

**What cannot be written is left out and logged.** Seven tables each state one sign the
elements cannot express, and each must give exactly one warning with its text and exactly the
remaining elements: a D.S. whose segno no measure carries; a `jump_fwd` on a row without
`jump_bwd`; a `play_until` and a `jump_fwd` naming a marker no measure carries; a `jump_fwd`
without `play_until`; a To Coda in the measure of its own leap; and a To Coda shared by two
leaps to one coda (a D.S. and a D.C. both playing until `coda` and going on at `codab`): the
first leap's destination is written, the second would have the same place on the same Jump,
and one `after` names one leap, so it is left out naming its measure.

## Flows written from a loaded score

`Timeline.create_flow_maps_from_flow_control()` is proved on synthetic flow control in
`tests/timelines/README.md` ("Atomic sections and computed FlowMaps"). What that cannot show
is that the Regions and FlowMaps written for a real score are the ones its gold file states,
since the gold tests above compare the engine's runs and never what is written. So for Op. 18
no. 4 and WoO 71, loaded from their ms3 tables:

- the atomic-section Regions, turned into measure counts, equal the file's `atomic` rows, each
  Region's name being the row's letter;
- the chunks of the `default` and of the `single` FlowMap, read as the names of the Regions
  they list, equal the `atomic_segments` of the file's `default` and `single` rows, in order
  (20 and 10 chunks for Op. 18 no. 4, 37 and 25 for WoO 71; the file's rows end at section
  breaks, which does not change the sequence of letters);
- the timeline's whole manifest, with measure map, flow control, the Regions and the three
  FlowMaps, is accepted by `timetoshare.validate`, lists the FlowMaps in canonical order, by
  ID; read back it holds equal Regions, FlowMaps and flow control and writes the same manifest
  again.

## The order a source states

Two kinds of source state the order of their measures beside the signs: an ms3 measures table
and a Measure Map file list each measure's successors (`next`), and Verovio writes an
expansion out. `loader.create_stated_flow_map(timeline)` writes that order as a FlowMap of the
score's timeline (provenance method `imported`, no convention, its ID minted by the loader,
the timeline's only FlowMap) and says where the default flow
of the timeline's flow control differs from it. The walk and the writing are proved on
synthetic measures (`tests/timelines/README.md`, "Measures and flow control"); here the
question is whether real sources agree with the engine, and each expected value has an oracle
that is neither the walk nor the engine:

- **ms3, where source and engine agree.** For the Musette, the Rondeau, Op. 18 no. 4 and
  WoO 71 the stated FlowMap, resolved and written as measure counts in the form of the gold
  file, equals the file's `default` rows; `differs_at` is None and no warning is logged. The
  gold rows were written by hand, so the equality proves the walk on `next` with a D.S. al Fine
  (the `-1` after the Fine, which the measure map does not keep and the measure table does),
  brackets and nested repeats.
- **ms3, where they differ.** The stress score's `next` is ms3's own reading of the score. The
  stated FlowMap equals the file's `ms3` rows (sixteen, never computed by this library), and
  the default flow ends at the Break between the second and the third bracket: the two agree
  for the first four runs, 6 + 9 + 1 + 1 = 17 quarters, so `differs_at` is 17 quarters and one
  warning says so.
- **A Measure Map file.** `n04op18-4_04.measures.mm.json` states `next` and no `volta`. Its
  flow control therefore holds the repeats without the brackets, and its default flow plays the
  first ending (MC 44, [157, 160)) again on the second pass, where `next` goes from MC 43 to
  MC 45. They agree for the runs [0, 32), [0, 64), [32, 96), [64, 160) and for [96, 157) of
  the fifth: 32 + 64 + 64 + 96 + 61 = 317 quarters. The stated order itself is the same eleven
  stretches as the ms3 table's of the same score.
- **A source that states none.** A MusicXML score read by `PartituraLoader` gives None, and
  the timeline holds no Region and no FlowMap afterwards.
- **Verovio**: see "Fixtures and what they prove", `repeat.mei`, and the hardening test.

## VerovioLoader

`test_verovio_loader.py` loads small MEI files written by the test module itself (into
`tmp_path`), so that every expected value follows from the encoding by the reasoning below, plus
provisioned specimens from the corpora `score`, `vienna_1x22` and `parangonar`. Values that only
Verovio decides (generated ids, grace-note placement) were established with **Verovio 6.4.1**
and are pinned to it: those tests skip on another version. The module is skipped when `verovio`
is not installed. Unless an option says otherwise Verovio plays 120 quarters per minute, so a
position of *q* quarters lies at *q*/2 seconds; every value below is a whole number of
milliseconds, which Verovio's integer `tstamp` states exactly.

### Fixtures and what they prove

**`basic.mei`**: two measures of 9/8 (`m1`, `m2`), two staves, one `<mdiv xml:id="mdiv1">`
without `@label`.

| Staff 1 | Staff 2 |
|---|---|
| m1: rest `r1` (8th) · chord `c1` (quarter, `@staff="2"`: `c1a` C4, `c1b` A3 with `accid.ges="f"`) · duplet `tu1` (`num=2 numbase=3`: `d1` E5, `d2` F5, 8ths) · `t1` G4 dotted quarter, tied to `t2` | m1: `b1` C3 dotted half · `b2` G2 dotted quarter |
| m2: `t2` G4 dotted quarter · `t3` A4 dotted half, tied to `#outside` (no such element) | m2: rest `r2` dotted quarter · one F♯3 dotted half **without `xml:id`** |

A `<tempo xml:id="tempo1" tstamp="1">Andante très expressif</tempo>` sits in m1.

- **Exact onsets.** An 8th is 1/2 quarter; a duplet 8th is 1/2 × 3/2 = 3/4. Hence `r1` 0–1/2,
  `c1a`/`c1b` 1/2–3/2, `d1` 3/2–9/4, `d2` 9/4–3, `t1` 3–9/2, `b1` 0–3, `b2` 3–9/2, `t2` 9/2–6,
  `t3` 6–9, `r2` 9/2–6, the generated note 6–9. The stored cells of `d2` hold numerator 9 and
  denominator 4; the timeline's number type is `Fraction`. All of these are dyadic, so a float
  reading of the timemap would store the very same cells: they prove the values, not that the
  loader reads exactly. `startid.mei` below holds the triplet that does.
- **In-measure offsets.** `mc_onset` is the position in the measure: `t2` 0, `t3` 3/2. `mn_onset`
  is not written (it would repeat `mc_onset`) and stays null.
- **Ids.** Note ids are the fixture's `<note>` `xml:id`s (read with the standard library from the
  fixture) plus one generated id; rests are `r1`, `r2`; the tempo indication is `tempo1` at 0 with
  its text verbatim. `notated_id` equals `id` on every event (nothing is expanded). The generated
  id is the same in two loads, and with 6.4.1 it is `s3clx4n` (seeded by `xmlIdChecksum`).
- **Structure.** Timeline ids are minted from the loader's minter (`score:clt_…`, the root
  first, then the movements in document order; `rendered:cpt_…` after the C-Map's `cmap_…` on
  the physical tree). The tests load with `seed=0` and compare with a fresh `IdMinter(0)`'s ids;
  "Ids of a given root" below states the rule. The root is one `ContinuousLogicalTimeline` in quarters, length
  9. The `<mdiv>` has no name, so it makes no child (see "Named and unnamed `<mdiv>`s" below):
  the root has no children and holds all 13 events itself (10 notes, 2 rests, 1 tempo
  indication): its own events are every event of the tree. The
  `MeasureMap` has `m1`, `m2` named `1`, `2`, at 0 and 9/2, each 9/8 with actual length 9/2;
  neither measure id is an event. No flow control, no FlowMap.
- **Ties.** `t1` is `i`, `t2` `t`, `t3` `i`; every other note has none. The dangling tie `tie2`
  is listed under `dangling_ties`, logged once as a warning, and nothing is invented: `t3` ends at
  9, where the timemap ends it.
- **Staff and pitch.** The chord notes have staff 2 (the chord's `@staff`), voice 1 (the
  `<layer>` number, stored once, in `voice`) and `chord_id` `c1`; `r1` has staff 1, voice 1; no
  other event has a `chord_id`. `c1b` is `A♭3`, specific pitch `{fifths: -4, octave: 3}` and no
  `cents` column, MIDI pitch 56; the generated note is `F♯3`, MIDI pitch 54. For every note the
  MIDI pitch Verovio reports equals `12 × (octave + 1)` plus the semitones of the letter of the
  stored `fifths` (`"FCGDAEB"[(fifths + 1) mod 7]`) and its accidentals (`(fifths + 1) div 7`):
  two independent readings agree.
- **Physical timeline.** `create_physical_timeline()` is a `ContinuousPhysicalTimeline`
  `rendered:cpt_…` in seconds, number type `Fraction`, length 9/2, `meta["provenance"] ==
  "verovio_rendered"`, no child. Every event lies at half its quarter
  position (`d2` 9/8–3/2, `t3` 3–9/2, `tempo1` 0). Its events carry `mc` (1 and 2) but no
  in-measure offset: those are quarters, which have no place on a seconds axis. The logical timeline's C-Map, built with output number type `fraction`, maps
  9/4 quarters to exactly `Fraction(9, 8)` seconds, and the physical timeline's C-Map maps 9/8 back
  to exactly `Fraction(9, 4)`. `attach_cmap=False` attaches none.
- **Two-phase contract and options.** `from_file` and `load` give the same events;
  `create_timeline(uid="fixture", name="Fixture")` keeps both and still has no child. The store
  metadata records the version and the options the toolkit ran with,
  `{"xmlIdChecksum": True, "mdivAll": True}`. A second source raises.

**`grace.mei`** (4/4, one staff): m1 `a1` C4 quarter · unaccented grace `g1` · `p1` D4 quarter ·
accented grace `g2` · `p2` F4 half; m2 unaccented grace `g3` at the measure start · `p3` C5 half ·
chord `ch1` (E4 G4 C5, half) under `<arpeg>`. Verovio's rules (`InitTimemapAdjustNotesFunctor`,
Verovio ≥ 4.4): an unaccented grace lasts 120/2048 = 15/256 quarter and ends at its principal's
notated onset, unless that would cross the measure start, where the principal is delayed instead;
an accented grace takes `@grace.time` (default 50 %) of its principal and delays it; an arpeggio
is rolled by the same 15/256 per note. Expected: `g1` 241/256–1, `p1` 1; `g2` 2–3, `p2` 3–4;
`g3` 4–1039/256, `p3` 1039/256–6; `ch1a` 6, `ch1b` 1551/256, `ch1c` 783/128, all ending at 8.
Field `grace` is `unacc`/`acc` verbatim from the `<graceGrp>`; principal notes have none. On
the physical timeline `g1` starts at 471/1000 s (241/256 quarter at 500 ms per quarter is 470.7 ms,
which Verovio rounds to the millisecond) and `p3` at 2029/1000 s: exact, not a binary fraction. Known
issue: these are Verovio's performed positions, not the notated onsets; the loader does not undo
them.

**`repeat.mei`** (2/4): `m1` (`left="rptstart"`, note `m1n`, tempo `tp1` at `tstamp="2"`),
`m2` (`right="rptend"`, `m2n`), `m3` (`m3n`). Verovio's default expansion plays m1 m2 m1 m2 m3:

- Events `m1n` 0, `m2n` 2, `m1n-rend2` 4, `m2n-rend2` 6, `m3n` 8 (length 10); the second-pass
  events have `notated_id` `m1n`, `m2n`. The tempo indication appears once per pass: `tp1` at 1
  and `tp1-rend2` at 5 (beat 2 of 2/4 is one quarter after the measure start).
- The timeline is the unfolded one: its `MeasureMap` lists `m1`, `m2`, `m1-rend2`, `m2-rend2`,
  `m3` named `1`, `2`, `1`, `2`, `3`, all 2/4, without flow control and without a FlowMap.
- The order of the expansion is a FlowMap of the printed score. The printed timeline is the
  one the same file gives with `expandNever`; `create_stated_flow_map` of the expanding loader
  writes onto it the Regions [0, 4) and [0, 6) and a FlowMap listing them, provenance method
  `imported`. Resolved, the stretches lie at 0 and 4 of the played axis (printed position 1
  unfolds to 1 and 5; played position 5 folds to 1), and the default flow of the printed
  timeline's flow control is the same (`differs_at` None). Given the unfolded timeline, the
  call is refused: its measures are not the printed ones. A loader with `expandNever` states
  no order and returns None.
- The store's measure table is the printed one: three rows at 0, 2, 4, `m1` opening and `m2`
  closing the repeat. The flow control written from it plays MC 1 2 1 2 3, Verovio's order.
- With `options={"expandNever": True}` nothing is expanded: three events, the printed
  `MeasureMap` on the timeline, the repeat as one jump in its flow control, no FlowMap;
  the store's measure table is the expanding load's in every column but `parse_id`
  (each run its own parse), its locators `xml:id=m1, key=1`, `xml:id=m2, key=2`,
  `xml:id=m3, key=3` (the measure's `xml:id` as the step `xml:id`, then its `@n` as the
  step `key`; a locator is written here as its steps `name=value` joined by `, `).

**`repeat_endings.mei`** (2/4): `m1`–`m2` a plain repeat, then `m3` (`rptstart`), first ending
`m4` (`rptend`), second ending `m5`. Verovio 6.4.1 renders m1 m2 m1 m2 m3: no second pass of m3
and neither ending. The expansion states no length for the printed measures `m4`, `m5`, so the
loader reads the printed lengths from a second Verovio rendering with `expandNever`; nothing is
computed by the loader. Expected: one warning naming the two measures; store metadata
`omitted_measures == ["m4", "m5"]`; the printed table `m1`…`m5` at 0, 2, 4, 6, 8, each 2 long,
identical to the table of a load with `expandNever` (whose `omitted_measures` is empty) in
every column but `parse_id` (two runs with other options are two parses; the
locators, `xml:id=m1, key=1` … `xml:id=m5, key=5`, are equal); the
rendered timeline of length 10 with the `MeasureMap` `m1`, `m2`, `m1-rend2`, `m2-rend2`, `m3`
and the events `m1n`, `m2n`, `m1n-rend2`, `m2n-rend2`, `m3n` (`m4n`, `m5n` are not rendered),
each located by its rendered id and the printed note's key (`xml:id=m1n, key=m1n`, the
second pass `xml:id=m1n-rend2, key=m1n`, `xml:id=m3n, key=m3n`). The
printed table's default flow is MC 1 2 1 2 3 4 3 5, which is not Verovio's order: that
difference is the defect, and the hardening experiment below is where it is recorded.
`expandAlways` raises (it writes the expansion into the MEI tree, which then no longer states
the printed score).

**`two_movements.mei`**: `mdiv` `mov1` (`n=1`, `label=I`, 2/4: `n1` C4 and `n2` D4 quarters,
`n3` E4 half) and `mov2` (`n=2`, `label=II`, 3/4: `n4` F4 dotted half, `<tempo midi.bpm="60">`
`t2`). Verovio continues the second movement where the first ends: one timemap entry at 4 holds
the end of `n3`, the measure start of `m3` and the onset of `n4`; seconds continue (2 s).
Expected: root length 7; both `<mdiv>`s are named, so the children are `score:clt_…` [0, 4) and
`score:clt_…` [4, 7) (the same with `uid="score"`), named `I`, `II`, with `meta` holding `count`
(1, 2), `xml_id`, `n`, `label` verbatim and `element` `mdiv`. `n4` is at 0 in its child and
at 4 on the root; `t2` belongs to the second child. The root's `MeasureMap` (measures at 0, 2, 4)
and C-Map serve the children through the root: the root's timestamp table gives `n4` 2 seconds;
a child carries neither. On the physical timeline the second child starts at 2 s and lasts 3 s
(three quarters at 60 per minute); the children are `rendered:cpt_…` and `rendered:cpt_…`. Both C-Maps
are exact between anchors as well: 10/3 quarters are exactly 5/3 seconds and 13/3 quarters 7/3
seconds (the second across the tempo change), and back. With `options={"mdivXPathQuery": "./mdiv[2]"}` only the second
movement is loaded: one child `score:clt_…` whose `meta["count"]` is still 2 (`count` numbers every
`<mdiv>` of the file), at 0 with length 3.

**Named and unnamed `<mdiv>`s.** An `<mdiv>` is a child timeline only when it has a name, its
`@label`; an `<mdiv>` without `@label`, or with an empty or blank one, makes no timeline (`@n`
is a number, not a name). What an unnamed `<mdiv>` holds, events and measures, belongs to the
nearest named ancestor `<mdiv>`'s child, else to the root, and a named `<mdiv>` nests under the
child of its nearest named ancestor, else under the root. A named child's `name` is the label
verbatim and its `meta` keeps `count` (its place among every `<mdiv>` of the file, unnamed ones
included), `xml_id`, `n`, `label`, adding `"element": "mdiv"`; its id is minted as before. What
proves the rule: the tree (which timelines exist, their names, meta, offsets, lengths, and which
timeline holds each event) changes with the labels alone, while every event's position on the
root stays the one the timemap states, so the holder moves and no coordinate does. Each fixture
is 2/4, one half note `{measure}n` per measure, so measure `mK` starts at `2(K-1)` quarters:

- `basic.mei` (one unnamed `<mdiv>`): no child; the root holds every event (above).
- `named.mei`: one `<mdiv xml:id="solo" label="Rondo">` with `m1`, `m2`. Root length 4, one child
  `score:clt_…` named `Rondo`, offset 0, length 4, meta `{"count": 1, "xml_id": "solo", "label":
  "Rondo", "element": "mdiv"}`, holding `m1n` at 0 and `m2n` at 2; the root holds no event. The
  physical timeline has the same tree, `rendered:cpt_…` of length 2 seconds.
- `siblings.mei`: `<mdiv xml:id="first" label="I">` (`m1`, `m2`), then an unnamed `<mdiv
  xml:id="second">` (`m3`). Root length 6, one child `score:clt_…` named `I` at offset 0, length 4
  (its own measures only, not the unnamed sibling's), meta count 1, holding `m1n`, `m2n` at 0 and
  2; the root holds `m3n` at 4. On the root, `m1n`, `m2n`, `m3n` are at 0, 2, 4.
- `nested.mei`: an unnamed `<mdiv xml:id="work">` holds a named `<mdiv xml:id="set"
  label="Variationen">` and an unnamed `<mdiv xml:id="coda">` (`m4`); `set` holds an unnamed
  `<mdiv xml:id="group">`, which holds a named `<mdiv xml:id="v1" label="Var. 1">` (`m1`, `m2`)
  and an unnamed `<mdiv xml:id="v2">` (`m3`). Document order counts `work` 1, `set` 2, `group`
  3, `v1` 4, `v2` 5, `coda` 6. Expected: root length 8 with one child `score:clt_…`
  `Variationen` (count 2) at offset 0, length 6; that child has one child `score:clt_…` `Var. 1`
  (count 4) at offset 0, length 4: the unnamed `work` and `group` are skipped, and `v1` nests
  under `set`. `Var. 1` holds `m1n`, `m2n` (0, 2); `Variationen` holds `m3n` (at 4 in it, from the
  unnamed `v2` within the unnamed `group`); the root holds `m4n` (at 6, from the unnamed `coda`
  under the unnamed `work`). On the root the four notes are at 0, 2, 4, 6.

**`unnumbered.mei`** (2/4, one staff, one note per measure): `u0` without `@n` (an upbeat, `u0n`
C4 quarter), `m1` `n="1"` (`m1n` D4 half, `right="dbl"`), `ux` without `@n` (`uxn` E4 half, the
measure after the double barline), `m2` `n="2"` (`m2n` F4 half). A measure the source leaves
unnumbered is unnumbered in the `MeasureMap`: the loader used to give it its count as number and
name, so the upbeat read "1", the number of the measure after it, and `ux` read "3". What proves
the measures are read as stated and not numbered by position:

- **Numbers and names.** The `MeasureMap` holds `u0`, `m1`, `ux`, `m2` with counts 1–4, numbers
  `None`, 1, `None`, 2 and names `None`, `"1"`, `None`, `"2"`, at 0, 1, 3, 5 with actual lengths
  1, 2, 2, 2 (Verovio times the upbeat by its quarter note). A count standing in for a missing
  number would give 1 and 3, and the upbeat's 1 would equal `m1`'s.
- **Floating measures.** The upbeat is a short first measure stating no offset, so the map
  holds an `IrregularMeasure` and floating measures read it as an anacrusis (see "A short first
  measure keeps the offset its table states"), at offset 1, 2/4 less its quarter, which
  `with_anacrusis_offsets()` states in a `MeasureConstituent`. No two adjacent measures carry
  one number, so each measure is its own floating measure and the ordinals count through, the unnumbered ones included: knots at -1, 1,
  3, 5 and the end 7 carry 0, 1, 2, 3, 4, so the readings at 0, 1/2, 1, 3, 5, 7 are 0.5, 0.75,
  1.0, 2.0, 3.0, 4.0. Read without the offset, the upbeat was floating measure 1 of its own and
  every later bar read one higher (1 read 2.0); under the invented numbers `u0` (1) and `m1` (1)
  joined into one floating measure spread over 3 quarters (1 read 1.333 and 3 read 2.0). These
  values exclude both.
- **Measure-number view.** `MeasureNumberMap` answers the row's count where a measure states no
  number, as the format defines it: at 0, 1, 3, 5 it gives 1, 1, 3, 2.
- **Known issue: rows.** The format lets a row state no `number`, but the library's row
  reader numbers such a row by the Measure Map convention (the first row, shorter than its
  meter, as 0, any other by its count), so a row without a number would not read back
  unnumbered. Until that is decided, `to_rows()` keeps writing the count as the number and
  name of an unnumbered measure, and the test pins it as a known issue: the rows of `u0`,
  `m1`, `ux`, `m2` state number and name 1 / `"1"`, 1 / `"1"`, 3 / `"3"`, 2 / `"2"`. A map read
  back from them is numbered, so it is not equal to the loaded one.

**Without events** (`create_timeline(events=False)`, on `basic.mei`, `unnumbered.mei` and
`named.mei`): the timeline is the one `create_timeline()` gives with its events left out. Each
is compared with the full timeline of a fresh loader of the same seed, so the ids are comparable:
the same root id, the same tree (child ids, names, offsets, lengths), the same length and lock,
the equal `MeasureMap`, the same number of C-Maps; and no event anywhere in the tree
(`get_events(include_children=True)` is empty), while the full timeline holds 13, 4 and 2. A
loader that built the structure from the events would lose the length or the children here.

**`fast.mei`**: three 256th notes at `midi.bpm="2000"`, 1/64 quarter apart, then rests to the end
of the 2/4 measure; Verovio rounds the first four entries to the milliseconds 0, 0, 1, 1.
`create_timeline()` works (length 2; the C-Map only needs increasing quarters); `create_physical_timeline()` raises, naming the coinciding entries, because their
order in seconds is not stated.

**Measures of `<mSpace>`** (`space_first.mei`, `space_middle.mei`, `space_last.mei`). An
`<mSpace>` is a measure-long space: valid MEI that states no event, only that the measure passes.
Verovio times a measure by its timed elements, so it gives a measure holding nothing but
`<mSpace>` no timemap entry and no time: in `space_middle.mei` below, Verovio 6.4.1 starts the
third measure at 3, where the first ends, and plays its notes at 3/2 s. Read verbatim, the measure has no length, and a zero-length measure is no measure of the
format (its `actual_length` is strictly positive). What the source states is the meter, and an
`<mSpace>` fills its measure as a measure rest does, so the loader renders Verovio's MEI output
once more with each `<mSpace>` of such a measure written `<mRest>` (same `xml:id`): Verovio then
times the measure itself, at its meter's length and the tempo in force there, in every pass of an
expansion, and nothing is computed by the loader. The rests are no events. Where the measure
stands does not matter: first, in the middle or last (where Verovio opens it at the timemap's end
with no time), it is rendered in its place. Each fixture is 3/4
on two staves, three measures `m1`, `m2`, `m3` (named `1`–`3`), one of them holding only
`<mSpace>` in each layer; the other two hold, in order, staff 1 `x1` quarter + `x2` half, staff 2
`y1` dotted half (the first), and staff 1 `z1` dotted half, staff 2 `w1` half + `w2` quarter (the
second). Expected, for each: root length 9 quarters, the `MeasureMap` `m1`, `m2`, `m3` at 0, 3, 6,
each 3/4 with actual length 3; exactly 6 events, all notes, no rest, none at the `<mSpace>`'s
`xml:id`:

| Fixture | `<mSpace>` in | Onsets of `x1 x2 y1 z1 w1 w2` | First note after the space, in seconds |
|---|---|---|---|
| `space_first.mei` | `m1` | 3, 4, 3, 6, 6, 8 | `x1` at 3/2 |
| `space_middle.mei` | `m2` | 0, 1, 0, 6, 6, 8 | `z1` at 3 |
| `space_last.mei` | `m3` | 0, 1, 0, 3, 3, 5 | — (the physical timeline ends at 9/2) |

The physical timeline is 9/2 s long in each case (nine quarters at 120 per minute), and the C-Map
maps 6 quarters to exactly 3 s. Store metadata `omitted_measures` is empty (nothing is
expanded). `space_empty.mei`, `space_middle.mei` with `m2`'s layers left empty, still raises
naming `m2`: a measure without any content, not even an `<mSpace>`, states no length.

What would fail if the measure were timed by the loader instead of by Verovio, the two cases
below: a repeat (the measure must be played as often as the expansion plays it) and a tempo
change around it (the measure must last at its own tempo, not the next measure's). Each is 2/4
on one staff, a measure `mK` holding a half note `mKn` (C4, D4, E4 by measure) or only
`<mSpace xml:id="mKsp">`; a tempo indication `tK` stands at beat 1 of its measure with its
`midi.bpm`.

- **`space_repeat.mei`**: `m1` (`rptstart`, `m1n`), `m2` (`<mSpace>` only, `rptend`), `m3`
  (`m3n`). Verovio plays m1 m2 m1 m2 m3, so the expanded reading is the unexpanded one unfolded:
  root length 10 quarters; `MeasureMap` `m1`, `m2`, `m1-rend2`, `m2-rend2`, `m3`, named `1`, `2`,
  `1`, `2`, `3`, at 0, 2, 4, 6, 8, each 2/4 with actual length 2; exactly 3 events, the notes
  `m1n` 0, `m1n-rend2` 4, `m3n` 8 (no rest, nothing at `m2sp`); store metadata
  `omitted_measures` empty; the printed table `m1`, `m2`, `m3` at 0, 2, 4, each 2 long, with
  default flow MC 1 2 1 2 3. At 120 per minute the physical timeline is 5 s long and `m3n` starts
  at 4 s. With `expandNever` the same file reads as printed: length 6, `MeasureMap` `m1`, `m2`,
  `m3` at 0, 2, 4, each 2, events `m1n` 0 and `m3n` 4, the same printed table.
- **`space_tempo.mei`**: `m1` (`m1n`, `t1` 60), `m2` (`<mSpace>` only), `m3` (`m3n`, `t3`
  120). `m2` is played at 60, the tempo before it: 2 quarters last 2 s, and `t3` applies from
  `m3` on. Expected: length 6 quarters, `MeasureMap` at 0, 2, 4 each 2; `m3n` and `t3` at 4
  quarters. In seconds `m1n` and `t1` 0, `m3n` and `t3` 4 (not 3, which the next measure's tempo
  would give), physical length 5; the C-Map maps 2 quarters to 2 s and 4 to 4 s.
- **`space_tempo_inside.mei`**: as `space_tempo.mei`, with `t2` 30 in `m2`. A tempo written in the
  silent measure is its tempo: 2 quarters at 30 per minute last 4 s. Expected: `t2` at 2 quarters
  and 2 s, `m3n` and `t3` at 4 quarters and 6 s, physical length 7.
- **`space_first_tempo.mei`**: the score's initial tempo `midi.bpm="60"` on the `<scoreDef>`,
  `m1` (`<mSpace>` only), `m2` (`m2n`, `t2` 120). The first measure is played at the initial
  tempo: `m2n` and `t2` at 2 quarters and 2 s, physical length 3.

All seconds here are whole milliseconds, so no value depends on Verovio's rounding.

**`startid.mei`** (2/4): m1 `a1` C4 quarter, chord `ch1` (`ch1a` E4, `ch1b` G4, quarter) with
`<tempo xml:id="tc" startid="#ch1">Allegro</tempo>`; m2 a triplet `tu` (`num=3 numbase=2`: `u1`,
`u2`, `u3`, 8ths) and `a2` F4 quarter, with `<tempo xml:id="tn" startid="#u2">Meno mosso</tempo>`.
A triplet 8th is 1/2 × 2/3 = 1/3 quarter, so `u1` 2–7/3, `u2` 7/3–8/3, `u3` 8/3–3. `u2`'s start
cell holds numerator 7 and denominator 3, and its `mc_onset` 1/3: no binary fraction equals a
third, so only an exact reading of `qfrac` stores these cells. A tempo indication naming a chord
sits at the chord's first note (`tc` at 1, where `ch1a` starts); one naming a note sits at that
note (`tn` at 7/3, `mc_onset` 1/3). `ch1a` and `ch1b` have `chord_id` `ch1`.

**Duplicate ids.** Two `<dynam xml:id="dd">` in `repeat.mei` load (listed under
`duplicate_ids`); two notes sharing `xml:id="m1n"` raise, naming `m1n`.

### Provisioned specimens

- **Nested movements** (`parangonar/Beethoven_Eroica_op35-cpjku/score.mei`): `<mdiv
  xml:id="Eroica-Variationen">`, which has no `@label`, holds `<mdiv xml:id="Var_14" n="18"
  label="Var. XIV.">`. The outer `<mdiv>` makes no child; the inner one is the root's one child
  `score:clt_…`, named `Var. XIV.`, meta `{"count": 2, "xml_id": "Var_14", "n": "18", "label":
  "Var. XIV.", "element": "mdiv"}`, spanning [0, 129/2) like the root. The 297 notes, 36 rests
  and 2 tempo indications live in that child, none in the root. The `MeasureMap` holds 33
  measures. No provisioned file has two sibling movements; `two_movements.mei` covers that case.
- **Repeat facts** (`score/flow_control/out_of_the_flow_experience-flow_only.mei`, read with
  `expandNever`): the measure rows carry the same facts as the hand-checked
  `flow_only/out_of_the_flow_experience-flow_only-canonical.measures.tsv` (15 measures;
  `start_repeat` at MCs 4, 9, 10; `end_repeat` at 3, 5, 8, 10, 11, 14; voltas (5, 1), (6, 2),
  (7, 3), (14, 1), (15, 2)). Known issue: Verovio 6.4.1 crashes the process in
  `renderToTimemap` when it expands this file's repeats, so no test loads it expanded.
- **Repeat marks** (same file). Each `<repeatMark>` is read into the navigation columns, with
  the meaning they have for every score loader: `markers` names the segno, coda and Fine marks
  of a measure (joined by ` & `, a second segno or coda of the score numbered, `coda2`);
  `jump_bwd` is `segno` for `func="dalSegno"`, `start` for `func="daCapo"`; "al Coda" in the
  text plays from the jump's target to the first coda mark there (the "To Coda" sign) and
  continues at the first coda mark after the jump; any other jump plays until the Fine where the
  score has one, which is what a Fine states. The file states a Fine in MC 7, a segno and a "To"
  coda in MC 9, `D.S. al Coda` in MC 12, a coda in MC 13 and `D.C. al Fine` in MC 15, so the
  columns `(markers, jump_bwd, jump_fwd, play_until)` are exactly: MC 7 `fine`; MC 9
  `segno & coda`; MC 12 `segno`, `coda2`, `coda`; MC 13 `coda2`; MC 15 `start`, `fine`. The
  MEI states no successors, so `next` is empty. The flow these signs play is the subject of
  the parsing matrix.
- **The Fine rule** (`couperin_concerts/c05n05_musete.mei`, `expandNever`). Segnos in MCs 6, 17
  and 32 (`segno`, `segno2`, `segno3`), a Fine in MC 16, a `daCapo` in MC 31 and a `dalSegno` in
  MC 58, both with the text "au renvoy" (no "al …"). Both jumps play until the Fine: MC 31
  `start`, `fine`; MC 58 `segno`, `fine` (the first segno).
- **Acceptance against music21** (`vienna_1x22/Chopin_op10_no3.musicxml`): `VerovioLoader` and
  `Music21Loader` must give the same multiset of `(onset, MIDI pitch)` over the non-grace notes,
  once Verovio's placement of principal notes is undone by its own rule: a non-grace note that
  starts where a grace note of the same staff and layer ends is a principal; after an accented
  group its notated onset is the onset of the group's first grace note, after an unaccented one
  its own onset. Grace notes are excepted on both sides (music21 states them without duration).
  The file has 4 grace notes and no arpeggio.
- **Hardening: Verovio's expansion against the played flow control** (slow). For each specimen
  the flow control written from the printed measure table (`store.measures`) is played by the
  engine (`default`), and the resulting
  MC sequence must equal Verovio's rendered measure order, read through the public surface: the
  expansion's order is written as the stated FlowMap of the printed timeline (the file loaded
  with `expandNever`), and each rendered measure's start, folded through that FlowMap, is a
  printed measure start. On the
  `repeat.mei` fixture they are equal (above). Every provisioned score differs, each a strict
  `xfail` with its cause:
  - `couperin_concerts/c05n05_musete.mei` and `couperin_concerts/c11n08_Rondeau.mei`:
    **Verovio**'s expansion does not follow D.S. and D.C. marks (it renders 116 and 120
    measures, the repeats only), while the measure table states them (a D.C. in MC 31 and a D.S.
    in MC 58; D.C.s in MCs 18 and 27).
  - `beethoven_woo71/WoO71.mei`: **Verovio** leaves out both endings numbered bar 19 (MCs 260,
    261) and does not repeat their passage: 495 rendered measures, where the printed table
    unfolds to 505. The load reads the two lengths from the rendering with `expandNever`.
  - `beethoven_op18-4iv_multimodal/ABC/n04op18-4_04.mei`: **Verovio** leaves out the endings at
    MCs 44–45, 93–94 and 102–103: 254 rendered measures, where the printed table unfolds to 291.
  - `beethoven_op18-4iv_multimodal/recordings/Beethoven_Op018No4-04.mei`: **the source** opens a
    first `<ending>` at MC 44 that closes only at the end of the score, with the second ending
    nested in it (Verovio logs `Adding 'ending' to a 'ending'`). The measure table therefore
    states volta 1 from MC 44 on, one bracket to the end of the score, which the played flow
    control and Verovio's rendering read differently.
  - Known issue, not loaded: Verovio 6.4.1 crashes the process (segmentation fault) in
    `renderToTimemap` when it expands `OpenScoreSQ/sq8913219.mei`; with `expandNever` it reads.
  - Not usable: the `*_flow.mei` skeletons have measures without content, which Verovio gives no
    timemap entry; the load raises naming them.
  - Known issue, not loaded: Verovio 6.4.1 crashes the process on the Rachmaninoff MEI
    (`rachmaninoff_concerto2/score/…Rachmaninoff.mei`), with `expandNever` too.
- **Omitted endings in provisioned scores** (slow, Verovio 6.4.1). WoO71 and `n04op18-4_04.mei` load with
  Verovio's default expansion: `omitted_measures` names exactly the measures at MCs 260, 261 and
  at MCs 44, 45, 93, 94, 102, 103, and the rendered `MeasureMap`s hold 495 and 254 measures.
- **Id check overhead.** Measured on the largest provisioned MEI (`wagner_walkure/…/
  Wagner_WWV086B-3.mei`, 8.8 MB, 76 623 ids, Verovio 6.4.1): `loadFile` 3.9 s and the timemap
  3.1 s; `getMEI` 0.09 s and its parse 0.21 s, which the loader needs anyway for membership; the
  uniqueness count itself 0.02 s. In that file 15 ids name more than one element (its MuseScore
  export repeats ids of `<dynam>`, `<dir>` and `<fermata>` elements); they are listed, not refused.

### Ids of a given root

`test_verovio_ids.py` writes one MEI with two named `<mdiv>`s (one 2/4 measure
each, `@label` `I` and `II`, so each is a child) and asks for the ids of the
root and its two movement children. Every timeline id the loader mints comes
from its one minter (`{role}:{prefix}_…`), the root first unless it is given,
then the movements in document order. Loaded with `seed=0`, the expected ids
are a fresh `IdMinter(0)`'s, computed in the test, so:

* `create_timeline()` gives the root the minter's 1st `clt` id and the
  movements its 2nd and 3rd, all led by `score:`;
* a given root id (`"score"`, or any other) draws nothing: the movements are
  the minter's 1st and 2nd, so a loader that drew a number for a named root
  is off by one;
* `create_physical_timeline(uid="rendered:x")` mints its C-Map's `cmap` id
  first, so the movements are the minter's 2nd and 3rd (`cpt`, led by
  `rendered:`): the same rule on the seconds tree;
* the same file loaded twice by fresh loaders without a seed gives the same
  ids, and a file differing in one byte gives other ids: the seed comes from
  the bytes read.

Each case uses a fresh loader, since a loader's minted ids count across its
calls.

### Encodings without music

An MEI file can hold a header (`<meiHead>`) that describes a work and no music: the six
header-only reference files of the CollabScore corpus end in `<music xml:id="g-3"/>`
(none of them is test data). Verovio 6.4.1 declines most such shapes, but its Python binding
writes the reason to standard error, so `getLog()` is empty and the refusal used to end after
its colon; a `<score>` holding only a `<scoreDef>` loads and then crashes the process in
`renderToTimemap`. What proves the refusal is useful and the reader still accepts music:

- **Every shape names its element.** One header-only MEI per shape is written into
  `tmp_path`: no `<music>`, `<music/>` empty, `<body/>` empty, `<mdiv/>` empty, a `<score>`
  with a `<scoreDef>` and no `<section>`, an empty `<section>`. Each raises `ValueError`
  whose whole message is pinned: the file holds an MEI header and no music, the named element
  (`it has no <music> element`, `its <music> holds no <body>`, `its <body> holds no <mdiv>`,
  `its <mdiv> holds no <score>`, `its <score> holds no <section>`, `its <section> holds no
  <measure> and no <staff>`), and that such an encoding describes a work but can give no
  timeline. A generic message, or one naming the wrong element, fails. The `<scoreDef>` case
  also proves the file is read before Verovio renders it: otherwise the worker crashes.
- **Without a header** (`<mei><music/></mei>`) the message says "holds no music", not "an MEI
  header and no music": the loader states only what the file holds.
- **A refusal Verovio gives without a reason** says so instead of ending after the colon: an
  XML file Verovio cannot identify (`<foo/>`) raises `Verovio could not load <path>: Verovio
  gave no reason (its messages, if any, are on standard error)`, through the real toolkit.
  The same wording ends an empty timemap's message; a toolkit stub whose log is empty and whose
  timemap is `[]` pins it, and one whose log holds a line pins that the line is passed on.
- **Music still loads.** The fixtures above hold measures and load unchanged; the check stops
  at the first `<measure>` or `<staff>` inside `<music>`, and a file that is not MEI XML
  (MusicXML, Humdrum) is left to Verovio, which the provisioned specimens exercise.

### Quarter tones

MEI states a quarter tone in `@accid` / `@accid.ges` (`data.ACCIDENTAL.WRITTEN.extended`): the
loader keeps the accidental it alters as the spelling and the quarter tone as the note's `cents`
(`TestQuarterTones`). A one-measure fixture of four quarter notes in octave 4: `q1` E
`accid="1qf"`, `q2` C `accid.ges="su"`, `q3` B `accid="3qf"`, `q4` F `accid="nd"`. Read as
`(name, specific_pitch, cents)`: `("E4", {4, 4}, -50.0)` (a quarter-tone flat: no accidental),
`("C♯4", {7, 4}, 50.0)` (a sharp raised by a quarter tone), `("B♭4", {-2, 4}, -50.0)` (three
quarter tones flat: one flat, counted towards zero), `("F4", {-1, 4}, -50.0)` (a natural lowered);
`cents` is a `float64` column, and the BASIC fixture, which states no quarter tone, has none
(above). Verovio's MIDI pitch rounds the quarter tones away (`q2` 60, `q3` 71) and is not
compared. An accidental outside the values the loader maps, the Arabic `bms` and the Persian
`koron`, raises `ValueError` naming the value and the note, the message compared whole up to
the list of supported values it ends with (`Note 'q1': unsupported accidental 'koron'.
Supported: [...]`).

### Editorial alternatives

An MEI file may hold alternatives of one passage: the `<lem>` and `<rdg>`s of an `<app>`, the
children of a `<choice>` or a `<subst>`. Verovio renders one of each and leaves the others out of
its timemap, while its MEI output still holds them all. A loader that reads every element of that
output as part of the score expects a time for elements Verovio never placed; 20 of the 252
encodings of the Anhalt chorale book's digital edition were refused so ("has no onset for", or
"the timemap's measures differ"). What proves that the loader reads the score Verovio renders,
whichever alternative it chooses:

- **The fixture** `apparatus.mei` (2/4, one staff) holds two `<app>`s. In `m1` (n 1) the first
  chooses within a layer: `lem1` holds `a1`, a C4 half note; `rdg1` holds `b1` D4 and `b2` E4,
  quarters. The second chooses whole measures: `lem2` holds `m2` (n 2, `m2n` F4 half); `rdg2`
  holds `m2r` (n 2, `m2rn` G4 and `m2ro` A4, quarters) and `m3r` (n 3, `m3rn` B4 half). `m4`
  (n 4, `m4n` C5 whole note) follows the `<app>`.
- **By default Verovio renders the `<lem>`s.** The measure map is `m1`, `m2`, `m4`, named `1`,
  `2`, `4`, at 0, 2 and 4 quarters, actual lengths 2, 2 and 4 (a half note fills a 2/4 measure,
  a whole note overfills it, and Verovio times the measure by its content); the timeline is 8
  long. The notes are `a1` 0–2, `m2n` 2–4, `m4n` 4–8, and no other. The store metadata lists
  the alternatives Verovio did not render under `"unselected_alternatives"`, in document order:
  `["rdg1", "rdg2"]`.
- **With `appXPathQuery: ["./rdg"]` Verovio renders the `<rdg>`s**, and the loader follows: the
  measure map is `m1`, `m2r`, `m3r`, `m4` (names `1`, `2`, `3`, `4`) at 0, 2, 4 and 6, lengths
  2, 2, 2 and 4, the timeline 10 long; the notes are `b1` 0–1, `b2` 1–2, `m2rn` 2–3, `m2ro` 3–4,
  `m3rn` 4–6, `m4n` 6–10; the unselected alternatives are `["lem1", "lem2"]`. The same file read
  with two choices gives the two scores the choices make, so the loader neither keeps a fixed
  child nor drops a fixed one: it reads what the timemap places.
- **A file without alternatives** lists none: `basic.mei` has `"unselected_alternatives": []`.

An alternative is left out when it holds a measure, note, rest or measure rest and Verovio places
none of them; one holding none of these (a direction, a slur) is read as it stands. A second
fixture proves that this holds for `<choice>` as for `<app>`, and that an alternative of the
second kind is neither listed nor refused:

- **The fixture** `choice.mei` (2/4, one staff). In `m1` (n 1) a `<choice>` chooses within a
  layer: `sic1` holds `s1`, a C4 half note; `corr1` holds `c1` D4 and `c2` E4, quarters. `m2`
  (n 2) holds `m2n`, an F4 half note, and an `<app>` (`app3`) whose `<lem>` (`lem3`) is empty and
  whose `<rdg>` (`rdg3`) holds only a `<dir>` (`dir1`, "dolce").
- **By default Verovio renders the first child of a `<choice>`**: the measure map is `m1`, `m2`
  at 0 and 2, lengths 2 and 2, the timeline 4 long; the notes are `s1` 0–2 and `m2n` 2–4; the
  unselected alternatives are `["corr1"]`.
- **With `choiceXPathQuery: ["./corr"]`** the measure map and length are the same; the notes are
  `c1` 0–1, `c2` 1–2 and `m2n` 2–4; the unselected alternatives are `["sic1"]`.
- **In both, `rdg3` is not listed** (the timemap cannot tell whether Verovio rendered a
  direction), the load does not refuse it, and no row comes from it: the loader reads no
  `<dir>`, so the events are the notes alone.

Before the loader followed the rendering, `apparatus.mei` raised in both cases.

### Guards

Without `verovio` the lazy export raises `ImportError` naming `timetoalign[verovio]`. A toolkit
older than 4.4 (no exact timemap positions) raises `ImportError` naming the version. A float
`qstamp` that is not the nearest double to the exact position makes the cross-check raise.
`create_timeline()` and `create_physical_timeline()` before `load()` raise `ValueError`.

## AudiverisLoader

`AudiverisLoader` reads an Audiveris book (`.omr`, a ZIP of `book.xml` and one
`sheet#N/sheet#N.xml` per scanned page). Two sources:

- **The specimen** (`ensure_data("audiveris")`): `IMSLP226462.omr`, Audiveris 5.11.0 on an
  IMSLP scan of Chaminade's Sérénade op. 29, eight sheets of which 3–7 are recognised, and
  `IMSLP226462.xml`, the MusicXML file Audiveris exported from the same book.
- **Small books** written by the tests into `tmp_path`, each holding exactly the inters a rule
  needs, so that every rule of the spelling and of the time layout is met in isolation.

### What proves the reading right

1. **The measures are the stacks, laid out by their nominal lengths.** The book has 111 stacks:
   sheets 3–7 hold 4, 5, 5, 5, 5 systems and 20, 20, 22, 22, 27 stacks (counted in the sheet
   files by hand). `mc` runs 1…111, `mn` is Audiveris's measure id: page-based stack id plus the
   `delta-measure-id` of the pages before (sheet 4's first stack is `"21"`, sheet 7's last
   `"111"`), the numbers its MusicXML export prints. Every measure is 3/4 (`time-pair` 3/4 on sheet
   3), so measure `mc` starts at `3 (mc − 1)` quarters and lasts 3, `nominal_length` and
   `actual_length` both 3.0: a reading that took Audiveris's recognised `duration` would shift
   every measure after mc 4 (`duration` 1 whole note). The recognised lengths stay in
   `recognized_length` (stack `duration` × 4): 21 stacks differ from 3 quarters, listed in the
   test by `mc` with their exact length (mc 4: 4, mc 17: 10/3, mc 39: 13/6, …, mc 111: 1), found by
   reading every stack's `duration` attribute. The timeline built from the store is 333 quarters
   long and locked.
2. **Onsets are the slots' time offsets, kept as stated.** A note's `mc_onset` is the
   `time-offset` (whole notes) of the slot where its chord's voice says `BEGIN`, × 4. In mc 5 the
   treble F♯4 is at slot 1 (offset 0) and A4 at slot 3 (1/4): quarterbeats 12 and 13; in mc 6 G4,
   A4, B4 at 0, 1/8, 1/4: 15, 31/2, 16 (read from stacks 5 and 6 of sheet 3, system 1). An onset at
   or beyond the nominal length is not moved: mc 4 (recognised as 4 quarters) has F♯3 at
   `mc_onset` 3 and A3 at 7/2, quarterbeats 12 and 25/2, past the measure's end at 12. Notes have
   no duration (`temporal_type` `instant`): Audiveris persists none (`CONTINUE` entries only
   bound it).
3. **One row per placed notehead.** The book has 1203 heads; 10 belong to head chords that start
   in no voice of their measure (sheet 6, system 1, stack 2: chords 7187, 7255, 7264, 7268; sheet
   7, system 5, stack 23: 10374, 10375, 10436, 10442, 10446, 10450), which Audiveris gives no
   onset and does not export. The store holds 1193 notes; the ten chords are named in the
   metadata (`unplaced_chords`) and in one warning.
4. **The book's own export agrees, measure by measure.** `IMSLP226462.xml` read with
   `PartituraLoader` gives, for every one of the 111 measures, the same multiset of
   (`mc_onset`, MIDI pitch) as the store, 1193 notes on both sides. This is the oracle for
   pitches and onsets; it is independent of the loader's spelling code (Audiveris spelled the
   export itself). There is no known difference: the one met while building the loader (mc 69,
   three G4 against G♯4) came from a head holding two candidate accidentals, a sharp (grade
   0.857) and a natural (0.324); Audiveris takes the first `alter-head` relation in the file, and
   so does the loader. `quarterbeats` are deliberately not compared: the export lays measures out
   by their recognised lengths.
5. **Raw properties are the book's.** The A4 of mc 5 is head 2131 of sheet 3, system 1:
   `locator` `sheet=3, system=1, head=2131`, `shape` `NOTEHEAD_VOID`, `grade` 0.614, `bounds`
   `BoundingBox` x 2642, y 831, width 27, height 24 in pixels, `voice` 1, `staff` 1, `chord_id`
   `6938` (copied from the sheet file). A measure row keeps `sheet`, `system`, `left`, `right`:
   mc 4 is stack 4 of sheet 3's system 1, x 2133 to 2504, its `locator` `sheet=3, system=1,
   stack=4`: a measure's last step is named `stack`, a note's `head`, so the two numberings never
   give a measure and a note one locator. The stack's own `expected`, `excess`
   and `special` stay as `expected_length` (3 quarters on all 111 stacks), `excess_length` (15
   stacks state an `excess`: mc 4 `1/4` whole note → 1 quarter, mc 17 `1/12` → 1/3, …; the others
   null) and `special` (null throughout: no stack of the specimen states one), counted with
   `grep` over the `<stack>` elements of the sheet files. The metadata names the unrecognised
   sheets `[1, 2, 8]` (`invalid="true"` in `book.xml`), and loading logs one warning naming them.
6. **Ties are read into `tied`.** The sheet files hold 27 slurs marked `tie="true"`. A head at
   the left end of one is a start (1), at the right end an end (-1), at both a middle (0): 25,
   25 and 2 heads, the rest null. Sheet 3 holds one tie, slur 7011 from head 3263 (D2, mc 17)
   to head 3221 (D2, mc 18).

### The rules, each in a small book

The spelling follows Audiveris (`AbstractNoteInter.getStep`/`getOctave`,
`HeadInter.getAlteration`, `ClefInter`, `KeyInter.getAlterFor` in its sources). A system of two
staves (treble with a 2-sharp key and a 3/4 time signature, bass without key) and two stacks,
then a second system without clefs or keys:

- **Clef and position.** Position 0 under the G clef is B4, −4 F5, 7 B3; under the F clef
  (`pitch` −2) position 0 is D3.
- **Key.** F5 under two sharps is F♯5; B is not altered by them.
- **Accidentals carry within the measure, per staff, step and octave.** B4 with a flat is B♭4;
  a later B4 of the measure without accidental is B♭4; B3 in the same measure is B3; B4 in the
  next measure is B4 again.
- **The first accidental wins.** A head named by two `alter-head` relations (flat first, sharp
  second) is flat.
- **A tie carries the alteration into the next measure**, and only to the tied head: the B4 a tie
  from the flat B4 ends at is B♭4, a later B4 of that measure is B4.
- **Neither clef nor key crosses a system.** In the second system, position 0 is B4 on both
  staves (Audiveris's default treble clef, no key): the bass clef of the first system is not
  carried.
- **Time.** The first stack states `duration` 1 (whole note): its `recognized_length` is 4, its
  nominal length 3, and a slot at time offset 3/4 gives `mc_onset` 3, kept. A book without any
  time signature takes the nominal length from the stack's `expected`; a stack with neither is
  refused naming sheet, system and stack.
- **An unplaced chord** (a head chord in no voice) gives no row and one warning naming it.
- **`tied`.** In the base book the flat B4 the tie starts at is 1, the B4 it ends at -1, every
  other head null. A variant continues that tie into the second system: a slur from the tied
  B4 (now 0, an end and a start) with no right head, and in the second system a slur whose
  `left-extension` names it, ending at the treble head at position 0. That head is -1 and
  reads B♭4 (MIDI 70), not the B4 the second system gives it untied: the alteration crosses
  the system along the tie, by the slur's extension.
- **A clef in mid-measure.** A variant adds a G clef on the bass staff of the first measure at
  centre x 310 and two bass heads at position 0: one with centre x 310 (at the clef: B4), and
  chord 37 placed in voice 5 of the second measure (B4: the last clef of the staff in the
  preceding measure, not its first). The bass head at centre x 210, left of the clef, stays
  D3.
- **The octave F clefs ignore their own `pitch`.** A variant gives the second system an
  `F_CLEF_8VA` on its upper staff and an `F_CLEF_8VB` on its lower one, both with `pitch` 0.
  Audiveris spells their heads by a fixed F line at position -2 (`ClefInter.octaveOf`:
  `(22 − p) / 7 ± 1`; `noteStepOf`: `(73 − p) % 7` on steps from A), so position 0 is D4 (MIDI
  62) and D2 (38); a plain `F_CLEF` at `pitch` 0 would give F3.
- **Raw stack columns.** A variant states `excess="1/4"` and `special="PICKUP"` on the first
  stack: `excess_length` 1, `special` `PICKUP`; the second stack, stating neither, has nulls.
  `expected_length` is 3 on every stack (`expected="3/4"`).
- **Measure ids across pages.** A book of two sheets of the same content: with
  `delta-measure-id="3"` on the first, the second sheet's measures are `mn` 4, 5, 6; without
  it, 1, 2, 3, as Audiveris counts a page with no delta (`Score.getMeasureIdOffset` adds
  nothing for it).

**Refusals**, each message asserted whole: a file that is no ZIP archive; a book whose recognised
sheet has no `sheet#N.xml`; a head chord containing an inter that is no head; a voice naming a
slot its stack does not hold; a part with fewer measures than its system has stacks; a second
source (one loader reads one book).

## Running the tests

From the repository root:

```bash
python -m pytest --runslow tests/loader/score
```
