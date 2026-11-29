# Metric map tests

The tests of `timetoalign/timelines/metric.py` and `metric_plot.py`: the metric
map value (meters, hypermeters, readings, oscillators, tempo maps), its
dictionary form, its queries and its text plots; and of `metric_check.py`, the
comparison of a reading with a MeasureMap.

The expected values are the worked examples of the metric map format, copied
literally: the plots, the tables and the YAML. The YAML lives in
`examples.yaml` beside the tests, as the format writes it (IDs with `#`); the
tests read and write it through the in-memory form, where an ID is bare. No
expected value is computed by the code under test or by a second
implementation inside the tests.

## What would prove the feature works

### 1. The dictionary form is the format (`test_metric_dict.py`)

Every YAML example is read with `from_dict` and written back with `to_dict`,
and the result equals the input, compared as Python objects. Equality of the
whole object is the proof: a key the reader drops, a default the writer adds
(`weight: 1`, `overrides: false`), a fraction written as a float, an integer
written as a pair or a reference expanded into its definition all break it.
The examples cover every key: layers with `pulse` (a fraction and `unknown`),
integer, cycling and fractional `grouping`, one role and a list of roles,
`name`, `weight`, `phase_shift`; `start_beat` and `cycle_shift` on a definition
and on a reference; readings with `name`, `provenance`,
`varies`; oscillators with `meter`, `hypermeter`, both, `from` as a coordinate
and as an address, `until` with and without an oscillator ID, `overrides` as
`true` and as a definition's name; tempo maps of the four kinds. The one
spelling the fixture changes is the kind of a score's tempo marking: the
format's examples write `indication`, the library (which uses the full term in
kind literals) `tempo_indication`, and a map spelling it `indication` is
refused, naming the right spelling. Provenance is the other change: the
format writes it as an array of provenance entries, so the examples' prose
provenance is written as one entry each, a source file in `basis` and the
words in `note` (as the format's fixture of these maps writes them), and an
entry stating an actor by a bare name, which is no IRI, leaves the actor out.
An object instead of the array is refused. The third change: the format
names every definition (an oscillator states a definition's name or
`{use: name, …}`), so the plot cases whose examples write a definition in
place under `meter:` hold it as a named meter instead; the plots do not name
definitions and stay as copied.

A score's tempo indication may be words alone: an entry of a
`tempo_indication` map stating only `text: Allegro` (no `bpm`, no `per`) is
read and written back unchanged, and asking it for seconds is refused, since
it states no rate; a `steady` or `modelled` entry without `bpm` or without
`per` is refused on reading (section 2).

Positions on the timeline's axis keep the axis's number type: a recording's
`0.061` is a float and written back as the same JSON number, a score's
coordinate an exact value.

### 2. Every rejection (`test_metric_rejections.py`)

One test per malformed input, each asserting `ValueError` and a message that
names what is wrong: a layer list without a pulse first, or with a pulse
later; a grouping of zero, a negative size, a non-integral float, a boolean;
a beat role in a hypermeter and a hyperbeat role in a meter; an address naming
an oscillator that does not exist, one in a reading outside the varied chain,
one listed later than the oscillator using it, and a layer the oscillator does
not have; `varies` naming no reading; `use` and `overrides` naming no
definition; two elements with one ID; a provenance that is no array of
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
`Fraction` (the format writes a number). A rejection test that passes on a
different error would prove nothing, so each pins the message.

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
whose beats rows and weights are the expected values; the format states only
the beat groupings, so the tests complete each as the ((2,2),(2,3)) case is
built (an eighth pulse, a half-bar layer of two beats, a measure of two
halves), which the stated weights require. The plot of a
definition alone and the plot of a stretch of a reading are both compared.

Where the format's prose shows a plot with fewer rows than the full plot (the
phase keys in a hypermeter show three of its rows), those rows are asserted to
be rows of the full plot, character for character.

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
stated tempo (`0.061 + (m - 1) * 3/2`, the float `0.061` read exactly), and
the hyperbeat label and weight are those of the table; the seconds also print
as stated to three decimals. This proves addresses on the first oscillator
past the hypermeters' `until`, three hypermeters in succession and the
coordinate `from`.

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
  of the MeasureMap.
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
  exception is the first measure shorter than its nominal length: the
  pickup, which is compared with the reading's measure 0. After a measure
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

### 8. Default readings (`test_metric_default.py`)

`MetricMap.from_measure_map` generates, from a measure map's time signatures,
the metric map whose one reading is the default reading: one meter per
distinct signature and one oscillator per stretch of measures of one
signature. What proves it:

- **Every signature gives the stated layers.** For each signature of the
  format's table of default meters (2/4, 2/2, 3/4, 4/4, 5/4, 6/8, 6/4, 9/8,
  12/8, 15/8, 3/8, 3/16, 3+2/8), a one-measure map yields exactly one meter
  whose dictionary form equals the layer list the table gives, copied
  literally, under its stated name (`four_four`, `six_eight`,
  `three_plus_two_eight`, …). Equality of the whole list proves that no layer
  is added (no half-bar layer in 4/4, no finer pulse) and that the beat role
  sits on the stated layer: 3/8 and 6/8 have the same pulse, and only the
  role tells the one beat of 3/8 from the two of 6/8.
- **A change of signature is succession.** 4/4 for two measures, then 3/4,
  gives the form of the format's worked example of a change of meter: the
  first oscillator `until: {measure: 3}`, the second `from` an address on the
  first, `{<first>: {measure: 3}}`. The ID in the address is compared by
  reference (it is the first oscillator's ID), never by spelling. Two plots
  prove the placement: the generated oscillators read with the worked
  example's `four_four` (which has a half-bar layer) reproduce its plot
  character for character; read with the generated meters, the same plot
  without the half row, every measure start weighing 2 (measure and beat) and
  every other beat 1, since the default 4/4 has no half-bar layer.
- **A pickup is measure 0.** A first measure shorter than its signature ends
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
  or a cadenza has no oscillator, the next oscillator is placed by counting
  measures on the one before it (counted, not measured, as every irregular
  measure other than the pickup), and a warning names the measures left out.
- **The form is the format's.** Every generated map is written with
  `to_dict`, read back with `from_dict` and written again: the two
  dictionaries are equal.

### 9. The public names (`test_metric_exports.py`)

The functions and classes a user reaches for beside the metric map (the
comparison with a MeasureMap and its result classes, the metric map of a
list of beats, the two beat-table loaders) are named in the `__all__` of
their package's facade and of the root package, and each facade answers with
the very object its module defines: a name listed but bound to another
object, or reachable from one facade only, fails.
