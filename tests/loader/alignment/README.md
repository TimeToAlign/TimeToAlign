# Alignment-loader tests

This directory holds the tests for loaders in `timetoalign.loader.alignment`
that need their own fixtures and their own validation write-up, driven by a
corpus or by small files the tests write themselves.  The older alignment-loader tests still live one level up
in `tests/loader/` (`test_matchfile_loader.py`, `test_listen_here_loader.py`,
…); see `tests/loader/README.md` for those.

Corpus paths are resolved through `timetoalign.testdata.ensure_data("<corpus>")`
(see `tests/data/README.md`).  Hardcoded relative `Path("tests/data/...")`
constants are forbidden.  `conftest.py` calls `ensure_data("ieee1599")` at
module level so the corpus is materialised once, before collection.

| File | What it validates |
|------|-------------------|
| `test_ieee1599.py` | `Ieee1599Loader` against all six IEEE 1599 specimens — spine delta accumulation, the four projection layers, verbatim media references, and the spine-hub claim topology. Zero-tolerance counts and coordinates (see below). |
| `test_ieee1599_structural.py` | The `<structural>` layer of the gymnopédie specimen — the segment ↔ Petri-net-place resolution and the `external_references` rows it produces on the spine. Exact row counts and exact resolutions (see below). |
| `test_mtd.py` | `MtdLoader` on the `mtd` corpus (four themes of the Musical Theme Dataset, all sixteen files each, in an archive of MTD's layout): one timeline per file but the CSV note lists and its length, the CSV note lists as notes on the timelines they describe (and, slow-marked, their counts over the whole MTD archive), the groups by encoding and the children through which a longer member takes part, the items, derivations and statements, the notes, one Projection on the excerpt and one MatchClaim per aligned note, the MatchClaims between a theme's MIDI encodings (and, slow-marked, their counts over the whole MTD archive), the selection, the archive and an extracted folder alike, the package round trip, and every refusal (see below). |
| `test_trompa_maps.py` | `MapsLoader` on a MEI score and a MAPS file the tests write — one claim per listed `xml:id`, both sides of every claim, retrieval through a bundle on a samples and on a seconds performance, and every refusal (see below). |

Fast lane: gymnopédie, animals, khomus.  The three large specimens
(pazzariello, serie, bach) carry `@pytest.mark.slow` and run under
`--runslow`.

## `Ieee1599Loader` validation logic

Corpus: `ieee1599` — six complete IEEE 1599 packages.

| specimen | XML path |
|---|---|
| gymnopédie | `SatiePetriNets/ieee1599/gymnopedie_01.xml` |
| animals | `Animals and their Sounds/animals_and_their_sounds.xml` |
| khomus | `Khorus Music/khomus.xml` |
| pazzariello | `Pazzariello Sparata/pazzariello_sparata.xml` |
| serie | `Serie in 9_8/serie_in_9_8.xml` |
| bach | `bach_artefuga_01.xml` (corpus root) |

All six declare `<ieee1599 version="1.0">` with a DOCTYPE and no namespaces;
three carry a UTF-8 BOM.  Nothing is fetched for the DTD and no media file is
ever opened, so the tests assert only what the XML states.

### Spine: relative deltas, cumulative coordinates

A spine `<event>`'s `timing` and `hpos` attributes are **deltas against the
preceding event**, not absolute positions.  The stored coordinate is therefore
the running sum:

```
vtu[0]  = timing[0]
vtu[i]  = vtu[i-1] + timing[i]
```

This is the single most consequential reading in the loader, so it is asserted
from both ends:

* **animals** is the minimal witness — eight events with deltas
  `0, 1, 1, 1, 1, 1, 1, 1` accumulating to coordinates `0 … 7`.  Read as
  absolute values the sequence would be `0, 1, 1, 1, 1, 1, 1, 1`, so the two
  readings differ on every event after the second and a wrong loader cannot
  pass.
* **khomus** shows the pattern with real note values: deltas
  `0, 0, 0, 0, 1024, 1024, 2048, 1024, 2048, 2048` accumulate to
  `0, 0, 0, 0, 1024, 2048, 4096, 5120, 7168, 9216`.  The four leading zeros are
  the time signature, key signature, clef and first rest, all at the same
  instant.
* **gymnopédie** shows the same for two simultaneous parts: its first nine
  events all carry `timing="0"` and therefore all sit at coordinate `0`; the
  tenth (`part_2_voice1_measure1_ev1`, delta `1024`) is the first to move.

Consequences asserted per specimen: the number of *distinct* coordinates is far
smaller than the number of events (gymnopédie 188 of 382, khomus 38 of 41,
animals 8 of 8), and the timeline `length` equals the total of all deltas
(gymnopédie 236544, khomus 48128, animals 7).

`hpos` is accumulated the same way and stored as one integer event field; the
deltas themselves are *not* stored, being recoverable by differencing.  Source
event ids are asserted verbatim (`Clef_part_1_1`, `event_cow`, …) — they are
what `event_ref` resolves against.

**Locators.** Every spine event names, as its registry row's `locator`, its
element's place in the document, one step per element from the root, its
local name and its position among same-named siblings from 1, then its `id`
as the step `id`, written out by hand from the animals file (whose spine
holds a comment before the eight `<event>`s, which no position counts):
`ieee1599=1, logic=1, spine=1, event=1, id=event_cow` … `ieee1599=1,
logic=1, spine=1, event=8, id=event_duck`, in document order. A loader
writing the old text path, counting the comment, or dropping the `id`
fails here.

### Layers and timeline identity

| layer | timeline | unit |
|---|---|---|
| `<spine>` | `spine:dlt_…` (`DiscreteLogicalTimeline`) | ticks, int |
| `<los>` notes/rests/lyrics | `los:dlt_…` (`DiscreteLogicalTimeline`) | ticks, int |
| each `<graphic_instance_group>` | `<role>:dgt_…` (`SegmentLine[DiscreteGraphicalTimeline]` of pages, each a `SegmentLine[DiscreteGraphicalTimeline]` of accolades) | pixels, int |
| each `<track>` | `<role>:cpt_…` (`ContinuousPhysicalTimeline`) | seconds, float |

Every id is minted from the loader's minter (seeded from the document's
bytes), so a uid is its role and prefix followed by 13 random base-36
characters. The tests compare a uid's *shape*, the uid without its suffix
(`spine:dlt`), after checking the suffix is 13 base-36 characters, and look a
timeline up by a regular expression matching its whole uid
(`create_timeline("spine:dlt_.*")`, which the loader resolves). A role is the
layer's label (an edition's `description`, a track's file stem); where layers
would share one, with each other or with `spine` and `los`, each takes a role
from more of what the source states (a track its whole `file_name`, an
edition its description and the `file_name` of its first
`<graphic_instance>`), so a lookup by role finds one timeline; there is no
counter. The test is a document with two tracks `a/take.mp3` and
`b/take.mp3`, a track `spine.wav` and two editions described `Score`, each
with its own first image: the roles are exactly `a_take_mp3`, `b_take_mp3`,
`spine_wav`, `score_p1_png`, `score_q1_png`, and `create_timeline` of each
`<role>:.*` returns one timeline. Roles are asserted exactly, because they encode the sanitisation rule
(accent folding, lowercasing, every run outside `[a-z0-9_]` collapsing to one
`_`): the gymnopédie edition `"eng:Montréal: Les Éditions Outremontaises
(2006)"` becomes `eng_montreal_les_editions_outremontaises_2006`, and the track
`audio/ChaseColeman/satie-gymnopedie1-coleman.mp3` becomes
`satie_gymnopedie1_coleman`.  The bundle holds every timeline in a group of
its own, since the claims already carry the connectivity. A group's name is
its timeline's role, what the document states, never a minted id: the
gymnopédie bundle's groups are named exactly `spine`, `los`,
`eng_montreal_les_editions_outremontaises_2006`, `eng_transcription_2012`,
`satie_gymnopedie1_coleman` and `satie_gymnopedie1_pfaul`, in timeline order.

A LOS event sits at the VTU coordinate of the spine event it references — that
reference *is* its temporal position.  A `<chord>` contributes one event per
`<notehead>` so that every event carries at most one pitch; the chord is
recovered by grouping on `event_ref` and ordering by `notehead_index`.  Hence
`los` event counts are notehead counts, not chord counts (gymnopédie: 469
noteheads from 288 chords).

Every `<graphic_instance>` declares `measurement_unit="pixels"`, so an edition
is measured in the `pixels` the document itself declares.  A pixel is
countable, so the boxes are rounded round-half-even onto
`DiscreteGraphicalTimeline` accolades; the verbatim box survives as
`source_bbox` wherever rounding would lose precision (`animals` has
`upper_left_x="992.96"`), and a test asserts both the rounded coordinate and
that fractional source box together.  The declared `measurement_unit` is
asserted to survive per page in `edition.meta["pages"]`.

An edition nests two levels, because a page is the unit that owns a pixel
origin: the edition line's segments are its pages (one per
`<graphic_instance>`, named `page_<n>`), and a page's segments are the
accolades engraved on it (named `accolade_<k>`, numbered within their page).
Positions are names, not ids: page and accolade ids are minted from the
loader's minter when the edition is built, and the gymnopédie test asserts
that each is a minted `dgt_…` and that all are distinct.  Accolades are found by the half-span rule — within a page, a
drop in `upper_left_x` greater than half that page's observed x-span starts a
new accolade — and every page restarts the rule, so an accolade never straddles
two images.  The nesting is asserted three ways: the page/accolade counts of
all six specimens (gymnopédie: 4 pages of 4, 5, 5, 4 accolades per edition),
the fact that the first accolade of a page ends at the first half-span drop,
and each page child naming its own image file in `meta["page"]`.

Both levels concatenate their children, so the edition coordinate of an event
is `page_offset + accolade_offset + upper_left_x`; page-local x coordinates
overlap between pages and are disambiguated by that offset, never by the raw
box.  Claims therefore carry edition coordinates, and the edition's
`IntervalToConstantMap` named `file_name` maps any edition coordinate back to
the page image containing it; it ends at the edition's length, so that a
manifest can hold it (a `PiecewiseMap` of `ConstantMap`s).

Graphic events are interval events from `upper_left_x` to `lower_right_x`, with
the integer `bbox` struct, the page `file_name` and `position_in_group` as
fields, so a single event resolves to its image without walking the hierarchy.

Track events are instants at `start_time` seconds.

### Claim-count arithmetic

Every projected event contributes exactly one synchronous claim between itself,
at its own coordinate, and the spine event its `event_ref` names, at its VTU
coordinate, so

```
claims = los_events + graphic_events + track_events
los_events = noteheads + rests + lyric syllables
```

with no term for `<staff_list>` clefs / key signatures / time signatures (they
reference spine events but are not note/rest/lyric content) and none for the
`<structural>` layer (it states references into external resources, not
coordinates, so it produces `external_references` rows and no claim at all).

| specimen | spine | los = nh + rest + syl | graphic | track | claims |
|---|---|---|---|---|---|
| gymnopédie | 382 | 557 = 469 + 88 + 0 | 764 | 764 | **2085** |
| animals | 8 | 16 = 0 + 8 + 8 | 27 | 16 | **59** |
| khomus | 41 | 38 = 36 + 2 + 0 | 78 | 82 | **198** |
| pazzariello | 616 | 1070 = 810 + 131 + 129 | 1162 | 616 | **2848** |
| serie | 3509 | 3443 = 2480 + 963 + 0 | 3442 | 18395 | **25280** |
| bach | 1144 | 1132 = 1038 + 94 + 0 | 3397 | 4576 | **9105** |

The counts do not match the spine event count in either direction, which is
the point: gymnopédie's 382 spine events include 6 clef/key/time events with no
LOS counterpart but with graphic and track projections (hence 764 = 2 × 382
graphic and track events); khomus's two editions omit two spine events each
(39 boxes for 41 events) while both its tracks index all 41; serie's six tracks
are of unequal completeness (3509 × 4 + 3507 + 852 = 18395); and animals'
`Coloring page` and `Animal shapes` map only some animals, some of them twice
(8 + 6 + 13 = 27).

The claims are held **columnar** — one `MatchClaimField` for the whole
document, built with `MatchClaimField.from_columns`, never one `MatchClaim`
object per row.  The three layers are measured in ticks, pixels and seconds
respectively, which one field can hold because the coordinate storage carries a
unit *per row*; the tests materialise the first claim of each layer and assert
its first node's `start.unit` (ticks / pixels / seconds) against its second
node's (always ticks, always on the spine's uid).  Per-layer row counts are
recovered by counting the first nodes' `timeline_id` in the field's `nodes`
column against the loader's `los_uid` /
`edition_uids` / `track_uids`, which is what the arithmetic above is asserted
through.  The bundle's MatchClaim table (`len(bundle.match_claim_table)`)
holds the totals above.

**Every claim names its two events.** The document names spine events only, so
the loader gives each layer event an id minted from its minter at the parse
(`{event type in lower case}_…`, one batch per type in document order:
loaded with `seed=0`, animals' LOS timeline holds the 3rd to 10th ids of a
fresh `IdMinter(0)` as `rest_…` and the 11th to 18th as `syllable_…`, the
spine's and the LOS's timeline ids being the 1st and 2nd).
For animals and khomus the test builds every timeline and checks, claim by
claim: the first node's `(timeline_id, event_id)` is exactly one layer event
(the set of claimed events equals the set of layer events, children included,
so none is named twice or missed); the second node's `event_id` is that
event's own `event_ref`; and the two nodes' starts equal
`(timeline.get_coordinate_for(<first event>),
spine.get_coordinate_for(<second event>))`. A graphic event lives on an accolade
of its edition and the claim names it on the edition, at its edition-wide x:
the edition's own lookup through its pages and accolades agreeing with the
claim proves the running offsets the loader computes. Provenance is shared by
the field: `Provenance(method="imported", note="<creator>
ieee1599_event_ref")`.

### Structural layer → `external_references` on the spine

Only the gymnopédie specimen has a `<structural>` layer.  It states two
independent analyses of the same piece, each in two halves that have to be
joined to mean anything:

```xml
<analysis id="Analisi_1" author="Simone Delle Fave">
  <segmentation>
    <segment id="Analisi_1_L1_A">
      <segment_event event_ref="part_1_voice0_measure1_ev0"/>   <!-- ×32 -->
```
```xml
<petri_nets>
  <petri_net file_name="Analisi_1/L1.pnml">
    <place place_ref="p2" segment_ref="Analisi_1_L1_A"/>
```

A `<segment>` names the spine events it covers; a `<place>` names the segment
one node of one Petri net models.  Joining the two on the segment id answers
"which Petri-net node models this spine event", which is a reference *into* an
external resource rather than a timing statement — so it is carried as
`external_references` on the spine timeline, not as claims and not as events.

**Resolution rule.** For every `<segment_event>`, look up the `<place>` entries
whose `segment_ref` is the enclosing segment's id and emit one row per
*(segment_event, place)* pair:

| column | value |
|---|---|
| `event_id` | the `<segment_event>`'s `event_ref` (a spine event id) |
| `external_id` | the `<place>`'s `place_ref`, e.g. `p2` |
| `access_points` | `[{"uri": <the enclosing petri_net's file_name>, "kind": "relative_path"}]` |
| `comment` | the segment id, e.g. `Analisi_1_L1_A` |

A segment no `<place>` names still contributes one row per event, with
`external_id` = the segment id, `access_points` = `[]` and
`comment` = `"segment without petri-net node"`; the segmentation is stated by
the document and survives whole even where the Petri-net modelling does not
cover it.  The `.pnml` files are never opened and their paths are never
resolved against disk — the whole mapping is in the XML, and the `file_name` is
recorded verbatim (`Analisi_1/L3_RS_I.pnml`, `Analisi_2/L3-RS-C.pnml`: the two
analyses do not even agree on a separator).  The uri test pins the **complete**
set of distinct access-point uris — all **29** of them, as an exact sorted-list
equality (not a `<=` subset check) — so both the count and every verbatim,
unresolved path are held to zero tolerance (19 `Analisi_1/…` nets + 10
`Analisi_2/…` nets).

**Exact-count arithmetic.** The specimen states

| | Analisi_1 | Analisi_2 | total |
|---|---|---|---|
| `<segment>` | 49 | 46 | **95** |
| `<segment_event>` | 892 | 903 | **1795** |
| `<petri_net>` | 19 | 10 | **29** |
| `<place>` | 49 | 48 | **97** |

The 97 places carry 97 *distinct* `segment_ref` values, so no segment is named
by two places and the per-segment multiplier is never greater than one.  Of
those 97, 94 name a segment that exists; three do not and therefore resolve to
nothing at all:

* `Analisi_1_L3_RS__23` (place `p2` of `Analisi_1/L3_RS_I.pnml`) — a typo for
  the segment `Analisi_1_L3_RS_I_23`, whose `I` it drops;
* `Analisi_2_L3_RS_C_15` and `Analisi_2_L3_RS_C_16` (places `p9` / `p8` of
  `Analisi_2/L3-RS-C.pnml`) — segment ids the segmentation never defines.

That leaves exactly one of the 95 segments unmapped — `Analisi_1_L3_RS_I_23`,
the victim of the typo, which covers a single event — so the fallback path is
exercised by the specimen rather than only by construction.  With every
multiplier equal to one, the total is simply the number of `<segment_event>`
elements:

```
rows = Σ over segments (segment_events × max(places, 1))
     = 1794 × 1  (94 mapped segments)  +  1 × 1  (the unmapped one)
     = 1795      = 892 (Analisi_1) + 903 (Analisi_2)
```

Asserted exactly: **1795** rows, of which **exactly one** has empty
`access_points`; **32** rows for `Analisi_1_L1_A`, all with `external_id`
`p2` and access point `Analisi_1/L1.pnml`; **10** rows for
`Analisi_2_L2_RS_B`, all with `external_id` `p4` and access point
`Analisi_2/L2-RS.pnml`.  The rows name **376** distinct spine events — the 6
spine events missing from the 382 are the clef / key-signature / time-signature
events, which no segment covers.  Both analyses contribute (892 + 903), the
same rows appear in the loader's curated `structural` store table, and the
spine reaches them identically whether it is built by `create_timeline()` or by
`create_bundle()`.

`spine.to_dict(external_references=True)` renders all 1795 rows with their
nested access points; plain `to_dict()` omits the key entirely.  The five
specimens without a `<structural>` layer have no `structural` store table and
their spine's `external_references` is an empty table carrying the canonical
schema.

### Cross-section (`get_matchstamp_table(from_graph=True)`)

`from_graph=True` runs a union-find over the `(timeline_id, coordinate)` graph
the claims induce and emits one row per connected component.  Because every
claim has the spine on its B side, every component contains at least one spine
node, and the spine column is therefore non-null and unique — **at most one row
per spine coordinate**.

Rows are *fewer* than the distinct spine coordinates whenever two spine
coordinates share a projection node: two notes on different staves are engraved
at the same `upper_left_x`, and two spine events can be indexed at the same
`start_time` in a track.  That merging is a property of the specimens, not of
the loader, so the expected row counts are asserted exactly:

| specimen | distinct spine coordinates | cross-section rows |
|---|---|---|
| gymnopédie | 188 | **50** |
| animals | 8 | **8** |
| khomus | 38 | **36** |
| pazzariello | 300 | **208** |
| serie | 1156 | **30** |
| bach | 571 | **38** |

animals is the specimen where no merging occurs, so its whole cross-section is
asserted cell by cell: eight rows, one per animal, each carrying the LOS
coordinate, both audio timings and whichever pictures depict that animal
(`Coloring page` has no cat and no dog; `Animal shapes` has no pig and no
sheep).  Where one picture shows an animal more than once the collapse keeps
the smallest coordinate — the cow's two boxes at `x = 159.0` and `x = 14.25`
appear as `14.25`.

### Fidelity spot-checks

* **Durations** are kept as the verbatim `num` / `den` integer pair, not as a
  reduced `Fraction`: animals' whole-bar rests are `4/4`, and a test asserts
  `duration_num == 4 and duration_den == 4` (a `Fraction` would have collapsed
  them to `1`), while `Fraction(num, den)` is the exact notated value.
* **`<undefined/>` accidentals** (pazzariello, exactly 2) are stored as the
  string `"undefined"` on the note that carries them, never dropped and never
  inferred; both notes keep their sounding pitch alongside, as their names
  `F4 double_sharp` and `A4 natural` and their spelled pitches `{fifths: 13,
  octave: 4}` and `{fifths: 3, octave: 4}`.
* **Ties** (bach, exactly 140) set `tie=True` on the notehead that carries the
  `<tie/>`.
* **Tuplets** (pazzariello, exactly 51) keep all four `tuplet_ratio` integers.
* **Lyrics** (animals 8, pazzariello 129) keep their text and their `hyphen`
  attribute.
* **Track descriptions** reach the timeline whole: a `<track_general>`'s
  `<performers>`, its `<recordings>` attributes and its free-text `<notes>` are
  kept verbatim in `meta`, and a key is absent when the document does not state
  it (gymnopédie's Coleman track notes read `Chase Coleman` and it has no
  `<recordings>`; pazzariello has no `<track_general>` at all).
* **Media references** are recorded verbatim and never resolved: khomus
  declares `file_format="video_avi"` for a `.mp4`, and every one of bach's
  media files is absent from disk — a test asserts both the recorded name and
  the file's absence, proving nothing was opened.
* **Column pruning**: a layer's table carries only the columns the specimen
  populates, so `text` is absent from the gymnopédie LOS table and
  `tuplet_enter_num` appears only for pazzariello.

### Spelled pitch

A `<notehead>`'s `<pitch step octave actual_accidental>` states a spelled pitch: a letter, the
accidental the note sounds with, and an octave. It is stored as every spelled pitch of the
library is, `specific_pitch` `{fifths, octave}` (C = 0 on the line of fifths), a quarter tone as
the note's `cents`; the raw `step` and `actual_accidental` columns are gone, and the note's
`name` is the document's own spelling, `<step><octave> <actual_accidental>` as written. The
verbatim `octave` stays. What proves it, with values worked out by hand from the XML, never
from the loader:

* **The first notes** of each specimen's LOS table (`ScoreNote` rows, document order), as
  `(name, fifths, octave)`: gymnopédie `("F6 sharp", 6, 6)`, `("A6 natural", 3, 6)`,
  `("G6 natural", 1, 6)`; khomus `("B5 natural", 5, 5)` three times; pazzariello
  `("E4 natural", 4, 4)` three times; serie `("F5 sharp", 6, 5)`, `("E5 natural", 4, 5)`,
  `("A5 natural", 3, 5)`; bach `("A5 natural", 3, 5)`, `("D6 natural", 2, 6)`,
  `("C6 natural", 0, 6)`. The letters' positions are F −1, C 0, G 1, D 2, A 3, E 4, B 5, a
  sharp +7.
* **Every accidental is counted.** Per specimen, the accidental words of the notes' names
  equal the `actual_accidental` attributes counted in the file's text by a regular
  expression, and the literals: gymnopédie natural 369, sharp 100; khomus natural 36;
  pazzariello natural 452, sharp 357, double_sharp 1; serie natural 1,337, sharp 1,143; bach
  natural 871, sharp 83, flat 84 (3,065 natural, 1,683 sharp, 84 flat, 1 double sharp in
  all); animals holds no note. Every note of these files states its accidental, so every one
  has a `specific_pitch` (the null counts of `name` and `specific_pitch` over the `ScoreNote`
  rows are 0).
* **No quarter tone, no `cents`.** None of the specimens states one, so no LOS table holds a
  `cents` column, and none holds `step` or `actual_accidental`.
* **Read back.** The gymnopédie LOS timeline's `get_field(SpecificPitch)` gives
  `SpecificPitch(fifths=6, octave=6)` for its first note, and `get_field(Note)` reads that
  note's pitch as the same `SpecificPitch`: the pitch reaches the event type.
* **`actual_accidental` is the sounding alteration, checked against the printed page.** The
  bach specimen's first staff carries one flat in its key signature (`<flat_num
  number="1"/>`). The B of the chord with `event_ref="part_1_voice0_measure11_ev0"` states
  `actual_accidental="flat"` and has no `<printed_accidentals>`: under the key signature it
  sounds B♭, so its row reads `name` `B5 flat` and `specific_pitch` `{fifths: -2, octave: 5}`.
  The B of `part_1_voice0_measure7_ev2` states `actual_accidental="natural"` with a printed
  `<natural/>`, which cancels the key signature: B♮, `name` `B5 natural`, `specific_pitch`
  `{fifths: 5, octave: 5}`. The test reads the key signature and both noteheads'
  `<printed_accidentals>` from the file with ElementTree, so the expected pitches rest on
  what the score prints, not on the attribute the loader reads.
* **Every value the DTD allows.** The IEEE 1599 DTD's `%accidental;` entity lists `none`,
  `double_flat`, `flat_and_a_half`, `flat`, `demiflat`, `natural`, `demisharp`, `sharp`,
  `sharp_and_a_half`, `double_sharp`; each is an accidental count and, for the half and
  three-half steps, a deviation of ±50 cents. A document written in the test holds one chord
  per case, and the LOS rows read `(name, specific_pitch, cents)`:
  `C4 demisharp` `{0, 4}` 50.0, `B3 flat_and_a_half` `{-2, 3}` −50.0, `E4 sharp_and_a_half`
  `{11, 4}` 50.0, `D5 demiflat` `{2, 5}` −50.0, `G2 double_flat` `{-13, 2}` none,
  `A4 none` `{3, 4}` none (`none` states an unaltered note). Where the attribute is absent
  (`step="F" octave="4"`) the name is `F4` and there is no `specific_pitch`: the sounding
  alteration is not stated, and none is assumed. `step="none"` states no pitch: no name and
  no `specific_pitch`, the `octave` kept. A notehead without `<pitch>` has neither. The
  `cents` of the first note reads back on its `Note` (`get_field(Note)[0].cents == 50.0`).
* **An octave that is no integer is valid.** The DTD declares `octave CDATA #REQUIRED`, so
  `octave="?"` or `octave="4.0"` is a valid document. Such a note is read like one without
  `actual_accidental`: a document written in the test holds `<pitch step="B" octave="?"
  actual_accidental="flat"/>` between `C4 natural` and `D4 sharp`; it loads, the B's row
  reads `name` `B? flat` (the spelling as written), `specific_pitch` null and `octave` null,
  and the other two read `C4 natural` `{0, 4}` 4 and `D4 sharp` `{9, 4}` 4 as without it.
* **A value the DTD does not define is refused**, the message naming the value and the
  element's place: `actual_accidental="triple_sharp"` and `step="H"` each raise
  `ValueError` with the exact text (for the first: `The
  <pitch> element /ieee1599[1]/logic[1]/los[1]/part[1]/measure[1]/voice[1]/chord[1]/
  notehead[1]/pitch[1] states actual_accidental 'triple_sharp', which IEEE 1599 does not
  define (none, natural, sharp, flat, double_sharp, double_flat, demisharp, demiflat,
  sharp_and_a_half, flat_and_a_half).`).

### Loader contract

The loader accepts exactly one document (one spine, one bundle) and refuses a
second by whichever door it arrives at — `load()`, and equally the inherited
`load_string()` and `load_element()`, which would otherwise re-enter the parse
and join a second document's timelines to the first's.  All three raise the
loaders' shared single-source `ValueError` (`tests/loader/README.md`,
"Single-source loaders"), whose message names the held file, and a test drives
each of them; two paths in one call are refused before either is parsed.  `create_timeline(uid)`
builds once and returns the cached timeline,
`create_timelines(id_pattern=...)` filters by uid regex, `create_group()`
returns `None`, and `get_field(MatchClaim)` follows the selector pattern: both
`MatchClaim` and `MatchClaimField` resolve to the document's single claim
field, anything else raises `TypeError`, and calling it before `load()` raises
`RuntimeError`.

### Note types

The LOS of an IEEE 1599 document spells each notehead (`specific_pitch`, see "Spelled pitch") on
a staff and in a voice: its note rows are `ScoreNote`, never the abstract `Note`. The event
census counts `ScoreNote`, `Rest` and `Syllable` rows exactly (469, 88, 0 for the Gymnopédie;
36, 2, 0 for Khomus) and the table holds no row of any other type, so a notehead typed `Note`
leaves the census short.

The MTD reads its MIDI files with `ScoreMidiLoader(parser="mido")`, whose note rows are
`MidiNote`; the reader takes them by `filter(event_type="Note")`, the notes of every subtype.
The ten notes of MTD0807 are `["MidiNote"] * 10` and their minted IDs take the type's prefix
(`midinote_…`), seeded as before.

## `MapsLoader` validation logic

No corpus: the tests write a two-measure MEI score and the MAPS JSON for it
into `tmp_path`, so every expected value below is read off the fixture by hand.
The score is loaded with `VerovioLoader` (the test module is skipped without
`verovio`).

### The score

Two staves, one 9/8 measure followed by a second, so a measure lasts 9/2
quarters and onsets fall on halves of a quarter: what proves that the score
side is the score's own exact position, not a float. Attacks, in quarters:

| quarter | staff 1 | staff 2 |
|---|---|---|
| 1/2 | chord `ch1a`, `ch1b`, `ch1c` | `b1` |
| 3/2 | `n2` | `b2` |
| 3 | `n3` (tie start) | `b3` |
| 9/2 | `n4` (tie end) | `b4` |
| 6 | `n5` | |
| 13/2 | `n6` | |
| 15/2 | `n7` | `b5` |

Both staves open with an eighth rest, so the first attack is at 1/2 and a
quarter before it exists on the score. `n4` continues `n3` and is not an
attack: the MAPS file has no row for it, and nothing in the loader needs one.

### The MAPS file

Seven rows, one per attack time, every onset a dyadic number of seconds whose
product with 44100 is a whole sample:

| obs_num | obs_mean_onset (s) | xml_id | sample at 44100 Hz |
|---|---|---|---|
| 1 | 0.5 | `ch1a`, `ch1b`, `ch1c`, `b1` | 22050 |
| 2 | 1.25 | `n2`, `b2` | 55125 |
| 3 | 2.0 | `n3`, `b3` | 88200 |
| 4 | 3.5 | `b4` | 154350 |
| 5 | 4.25 | `n5` | 187425 |
| 6 | 4.5 | `n6` | 198450 |
| 7 | 5 | `n7`, `b5` | 220500 |

Row 7's onset is written as the JSON integer `5`, the one way a JSON number
can differ from a float, to show it is accepted and read as 5.0 seconds.

### The file as trompa-align writes it

trompa-align's writers (`scripts/trompa_align.py`, `scripts/trompa-align.R` in
https://github.com/trompamusic/trompa-align) state a note on one side only in
two ways: a score note the performance misses gets onset `-1` (the
note-alignment file marks the missing performance note `*`, read as `-1`),
grouped like any other onset and so sorted first; a performed note not in the
score gets the id `trompa-align_inserted_` + its spelled pitch, `#` written
`s`, appended after the sorted rows; the Python writer gives that id as a bare
string. The second fixture follows that shape, eleven rows:

| obs_num | obs_mean_onset (s) | xml_id | what it states |
|---|---|---|---|
| 1 | -1 | `n4` | score note not performed |
| 2–8 | the seven rows above | | as above |
| 9 | 5.5 | `n7` | `n7` played a second time |
| 10 | 2.75 | `"trompa-align_inserted_Cs4"` (bare string) | performed note not in the score |
| 11 | 4.75 | `trompa-align_inserted_Cs4` (in a list) | a second one of that pitch |

`n4` is the tie end, which a performance never re-attacks: a natural note to
be missing. Row 9 repeats `n7` (a repeat played against an unrepeated
score); rows 10 and 11 share one id, as two inserted notes of one pitch do.
trompa-align itself keeps one row per score id (the closest candidate), so
row 9 stands for a file another tool wrote or edited; the loader keeps it as
stated all the same.

### What is asserted, and why it proves the loader

* **Rows verbatim.** `rows` holds the seven dicts as the file states them, and
  `len(loader) == 7`.
* **One claim per listed id.** 4 + 2 + 2 + 1 + 1 + 1 + 2 = 13 claims, in row
  order and within a row in the file's id order. A loader making one claim per
  row would give 7; one per chord or per distinct score position would give 7
  as well, so the count alone tells them apart.
* **Both sides of every claim are events.** The recording holds no event of
  its own, so each listed id of a row at a non-negative onset becomes a
  `Projection` added to the performance timeline, and the claim joins the
  score note to it. For each claim: a first node holding the score timeline's id and
  the event's `xml:id` as `event_id`; the score coordinate, a `Fraction` in quarters,
  equal to the table above (`Fraction(1, 2)` for all four ids of row 1,
  `Fraction(15, 2)` for row 7); a second node holding the performance
  timeline's id and the Projection's minted ID (`projection_…`) as `event_id`; the performance coordinate **on the performance timeline's
  own axis**: on the samples timeline the integer sample of the table (the
  onset converted through `SamplesToSeconds(44100)` before the claim
  exists), on the seconds timeline the onset as a float. A claim keeping
  seconds on a samples timeline, or naming no event, fails.
* **The Projections** (both timelines): the performance timeline holds
  exactly 13 events, one minted `projection_…` per claim, in claim order, each of
  event type `Projection`, its `projection_of` `{timeline_id: <score id>,
  event_id: <xml:id>}` of the score note it stands for, and its start the
  same sample (or seconds) as its claim.
* **Through the bundle, on a samples timeline** (`DiscretePhysicalTimeline`
  in samples with `SamplesToSeconds(44100)`; the bundle is `create_bundle`'s): `get_matchstamp_at(q)` on the
  score gives, on the performance, the integer sample of the table for each
  anchor quarter, with `is_interpolated` false. At quarter 15/4, halfway
  between the anchors at 3 (88200) and 9/2 (154350), the WarpMap gives 121275,
  with `is_interpolated` true.
* **Through the bundle, on a seconds timeline**: the same queries give the
  onsets themselves (0.5 … 5.0) and 2.75 halfway.
* **Before the first anchor**: quarter 1/4 lies on the score but before the
  first anchor (1/2); under the bundle's default `omit` policy the stamp holds
  the score and its one child alone, so the performance does not resolve. The
  child is the score's one child, the movement `mdiv1` (named `I`, so it is a child) holding the
  notes, at offset 0 over
  the whole score: it covers 1/4, so the score's offsets carry the query onto
  it at 1/4.
* **Every stated row, kept** (second fixture). `rows` is the eleven dicts
  verbatim, the bare string included. The claims are 17 = 1 + 13 + 1 + 2, in
  row order:
  * claim 1, a NOMATCH from the score: not synchronous, no anchor, its
    first node on the score naming `n4`, its second on the performance
    naming the NOMATCH sentinel `NOMATCH_SENTINEL` (no node holds a
    coordinate: the note's position is its own on the score; a loader
    dropping the row would give 16 claims; one placing it at -1 s would give
    an anchor);
  * claims 2–14, the thirteen synchronous claims of the first fixture;
  * claim 15, synchronous, `n7` at quarter `Fraction(15, 2)` and 5.5 s: the
    repeated id gives its own claim, not a refusal and not a merge;
  * claims 16 and 17, NOMATCH from the performance: the first node on
    the performance naming one of two minted `projection_…`, the second on
    the score naming `NOMATCH_SENTINEL`,
    Projections standing for no score note (`projection_of`
    null) at 2.75 and 4.75 seconds (the Projections' `start`, as floats; the
    claims hold no coordinate). The file
    gives both notes one id, which can name neither event, so the timeline
    mints theirs; the claim states no name (the first node's `event_name` null): the
    file's id is kept in each Projection's locator (next item), not in the
    MatchClaim table. The performance holds 16 Projections.
* **Every Projection names where the file states it** (second fixture, a
  seconds timeline). The performance's registry rows, in row order, hold
  the locators `row=<i>, key=<xml_id>` (the steps `row` and `key`; a
  locator is written here as its steps `name=value` joined by `, `), the
  row counted from 0 in the file's list and the id the row lists there
  (`locate`'s form): `row=1, key=ch1a`, `row=1, key=ch1b`, `row=1,
  key=ch1c`, `row=1, key=b1`, `row=2, key=n2`, `row=2, key=b2`, `row=3,
  key=n3`, `row=3, key=b3`, `row=4, key=b4`, `row=5, key=n5`, `row=6,
  key=n6`, `row=7, key=n7`, `row=7, key=b5`, `row=8, key=n7`, `row=9,
  key=trompa-align_inserted_Cs4`, `row=10, key=trompa-align_inserted_Cs4`: 16 distinct locators, so the repeated
  `n7` and the two inserted notes sharing one id are told apart by their
  row, and row 0 (the unperformed `n4`) adds none. Every row names one
  parse, the loader's one (`loader.parses`, parser `MapsLoader`,
  source the file's path), which `performance.registry.parses`
  holds. A loader dropping the locator, numbering rows from 1 or giving
  the inserted notes the key in `name` instead fails here.
* **A single inserted note keeps its id.** Adding one inserted row (2.75 s)
  to the first fixture on the samples timeline gives a last claim naming the
  Projection `trompa-align_inserted_Cs4` itself (no name), at sample 121275,
  `projection_of` null, its locator `row=7, key=trompa-align_inserted_Cs4`:
  an id the file gives once identifies one note.
* **The kinds are logged.** One INFO record names the file and the counts,
  14 score notes at a time of the recording, 1 not performed, 2 performed
  notes not in the score; one WARNING names `n7` in rows 8 and 9. The exact
  messages are asserted, so a wrong count shows.
* **`create_bundle`** builds what users would otherwise assemble by hand: the
  bundle is named after the file (`stated`), holds the score in group
  `score` and the performance in group `performance`, and carries the 17
  claims of `create_match_claims` (made again on the same recording: they
  state the same, see the next item). On a samples
  timeline it answers the same
  anchors as the hand-built bundle of the first fixture (quarter 3/2 →
  sample 55125, 15/4 → 121275 interpolated): the NOMATCH claims add no
  anchor, so the WarpMap is unchanged by them.
* **The bundle's package is written and read back.** The score first holds
  a Projection of its own, added while it belongs to no bundle (at quarter
  3/2, standing for no event). `create_bundle` on the second fixture with a
  samples timeline joins both timelines before it makes the claims; the
  performance's 16 Projections (claims 2–15 and the inserted notes' claims
  16 and 17) hold 16 distinct minted IDs, none the score's. `to_file` writes
  the package to `tmp_path`; its registry (`tables/registry.parquet`) holds the 17
  IDs as rows of kind `Projection`, the score's own on the score and the 16
  others on the performance. The registry's 17 Projection rows name where
  each came from: the 16 of the performance their locators of the item
  above and the MAPS file's parse, the score's own no locator and the
  parse of events made in code (its row of `tables/parses.parquet` has
  no `source`; the MAPS parse's row has the file's `file:` URI and
  parser `MapsLoader`, and the write issues one `UserWarning` naming that
  file as a source outside the package's folder). A Projection holds nothing but its ID, its
  position and what it stands for, so its event lives in the registry
  alone: the package holds no pre-parsed Projection table (no
  `projections.parquet`), every one of the 17 rows has a null `location`,
  and the registry's `projection_of` column states what each stands for.
  The 14 of claims 2–15 name the score note on the other side of their
  claim (its `event_id` and the score's `timeline_id`); the score's own and
  the two Projections of the inserted notes (claims 16 and 17, whose other
  side is `NOMATCH_SENTINEL`) name none (null).
  `AlignmentBundle.from_file` reads it back with the 17 claims stating the
  same events and anchors.
  Read back, the performance's registry holds the same 16 `(id, locator,
  parse_id)` triples and `registry.parses` the loader's
  parse, field for field.
* **A second call reuses every Projection.** The loader makes its claims
  through the library's one projection operation, which keeps one Projection
  per score note and position on the performance timeline. Calling
  `create_match_claims` twice on the second fixture with one samples
  timeline gives claims stating the same events and anchors both times
  (the 16 Projections named alike), and the performance
  timeline holds the same 16 rows after the second call as after the first,
  and the same registry rows (each reused Projection keeps its locator and
  parse, none is restated).
  The same holds with row 11 left out, so that the inserted id is given once
  and kept: 15 rows, and both calls' last claim names
  `trompa-align_inserted_Cs4` (the second time as the event the timeline
  holds). Before, a second call added every Projection again and refused the
  kept inserted id.
* **A second reading in one run mints the same IDs.** The claims and the
  Projections are minted from the loader's minter, seeded from the file
  read, never from the minters the process keeps for objects built in code,
  which count on from one build to the next. Two fresh `MapsLoader`s reading
  the second fixture one after the other, each onto the same score and a
  fresh seconds timeline, give equal claim IDs, in order, and equal
  Projection IDs on the two performances; the 17 claim IDs are distinct.

### Refusals

Each refusal raises before anything is created; each test changes one thing
in an otherwise valid fixture, so the refusal can only come from that change.

* **An id not on the score**: a row naming `zz9` → `KeyError` naming the id
  and the pair it is in (`Pair 8: no event with id 'zz9' on timeline
  '<score id>' or its children ...`: the pairs count the listed ids of rows
  1–4 from 0); the performance timeline holds no event afterwards, though
  rows 1–3 were read first (every lookup runs before a Projection is
  added).
* **No path to seconds**: a samples timeline without a C-Map, and a quarters
  timeline without one → `ValueError`.
* **Malformed rows** (`load`): `obs_num` not consecutive from 1 (`1, 2, 4`),
  a missing key, an onset that is a string or a boolean, an empty `xml_id`
  list, an empty id in a list or as a bare string, a top level that is not a
  list → `ValueError` naming the row. None of these is a row trompa-align
  writes.
* **An inserted id at a negative onset** → `ValueError` naming the row: it
  states a note on neither the score nor the recording, which no writer
  means.
* **A second source** → the loaders' shared single-source `ValueError`
  (`tests/loader/README.md`, "Single-source loaders"), naming the held file:
  one MAPS file aligns one performance. The held rows stay; after `clear()`
  the loader reads the other file.

## `MtdLoader` validation logic

Corpus: `mtd` — `MTD_sample.zip`, four themes of the Musical Theme Dataset
in the archive's own layout, all sixteen files MTD ships per theme. MTD's
licensed files are copied byte for byte (`data_ALIGNMENT`, `data_META`,
`data_SCORE_CSV`, `data_SCORE_IMG`, `data_SCORE_MID`, `data_SCORE_SIB`); the
others are stand-ins written from them, shaped like MTD's own files (the
corpus README says how each is made and how it compares with MTD's file):

| theme | movement | recording | excerpt | rows | notes | `MidiTransposition` |
|---|---|---|---|---|---|---|
| `MTD0807` (B689) | `Beethoven_Op002No1-01` (piano) | Brendel, CD 049, Track01 | `00:00.2`–`00:03` | 11 | 10 | `0` |
| `MTD0808` (B690) | `Beethoven_Op002No1-01` | the same track | `01:24.7`–`01:29.2` | 17 | 16 | `0` |
| `MTD1044` (B926) | `Beethoven_Op055-02` (orchestra) | Abbado, CD 007, Track06 | `04:07.1`–`04:15` | 11 | 10 | `0` |
| `MTD1080` (B962) | `Beethoven_Op067-04` (orchestra) | Abbado, CD 009, Track04 | `01:00.75`–`01:06.3` | 29 | 28 | `5` |

Every expected value below is read off these files by hand, or chosen by
the test that changes a file, never computed by the code under test. What
the files hold, per folder:

* `data_SCORE_MID` (Sibelius's export): 480 ticks per quarter, velocity
  80, each note ending one tick before the next onset, the track one tick
  after the last note: MTD0807 3840, MTD0808 7680, MTD1044 2400, MTD1080
  7680 ticks.
* `data_EDM-orig_MID`: the same notes, velocity 60, type 0 at tempo
  500,000 µs per quarter, the track ending at the last note's end: 3839,
  7679, 2399, 7679 ticks.
* `data_EDM-corr_MID`: the same notes, velocity 60, type 1 (a meta track:
  tempo 1,000,000 µs per quarter, time and key signature; a note track),
  the track one tick after the last note: 3840, 7680, 2400, 7680 ticks.
* `data_EDM-alig_MID`: shaped as EDM-corr, the same pitches, each onset
  and end mapped through the alignment rows (linearly between rows) to the
  excerpt's second, a quarter per second, rounded to the tick: MTD0807's
  onsets at ticks 62, 218, 361, 512, 667, 822, 1027, 1058, 1098, 1130 (the
  rows' seconds × 480), the last note ending at 1368 (`2.85 s`), the track
  at 1369; MTD0808 2185, MTD1044 3817, MTD1080 2689 ticks — 0.05 seconds
  and a tick past the excerpt.
* `data_SCORE_XML`: the notes in whole bars of the theme's meter, a pickup
  bar at its own length, the last bar filled with a rest: MTD0807 a
  quarter's pickup and two 2/2 bars (9 quarters), MTD0808 a pickup and four
  2/2 bars (17), MTD1044 three 2/4 bars (6), MTD1080 a pickup and four 4/4
  bars (17); each ends after its SCORE MIDI's end of track, as MTD's own
  files of these themes do.
* the CSV note lists: `Start;Duration;Pitch` rows, seconds and MIDI
  pitches, the header quoted (`"Start";"Duration";"Pitch"`) in EDM-orig,
  EDM-corr and SCORE, unquoted in EDM-alig, as MTD writes them. EDM-orig
  and EDM-corr are byte for byte MTD's own (written from the MIDI file of
  their encoding at its tempo, a tick's second `tick × seconds per
  quarter / 480` as Python writes a float, a duration the end's second
  less the onset's); SCORE's is MTD's own (copied), its rows those of
  EDM-orig for these four themes (the SCORE MIDI file plays at EDM-orig's
  120 bpm); EDM-alig's is a stand-in written from the EDM-alig MIDI
  file's ticks, a quarter per second. Every list holds one row per note of
  its encoding's MIDI file: 10, 16, 10, 28.
* the PDFs, the Sibelius file and the WAV: never parsed by the loader; it
  names these files and reads their bytes only into the ID seed.

Most tests read the corpus archive as it is. A test that needs what the
corpus does not hold (a missing file, an edited row or time, an excerpt
longer than its MIDI, a MusicXML shorter than its MIDI, MIDI and excerpt of
equal length) changes one file in a copy of the extracted archive.

### What would prove the loader right

* **One timeline per file but the CSV note lists, ten per theme.**
  `create_timelines()` for MTD0807 is the CD track (holding the excerpt as
  its child), then the 9 timelines of `THEME_FILES` in its order, named
  `B689 (MTD 0807), EDM-orig MIDI` … `B689 (MTD 0807), EDM-alig MIDI`; the
  excerpt keeps `Theme B689 (MTD 0807)`. No timeline is a seconds timeline
  but the track and the excerpt: a CSV note list has no timeline (its
  notes lie on the timeline it describes, below). A MIDI timeline is on the file's own axis, ticks, int
  (`dlt`, a `DiscreteLogicalTimeline`), never quarters (a timeline takes
  its file's own unit; quarters reach it through a C-Map); MusicXML and
  Sibelius timelines are quarters, fraction (`clt`); the excerpt
  seconds, float (`cpt`); PDFs points, float (`cgt`). For all four themes:
  3 tracks + 4 × 9 roots in the bundle's order of tracks first, four
  fewer per theme than with a timeline per CSV.
* **A MIDI file's timeline is the MIDI loader's.** Each MIDI timeline is
  the one `ScoreMidiLoader(parser="mido")` builds of the file: its notes
  hold the IDs that loader mints for the file read alone (equal lists),
  their registry rows name its parse (parser `ScoreMidiLoader`, the
  file's `jar:` URI and SHA-256 digest) and, as locators, the note-on
  messages (`track=1, message=1`, `track=1, message=3`, … for MTD0807's
  EDM-corr file, whose second track holds the notes); the loader's
  `parses` are these four files' parses, then the MusicXML file's, then
  the alignment file's (next items). Its maps are the ones
  the MIDI loader attaches and no others: quarters reach the timeline
  only through the one ticks → quarters C-Map at the file's 480 ticks per
  quarter (`3840` ticks → `8` quarters; asking for quarters finds one
  map, so the loader adds no second one beside the MIDI loader's), and
  seconds through the ticks → seconds C-Map of the file's tempo map:
  EDM-corr's `1,000,000` µs per quarter gives `3840` ticks → `8.0` s,
  EDM-orig's `500,000` gives `3839` ticks → `3839/960` s, the float
  `3.9989583333333334` (the seconds axis is float); each of the four
  carries a measure map. A loader that kept its own quarters map beside
  the MIDI loader's would make the quarters lookup refuse to choose.
* **Each timeline is as long as its file states.** MIDI: the end of track
  in ticks, an int (MTD0807: EDM-orig `3839`, EDM-corr and SCORE `3840`,
  EDM-alig `1369`; the other themes as listed above), the length the MIDI
  loader gives its timeline, which it locks (`is_locked`: the file
  states its extent, so the length is fixed and this loader sets none;
  the four MIDI timelines are locked, the length unchanged by the lock);
  the
  MusicXML: the end of its last measure (`9`, `17`, `6`, `17`); the
  excerpt `EndTime − StartTime` from the decimal strings (`2.8`, `4.5`,
  `7.9`, `5.55`, the last the float of `"5.55"`); every PDF and the
  Sibelius file `None`. A length that is the last note's end and not the
  end of track (`3839` for EDM-corr) would show the MIDI loader's length
  not taken.
* **Unequal known lengths take part through a child, never stretched.**
  The groups' members of known length that differ are the excerpt and the
  EDM-alig MIDI, and the MusicXML and the SCORE MIDI. In all four themes
  the EDM-alig MIDI ends after the excerpt, so the member is its child
  `B689 (MTD 0807), EDM-alig MIDI, span of the excerpt`, at offset 0, as
  long as the excerpt on the MIDI file's ticks: the excerpt's exact length
  as META's decimals write it, `EndTime − StartTime` (`14/5`, `9/2`,
  `79/10`, `111/20` quarters, EDM-alig's quarters being the excerpt's
  seconds), through the C-Map at 480 ticks per quarter: `1344`, `2160`,
  `3792`, `2664` ticks, int (the MIDI file's own axis; never the float of
  the seconds rebuilt into a ratio). In all four themes the
  MusicXML ends after the SCORE MIDI (9 against 8, 17 against 16, 6
  against 5, 17 against 16) and takes part through its child `…, SCORE
  MusicXML, span of the SCORE MIDI` as long as the MIDI (8, 16, 5, 16).
  Three cases are made by editing a copy: MTD1044's MusicXML without its
  last bar (4 quarters, against the MIDI's 5) makes the SCORE MIDI the
  longer, taking part through its child `B926 (MTD 1044), SCORE MIDI, span
  of the SCORE MusicXML` of length `1920` ticks, int (4 quarters through
  the C-Map, on the MIDI file's ticks) (the SCORE group then holds the
  MusicXML whole and the MIDI's child); MTD0807's `EndTime` `00:03` →
  `00:04` makes
  the excerpt (3.8 s) the longer, and its child `Theme B689 (MTD 0807),
  span of the EDM-alig MIDI` is `float(1369/480)` = `2.8520833333333333`
  seconds long (the MIDI file's 1369 ticks in quarters through its C-Map),
  the EDM-alig MIDI taking part whole; an EDM-alig MIDI rewritten to end
  at tick 1344 (`14/5`, the excerpt's `2.8` exactly) gives no child on
  either side, its length `1344`. A span ending between two ticks is
  placed by the C-Map, never refused: the inverse of the MIDI file's
  ticks → quarters C-Map writes it on the ticks, the nearer tick, a tie
  the even one. Derived by hand from MTD0807's `StartTime` `0.2`: an
  `EndTime` `00:02.9033` gives the excerpt `2.7033` s, shorter than the
  EDM-alig MIDI's `1369/480` quarters, so the MIDI takes part through
  its child; `2.7033 × 480 = 1297.584` ticks, so the child is `1298`
  ticks long (int); an `EndTime` `00:02.896875` gives `2.696875 × 480 =
  1294.5` ticks, a tie between `1294` and `1295`, so the child is `1294`
  (the even tick), where rounding half up would give `1295`. A child is
  never a derivation target and never named by an item.
* **Grouped by encoding.** `create_groups(timelines)` gives per theme four
  groups, named `B689 (MTD 0807), EDM-orig`, `…, EDM-corr`, `…, SCORE`,
  `…, EDM-alig`, with members in this order: EDM-orig {MIDI, PDF},
  EDM-corr {MIDI, PDF}, SCORE {Sibelius, MusicXML or its child, MIDI
  or its child, PDF}, EDM-alig {the excerpt or its child, the MIDI
  or its child} (2, 2, 4, 2 members); each member is the object of the timelines passed
  (identity, not equality), so the groups and the roots form one set of
  trees. `create_bundle()` holds these roots and these groups.
* **Positions convert between the excerpt and the EDM-alig MIDI without a
  stretch.** With the CSV gone, the EDM-alig group holds the excerpt
  (`2.8` seconds, float) and the MIDI file's child (`1344` ticks, int, on
  the MIDI file's own axis) alone, both of known length, and the loader's
  group itself converts. The other groups each hold a member of unknown
  length (a PDF, the Sibelius file), and a group converts no position
  while a member's length is unknown: the EDM-corr group's
  `get_timestamp_at` raises `UnknownLengthError` naming its PDF's
  timeline, and so does the bundle's matchstamp at any claim, since every
  claim names the EDM-corr MIDI file. That is the library's rule for
  members of unknown length, pinned here so that a change of it shows.
  Start and end
  meet exactly (`0.0` s →
  `0`, `2.8` s → `1344`, `1344` → `2.8` s), and so does `1.4` s → `672`;
  `1.0` s gives the int tick `480`. The other way a position carries the
  rounding of the float axis, which holds `2.8` as a dyadic a little
  under `14/5`: tick `480` → `0.9999999999999999` s, tick `1120` (`7/3`
  quarters) → `2.333333333333333` s. These are the values the library
  returns, asserted exactly; they are float arithmetic, not a stretch.
* **Each timeline names its file.** Every one of the fourteen timelines
  states `lrmoo:R7i_is_exemplified_by` an item `{"type": ["melod:Item"],
  "label": "MTD/<folder>/<stem>.<ext>", "schema:isPartOf": [{"id":
  "https://www.audiolabs-erlangen.de/resources/MIR/MTD/MTD_1.0.0.zip"}]}`
  (the excerpt `MTD/data_AUDIO/<stem>.wav`), provenance `imported`, basis
  the DOI, the note `MTD 1.0.0 MTD/<folder>/<stem>.<ext>`.
* **Derivations only where MTD's paper states one.** `dcterms:source`
  `{"id": "#<id>"}`: SCORE MusicXML, MIDI and PDF name the Sibelius
  timeline; EDM-orig PDF the EDM-orig MIDI; EDM-corr MIDI the
  EDM-orig MIDI; EDM-corr PDF the EDM-corr MIDI; EDM-alig MIDI
  the EDM-corr MIDI, the note saying `aligned to the excerpt by
  data_ALIGNMENT`. The EDM-orig MIDI, the Sibelius file and the excerpt
  state none. The CSV note lists' derivations are stated on their items
  (next section), never as the holder's own `dcterms:source`. The ID named is the file timeline's, also where a child of
  it is the group member. The references survive the package round trip.
* **The theme is stated on the derivation roots alone.** EDM-orig MIDI
  and SCORE Sibelius state `schema:isPartOf` the movement and the MTD and
  Barlow and Morgenstern identifiers, provenance note `MTD 1.0.0
  data_META/<stem>.json`; no other file timeline states them.
* **The excerpt states the transposition and the rights.** `rdfs:comment`
  `MTD's MidiTransposition: 0 semitones, the recording against the
  symbolic encodings` for MTD0807, `5 semitones` for MTD1080, `-1
  semitone` after MTD0807's META is edited to `-1`; `dcterms:rights` In
  Copyright and `dcterms:accessRights` COAR metadata-only access, as the
  track has them; provenance note the theme's META file.
* **The notes are the MIDI file's, in its ticks.** MTD0807's EDM-corr
  MIDI timeline holds 10 notes, onsets `0, 480, 960, 1440, 1920, 2400,
  3120, 3200, 3280, 3360` ticks (`0, 1, 2, 3, 4, 5, 13/2, 20/3, 41/6, 7`
  quarters through the C-Map), pitches `60, 65, 68, 72, 77, 80, 79, 77,
  76, 77` in the MIDI loader's `midi_pitch` column (MIDI pitches as ints, as
  `ScoreMidiLoader` writes them, the file's own values), velocity 60, the
  ends `479 … 3839` (each a tick before the next
  onset), the timeline `3840` ticks long; the ten claims name these notes
  in this order, at these onsets. MTD1044's onsets are `0, 480, 960, 1520,
  1600, 1680, 1760, 1840, 1920, 2040` (its sixths `19/6`, `10/3`, `11/3`,
  `23/6` quarters on the tick grid). Every MIDI timeline holds its file's
  notes, with the
  same pitches (EDM-orig's and SCORE's at the same onsets, EDM-alig's at
  the rows' ticks); `to_file(..., events=False)` writes none of them. The
  EDM-corr file is in the shape of MTD's EDM files (type 1 with a meta
  track; note-offs as note-ons of velocity 0), which is what the default
  encoding meets in the full archive.
* **Each alignment row but the last is one Projection and one claim per
  note at its onset.** MTD's alignment states, for each onset of the
  EDM-corr MIDI file, the second of the excerpt at which a person heard it:
  an event of the MIDI file placed on the recording. That is a Projection
  of the note, on the excerpt or, where the row lies outside it, on the
  excerpt's CD track (below), never a CHUNK (a position holding no event):
  no claim of the loader names CHUNK on either node. Per theme Projections
  on excerpt and track = claims = alignment rows − 1 = EDM-corr notes
  matched (10, 16, 10, 28; 64 in all), because every onset of these themes
  holds one note; a Projection count differing from the claim count, or
  from the rows, would show a note left out or projected twice. In the
  corpus the excerpts hold 9, 15, 9 and 27 of them, the tracks the last
  note of each theme (Brendel's track two, MTD0807's and MTD0808's; each
  Abbado track one). Each claim is synchronous and has two nodes: node 1
  the EDM-corr note, node 2 a Projection held by the excerpt or the track
  that node 2 names, whose `projection_of` names exactly node 1's
  timeline and event; checked for every claim of the four themes, so a
  claim pointing at the wrong note's Projection, or at the wrong
  timeline, shows. The excerpt's and the track's Projections are exactly
  those the claims name (equal ID lists, in claim order), and each
  Projection's start is its claim's second on its timeline's axis
  (seconds, float, the declared number type of excerpt and track alike,
  never another). MTD0807's excerpt Projections start at `0.12855` (the
  first row) … `2.2885` (row 8), the floats of the decimals the CSV
  writes, every one an instant (no duration); its last note's Projection
  lies on the track (below). MTD0807's row
  `6.66667;2.20401` is
  the claim from the note at tick `3200` (pitch 77) of the EDM-corr MIDI
  timeline to its Projection on the excerpt at `2.20401` seconds, anchored
  at tick `3200` (int, on the
  MIDI timeline's own axis, ticks) and `2.20401` seconds: the row's
  quarters (`6.66667`) times the 480 ticks per quarter of the C-Map,
  `3200.0016`, lie within half a tick of `3200`. The product is compared
  unrounded, never first placed on the ticks: a row exactly half-way
  between two onsets meets both and is refused (the EDM-corr MIDI of
  MTD0807 rewritten with its first note shortened to one tick and two
  more notes at ticks `1` and `2`, and a row `0.003125` added after the
  first, `0.003125 × 480 = 1.5`: the message
  names `meets 2 onsets` and `['1/480', '1/240']`, where a row rounded
  to a tick first would meet tick `2` alone). MTD1044's `3.16667` is
  tick `1520`. With
  `theme_midi="data_SCORE_MID"` the claims and Projections name the notes
  of the SCORE MIDI timeline instead (the same onsets, velocity 80, which
  tells the two files apart). Provenance `imported`, basis the DOI, note
  `MTD 1.0.0 data_ALIGNMENT`. A row meeting no onset within half a tick
  is refused.
* **The Projections are the loader's, minted at `load`.** A caller
  writing a package of the timelines of `create_timelines()` and the
  claims of `get_field(MatchClaim)` without `create_bundle()` needs the
  claims' events in those timelines, so the excerpts and tracks of
  `create_timelines()` already hold their Projections, and the claims name
  them: the Projection IDs of excerpts and tracks, together, equal the
  claims' node-2 event IDs (64 each, in claim order: theme by theme, its
  excerpt's, then its last note's on the track). A second
  `create_timelines()` of the same loader gives excerpts and tracks
  holding the same Projection IDs, each once (no Projection added twice),
  and those of `create_bundle()` hold the same IDs too; two fresh loaders
  of the same themes with the same seed give equal Projection IDs, and so
  do the archive and its extracted folder. Projection IDs are unique
  across all themes of one load (four themes: 64 distinct IDs), since one
  package holds them all.
* **A bundle without the groups answers a matchstamp.** The timelines of
  `create_timelines()` and the claims in a bundle without the groups: the
  matchstamp at MTD0807's tick `3200` holds the EDM-corr MIDI timeline,
  the excerpt at `2.20401` seconds and, through the excerpt's offset
  `0.2`, the track at `2.40401` (the float sum the library returns).
* **The MusicXML file read for its length keeps its parse.** The loader
  reads each theme's SCORE MusicXML file with a `PartituraLoader` for the
  end of its last measure, and that reading's messages (its floating
  measures) belong in the file's parse log, held by the file's timeline,
  which holds no event, so that a package written from the theme carries
  them. What would break it: the PartituraLoader's parse dropped with the
  loader, adopted but held by no timeline, or held by another file's
  timeline. Checks, exact: in the corpus as it is, each of the four
  themes' SCORE MusicXML timelines holds exactly one parse, parser
  `PartituraLoader`, source the member's `jar:` URI
  (`…/MTD_sample.zip!/MTD/data_SCORE_XML/<stem>.xml`), log None (the
  stand-ins' measures fill their bars), and no other timeline of the
  theme holds a `PartituraLoader` parse. In a copy whose MTD1044 MusicXML
  loses the last note of measure 2 (B4, 80 divisions of 480: the 2/4 bar
  ends 11/6 quarters in), that timeline's parse has the log
  `"UserWarning: Floating measures that do not add up to their bars:\n    short: measure '2' (number 2) ends 11/6 quarters into a bar of 2, and measure '3' (number 3), which it leads to, does not complete the bar"`,
  equal to the loader's parse of the file, and the score's length is
  35/6 quarters.
* **The Projections name the file they were read from.** Each
  Projection's registry row names the parse of its theme's alignment
  file and, as its locator, the data row it was read from, `row=<n>`
  counted from 0 after the header, as every table row's locator counts.
  For MTD0807 the loader's `parses` are the four MIDI files' parses, the
  MusicXML file's (parser `PartituraLoader`), then
  one parse with parser `MtdLoader` and source the alignment file's
  `jar:` URI (`…/MTD_sample.zip!/MTD/data_ALIGNMENT/<stem>.csv`, the form
  of the MIDI files' parses), the excerpt's registry holds that parse
  alone, and its nine Projections name it with locators `row=0` …
  `row=8`, in the order of the claims; the track's registry row of the
  last note's Projection names the same parse and `row=9`. Read from the extracted folder the
  source is the file's path. A Projection naming no parse would be one
  made in code, so the package would write a parse of events made in
  code; after the edits of "Rows outside the excerpt" the Projections
  keep the locators of their own rows (`row=1` … `row=8` on the excerpt,
  `row=0` and `row=9` on the track, with the first row moved before the
  excerpt), so a row placed elsewhere shifts no locator.
* **The last row is checked; it is the end of the last note.** MTD's
  last row is the end of the last note, not an onset: it is checked to be
  that end within half a tick (a row moved by one tick's worth, `7.99792`
  → `8.00000`, is refused), and it makes no Projection or claim of its
  own (the counts above): it is the end of the last note's Projection
  (below). In all four themes its second lies past the excerpt's end,
  0.05 seconds (`2.85` against `2.8`, `4.55` / `4.5`, `7.95` / `7.9`,
  `5.6` / `5.55`), and the excerpts keep META's lengths. The loader's
  `rows_outside_excerpt` lists exactly these four rows, each as `(theme,
  row, quarters, seconds)`, the row the data row counted from 0 after
  the header (as a locator counts it),
  quarters and seconds the exact values of the decimals the row writes:
  `("MTD0807", 10, 7.99792, 2.85)`, `("MTD0808", 16, 15.99792, 4.55)`,
  `("MTD1044", 10, 4.99792, 7.95)`, `("MTD1080", 28, 15.99792, 5.6)`,
  read off the CSVs; a list missing one would show a row dropped
  unrecorded, a further entry an onset row lost. MTD0808's and MTD1080's
  first rows lie at `0.00000` seconds, the excerpt's start, and keep their
  Projections (the counts above): the excerpt includes both its ends.
* **The excerpt is a child of its track at StartTime.** MTD0807 at `0.2`,
  `2.8` long; MTD1080 at `60.75`, `5.55` long. Two themes of one track
  are two children of one track timeline.
* **The track is what MTD says of the recording, and no more.** As
  before: unknown length unless `track_lengths` gives it (a track of
  unknown length is never lengthened to its excerpts), named
  `Beethoven Op002No1-01, Brendel (CD 49, track 1)` (after both movements
  when it holds two), its statements exactly the type, the movements
  recorded, the release, the three MeLODy identifiers, the performer and
  the rights.
* **The selection reads what it names**, **archive and folder are one
  source** (the archive's path, a `zipfile.Path` of it, the folder
  holding `MTD/` and `MTD/` itself give equal timelines, groups and
  MatchClaim tables, IDs included), **two fresh loaders mint equal IDs**.
* **IDs are the minters'.** With `seed=0` the IDs are those a fresh
  `IdMinter(0)` mints in the loader's order: per theme in file-name order
  the excerpt (`cpt`), the 9 file timelines (`dlt cgt dlt cgt clt clt dlt
  cgt dlt`), the children a longer member takes part
  through (excerpt/EDM-alig pair first, a `dlt`, then MusicXML/SCORE
  MIDI, a `clt`), the four groups (`group`), the CSV notes (`midinote`,
  one batch of 40 for MTD0807, list by list in the order EDM-orig,
  EDM-corr, SCORE, EDM-alig, each in its rows' order, so EDM-alig's are
  the excerpt's nine, then the track's one); then the tracks (`cpt`);
  then the Projections (`projection`, one batch, in the order of the
  claims); then the claims (`claim`). Then, when `create_timelines()` builds them,
  the maps of each MIDI file's timeline, in the order of `THEME_FILES`
  (EDM-orig, EDM-corr, SCORE, EDM-alig), six per file, as the MIDI
  loader's store mints them from the minter it is given: the ticks →
  quarters C-Map, the ticks → seconds C-Map, the measure map
  (`measure_map`), the ticks → quarters link of the `ChainMap` reading
  the measure map, its `MeasureRecordMap` link, and the `ChainMap`
  (`cmap` but the measure map). `create_timelines()` shows the first
  three of each file through the timeline (its two C-Maps by unit, its
  `measure_map`): six apart, so placing the CSV notes on the ticks, whose
  conversion builds the inverse of the seconds C-Map for each query,
  draws no ID from the loader's minter; `create_bundle()` of a fresh loader mints its own ID
  (`bundle`) after the claims and then builds the timelines, so its
  manifest holds exactly the 24 map IDs that follow. The maps are the
  MIDI loader's and only their IDs this loader's: a MIDI loader seeded
  from its file's content alone would give two MIDI files equal byte for
  byte (MTD8510 and MTD8522 of `Strauss_Op316` in MTD 1.0.0) maps of one
  ID, which the bundle refuses to join. Made by copying MTD0807's
  EDM-orig MIDI file over MTD0808's in a copy of the corpus: both themes
  load (EDM-orig is not matched against and takes part in no comparison
  of lengths), `create_bundle()` of the movement joins both timelines
  (each `3839` ticks long), and their quarters, seconds and measure map
  IDs are three each, none shared. The notes are the
  MIDI loaders' (each file's timeline is the one its own loader builds):
  each MIDI file's ten notes are those a fresh `IdMinter(seed_from(0,
  <the file's path below MTD/>))` mints (`note`; `data_EDM-corr_MID/
  MTD0807_Beethoven_Op002No1-01.mid` for EDM-corr), the seed of its
  `ScoreMidiLoader`. The path below `MTD/` is the same wherever the
  dataset lies, so the archive and its extracted folder, loaded with
  `seed=0`, give equal note IDs; a seed of the absolute path (the
  archive member's `jar:` URI) would differ between the two and between
  machines.
* **`create_timeline` gives one root by its ID and refuses the rest.**
* **A derived timeline or group is written in its bundle, not alone.** A
  `dcterms:source` names a timeline of the same manifest, and a timeline
  or group written alone is a manifest of its own members only. So the
  EDM-corr PDF timeline of `create_timelines()` or of
  `create_timeline(uid)` refuses `to_dict()` with a
  `timetoshare.SchemaValidationError` naming `#<EDM-corr MIDI id>`, and
  so do the CD track (its excerpt's EDM-alig note list item names the
  EDM-corr MIDI), the EDM-corr group (its MIDI names the EDM-orig MIDI) and the
  EDM-alig group (its MIDI and the excerpt's item name the EDM-corr MIDI) of
  `create_groups()`; the EDM-orig and SCORE groups, whose derivations
  stay inside them (EDM-orig's list item names its own MIDI file,
  SCORE's the Sibelius file), write. The same PDF timeline taken from the bundle of
  `create_bundle()`, the bundle held, writes, its `statements` holding the item and no
  `dcterms:source`, and the track written so holds the excerpt's list item
  without its `dcterms:source` (the library leaves out a reference into the
  bundle's manifest when a timeline is written alone, also inside a
  value node). Pinned so that a change of either rule shows.
* **The package round trip keeps it all.** The bundle written with
  `to_file(..., events=False)` validates with `timetoshare.validate`,
  reads back with 64 claims, equal row for row to `get_field(MatchClaim)`,
  every timeline's statements and length unchanged, the four groups per
  theme with their members, and the Projections of each excerpt and
  each track (written
  although `events=False`: the Projections table holds them, so the
  claims' events resolve) read back, as many as were written, with their
  IDs, durations, `projection_of` and locators unchanged; the read
  bundle's parses equal, field for field, the bundle's parses but the
  MIDI files' and the CSV note lists' (compared by ID: their order is not
  kept), whose notes `events=False` leaves out. The parses are
  compared on the bundle because a parse that no row names (a MusicXML
  file's structure reading) is the manifest's on reading: it is held at
  the manifest's registry and surfaces on every timeline of its trees,
  not on the score timeline alone; the package's `tables/parses.parquet` holds the
  four alignment files' parses (parser
  `MtdLoader`) and the four MusicXML files' (parser `PartituraLoader`,
  the score timelines' structure readings, written with their timelines
  whether or not events are) and no other, the MIDI files' notes being
  left out with `events=False`. Writing warns that these parses' sources lie outside
  the package's folder and are written as `file:` URIs (the library's
  rule for a parse source outside the package, pinned so that it shows).
  Their starts do not
  survive (see "Known issue: Projection starts after the package round
  trip").

### The CSV note lists are notes on the timelines they describe

A CSV note list states notes of its encoding in seconds; MTD wrote the
EDM and SCORE lists from the MIDI file of their encoding (or exported
them beside it), EDM-alig's from the alignment. So its rows are notes of
the timeline of the file they describe, never a timeline of their own:
the EDM-orig, EDM-corr and SCORE lists on their MIDI file's ticks (their
seconds through the file's ticks → seconds C-Map), EDM-alig's on the
excerpt in its seconds. What would prove it, and what each check would
catch:

* **No CSV timeline.** No timeline of `create_timelines()` or of the
  bundle is a seconds timeline but the tracks and excerpts, none is named
  after a CSV, and the bundle holds four timelines fewer per theme than
  before (3 + 4 × 9 roots). A CSV timeline surviving shows here.
* **Every row is one note, on the timeline the list describes.** The
  events read from a list are those whose registry rows name the list's
  parse (parser `MtdLoader`, source the CSV's `jar:` URI). Per theme and
  list they are as many as the CSV's data rows, which the test counts
  itself with `csv` from the archive (10, 16, 10, 28 per list), and they
  lie on the EDM-orig, EDM-corr and SCORE MIDI timelines and on the
  excerpt (with the CD track, below), nowhere else. A row dropped, read
  twice or put on another timeline shows.
* **Values: pitch, start and duration as the row writes them.** Each
  note is a `MidiNote` (the type of a note stated by its MIDI pitch, as
  the MIDI files' notes are) with the row's pitch in `midi_pitch`. On the
  ticks, the CSV notes of all four themes equal their MIDI timeline's own
  notes in onset, duration and pitch, row for row: the lists were written
  from these notes, so a second converted to the wrong tick, or a
  duration taken as an end, shows. Pinned by hand for MTD0807's row 7:
  EDM-orig `3.3333333333333335;0.08229166666666643;77` is tick `3200`,
  `79` ticks long (120 bpm: 960 ticks per second); EDM-corr
  `6.666666666666667;0.16458333333333286;77` is tick `3200`, `79` ticks
  long (60 bpm: 480 per second); SCORE's row 7 is EDM-orig's and gives
  the same. Read back through the C-Map, EDM-orig's note starts at
  `3.3333333333333335` seconds, the row's float, and ends at `3.415625`,
  so its duration in seconds is `79/960` where the row writes
  `0.08229166666666643`: the binary rounding of the list's own float
  subtraction, not a value lost to the tick grid (every position of
  every list of MTD 1.0.0 lies on a whole tick, counted independently
  over the archive). EDM-alig's notes on the excerpt keep the floats as
  written: row 0 `0.12916666666666665;0.325;60` starts at
  `0.12916666666666665` seconds and lasts `0.325`.
* **EDM-alig notes outside the excerpt lie on the CD track.** As the
  Projections do (below), and for the same reason: the excerpt keeps
  META's length. A note lies on the excerpt when its start and end (the
  float sum the excerpt's axis takes) lie within `0 … EndTime −
  StartTime`. MTD0807's row 9 `2.3541666666666665;0.49583333333333357;77`
  ends at `2.85`, past the excerpt's `2.8`, so the excerpt holds nine CSV
  notes (rows 0–8) and the track the tenth, at `StartTime` plus its
  second computed exactly from the two decimals and rounded once,
  `2.5541666666666667`, lasting `0.49583333333333357`; every theme's last
  note lies on its track (Brendel's track two, each Abbado track one).
  An edited row 0 starting at `-0.1` lies on the track at `0.1`; at
  `-0.3`, before the track's start (`StartTime` `0.2`), it has a place
  on neither and is refused, naming the row and the file. MTD 1.0.0 has
  no such row.
* **The file each note was read from.** Each note's registry row names
  its list's parse and, as its locator, its data row (`row=0` …),
  counted from 0 after the header. The loader's `parses` are, per theme,
  the four MIDI files', the MusicXML file's, the four lists' (in the
  order EDM-orig, EDM-corr, SCORE, EDM-alig) and the alignment file's;
  a MIDI timeline holds its file's parse and its list's, the excerpt the
  alignment's and EDM-alig's list's. Every list's log is None: the
  reading noticed nothing.
* **Byte-identical lists of two themes are two parses.** A parse's ID
  comes from the file's bytes, never its path, and MTD ships identical
  files for different themes. Were the two lists one parse, its locator
  `row=0` would name a note on each theme's timeline, which a package
  refuses to write. So with a `seed` each list's parse is seeded from
  the loader's seed and the list's path below `MTD/`, as the MIDI
  files' loaders are: MTD0807's EDM-orig list copied over MTD0808's
  (`seed=0`, both themes) gives two parses with one digest and two
  different IDs, recording the seeds `seed_from(0, "data_EDM-orig_CSV/<stem>.csv")`
  of their own paths; the rows naming each lie on its own theme's
  EDM-orig MIDI timeline only, as `row=0` … `row=9`; the alignment
  files' parses record `seed_from(0, "data_ALIGNMENT/<stem>.csv")` too
  (their Projections carry row locators the same way); and the bundle
  writes as a package (`Package.write_bundle`), which, with one shared
  parse, raised naming the locator `row=0`. Without a `seed` the seed is
  None, as for the MIDI files.
* **What the reading notices is logged.** Where a list holds another
  number of notes, or other pitches, than the MIDI file it describes,
  its parse's log says so and the list is read as it is: MTD0807's
  EDM-corr list without its last row gives 9 notes on the EDM-corr MIDI
  timeline and the log `WARNING: The note list holds 9 notes, MIDI
  pitches […]; the MIDI file it describes, MTD/data_EDM-corr_MID/<stem>.mid,
  holds 10, MIDI pitches […]. The list is read as it is.` A list whose
  notes end after its MIDI file's end of track (MTD0807's EDM-orig MIDI
  file copied over MTD0808's, MTD0808's list kept) is logged the same way
  at `load`, and its notes are refused by the locked MIDI timeline when
  the timelines are made (`exceeds timeline length 3839`); MTD 1.0.0 has
  no such list. Both header forms read (the corpus holds both); a header
  `Onset;Duration;Pitch` and a row `x;0.5;60` are refused, naming the
  file.
* **What a list was made from survives.** The timeline holding a list's
  notes states `dcterms:hasPart` the list's item (`MTD/<folder>/<stem>.csv`
  in the archive, provenance note `MTD 1.0.0 MTD/<folder>/<stem>.csv`),
  which states `dcterms:source` the timeline of the file the list was made
  from, with the statement of MTD's paper as its provenance note: EDM-orig's
  and EDM-corr's list their own MIDI file (`made from the encoding's MIDI
  file`), SCORE's the Sibelius file (`exported from the Sibelius file`),
  EDM-alig's (on the excerpt) the EDM-corr MIDI file (`aligned to the
  excerpt by data_ALIGNMENT`). The four holders state it, no other
  timeline does.
* **The notes survive the round trip.** `to_dict(events=True)` →
  `from_dict`: every CSV note of the four themes (4 × 64) is read back on
  its timeline with its ID, type, start, duration and MIDI pitch
  unchanged. The dictionary form writes no registry, so locators and
  parses are compared on the package (`events=False` leaves the notes and
  their parses out; see the package round trip above).
* **The whole archive.** Slow-marked, in the run of the claim counts
  below: the CSV notes per list kind are every data row of MTD 1.0.0, as
  an independent count with `zipfile` and `csv` gives them: EDM-orig
  39,459, EDM-corr 39,393, SCORE 38,483, EDM-alig 39,393; 2,071 EDM-alig
  notes lie on CD tracks; the three themes of Op. 106 hold 16 (MTD0949),
  20 (MTD0950) and 11 (MTD0951) notes per list; no list's log holds a
  message. The independent count also found every list's notes equal in
  number and pitches to its MIDI file's, every position on a whole tick,
  no note past its MIDI file's end of track and no EDM-alig note before
  its track.

### Rows outside the excerpt: Projections on the CD track

The excerpt keeps the length META states (`EndTime − StartTime`, the
WAV's): no timeline grows past what its file states, and MTD's files are
read as they are. A row whose second lies outside its excerpt, below `0`
or past its length (compared exactly with the decimals the files write),
places its notes on the excerpt's CD track instead, at `StartTime +
seconds` on the track: computed exactly from META's and the row's
decimals, then written as the track declares (seconds, float). The
excerpt starts at `StartTime` on the track, so this is the same second of
the recording the row states; a Projection at the row's second on the
track, or `StartTime + seconds` summed in floats, would show in the
values below. Such a Projection is made as the excerpt's are
(`projection_of` the note, the alignment file's parse, `row=<n>`, the ID
from the same batch), and the claim from the note names it on the track.
`rows_outside_excerpt` still lists every row outside the excerpt (its
meaning unchanged). In MTD 1.0.0 these are every last row past the
excerpt's end and 25 onset rows in 25 themes: 19 before the excerpt's
start (MTD1275 `0.00000;-0.30000`, most others a few ten-thousandths)
and 6 past its end (MTD1063 `7.75000;3.32070` on an excerpt 3.3 seconds
long). Both ends are treated alike. Each test edits MTD0807 (excerpt at
`0.2` on its track, `2.8` long) in a copy:

* the first row `0.12855` → `-0.10000`: still 10 claims, every note
  named; the excerpt holds 8 Projections, rows 1 to 8 at `0.45519` …
  `2.2885`, unchanged, locators `row=1` … `row=8`; the track holds the
  first note's Projection at `0.1` (`1/5 − 1/10`), locator `row=0`, then the last note's (below); the claims name, in
  order, the track's first Projection, the excerpt's eight, the track's
  last, each on its own timeline; the excerpt is `2.8` seconds long;
  `rows_outside_excerpt` is `("MTD0807", 0, 0, -1/10)` followed by the
  last row `("MTD0807", 10, 7.99792, 2.85)`; `rows_outside_track` is
  empty.
* the row `2.35321` (onset `7`, data row 9, the last note) → `2.90000`
  and the last row `2.85000` → `3.00000` (the end must follow the onset):
  the last note's Projection on the track at `3.1` (`1/5 + 29/10`),
  ending at `3.2` (`1/5 + 3`), locator `row=9`; the excerpt holds rows 0 to 8,
  unchanged, and stays `2.8` seconds long (an excerpt grown to `2.9` or
  `3` would show the row added); `rows_outside_excerpt` is `("MTD0807",
  9, 7, 29/10)` then `("MTD0807", 10, 7.99792, 3)`.
* row 8 `2.28850` → `2.80000` and the last row `2.85000` → `2.80000`,
  both exactly the excerpt's length: both bounds are inclusive, as the
  lower one is (the first rows at `0.00000` above). Every Projection lies
  on the excerpt (10, locators `row=0` … `row=9`), row 8's at `2.8` (a
  float, exactly the excerpt's length), the last note's at `2.35321`
  ending at `2.8`, the excerpt's end; the track holds no Projection;
  `rows_outside_excerpt` is empty. A bound turned exclusive, or compared
  in floats that miss `2.8`, sends a row to the track and shows here.
* the last note's row `2.35321` → `2.28852` and the last row `2.85000`
  → `2.80000`: the last note's Projection on the excerpt at `2.28852`,
  ending at `2.8`, and the excerpt stays `2.8` seconds long. Its end is
  written as the float of the exact end, `2.8`; the float start plus the
  float of the duration `2.8 − 2.28852` would be `2.8000000000000003`,
  past the excerpt's end, and would grow the excerpt by that much (float
  rounding is monotone, so the float of an exact end within the excerpt
  never passes the excerpt's float length, whereas a float sum may).
  Written as a package (`events=False`) and read back, the excerpt is
  still `2.8` seconds long and the Projection still ends at `2.8`.

### The notes ending last carry their end

MTD states one end (its last row): the end of the notes ending last, the
notes of the MIDI file whose end is its latest, which the last row is
checked to be. No other note's end is stated, so only these notes'
Projections have an end, and every note keeps exactly one Projection.
Each note is placed on its own. A note ending last lies on the excerpt,
ending at the last row's second, when its onset and its end both lie
within the excerpt; otherwise on the track, from `StartTime + onset
seconds` to `StartTime` plus the last row's second (each computed
exactly, then written as a float). Every other note lies where its own
onset puts it, also a note sharing its onset row with a note ending
last: its row is not moved with it. The end is read as written: a last
row whose second lies before the last onset's gives a Projection ending
before it starts, never a refusal. In the corpus each theme has one note
ending last and every end lies past the excerpt, so every such
Projection is on its track, read off the CSVs and META: MTD0807 at
`2.55321` (`0.2 + 2.35321`) ending at `3.05` (`0.2 + 2.85`); MTD0808 at
`88.9931` (`84.7 + 4.2931`) ending at `89.25`; MTD1044 at `254.26158`
(`247.1 + 7.16158`) ending at `255.05`; MTD1080 at `66.05` (`60.75 +
5.3`) ending at `66.35`; each with locator `row=` its last onset row (9,
15, 9, 27), `projection_of` the theme's last note, and its claim naming
it on the track at that start. No excerpt Projection has an end (an end
on any other note would be one MTD does not state), and every excerpt
keeps its length (`2.8`, `4.5`, `7.9`, `5.55`). The duration the library
derives from start and end is not pinned. Three edits of MTD0807's
EDM-corr MIDI file and alignment, in a copy, decide what the corpus does
not show:

* a held note: the note at tick `2400` (row 5, `1.713`) held to the last
  note's end, tick `3839`. Both end last: the held note's Projection
  lies on the track from `1.913` (`0.2 + 1.713`) to `3.05`, the last
  note's from `2.55321` to `3.05`, each with its own row's locator
  (`row=5`, `row=9`); the excerpt holds the other eight, without end;
  the claims stay in the order of the rows (the held note's sixth).
  Moving whole rows, or giving only one of the two its end, shows here.
* a chord at the last onset: a note added at tick `3360`, ending at
  `3600`, before the last note's end. The last note goes to the track as
  in the corpus; the added note stays on the excerpt at `2.35321`,
  without end (its row lies within the excerpt, and its end is not the
  one MTD states). 11 claims, one per note. Known issue: the test is
  marked `xfail(strict=True, raises=ValueError)`. Every Projection read
  from one row takes that row's locator, `row=<n>`, and a locator names
  one event of its parse, so two notes at one onset are refused when the
  timelines are made ("the locator 'row=9' is given to 2 events"); the
  sample themes hold one note per onset. A locator telling the notes of
  one row apart turns the test into an unexpected pass.
* the last row `2.85000` → `2.30000`, before the last onset row's
  `2.35321`: every Projection lies on the excerpt, the last note's from
  `2.35321` to `2.3`, and nothing is refused or listed outside.

### Rows outside the CD track

A row whose second lies before the track's start as well (`StartTime +
seconds < 0`) has no Projection and no claim, and is listed in
`rows_outside_track` (and, being outside the excerpt, in
`rows_outside_excerpt`); it is never clamped to `0` nor shifted. The
track's length is the caller's, given after `load` made the Projections,
so no row is set aside for lying past the track's end (a track length
given shorter than the end of an excerpt or a Projection on it is grown
to that end, as the library grows a timeline that is not locked; not
pinned here). The corpus holds no such row:
the test edits MTD0807's first row `0.12855` → `-0.30000`, `0.2 − 0.3 =
−0.1` on the track: 9 claims, none naming the first note (notes 2 to 10);
the excerpt holds rows 1 to 8, the track only the last note's
Projection; `rows_outside_track` is `("MTD0807", 0, 0, -3/10)` alone,
`rows_outside_excerpt` that row and the last row.

### Projection starts survive the package round trip

A child timeline's events are written on its root's axis and read back by
subtracting the offsets again. The excerpt is a child of its CD track: a
package writes each Projection's start as the excerpt's offset plus its
second, and reading subtracts the offset. On a float axis the writing step
is decimal-exact (each double read as its shortest decimal, the sum taken
exactly, rounded once to the nearest double) and the reading step is the
inverse of the add step, so a start of at most 15
significant digits comes back as written: MTD0807's `0.45519` reads back
`0.45519`, not the `0.45518999999999993` binary subtraction gave.
`test_projection_starts_survive_the_round_trip` asserts that every
Projection start on the excerpts reads back as written, `(id, start)` pair
for pair, for all four excerpts, so the claims' seconds and their
Projections' starts agree after the round trip as before it.

### Claims between a theme's encodings

`create_encoding_claims()` joins the notes of a theme's MIDI files that
are the same note of the theme, two pairs of files per theme (EDM-orig /
EDM-corr, EDM-corr / EDM-alig), each note at its onset in ticks on its
own MIDI timeline (the timelines `create_timelines()` gives, by ID). The
loader makes no claims between EDM-corr and SCORE: SCORE is an
independent encoding, whose notes a theme matcher would have to locate,
and MTD's own build states those claims; so no claim names a note of the
SCORE MIDI timeline. The rules are the dataset's own, so the proof has
two halves: what the rules give where the answer is known
by reading the files, and the published counts of the whole archive,
which a rule bent anywhere would miss.

* **Where every note has its partner.** The corpus's four EDM-orig,
  EDM-corr and EDM-alig MIDI files are byte for byte MTD's own (corpus
  README), all written from the SCORE MIDI file: the four files of a theme
  hold the same notes (onsets, ends and pitches at 480 ticks per quarter;
  EDM-alig's onsets at the rows' ticks, its pitches the same). So every
  note pairs in both pairs: EDM-orig / EDM-corr 10, 16, 10 and 28 claims
  (equal onset, pitch and duration in ticks, both files at 480), EDM-corr
  / EDM-alig the same (equal pitches in the same order), 128 in all, no
  note left without a partner.
  Each claim's node 1 is the n-th note of the first file and node 2 the
  n-th of the second, sorted by onset and pitch, at their onsets in ticks
  (int): a claim joining the wrong note, or written at a position other
  than its note's onset, shows. Eight fields, theme by theme in the
  order EDM-orig / EDM-corr, EDM-corr / EDM-alig, each with provenance
  `inferred`, basis the DOI, and the note naming the theme, the two
  files, how the notes were found and how many of each file stay without
  a partner (MTD0807's two notes are spelled out in full). These are the
  counts MTD's package states for these four themes and pairs.
* **The octave rule.** MTD0807's EDM-corr MIDI file rewritten with every
  pitch an octave lower and its first note shortened by 100 ticks (the
  last note's end kept, so the alignment still reads): no note of EDM-orig
  equals one of EDM-corr, the onsets are equal note for note and every
  pitch moved by -12, so the ten notes pair one to one and the note says
  `moved by -1 octave(s)`, `shifted by -12 semitones`, `1 durations
  changed`. The same file with one pitch left unmoved is not a move by
  octaves: the one equal note pairs by the longest common subsequence
  (1 claim, 9 of each file without a partner). In the first case
  EDM-corr's pitches `48, 53, 56, 60, 65, 68, 67, 65, 64, 65` against
  EDM-alig's unmoved `60, 65, 68, 72, …` share only the run `60, 65, 68`:
  3 claims, EDM-corr's notes 3, 4, 5 (from 0) with EDM-alig's 0, 1, 2, 7
  of each without a partner.
* **Quarters where the resolutions differ.** MTD0807's EDM-orig MIDI file
  rewritten at 960 ticks per quarter, every time doubled: compared in
  quarters, its notes equal EDM-corr's, ten claims, each at the note's own
  ticks (EDM-orig's `0, 960, …`), and the note says `(in quarters)`.
* **No partner, no field.** MTD0807's EDM-alig MIDI file rewritten with
  every note at MIDI pitch 61, which none of EDM-corr's notes has: no
  pitch of EDM-corr equals one of EDM-alig, so EDM-corr / EDM-alig has no field, and `encoding_pairings`
  still lists the pair with 0 claims and all 10 notes of each without a
  partner; the one field left is EDM-orig / EDM-corr.
* **The IDs are the loader's seed's.** Each field mints from its own
  seed, `seed_from(<the loader's seed>, "encoding claims", <MTD ID>,
  "<first> <second>")`: with `seed=0`, MTD0807's EDM-orig / EDM-corr
  claims are the ten IDs a fresh minter of that seed gives. Neither a
  second call nor `create_bundle()` changes them, and no ID the loader
  minted before (Projections, maps, the bundle) moves.
* **`create_bundle()` holds them.** A bundle is one manifest of the
  themes, and the claims between a theme's encodings are part of what
  the loader reads: its MatchClaim table holds the 64 claims of the
  alignment and the 128 between the encodings, 192.
* **The whole archive.** Slow-marked, run against `MTD_ARCHIVE` (MTD
  1.0.0, skipped without it): 76,242 claims, 36,849 EDM-orig /
  EDM-corr and 39,393 EDM-corr / EDM-alig, as MTD's published package
  states them for these two pairs; and the three themes of Beethoven's
  Op. 106 pinned pair by pair from that package's MatchClaim table:
  MTD0949 16, 16, MTD0950 20, 20, MTD0951 11, 11, every note with its
  partner.

### Refusals

Each refusal changes one thing in a copy of the extracted corpus: an
alignment row moved off its onset (`6.66667` → `6.70000`; the message
says that the alignment counts the quarters of `data_EDM-corr_MID` and
names the folder matched against, also when
`theme_midi="data_SCORE_MID"` is chosen), the last row moved, a
`StartTime` not written `mm:ss`, an `EndTime` before the `StartTime`, a
theme's EDM-corr MIDI file removed, its PDF and WAV removed (named both,
the other themes still load), a `theme_midi` that is no encoding folder, a
folder holding no `MTD/data_META`, no source or two in one call, a second
source while one is held, a keyword `create_bundle` or `create_timeline`
does not take, timelines given to `create_groups` lacking a member.
