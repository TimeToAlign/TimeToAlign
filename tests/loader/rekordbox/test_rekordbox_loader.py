"""Exact validation for Rekordbox collection loading.

The validation logic is stated in this folder's README: the seconds timeline,
its measure map and fm anchors, the IDs, and the synthetic grids of section (h).
The metric map itself is tested in ``test_rekordbox_metric_map.py``.
"""

import json
import warnings
from fractions import Fraction
from pathlib import Path
from urllib.parse import unquote

import pytest

from tests.loader.minting import minted, shapes
from timetoalign import Coordinate, Interval, NumberType, TimeUnit
from timetoalign.alignment import AlignmentBundle
from timetoalign.core.events import (
    IrregularMeasure,
    MeasureConstituent,
    RegularMeasure,
)
from timetoalign.loader import RekordboxLoader
from timetoalign.maps import QuartersToFloatingMeasures
from timetoalign.timelines import MeasureMap, Timeline
from timetoalign.timelines.metric import MetricAddress

_DEFAULT_LOCATION = object()


def _track_xml(
    track_id: str,
    name: str,
    *,
    total_time: str = "8",
    tempos: str = "",
    sample_rate: str | None = "48000",
    location: object = _DEFAULT_LOCATION,
) -> str:
    if not tempos:
        tempos = '<TEMPO Inizio="0" Bpm="60" Metro="4/4" Battito="1" />'
    if location is _DEFAULT_LOCATION:
        location = f"file:///{name}.wav"
    optional = ""
    if sample_rate is not None:
        optional += f' SampleRate="{sample_rate}"'
    if location is not None:
        optional += f' Location="{location}"'
    return f"""
    <TRACK TrackID="{track_id}" Name="{name}" TotalTime="{total_time}"
           AverageBpm="90"{optional}>
      {tempos}
      <POSITION_MARK Name="cue" Type="0" Start="1.25" Num="0" />
    </TRACK>
    """


def _write_collection(tmp_path: Path, tracks: str) -> Path:
    path = tmp_path / "rekordbox.xml"
    path.write_text(
        f"""<?xml version="1.0" encoding="UTF-8"?>
        <DJ_PLAYLISTS>
          <COLLECTION Entries="2">{tracks}</COLLECTION>
          <PLAYLISTS><NODE><TRACK Key="not-a-collection-track" /></NODE></PLAYLISTS>
        </DJ_PLAYLISTS>
        """,
        encoding="utf-8",
    )
    return path


_PICKUP_TEMPOS = """
  <TEMPO Inizio="0" Bpm="60" Metro="4/4" Battito="4" />
  <TEMPO Inizio="3.5" Bpm="120" Metro="4/4" Battito="2" />
  <TEMPO Inizio="7" Bpm="120" Metro="4/4" Battito="1" />
"""
_PHANTOM_TEMPOS = """
  <TEMPO Inizio="0.5" Bpm="120" Metro="4/4" Battito="1" />
  <TEMPO Inizio="10.51" Bpm="120" Metro="4/4" Battito="1" />
  <TEMPO Inizio="20.31" Bpm="120" Metro="4/4" Battito="1" />
"""
_REANCHOR_TEMPOS = """
  <TEMPO Inizio="0" Bpm="60" Metro="4/4" Battito="1" />
  <TEMPO Inizio="6.01" Bpm="120" Metro="4/4" Battito="3" />
"""
_RESTATED_TEMPOS = """
  <TEMPO Inizio="0" Bpm="120" Metro="4/4" Battito="1" />
  <TEMPO Inizio="30" Bpm="128" Metro="4/4" Battito="3" />
"""
_SILENT_TEMPOS = """
  <TEMPO Inizio="0" Bpm="60" Metro="4/4" Battito="1" />
  <TEMPO Inizio="5.2" Bpm="120" Metro="4/4" Battito="1" />
  <TEMPO Inizio="5.3" Bpm="60" Metro="4/4" Battito="2" />
"""
_METER_CHANGE_TEMPOS = """
  <TEMPO Inizio="0" Bpm="120" Metro="4/4" Battito="1" />
  <TEMPO Inizio="2" Bpm="120" Metro="3/4" Battito="1" />
"""


def _fm_at_downbeats(
    timeline: Timeline, downbeats: dict[int, Fraction]
) -> dict[int, float]:
    """Read each downbeat, given exactly, through the timeline's fm axis."""
    floating_measures = timeline.get_conversion_map(TimeUnit.floating_measures)
    assert floating_measures is not None
    return {
        measure: floating_measures(seconds) for measure, seconds in downbeats.items()
    }


def _timeline_of(bundle: AlignmentBundle, track_id: str) -> Timeline:
    """The bundle's timeline of the collection track *track_id*."""
    return next(
        timeline
        for timeline in bundle.timelines.values()
        if timeline.meta["TrackID"] == track_id
    )


def test_pickup_grid_change_and_trailing_measure_are_exact(tmp_path: Path) -> None:
    path = _write_collection(
        tmp_path,
        _track_xml("1", "Grid Study", tempos=_PICKUP_TEMPOS),
    )

    loader = RekordboxLoader.from_file(path)
    timeline = loader.create_timeline()
    measure_map = loader.create_measure_map()
    assert isinstance(measure_map, MeasureMap)
    # The map is quarter-anchored; the track timeline's axis is seconds.
    assert timeline.measure_map is None
    measures = measure_map.measures
    floating_measures = timeline.get_conversion_map(TimeUnit.floating_measures)

    assert len(loader.tracks) == 1
    assert [tempo.inizio for tempo in loader.tracks[0].tempos] == [0.0, 3.5, 7.0]
    assert [tempo.battito for tempo in loader.tracks[0].tempos] == [4, 2, 1]
    # The raw parse keeps both halves of Metro as the source spells them.
    first_tempo = loader.tracks[0].tempos[0]
    assert [tempo.metro for tempo in loader.tracks[0].tempos] == ["4/4"] * 3
    assert (first_tempo.numerator, first_tempo.denominator) == (4, 4)
    assert [measure.id for measure in measures] == ["1", "2", "3", "4"]
    assert len(measure_map) == 4
    assert timeline.flow_control.to_dict() == []
    assert [measure.number for measure in measures] == [0, 1, 2, 3]
    assert isinstance(measures[0], MeasureConstituent)
    assert measures[0].offset_within_measure == Fraction(3)
    assert isinstance(measures[1], IrregularMeasure)
    assert [measure.actual_length for measure in measures] == [
        # Beat 4 is the sole represented quarter of nominal bar 0.
        Fraction(1),
        # 1 -> 3.5 at 60 BPM is 5/2 q; 3.5 -> 5 at 120 BPM is 3 q.
        Fraction(5, 2) + Fraction(3),
        Fraction(4),
        # 7 -> 8 at 120 BPM is 1 s * 120/60 = 2 q.
        Fraction(2),
    ]
    assert [measure.nominal_length for measure in measures] == [Fraction(4)] * 4
    assert floating_measures is not None
    assert floating_measures.x_values.tolist() == [0.0, 1.0, 3.5, 5.0, 7.0, 8.0]
    assert floating_measures.y_values.tolist() == [0.75, 1.0, 1.25, 2.0, 3.0, 4.0]
    assert floating_measures(3.0) == 1.2
    assert floating_measures(7.5) == 3.5
    assert timeline.meta == {
        "TrackID": "1",
        "AverageBpm": 90.0,
        "Location": "file:///Grid Study.wav",
        "SampleRate": 48000,
        "POSITION_MARK": [{"Name": "cue", "Type": "0", "Start": "1.25", "Num": "0"}],
    }
    payload = timeline.to_dict(minimal=False)
    assert payload["measure_maps"] == []
    # Maps are written in ID order (the canonical serialization).
    samples_map = timeline.get_conversion_map(TimeUnit.samples)
    assert samples_map is not None
    written = payload["timelines"][0]["conversion_maps"]
    assert [(cmap["id"], cmap["type"]) for cmap in written] == sorted(
        [(f"#{floating_measures.id}", "TableMap"), (f"#{samples_map.id}", "LinearMap")]
    )
    restored = Timeline.from_dict(json.loads(json.dumps(payload)))
    assert restored.to_dict(minimal=False) == payload


def test_structures_pair_with_the_tracks_and_build_anew(tmp_path: Path) -> None:
    """Every call builds from the parsed tracks; singular and plural agree.

    The measure map and the timeline's fm anchors come from the metric map's
    rendering, so the map's length and the fm reading of every downbeat
    (1.0, 5.0 and 7.0 s here, section (h)) must agree.
    """
    path = _write_collection(
        tmp_path,
        _track_xml("1", "Grid Study", tempos=_PICKUP_TEMPOS),
    )
    loader = RekordboxLoader.from_file(path)

    measure_map = loader.create_measure_map()

    assert loader.create_measure_maps() == [measure_map]
    assert loader.create_measure_map() == measure_map
    assert loader.create_measure_map() is not measure_map
    assert [measure.number for measure in measure_map.measures] == [0, 1, 2, 3]
    assert _fm_at_downbeats(
        loader.create_timeline(), {1: Fraction(1), 2: Fraction(5), 3: Fraction(7)}
    ) == {1: 1.0, 2: 2.0, 3: 3.0}
    assert (
        RekordboxLoader.from_file(path, seed=1).create_metric_map().to_dict()
        == RekordboxLoader.from_file(path, seed=1).create_metric_maps()[0].to_dict()
    )


def test_displaced_anchor_beats_are_not_counted_twice(tmp_path: Path) -> None:
    """A beat within half a beat of the next grid is that grid's anchor.

    At 120 BPM a beat is 0.5 s and half a beat 0.25 s. Grid 1's would-be
    beat at 10.5 sits 0.01 s before grid 2's anchor and is dropped; grid
    2's last beat at 20.01 sits 0.30 s before grid 3's anchor and is kept.
    """
    path = _write_collection(
        tmp_path,
        _track_xml("1", "Phantom Study", total_time="30", tempos=_PHANTOM_TEMPOS),
    )

    loader = RekordboxLoader.from_file(path)
    timeline = loader.create_timeline()
    measures = loader.create_measure_map().measures
    floating_measures = timeline.get_conversion_map(TimeUnit.floating_measures)

    assert len(measures) == 15
    assert [measure.number for measure in measures] == list(range(1, 16))
    # One irregular bar per grid boundary, plus the trailing bar.
    assert [
        index
        for index, measure in enumerate(measures, start=1)
        if isinstance(measure, IrregularMeasure)
    ] == [5, 10, 15]
    # [8.5, 10.51) is 2.01 s at 2 quarters per second.
    assert measures[4].actual_length == Fraction(201, 50)
    # [18.51, 20.31) is 1.8 s; [28.31, 30) is 1.69 s.
    assert measures[9].actual_length == Fraction(18, 5)
    assert measures[14].actual_length == Fraction(169, 50)
    assert measures[0].actual_length == Fraction(4)

    assert floating_measures is not None
    assert floating_measures.x_values.tolist() == [
        0.0,
        0.5,
        2.5,
        4.5,
        6.5,
        8.5,
        10.51,
        12.51,
        14.51,
        16.51,
        18.51,
        20.31,
        22.31,
        24.31,
        26.31,
        28.31,
        30.0,
    ]
    assert floating_measures.y_values.tolist() == [0.75] + [
        float(ordinal) for ordinal in range(1, 17)
    ]
    downbeats = {
        measure: (
            Fraction("0.5") + 2 * (measure - 1)
            if measure <= 5
            else (
                Fraction("10.51") + 2 * (measure - 6)
                if measure <= 10
                else Fraction("20.31") + 2 * (measure - 11)
            )
        )
        for measure in range(1, 16)
    }
    assert _fm_at_downbeats(timeline, downbeats) == {
        measure: float(measure) for measure in range(1, 16)
    }


def test_a_grid_reanchoring_mid_measure_continues_the_measure_count(
    tmp_path: Path,
) -> None:
    """A Battito 3 anchor joins the measure the previous grid opened.

    Grid 1 runs at 60 BPM (beat 1 s, half a beat 0.5 s), so its beat at
    6.0 is the displaced anchor of grid 2 at 6.01 and is dropped. Grid 2
    anchors on beat 3, so its first downbeat arrives two 0.5 s beats
    later at 7.01.
    """
    path = _write_collection(
        tmp_path,
        _track_xml("1", "Reanchor Study", total_time="12", tempos=_REANCHOR_TEMPOS),
    )

    loader = RekordboxLoader.from_file(path)
    timeline = loader.create_timeline()
    measures = loader.create_measure_map().measures
    floating_measures = timeline.get_conversion_map(TimeUnit.floating_measures)

    assert [measure.id for measure in measures] == ["1", "2", "3", "4", "5"]
    # [4, 7.01) crosses the tempo change: 2.01 s at 1 q/s plus 1.0 s at 2 q/s.
    assert measures[1].actual_length == Fraction(401, 100)
    assert isinstance(measures[1], IrregularMeasure)
    # [11.01, 12) is 0.99 s at 2 quarters per second.
    assert measures[4].actual_length == Fraction(99, 50)
    assert [measures[index].actual_length for index in (0, 2, 3)] == [Fraction(4)] * 3

    assert floating_measures is not None
    assert floating_measures.x_values.tolist() == [
        0.0,
        4.0,
        6.01,
        7.01,
        9.01,
        11.01,
        12.0,
    ]
    # The Battito 3 anchor reads bar 2 plus two of its four beats.
    assert floating_measures.y_values.tolist() == [1.0, 2.0, 2.5, 3.0, 4.0, 5.0, 6.0]
    downbeats = {1: Fraction(0), 2: Fraction(4)} | {
        measure: Fraction("7.01") + 2 * (measure - 3) for measure in (3, 4, 5)
    }
    assert _fm_at_downbeats(timeline, downbeats) == {
        measure: float(measure) for measure in range(1, 6)
    }


def test_a_first_bar_a_hair_short_is_no_anacrusis(tmp_path: Path) -> None:
    """Grid 2 re-anchors 0.01 s early, leaving bar 1 0.01 quarters short.

    At 60 BPM a quarter is a second. A bar from one downbeat to the next
    states the offset 0, so the floating measures never read the short
    first bar as an upbeat in a bar 0.
    """
    tempos = """
      <TEMPO Inizio="0" Bpm="60" Metro="4/4" Battito="1" />
      <TEMPO Inizio="3.99" Bpm="60" Metro="4/4" Battito="1" />
    """
    path = _write_collection(
        tmp_path,
        _track_xml("1", "Short Study", total_time="11.99", tempos=tempos),
    )

    loader = RekordboxLoader.from_file(path)
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        timeline = loader.create_timeline()
        measure_map = loader.create_measure_map()
        lattice = QuartersToFloatingMeasures.from_measure_map(measure_map)

    assert [measure.actual_length for measure in measure_map] == [
        Fraction(399, 100),
        Fraction(4),
        Fraction(4),
    ]
    assert [measure_map.stated_offset(m.id) for m in measure_map] == [0, 0, 0]
    assert measure_map.with_anacrusis_offsets() is measure_map
    floating_measures = timeline.get_conversion_map(TimeUnit.floating_measures)
    assert floating_measures is not None
    assert floating_measures.x_values.tolist() == [0.0, 3.99, 7.99, 11.99]
    assert floating_measures.y_values.tolist() == [1.0, 2.0, 3.0, 4.0]
    assert lattice.x_values.tolist() == [0.0, 3.99, 7.99, 11.99]
    assert lattice.y_values.tolist() == [1.0, 2.0, 3.0, 4.0]
    assert lattice.doubts == ()


def test_a_broken_count_and_a_restated_label_keep_one_measure(tmp_path: Path) -> None:
    """Grid 2 says Battito 3 where the count reaches 16|1: measure 15 holds six beats.

    1 → 30 at 120 BPM ends measure 14 at 28; measure 15 runs to grid 2's
    first downbeat at 30 + 2 × 60/128 = 30.9375: 2 s at 2 q/s plus 0.9375 s
    at 128/60 q/s, six quarters.
    """
    path = _write_collection(
        tmp_path,
        _track_xml("1", "Restated Study", total_time="32", tempos=_RESTATED_TEMPOS),
    )
    measures = RekordboxLoader.from_file(path).create_measure_map().measures

    assert [measure.number for measure in measures] == list(range(1, 17))
    assert measures[14].actual_length == Fraction(6)
    # [30.9375, 32) is 1.0625 s at 128/60 q/s.
    assert measures[15].actual_length == Fraction(34, 15)


def test_rows_of_another_meter(tmp_path: Path) -> None:
    """6/8 counts six eighth beats, three quarters a bar; a 3/4 row changes the bar."""
    six_eight = _write_collection(
        tmp_path,
        _track_xml(
            "1",
            "Six Eight",
            total_time="4",
            tempos='<TEMPO Inizio="0" Bpm="120" Metro="6/8" Battito="1" />',
        ),
    )
    measures = RekordboxLoader.from_file(six_eight).create_measure_map().measures
    assert [
        (measure.time_signature, measure.nominal_length, measure.actual_length)
        for measure in measures
    ] == [("6/8", Fraction(3), Fraction(3)), ("6/8", Fraction(3), Fraction(1))]
    assert isinstance(measures[0], RegularMeasure)

    (tmp_path / "change").mkdir()
    change = _write_collection(
        tmp_path / "change",
        _track_xml("1", "Meter Change", total_time="4", tempos=_METER_CHANGE_TEMPOS),
    )
    measures = RekordboxLoader.from_file(change).create_measure_map().measures
    assert [
        (
            measure.number,
            measure.time_signature,
            measure.nominal_length,
            measure.actual_length,
        )
        for measure in measures
    ] == [
        (1, "4/4", Fraction(4), Fraction(4)),
        (2, "3/4", Fraction(3), Fraction(3)),
        (3, "3/4", Fraction(3), Fraction(1)),
    ]


def test_a_row_that_sounds_no_beat_anchors_its_bar(tmp_path: Path) -> None:
    """Grid 2 lies 0.1 s before grid 3; the beat at 4.0 holds until 5.3."""
    path = _write_collection(
        tmp_path,
        _track_xml("1", "Silent Study", total_time="10", tempos=_SILENT_TEMPOS),
    )
    loader = RekordboxLoader.from_file(path)
    measures = loader.create_measure_map().measures
    floating_measures = loader.create_timeline().get_conversion_map(
        TimeUnit.floating_measures
    )

    # [4, 8.3): 1.2 q at 60 BPM, 0.2 q at 120, 3 q at 60. [8.3, 10): 1.7 q.
    assert [(measure.number, measure.actual_length) for measure in measures] == [
        (1, Fraction(4)),
        (2, Fraction(22, 5)),
        (3, Fraction(17, 10)),
    ]
    assert floating_measures is not None
    assert floating_measures.x_values.tolist() == [0.0, 4.0, 5.2, 5.3, 8.3, 10.0]
    assert floating_measures.y_values.tolist() == [1.0, 2.0, 2.0, 2.25, 3.0, 4.0]


def test_grids_that_sound_no_beat_state_no_measures(tmp_path: Path) -> None:
    """A row opening at the track's end sounds nothing before it."""
    path = _write_collection(
        tmp_path,
        _track_xml(
            "1",
            "Empty Study",
            total_time="0.5",
            tempos='<TEMPO Inizio="0.5" Bpm="120" Metro="4/4" Battito="1" />',
        ),
    )

    loader = RekordboxLoader.from_file(path)

    with pytest.raises(ValueError, match="grids state no measures"):
        loader.create_timeline()
    with pytest.raises(ValueError, match="grids state no measures"):
        loader.create_measure_map()
    # The metric map itself is a true statement of the source.
    oscillator = loader.create_metric_map().readings[0].oscillators[0]
    assert oscillator.from_ == Coordinate(0.5, TimeUnit.seconds)


def test_a_first_row_that_sounds_no_beat_leaves_a_pickup(tmp_path: Path) -> None:
    """The first row opens 0.1 s before the second; the grid starts at 0.1 on 0|3."""
    path = _write_collection(
        tmp_path,
        _track_xml(
            "1",
            "Late Study",
            total_time="0.3",
            tempos="""
              <TEMPO Inizio="0" Bpm="120" Metro="4/4" Battito="1" />
              <TEMPO Inizio="0.1" Bpm="120" Metro="4/4" Battito="3" />
            """,
        ),
    )
    measures = RekordboxLoader.from_file(path).create_measure_map().measures

    assert len(measures) == 1
    assert isinstance(measures[0], MeasureConstituent)
    assert (
        measures[0].number,
        measures[0].offset_within_measure,
        measures[0].actual_length,
    ) == (0, Fraction(2), Fraction(2, 5))


@pytest.mark.parametrize(
    ("attributes", "message"),
    [
        ('Bpm="120" Metro="common" Battito="1"', "Metro 'common', which is no meter"),
        ('Bpm="120" Metro="0/4" Battito="1"', "Metro '0/4', which is no meter"),
        ('Bpm="0" Metro="4/4" Battito="1"', "non-positive BPM"),
        ('Bpm="120" Metro="4/4" Battito="5"', "Battito 5 outside meter 4/4"),
    ],
)
def test_rows_a_grid_cannot_hold_are_refused(
    tmp_path: Path, attributes: str, message: str
) -> None:
    path = _write_collection(
        tmp_path,
        _track_xml("1", "Refused", tempos=f'<TEMPO Inizio="0" {attributes} />'),
    )
    with pytest.raises(ValueError, match=rf"track 'Refused' has {message}"):
        RekordboxLoader.from_file(path)


def test_timeline_id_is_minted_and_names_are_kept(tmp_path: Path) -> None:
    location = "file://localhost/~/music/02.%20Tonight%20(Remix).mp3"
    path = _write_collection(
        tmp_path,
        _track_xml("1", "Habstrakt - Tonight FREE DL", location=location),
    )
    timeline = RekordboxLoader.from_file(path, seed=7).create_timeline()

    # The timeline with its metric map first, then the anchoring maps, then
    # its conversion maps.
    ids = minted(
        7,
        *("cpt", "metric_map", "reading", "oscillator", "tempo_map"),
        *("measure_map", "cmap", "measure_map", "cmap", "cmap"),
    )
    assert [timeline.id, *timeline._conversion_maps] == [ids[0], *ids[8:]]
    assert timeline.metric_map is not None
    assert timeline.metric_map.id == ids[1]
    assert timeline.name == "Habstrakt - Tonight FREE DL"
    assert timeline.meta["Location"] == location
    assert timeline.meta["TrackID"] == "1"


def test_timeline_id_is_minted_without_location(tmp_path: Path) -> None:
    path = _write_collection(tmp_path, _track_xml("1", "Display Only", location=None))
    timeline = RekordboxLoader.from_file(path, seed=7).create_timeline()

    assert timeline.id == minted(7, "cpt")[0]
    assert timeline.name == "Display Only"
    assert timeline.meta["Location"] is None


def test_sample_rate_affords_exact_seconds_to_samples_conversion(
    tmp_path: Path,
) -> None:
    path = _write_collection(tmp_path, _track_xml("1", "Sampled"))
    timeline = RekordboxLoader.from_file(path).create_timeline()
    samples_map = timeline.get_conversion_map(TimeUnit.samples)

    assert samples_map is not None
    assert samples_map.sample_rate == 48000
    converted = timeline.get_timestamp_at(Coordinate(1.5, TimeUnit.seconds)).get_unit(
        TimeUnit.samples
    )
    assert isinstance(converted, Coordinate)
    assert converted.timeline_id == timeline.id
    assert converted.unit is TimeUnit.samples
    assert converted.number_type is NumberType.int
    assert isinstance(converted.value, int)
    assert converted.value == 72000


def test_absent_sample_rate_attaches_no_samples_axis(tmp_path: Path) -> None:
    path = _write_collection(tmp_path, _track_xml("1", "Unsampled", sample_rate=None))
    timeline = RekordboxLoader.from_file(path).create_timeline()

    assert timeline.meta["SampleRate"] is None
    assert timeline.get_conversion_map(TimeUnit.samples) is None


def test_collection_scope_and_bundle(tmp_path: Path) -> None:
    path = _write_collection(
        tmp_path,
        _track_xml("1", "Mix") + _track_xml("2", "Source"),
    )
    loader = RekordboxLoader.from_file(path)

    assert [track.name for track in loader.tracks] == ["Mix", "Source"]
    for method in ("create_timeline", "create_metric_map", "create_measure_map"):
        with pytest.raises(
            ValueError,
            match=rf"^{method}\(\) requires exactly one Rekordbox collection track; "
            r"available names: 'Mix', 'Source'$",
        ):
            getattr(loader, method)()
    assert len(loader.create_metric_maps()) == 2
    assert len(loader.create_measure_maps()) == 2

    bundle = loader.create_bundle()

    assert bundle.n_timelines == 2
    # One timeline per collection track, in XML order.
    assert [timeline.name for timeline in bundle.timelines.values()] == [
        "Mix",
        "Source",
    ]
    assert shapes(bundle.timelines) == ["cpt", "cpt"]


def test_nothing_loaded_creates_nothing() -> None:
    loader = RekordboxLoader()

    for method in ("create_timelines", "create_metric_maps", "create_measure_maps"):
        with pytest.raises(RuntimeError, match=r"^No Rekordbox collection loaded"):
            getattr(loader, method)()


def test_interval_positional_construction_and_coordinate_passthrough() -> None:
    positional = Interval(64.0, 65.0, "fm")
    start = Coordinate(64.0, TimeUnit.floating_measures)
    end = Coordinate(65.0, TimeUnit.floating_measures)

    assert positional == Interval(start, end)
    assert positional == Interval(start=start, end=end)
    assert positional.unit is TimeUnit.floating_measures

    with pytest.raises(ValueError, match="does not match requested unit"):
        Interval(start, end, TimeUnit.seconds)

    positional_fraction = Interval(Fraction(1, 3), Fraction(2, 3), "fm")
    assert positional_fraction.number_type is NumberType.float
    assert positional_fraction.start.value == float(Fraction(1, 3))
    assert positional_fraction.end.value == float(Fraction(2, 3))

    exact_start = Coordinate(Fraction(1, 3), TimeUnit.floating_measures)
    exact_end = Coordinate(Fraction(2, 3), TimeUnit.floating_measures)
    assert Interval(start=exact_start, end=exact_end).number_type is NumberType.fraction

    with pytest.raises(ValueError, match="cannot be stored in an integer-valued field"):
        Interval(Fraction(1, 3), Fraction(2, 3), TimeUnit.ticks)


def test_real_specimen_collection_and_mix_grids_are_exact(
    rekordbox_specimen: Path,
) -> None:
    loader = RekordboxLoader.from_file(rekordbox_specimen)
    mix = next(track for track in loader.tracks if track.track_id == "147337955")
    expected_spans = [
        Fraction("212.639"),
        Fraction("459.757"),
        Fraction("324.001"),
        Fraction("432.007"),
        Fraction("669.011"),
        Fraction("96.023"),
        Fraction("60.014"),
        Fraction("432.011"),
        Fraction("726.008"),
        Fraction("67.508"),
        Fraction("670.494"),
        Fraction("151.496"),
        Fraction("134.679"),
        Fraction("841.019"),
    ]
    spans = [
        (
            mix.tempos[index + 1].inizio
            if index + 1 < len(mix.tempos)
            else mix.total_time
        )
        - tempo.inizio
        for index, tempo in enumerate(mix.tempos)
    ]

    assert len(loader.tracks) == 38
    assert sum(len(track.tempos) for track in loader.tracks) == 147
    assert mix.name == "001-samuel_moriero-impact_halloween_xxl_2025_full_set"
    assert mix.total_time == Fraction(5277)
    assert len(mix.tempos) == 14
    assert spans == expected_spans
    assert (mix.tempos[0].inizio, mix.tempos[0].bpm, mix.tempos[0].battito) == (
        Fraction("0.333"),
        Fraction(160),
        4,
    )
    assert mix.tempos[1].battito == 3
    assert mix.tempos[5].bpm == Fraction("159.96")
    assert mix.tempos[6].bpm == Fraction("159.96")
    assert mix.tempos[12].bpm == Fraction("160.38")

    bundle = loader.create_bundle()
    assert bundle.n_timelines == 38
    mix_timeline = _timeline_of(bundle, mix.track_id)
    # The structures pair with the tracks and the timelines by XML order.
    mix_index = loader.tracks.index(mix)
    assert list(bundle.timelines)[mix_index] == mix_timeline.id
    metric_maps = loader.create_metric_maps()
    measure_maps = loader.create_measure_maps()
    assert len(metric_maps) == len(measure_maps) == 38
    measure_map = measure_maps[mix_index]
    floating_measures = mix_timeline.get_conversion_map(TimeUnit.floating_measures)

    pickup = measure_map[0]
    assert pickup.id == "1"
    assert pickup.number == 0
    assert isinstance(pickup, MeasureConstituent)
    assert pickup.offset_within_measure == Fraction(3)
    assert pickup.actual_length == Fraction(1)
    assert pickup.nominal_length == Fraction(4)

    # Battito 4 occupies 3/4 of nominal bar 0; one 160-BPM beat later is bar 1.
    assert floating_measures(Fraction("0.333")) == 0.75
    assert floating_measures(Fraction("0.708")) == 1.0
    # The second grid opens on Battito 3 in bar 142: 142 + (3 - 1)/4.
    assert floating_measures(Fraction("212.972")) == 142.5

    # 3518 downbeats plus the Battito 4 pickup as nominal bar 0. Under
    # exact-equality precedence seven beats 1-11 ms before a grid boundary
    # were counted as downbeats too, and every later bar number rose by one.
    assert len(measure_map.measures) == 3519

    # The bar running into the 672.729 boundary: 671.222 -> 672.729 is
    # 1507/1000 s, and 1507/1000 * 160/60 = 1507/375 quarters. The 7 ms
    # sliver that used to follow it was the displaced anchor beat.
    boundary_bar = measure_map[448]
    assert boundary_bar.id == "449"
    assert isinstance(boundary_bar, IrregularMeasure)
    assert boundary_bar.actual_length == Fraction(1507, 375)
    assert measure_map[449].actual_length == Fraction(4)
    assert all(
        measure.actual_length is not None and measure.actual_length.denominator < 10**7
        for measure in measure_map.measures
    )

    # The second grid opens on Battito 1 in bar 449.
    assert floating_measures(Fraction("672.729")) == 449.0

    canonical = QuartersToFloatingMeasures.from_measure_map(measure_map)
    total_quarters = sum(
        (measure.actual_length for measure in measure_map.measures), Fraction(0)
    )
    assert total_quarters == Fraction(42215582827, 3000000)
    assert canonical(total_quarters) == 3519.0
    assert floating_measures(Fraction(5277)) == canonical(total_quarters)

    # 2867 downbeats fall in grids 1-12, so bar 2887 is the 20th downbeat
    # of grid 13: 2150651/500 + 19 * (4 * 60 / 160.38) seconds. The source
    # program displays this bar at 72:09.7.
    assert mix_timeline.get_timestamp(Coordinate(2887, "fm")).get_coordinate_for(
        mix_timeline.id, format="float"
    ) == float(Fraction(5786690123, 1336500))

    # One oscillator; the 14 rows and the 13 beats held until a later anchor.
    mix_map = metric_maps[mix_index]
    (oscillator,) = mix_map.readings[0].oscillators
    assert len(mix_map.tempo_maps[0].entries) == 27
    reading = mix_map.resolve()
    assert reading.get_coordinate_for(
        MetricAddress.of({"measure": 2887}, oscillator.id)
    ).value == float(Fraction(5786690123, 1336500))
    beats = reading.get_addressed_ticks(
        "beat", end=Coordinate(5277.0, TimeUnit.seconds)
    )
    # 5277 s at a nominal 1.5 s bar is 3518 bars, so 3518 * 4 = 14072 beats.
    assert len(beats) == 14072
    # Grid 14 opens at 4435.981 and its 2243rd beat, 840.75 s later, is the
    # last one below TotalTime.
    last_time, last_address = beats[-1]
    assert last_time.value == 5276.731
    assert last_address.to_dict() == {oscillator.id: {"measure": 3518, "beat": 3}}

    # Brace For Impact, the file "40. Brace For Impact.mp3".
    brace = _timeline_of(bundle, "266705391")
    brace_map = metric_maps[list(bundle.timelines).index(brace.id)]
    brace_fm = brace.get_conversion_map(TimeUnit.floating_measures)
    # Battito 2 needs three 0.4 s beats: 0.145 + 3 * (60/150) = 1.345.
    first_downbeat = Fraction("0.145") + 3 * Fraction(60, 150)
    assert first_downbeat == Fraction("1.345")
    brace_oscillator = brace_map.readings[0].oscillators[0]
    assert brace_map.resolve().get_coordinate_for(
        MetricAddress.of({"measure": 1}, brace_oscillator.id)
    ) == Coordinate(1.345, TimeUnit.seconds)
    assert brace_fm(first_downbeat) == 1.0


def test_real_specimen_timeline_ids_are_minted(rekordbox_specimen: Path) -> None:
    loader = RekordboxLoader.from_file(rekordbox_specimen)
    bundle = loader.create_bundle()
    timelines = list(bundle.timelines.values())

    assert shapes(bundle.timelines) == ["cpt"] * 38
    assert [timeline.meta["TrackID"] for timeline in timelines] == [
        track.track_id for track in loader.tracks
    ]
    # Neither the file names nor the display names are IDs.
    stems = {"01. See Me Coming", "40. Brace For Impact"}
    assert stems <= {
        unquote(timeline.meta["Location"]).rsplit("/", 1)[1].rsplit(".", 1)[0]
        for timeline in timelines
    }
    assert set(bundle.timelines).isdisjoint(
        stems | {timeline.name for timeline in timelines}
    )


def test_real_specimen_loads_without_notation_warnings(
    rekordbox_specimen: Path,
) -> None:
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        loader = RekordboxLoader.from_file(rekordbox_specimen)
        loader.create_bundle()
        loader.create_measure_maps()
        loader.create_metric_maps()

    assert [warning for warning in caught if warning.category is UserWarning] == []
