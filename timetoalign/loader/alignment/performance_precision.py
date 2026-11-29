"""PerformancePrecisionLoader: score-to-audio alignment from CAAMP exports.

A Performance Precision specimen is a directory exported by an
audio-to-score alignment tool.  It bundles three artifacts for a single
musical work:

* a ``.solo`` score file (a header-less tab-separated note table — see
  :class:`~timetoalign.loader.tabular.solo.SoloLoader`),
* a Verovio timemap ``.json`` file giving each measure's absolute
  quarter-note position, and
* an ``Alignments/`` directory holding, for every recorded performance,
  three alignment CSVs at the *note*, *bar*, and *beat* granularities.

Each alignment CSV has a ``LABEL,TIME,FRAME`` header.  ``LABEL`` is a
score position written ``"<measure>+<offset>"`` (the same convention as
the ``.solo`` file's first column); ``TIME`` is the onset in seconds (or
the literal ``"N"`` for a score position the aligner could not locate in
the recording); ``FRAME`` is the audio sample index (ignored here).

``PerformancePrecisionLoader`` ingests the whole directory in one call::

    bundle = PerformancePrecisionLoader.from_file(specimen_dir).create_bundle()

and produces an :class:`~timetoalign.alignment.bundle.AlignmentBundle`
with:

* one logical score timeline in quarters (absolute positions resolved
  against a :class:`~timetoalign.timelines.MeasureMap` built from the
  Verovio timemap), holding all ``.solo`` notes;
* one physical performance timeline per recording, in seconds; and
* a :class:`~timetoalign.alignment.claims.MatchClaim` per alignment row
  per granularity — synchronous claims for located onsets and NOMATCH
  claims for the dangling (``"N"``) score positions.  A row states a score
  position, not a score note.  A note row's claim names a
  :class:`~timetoalign.core.Projection` on the score timeline there,
  standing for the performer's MidiNote event the claim joins it to.  A bar or
  beat row states two positions where neither timeline holds an event, so
  its claim is CHUNK on both sides (:data:`~timetoalign.core.ids.CHUNK`):
  its anchor holds the two positions, and no Projection stands there.  A
  dangling row's NOMATCH claim names a score Projection standing for no
  event, which the dangling rows of every performer naming one score
  position share.

The Projections are added by ``create_bundle``, once the timelines are in
the bundle: a Projection's ID is unique among all Projections of the
bundle, so the bundle's package can be written.

The loader exposes that measure map as :attr:`measure_map` and attaches a
:class:`~timetoalign.maps.MeasureBeatMap` over it to the score timeline,
answering a quarter position's measure number and beat.

See Also:
    timetoalign.AlignmentBundle
    timetoalign.MatchClaim
    timetoalign.timelines.MeasureMap
"""

from __future__ import annotations

import csv
import json
import logging
from fractions import Fraction
from typing import TYPE_CHECKING, Any

from typing_extensions import Self

from timetoalign.alignment.claim_events import ClaimSide
from timetoalign.alignment.claims import NOMATCH
from timetoalign.core import Provenance, TimeUnit
from timetoalign.core.events import MidiNote
from timetoalign.core.ids import CMAP_PREFIX, MEASURE_MAP_PREFIX
from timetoalign.loader._ids import give_event_ids
from timetoalign.loader._sources import (
    Source,
    SourceLike,
    as_source,
    describe_source,
    find_sources,
    on_disk,
    sibling_source,
)
from timetoalign.loader.base import LOCATOR, PARSE_ID, AlignmentLoader
from timetoalign.loader.tabular.solo import SoloLoader
from timetoalign.maps import MeasureBeatMap
from timetoalign.timelines.factory import mint_timeline_id
from timetoalign.timelines.structure import MeasureMap
from timetoalign.timelines.types import (
    ContinuousLogicalTimeline,
    ContinuousPhysicalTimeline,
)

if TYPE_CHECKING:
    from timetoalign.alignment.bundle import AlignmentBundle
    from timetoalign.timelines.base import Timeline

module_logger = logging.getLogger(__name__)


# region Constants

#: Sentinel for an alignment row the aligner could not locate in audio.
_DANGLING = "N"

#: Granularities present in the ``Alignments/`` directory, mapped to the
#: filename-stem suffix that distinguishes them.  The note level is the
#: bare stem (no suffix).
_GRANULARITIES = {
    "note": "",
    "bar": "_bar",
    "beats": "_beats",
}

# endregion


# region PerformancePrecisionLoader


class PerformancePrecisionLoader(AlignmentLoader):
    """Load a Performance Precision specimen directory as an AlignmentBundle.

    The loader composes :class:`SoloLoader` internally for the ``.solo``
    score and :meth:`MeasureMap.from_verovio_timemap
    <timetoalign.timelines.MeasureMap.from_verovio_timemap>` for the measure
    structure, then resolves every ``"<measure>+<offset>"`` label — both
    the score notes and the per-performer alignment rows — into absolute
    quarter-note positions.

    **Usage follows the standard loader two-phase pattern:**

    1. ``loader.load(specimen_dir)`` — ingests the whole directory: the
       score and performance timelines with their notes, and every
       alignment row resolved to its two sides.
    2. ``loader.create_bundle()`` — assembles the AlignmentBundle and states
       every row as a MatchClaim in it, adding the Projections the note
       and dangling rows' claims stand on.
    3. ``loader.create_timeline(uid)`` / ``create_timelines()`` — retrieve
       individual timelines (the score holding its Projections once
       ``create_bundle`` has stated the claims).

    Args:
        score_unit: Unit for the score timeline. Default
            ``TimeUnit.quarters``.
        media_unit: Unit for the performance timelines. Default
            ``TimeUnit.seconds``.
        seed: The seed of the loader's ID minter (see ``Loader.load``).

    Every score note names the ``.solo`` file's parse and its data
    row there with its ``note_id``, the steps ``row`` and ``key``
    (:class:`SoloLoader`'s rule); every performed note the parse of its
    performer's note-level alignment CSV and its data row there, counted
    from 0 below the header line, with the row's LABEL
    (``row=<i>, key=<LABEL>``).
    """

    _enum_parameters = {"score_unit": TimeUnit, "media_unit": TimeUnit}

    def __init__(
        self,
        *,
        score_unit: TimeUnit = TimeUnit.quarters,
        media_unit: TimeUnit = TimeUnit.seconds,
        seed: int | None = None,
    ) -> None:
        super().__init__(seed=seed)
        self._score_unit = score_unit
        self._media_unit = media_unit

        self._score_timeline: ContinuousLogicalTimeline | None = None
        self._performance_timelines: dict[str, ContinuousPhysicalTimeline] = {}
        #: Per performer and granularity, in file order: the granularity,
        #: the performer's timeline and each row's two sides.
        self._rows: list[
            tuple[str, ContinuousPhysicalTimeline, list[tuple[Fraction, ClaimSide]]]
        ] = []
        self._measure_map: MeasureMap | None = None
        self._name: str | None = None

    # region Abstract-method satisfaction

    def _load_source(self, source: Source) -> Any:
        """Not used: a specimen directory is a single coherent unit.

        :class:`PerformancePrecisionLoader` ingests an entire specimen
        directory through :meth:`load`; the base class's per-source
        AlignmentStore merge does not apply.
        """
        raise NotImplementedError(
            "PerformancePrecisionLoader ingests a whole specimen directory "
            "via load(specimen_dir); per-source loading is not used."
        )

    # endregion

    # region Properties

    @property
    def measure_map(self) -> MeasureMap:
        """The measures of the Verovio timemap, in quarters."""
        if self._measure_map is None:
            raise RuntimeError("No specimen loaded yet. Call load() first.")
        return self._measure_map

    # endregion

    # region Loading

    def _seed_config(self) -> dict[str, object]:
        """The score and media units the timelines are built in, for the seed."""
        return {
            **super()._seed_config(),
            "score_unit": self._score_unit,
            "media_unit": self._media_unit,
        }

    def load(self, specimen_dir: SourceLike) -> Self:
        """Ingest a whole Performance Precision specimen directory.

        Args:
            specimen_dir: Source to the directory containing the ``.solo``
                file, the Verovio timemap ``.json``, and the
                ``Alignments/`` subdirectory, or that directory as a member
                of a ZIP archive, read in place.

        Returns:
            Self, for method chaining.

        Raises:
            FileNotFoundError: If the directory or a required artifact is
                missing.
            ValueError: If more than one ``.solo`` or timemap is present.
        """
        directory = as_source(specimen_dir)
        if not directory.is_dir():
            raise FileNotFoundError(f"Not a directory: {describe_source(directory)}")

        solo_path = self._resolve_single(directory, "*.solo")
        timemap_path = self._resolve_single(directory, "*.json")
        alignments_dir = directory / "Alignments"
        if not alignments_dir.is_dir():
            raise FileNotFoundError(
                f"No 'Alignments/' subdirectory in specimen: "
                f"{describe_source(directory)}"
            )

        self._sources = [solo_path, timemap_path, alignments_dir]
        self._start_minter(solo_path, timemap_path, alignments_dir)
        self._name = solo_path.stem

        # Measure structure first — needed to resolve every label.
        # The timemap reader takes a file on disk: a member is read from its copy.
        with on_disk(timemap_path) as timemap_file:
            self._measure_map = MeasureMap.from_verovio_timemap(
                timemap_file, id=self._id_minter.mint(MEASURE_MAP_PREFIX)
            )
        beats = MeasureBeatMap(self._measure_map, uid=self._id_minter.mint(CMAP_PREFIX))
        first_meter_quarters = self._first_meter_quarters(timemap_path)
        starts, m0_downbeat = self._build_measure_lookup(
            self._measure_map, first_meter_quarters
        )

        self._build_score_timeline(solo_path, starts, m0_downbeat, beats)
        self._performance_timelines = {}
        self._rows = []
        self._build_performers(alignments_dir, starts, m0_downbeat)

        return self

    @staticmethod
    def _resolve_single(directory: Source, pattern: str) -> Source:
        """Return the single file in *directory* matching *pattern*."""
        matches = find_sources(directory, pattern)
        if not matches:
            raise FileNotFoundError(
                f"No file matching '{pattern}' in specimen: "
                f"{describe_source(directory)}"
            )
        if len(matches) > 1:
            raise ValueError(
                f"Expected exactly one '{pattern}' in {describe_source(directory)}, "
                f"found {len(matches)}: {[m.name for m in matches]}"
            )
        return matches[0]

    @staticmethod
    def _first_meter_quarters(timemap_path: Source) -> Fraction:
        """Nominal length, in quarters, of the first measure.

        Read from the first ``measureOn`` entry's ``meterSig`` time
        signature (``"<mn> <num>/<den>"``).  A ``12/8`` signature is
        ``12/8`` of a whole note, i.e. ``12/8 * 4 == 6`` quarters.  This
        is the *nominal* bar length, distinct from the measure map's first
        actual length, which is only the gap to the first real boundary
        and is shortened by the anacrusis.
        """
        timemap = json.loads(timemap_path.read_text(encoding="utf-8"))
        for entry in timemap:
            if "measureOn" in entry:
                timesig = str(entry["meterSig"]).split()[1]
                numerator, denominator = timesig.split("/")
                return Fraction(int(numerator), int(denominator)) * 4
        raise ValueError(
            f"No measure boundaries in timemap: {describe_source(timemap_path)}"
        )

    @staticmethod
    def _build_measure_lookup(
        measure_map: MeasureMap,
        first_meter_quarters: Fraction,
    ) -> tuple[list[Fraction], Fraction]:
        """Build the LABEL-measure → quarter-start lookup.

        The ``.solo`` / alignment LABEL convention numbers measures from
        ``0`` (the anacrusis) upward.  The measure map's qstamps are
        the *first* sounding boundary of each bar, so LABEL measure ``M``
        for ``M >= 1`` maps directly to ``starts[M]``.

        The anacrusis (LABEL measure ``0``) is special: its offsets are
        measured from a *virtual full-bar downbeat* that precedes the
        first sounding note.  That virtual downbeat sits one nominal bar
        length before the first real boundary, i.e.
        ``starts[1] - <first measure's nominal meter length in quarters>``.

        Args:
            measure_map: The measure map built from the timemap.
            first_meter_quarters: Nominal length of the first measure in
                quarters (from the timemap's first meter signature).

        Returns:
            A ``(starts, m0_downbeat)`` pair, where ``starts`` is the list
            of measure-start quarter positions (length ``n_measures``) and
            ``m0_downbeat`` is the virtual downbeat of LABEL measure 0.
        """
        starts: list[Fraction] = []
        for measure in measure_map:
            # A timemap states the position of every measure.
            assert measure.qstamp is not None
            starts.append(measure.qstamp)
        # The bar the anacrusis belongs to nominally begins one full meter
        # length before the first real sounding boundary (``starts[1]``).
        reference = starts[1] if len(starts) > 1 else starts[0]
        m0_downbeat = reference - first_meter_quarters
        return starts, m0_downbeat

    @classmethod
    def _resolve_label(
        cls,
        measure: int,
        offset_wn: Fraction,
        starts: list[Fraction],
        m0_downbeat: Fraction,
    ) -> Fraction:
        """Resolve a single LABEL into absolute quarters.

        ``abs_quarters = measure_start[measure] + offset_wn * 4`` where
        ``offset_wn`` is the within-measure offset expressed in whole
        notes (``* 4`` converts whole notes → quarters).

        Args:
            measure: LABEL measure number (0 = anacrusis).
            offset_wn: Within-measure offset in whole notes.
            starts: Measure-start quarter positions.
            m0_downbeat: Virtual downbeat of LABEL measure 0.
        """
        measure_start = m0_downbeat if measure == 0 else starts[measure]
        return measure_start + offset_wn * 4

    def _build_score_timeline(
        self,
        solo_path: Source,
        starts: list[Fraction],
        m0_downbeat: Fraction,
        beats: MeasureBeatMap,
    ) -> None:
        """Compose SoloLoader and resolve every note onset to quarters.

        Resolution is array-based: the ``measure_number`` and ``mn_onset``
        struct columns are pulled once from the SoloLoader's PyArrow table
        and resolved column-wise into exact ``Fraction`` quarter positions
        — no per-event scalar materialisation on the hot path. *beats*, the
        measure view over the timemap's measures, is attached to the score
        timeline.
        """
        solo = SoloLoader.from_file(solo_path)
        self._adopt_parses(solo)
        table = solo.events.table
        locators = table.column(LOCATOR).to_pylist()
        parse_ids = table.column(PARSE_ID).to_pylist()

        measures = [int(r["mn"]) for r in table.column("measure_number").to_pylist()]
        onsets = [
            Fraction(r["numerator"], r["denominator"])
            for r in table.column("mn_onset").to_pylist()
        ]
        # ``pitch`` is the SoloLoader's EnharmonicPitch struct {midi_number}.
        # Carry it through verbatim so the score timeline keeps the
        # EnharmonicPitch affordance (a number-only source's most-expressive
        # faithful pitch type) instead of degrading it to a raw int.
        pitches = table.column("pitch").to_pylist()
        velocities = table.column("velocity").to_pylist()
        note_ids = [r["value"] for r in table.column("note_id").to_pylist()]

        abs_quarters = [
            self._resolve_label(m, off, starts, m0_downbeat)
            for m, off in zip(measures, onsets)
        ]

        score_tl = ContinuousLogicalTimeline(
            length=self.measure_map.total_actual_length,
            unit=self._score_unit,
            uid=mint_timeline_id(self._score_unit, self._id_minter, role="score"),
            name=self._name,
        )

        rows: list[dict[str, Any]] = []
        for i, q in enumerate(abs_quarters):
            rows.append(
                {
                    "start": q,
                    # The .solo states a MIDI pitch and velocity, no spelling.
                    "event_type": MidiNote.__name__,
                    "pitch": pitches[i],
                    "velocity": velocities[i],
                    "note_id": note_ids[i],
                    "measure_number": measures[i],
                    LOCATOR: locators[i],
                    PARSE_ID: parse_ids[i],
                }
            )
        give_event_ids(rows, self._id_minter)
        score_tl.add_events(rows, parses=self.parses)

        # Expose the measure/beat conversion on the timeline.  The view
        # answers a structure, not a unit, so it is attached for inspection
        # rather than resolved as a timestamp column.
        score_tl.add_conversion_map(beats)

        self._score_timeline = score_tl

    def _build_performers(
        self,
        alignments_dir: Source,
        starts: list[Fraction],
        m0_downbeat: Fraction,
    ) -> None:
        """Build one physical timeline + claim set per performer."""
        # Group the CSVs by performer key (the note-level stem).
        note_files = [
            p
            for p in find_sources(alignments_dir, "*.csv")
            if not p.stem.endswith(("_bar", "_beats"))
        ]

        for note_file in note_files:
            performer_key = note_file.stem
            self._build_one_performer(performer_key, note_file, starts, m0_downbeat)

    def _build_one_performer(
        self,
        performer_key: str,
        note_file: Source,
        starts: list[Fraction],
        m0_downbeat: Fraction,
    ) -> None:
        """Build a single performer's timeline and resolve its rows.

        The physical timeline holds one MidiNote event per *aligned* note-level
        row (dangling ``"N"`` rows have no audio coordinate). The rows of
        all three granularities are resolved to their two sides
        (:meth:`_resolve_rows`), stated as claims by :meth:`create_bundle`.
        """
        stem = note_file.stem

        # Read all three granularity files up front.
        granularity_rows: dict[str, list[tuple[int, Fraction, str, str]]] = {}
        for gran, suffix in _GRANULARITIES.items():
            path = sibling_source(note_file, f"{stem}{suffix}.csv")
            granularity_rows[gran] = self._read_alignment_csv(path)

        # Physical timeline length = max aligned TIME of the note level.
        aligned_times = [
            float(time_str)
            for _m, _off, time_str, _label in granularity_rows["note"]
            if time_str != _DANGLING
        ]
        perf_length = max(aligned_times) if aligned_times else 0.0

        perf_tl = ContinuousPhysicalTimeline(
            length=perf_length,
            unit=self._media_unit,
            uid=mint_timeline_id(self._media_unit, self._id_minter, role="perf"),
            name=performer_key,
        )
        perf_events = [
            {
                "start": float(time_str),
                # A performed note: its onset, its pitch unstated.
                "event_type": MidiNote.__name__,
                **self._stamp(note_file, [("row", i)], label),
            }
            for i, (_m, _off, time_str, label) in enumerate(granularity_rows["note"])
            if time_str != _DANGLING
        ]
        give_event_ids(perf_events, self._id_minter)
        perf_note_ids = perf_tl.add_events(perf_events, parses=self.parses)
        self._performance_timelines[performer_key] = perf_tl
        self._resolve_rows(
            granularity_rows,
            perf_tl,
            perf_note_ids,
            starts,
            m0_downbeat,
        )

    def _resolve_rows(
        self,
        granularity_rows: dict[str, list[tuple[int, Fraction, str, str]]],
        perf_tl: ContinuousPhysicalTimeline,
        perf_note_ids: list[str],
        starts: list[Fraction],
        m0_downbeat: Fraction,
    ) -> None:
        """Resolve one performer's rows to the two sides of their claims.

        Each row's score side is its LABEL's position in quarters; its
        performance side the performed MidiNote (an aligned note-level row), the
        position of its TIME (an aligned bar- or beat-level row), or the
        NOMATCH sentinel (a dangling row).

        Args:
            granularity_rows: The rows of each granularity, in file order.
            perf_tl: The performer's timeline.
            perf_note_ids: The ids of its MidiNote events, one per aligned
                note-level row, in row order.
            starts: Measure-start quarter positions.
            m0_downbeat: Virtual downbeat of LABEL measure 0.
        """
        notes = iter(perf_note_ids)
        for gran, rows in granularity_rows.items():
            sides: list[tuple[Fraction, ClaimSide]] = []
            for measure, offset_wn, time_str, _label in rows:
                quarters = self._resolve_label(measure, offset_wn, starts, m0_downbeat)
                performed: ClaimSide
                if time_str == _DANGLING:
                    performed = NOMATCH
                elif gran == "note":
                    performed = next(notes)
                else:
                    performed = {"start": float(time_str)}
                sides.append((quarters, performed))
            self._rows.append((gran, perf_tl, sides))

    @staticmethod
    def _read_alignment_csv(path: Source) -> list[tuple[int, Fraction, str, str]]:
        """Read a ``LABEL,TIME,FRAME`` alignment CSV.

        Returns:
            A list of ``(measure, offset_in_whole_notes, time_str, label)``
            tuples, one per data row.  ``time_str`` is kept as a string so the
            dangling ``"N"`` sentinel survives; ``label`` is the row's LABEL
            verbatim.
        """
        rows: list[tuple[int, Fraction, str, str]] = []
        with path.open("r", encoding="utf-8", newline="") as handle:
            reader = csv.reader(handle)
            next(reader, None)  # header
            for record in reader:
                if not record:
                    continue
                label, time_str = record[0], record[1]
                measure_str, offset_str = label.split("+")
                numerator, denominator = offset_str.split("/")
                rows.append(
                    (
                        int(measure_str),
                        Fraction(int(numerator), int(denominator)),
                        time_str,
                        label,
                    )
                )
        return rows

    # endregion

    # region Domain Object Creation

    def create_bundle(self) -> "AlignmentBundle":
        """Assemble an AlignmentBundle from the loaded specimen.

        The timelines join the bundle first; then every row is stated as a
        MatchClaim between events
        (:meth:`AlignmentBundle.create_match_claims
        <timetoalign.alignment.bundle.AlignmentBundle.create_match_claims>`),
        one call per performer and granularity, in file order:

        * an aligned note-level row: a Projection on the score at its
          LABEL's position stands for the performed MidiNote event
          (``projection_of`` naming it), and the claim joins the two;
        * an aligned bar- or beat-level row: both sides are positions where
          neither timeline holds an event, so the claim is CHUNK on both
          sides (:data:`~timetoalign.core.ids.CHUNK`), its anchor holding
          the two positions, and no Projection is added;
        * a dangling row: a NOMATCH claim from a score Projection standing
          for no event.

        A timeline keeps one Projection per position and event it stands
        for, so the dangling positions every performer shares stand once on
        the score timeline, and a second call adds no Projection. Every
        Projection is added while its timeline is in the bundle, so its ID
        is minted unique among all Projections of the bundle and the
        bundle's package can be written.

        Returns:
            An ``AlignmentBundle`` with the score timeline in its own
            ``"score"`` group, each performer timeline standalone, and all
            MatchClaims as cross-group claims.

        Raises:
            RuntimeError: If ``load()`` has not been called yet.
        """
        from timetoalign.alignment.bundle import AlignmentBundle

        score_tl = self._score_timeline
        if score_tl is None:
            raise RuntimeError(
                "No specimen loaded yet. Call load() before create_bundle()."
            )

        bundle = AlignmentBundle(name=self._name)
        bundle.add_timeline(score_tl, as_group="score")
        for perf_tl in self._performance_timelines.values():
            bundle.add_timeline(perf_tl)
        for gran, perf_tl, sides in self._rows:
            bundle.create_match_claims(
                [
                    ({"start": quarters}, score_tl.id, performed, perf_tl.id)
                    for quarters, performed in sides
                ],
                provenance=Provenance(
                    method="imported", note=f"performance_precision {gran}"
                ),
            )
        return bundle

    def create_timelines(self, id_pattern: str | None = None) -> list["Timeline"]:
        """Return all timelines: ``[score, performer_1, ..., performer_n]``.

        Args:
            id_pattern: Optional regex pattern to filter timeline IDs.
        """
        if self._score_timeline is None:
            return []
        timelines = [self._score_timeline, *self._performance_timelines.values()]
        return self._filter_timelines_by_id_pattern(timelines, id_pattern)

    def create_timeline(self, uid: str | None = None, **kwargs: Any) -> "Timeline":
        """Return a single timeline by uid, role, or performer key.

        Args:
            uid: ``"score"`` (or the score uid, ``score:clt_…``) for the
                score timeline; a performer key (``"Chopin_Ashkenazy"``, the
                timeline's name) or its uid (``perf:cpt_…``) for a
                performance timeline.

        Raises:
            KeyError: If no timeline matches.
            RuntimeError: If ``load()`` has not been called yet.
        """
        if self._score_timeline is None:
            raise RuntimeError(
                "No specimen loaded yet. Call load() before create_timeline()."
            )

        if uid in ("score", self._score_timeline.id):
            return self._score_timeline

        if uid in self._performance_timelines:
            return self._performance_timelines[uid]

        for performer_key, perf_tl in self._performance_timelines.items():
            if uid == perf_tl.id:
                return perf_tl

        raise KeyError(
            f"No timeline with uid or role '{uid}'. Available: 'score', "
            + ", ".join(f"'{k}'" for k in self._performance_timelines)
        )

    # endregion

    # region Magic Methods

    def __repr__(self) -> str:
        n_perf = len(self._performance_timelines)
        n_claims = sum(len(sides) for _, _, sides in self._rows)
        return f"PerformancePrecisionLoader(performers={n_perf}, " f"claims={n_claims})"

    # endregion


# endregion
