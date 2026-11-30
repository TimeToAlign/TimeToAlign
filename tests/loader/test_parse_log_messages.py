"""Every loader's own messages about a file reach that file's parse's log.

The validation logic is written down in ``tests/loader/README.md``
("Every loader's own messages about a file reach that file's parse's log").
"""

from __future__ import annotations

import json
import warnings
from pathlib import Path
from typing import Any

import pytest

from timetoalign.loader.alignment.mpm import MpmLoader
from timetoalign.loader.alignment.tilia import TiliaJsonLoader
from timetoalign.loader.score import Music21Loader
from timetoalign.loader.score.ms3 import Ms3Loader
from timetoalign.loader.tabular import RwcBeatLoader
from timetoalign.testdata import ensure_data
from timetoalign.timelines.base import Timeline

REGER_MPR = (
    ensure_data("mpm_toolbox")
    / "Max Reger - Moment Musical (MPM Toolbox Tutorial)"
    / "Reger - Moment Musical op 13 no 4.mpr"
)

#: A one-part MusicXML score in 4/4; ``{second}`` is the second measure's note.
MUSICXML = """<?xml version="1.0" encoding="UTF-8"?>
<score-partwise version="3.1">
  <part-list><score-part id="P1"><part-name>P</part-name></score-part></part-list>
  <part id="P1">
    <measure number="1">
      <attributes><divisions>1</divisions>
        <time><beats>4</beats><beat-type>4</beat-type></time></attributes>
      <note><pitch><step>C</step><octave>4</octave></pitch>
        <duration>4</duration><type>whole</type></note>
    </measure>
    <measure number="2">{second}</measure>
    <measure number="3">
      <note><pitch><step>E</step><octave>4</octave></pitch>
        <duration>4</duration><type>whole</type></note>
    </measure>
  </part>
</score-partwise>
"""
THREE_QUARTERS = (
    "<note><pitch><step>D</step><octave>4</octave></pitch>"
    "<duration>3</duration><type>half</type><dot/></note>"
)
FOUR_QUARTERS = (
    "<note><pitch><step>D</step><octave>4</octave></pitch>"
    "<duration>4</duration><type>whole</type></note>"
)
SHORT_BAR = (
    "Floating measures that do not add up to their bars:\n"
    "  short: measure '2' (number 2) ends 3 quarters into a bar of 4, and "
    "measure '3' (number 3), which it leads to, does not complete the bar"
)

NOTES = (
    "mc\tmn\tquarterbeats\tduration_qb\tduration\tmidi\tname\toctave\n"
    "3\t3\t9\t1.0\t1/4\t60\tC4\t4\n"
)

SKIPPED_BEAT = (
    "row 2 labels its beat 4 after beat 2: inside a measure the labels count up "
    "by one, and a measure begins at beat 1 (only the first may begin later); a "
    "skipped or repeated beat has no reading as a metric map"
)


def _logs(timeline: Timeline) -> list[str | None]:
    """The logs of the parses *timeline*'s registry holds."""
    return [parse.log for parse in timeline.registry.parses]


def _created(loader: Any, *args: str) -> tuple[Timeline, list[str]]:
    """``loader.create_timeline(*args)`` and the warnings it showed."""
    with warnings.catch_warnings(record=True) as shown:
        warnings.simplefilter("always")
        timeline = loader.create_timeline(*args)
    return timeline, [str(warning.message) for warning in shown]


class TestMusic21:
    def test_a_short_bar_is_in_the_log(self, tmp_path: Path) -> None:
        path = tmp_path / "short.musicxml"
        path.write_text(MUSICXML.format(second=THREE_QUARTERS), encoding="utf-8")
        loader = Music21Loader.from_file(path)
        assert [parse.log for parse in loader.parses] == [None]

        timeline, shown = _created(loader)

        assert shown == [SHORT_BAR]
        log = "UserWarning: " + SHORT_BAR.replace("\n", "\n  ")
        assert [parse.log for parse in loader.parses] == [log]
        assert _logs(timeline) == [log]

    def test_a_full_bar_leaves_no_log(self, tmp_path: Path) -> None:
        path = tmp_path / "full.musicxml"
        path.write_text(MUSICXML.format(second=FOUR_QUARTERS), encoding="utf-8")
        loader = Music21Loader.from_file(path)

        timeline, shown = _created(loader)

        assert shown == []
        assert [parse.log for parse in loader.parses] == [None]
        assert _logs(timeline) == [None]


class TestMs3:
    def test_no_companion_is_in_the_log(self, tmp_path: Path) -> None:
        path = tmp_path / "p.tsv"
        path.write_text(NOTES, encoding="utf-8")
        detail = (
            "its file name states no facet (expected '<piece>.<facet>.tsv' with a "
            "facet among ['notes', 'measures', 'chords', 'harmonies'])"
        )

        with pytest.warns(UserWarning) as shown:
            loader = Ms3Loader.from_file(path, auto_discover=True)

        assert [str(warning.message) for warning in shown] == [
            f"auto_discover found no companion facet file for '{path.resolve()}': "
            f"{detail}. It is loaded alone."
        ]
        assert [parse.log for parse in loader.parses] == [
            f"UserWarning: auto_discover found no companion facet file: {detail}. "
            "It is loaded alone."
        ]

    def test_without_auto_discover_no_log(self, tmp_path: Path) -> None:
        path = tmp_path / "p.tsv"
        path.write_text(NOTES, encoding="utf-8")
        with warnings.catch_warnings():
            warnings.simplefilter("error")
            loader = Ms3Loader.from_file(path)
        assert [parse.log for parse in loader.parses] == [None]


class TestBeats:
    def test_a_skipped_beat_is_in_the_log(self, tmp_path: Path) -> None:
        path = tmp_path / "beats.csv"
        path.write_text("t;beat\n0.5;1\n1.0;2\n1.5;4\n", encoding="utf-8")
        loader = RwcBeatLoader.from_file(path)

        timeline, shown = _created(loader)

        assert shown == [f"the beats of 'beats.csv' hold no metric map: {SKIPPED_BEAT}"]
        log = f"UserWarning: the beats hold no metric map: {SKIPPED_BEAT}"
        assert [parse.log for parse in loader.parses] == [log]
        assert _logs(timeline) == [log]

    def test_counted_beats_leave_no_log(self, tmp_path: Path) -> None:
        path = tmp_path / "beats.csv"
        path.write_text("t;beat\n0.5;1\n1.0;2\n1.5;3\n", encoding="utf-8")
        loader = RwcBeatLoader.from_file(path)

        timeline, shown = _created(loader)

        assert shown == []
        assert [parse.log for parse in loader.parses] == [None]
        assert _logs(timeline) == [None]


class TestTilia:
    def test_a_miscounted_measure_is_in_the_log(self, tmp_path: Path) -> None:
        path = tmp_path / "tilia.json"
        path.write_text(
            json.dumps(
                {
                    "timelines": [
                        {
                            "kind": "BEAT_TIMELINE",
                            "name": "Beats",
                            "components": [{"time": 0.5}, {"time": 1.0}],
                            "beats_in_measure": [3],
                        }
                    ]
                }
            ),
            encoding="utf-8",
        )
        loader = TiliaJsonLoader.from_file(path)
        message = (
            "beat timeline 'Beats' holds no metric map: the measures of beat timeline "
            "'Beats' hold 3 beats (beats_in_measure), but it lists 2"
        )

        timeline, shown = _created(loader, "Beats")

        assert shown == [message]
        assert [parse.log for parse in loader.parses] == [f"UserWarning: {message}"]
        assert _logs(timeline) == [f"UserWarning: {message}"]


class TestMpm:
    def test_a_clean_project_has_no_log(self) -> None:
        with warnings.catch_warnings():
            warnings.simplefilter("error")
            loader = MpmLoader().load(REGER_MPR)
        names = sorted(Path(parse.source).suffix for parse in loader.parses)
        assert names == [".mpm", ".mpr", ".msm"]
        assert [parse.log for parse in loader.parses] == [None, None, None]
        for timeline in loader.create_timelines():
            assert set(_logs(timeline)) <= {None}
