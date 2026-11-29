"""Beat tables and beat timelines read as metric maps.

The test strategy is in this folder's README, section 8 (and the cases 1, 2
and 3 it refers to). Expected values are facts of the source files, read
here with the standard library, or copied from the README.
"""

from __future__ import annotations

import copy
import csv
import json
import re
import warnings
from fractions import Fraction
from pathlib import Path
from typing import Any

import pyarrow.compute as pc
import pytest
import timetoshare

from tests.timelines.metric_map.examples import metric_map as example_map
from timetoalign.alignment import AlignmentBundle
from timetoalign.core import NumberType, TimeUnit
from timetoalign.loader._sources import iri_reference
from timetoalign.loader.alignment.tilia import TiliaJsonLoader
from timetoalign.loader.tabular import BeatTableLoader, RwcBeatLoader
from timetoalign.testdata import ensure_data
from timetoalign.timelines import Timeline, metric_beats
from timetoalign.timelines.metric import MetricAddress, MetricMap
from timetoalign.timelines.metric_beats import (
    NoMetricReadingError,
    metric_map_from_beats,
)

METRIC = ensure_data("metric")
RWC = METRIC / "rwc_annotations" / "RWC_C025B.csv"
TECHNO = METRIC / "techno_corpus" / "01. See Me Coming.beats.csv"
TILIA = METRIC / "tilia_analyses"
HARD_TECHNO = ensure_data("audio") / "hard_techno" / "rekordbox_data.xml"
BRUCKNER = (
    ensure_data("score")
    / "bruckner5_scherzo"
    / "harnoncourt"
    / "Bruckner5_Scherzo.json"
)

FOUR_BEATS = {
    "layers": [{"pulse": "unknown", "role": "beat"}, {"grouping": 4, "role": "measure"}]
}
THREE_BEATS = {
    "layers": [{"pulse": "unknown", "role": "beat"}, {"grouping": 3, "role": "measure"}]
}


# region Helpers


def form(metric_map: MetricMap) -> dict[str, Any]:
    """The map's dictionary form without IDs; an oscillator an address names
    is written by its place in the reading (``A``, ``B``, …)."""
    data = metric_map.to_dict()
    names = {
        oscillator["id"]: chr(ord("A") + index)
        for index, oscillator in enumerate(data["readings"][0]["oscillators"])
    }

    def strip(value: Any) -> Any:
        if isinstance(value, dict):
            return {
                names.get(key, key): strip(item)
                for key, item in value.items()
                if key not in ("id", "timeline")
            }
        if isinstance(value, list):
            return [strip(item) for item in value]
        return value

    return strip(data)


def rendered(metric_map: MetricMap) -> list[tuple[float, int, int]]:
    """The beat layer, oscillator after oscillator, as (time, measure, beat)."""
    resolved = metric_map.resolve()
    rows: list[tuple[float, int, int]] = []
    for oscillator in resolved.oscillators:
        for time, address in resolved.get_addressed_ticks(
            "beat", oscillator=oscillator.id
        ):
            counts = dict(address.counts)
            rows.append((time.value, counts["measure"], counts["beat"]))
    return rows


def round_trips(metric_map: MetricMap) -> bool:
    data = metric_map.to_dict()
    read = MetricMap.from_dict(
        data, unit=metric_map.unit, number_type=metric_map.number_type
    )
    return read.to_dict() == data


def tilia_beats(path: Path, name: str = "Measures") -> dict[str, Any]:
    """The beat timeline *name* of a TiLiA file, as the file states it."""
    timelines = json.loads(path.read_text(encoding="utf-8"))["timelines"]
    items = timelines.values() if isinstance(timelines, dict) else timelines
    timeline = next(item for item in items if item.get("name") == name)
    components = timeline["components"]
    if isinstance(components, dict):
        components = list(components.values())
    return {**timeline, "components": components}


# endregion


# region RWC: a beat file with no note value (case 2)


def test_an_rwc_beat_file_yields_the_form_of_its_labels() -> None:
    lines = RWC.read_text(encoding="utf-8").splitlines()
    times = [float(line.split(";")[0]) for line in lines[1:]]
    metric_map = RwcBeatLoader.from_file(RWC).create_metric_map()
    assert form(metric_map) == {
        "meters": {"four_beats": FOUR_BEATS},
        "readings": [
            {
                "provenance": [
                    {
                        "method": "imported",
                        "basis": ["RWC_C025B.csv"],
                        "note": "the beat labels",
                    }
                ],
                "oscillators": [
                    {"meter": {"use": "four_beats", "start_beat": 2}, "from": 0.59}
                ],
            }
        ],
        "tempo_maps": [{"kind": "observed", "per": "pulse", "times": times}],
    }
    assert len(times) == 108
    assert times[:5] == [0.59, 1.78, 2.87, 4.01, 5.17]
    assert metric_map.unit is TimeUnit.seconds
    assert metric_map.number_type is NumberType.float
    assert round_trips(metric_map)


def test_an_rwc_beat_file_is_rendered_back_byte_for_byte() -> None:
    rows = rendered(RwcBeatLoader.from_file(RWC).create_metric_map())
    text = "t;beat\n" + "".join(f"{time:.3f};{beat}\n" for time, _, beat in rows)
    assert text.encode("utf-8") == RWC.read_bytes()
    assert len(RWC.read_bytes()) == 990
    assert [measure for _, measure, _ in rows].count(0) == 3
    downbeats = [(time, measure) for time, measure, beat in rows if beat == 1]
    assert downbeats[0] == (4.01, 1)
    assert len(downbeats) == 27
    assert rows[-1] == (125.55, 27, 1)


def test_the_beats_of_an_rwc_file_stay_events_of_the_timeline_the_map_names() -> None:
    loader = RwcBeatLoader.from_file(RWC)
    timeline = loader.create_timeline()
    assert loader.create_metric_map().timeline == timeline.id
    assert timeline.n_events == 108
    events = timeline.get_events().table
    assert events.column("event_type").to_pylist() == ["Beat"] * 108
    labels = [int(line.split(";")[1]) for line in RWC.read_text().splitlines()[1:]]
    assert events.column("beat").to_pylist() == labels


# endregion


# region The techno beat table read as a beat table (case 1)


def _techno_rows() -> list[dict[str, str]]:
    with TECHNO.open(encoding="utf-8", newline="") as table:
        return list(csv.DictReader(table))


def test_the_techno_table_yields_the_form_of_its_labels() -> None:
    rows = _techno_rows()
    metric_map = BeatTableLoader.from_file(TECHNO).create_metric_map()
    assert form(metric_map) == {
        "meters": {"four_beats": FOUR_BEATS},
        "readings": [
            {
                "provenance": [
                    {
                        "method": "imported",
                        "basis": ["01.%20See%20Me%20Coming.beats.csv"],
                        "note": "the beat labels",
                    }
                ],
                "oscillators": [
                    {"meter": {"use": "four_beats", "start_beat": 3}, "from": 0.082}
                ],
            }
        ],
        "tempo_maps": [
            {
                "kind": "observed",
                "per": "pulse",
                "times": [float(row["time"]) for row in rows],
            }
        ],
    }
    assert round_trips(metric_map)


def test_the_techno_table_differs_from_its_rekordbox_form_in_pulse_and_tempo_kind_only() -> (
    None
):
    beats = form(BeatTableLoader.from_file(TECHNO).create_metric_map())
    # The form the Rekordbox export of the same track yields (case 1).
    rekordbox_layers = [
        {"pulse": [1, 4], "role": "beat"},
        {"grouping": 4, "role": "measure"},
    ]
    oscillator = beats["readings"][0]["oscillators"][0]
    layers = beats["meters"][oscillator["meter"]["use"]]["layers"]
    assert layers[1:] == rekordbox_layers[1:]
    assert (layers[0]["pulse"], rekordbox_layers[0]["pulse"]) == ("unknown", [1, 4])
    assert layers[0]["role"] == rekordbox_layers[0]["role"]
    assert oscillator["meter"]["start_beat"] == 3
    assert oscillator["from"] == 0.082
    assert [tempo_map["kind"] for tempo_map in beats["tempo_maps"]] == ["observed"]


def test_the_techno_table_is_rendered_back_row_for_row() -> None:
    rows = _techno_rows()
    beats = rendered(BeatTableLoader.from_file(TECHNO).create_metric_map())
    assert len(rows) == 683
    assert len(beats) == 683
    for n, (row, (time, measure, beat)) in enumerate(zip(rows, beats, strict=True), 1):
        assert time == float(Fraction("0.082") + (n - 1) * Fraction(60, 160))
        assert f"{time:.3f}" == row["time"]
        assert measure == int(row["measure"]) == (0 if n <= 2 else (n + 1) // 4)
        assert beat == int(row["beat_in_measure"]) == (n + 1) % 4 + 1
    assert beats[-1] == (255.832, 171, 1)


def test_the_techno_beats_stay_events_with_their_columns() -> None:
    loader = BeatTableLoader.from_file(TECHNO)
    timeline = loader.create_timeline()
    assert loader.create_metric_map().timeline == timeline.id
    assert timeline.n_events == 683
    events = timeline.get_events().table
    assert events.column("beat_in_measure").to_pylist() == [
        int(row["beat_in_measure"]) for row in _techno_rows()
    ]


# endregion


# region TiLiA beat timelines (case 3)

#: File, beats, first beat, measures, the Rekordbox track of the same recording.
TILIA_FILES = [
    ("bass_kick.tla", 613, "0.061", 154, "Bass Kick"),
    ("ao_céu.tla", 741, "0.092", 186, "Ao Céu"),
    ("bye_bye.tla", 781, "0.035", 196, "Bye Bye"),
]


@pytest.mark.parametrize(
    ("file", "n_beats", "first", "n_measures", "track"), TILIA_FILES
)
def test_a_tilia_beat_timeline_yields_the_form_of_its_measures(
    file: str, n_beats: int, first: str, n_measures: int, track: str
) -> None:
    beats = tilia_beats(TILIA / file)
    times = sorted(component["time"] for component in beats["components"])
    loader = TiliaJsonLoader.from_file(TILIA / file)
    metric_map = loader.create_metric_map("Measures")
    assert form(metric_map) == {
        "meters": {"four_beats": FOUR_BEATS},
        "readings": [
            {
                "provenance": [
                    {
                        "method": "imported",
                        # ``ao_céu.tla`` included: an IRI writes ``é`` as is.
                        "basis": [file],
                        "note": "the beat timeline 'Measures'",
                    }
                ],
                "oscillators": [{"meter": "four_beats", "from": float(first)}],
            }
        ],
        "tempo_maps": [{"kind": "observed", "per": "pulse", "times": times}],
    }
    assert len(times) == n_beats
    assert metric_map.timeline == loader.create_timeline("Measures").id
    assert round_trips(metric_map)


@pytest.mark.parametrize(
    ("file", "n_beats", "first", "n_measures", "track"), TILIA_FILES
)
def test_a_tilia_beat_timeline_is_rendered_back_with_its_measures(
    file: str, n_beats: int, first: str, n_measures: int, track: str
) -> None:
    beats = tilia_beats(TILIA / file)
    times = sorted(component["time"] for component in beats["components"])
    stated = [
        (number, beat)
        for number, length in zip(
            beats["measure_numbers"], beats["beats_in_measure"], strict=True
        )
        for beat in range(1, length + 1)
    ]
    rows = rendered(
        TiliaJsonLoader.from_file(TILIA / file).create_metric_map("Measures")
    )
    assert [time for time, _, _ in rows] == times
    assert [(measure, beat) for _, measure, beat in rows] == stated
    assert len(rows) == n_beats
    assert rows[-1][1:] == (n_measures, 1)
    assert stated[-2:] == [(n_measures - 1, 4), (n_measures, 1)]
    # Consecutive beats 3/8 s apart: the exact decimal grid, as three-decimal strings.
    assert [f"{time:.3f}" for time in times] == [
        f"{float(Fraction(first) + k * Fraction(3, 8)):.3f}" for k in range(n_beats)
    ]


@pytest.mark.parametrize(
    ("file", "n_beats", "first", "n_measures", "track"), TILIA_FILES
)
def test_a_tilia_first_beat_is_the_inizio_of_the_tracks_rekordbox_grid(
    file: str, n_beats: int, first: str, n_measures: int, track: str
) -> None:
    # The export lacks its closing COLLECTION tag, so it is read as text.
    text = HARD_TECHNO.read_text(encoding="utf-8")
    tracks = {
        re.findall(r'\bName="([^"]*)"', chunk)[0]: re.findall(
            r'<TEMPO Inizio="([^"]*)"[^>]*Battito="([^"]*)"', chunk
        )
        for chunk in text.split("<TRACK ")[1:]
    }
    assert tracks[track] == [(first, "1")]
    assert f"{tilia_beats(TILIA / file)['components'][0]['time']:.3f}" == first


def test_a_tilia_beat_timeline_agrees_with_the_beats_it_labels_itself() -> None:
    components = tilia_beats(BRUCKNER, "Takte")["components"]
    loader = TiliaJsonLoader.from_file(BRUCKNER)
    metric_map = loader.create_metric_map("Takte")
    assert form(metric_map)["meters"] == {"three_beats": THREE_BEATS}
    assert form(metric_map)["readings"] == [
        {
            "provenance": [
                {
                    "method": "imported",
                    "basis": ["Bruckner5_Scherzo.json"],
                    "note": "the beat timeline 'Takte'",
                }
            ],
            "oscillators": [{"meter": "three_beats", "from": 0.503632128238678}],
        }
    ]
    rows = rendered(metric_map)
    assert len(rows) == 1146
    # The map counts measures; the file numbers them and skips 133 and 134.
    numbers = tilia_beats(BRUCKNER, "Takte")["measure_numbers"]
    read = [(numbers[measure - 1], beat) for _, measure, beat in rows]
    stated = [(component["measure"], component["beat"]) for component in components]
    # The last beat states beat 2 a second time; its measure holds three.
    assert [index for index in range(1146) if read[index] != stated[index]] == [1145]
    assert (read[1145], stated[1144:]) == ((384, 3), [(384, 2), (384, 2)])
    assert tilia_beats(BRUCKNER, "Takte")["beats_in_measure"][-1] == 3
    assert rows[-1][1:] == (382, 3)
    assert (numbers[131:134], numbers[-1]) == ([132, 135, 136], 384)
    assert round_trips(metric_map)


def test_the_beats_of_a_tilia_timeline_stay_its_events() -> None:
    loader = TiliaJsonLoader.from_file(TILIA / "bass_kick.tla")
    timeline = loader.create_timeline("Measures")
    starts = pc.struct_field(timeline.get_events().table.column("start"), "value")
    assert starts.to_pylist() == [
        tick.value for tick in loader.create_metric_map("Measures").tempo_maps[0].times
    ]


# endregion


# region The timeline of the beats holds their map (section 8)

BEAT_TABLES = [
    pytest.param(BeatTableLoader, TECHNO, id="techno"),
    pytest.param(RwcBeatLoader, RWC, id="rwc"),
]


def _reaches_a_manifest(timeline: Timeline) -> None:
    """The timeline's manifest validates and reads back holding its map."""
    written = json.loads(json.dumps(timeline.to_dict()))
    timetoshare.validate(written)
    assert [entry["timeline"] for entry in written["metric_maps"]] == [
        f"#{timeline.id}"
    ]
    read = Timeline.from_dict(written)
    assert read.id == timeline.id
    assert read.metric_map == timeline.metric_map
    assert read.to_dict() == written


@pytest.mark.parametrize(("loader_class", "path"), BEAT_TABLES)
def test_a_beat_table_s_timeline_holds_its_map_whichever_comes_first(
    loader_class: type[BeatTableLoader], path: Path
) -> None:
    timeline_first = loader_class.from_file(path, seed=7)
    timeline = timeline_first.create_timeline()
    map_first = loader_class.from_file(path, seed=7)
    metric_map = map_first.create_metric_map()
    other = map_first.create_timeline()

    assert timeline.id == other.id == metric_map.timeline
    assert timeline.metric_map == other.metric_map == metric_map
    assert other.metric_map is metric_map
    assert timeline_first.create_metric_map() is timeline.metric_map
    _reaches_a_manifest(timeline)


def _ids(metric_map: MetricMap) -> set[str]:
    """The IDs of the map and of every reading, oscillator and tempo map it holds."""
    return {
        metric_map.id,
        *(reading.id for reading in metric_map.readings),
        *(
            oscillator.id
            for reading in metric_map.readings
            for oscillator in reading.oscillators
        ),
        *(tempo_map.id for tempo_map in metric_map.tempo_maps),
    }


def test_a_beat_table_timeline_given_an_id_holds_the_map_naming_it() -> None:
    loader = BeatTableLoader.from_file(TECHNO)
    timeline = loader.create_timeline(uid="beats")
    other = loader.create_timeline(uid="more_beats")
    own = loader.create_metric_map()
    held, also = timeline.metric_map, other.metric_map
    assert (timeline.id, other.id) == ("beats", "more_beats")
    assert held is not None and also is not None
    assert (held.timeline, also.timeline) == ("beats", "more_beats")
    # Maps of their own: no ID shared, the same reading of the rows.
    assert len(_ids(held) | _ids(also) | _ids(own)) == 3 * len(_ids(own)) == 12
    assert form(held) == form(also) == form(own)
    assert loader.create_timeline(uid="beats").metric_map is held
    assert loader.create_timeline().metric_map is own
    bundle = AlignmentBundle(name="beats")
    bundle.add_timeline(timeline)
    bundle.add_timeline(other)
    assert [entry["timeline"] for entry in bundle.to_dict()["metric_maps"]] == [
        "#beats",
        "#more_beats",
    ]
    _reaches_a_manifest(timeline)


@pytest.mark.parametrize("file", [item[0] for item in TILIA_FILES])
def test_a_tilia_beat_timeline_holds_its_map_whichever_comes_first(file: str) -> None:
    timeline_first = TiliaJsonLoader.from_file(TILIA / file, seed=7)
    timeline = timeline_first.create_timeline("Measures")
    map_first = TiliaJsonLoader.from_file(TILIA / file, seed=7)
    metric_map = map_first.create_metric_map("Measures")
    other = map_first.create_timeline("Measures")

    assert timeline.id == other.id == metric_map.timeline
    assert timeline.metric_map == other.metric_map == metric_map
    assert other.metric_map is metric_map
    assert timeline_first.create_metric_map("Measures") is timeline.metric_map
    _reaches_a_manifest(timeline)


@pytest.fixture(scope="module")
def bass_kick_manifest() -> dict[str, Any]:
    """The manifest of Bass Kick's beat timeline, as JSON reads it back."""
    timeline = TiliaJsonLoader.from_file(TILIA / "bass_kick.tla").create_timeline(
        "Measures"
    )
    return json.loads(json.dumps(timeline.to_dict()))


@pytest.mark.parametrize(
    ("name", "reference", "refused_as_written"),
    [
        ("01. See Me Coming.beats.csv", "01.%20See%20Me%20Coming.beats.csv", True),
        ("ao_céu.tla", "ao_céu.tla", False),
        ("RWC_C025B.csv", "RWC_C025B.csv", False),
        ("tab\there.csv", "tab%09here.csv", True),
        ("no\u00a0break.csv", "no%C2%A0break.csv", True),
        ("\ufeffbom.csv", "%EF%BB%BFbom.csv", True),
        ("private\ue000.csv", "private%EE%80%80.csv", False),
        ("50% #1?.csv", "50%25%20%231%3F.csv", True),
        ('a"<b>[c]\\^`{|}.csv', "a%22%3Cb%3E%5Bc%5D%5C%5E%60%7B%7C%7D.csv", False),
        ("!$&'()*+,;=~@.csv", "!$&'()*+,;=~@.csv", False),
        ("a:b.csv", "a%3Ab.csv", True),
        ("works/a:b.ttl", "works/a:b.ttl", False),
        ("@context.csv", "%40context.csv", True),
        ("_:b0.csv", "_%3Ab0.csv", True),
        ("works/nocturne 1.ttl", "works/nocturne%201.ttl", True),
    ],
)
def test_a_file_name_basis_encodes_only_what_an_iri_reference_does_not_admit(
    bass_kick_manifest: dict[str, Any],
    name: str,
    reference: str,
    refused_as_written: bool,
) -> None:
    assert iri_reference(name) == reference
    manifest = copy.deepcopy(bass_kick_manifest)
    entry = manifest["metric_maps"][0]["readings"][0]["provenance"][0]
    assert entry["basis"] == ["bass_kick.tla"]
    entry["basis"] = [reference]
    timetoshare.validate(manifest)
    entry["basis"] = [name]
    if refused_as_written:
        with pytest.raises(timetoshare.SchemaValidationError):
            timetoshare.validate(manifest)
    else:
        timetoshare.validate(manifest)


# endregion


# region Bass Kick: the hand-written reading against the beat timeline (case 3)

BASS_KICK = tilia_beats(TILIA / "bass_kick.tla")
BASS_KICK_TIMES = sorted(component["time"] for component in BASS_KICK["components"])

#: Measure, seconds as stated, hyperbeat, weight (case 3).
BASS_KICK_TABLE = [
    (1, "0.061", 4, 3),
    (2, "1.561", 1, 7),
    (3, "3.061", 2, 3),
    (4, "4.561", 3, 4),
    (6, "7.561", 1, 5),
    (10, "13.561", 1, 6),
    (17, "24.061", 4, 3),
    (18, "25.561", 1, 5),
    (21, "30.061", 4, 3),
    (22, "31.561", 1, 8),
    (26, "37.561", 1, 5),
    (30, "43.561", 1, 6),
    (38, "55.561", 1, 7),
    (54, "79.561", 1, 8),
]


def _hand_written() -> tuple[Any, str]:
    resolved = example_map("bass_kick").resolve()
    return resolved, resolved.oscillators[0].id


def test_the_steady_grid_of_the_hand_written_reading_gives_the_files_beats() -> None:
    resolved, meter = _hand_written()
    grid = resolved.get_addressed_ticks(
        "beat", end=MetricAddress.of({"measure": 154, "beat": 2}, meter)
    )
    times = [time.value for time, _ in grid]
    assert len(times) == 613
    # The tempo map reads the written 0.061 as the decimal it writes.
    assert times == [float(Fraction("0.061") + k * Fraction(3, 8)) for k in range(613)]
    assert [f"{time:.3f}" for time in times] == [
        f"{time:.3f}" for time in BASS_KICK_TIMES
    ]
    # As floats, every beat is the file's.
    assert [k for k in range(613) if times[k] != BASS_KICK_TIMES[k]] == []
    assert times[:4] == [0.061, 0.436, 0.811, 1.186]
    downbeats = [address for _, address in grid if dict(address.counts)["beat"] == 1]
    assert [dict(address.counts)["measure"] for address in downbeats] == BASS_KICK[
        "measure_numbers"
    ]


def test_the_boundaries_of_the_hand_written_reading_are_the_files() -> None:
    resolved, meter = _hand_written()
    loader = TiliaJsonLoader.from_file(TILIA / "bass_kick.tla")
    spec = next(spec for spec in loader.timeline_specs if spec["name"] == "Form")
    form_table = loader.store[spec["source_id"]].table
    level_three = form_table.filter(pc.equal(form_table.column("level"), 3))
    starts = dict(
        zip(
            level_three.column("label").to_pylist(),
            level_three.column("start").to_pylist(),
            strict=True,
        )
    )
    for measure, label in ((18, "pre-drop"), (22, "1st chorus|AA'")):
        position = resolved.get_coordinate_for(
            MetricAddress.of({"measure": measure}, meter)
        )
        assert position.value == starts[label]
    assert (starts["pre-drop"], starts["1st chorus|AA'"]) == (25.561, 31.561)


@pytest.mark.parametrize(("measure", "printed", "hyperbeat", "weight"), BASS_KICK_TABLE)
def test_the_hand_written_hyperbeats_fall_on_the_files_downbeats(
    measure: int, printed: str, hyperbeat: int, weight: int
) -> None:
    resolved, meter = _hand_written()
    first_beats = [
        sum(BASS_KICK["beats_in_measure"][:index])
        for index in range(len(BASS_KICK["beats_in_measure"]))
    ]
    index = BASS_KICK["measure_numbers"].index(measure)
    assert f"{BASS_KICK_TIMES[first_beats[index]]:.3f}" == printed
    downbeat = MetricAddress.of({"measure": measure}, meter)
    position = resolved.get_coordinate_for(downbeat).value
    assert position == BASS_KICK_TIMES[first_beats[index]]
    assert f"{position:.3f}" == printed
    assert resolved.get_label_at(downbeat, "hyperbeat") == hyperbeat
    assert resolved.get_weight_at(downbeat) == weight


# endregion


# region The rules on tables of whole-number times (section 8)


def _synthetic(labels: list[int]) -> MetricMap:
    return metric_map_from_beats(list(range(len(labels))), labels, timeline="cpt_1")


def test_a_change_of_beats_per_measure_starts_an_oscillator_where_the_first_ends() -> (
    None
):
    metric_map = _synthetic([1, 2, 3, 4, 1, 2, 3, 4, 1, 2, 3, 1, 2, 3])
    data = form(metric_map)
    assert data["meters"] == {"four_beats": FOUR_BEATS, "three_beats": THREE_BEATS}
    assert data["readings"][0]["oscillators"] == [
        {"meter": "four_beats", "from": 0.0, "until": {"measure": 3}},
        {"meter": "three_beats", "from": {"A": {"measure": 3}}},
    ]
    assert rendered(metric_map) == [
        (0.0, 1, 1),
        (1.0, 1, 2),
        (2.0, 1, 3),
        (3.0, 1, 4),
        (4.0, 2, 1),
        (5.0, 2, 2),
        (6.0, 2, 3),
        (7.0, 2, 4),
        (8.0, 1, 1),
        (9.0, 1, 2),
        (10.0, 1, 3),
        (11.0, 2, 1),
        (12.0, 2, 2),
        (13.0, 2, 3),
    ]
    assert round_trips(metric_map)


def test_a_pickup_of_another_meter_is_measure_0_of_the_first_oscillator() -> None:
    metric_map = _synthetic([3, 4, 1, 2, 3, 1, 2, 3])
    assert form(metric_map)["readings"][0]["oscillators"] == [
        {
            "meter": {"use": "four_beats", "start_beat": 3},
            "from": 0.0,
            "until": {"measure": 1},
        },
        {"meter": "three_beats", "from": {"A": {"measure": 1}}},
    ]
    assert [(measure, beat) for _, measure, beat in rendered(metric_map)] == [
        (0, 3),
        (0, 4),
        (1, 1),
        (1, 2),
        (1, 3),
        (2, 1),
        (2, 2),
        (2, 3),
    ]


def test_a_last_measure_cut_off_keeps_the_meter() -> None:
    metric_map = _synthetic([1, 2, 3, 4, 1])
    assert form(metric_map)["readings"][0]["oscillators"] == [
        {"meter": "four_beats", "from": 0.0}
    ]
    assert rendered(metric_map)[-1] == (4.0, 2, 1)


def test_a_longer_last_measure_changes_the_meter() -> None:
    metric_map = _synthetic([1, 2, 3, 1, 2, 3, 4])
    assert form(metric_map)["readings"][0]["oscillators"] == [
        {"meter": "three_beats", "from": 0.0, "until": {"measure": 2}},
        {"meter": "four_beats", "from": {"A": {"measure": 2}}},
    ]
    assert [(measure, beat) for _, measure, beat in rendered(metric_map)][-4:] == [
        (1, 1),
        (1, 2),
        (1, 3),
        (1, 4),
    ]


def test_three_meters_in_succession_each_start_on_the_one_before() -> None:
    metric_map = _synthetic([1, 2, 1, 2, 3, 1, 2, 1, 2])
    assert form(metric_map)["readings"][0]["oscillators"] == [
        {"meter": "two_beats", "from": 0.0, "until": {"measure": 2}},
        {
            "meter": "three_beats",
            "from": {"A": {"measure": 2}},
            "until": {"measure": 2},
        },
        {"meter": "two_beats", "from": {"B": {"measure": 2}}},
    ]
    assert [(measure, beat) for _, measure, beat in rendered(metric_map)] == [
        (1, 1),
        (1, 2),
        (1, 1),
        (1, 2),
        (1, 3),
        (1, 1),
        (1, 2),
        (2, 1),
        (2, 2),
    ]


def test_a_running_oscillator_on_observed_times_ends_with_its_last_time() -> None:
    resolved = _synthetic([1, 2, 3, 4, 1, 2]).resolve()
    assert [tick.value for tick in resolved.get_ticks("beat")] == [0, 1, 2, 3, 4, 5]
    assert [tick.value for tick in resolved.get_ticks("measure")] == [0, 4]
    with pytest.raises(ValueError, match="outside the observed ticks"):
        resolved.get_ticks(
            "beat", end=MetricAddress.of({"measure": 3}, resolved.oscillators[0].id)
        )


@pytest.mark.parametrize(
    ("labels", "message"),
    [
        (
            [1, 2, 4],
            "row 2 labels its beat 4 after beat 2: inside a measure the labels",
        ),
        (
            [1, 2, 2],
            "row 2 labels its beat 2 after beat 2: inside a measure the labels",
        ),
        ([1, 0], "row 1 labels its beat 0: a beat's label is an integer from 1"),
        ([1, 2.0], "row 1 labels its beat 2.0: a beat's label is an integer from 1"),
        ([1, True], "row 1 labels its beat True: a beat's label is an integer from 1"),
    ],
)
def test_labels_that_break_the_count_are_refused_naming_the_row(
    labels: list[Any], message: str
) -> None:
    with pytest.raises(ValueError, match=message):
        _synthetic(labels)


def test_times_and_labels_must_match_and_hold_a_beat() -> None:
    with pytest.raises(ValueError, match="not 2 times and 3 labels"):
        metric_map_from_beats([0.0, 1.0], [1, 2, 3], timeline="cpt_1")
    with pytest.raises(ValueError, match="holds at least one beat"):
        metric_map_from_beats([], [], timeline="cpt_1")


def test_times_that_do_not_increase_are_refused() -> None:
    with pytest.raises(ValueError, match="must increase"):
        metric_map_from_beats([0.0, 2.0, 1.0], [1, 2, 3], timeline="cpt_1")


def test_a_beat_table_whose_labels_break_the_count_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "beats.csv"
    path.write_text("t;beat\n0.5;1\n1.0;2\n1.5;4\n", encoding="utf-8")
    loader = RwcBeatLoader.from_file(path)
    with pytest.warns(UserWarning) as warned:
        timeline = loader.create_timeline()
    assert timeline.n_events == 3
    assert timeline.metric_map is None
    assert [str(warning.message) for warning in warned] == [
        "the beats of 'beats.csv' hold no metric map: row 2 labels its beat 4 after "
        "beat 2: inside a measure the labels count up by one, and a measure begins "
        "at beat 1 (only the first may begin later); a skipped or repeated beat has "
        "no reading as a metric map"
    ]
    with pytest.raises(ValueError, match="row 2 labels its beat 4 after beat 2"):
        loader.create_metric_map()


def test_every_refusal_of_the_rows_is_a_refusal_of_a_metric_reading() -> None:
    for times, labels in (
        ([0.0, 1.0, 2.0], [1, 2, 4]),
        ([0.0, 1.0], [1, 2, 3]),
        ([], []),
        ([0.0, 2.0, 1.0], [1, 2, 3]),
        ([0.0, 1.0], [1, 0]),
    ):
        with pytest.raises(NoMetricReadingError):
            metric_map_from_beats(times, labels, timeline="cpt_1")
    assert issubclass(NoMetricReadingError, ValueError)
    with pytest.raises(
        NoMetricReadingError,
        match=r"row 2 times its beat at 1 seconds, not after row 1's 2 seconds: the "
        r"times of a list of beats must increase",
    ):
        metric_map_from_beats([0, 2, 1], [1, 2, 3], timeline="cpt_1")


def test_a_defect_building_the_map_is_raised_not_warned(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def defect(*args: Any, **kwargs: Any) -> MetricMap:
        raise ValueError("a defect")

    monkeypatch.setattr(metric_beats, "metric_map_from_beats", defect)
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        with pytest.raises(ValueError, match="^a defect$"):
            RwcBeatLoader.from_file(RWC).create_timeline()
        loader = _tilia(
            {"components": [{"time": 0.5}, {"time": 1.0}], "beats_in_measure": [2]}
        )
        with pytest.raises(ValueError, match="^a defect$"):
            loader.create_timeline("Beats")


def test_a_beat_table_without_its_label_column_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "beats.csv"
    path.write_text("time,beat\n0.5,1\n", encoding="utf-8")
    with pytest.raises(ValueError, match="Required column 'beat_in_measure' not found"):
        BeatTableLoader.from_file(path)


def _tilia(beat_timeline: dict[str, Any]) -> TiliaJsonLoader:
    return TiliaJsonLoader().load_dict(
        {
            "timelines": [
                {"kind": "HIERARCHY_TIMELINE", "name": "Form", "components": []},
                {"kind": "BEAT_TIMELINE", "name": "Beats", **beat_timeline},
            ]
        }
    )


def test_a_tilia_beat_timeline_whose_measures_miscount_its_beats_is_refused() -> None:
    loader = _tilia(
        {"components": [{"time": 0.5}, {"time": 1.0}], "beats_in_measure": [3]}
    )
    with pytest.raises(
        NoMetricReadingError, match=r"hold 3 beats \(beats_in_measure\), but it lists 2"
    ):
        loader.create_metric_map("Beats")
    with pytest.warns(UserWarning) as warned:
        timeline = loader.create_timeline("Beats")
    assert (timeline.n_events, timeline.metric_map) == (2, None)
    assert [str(warning.message) for warning in warned] == [
        "beat timeline 'Beats' holds no metric map: the measures of beat timeline "
        "'Beats' hold 3 beats (beats_in_measure), but it lists 2"
    ]
    loader = _tilia({"components": [{"time": 0.5}]})
    with pytest.raises(NoMetricReadingError, match="states no beats_in_measure"):
        loader.create_metric_map("Beats")
    with pytest.warns(UserWarning, match="'Beats' states no beats_in_measure"):
        assert loader.create_timeline("Beats").metric_map is None


def test_a_tilia_metric_map_is_of_a_beat_timeline() -> None:
    loader = _tilia(
        {"components": [{"time": 0.5}, {"time": 1.0}], "beats_in_measure": [2]}
    )
    with pytest.raises(
        ValueError, match="'Form' is a HIERARCHY_TIMELINE, not a BEAT_TIMELINE"
    ):
        loader.create_metric_map("Form")
    assert form(loader.create_metric_map("Beats"))["readings"][0]["oscillators"] == [
        {"meter": "two_beats", "from": 0.5}
    ]
    # Another kind of timeline states no map, and its timeline holds none.
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        assert loader.create_timeline("Form").metric_map is None


# endregion
