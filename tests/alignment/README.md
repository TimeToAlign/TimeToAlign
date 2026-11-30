# Alignment Module Tests - Validation Strategy

This document explains **why** the test suite provides evidence that the alignment code is correct, following the TimeToAlign! Zero Tolerance Validation Policy.

## Test Philosophy

The alignment module implements TimeToAlign's multi-level hierarchy:

```
AlignmentAnchor (atomic) -> MatchClaim (low) -> MatchGraph (mid) -> MatchLine (high)
                                 |
                                 v
                  TimelineGroup (members share one start and one end)
```

**NOTE:** A TimelineGroup is an array of timelines sharing one start and one
end; a part of a timeline takes part as a child of it. Its tests live in
`tests/timelines/test_groups.py` and `tests/timelines/test_group_definition.py`;
alignment tests cover consumers of groups.

Each test validates a **specific claim** from the TimeToAlign model. Tests are not exploratory--they verify exact behaviors required by the model.

``WarpMap`` follows the same value-facing vocabulary as the conversion-map
family: calling the map or ``convert_array`` converts values, while
``inverse()`` returns a cached map with swapped source and target identities.
The tests therefore validate inverse values through the returned map and also
assert reciprocal cache identity, rather than treating ``inverse`` as a
value-conversion method.

---

## Shared Test Fixtures (`conftest.py`)

All Thoresen test data constants and shared fixtures are centralised in `tests/alignment/conftest.py`. Individual test files import from conftest rather than defining their own copies.

### Centralised Constants

| Constant | Value | Description |
|----------|-------|-------------|
| `DGT1_SEGMENT_LENGTH` | 967 | Pixels per DGT1 segment (x1 - x0 = 969 - 2) |
| `DGT1_TOTAL_WIDTH` | 4835 | Total DGT1 width (5 × 967) |
| `DGT2_SEGMENT_LENGTHS` | [866, 867, 867, 864, 864] | Per-segment widths for DGT2 |
| `DGT2_TOTAL_WIDTH` | 4328 | Total DGT2 width |
| `AUDIO_DURATION_SECONDS` | 150.0 | Shared audio reference duration |
| `THORESEN_TEST_EVENTS` | 11 events | All events from `thoresen_test.tsv` |

### Centralised Fixtures

| Fixture | Type | Description |
|---------|------|-------------|
| `dgt1_timeline` | `DiscreteGraphicalTimeline` | DGT1 (2009): 4835 px, uid="dgt_1" |
| `dgt2_timeline` | `DiscreteGraphicalTimeline` | DGT2 (2010): 4328 px, uid="dgt_2" |
| `audio_timeline` | `ContinuousPhysicalTimeline` | 150 seconds, uid="audio" |
| `thoresen_segment_claims` | `list[MatchClaim]` | 5 interval claims mapping DGT1↔DGT2 segments; each names the segment events it matches (`system_N` on DGT1, `page_N` on DGT2, the names the graphical fixtures give the segments), its coordinates are integer pixels on both axes, its provenance `Provenance(method="manual", note="thoresen_analysis segment_correspondence")` |
| `dgt1_bundle` / `dgt2_bundle` | `GraphicalBundle` | Full graphical bundles (requires PyMuPDF) |

`test_thoresen_poc.py::TestThoresenSegmentClaims` pins the claim fixture itself: five interval claims, each connecting `dgt_1` and `dgt_2`, contiguous on both sides from 0 to the total width (4835, 4328), with exactly that provenance and the event pairs `(system_1, page_1)` … `(system_5, page_5)` in order.

### IDs in these tests

Every id is minted when its object is constructed: random, `{prefix}_` + 13 base-36 characters, from the seed a test passes (`seed=`) or else from the object's content. `tests/conftest.py` resets the content minters before every test, so no test depends on what an earlier test built. A test that is not about minting never pins a minted spelling: it gives the element a speaking id (`uid="score"`, `id="c1"`) or reads the id through the object (`group.id`, `claim.id`). A test about minting computes the expected id with a second minter of the same seed, never by typing it.

---

## MatchClaims as Sets of Nodes (`test_claim_nodes.py`)

### What We're Validating

A MatchClaim relates two or more nodes, each naming a timeline, an event or
a sentinel there, and its coordinates where it states them; two nodes may
lie on one timeline. The tests prove that the node form adds nothing to,
and loses nothing from, what pairs of nodes state, and that the MatchClaim
table carries every node exactly.

1. **A claim of three nodes is its three pairs.** A synchronous claim with
   nodes on `score`, `take_1` and `take_2` gives, for each pair of
   timelines, exactly the anchors of the two-node claim made of those two
   nodes. If the anchors were derived from node order or from the first
   two nodes only, a pair would come back empty or swapped.
2. **A repeat on one timeline.** A claim with two nodes on `take_1` (the
   passage played twice) answers both of its positions there through the
   plural getter, in node order; its anchors to `score` are one per
   `take_1` node. The anchors between nodes on one timeline are item 9.
3. **Each refusal with its exact message**, from the scalar and from the
   table reader (the same rule read twice must refuse twice): fewer than
   two nodes, NOMATCH on a synchronous claim, NOMATCH on every node, two
   NOMATCH nodes on one timeline, a name or coordinate on a NOMATCH node,
   an end without a start, a synchronous node without a start, an end on
   some nodes of a synchronous claim only, two identical nodes, one
   timeline on two axes, a coordinate no cell holds. The messages are
   compared whole, so a refusal that fires for another reason fails.
4. **Exact round trips.** A field holding a three-node claim with Fraction
   coordinates (`1/3`, and `2/4` read as `1/2`) and a float axis goes
   through `table`/`from_table`, `package_table`/`from_package_table`,
   `to_dict`/`from_dict`, `from_claims` and a Parquet file, and comes back
   equal, its Fraction cells still Fractions of the same value (never a
   float, never a rounded ratio). The package form's `nodes` type is
   TimeToShare's.
5. **A claim that is not synchronous may hold coordinates.**
   `MatchClaim.from_events(..., is_synchronous=False)` records the
   coordinates its event dicts give and none where they give none; such a
   claim survives every round trip of item 4 with its coordinates, and
   gives no anchors.
6. **`from_node_columns` equals `from_claims`.** The claims built from one
   entry per node equal the claims built one by one, row numbers given out
   of order coming back in ascending order.
7. **Node order carries no meaning.** A claim and the same claim with its
   nodes reversed (three nodes, a Fraction and two floats, so a sort by
   any one column or by node position would tell them apart) mint the same
   content id and compare equal, while each keeps its nodes in the order
   written. The table side reads the nodes the same way: two tables whose
   rows hold the same nodes in reversed order mint the same ids for their
   rows without one, and a MatchClaim table written again with a claim's
   nodes reversed succeeds the file it replaces, while changing one node's
   coordinate still fails, naming that node at its position in the
   existing file. A canonicalisation that dropped or merged nodes would
   fail the equality of the reversed claim with a claim of other nodes,
   which is asserted unequal. Equal claims also give equal anchors: the
   reversed claim's `anchors()`, with and without a first timeline, and
   the anchors its MatchClaim table gives when read column by column,
   equal the written claim's in the same order and orientation (pinned
   exactly for the three-node claim). A claim with two nodes on `take_1`,
   stored once with the earlier position first and once with the later,
   gives equal anchors, and a closure query on `score` through it reaches
   the same `take_1` coordinate either way (the earlier position, first in
   the canonical order). Anchors read in stored order would come back
   reordered or swapped, and the closure would follow whichever repeat was
   stored first.
8. **CHUNK on a claim that is not synchronous.** A claim that is not
   synchronous of an event node on `score` and a CHUNK node on `take_1`
   at 1.5 seconds is accepted, gives no anchors, and comes back equal from
   the table reader and from a Parquet file, its CHUNK node keeping its
   start; a CHUNK node without a start stays refused on either kind of
   claim (item 3).
9. **Every pair of nodes gives an anchor, duplicates kept.** A synchronous
   claim of `score` at `1/3` and three nodes on `take_1` (CHUNK at 61.5,
   the event `e1` at 1.5, CHUNK at 1.5) gives exactly six anchors in the
   canonical order: `score`–`take_1` at 1.5, 61.5 and 1.5 again (two
   distinct nodes at one position give two equal anchors, neither dropped),
   then `take_1` 1.5–61.5, 1.5–1.5 and 61.5–1.5, pairs of nodes on the one
   recording. The anchors the claim's table gives when read column by
   column are the same six in the same order and orientation, and the
   MatchGraph built from the claim joins the two positions of `take_1`
   (its four edges: `score` to each `take_1` position, 1.5 to 61.5, and
   1.5 to itself). Deduplicating, or skipping pairs on one timeline, would
   change the count.

## Consumers Read a Claim of Many Nodes as Its Pairs (`test_many_node_consumers.py`)

### What We're Validating

Every consumer built on pairs (the MatchGraph and what is read from it, the
stamp table's anchors, the closure a matchstamp walks) reads a claim of
many nodes as the set of its pairs (`MatchClaim.anchors()`). The proof is
an equivalence: one synchronous claim with nodes on `score`, `take_1` and
`take_2` must give exactly what the three two-node claims made of its
pairs give, compared whole and exactly (Fractions on `score`, floats on
the takes). A consumer that read only the first two nodes, or the first
node against each other, would lose the `take_1`–`take_2` edge and fail.

1. **MatchGraph edges.** The graph's node set and edge set (each edge as
   its two `(timeline, value)` nodes) are equal; so are its stamps'
   coordinates (the stamps MatchLine and WarpMap are read from).
2. **Interval claims.** The same for an interval claim: start and end
   edges for every pair.
3. **Stamp table anchors.** The anchors read column by column from a
   MatchClaim table equal, tuple for tuple and in order, those of the
   three two-node rows.
4. **Closure.** In a bundle holding the three timelines ungrouped, the
   matchstamp at `score`'s position reaches the same coordinates on both
   takes.

A stamp holds one coordinate per timeline, so a pair of nodes on one
timeline (a repeat) is an anchor (`test_claim_nodes.py` item 9) but no
edge of a stamp: a stamp's pairs join two of its timelines. A consumer
that took the pair `take_1`–`take_1` for an edge would list it as a stated
pair of a stamp holding `take_1` once; one that picked a claim's node by
its timeline alone would refuse the repeat or map from the wrong node.

5. **Instant repeat in a matchstamp.** A claim of `score` at `1/3` and
   `take_1` at 10.0 and 2.0: the matchstamp at `take_1` 10.0 and the one
   at 2.0 each give `score` `1/3`, the query kept on `take_1`, and the one
   stated pair `(take_1, score)`; the one at `score` `1/3` gives `take_1`
   2.0 (the earlier node, first in the canonical node order) with the same
   one pair. A claim of `take_1` 2.0 and 10.0 alone gives, at 2.0, a stamp
   of `take_1` alone without pairs; so does each stamp of its MatchGraph,
   while that of the three-node claim lists `(score, take_1)` once.
6. **Interval repeat in a matchstamp.** A claim of `score` `[0, 1)` and
   `take_1` `[10, 12)` and `[2, 4)`: the matchstamp at `take_1` 11.0 is
   read on the node holding 11.0 and gives `score` `1/2`, as the one at
   3.0 does from the other node; the one at `score` `1/2` gives `take_1`
   3.0 (the counterpart is the first node on another timeline in the
   canonical node order); each lists the one inferred pair between
   `take_1` and `score`. A claim of the two `take_1` intervals alone gives,
   at 3.0, a stamp of `take_1` alone without pairs.

## TimelineGroup Architecture

### What a group is

Every member of a group spans the whole group: its 0 is every other member's
0 and its length every other member's length, and a position converts
linearly, `p · len_B / len_A`, exactly. A part of a timeline is a child of it:

```
dgt1_image (0 - 299,400 px)
  └── dgt1_holes, child at offset 15,343 (0 - 277,776 px)
        ═══ group ═══ dlt1_raw (0 - 871,800 ticks)
```

The holes child and the MIDI timeline form the group; the image reaches both
through the child's exact offset.

### Coordinate and Filter Canonicalisation

Alignment coordinate-entry APIs preserve ``Coordinate`` and ``IdCoordinate``
units until the receiving timeline resolves them. Native-unit inputs retain
their value, C-Map-afforded units convert to the timeline's native unit, and
unafforded units raise ``ValueError`` rather than being silently reduced to a
number. An ``IdCoordinate`` must agree with an explicitly supplied timeline
ID. Graph, match-line, and stamp timeline filters use the common
``timeline_ids`` and ``id_pattern`` vocabulary; both constraints must pass.
The tests cover failed and C-Map-backed bundle queries, ID conflicts, and
equivalent graph, group-extension, match-line, and stamp filtering results.

### Key Changes from PerfectAlignment

| Before (deprecated) | After |
|---------------------|-------------------|
| `PerfectAlignment(source_start=0, source_end=277776, ref_start=15343, ref_end=293119)` | `image.add_child(holes, offset=15343)`, then `TimelineGroup(timelines=[holes, midi])` |
| Per-timeline alignment objects | Members sharing one start and one end |
| `group.reference_timeline_id` | No reference: every member spans the group |

---

## Transitive Cross-Group Union & Support Policy (`test_transitive_support.py`)

### What We're Validating

`AlignmentBundle.get_matchstamp_at` assembles the **transitive cross-group
union** reachable from the query, and governs out-of-support transfers with a
`support_policy` (`omit` / `clamp` / `extrapolate`, default `omit`). Two
properties are proven with a synthetic fixture that owns no corpus data:

1. A query reaches **every** timeline of **both** merged bundles, including
   timelines that are only reachable through a bridge timeline. A bridging
   position stated in a derived unit (seconds on a samples timeline) is
   placed on the bridge's own axis through its C-Map when the claim is made,
   so the WarpMap behind the warp is built from coordinates already on the
   axis; the bundle converts nothing when it reads.
2. A coordinate below the first alignment anchor produces **no negative
   coordinate under any policy**, and the three policies produce exact,
   distinct results.

Merging keeps every claim id, and a MatchClaim is addressed by its id
alone: the two source bundles hold different ids (bundle A states its
claims as `star_1` … `star_6`, bundle B's field holds the eight ids minted
at its construction), since a merge refuses two sources holding one id, and
the bridge claim the merged bundle adds afterwards holds the id minted when
it was made. The test compares the merged MatchClaim table's ids with the
ids bundle B still holds and the bridge claim's own, so a merge that
re-mints an id fails.

### Synthetic Fixture Topology

Two bundles are built, then merged with `AlignmentBundle.from_bundles`, then
bridged with `create_match_claims`. Every claim names an event on each side.

- **Bundle A — a star of single claims.** `a1` (score, quarters, exact axis,
  len 100), `a2` (seconds, len 100), `a3` (seconds, len 100), each in its own
  group. Six claims between fixture events (`helpers.match_claim`) at `a1`
  coordinates `{0, 50, 100}`: `a2 = a1` and `a3 = a1 / 2`, given ids
  `star_1` … `star_6`. A query at `a1 = 50` reaches `a2 = 50`, `a3 = 25` by exact anchor.
- **Bundle B — a WarpMap-able columnar `MatchClaimField`.** `b_bridge`
  (samples, int axis, len 1000) carrying a `ScalarMap(0.01, samples→seconds)`
  C-Map, plus `b1` (samples, len 3000) and `b2` (samples, len 3000), each in
  its own group. The field (`MatchClaimField.from_columns`, its eight ids
  minted at construction) holds native-samples instant anchors between
  named events:

  | `b_bridge` (samples) | `b1` (samples) | `b2` (samples) |
  |---|---|---|
  | 200 | 100 | 300 |
  | 400 | 900 | 600 |
  | 600 | 1700 | 900 |
  | 800 | 2500 | 1200 |

  The field's `b_bridge` hull is therefore `[200, 800]`.
- **Bridge A↔B.** `create_match_claims` pairs the position `a1 = 50` with the
  position `b_bridge = 5 seconds`. Both sides are CHUNK (two positions,
  neither timeline holding an event for them): neither timeline gains an
  event, and the claim's anchor holds `a1` at 50 quarters and `b_bridge`
  at 500 samples; the bridge C-Map places 5 seconds at exactly `500
  samples` (`5 / 0.01`). The claim holds the id minted when it was made.
- **Mixed units on one timeline.** A separate bundle (`source`, samples with
  the same C-Map; `target`, seconds) gets three claims from positions
  `source = 2.0 s, 400 samples, 6.0 s` to `target = 20.0, 40.0, 60.0`. Each
  source position is placed on the samples axis when its claim is made:
  `200, 400, 600` samples, the anchors' coordinates on `source`; every
  claim is CHUNK on both sides and `source` holds no event.
  The WarpMap's source array is `[200, 400, 600]` and `transfer(300)` gives
  `30.0`; no range or magnitude inference participates.

### Exact Expected Values

**Merged MatchClaim table:** ids `star_1 … star_6`, then bundle B's eight
ids as bundle B holds them, then the bridge claim's id: fifteen distinct.

**Union query — `merged.get_matchstamp_at(50, "a1:clt_1")` (default `omit`):**

`is_interpolated is False` (the query carries an exact anchor); 6 timelines,
no negatives:

| timeline | coordinate | how |
|---|---|---|
| `a1:clt_1` | 50 | query |
| `a2:cpt_1` | 50 | exact anchor |
| `a3:cpt_2` | 25 | exact anchor |
| `b_bridge:dpt_1` | 500 | exact bridge anchor, placed at 500 samples when made |
| `b1:dpt_2` | 1300 | warp(500) |
| `b2:dpt_3` | 750 | warp(500) |

`b_bridge = 500` lies in the field hull `[200, 800]`, and `np.interp(500, …)`
gives `b1 = 1300` (`900 + ½·800`), `b2 = 750` (`600 + ½·300`).

**Parity.** `b_bundle.get_matchstamp_at(500, "b_bridge:dpt_1")` yields
`b1 = 1300`, `b2 = 750` — identical to the union's B portion for the
transferred timelines.

**Out-of-support query — `merged.get_matchstamp_at(50, "b_bridge:dpt_1")`** (50
samples, below the hull):

| policy | timelines | `b1:dpt_2` | `b2:dpt_3` |
|---|---|---|---|
| `omit` | 1 (`b_bridge` only) | — | — |
| `clamp` | 3 | 100 (`warp(200)`) | 300 (`warp(200)`) |
| `extrapolate` | 3 | 0 (`warp(50) = -500`, floored) | 75 (`warp(50)`, kept) |

`b_bridge = 50` stays present and unaltered under every policy. `a1/a2/a3` are
unreachable from `b_bridge` (the single bridge pair cannot form a WarpMap, which
needs at least two anchors), which keeps the out-of-support counts exact.

---

## Ungrouped Timelines Warp (`test_ungrouped_warp.py`)

### What We're Validating

A timeline that is in no group takes part in matchstamp warping exactly as a
group of that one timeline would: it is a warp source and a warp target. Before
this was true, a query between two anchors on an ungrouped score returned only
the score, even though the bundle's own WarpMap for that pair answers the
position. A test proves the rule only if it holds in the following cases:

1. **Between anchors**, the stamp carries the value the bundle's WarpMap gives
   for the pair, on every retrieval lane: `get_matchstamp_at`,
   `get_matchstamps_at` and `get_matchstamp_table` (struct cells and
   `format="dataframe"` scalars). The value is pinned twice, to a constant
   worked out by hand and to `_get_or_build_warp_map(...).get_coordinate_at`.
   That rules out both a wrong map and a lane that skips the map.
2. **On an anchor**, the stamp still gives the anchor and is not interpolated.
3. **Outside the anchors**, under the default `omit` policy, the recording does
   not appear: the stamp holds the score alone, and the table cell is null.
   A position before the first anchor and one after the last are both checked.
4. **Both directions.** A query on the ungrouped recording reaches the ungrouped
   score, so the ungrouped timeline is a warp source as well as a target.
5. **Parity.** The same bundle answers identically, on the same stamp
   coordinates and `is_interpolated`, in three forms: nothing grouped; the score
   in a group of its own; both timelines each in a group of their own. The last
   form already warped before the fix, so it is the reference.
6. **No claims, no answer.** An ungrouped timeline with no claims to anything
   stays unresolved. In the claimed bundle it never appears, and a bundle of two
   ungrouped timelines with no claims at all answers the queried timeline only.
7. **Interval ambiguity survives the warp.** Two interval claims mapping one
   boundary of `mix` to two different positions of `loop` leave `loop` out of
   the stamp (see "Interval-Claim Position Retrieval"). The closure must not
   fill it from the WarpMap those same claims build, in the ungrouped form or in
   the grouped one. Both live in `test_interval_matchstamp.py`:
   `test_loop_boundary_ambiguity_is_per_claim_and_atomic` (ungrouped) and
   `test_loop_boundary_ambiguity_survives_grouping` (each timeline in a group of
   its own). An interior position of either claim still resolves `loop`: mix 15
   → loop 5 and mix 25 → loop 105.

### Fixture

- `score`: quarters, length 16, exact (`Fraction`) axis.
- `recording`: samples, length 441000, with `SamplesToSeconds(44100)`.
- Four instant claims made with `create_match_claims` from positions, score
  quarters → recording **seconds**: both sides are CHUNK (two positions, no
  Projection), and each seconds position is placed on the recording's sample axis through the
  C-Map when the claim is made, so the claims hold samples
  (`test_claims_hold_the_recording_samples`). Each `seconds × 44100` is whole:

  | score (quarters) | recording (seconds) | recording (samples) |
  |---|---|---|
  | 1 | 0.5 | 22050 |
  | 3 | 1.5 | 66150 |
  | 5 | 2.0 | 88200 |
  | 9 | 4.0 | 176400 |

- `other` (seconds, length 10): a third ungrouped timeline with no claims.

### Exact Expected Values

Linear interpolation between neighbouring anchors:

| score query | recording | how |
|---|---|---|
| 2 | 44100 | `22050 + (1/2)·44100` |
| 7/3 | 51450 | `22050 + (2/3)·44100` |
| 4 | 77175 | `66150 + (1/2)·22050` |
| 7 | 132300 | `88200 + (1/2)·88200` |
| 3 (anchor) | 66150 | anchor, `is_interpolated is False` |
| 1/2, 10 | absent | outside the hull `[1, 9]`, `omit` |

The reverse direction: recording `44100` → score `2`, and recording `77175` →
score `4`. Both are whole quarters, so the float WarpMap lane meets the exact
axis without rounding.

---

## Interval-Claim Position Retrieval (`test_interval_matchstamp.py`)

### What We're Validating

The runtime form of the query determines the stamp form. A coordinate query
always produces a `MatchStamp`; every relevant interval claim maps that position
affinely from the queried side to the counterpart side. An `Interval` query
always produces a `MatchIntervalStamp` by resolving its start and end as two full
coordinate stamps and combining their timeline coverage. Synthetic standalone
timelines isolate claim geometry from group interpolation and corpus data.

The validation covers these exact geometries:

- Closed containment selects an interval claim at both anchors and throughout
  its interior. Anchor queries map to the stored counterpart anchors and are not
  interpolated; interior queries map proportionally and are interpolated.
- Overlapping claims to different counterpart timelines contribute both mapped
  coordinates in first-relevance order. The DJ-set crossfade geometry is checked
  for both a coordinate query and an interval query.
- Adjacent claims mapping one shared source boundary to different values on the
  same counterpart timeline retain both per-claim candidates. The classic
  coordinate mapping omits that timeline, singular retrieval raises with both
  claims and values, and both display forms expose the alternatives.
- Unequal interval extents use proportional mapping. A fraction-canonical case
  pins an exact rational result that binary64 interpolation cannot reproduce.
- Unambiguous interval-derived coordinates participate in transitive closure in
  the same way as other reached coordinates.
- An interval query whose endpoints both reach a timeline yields its exact
  `Interval`. A timeline reached by only one endpoint retains the reached side,
  serializes the other as null, displays the missing side, and refuses interval
  retrieval with the missing side named.
- When both endpoints reach every timeline, each dictionary pair is complete and
  agrees exactly with the constituent `MatchStamp` coordinate projections;
  plural timeline-coordinate retrieval rejects conflicting per-claim
  alternatives before projecting any requested coordinate, and plural position
  retrieval rejects an unsupported element before resolving a preceding valid
  element.
- Raw values, `Coordinate`, `IdCoordinate`, `Interval`, plural position getters,
  and the dispatcher preserve query-form result selection. A mixed collection
  resolves each element independently. Raw and interval inputs without a source
  timeline fail atomically.
- A fraction-canonical source axis compares a converted query and native claim
  boundaries in the exact domain, and the columnar decimal comparison
  distinguishes exact `1/3` from a different fraction with the same binary64
  value.
- Coordinate-query tables materialize unambiguous mapped cells exactly. Interval
  queries have no table form and raise `NotImplementedError`; ambiguous queried
  cells raise instead of becoming null.
- Two instant claims forming `A -> B -> C` retain standalone transitive closure,
  direct-edge transfer fallback remains available, public exports remain stable,
  and a position outside every claim produces a source-only `MatchStamp`.

Every claim names a fixture event on each side (`helpers.match_claim`), its
coordinates on the timelines' own axes; the DJ-set claims are two interval
claims built that way.

Every assertion uses exact `Coordinate`, `Interval`, `Fraction`, dictionary, and
ordering expectations; no tolerance or approximate comparison is used.

---

## Interval Claims Read Exactly, from Any Member of a Group (`test_interval_claim_reading.py`)

### What We're Validating

Two properties of a position read through an interval MatchClaim.

**Exact interior mapping.** An interior position maps affinely,
`cs + (q - qs) / (qe - qs) · (ce - cs)`. When the query and the claim's four
bounds are exact (ints, Fractions) the arithmetic is exact, and the result is
written once, as the counterpart axis declares. The proof is a value no
double can carry: `5180/87` has an odd denominator, so a path that went
through binary64 yields a dyadic ratio (`2094885602530457/35184372088832`)
and an equality with `Fraction(5180, 87)` (type `Fraction`) shows that no
double was on the way. On an int axis the proof is a tie: `7/10 · 45` is
exactly `63/2`, which binary64 computes as `31.499999999999996`; the exact
ratio rounds half to even onto `32`, the double would have given `31`, so the
cell shows the rounding happened once, on the exact ratio. A float axis keeps
double arithmetic: floats in, a `float` out, its value the double the
formula gives (`59.54022988505747`), never a `Fraction`.

**Reading from a group sibling.** A position on one member of a group is
the same instant on every other member. A question started on a member that
carries no claims must read the interval claims of its siblings at its
position there, exactly as the question on the claim-carrying member does.
Before, it listed no claim, and the counterpart came from a WarpMap built on
the claim's anchors (double interpolation): the counterpart `5180/87` on the
sibling question proves that the claim, not the WarpMap, gave it. The
questions are compared on everything they must share: the coordinate on
every timeline, `interval_claims` (claim ids in a stated order), the
per-claim display rows, the plural getter and the table. The order is the
queried timeline's claims first (table order), then each sibling's, each
claim once. A question started on the claim-carrying member is unchanged,
pairs included. `is_interpolated` stays a property of the query node: a
sibling's anchor makes the edge it reads a stated pair, but the sibling
question itself carries no anchor and stays interpolated, as with an instant
claim on a sibling.

### Fixture

- `track`: samples, int, length 2000; `track_hi`: samples, int, length 4000,
  grouped with `track` (position `p` on `track` is `2p` on `track_hi`).
- `score`: quarters, fraction, length 200; `scan`: pixels, int, length 2000;
  `video`: frames, int, length 2000.
- Claim 1 (id `c1`) `track [1000, 1087] ↔ score [56, 63]`; claim 2 (`c2`)
  `track [1037, 1047] ↔ scan [0, 45]`; claim 3 (`c3`, one test only)
  `track_hi [2000, 2174] ↔ video [100, 274]`.
- A float pair: `mix` and `take`, seconds, float, length 200, one claim
  `mix [0.0, 87.0] ↔ take [56.0, 63.0]`.

### Exact Expected Values

| Question | Expected |
|---|---|
| `track` at 1044 | `score` `5180/87` (`56 + 44/87 · 7`), `scan` `32`, `track_hi` `2088`; claims `[c1, c2]`; inferred pairs `(track, score)`, `(track, scan)`, `(track, track_hi)` |
| `track_hi` at 2088 | the same coordinates and claims; inferred pairs `(track, score)`, `(track, scan)`, `(track_hi, track)` |
| `mix` at 44.0 | `take` `59.54022988505747`, a `float` |
| with claim 3: `track` at 1044 | `video` `188`; claims `[c1, c2, c3]` |
| with claim 3: `track_hi` at 2088 | the same coordinates; claims `[c3, c1, c2]` |
| `track_hi` at 2000 (sibling anchor) | `track` 1000, `score` 56; `scan` unreached (outside claim 2 and the WarpMap's hull); stated pair `(track, score)`; `is_interpolated` True (False on `track` at 1000) |
| plural getter and table, `track_hi` at `[2088, 2000]` | rows as the two singular questions; the table's `score` cells `5180/87` and `56`, `scan` `32` and null |

### The display never raises; a value asked for still does

A stamp's claim rows are recomputed when it is shown, from the bundle's
groups as they are then. If the groups were edited after the stamp was
made, a claim the stamp read on a sibling may hold none of the query's
current positions. `str`, `repr` and `_repr_html_` must not raise
(debuggers, logs and test reports call them), so that claim's row is left
out, as a C-Map failing at the coordinate is; a getter asking for a value
keeps raising, since a queried path that cannot resolve raises.

The proof: with claim 3, the stamp on `track` at 1044 lists claims 1, 2, 3,
claim 3 read on `track_hi`. Then `track_hi` is removed from its group (the
group the bundle minted for it, read from `timeline_to_groups`). The
stamp's `repr` is then exactly the one before minus the claim 3 entry, its
`str` lists the five coordinates and the claim rows 1 and 2 (claim 3's row
`track_hi<->video` absent, the others keeping their numbers), and its
`_repr_html_` has eight table rows (the header, five coordinates, two
claims) and no `track_hi<->video`. The stamp's coordinates are untouched (`video` `188`
still among them: the stamp holds what was read when it was made).
`get_coordinates_for(["score"])` and `_ambiguous_interval_candidates()`
raise `ValueError` naming `c3` and the position it no longer holds
(`['track']`), exactly as before the change, which proves the tolerance is
the display's alone. Before the change, `repr` and `str` raised this same
`ValueError`.

### An interval claim between two siblings of one group

The group says `track` 1044 is `track_hi` 2088. A claim between the two
members states another counterpart: `track [1000, 1087] ↔ track_hi [3000,
3174]` (an offset of 2000 samples where the group gives a factor of 2). Asked
on the first member, `track` at 1044, the stamp holds what the claim gives,
not the group: coordinates `track` `1044`, `track_hi` `3088` (`3000 + 44/87
· 174`, exact), in that order; `interval_claims` `[c1]` (the claim given id `c1`); no stated
pair; the inferred pair `(track, track_hi)`; `is_interpolated` True; one
display row, `claim 1 track<->track_hi: track_hi=3088 samples`; no
ambiguity; and the table row the same two cells. The claim is read once
although both members' positions seed the reading: it is relevant on
`track`, the queried timeline, and listed there only. A value
`3088` that no group conversion can give is what proves the claim, not the
group, answered.

---

## A Claim's Bundle Is Never Copied With It (`test_claim_back_reference.py`)

### What We're Validating

A bundle holds its claims as rows of one MatchClaim table
(`match_claim_table`) and materialises a `MatchClaim` when one is read
(`get_match_claims`, a stamp's `interval_claims`). A claim read from a bundle
records that bundle (`MatchClaim.bundle`), so that `get_matchstamp` can be
called without passing it. That record is where the claim is, not part of
what it claims. Copying a claim must therefore never copy the bundle: a deep
copy of one claim that dragged its bundle along would copy the whole
alignment, so retrieving `k` claims and copying them would cost `k` times the
bundle.

Wall time cannot prove this (it depends on the machine and is not an exact
value). What proves it is the number of claims copied, counted by wrapping
`MatchClaim.__deepcopy__`: it is the number of claim objects the operation
actually duplicated, independent of speed.

- **A claim read records its bundle.** Every claim `get_match_claims` returns
  has `bundle is` the bundle; their ids are the ones the claims were given,
  in the order added, `chain_0` … `overlap_3`.
- **One claim, one copy.** Deep-copying one claim read from the bundle
  (`copy.deepcopy` and `model_copy(deep=True)` alike) copies exactly that
  claim: the copy count is 1, the copied object the claim itself.
- **A copy is held by no bundle.** The copy's `bundle` is `None`: the bundle
  is not copied with it, and a copy is not a row of the bundle's table, so
  naming that bundle would state a membership that does not exist. The
  original still records the bundle. The copy equals the original (`__eq__`
  reads the fields only) and is a different object.
- **A copied bundle copies its table, and its claims record the copy.**
  Deep-copying the whole bundle copies its table (a different
  `match_claim_table` object, `match_claim_table.table` equal row for row,
  303 rows) and
  no claim object, since the bundle holds none: 0 claim copies. Every claim
  read from the copy records the copy; every claim read from the original
  still records the original; the two lists are equal.
- **Retrieval copies no claim.** `get_matchstamp_at` at a position four
  interval claims cover makes zero claim copies; the stamp's
  `interval_claims` are those four claims, read from the table in table order
  (ids and equality to the claims `get_match_claims` returns at the same
  rows), and they record the bundle. A `MatchStamp` copies its list, not the
  claims in it: a caller appending to the list it passed leaves the stamp's
  list unchanged, and the stamp holds the very claim object it was given.

### Fixture

Two standalone float-canonical `floating_measures` timelines, `score` and
`perf`, length 1200. Claim `i` (`i = 0 … 299`, id `chain_{i}`) is an
interval claim between two fixture events (`helpers.match_claim`) mapping
`score [i, i + 1]` to `perf [2i, 2i + 2]`; three further claims `score [10,
12]`, `score [10.25, 10.75]`, `score [9, 11]` (to `perf [20, 24]`, `[20.5,
21.5]`, `[18, 22]`; ids `overlap_1` … `overlap_3`) overlap position `10.5`,
which claim 10 (`chain_10`) also covers. The query at `score 10.5` is
therefore covered by exactly four claims; they all map it to `perf 21`.

### Exact Expected Values

| Operation | Claims copied | Back-reference |
|---|---|---|
| `get_match_claims()` | 0 | every claim's `bundle is` the bundle |
| `copy.deepcopy(claim read)` | 1 (that claim) | copy `None`, original the bundle |
| `claim.model_copy(deep=True)` | 1 (that claim) | copy `None`, original the bundle |
| `copy.deepcopy(bundle)` | 0 | every claim read from the copy records the copy |
| `get_matchstamp_at(10.5, "score")` | 0 | `interval_claims` are `chain_10`, `overlap_1`, `overlap_2`, `overlap_3`, recording the bundle |

The stamp's `perf` coordinate is `21` floating measures, a float on the float
axis.

---

## A Matchstamp Reads Only the Claims Naming Each Timeline (`test_closure_work.py`)

### What We're Validating

A matchstamp's closure visits every timeline of the bundle's trees that holds
the position: a score with loader category children or unfolded spans, and
recordings with feature and track children, put dozens to hundreds of
timelines on that walk while claims name only a handful of them. The bundle
holds its claims as rows of one MatchClaim table, so two pieces of work must
scale with the claims naming a timeline, never with the table's length times
the number of timelines visited:

- **Relevance.** Only a claim naming a timeline can be relevant to a position
  on it. Each visited timeline cuts the table once, a vectorized cut
  (`MatchClaimField.connecting`, through `_claims_naming`) cached per timeline
  and table state, however often the timeline is asked; only the rows of that
  cut holding the position are materialised as claims (`_materialized`). A
  timeline no claim names cuts zero rows and materialises none.
- **MatchLines.** A MatchLine is built from the claims naming its source only,
  and a source no claim names has no line: nothing is materialised for it.

Wall time cannot prove either (it depends on the machine and is not an exact
value). What proves it is the amount of work, counted by wrapping
`MatchClaimField.connecting` (cuts per timeline, rows per cut),
`AlignmentBundle._materialized` (claims materialised per call),
`MatchLine.from_claims` (lines built, with their source) and
`AlignmentBundle._transfer_to_group` (warps attempted, with their source).
These counts are exact for the fixture and independent of speed; a cut
repeated per request, a cut that is not narrowed to its timeline, or a line
built from the whole table changes them. The stamp itself is pinned too, so
the counts cannot fall by reaching fewer timelines.

### Fixture

Quarters and seconds: exact (fraction) quarters, float seconds, every claim a
synchronous instant claim between two fixture events (`helpers.match_claim`).

- Group `score_group`, members in order `score`, `facsimile`, `edition`, all
  quarters of length 40. `score` has 20 children `part_1` … `part_20`, each of
  length 40 at offset 0 (category children spanning the whole score).
- Groups `perf_n_group` (`n = 1, 2, 3`), each holding one seconds timeline
  `perf_n` of length 120 with 10 children `perf_n_track_1` … `perf_n_track_10`, each of
  length 120 at offset 0.
- Group `recording_group` holding the seconds timeline `recording`, length 50.
- Claims, in this order: for each `n`, 21 instant claims `score q` ↔
  `perf_n n·q` for `q = 0, 2, …, 40` (63 claims); then 2 claims `edition 0` ↔
  `recording 5.0` and `edition 40` ↔ `recording 45.0`. 65 claims in all.

Query: `get_matchstamp_at(11, "score")`, between two anchors, so every other
timeline is reached by a warp, the group or the tree.

### Derivation of the counts

- **Cuts.** The closure visits 57 timelines (the stamp's). `score` is asked
  for its relevant claims three times (the interval-claim scan, the
  exact-anchor MatchGraph, the closure) and cut once; every other visited
  timeline is asked and cut once. 57 cuts, one per timeline. The rows cut are
  the claims naming each: `score` 63, `perf_1`–`perf_3` 21 each, `edition` 2,
  `recording` 2, the 51 others (`facsimile`, the parts, the tracks) 0:
  63 + 63 + 2 + 2 = **130** rows.
- **Relevance materialises nothing.** No visited timeline holds an anchor at
  its position: `score` 11 and `edition` 11 (anchors at even quarters, at 0
  and 40), `perf_1` 11.0, `perf_2` 22.0, `perf_3` 33.0 (anchors at `n·q`, `q`
  even: 22 would need `q = 11`, 11 and 33 are odd multiples), `recording`
  16.0 (anchors 5.0, 45.0). Each of the 59 relevance reads (3 on `score`, 56
  more timelines) materialises 0 claims.
- **MatchLines.** The closure pops `score` first. Its group adds `facsimile`
  and `edition`; then it warps into the four other groups, 4 calls of
  `_transfer_to_group`, all from `score`: `perf_1`–`perf_3` directly through
  `score`'s MatchLine (built from the 63 claims naming `score`), `recording`
  indirectly — `score`'s line does not reach it, `facsimile` names no claim
  (no line, nothing materialised), `edition`'s line (built from its 2 claims)
  does, at `11 + 5.0 = 16.0`. Every group is then reached, so no later node
  warps. MatchLines: `["score", "edition"]`.
- **Materialised, in call order:** the 3 relevance reads on `score` (0 each),
  `score`'s line (63), `edition`'s line (2), the 56 other relevance reads (0
  each): `[0, 0, 0, 63, 2] + [0] * 56`, 65 claims in all — the claims of the
  two lines, never the table times the timelines visited (57 × 65 = 3705).

### Exact Expected Values

| Measure | Value |
|---|---|
| table cuts | 57, one per visited timeline |
| rows cut | 130 (`score` 63, `perf_1`–`perf_3` 21 each, `edition` 2, `recording` 2) |
| claims materialised, per call | `[0, 0, 0, 63, 2] + [0] * 56` |
| MatchLines built, by source | `["score", "edition"]` |
| `_transfer_to_group` calls, by source | `["score"] * 4` |
| timelines in the stamp | 57 (3 score group, 20 parts, 3 performances, 30 tracks, `recording`) |
| `perf_1`, `perf_2`, `perf_3` | `11.0`, `22.0`, `33.0` seconds |
| `edition`, `part_7` | `11` quarters each |
| `recording` | `16.0` seconds |

---

## Every Timeline of a Bundle's Trees (`test_nested_addressing.py`)

### What We're Validating

A bundle answers for every timeline of the trees it holds, whatever its depth
and whether or not it was added, registered or grouped. Registering is how a
timeline enters a bundle (its root comes along); it is not a condition for
being found. Each timeline of a tree reaches every other one of that tree by the
exact parent-child offsets, the first transfer mechanism, and a timeline appears
in a stamp exactly when it holds the position by the timeline's own
parent-to-child rule: `[0, length)`, plus its end where no sibling starts there,
applied along the path — a position carried down reaches a timeline only if
every child on the way holds it, as in the root's own stamps and tables
(`../timelines/README.md`, `test_offset_arithmetic.py`). The walk up starts
only from a position on the queried timeline, closed `[0, length]`: its own end
is its own whatever its siblings do, since the position was asked of it. An
ancestor contains that span, end included, so no span of its own is checked. A
position outside the queried timeline lies on no ancestor and reaches no
relative through the tree; the stamp then holds what the other mechanisms give
(the queried timeline alone where nothing else applies), exactly as a
timeline's own stamp and a group's answer outside their span, without raising.

Before this held, a timeline between a registered root and a grouped
descendant (a "middle ancestor") was invisible: querying it raised `KeyError`,
and stamps queried from the root, the descendant or the descendant's group
partner left it out while including the timelines on either side of it. The
same was true of every unregistered sibling. A test proves the rule only if it
holds in the following cases:

1. **Lookup.** `get_timeline` returns the nested timelines themselves (identity),
   at depth one and two, while the registry is unchanged: `timeline_ids` still
   lists only what was registered. Addressing must not enrol anything, or the
   dictionary form would change.
2. **The middle ancestor as query.** A query on it returns every timeline
   reaching the position: its child, the root, the child's group partner and the
   partner's claimed recording, each at its exact value, in a fixed order.
3. **The middle ancestor in others' stamps.** Queries at the same instant from the
   root, the grouped descendant and its group partner all return the same
   coordinate set, the middle ancestor included. Four sources agreeing rules out
   a rule that depends on where the query starts.
4. **Only the timelines holding the position appear.** At the boundary between
   two unregistered siblings only the one starting there appears (`clt_4` at 0,
   not `clt_3` at 312): one position on the root names one movement, as it does
   in the root's own stamps. The end of a child nothing follows stays on it:
   `clt_7` ends at 27 inside `clt_4`, which runs on, so `clt_4` 27 still reaches
   `clt_7` 27 and, through its group and the claim there, `cpt_1` 9.0. A
   position covered by one child only shows that child and the root. An
   unregistered branch with no group and no claim is reached by offsets alone.
5. **The walk up starts on the queried timeline.** A small tree pins it (fixture
   below): a position past the queried child's end and one before its start
   reach no ancestor, so neither the parent nor the sibling the parent would
   carry the position into appears; the queried child's own end does reach its
   parent, and from there only the sibling starting at it (and that sibling's
   child), while the queried child's own child keeps its lone end. Before the
   rule, `A` 6 came back with `P` 6, `B` 2 and `B1` 2, and `A` -1 with `P` -1:
   positions the queried timeline does not have, carried onto timelines that
   do.
6. **Every lane follows.** The plural getter, the key getter (`_for`), the
   position table and the coordinate getter all give the same values as the
   singular stamp; they share one assembly path, and the test pins each of them.
7. **Filters select among every known timeline.** `within`, `id_pattern`
   and `include_units` keep exactly the nested timelines they name, beside
   the queried `clt_1`, which a stamp always keeps: `within={"clt_4",
   "cpt_1"}` → `clt_1`, `cpt_1`, `clt_4`; `id_pattern=r"^clt_[47]$"` →
   `clt_1`, `clt_7`, `clt_4`; `include_units={seconds}` → `clt_1`, `cpt_1`.
8. **An unknown id** still raises `KeyError`, naming every timeline the bundle
   knows: the registered ones in registration order, then each root's other
   descendants depth-first.

### Fixture

- `clt_1`: root, quarters, length 1616, children at exact offsets:

  | child | offset | length | span on `clt_1` |
  |---|---|---|---|
  | `clt_2` | 0 | 356 | `[0, 356]` |
  | `clt_3` | 356 | 312 | `[356, 668]` |
  | `clt_4` | 668 | 324 | `[668, 992]` |
  | `clt_5` | 992 | 624 | `[992, 1616]` |

- `clt_7`: child of `clt_4` at offset 0, length 27, so `[668, 695]` on `clt_1`.
- `clt_6`: quarters, length 27, grouped with `clt_7` (one group, `score`).
- `cpt_1`: seconds, length 10, ungrouped, with two instant claims to `clt_6`
  between fixture events (`helpers.match_claim`): `0 ↔ 0.0` and `27 ↔ 9.0`.
- Registered: `clt_7` (bringing its root `clt_1`), `clt_6`, `cpt_1`.
  `clt_2`..`clt_5` are neither registered nor grouped.

### Exact Expected Values

| query | expected coordinates (in this order) |
|---|---|
| `clt_4` 27/2 | `clt_4` 27/2, `clt_7` 27/2, `clt_1` 1363/2, `clt_6` 27/2, `cpt_1` 4.5 |
| `clt_1` 1363/2, `clt_7` 27/2, `clt_6` 27/2 | the same five values |
| `clt_4` 27 | `clt_4` 27, `clt_7` 27, `clt_1` 695, `clt_6` 27, `cpt_1` 9.0 |
| `clt_1` 668 | `clt_1` 668, `clt_7` 0, `clt_6` 0, `cpt_1` 0.0, `clt_4` 0 |
| `clt_3` 312 | `clt_3` 312, `clt_7` 0, `clt_1` 668, `clt_6` 0, `cpt_1` 0.0, `clt_4` 0 |
| `clt_4` 0 | `clt_4` 0, `clt_7` 0, `clt_1` 668, `clt_6` 0, `cpt_1` 0.0 |
| `clt_1` 1616 | `clt_1` 1616, `clt_5` 624 |
| `clt_1` 100 | `clt_1` 100, `clt_2` 100 |
| `clt_5` 300 | `clt_5` 300, `clt_1` 1292 |

`1363/2 = 668 + 27/2`; `cpt_1` 4.5 is the WarpMap between the two claims,
`(27/2) / 27 · 9`, and 0.0 and 9.0 are the claims' own anchors. `clt_3` 312
is the root's 668, which `clt_4` holds and `clt_3` does not; the root's end 1616
is the end of `clt_5`, the last movement, which nothing follows. The order is the
query timeline, then the registered timelines in registration order, then the
other descendants depth-first; a filter keeps that order. Quarters values are
`Fraction`s on every lane, seconds values floats.

The key getter is pinned with an event stored on `clt_4` at 27/2: the root
finds it among its children, so the root owns it, and the stamp is the root's
query at 1363/2, `clt_4` included. The table at `clt_4` 27/2 has the columns
`clt_7`, `clt_1`, `clt_6`, `cpt_1`, `clt_4` (the registered timelines in
registration order, then the descendant `clt_4`: see "MatchStamp table
order"), the `clt_4` column naming its timeline in the field metadata.

### The Walk Up Starts on the Queried Timeline

- `P`: root, quarters, length 8, registered alone; children `A` at 0 and `B` at
  4, each of length 4; `A1` in `A` and `B1` in `B`, each at 0 with length 4.

| query | expected coordinates (in this order) |
|---|---|
| `A` 6 | `A` 6 |
| `A` -1 | `A` -1 |
| `A` 4 | `A` 4, `P` 4, `A1` 4, `B` 0, `B1` 0 |
| `A` 0 | `A` 0, `P` 0, `A1` 0 |

`A` 6 would be `P` 6, which `B` holds at 2; it is not on `A`, so the tree is not
entered. `A` 4 is `A`'s own end: `P` 4 is the boundary `B` starts at, so `B` and
`B1` take it, and `A1`, which ends with `A` and is followed by nothing inside
it, holds its end. The queried timeline's coordinate is kept as asked in every
row. Values are `Fraction`s.

### Claims on an Unregistered Nested Timeline

A claim names the timeline it was made on. When that timeline is a child no one
registered, the bundle must still make the claim, and warp through it, exactly
as it would for a registered timeline. The root's offsets carry a position onto
the child, but they cannot warp it on: the claims build the child's `MatchLine`,
never the root's. So the child must be a warp unit of its own, like every
ungrouped registered timeline. What proves it:

8. **Claims are made on it.** `create_match_claims` resolves event ids on the
   unregistered child, where a registry lookup would raise `KeyError`; an id
   naming no timeline of the trees still raises `KeyError`, naming every known
   timeline.
9. **The warp runs through it between the anchors.** A position between the two
   claims, queried on the child, on its root and on the recording, gives the same
   three coordinates each time. Before, only the two anchors themselves reached the
   recording (an exact-anchor edge needs no warp); every position between them
   stopped at the tree. Three sources agreeing shows the warp runs in both
   directions.
10. **Only through the timeline that holds the claims.** A root position the
    child does not cover reaches nothing else: the root holds no claim, so no warp
    runs from it.
11. **The private coordinate transfer agrees**, in both directions, and is no
    longer refused for an unregistered source or target.
12. **Only a claimed descendant is a unit of its own.** A descendant no claim
    names warps nothing, so it is no unit: a registered root (quarters, length
    100) with 100 unregistered children of length 1, grouped alone, beside a
    grouped recording (seconds, length 100.0) with claims `0 ↔ 0.0` and
    `100 ↔ 100.0` on the root (made by `create_match_claims` from positions,
    CHUNK on both sides), has exactly 2 units, and the stamp at the
    root's 50.5 holds the root 50.5, its child at 50 holding 1/2, and the
    recording 50.5 after exactly 1 transfer (102 units and 298 transfers
    before). In the fixture above, the units are the registered `clt_1` and
    `cpt_1` and the claimed `clt_2`, and the queries of 9–10 give the values
    below.

Fixture (separate from the one above): `clt_1` root, quarters, length 100,
registered; `clt_2` its child at offset 20, length 40, not registered, events
`n1` at 0 and `n2` at 40; `cpt_1` seconds, length 30, registered, events `a1` at
5.0 and `a2` at 25.0. Claims made by `create_match_claims`: `n1 ↔ a1`,
`n2 ↔ a2`.

| query | expected coordinates (in this order) |
|---|---|
| `clt_2` 20 | `clt_2` 20, `clt_1` 40, `cpt_1` 15.0 |
| `clt_1` 40 | `clt_1` 40, `cpt_1` 15.0, `clt_2` 20 |
| `cpt_1` 15.0 | `cpt_1` 15.0, `clt_1` 40, `clt_2` 20 |
| `clt_1` 10 | `clt_1` 10 |

`15.0 = 5.0 + (20 / 40) · (25.0 − 5.0)`; `40 = 20 + 20`. The claims' anchors are
`clt_2` 0 ↔ `cpt_1` 5.0 and `clt_2` 40 ↔ `cpt_1` 25.0, both synchronous, between
the events `n1 ↔ a1` and `n2 ↔ a2` (read back with `get_match_claims`).
`transfer(20, "clt_2", "cpt_1")` is `15.0` and `transfer(15.0, "cpt_1",
"clt_2")` is `20.0`.

### One Step per Edge

A position is carried from the queried timeline along the tree's edges, one
offset addition (child to parent) or subtraction (parent to child) per edge,
exactly as a timeline converts between itself and its children. Going through the
root instead adds the queried timeline's origin and subtracts the other's: on a
float axis that is two roundings, so a child at offset 0 got a value differing
from its parent's in the last digit, and two lanes of one stamp named different
positions. What proves the walk:

12. **A zero offset is the identity on a float axis.** In a drawing with a nested
    child at offset 0, a position on the child and the same position on its parent
    are the same float, whichever of the two is queried; and from the root both
    get one value. The values are a real specimen's (a page drawing in CSS
    pixels), where the sum through the root does not round back: `101.68572501334543
    + 76.70371459980326 = 178.38943961314868`, and `178.38943961314868 −
    76.70371459980326 = 101.68572501334542`.
13. **An exact tree stays exact** across a path that goes up and down again
    (grandchild → its parent → the root → an uncle), with `Fraction` results.

Float fixture: `cgt_1` (css_pixels, float, length 932.2326510101616), its child
`cgt_2` at 76.70371459980326 (length 855.5289364103584), and `cgt_2`'s child
`cgt_3` at 0 (length 713.3617548979767); `cgt_1` registered.

| query | expected coordinates (in this order) |
|---|---|
| `cgt_3` 101.68572501334543 | `cgt_3` 101.68572501334543, `cgt_1` 178.38943961314868, `cgt_2` 101.68572501334543 |
| `cgt_2` 101.68572501334543 | `cgt_2` 101.68572501334543, `cgt_1` 178.38943961314868, `cgt_3` 101.68572501334543 |
| `cgt_1` 178.38943961314868 | `cgt_1` 178.38943961314868, `cgt_2` 101.68572501334542, `cgt_3` 101.68572501334542 |

From the root the value on `cgt_2` is the one subtraction the edge prescribes,
and `cgt_3` repeats it exactly.

Exact fixture: `clt_1` (quarters, length 10) with children `clt_2` at 1/3
(length 4) and `clt_3` at 10/3 (length 2); `clt_3`'s child `clt_4` at 1/2
(length 1); `clt_1` registered. Querying `clt_4` at 1/4 gives `clt_4` 1/4,
`clt_1` 49/12, `clt_2` 15/4, `clt_3` 3/4 (`3/4 = 1/4 + 1/2`, `49/12 = 3/4 +
10/3`, `15/4 = 49/12 − 1/3`), every value a `Fraction`.

### Grouping a Nested Timeline

A group may hold any timeline of the bundle's trees, so every way of founding
or joining a group must find a nested one through the same lookup as the
getters, and must register it as a member is registered (a group member is
always in `timeline_ids`). Before, `add_timeline(t, grouped_with=X)` looked `X`
up in the registry alone and raised `KeyError` for a child no one had
registered. What proves it:

14. **`grouped_with` names a nested timeline.** In the main fixture's tree with
    only the root `clt_1` registered, `add_timeline(clt_6, grouped_with="clt_7")`
    founds one group of `clt_7` and `clt_6` (in that order), registers both
    (`timeline_ids` is `clt_1`, `clt_7`, `clt_6`), and a stamp at `clt_6` 27/2
    reaches `clt_7` 27/2, `clt_4` 27/2 and `clt_1` 1363/2.
15. **`add_group` with a nested member** gives the same membership and the same
    stamp, whether the bundle held the tree before (`clt_1`, `clt_7`, `clt_6`)
    or the group brings it (`clt_7`, `clt_1`, `clt_6`: a member is registered
    with its root right after it).
16. **A name of no timeline** still raises `KeyError`, now naming every timeline
    the bundle knows, nested ones included:
    `Timeline to group with 'clt_9' not in bundle. Available timelines: ['clt_1',
    'clt_2', 'clt_3', 'clt_4', 'clt_7', 'clt_5']`.

---

## Virtual Timelines Holding MatchClaims and Events (`test_virtual_timeline_events.py`)

### What We're Validating

A virtual timeline is a timeline of its manifest: the format lets a
MatchClaim name it on either side and an event row of any type lie on it,
on its own axis (its `unit`, its `number_type`, from 0 to its length; it has
no parent, so nothing shifts a position on it). The bundle must therefore
know it like any timeline, through ONE object per virtual timeline and root
(`VirtualTimeline.as_member`, the group member and the event holder at
once), and the package must write and read its events and MatchClaims as it
does a timeline's. What would prove it wrong:

- a MatchClaim naming it refused as naming no timeline, or its coordinates
  checked against another axis than its own (a refusal for the right axis,
  an acceptance for the wrong one);
- a MatchStamp between it and a recording that differs from what the
  anchors give by linear interpolation, or comes back in another number
  type than each axis declares (a float on the fraction axis, a float on
  the samples axis);
- `get_timeline(<virtual id>)` giving another object than the group member,
  or one that loses its events when the caller drops it;
- an event on it shifted, converted through the FlowMap, written under
  another `timeline_id` or axis than its own, or missing after the package
  is read back; a written package the TimeToShare package check refuses;
- a refusal by event type, or children, flow control or conversion maps
  admitted on it, or an event growing its length (its map gives it);
- its events lost by a writer that writes events inline (`to_dict` /
  `to_file` with `events=True`), or written twice, or read back as an
  unknown key of its entry instead of as events;
- a state that can be built but not written: one event ID held by the tree
  and by the virtual timeline, or events ending past a length its rewritten
  FlowMap gives;
- a refusal that names a remedy the virtual timeline refuses
  (`allow_expansion=True`).

Each expected value below is worked out by hand from the stated lengths
and anchors, then checked against the library once.

### Fixture: the repeat played (quarters, fraction)

`score`: a `ContinuousLogicalTimeline` of 24 quarters (fraction) with the
Regions `a` [0, 16) and `b` [16, 24), the FlowMap `twice` = `[a, a, b]`
and its virtual timeline `played` of 16 + 16 + 8 = 40 quarters (fraction).
`recording`: a `DiscretePhysicalTimeline` of 1764000 samples (int), 40
seconds at 44100 Hz. Both roots are added to the bundle `performance`;
`played` is not added: it is known because its root is.

MatchClaims `played` ↔ `recording`, synchronous, `CHUNK_SENTINEL` on both
sides, start anchors only: (0 ↔ 0), (16 ↔ 705600), (32 ↔ 1411200), so
44100 samples per quarter between the anchors.

| on `played` | on `recording` |
|---|---|
| 0 | 0 |
| 8 | 352800 |
| 16 | 705600 |
| 24 | 1058400 |
| 32 | 1411200 |

Read both ways (from `played` and from `recording`), each value a
`Fraction` on `played` and an `int` on `recording`. The claims come in
through `add_match_claim_field(MatchClaimField.from_package_table(...))`
(IDs `claim_0` … `claim_2` as given) and through `create_match_claims`
with position dicts (both sides `CHUNK_SENTINEL`); both give the same
table of stamps. A coordinate in seconds or in `float` quarters on the
`played` side is refused with the very message a timeline of quarters
(fraction) gives, its ID aside: the check is the one of every timeline.

Interval events of type `Chord`, field `chord` a raw string, made by the
parse `parse_chords` (`ChordReader` 1), added through
`bundle.get_timeline("played").add_events(rows, parses=[parse])`:

| id | start | duration | chord | locator |
|---|---|---|---|---|
| `chord_1` | 0 | 16 | `I` | `row=1` |
| `chord_2` | 16 | 16 | `I` | `row=2` |
| `chord_3` | 32 | 8 | `V7` | `row=3` |

`get_event` gives starts, ends and durations exactly on the virtual axis
(not folded onto the score: `chord_3` starts at 32, which the score does
not have), `get_timestamp_for("chord_3")` the interval [32, 40), and the
bundle's `get_matchstamp_for("chord_3")` reaches `recording` 1411200. The
bundle's registry holds them under `timeline_id` `played`, `unit`
`quarters`, `number_type` `fraction`. A Chord [38, 42) is refused with the
virtual timeline's own message, whole: `virtual timeline 'played' ends at 40
quarters, the length its map gives: nothing on it can end at 42` (never the
locked timeline's `Use allow_expansion=True`), and `allow_expansion=True` is
refused outright: the length is the one the FlowMap gives. A synchronous
pair of positions (`CHUNK_SENTINEL` on both sides) at 42 on `played` and 0
on `recording` is refused by `create_match_claims`'s own check of a span on
a locked timeline, whole message pinned; nothing is added on either side.
A package whose registry row for `chord_3` is moved to start at 38 (ending
at 46) is refused on reading with the virtual timeline's message (`… can
end at 46`): the rows read are held within the length by the same check. `create_match_claims` from the position 16
on `played` to the Onset `onset_16` of `recording` (at 705600) adds a
Projection on `played` at 16, `projection_of` = (`recording`, `onset_16`):
a Projection on a virtual timeline is an event like any other.

### Fixture: RUBATO's measure axis (floating measures, float)

`score`: 16 quarters (fraction), a measure map of four 4/4 bars and the
`FloatingMeasureMap` `to_measures` (1.0 at 0, 2.5 at 6, 5.0 at 16).
The virtual timeline `measures` applies that conversion map
(`score.create_virtual_timeline(<the map>, id="measures")`): `unit`
`floating_measures`, `number_type` `float`, length 5.0, the image of the
score's 16 quarters. `recording`: a `ContinuousPhysicalTimeline` of 32.0
seconds. On `measures` the LocalKey `key_1` (start 1.0, duration 2.5,
`key` `C`) and the MatchClaims (1.0 ↔ 0.0), (3.5 ↔ 20.0): 2.25 on
`measures` is (2.25 − 1.0) / 2.5 · 20.0 = 10.0 seconds, and back. Every
value is a float, on both axes.

### A conversion map applied (`TestConversionMapApplied`)

The format lets a virtual timeline apply any map of its `timeline`: a
FlowMap, or a conversion map, whose virtual axis is the timeline seen in the
map's target unit. A virtual timeline of a conversion map must therefore be
made through the same calls as one of a FlowMap
(`create_virtual_timeline`, `add_virtual_timeline`), hold events and
MatchClaims on its own axis as that one does, and convert positions to and
from its timeline through the map, forward through the map, back through
its inverse, as the timeline itself reads a position in the map's target
unit (`Timeline.get_coordinate_at`). What would prove it wrong:

- the call refused, or a unit, number type or length that is not the map's
  target unit, the map's output number type and the image of the
  timeline's length; a number type chosen against the map accepted (an
  axis's number type is never chosen: it is the map's);
- a position on it rebuilt into another number type (a float position
  coming back as a Fraction, a ratio guessed from 2.875), or converted
  through another map than the one named;
- the repeat of the score unfolded: the map reads the written axis, so
  each written position has one floating measure, never one per pass;
- a FlowMap-applied virtual timeline behaving otherwise than before (every
  other test of this file and of `tests/timelines/` stays green
  unchanged);
- the virtual timeline, its events or its MatchClaims changed or lost by a
  writer and its reader.

Fixture `_anacrusis()`: `score` of 13 quarters (fraction) with a measure map
of four 4/4 bars: the anacrusis `0` [0, 1) (offset in its bar 3), `1`
[1, 5) starting a repeat, `2` [5, 9) ending it (`next` `1`, `3`), `3`
[9, 13). Its `FloatingMeasureMap` `to_measures` has the knots −3, 1, 5, 9,
13 (the anacrusis bar's nominal downbeat, then each downbeat and the end)
at 0.0, 1.0, 2.0, 3.0, 4.0, worked out by hand: a quarter position q in
bar n (downbeat d) is n + (q − d) / 4. `measures` =
`score.create_virtual_timeline(to_measures, id="measures")`.

| call | expected |
|---|---|
| `measures` | `VirtualTimeline("to_measures", "score", 4.0 floating_measures)`, unit `floating_measures`, number type `float` |
| `create_virtual_timeline("to_measures", id="by_id")` | the same map, timeline and length (the ID names the map) |
| `unfold(0)`, `unfold(2)`, `unfold(17/2)`, `unfold(13)` | `[0.75]`, `[1.25]`, `[2.875]`, `[4.0]` floating measures, each a float; one each, the repeat not played |
| `fold(1.25)`, `fold(2.875)`, `fold(4.0)` | 2, 17/2, 13 quarters, each a `Fraction` (the score's number type; 2.0, 8.5 and 13.0 are dyadic, so re-expressing them invents no ratio) |
| `fold` of an IdCoordinate naming `score` | refused: `… is no position of virtual timeline 'measures'` |
| `resolve(score)`, `get_chunk_at(1.25, score)` | refused: a conversion map plays no order of stretches; unfold and fold convert |
| `create_virtual_timeline(to_measures, number_type="fraction")` | refused, whole message pinned; the score holds no virtual timeline |
| `create_virtual_timeline(to_measures, number_type="float")` | accepted: the map's own type |
| `add_virtual_timeline(VirtualTimeline("to_measures", "score", 5.0 fm))` | refused: the map gives 4.0 |

`recording`: a `ContinuousPhysicalTimeline` of 30.0 seconds. MatchClaims
from `recording` to `measures`: (2.0 ↔ 1.0), (18.0 ↔ 3.0), so 8 seconds a
floating measure between them. On `measures` the LocalKey `key_1` starting
at 1.25 for 1.625 (ending at 2.875). Read on the bundle: 1.25 on `measures`
is 2.0 + 0.25 · 8 = 4.0 seconds, 2.875 is 2.0 + 1.875 · 8 = 17.0 seconds,
and back (4.0 and 17.0 seconds give 1.25 and 2.875); every value a float on
both axes. `get_timestamp_for("key_1")` is [1.25, 2.875] floating measures.

Round trip, each exact: `AlignmentBundle.from_dict(bundle.to_dict())
.to_dict() == bundle.to_dict()`, its `virtual_timelines` entry
`{id: "#measures", map: "#to_measures", timeline: "#score", unit:
floating_measures, number_type: float, length: 4.0}` (no name stated); through
`to_file(events=True)` / `from_file` and through a package (whose
TimeToShare check finds no problem), the read bundle holds the virtual
timeline equal to the one written, `key_1` with the same start and duration
(floats), the same MatchStamps at 1.25 and 2.875, and `fold(2.875)` on the
read score is 17/2 quarters again.

**Any conversion map the timeline holds.** A score of 12 quarters with the
`LinearMap` `to_seconds` (0.5 · q, seconds), read from a manifest whose
`virtual_timelines` entry applies it (`in_seconds`, seconds, float, 6.0),
converts as the API-made one does: `fold(3.0)` = 6 quarters (Fraction),
`unfold(6)` = `[3.0]` seconds (float), and the manifest is written back
equal. Made through the API, the same virtual timeline has length 6.0, the
image of 12.

### Round trip

The first fixture, with its chords, claims and Projection, written by
`Package.write_bundle` + `Package.to_file` into `tmp_path` and read back by
`Package.bundle`; and by `AlignmentBundle.to_file(events=True)` +
`AlignmentBundle.from_file`. Exact:

- the registry's event rows on `played`: (`chord_1`, `Chord`, the Chord
  table's location, `played`, `quarters`, `fraction`, 0/1, 16/1,
  `parse_chords`), (`chord_2`, … 16/1, 16/1), (`chord_3`, … 32/1, 8/1),
  (`projection_…`, `Projection`, no location, 16/1, no duration, the
  library's parse); the package's registry in the format's order (start,
  then ID: the Projection between `chord_2` and `chord_3`), the file beside
  a manifest by parse, timeline, start and ID (the library's parse, which
  sorts first, then the chords); the Chord content holds the chords'
  `chord`;
- the MatchClaim table's rows (timelines, anchors, sentinels);
- the manifest's Registry and MatchClaim resources list `played`;
- `timetoshare.tables.package_problems(<package.yaml>) == []`;
- the read bundle gives `get_timeline("played")` holding the same events
  (IDs, starts, durations, `chord`), the same MatchStamps.

The float fixture goes through the package too: its rows are
`floating_measures` / `float`, start 1.0, duration 2.5, the check passes.

A copy of the score (`_copy_tree`) and a deep copy of the bundle hold
copies of the virtual timeline's events, on new objects: the same IDs,
types, starts and durations (`_events`) and the same raw `chord` per ID.

### Inline events (`TestInlineEvents`)

A timeline object holds its events inline with `events=True`; a virtual
timeline's entry in `virtual_timelines` is treated exactly so. The fixture:
`score` holds the Note `s1` [0, 1); `played` holds the chords of the table
above, without parse or locator (inline rows carry neither). Each writer
family, written with `events=True` and read back by its own reader:

| writer | read by |
|---|---|
| `score.to_dict` | `Timeline.from_dict` |
| `score.to_file` | `Timeline.from_file` |
| `TimelineGroup([score, recording]).to_dict` | `TimelineGroup.from_dict` |
| `TimelineGroup([score, recording]).to_file` | `TimelineGroup.from_file` |
| `bundle.to_dict` | `AlignmentBundle.from_dict` |
| `bundle.to_file` | `AlignmentBundle.from_file` |

The inline writers' `played` entry holds `events` in the row form of a
timeline object's, exactly
`{id, name: null, temporal_type: interval, event_type: Chord, start, end,
duration, chord}` with `[n, d]` numbers (`chord_1` [0, 1], [16, 1], [16, 1],
`I`; `chord_2` [16, 1], [32, 1], [16, 1], `I`; `chord_3` [32, 1], [40, 1],
[8, 1], `V7`), and the manifest passes `timetoshare.validate`. The bundle's
file writes its events into its registry once, never inline: its entry
has no `events`. Read back, the member of `played` holds the three chords
with the same IDs, types, starts and durations (`_events`, exact
Fractions), the same raw `chord` per ID and, row for row, the same parse
as the member written (the library's parse of events made in code, parser
`timetoalign`); `s1` is back on `score`. Written again without events, the
entry holds no `events` key: they were read as events, not kept as an
unknown key. A file read keeps its form: `Timeline.from_file` and
`TimelineGroup.from_file` write the same text back with no argument.

### Event IDs across the tree and its virtual timelines (`TestEventIds`)

A package holds an event ID once, so an ID is unique among a root
timeline, its descendants and its virtual timelines, whose events are
families of their own; the refusal comes where the ID is added, so the
state cannot be built at all. With `score` holding `s1` and `played`
holding `chord_1`:

- `played.add_events` of a Chord `s1`: `Event id 's1' is already held by
  an event of timeline 'score', so it cannot join virtual timeline
  'played': event ids are unique among a root timeline, its descendants
  and its virtual timelines`; `played` keeps its one event;
- `score.add_events` of a Note `chord_1`: `… held by an event of virtual
  timeline 'played', so it cannot join timeline 'score': …`; `score` keeps
  `s1` only;
- `score.add_child` of a child holding `chord_1`: `… cannot join timeline
  'child': …`; `score` has no child;
- a manifest whose `played` entry holds an event `s1` (written by
  `score.to_dict(events=True)`, the ID changed): `Timeline.from_dict`
  refuses it with the first message.

### The length a rewritten FlowMap gives (`TestLengthFollowsItsFlowMap`)

`score`: 12 quarters, the Jump `repeat` at 8 `{repeat_count: 1}`;
`create_flow_maps_from_flow_control()` writes `default` (A A B, A [0, 8),
B [8, 12)), the virtual timeline `played` applies it (length 20), and
holds the Chords `early` [0, 4) and `late` [16, 20).

- **Growth followed.** A Jump at 12 `{repeat_count: 1}` makes `default`
  A A B A A B; after the call `played` has the length 40, which is
  `default.resolve(score).length`, and still holds `early` and `late`
  at [0, 4) and [16, 20).
- **A shrink below its events refused.** The repeat rejected by an
  editor and a JumpTarget added at 4 make the sections [0, 4) and
  [4, 12), so `default` would give 12: the call raises `virtual timeline
  'played' cannot take the length 12 quarters its map gives: its event
  'late' ends at 20 quarters` before it changes anything: Regions,
  FlowMaps, virtual timelines and the manifest written are equal before
  and after, and `played` keeps its length 20 and both events.

### What still holds

The virtual timeline holds no children, no flow control and no conversion
maps: `add_child`, `create_region`, `create_flow_map`, `add_conversion_map`
and `flow_control` raise `AttributeError` naming them; its length and name
are set on the virtual timeline, never on its object.

## TimelineGroup Integration

Group behaviour — the definition, exact linear conversion, child members,
stored rows, identity and the dictionary form — is validated in
`tests/timelines/` (see "Timeline Groups" in `tests/timelines/README.md`).
Alignment tests exercise groups only as parts of bundles.

---

## Group TimeStamp Tests (`../timelines/test_groups.py::TestTimelineGroupTimestampAt`)

### What We're Validating

`Timeline` (with children) and `TimelineGroup` (with members) answer one
`TimeStamp` class through the `TimeStampSource` protocol. A timeline reaches
its descendants by exact offset arithmetic; the members of a group share one
start and one end, so a position on member A is `p · len_B / len_A` on member
B, computed on exact ratios and written in B's declared number type. There is
no group-specific stamp class and no interpolation map inside a group.

### Key Evidence

| Test | Validates |
|------|-----------|
| `test_get_timestamp_at_basic` | The stamp's axis is the queried coordinate on the queried member |
| `test_get_timestamp_at_coordinate_conversion` | A member's coordinate is the linear image of the axis |
| `test_get_timestamp_at_bidirectional` | The conversion answers in both directions |
| `test_get_timestamp_at_unknown_timeline_raises` | `KeyError` for an unknown timeline id |
| `test_get_timestamp_at_empty_group_raises` | `KeyError` for a group without members |
| `test_interval_stamp_from_get_timestamp_at` | A `TimeIntervalStamp` composes from two stamps |
| `test_timestamp_with_three_timelines` | Every member of a three-member group is answered |
| `test_timestamp_same_timeline_returns_axis` | The queried member's own coordinate is the axis |
| `test_implements_timestamp_source_protocol` | `TimelineGroup` implements `TimeStampSource` |
| `test_get_related_timeline_ids` | `_get_related_timeline_ids()` returns the member ids |
| `test_get_available_units_returns_empty` | A group carries no C-Maps of its own |

---

## AlignmentAnchor Tests (`test_anchors.py::TestAlignmentAnchor`)

### What We're Validating

**Design:** AlignmentAnchor is a **pure coordinate pair** — a neutral record associating one coordinate on timeline A with one coordinate on timeline B. It contains no claim semantics (no `is_synchronous`, no `id`). Claim semantics live exclusively on `MatchClaim`. In memory an anchor names its two timelines; in the MatchClaim table and in a claim's dictionary it is its two coordinates alone, its timelines being the row's (`timeline_a_id`, `timeline_b_id`), stated once.

`AlignmentAnchor` is a **frozen pydantic v2 `BaseModel`** whose coordinates are
unit-bearing `Coordinate` values, **kept as given**. An anchor knows its
timelines by id only, so it cannot know the number type a timeline declares
(a `quarters` timeline may declare `float`); rewriting a coordinate onto its
unit's default would put a `fraction` where the timeline counts in `float`,
and the claim's check against the timeline (below) would then refuse what the
caller wrote correctly. The evidence is therefore that the anchor changes
nothing: `Fraction(25, 2)` seconds stays `25/2 seconds` (a `fraction`), and
`1.5` quarters written as `float` stays `1.5 quarters` (a `float`), in the
coordinate, the repr and the dictionary.

### Key Evidence

| Test | Validates |
|------|-----------|
| `test_basic_creation` | Anchor stores two timeline IDs and two required `Coordinate` scalars (no raw-float coercion or semantic flags) |
| `test_connects` / `test_connects_both` | Query methods correctly identify connected timelines |
| `test_get_coordinate_for` | Coordinate retrieval preserves the exact value and unit |
| `test_from_dict_roundtrip` | Nested coordinate dictionaries round-trip exactly (no legacy flat-float shape) |
| `test_coordinates_kept_as_given` | a `fraction` on seconds and a `float` on quarters keep their number types through construction, `repr`, `to_dict` and `from_dict` |
| `test_frozen_model` | Immutability enforced (frozen pydantic model) |

### Why Immutability Matters

```python
def test_frozen_model(self):
    with pytest.raises(ValidationError):
        basic_anchor.coordinate_a = 200.0
```

Anchors are value objects — identified entirely by their coordinates. Immutability prevents subtle bugs where coordinate modifications propagate unexpectedly through a MatchGraph. (A frozen pydantic model raises `pydantic.ValidationError` on attribute assignment.)

---

## MatchClaim Tests (`test_anchors.py::TestMatchClaim`)

### What We're Validating

**Design:** a MatchClaim is a set of nodes (`ClaimNode`: timeline, event or
sentinel, `start`, `end`), at least two; anchors are never stored, they are
derived from pairs of nodes of a synchronous claim (`anchors()`). Each node
**names an event or a sentinel**: on a synchronous claim an event or `CHUNK`
(a position on a timeline holding no event for it), on a non-synchronous
claim an event (conceptual) or `NOMATCH`. The sentinels are reserved strings
(`NOMATCH_SENTINEL`, `CHUNK_SENTINEL`), never a null (the CHUNK section
below). Two case-specific constructors:

| Constructor | Case | Synchronous | Coordinates |
|-------------|------|-------------|-------------|
| `from_events(event, timeline, event, timeline, ...)` | Nodes correspond (a dict without `id` is CHUNK) | Yes (default); `is_synchronous=False` gives a conceptual claim | From the event dicts, on each node's timeline's axis |
| `nomatch(event, timeline, *others)` | An event has no counterpart | No | None at all |

What a MatchGraph infers through groups is no MatchClaim (`MatchGraph`
section, `InferredEdge`). The properties `id_minted`, `is_explicit`,
`source_claim_id` and `source_coordinate` are gone, and a claim refuses any
property it does not have (`extra="forbid"`): passing one of the four is a
`ValidationError` (`Extra inputs are not permitted`), so a caller still
writing `is_explicit=False` is told, never silently given a stated claim.

**Every node names an event or the sentinel its kind admits.** A node's
event ID is a required string (a node without one is a pydantic `missing`
error). The validators refuse `NOMATCH` on a synchronous claim, `NOMATCH` on
every node, and a name on a NOMATCH node (a CHUNK node may carry one, naming
the stated position), and a synchronous node without a start, so no path —
direct construction, `from_dict`, a factory — makes a claim of no kind.
`nomatch` refuses an event dict without `id`. The messages are asserted
exactly, because they tell the caller what to do. CHUNK with a start may
stand on a claim that is not synchronous (`test_claim_nodes.py` item 8).

**Coordinates are on the timelines' axes.** `check_on_timelines(timelines)`
is the one check: every coordinate of the claim (each node's `start` and
`end`) must be in its node's timeline's unit **and** declared number type,
else `ValueError` with the message naming the coordinate (`nodes[1].start`),
its unit and number type, and the timeline's. It takes timelines, or a
mapping from a timeline id to a timeline or its `(unit, number_type)` pair,
refuses a node holding a coordinate on a timeline whose axis is not given,
and returns the claim. What proves it is a refusal for each half of the rule
— a coordinate in `seconds` on a `samples` timeline (unit), and a `fraction`
on a `quarters` timeline declared `float` (number type) — beside acceptance
of the same claim against the right axes, and of a `(unit, number_type)`
pair.

`from_events` and `nomatch` receive the timelines and run that check on the
claim they make. A raw number from an event is a position on the timeline:
it takes the timeline's unit and is written in its declared number type
(`8` on `quarters` is `Fraction(8, 1)`, `45.5` on `seconds` a float, `96` on
`ticks` an int; a storage cell `{value 2.5, numerator 5, denominator 2}` on
a `float` seconds timeline is `2.5`). A `Coordinate` in another unit is
converted through the timeline's C-Map: LayerIt's first onset,
`3.16952381` seconds on a 44,100 Hz samples timeline, becomes exactly
`139776` samples (the integer the axis declares, not `139776.000021`); an
`IdCoordinate` naming another timeline is refused, and so is a unit no C-Map
converts. A `Coordinate` already in the timeline's unit is **not** rewritten:
a `float` quarters coordinate on a `fraction` timeline is refused by the
check, which is what keeps one position from appearing as two coordinates.

**Certainty and provenance.** `certainty` is the claim's own property,
`1.0` by default, refused outside `[0, 1]` (`Certainty must be in [0, 1],
got -0.1`), the boundaries `0.0` and `1.0` accepted, and `None` accepted as
a certainty not stated (TimeToShare's table allows a null cell). `provenance` holds a
`Provenance` (tests of the entry itself: `tests/core/README.md`,
`test_provenance.py`); `to_dict` writes it as `Provenance.to_dict()` (absent
keys left out) and `from_dict` reads it back equal, asserted on a whole
literal dictionary of one claim. That dictionary's keys are the MatchClaim
table's columns in its order (`id`, `is_synchronous`, `nodes`, `certainty`,
`provenance`), each node a dictionary of `timeline_id`, `event_id`,
`event_name`, `start`, `end`, `parse_id` (coordinates as coordinate dicts):
`from_dict` gives the claim back equal, its anchor the pair of its nodes'
starts.

**The matchstamp query uses the claim's own coordinate.**
`get_matchstamp()` asks the bundle at a node's coordinate: the stamp of a
`score` (8 quarters) ↔ `perf` (20.0 seconds) claim reads `score` 8 quarters
and `perf` 20.0 seconds, from the bundle's graph and reduced alike.

### Key Evidence

| Test | Validates |
|------|-----------|
| `test_instant_creation` | nodes without ends → `is_interval == False`; its one anchor is the pair of starts |
| `test_interval_creation` | nodes with ends → `is_interval == True`; the anchors of the starts and the ends; both ends read back per timeline |
| `test_auto_generated_and_explicit_id` | a claim made without an id holds one from construction, `claim_` + 13 base-36 characters, and an equal claim built after it holds another (the minting itself: Claim Ids); a given id is kept |
| `test_removed_properties_are_refused` | `id_minted`, `is_explicit`, `source_claim_id`, `source_coordinate` are no fields and each is refused as an extra input |
| `test_synchronous_requires_a_start` | a synchronous claim whose nodes hold no start is refused |
| `test_claim_names_its_events` | `NOMATCH` on a synchronous claim, `NOMATCH` on every node, a name on a NOMATCH node and a node without an event ID are refused with the exact messages |
| `test_from_events_places_numbers_on_the_axes` | raw numbers on `quarters` / `seconds` / `ticks` timelines, and a storage cell on `seconds`, take the timeline's unit and number type |
| `test_from_events_converts_another_unit` | `3.16952381` seconds → `139776` samples through the C-Map; an `IdCoordinate` of another timeline and an unconvertible unit are refused |
| `test_from_events_refuses_another_number_type` | a `float` quarters coordinate on a `fraction` timeline is refused with the check's exact message |
| `test_check_on_timelines` | the unit half and the number-type half each refused; the same claim accepted against `(unit, number_type)` pairs that state its coordinates; a node whose timeline's axis is not given refused |
| `test_a_claim_without_anchors_holds_no_coordinate` | a NOMATCH claim passes the check whatever axes are given, none included: it holds no coordinate |
| `test_nomatch_factory` | `nomatch()` has no anchors, `is_synchronous=False`, its second node's event the string `NOMATCH_SENTINEL`, no coordinate on any node (the event's `start` is the event's); the other timeline may be given by id |
| `test_certainty_validation` / `test_certainty_boundaries` | the range rule, its two boundaries and `None` |
| `test_to_dict_literal_with_provenance` | one claim with a given id, a certainty and a provenance holding a belief, as a whole literal, keys in the table's column order, two node dictionaries; `from_dict` gives it back equal, its anchor on the nodes' timelines |
| `test_matchstamp_query_reads_the_claim_s_timeline` | the claim's stamp, as above |

### NOMATCH Claims & Repr

A NOMATCH claim holds no coordinate: the position of its event is the
event's, read from its timeline, and stating it again in the claim would be
a second copy that could disagree (minimal schema). `nomatch()` reads only
the event's `id` and `name`; a `start` in the event dict is not kept.
`to_dict()`/`from_dict()` round-trip the claim.

The `__repr__` of a NOMATCH claim names the timelines and tags the claim
with the flag word `NOMATCH` (not the internal field name
"non-synchronous"); its `str` names each node's timeline and event, the
sentinel by its name (`NOMATCH`, never the reserved string), no coordinate.

| Test | Validates |
|------|-----------|
| `test_repr_non_synchronous` | NOMATCH claim repr carries the `NOMATCH` flag and never the literal "non-synchronous" |
| `test_repr_nomatch_names_the_timelines` | Exact strings: repr `MatchClaim(score:clt_1 <-> perf:Chopin_Ashkenazy [NOMATCH])` for an event stating `start` 188.8; `str` the header `MatchClaim (NOMATCH)`, node 1 and its event, node 2, `Event 2:     NOMATCH` |
| `test_nomatch_roundtrip` | `from_dict(to_dict())` equals the original |
| `test_repr_synchronous_instant_with_units` | a synchronous instant repr carries no badge |
| `test_str_shows_certainty_provenance_and_beliefs` | the whole multi-line `str` of a claim with certainty `0.9`, paradata and a belief |

These assertions are exact strings (ZERO TOLERANCE).

---

## Claim Kinds (`test_claim_type.py`)

### What We're Validating

`MatchClaim.claim_type` is derived from two structural facts and never
stored: whether the claim is synchronous, and whether any of its nodes
names the NOMATCH sentinel. Three kinds: `event_match` (synchronous, each
node an event or CHUNK: a claim of CHUNK nodes only is an `event_match`
too), `nomatch` (non-synchronous, `NOMATCH` on at least one node, an event
on at least one other) and `conceptual` (non-synchronous, every node an
event). The kinds for a node, or every node, without an event
(`projection`, `anchor`) and the kind of a correspondence a
MatchGraph infers (`implicit`, now the graph's own `InferredEdge`, never a
MatchClaim) are not members of `ClaimType`: `ClaimType("projection")`,
`ClaimType("anchor")` and `ClaimType("implicit")` raise, the member list is
exactly the three, and `is_anonymous` is gone. The evidence for each kind is
the path that makes it (`from_events`, `from_events(...,
is_synchronous=False)`, `nomatch`, a `MatchClaimField` row), and the
display: `repr` badges every kind but a plain `event_match` (a NOMATCH claim
reads `MatchClaim(score:1 <-> recording:1 [NOMATCH])`, no coordinate: it
holds none), and a conceptual
claim never reads NOMATCH. A conceptual claim made from event dicts keeps
the coordinates they give, so its `str` shows them; it states no
synchrony all the same and gives no anchor.

---

## The Sentinels NOMATCH and CHUNK (`test_chunk.py`)

### What We're Validating

A side of a MatchClaim without an event names a **sentinel**, a reserved
string, never a null: `NOMATCH` (`"NOMATCH_SENTINEL"`) on a claim that is
not synchronous, where the event on the other side has no counterpart, and
`CHUNK` (`"CHUNK_SENTINEL"`) on a synchronous claim, where the timeline
holds no event for the position the anchor states on that side. A CHUNK
side is not an event and not a Projection: its coordinate is the anchor's.
What would prove CHUNK works and is not a renamed Projection:

- **The same anchors as events give.** A CHUNK–CHUNK claim and an
  event–CHUNK claim, at the positions of a claim between two events, hold
  the same anchors, give the same potential MatchStamps and the same
  `get_matchstamp()` results, through each path that makes them
  (`from_events`, `AlignmentBundle.create_match_claims`,
  `MatchClaimField.from_columns`). The comparison is against a claim between
  two held events at the same positions, built beside it, never against a
  restatement of the anchors.
- **No event stands for a CHUNK side.** `create_match_claims` with two
  bare positions adds no Projection to either timeline (each timeline's
  event count is unchanged), while a position beside a held event still adds
  one Projection of that event, and a position beside `NOMATCH` one
  Projection of no event (both unchanged). A pair of positions on a
  conceptual call (`synchronous=False`) still gives a Projection on each
  side: no anchor could hold their coordinates. A CHUNK position past an
  unlocked timeline's end grows the timeline to it, as a Projection there
  would (`audio`, length 60, reaches `75.0` seconds), and adds no event.
- **`chunk_sides`** names the CHUNK sides' timelines in the claim's order:
  `("score", "audio")` for CHUNK–CHUNK, `("audio",)` for event–CHUNK, `()`
  for a claim between two events, a NOMATCH and a conceptual claim.
- **The table holds the sentinels as strings.** A field holding a
  CHUNK–CHUNK row, an event–CHUNK row, an event–event row, a NOMATCH row and
  a conceptual row round-trips equal through `to_parquet`/`from_parquet`,
  through `to_dict`/`from_dict`, and through a bundle's package written and
  read back (`to_file`/`from_file`); the event ID columns hold no null, and
  the CHUNK cells read `CHUNK_SENTINEL`, the NOMATCH cell `NOMATCH_SENTINEL`,
  the NOMATCH side's name null.
- **A CHUNK side may carry a name, a NOMATCH side never.** A name on a
  CHUNK side names the stated position (it is no element, so it names
  nothing else). It is kept on every path that makes or carries a claim:
  `from_events` (a dict without `id` stating `name`), `create_match_claims`
  (each of two bare positions stating a name gives it as that side's
  `event_X_name`, and a second call stating another name at the same
  positions keeps its own: the rule that a Projection keeps the name it was
  first claimed under does not reach a CHUNK side), the field's
  `to_parquet`/`from_parquet` and `to_dict`/`from_dict` round trips, and a
  package written and read back. A name on a NOMATCH side is refused by the
  `MatchClaim` validator and by the table reader, each with its message
  asserted whole.
- **The reader refuses what no MatchClaim can be**, row and reason named
  exactly: a null event ID, `NOMATCH` on a synchronous row, `NOMATCH` on
  every node, a name on a NOMATCH node (a name on a CHUNK node is read).
  `from_columns` refuses a null event ID input. `CHUNK` with a start may
  stand on a claim that is not synchronous (`test_claim_nodes.py` item 8).
- **The queries read the strings**: `filter(nomatch_only=True)` keeps the
  NOMATCH row alone (never a CHUNK row), `filter(synchronous_only=True)` the
  three synchronous rows, CHUNK rows included.
- **The sentinels are no element IDs**: `validate_id`, an event added to a
  timeline and a Projection under either string are refused.
- **A sentinel names no event a side or a Projection stands for.** A
  reserved string given as an event dict's `id` is refused alike on every
  path that takes event dicts, with one message saying what a sentinel side
  is instead (a CHUNK side a dict without `id`, a NOMATCH side the constant
  `NOMATCH`): `MatchClaim.from_events` (either side, synchronous or not),
  `MatchClaim.nomatch`, and `create_match_claims`, which refuses the bare
  `CHUNK` string with the same message (a CHUNK side is never named, it is
  stated by its position). A Projection whose `projection_of` names either
  string as its event is refused: built as a `Projection`, added to a
  timeline as a row (`add_events`, `add_projections`), and read from a
  registry whose `projection_of.event_id` cell holds it (TimeToShare's
  fixture package copied, the cell of `projection_10` changed: reading the
  manifest raises the registry check's own message, code
  `invalid_projection_of`, row 0 of the event rows (`projection_10` is the
  first), column `projection_of.event_id`), nothing read.
- **Text renderings name the sentinel**: `repr` marks a CHUNK side
  `[CHUNK]` after its coordinate, `str` and the HTML card show `CHUNK` /
  `NOMATCH` as the event, never the reserved string.
- **Refusals before anything is added**: `create_match_claims` refuses the
  bare `CHUNK` string as a side and either reserved string as a dict's
  `id` (the one message above), an end on one side only of a CHUNK–CHUNK pair (the anchors could
  hold one end only: an interval needs both), a CHUNK position no number
  cell stores (`nan`, the number cell's own message) and `NOMATCH` on both
  sides, each as the second pair of a call whose first pair projects onto
  `audio`: the message is asserted whole, and both timelines hold their two
  events and the bundle no claim afterwards. `None` is no side any more
  (`TypeError`, naming `NOMATCH_SENTINEL`).

All values are exact: coordinates compared as `Coordinate` objects, counts
as integers, messages as whole strings.

---

## MatchClaimField Tests (`test_match_claim_field.py`)

### What We're Validating

`MatchClaimField` is the **MatchClaim table**: a genuine
`SemanticField[MatchClaim]`, the Field paired with the `MatchClaim` scalar.
It holds a very large set of claims as columns derived from the scalar instead
of one frozen `MatchClaim` object per claim. Dense audio-to-audio alignments
push this into the millions of claims, so the store must build vectorized
(never one Python object per row) and materialise individual `MatchClaim`
instances only on demand.

The field's struct schema is **derived from the scalar** by
`derive_arrow_struct(MatchClaim)` and cached on the class as
`MatchClaimField.pa_schema`, like every other paired `SemanticField`.

A provenance shared by every row is a single `Provenance | None` held **once
at field level** in memory and **injected on read**: the `provenance` column
of the rows held is left null, and `__getitem__` gives each materialised
claim the field's provenance; the table written (`.table`, the file) holds
it in every row's cell, and a field read from it holds it per row, no
provenance at field level, equal to the field written. Each coordinate is stored as the library's one coordinate cell
(`core/time.py`, `COORDINATE_CELL_TYPE`, which is TimeToShare's
`COORDINATE_TYPE`) `{value, numerator, denominator, unit, number_type}`,
both representations of the number filled on every cell: a float's ratio is its exact
dyadic (`0.1` seconds holds `3602879701896397/36028797018963968`, `21.0`
holds `21/1`), never a guessed ratio. The number type decides which side is
read, so a coordinate comes back in the number type it was written in, never
the unit's default — a `quarters` timeline declaring `float` keeps its
floats.

**The table is TimeToShare's table type.** The columns, their types and
their order are TimeToShare's `MATCH_CLAIM_SCHEMA` (`id`, `is_synchronous`,
`nodes`, `certainty`, `provenance`; no `id_minted`, `is_explicit`, `source_claim_id`,
`source_coordinate`), asserted equal schema to schema; `from_table` reads the
columns by name, so a table holding them in another order is read the same.
Every row states its own provenance in its `provenance` cell, as the
format's table does: no schema metadata states one for all rows. The
conformance test (below) reads TimeToShare's own fixture table and writes it
back unchanged.

### Every kind of MatchClaim is a row

The table holds every kind of claim as a row of the same columns: `id`,
`is_synchronous`, `nodes`, `certainty`, `provenance`. **A row's `nodes`
cell is the list of its nodes**, each `{timeline_id, event_id, event_name,
start, end, parse_id}`, its coordinates on its own timeline: a synchronous
claim's nodes all hold a start (an interval claim's all an end), a NOMATCH
claim's hold none, a conceptual claim's hold what its event dicts gave.
`metadata` became `provenance`, and `certainty` is the claim's own column.
No anchor is stored: reading rebuilds the claim from its nodes, and its
anchors are the pairs of its nodes (`anchors()`), so the anchors of a row
read back equal the original claim's, on its nodes' timelines.

Readers refuse a row no `MatchClaim` could be, vectorized, naming the first
offending row and, where one node is at fault, the node (`MatchClaim table
row {i} node {j} ...`): a node naming no event (a node without an event
holds its sentinel: `MatchClaim table row 2 node 1 names no event_id (a
node without an event holds NOMATCH_SENTINEL or CHUNK_SENTINEL).`),
`NOMATCH` on a node of a synchronous row, a node of a synchronous row
without a start (`MatchClaim table row 2 is synchronous and node 1 holds
no start.`), an end on some nodes of a synchronous row only, `NOMATCH` on
every node (`MatchClaim table row 0 names NOMATCH_SENTINEL on every node;
...`), a certainty outside `[0, 1]` (a null certainty is read, as
TimeToShare allows it), and a coordinate no cell holds. A non-finite number
becomes a null cell, which TimeToShare refuses (`invalid_coordinate`), so
the library refuses it in every reader, `from_claims` included: a claim
whose node 0 starts at `Coordinate(nan, seconds)` (`MatchClaim table row 0
nodes[0].start: the coordinate is null.`), or whose node 1 ends at
`Coordinate(nan, seconds)` (`... row 1 nodes[1].end: ...`), is refused by
`from_claims` and by `from_columns` (a NaN coordinate column), so no
MatchClaim table TimeToShare refuses is ever written. A cell read as null by
`from_dict`, `from_table`, `from_package_table` or `from_parquet` is a node
without that coordinate, which a synchronous row refuses (`MatchClaim table
row 0 is synchronous and node 0 holds no start.`); a NOMATCH row (no
coordinate) is no problem. Across rows, the coordinates of one timeline are
on one axis: a table holding `audio` in `seconds (float)` in one row and in
`samples (int)` in another is refused, naming the timeline and both axes,
though no timelines are given; swapping the timelines of a row's two nodes
puts each coordinate on the other's axis and is refused the same way. These
are the rules TimeToShare's table check applies, so a table the library
reads is one TimeToShare accepts. The table states no rule on a node set
that the claim does not: CHUNK with a start may stand on a claim that is
not synchronous, and two nodes on one timeline give an anchor between them
(`test_claim_nodes.py` items 8 and 9).

What proves the kinds are first-class is the round trip of a field holding
all of them (an event match, an interval claim, a NOMATCH claim, a
conceptual claim) claim by claim, through the dictionary and through
Parquet, and the queries that read them: `filter(synchronous_only=True)`
keeps the synchronous rows, `filter(nomatch_only=True)` the NOMATCH row
alone, `at(...)` never returns the NOMATCH row (it holds no coordinate) and
`connects_groups` counts no row that is not synchronous, the conceptual row
holding coordinates included.

### `from_claims` keeps every claim whole

`from_claims` writes each claim's every property into the row, so
`from_claims(claims).to_claims() == claims` — equality over every field, the
claim `id` included. Provenance follows one rule: one provenance shared by
every claim becomes the field's and the rows carry none; claims whose
provenance differs (`None` included) leave the field's `None` and each row
carries its own; an explicit `provenance=` replaces every claim's own.

**Equality ignores the bundle back-reference.** A claim added to a bundle
records it (`claim.bundle`); a materialised row has none. Equality is a
statement about the claim, so the back-reference takes no part, asserted on
a claim and its copy held by a bundle.

**Table equality is row equality.** Two MatchClaim tables are equal when
they hold equal rows in the same order, every column compared, provenance
included; a provenance the field holds once counts as every row's. A bundle
compares its table this way, so this equality decides bundle equality too.
Evidence: a field equals its dictionary round trip; the gold vector (shared
provenance) equals the same rows each carrying it; one row without it, one
belief added to one claim, another set of rows each make the tables
unequal; two empty tables are equal.

### Materialising every row at once (`TestToClaimsAsRowByRow`)

`to_claims` reads the table's rows in one pass (member by member, not
through PyArrow's struct conversion) and builds each claim from its own
fresh row, where it used to index the field row by row, copy each row and
look the coordinate cells' paths up again for every claim; a bundle's
`get_match_claims` of 61,772 MatchClaims spent most of its time there. The
shortcut is right only if it gives what reading the rows one by one gives,
so the proof compares the two paths, not the claims with a literal: on the
gold vector (one provenance held by the field), on the five claims of every
kind with no provenance and with one of their own each (one of them none,
one holding a belief), `to_claims()` equals `[field[i] for i in ...]` and
equals `MatchClaim.from_row` of each row of `to_pylist()` (the copy the row
reader made), given the field's provenance where it holds one; the claims
come in the same order, with the same IDs, the same provenance and the same
interval or instant form, and every node coordinate keeps its Python type
and unit, per node its start then its end (`Fraction` quarters and `float`
seconds for the interval claim, `int` ticks and samples, `float` quarters on
the timeline declaring `float`, `Fraction` quarters and `float` seconds for
the conceptual claim, none for the NOMATCH claim), compared
separately because `Fraction(3, 2) == 1.5` would let a number type change
pass an equality. `MatchClaim.from_row` still leaves the row it is given
unchanged: it copies a row a caller hands it, while the bulk path builds
from rows made for it.

### `from_columns`: event matches on their timelines

The vectorized constructor of two-node claims takes the two timeline-id
columns, the two **event-id** columns and the two coordinate columns,
optional end columns, and `timelines=` (timelines, or a mapping from an id
to a timeline or its `(unit, number_type)` pair); each row becomes a claim
whose node 0 is on the first timeline column, node 1 on the second. A
coordinate is a number on its node's timeline, written in that timeline's
unit and declared number type, and the field is checked against the
timelines before it is returned. A node is an event ID or `CHUNK` (a
position on a timeline holding no event for it: the CHUNK section); a null
event ID is refused (`Row 1 names nothing on node 1: ...`), and so is a row
naming a timeline not given, and `NOMATCH` (a row of `from_columns` is
synchronous). The
gold vector below exercises the per-row axes (a `fraction` quarters timeline
beside two `float` ones) and the end columns make one row an interval claim.

**Only a row without an end on either node is an instant claim.** An end
given on one node alone, or one that is no number a cell holds (a NaN),
must not turn an interval claim into an instant claim that is then written
without complaint. Evidence (`TestNullCoordinateRefused`), on `score`
(quarters) ↔ `audio` (seconds), row 0 an interval claim with both ends and
row 1 the case: an end on node 0 only (`[2/3, 1]`, `[0.75, None]`) and an
end on node 1 only (`[2/3, None]`, `[0.75, 2.0]`) are each refused with
`MatchClaim table row 1 is synchronous and holds an end on some of its
nodes only; every node has an end, or none (an interval or an instant as a
whole).`, a NaN end on node 1 (`[2/3, 1]`, `[0.75, nan]`) with `MatchClaim
table row 1 nodes[1].end: the coordinate is null.`, and NaN on both nodes
(`[2/3, nan]`, `[0.75, nan]`) with `... row 1 nodes[0].end: ...`, the first
node read; a null end on both nodes stays the instant claim of
`test_from_columns_end_columns`.

**A null row is no MatchClaim, and the field refuses it at construction.**
Every reader already refuses one (`from_table` because the row holds no
nodes, `from_dict` because the row is no mapping), and TimeToShare's
MatchClaim table requires the nodes, so a field holding a null row
could only be built by wrapping a struct array directly; it then reported a
length its rows could not be read for. Evidence (`TestNullRowRefused`): the
two-row field `score` ↔ `audio` with row 1 masked null, wrapped by the bare
constructor as a plain and as a chunked struct array, is refused with
`MatchClaimField row 1 is null: a MatchClaim table holds no null rows.`; the
same field unmasked is accepted (two claims); and the two readers keep their
own messages for the same row (`MatchClaim table row 1 holds no nodes.`
and `In a MatchClaimField dictionary, row 1 must be a mapping holding the
keys [...], not None.`).

### One spelling of a value in memory (`TestOneSpelling`)

Any fraction is valid, `2/4` included, and compares by value. Three places
compare a table's cells member by member: field equality, the succession
check of a file written over (its leaf columns) and the Projection keys. They
compare values because memory holds one spelling of each value: every entry
of whole cells reduces their ratio (`in_lowest_terms`). What would show it
broken: a field built from `2/4` unequal to the one built from `1/2`, a
field refused when written over its own file or over the `1/2` file, a file
read back unequal to the field written. Evidence, on `score` (quarters,
fraction) ↔ `audio` (seconds, float), one claim `n1` ↔ `o1` at `1/2` ↔
`1.0`:

- `from_columns` with `coordinate_a` a number-struct column holding
  `{0.5, 2, 4}` equals the field built from `Fraction(1, 2)`, and node 0's
  start cell holds `{0.5, 1, 2, "quarters", "fraction"}`;
- `from_table` of that field's table with that cell rewritten to `(2, 4)`
  equals it;
- through a file (the fields, both built with `seed=1` so their one claim
  holds one id, held by a bundle, which keeps it): the
  `2/4` field written, written again over its own file, then the `1/2`
  field written over it, all accepted; and the other way round, the `1/2`
  field written first and the `2/4` field over it; `from_parquet` of the
  file equals both fields.

### The belief filter

`filter(believer=..., beliefs=...)` is the belief filter of the unified
filter API, decided by `belief_mask` (one predicate, tested for itself in
`tests/core/test_provenance.py`). On the table it is applied to the rows'
provenance, or, when the field holds one shared provenance, to that one for
every row. The field of three claims — no provenance, `jo` believes `false`,
`jo` believes `true` — gives: no believer, all three; `jo` with the default
states (all but `false`), rows 0 and 2; `jo` with `["true"]`, row 2; `jo`
with `["undecided"]`, row 0; `jo` with `["false"]`, row 1; `ana`, all three;
`ana` with `["true"]`, none. A shared provenance in which `jo` believes
`false` keeps no row for `jo` and every row for `ana`. A word that is no
state is refused, a believer given or not.

### Coordinates on the timelines, vectorized

`MatchClaimField.check_on_timelines(timelines)` is the vectorized form of the
scalar check: every coordinate cell is compared with the unit and number type
of the timeline its node is on, and the first offending cell is refused
with the scalar check's message, prefixed by its row and node path.
Evidence: a field of a claim whose node 1 is in `seconds` on the `samples`
timeline refused (`Row 1 nodes[1].start is in seconds (float), but timeline
'pcm' counts in samples (int): ...`), the same field accepted against `(unit,
number_type)` pairs that state seconds, a row on a timeline not given
refused; `from_parquet(..., timelines=...)` runs the same check.

### Dictionary round trip

`to_dict()` is the table in the one JSON form of the project, not a second
layout: `{"provenance": <Provenance.to_dict() or None>, "rows": [...]}` with
one mapping per claim whose keys are the table's columns, in their order.
Every cell is the table's cell as stored (a nested property a nested mapping,
the beliefs a list of mappings, the nodes a list of node mappings) except
the coordinate cells (each node's `start` and `end`), which are coordinate
dicts `{unit, number_type, value}`, a Fraction value as `[numerator,
denominator]` — the form `MatchClaim.to_dict()` writes. What proves the form:

- **The literal dictionary** of a two-claim field (`score` quarters `1/3` ↔
  `audio` seconds `0.5`; `midi` ticks `96` ↔ `pcm` samples `44100`), asserted
  whole: nothing in it holds `numerator`/`denominator`, each node names its
  timeline and event, and each row holds the id the field minted for it at its
  construction (read from the field's `id` column: the literal is not about
  minting).
- **The same values as the claim**: the nodes of each row equal the nodes
  of `field[i].to_dict()`, the NOMATCH row's nodes holding no coordinate,
  and the cells that are not coordinates equal `field.table.to_pylist()`'s.
- **Round trip**: `from_dict(to_dict())` gives claims equal to the originals
  and a table equal to the original's, schema metadata included; the
  dictionary through `timetoshare.dumps(..., "yaml")` / `loads` is equal and
  reads back to the original claims.
- **An edit is read**: changing node 0's exact start `value` from `[1, 3]`
  to `[2, 3]` reads `2/3` quarters, node 1's float start `0.5` to `0.75`
  reads `0.75` seconds.

`from_dict` refuses a mapping whose keys are not exactly those it must hold,
at every depth: the mapping itself (`provenance`, `rows`), a row (the table's
columns), each node of its list, a provenance, each belief of its list, and
a coordinate dict — a missing and an unknown key each named with the path of
the mapping (`row 0 nodes.1.start`, `row 0 provenance.beliefs.0`), since Arrow would otherwise fill a missing key
with null or drop an unknown one silently.

### Arrow table and Parquet file (`TestTableRoundTrip`, `TestParquetFile`)

**Layout rule.** A Field's table, as written to Parquet, has one column per
top-level property of its scalar, each column nested as the property is. The
test derives the expected names and types from the derived struct and checks
one literal name list besides, so an accidental change to `MatchClaim`'s
fields shows up as a failing test.

`MatchClaimField.from_table(table)` is the inverse of `.table`. A provenance
the field holds once for every claim (`from_claims` of five claims of one
provenance) is written into each row's `provenance` cell by `.table`, whose
schema carries no metadata: the five cells hold that provenance, and the
table read back gives the same claims and a field equal to the first. A
field of mixed provenance writes each row's own, a null cell where a claim
states none. **No reader reads a provenance from the schema metadata**: a
table carrying the key `timetoshare:provenance` (the form the format no
longer has) is read from its rows alone, the key ignored, the field's
provenance `None` and every row's as its cell states it, null ones null;
the reader says so in one `UserWarning`, `The MatchClaim table states a
provenance for all its rows in its schema metadata
('timetoshare:provenance'), as an earlier format did; it is not read:
each row's provenance is its own 'provenance' cell.` A table without the
key reads without a warning.

**Further columns are kept, never read.** The MatchClaim table of the
format may hold further columns, which a reader keeps and never checks. A
table lacking a property's column is refused naming what it lacks (the
gold field's table without `id`: `A MatchClaim table holds one column per
MatchClaim property, [...]; this table lacks ['id'].`; a table of one
struct column `match_claim` lacks all five). The gold field's table with
a further column `extra` (`[1, 2, 3]`) is read: its `table` is the input
with `extra` last, its `package_table` likewise; `filter(timeline_id="C")`
keeps `extra` for its two rows (`[2, 3]`); the field read is not equal to
the gold field (a further column takes part in equality). The carrying
through a belief, a bundle's table and a write over the file is pinned in
`test_bundle_package.py` ("A further column is kept").

**The file holds statements.** Every row is a stated MatchClaim (the table
has no column that could mark one derived: what a `MatchGraph` infers is
its own, never a row). A failed write leaves no temporary file beside it.

`to_parquet(path)` / `from_parquet(path)` write and read the canonical
`match_claims.parquet` (a directory takes that file name). The file holds
the package form (`package_table`; `from_package_table` reads it): every
node's coordinate cell writes its number once, in the member its
`number_type` names, the others null (`test_coordinate_cell.py`'s
"package form"); memory keeps both sides. So the file's schema equals
`package_table`'s, not `pa_schema`, and the cells written for the field
below, as `(numerator, denominator, value)` of each node's start (and
end), are exactly: `c1` `(7, 3, null)` to `(10, 3, null)` and `(null,
null, 1.25)` to `(null, null, 2.5)`, `midi 96` `(96, null, null)` and
`(44100, null, null)`, `c3` `(null, null, 1.5)` on the float-declared
quarters and `(null, null, 0.75)`, the conceptual `c5` `(4, 1, null)` and
`(null, null, 2.0)`; the NOMATCH row's cells are null. A file whose int
cell keeps the denominator `1` (the `midi 96` row's node 1 start rewritten
to `(44100, 1, null)`) is refused on reading, with the message naming the
row and node (`MatchClaim table row 1 nodes[1].start`) and what the cell
holds. A round trip
proves losslessness only when compared **claim by claim against the original
claims** — a table-to-table comparison would pass a column both sides drop
alike — so the field holds one claim per stored representation: exact
`Fraction` coordinates on `quarters` (`7/3`, `10/3`), `int` coordinates on
`ticks` / `samples` (`96`, `44100`), `float` on `seconds` (`1.25`, `2.5`), a
`float` on a `quarters` timeline declaring `float` (`1.5`), an interval claim,
a NOMATCH claim, a conceptual claim, row provenance with beliefs and a
shared provenance.

**The succession rule.** Writing over an existing file is allowed only when
the new table succeeds it: every id of the old table is in the new one with
every value equal but its provenance. Evidence, each through an actual file:
the same table with a belief added to one claim's provenance, and with one
new claim, are written; a table lacking a claim of the old one is refused
naming the claim (`... lacks the MatchClaim 'c3' of the existing one: a
MatchClaim is never removed ...`), and a table changing a claim's certainty,
or a node's coordinate, is refused naming the claim and the leaf column
(`'certainty'`, `'nodes.start.value'`); after a refusal the
file holds what it held.

### Canonical gold vector

```python
field = MatchClaimField.from_columns(
    timeline_a_ids=["A", "A", "B"],
    timeline_b_ids=["B", "C", "C"],
    event_a_ids=["a0", "a0", "b1"],
    event_b_ids=["b0", "c0", "c1"],
    coordinate_a=[0, 0, 1],
    coordinate_b=[10.0, 20.0, 21.0],
    timelines={
        "A": ("quarters", "fraction"),
        "B": ("seconds", "float"),
        "C": ("seconds", "float"),
    },
    provenance=Provenance(service="https://example.org/aligner", method="inferred"),
)
```

Row 2's `B` coordinate is a float (`1.0` seconds) on node 0 while row 0's
`B` coordinate is on node 1: the axes are read from each node's timeline.

### Key Evidence (exact, zero-tolerance)

| Test | Validates |
|------|-----------|
| `test_from_columns_length` | `len(f) == 3` |
| `test_is_semantic_field` | `issubclass(MatchClaimField, SemanticField)` |
| `test_pa_schema_is_derived` | `pa_schema == derive_arrow_struct(MatchClaim)`; a node is `{timeline_id, event_id, event_name, start, end, parse_id}`, its coordinate cells `COORDINATE_CELL_TYPE`, `{value, numerator, denominator, unit, number_type}` |
| `test_table_one_column_per_property` | the column names and types are the derived struct's fields, in order (and the literal name list `id`, `is_synchronous`, `nodes`, `certainty`, `provenance`) |
| `test_float_cells_carry_their_exact_ratio` | the gold vector's float cells hold `10/1`, `20/1`, `21/1`, and `0.1` seconds its exact dyadic |
| `test_timeline_ids` | `f.timeline_ids == {"A", "B", "C"}` |
| `test_from_columns_writes_each_row_on_its_axis` | row 0 node 0 (`A`) is `Fraction(0)` quarters, row 2 node 0 (`B`) `1.0` seconds, the events named, `certainty` 1.0 |
| `test_from_columns_end_columns` | an end on both nodes makes the row an interval claim, a null end an instant |
| `test_from_columns_refusals` | unequal lengths, a null event id, a timeline not given, one end column alone |
| `test_refuses_a_certainty_outside_the_unit_interval` | a certainty of `1.5` refused, with its exact message |
| `test_refuses_a_node_no_claim_could_hold` | a node naming no event and `NOMATCH` on a node of a synchronous row, each with its exact message |
| `test_refuses_synchronous_node_without_start` | a synchronous row whose node 1 holds no start |
| `test_refuses_nomatch_row_naming_no_event` | a NOMATCH row whose event node is made `NOMATCH` too is refused: `NOMATCH` on every node |
| `TestNullCoordinateRefused` | a non-finite coordinate refused by `from_claims` and `from_columns`, a null cell by every other reader; an end on one node only or a NaN end refused by `from_columns`, as specified above |
| `TestNullRowRefused` | a null row refused by the constructor (plain and chunked), by `from_table` and by `from_dict`, each with its exact message, as specified above |
| `TestOneSpelling` | an unreduced fraction is held reduced, so fields compare and succeed by value, as specified above |
| `test_getitem_first_row` | `f[0]` is a `MatchClaim` on `A` and `B`, synchronous instant, events `a0`/`b0`, provenance identity `is` the field's |
| `test_getitem_injects_provenance` | the `provenance` column held is null, a materialised claim carries the field's, and `.table` writes it into every row's cell |
| `test_getitem_out_of_range` | `f[3]` / `f[-4]` raise `IndexError` |
| `TestFilters`, `TestAt`, `TestConnectsGroups` | the vectorized primitives, below |
| `TestEveryKind` | the field of every kind, as specified under "Every kind of MatchClaim is a row" |
| `TestBeliefFilter` | the belief filter, as specified above |
| `TestCheckOnTimelines` | the vectorized check, as specified above |
| `TestDictRoundTrip` | the dictionary form, as specified above |
| `TestTableRoundTrip`, `TestParquetFile` | the table, the file and the succession rule |
| `TestEquality` | a claim equals its copy held by a bundle; the `from_claims` round trip holds; table equality as specified above |
| `test_repr` | `repr(f) == "MatchClaimField(claims=3, timelines=3)"` |
| `test_repr_html_contains_summary` | `_repr_html_()` of the gold vector, exact: per row its id and its nodes with their positions (a NOMATCH row's nodes without a position: `TestEveryKind`) |
| `test_top_level_export` | `MatchClaimField`, `Provenance` and `Belief` importable from `timetoalign` and `timetoalign.alignment` |

### Vectorized query primitives

Every bundle-level claim query is composed from primitives that live **on the
field**, so the answer is computed over Arrow columns and no `MatchClaim` is
built unless the caller asks for one. These are the primitives, tested against
the canonical gold vector above (three rows, `A↔B`, `A↔C`, `B↔C`).

| Test | Validates |
|------|-----------|
| `test_at_matches_a_first_node` | `f.at("A", 0)` has `len == 2` (rows 0 and 1) |
| `test_at_matches_a_second_node` | `f.at("C", 20.0)` has `len == 1`, the `A↔C` row |
| `test_at_exact_equality_only` | `f.at("C", 20.0000001)` is empty — no tolerance, no nearest-value fallback |
| `test_at_unknown_timeline_empty` | `f.at("Z", 0)` is empty; the provenance still carries over |
| `test_filter_id_pattern` | `filter(id_pattern=r"^A$")` has `len == 2` (rows 0 and 1) |
| `test_filter_between_order_independent` | `filter(between=("A","B"))` == `filter(between=("B","A"))`, `len == 1` |
| `test_filter_within_requires_every_node` | `filter(within={"A","B"})` has `len == 1` |
| `test_filter_mutually_exclusive_raises` | `synchronous_only` and `nomatch_only` together raise `ValueError` |
| `test_connects_groups` | `{"A"}`/`{"C"}` True either way round, `{"A"}`/`{"Z"}` False, False on an empty field |

`within` is the vectorized primitive behind domain- and unit-restricted
queries. `include_domains` / `include_units` cannot live on the field itself —
they need each timeline's domain and unit, which the store does not hold — so
the bundle resolves them into the set of timeline IDs that pass and hands that
set to `within`.

### Timeline ids, read once per table (`TestTimelineIdsReadOnce`)

`timeline_ids` is asked on every position query (the bundle's warp units),
so it is read from the nodes' timeline ids once per struct array and kept
beside it. Two things must hold, and each has its own proof:

1. **The answer is the one the row-by-row reading gave**, as a set and in
   its iteration order: for every field the alignment fixtures build (the
   gold vector, every claim kind from `_every_kind`, the Thoresen segment
   claims of `conftest.py`, a field whose rows' second nodes name ids before
   their first nodes do, a filtered field, an empty one) `list(ids)` equals
   `list` of a set filled row by row, node by node, from the stored rows
   (kept in the test as the oracle). Equal
   insertion sequences make equal sets with equal iteration order, so the
   comparison is exact in one process.
2. **It is read once per table state**: the read is counted (a wrapper
   around `MatchClaimField._distinct_timeline_ids` recording the array it
   was given). One field asked five times reads once. In a bundle, five
   `get_matchstamp_at` queries read the bundle's MatchClaim table exactly
   once; a MatchClaim added makes a new table, read once more for the next five
   queries (two reads of a table in all, one per state). Assigning another
   field to `match_claim_table` answers that field's ids at once (a field
   never answers for another array), and a caller adding to the returned
   set changes nothing the next call returns.

---

## Claim Ids (`test_claim_ids.py`)

### What We're Validating

A claim id addresses one claim, alone (no scope, no prefix joined to it),
in the table or bundle that holds it; it is **minted when the claim or the
field is constructed and never changes**, and the same input gives the same
ids in every run. Claims persist (the MatchClaim table written to Parquet
keeps its ids), and a stored id is what a manifest's named MatchStamp
records, so renaming a claim when it joins a table would break every
reference to it. The rule tested:

- **A claim mints its id at construction**: `MatchClaim.from_events` and
  `nomatch` given `seed=` hold the first id of `IdMinter(seed)` under
  `claim` (computed by a second minter of that seed, never typed); two
  claims of one seed hold one id. Without a seed the id comes from the
  content minter of the claim's other properties: two claims of equal
  content built in one test hold two ids, and after
  `reset_content_minters()` the first is minted again. A given id is kept
  verbatim; an id with a control character is refused by `validate_id`.
- **A field never holds a row without an id** (every constructor that reads
  rows: `from_columns`, `from_dict`, `from_table`, `from_package_table`,
  `from_parquet`): with `seed=` the missing ids are the first ids of
  `IdMinter(seed)` in row order, given ids kept (a table holding `claim_2`,
  null, `x`, null reads back as `claim_2`, the first seeded id, `x`, the
  second); with `minter=` they continue that minter (two fields of one
  minter hold its first ids, then the next); without either, the content
  minter of the rows (two equal column sets give distinct ids). `seed` and
  `minter` together raise `TypeError`. An id held by two rows is refused,
  **whether given or minted** (`claim id 'a' is held by 2 claims`).
- **The id is stored**: a row read back keeps its id.
- **Joining a bundle mints nothing** (`add_match_claims`,
  `add_match_claim_field`): the bundle holds the ids the claims and rows
  came with, a claim object is not changed, and an id the bundle holds is
  refused, never re-minted (`claim id '<id>' is already held by another
  claim of this bundle`), every check before any change. **A merge keeps
  every id and refuses a shared one** (`from_bundles`), naming the id and
  both bundles.

### Why this proves "beyond one process"

A content-seeded id depends only on the content and on what the process
minted of that content before; `tests/conftest.py` resets the content
minters before every test, so a test starts as a fresh process does. One
test builds and stores a field in a subprocess and asserts its ids and table
equal the in-process build, so the determinism across processes is
observed, not inferred.

### Field part: Exact Expected Values

| Test | Validates |
|------|-----------|
| `test_claim_mints_its_id_at_construction` | `from_events(..., seed=3)` and `nomatch(..., seed=3)` hold `IdMinter(3).mint("claim")`; two equal claims without a seed hold two ids, both `claim_` + 13 characters; after `reset_content_minters()` the first claim's content gives the first id again; a given `"onset 7"` is kept; `"a\tb"` raises |
| `test_field_holds_each_id_once` | `from_claims` of claims given `s0`–`s2` keeps them; of two claims given `"a"` is refused (`claim id 'a' is held by 2 claims`) |
| `test_from_columns_mints_its_ids` | with `seed=4` the gold vector's ids are the first three of `IdMinter(4)`; with one `minter=` two fields hold its ids 1–3 and 4–6; without either, two builds hold six distinct ids and no null; `seed` and `minter` together raise `TypeError` |
| `test_every_reading_constructor_mints_the_missing_ids` | a table holding `claim_2`, null, `x`, null: `from_table`, `from_package_table` (its package form), `from_parquet` (written by `pyarrow.parquet`) and `from_dict` (its `to_dict` with those ids) each give `claim_2`, the first id of `IdMinter(6)`, `x`, the second, with `seed=6` |
| `test_joining_mints_nothing` | the `from_columns` field and a field of the two `NEW` pairs join one bundle: its claims hold exactly the two fields' ids, in that order, and each field still holds its ids |
| `test_two_runs_store_the_same_ids` | a subprocess and this process add the same `from_columns` field, built without a seed, to a bundle and store its MatchClaim table to Parquet: ids equal, four distinct, tables equal |

### Bundle part: Exact Expected Values

Fixture: `score` and `score_copy` (quarters, fraction) in one group, `audio`
(seconds, float) in another, or `score` and `audio` ungrouped (`_holding`);
the claims are `from_events` between named notes and onsets on those axes.

| Test | Validates |
|------|-----------|
| `test_two_claims_hold_distinct_ids` | two claims, `score ↔ audio` (0, 0.0) and `score ↔ score_copy` (4, 4), hold two ids: a graph built from them filters by object, `filter(within={"score", "audio"})` keeping the first alone and `{"score", "score_copy"}` the second, the edges carrying the claims' ids; `from_claims` stores those ids; a bundle holds them unchanged, and a graph of the bundle's claims keeps the second's id for `{"score", "score_copy"}` |
| `test_stored_and_new_claims_are_distinct` | the stored field (a bundle's MatchClaim table of the four `STORED` claims, written and read back) keeps its four ids; the same four built again (equal content, so four new ids) plus the two new ones join the bundle under their own ids; the caller's objects keep them and `claim.bundle is bundle`; the bundle's claims are the stored four then the six, the last six equal to the caller's objects |
| `test_graph_filter_unaffected` | a bundle of the stored field and the two new claims: `MatchGraph(bundle.get_match_claims()).extend_to_groups(bundle.groups)` holds exactly those six claims (an inferred edge is no claim and takes no id) and six inferred edges, each on `score`→`score_copy`, its `source_claim` one of the six and its `score` coordinate that claim's; the six stated edges' `claim_id` equal their claims' ids, all distinct, and the other six edges carry the inferred-edge records; `filter(stated_only=True)` and `filter(within={"score", "audio"})` keep exactly the six claims' ids and no inferred edge |
| `test_held_ids_are_refused_never_reminted` | `from_claims` of a claim given `"anchor"` and another stores `"anchor"` and that claim's id; a bundle holding the two `NEW` claims takes that field; a second bundle holding the same two `NEW` claims (copies, same ids) gives a MatchClaim table that the first refuses (`claim id '<first NEW id>' is already held by another claim of this bundle`), which still holds its four |
| `test_two_runs_merged` | a subprocess and this process store the same bundle's MatchClaim table, the claims built without a seed: ids equal, tables equal; one bundle takes the first and refuses the second (`claim id '<first id>' is already held ...`), keeping 4 rows; two bundles, one run each, are refused by `from_bundles` with the exact message `MatchClaim id '<first id>' is held by bundle '<first>' and by bundle '<second>' (bundles 0 and 1 of the merge): a MatchClaim is addressed by its id alone, so the two merge once one of them states its MatchClaims under other ids.`, each still holding its run's table |
| `test_given_id_refused_atomically` | a bundle holding a given `"a"` refuses a claim and a field with a given `"a"` (`claim id 'a' is already held by another claim of this bundle`); after each refusal the bundle's claims are exactly `[held]` and each newcomer keeps its id and no bundle |
| `test_merge_keeps_ids_and_refuses_a_shared_one` | `from_bundles` of two bundles each holding claims given `c1`, `c2` is refused with the message above (naming `c1` and both bundles), the sources unchanged (each claim recording its source); two bundles holding a claim minted without a seed and one given `c2` merge: the merge's claims are those two, equal to the two added, each recording the merge, and its table holds the twelve MatchClaim columns alone; a claim added to the merge keeps its id; a claim another bundle holds, added to a third bundle, joins as a copy: the original keeps its bundle, the third bundle's row records the third |
| `test_merge_refuses_an_id_two_distant_sources_hold` | the merge's one check, made before anything is built, compares every pair of sources: of three sources holding `claim_1`, `claim_2` and `claim_1` (given), `from_bundles` is refused naming the first and the third (`... (bundles 0 and 2 of the merge) ...`, the message above), every source unchanged (its ids, each claim recording it) |

---

## The MatchClaim table is TimeToShare's (`test_timetoshare_conformance.py`)

### What We're Validating

The library writes and reads the MatchClaim table that TimeToShare defines
(`timetoshare.tables`): one table type in both repositories, so a file the
library writes passes TimeToShare's check and a file TimeToShare holds is
read by the library value for value. A comparison with the library's own
expectations would prove nothing here — the two could agree with each other
and both differ from the format — so every assertion is against
TimeToShare's own artifacts:

- **Schema.** What the library writes, an empty field's `package_table`
  schema, equals TimeToShare's `MATCH_CLAIM_SCHEMA` (names, types and
  order); the package coordinate cell equals its `COORDINATE_TYPE`; the
  provenance key is its `PROVENANCE_METADATA_KEY`. In memory the cells
  keep both forms of a number, so `pa_schema` is the same columns, the
  nodes' `start` and `end` `COORDINATE_CELL_TYPE` cells.
- **The fixture table, read and written back.** TimeToShare's fixture
  `fixtures/tables/<version>/match_claims.parquet` is read with
  `MatchClaimField.from_parquet`: twenty claims, `claim_1`–`claim_20`,
  sixteen `event_match`, two `nomatch` (`claim_12`, naming `note_10` and
  `NOMATCH`, and `claim_18`, naming the Projection `inserted_1` and
  `NOMATCH`, neither with an anchor), two `conceptual` (`claim_14`, and
  `claim_20`, two nodes on `clt_1` holding the coordinates 13 and 15
  quarters, without an anchor); the sentinels read as the strings of the
  nodes' event IDs: `CHUNK` on both nodes of `claim_11`, on the first node
  of `claim_16` and on the third node of `claim_19`; `claim_11`'s first
  CHUNK node carries the name `downbeat 3`, its second none, and
  `claim_16`'s CHUNK node none beside `D4` on `note_2`, so a reader
  dropping or refusing a name on a CHUNK node fails; both NOMATCH nodes
  have no name; rows with a null `beliefs` read. `claim_2`'s anchor is
  `clt_1` 1 quarter ↔ `dpt_1` 44100 samples, and the three nodes of
  `claim_19` (`cpt_1` 12 seconds, `clt_1` 12 quarters, `dpt_1` 529200
  samples) give exactly the three anchors of its pairs, so a reader
  keeping two nodes of a row fails. Written back with `to_parquet`, the
  file read again `equals` the fixture's table, schema metadata included;
  the claims materialised and stored again with `from_claims` give the
  same table. Both are content identity, so a dropped, retyped,
  reordered or rewritten cell fails. The claims stored again give a
  `package_table` equal to the fixture table.
- **Columns by name.** The fixture's columns in reverse order read
  (`from_package_table`) to the same claims.
- **What the library writes, TimeToShare accepts.** TimeToShare's table
  requires every id, and a field or claim holds its ids from construction
  (a bundle mints none), so what a bundle writes is what it was given. A
  field from `from_columns` over a fraction
  `quarters`, an int `samples` and a float `seconds` timeline (a float `0.1`
  among the cells), with a shared provenance, holds three distinct ids and
  no null; added to a bundle of those three timelines its rows keep them,
  and the bundle's table written with `to_parquet` gives
  `match_claim_problems(...) == []`, each cell's number written once by its
  number type: `(numerator, denominator, value)` of the first and second
  nodes' start cells are `(1, 3, null)` and `(null, null, 0.1)`, `(4, 1, null)`
  and `(88200, null, null)`, `(44100, null, null)` and `(null, null, 1.0)`
  (the float `0.1` never written as a ratio, the ints without
  denominator), and TimeToShare's `row_provenance` reads the shared
  provenance on every row, the file's schema metadata holding no
  `timetoshare:provenance`. An interval claim (`c1`), a NOMATCH claim (`c2`) and a
  conceptual claim built without an id (so holding the id minted at its
  construction, neither null nor `c1`/`c2`), stored with `from_claims`, hold
  the ids `["c1", "c2", <the third claim's id>]`; added to a bundle, its
  table holds the same three and its `package_table` gives
  `match_claim_problems(...) == []`.

**Where the fixture comes from.** The installed `timetoshare` package ships
it: the test reads `timetoshare.tables.fixture_path("match_claims.parquet")`.
Nothing is skipped; a missing fixture fails.

---

## Beliefs in Held MatchClaims (`test_claim_beliefs.py`)

### What We're Validating

A MatchClaim is never removed and never changed; who believes it is the
one thing that may change, in its provenance.
`AlignmentBundle.add_match_claim_belief(claim_id, *, actor, belief,
date=None, note=None)` records a belief in a claim the bundle
holds, `MatchClaimField.with_belief` and
`MatchClaim.with_belief` are its copy-on-write forms, and
`create_match_claims(..., actor=, date=)` records the stating person's
belief `true`. Every query of the bundle reads the belief filter, the
coordinate getters and `transfer` included. What would show it broken: a
belief that changes another column or another row, an actor holding two
beliefs because one spelling is compact and the other absolute, a belief
the filter does not see (a cache built before it), a file the succession
rule refuses after a belief, a coordinate getter that still moves through a
claim its believer holds `false`, a bundle that can no longer record a belief
in a pair of its own statements (the statements' `add_belief(property,
value, ...)`, which every holder of statements has, shadowed by the
MatchClaim method), an actor spelled with a prefix the manifest declares
only for the MatchClaim table's actors that does not expand.

### Fixture

`score` (quarters, fraction, length 16; notes `n1` at 0, `n2` at 2, `n3`
at 4) and `pcm` (samples, int, length 705600; notes `o1` at 0, `o2` at
100000, `o3` at 176400), both ungrouped roots of the bundle `beliefs`;
`create_match_claims` of `n1`↔`o1`, `n2`↔`o2`, `n3`↔`o3` with one shared
provenance (`method` `imported`, `service` `https://example.org/aligner`)
gives three claims; a test reads their ids from the bundle (`first`,
`second`, `third`, in table order), never typing them. The actor is
Wikidata's `Q42`, written absolutely (`http://www.wikidata.org/entity/Q42`) or compactly (`wd:Q42`, a prefix of
the catalogue, hence of every bundle's `@context`). `second` is not on the
line through the other two: 2 quarters lie halfway between 0 and 4, so
without `second` the WarpMap of `first` and `third` places quarter 2 at
176400 / 2 = 88200 samples, and with it at 100000.

### Exact Expected Values

- **The belief is recorded, nothing else changes.** `add_match_claim_belief(second,
  actor=Q42, belief="false", date="2026-11-21")` returns the bundle; the
  provenance of `second` is the shared entry plus that one belief,
  `first` and `third` keep the shared entry, every column but
  `provenance` of the table is equal to the one before, and the table holds
  no shared provenance any more (each row carries its own, since one
  differs).
- **One belief per actor, compared as IRIs.** A second `add_match_claim_belief` on
  `second` by `wd:Q42`, `true`, 2026-11-22, replaces the first: the claim
  holds exactly that one belief, as written (`wd:Q42`).
- **The filter reads it at once.** Before any belief, `get_match_claims(
  believer=Q42)` holds the three; after `false` it holds `first`,
  `third`, with `beliefs=["true"]` none, with `["false"]` `second`, with
  `["undecided"]` `first`, `third`; after the compact `true`,
  `believer=Q42, beliefs=["true"]` holds `second` alone.
- **The coordinate getters take the belief filter.** Quarter 2 on `score`
  onto `pcm`: `get_coordinate_at` gives 100000 without a believer and with
  `Q42` before the belief; after `Q42` believes `second` false it gives
  88200 for `Q42` (absolute or compact) and 100000 without a believer
  (the cache built before the belief is not read). The same holds for
  `get_coordinate_for("n2", "pcm")` (88200), `get_coordinates_at` of
  quarters 2 and 3 (88200, 132300), the dispatcher `get_coordinate`
  (88200), `transfer(2, "score", "pcm")` (88200.0 for `Q42`, 100000.0
  without) and `transfer_interval(1, 3, ...)` ((44100.0, 132300.0) for
  `Q42`, (50000.0, 138200.0) without: 1 and 3 quarters lie at a quarter and
  three quarters of the segments either way). A word that is no belief
  state (`beliefs=["maybe"]`) is refused by each getter, by
  `get_match_claims` and by `get_matchstamp_at` (`The belief filter keeps
  the states ['true', 'undecided', 'unlikely', 'false'], not ['maybe']`).
- **A MatchLine built from a bundle's claims compares actors as the bundle
  does.** After `Q42` believes `second` false,
  `MatchLine.from_claims(bundle.get_match_claims(), "score",
  believer=WD_Q42, source=bundle)` holds two stamps, at 0 and 4 quarters:
  under the bundle's `@context` the compact believer is the absolute actor.
  The same call without `source` declares no prefix, so `wd:Q42` names
  nobody who believes anything and all three stamps (0, 2, 4) remain.
- **Refusals change nothing.** A claim the bundle does not hold (`Bundle
  'beliefs' holds no MatchClaim 'claim_9' (3 MatchClaims).`) and a belief
  word outside the three raise, the table equal to the one before. `ClaimFilter(beliefs=["maybe"])`
  and `believed([], None, ["maybe"])` refuse the word as the getters do.
- **A statement and a MatchClaim each take their belief.** On the fixture
  bundle, `add_statement("dcterms:title", "Beliefs")` then
  `add_belief("dcterms:title", "Beliefs", actor=Q42, belief="unlikely",
  date="2026-11-21")` (the statements' method) and
  `add_match_claim_belief(second, actor=Q42, belief="false",
  date="2026-11-21")`: the bundle's provenance is exactly one entry
  `{"property": "dcterms:title", "value": "Beliefs", "beliefs": [{"actor":
  Q42, "belief": "unlikely", "date": "2026-11-21"}]}`, its statements still
  `{"dcterms:title": ["Beliefs"]}`, and the MatchClaims hold the one belief
  in `second` (`first` and `third` keep the shared provenance). Neither
  belief reaches the other's holder.
- **The actor context is every prefix the manifest declares.** The fixture
  bundle's manifest (`to_dict()`) with `"orcid": "https://orcid.org/"`
  added to its `@context`, a prefix no statement uses and the catalogue
  lacks, read by `from_dict`: `bundle.prefixes == {"orcid":
  "https://orcid.org/"}` and `belief_context(bundle)["orcid"] ==
  "https://orcid.org/"`. A MatchClaim between quarter 0 and sample 0 stated
  with `actor="orcid:0000-0001"` (date 2026-11-21) is kept by
  `get_match_claims(believer="https://orcid.org/0000-0001", beliefs=["true"])`
  (one claim, the one stated) — under a context holding only the prefixes the
  statements use, the compact actor would stay as written and the filter
  would keep none.
- **The date defaults to today**, read where statements read it: with
  `timetoalign.timelines.statements._today` patched to 2026-11-21, a belief
  without `date` is dated `2026-11-21`.
- **A claim is addressed by its id alone.** `from_bundles` of `source_a`
  holding `claim_1` and `source_b` holding a given `claim_2` (each n1↔o1 on
  its own timelines): `add_match_claim_belief("claim_2", ...)` changes the
  row of `source_b` alone; `get_match_claims(believer=Q42)` keeps the row of
  `source_a` and drops that of `source_b`.
- **The package succeeds itself.** The bundle written with `to_file`, then
  given a belief and written over its own files, is accepted by the
  succession rule; read back, `second` holds the belief and the table
  equals the bundle's.
- **`create_match_claims(..., actor=)`.** With `actor=wd:Q42,
  date="2026-11-21"` and no provenance, the claim's provenance is exactly
  `Provenance(beliefs=(Belief("wd:Q42", "true", "2026-11-21"),))`; given a
  provenance in which the absolute `Q42` believes `false`, the claim holds
  the paradata and one belief, the compact `true`, in its place. Without
  `actor`, the given provenance stands unchanged (a loader states no
  belief). `date` without `actor` is refused (`a date dates the belief of
  the actor stating the MatchClaims; give actor=`) and nothing is added.
- **Copy-on-write forms.** `MatchClaimField.with_belief(second, belief)`
  over the bundle's table returns a field whose `second` holds the belief
  and leaves the table unchanged; an id the field lacks raises `KeyError`
  (`The MatchClaim table holds no MatchClaim 'claim_9' (3 MatchClaims).`);
  a one-row field holding a shared provenance keeps it shared, with the
  belief. `MatchClaim.with_belief` returns a copy holding the belief and no
  bundle, the claim read from the bundle unchanged and still its bundle's;
  a claim stated without provenance gets an entry holding the belief alone.

---

## A Package: the Manifest and Its Tables (`test_bundle_package.py`)

### What We're Validating

A manifest and the files it names make a package. The manifest's
`resources` is a modelled list (`timelines/manifest.py::Resource`, with
`Integrity`), read and written by the one manifest module, and
`AlignmentBundle.to_file` writes the bundle's tables beside the manifest:
the **registry** (`tables/registry.parquet`: the non-event rows of the manifest's
elements, its MatchClaims and its parses, then one event row per
event, its position on the axis of its timeline's root), the **Parse
table** (`tables/parses.parquet`), one **pre-parsed table** per kind whose
events hold more than their IDs (`tables/Box.parquet`, `tables/<Kind>.parquet`: each
event's content by ID, no position; a Projection lies in its registry row
alone, whose `projection_of` names the event it stands for) and the
**MatchClaim table**
(`tables/MatchClaim.parquet`). The manifest names the registry and the
MatchClaim table in `resources`; `AlignmentBundle.from_file` reads them
back through those entries, the registry rows installed in each timeline's
family and each event's content read from the table its `location` names.
What would show the feature broken: a resource read as an opaque blob (an
unknown key lost, a malformed one accepted), a table written but not named
or named with a size or digest that is not its file's, a round trip that
changes a value or an ID, a child's position written on its own axis (the
registry holds the root's), a Projection added twice, a table written over
another that drops a MatchClaim, a manifest naming a table that is absent
and then failing to load, a registry row refused or accepted against the
format's check. Each test pins one of these with exact values. The ID of
a parse a family mints for events made in code is
`Parse.of_tool(scope=<root ID>).id` (seeded from the library's name
and version and the root), computed in the test, never typed; its `date` is
the time of the run, compared with the parse the bundle holds.

- **Resources are read and refused as the format says.** TimeToShare's
  fixture `bundles/bundle_resources.yaml` reads to `bundle.resources ==
  [Resource("resource_1", "MatchClaim", ("score", "take_1"),
  "match_claims.parquet", "application/vnd.apache.parquet"),
  Resource("resource_2", "Registry", ("take_1",), "registry.parquet")]`
  (IDs bare). An unknown key of a resource and of its `integrity` is kept
  and written back. A one-root manifest read by `Timeline.from_dict` writes
  its resource back. `Manifest.read` refuses, each with its exact message:
  a resource naming a timeline the manifest lacks, a second resource of the
  type `MatchClaim` listing `score` again (`resource_type` at
  `#/resources/1/timelines/0`, `'score' is listed by the resource
  'resource_1' of the type MatchClaim already`), an integrity algorithm
  outside PREMIS's five, a resource ID a timeline holds too. A resource ID
  of any other shape (`table_1`) reads and is written back as it stands.
  (The four rejection cases of TimeToShare are also in
  `test_timetoshare_conformance.py`'s refusal test.)
- **The synthetic package, written.** Three roots — `score` (quarters,
  fraction, 16, its child `part` at 8, length 4, the notes `n1` at 0 with
  duration 1 and `n2` at 3/2; `part` holds `p1` at 1), `pcm` (samples, int,
  705600) and `audio` (seconds, float, 16.0) — and, through
  `create_match_claims` with one shared provenance (`method` `imported`),
  five claims in this order: (1) `n1` ↔ a span 0–44100 on `pcm`, (2) `n2` ↔
  66150 on `pcm`, (3) the position 0.5 s named `onset_a` on `audio` ↔ 22050
  on `pcm`, (4) `p1` ↔ 9.0 s on `audio`, (5) a NOMATCH of `n2` towards
  `audio`. A test reads each claim's id, and the ID of the Projection its
  side B names, from the claim (claims 1–4 name `P1` … `P4`).
  `to_file(dir / "package.yaml")` leaves exactly `package.yaml`,
  `tables/parses.parquet`, `tables/MatchClaim.parquet` and `tables/registry.parquet` (the
  Notes are not written without `events`; a Projection has no pre-parsed
  table). The
  registry's event rows, in the registry's order (never sorted: the
  families as the bundle took them, the Projections as the claims minted
  them), are the five Projections: `P1` (start `(0, null, null)`,
  duration `(44100, null, null)`), `P2` (`(66150, null, null)`) and `P3`
  (`(22050, null, null)`) on `pcm` (`samples`, `int`) named by `pcm`'s
  parse; `onset_a` and `P4` on `audio` (`seconds`, `float`, starts
  `(null, null, 0.5)` and `(null, null, 9.0)`, no duration) named by
  `audio`'s;
  each of kind `Projection`, its location null, no locator (the registry
  holds no name column, nor a `vanished_in`), and its `projection_of`, in the
  registry's order: `onset_a` and `P3` null (positions standing for no
  event), `P4` `part`/`p1`, `P1` `score`/`n1`, `P2` `score`/`n2`. Its
  non-event rows are, never sorted, the manifest's elements at
  `package.yaml` as the manifest lists them (`audio`, `pcm`, `score`,
  `part`, the two resources, `package` the manifest), then the five
  MatchClaims at `tables/MatchClaim.parquet` and the two parses at
  `tables/parses.parquet` in their tables' order, each without position and `projection_of`. `tables/parses.parquet`
  holds the two parses the
  families hold, equal to `bundle.registry.parses` row for row
  (`Parse.from_row`). The registry passes TimeToShare's check
  against the manifest written (`registry_problems`, as the package check
  reads it), and so does the MatchClaim table (`check_match_claims`); the
  fourth MatchClaim is claim
  4, `p1` ↔ `P4`. `bundle.resources` names an entry of type `Registry`
  (timelines `audio`, `pcm`: the timelines holding event rows,
  `tables/registry.parquet`) and one of type `MatchClaim` (`audio`, `part`,
  `pcm`, `score`), each under an ID minted when it was made (`resource_` +
  13 base-36 characters, two distinct), with the Parquet media type, and
  `size` and `integrity` the file's byte count and the SHA-256 of its
  bytes, computed in the test from the file itself; the manifest file
  holds the same two entries in canonical order, by ID, and names no
  pre-parsed table or Parse table.
- **Read back exactly.** `from_file` gives a bundle whose
  `match_claim_table` equals the written one row for row (provenance
  included), whose registry gives the same event rows (`event_tables` of
  the bundle read: each Projection's `projection_of` among them, no
  pre-parsed table), whose parses are the written ones, and whose
  `to_dict()` equals the writer's. Written again into a fresh directory,
  all four files are byte for byte the first ones: the read keeps every
  parse's date.
- **The actor context survives the package.** The synthetic package with
  `add_prefix("orcid", "https://orcid.org/")` on the bundle and the belief
  `true` of `orcid:0000-0001` recorded in claim 2
  (`add_match_claim_belief`, date 2026-11-21): no statement uses `orcid`,
  only a MatchClaim table actor does. The manifest written holds `"orcid":
  "https://orcid.org/"` in its `@context` beside the format's terms and
  nothing else; read back, `bundle.prefixes == {"orcid":
  "https://orcid.org/"}`, the belief is still written `orcid:0000-0001`,
  and `get_match_claims(believer="https://orcid.org/0000-0001",
  beliefs=["true"])` keeps claim 2 alone, as on the bundle written. Written
  again, the files are byte for byte the first ones.
- **A prefix neither the statements nor the table use is not written.**
  The synthetic package with `add_prefix("ex", "http://example.org/ns/")`
  (used by nothing) and `add_prefix("orcid", "https://orcid.org/")`, the
  belief `true` of `orcid:0000-0001` in claim 2 and of `wd:Q1` (a
  catalogue prefix no statement uses) in claim 3: the `@context` is exactly
  the format's terms, `orcid` and `wd` with the catalogue's namespace; read
  back, `prefixes` is `{"orcid": "https://orcid.org/"}`.
- **The succession rule binds the writer.** Writing the same bundle over
  its own files succeeds and changes no byte, and so does the same
  construction run again as a fresh process runs it (after
  `reset_content_minters()`, so its claims and Projections hold the ids the
  first run minted, and its parses the same IDs: a parse the
  Parse table lying there holds under its ID, of the same content but
  its date, is that parse, its row kept with its date). The
  construction without claim 5, run afresh, written over them, is refused
  (`The new MatchClaim table lacks the MatchClaim '<claim 5's id>' of the
  existing one: ...`) before anything is written: every file keeps its
  bytes.
- **No claims and no events, no table.** A bundle with timelines and
  neither MatchClaims nor Projections nor Boxes writes the manifest alone,
  which holds no `resources`.
- **Projections without claims.** A bundle whose `pcm` holds one
  Projection (22050, no source) and no MatchClaim writes the manifest,
  `tables/parses.parquet` and `tables/registry.parquet`, named by one entry under a
  minted ID (`Registry`, `pcm`, `tables/registry.parquet`); read back, the
  registry's rows are the written ones (the Projection's `projection_of`
  null) and the bundle holds no MatchClaim.
- **A named table that is absent.** The fixture `bundle_resources.yaml`
  copied alone into a directory loads (a manifest is read without its
  tables), holds no claims, keeps both entries, and written back gives the
  same bytes and no table file. Written into a directory where neither
  file lies, after a Projection is added to `take_1` (no claim), the
  registry is written under the entry that names it, which keeps its
  given ID `resource_2` (`Registry`, `take_1`, `registry.parquet`), and
  the MatchClaim entry, whose file is neither written (no claim) nor
  lying there, goes: `bundle.resources` is that one Registry entry.
- **No event row in the manifest.** `to_file(..., events=True)` of the
  synthetic package writes its Notes `n1`, `n2` and `p1` into the
  registry alone, each `location` null (they hold nothing but their IDs:
  no `tables/Note.parquet`, the four files alone), and the manifest written holds no `events` key in any timeline
  object; so does a bundle holding Projections alone (no Note file then).
  A manifest whose event rows name the Projections the registry holds too
  (written by hand: the package's manifest with the rows of every timeline
  added) reads each Projection once (`pcm` 3 events, `audio` 2): a
  registry row whose ID the family holds on the same timeline, as the same
  kind at the same root position, is the event the manifest states.
- **Placement.** An entry read with the manifest keeps its ID and URL:
  with `bundle.resources = [Resource("resource_7", "MatchClaim",
  ("score",), "tables/claims.parquet")]` the table is written to
  `tables/claims.parquet`, the entry keeps `resource_7` and its URL and
  names the four timelines the claims name; the registry, new, gets an
  entry under a minted ID beside the manifest, the registry's non-event
  row of each MatchClaim at `tables/claims.parquet`. A URL with a scheme
  (`https://example.org/claims.parquet`) is refused.
- **Merged claims keep their ids.** `from_bundles` of `source_a` and
  `source_b`, each holding a score (quarters) and a samples timeline with
  the Note `n1` and the onset `o1` at their origins and one claim
  `n1` ↔ `o1`: `source_a`'s minted at its construction, `source_b`'s given
  `claim_2`; `merged` then creates a third between `n2` (1 quarter on
  `a_score`) and `o2` (44100 samples on `b_pcm`). No claim needs a
  Projection, so the package holds no registry. `to_file` writes the
  MatchClaim table with exactly the twelve MatchClaim columns, ids
  `source_a`'s claim's, `claim_2` and the created claim's, which
  TimeToShare's check accepts against the manifest written; read back, the
  MatchClaim table and `to_dict()` equal the writer's, and a second write
  gives the same bytes. Written over its own files the merged bundle
  changes no byte, nor does the same merge run afresh; the same merge with
  `source_b`'s claim given `claim_7` instead lacks `claim_2` and is
  refused (`The new MatchClaim table lacks the MatchClaim 'claim_2' of the
  existing one: ...`), the files keeping their bytes.
- **A further column is kept.** The merged package's MatchClaim table
  rewritten by hand with a `scope` column appended (`source_a`, null):
  `MatchClaimField.from_parquet` reads it, the column last in `table`, and
  `package_table` equals the file's table; `AlignmentBundle.from_file`
  holds the same field, and its `filter(timeline_id="b_score")` keeps the
  row's `scope` (null). Written to another directory, the MatchClaim table
  equals the hand-written one; after a claim `n2` ↔ `o2` is added and
  `source_a`'s claim is believed `false`, the rewritten table's
  `id`/`scope` rows are `source_a`'s claim `source_a`, `claim_2` null, the
  added claim null.
- **An unreduced fraction in the package's tables.** A package of `score`
  (quarters, fraction, 8; `n1` at 1/2) and `audio` (seconds, float, 60.0;
  `o1` at 1.0) with a claim `n1` ↔ `o1` and a second, the position 3/2 on
  `score` ↔ `o1` (a Projection on `score` at 3/2, of `audio`/`o1`, its ID
  read from that claim), is written, then the MatchClaim table and the
  registry are rewritten by hand with every fraction spelled doubled: the
  MatchClaim cells `(2, 4, null)` and `(6, 4, null)`, the Projection's
  registry `start` `(6, 4, null)`. `from_file` reads it: its
  `match_claim_table` equals the writer's and `score` holds one Projection,
  under that ID, at `{1.5, 3, 2}`. `add_projections` of the Projection of
  `audio`/`o1` at `Coordinate(3/2, quarters)` on the `score` read returns
  `[<that ID>]` and `score` still holds one event. Written back over the
  rewritten files, the MatchClaim table and the registry are byte for
  byte the ones first written (a writer respells reduced).
- **A registry row of a timeline the manifest does not list** (an event
  row moved to the timeline `ghost`) is passed over by `from_file`, as
  the format reads a manifest alone: the read holds the same MatchClaims
  and every event row of the written registry but that one.
- **Event IDs are unique across the package.** Reading: the registry's
  `P2` rewritten to `P1`'s ID (on `pcm` both) is refused by TimeToShare's
  check, a `TableError` `the ID '<P1>' is given twice`; so is `P4` (on
  `audio`) rewritten to `P1`. Writing: an ID is minted when a Projection is
  created, and nothing is minted again on writing. `SHARED` is
  `IdMinter(1).mint("projection")`, the ID `add_projections(..., seed=1)`
  mints first: `audio` of a bundle mints it at 0.5 s, a free `part` mints
  it at sample 5, and `part` joins `pcm` of that bundle as a child, and
  `event_tables` of the bundle raises `The event ID '<SHARED>' names an
  event on the timeline 'audio' and one on 'part': an event's ID is held
  once in a package: create the MatchClaims once the timelines share the
  bundle (for instance with AlignmentBundle.create_match_claims), so that
  their Projection IDs are minted unique.` (the timelines in the order of
  the bundle's families).
- **A join keeps a Projection ID the manifest holds; the writer refuses
  it** (`TestProjectionIdsAtAJoin`). Two timelines given Projections apart
  with one seed each mint `SHARED` (`pcm` at 22050 samples, `audio` at
  0.5 s). Every way a timeline joins a bundle's manifest is tried once with
  the bundle holding `pcm`: `add_timeline(audio)`, `add_timeline(audio,
  grouped_with="pcm")`, `add_group` of a group holding `audio`, and
  `from_bundles` of a bundle holding `pcm` and one holding `audio`. Each
  join changes exactly what it changes otherwise: the bundle's timelines
  are `['pcm', 'audio']`, its groups' members as the join makes them
  (none; `[['pcm', 'audio']]`; `[['audio']]`; none), and each timeline
  keeps its one Projection `SHARED`. A Projection then added without an ID
  to `audio` (at 1.0 s) is minted another ID. Writing the package raises
  `ValueError` before any file is written (the directory stays empty),
  naming the ID, both timelines in the order of the bundle's families
  (`pcm`, then `audio`) and the remedy, the message of the item above. The
  control: `audio`'s Projection given the ID `onset_a` instead joins, and
  the package holds `onset_a` on `audio` and `SHARED` on `pcm`.
- **Boxes in the package** (`TestBoxes`). A Projection has no pre-parsed
  table of declared columns: `pre_parsed_schema("Projection")` is `id`
  alone, metadata aside (its `projection_of` is its registry row's).
  `pre_parsed_schema("Box")` is `id` (string), `bounding_box` (`x`, `y`,
  `width`, `height`, each the package number) and `quadrilateral`
  (`top_left`, `top_right`, `bottom_right`, `bottom_left`, each a struct of
  `x` and `y` package numbers): no position, the registry's. The package
  bundle holds three roots:
  - `page` (`DiscreteGraphicalTimeline`, pixels, int, length 4512,
    `meta["box"]` `(0, 0, 4512, 6174)`, `meta["image"]` the Gallica URL
    `https://gallica.bnf.fr/iiif/ark:/12148/bpt6k11620688/f2`), its child
    `sys` at offset 1221, length 2880, `meta["box"]` the quadrilateral of
    DMOS system 1, holding `m1` (start 0, duration 940) and `m2` (930,
    624), both quadrilaterals (values in `tests/timelines/README.md`,
    `test_boxes.py`);
  - `seg_2` (pixels, length 867, `meta["box"]` x 7) with `rect_h2`
    (start 378, duration 139, the bounding box (385, 46, 139, 20));
  - `uu` (`ContinuousGraphicalTimeline`, `user_units`, fraction, length
    2) with `f`, the bounding box (1/3, 0, 2/3, 1), start 1/3, duration
    2/3.

  It holds neither MatchClaims nor Projections, and `to_file` writes
  exactly `tables/Box.parquet`, `tables/parses.parquet`, `tables/registry.parquet` and
  the manifest. The registry's event rows give the positions on each
  root's axis: `m1` and `m2` on `sys` at 1221 and 2151 (its offset 1221
  added: the root `page`'s axis), `rect_h2` at 378, `f` at `{1, 3, null}`
  for `{2, 3, null}`. `tables/Box.parquet` holds their shapes alone, in the
  registry's order: `f.bounding_box.y` `{0, 1, null}` and
  `f.bounding_box.height` `{1, 1, null}` (a fraction keeps its
  denominator, 1 included), `m1.quadrilateral.bottom_right` `{x: {2161,
  null, null}, y: {2266, null, null}}` (a shape lies on its image, never
  shifted), `rect_h2.quadrilateral` and `m1.bounding_box` null. The
  resource is one entry under a minted ID, type `"Registry"`, timelines
  `["seg_2", "sys", "uu"]`, URL `tables/registry.parquet`. `from_file` reads back
  the four Boxes equal to the originals (each timeline's Box rows read by
  `Box.from_row` on its axis: `m1` at its own 0), the timelines' `meta` as
  written; written again into a fresh directory, the files are byte for
  byte the first ones.
- **A Box contradicting its shape is refused on reading.** The registry
  rewritten with `m1`'s start `{1222, null, null}` (its own 1): `from_file`
  raises the invariant message of `Timeline.add_events`, `Box 'm1' starts
  at 1 on timeline 'sys', but its shape starts at x 1221 and the timeline
  stands at x 1221 of its image (meta["box"]): its start is 0.` Every Box
  read passes that check, so a registry is never trusted over a shape. The
  registry rewritten with `m1`'s duration `{10, null, null}` gives exactly
  the sentence `add_events` gives for that row as a dict, added to an empty
  timeline standing where `sys` does (`Box 'm1': its duration is 10 and
  its shape spans 940 in x (1221 to 2161); a Box's duration is its shape's
  x extent.`); the test asserts both the literal text and the equality
  with the `add_events` refusal.
- **Boxes beside event rows.** `to_file(..., events=True)` of the Box
  bundle writes the same four files, the manifest holding no `events` key.
- **Nothing is accepted in memory that the package would write otherwise**
  (`TestBoxRowsThroughThePackage`). `seg_2` is given `rect_h2` as a
  dict row with its bounding box as memory cells: with `y` the cell `{1/3,
  1, 3}`, `add_events` refuses (`A shape's y is 1/3, which pixels as int
  cannot hold exactly: geometry is never rounded.`); with `y` `{46.0, 47,
  1}` likewise (`Box 'a': its bounding_box.y is the cell ..., whose sides
  hold two numbers (46.0 and 47/1); ...`). With the cells of `(385, 46,
  139, 20)` it is accepted, and the bundle written and read back holds
  `seg_2`'s events equal to those in memory, row for row, the
  `quadrilateral` null.
- **The package never drops data silently.** `rect_h2` given with `name
  "crop"`: `tables/Box.parquet` holds, after the declared columns, `name`
  (`"crop"`, string: a name is an event's content, never the registry's,
  whose rows have no `name` column); given with `staff 1` instead,
  `tables/Box.parquet` holds, after the declared columns, `staff` (`1`, int64);
  read back, `seg_2`'s row equals the one added, the further value
  included.
- **Pre-parsed tables of timelines holding other events**
  (`TestEventTablesBesideOtherEvents`). A pre-parsed table of one kind
  holds exactly the events of that kind, whatever other events the
  timeline holds and whatever columns they bring. Each case writes the
  package, reads it back and writes it again into a fresh directory, byte
  for byte the first one.
  - *One Projection beside Notes.* `score` (quarters, fraction, length 16)
    holds `n1` (start 0, duration 1, `midi` 60) and `n2` (start 3/2, `midi`
    62), then one Projection added by `add_projections` (start 1/3,
    duration 2/3). The bundle `one` holds `score` alone; `to_file` writes
    exactly `one.yaml`, `tables/parses.parquet` and `tables/registry.parquet` (no
    pre-parsed table: a Projection lies in its registry row): one event
    row, the Projection, at `{1, 3, null}` for `{2, 3, null}`, its
    `location` and `projection_of` null; the Registry resource names
    `["score"]`. Read back, `score` holds that Projection alone.
  - *Two Boxes beside a Note.* `seg_2` holds the Note `note_a` (start 0,
    duration 10, `midi` 60), `rect_h2` (385, 46, 139, 20) and `rect_b`
    (400, 100, 50, 30: start 393, duration 50). `to_file` writes exactly the
    manifest, `tables/Box.parquet`, `tables/parses.parquet` and
    `tables/registry.parquet`; the registry's event rows are `rect_h2` and
    `rect_b` (starts 378, 393, durations 139, 50), `tables/Box.parquet` their
    shapes; read back, `seg_2` holds those two Boxes, equal to the
    originals.
  - *Two timelines, one holding a Projection.* `score` holds `n1` and `pcm`
    holds the Note `o1` at 22050. One MatchClaim from the position
    `{start: 0, end: 4}` on `score` to `o1` adds a Projection on `score`.
    The registry holds one row on `score` (`{0, 1, null}` for `{4, 1,
    null}`), its `projection_of` exactly `{timeline_id: pcm, event_id:
    o1}`, its `location` null, and no pre-parsed table is written; the
    Registry resource names `["score"]` alone. Read back, `score` holds that Projection with its
    reference, and the bundle the one MatchClaim.
- **Loaded notes write no table, whatever columns they bring**
  (`TestLoadedNotesWriteNoTable`). Without `events`, a bundle writes no
  Note: two bundles of loaded timelines, each written with `to_file` under
  `warnings.simplefilter("error")`: each directory then holds exactly the
  manifest, which has no `resources` key and validates, and reads back
  with the two timeline IDs. The two pairs bring the two ways note tables
  differ, each pinned on the loaded tables first: *EEP beside MIDI* name
  their pitch differently (EEP's pitch name, a string `pitch`, absent from
  the MIDI file's table; the MIDI pitch, an integer `midi_pitch`, absent
  from EEP's), *IEEE 1599 beside ms3* hold one column in two types
  (`staff`, IEEE 1599's string ID beside ms3's integer).

### Several resources of one type, and folders (`TestSeveralResourcesOfAType`, `TestFolderResources`)

A manifest may name several resources of one table type, each listing its
own timelines. In a package its manifests share the registry, one Parquet
file or a folder of parts, and the MatchClaim table, a folder (a URL ending
in `/`). The library reads every resource of a type and, from a package's
table, only the rows of the timelines the resource lists. It writes one
table per type, never a package's table from a manifest alone, and a
registry as one file: a registry that is a folder of parts is read, never
written.

- **Two Registry resources are both read.** The synthetic package written,
  then its registry split by timeline into `pcm.parquet` (the non-event
  rows and the three rows on `pcm`) and `audio.parquet` (the two on `audio`),
  the original file removed, and its manifest rewritten with the
  MatchClaim entry as written and two Registry entries in this order:
  `resource_p` (`["#pcm"]`, `pcm.parquet`), `resource_a` (`["#audio"]`,
  `audio.parquet`). `from_file` holds every MatchClaim of the bundle
  written and the same event rows as the original;
  `resources` keeps the three entries as read. Written into a fresh
  directory, the files are exactly `package.yaml`, `pcm.parquet`,
  `tables/MatchClaim.parquet` and `tables/parses.parquet`, whose
  bytes are the original registry's (one registry at the first entry's
  URL); the Registry entry is the one entry `resource_p`, timelines
  `["audio", "pcm"]`, size and SHA-256 its file's; `resource_a` is gone. A
  reader that kept one entry alone would hold two or three Projections.
- **A package's tables hold the rows of two manifests; each reads its own.**
  TimeToShare's package fixture `shared`: `bach` and `handel` both name
  `registry.parquet` and `tables/MatchClaim/`. Its `expected.yaml` states
  each resource's row IDs, and the bundles read hold exactly those: `bach`
  the MatchClaims `claim_1`, `claim_2`, `claim_5`, on `clt_1` the
  ScoreNotes `note_1` (0, `specific_pitch` fifths 0, octave 4), `note_2`
  (1, fifths 2, octave 4), `note_4` (2, fifths 4, octave 4), `note_3` (3,
  fifths −1, octave 4), each on `staff` 1 in `voice` 1, their content read
  from the two parts of the ScoreNote folder, and, on `dpt_1`, the
  Projections `projection_1` (0),
  `projection_2` (44100), `projection_7` (132300), `projection_9` (88200)
  samples; `handel` `claim_3`, `claim_4`, on `clt_2` the MidiNotes
  `note_5` (0, `midi_pitch` 67, `velocity` 80), `note_6` (2, 69, 72),
  `note_7` (3, 71, 64), each on `channel` 0 of `track` 1, their content
  read from the MidiNote folder, on `dpt_2` `projection_3`
  (0), `projection_4` (88200), `projection_6` (132300) samples, and on its
  child `clt_3` `projection_5` (1/2) and `projection_8` (3/2 quarters, on
  the child's own axis: the registry holds 9/2 and 11/2 on the root's).
  Each timeline is asked for its own kind (`ScoreNote` on `clt_1`,
  `MidiNote` on `clt_2`), and each row read states that kind as its
  `event_type`. The literal lists are checked against `expected.yaml`.
  Each bundle keeps
  its two resources as read (the Registry entry of `bach` naming `clt_1`
  and `dpt_1`, of `handel` `clt_2`, `clt_3` and `dpt_2`). **A registry in
  parts reads the same.** TimeToShare's acceptance `registry_in_parts` is
  the same package with its registry the folder `registry/` of two parts
  (the non-event rows in `part_a.parquet`, the event rows in
  `part_b.parquet`); its `expected.yaml` states the same reads, and each
  bundle read from it holds exactly the rows, positions, contents and
  MatchClaims above, its Registry entry's URL `registry/`. **A manifest
  alone reads the same.** Without `package.yaml` each manifest is read
  alone, and a reader keeps, for each resource, the rows of the timelines
  it lists and passes over the others, so tables shared by manifests no
  `package.yaml` lists are read as a package's are. The fixture copied
  without `package.yaml`, every table in `tables/` (its registry moved to
  `tables/registry.parquet`, both manifests' Registry URLs rewritten to
  it): each manifest read alone (`from_file`) holds exactly the rows,
  positions, contents and MatchClaims above, the other manifest's rows of
  the shared registry and MatchClaim folder passed over (before, the
  other manifest's registry rows were refused, `the manifest has no
  timeline 'clt_2'`). The same with the MatchClaim table one file,
  `tables/MatchClaim.parquet` (the folder's one part, the folder removed,
  both MatchClaim URLs rewritten): a single file beside a manifest read
  alone is filtered too, so Bach holds `claim_1`, `claim_2`, `claim_5`
  alone of the five. Each bundle's entries name those URLs.
  **The root of a manifest alone** is the nearest folder holding the
  manifest and every file or folder its table resources name, so that
  manifests in subfolders share the tables of a folder above them as a
  package's do, and a manifest with its tables beside it keeps its own
  folder. The registry's locations and the parses' sources are read from
  that root. The fixture copied as above (the MatchClaim folder), with
  Bach at `pieces/bach/bach.tts.yaml` and Handel at
  `manifests/handel.tts.yaml`, each manifest's URLs rewritten to name the
  same tables from its place (`../../tables/…`, `../tables/…`) and the
  registry's non-event rows of each manifest at its new path (written by
  TimeToShare's `write_registry`): each manifest read alone holds exactly
  the rows, positions, contents and MatchClaims above (before, the root
  was the manifest's own folder, where the registry's `tables/ScoreNote/`
  and `tables/MidiNote/` lie not), its entries naming the rewritten URLs;
  the root of each, and of `bach.tts.yaml` at the top of the copy of the
  case above, is the copy's top folder, not listed by a `package.yaml`.
  The copy of the case above moved whole into `sub/` (manifests and
  `tables/` beside each other there) gives each manifest the root `sub`.
  **Which URLs move the root** follows TimeToShare's `package_root_of`:
  a relative URL names the file or folder at its path (a folder URL the
  folder itself, never the folder above it), its fragment no part of
  the path; a URL with a scheme, a host, a query or a path from `/`
  names a table outside and moves the root nowhere. For a manifest at
  `top/sub/m.tts.yaml` with one table resource, no `package.yaml` above
  it: `/data/t.parquet`, `https://example.org/t.parquet` and
  `../t.parquet?v=2` give `top/sub` (the first was `/` before: the
  absolute path joined the common path), `./` gives `top/sub` (was
  `top`), `../` and `../t.parquet#part` give `top` (`../` was the
  folder above `top`), and a URL climbing above `/` stops at `/` as the
  path does, the root `/`.
- **A MatchClaim belonging to no manifest is read by none.** The fixture
  copied, with a third file in its MatchClaim folder: `claim_5`'s row with
  the ID `claim_10` and its second node on `clt_2` (Handel's score), its
  nodes on `dpt_1` (Bach's) and `clt_2`. A MatchClaim belongs to a
  manifest holding two of its timelines, so neither `bach` nor `handel`
  reads it, and the package check refuses it alone as
  `claim_across_manifests`, `no manifest of the package holds two of the
  timelines of the MatchClaim: 'dpt_1', 'clt_2'`.
- **A node on a timeline of another manifest is kept, one on a timeline
  no manifest holds is refused.** The fixture copied, with a third file in
  its MatchClaim folder: `claim_5`'s row with the ID `claim_10` and a third
  node, a copy of its node on `clt_1`, on `clt_2` (Handel's score). The
  claim belongs to `bach` (it holds `dpt_1` and `clt_1`), which reads it
  with its three nodes, the one on `clt_2` included; `handel` holds one of
  its timelines and does not read it. With the third node on `clt_9`
  instead (a typo: no manifest of the package holds it, the registry
  holds no timeline row of it), reading `bach` raises `KeyError`
  `MatchClaims have nodes on the timelines ['clt_9'], which no manifest of
  the package holds (the first: 'claim_10'). Available timelines: ['clt_1',
  'dpt_1']`. A check that only asked whether a claim belongs would accept
  the typo, since the bundle holds two of the claim's timelines.
- **A node kept from another manifest does not travel into a package
  lacking that manifest.** `bach`, read with `claim_10`'s node on `clt_2`,
  written into a fresh `Package` alone: the bundle keeps the node, so the
  write stages it, and the package check refuses the written package,
  `ValueError` `The package check refuses the package written at
  '<out>/package.yaml': unknown_timeline in
  'tables/MatchClaim/part_2bhzr0ugltbco.parquet', row 3: no manifest of
  the package has the timeline 'clt_2'; the package is restored as it
  was.` (the part's name seeded from its rows). The output folder stays
  empty, the package stays new with the bundle staged (a second
  `to_file` raises the same), and the package read from is unchanged
  byte for byte.
- **A bundle read through a package is not written alone.** Each of the
  two bundles read, written into a fresh directory, raises
  `NotImplementedError` naming its first package table of a type it writes
  and the way to write it, `The resource 'resource_1' names the folder
  'tables/MatchClaim/' for its MatchClaim rows: AlignmentBundle.to_file
  writes a manifest's tables as single files, in the folder 'tables/'
  beside it unless a resource places them, and does not write into a
  package's tables, which other manifests may share; write the
  bundle into its package with Package.write_bundle.`; with that resource
  left out, the same sentence names `resource_2`, the package table
  `'registry.parquet'` and its Registry rows (a file, which a write
  alone would replace with the bundle's rows, losing the other
  manifest's); the directory and its parent hold nothing new.
- **A registry in parts is read and written.** `registry_in_parts`
  copied (its registry the folder `registry/`: `part_a.parquet` the
  non-event rows, `part_b.parquet` the event rows): `Package.from_file`
  opens it and its `bundle("bach.tts.yaml")` reads the ScoreNotes
  `note_1` … `note_4` (positions and spellings as above) and the four
  Projections of `dpt_1` as
  `AlignmentBundle.from_file` does. `write_bundle` of a new bundle `new`
  (`new_score`, the Note `new_n1` at 0, nothing but its ID) into the
  opened package, in the default layout, writes it into the folder: its
  event row goes into a new part named from its rows, `part_b.parquet`
  (the one part holding event rows, losing none) keeping its bytes; the
  Parse table, a file, is converted into
  `tables/parses/`; the folder is given its first part,
  `part_0000000000000.parquet`, which takes every new non-event row (a
  new one goes into the first part in file-name order): `new`'s, and the
  three parse rows `parse_1` … `parse_3`, now locating `tables/parses/`,
  which leave `part_a.parquet`; `part_a.parquet` keeps its other
  non-event rows, which stay where they lie; no other registry part; the
  ScoreNote, MidiNote and MatchClaim parts and both old manifests keep
  their bytes; the package check reports nothing, `new` reads back its
  Note and `bach` its ScoreNotes as before. A lone manifest's
  writer writes its tables as single files: a bundle built in code
  naming a Registry folder (`reg/`) is refused by `to_file` before any
  file, as any table resource naming a folder is (`NotImplementedError`:
  `The resource 'registry' names the folder 'reg/' for its Registry rows:
  ...`).
- **A bundle naming an event an update removed is not written**
  (`TestEventsAnUpdateRemoved`). What proves it is the state a write
  leaves: nothing on disk, and the refusal naming every side in the words
  `create_match_claims` refuses an unknown ID with. A MIDI file of four
  notes (60, 64, 67, 72) read by `PerformanceMidiLoader` beside a quarters
  timeline `clt_s` of four Notes, a MatchClaim between `n2` and note 67,
  and a Projection on `clt_s` standing for note 72 (`projection_of`): the
  bundle writes. With the last two notes removed from the file and the
  loader updated through the bundle's registry, the update returns the
  performance timeline with the IDs of notes 67 and 72, and
  `registry.removed()` lists the two; `to_file` into a fresh folder raises
  `ValueError` `the bundle names events an update removed: MatchClaim
  '<claim>' (event_b_id): no event with id '<67>' on timeline '<perf>' or
  its children; Projection '<projection>' (projection_of): no event with
  id '<72>' on timeline '<perf>' or its children; nothing is written`, the
  folder empty. Through a package: TimeToShare's `shared` fixture copied,
  `bach.tts.yaml` opened by `Package`, `dpt_1` updated by a new run of
  `bach/alignment.csv` giving `row=2` … `row=4` only (its Projections
  `projection_2`, `projection_9`, `projection_7` as read), which returns
  `{"dpt_1": ["projection_1"]}`; `write_bundle` raises the same sentence
  for `MatchClaim 'claim_1' (event_b_id): no event with id 'projection_1'
  on timeline 'dpt_1' or its children`, every file of the package keeping
  its bytes. An event the bundle never held is no event removed: TimeToShare's
  `tables` fixture, whose MatchClaims name Notes of `clt_1` the package
  holds no row of, writes into a fresh folder.
- **A registry of an earlier format is read with a word.** The synthetic
  package written, its registry rewritten with a column `vanished_in`
  (null in every row, `"parse_9"` in the row of `onset_a`): `from_file`
  reads every event row as an event (`onset_a` among them, the registry's
  event rows exactly) and warns once, `The
  column 'vanished_in' of an earlier format in the registry
  'registry.parquet' is not read: the rows it flags are read as events.`

### Conformance with TimeToShare's fixture package

TimeToShare's `fixtures/tables/<version>/` is a package: `tables.tts.yaml`
naming `match_claims.parquet` and `registry.parquet` (beside them
`parses.parquet`; its Projections lie in the registry alone), and
`expected.yaml` holding, for seven belief filters, each a `believer` and
its `beliefs`, the expected unique alignment anchors with the MatchClaims
stating each and the expected potential MatchStamps, literal data written
by hand in TimeToShare's emission script.

- `AlignmentBundle.from_file(tables.tts.yaml)` holds the eighteen
  MatchClaims and the eleven Projections (eight on `dpt_1`, two on
  `cpt_1`, one on `clt_2`; `clt_1` holds none): `projection_10` lies at
  23/2 on the registry's `clt_1` axis and at 7/2 on its child `clt_2`, its
  own; `inserted_1` on `dpt_1` reads with `projection_of` null, and
  `claim_18` as the NOMATCH stated from it. The registry read gives the
  fixture's event rows and its one parse (`parse_1`, a tool run
  without source).
- Written to a fresh directory, `match_claims.parquet` is the fixture's
  byte for byte and its resource entry the fixture's (size and digest
  included); the registry's event rows (`projection_of` among them) hold
  the fixture's rows in the writer's order, the Parse table, which no
  resource places, is written at `tables/parses.parquet` (the registry's
  Parse rows locating it) and no other file is written, the
  Registry entry keeps the
  fixture's ID, type, timelines and URL with the new file's size and
  digest; written again from the bundle read back, every file is byte for
  byte the first write's.
- For each case, `MatchGraph(bundle.get_match_claims(), believer=,
  beliefs=, source=bundle)`: the unique anchors and the potential
  MatchStamps equal the expected ones, compared as TimeToShare's `dumps`
  text of the sorted lists. The bundle's own belief filter and the
  MatchClaim table filtered under the fixture manifest's `@context` keep
  the same claims as the graph's.
- The fixtures are TimeToShare's own, found through its package: the tests
  never skip.

---

## A Table Resource's ID Follows Its Type and URL (`test_resource_ids.py`)

### What We're Validating

The table writers (`AlignmentBundle.to_file`, `Package.write_bundle`) write
one `Registry` entry and one `MatchClaim` entry per manifest, each at a URL
fixed by where they write the table. The same type at the same URL is
therefore the same entry, whichever timelines it lists, and an entry they
write without one held gets an ID from its type and URL alone. A dataset
that builds its bundles afresh on every run (from a manifest dict holding no
`resources`, its events and MatchClaims added in code) writes each manifest
with no resource held, so every run mints the ID again; if the timelines
were part of the seed, a run adding events on one more timeline would give
every manifest new `Registry` and `MatchClaim` resource IDs, and a
versioning check reads an ID that disappears as a removed resource. Nor may
the ID depend on what the process minted before: the same manifest written
twice in one run, or as the hundredth manifest of a run instead of the
first, is the same entry.

The rule is the writers' own, not the format's. A manifest may list several
resources of one type, even at one URL (two entries naming one file for
different timelines, or two sources each naming its own `take.wav`, merged
into one bundle), so a resource described with `Resource.of_file` and no ID
keeps its timelines in the seed and draws from the shared content minter,
which keeps equal descriptions apart in the order they are made.

What would show the fix broken: the two writes below giving two IDs for one
type (the timelines still seeding the ID, or a counter shared across calls
advancing between them); the timelines lists not differing (the test would
then prove nothing); a writer's manifest holding a second entry of one type
(the helper reading the resources refuses one); two `of_file` descriptions
of one type at one URL with different timelines sharing an ID, or a merge of
two sources so described refusing them as one ID held twice.

### Fixture

A bundle `piece` of three roots, `score` (quarters, fraction, 8), `beats`
(quarters, fraction, 8) and `recording` (seconds, float, 8.0), turned into
its manifest dict with `to_dict()` (which holds no `resources`). Each write
reads that dict afresh with `AlignmentBundle.from_dict` and adds, in code:
the Note `n1` at 0 on `score` and a MatchClaim `n1` ↔ the position 0.5 on
`recording` (a Projection there). The *larger* build adds as well the Beat
`b1` at 1 on `beats` and a MatchClaim `b1` ↔ the position 1.0 on
`recording`. The smaller build is written first, then the larger, both in
one test (one process, no minter reset between them).

For (d), two bundles `source_a` and `source_b`, each of one samples
timeline `<prefix>_pcm` (length 44100) and one resource described by
`Resource.of_file` from its own file `<prefix>/take.wav`: type `Audio`,
timelines `[<prefix>_pcm]`, URL `take.wav`, media type `audio/wav`, no ID.

### Exact Expected Values

The IDs below were computed once by the library and are pinned as literals.
Each test starts with no content minter held (the suite's autouse fixture).

| Writer | type | URL | ID | timelines (smaller → larger) |
|---|---|---|---|---|
| `Package.write_bundle` + `to_file` | `Registry` | `tables/registry/` | `resource_130ufo6po1r1o` | `recording`, `score` → `beats`, `recording`, `score` |
| `Package.write_bundle` + `to_file` | `MatchClaim` | `tables/MatchClaim/` | `resource_2xt5fayr5nrbh` | the same |
| `AlignmentBundle.to_file(events=True)` | `Registry` | `tables/registry.parquet` | `resource_3rpp5fq1v7su0` | the same |
| `AlignmentBundle.to_file(events=True)` | `MatchClaim` | `tables/MatchClaim.parquet` | `resource_287b422al4otd` | the same |

- **(a) In a package.** Each build is written by `Package.write_bundle`
  into its own new package directory; the manifest file written holds
  exactly two resources, one of each type, whose `(type, id, url)` are the
  rows above in both packages, while their `timelines` are the smaller
  build's in the first and the larger build's in the second (IDs read bare,
  without the file's `#`). Both packages pass
  `timetoshare.tables.package_problems`.
- **(b) Beside a lone manifest.** The same with
  `AlignmentBundle.to_file(events=True)` into two directories. The
  `Registry` entry lies at `tables/registry.parquet` beside the manifest
  and at `tables/registry/` in a package of the default layout, so the two
  IDs differ;
  each is the same in both of its writes.
- **(c) `Resource.of_file`.** For one file: `type="Registry"`,
  `url="registry.parquet"` with `timelines=["recording", "score"]` gives
  `resource_10id91rpyraqm`, then with `["beats", "recording", "score"]`
  gives `resource_1v8mz2lt9w2lc` (one after the other in one process); a
  given `seed` still decides the ID, `IdMinter(6).mint("resource")`,
  whatever the timelines.
- **(d) A merge of two sources' takes.** `AlignmentBundle.from_bundles` of
  `source_a` and `source_b` into `merged` raises nothing; its `resources`
  are `source_a`'s entry followed by `source_b`'s, as constructed:
  `(resource_1dr9llr6b54a3, Audio, take.wav, (a_pcm,))` and
  `(resource_1jvf019e14vc3, Audio, take.wav, (b_pcm,))`.

---

## The Registry Beside a Manifest, and Packages (`test_package_files.py`)

### What We're Validating

Every event a bundle's timelines hold can be written into the registry and
the pre-parsed table of its kind (a kind whose events hold nothing but
their IDs, a Projection always, into the registry alone), and a package is
a folder of manifests
sharing one registry, one Parse table, one pre-parsed table per kind and
one MatchClaim table, which `package.yaml` lists. These tests write a
package in the default layout, `Chunks()`: each table a folder of parts
(`tables/registry/`, `tables/parses/`, `tables/<Kind>/`, `tables/MatchClaim/`),
every package here small enough for one part per table; the layouts
themselves are validated in `test_package_layout.py`. A manifest never names
an event ID: the events lie in the tables alone. What would show the
feature broken: an event left out or written into the manifest, a further
column dropped or refused, a child's row placed on its own axis instead of
its root's (or read back on its root's instead of its own), a row order that
depends on a float where the ratio decides, a file without its type or
version, a manifest of a package reading another manifest's rows (or
refusing them), a re-written bundle dropping another manifest's rows or
leaving its own behind, an ID collision found only after files were
written, a package the format's own check refuses, a package of many
bundles written as many files per kind, a failed write leaving a changed
package behind, a user's event dropped because of its kind, a table of
other rows read as events, refused, or left out of a package's manifest, a
row beyond a timeline's length passed over by the length rule `add_events`
applies, a parse lost or duplicated. Every expected value is probed
from the library once and then pinned literally, but for the IDs of the
parses a family mints for events made in code
(`Parse.of_tool(scope=<root ID>).id`, computed in the test from the
library's version, and their dates, the run's); the oracle for the package
as a whole is TimeToShare's `package_problems`, an independent
implementation of the format's rules, and its `non_event_rows`, which gives
the non-event rows a package's registry must hold.

The bundle `a` of these tests holds:
- `a_score` (`ContinuousLogicalTimeline`, quarters, fraction, length 16):
  the Notes `a_n1` (start 0, duration 1, `midi` 60, `name` "C4") and
  `a_n2` (start 3/2, `midi` 62, `staff` 1), the Beat `a_b1` (start 1/3),
  and the child `a_bar` (length 4, offset 8) holding the Note `a_n3` at its
  own 1/2 (`midi` 64), 17/2 on `a_score`'s axis;
- `a_pcm` (`DiscretePhysicalTimeline`, samples, int, length 705600): the
  Note `a_o1` at 22050;
- `a_seg` (`DiscreteGraphicalTimeline`, pixels, int, length 867,
  `meta["box"]` x 7): the Box `a_rect` of the bounding box (385, 46, 139,
  20), start 378, duration 139;
- one MatchClaim from the position `{start: 0, end: 4}` on `a_score` to
  `a_o1` on `a_pcm`, with a provenance (`imported` by
  `https://example.org/aligner`): its Projection on `a_score` is the
  claim's event A.

Three families, so three parses of events made in code: `a_score`'s
(its Notes, Beat, Projection and `a_bar`'s Note), `a_pcm`'s and `a_seg`'s.
The bundle `b` holds `b_score` (quarters, fraction, length 8) with the Note
`b_n1` (start 0, `midi` 67) and the Beat `b_b1` (start 1/2).

### Every table in `tables/` (`TestTablesFolder`)

Where no held entry places a table, both writers put every table, the
registry included, in the folder `tables/`: beside a lone manifest, or at
the root of a package, beside `package.yaml`. The default is right when the
files lie exactly there, when every place that names a table (a resource,
an entry of `package.yaml`, a registry row's `location`) names that URL,
when the files read back through those names, and when a location an entry
already holds survives a write. What would show it broken: a table still
written at the root (the registry was, until now, the one that was), a
file in `tables/` that nothing names, a resource or registry row naming
the old place, a held URL replaced by the default, a Parse table left
behind at its old place after a rewrite moved it, or a file deleted that a
resource of the written manifest still names.

- **A lone manifest, nothing held.** `a.to_file(dir/"a.yaml",
  events=True)` leaves at the root exactly `a.yaml` and `tables/`, and in
  `tables/` exactly `Box.parquet`, `MatchClaim.parquet`, `Note.parquet`,
  `parses.parquet`, `registry.parquet`. `a.resources` names the `Registry`
  at `tables/registry.parquet` and the `MatchClaim` table at
  `tables/MatchClaim.parquet`. The registry's rows locate, by kind:
  `Note` → `tables/Note.parquet`, `Box` → `tables/Box.parquet`, `Parse` →
  `tables/parses.parquet`, `MatchClaim` → `tables/MatchClaim.parquet`
  (`Beat` and `Projection` rows locate nothing, the manifest's elements
  `a.yaml`). `AlignmentBundle.from_file` reads back every event row
  (`_rows`) and the one MatchClaim as written.
- **A package, nothing held.** `Package.write_bundle` of `a` and `b` in the
  layout `"file"` lists in `package.yaml` `Registry` →
  `tables/registry.parquet`, `Parse` → `tables/parses.parquet`, `Note` →
  `tables/Note.parquet`, `Box` → `tables/Box.parquet`, `MatchClaim` →
  `tables/MatchClaim.parquet`; the root holds `a.yaml`, `b.yaml`,
  `package.yaml` and `tables/` alone. The folder layouts' URLs
  (`tables/registry/` …) are pinned in `test_package_layout.py`
  ("The URLs of each layout").
- **A lone manifest keeps the places it holds.** TimeToShare's fixture
  `tables/0.2.0/tables.tts.yaml` names its registry at `registry.parquet`
  and its MatchClaim table at `match_claims.parquet`; read and written into
  a new folder, the manifest names both there again and the files lie
  there, while its Parse table, which no resource places, is written at
  `tables/parses.parquet` (pinned in `test_bundle_package.py`,
  `TestTimeToShareFixturePackage`). Read and rewritten in place, a copy of
  that fixture whose Parse table lies at the root leaves no
  `parses.parquet` at the root: the root holds the manifest, the registry,
  the MatchClaim table and `tables/` holding `parses.parquet` alone, the
  registry's Parse rows locating `tables/parses.parquet`.
- **A file a resource names is written where it lies and never deleted.**
  A manifest may name a table of any type, and a table of a type other
  than `Registry` and `MatchClaim` is carried as it stands, so it stays in
  the written manifest. A location such an entry already holds is kept, as
  the registry's and the MatchClaim table's are: the table of its type is
  written there in place of `tables/`, and only a file that no resource of
  the written manifest names is stale. Two cases the default once broke,
  each deleting the file while the manifest still named it:
  - *A carried Parse table.* The copy of `tables/0.2.0/tables.tts.yaml`
    above, given the resource `{type: Parse, url: parses.parquet}`, read
    and rewritten in place: its resources are, by type, `MatchClaim` →
    `match_claims.parquet`, `Parse` → `parses.parquet`, `Registry` →
    `registry.parquet`; the folder holds exactly `match_claims.parquet`,
    `parses.parquet`, `registry.parquet` and `tables.tts.yaml` (no
    `tables/`); the registry's Parse rows locate `parses.parquet`; and
    `parses.parquet` holds the fixture's rows, dates included (its bytes
    differ by the type and version the library writes into its metadata).
  - *A carried pre-parsed table in the old layout.* `a.to_file(dir/"a.yaml",
    events=True)`, then the Note table moved to the root as the old layout
    held it (`tables/Note.parquet` → `Note.parquet`, the registry's Note
    rows relocated there) and the resource `{type: Note, url: Note.parquet}`
    added to the manifest; read and rewritten with `events=True`: the folder
    holds exactly `Note.parquet`, `a.yaml`, `tables/Box.parquet`,
    `tables/MatchClaim.parquet`, `tables/parses.parquet` and
    `tables/registry.parquet`; `Note.parquet` holds the same rows by ID
    (rewritten, in the order the bundle holds them), the manifest names
    it, the registry's Note rows locate it, and every event row reads back
    as written. Rewritten again with `events=False`, which writes no Note
    table, the registry read still locating `Note.parquet`: the file stays
    with its bytes, since the carried resource names it, and the manifest
    still names it.
  - *A digest stated anew.* An entry stating a size and a digest, its file
    rewritten in place, states the new file's (`size` its byte count,
    `integrity` its SHA-256), so the manifest never names a file by
    bytes it no longer has.
- **A package keeps the places `package.yaml` holds.** A copy of
  TimeToShare's package fixture `shared/`, whose `package.yaml` lists the
  registry as the file `registry.parquet` at the root, opened in the layout
  `"file"` and `bach.tts.yaml` written back through it: `package.yaml`
  lists the registry at `registry.parquet` still and the Parse table at
  `tables/parses.parquet`, both files lie there, `tables/registry.parquet`
  does not exist, and `package_problems` reports nothing. (In a layout of
  folders a held file is converted, and lands at the layout's URL,
  `tables/registry/`: `TestPackage`, "a shared file is rewritten".)

### The tables beside a lone manifest (`TestTablesBesideAManifest`)

- **Every event is written, the manifest naming none.**
  `a.to_file(dir/"a.yaml", events=True)` writes exactly `a.yaml`,
  `tables/Note.parquet`, `tables/Box.parquet`, `tables/MatchClaim.parquet`,
  `tables/parses.parquet` and `tables/registry.parquet` (no table of Beats or
  Projections: theirs hold nothing but their IDs); no
  timeline object of the manifest holds `events`; its resources name the
  registry (`Registry`, timelines `a_bar`, `a_pcm`, `a_score`, `a_seg`)
  and the MatchClaim table (`a_pcm`, `a_score`) alone. The registry's
  event rows, in the registry's order (never sorted: the families as the
  bundle took them, each family's timelines in joining order, their
  events as added), are `a_n1` (`{0, 1, null}` for `{1, 1, null}`),
  `a_n2` (`{3, 2, null}`), `a_b1` (`{1, 3, null}`) and the Projection
  (`{0, 1, null}` for `{4, 1, null}`) on `a_score`, then `a_n3` on
  `a_bar` at `{17, 2, null}` (the root's axis, not the child's 1/2), all
  named by `a_score`'s parse; `a_o1` on `a_pcm` (`{22050, null, null}`) by `a_pcm`'s;
  `a_rect` on `a_seg` (`{378, null, null}` for `{139, null, null}`) by
  `a_seg`'s; each Note and the Box at the location of its kind's table
  (`tables/Note.parquet`, `tables/Box.parquet`), the Beat and the Projection at none;
  the Projection's `projection_of` `{a_pcm, a_o1}`, every other row's
  null; no row has a `name` column. `tables/Note.parquet` holds `id`, then the
  further columns its rows hold in the events' order (`name`, `midi`,
  `staff`: a name is content), its rows in their timelines' order:
  `a_n1` "C4" 60, `a_n2` 62 with `staff` 1, `a_n3` 64, `a_o1` none. The non-event rows are
  exactly TimeToShare's `non_event_rows`
  of the manifest, its MatchClaim table and its Parse table, read as a
  package of one manifest. A writer dropping `staff` or `name`, or writing
  `a_n3` at 1/2, fails.
- **Read back, the events are the same.** `AlignmentBundle.from_file` of
  the file holds, on every timeline, the same rows keyed by ID: each cell
  holding a value (a column the family reads from a pre-parsed table
  spanning its timelines, such as `staff` on `a_bar`, may stand there null;
  a column null for every event of a family is not read in), each position
  on the timeline's own axis with its number type (a
  Fraction stays a Fraction, an int an int: `a_n3` at 1/2 on `a_bar`), the
  further columns; the same MatchClaims (`==`); its registry the same rows
  (the Beat and the Projection read from their registry rows alone, the
  Projection's `projection_of` among them), its parses the written ones.
  The bundle read records `events` (its
  registry held kinds beside Projections and Boxes), so written again by
  default into a fresh directory, every file is byte for byte the first
  write's.
- **Read back, the Projections are built as a table.** With
  `Projection.from_row` made to raise, the file still reads, the same rows
  as above, and the events of every timeline read: no Projection is built
  row by row on the reading path. A manifest that holds `a_score`'s event
  rows inline as well (`events` in its timeline object, the Projection
  among them) reads one Projection under its ID, not two and no refusal: a
  registry row whose ID the family holds on the same timeline, as the same
  kind at the same root position, is the event the manifest states. The
  same manifest whose inline Projection lies at 7/2 for 1/2 under that ID
  is refused (`Event id '<its ID>' is already held by an event of timeline
  'a_score'`, the registry's own sentence): neither is dropped in silence.
- **A user's `Segment` events are events.** A timeline `seg_t` (quarters,
  fraction, length 8) holding the child `seg_c` (length 2 at 4) and the
  user's `Segment` row `s1` (start 1, duration 1) with a Note `n1` at 0:
  `to_file(events=True)` writes the registry rows of `s1` and `n1` alone,
  `location` null (both hold nothing but their IDs: the folder holds
  exactly `tables/parses.parquet`, `tables/registry.parquet` and `seg.yaml`, no
  `tables/Segment.parquet` or `tables/Note.parquet`; the child's own `Segment` row, ID
  `seg_c`, is not written: the manifest's child states it); read
  back, `seg_t` holds `s1`, `n1` and the child's row, `seg_c` still its
  child. The inline form (`Timeline.to_dict(events=True)`,
  `Timeline.from_dict`) keeps `s1` too.
- **Rows read obey the length rule of `add_events`.** `b` written with
  `events=True`, its manifest's length of `b_score` changed to 1/4: read
  back, the timeline, unlocked, has grown to 1/2, the end of `b_b1`;
  stated `locked: true` as well, the read is refused with `add_events`'
  own message (`Adding content ending at 1/2 exceeds timeline length 1/4.
  Timeline is locked. Use allow_expansion=True to override.`). The same
  for a timeline object's inline rows (`t`, the Note `n1` at 3, its length
  set to 1: read with the length 3, and refused when locked).
- **A table of other rows is carried untouched.** `b` written to a file
  whose manifest names, beside it, a resource `features` of the type
  `Features` at `features.parquet` (a Parquet file of one column `x`):
  `AlignmentBundle.from_file` reads it without a refusal, its timelines
  holding exactly their events, `resources` naming `features`; written
  again into another directory with `events=True` (the file copied beside
  it), the manifest names `features` unchanged and the file keeps its
  bytes.
- **A folder of a type not written is carried.** `b` given a resource
  `scans` of the type `Scan` at `scans/` (a folder, none lying there):
  written with `to_file(events=True)` and read back, the resource is
  carried as it stands and the rows are the same. The same folder lying
  there, holding `page1.png`, is carried as well, never read.
- **Without `events`**, `a` writes exactly `a.yaml`, `tables/Box.parquet`,
  `tables/MatchClaim.parquet`, `tables/parses.parquet` and `tables/registry.parquet`, the
  registry's event rows the Projection and the Box alone, in that order
  (the families' order).
- **The rows keep the order added.** The event rows of a bundle of three timelines'
  Beats, `t_float` (seconds, float: `q` 0.5, `p` 0.25), `t_frac`
  (quarters, fraction: `a` 1/3, `b` 6004799503160661/2^54, the double
  nearest 1/3 and below it, `c` 1/3, `d` 0) and `t_int` (ticks, int: `z`
  480, `y` 0, `x` 480), and a fourth, `t_big` (quarters, fraction: `n`
  2431060582285925452/1165837368502584049 and `m`
  4862121164571850412/2331674737005167863, terms above 2^61 whose floats
  are inverted), each timeline its own family and parse
  (`event_tables`), the timelines added `t_int`, `t_frac`, `t_float`,
  `t_big`: the timelines in that order, each timeline's rows as added,
  whatever their starts (`z`, `y`, `x`; `a`, `b`, `c`, `d`; `q`, `p`; `n`,
  `m`); `b`'s start written exactly, `{6004799503160661, 2^54, null}`. A
  writer sorting the rows, or passing a start through a float, fails.
- **A further coordinate cell is written once.** A Note holding a further
  column `alt` of coordinate cells (0.5 seconds as a float, 3/4 quarters as
  a fraction) is written into `tables/Note.parquet` as the package's coordinate
  cell, `{null, null, 0.5, "seconds", "float"}` and `{3, 4, null,
  "quarters", "fraction"}`, and read back gives both sides
  (`content_in_memory`).
- **The file declares itself.** The registry beside a manifest, and every
  pre-parsed table, states `timetoshare:type` (`Registry`, `Note`) and
  `timetoshare:version` `0.2.0` and nothing else in its schema metadata;
  every column chunk is zstd with statistics and with an offset and a
  column index (the page index). A package's registry part, written by
  TimeToShare's `write_registry`, states `timetoshare:type` `Registry` and
  `timetoshare:version` `0.2.0` and nothing else. A table of 65,537
  Beat rows written (`_write_package_file`) writes two row groups, of
  65,536 and 1 rows. A table without its type in the metadata is refused
  (`A package table names its type in its metadata ('timetoshare:type').`)
  and leaves no file.
- **One column, one type.** Two timelines, `s1` holding a Note with
  `staff` 1 and `s2` one with `staff` "I", written with `events=True`, are
  refused before any file (`The Note table cannot hold the column 'staff'
  of timeline 's2' (string): timeline 's1' holds it as int64, and a column
  has one type in a table.`), the directory left empty; written without
  `events`, the bundle writes its manifest alone.
- **A column held in two widths is widened, never lost.** Two timelines on
  ticks made from event tables (as a MIDI loader makes them), `s1` holding
  the Note `s1_n` with `velocity` 100 as `int8` and `s2` the Note `s2_n`
  with 300 as `int64`, are written with `events=True`: `tables/Note.parquet`
  holds `velocity` as `int64`, `s1_n` 100 and `s2_n` 300, and each
  timeline reads its value back. A widening that may change a value is
  never taken: `int64` and `double` (`velocity` 100 and 100.5) are refused
  as two types are (`The Note table cannot hold the column 'velocity' of
  timeline 's2' (double): timeline 's1' holds it as int64, and a column
  has one type in a table.`), nothing written.
- **A locator names one event of its parse, across families too.**
  Two roots `l1` and `l2` (quarters), each holding one Note made by the
  same parse (`Parse.of_source` of one file) at the locator
  `row=0` (the one step `{name: row, value: "0"}`), are each accepted by
  their own family; written together with `events=True`, the bundle is
  refused before any file (`The locator 'row=0' of the parse '<ID>' names an event on the timeline 'l1' and
  one on 'l2': a locator names one event of its parse's source;
  nothing is written.`), the format's `duplicate_locator` caught before the
  package check would find it.
- **A source is written where the manifest lies** (`TestParseSources`).
  A parse's `source` names its file as the package's folder sees
  it, never a path of the machine that wrote it where the file lies in
  the folder: a Note of a parse of `notes 1.csv` lying beside the
  manifest is written with the source `notes%201.csv` (a URI reference,
  percent-encoded); of `notes.csv` lying in another folder, its `file:`
  URI; of the member `dir/notes.csv` of `archive.zip` lying beside the
  manifest, `jar:archive.zip!/dir/notes.csv`. Read back, each parse's
  source is the library's form again (the file's path under the folder, the
  path of the `file:` URI, the member's `jar:` URI of the archive's path),
  equal to the parse the bundle held; its ID unchanged. The write of the
  source lying elsewhere issues exactly one `UserWarning`, the others
  none (every warning recorded, so a second one or one at the wrong place
  would show): `The parse source '<path>' lies outside the package's root
  '<folder>' and is written as its file: URI, a path on the machine
  writing. To publish the package, name where it is published with
  published={<the folder or archive holding it>: <its public URL>}.`,
  attributed to the test's own file (the caller, not the library).
- **A source outside the folder is written where it is published.** The
  proof that no local path leaks is the Parse table's bytes themselves:
  each row's `source` is compared with the exact public URI, and the
  bundle read back holds the parse with that URI and nothing else of it
  changed (ID, digest, parser), so the mapping renames the source and
  touches nothing that identifies the parse. Two sources lie in a folder
  `data` outside the manifest's: the member `dir/notes 1.csv` of
  `data/set.zip`, and the file `data/scores/a b.csv`. Written with
  `published={data/set.zip: "https://zenodo.org/records/1/files/set.zip",
  data: "https://example.org/repo/raw/0123abc"}`, the member's source is
  `jar:https://zenodo.org/records/1/files/set.zip!/dir/notes%201.csv`
  (the archive's mapping, the more specific of the two, wins over the
  folder's) and the file's
  `https://example.org/repo/raw/0123abc/scores/a%20b.csv`; mapped by the
  folder alone, the member's source is
  `jar:https://example.org/repo/raw/0123abc/set.zip!/dir/notes%201.csv`
  (the archive found by the folder rule, its member kept); the same
  bundle written through a `Package` (staged, then `to_file`) gives the
  Parse table (the one part of `tables/parses/`) the same two sources,
  read back through the package.
- **A source outside the folder that nothing maps is written locally,
  with a warning.** A `file:` URI names a path on the machine writing,
  which a published package should not hold, but such a package is still
  valid and reads back there, so the writer warns and writes as before.
  The two sources of `data` written without `published`: exactly one
  `UserWarning` for the write, naming both sources as the library holds
  them, sorted (`The parse sources '<file's path>', '<member's jar: URI>'
  lie outside the package's
  root '<folder>' and are written as their file: URIs, paths on the
  machine writing. To publish the package, name where each is published
  with published={...}.`), attributed to the test's file; the Parse table
  holds `jar:<set.zip's file: URI>!/dir/notes%201.csv` and the file's
  `file:` URI, and read back the parses are the ones the bundle held,
  field for field. Through a `Package`: staging the bundle (`write_bundle`
  on a new package) issues no warning, `to_file` exactly one naming the
  file, and the Parse table (the one part of `tables/parses/`) holds its
  `file:` URI; an opened
  package's `write_bundle` of the same bundle issues exactly one, adds the
  manifest, writes the `file:` URI into a second part of `tables/parses/`
  (the first, holding the other manifest's parse, losing no row and
  staying as it lies), reads back the parse the bundle held,
  and the package check finds no problem; writing the package of a
  source under its root issues none.
- **A malformed address is refused.** A mapping to an address without a
  scheme (`"raw/0123abc"`) or to a `file:` URL is refused naming it, by
  `AlignmentBundle.to_file` and `Package.write_bundle` alike, nothing
  written.
- **A rewrite leaves no pre-parsed file of a kind it no longer holds.**
  `a` written with `events=True`, then written again at the same path
  without `events`: the folder holds exactly `a.yaml`, `tables/Box.parquet`,
  `tables/MatchClaim.parquet`, `tables/parses.parquet` and `tables/registry.parquet`
  (`tables/Note.parquet`, which the new registry no longer locates, deleted). Where the rewrite fails (a file
  write raising), every file keeps its bytes, the deleted ones included.

### Packages (`TestPackage`)

- **Two bundles in one package.** `Package(id="https://example.org/pieces",
  name="Pieces")`, `write_bundle(a, "a.tts.yaml")`,
  `write_bundle(b, "b.tts.yaml")`, `to_file(dir/"package.yaml")`: the
  folder holds exactly `package.yaml`, both manifests, the registry's two
  parts (its first part `tables/registry/part_0000000000000.parquet` and one part
  `tables/registry/part_<13 base-36 characters>.parquet`), the Parse
  table's one part in `tables/parses/` (the four parses, `a_score`'s,
  `a_pcm`'s, `a_seg`'s and `b_score`'s), and one part per pre-parsed kind
  and of MatchClaims, `tables/<Type>/part_<13 base-36 characters>.parquet`
  (`Box`, `MatchClaim`, `Note`), the Note part holding both bundles' rows;
  no folder of `Beat` or `Projection` (their events hold nothing but their
  IDs). `package_problems` reports nothing. `package.yaml`
  lists the two manifests (YAML) and the entries `Registry` `tables/registry/`,
  `Parse` `tables/parses/`, then one folder per kind in
  the order first written, Parquet; `Package.from_file` reads the same
  `manifests` and `tables`. Each manifest's resources name `tables/registry/`
  (its timelines holding events) and `tables/MatchClaim/` (its
  MatchClaims' timelines; `a` alone), Parquet, without size or integrity,
  and each bundle's `resources` are then its manifest's. Every file states
  its type and the version `0.2.0`. The registry's first part holds the
  non-event rows alone, exactly TimeToShare's `non_event_rows` of the
  package, its other part the event rows alone, in the order staged: `a`'s
  rows as its registry lists them (by parse, timeline, exact `start` and
  `id`), then `b`'s (probed once, pinned: `a_pcm` `a_o1`; `a_seg`
  `a_rect`; `a_bar` `a_n3` at 17/2 on its root's axis; `a_score` `a_n1`
  and its Projection, both at 0, by ID, then `a_b1` at 1/3 and `a_n2` at
  3/2; `b_score` `b_n1` at 0 and `b_b1` at 1/2), each row naming its
  root's parse. Read through `Package.bundle`, each
  manifest's timelines hold the rows written (keyed by ID) and `a` its
  MatchClaim.
- **A kind whose events hold nothing but their IDs has no table.** The
  bundle of `o_take` (seconds, float, length 10.0) holding the `Onset`
  events `o1` (start 0.5) and `o2` (start 1.25, duration 0.25), nothing
  else, staged at `o.tts.yaml` and written: the package holds exactly
  `o.tts.yaml`, `package.yaml`, two parts in `tables/registry/` (its first part
  and one of the event rows) and one in `tables/parses/`, no `tables/Onset/`; `package.yaml` lists the
  tables `Registry` (`tables/registry/`) and `Parse` (`tables/parses/`) alone; the registry's event rows are `o1`
  and `o2`, kind `Onset`, `location` null, at `{null, null, 0.5}` and
  `{null, null, 1.25}` for `{null, null, 0.25}`; `package_problems`
  reports nothing. Read through the opened package, the bundle's rows
  equal the ones written (the events read from their registry rows alone),
  and written back at its URL, every file keeps its bytes. A writer
  writing an ID-only table, or a reader needing one, fails.
- **One file per kind, however many bundles.** `e` (`e_score`, quarters,
  fraction, length 4, the Note `e_n1` at 0 and the Beat `e_b1` at 1/4),
  `a` and `b` staged in this order into a new package: exactly one part
  per pre-parsed kind and of MatchClaims (`Box`, `MatchClaim`, `Note`; no
  `Beat` or `Projection` folder), and the registry's one part (its event
  rows naming the five parses). The Note part's rows are in the order
  staged, each bundle's in the order of its registry rows, `a` staged
  again taking the place of the `a` staged before: `a_o1` (`a_pcm`),
  `a_n3` (`a_bar`), `a_n1`, `a_n2` (`a_score`), `b_n1`. `e_n1` is not among them:
  `e`'s Note holds nothing but its ID, so `e` writes no Note table (the
  decision is each bundle's, as its writer sees its events), and the
  registry rows of `a_b1`, `b_b1`, `e_b1`, `e_n1` and `a`'s Projection,
  and of no other event, have no `location`. Staging `a` again at its URL
  replaces it.
- **Re-writing one bundle keeps the other's rows.** The package opened
  from its file; `a` read through it, a Note `a_n4` (start 2) added to
  `a_score`, written back at `a.tts.yaml` (at once: the package lies
  on disk): the registry's part of event rows is rewritten under a new
  name minted from its rows, holding `b`'s event rows value for value as
  before and `a`'s rows (`a_n4` among them), its first part keeping its
  bytes; the Note part is rewritten under a new name, holding the row it
  keeps, `b_n1`, then `a`'s in the order staged, `a_o1`, `a_n3`, `a_n1`,
  `a_n2`, `a_n4` (`a_n4` a row of nulls: its family's Notes hold
  content); the Box, MatchClaim and
  Parse parts, whose rows the write gives back unchanged, keep their
  bytes; the Parse table holds the
  four parses once each; `package_problems` reports nothing, `b`
  reads as before and `a` holds `a_n4`. `a`'s entry in `package.yaml`,
  given a size and a digest by hand before, states the new manifest's byte
  count and SHA-256.
- **A file shared with another manifest is rewritten, its rows kept.**
  TimeToShare's fixture `packages/0.2.0/shared` copied (its registry and
  its Parse table single files, its ScoreNote, MidiNote and MatchClaim
  tables folders);
  `bach` read through the package and written back at its URL in the
  default layout: the registry and the Parse table, which every write
  concerns, lie in another form than the layout's and are converted into
  folders of one part each, `tables/registry/` and `tables/parses/`
  (`registry.parquet` and `tables/parses.parquet` gone), their entries in
  `package.yaml` replaced in place and `handel`'s manifest, not written,
  rewritten to name `tables/registry/`, its other resources as they were. The
  registry holds `bach`'s event rows those read back (its parse
  `parse_1`'s `projection_1`, `projection_2`, `projection_9`,
  `projection_7`, and `parse_3`'s `note_1`, `note_2`, `note_4`, `note_3`,
  each sorted by exact start) and `handel`'s eight event rows value for
  value as the fixture holds them; the ScoreNote, MidiNote and MatchClaim
  parts, whose rows the write gives back unchanged, keep their bytes; the
  package lists its tables in their order with the two converted URLs,
  `tables/registry/`, `tables/parses/`, `tables/MatchClaim/`,
  `tables/ScoreNote/`, `tables/MidiNote/` (no Projection
  table is written: the Projections lie in the registry alone); the
  Parse table holds `parse_1`, `parse_2` and `parse_3` once each, the
  package check reports nothing, and both manifests read through the
  package give the rows `expected.yaml` states.
- **The fixture opened as a package.** `Package.from_file` of the fixture
  lists `bach.tts.yaml` and `handel.tts.yaml`, the registry, the
  Parse table and the three folders `tables/MatchClaim/`,
  `tables/ScoreNote/` and `tables/MidiNote/`, in this order;
  each manifest read through it holds the MatchClaims, the ScoreNotes,
  MidiNotes and Projections `expected.yaml` states, each under its own
  `event_type` (`bach` the ScoreNotes `note_1` … `note_4` and no MidiNote,
  `handel` the MidiNotes `note_5` … `note_7` and no ScoreNote).
- **A shared registry is filtered.** The fixture's registry is one file
  holding both manifests' rows: through `Package.bundle` each manifest
  reads exactly its rows (as above); the same manifest read alone
  (`AlignmentBundle.from_file` of a copy of it outside the package, beside
  copies of the registry and of `tables/`) reads exactly the same rows: a manifest read
  alone keeps the rows of the timelines its Registry resource lists and
  passes over the other manifest's (no `package.yaml` lists the two, so
  nothing checks the registry as a whole).
- **A bundle reads the registry filtered, never whole.** A package's
  registry holds every manifest's rows (RUBATO's 1.83 million), so a bundle
  read must ask the reader for its own rows, which the Parquet reader then
  finds through the row groups' statistics. Asserted on what the reads
  return, not on timing: with `read_table` recorded while `Package.bundle`
  reads `bach.tts.yaml` of the fixture, the registry is read exactly twice,
  first by the timelines its registry resource lists (`clt_1`, `dpt_1`),
  giving the 8 rows on them of the file's 33 (counted in the file by the
  test), then by the IDs of the parses those rows name (`parse_1`,
  `parse_3`), in the three columns that locate them alone (`id`, `kind`,
  `location`), giving their 2 rows; no read is unfiltered, and the parse
  lookup no longer reads every column of the rows it keeps.
- **A Projection's projected timeline is a timeline of the package.** A
  Projection's `projection_of` may name a timeline of another manifest of
  the package than the one read (the manifests sharing the Projection's
  timeline), so whether its timeline exists is a question of the package,
  not of the one manifest; a manifest read alone cannot tell, since the
  timeline may belong to another manifest sharing its registry, and
  passes over it. Each half is proved by a refusal or an acceptance a
  wrong scope would flip. TimeToShare's `timeline_in_two_manifests` acceptance:
  Handel's manifest, read through `Package.bundle`, holds on `dpt_1`
  exactly `projection_1`, `projection_2`, `projection_9`, `projection_7`
  standing for Bach's `note_1`, `note_2`, `note_4`, `note_3` on `clt_1`, a
  timeline Handel's manifest lacks (a check scoped to the manifest would
  refuse it). With `projection_1`'s `projection_of` renamed to the timeline
  `nowhere` in a copy, both manifests' reads through the package raise
  `TableError` `no manifest of the package has the timeline 'nowhere'`
  (`unknown_timeline` at `projection_of.timeline_id`). TimeToShare's
  table fixture, a lone manifest beside its registry: with
  `projection_1`'s `projection_of` renamed to `nowhere` in a copy,
  `AlignmentBundle.from_file` reads it, and `dpt_1` holds `projection_1`
  as a Projection with `projection_of` `{timeline_id: nowhere, event_id:
  note_1}` (a check scoped to the manifest would refuse it; the refusal of
  a timeline no manifest of the package holds belongs to the package
  read, `test_a_projection_of_a_timeline_no_manifest_holds_is_refused`).
- **An ID held twice is refused before any file.** With `a` written: a
  bundle `c` holding a Note `a_n1` on `c_score` (`The event 'a_n1' of
  timeline 'c_score' of the manifest 'c.tts.yaml' cannot join the
  package: its ID is held by the event of timeline 'a_score' in
  'tables/registry/<its one part>'; nothing is renamed.`); a
  bundle holding a timeline `a_pcm` (`timeline 'a_pcm' of the manifest
  'c.tts.yaml' cannot join the package: its id 'a_pcm' is already held
  by a timeline of the manifest 'a.tts.yaml'`); a MatchClaim of `a`'s
  ID between two new timelines (the same sentence for `MatchClaim`, naming
  `a_score` and the MatchClaim file). After each, every file of the
  package keeps its bytes and `manifests` is unchanged. In a new package,
  `b` given `a`'s Note ID is refused naming `the manifest
  'a.tts.yaml'` as the holder, and nothing is written.
- **A manifest's MatchClaims are kept.** With `a` and `b` written, a bundle
  of `a`'s three timelines without MatchClaims written at
  `a.tts.yaml` is refused (`The new MatchClaim table lacks the
  MatchClaim '<a's ID>' of the existing one: ...`), every file keeping its
  bytes.
- **A refused write restores the package.** The package check made to
  report a problem: `write_bundle` of `a` with a new Note into the opened
  package raises it (`The package check refuses the package written at
  '…': …; the package is restored as it was.`), every file keeps its bytes
  and no other file is left, and the package's `manifests` and `tables`
  are as before; `to_file` of a new package of `a` and `b` raises it too,
  the folder then empty, the package's `path` None, and once the check is
  restored, the same `to_file` writes the package. An opened package of
  another format version is refused before any file (`The package at '…'
  is of the format version '0.1.0', and the library writes '0.2.0': a
  package holds files of one version; nothing is written.`). A
  parse held by the package under its ID with other content is
  refused before any file (`The parse '<ID>' of the manifest
  'b.tts.yaml' cannot join the package: the package holds a
  parse of that ID of other content; nothing is written.`).
- **Where a package and its manifests lie.** `write_bundle` refuses the
  URLs `../a.yaml`, `tables/a.yaml`, `package.yaml`, `a/` and
  `https://example.org/a.yaml` (`A manifest of a package lies at a file
  path relative to its root, outside tables/, not at '<url>'.`); `to_file`
  refuses a file not named `package.yaml`, a new package over a file lying
  there, and an opened package written elsewhere; `bundle` refuses a URL
  the package does not list, naming those it lists.
- **A table of other rows is a problem of the package, never a crash.**
  The format reads every table entry of a type other than `Registry`,
  `Parse` and `MatchClaim` as a pre-parsed table of that event type,
  keyed by `id`; one without an `id` column of strings is reported by the
  package check as `foreign_table` at the entry's path, and the writer
  raises the check's first problem and restores the package. So the bundle
  `b` read with its `features` table (a Parquet file of the column `x`
  alone, the type `Features`), staged at `b.tts.yaml` in a new
  package, makes `to_file` raise exactly `The package check refuses the
  package written at '<path>': foreign_table in 'tables/Features/': the
  table 'tables/Features/' of type 'Features' has no 'id' column: a
  package's tables hold the registry, the Parse table, MatchClaim tables
  and pre-parsed tables of events keyed by 'id'; the package is restored
  as it was.` (the file is a part of the type's one folder,
  `tables/Features/features.parquet`, below); the package's folder holds no file
  afterwards (no `package.yaml`, no `tables/`), the package stays new
  (`path` None), its manifest still listed and staged, so a second
  `to_file` elsewhere raises the same problem at its own path. A manifest
  alone carries the same table: `b` written back with `to_file` beside its
  table keeps the resource `features` and the file's bytes, and is read
  carrying it again (no package check applies to a manifest alone).
- **A package lists one local table per type; what it carries lies inside
  it.** The package check refuses a second local entry of a type
  (`duplicate_table`), so every table the bundles carry of a type lies in
  that type's one entry: the folder `package.yaml` lists for the type
  already, else `tables/<Type>/`. A carried file is a part of it, a carried
  folder a subfolder of it, each under its own name, or, where that name
  holds other content (on disk or among the copies staged), under a name
  seeded from the type and the content; equal content lying at a name is
  that copy. Every manifest's resource of the type names the one entry
  (`tables/<Type>/` from a manifest at the package's root), with the timelines it lists, as a manifest names
  the MatchClaim table, and drops `size` and `integrity`, which a folder
  has none of. Read back through the package, the bundle carries the
  type's folder. The package check reads a folder's Parquet files directly
  inside it, never a subfolder's (`table_files`): a subfolder holding no
  Parquet file (scans) is carried and never read, which is what a carried
  folder of other files is. What would show it broken: a second entry of
  the type in `package.yaml`, a resource naming the subfolder (no table
  entry: `unknown_table`), a part of one manifest read by another's
  resource, or any problem of the package check.
- **A folder of other files is carried into the package and listed.** A
  carried folder holding no Parquet file passes the package check: the
  folder `scans/` holding `page1.png` is copied, its bytes kept, to
  `tables/Scan/scans/page1.png`, the type's folder `tables/Scan/` listed
  after the registry, the Parse table and the kind folder `tables/Note/`
  (`b`'s Beat writes none); the manifest's resource `scans` names
  `tables/Scan/`, every other field as it was, and `package_problems`
  reports nothing. Read through the package, the bundle carries
  `tables/Scan/`. Written back through the opened package at its URL, the
  folder stays where it lies, listed once, no file added.
- **A carried folder's name taken.** `b` carrying `scans/` holding
  `page1.png` of the bytes `b"\x89PNG b"`, `e` carrying a `scans/` of the
  bytes `b"\x89PNG e"`, and `f` (an empty `f_score`) carrying a `scans/`
  of `b`'s bytes, staged in this order: `package.yaml` lists one `Scan`
  entry, `tables/Scan/`, holding two subfolders: `b`'s copy keeps the name
  `scans`; `e`'s takes the name seeded from its type and content,
  `scans_2uozflji0q0pn` (probed once, pinned), holding `e`'s bytes; `f`
  shares `b`'s copy (no third subfolder). Every manifest's resource
  `scans` names `tables/Scan/` with its own timeline (`b_score`,
  `e_score`, `f_score`), and `package_problems` reports nothing.
- **Two carried Parquet tables of one type are two parts of one entry.**
  `a` and `b` each read carrying a resource `beats` (`Beat`, its own
  timeline) naming `beats.parquet`, a Parquet file of the columns `id`,
  `timeline_id` and `label`: `a`'s one row `a_b1`, `a_score`, `"one"`;
  `b`'s one row `b_b1`, `b_score`, `"two"`. A Beat event holds nothing but
  its ID, so no pre-parsed Beat table is written: the IDs are the
  registry's Beat rows, the content each table's own. Staged `a` then `b`
  in a new package: `package.yaml` lists one `Beat` entry, `tables/Beat/`
  (no `size`, no `integrity`), holding two files: `a`'s keeps the name
  `beats.parquet`, `b`'s takes the name seeded from its type and content
  (probed once, pinned: `beats_2dggumq9r5gv4.parquet`), each with its source's
  bytes. `a`'s resource names `tables/Beat/` with `["#a_score"]`, `b`'s
  with `["#b_score"]`; reading the entry with each resource's timelines
  (`timetoshare.tables.read_table(..., timelines=...)`) gives exactly that
  manifest's row (`a_b1`/`a_score`/`one`, `b_b1`/`b_score`/`two`), so a
  manifest reads its own rows alone; `package_problems` reports nothing;
  read through the package, each bundle carries `tables/Beat/` and its
  events are the bundle's as written.
- **A type held as a single file moves into its folder.** The package of
  `a` carrying `beats` as above, then rewritten by hand into a package
  that lists the type as one file: `beats.parquet` (the part moved
  to the package's root, the entry `{type: Beat, url: beats.parquet}` in place of
  `tables/Beat/`, `a`'s resource naming `beats.parquet`), which the package
  check accepts. Opened, and `b` carrying its `beats` written into it: the
  file moves into the type's folder, `tables/Beat/beats.parquet` with its
  bytes (its own name, placed first), `b`'s at its seeded name beside it;
  the file entry is replaced, in its place, by `tables/Beat/`, the only
  Beat entry; `a`'s manifest, not written by the call, is rewritten with
  its resource `beats` naming `tables/Beat/` and its other resources as
  they were (written by `timetoshare.dumps_file` in the form it was read
  in);
  each manifest reads exactly its own row back, and `package_problems`
  reports nothing. Atomic: the same write with the package check made to
  report a problem raises it, and every file of the package keeps its
  bytes (the file at `beats.parquet`, `a`'s manifest as it was), no file
  is added, and the package's `tables` are as before.
- **A carried folder holding Parquet files is no subfolder.** The package
  check reads no subfolder's Parquet files, so such a folder in the type's
  folder would hide its rows: it keeps an entry of its own,
  `tables/<Type>/<name>/` (named as above), and the package check refuses
  a second local table of its type (`duplicate_table`). Not tested here:
  no bundle of these tests carries one.
- **A table the writer has no file of is refused before any file.** The
  bundle `b` built in code with a resource `features` it never read:
  `write_bundle` is refused (`The resource 'features' of the bundle 'b'
  names the table 'features.parquet' of the type Features, of which the
  bundle holds no rows, and the bundle was not read from it ...`); a
  bundle read with its `features` file, that file then deleted, is refused
  (`... which the bundle carries from '<the file>', where no file lies any
  more ...`). The package then lists no manifest and stays unwritten.
- **A write cut short leaves no hidden file once the package is opened.**
  A package of `a` written; a hidden part `.part_<13>.parquet` placed in
  `tables/Note/`, in the registry's folder `tables/registry/` and in a folder of
  a new type `tables/Chord/`: `Package.from_file` removes all three. The
  same package written as files (`parquet_layout="file"`), given the
  hidden names of its registry, `tables/.registry.parquet` and
  `tables/..registry.parquet`, and of its Note table, `tables/.Note.parquet`:
  `Package.from_file` removes all three. Each time every other file keeps
  its bytes and the package check reports nothing.
- **A bundle of the package is written through it.** A bundle read through
  `Package.bundle`, a bundle written into a package with `write_bundle`
  (its resources then the manifest's), and a merge of a bundle read
  through the package (`AlignmentBundle.from_bundles`), each written with
  `to_file(events=True)` alone (so that it writes its registry), are
  refused (`NotImplementedError`, naming the folder `'tables/registry/'` and
  `Package.write_bundle`), nothing written.

- **A column two manifests hold in two widths is widened.** The bundle of
  `s1` (`velocity` 100 as `int8`) at `v1.tts.yaml` and the bundle of
  `s2` (300 as `int64`) at `v2.tts.yaml`, staged and written: the one
  Note file holds `velocity` as `int64`, `s1_n` 100 and `s2_n` 300, and
  `package_problems` reports nothing.
- **A source is written from the package's root.** A Note of a
  parse of `sources/notes.csv` lying under the package's root, staged
  and written: the Parse table's one part names the source
  `sources/notes.csv`; read through the package, the parse's source
  is that file's path; written back through the opened package, the
  Parse part keeps its bytes. A source lying under the root is written
  from it as before even where `published` maps another folder.
- **A parse's log survives the package.** The parse of a source carrying
  a log (`log` = `"INFO: first\nUserWarning: second"`, `log_url` =
  `"logs/notes.log"`), written as a package and as a lone manifest: the
  Parse table holds both columns with those values; read back, the
  parse equals the one written, log included; written back over its own
  files (the package through the opened package, the manifest through
  the bundle read), every Parse table keeps its bytes. The same parse
  without a log writes a Parse table without the `log` and `log_url`
  columns: the ten columns of a table written before the format had
  them (`id` … `date`), so a package without logs writes the bytes it
  wrote before. A parse already held under its ID differing only in its
  date and log joins: both are the run's, not the parse's content. The
  row held is written again where it carries a log (`log` or
  `log_url`), its log with it; where it carries none, the row written
  takes the log and `log_url` of the parse written now and keeps the
  date held. Proved on the lone manifest, whose Parse table is written
  whole: written first without a log, then with `"INFO: another run"`,
  the one row holds that log and the first write's date; written again
  with `"INFO: a third run"`, it still holds `"INFO: another run"`. In a
  package, two manifests written in one call naming the same parse, the
  first without a log, the second with one, write one row with the
  second's log. A package whose Parse table on disk holds the parse
  without a log keeps that row as it is when a manifest naming the parse
  with a log is written into it (the package adds rows to its Parse
  table and never rewrites one): a known limit, pinned by its own test.
- **A reading that made no events comes back from its package.** A
  reading of a file for a timeline's structure alone (a score's
  measures) holds its parse without any row naming it, and the package
  writes that Parse row. Nothing in the registry links the row to a
  timeline, so a reader that keeps it only beside the bundle loses it
  as soon as the bundle read is merged, or a manifest of a package is
  written elsewhere. What proves it held: the root `score` (quarters,
  length 4) with the child `bar` (length 2, offset 2), neither holding an
  event, `score` holding as a reading the parse of `measures.tsv`
  (`m\n1\n`, parser `TestParser` 1, date `2026-11-27T21:30:00Z`, log
  `"UserWarning: a short bar"`). Written as the lone manifest `lone/a.yaml`
  and read back, the bundle's registry, `score`'s and `bar`'s each give
  exactly that parse, every field equal, `log` included. The read bundle
  written as `again/a.yaml`, and `AlignmentBundle.from_bundles([read])`
  written as `merged/a.yaml` (each folder holding its own copy of
  `measures.tsv`, so the source is written as the same relative path),
  write a `tables/parses.parquet` byte for byte equal to the first. The
  parse is the manifest's: it is held at the manifest's registry and so
  surfaces on every timeline of its trees, `bar` included. A package
  that lists `a.tts.yaml` alone behaves as a lone manifest: read from the
  package, `a` gives exactly that parse on the bundle and on `bar`, and
  written into a new package `out/` it writes exactly that one Parse row,
  `log` included. What would show it broken: an empty `registry.parses`
  after a read, a missing or second Parse row after a merge or a write
  elsewhere.
- **A member of a package of several manifests gets no reading that made
  no events (known limitation).** Nothing in the files ties such a parse
  to the manifest that made it, so giving it to every member would
  attribute a sibling's reading to it; a member gets none, and the
  package keeps their rows. What proves it: `a.tts.yaml` holding `score`
  as above beside `b.tts.yaml` holding the root `other` (length 3) with
  the reading of `other.tsv` (`m\n2\n`), no event in either; the package
  writes both Parse rows. Read from the package, `a`'s bundle, `score`
  and `bar`, and `b`'s bundle, give no parse; `a` written back into the
  package leaves its Parse part byte for byte as it was; `a` written
  alone elsewhere is accepted and writes no Parse table, as a member
  without rows always did. What would show it broken: either parse in a
  member's `registry.parses`, a Parse row lost by the rewrite, a refusal
  of the write elsewhere.
- **A package without logs writes the Parse bytes it wrote before.**
  Column names alone would let a changed type, order or metadata pass,
  so the bytes are pinned: the parse of `sources/notes.csv` (`a\n1\n`,
  parser `TestParser` 1, date `2026-11-27T21:30:00Z`, no log), its root
  `score` holding the Note `score_n`, written as the lone manifest
  `sources/a.yaml` and as the package `package.yaml` (`score.tts.yaml`),
  gives the parse `parse_18hpm55kyvg6d`, a `sources/parses.parquet` of
  SHA-256 `a8772d59…cddd749` and a Parse part of SHA-256
  `0451ca4d…f17ca8` (full digests in the test): the digests the same
  writing gives with the code from before the format had log columns,
  read once from that code with the same pyarrow (25.0.0), whose version
  the files record.
- **Staging many bundles checks each against them all.** Six bundles
  `s0` … `s5`, each a root `s<i>_score` holding the Note `s<i>_n1`, staged
  in order; a seventh at `s6.tts.yaml` holding the Note `s0_n1` is
  refused (`The event 's0_n1' of timeline 's6_score' of the manifest
  's6.tts.yaml' cannot join the package: its ID is held by the event
  of timeline 's0_score' in the manifest 's0.tts.yaml'; nothing is
  renamed.`), and one holding `s5_n1` likewise names `s5`'s manifest; `s0`
  staged again at its own URL with its own IDs is accepted (it replaces
  itself), and a bundle then staged with `s0_n1` is refused naming the new
  `s0`'s timeline. The checks search the staged IDs (sorted runs of them,
  each searched once per bundle), never a staged bundle's rows one by one.

### Resolving an ID (`TestResolve`)

`resolve(target, id)` answers through TimeToShare's `resolve` with library
objects. The oracle is TimeToShare's `expected.yaml` of the fixture
`shared` (its `resolutions`, literal data of its emission script) for what
is found and in which order; the library adds the objects.

- **Every resolution of the fixture.** For each case of `resolutions`
  (the manifest or the package root and the ID, ten in this order),
  `resolve` gives as many objects as the case finds, in its order: for
  `dpt_1` through `bach.tts.yaml` the `DiscretePhysicalTimeline`
  `dpt_1`; for `projection_1` a `Projection` at `Coordinate(0, samples)`,
  no duration, `projection_of` `clt_1`/`note_1`; for `claim_1` the
  `MatchClaim` `claim_1`; for `parse_1` the `Parse` whose
  source, `bach/alignment.csv` in the Parse table (a reference
  resolved against the package root), is that file's path under the
  fixture's root, as the library holds a source; for `resource_1` through the root the two
  `Resource`s of `bach` (timelines `clt_1`, `dpt_1`) and `handel` (`clt_2`,
  `dpt_2`); for `projection_5` through `handel` and through the root the
  same `Projection` at `Coordinate(9/2, quarters)` (the root's axis, as
  the registry states it; 1/2 on its own `clt_3`), duration 1/2, of
  `dpt_2`/`onset_1`; for `projection_3` and `parse_2` through `bach`
  and `ghost` through the root nothing.
- **A lone manifest, a path or a `file:` URL.** `a` written with
  `events=True`: `resolve(<a.yaml>, "a_n3")` is the `Event` `a_n3` at
  `Coordinate(17/2, quarters)` (its root's axis), `resolve` of its
  `file:` URL the same; `"#a_score"` (the written form) the timeline
  `a_score`; `a`'s MatchClaim by its ID; a `https:` URL is refused (`'…'
  is a https: URL; resolve reads a local manifest or package root, a path
  or a file: URL`).

### Routing a MatchClaim's rows (`TestClaimRouting`)

A MatchClaim belongs to every manifest holding at least two of its
distinct timelines, and one whose nodes all lie on one timeline to the
manifest holding it; a package write removes and rewrites a claim's rows
for the manifests it belongs to, by this rule alone. What proves it: over
five claims and three manifests (`score`+`take_1`, `take_2`, `take_3`),
the claim on `score`, `take_1`, `take_2` is routed to the first manifest
alone; the one on `score`, `take_2`, `take_3` (three manifests) and the
two-node claim on `score` and `take_2` to none; the claims on `take_1`
twice and `take_2` thrice to the manifest holding that timeline. Two
manifests written at once are each taken on their own, so the two-node
claim across them still belongs to neither: a router that pools the
written manifests' timelines fails. A claim belonging to no manifest is
the package check's `claim_across_manifests`; a bundle never holds one,
since it refuses a MatchClaim naming a timeline it does not hold.

---

## The Parquet Layouts of a Package (`test_package_layout.py`)

### What We're Validating

Every table of a package, the registry, the Parse table, each pre-parsed
table and the MatchClaim table, is a Parquet file or a folder of parts
read as one table. How `Package` writes them is the writer's argument
`parquet_layout`, set on the package and applying to all its tables:
`"file"` (one file per table), `"per_write"` (one new part per write) or
`Chunks(max_mb=50)` (parts rolled by size, the default). Rows are never
sorted for writing: every table streams its rows in the order staged
(the rows a rewritten part keeps, then each staged bundle's, bundle by
bundle, each bundle's as its registry lists them), and a part is named
from the SHA-256 of the rows streamed into it. Nothing in a manifest
or in `package.yaml` states it, beyond a table's URL naming a file or a
folder. A layout is right when the files it writes are the package the
format reads (TimeToShare's `package_problems` reports nothing, an
independent implementation of the format's rules), when every bundle
reads back the rows written, and when git would store nothing new for a
part whose rows did not change. So the property held above all: **writing
the same bundles again gives a byte-identical package** (every part,
`package.yaml`, every manifest) in every layout, and rewriting one
manifest of a chunked package leaves every part holding none of its rows
byte-identical.

What would show it broken: a part rewritten although its rows are the
same (a name minted from what the process minted before rather than
from the content alone), a table not in the layout's form after a write
that concerns it, a manifest or entry still naming a table where it no
longer lies, a row lost, doubled or moved out of the order staged, a
part closed before or after the first row group whose bytes reach the
limit, two parts merged, an empty part left, a registry folder without its first part for its non-event rows, an
event row in that first part or an event part rewritten for a non-event
change, a write skipped although a column's type changed (an `int64`
column given back as `double` read back as `int64`), a write not skipped
although nothing changed but a NaN, a layout value accepted that is none,
or anything the package check refuses.

### Fixtures

The bundles `a` and `b` of `test_package_files.py` for the URLs. For
chunks, the bundles `x`, `y` and `z`, each of two roots `<m>_t0` and
`<m>_t1` (`DiscreteLogicalTimeline`, ticks, int, length 100000), each
holding 300 Notes `<m>_t<k>_n<i>` at the start `10 i` with `midi`
`60 + i mod 12` and `label` the first 12 hexadecimal digits of the
SHA-256 of `<m><k><i>` (a further column that compresses little, so that
the Note table is large enough to cut), and the limit `Chunks(max_mb=0.01)`
(10,485 bytes). The writers check a part's bytes after each row group, of
65,536 rows; every package of these tests is written in row groups of 100
rows (the fixture `small_row_groups`, which sets that size in the package
writer and in TimeToShare's registry writer), so that parts of a few
hundred rows roll as parts of millions do. A part's bytes are those of its
row groups with the 4 bytes before them, all the file holds when it is
closed but its page index and footer. Parts are listed in the order of their first event
rows' IDs (their names are minted from their content), a part without an
event row last. Within a bundle the registry lists `<m>_t1` before
`<m>_t0` for `x` and `y` and `<m>_t0` first for `z` (by parse, then
timeline, start and ID), which is the order staged. A registry folder's first part is `part_0000000000000.parquet` (a
name sorting before every minted one), which holds the non-event rows and
never an event row.

For column types, the bundles `v` and `w`: one root `<m>_t`
(`DiscreteLogicalTimeline`, length 1000) of five Notes `<m>_n<i>` at
`10 i` with a `velocity` column, given as `int` (`60 + i` for `v`, `70 +
i` for `w`), as `float` (`60.0 + i`) or as `str` (`"60"` …).

### What proves it

- **The URLs of each layout.** `a` and `b` staged and written in each
  layout: `package.yaml` lists `Registry`, `Parse`, `Note`, `Box`,
  `MatchClaim` at `tables/registry.parquet`, `tables/parses.parquet`,
  `tables/Note.parquet`, `tables/Box.parquet`, `tables/MatchClaim.parquet`
  for `"file"`, and at `tables/registry/`, `tables/parses/`, `tables/Note/`,
  `tables/Box/`, `tables/MatchClaim/` for `"per_write"` and `Chunks()`; on
  disk exactly those files, or one part `part_<13 base-36 characters>.parquet`
  in each folder, and in `tables/registry/` two: its first part, holding the
  non-event rows alone, and one part of the event rows; `a`'s resources name the registry and the MatchClaim
  table at those URLs, `b`'s the registry alone; neither manifest nor
  `package.yaml` holds the word of a layout; `package_problems` reports
  nothing; each manifest read through the package holds the rows written
  and `a` its MatchClaim; `Package.parquet_layout` is the argument.
- **The same bundles again change no byte.** In each layout, the package
  of `a` and `b` opened (`from_file` with the same layout), each manifest
  read through it and written back at its URL: every file of the package
  keeps its bytes. In a chunked package of `x`, `y` and `z`, the same.
  A new package of a bundle built twice alike, in two folders: the
  registry's and the Note table's parts carry the same names and bytes in
  both, three parts (the registry's first part, one registry part of the
  600 event rows, one Note part; no name drawn from what the process minted
  before; the Parse table's parses hold the time of their run, so its
  part may differ).
- **A NaN is equal to a NaN.** `v` and `w`, each with one `velocity` of
  NaN, written in each layout and both written back: every file keeps
  its bytes, `"per_write"` included (no new part).
- **Parts roll at the limit, in staging order.** `x`, `y` and `z`
  staged and written with the limit: the registry's parts and the Note
  table's parts are each a run of the event rows staged (each bundle's
  rows as `event_tables` gives them, `x`'s, `y`'s, `z`'s), and the runs,
  read one after the other, are exactly those rows (never sorted: a
  bundle's rows in its registry's order, the families as it took them). A part is closed at
  the first row group whose bytes, measured on the file, reach the limit,
  so every part is below the limit before its last row group, and every
  part but a table's last reaches it. Pinned per part (its first and its
  last event row, its count of event rows and of non-event rows): the
  registry `x_t0_n0`–`y_t0_n99` (700), `y_t0_n100`–`z_t0_n199` (700),
  `z_t0_n200`–`z_t1_n299` (400), and its first part,
  `part_0000000000000.parquet`, holding the 18 non-event rows and no
  event row; the Note table `x_t0_n0`–`y_t0_n299` (900),
  `y_t1_n0`–`z_t1_n299` (900). Pinned per part, its rows, its bytes and
  the bytes of its last row group: the registry (18, 1,234, 1,230), (400,
  6,168, 1,530), (700, 10,802, 1,530), (700, 10,846, 1,574), the Note
  table (900, 11,038, 1,218), (900, 11,039, 1,227); every part, the first
  part included, below the limit without its last row group; `package_problems`
  reports nothing; every manifest reads back its 600 Notes with their `midi` and
  `label`.
- **Rewriting one manifest leaves the other parts as they were.** That
  package opened with the limit; `x` given new `midi` values (`61 + i mod
  12`) and written: exactly the Note part holding the rows of `x` is
  rewritten, deleted and replaced by one new part (the 300 rows of `y` it
  keeps, then `x`'s, 900 rows reaching the limit with the last), named
  from its rows; every other part (the other Note part, every registry
  part, and the Parse part)
  keeps its bytes, as do `y`'s and `z`'s manifests and `package.yaml`.
  `x` then given 600 Notes per timeline: the Note and registry parts
  holding `x`'s rows are rewritten, closed as above (the registry four
  event parts, of 600, 700, 700 and 400 rows, the new ones `x_t1_n0`–
  `x_t1_n599` and `y_t0_n0`–`x_t0_n599`, the Note table three, of 600, 900
  and 900, pinned with their bytes as above), the parts holding none of
  `x`'s rows (two registry parts, one Note part, the Parse part) keeping
  their bytes; `x` then rewritten with no event at all: its rows leave,
  the parts left without a row are deleted, the others are not merged
  (the registry's parts of 100, 700 and 400 rows, the Note table's of 300
  and 900), and every manifest still
  reads back what it holds.
- **`"per_write"` adds one part per write.** `x` and `y` written in one
  package: one part per table, two in the registry (its first part and
  one of the event rows); `z` written into it: one new part in each of
  the registry, the Note table and the Parse table, every earlier part
  keeping its bytes but the registry's first part, which takes `z`'s
  non-event rows (`timetoshare.tables.write_non_event_rows`), and
  `package.yaml`, which lists `z`; `x` then written with new `midi` values: the Note part holding
  `x`'s and `y`'s rows is deleted and the write's one new Note part holds
  the 600 rows of `y` it kept, in their order, then `x`'s 600; the
  registry parts keep their bytes; the
  package check reports nothing after each write.
- **`"file"` rewrites the one file.** `x` and `y` in one package, `x` then
  written with new `midi` values: `tables/Note.parquet` is rewritten, its
  rows `y`'s and `x`'s new ones, `tables/registry.parquet` and
  `tables/parses.parquet` keep their bytes.
- **A package in another layout is converted by a write.** The package of
  `a` and `b` written as files, opened with `Chunks()`: opening changes no
  byte; `b` written back: the registry and the Parse table (concerned by
  every write) and the Note table (whose rows of `b` the write removes and
  adds) are each moved into a folder of one part (the registry into two:
  its first part, holding the non-event rows, and one part of the event
  rows), their files deleted,
  their entries in `package.yaml` replaced in place; the Box and MatchClaim
  tables, which the write does not concern, stay files; `a`'s manifest,
  not written, names `tables/registry/` (its MatchClaim resource unchanged), its
  other resources as they were; every Note row's registry `location` is
  `tables/Note/`; the package check reports nothing; both manifests read
  back the rows written. Opened again with `"file"` and `a` written back:
  every table is a file again, `b`'s manifest naming `tables/registry.parquet`,
  and the package check reports nothing.
- **A registry folder always holds its first part.** A bundle of one
  timeline holding no event, written with `Chunks()`: `tables/registry/` holds
  exactly `part_0000000000000.parquet`, the manifest's non-event rows
  alone; the package check reports nothing.
- **A non-event change rewrites no event part.** The chunked package of
  `x`, `y` and `z` (limit `Chunks(max_mb=0.01)`); `x` written again with
  600 MatchClaims, `x_t0_n<i>` with `x_t1_n<i>` and with `x_t1_n<i+1 mod
  300>`: every registry and Note part holding event rows keeps its bytes,
  as do the Parse part and `y`'s and `z`'s manifests; the registry's 619
  non-event rows (the 18, `x`'s new MatchClaim table entry and the 600
  MatchClaims) are written into its first part, which rolls over into a
  further part once a flushed row group reaches the limit, as it is
  written and never written whole to be cut: the first keeping its name,
  the further one named from its bytes, two parts, of 600 (the first,
  12,393 bytes) and 19 rows, no event row among them; the
  MatchClaim table is two new parts, of 300 rows each (13,044 and 13,059
  bytes); the
  changed files are exactly those, `package.yaml` and `x`'s manifest; the
  package check reports nothing; written back again, nothing changes.
- **A part the non-event rows roll over into is undone with the write.**
  The same write of `x` with its 600 MatchClaims, refused by the package
  check, which runs after the non-event rows are written: the further part
  they rolled over into, named from its bytes and renamed straight into
  place, is removed with every other file the write created, and the
  package's files, every one, are again those before, byte for byte.
- **A rewritten mixed part never replaces the first part's rows.** A
  registry folder as another writer may leave it: the chunked package of
  `x`, `y` and `z`, `y`'s four non-event rows moved out of the first part
  into the event part (a mixed part), then `z`'s manifest made unreadable
  (another format version). `y` written again with 299 Notes a root rewrites
  the mixed part, whose non-event rows go into the first part, which the
  write does not otherwise touch; the non-event rewrite cannot rebuild
  `z`'s rows and keeps them where they lie. With the package check, which
  refuses the unreadable manifest, set aside: the first part holds all 18
  non-event rows, `z`'s four among them, and no other part holds one.
  Were the first part replaced by the moved rows alone, `z`'s rows would
  be gone.
- **A column's type is never lost to a rewrite.** In each layout, `v`
  written with `velocity` of one type and written again with another:
  `int` → `float`, `float` → `int`, `str` → `int`; read back through a
  package opened again, the column is of the new type (`double`,
  `int64`, `int64`) with the new values (`[60.0, …, 64.0]`, `[60, …,
  64]`), and the package check reports nothing. A part that keeps another
  manifest's rows of the old type cannot hold both: `v` and `w` written
  with `int`, then `v` with `float`, is refused in each layout and the
  package restored byte for byte. In every layout the part keeping `w`'s
  rows is rewritten with `v`'s new ones (`"per_write"` streams them into
  the write's one new part), and the refusal, made before a byte is
  written, is the one of a table holding a column in two types without an
  exact common type, naming the manifest: `The Note table cannot hold the
  column 'velocity' of the manifest 'v.tts.yaml' (double): '<part>' holds
  it as int64, and a column has one type in a table.`
- **A carried table of a governed type.** A lone manifest of `v`
  carrying a `Note` table `extra.parquet` of its own (IDs `x1`, `x2`,
  which no registry row names), read back and staged in a new package
  with `w`: `to_file` is refused in each layout. As files,
  the package check's `duplicate_table` in `package.yaml` (the carried
  table is a second local `Note` table beside `tables/Note.parquet`); as
  folders, its `unregistered_id` in `tables/Note/extra.parquet`, row 0
  (the carried file a part of the `Note` folder whose ID `x1` no event
  row names).
- **A layout is one of the three.** `Chunks(max_mb=0)`,
  `Chunks(max_mb=-1)`, `Chunks(max_mb=inf)` and `Chunks(max_mb=nan)` are
  refused (`A part's size limit is a number of mebibytes above zero, not
  0.`, the value as given; infinity is no limit a size reaches);
  `ParquetLayout` is importable from `timetoalign.alignment`; `Package(parquet_layout="folder")` and
  `Package.from_file(..., parquet_layout="folder")` are refused (`A
  package's parquet_layout is 'file', 'per_write' or Chunks(max_mb=...),
  not 'folder'.`).

---

## The Parses a MatchClaim's Nodes Name (`test_claim_parses.py`)

### What We're Validating

A MatchClaim's node names, in `parse_id`, the parse of the file it was
read from: a row of the package's Parse table, as an event row names the
parse that made it. A file may give MatchClaims and no events (a dataset's
measure or beat annotations), so the parses a bundle writes are those its
event rows name **and** those its MatchClaims' nodes name. The bundle
takes them as a timeline takes the parses of its events: given with the
claims (`add_match_claims(..., parses=)`,
`add_match_claim_field(..., parses=)`), checked before anything is added,
held once each, and answered by `AlignmentBundle.match_claim_parses`.

What would prove it works: a bundle holding no event at all, whose one
claim names two parses, writes a package whose Parse table holds exactly
those two parses, which TimeToShare's own package check
(`package_problems`, an independent implementation of the format's rules,
among them `unknown_parse` for a node) accepts, in each of the three
layouts and beside a manifest written alone (`to_file`); and the bundle
read back holds the same MatchClaim table (its nodes' `parse_id`s
included) and the same two parses, compared whole, dates included. What
would show it broken: a parse dropped on writing (the package check's
`unknown_parse`), a parse written twice or one no node names written, a
parse lost on reading back, a node naming a parse nobody gave accepted
(the package would be refused only when written, far from the cause), a
refusal that leaves half the claims added, two different parses under one
ID both accepted, a parse the bundle's events hold refused for a node
naming it, a merge (`from_bundles`) dropping its sources' claim parses.

### Fixture

- `cp_score` (`ContinuousLogicalTimeline`, quarters, fraction, length 16)
  and `cp_take` (`ContinuousPhysicalTimeline`, seconds, float, length
  10.0), no events, in the bundle `cp`.
- Two parses, built directly with fixed IDs and dates (no source file, so
  no path is rewritten on writing): `parse_beats` (parser
  `BeatAnnotations` 1) and `parse_measures` (parser `MeasureAnnotations`
  2), both dated `2026-11-30T08:00:00Z`; a third, `parse_unused`, named
  by no node.
- One synchronous MatchClaim (`MatchClaimField.from_node_columns`, seed
  0) of two CHUNK nodes: `cp_score` at 1/2 naming `parse_measures`,
  `cp_take` at 1.25 naming `parse_beats`.

### Exact Expected Values

- **Held.** `add_match_claim_field(field, parses=[beats, measures,
  unused])`: `match_claim_parses == [beats, measures]` (sorted by ID; the
  parse no node names is not held); the same through
  `add_match_claims(list(field), parses=...)`.
- **Refused at add time, nothing added.** Only `beats` given:
  `ValueError` `The MatchClaim '<id>' names the parse 'parse_measures' at
  its node 0 (timeline 'cp_score'), which the bundle neither holds nor is
  given (parses=); nothing is added.`, the claim's ID the one the seed
  mints; the table and `match_claim_parses` stay empty. The same through
  `add_match_claims`. Two different parses under the ID `parse_beats`
  given together (their dates aside): `ValueError` `parse 'parse_beats'
  is given twice, of other content`. A parse given under the ID of one
  the bundle holds with other content (its date aside): `ValueError`
  `parse 'parse_beats' is held already, of other content`, the
  registry's wording; the claim held before stays the one row.
- **A parse of the bundle's events.** A Beat added to `cp_score` with
  `parses=[measures]` (its row naming it): the claim is admitted with
  `parses=[beats]` alone, and `match_claim_parses` is `[beats, measures]`.
- **Written as a package**, in `"file"`, `"per_write"` and `Chunks()`:
  the Parse table (`tables/parses.parquet` or `tables/parses/`) holds the
  rows of exactly `beats` and `measures`, in that order;
  `package_problems` reports nothing; `Package.from_file(...).bundle(
  "cp.tts.yaml")` holds a MatchClaim table equal to the one written (node
  `parse_id`s `parse_measures`, `parse_beats`) and `match_claim_parses ==
  [beats, measures]`.
- **Written alone** (`to_file`): beside the manifest lie
  `tables/registry.parquet` (its non-event rows alone), `tables/parses.parquet` (the two
  parses) and `tables/MatchClaim.parquet`; read back, the same table and
  parses.
- **Merged.** `AlignmentBundle.from_bundles([cp])` holds the claim and
  `match_claim_parses == [beats, measures]`.

---

## A Package's Memory While It Is Built (`test_package_memory.py`)

### What We're Validating

A package of many manifests is built new: every bundle staged with
`write_bundle`, all written by one `to_file`. What a staged bundle leaves
in memory must not grow with its events: the package keeps neither the
bundle nor its tables (the registry rows, the pre-parsed content, the
MatchClaims), which wait in a staging folder on disk until `to_file`
writes them, table after table, streaming each in the order staged. And
the files must not depend on anything but the bundles: **the files
written are byte for byte the pinned ones.** (Against the writer that
held and sorted every table in memory, the streaming writer keeps every
table's rows as a set, its schema and metadata, and every manifest and
`package.yaml` byte for byte; the row order, the cuts and the part names
are what changed.)

What would show it broken: a staged bundle still reachable from the
package after its caller dropped it; Arrow memory held after staging (a
table kept beside its file on disk); a part written with other bytes or
another name than before, which a reordering, a lost or re-chunked column,
a type widened differently, or a part name minted from other bytes would
give; a staging folder left behind after the package is written, or the
files of a bundle replaced at its URL left in it.

### Fixtures

The bundles `x`, `y` and `z` of the Parquet layouts above (two roots of
300 Notes each, with the incompressible `label`), each given 300
MatchClaims pairing `<m>_t0_n<i>` with `<m>_t1_n<i>` (created by
`create_match_claims`, provenance `method="imported"` with a note of
about 200 characters naming the bundle, so that the MatchClaim table, like
the registry and the Note table, is cut under the limit).

### What proves it

- **The files are those written before.** `x`, `y`, `z` staged and
  written in `Chunks(max_mb=0.01)` (10,485 bytes), in `"per_write"` and in
  `"file"`: the SHA-256 of every file of the package, by its path, equal
  to the digests pinned literally. The digests were read once from the
  streaming writer and are compared, never recomputed, so any change of a
  byte, of a part's name, of the order or of the cuts fails, and so does
  a name or a cut that varies between runs. The Parse
  table's parts are left out: their rows state the date they were
  written. The chunked package then opened and `y` read through it and
  written back with a third root `y_t2` of 100 Notes `y_t2_n<i>` at `7 i`
  (`midi` 50; a package on disk writes at once, through the same part
  writer, rewriting the parts its rows join): again every digest pinned.
- **The package keeps no staged bundle.** A bundle staged and dropped by
  its caller is collected (`weakref.ref(bundle)()` is None after
  `gc.collect()`), while the package still writes it: the files after
  `to_file` are the pinned ones.
- **The package keeps no staged table in memory.** `pa.total_allocated_bytes()`
  read before the three bundles are built and again after they are staged
  and dropped (`gc.collect()`): the two are equal, exactly.
- **The staging folder goes with the write.** While bundles are staged,
  the staging folder holds one file per staged table of each bundle (for
  `x`: its registry rows, its Note content, its MatchClaims, so 3); `x`
  staged again at its URL leaves 3, not 6; after `to_file` the folder no
  longer exists.
- **A package dropped unwritten takes its staging folder with it.** `x`
  staged in a package that is then dropped (`del`, `gc.collect()`): the
  staging folder, which held 3 files, no longer exists. A folder left
  behind would fill the temporary directory with every build that stops
  before writing.
- **A write that fails keeps what was staged.** `x`, `y`, `z` staged, then
  `to_file` aimed at `<tmp>/blocker/package.yaml`, where `blocker` is a
  file, so the first folder of a part (`blocker/tables/registry`) cannot be made:
  `NotADirectoryError` is raised from inside the write, after the staged
  tables were read back, not by the checks made up front. The staging
  folder then still holds its 9 files (`1.arrow` … `9.arrow`, three per
  bundle), the package is still unwritten, and a retry at
  `<tmp>/good/package.yaml` writes every file with the digests pinned for
  the chunked package, after which the folder no longer exists. A write
  that consumed or removed the staged tables when it failed would lose the
  bundles: the retry would write fewer files or other bytes.

---

## A Merge Keeps Its Sources' Resources (`test_from_bundles_resources.py`)

### What We're Validating

`AlignmentBundle.from_bundles` carries every source bundle's `resources`
into the merged bundle. A resource is an element of the manifest with an
ID, and a merge renames nothing, so each resource keeps its ID and every
field as it stands, and an ID that two sources hold, or that a source's
timeline, region or group or the merged bundle holds, is refused before
anything is merged. The merge holds one table of each type — its
MatchClaim table holds every source's MatchClaims, the Projections and
Boxes lie on the timelines they travel with — and the library writes a
bundle's rows of a table type as one table, at the first entry of that
type (`test_bundle_package.py`, several resources of one type), so the
first source's entry of a table type names the merged table, under its ID
and at its URL, and a later entry of that type is not carried. What would show the feature broken: a merged
bundle without the sources' resources, a resource whose ID or any field
changed, two entries of one table type (the later one naming rows the
first one's table holds once written), a
merged table written under a new minted ID instead of the kept one, a
resource ID held twice that is not refused or is refused only once the
groups and timelines were joined, a resource lost on the way through the
file.

### Specimen

Two sources, `source_a` and `source_b`. Each holds a score timeline
(`a_score`, `b_score`: quarters, 16, the Note `n1` at 0) and a samples
timeline (`a_pcm`, `b_pcm`: 705600, the onset `o1` at 0), and one
MatchClaim `n1` ↔ `o1` given the ID `claim_a` / `claim_b`. Each names a
recording, a resource of its own type `Audio` (`a_take` naming `a_pcm`,
url `a_take.wav`, media type `audio/wav`; `b_take` likewise), which no
table reader opens and the writer never writes.

### What proves it

- **Kept with their IDs and fields, from packages.** Each source is
  written as a package (`to_file`, which names its MatchClaim table under
  a minted ID) and read back (`from_file`); the merge's `resources` equal
  `source_a`'s resources as read, in their order, followed by `b_take`
  exactly as constructed: `source_b`'s MatchClaim entry is not among them,
  while the merged MatchClaim table holds `claim_a` and `claim_b`. Both
  sources' MatchClaim entries hold one ID (each is the type `MatchClaim` at
  `tables/MatchClaim.parquet` in its own manifest, and the writer mints a table
  entry's ID from its type and URL alone), so `source_b`'s is told absent
  by its timelines (`b_pcm`, `b_score`), not by its ID. The IDs are read
  from the objects, never typed.
- **The one-table rule, for each table type** (`MatchClaim`,
  `Projection`, `Box`), on bundles built in code: `source_a` names
  `a_table` of the type and `source_b` `b_table`; the merge names exactly
  `[a_table, a_take, b_take]`. When both entries hold one ID (`table`),
  nothing is refused (the later entry is not in the merge) and the merge
  names `[source_a's table, a_take, b_take]`.
- **A shared ID is refused, nothing merged.** `source_b`'s recording given
  the ID `a_take` is refused with the message, exactly, `resource 'a_take'
  of bundle 'source_b' cannot join bundle 'merged': its id 'a_take' is
  already held by resource 'a_take' of bundle 'source_a'`. The resource
  check runs before the groups join: `source_b` also holds a group whose ID
  `source_a`'s group holds (the refusal the merge gives when it reaches
  `source_b`'s groups: `group 'pair' cannot join bundle 'merged': its id
  'pair' is already held by group 'pair'`, raised once `source_b`'s
  recording takes its own ID), and the refusal raised is the resource one. Each
  source's resources, timelines and groups are those it held before, and
  every timeline's live scopes are its source bundle and its source group
  alone. A resource ID that a timeline of another source holds (`b_take`
  renamed `a_score`) and one equal to the merged bundle's given ID (`id=
  "a_take"`) are refused each with its exact message.
- **The merged package writes and reads back.** `source_a` names its
  MatchClaim table `a_claims` at `tables/a_claims.parquet`, `source_b`
  `b_claims` at `b_claims.parquet`. The merge written with `to_file` lies
  in exactly `package.yaml` and `tables/a_claims.parquet`: the merged
  table is written at the kept entry's URL, under its ID `a_claims`,
  naming the four timelines (sorted), with the file's own size and
  SHA-256 digest and the Parquet media type, and the two recordings stand
  as constructed. `from_file` of the package reads back the same
  resources (by ID) and both MatchClaims, `claim_a` and `claim_b`.

---

## AlignmentBundle Dictionary Form and Identity (`test_bundle_dict.py`)

### What We're Validating

A bundle is its timelines and its groups. Its dictionary form is a
TimeToShare manifest: the bundle's `id` only when one was given, its `name`
and `meta`, every root timeline once (each the timeline object
`Timeline.to_dict()` writes, sorted by id), the groups as `Group` objects
naming their members by id (sorted by id), every group's member order
under `graphical.order`. MatchClaims and the support policy (a setting of the
bundle, not of the manifest) are not part of the form; claims are excluded
from every assertion here.

### What proves it

1. **Round trips that behave.** For every bundle built in the tests and the
   bundle of every alignment loader with a specimen — Parangonada (Eroica,
   five performers), Matchfile (all 22 Vienna performances), MPM (both
   specimens), IEEE 1599 (`gymnopedie`), ListenHere (the synthetic canonical
   specimen of `test_listen_here_loader.py`; the format has no corpus), TiLiA
   (Bruckner 5 scherzo), PerformancePrecision (the Chopin nocturne) and
   Rekordbox (the DJ-set specimen, skipped where absent) —
   `AlignmentBundle.from_dict(b.to_dict()).to_dict() == b.to_dict()`. The
   dictionary equality alone could hold for a reader that rebuilds the wrong
   object, so the rebuilt bundle must also answer every group's
   `get_timestamp_at` identically (value, type and unit of every cell) at the
   member's 0, a third of its length, half its length and its length, from
   every member. Claims are excluded: the MatchClaim table is not consulted. The
   rebuilt bundle must also hold exactly the same participants and the same
   group membership.
2. **Exact expected forms.** One direct construction pins the whole
   manifest in the complete form (`to_dict(minimal=False)`), which writes
   every key TimeToShare gives a default, the empty `resources`,
   `graphical.timestamps`, `graphical.matchstamps` and `graphical.elisions` included: two groups
   and an ungrouped root, a group member that is a
   child (its root is written, the child id is the member), the groups'
   given ids `g1` and `g2` (named `edition` and `roll`), no `id` (the
   bundle's id is minted, `bundle_` + 13 base-36 characters, and never
   written), no `support_policy`, and the member order as added. A bundle
   with a given id writes it; an anonymous bundle read back writes no id
   again. Where groups are minted (`as_group`), the `groups` list is in
   the order of their ids (TimeToShare's canonical order), so a test reads
   each group's id by its name and compares the list with the sorted ids.
3. **Identity.** Every id is minted at construction and never renamed. A
   bundle given `seed=5` holds `IdMinter(5).mint("bundle")`, as does a
   second bundle of that seed; two anonymous bundles built alike hold two
   ids. `as_group` names the new group, whose id is minted (with `seed=6`,
   `IdMinter(6).mint("group")`; without, another `group_` + 13 characters).
   A child added to a group brings
   its root, ungrouped; a child added ungrouped registers only its root (an
   ungrouped participant is always a root), and the round trip restores
   exactly that participant set; three loads of one TiLiA file mint one
   timeline id three times (a loader seeds from its source), and a bundle
   holding the first refuses the other two (`timeline '<id>' cannot join
   bundle '<bundle id>': its id '<id>' is already held by timeline
   '<id>'`), each keeping its id, the bundle unchanged; a timeline already in one group
   may join another (see "A Timeline in Several Groups" below: the root
   brought along with its child and grouped later joins a third group by
   `as_group`, and a pre-built group holding a grouped member is admitted);
   the registered trees share one manifest, in which every id is unique
   whatever element holds it (timelines, conversion maps, regions and
   flow-control elements alike; the other kinds are proved in
   `tests/timelines/test_manifest_ids.py`); a given timeline id held by
   another timeline (of any tree in the bundle, descendants included)
   raises `ValueError` (`timeline 'holes' cannot join bundle '<bundle id>':
   its id 'holes' is already held by timeline 'holes'`) and leaves the
   bundle unchanged. Two timelines built without an id hold two minted ids
   and join under them; a minted id held already is refused the same way,
   never minted again (two timelines built with `seed=1` hold
   `IdMinter(1).mint("clt")`; the second is refused, keeps it, and the
   bundle writes what it wrote before). A refused newcomer keeps its ids,
   its minted descendants' included; a group refused for its given id
   (`group 'g' cannot join bundle '<bundle id>': its id 'g' is already held
   by group 'g'`) leaves its member's minted id as it was. A given group id refuses a
   timeline that carries it (`timeline 'g' cannot join bundle '<bundle
   id>': its id 'g' is already held by group 'g'`); so does a *minted*
   group id, the group and its members unchanged. Groups given no id join
   under their minted ids (`group_ids` is `["g", <first>, <second>]`).
   `from_bundles` keeps every group's id (`[x, y]` as the sources hold
   them), and two sources holding one group id (each built with `seed=1`)
   are refused (`group '<id>' cannot join bundle '<merged bundle id>': its
   id '<id>' is already held by group '<id>'`), the sources
   keeping their groups. A merge locks nothing and
   changes no source: a bundle read from a manifest whose group `g` holds a
   segment line `line` (segments 4 and 2 quarters) stating `locked: false`
   and a plain `plain`, merged with a bundle of one group of `c`, gives `line`
   `False`, `plain` and `c` `False`, written `false`; stated `true`, `line`
   stays `True` and is written `true`. Either way the source bundle's `line`
   keeps its lock and the source writes exactly the manifest it wrote before
   the merge.
4. **Nesting.** A parent and its child may sit in *different* groups of one
   bundle — each group converts within itself and the child's offset relates
   them. In *one* group they are refused: `grouped_with` naming a member
   nested with the newcomer raises `ValueError` naming both ids before
   anything changes, and so does a `Group` object in `from_dict` naming both.
5. **Refusals.** `from_dict` raises `ValueError` naming the problem for a
   missing marker or required key, an empty manifest id, a timeline written
   twice, a group id written twice or equal to a timeline id, a member naming
   no timeline (`'ghost' names no timeline or virtual timeline of this
   manifest`, TimeToShare's words), a group naming one member twice (`names a member twice`; two
   groups sharing a member are no error), a group naming a parent and its
   child, a key of `graphical.order` naming no group or timeline (`'g7' names
   no group, timeline or virtual timeline of this manifest`), and a group's order that is not a
   permutation of its members. A key the library does not know is not
   refused: it is kept and written back.
6. **Styling is carried, never read.** A bundle file's `graphical` may hold
   `styles` and `rules` beside `order`; they belong to the bundle, not
   to any of its groups, and the library keeps them on
   `AlignmentBundle.styling` without interpreting them. A styling block of a
   named style, a rule setting it by name and one setting a declaration
   directly survives `from_dict` → `to_dict` equal to the input, beside the
   unchanged per-group `order`, and the rebuilt bundle's `styling` shares no
   object with the input. The direct construction writes `graphical` as
   `{"order": {...}}` alone in the minimal form (item 2), so absent styling
   is never invented. Without `order`, every group joins in `members` order.
   Any other key of `graphical` (`frame`) is kept and written back, never
   read, by the one reader serving groups and bundles. The band orders of
   `graphical.order`, keyed by a timeline's id, are carried beside the
   styling; their tests, the bundle's included, are those of "Manifests" in
   `tests/timelines/README.md`.
7. **The item order is carried exactly and refused by the format's
   words.** The entry of `graphical.order` keyed by the manifest's own id
   is the item order of the block: the groups, ungrouped roots and virtual
   timelines drawn first, in its order. `AlignmentBundle.item_order` reads
   and sets it. What proves it: a manifest `op35` with the ungrouped roots
   `first`, `second` and `third`, the group `g` of `score` and `audio`,
   and the item order `["third", "g"]` (a subset) reads to `item_order ==
   ("third", "g")`, and `to_dict` writes the entry back as the same list
   under `#op35`, every other key of `graphical.order` unchanged, both in
   the minimal and in the complete form, and `from_dict` of what it wrote
   writes the same manifest again. Set to `["second", "first"]` the
   property writes that list exactly (no completion with the unlisted
   items, no reordering); set to `None` the entry is gone from
   `graphical.order`, and a bundle without any order and without styling
   writes no `graphical`. A bundle whose id was minted refuses the setter
   with `ValueError` (its manifest carries no id, so no key could hold the
   order) and answers `None`; a string in place of a sequence is a
   `TypeError`. A manifest stating an entry that is no item (the child
   `verse` of `first`, or the grouped root `score`) is refused by
   `from_dict` with TimeToShare's refusal unchanged (`item_order`,
   `#/graphical/order/op35/1`, `'verse' is not an item of the bundle
   'op35'`), and so is `from_file` of that manifest written to disk; a
   bundle whose property names a non-item is refused the same way by
   `to_dict`. What would prove it wrong: the entry dropped or altered on a
   round trip, read as a band order of an absent timeline, completed or
   reordered on writing, kept under a minted id, or the refusal reworded.
8. **The stacks are carried byte for byte.** `graphical.stacks` lists the
   stacks of the block, lists of items drawn together in one column; the
   library reads no meaning from them and keeps them, with every other
   key of `graphical` but the orders, as the manifest's styling. What
   proves it: the manifest `op35` of item 7 with the stack `["g", "third",
   "first"]` beside its item order, written by `dumps` to a file, reads
   with `from_file`, and `dumps` of `to_dict()` is that file's text, byte
   for byte; `to_dict(minimal=False)` carries the same stack, and reading
   that back writes it again unchanged. What would prove it wrong: the
   stacks dropped, reordered, or their ids written without the `#`.

---

## Note Onsets for Matching (`test_matching.py`)

### What We're Validating

`prepare_abc_notes_for_matching` keeps one row per sounding onset of an ms3 notes table.
ms3's `tied` column is `1` where a note is tied to the following one (a tie starts),
`-1` where it is tied to by the previous one (a tie ends), `0` where both hold (a tie
continues) and empty where the note is not tied. A note sounds anew only when it is not
tied or starts a tie; the continuation and end of a tie prolong a sound already started.
The function used to keep empty and `-1` and drop `1` and `0`, so every tied sound was
matched at its last note instead of its first.

### Proof

A hand-written frame of seven notes, each with an `id`, in row order:

| id | tied | reading |
|---|---|---|
| `a` | empty | untied |
| `b` | `1` | starts a chain |
| `c` | `0` | continues it |
| `d` | `0` | continues it |
| `e` | `-1` | ends it |
| `f` | `1` | starts a two-note tie |
| `g` | `-1` | ends it |

The kept ids must be exactly `["a", "b", "f"]`, in this order and re-indexed from 0. Keeping
the old reading gives `["a", "e", "g"]`; keeping `0` gives the chain three onsets; dropping
the empty cell loses the untied note, so each wrong reading fails. The frame is tested twice,
the tie cells once as floats with `NaN` (how `pandas.read_csv` reads an ms3 TSV) and once
as nullable `Int64` with `<NA>` (how a loaded timeline's event table arrives), with the same
result. The coordinate column holds the fraction strings ms3 writes; the kept rows read
`[0.0, 1.0, 707/2 = 353.5]` exactly, and the pitch column is renamed `pitch`. The frame is
built as pandas builds it, so under pandas 3 the strings arrive in a `str` column, not an
`object` one: the conversion used to test for `object` and left every coordinate a string.

Two more runs read the tie cells as text, as a TSV read with every column as `str` holds
them: `"1"`, `"0"`, `"-1"` as in the table, and for the untied note once `""` and once
`" "`. A text cell that is empty or holds only whitespace is an empty cell, so the kept ids
are again exactly `["a", "b", "f"]` in both runs. Parsing the text as numbers alone would
refuse the whitespace cell (`pd.to_numeric` cannot parse `" "`), and the untied note would
not be kept.

A tie cell outside ms3's values is not read as anything: a frame whose cells are `1` and `2`
raises `ValueError` with exactly `Column 'tied' holds tie values other than 1, 0, -1: [2.0]`,
so an unknown value is neither kept as an onset nor dropped silently.

The kept tie start carries its own notated duration, not the length of the chain: the
function selects onsets and promises no duration.

---

### Claims from matched notes

`match_notes_by_attributes` pairs rows of two frames greedily and states one MatchClaim per
pair. A claim joins two events, so the function takes the two timelines and, per side, an
optional id column naming each row's event on its timeline; a side without one states
positions only. Beside a named side, each matched row of a position side becomes a
`Projection` of the other side's event, added to its timeline; where neither side names
events, every claim is CHUNK on both sides (its anchor holds the two positions) and no
Projection is added.

The fixture is built by hand so every expected value is read off it: a performance timeline
in samples at 44100 Hz (with `SamplesToSeconds`), events `p1` `p2` `p3` at samples 22050,
44100, 66150, and a score timeline in quarters, events `n1` `n2` `n3` at `1/2`, `1`, `3/2`.
The performance frame holds the onsets in **seconds** (0.5, 1.0, 1.5) and the pitches
`C4 D4 E4`; the score frame the onsets as the fraction strings `"1/2"`, `"1"`, `"3/2"` and
the pitches `C4 E4 D4`, so a greedy pass pairs `p1–n1`, `p2–n3`, `p3–n2` (an order that
differs from row order, so a claim built from row positions instead of matched pairs fails).

* **Both sides named** (`source_id_column="id"`, `target_id_column="id"`): exactly the
  claims `(p1, n1)`, `(p2, n3)`, `(p3, n2)`, side A the performance, each anchor at the
  sample (22050, 44100, 66150: the seconds converted through the C-Map) and the exact
  quarter (`1/2`, `3/2`, `1`, read from the strings, never through a float); no event is
  added to either timeline.
* **The score side states positions only** (no `target_id_column`): the score timeline gains
  three Projections, each its own minted ID (three distinct; the test reads them from the
  timeline, in order), at `1/2`, `3/2`, `1`, each `projection_of` naming the performance
  note it was matched to; the claims name `p1`, `p2`, `p3` with the first, second and
  third Projection.
* **Neither side names events**: every claim names `CHUNK_SENTINEL` on both sides, its
  anchor at the samples and quarters above, and neither timeline gains an event (3 each).
* **Matching again adds nothing.** The library has one projection operation (the bundle's
  `create_match_claims` and the loaders use it too), which reuses the Projection a timeline
  holds for the same event at the same position. Run twice on the same timelines, with the
  score side as positions, the second run's claims name the first run's Projections (the
  ids the timeline holds, in the same pairs) and both timelines hold as many events as
  after the first run (score 6, performance 3); with neither side named both runs' claims
  are CHUNK on both sides and neither timeline gains an event (3 and 3).
* **Refusals**, each leaving both timelines as they were: an id column naming an id the
  timeline does not hold (`KeyError`, `Pair 1: no event with id 'p9' on timeline 'dpt_1'
  or its children (3 events of its own)`); claims asked for without both timelines
  (`ValueError`). With `create_claims=False` no timeline is needed and the matched frame
  is unchanged.
* **Provenance** defaults to `Provenance(method="inferred", note="greedy sequential matching
  by pitch")`.
* **Matching before bundling.** Each timeline in a group of its own, neither side named, so
  every claim is CHUNK on both sides, made before any bundle exists; then a bundle
  takes both groups (`add_group`, one per group) and the claims (`add_match_claims`). The
  bundle holds both timelines in two groups (`[['dpt_1'], ['clt_1']]`) and the three
  claims under the ids they were made with (three distinct; joining mints nothing), each
  CHUNK on both sides, its anchor at sample 22050, 44100, 66150 and `1/2`, `3/2`, `1`.
  `get_matchstamp_at(44100, "dpt_1")` places `clt_1` at exactly `Coordinate(3/2, quarters)`,
  the anchor of the second claim.

### Matching across spellings

The library's loaders write pitch names with `♯`/`♭` (`Ms3Loader`, `EepNotesLoader`), a TSV
read with plain pandas holds ms3's ASCII names (`Eb5`). `prepare_eep_notes_for_matching` and
`prepare_abc_notes_for_matching` respell the column they compare on, so a caller matching
either kind of frame against the other loses no note with an accidental.

* **Hand-written.** A performance frame with the pitches `Eb5`, `F#4`, `C4` (ASCII, as a
  `.notes` file read with pandas) and an ms3 frame with `E♭5`, `F♯4`, `C4` (as the loader
  writes them), one staff, untied; and the reverse, ASCII on the score side. Each pairing
  matches exactly 3 notes and leaves none unmatched on either side, and the prepared `pitch`
  columns are `["E♭5", "F♯4", "C4"]` on both sides. Without the respelling only `C4` would
  match.
* **A categorical name column.** The ms3 frame's `name` column as a pandas categorical (what
  `read_parquet` gives for a dictionary-encoded column, or `read_csv(dtype="category")`)
  holding `Eb5`, `F#4`, `C4`, against the ASCII performance frame: the prepared `pitch` column
  is `["E♭5", "F♯4", "C4"]`, still categorical with the categories `C4`, `E♭5`, `F♯4`, and the
  match gives exactly 3 matched and none unmatched, as with an `object` column. A respelling
  that wrote new values into the column raises here, since a categorical refuses a value
  outside its categories.
* **The EEP recording against the score** (slow; `StringQuartetEEP_I_Normal` and
  `ABC/n04op18-4_04_unfolded.notes.tsv`, matched on `pitch` and `staff`). Three pairings
  give one count: the `EepNotesLoader` notes against the TSV read with pandas (ASCII), against
  the TSV read by `Ms3Loader` (`♯`/`♭`), and the `.notes` files read with pandas (ASCII)
  against the `Ms3Loader` notes. Each matches exactly 3741 notes, leaving 15 EEP notes and
  10 score notes unmatched, the counts of the two files matched with one spelling on both
  sides, so no pairing loses a note to its spelling.

## SUPRA Integration Tests (`test_supra_integration.py`)

### What We're Validating

The SUPRA (Stanford University Piano Roll Archive) tests validate **partial alignment** using real-world data from piano roll digitization: the musical region of the image is a child of the image at the first hole, and a bundle holding the child reaches the image through the child's exact offset.

### Data Source

| Parameter | Value | Description |
|-----------|-------|-------------|
| Roll | WM 990 | Welte-Mignon red roll, T-100 |
| DRUID | fd660zf8362 | Stanford Digital Repository ID |
| IMAGE_HEIGHT | 299,400 | Full image height in pixels |
| FIRST_HOLE | 15,343 | Pixel row of first musical hole |
| LAST_HOLE | 293,119 | Pixel row of last musical hole |
| MUSICAL_LENGTH | 277,776 | `last_hole - first_hole` |
| MUSICAL_HOLES | 30,092 | Individual hole punches |
| MUSICAL_NOTES | 8,718 | Notes after merging adjacent holes |

### Test Classes

| Class | Tests |
|-------|-------|
| `TestSUPRADataLoading` | `IIIFManifestLoader` dimensions, `ATONLoader` metadata (EXACT values) |
| `TestSUPRATimelineCreation` | Timeline lengths match loader data |
| `TestSUPRAAlignmentBundle` | Partial alignment as a child; the bundle registers the child and its root, and transfers through the offset |
| `TestSUPRAOrderIndependence` | Same alignment specifications produce same results regardless of add order |
| `TestSUPRASummary` | Bundle summary structure and determinism |

### Key Evidence

| Test | Validates |
|------|-----------|
| `test_iiif_dimensions_exact` | IIIF loader returns `width=4096, height=299400` (EXACT) |
| `test_aton_metadata_exact` | ATON loader returns EXACT counts from gold standard |
| `test_transfer_holes_to_image` | Holes coord 0 -> Image pixel 15343 (EXACT, no tolerance) |
| `test_transfer_image_to_holes` | Inverse transfer: Image 15343 -> Holes 0 (EXACT) |
| `test_three_timeline_same_partial_alignment` | The holes child grouped with MIDI transfers identically whichever is added first, and reaches the image through the offset |

### Alignment Diagram

```
DGT1 (Full Image: 0 - 299,400 px)
  |
  +-- [15,343 px] --- DGT1_holes (child; Musical Region: 0 - 277,776 px) --- [293,119 px]
                            |
                            | group: both span the same start and end
                            v
                      DLT1 (MIDI: 0 - 871,800 ticks)
```

### ZERO TOLERANCE Policy Compliance

Per the engineering standards:

1. **EXACT COUNTS REQUIRED**: All assertions use exact expected values from the gold standard
2. **NO TOLERANCE**: Boundary coordinates (0, 15343, 293119, 277776) are compared with `==`, not `pytest.approx()`
3. **DOCUMENTED ROOT CAUSE**: Interior point comparisons document why floating-point arithmetic is involved (irrational scale factors)

---

## Integration Tests

### Thoresen PoC Setup (`test_groups.py::TestGroupIntegration`)

```python
def test_thoresen_poc_setup(self):
    """
    DGT1 (2009): 5 equal segments, 4875 pixels total
    DGT2 (2010): 5 varying segments, 4328 pixels total
    Both map to 150 seconds of audio.
    """
```

This test validates that the Group infrastructure can model the Thoresen proof-of-concept discussed in the TISMIR article (https://doi.org/10.5334/tismir.296). It creates two independent groups (DGT1+audio, DGT2+audio) and verifies coordinate conversions match expected values. The `dgt1_timeline`, `dgt2_timeline`, and `audio_timeline` fixtures are provided by `conftest.py`.

**Why exact values**: The pixel counts (4875, 4328) and segment lengths come from the published Thoresen example (constants centralised in `conftest.py`). The test verifies that our implementation produces the same results described there.

### Thoresen Segment Claims (`test_anchors.py::TestClaimIntegration`)

```python
def test_thoresen_segment_claims(self):
    """Creates 5 interval MatchClaims for segment correspondence."""
    # Constants from conftest.py:
    # DGT1_SEGMENT_LENGTH = 967 (5 equal segments)
    # DGT2_SEGMENT_LENGTHS = [866, 867, 867, 864, 864]
```

This test validates that MatchClaims can represent the segment-to-segment correspondence needed for the Thoresen PoC. The `thoresen_segment_claims` fixture (defined in `conftest.py`) builds the claims from the centralised DGT1/DGT2 constants. It verifies:
- All 5 claims are intervals (not instants)
- All claims connect the same timeline pair
- Cumulative offsets are correct (first segment starts at 0, last ends at total length)

---

## MatchGraph Tests (`test_graph.py`)

### What We're Validating

The MatchGraph enforces the design principle that only synchronous claims produce graph edges, while non-synchronous claims are stored as metadata. The `extend_to_groups()` method infers edges through group membership and records each as the graph's own `InferredEdge` (the anchor, the group, the MatchClaim it traces back to), never as a MatchClaim: the extended graph's `claims` are exactly the claims it was given. The belief filter decides which claims a graph holds at all, and `filter()` holds exactly what a graph rebuilt from the claims it keeps holds.

### Local Fixtures (no conftest shadowing)

`test_graph.py` defines its own small group-test timelines with dimensions that
differ from the Thoresen fixtures in `conftest.py` (1000 px / 800 px / 100 s vs.
4835 px / 4328 px / 150 s). To avoid silently shadowing the conftest fixtures of
the same name, these local fixtures carry dimension-explicit names:

| Old (shadowed conftest) | New (local, dimension-explicit) | Used by |
|-------------------------|---------------------------------|---------|
| `dgt1_timeline` | `dgt1_1000px_timeline` | `dgt1_group` |
| `dgt2_timeline` | `dgt2_800px_timeline` | (defined for symmetry; no current user) |
| `audio_timeline` | `audio_100s_timeline` | `dgt1_group` |

Claims are built by three local helpers over the shared `match_claim`
fixture factory (`helpers.py`): `_claim` (a synchronous claim between the
fixture events `"<timeline>@<value>"`), `_nomatch` (one event, the other
side the NOMATCH sentinel) and `_conceptual`
(two section events, no anchors). A MatchGraph reads claims without their
timelines, so the timeline-free tests use dimensionless positions; every claim
touching a timeline of a group states its position on that timeline's own
axis — integer pixels on the graphical timelines (`dgt_1` at `500 pixels`,
`tl1` at `500 pixels`, `a` at `400 pixels`) — so a stamp read back holds
`Coordinate(500, pixels)` for `dgt_1`, exactly the claim's coordinate.

All coordinate assertions in this file are exact `==`: the stamp-coordinate
checks in `test_extend_creates_correct_coordinates` (50.0) and
`test_two_groups_three_inferred_edges` (250.0, 100.0, 200.0) are linear
group conversions at exactly representable ratios and carry no `pytest.approx`.

### Inferred edges

What `extend_to_groups` infers is the graph's own record, `InferredEdge`
(`anchor`, `group_id`, `source_claim`), listed by `inferred_edges` in the
order made and carried by the edge itself (edge attribute `inferred`; a
stated edge carries `claim`). It is never a MatchClaim, takes no id, and
never enters `claims`. `test_extension_infers_edges_not_claims` extends one
claim `dgt_1@500 px ↔ external@25` through the group `{dgt_1 1000 px, audio
100 s}`: the extended graph's `claims` is `[claim]` (`n_claims == 1`), the
original graph's `inferred_edges` stays empty, and the one inferred edge is
exactly `AlignmentAnchor(dgt_1 500 pixels ↔ audio 50.0 seconds)` via
`group1` from the claim object itself, each coordinate on its timeline's own
axis (an `int` pixel, a `float` second); 3 nodes, 2 edges.
`test_inferred_edge_names_its_source_claim` gives the claim the id `claim_1`
so `source_claim.id == "claim_1"` names it (an unset id would pass
vacuously) and pins the repr `InferredEdge(AlignmentAnchor(dgt_1@500 pixels
<-> audio@50 seconds) via group1, from claim_1)`. The two-group and
shared-member tests count the inferred edges (3, and 5 with their groups
`g1, g1, g2, g2, g2`) and assert the claims are still the one given.

### The belief filter

`MatchGraph(claims, believer=..., beliefs=...)` keeps exactly the claims the
belief filter keeps, and builds its nodes and edges from them alone. Five
claims at distinct positions on `tl_a`/`tl_b`, so that each of the four
states occurs: `claim_1` without provenance, `claim_2` believed `false` by
`ana`, `claim_3` believed `true` by `ana`, `claim_4` believed `false` by
`ben`, `claim_5` believed `unlikely` by `ana`. The kept ids, in order, and
`n_edges == len(kept)`, `n_nodes == 2·len(kept)`:

| believer | beliefs | kept |
|---|---|---|
| none | default / `["true"]` | all five (no believer filters nothing) |
| `ana` | default (all but `false`) | `claim_1`, `claim_3`, `claim_4`, `claim_5` (ben's belief is not hers) |
| `ana` | `["true"]` | `claim_3` |
| `ana` | `["undecided"]` | `claim_1`, `claim_4` |
| `ana` | `["unlikely"]` | `claim_5` |
| `ben` | default | `claim_1`, `claim_2`, `claim_3`, `claim_5` |
| `ben` | `["true"]` | none |
| `ben` | `["false"]` | `claim_4` |

A word that is no belief state (`["not_false"]`) is refused with `ValueError`.

### Filtering a graph by its claims

`MatchGraph.filter` takes the filter parameters every MatchClaim query takes,
under the same names and meanings as `AlignmentBundle.get_match_claims`, and
decides them through ONE implementation, `ClaimFilter.select` (the belief
filter asked once over the list, `believed` under the graph's source
bundle's `@context`, then the claim's own kind and timelines):

- `timeline_id`, `timeline_ids`, `id_pattern`: a claim with a matching
  timeline on EITHER side (any of the set, any id the pattern finds); a
  timeline the graph does not know gives no claim.
- `within`, `include_domains`, `include_units`: a claim whose BOTH
  timelines pass. Units and domains are read from the graph's source bundle
  (every timeline it knows), else from the units of the graph's anchors, so
  without a source a claim on a timeline no anchor names never passes them.
- `synchronous_only`: synchronous claims only (conceptual and NOMATCH claims
  excluded); `nomatch_only`: NOMATCH claims only (one event, the sentinel on
  the other side), never a conceptual claim.

The property that proves it is **equality with the graph rebuilt from the
kept claims**: `filter` must hold exactly what `MatchGraph(kept)` holds, and
for an extended graph what `MatchGraph(kept).extend_to_groups(...)` holds
through the same groups, the extension reaching only the timelines `within`
and the domain/unit filters admit (on top of the filters the extension was
made with); `stated_only` is the rebuilt graph not extended. Every test of
this section therefore builds the rebuilt graph by hand and compares,
through one helper `_assert_rebuilt(filtered, rebuilt)`:

1. the claims, as objects and in order (`is`, never ids: free claims may
   share or lack ids);
2. the edge sets (each edge the set of its two nodes);
3. the inferred edges in order, each by anchor, group and `source_claim`
   identity (a kept record naming a dropped claim fails here);
4. the stamps, by their rendered text (`str`), which carries every
   timeline, coordinate and `stated`/`inferred` tag.

A test that only counts nodes and edges would pass a filter that keeps the
right number of the wrong things, so each test also pins the exact claims,
the timelines and, where an extension is involved, the exact inferred
anchors, beside the comparison. The cases are chosen where a filter that
removes edges from the graph it was given (instead of rebuilding) gives a
different answer:

- `test_filter_keeps_the_believed_claims`: the nine belief cases of the
  table above, asked of `MatchGraph(claims).filter(believer=, beliefs=)`:
  the same kept ids in order, `n_edges == len(kept)`,
  `n_nodes == 2·len(kept)`, i.e. exactly the constructor's answer.
- `test_filter_drops_the_inferred_edges_of_a_disbelieved_claim`: in the
  group `{dgt_1 1000 px, audio 100 s}`, `claim_1` `dgt_1@500 px ↔
  external@25` believed `false` by `ana`, `claim_2` `dgt_1@200 px ↔
  external@10` with no belief. The extended graph holds 2 stated and 2
  inferred edges; `filter(believer="ana")` holds `[claim_2]`, 2 edges, 3
  nodes, timelines `{dgt_1, external, audio}`, one inferred edge `dgt_1@200
  pixels ↔ audio@20.0 seconds` via `group1` from `claim_2`, equal to the
  rebuilt graph.
- `test_filter_keeps_an_inferred_edge_another_kept_claim_grounds`: as
  above, but `claim_2` is `dgt_1@500 px ↔ score@7`: the node `dgt_1@500`
  is still stated, so the inferred edge to `audio@50.0` stays, now from
  `claim_2` (the extended graph's record named `claim_1`, the first claim
  naming the node); 2 edges, timelines `{dgt_1, score, audio}`.
- `test_filter_infers_again_an_anchor_a_dropped_claim_stated`: `claim_1` `dgt_1@500 px ↔ audio@50.0 s` (believed `false` by
  `ana`) states exactly the anchor the group gives, so the extended graph
  infers nothing (0 inferred edges, 2 stated). `filter(believer="ana")`
  keeps `[claim_2]` (`dgt_1@500 px ↔ external@25`), and the group infers
  `dgt_1@500 pixels ↔ audio@50.0 seconds` again, via `group1` from
  `claim_2`: 3 nodes, 2 edges, one stamp over `audio`, `dgt_1`, `external`
  — the timeline a node-removing filter loses.
- `test_inferred_edges_name_only_kept_claims`: `claim_3`
  `dgt_1@200 px ↔ external@10` (believed `false` by `ana`) and `claim_4`
  `dgt_1@200 px ↔ score@3`. The extended graph's one inferred edge names
  `claim_3`; filtered for `ana`, the same anchor `dgt_1@200 pixels ↔
  audio@20.0 seconds` names `claim_4`.
- `test_filter_keeps_an_anchor_a_kept_claim_also_states`: two claims state
  the same anchor `tl_a@1 ↔ tl_b@10`, `claim_2` without belief first,
  `claim_1` believed `false` by `ana` last. `filter(believer="ana")` keeps
  `[claim_2]`, 1 edge naming `claim_2` (`claim` the object, `claim_id ==
  "claim_2"`); the graph filtered still names `claim_1` on its own edge.
- `test_filter_by_timeline_id_ids_and_pattern`: claims `claim_1` `tl_a@100
  ↔ tl_b@50`, `claim_2` `tl_b@50 ↔ tl_c@25`. `timeline_ids={"tl_a"}` →
  `[claim_1]` (timelines `{tl_a, tl_b}`, 1 edge); `timeline_ids={"tl_a",
  "tl_b"}` → both claims (timelines `{tl_a, tl_b, tl_c}`, 2 edges, one
  stamp of three timelines); `timeline_id="tl_c"` → `[claim_2]`;
  `timeline_id="tl_x"` (unknown) → no claim, 0 nodes;
  `id_pattern=r"^tl_c$"` → `[claim_2]`; `id_pattern=r"^(?!tl_c$).*"` → both
  claims (each has a side the pattern finds); `timeline_ids={"tl_a",
  "tl_b"}` with `id_pattern=r"^tl_c$"` → `[claim_2]` (AND). Each equal to
  the rebuilt graph.
- `test_filter_within`: the same claims; `within={"tl_a", "tl_b"}` →
  `[claim_1]`, timelines `{tl_a, tl_b}`, 1 edge; `within={"tl_a"}` → no
  claim.
- `test_filter_within_on_an_extended_graph`: `dgt_1@500 px
  ↔ external@25` extended through the group. `within={"dgt_1", "audio"}` →
  no claim, 0 nodes, 0 edges, no inferred edge and no stamp (the node
  pruning kept an inferred edge nobody states); `within={"dgt_1",
  "external"}` → the claim, 2 nodes, 1 edge, no inferred edge, equal to
  `MatchGraph([claim]).extend_to_groups(groups, within={"dgt_1",
  "external"})`; `timeline_ids={"dgt_1", "audio"}` → the claim and the
  whole extended graph (3 nodes, 2 edges, one inferred edge).
- `test_filter_stated_only`: the extended graph of one claim
  `filter(stated_only=True)` → the claim, 1 edge, no `audio`, no inferred
  edge, equal to `MatchGraph([claim])`.
- `test_filter_nomatch_only`: claims `sync` (`tl_a@1 ↔ tl_b@10`),
  `nomatch_1` (`tl_a@2`, sentinel on `tl_b`, believed `false` by `ana`),
  `nomatch_2` (`tl_a@3`, sentinel on `tl_c`) and a conceptual `tl_b ↔ tl_c`
  (two events, no anchor: not a NOMATCH claim).
  `filter(nomatch_only=True)` → `[nomatch_1, nomatch_2]`, 0 nodes, 0 edges;
  with `timeline_ids={"tl_a", "tl_b"}` → `[nomatch_1, nomatch_2]` (both
  involve `tl_a`), with `within={"tl_a", "tl_b"}` → `[nomatch_1]`; with
  `believer="ana"` → `[nomatch_2]`; `filter(synchronous_only=True)` →
  `[sync]`, 1 edge; `filter()` → all four claims; `synchronous_only` with
  `nomatch_only` → `ValueError` `synchronous_only and nomatch_only are
  mutually exclusive`.
- `test_filter_timeline_ids_keeps_either_side`: `sync`
  (`tl_a@1 ↔ tl_b@10`), `nm` (`tl_c`, sentinel `tl_d`), `nm_ab` (`tl_a`,
  sentinel `tl_b`): `timeline_ids={"tl_a"}` → `[sync, nm_ab]`, the
  bundle's answer.
- `test_filter_nomatch_only_on_an_extended_graph`: `dgt_1@500 px ↔
  external@25` and a NOMATCH claim on `dgt_1@100 px` (sentinel on
  `external`), extended: `filter(nomatch_only=True)` → `[nomatch]`, 0
  edges, no inferred edge.

Domain and unit filters (`TestMatchGraphFilterByDomainAndUnit`):

- `test_filter_by_include_domains` / `test_filter_by_include_units`: one
  claim `dgt_1@500 px ↔ audio@50 s`; `include_domains={graphical}` → no
  claim, 0 nodes (the audio side fails); `include_domains={graphical,
  physical}` → the claim; `include_units={seconds}` → no claim;
  `include_units={pixels, seconds}` → the claim.
- `test_domain_and_unit_filters_read_the_source_bundle`: a bundle holding `tl_a`, `tl_b`, `tl_c` (seconds) and `tl_d`
  (pixels), claims `sync` (`tl_a@1 s ↔ tl_b@10 s`) and a NOMATCH `nm_cd`
  (`tl_c`, sentinel `tl_d`): with the bundle as source,
  `include_units={seconds}` → `[sync]`, `include_units={seconds, pixels}`
  → `[sync, nm_cd]`, `nomatch_only=True, include_domains={physical,
  graphical}` → `[nm_cd]`; the same graph without a source and
  `include_units={seconds, pixels}` → `[sync]` (no anchor names `tl_c` or
  `tl_d`, so their units are unknown to it: the documented limit).
- `test_filters_compose_without_a_source`: an extended graph of
  `dgt_1@500 px ↔ external@25` and a NOMATCH claim on `audio` (sentinel on
  `external`; `audio`'s unit known to the graph only through its inferred
  edge), no source. `filter(nomatch_only=True, include_units={seconds,
  number})`, `filter(nomatch_only=True).filter(include_units={seconds,
  number})` and the other order all give `[nm]`: a filtered graph keeps the
  units of the graph it was filtered from, so filters compose in any order.
- `test_canonical_id_filters_combine`: `timeline_ids={"tl_a", "tl_b"}`
  and `id_pattern=r"^tl_[ab]$"` over `tl_a ↔ tl_b`, `tl_b ↔ tl_c` keep both
  claims (each involves `tl_a` or `tl_b`, and each has a side the pattern
  finds); 3 nodes, 2 edges.
- `test_filter_keeps_non_synchronous_claims`: `within={"tl_a", "tl_b"}`
  keeps the synchronous and the NOMATCH claim between `tl_a` and `tl_b` and
  drops the NOMATCH claim on `tl_c`.

### A stamp renders the same in every process

`nx.connected_components` returns **sets**, and the stamp builder used to start
from whichever node came out of one first. Everything after the source was
already sorted, so the visible symptom was narrow and easy to dismiss: the
first entry of `present_timelines` moved between runs while the tail stayed
put, and two runs of the same notebook produced a four-line diff of swapped
stamp columns.

Per-process hash randomisation is the trigger, which is exactly why this
survived a green suite — a single pytest process picks one seed and every
assertion inside it agrees with itself. Determinism cannot be observed from
one run, so the tests are built around comparison:

| Test | Compares |
|---|---|
| `test_stamp_order_survives_claim_insertion_order` | The same claims added in several shuffled orders, asserting byte-identical `repr` and `present_timelines` |
| `test_stamp_order_is_the_source_then_lexical_order` | The concrete order against the retrieval spec: source first, then lexical |
| `test_stated_pairs_start_from_the_stamp_order` | The concrete orientation and order of each stamp's stated pairs against the stamp's own timeline order |
| `test_stamp_order_survives_a_changed_hash_seed` (slow) | Byte-identical output from subprocesses run under different `PYTHONHASHSEED` values |

The hash-seed test is the only one that reproduces the original defect, since
shuffling insertion order does not by itself change set iteration for the same
seed. It is slow-marked because it spawns interpreters, and it asserts equality
between runs rather than against a stored string, so it cannot rot into a
snapshot test of whatever the ordering happens to be.

The same holds for the pairs a stamp lists. A graph's edges are undirected,
and the subgraph of one component yields each edge oriented and ordered as
the component's node set iterates, so `stated_pairs` once read
`[('perf:cpt_2', 'score:clt_1'), ('score:clt_1', 'perf:cpt_1')]` under one
seed and `[('score:clt_1', 'perf:cpt_1'), ('score:clt_1', 'perf:cpt_2')]`
under another, while `repr` and `present_timelines` agreed. The fixture
that shows it is a score matched to two performances at three instants:
three stamps of three timelines and two stated edges each, which one
timeline's set of nodes can order either way. Every pair names first the
timeline the stamp lists first (the source, then lexical order), and the
pairs follow that order too.

- `test_stated_pairs_start_from_the_stamp_order`: with `source_id=
  "score:clt_1"` every stamp's `stated_pairs` is `[('score:clt_1',
  'perf:cpt_1'), ('score:clt_1', 'perf:cpt_2')]`; without a source the
  stamps' source is `perf:cpt_1` (the first timeline in lexical order) and
  the pairs are `[('perf:cpt_1', 'score:clt_1'), ('perf:cpt_2',
  'score:clt_1')]`. Pinned beside the agreement test for the same reason
  as the source-then-lexical test: an order that is stable but stable on
  the wrong thing fails here.
- The hash-seed test also prints, for this fixture without and with a
  source, each stamp's source, stated and inferred pairs and `to_dict()`,
  so a pair order that follows the seed makes its runs differ.

**Validity Rationale:** asserting that the first element equals one particular
timeline id would pass under the broken code for whichever seed the suite drew
that day. The property is that two runs agree, so the assertion has to be
between two runs. The spec-order test is the companion that pins *which*
deterministic order was chosen, so "stable but wrong" also fails.

### One spec, one map, for both stamps (`TestConversionMapChoice`)

A `TimeStamp` and a `MatchStamp` share one interface, so a `conversion_maps`
spec must choose the same map on both. The claim under test: among several
maps into one unit, `get_unit` converts through the one map the spec
enables, refuses (the timeline's ambiguity `ValueError`) when the spec
enables more than one, and finds none (`KeyError`) when it enables none.

The fixture is ONE timeline `clock` (seconds, length 100) holding two maps
into milliseconds that answer differently at every position, so the value
read names the map that produced it: `clock-ms`, a `TableMap` `[0, 100] s ->
[0, 100000] ms` (25 s → 25000 ms), and `clock-ms-offset`, a `LinearMap`
`1000·x + 5` (25 s → 25005 ms). The `TimeStamp` is `clock.get_timestamp(25.0,
conversion_maps=spec)`; the `MatchStamp` is the bundle's
`get_matchstamp_at(25.0, "clock", conversion_maps=spec)` with `clock` grouped
alone in a bundle. Each case is asserted on both stamps by one
parametrisation, so the two cannot drift apart:

| spec | `get_unit(milliseconds, format="float")` |
|---|---|
| `["clock-ms-offset"]` (selector) | `25005.0` |
| `[<the clock-ms-offset map>]` (the map object) | `25005.0` |
| `["clock-ms"]` | `25000.0` |
| `True` | `ValueError` `Timeline 'clock' has 2 conversion maps targeting 'milliseconds'; name the one you mean. Candidates: clock-ms (seconds_to_milliseconds), clock-ms-offset (seconds_to_milliseconds)` |
| `["clock-ms", "clock-ms-offset"]` | the same `ValueError` |
| `False` | `KeyError` `No eligible conversion to 'milliseconds' on stamp from 'clock'` (TimeStamp) / `... on MatchStamp` (each stamp names itself) |

The text of each stamp (`str()`) is asserted beside the value: for the three
naming cases its lines after the header are exactly the stamp's own row
(`clock 25 seconds`) and ONE conversion row (`milliseconds 25005
milliseconds`, or `25000`), the value `get_unit` returned, so the display
cannot name another map than the getter converts through.

**Validity rationale:** the two maps differ by 5 ms, so a stamp converting
through the wrong map, or through whichever was attached first, fails the
value assertion rather than passing by coincidence; and the ambiguity case
proves that naming one map is what removes the refusal, not a change that
picks a map silently. Before the fix the `MatchStamp` raised the ambiguity
for a spec naming one map.

### Key Test Classes

| Class | Tests | Purpose |
|-------|-------|---------|
| `TestMatchStamp` | 15 | Stamp construction, retrieval, filtering, dictionary round trip, renderings; `filter_by_timelines` always keeps the stamp's source, the filter selecting the others: on a stamp of `tl_a` (the source), `tl_b`, `tl_c`, a filter passing none of them (`within={"zzz"}`, `within=set()`, `id_pattern=r"^zzz$"`) gives the stamp of `tl_a` alone, source `tl_a`, no pair; `within={"tl_b"}` gives `tl_a`, `tl_b` and the pair `(tl_a, tl_b)`; on the same stamp with source `tl_c`, `within={"tl_b"}` gives `tl_b`, `tl_c` (stamp order), source `tl_c`, the pair `(tl_b, tl_c)` |
| `TestMatchGraphBasic` | 8 | Node, edge and claim counts; node and coordinate retrieval; connectivity |
| `TestMatchGraphStamps` | 4 | Instant claim → one stamp, interval claim → two, components → stamps |
| `TestMatchGraphGroupExtension` | 4 | Inferred edges, converted coordinates, `include_inferred=False` |
| `TestMatchGraphBeliefFilter` | 2 (10 cases) | The graph holds exactly the claims the belief filter keeps; a word that is no state is refused |
| `TestMatchGraphFilterByClaims` | 13 (21 cases) | `filter()` holds what the graph rebuilt from the kept claims holds, for every filter parameter (above) |
| `TestMatchGraphSerialization` | 2 | `to_dict()`/`from_dict()` counts, repr |
| `TestMatchGraphThoresenIntegration` | 3 | Thoresen segment claims: 12 nodes, 6 edges, boundary coordinates and stamps |
| `TestMatchGraphNonSynchronousClaims` | 3 | Non-synchronous claims stored as metadata, no edges created |
| `TestMatchGraphGetStamps` | 4 | `get_stamps()` returns one stamp per connected component |
| `TestMatchGraphInferredEdges` | 3 | Inferred edges: the record, its source claim, two-group connectivity; the claims stay the ones given |
| `TestExtendToSeveralGroups` | 1 | A shared member carries group extension into its other group |
| `TestMatchGraphExtendToGroupsFilters` | 6 | `within`, `id_pattern`, `include_domains`, `include_units`; `MatchLine.from_claims` forwards them |
| `TestMatchGraphFilterByDomainAndUnit` | 6 | `filter()` by domain and unit, read from the source bundle; filters composed without a source; `timeline_ids` and `id_pattern` combined; non-synchronous claims `within` |
| `TestMatchStampGroupRetrieval` | 1 | Retrieves group members with the plural key getter and `timeline_ids` |
| `TestMatchStampDeterminism` | 3 | Stamp source and entry order are the same in every process |

### Key Evidence

| Test | Validates |
|------|-----------|
| `test_non_synchronous_claims_no_edges` | A NOMATCH claim beside a synchronous one: 2 claims, 2 nodes, 1 edge |
| `test_non_synchronous_claims_accessible_via_claims` | `synchronous_claims` and `non_synchronous_claims` partition `claims`; the NOMATCH claim is the object given |
| `test_get_stamps_one_per_component` | Two disconnected claims yield two stamps of two timelines each |
| `test_extension_infers_edges_not_claims` | The extended graph holds the given claim alone and one `InferredEdge`, exact (above) |
| `test_inferred_edge_names_its_source_claim` | The inferred edge traces back to the originating claim (`claim_1`); exact repr |
| `test_graph_keeps_the_believed_claims` | The belief filter decides the graph's claims, nodes and edges (table above) |
| `test_two_groups_three_inferred_edges` | One claim between TL1∈{TL1,TL4,TL5} and TL2∈{TL2,TL6} connects 5 timelines with exact interpolated coordinates through three inferred edges, `tl1→tl4`, `tl1→tl5`, `tl2→tl6` |
| `test_within_filter` | Only the timelines `within` names appear in the extension |
| `test_include_domains_filter` | Only timelines from specified domains appear |
| `test_filter_keeps_non_synchronous_claims` | `filter(within=)` keeps the non-synchronous claims whose two timelines are in the set |
| `test_group_coordinates` | Returns group-member coordinates in the group's declared order |

### The Two-Groups Connectivity Test

```python
def test_two_groups_three_inferred_edges(self):
    # Group A = {tl1 1000px, tl4 500px, tl5 200px}, Group B = {tl2 800px, tl6 400px}
    # One claim: tl1@500px <-> tl2@400px
    # After extend_to_groups():
    #   - tl4 at 250, tl5 at 100 via Group A from tl1@500
    #   - tl6 at 200 via Group B from tl2@400
    #   - All 5 timelines connected in one component, 3 inferred edges
    stamps = extended.get_stamps()
    assert len(stamps) == 1
    assert stamps[0].n_timelines == 5
```

This is the core group-extension test: it verifies that group extension infers edges with coordinates derived from the typed group retrieval API, producing a fully connected component from a single claim.

---

## MatchLine Tests (`test_matchline.py`)

### What We're Validating

`MatchLine` is an ordered sequence of `MatchStamp` objects for a given source timeline. It is the bridge between `MatchGraph` and `WarpMap`. A MatchLine collects stamps, sorts them by source coordinate, exposes typed `AlignmentAnchor` values, and keeps the float interpolation feed private.

Claims come from the local helpers `_claim` and `_nomatch` over the shared `match_claim` fixture factory: each claim names its fixture events, dimensionless positions where no timeline is involved and integer pixels on the graphical timelines (`dgt_1`, `dgt_2`), so every anchor value read back is the value on its timeline's axis.

### Test Classes

| Class | Tests | Purpose |
|-------|-------|---------|
| `TestMatchLineBasic` | 6 | Construction, sorting, empty/single stamp, filtering of stamps missing source |
| `TestTargetTimelineIds` | 4 | `target_timeline_ids()` returns only timelines with >= 2 stamps |
| `TestGetAlignmentAnchors` | 6 | Parse of typed alignment anchors, partial stamps, error on self-target |
| `TestFromClaims` | 5 | `from_claims()` with ordering, interval claims, group extension, non-synchronous exclusion |
| `TestFromGraphs` | 6 | `from_graphs()` merging, deduplication, Hendrix M6-M9 pattern |
| `TestMatchLineSerialization` | 4 | `to_dict()`/`from_dict()` round-trip, `__repr__` |
| `TestMatchLineIntegration` | 2 | Thoresen segment claims end-to-end, group extension coordinate pairs |

### Key Evidence

| Test | Validates |
|------|-----------|
| `test_stamps_sorted_by_source_coordinate` | Stamps are auto-sorted by source coordinate even if provided out of order |
| `test_stamps_without_source_are_dropped` | Stamps missing the source timeline are silently dropped (with log warning) |
| `test_target_timeline_ids_two_or_more` | `target_timeline_ids()` excludes timelines appearing in < 2 stamps (minimum for interpolation) |
| `test_same_as_source_raises` | `get_alignment_anchors()` raises ValueError when target == source |
| `test_from_claims_with_group_extension` | `from_claims()` with group parameters adds group member coordinates: audio pairs exactly `(0, 0.0)`, `(500, 50.0)`, `(1000, 100.0)`, the source values `int` (pixels) and the audio values `float` (seconds) |
| `test_from_claims_non_synchronous_excluded` | Non-synchronous claims (NOMATCH) do not produce stamps |
| `test_from_graphs_hendrix_pattern` | Four contiguous M-box graphs merged into 5 unique source coordinates (boundary deduplication) |
| `test_from_graphs_keeps_richer_stamp` | Deduplication keeps the stamp with more timelines |
| `test_thoresen_matchline` | Thoresen segment claims give exactly six stamps, target `{dgt_2}` only, and the boundary pairs `(0, 0)`, `(967, 866)`, `(1934, 1733)`, `(2901, 2600)`, `(3868, 3464)`, `(4835, 4328)` |

### The Hendrix Pattern Test

```python
def test_from_graphs_hendrix_pattern(self):
    # 4 contiguous M-boxes, each with 2 boundary claims
    # Boundaries: 0, 100, 200, 300, 400
    # Adjacent M-boxes share boundary coordinates -> deduplicated
    graphs = [MatchGraph([...]) for i in range(4)]
    line = MatchLine.from_graphs(graphs, source_timeline_id="score")
    assert line.n_stamps == 5  # 5 unique coordinates
    assert line.source_coordinates == [0.0, 100.0, 200.0, 300.0, 400.0]
```

This validates the Hendrix M6-M9 use case from the conceptual model: multiple MatchGraphs representing contiguous subsections can be merged into a single ordered MatchLine for WarpMap generation.

## `.match` export: `write_match_file` (`test_matchline_save_as.py::TestWriteMatchFile`)

`MatchLine.save_as` writes a `.match` file through the module function
`write_match_file(filepath, match_line, context)`, which reads each stamp's
coordinates as floats. The function is documented as taking a `MatchLine`,
and it used to read a float accessor only the private view `save_as`
wrapped the line in, so called with a `MatchLine` as documented it raised
`AttributeError`. It now wraps the line itself and `save_as` passes the
line. What proves it: the direct call, given the line as `save_as` is
given it, writes byte for byte the file `save_as` writes, once without a
context (placeholder notes from the coordinates) and once with the rich
`sample_context`; and the direct file holds the two `snote(...)-note(...)`
lines of the two stamps, so two equal broken files cannot pass.

---

## A Timeline in Several Groups (`test_bundle.py::TestSeveralGroups`, `test_bundle_dict.py`, `test_graph.py::TestExtendToSeveralGroups`)

### What We're Validating

Group membership is a directed acyclic graph, not a partition: one timeline
object may be a member of several groups of a bundle. The groups are the only
statement of membership; `AlignmentBundle.timeline_to_groups` is read from
them, so no second record can disagree with them. Every consumer of
membership — transfer, the matchstamp closure, commensurability, group
extension of a `MatchGraph`, the grouped forms of `MatchStamp.to_dict`, the
diagram and the manifest — must treat a shared member as a member of each of
its groups.

### Specimen

Four quarters timelines with exact lengths, so every expected value is a
ratio: `t` (12), `a` (8), `u` (6), `b` (9). Group `g1` holds `t`, `a`, `u`;
group `g2` holds `t`, `u`, `b`. `t` and `u` share both groups; `a` lies in
`g1` only and `b` in `g2` only. The query position on `u` and on `a` is
`1/3`, chosen so that every converted coordinate is a non-integer ratio and a
float detour would show.

### What proves it

1. **One membership, read from the groups.** `timeline_to_groups` is exactly
   `{"t": ("g1", "g2"), "a": ("g1",), "u": ("g1", "g2"), "b": ("g2",)}`
   (group ids sorted); `get_groups_for_timeline("t")` returns the two group
   objects `g1`, `g2` in that order; the singular `get_group_for_timeline`
   answers `g1` for `a` and refuses `t` with the exact message
   `Timeline 't' is a member of several groups ['g1', 'g2']; use
   get_groups_for_timeline` rather than picking one. Removing `t` from `g1`
   (`TimelineGroup.remove_timeline`) leaves `("g2",)`, and from `g2` too
   leaves `t` out of the lookup while it stays registered — and the diagram
   then lists it as standalone. No stale record is possible because there is
   no record to go stale; these assertions are what would catch one.
2. **Within a group, any shared group answers alike, and the first by id is
   used.** From `u` at `1/3`, the matchstamp holds `t` at exactly `2/3`, `a`
   at `4/9` and `b` at `1/2`; the `t` value equals `g1.get_coordinate_at`
   from `u` at `1/3` alone, and `transfer` returns its float, `2/3` as a
   float. Two co-extensive groups cannot disagree, so the choice of group is
   unobservable through results; it is pinned on the private lookup instead:
   the group `u` and `t` share is `g1`, also when `g2` was added to the
   bundle first.
3. **A shared member carries a position from one group to the other.** From
   `a` at `1/3` the matchstamp holds `t` at `1/2`, `u` at `1/4` and `b` at
   `3/8` (`1/3 · 9/8`, through `t` or `u`, both exact); `transfer` from `a`
   to `b` returns `0.375`; `are_commensurable("a", "b")` is true. The control
   is the same topology without a shared member (`g1` = `a`, `x`; `g2` =
   `b`, `y`): the stamp from `a` holds only `a` and `x`, `transfer` returns
   `None` and `are_commensurable` is false — so it is the shared member, not
   group membership as such, that connects the groups.
4. **`grouped_with` never guesses.** Grouping a newcomer with `t` raises
   `ValueError` with exactly `Cannot group with 't': it is a member of several
   groups ['g1', 'g2'], so the group to join is ambiguous` and leaves the
   bundle's manifest and timelines unchanged; grouping it with `a` joins `g1`
   only. A grouped timeline joins a further group: `a` with
   `as_group="solo"` becomes `("g1", "group_1")`. A member is still refused
   a second place in one group: grouping `t` with `a` (both in `g1`) raises
   `Timeline 't' already in group 'g1'`.
5. **Grouped stamp forms list a shared member under each group.**
   `MatchStamp.to_dict(format="nested")` of the stamp from `u` has exactly
   the keys `g1` and `g2`, with `t (quarters)` and `u (quarters)` under both,
   `a (quarters)` under `g1` only and `b (quarters)` under `g2` only;
   `format="prefix"` writes `g1/t (quarters)` and `g2/t (quarters)`.
6. **The diagram lists a shared member under each group** (its rendered
   name occurs once per group) and lists no standalone section while every
   timeline is grouped. `summary()` writes each timeline's `"groups"`, the
   sorted list of its group ids: `["g1", "g2"]` for `t` and `u`, `["g1"]`
   for `a`, `["g2"]` for `b`, and `[]` for a standalone `s`; no singular
   `"group"` key remains.
7. **Manifest round trip** (`test_bundle_dict.py`). The bundle writes the
   groups `g1` with members `["a", "t", "u"]` and `g2` with
   `["b", "t", "u"]` (members are written sorted), their orders
   `["t", "a", "u"]` and `["t", "u", "b"]` under `graphical.order`, and
   every root once; read back, complete and `minimal=True` alike, it writes
   the identical dictionary, answers every group's cross-sections identically,
   has the same `timeline_to_groups`, and holds ONE object for `t`: the
   bundle's `t`, `g1`'s `t` and `g2`'s `t` are the same object, so the
   reader restores a shared member, not two copies of it.
8. **Group extension of a `MatchGraph` follows a shared member**
   (`test_graph.py`). The same topology in pixels (`t` 1200, `a` 800, `u`
   600, `b` 900) and one claim `a@400 ↔ e@100` (`a` at 400 integer
   pixels, its axis; `e` in no group),
   extended through `{g1, g2}`, yield one stamp over exactly `a`, `e`, `t`,
   `u`, `b`, with `t` at `600.0`, `u` at `300.0` and `b` at `450.0` — `b` is
   only reachable by extending the coordinates `g1` gave `t` and `u` through
   their second group — and exactly five inferred edges (`a`–`t`, `a`–`u`
   through `g1`; `t`–`u`, `t`–`b` and `u`–`b` through `g2`). A node reached
   through a group is not extended through that same group again, so the
   single-group expectations of the existing extension tests (node, edge and
   inferred-edge counts) are unchanged.

---

## AlignmentBundle Tests (`test_bundle.py`)

### What We're Validating

An `AlignmentBundle` holds its timelines, its groups and ONE MatchClaim table
(`match_claim_table`, a `MatchClaimField`). Every reader of the claims —
`get_match_claims`, the matchstamp getters, `transfer`, `are_commensurable`,
`get_matchstamp_table` — reads the rows of that table the belief filter keeps.
Cross-group transfer runs MatchClaim → MatchLine → WarpMap; the bundle builds
these lazily on first use and caches them until the table changes.

### Strategy

- **Claims on the timelines' own axes.** Every fixture claim names an event on
  each side (the fixture events `"<timeline>@<value>"` of
  `helpers.match_claim`) and states each coordinate in its timeline's unit and
  declared number type. The plain `Timeline` fixtures count seconds as floats,
  so `_make_linear_claims` states float seconds: score 0, 50, 100, 150, 200
  matches audio 0, 25, 50, 75, 100 (`audio = score · 0.5`). The bundle
  converts nothing when it reads, so every expected value is a claimed value
  or a linear interpolation between two claimed values, derived by hand.
- **Entry is checked, and atomic.** A claim naming a timeline the bundle does
  not hold raises `KeyError`; a coordinate off its timeline's axis — another
  unit (quarters on a seconds timeline) or another number type (a Fraction of
  seconds on a float axis) — raises `ValueError` naming the row and both axes.
  A valid claim given before the refused one in the same call is not added
  either: the table stays empty. A position in another unit enters only
  through `create_match_claims`, converted through the timeline's C-Map when
  the claim is made; the test pins the converted value exactly.
- **`create_match_claims` checks every pair before it adds a Projection.**
  A call whose first pair projects a position and whose second names an
  event id no timeline holds (`KeyError`), or states a dict with no `start`
  (`ValueError`), leaves the timelines without a Projection and the table
  empty: the evidence is the number of events, not the message alone.
- **A second call reuses every Projection.** The same pairs made twice — the
  held onset `o1` (audio 5.0) against score 10.0, and audio 20.0 against
  score 40.0 — name the same Projections both times (one on the score
  standing for `o1`, one on the score and one on the audio standing for no
  event, each found by its claim), and the audio and score timelines hold
  as many events after the second call as after the first (2 each); the
  claims are new statements (four different ids).
- **A position's source goes into its Projection.** A side stating a
  position may name where a source file states it (`locator`,
  `parse_id`), as an event row does. `score` holds `s1`, added with
  the locator `row=0, key=s1` (two steps, `row` and `key`) and the parse
  `parse_maps`, so its family holds that parse; `audio` holds `o1`. The
  pair `o1` ↔ score 10.0 located `row=3, key=o1` in `parse_maps` adds a
  Projection whose registry row holds exactly that locator and parse ID
  (`score`'s registry rows, in order: `(s1, row=0, key=s1, parse_maps)`,
  `(<the Projection>, row=3, key=o1, parse_maps)`). The same pair located
  `row=4, key=o1` names the same Projection and leaves the registry rows as
  they were: a Projection reused keeps its own locator. A call whose first
  pair would add a Projection on `score` and whose second names a
  parse `audio`'s family does not hold (`parse_x`) is refused
  before anything is added, the message asserted whole (`A side on
  timeline 'audio' names the parse 'parse_x' for its Projection,
  which is neither given (parses=) nor held by the timeline's family;
  nothing is added.`): `score` still holds 2 events, `audio` 1, the
  MatchClaim table 2 claims.
- **Equality includes the claims.** Two bundles built alike, each after
  `reset_content_minters()` so that their groups and MatchClaims mint the
  same ids, are equal; one
  claim more in one of them, or one claim's provenance differing (a belief
  added), makes them unequal; querying one of them (its caches filled)
  changes nothing.
- **One table.** Claims added one by one and the rows of a `MatchClaimField`
  join the same table: a claim read back equals the one added (another
  object, recording the bundle), every id is kept: the bundle mints none, a
  claim or a field holding its ids from construction.
- **The belief filter decides what is read.** One claim per belief state
  (`held`, believed true; `doubted`, believed false; `unstated`, no
  belief; speaking ids given), with the false claim at a value
  (audio 60) the other two would never give (they interpolate to 50): which
  value a stamp holds shows which claims were read.
- **Actors compare as IRIs under the bundle's `@context`.** The same three
  claims with ana named by her full IRI `https://example.org/people/ana`,
  in a bundle declaring the prefix `people` for `https://example.org/people/`:
  a believer given compactly (`people:ana`) must select exactly what the full
  IRI selects, and a belief recorded compactly must be found by the full
  IRI, through every consumer of the filter — the table's one point
  (`get_match_claims`, the matchstamp getters), the list form given claims
  (`get_matchstamps(claims=...)`), `ClaimFilter.matches_claim` (a claim
  read from the bundle; a free copy has no bundle, hence no prefix) and a
  `MatchGraph` built with the bundle as its `source`. Before the prefix is
  declared `people:ana` names nobody and keeps all three; declaring it
  afterwards changes the answer, which proves the filtered table is not
  served from a cache made under the old context.
- **Private state only where nothing observable exists.** The cache tests
  count the work the cache saves (calls of `WarpMap.from_match_line`,
  through `monkeypatch`) and never read the cache; the ambiguity test places
  a MatchLine in the bundle's MatchLine cache, because MatchClaims cannot
  state the ambiguous line it needs.
- **Counts and derivations, never ranges or clocks.** A scale claim is
  proved by counted work: `MatchClaimField.from_columns` over 100,000 rows
  constructs no `MatchClaim` and no `AlignmentAnchor`, with no wall-clock
  threshold. A count proves this only if every way of building a pydantic
  model passes the counter, and `__init__` is not such a point:
  `model_validate` (behind both classes' `from_dict`) and `model_construct`
  build an instance without calling it. Every validating construction
  (`__init__`, `model_validate`, `model_validate_json`, `model_validate_strings`)
  runs the class's `__pydantic_validator__`, so the test replaces that
  validator on both classes by one counting each call, and counts
  `model_construct`, the one path that validates nothing. Two controls prove
  the counter sees what it guards: each of those five paths, called once on
  `AlignmentAnchor`, is counted once, and `MatchClaim.from_dict` of an
  instant MatchClaim counts its one `AlignmentAnchor` and one `MatchClaim`; and on the field the count stays empty through
  `from_columns` and `len`, then reading one row back (`field[50_000]`, the
  library's own row-to-object path) counts exactly one `AlignmentAnchor` and
  one `MatchClaim`. Copying an existing claim (`model_copy`, `copy`) builds
  nothing from a row and is not counted. Thoresen's
  H′ is `967 + 378/867 · 967 = 1203915/867` and `967 + 517/867 · 967 =
  1338328/867` (segment 2 of DGT1 spans `[967, 1934)`), computed in
  `Fraction`; its WarpMap transfer is the nearest pixel, 1389. A match file
  written back from the Chopin p01 context holds the original's eight
  `info(...)` lines exactly; the rich export of a context stating every
  field writes the format's version line, the five names and the two clock
  lines, in that order.

### Key Evidence

| Class | Tests | Validates |
|-------|-------|-----------|
| `TestCrossGroupTransfer` | 12 | score 100 → audio 50, 0 → 0, 200 → 100; 75 → 37.5 (25 + (75 − 50)/(100 − 50) · 25); audio 50 → score 100; image 200 → audio 50 (200/400 · 200 = 100 within the score group, then 100 · 0.5); score 100 → midi 50 through the recording group; no claims → `None`; a NOMATCH claim (no anchors) → `None`; one claim resolves its anchor (100 → 50) and nothing between (75 → `None`); `transfer_interval(50, 150)` → `(25, 75)`; a MatchLine whose source 50 has two targets makes `transfer` raise `ValueError` naming the source timeline and `get_matchstamp_at()` |
| `TestGetMatchstampAtCrossGroup` | 7 | the stamp at score 100 holds score 100 and image 200 (seconds) in the source group and audio 50 in the target group; at 75 its inferred edges are exactly `(score, image)`, `(score, audio)`, `(audio, midi)`; a graph the bundle caches gives score 50 / audio 25 with the timelines' units; nested format keys the ids of the score's and the audio's groups; prefix keys exactly `<score group>/image (seconds)` and `<score group>/score (seconds)` (the stamp holds every member of the source group); without claims the source group only |
| `TestCommensurabilityWithClaims` | 4 | claims make score–audio and image–audio commensurable; without claims, or with a NOMATCH claim only, they are not |
| `TestCacheInvalidation` | 4 | the first transfer score → audio builds exactly one WarpMap (target `audio`) and answers 25; a second transfer answers 25 and builds none; after a new claim the next transfer builds one more; the rebuilt map gives score 100 → audio 50 and reaches the new anchor, 125 → 62.5 (50 + 25/50 · 25) |
| `TestAddMatchClaims` | 7 | chaining; three claims are three rows under the claims' own ids, read back equal to the claims added and recording the bundle; a fourth call adds one row, the four ids in order of arrival; a claim on `score` and an unknown timeline, which does not belong to the bundle (`The MatchClaim '<id>' on the timelines ['score', 'ghost'] does not belong to this bundle, which holds ['score'] of them`), a claim on `score`, `audio` and an unknown timeline, which belongs but has a node on a timeline the bundle (outside a package) does not hold (`MatchClaims have nodes on the timelines ['ghost'], which this bundle does not hold (the first: '<id>'). Available timelines: `) and an off-axis coordinate (`Row 1 start_anchor.coordinate_b is in quarters (fraction)` / `in seconds (fraction)`, `but timeline 'audio' counts in seconds (float)`) are refused with nothing added |
| `TestCreateMatchClaims` | 13 | an event ID names an event of the timeline or of a descendant, which never hold one ID twice (event IDs are unique among a root timeline and its descendants, and a timeline has one parent): on `score` (quarters, 8) with children `c` at 0 and `d` at 4 (length 4 each), `c` holding `n1` at 1, `d` holding `n2` at 1 and `n3` at 2, the pair `n3` ↔ audio `o1` makes one claim at score 6 (the descendant's event, at `score`'s coordinate); `n1` added to `d` is refused (`Event id 'n1' is already held by an event of timeline 'c', so it cannot join timeline 'd': event ids are unique among a root timeline and its descendants`), and `n1` on `score` and on `c` both resolve to `c`'s event at 1; the timeline's own event answers for its ID: with `s1` added to `score` itself (at 3), `s1` on `score` resolves at 3, `n3` on `d` to `d`'s at 2 and on `score` at 6; one level deeper (`score` (quarters, 8) ⊃ `c` (offset 2, length 4) ⊃ `g` (offset 1 in `c`, length 2)), where `c` reports its own events beside a descendant's: with `score` holding `n1` at 7, `c` `n2` at 1 and `g` `x9` at 1, `n1` on `score` resolves to `score`'s own event at 7 (a holder read from a null `source_timeline` alone would take `c`'s row for `score`'s), `x9` on `score` at 4; `n1` held by `c` and added to `g` is refused with the same message naming `c` and `g`, nothing added; a second call with the same pairs names the same Projection and adds no event (audio `o1` alone, score one Projection of `o1`, before and after; the pair of two positions is CHUNK on both sides, no Projection), its claims two new ids; a pair naming an unknown event id (`Pair 1: no event with id 'nope' on timeline 'audio' or its children (0 events of its own)`) and a dict without `start` (`Pair 1: the side on timeline 'audio' names no event of it and states no 'start': ...`) after a projected pair add nothing; the provenance given lands on the claim made and on the claim read back; `agent`, `agent_identifier` and `decision_criteria` are refused (`TypeError`), nothing added; a seconds position projected onto a samples timeline (C-Map samples → seconds at 1/44100): 2.0 s is sample 88200, so the claim between the note `o1` (2.5 s) and the Projection it made stores `Coordinate(88200, samples)` with an `int` value, read back equal, and the Projection's `projection_of` is `{"timeline_id": "performance", "event_id": "o1"}` |
| `TestBeliefFilter` | 2 | `held` (0 → 0, ana true), `doubted` (100 → 60, ana false), `unstated` (200 → 100, no belief). `get_match_claims`: no believer → all three; `believer="ana"` → `held`, `unstated`; `beliefs=["true"]` → `held`; `["undecided"]` → `unstated`; `["true", "false"]` → `held`, `doubted`. `get_matchstamp_at(100, "score")`: no believer → `doubted`'s anchor, audio and midi 60.0, not interpolated; ana → interpolated between `held` and `unstated`, audio and midi 50.0; ana, `["true"]` → one claim cannot interpolate: score 100 and image 200 alone |
| `TestBeliefFilterIris` | 6 | the three claims with ana's full IRI, prefix `people` declared: `believer="people:ana"` and the full IRI both → `held`, `unstated`, with `["true"]` → `held`; beliefs recorded as `people:ana`, believer the full IRI → `held`, `unstated`; `get_matchstamp_at(100, "score", believer="people:ana")` interpolated, audio and midi 50.0; `get_matchstamps(claims=all three, believer="people:ana")` → two stamps, at score 0.0 and 200.0; `ClaimFilter(believer="people:ana").matches_claim` → `[True, False, True]` on the bundle's claims, `True` on a free copy of `doubted`; `MatchGraph(all three, believer="people:ana", source=bundle)` holds `held`, `unstated`; before the declaration `people:ana` keeps all three, after it `held`, `unstated` |
| `TestAddMatchClaimField` | 6 | chaining; the five rows join the table under the five different ids the field minted when built, equal to the field's claims; two `from_columns` fields of equal rows join one bundle under ten different ids, in order of arrival; score 100 → audio 50 exactly; score 123.456 interpolates to audio and midi 61.728 (50 + 23.456 / 2) and image 246.912, flagged interpolated; a claim added after the field keeps its id, read as the sixth, and score 175 answers audio 87.5 exactly |
| `TestBundleEquality` | 3 | two bundles built alike over the same timelines are equal, also after one of them was queried (`transfer` 75 → 37.5 fills its caches); one claim more, or a belief added to one claim's provenance, makes them unequal |
| `TestBundleClaimFilters` | 7 | (`score` quarters as Fractions, `audio` and `other` seconds as floats; one claim at the origins per pair) `timeline_id="score"` → the first two; `timeline_ids={"audio"}` and `id_pattern="^audio$"` → the first and third; `between=("score", "audio")` → the first; `include_units={seconds}` → the third only (both its timelines count seconds), `{pixels}` → none; `within={"score", "audio"}` → the first alone (both its timelines in the set; `timeline_ids` of the same set keeps all three, each has a side in it), on `get_match_claims` and `get_claim_field` alike, and `within` meets `include_units={seconds}` (`within={"score", "audio"}` with it → none, `within={"audio", "other"}` with it → the third); a stamp filtered with `within={"score", "audio"}` holds exactly score `0` (quarters, Fraction) and audio `0.0` (seconds), and the stamp getters take no `timeline_ids` (`TypeError`): one name, one meaning. **The queried timeline is always kept; the narrowing selects the others** (`within`, `id_pattern`, `include_domains`, `include_units` alike): a narrowing passing none of the others (`within={"zzz"}`, `within=set()`, `include_units={pixels}`) gives the stamp of `score` alone (score `0`, quarters, Fraction; source `score`; no pair) on `get_matchstamp_at`, on both stamps of `get_matchstamps_at([0.0, 0.0])` and on the dispatcher `get_matchstamp`. On a warped fixture (`score` quarters, `audio` and `other` seconds, each its own group; claims `score` 0 ↔ 0.0 and 4 ↔ 2.0 on `audio`, 0 ↔ 0.0 and 4 ↔ 4.0 on `other`), `get_matchstamp_at(1, "score", within={"audio"})` has source `score` and holds exactly score `1` (Fraction) and audio `0.5`; its Interval form, `Interval(0, 1)` in quarters, is a `MatchIntervalStamp` with source `score`, the query's interval, and endpoint stamps holding exactly score `0`, audio `0.0` and score `1`, audio `0.5` (the form that raised `KeyError` when `within` dropped the queried timeline). A table's `within` stays a projection of its columns: `get_matchstamp_table([0, 1], "score", within={"audio"})` has the one column `audio`, its dataframe `audio (seconds)` `[0.0, 0.5]` |
| `TestAddGroup` | 3 | a pre-built group with its timelines; a duplicate group id refused; cross-group transfer through added groups (100 → 50) |
| `TestSeveralGroups` | 11 | a timeline in several groups (see "A Timeline in Several Groups") |
| Creation, timelines, groups, within-group transfer, a part as a child, order independence, commensurability, chaining | 32 | ids and names, registration and lookup, `grouped_with`/`as_group`, a child joining with its root (section 0 s = reference 25 s, section 100 s = reference 125 s), linear transfer within a group (tl1 50 → tl2 100), exact ratios within a group (1/3 of 3 quarters → 7/9 of 7), results independent of the order timelines are added |

### Lazy WarpMap cache

The bundle caches MatchLines per (belief filter, source timeline) and
WarpMaps per (belief filter, source timeline, target timeline), negative
results included. Every change of the MatchClaim table clears both, with
the MatchGraphs and the belief-filtered views of the table.

### Unexpected errors propagate (`TestUnexpectedErrorsPropagate`)

Two places read a failure of what they call as a negative answer, and may
only do so for the failures that mean it:

- a MatchLine is built from the MatchClaims naming its source, which were
  checked when they joined the bundle, so building it has no failure that
  means "no line" (a source no MatchClaim names has none, and that is decided
  before building). A `MatchLine.from_claims` replaced by one raising
  `RuntimeError("boom")` makes `transfer(50.0, "score", "audio")` raise it
  from `_get_or_build_match_line`;
  with the builder restored the same call answers `25.0`, so the failure was
  not cached as "no line" (the cache itself is private and not read).
- a conversion column of `get_matchstamp_table` holds a null where the map
  does not reach the row (its `ValueError`: outside its domain, or a value
  the target unit refuses). A `TableMap._evaluate` replaced by one raising
  `RuntimeError("boom")` makes `get_matchstamp_table([25.0], "clock",
  conversion_maps=True)` raise it from `_assemble_matchstamp_table` (the
  traceback names the frame, so the error is not one raised elsewhere).
  The documented case keeps its null: a seconds→milliseconds `TableMap`
  over `[0, 50]` with `extrapolate="error"` on a 100-second `clock` gives
  the rows `25.0` and `75.0` the cells `25000.0` and null.

The other six catches of the bundle's transfer paths take the same
narrowing (`ValueError`, and `KeyError` where a group conversion names a
member). Each is pinned twice: a callee replaced by one raising
`RuntimeError("boom")` makes the public call raise it, from the frame and
the statement of that catch (the traceback entry's statement is compared,
so the error cannot have come through a neighbouring catch); and the
documented error still gives the documented answer, with exact values that
differ from the answer without the error, so the test sees which way the
call went. The fixtures are the two groups of the cross-group tests
(`score` 200 and `image` 400 in one group, `audio` and `midi` 100 in the
other), with the claims named per case (`a ↔ b ×r`: `a` at 0, 50, 100
matches `b` at 0, 50·r, 100·r), and a third member where a case needs a
next one to fall back on (`image2` 400 beside `score`, `audio2` 100 beside
`audio`):

- `transfer`, the direct WarpMap (`score ↔ audio ×0.5`): `boom` from
  `WarpMap._interpolate_float` propagates from
  `return warp._interpolate_float(coord)`; a `ValueError` there answers
  `None` (no other path is tried), where `transfer(60.0, "score",
  "audio")` answers `30.0` without it.
- `transfer`, through a member of the source's group (`image ↔ audio
  ×0.5`, `image2 ↔ audio ×0.2`, so `score` has no WarpMap of its own):
  `boom` from `_interpolate_float` propagates from
  `return warp._interpolate_float(intermediate.value)`; the group refusing
  the conversion to `image` (`KeyError` and `ValueError` each) skips it, so
  `transfer(50.0, "score", "audio")` answers `20.0` through `image2`
  (`score` 50 → `image2` 100 → `audio` 20) where it answers `50.0` through
  `image` without it.
- `transfer`, through a member of the target's group (`image ↔ audio
  ×0.5`, `image ↔ audio2 ×0.2`; `transfer(50.0, "image", "midi")`, no
  WarpMap names `midi` or starts at `score`/`image2`): `boom` from
  `_interpolate_float` propagates from
  `warped = warp._interpolate_float(coord)`; the group refusing the
  conversion from `audio` (`KeyError` and `ValueError` each) skips it, so
  the answer is `10.0` through `audio2` where it is `25.0` through `audio`.
- the matchstamp closure's group conversion (`_get_group_timestamp`, no
  claims): `boom` from `TimelineGroup.get_timestamp_at` propagates from
  `ts = group.get_timestamp_at(`; a position outside the member (`300.0`
  on `score`, length 200: the group's own `ValueError`) and a `KeyError`
  from the group at `50.0` each give the stamp of `score` alone
  (`{"score": 300.0}`, `{"score": 50.0}`), where `50.0` reaches
  `image` `100.0` without the error.
- the closure's WarpMap into another group, directly (`_transfer_to_group`;
  `score ↔ audio ×0.5`, `score ↔ midi ×0.2`; `get_matchstamp_at(60.0,
  "score")`, not on an anchor): `boom` from
  `AlignmentBundle._transfer_coordinate` propagates from the statement
  passing `coordinate`; a `ValueError` for `audio` skips it, so `midi` is
  reached by its own WarpMap (`12.0`) and `audio` through the group
  (`12.0`), where both are `30.0` without it.
- the same, through a member of the source's group (`image ↔ audio ×0.5`,
  `image ↔ midi ×0.2`; `get_matchstamp_at(40.0, "score")`, `score` 40 is
  `image` 80, inside the claims' span `[0, 100]` on `image`, so no support
  policy decides): `boom` from `_transfer_coordinate` propagates from the
  statement passing `float(intermediate.value)`; a `ValueError` for
  `audio` skips it, so `midi` and `audio` read `16.0`, where both are
  `40.0` without it.

### `get_matchstamp_table` Conversion Columns

`get_matchstamp_table` accepts a keyword-only `conversion_maps` spec
and represents every timeline column as an `IdCoordinateField`. Numeric
conversion columns are `CoordinateField` values with the converted unit and
canonical number-type metadata; tests materialize their exact scalar values
through those semantic fields rather than comparing raw Arrow floats.
(default `False`, the opt-in default shared by every
matchstamp getter). When given, `_assemble_matchstamp_table` adds one
derived column per (timeline, enabled unit-conversion map) after the
timeline columns already in the table — **numeric unit conversions only**
(a map's `target_unit` must be set); label/structured maps surface in
`MatchStamp` display but never become table columns. A derived column's
name is the map's target-unit name, qualified `"<timeline_id>:<unit>"`
when two timelines would otherwise produce the same unit name — the same
collision rule `TimeStamp`/`MatchStamp` display uses.

Fixture: a single `clock` timeline (length 100 seconds, `uid="clock"`,
`as_group="clock-group"`) carrying the two exact-value `TableMap`s from
`test_stamp_interface.py` — seconds→milliseconds (`[0,100]->[0,100000]`)
and seconds→frames (`[0,100]->[0,5000]`).

| Test | Validates |
|------|-----------|
| `test_matchstamp_table_adds_conversion_columns` | `get_matchstamp_table(coordinates=[25.0], timeline_id="clock", conversion_maps=True)` returns columns `{"clock", "milliseconds", "frames"}`, one row, with exact values `clock=25.0`, `milliseconds=25000.0`, `frames=1250.0` |
| `test_matchstamp_table_no_conversion_columns_by_default` | Omitting `conversion_maps` yields `column_names == ["clock"]` — no derived columns |
| `test_matchstamp_table_conversion_column_collision_qualified` | Two timelines in different groups, each with its own seconds→milliseconds map, linked by one cross-group synchronous claim at 25 seconds: the table has one row (the claim's one anchor) and qualifies both derived columns as `"<timeline_id>:milliseconds"`, each `25000.0`, rather than colliding on a bare `"milliseconds"` |

### Coordinate-Type Parity (raw / Coordinate / IdCoordinate)

Every coordinate-accepting query method must accept a raw `int`/`float`/
`Fraction`, a `Coordinate`, or an `IdCoordinate` and resolve all three to the
same result when their units are native to the receiving timeline. A
unit-qualified coordinate is resolved through that timeline before graph or
group lookup: a C-Map may convert an afforded unit, while an unafforded unit
raises `ValueError`. For methods that pair a coordinate with the id of the
timeline it lives on (`get_matchstamp_at`, `get_timestamp_at`), an
`IdCoordinate` supplies that id, so the `timeline_id` argument becomes
optional; passing a non-Id coordinate without an explicit `timeline_id` is an
error. An explicit ID and an `IdCoordinate` ID must agree, including for the
named source endpoints of `transfer` and `transfer_interval`.

These tests reuse the `_make_cross_group_bundle()` + `_make_linear_claims()`
fixtures (no corpus). The claims map `score → audio` linearly
(`audio = score · 0.5`), so a query at score 100 resolves to audio 50 — an
exact value with no interpolation rounding. Parity is asserted by comparing
the whole result across all three call forms, plus a pinned concrete value.

| Test class | Validates |
|------------|-----------|
| `TestGetMatchstampAtCoordinateParity` | raw / native-unit Coordinate / IdCoordinate-alone agree (score 100, audio 50, image 200, midi 50); a millisecond query through the source's seconds → milliseconds C-Map (2500 ms) gives the stamp of the native 2.5 s; unavailable units and conflicting IDs ⇒ `ValueError`; non-coordinate type ⇒ `TypeError` |
| `TestGetMatchstampRenderingCoordinateParity` | the same three forms produce identical whole `to_dict(format="flat")` results; error paths identical |
| `TestTransferCoordinateParity` | `transfer`/`transfer_interval` resolve native-unit Coordinate/IdCoordinate inputs through the named source timeline; non-coordinate ⇒ `TypeError` |

The same parity is validated for `TimelineGroup.get_coordinate_at` in
`test_groups.py::TestCoordinateRetrieval` (`test_convert_accepts_coordinate_objects`,
`test_convert_rejects_unsupported_type`): 75 seconds on `audio` resolves to the
exact pixel `2438` on `dgt_1` for all three coordinate forms.

---

## WarpMap Tests (`test_warpmap.py`)

### What We're Validating

`WarpMap` is a standalone class that materialises warped timeline copies from alignment data. It wraps an `InterpolationMap` internally for O(log n) coordinate conversion and bridges the gap between `MatchLine` and `AlignmentBundle`. Public coordinate retrieval is bounded by the source-anchor support; bundle support-policy handling uses the private interpolation lane for explicit clamp or extrapolation behavior.

### Test Classes

| Class | Tests | Purpose |
|-------|-------|---------|
| `TestWarpMapConstruction` | 5 | Basic init, `from_match_line()`, `from_coordinate_pairs()`, rejection of <2 points |
| `TestForwardInverse` | 5 | Linear mapping, identity, bounded-support errors, inverse round-trip |
| `TestMaterialise` | 8 | Event warping (instant/interval), child warping, region warping, event count, empty timeline, a user's `Segment` kept |
| `TestMaterialiseTypeConversion` | 3 | CLT→CPT type conversion, unit propagation, region unit conversion |
| `TestSerialization` | 4 | `to_dict()`/`from_dict()` round-trip, repr |
| `TestMultiTarget` | 1 | Different WarpMaps from same MatchLine for different targets |
| `TestIntegrationWithClaims` | 1 | End-to-end: MatchClaim (fixture events, `match_claim`) → MatchLine → WarpMap |
| `TestEdgeCases` | 10 | Non-linear warping, single-point rejection, degenerate intervals, large datasets, overlapping regions |

### Key Evidence

| Test | Validates |
|------|-----------|
| `test_forward_inverse_roundtrip` | `inverse(forward(x)) ≈ x` for all x in domain |
| `test_materialise_warps_instant_events` | Instant event coordinates warped correctly (reads `start` struct dict, not `instant`) |
| `test_materialise_warps_interval_events` | Start/end/duration all warped; duration uses `forward(start+dur) - forward(start)` for non-linear correctness |
| `test_materialise_warps_children` | Child offsets converted, child count preserved |
| `test_materialise_keeps_a_user_segment` | `parent` (the two children `child1` at 10, `child2` at 60) given the user's `Segment` `s1` (start 0, duration 5), warped by 2: `s1` lies at 0 for 10, beside one `Segment` row per warped child (its ID the child's); only a child's own row is left to the children (a skip of every `Segment` row loses `s1`) |
| `test_materialise_warps_regions` | Region boundaries converted; each warped region keeps its source region's name (`Verse`, `Chorus`) and holds an id of its own (see "Warped copies" below) |
| `test_type_conversion_clt_to_cpt` | Source CLT (quarters) → target CPT (seconds): correct type and unit |
| `test_full_pipeline` | Three claims `score`↔`audio` at (0, 0), (100, 50), (200, 100) → MatchLine → WarpMap: forward 50 → 25.0, inverse 75 → 150.0 |

### EventData Struct Dict Discovery

A key implementation discovery documented in the tests: EventData converts `{"instant": 0.0}` to `{"start": {"value": 0.0, "numerator": None, "denominator": None}}` internally. The `instant` key is NOT preserved — it becomes `start`. The `temporal_type` field distinguishes instant vs interval events. WarpMap's `_warp_events()` handles both the struct dict format and plain floats.

### Floating-Point Tolerance (retained `pytest.approx`)

Every anchor, linear/non-linear forward map, inverse map, support boundary, chord
dedup, and every materialise assertion (lengths, instants, note
start/end/duration, region boundaries) resolves to an exactly representable
`float` and is asserted with `==`. The two fixed-input round-trip loops
(`test_round_trip_precision`, `test_round_trip_nonlinear`) also now use `==`:
each listed value recovers **bit-exactly** through `forward(inverse(x))` — the
earlier "accumulated sub-epsilon error" rationale was false for these specific
inputs. Only one assertion in this file retains `pytest.approx`, because it is
genuinely floating-point:

| Test | Tolerance | Why approx is required |
|------|-----------|------------------------|
| `test_proportional_warp_between_dgt_timelines` | `abs=1e-9` | The interior expected value `967 + (378/867) * 967` uses the non-dyadic rational scale `378/867`, which the map's interpolation and this test's recomputation evaluate via slightly different float operation orders (difference ~2.27e-13). The boundary-anchor loop in the same test maps anchors exactly and uses `==`. |

---

## Graphical Loader Tests (`test_graphical_loader.py`)

### What We're Validating

The graphical loader creates `GraphicalBundle` objects from images, mapping 2D pixel coordinates to 1D timeline coordinates.

### Key Components

| Component | Purpose |
|-----------|---------|
| `TimeAxisPath` | Abstract path mapping 1D -> 2D coordinates |
| `HorizontalLinePath` | Time axis as horizontal line (most common) |
| `ImageSource` | Unified image interface (files, PDFs) |
| `GraphicalSegment` | Source + path + timeline offset |
| `GraphicalBundle` | Complete timeline with coordinate conversion |
| `GraphicalLoader` | Factory for building bundles |

### Test Data

Test images are in `tests/data/thoresen/` (fetched via `pooch`; see `tests/data/README.md`):

| File | Description |
|------|-------------|
| `thoresen_2009_sound-objects_p312_page1_1.jpeg` | DGT1: single image, 5 horizontal systems |
| `thoresen_2010_form-building-patterns_p90-91_page*.jpeg` | DGT2: 5 separate images |

### Coordinate Data (from Applications.ipynb)

**DGT1 (2009):**
- Single image with 5 horizontal systems
- x-boundaries: (2, 969) for all systems = 967 pixels each
- y-positions: [18, 205, 396, 588, 785]
- Total width: 4835 pixels

**DGT2 (2010):**
- 5 separate images with varying dimensions
- Segment bounds (x0, x1, y): [(8,874,15), (7,874,18), (7,874,19), (8,872,15), (9,873,20)]
- Segment lengths: [866, 867, 867, 864, 864]
- Total width: 4328 pixels

**Event H (rect_h2):**
- Segment index: 1 (second segment)
- Local coordinates: [378, 517] (385-7 to 385-7+139)
- Global coordinates: [866+378, 866+517] = [1244, 1383]

### Why These Values Are Exact

The pixel coordinates come from:
1. Manual measurement in image editing software (x0, x1, y for each system)
2. Ground truth TSV files with annotated event locations
3. Cross-validation between Applications.ipynb calculations and test assertions

Any discrepancy between these sources indicates a bug that must be investigated--not tolerated

### Floating-Point Tolerance (retained `pytest.approx`)

Horizontal- and diagonal-path coordinate maps, all `GraphicalSegment`
to_image/from_image conversions, and every `GraphicalBundle`
timeline↔image conversion (including the DGT1/DGT2 event round-trips) land on
exactly representable values and are asserted with `==`. The only retained
`pytest.approx` assertion is the quarter-circle arc-length test, which is
genuinely floating-point:

| Test | Tolerance | Why approx is required |
|------|-----------|------------------------|
| `TestParametricPath::test_circle_quarter` | `rel=0.01` | Arc length of a quarter circle is computed by sampling 1000 points and summing chord lengths — a numerical approximation of `r·π/2`. |

The other two `ParametricPath` tests are now asserted with `==`:

- `test_straight_line_as_parametric` — every sampled segment of the
  `y=0` line contributes an exact chord length, so the accumulated arc length
  is exactly `100.0`, not a tolerance-bounded integral.
- `test_to_2d_endpoints` (4 asserts) — `ParametricPath._arc_to_t` does **not**
  search the sampled table at the endpoints: it clamps `arc <= 0` to `t_start`
  and `arc >= total_length` to `t_end` and returns the exact endpoint
  (`paths.py:450-455`). So `to_2d(0)` and `to_2d(length)` are bit-exact
  `(0, 0)` and `(100, 50)`.

---

## Running the Tests

```bash
cd timetoalign
python -m pytest tests/alignment/ -v
```

**Status**: Unified Stamp & Query API fully implemented. Full alignment suite: **561 passed** (alignment + core/ids). The skips are pre-existing stubs in `test_thoresen_poc.py` and graphical loader tests requiring PyMuPDF.

### Test Files

| File | Tests | Description |
|------|-------|-------------|
| `conftest.py` | — | Shared fixtures and constants: Thoresen timeline fixtures (`dgt1_timeline`, `dgt2_timeline`, `audio_timeline`, `thoresen_segment_claims`), DGT1/DGT2 coordinate constants, `autouse` ID reset fixture, graphical bundle fixtures |
| `test_bundle.py` | 131 | AlignmentBundle: linear alignment, a child joining with its root, cross-group transfer, timestamps, commensurability, caching, the MatchClaim table and its entry checks, Projections, the belief filter, coordinate-type parity (raw/Coordinate/IdCoordinate) |
| `test_from_bundles_resources.py` | — | A merge keeps its sources' resources: IDs and fields kept, one entry per table type, a shared ID refused before anything is merged, the merged package written and read back |
| `test_package_layout.py` | — | The Parquet layouts of a package (`"file"`, `"per_write"`, `Chunks`): URLs, byte-identical rewrites, parts rolled by size in the order staged, conversion between a file and a folder, refused layouts |
| `test_bundle_dict.py` | — | AlignmentBundle dictionary form and identity: round trips of direct constructions and of every alignment loader's bundle, minted ids, collisions, a child bringing its root, refusals, the item order |
| `test_anchors.py` | 62 | AlignmentAnchor, MatchClaim (incl. NOMATCH coordinate preservation + repr), Provenance |
| `test_graph.py` | 93 | MatchGraph operations (inferred edges, filtering, the belief filter, stamps); imports Thoresen fixtures from conftest |
| Robustness coverage | — | Bundle graph stamp units/context, coordinate-bearing claim factories, Fraction serialization, inferred-edge completeness, and MatchStamp container isolation/axis handling |
| `test_matchline.py` | 33 | MatchLine construction, from_claims, from_graphs, coordinate pairs, serialization; imports Thoresen fixtures from conftest |
| `test_warpmap.py` | 39 | WarpMap construction, forward/inverse, materialise (events, children, regions, type conversion), serialization, end-to-end pipeline |
| `test_filters.py` | 62 | `ClaimFilter` dataclass: exact ID, set-of-IDs, regex, between, within, synchronous/nomatch, the belief filter, combined filters, timeline-level filtering, parity with `MatchClaimField.filter` |
| `test_stamp_query_api.py` | 72 | Unified Stamp & Query API: `get_match_claims()`, `get_matchstamp_at()`, position batches, `MatchGraph.get_matchstamp()`/`split_components()`, `MatchClaim.get_matchstamp()`, MatchGraph cache, display methods (`__str__`/`_repr_html_` incl. the affordance `Try` footer on `MatchStamp`/`MatchClaim`), the events a claim names, `transfer()` docstring, top-level exports |
| `test_supra_integration.py` | 13 | SUPRA piano roll workflow (partial alignment as a child) |
| `test_thoresen_poc.py` | 21 | Thoresen graphical analysis workflow; imports Thoresen fixtures from conftest |
| `../timelines/test_offset_arithmetic.py` | 11 | Parent–child offset arithmetic |

---

## Unified Stamp & Query API Tests

### ClaimFilter Tests (`test_filters.py`)

Tests for the `ClaimFilter` dataclass — the Unified Filter API. Covers all filter parameters individually and in combination:

| Class | Tests | Purpose |
|-------|-------|---------|
| `TestClaimFilterCreation` | 5 | Empty filter, mutual exclusion, `from_kwargs`, repr |
| `TestClaimFilterExactId` | 4 | `timeline_id` filter on A-side, B-side, mismatch, timeline-level |
| `TestClaimFilterIdSet` | 3 | `timeline_ids` set filter |
| `TestClaimFilterRegex` | 4 | `id_pattern` regex: prefix, suffix, range, timeline-level |
| `TestClaimFilterBetween` | 3 | `between` pair filter: exact, reversed, mismatch |
| `TestClaimFilterWithin` | 3 | `within`: both timelines in the set, on claims and on timelines |
| `TestClaimFilterSynchronous` | 6 | `synchronous_only` and `nomatch_only`, a conceptual claim included |
| `TestClaimFilterCombined` | 5 | AND logic across multiple filters; a unit criterion rejects a timeline missing from the lookup |
| `TestClaimFilterBelief` | 5 (13 cases) | The belief filter (`believer`, `beliefs`) |
| `TestClaimFilterSelect` | 2 | `select`, the list form, keeps what `matches_claim` keeps, in order |
| `TestClaimFilterFieldParity` | 14 | `ClaimFilter.select` and `MatchClaimField.filter` keep the same claims, criterion by criterion |

The kinds: `synchronous_only` keeps a synchronous claim only, `nomatch_only` a NOMATCH claim only (one event, the sentinel on the other side). A conceptual claim (two events, not synchronous) is the case that tells "NOMATCH" from "not synchronous" apart, so `TestClaimFilterSynchronous` asks both criteria of one (`_conceptual`, `score:clt_1` ↔ `perf:dlt_5`): `nomatch_only` → `False`, `synchronous_only` → `False`; a filter equating NOMATCH with non-synchronous passes the first. `within={"score:clt_1", "perf:dlt_1"}` keeps the claim between those two and refuses `score:clt_1 ↔ perf:dlt_5` (one side out), and `matches_timeline` takes the same set (`score:clt_1` in, `perf:dlt_5` out). `select(claims, context=)` is the list form the MatchGraph filters with: over the four fixture claims plus a conceptual one, `ClaimFilter(nomatch_only=True).select(...)` is exactly `[claim_nomatch]`, and over the belief claims `ClaimFilter(timeline_id="score:clt_1", believer="ana").select(...)` equals `[c for c in claims if filter.matches_claim(c)]`, the same objects in order.

The claims name fixture events (`match_claim`; the NOMATCH claim one event and the sentinel). The belief tests use four claims on `score:clt_1`/`perf:dlt_1`, one per case: no provenance, believed `false` by `ana`, believed `true` by `ana`, believed `false` by `ben`. `matches_claim` keeps exactly: without a believer all four (for the default and for `["true"]`); `ana` with the default states (all but `false`) all but ana's false one (ben's belief is not hers); `ana`/`["true"]` only ana's true one; `ana`/`["undecided"]` the unstated claim and ben's (those ana holds no belief on); `ana`/`["false"]` only ana's false one; `ben` with the default all but ben's false one; `ben`/`["true"]` none; `ben`/`["true", "false"]` ben's false one. The states are held as a frozen set (`["false", "true", "false"]` → `{"true", "false"}`, repr `ClaimFilter(believer='ana', beliefs=['true', 'false'])` in the order of the four states; the default states are left out of the repr, and a filter given them in another order equals the default one). Combined with `timeline_id`, the belief filter is ANDed (ana's true claim kept; the unstated claim and a claim off the timeline dropped). `beliefs=["not_false"]` and the bare string `"unlikely"` are refused at construction (`ValueError`, the messages of `check_belief_filter`). `matches_timeline` ignores the belief filter, as it ignores every claim-level criterion.

**Two forms of one filter agree** (`TestClaimFilterFieldParity`). The claim criteria are decided twice: by `ClaimFilter._passes`, claim by claim (the MatchGraph filters with it), and by `MatchClaimField.filter`'s vectorized masks (the bundle filters its table with them). The library keeps both forms, the scalar one for claims held as objects and the columnar one for the table, so what proves them one filter is agreement on every criterion over every kind of claim. The claims: a synchronous event match `score:clt_1 ↔ perf:dlt_1`, a NOMATCH claim with its event on side A (`score:clt_1`, sentinel on `perf:dlt_5`), a NOMATCH claim with its event on side B (sentinel on `score:clt_1`, the event on `audio:cpt_1`), a conceptual claim `perf:dlt_1 ↔ perf:dlt_5`, and an interval claim `score:clt_1 ↔ audio:cpt_1`, believed `false` by `ana`. Each criterion is asked of both forms with the same arguments, and the kept claims' ids must be equal, in order, and equal to the ids written in the test: `timeline_id="perf:dlt_5"` → the side-A NOMATCH and the conceptual claim; `timeline_ids={"audio:cpt_1"}` → the side-B NOMATCH and the interval claim; `id_pattern=r"^perf:"` → the event match, the side-A NOMATCH and the conceptual claim; `between=("perf:dlt_1", "score:clt_1")` → the event match; `within={"score:clt_1", "perf:dlt_1", "perf:dlt_5"}` → the event match, the side-A NOMATCH and the conceptual claim; `synchronous_only` → the event match and the interval claim; `nomatch_only` → the two NOMATCH claims; `believer="ana"` → all but the interval claim; `believer="ana", beliefs=["false"]` → the interval claim; no criterion → all five; and four combinations (`timeline_id` with `nomatch_only`, `within` with `synchronous_only`, `id_pattern` with `believer`, `between` with `synchronous_only`).

### Stamp & Query API Tests (`test_stamp_query_api.py`)

Tests for the Unified Stamp & Query API, using a star-topology bundle (1 score + 3 performers, 5 coordinates each, plus 1 NOMATCH claim naming the score's event `orphan`). Every timeline counts in the dimensionless number unit (float axis), and every synchronous fixture claim names a fixture event on each side (`score:clt_1@50.0`, `helpers.match_claim`) with its coordinates on those axes, so the bundle admits them as given and every expected coordinate is the factor (2.0, 1.5, 1.8) times the score coordinate. The NOMATCH claim takes no part in a MatchGraph, so the counts split 15 synchronous + 1 NOMATCH.

| Class | Tests | Purpose |
|-------|-------|---------|
| `TestGetMatchClaims` | 8 | `AlignmentBundle.get_match_claims()`: no filters, by timeline ID, by regex, synchronous_only, nomatch_only, between, combined |
| `TestMatchGraphGetMatchstamp` | 4 | `MatchGraph.get_matchstamp()`: single component, multi-component raises, empty graph, only-NOMATCH |
| `TestMatchGraphSplitComponents` | 4 | `split_components()`: single, two components, empty graph, `n_components` property |
| `TestMatchGraphStarTopology` | 2 | Star topology (1 score + N performers): single coordinate = one component, determinism |
| `TestMatchClaimGetMatchstamp` | 4 | `MatchClaim.get_matchstamp()`: reduced stamp, NOMATCH returns None, no-bundle raises, from-graph with bundle |
| `TestMatchGraphCache` | 5 | MatchGraph cache: hit, cross-key lookup, invalidation, no-claims raises, different coordinates |
| `TestGetMatchstampAt` | 6 | `AlignmentBundle.get_matchstamp_at()`: basic, non-zero coordinate, not-in-bundle, a position between anchors interpolated by the WarpMaps (37.5 → 75.0 / 56.25 / 67.5, `is_interpolated`, inferred edges only), regex filter, timeline_ids filter |
| `TestCoordinateBatch` | 7 | Position batches on `get_matchstamps_at()` / `get_matchstamp_table()`: order kept, one full cross-section per coordinate, IdCoordinate carries its timeline, parity with the singular getter, one table row per coordinate, `within` narrows columns, empty in → empty out, claims and positions together refused |
| `TestMatchStampDisplay` | 8 | `MatchStamp.__str__`/`_repr_html_`: header, entries, empty, integer formatting, valid HTML, bold anchors, greyed inferred, and typed retrieval affordance appended after the table |
| `TestMatchClaimDisplay` | 8 | `MatchClaim.__str__`/`_repr_html_`: instant, interval, NOMATCH, certainty and provenance lines (`Certainty:   0.95`, `Provenance:  method=inferred, note=…`), inferred, valid HTML, NOMATCH badge, affordance `Try` footer (`claim.get_matchstamp()`) appended after the table |
| `TestMatchClaimEventStorage` | 12 | The events a claim names: `from_events()` keeps both event IDs and names (a missing name is `None`; an event dict without an ID on a synchronous claim is `CHUNK_SENTINEL` on that side, the anchor the same as the event's); a position beside a held event is given a Projection by `create_match_claims` (`projection_1`, no name, `projection_of` naming the source event, its coordinate on the target axis); `nomatch()` names one event and `NOMATCH_SENTINEL` on the other side; IDs and names displayed in `__str__`/`_repr_html_` and round-tripped by `to_dict()`/`from_dict()`; direct construction |
| `TestTransferDocstring` | 1 | `transfer()` docstring no longer says "primary user-facing" |
| `TestTopLevelExports` | 4 | `MatchGraph`, `MatchStamp`, `ClaimFilter` importable from top-level |

---

## `create_match_claims` refusals (`test_create_match_claims_refusals.py`)

`AlignmentBundle.create_match_claims` places every stated position on its
timeline's axis before anything is added. Each side of a pair becomes one
node of the claim made, so six rules decide what a node may state; each is proved by the refusal itself (exception type and the three
parts of the message: the value given, the cause, the remedy), by the
accepted neighbour that differs from it in one respect only, and by the
bundle and timelines being unchanged after a refusal (no claim, no
Projection: `len(bundle.match_claim_table)` and the timeline's
`n_events` as before the call). A test that asserted only the exception
would pass for a refusal raised for another reason; the neighbour is what
shows the rule is drawn where it is stated.

A pair of two bare positions on a synchronous call is CHUNK on both nodes
(the CHUNK section): no Projection stands there, but every rule below holds
for a CHUNK position as for a Projection's, since the node holds it on the
same axis, and its timeline grows to it as it would to a Projection.
Where a rule is about what a Projection stores, the score side is the Note
`n1` (a held event), so the other side is a Projection of it.

The fixture: a score in quarters (`score`, length 16, fraction, holding
the Note `n1` at 4), a recording in samples (`audio`, `DiscretePhysicalTimeline`,
length 44100 at 44100 Hz with its samples → seconds C-Map, so
`Coordinate(0.5, seconds)` is the sample 22050 and `Coordinate(1.0,
seconds)` 44100), one in seconds (`clock`, length 230.0, float), each its
own group of one bundle. Locked timelines are built with `locked=True`;
an unlocked one with `locked=False`.

1. **A float on a samples axis.** `{"start": 10.5}` on `audio` is a
   `ValueError` naming `10.5`, `samples`, both causes (`a sample count`,
   given `as an int`; `a position in seconds`, to be converted) and the
   remedy `Coordinate`; `{"start": 22050.0}`, a float holding a whole
   number, is refused alike (the rule is about the number type, not the
   value). Accepted neighbours: the `int` `22050` gives the `audio` node
   the start `22050` samples, `int`; `Coordinate(0.5, "seconds")` gives
   exactly `22050` samples, `int` (the C-Map route). The rule is the
   samples axis's alone: `10.5` on a ticks timeline is not refused (it
   lands on `10`, as before; not asserted beyond that it is accepted).
2. **A backwards span.** `{"start": 226.08, "end": 201.18}` on `clock`
   (the case of a source whose last span runs backwards) is a `ValueError`
   naming `201.18`, `226.08`, `backwards` and the remedy (swap or correct);
   on `score` `{"start": 8, "end": 4}` likewise (every axis). Accepted:
   `{"start": 201.18, "end": 226.08}` gives an interval claim whose node on
   `clock` starts at `201.18` and ends at `226.08`. An end equal to the start is
   accepted as before: between two positions an interval claim whose
   `audio` node starts and ends at `30` (CHUNK on both nodes, `audio`
   holding no event);
   beside `n1` a Projection of duration `0` (`temporal_type` `interval`).
3. **Past the end of a locked timeline.** On a locked `audio`
   `{"start": 44000, "end": 50000}` is a `ValueError` naming `50000`, the
   end `44100`, `locked` and both remedies (correct the span; make the
   timeline with the source's length), and the timeline's length stays
   `44100`. An instant past the end (`{"start": 50000}`) is refused alike.
   Accepted: a span ending exactly at the end (`{"start": 44000, "end":
   44100}`). On an UNLOCKED timeline the same span is accepted and grows
   the timeline to `50000` (unchanged behaviour), beside `n1` (a
   Projection) and between two positions (CHUNK) alike. Atomicity across
   timelines: a call whose first pair projects onto `score` and whose
   second pair reaches past the locked `audio` adds no Projection to
   `score` either (the refusal comes before the first add).
   **A nested timeline reaches only as far as its parent contains it.** A
   parent never grows with its child, so an unlocked child grows only to an
   end its parent contains, which is checked before the first add too.
   Its own fixture: `root` (quarters, length 10) holding the child `kid`
   (length 5, at offset 0, added with `locked=False`), and `other`
   (quarters, length 20), each tree its own group. The pairs `({"start":
   1}, other, {"start": 2}, root)` and `({"start": 3}, other, {"start":
   12}, kid)` are a `ValueError` naming the pair and timeline (`Pair 1`, `kid`), the
   value `12 quarters`, the end it passes (`kid` at `5 quarters`; on
   `root`, which ends at `10`) and the remedy (correct the span, or state
   it on the parent `root`). After it, the full event tables of `root`,
   `kid` and `other` (Segment rows included, compared as Arrow tables),
   their lengths and the bundle's MatchClaim table are exactly as before
   the call: when the refusal came only as the child grew, `other` had
   received two Projections and `root` one, so comparing the whole tables
   is what proves the refusal now comes first. Accepted neighbour, the same
   pairs with `{"start": 4}` on `kid`: two claims, CHUNK on both nodes,
   their second nodes on `root` at `2` and on `kid` at `4`, `kid` keeping its
   length `5`, and no timeline holding a Projection. The same rule on a segment line,
   whose parent decides a segment's end: `line` (quarters, length 9) holds
   `a` (length 4, at 0) and `b` (unknown length, at 4, so it ends at `5`
   on its own axis, where the line ends). A position at `6` on `b` is
   refused (`past the end of timeline 'b' at 5 quarters, where its parent
   'line' ends it`); one at `5` on `a` is refused because `a` would end at
   `5` while its successor `b` starts at `4` (the line's own contiguity
   message, quoted in the refusal). Both leave `line`, `a`, `b`, `other`
   and the MatchClaim table exactly as before (whole tables compared), as
   the same pairs did not when the refusal came only as the segment grew.
   Accepted neighbours: `5` on `b` (its length stays unknown) and `4` on
   `a` (its length stays `4`), each claim's node there at that position,
   CHUNK on both nodes, no Projection added.
4. **An existing ID with another span.** A first call projects
   `{"id": "m1", "start": 0, "end": 4}` on `score`; a second
   `{"id": "m1", "start": 2, "end": 6}` is a `ValueError` naming `m1`,
   both spans (`0` to `4`, `2` to `6`) and the remedy. A held Note named
   with a span not its own (`{"id": "n1", "start": 5}`, the Note at 4) is
   refused alike. Accepted: `{"id": "m1", "start": 0, "end": 4}` (same
   span) and `{"id": "m1"}` (no span) both claim the Projection `m1`, the
   `score` node starting at `0` and ending at `4`, and `score` holds `m1`
   once. **A dict with `start` alone states an instant**, so the held span `m1` named with its
   own start only (`{"id": "m1", "start": 0}`) is refused, the message
   naming the span `from 0 quarters to 4 quarters` and the instant `at 0
   quarters`: a matching start is not enough, since the node would claim
   an instant the event is not. Its neighbour, differing only by stating
   the end `4` as well, is the accepted same-span case, which returns `m1`
   (an interval claim whose `score` node spans `0` to `4`).
5. **A node's name is kept.** A first claim joins `n1` to `{"start": 1.0,
   "name": "beat 1"}` on `clock`, a Projection of `n1`; a second call
   claims the same position beside `n1` without a name, a third names the
   Projection by its ID (the one the first claim names, minted when the
   first call added it): both claims' `clock` node shows the name `"beat 1"`,
   and
   `clock` holds that one Projection, at `1.0`. Within one call the same holds
   (the second pair on the same Projection without a name shows the name of
   the first). A later node giving another name (`"first bar"`) shows the
   first name, `"bar 1"`: the name a Projection was first claimed under is
   the one every claim on it shows (the claim table holds one name per
   Projection). A Note's name is its own and stays untouched by this rule.
   A name on a CHUNK node is refused (the CHUNK section): no event holds
   it.
6. **A float a timeline cannot store.** A timeline stores a float position
   as a number cell, which refuses a non-finite value (`nan`, `inf`,
   `-inf`) and one too large for its integer ratio (`2**63` and beyond).
   The refusal is the number cell's own (`cannot store non-finite value
   nan as a number cell`, `value 9.223372036854776e+18 is too large to
   mirror as an int64 ratio`), and it used to come only as the timeline
   added its Projections, after the timelines before it had added theirs:
   with the score side first, `score` kept a Projection although nothing
   was claimed. The refusal now comes before the first add, with the same
   message, so what the rule proves is the unchanged state after it (as
   for rules 1 to 4), in every position a value can take, the score side
   the Note `n1`, so `clock` receives a Projection of it: `nan`, `inf`
   and `-inf` as the start on `clock`; `nan` and
   `inf` as the end; `nan` in the second pair, after a valid first pair
   on the same two timelines; `2.0**63` as a start; and the end a start
   and a duration make (`{"start": 1e18, "end": 1e19}`: start and
   duration are stored, the end `1e19` the timeline completes from them
   is not). When a side holds two such values, the message names the one
   the timeline reads first (start, then duration, then the end it
   completes), as it did: `{"start": nan, "end": 1e300}` names `nan`, and
   `{"start": 1e300, "end": nan}` names `1e+300`. A `-inf` end after a
   finite start is refused as a backwards span (rule 2), as before.
   Accepted neighbours: `9e18`, below `2**63`, as a start on `clock`, and
   a finite span `{"start": 1.0, "end": 2.0}`, each one claim, `clock`
   holding the one Projection. A CHUNK position is held by its node's
   coordinate cell, so the same values are refused for it with the same
   message, before anything is added (the CHUNK section).

## MatchStamp table order (`test_stamp_table_order.py`)

With random ids an order by id reads as random, so the MatchStamp table
follows the order the bundle registered its timelines. What proves it is a
bundle whose registration order is the reverse of the id order: timelines
`z_score`, `m_perf`, `a_third`, registered in that order, each with one
numeric C-Map. The columns of `get_matchstamp_table(conversion_maps=True)`
are exactly `z_score`, its derived column, `m_perf`, its derived column,
`a_third`, its derived column; an order by id, or derived columns gathered
at the end, fails. With `from_graph=True` the rows are ordered by the
first-registered timeline each row holds, then by the value on it: the two
rows on `z_score` (0 and 8 quarters, given in the reverse order) come
first, then the row joining only `m_perf` and `a_third`, although its
`m_perf` value (2 seconds) lies between theirs (0 and 4 seconds).
Every cell is checked with its exact value.

## Ids of a warped copy and of a new group (`test_warp_copy_ids.py`)

`WarpMap.materialise` copies a timeline's regions onto the warped timeline.
A copy keeping the source's region ids could never join a group or bundle
holding the source, so each warped region mints an id of its own from the
source region's id and the warped timeline's id. The proof is the join
itself: a bundle holding the source accepts the warped copy, and the copy's
region ids are exactly those the minter computes (with `seed=7`, the warped
timeline takes `IdMinter(7)`'s first id and the two regions its next two, in
region order; without a seed, each region's id is the first one
`content_minter("region", <source region id>, <warped timeline id>)`
mints in a fresh run), while names and spans are those of the source.
Running the seeded call twice, with other maps built in between, gives the
same ids.

`add_timeline(as_group=)` mints the new group's id and checks it before the
timeline joins: a seed whose first id the bundle already holds (a timeline
given that id) is refused with the one scope message, and the bundle holds
exactly the timelines and groups it held before.

## Stacks recorded from MatchClaims (`test_bundle_stacks.py`)

`AlignmentBundle.stacks` is the manifest's `graphical.stacks`, and
`record_stacks()` states it from the bundle's own MatchClaims by
TimeToShare's rule (README, `stacks`; drawing specification, sections 8.1
and 8.8). What would prove the rule is followed, and not restated from the
implementation, is the same set of cases and expected values as the
TimeLineEditor's own implementation of the rule, on the same shape, so
that the two can never disagree on a manifest:

The shape of a track with its excerpt: the root `T` holds the child `E`
(offset 10, length 20); the group `A` holds `E`; the groups `B`, `C`
and `D` hold the roots `b`, `c` and `d` of their own. The items, in
drawing order, are `A`, `B`, `C`, `D` (groups by name); `T` is no item,
since it holds a member, and is drawn only as `A`'s ancestor card. An
ancestor of members of one item alone is drawn in that item, since its
card stands behind that item's frame alone; an ancestor of members of two
or more items is drawn in none of them, nor is a once card.

- (a) claims `E ↔ b` and `E ↔ c` give `(("A", "B", "C"),)`: the three
  groups are one connected component, `A` hangs on the root `T` (its
  member `E` lies inside it) and comes first, `B` and `C` follow in
  drawing order; `D`, linked to nothing, is in no stack.
- (b) a claim `b ↔ c` alone gives `(("B", "C"),)`.
- (c) no claim gives `()`, and the manifest written holds
  `"stacks": []`: recorded, none.
- (d) a claim on `T` and `b` gives `(("A", "B"),)`: `T` is an ancestor
  of `A`'s member `E` and of no member of another item, so it is drawn in
  `A`, and the claim links `A` and `B`.
- (h) the shape of a theme group whose MIDI file is no member: on the
  track, the root `m` holds the span child `s` (offset 0, length 20), and
  the group `A` holds `E` and `s`, so `m` is drawn only as an ancestor
  card behind `A`'s frame. The claims `m ↔ b` and `m ↔ c` give
  `(("A", "B", "C"),)`: `m` is drawn in `A` alone, so both claims link
  `A`, which hangs and leads.
- (i) a shared root links nothing: on the track, the root `T` also holds
  the child `F` (offset 0, length 10), and the group `B` holds `b` and
  `F`; `T` is now an ancestor of members of `A` and of `B`, drawn in
  neither, so the claims `T ↔ c` and `T ↔ d` give `()`, and the claim
  `T ↔ b` gives `()` as well (`b` alone is touched, one item).
- Drawing order decides inside each part: with the item order `[C, B]`
  stated, (b) gives `(("C", "B"),)`; a group named `Zed` with id `B`
  sorts after `C` by its name.
- (e) a stated `stacks` is kept: `record_stacks()` on a bundle whose
  stacks are already stated (even `()`) returns them unchanged and
  changes nothing; `overwrite=True` replaces them by the computed ones.
- (f) round trip: stacks set through the property are written as
  `graphical.stacks` with the file IDs (`#` + ID) and read back equal; a
  manifest without the key reads `None` and is written without it;
  setting `None` removes the key. A string, or a stack that is a string,
  is refused as no sequence of IDs.
- Computing reads the nodes' timeline IDs only: a NOMATCH claim on `E`
  with its sentinel node on `b` links `A` and `B` like any other claim
  with nodes on both (the rule names no claim kind), and no event is
  loaded or looked up (the claims name events none of the timelines
  hold).
- A CHUNK claim, its nodes on `b` and `c` naming no event, gives
  `(("B", "C"),)` like any other; one MatchClaim with three nodes, on
  `b`, `c` and `d`, links all three and gives `(("B", "C", "D"),)`.
- An ungrouped root is an item and stacks like a group: on the track
  with an ungrouped root `0u` added, a claim `0u ↔ b` gives
  `(("B", "0u"),)`. By id alone `0u` would sort before `B`; the groups
  come before the ungrouped roots in drawing order.
- Two stacks stand by the place of their earliest item in drawing
  order, where the drawing gathers each stack: groups `A`, `B`, `C` of
  the roots `a`, `b`, `c` and `Z` of `z`, a child of the root `r`, with
  the item order `[A, B, Z, C]` stated and the claims `a ↔ z` and
  `b ↔ c`, give `(("Z", "A"), ("B", "C"))`. `Z` hangs and leads its
  stack, yet the stack stands first, since its earliest item `A` comes
  before `B`; ordered by their first items, the stacks would be
  reversed.
