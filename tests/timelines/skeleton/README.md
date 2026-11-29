# Skeleton table tests

Tests of `timetoalign.timelines.skeleton.SkeletonTable`: the table of an
edition's parts, pages, accolades and measures, its expansion, its compressed
form, the skeleton timeline it builds, the measure maps of its pieces and the
way back from timeline and maps to the table. The loader
(`SkeletonTableLoader`) is tested in `tests/loader/tabular/` (its README,
section "SkeletonTableLoader"), on the files of this folder.

The levels part, page, accolade and measure are the table's defaults
(`DEFAULT_LEVELS`); a table may declare its own (`levels=`). Every case of
§1–§6 uses the defaults, and its values are the ones the table gave before
levels could be declared: the full rows, `to_rows()`, the IDs and the
minted root IDs are unchanged. Three
corrections change a default table where it was wrong: a row the
compressed form would leave empty writes `mn` (§6), a finest counted
column writing only `0` is not used (§7 (x)), and with a measure level a
piece ends at its last measure (rule 5, §1), so the sample's full rows of
the pages and accolades without measures after a piece (and the root ID
minted from the rows) differ there; its compressed form does not. The one
change in structure is that an item without sub-items (a page without
accolades, an accolade without measures) is a plain timeline with no
children, never an empty segment line (§3 (ii)). §7 proves declared levels.

Names: an item of the default levels is named by its bare label (page `83`,
accolade `3`, measure `13`, `8a`, `9.1`), the level it lies on saying what
the label counts; a part by its value. A declared level may give its items'
names a prefix (`p. `), which they then carry; the default levels give none.
Every ID, region ID and flow-control ID of the default levels is the one the
names with prefixes gave (`p. 83`): IDs never contained the names. This was
checked once, when the names changed, by dumping every ID of both files of
this folder (the sample and the Anhalt table, each with a minted and a given
root ID, measure-map row IDs included) before and after: they are identical,
only names and the root's `meta` differ; the tests below pin the IDs they
name.

A skeleton states its levels: the root's `meta["skeleton"]` is the list of
the names of the levels the table uses, outermost first, and no other
timeline carries it. `from_timeline` maps the depths below the root to the
levels by it (§8), never by names, prefixes or lengths.

Files: `skeleton_sample.tsv` (rows describing pages of the NBA V/4 edition of
the *Klavierbüchlein für Anna Magdalena Bach*) and `page_music.csv` (the
Anhalt chorale book's piece table); provenance in `SOURCE.md`.

## What proves what

Every expected value below is read off the printed pages or computed by hand
from the rules, never from the implementation's output.

### 1. Expansion reproduces the printed pages (`test_skeleton_table.py`)

The sample has 47 written rows; expanded (183 items: 166 measures, 12 pages
without accolades and 5 accolades without measures), they must give exactly the measures
the pages print, which a person counts on the page, so a rule implemented
wrongly (an implied measure in the wrong accolade, an ending numbered after
its predecessor, a split bar labelled as two measures) changes a line. Each
accolade is rendered as its labels, an actual length other than the nominal
as `[act n]` and the flow words as `{…}`:

- p. 89 acc. 4: `7 8a{:|} 8b 9{|:} 10 11` (rules 2 and 6: the second ending takes
  number 8, the first gets the implicit `:|`; the `|:` row is the measure
  after `8b`);
- p. 94 acc. 1: `0[act 1] 1 2 3 4`; acc. 2: `5 6 7 8 9.1[act 3]{:|}`;
  acc. 3: `9.2[act 1]{|:} 10 11 12 13` (a split bar over two accolades);
- p. 99 acc. 5: `7 8{:|,fine} 9{|:} 10 11 12 13`; acc. 6 ends with
  `20{:|,dc-fine}`.

The whole expansion is also pinned (every accolade of pages 82–99), with
pages 85–88, 90–93, 95–98 as pages without accolades (`acc 0`), each named
by one `UserWarning` (12 in all, in page order:
`Page 85 is not written: it lies between pages 84 and 89, and is expanded
as a page without accolades`, …), and p. 89 accolades 1–2 and p. 99
accolades 1–3 as accolades without measures (implied before the first written
accolade, no warning). By rule 3 (the last accolade written is the page's last) page 94 has 5 accolades.

A piece holding a measure ends at its last measure (rule 5): the items
after it up to the next piece's first item hold no music of it. In the
sample, pieces 5, 9 and 16 are each followed by pages without accolades
(85–88, 90–93, 95–98), piece 5 also by accolades 1–2 of p. 89, and the
first three accolades of p. 99 precede piece 22: the full rows of exactly
these 17 items have `piece` None (pages 85–88 were piece 5's before the
rule), every other row keeps the piece it lies in. The compressed form
writes those pages as `acc 0` rows without `piece`, as a person writes
them, and they re-expand to `piece` None.

Piece 16's measure map proves that the measure map is built from the same
rows in quarters: qstamps 0 (m. 0, length 1), 1 (m. 1), 5, 9, …, 29
(m. 8), 33 (9.1, length 3), 36 (9.2, length 1), 37 (m. 10), …, 85 (m. 22,
length 3); total 88 quarters; m. 9.2 is a `MeasureConstituent` at offset 3.
The `next` of the maps is the default flow played on the skeleton, so it is
checked against the order a musician plays: piece 9: m. 7 → 8a, 8b; m. 8a →
1; m. 23 → 24a, 24b; m. 24a → 9 (no other measure states one); piece 22:
m. 8 → 1, 9; m. 20 → 9, 1 (the D.C. after the repeat; the end at the Fine is
no measure). Each row's `ID` is the ID of the skeleton measure it describes
(piece 16's m. 0 is `<root>_p94_a1_m1`).

### 2. Coordinates, IDs, regions and flow control (`test_skeleton_timeline.py`)

The rows of pages 82–84 alone, as a table of their own whose root ID is
given when it is built (`from_rows(..., timeline_id="ed")`; the root ID is
the table's, so `create_timeline` and `create_measure_maps` take none): 3
pages, 18 accolades, 96 measures. Coordinates follow from page = 1,
accolade = 1/n, measure = 1/(n·m): page 83 has 6 accolades and its accolade
3 has 6 measures (both counted on the built timeline), so its measure 13
(the accolade's 3rd) starts at 1 + 2/6 + 2/36 = 25/18 on the root, and its
ID is `ed_p83_a3_m3`; names `83`, `3`, `13`; the pages are named `82`,
`83`, `84`. The root's `meta` is `{"skeleton": ["page", "accolade",
"measure"]}`, and the pages, accolades and measures carry no `skeleton`
key (no page `meta` at all, none being inferred). Regions `3`, `4`, `5` lie at
[0, 1), [1, 2), [2, 3). The repeat signs are checked through the registry's
own `place_of` (where each destination goes on), so the representation is
proved by what the flow engine reads, not by element counts: the repeat ends
at 7/18, 1, 3/2, 2, 5/2, 3 go on at 0, 7/18, 1, 3/2, 2, 5/2 (piece 3: end of
m. 12 to its start, end of m. 32 to m. 13; pieces 4 and 5: end of m. 16 to
their starts, end of m. 32 to m. 17); a section break lies at 1 and at 2
(the starts of pieces 4 and 5) and nowhere else. The default flow plays
`[0, 7/18) [0, 1) [7/18, 3/2) [1, 2) [3/2, 5/2) [2, 3) [5/2, 3)`.

The whole sample (`timeline_id="ed"`, length 18) proves that a region ends
at the end of its piece's last measure, not at the next piece: pages 82–84
lie at 0–3, the pages without accolades 85–88 at 3–7, p. 89 at 7 (its 6
accolades of 1/6), p. 94 at 12 (5 accolades), p. 99 at 17 (6 accolades).
So the regions are `3` [0, 1), `4` [1, 2), `5` [2, 3) (not up to piece 9's
start 22/3), `9` [22/3, 8) (from p. 89 acc. 3 to the end of the page, its
m. 24b on acc. 6), `16` [12, 13) (m. 22 on the last accolade of p. 94) and
`22` [35/2, 18) (from p. 99 acc. 4); the section breaks still lie at the
pieces' starts 1, 2, 22/3, 12, 35/2 and nowhere else.

The other flow words on a small table (piece A on page 1: segno at m. 3,
To Coda at the end of m. 4, D.S. al Coda at the end of m. 6, coda at m. 7,
final barline after m. 8; piece B on page 2: Fine and a double barline after
m. 2, D.C. al Fine after m. 4) are proved by the flow played: `[0, 3/4)
[1/4, 1/2) [3/4, 2) [1, 3/2)`; the D.C. goes to the region of piece B, the
Fine ends after it; measure maps: A m. 4 → 5, 7; A m. 6 → 3; B m. 4 → 1.

A Fine that no D.C. or D.S. al Fine of its number pairs is written as the
score loaders write it (one sign, one representation): a break `ends:
{passes: {from: 2}}`, ending the flow from its second arrival on. Piece A
of four 4/4 measures on one accolade: `fine` at m. 2 and a plain `DC` at
m. 4 play `[0, 1) [0, 1/2)` (all four measures, the D.C., then up to the
Fine), m. 4 → 1; `fine` at m. 2 alone plays `[0, 1)`; both read back to
their tables.

A measure the default flow never reaches gets no `next`, so
`create_measure_maps()` warns, naming it: piece A, m. 2 `to-coda`, m. 3
`DC-coda`, m. 5 `coda`, m. 6: the flow plays `[0, 1/2) [0, 1/3) [2/3, 1)`
(m. 1–3, the D.C., m. 1–2, the coda m. 5–6), so m. 4 is never played, and
exactly one `UserWarning` reads `The default flow never reaches measure 4
of piece 'A': the measure map states no next for it`. No other table of
this folder warns there.

IDs of regions and flow control are minted from a minter seeded by the
root's ID (and the levels when they are not the defaults), not by the
rows, fresh for each build: the same table builds
the same region and element IDs whether `create_timeline()` runs first,
after `create_measure_maps()` or twice (checked on the flow table above,
`timeline_id="e"`, against a second table of the same rows built after
`create_measure_maps()`). Two different tables whose root IDs are minted
from their content, built in separate processes, therefore never share an
ID: the two tables of one piece each (piece Z,
p. 1, 2/4, `:|` at m. 9; piece Q, p. 40, 3/8, `:|` at m. 16) are built and
written as manifests by two child interpreters, read back here and join one
`AlignmentBundle` (slow: it starts interpreters).

### 3. Fewer columns (`test_skeleton_table.py`)

- (i) Page only: `part 1722, page 1` / `page 44` / `part 1725, page 45` /
  `page 132` / `part Anhang, page 133` / `page 138` give 138 pages in three
  parts of lengths 44, 88, 6 (IDs `nba_1`, `nba_2`, `nba_3`), and compress to
  the four rows `part 1722, page 1` / `part 1725, page 45` / `part Anhang,
  page 133` / `page 138` (a part's row writing a later page implies the pages
  between, which stay in the part before). The root's `meta` is
  `{"skeleton": ["part", "page"]}`; the parts are named `1722`, `1725`,
  `Anhang`, the pages by their numbers (`1` … `138`).
- (ii) Page + acc: `page 1, acc 1` / `acc 4` / `page 2, acc 0` /
  `page 3, acc 1` / `page 4, acc 2`: pages of 4, 0, 1 and 2 accolades
  (compressed: the same rows with page 4 written as `acc 1` and `acc 2`); page 4
  accolade 2 at 3 + 1/2; the page without accolades is a plain
  `ContinuousLogicalTimeline` of length 1 with no children, not a segment
  line; the root's `meta` is `{"skeleton": ["page", "accolade"]}`, the
  accolades of page 1 are named `1` … `4` (an item without sub-items is a plain child of its share, at every
  level). Likewise, at measure level, `page 1, acc 3, mn 1` / `mn 2` gives
  accolades 1 and 2 as plain timelines of length 1/3 (`g_p1_a1`, `g_p1_a2`,
  at 0 and 1/3) and accolade 3 as a segment line of the measures `g_p1_a3_m1`,
  `g_p1_a3_m2`; both tables read back from their timelines.
- (iii) + piece: `page 1, acc 1, piece A` / `acc 3, piece B` / `acc 4` /
  `page 2, acc 0` / `page 3, acc 1, piece C` / `page 4, acc 2`: regions A
  [0, 1/2), B [1/2, 2), C [2, 4). Without a measure level rule 5 is
  unchanged: the page without accolades (page 2) stays in B (the full
  rows' `piece` is `A A B B B C C C`), and C runs to the end of the table.
- (iv) Roman pages: `part Vorrede, page I` / `page XII` / `part Choräle,
  page 1` / `page 3`: page `1` lies at 12 on the root (ID `b_2_p1`), page
  `XII` at 11 (`b_1_pXII`); compressed, `page XII` is kept, since the
  numbering restarts after it.
- (v) `page [125]` at page level gives label `125`, `page_inferred`, and
  `meta {"page_number": "inferred"}` on its timeline, which is named `125`
  like its neighbours `124` and `126` (the brackets are the table's
  spelling, never the name); the root's `meta` is `{"skeleton": ["page"]}`; implied pages continue
  case and are printed (`x`, `[xii]`, `xv` give `x xi xii xiii xiv xv`, only
  `xii` inferred); at accolade level `page 124, acc 1` / `page 126, acc 1`
  warns once, for page 125.
- (vi) + piece at measure level: `page 1, acc 1, piece A, mn 1, ts 4/4` /
  `page 2, acc 0` / `page 3, acc 1, mn 2` / `page 4, acc 0` / `page 5, acc
  1, piece B, mn 1` / `page 6, acc 0`. Page 2 lies between two measures of A
  and stays in it; pages 4 and 6 follow the last measures of A and B and
  belong to no piece: the full rows' `piece` is `A A A None B None`. The
  skeleton (`timeline_id="g"`, length 6) has the regions A [0, 3) and B
  [4, 5) and one section break, at 4. `to_rows()` is the table as written,
  typed, with `ts 4/4` on B's first measure (the first measure of a piece
  writes `ts`): an empty page after a piece needs no cell saying so.

### 4. The Anhalt piece table (`tests/loader/tabular/test_skeleton_loader.py`)

`page_music.csv` read with `columns={"Title": "piece", "accolades": "acc",
"anacrusis": None}` is the test case of a table written before the
conventions. Every row writes page and accolade, so it is keyed and sorted:
242 pieces, beginning `1. Ach bleib bei uns, Herr Jesu Christ.` (1/1), `2.
Ach, Gott vom Himmel, sieh darein.` (1/3); `110. Lasst uns Alle fröhlich
sein.` (66/4) precedes `109b. Lasset uns den Herren preisen.` (67/1), `154.`
(94/1) precedes `153b.` (95/1), `192b.` (116/3) precedes `192a.` (117/1).
Pages run 1–143; pages 125, 129, 130, 135, 139, 141, 142 are implied and warn,
in that order. By rule 3 page 1 has 3 accolades and piece 1 spans
1/1–1/2, the region [0, 2/3). The title of No. 74 keeps its literal
backslash-n. Without `"anacrusis": None` the loader refuses, naming the
column.

### 5. Refusals (exact messages, `test_skeleton_table.py`)

- an unknown flow word (`dsx`);
- `ds` without a segno of its number in its piece;
- a table out of reading order that is not keyed (`page 2, acc 1` /
  `page 1, acc 1` / `acc 2`: row 2); a measure number lower than the one
  before it (`page 1, acc 1, piece x, mn 2` / `mn 1`: `measure 1 follows
  measure 2 of piece 'x'`, the earlier measure named by its number as in
  the other messages, never `None`);
- `create_measure_maps()` on a table without `ts`;
- a reserved key that is no column (`label`, §10), a part and a piece
  written twice, a measure on a page without accolades;
- a change of numeral system inside a part (`page 1` / `page i`: row 2,
  the message pointing to a part of its own); a keyed table is sorted by
  part, page number and accolade only, so `page 1, acc 1` / `page i, acc 1`
  / `page 1, acc 2` is refused at its row 2 as well, instead of being
  reordered;
- a To Coda on the barline of the D.C. or D.S. al Coda it follows (measure
  3 of piece A writing `to-coda, DC-coda`), which flow control cannot tell
  apart (`create_timeline()`);
- `from_timeline` given measure maps that do not describe the skeleton:
  the maps of the same rows built for the root `other` (the first skeleton
  measure without a row, `ed_p82_a1_m1`, and the first row naming no
  measure, `other_p82_a1_m1`, both named), and the map of piece 3 alone
  (its first undescribed measure, `ed_p83_a1_m1`, the first of piece 4).

The implied-page warning is issued at the caller's frame: its `filename`
is the test file, for a table built with `from_rows` and for one read by
`SkeletonTableLoader.load` alike (the latter in the loader's tests).

### 6. Round trips (`test_skeleton_table.py`, `test_skeleton_timeline.py`)

A part beginning on an accolade without measures (`part X, page 1, acc
1, mn 1, ts 4/4` / `part Y, page 1, acc 2, mn 2`: part Y's page 1 restarts
the numbering, its accolade 1 is implied without measures) is written on
the first row the compressed form keeps of it: `to_rows()` is the same two
rows, typed; a part is never left on a row the form leaves out.

A compressed row is never empty, since a file leaves out a row of blank
cells (the loader skips it): `page 1, acc 1, piece A, mn 1, ts 4/4` /
`acc 2, mn 3` / `mn 4` (measures 1, 2 on accolade 1, 3, 4 on accolade 2)
has as its last row measure 4, the last of piece A, which follows the row
written before it with the predicted number and states nothing else; it
writes `mn 4`, so `to_rows()` is `page 1, acc 1, piece A, mn 1, ts 4/4` /
`acc 2, mn 3` / `mn 4`. Written to a TSV file and read with
`SkeletonTableLoader`, it is the same table (four measures, not three;
`tests/loader/tabular/`, its README).

For every table above: `to_rows()` is a fixpoint
(`from_rows(t.to_rows()).to_rows() == t.to_rows()`), it re-expands to the
same full rows (`expand_rows(t.to_rows()) == t.expand()`) without any
warning (pages without accolades are written `acc 0`), and
`SkeletonTable.from_timeline(t.create_timeline(), t.create_measure_maps()) == t`
(without the maps for tables without `ts`). The sample's compressed form is
pinned row for row; it differs from the hand-written sample only where the
canonical form says so (`mn` left out on a row directly after the written
row before it, `acc 0` rows for the implied pages).

### 7. Declared levels (`test_skeleton_levels.py`)

A level is `SkeletonLevel(name, column, kind, prefix, key)`; *prefix* is
None or a string the items' names begin with (a named level takes none, its
items being named by their values); its kind says
how its column is read (`named`: a verbatim value, as `part`; `numbered`:
the unit, as `page`; `counted`: from 1 in each item above, `0` for none, as
`acc`; `measure`: the measure columns). The defaults are the columns
`part page acc piece mn volta ts act_dur flow` (`SkeletonTable.columns_of()`
of `DEFAULT_LEVELS` is `COLUMNS`).

- (i) **page > line**: `SkeletonLevel("page", "page", "numbered", "p. ",
  "p")`, `SkeletonLevel("line", "line", "counted", "l. ", "l")`, columns
  `page line piece`. The rows `page 1, line 1` / `line 3` / `page 2, line
  0` / `page 3, line 2` expand (line the finest level, so a line between
  written ones and lines before the first written one of a page are
  ordinary lines; `line 0` a page without lines) to the six full rows
  `(page, page_inferred, line, piece)` = `("1", False, 1, None)`, `("1",
  False, 2, None)`, `("1", False, 3, None)`, `("2", False, 0, None)`, `("3",
  False, 1, None)`, `("3", False, 2, None)`; `level` is `"line"`, `levels`
  the two. `to_rows()` writes the first and last line of every page and
  the page without lines: `page 1, line 1` / `line 3` / `page 2, line 0` /
  `page 3, line 1` / `line 2`. The timeline (root `r`, length 3): pages
  `r_p1`, `r_p2`, `r_p3` named `p. 1` …; `r_p2` a plain timeline of length
  1; lines `r_p1_l1`, `r_p1_l2`, `r_p1_l3`, `r_p3_l1`, `r_p3_l2` named `l.
  1`, `l. 2`, `l. 3`, `l. 1`, `l. 2`, at 0, 1/3, 2/3, 2, 5/2 (each 1/n of
  its page): declared prefixes stay in the names. The root's `meta` is
  `{"skeleton": ["page", "line"]}`.
  `from_timeline(root, levels=…)` reads the table back; read with the
  default levels it is refused, since `line` is no default level (§8). The page implied
  between `page 1, line 1` and `page 3, line 1` warns `Page 2 is not
  written: it lies between pages 1 and 3, and is expanded as a page without
  lines`.
- (ii) **volume > page > system > measure**: `volume` named (key `v`),
  `page` numbered (prefix `S. `, key `p`), `system` counted (`sys. `, `s`),
  the measure level (`mn`, `T. `, `t`); columns `volume page system piece
  mn volta ts act_dur flow`. Rows: `volume I, page ii, system 1, piece
  Prelude, mn 1, ts 2/4` / `mn 3` / `volume II, page 1, system 1, piece
  Air, mn 1, ts 3/4` / `mn 4, volta 1` / `volta 2` / `page 2, system 0` /
  `page [3], system 2, mn 5, act_dur 2` / `system 3, mn 5, act_dur 1` /
  `mn 6, flow |]`. Expected, by the rules: volume II's page 1 restarts the
  numbering (another numeral system on a row beginning a volume); the
  measures 2 (Prelude) and 2, 3 (Air) are implied; ending 2 takes number 4
  (`4a`, `4b`, `4a` with the implicit `:|`); page 2 has no systems; page 3
  is inferred and its system 1, implied before the written system 2, has
  no measures; measure 5 is split over systems 2 and 3 (`5.1` of 2
  quarters, `5.2` of 1). Thirteen full rows `(volume, page, page_inferred,
  system, piece, mn, label, volta, ts, nominal, act_dur, flow)`: Prelude
  `1 2 3` on `I/ii/1` (2/4, 2 quarters); Air `1 2 3 4a 4b` on `II/1/1`
  (3/4, 3 quarters, `4a` volta 1 with `(":|",)`, `4b` volta 2), `II/2`
  system 0, `II/[3]` system 1 without measures, `5.1` (act 2) on system 2,
  `5.2` (act 1) and `6` (`("|]",)`) on system 3. `to_rows()` gives the
  written rows back, typed, except that `mn` is left out on the last (it
  follows the written row before it with the predicted number). Timeline
  (root `r`, length 4: volume I of 1 page, volume II of 3): volumes `r_v1`
  (`I`) at 0 and `r_v2` (`II`) at 1; pages `r_v1_pii` (`S. ii`), `r_v2_p1`,
  `r_v2_p2` (plain, no systems), `r_v2_p3` (`meta` `{"page_number":
  "inferred"}`); `r_v2_p3_s1` a plain timeline of length 1/3; measure `4b`
  is `r_v2_p1_s1_t5` (`T. 4b`), the fifth of five on the page's one system:
  at 1 + 4/5 = 9/5, length 1/5; measure `5.2` is `r_v2_p3_s3_t1` (`T. 5.2`),
  the first of two on system 3 of three: at 3 + 2/3 = 11/3, length 1/6.
  Regions `Prelude` [0, 1), `Air` [1, 4). `from_timeline(root, maps,
  levels=…)` reads the table back (the depths found from the root's
  `meta["skeleton"]`, `["volume", "page", "system", "measure"]`).
- (iii) **Invalid sequences**, each refused with the first rule broken
  (`ValueError`, exact messages pinned): two numbered levels; a named level
  after the numbered one; a counted level before it; a measure level that
  is not the last; a level whose column is a key of the full row or
  internal, which would overwrite that key or be overwritten by it: `piece`
  and the measure keys `label` and `nominal` (no level's; `mn`, `volta`,
  `ts`, `act_dur` and `flow` likewise but for the measure level's `mn`),
  `page_inferred` (the numbered level's `<column>_inferred`) and `_row`
  (any column beginning with `_`). A single level is refused when a named
  level has a prefix or a measure level's column is not `mn`. A level of
  another kind without a prefix (`None`, as the defaults) is valid, and so
  is one with any prefix.
- (iv) Levels other than the defaults take part in the minted IDs: the
  table `page 1, acc 2` declared with the default levels but an accolade
  prefix `Akk. ` names its accolades `Akk. 1`, `Akk. 2` (the default
  table's are `1`, `2`), is not equal to the default table of the same
  rows, and its content-minted root ID differs from the default table's
  (each the same on a fresh content minter), while a given seed gives both
  the same ID. Its skeleton reads back with `from_timeline(root,
  levels=…)` to the same table: the prefix is removed from the names
  before they are read.
- (v) The tables of (i), (ii), (vi), (viii) and (ix) round-trip as §6
  states (`to_rows()` a fixpoint, re-expanding without warning).
- (vi) **page > column > line**, two counted levels: `column` counted
  (column `col`, prefix `col. `, key `c`) between page and line. Rows:
  `page 1, col 2, line 2` / `col 3, line 0` / `page 2, col 0` / `page 3,
  line 1` / `line 2`. By the rules: column 1 of page 1, implied before the
  first written column and above the finest level, is a column without
  lines; line 1 of column 2, implied below the finest written line, is an
  ordinary line; `col 3, line 0` a column without lines, the last of page 1
  (rule 3); `col 0` a page without columns; page 3's row writes no column,
  so it begins column 1, and `line 2` stays in it. Seven full rows `(page,
  page_inferred, col, line, piece)`: `("1", False, 1, 0, None)`, `("1",
  False, 2, 1, None)`, `("1", False, 2, 2, None)`, `("1", False, 3, 0,
  None)`, `("2", False, 0, None, None)`, `("3", False, 1, 1, None)`, `("3",
  False, 1, 2, None)`; `level` `"line"`. `to_rows()` leaves out column 1
  of page 1 (an item without items that is not the last of its page is
  implied again) and writes every column's first and last line:
  `page 1, col 2, line 1` / `line 2` / `col 3, line 0` / `page 2, col 0` /
  `page 3, col 1, line 1` / `line 2`. The timeline (root `r`, length 3):
  page 1's three columns are 1/3 each, column 2's two lines 1/6 each;
  page 3's one column is the whole page, its two lines 1/2 each. Items
  (ID, name, start, length, segment line): `r_p1` `p. 1` 0 1 yes;
  `r_p1_c1` `col. 1` 0 1/3 no; `r_p1_c2` `col. 2` 1/3 1/3 yes; `r_p1_c2_l1`
  `l. 1` 1/3 1/6 no; `r_p1_c2_l2` `l. 2` 1/2 1/6 no; `r_p1_c3` `col. 3` 2/3
  1/3 no; `r_p2` `p. 2` 1 1 no; `r_p3` `p. 3` 2 1 yes; `r_p3_c1` `col. 1` 2
  1 yes; `r_p3_c1_l1` `l. 1` 2 1/2 no; `r_p3_c1_l2` `l. 2` 5/2 1/2 no.
  `from_timeline(root, levels=…)` reads the table back.
- (vii) **A keyed table of declared levels**: the rows `page 3, col 1,
  line 2` / `page 1, col 3, line 0` / `page 2, col 0` / `page 1, col 2,
  line 2`, every one writing page and the counted columns down to a `0`,
  are keyed, so they are sorted by page and the counted numbers (`1 2 2`,
  `1 3 0`, `2 0`, `3 1 2`) before they are expanded. Read in that order they
  are table (vi) (line 1 of column 2 and line 1 of page 3's column 1
  implied as ordinary lines, column 1 of page 1 as a column without
  lines): the two tables compare equal.
- (viii) **volume > part > page**, two named levels: `volume` (key `v`)
  and `part` (key `""`, the default part's) above the page. Rows: `volume
  A, part Front, page i` / `page iii` / `part Main, page 1` / `page [3]` /
  `volume B, part Main, page 4` / `page 5`. By the rules: page ii is
  implied (the page is the finest level: an ordinary page, no warning);
  `part Main, page 1` begins a part in another numeral system, so the
  numbering restarts; page 2 is implied and page 3 inferred; volume B
  begins with a part of its own named `Main` (a part is written once in
  its volume), and its page 4 continues the numbering (a later number of
  the same numeral system). Eight full rows `(volume, part, page,
  page_inferred, piece)`: `A Front i`, `A Front ii`, `A Front iii`, `A Main
  1`, `A Main 2`, `A Main 3` (inferred), `B Main 4`, `B Main 5`, none
  inferred but page 3, piece None; `level` `"page"`, `levels` the three.
  `to_rows()` writes the first page, the page before the restart (`iii`),
  every page beginning a part or volume, the inferred page and the last:
  the six written rows, typed (`page iii`, `page [3]`). The timeline (root
  `r`, length 8): volumes `r_v1` (`A`) at 0 of length 6 and `r_v2` (`B`)
  at 6 of length 2; parts `r_v1_1` (`Front`) at 0 of length 3, `r_v1_2`
  (`Main`) at 3 of length 3, `r_v2_1` (`Main`) at 6 of length 2; pages
  `r_v1_1_pi` (`p. i`) at 0, `r_v1_1_pii`, `r_v1_1_piii`, `r_v1_2_p1` at 3,
  `r_v1_2_p2`, `r_v1_2_p3` (`meta` `{"page_number": "inferred"}`) at 5,
  `r_v2_1_p4` at 6, `r_v2_1_p5` at 7, every page a plain timeline of
  length 1. Without the volume column (the first four rows, no `volume`)
  the volume level is not used: `levels` are part and page, the six full
  rows have volume None, the root's segments are the parts `r_1` (`Front`)
  and `r_2` (`Main`); its root's `meta` is `{"skeleton": ["part",
  "page"]}`, so both read back with `from_timeline(root, levels=…)` of the
  three levels, the second without a volume.
- (ix) **page > measure**, no counted level: rows `page 1, piece A, mn 1,
  ts 3/4` / `mn 3` / `page 2` / `flow :|`. Measure 2 is implied on page 1
  (in the item of the measure before it), page 2's row without `mn` is
  measure 4, the next row measure 5 with `:|`. Five full rows `(page,
  page_inferred, piece, mn, label, volta, ts, nominal, act_dur, flow)`:
  `("1", False, "A", n, "n", None, "3/4", 3, 3, ())` for n = 1, 2, 3, `("2",
  False, "A", 4, "4", None, "3/4", 3, 3, ())`, `("2", False, "A", 5, "5",
  None, "3/4", 3, 3, (":|",))`. `to_rows()`: `page 1, piece A, mn 1, ts
  3/4` / `page 2, mn 4` / `flow :|` (measure 3 is the default successor;
  page 2's first measure writes its number, since the measure before it is
  not written; measure 5 follows the row before it with the predicted
  number). Timeline (root `r`, length 2): page `r_p1` of three measures
  `r_p1_m1`, `r_p1_m2`, `r_p1_m3` (`m. 1` … `m. 3`) at 0, 1/3, 2/3, page
  `r_p2` of `r_p2_m1` (`m. 4`) at 1 and `r_p2_m2` (`m. 5`) at 3/2, each
  1/2; region `A` [0, 2). `from_timeline(root, maps, levels=…)` reads the
  table back.
- (x) **A finest counted column of zeros only.** Without a measure column,
  the rows `page 1, line 0` / `page 2, line 0` (page > line) state two
  pages without lines, the very skeleton of `page 1` / `page 2`: the line
  column is the finest written one and writes only `0`, so the table does
  not use the line level. It is equal to the table of `page 1` / `page 2`
  (`level` `"page"`, full rows `("1", False, None, None)`, `("2", False,
  None, None)`) and reads back from its timeline equal. Declared page >
  column > line, the same rows give columns without lines: the column
  level, above the line, is the finest used (`level` `"column"`, full rows
  `("1", False, 1, None, None)`, `("2", False, 1, None, None)`, each page
  of one column), and they read back equal. With the default levels,
  `page 1, acc 0` / `page 2, acc 0` is the page-level table of `page 1` /
  `page 2` (`to_rows()` `page 1` / `page 2`), and its root's `meta` is
  `{"skeleton": ["page"]}`: the levels used, not those declared. A column of zeros that is not
  the finest written (a counted column above a written one, or any beside
  a measure column) is used as before.

The loader reads a table of declared levels (`tests/loader/tabular/`, its
README).

### 8. Reading a skeleton back (`test_skeleton_levels.py`)

`from_timeline(timeline, measure_maps=None, *, levels=DEFAULT_LEVELS)`
reads the depths below the root as the levels its `meta["skeleton"]` names,
each looked up by name in *levels*; a name is a label once the level's
prefix, if it has one, is removed. Each case below takes the skeleton of
`page 1, acc 2` (root `k`, default levels) or a timeline built by hand, and
is refused with a `ValueError` whose message is pinned exactly:

- no `meta["skeleton"]` (a root of the same segments built without it);
- a `meta["skeleton"]` that is no list of strings (`"page"`);
- a name *levels* do not declare (`line`, the root of §7 (i) read with the
  defaults), the message listing the declared names;
- names out of the levels' order or twice (`["accolade", "page"]`,
  `["page", "page"]`);
- no numbered level (`["accolade"]`);
- a counted level skipped (`["page", "measure"]` with the defaults: a table
  of measures uses every counted level);
- a tree deeper than the levels named (the skeleton of `page 1, acc 2`
  stating `["page"]`);
- a named item without units (a root stating `["part", "page"]` whose one
  segment, `X`, has no segments);
- a unit's or measure's name not beginning with its level's prefix, as
  before (the default levels but the page's prefix `p. `, reading the page
  named `1`; a counted item's number is its position, its name is not
  read).

### 9. Endings numbered as printed (`test_skeleton_endings.py`)

The number of a measure in an ending is a label: an edition prints what it
prints, and a valid number is never refused for a canonical one. The case
follows G. Henle's Urtext of Beethoven's Op. 106, first movement, whose
six-bar first ending, crossing an accolade break, is numbered 118–123 after
measure 119, so that its first bar carries a number below the bar before
it. Rows: `page 230, acc 1, piece I, mn 117, ts 2/2` / `mn 119` / `mn 118,
volta 1` / `volta 1` / `page 231, acc 1, mn 120, volta 1` / three times
`volta 1` / `mn 120, volta 2` / three times `volta 2` / `mn 124`. What
proves that the numbers are kept and nothing else moves:

- the expansion, rendered as in §1, is `117 118 119 118a 119a` (page 230)
  and `120a 121a 122a 123a{:|} 120b 121b 122b 123b 124` (page 231): 118 is
  implied by the written 119 as before, the first ending's 118 implies
  nothing (it lies below), the implicit `:|` closes the first ending, and
  the second ending keeps its written 120;
- `to_rows()` writes the row of 119, since the ending's 118 no longer
  implies the measures before it: `page 230, acc 1, piece I, mn 117, ts 2/2`
  / `mn 119` / `mn 118, volta 1` / `volta 1` / `page 231, acc 1, mn 120,
  volta 1` / 3 × `volta 1` / `mn 120, volta 2` / 3 × `volta 2` / `mn 124`;
  these rows read back to the same table;
- the measure map of piece `I` counts its 14 measures through, whatever
  their numbers: `count` 1–14 against `number` `117 118 119 118 119 120 121
  122 123 120 121 122 123 124`, measure 119 going on to the first measure of
  either ending (`ed_p230_a1_m4`, `ed_p231_a1_m5`) and 123a back to the
  piece's start; its floating measures count through as well, quarter 12
  (118a) reading `4.0`, 14 reading `4.5`, 36 (120b) `10.0` and 52 (124)
  `14.0`;
- the skeleton names the measures of page 230 `117 118 119 118a 119a`, and
  skeleton and measure map, written as a manifest and read back, give the
  same table.

A later ending implies no measures, since it follows the ending before it
directly: `page 1, acc 1, piece A, mn 1, ts 4/4` / `mn 3, volta 1` / `mn 9,
volta 2` / `mn 10` expands to `1 2 3a{:|} 9b 10`, five measures counted 1–5
(numbers 1, 2, 3, 9, 10), and is written back as given; measures 4–8
implied between the endings, outside both, would break the line.

Outside endings the rows keep their reading order: a measure without
`volta` numbered below the one before it is refused as before (§5), as is
one with the number of the ending measure before it (`page 1, acc 1, piece
x, mn 16, volta 1` / `mn 16`: `measure 16 follows measure 16 in ending 1`),
since no split bar runs out of an ending.

### 10. Extra columns (`test_skeleton_extra_columns.py`)

A column outside the levels' is valid data and is never refused for it: it
is an extra column, whose cells go into the `meta` of the skeleton's items
and come back from it. What proves it is a table whose every extra cell can
be found again, by hand, in the full rows, the compressed rows and the
timelines' `meta`, and survives the manifest. Rows: `pdf_page 1, page 227,
acc 1, piece I, mn 1, ts 3/4` / `mn 2, note fermata` / `acc 2, mn 4` /
`pdf_page 2, page 228, acc 1, mn 6` / `pdf_page 3, page 229, acc 0` /
`pdf_page 4, page 230, acc 1, mn 8`. Its measures, by the rules alone: page
227 accolade 1 `1 2 3`, accolade 2 `4 5`, page 228 accolade 1 `6 7`, page
229 without accolades, page 230 accolade 1 `8`.

- (i) **Of a level** (`meta_levels={"pdf_page": "page"}`): every full row
  of a page carries its `pdf_page` (the five of page 227 `"1"`, the two of
  228 `"2"`, page 229's own row `"3"`, page 230's `"4"`); `note` is
  `"fermata"` on measure 2 alone and None on every other row; the table's
  `meta_levels` is `{"pdf_page": "page"}`. `to_rows()` writes `pdf_page` on
  each page's first row and `note` on measure 2's row, which then needs no
  `mn` (it writes another cell): `page 227, acc 1, piece I, mn 1, ts 3/4,
  pdf_page 1` / `note fermata` / `acc 2, mn 4` / `page 228, acc 1, mn 6,
  pdf_page 2` / `page 229, acc 0, pdf_page 3` / `page 230, acc 1, mn 8,
  pdf_page 4`, which read back (with the same `meta_levels`) to the same
  table. The skeleton's pages carry `meta` `{"pdf_page": "1"}` … `{"pdf_page":
  "4"}`, the measure `ed_p227_a1_m2` `{"note": "fermata"}`, no other
  timeline any; written as a manifest and read back, skeleton and measure
  maps give the same table, its `meta_levels` read off the pages.
- (ii) **Of the row's item** (no `meta_levels`): the same rows put
  `pdf_page` on the item each row stands for: measures 1, 6 and 8 and the
  page 229 without accolades, None elsewhere; the skeleton's pages 227, 228
  and 230 carry no `meta`, measure `ed_p227_a1_m1` `{"pdf_page": "1"}`, page
  229 `{"pdf_page": "3"}`; this table too survives its compressed rows and
  the manifest. A column given the finest level (`{"note": "measure"}`)
  states the same as one given none: the two tables are equal.
- (iii) **Refusals** (exact messages): a key a full row uses itself
  (`label`); a second value of a column in one item of its level
  (`pdf_page 9` on the row `acc 2, mn 4` of page 227, which holds `"1"`); a
  column of a level the row does not reach (`{"pdf_page": "accolade"}` on
  the row of page 229 without accolades); `meta_levels` naming a column of
  the levels (`page`) or a level they do not declare (`volume`); a cell that
  is neither a string nor a number (a list).

The loader carries extra columns from a file and passes `meta_levels`
(`tests/loader/tabular/`, its README).

## Canonical choices of `to_rows()`

Stated in the module docstring ("The compressed form") and pinned by the
round trips: page level writes a row for the first and last page, every
page beginning a part or piece, every inferred page and the pages on either
side of a restart of the numbering, each with `page`; accolade level writes
every page's first and last accolade, every accolade beginning a piece and
every page without accolades (`acc 0`), `page` on a page's first row and
`acc` on every row; measure level writes a
row for every accolade's first measure, every piece's first and last
measure and every measure that is no default successor; `mn` is left out
only on a row directly after the written row before it whose number is the
predicted one and which begins neither an accolade nor a piece; `ts` on a
piece's first measure and on every change; flow words lower case, the
implicit `:|` left out; a page without accolades as `acc 0`.

The skeleton of pages 82–84 is also written as a manifest and read back
(`to_dict` / `from_dict`): the manifest read writes the same dict, and reads
back to the same table, so nothing the table needs is lost in the format.

A skeleton whose lines mix segment lines and plain timelines (the whole
sample: pages without accolades beside pages with accolades) is written as a
manifest and read back the same way. It needs the format to accept a segment
line whose segments are of both kinds.
