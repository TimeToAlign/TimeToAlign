# Storage Tests

This directory contains tests for `timetoalign.storage`, the PyArrow-backed
event storage layer (`EventData`, `EventStore` and its subclasses).

## Fraction Fidelity Validation

Interval completion is checked with exact rational expectations. Tests cover
both row-oriented `from_dicts` construction and the vectorized `from_arrays`
path, including addition and subtraction results such as `7/2 + 3/4 = 17/4`.

Every non-null coordinate cell carries the number on **both** sides of the
struct — a float64 and an integer ratio — so the tests assert both, plus the
agreement between them. There is no longer any such thing as a "null pair
signals float": which side is authoritative is declared once in the field's
`number_type` metadata, so a computed `duration` in a float-typed column has a
float canonical side and an exact dyadic mirror, and one in a fraction-typed
column has the reverse. Asserting only the side a caller happens to read would
miss a cell whose two halves disagree.

### Interval completion runs in the axis's number type

Completion fills `duration = end − start` where a row has no duration (or the
policy recomputes it) and `end = start + duration` where it has no end; the
tabular loader's `duration_column` takes the second form. A row without a
`start` is not completed. The arithmetic runs in the number type the table
declares and nowhere else. An exact axis (`int`, `fraction`) computes on its
ratios with arithmetic that cannot overflow. A float axis is decimal-exact,
because a stated decimal stays that decimal: `end` is `start` shifted by
`duration` with the offset step (the shortest round-trip decimals of the two
doubles summed exactly, rounded once), and `duration` is its inverse, the
double with the shortest decimal that `start` adds onto `end` again. A
registry keeps `start` and `duration` and recomputes `end` by the same step,
so a stated `end` survives a write and a read. Each result is mirrored once.
What proves it, in `test_events.py` (`TestIntervalCompletion`):

- **The struct invariant on every completed cell.** For every completed cell:
  `denominator > 0`; on a float axis `Fraction(numerator, denominator) ==
  Fraction(value)` exactly (the ratio is the exact mirror of the stored
  double, never a ratio computed beside it); on an exact axis `value ==
  float(Fraction(numerator, denominator))`.
- **Float axes give the decimal result.** Seconds with three decimals, the
  shape of every real annotation file: the completed `value` is the decimal
  difference or sum, stated as a literal, on both construction paths, where
  binary64 arithmetic on the doubles gives another double:
  `3.1 - 2.718 == 0.382` (binary `0.3820000000000001`),
  `123.457 - 0.001 == 123.456` (binary `123.45599999999999`),
  `54.028 - 3.404 == 50.624` (binary `50.623999999999995`, the BPSD event
  whose stated end was lost), `0.3 - 0.1 == 0.2` (binary
  `0.19999999999999998`); and back, `0.1 + 0.2 == 0.3` (binary
  `0.30000000000000004`), `3.404 + 50.624 == 54.028`, `2.718 + 0.382 ==
  3.1`, `0.001 + 123.456 == 123.457`. The completed end of every duration
  completed from an end is that end again. Two rows span magnitudes
  (`1.5 - 0.003 == 1.497`, `123.457 - 0.001`): the exact difference of their
  dyadic mirrors needs more than 53 bits, so a completion that computed on
  the ratios would store a ratio that is not the mirror of its double or
  fail on a numerator past int64; the ratio is the mirror of the double.
- **No double adds onto the end.** `start = 2.38`, `end =
  58.980630276635665` (17 significant digits): no double `d` has `2.38 + d`
  rounding onto that end. Completion still gives a value, the decimal-exact
  difference rounded once, `duration == 56.60063027663566`, and the end
  computed back from it is `58.98063027663566`, one rounding from the
  stated end. Pinned on both paths, so the limit is tested, not only stated.
- **An event scalar ends where its row does.** `Event.end` (the scalar a
  package's `resolve` returns) takes the same step: an `Event` at seconds
  `3.404` lasting `50.624` ends at `54.028`, one at `0.1` lasting `0.2` at
  `0.3`; on quarters (`fraction`) `7/2` lasting `3/4` ends at `17/4`.
- **Scale.** 10,000 rows of three-decimal seconds (seeded generator, ends
  rounded to three decimals too): zero cells with a non-positive
  denominator, every ratio the mirror of its value, every value equal to
  the decimal difference computed independently with Python's `Decimal` on
  the shortest decimals of the two doubles (`float(Decimal(repr(end)) -
  Decimal(repr(start)))`), the completed end from each start and completed
  duration equal to the stated end, and `to_parquet` / `from_parquet` return
  identical cells. The column path computes column-wise; the oracle is
  per-row decimal arithmetic outside the library.
- **Exact axes beyond int64 cross-products.** On quarters, `end =
  (3·2⁴⁰ + 1)/(3·2⁴⁰)` and `start = 1/(5·2⁴⁰)`:
  the denominators' product is past `2⁶³`, the result is not:
  `duration == Fraction(15·2³⁹ + 1, 15·2³⁹)` exactly, both directions (`end`
  from `start + duration` gives back the `end`). On ticks (`int`) the result is
  the integer difference / sum with denominator 1.
- **Consistency is decided in the axis's number type.** A row stating `start`,
  `end` and `duration` is consistent when `duration == end − start`. On an
  exact axis the test is exact, so a near miss no float tolerance would see is
  caught: on quarters, `start = 0`, `end = 1/3`, `duration = 1/3 + 1/2⁴⁰`
  (a twelve-digit decimal duration beside an exact end has this shape). Under
  `warn` the stored duration is `1/3` and one warning names the row; under
  `strict` construction raises `Interval inconsistency`; under `prefer_end`
  the duration is `1/3` without a warning; under `prefer_duration` the
  duration stays `1/3 + 1/2⁴⁰` and `end` becomes `1/3 + 1/2⁴⁰`. Every case runs
  on both paths with the same cells. On ticks the same holds for `start = 0`,
  `end = 4`, `duration = 3` (`strict` raises, `warn` stores `4`). On a float
  axis the comparison is a float comparison within `1e-9`: seconds `start =
  0.1`, `end = 0.3`, `duration = 0.2` (whose double difference is
  `0.19999999999999998`) is consistent under `strict` and keeps `0.2`.
- **Exact axes compute exactly on both paths.** The column path computes an
  `int` or `fraction` axis on integers, never on doubles, and no
  intermediate product can overflow. Ticks `start = 2⁵³ + 1`, `end = 2⁵³ + 4`
  give `duration = 3` on both paths, and `start = 1`, `duration = 2⁵³ − 1`
  give `end = 2⁵³` (numerator `9007199254740992`). On quarters, float ends
  and starts whose exact dyadic ratios cross-multiply past `2⁶³`
  (`end = 0.3`, `start = 0.1`; `end = 0.9`, `start = 0.7`) give the exact
  durations `7205759403792793/2⁵⁵` and `1801439850948199/2⁵³` on both paths,
  with the floats `0.19999999999999998` and `0.20000000000000007` — no
  tolerance, no rounded difference. Only a result whose lowest terms do not
  fit int64 is refused: quarters `start = [0, 1129/12]`,
  `duration = [1, 0.1]` through `from_arrays` raises a `ValueError` whose
  whole message is asserted — it names the computation and the axis
  (`Completing the events' end on a fraction axis`), the row (`row 1`, the
  row of the table, not of the rows being completed), the operands and the
  reduced result.
- **One rule for both construction paths.** The same rows through `from_dicts`
  (row path) and `from_arrays` (column path) give identical `end` and
  `duration` cells, on float, int and fraction axes.
- **The tabular loader.** Covered in `tests/loader/tabular/README.md`
  (LabLoader) and `test_struct_columns.py`.

The interval-normalisation regression also checks the explicit temporal type:
an instant row may have a populated `start` coordinate, but its `end` and
`duration` cells remain null — genuinely null rows are the only place a null
sub-field appears. Interval rows still receive both coordinates, and their
generated pairs are checked with Fraction arithmetic. This is the same
vectorized path used while assembling merged score tables.

`EventData.from_dicts` also normalizes integer-valued float ratio members in
canonical coordinate-shaped dictionaries to Arrow `int64` children. This
applies to both base coordinates and carried extra coordinate structs, so the
library does not reproduce the legacy float-member representation it accepts
when reading older artifacts. Fractional float ratio members remain invalid.

A cell that carries only a `value` — hand-built, or written before both sides
were mandatory — still decodes: the float side is the only place the number
lives, and its own exact ratio is the honest answer. Tests cover that path
explicitly, because it is what keeps older artifacts and hand-written fixtures
readable without reintroducing the guess-from-the-row habit.

That read tolerance is only safe while nothing in the library *writes* a
partial cell — otherwise a writer bug would emit them indefinitely and the
tolerant reader would absorb them in silence. So the invariant is asserted on
the writing side too: `tests/core/test_number_storage.py` walks the builder's
output across every representation and input shape and asserts no non-null row
has a null member, and does the same for `Coordinate.to_dict()` /
`Duration.to_dict()`. Tolerance on read, strictness on write.

## Test Files

### `test_events.py` - `EventData.create_timeline()`

`EventData.create_timeline()` selects the concrete timeline class from the
data unit and number type, places the selected rows directly on that timeline,
and applies EventData filters before assignment. The tests pin the logical
timeline class and the exact unfiltered and filtered event counts.

### `test_events.py` - A measure's volta is carried as stated

A table carries a measure's `volta` in two columns, so that a number and a
list stay apart: `volta` (`int64`) holds the number, `volta_list`
(`list<int64>`) the list of a bracket stating several passes. Rows giving
`volta` as `2`, `[1, 3]`, `[1]` and `None` make the columns `[2, None,
None, None]` and `[None, [1, 3], [1], None]`. Both columns have their type
whether a table's rows hold a value or none, so a table whose rows state no
bracket joins one whose rows do: extended by a table holding `[1, 3]`, a
table of one row without bracket reads `[None, [1, 3]]` in `volta_list`.
A table without the list column reads as before: `volta` alone, an
`int64` column of `[None, 2]` (the type `tests/timelines/test_groups.py`
pins).

### `test_events.py` - `EventData.column_values()`

**Purpose:** Documents and validates the public, decoded column-read
affordance that lets callers outside `timetoalign.storage` read a column's
values without reaching into `EventData`'s private `_table`.

**Contract:**

- `column_values(name, *, default=None)` returns one plain Python value per
  event (row), in row order.
- A **rational-shaped** column -- the canonical coordinate struct
  `{value, numerator, denominator}` used by `start`, `end`, `duration`, and
  any extra field sharing that shape -- decodes to an exact `Fraction` via
  `timetoalign.core.struct_to_rational`.
- Integer-valued float ratio members from earlier persisted artifacts decode
  losslessly, including through `to_dataframe()`; fractional members raise
  rather than being rounded.
- When a row's struct carries no exact ratio (missing or non-integral
  `numerator`/`denominator`), the float `value` member is used instead,
  wrapped in a `Fraction`.
- A **null coordinate struct cell** yields `default`.
- Every other (non rational-shaped) column type is returned via
  `to_pylist()` unchanged -- ints, strings, bools, lists pass through
  as-is, including `None` for a null cell (`default` does not apply here;
  it only substitutes for a null coordinate struct or an absent column).
- When `name` is not a column of the table at all, the method returns
  `[default] * len(self)` rather than raising `KeyError`.

**Test Categories:**
- **Rational decoding**: a `duration` column with exact numerator/
  denominator decodes to the exact `Fraction`, not a rounded float.
- **Fallback decoding**: a coordinate struct with only `value` populated
  (no numerator/denominator) falls back to `Fraction(value)`.
- **Null coordinate handling**: a null coordinate-struct cell yields the
  caller-supplied `default`.
- **Null plain-column handling**: a null cell in a non-coordinate column
  passes through as `None`, unaffected by `default`.
- **Missing column**: requesting an absent column name returns a
  `default`-filled list sized to the event count, not an exception.
- **Plain passthrough**: non-coordinate columns (e.g. `event_type`) are
  returned unchanged from `to_pylist()`.

### `test_events.py` - `EventData.head()`

**Purpose:** Validates the pandas-style leading-row preview returned by
`EventData.head()`.

**Contract:**

- `head(n=5)` returns the first `n` events as a pandas DataFrame, using the
  same coordinate conversion as `to_dataframe()` (native numbers, not raw
  struct dicts).
- `n` larger than the event count returns every event; `n <= 0` returns an
  empty frame.
- `head(n)` equals the leading `n` rows of `to_dataframe()` (checked with
  `pandas.testing.assert_frame_equal`).

**Test Categories:**
- **Default arity**: `head()` returns exactly five rows.
- **Explicit arity**: `head(n)` returns `n` rows with exact `Fraction`
  coordinates.
- **Over-count / non-positive `n`**: saturates to the full table / yields
  an empty frame.
- **Conversion equivalence**: `head(n)` matches `to_dataframe().head(n)`.
- **Numeric rendering**: coordinate columns decode to `Fraction`, never
  raw struct dicts.

### `test_events.py` - Minted event IDs, Projections as rows and the declared `projection_of` column

**Purpose:** Every path that builds an `EventData` mints a missing event ID
through `mint_event_ids`, which draws from the library's random-ID minter
(`core/ids.py::IdMinter`), a Projection object stands for its event row, and
a Projection's reference column is typed by declaration rather than by the
rows of one batch.

**Contract and what proves it** (`TestMintedIds`). A minted ID is only
proven by the minter that drew it, so each expected ID below is computed by
an `IdMinter` of the same seed in the order the contract states, never
typed from a run: a test that restated the output of the function under
test would prove nothing.

- `mint_event_ids(event_types, minter)` (public, also exported from
  `timetoalign.storage`, the same function) mints one ID per type: the
  prefix is the event type in lower case (`event` for a missing or empty
  type), the suffix drawn from *minter*, one batch per prefix in the order
  of each prefix's first row, the rows of a prefix in row order. So
  `["Note", "Projection", "Note", None, ""]` with `IdMinter(5)` gives the
  first two IDs of a second `IdMinter(5)` (minted under `note`) for rows 0
  and 2, its third (`projection`) for row 1, and its fourth and fifth
  (`event`) for rows 3 and 4. Without a minter the IDs come from the content
  minter of the event types: two calls with equal types in one test give
  distinct IDs, and after `reset_content_minters()` the first call's IDs
  again (the process replays).
- `EventData.from_dicts` and `from_arrays` keep a given ID and mint the
  missing ones: with `seed=3`, the rows without an ID hold exactly the IDs
  `mint_event_ids` draws from `IdMinter(3)` for their event types, in row
  order of the missing rows; with `minter=` they continue that minter's
  counter (a loader's one minter: the second table starts where the first
  stopped); two calls with one seed give equal tables; two calls without
  either give distinct IDs. `from_arrays` mints both for an absent `id`
  column and for a null in a given one. `from_dataframe` passes `seed=` on.
  Giving both `seed` and `minter` raises `TypeError`. No table built by a
  constructor holds a null ID.
- `EventData.from_dicts` takes a `Projection` object, alone or in the list
  beside dicts, as its event row: `Projection(start=Coordinate(2, samples),
  duration=Duration(3, samples), projection_of=EventReference(clt_6, x1),
  id=p1)` and a Note dict with the ID `n1` give the IDs `p1`, `n1`, the event type
  `Projection`, the cells `{2.0, 2, 1}` and `{3.0, 3, 1}` and the reference
  as its two values; a Projection given its ID keeps it. A position given as
  a `Coordinate` in the table's unit is written in the table's number type
  (`Coordinate(1.5, quarters)` on a fraction table: the cell `{1.5, 3, 2}`);
  one in another unit is refused with a message pointing to a timeline,
  which converts.
- A batch whose rows hold `projection_of` only as `None` still has the
  column typed `struct<timeline_id: string, event_id: string>` with the
  `EventReferenceField` field type in its metadata, so `extend` with a batch
  holding a reference concatenates and the column reads `[None,
  {"timeline_id": "clt_6", "event_id": "x1azmn68"}]`.

### `test_events.py` - `EventData.from_dataframe()` refuses a non-string column label

**Purpose:** a table's column names are strings, so a DataFrame whose column
labels are not all strings cannot become an `EventData`. It was refused deep
in PyArrow with `TypeError: expected bytes, int found`, a message that names
neither the cause nor the label; it is now refused before any row is read,
with a `TypeError` (the same exception type) naming the offending labels.

**Contract and what proves it** (`TestFromDataFrameLabels`):

- `{"start": [0.0], 1: [2], 2.5: [3]}` raises `TypeError` with exactly
  `Column labels must be strings: [1, 2.5]` (every non-string label, in
  column order; `start` is not named).
- `{"start": [0.0], "x": [2]}` still builds: one row, the column `x` reads
  `[2]` (the check refuses only non-string labels).
- An empty DataFrame with an integer label still gives an empty `EventData`
  (no row to read, so nothing is refused; this answer is unchanged).

### `test_events.py` - Boxes as rows and the declared shape columns

**Purpose:** A `Box` stands for its event row as a Projection does, and its
two shape columns, `bounding_box` and `quadrilateral`, are typed by
declaration and written on the table's axis, as the coordinate columns are,
so a shape is never converted or rounded on its way into a table.

**Contract and what proves it** (`TestBoxRows`):

- `EventData.from_dicts([Box.from_shape(m1, origin=1221,
  id="m1").to_event_row()], pixels, int)` (the DMOS measure of
  `tests/core/README.md`) holds the columns `bounding_box` (one null row)
  and `quadrilateral`, typed exactly `BoundingBoxField.pa_schema` and
  `QuadrilateralField.pa_schema`, their metadata declaring the field type,
  `pixels` and `int`; `get_field(Quadrilateral)[0] == m1`, and the
  `start` and `duration` cells are `{0.0, 0, 1}` and `{940.0, 940, 1}`.
- A row whose shape is in another unit or written in another number type
  than the table's is refused whole, before any table is made (where a
  position would be re-expressed in the table's number type, a shape is
  not: geometry is never rounded): a row holding the `pixels` measure on a
  `css_pixels` float table, `The event's quadrilateral is in pixels as
  int, the events are in css_pixels as float; a shape is never converted
  onto the events' axis.`; a Box of fractions on a `user_units` float
  table, `The event's bounding_box is in user_units as fraction, the
  events are in user_units as float; a shape is never converted onto the
  events' axis.`
- **The two columns are a Box's.** Design: in a timeline's events,
  `bounding_box` and `quadrilateral` are declared columns holding a Box's
  shape; a Box row leaves the other one null. So a row of another event
  type giving either is refused with a message the library composes,
  naming the column and the event type, never a raw `ArrowTypeError`: a
  Note giving `bounding_box` `{"x": 1, "y": 2, "width": 3, "height": 4}`,
  `"left"` or a `BoundingBox` scalar, `An event of type 'Note' gives
  bounding_box: the columns bounding_box and quadrilateral hold the shape
  of a Box and belong to Box events only.` (A Note row giving neither is
  unchanged; every other test of this file adds such rows.) What would show
  it broken: a pyarrow conversion error reaching the caller, or a shape
  column accepted on a Note. A row without `event_type` giving
  `bounding_box` is named as such, never as a type `'None'`: `An event
  without an event type gives bounding_box: ...` (the same sentence after
  the subject).
- **A Box's shape is a shape or its memory cell.** A Box row's
  `bounding_box` given as the dict form `{"x": 1, "y": 2, "width": 3,
  "height": 4}` is refused, `A Box's bounding_box is a BoundingBox, not
  {'x': 1, 'y': 2, 'width': 3, 'height': 4}. Read a dict form with
  BoundingBox.from_dict.`; the rows of a table holding a Box, read back
  (`list(data)`, memory cells) and given to `from_dicts` again, give an
  equal table (the internal paths that rebuild rows, such as a parent's
  `get_events` over its children, rely on it).
- **A memory cell passes the rule a shape's numbers pass.** Design: every
  number enters a shape as given, never rounded (on an `int` axis only
  whole numbers, on a `fraction` axis exact ratios), and the package writes
  each number once, on the side its number type names. A memory cell has
  two sides, so a cell taken as it stands could hold a number the axis
  cannot hold (the third `1/3` on `pixels`, `int`) or two numbers (float
  side 46.0, ratio 47/1); both would be accepted in memory and written
  otherwise (the package writes the numerator of an int: `1`, `47`). So a
  cell is read as the shape it states, each number on the side the axis
  reads (the ratio on `int`/`fraction`, the float on `float`) and handed to
  the shape's constructor, the one entry of every number into a shape; its
  cells are then the shape's. Proved on `rect_h2` (`x` 385, `width` 139,
  `height` 20, cells `{385.0, 385, 1}` ...) on a `pixels` `int` table:
  - `y` the cell `{1/3, 1, 3}`: refused with exactly the message
    `BoundingBox.from_xywh(385, Fraction(1, 3), 139, 20, unit="pixels")`
    raises, `A shape's y is 1/3, which pixels as int cannot hold exactly:
    geometry is never rounded.` (one rule, one sentence, whichever form
    the number came in);
  - `y` the cell `{46.0, 47, 1}`: refused, `Box 'a': its bounding_box.y is
    the cell {'value': 46.0, 'numerator': 47, 'denominator': 1}, whose
    sides hold two numbers (46.0 and 47/1); a cell holds one number on
    both sides.`; a corner of a quadrilateral is named by its path: the DMOS
    measure `m1` with `top_left.x` `{1221.0, 1222, 1}`, `Box 'm1': its
    quadrilateral.top_left.x is the cell {'value': 1221.0, 'numerator':
    1222, 'denominator': 1}, whose sides hold two numbers (1221.0 and
    1222/1); ...`;
  - the thirds box `(1/3, 0, 2/3, 1)` on a `user_units` `fraction` table,
    its `x` given as `{1/3, 2, 6}` (one value in another spelling): accepted,
    the table equal to the one `from_dicts` makes of the Box scalar (`x`
    held `{1/3, 1, 3}`).
  What would show it broken: a refusal naming the cell's decoder instead of
  the shape's rule, or an accepted cell whose table differs from the
  scalar's.
- **A Box row states no axis of its own.** A Box lies on its timeline's
  axis, which its registry row names; a shape given as a scalar is checked
  against the table's axis (above), and nothing else of a Box row is read
  as an axis.
- The shape leaves are reduced at the doors like every coordinate cell: on
  a `user_units` table written as fractions, a quadrilateral corner `x`
  cell stating `2442/2` is held as `1221/1` after `EventData(table)`, the
  column's metadata kept.

### `test_events.py` - An event type's field, composed from the table's columns

**Purpose:** An event table holds each event as one row whose properties
are spread over its columns (a Box's `id`, `start`, `duration`,
`bounding_box`, `quadrilateral`). `get_field(<event type>)` (the scalar or
its paired Field class, the call that reads any scalar back) gives the
events of that type as a field: one row per table row, the event where the
row's `event_type` is the type's name, null elsewhere, each number read on
the table's axis. One mechanism serves every event type whose data the
table holds: every property the scalar requires is a column (for a scalar
requiring none, every property is), an optional property whose column is
absent being null (`Box`, `Projection`, `Event`, `Note`, `ScoreNote`, a
`Tempo` stating `bpm`; not a `Beat` without `index`, nor a `Measure` row
without the measure's columns: `tests/timelines/README.md`, "A field only
where the table holds the type's data"); nothing in it names a type.

**What proves it** (`TestEventTypeFields`; the shapes of
`tests/core/README.md`):

- **Row-aligned, typed, exact.** A table of three rows (`from_dicts`, on
  `user_units` as `fraction`): the thirds Box (`(1/3, 0, 2/3, 1)`, `start`
  1/3, `duration` 2/3), a Note at 0 lasting 1, a Projection at 1/2.
  `get_field(Box)` is a `BoxField` named `box`, on `user_units` and
  `fraction`, `[box, None, None]` with `box` equal to the Box added and
  its `start.value` the `Fraction(1, 3)`; `get_field(Projection)` is a
  `ProjectionField` `[None, None, projection]`, the Projection's start
  `Fraction(1, 2)` on `user_units`. A float table (`css_pixels`, the box
  `(1.5, 0, 2.5, 1)`) gives `start.value` the float `1.5`, never a ratio.
  What would show it broken: a field shorter than the table (the rows of
  another type dropped, so index `i` no longer names row `i`), a number
  in another number type than the table's, or a Box whose shape is
  rounded.
- **One field, every spelling of the call.** `get_field(BoxField)` and
  `get_field(Box, name="box")` return the same object as `get_field(Box)`
  (the field cache), and `has_field(BoxField)` is `True`.
- **No rows of the type: no field, as before.** On a table without a Box
  row `has_field(BoxField)` is `False` and `get_field(Box)` raises the
  `KeyError` every class without a matching column raises (`No field
  matching 'BoxField' found in table. Available columns: [...]`).
- **A type keeping a property outside its struct is composed too**: the
  next section.

### `test_events.py` - A Note's field: the pitch from its own column, a Note on its subtypes' rows

**Purpose:** A Note is read back by the call that reads every event type,
`get_field(Note)`, though its pitch is represented once, in a column of its
own (`specific_pitch` on a spelled score, the `midi_pitch` number every MIDI
pitch column of the library holds, ms3's `midi`), which `NoteField`'s struct
leaves out. One rule, stated for fields in general: a property the field's
struct leaves out is read from the columns holding a field of the
property's type (each arm of its annotation with a paired field, by every
discovery strategy: declared, stated in the column's metadata or shape, or
afforded over a raw column), whatever the column's name. Where the scalar
names the columns it reads the property from, per type (a Note:
`specific_pitch` for a spelling, `midi_pitch` or ms3's `midi` for a MIDI
pitch), a column of one of those names rides in the composed struct under
its own name, and a field of the type under another name rides under the
type's first name (`specific_pitch`, `midi_pitch`), so the scalar's
`from_row` reads it; it never displaces a column of the name read. The
stored table still holds the pitch once. A raw number no field declares
and the table does not afford is no such column, whatever its name (an
int `pitch` is not read as a MIDI pitch: that would be a guess). Such a property
needs a representing column whether the scalar requires it or not: a table
of Notes without one states its pitches in a form the scalar cannot read
(a pitch name string, a spelling split over raw columns) or not at all,
and gives no field, as before the composition existed; read as Notes, every
one of its notes would come back a rest. `Note` is an abstract event
type: no loader types a row by its name, every loader names the concrete
type its source states (`ScoreNote`, `MidiNote`), and `get_field(Note)`
takes the rows of every subtype, found through the class hierarchy. A row
typed by the abstract name is never read as one of its subtypes (no
`ScoreNote` or `MidiNote` on a row typed `Note`); a concrete base's rows
are read as a subtype's when the table states every property the subtype
adds, read as the field's types; nothing in the
rule names a type.

**What proves it** (`TestANoteField`):

- **The pitch from its own column, the positions on the table's axis.** A
  `seconds`/`float` table of three rows (`from_dicts`): a Note at 0.5
  lasting 0.25 with `midi_pitch` 60, a Rest at 0.75, a Note
  at 1.0 lasting 0.5 with `midi_pitch` 62. `get_field(Note)` is a
  `NoteField` on `seconds`/`float`, `[Note(0.5, end 0.75, duration 0.25,
  EnharmonicPitch(60)), None, Note(1.0, end 1.5, duration 0.5,
  EnharmonicPitch(62))]`, every position a `float` in `seconds` (a reader
  assuming quarters gives `quarters`; one that dropped the pitch gives
  rests). The table's columns are the same before and after the call (no
  second pitch column is stored), the field's struct holds `midi_pitch`
  once, after the Note's members.
- **No column the scalar reads a pitch from: no field.** Each table below
  answers `get_field(Note)` with the `KeyError` every field the table
  cannot give raises (`No field matching 'NoteField' found in table.
  Available columns: [...]`), followed by the sentence saying where a Note
  reads its pitch (``. A Note reads its pitch from `specific_pitch`,
  `midi_pitch` or `midi`, or from a column declared as `SpecificPitchField`
  or `EnharmonicPitchField`.``; the message is compared whole), and
  `has_field(NoteField)` with `False`: the three-row table of the previous section
  (its Note row has no pitch column at all); one Note row whose `pitch` is
  the name string `"E♭5"` (as the EEP note files state it); one Note row
  with a bare `midi` integer on a base `EventData`, which declares no view
  of a `midi` column (only a score's `NoteEventData` does); one Note row
  spelling its pitch in raw `step`, `octave` and `actual_accidental`
  columns; one Note row whose `pitch` is the integer 63 (an undeclared
  number is no MIDI pitch). What would show it broken: a `NoteField` whose
  items are all rests. The same row with `midi_pitch` the integer 63 gives
  `[Note(..., EnharmonicPitch(63))]`, as does `midi_pitch` the struct
  `{midi_number: 63}`, and as does `pitch` the struct `{midi_number: 63}`:
  `from_dicts` states that column an `EnharmonicPitchField` in its
  metadata, so it is a field of the pitch's type and the Note reads it under
  any name. The corpus tables these shapes come
  from are read in `tests/timelines/README.md`, "A field only where the
  table holds the type's data".
- **A ScoreNote on its rows, a Note on the same.** A `quarters`/`fraction`
  table of one ScoreNote row (start 0, duration 1/2, `midi_pitch` 60,
  `staff` 1, `voice` 2): `get_field(ScoreNote)` is a `ScoreNoteField`
  holding `ScoreNote(..., voice=2, staff=1)`; `get_field(Note)` on the same
  table the plain `Note` (staff and voice not read, as `from_row` ignores
  the columns a type does not declare): a reader of the literal name `Note`
  would give no field.
- **A row typed `Note` is no subtype's.** The same row typed `Note`, given
  `staff` 1, `voice` 2, `channel` 0 and `track` 1 (every member both
  subtypes add): `get_field(ScoreNote)` and `get_field(MidiNote)` answer as
  `get_field` answers for any field the table cannot give (`KeyError` `No
  field matching 'ScoreNoteField' found in table. ...`, the same for
  `'MidiNoteField'`, `has_field` `False`), while `get_field(Note)` reads the
  note: no row written before the concrete types is read as one of them.
- **Text identifiers are no ScoreNote's numbers.** A ScoreNote row whose
  `staff` and `voice` are text identifiers (`"P1_staff1"`, as IEEE 1599
  writes them: they do not cast to the integer members) gives no
  `ScoreNoteField` (the same `KeyError`), while `get_field(Note)` reads the
  note.
- **A base type's row is no subtype's event.** A table holding one
  `Event` row (`Event(id="e", start=0, duration=1)`, its shape columns
  null): `get_field(Box)` raises the `KeyError`; a Box adds a shape, which
  the row does not state.

### `test_events.py` - One axis per table: number type kept, cells reduced

**Purpose:** An `EventData` reads every cell in its one unit and number type,
and holds one spelling of each value, whatever way its rows came in.

**Contract and what proves it** (`TestOneAxisPerTable`):

- **A further coordinate column keeps its number type through Parquet.**
  `from_arrays` given a coordinate column outside the schema (`onset`,
  holding `1/3` on a `fraction` quarters table) wrote only `{unit}` beside
  it, so after `to_parquet` / `from_parquet` its `CoordinateField` declared
  `float` and read `0.3333333333333333`. It is now written by the builder
  that writes the base columns (unit and number type in the metadata blob):
  the blob reads `{"unit": "quarters", "number_type": "fraction", "version":
  1}`, the same as `start`'s, and the field read back declares `fraction` and
  holds `Fraction(1, 3)`. A file
  written before, whose column carries only the bare `unit` key, still reads
  as before (`float`, `0.3333333333333333`): that branch is the reader's
  fallback, asserted on a table written with the old metadata by hand.
- **`concat` keeps every row's number type; the cast is on request**
  (`TestJoiningKeepsNumberTypes`). A join never converts a value: tables of
  one axis give a table of that axis as they stand (no `timeline_id`
  column, the inputs unchanged); tables of different axes give a table
  spanning them, each row keyed by its timeline in the dictionary-encoded
  column `timeline_id` (a table standing alone that lies on no timeline by
  its axis, `<quarters fraction>`, `<quarters float>`) and read in that
  key's unit and number type, which the table maps once per key in memory.
  What proves it is the cells, read member by member, and the rows each
  number type selects (`filter(include_number_types=)`), for each
  direction:
  - a `fraction` quarters table (`a` at `[1/3, 2/3)`) joined by a `float`
    one (`b` at `0.1` lasting `0.2`, an instant `c` at `0.5`): every cell of
    the result equals the cell of the table it came from, member for member
    (`b`'s start stays the float cell `0.1`, not the fraction
    `3602879701896397/36028797018963968`), the keys are `<quarters
    fraction>`, `<quarters float>`, `<quarters float>`, the `fraction` rows
    are `a`, the `float` rows `b`, `c`, and the two inputs keep 1 and 2 rows;
  - the old re-expressions are now the cast, `to_number_type`, with the old
    values: on that join, `to_number_type("fraction")` gives `b`'s start
    `3602879701896397/36028797018963968` (`Fraction(0.1)`), its duration
    `3602879701896397/18014398509481984` (`Fraction(0.2)`), its end their
    exact sum `10808639105689191/36028797018963968` (`Fraction(0.1) +
    Fraction(0.2)`, not `Fraction(0.1 + 0.2)`: start and duration are the
    stored pair of an event and the end is derived from them, so a row cast
    onto an exact type ends at its start plus its duration, exactly), `c` an
    instant at `1/2`, every coordinate field and every row `fraction`; the
    `float` table joined by the `fraction` one, cast to `float`, gives `a`'s
    cells `0.3333333333333333` and `0.6666666666666666`, each mirrored by
    its double's exact ratio (`6004799503160661/18014398509481984`); an
    `int` table joined by `fraction` rows `[5/2, 7/2)` and `[3/2, 9/2)` and a
    `float` row `[2.5, 3.5)` keeps them as stated (`5/2`, `3/2`, `2.5`, the
    rows of each type selected by each type) and, cast to `int`, gives
    start and duration nearest with ties to the even neighbour and the end
    their sum: `5/2` → start 2, duration 1, end 3; `3/2` → start 2,
    duration 3, end 5; `2.5` → start 2, duration 1, end 3, every
    `denominator` 1; a `fraction` table joined by `int` rows, cast to
    `fraction`, keeps them as `n/1`. A row already of the target type is
    kept as it is (`a`, `x`).
  - a table of another unit joins on its own axis (`<seconds float>`), its
    cell `1.0` unchanged: the join's single-unit contract is lifted.
  - `to_number_type(..., columns=[...])` on a table standing alone casts
    the columns named and declares the type on them only (`start`
    `fraction`, `end` and `duration` `float`, the table `float`); on a
    table spanning timelines, whose rows read every coordinate column in
    their timeline's type, a partial cast is refused naming the columns it
    would leave out.
  - `filter(include_number_types=)` on a table standing alone is all or
    nothing: its declared type keeps every row, another none.
  A timeline is one axis: the factory refuses stores of two number types
  instead of casting them, and a timeline takes no table spanning axes
  (`tests/timelines/test_factory.py`, `TestStoresOfTwoNumberTypes`;
  `tests/storage/test_registry.py`, `TestRefusals`).
- **Bounds of `filter`** (`TestFilterBounds`). An exact bound (`int`,
  `Fraction`) compares exactly on an `int` or `fraction` table; a bound
  written as a float compares as a key with the float side of the cells, so
  `min_coord=0.1` keeps a start at `1/10` on a `fraction` table and
  `min_coord=10.5` on an `int` table keeps a start at 11 and leaves out one
  at 10. An infinite float bound is an ordinary double: `max_coord=inf`
  keeps every row and `min_coord=inf` none, on `float`, `fraction` and
  `int` tables alike. NaN names no position and is refused (`NaN names no
  position: it compares with no cell`) rather than answering an empty
  table nobody asked for.
- **Further fields of `filter`** (`TestFilterFields`). A keyword beside the
  named criteria is an exact match on a field. On a base `EventData` of two
  Notes `n1` (pitch 60) and `n2` (pitch 62), whose class declares no
  `pitch`, `filter(pitch=62)` keeps `n2` only: the table's column is a
  field. A field the class declares that the table lacks holds no value, so
  no row is kept: an `AnnotationEventData` of one Harmony `h1` without its
  `subtype` column, `filter(subtype="Harmony")`, keeps none. A field that is
  neither is refused, never passed over: `filter(colour="red")` raises
  `KeyError` (`No field 'colour' to filter events by. Available fields:
  ['id', 'name', 'temporal_type', 'event_type', 'start', 'end', 'duration',
  'pitch']`). What would show it broken: a criterion that keeps every row
  because its name was not recognised.
- **Cells are reduced on entry.** A ratio stated as `2/4` is accepted and
  held as `1/2` at every door that takes whole cells: `EventData(table)`,
  `EventData.from_parquet`; `concat` joins tables that entered
  through those doors, so their rows stay reduced without a second pass. Each is
  asserted on the cells read back (`(1, 2)`, never `(2, 4)`), never by
  refusing the input. A table whose `start` cells spell one value three
  ways, `2/4`, `4/8` and `1/2`, holds three equal cells after entry, and
  `to_parquet` writes `(1, 2)` three times: the bytes on disk are the
  reduced spelling, read with `pyarrow.parquet` directly, not through the
  library. The defect this closes, end to end: a Projection at `2/4` in a
  Parquet file, read with `from_parquet` and placed on a timeline, then
  `add_projections` of the same Projection at `1/2`, gave a second
  Projection (`projection_2`), since Projections are matched by their cells;
  now it is the same Projection (the ID the first call gave, one event).
- **Cells are reduced at the doors only** (`TestReducedAtTheDoorsOnly`). A
  table derived from tables already held (rows selected by `filter` or
  `where`, tables joined by `concat`, a column retyped, a
  timeline's own copy, the rows `get_events` rebuilds from a timeline and
  its children) holds cells that were reduced when they entered, so
  reducing them again costs a pass over every coordinate column and changes
  nothing. The proof counts the calls of the one reducing function,
  `storage.events._in_lowest_terms`, replaced for the test by a counting
  wrapper around it: `EventData(table)` and `EventData.from_parquet` call it
  once each (the doors); `filter`, `concat`, a timeline made
  by `create_timeline`, and `get_events(temporal_type=, event_type=,
  min_coord=, max_coord=)` on a flat timeline and on a parent with a child
  call it zero times. A table of no rows is not given to it at all, as it
  holds no cell to reduce (a new timeline starts with one). The results are
  asserted too (IDs and the reduced
  cells), so a path that skipped the reduction and then returned wrong rows
  would not pass on the count alone; the reduction tests above pass
  unmodified, which is what shows the doors still reduce.

### `test_registry.py` - The event registry: root positions, local events, views

**Purpose:** The events of a family of timelines (a root and every
descendant, one unit and one number type) are held by the root's
`EventRegistry` (`storage/registry.py`): one registry row per event, its
position on the **root's** axis, and per timeline its events in its **own**
coordinates (`Timeline.events`). Both are read back, and agree, on every
number type the plan states; everything a ruling refuses is refused before
anything changes, and a refusal leaves the family as it was (its rows, its
events and its parses).

**The family** (`_family()`, used throughout): a `fraction` quarters root
`clt_root` (length 8) holding the Beat `r1` at `1/2`; a child `clt_a`
(length 4) holding the Beats `a1` at `1/3` and `a2` at `0`, added in that
order, which first takes a grandchild `clt_g` (length 2) at offset 1 holding
the Note `g1` at `1/4` lasting `1/2` with `pitch` 60; `clt_a` then joins the
root at offset 2, and a child `clt_b` (length 4) holding the Beat `b1` at
`1/10` joins at 4.

**Contract and what proves it:**

- **Root storage** (`TestRootPositions`). The root's registry view holds
  its 5 events in the columns of `REGISTRY_SCHEMA` (`id`, `kind`,
  `location`, `timeline_id`, `unit`, `number_type`, `start`, `duration`,
  `parse_id`, `locator`, `projection_of`, TimeToShare's Registry columns
  in their order and types: no `name`, which is an event's content, no
  `vanished_in`, which the format no longer has, `locator` a
  `list<struct<name: string, value: string>>`), the timelines in
  joining order, each timeline's rows in the order they came: IDs `r1`,
  `a1`, `a2`, `g1`, `b1`; kinds `Beat`, `Beat`, `Beat`, `Note`, `Beat`;
  timelines `clt_root`, `clt_a`, `clt_a`, `clt_g`, `clt_b`; every `unit`
  `quarters`, every `number_type` `fraction`. The starts, as exact ratios of
  the cells, are the root's: `1/2`, `7/3` (`2 + 1/3`), `2`, `13/4` (`1/4 + 1
  + 2`), `41/10`; durations null but `g1`'s `1/2`. A child's place is a
  `Segment` row of its parent, held by the family for the timelines and
  shown by no view: the family's own table (`_family.table()`) holds 8 rows,
  `r1`, `clt_a`, `clt_b`, `a1`, `a2`, `clt_g`, `g1`, `b1`, the Segments at
  `2`, `4`, `3` lasting `4`, `4`, `2`. Every event row names one parse,
  the family's tool parse (parser `timetoalign`, the library's version,
  no source); a `Segment` row names none (`parse_id` null);
  `location`, `locator` and `projection_of` (a Projection's alone) are
  null. An event stating no event
  type (`{"id": "z1", "start": 1}` added to a root) is of kind `Event`, the
  `Event` base's (the column is never null), its own `event_type` left as
  held (null).
- **Local positions derived, exact for int and fraction.** The timelines
  read their own events locally: `clt_a`'s starts `1/3`, `0`, `1` (its
  Segment row for `clt_g`), `clt_g`'s `1/4`, `clt_b`'s `1/10`; on a ticks
  root (`int`) with a child at 7 holding an event at 3, the registry start
  is `10` (an `int` cell, denominator 1) and the child's own start `3`.
  Read from a package (`add_rows`): a `fraction` root with a child at 2 and
  no events takes a registry row `p1` (a Note at `5/2` lasting `1/2`) and
  the content `{id: p1, pitch: 62}`: the child's events read `p1` at `1/2`,
  ending at `1`, lasting `1/2`, an `interval` `Note` with `pitch` 62; on the
  root's axis the row stays at `5/2`. On a ticks root the row at `10` gives
  the child at 7 the start `3`.
- **A name is content, never a registry column** (`TestRootPositions`).
  An event added with `name` "C4" (a Note `n1` at 0 on a quarters root)
  gives a registry row without a `name` column (the view's columns are
  `REGISTRY_SCHEMA`'s), and `content("Note")` holds `id` `n1`, `name`
  "C4". Read from a package, the name comes from the content: the
  registry row `p1` with the content `{id: p1, name: "D4", pitch: 62}`
  gives the child's event `p1` the name "D4"; a row whose content holds
  no name (`{id: p1, pitch: 62}`) gives the name null. What would show it
  broken: a `name` column in the registry, a name lost on reading, or a
  name read from anywhere but the content.
- **Rows read from a package keep their order.** Registry rows `n1` (a Note,
  locator `row=1`), `b1` (a Beat, `row=2`), `n2` (a Note, `row=3`) at `1`,
  `2`, `3`, with the contents `{n1: 60, n2: 64}` (pitch) and `{b1: 1}`
  (strength), taken by `add_rows` (not registered): the timeline's events
  read `n1`, `b1`, `n2`, as its registry rows do, though the kinds' contents
  are read kind by kind. A second run of the same source (another parse)
  giving `row=1` with pitch 61 and `row=3` with pitch 65 updates it: `b1`
  (not found again) is removed from the registry and from the events,
  which both read `n1`, `n2`, pitches `61`, `65`. (A locator `row=1` is the
  list of one step `{name: row, value: "1"}`; this README writes a locator
  as its steps `name=value`, joined by `, `.)
- **The float case: positions shifted by the decimal step, child ends the
  format's double sum** (`TestTheFloatCase`). On a `float` axis a position
  carried onto a parent (adding the offset) reads both doubles as their
  shortest round-trip decimals, adds them exactly and rounds once to the
  nearest double. Carried back (subtracting the offset) it is the inverse
  of that addition: of all doubles the addition carries back onto the root
  position, the one with the shortest decimal (the shortest preimage; a
  value no addition gives is carried to the decimal-exact difference). So
  a rewrite keeps every registry value (write(read(R)) == R), and a
  position comes back as written whenever it is the shortest preimage of
  its sum: always where the decimal sum has at most 15 significant digits,
  and for most short decimals under 17-digit offsets. A
  child's end on its parent is not a carried position: it follows the
  format's rule, the binary64 double sum of offset and length (exact on
  `int` and `fraction` axes), as `tests/timelines/README.md` pins it. What
  proves the rule is the values a binary addition cannot give, and a
  package written, read and written again with unchanged registry values:
  - built in code, a `float` seconds root with a child at offset `0.2`
    holding an event at `0.1`: the registry holds `0.3` (binary64 gives
    `0.30000000000000004`), the child its own `0.1`. A registry row read
    from a package at `0.3` for that child gives the child `0.1` (binary64
    gives `0.09999999999999998`), the root's `0.3` kept.
  - **The package round trip** (`AlignmentBundle.to_file(...,
    events=True)`, then `from_file`): a root (length 20) with a child
    `cpt_c` at `0.2` holding `f1` at `0.1`, which holds a grandchild
    `cpt_g` at `0.7` holding `g1` at `0.45519` (the start MTD0807 lost to
    binary arithmetic). The written registry table (the file the
    manifest's `Registry` resource names, `tables/registry.parquet`)
    holds `f1` at
    exactly `0.3` and `g1` at exactly `1.35519` (`0.45519 + 0.7 + 0.2`,
    one step at a time), and the timelines read back hold `f1` at `0.1`
    (beside `cpt_c`'s Segment row for `cpt_g` at `0.7`) and `g1` at
    `0.45519`, exactly. **The stored offsets never move**: the
    manifest's `offset` of `cpt_c` and of `cpt_g` is the JSON number
    `0.2` and `0.7` on writing, the timelines read back hold the offsets
    `0.2` and `0.7`, and writing the read bundle again gives the same two
    JSON numbers: an offset is written as given and never summed with
    another into a stored value.
  - **The timeline API agrees with the registry** on that family, built in
    code: the bundle's MatchStamp at `g1`'s local start `0.45519` on
    `cpt_g` names `1.15519` on `cpt_c` and `1.35519` on the root, the
    registry row's start, and a registry filter whose lower bound is
    `IdCoordinate(0.45519, "seconds", "cpt_g")` (`min_coord`, moved onto
    the root by the same steps) keeps `g1`, while one at `0.4552` drops
    it. (A bound one double above `0.45519` is `0.45519000000000005`, 17
    digits: past the guarantee, its steps land on `1.35519` as well.)
  - **A rewrite keeps every registry value** with a 17-digit offset: a
    root (length 200) holding `cpt_c` at `76.70371459980326` (a page offset
    of this shape is in `tests/timelines/test_manifest.py`) with `s1` at
    `99700/44100` (`2.2607709750566896`, a sample position) and `s2` at
    `27.253`, and `cpt_c` holding `cpt_g` at `3.639` with `g1` at
    `8.925260770975056`. The first package's registry holds `s1`
    `78.96448557485995`, `s2` `103.95671459980326`, `g1`
    `89.26797537077832`; read back, `cpt_c` holds `s1` at
    `2.26077097505669` (the 17-digit sum kept fewer digits than the sample
    position had: its shortest preimage comes back) and `s2` at `27.253`,
    `cpt_g` holds `g1` at `8.92526077097506`; the package written from the
    read bundle holds the same `start` and `duration` cells in every row.
    (Read as the decimal difference alone, `8.925260770975056` at
    `3.639` drifted: held at `12.564260770975055`, read back as
    `8.925260770975054`, rewritten as `12.564260770975054`.)
  - **The original comes back where it is the shortest preimage**: a
    registry row read from a package at `86.9649954648526` for a child at
    `59.711995464852606` gives the child `27.253` (the decimal difference
    alone gives `27.252999999999993`, binary64 too), the root's value kept.
  - **The documented limit, past 15 significant digits.** A local
    position `0.30000000000000004` (computed noise) at offset `0.2` is held
    at `0.5` on the root and reads back `0.3`, not the value it was: the
    decimal sum `0.50000000000000004` has 17 digits, its nearest double is
    `0.5`, and `0.3` is its shortest preimage. The test pins both numbers
    so the guarantee's boundary is tested, not just stated.
  - **A stated interval end survives the package round trip.** A float
    seconds root `db84` (no length) holding a LocalKey stated by `start =
    3.404`, `end = 54.028`: in memory and after `to_file(...,
    serialization="json", events=True)` and `AlignmentBundle.from_file`,
    the event's `start` is `3.404`, its `end` exactly `54.028` and its
    `duration` `50.624`, and the registry table written holds `duration`
    `50.624`. A registry keeps start and duration and recomputes the end,
    so a duration completed as the binary difference (`50.623999999999995`)
    read back as the end `54.02799999999999`: the expectations are the
    decimals as stated, compared with `==`. The same holds with a float
    child at offset `0.644` (length `777.135`) beside the event, and for
    the same event held by that child (held on the root at `4.048`
    lasting `50.624`, in memory and in the registry table written, read
    back on the child as `3.404` to `54.028`). On a
    `fraction` quarters
    root, a Note at `7/2` lasting `3/4` reads back ending at `17/4` with
    the same cells: exact axes are unchanged.
  - Int and fraction axes are untouched: the exact family above
    (`TestRootPositions`, `TestColumnWise`) and the ticks root read back
    from a package (`test_rows_read_from_a_package_on_an_int_axis`) keep
    their values and cells unchanged.
- **The child shift is column-wise** (`TestColumnWise`). With the per-row
  shift of `core/time.py` (`shift_coordinate`, which `get_event` uses)
  replaced by a function that raises, the root's registry rows and
  `get_events()` over its children are built all the same and give the
  starts above (`get_events` names each row's holder in `source_timeline`:
  null for `r1`, `clt_a` for `a1`, `a2`, `clt_g` for `g1`, `clt_b` for
  `b1`, its starts `1/2`, `7/3`, `2`, `13/4`, `41/10`).
- **Views and counts** (`TestViews`). A view reads when asked, so it
  follows the rows: `clt_a.registry` (itself and its descendants) reads
  `a1`, `a2`, `g1`, and after `a3` is added to `clt_a`, the same view object
  also `a3` (`a1`, `a2`, `a3`, `g1`). `filter(kinds="Beat")` gives `r1`,
  `a1`, `a2`, `b1`; chained with `filter(within="clt_a")` (the unified
  filter parameter naming a set of timelines), `a1`, `a2`;
  `filter(min_coord=2, max_coord=4)` (the root's axis, start inclusive, end
  exclusive) `a1`, `a2`, `g1`. **A bound's unit selects the families in that
  unit**: a bound in seconds keeps no row of the quarters family (no row
  lies at a position of another unit; nothing is refused); over a bundle
  of the root and a `seconds` timeline holding `o1` at `1.0`,
  `filter(min_coord=Coordinate(1, quarters))` reads the quarters rows from 1
  on (`a1`, `a2`, `g1`, `b1`) and no seconds row, and
  `filter(min_coord=Coordinate(1.0, seconds))` reads `o1` only. **An
  `IdCoordinate` bound lies on the timeline it names**, moved onto that
  timeline's root by its ancestors' offsets, and keeps rows of that family
  only: `min_coord=IdCoordinate(1/3, quarters, "clt_a")` (root `7/3`)
  keeps `a1`, `g1`, `b1`; `min_coord=IdCoordinate(1, quarters, "clt_g")`
  (root `4`, `1 + 1 + 2`) keeps `b1`; `max_coord=IdCoordinate(1/3,
  quarters, "clt_a")` keeps `r1`, `a2`; on the bundle,
  `min_coord=IdCoordinate(0, quarters, "clt_a")` keeps no seconds row, and
  one naming a timeline no family holds (`clt_nowhere`) keeps no row.
  `counts()` gives one row per kind, sorted: `Beat` 4, `Note` 1 (the total
  `len(registry)`, 5); `counts("timeline_id")` `clt_a` 2, `clt_b` 1,
  `clt_g` 1, `clt_root` 1; a registry column it does not count by
  (`start`, `locator`) is refused as one (`KeyError`, `The registry column
  'start' cannot be counted by: it holds no string per row`), an unknown
  one as unknown (`No registry column 'pitch' to count by`), both naming
  the columns counted by: `id`, `kind`, `location`, `timeline_id`,
  `unit`, `number_type`, `parse_id`; neither the numbers nor `locator`, a
  list of steps, nor `projection_of`, a struct, are counted by). `EventRegistry.concat` keeps each row
  once, in its family's order: `concat(clt_a.registry,
  root.registry.filter(kinds="Note"))` reads `a1`, `a2`, `g1`. A bundle's
  registry concatenates its families': with the root and the `seconds`
  timeline it reads the 5 rows then `o1`, whose `unit` is `seconds` and
  `number_type` `float`. **A group's registry is its members and their
  descendants**: a group of `clt_a` and the seconds timeline reads `a1`,
  `a2`, `g1`, `o1`, never the root's `r1` or the sibling's `b1`.
  `content("Note")` is the Note's own columns keyed by `id`: `id` `g1`,
  `pitch` 60, no position, type or registry column (a name, where an
  event holds one, is content too); `content("Beat",
  ids=["a1"])` the one column `id`, `a1`; `content("Beat")` reads `r1`,
  `a1`, `a2`, `b1` in the view's order. `parses` lists the tool
  parse once.
- **The tool parse only where an event names it.** A root with a
  child at 1 whose one event comes from a source file (an
  `Parse.of_source`) lists that parse only: the child's place, a
  `Segment` row, names no parse, so the family makes no tool
  parse for it.
- **Tables span timelines** (`TestTablesSpanTimelines`, T136–T138 for
  tables standing alone). A timeline's events lie on its timeline: `b1`'s
  events (`fraction` quarters) joined with the seconds timeline's (`float`)
  key their rows by their timelines, the column `timeline_id` reading
  `clt_b`, `audio`, each row in its own number type (`b1`'s start the exact
  `1/10`, `o1`'s the float `1.0`); `filter(include_number_types={float})`
  keeps `o1`. A timeline is one axis, so such a table joins no timeline: a
  table spanning `fraction` and `float` quarters added to `clt_a` is
  refused (`the rows of timeline 'clt_a' lie on its axis, quarters in
  fraction; these lie on quarters in float and quarters in fraction`),
  nothing added; cast to `fraction` (`to_number_type`), every row on the
  timeline's axis, it joins: its rows are added and the timeline's events
  hold no `timeline_id` column. `get_events(include_number_types=)` is all
  or nothing on a timeline: `{fraction}` keeps the root's 5 events,
  `{float}` none.
- **Merge on attach** (`TestMergeOnAttach`). A view of `clt_a` taken
  before it joins the root reads `a1` at `1/3` and `g1` at `5/4` (its own
  family's root, `clt_a`); after the join the same view reads them at `7/3`
  and `13/4`, shifted once onto the new root, and every event row of the
  merged family names the root's tool parse (the child's tool
  parse is dropped, its rows renamed to the root's), `parses`
  one. A root of no events taking such a child adopts the child's tool
  parse. Rows added to a child after it joined are shifted likewise
  (`a3` at `2` on `clt_a` is `4` on the root).
- **The writers' read** (`TestWritten`). `written()` over the family of
  `_family()` with a user's `Segment` event `s1` (an event of kind
  `Segment` whose ID names no timeline) added to `clt_b` at 1: its rows are
  every row of the family but the three recording a child's place (the
  `Segment` rows `clt_a`, `clt_g`, `clt_b`), in the family's order, `r1`,
  `a1`, `a2`, `g1`, `b1`, `s1`, each naming the family's tool parse
  (`s1` too, which names none in memory) and lying on the root's axis
  (`1/2`, `7/3`, `2`, `13/4`, `41/10`, `5`); its contents are keyed
  `(timeline, kind)`, the family's timelines in order and a timeline's
  kinds sorted: `(clt_root, Beat)`, `(clt_a, Beat)`, `(clt_g, Note)`,
  `(clt_b, Beat)`, `(clt_b, Segment)`, each `id` first then the columns in
  which one of its events holds a value, no position or type
  (`(clt_g, Note)` is `id` `g1`, `pitch` 60; `(clt_a, Beat)` the one column
  `id`, `a1`, `a2`); its parses the tool parse alone; its one
  family `clt_root` on quarters in `fraction`, the timelines `clt_root`,
  `clt_a`, `clt_g`, `clt_b`, and `family_of("clt_g")` that family (an
  unknown timeline `KeyError`, naming the available ones).
  `written("Note")` keeps `g1` and `(clt_g, Note)` only. A view of
  `clt_a` writes the same rows: a package holds a family whole. A
  bundle of the root and the seconds timeline writes both families, the
  seconds one after (`o1`, `audio` on seconds in `float`).
- **Update by locator** (`TestUpdate`). A timeline holds three events of
  one source file (a `Parse.of_source` of a file of the bytes `abc`,
  SHA-256 `ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad`)
  with the locators `measure=0`, `measure=1`, `measure=2` (`n1` at 0, `n2`
  at 1, `n3` at 2, pitch 60, 62, 64), the column `locator` moved into the
  registry rows as lists of steps (the events hold none). A second run over
  the file (another `Parse` of the same source) gives `measure=0` with
  pitch 61, `measure=2` at `5/2` and a new `measure=3` at 3, under IDs of
  its own (`x0`, `x2`, `x3`): the rows read `n1`, `n3`, `x3`: `n1` and `n3`
  keep their IDs and take the new content (pitch 61, start `5/2`) and the
  new parse; `n2`, no longer found, is removed from the registry and from
  the events, the format keeping no record of a row not found again; `x3`
  is added, naming the new parse. The update returns the timeline with
  the IDs of the events it removed, `{"clt_u": ["n2"]}`. A row of another
  source (a Beat `k1` made in code, the tool's parse) keeps its place and
  is never removed. Data without a `locator` column is refused (`an
  update matches rows by their locator: the rows give none (a column
  'locator')`).
- **Locators match step for step** (`TestUpdate`). Two locators are one
  where their steps are, name and value, in order, and nowhere else: over
  the three rows above, a second run giving `bar=0` (another name, the
  same value), `measure=1, beat=0` (one step more) and `measure=2` matches
  `n3` alone: `n1` and `n2` are removed, `x0` and `x1` added, the rows
  reading `n3`, `x0`, `x1`; the order of steps counts too (`row=1,
  key=a` and `key=a, row=1` are two locators of one parse, both
  admitted). A row of the source the first run gave no locator (`n0`,
  made with the same parse) is one no new row matches: the update removes
  it with `n1` and `n2`, returning `{"clt_u": ["n1", "n2", "n0"]}` (the
  order the timeline held them) and leaving `n3`, `x0`, `x1` (pitches 65,
  61, 63, every row of `parse_second`); a new row naming no locator is
  added as any new row.
- **A run giving a timeline no rows, and what an update removed**
  (`TestUpdate`). `timelines_of_source` names the timelines holding rows of
  a parse of a source: `["clt_u"]` for the file `abc` after the first run,
  `[]` for another file. `update(None, parse, timeline_id="clt_u")` (a
  run of the same source that gives `clt_u` no rows) removes `n1`, `n2`,
  `n3` and returns `{"clt_u": ["n1", "n2", "n3"]}`; the Beat `k1` made in
  code stays, the only row left, and `timelines_of_source` gives `[]`.
  `removed()` lists what updates removed and no timeline of the family
  holds again, by timeline: the three rows `(clt_u, n1)`, `(clt_u, n2)`,
  `(clt_u, n3)`; once an event `n2` is added again (`add_events`),
  `(clt_u, n1)` and `(clt_u, n3)` only. `update(None, ...)` without a
  timeline is refused (`an update from a run giving no rows names the
  timeline it updates (timeline_id)`), and so is one naming a timeline the
  registry does not hold (`the registry holds no timeline 'clt_x';
  nothing is updated`); nothing changes then.
- **Update through a view** (`TestUpdate`). `update(data, parse,
  timeline_id=None)` is taken by any view and returns the timeline it
  updates, mapped to the IDs it removed. A root `clt_root` with the child `clt_u` (at offset 2) whose
  rows `n1`, `n2`, `n3` the first run made: a second run (`m0` pitch 61,
  `m2` at `5/2`, the new `m3` at 3) through `root.registry`, naming no
  timeline, updates `clt_u` (the locators match its rows) and returns
  `{"clt_u": ["n2"]}`: `n1`, `n2`, `n3`, `x3` as above, `x3` at 3 on `clt_u`, 5 on the
  root. `update_target` answers the same without changing anything. The
  target is the timeline holding most of the matched rows: with a sibling
  `clt_v` holding rows of the same source under `m0` and `m1` and `clt_u`
  holding `m2` only, a run giving `m0`, `m1`, `m2` updates `clt_v`
  (`{"clt_v": []}`: `clt_u`'s row of the source is not touched). Rows
  of another source never match: a run of the bytes `xyz` (another file)
  giving `m0` matches none and, given `timeline_id="clt_u"`, adds its row to
  `clt_u` under its own ID (the fallback by ID, `{"clt_u": []}`); a run of
  a source whose rows no locator names falls back on the timeline holding
  most rows of that source (the first run's `n0`, `n1`, `n2` made without
  locators, a second run without locators and without a timeline:
  `{"clt_u": ["n0", "n1", "n2"]}`, the new rows added); without a timeline it is
  refused (`the rows of parse '<ID>' (<source>) match no timeline of
  the registry, by locator or by ID (None); nothing is updated`), nothing
  changed, and `update_target` answers None.
- **A locator names one event of its source** (`TestUpdate`). A second run
  giving `measure=0` to two new rows (`x1`, `x2`) is refused (`the locator
  'measure=0' is given to 2 events of parse 'parse_second'; a locator
  names one event of its source`), the timeline's three events as they
  were; adding a row `y1` with the locator `measure=0` of the first parse,
  which `n1` holds, is refused likewise (`... given to 2 events of parse
  'parse_first' ...`), and so are registry rows (`add_rows`) repeating a
  held pair; rows of another parse may take `measure=0`. A locator given
  as text (the string `measure:0`) is refused (`a locator is a list of
  steps, each a {name, value} struct of strings (...), not string`).
- **Parses** (`TestParses`). `Parse.of_source` reads the
  file's SHA-256, its `to_row()` / `from_row()` round trip gives an equal
  parse, its `parameters` canonical JSON text (`{"a":1,"b":[2]}` for
  `{"b": [2], "a": 1}`), and two runs over one file with one parser mint one
  ID. **The ID never depends on where the file lies**: the same bytes at two
  paths (`one/score.txt`, `two/copy.txt`) give one ID, with or without a
  `source` (the reference recorded; the path given, POSIX-spelled, when
  none): `source="score.txt"` is recorded as given. Equal parses hash
  alike (`hash(parse) == hash(parse.id)`, so a set holds them). A
  source without its digest is refused. **The log is the run's, never
  the parse's identity**: `parse_table` of a parse without a log has
  the columns of TimeToShare's `PARSE_SCHEMA` but the two optional
  ones (`log`, `log_url`), exactly the ten a table had before the format
  added them; of parses one of which carries `log` (and none
  `log_url`), the eleven with `log`; a row without the two columns
  reads them as None; the same parse with a log and a `log_url` keeps
  its ID, round-trips through `to_row()` / `from_row()` with both, and
  is the same run as the parse without them (`_without_run_columns` of both is
  equal). **A member of a ZIP archive is read in place**: the
  bytes `abc` as the member `inner/score.txt` of an archive written by the
  test give the digest of `abc` and the ID of the same bytes on disk
  (`one/score.txt`), and the recorded source is the member's `jar:` URI,
  `jar:<the archive's file URI>!/inner/score.txt` (the archive's URI by
  `Path.as_uri()`), unless a `source` is given; a member of an archive
  opened from a file object (`io.BytesIO` of its bytes), without a
  `source`, is refused (it has no URI) and with one is read.
- **A table carries its parses to the timeline made of it.** An
  `EventData` of two Notes naming `parse_id` `e1`'s ID with the
  locators `measure=0`, `measure=1`, carrying `e1` (`with_parses(e1)`), made a
  timeline by `create_timeline()`: the timeline's registry lists `e1` only,
  its rows name `e1` and hold the locators, its events hold neither column;
  `concat` of two tables carrying `e1` and `e2` carries `e1`, `e2`, each
  once. A row naming a parse the family neither holds nor is given
  (`parse_nowhere`) is refused (`the rows name the parse
  'parse_nowhere', which this family does not hold: give it with the
  rows (EventData.with_parses)`), whether through the factory or
  `add`, nothing added.
- **Rows read from a package, through a view** (`TestAddRows`).
  `add_rows` is taken by any view: rows joining a root `clt_p` (length 4)
  with a child `clt_pc` at 1 (length 2) and a seconds timeline `cpt_s`
  (length 1.0), through the bundle of both: `p1` (a Note on `clt_pc` at
  root `5/2`, duration `1/2`, pitch 62) and `o1` (an Onset on `cpt_s` at
  2.5) join their families, `clt_pc` reading `p1` at `3/2` with its pitch,
  `cpt_s` `o1` at 2.5. **Lengths are held as for rows a timeline adds**:
  `clt_pc` (locked, as a child is) holds its row's local end, `3/2 + 1/2 =
  2`, and stays 2; `cpt_s` (unlocked) grows from 1.0 to 2.5 (the instant's
  start); a root `clt_l` locked at length 2
  refuses a row ending at 3 (start `5/2`, duration `1/2`: `Adding content
  ending at 3 exceeds timeline length 2. Timeline is locked. Use
  allow_expansion=True to override.`), its registry unchanged. **A row the family states already is
  passed over**: the same `p1` given again (same timeline, kind, `start`
  and `duration` cells) leaves the registry as it was (one `p1`), while a
  `p1` at another start is refused as an ID held (`Event id 'p1' is already
  held by an event of timeline 'clt_pc'`). **Atomic over families**: rows of
  `cpt_s` then of `clt_p` where the `clt_p` row names a parse not
  given leave `cpt_s` without `o1`. A row naming a timeline no family of
  the view holds is refused (`KeyError`, naming the available timelines).
  The parses given are held by each family taking rows.
- **A Box read is checked against its shape** (`TestAddRows`). A Box row
  read for a graphical timeline (`seg_2`, the timeline at x 7 of its image)
  whose `start` is 1 while its shape's `x_min` is 385 is refused with the
  Box check's message (`Box 'rect_h2' starts at 1 on timeline 'seg_2', but
  its shape starts at x 385 and the timeline stands at x 7 of its image
  (meta["box"]): its start is 378.`), and the registry and the events are
  as before (no `rect_h2`); with `start` 378 it is read (`seg_2` holds
  `rect_h2`). A registry standing alone (no host timeline) holds no length
  and checks no Box.
- **Parses given with the rows a timeline adds** (`TestAddEvents`).
  `Timeline.add_events(rows, parses=[e1])` with two Notes naming
  `e1`'s ID and the locators `measure=0`, `measure=1`: the timeline's registry lists
  `e1`, its rows name it and hold the locators, its events hold neither
  column; a further parse `e2` given but named by no row is not held.
  Rows refused (the second call repeating `n1`) hold no parse given
  with them: `e3` given with the refused rows is not held after. A row
  naming a parse neither given nor held is refused (`the rows name
  the parse 'parse_nowhere', which this family does not hold:
  give it with the rows (EventData.with_parses)`).
- **A held parse takes the log of its run** (`TestRelog`).
  `EventRegistry.relog` merges into a parse a family holds one of its ID
  that differs in the run's columns only (`date`, `log`, `log_url`), by
  the rule two runs of one parse meet by (each message once, given the
  most times; the earlier date). What
  would break it: the family keeping the parse as first given (no log),
  a parse of another ID joining the family, or a parse of other content
  slipping in under a held ID. A timeline holding `e1` (no log) on its
  rows, relogged through its registry with `e1` carrying the log
  `"WARNING: late"` and a parse `e2` no row names: its registry lists
  exactly the logged `e1` (log `"WARNING: late"`), the rows still name
  `e1`'s ID, `e2` is not held. **Atomic over families**: a bundle of two
  timelines, `clt_a` holding `e1` and `clt_b` holding `e2`, relogged
  through the bundle's registry with `e1` logged and `e2` of another
  parser under its ID, is refused (`parse '<e2's ID>' is held already,
  of other content`) and `clt_a` still holds `e1` without its log.
- **A timeline holds the parse of a reading that made no rows of it**
  (`TestReadings`). A file read for a timeline's structure alone (a
  score's measures, a length) makes no row naming its parse, yet the
  parse and its log belong to the timeline. What would break it: the
  parse held nowhere (`registry.parses` reading only the rows' parse
  IDs), held by the wrong timeline, lost when the timeline joins a
  parent's family, kept out of what a writer stores, or offered by a
  view that asks for a kind or a position, which no structure is. Checks,
  exact: a timeline `clt_s` with no rows holding `e1` through
  `registry.hold_readings` lists exactly `[e1]`, and
  `registry.written().parses` is `(e1,)`, and so is
  `registry.written("Note").parses` (a writer writes the timeline's
  structure whatever kinds it writes, so the parse it was read from too); holding it twice holds it once.
  Its view filtered by kind (`kinds="Note"`) or to another timeline
  (`within="clt_x"`) lists nothing, by `within="clt_s"` `[e1]`. A child
  holding `e2` so, added to a parent with rows of `e1`, keeps `e2`: the
  parent's registry lists `[e1, e2]` and the child's `[e2]`. A bundle of
  the timeline lists `[e1]`. A parse held under the ID with other
  content (another parser) is refused (`parse '<ID>' is held already,
  of other content`) and nothing is held; a timeline the view does not
  read is refused with a `KeyError` naming the timelines it does.
- **Two runs of one parse keep the earlier date** (`TestReadings`). Two
  timelines may hold one parse ID with different dates (one file read by
  two runs of one loader, a minute apart, with the same parameters): the
  Parse table of a bundle must not depend on the order the timelines are
  added in. Checks, exact: `e1` dated `2026-11-30T10:00:00Z` on `clt_a`
  and dated `2026-11-30T11:00:00Z` (log `"WARNING: late"`) on `clt_b`; a
  bundle given `[a, b]` and one given `[b, a]` both list one parse dated
  `2026-11-30T10:00:00Z` with the log `"WARNING: late"`. In one family:
  holding the later run after the earlier, and the earlier after the
  later, both leave the earlier date.
- **Relogging merges, never replaces** (`TestRelog`). Two loaders with
  the same settings reading one file give one parse ID, and their logs
  may differ (one creation gave a message twice, the other once, or
  another message): relogging a timeline with the second loader's parse
  must lose no line the first gave, and the result must not depend on
  which loader relogs first. Checks, exact: `e1` dated
  `2026-11-30T11:00:00Z` with the log `"WARNING: a (2 times)\nWARNING: b"`
  and `e1` dated `2026-11-30T10:00:00Z` with the log
  `"WARNING: a\nWARNING: c"`; a timeline holding either, relogged with the
  other, holds one parse dated `2026-11-30T10:00:00Z` with the log
  `"WARNING: a (2 times)\nWARNING: c\nWARNING: b"`, in both orders (the
  logs are merged in the order of their text, `merge_logs`, so the line
  order does not follow the order of relogging).
- **One `jar:` URI** (`TestParses`). `storage.registry.member_uri` is
  the one function: `loader._sources.member_uri` is the same object, and
  the URI of `inner/sc ore.txt` in an archive is
  `jar:<the archive's absolute file URI>!/inner/sc%20ore.txt`, a member
  named with a closing `/` without it.
- **Lazy content.** A content given as a callable is not called by
  `add_rows`, is called once when the timeline's events are first read and
  not again on the second read.
- **Every refusal, nothing changed after it** (`TestRefusals`):
  - a child of another number type (`Child 'clt_f' has the number type
    'float', its parent 'clt_root' has 'fraction': a child has its parent's
    unit and number type. Events of another number type reach a timeline
    only as Projections through a C-Map (add_projections).`), the root
    keeping its two children;
  - a timeline with a parent, events and all, moved to a second parent
    (`Timeline 'clt_b' is a child of 'clt_root' already: a timeline has one
    parent (it may be a member of many groups)`);
  - a family read from a package (`add_rows`, registered) attached under a
    parent (`timeline 'clt_p' holds events read from a package, positioned
    on its own axis: it cannot become a child (that would move every
    position); relate the two through a group or MatchClaims`); rows added
    with `registered=False` attach;
  - rows on another axis than the family's (`the rows of timeline 'clt_a'
    lie on its axis, quarters in fraction; these lie on quarters in float`);
  - registry rows naming a timeline the family does not hold (`KeyError`),
    another axis, a parse not given, an ID the family holds; the
    family's parses unchanged after each;
  - an event added with a parse whose column the timeline's does not
    read (`velocity` `"ff"` beside `80`): refused, and the parse is not
    held afterwards;
  - a child whose family holds a parse under an ID the parent's holds
    with other content (`parse_x`, parser `A` and `B`): refused
    (`parse 'parse_x' is held already, of other content`), the
    child still its own family's root, the parent's rows and parses
    unchanged;
  - rows added (`add`) through a view (`TypeError`: rows join the registry
    of one family, not a view of it; `add_rows` and `update` take a view);
  - event IDs unique among a root and its descendants, one message naming
    the ID, its holder and the timeline it would join: `r1` added to
    `clt_a` (`Event id 'r1' is already held by an event of timeline
    'clt_root', so it cannot join timeline 'clt_a': event ids are unique
    among a root timeline and its descendants`), a child holding `r1` or
    its own ID as an event attached to the root (the root keeps its rows
    and children, the child its family), two rows given one ID (`Event id
    'x' is given to 2 events joining timeline 'clt_a'; event ids are unique
    among a root timeline and its descendants`);
  - a family asked for a timeline it does not hold (`No timeline 'clt_2' in
    this family. Available timelines: ['clt_1']`).
- **One rule joins columns** (`TestOneRuleJoinsColumns`,
  `storage.events.unified_type`), in `concat` and in a kind's content read
  over timelines: a root whose `tag` is the struct `{midi}` and a child
  whose `tag` is `{midi, name}` give, through `root.events.concat(a.events)`
  and through `root.registry.content("Beat")`, `tag` typed `{midi: int64,
  name: string}` (the cells `{midi: 60, name: None}`, `None` for the
  `Segment` row in the join, `{midi: 60, name: "C4"}`), each timeline still
  reading its own type; a dictionary-encoded `tag` (`"x"`) joined with a
  plain one (`"y"`) is a plain `string` column `["x", "y"]`; an `int`
  `velocity` (80) beside a `string` one (`"ff"`) is refused by `concat`,
  naming the column and the types (`the column 'velocity' holds values of
  type int64 in one table and of type string in another, which no one type
  reads; one table holds one type per column`), and so is the content of
  their kind, while each timeline keeps its own rows.
- **Rows change only through the registry.** `Timeline._events` and
  `Timeline.events` are read-only (`AttributeError`).
- **A timeline's new ID renames its rows** (`TestRename`): after `clt_a`
  takes `clt_x`, the registry's `timeline_id` reads `clt_x` for its rows
  (`a1`, `a2`; its Segment row for `clt_g` too, on the family's table) and
  the family names it as the holder of `a1`; a new ID held by another
  timeline or an event of the family (`clt_b`, `clt_root`, `r1`) is
  refused before the parent's children or rows change.

### `test_coordinate_range.py` - `EventData.coordinate_range()`

**Purpose:** `coordinate_range()` (read by every `create_timeline`) finds the
smallest and largest number among the `start` and `end` cells with array
kernels instead of decoding one Python number per cell, and answers exactly
what the per-cell reading answered.

**Why a comparison proves it:** the per-cell reading is correct by
construction (every non-null cell decoded with `struct_to_coordinate` in the
axis's number type, then Python's `min` and `max`), so the test keeps it,
in the test file only, as the reference, and asserts that the two agree on
every table: equal results, the same Python type for each end (`int`,
`float` or `Fraction` as the axis declares), and the same `repr` (so the
sign of a zero is compared too: `min` and `max` give the first of equal
values in column order). Where the extremes can be stated they are also
asserted as literals.

**What could go wrong, and the table that would show it:**

- Two ratios sharing one double but differing exactly. The kernel finds
  the extreme double; the exact extreme must still win among the cells
  holding it. Seeded columns of neighbours `n/(3·2⁶⁰)` around 1 and -1
  and `n/(3·2⁵⁰)` around 2⁹ (dozens share each double), on both columns,
  with nulls between.
- Integers past `2⁵³`, where neighbouring integers share a double: ticks
  `2⁶² − j` and `−2⁶² + j`, shuffled.
- Floats: large and small magnitudes of both signs, and `0.0` / `-0.0`
  in both orders (the first in column order is the answer).
- The extreme lying in `end` only, or in `start` only; `end` entirely null;
  columns of several chunks; a single row; every cell null (`None`); an
  empty table (`None`).
- Cells holding only a `value` (older artifacts): read as their double's
  exact ratio, as before.
- Dictionary-encoded `start` / `end` columns (a dictionary over the number
  cells, which the constructor accepts): the kernels cannot read a member
  of such a column, so the range must decode it first. The reference reads
  them as it reads any column (`to_pylist` decodes), so agreement plus the
  literal extremes prove the decoding. Cases: one chunk on each axis
  (fractions `1/3` and `5/2` picked by indices `[1, 0, 1]`, range
  `(1/3, 5/2)`); several chunks, each with its own dictionary, one of them
  empty, and nulls among the indices; a sliced dictionary column, whose
  extremes left out by the slice must not count; a dictionary `start` beside
  a plain `end`; and `create_timeline()` of the one-chunk table, which reads
  the range, building a timeline of length `5/2`.
- The event tables the storage and core tests build (decimal durations on
  quarters, completions past int64 cross-products, ticks past `2⁵³`,
  three-decimal seconds, Projections) through `from_dicts` and
  `from_arrays`.

### `test_store_summary_contract.py` - store summaries and cards

Every store a loader exposes (single, dict, score, MIDI, graphical,
alignment) returns the exact `summary()` dict pinned for its specimen, and a
non-empty notebook card. The alignment store's facts are its events, its
C-Maps, its domains and its table names (`event_count`, `cmap_count`,
`domains`, `store_names`): it holds no MatchClaims, which live in the
MatchClaim table, so no match count appears among them.

### `test_timeline_factory_import.py` - `create_timeline()` after `import timetoalign`

**What would prove it:** the storage layer builds timelines through a factory
that the timeline layer registers when it is imported, and `import timetoalign`
loads the timeline layer lazily, so the defect shows only in an interpreter
that has imported nothing else. A test inside the pytest process cannot see
it: some other test has always imported `timetoalign.timelines` already.
Each check therefore runs a fresh interpreter (`sys.executable -c`) that does
`import timetoalign` and nothing more, first asserts that
`timetoalign.timelines` is NOT yet in `sys.modules` (otherwise the check would
pass whether or not the fix exists), then calls the entry point and prints
what it made.

- `EventData.from_dicts` of one `Note` `n1`, `[0, 1)` quarters, then
  `create_timeline(uid="notes")`: a `ContinuousLogicalTimeline` with id
  `notes` holding one event.
- `SingleStore` of the same data, then `create_timeline(uid="score")`: a
  `ContinuousLogicalTimeline` with id `score` whose events are `["n1"]` (an
  event keeps its ID on the timeline).

The child's standard output must be exactly those lines, and its exit code 0;
before the fix both calls raised `RuntimeError: Timeline creation requires
timetoalign.timelines`.

### `test_field_type_map.py` - the two maps stored columns and scalars are read back through

**What would prove it:** a stored column names its paired field class in its
metadata (`field_type`), and `storage.mixins._get_field_type_map()` turns that
name back into the class; its iteration order also decides which class claims
a struct column by shape and the order of `get_fields_satisfying`. The second
map, `_get_scalar_to_field_map()`, turns a scalar class back into its paired
field: `EventData.get_field(<scalar class>)` and the union arms of a scalar's
property (`_columns_representing`) go through it. Every paired
`XField(SemanticField[X])` declared anywhere in the package registers itself
in `core.fields` when its class is created. The field-type map is a live view
of that registry after a fixed head of core classes, and the scalar map is
derived from the field-type map: each field class keyed by its scalar. A pair
declared after the first lookup (`MatchClaimField`, declared when
`timetoalign.alignment` loads) therefore joins both maps at the next lookup.
Whether a map is complete depends on which modules an interpreter has loaded,
never on which lookups ran before. The scalar map once broke this: it was
built on its first call and kept, so an interpreter whose first scalar lookup
preceded `import timetoalign.alignment` never found `MatchClaim`
(`KeyError: No paired SemanticField registered for scalar 'MatchClaim'`),
while one that loaded alignment first did.

A test inside the pytest process cannot see any of this, since some other
test has always imported every subpackage already, so each check runs a fresh
interpreter (`sys.executable -c`) and prints each map as lines in iteration
order: `name module.Class` for the field-type map, `module.Scalar
module.Field` for the scalar map. Both are pinned. The scalar map is the
field-type map's 43 classes, in the same order, each keyed by its scalar;
every scalar has exactly one paired field.

- After `import timetoalign` and nothing else: both maps hold the 42 pinned
  entries without `MatchClaim` / `MatchClaimField` (the child first asserts
  that `timetoalign.alignment` is not loaded, otherwise the check would prove
  nothing). After then importing `timetoalign.alignment`, the same lookups
  yield all 43, `MatchClaim` / `MatchClaimField` last, and
  `_get_field_class_for_scalar(MatchClaim)` answers `MatchClaimField`. This
  is the sequence that raised `KeyError` while the scalar map was kept from
  its first call.
- For seven first imports (`timetoalign`, `timetoalign.storage`,
  `timetoalign.storage.mixins`, `timetoalign.core.fields`,
  `timetoalign.core.events`, `timetoalign.alignment.claims`,
  `timetoalign.timelines`), each run twice: once with both maps read right
  after that import, once without that early read. Then every subpackage of
  `timetoalign` is imported (in reverse order, so the first import is not
  always the same one again) and both maps are read again. The late read
  gives exactly the pinned 43 entries of each map, in the pinned order, every
  time; where there was an early read, the late field-type map is the same
  dictionary object, and the early read gave the pinned entries without
  `MatchClaim` / `MatchClaimField` exactly where `timetoalign.alignment` was
  not yet loaded (the child prints whether it was), else all of them.

What the first imports can and cannot vary: every `timetoalign.*` import runs
the package root first, and the root imports `timetoalign.core` before
`timetoalign.storage`, so no first import can make the storage layer look the
registry up before the core has registered its pairs. The seven first imports
vary which subpackages follow the core, and whether the first lookup comes
before alignment loads; the early-read variant is what discriminates a map
kept from its first call from a live one.

The pinned lists are the maps as captured on the code base before the core
stopped patching the field-type map from outside the storage layer (that
refactor had to leave it identical) and, for the scalar map, as it was built
when its first call came after every module was loaded. Every field-type key
equals its class's name (`field_type()`).
