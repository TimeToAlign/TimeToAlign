"""Every loader's own messages about a file reach that file's parse's log.

The validation logic is written down in ``tests/loader/README.md``
("Every loader's own messages about a file reach that file's parse's log").
"""

from __future__ import annotations

import json
import sys
import warnings
from dataclasses import replace
from pathlib import Path
from typing import Any

import pyarrow.parquet as pq
import pytest

import timetoalign as tta
from timetoalign.loader.alignment import mpm, parangonada
from timetoalign.loader.alignment.mpm import MpmLoader
from timetoalign.loader.alignment.parangonada import ParangonadaLoader
from timetoalign.loader.alignment.tilia import TiliaJsonLoader
from timetoalign.loader.score import Music21Loader, VerovioLoader
from timetoalign.loader.score.ms3 import Ms3Loader
from timetoalign.loader.tabular import RwcBeatLoader
from timetoalign.testdata import ensure_data
from timetoalign.timelines import ContinuousLogicalTimeline
from timetoalign.timelines.base import Timeline

PARANGONADA_DIR = ensure_data("parangonar") / "Beethoven_Eroica_op35-cpjku"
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


#: An MEI file of one 2/4 movement; ``{measures}`` its measures.
MEI = (
    '<?xml version="1.0" encoding="UTF-8"?>\n'
    '<mei xmlns="http://www.music-encoding.org/ns/mei" meiversion="5.1">'
    "<meiHead><fileDesc><titleStmt><title>T</title></titleStmt><pubStmt/>"
    "</fileDesc></meiHead><music><body><mdiv><score>"
    '<scoreDef meter.count="2" meter.unit="4"><staffGrp><staffDef n="1" '
    'lines="5" clef.shape="G" clef.line="2"/></staffGrp></scoreDef>'
    "<section>{measures}</section></score></mdiv></body></music></mei>"
)


def _mei_bar(xml_id: str, n: int, extra: str = "") -> str:
    """One 2/4 measure holding one half note."""
    return (
        f'<measure xml:id="{xml_id}" n="{n}"><staff n="1"><layer n="1">'
        f'<note xml:id="{xml_id}n" pname="c" oct="4" dur="2"/></layer></staff>'
        f"{extra}</measure>"
    )


def _line() -> int:
    """The line this is called from."""
    return sys._getframe(1).f_lineno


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

    def test_candidates_are_named_from_the_files_folder(self, tmp_path: Path) -> None:
        path = tmp_path / "notes" / "p.notes.tsv"
        path.parent.mkdir()
        path.write_text(NOTES, encoding="utf-8")
        looked_at = [
            "p.measures.tsv",
            "../measures/p.measures.tsv",
            "p.chords.tsv",
            "../chords/p.chords.tsv",
            "p.harmonies.tsv",
            "../harmonies/p.harmonies.tsv",
        ]

        with pytest.warns(UserWarning) as shown:
            line = _line() + 1
            loader = Ms3Loader.from_file(path, auto_discover=True)

        assert [parse.log for parse in loader.parses] == [
            "UserWarning: auto_discover found no companion facet file: none of these "
            f"files exists: {looked_at}. It is loaded alone."
        ]
        assert [(w.filename, w.lineno) for w in shown] == [(__file__, line)]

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

    def test_a_message_while_reading_is_the_mpr_files(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        markup = MpmLoader._parse_mpm_markup

        def talking(self: MpmLoader, performance: Any) -> list[dict[str, Any]]:
            mpm.module_logger.warning("markup read")
            return markup(self, performance)

        monkeypatch.setattr(MpmLoader, "_parse_mpm_markup", talking)
        loader = MpmLoader().load(REGER_MPR)

        logs = {Path(parse.source).suffix: parse.log for parse in loader.parses}
        assert logs == {".mpr": "WARNING: markup read", ".msm": None, ".mpm": None}
        held = [
            parse
            for timeline in loader.create_timelines()
            for parse in timeline.registry.parses
        ]
        assert "WARNING: markup read" in {parse.log for parse in held}
        for parse in held:
            assert parse.log == logs[Path(parse.source).suffix]


class TestParangonada:
    def test_each_message_is_the_log_of_the_file_read(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        score = ParangonadaLoader._build_score_timelines
        performer = ParangonadaLoader._build_one_performer

        def score_talking(self: ParangonadaLoader, *args: Any) -> Any:
            parangonada.module_logger.warning("score read")
            return score(self, *args)

        def performer_talking(self: ParangonadaLoader, key: str, *args: Any) -> Any:
            if key == "1970_Gould":
                parangonada.module_logger.warning("Gould read")
            return performer(self, key, *args)

        monkeypatch.setattr(ParangonadaLoader, "_build_score_timelines", score_talking)
        monkeypatch.setattr(
            ParangonadaLoader, "_build_one_performer", performer_talking
        )
        loader = ParangonadaLoader.from_file(PARANGONADA_DIR)

        folder = PARANGONADA_DIR.resolve()
        logs = {
            Path(parse.source).resolve().relative_to(folder).as_posix(): parse.log
            for parse in loader.parses
        }
        match = "match/match_transkun"
        assert logs == {
            f"{match}/1966_Szegedi_parangonada/part.csv": "WARNING: score read",
            f"{match}/1966_Szegedi_parangonada/ppart.csv": None,
            "features/1966_Szegedi_measure_fix.beats": None,
            "features/1966_Szegedi_measure_fix.dyn": None,
            f"{match}/1970_Gould_parangonada/ppart.csv": "WARNING: Gould read",
            "features/1970_Gould_measure.beats": None,
            "features/1970_Gould_measure.dyn": None,
            f"{match}/1971_Curzon/ppart.csv": None,
            "features/1971_Curzon_measure.beats": None,
            "features/1971_Curzon_measure.dyn": None,
            f"{match}/1985_Brendel/ppart.csv": None,
            "features/1985_Brendel_measure.beats": None,
            "features/1985_Brendel_measure.dyn": None,
            f"{match}/2023_Hewitt/ppart.csv": None,
            "features/2023_Hewitt_measure.beats": None,
            "features/2023_Hewitt_measure.dyn": None,
        }
        by_id = {parse.id: parse.log for parse in loader.parses}
        held = [
            parse
            for timeline in loader.create_timelines()
            for parse in timeline.registry.parses
        ]
        assert {"WARNING: score read", "WARNING: Gould read"} <= {p.log for p in held}
        for parse in held:
            assert parse.log == by_id[parse.id]


class TestVerovioUnexpanded:
    def test_a_flow_warning_is_in_the_log(self, tmp_path: Path) -> None:
        mark = (
            '<repeatMark xml:id="rm1" func="dalSegno" staff="1" tstamp="2">D.S.'
            "</repeatMark>"
        )
        path = tmp_path / "ds.mei"
        measures = _mei_bar("m1", 1) + _mei_bar("m2", 2, mark)
        path.write_text(MEI.format(measures=measures), encoding="utf-8")
        loader = VerovioLoader.from_file(path, options={"expandNever": True})
        assert [parse.log for parse in loader.parses] == [None]

        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            timeline = loader.create_timeline()

        log = (
            "WARNING: The D.S. of MC 2 goes back to 'segno', which no measure "
            "carries; it is not written."
        )
        assert [parse.log for parse in loader.parses] == [log]
        assert _logs(timeline) == [log]


class TestOneReading:
    """A file's log is one reading's, however often timelines are created from it."""

    LOG = "UserWarning: " + SHORT_BAR.replace("\n", "\n  ")

    @staticmethod
    def _loader(tmp_path: Path) -> Music21Loader:
        path = tmp_path / "short.musicxml"
        path.write_text(MUSICXML.format(second=THREE_QUARTERS), encoding="utf-8")
        return Music21Loader.from_file(path)

    @staticmethod
    def _bundled(*timelines: Timeline) -> list[Any]:
        bundle = tta.AlignmentBundle()
        for timeline in timelines:
            bundle.add_timeline(timeline)
        return bundle.registry.parses

    def test_two_creations_log_as_one(self, tmp_path: Path) -> None:
        loader = self._loader(tmp_path)

        a, _ = _created(loader)
        b, _ = _created(loader)

        assert [parse.log for parse in loader.parses] == [self.LOG]
        assert _logs(a) == [self.LOG]
        assert _logs(b) == [self.LOG]

    def test_bundles_hold_one_parse_in_either_order(self, tmp_path: Path) -> None:
        loader = self._loader(tmp_path)
        a, _ = _created(loader)
        b, _ = _created(loader)

        assert self._bundled(a, b) == self._bundled(b, a) == loader.parses
        assert [parse.log for parse in self._bundled(a, b)] == [self.LOG]

    def test_a_parse_held_with_and_without_its_log_merges(self, tmp_path: Path) -> None:
        loader = self._loader(tmp_path)
        a, _ = _created(loader)
        (held,) = a.registry.parses
        b = ContinuousLogicalTimeline(length=4, unit="quarters", uid="clt_b")
        b.registry.hold_readings("clt_b", [replace(held, log=None)])
        assert _logs(b) == [None]

        assert self._bundled(a, b) == self._bundled(b, a) == [held]

    def test_a_creation_that_raises_leaves_no_message(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        loader = self._loader(tmp_path)

        def refusing(*args: Any) -> Any:
            raise ValueError("refused")

        with monkeypatch.context() as patched:
            patched.setattr(Music21Loader, "_flow_control_elements", refusing)
            with pytest.raises(ValueError, match="refused"), warnings.catch_warnings():
                warnings.simplefilter("ignore")
                loader.create_timeline()
        assert [parse.log for parse in loader.parses] == [None]

        timeline, _ = _created(loader)
        assert [parse.log for parse in loader.parses] == [self.LOG]
        assert _logs(timeline) == [self.LOG]


class TestReadingWithoutEvents:
    """A reading that made no events keeps its parse, and a package holds it."""

    SHORT_LOG = "UserWarning: " + SHORT_BAR.replace("\n", "\n  ")
    MEASURES = (
        "mc\tmn\tquarterbeats\tact_dur\ttimesig\n"
        "1\t1\t0\t1\t4/4\n"
        "2\t2\t4\t3/4\t4/4\n"
        "3\t3\t7\t1\t4/4\n"
    )

    def _measures_timeline(self, tmp_path: Path) -> tuple[Ms3Loader, Timeline]:
        path = tmp_path / "p.measures.tsv"
        path.write_text(self.MEASURES, encoding="utf-8")
        loader = Ms3Loader.from_file(path)
        assert [(parse.source, parse.log) for parse in loader.parses] == [
            (path.as_posix(), None)
        ]
        timeline, _ = _created(loader)
        return loader, timeline

    def test_a_timeline_without_events_holds_the_parse(self, tmp_path: Path) -> None:
        path = tmp_path / "short.musicxml"
        path.write_text(MUSICXML.format(second=THREE_QUARTERS), encoding="utf-8")
        loader = Music21Loader.from_file(path)

        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            timeline = loader.create_timeline(events=False)

        assert len(timeline.registry) == 0
        (parse,) = timeline.registry.parses
        assert parse == loader.parses[0]
        assert (parse.parser, parse.source, parse.log) == (
            "Music21Loader",
            path.as_posix(),
            self.SHORT_LOG,
        )

    def test_a_measures_file_read_alone_holds_its_parse(self, tmp_path: Path) -> None:
        loader, timeline = self._measures_timeline(tmp_path)

        assert len(timeline.registry) == 0
        assert timeline.registry.parses == loader.parses
        assert _logs(timeline) == [self.SHORT_LOG]

    def test_the_package_holds_it_and_reads_it_back(self, tmp_path: Path) -> None:
        _, measures = self._measures_timeline(tmp_path)
        score = tmp_path / "short.musicxml"
        score.write_text(MUSICXML.format(second=THREE_QUARTERS), encoding="utf-8")
        events, _ = _created(Music21Loader.from_file(score))
        bundle = tta.AlignmentBundle(id="b")
        bundle.add_timeline(measures)
        bundle.add_timeline(events)

        path = bundle.to_file(tmp_path / "b.tts.yaml", events=True)

        tables = tmp_path / "tables"
        rows = pq.read_table(tables / "parses.parquet").to_pylist()
        assert [row["id"] for row in rows] == sorted(row["id"] for row in rows)
        assert sorted((row["parser"], row["source"], row["log"]) for row in rows) == [
            ("Ms3Loader", "p.measures.tsv", self.SHORT_LOG),
            ("Music21Loader", "short.musicxml", self.SHORT_LOG),
        ]
        (ms3,) = [row["id"] for row in rows if row["parser"] == "Ms3Loader"]
        named = pq.read_table(tables / "registry.parquet").column("parse_id")
        assert ms3 not in named.to_pylist()
        parses = (tables / "parses.parquet").read_bytes()
        registry = _sorted_rows(tables / "registry.parquet")

        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            tta.AlignmentBundle.from_file(path).to_file(path, events=True)

        assert (tables / "parses.parquet").read_bytes() == parses
        assert _sorted_rows(tables / "registry.parquet") == registry

    def test_a_package_without_events_holds_it(self, tmp_path: Path) -> None:
        _, measures = self._measures_timeline(tmp_path)
        bundle = tta.AlignmentBundle(id="b")
        bundle.add_timeline(measures)

        bundle.to_file(tmp_path / "b.tts.yaml")

        rows = pq.read_table(tmp_path / "tables" / "parses.parquet").to_pylist()
        assert [(row["parser"], row["source"], row["log"]) for row in rows] == [
            ("Ms3Loader", "p.measures.tsv", self.SHORT_LOG)
        ]


def _sorted_rows(path: Path) -> list[dict[str, Any]]:
    """The rows of the table lying at *path*, sorted by ``id`` and ``kind``."""
    rows = pq.read_table(path).to_pylist()
    return sorted(rows, key=lambda row: (str(row["id"]), str(row["kind"])))
