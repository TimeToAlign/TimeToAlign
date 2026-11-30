# Metric map tests

The tests of `timetoalign/timelines/metric.py` and `metric_reading.py`: the metric
map value (meters, hypermeters, readings, oscillators, tempo maps), its
dictionary form, its queries and its text plots; and of `metric_check.py`, the
comparison of a reading with a MeasureMap.

The expected values are the worked examples in `examples.yaml` beside the
tests: the plots, the tables and the maps, copied literally. The file holds
the maps as a manifest file writes them (IDs with `#`); the tests read and
write them through the in-memory form, where an ID is bare. The same maps
(Beethoven's ninth symphony, ii; Bass Kick; See Me Coming; RWC C025B; the plot
cases) stand, with other IDs, in TimeToShare's fixture
`fixtures/0.2.0/bundles/bundle_metric_maps.yaml`. No expected value is
computed by the code under test or by a second implementation inside the
tests.

## What would prove the feature works

### 1. The dictionary form is the format (`test_metric_dict.py`)

Every YAML example is read with `from_dict` and written back with `to_dict`,
and the result equals the input, compared as Python objects. Equality of the
whole object is the proof: a key the reader drops, a default the writer adds
(`weight: 1`), a fraction written as a float, an integer
written as a pair or a reference expanded into its definition all break it.
The examples cover every key: layers with `pulse` (a fraction and `unknown`),
integer, cycling and fractional `grouping`, one role and a list of roles,
`name`, `weight`, `phase_shift`; `start_beat` and `cycle_shift` on a definition
and on a reference; readings with `name`, `provenance`,
`varies`; oscillators with `meter`, `hypermeter`, both, `from` as a coordinate
and as an address, `until` with and without an oscillator ID, `overrides` as
`true` and as a definition's name; tempo maps of the four kinds. Three facts of both files are tested
as such. The kind of a score's tempo marking is spelled `tempo_indication`
(the full term), and a map spelling it `indication` is refused, naming the
right spelling. Every provenance is an array of provenance entries, a source
file in `basis` and the words in `note`; an entry stating an actor by a bare
name, which is no IRI, leaves the actor out, and an object instead of the
array is refused. Every definition is named under `meters` or
`hypermeters`, and an oscillator states a definition's name or
`{use: name, …}`; the plots do not name definitions. A note value (`pulse`,
a shift under a note-value pulse, a tempo entry's `per`) is a pair, `[1, 1]`
for a whole note, and the library writes it so: `MetricLayer(pulse=
Fraction(1))` writes `pulse: [1, 1]`.

A score's tempo indication may be words alone: an entry of a
`tempo_indication` map stating only `text: Allegro` (no `bpm`, no `per`) is
read and written back unchanged, and asking it for seconds is refused, since
it states no rate; a `steady` or `modelled` entry without `bpm` or without
`per` is refused on reading (section 2).

Positions on the timeline's axis keep the axis's number type: a recording's
`0.061` is a float and written back as the same JSON number, a score's
coordinate an exact value. A tempo entry's rates keep their JSON number type
too: `bpm: 123.4` and `mean_at: 0.5` are written back as `123.4` and `0.5`
(not as the binary pairs of the floats), `bpm: 160` as `160`, `bpm: [321, 2]`
as `[321, 2]`; an exact rate that is an integer is written as one
(`bpm: [160, 1]` as `160`).

**An address survives a file.** An address's counts are ranked by the
layers of the oscillator it counts on, never by the order its members are
written in, and every serialization of the format sorts an object's members:
`{measure: 3, beat: 3}` is written `{beat: 3, measure: 3}`. So the proof is a
file round trip, not a dictionary one, which keeps insertion order. A score
map (quarters, fraction) holds a two-count `until` and `from`
(`{measure: 3, beat: 3}` of a 4/4 from the start: quarter 10), a three-count
`until` and `from` on a 6/8 of eighth pulses entered there
(`{measure: 2, beat: 2, pulse: 2}`: measure 2 starts at 13, its beat 2 at
14.5, that beat's pulse 2 at 15) and a two-count tempo entry `at`
(`{measure: 1, beat: 2}` of a 4/4 from quarter 15: quarter 16), with a tempo
indication of 60 quarters a minute from 0 and 120 from that entry. It is
written to a manifest file in each of the three serializations (YAML, JSON,
JCS) and read back through `AlignmentBundle.from_file`. The test first reads
the file's raw members and asserts they are in sorted order (`beat` before
`measure`, so the order that was refused is the one tested), then that the
map read back equals the map written, that its addresses resolve to the
positions computed above by hand (quarters 10, 15 and 16), and the tempo
entry to its seconds (quarter 18 at 16 s + 2 × 1/2 s = 17 s). In memory, the
reversed forms of the same addresses build an equal map (an address's
equality and hash do not depend on member order), and
`get_address_at(…, layers=("beat", "measure"))` answers as with
`("measure", "beat")`.

### 2. Every rejection (`test_metric_rejections.py`)

One test per malformed input, each asserting `ValueError` and a message that
names what is wrong: a layer list without a pulse first, or with a pulse
later; a grouping of zero, a negative size, a non-integral float, a boolean;
a beat role in a hypermeter and a hyperbeat role in a meter; an address naming
an oscillator that does not exist, one in a reading outside the varied chain,
one listed later than the oscillator using it, and a layer the oscillator does
not have; `varies` naming no reading; `use` and `overrides` naming no
definition; `overrides: false`, which the format does not write (a reference
overriding nothing leaves the key out; the in-memory default stays `False`
and is not written); two elements with one ID; a provenance that is no array of
entries, or an empty one. And what the format rules out: a later oscillator
whose `from` is a coordinate (only the first oscillator may state a place on
the axis); a definition written in place under `meter:` or `hypermeter:`,
given as an object and as a value (the format admits a name or `{use: …}`);
two layers of one definition answering to one address key (the same role,
the same name, a name that is another layer's role, or `pulse` naming a layer
above the first), which would make an address ambiguous; an `until` at or
before its oscillator's `from`, both as the same unit and as an earlier one
(on construction of the map, since only the placed reading knows where an
address lies); a weight written as a fraction `[n, d]` or given as a
`Fraction` (the format writes a number). And the one rule set for keys and
counts, each refused on construction and on reading, not only when a
manifest is validated: an integer note value (`pulse: 1`, a tempo entry's
`per: 1`, in a dictionary and as a Python `int`); a shift whose form its
pulse rules out (an integer `cycle_shift` or `phase_shift` under a
note-value pulse, a pair under `pulse: unknown`, on a definition and on a
reference to one); `overrides` in a reading that varies none; a reading with
no oscillators, whether it varies another or not; an observed tempo map whose
`per` names no layer (role, name or `pulse`) of an oscillator beginning a
reading; a key two layers of one oscillator answer to (a meter layer and a
hypermeter layer both named `half`, a hypermeter layer named like a role of
the meter, a hypermeter's first layer named `pulse` beside a meter, whose
pulse answers to it); a count below 1 on any but an address's highest layer
(`{measure: 6, beat: 0}`), in either member order, in a `from`, an `until`
and a tempo entry's `at` when the map is built, and in an address given to
`get_coordinate_for`. Which layer is the highest only the oscillator tells,
so a `MetricAddress` built alone accepts any count of 0 or more and refuses
only a negative one. What stays accepted is pinned beside each: a
count of 0 on the highest layer (the pickup), an address counting on
`pulse` (the lowest layer of its oscillator), an integer shift under
`pulse: unknown`, a pair under a note-value pulse, `pulse` naming a
definition's first layer. A rejection test that passes on a different error
would prove nothing, so each pins the message.

### 3. Ticks, weights, labels and cycle starts (`test_metric_plots.py`)

The plots are compared whole, character for character. A plot shows at once
which layers tick where (`x`), which layer is active without ticking (`.`),
the counting rows with `|` at every cycle start and the weight of every
column, so one equal string proves the ticks of every layer, the dedup of
layers that tick at the same places, the labels and the cycle starts over the
stretch. The cases: four-four with five layers; meter and hypermeter together;
`cycle_shift`; `start_beat`; both together; `phase_shift` on one layer; the
phase keys in a hypermeter, by measure; two overlapping meters (a 3/2 over two
bars of a 3/4); a change of meter; a fractional grouping; Gotham's
((2,2),(2,3)); an eighth-note pickup in fast 3/8 (`start_beat: [5, 3]`); the
meters listed as documentation examples, each with its stated weight pattern;
Gotham's two readings of a Bartók bar (`[3, 2, 2, 2]` and `[2, 2, 3, 2]`),
whose beats rows and weights are the expected values; only the beat
groupings are stated, so the tests complete each as the ((2,2),(2,3)) case is
built (an eighth pulse, a half-bar layer of two beats, a measure of two
halves), which the stated weights require. The plot of a
definition alone and the plot of a stretch of a reading are both compared.

Where an expected plot shows fewer rows than the full plot (case 7, the phase
keys in a hypermeter, shows three of its rows), those rows are asserted to be
rows of the full plot, character for character.

**Every layer keeps its row.** A row is named by its layer's label (the name,
else the roles, else `pulse`, else `layer`), and layers ticking at the same
places are one row. Two distinct layers with one label in the same column
(overlapping oscillators, each with an unnamed `beat` layer) must not share a
row, or the later overwrites the earlier's marks and a layer disappears from
the plot while the weights still count it. The rule: such a label names its
rows by the plainest of these that tells all its layers apart in every
column of the plot: the label with the meter or hypermeter (`beat
(six_four)`), with the oscillator (`beat (oscillator_b)`), with the
oscillator and the layer's place in it, 1 the lowest (`layer (oscillator_a,
layer 2)`). A label no column shows twice keeps its plain row, also across
oscillators that follow one another (case 9's `measure`), so every plot
above stays as it is. Three plots pin the rule, compared whole:

- a 3/2 (`three_two`, the half its `beat`) coming in at measure 1 of a 6/4
  (`six_four`, an unnamed quarter pulse, the dotted half its `beat`), over
  one 6/4 bar: the two `beat` rows by meter, the merged `measure` once,
  weights `4 1 2 2 2 1`:

  ```
  beat (three_two)  x . x . x .
           measure  x . . . . .
   beat (six_four)  x . . x . .
             pulse  x x x x x x
             beats |1 . . 2 . .
            weight  4 1 2 2 2 1
  ```

- the same 6/4 twice, the second from `{measure: 1, pulse: 2}` of the first:
  one meter name, so the `beat` and `measure` rows by oscillator; the pulses
  coincide and stay one row:

  ```
  measure (oscillator_b)    x . . . .
     beat (oscillator_b)    x . . x .
  measure (oscillator_a)  x . . . . .
     beat (oscillator_a)  x . . x . .
                   pulse  x x x x x x
                   beats |1 . . 2 . .
                  weight  3 3 1 2 2 1
  ```

- one oscillator whose meter has two unnamed layers without a role (an
  eighth pulse grouped by 2, then by 3, then a measure of 2): one oscillator
  and one meter, so by place, over one bar:

  ```
                        measure  x . . . . . . . . . . .
  layer (oscillator_a, layer 3)  x . . . . . x . . . . .
  layer (oscillator_a, layer 2)  x . x . x . x . x . x .
                          pulse  x x x x x x x x x x x x
                         weight  4 1 2 1 2 1 3 1 2 1 2 1
  ```

**Each role is counted on the first oscillator holding it.** Where
oscillators overlap, a later oscillator's layer that ticks where an earlier
one's does is merged into it and adds its roles to it; the merged layer may
come before the earlier oscillator's own layer of that role. The counting
rows, `get_label_at` and `starts_unit_at` must still take each role from the
oscillator placed first that holds it, never from the first merged layer
holding it. The proof is a map in which the two differ: a 3/4 with a
four-bar hypermeter (hyperbeat one bar, an unnamed `two bars` layer,
hypermeasure four bars), and from measure 3 a second oscillator holding a
hypermeter alone (quarter pulse, hyperbeat a half, hypermeasure three
halves) until its own hypermeasure 2. That hypermeasure ticks every two
bars, as the first oscillator's `two bars` does, so it lends `two bars` the
role `hypermeasure`, and `two bars` comes below the first oscillator's
hypermeasure. Over four bars the plot is compared whole: the hyperbeats row
reads `|1 . . 2 . . 3 . . 4 . .` (counted within the first oscillator's
four bars), where taking the role from the merged layer would read
`|1 . . 2 . .|1 . . 2 . .`; the second oscillator's `hyperbeat` row is
still shown, and the weights (`4 1 1 2 1 1 4 1 2 2 2 1`) still count its
layers, since precedence decides only who counts. At quarters 0, 3, 6, 9,
12, `get_label_at(…, "hyperbeat")` is 1 2 3 4 1 and `starts_unit_at(…,
"hypermeasure")` true only at 0 and 12.

The converse shows that precedence does not drop a role: a 3/4 alone, and
from measure 3 a hypermeter alone (hyperbeat one bar, hypermeasure two). Its
hyperbeat ticks where the measure does and is merged into it; no earlier
oscillator holds `hyperbeat`, so the later one counts it. The hyperbeats row
reads `. . . . . .|1 . . 2 . .` over four bars, and at quarters 0, 3, 6, 9,
12 `get_label_at(…, "hyperbeat")` is 1 1 1 2 1 and `starts_unit_at(…,
"hypermeasure")` true but at 9 (before measure 3 no hypermeter is stated, so
every measure is hyperbeat 1 of its own hypermeasure).

### 4. Readings that vary others (`test_metric_beethoven.py`)

The Beethoven table: for each of the three readings, at the downbeat of each
listed measure, the hyperbeat label, the weight and whether a hypermeasure
starts there. This proves `varies` (Jo's reading adds a hypermeter to the
edition's), `overrides: true` (the analyst's anacrustic hypermeter switches
the varied readings' hypermeters off for its stretch, and they return at its
`until`), succession and overlap of hypermeters, and the implied hypermeter
(no hypermeter stated: every measure is hyperbeat 1 of its own hypermeasure,
with the weight of the meter alone). The tempo marking gives the seconds of
measures 9, 177 and 234 exactly (120/29, 2640/29 and 3495/29 s, which are the
stated 4.138, 91.034 and 120.517 s), on request and only then.

### 5. Recordings (`test_metric_recordings.py`)

Bass Kick: for each listed measure, the address resolves to a position in
seconds through the steady tempo map, compared with the exact value of the
stated tempo (`0.061 + (m - 1) * 3/2`, the decimal `0.061` read as the
decimal it writes, 61/1000), and the hyperbeat label and weight are those of
the table; the seconds also print as stated to three decimals. This proves
addresses on the first oscillator past the hypermeters' `until`, three
hypermeters in succession and the coordinate `from`.

**A decimal on a float axis is the decimal it writes.** A JSON number on a
float axis (a `from`, a tempo entry's `at`, observed `times`, a query given
as a float) and a float rate (`bpm: 123.4`) are read as the exact decimal of
their shortest spelling and computed exactly; the positions leave as floats.
So the third beat of Bass Kick's first measure, `0.061 + 2 · 3/8` s, is the
float `0.811` (`repr` gives `0.811`, not `0.8109999999999999`), and a query
at `0.811` is that beat's address back. On Bass Kick's steady map with the
entries `at: 0.061`, an address entry at measure 2 and `at: 1.561`, all at 160
quarters a minute, the last two name one instant and are in order: read as
binary floats, `1.561` lies 5.6e-17 s before measure 2 and the map was
refused as out of order; read as decimals, both lie at 1.561 s, and measure 3
sounds at 3.061 s. A rate of `123.4` bpm per quarter on a score makes a
quarter last exactly 300/617 s, given as the float of it (a float rate makes
the seconds floats), and `[617, 5]` bpm gives the Fraction 300/617. A NumPy
float is read as the plain float of its value: `numpy.float64(0.811)` is
beat 3 as `0.811` is.

**Only on a float axis.** On a fraction axis a float is the binary fraction
it holds, as `Coordinate` converts it, so a raw float and its coordinate are
one position. A meter of tenth-quarter pulses (`pulse: [1, 40]`, ten to the
measure) on a quarters/fraction axis: `Fraction(1, 10)` is
`{measure: 1, pulse: 2}`; the raw `0.1`, `Coordinate(0.1, quarters)` and
`numpy.float64(0.1)` are all the dyadic 3602879701896397/36028797018963968
quarters, which lies beside that tick, and each is refused with the same
message naming that position. The same three at `0.5` (dyadic and decimal
alike) are `{measure: 1, pulse: 6}`, and `numpy.int64(1)` is
`{measure: 2, pulse: 1}`, its counts Python integers.

Rekordbox and RWC: a source grid is a meter, a start beat and a tempo map. The
first twelve rows of each source file are copied into the test: the
Rekordbox beats table (time, measure, beat in measure) and the RWC beat file
(time; beat label). Rendered at the beat layer, the reading gives back each
row. The full reproductions (683 rows, 108 lines) read files that are not yet
in a test corpus; they come with the corpus, and the first twelve rows here
stand in for them until then.

### 6. Addresses and positions (`test_metric_addresses.py`)

An address and its position are inverse: for every measure and beat of a
stretch (with a cycle shift, a start beat, a pickup and a change of meter),
`get_address_at(get_coordinate_for(a)) == a` and the other way round, and the
position equals the value computed from the definition by hand (the stated
quarter positions). Exactness: on a fraction axis every position is a
`Fraction` and no float appears. A count far past a stretch (measure 3000 of a
reading that runs on, measure 300 past an `until`) resolves to its exact
position, which a fixed generated window could not reach. A position between
the ticks of the lowest named layer has no address and raises.

### 7. Comparison with a MeasureMap (`test_metric_check.py`)

The comparison sets the measure layer of a reading against a timeline's
MeasureMap. What it compares is fixed by the format's rules, not by the code:

- **Which measures of the reading.** The chain of meter oscillators that
  succeed one another: the reading's first oscillator, then the oscillator
  with a meter that starts where the previous one's `until` lies, and so on.
  An oscillator overlapping the chain (a hemiola, a second meter at once) and
  a hypermeter are not compared. The chain's barlines are the ticks of each
  oscillator's `measure` layer; a reading measure is the stretch from one
  barline to the next, the stretch before an oscillator's first barline
  included (measure 0, the pickup) and its last measure ended by its
  `until`. A chain whose last oscillator runs on is compared up to the end
  of the MeasureMap. Where the reading varies another, the chain is
  built on the varied readings' oscillators, and a stretch an oscillator of
  a varying reading takes over by a meter marked `overrides` is compared
  with that oscillator's measures instead (case 9).
- **Pairing.** Measures are paired in order, the first of the MeasureMap
  with the first of the reading. A pair matches when the two start at the
  same position and have the same length, both exact; anything else is a
  difference stating the MeasureMap's measure (its count and number), the
  reading's address of the measure, and start and length on both sides. A
  measure without a counterpart (one side has more measures) is a
  difference with the other side empty: that is the count.
- **Not checked.** A measure of the MeasureMap whose length differs from
  its nominal length (a split bar's halves, a final bar, an odd bar of
  19/16 in a 4/4), a part of a split measure and a cadenza are listed as
  not checked with the reason, and never count as differences. The one
  exception is the first measure shorter than its nominal length that
  floating measures read as an anacrusis (case 10): the pickup, which is
  compared with the reading's measure 0. After a measure
  not checked, the comparison resumes at the first measure of the
  MeasureMap that starts on a barline of the reading; the measures before
  it are listed as not checked because the two do not meet.

The expected values are written by hand from the bars of each case (a 4/4
bar is 4 quarters, a 3/4 bar 3, a pickup of one quarter 1) and from the
corpus facts of `tests/loader/metric/README.md`, case 5; none is computed
by the code under test. The cases:

1. **Agreement.** A MeasureMap of a one-quarter pickup, two bars of 4/4 and
   three of 3/4 (`MeasureMap.from_rows`) against the reading of a change of
   meter, the 4/4 entered on beat 4: six matches, every start (0, 1, 5, 9,
   12, 15 quarters), length (1, 4, 4, 3, 3, 3) and address (measures 0, 1,
   2 of the 4/4, 1, 2, 3 of the 3/4) as stated; no difference, nothing
   unchecked, consistent. Neither object is changed by the comparison.
2. **The pickup is compared.** The same reading without `start_beat`: the
   reading's first measure is a whole 4/4 bar, so the first pair differs in
   length (1 against 4 quarters), and the pairs after it in start; the 3/4
   running on to the MeasureMap's end leaves a last measure of 1 quarter.
3. **A wrong count.** The 3/4 oscillator stops after two bars: the last
   measure of the MeasureMap (count 6, number 5, at 15 quarters, 3 long)
   has no counterpart; five measures against six.
   Conversely, a reading whose explicit `until` lies past the MeasureMap's
   end has measures without counterpart there.
4. **A wrong length.** A 3/4 reading against three bars of 4/4: every pair
   differs, each with its exact starts and lengths (0/4 against 0/3, 4/4
   against 3/3, 8/4 against 6/3), and the reading's fourth measure (9, 3)
   has no counterpart.
5. **Irregular measures.** A 4/4 MeasureMap whose third bar is split into
   two halves of 2 quarters (an irregular measure and its constituent at
   offset 2): both are not checked, with their reasons, and the comparison
   resumes at the fifth measure, which starts on the reading's barline at
   12 quarters; consistent. A bar of 19/16 inside the 4/4 is not checked,
   and since the 4/4 reading never meets the MeasureMap's barlines after
   it, every later measure is listed as not met.
6. **Overlap and hypermeter.** A 3/2 overlapping the second and third bars
   of a 3/4, and a hypermeter over the whole, against bars of 3/4: the
   chain is the first oscillator alone, and the comparison is consistent.
   Where two meters start at a 4/4's `until` (a 3/4 and an overlapping
   3/2), the one listed first continues the chain.
7. **Performance Precision, Chopin Op. 9 No. 2.** The MeasureMap the loader
   builds from the Verovio timemap against the hand-written reading
   `0 12/8` (entered two thirds through beat 4, `start_beat: [14, 3]`),
   `33 3/4`, `35 2/4`, `36 12/8`: 38 matches, measure 0 of 1/2 quarter, 32
   of 6, two of 3, one of 2, two of 6, the addresses measures 0 to 32 of
   the first oscillator and from 1 on each later one; no difference.
8. **A recording's axis is refused**: a MeasureMap is in quarters.
9. **An overriding meter takes over its stretch.** A reading varying
   another is checked on the varied reading's chain, with every stretch an
   oscillator of the varying reading takes over by a meter marked
   `overrides` replaced by that oscillator's measures. The varied reading
   is one 4/4 running on; the varying one a 3/4 from its measure 3 (8
   quarters) until its own measure 5 (20 quarters), marked
   `overrides: true`. Against a MeasureMap of two bars of 4/4, four of 3/4
   and two of 4/4 (starts 0, 4, 8, 11, 14, 17, 20, 24; end 28): the varying
   reading's check gives eight matches, the addresses measures 1 and 2 of
   the 4/4, 1 to 4 of the 3/4, 6 and 7 of the 4/4, the chain listing the
   4/4, the 3/4 and the 4/4 again; consistent. The same with
   `overrides: four_four` (the name of the definition the chain's 4/4
   uses) gives the same result. The varied reading alone, and the varying
   one with `overrides` naming a definition the chain does not use
   (`two_four`), keep the 4/4 chain: seven measures of 4 quarters, the
   first two matching and the 3/4 bars differing (start 8 against 8, length
   3 against 4; then starts 11 against 12, …), not consistent. Where the
   override starts or stops inside a measure of the chain, that measure is
   cut there: a 3/4 from measure 2 beat 3 (6 quarters) until its measure 2
   (9 quarters) over the 4/4 gives the chain's measures [0, 4), [4, 6), the
   3/4's measure 1 [6, 9), and [9, 12), [12, 16) of the 4/4, the cut ones
   addressed by the 4/4's measure holding their start (2 and 3).
10. **The pickup is the anacrusis floating measures read.** A measure map
   keeps what its source states, and floating measures read its opening by
   one convention (`tests/maps/README.md`): a first measure of one record,
   shorter than its bar, is the closing part of bar 0 at the offset it
   states, or at `nominal_length - actual_length` where it states none; a
   first measure stating the offset 0 begins where its bar begins, and the
   first part of a split first bar is no anacrusis. The default reading
   (`MetricMap.from_measure_map`) and the comparison place the pickup by
   that same reading, so that the reading's first downbeat lies where
   floating measures read 1.0. What proves it, on 4/4 maps built with
   `MeasureMap.from_rows`, each checked against its own default reading:
   (a) an opening quarter stating no offset, then two bars (numbered 0, 1,
   2; starts 0, 1, 5; end 9): the oscillator's meter is `{use: four_four, start_beat: 4}`, the
   reading's measure 1 begins at 1 quarter, where floating measures read
   1.0, and the check gives three matches (measures 0, 1, 2 at 0, 1, 5,
   lengths 1, 4, 4), nothing unchecked; (b) the same opening stating the
   offset 3 (a `MeasureConstituent`, as a DCML measures table states an
   upbeat) gives the same meter, downbeat and matches; (c) the same opening
   stating the offset 0 (`zero_offsets={"1"}`) is no pickup: the first
   meter is the plain `four_four`, measure 1 begins at 0, where floating
   measures read 1.0, the first measure is not checked (`irregular_length`);
   a bar of a quarter, it ends its oscillator (`until: {measure: 1, beat:
   2}`) and a second one begins at 1 (section 8), so the two bars after it,
   at 1 and 5, match that one's measures 1 and 2, 4 long, and nothing
   differs; (d) a first bar split into two records
   numbered 1 (2 quarters, then a constituent of 2 at offset 2) and a bar
   numbered 2 (starts 0, 2, 4; end 8) is no pickup: the plain `four_four`,
   measure 1 at 0 where floating measures read 1.0, the two records not
   checked (`irregular_length`, `split_measure`), and the bar numbered 2
   matching the reading's measure 2 at 4 quarters, 4 long; consistent;
   (e) a first bar split into a quarter and 3 quarters, neither stating an
   offset, numbered none and none or 0 and 1, then a bar numbered 2
   (starts 0, 1, 4; end 8): the 3 quarters complete the bar the quarter
   leaves incomplete, so floating measures join the two whatever their
   numbers and the opening is no pickup: the plain `four_four`, measure 1
   at 0 where floating measures read 1.0, the two records not checked
   (`irregular_length` both), and the bar numbered 2 matching the
   reading's measure 2 at 4 quarters, 4 long; consistent. A
   pickup read from the length alone, as the reading and the check did
   before, would enter (c) and (d) on beat 4 and beat 3: their first
   downbeat would fall at 1 and 2 quarters, where floating measures read
   2.0 and 1.5. This carries the proof the forest model's hierarchy gave
   for its default grid (an upbeat stating no offset clipped as floating
   measures read it, one stating 0 left without a window) to the metric
   map.

### 8. Default readings (`test_metric_default.py`)

`MetricMap.from_measure_map` generates, from a measure map's time signatures,
the metric map whose one reading is the default reading: one meter per
distinct signature and one oscillator per stretch of measures in phase with
one signature's meter. What proves it:

- **Every signature gives the stated layers.** For each signature of the
  table of default meters in `test_metric_default.py` (2/4, 2/2, 3/4, 4/4,
  5/4, 6/8, 6/4, 9/8, 12/8, 15/8, 3/8, 3/16, 3+2/8), a one-measure map yields
  exactly one meter whose dictionary form equals the layer list the table
  gives, under its stated name (`four_four`, `six_eight`,
  `three_plus_two_eight`, …). Equality of the whole list proves that no layer
  is added (no half-bar layer in 4/4, no finer pulse) and that the beat role
  sits on the stated layer: 3/8 and 6/8 have the same pulse, and only the
  role tells the one beat of 3/8 from the two of 6/8.
- **A change of signature is succession.** 4/4 for two measures, then 3/4,
  gives the form of the change of meter of `examples.yaml` (case 9): the
  first oscillator `until: {measure: 3}`, the second `from` an address on the
  first, `{<first>: {measure: 3}}`. The ID in the address is compared by
  reference (it is the first oscillator's ID), never by spelling. Two plots
  prove the placement: the generated oscillators read with the worked
  example's `four_four` (which has a half-bar layer) reproduce its plot
  character for character; read with the generated meters, the same plot
  without the half row, every measure start weighing 2 (measure and beat) and
  every other beat 1, since the default 4/4 has no half-bar layer.
- **A pickup is measure 0.** A first measure shorter than its signature,
  which floating measures read as an anacrusis (section 7, case 10), ends
  where the signature's measure ends, so it begins at the beat its length
  leaves: in fast 3/8 a one-eighth pickup is `start_beat: [5, 3]`, in 12/8
  (beat a dotted quarter) the one-eighth pickup `0+11/8` is
  `start_beat: [14, 3]`, in 6/4 (Couperin) `start_beat: [17, 6]`. The plot
  of K. 280/iii from its start, at the eighth pulse, is the corpus README's
  fast plot, character for character.
- **The corpus cases**, as `tests/loader/metric/README.md` states them (cases
  4 to 7), with the measures read by the library from the sources: the
  Verovio timemap of the Chopin nocturne (four oscillators, `0 12/8`,
  `33 3/4`, `35 2/4`, `36 12/8`, each later one placed by an address on the
  one before it, as each signature lasts a different number of measures); its
  measure layer gives exactly 38 measures with the lengths stated there, and
  every row of a performer's beat file is the address (measure, eighth pulse)
  of a pulse tick at `1/8 + (m − 1) · 3/2 + offset` whole notes, the rows of
  mm. 0–31 being all 373 pulse ticks there. K. 280/iii is read from its
  MusicXML score through the score loader. The DCML Couperin and Ravel
  measures tables are read through the ms3 loader: Couperin's stored 6/4
  with its pickup, Ravel's changes beginning at the downbeats of the
  measures the corpus README names (the positions the measures table
  states), and their measure layers agreeing with the tables' measures over
  the stated stretches.
- **What has no default meter is reported.** A stretch stating no signature
  or a cadenza has no oscillator, the next oscillator begins at the downbeat
  of the measure after it (an address on the oscillator before it, counted
  past that one's end), and a warning names the measures left out.
- **The reading stays in phase across bars of irregular length.** A measure
  map states where every measure begins; the default reading is right only
  if its downbeats are those positions. So each case is proved by the list
  of measure ticks of every oscillator (each oscillator's own ticks, from
  its start to its end) compared with a list written by hand from the
  measures: every measure start is a downbeat, except a pickup and a later
  part of a split bar, which begin inside their bar; the only other
  downbeats are the cycle starts of the meter that fit inside a bar longer
  than its signature; and the pulse tick before a measure start that is no
  pulse tick of the oscillator before it is a downbeat of neither, since
  the old oscillator ends there and the new one's cycle starts at the
  measure. Equality of the whole list proves both that no downbeat is
  missing and that none is added. Beside it, the oscillators are compared
  whole (meter, `start_beat`, `from`, `until`) with values computed by hand:
  where the new oscillator begins on the old one's pulse, the fewest counts
  naming that tick (`{measure: 4, beat: 2}` in 2/2, `{measure: 2, beat: 2,
  pulse: 3}` in 6/8), and the `start_beat` that puts its cycle start at the
  measure. The cases, each a small measure map: 2/2 with one bar of 7/2
  quarters mid-piece and the measures after it in phase (the first
  movement of Beethoven's Op. 106); the same bar as a first ending followed
  by the second ending, which begins on a downbeat, and, as the control,
  endings of full length, which leave one oscillator; a pickup followed by a
  short bar, the addresses then counting from the downbeat after the
  pickup; a split bar adding up to one bar (one oscillator, the second part
  no downbeat) and one adding up to less; a repeat closing on a short bar
  followed by the repeated upbeat stating no offset (K. 280/iii played
  out, in 3/8: a pickup of an eighth, a bar, a bar of two eighths, the
  upbeat again, two bars), which floating measures join into one bar, so
  the reading runs on: one oscillator, the upbeat no downbeat; a bar longer than its signature
  ending on a pulse tick (a downbeat inside it) and one ending off the pulse
  (the cycle start inside it is the old oscillator's end: a downbeat of
  neither); a cadenza of whole quarters and one ending off the pulse; a
  signature change after an irregular bar. On the corpus: Couperin's
  courante has a first ending half a quarter short (the pickup completes it
  on the repeat) and a second ending on the downbeat; Ravel's Alborada and
  Noctuelles have bars of irregular length (3/4 bars of 7/2 quarters, a
  5/4 bar of 21/4 before a 4/4); there every measure start of the measures
  table (its `quarterbeats` column, the length from `act_dur`, the meter
  from `timesig`, read from the TSV, not through the library) is checked
  as above over the whole piece. No corpus of the test data holds Op. 106.
- **The form is the format's.** Every generated map is written with
  `to_dict`, read back with `from_dict` and written again: the two
  dictionaries are equal.

### 9. The public names (`test_metric_exports.py`)

The functions and classes a user reaches for beside the metric map (the
comparison with a MeasureMap and its result classes, the metric map of a
list of beats and the error a list without a reading raises, the two
beat-table loaders) are named in the `__all__` of
their package's facade and of the root package, and each facade answers with
the very object its module defines: a name listed but bound to another
object, or reachable from one facade only, fails.

### 10. Parity with the format's rejection cases (`test_metric_parity.py`)

TimeToShare's rejection cases for metric maps and tempo maps (the cases
`timetoshare.rejection_paths()` lists whose names begin `metric_` or
`tempo_map_`, so a case added later is read too, and found where the package
keeps them, in a source checkout and in an installed package alike) each change one thing in
an otherwise valid manifest that the format refuses. The library must refuse
every one without the validator, else a map built in code would be refused
only when its manifest is written. Each case is read twice. First, every entry
of its `metric_maps` is read by `MetricMap.from_dict` on the axis of the
timeline it names: a case that one entry's reading refuses is refused by the
map itself. The cases that only a whole manifest can show (an entry naming a
timeline the manifest lacks, two entries naming one timeline, an ID a map
shares with another element of the manifest) are listed by name in the test,
each with its reason, and are read through the library's manifest reader
(`AlignmentBundle.from_dict`) with the format's validator replaced by a
function that accepts everything: the reader must refuse them, naming what is
wrong. A case in neither group fails the test, and so does a listed manifest
case that a map's own reading already refuses (the list would be stale).

A refusal for another reason would prove nothing (a multi-count address
refused for its member order passed before), so every case's refusal is
checked for its reason: a table in the test gives, per case, the phrases the
library's message must hold, and the case's one refused entry (every case
changes one thing, so exactly one entry is refused) must hold each. The
phrases are chosen from the case's own statement, not from the library: one
names the element at the case's `path` (the key, ID or value there: `bar`,
`oscillator_9`, `five_four`, `half`, `[3, 2]`) wherever the library's message
names it, and one the rule the case's `reason` states (`no earlier
oscillator`, `must increase`, `is a float on a fraction axis`). Where the
library refuses the element through a narrower rule (a list of roles
holding `downbeat` refused as no role of the four), the phrase is that
rule's. A case without phrases in the table fails the test, and so does a
table entry naming no case, so the table stays complete. The
valid fixtures `bundles/bundle_metric_maps.yaml` and its `.minimal` form are
accepted on both paths.
