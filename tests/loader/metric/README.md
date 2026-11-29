# Metric maps from corpora: validation logic

This document fixes, before any test is written, what the tests of metric
maps read from real sources must prove. It covers the sources of the
`metric` test corpus (`ensure_data("metric")`) and two sources other corpora
already hold: the Rekordbox export of the `audio` corpus and the
Performance Precision files of the `performance_precision` corpus. Every
expected value below is a fact of a source file or a value computed exactly
from such facts; none is taken from the library's own output.

## What a metric map holds, and what "reproduce" means

A timeline's metric map holds named **meters** and **hypermeters** (each a
list of **layers**, bottom-up: the first states the **pulse** as a note
value in whole notes, or `unknown`; every further layer a **grouping** of
units of the layer below), **readings** (each an array of **oscillators**,
one use of a meter, a hypermeter or both over a stretch of the timeline) and
optional **tempo maps**. A layer carries a **role** (`beat`, `measure`,
`hyperbeat`, `hypermeasure`) or a name. An oscillator starts where its cycle
starts unless `start_beat` names the beat it begins on (an integer is the
beat's label; a fraction `[n, d]` a share of a beat: `[5, 3]` is two thirds
through beat 1). The first oscillator of a reading starts at the timeline's
start or at a coordinate (`from: 0.082`); every later one at an
**address**, counts on the layers of a named oscillator. Counting: the first
cycle start within an oscillator is measure 1, what lies before it measure
0; beats are labelled within their measure.

Each case below states:

1. **The form** the loader or the default reading must yield, written out
   as the manifest writes it. The test writes this form by hand and
   compares it with what the library yields, key for key; minted IDs are
   compared by reference only (an address names the ID of the oscillator it
   counts on), never by spelling.
2. **The reproduction.** One layer of the reading is rendered as points on
   the timeline's axis, each with its address (measure, beat in measure).
   Reproducing a source means: the rendered points equal the source's rows
   **one for one, in order, none missing, none added**, in position and in
   address.

**Exactness.** On a seconds axis (number type float) a rendered time must be
the float nearest to the exact value: the test computes each expected time
as an exact decimal (`Fraction("0.082") + n * Fraction(60, 160)`) and
compares the rendered coordinate with its `float()`. A renderer that adds
0.375 to a running float 682 times fails (on this grid it drifts one unit in
the last place off at one beat). Where a source writes times as decimal strings,
the reproduction is also compared as text: the rendered time written with
the source's number of decimals equals the source's string. On a score axis
(number type fraction) every position is an exact `Fraction` of whole notes
or quarters, never a float.

**Faithfulness.** A loader states what its source states and nothing more:
a beat file that names no note value yields `pulse: unknown`; a source that
lists times yields an observed tempo map holding those times as written; a
source that states a rate yields a steady one.

## 1. Rekordbox grid: *See Me Coming*

**Sources.** `audio/moriero_dj_set/rekordbox.xml`, the `TRACK` named
`See Me Coming`: one row
`<TEMPO Inizio="0.082" Bpm="160.00" Metro="4/4" Battito="3"/>`,
`TotalTime="256"`. `metric/techno_corpus/01. See Me Coming.beats.csv`: the
same grid as a table of 683 beats.

**The form from the Rekordbox export.**

```yaml
meters:
  four_four:
    layers:
      - {pulse: [1, 4], role: beat}       # Metro="4/4": four quarters
      - {grouping: 4, role: measure}
readings:
  - provenance: [{method: imported, basis: [rekordbox.xml], note: "the TEMPO row"}]
    oscillators:
      - meter: {use: four_four, start_beat: 3}             # Battito="3"
        from: 0.082                                        # Inizio
tempo_maps:
  - kind: steady
    entries:
      - {at: 0.082, bpm: 160, per: [1, 4]}
```

The definition's name is the loader's; the test compares the definition
reached through the oscillator's `use`. `Battito` is the label of the first
beat (`start_beat: 3`), never a shift: a loader that wrote
`cycle_shift: [1, 2]` gives the same beat labels, but its cycle starts at
0.082 s, so the first two beats are counted into measure 1, not measure 0,
and the measure column fails.

**The reproduction.** The beat layer, rendered from 0.082 s up to the
track's `TotalTime` of 256 s, gives exactly 683 points. Point *n* (from 1)
equals row *n* of the CSV in all three of:

| Column | Expected for point *n* |
|---|---|
| `time` | `0.082 + (n − 1) · 0.375` s, exact; written with three decimals it is the CSV's string (`0.082`, `0.457`, `0.832`, …, `255.832`) |
| `measure` | 0 for *n* = 1 and 2 (before the first downbeat), then `⌊(n + 1) / 4⌋` (`1` at 0.832 s, `171` at 255.832 s) |
| `beat_in_measure` | `(n + 1) mod 4 + 1`: 3, 4, 1, 2, 3, 4, 1, … |

The next beat, 256.207 s, lies past the track's end and is not rendered:
684 points fail. The CSV's other columns are functions of these three and
are checked as a statement about the file, not the library: `beat_str` is
`measure|beat_in_measure`, `beat` is *n*, `is_first_in_measure` is `true`
exactly where `beat_in_measure` is 1, `tempo` is `160.000` on every row.

**The same table read as a beat table.** Read as a list of beats, the CSV
states labels and times and no note value, so it yields
`{pulse: unknown, role: beat}, {grouping: 4, role: measure}` with
`start_beat: 3` (the first row's `beat_in_measure`), `from: 0.082` and an
observed tempo map `per: pulse` of the 683 times as written. Its rendering
reproduces the same 683 rows; the two forms differ in pulse and tempo-map
kind only, and that difference is the check that neither loader invents or
drops what its source states.

## 2. RWC: an annotated beat file with no note value

**Source.** `metric/rwc_annotations/RWC_C025B.csv` (Bach, BWV 846, Fugue):
header `t;beat`, 108 lines, `0.590;2` to `125.550;1`, the labels cycling
2, 3, 4, 1 without a break.

**The form.**

```yaml
meters:
  four_beats:
    layers:
      - {pulse: unknown, role: beat}      # the file counts beats and states no note value
      - {grouping: 4, role: measure}
readings:
  - provenance: [{method: imported, basis: [RWC_C025B.csv], note: "the beat labels"}]
    oscillators:
      - meter: {use: four_beats, start_beat: 2}            # the first label
        from: 0.590
tempo_maps:
  - kind: observed
    per: pulse
    times: [0.590, 1.780, 2.870, 4.010, 5.170, …]          # all 108, as written
```

The grouping 4 is the largest label of the file. The observed map holds
exactly 108 times, in file order, each equal to the float of its decimal
string.

**The reproduction.** The beat layer renders 108 points: point *k* (from 0)
at the *k*-th time of the tempo map, labelled `(k + 1) mod 4 + 1`. Written
as `<time with three decimals>;<label>`, one per line under the header
`t;beat`, with a final line end, the rendering is the file **byte for byte**
(990 bytes). Counts that follow: three beats in measure 0, the first
downbeat (measure 1) at 4.010 s, 27 downbeats, the last line the downbeat
of measure 27. No point is rendered past 125.550 s: an observed map places
ticks only where it holds a time.

## 3. *Bass Kick*: hypermeter read from a form analysis

**Source.** `metric/tilia_analyses/bass_kick.tla` (TiLiA 0.5.15). Its beat
timeline `Measures`: 613 beats, 0.061 s to 229.561 s, 0.375 s apart, four
to a measure, measure 1 at the first beat, 154 measures (the last holds one
beat). Its hierarchy timeline `Form`: units on six levels (35, 21, 11, 7, 5
and 1 units from level 1 up).

**What the beat timeline yields.** Like the beat table of case 1, the beat
timeline states beat times and beats per measure and no note value:
`{pulse: unknown, role: beat}, {grouping: 4, role: measure}`, no
`start_beat` (the first beat is beat 1 of measure 1), `from: 0.061`, an
observed tempo map `per: pulse` of the 613 times as written. Rendered, it
gives the 613 beats with the file's measure numbers 1 to 154.

**The hand-written reading.** The analyst reads the form hierarchy as
hypermeter, every layer built up in twos: measure 1 precedes the first
strong bar; a sixteen-bar cycle runs over mm. 2–17, a four-bar unit over
mm. 18–21, the layers up to thirty-two bars from m. 22; the role
`hypermeasure` is on the four-bar layer. The test writes this form:

```yaml
meters:
  four_four:
    layers:
      - {pulse: [1, 4], role: beat}
      - {grouping: 2}
      - {grouping: 2, role: measure}
hypermeters:
  sixteen_bars:
    layers: [{pulse: [1, 1], role: hyperbeat}, {grouping: 2}, {grouping: 2, role: hypermeasure}, {grouping: 2}, {grouping: 2}]
  four_bars:
    layers: [{pulse: [1, 1], role: hyperbeat}, {grouping: 2}, {grouping: 2, role: hypermeasure}]
  thirty_two_bars:
    layers: [{pulse: [1, 1], role: hyperbeat}, {grouping: 2}, {grouping: 2, role: hypermeasure}, {grouping: 2}, {grouping: 2}, {grouping: 2}]
readings:
  - name: form hierarchy read as hypermeter
    provenance: [{method: inferred, basis: [bass_kick.tla], note: "nested units of the form hierarchy, built up in twos"}]
    oscillators:
      - id: A
        meter: four_four
        from: 0.061                                        # the first beat of the recording
      - hypermeter: {use: sixteen_bars, start_beat: 16}    # m. 1 is the last bar of a cycle
        from: {A: {measure: 1}}
        until: {A: {measure: 18}}
      - hypermeter: four_bars
        from: {A: {measure: 18}}
        until: {A: {measure: 22}}
      - hypermeter: thirty_two_bars
        from: {A: {measure: 22}}
tempo_maps:
  - kind: steady
    entries:
      - {at: 0.061, bpm: 160, per: [1, 4]}
```

(`A` stands for the first oscillator's ID.) What proves it:

- **The beats agree.** The steady map renders the beat layer at exactly the
  613 times of the file's beat timeline (`0.061 + k · 0.375`, exact, and as
  three-decimal strings), with the file's measure numbers at its downbeats.
- **The boundaries are the file's.** The addresses `{A: {measure: 18}}` and
  `{A: {measure: 22}}` resolve to 25.561 s and 31.561 s, the starts of the
  file's level-3 units `pre-drop` and `1st chorus`, its two boundaries
  between the stretches of the reading.
- **Hyperbeats and weights at the downbeats**, exactly:

| measure | seconds | hyperbeat | weight |
|---|---|---|---|
| 1 | 0.061 | 4 | 3 |
| 2 | 1.561 | 1 | 7 |
| 3 | 3.061 | 2 | 3 |
| 4 | 4.561 | 3 | 4 |
| 6 | 7.561 | 1 | 5 |
| 10 | 13.561 | 1 | 6 |
| 17 | 24.061 | 4 | 3 |
| 18 | 25.561 | 1 | 5 |
| 21 | 30.061 | 4 | 3 |
| 22 | 31.561 | 1 | 8 |
| 26 | 37.561 | 1 | 5 |
| 30 | 43.561 | 1 | 6 |
| 38 | 55.561 | 1 | 7 |
| 54 | 79.561 | 1 | 8 |

A reading whose hypermeter counted from 1 at m. 1 (no `start_beat`) fails
the table at m. 1; one whose sixteen bars were a single grouping of 16
instead of four groupings of 2 fails the weights at mm. 2, 4, 6 and 10.

*Ao Céu* and *Bye Bye* (`ao_céu.tla`, `bye_bye.tla`) are checked at the beat
layer only, as above: 741 and 781 beats from 0.092 s and 0.035 s, 0.375 s
apart, measures 1 to 186 and 1 to 196, the first beats equal to the
`Inizio` of the tracks' Rekordbox grids in
`audio/hard_techno/rekordbox_data.xml` (`Battito="1"`). No hypermeter
reading is stated for them (below).

## 4. Fast and slow 3/8: Mozart, K. 280, third movement

**Sources.** `metric/when_in_rome/K280/3/`: `score.mxl` (3/8, measure 0 a
pickup of one eighth); `analysis.txt` (the DCML analysis, beats counted in
dotted quarters, first chord `m0 b1.67`); `analysis_automatic.rntxt` and
`analysis_DT.txt` (beats counted in eighths, first chord `m0 b3` in both).

**The two forms.** One bar, the same ticks, the role `beat` on different
layers:

```yaml
meters:
  fast_three_eight: {layers: [{pulse: [1, 8]}, {grouping: 3, role: [beat, measure]}]}   # one beat to the bar
  slow_three_eight: {layers: [{pulse: [1, 8], role: beat}, {grouping: 3, role: measure}]} # three beats to the bar
readings:
  - name: dotted-quarter beats (analysis.txt)
    oscillators:
      - meter: {use: fast_three_eight, start_beat: [5, 3]}
  - name: eighth beats (analysis_automatic.rntxt)
    oscillators:
      - meter: {use: slow_three_eight, start_beat: 3}
```

The default reading generated from the score's signature 3/8 (numerator 3,
unit shorter than a quarter: one beat, the measure) is the fast one, with
`start_beat: [5, 3]`.

**What proves it.**

- **Both start beats place the first downbeat one eighth after the start**,
  where the score's measure 1 begins: the pickup is measure 0 in both
  readings, and the comparison with the score's MeasureMap reports no
  difference for it.
- **The plots from the start, at the eighth pulse**, exactly:

```
fast:   beat/measure  . x . . x . .
               pulse  x x x x x x x
              weight  1 2 1 1 2 1 1

slow:        measure  . x . . x . .
                beat  x x x x x x x
               beats  3|1 2 3|1 2 3
              weight  1 2 1 1 2 1 1
```

  The weights are equal; the readings differ only in which layer is
  counted as beat. A position query gives one beat per measure in the fast
  reading and three in the slow one (the beat ticks from `{measure: n}` to
  `{measure: n + 1}`, for the first measures); the address
  `{measure: 1, beat: 1}` names the same instant in both, the start of the
  score's measure 1 (half a quarter from the start).

  No loader reads RomanText, so the test writes both readings by hand on the
  score's timeline (quarters, exact), as one map with the two meters, and
  compares the written form with the map's dictionary form. The fast one
  equals the default reading generated from the score's measures (meter
  layers and `start_beat`); each reading is compared with the score's
  MeasureMap, which reports no difference, its first pair the pickup
  (measure 0, half a quarter long).
- **The slow start beat is the file's**: `m0 b3` is the integer label 3,
  `start_beat: 3`. The fast start beat comes from the score's pickup under
  the fast meter, not from the label `b1.67`: decimal RomanText beats are
  not read (below). The label is checked in one direction only: 5/3 written
  with two decimals, rounding half up, is the string `1.67`.

## 5. Changing meters, a pickup, a stretch without beats: Chopin, Op. 9 No. 2

**Sources.** `performance_precision/`: `Chopin Nocturne Op. 9 No. 2.meter`
(`0 12/8`, `33 3/4`, `35 2/4`, `36 12/8`); the score's measures (the
`.json` and `.mei`: 38 measures, 0 to 37); the beat files
`Alignments/Chopin_<performer>_beats.csv` of seven performers and the bar
files `…_bar.csv`. Positions are labels `measure+offset`, the offset in
whole notes from the measure's downbeat (`0+11/8`, `1+0/1`, `1+1/8`).

**The form, the default reading from the signatures.**

| From | Signature | Layers | Start |
|---|---|---|---|
| m. 0 | 12/8 | `[{pulse: [1, 8]}, {grouping: 3, role: beat}, {grouping: 4, role: measure}]` | `start_beat: [14, 3]`: the pickup `0+11/8` lies two thirds through beat 4 |
| m. 33 | 3/4 | `[{pulse: [1, 4], role: beat}, {grouping: 3, role: measure}]` | at the downbeat of m. 33 |
| m. 35 | 2/4 | `[{pulse: [1, 4], role: beat}, {grouping: 2, role: measure}]` | at the downbeat of m. 35 |
| m. 36 | 12/8 | as the first | at the downbeat of m. 36 |

Each oscillator but the last ends (`until`) where the next begins, and each
later one is placed by an address on the oscillator before it.

**What proves it.**

- **The measures are the score's.** The reading's measure layer, over its
  four oscillators in succession, gives 38 measures: measure 0 of 1/8 (the
  pickup, before the first downbeat), mm. 1–32 of 3/2, mm. 33–34 of 3/4,
  m. 35 of 1/2, mm. 36–37 of 3/2 whole notes; the comparison with the
  score's MeasureMap reports no difference.
- **Every beat row lands on a tick.** Each beat file has 376 rows: one in
  m. 0 (`0+11/8`), twelve in each of mm. 1–31 (`m+k/8`, *k* = 0 … 11), three
  in m. 32 (`32+0/1`, `32+3/8`, `32+3/4`), none in mm. 33–37. Every label is
  the address of a pulse tick (eighth) of the first oscillator, at the exact
  position `measure start + offset`; the rows of mm. 0–31 are **all** the
  pulse ticks there, in order (373 ticks, one row each). The same holds for
  the seven performers' files (Ashkenazy, Barenboim, Freire, Horowitz,
  Pollini, Rachmaninoff, Rubinstein: every `Chopin_*_beats.csv` of the
  corpus), each read on its own; their labels are identical.
- **Every bar row is a downbeat**: the 32 rows `1+0/1` … `32+0/1` of each bar
  file are the measure ticks of mm. 1–32.
- **A stretch without beats.** No beat row lies in mm. 33–37, where the
  reading still has ticks: the meters there are the score's statement, the
  beat files state no time for them.

## 6. Stored against printed signature: Couperin, *Courante* (Concert No. 11)

**Source.** `metric/dcml/couperin_concerts/`: the score `c11n04_courante`
stores 6/4 and prints 3/2 (`<sigN>6</sigN> <sigD>4</sigD>` with the
displayed text `3` over `2`). Its measures table: a pickup of an eighth
(`act_dur` 1/8, `mc_offset` 11/8), bars of 3/2 whole notes.

**Two readings of the same bars.**

```yaml
meters:
  six_four:  {layers: [{pulse: [1, 4]}, {grouping: 3, role: beat}, {grouping: 2, role: measure}]}  # stored
  three_two: {layers: [{pulse: [1, 2], role: beat}, {grouping: 3, role: measure}]}                 # printed
readings:
  - name: stored signature (the default reading)
    oscillators:
      - meter: {use: six_four, start_beat: [17, 6]}    # 11/8 = beat 2 (from 3/4) + 5/6 of a dotted half
  - name: printed signature
    oscillators:
      - meter: {use: three_two, start_beat: [15, 4]}   # 11/8 = beat 3 (from 1) + 3/4 of a half
```

**What proves it.**

- **The measure layers are identical**: in both readings the first downbeat
  lies one eighth after the start and every measure is 3/2 long, so both
  agree with the MeasureMap in count and length over the checked measures
  (`mc` 1–7 and 10–17; see below). The stored reading written here equals
  the default reading generated from the measures table (meter layers and
  `start_beat`), and the score file states the pair on every staff: one
  `TimeSig` each, `sigN` 6, `sigD` 4, `textN` 3, `textD` 2.
- **The beat layers differ**: inside a bar the stored reading has beats at
  0 and 3/4, the printed one at 0, 1/2 and 1 (whole notes from the
  downbeat).
- **Both meters at once.** One reading holding both oscillators, overlapping
  over the whole piece (the second
  `{meter: {use: three_two, start_beat: [15, 4]}, from: {A: {measure: 0}}}`:
  it begins where the first does, measure 0 being the pickup), has at the
  quarter ticks of every checked bar (the measures 1 and up that the
  comparison matches) the weights
  `4 1 2 2 2 1`: the measure ticks once for both, the dotted halves and the
  halves each add one, the quarter pulse one. These are the weights of a
  bar whose dotted-quarter and quarter layers are stacked through a
  fractional grouping, at twice the note values.

## 7. Changing and doubled signatures: Ravel, *Noctuelles* and *Alborada del gracioso*

**Sources.** `metric/dcml/ravel_piano/`: scores and measures tables.
*Noctuelles*: 132 measures, 33 stored signatures (listed in
`metadata.tsv`), the 6/8 at mm. 16 and 98 printed as the pair "6/8 3/4".
*Alborada*: 229 measures, 17 stored signatures (6/8, 3/8, 9/8, 3/4), none
printed otherwise.

**The default readings** have one oscillator per stored signature, in
succession, and a new one after each measure of irregular length (the meter
restarts at the next measure; `tests/timelines/metric_map/README.md`,
section 8), each with the layers its signature gives:

| Signature | Layers |
|---|---|
| 2/4, 3/4, 4/4, 5/4 | `[{pulse: [1, 4], role: beat}, {grouping: n, role: measure}]`, *n* the numerator |
| 5/8 | `[{pulse: [1, 8], role: beat}, {grouping: 5, role: measure}]` |
| 3/8 | `[{pulse: [1, 8]}, {grouping: 3, role: [beat, measure]}]` |
| 6/8, 9/8 | `[{pulse: [1, 8]}, {grouping: 3, role: beat}, {grouping: n ÷ 3, role: measure}]` |

**What proves it.**

- **Changes at the score's measures**: in *Noctuelles* the oscillators of
  mm. 13 (3/8), 14 (5/8) and 16 (6/8) begin at the downbeats of those
  measures, and the one of m. 16 ends where m. 20 begins, after m. 19, the
  first measure of irregular length (a 6/8 bar of 4 quarters); in
  *Alborada* the oscillators of mm. 30 (3/8), 31 (9/8), 35 (6/8), 36 (9/8)
  and 41 (6/8) do, the last ending where m. 59 begins, after m. 58 (a 6/8
  bar of 7/2 quarters). Over the whole of both pieces the measure layer
  has its downbeats where the measures table puts the score's (each on an
  oscillator of its bar's meter), as section 8 of
  `tests/timelines/metric_map/README.md` states it.
- **The doubled signature is two meters at once.** A reading of the printed
  signatures holds, from m. 16, a 6/8 and a 3/4 oscillator overlapping.
  Both bars are 3/4 of a whole note long, so the measure ticks once; at the
  eighth ticks of each of mm. 16–18 the weights are `4 1 2 2 2 1` (measure,
  dotted quarters of 6/8, quarters of 3/4, the eighth pulse). The reading
  varies the default one and adds the 3/4 oscillator over the stretch of the
  printed pair, `{meter: three_four, from: {S: {measure: 1}}, until: {S:
  {measure: 6}}}`, `S` the 6/8 oscillator of m. 16, which itself ends
  earlier, where m. 20 begins (after the irregular m. 19), while the 3/4
  counts on past it. The 3/4 measures begin at the score's downbeats of
  mm. 16–18. The pair is the file's: on both staves of the score the
  `TimeSig` of `mc` 16 and of `mc` 98, and no other, states `sigN` 6,
  `sigD` 8 with the text `6  3` over `8  4`.

## Not checked

- **Measures of irregular length.** The comparison with the MeasureMap
  covers count and lengths of regular measures and a pickup (measure 0);
  other measures whose length differs from their signature are listed as
  not checked, and the tests assert only the agreement before them (or
  after a split that adds up to a whole bar). In this corpus: K. 280/iii
  m. 77 with `X1` (one bar split at a repeat) and m. 190 (a quarter);
  Couperin `mc` 8 and 9 (measure 7 split at a repeat; they add up to 3/2,
  and mc 10–17 agree again), `mc` 18 (first ending, 11/8; voltas are not
  modelled, so `mc` 19–20 are not checked either) and `mc` 21 (final,
  11/8); *Noctuelles* mm. 19, 31, 36, 51, 103, 115, 120, 121;
  *Alborada* mm. 58, 70, 71, 72, 74, 80, 86, 88, 96, 191, 195, 228, 229.
  The default readings themselves restart their meter after each of them,
  so the measures after them are met again (checked in
  `tests/timelines/metric_map/`).
- **Decimal beats of RomanText** (`b1.67`) are not turned into fractions;
  only integer beat labels (`b3`) are read as start beats.
- **Hypermeter of *Ao Céu* and *Bye Bye*.** Their form analyses are in the
  corpus, but no hypermetric reading is stated for them; reading flat or
  partial segmentations as hypermeter would be mere grouping. Only their
  beat layers are checked.
- **The second 6/8 3/4 stretch of *Noctuelles*** (mm. 98–104) and the 6/8
  against 3/4 bars of *Alborada* (from m. 71) are not read as doubled
  signatures.
- **Seconds in the stretch without beats** of the Chopin performances
  (mm. 33–37) and in m. 32, where the beat files hold three of twelve
  eighths: the tests check the positions of the rows that exist, not what
  a tempo map answers between them.

## 8. Beat tables and beat timelines: times and labels read as a metric map

**Sources.** The RWC beat file of case 2, the beat table of case 1 read as
a list of beats, the beat timelines of the three TiLiA files of case 3, and
the beat timeline `Takte` of the TiLiA export of Bruckner's Fifth Symphony,
Scherzo (`score/bruckner5_scherzo/harnoncourt/Bruckner5_Scherzo.json`), whose
1146 beats each also state their measure and beat. Every one of them lists
beats in time order, each with a time and its label within its measure: the
RWC file and the table write the label in a column; a TiLiA beat timeline
states how many beats each of its measures holds (`beats_in_measure`), so
the beats of a measure are labelled 1 to that number, in time order.

**The rules**, the same for every such source (one reading, built once for
all of them):

1. **Measures.** A measure begins at the first beat and at every beat
   labelled 1. Inside a measure the labels count up by one: from 1, except
   in the first measure, which may begin later (a pickup: `2, 3, 4`).
2. **Beats per measure.** A measure that another follows holds as many
   beats as its last label; this holds for a pickup too (`2, 3, 4` before a
   `1` is the end of a measure of four). The last measure may be cut off by
   the end of the source: it keeps the beats per measure of the measure
   before it unless its last label is larger.
3. **Meters.** One meter per number *n* of beats per measure,
   `[{pulse: unknown, role: beat}, {grouping: n, role: measure}]`, named by
   the number in words (`three_beats`, `four_beats`).
4. **Oscillators.** One per run of measures with the same *n*. The first
   starts `from` the first time, with `start_beat` the first label where it
   is not 1. Each later one starts at an address on the oscillator before
   it, `{<previous>: {measure: m}}`, *m* the count on that oscillator of the
   first measure with the new *n* (a pickup is measure 0, the first
   downbeat measure 1: after a pickup and two measures, as after two
   measures without one, *m* is 3); the oscillator before ends there,
   `until: {measure: m}`.
5. **Times.** One observed tempo map `per: pulse` holding every time, in
   order, as the source writes it (the float of its decimal string): an
   unknown pulse counts beats, so the *k*-th time is the *k*-th beat,
   whichever oscillator it belongs to.
6. **Refusals.** A label that is no integer, below 1, or does not count up
   by one inside a measure (a skipped beat `1, 2, 4`, a repeated one), a
   source listing different numbers of times and labels or no beat at all,
   times that do not increase, and a TiLiA beat timeline whose measures hold
   more or fewer beats than it lists: each is refused with an error naming
   the row (or the counts), never read as something else.

**The reproduction.** Rendered at the beat layer, oscillator after
oscillator, without naming an end (an observed tempo map ends where its
times end), the map gives back every row of its source: the time (the
same float, and written with the source's decimals the same string), the
measure count and the label. On the sources of this corpus, which hold one
meter each:

| Source | Meter | `start_beat` | `from` | Beats | Measures |
|---|---|---|---|---|---|
| `RWC_C025B.csv` | `four_beats` | 2 | 0.590 | 108 | 0 to 27, the file byte for byte as in case 2 |
| `01. See Me Coming.beats.csv` | `four_beats` | 3 | 0.082 | 683 | 0 to 171, the columns `measure` and `beat_in_measure` |
| `bass_kick.tla` | `four_beats` | none | 0.061 | 613 | 1 to 154; the last measure holds one beat |
| `ao_céu.tla` | `four_beats` | none | 0.092 | 741 | 1 to 186; the last measure holds one beat |
| `bye_bye.tla` | `four_beats` | none | 0.035 | 781 | 1 to 196; the last measure holds one beat |
| `Bruckner5_Scherzo.json`, `Takte` | `three_beats` | none | 0.503632128238678 | 1146 | 1 to 382, see below |

For the TiLiA files the rendered measure counts equal the file's
`measure_numbers` and the labels the place of each beat in its measure.
The map counts measures; the numbers TiLiA displays are labels, and
Bruckner's skip 133 and 134 (its 382 measures are numbered 1 to 384): the
*k*-th counted measure is the *k*-th of `measure_numbers`, and under that
numbering every beat's rendered measure and label equal the `measure` and
`beat` the component states, except the last: it states beat 2 a second
time (`384, 1`, `384, 2`, `384, 2`), where `beats_in_measure` gives its
measure three beats and the reading labels it 3.

**Bass Kick's hand-written reading against its beat timeline** (case 3).
The steady tempo map reads the written `from: 0.061` and `at: 0.061` as the
decimal they write, so the beat *k* lies at the float of the exact
`Fraction("0.061") + k · 3/8`. All 613 equal the file's beat times, as
floats and written with three decimals as strings; the first four are 0.061,
0.436, 0.811 and 1.186 (the third, read from the float of 0.061 rather than
from its decimal, would be 0.8109999999999999). The
boundaries (25.561 s and 31.561 s) and the downbeats of the table are equal
as floats as well as strings.
The map names the timeline the same loader builds for the beats, and the
beats stay that timeline's events (one per row, in order). A round trip of
every created map through its dictionary form gives the same dictionary.

**The timeline of the beats holds their map.** One source, one timeline ID:
the map a beat table or a TiLiA beat timeline states names the timeline
created for it, and that timeline holds it (`Timeline.add_metric_map`
refuses a map naming another timeline, so a loader that minted two IDs could
not attach its map). Two loaders of one file with one `seed=` are called in
the two orders (timeline first, map first): both timelines have one ID, both
maps name it and are equal, IDs included, and each timeline holds its
loader's map. The timeline then reaches a manifest: `to_dict()` passes
`timetoshare.validate` (the provenance basis is the file name as an IRI
reference, see below), lists exactly one metric map naming the
timeline, and reads back through `Timeline.from_dict` as a timeline holding
an equal map that writes the same dictionary. A beat table given its
timeline's ID holds a map of its own naming that ID: two timelines of one
beat table given two IDs hold two maps whose IDs (map, reading,
oscillators, tempo map) share none, so one bundle takes both timelines
(it refused two elements of one ID), and each map equals the loader's own
map once IDs are compared by reference; the same ID given twice gives the
same map. Rows that have no reading as a metric map are refused by
`create_metric_map` (rule 6) and leave the timeline without one, with a
warning.

**Only that refusal is warned about.** Every refusal of rule 6 is a
`NoMetricReadingError` (a `ValueError`), the one error the loaders turn into
a warning; any other error building a map propagates. The test makes the
builder raise a plain `ValueError` (a defect, not a refusal of the rows) in
a beat table loader and a TiLiA loader: `create_timeline` raises it rather
than warning. Each refusal of rule 6 is checked to be a
`NoMetricReadingError`, and the times that do not increase are refused
naming the row before the tempo map is built.

**The basis names the file as an IRI reference.** Every loader that writes a
file name or a relative path as a `basis` (the beat tables, TiLiA, Rekordbox,
and the description loaders of MEI headers and MELD graphs) writes it through
one rule: a character an IRI reference's path admits stays as written, every
other is percent-encoded as UTF-8. So `ao_céu.tla` is written as is (the
three TiLiA maps state their file name unchanged) and `01. See Me
Coming.beats.csv` as `01.%20See%20Me%20Coming.beats.csv`. Encoded are white
space (a space, a tab, a no-break space, a byte-order mark), control
characters, the ASCII characters `"`, `#`, `%`, `<`, `>`, `?`, `[`, `\`,
`]`, `^`, the backtick, `{`, `|` and `}`, code points outside RFC 3987's
`ucschar` (a private-use one), a `:` in the first segment and a leading `@`.
The sub-delimiters `!$&'()*+,;=`, `~`, an `@` elsewhere and a `:` after a
`/` stay. Each case is a test: the reference is the expected string, and it
passes `timetoshare.validate` as the basis of the Bass Kick map's reading.
Where the name as written is refused there (white space, the byte-order
mark, `a:b.csv`, whose `a` reads as an undeclared prefix, a leading `@`, a
leading `_:`), the test also pins that refusal, which shows the encoding is
needed.

**Changes of meter** occur in no source of this corpus; synthetic tables of
whole-number times prove the rules 2 and 4: `1 2 3 4 1 2 3 4 1 2 3 1 2 3`
gives `four_beats` until measure 3, then `three_beats` from measure 3 of the
first, rendered measures `1 1 1 1 2 2 2 2` and `1 1 1 2 2 2`; `3 4 1 2 3 1 2
3` gives a pickup under `four_beats` (`start_beat: 3`) until measure 1, then
`three_beats` from measure 1 of the first; `1 2 3 4 1` keeps one meter
(the last measure is cut off) and `1 2 3 1 2 3 4` changes to `four_beats`
for the last measure. Each refusal of rule 6 has its own case.

**Not checked: gaps.** Labels show a missing beat inside a measure (`1, 2,
4`), which is refused. They do not show a missing stretch that begins at a
downbeat: `1 2 3 4 1 2 3 4` with the times of a whole measure left out
between the two is read as two consecutive measures, and a measure of
which only its first beat is listed (`… 4, 1, 1, 2 …`) as a measure of one
beat, a change of meter. The beat files of the Performance Precision
corpus, which hold no beats in mm. 33–37, label positions as
`measure+offset` and are not beat tables of this kind.
