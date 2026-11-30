# Loader tests

This directory tests the loader package end-to-end, covering all formats
(``tabular/``, ``score/``, ``midi/``, ``graphical/``, ``format/``, and
``physical/``), the ``EventStore`` and ``EventData`` machinery,
and the shared loader infrastructure (base classes, matchfiles, schemas,
bundles, error handling).

## Ingestion contract

Loader fixtures return field-oriented arrays so the tests exercise the public
vectorized loader contract directly. Row dictionaries remain covered by the
storage constructor tests, but are intentionally not accepted by
`Loader.load()`.

## IDs a loader mints (`test_loader_ids.py`)

Every ID a loader mints (events, timelines, C-Maps, groups, MatchClaims)
comes from its `IdMinter`, and every `load` call (every door into the parse:
`load`, `load_string`, `load_element`, `load_dict`, a directory loader's
`load`, a `GraphicalLoader` addition) seeds a new one. The first call after
the loader is made or cleared is seeded with the constructor's `seed=` when
given (`from_file(..., seed=)` reaches it), else with `seed_from` of the
loader's class name, its configuration (the constructor arguments that shape
the events, enum members by name) and the SHA-256 digests of the call's
sources, in order; every later call with `seed_from` of the previous call's
seed and its own sources' digests. An ID the source states is kept. What
proves it, on a CSV without an `id` column (`CsvLoader`, two `Event` rows
and one `Note` row), on a DCML notes table (`Ms3Loader`) and on one loader
per seed kind:

1. *`seed=` gives the minter's IDs in build order.* With `seed=7` the CSV's
   events are the first three IDs a fresh `IdMinter(7)` mints, one batch per
   event type in order of first row (`event_…`, `event_…`, then `note_…`),
   and the timeline `create_timeline()` returns takes the fourth (`cpt_…`).
   The expected values are computed by the minter in the test, never typed.
2. *A fresh loader reloading an unchanged source mints the same IDs*, events
   and timeline alike, without a seed; so does a loader after `clear()`.
3. *Another source mints other IDs*: the CSV with one byte changed (a start
   `0.5` for `0.25`) gives other event IDs.
4. *Stated IDs are kept*: the same CSV with an `id` column keeps `a`, `b`,
   `c`, and mints only the timeline.
5. *Every call seeds anew, so later sources count*: with `seed=7`,
   `load(first, second)` mints the first six IDs of `IdMinter(7)`, each
   source one batch per event type; `load(first); load(second)` mints the
   first source's from `IdMinter(7)` and the second's from
   `IdMinter(seed_from(7, <digest of second>))`. Two loaders loading the
   same first source and different second sources therefore mint different
   IDs for the second, while their first sources' IDs agree. The Ms3 notes
   of `seed=0` are the first IDs of `IdMinter(0)` (`note_…` in row order).
6. *The seed is the bytes', not the path's*: the same CSV copied under
   another name mints the same IDs.
7. *The configuration counts*: `ScoreMidiLoader(parser="mido")` and
   `parser="partitura"` on one MIDI file, and `CsvLoader` with two units,
   mint disjoint event IDs, so their timelines can join one bundle.
8. *One reload-equality check per seed kind*: two fresh loaders give equal
   IDs, and a changed input other IDs, for an IEEE 1599 document as a
   string (`load_string`; a comment added changes it) and as an element
   (`load_element`), a TiLiA export as a dict (`load_dict`; another title
   changes it), a folder (MPM's three files copied, the recordings linked;
   the `.mpm` one byte longer gives other IDs), and
   `from_parquet` (a parquet file read back twice mints equal timeline IDs;
   with `seed=` the timeline is `IdMinter(seed)`'s first `cpt_…`).
9. *Maps and graphical timelines come from the loader's minter*:
   `create_cmap` with `seed=7` after the events takes the minter's next ID
   (`cmap_…`); a `GraphicalLoader` given one image and one segment mints
   equal timeline IDs in two fresh loaders and another ID for a segment of
   equal length at another height (the seed holds the path's geometry).
10. *Score stores fill missing IDs after the table is built*: the four
    category tables (`NoteEventData`, `MeasureData`, `ControlEventData`,
    `AnnotationEventData`) keep a stated `id`, mint the others from the
    given minter, and, without one, from the content of every column but
    `id`: two note tables of equal length and event types but different
    pitches mint different IDs in a fresh run.
11. *Everything a loader builds takes its ID from the loader's minter,
    whatever ran before in the process.* Every `load`, `load_*` and
    `create_*` method draws the IDs of what it builds without one of its
    own (groups, bundles, C-Maps, measure maps, flow control, FlowMaps)
    from the loader's minter, never from the minters the process keeps for
    objects built in code, which count on from one build to the next. Two
    fresh loaders loading one unchanged source one after the other in one
    test (the first load advances every such process minter the second
    would draw from) give equal IDs for everything: for the MPM project
    (Curzon) the bundle's whole manifest (timelines, groups, C-Maps), the
    IDs of every timeline's events and of every MatchClaim; for the
    Musette's ms3 measures table the timeline's whole manifest (measure
    map, flow control, C-Maps and the FlowMap `create_stated_flow_map`
    writes) and its events' IDs. Each comparison also holds a minted ID
    of each kind named, so the equality is not one of empty lists.
12. *Two scores do not share flow-control IDs.* Flow control is minted from
    the loader's minter, which is seeded from the bytes read; a minter that
    is not (a default one, or a process minter fresh at the first load) gives
    the same jump and jump-target IDs to every score's first load. Two fresh
    `Ms3Loader`s on two different measures tables, both stating jumps (the
    Musette and the Op. 18 No. 4 finale with its repeats and endings), each
    run first in a fresh set of process minters, give disjoint flow-control
    IDs, so the two timelines can join one manifest.

## Parses and locators (`test_parses.py`)

What a loader read is recorded where the event lives: every event a loader
reads from a file names that file's parse (`parse_id`) and its
place in the file (`locator`), and a timeline the loader creates holds both
in its registry rows and the parse itself in its registry. A locator is a
list of named steps, from the outermost to the innermost, each a `{name,
value}` pair of strings; this README writes one as its steps `name=value`
joined by `, ` (`track=1, message=2` is `[{name: track, value: "1"},
{name: message, value: "2"}]`), and the tests compare the lists
themselves, step for step. What would prove it, on a small MIDI file the test writes with mido into `tmp_path`
(every value read off the file with mido by the test, never by the loader):

* **One parse per file read.** `PerformanceMidiLoader` over one file
  records one parse: source the path as given, the SHA-256 digest of
  the bytes (computed by the test with `hashlib`), parser
  `PerformanceMidiLoader`, version `timetoalign <version>; mido
  <version>` (the installed ones), parameters its configuration as the ID
  seed reads it (`unit` `ticks`, `number_type` `int`, `interval_policy`
  `warn`, `parse_durations`, `on0_means_off`, `include_controls`,
  `include_program_changes` all `true`), minter `splitmix64-base36-1`,
  length 13, no seed; with `seed=7` the seed `"7"`. Two files in one call
  give two parses in order, each file's events naming its own. The
  same file loaded twice (two calls) has one parse.
* **The locator is the message.** Each event's locator is `track=<i>,
  message=<j>` of the message it was read from (the note-on of a note),
  counted by the test over `mido.MidiFile(path).tracks`; locators are
  unique within the file.
* **The rows reach the timeline.** `create_timeline()`'s registry rows of
  the notes carry the same locators and the parse ID, and the
  timeline's registry lists the parse (equal to the loader's); the
  events of the timeline hold neither column (they are registry columns).
* **The table carries its parses, whoever makes the timeline.** The
  events a loader holds (`loader.events`) carry its parses
  (`EventData.parses`, equal to `loader.parses`), so a timeline
  made from them by the timeline factory, not by a loader door
  (`create_timeline_from_event_data(loader.events)`), lists the parse
  in its registry and its rows name it. A loader's events saved with
  `to_parquet` and read back with `from_parquet` keep the parse (the
  read-back loader lists the one parse, equal to the original, and
  its timeline's registry lists it): no row names a parse its
  timeline does not hold.
* **Rows added through `add_events` bring their parses.** A
  `MatchfileLoader` over `Chopin_op10_no3_p01.match` (vienna_1x22), whose
  loaders add their rows as event dictionaries: the parse of the
  file is the only one of every timeline of its bundle, and every row of
  those timelines names it (the timelines' registries list exactly the
  loader's parse).
* **A CSV's locator is its data row.** `CsvLoader` over a three-row CSV in
  `tmp_path` gives `row=0`, `row=1`, `row=2`, the parser `CsvLoader`, the
  version naming pandas.
* **One form of a locator: the steps, then the source's own key.** Every
  loader writes the steps of the event's structural place (unique in one
  parse) and, where the source states a key of its own for the event, one
  more step holding it, verbatim and last, named `key` unless the loader
  names it otherwise (`xml:id`). One function writes it for every loader
  (`locate`, row for row `locators` and `row_locators`), and the forms
  agree: `locate(("row", 3))` is `row=3`, `locate(("row", 3), key="n12")`
  `row=3, key=n12`, `locate(("track", 1), ("message", 4))`
  `track=1, message=4`, a key holding a `:` or a space is kept whole as one
  value (`locate(("p", 1), key="a key:b")` is `p=1, key=a key:b`), a key
  step named otherwise takes that name (`locate(("note", 1), key="n1",
  key_name="xml:id")` is `note=1, xml:id=n1`), an empty key or `None` or
  NaN states none, an integer key is written in its digits (`12` →
  `key=12`); `locators([("row", [0, 1, 2])], ["x", None, ""])` is
  `row=0, key=x`, `row=1`, `row=2`, and `locators([("track", [1, 1]),
  ("message", [3, 5])], [12, None])` `track=1, message=3, key=12`,
  `track=1, message=5`, its type the registry's
  `list<struct<name: string, value: string>>`. A key that repeats leaves
  the locators unique, because the steps before it differ.
* **One text for a value, whichever way it is given.** A float that is a
  whole number is written as that integer and a boolean as `true` or
  `false`, by `locate` and by `locators` alike, as an array or as a
  sequence: `locate(("p", 1), key=7.0)` is `p=1, key=7`, `locate(("p",
  True))` `p=true`, `locate(("p", 1), key=False)` `p=1, key=false`;
  `locators([("row", [0, 1, 2])], keys)` gives `row=0, key=7`, `row=1,
  key=2.5`, `row=2` for `keys` the array `[7.0, 2.5, NaN]` and for the
  list `[7.0, 2.5, float("nan")]`, and `row=0, key=true`, `row=1,
  key=false` for the array and the list `[True, False]`. A list of keys
  of another length than the steps is refused like an array (`a locator
  step holds 1 values for 3 events`), and so is a step's list. A locator
  given as text to a loader's stamping (`Loader._stamps`,
  `Loader._stamp_rows`) is refused with the registry's words (`a locator
  is a list of steps, each a {name, value} struct of strings (...), not
  str`), and a list of locators of another length than the rows (`1
  locators are given for 2 rows`).
* **A CSV row states its key in its `id` column.** `CsvLoader` (whose
  `id_column` is `id`) over `id,start,end` rows `n1`, `n7`, `n2` gives
  `row=0, key=n1`, `row=1, key=n7`, `row=2, key=n2`: the data row leads, in
  file order, whatever the keys.
* **Each loader's locator, written out by hand from the file the test
  writes into `tmp_path`:**
  * `PartituraLoader` and `Music21Loader` over a MusicXML of one part, two
    measures numbered `1` and `2a` (the MusicXML `number` attribute), the
    first note stating `id="n1"`, the second none: Partitura's measures
    `part=0, element=<k>, key=1` and `…, key=2a` (`k` Partitura's
    `iter_all()` index, read in the test from Partitura's own part),
    its first note `part=0, element=<k>, key=n1`, the second
    `part=0, element=<k>`; music21's measures `part=0, measure=0, key=1`
    and `part=0, measure=1, key=2a` (music21 reads `2a` as the number 2 and
    the suffix `a`, which the loader joins again into the file's `2a`), its
    notes `part=0, element=<k>`, `k` the note's index in music21's
    flattened part (read in the test from
    music21), without a key: music21 does not read a MusicXML note's `id`.
    The steps always lead, the stated ID never stands alone.
  * `MeasureMapLoader` over a compressed map of three rows, the first
    stating `"ID": "m1"`, the others none (counts 1 to 3): `measure=1,
    key=m1`, `measure=2`, `measure=3`; every row names the file's one
    parse.
  * `TiliaJsonLoader` over a v2 file keying its timeline `t7` and its
    components `c1`, `c2`: `member=timelines, member=t7, member=components,
    member=c1, key=c1` and `…, member=c2, key=c2`, the tokens of the JSON
    Pointers of the members in the file, each a step; over a v1 file
    listing one timeline with the components `{"id": "x"}` and `{}`:
    `member=timelines, index=0, member=components, index=0, key=x` and
    `member=timelines, index=0, member=components, index=1`.
* **Matchfile notes are located by their statement, and a repeated ID is
  minted.** A match file gives a score note and its performed note the same
  ID (`n1`), and every performance of a piece the same IDs. Over
  `Chopin_op10_no3_p01.match` (vienna_1x22), read by the test line by line:
  every score note's locator is `snote=<k>, key=<id>` (`k` its index among
  the file's `snote(` lines, from 0; the first `snote=0, key=n1`) and every
  performed note's `note=<k>, key=<id>` (`k` its index among the file's
  `note(` statements, from 0; the first `note=0, key=n0`), so the
  `(parse_id, locator)` pairs of the bundle are unique (454 + 451).
  A performed note keeps the ID it states unless a score note holds it:
  `n0`, held by no score note, is the first performed note's ID; the
  performed `n2`, which the score's `n2` holds, is a minted `midinote_…` ID
  (a performed note is a `MidiNote`),
  and its stated `n2` stays in its locator `note=1, key=n2`; no event ID
  repeats across the bundle's timelines. A second performance
  (`…_p02.match`) loaded after the first mints every performed note whose
  ID the first performance or the score holds (its `n0` among them). Every
  MatchClaim names the performed note by the ID its event holds (the
  claims of the matched `n2`: score `n2`, performance the minted ID). The
  performed ID is the file's as written: a file the test writes from
  `Chopin_op10_no3_p01.match` with the performed note `n0` renamed `p0`
  (in its `note(` and nowhere else) gives the first performed note the ID
  `p0` and the locator `note=0, key=p0`, although Partitura reads it as
  `np0`, and its MatchClaim names `p0`. The
  bundle written with `to_file(..., events=True)` to `tmp_path`, which
  issues one `UserWarning` naming the match file (a source outside the
  package's folder, written as its `file:` URI), reads back
  (`AlignmentBundle.from_file`) with the same event IDs and locators per
  timeline (the registry's `(id, locator)` pairs equal before and after).
* **`update` keeps what it finds and removes what is gone.** A MIDI file
  read into a timeline, then rewritten by the test (its last note's two
  messages removed, one note's velocity changed), then
  `PerformanceMidiLoader.from_registry(timeline.registry).update(...)`:
  every note found again by its locator keeps its ID and takes the new
  parse (the new digest), the changed velocity reaches the events, and
  the removed note's row is gone from the registry and its event from the
  timeline: the locators left are exactly those the test reads off the
  rewritten file, the registry one row shorter; the registry then lists
  the new parse alone, no row naming the first one any more. The update
  returns the timelines it updated (the notes' and the program
  change's), the notes' with the ID of the note removed, the one at
  `track=1, message=5` before, the other with none. A note added in the file is added with a new ID.
  Updating from an unchanged file changes no ID and removes nothing
  (each timeline updated mapped to `[]`).
* **A timeline the new run gives no rows loses its rows of the source.**
  `PerformanceMidiLoader` over a file of a program change and three notes
  builds the notes on one timeline and the program change on another;
  with the notes removed from the file, the update returns both
  timelines, the program change's with nothing removed and the notes'
  with its three note IDs, in that order; the registry holds the program
  change's row alone, under its ID, and `registry.parses` lists the new
  parse alone.
* **Rows the source gives no place are read again.**
  `ScoreMidiLoader(assign_note_ids=False)` gives its notes no locator. A
  file of three notes read so, then rewritten with the second note's
  pitch changed (64 to 65): the update removes the three rows of the first
  run (the IDs returned) and adds the rows of the new run under the IDs
  they are minted at every load, the IDs and pitches a fresh load of the
  rewritten file gives (60, 65, 67); `registry.parses` lists the new parse
  alone. From an unchanged file the IDs are minted as before, so
  nothing is removed (`{<timeline>: []}`) and the rows are equal.
* **`update` updates every timeline of a bundle, or nothing.** The
  `MatchfileLoader` bundle of `Chopin_op10_no3_p01.match` (vienna_1x22),
  updated through its own registry from the unchanged file, updates its
  two timelines, score then performance (the timelines returned are the
  bundle's `timeline_ids`, each with nothing removed), and its registry
  rows are equal before and after; every performed note is a `MidiNote`. A MIDI file's timeline updated by a loader of another MIDI file
  (whose rows no locator of the registry names and whose timelines'
  IDs it does not hold) is refused with "match no timeline of the
  registry", naming the other file, and its registry rows are equal
  before and after: the targets are chosen before anything is updated.
* **`from_registry` takes the recorded parameters.** A loader set up from
  a registry of `PerformanceMidiLoader(include_controls=False)` runs with
  `include_controls=False` (its configuration equals the recorded
  parameters); asking it for `include_controls=True` is refused naming
  the parameter; a registry whose parses are another class's and no
  source given is refused; a loader with nothing to read again refuses
  `update`.
* **The messages given while a file is read are its parse's log.** The
  capture lives in `Loader.load`, so a loader the test defines (an
  `EventLoader` whose `_load_source` logs `INFO` `"read <name>"` and
  `DEBUG` `"detail"` on `timetoalign.loader.test`, then records
  `"odd <name>"` through `note_for_source` beside its own
  `warnings.warn(UserWarning("odd <name>"))`, then issues a warning
  without the helper (`DeprecationWarning("foreign")`, standing for a
  warning of another package), then logs `WARNING` `"late"`, and returns
  one Note stamped with the file's parse) proves it for every loader.
  What would break it, and the check that catches it:
  * *Levels changed by the capture.* At the default level (`caplog` at
    `WARNING`) the log of `a.txt` is exactly
    `"UserWarning: odd a.txt\nWARNING: late"`: no `INFO`, since the
    logger gives none, no `DEBUG`, no `foreign`; with `timetoalign` at
    `INFO` it is `"INFO: read a.txt\nUserWarning: odd a.txt\nWARNING:
    late"` and `caplog` holds `read a.txt` and `late` exactly as before.
    The logger's level, handlers and propagation equal what they were
    before, after a reading and after one that raises.
  * *Warnings intercepted.* Both warnings are shown, once each, from this
    test file (`pytest.warns`). Under `simplefilter("error")` the read
    raises `UserWarning("odd a.txt")` where it was issued, exactly as
    without the capture, and the loader accepts no source. Under
    `simplefilter("ignore")` nothing is shown, yet the log still holds
    `UserWarning: odd a.txt` (the helper records the library's message
    about the source whatever the filters) and not `foreign`. The list
    of filters is the same object, its entries equal, before and after a
    read; a filter the reading adds (`filterwarnings("ignore",
    message="added while reading")`) is still there afterwards.
  * *Nested spans confused.* Two spans opened one in the other, both
    empty when the inner opens: the inner's message is in both, a message
    after the inner closes only in the outer, and both close without
    error (a removal by value took the outer's list).
  * *The user's output lost.* The span's handler on `timetoalign` counts
    as a handler for Python, which then skips its last resort. Run in a
    fresh interpreter with no logging configured (pytest's own handlers
    would hide it): a `WARNING` `"outside"` logged before any reading, a
    loader logging `INFO` `"read"` and `WARNING` `"late"` while it reads,
    then two nested spans in which `WARNING` `"inner"` is logged and
    `"noted"` goes through `log_for_source`. Standard error is exactly
    `"outside\nlate\ninner\nnoted\n"`, each once, as without the spans;
    the parse's log is `"WARNING: late"` and both spans hold
    `"WARNING: inner\nWARNING: noted"`. With a handler on the root logger,
    a span's `WARNING` `"handled"` reaches that handler and the span, and
    standard error stays as it was.
  * *A record marked for the user.* A message `log_for_source` gives
    (`INFO` `"noted"`, `timetoalign` at `INFO`) is in the span's log once,
    and the record the user's handler gets has the same attributes as a
    plain `INFO` record logged after it.
  * *A bad logging call aborting the read.* A reading logging
    `WARNING` `"bad %d"` with the argument `"x"`, then `"after"`, reads its
    file (one event) with the log `"WARNING: after"`: the bad call is
    reported as logging reports it (silenced in the test) and left out.
  * *Repeats flooding the log.* A reading logging `WARNING` `"again"`
    three times and `"once"` once has the log
    `"WARNING: again (3 times)\nWARNING: once"`: one line per distinct
    message, in the order first given.
  * A message spanning lines is one message: `"two\nlines"` gives
    `WARNING: two\n  lines`. Two files in one call each get their own
    log; a file giving no message has the log None; the same file read
    twice (two calls) keeps one parse whose log is the last reading's;
    the timeline the loader creates holds the parse with its log, though
    the parse was made (to stamp the rows) before the log was known. The
    parse's ID is the one of the same file read without messages. A
    reading that raises leaves the warnings shown and the error raised.
* **Every loader's own messages about a file reach that file's parse's
  log.** A loader that warns about a source it reads, or about a file it
  read while it creates a timeline from it, must leave the warning in the
  log of that file's parse, exact text, while the warning is still shown
  to the user as before. What would break it: a warning issued outside the
  file's reading (before it, as Ms3Loader's discovery did, or in
  `create_timeline`, as a score's floating measures and a beat table's
  metric map are) and reaching no log, or a timeline holding the parse as
  it was before the message. Each check reads the loader's `parses` and,
  where a timeline is created, the parse its registry holds, and checks
  that the warning was shown once with its text unchanged; a clean source
  has the log None.
  * *Music21Loader, a MusicXML file whose second 4/4 measure holds three
    quarters.* After `load` the log is None (nothing is said while
    reading); `create_timeline` warns the floating-measure doubt, and the
    log of the parse, the loader's and the timeline's alike, is exactly
    `"UserWarning: Floating measures that do not add up to their bars:\n    short: measure '2' (number 2) ends 3 quarters into a bar of 4, and measure '3' (number 3), which it leads to, does not complete the bar"`.
    The same file with a full second measure leaves the log None.
  * *Ms3Loader with `auto_discover`, a notes file `p.tsv` naming no
    facet.* The parse's log is exactly
    `"UserWarning: auto_discover found no companion facet file: its file name states no facet (expected '<piece>.<facet>.tsv' with a facet among ['notes', 'measures', 'chords', 'harmonies']). It is loaded alone."`
    (no path: the parse names the file), and the warning shown names the
    file as before. A notes file loaded without `auto_discover` has the
    log None.
  * *Ms3Loader with `auto_discover`, a notes file `notes/p.notes.tsv`
    with no companion.* The log names the six candidates looked for
    relative to the file's folder (`'p.measures.tsv'`,
    `'../measures/p.measures.tsv'`, and so for chords and harmonies), so
    the log's bytes do not depend on where the files lie; an absolute path
    in it would (the warning shown keeps naming every path in full, as
    `test_ms3_facets.py` checks). The warning shown is attributed to the line of the test
    calling `from_file` (filename and line), not to a frame inside the
    library: one frame too few or too many names a library line.
  * *RwcBeatLoader, a beat table whose labels skip beat 3.* After
    `create_timeline` the log is
    `"UserWarning: the beats hold no metric map: row 2 labels its beat 4 after beat 2: ..."`
    (the refusal's text in full), on the loader's parse and the
    timeline's; a table counting 1, 2, 3 has the log None.
  * *TiliaJsonLoader, a file whose beat timeline lists two beats where
    its measure holds three.* After `create_timeline("Beats")` the log is
    `"UserWarning: beat timeline 'Beats' holds no metric map: the measures of beat timeline 'Beats' hold 3 beats (beats_in_measure), but it lists 2"`.
  * *MpmLoader, a loader with a `load` of its own, on the Reger project of
    the `mpm_toolbox` corpus.* It reads its files clean: every parse it
    holds, and every parse its timelines hold, has the log None (and the
    parses exist: the `.mpm`, `.mpr` and `.msm` files').
  * *The loaders with a `load` of their own, given a message while they
    read.* Neither MpmLoader nor ParangonadaLoader says anything about the
    corpus files, so the clean case alone would pass with their reading
    blocks deleted. The test makes one step of the reading give a message
    (the loader's module logger at `WARNING`, from a step the reading of
    exactly one file runs) and checks where it lands, exact text:
    MpmLoader's step reading the performance's markup gives it, and the
    `.mpr` file's parse holds it while the `.msm` and `.mpm` files' hold
    None; ParangonadaLoader's score step gives one message and one
    performer's step another, and `part.csv`'s parse holds the first only,
    that performer's `ppart.csv`'s the second only, every other parse
    (the other `ppart.csv` files, the beat and dynamics feature files)
    None. The timelines the loader hands out hold the same logs. A message
    landing in the wrong file's log, or in none, fails.
  * *VerovioLoader with `expandNever`, an MEI file whose second measure
    holds a D.S. and no measure a segno.* The unexpanded reading builds
    its structure on a path of its own (no expansion to read the flow
    from), and the flow control's warning
    `"WARNING: The D.S. of MC 2 goes back to 'segno', which no measure carries; it is not written."`
    must reach the MEI file's parse, the loader's and the timeline's. It
    breaks where a score loader builds its structure outside the one
    method every score loader builds it in.
* **A file's log is one reading's, however often timelines are created
  from it.** The messages a loader gives about a file while it creates
  from it join the file's log as one creation gives them: the log may not
  depend on how many timelines were created, nor on the order timelines
  holding the parse are put together, nor on a creation that raised.
  Otherwise the bytes of a package depend on how the script that wrote it
  called the loader. Checked on Music21Loader's short-bar file (the
  floating-measure doubt, given once per creation):
  * two `create_timeline` calls leave the loader's log, and the log each
    timeline holds, exactly the one-call log (no `(2 times)`);
  * an `AlignmentBundle` given the two timelines as `[a, b]` and one given
    them as `[b, a]` have equal Parse tables (the registry's `parses`);
    where two timelines hold the same parse with different logs (one with
    the log, one without), both orders give the merged log;
  * a creation that raises inside the structure's block (the measure map
    made to raise after the message is given) leaves the log as it was
    before it (None after `load`), and a later creation gives the
    one-call log.
* **A reading that made no events keeps its parse, and a package holds
  it.** Every file a loader reads is a parse with its log, whether or not
  a row names it: a score's measures read for a timeline's structure
  alone make no event, yet their floating measures belong in the file's
  log and in the package written from the timeline. What would break it:
  the parse made only when a row is stamped with it (so a measures-only
  reading has none), the timeline holding only the parses its rows name,
  the writer writing only those, or a manifest read back and written again
  dropping the Parse row no event names. Checks, exact:
  * *Music21Loader, the short-bar file, `create_timeline(events=False)`.*
    The timeline holds no event; its `registry.parses` is exactly the
    loader's one parse (parser `Music21Loader`, source the path), log
    the short-bar text above.
  * *Ms3Loader, a measures-only file `p.measures.tsv`* (three 4/4
    measures, `act_dur` 1, 3/4, 1). After `load` the loader holds one
    parse, log None (made while the file was read, before any timeline);
    `create_timeline()` gives a timeline without events whose
    `registry.parses` is that parse with the log
    `"UserWarning: Floating measures that do not add up to their bars:\n    short: measure '2' (number 2) ends 3 quarters into a bar of 4, and measure '3' (number 3), which it leads to, does not complete the bar"`,
    equal to the loader's.
  * *The package.* A bundle `b` of that timeline and of the Music21
    short-bar file's timeline with its events (`create_timeline()`),
    written with `to_file(..., events=True)` beside the two files: `tables/parses.parquet` holds exactly two rows, sorted by ID,
    the Ms3Loader row with `source` `"p.measures.tsv"` and the log
    above, the Music21Loader row with `source` `"short.musicxml"` and
    the short-bar log; no event row names the Ms3Loader parse. Read back
    with `AlignmentBundle.from_file` and written again, the Parse table
    is byte for byte the file written first, and the registry holds the
    same rows. Written without events (`to_file()`, Projections and Boxes
    only), the measures timeline's package still holds its one Parse row
    (`source` `"p.measures.tsv"`, the log above): its structure is written
    either way. (Its row order is compared as a set: a Music21 score's
    tree, read back and written again, orders its Measure and
    TimeSignature rows differently, with or without a parse no row
    names.)
* **Every table a loader hands out carries the parse with its log.** A
  table made while a file is read names its parse by `parse_id` only, since
  the log is complete only when the reading ends; the loader gives it the
  parse where it hands it out (`events`, `get_events`, `store`, a timeline
  it creates, a package written from that timeline). What would break it is
  a table holding the parse as it was made, before its log: then the
  loader's `parses` hold the log and the table or the written Parse row do
  not. The checks compare against the loader's own parse, log included:
  * *`EventLoader`* (the talking loader above, `a.txt`): `events`,
    `get_events(False)` and `store["events"]` each carry exactly the
    loader's parse, log `"UserWarning: odd a.txt\nWARNING: late"`; a
    package written from the created timeline holds one Parse row whose
    `log` is that text.
  * *`NormalisedTablesLoader`* (a `JsonLoader` subclass logging `WARNING`
    `"late located.json"` before it reads the JSON file of the format
    tests, principal key `audio`): `store["audio"]` carries exactly the
    loader's parse, log `"WARNING: late located.json"`.
  * *`ScoreLoader`* (a `PartituraLoader` subclass logging `WARNING`
    `"late score.musicxml"` before it reads the two-measure score above):
    the store's notes and measures, `events` and the created timeline's
    registry carry exactly the loader's parse, log
    `"WARNING: late score.musicxml"`. Written with `to_parquet` and read
    back with `from_parquet`, the read loader's `parses`, its store's notes
    and its `events` carry that parse again, log included: writing the
    tables as held, which name the parse only, would lose it.
  * *`MatchfileLoader`*, which builds its timelines while it reads, so its
    timelines' families are given the parse before its log exists and must
    take the logged one where the loader hands them out. A real warning of
    the loader, no subclass: the Vienna file `Chopin_op10_no3_p01.match`
    and a copy of it, `shifted.match`, with one score note more before
    every other (`n9001`, a deletion at the first onset) and the last score
    note `n454` moved half a beat later (onsets `40.5000`, `41.5000`), both
    in the package's `sources/`. The copy adds `n9001` to the score
    timeline under its own parse, then is rejected at `n454`, its parse's
    log exactly `WARNING: File 'shifted.match': snote 'n454' has onset 41
    but timeline stores 81/2 — file rejected.` and `WARNING: File
    'shifted.match' rejected due to incompatible score coordinates.`, one
    line each; the Vienna file's parse has no log. The score timeline of
    `create_timelines()` holds exactly the loader's two parses, logs
    included (`None`, that text); the performance timeline the Vienna
    file's; the bundle of `create_bundle()` written as a package holds two
    Parse rows, the copy's with that text as its `log`, the Vienna file's
    with none.

## Single-source loaders

A loader that reads one source sets `_single_source` on its class, and one
check on `Loader` (called by `Loader.load`, by every `load` that overrides it,
and by every other door into the parse) refuses a further source with one
`ValueError` naming the loader and the source it holds. `test_loader.py` proves
the rule on a `DummyLoader` subclass, where nothing else could refuse:

* **Two in one call** are refused before either is parsed: the loader holds no
  source afterwards, so the refusal cannot be a parse failure of the second.
* **A second call** is refused naming the loader class and the held path, and
  the held source and its two events are untouched.
* **`clear()`** releases the loader: it then reads the other source, and holds
  only that one.
* **No source** is refused as well: a single-source loader requires its one
  source, so `load()` with none raises `<Loader> reads one source; got none.`
  and the loader holds nothing.
* **Unflagged loaders** are unaffected: the plain `DummyLoader` reads two
  sources in two calls, and an empty call loads nothing.

Each flagged loader (`VerovioLoader`, `ScoreWarpLoader`, `Ieee1599Loader`,
`MapsLoader`) has one test of its own showing the flag is set and the same
message reaches its users. `Ieee1599Loader`, whose `load` overrides the
template, also pins the empty call.

## Verovio version compatibility validation

`test_verovio_version.py` uses a self-contained MEI written under `tmp_path`,
without corpus fixtures. A proxy changes only the toolkit's reported version;
the real toolkit still loads the file and produces the timemap. Plain `6.4.1`,
hyphenated `6.4.1-fbe8f46`, bracketed `6.4.1[undefined]`, and the minimum
`4.4.0[undefined]` must all load the same two eighth notes at exact quarter
positions `0` and `1/2`, ending at `1`. The store must retain the full reported
version, including its suffix. Both plain and bracketed `4.3.1` must raise the
normal minimum-version `ImportError`, with the full reported version in its
message, rather than failing integer conversion.

## Optional dependencies

`test_optional_dependencies.py` proves that a loader whose package is missing is reported the same
way everywhere, naming the extra that installs it. The tests do not uninstall anything: they set
the dependency's entry in `sys.modules` to `None` (so importing it raises `ModuleNotFoundError`
naming it) and drop the cached loader module, both restored by `monkeypatch`.

* **Package exports.** For each optional loader of `timetoalign.loader.score` (Partitura,
  Music21, Verovio), `timetoalign.loader.midi` (`ScoreMidiLoader` needing `partitura`) and
  `timetoalign.loader.alignment` (`MatchfileLoader` needing `partitura`, `MpmLoader` needing
  `lxml`), asking the package for the loader raises `ImportError` with exactly
  `<Loader> needs <package>: pip install "timetoalign[<extra>]"`, and so does the statement
  `from timetoalign.loader.score import Music21Loader`.
* **Loading.** `Ms3Loader` imports without `ms3` (it needs it only to read a notes, chords or
  harmonies TSV), so the same message is raised by `load()` of a notes TSV. Likewise
  `PerformanceMidiLoader` imports without `mido`, which only parsing a file needs: its `load()`
  raises `PerformanceMidiLoader needs mido: pip install "timetoalign[midi]"`.
* **Graphical sources.** `ImageSource` imports without its backends. Without `pymupdf`,
  `ImageSource.from_image_file` raises exactly `ImageSource needs pymupdf: pip install
  "timetoalign[graphical]"`; without pillow, `draw_rectangle`, `draw_line` and `draw_path`
  raise exactly `Drawing on an ImageSource needs PIL: pip install "timetoalign[graphical]"`
  (pillow's import name is `PIL`, which is what Python reports missing).
* **An installation without a package.** The cases above hide a package after the library is
  imported, so they test the lookup, not an installation that lacks the package. That is tested
  in a fresh interpreter per package (a subprocess, since an imported module cannot be
  un-imported): with `partitura`, `mido`, `lxml` or `scipy` (which Partitura imports) hidden
  before anything is imported, `timetoalign.loader` and each of its subpackages (`score`, `midi`,
  `alignment`, `graphical`, `tabular`, `physical`, `metadata`, `format`) import, a loader that
  does not need the package (`CsvLoader`) is bound, and the loader that does reports its extra
  with the exact message: `MatchfileLoader` from `timetoalign.loader` for `partitura`
  (`[partitura]`) and for `scipy` (`MatchfileLoader needs scipy.interpolate: pip install
  "timetoalign[partitura]"`: Python names the module Partitura asked for, here a submodule of the
  hidden package), `MpmLoader` for `lxml`
  (`[mpm]`), and `PerformanceMidiLoader().load(...)` for `mido` (`[midi]`). Before, every
  subpackage failed to import in all four cases, because `timetoalign.loader` imported the
  Matchfile loader, and with it Partitura, unconditionally.
* **Nothing else changes.** With every dependency installed, each package's `__all__` lists its
  names in the order it always did (`score` and `midi`: core names, then the optional loaders in
  their declared order; `alignment`: alphabetical, the optional loaders in their places), and a
  name the package does not export raises `AttributeError` in Python's own wording.

`AudioLoader` reads through a chain of backends, so a missing one is not an error by itself;
its message naming `timetoalign[audio]` is pinned in `physical/test_audio.py`.

## Table metadata of the score stores

A table states its number type in its metadata, and that statement must be the number type its
cells are in. The four score stores (`NoteEventData`, `AnnotationEventData`, `ControlEventData`,
`MeasureData`) built by `from_dicts` without a number type used to write `number_type: "None"`
into the metadata while the store itself resolved the unit's default (`.number_type` was
`fraction` on quarters), so the table stated nothing a reader could use. `test_schema.py`
builds each store from one row on quarters, ticks and seconds without a number type and asserts
that `parse_table_metadata(table.schema)["number_type"]` is the unit's default (`fraction`,
`int`, `float`) and equals the store's `.number_type`; with `NumberType.float` on quarters it
is `float`, so an explicit choice is stated as given.

## Categories

| File / Subdirectory | What it validates |
|---------------------|-------------------|
| `test_loader.py` | Generic loader smoke tests and contract checks |
| `test_loader_ids.py` | The IDs a loader mints: one seeded minter per load (see "IDs a loader mints") |
| `test_parses.py` | The parse of every file a loader reads, the locator of every event, their way into a timeline's registry, `Loader.update` and `Loader.from_registry` (see "Parses and locators") |
| `test_base_loaders.py` | The `EventLoader` / `ManifestLoader` / `AlignmentLoader` ABCs; `AlignmentStore` holds events, C-Maps and metadata only (exact `event_count`, `cmap_count`, the whole `summary()` dict): MatchClaims live in the MatchClaim table, never in a store; `Loader.from_file` hands a keyword that `load` declares keyword-only to `load` and every other keyword to the constructor (a loader taking `option` in its constructor and `choice` in `load` holds both as given; an unknown keyword is the constructor's `TypeError`) |
| `test_bundle.py` | `AlignmentBundle` produced by alignment loaders |
| `test_error_handling.py` | Faulty-input behaviour across loaders |
| `test_interval_policy.py` | Half-open interval semantics on event ingestion, per `IntervalPolicy`, on the row path (`_normalize_intervals_row`, `from_dicts`) and the column path (`_normalize_intervals_vectorized`, `from_arrays`), which select the same rows to complete. Both take the table's number type and complete in it: on a fraction axis the duration recomputed under `warn` from `start = 1/3`, `end = 3` (or `end = 3.0`) is exactly `8/3`; on a float axis the result is the float operation. All values are asserted with exact `==` (zero tolerance). The arithmetic itself is pinned in `tests/storage/README.md` (Interval completion). |
| `test_matchfile_loader.py` | `MatchfileLoader` parity against gold standard, including quarters-to-seconds claim units while preserving all match values and counts; `id_pattern` includes both matching and no-match filters |
| `test_performance_precision_loader.py` | `PerformancePrecisionLoader` against the CAAMP Chopin Nocturne specimen — composes `SoloLoader` for the `.solo` score (2494 notes), builds the score timeline by resolving every `"<measure>+<offset>"` label to absolute quarters via the `MeasureMap` built from the Verovio timemap, and emits one eventless physical timeline + three granularities of `MatchClaim` (alignment anchors, NOMATCH for unlocated rows) per performer. `id_pattern` includes both matching and no-match filters. Zero-tolerance counts (see "Validation logic" below). |
| `test_parangonada_loader.py` | `ParangonadaLoader` against the parangonada CSV export of the `Beethoven_Eroica_op35-cpjku` dataset (5 performers). Builds one shared multimodal `AlignmentBundle` (1 score group + 5 performer groups) from `part.csv` / `ppart.csv` / `align.csv`, plus measured `Beat` / `Dynamics` feature events (`.beats` / `.dyn`) on each performance's seconds timeline. `id_pattern` includes both matching and no-match filters. Zero-tolerance counts (see "Validation logic" below). |
| `test_listen_here_loader.py` | `ListenHereLoader` against an inline synthetic Listen Here! alignment JSON (built in `tmp_path`). Parses many recordings of one work warped onto a shared equidistant reference grid into one audio-to-audio `AlignmentBundle`: one seconds timeline per recording (float, without events or C-Map, each its own group) and complete-topology pairwise synchronous claims, CHUNK on both sides, held columnar in a `MatchClaimField`. Tests assert that both sides of every bulk-produced anchor materialise as the file's seconds, exactly, and that `id_pattern` returns an exact empty list for a no-match pattern. Zero-tolerance counts (see "Validation logic" below). |
| `test_parsing.py` | Format-agnostic parsing helpers |
| `test_schema.py` | Loader schema and field-spec resolution |
| `test_store.py` | `EventStore` low-level operations |
| `test_tilia_loader.py` | `TiliaJsonLoader` round-trip, including `create_group(uids=...)` keyword selection |
| `test_mixins.py` | `EventData` field-access mixins — three-strategy field discovery (metadata, default-column, shape-based `matches_pa_field`), `has_field`, `get_field`, `get_fields`, `get_raw`, and the convenience accessors (`get_pitch_field`, `get_harmony_field`). |
| `test_mixins_semantic_access.py` | `SemanticFieldAccessMixin` dispatch — `get_field(ScalarClass)` pydantic-scalar dispatch, `IdCoordinate` vs `Coordinate` discrimination via metadata (`matches_pa_field` rejection contracts), `MultipleFieldsError` on ambiguity + `name=` resolution, and `get_fields_satisfying(ProtocolClass)` Protocol-based grouping (covering `GenericPitchLike` and `TimeScalarLike`). |
| `test_field_parsers.py` | The :class:`FieldParser` hierarchy and `resolve_field_parser` universal-resolution dispatcher. Exercises the DataField blueprint mechanism: `IntField`, `FloatField`, `StringField`, `RedundantNumberField`, `DenominateNumberField`, and paired SemanticField subclasses all accept `name=` for blueprint construction and expose a uniform `emit(source, name=...)` materialisation. `CompositeFieldParser` (separator + regex strategies, dict + iterable parts) and `CallableFieldParser` (escape hatch) are exercised end-to-end. `CallableFieldParser` reads the callable's signature once: a callable with a `name` parameter or `**kwargs` is called with `name=` and one without is called with the column alone, each exactly once; a `TypeError` raised inside a callable that accepts `name` reaches the caller unchanged (same message) after one call, never a second call without `name`. Resolution-table assertions: every entry (Python type, `pa.DataType`, raw / paired `DataField` subclass, blueprint instance, `FieldParser` instance, callable) routes to the correct producer. |
| `test_field_specs.py` | `field_specs` blueprint resolution (the second step of the tabular column → field pipeline). Builds a fixture `pa.Table` and a `TabularLoader` subclass with `field_specs = [...]`, verifies that each blueprint matches its declared `source_fields=` entry, that the resulting column receives the versioned metadata blob (`field_type` = paired class name), that atomic source columns are packed into single-field structs matching the target `pa_schema`, and that unresolvable references raise `KeyError`. Exercises the two currently-supported `source_fields=` shorthands (string for single-source promotion; explicit dict for multi-sub-field mapping) and the negative cases (list shorthand rejected by `resolve_source_fields` today; live-mode SemanticField instances rejected; multi-source dict spec raises `NotImplementedError` at loader-materialisation time; a target that cannot be built from a name alone — `CoordinateField` and its siblings carry a bound time unit — raises a `TypeError` naming that target and its storage shape, rather than letting the field's own constructor fail on an argument the caller never passed). |
| `test_get_events_properties.py` | The four shapes accepted by `Loader.get_events(properties=...)` — `True`, `False`, a tuple of property names, and the single-string shorthand that normalises to a one-element tuple. |
| `test_represent_pitch_once.py` | The **represent-pitch-once** contract across every pitch-bearing EventData and loader. Verifies (1) the keystone `from_dicts` / `add_events` struct-preservation fix (carried struct-dict columns become real `pa.struct` columns with `field_type` metadata, never JSON strings); (2) the uniform `_afforded_fields` mechanism that promotes a raw atomic column to its semantic view on request; (3) the per-source default pitch type (`get_pitch_field()` → SP for spelled, EP for number-only, EP for MSM with SPC additionally afforded); (4) represent-once (no EventData carries a redundant *default* pitch struct — score notes no longer afford a default EnharmonicPitch); (5) the scalar↔EventData contract for MIDI EventData; (6) on-request EP from a SP field via both routes (conversion + raw column); (7) the **multi-batch concat re-affordance** — the afforded pitch view survives `EventData.concat` / `Timeline.add_events` schema-promotion across batches (the joined table holds no field cache, so the affordance attaches over the concatenated table). See "Represent pitch once" below. |
| `tabular/` | CSV / TSV / Parquet loader specifics |
| `score/` | Music-notation loaders (Ms3, music21, Partitura) |
| `midi/` | Score and performance MIDI loaders |
| `graphical/` | PDF / image loaders, and `ScoreWarpLoader` (a ScoreWarp SVG's drawn time axis, see below) |
| `format/` | Cross-format loaders (JSON, XML, TTL) |
| `physical/` | Audio loaders and time-coordinate ingestion |
| `mei_head/`, `melody/` | The importers of descriptive metadata: an MEI header and MeLODy's Turtle as statements on a bundle, its timelines and regions |

## Exact rational coordinates

Loader schema tests import coordinate encoders and decoders from
`timetoalign.core.time`, the sole owner of the number storage struct, its
converter family, and the one builder that fills it. Parser outputs are
compared against that canonical type.

Coordinate columns arriving from a file are built by
`build_number_struct_array` under the representation the target unit declares.
Unreadable cells are the one place the two error policies differ and the tests
pin both: a loader parsing a coordinate column raises, because a malformed
position is a malformed file; a blueprint field parser records the cell as
missing, because a tolerant reader of a messy table should not lose the other
million rows to one bad one.

The score-side loader tests assert the numerator and denominator stored with
logical coordinates, not only their floating-point convenience values. MS3
measure starts, durations, and ends are compared with exact `Fraction`
values from the TSV data. Matchfile score events are checked the same way for
known normalized onsets, durations, and ends. The maps the matchfile loader
attaches are exact where the file is: its anacrusis offset is
`Fraction(1, 2)` (read from the exact score onsets), so the `raw_quarters`
ShiftMap reads `Fraction(1, 2)` quarters as `Fraction(0)`; and the
ticks→seconds map divides the header's clock rate by its clock units
exactly (scalar `Fraction(1, 960)`), so 480 ticks, one quarter of
500000 µs, are `0.5` seconds by equality, not within a tolerance. The
file's first snote states `onset_in_beats` `-0.5000`, so with the offset
`1/2` the earliest score start is exactly `0`, whether or not the ShiftMap
is attached. `test_mixins.py` reads a `SpecificPitchField` back as the
`SpecificPitch` its input row states (`{fifths, octave}`).

The graphical loaders read their values off the SUPRA files. ATON: the
analysis states `MUSICAL_HOLES` 30092 and `FIRST_HOLE` 15343px, and its
`HOLES` block holds 30092 `HOLE` blocks (one more sits in `BADHOLES`), so
the loader holds 30092 holes; the first is the first block, `K0_N1`
(origin 15343/445, size 41/22, centroid 15363.4/455.816, area 816,
perimeter 114.473, circularity 0.78, tracker hole 12, MIDI key -1). IIIF:
the manifest has one canvas, whose `@id` and the manifest's label are
compared as written.

The IIIF loader's reading of canvases along time paths, of whole volumes
and of time-based canvases is checked on two real manifests; its validation
logic is the section `IIIFManifestLoader` of `graphical/README.md`.

A matchfile names both notes of every alignment line, so each MatchClaim
names them: a `snote(<id>,…)-note(<id>,…)` line is a synchronous interval
claim between the score note on `score:clt_…` and the performed note on the
performance timeline, a `snote(<id>,…)-deletion.` line a NOMATCH claim from
the score note. The test reads the expected id pairs from the file's text
with two regular expressions (never from the loader), compares them with
the event IDs of the claims' two nodes, and checks that each node holds
exactly the start and end stored on the event it names (quarters on
the score, whole ticks on the performance). Every claim records
`Provenance(method="imported", note="vienna_match v1.0.0")`.

These assertions ensure that rhythmic positions remain exactly addressable
after they are placed in PyArrow event storage, while performance and
recording coordinates retain their native numeric representation.

### MS3 coordinate validation logic

MS3 notes and measures use the symbolic `duration` or `act_dur` whole-note
fraction, multiplied by four, as the authoritative exact duration, and the
tests assert that exact `Fraction` — no tolerance, no range. Where a derived
`duration_qb` disagrees with the symbolic value, the derived value is the one
stored, and it too is asserted exactly.

There is no denominator threshold above which a value stops being exact, and
no such thing as a coordinate stored "with null exact fields". Every non-null
cell carries the number on both sides of the struct, and which side is
authoritative comes from the field's declared `number_type`, not from
inspecting the row. Score coordinates are fraction-canonical, so the tests
assert the ratio members and check that the float member mirrors them.
Starts follow the same rule, and interval ends are asserted from the
resulting stored coordinates.

## Data conventions

Alignment-loader tests treat anchor units as part of the gold-standard meaning of
every coordinate: score positions use the unit of the score timeline (for example,
quarters), performance and recording positions use seconds, and discrete score
positions use their timeline's discrete unit. The migration assertions add unit and
exact-value checks without changing any established coordinate value, claim count,
or NOMATCH count.

Timeline IDs are minted from the loader's minter (see "IDs a loader mints"),
led by the loader's role: Matchfile ``score:clt_…`` and ``perf:dlt_…``,
Performance Precision ``score:clt_…`` and ``perf:cpt_…``, Parangonada and
MPM ``score:``/``perf:`` likewise; TiLiA timelines are ``cpt_…`` in source
order. Source filenames, performer keys and TiLiA IDs/titles are the
timelines' names and lookup inputs, never part of an ID. The tests reach a
timeline through its role or name (``create_timeline("perf:1")``, a
performer key) and assert a minted ID by its shape (the ID without its
random suffix, after checking the suffix is 13 base-36 characters;
``tests/loader/minting.py``), or by the ID the timeline holds.

The tabular schema tests retain ``Field`` and ``ComputedField`` because
``TabularLoader`` uses them for nested coordinate selection and computed
coordinates. ``parse_json_to_struct`` remains required because both live
descriptors use it when a selected nested column arrives as JSON text. Tests
for ``ConvertedField`` are removed because it had no production consumer after
the ``column_specs``/``field_specs`` pipeline became authoritative.
``TableSchema`` is likewise removed without replacement because no loader
constructed it.

Tests resolve corpus paths via ``timetoalign.testdata.ensure_data("<corpus>")``
(see ``tests/data/README.md``).  Hardcoded relative ``Path("tests/data/...")``
constants are forbidden — they break under ``jupytext --execute`` and in CI
container layouts.  See ``tests/data/README.md`` for the binding contract.
``conftest.py`` resolves ``VIENNA_DATA_DIR`` this way for the tests at this
package's top level (``test_matchfile_loader.py``), so they read the corpus
wherever ``TTA_TESTDATA_DIR`` places it, a worktree included.

## Note types the alignment loaders name

No loader writes the abstract event type `Note`: each side names the concrete type of what its
source states, `ScoreNote` (a spelled pitch) or `MidiNote` (a MIDI pitch, no spelling). What
proves it is the whole count of every timeline's rows by event type, compared as one dictionary,
so a row left typed `Note`, or typed by the other side's type, fails the comparison:

| Loader | Side | What the source states | Exact counts by type |
|---|---|---|---|
| `PerformancePrecisionLoader` | score (`.solo`) | MIDI pitch, velocity, channel | `{"MidiNote": 2494}` before claims, `{"MidiNote": 2494, "Projection": 79}` in the bundle |
| `PerformancePrecisionLoader` | performance (alignment CSV) | score positions paired with times, no event | `{}` (every performer, before and after claims) |
| `ParangonadaLoader` | score (`part.csv`, both timelines) | MIDI pitch, voice | `{"MidiNote": 251}` |
| `ParangonadaLoader` | performance (`ppart.csv`) | MIDI pitch, velocity | seconds: `{"MidiNote": <ppart rows>, "Beat": 63, "Dynamics": 63}`; samples: `{"MidiNote": <ppart rows>}` |
| `MpmLoader` | score (MSM) | MIDI pitch; a spelling without a reliable octave | quarters: `{"MidiNote": <MSM notes>}`, 251 (Beethoven), 92 (Reger); ticks: the same plus the markup counts |
| `MpmLoader` | performance (alignment) | MIDI pitch, velocity | `{"MidiNote": <alignment notes>}` on both timelines |

A reader filtering the notes of a timeline filters `event_type="Note"`, which keeps the rows of
every subtype of `Note` (`tests/core/README.md`, `test_midi_note.py`): the Parangonada
performance count reads 0 when a filter compares the literal name and the rows are typed
`MidiNote`, so `filter(event_type="Note")` and `filter(event_type="MidiNote")` must both give the
ppart row count.

## `PerformancePrecisionLoader` validation logic

Corpus: ``performance_precision`` (CAAMP export of Chopin Nocturne Op. 9
No. 2 — one ``.solo`` score, one Verovio timemap ``.json``, and an
``Alignments/`` directory with three CSVs for each of 7 recordings).

The loader's correctness rests on a single coordinate resolver that turns
a ``"<measure>+<offset_in_whole_notes>"`` label into an absolute
quarter-note position:

```
abs_quarters(M, offset_wn) = measure_start_q[M] + offset_wn * 4
```

``measure_start_q[M]`` is the ``qstamp`` of the ``MeasureMap`` built from
the Verovio timemap for LABEL measure ``M >= 1``.  LABEL measure ``0`` is the
anacrusis, whose offsets are measured from a *virtual full-bar downbeat*
preceding the first sounding note: ``measure_start_q[0] = starts[1] −
first_meter_quarters``, where ``first_meter_quarters`` is the nominal
length of the first bar (``12/8`` → ``6`` quarters) read from the
timemap's first ``meterSig``.  On this specimen ``measure_start_q[0] ==
Fraction(-11, 2)`` (−5.5).

**The measure structure.** The loader's ``measure_map`` is the
``MeasureMap`` of the timemap: 38 measures spanning ``Fraction(425, 2)``
quarters, qstamps ``0`` and ``1/2`` first, names ``"1"`` … ``"38"`` and
counts 1 … 38 (the values ``tests/timelines/README.md`` pins for
``MeasureMap.from_verovio_timemap``). The score timeline carries one
conversion map, a ``MeasureBeatMap`` over that very object (identity, not
an equal copy), so the measure and beat a position lies at are read from the
measures the labels were resolved against.

**Validated resolver anchors** (exact ``Fraction``):

| LABEL | abs quarters |
|-------|--------------|
| `0+11/8` | `0` |
| `1+0/1` | `1/2` |
| `2+0/1` | `13/2` |
| `3+0/1` | `25/2` |
| `32+3/4` | `379/2` |
| `37+3/2` | `425/2` |

**Composed `SoloLoader`:** 2494 events.

**Score timeline:** 2494 Note events, unit quarters, length
`Fraction(425, 2)` (212.5).  The pickup note (`note_id == "n1b8xktz"`)
resolves to start quarter `0`; a `1+0/1` note resolves to `1/2`.

**Per performer (identical for all 7):** the note-level file has 559 data
rows splitting 480 *aligned* (synchronous claims) + 79 *dangling*
(`TIME == "N"`, NOMATCH claims); the bar file has 32 rows (all
synchronous); the beat file has 376 rows (all synchronous).  These are the
true data-row counts; raw `wc -l` figures (560/33/377) include the
``LABEL,TIME,FRAME`` header.

**Totals across 7 performers:** 6769 MatchClaims = 6216 synchronous + 553
NOMATCH.  The bundle holds 8 timelines (1 score group + 7 standalone
performers).

**A located row is an alignment anchor, at every granularity.** A row's
``LABEL`` is a score *position*, not a score note: the note-level file
holds one row per position of the `.solo` file (559 of its 560 distinct
first-column values, all but the last, `37+3/2`, where the final notes
end), the notes of a chord sharing one row, and its ``TIME`` is the
aligner's derived time for the position, not a performed note. So a
located note row is what a located bar or beat row is: two positions where
neither timeline holds an event, a synchronous claim CHUNK on both sides
(`CHUNK_SENTINEL`, the anchor holding the quarter and the time), no
Projection added for it, and no event on the performance timeline. A
dangling row (`TIME` `N`) of any granularity is a NOMATCH claim from a
score `Projection` standing for no event (in this specimen only the note
files hold dangling rows: 79 each, none in a bar or beat file). `load`
builds the timelines and resolves the rows; `create_bundle` joins the
timelines into the bundle first and only then states the claims, so every
Projection is added inside the bundle. Before `create_bundle` the score
holds its 2494 MidiNote events and no Projection, a performer no event at
all: a loader projecting in `load` would show Projections there. What
proves it, counted from the files alone (after `create_bundle`):

- a timeline holds one Projection per position and event it stands for
  (the library's one projection operation reuses a Projection it holds),
  so the counts follow from the files' distinct values, never from their
  row counts:
  - the score timeline holds 2494 MidiNote events and 79 Projections,
    2573 events, every Projection standing for no event
    (`projection_of` null), one per distinct ``LABEL`` among the dangling
    note rows of all seven performers (each performer's note file has 79
    dangling rows at 79 distinct ``LABEL``s, the same 79 in every file; a
    ``LABEL`` resolves to one quarter, and no two ``LABEL`` strings to the
    same one, so distinct strings are distinct positions). A loader still
    projecting the located note rows would add `7 × 480 = 3360` more;
  - each performer timeline holds no event at all, no MidiNote and no
    Projection, its event table and its registry empty; its length stays
    the latest located note-level time (Ashkenazy `209.142` seconds),
    which no bar or beat time passes in any of the seven performers'
    files;
- for every located claim of every granularity, both nodes' `event_id`
  are `CHUNK_SENTINEL`, so its CHUNK nodes are all its nodes; its first
  node holds the row's LABEL resolved to quarters and its second its
  TIME in seconds, compared row for row with the CSV read by the test
  (`csv.reader`), so a claim that took its position from anywhere but its
  own row fails. The test resolves each LABEL itself, never through the
  loader's resolver, so a resolver error cannot cancel out: from the
  Verovio timemap alone, LABEL measure `M ≥ 1` starts at the `qstamp` of
  the timemap's `M`-th entry naming a `measureOn` (counted from 0), the
  anacrusis `0` at measure 1's start less the first `meterSig`'s bar
  (`"1 12/8"`, 6 quarters), and `M+n/d` lies `4·n/d` quarters after it.
  That reading is itself pinned to positions worked out by hand, among
  them labels after the meter changes (3/4 from measure 33, 2/4 in 35,
  12/8 again from 36): `0+11/8` → 0, `1+1/8` → 1, `32+3/4` → 379/2,
  `34+1/32` → 1565/8, `35+15/32` → 1603/8, `36+11/8` → 206,
  `37+3/4` → 419/2. Ashkenazy's last located note row (`32+3/4,209.142`)
  is an anchor at (379/2 quarters, 209.142 seconds), and the file's last
  row (`37+3/4,N,N`) a NOMATCH claim from a Projection at 419/2 quarters;
- for every dangling claim, the second node's `event_id` is
  `NOMATCH_SENTINEL` and the first node's a score Projection whose `projection_of` is null, at the
  row's resolved quarter.

**The bundle's package is written and read back** (`tmp_path`). A
Projection's ID is unique among all Projections of a package, and the
loader adds every Projection while its timeline is in the bundle, so each
is minted by the bundle: the package's registry holds 79 rows of kind
`Projection`, all on the score, their 79 IDs all distinct and each a
minted `projection_…` (checked by its shape). A Projection lives in the
registry alone: the package holds no pre-parsed Projection table (no
`projections.parquet`), every Projection row's `location` is null, and its
`projection_of` is the one the score timeline's event holds in memory, row
for row (null for all 79). Ashkenazy's first dangling note-level claim
names one of them. The written MatchClaim table names `CHUNK_SENTINEL` on
both nodes in `7 × (480 + 32 + 376) = 6216` rows, every synchronous claim,
and `NOMATCH_SENTINEL` as the second node's `event_id` in `7 × 79 = 553`.
`AlignmentBundle.from_file` reads the package back with the same 6769
claims.

**Locators.** A score note's locator is the `.solo` row and its `note_id`
(`SoloLoader`'s rule, `tabular/README.md`). The alignment CSVs state no
event, so no locator names them: the loader holds one parse, the `.solo`
file's.

**Coordinate spot-check:** Ashkenazy's first three note-level claims
(rows `0+11/8,9.472`, `1+0/1,10.272`, `1+1/8,11.072` of
`Chopin_Ashkenazy.csv`) are CHUNK on both sides with the anchors
(`Fraction(0)` quarters, `9.472` seconds), (`Fraction(1, 2)`, `10.272`),
(`Fraction(1)`, `11.072`), quarters on the score and seconds on the
performance; its bar-level claim for LABEL `1+0/1` is CHUNK on both sides
at the same (`Fraction(1, 2)`, `10.272`).

**Provenance:** every claim records `Provenance(method="imported",
note="performance_precision <granularity>")` with granularity `note`,
`bar` or `beats`, certainty 1.0.

The 6 of 1247 note onsets that do not resolve exactly are inherent tuplet
rounding in the ``.solo``'s quantised representation; the
``.solo``/``MeasureMap`` arithmetic is the faithful score representation
and the tests assert exact values only on the validated anchors above.

## `ParangonadaLoader` validation logic

Corpus: ``parangonar`` (the parangonada CSV export of the
``Beethoven_Eroica_op35-cpjku`` dataset — Beethoven Eroica Variations
op. 35, Var. XIV, 5 performers). The loader ingests the *existing*
alignments; it never runs an aligner.

### Dataset shape

The 5 performers live as subdirectories of
``match/match_transkun/``. Their directory names carry a *non-uniform*
suffix — only two end in ``_parangonada``:

| Performer key | Subdirectory name |
|---------------|-------------------|
| `1966_Szegedi` | `1966_Szegedi_parangonada` |
| `1970_Gould`   | `1970_Gould_parangonada` |
| `1971_Curzon`  | `1971_Curzon` |
| `1985_Brendel` | `1985_Brendel` |
| `2023_Hewitt`  | `2023_Hewitt` |

Performers are discovered by globbing the immediate subdirectories of
``match/match_transkun/`` (not the sibling ``.csv`` / ``.match`` files
that also live there) and requiring each to contain ``part.csv``,
``ppart.csv``, and ``align.csv``. The key is the directory name with a
trailing ``_parangonada`` stripped. They are sorted by key, which is
chronological: Szegedi, Gould, Curzon, Brendel, Hewitt.

Three CSV families:

* ``part.csv`` — the shared score. **Byte-identical across all 5**
  performers (same md5), so it is parsed once. Header
  ``onset_beat,duration_beat,onset_quarter,duration_quarter,onset_div,
  duration_div,pitch,voice,id``; **251** data rows; ``id`` unique;
  ``pitch`` is a MIDI integer; ``onset_quarter`` a value parsed as an
  exact ``Fraction`` (the score has an anacrusis at ``-1/2``);
  ``onset_div`` an int. Two arithmetic invariants hold for all 251 rows
  (0 exceptions): ``onset_div == 32 * onset_quarter + 16`` and
  ``duration_div == 32 * duration_quarter``.
* ``ppart.csv`` — per-performer performance notes in seconds. Header
  ``onset_sec,duration_sec,pitch,velocity,track,channel,id``; ``id``
  like ``n0``; ``onset_sec`` a float. Data-row counts: Szegedi 232,
  Gould 253, Curzon 246, Brendel 249, Hewitt 244.
* ``align.csv`` — per-performer correspondences. Header
  ``idx,matchtype,partid,ppartid``. The "no counterpart" sentinel is
  the literal string ``undefined``. ``matchtype`` ``0`` = match (both
  ids present), ``1`` = score-only / insertion (``ppartid ==
  "undefined"``), ``2`` = performance-only / deletion (``partid ==
  "undefined"``).

The ``score.mei`` (partitura raises ``KeyError: 'dur'`` on it),
``feature.csv`` (all-zero placeholder), ``zalign.csv`` (byte-duplicate
of ``align.csv``), ``majority_match/*.match``, and the
``transcribed_midi/`` tree are deliberately **not** parsed.

The per-performer ``.beats`` / ``.dyn`` files under the dataset's
``features/`` directory **are** parsed (see "Feature events" below).

### Bundle structure

One shared **score group** ``"score"`` (the same 251 notes in two
logical units):

* ``score:clt_…`` — `ContinuousLogicalTimeline`, quarters, 251 note
  events with ``start = onset_quarter`` (exact `Fraction`), carrying
  ``midi_pitch`` (the file's ``pitch``, a MIDI int, under the library's
  name for a MIDI pitch column) and ``voice`` (int). Each note's locator is its
  data row of ``part.csv`` and its ``id``: the 251 locators are
  ``row=<i>, key=<id>`` (the steps ``row`` and ``key``) of the file's rows
  read by the test with ``csv.DictReader`` (``row=0, key=nwqgcz5`` first).
* ``score:dlt_…`` — `DiscreteLogicalTimeline`, ticks (``divs``), the
  same 251 notes with ``start = onset_div`` (int). A divs→quarters
  C-Map ``LinearMap(scalar=Fraction(1,32), offset=Fraction(-1,2))`` is
  attached (``scalar`` / ``offset`` are the constructor's real
  parameter names); it reproduces every ``onset_quarter`` from
  ``onset_div`` exactly (asserted for all 251 rows, exact `Fraction`
  equality).

Per performer, a **performance group** ``perf:<key>`` (the same
performed notes in two physical units):

* ``perf:cpt_…`` — `ContinuousPhysicalTimeline`, seconds, one note
  event per ``ppart.csv`` row with ``start = onset_sec`` (float),
  carrying ``midi_pitch`` (the file's ``pitch``), ``velocity``, ``channel``
  and ``track``, the four columns a MidiNote table holds; for every
  performer, on both timelines, each note's `(id, midi_pitch, velocity,
  channel, track)` equals its ``ppart.csv`` row read with `csv.reader`, row
  for row and never null (the specimen's rows all state track 0 and
  channel 0); **plus** the measured beat
  features (see "Feature events" below) as ``Beat`` and ``Dynamics``
  events on the same timeline.
* ``perf:dpt_…`` — `DiscretePhysicalTimeline`, samples, the same
  notes with ``start = round(onset_sec * sample_rate)``. A
  ``SamplesToSeconds(sample_rate=44100)`` C-Map is attached
  (``sample_rate`` read from the performer's 44100 Hz stereo ``.wav``
  via `AudioLoader`).

### Feature events

Each performance carries a pair of measured beat-feature files under
the dataset's ``features/`` directory, tab-separated. They are
discovered by **globbing** ``<key>_measure*.{beats,dyn}`` — the stems
are non-uniform: Szegedi's are ``1966_Szegedi_measure_fix.{beats,dyn}``,
the other four are ``<key>_measure.{beats,dyn}``. All ten files have
**63 data rows**.

* ``.beats`` (7 columns) — header
  ``measure_number  beat  onset_beat  onset_sec  BPM  interp  swap``.
  Each row becomes a ``Beat`` event on ``perf:cpt_…`` at
  ``start = onset_sec``, carrying ``measure_number`` / ``beat`` /
  ``bpm`` (from ``BPM``) / ``interp`` / ``swap``. Its ID is minted
  from the loader's minter (``beat_…``).
* ``.dyn`` (6 columns) — header
  ``measure_number  beat  onset_beat  velocity_mean  velocity_max
  interp`` (**no** ``onset_sec``, **no** ``swap``). Each row becomes a
  ``Dynamics`` event on ``perf:cpt_…`` carrying ``measure_number``
  / ``beat`` / ``velocity_mean`` / ``velocity_max`` / ``interp``. Its
  ID is minted (``dynamics_…``).

Because the ``.dyn`` rows have no onset, each is joined to the
``.beats`` row sharing its ``(measure_number, beat)`` key to recover
its ``onset_sec``. The two files are **1:1 on ``(measure_number,
beat)``**: the keys are unique within each file and the two key sets
are identical, so the join yields exactly 63 matches (asserted). These
are *measured* per-beat features (variable tempo + dynamics from the
recording); no tempo curve is synthesised (no steady tempo map).

The events are added to the **existing** seconds timeline (not a new
timeline, not on ``dpt``) via ``add_events(rows,
allow_expansion=True)``. The ``cpt`` schema already holds ``Note``
columns (``midi_pitch`` / ``velocity``); the ``Beat`` / ``Dynamics`` rows
introduce new columns (``bpm`` / ``measure_number`` / ``beat`` /
``velocity_mean`` / …). Successive ``add_events`` calls grow the schema
via ``pyarrow.concat_tables(promote_options="default")``, so the
heterogeneous ``Note`` / ``Beat`` / ``Dynamics`` table round-trips with
absent columns null-filled. After ingestion each ``perf:cpt_…``
holds its ppart ``Note`` events (the per-performer count above) **plus
63 ``Beat`` and 63 ``Dynamics``** events.

The feature events do **not** change the bundle totals — the claim
counts, timeline count (12), and group count (6) are derived from
``part.csv`` / ``ppart.csv`` / ``align.csv`` only and are unchanged.

**Feature spot-checks (Szegedi):**

* ``.beats`` row 0 (``1  1  0.000000  0.796354  83.660126  0  0``) → a
  ``Beat`` event at ``start == 0.796354`` with ``measure_number == 1``,
  ``beat == 1``, ``bpm == 83.660126``.
* ``.dyn`` row 0 (``1  1  0.000000  48.500000  58.000000  0``) → a
  ``Dynamics`` event at ``start == 0.796354`` (onset joined from the
  ``.beats`` row with the same ``(1, 1)`` key) with
  ``velocity_mean == 48.5``, ``velocity_max == 58.0``.

### Cross-group MatchClaims

One claim per ``align.csv`` row, per performer, faithfully (no
deduplication). Every row names its notes by the ids of ``part.csv``
(``partid``) and ``ppart.csv`` (``ppartid``), and those are the ids of the
Note events on ``score:clt_…`` and on ``perf:cpt_…``, so every claim
names two events (or one and the NOMATCH sentinel) and no Projection is
needed:

* **matchtype 0** → a synchronous claim between ``partid`` on
  ``score:clt_…`` (timeline A) and ``ppartid`` on ``perf:cpt_…``;
  its anchor holds the part note's ``onset_quarter`` and the ppart note's
  ``onset_sec``.
* **matchtype 1** (score-only) → a NOMATCH claim naming ``partid`` on
  ``score:clt_…``, timeline B ``perf:cpt_…``, source coordinate the
  ``onset_quarter``.
* **matchtype 2** (performance-only) → a NOMATCH claim naming ``ppartid``
  on ``perf:cpt_…``, timeline B ``score:clt_…``, source coordinate
  the ``onset_sec``.

What proves it: for every performer, the claims read in order against the
``align.csv`` rows give exactly the row's timelines and ids, side by side
(the expected tuples are built from the CSV alone, never from the loader).

Each performer's claims share the provenance
``Provenance(method="imported", note="parangonada <key>")`` (the
per-performer key lives in the note) and have ``certainty=1.0``.

### Zero-tolerance counts

| Performer | ppart events | align total | mt0 (sync) | mt1+mt2 (NOMATCH) |
|-----------|--------------|-------------|------------|--------------------|
| Szegedi   | 232 | 256 | 227 | 29 |
| Gould     | 253 | 257 | 247 | 10 |
| Curzon    | 246 | 255 | 242 | 13 |
| Brendel   | 249 | 253 | 249 | 4 |
| Hewitt    | 244 | 254 | 243 | 11 |
| **Total** |     | **1275** | **1208** | **67** |

The bundle holds **12** timelines and **6** groups (1 ``score`` + 5
``perf:<key>``). ``score:clt_…`` and ``score:dlt_…`` each carry 251
events.

**Coordinate spot-check:** Szegedi's ``align.csv`` row at ``idx 0`` is
``0,0,ngx1f26,n149``. It produces a synchronous claim between the note
``ngx1f26`` of ``score:clt_…`` and the note ``n149`` of
``perf:cpt_…``, whose anchor holds ``40`` quarters (the part
note's exact ``onset_quarter``) and ``38.183334`` seconds (the ppart
note's ``onset_sec``).

**Known data quirk (faithfully preserved, NOT a bug):** Brendel and
Hewitt each contain exactly one *duplicated* matchtype-0 row — Brendel
``n1qocvw7 ↔ n65`` at ``idx`` 74 and 75; Hewitt ``n1qocvw7 ↔ n64`` at
``idx`` 71 and 72. The loader emits one claim per row, so the duplicate
survives (Brendel's 253 and Hewitt's 254 totals include it). One test
asserts the duplicate is present in the raw ``align.csv`` so a future
reader knows it is data, not a loader fault. The loader does **not**
deduplicate.

**C-Map round-trip:** ``SamplesToSeconds(44100)`` on a ``dpt`` timeline
converts ``44100`` samples to ``1.0`` seconds (and ``sample / 44100``
generally).

## `MpmLoader` validation logic

Corpus: ``mpm_toolbox`` (two MPM-Toolbox projects, each a sibling
``.msm`` / ``.mpm`` / ``.mpr`` triple in its own subdirectory). Tests are
parametrized over both specimens:

- **Beethoven** — directory ``MPRproject_1971Curzon_VariationXIV/``, stem
  ``Beethoven_op35_1971Curzon_Var14only``. Recording: a 44100 Hz ``.wav``.
- **Reger** — directory ``Max Reger - Moment Musical (MPM Toolbox
  Tutorial)/``, stem ``Reger - Moment Musical op 13 no 4``. Recording: a
  48000 Hz ``.wav``.

### What the loader builds

``MpmLoader.from_file(mpr_path).create_bundle()`` produces one
``AlignmentBundle`` with **5 timelines** in **2 groups** (both specimens
carry a spectrogram, so the graphical axis is always present here):

- a shared ``"score"`` group:
  - ``score:dlt_…`` — a ``DiscreteLogicalTimeline`` in ticks holding the
    MSM ``Note`` events *and* every MPM markup event (``Tempo`` /
    ``Dynamics`` / ``Articulation`` / ``Asynchrony`` / any other map
    type), carrying a ticks→quarters ``TicksToQuarters(ppq)`` map;
  - ``score:clt_…`` — a ``ContinuousLogicalTimeline`` in quarters holding
    the same ``Note`` events (onset ``date / ppq`` as an exact
    ``Fraction``), carrying a modelled quarters→seconds ``TableMap``;
- a ``"perf"`` group (3 timelines):
  - ``perf:cpt_…`` — a ``ContinuousPhysicalTimeline`` in seconds, one
    ``Note`` event per observed onset (``milliseconds.date / 1000``);
  - ``perf:dpt_…`` — a ``DiscretePhysicalTimeline`` in samples, the same
    onsets scaled by the sample rate, carrying ``SamplesToSeconds``;
  - ``perf:dgt_…`` — a ``DiscreteGraphicalTimeline`` in pixels: the
    spectrogram's frame-column x-axis (see *Spectrogram graphical axis*
    below). It carries **no events** — it is a graphical axis, not an
    event timeline — and a px→seconds ``ScalarMap``;
- one synchronous cross-group ``MatchClaim`` per score note, projecting
  ``score:clt_…`` (quarters) onto ``perf:cpt_…`` (seconds).

The bundle therefore spans all **three domains**: logical (quarters /
ticks), physical (seconds / samples), and graphical (pixels). A test
collects the units across every timeline (via ``bundle.get_timeline(uid)``
and ``timeline.unit.domain``) and asserts that all three ``Domain``
members are present.

### Parsing notes

The three files are parsed with ``lxml`` using
``etree.XMLParser(recover=True, collect_ids=False)``. ``collect_ids`` is
**off** because the MSM / MPM / MPR reuse ``xml:id`` values across files;
a default id-collecting parser raises ``XMLSyntaxError: ID … already
defined``. The ``.mpm`` uses the CEMFI MPM default namespace, so its
elements are matched by local name; the ``.msm`` and ``.mpr`` are plain
XML. All numeric attributes are float-strings, parsed ``int(float(x))``
for integers (ticks / pitch / octave) and ``float(x)`` for reals;
``accidentals`` is a real (decimal semitones), kept as written in a float
column.

The MSM ``midi.pitch`` integer is stored verbatim as the pitch, in the
``midi_pitch`` column (every MIDI pitch column the library writes is named
so); the
spelling attributes (``pitchname`` / ``accidentals`` / ``octave``) are
carried as-is. No ``SpecificPitch`` is constructed — the MSM octave
numbering is inconsistent with ``midi.pitch`` under scientific notation,
so interpreting it would be inference rather than faithful
representation.

The ``.mpr`` carries two ``<note ref …>`` blocks: a ``<score><page>``
block of score-image 2-D coordinates (**not** parsed here — a later
concern) and an ``<alignment>`` block (under ``<audios>/<audio>``) of
observed onsets (``ref`` / ``midi.pitch`` / ``milliseconds.date`` /
``velocity``). Only the alignment block is read for the onset events.

**Locators.** Every MSM note's registry row on ``score:clt_…`` names, as
its ``locator``, its element's place in the ``.msm``, one step per element
from the root, its local name and its position among the same-named element
children of its parent from 1, then its ``xml:id`` as the step ``xml:id``;
every observed onset on ``perf:cpt_…`` its ``<note>``'s place in the
``.mpr`` alone (it states no ``xml:id``). The test counts the steps itself
with lxml (each ancestor's preceding siblings of the same local name,
comments not counted), for every note of both specimens, by event ID; one
is written out by hand: Beethoven's ``nbwxzb1``, ``msm=1, part=1, dated=1,
score=1, note=1, xml:id=nbwxzb1``.

### Spectrogram graphical axis

The ``.mpr`` also carries a ``<spectrogram windowFunction hopSize
minFrequency maxFrequency binsPerSemitone normalize file>`` element under
``<audios>/<audio>``. Its x-axis is time in *frame columns*: each column
advances by ``hopSize`` audio samples. The XML has **no width/height**, so
the number of frame columns equals the **pixel width of the referenced
``.png``** (``file``, resolved relative to the ``.mpr``'s parent
directory). The width is read directly from the PNG IHDR header (bytes
16:20 are the big-endian ``uint32`` width) — no image-decoding dependency
is added. The pinned widths are **Beethoven 26469** and **Reger 1587**
frame columns.

``perf:dgt_…`` is built as ``DiscreteGraphicalTimeline(length=<png width>,
unit=TimeUnit.pixels)`` and carries **0 events** (the columns are an axis,
not events). Its only attachment is a px→seconds ``ScalarMap`` with the
exact scalar ``Fraction(hopSize, sample_rate)`` (so ``seconds = px *
hopSize / sample_rate``, ``map(0) == 0``). Both integers are stated by the project,
so the map computes exactly and rounds once, onto the seconds axis:

- **Beethoven**: ``hopSize`` 128, sample rate 44100, scalar
  ``Fraction(32, 11025)``; ``map(1) == 128 / 44100`` and ``map(26469) ==
  26469 * 128 / 44100`` (the audio duration in seconds), each the double
  nearest the exact value, as Python's integer division gives it.
- **Reger**: ``hopSize`` 512, sample rate 48000, scalar
  ``Fraction(4, 375)``; ``map(1) == 512 / 48000``.

The map is pulled off the timeline via
``timeline.get_conversion_map(TimeUnit.seconds)`` and asserted to be a
``ScalarMap`` with the expected scalar. The per-note score-image
``<score><page><note ref x y>`` 2-D coordinates remain unparsed (a later
concern — per-event 2-D graphical storage does not exist yet).

When a project carries no ``<spectrogram>`` (or its ``.png`` is missing),
``perf:dgt_…`` is simply absent and the bundle holds 4 timelines; the
loader does not crash. Both specimens here have one.

#### No-spectrogram fallback

``_parse_spectrogram`` returns ``None`` whenever the project carries no
``<spectrogram>`` element (or its ``hopSize`` / ``file`` attribute is
missing, or the referenced ``.png`` is absent / unreadable). In that case
``perf:dgt_…`` is never built: the graphical timeline reference is left
``None`` and the bundle simply omits the graphical domain. Both corpus
specimens ship a complete spectrogram, so this branch never executes when
the loader is driven against the real files — it cannot be reached by
loading either specimen as-is. To pin it without inventing a synthetic
spectrogram-less corpus, the fallback tests replace ``_parse_spectrogram``
with a stub that returns ``None`` (a per-test ``monkeypatch`` of the
static method, so the substitution is local and parallel-safe), then load
the unmodified specimen ``.mpr``. Every other parse step runs exactly as
in the spectrogram case; only the graphical axis drops out.

The fallback tests are parametrized over both specimens (free loader
parity) and pin the exact 4-timeline shape:

- after ``load``, ``loader._perf_dgt is None``;
- ``create_bundle()`` yields ``n_timelines == 4``, ``n_groups == 2``,
  ``group_ids == ["score", "perf"]``, and ``timeline_ids ==
  [score:clt_…, score:dlt_…, perf:cpt_…, perf:dpt_…]`` (no ``perf:dgt_…``);
  the ``perf`` group holds exactly ``{perf:cpt_…, perf:dpt_…}``; the claim
  count is unchanged (one synchronous claim per note); and the bundle's
  timeline-unit domains are exactly ``{logical, physical}`` — the
  graphical domain is **absent** (the converse of the three-domain test);
- ``create_timelines()`` returns exactly the four non-graphical timelines
  by ``.id``;
- ``create_timeline("perf:dgt_…")`` raises ``KeyError`` (matching ``No
  timeline with uid``) because that timeline was never registered;
- ``_repr_html_()`` reports ``"4 in 2 group(s) (score, perf)"`` and never
  ``"5 in 2 group(s)"``.

### Performance selection and style resolution

The MPM holds several ``<performance>`` blocks; the **first** is the
default. ``load(mpr_path, performance=<name>)`` selects another.

Within the chosen performance, maps appear under both
``performance>global>dated`` and every ``performance>part>dated``
(``tempoMap`` / ``asynchronyMap`` are global, ``articulationMap`` is
per-part, ``dynamicsMap`` is either). Each map's leading ``<style
name.ref="…">`` child is *not* an entry; it names the active styleDef.
One markup event is emitted per remaining entry, ``event_type`` =
capitalised element local-name.

Tempo / dynamics values are inline numbers (audio performances) *or*
style names resolved against the performance's ``tempoDef`` / ``dynamicsDef``
(``value``). Articulation ``name.ref`` resolves against an
``articulationDef`` whose snake-cased numeric attributes
(``relative_duration`` / ``absolute_duration_ms`` / ``absolute_velocity``
/ ``absolute_velocity_change`` …) become event columns; a ``name.ref``
with no matching def carries the name only (no crash). Any unrecognised
map type is emitted generically (raw attributes carried verbatim), so
nothing is dropped.

### The central join

The alignment ``ref`` → MSM ``xml:id`` is a **perfect bijection** in both
specimens (zero orphan refs, zero unaligned MSM ids). Every score note
has exactly one observed onset, so every claim is **synchronous** (no
NOMATCH). Tests assert the bijection (0 orphans, 0 unaligned) and that
the claim count equals the MSM note count.

Both sides of the join are events under the same id: the MSM note on
``score:clt_…`` and its observed onset on ``perf:cpt_…``. Every claim
therefore names that id on both sides, and no Projection is added. The
test reads the ids back from the claims and requires them to be exactly
the bijection's id set, each claim naming the same id on both sides; the
``nbwxzb1`` spot-check names its note on both timelines.

### Modelled quarters→seconds TableMap

Constant tempo per segment (``transition.to`` accelerando / ritardando
ramps are **ignored** for integration — stored only as a Tempo-event
attribute). For each ``tempoMap`` entry (sorted by date) with resolved
bpm ``B`` and beat-length ``L``, the segment's seconds-per-quarter is
``(0.25 / L) * (60 / B)``. Entry dates (ticks) become quarters
(``date / ppq``); the first entry sits at ``q = 0, s = 0``. Segments are
cumulatively integrated (``s_{i+1} = s_i + (q_{i+1} − q_i) · spq_i``); a
final anchor at the score's last quarter extends the last segment. The
result is a ``TableMap(x_values=[q…], y_values=[s…], kind="linear",
source_unit=quarters, target_unit=seconds)``.

Tests assert ``map(0) == 0.0`` and strict monotonic increase. For
**Reger** (single tempo entry, ``beatLength`` 0.0625, bpm 80) the spq is
``(0.25 / 0.0625) · (60 / 80) = 4 · 0.75 = 3.0``, so the map is
``s = 3·q`` and ``map(1) == 3.0`` (2 anchors). For **Beethoven** (7 tempo
entries → 8 anchors) the first segment (bpm 100, beatLength 0.25) has
``spq = 0.6``, so ``map(39.5) == 23.7``; the second entry (bpm 25, same
beat-length, spq 2.4) advances 0.5 quarter to ``map(40.0) == 24.9``.

### Zero-tolerance counts

| Quantity | Beethoven | Reger |
|----------|-----------|-------|
| PPQ | 720 | 720 |
| MSM notes | 251 | 92 |
| ``score:clt_…`` events (notes) | 251 | 92 |
| Tempo events (default perf) | 7 | 1 |
| Dynamics events (default perf) | 34 | 11 |
| Articulation events (default perf) | 207 | 80 |
| Asynchrony events (default perf) | 0 | 0 |
| Other markup (default perf) | 0 | 1 (Ornament) |
| ``score:dlt_…`` events (notes + markup) | 499 | 185 |
| Alignment notes | 251 | 92 |
| ``perf:cpt_…`` / ``perf:dpt_…`` events | 251 | 92 |
| Synchronous claims | 251 | 92 |
| NOMATCH claims | 0 | 0 |
| Tempo-map anchors | 8 | 2 |
| Sample rate (Hz) | 44100 | 48000 |
| ``perf:dgt_…`` length (frame columns / pixels) | 26469 | 1587 |
| ``perf:dgt_…`` events | 0 | 0 |
| Spectrogram ``hopSize`` | 128 | 512 |
| px→seconds ``ScalarMap`` scalar | ``Fraction(32, 11025)`` | ``Fraction(4, 375)`` |

The bundle holds **5 timelines** (``score:clt_…`` / ``score:dlt_…`` /
``perf:cpt_…`` / ``perf:dpt_…`` / ``perf:dgt_…``) and **2 groups**
(``score`` / ``perf``) for both specimens; the ``perf`` group holds 3
timelines. The timeline units across the bundle span all three
``Domain``s: logical, physical, and graphical.

**C-Map spot-check (``TicksToQuarters``):** on ``score:dlt_…``, tick
``360`` resolves to ``0.5`` quarters and ``720`` to ``1.0`` (queried via
``timeline.get_timestamp(tick).get_unit(TimeUnit.quarters)``).

**Onset spot-check:** Beethoven note ``nbwxzb1`` has
``milliseconds.date == 828.0190259247195``, so its ``perf:cpt_…`` onset
and its claim target coordinate are ``828.0190259247195 / 1000.0``
seconds (the loader divides by 1000; the test pins the same Python
expression, so the IEEE-754 double matches exactly). Its source
coordinate is ``360 / 720 == 0.5`` quarters.

**Note pitch spot-check:** Beethoven ``nbwxzb1`` → ``midi_pitch`` ``75``
(a plain integer, read back as ``EnharmonicPitch(75)`` through
``get_field(EnharmonicPitch)``),
pitchname ``"e"``, accidentals ``-1.0`` (a float, as written), octave
``4``, date ``360`` ticks;
its spelled pitch class ``specific_pitch_class`` is ``{fifths: -3}`` (E
4, one flat −7: E♭), the struct ``struct<fifths: int64>`` read back as
``SpecificPitchClass(fifths=-3)``, and the row holds no ``specific_pitch``
and no ``cents`` (no MSM note of either specimen states a fractional
alteration, so neither table has a ``cents`` column).

**A quarter tone is the note's cents** (`test_a_fractional_accidental_is_cents`).
The Reger project copied to `tmp_path` with two MSM notes rewritten, `n1`
(`e`) to `accidentals="-0.5"` and `n4` (`a`) to `accidentals="-1.5"`: on
both score timelines `n1` holds accidentals `-0.5`, spelled pitch class
`{fifths: 4}` (E, no accidental: the whole accidentals counted towards
zero) and `cents` `-50.0`; `n4` accidentals `-1.5`, `{fifths: -4}` (A♭)
and `cents` `-50.0`; `n5` (`e`, `-1.0`) `{fifths: -3}` and `cents` null.
Truncating the attribute, as an `int(float(x))` would, spells `n1` as E
with no cents and loses the quarter tone.

**Style-resolution spot-checks:** Beethoven Dynamics ``volume="p"`` →
``48.0``, Tempo ``bpm="Meno mosso."`` → ``100.0``, Articulation
``name.ref="staccato"`` → ``absolute_duration_ms == 160.0`` (and
``noteid`` stripped of its leading ``#``). Reger Dynamics
``volume="dolciss."`` → ``74.0``, Tempo ``bpm="Andantino"`` → ``80.0``.

**Performance selector:** Beethoven
``load(mpr, performance="Curzon_1971_DECCA-SXL6523_audio")`` reaches a
different performance whose inline-numeric bpm values resolve directly —
its ``score:dlt_…`` then carries **25** Asynchrony events (vs 0 in the
default) and **123** Tempo events. ``MpmLoader.from_file(mpr,
performance=…, seed=0)`` selects it as well: its bundle's ``to_dict()``
equals that of ``MpmLoader(seed=0).load(mpr, performance=…)``.

**A load that did not complete builds no timeline.** `load()` builds the score timelines
before the performance ones, so a project whose performance block cannot be built leaves the
score timelines set and the performance ones unset. `create_timelines()` then returns `[]`;
`create_timeline` must refuse every uid as well, never answer a performance uid with `None`.
The test copies the Reger project into `tmp_path` with the first `milliseconds.date` of the
alignment set to `inf` (it parses as a float, so the performance block fails only when it is
built: `OverflowError` converting the infinite length to samples). After that `load()` raises,
`create_timeline` of `score:clt_…`, `perf:cpt_…` and `perf:dpt_…` each raises `RuntimeError`
with exactly `No project loaded yet. Call load() before create_timeline().` (before, the
performance uids returned `None`), and `create_timelines()` is `[]`.

## Represent pitch once — validation logic

`test_represent_pitch_once.py` pins the rule that **pitch is represented
exactly once** — by the single most-expressive semantic pitch type the
source *faithfully* supports — and that poorer / derived views are
reached on request, never stored a second time.  The only deterministic
derivations are downhill from SpecificPitch (`GP ← SP → EP`,
`GPC ← SPC → EPC`, and `Pitch → PitchClass`); every other step (above
all `EP → SP`) is inference and is forbidden as a faithful
representation.

**The keystone (struct-preservation in `from_dicts` / `add_events`).**
A carried struct-dict column (e.g. `midi_pitch={"midi_number": 60}`) must
survive ingestion as a real `pa.struct` column — not be JSON-stringified.
The tests assert, on a plain `EventData.from_dicts` and on a
`Timeline.add_events` round-trip:

- a `midi_pitch` dict becomes `struct<midi_number: int64>` (exact type), not a
  `string` column;
- the column carries `b"timetoalign"` metadata with `field_type ==
  "EnharmonicPitchField"` (so the affordance round-trips without relying
  on shape discovery);
- the sub-field order is the paired class's canonical order even when the
  carried dict keys were in another order (`{"octave": 4, "fifths": -3}` →
  stored `struct<fifths, octave>`, a `SpecificPitchField` reading E♭4),
  because the loader reorders a carried struct to canonical;
- `events.get_field(EnharmonicPitch)[i]` reconstructs the exact scalar.

A heterogeneous sequence of `add_events` calls (a `Note` batch carrying
the `midi_pitch` struct, then a markup/feature batch without it) preserves the
struct column and null-fills the absent rows — the affordance is intact
after the concat.

**The uniform affordance mechanism (`_afforded_fields`).** An EventData
subclass declares `{raw_column: PairedField}`.  `get_fields` promotes the
raw atomic column to a live field via the paired class's `emit()` only
when asked (4th discovery strategy, after metadata / default-name /
shape), and caches it.  Tested invariants:

- every `EventData` declares `{"midi_pitch": EnharmonicPitchField}`:
  `midi_pitch` is the one name of a MIDI pitch column in the library, so a
  plain `EventData` holding one affords the view, and a `MidiNote` reads its
  pitch from it (`(pitch, channel)` `(EnharmonicPitch(72), 3)` from a row
  `midi_pitch=72, channel=3`); `MidiEventData`'s raw `midi_pitch` column is
  `int64` (uniform with the `{midi_number: int64}` view it materialises
  into);
- a number in a column named `pitch` is no MIDI pitch: a `MidiNote` row
  holding `pitch=72` and no `midi_pitch` gives no `MidiNote` field
  (`KeyError`, `has_field(MidiNoteField)` `False`), rather than a note read
  without its pitch;
- a pitch field the user **declares** feeds the Note whatever its column's
  name (`TestDeclaredPitchFeedsTheNote`). The proof is the user's own
  route through the public API, not a hand-built struct: a `CsvLoader`
  typing its rows `Note`, with an int `pitch` column (60, 64) and
  `field_specs = [EnharmonicPitchField(source_fields="pitch")]` (the
  pattern the CSV how-to teaches), gives `get_field(Note)` two Notes whose
  pitches are exactly `EnharmonicPitch(60)` and `EnharmonicPitch(64)`; a
  column `spelling` holding `SpecificPitchField` structs (C4, B♭4, the
  type stated in the column's metadata) gives two `ScoreNote`s whose
  pitches are exactly `SpecificPitch(0, 4)` and `SpecificPitch(-2, 4)`.
  A field of the property's type is what the Note reads, so the column's
  name cannot decide it. The same loader **without** the declaration gives
  no Note: the undeclared number is no pitch (that would be a guess), and
  the `KeyError` says where a Note reads its pitch, in one sentence the
  test compares verbatim: ``A Note reads its pitch from `specific_pitch`,
  `midi_pitch` or `midi`, or from a column declared as
  `SpecificPitchField` or `EnharmonicPitchField`.`` A `MidiNote`'s sentence
  names only the MIDI pitch (`midi_pitch` or `midi`, `EnharmonicPitchField`):
  a MidiNote never reads a spelling. Where a table holds both a
  `midi_pitch` column and a declared MIDI pitch under another name, the
  Note reads `midi_pitch` (the column of the name the Note reads is never
  displaced): row values 72 and 74 in `midi_pitch` against 60 and 64 in the
  declared column give pitches 72 and 74;
- the two notes classes hold the same instance state
  (`TestNotesClassesHoldOneState`): a store joining a MIDI file's notes
  with a score's re-classes the joined table by copying the instance and
  swapping its class, which is correct only while `MidiNoteEventData`
  adds no attribute and neither class declares `__slots__`. The test fails
  the day either changes: `MidiNoteEventData` defines no `__init__` (it is
  `NoteEventData.__init__`), neither class's own namespace holds
  `__slots__`, a `NoteEventData` and a `MidiNoteEventData` built from the
  same row hold exactly the same attribute names, and the re-classed join
  (a `MidiNoteEventData` concatenated with a `NoteEventData`, re-classed to
  `NoteEventData`) holds exactly the attributes and values of the join;
- `NoteEventData` declares `{"midi": EnharmonicPitchField}` — a
  *non-default* affordance over the raw MIDI number, alongside the
  default `specific_pitch` struct;
- a declared affordance is surfaced by `get_field(<ScalarClass>)`,
  `has_field`, `get_fields_satisfying(GenericPitchLike)`, and `get_pitch_field`;
- the two number-only views are interchangeable at lookup time: every raw
  MIDI-number affordance answers both `get_field(EnharmonicPitch)` and
  `get_field(MidiPitch)` from the same atomic column;
- the raw column is left untouched (still queryable as a plain int).

Blueprint parity is part of the same contract: a
``get_field(EnharmonicPitchField(source_fields="midi"))`` or
``MidiPitchField`` request must use that declared affordance's ``emit()``
promotion, not attempt to wrap the raw ``int64`` as a struct directly.  The
Vienna Chopin notes fixture pins the resulting 498-row fields and exact first
MIDI number ``59`` for both blueprint and class paths.  A source that cannot
be promoted (such as a non-numeric string column) remains a ``TypeError``.

**Per-source default pitch type (zero-tolerance affordance pins).**
`get_pitch_field()` returns the single most-expressive default:

| Producer | `get_pitch_field()` type | Also afforded on request | NOT afforded |
|----------|--------------------------|--------------------------|--------------|
| `NoteEventData` (ms3 / music21 / partitura) | `SpecificPitchField` | `EnharmonicPitch` and `MidiPitch` from raw `midi` | a *default* `EnharmonicPitch` struct (represent-once) |
| `MidiNoteEventData` (a MIDI file through partitura / music21) | `EnharmonicPitchField` | `MidiPitch` from raw `midi_pitch` | `SpecificPitch` (the reader's estimate) |
| `MidiEventData` (both MIDI loaders, both `ScoreMidiLoader` parsers) | `EnharmonicPitchField` | `MidiPitch` display view; `EnharmonicPitchClass` | `SpecificPitch` (inference) |
| Parangonada score / perf timelines | `EnharmonicPitchField` | `MidiPitch` | `SpecificPitch` |
| `PerformancePrecisionLoader` score timeline | `EnharmonicPitchField` | `MidiPitch` | `SpecificPitch` |
| MSM (`MpmLoader`) score timelines | `EnharmonicPitchField` | `SpecificPitchClass` from `pitchname`+`accidentals` | `SpecificPitch` (octave inconsistent with `midi.pitch`) |

**Represent-once assertion.** For `NoteEventData`, exactly one default
semantic pitch field exists (`specific_pitch`, a `SpecificPitchField`);
`get_field(SpecificPitchField)` resolves it, and there is **no**
`midi_pitch` struct column.  The MIDI number lives only as the raw `midi`
int (no `field_type` metadata).

**Scalar↔EventData contract (MIDI).** Every pitch-bearing loader affords both
number-only views over its one raw MIDI-number source. Thus
`get_field(EnharmonicPitch)` and `get_field(MidiPitch)` produce identical MIDI
numbers for note rows (and nulls for control rows), while number-only sources
still refuse `SpecificPitch`. The Vienna Chopin notes TSV pins 498 rows and
first-note MIDI number 59 for both views.

**On-request EP from a SP field (both routes).** On `NoteEventData`:

- *conversion route* — `sp_field.convert_to(MidiPitch)[i].midi_number`
  equals the note's MIDI number computed from `(octave+1)*12` plus the
  semitones of the letter of `fifths` and its accidentals (the scalar's own
  `midi_number`); `SpecificPitch.to` does not
  support `EnharmonicPitch` directly, so the test uses the `MidiPitch`
  thin alias as the documented path;
- *raw-column route* — `get_field(EnharmonicPitch)[i].midi_number` equals
  the raw `midi` value, and (zero-tolerance) the two routes agree
  element-wise on the spelled-source fixture.

**Multi-batch concat re-affordance (`TestMultiBatchConcatAffordance`).**
This validates the key represent-once model risk: a
number-only source stores pitch as a bare `int64` and *affords* the
`EnharmonicPitch` view over it on demand, rather than materialising a
pitch struct.  The view must therefore survive the multi-batch ingestion
path, where `EventData.concat` joins the batches into a new table, a
`pa.concat_tables(..., promote_options="default")` result (schema
promotion: extra columns null-fill).  A cached field wraps the array as
it was at first access, so an interleaved query (afford → concat → query
again) must not reach a field cached over the first batch: the joined
table is a new EventData without a field cache, so the affordance
attaches over the concatenated table.

The tests pin, with exact `midi_number` values and no ranges:

- **EventData level.** Build a `MidiEventData` carrying a bare-int
  `midi_pitch` (batch 1), query `get_field(EnharmonicPitch)` (populating the
  cache), `concat` a second batch, query again — the field now spans
  batches 1+2 with the exact values; a third, *heterogeneous* batch
  (a Control-Change row with no `midi_pitch`, plus a brand-new column,
  exercising `promote_options="default"` null-fill) keeps the affordance
  with `None` for the pitch-less row.  `get_pitch_field()` stays an
  `EnharmonicPitchField` throughout.
- **Robustness / negative.** After every concat the raw `midi_pitch` column
  stays `int64` — it is never silently promoted to a struct nor
  stringified — and carries no `field_type` metadata (the affordance is
  materialised on read, not stamped onto the column).
- **`Timeline.add_events` level.** A timeline whose events store is a
  `MidiEventData` (built via `SingleStore(midi_data).create_timeline()`,
  which preserves the concrete EventData class)
  receives note events with bare-int pitch across **multiple**
  `add_events` calls — each routing through `_add_events_unchecked` →
  `from_dicts` → the family registry's `add`.  After each call the timeline's
  `events.get_pitch_field()` / `get_field(EnharmonicPitch)` resolve with
  the exact accumulated `midi_number` values, proving "a pitch view
  survives ingestion into a timeline" across batches.

## `ListenHereLoader` validation logic

### What the loader builds

A Listen Here! alignment JSON describes many recordings of one work warped
onto a shared **equidistant reference grid**.  Per recording, ``body.audio``
holds a ``times`` array whose ``i``-th entry is that recording's clock-time
(seconds) at reference-grid column ``i``; the arrays are parallel and equal
length, so together they are a dense alignment matrix.  ``ListenHereLoader``
reads it into one audio-to-audio ``AlignmentBundle``. Every ID is minted from
the loader's minter, in this order: the recordings' timelines (sorted keys),
then the claims; the tests load with ``seed=0`` and name the IDs a
fresh ``IdMinter(0)`` mints, never typed:

* one seconds ``ContinuousPhysicalTimeline`` (``cpt_…``, number type
  float, named after the recording stem) per recording, each in its **own**
  group named by the stem; ``length`` is that recording's stored
  ``duration`` in seconds; it holds **no events**, no C-Map and no sample
  rate;
* the **complete pairwise topology** — for every unordered pair of recordings
  ``(a, b)`` and every grid column ``i``, one synchronous instant claim
  joining ``times_a[i]`` on ``a`` to ``times_b[i]`` on ``b``, the file's
  seconds exactly — held columnar in a
  ``MatchClaimField``, built vectorized via ``MatchClaimField.from_columns``
  (never one ``MatchClaim`` object per row).

The file states positions on a grid, never an event, so every claim is
**CHUNK on both nodes** (each node's ``event_id`` is ``CHUNK``, so its
``chunk_nodes`` are all its nodes): the two nodes hold the two
positions, and no event or Projection is added to any timeline.  The loader
represents what the file gives: seconds, so no samples timeline, no sample
rate and no recording read.  What proves it is that every anchor, both
matchstamp-table modes, ``get_matchstamp_at`` and the transfer answer the
file's own numbers (``-0.01``, ``0.045``, never a rounded or rescaled
value), that each timeline is a float seconds timeline without a C-Map and
with an empty ``meta``, and that recordings lying beside the file change
nothing.  The
reference named by ``header.ref`` is just another recording, not a
privileged hub.  The loader reads the existing alignment — it never runs an
aligner.

### Public field access — the uniform ``get_field`` API

The claim field is reached through the uniform field API, not a bespoke
property: ``loader.get_field(MatchClaim) -> MatchClaimField`` (the paired
``MatchClaimField`` class resolves identically).  There is **no
``loader.claim_field`` property** — the tests assert it is gone
(``not hasattr(loader, "claim_field")``).  Any other selector raises
``TypeError``.

### Reference recording in the repr

Reading the reference is essential to interpreting the bundle, so both
``repr(loader)`` and ``loader._repr_html_()`` name it.  The ``__repr__`` is
``ListenHereLoader(recordings=3, reference='rec-ref.mp3', claims=15)``; the
HTML carries a ``Reference`` row with the ``header.ref`` string.

### Affordance HTML card — Claims, not "Events: 0"

The three whole-directory / single-file alignment loaders (Parangonada,
MPM, Listen Here!) keep their payload in assembled claims/timelines, not the
per-source ``AlignmentStore``.  Their ``_repr_html_`` cards therefore label the
payload-count row **Claims** (via the ``_repr_count_row`` hook) and never show
the base ``Events`` row that read the empty store as ``0``.  Tests assert the
exact ``<tr><td><b>Claims</b></td><td>N</td></tr>`` row, the absence of any
``Events`` text, and the loader-specific rows:

- Listen Here!: ``Recordings`` (3), ``File``, and ``… in 3 group(s)``.
- MPM: ``Project``, ``Performance``, and ``… in 2 group(s) (score, perf)``.
- Parangonada: ``Performers`` (5), ``Dataset``, ``Performer keys``, and
  ``… in 6 group(s)``.

### Columnar bundle query

``create_bundle()`` hands the ``MatchClaimField`` to the bundle via
``add_match_claim_field``, never exploded into a list of ``MatchClaim``
objects. ``get_matchstamp_at`` answers by filtering the field's struct column
vectorized and materialising only the matched rows.

Which store a bundle uses must not change **what** it answers, only how fast.
So the loader-produced bundle is also tested on the readers that a columnar
bundle previously left unanswered, all with exact values:

| Test | Validates |
|------|-----------|
| `test_bundle_claim_count` | the bundle's MatchClaim table holds the 15 rows, ids minted by the loader in row order |
| `test_bundle_get_match_claims` | 15 claims, all synchronous |
| `test_bundle_get_match_claims_filtered` | `timeline_id=` the `rec-a` timeline → 10; `between=` `rec-a` and `rec-b` → 5 |
| `test_bundle_get_claim_field` | the vectorized accessor `get_claim_field` selects 15 / 10 rows, and 0 for an unknown UID |
| `test_bundle_matchstamp_table_per_claim` | 15 rows × 3 columns, the columns exactly the recordings in the bundle's registration order (`rec-a`, `rec-b`, `rec-ref`, as the loader adds them), exactly two filled cells per row |
| `test_bundle_matchstamp_table_from_graph` | the 15 pairwise rows collapse into the 5 reference-grid cross-sections, the columns in registration order, exact coordinates, ordered by the `rec-a` coordinate |
| `test_bundle_are_commensurable` | all recording pairs commensurable; an absent ID is not |
| `test_bundle_transfer` | `transfer(0.02, <rec-a>, <rec-b>) == 0.01` — the `MatchLine` → `WarpMap` path over the columnar store |
| `test_bundle_diagram_reports_claim_count` | `diagram()` reports `MatchClaims: 15` |


### The synthetic specimen

Committed tests use an **inline synthetic** ``alignment.json`` written to
``tmp_path`` (no pooch corpus, parallel-safe).  The canonical specimen:

```json
{
  "header": {"ref": "rec-ref.mp3", "createdBy": "Listen Here! v0.20.0"},
  "body": {"audio": {
    "rec-a.mp3":   {"times": [0.00, 0.02, 0.04, 0.06, 0.08], "peaks": [0.1,0.2], "duration": 0.08},
    "rec-b.mp3":   {"times": [-0.01, 0.01, 0.03, 0.05, 0.07], "peaks": [0.1,0.2], "duration": 0.10},
    "rec-ref.mp3": {"times": [0.00, 0.025, 0.045, 0.065, 0.085], "peaks": [0.1,0.2], "duration": 0.085}
  }}
}
```

Sorted keys → ``["rec-a.mp3", "rec-b.mp3", "rec-ref.mp3"]``; stems ``rec-a`` /
``rec-b`` / ``rec-ref``; timeline uids the first three minted ``cpt_…`` (below the rec-a, rec-b
and rec-ref timeline); pairs ``(a, b)``, ``(a, ref)``, ``(b, ref)``.  ``rec-b``'s
first column is ``-0.01`` — a **negative** pre-onset warp coordinate that the
loader keeps faithfully (never clamped or dropped).  ``peaks`` is
waveform-display payload and is ignored.

### Zero-tolerance counts

* After ``load``: ``len(loader) == 15`` and
  ``len(loader.get_field(MatchClaim)) == 15`` (C(3,2) = 3 pairs × 5 columns);
  ``loader.recording_keys == ["rec-a", "rec-b", "rec-ref"]``;
  ``loader.reference == "rec-ref.mp3"``.
* ``loader.get_field(MatchClaim)`` is a ``MatchClaimField``;
  ``loader.get_field(MatchClaimField)`` returns the same field.
* ``get_field(MatchClaim).timeline_ids`` is exactly the three timeline uids.
* **Faithfulness:** ``pc.min`` over both coordinate columns of the field is
  exactly ``-0.01`` (seconds; negatives kept).
* ``bundle = loader.create_bundle()``: exactly **3** timelines and **3**
  groups; timeline uids equal the set above; each timeline holds **0**
  events (no point, no Projection); each is a ``ContinuousPhysicalTimeline``
  in seconds, number type float, with no C-Map and an empty ``meta``; the
  lengths are the stored durations ``0.08``, ``0.10``, ``0.085`` seconds.
* **Claims are CHUNK on both sides:** the claims, in field order, are the
  three pairs ``(rec-a, rec-b)``, ``(rec-a, rec-ref)``, ``(rec-b, rec-ref)``,
  each over the columns 1–5, ``CHUNK`` as both nodes' event IDs and
  the CHUNK nodes on ``(a, b)``; the two nodes' starts are exactly the two
  recordings' seconds at that column, read off the specimen's ``times``, so a claim on
  the wrong column or pair fails.
* **Grid seconds are kept exactly:** a two-recording file with the columns
  ``0.0``, ``0.001``, ``0.1`` anchors at exactly those floats, each a
  Python ``float`` (no nearest sample, no guessed ratio).
* **No recording is read:** the same two-recording export loaded from a
  folder holding 48 kHz WAVs under its keys and from an empty folder gives
  equal ``to_dict()`` bundles.
* ``bundle.get_matchstamp_at(0.045, <rec-ref>)`` (grid column 2):
  ``stamp.n_timelines == 3``; rec-a at ``0.04``, rec-b at ``0.03``, rec-ref
  at ``0.045`` seconds; at ``0.0`` on rec-a, rec-b is at ``-0.01``.
* **Bare-array form:** a second fixture where one entry is a bare list
  ``[0.0, 0.02, 0.04]`` (no ``peaks`` / ``duration``) parses, and that
  recording's timeline ``length == max(times)``.
* **Provenance:** the field's first materialised claim
  (``get_field(MatchClaim)[0]``) has ``Provenance(method="imported",
  note="Listen Here! v0.20.0 dtw_chroma_alignment")`` (``header.createdBy``
  and the alignment method), the field's shared provenance.

### Error cases

``load`` raises ``ValueError`` when:

* the per-recording ``times`` arrays differ in length (the message names the
  differing lengths);
* ``header.ref`` is absent from ``body.audio``;
* fewer than two recordings are present.

## `ScoreWarpLoader` validation logic

ScoreWarp engraves a score and shifts its elements to performance time, then
draws a seconds axis into the SVG: a ``g.timeAxis`` group holding one
``line.horizontalAxis``, vertical tick lines (major ticks longer than minor
ones) and text labels, one title such as "Time (s)" and a number at every
major tick. The loader turns that axis into a ``css_pixels`` timeline of the
drawing with one calibrated child, the axis, whose C-Map reads seconds.

### The fixture

``tests/loader/graphical/test_scorewarp_loader.py`` writes a ScoreWarp-shaped
SVG into ``tmp_path``: a root sized ``792`` × ``175`` with a viewBox, and an
axis drawn from 76.70371459980326 to 932.2326510101616, past the viewport's
right edge (``overflow="visible"``). It has 41 tick lines, a tick every
1/40 of the segment; the five major ones sit at 76.70371459980326,
290.5859487023929, 504.4681828049824, 718.350416907572 and
932.2326510101616 under the labels "0" … "40". These are the doubles a
drawing tool prints, so the tick spacing carries their rounding. Negative
cases are mutated copies of the same text.

### What proves the loader works

* **Values are read, never derived.** Changing the label "40" to "41" must be
  refused by the calibration check: the inner pairs no longer lie on the line
  through the end pairs. A loader that computed the labels from the axis
  length would accept the mutation.
* **The drawing contains its axis.** The timeline's length is the content
  extent, max(viewport width, the end of every line of the axis):
  932.2326510101616, never the viewport's 792. Text extents are not counted
  (no font metrics), a documented limit.
* **The child is the segment.** Offset 76.70371459980326, length
  855.5289364103584 (the double difference of the ends), named by the title
  label, with an id minted from its unit.
* **The loader mints every id of the tree** from its one minter: loaded with
  `seed=0`, two ``create_timeline()`` calls give the roots the minter's 1st
  and 4th ids (``cgt_…``), the axis children its 2nd and 5th and the
  children's calibrated maps its 3rd and 6th (``cmap_…``; computed by a fresh
  `IdMinter(0)`). A child minted in its own timeline's scope would repeat an
  id. After the first drawing, a given root id (``drawing``) draws nothing,
  so its child is the 4th and its map the 5th.
* **A given root id draws no id, whatever its shape.** On a fresh loader,
  ``uid="drawing"`` and ``uid="drawing:cgt_2"`` both give the child the
  minter's 1st id: nothing is reserved or parsed from a given id. This is the
  rule ``VerovioLoader`` follows (``tests/loader/score/README.md``, "Ids of a
  given root").
* **The map is the line through the pairs, in float arithmetic.** The
  positions are floats, so the map is a float map: scalar
  ``40 / 855.5289364103584 == 0.04675470144567245``, offset ``0.0``.
* **The map reads the drawn tick.** The "10" tick lies at 213.88223410258962
  on the child, where the map reads 10.000000000000002. The test recomputes
  that value in exact rational arithmetic on the drawn doubles (the line
  through the end ticks, evaluated at the "10" tick) and checks that it
  rounds to the same double, so the pinned value is the drawing's own, not an
  artefact of the map's arithmetic. The same value reaches the parent's
  timestamp at the tick.
* **Counts.** 41 tick lines found, 5 calibration pairs (each numeric label
  on a tick), unit seconds from "(s)", and the root's size strings kept
  verbatim in ``svg_size`` and the timeline's ``meta``.

### Error cases

``load`` raises ``ValueError`` when:

* no ``g.timeAxis`` is present, or more than one;
* a ``transform`` sits on the axis group, inside it or on an ancestor, or the
  group lies in a nested ``<svg>`` viewport;
* the title's unit is unknown (the message names the unit);
* the root's ``width`` or ``height`` is in a unit other than ``px`` or none
  (``mm`` in the test);

and the calibration check refuses a label that contradicts the others (the
"41" mutation).

One loader reads one SVG. A second ``load`` raises the shared single-source
``ValueError`` (see "Single-source loaders"), naming the held file, and leaves
the held axis in place: the calibration still reads seconds. After
``clear()`` the loader holds nothing (``repr`` says "not loaded") and reads
the second file, whose title "Time (minutes)" makes its calibration read
minutes, so the axis held is provably the new file's.

## `ATONLoader` event IDs — validation logic

`ATONLoader.create_timeline` turns every hole block into an event whose
locator names the block's place and its `@ID` (the steps `hole` and
`key`, `hole=<k>, key=<@ID>`, the k-th block of the file from 0). The SUPRA analysis software
does not give every hole an ID of its own. It writes `K<key>_N<n>`, counting
`n` per tracker-bar hole, and it writes key `0` for every hole that is no
note (the expression tracks, `MIDI_KEY -1`), so holes on different tracker
holes share one `@ID`. In the SUPRA roll `fd660zf8362` this happens to 301
IDs (`K0_N1` … ), held by 992 holes on the tracker holes 3 to 13. Two of
them are the first rows of the roll at row 15638: `K0_N1` on tracker hole 6
(column 216) and `K0_N1` on tracker hole 8 (column 293), two different
punches. No ID is held twice on one tracker hole, and no two hole blocks are
identical, so the file states distinct holes, never one hole twice.

An `@ID` that one hole holds identifies it: the event's ID is the `@ID`
verbatim. An `@ID` several holes hold names no one hole: each of them keeps
it in its locator and is given an ID minted from the loader's minter
(`hole_…`). IDs are never composed from the `@ID` and the tracker hole. The
`@ID` is the source's key of the hole, not a name: the event has no `name`
(its column, where the events table holds one, is null).

What proves it (`test_aton_loader.py`, class `TestHoleEventIds`):

* **The colliding rows load.** A file written to `tmp_path` holds the first
  six hole blocks of the SUPRA roll, their `@ID`, origin and tracker hole
  as the file states them (`K0_N1` on
  tracker hole 12, `K0_N2` on 12, `K88_N1` on 99, `K86_N1` on 97, `K0_N1` on 6
  and `K0_N1` on 8: `K0_N1` three times). Loaded with `seed=0`, the event
  IDs are, in file order, the minter's 1st `hole_…` ID, `K0_N2`, `K88_N1`,
  `K86_N1`, its 2nd and its 3rd (the minted ones computed by a fresh
  `IdMinter(0)`); their registry rows' locators are `hole=0, key=K0_N1`,
  `hole=1, key=K0_N2`, `hole=2, key=K88_N1`, `hole=3, key=K86_N1`,
  `hole=4, key=K0_N1`, `hole=5, key=K0_N1` (the `@ID`s as written, each
  locator unique by its place), and no event states a name. The rule is
  decided by the file, not by the key `0`: `K0_N2`, held once, keeps it.
* **IDs that do not collide are the `@ID`s.** `minimal.aton`, whose five IDs
  are distinct, gives exactly `H1_N1` … `H5_N5`, the locators `hole=0,
  key=H1_N1` … `hole=4, key=H5_N5`.
* **The SUPRA roll loads whole** (slow). `create_timeline` gives 30092
  events with 30092 distinct IDs; exactly 992 of them are minted (`hole_…`,
  13 base-36 characters), which is the number of holes whose `@ID` is
  shared, and the other 29100 are the `@ID` of their block; the locators
  are `hole=<k>, key=<@ID>` in file order (`k` 0 to 30091), 30092 distinct
  ones.
* **A hole stated twice is refused.** Two blocks with the same `@ID` on the
  same tracker hole are refused when the timeline is made (`ATON hole
  'K0_N1' is stated twice on tracker hole 6: the file names one hole twice,
  or two holes alike.`). The loader does not decide that a repeated block is
  one hole.

## `ATONLoader` unreadable values — validation logic

A hole block's integer fields (`ORIGIN_ROW`, `AREA`, `TRACKER_HOLE`,
`MIDI_KEY`, … and the optional `NOTE_ATTACK` and `OFF_TIME`) are read as
numbers and truncated to integers; a value that gives no integer falls back
to the field's default (`0`, `-1` for `MIDI_KEY`, `None` for the optional
two), and the file still loads. An infinite value (`inf`, `-inf`, or a
number too large for a float such as `1e999`) gives no integer either, so it
falls back like any other unreadable value instead of stopping the load.
Float fields (`PERIMETER`, `CIRCULARITY`, …) keep an infinite value as read.

What proves it (`test_aton_loader.py`, class `TestUnreadableHoleValues`): a
file written to `tmp_path` holds one hole block whose `AREA` is `inf`,
`WIDTH_ROW` `-inf`, `WIDTH_COL` `1e999`, `MIDI_KEY` `inf`, `NOTE_ATTACK`
`inf` and `PERIMETER` `inf`. It loads one hole with `area == 0`,
`width_row == 0`, `width_col == 0`, `midi_key == -1`, `note_attack is None`
and `perimeter == math.inf`; the fields stated normally (`ORIGIN_ROW 15343`,
`ORIGIN_COL 445`, `TRACKER_HOLE 12`) are read exactly.

## Loaded timelines are locked where the source states their length

A loader that reads a recording whose source states its length returns a
**locked** timeline (`is_locked`), so content added later never lengthens
it silently (a MatchClaim, an event, a child past the end is refused unless
`allow_expansion=True` is stated). A loader that only infers a length from
its last event leaves the timeline unlocked: its length is no fact of the
source. What proves it (`test_loaded_timelines_locked.py`), one case per
loader family, each on a real specimen:

* **Audio** (`AudioLoader`, `_create_audio_timeline`, both timelines).
  `Bass Kick.mp3`: the samples timeline and the seconds timeline are
  locked, and their lengths are exactly the counts the loader states
  (`n_samples`, `duration_seconds`; asserted against the loader's own
  values, the one statement of the file's length).
* **The lock bites**: an onset one sample past the end of the samples
  timeline is refused (`ValueError`) and the length stays the file's; with
  `allow_expansion=True` it is added and the length becomes that sample.
* **MIDI files state their length**: the end of track, the largest sum of
  one track's delta times (read with mido, not from the loader). Each MIDI
  loader's timeline has that length and is locked: `PerformanceMidiLoader`
  on `rachmaninoff_perf.mid`, 11,537 ticks (its last note-off is the end of
  track too), and `ScoreMidiLoader` on `beethoven_op18.mid`, 534,240 ticks
  with either parser, longer than its last note-off at 532,776. The rule
  and its synthetic cases are in `tests/loader/midi/README.md`, "Timeline
  length".
* **Inferred lengths stay unlocked**: a `TsvLoader` over WoO 71's notes
  TSV, and `Ms3Loader` given the notes TSV alone (no measure structure:
  `measure_map` is `None`). Each length is the last event's end, so
  neither is locked.
* **A locked recording gives children from its Regions.** On the
  `Bass Kick.mp3` samples timeline, a Region over its first half
  (`[0, n_samples // 2)`) gives a child at offset 0 of that length in
  samples; the recording keeps its length and its lock.

### Scores with a measure structure are locked

A score whose source states its measures states its length: the sum of the
measures' actual lengths (`MeasureMap.total_actual_length`). Every score
loader with measures passes one site that attaches them, and there the
timeline's length becomes the larger of that sum and the last event's end,
then the timeline is locked. The lengths are those the loaders gave before
the lock (measured before the change), so the lock alone is new:

* `Ms3Loader` on WoO 71's notes and measures TSVs, and on the measures TSV
  alone: 882 quarters, locked.
* `PartituraLoader` on WoO 71's MusicXML: 882 quarters, locked.
* `Music21Loader` and `PartituraLoader` on Chopin Op. 10 No. 3's MusicXML
  (`vienna_1x22`; WoO 71 does not load through music21, whose tuplet
  positions pass through a float): 83/2 quarters, locked.
* `MeasureMapLoader` on WoO 71's `.mm.json`: 882 quarters, locked.
* `VerovioLoader`: an MEI that Verovio expands (WoO 71's `.mei`) bypasses
  that site; the root's length is the end of the last rendered measure,
  equal to the rendered measure map's `total_actual_length` (1056 quarters:
  the expanded repeats), which is a length the measures state, so it is
  locked where the rendered measures are attached. An MEI without repeats
  (one movement, two 4/4 bars of one whole note each, written to
  `tmp_path`) passes the common site: 8 quarters, locked.
* **The lock bites on a score**: a note added past WoO 71's end (Ms3) is
  refused with `ValueError`, the length stays 882; with
  `allow_expansion=True` it is added and the length grows to its end.
* **A loaded score gives a child from a Region**: WoO 71 (Ms3) with a
  Region `[0, 12)` gives a child of length 12 at offset 0; the score keeps
  882 and its lock.
