# Changelog

## 0.1.0 (2026-12-08)


### ⚠ BREAKING CHANGES

* MatchClaimField._anchor_array is replaced by _node_array; the refusal of CHUNK on a claim that is not synchronous is removed, and MatchClaim.from_events makes a node without an id CHUNK on any claim.
* the MatchClaim table has no timeline_a_id, timeline_b_id, event_a_id, event_a_name, event_b_id, event_b_name, start_anchor or end_anchor column; its nodes column holds them.
* MatchClaim.timeline_a_id, timeline_b_id, start_anchor, end_anchor, event_a_id, event_a_name, event_b_id, event_b_name and chunk_sides are removed; MatchClaim.nodes, chunk_nodes, nodes_on and get_intervals_for are added; MatchClaim.anchors is a method.
* read a MIDI file's notes alike in every load and keep the stated quarter tones
* name every MIDI pitch column midi_pitch and store IEEE 1599 pitches as spelled pitches
* store spelled pitch on the line of fifths and read MIDI files without guessed spelling
* state Performance Precision note-level rows as alignment anchors
* write a package's tables in a chosen Parquet layout, size-based parts by default
* report what an update removes and refuse writing a bundle naming it
* registry files hold locator as a list of {name, value} steps instead of a string and no vanished_in column; locate() takes (name, value) steps and a key= keyword instead of a pointer string, and locators() takes the steps column-wise; EventRegistry.filter takes no vanished argument; an update deletes the rows it no longer finds; KEY_MARK and loader._xml.element_paths are removed.
* MatchClaim tables are written without the timetoshare:provenance schema metadata, every row holding its own provenance; a table whose rows share a provenance only through that metadata is read without it.
* the score loaders write event_type "ScoreNote" (and "MidiNote" for a MIDI file read by PartituraLoader or Music21Loader) where they wrote "Note". A note whose id the source does not state is minted under the type's prefix (scorenote_..., midinote_...). Code comparing the event_type column with the literal "Note" finds none of these rows; filter(event_type="Note") keeps the notes of every type.
* the MIDI loaders (PerformanceMidiLoader and ScoreMidiLoader, both parsers; MidiEventType.NOTE), SoloLoader and the MIDI-pitch sides of ParangonadaLoader, PerformancePrecisionLoader and MpmLoader write event_type "MidiNote"; EepNotesLoader and the IEEE 1599 logically organised symbols write "ScoreNote". Their minted event IDs take the type's prefix (midinote_..., scorenote_...). Tables that compared event_type with the literal "Note" find none of these rows; filter by event_type="Note" to keep every type of note. get_field of a ScoreNote no longer reads rows typed "Note" that state staff and voice.
* BeatGrid, BeatGridSegment and GridBeat are removed, and RekordboxLoader.create_beatgrid()/create_beatgrids() with them; use create_metric_map()/create_metric_maps() and the reading's get_addressed_ticks().
* hold a timeline's metric map and read and write it in manifests
* merge the quarters-to-measure-count maps into MeasureMap
* the items of a skeleton built with the default levels are named by their bare labels (`83`, `3`, `13`) instead of `p. 83`, `acc. 3`, `m. 13`, and `SkeletonTable.from_timeline` requires the root's `meta["skeleton"]`, which skeletons built before this change lack.
* SegmentLine[T] takes the segments' timeline class only; SegmentLine[SegmentLine[T]] raises TypeError, and a nested line is a SegmentLine[T] holding segment lines.
* adjacent records with one number join even when no `next` links them and their nominal lengths differ, which changes the ordinals of the floating measures that follow.
* read Listen Here! recordings as seconds timelines
* every conversion map mints the cmap prefix
* score timelines carry no ticks C-Map by default; pass ppq to ScoreStore.create_timeline() or get_cmaps() to attach one.

### Features

* a placed chunk knows its FlowMap entry; look up the chunk at a played position ([d5d2c3e](https://github.com/TimeToAlign/TimeToAlign/commit/d5d2c3ea0af370ef34d5460d55362a3cd313fac3))
* accept a name on a CHUNK side of a MatchClaim ([edebc9b](https://github.com/TimeToAlign/TimeToAlign/commit/edebc9bf94034bb3a5b79b2e146e2a740297e866))
* add MidiNote, the note a MIDI pitch states, and name concrete note types ([7c0167c](https://github.com/TimeToAlign/TimeToAlign/commit/7c0167c396c800e955fd0ffb2d85e94883a49f64))
* **bundle:** record a block's stacks from its MatchClaims ([48eaebf](https://github.com/TimeToAlign/TimeToAlign/commit/48eaebf19020711bd87e27c7cf04ab81169e4b54))
* carry a skeleton table's extra columns into its items' meta ([fc27215](https://github.com/TimeToAlign/TimeToAlign/commit/fc272155c87cb23a13acfddbc0b8b98e407b3b88))
* carry extractions with the events loaders read, and locate Boxes and table rows ([fb5e10e](https://github.com/TimeToAlign/TimeToAlign/commit/fb5e10e1113a75979f62d31238ee3eb677cf8998))
* compare a reading's measures with the timeline's MeasureMap ([8b44768](https://github.com/TimeToAlign/TimeToAlign/commit/8b44768e601b6a1a500075d12d1728870c9f5744))
* **core:** add the logical unit ordinals for positions in a printed layout ([a157058](https://github.com/TimeToAlign/TimeToAlign/commit/a157058649c9adb145c0293ffdc871fe1fa8be4d))
* create virtual timelines that apply a conversion map ([111f0a4](https://github.com/TimeToAlign/TimeToAlign/commit/111f0a4f77f841ed46352dea8a5042202cffa549))
* every conversion map mints the cmap prefix ([69488e6](https://github.com/TimeToAlign/TimeToAlign/commit/69488e6e531d1ac2f775bd7dea69d607875fc62d))
* export NoMetricReadingError from timetoalign.timelines and the root package ([3e7b04e](https://github.com/TimeToAlign/TimeToAlign/commit/3e7b04ebfee789cfbf9aa63c77458bd4000f94ba))
* export RowOutsideExcerpt from timetoalign.loader.alignment ([6dda842](https://github.com/TimeToAlign/TimeToAlign/commit/6dda842960f9d7d7f3d5011b10d3a2b1be38d5b7))
* export the metric map's beat readers and MeasureMap comparison ([387d69e](https://github.com/TimeToAlign/TimeToAlign/commit/387d69e908bf14bafdff765ab6cf8929c084a4e8))
* **flow:** report the findings of every convention, with the cause of a stretch single playback leaves out ([4f255ac](https://github.com/TimeToAlign/TimeToAlign/commit/4f255ac70532d7f01613d9ea076c567622521735))
* generate a metric map's default reading from a measure map's signatures ([e213d28](https://github.com/TimeToAlign/TimeToAlign/commit/e213d285dfbb24b9c3b3197b02dc2b64e5751e6a))
* give MTD's alignment as Projections of the EDM-corr notes on the excerpt ([11a971f](https://github.com/TimeToAlign/TimeToAlign/commit/11a971fdc1bd44b4202b3431061699223fcd68cb))
* **graphical:** build a volume of pages with and without accolades ([b4faeef](https://github.com/TimeToAlign/TimeToAlign/commit/b4faeef1cfc9ecbe8b4262efc0276bcbe91359e6))
* hold a timeline's metric map and read and write it in manifests ([b3e7d18](https://github.com/TimeToAlign/TimeToAlign/commit/b3e7d18121eb30aa59140a6271a560feca602760))
* hold and write the parses MatchClaim nodes name ([b11ab37](https://github.com/TimeToAlign/TimeToAlign/commit/b11ab371e3c3f5036676680652a25c5ecb9590dc))
* hold MatchClaims and events on virtual timelines ([563586b](https://github.com/TimeToAlign/TimeToAlign/commit/563586bb158dd7eb927e0a33854e3833cec7d3e0))
* join a split bar numbered as two measures and warn about measures that do not add up ([1c9c0ad](https://github.com/TimeToAlign/TimeToAlign/commit/1c9c0ad07c4564463653bade923ae0935f288714))
* keep names out of the registry and write packages through the public registry doors ([1c6a1fe](https://github.com/TimeToAlign/TimeToAlign/commit/1c6a1fe286b8ff68928e2182adf500e679543974))
* keep the parse of a reading that made no events ([cd01336](https://github.com/TimeToAlign/TimeToAlign/commit/cd01336493a69c50e1ca00e01b2134ba3c289b04))
* let a segment line hold segment lines and plain segments side by side ([7d5331f](https://github.com/TimeToAlign/TimeToAlign/commit/7d5331f0db6c706c01a180fccb15efd093bc46a6))
* let a skeleton table declare its own levels, part, page, accolade and measure by default ([4b1a4ab](https://github.com/TimeToAlign/TimeToAlign/commit/4b1a4ab31d427185fd9c684ef98b271a27daccd7))
* let the skeleton table loader take the root's ID ([132bbb5](https://github.com/TimeToAlign/TimeToAlign/commit/132bbb53524cae09ba6c8a759a96112721b9ff86))
* load Musical Theme Dataset themes as an AlignmentBundle with MtdLoader ([62850da](https://github.com/TimeToAlign/TimeToAlign/commit/62850da78938ace852e1cafdbb34b7a928dd47f6))
* **loader:** build a score timeline without its events ([5140879](https://github.com/TimeToAlign/TimeToAlign/commit/5140879969786c55abceba88ebdc23b87c8fdaa9))
* **loader:** load skeleton tables from CSV and TSV files ([c497da1](https://github.com/TimeToAlign/TimeToAlign/commit/c497da1e602528de7055f27dc51b13b75cfb527e))
* **loader:** messages about a source given while a timeline is created join its parse log ([9cf05fd](https://github.com/TimeToAlign/TimeToAlign/commit/9cf05fd121fc34e428921dcb2de7b24f0b9c0c3d))
* **loader:** MPM and parangonada readings record their parse logs ([8b2f21b](https://github.com/TimeToAlign/TimeToAlign/commit/8b2f21b424bf9187794b5845ec5f42800e807b4e))
* **loader:** read sources directly from ZIP archive members ([43ea024](https://github.com/TimeToAlign/TimeToAlign/commit/43ea024064aa38263afdb29936a836544cba3706))
* **loader:** record the messages given while a source is read as its parse's log ([da60bef](https://github.com/TimeToAlign/TimeToAlign/commit/da60bef52b247b9beeb60f0eafb7143db1087b28))
* loaders mint every id from one minter seeded by their source ([c8a06be](https://github.com/TimeToAlign/TimeToAlign/commit/c8a06be38edbf38efc1b835ce5a5d5ef152b1827))
* locate every loaded event by its place and the key its source states ([bb7a81b](https://github.com/TimeToAlign/TimeToAlign/commit/bb7a81b3b20e6e53622189e7eb5e7586973062ee))
* locate the Projections a MAPS file makes in the file and its extraction ([c3e29e2](https://github.com/TimeToAlign/TimeToAlign/commit/c3e29e2050d4de5804b1897ce412906bff8e5e57))
* MIDI timelines carry the file's tempo map and bars ([7546aeb](https://github.com/TimeToAlign/TimeToAlign/commit/7546aeb65d56ccb360d7229caeefea59f03a53ba))
* **midi:** log the overlapping notes whose ends first on, first off decides ([4ac1dff](https://github.com/TimeToAlign/TimeToAlign/commit/4ac1dffaec19a9375ef3bc3138e6d15e944bf66d))
* mint event, timeline and MatchClaim ids from seeded minters ([7d5fe37](https://github.com/TimeToAlign/TimeToAlign/commit/7d5fe37db1a8dad202e43cc0dbb5e5d4dfe79971))
* mint every id at construction and refuse collisions without renaming ([5187587](https://github.com/TimeToAlign/TimeToAlign/commit/5187587818015f1f602a278ce7292faf5e429e14))
* model metric maps of meters, hypermeters, readings and tempo maps ([8a1d9eb](https://github.com/TimeToAlign/TimeToAlign/commit/8a1d9eb61d63a407e35575d6a314f019292baa69))
* MtdLoader makes one timeline per MTD file, grouped by encoding ([f52ae9a](https://github.com/TimeToAlign/TimeToAlign/commit/f52ae9ae1b49c0a2aa19f98cdc6419a5edd75348))
* **mtd:** MatchClaims between a theme's MIDI encodings ([48d33b3](https://github.com/TimeToAlign/TimeToAlign/commit/48d33b31ad14c6b0e47fb25271554c74473cd8ab))
* **mtd:** place alignment rows outside the excerpt on the CD track ([079d572](https://github.com/TimeToAlign/TimeToAlign/commit/079d5726181e685fef4ac43b70e5da4e23fc3dc7))
* **mtd:** read MTD's CSV note lists as notes on the timelines they describe ([2fdc1ed](https://github.com/TimeToAlign/TimeToAlign/commit/2fdc1ed0914f167eb5449b18533f7ca58572bd67))
* name a parse's source at the address its files are published ([2035576](https://github.com/TimeToAlign/TimeToAlign/commit/20355769210590b8e32de3233536f709dd713ae8))
* name a skeleton's items by their bare labels and state its levels on the root ([499b3a0](https://github.com/TimeToAlign/TimeToAlign/commit/499b3a00d05b9f637c265d4636785f50beb77cc8))
* name every MIDI pitch column midi_pitch and store IEEE 1599 pitches as spelled pitches ([37d0825](https://github.com/TimeToAlign/TimeToAlign/commit/37d0825f2697719366dda8de29f57944465edf03))
* name MatchClaim sides without an event by the sentinels NOMATCH and CHUNK ([ceb2bd7](https://github.com/TimeToAlign/TimeToAlign/commit/ceb2bd7c72a4a3854d077709ab5942619a4258eb))
* name the alignment file's parse on MTD's Projections ([8f9b21e](https://github.com/TimeToAlign/TimeToAlign/commit/8f9b21eb358206af6d08b22d612e7f42fa66bca7))
* one event table per timeline tree; joins keep each row's number type ([3209969](https://github.com/TimeToAlign/TimeToAlign/commit/3209969054454e25157308d693d4931d0b3b0df8))
* **package:** write every table under tables/ by default ([a33fac3](https://github.com/TimeToAlign/TimeToAlign/commit/a33fac3c3eda577afaba542ca79988ee86d0d10f))
* per-row number-type column kernels and one cell validator ([fa4faa3](https://github.com/TimeToAlign/TimeToAlign/commit/fa4faa3aca106dfdff9484bc2e294e6bfdf1e852))
* Projections as registry rows, parses for extractions ([4d417fc](https://github.com/TimeToAlign/TimeToAlign/commit/4d417fc20301c3f3f981427a6afad197502fdc00))
* public registry doors for writers, package readers and updates ([4e2de37](https://github.com/TimeToAlign/TimeToAlign/commit/4e2de371247c8817564ce2028574b86e9134c24a))
* read Audiveris books as scores and page layouts ([2a45f90](https://github.com/TimeToAlign/TimeToAlign/commit/2a45f90312af8be9df8c37110182c5d55f361324))
* read beat tables and TiLiA beat timelines as metric maps ([fa4bf5c](https://github.com/TimeToAlign/TimeToAlign/commit/fa4bf5c2bd2d199c08d5848b5980174f273ce118))
* read each measure's time signature from a Verovio timemap's meterSig ([744beda](https://github.com/TimeToAlign/TimeToAlign/commit/744beda34141191b038d42f1a73f7d2d2f2e9e01))
* read every table resource of a type and folder resources of a package ([d3ce7c5](https://github.com/TimeToAlign/TimeToAlign/commit/d3ce7c5d5f6be453ef1fe0c9ebaad2a83a72e0d3))
* read Listen Here! recordings as seconds timelines ([99bd90c](https://github.com/TimeToAlign/TimeToAlign/commit/99bd90c4bac03844b7788c24f6fae2df7c35a32d))
* read the records of one measure number as one floating measure ([49f5dc4](https://github.com/TimeToAlign/TimeToAlign/commit/49f5dc40960cdd00b952af71d147d824b6119739))
* read, set and write the item order of an AlignmentBundle ([868ffdf](https://github.com/TimeToAlign/TimeToAlign/commit/868ffdfee1830daa5b705942c5237bc8e8ab3205))
* record an extraction per source file and a locator per event in the loaders ([f53f2ea](https://github.com/TimeToAlign/TimeToAlign/commit/f53f2eae5b7e287a9eaba386a987a2a94c7e9aee))
* **registry:** a timeline holds the parses it was read from that no row names ([0a6c634](https://github.com/TimeToAlign/TimeToAlign/commit/0a6c6348d0ae387e4594bbba6409e6765aa44632))
* **registry:** let a held parse take the log of its run ([157f07e](https://github.com/TimeToAlign/TimeToAlign/commit/157f07efec3825ee46aedfd6a5c1c3f9a40ad93b))
* report what an update removes and refuse writing a bundle naming it ([709d500](https://github.com/TimeToAlign/TimeToAlign/commit/709d500c5964f705b3a4443f3267ce6dce60e060))
* seeded random-id minter, whole-id pattern resolution ([cb038ba](https://github.com/TimeToAlign/TimeToAlign/commit/cb038ba1647e0d66eba3b01c811c5a161f2d0c16))
* set aside MTD alignment rows outside the excerpt ([e9c929e](https://github.com/TimeToAlign/TimeToAlign/commit/e9c929e206423394a529e504bc669e003594d324))
* shift a float position by an offset exactly in decimal ([3670ff5](https://github.com/TimeToAlign/TimeToAlign/commit/3670ff53bc258a5531025d478789b0547422eb18))
* state each MatchClaim's provenance in its own row ([fc79a9b](https://github.com/TimeToAlign/TimeToAlign/commit/fc79a9bb61fe34688045cd05547b44bdbbe242a9))
* store spelled pitch on the line of fifths and read MIDI files without guessed spelling ([abbf197](https://github.com/TimeToAlign/TimeToAlign/commit/abbf19708e66e05fe8bd679a1c502806319b9de9))
* **timelines:** read skeleton tables of an edition's pages, accolades and measures ([709e632](https://github.com/TimeToAlign/TimeToAlign/commit/709e63242ad203cb81ff31fb371f4a66a6c6d9d4))
* virtual timelines as group members, FlowMaps applied through a group ([f1e82ec](https://github.com/TimeToAlign/TimeToAlign/commit/f1e82ecf23f24de9b9bea6a002b8832b74a43bcd))
* write a package's registry as one Parquet file ([4319362](https://github.com/TimeToAlign/TimeToAlign/commit/4319362241d77572ac68e343c91d2fd32ce147c3))
* write a package's tables in a chosen Parquet layout, size-based parts by default ([23fa978](https://github.com/TimeToAlign/TimeToAlign/commit/23fa97825ce0830682a2f8a1cf6162189e9bc2df))
* write and read packages through the event registry, and resolve IDs ([2f75516](https://github.com/TimeToAlign/TimeToAlign/commit/2f755166cd6c5cfaaa6d9eb045f4e89c728abedd))
* write every event type as event files and add the Package reader and writer ([f1ddb90](https://github.com/TimeToAlign/TimeToAlign/commit/f1ddb90d749f1d68870d504fe5641984721d00cc))
* write Listen Here! grid claims as CHUNK on both sides ([6827ab7](https://github.com/TimeToAlign/TimeToAlign/commit/6827ab76b41f82db18233f6504704f3d370bd4f9))
* write registry locators as named steps and remove rows an update no longer finds ([4461109](https://github.com/TimeToAlign/TimeToAlign/commit/4461109803bda20b57541fd8cee25ca8b10394ca))
* write ScoreNote for the notes of the score loaders ([a09b503](https://github.com/TimeToAlign/TimeToAlign/commit/a09b503f502d4a56392f903af4b87a72007422e3))


### Bug Fixes

* a MIDI timeline is as long as its end of track, and locked ([827ee9b](https://github.com/TimeToAlign/TimeToAlign/commit/827ee9b27d4a858cd4ceb0e887259f386a21a359))
* a record named by next joins its bar across a metre change ([af2e6f1](https://github.com/TimeToAlign/TimeToAlign/commit/af2e6f19b8bb8088717e2dbeca46c2afb377b769))
* a spanning cast keys changed rows by their axis; one column rule for joins ([f7ae2b9](https://github.com/TimeToAlign/TimeToAlign/commit/f7ae2b9106531c93887f8fd3e998ee2cec986101))
* accept a bare segment line's later segment lines by their segment class ([ae054df](https://github.com/TimeToAlign/TimeToAlign/commit/ae054df0be6529a014104e803f878453c7e1998c))
* accept a ZIP archive's root as a loader source ([31a70ff](https://github.com/TimeToAlign/TimeToAlign/commit/31a70ffecce8f0ef07432d4d12fdc56da22b3f16))
* accept any measure number on a volta measure of a skeleton table ([6f04318](https://github.com/TimeToAlign/TimeToAlign/commit/6f04318ad2973b00e0d5bd255ecf0466c8f8bfa3))
* **alignment:** refuse a null row when a MatchClaimField is constructed ([e5c3705](https://github.com/TimeToAlign/TimeToAlign/commit/e5c3705c9711a9ed46cf5046a9cf6bf993dbdc00))
* Audiveris readers enclose stack areas, fill tied and keep raw stack fields ([da881a2](https://github.com/TimeToAlign/TimeToAlign/commit/da881a2f31fcb8c98ca584cdaedbaa2b9c522e9e))
* build a skeleton item without sub-items as a plain timeline ([a0baba6](https://github.com/TimeToAlign/TimeToAlign/commit/a0baba6b5e52b6fb40c265993b7e6309b9f3b588))
* carry tables of other rows into packages and clean up cut-short writes ([a27a917](https://github.com/TimeToAlign/TimeToAlign/commit/a27a9173b2105889e12a1877c775490a7a67ba2e))
* compare Projections read from a table and keep a user's Segment rows in copies ([cdf0227](https://github.com/TimeToAlign/TimeToAlign/commit/cdf0227a60582e51e56fd0fb989b94cdd116454f))
* complete float interval ends by decimal-exact arithmetic so stated ends survive a write and read ([900362a](https://github.com/TimeToAlign/TimeToAlign/commit/900362a8045be48bcded4d1b3a2e746d47676f18))
* compute subtract_coordinates as a binary difference on a float axis ([3348bb1](https://github.com/TimeToAlign/TimeToAlign/commit/3348bb185f48fe52bb8651a36171dd94dfde1fd6))
* count a group's lone ancestor card as drawn in it when recording stacks ([ce329d0](https://github.com/TimeToAlign/TimeToAlign/commit/ce329d0894b100848da7c74e323db8d6349efcec))
* decide child containment on the queried axis against the format's boundaries ([e108323](https://github.com/TimeToAlign/TimeToAlign/commit/e10832381a945c6b9526e5767823d099beed823e))
* document MTD seconds outside an excerpt and name two-movement tracks ([f5baff5](https://github.com/TimeToAlign/TimeToAlign/commit/f5baff5c6767dc596b226fdd6644d4dc557254d5))
* end a float child at the double sum of its offset and length ([f6bb12d](https://github.com/TimeToAlign/TimeToAlign/commit/f6bb12ddac6776ff7fc87e4339d3e4bc2ac1baa3))
* end a piece's region at its last measure ([f360e04](https://github.com/TimeToAlign/TimeToAlign/commit/f360e04aaaaa1085d6f41d05f60c34e9390a7713))
* end a running oscillator's ticks at the last time of an observed tempo map ([91d1aba](https://github.com/TimeToAlign/TimeToAlign/commit/91d1abac7822bc0870bcd23d694406e67168b9b9))
* give a beat source's timeline and metric map one ID and attach the map ([465abf3](https://github.com/TimeToAlign/TimeToAlign/commit/465abf34310b3e28dfadc1f2448f845b3029fac5))
* give each beat timeline ID its own metric map, warn only on unreadable beats ([d0764f7](https://github.com/TimeToAlign/TimeToAlign/commit/d0764f71d879ce16766a2e647b90cc55665a2524))
* give equal MatchClaims the same anchors whatever their node order ([486b146](https://github.com/TimeToAlign/TimeToAlign/commit/486b1467715b17c073db621a3f9d524fc93e3206))
* give every conversion-map column of a timestamp table its own name ([28c9770](https://github.com/TimeToAlign/TimeToAlign/commit/28c97709c5e1a99580e93a770f0e3673c8b82836))
* grouped timelines keep the extractions of their loaded rows ([674c8a5](https://github.com/TimeToAlign/TimeToAlign/commit/674c8a58a04cdc146301ccb339b63170391d5037))
* join a bar split at a repeat sign into one floating measure ([edaaece](https://github.com/TimeToAlign/TimeToAlign/commit/edaaece2573a2a7ae7e3ebb762f31721a1f24eb7))
* join a short measure stating no offset that completes the bar before it into one floating measure ([c6e8bd2](https://github.com/TimeToAlign/TimeToAlign/commit/c6e8bd20854bbb11a0421d0dd9311d97504a4a3d))
* join tied MIDI notes in music21, number parts by track in Partitura ([e0f18bc](https://github.com/TimeToAlign/TimeToAlign/commit/e0f18bcf83897fd01dde4ef26461fdba107e0424))
* keep a held position's local coordinate inside the child's span ([7bdf447](https://github.com/TimeToAlign/TimeToAlign/commit/7bdf4475c0c0c4a759d1ddf9dace86e8bb8623a1))
* keep a MatchClaim that belongs to a bundle whole ([b20e9a5](https://github.com/TimeToAlign/TimeToAlign/commit/b20e9a555541ea44699e91597bb9624188b2a8e4))
* keep a plot row for every layer when two share a label ([b13106d](https://github.com/TimeToAlign/TimeToAlign/commit/b13106d640b82d02968b775ad8fbb712271eec61))
* keep a registry's first part's rows when a mixed part is rewritten ([76943a5](https://github.com/TimeToAlign/TimeToAlign/commit/76943a55f66dda560d5e1fcac7e810640044a4d9))
* keep a stated measure offset 0 on every row through a round trip ([908423a](https://github.com/TimeToAlign/TimeToAlign/commit/908423a1d53fc978398794cab9f6aa44e36fc2aa))
* keep each row's number type in joined tables and harden the event registry ([1251264](https://github.com/TimeToAlign/TimeToAlign/commit/12512645d69738cd2b95c65d5f209587d110136e))
* keep every note when a pitch sounds again before its previous note ends ([c7d680b](https://github.com/TimeToAlign/TimeToAlign/commit/c7d680b3938270655f575c0142e5c86f3f9e8fef))
* keep non-event rows apart from event parts and compare rewrites strictly ([9cc8ae4](https://github.com/TimeToAlign/TimeToAlign/commit/9cc8ae4a370aa75a0992c80d7e54e5f10b4156f9))
* keep packages whole and write one table file per type ([9517d61](https://github.com/TimeToAlign/TimeToAlign/commit/9517d612eb1394f3cb72c57030e155681c0de689))
* keep the source bundles' resources when merging bundles ([759c312](https://github.com/TimeToAlign/TimeToAlign/commit/759c312e6f8ca20b41de551322086cb943888ad3))
* let a default measure-map row keep its predecessor's stated offset 0 ([90cc971](https://github.com/TimeToAlign/TimeToAlign/commit/90cc971a5f34f907330a56619db047d60d656fd1))
* let an unnumbered measure that completes the bar before it join its floating measure ([daccb90](https://github.com/TimeToAlign/TimeToAlign/commit/daccb90dcb7d72c9d7a7d85d86e0a9dda0562465))
* **loader:** a file's log holds one creation's messages however often timelines are created ([6e215ef](https://github.com/TimeToAlign/TimeToAlign/commit/6e215ef93cd452fe0c57c2d1e0b435911022764d))
* **loader:** collect a source's log with a span handler and leave warnings alone ([5744342](https://github.com/TimeToAlign/TimeToAlign/commit/5744342403b2385d3a11361dd78f0fb51fce9241))
* **loader:** declare the event payload as the dict the loader accepts ([c8b6914](https://github.com/TimeToAlign/TimeToAlign/commit/c8b69142ed3affefae5c4adc16861cf8c656251e))
* **loader:** give match-file timelines the parse with its reading's log ([a1f7ada](https://github.com/TimeToAlign/TimeToAlign/commit/a1f7adade06d64e90a4a0a46aa3f13fc1a38aeb0))
* **loader:** import every loader subpackage without its optional backends ([2895f6b](https://github.com/TimeToAlign/TimeToAlign/commit/2895f6bafaf50ff7428307b7ce5718df27e4f4a7))
* **loader:** keep archive members out of metadata strings and read audio and RDF members in place ([99476da](https://github.com/TimeToAlign/TimeToAlign/commit/99476da63acf77af3f7e5730fd6ad6c99c611b25))
* **loader:** keep file paths out of the MIDI warnings a parse logs ([3477cf9](https://github.com/TimeToAlign/TimeToAlign/commit/3477cf972065b7c8fde706cf87111401549d6c80))
* **loader:** keep Partitura's float times when joining MIDI velocities ([cb3fc94](https://github.com/TimeToAlign/TimeToAlign/commit/cb3fc94beae11621defd40e25064d60cf4ee22c2))
* **loader:** keep the last resort and bad log calls as they were while a file is read ([042412f](https://github.com/TimeToAlign/TimeToAlign/commit/042412fa45fee057e9f99607aaa9a34eb89bc039))
* **loader:** pass over an empty ms3 companion instead of refusing the load ([5e0d88a](https://github.com/TimeToAlign/TimeToAlign/commit/5e0d88acecad9b8f8901072c76aa7318fbf208c9))
* **loader:** refuse an ms3 TSV file that holds no table, naming it ([f2aa78c](https://github.com/TimeToAlign/TimeToAlign/commit/f2aa78c1099ec6d082f03b2cd1f789963532a23b))
* **loader:** refuse MpmLoader.create_timeline after an incomplete load ([5f3eebb](https://github.com/TimeToAlign/TimeToAlign/commit/5f3eebb34b1124cbb46dfe5551fdf75202746ba2))
* **loader:** refuse one time path for a time-based IIIF canvas ([71f6f29](https://github.com/TimeToAlign/TimeToAlign/commit/71f6f2976e2aba22dee54814265edac4ab69ce28))
* **loader:** state the resolved number type in score store metadata ([08815c6](https://github.com/TimeToAlign/TimeToAlign/commit/08815c609ba0e8d6b3a8643a14e376c9f4c53ce1))
* **loader:** stop copying audio file metadata onto timelines ([dcca70c](https://github.com/TimeToAlign/TimeToAlign/commit/dcca70cd3758be7f8fb9d0805e21d8abd5491aaa))
* **loader:** write a score's parses with its Parquet tables ([75792d3](https://github.com/TimeToAlign/TimeToAlign/commit/75792d38585ac2a28ee39ca621d4040c3df942e4))
* **metric:** take each role of a merged row from the first oscillator holding it ([2e0212b](https://github.com/TimeToAlign/TimeToAlign/commit/2e0212bd7289c015070cdb0970e6fb0ceb698c7b))
* mint everything a loader builds from its own minter ([58dbd18](https://github.com/TimeToAlign/TimeToAlign/commit/58dbd187afcef48fac53f81e09c44c075f8be29d))
* mint the table resources' IDs from their type and URL, not the timelines they list ([17aab6c](https://github.com/TimeToAlign/TimeToAlign/commit/17aab6c59189ff8411dd1dec7dea30fa340fc888))
* **ms3:** log companion candidates relative to the source, warn at the caller ([aea3a3c](https://github.com/TimeToAlign/TimeToAlign/commit/aea3a3cbe259364e2d5e212b2c662ea49e89c5c1))
* MTD participation children take the excerpt's exact length; document what the groups refuse ([68d7bb2](https://github.com/TimeToAlign/TimeToAlign/commit/68d7bb2ed26a9d1f5567f22d0321845a653c5d71))
* MTD takes each MIDI timeline as the MIDI loader states it ([8748c35](https://github.com/TimeToAlign/TimeToAlign/commit/8748c35d2f370bf4285ed52d06341ae1070b39a5))
* **mtd:** place each note's Projection on its own and write its exact end ([9d2636c](https://github.com/TimeToAlign/TimeToAlign/commit/9d2636c219edaad9552757ee7faff1fc436b19b4))
* **mtd:** seed each CSV note list's and alignment file's parse from its path ([37db57a](https://github.com/TimeToAlign/TimeToAlign/commit/37db57ac9988db3065870a445ce122875535475c))
* name a music21 MusicXML part by its score-part id ([a645d81](https://github.com/TimeToAlign/TimeToAlign/commit/a645d81e989724c8d042e0b4b9cfbf487be6dfad))
* name a music21 part without an id of its own by its index ([dd01ccc](https://github.com/TimeToAlign/TimeToAlign/commit/dd01cccfa02937dffb420eb9bcd37c1f8905c351))
* name a refused MatchClaim node cell by its row and node index ([8f92505](https://github.com/TimeToAlign/TimeToAlign/commit/8f925057d794e57f827b0d785cd980a4b22c546d))
* name IEEE 1599 groups by their timeline's role, not its minted ID ([b76ec41](https://github.com/TimeToAlign/TimeToAlign/commit/b76ec413b990fccc310679689b55e54223b4115c))
* name the caller's row label in from_node_columns refusals ([d199171](https://github.com/TimeToAlign/TimeToAlign/commit/d1991716b3495a350a78d51a9852978bdc7b03b2))
* name two parses given under one ID as given twice ([2ac926b](https://github.com/TimeToAlign/TimeToAlign/commit/2ac926ba34b39818d4e621b244f92a86f20729aa))
* never read a split first bar as an anacrusis, and keep a stated offset of 0 ([41b3036](https://github.com/TimeToAlign/TimeToAlign/commit/41b3036b0461630217e27010135822121861e169))
* never write an empty compressed skeleton row, and name measures in order errors ([1f927b0](https://github.com/TimeToAlign/TimeToAlign/commit/1f927b025ca9ec31a0460dcb269cadd306d1cd4a))
* number casts read each row from the side it holds ([6c1b1c8](https://github.com/TimeToAlign/TimeToAlign/commit/6c1b1c8ffc0fd93182a48ff3e32713c69f74361e))
* **package:** a read manifest holds the parses no row names as readings ([90f47a9](https://github.com/TimeToAlign/TimeToAlign/commit/90f47a9478bc94a8423dc5bf3f41ae3d529bae4d))
* **package:** fill a Parse row's missing log from a later write ([0e68238](https://github.com/TimeToAlign/TimeToAlign/commit/0e68238d8b48321c120ddb5b9d2dfd3c16314fff))
* **package:** give a package of several manifests no parse that no row names ([44efd70](https://github.com/TimeToAlign/TimeToAlign/commit/44efd704850a3848f857174182a3c270fe5fc53a))
* **package:** keep a table file a carried resource names ([8c46d19](https://github.com/TimeToAlign/TimeToAlign/commit/8c46d1928af3a85e213a66e03caeb27160bbdf71))
* **package:** keep one local table per type ([9319a5b](https://github.com/TimeToAlign/TimeToAlign/commit/9319a5be764c06aea2f1d72b43fa7d2e3ba4ece8))
* **package:** read a lone manifest's own rows of tables it shares ([ccd4e22](https://github.com/TimeToAlign/TimeToAlign/commit/ccd4e222d73242163f6e65beb2e1a08b65460edd))
* **package:** refuse a Projection of a timeline no manifest holds ([a306869](https://github.com/TimeToAlign/TimeToAlign/commit/a3068695815662581641acba2ffc064a2af5f94a))
* **package:** root a lone manifest at the folder holding it and its tables ([1c5f4ff](https://github.com/TimeToAlign/TimeToAlign/commit/1c5f4ff1577d429586428aaa531b57de6c24a6c7))
* **package:** root a lone manifest only by its relative table URLs ([e73fb95](https://github.com/TimeToAlign/TimeToAlign/commit/e73fb95b65782ad6e567cc850e4a0d16b19ecc93))
* pass the keyword-only arguments of load through Loader.from_file ([17b00ba](https://github.com/TimeToAlign/TimeToAlign/commit/17b00ba0254052bef24b0eb5b2025b810d5bd0ac))
* rank an address's counts by its oscillator's layers and read floats per axis ([3c64c52](https://github.com/TimeToAlign/TimeToAlign/commit/3c64c52610059c3046d26e1ad4703a2d50136afd))
* read a declared pitch field as a Note's pitch; exact alteration cents ([e9d317c](https://github.com/TimeToAlign/TimeToAlign/commit/e9d317c81ae00884c3062590e89c3262d7f91e1f))
* read a default reading's pickup as floating measures read the anacrusis ([63d356b](https://github.com/TimeToAlign/TimeToAlign/commit/63d356b1c59cc49da3b81681d41fb3167c057b96))
* read a finest skeleton column of zeros only as the table without it ([603ded9](https://github.com/TimeToAlign/TimeToAlign/commit/603ded927fb7a5ced9ac09f41fc6e7852e7b086d))
* read a float position back across an offset as its shortest preimage ([25aa85b](https://github.com/TimeToAlign/TimeToAlign/commit/25aa85be1df0f562aa22923c65c3640b79479c4c))
* read a float position back across an offset as the inverse of the add step ([d204e1a](https://github.com/TimeToAlign/TimeToAlign/commit/d204e1aa89ac0d0ca016417949a25c958206d945))
* read a MatchClaim's nodes in one canonical order for its identity ([a67c627](https://github.com/TimeToAlign/TimeToAlign/commit/a67c627c5f9ff9c7af74d261861294731cde2d33))
* read a MatchClaim's repeat on one timeline by node in matchstamps ([04792c3](https://github.com/TimeToAlign/TimeToAlign/commit/04792c36a968a0870cf5935ff3752a05a4c385af))
* read a MIDI file's notes alike in every load and keep the stated quarter tones ([e5015a0](https://github.com/TimeToAlign/TimeToAlign/commit/e5015a0efb477e431b61b7781dddfcd1e3b509bc))
* read a score's short first measure as an anacrusis whatever its number ([279e35e](https://github.com/TimeToAlign/TimeToAlign/commit/279e35e882b87fa3e8a27d898f18a72ee8a2993f))
* read a short unnumbered first measure as an anacrusis ([3b6cee5](https://github.com/TimeToAlign/TimeToAlign/commit/3b6cee5bcff716a5450cbb409fa42dc3056202c4))
* read an IEEE 1599 pitch whose octave is no integer and test the spelling against the printed score ([06e7d48](https://github.com/TimeToAlign/TimeToAlign/commit/06e7d48b70134430d2fe844293ded96987ad15d9))
* read music21 offsets and durations as their exact fractions ([17c546f](https://github.com/TimeToAlign/TimeToAlign/commit/17c546f33d33b1afdc60d98a63b4daf5882b24a4))
* read the measure structure a MusicXML states through Partitura and music21 ([448e94e](https://github.com/TimeToAlign/TimeToAlign/commit/448e94e66647154038b8b360711ff73e2c408fdf))
* refuse a CHUNK node without a start on any MatchClaim ([a1fb77c](https://github.com/TimeToAlign/TimeToAlign/commit/a1fb77c6b3e2494bdd81daf8abc78b1872bea9c5))
* refuse a MatchClaim node on a timeline no manifest holds ([9373b3c](https://github.com/TimeToAlign/TimeToAlign/commit/9373b3c1d1eaa311c599657f5eb34e315379449d))
* refuse a sentinel named as an event by a claim side or a Projection ([a3488bf](https://github.com/TimeToAlign/TimeToAlign/commit/a3488bf58bc20561fa87a1b5bc560ba2843115f9))
* refuse ambiguous metric maps on construction, read float-axis decimals exactly ([a9fac28](https://github.com/TimeToAlign/TimeToAlign/commit/a9fac285d9e2102fedf61b72f99956a72f91e183))
* refuse metric map forms the format rules out ([d08caa1](https://github.com/TimeToAlign/TimeToAlign/commit/d08caa1dc4b6154ef619a53ee574d666e07ed260))
* refuse skeleton levels that clash with full-row keys or lack a unit prefix ([88a834f](https://github.com/TimeToAlign/TimeToAlign/commit/88a834f3ec6b8bbf930b8cf648e8a827a945f1ce))
* **registry:** a writer stores the parses a timeline was read from whatever kinds it writes ([70cbb81](https://github.com/TimeToAlign/TimeToAlign/commit/70cbb8135bd6b3f58be52ef93cad93eba8fc3c6b))
* **registry:** relogging merges a parse's log and date into the held one ([b3ab509](https://github.com/TimeToAlign/TimeToAlign/commit/b3ab5091e5a765dac695a49c59ba9254e96cea63))
* Rekordbox beat grids build floating measures without notation warnings ([974e498](https://github.com/TimeToAlign/TimeToAlign/commit/974e49843044cfee5e28968236ef9293f25d82d0))
* report offset mismatches and every pass of a repeat, and warn where a score has no floating measures ([72d805d](https://github.com/TimeToAlign/TimeToAlign/commit/72d805d767f14364b40edd02762be79ea8b389fd))
* restart the default metric reading after a bar of irregular length ([442a51f](https://github.com/TimeToAlign/TimeToAlign/commit/442a51fb59192534e6d6bb57f23accfbe25147ee))
* roll a package's parts on the bytes written after each row group ([920d1c5](https://github.com/TimeToAlign/TimeToAlign/commit/920d1c5a08b8a202ad749abfaac20a5c7aa46ac0))
* roll a registry's non-event parts as they are written, never cut afterwards ([7cf1eec](https://github.com/TimeToAlign/TimeToAlign/commit/7cf1eecbade2345fb3031a322a91d2d05ab87131))
* route a MatchClaim's rows to the manifests holding two of its timelines ([d28879b](https://github.com/TimeToAlign/TimeToAlign/commit/d28879b74b69c5215ad29a676975e52b403e4200))
* score loaders honour ppq and attach_cmaps ([9f13aab](https://github.com/TimeToAlign/TimeToAlign/commit/9f13aab66d7d1da506279873ce11f8e8f0597dc4))
* score loaders no longer invent a 480-PPQ ticks map ([a31e778](https://github.com/TimeToAlign/TimeToAlign/commit/a31e7786a9232795dd4b24a5b2ee80d85d5cd909))
* **score:** every score loader builds its structure inside the measures file's log ([6f7389d](https://github.com/TimeToAlign/TimeToAlign/commit/6f7389dc8f25700c20e577ddb28a7ad5ed25b670))
* seed loader IDs per load call and from configuration; mint IDs sources do not state ([373c520](https://github.com/TimeToAlign/TimeToAlign/commit/373c5208a525e6786abb438f9e539e1059997045))
* seed minted ids from complete content and one minter per seeded call ([82d078d](https://github.com/TimeToAlign/TimeToAlign/commit/82d078dee0509ea63d3c5bd9ea4e9e2082be26ff))
* shift child positions by their offsets exactly in decimal on a float axis ([c7ef167](https://github.com/TimeToAlign/TimeToAlign/commit/c7ef167171c065fcebc29ca4a4e6796653d2b031))
* state Performance Precision note-level rows as alignment anchors ([00e2400](https://github.com/TimeToAlign/TimeToAlign/commit/00e2400ed39e08eeee4332dcb5c07e363825b1c0))
* state the provenance of built metric map readings as provenance entries ([54fbbc7](https://github.com/TimeToAlign/TimeToAlign/commit/54fbbc74d9f11b6ab3d7aa92e24695c4ae73ef52))
* **storage:** build the Parse table from TimeToShare's schema and keep a parse's log ([14eb191](https://github.com/TimeToAlign/TimeToAlign/commit/14eb19179eb73e6aadcf1274b55f53748b23efbc))
* tell a stated offset of 0 from an absent one, and keep upbeats quiet and metrical ([e436982](https://github.com/TimeToAlign/TimeToAlign/commit/e4369826c9470980436a7d12e6efa653521b1273))
* the tree store keeps row order and every valid tree, joins never refuse ([f0e64db](https://github.com/TimeToAlign/TimeToAlign/commit/f0e64dbe2e39862e676f4c6941ca0ba40b2d6640))
* **timelines:** accept use_conversion_map in SegmentLine.add_child ([f6e5d25](https://github.com/TimeToAlign/TimeToAlign/commit/f6e5d257e3afc369c99637643285c751277d0d67))
* **timelines:** carry a position to a descendant down the queried tree ([3ed3161](https://github.com/TimeToAlign/TimeToAlign/commit/3ed3161979290721099b14e832d24d11ff9004dd))
* **timelines:** cut children from overlapping regions without doubling events ([64a84d2](https://github.com/TimeToAlign/TimeToAlign/commit/64a84d2318308c58503bcdeead4c43c4e07e2523))
* **timelines:** derive C-Map table columns by one rule in both builders ([dabf8bc](https://github.com/TimeToAlign/TimeToAlign/commit/dabf8bcf1e4885b734f25101b9eb9b63ba325b76))
* **timelines:** keep a measure the source leaves unnumbered unnumbered ([351ec12](https://github.com/TimeToAlign/TimeToAlign/commit/351ec12f7e3f7349e66699dece3a09f49111883f))
* **timelines:** read a NumPy float tempo weight as the exact value of its double ([c95af84](https://github.com/TimeToAlign/TimeToAlign/commit/c95af84f63010ea3fadb40fde047e412d7ef52ad))
* **timelines:** read a Projections table from a file object again ([bf0ffe7](https://github.com/TimeToAlign/TimeToAlign/commit/bf0ffe7b84389bee35c6f289b85318ac4071a04a))
* **timelines:** refuse a played flow holding a gap when writing a measure order ([c4597f3](https://github.com/TimeToAlign/TimeToAlign/commit/c4597f3f515aa4f40212fe644e8134a3f1c95a2f))
* **timelines:** refuse from_segmentation on a line class without segment type ([2eda2d1](https://github.com/TimeToAlign/TimeToAlign/commit/2eda2d1a09b0f9599e91ffb55ded7f0376fa2bab))
* **timelines:** skeleton tables mint stable IDs and write flow as score loaders do ([ecd1543](https://github.com/TimeToAlign/TimeToAlign/commit/ecd1543f86345d459d27264514b66d946b78d070))
* type EEP rests as Rest and write note type names from their classes ([593a4d3](https://github.com/TimeToAlign/TimeToAlign/commit/593a4d3cd3008b11b22a59ceb5a6cd79892feaa2))
* **verovio:** read only the editorial alternatives Verovio renders ([4fb537c](https://github.com/TimeToAlign/TimeToAlign/commit/4fb537ce2fdaa0465219f696adab76a3aa4d6814))
* warn instead of refusing a local parse source without a published address ([087fdbf](https://github.com/TimeToAlign/TimeToAlign/commit/087fdbfb275a5511a81fb7d191138c3195bcab47))
* warn of the notes Partitura's MIDI reading leaves out ([c1cf9bd](https://github.com/TimeToAlign/TimeToAlign/commit/c1cf9bda533cee429c71cc7994789980d6e7ded7))
* write a bundle's non-event rows unsorted and drop the sorting-columns slot ([a2a70a3](https://github.com/TimeToAlign/TimeToAlign/commit/a2a70a37852828a6a3f6db46f6663964873fd9a0))
* write a file-name basis as an IRI reference, keeping letters such as é ([f72850a](https://github.com/TimeToAlign/TimeToAlign/commit/f72850a4659c515b48d978aa73bd1c9072f470f6))
* write a first measure's stated offset of 0 into its Measure Map row ([ed0863b](https://github.com/TimeToAlign/TimeToAlign/commit/ed0863b61e906c4c068590e1d46e9a1d008302b8))
* write each bundle's event rows in the registry's order, never sorted ([e297ac8](https://github.com/TimeToAlign/TimeToAlign/commit/e297ac8cb0256437d78d6786df34ed5f76f8b0b5))
* write virtual timelines' events inline and refuse states that cannot be written ([a1664cb](https://github.com/TimeToAlign/TimeToAlign/commit/a1664cb891952bdc739bc0ec10f22da937bbf3f3))


### Performance Improvements

* address a stretch of ticks in one walk along the layers ([41ce1e8](https://github.com/TimeToAlign/TimeToAlign/commit/41ce1e82e56467323393b54a531a38b4c791a5a2))
* keep a counter per content seed, not a minter, and hash table seeds as streamed ([4f1cc14](https://github.com/TimeToAlign/TimeToAlign/commit/4f1cc146bc5d5573d3233892608b9cd2546f2466))
* look a coordinate cell's unit and number type up once ([8c615fd](https://github.com/TimeToAlign/TimeToAlign/commit/8c615fd2881d8a12962ad5675d3b1bd5051b76c3))
* materialise a MatchClaim table's rows in one pass ([b9810ce](https://github.com/TimeToAlign/TimeToAlign/commit/b9810cef32dc0084c03ba9989fa41b1f30f74b60))
* narrow the column search for the shortest preimage and state its guarantees ([d87cc98](https://github.com/TimeToAlign/TimeToAlign/commit/d87cc98ad9050ca9b66cabd3ab0d6fae8dbcfc0b))
* **package:** find the parses no row names through filtered registry reads ([bd68e68](https://github.com/TimeToAlign/TimeToAlign/commit/bd68e689eabc6999b4a9758943bc196424f5f125))
* read a manifest file's form off the value already read ([892c28e](https://github.com/TimeToAlign/TimeToAlign/commit/892c28e8008535f3e2109bf1b2736f0bccd87274))
* read most shortest preimages off the first preimage before the interval search ([f652da0](https://github.com/TimeToAlign/TimeToAlign/commit/f652da02f590c44a09198a506935f12b996a6a30))
* read only the locating columns of the registry rows of a bundle's parses ([56d9121](https://github.com/TimeToAlign/TimeToAlign/commit/56d9121f90fb8622d92bf4891f5f14e1bca1bb27))
* read the rows a package write removes a row group at a time ([3f9cb34](https://github.com/TimeToAlign/TimeToAlign/commit/3f9cb34968c0e2d0d018ebbc6986a14c0a506aa1))
* settle most rows of a preimage column before the bound search ([1127d0b](https://github.com/TimeToAlign/TimeToAlign/commit/1127d0bd84f82c0d1392b14488e40415c8043143))
* stage written bundles on disk and write a package one table at a time ([87f2901](https://github.com/TimeToAlign/TimeToAlign/commit/87f2901f51ba89c4447b780fb3160e4eb339273c))
* write a package's tables in staging order, rolling parts by size ([a4e8380](https://github.com/TimeToAlign/TimeToAlign/commit/a4e8380b7dbea9dac0017284f23e9c9ded039270))


### Documentation

* add a how-to for reading Audiveris books ([150b99b](https://github.com/TimeToAlign/TimeToAlign/commit/150b99b7421c5d0157d9ed014baf0fb376eb143e))
* add CHUNK to the glossary and name both sentinels' table strings ([b4b84e8](https://github.com/TimeToAlign/TimeToAlign/commit/b4b84e8e6933b63b672f5932395f8c7d0c695225))
* **bundle:** list every refusal of the stacks setter ([a67233e](https://github.com/TimeToAlign/TimeToAlign/commit/a67233ea83a5c42bfd58e3ceeba611a445b2ad97))
* **bundle:** state what record_stacks overwrites and how stacks are ordered ([a6eaf3d](https://github.com/TimeToAlign/TimeToAlign/commit/a6eaf3de83fcbaa3d8c5b7fb72987d637601efc2))
* call the subtracting read of a projection start the inverse of the add step ([64dadfd](https://github.com/TimeToAlign/TimeToAlign/commit/64dadfd71cd699c949f60dfd8c66834e2e0c75c0))
* define MatchClaim, CHUNK and NOMATCH in the glossary through nodes ([2ff2baa](https://github.com/TimeToAlign/TimeToAlign/commit/2ff2baa7548ac7d035d710a8857878fdace13035))
* describe default metric readings across irregular bars ([a53c9ee](https://github.com/TimeToAlign/TimeToAlign/commit/a53c9ee9cacd2a8b828d60f828577788a7b0f8be))
* describe minted ids as seeded random suffixes that are never renamed ([283f385](https://github.com/TimeToAlign/TimeToAlign/commit/283f38512544e3d0e16822568f34cd82501c5cbf))
* describe several resources of a type and folder resources in the glossary ([d433909](https://github.com/TimeToAlign/TimeToAlign/commit/d43390933eed74ff57f1c1f76b2df72436600a59))
* describe the alignment tutorial's MatchClaims through their nodes ([88ee19f](https://github.com/TimeToAlign/TimeToAlign/commit/88ee19fc18089e3bc95c53c1051549e83a50acd7))
* describe the caller of create_timelines() in library terms in the MTD test README ([9da39d0](https://github.com/TimeToAlign/TimeToAlign/commit/9da39d051d2990ff26945643734dd98d47a091af))
* describe the claim filters through a MatchClaim's nodes ([743a580](https://github.com/TimeToAlign/TimeToAlign/commit/743a58018d1e92367ac8e7ede9ebdce06f16bd33))
* describe the claim-row routing of a package as routing only ([15d8aad](https://github.com/TimeToAlign/TimeToAlign/commit/15d8aadff2aff09eeefcf575a7fd694fcb1a2780))
* describe the Listen Here! claims through their CHUNK nodes ([3058043](https://github.com/TimeToAlign/TimeToAlign/commit/3058043ee7f6d66c60c0b7f51bb4b641c3f901be))
* describe the NOMATCH and CHUNK sentinels as node event IDs ([7aa5c37](https://github.com/TimeToAlign/TimeToAlign/commit/7aa5c372329a3595028456c8f5d37959bd114080))
* document the CHUNK sentinel in the concepts page and the API reference ([7973f77](https://github.com/TimeToAlign/TimeToAlign/commit/7973f7740fa6a2c2edc97787cb25b14f9e4119fd))
* event files and packages, with a how-to writing and sharing tables ([52af2f2](https://github.com/TimeToAlign/TimeToAlign/commit/52af2f207dd6a4e7e59cd34f8d49c2972c70d2ad))
* execute the MTD how-to with the Projections on the CD track ([b4ecd72](https://github.com/TimeToAlign/TimeToAlign/commit/b4ecd72bee624ab1e66fab059e754ae01dac06b5))
* find the MPM claim at quarter 0.5 through its score node ([801718f](https://github.com/TimeToAlign/TimeToAlign/commit/801718fc35f950cf1c7424b25bd31a7915938ef1))
* find the Parangonada claim at quarter 40 through its score node ([5761b2c](https://github.com/TimeToAlign/TimeToAlign/commit/5761b2c159460f3b76b015de0dd411e4780e8148))
* give every flow convention's findings and their cause in the glossary and the API reference ([a4a3d19](https://github.com/TimeToAlign/TimeToAlign/commit/a4a3d1977450b459a6f4c2d8603cbb2b151711f0))
* give the pitch scalars reference pages and rebuild the note, MIDI and package pages ([80a9750](https://github.com/TimeToAlign/TimeToAlign/commit/80a975089c888344c0fec5e691d0aa8e97382b53))
* guide the registry by its own name and re-execute the notebooks ([6fda12a](https://github.com/TimeToAlign/TimeToAlign/commit/6fda12aafb992659eaeb8f6ee7a2a66779a12f2e))
* how to load Musical Theme Dataset themes aligned to recordings ([24dc6f3](https://github.com/TimeToAlign/TimeToAlign/commit/24dc6f3a5044c3ad9e6a559fd1294b10c9548078))
* how-to guides write and read the registry, its pre-parsed tables and packages ([d1fa3b7](https://github.com/TimeToAlign/TimeToAlign/commit/d1fa3b7a33413c1be4f02357a9074692e3e27461))
* how-to reads MTD themes as one timeline per file, grouped by encoding ([dc20a39](https://github.com/TimeToAlign/TimeToAlign/commit/dc20a39891969ceba58c3be37f1812134612a7d7))
* list the mpm extra in the package docstring ([01e3f81](https://github.com/TimeToAlign/TimeToAlign/commit/01e3f81a72f96c7331c38813b37a680c4efb177e))
* **loader:** give SourceLike a docstring the API reference reads ([305ed97](https://github.com/TimeToAlign/TimeToAlign/commit/305ed976a1d593ef9e94094d09b1997178306cc8))
* **loader:** say how to list a Rekordbox beat grid's uneven bars ([fb10a70](https://github.com/TimeToAlign/TimeToAlign/commit/fb10a7061cfe1d2a7b3a6b8c5de775c26148c53b))
* **loader:** say that MtdLoader's MusicXML reading keeps no log ([26d3190](https://github.com/TimeToAlign/TimeToAlign/commit/26d3190947c2140d1e644229b67f904ee839443b))
* MTD how-to names the tempo map and bars of its MIDI timelines ([3cf3b67](https://github.com/TimeToAlign/TimeToAlign/commit/3cf3b671624786d4db607c09b0e60c4eff662fe0))
* **mtd:** name the encoding claims in the module and class docstrings ([5fd6163](https://github.com/TimeToAlign/TimeToAlign/commit/5fd6163d5b0b9fac8269f79d66b2b63e9feb7a07))
* **mtd:** name the note-list refusals in load's docstring, type the pitch list ([4c2d4ec](https://github.com/TimeToAlign/TimeToAlign/commit/4c2d4ec0896daafc247ed2d16db05455771a0f74))
* **mtd:** show only the EDM-orig/EDM-corr and EDM-corr/EDM-alig claims in the MTD how-to ([b43f24b](https://github.com/TimeToAlign/TimeToAlign/commit/b43f24b6c753313203a9240d9ab62889e06ed63f))
* **mtd:** show the claims between a theme's encodings in the MTD how-to ([4687d1f](https://github.com/TimeToAlign/TimeToAlign/commit/4687d1f56bba6caa4dd84c2ed589d91ed79e831f))
* **mtd:** show the note lists as notes in the MTD how-to ([23e1fb3](https://github.com/TimeToAlign/TimeToAlign/commit/23e1fb3928fb2372664063d4c0a65a53dd3c5bc3))
* **mtd:** show the Projections' ends and what rows_outside_excerpt lists ([b9e4f37](https://github.com/TimeToAlign/TimeToAlign/commit/b9e4f37bc970c0b4bb39e5d2c8f2ee2c2073035b))
* music21 reads the op. 18 MIDI file now that its positions are exact ([e174a4f](https://github.com/TimeToAlign/TimeToAlign/commit/e174a4f577ae8a2d750030911b6c2d91edf032b8))
* name the note alignment's CHUNK claims through their nodes ([00e381e](https://github.com/TimeToAlign/TimeToAlign/commit/00e381ede14ce3f0f29f4173360183aa3ee1a944))
* name the ScoreNote table where a bundle's tables are listed ([2732074](https://github.com/TimeToAlign/TimeToAlign/commit/27320746994f62467b652c1e0144ab150ed85de6))
* note that grouping a stacked root fails the next to_dict with stack_item ([441cc8f](https://github.com/TimeToAlign/TimeToAlign/commit/441cc8fe0377f35eece5a650b29a8fe83c160a2b))
* Projections in the registry, parses, no table for an ID-only kind ([36e14d6](https://github.com/TimeToAlign/TimeToAlign/commit/36e14d6014ee66a1551f6d560b5187c5d773404e))
* re-execute the flow-control how-to ([343a234](https://github.com/TimeToAlign/TimeToAlign/commit/343a23470efda37f52845144eee41eebe02fda2c))
* re-execute the notebook pages that show the NOMATCH and CHUNK sentinels ([8c59165](https://github.com/TimeToAlign/TimeToAlign/commit/8c5916581c446386788ed5419cc41f675e34b32a))
* re-execute the pages whose outputs moved with the library ([381727a](https://github.com/TimeToAlign/TimeToAlign/commit/381727ad458e83904b24478cfd638320ce7aefc5))
* re-execute the tabular loaders how-to ([1faba73](https://github.com/TimeToAlign/TimeToAlign/commit/1faba7324dd2525859b2761c99042e21039157a3))
* re-sync the package, box and MTD how-tos after the manifest file rename ([f988031](https://github.com/TimeToAlign/TimeToAlign/commit/f98803163aafb34306f8e73767bea90b8eaede22))
* read Audiveris tables through to_dataframe and get_field in the how-to ([a0f16ec](https://github.com/TimeToAlign/TimeToAlign/commit/a0f16ecaa18c0e8702360678cec12ed61bd93280))
* read create_match_claims' example claims through their nodes ([775a8c5](https://github.com/TimeToAlign/TimeToAlign/commit/775a8c56ffda4adaac3eb6f835383870b8bcd826))
* read MTD timelines and claims from the bundle in the MTD how-to ([23593c8](https://github.com/TimeToAlign/TimeToAlign/commit/23593c833f580fa46eea44559fe9ffd518b23ab5))
* read package tables where the manifest and registry place them ([446a27b](https://github.com/TimeToAlign/TimeToAlign/commit/446a27bcd3ee5e93c44f75444ff5197734dc5445))
* read the MTD claims' notes and excerpt positions through their nodes ([e5bcf8f](https://github.com/TimeToAlign/TimeToAlign/commit/e5bcf8fceca0e4163165f5ed344115f477938868))
* read the shared package's MatchClaim timelines and the Corelli claims through their nodes ([7a2180e](https://github.com/TimeToAlign/TimeToAlign/commit/7a2180ea1107bb73bdaeceaef6f8143f8bdf6ef7))
* read the Thoresen claims' DGT1 positions and events through their nodes ([67df111](https://github.com/TimeToAlign/TimeToAlign/commit/67df1113f7dec61300b3ea4f6fc41d08c8bbe005))
* rebuild the MatchClaim and MatchClaimField reference pages for names on CHUNK sides ([3357693](https://github.com/TimeToAlign/TimeToAlign/commit/33576930b0d8560881f82f2acd936dc550f76d65))
* rebuild the score loader and bundle reference pages ([010d94d](https://github.com/TimeToAlign/TimeToAlign/commit/010d94d77ed20e420b6634650ec39437ed322782))
* refer to minted IDs through objects, roles and whole-ID patterns in the notebooks ([5a06620](https://github.com/TimeToAlign/TimeToAlign/commit/5a06620fecf8e669a7846716dceec32036b629e9))
* reference pages for Parse and the registry's parses ([7380d6c](https://github.com/TimeToAlign/TimeToAlign/commit/7380d6ce1f8490f99c9aef5316ca7a9aaa3e9b2c))
* reference pages for resolve, the event registry and extractions ([e66ff64](https://github.com/TimeToAlign/TimeToAlign/commit/e66ff64f4b27baab42bf58ea3094b4abb8679319))
* regenerate the API reference for random IDs and drop ScopedId ([1b61529](https://github.com/TimeToAlign/TimeToAlign/commit/1b61529bb4fbfff0bf195721e59f02d27adddbec))
* regenerate the floating-measure and Ms3Loader reference pages ([cc0a759](https://github.com/TimeToAlign/TimeToAlign/commit/cc0a759a2e4dd6d02e4b634e9618ac70e99686cd))
* say a CHUNK side of create_match_claims keeps its name ([eb5b822](https://github.com/TimeToAlign/TimeToAlign/commit/eb5b822f5a3865edc4b9d1ba1c392d8afba6f5f4))
* say a completing record states no offset rather than lacks one ([6efb842](https://github.com/TimeToAlign/TimeToAlign/commit/6efb842757ad10c9152904ca3ce8623d20798066))
* say music21 holds exact rationals rather than states exact values ([1eec438](https://github.com/TimeToAlign/TimeToAlign/commit/1eec43845c7df7803d2facbdd0070f9d106b8b1b))
* show Listen Here! in seconds and the named Beethoven section boundaries ([0a379ed](https://github.com/TimeToAlign/TimeToAlign/commit/0a379ed185538cc1a4a2a36a1ca530a4cbee9267))
* show loading from a ZIP archive member in the loading how-to ([6a8746b](https://github.com/TimeToAlign/TimeToAlign/commit/6a8746b4a5a9efe9159379c1d535d2117d81305f))
* show MTD's alignment as Projections on the excerpt in the MTD how-to ([8a3f5c4](https://github.com/TimeToAlign/TimeToAlign/commit/8a3f5c411f7356821b27c8ef2a012df7953fe956))
* show the conversion maps a score states, not an assumed ticks map ([fbe08b3](https://github.com/TimeToAlign/TimeToAlign/commit/fbe08b3789f4c58df0d722e5fb6608fab91a62b9))
* show the findings of each convention in the flow-control how-to ([9c50020](https://github.com/TimeToAlign/TimeToAlign/commit/9c50020df5a7ec75d18798993e167faed0c1089f))
* show the last note's Projection on the CD track in the MTD how-to ([5931f09](https://github.com/TimeToAlign/TimeToAlign/commit/5931f09ed5e1237eafa2f6d566d498fafc030edd))
* state MatchClaim kinds and CHUNK in terms of nodes ([04dec17](https://github.com/TimeToAlign/TimeToAlign/commit/04dec17be11bce817afd3bfc3694835facabb22a))
* state that a package's registries are looked up where they were read ([b9d9bfb](https://github.com/TimeToAlign/TimeToAlign/commit/b9d9bfbfc9e946a24c37032bc460f1c5ddc923cb))
* state that float positions shift decimal-exactly and child ends by the double sum ([0e86e86](https://github.com/TimeToAlign/TimeToAlign/commit/0e86e86a656ed6cde06a5a0d80f89020bd28686a))
* state that MTD alignment row numbers skip empty lines ([3318d71](https://github.com/TimeToAlign/TimeToAlign/commit/3318d7158b09b3e023fffeec66ada37d5681eba2))
* state the exact music21 positions and measure labels the tests prove ([2b6bc95](https://github.com/TimeToAlign/TimeToAlign/commit/2b6bc95194b77ab71853a6e420587e3eb273ad5a))
* state the memory bound of writing a package ([0f37969](https://github.com/TimeToAlign/TimeToAlign/commit/0f37969d3cfb50c337bad12a801f7d83eed34a5e))
* state the package guide's MatchClaims through their nodes and add a claim of three nodes ([d631433](https://github.com/TimeToAlign/TimeToAlign/commit/d6314334ec0b245b77328951813c65e9c3b90e9b))
* state the shortest-preimage read and its guarantees in the core test README ([afc24f4](https://github.com/TimeToAlign/TimeToAlign/commit/afc24f47032fd812e0f968468907c71f0215eabc))
* state the streaming write's order, rolling and names in the package test README ([198d0e5](https://github.com/TimeToAlign/TimeToAlign/commit/198d0e51d84b6983901503f6bea2482f852601fb))
* tabulate the engraved-score claims from their nodes ([8014a3b](https://github.com/TimeToAlign/TimeToAlign/commit/8014a3b012cf5dccaf2932473d063472d9df3504))
* teach beat grids as metric maps rendered at their beat layer ([47473e8](https://github.com/TimeToAlign/TimeToAlign/commit/47473e86dedeba21f8c01a6263e858113c94f55f))
* teach metric maps and replace the beat-grid reference with them ([042184a](https://github.com/TimeToAlign/TimeToAlign/commit/042184ab129223ca00164fa535e712e84e40037f))
* teach Parquet layouts, registry parts, Loader.update and the concrete note types ([290723e](https://github.com/TimeToAlign/TimeToAlign/commit/290723e25a767e163d47eb7472f1fd70d77a16f1))
* teach spelled pitch on the line of fifths and the MIDI pitch columns ([505cce3](https://github.com/TimeToAlign/TimeToAlign/commit/505cce3669f44c35cf05bca1c1afb6049e6b30ea))
* teach the NOMATCH and CHUNK sentinels in the notebooks ([a490be8](https://github.com/TimeToAlign/TimeToAlign/commit/a490be836ce7bd2280b13901c567c618a4d95154))
* **tests:** validation logic for parses of readings that made no events ([eed8569](https://github.com/TimeToAlign/TimeToAlign/commit/eed85694493755bc02b52b1b63ce9bcde2c12426))
* **timelines:** annotate the Projections table reader with what it reads ([75e7adf](https://github.com/TimeToAlign/TimeToAlign/commit/75e7adf4700a3c4f60f65859dbd4e92fb6834e7d))
* word the Rekordbox identity test without the word lanes ([0117c0f](https://github.com/TimeToAlign/TimeToAlign/commit/0117c0f16f025a379e4ed60f7323a2cff2a168e6))


### Code Refactoring

* adjacent records with one measure number form one floating measure ([efabc85](https://github.com/TimeToAlign/TimeToAlign/commit/efabc85b82a5d193ed2273376418e9e523cf4351))
* make a MatchClaim a set of nodes ([a3ea6ba](https://github.com/TimeToAlign/TimeToAlign/commit/a3ea6ba6beb9b9aea4c7aa37b6e746d32dadef8c))
* merge the quarters-to-measure-count maps into MeasureMap ([f0c152f](https://github.com/TimeToAlign/TimeToAlign/commit/f0c152fbfca9f96c4b680cf3b6dde1f08f9c5ebe))
* query the MatchClaim table through its nodes ([fd69d66](https://github.com/TimeToAlign/TimeToAlign/commit/fd69d66ee961a47b8181672f50f0373380450356))
* read and write the MatchClaim table's nodes column ([6468310](https://github.com/TimeToAlign/TimeToAlign/commit/646831044462e4137f5b3bc24f48f64959b2c093))
* state Rekordbox beat grids as metric maps and remove BeatGrid ([de54176](https://github.com/TimeToAlign/TimeToAlign/commit/de541766ad11ab4b0d3110011bca5cae55e5c749))

## [1.2.0](https://github.com/TimeToAlign/timetoalign/compare/v1.1.0...v1.2.0) (2026-08-08)


### Features

* **flow:** add FlowMap.from_dict and fill placed gaps with empty segments ([e8c2fce](https://github.com/TimeToAlign/timetoalign/commit/e8c2fce1292fbf0b8a2390a5f5df82d622b94ba3))
* **flow:** place FlowMap spans at given coordinates instead of appending ([1fcd274](https://github.com/TimeToAlign/timetoalign/commit/1fcd274a6fd62714debf77f50b3865aa899d034f))
* **timelines:** guard the default-flow traversal and report traversal diagnostics ([c5ff3a2](https://github.com/TimeToAlign/timetoalign/commit/c5ff3a28365f1ad0844d78a37be780e5b6e5dde9))


### Bug Fixes

* **core:** accept integer-valued float ratio members at the rational wire boundary ([bfe8d77](https://github.com/TimeToAlign/timetoalign/commit/bfe8d77ca59a6011310b5af48e8d9b12bdf8e3ac))
* **testdata:** extract corpora atomically and verify completeness before trusting the cache ([50cadab](https://github.com/TimeToAlign/timetoalign/commit/50cadabfd0594a57b7f6ee8906bd9a1c61555fa7))
* **tests:** point MIDI integration specimens at the midi corpus ([0c23fb3](https://github.com/TimeToAlign/timetoalign/commit/0c23fb3b046c529b34e2130fa74f1c5ec35b444b))


### Performance Improvements

* **midi:** add a mido-backed parser option to ScoreMidiLoader ([bffed90](https://github.com/TimeToAlign/timetoalign/commit/bffed90e029d192a6cd512f550775e66cf50a6ea))


### Documentation

* **core:** document exact binary-expansion semantics for float-to-Fraction conversion ([991032c](https://github.com/TimeToAlign/timetoalign/commit/991032c3eee8f373d4bdf4b0f22089383ff4ad03))
* **howto:** demonstrate traversal diagnostics on the Choros flows notebook ([3465a00](https://github.com/TimeToAlign/timetoalign/commit/3465a006774479ebb09e35488a20413f7e28f58f))
* show placing flows and inverted cuts in the FlowMap how-to ([4c274bf](https://github.com/TimeToAlign/timetoalign/commit/4c274bf13f724e99647869e478f90732dbd5cab0))

## [1.1.0](https://github.com/TimeToAlign/timetoalign/compare/v1.0.1...v1.1.0) (2026-07-30)


### Features

* **display:** recurse timeline diagrams with a depth control ([e1eca24](https://github.com/TimeToAlign/timetoalign/commit/e1eca2483757ee13efc6eca0e38c5b60d82f7361))
* **timelines:** harmonize child creation across concrete classes ([7db621c](https://github.com/TimeToAlign/timetoalign/commit/7db621c610cac63c73baf0a18b19d784fe130fe3))
* **timelines:** parameterize SegmentLine over its segment class ([d9d9d17](https://github.com/TimeToAlign/timetoalign/commit/d9d9d17f1e5de5f375604135f86ce1b7f84b9f03))
* **timelines:** resolve descendant coordinates through get_coordinate ([407c738](https://github.com/TimeToAlign/timetoalign/commit/407c7382c62bca9bbaee81c098d42deecc3b6fba))


### Bug Fixes

* **timelines:** reject appends to length-locked timelines ([b4ba551](https://github.com/TimeToAlign/timetoalign/commit/b4ba55141bac928ac82223faefb9b602124d9ad1))


### Documentation

* construct concrete timeline types in notebooks ([30eac1b](https://github.com/TimeToAlign/timetoalign/commit/30eac1b54193ad4e5f6b524fecdd0bc89bcb7699))
* demonstrate the hierarchical child API across notebooks and reference ([a070a83](https://github.com/TimeToAlign/timetoalign/commit/a070a8364ef03ec18e4229a9275fb62a6699ef80))
* register SegmentLine and inherited timeline methods in the reference ([0533ab3](https://github.com/TimeToAlign/timetoalign/commit/0533ab3fd7cd7a9853a550948ea2665dfacd6518))

## [1.0.1](https://github.com/TimeToAlign/timetoalign/compare/v1.0.0...v1.0.1) (2026-07-24)


### Documentation

* full site render with re-executed notebooks ([41d0c2e](https://github.com/TimeToAlign/timetoalign/commit/41d0c2e04076ed4c160668d637a8a018881c5a95))
* improves project links ([949a8c7](https://github.com/TimeToAlign/timetoalign/commit/949a8c7df26b0b570d126eec320dfd8fa76a5eec))
* open the landing page with the article's lead figure ([699046e](https://github.com/TimeToAlign/timetoalign/commit/699046ee90b65811c43b7a9210e7094e06fd7a89))
* regenerate reference and site after the docstring restatement ([56c4c6c](https://github.com/TimeToAlign/timetoalign/commit/56c4c6c3ede366099e305b475dbcf4fa4cc61746))
* regenerate the API reference with Google-style docstring parsing ([8bc6d6d](https://github.com/TimeToAlign/timetoalign/commit/8bc6d6d5eaa5a957a4121d72859192d5defd4000))
* render Google-style docstrings with a Yields-capable renderer ([62500b0](https://github.com/TimeToAlign/timetoalign/commit/62500b07ab2a2638373b5b136a890e95ac631dcb))
* state model definitions in the library's own voice ([75a12cf](https://github.com/TimeToAlign/timetoalign/commit/75a12cf3d107bf92550781859a6e71b24a598db2))


### Miscellaneous Chores

* release 1.0.1 ([50af5f8](https://github.com/TimeToAlign/timetoalign/commit/50af5f8e892cee5bf3988701794fc9f12cdafe3d))

## [0.2.0](https://github.com/TimeToAlign/timetoalign/compare/v0.1.0...v0.2.0) (2026-05-13)


### Features

* fetch test data on demand via pooch + timetoalign.testdata ([a334d43](https://github.com/TimeToAlign/timetoalign/commit/a334d4330e3bcfa0463fd40bf8599f15980217f1))


### Bug Fixes

* **bundle:** resolve internal IDs and interval components in matchstamp lookup ([f1b0546](https://github.com/TimeToAlign/timetoalign/commit/f1b05467233bdb67ba5e686f85cd54767d175fd7))


### Documentation

* adds how01_flow_control.py ([95290d7](https://github.com/TimeToAlign/timetoalign/commit/95290d74420655e0ea46aa6e1de7780b01c960cd))

## 0.1.0 (2026-05-13)


### Features

* uniform units display across all timestamp APIs ([220c6a5](https://github.com/TimeToAlign/timetoalign/commit/220c6a5cc0aa49f0ee7df757da755189a99c9e7e))


### Bug Fixes

* populate start/end/duration temporal fields in NoteEventData (fixes [#9](https://github.com/TimeToAlign/timetoalign/issues/9), fixes [#10](https://github.com/TimeToAlign/timetoalign/issues/10)) ([00c3734](https://github.com/TimeToAlign/timetoalign/commit/00c3734f492b10dbc12bef76489743b2edd46194))
* populate temporal coordinates in MeasureData, ControlEventData, and AnnotationEventData (fixes [#7](https://github.com/TimeToAlign/timetoalign/issues/7)) ([c6b2eb3](https://github.com/TimeToAlign/timetoalign/commit/c6b2eb36cf2499d32e35ddd835d8da6b13f71540))
* report consistent unit/number_type in ScoreLoader metadata (fixes [#8](https://github.com/TimeToAlign/timetoalign/issues/8)) ([786b65c](https://github.com/TimeToAlign/timetoalign/commit/786b65c790a4ae14530c86cdd4d2c0f3b3e31e9c))
* use quarter_map instead of beat_map in PartituraLoader (fixes [#12](https://github.com/TimeToAlign/timetoalign/issues/12)) ([dcf23c0](https://github.com/TimeToAlign/timetoalign/commit/dcf23c055f5a51774c82fb1dd730f0bba2c5ecd4))


### Documentation

* add redirect index.html and disable Jekyll ([bc71e64](https://github.com/TimeToAlign/timetoalign/commit/bc71e64d7969bc5b8f420c364b1d68d4cd59d2f0))
* add redirect index.html and disable Jekyll ([cb80dd5](https://github.com/TimeToAlign/timetoalign/commit/cb80dd5f1798f7f763eacffd4d2f951b1653234c))
* broaden 'Voice and Staff Information' beyond piano music (fixes [#16](https://github.com/TimeToAlign/timetoalign/issues/16)) ([b918686](https://github.com/TimeToAlign/timetoalign/commit/b918686d6782cd1aadbf69ae93ccc2cf8bd1d88f))
* clarify interpolation methods with distinct y-values and 'next' strategy (fixes [#19](https://github.com/TimeToAlign/timetoalign/issues/19)) ([145a7af](https://github.com/TimeToAlign/timetoalign/commit/145a7afca4638533adde1d9ba04b35a2eff28e93))
* correct path ([7eeecb9](https://github.com/TimeToAlign/timetoalign/commit/7eeecb92cc9c8d4944b187774d98d6e29265544d))
* document large file timeout handling in test README ([fd545a2](https://github.com/TimeToAlign/timetoalign/commit/fd545a2290808950749b96536a4c4efd7891c50b))
* replace deprecated 'bundle' wording with 'store' (fixes [#17](https://github.com/TimeToAlign/timetoalign/issues/17)) ([7ed2ffc](https://github.com/TimeToAlign/timetoalign/commit/7ed2ffc36643254da941f5f4dca53bc42fc029ac))
* replace unreliable septuplet float example with 0.1*10 (fixes [#3](https://github.com/TimeToAlign/timetoalign/issues/3)) ([13f8567](https://github.com/TimeToAlign/timetoalign/commit/13f8567c3d47e4e1b4ae7c33a79abe89e50030fa))
* split notebooks into tuto-notebooks and howto-notebooks (Diátaxis) ([b1dc9e6](https://github.com/TimeToAlign/timetoalign/commit/b1dc9e6d3e58cd3cc4367a09b013ec362c4d300e))
* update test READMEs to reflect cleanup changes ([c481aca](https://github.com/TimeToAlign/timetoalign/commit/c481aca47e55617095bb2741c6db7c1d94b7996f))
* updates autodocs ([592fbdc](https://github.com/TimeToAlign/timetoalign/commit/592fbdc8d094b10f5982f4ae44303bc02da4f406))
* updates homepage ([4402640](https://github.com/TimeToAlign/timetoalign/commit/44026408749517d527008b363d6ca7c881e3d937))
* updates tutorial page ([3d5aa5f](https://github.com/TimeToAlign/timetoalign/commit/3d5aa5faab5cdf04afea0fc48169e01f5a660601))
* writes reduced tutorial notebooks, factoring out older content to how-to notebooks ([faa3fbf](https://github.com/TimeToAlign/timetoalign/commit/faa3fbf7f797ae73bcc573785273f82acea9b1f7))
