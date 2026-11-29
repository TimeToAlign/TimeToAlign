# Rekordbox Loader Tests - Validation Strategy

This document explains **how** the tests prove the Rekordbox loader correct
under the TimeToAlign! Zero Tolerance Validation Policy. Every anchor is derived
directly from the ground-truth data files and stated as an exact value with no
range or approximation.

## The seconds timeline, the metric map and the measure map

The loader keeps the two-phase contract: ``load()`` reads the XML, and every
``create_*`` method builds from the parsed tracks without a file path. Besides
the timelines it creates two structures per track, in the same pairing as
``create_timeline()`` / ``create_timelines()``:

- ``create_metric_maps()`` / ``create_measure_maps()`` return one ``MetricMap``
  / ``MeasureMap`` per collection track, in XML order, so index ``i`` belongs to
  ``tracks[i]`` and to ``create_timelines()[i]``.
- ``create_metric_map()`` / ``create_measure_map()`` return the only loaded
  track's, and refuse an ambiguous collection with the message
  ``create_timeline()`` gives, naming every available track.
- With nothing loaded, the plural methods raise ``RuntimeError`` as
  ``create_timelines()`` does.

**The beat grid is the metric map, rendered.** A track's ``TEMPO`` rows are a
meter, a start beat and a tempo map (section (i)); the beats of the grid are
the beat layer of the map's one reading, rendered on the seconds axis with
their addresses (measure, beat in measure). Beats are not events and have no
IDs. The measure map and the timeline's floating-measure (``fm``) anchors are
built from that rendering, so the three must agree exactly: for every
downbeat ``m`` of the rendering, the measure map holds measure ``m`` and the
timeline's ``fm`` conversion reads ``float(m)`` at the downbeat's seconds. A
loader that built either from a second walk over the ``TEMPO`` tags, with a
boundary rule of its own, breaks the agreement at a grid change. Each call
builds the measure map anew from the parsed tracks, so two calls return equal
objects, and the plural method's only entry equals the singular result. The
metric map is built once per track (section (i), *The track's timeline holds
its map*), so every call returns the same map.

**The measure map stays off the seconds timeline.** Its measures are anchored
in quarter notes, which a seconds axis cannot carry: the seconds timeline's
``measure_map`` is ``None`` and its manifest names no measure map (no
``MeasureRecordMap``, an empty ``measure_maps``). Rekordbox TEMPO data states
no score repeat, jump, break, or target marker, so the bound flow-control
registry must have exactly zero breaks, zero jumps and zero markers, written
as an empty ``flow_control``. A JSON round trip of the seconds timeline must
reproduce its payload exactly. The synthetic single-track fixture fixes the
measure map ``create_measure_map()`` returns from its TEMPO grids: exactly four
measures, row IDs ``"1"`` to ``"4"``.

**A measure's length in quarters is its stretch at the stated rates.** A
measure runs from its first rendered beat to the next measure's first beat
(the last one to ``TotalTime``), and its length is that stretch of seconds
read at the rate of the ``TEMPO`` row in force at each moment (``Bpm`` beats of
``1/denominator`` a minute). A bar across which a row moves its anchor is
therefore a few thousandths of a quarter over or under its four beats (the
specimen's mix holds such bars, e.g. `1507/375` quarters in a 4/4 bar), while
the metric map counts four beats in it, the last held until the next anchor
(section (i)).

**Grids that sound no beat state no measures.** A track whose rendering holds
no beat before ``TotalTime`` states no measures: ``create_measure_map()`` and
``create_timeline()`` (whose ``fm`` anchors need the map) both raise ``grids
state no measures``, while ``create_metric_map()`` still returns the map,
which is a true statement of the source.

**A beat grid raises no notation warnings.** Building a floating-measure
lattice from a score warns about bars that do not add up to their nominal
length. A Rekordbox track's bars are cut from a DJ beat grid: where a grid
changes tempo inside a bar, that bar is a few thousandths of a quarter over or
under four quarters, which says nothing doubtful about the source. Loading the
specimen and building its bundle, measure maps and metric maps therefore
records no `UserWarning` at all; a loader that built its `fm` anchors through
the public, warning lattice constructor lists those bars and fails.

**A grid's first bar starts on its downbeat.** Floating measures read a short
first measure that states no offset as an anacrusis (the lattice's own
convention). A beat grid states where its bars begin: a bar from one
downbeat to the next starts at offset 0 of its bar, so every such measure
states the offset 0 (`stated_offset` answers `0`), and only the pickup a
grid opening on `Battito` above 1 begins states its own offset. Beat-grid
rounding can leave the first bar a hair short; it must still read 1.0 at its
downbeat. What proves it: grids `(0, 60, 4/4, 1)` and `(3.99, 60, 4/4, 1)`,
`TotalTime 11.99`. At 60 BPM a quarter is a second, so the bars are `[0,
3.99)`, `[3.99, 7.99)` and `[7.99, 11.99)`: 399/100, 4 and 4 quarters, the
first `0.01` quarters short of its 4/4 bar. The map's three measures answer
`stated_offset` 0 each, `with_anacrusis_offsets()` returns the map itself,
the timeline's `fm` anchors are `0 → 1.0`, `3.99 → 2.0`, `7.99 → 3.0`,
`11.99 → 4.0`, and the lattice built from `create_measure_map()` with
`QuartersToFloatingMeasures.from_measure_map` has the knots `0, 3.99, 7.99,
11.99` under the ordinals `1, 2, 3, 4`, warns nothing and lists no doubt.
Read as an anacrusis, the first bar would sit at offset `0.01` in a bar 0:
the lattice would count from 0, read the first downbeat `0.002` and every
later bar one lower, and the anchor at the end of the track would fall back
onto the last downbeat's.

## Ground-truth data files

**`rekordbox.xml`** (`ensure_data("audio")/moriero_dj_set/`) — a Rekordbox library export.

| Fact | Value |
|------|-------|
| Collection ``TRACK`` elements | **38** (the ``COLLECTION Entries`` attribute still reads 46, from before the export was curated — the elements are what counts) |
| ``TRACK`` elements carrying ``TEMPO`` tags | 38 (every collection track has ≥ 1) |
| Total ``TEMPO`` tags | **147** |
| The mix track ``TrackID`` | **147337955** |
| Mix ``Name`` | ``001-samuel_moriero-impact_halloween_xxl_2025_full_set`` |
| Mix ``TotalTime`` | **5277** (seconds) |
| Mix ``TEMPO`` tag count | **14** |
| Mix first ``TEMPO`` | ``Inizio 0.333``, ``Bpm 160.00``, ``Metro 4/4``, ``Battito 4`` |

**`rekordbox_data.xml`** (`ensure_data("audio")/hard_techno/`) — the Rekordbox
grids of three hard-techno tracks, one ``TEMPO`` row each, all ``Bpm 160.00``,
``Metro 4/4``, ``Battito 1``: *Ao Céu* (``Inizio 0.092``, ``TotalTime 279``),
*Bye Bye* (``0.035``, ``294``), *Bass Kick* (``0.061``, ``231``). **The file is
not well-formed XML**: the ``COLLECTION`` element is never closed (``</COLLECTION>``
is missing before ``</DJ_PLAYLISTS>``), so the XML parser refuses it as it is.
The tests read a copy written to ``tmp_path`` with the one missing end tag
added and nothing else changed; that the loader refuses the file as shipped is
asserted too, so the test notices when the corpus file is repaired.

**`01. See Me Coming.beats.csv`** (`ensure_data("metric")/techno_corpus/`) —
the grid of the track ``See Me Coming`` as a table of 683 beats (``time``,
``beat_str``, ``beat``, ``beat_in_measure``, ``is_first_in_measure``,
``measure``, ``tempo``).

**The TiLiA beat timelines** (`ensure_data("metric")/tilia_analyses/`,
``bass_kick.tla``, ``ao_céu.tla``, ``bye_bye.tla``): 613, 741 and 781 beats from
0.061 s, 0.092 s and 0.035 s, 0.375 s apart, four to a measure, measures 1 to
154, 186 and 196 (the last holds one beat).

**`tracks-to-mix.csv`** — an authored mapping of source tracks onto the mix.

| Fact | Value |
|------|-------|
| Data rows | **96** |
| Columns | ``track``, ``track_start_bar``, ``mix_start_bar``, ``track_end_bar``, ``mix_end_bar``, ``track_loop``, ``analysis`` |
| ``track`` labels | XML ``Name`` prefixed with ``"NN. "`` (a number, a dot, a space) |

---

## (a) `TEMPO` -> beat-grid semantics

**Ground truth.** Each ``TEMPO`` tag opens a **beat grid** on the track's physical
(seconds) timeline.

**Semantics a correct reader must encode.**

- A grid opens at ``Inizio`` seconds, carries tempo ``Bpm`` and meter ``Metro``,
  and its first beat (the beat *at* ``Inizio``) is beat number ``Battito`` of a
  measure. In ``4/4``, ``Battito`` ranges over 1..4.
- **``Battito`` fixes the first measure boundary.** ``Battito 1`` means ``Inizio``
  is itself a downbeat (a measure boundary). ``Battito B`` with ``B ≠ 1`` means the
  grid opens *mid-measure*; the next downbeat arrives ``(Metro − B + 1)`` beats
  later. For the mix's first grid (``Battito 4``, ``Bpm 160.00`` → beat 0.375 s),
  the first beat at ``0.333`` s is beat 4, and **the next beat begins a new
  measure** at ``0.333 + 0.375 = 0.708`` s. The bar containing ``Inizio`` is a
  truncated pickup (only beat 4 falls inside the grid).
- **Measure numbers rise monotonically across all grids of one track.** A pickup is
  the represented tail of nominal bar 0, and the first full downbeat is bar 1. The
  measure counter is continuous: a new grid does **not** reset it. Each downbeat
  increments the measure number; across grid boundaries the count only ever
  increases.
- A grid **ends** at the next grid's ``Inizio``, or at the track ``TotalTime`` for
  the last grid.
- **Boundary precedence: the half-beat rule.** A beat of one grid that falls
  within **half of that grid's beat duration** before the next grid's ``Inizio``
  **is** the next grid's anchor beat, displaced, and is not counted separately.
  At exactly half a beat the beat is kept. The rule applies at grid boundaries
  only, never at ``TotalTime``, where the last grid simply stops
  (``instant < TotalTime``).

  **Why exact-equality precedence is not enough.** ``Inizio`` is rounded to
  three decimals, and moving a grid's anchor to the right freezes the beats to
  its left without inserting a fill-in, so the displaced beat and the anchor
  are a hundredth of a second apart rather than equal. Counting both invents a
  bar and shifts every measure number after it.

  **The rule is a heuristic** and is documented as one: what the source program
  does for anchor displacements beyond half a beat has not been studied, so
  nothing is asserted there.

---

## (b) Per-grid bar-span derivation for the mix (14 grids)

**Ground truth.** The mix has 14 grids. In ``4/4`` a bar is 4 beats. At
``Bpm 160.00`` a beat is ``60 / 160 = 0.375`` s and a bar is ``4 × 0.375 = 1.5`` s.

**Derivation.** Each grid's span in seconds is ``next Inizio − this Inizio`` (the
final grid runs to ``TotalTime`` = 5277). Bars = span ÷ bar-length, where
bar-length uses **that grid's own bpm**: ``4 × 60 / Bpm``.

| # | Inizio (s) | Bpm | Battito | Span (s) | Bar (s) | Bars |
|---|-----------|-----|---------|----------|---------|------|
| 1 | 0.333 | 160.00 | 4 | 212.639 | 1.500000 | 141.7593 |
| 2 | 212.972 | 160.00 | 3 | 459.757 | 1.500000 | 306.5047 |
| 3 | 672.729 | 160.00 | 1 | 324.001 | 1.500000 | 216.0007 |
| 4 | 996.730 | 160.00 | 1 | 432.007 | 1.500000 | 288.0047 |
| 5 | 1428.737 | 160.00 | 1 | 669.011 | 1.500000 | 446.0073 |
| 6 | 2097.748 | **159.96** | 1 | 96.023 | 1.500375 | 63.9993 |
| 7 | 2193.771 | **159.96** | 1 | 60.014 | 1.500375 | 39.9993 |
| 8 | 2253.785 | 160.00 | 1 | 432.011 | 1.500000 | 288.0073 |
| 9 | 2685.796 | 160.00 | 1 | 726.008 | 1.500000 | 484.0053 |
| 10 | 3411.804 | 160.00 | 1 | 67.508 | 1.500000 | 45.0053 |
| 11 | 3479.312 | 160.00 | 1 | 670.494 | 1.500000 | 446.9960 |
| 12 | 4149.806 | 160.00 | 1 | 151.496 | 1.500000 | 100.9973 |
| 13 | 4301.302 | **160.38** | 1 | 134.679 | 1.496446 | 89.9992 |
| 14 | 4435.981 | 160.00 | 1 | 841.019 | 1.500000 | 560.6793 |

**Bpm deviations and why they matter.** Three grids do **not** carry ``160.00``:
grids 6 and 7 at ``159.96`` and grid 13 at ``160.38``. These are not noise — the
micro-adjusted bpm is exactly what makes each of those grids span a **whole**
number of bars:

- Grid 6: at ``159.96`` the bar is ``1.500375`` s and ``96.023 / 1.500375 =
  63.9993 ≈ 64`` bars; at a flat ``160.00`` the same 96.023 s would read
  ``64.015`` bars — off by a bar-and-a-half over the grid, so using the grid's own
  bpm is mandatory.
- Grid 7: ``60.014 / 1.500375 = 39.9993 ≈ 40`` bars.
- Grid 13: at ``160.38`` the bar is ``1.496446`` s and ``134.679 / 1.496446 =
  89.9992 ≈ 90`` bars; at ``160.00`` it would read ``89.786`` bars.

A test that computed grids 6/7/13 at a hard-coded ``160.00`` bar length must fail;
the loader must read ``Bpm`` per grid.

**Total mix bar count.** The whole mix, measured at the nominal ``160.00``/``4/4``
grid from ``t = 0`` to ``TotalTime``, is exactly

``5277 s ÷ 1.5 s/bar = 3518 bars`` (equivalently ``3518 × 4 = 14072`` beats).

This is the clean anchor: ``5277`` is an exact multiple of the ``1.5`` s bar. The
per-grid spans in the table sum to ``≈ 3517.97`` bars because grids 1 and 2 start
mid-measure (``Battito 4`` and ``3``) and the summation begins at the first grid
onset ``0.333`` rather than ``0``; the ``0.333`` s of pre-grid material plus the
truncated first pickup bar account for the remainder up to 3518.

**And it is the arithmetic that catches the phantom bars.** Under the half-beat
rule the mix generates exactly ``14072`` beats and ``3518`` downbeats — the
independent 3518 above. Exact-equality precedence generated ``3525``: seven
extra downbeats, one at each grid boundary whose predecessor ends 1–11 ms early.

| Boundary (next ``Inizio``) | Phantom downbeat | Gap (s) | Half a beat (s) |
|---|---|---|---|
| 672.729 | 672.722 | 0.007 | 0.1875 |
| 996.730 | 996.729 | 0.001 | 0.1875 |
| 1428.737 | 1428.730 | 0.007 | 0.1875 |
| 2097.748 | 2097.737 | 0.011 | 0.1875 |
| 2685.796 | 2685.785 | 0.011 | 0.1875 |
| 3411.804 | 3411.796 | 0.008 | 0.1875 |
| 3479.312 | 3479.304 | 0.008 | 0.1875 |

Every gap is far below ``0.1875`` s, so all seven are dropped
and the mix's measure records fall from 3526 to **3519** — 3518 grid bars plus
the ``Battito 4`` pickup as nominal bar 0.

**What the fix moves.** The bar that runs into the 672.729 boundary was a 7 ms
sliver (bar ``450``, ``7/1000 × 160/60 = 7/375`` quarters). It is gone; the bar
carrying that boundary is now ``measure_map[448]`` — id ``"449"``, an
``IrregularMeasure`` spanning ``671.222 → 672.729``, whose actual length is
``1507/1000 s × 160/60 = 1507/375`` quarters.

The seven phantoms also pushed every later measure number up by one per
phantom, which is the 7-bar drift the mix showed near its end. **Bar 2887,
derived from the grids alone:** 2867 downbeats fall in grids 1–12, so bar 2887
is the 20th downbeat of grid 13 (``Inizio 4301.302``, ``Bpm 160.38``, bar
``4 × 60 / 160.38 = 4000/2673`` s), that is

``2150651/500 + 19 × 4000/2673 = 5786690123/1336500 = 4329.734472876918`` s,

which is the ``72:09.7`` the source program displays for that bar. Under
exact-equality precedence the same query answered ``1924230041/445500 =
4319.259351290684`` s — the 2887th downbeat of a list holding seven beats that
are not downbeats, i.e. seven bars too early.

**Whole-collection effect.** Four of the 38 tracks generate phantom beats under
exact-equality precedence: the mix (−7), ``Fkn Raw`` (−1, at 156.839 before
156.840), ``HEROINE - Samuel Moriero Remix (FREE DL)`` (−2, at 60.070 and
63.070) and ``BLOW IT UP`` (−1, at 156.074 before 156.075). No track has a
downbeat exactly at ``TotalTime``, so the end-of-track branch is unaffected by
the change and is exercised synthetically.

---

## (c) Loader expectations: 38 physical-domain timelines

**Ground truth.** The 38 collection tracks.

**Expected.** The loader yields **38 timelines** in the physical domain (seconds),
one per collection track. Each timeline affords **floating-measure (``fm``)**
readings through its grids: given a seconds position, its ``fm`` value is derived
from the grid that contains it (its ``Inizio``, ``Bpm``, ``Metro``, ``Battito``),
with measure numbers continuous across that track's grids per section (a).
An anacrusis occupies its offset inside ``fm [0, 1)``; consequently, the first
full downbeat reads ``fm 1`` and bar ``b`` begins at ``fm b``. Every raw grid
instant is an interpolation anchor, including grid changes that occur mid-bar.

**Example tracks to pin (exact facts).**

- **``See Me Coming``** — single grid: ``Inizio 0.082``, ``Bpm 160.00``,
  ``Metro 4/4``, ``Battito 3``, ``TotalTime 256``. Because ``Battito 3``, the beat
  at ``0.082`` s is beat 3; the next downbeat (beat 1) is ``2 × 0.375 = 0.75`` s
  later at ``0.832`` s. Nominal bar 0 is a truncated pickup holding only beats 3
  and 4 inside the grid; the downbeat at ``0.832`` s reads ``fm 1``.
- **``Fkn Raw``** — four grids (mid-track grid changes), all ``Bpm 160.00``,
  ``Metro 4/4``: ``(0.087, Battito 3)``, ``(48.088, Battito 3)``,
  ``(102.464, Battito 4)``, ``(156.840, Battito 1)``; ``TotalTime 176``. The
  measure count must run continuously across all four grids (no reset at 48.088,
  102.464, or 156.840), and the ``Battito`` on each grid re-anchors where that
  grid's first downbeat falls.
- **``40. Brace For Impact``** — single grid: ``Inizio 0.145``, ``Bpm 150.00``,
  ``Metro 4/4``, ``Battito 2``, ``TotalTime 220``. Here the bpm is **not** 160:
  beat = ``60 / 150 = 0.4`` s, bar = ``1.6`` s. ``Battito 2`` puts the next
  downbeat ``3 × 0.4 = 1.2`` s after ``0.145`` s, at ``1.345`` s. This example
  guards against a loader that assumed the mix's 160/4/4 for every track.

---

## (d) `tracks-to-mix.csv` ingestion and name resolution

> **Sections (d), (e) and (f) specify a lane no loader implements yet.** They
> are the validation logic the alignment-CSV reader must satisfy when it is
> written — derived from the two data files, and to be asserted then. Nothing
> in `test_rekordbox_loader.py` currently covers them, so they must not be read
> as a description of existing behaviour. Sections (a)–(c), (g) and (h) do
> describe the implemented loader and are covered by tests.


**Ground truth.** 96 data rows. The ``track`` column carries the source file's
name stem — ``"NN. "`` prefix included (a number, an optional letter for split
entries such as ``41a.``/``41b.``, a dot, a space) — which per (g) is exactly
the decoded ``Location`` stem a collection timeline carries in its ``meta``.

**Name resolution.** A csv label resolves iff it **equals a timeline's
URL-decoded ``Location`` stem** (``meta["Location"]``): plain string equality, no prefix stripping, no
substring matching, no curated equivalences. Display-``Name`` matching is
forbidden — labels such as ``02. Tonight (Samuel Moriero Remix)`` differ from
their XML ``Name`` (``Habstrakt & Samplifire - Tonight (Samuel Moriero Remix)
FREE DL``) and resolve only by file stem.

**Expected — exactly which rows resolve.** Of the 96 rows, **90 resolve** and
**6 do not**: the six ``ID``-placeholder rows (``04.``, ``06.``, ``16.``,
``17.``, ``36.``, ``41a.``), whose audio was unavailable at analysis time and
which name no collection file. Unresolved rows are skipped. Of the 42 distinct
csv labels, 36 resolve; ``41b. Vielleicht Vielleicht`` is the one
``"NN. "``-prefixed source track never referenced by the csv. A test must
assert exactly this 90 / 6 split.

---

## (e) Loop semantics

**Ground truth.** A row with ``track_loop = N`` expresses that the mapped material
is looped: it must yield **N adjacent, equal-length intervals** on the mix
timeline, **all claiming the same** track interval ``[track_start_bar,
track_end_bar]``.

**Derivation that makes adjacency and equal length provable.** For a loop row with
mix interval ``[mix_start_bar, mix_end_bar]`` and ``N`` loops, the per-loop length
is

``L = (mix_end_bar − mix_start_bar) / N``.

The N intervals are ``[mix_start_bar + kL, mix_start_bar + (k+1)L]`` for
``k = 0 … N−1``. Adjacency holds because interval ``k`` ends exactly where
interval ``k+1`` begins; equal length holds because every interval has length
``L``; coverage holds because the union is ``[mix_start_bar, mix_end_bar]``. The
mapping is well-formed **iff** ``mix_end_bar − mix_start_bar = N × (track_end_bar −
track_start_bar)`` — i.e. ``L`` equals the track interval's own bar length, so each
mix loop is one full pass of the same track material.

**Every loop row in the CSV (all six resolve by name):**

| track | track [start,end] (bars) | mix [start,end] (bars) | mix span | N | L | check span = N × track span |
|-------|--------------------------|------------------------|----------|---|---|-----------------------------|
| ``10. The Sound`` | [64, 65] = 1 | [829, 841] | 12 | 12 | 1 | 12 = 12 × 1 ✓ |
| ``13. TURN IT UP!`` | [53, 61] = 8 | [1123, 1139] | 16 | 2 | 8 | 16 = 2 × 8 ✓ |
| ``28. Fkn Raw`` | [47, 51] = 4 | [2449, 2457] | 8 | 2 | 4 | 8 = 2 × 4 ✓ |
| ``32. GUCCI BAG - Revelation Live Edit`` | [76, 77] = 1 | [2868, 2880] | 12 | 12 | 1 | 12 = 12 × 1 ✓ |
| ``37. Annihilatiøn`` | [25, 26] = 1 | [3162, 3170] | 8 | 8 | 1 | 8 = 8 × 1 ✓ |
| ``37. Annihilatiøn`` | [59, 60] = 1 | [3166, 3170] | 4 | 4 | 1 | 4 = 4 × 1 ✓ |

**Expected claim count after loop expansion.** The 6 loop rows expand to
``12 + 2 + 2 + 12 + 8 + 4 = 40`` claims.

Total-claim accounting, all derived from the files:

| Category | Rows | Claims |
|----------|------|--------|
| Unresolved by name (skipped) | 6 | 0 |
| Resolved, non-loop, **complete** track interval (both bar endpoints present) | 78 | 78 |
| Resolved, loop rows (expanded) | 6 | 40 |
| Resolved, non-loop, **incomplete** track interval (a bar endpoint is missing) | 6 | 0 complete bidirectional claims |

The **6 incomplete rows** resolve by name but lack a full ``[track_start_bar,
track_end_bar]`` interval (``09. Rodeo`` ×1; ``11. LIKE ME`` ×2;
``14. Tunnel Vision - Junkie Kid Remix`` ×3). They cannot express a bar-unit
interval-on-track claim.

Therefore the exact expected count of **complete interval↔interval bar claims** is
``78 + 40 = 118``, with ``6`` rows skipped for name resolution and ``6`` resolved
rows carrying no complete track interval. (If a future loader instead emits one
mix-side placement per resolved row regardless of a missing track endpoint, the
count is ``84 + 40 = 124``; a test must state which policy it asserts. This
iteration pins **118** complete claims and calls the other 6 out explicitly rather
than folding them in silently.)

---

## (f) What a correct claim looks like

**Ground truth.** A claim maps an **interval-on-mix** to an **interval-on-track**,
both in bar units.

**Concrete non-loop row — ``01. See Me Coming`` (first entry).**
``track [1, 89]``, ``mix [3, 91]``. The claim records the mix interval
``[3, 91]`` (88 bars) ↔ the track interval ``[1, 89]`` (88 bars). Endpoint
arithmetic: mix span ``91 − 3 = 88``; track span ``89 − 1 = 88``; equal length,
so this is a 1:1 pass with no stretch, offset by two bars.

**Concrete non-loop row — ``01. See Me Coming`` (second entry).**
``track [121, 166]``, ``mix [91, 136]``. Claim: mix ``[91, 136]`` (45 bars) ↔
track ``[121, 166]`` (45 bars). Endpoint arithmetic: ``136 − 91 = 45`` and
``166 − 121 = 45`` — equal length again, but the track side jumps from bar 89 to
bar 121, i.e. this row skips 32 bars of the source before re-entering.

**Concrete loop row — ``13. TURN IT UP!``.** ``track [53, 61]``, ``mix [1123,
1139]``, ``track_loop = 2``. With ``L = (1139 − 1123) / 2 = 8`` (= the track span
``61 − 53``), the row expands to exactly two adjacent, equal-length claims, both
naming the **same** track interval:

- claim 1: mix ``[1123, 1131]`` ↔ track ``[53, 61]``;
- claim 2: mix ``[1131, 1139]`` ↔ track ``[53, 61]``.

They abut at bar 1131 and together cover ``[1123, 1139]``. A correct claim carries
both bar-unit intervals and their orientation (which axis is mix, which is track);
loop expansion must preserve the shared track interval across all N copies.

---

## (g) Timeline identity and conversion axes

### The ID is minted; the file name and the display name are kept

**Ground truth.** The csv (and every artifact that cross-references the
collection) names tracks by their **file name** — ``"NN. "`` prefix included —
while the XML ``Name`` attribute is display metadata that often differs (artist
prefixes, label suffixes, remix tags). Neither is an ID the source states:
Rekordbox states ``TrackID``. A timeline's ID is therefore minted by the
loader's minter (``cpt_…``), like every ID a loader does not read from its
source; the file name stays reachable as ``meta["Location"]``
(``file://localhost/~/git/djmix-analysis/data/moriero/01.%20See%20Me%20Coming.mp3``
for the track ``01. See Me Coming``), the display name as ``name``, the
Rekordbox key as ``meta["TrackID"]``.

**Validation logic.** A synthetic track whose ``Location`` basename **differs**
from its ``Name`` separates ID, name and file name: the created timeline's
**id** is the first ID the loader's minter gives (``seed=`` fixes it: a ``cpt``
ID, minted with the track's metric map, whose four IDs follow it: map,
reading, oscillator, tempo map), then come the measure map, the
floating-measure map and its own measure map, which the loader builds to
anchor the track's floating measures, and the track's two conversion maps take
the ninth and tenth. Its **name** remains the XML ``Name`` and its
``meta["Location"]`` the attribute as written. A track carrying **no**
``Location`` gets a minted ID as well — never its ``Name`` — and
``meta["Location"]`` is ``None``. The proof requires the ``Name`` and the
``Location`` stem to be observably different, and the ID to be neither.

**Specimen anchors (exact).** All 38 collection tracks carry a ``Location``;
the bundle holds 38 timelines whose IDs are 38 distinct minted ``cpt`` IDs,
none of them a stem or a ``Name``, and whose ``meta["TrackID"]`` are the 38
``TrackID`` values in XML order. Tests find a track's timeline through its
``TrackID`` (the mix ``147337955``; ``Brace For Impact``, the file
``40. Brace For Impact.mp3``, ``266705391``), never through a spelled ID.

### SampleRate affords a seconds → samples axis; its absence affords nothing

**Ground truth.** A track's ``SampleRate`` attribute states the audio's discrete
resolution. ``SampleRate="48000"`` means second ``s`` is sample ``s × 48000``
exactly; samples are a discrete (integer) unit.

**Validation logic.** A track declaring ``SampleRate="48000"`` must expose a
samples conversion axis on its seconds timeline such that querying the position
``1.5`` seconds answers exactly ``72000`` samples — an integer on a discrete
axis, reached through the public retrieval surface (a ``Coordinate`` goes in, a
``Coordinate`` comes out; no bare floats). ``1.5 × 48000 = 72000`` is exact, so
no rounding ambiguity can hide an off-by-one. A track with **no** ``SampleRate``
attribute states nothing about its resolution, and the loader must attach **no**
samples axis — guessing a default sample rate would fabricate a fact the source
does not carry. All 38 specimen tracks carry a ``SampleRate`` (only ``44100``
and ``48000`` occur), so the absence branch has synthetic coverage only.

---

## (h) Synthetic grids: the boundary rule, re-anchoring and broken counts

The specimen proves the rule at scale; synthetic collections prove it at the
places a specimen cannot isolate. Every value below is derived from the
``TEMPO`` attributes alone. A beat is written ``m|b`` (measure, beat in
measure). In the measure map, measures are numbered across the reading's
oscillators; an address counts on one oscillator, from 0 before its first
downbeat. The map's form is compared key for key; its rendered times are
compared written with ten significant digits, more than any exact time here
has. The anchors are read as the decimals the collection writes and the times
computed exactly from them, so every rendered time is the float of its exact
decimal (the beat at ``5.3`` below renders as ``5.3``, grid 3's anchor in the
first study as ``20.31``) and its written form reads back as that float.

### Phantom suppression on both sides of the threshold

``TotalTime 30``; grids ``(0.5, 120, 4/4, 1)``, ``(10.51, 120, 4/4, 1)``,
``(20.31, 120, 4/4, 1)``. At 120 BPM a beat is ``0.5`` s, a bar ``2`` s and
half a beat ``0.25`` s.

- Grid 1's beats run ``0.5, 1.0, …``. Its 21st beat would fall at ``10.5``,
  ``0.01`` s before grid 2's anchor — **below** half a beat, so it is the
  displaced anchor and is dropped. Grid 1 therefore contributes 20 beats, the
  last at ``10.0``, and its downbeats are ``0.5, 2.5, 4.5, 6.5, 8.5``. No beat
  is rendered at ``10.5``.
- Grid 2's last beat falls at ``10.51 + 19 × 0.5 = 20.01``, ``0.30`` s before
  grid 3's anchor — **above** half a beat, so it is kept. The same rule
  therefore has one case dropping and one keeping in the same file.
- Grid 3 is the last grid: it stops at ``TotalTime``, keeping every beat
  strictly below ``30``; its last is ``20.31 + 19 × 0.5 = 29.81``, 19/100 s
  before the end, within half a beat and kept.

60 beats, fifteen downbeats, so **15 measure records** and no pickup
(``Battito 1``). Measure 6 opens at ``10.51``, its beat 3 at ``11.51``,
measure 7 at ``12.51``; the position ``10.505`` lies in measure 5 (the beat at
``10.0`` holds until ``10.51``). Three measures are irregular, one per grid
boundary and one at the track end:

| Measure | Span (s) | Actual length (quarters) |
|---|---|---|
| 5 | ``[8.5, 10.51)`` | ``2.01 × 2 = 201/50`` (4.02) |
| 10 | ``[18.51, 20.31)`` | ``1.8 × 2 = 18/5`` (3.6) |
| 15 | ``[28.31, 30)`` | ``1.69 × 2 = 169/50`` (3.38) |

Floating-measure anchors: ``0 → 0.75`` (grid 1 opens ``0.5`` s = a quarter bar
after nominal bar 1, so ``1 − 0.5/2``), ``10.51 → 6.0`` (six downbeats at or
before it), ``20.31 → 11.0``, every downbeat ``m → m`` and ``30 → 16``.

**The map.** Both later rows continue the count (``Battito 1`` where the count
reaches beat 1), so the map has one oscillator and five tempo entries:
``(0.5, 120)``; the beat at ``10.0`` held to ``10.51``, 0.51 s, so
``(10.0, 60/0.51 = 2000/17)``; ``(10.51, 120)``; the beat at ``20.01`` held to
``20.31``, 0.30 s, so ``(20.01, 200)``; ``(20.31, 120)``, every one ``per [1,
4]``.

### A grid that re-anchors mid-measure

``TotalTime 12``; grids ``(0, 60, 4/4, 1)`` and ``(6.01, 120, 4/4, 3)``. At 60
BPM a beat is ``1`` s (half a beat ``0.5``); at 120 BPM it is ``0.5`` s.

- Grid 1's beat at ``6.0`` is ``0.01`` s before grid 2's anchor, well inside
  half of grid 1's beat, so it is dropped; grid 1 keeps ``0 … 5.0``.
- Grid 2 anchors on ``Battito 3``, which is the label the count reaches at the
  beat after ``5.0`` (``2|3``), so the count continues: its first two beats
  (``6.01`` and ``6.51``) belong to the measure grid 1 opened at ``4.0``,
  measure **2**, beats 3 and 4, and its first downbeat is ``6.01 + 2 × 0.5 =
  7.01``, measure **3**. The beat at ``5.0`` lasts until ``6.01``, 1.01 s:
  tempo entries ``(0, 60)``, ``(5.0, 6000/101)``, ``(6.01, 120)``.
- Measure 2 spans ``[4, 7.01)`` across the tempo change: ``2.01 s × 1 q/s +
  1.0 s × 2 q/s = 401/100`` quarters (4.01), a value neither tempo alone
  produces; measure 5 spans ``[11.01, 12)``, ``0.99 × 2 = 99/50``.

Floating-measure anchors ``0, 4, 6.01, 7.01, 9.01, 11.01, 12`` read ``1, 2,
2.5, 3, 4, 5, 6``: the ``Battito 3`` anchor is bar 2 plus two of its four beats.

### The knife edge, and a row that breaks the count

``TotalTime 8``; grids ``(0, 60, 4/4, 4)``, ``(3.5, 120, 4/4, 2)``, ``(7, 120,
4/4, 1)``. Grid 1 runs at 60 BPM, so half a beat is ``0.5`` s and its beat at
``3.0`` sits exactly that far before grid 2's anchor. **It is kept**: grid 1
sounds four beats (``0, 1, 2, 3`` = ``0|4, 1|1, 1|2, 1|3``), and the beat at
``3.0`` is held until ``3.5``, 0.5 s, so the entry ``(3.0, 120)``.

The count reaches ``1|4`` at grid 2's anchor, but grid 2 says ``Battito 2``:
**the count breaks**. The first oscillator stops at its own ``1|4``
(``until``), and a second one starts there (``from`` that address) on
``start_beat: 2``. Its beats ``3.5, 4.0, 4.5`` (``2, 3, 4``) continue measure 1,
which therefore holds six beats labelled ``1 2 3 2 3 4``; ``5.0`` opens measure
2 and ``7.0`` measure 3. The two beats labelled 3 in measure 1 have two
addresses: beat 3 of measure 1 on the first oscillator is ``3.0``, beat 3 of
measure 0 on the second ``4.0``. Grid 3 lies exactly one 0.5 s beat
after grid 2's last beat (``6.5``) and on the label the count reaches
(``Battito 1``): one tempo entry, ``(7, 120)``, nothing held. Thirteen beats.

Measure records: ``0`` (a pickup of one quarter at offset 3), ``1`` (``1 → 3.5``
at 60 BPM is 5/2 q, ``3.5 → 5`` at 120 BPM is 3 q: 11/2), ``2`` (4) and ``3``
(``7 → 8`` at 120 BPM: 2). Floating-measure anchors ``0, 1, 3.5, 5, 7, 8`` read
``0.75, 1, 1.25, 2, 3, 4``; ``fm`` reads ``1.2`` at ``3.0`` and ``3.5`` at ``7.5``.

### A count broken on a downbeat, with a restated beat label

``TotalTime 32``; grids ``(0, 120, 4/4, 1)`` and ``(30, 128, 4/4, 3)``. Grid 1's
beat at ``30.0`` is grid 2's anchor (zero gap); the count reaches ``16|1``
there, grid 2 says ``Battito 3``: a second oscillator from the first one's
``16|1``. Grid 1's last beat ``29.5`` lies exactly one beat before the anchor:
nothing held. Measure 15 holds six beats, ``28, 28.5, 29, 29.5`` (``1 2 3 4``)
and ``30, 30.46875`` (``3 4``, a 60/128 = 0.46875 s beat); measure 16 opens at
``30.9375``. Beat 3 of measure 15 is ``29.0`` on the first oscillator; beat 3
of measure 0 on the second is ``30.0``. Measure 15 spans ``[28, 30.9375)``:
``2 s × 2 q/s + 0.9375 s × 128/60 q/s = 6`` quarters.

### A row that sounds no beat

``TotalTime 10``; grids ``(0, 60, 4/4, 1)``, ``(5.2, 120, 4/4, 1)``, ``(5.3, 60,
4/4, 2)``. Grid 2 opens ``0.1`` s before grid 3, less than half of its own 0.5
s beat: every beat it would sound is grid 3's anchor, displaced, so it sounds
none. Grid 1 keeps ``0 … 4.0`` (``5.0`` is 0.2 s before ``5.2``, below half of
its 1 s beat). Grid 3's anchor is the beat after ``4.0``, ``2|2``, which
``Battito 2`` continues. The beat at ``4.0`` lasts until ``5.3``: grid 2's
entry stays in the map and covers ``[5.2, 5.3)`` at 120 BPM, a twentieth of a
whole note, so the held rate covers the other ``1/4 − 1/20 = 1/5`` in 1.2 s:
``1.2 s`` at ``40`` quarters a minute. Entries: ``(0, 60)``, ``(4.0, 40)``,
``(5.2, 120)``, ``(5.3, 60)``. Ten beats: ``0, 1, 2, 3`` (``1|1 … 1|4``),
``4.0`` (``2|1``), ``5.3, 6.3, 7.3`` (``2|2 … 2|4``), ``8.3, 9.3`` (``3|1,
3|2``). Measure 2 spans ``[4, 8.3)``: 1.2 q at 60 BPM, 0.2 q at 120, 3 q at 60,
``22/5``; measure 3 ``[8.3, 10)``: ``17/10``.

### Another meter

``TotalTime 4``; one grid ``(0, 120, 6/8, 1)``. ``Metro 6/8`` is a pulse of one
eighth with the role ``beat`` and a measure of six beats: Rekordbox counts
beats, it does not group them. Eight beats 0.5 s apart; measure 1 holds six
(``0 … 2.5``), measure 2 two. A 6/8 bar is three quarters however many beats
count it: measure 1 is ``3 s × 1 q/s = 3`` quarters (a regular 6/8 bar), measure
2 one quarter. The tempo entry is ``(0, 120, per [1, 8])``.

``TotalTime 4``; grids ``(0, 120, 4/4, 1)`` and ``(2, 120, 3/4, 1)``: the second
row changes the meter, so it starts a second oscillator at the first one's
``2|1`` with the meter ``3/4`` (``Battito 1``: no ``start_beat``). Measure 1 is
a 4/4 bar of 4 quarters, measure 2 a 3/4 bar of 3, measure 3 the one quarter
before the end.

### Refused and degenerate tracks

A ``Metro`` that is no ``numerator/denominator`` of positive integers
(``common``, ``0/4``), a non-positive ``Bpm`` and a ``Battito`` outside
``1..numerator`` are refused at ``load()``, naming the track. A track whose only
row opens at its ``TotalTime`` (``(0.5, 120, 4/4, 1)``, ``TotalTime 0.5``) sounds
no beat: ``create_measure_map()`` and ``create_timeline()`` raise ``grids state
no measures``, ``create_metric_map()`` returns its map.

A track whose first row sounds no beat (``(0, 120, 4/4, 1)``, ``(0.1, 120, 4/4,
3)``, ``TotalTime 0.3``: the first row opens 0.1 s before the second, less than
half of its 0.5 s beat) starts its oscillator at the second row, ``from: 0.1``
on ``start_beat: 3``; the first row's entry ``(0, 120)`` stays in the map, before
the oscillator begins. One beat, ``0.1`` (``0|3``), so one measure record:
measure 0 at offset 2, ``0.2 s × 2 q/s = 2/5`` quarters.

The row that sounds no beat (``(5.2, 120, 4/4, 1)`` above) still anchors the fm
conversion as every row does, at the bar it falls in plus its ``Battito``
share: anchors ``0, 4, 5.2, 5.3, 8.3, 10`` read ``1, 2, 2, 2.25, 3, 4``.

---

## (i) The metric map

### The form

A track's ``TEMPO`` rows are one metric map on the track's seconds axis
(number type ``float``, as the track's timeline), with one meter per ``Metro``
(named as Rekordbox writes it, ``"4/4"``), one reading and one ``steady`` tempo
map. For *See Me Coming* (one row ``Inizio 0.082``, ``Bpm 160.00``, ``Metro
4/4``, ``Battito 3``) the form is, key for key:

```yaml
meters:
  "4/4":
    layers:
      - {pulse: [1, 4], role: beat}       # Metro="4/4": a quarter is the beat
      - {grouping: 4, role: measure}
readings:
  - provenance: [{method: imported, basis: [rekordbox.xml], note: "the TEMPO row"}]
    oscillators:
      - meter: {use: "4/4", start_beat: 3}                 # Battito="3"
        from: 0.082                                        # Inizio
tempo_maps:
  - kind: steady
    entries:
      - {at: 0.082, bpm: 160, per: [1, 4]}
```

``Battito`` is the label of the first beat (``start_beat``), never a shift; a
``Battito 1`` row names the meter alone. The one provenance entry's basis
lists the export's file name as a reference (a space written ``%20``, as the
format's IRI references require), and its note says ``the TEMPO rows`` for a track
of several. The IDs are minted from
the loader's minter: the timeline the map names first (a ``cpt`` ID), then the
map, the reading, each oscillator and the tempo map; ``seed=`` fixes them.

### The track's timeline holds its map

**What must hold.** One source, one timeline ID: the map a track states names
the timeline created for that track, and that timeline holds it. A loader that
minted one ID for the timeline and another for the map (the defect this
section guards) produces a map that no timeline of the loader can hold:
``Timeline.add_metric_map`` refuses a map naming another timeline.

**Validation logic.**

- *Either order, the same IDs.* Two loaders of one synthetic file with the
  same ``seed=``: one calls ``create_timeline()`` first, the other
  ``create_metric_map()`` first. Both timelines have the same ID, and it is
  the first ID the seed mints (a ``cpt`` ID); both maps name it and are
  equal, IDs included. On each loader the map returned after the timeline
  equals the timeline's ``metric_map`` (or, called first, is the one it
  holds), and a second ``create_metric_map()`` returns an equal map. A loader
  that minted the timeline's ID only when the timeline is built gives the two
  loaders different timeline IDs and fails.
- *Every track, its own map.* On ``rekordbox.xml``, ``create_timelines()[i]``
  holds ``create_metric_maps()[i]`` for every ``i``, and the 38 maps name 38
  distinct timeline IDs, those of the 38 timelines in order.
- *The specification's case in a manifest* (*See Me Coming*, one ``TEMPO`` row
  ``Inizio 0.082``, ``Bpm 160.00``, ``Metro 4/4``, ``Battito 3``). The loader
  reads the export, the track's timeline is taken from ``create_timelines()``
  by ``Name``, and a bundle holding that timeline is written with
  ``to_dict()``. The written manifest passes ``timetoshare.validate``; its
  ``metric_maps`` holds exactly one entry, naming the timeline's ID, whose
  meter, oscillator and tempo map are the form of *The form* above
  (``{use: "4/4", start_beat: 3}`` from ``0.082``, one entry ``{at: 0.082,
  bpm: 160, per: [1, 4]}``). Read back with ``AlignmentBundle.from_dict``,
  the timeline holds a map equal to the loader's, and writing the read bundle
  gives the same dictionary, key for key. The read map, rendered at its beat
  layer to ``TotalTime``, still gives the 683 points of *What the rendering
  must reproduce*, its downbeat ``{measure: 1}`` at ``0.832`` s.

### Every later row, on both files

The rule (module docstring of the loader): a row's anchor is the beat after
the last beat the running oscillator kept under the half-beat rule; the row
continues the count when its ``Metro`` is the running meter and its
``Battito`` the label reached there, and then adds its entry ``{at: Inizio,
bpm: Bpm, per: [1, denominator]}`` only; otherwise it starts a new oscillator
there. Where the last beat kept, at ``t``, is not one beat of the running
tempo before the anchor, an entry ``{at: t, bpm: 60 / (Inizio − t), per}``
holds that beat until the anchor.

**The facts of the files.** The two exports hold 109 rows after a track's
first, all in ``rekordbox.xml`` (``rekordbox_data.xml`` has one row a track). Every one continues
the count (``(Battito_previous − 1 + j) mod 4 + 1 = Battito``, where ``j`` is the
number of beats the previous row keeps), none sounds no beat, and none lies
exactly one beat after the previous row's last beat. So every map holds **one
oscillator** and, for a track of ``r`` rows, **2r − 1 entries**: the first row's,
then for each later row the held beat and the row. The test computes, for
every row of every track, ``j = ⌊(Inizio_next − b/2 − Inizio) / b⌋ + 1`` (``b =
60 / Bpm``), the held beat ``t = Inizio + (j − 1) b`` and its rate, and compares
the map's entries with them, exactly: ``at`` is ``float(t)``, ``bpm`` the exact
fraction. Examples:

- *Fkn Raw*: ``(0.087, 160)``, ``(47.712, 7500/47)``, ``(48.088, 160)``,
  ``(102.088, 7500/47)``, ``(102.464, 160)``, ``(156.464, 7500/47)``,
  ``(156.84, 160)``: 128, 145 and 145 beats, each last one held 0.376 s.
- The mix: its second entry is ``(212.583, 60000/389)``: the first row keeps 567
  beats, the last at ``0.333 + 566 × 0.375``, held 0.389 s to ``212.972``. 27
  entries.

### What the rendering must reproduce

**See Me Coming, 683 rows.** The beat layer of the map, rendered from 0.082 s
to ``TotalTime`` 256 s, gives exactly the 683 rows of ``01. See Me
Coming.beats.csv`` (corpus README ``tests/loader/metric/README.md``, case 1):
point ``n`` at ``float(Fraction("0.082") + (n − 1) · 3/8)``, written with three
decimals the CSV's ``time``, with the CSV's ``measure`` and
``beat_in_measure``; 684 points fail.

**The hard-techno tracks.** *Bass Kick*'s grid is the spec's: ``from: 0.061``,
one entry ``(0.061, 160)``, ``Battito 1``. Rendered to their ``TotalTime``, the
three tracks give ``⌈(TotalTime − Inizio) / 0.375⌉`` beats: 616 (*Bass Kick*),
744 (*Ao Céu*), 784 (*Bye Bye*), four to a measure from measure 1, so measures
1 to 154, 186 and 196. Their first 613, 741 and 781 beats are the beats of the
TiLiA beat timelines of the same recordings, in time (written with three
decimals) and in measure number; Rekordbox's grid runs on to the end of the
recording, where the TiLiA analyses stop.

**The measure map and the fm anchors, on every track of both files.** The
rendered downbeats (the measure layer's ticks with their addresses) are the
measure map's records from measure 1 on, one for one, in number; the fm
conversion's knot at each downbeat reads the downbeat's measure number; and
each rendered downbeat, written with three decimals, is that knot's seconds.
On the mix this is 3518 downbeats and 3519 records (the pickup).

**Exactness on the float axis.** The map's coordinates are floats, as the
track's timeline declares. A float anchor is read as the decimal the export
writes (its shortest round-trip form), the rendering computes exactly from
those decimals, and only the result leaves as a float: every rendered beat is
the float of its exact decimal. *People Stomping*'s first three beats, from
``Inizio="0.089"`` at 160 BPM, render as ``0.089, 0.464, 0.839``, the floats of
``0.089 + k × 0.375``. The test also pins what the decimal reading prevents:
computed from the float of ``0.089`` (its binary value), the second beat would
be ``0.46399999999999997``. The measure map and the fm anchors are computed
from the same decimals; the agreement above is stated in three decimals, the
source's resolution. On *See Me Coming* every rendered beat is the float of
its exact decimal.

### Round trip

Every map the loader creates, from both files, reads back from its
``to_dict()`` (through JSON) as a map whose ``to_dict()`` is the same, key for
key; a reader that turned a ``[n, d]`` rate into a float, a float coordinate
into a pair, or dropped the provenance fails it.
