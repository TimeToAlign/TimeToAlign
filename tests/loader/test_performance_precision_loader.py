"""Tests for PerformancePrecisionLoader — CAAMP audio-to-score alignments.

This module tests ``PerformancePrecisionLoader`` against the Chopin
Nocturne Op. 9 No. 2 specimen in the ``performance_precision`` corpus: a
``.solo`` score, a Verovio timemap ``.json``, and an ``Alignments/``
directory holding three CSVs (note / bar / beat) for each of 7
recordings.

It verifies:

- the composed ``SoloLoader`` (2494 events),
- the ``MeasureMap`` built from the timemap (38 measures, length 212.5),
  and the ``MeasureBeatMap`` over it on the score timeline,
- the measure+offset → absolute-quarter resolver (validated anchors),
- the score timeline (2494 notes, quarters, pickup note at 0),
- per-performer MatchClaim counts (559 note = 480 sync + 79 NOMATCH;
  32 bar; 376 beat) and the bundle totals (8 timelines, 6769 claims),
- every located row, at every granularity, an alignment anchor: CHUNK on
  both sides, its anchor the row's resolved LABEL and its TIME, no event
  on any performance timeline; every dangling row a NOMATCH claim from a
  score Projection standing for no event, one per position.

All counts and coordinates are exact per the Zero Tolerance Validation
Policy.  Validation logic is documented in ``tests/loader/README.md``.
"""

from __future__ import annotations

import csv
import json
from fractions import Fraction
from pathlib import Path
from typing import Any

import pyarrow.compute as pc
import pyarrow.parquet as pq
import pytest

from tests.alignment.helpers import node_column
from tests.loader.minting import shape, shapes
from timetoalign.alignment.bundle import AlignmentBundle
from timetoalign.alignment.claims import MatchClaim
from timetoalign.core import (
    CHUNK,
    NOMATCH,
    Coordinate,
    EnharmonicPitch,
    Provenance,
    TimeUnit,
)
from timetoalign.core.time import struct_to_rational
from timetoalign.loader.alignment import PerformancePrecisionLoader
from timetoalign.loader.tabular.solo import SoloLoader
from timetoalign.maps import MeasureBeatMap
from timetoalign.testdata import ensure_data
from timetoalign.timelines import MeasureMap

SPECIMEN_DIR = ensure_data("performance_precision")
SOLO_PATH = SPECIMEN_DIR / "Chopin Nocturne Op. 9 No. 2.solo"

PERFORMERS = [
    "Chopin_Ashkenazy",
    "Chopin_Barenboim",
    "Chopin_Freire",
    "Chopin_Horowitz",
    "Chopin_Pollini",
    "Chopin_Rachmaninoff",
    "Chopin_Rubinstein",
]


@pytest.fixture
def loader() -> PerformancePrecisionLoader:
    return PerformancePrecisionLoader.from_file(SPECIMEN_DIR)


@pytest.fixture
def bundle(loader: PerformancePrecisionLoader):
    return loader.create_bundle()


# region Composed SoloLoader


def test_composed_solo_loader_event_count() -> None:
    """The internally-composed SoloLoader yields 2494 events."""
    solo = SoloLoader.from_file(SOLO_PATH)
    assert len(solo.events) == 2494


# endregion


# region Measure map


def test_measure_map(loader: PerformancePrecisionLoader) -> None:
    mm = loader.measure_map
    assert isinstance(mm, MeasureMap)
    assert len(mm) == 38
    assert mm.total_actual_length == Fraction(425, 2)
    assert mm[0].qstamp == Fraction(0)
    assert mm[1].qstamp == Fraction(1, 2)
    assert mm[0].name == "1"
    assert mm[-1].name == "38"
    assert [measure.count for measure in mm] == list(range(1, 39))


def test_the_score_reads_the_measure_map(loader: PerformancePrecisionLoader) -> None:
    (beats,) = loader.create_timeline("score")._conversion_maps.values()
    assert isinstance(beats, MeasureBeatMap)
    assert beats.measure_map is loader.measure_map


# endregion


# region Label resolver


@pytest.mark.parametrize(
    "label,expected",
    [
        ("0+11/8", Fraction(0)),
        ("1+0/1", Fraction(1, 2)),
        ("2+0/1", Fraction(13, 2)),
        ("3+0/1", Fraction(25, 2)),
        ("32+3/4", Fraction(379, 2)),
        ("37+3/2", Fraction(425, 2)),
    ],
)
def test_resolver_anchors(
    loader: PerformancePrecisionLoader, label: str, expected: Fraction
) -> None:
    """Validated measure+offset → absolute-quarter anchors."""
    timemap = SPECIMEN_DIR / "Chopin Nocturne Op. 9 No. 2.json"
    first_meter = loader._first_meter_quarters(timemap)
    starts, m0 = loader._build_measure_lookup(loader.measure_map, first_meter)

    measure_str, offset_str = label.split("+")
    numerator, denominator = offset_str.split("/")
    offset_wn = Fraction(int(numerator), int(denominator))
    got = loader._resolve_label(int(measure_str), offset_wn, starts, m0)
    assert got == expected


def test_anacrusis_virtual_downbeat(loader: PerformancePrecisionLoader) -> None:
    """LABEL measure 0's virtual downbeat sits at -5.5 quarters."""
    timemap = SPECIMEN_DIR / "Chopin Nocturne Op. 9 No. 2.json"
    first_meter = loader._first_meter_quarters(timemap)
    _starts, m0 = loader._build_measure_lookup(loader.measure_map, first_meter)
    assert m0 == Fraction(-11, 2)


# endregion


# region Score timeline


def _event_type_counts(timeline: Any) -> dict[str, int]:
    """Count a timeline's own events per event type."""
    counts = pc.value_counts(timeline.events._table.column("event_type"))
    return {row["values"]: row["counts"] for row in counts.to_pylist()}


def _events_by_id(timeline: Any) -> dict[str, dict[str, Any]]:
    """A timeline's own events as stored rows, keyed by id."""
    return {row["id"]: row for row in timeline.events._table.to_pylist()}


def test_load_adds_no_projection(loader: PerformancePrecisionLoader) -> None:
    """``load`` resolves the rows; the Projections come with ``create_bundle``."""
    assert _event_type_counts(loader.create_timeline("score")) == {"MidiNote": 2494}
    for performer_key in PERFORMERS:
        assert _event_type_counts(loader.create_timeline(performer_key)) == {}


def test_score_timeline_basics(loader: PerformancePrecisionLoader, bundle) -> None:
    """2494 notes; 79 Projections, one per dangling position, standing for no event."""
    score = loader.create_timeline("score")
    assert _event_type_counts(score) == {"MidiNote": 2494, "Projection": 79}
    assert len(score.events) == 2573
    projections = score.events.filter(event_type="Projection").table
    assert projections.column("projection_of").null_count == 79
    assert score.unit == TimeUnit.quarters
    assert score.length.value == 212.5


def test_score_pickup_note_at_zero(loader: PerformancePrecisionLoader) -> None:
    """The pickup note (note_id 'n1b8xktz') resolves to quarter 0."""
    score = loader.create_timeline("score")
    table = score.events._table
    note_ids = table.column("note_id").to_pylist()
    starts = table.column("start").to_pylist()
    idx = note_ids.index("n1b8xktz")
    assert starts[idx]["value"] == 0.0
    assert starts[idx]["numerator"] == 0


def test_score_first_full_bar_note(loader: PerformancePrecisionLoader) -> None:
    """A 1+0/1 note resolves to quarter 1/2 (0.5)."""
    score = loader.create_timeline("score")
    starts = score.events._table.column("start").to_pylist()
    values = {s["value"] for s in starts}
    assert 0.5 in values


def test_score_carries_pitch(loader: PerformancePrecisionLoader) -> None:
    """The EnharmonicPitch view is carried through from the SoloLoader.

    A ``.solo`` file is number-only, so its most-expressive faithful
    pitch type is EnharmonicPitch, afforded by the ``midi_pitch``
    integer the SoloLoader names its MIDI pitch column, which the score
    timeline keeps under that name.  The pickup note's MIDI pitch is 70
    in the ``.solo`` file.
    """
    score = loader.create_timeline("score")
    table = score.events._table
    note_ids = table.column("note_id").to_pylist()
    pitches = table.column("midi_pitch").to_pylist()
    idx = note_ids.index("n1b8xktz")
    assert "pitch" not in table.column_names
    assert pitches[idx] == 70
    assert score.events.get_field(EnharmonicPitch)[idx] == EnharmonicPitch(
        midi_number=70
    )


# endregion


# region Performer timelines & claim counts


def test_bundle_timeline_count(bundle) -> None:
    """1 score group + 7 standalone performers = 8 timelines."""
    assert len(bundle.timelines) == 8


def test_total_claim_counts(bundle) -> None:
    claims = bundle.get_match_claims()
    assert len(claims) == 6769
    sync = sum(1 for c in claims if c.is_synchronous)
    nomatch = sum(1 for c in claims if not c.is_synchronous)
    assert sync == 6216
    assert nomatch == 553


def _performer_id(bundle, performer_key: str) -> str:
    """The id of the performer's timeline in *bundle*, found by its name."""
    (found,) = [
        timeline_id
        for timeline_id, timeline in bundle.timelines.items()
        if timeline.name == performer_key
    ]
    return found


@pytest.mark.parametrize("performer_key", PERFORMERS)
def test_the_performance_timelines_hold_no_event(
    loader: PerformancePrecisionLoader, bundle, performer_key: str
) -> None:
    """The alignment files state positions, never a performed event."""
    performed = bundle.timelines[_performer_id(bundle, performer_key)]
    assert len(performed.events) == 0
    assert performed.registry.table.num_rows == 0
    # No event names an alignment CSV: the one parse is the .solo file's.
    assert [Path(str(parse.source)).name for parse in loader.parses] == [SOLO_PATH.name]


def _performer_claims(bundle, performer_key: str) -> list[MatchClaim]:
    perf_tl_id = _performer_id(bundle, performer_key)
    return [
        c for c in bundle.get_match_claims() if c.nodes[1].timeline_id == perf_tl_id
    ]


def _by_granularity(claims: list[MatchClaim], granularity: str) -> list[MatchClaim]:
    note = f"performance_precision {granularity}"
    return [c for c in claims if c.provenance.note == note]


@pytest.mark.parametrize("performer_key", PERFORMERS)
def test_per_performer_counts(bundle, performer_key: str) -> None:
    """Every performer: note 559 (480 sync + 79 N), bar 32, beat 376."""
    claims = _performer_claims(bundle, performer_key)

    note = _by_granularity(claims, "note")
    bar = _by_granularity(claims, "bar")
    beats = _by_granularity(claims, "beats")

    assert len(note) == 559
    assert sum(1 for c in note if c.is_synchronous) == 480
    assert sum(1 for c in note if not c.is_synchronous) == 79

    assert len(bar) == 32
    assert all(c.is_synchronous for c in bar)

    assert len(beats) == 376
    assert all(c.is_synchronous for c in beats)


def test_performer_physical_timeline(
    loader: PerformancePrecisionLoader, bundle
) -> None:
    """No event; the length is the latest located note-level time."""
    perf = loader.create_timeline("Chopin_Ashkenazy")
    assert perf.unit == TimeUnit.seconds
    assert _event_type_counts(perf) == {}
    assert perf.length == Coordinate(209.142, TimeUnit.seconds)


def test_claim_provenance(bundle) -> None:
    """Every claim records how it was imported, per granularity."""
    claims = _performer_claims(bundle, "Chopin_Ashkenazy")
    assert {claim.provenance for claim in claims} == {
        Provenance(method="imported", note=f"performance_precision {granularity}")
        for granularity in ("note", "bar", "beats")
    }
    assert {claim.certainty for claim in claims} == {1.0}


def _stored_start(row: dict[str, Any]) -> Fraction:
    return struct_to_rational(row["start"])


def _measure_starts() -> dict[int, Fraction]:
    """Each LABEL measure's start in quarters, read from the Verovio timemap alone.

    The timemap's M-th entry naming a ``measureOn`` starts LABEL measure M
    (its ``qstamp``). Measure 0 is the anacrusis, its offsets counted from
    the full bar's downbeat before it: measure 1's start less the first
    bar's length, its ``meterSig`` (``"1 12/8"``) in whole notes times 4.
    """
    timemap = SPECIMEN_DIR / "Chopin Nocturne Op. 9 No. 2.json"
    entries = [
        entry for entry in json.loads(timemap.read_text()) if "measureOn" in entry
    ]
    starts = {m: Fraction(entry["qstamp"]) for m, entry in enumerate(entries)}
    _, meter = entries[0]["meterSig"].split()
    beats, unit = meter.split("/")
    starts[0] = starts[1] - Fraction(int(beats), int(unit)) * 4
    return starts


def _csv_rows(performer_key: str, granularity: str) -> list[tuple[Fraction, str]]:
    """Each data row of one alignment CSV: its LABEL in quarters and its TIME.

    A LABEL ``M+n/d`` lies ``n/d`` whole notes after measure M's start
    (:func:`_measure_starts`).
    """
    suffix = {"note": "", "bar": "_bar", "beats": "_beats"}[granularity]
    path = SPECIMEN_DIR / "Alignments" / f"{performer_key}{suffix}.csv"
    starts = _measure_starts()
    with open(path, newline="") as handle:
        records = list(csv.reader(handle))[1:]
    rows = []
    for label, time, _frame in records:
        measure, offset = label.split("+")
        rows.append((starts[int(measure)] + Fraction(offset) * 4, time))
    return rows


def test_the_timemap_reads_the_hard_coded_labels() -> None:
    """The test's own reading gives the positions worked out by hand.

    Among them labels after the meter changes (3/4 from measure 33, 2/4 in
    35, 12/8 again from 36), where every row of the specimen dangles.
    """
    starts = _measure_starts()
    labels = {
        "0+11/8": Fraction(0),
        "1+1/8": Fraction(1),
        "32+3/4": Fraction(379, 2),
        "34+1/32": Fraction(1565, 8),
        "35+15/32": Fraction(1603, 8),
        "36+11/8": Fraction(206),
        "37+3/4": Fraction(419, 2),
    }
    read = {}
    for label in labels:
        measure, offset = label.split("+")
        read[label] = starts[int(measure)] + Fraction(offset) * 4
    assert read == labels


@pytest.mark.parametrize("performer_key", PERFORMERS)
def test_every_claim_is_its_row(loader, bundle, performer_key: str) -> None:
    """A located row of any granularity is an anchor, CHUNK on both sides.

    A dangling row is a NOMATCH claim from a score Projection standing for
    no event, at the row's position.
    """
    score = _events_by_id(loader.create_timeline("score"))
    claims = _performer_claims(bundle, performer_key)
    for granularity in ("note", "bar", "beats"):
        rows = _csv_rows(performer_key, granularity)
        stated = _by_granularity(claims, granularity)
        assert len(stated) == len(rows)
        for claim, (quarters, time) in zip(stated, rows, strict=True):
            if time == "N":
                assert claim.nodes[1].event_id == NOMATCH
                projection = score[claim.nodes[0].event_id]
                assert projection["event_type"] == "Projection"
                assert projection["projection_of"] is None
                assert _stored_start(projection) == quarters
                continue
            assert (claim.nodes[0].event_id, claim.nodes[1].event_id) == (CHUNK, CHUNK)
            assert claim.chunk_nodes == claim.nodes
            assert claim.nodes[0].start.value == quarters
            assert claim.nodes[1].start.value == float(time)


def test_ashkenazy_first_note_claims(bundle) -> None:
    """The first three note rows: anchors at their LABEL in quarters and TIME."""
    note_claims = _by_granularity(_performer_claims(bundle, "Chopin_Ashkenazy"), "note")
    assert [
        (
            claim.nodes[0].event_id,
            claim.nodes[1].event_id,
            claim.nodes[0].start,
            claim.nodes[1].start,
        )
        for claim in note_claims[:3]
    ] == [
        (
            CHUNK,
            CHUNK,
            Coordinate(Fraction(0), TimeUnit.quarters),
            Coordinate(9.472, TimeUnit.seconds),
        ),
        (
            CHUNK,
            CHUNK,
            Coordinate(Fraction(1, 2), TimeUnit.quarters),
            Coordinate(10.272, TimeUnit.seconds),
        ),
        (
            CHUNK,
            CHUNK,
            Coordinate(Fraction(1), TimeUnit.quarters),
            Coordinate(11.072, TimeUnit.seconds),
        ),
    ]
    assert all(
        type(claim.nodes[0].start.value) is Fraction for claim in note_claims[:3]
    )
    assert all(type(claim.nodes[1].start.value) is float for claim in note_claims[:3])


def test_ashkenazy_last_note_claims(loader, bundle) -> None:
    """The last located note row and the last row, after the meter changes.

    ``32+3/4,209.142`` is an anchor at (379/2 quarters, 209.142 seconds);
    ``37+3/4,N,N``, the file's last row, a NOMATCH claim from a Projection
    at 419/2 quarters standing for no event.
    """
    note_claims = _by_granularity(_performer_claims(bundle, "Chopin_Ashkenazy"), "note")
    located = [claim for claim in note_claims if claim.nodes[1].event_id != NOMATCH]
    last_located = located[-1]
    assert (last_located.nodes[0].event_id, last_located.nodes[1].event_id) == (
        CHUNK,
        CHUNK,
    )
    assert last_located.nodes[0].start == Coordinate(
        Fraction(379, 2), TimeUnit.quarters
    )
    assert last_located.nodes[1].start == Coordinate(209.142, TimeUnit.seconds)
    last = note_claims[-1]
    assert last.nodes[1].event_id == NOMATCH
    projection = _events_by_id(loader.create_timeline("score"))[last.nodes[0].event_id]
    assert projection["projection_of"] is None
    assert _stored_start(projection) == Fraction(419, 2)


def test_the_bundle_s_package_is_written_and_read_back(bundle, tmp_path: Path) -> None:
    """Every Projection is minted in the bundle: one ID each, all distinct."""
    note = _by_granularity(_performer_claims(bundle, "Chopin_Ashkenazy"), "note")
    first = next(claim for claim in note if claim.is_nomatch)
    assert shape(first.nodes[0].event_id) == "projection"

    bundle.to_file(tmp_path / "package.yaml")
    registry = pq.read_table(tmp_path / "tables" / "registry.parquet")
    table = registry.filter(pc.equal(registry.column("kind"), "Projection"))
    ids = table.column("id").to_pylist()
    assert len(set(ids)) == len(ids) == 79
    assert set(shapes(ids)) == {"projection"}
    assert first.nodes[0].event_id in ids
    counts = pc.value_counts(table.column("timeline_id")).to_pylist()
    (score_id,) = [
        timeline_id
        for timeline_id in bundle.timelines
        if shape(timeline_id) == "score:clt"
    ]
    assert {row["values"]: row["counts"] for row in counts} == {score_id: 79}
    # A Projection lives in the registry alone: no pre-parsed table holds it,
    # and its registry row states what it stands for, as the event in memory.
    assert not (tmp_path / "tables" / "Projection.parquet").exists()
    assert set(table.column("location").to_pylist()) == {None}
    in_memory = _events_by_id(bundle.get_timeline(score_id))
    assert {row["id"]: row["projection_of"] for row in table.to_pylist()} == {
        event_id: in_memory[event_id]["projection_of"] for event_id in ids
    }
    claims = pq.read_table(tmp_path / "tables" / "MatchClaim.parquet")
    sides = list(
        zip(
            node_column(claims, 0, "event_id"),
            node_column(claims, 1, "event_id"),
            strict=True,
        )
    )
    assert sides.count((CHUNK, CHUNK)) == 6216
    assert sum(1 for _, b in sides if b == NOMATCH) == 553
    read = AlignmentBundle.from_file(tmp_path / "package.yaml")
    assert read.match_claim_table == bundle.match_claim_table
    assert len(read.get_match_claims()) == 6769


# endregion


# region Coordinate spot-check


def test_ashkenazy_bar_spot_check(bundle) -> None:
    """Ashkenazy bar claim for LABEL 1+0/1: score 0.5 quarters, 10.272 s."""
    bar_claims = _by_granularity(_performer_claims(bundle, "Chopin_Ashkenazy"), "bar")
    synchronous = [c for c in bar_claims if c.is_synchronous]
    # The first bar row of the file is LABEL 1+0/1 (the first downbeat).
    first = synchronous[0]
    assert (first.nodes[0].event_id, first.nodes[1].event_id) == (CHUNK, CHUNK)
    assert first.nodes[0].start.value == Fraction(1, 2)
    assert first.nodes[0].start.unit is TimeUnit.quarters
    assert first.nodes[1].start.value == 10.272
    assert first.nodes[1].start.unit is TimeUnit.seconds


# endregion


# region Loader API


def test_create_timelines_returns_eight(loader: PerformancePrecisionLoader) -> None:
    timelines = loader.create_timelines()
    assert len(timelines) == 8
    assert shape(timelines[0].id) == "score:clt"


def test_create_timelines_id_pattern_filters(
    loader: PerformancePrecisionLoader,
) -> None:
    """The pinned 8-timeline bundle has 7 performer timelines."""
    assert len(loader.create_timelines(id_pattern=r"^score:")) == 1
    assert len(loader.create_timelines(id_pattern=r"^perf:")) == 7


def test_create_timelines_id_pattern_no_match(
    loader: PerformancePrecisionLoader,
) -> None:
    """An unmatched ID pattern returns no timelines."""
    assert loader.create_timelines(id_pattern=r"^missing:") == []


def test_create_timeline_by_score_role(loader: PerformancePrecisionLoader) -> None:
    score = loader.create_timeline("score")
    assert score is loader.create_timelines()[0]
    assert shape(score.id) == "score:clt"


def test_create_timeline_by_performer_uid(
    loader: PerformancePrecisionLoader,
) -> None:
    by_key = loader.create_timeline("Chopin_Ashkenazy")
    tl = loader.create_timeline(by_key.id)
    assert tl is by_key
    assert shape(tl.id) == "perf:cpt"
    assert tl.name == "Chopin_Ashkenazy"


def test_create_timeline_unknown_raises(
    loader: PerformancePrecisionLoader,
) -> None:
    with pytest.raises(KeyError):
        loader.create_timeline("does_not_exist")


def test_load_source_not_used() -> None:
    loader = PerformancePrecisionLoader()
    with pytest.raises(NotImplementedError):
        loader._load_source(SOLO_PATH)


# endregion
