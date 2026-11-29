# Metric map tests

The tests of `timetoalign/timelines/metric.py` and `metric_plot.py`: the metric
map value (meters, hypermeters, readings, oscillators, tempo maps), its
dictionary form, its queries and its text plots.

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
and on a reference; inline definitions; readings with `name`, `provenance`,
`varies`; oscillators with `meter`, `hypermeter`, both, `from` as a coordinate
and as an address, `until` with and without an oscillator ID, `overrides` as
`true` and as a definition's name; tempo maps of the four kinds. The one
spelling the fixture changes is the kind of a score's tempo marking: the
format's examples write `indication`, the library (which uses the full term in
kind literals) `tempo_indication`, and a map spelling it `indication` is
refused, naming the right spelling.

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
definition; two elements with one ID. A rejection test that passes on a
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
