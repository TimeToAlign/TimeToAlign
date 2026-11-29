"""Exact validation of the metric maps the Rekordbox loader states.

The validation logic is this folder's README, sections (h) and (i): the form
of a track's map, the rule for every later ``TEMPO`` row on every row of both
exports, the reproduction of the source grids, the agreement with the
measure map and the fm anchors, the track's timeline holding its map (in a
manifest too), and the round trip.
"""

from __future__ import annotations

import csv
import json
import xml.etree.ElementTree as ET
from fractions import Fraction
from pathlib import Path
from typing import Any

import pytest
import timetoshare

from tests.loader.minting import minted
from timetoalign.alignment import AlignmentBundle
from timetoalign.core import Coordinate, NumberType, TimeUnit
from timetoalign.loader import RekordboxLoader
from timetoalign.loader.physical.rekordbox import RekordboxTrack
from timetoalign.testdata import ensure_data
from timetoalign.timelines.metric import MetricAddress, MetricMap

METRIC = ensure_data("metric")
AUDIO = ensure_data("audio")
SEE_ME_COMING = METRIC / "techno_corpus" / "01. See Me Coming.beats.csv"
HARD_TECHNO = AUDIO / "hard_techno" / "rekordbox_data.xml"

FOUR_FOUR = {
    "layers": [{"pulse": [1, 4], "role": "beat"}, {"grouping": 4, "role": "measure"}]
}


def _collection(tmp_path: Path, tempos: str, total_time: str) -> Path:
    path = tmp_path / "rekordbox.xml"
    path.write_text(
        f"""<?xml version="1.0" encoding="UTF-8"?>
        <DJ_PLAYLISTS><COLLECTION Entries="1">
          <TRACK TrackID="1" Name="Study" TotalTime="{total_time}">{tempos}</TRACK>
        </COLLECTION></DJ_PLAYLISTS>
        """,
        encoding="utf-8",
    )
    return path


def _bare(form: dict[str, Any]) -> dict[str, Any]:
    """A map's form with its IDs left out, an oscillator ID named by its order.

    Addresses name oscillators by ID; the IDs are minted, so they are
    compared by reference: each is replaced by ``A``, ``B``, … in order.
    """
    names = {
        oscillator["id"]: chr(ord("A") + index)
        for index, oscillator in enumerate(form["readings"][0]["oscillators"])
    }

    def rename(value: Any) -> Any:
        if isinstance(value, dict):
            return {names.get(key, key): rename(item) for key, item in value.items()}
        if isinstance(value, list):
            return [rename(item) for item in value]
        return value

    reading = form["readings"][0]
    return {
        "meters": form["meters"],
        "provenance": reading["provenance"],
        "oscillators": [
            {key: rename(item) for key, item in oscillator.items() if key != "id"}
            for oscillator in reading["oscillators"]
        ],
        "entries": rename(form["tempo_maps"][0]["entries"]),
    }


def _entry(at: Any, bpm: int | list[int], denominator: int = 4) -> dict[str, Any]:
    return {"at": at, "bpm": bpm, "per": [1, denominator]}


def _hard_techno(tmp_path: Path) -> Path:
    """The hard-techno export with its missing ``</COLLECTION>`` added, nothing else."""
    text = HARD_TECHNO.read_text(encoding="utf-8")
    assert "</COLLECTION>" not in text
    repaired = tmp_path / "rekordbox_data.xml"
    repaired.write_text(
        text.replace("</DJ_PLAYLISTS>", "</COLLECTION>\n</DJ_PLAYLISTS>"),
        encoding="utf-8",
    )
    return repaired


@pytest.fixture(scope="module")
def specimen_maps() -> tuple[RekordboxLoader, list[MetricMap]]:
    loader = RekordboxLoader.from_file(AUDIO / "moriero_dj_set" / "rekordbox.xml")
    return loader, loader.create_metric_maps()


@pytest.fixture(scope="module")
def hard_techno_maps(
    tmp_path_factory: pytest.TempPathFactory,
) -> tuple[RekordboxLoader, list[MetricMap]]:
    loader = RekordboxLoader.from_file(_hard_techno(tmp_path_factory.mktemp("hard")))
    return loader, loader.create_metric_maps()


# region The form


def test_see_me_coming_is_a_meter_a_start_beat_and_a_steady_tempo(
    specimen_maps: tuple[RekordboxLoader, list[MetricMap]],
) -> None:
    loader, maps = specimen_maps
    index = [track.name for track in loader.tracks].index("See Me Coming")

    assert _bare(maps[index].to_dict()) == {
        "meters": {"4/4": FOUR_FOUR},
        "provenance": [
            {"method": "imported", "basis": ["rekordbox.xml"], "note": "the TEMPO row"}
        ],
        "oscillators": [{"meter": {"use": "4/4", "start_beat": 3}, "from": 0.082}],
        "entries": [_entry(0.082, 160)],
    }
    assert maps[index].unit is TimeUnit.seconds
    assert maps[index].number_type is NumberType.float


def test_the_ids_are_minted_from_the_loader_timeline_first(tmp_path: Path) -> None:
    path = _collection(
        tmp_path, '<TEMPO Inizio="0.5" Bpm="120" Metro="4/4" Battito="1" />', "8"
    )
    metric_map = RekordboxLoader.from_file(path, seed=7).create_metric_map()
    reading = metric_map.readings[0]

    assert [
        metric_map.timeline,
        metric_map.id,
        reading.id,
        reading.oscillators[0].id,
        metric_map.tempo_maps[0].id,
    ] == minted(7, "cpt", "metric_map", "reading", "oscillator", "tempo_map")
    # A Battito 1 row names the meter alone; several rows say so in the basis.
    assert reading.oscillators[0].meter == "4/4"


def _rows_rule(track: RekordboxTrack) -> list[dict[str, Any]]:
    """The entries the README's rule states for *track*, computed from its rows.

    Every later row of both exports continues the count, sounds beats of its
    own and lies off the beat after the previous row's last one, so each adds
    the held beat and its own entry.
    """
    rows = track.tempos
    entries = [_entry(float(rows[0].inizio), _rate(rows[0].bpm))]
    for row, following in zip(rows, rows[1:]):
        beat = Fraction(60) / row.bpm
        kept = (following.inizio - beat / 2 - row.inizio) // beat + 1
        held = row.inizio + (kept - 1) * beat
        assert kept >= 1
        assert (row.battito - 1 + kept) % 4 + 1 == following.battito
        assert following.metro == row.metro == "4/4"
        assert held + beat != following.inizio
        entries.append(_entry(float(held), _rate(60 / (following.inizio - held))))
        entries.append(_entry(float(following.inizio), _rate(following.bpm)))
    return entries


def _rate(value: Fraction) -> int | list[int]:
    return (
        value.numerator
        if value.denominator == 1
        else [value.numerator, value.denominator]
    )


@pytest.mark.parametrize("export", ["rekordbox.xml", "rekordbox_data.xml"])
def test_every_row_of_both_exports_follows_the_rule(
    export: str,
    specimen_maps: tuple[RekordboxLoader, list[MetricMap]],
    hard_techno_maps: tuple[RekordboxLoader, list[MetricMap]],
) -> None:
    loader, maps = specimen_maps if export == "rekordbox.xml" else hard_techno_maps

    assert len(maps) == len(loader.tracks) == (38 if export == "rekordbox.xml" else 3)
    for track, metric_map in zip(loader.tracks, maps, strict=True):
        form = _bare(metric_map.to_dict())
        first = track.tempos[0]
        meter: Any = (
            "4/4" if first.battito == 1 else {"use": "4/4", "start_beat": first.battito}
        )
        plural = "" if len(track.tempos) == 1 else "s"
        assert form == {
            "meters": {"4/4": FOUR_FOUR},
            "provenance": [
                {
                    "method": "imported",
                    "basis": [export],
                    "note": f"the TEMPO row{plural}",
                }
            ],
            "oscillators": [{"meter": meter, "from": float(first.inizio)}],
            "entries": _rows_rule(track),
        }, track.name
        assert len(form["entries"]) == 2 * len(track.tempos) - 1
    rows = sum(len(track.tempos) - 1 for track in loader.tracks)
    assert rows == (109 if export == "rekordbox.xml" else 0)


def test_examples_of_held_beats(
    specimen_maps: tuple[RekordboxLoader, list[MetricMap]],
) -> None:
    loader, maps = specimen_maps
    by_name = {track.name: metric_map for track, metric_map in zip(loader.tracks, maps)}

    assert by_name["Fkn Raw"].to_dict()["tempo_maps"][0]["entries"] == [
        _entry(0.087, 160),
        _entry(47.712, [7500, 47]),
        _entry(48.088, 160),
        _entry(102.088, [7500, 47]),
        _entry(102.464, 160),
        _entry(156.464, [7500, 47]),
        _entry(156.84, 160),
    ]
    mix = by_name["001-samuel_moriero-impact_halloween_xxl_2025_full_set"]
    entries = mix.to_dict()["tempo_maps"][0]["entries"]
    assert len(entries) == 27
    assert entries[1] == _entry(212.583, [60000, 389])
    assert float(Fraction("0.333") + 566 * Fraction(3, 8)) == 212.583


# endregion

# region What the rendering reproduces


def test_see_me_coming_renders_the_683_rows_of_its_beat_table(
    specimen_maps: tuple[RekordboxLoader, list[MetricMap]],
) -> None:
    loader, maps = specimen_maps
    index = [track.name for track in loader.tracks].index("See Me Coming")
    reading = maps[index].resolve()
    with SEE_ME_COMING.open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))

    rendered = reading.get_addressed_ticks(
        "beat", end=Coordinate(256.0, TimeUnit.seconds)
    )

    assert len(rows) == len(rendered) == 683
    for n, (row, (time, address)) in enumerate(zip(rows, rendered), start=1):
        assert time.value == float(Fraction("0.082") + (n - 1) * Fraction(3, 8))
        assert f"{time.value:.3f}" == row["time"]
        counts = dict(address.counts)
        assert (counts["measure"], counts["beat"]) == (
            int(row["measure"]),
            int(row["beat_in_measure"]),
        )
    # The next beat, 256.207 s, lies past the track's end.
    assert (
        len(
            reading.get_addressed_ticks("beat", end=Coordinate(256.3, TimeUnit.seconds))
        )
        == 684
    )


def _tilia_beats(name: str) -> list[float]:
    analysis = json.loads(
        (METRIC / "tilia_analyses" / name).read_text(encoding="utf-8")
    )
    (beats,) = [
        timeline
        for timeline in analysis["timelines"].values()
        if timeline["kind"] == "BEAT_TIMELINE"
    ]
    return sorted(component["time"] for component in beats["components"].values())


@pytest.mark.parametrize(
    ("name", "analysis", "inizio", "total", "n_beats", "n_tilia", "n_measures"),
    [
        ("Ao Céu", "ao_céu.tla", "0.092", "279", 744, 741, 186),
        ("Bye Bye", "bye_bye.tla", "0.035", "294", 784, 781, 196),
        ("Bass Kick", "bass_kick.tla", "0.061", "231", 616, 613, 154),
    ],
)
def test_the_hard_techno_grids_run_on_from_the_tilia_beats(
    hard_techno_maps: tuple[RekordboxLoader, list[MetricMap]],
    name: str,
    analysis: str,
    inizio: str,
    total: str,
    n_beats: int,
    n_tilia: int,
    n_measures: int,
) -> None:
    loader, maps = hard_techno_maps
    index = [track.name for track in loader.tracks].index(name)
    metric_map = maps[index]

    assert _bare(metric_map.to_dict())["oscillators"] == [
        {"meter": "4/4", "from": float(Fraction(inizio))}
    ]
    assert _bare(metric_map.to_dict())["entries"] == [
        _entry(float(Fraction(inizio)), 160)
    ]
    rendered = metric_map.resolve().get_addressed_ticks(
        "beat", end=Coordinate(float(total), TimeUnit.seconds)
    )
    tilia = _tilia_beats(analysis)

    assert len(rendered) == n_beats
    assert len(tilia) == n_tilia
    for k, (time, address) in enumerate(rendered):
        exact = Fraction(inizio) + k * Fraction(3, 8)
        assert f"{time.value:.3f}" == f"{float(exact):.3f}"
        assert dict(address.counts) == {"measure": k // 4 + 1, "beat": k % 4 + 1}
    assert [f"{time.value:.3f}" for time, _ in rendered[:n_tilia]] == [
        f"{time:.3f}" for time in tilia
    ]
    assert dict(rendered[-1][1].counts)["measure"] == n_measures


def test_the_hard_techno_export_is_refused_as_shipped() -> None:
    with pytest.raises(ET.ParseError, match="mismatched tag"):
        RekordboxLoader.from_file(HARD_TECHNO)


@pytest.mark.parametrize("export", ["rekordbox.xml", "rekordbox_data.xml"])
def test_the_downbeats_are_the_measure_map_and_the_fm_knots(
    export: str,
    specimen_maps: tuple[RekordboxLoader, list[MetricMap]],
    hard_techno_maps: tuple[RekordboxLoader, list[MetricMap]],
) -> None:
    loader, maps = specimen_maps if export == "rekordbox.xml" else hard_techno_maps
    measure_maps = loader.create_measure_maps()
    timelines = loader.create_timelines()

    for track, metric_map, measure_map, timeline in zip(
        loader.tracks, maps, measure_maps, timelines, strict=True
    ):
        downbeats = metric_map.resolve().get_addressed_ticks(
            "measure",
            layers=("measure",),
            end=Coordinate(float(track.total_time), TimeUnit.seconds),
        )
        numbers = [dict(address.counts)["measure"] for _, address in downbeats]
        records = [
            measure.number for measure in measure_map.measures if measure.number != 0
        ]
        assert numbers == records == list(range(1, len(records) + 1)), track.name
        fm = timeline.get_conversion_map(TimeUnit.floating_measures)
        assert fm is not None
        knots = {
            f"{x:.3f}": (x, y)
            for x, y in zip(fm.x_values.tolist(), fm.y_values.tolist(), strict=True)
        }
        for time, address in downbeats:
            x, y = knots[f"{time.value:.3f}"]
            assert y == float(dict(address.counts)["measure"])
            assert fm(x) == y
        if track.track_id == "147337955":
            assert len(downbeats) == 3518
            assert len(measure_map.measures) == 3519


def test_a_float_anchor_gives_the_times_of_its_decimal(
    specimen_maps: tuple[RekordboxLoader, list[MetricMap]],
) -> None:
    loader, maps = specimen_maps
    index = [track.name for track in loader.tracks].index("People Stomping")
    rendered = (
        maps[index]
        .resolve()
        .get_addressed_ticks("beat", end=Coordinate(1.0, TimeUnit.seconds))
    )

    times = [time.value for time, _ in rendered]
    assert times == [0.089, 0.464, 0.839]
    assert times == [float(Fraction("0.089") + k * Fraction(3, 8)) for k in range(3)]
    # Read from the float of 0.089 instead, the second beat would differ.
    assert float(Fraction(0.089) + Fraction(3, 8)) == 0.46399999999999997


# endregion

# region Synthetic grids


def _study(tmp_path: Path, tempos: str, total_time: str) -> MetricMap:
    return RekordboxLoader.from_file(
        _collection(tmp_path, tempos, total_time)
    ).create_metric_map()


def _written(value: float) -> str:
    """A rendered time with ten significant digits, the README's comparison.

    The synthetic grids' exact times have at most seven, and every rendered
    float is the float of its decimal, so the string reads back as that float.
    """
    return f"{value:.10g}"


def _beats(
    metric_map: MetricMap, oscillator: int, end: float
) -> list[tuple[str, int, int]]:
    """The beats one oscillator renders before *end*: seconds, measure, beat."""
    reading = metric_map.resolve()
    return [
        (
            _written(time.value),
            dict(address.counts)["measure"],
            dict(address.counts)["beat"],
        )
        for time, address in reading.get_addressed_ticks(
            "beat",
            oscillator=reading.oscillators[oscillator].id,
            end=Coordinate(end, TimeUnit.seconds),
        )
    ]


def _at(metric_map: MetricMap, oscillator: int, **counts: int) -> str:
    reading = metric_map.resolve()
    address = MetricAddress.of(counts, reading.oscillators[oscillator].id)
    value = reading.get_coordinate_for(address).value
    assert isinstance(value, float)
    return _written(value)


PHANTOM = """
  <TEMPO Inizio="0.5" Bpm="120" Metro="4/4" Battito="1" />
  <TEMPO Inizio="10.51" Bpm="120" Metro="4/4" Battito="1" />
  <TEMPO Inizio="20.31" Bpm="120" Metro="4/4" Battito="1" />
"""


def test_phantom_suppression_on_both_sides_of_the_threshold(tmp_path: Path) -> None:
    metric_map = _study(tmp_path, PHANTOM, "30")

    assert _bare(metric_map.to_dict())["oscillators"] == [{"meter": "4/4", "from": 0.5}]
    assert _bare(metric_map.to_dict())["entries"] == [
        _entry(0.5, 120),
        _entry(10.0, [2000, 17]),
        _entry(10.51, 120),
        _entry(20.01, 200),
        _entry(20.31, 120),
    ]
    beats = _beats(metric_map, 0, 30.0)
    times = [time for time, _, _ in beats]
    assert len(beats) == 60
    assert times[19] == "10" and times[20] == "10.51"
    assert "10.5" not in times
    assert times[39] == "20.01" and times[40] == "20.31"
    assert beats[-1] == ("29.81", 15, 4)
    assert [time for time, _, beat in beats if beat == 1][:6] == [
        "0.5",
        "2.5",
        "4.5",
        "6.5",
        "8.5",
        "10.51",
    ]
    assert _at(metric_map, 0, measure=6) == "10.51"
    assert _at(metric_map, 0, measure=6, beat=3) == "11.51"
    assert _at(metric_map, 0, measure=7) == "12.51"
    reading = metric_map.resolve()
    assert reading.get_address_at(10.505, layers=("measure",)).to_dict() == {
        reading.oscillators[0].id: {"measure": 5}
    }


def test_a_grid_reanchoring_mid_measure_continues_the_count(tmp_path: Path) -> None:
    metric_map = _study(
        tmp_path,
        """
        <TEMPO Inizio="0" Bpm="60" Metro="4/4" Battito="1" />
        <TEMPO Inizio="6.01" Bpm="120" Metro="4/4" Battito="3" />
        """,
        "12",
    )

    assert _bare(metric_map.to_dict())["oscillators"] == [{"meter": "4/4", "from": 0.0}]
    assert _bare(metric_map.to_dict())["entries"] == [
        _entry(0.0, 60),
        _entry(5.0, [6000, 101]),
        _entry(6.01, 120),
    ]
    beats = _beats(metric_map, 0, 12.0)
    assert beats[4:9] == [
        ("4", 2, 1),
        ("5", 2, 2),
        ("6.01", 2, 3),
        ("6.51", 2, 4),
        ("7.01", 3, 1),
    ]
    assert len(beats) == 18
    assert _at(metric_map, 0, measure=3) == "7.01"
    reading = metric_map.resolve()
    assert reading.get_address_at(6.01, layers=("measure",)).to_dict() == {
        reading.oscillators[0].id: {"measure": 2}
    }


def test_the_knife_edge_and_a_row_that_breaks_the_count(tmp_path: Path) -> None:
    metric_map = _study(
        tmp_path,
        """
        <TEMPO Inizio="0" Bpm="60" Metro="4/4" Battito="4" />
        <TEMPO Inizio="3.5" Bpm="120" Metro="4/4" Battito="2" />
        <TEMPO Inizio="7" Bpm="120" Metro="4/4" Battito="1" />
        """,
        "8",
    )

    assert _bare(metric_map.to_dict()) == {
        "meters": {"4/4": FOUR_FOUR},
        "provenance": [
            {"method": "imported", "basis": ["rekordbox.xml"], "note": "the TEMPO rows"}
        ],
        "oscillators": [
            {
                "meter": {"use": "4/4", "start_beat": 4},
                "from": 0.0,
                "until": {"A": {"measure": 1, "beat": 4}},
            },
            {
                "meter": {"use": "4/4", "start_beat": 2},
                "from": {"A": {"measure": 1, "beat": 4}},
            },
        ],
        "entries": [
            _entry(0.0, 60),
            _entry(3.0, 120),
            _entry(3.5, 120),
            _entry(7.0, 120),
        ],
    }
    # The beat at 3.0 sits exactly half a 60 BPM beat before 3.5: kept.
    assert _beats(metric_map, 0, 8.0) == [
        ("0", 0, 4),
        ("1", 1, 1),
        ("2", 1, 2),
        ("3", 1, 3),
    ]
    assert _beats(metric_map, 1, 8.0) == [
        ("3.5", 0, 2),
        ("4", 0, 3),
        ("4.5", 0, 4),
        ("5", 1, 1),
        ("5.5", 1, 2),
        ("6", 1, 3),
        ("6.5", 1, 4),
        ("7", 2, 1),
        ("7.5", 2, 2),
    ]
    # The two beats labelled 3 in measure 1 have one address each.
    assert _at(metric_map, 0, measure=1, beat=3) == "3"
    assert _at(metric_map, 1, measure=0, beat=3) == "4"


def test_a_count_broken_on_a_downbeat_restates_a_label(tmp_path: Path) -> None:
    metric_map = _study(
        tmp_path,
        """
        <TEMPO Inizio="0" Bpm="120" Metro="4/4" Battito="1" />
        <TEMPO Inizio="30" Bpm="128" Metro="4/4" Battito="3" />
        """,
        "32",
    )

    assert _bare(metric_map.to_dict())["oscillators"] == [
        {"meter": "4/4", "from": 0.0, "until": {"A": {"measure": 16, "beat": 1}}},
        {
            "meter": {"use": "4/4", "start_beat": 3},
            "from": {"A": {"measure": 16, "beat": 1}},
        },
    ]
    assert _bare(metric_map.to_dict())["entries"] == [
        _entry(0.0, 120),
        _entry(30.0, 128),
    ]
    assert _beats(metric_map, 0, 32.0)[-4:] == [
        ("28", 15, 1),
        ("28.5", 15, 2),
        ("29", 15, 3),
        ("29.5", 15, 4),
    ]
    assert _beats(metric_map, 1, 32.0) == [
        ("30", 0, 3),
        ("30.46875", 0, 4),
        ("30.9375", 1, 1),
        ("31.40625", 1, 2),
        ("31.875", 1, 3),
    ]
    assert _at(metric_map, 0, measure=15, beat=3) == "29"
    assert _at(metric_map, 1, measure=0, beat=3) == "30"
    assert _at(metric_map, 1, measure=1) == "30.9375"


def test_a_row_that_sounds_no_beat_is_timed_through(tmp_path: Path) -> None:
    metric_map = _study(
        tmp_path,
        """
        <TEMPO Inizio="0" Bpm="60" Metro="4/4" Battito="1" />
        <TEMPO Inizio="5.2" Bpm="120" Metro="4/4" Battito="1" />
        <TEMPO Inizio="5.3" Bpm="60" Metro="4/4" Battito="2" />
        """,
        "10",
    )

    assert _bare(metric_map.to_dict())["entries"] == [
        _entry(0.0, 60),
        _entry(4.0, 40),
        _entry(5.2, 120),
        _entry(5.3, 60),
    ]
    assert _beats(metric_map, 0, 10.0) == [
        ("0", 1, 1),
        ("1", 1, 2),
        ("2", 1, 3),
        ("3", 1, 4),
        ("4", 2, 1),
        ("5.3", 2, 2),
        ("6.3", 2, 3),
        ("7.3", 2, 4),
        ("8.3", 3, 1),
        ("9.3", 3, 2),
    ]


def test_a_first_row_that_sounds_no_beat_stays_before_the_oscillator(
    tmp_path: Path,
) -> None:
    metric_map = _study(
        tmp_path,
        """
        <TEMPO Inizio="0" Bpm="120" Metro="4/4" Battito="1" />
        <TEMPO Inizio="0.1" Bpm="120" Metro="4/4" Battito="3" />
        """,
        "0.3",
    )

    assert _bare(metric_map.to_dict())["oscillators"] == [
        {"meter": {"use": "4/4", "start_beat": 3}, "from": 0.1}
    ]
    assert _bare(metric_map.to_dict())["entries"] == [
        _entry(0.0, 120),
        _entry(0.1, 120),
    ]
    assert _beats(metric_map, 0, 0.3) == [("0.1", 0, 3)]


def test_other_meters(tmp_path: Path) -> None:
    six_eight = _study(
        tmp_path, '<TEMPO Inizio="0" Bpm="120" Metro="6/8" Battito="1" />', "4"
    )
    assert _bare(six_eight.to_dict())["meters"] == {
        "6/8": {
            "layers": [
                {"pulse": [1, 8], "role": "beat"},
                {"grouping": 6, "role": "measure"},
            ]
        }
    }
    assert _bare(six_eight.to_dict())["entries"] == [_entry(0.0, 120, 8)]
    assert [measure for _, measure, _ in _beats(six_eight, 0, 4.0)] == [1] * 6 + [2] * 2

    (tmp_path / "change").mkdir()
    change = _study(
        tmp_path / "change",
        """
        <TEMPO Inizio="0" Bpm="120" Metro="4/4" Battito="1" />
        <TEMPO Inizio="2" Bpm="120" Metro="3/4" Battito="1" />
        """,
        "4",
    )
    form = _bare(change.to_dict())
    assert list(form["meters"]) == ["4/4", "3/4"]
    assert form["oscillators"] == [
        {"meter": "4/4", "from": 0.0, "until": {"A": {"measure": 2, "beat": 1}}},
        {"meter": "3/4", "from": {"A": {"measure": 2, "beat": 1}}},
    ]
    assert _beats(change, 1, 4.0) == [
        ("2", 1, 1),
        ("2.5", 1, 2),
        ("3", 1, 3),
        ("3.5", 2, 1),
    ]


# endregion


# region The track's timeline holds its map


def test_either_order_gives_one_timeline_id_and_one_map(tmp_path: Path) -> None:
    path = _collection(
        tmp_path, '<TEMPO Inizio="0.5" Bpm="120" Metro="4/4" Battito="2" />', "8"
    )
    timeline_first = RekordboxLoader.from_file(path, seed=7)
    timeline = timeline_first.create_timeline()
    map_first = RekordboxLoader.from_file(path, seed=7)
    metric_map = map_first.create_metric_map()
    other = map_first.create_timeline()

    (first_id,) = minted(7, "cpt")
    assert timeline.id == other.id == metric_map.timeline == first_id
    assert timeline.metric_map == other.metric_map == metric_map
    assert timeline_first.create_metric_map() == metric_map
    assert other.metric_map is metric_map
    assert map_first.create_metric_map() == metric_map
    assert metric_map.readings[0].oscillators[0].meter.to_dict() == {
        "use": "4/4",
        "start_beat": 2,
    }


def test_every_track_s_timeline_holds_its_map(
    specimen_maps: tuple[RekordboxLoader, list[MetricMap]],
) -> None:
    loader, maps = specimen_maps
    timelines = loader.create_timelines()

    assert len(timelines) == len(maps) == 38
    assert [timeline.metric_map for timeline in timelines] == maps
    assert [metric_map.timeline for metric_map in maps] == [
        timeline.id for timeline in timelines
    ]
    assert len({metric_map.timeline for metric_map in maps}) == 38


def test_see_me_coming_reaches_a_manifest_with_its_track(
    specimen_maps: tuple[RekordboxLoader, list[MetricMap]],
) -> None:
    loader, maps = specimen_maps
    index = [track.name for track in loader.tracks].index("See Me Coming")
    timeline = loader.create_timelines()[index]
    bundle = AlignmentBundle(name="moriero")
    bundle.add_timeline(timeline)

    written = json.loads(json.dumps(bundle.to_dict()))
    timetoshare.validate(written)
    (entry,) = written["metric_maps"]
    assert entry["timeline"] == f"#{timeline.id}"
    assert _bare(entry) == {
        "meters": {"4/4": FOUR_FOUR},
        "provenance": [
            {"method": "imported", "basis": ["rekordbox.xml"], "note": "the TEMPO row"}
        ],
        "oscillators": [{"meter": {"use": "4/4", "start_beat": 3}, "from": 0.082}],
        "entries": [_entry(0.082, 160)],
    }

    read = AlignmentBundle.from_dict(written)
    held = read.get_timeline(timeline.id).metric_map
    assert held == maps[index]
    assert read.to_dict() == written
    resolved = held.resolve()
    rendered = resolved.get_addressed_ticks(
        "beat", end=Coordinate(256.0, TimeUnit.seconds)
    )
    assert len(rendered) == 683
    downbeat = MetricAddress.of({"measure": 1}, held.readings[0].oscillators[0].id)
    assert resolved.get_coordinate_for(downbeat) == Coordinate(0.832, TimeUnit.seconds)


# endregion


@pytest.mark.parametrize("export", ["rekordbox.xml", "rekordbox_data.xml"])
def test_every_map_reads_back_from_its_dictionary(
    export: str,
    specimen_maps: tuple[RekordboxLoader, list[MetricMap]],
    hard_techno_maps: tuple[RekordboxLoader, list[MetricMap]],
) -> None:
    _, maps = specimen_maps if export == "rekordbox.xml" else hard_techno_maps
    for metric_map in maps:
        written = json.loads(json.dumps(metric_map.to_dict()))
        restored = MetricMap.from_dict(
            written, unit=TimeUnit.seconds, number_type=NumberType.float
        )
        assert restored.to_dict() == metric_map.to_dict() == written
