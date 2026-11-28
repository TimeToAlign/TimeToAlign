# Skeleton table tests

Tests of `timetoalign.timelines.skeleton.SkeletonTable`: the table of an
edition's parts, pages, accolades and measures, its expansion, its compressed
form, the skeleton timeline it builds, the measure maps of its pieces and the
way back from timeline and maps to the table. The loader
(`SkeletonTableLoader`) is tested in `tests/loader/tabular/` (its README,
section "SkeletonTableLoader"), on the files of this folder.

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
ID is `ed_p83_a3_m3`; names `p. 83`, `acc. 3`, `m. 13`. Regions `3`, `4`, `5` lie at
[0, 1), [1, 2), [2, 3). The repeat signs are checked through the registry's
own `place_of` (where each destination goes on), so the representation is
proved by what the flow engine reads, not by element counts: the repeat ends
at 7/18, 1, 3/2, 2, 5/2, 3 go on at 0, 7/18, 1, 3/2, 2, 5/2 (piece 3: end of
m. 12 to its start, end of m. 32 to m. 13; pieces 4 and 5: end of m. 16 to
their starts, end of m. 32 to m. 17); a section break lies at 1 and at 2
(the starts of pieces 4 and 5) and nowhere else. The default flow plays
`[0, 7/18) [0, 1) [7/18, 3/2) [1, 2) [3/2, 5/2) [2, 3) [5/2, 3)`.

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
root's ID and the full rows, fresh for each build: the same table builds
the same region and element IDs whether `create_timeline()` runs first,
after `create_measure_maps()` or twice (checked on the flow table above,
`timeline_id="e"`, against a second table of the same rows built after
`create_measure_maps()`). Two different tables built in separate processes
therefore never share an ID: the two tables of one piece each (piece Z,
p. 1, 2/4, `:|` at m. 9; piece Q, p. 40, 3/8, `:|` at m. 16) are built and
written as manifests by two child interpreters, read back here and join one
`AlignmentBundle` (slow: it starts interpreters).

### 3. Fewer columns (`test_skeleton_table.py`)

- (i) Page only: `part 1722, page 1` / `page 44` / `part 1725, page 45` /
  `page 132` / `part Anhang, page 133` / `page 138` give 138 pages in three
  parts of lengths 44, 88, 6 (IDs `nba_1`, `nba_2`, `nba_3`), and compress to
  the four rows `part 1722, page 1` / `part 1725, page 45` / `part Anhang,
  page 133` / `page 138` (a part's row writing a later page implies the pages
  between, which stay in the part before).
- (ii) Page + acc: `page 1, acc 1` / `acc 4` / `page 2, acc 0` /
  `page 3, acc 1` / `page 4, acc 2`: pages of 4, 0, 1 and 2 accolades
  (compressed: the same rows with page 4 written as `acc 1` and `acc 2`); page 4
  accolade 2 at 3 + 1/2; the page without accolades is a plain
  `ContinuousLogicalTimeline` of length 1 with no children, not a segment
  line (an item without sub-items is a plain child of its share, at every
  level). Likewise, at measure level, `page 1, acc 3, mn 1` / `mn 2` gives
  accolades 1 and 2 as plain timelines of length 1/3 (`g_p1_a1`, `g_p1_a2`,
  at 0 and 1/3) and accolade 3 as a segment line of the measures `g_p1_a3_m1`,
  `g_p1_a3_m2`; both tables read back from their timelines.
- (iii) + piece: `page 1, acc 1, piece A` / `acc 3, piece B` / `acc 4` /
  `page 2, acc 0` / `page 3, acc 1, piece C` / `page 4, acc 2`: regions A
  [0, 1/2), B [1/2, 2), C [2, 4).
- (iv) Roman pages: `part Vorrede, page I` / `page XII` / `part Choräle,
  page 1` / `page 3`: page `1` lies at 12 on the root (ID `b_2_p1`), page
  `XII` at 11 (`b_1_pXII`); compressed, `page XII` is kept, since the
  numbering restarts after it.
- (v) `page [125]` at page level gives label `125`, `page_inferred`, and
  `meta {"page_number": "inferred"}` on its timeline; implied pages continue
  case and are printed (`x`, `[xii]`, `xv` give `x xi xii xiii xiv xv`, only
  `xii` inferred); at accolade level `page 124, acc 1` / `page 126, acc 1`
  warns once, for page 125.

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
  `page 1, acc 1` / `acc 2`: row 2);
- `create_measure_maps()` on a table without `ts`;
- a cell that is no column (`bar`), a part and a piece written twice, a
  measure on a page without accolades;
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

For every table above: `to_rows()` is a fixpoint
(`from_rows(t.to_rows()).to_rows() == t.to_rows()`), it re-expands to the
same full rows (`expand_rows(t.to_rows()) == t.expand()`) without any
warning (pages without accolades are written `acc 0`), and
`SkeletonTable.from_timeline(t.create_timeline(), t.create_measure_maps()) == t`
(without the maps for tables without `ts`). The sample's compressed form is
pinned row for row; it differs from the hand-written sample only where the
canonical form says so (`mn` left out on a row directly after the written
row before it, `acc 0` rows for the implied pages).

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
