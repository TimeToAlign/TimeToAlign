# Tabular Loader Tests

This directory contains comprehensive tests for the `timetoalign.loader.tabular` subpackage, validating the **vectorized** loading pipeline.

## Test Files

| File | Tests | Purpose |
|------|-------|---------|
| `test_tabular.py` | 11 | Core TabularLoader, CsvLoader, TsvLoader functionality |
| `test_vectorized.py` | 13 | Vectorized pipeline integration tests |
| `test_lab_loader.py` | 30 | `LabLoader` (.lab audio-region files) — see §LabLoader below |
| `test_correctness.py` | 11 | ZERO TOLERANCE validation with real specimens |
| `test_error_handling.py` | 15 | Graceful degradation and error message clarity |
| `test_struct_columns.py` | 21 | `Field`, `ComputedField`, `ConvertedField` unit tests and JSON-to-struct parsing helper |
| `test_solo_loader.py` | `SoloLoader` round-trip against the Chopin Nocturne ``.solo`` specimen — see §SoloLoader below |
| `test_skeleton_loader.py` | `SkeletonTableLoader` on the Anhalt chorale book's piece table and the NBA V/4 sample — see §SkeletonTableLoader below |
| `profile_vectorized.py` | - | Performance profiling script (not a test file) |

---

## Test Specimens

### Source/Provenance

Tests use specimens from `tests/data/score/` which are **gold standard** files from established music datasets:

| Specimen | Source | Format | Events | Description |
|----------|--------|--------|--------|-------------|
| `beethoven_woo71/WoO71.notes.tsv` | ms3 parser | ms3 TSV | 4,753 | Beethoven WoO 71 piano piece, all notes |
| `beethoven_woo71/WoO71.measures.tsv` | ms3 parser | ms3 TSV | 397 | Measure annotations for WoO 71 |
| `rachmaninoff_concerto2/.../notes.tsv` | ms3 parser | ms3 TSV | 14,315 | Rachmaninoff Piano Concerto No. 2, 1st mvt |
| `beethoven_woo71/original_file_before_cleaning.notes.tsv` | ms3 parser | ms3 TSV | 4,750 | Original uncleaned version |

### ms3 TSV Format

The ms3 (MuseScore 3) parser produces TSV files with the following columns:

```
mc  mn  quarterbeats  quarterbeats_all_endings  duration_qb  volta  mc_onset  mn_onset  timesig  staff  voice  duration  gracenote  nominal_duration  scalar  tied  tpc  midi  name  octave  chord_id
```

**Key columns for TabularLoader:**
- `quarterbeats`: Start coordinate as fraction strings ("0", "1/2", "3/4")
- `duration_qb`: Duration in quarter beats (float)
- `name`: Note name ("A4", "C#5", etc.)
- `midi`: MIDI note number (integer)

### Generated Test Data

Some tests use **dynamically generated temporary files** for isolation:

| Fixture | Format | Columns | Purpose |
|---------|--------|---------|---------|
| `csv_file` | CSV | id, start, end, event_type, name | Basic CSV with mixed instant/interval events |
| `tsv_file` | TSV | id, start, end, event_type, name | Same structure, tab-delimited |
| `minimal_csv` | CSV | start | Minimal file with only required column |

All generated test files use pytest's `tmp_path` fixture for automatic cleanup.
No manual `os.unlink()` or `tempfile.NamedTemporaryFile(delete=False)` patterns remain.

---

## Validation Logic

### Coordinate ranges are exact

`test_vectorized.py` asserts `coordinate_range()` endpoints with `==`, not
`pytest.approx`: the `np.linspace(0.1, 100.1, 10_000)` large-file case pins the
max at exactly `100.1` (NumPy's `linspace` sets the last sample to the `stop`
value, so it is the same IEEE-754 double), and the float-coordinate CSV pins
`[0.0, 4.75]` (both exactly representable). No approx assertions remain in this
file.

### Exact Coordinate Completion

A `duration_column` is completed as `end = start + duration` in the number
type the loader declares, and every computed cell carries both sides. In
`test_vectorized.py`: a fraction axis given a float duration (`7/2 + 0.75`)
gives the exact `17/4`; a seconds axis gives the decimal sums of the stored
doubles (their shortest decimals summed exactly, rounded once) as literals
(`1.234 + 1.484 == 2.718`, `2.718 + 0.382 == 3.1`, `0.001 + 123.456 ==
123.457`, where binary64 gives `123.45700000000001`) with every ratio the exact mirror of its
double (`Fraction(numerator, denominator) == Fraction(value)`, denominator
positive); a quarters axis whose operands' denominators multiply past `2⁶³`
(`1/(5·2⁴⁰) + (15·2³⁹ + 1)/(15·2³⁹)`) gives exactly `(3·2⁴⁰ + 1)/(3·2⁴⁰)`.
A duration a `column_specs` producer synthesises as number cells is taken
whole, each side in the role the axis's number type gives it: on seconds, a
sub-millisecond `0.000123` (whose mirror is capped at a `2⁶²` denominator, so
`float(mirror) != value`) keeps `duration == 0.000123` and gives `end ==
0.000123` from `start = 0` and `end == 1.5 + 0.000123` from `start = 1.5`
(the decimal sums, which binary64 gives here too). Reading the mirror as the number would store
`0.00012300000000000006`.

The how-to's configuration (a `TsvLoader` with `start_column =
"quarterbeats"` written as ratios, `duration_column = "duration_qb"` written
as decimals, a quarters/`fraction` axis, `midi`/`staff`/`voice` as `int`) runs
in `test_vectorized.py` on a five-row TSV written to `tmp_path`. Its starts
`0`, `1/2`, `0.7`, `1/3`, `3/2` and durations `1.0`, `0.5`, `0.2`, `0.25`,
`0.1` give the ends `1`, `1`, `16212958658533785/2⁵⁴`, `7/12` and
`57646075230342349/2⁵⁵` exactly: `0.7 + 0.2` cross-multiplies past `2⁶³`
and must still be exact. A sixth row `1129/12 + 0.1`, whose exact end has a
numerator past `2⁶³ − 1` in lowest terms, makes `load` raise a `ValueError`
whose whole message is asserted: it names the duration column, the axis
(`fraction`, `quarters`), the row (`row 5`), the operands and the result.

### Computed-field formulas read numeric literals as numbers

A `ComputedField` formula is a left-to-right chain of operands joined by
`+ - * /`, an operand being a column reference (`n`, `rect.x`) or a number.
`TestComputedFieldNumbers` checks that a number in a formula is that number
and never a column name, on the table `n = [3, 4]` (int64), `x = [1.0, 2.0]`
(double) and a struct column `rect = [{x: 10}, {x: 20}]`:

- `n * 2` gives `[6, 8]` as an int64 array: an integer literal is an
  integer, so it does not turn an integer column into doubles (the number
  type of the column survives the formula).
- `n / 2.5` gives `[1.2, 1.6]` and `n * 1.5` `[4.5, 6.0]`, double arrays: a
  decimal literal is a double.
- `2 * n` gives `[6, 8]`: a number may come first.
- `/` is PyArrow's `divide`, which divides integers as integers: `n / 2`
  gives `[1, 2]`, exactly as the column formula `n / m` over `m = [2, 2]`
  already did; a decimal literal (`n / 2.0`) divides in doubles.
- `rect.x - 1` gives `[9, 19]`: a struct path followed by a literal.
- The column references are read as before: `n * n` gives `[9, 16]`,
  `n + x` `[4.0, 6.0]`, and a column whose name starts with a digit
  (`2nd = [5, 6]`) is still a column: `2nd + n` gives `[8, 10]`.
- Operands and operators alternate, starting and ending with an operand.
  `n % 2`, `n % n`, `n 2`, `- n`, `n * * 2` and `n +` are refused with a
  `ValueError` naming the formula. `%` is no operator, and the tokenizer
  skips a character it does not know, so without this check `n % 2` would
  answer `n` itself, silently dropping the `2`; `n % n` did answer `n`
  before, and `- n`, `n +` and `n * * 2` failed with an `IndexError`. No
  formula of the documented syntax is affected.
- A formula without any column reference (`2`, `2 * 3`) names nothing to
  compute over and is refused with a `ValueError` naming the formula; it
  raised a `KeyError` (`Column '2' not found`) before, so no formula that
  worked changes its answer.

Before the fix the token pattern matched every digit run as a column name,
so `n * 2` raised `KeyError: "Column '2' not found ..."` and `n * 1.5`
`"Column '1' ..."`; the exact values above are what the arithmetic gives
and only a formula reading the literal as a number reaches them.

### How We Know the Parser is Correct

1. **EXACT COUNT VALIDATION**: Event counts are validated against the source file line counts minus header. For example:
   - `WoO71.notes.tsv` has 4,754 lines -> 4,753 events (EXACT)
   - `WoO71.measures.tsv` has 398 lines -> 397 events (EXACT)

2. **COORDINATE RANGE VALIDATION**: Start/end coordinates are validated against known musical structure:
   - First note starts at quarterbeat 0 (EXACT)
   - Coordinate range matches the piece length in quarter beats

3. **FRACTION ROUND-TRIP**: For fraction coordinates, we verify:
   ```python
   Fraction(numerator, denominator) == value  # Within float precision
   ```

4. **TEMPORAL TYPE INFERENCE**:
   - Events with valid `duration_qb` -> "interval"
   - Events with null `duration_qb` or null `quarterbeats` -> "instant"
   - Validated: all 4,753 events are intervals and none is an instant (EXACT, `test_correctness.py`; every row of the TSV has a `duration_qb`)

5. **ZERO ITERATION GUARANTEE**: Validated via monkey-patching:
   ```python
   pd.DataFrame.__iter__ = lambda self: raise AssertionError("ITERATION DETECTED!")
   ```

### ZERO TOLERANCE Validation Policy

Per the ZERO TOLERANCE validation policy, all tests use **EXACT** assertions:

```python
# CORRECT
assert len(loader.events) == 4753  # Exact count from gold standard

# WRONG - FORBIDDEN
assert len(loader.events) >= 4000  # Approximate count
assert len(loader.events) > 0      # "At least some events"
```

---

## Performance Benchmarks

### Profiling Results (2026-01-31)

| Specimen | Events | Load Time | Throughput | Zero-Iter |
|----------|--------|-----------|------------|-----------|
| WoO71.notes.tsv | 4,753 | 0.029s | 166,074/s | PASS |
| WoO71.measures.tsv | 397 | 0.008s | 49,966/s | PASS |
| Rachmaninoff.notes.tsv | 14,315 | 0.077s | 185,830/s | PASS |
| original_file_before_cleaning.notes.tsv | 4,750 | 0.029s | 161,816/s | PASS |

**Summary:**
- **Average throughput:** 140,921 events/sec
- **Target (20,000 events/sec):** ACHIEVED (7x over target)
- **Zero iteration:** ALL PASS

### Running the Profiler

```bash
cd timetoalign
python -m tests.loader.tabular.profile_vectorized
```

**Note:** The profiler loads specimens from `tests/data/score/` (same as the test suite).

See `PROFILING_REPORT.md` for full details.

---

## Known Limitations

## ms3 coverage ownership

The tabular package no longer owns an ms3 loader. The exact ms3 gold-vector
tests that remain here use a local `TsvLoader` subclass with explicit generic
column configuration; score-facet parsing and pitch enrichment are tested by
the score package's `Ms3Loader` suite.

### Configured TsvLoader

1. **Null start coordinates stay null**: If `quarterbeats` contains empty values, the fraction parser preserves those positions as null coordinate structs. The corresponding events are treated as instants when no valid interval endpoint can be computed.

2. **Sibling-file variants silently skip missing columns**: `column_specs` lookups against the source DataFrame return `None` when a named column is absent (a measures.tsv lacks the `staff` / `voice` / `chord_id` columns that notes.tsv carries).  Positional specs (integer source keys) are NOT skipped — a missing positional index is a hard `IndexError`.

3. **Fraction parsing requires specific format**: Accepts "num/den" strings or pure integers ("0", "1", "42"). Does NOT accept:
   - Decimal strings ("0.5")
   - Multiple slashes ("1/2/3")
   - Non-numeric strings ("invalid")

### CsvLoader / TsvLoader

1. **Delimiter must match file format**: Using CsvLoader on a TSV file (or vice versa) will fail with "column not found" error because the entire line becomes a single column.

2. **Empty files return empty EventData**: Loading a header-only file succeeds with 0 events (does not raise error).

---

## Discrepancies Between Loaders

### Configured TsvLoader vs Generic TsvLoader

| Aspect | Configured TsvLoader | TsvLoader |
|--------|-----------|-----------|
| Start column | `quarterbeats` | `start` |
| End column | Computed from `duration_qb` | `end` |
| Coordinate type | `NumberType.fraction` | `NumberType.float` |
| Time unit | `TimeUnit.quarters` | `TimeUnit.seconds` |
| Default event type | `"Note"` | `"Event"` |

The score package's `Ms3Loader` owns ms3 facet dispatch. Generic tabular users
can provide equivalent column mappings through `TsvLoader` configuration.

### Null Handling

| Scenario | Behavior |
|----------|----------|
| Null `quarterbeats` (start) | Preserved as a null coordinate; the event is instant when no endpoint is available |
| Null `duration_qb` (duration) | Event becomes "instant" (no end coordinate) |
| Null `end` column | Event becomes "instant" |

---

## Test Coverage Requirements

Each loader class requires **15+ tests** covering:

1. **Unit Tests (5+):** Happy path, empty input, single element, nulls, invalid format
2. **Integration Tests (3+):** Real specimen loading with EXACT counts
3. **Performance Tests (2+):** Small and large file benchmarks
4. **Error Handling Tests (3+):** Missing columns, malformed data, type mismatches
5. **Edge Case Tests (2+):** Mixed coordinate types, temporal type inference

Current coverage for `TabularLoader` family: **47 tests** (exceeds requirement)

---

## Running Tests

```bash
# Run all tabular tests
cd timetoalign
python -m pytest tests/loader/tabular/ -v

# Run only correctness tests
python -m pytest tests/loader/tabular/test_correctness.py -v

# Run only error handling tests
python -m pytest tests/loader/tabular/test_error_handling.py -v

# Run profiling (not a pytest test)
python -m tests.loader.tabular.profile_vectorized
```

---

## Adding New Tests

When adding tests for new specimens:

1. **Document provenance**: Add the specimen to the table above with source and expected event count
2. **Determine EXACT counts**: Count lines in file (`wc -l file.tsv`) and subtract 1 for header
3. **Use ZERO TOLERANCE assertions**: `assert len(events) == EXACT_COUNT`
4. **Update this README**: Add any new limitations or discrepancies discovered

When adding tests for new loaders:

1. Follow the test coverage requirements (15+ tests)
2. Profile with real specimens and document results
3. Add to the "Discrepancies Between Loaders" section if behavior differs

---

## LabLoader

### Specimens

Three synthetic tab-separated `.lab` files in
`tests/data/fixtures/lab/` (audio-region label files, `start<TAB>end<TAB>label`
per line, no header):

| Specimen | Events | Kind | Coordinate range |
|----------|--------|------|------------------|
| `regions.lab` | **6** | intervals (Intro, Verse, Chorus, Verse, Chorus, Outro) | `[0.0, 15.2]` |
| `beats.lab` | **6** | intervals all labelled `Beat` | `[0.0, 3.0]` |
| `instants.lab` | **4** | `start == end` events labelled `Downbeat` | `[0.0, 3.0]` |

### Validation logic (zero tolerance)

Event counts are **exact**, per the ZERO TOLERANCE policy — the loading smoke
tests assert `len(loader) == 6` / `6` / `4` (never `len(loader) > 0`), agreeing
with the dedicated `TestRegionsLab` / `TestBeatsLab` / `TestInstantsLab`
count assertions and with `test_from_file_convenience` (`== 6`). Coordinate
ranges are asserted as exact `Fraction`/float endpoints (`15.2`, `3.0`, `0.0`).
The default unit is `seconds` and the default event type is `Region`.

**Completed durations on a seconds axis.** The fixtures above hold values whose
ratios are small; real annotation files hold three-decimal seconds, whose
mirrors carry denominators up to `2⁶²` (`0.001`). `TestNonDyadicSeconds` writes the three
lines `0.000 1.234 N`, `1.234 2.718 C:maj`, `2.718 3.1 G:maj` under `tmp_path`
and loads them with `LabLoader.from_file`. For every row of `start`, `end` and
`duration`: `denominator > 0` and `Fraction(numerator, denominator) ==
Fraction(value)` exactly; the durations are the IEEE differences of the stored
doubles, as literals: `1.234`, `1.484`, `0.3820000000000001`.

## SoloLoader

### Specimen

`tests/data/performance_precision/Chopin Nocturne Op. 9 No. 2.solo` — a
header-less tab-separated file of 2494 lines (one note-on or note-off
event per line) produced by a performance-analysis tool.  Six columns:

| Index | Name             | Type         | Example  |
|-------|------------------|--------------|----------|
| 0     | `position`       | "M+frac"     | `1+3/8`  |
| 1     | `duration`       | rational     | `1/2`    |
| 2     | `channel`        | int          | `90`     |
| 3     | `midi_pitch`     | int          | `63`     |
| 4     | `velocity`       | int          | `80`     |
| 5     | `note_id`        | alphanumeric | `nwp1wrk`|

### Validation logic (decided in advance — document-before-implement)

1. **EXACT row count**: 2494 events, matching `wc -l` on the source.
2. **Sentinel rows asserted exactly**:
   - Row 0: `position == "0+11/8"`, `duration == "0/1"`, `channel == 90`,
     `midi_pitch == 70`, `velocity == 80`, `note_id == "n1b8xktz"`.
   - Row 1: `position == "1+0/1"`, `duration == "1/8"`, `midi_pitch == 70`,
     `note_id == "n1b8xktz"` (the note-off paired with row 0).
   - Row 12: `position == "1+3/8"`, `duration == "1/2"`, `midi_pitch == 58`,
     `velocity == 0`, `note_id == "n1fst1u3"` (a note-off pairing).
3. **`column_specs` shape decision**: the composite `position` column
   splits into two parts named `measure_number` (default name derived
   from `MeasureNumberField`'s class name minus the `Field` suffix in
   snake_case) and `mn_onset` (explicit `name="mn_onset"`).  The
   loader surfaces both at the top level of the EventData table so
   `start_column = "mn_onset"` resolves correctly.  The composite
   `position` column also remains as an opaque struct for users who
   need the original packing.
4. **Step 2 promotion**: `note_id` is decorated with `IdField`
   metadata and repacked into `{value: string}`. The file has no
   header, so the loader names its columns; the MIDI pitch is named
   `midi_pitch`, as every MIDI pitch column of the library, and stays a
   plain `int64` column (no `pitch` column exists): it is not repacked
   into a struct, since every EventData affords the `EnharmonicPitch`
   view over a `midi_pitch` integer.
5. **`get_field` round-trip**: `events.get_field(EnharmonicPitch)`
   returns an `EnharmonicPitchField` of length 2494, afforded over the
   integer; indexing into it yields `EnharmonicPitch` scalars (e.g.
   `[0] -> EnharmonicPitch(B♭4)` for MIDI 70).  `events.get_field(Id)[0]` yields
   `Id(value='n1b8xktz')`.
6. **The locator is the data row and the note's `note_id`**, the steps
   `row` and `key`: row 0 `row=0, key=n1b8xktz`, row 1 (its note-off, the
   same `note_id`) `row=1, key=n1b8xktz`, row 12 `row=12, key=n1fst1u3`;
   the 2494 locators
   are distinct although every `note_id` is written twice, because the
   row leads.
7. **Out-of-scope** (explicitly NOT asserted): the canonical `start`
   coordinate.  Measures are second-order time units; the loader
   currently routes `start_column = "mn_onset"` and consumers must
   reconcile measure-number into flat-quarter coordinates against a
   `MeasureMap` separately.

### Note type

A `.solo` row states a MIDI pitch, a velocity and a channel, no spelling: every row is a
`MidiNote`. `count_events_by_type()` is exactly `{"MidiNote": 2494}`, and
`get_field(MidiNote)` reads the channel of row 0 as the file states it (90).

### Composite-part naming convention

When the iterable form of `CompositeFieldParser(parts=[...])` is given
an unnamed entry that resolves to a paired SemanticField subclass
(e.g. `MeasureNumberField`), the resulting sub-field's default name is
the class name minus the `Field` suffix, snake-cased:
`MeasureNumberField` → `measure_number`.  When the resolved entry is a
DataField blueprint or a `FieldParser` instance with an explicit
`name=`, that name is used directly.  Otherwise the fallback is
`f"part_{i}"`.  This is exercised end-to-end in
`test_solo_loader.py` (the `position` column splits into
`measure_number` + `mn_onset`).

## SkeletonTableLoader

`SkeletonTableLoader` reads a skeleton table (an edition's parts, pages,
accolades and measures; rules in `timetoalign.timelines.skeleton`) from one
CSV or TSV file and hands it to `SkeletonTable.from_rows`. What the table
means is tested in `tests/timelines/skeleton/` (its README); the files read
here lie there too (`page_music.csv`, `skeleton_sample.tsv`, provenance in
its `SOURCE.md`). The loader's own tests prove what a file adds:

- **Column mapping.** The Anhalt chorale book's `page_music.csv` (columns
  `Title`, `page`, `accolades`, `anacrusis`) is read with
  `columns={"Title": "piece", "accolades": "acc", "anacrusis": None}`; the
  resulting table must be the keyed, sorted one the timeline README
  specifies (242 pieces; `110.` (66/4) directly before `109b.` (67/1),
  `154.` before `153b.`, `192b.` before `192a.`; pages 1–143; the seven
  implied pages 125, 129, 130, 135, 139, 141, 142 warning in that order;
  page 1 of three accolades, piece 1 the region [0, 2/3)); its skeleton's
  root states `meta` `{"skeleton": ["page", "accolade"]}`, and its pages
  are named by their bare numbers (`1` … `143`), its accolades by theirs
  (page 1: `1`, `2`, `3`).
- **Extra columns.** A column outside the table's is an extra column, never
  refused for it (the timeline README, §10). Read without `"anacrusis":
  None`, the Anhalt table keeps `anacrusis` on the accolade each row
  stands for: page 1 accolades 1, 2, 3 `"1"`, None, `"1"` and page 3 `"0"`,
  None, `"0"` (the second accolades implied), 242 values in all, 141 `"1"`
  and 101 `"0"` as the file counts them; without that column its full rows
  are those of the table read with it dropped; the skeleton's accolades of
  page 1 carry `meta` `{"anacrusis": "1"}`, `{}`, `{"anacrusis": "1"}`.
  `meta_levels` is passed to the table: a TSV `pdf_page page acc mn ts` /
  `1 227 1 1 3/4` / `  2 3` / `2 228 1 5` read with `{"pdf_page": "page"}`
  is the table `SkeletonTable.from_rows` makes of the same rows, its five
  full rows carrying `"1"` four times (page 227) and `"2"` once. A reserved
  column (`nominal`) is refused with the table's message.
- **Cells as the `csv` module reads them.** The quoted title of No. 74 holds
  a literal backslash-n and a run of blanks; it must come back verbatim
  (`74. Herr Jesu Christ, mein's Lebens Licht.\n\      O Jesu Christ,`).
- **Separator and encoding.** A `.tsv` file is tab-separated (the NBA
  sample, whose measure map of No. 16 totals 88 quarters); another
  separator is given by `sep`; a byte order mark is not part of the first
  column's name (a `;`-separated file starting with one reads `page`, `acc`,
  `piece`).
- **Rows no longer than the header.** A row with more cells than the
  header names columns is refused, naming the file, the row (counted as the
  table counts them, blank lines left out) and its line: the lines
  `page,acc,piece` / `1,1,A` / (blank) / `1,3,B,EXTRA` give `b.csv: row 2
  (line 4) has 4 cells, but the header names 3 columns`. A shorter row reads
  its missing cells as blank: `page,acc,piece` / `1,1,A` / `,3` is accolades
  1–3 of page 1, all of piece A.
- **Declared levels.** `load(path, levels=…)` reads the columns of those
  levels: the file `page<TAB>line` / `1<TAB>1` / `<TAB>3` / `2<TAB>0` /
  `3<TAB>2` read with the levels page > line (the timeline README, §7 (i))
  is that table (equal to `SkeletonTable.from_rows` of the same rows and
  levels; pages 1, 1, 1, 2, 3, 3 with lines 1, 2, 3, 0, 1, 2). A column of
  the default levels outside them is an extra column like any other: the
  file `page<TAB>acc` / `1<TAB>1` read with those levels is one page whose
  full row writes `acc` `"1"` and whose timeline carries `meta` `{"acc":
  "1"}`.
- **One file per loader**, refused by the shared single-source rule.
- **IDs from the source.** Two fresh loaders of one file give the table the
  same root ID (`clt_…`), minted from the loader's minter; the skeleton the
  loader builds has that ID, and its measure maps' rows begin with it. A
  `uid` given to `create_timeline` is refused (`SkeletonTableLoader.
  create_timeline() takes no uid: the root's ID is the table's timeline_id,
  '<that ID>'; give the ID to load(..., timeline_id=...)`), so the skeleton
  and its maps can never disagree.
- **A given root ID survives an edit.** A minted root ID follows the file's
  content, so a corrected title renames every ID of the skeleton and breaks
  every citation of one; `load(path, timeline_id=…)` fixes it instead. The
  proof is a pair of files that differ in one title only: a TSV of two
  pages written to `tmp_path` (`page 1, acc 1, piece Chorale, mn 1, ts
  2/4` / `mn 4, flow :|` / `acc 2, piece Hymn, mn 1, ts 3/4` / `page 2,
  acc 1, mn 3`) and the same file with `Chorale` respelled `Choral`.
  Without `timeline_id` the two give different root IDs (both `clt_…`):
  the defect being fixed. Read with `timeline_id="book"`, each gives a
  table whose `timeline_id` is `"book"`, a root `book` and the pages
  `book_p1`, `book_p2`; the thirteen timeline IDs of each skeleton (root,
  pages, accolades `book_p1_a1`, `book_p1_a2`, `book_p2_a1`, measures
  `book_p1_a1_m1` … `book_p2_a1_m1`) are the same set, its two regions
  (named `Chorale` or `Choral`, and `Hymn`) the same IDs in the same order,
  so the respelled piece keeps its region's ID, and its two flow-control
  elements (the repeat's jump and its section break) the same set of IDs.
  The `uid` refusal names the given ID: `… timeline_id, 'book'; give the
  ID to load(..., timeline_id=...)`.
- **Warnings at the caller.** The implied-page warning of the Anhalt table
  is issued at the frame calling `load` (its `filename` is the test file),
  not inside the loader.
- **Round trip.** The Anhalt table's compressed rows (pinned: the first four)
  rebuild the same table without a warning, and its skeleton reads back to
  it. A table's compressed rows written to a file read back to it: the
  table `page 1, acc 1, piece A, mn 1, ts 4/4` / `acc 2, mn 3` / `mn 4`
  (the timeline README, §6), its `to_rows()` written with `csv.DictWriter`
  to a TSV file of the columns `SkeletonTable.columns_of()`, is read back
  equal, four measures (the last row writes `mn 4`; an empty row would be
  skipped as blank and lose measure 4).
