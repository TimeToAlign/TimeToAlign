"""Exact validation for Rekordbox collection loading."""

import json
import warnings
from fractions import Fraction
from pathlib import Path
from urllib.parse import unquote

import pytest

from tests.loader.minting import minted, shapes
from timetoalign import Coordinate, GridBeat, Interval, NumberType, TimeUnit
from timetoalign.alignment import AlignmentBundle
from timetoalign.core import BeatPolicy
from timetoalign.core.events import IrregularMeasure, MeasureConstituent
from timetoalign.loader import RekordboxLoader
from timetoalign.maps import QuartersToFloatingMeasures
from timetoalign.timelines import BeatGrid, BeatGridSegment, MeasureMap, Timeline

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


def _fm_at_downbeats(timeline: Timeline, grid: BeatGrid) -> dict[int, float]:
    """Read each downbeat the grid states through the timeline's fm axis."""
    floating_measures = timeline.get_conversion_map(TimeUnit.floating_measures)
    assert floating_measures is not None
    return {
        beat.measure: floating_measures(grid.seconds_at(beat.measure).value)
        for beat in grid.iter_beats()
        if beat.is_downbeat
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


def test_beatgrid_states_the_tempo_facts_and_generates_the_measures(
    tmp_path: Path,
) -> None:
    """The loader's grid equals one built by hand from the TEMPO attributes.

    The measure map and the timeline's fm anchors come from that grid, so
    its measure count, the map's length and the fm reading of every
    downbeat must agree.
    """
    path = _write_collection(
        tmp_path,
        _track_xml("1", "Grid Study", tempos=_PICKUP_TEMPOS),
    )
    loader = RekordboxLoader.from_file(path)
    four_four = BeatPolicy.from_time_signature("4/4").as_divisions()
    expected = BeatGrid(
        [
            BeatGridSegment(
                start=Fraction(0), bpm=Fraction(60), policy=four_four, battito=4
            ),
            BeatGridSegment(
                start=Fraction(7, 2), bpm=Fraction(120), policy=four_four, battito=2
            ),
            BeatGridSegment(
                start=Fraction(7), bpm=Fraction(120), policy=four_four, battito=1
            ),
        ],
        extent=Fraction(8),
    )

    grid = loader.create_beatgrid()
    measure_map = loader.create_measure_map()

    assert grid == expected
    assert [segment.end for segment in grid.segments] == [
        Fraction(7, 2),
        Fraction(7),
        Fraction(8),
    ]
    assert loader.create_beatgrids() == [grid]
    assert loader.create_beatgrid() == grid
    assert loader.create_beatgrid() is not grid
    assert loader.create_measure_maps() == [measure_map]
    assert grid.n_measures == len(measure_map) == 4
    assert _fm_at_downbeats(loader.create_timeline(), grid) == {
        1: 1.0,
        2: 2.0,
        3: 3.0,
    }


def test_displaced_anchor_beats_are_not_counted_twice(tmp_path: Path) -> None:
    """A beat within half a beat of the next grid is that grid's anchor.

    At 120 BPM a beat is 0.5 s and half a beat 0.25 s. Grid 1's would-be
    beat at 10.5 sits 0.01 s before grid 2's anchor and is dropped; grid
    2's last beat at 20.01 sits 0.30 s before grid 3's anchor and is kept.
    """
    tempos = """
      <TEMPO Inizio="0.5" Bpm="120" Metro="4/4" Battito="1" />
      <TEMPO Inizio="10.51" Bpm="120" Metro="4/4" Battito="1" />
      <TEMPO Inizio="20.31" Bpm="120" Metro="4/4" Battito="1" />
    """
    path = _write_collection(
        tmp_path,
        _track_xml("1", "Phantom Study", total_time="30", tempos=tempos),
    )

    loader = RekordboxLoader.from_file(path)
    timeline = loader.create_timeline()
    measures = loader.create_measure_map().measures
    floating_measures = timeline.get_conversion_map(TimeUnit.floating_measures)
    grid = loader.create_beatgrid()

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

    assert grid.n_segments == 3
    assert grid.n_measures == 15
    assert len(grid.get_beat_table()) == 60
    assert grid.seconds_at(6).value == 10.51
    assert grid.position_at(10.505) == GridBeat(
        seconds=Fraction(10), segment=0, measure=5, segment_measure=5, beat=4
    )
    assert _fm_at_downbeats(timeline, grid) == {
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
    tempos = """
      <TEMPO Inizio="0" Bpm="60" Metro="4/4" Battito="1" />
      <TEMPO Inizio="6.01" Bpm="120" Metro="4/4" Battito="3" />
    """
    path = _write_collection(
        tmp_path,
        _track_xml("1", "Reanchor Study", total_time="12", tempos=tempos),
    )

    loader = RekordboxLoader.from_file(path)
    timeline = loader.create_timeline()
    measures = loader.create_measure_map().measures
    floating_measures = timeline.get_conversion_map(TimeUnit.floating_measures)
    grid = loader.create_beatgrid()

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

    assert grid.seconds_at(3).value == 7.01
    assert grid.position_at(6.5) == GridBeat(
        seconds=Fraction("6.01"), segment=1, measure=2, segment_measure=0, beat=3
    )
    assert grid.position_at(6.6).beat == 4
    assert _fm_at_downbeats(timeline, grid) == {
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


def test_grids_that_state_no_downbeat_are_refused(tmp_path: Path) -> None:
    """A track whose grids never reach a downbeat states no measures.

    Grid 1 spans 0.1 s, less than half of its own 0.5 s beat, so every
    beat it would generate is grid 2's displaced anchor. Grid 2 opens on
    Battito 3 and its single beat before 0.3 s is not a downbeat either,
    and Battito 1 on grid 1 means there is no pickup bar to fall back on.
    """
    tempos = """
      <TEMPO Inizio="0" Bpm="120" Metro="4/4" Battito="1" />
      <TEMPO Inizio="0.1" Bpm="120" Metro="4/4" Battito="3" />
    """
    path = _write_collection(
        tmp_path,
        _track_xml("1", "Empty Study", total_time="0.3", tempos=tempos),
    )

    loader = RekordboxLoader.from_file(path)

    with pytest.raises(ValueError, match="grids state no measures"):
        loader.create_timeline()
    with pytest.raises(ValueError, match="grids state no measures"):
        loader.create_measure_map()
    # The grid itself is a true statement of the source.
    grid = loader.create_beatgrid()
    assert grid.n_segments == 2
    assert grid.extent == Fraction(3, 10)


def test_timeline_id_is_minted_and_names_are_kept(tmp_path: Path) -> None:
    location = "file://localhost/~/music/02.%20Tonight%20(Remix).mp3"
    path = _write_collection(
        tmp_path,
        _track_xml("1", "Habstrakt - Tonight FREE DL", location=location),
    )
    timeline = RekordboxLoader.from_file(path, seed=7).create_timeline()

    # The anchoring maps first, then the timeline, then its conversion maps.
    ids = minted(7, "measure_map", "cmap", "measure_map", "cpt", "cmap", "cmap")
    assert [timeline.id, *timeline._conversion_maps] == ids[3:]
    assert timeline.name == "Habstrakt - Tonight FREE DL"
    assert timeline.meta["Location"] == location
    assert timeline.meta["TrackID"] == "1"


def test_timeline_id_is_minted_without_location(tmp_path: Path) -> None:
    path = _write_collection(tmp_path, _track_xml("1", "Display Only", location=None))
    timeline = RekordboxLoader.from_file(path, seed=7).create_timeline()

    assert timeline.id == minted(7, "measure_map", "cmap", "measure_map", "cpt")[3]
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
    for method in ("create_timeline", "create_beatgrid", "create_measure_map"):
        with pytest.raises(
            ValueError,
            match=rf"^{method}\(\) requires exactly one Rekordbox collection track; "
            r"available names: 'Mix', 'Source'$",
        ):
            getattr(loader, method)()
    assert len(loader.create_beatgrids()) == 2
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

    for method in ("create_timelines", "create_beatgrids", "create_measure_maps"):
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
    grids = loader.create_beatgrids()
    measure_maps = loader.create_measure_maps()
    assert len(grids) == len(measure_maps) == 38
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

    grid = grids[mix_index]
    assert grid.n_segments == 14
    assert grid.n_measures == 3519
    assert grid.seconds_at(2887).value == 4329.734472876918
    beats = grid.get_beat_table()
    # 5277 s at a nominal 1.5 s bar is 3518 bars, so 3518 * 4 = 14072 beats.
    assert len(beats) == 14072
    # Grid 14 opens at 4435.981 and its 2243rd beat, 840.75 s later, is the
    # last one below TotalTime.
    assert beats["seconds"].iloc[-1] == 5276.731
    assert beats["segment"].iloc[-1] == 13
    assert beats["segment_seconds"].iloc[-1] == 840.75
    assert beats["measure"].iloc[-1] == 3518
    assert beats["beat"].iloc[-1] == 3
    assert _fm_at_downbeats(mix_timeline, grid) == {
        measure: float(measure) for measure in range(1, 3519)
    }

    # Brace For Impact, the file "40. Brace For Impact.mp3".
    brace = _timeline_of(bundle, "266705391")
    brace_grid = grids[list(bundle.timelines).index(brace.id)]
    brace_fm = brace.get_conversion_map(TimeUnit.floating_measures)
    # Battito 2 needs three 0.4 s beats: 0.145 + 3 * (60/150) = 1.345.
    first_downbeat = Fraction("0.145") + 3 * Fraction(60, 150)
    assert first_downbeat == Fraction("1.345")
    assert brace_grid.segments[0].first_downbeat == first_downbeat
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
        loader.create_beatgrids()

    assert [warning for warning in caught if warning.category is UserWarning] == []
